"""Atti → Tabelle: le stesse domande a molti documenti (31/12/2026, progettazione/aura_tabelle_estrazione.md).

Ogni tabella è di chi la crea. Documenti: file caricati, o quelli dei contratti e degli atti già letti da AURA, con i permessi della ricerca
(common/ricerca_documenti.py) ricontrollati a ogni apertura. Le celle le riempie il worker, una alla volta (common/tabelle_estrazione/lavoro.py)."""

from __future__ import annotations

import asyncio
import re
from http import HTTPStatus
from typing import Any

from flask import Blueprint, request
from pa_common import ingresso
from pa_common.errori import FileNonValido
from pydantic import BaseModel, Field
from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.orm import undefer

from auth.gruppi import richiede_voce
from common import archivio, coda, letture
from common import atti_aura as aa
from common import gruppi as G
from common import ricerca_documenti as rd
from common import testi_documenti as td
from common.dati_ente.modelli import Contratto
from common.models import TestoDocumento
from common.patrimonio import fogli
from common.tabelle_estrazione import colonne as C
from common.tabelle_estrazione import foglio, lavoro
from common.tabelle_estrazione.modelli import (
    ANNULLATA, BOZZA, COMPLETATA, DA_CONTROLLARE, DA_FARE, DA_LEGGERE, ERRORE, FATTA, IN_CODA, IN_CORSO, NON_LETTO, Cella, ModelloColonne, Riga, Tabella,
)  # fmt: skip
from common.tabelle_estrazione.valori import interpreta
from deps import audit, db, db_dati_ente, ente_id, impostazioni, notifica, utente
from web import ErroreApi, allegato, allegato_foglio, corpo, formato_foglio, nessun_contenuto

bp = Blueprint("tabelle_estrazione", __name__, url_prefix="/api/v1/tabelle-estrazione")

VOCE = "atti.tabelle"
MAX_TABELLE = 50  # per utente


def _422(testo: str) -> ErroreApi:
    return ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, testo)


async def _tabella(tabella_id: str, *, ferma: bool = False) -> Tabella:
    t = await db().get(Tabella, tabella_id)
    if t is None or t.ente_id != ente_id() or t.utente_id != utente().id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Tabella non trovata")
    if ferma and t.stato == IN_CODA:
        raise ErroreApi(HTTPStatus.CONFLICT, "La tabella è in lavorazione: aspetta che finisca o annullala")
    return t


async def _permessi() -> rd.Permessi:
    return await rd.permessi(db(), db_dati_ente(), utente(), ente_id())


def _visibile(r: Riga, p: rd.Permessi) -> bool:
    """Un documento preso da un contratto si vede finché si vede il contratto (il RUP può cambiare)."""
    if r.origine == "file" or p.modalita == rd.TUTTI:
        return True
    if r.origine == td.ORIGINE_ATTO:
        return r.bozza_id in p.atti
    return p.contratto_visibile(r.contratto_id)


def _cella(x: Cella) -> dict[str, Any]:
    return {k: getattr(x, k) for k in ("id", "colonna_id", "stato", "esito", "valore", "frase", "pagina", "motivo", "corretta", "valore_corretto", "controllata")}


async def _righe(t: Tabella) -> list[dict[str, Any]]:
    p = await _permessi()
    righe = (await db().scalars(select(Riga).where(Riga.tabella_id == t.id).order_by(Riga.posizione, Riga.id))).all()
    celle: dict[str, dict[str, Any]] = {}
    for x in (await db().scalars(select(Cella).where(Cella.tabella_id == t.id))).all():
        celle.setdefault(x.riga_id, {})[x.colonna_id] = _cella(x)
    return [
        {"id": r.id, "nome": r.nome, "origine": r.origine, "contratto_id": r.contratto_id, "fase": r.fase, "stato": r.stato, "errore": r.errore,
         "celle": celle.get(r.id, {})}
        if _visibile(r, p) else
        {"id": r.id, "nome": "Documento non più visibile con i tuoi permessi", "origine": r.origine, "contratto_id": None, "fase": None,
         "stato": NON_LETTO, "errore": None, "celle": {}}
        for r in righe
    ]  # fmt: skip


