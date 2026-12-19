"""Area contratti di AURA (progettazione/aura_contratti.md e aura_nocobase.md).

I contratti, gli operatori, i tipi di contratto, le classificazioni, i ruoli e gli interventi sono
le tabelle REALI di NocoBase (database in produzione); nel database di AURA restano i codici degli
appalti (CCNN), il CCNN assegnato a ogni contratto alla nascita (contratti_aura) e gli ordini di
lavoro.

- `/riferimenti`: tipi di contratto, classificazioni, categorie (lettera del codice AAXNN), fasi,
  tipi di ruolo, codici degli appalti, famiglie (per menu a tendina e filtri dell'app);
  `/tabelle/<tabella>`: elenco, aggiunta, modifica, chiusura (18/12/2026: tutte modificabili in AURA,
  tranne le categorie, fissate dal vincolo del database; common/contratti/vocabolari.py). Tipi di ruolo: tabella `tipi_ruolo` dell'archivio + tipi usati
  nei ruoli + elenco di riferimento; `/tabelle/tipi-ruolo/importa` (amministratore) aggiunge alla
  tabella quelli che mancano, con anteprima (common/contratti/tipi_ruolo.py).
- `/operatori`: tabella operatori di NocoBase, ricerca libera, autocompletamento, importazione da
  CSV ed esportazione (anche il modello vuoto). Nessun operatore si cancella: si chiude.
- `/contratti`: filtri anno, classificazione, categoria, operatore, famiglia (Diretti = Affidamenti
  e Servizi professionali, Accordi quadro, Contratti applicativi, Gare, Global), tipo, accordo
  quadro, fase, RUP;
  scheda con le schede annidate: applicativi di un accordo quadro, ordini di lavoro (AURA; dal
  19/12/2026 unico oggetto al posto degli interventi, nome «AQ03CA04 OdL 02», contabilità per OdL fuori
  dai contratti applicativi: common/contratti/odl.py e contabilita_odl.py), ruoli (prima specchio di
  Bitrix24, dal 18/12/2026 modificabili in AURA: `/ruoli`), storico (trigger del database). Gli
  interventi (`/contratti/<id>/interventi`) restano solo in lettura: la migrazione 0115 li ha copiati
  negli OdL. `/odl/riconosci`: un riferimento scritto a un OdL («OdL 4.02», «AQ3CA4-OdL2») risolto.
  Regole: codice, anno, categoria, progressivo e sigla fissi dalla creazione (il codice lo
  assegna il trigger), fase e classificazione modificabili (dal 18/12/2026), RUP scelto
  dalla tabella rup, nessuna cancellazione (valido_al). `/contratti/<id>/dati-atto`: i dati
  con cui Atti → Crea atto si preimposta. `/contratti/<id>/cronologia`: la cronologia del
  contratto con fonte per ogni evento (common/contratti/cronologia.py, progettazione/aura_cronologia.md).
- `/rup`: anagrafica dei RUP (tabella `rup` dell'archivio + `rup_anagrafica` di AURA, codice fiscale e
  data di nascita cifrati e visibili solo con «Usa» sulla scheda RUP); `/rup/import/anteprima` e
  `/rup/import/conferma`: importazione da Word in due tempi (progettazione/aura_rup.md);
  `/rup/import/ricontrolla`: controlli delle righe corrette a mano nell'anteprima; `/rup/unione`,
  `/rup/<id>/unisci`, `/rup/<id>/eliminazione` e DELETE `/rup/<id>`: doppioni (solo amministratore).

Permessi: voce `contratti` della matrice dei gruppi (`mostra` per leggere, `usa` per modificare).
"""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal
from http import HTTPStatus
from typing import Any, Literal

from common.contratti import (
    ETICHETTE_MACRO,
    MACRO_ACCORDO_QUADRO,
    MACRO_AFFIDAMENTO,
    MACRO_CON_ORDINI,
    ha_ordini,
    MACRO_FILTRI,
    MACRO_GLOBAL,
    MACRO_TIPI,
    SOTTOVOCI_CONTRATTI,
    condizione_famiglia,
    famiglia,
    ids_tipi_per_famiglia,
    macro_tipo,
    schede_annidate,
    servizio_professionale,
)
from common.contratti import assistenti
from common.contratti import importazione as imp
from common.contratti import rup_anagrafica as ra
from common.contratti import rup_import as ri
from common.contratti import tipi_ruolo as tr
from common.contratti import vocabolari as voc
from common.contratti import contabilita_odl as codl
from common.contratti import odl as odl_nomi
from common.contratti.modelli import ContrattoAura, OrdineLavoro
from common.cifratura import ErroreCifratura
from common.nocobase import scrittura
from common.nocobase.db import colonne_presenti, colonne_tabella, ha_colonna, messaggio_errore
from common.nocobase.modelli import (
    CATEGORIE_SERVIZI_PROFESSIONALI,
    CodiceAppalti,
    CATEGORIE_CONTRATTO,
    FASI_CONTRATTO,
    FASI_SERVIZI_PROFESSIONALI,
    Classificazione,
    Contratto,
    ContrattoStorico,
    Intervento,
    Operatore,
    Ruolo,
    Rup,
    TipoContratto,
)
from flask import Blueprint, request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import load_only

from deps import (
    audit,
    autenticato,
    db,
    db_nocobase,
    ente,
    ente_id,
    richiede_ente_nocobase,
    utente,
)
from web import ErroreApi, allegato, corpo, file_caricato, nessun_contenuto

try:  # matrice dei permessi per voce del menu (agente amministrazione)
    from auth.gruppi import richiede_voce as _richiede_voce
except ImportError:  # pragma: no cover - modulo sempre presente dopo l'unione delle aree
    _richiede_voce = None

bp = Blueprint("contratti", __name__, url_prefix="/api/v1/contratti")
log = logging.getLogger("atti_api.contratti")

VOCE = "contratti"


def _scheda_della_richiesta(kwargs: dict) -> str | None:
    """Scheda di Contratti toccata dalla richiesta: la tabella di riferimento, gli operatori o i
    contratti (chiavi di common/gruppi.py VOCI_MENU)."""
    if tabella := kwargs.get("tabella"):
        return str(tabella).replace("-", "_")
    parti = request.path.split("/api/v1/contratti/", 1)[-1].split("/")
    return {"operatori": "operatori", "contratti": "contratti", "rup": "rup", "interventi": "contratti",
            "ruoli": "contratti"}.get(parti[0])


def protetto(livello: str):
    """Utente autenticato (qualunque modulo atti-pa abbia l'ente) con la voce `contratti` al
    [livello] indicato: "mostra" per leggere, "usa" per modificare."""

    def decoratore(vista):
        if _richiede_voce is not None:
            # le modifiche chiedono `usa` sulla scheda (contratti.operatori...); le letture la
            # voce Contratti (riferimenti e operatori servono anche alla scheda Contratti)
            scheda = _scheda_della_richiesta if livello == "usa" else None
            vista = _richiede_voce(VOCE, livello, scheda=scheda)(vista)
        return autenticato(modulo=None)(vista)

    return decoratore


lettura = protetto("mostra")
scrittura_ = protetto("usa")


def _non_trovato(cosa: str) -> ErroreApi:
    return ErroreApi(HTTPStatus.NOT_FOUND, f"{cosa} non trovato")


def _num(v: Decimal | None) -> float | None:
    return float(v) if v is not None else None


def _data(v: date | None) -> str | None:
    return v.isoformat() if v else None


def _nb():
    """Sessione di NocoBase, solo per l'ente a cui appartengono i dati."""
    richiede_ente_nocobase()
    return db_nocobase()


def _chi() -> str:
    return utente().username


async def _salva(*sessioni) -> None:
    try:
        for s in dict.fromkeys(sessioni):
            await s.commit()
    except DBAPIError as e:
        for s in dict.fromkeys(sessioni):
            await s.rollback()
        testo = messaggio_errore(e)
        stato = HTTPStatus.CONFLICT if "già usato" in testo else HTTPStatus.UNPROCESSABLE_ENTITY
        raise ErroreApi(stato, f"Il database dell'archivio ha rifiutato la modifica: {testo}") from e


def _intero(nome: str, *alias: str) -> int | None:
    for n in (nome, *alias):
        valore = (request.args.get(n) or "").strip()
        if valore:
            try:
                return int(valore)
            except ValueError as e:
                raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Parametro {n} non valido") from e
    return None


# --- Tabelle di riferimento --------------------------------------------------------------------


def _vista_codice(x: CodiceAppalti) -> dict:
    # «ccnn» = codice della tabella di NocoBase (D163, D50, D50C, D36, D36C): nome tenuto per l'app
    facoltativi = x.__dict__
    return {
        "id": x.id, "ccnn": x.codice, "codice": x.codice, "denominazione": x.denominazione,
        "riferimento_normativo": facoltativi.get("riferimento_normativo"),
        "urn_normattiva": facoltativi.get("urn_normattiva"),
        "vigenza_inizio": _data(x.vigenza_inizio), "vigenza_fine": _data(x.vigenza_fine), "note": x.note,
    }  # fmt: skip


def _vista_tipo(t: TipoContratto) -> dict:
    macro = macro_tipo(t.sigla) or MACRO_AFFIDAMENTO
    return {"id": t.id, "sigla": t.sigla, "denominazione": t.denominazione, "codice": t.sigla, "nome": t.denominazione,
            "macro": macro, "attivo": t.valido_al is None, "note": t.note,
            "di_sistema": (t.sigla or "").upper() in voc.SIGLE_DI_SISTEMA}  # fmt: skip


def _vista_classificazione(c: Classificazione) -> dict:
    return {"id": c.id, "sigla": c.sigla, "denominazione": c.denominazione, "codice": c.sigla,
            "nome": c.denominazione, "criterio": c.criterio, "ordine": c.ordine, "attivo": c.valido_al is None,
            "note": c.note, "bitrix_id": c.bitrix_id}  # fmt: skip


def _categorie() -> list[dict]:
    return [{"id": k, "codice": k, "nome": v} for k, v in CATEGORIE_CONTRATTO.items()]


async def _tipi(anche_chiusi: bool = False) -> list[TipoContratto]:
    s = _nb()
    q = (await scrittura.seleziona(s, TipoContratto, anche_chiusi=anche_chiusi)).order_by(TipoContratto.sigla)
    return list((await s.scalars(q)).all())


async def _classificazioni(anche_chiusi: bool = False) -> list[Classificazione]:
    s = _nb()
    q = await scrittura.seleziona(s, Classificazione, anche_chiusi=anche_chiusi)
    return list((await s.scalars(q.order_by(Classificazione.ordine, Classificazione.sigla))).all())


async def _tipi_ruolo() -> list[str]:
    """Nomi dei tipi di ruolo: tabella `tipi_ruolo` dell'archivio, valori di `ruoli.tipo_ruolo` ed
    elenco di riferimento (common/contratti/tipi_ruolo.py)."""
    voci, _ = await tr.elenco(_nb())
    return tr.nomi(voci)


async def _codici() -> list[CodiceAppalti]:
    """Codici degli appalti: tabella unica di NocoBase (29/11/2026); vuota se non c'è ancora."""
    s = _nb()
    if not await colonne_tabella(s, "codici_appalti"):
        return []
    q = await scrittura.seleziona(s, CodiceAppalti)
    return list(await s.scalars(q.order_by(CodiceAppalti.vigente_dal, CodiceAppalti.codice)))


async def _rup(solo_attivi: bool = True) -> list[Rup]:
    s = _nb()
    colonne = await colonne_presenti(s, Rup)
    q = select(Rup).options(load_only(*[getattr(Rup, c) for c in colonne], raiseload=True)).order_by(Rup.nome)
    if solo_attivi:
        q = q.where(or_(Rup.attivo.is_(None), Rup.attivo.is_(True)))
    return list((await s.scalars(q)).all())


def _vista_rup(r: Rup, colonne: set[str]) -> dict:
    return {"id": r.id, "nome": r.nome, "email": r.email, "attivo": r.attivo,
            "nome_firma": r.nome_firma if "nome_firma" in colonne else None}  # fmt: skip


@bp.get("/riferimenti")
@lettura
async def riferimenti():
    """Vocabolari per i menu a tendina e i filtri dell'app."""
    colonne_rup = set(await colonne_presenti(_nb(), Rup))
    return {
        "tipi": [_vista_tipo(x) for x in await _tipi()],
        "classificazioni": [_vista_classificazione(x) for x in await _classificazioni()],
        "categorie": _categorie(),
        "fasi": list(FASI_CONTRATTO),
        "fasi_servizi_professionali": list(FASI_SERVIZI_PROFESSIONALI),
        "tipi_ruolo": await _tipi_ruolo(),
        "codici": [_vista_codice(x) for x in await _codici()],
        "rup": [_vista_rup(r, colonne_rup) for r in await _rup()],
        "famiglie": list(MACRO_TIPI),
        # sottovoci di Contratti nell'ordine del menu (Diretti = affidamenti e servizi professionali)
        "sottovoci": list(SOTTOVOCI_CONTRATTI),
        "etichette_famiglie": ETICHETTE_MACRO,
    }


_TABELLE = ("tipi", "codici", "tipi-ruolo", "classificazioni", "categorie")


@bp.get("/tabelle/<tabella>")
@lettura
async def elenco_tabella(tabella: str):
    if tabella == "tipi":
        return {"voci": [_vista_tipo(x) for x in await _tipi(anche_chiusi=True)], "sola_lettura": False,
                "sigle_di_sistema": list(voc.SIGLE_DI_SISTEMA)}
    if tabella == "classificazioni":
        return {"voci": [_vista_classificazione(x) for x in await _classificazioni(anche_chiusi=True)], "sola_lettura": False}
    if tabella == "tipi-ruolo":
        voci, sch = await tr.elenco(_nb())
        return {"voci": [v.vista(-i) for i, v in enumerate(voci, 1)], "sola_lettura": sch is None,
                "tabella_presente": sch is not None,
                "da_importare": sum(1 for v in voci if v.dove != "archivio")}  # fmt: skip
    if tabella == "categorie":
        return {"voci": _categorie(), "sola_lettura": True, "nota": voc.TABELLE_SOLA_LETTURA["categorie"]}
    if tabella == "codici":
        return {"voci": [_vista_codice(x) for x in await _codici()], "sola_lettura": not await colonne_tabella(_nb(), "codici_appalti"),
                "nota": "Tabella unica dei codici degli appalti (usata anche dal servizio di documenti)"}
    raise _non_trovato("Tabella")


class ImportaTipiRuoloIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conferma: bool = False
    # nomi delle voci da aggiungere (dall'anteprima); vuoto con la conferma = tutte
    nomi: list[str] | None = None


@bp.post("/tabelle/<tabella>/importa")
@scrittura_
async def importa_tipi_ruolo(tabella: str):
    """«Importa i tipi di ruolo» (solo amministratore): senza `conferma` l'anteprima (colonne trovate
    nella tabella `tipi_ruolo` dell'archivio e voci che mancano: tipi usati nei ruoli ed elenco di
    riferimento); con `conferma` aggiunge le voci (solo righe nuove: niente si modifica o si cancella)."""
    if tabella != "tipi-ruolo":
        raise _non_trovato("Tabella")
    if not _e_amministratore():
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Importare i tipi di ruolo è riservato all'amministratore")
    dati = corpo(ImportaTipiRuoloIn)
    s = _nb()
    voci, sch = await tr.elenco(s)
    nuove = tr.da_importare(voci)
    try:
        tr.controlla(sch)
    except tr.ErroreImportazione as e:
        if dati.conferma:
            raise ErroreApi(HTTPStatus.CONFLICT, str(e)) from e
        return {"importabile": False, "motivo": str(e), "colonne": sch.descrivi() if sch else None,
                "voci": [v.vista(-i) for i, v in enumerate(nuove, 1)], "gia_presenti": 0}  # fmt: skip
    gia = sum(1 for v in voci if v.dove == "archivio")
    if not dati.conferma:
        return {"importabile": True, "motivo": None, "colonne": sch.descrivi(),
                "voci": [v.vista(-i) for i, v in enumerate(nuove, 1)], "gia_presenti": gia}  # fmt: skip
    if dati.nomi is not None:
        scelti = {tr.chiave(n) for n in dati.nomi}
        nuove = [v for v in nuove if tr.chiave(v.nome) in scelti]
    try:
        aggiunti = await tr.importa(s, sch, nuove, _chi())
    except DBAPIError as e:
        await s.rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY,
                        f"Il database dell'archivio ha rifiutato i tipi di ruolo: {messaggio_errore(e)}") from e
    audit(db(), utente(), "contratti.tipi_ruolo", "", "IMPORTA", {"aggiunti": aggiunti})
    await _salva(s, db())
    return {"aggiunti": aggiunti, "nomi": [v.nome for v in nuove], "gia_presenti": gia}


async def _voce_orm(modello, voce_id: int):
    o = await scrittura.leggi(_nb(), modello, voce_id)
    if o is None:
        raise _non_trovato("Voce")
    return o


def _errore_voce(e: Exception) -> ErroreApi:
    conflitto = isinstance(e, voc.ErroreVoce) and e.conflitto or isinstance(e, tr.ErroreImportazione)
    return ErroreApi(HTTPStatus.CONFLICT if conflitto else HTTPStatus.UNPROCESSABLE_ENTITY, str(e))


async def _vista_voce(tabella: str, voce_id: int | None) -> dict:
    if tabella == "tipi":
        return _vista_tipo(await _voce_orm(TipoContratto, voce_id))
    if tabella == "classificazioni":
        return _vista_classificazione(await _voce_orm(Classificazione, voce_id))
    if tabella == "codici":
        s = _nb()
        o = await _voce_orm(CodiceAppalti, voce_id)
        await scrittura.ricarica(s, o)
        return _vista_codice(o)
    voci, _ = await tr.elenco(_nb())
    return next((v.vista(-i) for i, v in enumerate(voci, 1) if v.id == voce_id), {"id": voce_id})


def _controlla_tabella(tabella: str) -> None:
    if tabella in voc.TABELLE_SOLA_LETTURA:
        raise ErroreApi(HTTPStatus.CONFLICT, voc.TABELLE_SOLA_LETTURA[tabella])
    if tabella not in voc.TABELLE_MODIFICABILI:
        raise _non_trovato("Tabella")


def _dati_voce() -> dict:
    dati = request.get_json(silent=True)
    if not isinstance(dati, dict):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Corpo della richiesta: un oggetto JSON")
    return dati


@bp.post("/tabelle/<tabella>")
@scrittura_
async def nuova_voce(tabella: str):
    """Nuova voce di una tabella di riferimento (18/12/2026: tutte modificabili in AURA, tranne le
    categorie): tipi di contratto, classificazioni, codici degli appalti, tipi di ruolo."""
    _controlla_tabella(tabella)
    dati = _dati_voce()
    s = _nb()
    try:
        if tabella == "tipi":
            nuovo_id = await voc.nuovo_tipo(s, dati, _chi())
        elif tabella == "classificazioni":
            nuovo_id = await voc.nuova_classificazione(s, dati, _chi())
        elif tabella == "codici":
            nuovo_id = await voc.nuovo_codice(s, dati, _chi())
        else:
            sch = await tr.schema(s)
            await tr.aggiungi(s, sch, dati, _chi())
            nuovo_id = None
    except (voc.ErroreVoce, tr.ErroreImportazione, ValueError) as e:
        await s.rollback()
        raise _errore_voce(e) from e
    except DBAPIError as e:
        await s.rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Il database ha rifiutato la voce: {messaggio_errore(e)}") from e
    audit(db(), utente(), f"contratti.{tabella.replace('-', '_')}", str(nuovo_id or ""), "CREA",
          {k: v for k, v in dati.items() if k != "id"})  # fmt: skip
    await _salva(s, db())
    if nuovo_id is None:  # tipi di ruolo: la voce si ritrova per nome
        voci, _ = await tr.elenco(_nb())
        nome = tr.chiave(dati.get("nome"))
        return next((v.vista(-i) for i, v in enumerate(voci, 1) if tr.chiave(v.nome) == nome), {}), HTTPStatus.CREATED
    return await _vista_voce(tabella, nuovo_id), HTTPStatus.CREATED


@bp.put("/tabelle/<tabella>/<int:voce_id>")
@scrittura_
async def modifica_voce(tabella: str, voce_id: int):
    _controlla_tabella(tabella)
    dati = _dati_voce()
    s = _nb()
    try:
        if tabella == "tipi":
            campi = await voc.modifica_tipo(s, await _voce_orm(TipoContratto, voce_id), dati, _chi())
        elif tabella == "classificazioni":
            campi = await voc.modifica_classificazione(s, await _voce_orm(Classificazione, voce_id), dati, _chi())
        elif tabella == "codici":
            campi = await voc.modifica_codice(s, await _voce_orm(CodiceAppalti, voce_id), dati, _chi())
        else:
            campi = await tr.modifica(s, await tr.schema(s), voce_id, dati, _chi())
    except LookupError as e:
        raise ErroreApi(HTTPStatus.NOT_FOUND, str(e)) from e
    except (voc.ErroreVoce, tr.ErroreImportazione, ValueError) as e:
        await s.rollback()
        raise _errore_voce(e) from e
    audit(db(), utente(), f"contratti.{tabella.replace('-', '_')}", str(voce_id), "MODIFICA", {"campi": campi})
    await _salva(s, db())
    return await _vista_voce(tabella, voce_id)


@bp.delete("/tabelle/<tabella>/<int:voce_id>")
@scrittura_
async def elimina_voce(tabella: str, voce_id: int):
    """Tipi di contratto e classificazioni si chiudono (valido_al); i codici degli appalti si
    cancellano solo se nessun contratto li usa; i tipi di ruolo si chiudono o, senza valido_al, si
    cancellano se nessun ruolo li usa."""
    _controlla_tabella(tabella)
    s = _nb()
    try:
        if tabella == "tipi":
            await voc.chiudi_tipo(s, await _voce_orm(TipoContratto, voce_id), _chi())
            esito = "CHIUDE"
        elif tabella == "classificazioni":
            scrittura.chiudi(await _voce_orm(Classificazione, voce_id), _chi())
            esito = "CHIUDE"
        elif tabella == "codici":
            await voc.elimina_codice(s, await _voce_orm(CodiceAppalti, voce_id))
            esito = "ELIMINA"
        else:
            esito = "CHIUDE" if await tr.elimina(s, await tr.schema(s), voce_id, _chi()) == "chiusa" else "ELIMINA"
    except LookupError as e:
        raise ErroreApi(HTTPStatus.NOT_FOUND, str(e)) from e
    except (voc.ErroreVoce, tr.ErroreImportazione, ValueError) as e:
        await s.rollback()
        raise _errore_voce(e) from e
    audit(db(), utente(), f"contratti.{tabella.replace('-', '_')}", str(voce_id), esito)
    try:
        await _salva(s, db())
    except ErroreApi as e:
        # un collegamento del database (es. un modello del servizio di documenti) impedisce la cancellazione
        raise ErroreApi(HTTPStatus.CONFLICT, e.detail) from e
    return nessun_contenuto()


# --- Operatori economici -----------------------------------------------------------------------


def _vista_operatore(o: Operatore) -> dict:
    return {
        "id": o.id, **{c: getattr(o, c) for c in imp.COLONNE_OPERATORI}, "uuid": o.uuid,
        "bitrix_company_id": o.bitrix_company_id, "bitrix_contact_id": o.bitrix_contact_id,
        "origine": o.origine, "valido_al": _data(o.valido_al),
        "ragione_sociale": o.denominazione,  # nome della versione precedente dell'app
    }  # fmt: skip


class OperatoreIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    denominazione: str | None = Field(None, max_length=200)
    tipo: str | None = Field(None, max_length=20)
    partita_iva: str | None = Field(None, max_length=15)
    codice_fiscale: str | None = Field(None, max_length=20)
    pec: str | None = Field(None, max_length=150)
    indirizzo: str | None = Field(None, max_length=200)
    localita: str | None = Field(None, max_length=100)
    ordine_professionale: str | None = Field(None, max_length=100)
    numero_iscrizione: str | None = Field(None, max_length=30)
    note: str | None = None


def _filtro_testo(q: str):
    simile = f"%{q.lower()}%"
    return or_(
        func.lower(Operatore.denominazione).like(simile),
        func.lower(Operatore.partita_iva).like(simile),
        func.lower(Operatore.codice_fiscale).like(simile),
        func.lower(Operatore.localita).like(simile),
    )


async def _operatore(operatore_id: int) -> Operatore:
    o = await scrittura.leggi(_nb(), Operatore, operatore_id)
    if o is None:
        raise _non_trovato("Operatore")
    return o


def _dati_operatore(attuale: Operatore | None = None) -> dict:
    dati = corpo(OperatoreIn).model_dump(exclude_unset=True)
    for k, v in list(dati.items()):
        if isinstance(v, str):
            dati[k] = v.strip() or None
    if "partita_iva" in dati:
        dati["partita_iva"] = imp.pulisci_piva(dati["partita_iva"])
    if "codice_fiscale" in dati:
        dati["codice_fiscale"] = imp.pulisci_cf(dati["codice_fiscale"])
    if dati.get("tipo"):
        dati["tipo"] = dati["tipo"].lower()
    completi = {**({c: getattr(attuale, c) for c in imp.COLONNE_OPERATORI} if attuale else {}), **dati}
    motivo = imp.valida_operatore(completi)
    if motivo:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, motivo[0].upper() + motivo[1:])
    return dati


@bp.get("/operatori")
@lettura
async def elenco_operatori():
    """Operatori validi in ordine di denominazione; `q` cerca in denominazione, partita IVA,
    codice fiscale e località; `tipo` filtra per tipo (impresa, professionista, ente; più tipi
    separati da virgola); `limit` (massimo 5000) e `offset` per le pagine. `per_tipo`: quanti
    operatori di ciascun tipo con la ricerca attuale (per i numeri del filtro)."""
    q = (request.args.get("q") or "").strip()
    tipi = [t.strip().lower() for t in (request.args.get("tipo") or "").split(",") if t.strip()]
    limite = min(max(int(request.args.get("limit", 1000) or 1000), 1), 5000)
    scarto = max(int(request.args.get("offset", 0) or 0), 0)
    s = _nb()
    base = await scrittura.seleziona(s, Operatore)
    if q:
        base = base.where(_filtro_testo(q))
    per_tipo = await _conta_per_tipo(s, base)
    if tipi:
        base = base.where(Operatore.tipo.in_(tipi))
    totale = await scrittura.conta(s, base)
    righe = await s.scalars(base.order_by(Operatore.denominazione, Operatore.id).limit(limite).offset(scarto))
    return {"operatori": [_vista_operatore(o) for o in righe], "totale": totale, "per_tipo": per_tipo}


async def _conta_per_tipo(s, base) -> dict[str, int]:
    """{tipo: numero} sugli operatori della query `base` (senza filtro di tipo)."""
    sotto = base.with_only_columns(Operatore.tipo).subquery()
    righe = (await s.execute(select(sotto.c.tipo, func.count()).group_by(sotto.c.tipo))).all()
    return {(t or ""): n for t, n in righe}


@bp.get("/operatori/autocompleta")
@lettura
async def autocompleta_operatori():
    """Suggerimenti per il campo di ricerca libera: al massimo 20 operatori, prima quelli la
    cui denominazione inizia con il testo."""
    q = (request.args.get("q") or "").strip()
    if not q:
        return {"operatori": []}
    s = _nb()
    inizia = func.lower(Operatore.denominazione).like(f"{q.lower()}%")
    base = (await scrittura.seleziona(s, Operatore)).where(_filtro_testo(q))
    righe = await s.scalars(base.order_by(inizia.desc(), Operatore.denominazione).limit(20))
    return {"operatori": [
        {"id": o.id, "denominazione": o.denominazione, "ragione_sociale": o.denominazione, "partita_iva": o.partita_iva,
         "codice_fiscale": o.codice_fiscale, "localita": o.localita, "comune": o.localita} for o in righe
    ]}  # fmt: skip


@bp.get("/operatori/csv")
@scrittura_  # un'esportazione: con «Mostra» (sola consultazione) no
async def esporta_operatori():
    """CSV degli operatori (UTF-8 con BOM, separatore ;). Con `modello=1`, o senza operatori,
    il modello vuoto con le sole intestazioni, da compilare e importare."""
    if request.args.get("modello") in ("1", "true", "si"):
        operatori = []
    else:
        s = _nb()
        operatori = list(await s.scalars((await scrittura.seleziona(s, Operatore)).order_by(Operatore.denominazione)))
    nome = "operatori.csv" if operatori else "modello_operatori.csv"
    return allegato(imp.csv_operatori(operatori), "text/csv; charset=utf-8", nome)


