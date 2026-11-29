"""Importazione ed esportazione dei dati dell'area contratti.

- Operatori economici da CSV (pulsante "Importa operatori" dell'app) ed esportazione in CSV,
  anche come modello vuoto con le sole intestazioni.
- Tabelle esportate da NocoBase (CSV o xlsx) con una mappa delle colonne in YAML
  (deploy/manutenzione/importa_nocobase_contratti.py e nocobase_contratti_mappa.yaml): lo
  schema dell'esportazione non è ancora noto, quindi i nomi delle colonne stanno nella mappa e
  non nel codice. Le colonne non mappate finiscono in `dati_extra` delle tabelle che l'hanno.

Le reimportazioni non duplicano: le righe si riconoscono dall'id NocoBase (`nocobase_id`) e,
per gli operatori, da partita IVA, codice fiscale o ragione sociale.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import Boolean, Date, Integer, Numeric, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.contratti import MACRO_TIPI, codice_vigente
from common.contratti.modelli import (
    CategoriaContratto,
    ClassificazioneIntervento,
    CodiceAppalti,
    Contratto,
    ContrattoRuolo,
    OperatoreEconomico,
    OrdineLavoro,
    TipoContratto,
    TipoRuolo,
)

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
    return [{(k or "").strip(): (v or "").strip() for k, v in r.items() if k is not None} for r in lettore]


def leggi_xlsx(contenuto: bytes, foglio: str | None = None) -> list[dict[str, str]]:
    """Righe del primo foglio (o di [foglio]) di un xlsx: la prima riga sono le intestazioni."""
    from openpyxl import load_workbook

    libro = load_workbook(io.BytesIO(contenuto), read_only=True, data_only=True)
    ws = libro[foglio] if foglio else libro.worksheets[0]
    righe = ws.iter_rows(values_only=True)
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

COLONNE_OPERATORI = (
    "ragione_sociale", "codice_fiscale", "partita_iva", "forma_giuridica", "indirizzo", "cap",
    "comune", "provincia", "pec", "email", "telefono", "referente", "note",
)  # fmt: skip

# intestazioni riconosciute (normalizzate) -> campo
_ALIAS_OPERATORI = {
    "denominazione": "ragione_sociale", "ragione_sociale": "ragione_sociale", "nome": "ragione_sociale",
    "operatore": "ragione_sociale", "operatore_economico": "ragione_sociale", "ditta": "ragione_sociale",
    "cf": "codice_fiscale", "c_f": "codice_fiscale", "codice_fiscale": "codice_fiscale",
    "piva": "partita_iva", "p_iva": "partita_iva", "partita_iva": "partita_iva", "p_i": "partita_iva",
    "iva": "partita_iva", "forma_giuridica": "forma_giuridica", "indirizzo": "indirizzo",
    "sede": "indirizzo", "via": "indirizzo", "cap": "cap", "comune": "comune", "citta": "comune",
    "localita": "comune", "provincia": "provincia", "prov": "provincia", "pec": "pec",
    "email": "email", "e_mail": "email", "mail": "email", "telefono": "telefono", "tel": "telefono",
    "referente": "referente", "note": "note",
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


def valida_operatore(dati: dict[str, Any]) -> str | None:
    """Motivo per cui i dati dell'operatore non vanno bene, None se vanno bene."""
    if not (dati.get("ragione_sociale") or "").strip():
        return "ragione sociale mancante"
    piva, cf = dati.get("partita_iva"), dati.get("codice_fiscale")
    if piva and not re.fullmatch(r"\d{11}", piva):
        return f"partita IVA non valida: {piva}"
    if cf and not re.fullmatch(r"[A-Z0-9]{16}|\d{11}", cf):
        return f"codice fiscale non valido: {cf}"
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
        if dati.get("provincia"):
            dati["provincia"] = dati["provincia"].upper()[:5]
        motivo = valida_operatore(dati)
        if motivo is None:
            try:
                dati = {k: converti(OperatoreEconomico, k, v) for k, v in dati.items()}
            except ValueError as e:
                motivo = str(e)
        if motivo:
            scarti.append({"riga": n, "motivo": motivo})
        else:
            validi.append((n, dati))
    return validi, scarti


async def trova_operatore(db: AsyncSession, ente_id: str, dati: dict) -> OperatoreEconomico | None:
    """Operatore già presente con la stessa partita IVA, o codice fiscale, o ragione sociale."""
    base = select(OperatoreEconomico).where(OperatoreEconomico.ente_id == ente_id)
    for campo in ("partita_iva", "codice_fiscale"):
        if dati.get(campo):
            trovato = await db.scalar(base.where(getattr(OperatoreEconomico, campo) == dati[campo]).limit(1))
            if trovato is not None:
                return trovato
    if dati.get("ragione_sociale"):
        return await db.scalar(base.where(
            func.lower(OperatoreEconomico.ragione_sociale) == dati["ragione_sociale"].lower()).limit(1))  # fmt: skip
    return None