def _conteggi(righe: list[dict[str, Any]]) -> dict[str, int]:
    celle = [x for r in righe for x in r["celle"].values()]
    return {
        "totale": len(celle), "fatte": sum(x["stato"] == FATTA for x in celle), "in_lavorazione": sum(x["stato"] in (IN_CODA, IN_CORSO) for x in celle),
        "errori": sum(x["stato"] == ERRORE for x in celle), "da_fare": sum(x["stato"] in (DA_FARE, ANNULLATA) for x in celle),
        "da_controllare": sum(x["stato"] == FATTA and foglio.da_controllare(x) for x in celle),
    }  # fmt: skip


async def _vista(t: Tabella) -> dict[str, Any]:
    righe = await _righe(t)
    return {"id": t.id, "titolo": t.titolo, "stato": t.stato, "colonne": t.colonne, "righe": righe, "conteggi": _conteggi(righe),
            "registri": [{"codice": r, "titolo": C.REGISTRI[r][0]} for r in C.registro_di(t.colonne)],
            "limiti": {"documenti": C.MAX_DOCUMENTI, "colonne": C.MAX_COLONNE}}  # fmt: skip


async def _allinea_celle(t: Tabella) -> None:
    """Una cella per ogni documento e colonna; quelle delle colonne tolte spariscono."""
    ids = [c["id"] for c in t.colonne]
    await db().execute(delete(Cella).where(Cella.tabella_id == t.id, Cella.colonna_id.not_in(ids)))
    ci_sono = {(r, c) for r, c in (await db().execute(select(Cella.riga_id, Cella.colonna_id).where(Cella.tabella_id == t.id))).all()}
    righe = (await db().scalars(select(Riga.id).where(Riga.tabella_id == t.id))).all()
    db().add_all([Cella(tabella_id=t.id, riga_id=r, colonna_id=c) for r in righe for c in ids if (r, c) not in ci_sono])


async def _posto(t: Tabella, nuovi: int) -> int:
    """La prima posizione libera; errore oltre il limite di documenti."""
    n, ultima = (await db().execute(select(func.count(Riga.id), func.max(Riga.posizione)).where(Riga.tabella_id == t.id))).one()
    if n + nuovi > C.MAX_DOCUMENTI:
        raise _422(f"Al massimo {C.MAX_DOCUMENTI} documenti per tabella: ce ne sono già {n}")
    return (ultima or 0) + 1


# --- modelli di colonne ---------------------------------------------------------------------------------


class ModelloIn(BaseModel):
    titolo: str = Field(min_length=2, max_length=200)
    colonne: list[dict[str, Any]]
    condiviso: bool = False


@bp.get("/modelli")
@richiede_voce(VOCE, G.MOSTRA)
async def modelli():
    """I modelli di colonne pronti, i propri e quelli condivisi."""
    propri = (await db().scalars(select(ModelloColonne).where(
        ModelloColonne.ente_id == ente_id(), or_(ModelloColonne.utente_id == utente().id, ModelloColonne.condiviso.is_(True)))
        .order_by(ModelloColonne.titolo))).all()  # fmt: skip
    return {
        "modelli": [{"codice": k, "titolo": t, "colonne": c, "pronto": True, "proprio": False} for k, (t, c) in C.PRONTI.items()]
        + [{"codice": m.id, "titolo": m.titolo, "colonne": m.colonne, "pronto": False, "proprio": m.utente_id == utente().id} for m in propri],
        "tipi": C.TIPI,
    }


@bp.post("/modelli")
@richiede_voce(VOCE)
async def salva_modello():
    dati = corpo(ModelloIn)
    m = ModelloColonne(ente_id=ente_id(), utente_id=utente().id, titolo=dati.titolo.strip(), colonne=_colonne(dati.colonne), condiviso=dati.condiviso)
    db().add(m)
    await db().commit()
    return {"codice": m.id, "titolo": m.titolo}, HTTPStatus.CREATED


@bp.delete("/modelli/<modello_id>")
@richiede_voce(VOCE)
async def elimina_modello(modello_id: str):
    m = await db().get(ModelloColonne, modello_id)
    if m is None or m.ente_id != ente_id() or m.utente_id != utente().id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Modello non trovato")
    await db().delete(m)
    await db().commit()
    return nessun_contenuto()


def _colonne(dati: list[dict[str, Any]]) -> list[dict[str, Any]]:
    try:
        return C.controlla(dati)
    except C.ColonneNonValide as e:
        raise _422(str(e)) from e


