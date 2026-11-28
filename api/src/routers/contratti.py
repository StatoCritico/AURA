"""Area contratti di AURA (progettazione/aura_contratti.md).

Voci del menu Contratti: tabelle di riferimento (tipi di contratto, codici degli appalti, tipi
di ruolo, classificazione degli interventi, categorie), contratti e operatori economici.

- `/riferimenti`: tutte le tabelle di riferimento in una chiamata (menu a tendina dell'app);
  `/tabelle/<tabella>`: elenco e modifica di una tabella di riferimento.
- `/operatori`: elenco con ricerca libera (`?q=`), `/operatori/autocompleta?q=` per il campo
  con autocompletamento, importazione da CSV (`POST /operatori/importa`) ed esportazione in
  CSV (`GET /operatori/csv`; `?modello=1` o tabella vuota: il modello con le sole intestazioni).
- `/contratti`: elenco filtrato per anno, classificazione, categoria, operatore, famiglia del
  tipo (affidamenti, accordi quadro, contratti applicativi, incarichi), tipo, accordo quadro;
  scheda singola con le schede annidate: contratti applicativi di un accordo quadro, ordini di
  lavoro di affidamenti e contratti applicativi, ruoli (per un incarico professionale: i ruoli
  che l'incarico copre sui contratti). Il codice degli appalti si assegna alla creazione,
  secondo la data di nascita. `/contratti/<id>/dati-atto`: i dati con cui Atti → Crea atto si
  preimposta.

Permessi: voce `contratti` della matrice dei gruppi (`mostra` per leggere, `usa` per
modificare) con `auth.gruppi.richiede_voce` dell'agente amministrazione; finché non c'è basta
essere autenticati.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from http import HTTPStatus
from typing import Any

from flask import Blueprint, request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select

from common.contratti import (
    MACRO_ACCORDO_QUADRO,
    MACRO_AFFIDAMENTO,
    MACRO_APPLICATIVO,
    MACRO_INCARICO,
    MACRO_TIPI,
    SCHEDE_ANNIDATE,
)
from common.contratti import importazione as imp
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
from deps import audit, autenticato, db, ente_id, utente
from web import ErroreApi, allegato, corpo, file_caricato, nessun_contenuto

try:  # matrice dei permessi per voce del menu (agente amministrazione)
    from auth.gruppi import richiede_voce as _richiede_voce
except ImportError:  # TODO: togliere quando auth/gruppi.py è unito
    _richiede_voce = None

bp = Blueprint("contratti", __name__, url_prefix="/api/v1/contratti")

VOCE = "contratti"


def protetto(livello: str):
    """Utente autenticato (qualunque modulo atti-pa abbia l'ente) con la voce `contratti` al
    [livello] indicato: "mostra" per leggere, "usa" per modificare."""

    def decoratore(vista):
        if _richiede_voce is not None:
            vista = _richiede_voce(VOCE, livello)(vista)
        return autenticato(modulo=None)(vista)

    return decoratore


lettura = protetto("mostra")
scrittura = protetto("usa")


def _non_trovato(cosa: str) -> ErroreApi:
    return ErroreApi(HTTPStatus.NOT_FOUND, f"{cosa} non trovato")


def _num(v: Decimal | None) -> float | None:
    return float(v) if v is not None else None


def _data(v: date | None) -> str | None:
    return v.isoformat() if v else None


# --- Tabelle di riferimento --------------------------------------------------------------------

TABELLE = {
    "tipi": TipoContratto,
    "codici": CodiceAppalti,
    "tipi-ruolo": TipoRuolo,
    "classificazioni": ClassificazioneIntervento,
    "categorie": CategoriaContratto,
}
# colonne del contratto (o del ruolo) che usano una voce: non si cancella una voce in uso
_USI = {
    "tipi": [Contratto.tipo_id],
    "codici": [Contratto.codice_id],
    "tipi-ruolo": [ContrattoRuolo.tipo_ruolo_id],
    "classificazioni": [Contratto.classificazione_id],
    "categorie": [Contratto.categoria_id],
}


def _vista_riferimento(x) -> dict:
    if isinstance(x, CodiceAppalti):
        return {
            "id": x.id, "ccnn": x.ccnn, "denominazione": x.denominazione,
            "riferimento_normativo": x.riferimento_normativo, "urn_normattiva": x.urn_normattiva,
            "vigenza_inizio": _data(x.vigenza_inizio), "vigenza_fine": _data(x.vigenza_fine), "note": x.note,
        }  # fmt: skip
    vista = {"id": x.id, "codice": x.codice, "nome": x.nome, "descrizione": x.descrizione,
             "ordine": x.ordine, "attivo": x.attivo}  # fmt: skip
    if isinstance(x, TipoContratto):
        vista["macro"] = x.macro
    return vista


async def _elenco_riferimento(modello) -> list:
    ordine = (modello.ccnn,) if modello is CodiceAppalti else (modello.ordine, modello.nome)
    return list(await db().scalars(select(modello).order_by(*ordine)))


class RiferimentoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    codice: str | None = Field(None, max_length=50)
    nome: str | None = Field(None, min_length=1, max_length=255)
    descrizione: str | None = None
    ordine: int | None = None
    attivo: bool | None = None
    macro: str | None = None  # solo tipi di contratto


class CodiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ccnn: str | None = Field(None, min_length=1, max_length=10)
    denominazione: str | None = Field(None, min_length=1, max_length=255)
    riferimento_normativo: str | None = Field(None, max_length=500)
    urn_normattiva: str | None = Field(None, max_length=255)
    vigenza_inizio: date | None = None
    vigenza_fine: date | None = None
    note: str | None = None


def _modello_tabella(tabella: str):
    modello = TABELLE.get(tabella)
    if modello is None:
        raise _non_trovato("Tabella")
    return modello


def _dati_riferimento(modello, nuovo: bool) -> dict:
    schema = CodiceIn if modello is CodiceAppalti else RiferimentoIn
    dati = corpo(schema).model_dump(exclude_unset=True)
    if modello is TipoContratto:
        if "macro" in dati and dati["macro"] not in MACRO_TIPI:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Famiglia non valida: {', '.join(MACRO_TIPI)}")
        if nuovo and not dati.get("macro"):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare la famiglia del tipo di contratto")
    elif "macro" in dati:
        dati.pop("macro")
    obbligatorio = "ccnn" if modello is CodiceAppalti else "nome"
    if nuovo and not dati.get(obbligatorio):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Campo obbligatorio: {obbligatorio}")
    if modello is CodiceAppalti and nuovo and not dati.get("denominazione"):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Campo obbligatorio: denominazione")
    return dati


async def _chiave_libera(modello, dati: dict, escluso: int | None = None) -> None:
    campo = "ccnn" if modello is CodiceAppalti else "codice"
    if not dati.get(campo):
        return
    q = select(modello.id).where(getattr(modello, campo) == dati[campo])
    if escluso is not None:
        q = q.where(modello.id != escluso)
    if await db().scalar(q.limit(1)) is not None:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Esiste già una voce con {campo} {dati[campo]}")


@bp.get("/riferimenti")
@lettura
async def riferimenti():
    """Tutte le tabelle di riferimento, per i menu a tendina e i filtri dell'app."""
    return {
        "tipi": [_vista_riferimento(x) for x in await _elenco_riferimento(TipoContratto)],
        "codici": [_vista_riferimento(x) for x in await _elenco_riferimento(CodiceAppalti)],
        "tipi_ruolo": [_vista_riferimento(x) for x in await _elenco_riferimento(TipoRuolo)],
        "classificazioni": [_vista_riferimento(x) for x in await _elenco_riferimento(ClassificazioneIntervento)],
        "categorie": [_vista_riferimento(x) for x in await _elenco_riferimento(CategoriaContratto)],
        "famiglie": list(MACRO_TIPI),
    }


@bp.get("/tabelle/<tabella>")
@lettura
async def elenco_tabella(tabella: str):
    modello = _modello_tabella(tabella)
    return {"voci": [_vista_riferimento(x) for x in await _elenco_riferimento(modello)]}


@bp.post("/tabelle/<tabella>")
@scrittura
async def nuova_voce(tabella: str):
    modello = _modello_tabella(tabella)
    dati = _dati_riferimento(modello, nuovo=True)
    await _chiave_libera(modello, dati)
    voce = modello(**dati)
    sessione = db()
    sessione.add(voce)
    await sessione.flush()
    audit(sessione, utente(), f"contratti.{tabella}", str(voce.id), "CREA")
    await sessione.commit()
    return _vista_riferimento(voce), HTTPStatus.CREATED


@bp.put("/tabelle/<tabella>/<int:voce_id>")
@scrittura
async def modifica_voce(tabella: str, voce_id: int):
    modello = _modello_tabella(tabella)
    sessione = db()
    voce = await sessione.get(modello, voce_id)
    if voce is None:
        raise _non_trovato("Voce")
    dati = _dati_riferimento(modello, nuovo=False)
    await _chiave_libera(modello, dati, escluso=voce_id)
    for k, v in dati.items():
        setattr(voce, k, v)
    audit(sessione, utente(), f"contratti.{tabella}", str(voce.id), "MODIFICA", {"campi": sorted(dati)})
    await sessione.commit()
    return _vista_riferimento(voce)


@bp.delete("/tabelle/<tabella>/<int:voce_id>")
@scrittura
async def elimina_voce(tabella: str, voce_id: int):
    modello = _modello_tabella(tabella)
    sessione = db()
    voce = await sessione.get(modello, voce_id)
    if voce is None:
        raise _non_trovato("Voce")
    for colonna in _USI[tabella]:
        if await sessione.scalar(select(func.count()).where(colonna == voce_id)):
            raise ErroreApi(HTTPStatus.CONFLICT, "Voce in uso: disattivala invece di eliminarla")
    await sessione.delete(voce)
    audit(sessione, utente(), f"contratti.{tabella}", str(voce_id), "ELIMINA")
    await sessione.commit()
    return nessun_contenuto()


# --- Operatori economici -----------------------------------------------------------------------


def _vista_operatore(o: OperatoreEconomico) -> dict:
    return {
        "id": o.id, **{c: getattr(o, c) for c in imp.COLONNE_OPERATORI},
        "dati_extra": o.dati_extra or None,
    }


class OperatoreIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ragione_sociale: str | None = Field(None, max_length=255)
    codice_fiscale: str | None = Field(None, max_length=20)
    partita_iva: str | None = Field(None, max_length=15)
    forma_giuridica: str | None = Field(None, max_length=100)
    indirizzo: str | None = Field(None, max_length=255)
    cap: str | None = Field(None, max_length=10)
    comune: str | None = Field(None, max_length=100)
    provincia: str | None = Field(None, max_length=5)
    pec: str | None = Field(None, max_length=255)
    email: str | None = Field(None, max_length=255)
    telefono: str | None = Field(None, max_length=50)
    referente: str | None = Field(None, max_length=255)
    note: str | None = None


def _filtro_testo(q: str):
    simile = f"%{q.lower()}%"
    return or_(
        func.lower(OperatoreEconomico.ragione_sociale).like(simile),
        func.lower(OperatoreEconomico.partita_iva).like(simile),
        func.lower(OperatoreEconomico.codice_fiscale).like(simile),
        func.lower(OperatoreEconomico.comune).like(simile),
    )


async def _operatore(operatore_id: str) -> OperatoreEconomico:
    o = await db().get(OperatoreEconomico, operatore_id)
    if o is None or o.ente_id != ente_id():
        raise _non_trovato("Operatore")
    return o


def _dati_operatore(nuovo: bool, attuale: OperatoreEconomico | None = None) -> dict:
    dati = corpo(OperatoreIn).model_dump(exclude_unset=True)
    for k, v in list(dati.items()):
        if isinstance(v, str):
            dati[k] = v.strip() or None
    if "partita_iva" in dati:
        dati["partita_iva"] = imp.pulisci_piva(dati["partita_iva"])
    if "codice_fiscale" in dati:
        dati["codice_fiscale"] = imp.pulisci_cf(dati["codice_fiscale"])
    completi = {**({c: getattr(attuale, c) for c in imp.COLONNE_OPERATORI} if attuale else {}), **dati}
    motivo = imp.valida_operatore(completi)
    if motivo:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, motivo[0].upper() + motivo[1:])
    return dati


