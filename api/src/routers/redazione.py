"""Relazioni guidate (progettazione/aura_redazione.md). Il lavoro è in common/redazione/motore.py; qui permessi, documento e archivio.

    GET  /tipi                                tipi di documento che l'utente può avviare
    GET  /relazioni, POST /relazioni          elenco; nuova con {tipo, contratto_id|sede_id}: restituisce le prime domande
    GET, PUT, DELETE /relazioni/<id>          la relazione; titolo; eliminazione
    POST /relazioni/<id>/risposte             risposte alle domande; possono nascerne altre
    POST /relazioni/<id>/avanti               un passo: raccolta dei dati o testo di una sezione. Si ripete finché `da_fare` è 0
    POST /relazioni/<id>/aggiorna             rilegge i dati di AURA: le sezioni con gli stessi dati tengono il testo
    PUT  /relazioni/<id>/sezioni/<sezione>    testo corretto, avvisi controllati; POST .../riscrivi: lo riscrive il modello
    GET  /relazioni/<id>/versioni[/<n>], POST /relazioni/<id>/versioni/<n>/ripristina
    GET  /relazioni/<id>/documento?formato=   DOCX o ODT sulla carta intestata; GET .../foglio: il foglio di calcolo, se il tipo lo ha
    POST /relazioni/<id>/archivia             salva nella fase del contratto; POST /relazioni/<id>/atto: crea l'atto da un modello

Una bozza la vede chi l'ha scritta, Admin e, se non è riservata, chi vede quel contratto o quella sede: sempre che abbia tutte le schede da cui
vengono i dati (`voci`).
"""

from __future__ import annotations

import asyncio
import unicodedata
from datetime import date
from functools import wraps
from hashlib import sha256
from http import HTTPStatus
from types import SimpleNamespace
from typing import Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import select

from auth.gruppi import permesso, richiede_voce, verifica_voce
from common import atti_aura as aa
from common import gruppi as G
from common import ricerca_documenti as rd
from common.contratti.unita import valori_carta
from common.dati_ente.modelli import Contratto, Sede
from common.documenti import DocumentiError
from common.models import Fase, ModelloAtto, Ruolo
from common.patrimonio import fogli
from common.redazione import documento as DOC
from common.redazione import modelli as M
from common.redazione import motore as RM
from common.redazione.base import Contesto
from composizione import carta_intestata, modello_compilato, struttura_atto
from deps import audit, db, db_dati_ente, ente_id, impostazioni, risorse, utente
from web import ErroreApi, allegato, corpo, nessun_contenuto

bp = Blueprint("redazione", __name__, url_prefix="/api/v1/redazione")

VOCE = "atti.relazioni"
MIME = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "odt": "application/vnd.oasis.opendocument.text"}
NOTA = "Bozza preparata con AURA dai dati registrati e, dove indicato, con il modello linguistico. Va riletta e firmata da chi ne risponde."


def rotta(livello: str):
    """Permesso sulla scheda; gli errori del motore diventano risposte."""

    def decoratore(vista):
        @wraps(vista)
        async def protetta(*a, **k):
            try:
                return await vista(*a, **k)
            except RM.ErroreRelazione as e:
                raise ErroreApi(e.stato, str(e)) from e

        return richiede_voce(VOCE, livello)(protetta)

    return decoratore


def contesto() -> Contesto:
    lette: set[str] = set()

    async def puo(voce: str) -> bool:
        if voce in G.VOCI and G.basta(await permesso(voce), G.MOSTRA):
            lette.add(voce)
            return True
        return False

    r = risorse()
    c = Contesto(db(), db_dati_ente(), ente_id(), utente(), puo, impostazioni(), r.llm, r.normattiva, r.embedding)
    c.voci_lette = lette
    return c


# --------------------------------------------------------------------------- chi vede

async def _visibile(r: M.RelazioneGuidata, p: rd.Permessi, voci: dict[str, str] | None) -> bool:
    u = utente()
    if Ruolo.ADMIN in (u.ruoli or []) or voci is None:
        return True
    if not all(G.basta(voci.get(v), G.MOSTRA) for v in r.voci or []):
        return False
    if r.creato_da == u.id:
        return True
    if r.riservata:
        return False
    return p.contratto_visibile(str(r.contratto_id)) if r.contratto_id else bool(r.sede_id)


async def _chi() -> tuple[rd.Permessi, dict[str, str] | None]:
    p = await rd.permessi(db(), db_dati_ente(), utente(), ente_id())
    return p, None if Ruolo.ADMIN in (utente().ruoli or []) else (await G.voci_utente(db(), utente()))[1]