# --- tabelle -----------------------------------------------------------------------------------------------


class TabellaIn(BaseModel):
    titolo: str = Field(min_length=2, max_length=200)
    modello: str | None = None  # modello pronto o salvato, se non ci sono colonne
    colonne: list[dict[str, Any]] | None = None


class TabellaModifica(BaseModel):
    titolo: str | None = Field(default=None, min_length=2, max_length=200)
    colonne: list[dict[str, Any]] | None = None


@bp.get("")
@richiede_voce(VOCE, G.MOSTRA)
async def elenco():
    """Le proprie tabelle, dalla più recente."""
    tabelle = (await db().scalars(select(Tabella).where(Tabella.ente_id == ente_id(), Tabella.utente_id == utente().id)
                                  .order_by(Tabella.aggiornata_il.desc(), Tabella.id))).all()  # fmt: skip
    ids = [t.id for t in tabelle]
    documenti = dict((await db().execute(select(Riga.tabella_id, func.count(Riga.id)).where(Riga.tabella_id.in_(ids)).group_by(Riga.tabella_id))).all())
    aperte = case((Cella.stato != FATTA, 0), (Cella.esito != DA_CONTROLLARE, 0), (Cella.corretta.is_(True), 0), (Cella.controllata.is_(True), 0), else_=1)
    celle = {t: (n, int(f or 0), int(d or 0)) for t, n, f, d in (await db().execute(
        select(Cella.tabella_id, func.count(Cella.id), func.sum(case((Cella.stato == FATTA, 1), else_=0)), func.sum(aperte))
        .where(Cella.tabella_id.in_(ids)).group_by(Cella.tabella_id))).all()}  # fmt: skip
    return {"tabelle": [
        {"id": t.id, "titolo": t.titolo, "stato": t.stato, "documenti": documenti.get(t.id, 0), "colonne": len(t.colonne),
         "celle": celle.get(t.id, (0, 0, 0))[0], "fatte": celle.get(t.id, (0, 0, 0))[1], "da_controllare": celle.get(t.id, (0, 0, 0))[2],
         "creata_il": t.creata_il} for t in tabelle]}  # fmt: skip


@bp.post("")
@richiede_voce(VOCE)
async def crea():
    dati = corpo(TabellaIn)
    n = await db().scalar(select(func.count(Tabella.id)).where(Tabella.ente_id == ente_id(), Tabella.utente_id == utente().id))
    if n >= MAX_TABELLE:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Hai già {MAX_TABELLE} tabelle: eliminane una")
    colonne = dati.colonne
    if not colonne and dati.modello in C.PRONTI:
        colonne = C.PRONTI[dati.modello][1]
    elif not colonne and dati.modello:
        m = await db().get(ModelloColonne, dati.modello)
        if m is None or m.ente_id != ente_id() or not (m.condiviso or m.utente_id == utente().id):
            raise _422("Modello di colonne inesistente")
        colonne = m.colonne
    t = Tabella(ente_id=ente_id(), utente_id=utente().id, titolo=dati.titolo.strip(), colonne=_colonne(colonne or []), stato=BOZZA)
    db().add(t)
    await db().commit()
    return await _vista(t), HTTPStatus.CREATED


@bp.get("/<tabella_id>")
@richiede_voce(VOCE, G.MOSTRA)
async def dettaglio(tabella_id: str):
    return await _vista(await _tabella(tabella_id))


@bp.put("/<tabella_id>")
@richiede_voce(VOCE)
async def modifica(tabella_id: str):
    """Titolo e colonne. Una colonna con la domanda o il tipo cambiati si rifà; quelle uguali restano."""
    dati = corpo(TabellaModifica)
    t = await _tabella(tabella_id, ferma=True)
    if dati.titolo:
        t.titolo = dati.titolo.strip()
    if dati.colonne is not None:
        prima = {c["id"]: c for c in t.colonne}
        t.colonne = _colonne(dati.colonne)
        cambiate = [c["id"] for c in t.colonne if c["id"] in prima and any(c[k] != prima[c["id"]][k] for k in ("domanda", "tipo", "opzioni"))]
        if cambiate:
            await db().execute(delete(Cella).where(Cella.tabella_id == t.id, Cella.colonna_id.in_(cambiate)))
        await _allinea_celle(t)
        if t.stato == COMPLETATA:
            t.stato = BOZZA
    await db().commit()
    return await _vista(t)


