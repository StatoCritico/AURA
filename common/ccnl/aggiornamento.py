"""Caricamento e aggiornamento dei CCNL dall'Archivio nazionale dei contratti collettivi del CNEL nelle
tabelle `ccnl_contratti` e `ccnl_ateco` (migrazione 0130). Fonte e scelte:
deploy/datitec/aggiornamenti/2026-12-20_nuovi_affidamenti.md.

Il CNEL pubblica ogni mese tre file Excel che servono ad AURA (BASE_URL + nome, «aggiornamento al» nella
prima scheda):
- **riepilogo** (`documento-riepilogativo-testi-depositati.xlsx`, scheda «1 - tutti i codici»): tutti i
  codici con sottosezione, stato (vigente, confluito, cessato), tipo, titolo, firmatari e firme delle
  confederazioni. È l'elenco completo: con questo file i codici che mancano si segnano `valido = 0`;
- **settore** (`ccnl-di-settore-vigenti-e-ultrattivi.xlsx`, scheda «1 - CCNL settore - elenco»): i CCNL
  di settore vigenti o ultrattivi con inizio, scadenza, datori di lavoro e dipendenti (INPS);
- **stazioni appaltanti** (`ccnl-di-settore-vigenti-e-ultrattivi---info-per-stazioni-appaltanti.xlsx`,
  schede «1 - CCNL per Divisione ATECO» e «2 - coll CCNL e ATECO 6° cifra»): il collegamento dei CCNL di
  settore alle attività ATECO 2025 (all. I.01 art. 2 d.lgs. 36/2023). Con questo file si sostituisce
  tutta la tabella `ccnl_ateco`.

Due modi, stesso confronto (`applica`):
- **scaricamento dal CNEL** (worker): i file sono pubblici e si scaricano senza controlli anti-robot;
  ogni CCNL_AGGIORNA_GIORNI giorni (7; 0 = spento), subito se la tabella è vuota, e con «Aggiorna ora»
  (Archivi → Aggiornamenti → Fonti, riquadro «Contratti collettivi (CNEL)»);
- **file caricati dall'amministratore** (uno, due o tre file del CNEL, riconosciuti dalle schede), se il
  server non raggiunge il sito del CNEL. A mano: `python -m common.ccnl.aggiornamento --cnel` oppure
  `--file a.xlsx b.xlsx`.

Licenza: le note legali del CNEL consentono la riproduzione per fini non commerciali citando la fonte;
i file non sono nel repository di AURA (solo il seme minimo `dati/seme.yaml`): ogni installazione li
scarica dal CNEL.
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import delete, func, insert, select, update

from common.ccnl import elenco as E
from common.ccnl import settori as S
from common.ccnl.modelli import AggiornamentoCcnl, CcnlAteco, ContrattoCollettivo

log = logging.getLogger("common.ccnl.aggiornamento")

BASE_URL = "https://www.cnel.it/media/docs/default-source/archivio-contratti---cartelle-excel/"
FILE_CNEL = {
    "riepilogo": "documento-riepilogativo-testi-depositati.xlsx",
    "settore": "ccnl-di-settore-vigenti-e-ultrattivi.xlsx",
    "stazioni_appaltanti": "ccnl-di-settore-vigenti-e-ultrattivi---info-per-stazioni-appaltanti.xlsx",
}
PAGINA_CNEL = "https://www.cnel.it/archivio-contratti/informazioni-per-le-stazioni-appaltanti"
ATTRIBUZIONE = "Fonte: CNEL, Archivio nazionale dei contratti e degli accordi collettivi di lavoro"
AGENTE = "AURA-ccnl/1.0 (+https://github.com/StatoCritico/AURA; elenco dei CCNL)"
GIORNI = 7
RIPROVA = timedelta(hours=12)
MAX_FILE = 30 * 1024 * 1024
MINIMO_RIEPILOGO = 500  # codici: un riepilogo più corto è incompleto, non si ritira nulla
MINIMO_SETTORE = 50
SOTTOSEZIONE_SETTORE = "ccnl settore vigenti o ultrattivi"
STATI = ("vigente", "confluito", "cessato")


class ErroreFonte(Exception):
    pass


@dataclass
class Fonte:
    """Ciò che i file letti dicono dei CCNL: {codice: {campo: valore}} (solo i campi dati dai file)."""

    contratti: dict[str, dict[str, Any]] = field(default_factory=dict)
    attivita: list[tuple[str, str, int, str | None]] | None = None  # None: file delle stazioni appaltanti assente
    di_settore: set[str] | None = None  # None: né il file «settore» né quello delle stazioni appaltanti
    tipi: list[str] = field(default_factory=list)  # riepilogo | settore | stazioni_appaltanti
    data: date | None = None
    file: list[str] = field(default_factory=list)

    @property
    def completa(self) -> bool:
        return "riepilogo" in self.tipi

    @property
    def versione(self) -> str:
        return f"CNEL {self.data.isoformat()}" if self.data else "CNEL"


# --------------------------------------------------------------------------- lettura dei file

def _testo(v: Any) -> str | None:
    t = " ".join(str(v).split()) if v is not None else ""
    return t or None


def _data(v: Any) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    t = _testo(v)
    if not t:
        return None
    for formato in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(t[:19], formato).date()
        except ValueError:
            continue
    return None


def _intero(v: Any) -> int | None:
    if v is None or v == "":
        return None
    try:
        return int(float(str(v).replace(".", "").replace(",", ".")) if isinstance(v, str) else float(v))
    except (TypeError, ValueError):
        return None


def _si(v: Any) -> bool:
    return (_testo(v) or "").lower() in ("sì", "si", "s", "x", "true", "1", "yes")


def _intestazione(righe: list[tuple], richieste: tuple[str, ...]) -> tuple[int, dict[str, int]]:
    """(riga dell'intestazione, {nome della colonna in minuscolo: indice}) cercando [richieste]."""
    for i, r in enumerate(righe[:15]):
        nomi = {" ".join(str(x).split()).lower(): j for j, x in enumerate(r) if x is not None}
        if all(n in nomi for n in richieste):
            return i, nomi
    raise ErroreFonte(f"Intestazione con {', '.join(richieste)} non trovata")


def _colonna(nomi: dict[str, int], *candidati: str) -> int | None:
    for c in candidati:
        if c in nomi:
            return nomi[c]
    for c in candidati:  # prefisso (es. «n° dipendenti 2025»)
        for n, j in nomi.items():
            if n.startswith(c):
                return j
    return None


def _anno_dipendenti(nomi: dict[str, int]) -> tuple[int | None, int | None, int | None]:
    """(colonna dei dipendenti, colonna dei datori, anno) dell'anno più recente."""
    anni = sorted({int(m.group(1)) for n in nomi if (m := re.match(r"n° dipendenti (\d{4})$", n))})
    if not anni:
        return None, None, None
    a = anni[-1]
    return nomi.get(f"n° dipendenti {a}"), nomi.get(f"n° datori di lavoro {a}"), a


def _confederazioni(r: tuple, nomi: dict[str, int]) -> dict[str, bool]:
    return {S.chiave_confederazione(n): _si(r[j]) for n, j in nomi.items() if n in S.CONFEDERAZIONI and j < len(r)}


def _campi_comuni(r: tuple, nomi: dict[str, int]) -> dict[str, Any]:
    d: dict[str, Any] = {}
    for campo, colonne in (("titolo", ("ccnl titolo",)), ("firmatari_datoriali", ("firmatari datoriali",)),
                           ("firmatari_sindacali", ("firmatari sindacali",))):  # fmt: skip
        j = _colonna(nomi, *colonne)
        if j is not None and j < len(r) and (t := _testo(r[j])):
            d[campo] = t[:500] if campo == "titolo" else t
    altri = [t for n in ("firmatari sindacali su tavolo separato con i soli datoriali",
                         "firmatari sindacali per adesione con i soli datoriali")
             if (j := nomi.get(n)) is not None and j < len(r) and (t := _testo(r[j]))]  # fmt: skip
    if any(n.startswith("firmatari sindacali su tavolo") or n.startswith("firmatari sindacali per adesione") for n in nomi):
        d["firmatari_altri"] = "; ".join(altri) or None
    conf = _confederazioni(r, nomi)
    if conf:
        d["confederazioni"] = conf
        d["principale"] = bool(conf.get(S.SINDACALI_MAGGIORI))
    return d


def _codice(v: Any) -> str | None:
    return S.normalizza_codice(_testo(v)) if v is not None else None


def _data_aggiornamento(wb) -> date | None:
    """«aggiornamento al» della prima scheda (guida al file)."""
    for r in wb.worksheets[0].iter_rows(max_row=30, values_only=True):
        celle = list(r)
        for j, x in enumerate(celle):
            if isinstance(x, str) and "aggiornamento al" in x.lower():
                for y in celle[j + 1:]:
                    if (d := _data(y)) is not None:
                        return d
    return None


def _riepilogo(righe: list[tuple], f: Fonte) -> None:
    i, nomi = _intestazione(righe, ("ccnl id", "status"))
    j_sez, j_stato, j_tipo = nomi.get("settore privato - sottosezione"), nomi["status"], nomi.get("tipo ccnl")
    j_sez = j_sez if j_sez is not None else _colonna(nomi, "settore privato e pubblico - sottosezione", "sottosezione")
    j_dir = nomi.get("dirigenti")
    n = 0
    for r in righe[i + 1:]:
        codice = _codice(r[nomi["ccnl id"]]) if r else None
        if not codice or codice == S.NON_APPLICABILE:
            continue
        d = f.contratti.setdefault(codice, {})
        d.update(_campi_comuni(r, nomi))
        stato = (_testo(r[j_stato]) or "vigente").lower()
        d["stato"] = stato if stato in STATI else stato[:20]
        if j_sez is not None:
            d["sottosezione"] = (_testo(r[j_sez]) or "")[:80] or None
        if j_tipo is not None:
            d["tipo"] = ((_testo(r[j_tipo]) or "").lower()[:40]) or None
        sottosezione = (d.get("sottosezione") or "").lower()
        d["dirigenti"] = (_si(r[j_dir]) if j_dir is not None else False) or "dirigenti" in sottosezione
        d["di_settore_riepilogo"] = sottosezione == SOTTOSEZIONE_SETTORE
        n += 1
    if n < MINIMO_RIEPILOGO:
        raise ErroreFonte(f"Il riepilogo del CNEL ha solo {n} codici (attesi almeno {MINIMO_RIEPILOGO}): file incompleto")


def _settore(righe: list[tuple], f: Fonte) -> None:
    i, nomi = _intestazione(righe, ("ccnl id", "ccnl titolo"))
    j_dip, j_dat, anno = _anno_dipendenti(nomi)
    j_inizio, j_scad = _colonna(nomi, "inizio storia ccnl"), _colonna(nomi, "data scadenza contrattuale")
    codici = set()
    for r in righe[i + 1:]:
        codice = _codice(r[nomi["ccnl id"]]) if r else None
        if not codice:
            continue
        d = f.contratti.setdefault(codice, {})
        d.update(_campi_comuni(r, nomi))
        if j_inizio is not None:
            d["inizio"] = _data(r[j_inizio])
        if j_scad is not None:
            d["scadenza"] = _data(r[j_scad])
        if j_dip is not None:
            d.update(dipendenti=_intero(r[j_dip]), datori=_intero(r[j_dat]) if j_dat is not None else None, anno_dati=anno)
        codici.add(codice)
    if len(codici) < MINIMO_SETTORE:
        raise ErroreFonte(f"L'elenco dei CCNL di settore ha solo {len(codici)} codici (attesi almeno {MINIMO_SETTORE})")
    f.di_settore = (f.di_settore or set()) | codici


def _stazioni_appaltanti(divisioni: list[tuple], sottocategorie: list[tuple], f: Fonte) -> None:
    i, nomi = _intestazione(divisioni, ("ccnl id", "ccnl titolo"))
    j_div = _colonna(nomi, "divisione ateco", "ateco2")
    j_desc = _colonna(nomi, "divisione ateco descrizione", "desc2")
    if j_div is None:
        raise ErroreFonte("Colonna della divisione ATECO non trovata nella scheda «1 - CCNL per Divisione ATECO»")
    j_dip, j_dat, anno = _anno_dipendenti(nomi)
    attivita: dict[tuple[str, str], tuple[int, str | None]] = {}
    per_ccnl: dict[str, set[str]] = {}
    for r in divisioni[i + 1:]:
        codice = _codice(r[nomi["ccnl id"]]) if r else None
        div = _testo(r[j_div]) if codice else None
        if not codice or not div:
            continue
        div = div.zfill(2)[:2]
        d = f.contratti.setdefault(codice, {})
        d.update(_campi_comuni(r, nomi))
        if j_dip is not None and "dipendenti" not in d:
            d.update(dipendenti=_intero(r[j_dip]), datori=_intero(r[j_dat]) if j_dat is not None else None, anno_dati=anno)
        per_ccnl.setdefault(codice, set()).add(div)
        attivita[(codice, div)] = (2, (_testo(r[j_desc]) if j_desc is not None else None) or S.descrizione_divisione(div))
    if sottocategorie:
        i, nomi = _intestazione(sottocategorie, ("ccnl id", "sottocategoria ateco"))
        j_sc = nomi["sottocategoria ateco"]
        j_scd = _colonna(nomi, "sottocategoria ateco descrizione", "sottocategoria ateco desc")
        j_dv = _colonna(nomi, "divisione ateco")
        for r in sottocategorie[i + 1:]:
            codice = _codice(r[nomi["ccnl id"]]) if r else None
            sc = _testo(r[j_sc]) if codice else None
            if not codice or not sc:
                continue
            attivita[(codice, sc[:10])] = (6, (_testo(r[j_scd]) or "")[:500] or None if j_scd is not None else None)
            if j_dv is not None and (dv := _testo(r[j_dv])):
                per_ccnl.setdefault(codice, set()).add(dv.zfill(2)[:2])
            f.contratti.setdefault(codice, {})
    if len(per_ccnl) < MINIMO_SETTORE:
        raise ErroreFonte(f"Il file per le stazioni appaltanti ha solo {len(per_ccnl)} CCNL (attesi almeno {MINIMO_SETTORE})")
    for codice, divs in per_ccnl.items():
        f.contratti[codice]["divisioni_ateco"] = ",".join(sorted(divs))[:400]
    f.attivita = [(c, a, liv, desc) for (c, a), (liv, desc) in sorted(attivita.items())]
    f.di_settore = (f.di_settore or set()) | set(per_ccnl)


def tipo_file(nomi_schede: list[str]) -> str | None:
    schede = [" ".join(n.split()).lower() for n in nomi_schede]
    if any(s.startswith("1 - tutti i codici") for s in schede):
        return "riepilogo"
    if any(s.startswith("1 - ccnl per divisione ateco") for s in schede) and any("ateco 6" in s for s in schede):
        return "stazioni_appaltanti"
    if any(s.startswith("1 - ccnl settore") for s in schede):
        return "settore"
    return None


def leggi_file(nome: str, dati: bytes, fonte: Fonte | None = None) -> Fonte:
    """Aggiunge a [fonte] (o a una nuova) un file Excel del CNEL, riconosciuto dalle schede."""
    import openpyxl

    if len(dati) > MAX_FILE:
        raise ErroreFonte(f"{nome}: file troppo grande")
    if dati[:2] != b"PK":
        raise ErroreFonte(f"{nome}: non è un file Excel (.xlsx) del CNEL")
    f = fonte or Fonte()
    try:
        wb = openpyxl.load_workbook(io.BytesIO(dati), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 - file non valido
        raise ErroreFonte(f"{nome}: file Excel non leggibile ({type(e).__name__})") from e
    try:
        nomi = wb.sheetnames
        tipo = tipo_file(nomi)
        if tipo is None:
            raise ErroreFonte(f"{nome}: non è uno dei file del CNEL usati da AURA (riepilogo dei testi depositati, "
                              "CCNL di settore vigenti, informazioni per le stazioni appaltanti)")  # fmt: skip
        if tipo in f.tipi:
            raise ErroreFonte(f"{nome}: file dello stesso tipo ({tipo}) caricato due volte")

        def scheda(prefisso: str) -> list[tuple]:
            for n in nomi:
                if " ".join(n.split()).lower().startswith(prefisso):
                    return list(wb[n].iter_rows(values_only=True))
            return []

        if tipo == "riepilogo":
            _riepilogo(scheda("1 - tutti i codici"), f)
        elif tipo == "settore":
            _settore(scheda("1 - ccnl settore"), f)
        else:
            _stazioni_appaltanti(scheda("1 - ccnl per divisione ateco"), scheda("2 - coll ccnl e ateco 6"), f)
        d = _data_aggiornamento(wb)
        if d and (f.data is None or d > f.data):
            f.data = d
        f.tipi.append(tipo)
        f.file.append(os.path.basename(nome))
        return f
    finally:
        wb.close()


async def da_cnel(client: httpx.AsyncClient | None = None) -> Fonte:
    """I tre file dal sito del CNEL (circa 1,3 MB in tutto)."""
    proprio = client is None
    client = client or httpx.AsyncClient(timeout=120, follow_redirects=True, headers={"User-Agent": AGENTE})
    try:
        f = Fonte()
        for nome in FILE_CNEL.values():
            r = await client.get(BASE_URL + nome)
            r.raise_for_status()
            if len(r.content) > MAX_FILE:
                raise ErroreFonte(f"{nome}: file troppo grande")
            leggi_file(nome, r.content, f)
        return f
    finally:
        if proprio:
            await client.aclose()


# --------------------------------------------------------------------------- confronto e scrittura

CAMPI = ("titolo", "sottosezione", "tipo", "stato", "dirigenti", "firmatari_datoriali", "firmatari_sindacali",
         "firmatari_altri", "confederazioni", "principale", "inizio", "scadenza", "datori", "dipendenti",
         "anno_dati", "divisioni_ateco")  # fmt: skip
# campi che contano come «modificato» nello storico (non i numeri INPS, che cambiano ogni anno)
CAMPI_SOSTANZIALI = ("titolo", "stato", "firmatari_datoriali", "firmatari_sindacali", "scadenza", "divisioni_ateco")


@dataclass
class Esito:
    contratti: int = 0
    aggiunti: int = 0
    modificati: int = 0
    ritirati: int = 0
    ripristinati: int = 0
    collegamenti: int | None = None

    def come_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


async def applica(sessione, fonte: Fonte, adesso: datetime | None = None) -> Esito:
    """Confronta la fonte con le tabelle e le aggiorna (commit a carico di chi chiama)."""
    adesso = adesso or datetime.now().replace(microsecond=0)
    if not fonte.contratti:
        raise ErroreFonte("I file non contengono CCNL")
    esistenti = {r.codice: r for r in (await sessione.scalars(select(ContrattoCollettivo))).all()}
    esito = Esito()
    nuovi = []
    for codice, campi in fonte.contratti.items():
        valori = {k: v for k, v in campi.items() if k in CAMPI}
        if fonte.di_settore is not None or "di_settore_riepilogo" in campi:
            valori["di_settore"] = bool(campi.get("di_settore_riepilogo")) or codice in (fonte.di_settore or set())
        if fonte.attivita is not None and "divisioni_ateco" not in valori:
            valori["divisioni_ateco"] = None  # non più collegato ad attività ATECO
        r = esistenti.get(codice)
        if r is None:
            if not valori.get("titolo"):
                continue  # codice solo nei collegamenti ATECO, senza titolo: si aspetta il riepilogo
            nuovi.append({
                "codice": codice, "macrosettore": codice[0], "stato": "vigente", "di_settore": False, "dirigenti": False,
                "principale": False, "valido": True, **valori, "versione": fonte.versione[:40],
                "aggiunto_il": adesso, "modificato_il": adesso,
            })  # fmt: skip
            continue
        cambi = {k: v for k, v in valori.items() if getattr(r, k) != v}
        if not r.valido:
            cambi.update(valido=True, ritirato_il=None)
            esito.ripristinati += 1
        if cambi:
            if r.valido and any(k in cambi for k in CAMPI_SOSTANZIALI):
                esito.modificati += 1
            cambi.update(versione=fonte.versione[:40], modificato_il=adesso)
            await sessione.execute(update(ContrattoCollettivo).where(ContrattoCollettivo.codice == codice).values(**cambi))
    if fonte.completa:
        for codice, r in esistenti.items():
            if codice not in fonte.contratti and r.valido:
                await sessione.execute(update(ContrattoCollettivo).where(ContrattoCollettivo.codice == codice).values(
                    valido=False, ritirato_il=adesso, modificato_il=adesso))  # fmt: skip
                esito.ritirati += 1
    elif fonte.di_settore is not None:
        # senza il riepilogo: «di settore» si toglie ai CCNL che non sono più negli elenchi di settore
        for codice, r in esistenti.items():
            if codice not in fonte.contratti and r.di_settore:
                await sessione.execute(update(ContrattoCollettivo).where(ContrattoCollettivo.codice == codice).values(
                    di_settore=False, modificato_il=adesso))  # fmt: skip
    for i in range(0, len(nuovi), 500):
        await sessione.execute(insert(ContrattoCollettivo), nuovi[i:i + 500])
    esito.aggiunti = len(nuovi)
    if fonte.attivita is not None:
        codici = set(esistenti) | {n["codice"] for n in nuovi}
        righe = [{"ccnl": c, "ateco": a, "livello": liv, "descrizione": d} for c, a, liv, d in fonte.attivita if c in codici]
        await sessione.execute(delete(CcnlAteco))
        for i in range(0, len(righe), 1000):
            await sessione.execute(insert(CcnlAteco), righe[i:i + 1000])
        esito.collegamenti = len(righe)
    esito.contratti = int(await sessione.scalar(
        select(func.count()).select_from(ContrattoCollettivo).where(ContrattoCollettivo.valido.is_(True))) or 0)  # fmt: skip
    return esito


async def esegui(sessionmaker, aggiornamento_id: int, *, fonte: Fonte | None = None, client=None) -> AggiornamentoCcnl:
    """Esegue l'aggiornamento `aggiornamento_id`: legge la fonte (se non data), applica, registra l'esito e
    rinfresca la copia in memoria."""
    async with sessionmaker() as s:
        a = await s.get(AggiornamentoCcnl, aggiornamento_id)
        a.stato, a.iniziato_il = "in_corso", datetime.now().replace(microsecond=0)
        await s.commit()
        tipo = a.fonte
    try:
        if fonte is None:
            if tipo != "cnel":
                raise ErroreFonte("I file caricati non sono più disponibili: ricaricarli")
            fonte = await da_cnel(client)
        async with sessionmaker() as s:
            esito = await applica(s, fonte)
            a = await s.get(AggiornamentoCcnl, aggiornamento_id)
            a.stato = "fatto"
            a.versione, a.data_fonte = fonte.versione[:40], fonte.data
            if fonte.file and tipo == "file":
                a.file_nome = ", ".join(fonte.file)[:255]
            a.contratti, a.aggiunti, a.modificati = esito.contratti, esito.aggiunti, esito.modificati
            a.ritirati, a.ripristinati, a.collegamenti = esito.ritirati, esito.ripristinati, esito.collegamenti
            mancanti = [t for t in FILE_CNEL if t not in fonte.tipi]
            a.messaggio = (f"File letti: {', '.join(fonte.tipi)}; non aggiornati i dati di: {', '.join(mancanti)}"
                           if mancanti else None)  # fmt: skip
            a.concluso_il = datetime.now().replace(microsecond=0)
            await s.commit()
        E.imposta(None)  # la copia in memoria si rilegge alla prossima richiesta
        log.info("CCNL aggiornati (%s, %s): %s", tipo, fonte.versione, esito.come_dict())
        return a
    except Exception as e:  # noqa: BLE001 - l'errore resta nello storico
        if isinstance(e, (ErroreFonte, httpx.HTTPError)):
            log.warning("CCNL non aggiornati (%s): %s", tipo, e)
        else:
            log.exception("Errore nell'aggiornamento dei CCNL")
        async with sessionmaker() as s:
            a = await s.get(AggiornamentoCcnl, aggiornamento_id)
            a.stato, a.concluso_il = "errore", datetime.now().replace(microsecond=0)
            a.messaggio = (str(e) if isinstance(e, ErroreFonte) else f"{type(e).__name__}: {e}")[:1000]
            await s.commit()
        return a


# --------------------------------------------------------------------------- pianificazione (worker)

def giorni() -> float:
    try:
        return float(os.environ.get("CCNL_AGGIORNA_GIORNI", "") or GIORNI)
    except ValueError:
        return GIORNI


def _riga(r: AggiornamentoCcnl | None) -> dict | None:
    if r is None:
        return None
    return {k: (v.isoformat() if isinstance(v, (date, datetime)) else v) for k, v in {
        "id": r.id, "fonte": r.fonte, "stato": r.stato, "richiesto_da": r.richiesto_da, "file_nome": r.file_nome,
        "versione": r.versione, "data_fonte": r.data_fonte, "contratti": r.contratti, "aggiunti": r.aggiunti,
        "modificati": r.modificati, "ritirati": r.ritirati, "ripristinati": r.ripristinati,
        "collegamenti": r.collegamenti, "messaggio": r.messaggio, "creato_il": r.creato_il,
        "concluso_il": r.concluso_il}.items()}  # fmt: skip


async def stato(sessione) -> dict[str, Any]:
    """Per il riquadro di Archivi → Aggiornamenti e GET /api/v1/ccnl/stato."""
    n, ultima = (await sessione.execute(select(func.count(), func.max(ContrattoCollettivo.modificato_il)))).one()
    validi = await sessione.scalar(select(func.count()).where(ContrattoCollettivo.valido.is_(True)))
    di_settore = await sessione.scalar(select(func.count()).where(
        ContrattoCollettivo.di_settore.is_(True), ContrattoCollettivo.valido.is_(True)))  # fmt: skip
    collegamenti = await sessione.scalar(select(func.count()).select_from(CcnlAteco))
    righe = (await sessione.scalars(select(AggiornamentoCcnl).order_by(AggiornamentoCcnl.id.desc()).limit(10))).all()
    fatto = next((r for r in righe if r.stato == "fatto"), None)
    in_corso = next((r for r in righe if r.stato in ("in_coda", "in_corso")), None)
    seme = E.dal_seme() if not n else None
    return {
        "contratti": int(n or 0), "validi": int(validi or 0), "di_settore": int(di_settore or 0),
        "collegamenti": int(collegamenti or 0), "modificato_il": ultima.isoformat() if ultima else None,
        "versione": fatto.versione if fatto else (f"{seme.versione}: {len(seme)} CCNL, non ancora scaricati dal CNEL"
                                                  if seme else None),
        "data_fonte": fatto.data_fonte.isoformat() if fatto and fatto.data_fonte else None,
        "ultimo": _riga(righe[0] if righe else None), "in_corso": _riga(in_corso), "storico": [_riga(r) for r in righe],
        "giorni": giorni(), "pagina_cnel": PAGINA_CNEL, "file_cnel": {k: BASE_URL + v for k, v in FILE_CNEL.items()},
        "attribuzione": ATTRIBUZIONE,
    }  # fmt: skip


async def richiedi(sessione, fonte: str, utente: str | None = None, file_nome: str | None = None) -> AggiornamentoCcnl:
    """Mette in coda un aggiornamento (per lo scaricamento: se ce n'è già uno in coda o in corso, quello)."""
    if fonte == "cnel":
        esistente = await sessione.scalar(select(AggiornamentoCcnl).where(
            AggiornamentoCcnl.fonte == "cnel", AggiornamentoCcnl.stato.in_(("in_coda", "in_corso"))).limit(1))  # fmt: skip
        if esistente is not None:
            return esistente
    a = AggiornamentoCcnl(fonte=fonte, stato="in_coda", richiesto_da=utente, file_nome=file_nome)
    sessione.add(a)
    await sessione.flush()
    return a


async def dovuti(sessione, adesso: datetime | None = None) -> list[int]:
    """Aggiornamenti da eseguire ora: lo scaricamento in coda («Aggiorna ora»); quello pianificato se la
    tabella è vuota o l'ultimo riuscito è più vecchio di CCNL_AGGIORNA_GIORNI (dopo un errore si riprova
    fra 12 ore). Crea la riga se serve (commit a carico di chi chiama). Con CCNL_AGGIORNA_GIORNI = 0
    solo quelli chiesti a mano."""
    adesso = adesso or datetime.now()
    in_coda = list((await sessione.scalars(select(AggiornamentoCcnl.id).where(
        AggiornamentoCcnl.stato == "in_coda", AggiornamentoCcnl.fonte == "cnel").order_by(AggiornamentoCcnl.id))).all())  # fmt: skip
    if in_coda or giorni() <= 0:
        return in_coda
    if await sessione.scalar(select(AggiornamentoCcnl.id).where(AggiornamentoCcnl.stato == "in_corso").limit(1)):
        return []
    ultimo = await sessione.scalar(select(AggiornamentoCcnl).where(AggiornamentoCcnl.stato.in_(("fatto", "errore")))
                                   .order_by(AggiornamentoCcnl.id.desc()).limit(1))  # fmt: skip
    vuota = not await sessione.scalar(select(func.count()).select_from(ContrattoCollettivo))
    quando = (ultimo.concluso_il or ultimo.creato_il) if ultimo else None
    if ultimo is None:
        dovuto = True
    elif ultimo.stato == "errore":
        dovuto = quando is None or adesso - quando > RIPROVA
    else:
        dovuto = vuota or quando is None or adesso - quando > timedelta(days=giorni())
    if dovuto:
        return [(await richiedi(sessione, "cnel")).id]
    return []


# --------------------------------------------------------------------------- riga di comando

def _main() -> None:  # pragma: no cover - uso manuale sul server
    import argparse

    from common.db import crea_engine, crea_sessionmaker

    p = argparse.ArgumentParser(description="Carica o aggiorna i CCNL dell'Archivio del CNEL nel database di AURA")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--cnel", action="store_true", help="scarica i tre file dal sito del CNEL")
    g.add_argument("--file", nargs="+", help="file Excel del CNEL già scaricati (uno, due o tre)")
    a = p.parse_args()

    async def principale():
        motore = crea_engine()
        sm = crea_sessionmaker(motore)
        fonte = None
        if a.file:
            fonte = Fonte()
            for percorso in a.file:
                with open(percorso, "rb") as fh:
                    leggi_file(os.path.basename(percorso), fh.read(), fonte)
        async with sm() as s:
            r = await richiedi(s, "file" if fonte else "cnel", "riga di comando",
                               ", ".join(fonte.file)[:255] if fonte else None)  # fmt: skip
            await s.commit()
        r = await esegui(sm, r.id, fonte=fonte)
        print(f"{r.stato}: {r.versione}, {r.contratti} CCNL validi, {r.aggiunti} aggiunti, {r.modificati} modificati, "
              f"{r.ritirati} ritirati, {r.collegamenti} collegamenti ATECO{'; ' + r.messaggio if r.messaggio else ''}")
        await motore.dispose()

    logging.basicConfig(level=logging.INFO)
    asyncio.run(principale())


if __name__ == "__main__":  # pragma: no cover
    _main()