async def _relazione(id_: str) -> M.RelazioneGuidata:
    r = await db().get(M.RelazioneGuidata, id_)
    if r is None or r.ente_id != ente_id() or r.eliminato_il is not None or not await _visibile(r, *await _chi()):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Relazione non trovata")
    return r


async def _nomi(righe: list[M.RelazioneGuidata]) -> dict[str, str]:
    """«c12» → codice del contratto, «s3» → nome della sede."""
    dbd, out = db_dati_ente(), {}
    if dbd is None:
        return out
    if ids := {r.contratto_id for r in righe if r.contratto_id}:
        out |= {f"c{i}": n or str(i) for i, n in (await dbd.execute(select(Contratto.id, Contratto.codice).where(Contratto.id.in_(ids)))).all()}
    if ids := {r.sede_id for r in righe if r.sede_id}:
        out |= {f"s{i}": n for i, n in (await dbd.execute(select(Sede.id, Sede.denominazione).where(Sede.id.in_(ids)))).all()}
    return out


def _riga(r: M.RelazioneGuidata, nomi: dict[str, str]) -> dict[str, Any]:
    t = RM.tipi().get(r.tipo)
    return {"id": r.id, "tipo": r.tipo, "tipo_nome": t.titolo if t else r.tipo, "titolo": r.titolo, "sottotitolo": r.sottotitolo, "stato": r.stato, "stato_nome": M.STATI[r.stato],
            "contratto_id": r.contratto_id, "sede_id": r.sede_id, "oggetto": nomi.get(f"c{r.contratto_id}") or nomi.get(f"s{r.sede_id}") or "", "fase": r.fase, "riservata": r.riservata,
            "autore": r.autore, "versione": r.versione, "file": r.file, "atto_id": r.atto_id, "da_rivedere": RM.da_rivedere(r), "created_at": r.created_at.isoformat(),
            "updated_at": r.updated_at.isoformat()}  # fmt: skip


def _pubblica(s: dict[str, Any]) -> dict[str, Any]:
    return {k: s[k] for k in ("id", "titolo", "testo", "tabelle", "fonti", "da_verificare", "avvisi", "tolte", "confermati", "origine", "stato")} | {"riscrivibile": bool(s["istruzioni"])}


async def _vista(r: M.RelazioneGuidata) -> dict[str, Any]:
    sezioni = r.sezioni or []
    fatte = sum(s["stato"] == RM.SCRITTA for s in sezioni)
    return _riga(r, await _nomi([r])) | {
        "domande": r.domande, "risposte": r.risposte, "domande_nuove": RM.senza_risposta(r), "sezioni": [_pubblica(s) for s in sezioni], "mancanti": r.mancanti, "ipotesi": r.ipotesi or [],
        "rilievi": RM.rilievi(r), "foglio": RM.ha_foglio(r.tipo),
        "da_fare": len(sezioni) - fatte + (r.stato == M.RACCOLTA), "fatte": fatte, "prossima": next((s["titolo"] for s in sezioni if s["id"] == RM.prossima(r)), None),
        "modello": risorse().llm is not None}  # fmt: skip


# --------------------------------------------------------------------------- rotte

@bp.get("/tipi")
@rotta(G.MOSTRA)
async def tipi():
    """I tipi di documento con quello che serve per avviarli."""
    out = []
    for t in RM.tipi().values():
        mancano = [v for v in t.voci if not G.basta(await permesso(v), G.MOSTRA)]
        out.append({"codice": t.codice, "titolo": t.titolo, "descrizione": t.descrizione, "soggetto": t.soggetto, "riservata": t.riservata, "disponibile": not mancano})
    return {"tipi": out, "modello": risorse().llm is not None}


@bp.get("/relazioni")
@rotta(G.MOSTRA)
async def elenco():
    """Le relazioni che l'utente vede, dalla più recente. Filtri: contratto_id, sede_id, tipo."""
    T = M.RelazioneGuidata
    q = select(T).where(T.ente_id == ente_id(), T.eliminato_il.is_(None))
    for campo in ("contratto_id", "sede_id"):
        if (v := request.args.get(campo)) and v.isdigit():
            q = q.where(getattr(T, campo) == int(v))
    if v := request.args.get("tipo"):
        q = q.where(T.tipo == v)
    chi = await _chi()
    righe = [r for r in await db().scalars(q.order_by(T.updated_at.desc()).limit(1000)) if await _visibile(r, *chi)]
    nomi = await _nomi(righe)
    return [_riga(r, nomi) for r in righe]