@bp.post("/operatori/importa")
@scrittura_
async def importa_operatori():
    """Importa gli operatori da un CSV (campo "file"; separatore ; , o tab; anche xlsx) nella
    tabella di NocoBase: crea i nuovi e aggiorna quelli riconosciuti da partita IVA, codice
    fiscale o denominazione. Le righe sbagliate si scartano con il motivo."""
    file = file_caricato()
    nome = file.filename or "operatori.csv"
    if not nome.lower().endswith((".csv", ".txt", ".xlsx")):
        raise ErroreApi(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Formato non supportato: CSV o xlsx")
    contenuto = file.read(10 * 1024 * 1024 + 1)
    if len(contenuto) > 10 * 1024 * 1024:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "File troppo grande (massimo 10 MB)")
    try:
        righe = imp.leggi_tabella(contenuto, nome)
    except Exception as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"File non leggibile: {e}") from e
    s = _nb()
    try:
        esito = await imp.importa_operatori(s, _chi(), righe)
    except DBAPIError as e:
        await s.rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Il database ha rifiutato gli operatori: {messaggio_errore(e)}") from e
    audit(db(), utente(), "contratti.operatori", "-", "IMPORTA",
          {"file": nome, "creati": esito["creati"], "aggiornati": esito["aggiornati"], "scartati": len(esito["scartati"])})  # fmt: skip
    await _salva(s, db())
    return esito


async def _contratti_dell_operatore(operatore_id: int) -> int:
    s = _nb()
    q = (await scrittura.seleziona(s, Contratto)).where(Contratto.operatore_id == operatore_id)
    return await scrittura.conta(s, q)


@bp.get("/operatori/<int:operatore_id>")
@lettura
async def leggi_operatore(operatore_id: int):
    o = await _operatore(operatore_id)
    vista = _vista_operatore(o)
    vista["contratti"] = await _contratti_dell_operatore(o.id)
    return vista


@bp.post("/operatori")
@scrittura_
async def nuovo_operatore():
    dati = _dati_operatore()
    s = _nb()
    if await imp.trova_operatore(s, {k: dati.get(k) for k in ("partita_iva", "codice_fiscale")}):
        raise ErroreApi(HTTPStatus.CONFLICT, "Esiste già un operatore con questa partita IVA o codice fiscale")
    dati["tipo"] = dati.get("tipo") or imp.tipo_predefinito(dati)
    nuovo_id = await scrittura.inserisci(s, Operatore, _chi(), dati)
    audit(db(), utente(), "contratti.operatori", str(nuovo_id), "CREA")
    await _salva(s, db())
    return _vista_operatore(await _operatore(nuovo_id)), HTTPStatus.CREATED


@bp.put("/operatori/<int:operatore_id>")
@scrittura_
async def modifica_operatore(operatore_id: int):
    o = await _operatore(operatore_id)
    dati = _dati_operatore(attuale=o)
    s = _nb()
    if (dati.get("partita_iva") or dati.get("codice_fiscale")) and await imp.trova_operatore(
            s, {k: dati.get(k) for k in ("partita_iva", "codice_fiscale")}, escluso=o.id):  # fmt: skip
        raise ErroreApi(HTTPStatus.CONFLICT, "Esiste già un operatore con questa partita IVA o codice fiscale")
    for k, v in dati.items():
        setattr(o, k, v)
    scrittura.segna_modifica(o, _chi())
    audit(db(), utente(), "contratti.operatori", str(o.id), "MODIFICA", {"campi": sorted(dati)})
    await _salva(s, db())
    return _vista_operatore(await _operatore(operatore_id))


@bp.delete("/operatori/<int:operatore_id>")
@scrittura_
async def elimina_operatore(operatore_id: int):
    """L'operatore non si cancella: si chiude la validità (valido_al), se non ha contratti."""
    o = await _operatore(operatore_id)
    if await _contratti_dell_operatore(o.id):
        raise ErroreApi(HTTPStatus.CONFLICT, "L'operatore ha dei contratti: non si può chiudere")
    scrittura.chiudi(o, _chi())
    audit(db(), utente(), "contratti.operatori", str(operatore_id), "CHIUDE")
    await _salva(_nb(), db())
    return nessun_contenuto()


# --- Contratti ---------------------------------------------------------------------------------

# colonne che AURA non scrive mai (trigger, sistema) e il motivo. Dal 18/12/2026 (decisione dell'utente:
# «aura deve essere autonoma anche da bitrix24») fase (`stato`) e classificazione si modificano in AURA,
# con i controlli dei vincoli del database; bitrix_id resta tecnico (non è nel modello di scrittura).
_NON_MODIFICABILI = {
    "codice": "il codice lo assegna il database alla creazione e non si cambia",
    "progressivo": "il progressivo lo assegna il database alla creazione",
    "codice_appalti_id_nocobase": "campo del servizio di documenti di NocoBase",
    # 19/12/2026: lo scrivono solo il RUP del contratto e l'amministratore (routers/assistenti_rup.py)
    "assistente_rup_email": "l'assistente al RUP si sceglie in Contratti → Assistenti (RUP del contratto o amministratore)",
}
_FISSI = ("anno", "categoria", "sigla_operatore")


class ContrattoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # fissi dalla creazione (solo in POST)
    anno: int | None = Field(None, ge=2000, le=2099)
    categoria: str | None = Field(None, min_length=1, max_length=1)
    sigla_operatore: str | None = Field(None, pattern=r"^[A-Z]{2,4}$")
    codice: str | None = Field(None, max_length=6)  # solo utenze (AAU + MT, BT, GN, GC, AA) e global service GSNN
    # modificabili
    oggetto_breve: str | None = Field(None, min_length=1, max_length=40)
    titolo: str | None = Field(None, min_length=1, max_length=255)
    tipo_contratto_id: int | None = None
    padre_id: int | None = None
    operatore_id: int | None = None
    cig: str | None = Field(None, max_length=10)
    cup: str | None = Field(None, max_length=15)
    importo: Decimal | None = None
    determina_numero: str | None = Field(None, max_length=30)
    determina_data: date | None = None
    data_inizio: date | None = None
    data_fine: date | None = None
    rup_email: str | None = Field(None, max_length=255)
    percorso_cartella: str | None = Field(None, max_length=400)
    data_avvio_procedura: date | None = None
    note: str | None = None
    # dati di AURA (contratti_aura)
    codice_appalti_id: int | None = None
    data_nascita: date | None = None
    # fase e classificazione: dal 18/12/2026 si modificano in AURA (prima le decideva Bitrix24)
    stato: str | None = Field(None, max_length=20)
    classificazione_id: int | None = None
    # campi che non si scrivono qui: si accettano per dare un messaggio chiaro
    progressivo: int | None = None
    assistente_rup_email: str | None = None


_CAMPI_AURA = ("codice_appalti_id", "data_nascita")


class _Nomi:
    """Nomi dei vocabolari, degli operatori, dei RUP e dati AURA, letti una volta per richiesta."""

    def __init__(self):
        self.tipi: dict[int, TipoContratto] = {}
        self.classificazioni: dict[int, Classificazione] = {}
        self.operatori: dict[int, str] = {}
        self.rup: dict[str, Rup] = {}
        self.codici: dict[int, CodiceAppalti] = {}
        self.aura: dict[int, ContrattoAura] = {}
        self.colonne: set[str] = set()
        self.colonne_rup: set[str] = set()

    @classmethod
    async def carica(cls, contratti: list[Contratto]) -> _Nomi:
        n = cls()
        s = _nb()
        n.colonne = set(await colonne_presenti(s, Contratto))
        n.colonne_rup = set(await colonne_presenti(s, Rup))
        n.tipi = {t.id: t for t in await _tipi(anche_chiusi=True)}
        n.classificazioni = {c.id: c for c in await _classificazioni(anche_chiusi=True)}
        ids = {c.operatore_id for c in contratti if c.operatore_id}
        if ids:
            q = (await scrittura.seleziona(s, Operatore, anche_chiusi=True)).where(Operatore.id.in_(ids))
            n.operatori = {o.id: o.denominazione for o in await s.scalars(q)}
        n.rup = {(r.email or "").lower(): r for r in await _rup(solo_attivi=False)}
        n.codici = {c.id: c for c in await _codici()}
        if contratti:
            q = select(ContrattoAura).where(ContrattoAura.ente_id == ente_id(),
                                            ContrattoAura.contratto_id.in_([c.id for c in contratti]))  # fmt: skip
            n.aura = {a.contratto_id: a for a in await db().scalars(q)}
        return n


def _vista_contratto(c: Contratto, nomi: _Nomi) -> dict:
    tipo = nomi.tipi.get(c.tipo_contratto_id) if c.tipo_contratto_id else None
    macro = famiglia(c.categoria, tipo.sigla if tipo else None, c.padre_id, c.codice)
    classificazione_id = c.classificazione_id if "classificazione_id" in nomi.colonne else None
    classificazione = nomi.classificazioni.get(classificazione_id) if classificazione_id else None
    rup = nomi.rup.get((c.rup_email or "").lower()) if c.rup_email else None
    aura = nomi.aura.get(c.id)
    codice_id = c.codice_appalti_id if "codice_appalti_id" in nomi.colonne else None
    codice = nomi.codici.get(codice_id) if codice_id else None
    vista = {col: (_num(v) if isinstance(v := getattr(c, col), Decimal) else _data(v) if isinstance(v, date) else v)
             for col in nomi.colonne}  # fmt: skip
    vista.update({
        "tipo": tipo.denominazione if tipo else None,
        "tipo_sigla": tipo.sigla if tipo else None,
        "macro": macro,
        "famiglia": ETICHETTE_MACRO[macro],
        "categoria_nome": CATEGORIE_CONTRATTO.get(c.categoria),
        "classificazione": classificazione.denominazione if classificazione else None,
        "operatore": nomi.operatori.get(c.operatore_id),
        "rup": rup.nome if rup else None,
        "rup_nome_firma": (rup.nome_firma if rup and "nome_firma" in nomi.colonne_rup else None) or (rup.nome if rup else None),
        "assistente_rup": _nome_assistente(c, nomi),  # 19/12/2026, colonna della migrazione 0116
        "codice_appalti_aura_id": codice_id,  # nome tenuto per l'app: è contratti.codice_appalti_id
        "ccnn": codice.codice if codice else None,
        "codice_appalti": codice.denominazione if codice else None,
        "data_nascita": _data(aura.data_nascita) if aura else None,
        "schede": list(schede_annidate(macro, c.categoria)),
        # nomi della versione precedente dell'app
        "oggetto": c.titolo, "parent_id": c.padre_id, "tipo_id": c.tipo_contratto_id,
        "importo_contrattuale": _num(c.importo),
    })  # fmt: skip
    return vista


def _nome_assistente(c: Contratto, nomi: _Nomi) -> str | None:
    email = getattr(c, "assistente_rup_email", None) if "assistente_rup_email" in nomi.colonne else None
    if not email:
        return None
    r = nomi.rup.get(email.lower())
    return r.nome if r and r.nome else email


async def _contratto(contratto_id: int) -> Contratto:
    c = await scrittura.leggi(_nb(), Contratto, contratto_id)
    if c is None:
        raise _non_trovato("Contratto")
    return c


async def _macro(c: Contratto) -> str:
    tipo = await scrittura.leggi(_nb(), TipoContratto, c.tipo_contratto_id) if c.tipo_contratto_id else None
    return famiglia(c.categoria, tipo.sigla if tipo else None, c.padre_id, c.codice)


async def _ids_tipi() -> dict[str, list[int]]:
    """Tipi di contratto di accordi quadro, applicativi, gare e global service (anche chiusi)."""
    return ids_tipi_per_famiglia(await _tipi(anche_chiusi=True))


async def _query_contratti():
    s = _nb()
    q = await scrittura.seleziona(s, Contratto, anche_chiusi=request.args.get("storico") in ("1", "true", "si"))
    for nome, colonna, alias in (("anno", Contratto.anno, ()), ("operatore_id", Contratto.operatore_id, ()),
                                 ("tipo_contratto_id", Contratto.tipo_contratto_id, ("tipo_id",)),
                                 ("padre_id", Contratto.padre_id, ("parent_id",))):  # fmt: skip
        valore = _intero(nome, *alias)
        if valore is not None:
            q = q.where(colonna == valore)
    classificazione = _intero("classificazione_id")
    if classificazione is not None:
        if not await ha_colonna(s, Contratto, "classificazione_id"):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La classificazione dei contratti non c'è ancora in archivio")
        q = q.where(Contratto.classificazione_id == classificazione)
    categoria = (request.args.get("categoria") or request.args.get("categoria_id") or "").strip().upper()
    if categoria:
        lettere = categoria.split("|")
        if any(x not in CATEGORIE_CONTRATTO for x in lettere):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Categoria non valida: {', '.join(CATEGORIE_CONTRATTO)}")
        q = q.where(Contratto.categoria.in_(lettere))
    for nome, colonna in (("stato", Contratto.stato), ("rup_email", Contratto.rup_email)):
        valore = (request.args.get(nome) or "").strip()
        if valore:
            q = q.where(colonna == valore)
    macro = (request.args.get("macro") or "").strip()
    if macro:
        famiglie = [m.strip() for m in macro.split("|") if m.strip()]
        if not famiglie or any(m not in MACRO_FILTRI for m in famiglie):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Famiglia non valida: {', '.join(MACRO_FILTRI)}")
        ids = await _ids_tipi()
        q = q.where(or_(*[condizione_famiglia(m, ids) for m in famiglie]))
    testo = (request.args.get("q") or "").strip().lower()
    if testo:
        simile = f"%{testo}%"
        condizioni = [func.lower(c).like(simile) for c in (Contratto.titolo, Contratto.oggetto_breve, Contratto.codice,
                                                            Contratto.cig, Contratto.cup, Contratto.determina_numero)]  # fmt: skip
        # 19/12/2026: «AQ3CA4», «AQ3CA4 OdL 2», «AQ03CA04-OdL02» trovano il contratto AQ03CA04 (odl.py)
        rif = odl_nomi.interpreta_odl(testo)
        codice = (rif.contratto if rif is not None else None) or odl_nomi.normalizza_codice(testo)
        if codice:
            condizioni.append(Contratto.codice == codice)
        q = q.where(or_(*condizioni))
    return q