@bp.get("/operatori")
@lettura
async def elenco_operatori():
    """Operatori dell'ente in ordine di ragione sociale; `q` cerca in ragione sociale, partita
    IVA, codice fiscale e comune; `limit` (massimo 5000) e `offset` per le pagine."""
    q = (request.args.get("q") or "").strip()
    limite = min(max(int(request.args.get("limit", 1000) or 1000), 1), 5000)
    scarto = max(int(request.args.get("offset", 0) or 0), 0)
    filtro = [OperatoreEconomico.ente_id == ente_id()]
    if q:
        filtro.append(_filtro_testo(q))
    sessione = db()
    totale = await sessione.scalar(select(func.count()).select_from(OperatoreEconomico).where(*filtro))
    righe = await sessione.scalars(
        select(OperatoreEconomico).where(*filtro)
        .order_by(OperatoreEconomico.ragione_sociale, OperatoreEconomico.id).limit(limite).offset(scarto)
    )  # fmt: skip
    return {"operatori": [_vista_operatore(o) for o in righe], "totale": totale}


@bp.get("/operatori/autocompleta")
@lettura
async def autocompleta_operatori():
    """Suggerimenti per il campo di ricerca libera: al massimo 20 operatori, prima quelli la
    cui ragione sociale inizia con il testo."""
    q = (request.args.get("q") or "").strip()
    if not q:
        return {"operatori": []}
    inizia = func.lower(OperatoreEconomico.ragione_sociale).like(f"{q.lower()}%")
    righe = await db().execute(
        select(OperatoreEconomico.id, OperatoreEconomico.ragione_sociale, OperatoreEconomico.partita_iva,
               OperatoreEconomico.codice_fiscale, OperatoreEconomico.comune)
        .where(OperatoreEconomico.ente_id == ente_id(), _filtro_testo(q))
        .order_by(inizia.desc(), OperatoreEconomico.ragione_sociale).limit(20)
    )  # fmt: skip
    return {"operatori": [
        {"id": r.id, "ragione_sociale": r.ragione_sociale, "partita_iva": r.partita_iva,
         "codice_fiscale": r.codice_fiscale, "comune": r.comune} for r in righe
    ]}  # fmt: skip