class NuovaIn(BaseModel):
    tipo: str = Field(min_length=2, max_length=30)
    contratto_id: int | None = None
    sede_id: int | None = None


@bp.post("/relazioni")
@rotta(G.USA)
async def nuova():
    """Comincia una relazione: restituisce le prime domande."""
    d = corpo(NuovaIn)
    if d.sede_id and (db_dati_ente() is None or await db_dati_ente().scalar(select(Sede.id).where(Sede.id == d.sede_id)) is None):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Sede non trovata")
    r = await RM.nuova(contesto(), d.tipo, contratto_id=d.contratto_id, sede_id=d.sede_id)
    audit(db(), utente(), "relazione", r.id, "CREATA", {"tipo": r.tipo, "contratto": r.contratto_id, "sede": r.sede_id})
    await db().commit()
    return await _vista(r), HTTPStatus.CREATED


@bp.get("/relazioni/<id_>")
@rotta(G.MOSTRA)
async def leggi(id_: str):
    """Una relazione con le domande, le sezioni, le fonti e i punti da verificare."""
    return await _vista(await _relazione(id_))


class ModificaIn(BaseModel):
    titolo: str = Field(min_length=3, max_length=300)
    sottotitolo: str | None = Field(None, max_length=500)


@bp.put("/relazioni/<id_>")
@rotta(G.USA)
async def modifica(id_: str):
    """Cambia titolo e sottotitolo."""
    r, d = await _relazione(id_), corpo(ModificaIn)
    r.titolo, r.sottotitolo = d.titolo.strip(), (d.sottotitolo or "").strip() or None
    await db().commit()
    return await _vista(r)


@bp.delete("/relazioni/<id_>")
@rotta(G.USA)
async def elimina(id_: str):
    """Toglie la relazione dall'elenco. I file già archiviati restano."""
    r = await _relazione(id_)
    if r.creato_da != utente().id and Ruolo.ADMIN not in (utente().ruoli or []):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "La elimina chi l'ha scritta o un amministratore")
    r.eliminato_il = M.adesso()
    audit(db(), utente(), "relazione", r.id, "ELIMINATA", {"titolo": r.titolo})
    await db().commit()
    return nessun_contenuto()


class RispostaIn(BaseModel):
    codice: str = Field(max_length=60)
    valore: Any = None


class RisposteIn(BaseModel):
    risposte: dict[str, Any] | list[RispostaIn]
    numeri_confermati: bool = False  # chi scrive ha visto come AURA ha letto i numeri ambigui


@bp.post("/relazioni/<id_>/risposte")
@rotta(G.USA)
async def rispondi(id_: str):
    """Salva le risposte ({codice: valore} o [{codice, valore}]). Se `domande_nuove` non è vuoto, ci sono altre domande."""
    r, x = await _relazione(id_), corpo(RisposteIn)
    d = x.risposte if isinstance(x.risposte, dict) else {y.codice: y.valore for y in x.risposte}
    await RM.rispondi(contesto(), r, d, numeri_confermati=x.numeri_confermati)
    return await _vista(r)


class AvantiIn(BaseModel):
    senza_modello: bool = False  # il modello non risponde: si usano i dati e i testi pronti, la sezione si potrà riscrivere


@bp.post("/relazioni/<id_>/avanti")
@rotta(G.USA)
async def avanti(id_: str):
    """Un passo: raccoglie i dati o scrive una sezione. Si ripete finché `da_fare` è 0."""
    r, d = await _relazione(id_), corpo(AvantiIn) if request.data else AvantiIn()
    c = contesto()
    if d.senza_modello:
        c.llm = None
    await RM.avanza(c, r)
    return await _vista(r)


@bp.post("/relazioni/<id_>/aggiorna")
@rotta(G.USA)
async def aggiorna(id_: str):
    """Rilegge i dati di AURA. Le sezioni con gli stessi dati tengono il testo; la versione di prima resta."""
    r, c = await _relazione(id_), contesto()
    if r.stato == M.DOMANDE:
        raise RM.ErroreRelazione("Prima completa le domande", 409)
    if r.sezioni:
        await RM.conserva(c, r, "Dati aggiornati")
    await RM.raccogli(c, r)
    return await _vista(r)