@bp.get("/contratti")
@lettura
async def elenco_contratti():
    """Contratti filtrati per `anno`, `classificazione_id`, `categoria` (lettere, anche più d'una
    con "|", in OR), `operatore_id`, `macro` (famiglia, anche più d'una con "|", in OR; `diretto` =
    affidamenti e servizi professionali, poi `gara`, `global`), `tipo_contratto_id`, `padre_id`, `stato` (fase),
    `rup_email`, `q` (titolo, codice, CIG, CUP, determina), `storico=1` (anche i chiusi); dal più
    recente. `limit` (massimo 5000) e `offset` per le pagine."""
    q = await _query_contratti()
    limite = min(max(_intero("limit") or 1000, 1), 5000)
    scarto = max(_intero("offset") or 0, 0)
    s = _nb()
    totale = await scrittura.conta(s, q)
    contratti = list(await s.scalars(
        q.order_by(Contratto.anno.desc(), Contratto.categoria, Contratto.progressivo.desc(), Contratto.id.desc())
        .limit(limite).offset(scarto)))  # fmt: skip
    nomi = await _Nomi.carica(contratti)
    return {"contratti": [_vista_contratto(c, nomi) for c in contratti], "totale": totale}


@bp.get("/contratti/anni")
@lettura
async def anni_contratti():
    """Gli anni che hanno contratti, dal più recente (filtro per anno)."""
    s = _nb()
    anni = await s.scalars(select(Contratto.anno).distinct().where(Contratto.valido_al.is_(None)).order_by(Contratto.anno.desc()))
    return {"anni": list(anni)}


async def _valida_contratto(dati: dict, attuale: Contratto | None = None) -> None:
    """Campi scrivibili e riferimenti esistenti (tipo, operatore, accordo quadro, RUP)."""
    s = _nb()
    for campo, motivo in _NON_MODIFICABILI.items():
        if campo in dati:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"«{campo}» non si modifica da AURA: {motivo}")
    if attuale is not None:
        for campo in (*_FISSI, "codice"):
            if campo in dati and dati[campo] != getattr(attuale, campo):
                raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY,
                                "Codice, anno, categoria, progressivo e sigla del contratto sono fissi dalla creazione")  # fmt: skip
            dati.pop(campo, None)
    if "data_avvio_procedura" in dati and not await ha_colonna(s, Contratto, "data_avvio_procedura"):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La data di avvio della procedura non c'è in questo archivio")
    if dati.get("tipo_contratto_id") is not None and await scrittura.leggi(s, TipoContratto, dati["tipo_contratto_id"]) is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Tipo di contratto inesistente")
    if dati.get("operatore_id") is not None:
        o = await scrittura.leggi(s, Operatore, dati["operatore_id"], anche_chiusi=False)
        if o is None:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Operatore inesistente")
    if dati.get("rup_email"):
        email = dati["rup_email"].strip().lower()
        if email not in {(r.email or "").lower() for r in await _rup(solo_attivi=False)}:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "RUP non presente nella tabella RUP: sceglierlo dall'elenco")
        dati["rup_email"] = next(r.email for r in await _rup(solo_attivi=False) if (r.email or "").lower() == email)
    if dati.get("padre_id") is not None:
        padre = await scrittura.leggi(s, Contratto, dati["padre_id"])
        if padre is None or await _macro(padre) != MACRO_ACCORDO_QUADRO:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "L'accordo quadro indicato non esiste")
        if attuale is not None and padre.id == attuale.id:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Un contratto non può essere padre di se stesso")
    if dati.get("codice_appalti_id") is not None and await scrittura.leggi(s, CodiceAppalti, dati["codice_appalti_id"]) is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Codice degli appalti inesistente")
    if "stato" in dati:
        # fase (D82): valori del vincolo ck_contratti_stato; i servizi professionali hanno meno fasi
        if not dati["stato"]:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La fase è obbligatoria")
        dati["stato"] = str(dati["stato"]).strip().lower()
        if dati["stato"] not in FASI_CONTRATTO:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Fase non valida: {', '.join(FASI_CONTRATTO)}")
        categoria = dati.get("categoria") or (attuale.categoria if attuale is not None else None)
        if categoria in CATEGORIE_SERVIZI_PROFESSIONALI and dati["stato"] not in FASI_SERVIZI_PROFESSIONALI:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY,
                            f"Fase non valida per un servizio professionale: {', '.join(FASI_SERVIZI_PROFESSIONALI)}")
    if "classificazione_id" in dati:
        if not await ha_colonna(s, Contratto, "classificazione_id"):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La classificazione dei contratti non c'è ancora in archivio")
        if dati["classificazione_id"] is not None and await scrittura.leggi(s, Classificazione, dati["classificazione_id"]) is None:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Classificazione inesistente")


async def _aggiorna_aura(c: Contratto, dati_aura: dict, *, nascita_predefinita: date | None = None) -> None:
    """Dati di AURA del contratto (data di nascita) e codice degli appalti in NocoBase
    (contratti.codice_appalti_id): si assegna alla nascita e resta, salvo cambio esplicito."""
    codice_id = dati_aura.pop("codice_appalti_id", None)
    q = select(ContrattoAura).where(ContrattoAura.ente_id == ente_id(), ContrattoAura.contratto_id == c.id)
    a = await db().scalar(q)
    if a is None:
        a = ContrattoAura(ente_id=ente_id(), contratto_id=c.id, contratto_uuid=c.uuid)
        db().add(a)
    for k, v in dati_aura.items():
        setattr(a, k, v)
    if a.data_nascita is None:
        a.data_nascita = nascita_predefinita
    s = _nb()
    if not await ha_colonna(s, Contratto, "codice_appalti_id"):
        return
    if codice_id is not None:
        c.codice_appalti_id = codice_id
    elif c.codice_appalti_id is None:
        vigente = await imp.codice_alla_nascita(s, a.data_nascita)
        if vigente is not None:
            c.codice_appalti_id = vigente.id
    await s.flush()


def _nascita(c: Contratto, colonne: set[str]) -> date | None:
    """Data di nascita (avvio del procedimento) se AURA non ne ha una: avvio della procedura,
    determina, inizio."""
    avvio = c.data_avvio_procedura if "data_avvio_procedura" in colonne else None
    return avvio or c.determina_data or c.data_inizio


@bp.get("/contratti/<int:contratto_id>")
@lettura
async def leggi_contratto(contratto_id: int):
    c = await _contratto(contratto_id)
    padre = await scrittura.leggi(_nb(), Contratto, c.padre_id) if c.padre_id else None
    nomi = await _Nomi.carica([c] + ([padre] if padre else []))
    vista = _vista_contratto(c, nomi)
    vista["padre"] = vista["parent"] = (
        {"id": padre.id, "codice": padre.codice, "titolo": padre.titolo, "oggetto": padre.titolo, "cig": padre.cig}
        if padre else None
    )  # fmt: skip
    return vista


@bp.post("/contratti")
@scrittura_
async def nuovo_contratto():
    """Nuovo contratto nella tabella di NocoBase: anno, categoria, sigla, oggetto breve e titolo;
    il codice (AAXNN, AQNN, AQNNCANN, GSNN, gare AAGNN) e il progressivo li assegna il trigger (le
    utenze vanno con il codice; un global service già esistente, es. GS04, si può scrivere). Il
    codice degli appalti (AURA), se non indicato, è quello vigente alla nascita."""
    dati = corpo(ContrattoIn).model_dump(exclude_unset=True)
    for campo in ("anno", "categoria", "oggetto_breve", "titolo"):
        if not dati.get(campo):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Campo obbligatorio: {campo}")
    dati["categoria"] = dati["categoria"].upper()
    if dati["categoria"] not in CATEGORIE_CONTRATTO:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Categoria non valida: {', '.join(CATEGORIE_CONTRATTO)}")
    tipo = await scrittura.leggi(_nb(), TipoContratto, dati["tipo_contratto_id"]) if dati.get("tipo_contratto_id") else None
    global_service = macro_tipo(tipo.sigla if tipo else None) == MACRO_GLOBAL
    if dati.get("codice") and dati["categoria"] != "U" and not global_service:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY,
                        "Il codice lo assegna il database (si scrive solo per le utenze e per un global service GSNN già esistente)")
    if dati["categoria"] == "U" and not dati.get("codice"):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Utenze: il codice (AAU seguito da MT, BT, GN, GC o AA) va scritto")
    codice = dati.pop("codice", None)
    await _valida_contratto(dati)
    dati_aura = {k: dati.pop(k) for k in _CAMPI_AURA if k in dati}
    if codice:
        dati["codice"] = codice
    dati.setdefault("sigla_operatore", "XX")
    s = _nb()
    try:
        nuovo_id = await scrittura.inserisci(s, Contratto, _chi(), dati)
    except DBAPIError as e:
        await s.rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Il database ha rifiutato il contratto: {messaggio_errore(e)}") from e
    c = await _contratto(nuovo_id)
    await scrittura.ricarica(s, c)
    await _aggiorna_aura(c, dati_aura, nascita_predefinita=_nascita(c, set(await colonne_presenti(s, Contratto))))
    audit(db(), utente(), "contratti.contratti", str(c.id), "CREA", {"codice": c.codice})
    await _salva(s, db())
    return _vista_contratto(c, await _Nomi.carica([c])), HTTPStatus.CREATED


@bp.put("/contratti/<int:contratto_id>")
@scrittura_
async def modifica_contratto(contratto_id: int):
    """Modifica i campi inviati (modificato_da = utente AURA: lo storico di NocoBase lo registra).
    Il codice degli appalti assegnato alla nascita non cambia con le date: si cambia solo
    indicandolo (`codice_appalti_id`)."""
    c = await _contratto(contratto_id)
    dati = corpo(ContrattoIn).model_dump(exclude_unset=True)
    await _valida_contratto(dati, attuale=c)
    rup_cambiato = "rup_email" in dati and (dati["rup_email"] or "").lower() != (c.rup_email or "").lower()
    dati_aura = {k: dati.pop(k) for k in _CAMPI_AURA if k in dati}
    for k, v in dati.items():
        setattr(c, k, v)
    s = _nb()
    if dati:
        scrittura.segna_modifica(c, _chi())
    try:
        await s.flush()
    except DBAPIError as e:
        await s.rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Il database ha rifiutato la modifica: {messaggio_errore(e)}") from e
    await _aggiorna_aura(c, dati_aura, nascita_predefinita=_nascita(c, set(await colonne_presenti(s, Contratto))))
    # assistente al RUP (19/12/2026): con un nuovo RUP resta ma è da confermare (common/contratti/assistenti.py)
    avviso_assistente = await assistenti.dopo_cambio_rup(s, c, _chi()) if rup_cambiato else None
    audit(db(), utente(), "contratti.contratti", str(c.id), "MODIFICA",
          {"campi": sorted([*dati, *dati_aura]), **({"assistente_rup": avviso_assistente} if avviso_assistente else {})})
    await _salva(s, db())
    if rup_cambiato and dati.get("rup_email"):
        # AURA alimenta Bitrix24: invio immediato del nuovo RUP (progettazione/aura_bitrix.md)
        from routers.webhook import accoda_dopo_modifica

        await accoda_dopo_modifica("contratto", contratti_id=[contratto_id])
    c = await _contratto(contratto_id)
    await scrittura.ricarica(s, c)
    vista = _vista_contratto(c, await _Nomi.carica([c]))
    if avviso_assistente:
        vista["avviso_assistente"] = avviso_assistente
    return vista


@bp.delete("/contratti/<int:contratto_id>")
@scrittura_
async def elimina_contratto(contratto_id: int):
    """Il contratto non si cancella: si chiude la validità (valido_al, registrato nello storico);
    non se è un accordo quadro con contratti applicativi validi."""
    c = await _contratto(contratto_id)
    s = _nb()
    figli = (await scrittura.seleziona(s, Contratto)).where(Contratto.padre_id == c.id)
    if await scrittura.conta(s, figli):
        raise ErroreApi(HTTPStatus.CONFLICT, "L'accordo quadro ha contratti applicativi validi: chiudili prima")
    scrittura.chiudi(c, _chi())
    audit(db(), utente(), "contratti.contratti", str(contratto_id), "CHIUDE", {"codice": c.codice})
    await _salva(s, db())
    return nessun_contenuto()


@bp.get("/contratti/<int:contratto_id>/applicativi")
@lettura
async def applicativi(contratto_id: int):
    """Contratti applicativi di un accordo quadro (scheda annidata)."""
    c = await _contratto(contratto_id)
    if await _macro(c) != MACRO_ACCORDO_QUADRO:
        raise ErroreApi(HTTPStatus.CONFLICT, "Solo un accordo quadro ha contratti applicativi")
    s = _nb()
    q = (await scrittura.seleziona(s, Contratto)).where(Contratto.padre_id == c.id)
    figli = list(await s.scalars(q.order_by(Contratto.anno, Contratto.codice)))
    nomi = await _Nomi.carica(figli)
    # ordini di lavoro di ciascun applicativo: numero, ordinato e residuo
    ordini: dict[int, list] = {}
    if figli:
        for o in await db().scalars(select(OrdineLavoro).where(
                OrdineLavoro.ente_id == ente_id(), OrdineLavoro.contratto_id.in_([x.id for x in figli]))):
            ordini.setdefault(o.contratto_id, []).append(o)
    out = []
    for x in figli:
        r = riepilogo_ordini(x.importo, ordini.get(x.id, []))
        out.append({**_vista_contratto(x, nomi), "odl": r["ordini_validi"], "odl_ordinato": r["ordinato"],
                    "odl_residuo": r["residuo"]})
    return {"contratti": out}


@bp.get("/contratti/<int:contratto_id>/interventi")
@lettura
async def interventi(contratto_id: int):
    """Interventi collegati al contratto, SOLO IN LETTURA dal 19/12/2026 (decisione dell'utente: «gli
    interventi sono superati, diventano OdL per tutti»): la migrazione 0115 li ha copiati negli ordini
    di lavoro; per ciascuno `odl` è il nome dell'OdL che lo sostituisce (vuoto se non convertito)."""
    c = await _contratto(contratto_id)
    s = _nb()
    q = (await scrittura.seleziona(s, Intervento)).where(Intervento.contratto_id == c.id)
    righe = list(await s.scalars(q.order_by(Intervento.codice)))
    convertiti = {}
    if righe:
        qo = select(OrdineLavoro.intervento_id, OrdineLavoro.numero).where(
            OrdineLavoro.ente_id == ente_id(), OrdineLavoro.intervento_id.in_([i.id for i in righe]))
        convertiti = {i: odl_nomi.nome_odl(c.codice, n) for i, n in (await db().execute(qo)).all()}
    return {"interventi": [{**_vista_intervento(i), "odl": convertiti.get(i.id)} for i in righe],
            "sola_lettura": True, "avviso": AVVISO_INTERVENTI}