@bp.get("/operatori/csv")
@lettura
async def esporta_operatori():
    """CSV degli operatori (UTF-8 con BOM, separatore ;). Con `modello=1`, o senza operatori,
    il modello vuoto con le sole intestazioni, da compilare e importare."""
    if request.args.get("modello") in ("1", "true", "si"):
        operatori = []
    else:
        operatori = list(await db().scalars(
            select(OperatoreEconomico).where(OperatoreEconomico.ente_id == ente_id())
            .order_by(OperatoreEconomico.ragione_sociale)))  # fmt: skip
    nome = "operatori.csv" if operatori else "modello_operatori.csv"
    return allegato(imp.csv_operatori(operatori), "text/csv; charset=utf-8", nome)


@bp.post("/operatori/importa")
@scrittura
async def importa_operatori():
    """Importa gli operatori da un CSV (campo "file"; separatore ; , o tab; anche xlsx): crea
    i nuovi e aggiorna quelli riconosciuti da partita IVA, codice fiscale o ragione sociale.
    Le righe sbagliate si scartano con il motivo."""
    file = file_caricato()
    nome = file.filename or "operatori.csv"
    if not nome.lower().endswith((".csv", ".txt", ".xlsx")):
        raise ErroreApi(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Formato non supportato: CSV o xlsx")
    contenuto = file.read(10 * 1024 * 1024 + 1)
    if len(contenuto) > 10 * 1024 * 1024:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "File troppo grande (massimo 10 MB)")
    try:
        righe = imp.leggi_tabella(contenuto, nome)
    except Exception as e:  # noqa: BLE001 - file illeggibile, qualunque sia il motivo
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"File non leggibile: {e}") from e
    sessione = db()
    esito = await imp.importa_operatori(sessione, ente_id(), righe)
    audit(sessione, utente(), "contratti.operatori", "-", "IMPORTA",
          {"file": nome, "creati": esito["creati"], "aggiornati": esito["aggiornati"], "scartati": len(esito["scartati"])})  # fmt: skip
    await sessione.commit()
    return esito


@bp.get("/operatori/<operatore_id>")
@lettura
async def leggi_operatore(operatore_id: str):
    o = await _operatore(operatore_id)
    vista = _vista_operatore(o)
    vista["contratti"] = await db().scalar(
        select(func.count()).select_from(Contratto).where(Contratto.operatore_id == o.id))  # fmt: skip
    return vista