@bp.delete("/<tabella_id>")
@richiede_voce(VOCE)
async def elimina(tabella_id: str):
    """Elimina la tabella con le risposte e i file caricati (i documenti dei contratti non si toccano)."""
    t = await _tabella(tabella_id)
    file = (await db().scalars(select(Riga.file_percorso).where(Riga.tabella_id == t.id, Riga.file_percorso.is_not(None)))).all()
    for modello in (Cella, Riga):
        await db().execute(delete(modello).where(modello.tabella_id == t.id))
    await db().delete(t)
    audit(db(), utente(), "tabella_estrazione", tabella_id, "ELIMINATA")
    await db().commit()
    for f in file:
        await asyncio.to_thread(archivio.elimina, impostazioni().archivio_dir, f)
    return nessun_contenuto()


# --- documenti ------------------------------------------------------------------------------------------------


class DocumentiIn(BaseModel):
    documenti: list[str] = Field(min_length=1, max_length=C.MAX_DOCUMENTI)


@bp.get("/documenti")
@richiede_voce(VOCE, G.MOSTRA)
async def documenti_disponibili():
    """I documenti di un contratto (con `applicativi=1` anche quelli dei suoi contratti applicativi) già registrati da AURA, visibili all'utente."""
    contratto = (request.args.get("contratto_id") or "").strip()
    if not contratto.isdigit():
        raise _422("Indica il contratto")
    ids = [contratto]
    if request.args.get("applicativi") == "1" and (dbd := db_dati_ente()) is not None:
        ids += [str(i) for i in (await dbd.scalars(select(Contratto.id).where(Contratto.padre_id == int(contratto)))).all()]
    T = TestoDocumento
    righe = (await db().execute(
        select(T.id, T.nome, T.fase, T.contratto_id, T.formato, T.stato, T.errore, T.caratteri)
        .where(rd.condizione(await _permessi()), T.contratto_id.in_(ids)).order_by(T.contratto_id, T.fase, T.nome).limit(1000))).all()  # fmt: skip
    return {"documenti": [{"id": r.id, "nome": r.nome, "fase": r.fase, "contratto_id": r.contratto_id, "formato": r.formato,
                           "leggibile": r.stato == td.INDICIZZATO, "motivo": r.errore} for r in righe]}  # fmt: skip


@bp.post("/<tabella_id>/documenti")
@richiede_voce(VOCE)
async def aggiungi_documenti(tabella_id: str):
    """Aggiunge documenti dei contratti e degli atti; quelli già nella tabella si saltano."""
    dati = corpo(DocumentiIn)
    t = await _tabella(tabella_id, ferma=True)
    T = TestoDocumento
    trovati = {d.id: d for d in (await db().scalars(select(T).where(rd.condizione(await _permessi()), T.id.in_(set(dati.documenti))))).all()}
    if len(trovati) != len(set(dati.documenti)):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Uno dei documenti non esiste o non è visibile con i tuoi permessi")
    gia = set((await db().scalars(select(Riga.documento_id).where(Riga.tabella_id == t.id, Riga.documento_id.is_not(None)))).all())
    nuovi = [trovati[i] for i in dict.fromkeys(dati.documenti) if i not in gia]
    posto = await _posto(t, len(nuovi))
    for n, d in enumerate(nuovi):
        db().add(Riga(tabella_id=t.id, posizione=posto + n, nome=d.nome, origine=d.origine, documento_id=d.id, contratto_id=d.contratto_id,
                      bozza_id=d.bozza_id, fase=d.fase))  # fmt: skip
    await _chiudi_aggiunta(t, len(nuovi))
    return await _vista(t)