AVVISO_INTERVENTI = ("Gli interventi sono diventati ordini di lavoro (19/12/2026): si aggiungono e si modificano "
                     "nella scheda «Ordini di lavoro» del contratto")


# --- Interventi (fino al 18/12/2026) e ruoli scritti da AURA ------------------------------------------
# Decisione dell'utente del 18/12: «aura deve essere autonoma anche da bitrix24». Le righe create da AURA
# hanno bitrix_id vuoto (la migrazione 0109 lo rende facoltativo); bitrix_id non si scrive mai a mano.
# Le copie notturne andranno cambiate per non sovrascrivere più (aura_contratti.md, «Da fare nelle
# copie notturne»). «Elimina» chiude la validità (valido_al). Dal 19/12/2026 gli interventi non si
# scrivono più (sono OdL): le rotte di scrittura rispondono 410.


class RuoloIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titolo: str | None = Field(None, max_length=255)
    tipo_ruolo: str | None = Field(None, max_length=100)
    contratto_id: int | None = None
    contratto_servito_id: int | None = None
    collega_nome: str | None = Field(None, max_length=100)
    collega: str | None = Field(None, max_length=100)  # nome usato dall'app
    stato: str | None = Field(None, max_length=60)
    data_inizio: date | None = None
    data_fine: date | None = None
    compenso: Decimal | None = None
    note: str | None = None


def _vista_intervento(i: Intervento) -> dict:
    return {"id": i.id, "codice": i.codice, "titolo": i.titolo, "categoria": i.categoria, "stato": i.stato,
            "contratto_id": i.contratto_id, "sede_id": i.sede_id, "classificazione_id": i.classificazione_id,
            "data_inizio": _data(i.data_inizio), "data_fine": _data(i.data_fine), "importo": _num(i.importo),
            "ordine_di_lavoro": i.ordine_di_lavoro, "rup_nome": i.rup_nome, "note": i.note,
            "bitrix_id": i.bitrix_id, "origine": i.origine}  # fmt: skip


async def _controlla_collegati(dati: dict) -> None:
    s = _nb()
    for campo, modello, cosa in (("contratto_id", Contratto, "Contratto"), ("contratto_servito_id", Contratto, "Contratto servito"),
                                 ("sede_id", None, "Sede"), ("classificazione_id", Classificazione, "Classificazione")):  # fmt: skip
        if dati.get(campo) is None:
            continue
        if modello is None:
            from common.nocobase.modelli import Sede

            modello = Sede
        if await scrittura.leggi(s, modello, dati[campo]) is None:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"{cosa} inesistente")
    if dati.get("data_inizio") and dati.get("data_fine") and dati["data_fine"] < dati["data_inizio"]:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La data di fine precede quella di inizio")


def _fase_riga(dati: dict) -> dict:
    """Fase di interventi e ruoli: lo stesso elenco dei contratti (decisione dell'utente del 18/12,
    12:35: «l'elenco di fasi è quello dei contratti, per tutti»); vuota ammessa. I valori arrivati da
    Bitrix24 fuori elenco restano finché qualcuno non li cambia."""
    if "stato" in dati:
        fase = (dati["stato"] or "").strip().lower() or None
        if fase is not None and fase not in FASI_CONTRATTO:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Fase non valida: {', '.join(FASI_CONTRATTO)}")
        dati["stato"] = fase
    return dati


async def _scrivi_riga(s, fn):
    try:
        return await fn()
    except DBAPIError as e:
        await s.rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Il database ha rifiutato la riga: {messaggio_errore(e)}") from e


@bp.post("/contratti/<int:contratto_id>/interventi")
@bp.put("/interventi/<int:intervento_id>")
@bp.delete("/interventi/<int:intervento_id>")
@scrittura_
async def scrivi_intervento(contratto_id: int | None = None, intervento_id: int | None = None):
    """Gli interventi non si scrivono più (19/12/2026): sono ordini di lavoro."""
    raise ErroreApi(HTTPStatus.GONE, AVVISO_INTERVENTI)


async def _ruolo(ruolo_id: int) -> Ruolo:
    r = await scrittura.leggi(_nb(), Ruolo, ruolo_id)
    if r is None:
        raise _non_trovato("Ruolo")
    return r


async def _dati_ruolo(dati: dict, nuovo: bool) -> dict:
    if "collega" in dati:
        dati["collega_nome"] = dati.pop("collega")
    if (nuovo or "titolo" in dati) and not (dati.get("titolo") or "").strip():
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Campo obbligatorio: titolo")
    s = _nb()
    v8 = await ha_colonna(s, Ruolo, "contratto_servito_id")
    for campo in ("contratto_servito_id", "collega_nome"):
        if campo in dati and not v8:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Contratto servito e collega arrivano con la migrazione v8 dell'archivio")
    return _fase_riga(dati)


@bp.post("/contratti/<int:contratto_id>/ruoli")
@scrittura_
async def nuovo_ruolo(contratto_id: int):
    """Nuovo ruolo: per un contratto servito (DL, CSE... che servono il contratto, `contratto_servito_id`
    = questo contratto, salvo indicazione diversa); con `mappato=1` il ruolo che il professionista di
    questo servizio professionale copre (`contratto_id` = questo contratto)."""
    c = await _contratto(contratto_id)
    dati = await _dati_ruolo(corpo(RuoloIn).model_dump(exclude_unset=True), nuovo=True)
    if request.args.get("mappato") in ("1", "true", "si"):
        dati["contratto_id"] = c.id
    elif await ha_colonna(_nb(), Ruolo, "contratto_servito_id"):
        dati.setdefault("contratto_servito_id", c.id)
    else:
        dati.setdefault("contratto_id", c.id)
    await _controlla_collegati(dati)
    s = _nb()
    nuovo_id = await _scrivi_riga(s, lambda: scrittura.inserisci(s, Ruolo, _chi(), dati))
    audit(db(), utente(), "contratti.ruoli", str(nuovo_id), "CREA", {"contratto_id": c.id})
    await _salva(s, db())
    r = await _ruolo(nuovo_id)
    return (await _vista_ruoli([r], await ha_colonna(s, Ruolo, "contratto_servito_id")))[0], HTTPStatus.CREATED


@bp.put("/ruoli/<int:ruolo_id>")
@scrittura_
async def modifica_ruolo(ruolo_id: int):
    r = await _ruolo(ruolo_id)
    dati = await _dati_ruolo(corpo(RuoloIn).model_dump(exclude_unset=True), nuovo=False)
    await _controlla_collegati({"data_inizio": r.data_inizio, "data_fine": r.data_fine, **dati})
    for k, v in dati.items():
        setattr(r, k, v)
    s = _nb()
    if dati:
        scrittura.segna_modifica(r, _chi())
    audit(db(), utente(), "contratti.ruoli", str(r.id), "MODIFICA", {"campi": sorted(dati)})
    await _salva(s, db())
    r = await _ruolo(ruolo_id)
    return (await _vista_ruoli([r], await ha_colonna(s, Ruolo, "contratto_servito_id")))[0]


@bp.delete("/ruoli/<int:ruolo_id>")
@scrittura_
async def elimina_ruolo(ruolo_id: int):
    r = await _ruolo(ruolo_id)
    scrittura.chiudi(r, _chi())
    audit(db(), utente(), "contratti.ruoli", str(r.id), "CHIUDE")
    await _salva(_nb(), db())
    return nessun_contenuto()


@bp.get("/contratti/<int:contratto_id>/storico")
@lettura
async def storico(contratto_id: int):
    """Storico delle modifiche (scritto dal trigger trg_contratti_storico_upd di NocoBase)."""
    c = await _contratto(contratto_id)
    s = _nb()
    q = (await scrittura.seleziona(s, ContrattoStorico, anche_chiusi=True)).where(ContrattoStorico.contratto_id == c.id)
    return {"storico": [
        {"id": x.id, "campo": x.campo, "prima": x.valore_prima, "dopo": x.valore_dopo, "utente": x.modificato_da_utente,
         "il": x.creato_il.isoformat(timespec="seconds") if x.creato_il else None}
        for x in await s.scalars(q.order_by(ContrattoStorico.id.desc()).limit(500))
    ]}  # fmt: skip


async def _vista_ruoli(ruoli: list[Ruolo], v8: bool) -> list[dict]:
    s = _nb()
    ids = {x for r in ruoli for x in (r.contratto_id, r.contratto_servito_id if v8 else None) if x}
    brevi = {}
    if ids:
        q = (await scrittura.seleziona(s, Contratto, anche_chiusi=True)).where(Contratto.id.in_(ids))
        brevi = {x.id: {"id": x.id, "codice": x.codice, "titolo": x.titolo, "oggetto": x.titolo, "cig": x.cig}
                 for x in await s.scalars(q)}  # fmt: skip
    return [{
        "id": r.id, "titolo": r.titolo, "ruolo": r.tipo_ruolo, "nome_ruolo": r.tipo_ruolo, "tipo_ruolo": r.tipo_ruolo,
        "contratto_id": r.contratto_id, "contratto": brevi.get(r.contratto_id),
        "contratto_servito_id": r.contratto_servito_id if v8 else None,
        "contratto_servito": brevi.get(r.contratto_servito_id) if v8 else None,
        "collega": r.collega_nome if v8 else None, "stato": r.stato,
        "data_inizio": _data(r.data_inizio), "data_fine": _data(r.data_fine), "compenso": _num(r.compenso),
        "note": r.note, "bitrix_id": r.bitrix_id, "origine": r.origine,
    } for r in ruoli]  # fmt: skip


@bp.get("/contratti/<int:contratto_id>/ruoli")
@lettura
async def elenco_ruoli(contratto_id: int):
    """Ruoli (D87; prima specchio di Bitrix24, dal 18/12/2026 modificabili in AURA): `ruoli` = chi serve questo contratto
    (contratto_servito_id, dalla v8); per un servizio professionale `ruoli_mappati` = i ruoli
    che il professionista copre con questo contratto sui contratti serviti."""
    c = await _contratto(contratto_id)
    s = _nb()
    v8 = await ha_colonna(s, Ruolo, "contratto_servito_id")
    base = await scrittura.seleziona(s, Ruolo)
    risposta: dict[str, Any] = {"v8": v8, "sola_lettura": False}
    if v8:
        serviti = list(await s.scalars(base.where(Ruolo.contratto_servito_id == c.id).order_by(Ruolo.id)))
        risposta["ruoli"] = await _vista_ruoli(serviti, v8)
    else:
        risposta["ruoli"] = []
        risposta["avviso"] = "Il contratto servito dai ruoli arriva con la migrazione v8 dell'archivio"
    if servizio_professionale(await _macro(c), c.categoria):
        mappati = list(await s.scalars(base.where(Ruolo.contratto_id == c.id).order_by(Ruolo.id)))
        risposta["ruoli_mappati"] = await _vista_ruoli(mappati, v8)
    return risposta


@bp.get("/contratti/<int:contratto_id>/dati-atto")
@lettura
async def dati_atto(contratto_id: int):
    """I dati del contratto per preimpostare Atti → Crea atto: il CCNN del codice degli appalti
    (sceglie i modelli di atto), codice AAXNN, titolo, CIG, CUP, operatore, importo, RUP, ruoli e,
    per un contratto applicativo, l'accordo quadro."""
    c = await _contratto(contratto_id)
    s = _nb()
    padre = await scrittura.leggi(s, Contratto, c.padre_id) if c.padre_id else None
    nomi = await _Nomi.carica([c])
    vista = _vista_contratto(c, nomi)
    operatore = await scrittura.leggi(s, Operatore, c.operatore_id) if c.operatore_id else None
    if vista["ccnn"] is None:  # contratto mai aperto in AURA: il codice vigente alla nascita
        vigente = await imp.codice_alla_nascita(s, _nascita(c, nomi.colonne))
        vista["ccnn"], vista["codice_appalti"] = (vigente.codice, vigente.denominazione) if vigente else (None, None)
    v8 = await ha_colonna(s, Ruolo, "contratto_servito_id")
    ruoli = []
    if v8:
        ruoli = list(await s.scalars((await scrittura.seleziona(s, Ruolo)).where(Ruolo.contratto_servito_id == c.id)))
    return {
        "contratto_id": c.id,
        "codice_contratto": c.codice,
        "ccnn": vista["ccnn"],
        "codice": vista["codice_appalti"],
        "tipo": vista["tipo"],
        "macro": vista["macro"],
        "categoria": vista["categoria_nome"],
        "classificazione": vista["classificazione"],
        "anno": c.anno,
        "oggetto": c.titolo,
        "oggetto_breve": c.oggetto_breve,
        "cig": c.cig,
        "cup": c.cup,
        "importo": _num(c.importo),
        "importo_contrattuale": _num(c.importo),
        "determina_numero": c.determina_numero,
        "determina_data": _data(c.determina_data),
        "rup": await _rup_atto(c.rup_email, vista) if c.rup_email else None,
        "percorso_cartella": c.percorso_cartella,
        "operatore": _vista_operatore(operatore) if operatore else None,
        "accordo_quadro": {"id": padre.id, "codice": padre.codice, "oggetto": padre.titolo, "cig": padre.cig} if padre else None,
        "ruoli": [{"ruolo": r.tipo_ruolo, "nome_ruolo": r.tipo_ruolo, "persona": r.collega_nome or r.titolo} for r in ruoli],
    }


