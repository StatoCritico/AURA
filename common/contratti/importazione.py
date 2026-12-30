"""Importazione ed esportazione degli operatori economici (tabella `operatori`):
CSV, xlsx o ods dal pulsante "Importa operatori" dell'app; l'esportazione (routers/contratti.py)
ha le stesse colonne.

Le reimportazioni non duplicano: gli operatori si riconoscono da partita IVA, codice fiscale o
denominazione. Le righe nuove hanno origine "aura"; i campi vuoti non cancellano quelli presenti;
nessuna riga si cancella (regole di common/dati_ente/scrittura.py).
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from collections.abc import Iterable, Iterator
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import Boolean, Date, Integer, Numeric, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.contratti import codice_vigente
from common.dati_ente.modelli import CodiceAppalti
from common.dati_ente import scrittura
from common.dati_ente.modelli import TIPI_OPERATORE, Operatore
from common.patrimonio import fogli

# --- Lettura dei file ------------------------------------------------------------------------


def normalizza_intestazione(testo: str) -> str:
    """"Ragione Sociale " -> "ragione_sociale", "P.IVA" -> "p_iva", "Città" -> "citta"."""
    t = unicodedata.normalize("NFKD", str(testo or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", t.lower()).strip("_")


def _decodifica(contenuto: bytes) -> str:
    for codifica in ("utf-8-sig", "cp1252"):
        try:
            return contenuto.decode(codifica)
        except UnicodeDecodeError:
            continue
    return contenuto.decode("latin-1")


def leggi_csv(contenuto: bytes) -> list[dict[str, str]]:
    """Righe di un CSV (separatore ; , o tab riconosciuto, UTF-8 o Windows-1252) come
    dizionari con le intestazioni originali."""
    testo = _decodifica(contenuto)
    if not testo.strip():
        return []
    prima = testo.splitlines()[0]
    separatore = max((";", ",", "\t"), key=prima.count)
    lettore = csv.DictReader(io.StringIO(testo), delimiter=separatore)
    return [{(k or "").strip(): fogli.senza_apostrofo(v or "").strip() for k, v in r.items() if k is not None} for r in lettore]


def leggi_xlsx(contenuto: bytes, foglio: str | None = None) -> list[dict[str, str]]:
    """Righe del primo foglio (o di [foglio]) di un xlsx: la prima riga sono le intestazioni."""
    from openpyxl import load_workbook

    libro = load_workbook(io.BytesIO(contenuto), read_only=True, data_only=True)
    ws = libro[foglio] if foglio else libro.worksheets[0]
    return _dizionari(ws.iter_rows(values_only=True))


def _dizionari(righe: Iterator[Iterable]) -> list[dict[str, str]]:
    """Righe di un foglio (la prima con le intestazioni) come dizionari di testi."""
    try:
        intestazioni = [str(x).strip() if x is not None else "" for x in next(righe)]
    except StopIteration:
        return []
    risultato = []
    for valori in righe:
        if valori is None or all(v in (None, "") for v in valori):
            continue
        riga = {}
        for nome, v in zip(intestazioni, valori, strict=False):
            if not nome:
                continue
            if isinstance(v, datetime):
                v = v.date().isoformat()
            elif isinstance(v, date):
                v = v.isoformat()
            riga[nome] = "" if v is None else str(v).strip()
        risultato.append(riga)
    return risultato


def leggi_tabella(contenuto: bytes, nome_file: str, foglio: str | None = None) -> list[dict[str, str]]:
    if nome_file.lower().endswith((".xlsx", ".xlsm")):
        return leggi_xlsx(contenuto, foglio)
    if nome_file.lower().endswith(".ods"):
        titoli, righe = fogli.leggi(contenuto, nome_file, foglio)
        return _dizionari(iter([titoli, *righe]))
    return leggi_csv(contenuto)


# --- Conversione dei valori -------------------------------------------------------------------


def a_data(valore: Any) -> date | None:
    """"31/12/2024", "2024-12-31", "2024-12-31T10:00:00(.000Z)" -> date."""
    if valore in (None, ""):
        return None
    if isinstance(valore, datetime):
        return valore.date()
    if isinstance(valore, date):
        return valore
    t = str(valore).strip()
    for formato in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(t[:10] if formato == "%Y-%m-%d" else t, formato).date()
        except ValueError:
            continue
    raise ValueError(f"data non valida: {t}")


def a_decimale(valore: Any) -> Decimal | None:
    """"1.234,56", "1234,56", "1234.56", "€ 1.000" -> Decimal."""
    if valore in (None, ""):
        return None
    if isinstance(valore, int | float | Decimal):
        return Decimal(str(valore))
    t = re.sub(r"[^\d,.\-]", "", str(valore))
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", t):  # "1.000", "1.000.000": migliaia all'italiana
        t = t.replace(".", "")
    try:
        return Decimal(t)
    except InvalidOperation as e:
        raise ValueError(f"importo non valido: {valore}") from e


def a_intero(valore: Any) -> int | None:
    if valore in (None, ""):
        return None
    d = a_decimale(valore)
    return int(d) if d is not None else None


def a_booleano(valore: Any) -> bool | None:
    if valore in (None, ""):
        return None
    return str(valore).strip().lower() in ("1", "true", "si", "sì", "vero", "x", "yes", "y")


def converti(modello, campo: str, valore: Any) -> Any:
    """Valore di testo convertito nel tipo della colonna [campo] di [modello]."""
    tipo = modello.__table__.c[campo].type
    if isinstance(tipo, Date):
        return a_data(valore)
    if isinstance(tipo, Numeric):
        return a_decimale(valore)
    if isinstance(tipo, Integer):
        return a_intero(valore)
    if isinstance(tipo, Boolean):
        return a_booleano(valore)
    t = None if valore in (None, "") else str(valore).strip()
    lunghezza = getattr(tipo, "length", None)
    if t is not None and lunghezza and len(t) > lunghezza:
        raise ValueError(f"{campo} troppo lungo ({len(t)} caratteri, massimo {lunghezza})")
    return t


# --- Operatori economici ---------------------------------------------------------------------

# colonne della tabella operatori scritte dall'importazione e dall'esportazione
COLONNE_OPERATORI = (
    "denominazione", "tipo", "partita_iva", "codice_fiscale", "pec", "indirizzo", "localita",
    "ordine_professionale", "numero_iscrizione", "note",
)  # fmt: skip

# intestazioni riconosciute (normalizzate) -> campo
_ALIAS_OPERATORI = {
    "denominazione": "denominazione", "ragione_sociale": "denominazione", "nome": "denominazione",
    "operatore": "denominazione", "operatore_economico": "denominazione", "ditta": "denominazione",
    "tipo": "tipo", "tipologia": "tipo",
    "cf": "codice_fiscale", "c_f": "codice_fiscale", "codice_fiscale": "codice_fiscale",
    "piva": "partita_iva", "p_iva": "partita_iva", "partita_iva": "partita_iva", "p_i": "partita_iva",
    "iva": "partita_iva", "indirizzo": "indirizzo", "sede": "indirizzo", "sede_legale": "indirizzo",
    "via": "indirizzo", "comune": "localita", "citta": "localita", "localita": "localita", "pec": "pec",
    "ordine_professionale": "ordine_professionale", "ordine": "ordine_professionale",
    "numero_iscrizione": "numero_iscrizione", "iscrizione": "numero_iscrizione", "note": "note",
}  # fmt: skip


def pulisci_piva(valore: str | None) -> str | None:
    if not valore:
        return None
    t = re.sub(r"[\s.\-]", "", valore).upper()
    if t.startswith("IT") and len(t) == 13:
        t = t[2:]
    return t or None


def pulisci_cf(valore: str | None) -> str | None:
    if not valore:
        return None
    return re.sub(r"\s", "", valore).upper() or None


def tipo_predefinito(dati: dict[str, Any]) -> str:
    """impresa, salvo un codice fiscale di persona senza partita IVA (professionista)."""
    cf = dati.get("codice_fiscale") or ""
    return "professionista" if len(cf) == 16 and not dati.get("partita_iva") else "impresa"


def valida_operatore(dati: dict[str, Any]) -> str | None:
    """Motivo per cui i dati dell'operatore non vanno bene, None se vanno bene (vincoli CHECK
    della tabella operatori: partita IVA di 11 cifre, tipo impresa/professionista/ente)."""
    if not (dati.get("denominazione") or "").strip():
        return "denominazione mancante"
    piva, cf = dati.get("partita_iva"), dati.get("codice_fiscale")
    if piva and not re.fullmatch(r"\d{11}", piva):
        return f"partita IVA non valida: {piva}"
    if cf and not re.fullmatch(r"[A-Z0-9]{16}|\d{11}", cf):
        return f"codice fiscale non valido: {cf}"
    if dati.get("tipo") and dati["tipo"] not in TIPI_OPERATORE:
        return f"tipo non valido: {dati['tipo']} ({', '.join(TIPI_OPERATORE)})"
    return None


def operatori_da_righe(righe: Iterable[dict[str, str]]) -> tuple[list[tuple[int, dict]], list[dict]]:
    """Righe del CSV -> ([(numero di riga, dati)], [scarti {riga, motivo}]). La riga 1 è
    l'intestazione; le righe vuote si saltano."""
    validi, scarti = [], []
    for n, riga in enumerate(righe, start=2):
        dati: dict[str, Any] = {}
        for intestazione, valore in riga.items():
            campo = _ALIAS_OPERATORI.get(normalizza_intestazione(intestazione))
            if campo and valore and not dati.get(campo):
                dati[campo] = valore.strip()
        if not any(dati.values()):
            continue
        dati["partita_iva"] = pulisci_piva(dati.get("partita_iva"))
        dati["codice_fiscale"] = pulisci_cf(dati.get("codice_fiscale"))
        if dati.get("tipo"):
            dati["tipo"] = dati["tipo"].strip().lower()
        motivo = valida_operatore(dati)
        if motivo is None:
            try:
                dati = {k: converti(Operatore, k, v) for k, v in dati.items()}
            except ValueError as e:
                motivo = str(e)
        if motivo:
            scarti.append({"riga": n, "motivo": motivo})
        else:
            validi.append((n, dati))
    return validi, scarti


