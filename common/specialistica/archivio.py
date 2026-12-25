r"""Archivio degli atti dell'assistente specialistico in una cartella di rete (18/12/2026).

Decisione dell'utente del 18/12/2026: gli atti degli elenchi si salvano anche come file, in cartelle
gestite da AURA, perché l'assistente funzioni anche se un sito ufficiale non risponde, perché si
possano aprire a mano e perché ci si possa applicare il RAG. Il database resta la fonte di AURA
(spec_fonti, spec_passaggi): l'archivio ne è la copia leggibile, riscritta solo quando il testo cambia.

Dove: la cartella «normativa» di Amministrazione → Configurazione → Percorsi (common/percorsi.py), sotto la cartella
montata (AURA_ARCHIVIO_CONTRATTI); predefinita `NORMATIVA`. Nomenclatura prestabilita:

    NORMATIVA\
      LEGGIMI.txt
      01_Ambiente\                       (NN = ordine dell'argomento / 10)
        INDICE.csv                       (tutte le fonti dell'argomento, anche quelle senza file)
        1_UE\  2_Nazionale\  3_Regionale_Emilia-Romagna\  4_Prassi\  5_Giurisprudenza_e_pareri\  6_Bandi\
          AAAA-MM-GG_SIGLA_NUMERO_Titolo_breve.md     testo vigente (articoli) letto da AURA
          AAAA-MM-GG_SIGLA_NUMERO_Titolo_breve.pdf    documento originale (solo per le fonti senza
                                                      testo su Normattiva/EUR-Lex, es. circolari)
          AAAA-MM-GG_SIGLA_NUMERO_Titolo_breve.json   scheda: estremi, URN, collegamenti, impronta, date
          _abrogate\                     atti abrogati (ultima versione vigente archiviata, se c'era)
          _storico\                      versioni superate: <nome>_fino_al_AAAA-MM-GG.<est>

Un atto che sta in più argomenti ha una copia in ciascuno (le fonti sono per argomento). Le norme
tecniche (UNI, CEI), di cui AURA non ha il testo, compaiono solo in INDICE.csv. Ogni giro (notturno o
«Aggiorna ora») confronta l'impronta del testo (spec_fonti.impronta_testo) con quella della scheda: se
è cambiata la versione precedente va in `_storico` e si scrive la nuova; se l'atto non è più negli
elenchi i suoi file vanno in `_storico`. Lo stato dell'archivio di ogni fonte è in
spec_fonti.dettagli["archivio"]. Scritture atomiche (file temporaneo e rinomina).
"""

from __future__ import annotations

import csv
import io
import json
import logging
import os
import re
import shutil
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from common import percorsi, rete
from common.normattiva import Urn
from common.specialistica import cartella as documenti_ente
from common.specialistica import modelli as M
from common.specialistica.estremi import riconosci
from common.specialistica.indicizza import libera

log = logging.getLogger("common.specialistica.archivio")

CHIAVE_PERCORSO = "normativa"
STORICO = "_storico"
ABROGATE = "_abrogate"
INDICE = "INDICE.csv"
LEGGIMI = "LEGGIMI.txt"
MAX_NOME = 120
MAX_ORIGINALE = 30 * 1024 * 1024
ESTENSIONI_ORIGINALE = (".pdf", ".doc", ".docx", ".odt", ".rtf", ".xls", ".xlsx")
UTENTE_AGENTE = "AURA-assistente-specialistico/1.0 (+ufficio tecnico)"
ATTRIBUZIONE_NORMATTIVA = ("Fonte: Normattiva (https://www.normattiva.it), Istituto Poligrafico e Zecca dello "
                           "Stato, licenza CC BY 4.0. Il testo non ha valore ufficiale: fa fede la Gazzetta Ufficiale.")  # fmt: skip