@bp.post("/operatori")
@scrittura
async def nuovo_operatore():
    dati = _dati_operatore(nuovo=True)
    sessione = db()
    if await imp.trova_operatore(sessione, ente_id(), {k: dati.get(k) for k in ("partita_iva", "codice_fiscale")}):
        raise ErroreApi(HTTPStatus.CONFLICT, "Esiste già un operatore con questa partita IVA o codice fiscale")
    o = OperatoreEconomico(ente_id=ente_id(), **dati)
    sessione.add(o)
    await sessione.flush()
    audit(sessione, utente(), "contratti.operatori", o.id, "CREA")
    await sessione.commit()
    return _vista_operatore(o), HTTPStatus.CREATED


@bp.put("/operatori/<operatore_id>")
@scrittura
async def modifica_operatore(operatore_id: str):
    o = await _operatore(operatore_id)
    dati = _dati_operatore(nuovo=False, attuale=o)
    for k, v in dati.items():
        setattr(o, k, v)
    sessione = db()
    audit(sessione, utente(), "contratti.operatori", o.id, "MODIFICA", {"campi": sorted(dati)})
    await sessione.commit()
    return _vista_operatore(o)


@bp.delete("/operatori/<operatore_id>")
@scrittura
async def elimina_operatore(operatore_id: str):
    o = await _operatore(operatore_id)
    sessione = db()
    if await sessione.scalar(select(func.count()).select_from(Contratto).where(Contratto.operatore_id == o.id)):
        raise ErroreApi(HTTPStatus.CONFLICT, "L'operatore ha dei contratti: non si può eliminare")
    await sessione.delete(o)
    audit(sessione, utente(), "contratti.operatori", operatore_id, "ELIMINA")
    await sessione.commit()
    return nessun_contenuto()


# --- Contratti ---------------------------------------------------------------------------------

_CAMPI_CONTRATTO = (
    "tipo_id", "parent_id", "codice_id", "categoria_id", "classificazione_id", "operatore_id", "sede_id",
    "anno", "numero", "cig", "cup", "oggetto", "importo_base", "importo_aggiudicato", "oneri_sicurezza",
    "importo_contrattuale", "data_nascita", "data_stipula", "data_inizio", "data_fine", "stato", "note",
)  # fmt: skip


class ContrattoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tipo_id: int | None = None
    parent_id: str | None = None
    codice_id: int | None = None
    categoria_id: int | None = None
    classificazione_id: int | None = None
    operatore_id: str | None = None
    sede_id: str | None = Field(None, max_length=36)
    anno: int | None = Field(None, ge=1990, le=2100)
    numero: str | None = Field(None, max_length=50)
    cig: str | None = Field(None, max_length=20)
    cup: str | None = Field(None, max_length=20)
    oggetto: str | None = None
    importo_base: Decimal | None = None
    importo_aggiudicato: Decimal | None = None
    oneri_sicurezza: Decimal | None = None
    importo_contrattuale: Decimal | None = None
    data_nascita: date | None = None
    data_stipula: date | None = None
    data_inizio: date | None = None
    data_fine: date | None = None
    stato: str | None = Field(None, max_length=30)
    note: str | None = None


class _Nomi:
    """Nomi delle voci di riferimento e degli operatori, letti una volta per richiesta."""

    def __init__(self):
        self.tipi: dict[int, TipoContratto] = {}
        self.codici: dict[int, CodiceAppalti] = {}
        self.categorie: dict[int, str] = {}
        self.classificazioni: dict[int, str] = {}
        self.operatori: dict[str, str] = {}

    @classmethod
    async def carica(cls, contratti: list[Contratto]) -> _Nomi:
        n = cls()
        sessione = db()
        n.tipi = {t.id: t for t in await sessione.scalars(select(TipoContratto))}
        n.codici = {c.id: c for c in await sessione.scalars(select(CodiceAppalti))}
        n.categorie = {c.id: c.nome for c in await sessione.scalars(select(CategoriaContratto))}
        n.classificazioni = {c.id: c.nome for c in await sessione.scalars(select(ClassificazioneIntervento))}
        ids = {c.operatore_id for c in contratti if c.operatore_id}
        if ids:
            righe = await sessione.execute(
                select(OperatoreEconomico.id, OperatoreEconomico.ragione_sociale).where(OperatoreEconomico.id.in_(ids)))  # fmt: skip
            n.operatori = {r[0]: r[1] for r in righe}
        return n


def _vista_contratto(c: Contratto, nomi: _Nomi) -> dict:
    tipo = nomi.tipi.get(c.tipo_id)
    codice = nomi.codici.get(c.codice_id) if c.codice_id else None
    return {
        "id": c.id,
        "tipo_id": c.tipo_id,
        "tipo": tipo.nome if tipo else None,
        "macro": tipo.macro if tipo else None,
        "parent_id": c.parent_id,
        "codice_id": c.codice_id,
        "ccnn": codice.ccnn if codice else None,
        "codice": codice.denominazione if codice else None,
        "categoria_id": c.categoria_id,
        "categoria": nomi.categorie.get(c.categoria_id),
        "classificazione_id": c.classificazione_id,
        "classificazione": nomi.classificazioni.get(c.classificazione_id),
        "operatore_id": c.operatore_id,
        "operatore": nomi.operatori.get(c.operatore_id),
        "sede_id": c.sede_id,
        "anno": c.anno,
        "numero": c.numero,
        "cig": c.cig,
        "cup": c.cup,
        "oggetto": c.oggetto,
        "importo_base": _num(c.importo_base),
        "importo_aggiudicato": _num(c.importo_aggiudicato),
        "oneri_sicurezza": _num(c.oneri_sicurezza),
        "importo_contrattuale": _num(c.importo_contrattuale),
        "data_nascita": _data(c.data_nascita),
        "data_stipula": _data(c.data_stipula),
        "data_inizio": _data(c.data_inizio),
        "data_fine": _data(c.data_fine),
        "stato": c.stato,
        "note": c.note,
        "dati_extra": c.dati_extra or None,
        "schede": list(SCHEDE_ANNIDATE.get(tipo.macro, ())) if tipo else [],
    }