class SezioneIn(BaseModel):
    testo: str | None = Field(None, max_length=60_000)
    prima: str | None = None  # il testo che si aveva davanti: se è cambiato, 409
    confermati: list[str] | None = Field(None, max_length=200)  # avvisi controllati
    da_verificare: list[str] | None = Field(None, max_length=200)  # quelli che restano


@bp.put("/relazioni/<id_>/sezioni/<sezione>")
@rotta(G.USA)
async def salva_sezione(id_: str, sezione: str):
    """Salva il testo corretto di una sezione e gli avvisi già controllati."""
    r, d = await _relazione(id_), corpo(SezioneIn)
    await RM.modifica(contesto(), r, sezione, testo=d.testo, confermati=d.confermati, da_verificare=d.da_verificare, prima=d.prima)
    return await _vista(r)


class RiscriviIn(BaseModel):
    indicazioni: str = Field("", max_length=2_000)


@bp.post("/relazioni/<id_>/sezioni/<sezione>/riscrivi")
@rotta(G.USA)
async def riscrivi_sezione(id_: str, sezione: str):
    """Fa riscrivere al modello una sola sezione, con eventuali indicazioni."""
    r, d = await _relazione(id_), corpo(RiscriviIn)
    await RM.scrivi(contesto(), r, sezione, d.indicazioni)
    return await _vista(r)


# --------------------------------------------------------------------------- versioni

@bp.get("/relazioni/<id_>/versioni")
@rotta(G.MOSTRA)
async def versioni(id_: str):
    """Le versioni conservate, dalla più recente."""
    r = await _relazione(id_)
    return [{"versione": v.versione, "motivo": v.motivo, "utente": v.utente, "created_at": v.created_at.isoformat()} for v in await RM.versioni(contesto(), r)]


@bp.get("/relazioni/<id_>/versioni/<int:numero>")
@rotta(G.MOSTRA)
async def versione(id_: str, numero: int):
    """Una versione conservata."""
    r = await _relazione(id_)
    v = next((x for x in await RM.versioni(contesto(), r) if x.versione == numero), None)
    if v is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Versione non trovata")
    return {"versione": v.versione, "motivo": v.motivo, "titolo": v.dati["titolo"], "sezioni": [_pubblica(s) for s in v.dati["sezioni"]]}


@bp.post("/relazioni/<id_>/versioni/<int:numero>/ripristina")
@rotta(G.USA)
async def ripristina(id_: str, numero: int):
    """Torna a una versione conservata; quella attuale si conserva."""
    r = await _relazione(id_)
    await RM.ripristina(contesto(), r, numero)
    return await _vista(r)


# --------------------------------------------------------------------------- documento e archivio

async def _documento(r: M.RelazioneGuidata, formato: str) -> bytes:
    if not r.sezioni:
        raise ErroreApi(HTTPStatus.CONFLICT, "La relazione non ha ancora un testo")
    carta = await carta_intestata(db(), ente_id())
    struttura = await struttura_atto(db(), SimpleNamespace(modello_id=None, contratto_id=str(r.contratto_id or ""), ente_id=r.ente_id, owner_id=r.creato_da))
    fissi = valori_carta(struttura)
    contenuto = await asyncio.to_thread(DOC.componi, carta, DOC.blocchi(r.titolo, r.sottotitolo, r.sezioni, r.mancanti or [], NOTA, r.ipotesi or []), fissi)
    if formato == "odt":
        return contenuto
    await db().commit()
    try:
        return await risorse().documenti.converti(contenuto, "relazione.odt", formato)
    except DocumentiError as e:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, f"Conversione in {formato.upper()} non riuscita: {e}. Prova con ODT") from e


def _formato(formato: str | None) -> str:
    if (formato or "docx") not in MIME:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Formato: docx o odt")
    return formato or "docx"


@bp.get("/relazioni/<id_>/documento")
@rotta(G.USA)
async def documento(id_: str):
    """Il documento sulla carta intestata, in DOCX o ODT."""
    r, formato = await _relazione(id_), _formato(request.args.get("formato"))
    contenuto = await _documento(r, formato)
    audit(db(), utente(), "relazione", r.id, "DOCUMENTO", {"formato": formato, "sha256": sha256(contenuto).hexdigest()})
    await db().commit()
    nome = "".join(c if c.isascii() and c.isalnum() else "-" for c in r.titolo.lower()).strip("-")[:60] or "relazione"
    return allegato(contenuto, MIME[formato], f"{nome}.{formato}")