LIVELLI = {
    "ue": "1_UE",
    "nazionale": "2_Nazionale",
    "regionale": "3_Regionale",
    "prassi": "4_Prassi",
    "giurisprudenza": "5_Giurisprudenza_e_pareri",
    "bandi": "6_Bandi",
}
SIGLE = {
    "legge": "L", "decreto_legislativo": "DLGS", "decreto_legge": "DL", "dpr": "DPR", "dpcm": "DPCM", "dm": "DM",
    "di": "DI", "regio_decreto": "RD", "regolamento_ue": "REG_UE", "direttiva_ue": "DIR_UE", "decisione_ue": "DEC_UE",
    "legge_regionale": "LR", "regolamento_regionale": "RR", "dgr": "DGR", "delibera_assemblea_legislativa": "DAL",
    "determinazione_regionale": "DET", "piano_regionale": "PIANO", "circolare": "CIRC", "linee_guida": "LG",
    "norma_tecnica": "NT", "circolare_vvf": "CIRC_VVF", "prassi": "PRASSI", "parere_mit": "PARERE_MIT",
    "parere_anac": "PARERE_ANAC", "sentenza_corte_conti": "SENT_CDC", "sentenza_cassazione": "SENT_CASS",
    "sentenza_consiglio_stato": "SENT_CDS", "regola_tecnica_gse": "GSE", "bando": "BANDO",
}  # fmt: skip
PRASSI = ("circolare", "linee_guida", "circolare_vvf", "prassi", "regola_tecnica_gse")
_NON_AMMESSI = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_NUMERO = re.compile(r"\bn\.\s*([\w./-]+)", re.IGNORECASE)


# --- nomi ---------------------------------------------------------------------------------------


def nome_sicuro(testo: str, massimo: int = MAX_NOME) -> str:
    """Nome di file o cartella ammesso su una condivisione Windows (niente caratteri di controllo,
    né < > : " / \\ | ? *, né punti o spazi in fondo)."""
    t = unicodedata.normalize("NFC", testo or "")
    t = _NON_AMMESSI.sub(" ", t)
    t = re.sub(r"\s+", "_", t.strip())
    t = re.sub(r"_+", "_", t)
    return t[:massimo].rstrip(" ._") or "senza_nome"


def cartella_argomento(a: M.SpecArgomento) -> str:
    numero = a.ordine // 10 if a.ordine and a.ordine % 10 == 0 else (a.ordine or 0)
    return f"{max(1, numero):02d}_{nome_sicuro(a.nome, 60)}"


def livello(f: M.SpecFonte, nome_regione: str | None = None) -> str:
    if f.tipo == M.BANDO:
        return LIVELLI["bandi"]
    if f.tipo.startswith(("sentenza_", "parere_")):
        return LIVELLI["giurisprudenza"]
    if f.regione:
        return f"{LIVELLI['regionale']}_{nome_sicuro(nome_regione or f.regione.replace('_', ' ').title(), 40)}"
    if f.celex or f.ambito == M.UE or f.tipo.endswith("_ue"):
        return LIVELLI["ue"]
    if f.categoria == M.DOCUMENTO or f.tipo in PRASSI:
        return LIVELLI["prassi"]
    return LIVELLI["nazionale"]


def _data_e_numero(f: M.SpecFonte) -> tuple[str, str]:
    data = f.data or ""
    numero = ""
    if f.urn:
        try:
            u = Urn.parse(f.urn)
            data = data or u.data
            numero = u.numero or ""
        except ValueError:
            pass
    if not data or not numero:
        e = riconosci(f.estremi)
        if e is not None:
            data = data or e.data or e.anno or ""
            numero = numero or (e.numero or "")
    if not numero and (m := _NUMERO.search(f.estremi or "")):
        numero = m.group(1).rstrip(".,")
    return data, numero


def nome_base(f: M.SpecFonte) -> str:
    """AAAA-MM-GG_SIGLA_NUMERO_Titolo_breve (le parti che mancano si saltano)."""
    data, numero = _data_e_numero(f)
    sigla = SIGLE.get(f.tipo, nome_sicuro(f.tipo.upper(), 20))
    breve = f.breve or f.titolo or f.estremi or ""
    parole = re.findall(r"[0-9A-Za-zÀ-ÿ]+", breve)
    titolo = "_".join(parole[:10])
    parti = [p for p in (data, sigla, nome_sicuro(numero.replace("/", "-"), 20) if numero else "", titolo) if p]
    return nome_sicuro("_".join(parti))


# --- contenuto ----------------------------------------------------------------------------------


def url_normattiva(urn: str) -> str:
    return f"https://www.normattiva.it/uri-res/N2Ls?{urn}"


