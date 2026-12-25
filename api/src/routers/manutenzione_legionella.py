"""AURA – Manutenzione → Sanità (25/12/2026): importazione dei rapporti di prova della legionella dai PDF della cartella, registro degli
eventi in Excel (scaricare e importare). Le tabelle si leggono e si scrivono con la griglia di Patrimonio.

La lettura non salva niente: restituisce i valori trovati, l'utente li corregge e li conferma. Chiede «Usa»."""

from __future__ import annotations

import asyncio
import logging
import re
import unicodedata
from datetime import date
from http import HTTPStatus
from typing import Any

from flask import Blueprint, request
from sqlalchemy import select

from auth.gruppi import richiede_voce
from common.manutenzione import acqua as Q
from common.manutenzione import archivio as A
from common.manutenzione import rapporti_acqua as R
from common.manutenzione import registro_eventi as E
from common.manutenzione.base import RegolaViolata
from common.manutenzione.eventi import figlie, valida
from common.patrimonio import tabelle as T
from deps import audit, db, db_nocobase, impostazioni, richiede_ente_nocobase, utente
from routers import manutenzione as M
from routers import patrimonio as P
from web import allegato

log = logging.getLogger("atti_api.legionella")
bp = Blueprint("manutenzione_legionella", __name__, url_prefix="/api/v1/manutenzione/legionella")

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_LETTURA, MAX_RIGHE = 10, 500  # PDF per richiesta (l'app li chiede a gruppi), campioni per conferma
CAMPI = ("punto", "acqua", "punto_tipo", "filtro", "temperatura", "ufc_l", "limite", "biocida_mg_l", "specie", "rapporto", "rischio_molto_elevato")
usa_acqua = richiede_voce("manutenzione", "usa", scheda=lambda _: Q.SCHEDA)
usa_registro = richiede_voce("manutenzione", "usa", scheda=lambda _: E.SCHEDA)


def _json() -> dict[str, Any]:
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}


async def _gia_letti(percorsi: list[str]) -> set[str]:
    m = Q.Campione
    return set((await db_nocobase().scalars(select(m.file).where(m.file.in_(percorsi), valida(m)))).all()) if percorsi else set()


async def _radice(ambito_id: Any) -> A.Radice:
    """La cartella della materia nell'ambito, con il percorso da salvare."""
    from common.nocobase import scrittura
    from common.nocobase.modelli import Ambito

    await M._con_percorso()
    a = await scrittura.leggi(db_nocobase(), Ambito, M._intero(ambito_id, "Ambito"))
    if a is None:
        raise M._no("Ambito non trovato", HTTPStatus.NOT_FOUND)
    try:
        r = await asyncio.to_thread(A.radice_ambito, a.percorso_manutenzione, f"{a.numero} – {a.nome}")
        dentro = await asyncio.to_thread(A.cartella_materia, r, "acqua")
        return A.Radice(dentro, r.salva(dentro))
    except M._ERRORI as e:
        raise M._errore_archivio(e) from e


@bp.get("/rapporti")
@usa_acqua
async def rapporti():
    """I PDF di una cartella (?ambito_id=&cartella=), con quelli già importati, e le sue sottocartelle."""
    richiede_ente_nocobase()
    radice = await _radice(request.args.get("ambito_id"))
    try:
        r = await asyncio.to_thread(A.sfoglia, radice, request.args.get("cartella") or "", True)
    except M._ERRORI as e:
        raise M._errore_archivio(e) from e
    pdf = [f for f in r["file"] if f["nome"].lower().endswith(".pdf")]
    letti = await _gia_letti([radice.salva(radice.cartella / f["percorso"]) for f in pdf])
    for f in pdf:
        f["importato"] = radice.salva(radice.cartella / f["percorso"]) in letti
    return {"cartella": r["cartella"], "cartelle": r["cartelle"], "file": pdf, "altri": r["altri"], "per_volta": MAX_LETTURA}


@bp.post("/rapporti/leggi")
@usa_acqua
async def leggi():
    """{"ambito_id", "file": [percorsi]} → i valori trovati in ogni PDF, con i dubbi. Non salva niente."""
    richiede_ente_nocobase()
    dati = _json()
    file = [str(f) for f in dati.get("file") or []]
    if not file or len(file) > MAX_LETTURA:
        raise M._no(f"Indica da 1 a {MAX_LETTURA} file")
    radice, limite = await _radice(dati.get("ambito_id")), impostazioni().upload_max_mb * 1024 * 1024

    def uno(relativo: str) -> dict[str, Any]:
        f = A.file_in(radice, relativo)
        base = {"percorso": relativo, "salvato": radice.salva(f)}
        try:
            if f.suffix.lower() != ".pdf" or f.stat().st_size > limite:
                raise OSError("formato o dimensione non ammessi")
            r = R.leggi(f.read_bytes(), f.name, relativo.rsplit("/", 1)[0])
        except OSError as e:
            return base | {"nome": f.name, "dubbi": [f"file non letto: {e.strerror or e}"], "estraneo": True}
        return base | r

    try:
        righe = [await asyncio.to_thread(uno, f) for f in file]
    except M._ERRORI as e:
        raise M._errore_archivio(e) from e
    letti = await _gia_letti([r["salvato"] for r in righe])
    for r in righe:
        r["importato"] = r.pop("salvato") in letti
        r["data"] = M._iso(r.get("data"))
    return {"righe": righe}


