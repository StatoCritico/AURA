"""Controllo dei siti ufficiali dei prezzari regionali (23/12/2026): riconosce le edizioni nuove o corrette, le scarica e, se il
file si legge senza dubbi, le aggiunge ai prezzari dell'ente come edizione a parte. Non sovrascrive mai un prezzario.

Catalogo in fonti_prezzari.yaml. Un controllo legge la pagina della fonte, trova i file dell'edizione più recente e li confronta con
quelli già presi: stesso indirizzo e stesse intestazioni (ETag, Last-Modified, lunghezza) = nessuno scaricamento; altrimenti decide
l'impronta SHA-256, perché le Regioni correggono i file senza cambiare indirizzo. Dove i programmi non sono ammessi o la pagina non
lo consente AURA non scarica: lo dice e lascia il collegamento.

Il controllo automatico è settimanale, di notte, e riguarda tutte le fonti del catalogo: di quelle accese si scarica l'edizione, delle
altre si guarda solo la pagina e si avvisa quando esce un'edizione nuova.

Rispetto dei siti: ci si presenta (User-Agent), una fonte alla volta, dieci secondi fra due richieste allo stesso sito.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urljoin, urlparse

import httpx
import yaml
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from common import archivio, rete
from common.contabilita import prezzari as P
from common.contabilita import prezzari_lettura as L
from common.contabilita.modelli import EdizionePrezzario, FontePrezzario, Prezzario
from common.models import nuovo_id

log = logging.getLogger("contabilita.fonti_prezzari")
CATALOGO = Path(__file__).with_name("fonti_prezzari.yaml")
AGENTE = "AURA-prezzari/1.0 (+ufficio tecnico)"
MAX_PAGINA = 12 * 1024 * 1024
MAX_FILE = 90 * 1024 * 1024
MAX_FILE_INSIEME = 12
PAUSA = 10.0  # secondi fra due richieste allo stesso sito
TENTATIVI, ATTESA = 3, 25.0  # alcuni siti chiudono la connessione a tratti
MINIMO_VOCI = 200  # un prezzario regionale con meno voci è un file letto male

PRIMA, NUOVA, CORRETTA, INVARIATA, ERRORE, SCEGLI, IN_CORSO = "prima", "nuova", "corretta", "invariata", "errore", "scegli", "in_corso"
SCARICATA, IN_CODA, IMPORTATA, DA_VEDERE, ANNUNCIATA, IGNORATA = "scaricata", "in_coda", "importata", "da_vedere", "annunciata", "ignorata"
NOTTE = 4  # ore, da PREZZARI_ORA, in cui può partire il controllo: se il server era spento si recupera la notte dopo
_TEMPORANEI = (429, 500, 502, 503, 504)


SPENTA = "Disponibile sul sito: accendi la fonte per aggiungerla ai prezzari"


class FonteNonLeggibile(ValueError):
    """La pagina o il file non si leggono: il messaggio è per l'utente."""


@dataclass(frozen=True)
class Forma:
    formato: str
    modello: re.Pattern
    insieme: bool = False


@dataclass(frozen=True)
class Fonte:
    sigla: str
    territorio: str
    pagina: str
    controlla: str
    metodo: str
    segui: re.Pattern | None
    estrai: re.Pattern | None
    collegamento: str | None
    file: tuple[Forma, ...]
    automatica: bool
    provata: bool
    motivo: str | None
    condizioni: str | None
    condizioni_url: str | None
    cadenza: str | None

    @property
    def controllabile(self) -> bool:
        return bool(self.file)

    @property
    def varianti(self) -> bool:
        return any("variante" in f.modello.groupindex for f in self.file)


@lru_cache(maxsize=1)
def catalogo() -> dict[str, Fonte]:
    fonti = {}
    for x in yaml.safe_load(CATALOGO.read_text(encoding="utf-8"))["fonti"]:
        c = x.get("controlla") or {}
        fonti[x["sigla"]] = Fonte(
            sigla=x["sigla"], territorio=x["territorio"], pagina=x["pagina"], controlla=c.get("url") or x["pagina"], metodo=c.get("metodo", "GET"),
            segui=re.compile(c["segui"]) if c.get("segui") else None, estrai=re.compile(c["estrai"]) if c.get("estrai") else None,
            collegamento=c.get("collegamento"), automatica=x.get("automatica", True), provata=x.get("provata", True),
            file=tuple(Forma(f["formato"], re.compile(f["modello"]), f.get("insieme", False)) for f in x.get("file") or ()),
            motivo=x.get("motivo"), condizioni=x.get("condizioni"), condizioni_url=x.get("condizioni_url"), cadenza=x.get("cadenza"))  # fmt: skip
    return fonti