async def _contratto(contratto_id: str) -> Contratto:
    c = await db().get(Contratto, contratto_id)
    if c is None or c.ente_id != ente_id():
        raise _non_trovato("Contratto")
    return c


async def _macro(c: Contratto) -> str | None:
    tipo = await db().get(TipoContratto, c.tipo_id)
    return tipo.macro if tipo else None


def _intero(nome: str) -> int | None:
    valore = (request.args.get(nome) or "").strip()
    if not valore:
        return None
    try:
        return int(valore)
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Parametro {nome} non valido") from e


def _filtri_contratti() -> list:
    filtro: list[Any] = [Contratto.ente_id == ente_id()]
    for nome, colonna in (("anno", Contratto.anno), ("classificazione_id", Contratto.classificazione_id),
                          ("categoria_id", Contratto.categoria_id), ("tipo_id", Contratto.tipo_id)):  # fmt: skip
        valore = _intero(nome)
        if valore is not None:
            filtro.append(colonna == valore)
    for nome, colonna in (("operatore_id", Contratto.operatore_id), ("parent_id", Contratto.parent_id),
                          ("sede_id", Contratto.sede_id)):  # fmt: skip
        valore = (request.args.get(nome) or "").strip()
        if valore:
            filtro.append(colonna == valore)
    macro = (request.args.get("macro") or "").strip()
    if macro:
        if macro not in MACRO_TIPI:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Famiglia non valida: {', '.join(MACRO_TIPI)}")
        filtro.append(Contratto.tipo_id.in_(select(TipoContratto.id).where(TipoContratto.macro == macro)))
    q = (request.args.get("q") or "").strip().lower()
    if q:
        simile = f"%{q}%"
        filtro.append(or_(func.lower(Contratto.oggetto).like(simile), func.lower(Contratto.cig).like(simile),
                          func.lower(Contratto.cup).like(simile), func.lower(Contratto.numero).like(simile)))  # fmt: skip
    return filtro


@bp.get("/contratti")
@lettura
async def elenco_contratti():
    """Contratti filtrati per `anno`, `classificazione_id`, `categoria_id`, `operatore_id`,
    `macro` (famiglia: sottovoce Affidamenti, Accordi quadro...), `tipo_id`, `parent_id`
    (applicativi di un accordo quadro), `sede_id`, `q` (oggetto, CIG, CUP, numero); dal più
    recente. `limit` (massimo 5000) e `offset` per le pagine."""
    filtro = _filtri_contratti()
    limite = min(max(_intero("limit") or 1000, 1), 5000)
    scarto = max(_intero("offset") or 0, 0)
    sessione = db()
    totale = await sessione.scalar(select(func.count()).select_from(Contratto).where(*filtro))
    contratti = list(await sessione.scalars(
        select(Contratto).where(*filtro)
        .order_by(Contratto.anno.desc(), Contratto.created_at.desc(), Contratto.id).limit(limite).offset(scarto)
    ))  # fmt: skip
    nomi = await _Nomi.carica(contratti)
    return {"contratti": [_vista_contratto(c, nomi) for c in contratti], "totale": totale}


@bp.get("/contratti/anni")
@lettura
async def anni_contratti():
    """Gli anni che hanno contratti, dal più recente (filtro per anno)."""
    anni = await db().scalars(
        select(Contratto.anno).distinct().where(Contratto.ente_id == ente_id(), Contratto.anno.is_not(None))
        .order_by(Contratto.anno.desc())
    )  # fmt: skip
    return {"anni": list(anni)}


async def _valida_contratto(dati: dict, attuale: Contratto | None = None) -> None:
    """Riferimenti esistenti e coerenti: tipo, voci, operatore dell'ente; l'accordo quadro di
    un contratto applicativo deve essere un accordo quadro dell'ente."""
    sessione = db()
    completi = {**({k: getattr(attuale, k) for k in _CAMPI_CONTRATTO} if attuale else {}), **dati}
    if not completi.get("tipo_id"):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare il tipo di contratto")
    if not (completi.get("oggetto") or "").strip():
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare l'oggetto del contratto")
    tipo = await sessione.get(TipoContratto, completi["tipo_id"])
    if tipo is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Tipo di contratto inesistente")
    for campo, modello, cosa in (("codice_id", CodiceAppalti, "Codice degli appalti"),
                                 ("categoria_id", CategoriaContratto, "Categoria"),
                                 ("classificazione_id", ClassificazioneIntervento, "Classificazione")):  # fmt: skip
        if dati.get(campo) is not None and await sessione.get(modello, dati[campo]) is None:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"{cosa} inesistente")
    if dati.get("operatore_id"):
        o = await sessione.get(OperatoreEconomico, dati["operatore_id"])
        if o is None or o.ente_id != ente_id():
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Operatore inesistente")
    if completi.get("parent_id"):
        if tipo.macro != MACRO_APPLICATIVO:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Solo un contratto applicativo ha un accordo quadro")
        padre = await sessione.get(Contratto, completi["parent_id"])
        if padre is None or padre.ente_id != ente_id() or await _macro(padre) != MACRO_ACCORDO_QUADRO:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "L'accordo quadro indicato non esiste")
        if attuale is not None and padre.id == attuale.id:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Un contratto non può essere padre di se stesso")