@bp.get("/relazioni/<id_>/foglio")
@rotta(G.USA)
async def foglio(id_: str):
    """Il foglio di calcolo con le formule, per i tipi che lo hanno (`foglio` vero nella relazione)."""
    r = await _relazione(id_)
    nome, contenuto = await asyncio.to_thread(RM.foglio, r)
    audit(db(), utente(), "relazione", r.id, "FOGLIO", {"sha256": sha256(contenuto).hexdigest()})
    await db().commit()
    nome = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().replace('"', "") or "calcoli.xlsx"
    return allegato(contenuto, fogli.FORMATI["xlsx"], nome)


class ArchiviaIn(BaseModel):
    formato: Literal["docx", "odt"] = "docx"
    fase: str | None = Field(None, pattern=r"^\d\d$")  # vuota: quella proposta


async def _fase(codice: str) -> Fase:
    f = next((x for x in await aa.fasi_ente(db(), ente_id()) if x.codice == codice), None)
    if f is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Fase inesistente")
    return f


async def _del_contratto(r: M.RelazioneGuidata) -> None:
    if not r.contratto_id:
        raise ErroreApi(HTTPStatus.CONFLICT, "La relazione non è legata a un contratto: scarica il documento")
    if not (await _chi())[0].contratto_visibile(str(r.contratto_id)):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Puoi scrivere solo nei tuoi contratti")


@bp.post("/relazioni/<id_>/archivia")
@rotta(G.USA)
async def archivia(id_: str):
    """Salva il documento nella cartella della fase del contratto, senza sovrascrivere."""
    r, d = await _relazione(id_), corpo(ArchiviaIn)
    await _del_contratto(r)
    if r.stato not in (M.PRONTA, M.ARCHIVIATA):
        raise ErroreApi(HTTPStatus.CONFLICT, "La relazione non è finita")
    f = await _fase(d.fase or r.fase or "01")
    c = await aa.contratto(db(), ente_id(), str(r.contratto_id), dbn=db_dati_ente())
    try:
        base = await aa.cartella_contratto(db(), c, ente_id()) if c else None
        cartella = base / aa.sottocartella_sicura(f.nome_sottocartella) if base else None
    except aa.CartellaNonValida as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Cartella del contratto non valida: {e}") from e
    if cartella is None or not await asyncio.to_thread(base.is_dir):
        raise ErroreApi(HTTPStatus.CONFLICT, "La cartella del contratto non esiste nell'archivio: scarica il documento")
    if not aa.dentro(cartella, await aa.radici_consentite(db(), ente_id())):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La cartella è fuori dall'archivio")
    contenuto = await _documento(r, d.formato)
    try:
        p = await asyncio.to_thread(aa.salva_documento, cartella, aa.nome_file(r.titolo, date.today(), d.formato), contenuto)
    except OSError as e:
        raise ErroreApi(HTTPStatus.CONFLICT, "Non riesco a scrivere nella cartella del contratto: controlla i permessi della condivisione") from e
    r.file, r.fase, r.stato = f"{p.parent.name}/{p.name}", f.codice, M.ARCHIVIATA
    audit(db(), utente(), "relazione", r.id, "ARCHIVIATA", {"file": r.file, "sha256": sha256(contenuto).hexdigest()})
    await db().commit()
    return await _vista(r)


class AttoIn(BaseModel):
    modello_id: str = Field(min_length=1, max_length=36)


@bp.post("/relazioni/<id_>/atto")
@rotta(G.USA)
async def crea_atto(id_: str):
    """Crea in «I miei atti» la bozza di un atto per lo stesso contratto e la stessa fase, con l'oggetto già scritto."""
    from routers.bozze import BozzaNuova, crea_bozza

    r, d = await _relazione(id_), corpo(AttoIn)
    await _del_contratto(r)
    await verifica_voce("atti.miei_atti", G.USA)
    if not utente().ha_ruolo(Ruolo.ADMIN, Ruolo.REDATTORE):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Gli atti li crea chi ha il ruolo di redattore")
    modello = await db().get(ModelloAtto, d.modello_id)
    if modello is None or modello.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Modello non trovato")
    campi = modello_compilato(modello).d.campi
    valori = {k: r.titolo for k in ("oggetto", "oggetto_atto") if k in campi}
    f = await _fase(r.fase or "01")
    bozza, _ = await crea_bozza(db(), BozzaNuova(modello_id=modello.id, contratto_id=str(r.contratto_id), fase_id=f.id), valori=valori)
    r.atto_id = bozza.id
    await db().commit()
    return await _vista(r), HTTPStatus.CREATED