async def trova_operatore(db: AsyncSession, dati: dict, escluso: int | None = None) -> Operatore | None:
    """Operatore valido già presente con la stessa partita IVA, o codice fiscale, o denominazione."""
    base = await scrittura.seleziona(db, Operatore)
    if escluso is not None:
        base = base.where(Operatore.id != escluso)
    for campo in ("partita_iva", "codice_fiscale"):
        if dati.get(campo):
            trovato = (await db.scalars(base.where(getattr(Operatore, campo) == dati[campo]).limit(1))).first()
            if trovato is not None:
                return trovato
    if dati.get("denominazione") and not (dati.get("partita_iva") or dati.get("codice_fiscale")):
        return (await db.scalars(base.where(
            func.lower(Operatore.denominazione) == dati["denominazione"].lower()).limit(1))).first()  # fmt: skip
    return None


async def importa_operatori(db: AsyncSession, utente: str | None, righe: Iterable[dict[str, str]]) -> dict:
    """Crea o aggiorna gli operatori delle righe nella tabella (i campi vuoti non
    cancellano quelli presenti). Non fa il commit. Esito: {creati, aggiornati, invariati, scartati, differenze}: chi vuole solo
    l'anteprima annulla la transazione."""
    validi, scarti = operatori_da_righe(righe)
    creati = aggiornati = invariati = 0
    differenze = []
    for n, dati in validi:
        esistente = await trova_operatore(db, dati)
        if esistente is None:
            dati.setdefault("tipo", None)
            dati["tipo"] = dati["tipo"] or tipo_predefinito(dati)
            await scrittura.inserisci(db, Operatore, utente, dati)
            creati += 1
            differenze.append({"riga": n, "nome": dati.get("denominazione"), "nuovo": True,
                               "cambi": [{"campo": k, "prima": None, "dopo": v} for k, v in dati.items() if v is not None and k != "denominazione"]})
        else:
            cambi = [{"campo": k, "prima": getattr(esistente, k), "dopo": v} for k, v in dati.items()
                     if v is not None and k != "tipo" and getattr(esistente, k) != v]  # fmt: skip
            if not cambi:
                invariati += 1
                continue
            differenze.append({"riga": n, "nome": esistente.denominazione, "nuovo": False, "cambi": cambi})
            for c in cambi:
                setattr(esistente, c["campo"], c["dopo"])
            scrittura.segna_modifica(esistente, utente)
            aggiornati += 1
        await db.flush()
    return {"creati": creati, "aggiornati": aggiornati, "invariati": invariati, "scartati": scarti, "differenze": differenze}


# --- Codice degli appalti ---------------------------------------------------------------------


async def codice_alla_nascita(dbn: AsyncSession, giorno: date | None) -> CodiceAppalti | None:
    """Il codice degli appalti vigente nel giorno di nascita del contratto, dalla tabella unica
    `codici_appalti` (`dbn`: sessione dei dati)."""
    from common.dati_ente import scrittura

    return codice_vigente((await dbn.scalars(await scrittura.seleziona(dbn, CodiceAppalti))).all(), giorno)