@bp.post("/<tabella_id>/file")
@richiede_voce(VOCE)
async def carica_file(tabella_id: str):
    """Carica uno o più file nel campo `file` (PDF, Word, OpenDocument, fogli, immagini, anche firmati)."""
    t = await _tabella(tabella_id, ferma=True)
    file = request.files.getlist("file")
    if not file:
        raise _422("Nessun file")
    posto = await _posto(t, len(file))
    limite = impostazioni().upload_max_mb * 1024 * 1024
    letti = []
    for f in file:  # prima si controllano tutti: o entrano tutti o nessuno
        contenuto = f.read(limite + 1)
        if len(contenuto) > limite:
            raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"{f.filename}: file troppo grande")
        try:
            letti.append(await asyncio.to_thread(ingresso.verifica, contenuto, f.filename or "documento", letture.FORMATI))
        except FileNonValido as e:
            raise _422(str(e)) from e
    for n, f in enumerate(letti):
        archiviato = await asyncio.to_thread(archivio.salva, impostazioni().archivio_dir, f.contenuto, f.nome)
        db().add(Riga(tabella_id=t.id, posizione=posto + n, nome=f.nome[:255], origine="file", file_percorso=archiviato.percorso))
    await _chiudi_aggiunta(t, len(letti))
    return await _vista(t)


async def _chiudi_aggiunta(t: Tabella, n: int) -> None:
    await db().flush()
    await _allinea_celle(t)
    if n and t.stato == COMPLETATA:
        t.stato = BOZZA
    audit(db(), utente(), "tabella_estrazione", t.id, "DOCUMENTI", {"aggiunti": n})
    await db().commit()


@bp.delete("/<tabella_id>/righe/<riga_id>")
@richiede_voce(VOCE)
async def togli_documento(tabella_id: str, riga_id: str):
    """Toglie un documento dalla tabella, con le sue risposte."""
    t = await _tabella(tabella_id, ferma=True)
    r = await db().get(Riga, riga_id)
    if r is None or r.tabella_id != t.id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Documento non trovato")
    file = r.file_percorso
    await db().execute(delete(Cella).where(Cella.riga_id == r.id))
    await db().delete(r)
    await db().commit()
    if file:
        await asyncio.to_thread(archivio.elimina, impostazioni().archivio_dir, file)
    return nessun_contenuto()


# --- lavoro ------------------------------------------------------------------------------------------------------


class RifaiIn(BaseModel):
    cella_id: str | None = None
    colonna_id: str | None = None


@bp.post("/<tabella_id>/avvia")
@richiede_voce(VOCE)
async def avvia(tabella_id: str):
    """Mette in coda le celle non fatte, annullate o non riuscite."""
    t = await _tabella(tabella_id, ferma=True)
    await db().execute(update(Riga).where(Riga.tabella_id == t.id, Riga.stato == NON_LETTO).values(stato=DA_LEGGERE, errore=None, tentativi=0))
    r = await db().execute(update(Cella).where(Cella.tabella_id == t.id, Cella.stato.in_([DA_FARE, ANNULLATA, ERRORE]))
                           .values(stato=IN_CODA, tentativi=0, motivo=None))  # fmt: skip
    if not r.rowcount:
        raise ErroreApi(HTTPStatus.CONFLICT, "Non ci sono celle da riempire: aggiungi un documento o rifai una colonna")
    return await _accoda(t)


@bp.post("/<tabella_id>/rifai")
@richiede_voce(VOCE)
async def rifai(tabella_id: str):
    """Rifà una cella o una colonna. Le correzioni a mano restano."""
    dati = corpo(RifaiIn)
    t = await _tabella(tabella_id, ferma=True)
    if bool(dati.cella_id) == bool(dati.colonna_id):
        raise _422("Indica la cella o la colonna")
    dove = Cella.id == dati.cella_id if dati.cella_id else Cella.colonna_id == dati.colonna_id
    r = await db().execute(update(Cella).where(Cella.tabella_id == t.id, dove).values(
        stato=IN_CODA, tentativi=0, esito=None, valore=None, frase=None, pagina=None, inizio=None, fine=None, motivo=None, controllata=False))  # fmt: skip
    if not r.rowcount:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Cella o colonna non trovata")
    return await _accoda(t)


async def _accoda(t: Tabella):
    t.stato, t.toccata_il = IN_CODA, letture.ora()
    await db().commit()
    await notifica(coda.ASSISTENTE, {"documentale": "tabelle", "id": t.id})
    return await _vista(t), HTTPStatus.ACCEPTED


@bp.post("/<tabella_id>/annulla")
@richiede_voce(VOCE)
async def annulla(tabella_id: str):
    """Ferma il lavoro: le celle già fatte restano, le altre si riprendono con «Avvia»."""
    t = await _tabella(tabella_id)
    if t.stato == IN_CODA:
        await lavoro.annulla(db(), t)
        await db().commit()
    return await _vista(t)