async def _rup_atto(email: str, vista: dict) -> dict:
    """Il RUP del contratto per Crea atto: nome, titolo e i segnaposto dell'anagrafica (anche le due
    righe composte «Il sottoscritto …» e «in servizio presso …»). Codice fiscale e data di nascita
    solo per chi può scrivere gli atti o ha «Usa» sulla scheda RUP."""
    out = {"email": email, "nome": vista["rup"], "nome_firma": vista["rup_nome_firma"]}
    riservati = await _puo_vedere_riservati(("contratti.rup", "atti.miei_atti"))
    chiave = impostazioni_cifratura() if riservati else None
    try:
        segnaposto = await ra.segnaposto_per_email(db(), _nb(), ente_id(), email, chiave)
    except ErroreCifratura:
        segnaposto = await ra.segnaposto_per_email(db(), _nb(), ente_id(), email, None)
    out["segnaposto"] = segnaposto
    if segnaposto:
        out["titolo"] = segnaposto["rup_titolo"] or None
        out["dichiarazione"] = segnaposto["rup_dichiarazione"]
        out["servizio"] = segnaposto["rup_servizio"]
    return out


# --- RUP: anagrafica e importazione da Word (progettazione/aura_rup.md) -----------------------


def _adesso():
    from datetime import datetime

    from deps import impostazioni

    return datetime.now(impostazioni().tz)


def impostazioni_cifratura() -> str | None:
    from deps import risorse

    return risorse().settings.chiave_cifratura or None


def _chiave_obbligatoria() -> str:
    chiave = impostazioni_cifratura()
    if not chiave:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "CHIAVE_CIFRATURA non configurata: codice fiscale e data di "
                        "nascita dei RUP si salvano solo cifrati")  # fmt: skip
    return chiave


async def _puo_vedere_riservati(voci: tuple[str, ...] = ("contratti.rup",)) -> bool:
    """«Usa» su una delle voci (Admin sempre)."""
    try:
        from auth.gruppi import verifica_voce
    except ImportError:  # pragma: no cover
        return True
    try:
        await verifica_voce(voci, "usa")
    except ErroreApi:
        return False
    return True


def _scheda_rup(_kwargs: dict) -> str:
    return "rup"


def _rup_protetto(livello: str):
    """Scheda RUP di Contratti: «Mostra» per consultare (codice fiscale e data di nascita
    nascosti), «Usa» per modificare e importare."""

    def decoratore(vista):
        if _richiede_voce is not None:
            vista = _richiede_voce(VOCE, livello, scheda=_scheda_rup)(vista)
        return autenticato(modulo=None)(vista)

    return decoratore


def _errore_righe(e: ra.ErroreRighe) -> ErroreApi:
    righe = "\n".join(f"- riga {i}: {m}" for i, m in e.errori)
    return ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Nessuna riga è stata scritta. Da sistemare:\n{righe}")


@bp.get("/rup")
@_rup_protetto("mostra")
async def elenco_rup_anagrafica():
    """I RUP (anche non attivi) con l'anagrafica; codice fiscale e data di nascita in chiaro solo
    con «Usa» sulla scheda RUP."""
    riservati = await _puo_vedere_riservati()
    chiave = impostazioni_cifratura() if riservati else None
    elenco = await ra.schede(db(), _nb(), ente_id())
    try:
        righe = [s.dati(chiave, riservati and chiave is not None) for s in elenco]
    except ErroreCifratura as e:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, str(e)) from e
    # colonna «Contratti»: contratti correnti con l'e-mail del RUP, tutti i tipi (una sola query)
    conteggi = await ra.contratti_per_email(_nb(), solo_correnti=True)
    for r in righe:
        r["dichiarazione"] = ra.segnaposto(r)["rup_dichiarazione"] if riservati else None
        r["servizio"] = ra.segnaposto(r)["rup_servizio"]
        r["contratti"] = conteggi.get((r["email"] or "").strip().lower(), 0)
    return {"rup": righe, "riservati_visibili": riservati, "segnaposto": ra.SEGNAPOSTO}


class RupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titolo: str | None = Field(None, max_length=20)
    nome: str | None = Field(None, max_length=100)
    cognome: str | None = Field(None, max_length=150)
    forma: Literal["maschile", "femminile"] | None = None
    luogo_nascita: str | None = Field(None, max_length=150)
    data_nascita: date | None = None
    codice_fiscale: str | None = Field(None, max_length=20)
    unita_operativa: str | None = Field(None, max_length=255)
    attivo: bool | None = None
    # solo l'amministratore (errori da correggere a mano, 18/12/2026)
    nome_rup: str | None = Field(None, max_length=255)
    email: str | None = Field(None, max_length=255)


def _e_amministratore() -> bool:
    return utente().ha_ruolo("ADMIN")


@bp.put("/rup/<int:rup_id>")
@_rup_protetto("usa")
async def modifica_rup(rup_id: int):
    """Modifica a mano di un RUP. Nome e cognome della tabella RUP ed e-mail solo per
    l'amministratore: il cambio di e-mail sposta anche i contratti del RUP sulla nuova."""
    dati = corpo(RupIn).model_dump(exclude_unset=True)
    if "data_nascita" in dati and dati["data_nascita"] is not None:
        dati["data_nascita"] = dati["data_nascita"].isoformat()
    s = _nb()
    try:
        esito = await ra.modifica(db(), s, ente_id(), _chiave_obbligatoria(), _chi(), rup_id, dati,
                                  amministratore=_e_amministratore())  # fmt: skip
    except ra.ErroreRighe as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, e.errori[0][1]) from e
    except DBAPIError as e:
        await s.rollback()
        await db().rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Il database ha rifiutato la modifica: {messaggio_errore(e)}") from e
    audit(db(), utente(), "contratti.rup", str(rup_id), "MODIFICA",
          {"campi": sorted(dati), "contratti_aggiornati": esito.get("contratti_aggiornati", 0)})  # fmt: skip
    await _salva(s, db())
    if esito.get("_email_nuove") and esito.get("contratti_aggiornati"):
        from routers.webhook import accoda_dopo_modifica

        await accoda_dopo_modifica("rup", email=esito["_email_nuove"])
    trovate = await ra.schede(db(), _nb(), ente_id(), rup_id=rup_id)
    if not trovate:
        return nessun_contenuto()
    riga = trovate[0].dati(impostazioni_cifratura(), True)
    testi = ra.segnaposto(riga)
    return {**riga, "dichiarazione": testi["rup_dichiarazione"], "servizio": testi["rup_servizio"]}


@bp.get("/rup/unione")
@_rup_protetto("usa")
async def anteprima_unione_rup():
    """Le due righe da unire (`tieni`, `doppione`), con i dati riservati e i contratti di ciascuna:
    per la finestra «Unisci RUP» dell'amministratore. Non scrive nulla."""
    if not _e_amministratore():
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Unire due RUP è riservato all'amministratore")
    try:
        tieni, doppione = int(request.args.get("tieni", "")), int(request.args.get("doppione", ""))
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indica tieni e doppione (id dei RUP)") from e
    chiave = _chiave_obbligatoria()
    s = _nb()
    trovate = {x.rup.id: x for x in await ra.schede(db(), s, ente_id()) if x.rup.id in (tieni, doppione)}
    if tieni not in trovate or doppione not in trovate or tieni == doppione:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "RUP non trovati (servono due RUP diversi)")
    out = {}
    for nome, i in (("tieni", tieni), ("doppione", doppione)):
        d = trovate[i].dati(chiave, True)
        d["contratti"] = await ra.contratti_di(s, d["email"])
        out[nome] = d
    return {**out, "campi": [{"campo": k, "etichetta": ra.ETICHETTE.get(k, "Nome e cognome (tabella RUP)")}
                             for k in ra.CAMPI_UNIONE]}  # fmt: skip


class UnioneRupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doppione_id: int
    scelte: dict[str, Literal["tieni", "doppione"]] = {}
    # casella «Elimina il doppione dopo l'unione» (18/12/2026); senza: il doppione resta non attivo
    elimina_doppione: bool = False


@bp.post("/rup/<int:rup_id>/unisci")
@_rup_protetto("usa")
async def unisci_rup(rup_id: int):
    """Unisce il RUP `doppione_id` in `rup_id` (stessa persona inserita due volte): resta
    `rup_id` con la sua e-mail e i valori scelti campo per campo; i contratti del doppione passano
    a lui; il doppione resta, non attivo, o si elimina con `elimina_doppione`. Solo l'amministratore."""
    if not _e_amministratore():
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Unire due RUP è riservato all'amministratore")
    dati = corpo(UnioneRupIn)
    s = _nb()
    try:
        esito = await ra.unisci(db(), s, ente_id(), _chiave_obbligatoria(), _chi(), rup_id, dati.doppione_id,
                                dict(dati.scelte), elimina_doppione=dati.elimina_doppione)  # fmt: skip
    except ra.ErroreRighe as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, e.errori[0][1]) from e
    except DBAPIError as e:
        await s.rollback()
        await db().rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY,
                        f"Il database ha rifiutato l'unione, nulla è cambiato: {_motivo_rifiuto(e)}") from e  # fmt: skip
    audit(db(), utente(), "contratti.rup", str(rup_id), "UNISCI",
          {"doppione": dati.doppione_id, "contratti_spostati": esito["contratti_spostati"],
           "doppione_eliminato": esito.get("doppione_eliminato", False)})  # fmt: skip
    email_nuove = esito.pop("_email_nuove", [])
    await _salva(s, db())
    if email_nuove:
        from routers.webhook import accoda_dopo_modifica

        await accoda_dopo_modifica("rup", email=email_nuove)
    return esito


def _motivo_rifiuto(e: DBAPIError) -> str:
    testo = messaggio_errore(e)
    if "denied" in testo.lower() or "negat" in testo.lower():
        testo += (" (all'utente del database di AURA manca il permesso DELETE sulla tabella rup: "
                  "va eseguito deploy/datitec/permessi_nocobase_rup.sql)")  # fmt: skip
    return testo


@bp.get("/rup/<int:rup_id>/eliminazione")
@_rup_protetto("usa")
async def anteprima_eliminazione_rup(rup_id: int):
    """Per la finestra «Elimina RUP…»: contratti del RUP (correnti e chiusi) da riversare e altri
    riferimenti. Solo l'amministratore; non scrive nulla."""
    if not _e_amministratore():
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Eliminare un RUP è riservato all'amministratore")
    try:
        return await ra.anteprima_eliminazione(db(), _nb(), ente_id(), rup_id)
    except ra.ErroreRighe as e:
        raise ErroreApi(HTTPStatus.NOT_FOUND, e.errori[0][1]) from e


@bp.delete("/rup/<int:rup_id>")
@_rup_protetto("usa")
async def elimina_rup(rup_id: int):
    """Elimina un RUP (doppioni): se ha contratti, `riversa_a` (id di un altro RUP, nella query o
    nel corpo JSON) è obbligatorio e i contratti passano a lui nella stessa transazione; poi si
    cancellano la riga di `rup` e la sua anagrafica. Solo l'amministratore."""
    if not _e_amministratore():
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Eliminare un RUP è riservato all'amministratore")
    valore = request.args.get("riversa_a")
    if valore is None:
        valore = (request.get_json(silent=True) or {}).get("riversa_a")
    try:
        riversa_a = int(valore) if valore not in (None, "") else None
    except (TypeError, ValueError) as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "riversa_a: indica l'id di un RUP") from e
    s = _nb()
    try:
        esito = await ra.elimina(db(), s, ente_id(), _chi(), rup_id, riversa_a)
    except ra.ErroreRighe as e:
        stato = HTTPStatus.NOT_FOUND if e.errori[0][1] == "RUP non trovato" else HTTPStatus.UNPROCESSABLE_ENTITY
        raise ErroreApi(stato, e.errori[0][1]) from e
    except DBAPIError as e:
        await s.rollback()
        await db().rollback()
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY,
                        f"Il database ha rifiutato l'eliminazione, nulla è cambiato: {_motivo_rifiuto(e)}") from e  # fmt: skip
    audit(db(), utente(), "contratti.rup", str(rup_id), "ELIMINA",
          {"riversati_a": esito["riversati_a"], "contratti_spostati": esito["contratti_spostati"]})  # fmt: skip
    email_nuove = esito.pop("_email_nuove", [])
    await _salva(s, db())
    if email_nuove:
        from routers.webhook import accoda_dopo_modifica

        await accoda_dopo_modifica("rup", email=email_nuove)
    return esito


class RegoleEmailIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    modello: str = Field("", max_length=200)
    nomi: Literal["tutti", "primo"] = "tutti"
    cognomi: Literal["tutti", "primo"] = "tutti"
    separatore: Literal["", ".", "-", "_"] = ""
    parole_multiple: Literal["nome_doppio", "cognome_doppio"] = "nome_doppio"


def _vista_regole(r) -> dict:
    return {"modello": r.modello, "nomi": r.nomi, "cognomi": r.cognomi, "separatore": r.separatore,
            "parole_multiple": r.parole_multiple, "segnaposto": list(ri.SEGNAPOSTO_EMAIL)}  # fmt: skip


@bp.get("/rup/import/impostazioni")
@_rup_protetto("mostra")
async def impostazioni_import_rup():
    """Modello dell'e-mail e regole per nomi e cognomi multipli dell'ente (vuoto finché non lo
    imposta l'utente: nessun dominio predefinito); se Active Directory è configurato."""
    from routers.auth import config_ldap

    return {**_vista_regole(await ra.regole(db(), ente_id())), "ad_configurato": config_ldap(ente()) is not None}


@bp.put("/rup/import/impostazioni")
@_rup_protetto("usa")
async def salva_impostazioni_import_rup():
    dati = corpo(RegoleEmailIn)
    problema = ri.problema_modello(dati.modello)
    if problema:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Modello dell'e-mail: {problema}")
    r = ri.RegoleEmail.da_dict(dati.model_dump())
    await ra.salva_regole(db(), ente_id(), r)
    audit(db(), utente(), "contratti.rup", "-", "IMPOSTAZIONI_IMPORTAZIONE")
    await db().commit()
    return _vista_regole(r)