async def importa_operatori(db: AsyncSession, ente_id: str, righe: Iterable[dict[str, str]]) -> dict:
    """Crea o aggiorna gli operatori delle righe (i campi vuoti non cancellano quelli presenti).
    Non fa il commit. Esito: {creati, aggiornati, scartati: [{riga, motivo}]}."""
    validi, scarti = operatori_da_righe(righe)
    creati = aggiornati = 0
    for _, dati in validi:
        esistente = await trova_operatore(db, ente_id, dati)
        if esistente is None:
            db.add(OperatoreEconomico(ente_id=ente_id, **dati))
            creati += 1
        else:
            for k, v in dati.items():
                if v is not None:
                    setattr(esistente, k, v)
            aggiornati += 1
        await db.flush()
    return {"creati": creati, "aggiornati": aggiornati, "scartati": scarti}


def csv_operatori(operatori: Iterable[OperatoreEconomico]) -> bytes:
    """CSV per Excel (UTF-8 con BOM, separatore ;) con le colonne di COLONNE_OPERATORI; senza
    operatori è il modello vuoto da compilare."""
    uscita = io.StringIO()
    w = csv.writer(uscita, delimiter=";", lineterminator="\r\n")
    w.writerow(COLONNE_OPERATORI)
    for o in operatori:
        w.writerow(["" if getattr(o, c) is None else getattr(o, c) for c in COLONNE_OPERATORI])
    return ("﻿" + uscita.getvalue()).encode("utf-8")


# --- Codice degli appalti ---------------------------------------------------------------------


async def assegna_codice(db: AsyncSession, contratto: Contratto, forza: bool = False) -> None:
    """Assegna al contratto il codice degli appalti vigente alla nascita (data di avvio del
    procedimento, altrimenti di stipula). Un codice già assegnato non cambia, salvo [forza]."""
    if contratto.codice_id is not None and not forza:
        return
    giorno = contratto.data_nascita or contratto.data_stipula
    vigente = codice_vigente((await db.scalars(select(CodiceAppalti))).all(), giorno)
    if vigente is not None:
        contratto.codice_id = vigente.id


# --- Importazione da NocoBase -----------------------------------------------------------------

# entità della mappa YAML -> (modello, per ente, campi per riconoscere un riferimento per testo)
ENTITA = {
    "tipi_contratto": (TipoContratto, False, ("codice", "nome")),
    "codici_appalti": (CodiceAppalti, False, ("ccnn", "denominazione")),
    "tipi_ruolo": (TipoRuolo, False, ("codice", "nome")),
    "classificazioni_intervento": (ClassificazioneIntervento, False, ("codice", "nome")),
    "categorie": (CategoriaContratto, False, ("codice", "nome")),
    "operatori": (OperatoreEconomico, True, ("partita_iva", "codice_fiscale", "ragione_sociale")),
    "contratti": (Contratto, True, ("cig", "numero")),
    "contratto_ruoli": (ContrattoRuolo, True, ()),
    "ordini_lavoro": (OrdineLavoro, True, ()),
}
ORDINE_ENTITA = tuple(ENTITA)  # i riferimenti vengono prima di chi li usa


class EsitoImportazione:
    def __init__(self, entita: str):
        self.entita = entita
        self.creati = self.aggiornati = 0
        self.scartati: list[dict] = []

    def come_dict(self) -> dict:
        return {"entita": self.entita, "creati": self.creati, "aggiornati": self.aggiornati, "scartati": self.scartati}


async def risolvi_riferimento(db: AsyncSession, ente_id: str, entita: str, valore: str) -> Any:
    """Id della riga di [entita] indicata da [valore]: id NocoBase, altrimenti uno dei campi di
    riconoscimento (es. codice o nome; per gli operatori partita IVA, CF o ragione sociale)."""
    if valore in (None, ""):
        return None
    modello, per_ente, campi = ENTITA[entita]
    base = select(modello)
    if per_ente:
        base = base.where(modello.ente_id == ente_id)
    valore = str(valore).strip()
    trovato = await db.scalar(base.where(modello.nocobase_id == valore).limit(1))
    for campo in campi:
        if trovato is not None:
            break
        colonna = getattr(modello, campo)
        trovato = await db.scalar(base.where(func.lower(colonna) == valore.lower()).limit(1))
    if trovato is None:
        raise ValueError(f"{entita} non trovato: {valore}")
    return trovato.id


class _RiferimentoSuSeStessa(ValueError):
    """Riferimento a una riga della stessa entità non ancora importata (es. l'accordo quadro di
    un contratto applicativo che viene dopo nel file): la riga si riprova alla fine."""


def _mancanti(modello, dati: dict) -> list[str]:
    """Campi obbligatori senza valore per creare una riga di [modello]."""
    return [
        c.name for c in modello.__table__.c
        if not c.nullable and not c.primary_key and c.default is None and c.server_default is None
        and c.name != "ente_id" and dati.get(c.name) in (None, "")
    ]  # fmt: skip