def testo_markdown(f: M.SpecFonte, passaggi: list[M.SpecPassaggio], argomento: str) -> str:
    righe = [f"# {f.estremi}", ""]
    if f.titolo:
        righe += [f.titolo, ""]
    stato = "abrogato" + (f" (sostituito da {f.sostituito_da})" if f.sostituito_da else "") if f.stato == M.ABROGATO else f.stato
    righe.append(f"- Stato: {stato}")
    if f.urn:
        righe.append(f"- Normattiva: {url_normattiva(f.urn)}")
    if f.celex:
        righe.append(f"- EUR-Lex: https://eur-lex.europa.eu/legal-content/IT/TXT/?uri=CELEX:{f.celex}")
    if f.url:
        righe.append(f"- Indirizzo: {f.url}")
    righe.append(f"- Argomento: {argomento}")
    if f.testo_aggiornato_il:
        righe.append(f"- Testo aggiornato in AURA il: {f.testo_aggiornato_il:%d/%m/%Y}")
    if f.ultimo_controllo:
        righe.append(f"- Ultimo controllo: {f.ultimo_controllo:%d/%m/%Y %H:%M}")
    if f.urn and (f.dettagli or {}).get("normattiva") in ("vigente", "abrogato"):
        righe.append(f"- {ATTRIBUZIONE_NORMATTIVA}")
    righe += ["", "---", ""]
    for p in passaggi:
        if p.riferimento == "scheda":
            continue
        righe += [f"## {p.riferimento}", "", p.testo.strip(), ""]
    return "\n".join(righe).rstrip() + "\n"


def scheda_json(f: M.SpecFonte, argomento: str, file: list[str], adesso: datetime) -> str:
    d = {
        "estremi": f.estremi, "titolo": f.titolo, "tipo": f.tipo, "categoria": f.categoria, "stato": f.stato,
        "sostituito_da": f.sostituito_da, "urn": f.urn, "celex": f.celex, "url": f.url,
        "normattiva": url_normattiva(f.urn) if f.urn else None, "fonte": f.fonte, "argomento": argomento,
        "regione": f.regione or None, "etichette": f.etichette or [], "chiave": f.chiave, "id": f.id,
        "origine": f.origine, "raccoglitore": f.raccoglitore, "impronta_testo": f.impronta_testo,
        "testo_aggiornato_il": f.testo_aggiornato_il.isoformat() if f.testo_aggiornato_il else None,
        "ultimo_controllo": f.ultimo_controllo.isoformat() if f.ultimo_controllo else None,
        "archiviato_il": adesso.isoformat(), "file": file,
    }  # fmt: skip
    return json.dumps(d, ensure_ascii=False, indent=2) + "\n"


# --- file ---------------------------------------------------------------------------------------


def scrivi(percorso: Path, contenuto: str | bytes) -> None:
    """Scrittura atomica: file temporaneo nella stessa cartella, poi rinomina."""
    percorso.parent.mkdir(parents=True, exist_ok=True)
    tmp = percorso.with_name(f".{percorso.name}.tmp")
    if isinstance(contenuto, str):
        tmp.write_text(contenuto, encoding="utf-8", newline="\r\n" if percorso.suffix in (".txt", ".csv") else "\n")
    else:
        tmp.write_bytes(contenuto)
    os.replace(tmp, percorso)


def scrivi_se_diverso(percorso: Path, contenuto: str) -> bool:
    try:
        if percorso.read_text(encoding="utf-8").replace("\r\n", "\n") == contenuto.replace("\r\n", "\n"):
            return False
    except OSError:
        pass
    scrivi(percorso, contenuto)
    return True


def al_storico(cartella: Path, nomi: list[str], giorno: date) -> int:
    """Sposta i file nella sottocartella _storico con il suffisso _fino_al_AAAA-MM-GG."""
    n = 0
    for nome in nomi:
        sorgente = cartella / nome
        if not sorgente.is_file():
            continue
        p = PurePosixPath(nome)
        destinazione = cartella / STORICO / f"{p.stem}_fino_al_{giorno.isoformat()}{p.suffix}"
        i = 2
        while destinazione.exists():
            destinazione = cartella / STORICO / f"{p.stem}_fino_al_{giorno.isoformat()}_{i}{p.suffix}"
            i += 1
        destinazione.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(sorgente), str(destinazione))
        n += 1
    return n


def _estensione_originale(url: str | None) -> str | None:
    if not url:
        return None
    est = PurePosixPath(urlsplit(url).path).suffix.lower()
    return est if est in ESTENSIONI_ORIGINALE else None