async def _valida(tabella: str, campi: dict[str, Any], dove: dict[str, Any]) -> dict[str, Any]:
    errori: list[dict] = []
    valori = await P._valida(tabella, campi, errori, dove, None, nuova=True)
    if errori:
        await db_nocobase().rollback()
        P._rifiuta(errori)
    return await P._regole_pi(tabella, valori, None)


@bp.post("/rapporti/importa")
@usa_acqua
async def importa():
    """{"ambito_id", "motivo", "casi", "laboratorio", "evento": bool, "righe": [{"impianto_id", "data", "percorso", ...CAMPI}]}: i campioni
    confermati dall'utente. Una campagna per impianto, data e motivo (quella che c'è già, o nuova). Con `evento` i campioni oltre 100 UFC/L (o
    rilevati nei reparti a rischio molto elevato) aprono un evento nel registro. O tutto o niente."""
    richiede_ente_nocobase()
    dati, s = _json(), db_nocobase()
    righe = [r for r in dati.get("righe") or [] if isinstance(r, dict)]
    if not righe or len(righe) > MAX_RIGHE:
        raise M._no(f"Indica da 1 a {MAX_RIGHE} campioni")
    motivo = dati.get("motivo") or Q.PERIODICA
    if motivo not in Q.MOTIVI:
        raise M._no("Motivo non valido")
    if dati.get("evento"):  # si scrive anche nel registro: serve il suo permesso
        from auth.gruppi import verifica_voce

        await verifica_voce(E.SCHEDA, "usa")
    radice = await _radice(dati.get("ambito_id"))
    gruppi: dict[tuple[int, date], list[dict[str, Any]]] = {}
    for n, r in enumerate(righe, 1):
        quando = M._data(r.get("data"), f"Riga {n}, data")
        if quando is None or not str(r.get("punto") or "").strip():
            raise M._no(f"Riga {n}: servono la data del prelievo e il punto")
        try:
            r["file"] = radice.salva(A.file_in(radice, str(r.get("percorso") or "")))
        except M._ERRORI as e:
            raise M._errore_archivio(e) from e
        gruppi.setdefault((M._intero(r.get("impianto_id"), f"Riga {n}, impianto"), quando), []).append(r)
    if doppi := await _gia_letti([r["file"] for r in righe]):
        raise M._no(f"Già importati: {', '.join(sorted(d.rsplit('/', 1)[-1] for d in doppi)[:5])}", HTTPStatus.CONFLICT)
    if len({r["file"] for r in righe}) < len(righe):
        raise M._no("Lo stesso file compare due volte")
    campagne, eventi, campioni = [], [], 0
    try:
        for (impianto_id, quando), gruppo in sorted(gruppi.items()):
            imp = await s.get(Q.ImpiantoIdrico, impianto_id)
            if imp is None or imp.valido_al is not None:
                raise M._no("Impianto idrico non trovato", HTTPStatus.NOT_FOUND)
            campagna_id = await s.scalar(select(Q.Campagna.id).where(
                Q.Campagna.impianto_id == impianto_id, Q.Campagna.data == quando, Q.Campagna.motivo == motivo, valida(Q.Campagna)).limit(1))  # fmt: skip
            if campagna_id is None:
                v = await _valida("mt_acqua_campagne", {"impianto_id": impianto_id, "data": quando.isoformat(), "motivo": motivo, "casi": bool(dati.get("casi")),
                                                        "laboratorio": dati.get("laboratorio") or None}, {"campagna": quando.isoformat()})  # fmt: skip
                campagna_id = await P._crea("mt_acqua_campagne", v)
            nuovi = []
            for r in gruppo:
                v = await _valida("mt_acqua_campioni", {"campagna_id": campagna_id, **{k: r[k] for k in CAMPI if r.get(k) not in (None, "")}}, {"file": r["percorso"]})
                nuovi.append(await P._crea("mt_acqua_campioni", {**v, "file": r["file"][:700], "origine": "import"}))
            await s.flush()
            await P._dopo_registro("mt_acqua_campagne", campagna_id)
            await P._dopo_registro("mt_acqua_campioni", nuovi[-1])
            campagne.append(campagna_id)
            campioni += len(nuovi)
            positivi = [c for c in (await s.scalars(select(Q.Campione).where(Q.Campione.id.in_(nuovi)))).all()
                        if c.ufc_l is not None and c.ufc_l > (0 if c.rischio_molto_elevato or imp.rischio_molto_elevato else 100)]  # fmt: skip
            if positivi and dati.get("evento"):
                v = await _valida("mt_legionella_eventi", {
                    "sede_id": imp.sede_id, "padiglione_id": imp.padiglione_id, "impianto_id": imp.id, "dal": quando.isoformat(), "tipo": E.POSITIVO,
                    "descrizione": "\n".join(f"{c.punto} – UFC/L={c.ufc_l}{f' ({c.filtro})' if c.filtro else ''}" for c in positivi),
                    "ubicazione": "; ".join(dict.fromkeys(c.punto for c in positivi))[:255],
                    "documentazione": ("Rapporti di prova " + ", ".join(c.rapporto for c in positivi if c.rapporto))[:255]}, {"evento": quando.isoformat()})  # fmt: skip
                eventi.append(await P._crea("mt_legionella_eventi", v))
                await s.flush()
    except P.DBAPIError as e:
        await s.rollback()
        raise M._no(f"Il database ha rifiutato i campioni: {P.messaggio_errore(e)}") from e
    audit(db(), utente(), "mt_acqua_campioni", ",".join(map(str, campagne))[:60], "IMPORTATI", {"campioni": campioni, "campagne": campagne, "eventi": eventi})
    await P._commit(s, db())
    return {"campioni": campioni, "campagne": campagne, "eventi": eventi}, HTTPStatus.CREATED