def _anno_da_date(dati: dict) -> None:
    if dati.get("anno") is None:
        giorno = dati.get("data_nascita") or dati.get("data_stipula")
        if giorno is not None:
            dati["anno"] = giorno.year


@bp.get("/contratti/<contratto_id>")
@lettura
async def leggi_contratto(contratto_id: str):
    c = await _contratto(contratto_id)
    nomi = await _Nomi.carica([c])
    vista = _vista_contratto(c, nomi)
    if c.parent_id:
        padre = await db().get(Contratto, c.parent_id)
        vista["parent"] = {"id": padre.id, "oggetto": padre.oggetto, "cig": padre.cig} if padre else None
    return vista


@bp.post("/contratti")
@scrittura
async def nuovo_contratto():
    """Nuovo contratto (nell'app il pulsante "Aggiungi contratto" è per ora disattivato). Il
    codice degli appalti, se non indicato, è quello vigente alla data di nascita (o di
    stipula); l'anno, se non indicato, quello di quella data."""
    dati = corpo(ContrattoIn).model_dump(exclude_unset=True)
    await _valida_contratto(dati)
    _anno_da_date(dati)
    sessione = db()
    c = Contratto(ente_id=ente_id(), **dati)
    await imp.assegna_codice(sessione, c)
    sessione.add(c)
    await sessione.flush()
    audit(sessione, utente(), "contratti.contratti", c.id, "CREA")
    await sessione.commit()
    return _vista_contratto(c, await _Nomi.carica([c])), HTTPStatus.CREATED


@bp.put("/contratti/<contratto_id>")
@scrittura
async def modifica_contratto(contratto_id: str):
    """Modifica i campi inviati. Il codice degli appalti assegnato alla nascita non cambia
    con la data: si cambia solo indicandolo (`codice_id`)."""
    c = await _contratto(contratto_id)
    dati = corpo(ContrattoIn).model_dump(exclude_unset=True)
    await _valida_contratto(dati, attuale=c)
    for k, v in dati.items():
        setattr(c, k, v)
    sessione = db()
    await imp.assegna_codice(sessione, c)  # solo se ancora senza codice
    audit(sessione, utente(), "contratti.contratti", c.id, "MODIFICA", {"campi": sorted(dati)})
    await sessione.commit()
    return _vista_contratto(c, await _Nomi.carica([c]))


@bp.delete("/contratti/<contratto_id>")
@scrittura
async def elimina_contratto(contratto_id: str):
    """Elimina il contratto con ordini di lavoro e ruoli; non se ha contratti applicativi."""
    c = await _contratto(contratto_id)
    sessione = db()
    if await sessione.scalar(select(func.count()).select_from(Contratto).where(Contratto.parent_id == c.id)):
        raise ErroreApi(HTTPStatus.CONFLICT, "L'accordo quadro ha contratti applicativi: eliminali prima")
    for modello, colonna in ((OrdineLavoro, OrdineLavoro.contratto_id), (ContrattoRuolo, ContrattoRuolo.contratto_id)):
        for riga in await sessione.scalars(select(modello).where(colonna == c.id)):
            await sessione.delete(riga)
    for ruolo in await sessione.scalars(select(ContrattoRuolo).where(ContrattoRuolo.incarico_id == c.id)):
        ruolo.incarico_id = None
    await sessione.delete(c)
    audit(sessione, utente(), "contratti.contratti", contratto_id, "ELIMINA", {"oggetto": c.oggetto[:200]})
    await sessione.commit()
    return nessun_contenuto()


@bp.get("/contratti/<contratto_id>/applicativi")
@lettura
async def applicativi(contratto_id: str):
    """Contratti applicativi di un accordo quadro (scheda annidata)."""
    c = await _contratto(contratto_id)
    if await _macro(c) != MACRO_ACCORDO_QUADRO:
        raise ErroreApi(HTTPStatus.CONFLICT, "Solo un accordo quadro ha contratti applicativi")
    figli = list(await db().scalars(
        select(Contratto).where(Contratto.parent_id == c.id).order_by(Contratto.data_stipula, Contratto.created_at)))  # fmt: skip
    nomi = await _Nomi.carica(figli)
    return {"contratti": [_vista_contratto(x, nomi) for x in figli]}


@bp.get("/contratti/<contratto_id>/dati-atto")
@lettura
async def dati_atto(contratto_id: str):
    """I dati del contratto per preimpostare Atti → Crea atto: il CCNN del codice degli appalti
    (sceglie i modelli di atto), oggetto, CIG, CUP, operatore, importi, ruoli e, per un
    contratto applicativo, l'accordo quadro."""
    c = await _contratto(contratto_id)
    sessione = db()
    nomi = await _Nomi.carica([c])
    vista = _vista_contratto(c, nomi)
    operatore = await sessione.get(OperatoreEconomico, c.operatore_id) if c.operatore_id else None
    padre = await sessione.get(Contratto, c.parent_id) if c.parent_id else None
    tipi_ruolo = {t.id: t for t in await sessione.scalars(select(TipoRuolo))}
    ruoli = await sessione.scalars(select(ContrattoRuolo).where(ContrattoRuolo.contratto_id == c.id))
    return {
        "contratto_id": c.id,
        "ccnn": vista["ccnn"],
        "codice": vista["codice"],
        "tipo": vista["tipo"],
        "macro": vista["macro"],
        "categoria": vista["categoria"],
        "classificazione": vista["classificazione"],
        "anno": c.anno,
        "oggetto": c.oggetto,
        "cig": c.cig,
        "cup": c.cup,
        "importo_aggiudicato": vista["importo_aggiudicato"],
        "oneri_sicurezza": vista["oneri_sicurezza"],
        "importo_contrattuale": vista["importo_contrattuale"],
        "operatore": _vista_operatore(operatore) if operatore else None,
        "accordo_quadro": {"id": padre.id, "oggetto": padre.oggetto, "cig": padre.cig} if padre else None,
        "ruoli": [
            {"ruolo": tipi_ruolo[r.tipo_ruolo_id].codice or tipi_ruolo[r.tipo_ruolo_id].nome,
             "nome_ruolo": tipi_ruolo[r.tipo_ruolo_id].nome, "persona": r.persona}
            for r in ruoli if r.tipo_ruolo_id in tipi_ruolo
        ],
    }  # fmt: skip