# --------------------------------------------------------------------------- collegamenti di una pagina


class _Collegamenti(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.trovati: list[tuple[str, str]] = []
        self._href: str | None = None
        self._parti: list[str] = []
        self._salta = 0

    def _chiudi(self) -> None:
        if self._href is not None:
            self.trovati.append((self._href, " ".join("".join(self._parti).split())))
            self._href = None

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._salta += 1
        elif tag == "a":
            self._chiudi()
            a = dict(attrs)
            if a.get("href"):
                self._href, self._parti = a["href"].strip(), [f"{a['title']} " if a.get("title") else ""]

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._salta:
            self._salta -= 1
        elif tag == "a":
            self._chiudi()

    def handle_data(self, data):
        if self._href is not None and not self._salta:
            self._parti.append(data)


def _dal_json(dati: Any, titolo: str = "") -> list[tuple[str, str]]:
    """Gli indirizzi di un JSON con il titolo dell'oggetto che li contiene."""
    if isinstance(dati, dict):
        t = next((str(dati[k]) for k in ("title", "name", "titolo") if isinstance(dati.get(k), str)), titolo)
        return [c for v in dati.values() for c in _dal_json(v, t)]
    if isinstance(dati, list):
        return [c for v in dati for c in _dal_json(v, titolo)]
    return [(dati, " ".join(titolo.split()))] if isinstance(dati, str) and re.match(r"https?://", dati) else []


def collegamenti(contenuto: str, base: str) -> list[tuple[str, str]]:
    """(indirizzo assoluto, testo) dei collegamenti di una pagina, HTML o JSON."""
    if contenuto.lstrip()[:1] in ("{", "["):
        try:
            return _dal_json(json.loads(contenuto))
        except json.JSONDecodeError as e:
            raise FonteNonLeggibile("La risposta del sito non si legge") from e
    p = _Collegamenti()
    p.feed(contenuto)
    p.close()
    p._chiudi()  # noqa: SLF001 - ultimo collegamento di una pagina troncata
    unici = dict.fromkeys((urljoin(base, h), t) for h, t in p.trovati if not h.lower().startswith(("javascript:", "mailto:", "tel:", "#")))
    return list(unici)


@dataclass
class Trovata:
    anno: int
    formato: str
    file: list[tuple[str, str]] = field(default_factory=list)  # (indirizzo, testo del collegamento)
    variante: str | None = None


def scegli(fonte: Fonte, coppie: list[tuple[str, str]], anno_pagina: int | None = None, variante: str | None = None) -> tuple[Trovata | None, list[str]]:
    """I file dell'edizione più recente nella forma preferita, e le varianti fra cui scegliere (se servono e non è scelta)."""
    migliore: Trovata | None = None
    varianti: set[str] = set()
    for forma in fonte.file:
        per_anno: dict[int, list[tuple[str, str]]] = {}
        for url, testo in coppie:
            m = forma.modello.search(f"{url} | {testo}")
            if not m:
                continue
            g = m.groupdict()
            anno = int(g["anno"]) if g.get("anno") else anno_pagina
            if anno is None:
                continue
            if g.get("variante"):
                varianti.add(g["variante"])
                if g["variante"] != variante:
                    continue
            per_anno.setdefault(anno, []).append((url, testo))
        if per_anno and max(per_anno) > (migliore.anno if migliore else 0):
            anno = max(per_anno)
            file = list(dict.fromkeys(per_anno[anno]))
            migliore = Trovata(anno, forma.formato, file if forma.insieme else [_ultimo(file)], variante if varianti else None)
    return migliore, sorted(varianti) if migliore is None else []


def _ultimo(file: list[tuple[str, str]]) -> tuple[str, str]:
    """Fra più file dello stesso anno, quello con la versione più alta nell'indirizzo (2026-1 dopo 2026-0); a parità il primo della pagina."""
    def numeri(u: str) -> list[int]:
        return [int(n) for n in re.findall(r"\d{1,9}", unquote(urlparse(u).path))]

    return max(file, key=lambda f: numeri(f[0])) if len({re.sub(r"\d+", "#", u) for u, _ in file}) == 1 else file[0]


# --------------------------------------------------------------------------- rete


class _Riprova(Exception):
    """Errore HTTP temporaneo: vale un altro tentativo."""


def _stato(codice: int) -> int:
    if codice in _TEMPORANEI:
        raise _Riprova(codice)
    return codice


class Rete:
    """Richieste ai siti delle Regioni: presentarsi, aspettare fra una richiesta e l'altra, riprovare se la connessione cade."""

    def __init__(self, http: httpx.AsyncClient, pausa: float = PAUSA, attesa: float = ATTESA):
        self.http, self.pausa, self.attesa = http, pausa, attesa
        self._ultima: dict[str, float] = {}

    async def _turno(self, url: str) -> None:
        sito = urlparse(url).hostname or ""
        manca = self._ultima.get(sito, -1e9) + self.pausa - time.monotonic()
        if manca > 0:
            await asyncio.sleep(manca)
        self._ultima[sito] = time.monotonic()

    async def _riprova(self, url: str, f):
        for n in range(TENTATIVI):
            await self._turno(url)
            try:
                return await f()
            except rete.UrlNonConsentito as e:
                raise FonteNonLeggibile(str(e)) from e
            except (httpx.HTTPError, _Riprova) as e:
                if n == TENTATIVI - 1:
                    motivo = f"errore HTTP {e}" if isinstance(e, _Riprova) else type(e).__name__
                    raise FonteNonLeggibile(f"Il sito {urlparse(url).hostname} non risponde ({motivo})") from e
                await asyncio.sleep(self.attesa)

    async def pagina(self, url: str, metodo: str = "GET") -> tuple[str, str]:
        """(testo, indirizzo finale)."""
        async def leggi():
            if metodo == "POST":  # richiesta senza dati, come fa la pagina; nessun reindirizzamento
                await asyncio.to_thread(rete.verifica_url, url)
                r = await self.http.post(url, headers={**rete.INTESTAZIONI, "User-Agent": AGENTE}, timeout=60, follow_redirects=False)
                return _stato(r.status_code), r.content[:MAX_PAGINA], r.encoding or "utf-8", url
            r = await rete.scarica(self.http, url, timeout=60, max_byte=MAX_PAGINA, intestazioni={"User-Agent": AGENTE})
            return _stato(r.stato), r.contenuto, r.codifica or "utf-8", r.url

        stato, contenuto, codifica, finale = await self._riprova(url, leggi)
        if stato >= 400 or stato in (301, 302, 303, 307, 308):
            raise FonteNonLeggibile(f"Il sito ha risposto con l'errore HTTP {stato}")
        try:
            return contenuto.decode(codifica, "replace"), finale
        except LookupError:
            return contenuto.decode("utf-8", "replace"), finale

    async def file(self, url: str, firma: str | None) -> tuple[bytes | None, str | None, str]:
        """(contenuto, firma delle intestazioni, nome); contenuto None se la firma è quella già nota."""
        async def leggi():
            async with rete.flusso(self.http, url, timeout=httpx.Timeout(60, read=180), intestazioni={"User-Agent": AGENTE}) as r:
                if _stato(r.status_code) >= 400:
                    raise FonteNonLeggibile(f"Il file non si scarica: errore HTTP {r.status_code}")
                nuova = firma_di(r.headers)
                nome = nome_file(url, r.headers.get("content-disposition", ""))
                if nuova and nuova == firma:
                    return None, nuova, nome
                if int(r.headers.get("content-length") or 0) > MAX_FILE:
                    raise FonteNonLeggibile(f"Il file supera {MAX_FILE // 1024 // 1024} MB")
                parti, n = [], 0
                async for b in r.aiter_bytes():
                    n += len(b)
                    if n > MAX_FILE:
                        raise FonteNonLeggibile(f"Il file supera {MAX_FILE // 1024 // 1024} MB")
                    parti.append(b)
                return b"".join(parti), nuova, nome

        contenuto, nuova, nome = await self._riprova(url, leggi)
        if contenuto is not None:
            inizio = contenuto[:600].lstrip().lower()
            if not contenuto or inizio.startswith((b"<!doctype html", b"<html")):
                raise FonteNonLeggibile("Al posto del file il sito ha dato una pagina web")
        return contenuto, nuova, nome


def firma_di(h: httpx.Headers) -> str | None:
    """Etichetta della versione di un file; None se il sito non dà niente di affidabile."""
    etag, data = h.get("etag"), h.get("last-modified")
    return "|".join((etag or "", data or "", h.get("content-length") or ""))[:400] if etag or data else None


def nome_file(url: str, disposizione: str = "") -> str:
    m = re.search(r"filename\*=(?:UTF-8'')?\"?([^\";]+)", disposizione, re.I) or re.search(r'filename="?([^";]+)', disposizione, re.I)
    p = urlparse(url)
    dal_percorso = next((x for x in reversed(unquote(p.path).split("/")) if re.search(r"\.\w{2,5}$", x)), "")
    nome = unquote(m.group(1)) if m else dal_percorso
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", nome).strip()[-200:] or "prezzario"


def crea_http() -> httpx.AsyncClient:
    from common.specialistica.raccoglitori import contesto_tls  # certificati intermedi che alcuni siti regionali non inviano

    return httpx.AsyncClient(verify=contesto_tls(), follow_redirects=False)


async def cerca(fonte: Fonte, r: Rete, variante: str | None = None) -> tuple[Trovata | None, list[str]]:
    """(edizione più recente, varianti da scegliere)."""
    testo, base = await r.pagina(fonte.controlla, fonte.metodo)
    if fonte.estrai is not None:
        coppie = [(fonte.collegamento.format(**m.groupdict()), m["anno"]) for m in fonte.estrai.finditer(testo)]
    else:
        coppie = collegamenti(testo, base)
    anno = None
    if fonte.segui is not None:
        pagine = [(int(m["anno"]), u) for u, t in coppie if (m := fonte.segui.search(f"{u} | {t}"))]
        if pagine:
            anno, url = max(pagine, key=lambda x: x[0])
            testo, base = await r.pagina(url)
            coppie = collegamenti(testo, base) + coppie
    return scegli(fonte, coppie, anno, variante)


# --------------------------------------------------------------------------- controllo di una fonte per un ente


async def ultima(s: AsyncSession, ente_id: str, sigla: str, variante: str | None = None) -> EdizionePrezzario | None:
    q = select(EdizionePrezzario).where(EdizionePrezzario.ente_id == ente_id, EdizionePrezzario.sigla == sigla)
    q = q.where(EdizionePrezzario.variante == variante) if variante else q.where(EdizionePrezzario.variante.is_(None))
    return (await s.scalars(q.order_by(EdizionePrezzario.anno.desc(), EdizionePrezzario.trovata_il.desc(), EdizionePrezzario.id).limit(1))).first()


async def controlla(s: AsyncSession, stato: FontePrezzario, r: Rete, archivio_dir: str, adesso: datetime | None = None) -> EdizionePrezzario | None:
    """Controlla la fonte e aggiorna `stato`; restituisce l'edizione nuova o corretta, già archiviata e non ancora importata. Non fa il
    commit. Gli errori del sito finiscono in `stato`, non si sollevano. Durante la rete non scrive nel database, per non bloccare le righe."""
    fonte = catalogo()[stato.sigla]
    adesso = adesso or datetime.now().replace(microsecond=0)
    esito, messaggio, varianti, e = INVARIATA, None, None, None
    try:
        trovata, varianti = await cerca(fonte, r, stato.variante)
        scarica = fonte.automatica and stato.attiva
        if varianti and not stato.attiva:  # un file per zona: per sapere se c'è un'edizione nuova basta guardarne una
            trovata, varianti = (await cerca(fonte, r, varianti[0]))[0], []
        if varianti:
            esito, messaggio = SCEGLI, "Il prezzario ha un file per zona: scegli la tua"
        elif trovata is None:
            raise FonteNonLeggibile("La pagina si apre ma AURA non riconosce più i file: può essere cambiata")
        elif scarica:
            e = await _scarica(s, stato, trovata, r, archivio_dir, adesso)
        else:
            e = await _annuncia(s, stato, trovata, adesso, fonte)
        esito = e.motivo if e is not None else esito
        stato.errori = 0
    except FonteNonLeggibile as err:
        esito, messaggio, stato.errori = ERRORE, str(err)[:1000], (stato.errori or 0) + 1
    stato.da_controllare, stato.ultimo_controllo, stato.esito, stato.messaggio = False, adesso, esito, messaggio
    stato.varianti = varianti or stato.varianti
    return e


async def _annuncia(s: AsyncSession, stato: FontePrezzario, t: Trovata, adesso: datetime, fonte: Fonte) -> EdizionePrezzario | None:
    """Fonti spente, o da cui AURA non può scaricare: un anno nuovo sulla pagina si segnala."""
    prima = await s.scalar(select(func.max(EdizionePrezzario.anno)).where(EdizionePrezzario.ente_id == stato.ente_id, EdizionePrezzario.sigla == stato.sigla))
    if prima is not None and t.anno <= prima:
        return None
    e = EdizionePrezzario(id=nuovo_id(), ente_id=stato.ente_id, sigla=stato.sigla, anno=t.anno, formato=t.formato, file=[], trovata_il=adesso,
                          motivo=NUOVA if prima else PRIMA, stato=ANNUNCIATA, messaggio=SPENTA if fonte.automatica else "Da scaricare a mano dalla pagina ufficiale")  # fmt: skip
    s.add(e)
    return e


async def _scarica(s: AsyncSession, stato: FontePrezzario, t: Trovata, r: Rete, archivio_dir: str, adesso: datetime) -> EdizionePrezzario | None:
    if len(t.file) > MAX_FILE_INSIEME:
        raise FonteNonLeggibile(f"La pagina elenca {len(t.file)} file per la stessa edizione: può essere cambiata")
    # l'avviso dato quando la fonte era spenta lascia il posto all'edizione scaricata
    await s.execute(delete(EdizionePrezzario).where(EdizionePrezzario.ente_id == stato.ente_id, EdizionePrezzario.sigla == stato.sigla,
                                                    EdizionePrezzario.stato == ANNUNCIATA, EdizionePrezzario.anno <= t.anno))  # fmt: skip
    prima = await ultima(s, stato.ente_id, stato.sigla, t.variante)
    noti = {f["url"]: f for f in prima.file} if prima is not None and prima.anno == t.anno else {}
    if prima is not None and t.anno < prima.anno:
        return None  # l'edizione nuova è stata ritirata o la pagina è incompleta: non si torna indietro
    presi = []
    for url, _ in t.file:
        contenuto, firma, nome = await r.file(url, (noti.get(url) or {}).get("firma"))
        presi.append((url, contenuto, firma, nome))
    if noti and all(c is None or hashlib.sha256(c).hexdigest() in {f["sha256"] for f in noti.values()} for _, c, _, _ in presi) and len(presi) == len(noti):
        prima.file = [{**next(f for f in noti.values() if (c is None and f["url"] == u) or (c is not None and f["sha256"] == hashlib.sha256(c).hexdigest())),
                       "url": u, "firma": fi} for u, c, fi, _ in presi]  # fmt: skip
        return None
    file = []
    for url, contenuto, firma, nome in presi:
        if contenuto is None:
            file.append(noti[url])
            continue
        a = await asyncio.to_thread(archivio.salva, archivio_dir, contenuto, nome)
        file.append({"url": url, "nome": nome, "percorso": a.percorso, "sha256": a.sha256, "byte": a.dimensione, "firma": firma})
    motivo = PRIMA if prima is None else CORRETTA if prima.anno == t.anno else NUOVA
    e = EdizionePrezzario(id=nuovo_id(), ente_id=stato.ente_id, sigla=stato.sigla, variante=t.variante, anno=t.anno, formato=t.formato, file=file,
                          motivo=motivo, stato=SCARICATA, trovata_il=adesso)  # fmt: skip
    s.add(e)
    return e


def nome_edizione(fonte: Fonte, e: EdizionePrezzario) -> str:
    zona = f", {e.variante.replace('-', ' ').title()}" if e.variante else ""
    return f"Prezzario {fonte.territorio}{zona} {e.anno}" + (f" (file aggiornato il {e.trovata_il:%d/%m/%Y})" if e.motivo == CORRETTA else "")


def leggi_file(file: list[tuple[bytes, str]]) -> L.Prezzario:
    return L.leggi(*file[0]) if len(file) == 1 else L.leggi_insieme(file)


async def importa(s: AsyncSession, e: EdizionePrezzario, fonte: Fonte, archivio_dir: str, forza: bool = False, utente: str | None = None) -> Prezzario | None:
    """Aggiunge l'edizione ai prezzari. Da sola (`forza` falso) solo se la lettura non lascia dubbi; altrimenti resta «da vedere» con il motivo."""
    try:
        file = [(await asyncio.to_thread(archivio.leggi, archivio_dir, f["percorso"]), f["nome"]) for f in e.file]
        letto = await asyncio.to_thread(leggi_file, file)
    except (L.PrezzarioNonValido, archivio.FileNonInArchivio) as err:
        e.stato, e.messaggio = DA_VEDERE, f"Il file non si legge da solo: {err}"[:1000]
        return None
    e.voci, incerto = len(letto.voci), getattr(letto, "incerto", False)
    senza = sum(v.prezzo is None for v in letto.voci)
    dubbio = ("La struttura del file lascia dubbi su quale sia il prezzo" if incerto
              else f"Il file dà solo {e.voci} voci" if e.voci < MINIMO_VOCI
              else f"{senza} voci su {e.voci} sono senza prezzo" if senza > e.voci * 0.4 else None)  # fmt: skip
    if incerto or not letto.voci or (dubbio and not forza):
        e.stato, e.messaggio = DA_VEDERE, f"{dubbio}: scarica il file e importalo da «Elenco», controllando l'anteprima"
        return None
    if len(e.file) == 1:  # lo stesso file caricato a mano non si importa due volte
        gia = (await s.scalars(select(Prezzario).where(Prezzario.ente_id == e.ente_id, Prezzario.sha256 == e.file[0]["sha256"],
                                                       Prezzario.eliminato_il.is_(None)).limit(1))).first()  # fmt: skip
        if gia is not None:
            e.stato, e.prezzario_id, e.messaggio = IMPORTATA, gia.id, "Il file era già fra i prezzari"
            return gia
    p = Prezzario(ente_id=e.ente_id, nome=nome_edizione(fonte, e), territorio=fonte.territorio, anno=e.anno, tipo=P.REGIONALE, fonte=fonte.pagina,
                  nome_file=e.file[0]["nome"][:255], percorso=e.file[0]["percorso"], sha256=e.file[0]["sha256"], numero_voci=0,
                  creato_da=utente or "AURA", note=f"Scaricato dal sito ufficiale il {e.trovata_il:%d/%m/%Y}. Condizioni d'uso: {fonte.condizioni or 'non indicate'}.")  # fmt: skip
    try:
        async with s.begin_nested():
            s.add(p)
            await s.flush()
            await P.importa(s, p, letto.voci, P.NUOVO)
    except (IntegrityError, P.ImportazioneNonValida) as err:  # es. codici che il database considera uguali (accenti)
        log.warning("Prezzario %s %s non importato: %s", e.sigla, e.anno, type(err).__name__)
        e.stato, e.messaggio = DA_VEDERE, "Il file ha voci che il database non accetta: scaricalo e importalo da «Elenco»"
        return None
    e.stato, e.prezzario_id, e.messaggio = IMPORTATA, p.id, ("; ".join(letto.avvisi[:3])[:1000] or None)
    return p


def soglia(adesso: datetime, ora: int, giorno: int) -> datetime:
    """L'ultima scadenza passata: il [giorno] della settimana (1 = lunedì, 7 = domenica; 0 = ogni giorno) all'[ora]."""
    s = adesso.replace(hour=ora, minute=0, second=0, microsecond=0)
    if adesso < s:
        s -= timedelta(days=1)
    return s if not giorno else s - timedelta(days=(s.isoweekday() - giorno) % 7)


def di_notte(adesso: datetime, ora: int) -> bool:
    return ora >= 0 and (adesso.hour - ora) % 24 < NOTTE


def dovuta(f: FontePrezzario, adesso: datetime, ora: int, giorno: int = 0) -> bool:
    """Una volta alla settimana, di notte, oppure subito se l'utente l'ha chiesto. ora -1: solo a richiesta."""
    if f.da_controllare:
        return True
    return di_notte(adesso, ora) and (f.ultimo_controllo is None or f.ultimo_controllo < soglia(adesso, ora, giorno))