# ------------------------------------------------------------------ registro degli eventi

@bp.get("/registro")
@usa_registro
async def registro():
    """Il registro di una sede (?sede_id=) in Excel, nella forma dell'allegato del programma di controllo."""
    richiede_ente_nocobase()
    s, sede = db_nocobase(), await M._sede(M._intero(request.args.get("sede_id"), "Sede"))
    m = E.EventoLegionella
    eventi = (await s.scalars(select(m).where(m.sede_id == sede.id, valida(m)).order_by(m.numero, m.id))).all()
    coppie = [(e, await figlie(s, E.AzioneLegionella, "evento_id", e.id)) for e in eventi]
    contenuto = await asyncio.to_thread(E.foglio, f"REGISTRO DEGLI EVENTI – {sede.codice} {sede.denominazione}".upper(), coppie)
    nome = unicodedata.normalize("NFKD", f"registro_eventi_{sede.codice}_{date.today():%Y%m%d}.xlsx").encode("ascii", "ignore").decode()
    return allegato(contenuto, XLSX, re.sub(r"[^\w.-]", "_", nome))


@bp.post("/registro/importa")
@usa_registro
async def registro_importa():
    """Il foglio dell'ufficio (campo `file`, `sede_id`): anteprima; con `conferma=1` lo salva. Un numero già presente nella sede si salta."""
    richiede_ente_nocobase()
    s, sede = db_nocobase(), await M._sede(M._intero(request.form.get("sede_id"), "Sede"))
    f = request.files.get("file")
    if f is None:
        raise M._no("Nessun file nel campo «file»")
    limite = impostazioni().upload_max_mb * 1024 * 1024
    contenuto = f.read(limite + 1)
    if len(contenuto) > limite:
        raise M._no("File troppo grande", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
    try:
        r = await asyncio.to_thread(E.leggi_foglio, contenuto)
    except RegolaViolata as e:
        raise M._no(str(e)) from e
    m = E.EventoLegionella
    presenti = set((await s.scalars(select(m.numero).where(m.sede_id == sede.id, valida(m)))).all())
    for e in r["eventi"]:
        e["presente"] = e["numero"] in presenti and e["numero"] is not None
    if request.form.get("conferma") == "1":
        create = 0
        for e in r["eventi"]:
            if e["presente"]:
                continue
            campi = {k: T.serializza(v) for k, v in e.items() if k not in ("azioni", "presente") and v is not None}
            v = await _valida("mt_legionella_eventi", {"sede_id": sede.id, **campi}, {"evento": e["numero"]})
            id_ = await P._crea("mt_legionella_eventi", {**v, "origine": "import"})
            await s.flush()
            ultima = None
            for a in e["azioni"]:
                v = await _valida("mt_legionella_azioni", {"evento_id": id_, **{k: T.serializza(x) for k, x in a.items() if x is not None}}, {"evento": e["numero"]})
                ultima = await P._crea("mt_legionella_azioni", {**v, "origine": "import"})
            if ultima:
                await P._dopo_registro("mt_legionella_azioni", ultima)
            create += 1
        audit(db(), utente(), "mt_legionella_eventi", str(sede.id), "IMPORTATI", {"eventi": create})
        await P._commit(s, db())
        r["creati"] = create
    for e in r["eventi"]:
        e["dal"] = M._iso(e["dal"])
        e["azioni"] = [{**a, "dal": M._iso(a["dal"])} for a in e["azioni"]]
    return r