async def _cerca_in_ad(candidati: list, utente_ad: str, password_ad: str) -> tuple[list | None, dict]:
    """E-mail dei candidati in Active Directory (sola lettura, credenziali di chi importa, mai
    salvate né scritte nei log)."""
    import asyncio

    from deps import risorse
    from ldap3.core.exceptions import LDAPException
    from routers.auth import config_ldap

    config = config_ldap(ente())
    if config is None:
        return None, {"configurato": False, "consultato": False, "messaggio": "Active Directory non configurato"}
    if not utente_ad or not password_ad:
        return None, {"configurato": True, "consultato": False,
                      "messaggio": "Active Directory non consultato: servono il tuo nome utente e la tua password"}
    persone = [(c.nome, c.cognome) if c.stato == ri.RICONOSCIUTO else (None, None) for c in candidati]
    try:
        trovate = await asyncio.wait_for(
            asyncio.to_thread(risorse().authenticator(config).cerca_email, utente_ad, password_ad, persone, 60.0),
            timeout=90,
        )
    except PermissionError as e:
        return None, {"configurato": True, "consultato": False, "messaggio": str(e)}
    except (LDAPException, OSError, asyncio.TimeoutError):
        log.warning("Active Directory non raggiungibile per la ricerca dei RUP")
        return None, {"configurato": True, "consultato": False,
                      "messaggio": "Active Directory non raggiungibile o troppo lento: e-mail solo dal modello"}
    saltate = sum(1 for t, p in zip(trovate, persone) if t is None and p[0])
    messaggio = "Active Directory consultato" + (f" ({saltate} persone non cercate: tempo scaduto)" if saltate else "")
    return trovate, {"configurato": True, "consultato": True, "messaggio": messaggio}


async def _leggi_elenco_rup(contenuto: bytes, nome: str, regola: str):
    """Il file in candidati (rup_formati): formato riconosciuto dal contenuto; .doc e .xls
    convertiti prima con il servizio documenti (LibreOffice)."""
    from common.contratti import rup_formati as rf
    from common.documenti import DocumentiError

    from deps import risorse

    oggi = _adesso().date()
    try:
        return rf.leggi(contenuto, nome, regola, oggi)
    except rf.DaConvertire as e:
        arrivo = rf.CONVERTIRE[e.formato]
        try:
            convertito = await risorse().documenti.converti(contenuto, f"elenco.{e.formato}", arrivo)
        except DocumentiError as errore:
            raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, f"{rf.NOMI_FORMATI[e.formato]}: il servizio di conversione "
                            "(LibreOffice) non risponde. Salva il file come .docx o .xlsx e riprova") from errore  # fmt: skip
        lettura = rf.leggi(convertito, f"elenco.{arrivo}", regola, oggi, formato=arrivo)
        lettura.dettagli.insert(0, f"{rf.NOMI_FORMATI[e.formato]} convertito con LibreOffice")
        lettura.formato = e.formato
        return lettura


@bp.post("/rup/import/anteprima")
@_rup_protetto("usa")
async def anteprima_import_rup():
    """Primo tempo: legge l'elenco (campo «file», solo in memoria: nulla si salva) in Word, Excel,
    LibreOffice o CSV, riconosciuto dal contenuto, e restituisce i candidati con l'azione proposta
    e, per i formati tabellari, la mappa colonne → campi. `modalita`: «importazione» (nuovo,
    aggiorna con le differenze, invariato, da sistemare, non riconosciuto) o «aggiornamento» (solo
    i RUP presenti, per nome e cognome; gli altri «non presenti in AURA»). Campi facoltativi: le
    regole dell'e-mail (altrimenti quelle salvate) e `ad_utente`/`ad_password` per Active
    Directory (solo in Importazione). Non scrive nulla."""
    chiave = _chiave_obbligatoria()
    modalita = request.form.get("modalita") or ra.IMPORTAZIONE
    if modalita not in ra.MODALITA:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Modalità: importazione o aggiornamento")
    file = file_caricato()
    nome = file.filename or "rup"
    contenuto = file.read(10 * 1024 * 1024 + 1)
    if len(contenuto) > 10 * 1024 * 1024:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "File troppo grande (massimo 10 MB)")
    salvate = await ra.regole(db(), ente_id())
    campi = {k: request.form.get(k) for k in ("modello", "nomi", "cognomi", "separatore", "parole_multiple")
             if request.form.get(k) is not None}  # fmt: skip
    regole = ri.RegoleEmail.da_dict({**_vista_regole(salvate), **campi}) if campi else salvate
    problema = ri.problema_modello(regole.modello)
    if problema:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Modello dell'e-mail: {problema}")
    try:
        lettura = await _leggi_elenco_rup(contenuto, nome, regole.parole_multiple)
    except ri.ErroreDocumento as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    finally:
        del contenuto
    candidati = lettura.candidati
    if modalita == ra.IMPORTAZIONE:
        trovate, ad = await _cerca_in_ad(candidati, request.form.get("ad_utente", ""), request.form.get("ad_password", ""))
    else:
        trovate, ad = None, {"configurato": None, "consultato": False,
                             "messaggio": "Aggiornamento: Active Directory non consultato (vale l'e-mail del file)"}
    try:
        s = _nb()
        esistenti = await ra.schede(db(), s, ente_id())
        per_email = await ra.contratti_per_email(s)
        righe = ra.anteprima(candidati, esistenti, regole, chiave, trovate, ad["consultato"], modalita=modalita,
                             contratti_per_email=per_email)  # fmt: skip
    except ErroreCifratura as e:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, str(e)) from e
    conteggi: dict[str, int] = {}
    for r in righe:
        conteggi[r["azione"]] = conteggi.get(r["azione"], 0) + 1
    log.info("Anteprima dei RUP (%s, %s): %d blocchi %s", modalita, lettura.formato, len(righe), conteggi)
    return {"file": nome, "modalita": modalita, "lettura": lettura.out(), "righe": righe, "conteggi": conteggi,
            "ad": ad, "regole": _vista_regole(regole), "campi": [{"campo": k, "etichetta": e} for k, e in ra.CAMPI],
            "nota": "Un campo vuoto nel file non cancella il dato presente in AURA; nessun RUP assente dal file "
                    "viene disattivato o cancellato."}  # fmt: skip


class RigaImportRup(BaseModel):
    model_config = ConfigDict(extra="ignore")
    indice: int = Field(ge=1)
    rup_id: int | None = None
    dati: dict[str, Any]
    campi: list[str] = []


class ConfermaImportRup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file: str = Field("", max_length=255)
    modalita: Literal["importazione", "aggiornamento"] = "importazione"
    righe: list[RigaImportRup] = Field(min_length=1, max_length=2000)


class RigaRicontrollo(BaseModel):
    model_config = ConfigDict(extra="ignore")
    indice: int = Field(ge=1)
    rup_id: int | None = None
    dati: dict[str, Any]
    data_scritta: str | None = Field(None, max_length=60)


class RicontrollaImportRup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    righe: list[RigaRicontrollo] = Field(min_length=1, max_length=2000)


@bp.post("/rup/import/ricontrolla")
@_rup_protetto("usa")
async def ricontrolla_import_rup():
    """Ricontrolla le righe dell'anteprima corrette a mano (data di nascita, codice fiscale,
    nome, e-mail…): dati normalizzati, avvisi e motivi che bloccherebbero la conferma. Non scrive
    nulla e non salva nulla; i dati non vanno nei log."""
    dati = corpo(RicontrollaImportRup)
    return {"righe": [{"indice": r.indice, **ra.ricontrolla(r.dati, r.rup_id, r.data_scritta)} for r in dati.righe]}


@bp.post("/rup/import/conferma")
@_rup_protetto("usa")
async def conferma_import_rup():
    """Secondo tempo: scrive le righe confermate (eventualmente corrette). Un RUP esistente si
    aggiorna solo nei campi scelti; nessun RUP assente dal file si disattiva o si cancella.
    Tutto o niente: se una riga non va, nulla si scrive e si dice quali righe sistemare."""
    dati = corpo(ConfermaImportRup)
    chiave = _chiave_obbligatoria()
    s = _nb()
    try:
        esito = await ra.conferma(db(), s, ente_id(), chiave, _chi(), [r.model_dump() for r in dati.righe],
                                  dati.file or None, _adesso(), modalita=dati.modalita,
                                  puo_modificare_contratti=await _puo_vedere_riservati(("contratti.contratti",)))  # fmt: skip
    except ra.ErroreRighe as e:
        raise _errore_righe(e) from e
    except DBAPIError as e:
        await s.rollback()
        await db().rollback()
        testo = messaggio_errore(e)
        if "denied" in testo.lower() or "1142" in testo:
            raise ErroreApi(HTTPStatus.FORBIDDEN, "Il database dell'archivio non permette ad AURA di scrivere nella tabella "
                            "rup: serve il permesso (istruzioni dell'aggiornamento del 08/12, passo B)") from e  # fmt: skip
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Il database ha rifiutato i RUP: {testo}") from e
    # audit senza dati personali: chi (utente della richiesta), quando, quanti, il nome del file
    audit(db(), utente(), "contratti.rup", "-", "IMPORTA",
          {"file": dati.file or None, "modalita": dati.modalita, "nuovi": esito["nuovi"],
           "aggiornati": esito["aggiornati"], "invariati": esito["invariati"],
           "email_cambiate": esito["email_cambiate"], "contratti_aggiornati": esito["contratti_aggiornati"]})  # fmt: skip
    email_nuove = esito.pop("_email_nuove", [])
    await _salva(s, db())
    log.info("Importazione dei RUP (%s): %d nuovi, %d aggiornati, %d invariati, %d contratti con la nuova e-mail",
             dati.modalita, esito["nuovi"], esito["aggiornati"], esito["invariati"], esito["contratti_aggiornati"])  # fmt: skip
    if email_nuove and esito["contratti_aggiornati"]:
        # AURA alimenta Bitrix24: invio immediato del RUP dei contratti toccati (progettazione/aura_bitrix.md)
        from routers.webhook import accoda_dopo_modifica

        await accoda_dopo_modifica("rup", email=email_nuove)
    return esito


# --- Ordini di lavoro (AURA) -------------------------------------------------------------------
# Dal 19/12/2026 (decisione dell'utente) l'OdL è l'unico oggetto al posto degli interventi, in tutte le
# famiglie con OdL (MACRO_CON_ORDINI); nome «<codice> OdL NN» (common/contratti/odl.py). Fuori dai
# contratti applicativi ogni OdL ha contabilità propria (common/contratti/contabilita_odl.py):
# sottocartella «OdL NN» in 49_Contab, atti contabili collegati (bozze.ordine_id) numerati per OdL,
# importi separati (contabilizzato, liquidato, residuo).

STATI_ODL = ("emesso", "in corso", "sospeso", "concluso", "annullato")


class OrdineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    numero: int | None = Field(None, ge=1)
    stato: Literal["emesso", "in corso", "sospeso", "concluso", "annullato"] | None = None
    data_emissione: date | None = None
    oggetto: str | None = None
    progetto: str | None = Field(None, max_length=255)
    cup: str | None = Field(None, max_length=20)
    data_avvio: date | None = None
    data_fine: date | None = None
    importo: Decimal | None = None
    capitolo: str | None = Field(None, max_length=100)
    sede_id: int | None = None
    note: str | None = None
    # dagli interventi (19/12/2026)
    categoria: Literal["lavori", "servizi", "forniture"] | None = None
    classificazione_id: int | None = None
    rup_nome: str | None = Field(None, max_length=100)


def _vista_ordine(o: OrdineLavoro, codice_contratto: str | None = None, *, contabilita: bool = False,
                  atti: list[dict] | None = None) -> dict:  # fmt: skip
    """`codice` e `nome`: «AQ03CA04 OdL 02» (fino al 18/12 «AQ03CA04-OdL02»); con [contabilita]
    (OdL con contabilità propria) la sottocartella e gli importi separati dagli [atti] collegati."""
    nome = odl_nomi.nome_odl(codice_contratto, o.numero)
    vista = {
        "id": o.id, "contratto_id": o.contratto_id, "numero": o.numero, "stato": o.stato,
        "codice": nome, "nome": nome, "oggetto": o.oggetto,
        "progetto": o.progetto, "cup": o.cup, "data_emissione": _data(o.data_emissione),
        "data_avvio": _data(o.data_avvio), "data_fine": _data(o.data_fine),
        "importo": _num(o.importo), "capitolo": o.capitolo, "sede_id": o.sede_id, "note": o.note,
        "categoria": o.categoria, "classificazione_id": o.classificazione_id, "rup_nome": o.rup_nome,
        "codice_precedente": o.codice_precedente, "intervento_id": o.intervento_id, "bitrix_id": o.bitrix_id,
        "contabilita_propria": contabilita,
    }  # fmt: skip
    if contabilita:
        vista["cartella_contabile"] = f"{codl.CODICE_FASE_CONTABILITA}_Contab/{codl.sottocartella_contabile(o.numero)}"
        vista.update(codl.importi(o.importo, atti or []))
    return vista


def riepilogo_ordini(importo_contratto, ordini: list) -> dict:
    """Ordinato (senza gli annullati) e residuo rispetto all'importo del contratto."""
    validi = [o for o in ordini if (o.stato or "emesso") != "annullato"]
    ordinato = sum((o.importo or Decimal(0)) for o in validi)
    importo = Decimal(str(importo_contratto)) if importo_contratto is not None else None
    return {"ordini_validi": len(validi), "annullati": len(ordini) - len(validi), "ordinato": float(ordinato),
            "importo_contratto": float(importo) if importo is not None else None,
            "residuo": float(importo - ordinato) if importo is not None else None}


async def _ordine(ordine_id: str) -> OrdineLavoro:
    o = await db().get(OrdineLavoro, ordine_id)
    if o is None or o.ente_id != ente_id():
        raise _non_trovato("Ordine di lavoro")
    return o


async def _numero_libero(contratto_id: int, numero: int, escluso: str | None = None) -> None:
    q = select(OrdineLavoro.id).where(OrdineLavoro.ente_id == ente_id(), OrdineLavoro.contratto_id == contratto_id,
                                      OrdineLavoro.numero == numero)  # fmt: skip
    if escluso:
        q = q.where(OrdineLavoro.id != escluso)
    if await db().scalar(q.limit(1)) is not None:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Esiste già l'ordine di lavoro n. {numero}")


async def _dati_ordine(dati: dict) -> dict:
    if dati.get("classificazione_id") is not None and await scrittura.leggi(_nb(), Classificazione, dati["classificazione_id"]) is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Classificazione inesistente")
    return dati