@dataclass
class Esito:
    scritti: int = 0
    invariati: int = 0
    storico: int = 0
    originali: int = 0
    senza_testo: int = 0
    errori: list[str] = field(default_factory=list)

    def come_dict(self) -> dict:
        return {"scritti": self.scritti, "invariati": self.invariati, "storico": self.storico,
                "originali": self.originali, "senza_testo": self.senza_testo, "errori": len(self.errori)}  # fmt: skip


LEGGIMI_TESTO = """ARCHIVIO DELLA NORMATIVA DELL'ASSISTENTE SPECIALISTICO DI AURA
==============================================================

Questa cartella è scritta da AURA (giro notturno e «Aggiorna ora» dell'assistente specialistico).
Non modificare né spostare i file scritti da AURA (quelli elencati in INDICE.csv con il loro .json):
AURA li riscrive quando il testo cambia. Si possono aprire e copiare.

Documenti dell'ente: nella cartella di un argomento (anche in sottocartelle vostre) potete mettere
documenti vostri (PDF con testo, DOCX, ODT, TXT, MD, HTML), per esempio norme tecniche di cui l'ente ha
la licenza, guide o manuali. AURA non li tocca: li legge al giro successivo e l'assistente li usa con
«Integra con il RAG» (non come fonti ufficiali). Se li togliete o li spostate, AURA li dimentica.

Struttura:
  NN_Argomento\\                    un argomento dell'assistente (Archivi -> Argomenti)
    INDICE.csv                       tutte le fonti dell'argomento (si apre con Excel), anche quelle senza file
    1_UE\\                           regolamenti e direttive dell'Unione europea (testo da EUR-Lex)
    2_Nazionale\\                    leggi e decreti dello Stato (testo vigente da Normattiva)
    3_Regionale_<Regione>\\          leggi, regolamenti e delibere regionali
    4_Prassi\\                       circolari, linee guida, regole tecniche, chiarimenti
    5_Giurisprudenza_e_pareri\\      sentenze e pareri
    6_Bandi\\                        bandi per gli enti pubblici
      _abrogate\\                    atti abrogati (ultima versione vigente archiviata, se c'era)
      _storico\\                     versioni superate (<nome>_fino_al_AAAA-MM-GG)

Nomi dei file: AAAA-MM-GG_SIGLA_NUMERO_Titolo_breve con
  .md    testo letto da AURA (articoli vigenti), si apre con il Blocco note o un editor Markdown
  .pdf   documento originale (solo per le fonti senza testo su Normattiva o EUR-Lex)
  .json  scheda: estremi, URN, collegamenti, impronta del testo, date di aggiornamento e di controllo

Sigle: L legge, DLGS decreto legislativo, DL decreto-legge, DPR, DPCM, DM decreto ministeriale,
DI decreto interministeriale, RD regio decreto, REG_UE / DIR_UE atti UE, LR legge regionale,
RR regolamento regionale, DGR delibera di Giunta regionale, CIRC circolare, CIRC_VVF circolare dei
Vigili del fuoco, LG linee guida, PRASSI altri documenti, PARERE_*, SENT_* sentenze, BANDO.

I testi di Normattiva non hanno valore ufficiale: fa fede la Gazzetta Ufficiale.
"""