# --- Ordini di lavoro --------------------------------------------------------------------------


class OrdineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    numero: int | None = Field(None, ge=1)
    oggetto: str | None = None
    progetto: str | None = Field(None, max_length=255)
    cup: str | None = Field(None, max_length=20)
    data_avvio: date | None = None
    data_fine: date | None = None
    importo: Decimal | None = None
    capitolo: str | None = Field(None, max_length=100)
    sede_id: str | None = Field(None, max_length=36)
    note: str | None = None


def _vista_ordine(o: OrdineLavoro) -> dict:
    return {
        "id": o.id, "contratto_id": o.contratto_id, "numero": o.numero, "oggetto": o.oggetto,
        "progetto": o.progetto, "cup": o.cup, "data_avvio": _data(o.data_avvio), "data_fine": _data(o.data_fine),
        "importo": _num(o.importo), "capitolo": o.capitolo, "sede_id": o.sede_id, "note": o.note,
    }  # fmt: skip


async def _ordine(ordine_id: str) -> OrdineLavoro:
    o = await db().get(OrdineLavoro, ordine_id)
    if o is None or o.ente_id != ente_id():
        raise _non_trovato("Ordine di lavoro")
    return o


async def _numero_libero(contratto_id: str, numero: int, escluso: str | None = None) -> None:
    q = select(OrdineLavoro.id).where(OrdineLavoro.contratto_id == contratto_id, OrdineLavoro.numero == numero)
    if escluso:
        q = q.where(OrdineLavoro.id != escluso)
    if await db().scalar(q.limit(1)) is not None:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Esiste già l'ordine di lavoro n. {numero}")


@bp.get("/contratti/<contratto_id>/ordini")
@lettura
async def elenco_ordini(contratto_id: str):
    """Ordini di lavoro di un affidamento o di un contratto applicativo, con il totale."""
    c = await _contratto(contratto_id)
    ordini = list(await db().scalars(
        select(OrdineLavoro).where(OrdineLavoro.contratto_id == c.id).order_by(OrdineLavoro.numero)))  # fmt: skip
    totale = sum((o.importo or Decimal(0)) for o in ordini)
    return {"ordini": [_vista_ordine(o) for o in ordini], "totale_importo": float(totale)}


@bp.post("/contratti/<contratto_id>/ordini")
@scrittura
async def nuovo_ordine(contratto_id: str):
    """Nuovo ordine di lavoro; senza numero, il successivo all'ultimo del contratto."""
    c = await _contratto(contratto_id)
    if await _macro(c) not in (MACRO_AFFIDAMENTO, MACRO_APPLICATIVO):
        raise ErroreApi(HTTPStatus.CONFLICT, "Gli ordini di lavoro sono di affidamenti e contratti applicativi")
    dati = corpo(OrdineIn).model_dump(exclude_unset=True)
    sessione = db()
    if dati.get("numero") is None:
        ultimo = await sessione.scalar(select(func.max(OrdineLavoro.numero)).where(OrdineLavoro.contratto_id == c.id))
        dati["numero"] = (ultimo or 0) + 1
    await _numero_libero(c.id, dati["numero"])
    o = OrdineLavoro(ente_id=ente_id(), contratto_id=c.id, **dati)
    sessione.add(o)
    await sessione.flush()
    audit(sessione, utente(), "contratti.ordini", o.id, "CREA", {"contratto": c.id})
    await sessione.commit()
    return _vista_ordine(o), HTTPStatus.CREATED


@bp.put("/ordini/<ordine_id>")
@scrittura
async def modifica_ordine(ordine_id: str):
    o = await _ordine(ordine_id)
    dati = corpo(OrdineIn).model_dump(exclude_unset=True)
    if dati.get("numero") is None:
        dati.pop("numero", None)
    else:
        await _numero_libero(o.contratto_id, dati["numero"], escluso=o.id)
    for k, v in dati.items():
        setattr(o, k, v)
    sessione = db()
    audit(sessione, utente(), "contratti.ordini", o.id, "MODIFICA", {"campi": sorted(dati)})
    await sessione.commit()
    return _vista_ordine(o)


@bp.delete("/ordini/<ordine_id>")
@scrittura
async def elimina_ordine(ordine_id: str):
    o = await _ordine(ordine_id)
    sessione = db()
    await sessione.delete(o)
    audit(sessione, utente(), "contratti.ordini", ordine_id, "ELIMINA")
    await sessione.commit()
    return nessun_contenuto()


# --- Ruoli -------------------------------------------------------------------------------------


class RuoloIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tipo_ruolo_id: int | None = None
    contratto_id: str | None = None  # per i ruoli mappati da un incarico: il contratto servito
    persona: str | None = Field(None, max_length=255)
    utente_id: str | None = None
    operatore_id: str | None = None
    data_inizio: date | None = None
    data_fine: date | None = None
    note: str | None = None