# --- celle ----------------------------------------------------------------------------------------------------------


class CellaIn(BaseModel):
    """`valore` (anche vuoto) scrive la correzione; `ripristina` torna alla proposta; `controllata` conferma la proposta."""

    valore: str | None = Field(default=None, max_length=4000)
    ripristina: bool = False
    controllata: bool | None = None


async def _cella_di(t: Tabella, cella_id: str) -> tuple[Cella, Riga]:
    x = await db().get(Cella, cella_id)
    r = await db().scalar(select(Riga).where(Riga.id == x.riga_id).options(undefer(Riga.testo))) if x and x.tabella_id == t.id else None
    if r is None or not _visibile(r, await _permessi()):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Cella non trovata")
    return x, r


@bp.get("/<tabella_id>/celle/<cella_id>")
@richiede_voce(VOCE, G.MOSTRA)
async def apri_cella(tabella_id: str, cella_id: str):
    """La cella con il punto del documento da cui viene."""
    t = await _tabella(tabella_id)
    x, r = await _cella_di(t, cella_id)
    colonna = next((c for c in t.colonne if c["id"] == x.colonna_id), None)
    return {**_cella(x), "documento": r.nome, "colonna": colonna, "estratto": letture.estratto(r.testo or "", x.inizio, x.fine),
            "avviso": r.errore}  # fmt: skip


@bp.put("/<tabella_id>/celle/<cella_id>")
@richiede_voce(VOCE)
async def correggi_cella(tabella_id: str, cella_id: str):
    dati = corpo(CellaIn)
    t = await _tabella(tabella_id)
    x, _ = await _cella_di(t, cella_id)
    colonna = next((c for c in t.colonne if c["id"] == x.colonna_id), None) or {"tipo": "testo", "opzioni": []}
    if dati.ripristina:
        x.corretta, x.valore_corretto = False, None
    elif "valore" in dati.model_fields_set:
        try:
            x.valore_corretto = interpreta(colonna["tipo"], dati.valore, colonna["opzioni"])
        except ValueError as e:
            raise _422(str(e)) from e
        x.corretta = True
    if dati.controllata is not None:
        if x.stato != FATTA:
            raise ErroreApi(HTTPStatus.CONFLICT, "La cella non è ancora stata riempita")
        x.controllata = dati.controllata
    x.controllata_da, x.controllata_il = utente().id, letture.ora()
    await db().commit()
    return _cella(x)


# --- scarico ----------------------------------------------------------------------------------------------------------


@bp.get("/<tabella_id>/esporta")
@richiede_voce(VOCE)
async def esporta(tabella_id: str):
    """La tabella in Excel (con il foglio delle fonti), LibreOffice o CSV."""
    t = await _tabella(tabella_id)
    formato = formato_foglio("xlsx")
    righe = await _righe(t)
    nome = re.sub(r"[^A-Za-z0-9]+", "_", t.titolo).strip("_")[:60] or "tabella"
    audit(db(), utente(), "tabella_estrazione", t.id, "ESPORTATA", {"formato": formato})
    await db().commit()
    if formato != "xlsx":
        return allegato_foglio(*foglio.valori(t.colonne, righe), nome, formato, t.titolo)
    return allegato(await asyncio.to_thread(foglio.xlsx, t.titolo, t.colonne, righe), fogli.FORMATI["xlsx"], f"{nome}.xlsx")


@bp.get("/<tabella_id>/registro/<registro>")
@richiede_voce(VOCE)
async def manda_al_registro(tabella_id: str, registro: str):
    """Il foglio da importare in Contratti → Garanzie o Subappalti. Le celle ancora da controllare restano vuote."""
    t = await _tabella(tabella_id)
    if registro not in C.registro_di(t.colonne):
        raise _422("La tabella non ha le colonne di questo registro")
    codici = {}
    if (dbd := db_dati_ente()) is not None:
        for c in await aa.contratti(db(), ente_id(), dbn=dbd) or []:
            codici[c["id"]] = c["codice"]
    contenuto, _ = await asyncio.to_thread(foglio.per_registro, registro, t.colonne, await _righe(t), codici)
    audit(db(), utente(), "tabella_estrazione", t.id, "REGISTRO", {"registro": registro})
    await db().commit()
    return allegato(contenuto, fogli.FORMATI["xlsx"], f"{registro}_da_importare.xlsx")