@bp.get("/contratti/<int:contratto_id>/ordini")
@lettura
async def elenco_ordini(contratto_id: int):
    """Ordini di lavoro del contratto con il totale; `contabilita_per_odl` dice se ogni OdL ha la sua
    contabilità (tutti tranne i contratti applicativi) e allora ogni OdL porta sottocartella e importi
    separati (contabilizzato, liquidato, residuo) dagli atti collegati."""
    c = await _contratto(contratto_id)
    ordini = list(await db().scalars(
        select(OrdineLavoro).where(OrdineLavoro.ente_id == ente_id(), OrdineLavoro.contratto_id == c.id)
        .order_by(OrdineLavoro.numero)))  # fmt: skip
    totale = sum((o.importo or Decimal(0)) for o in ordini)
    sedi = await _sedi_scelta()
    propria = codl.contabilita_per_odl(await _macro(c))
    atti = await codl.atti_per_ordine(db(), ente_id(), c.id, [o.id for o in ordini]) if propria and ordini else {}
    return {"ordini": [_vista_ordine(o, c.codice, contabilita=propria, atti=atti.get(o.id)) for o in ordini],
            "totale_importo": float(totale), **riepilogo_ordini(c.importo, ordini), "stati": list(STATI_ODL),
            "sedi": sedi, "contabilita_per_odl": propria,
            "categorie": ["lavori", "servizi", "forniture"]}  # fmt: skip


async def _sedi_scelta() -> list[dict]:
    """Sedi non dismesse per la scelta della sede dell'OdL: id, codice e denominazione."""
    from common.nocobase.modelli import Sede

    s = _nb()
    q = (await scrittura.seleziona(s, Sede)).order_by(Sede.codice)
    return [{"id": x.id, "etichetta": f"{x.codice} {x.denominazione or ''}".strip()}
            for x in await s.scalars(q) if not x.dismessa]


@bp.post("/contratti/<int:contratto_id>/ordini")
@scrittura_
async def nuovo_ordine(contratto_id: int):
    """Nuovo ordine di lavoro; senza numero, il successivo all'ultimo del contratto."""
    c = await _contratto(contratto_id)
    macro = await _macro(c)
    if not ha_ordini(macro, c.categoria):
        if servizio_professionale(macro, c.categoria):
            raise ErroreApi(HTTPStatus.CONFLICT, "I servizi professionali non hanno ordini di lavoro: hanno i ruoli")
        raise ErroreApi(HTTPStatus.CONFLICT, "Gli accordi quadro non hanno ordini di lavoro: si danno nei contratti applicativi")
    dati = await _dati_ordine(corpo(OrdineIn).model_dump(exclude_unset=True))
    if dati.get("stato") is None:
        dati.pop("stato", None)
    sessione = db()
    if dati.get("numero") is None:
        ultimo = await sessione.scalar(select(func.max(OrdineLavoro.numero)).where(
            OrdineLavoro.ente_id == ente_id(), OrdineLavoro.contratto_id == c.id))  # fmt: skip
        dati["numero"] = (ultimo or 0) + 1
    await _numero_libero(c.id, dati["numero"])
    o = OrdineLavoro(ente_id=ente_id(), contratto_id=c.id, contratto_uuid=c.uuid, **dati)
    sessione.add(o)
    await sessione.flush()
    audit(sessione, utente(), "contratti.ordini", o.id, "CREA", {"contratto": c.id})
    await sessione.commit()
    return _vista_ordine(o, c.codice, contabilita=codl.contabilita_per_odl(await _macro(c))), HTTPStatus.CREATED


@bp.put("/ordini/<ordine_id>")
@scrittura_
async def modifica_ordine(ordine_id: str):
    o = await _ordine(ordine_id)
    dati = await _dati_ordine(corpo(OrdineIn).model_dump(exclude_unset=True))
    if "stato" in dati and dati["stato"] is None:
        dati.pop("stato")
    if dati.get("numero") is None:
        dati.pop("numero", None)
    else:
        await _numero_libero(o.contratto_id, dati["numero"], escluso=o.id)
    for k, v in dati.items():
        setattr(o, k, v)
    sessione = db()
    audit(sessione, utente(), "contratti.ordini", o.id, "MODIFICA", {"campi": sorted(dati)})
    await sessione.commit()
    c = await _contratto(o.contratto_id)
    return _vista_ordine(o, c.codice, contabilita=codl.contabilita_per_odl(await _macro(c)))


@bp.delete("/ordini/<ordine_id>")
@scrittura_
async def elimina_ordine(ordine_id: str):
    o = await _ordine(ordine_id)
    sessione = db()
    from common.models import Bozza

    atti = await sessione.scalar(select(func.count()).select_from(Bozza).where(Bozza.ordine_id == o.id))
    if atti:
        raise ErroreApi(HTTPStatus.CONFLICT, f"L'ordine di lavoro ha {atti} atti collegati: annullalo invece di eliminarlo")
    await sessione.delete(o)
    audit(sessione, utente(), "contratti.ordini", ordine_id, "ELIMINA")
    await sessione.commit()
    return nessun_contenuto()


@bp.get("/odl/riconosci")
@lettura
async def riconosci_odl():
    """Un riferimento scritto a un OdL (`q`: «AQ03CA04 OdL 02», «AQ3CA4-OdL2», «OdL 4.02», «4.2», «02»)
    risolto nel contesto del contratto aperto (`contratto_id`, facoltativo) con common/contratti/odl.py:
    il nome, il contratto e l'OdL se esiste; se ambiguo (lo stesso CA in più accordi quadro) i
    candidati, senza indovinare."""
    testo = (request.args.get("q") or "").strip()
    contesto = None
    aq_aperto = False
    if (cid := _intero("contratto_id")) is not None:
        aperto = await _contratto(cid)
        contesto, aq_aperto = aperto.codice, await _macro(aperto) == MACRO_ACCORDO_QUADRO
    s = _nb()
    rif = odl_nomi.interpreta_odl(testo)
    if rif is None:
        return {"riconosciuto": False, "motivo": "Non è un riferimento a un ordine di lavoro"}
    if aq_aperto and rif.contratto is None and rif.ca is None:  # anche con un codice dell'AQ fuori dal formato AQNN
        return {"riconosciuto": True, **odl_nomi.Risoluzione(None, rif.numero, "Dentro un accordo quadro indicare anche il "
                                                             "contratto applicativo (es. OdL 1.02)").come_dict(),
                "contratto": None, "ordine": None}  # fmt: skip
    noti: list[str] = []
    if rif.ca is not None and odl_nomi.accordo_quadro_di(odl_nomi.normalizza_codice(contesto) if contesto else None) is None:
        finale = f"CA{rif.ca:02d}"
        q = (await scrittura.seleziona(s, Contratto)).where(Contratto.codice.like(f"AQ__{finale}"))
        noti = [x.codice for x in await s.scalars(q)]
    r = odl_nomi.risolvi(rif, contesto, noti)
    esito = {"riconosciuto": True, **r.come_dict(), "contratto": None, "ordine": None}
    if r.identificato:
        q = (await scrittura.seleziona(s, Contratto, anche_chiusi=True)).where(Contratto.codice == r.codice)
        c = await s.scalar(q.limit(1))
        if c is not None:
            esito["contratto"] = {"id": c.id, "codice": c.codice, "titolo": c.titolo}
            o = await db().scalar(select(OrdineLavoro).where(
                OrdineLavoro.ente_id == ente_id(), OrdineLavoro.contratto_id == c.id, OrdineLavoro.numero == r.numero))
            if o is not None:
                esito["ordine"] = _vista_ordine(o, c.codice)
            else:
                esito["motivo"] = f"Il contratto {c.codice} non ha l'ordine di lavoro {r.numero:02d}"
        else:
            esito["motivo"] = f"Contratto {r.codice} non trovato"
    return esito


# --- Cronologia del contratto (D2, progettazione/aura_cronologia.md) ----------------------------

MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


async def _cartella_cronologia(c: Contratto) -> tuple[Any, dict]:
    """Cartella del contratto nell'archivio CONTRATTI (percorso_cartella di NocoBase o quella
    ricavata dalle regole v04) e la sua descrizione per l'app, senza il percorso del server."""
    from common import atti_aura

    dati = await atti_aura.contratto(db(), ente_id(), str(c.id), dbn=_nb())
    relativa = (dati or {}).get("cartella")
    info: dict[str, Any] = {"relativa": relativa, "trovata": False, "avviso": None}
    if not relativa:
        info["avviso"] = "Il contratto non ha una cartella nell'archivio: i documenti non sono nella cronologia"
        return None, info
    try:
        cartella = await atti_aura.cartella_contratto(db(), dati, ente_id())
    except atti_aura.CartellaNonValida:
        cartella = None
    if cartella is None:
        info["avviso"] = "L'archivio CONTRATTI non è configurato: i documenti non sono nella cronologia"
        return None, info
    if not atti_aura.dentro(cartella, await atti_aura.radici_consentite(db(), ente_id())):
        info["avviso"] = "La cartella del contratto è fuori dall'archivio: i documenti non sono nella cronologia"
        return None, info
    if not cartella.is_dir():
        info["avviso"] = "La cartella del contratto non esiste nell'archivio"
        return None, info
    info["trovata"] = True
    return cartella, info


async def _usa_contratti() -> None:
    """Le esportazioni e gli scaricamenti chiedono «Usa» sulla scheda Contratti (con «Mostra»,
    sola consultazione, si guarda soltanto: regola del 01/12/2026)."""
    try:
        from auth.gruppi import verifica_voce
    except ImportError:  # pragma: no cover - modulo sempre presente dopo l'unione delle aree
        return
    await verifica_voce(("contratti.contratti",), "usa")


@bp.get("/contratti/<int:contratto_id>/cronologia")
@lettura
async def cronologia(contratto_id: int):
    """Cronologia del contratto calcolata al volo (nessuna tabella): eventi dai dati strutturati
    (fonte = tabella e campo) e dai documenti delle cartelle di fase (fonte = percorso del file),
    con precisione delle date, conflitti, lacune oltre `soglia_lacune` giorni (predefinita 90) e
    scadenze indicative. Con «Mostra» si consulta; `formato=csv|docx` (esportazione) chiede «Usa»."""
    import asyncio

    from common.contratti import cronologia as cr
    from common.contratti.cronologia_fonti import candidati_contratto

    c = await _contratto(contratto_id)
    soglia = _intero("soglia_lacune")
    soglia = cr.SOGLIA_LACUNE_PREDEFINITA if soglia is None else soglia
    if not 7 <= soglia <= 3650:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La soglia delle lacune va da 7 a 3650 giorni")
    formato = (request.args.get("formato") or "json").lower()
    if formato not in ("json", "csv", "docx"):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Formato non ammesso: json, csv o docx")
    if formato != "json":
        await _usa_contratti()
    candidati = await candidati_contratto(_nb(), db(), ente_id(), c)
    cartella, info = await _cartella_cronologia(c)
    avvisi = [info["avviso"]] if info["avviso"] else []
    if cartella is not None:
        documenti, altri = await asyncio.to_thread(cr.documenti_cartella, cartella)
        candidati += documenti
        avvisi += altri
        info["documenti"] = len(documenti)
    risultato = cr.costruisci(candidati, soglia_lacune=soglia, aperto=c.stato not in cr.FASI_CHIUSE)
    risultato.update({
        "contratto": {"id": c.id, "codice": c.codice, "titolo": c.titolo, "stato": c.stato},
        "cartella": info, "avvisi": avvisi,
    })  # fmt: skip
    nome = f"cronologia_{c.codice or c.id}"
    if formato == "csv":
        return allegato(cr.csv_cronologia(risultato), "text/csv; charset=utf-8", f"{nome}.csv")
    if formato == "docx":
        return allegato(await _docx_cronologia(risultato), MIME_DOCX, f"{nome}.docx")
    return risultato


async def _docx_cronologia(cronologia: dict) -> bytes:
    """DOCX con il convertitore (come le relazioni): tabella degli eventi con le lacune al loro
    posto, poi conflitti e avvertenza."""
    from common.contratti import cronologia as cr
    from common.documenti import DocumentiError
    from common.relazioni import html_relazione

    from deps import risorse

    c = cronologia["contratto"]
    r = cronologia["riepilogo"]
    conflitti = [[e["descrizione"], " / ".join(f"{v['data_testo']}: " + "; ".join(e["fonti"][i]["etichetta"] for i in v["fonti"])
                                               for v in e["conflitto"])]
                 for e in cronologia["eventi"] if e["conflitto"]]  # fmt: skip
    sezioni = [
        {"titolo": "Riepilogo",
         "testo": f"Eventi: {r['eventi']} · conflitti: {r['conflitti']} · lacune oltre {cronologia['soglia_lacune']} "
                  f"giorni: {r['lacune']} · scadenze indicative: {r['scadenze']}\n{cronologia['avvertenza']}"},
        {"titolo": "Cronologia", "tabelle": [{"intestazioni": cr.INTESTAZIONI, "righe": cr.righe_esportazione(cronologia)}]},
    ]  # fmt: skip
    if conflitti:
        sezioni.append({"titolo": "Conflitti tra le fonti", "tabelle": [{"intestazioni": ["Evento", "Date e fonti"], "righe": conflitti}]})
    pagina = html_relazione(f"Cronologia del contratto {c['codice'] or c['id']}", c["titolo"] or "", sezioni)
    try:
        return await risorse().documenti.converti(pagina.encode(), "cronologia.html", "docx")
    except DocumentiError as e:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e


@bp.get("/contratti/<int:contratto_id>/cronologia/file")
@lettura
async def file_cronologia(contratto_id: int):
    """Un documento della cartella del contratto (fonte di un evento della cronologia):
    `percorso` relativo alla cartella; niente percorsi assoluti né «..»; il file deve stare
    dentro la cartella del contratto. I PDF si aprono nel browser. È uno scaricamento: «Usa»."""
    import asyncio
    import mimetypes
    import unicodedata

    from common import atti_aura

    await _usa_contratti()
    c = await _contratto(contratto_id)
    try:
        relativo = atti_aura.sottocartella_sicura(request.args.get("percorso"))
    except atti_aura.CartellaNonValida as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    cartella, _info = await _cartella_cronologia(c)
    if cartella is None or not relativo.parts:
        raise _non_trovato("Documento")
    pieno = cartella / relativo
    if not pieno.is_file() or pieno.is_symlink() or not atti_aura.dentro(pieno, [cartella]):
        raise _non_trovato("Documento")
    contenuto = await asyncio.to_thread(pieno.read_bytes)
    mime = mimetypes.guess_type(pieno.name)[0] or "application/octet-stream"
    nome = unicodedata.normalize("NFKD", pieno.name).encode("ascii", "ignore").decode().replace('"', "") or "documento"
    return allegato(contenuto, mime, nome, in_linea=mime == "application/pdf")