class Archivio:
    def __init__(self, http=None, oggi: date | None = None, scarica_originali: bool = True, fase=None, avanza=None,
                 indicizzatore=None):  # fmt: skip
        self.http = http
        self.indicizzatore = indicizzatore  # con l'indicizzatore si leggono anche i documenti dell'ente (cartella.py)
        self.oggi = oggi or date.today()
        self.scarica_originali = scarica_originali
        self.fase = fase or (lambda _testo: None)  # avanzamento del giro (Giro.fase)
        self.avanza = avanza or (lambda *_a, **_k: None)  # contatore del giro (Giro.avanza)

    async def radice(self, db: AsyncSession, ente_id: str) -> Path | None:
        """Cartella dell'archivio, o None se la cartella montata non c'è (es. non montata)."""
        if not percorsi.radice().is_dir():
            return None
        return await percorsi.percorso_ente(db, ente_id, CHIAVE_PERCORSO)

    async def _originale(self, url: str) -> bytes | None:
        if self.http is None or not self.scarica_originali:
            return None
        if self.indicizzatore is not None:
            await self.indicizzatore._robots(url)
        r = await rete.scarica(self.http, url, timeout=60, max_byte=MAX_ORIGINALE,
                               intestazioni={"User-Agent": UTENTE_AGENTE})  # fmt: skip
        if r.stato >= 400:
            raise ValueError(f"documento originale: HTTP {r.stato}")
        return r.contenuto

    async def aggiorna(self, db: AsyncSession, ente_id: str) -> dict:
        """Allinea la cartella alle fonti dell'ente; le schede stanno in dettagli. Salva atto per atto: nessuna transazione
        resta aperta durante gli scarichi (indicizza.libera)."""
        esito = Esito()
        radice = await self.radice(db, ente_id)
        if radice is None:
            return {"saltato": "cartella montata non raggiungibile (AURA_ARCHIVIO_CONTRATTI)"}
        adesso = datetime.now().replace(microsecond=0)
        radice.mkdir(parents=True, exist_ok=True)
        scrivi_se_diverso(radice / LEGGIMI, LEGGIMI_TESTO)
        argomenti = (await db.scalars(select(M.SpecArgomento).where(
            M.SpecArgomento.ente_id == ente_id).order_by(M.SpecArgomento.ordine))).all()  # fmt: skip
        regioni = {r.codice: r.nome for r in (await db.scalars(select(M.SpecRegione).where(
            M.SpecRegione.ente_id == ente_id))).all()}  # fmt: skip
        documenti: dict = {}
        self.avanza(totale=await db.scalar(select(func.count()).select_from(M.SpecFonte).where(
            M.SpecFonte.ente_id == ente_id, M.SpecFonte.argomento_id.in_([a.id for a in argomenti] or [""]))))  # fmt: skip
        await libera(db)
        fatti = 0
        for argomento_id in [a.id for a in argomenti]:
            a = await db.get(M.SpecArgomento, argomento_id, populate_existing=True)
            if a is None:
                continue
            nome, codice = a.nome, a.codice
            cartella_a = self._cartella_argomento(radice, a)
            if self.indicizzatore is not None and a.attivo and cartella_a.is_dir():
                # documenti messi dall'utente nella cartella dell'argomento, per «Integra con il RAG»
                try:
                    r = await documenti_ente.aggiorna(db, ente_id, radice, {a.id: cartella_a}, self.indicizzatore, self.fase)
                except Exception as e:  # noqa: BLE001 - i documenti dell'ente non fermano l'archivio
                    log.warning("Documenti della cartella %s non letti: %s", cartella_a, e)
                    r = {"errori": 1, "errori_dettaglio": [f"{cartella_a.name}: {e or type(e).__name__}"]}
                    await db.rollback()
                    a = await db.get(M.SpecArgomento, argomento_id, populate_existing=True)
                for k, v in r.items():
                    if k == "errori_dettaglio":
                        esito.errori += [f"documenti {x}" for x in v]
                    else:
                        documenti[k] = documenti.get(k, 0) + v
            fonti = (await db.scalars(select(M.SpecFonte.id).where(
                M.SpecFonte.ente_id == ente_id, M.SpecFonte.argomento_id == argomento_id)
                .order_by(M.SpecFonte.regione, M.SpecFonte.chiave))).all()  # fmt: skip
            usati: dict[str, set[str]] = {}
            indice: list[dict] = []
            for i, fonte_id in enumerate(fonti, 1):
                # riletta adesso: nel frattempo può essere stata corretta o tolta dall'interfaccia
                f = await db.get(M.SpecFonte, fonte_id, populate_existing=True)
                fatti += 1
                if f is None:
                    continue
                chiave = f.chiave
                self.fase(f"archivio dei file: {nome} {i}/{len(fonti)}")
                self.avanza(f"{nome}: {f.estremi or chiave}", fatti=fatti - 1)
                try:
                    voce = await self._fonte(db, f, a, cartella_a, regioni, usati, adesso, esito)
                    await libera(db)
                except Exception as e:  # noqa: BLE001 - una fonte non ferma l'archivio
                    log.warning("Archivio: fonte %s non archiviata: %s", chiave, e)
                    esito.errori.append(f"{codice}/{chiave}: {e or type(e).__name__}")
                    await db.rollback()
                    a = await db.get(M.SpecArgomento, argomento_id, populate_existing=True)
                    continue
                if voce is not None:
                    indice.append(voce)
            if indice or cartella_a.exists():
                self._indice(cartella_a, indice)
        return {**esito.come_dict(), "cartella": str(radice), "documenti_ente": documenti or None,
                "errori_dettaglio": esito.errori[:20]}

    def _cartella_argomento(self, radice: Path, a: M.SpecArgomento) -> Path:
        """Cartella dell'argomento; se l'argomento è stato rinominato, la vecchia (stesso numero) si rinomina."""
        nome = cartella_argomento(a)
        cartella = radice / nome
        if not cartella.exists():
            prefisso = nome.split("_", 1)[0] + "_"
            vecchie = [p for p in radice.iterdir() if p.is_dir() and p.name.startswith(prefisso) and p.name != nome] \
                if radice.exists() else []  # fmt: skip
            if len(vecchie) == 1:
                vecchie[0].rename(cartella)
        return cartella

    async def _fonte(self, db: AsyncSession, f: M.SpecFonte, a: M.SpecArgomento, cartella_a: Path,
                     regioni: dict[str, str], usati: dict[str, set[str]], adesso: datetime,
                     esito: Esito) -> dict | None:  # fmt: skip
        if f.origine == M.CARTELLA:
            # documento messo dall'utente nella cartella: AURA non lo scrive né lo sposta, lo elenca soltanto
            if f.valido_al is not None:
                return None
            return {"livello": "Documenti dell'ente", "estremi": f.estremi, "titolo": f.breve or "", "stato": "documento",
                    "tipo": f.tipo, "file": (f.dettagli or {}).get("cartella", {}).get("percorso", ""), "urn": "",
                    "celex": "", "indirizzo": "",
                    "testo_aggiornato_il": f"{f.testo_aggiornato_il:%Y-%m-%d}" if f.testo_aggiornato_il else ""}  # fmt: skip
        dettagli = dict(f.dettagli or {})
        prima = dict(dettagli.get("archivio") or {})
        valida = f.valido_al is None and f.confermata and a.attivo
        if not valida:
            # tolta dagli elenchi, non confermata o argomento spento: i file vanno nello storico
            if prima.get("cartella") and not prima.get("rimossa"):
                esito.storico += al_storico(cartella_a.parent / prima["cartella"], prima.get("file") or [], self.oggi)
                f.dettagli = {**dettagli, "archivio": {**prima, "rimossa": True, "il": adesso.isoformat()}}
            return None
        liv = livello(f, regioni.get(f.regione))
        relativa = f"{cartella_a.name}/{liv}" + (f"/{ABROGATE}" if f.stato == M.ABROGATO else "")
        voce = {"livello": liv, "estremi": f.estremi, "titolo": f.titolo or "", "stato": f.stato, "tipo": f.tipo,
                "file": "", "urn": f.urn or "", "celex": f.celex or "", "indirizzo": f.url or "",
                "testo_aggiornato_il": f"{f.testo_aggiornato_il:%Y-%m-%d}" if f.testo_aggiornato_il else ""}  # fmt: skip
        if f.tipo == "norma_tecnica":
            return voce  # nessun testo in AURA: solo nell'indice
        passaggi = (await db.scalars(select(M.SpecPassaggio).where(M.SpecPassaggio.fonte_id == f.id)
                                     .order_by(M.SpecPassaggio.ordine))).all()  # fmt: skip
        con_testo = [p for p in passaggi if p.riferimento != "scheda"]
        est_originale = _estensione_originale(f.url) if not (f.dettagli or {}).get("normattiva") == "vigente" else None
        if not con_testo and not est_originale:
            esito.senza_testo += 1
            if prima.get("cartella") and not prima.get("rimossa"):
                self._senza_piu_testo(f, prima, dettagli, cartella_a, relativa, adesso, esito)
                voce["file"] = (f.dettagli or {}).get("archivio", {}).get("file_indice", "")
            return voce
        base = nome_base(f)
        occupati = usati.setdefault(relativa, set())
        if base in occupati:
            base = f"{base[: MAX_NOME - 7]}_{f.id[:6]}"
        occupati.add(base)
        cartella = cartella_a.parent / relativa
        nomi = ([f"{base}.md"] if con_testo else []) + ([f"{base}{est_originale}"] if est_originale else []) + [f"{base}.json"]
        voce["file"] = f"{relativa}/{nomi[0]}"
        stesso_posto = prima.get("cartella") == relativa and prima.get("base") == base
        presenti = all((cartella / n).is_file() for n in nomi)
        if stesso_posto and presenti and prima.get("impronta") == f.impronta_testo and not prima.get("rimossa"):
            esito.invariati += 1
            return voce
        # il testo è cambiato (o l'atto ha cambiato posto/nome): la versione di prima nello storico
        if prima.get("cartella") and not prima.get("rimossa"):
            vecchia = cartella_a.parent / prima["cartella"]
            vecchi = prima.get("file") or []
            if prima.get("impronta") == f.impronta_testo and not stesso_posto:
                for n in vecchi:  # stesso testo, altro posto: si sposta e basta
                    sorgente = vecchia / n
                    if sorgente.is_file():
                        cartella.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(sorgente), str(cartella / n.replace(prima.get("base", ""), base, 1)))
            else:
                esito.storico += al_storico(vecchia, vecchi, self.oggi)
        if con_testo:
            scrivi(cartella / f"{base}.md", testo_markdown(f, passaggi, a.nome))
        if est_originale:
            await libera(db)
            try:
                contenuto = await self._originale(f.url)
                if contenuto:
                    scrivi(cartella / f"{base}{est_originale}", contenuto)
                    esito.originali += 1
                elif not (cartella / f"{base}{est_originale}").is_file():
                    nomi.remove(f"{base}{est_originale}")
            except (rete.UrlNonConsentito, ValueError, OSError) as e:
                esito.errori.append(f"{a.codice}/{f.chiave}: {e}")
                if not (cartella / f"{base}{est_originale}").is_file():
                    nomi.remove(f"{base}{est_originale}")
            except Exception as e:  # noqa: BLE001 - es. errori di rete di httpx
                esito.errori.append(f"{a.codice}/{f.chiave}: {e or type(e).__name__}")
                if not (cartella / f"{base}{est_originale}").is_file():
                    nomi.remove(f"{base}{est_originale}")
            if not con_testo and len(nomi) == 1:  # né testo né originale: solo nell'indice
                esito.senza_testo += 1
                voce["file"] = ""
                return voce
            voce["file"] = f"{relativa}/{nomi[0]}"
        scrivi(cartella / f"{base}.json", scheda_json(f, a.nome, nomi[:-1], adesso))
        f.dettagli = {**dettagli, "archivio": {"cartella": relativa, "base": base, "file": nomi,
                                               "impronta": f.impronta_testo, "il": adesso.isoformat()}}  # fmt: skip
        esito.scritti += 1
        return voce

    def _senza_piu_testo(self, f: M.SpecFonte, prima: dict, dettagli: dict, cartella_a: Path, relativa: str,
                         adesso: datetime, esito: Esito) -> None:  # fmt: skip
        """L'atto archiviato non ha più testo vigente: se è abrogato la sua ultima versione vigente va in
        _abrogate (si tiene per consultazione), altrimenti nello storico."""
        vecchia = cartella_a.parent / prima["cartella"]
        nomi = [n for n in prima.get("file") or [] if (vecchia / n).is_file()]
        if f.stato == M.ABROGATO and nomi:
            destinazione = cartella_a.parent / relativa
            if destinazione != vecchia:
                destinazione.mkdir(parents=True, exist_ok=True)
                for n in nomi:
                    shutil.move(str(vecchia / n), str(destinazione / n))
            f.dettagli = {**dettagli, "archivio": {**prima, "cartella": relativa, "file_indice": f"{relativa}/{nomi[0]}",
                                                   "senza_testo_vigente": True, "il": adesso.isoformat()}}  # fmt: skip
            return
        esito.storico += al_storico(vecchia, nomi, self.oggi)
        f.dettagli = {**dettagli, "archivio": {**prima, "rimossa": True, "il": adesso.isoformat()}}

    def _indice(self, cartella_a: Path, voci: list[dict]) -> None:
        cartella_a.mkdir(parents=True, exist_ok=True)
        buf = io.StringIO()
        colonne = ["livello", "estremi", "titolo", "stato", "tipo", "file", "urn", "celex", "indirizzo",
                   "testo_aggiornato_il"]  # fmt: skip
        w = csv.DictWriter(buf, fieldnames=colonne, delimiter=";", lineterminator="\n")
        w.writeheader()
        for v in sorted(voci, key=lambda x: (x["livello"], x["file"] or "~", x["estremi"])):
            w.writerow(v)
        scrivi_se_diverso(cartella_a / INDICE, "\ufeff" + buf.getvalue())