async def _vista_ruoli(ruoli: list[ContrattoRuolo]) -> list[dict]:
    sessione = db()
    tipi = {t.id: t for t in await sessione.scalars(select(TipoRuolo))}
    ids = {x for r in ruoli for x in (r.contratto_id, r.incarico_id) if x}
    contratti = {}
    if ids:
        righe = await sessione.execute(select(Contratto.id, Contratto.oggetto, Contratto.cig).where(Contratto.id.in_(ids)))
        contratti = {r.id: r for r in righe}
    operatori = {}
    ids_op = {r.operatore_id for r in ruoli if r.operatore_id}
    if ids_op:
        righe = await sessione.execute(
            select(OperatoreEconomico.id, OperatoreEconomico.ragione_sociale).where(OperatoreEconomico.id.in_(ids_op)))  # fmt: skip
        operatori = {r[0]: r[1] for r in righe}

    def breve(cid: str | None) -> dict | None:
        x = contratti.get(cid) if cid else None
        return {"id": x.id, "oggetto": x.oggetto, "cig": x.cig} if x else None

    return [
        {
            "id": r.id, "tipo_ruolo_id": r.tipo_ruolo_id,
            "ruolo": tipi[r.tipo_ruolo_id].codice if r.tipo_ruolo_id in tipi else None,
            "nome_ruolo": tipi[r.tipo_ruolo_id].nome if r.tipo_ruolo_id in tipi else None,
            "contratto_id": r.contratto_id, "contratto": breve(r.contratto_id),
            "incarico_id": r.incarico_id, "incarico": breve(r.incarico_id),
            "persona": r.persona, "utente_id": r.utente_id,
            "operatore_id": r.operatore_id, "operatore": operatori.get(r.operatore_id),
            "data_inizio": _data(r.data_inizio), "data_fine": _data(r.data_fine), "note": r.note,
        }
        for r in ruoli
    ]  # fmt: skip


async def _ruolo(ruolo_id: str) -> ContrattoRuolo:
    r = await db().get(ContrattoRuolo, ruolo_id)
    if r is None or r.ente_id != ente_id():
        raise _non_trovato("Ruolo")
    return r


async def _valida_ruolo(dati: dict) -> None:
    sessione = db()
    if "tipo_ruolo_id" in dati and await sessione.get(TipoRuolo, dati["tipo_ruolo_id"] or 0) is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Tipo di ruolo inesistente")
    if dati.get("contratto_id"):
        await _contratto(dati["contratto_id"])
    if dati.get("operatore_id"):
        await _operatore(dati["operatore_id"])


@bp.get("/contratti/<contratto_id>/ruoli")
@lettura
async def elenco_ruoli(contratto_id: str):
    """Ruoli del contratto. Per un incarico professionale, `ruoli_mappati`: i ruoli che
    l'incarico copre (su questo o su altri contratti)."""
    c = await _contratto(contratto_id)
    sessione = db()
    del_contratto = list(await sessione.scalars(
        select(ContrattoRuolo).where(ContrattoRuolo.contratto_id == c.id).order_by(ContrattoRuolo.created_at)))  # fmt: skip
    risposta = {"ruoli": await _vista_ruoli(del_contratto)}
    if await _macro(c) == MACRO_INCARICO:
        mappati = list(await sessione.scalars(
            select(ContrattoRuolo).where(ContrattoRuolo.incarico_id == c.id).order_by(ContrattoRuolo.created_at)))  # fmt: skip
        risposta["ruoli_mappati"] = await _vista_ruoli(mappati)
    return risposta


@bp.post("/contratti/<contratto_id>/ruoli")
@scrittura
async def nuovo_ruolo(contratto_id: str):
    """Nuovo ruolo. Sul contratto: il ruolo svolto nel contratto. Su un incarico professionale
    con `contratto_id` di un altro contratto: il ruolo che l'incarico copre su quel contratto
    (mappatura dei ruoli); senza, un ruolo dell'incarico stesso."""
    c = await _contratto(contratto_id)
    dati = corpo(RuoloIn).model_dump(exclude_unset=True)
    if not dati.get("tipo_ruolo_id"):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare il ruolo")
    await _valida_ruolo(dati)
    if await _macro(c) == MACRO_INCARICO and dati.get("contratto_id") and dati["contratto_id"] != c.id:
        dati["incarico_id"] = c.id
    else:
        dati["contratto_id"] = c.id
    sessione = db()
    r = ContrattoRuolo(ente_id=ente_id(), **dati)
    sessione.add(r)
    await sessione.flush()
    audit(sessione, utente(), "contratti.ruoli", r.id, "CREA", {"contratto": r.contratto_id, "incarico": r.incarico_id})
    await sessione.commit()
    return (await _vista_ruoli([r]))[0], HTTPStatus.CREATED


@bp.put("/ruoli/<ruolo_id>")
@scrittura
async def modifica_ruolo(ruolo_id: str):
    r = await _ruolo(ruolo_id)
    dati = corpo(RuoloIn).model_dump(exclude_unset=True)
    if "tipo_ruolo_id" in dati and not dati["tipo_ruolo_id"]:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare il ruolo")
    if "contratto_id" in dati and not dati["contratto_id"]:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indicare il contratto")
    await _valida_ruolo(dati)
    for k, v in dati.items():
        setattr(r, k, v)
    sessione = db()
    audit(sessione, utente(), "contratti.ruoli", r.id, "MODIFICA", {"campi": sorted(dati)})
    await sessione.commit()
    return (await _vista_ruoli([r]))[0]


@bp.delete("/ruoli/<ruolo_id>")
@scrittura
async def elimina_ruolo(ruolo_id: str):
    r = await _ruolo(ruolo_id)
    sessione = db()
    await sessione.delete(r)
    audit(sessione, utente(), "contratti.ruoli", ruolo_id, "ELIMINA")
    await sessione.commit()
    return nessun_contenuto()