async def importa_entita(
    db: AsyncSession, ente_id: str, entita: str, righe: Iterable[dict[str, str]], mappa: dict
) -> EsitoImportazione:
    """Importa le righe di un'esportazione NocoBase in [entita] secondo [mappa] (sezione della
    mappa YAML): `id` colonna con l'id NocoBase, `colonne` {campo AURA: colonna NocoBase},
    `riferimenti` {campo AURA: {entita, colonna}}, `predefiniti` {campo: valore},
    `valori` {campo: {valore NocoBase: valore AURA}} per tradurre elenchi (es. la famiglia dei
    tipi). Una riga sbagliata si scarta con il motivo, le altre si importano. Non fa il commit."""
    modello, per_ente, _ = ENTITA[entita]
    esito = EsitoImportazione(entita)
    colonne = mappa.get("colonne") or {}
    riferimenti = mappa.get("riferimenti") or {}
    usate = {mappa.get("id"), *colonne.values(), *(r["colonna"] for r in riferimenti.values())}

    async def importa_riga(riga: dict[str, str]) -> None:
        dati: dict[str, Any] = {}
        for campo, valore in (mappa.get("predefiniti") or {}).items():
            dati[campo] = converti(modello, campo, valore)
        traduzioni = mappa.get("valori") or {}
        for campo, colonna in colonne.items():
            valore = riga.get(colonna, "")
            if campo in traduzioni and valore in traduzioni[campo]:
                valore = traduzioni[campo][valore]
            if entita == "operatori" and campo in ("partita_iva", "codice_fiscale"):
                valore = (pulisci_piva if campo == "partita_iva" else pulisci_cf)(valore) or ""
            if valore not in (None, "") or campo not in dati:
                dati[campo] = converti(modello, campo, valore)
        for campo, rif in riferimenti.items():
            try:
                dati[campo] = await risolvi_riferimento(db, ente_id, rif["entita"], riga.get(rif["colonna"], ""))
            except ValueError as e:
                raise (_RiferimentoSuSeStessa(str(e)) if rif["entita"] == entita else e) from None
        if entita == "operatori":
            motivo = valida_operatore({"ragione_sociale": "-", **{k: v for k, v in dati.items() if v}})
            if motivo:
                raise ValueError(motivo)
        if entita == "tipi_contratto" and "macro" in dati and dati["macro"] not in MACRO_TIPI:
            raise ValueError(f"famiglia del tipo non valida: {dati['macro']} (attese: {', '.join(MACRO_TIPI)})")
        nocobase_id = (riga.get(mappa["id"]) or "").strip() if mappa.get("id") else ""
        if nocobase_id:
            dati["nocobase_id"] = nocobase_id
        if "dati_extra" in modello.__table__.c:
            extra = {k: v for k, v in riga.items() if k not in usate and v not in (None, "")}
            if extra:
                dati["dati_extra"] = extra
        esistente = None
        if nocobase_id:
            q = select(modello).where(modello.nocobase_id == nocobase_id)
            if per_ente:
                q = q.where(modello.ente_id == ente_id)
            esistente = await db.scalar(q.limit(1))
        if esistente is None and entita == "operatori":
            esistente = await trova_operatore(db, ente_id, dati)
        if esistente is None and entita == "ordini_lavoro" and dati.get("contratto_id") and dati.get("numero"):
            esistente = await db.scalar(select(OrdineLavoro).where(
                OrdineLavoro.contratto_id == dati["contratto_id"], OrdineLavoro.numero == dati["numero"]))  # fmt: skip
        if esistente is None and not per_ente:
            chiave = "ccnn" if entita == "codici_appalti" else "codice"
            if dati.get(chiave):
                esistente = await db.scalar(select(modello).where(getattr(modello, chiave) == dati[chiave]).limit(1))
        if esistente is None:
            mancanti = _mancanti(modello, dati)
            if mancanti:
                raise ValueError(f"campi obbligatori mancanti: {', '.join(mancanti)}")
            if per_ente:
                dati["ente_id"] = ente_id
            oggetto = modello(**dati)
            db.add(oggetto)
            esito.creati += 1
        else:
            oggetto = esistente
            for k, v in dati.items():
                if v is not None:
                    setattr(oggetto, k, v)
            esito.aggiornati += 1
        if entita == "contratti":
            await assegna_codice(db, oggetto)
        await db.flush()

    rinviate: list[tuple[int, dict]] = []
    for n, riga in enumerate(righe, start=2):
        try:
            await importa_riga(riga)
        except _RiferimentoSuSeStessa:
            rinviate.append((n, riga))
        except (ValueError, KeyError) as e:
            esito.scartati.append({"riga": n, "motivo": str(e)})
    for n, riga in rinviate:
        try:
            await importa_riga(riga)
        except (ValueError, KeyError) as e:
            esito.scartati.append({"riga": n, "motivo": str(e)})
    return esito
