"""AURA – Manutenzione (23/12/2026): documenti allegati alle righe dei registri, stato delle scadenze per sede, fascicolo
per i controlli e nuovi impianti. I registri (common/manutenzione/registri.py) si leggono e si scrivono con la griglia di
Patrimonio (/api/v1/patrimonio/<tabella>); qui solo ciò che la griglia non fa.

Permessi: i documenti seguono la scheda del registro a cui appartiene la riga («Mostra» per l'elenco, «Usa» per caricare,
collegare, togliere e scaricare); stato e fascicolo guardano solo i registri che l'utente vede."""

from __future__ import annotations

import asyncio
import logging
import mimetypes
import tempfile
import time
import unicodedata
from datetime import date
from http import HTTPStatus
from pathlib import Path
from typing import Any

from flask import Blueprint, g, request, send_file
from sqlalchemy import func, or_, select

from auth.gruppi import richiede_voce, verifica_voce
from common import gruppi as G
from common.documenti import DocumentiError
from common.manutenzione import archivio as A
from common.manutenzione import documenti as D
from common.manutenzione import fascicolo as F
from common.manutenzione import inail_impianti as I
from common.manutenzione import nuovi_impianti as N
from common.manutenzione import stato as S
from common.manutenzione.base import MATERIE, RegolaViolata, Tabella
from common.manutenzione.registri import REGISTRI
from common.models import Ruolo
from common.dati_ente import scrittura
from common.dati_ente.db import colonne_presenti
from common.dati_ente.modelli import Ambito, Comune, Contratto, Padiglione, Sede
from common.patrimonio import tabelle as T
from common.patrimonio.in_costruzione import segnata
from common.prevenzione_incendi import attivita as PIA
from deps import audit, autenticato, db, db_dati, ente, impostazioni, richiede_ente_dati, risorse, utente
from routers import patrimonio as P
from web import ErroreApi, limite_righe, nessun_contenuto

log = logging.getLogger("atti_api.manutenzione")
bp = Blueprint("manutenzione", __name__, url_prefix="/api/v1/manutenzione")

NUOVI, FASCICOLO = "manutenzione.nuovi_impianti", "manutenzione.fascicolo"
IN_LINEA = {".pdf", ".jpg", ".jpeg", ".png"}  # formati che il browser mostra senza rischi


def _no(messaggio: Any, stato: HTTPStatus = HTTPStatus.UNPROCESSABLE_ENTITY) -> ErroreApi:
    return ErroreApi(stato, messaggio)


def _intero(v: Any, nome: str) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        raise _no(f"{nome}: numero mancante o non valido") from None


def _data(v: Any, nome: str) -> date | None:
    if v in (None, ""):
        return None
    try:
        return T._data(str(v))
    except T.ValoreNonValido as e:
        raise _no(f"{nome}: {e}") from e


async def _schede_visibili() -> set[str]:
    """Le voci del menu che l'utente vede (almeno «Mostra»): decide quali registri entrano in stato e fascicolo."""
    if Ruolo.ADMIN in (g.utente.ruoli or []):
        return {t.scheda for t in REGISTRI.values()}
    _, voci = await G.voci_utente(db(), g.utente)
    return {t.scheda for t in REGISTRI.values() if G.basta(voci.get(t.scheda), G.MOSTRA)}


async def _vede(voce: str) -> bool:
    if Ruolo.ADMIN in (g.utente.ruoli or []):
        return True
    _, voci = await G.voci_utente(db(), g.utente)
    return G.basta(voci.get(voce), G.MOSTRA)


async def _sede(sede_id: int) -> Sede:
    s = await scrittura.leggi(db_dati(), Sede, sede_id)
    if s is None or s.valido_al is not None and s.valido_al <= date.today():
        raise _no("Sede non trovata", HTTPStatus.NOT_FOUND)
    return s


# ------------------------------------------------------------------------------------------------- pratiche INAIL e impianti

def _ids(v: Any, nome: str) -> list[int]:
    if v is None:
        return []
    if not isinstance(v, list) or len(v) > 500:
        raise _no(f"{nome}: serve un elenco di righe (al più 500)")
    return [_intero(x, nome) for x in v]


async def _riga_inail(tabella: Any, riga_id: Any, livello: str) -> tuple[Tabella, Any]:
    """Una pratica INAIL o un impianto che può averne. Dall'impianto serve anche il permesso su INAIL."""
    if tabella != I.PRATICHE and tabella not in I.RIGUARDA_DI:
        raise _no("Questo registro non ha pratiche INAIL")
    t, r = await _riga(tabella, riga_id, livello, aperta=livello == G.USA)
    await verifica_voce(REGISTRI[I.PRATICHE].scheda, livello)
    return t, r


async def _vista_inail(t: Tabella, r: Any) -> dict[str, Any]:
    pratica = t.nome == I.PRATICHE
    altra = I.TIPOLOGIE.get(r.riguarda) if pratica else I.PRATICHE
    return {"lato": "impianti" if pratica else "pratiche", "registro": REGISTRI[altra].titolo if altra else None,
            "voci": await I.voci(db_dati(), t.nome, r)}  # fmt: skip


@bp.get("/inail/legami")
@autenticato(modulo=None)
async def legami_inail():
    """?tabella=&riga_id=: di una pratica INAIL gli impianti della sua sede e tipologia, di un impianto le pratiche; `collegata` dice quali
    lo sono già."""
    return await _vista_inail(*await _riga_inail(request.args.get("tabella"), request.args.get("riga_id"), G.MOSTRA))


@bp.put("/inail/legami")
@autenticato(modulo=None)
async def cambia_legami_inail():
    """{tabella, riga_id, collega: [id], scollega: [id]}: collega o scollega gli impianti di una pratica, o le pratiche di un impianto."""
    dati = request.get_json(silent=True)
    dati = dati if isinstance(dati, dict) else {}
    t, r = await _riga_inail(dati.get("tabella"), dati.get("riga_id"), G.USA)
    collega_, scollega = _ids(dati.get("collega"), "Da collegare"), _ids(dati.get("scollega"), "Da scollegare")
    try:
        aggiunti, tolti = await I.cambia(db_dati(), t.nome, r, collega_, scollega, utente().username)
    except RegolaViolata as e:
        raise _no(str(e), HTTPStatus.CONFLICT) from e
    if aggiunti or tolti:
        audit(db(), utente(), I.PraticaImpianto.__tablename__, str(r.id), "COLLEGAMENTI", {"tabella": t.nome, "collega": collega_, "scollega": scollega})
    await P._commit(db_dati(), db())
    return {**await _vista_inail(t, r), "aggiunti": aggiunti, "tolti": tolti}


@bp.get("/inail/collegamenti")
@richiede_voce(REGISTRI[I.PRATICHE].scheda, "mostra")
async def collegamenti_inail():
    """Tutti i collegamenti fra pratiche INAIL e impianti."""
    richiede_ente_dati()
    return {"collegamenti": await I.tutti(db_dati())}


# ------------------------------------------------------------------------------------------------- stato per sede

@bp.get("/stato")
@richiede_voce("manutenzione", "mostra")
async def stato():
    """{"sedi": {id: {stato, testo, scadute, in_scadenza, ok, senza_data, prossima}}}: le sedi che mancano non hanno
    dati nei registri che l'utente vede (grigie)."""
    richiede_ente_dati()
    schede = await _schede_visibili()
    per_sede = await S.per_sede(db_dati(), schede)
    return {"sedi": {str(k): v.json() for k, v in per_sede.items()}, "vuoto": S.Stato().json(), "preavviso": S.PREAVVISO_GIORNI,
            "tutte": schede >= {t.scheda for t in S.con_scadenza()}}  # fmt: skip


@bp.get("/stato/<int:sede_id>")
@richiede_voce("manutenzione", "mostra")
async def stato_sede(sede_id: int):
    """Righe scadute, in scadenza e senza data della sede, per materia."""
    richiede_ente_dati()
    s = await _sede(sede_id)
    r = await S.della_sede(db_dati(), sede_id, await _schede_visibili())
    return {"sede": {"id": s.id, "codice": s.codice, "denominazione": s.denominazione, "dismessa": bool(s.dismessa),
                     "in_costruzione": segnata(s)}, **r}


# ------------------------------------------------------------------------------------------------------ documenti

async def _riga(tabella: Any, riga_id: Any, livello: str, *, aperta: bool = False) -> tuple[Tabella, Any]:
    """La riga di un registro, dopo aver controllato il permesso sulla sua scheda."""
    t = REGISTRI.get(str(tabella or ""))
    if t is None:
        raise _no("Registro sconosciuto")
    await verifica_voce(t.scheda, livello)
    richiede_ente_dati()
    r = await db_dati().get(t.modello, _intero(riga_id, "Riga"))
    if r is None or aperta and r.valido_al is not None and r.valido_al <= date.today():
        raise _no("Riga non trovata nel registro", HTTPStatus.NOT_FOUND)
    return t, r


async def _con_percorso() -> None:
    if "percorso_manutenzione" not in await colonne_presenti(db_dati(), Ambito):
        raise _no("Manca la colonna «Percorso documenti manutenzione» degli ambiti: l'amministratore deve eseguire la migrazione 0137", HTTPStatus.CONFLICT)


async def _radice(t: Tabella, r: Any) -> tuple[A.Radice, Sede, Padiglione | None]:
    """Cartella dell'ambito della sede della riga."""
    sede_id, padiglione_id = await D.luogo(db_dati(), t, r)
    s = await scrittura.leggi(db_dati(), Sede, sede_id) if sede_id else None
    if s is None:
        raise _no("La riga non ha una sede: senza sede non si sa in quale cartella mettere il documento", HTTPStatus.CONFLICT)
    p = await scrittura.leggi(db_dati(), Padiglione, padiglione_id) if padiglione_id else None
    await _con_percorso()
    a = await scrittura.leggi(db_dati(), Ambito, s.ambito_id) if s.ambito_id else None
    if a is None:
        raise _no(f"La sede {s.codice} non ha un ambito: indicalo in Patrimonio → Sedi", HTTPStatus.CONFLICT)
    try:
        return await asyncio.to_thread(A.radice_ambito, a.percorso_manutenzione, f"{a.numero} – {a.nome}"), s, p
    except A.ArchivioNonDisponibile as e:
        raise _no(str(e), HTTPStatus.CONFLICT) from e


async def _codici_sedi() -> dict[str, Sede]:
    s = db_dati()
    return {x.codice.upper(): x for x in (await s.scalars(await scrittura.seleziona(s, Sede))).all()}


async def _dati_sede(s: Sede) -> A.DatiSede:
    c = await scrittura.leggi(db_dati(), Comune, s.comune_id) if s.comune_id else None
    return A.DatiSede(s.codice, s.denominazione or "", c.denominazione if c else "", s.categoria or "", frozenset(await _codici_sedi()))


def _contesto(t: Tabella, r: Any, s: A.DatiSede, p: Padiglione | None, tipo: str = "", quando: date | None = None) -> dict[str, Any]:
    return {"sede": s, "padiglione": (p.codice, p.nome) if p else None, "materia": D.materia(t, r),
            "registro": t.titolo, "tipo": tipo, "riga": t.etichetta(r), "data": quando}  # fmt: skip


def _errore_archivio(e: Exception) -> ErroreApi:
    if isinstance(e, A.ArchivioNonDisponibile):
        return _no(str(e), HTTPStatus.CONFLICT)
    return _no(str(e), HTTPStatus.UNSUPPORTED_MEDIA_TYPE if isinstance(e, A.FileNonAmmesso) else HTTPStatus.UNPROCESSABLE_ENTITY)


_ERRORI = (A.ArchivioNonDisponibile, A.PercorsoNonAmmesso, A.FileNonAmmesso)


def _vista(d: D.Documento) -> dict[str, Any]:
    c_e, _, motivo = A.presente(d.percorso)
    return {"id": d.id, "tipo": d.tipo, "nome": d.nome, "percorso": d.percorso, "byte": d.byte, "data": _iso(d.data),
            "scadenza": _iso(d.scadenza), "scaduto": bool(d.scadenza and d.scadenza < date.today()), "collegato": bool(d.collegato),
            "presente": c_e, "motivo": motivo, "creato_il": _iso(d.creato_il), "creato_da": d.creato_da}  # fmt: skip


def _iso(v: Any) -> Any:
    return v.isoformat() if hasattr(v, "isoformat") else v


async def _elenco(tabella: str, riga_id: int) -> list[dict[str, Any]]:
    righe = await D.della_riga(db_dati(), tabella, riga_id)
    return await asyncio.to_thread(lambda: [_vista(d) for d in righe])


_INDICI: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}  # indici delle cartelle, tenuti DURATA_INDICE secondi
DURATA_INDICE = 900


def _indice(radice: A.Radice, materia: str, codici: dict[str, Any], aggiorna: bool = False) -> dict[str, Any]:
    chiave = (str(radice.cartella), materia)
    quando, i = _INDICI.get(chiave, (0.0, {}))
    if aggiorna or not i or time.monotonic() - quando > DURATA_INDICE:
        i = A.indice(radice, materia, codici)
        _INDICI[chiave] = (time.monotonic(), i)
    return i


@bp.get("/documenti")
@autenticato(modulo=None)
async def documenti():
    """Documenti di una riga (?tabella=mt_...&riga_id=), la cartella della sede in cui finiscono (relativa a quella
    dell'ambito) e che cosa impedisce di caricarne, se manca la cartella."""
    t, r = await _riga(request.args.get("tabella"), request.args.get("riga_id"), G.MOSTRA)
    avviso, cartella, sotto, esiste = None, None, [], False
    try:
        radice, s, p = await _radice(t, r)
        dove = await asyncio.to_thread(A.cartella_documento, radice, _contesto(t, r, await _dati_sede(s), p))
        cartella = dove.relative_to(radice.cartella).as_posix()
        materia, sedi = D.materia(t, r), await _codici_sedi()
        i = await asyncio.to_thread(_indice, radice, materia, sedi)
        trovate = i["sedi"].get(s.codice.upper(), {}).get("cartelle", [])
        sotto, esiste = await asyncio.to_thread(lambda: (A.destinazioni(radice, materia, trovate, dove), dove.is_dir()))
    except ErroreApi as e:
        avviso = e.detail
    except _ERRORI as e:
        avviso = str(e)
    return {"documenti": await _elenco(t.nome, r.id), "tipi": list(D.TIPI), "estensioni": sorted(e.lstrip(".") for e in A.CARICABILI),
            "max_mb": impostazioni().upload_max_mb, "avviso": avviso, "cartella": cartella, "sottocartelle": sotto, "esiste": esiste}  # fmt: skip


async def _registra(t: Tabella, r: Any, s: Sede, valori: dict[str, Any], azione: str, nuovo: Path | None) -> int:
    """Riga di mt_documenti; se il database la rifiuta, il file appena scritto da questa richiesta si toglie."""
    try:
        id_ = await scrittura.inserisci(db_dati(), D.Documento, utente().username, {
            "tabella": t.nome, "riga_id": r.id, "sede_id": s.id, "materia": D.materia(t, r), **valori})  # fmt: skip
        audit(db(), utente(), "mt_documenti", str(id_), azione, {"tabella": t.nome, "riga": r.id, "percorso": valori["percorso"]})
        await D.aggiorna_documenti(db_dati(), t, r)
        await P._commit(db_dati(), db())
        return id_
    except Exception:
        if nuovo is not None:
            await asyncio.to_thread(nuovo.unlink, missing_ok=True)
        raise


@bp.post("/documenti")
@autenticato(modulo=None)
async def carica():
    """Carica uno o più file (campo `file`) su una riga: `tabella`, `riga_id`, `tipo`, `data`, `scadenza`,
    `sottocartella` (facoltativa: una di `sottocartelle`, relativa alla cartella della materia)."""
    t, r = await _riga(request.form.get("tabella"), request.form.get("riga_id"), G.USA, aperta=True)
    quando, scadenza = _data(request.form.get("data"), "Data"), _data(request.form.get("scadenza"), "Scadenza")
    try:
        tipo = D.controlla_dati(request.form.get("tipo"), quando, scadenza)
    except RegolaViolata as e:
        raise _no(str(e)) from e
    file = [f for f in request.files.getlist("file") if f and f.filename]
    if not file:
        raise _no("Nessun file nel campo «file»")
    radice, s, p = await _radice(t, r)
    limite = impostazioni().upload_max_mb * 1024 * 1024
    letti = []
    for f in file:  # si controllano tutti prima di scriverne uno
        contenuto = f.read(limite + 1)
        if len(contenuto) > limite:
            raise _no(f"«{f.filename}»: file troppo grande (al più {impostazioni().upload_max_mb} MB)", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        try:
            A.controlla_contenuto(f.filename, contenuto)
        except _ERRORI as e:
            raise _errore_archivio(e) from e
        letti.append((f.filename, contenuto))
    contesto, sotto = _contesto(t, r, await _dati_sede(s), p, tipo, quando), str(request.form.get("sottocartella") or "")
    for nome, contenuto in letti:
        try:
            cartella = await asyncio.to_thread(A.cartella_documento, radice, contesto, None, sotto)
            scritto = await asyncio.to_thread(A.scrivi, cartella, A.nome_file(nome, tipo, quando or date.today()), contenuto)
        except _ERRORI as e:
            raise _errore_archivio(e) from e
        await _registra(t, r, s, {
            "tipo": tipo, "nome": scritto.file.name[:255], "percorso": radice.salva(scritto.file), "sha256": scritto.sha256,
            "byte": scritto.byte, "data": quando, "scadenza": scadenza, "collegato": False}, "CARICATO", scritto.file if scritto.nuovo else None)  # fmt: skip
    return {"documenti": await _elenco(t.nome, r.id)}, HTTPStatus.CREATED


@bp.get("/documenti/sfoglia")
@autenticato(modulo=None)
async def sfoglia():
    """Cartelle e file della cartella dell'ambito (?cartella= relativa), per collegarne uno."""
    t, r = await _riga(request.args.get("tabella"), request.args.get("riga_id"), G.USA, aperta=True)
    radice, _, _ = await _radice(t, r)
    try:
        return await asyncio.to_thread(A.sfoglia, radice, request.args.get("cartella") or "")
    except _ERRORI as e:
        raise _errore_archivio(e) from e


@bp.post("/documenti/collega")
@autenticato(modulo=None)
async def collega():
    """Collega alla riga un file che c'è già nella cartella dell'ambito, senza copiarlo: `percorso` relativo."""
    dati = request.get_json(silent=True) or {}
    t, r = await _riga(dati.get("tabella"), dati.get("riga_id"), G.USA, aperta=True)
    quando, scadenza = _data(dati.get("data"), "Data"), _data(dati.get("scadenza"), "Scadenza")
    radice, s, _ = await _radice(t, r)
    try:
        tipo = D.controlla_dati(dati.get("tipo"), quando, scadenza)
        file = await asyncio.to_thread(A.file_da_collegare, radice, str(dati.get("percorso") or ""))
        percorso = radice.salva(file)
        sha, byte = await asyncio.to_thread(lambda: (A.impronta(file), file.stat().st_size))
    except RegolaViolata as e:
        raise _no(str(e)) from e
    except _ERRORI as e:
        raise _errore_archivio(e) from e
    except OSError as e:
        raise _no(f"File non leggibile: {e.strerror or type(e).__name__}", HTTPStatus.CONFLICT) from e
    if len(percorso) > 700:
        raise _no("Percorso del file troppo lungo (al più 700 caratteri)")
    if any(d.percorso == percorso for d in await D.della_riga(db_dati(), t.nome, r.id)):
        raise _no("Il file è già collegato a questa riga", HTTPStatus.CONFLICT)
    await _registra(t, r, s, {"tipo": tipo, "nome": file.name[:255], "percorso": percorso, "sha256": sha, "byte": byte, "data": quando,
                              "scadenza": scadenza, "collegato": True}, "COLLEGATO", None)  # fmt: skip
    return {"documenti": await _elenco(t.nome, r.id)}, HTTPStatus.CREATED


async def _documento(documento_id: int, livello: str) -> D.Documento:
    richiede_ente_dati()
    d = await db_dati().get(D.Documento, documento_id)
    if d is None or d.valido_al is not None or d.tabella not in REGISTRI:
        raise _no("Documento non trovato", HTTPStatus.NOT_FOUND)
    await verifica_voce(REGISTRI[d.tabella].scheda, livello)
    return d


async def _documenti_cambiati(d: D.Documento) -> None:
    """Dopo un cambio di tipo o una rimozione: documenti presenti e mancanti dell'impianto."""
    s, t = db_dati(), REGISTRI[d.tabella]
    await s.flush()
    await D.aggiorna_documenti(s, t, await s.get(t.modello, d.riga_id))


@bp.put("/documenti/<int:documento_id>")
@autenticato(modulo=None)
async def modifica(documento_id: int):
    """Tipo, data e scadenza del documento (il file non si sposta)."""
    d = await _documento(documento_id, G.USA)
    dati = request.get_json(silent=True) or {}
    quando = _data(dati["data"], "Data") if "data" in dati else d.data
    scadenza = _data(dati["scadenza"], "Scadenza") if "scadenza" in dati else d.scadenza
    try:
        d.tipo = D.controlla_dati(dati.get("tipo", d.tipo), quando, scadenza)
    except RegolaViolata as e:
        raise _no(str(e)) from e
    d.data, d.scadenza = quando, scadenza
    scrittura.segna_modifica(d, utente().username)
    await _documenti_cambiati(d)
    await P._commit(db_dati())
    return {"documenti": await _elenco(d.tabella, d.riga_id)}


@bp.delete("/documenti/<int:documento_id>")
@autenticato(modulo=None)
async def togli(documento_id: int):
    """Toglie il documento dalla riga (validità chiusa). Il file resta nella cartella, salvo `?file=1` (scelta esplicita
    dell'utente): allora si cancella anche il file, se nessun'altra riga lo usa."""
    d = await _documento(documento_id, G.USA)
    cancella = request.args.get("file") in ("1", "true")
    if cancella:
        altre = select(func.count()).select_from(D.Documento).where(D.Documento.percorso == d.percorso, D.Documento.id != d.id, D.valido(D.Documento))
        if n := await db_dati().scalar(altre):
            raise _no(f"Il file è collegato anche ad altre righe ({n}): toglilo senza cancellarlo", HTTPStatus.CONFLICT)
    scrittura.chiudi(d, utente().username)
    await _documenti_cambiati(d)
    audit(db(), utente(), "mt_documenti", str(d.id), "ELIMINATO_FILE" if cancella else "TOLTO",
          {"tabella": d.tabella, "riga": d.riga_id, "percorso": d.percorso})  # fmt: skip
    if cancella:  # prima il file: se non si può cancellare, la riga resta com'era
        try:
            await asyncio.to_thread(A.elimina, d.percorso)
        except _ERRORI as e:
            raise _errore_archivio(e) from e
    await P._commit(db_dati(), db())
    return nessun_contenuto()


@bp.get("/documenti/<int:documento_id>/file")
@autenticato(modulo=None)
async def scarica(documento_id: int):
    """Il file (PDF e immagini nel browser con `in_linea=1`). È uno scaricamento: chiede «Usa»."""
    d = await _documento(documento_id, G.USA)
    try:
        f = await asyncio.to_thread(A.file_salvato, d.percorso)
    except _ERRORI as e:
        raise _errore_archivio(e) from e
    return _invia(f, d.nome, d.percorso)


def _invia(f: Path, nome: str, percorso: str):
    if not f.is_file():
        raise _no(f"Il file non è più nella cartella: {percorso}", HTTPStatus.NOT_FOUND)
    in_linea = request.args.get("in_linea") in ("1", "true") and f.suffix.lower() in IN_LINEA
    mime = mimetypes.guess_type(f.name)[0] if f.suffix.lower() in A.CARICABILI else None
    risposta = send_file(f, mimetype=mime or "application/octet-stream", as_attachment=not in_linea, download_name=nome, conditional=False, max_age=0)
    risposta.headers["X-Content-Type-Options"] = "nosniff"
    return risposta


# ------------------------------------------------------------------------- cartelle dell'archivio (pagina «Documenti»)
# PDF e planimetrie che stanno già nelle cartelle degli ambiti (archivio.CARTELLE), sede per sede: si guardano senza
# collegarli a una riga. Solo lettura: «Mostra» per l'elenco, «Usa» per aprire e scaricare i file.

async def _pagina_archivio(materia: str, livello: str) -> None:
    voce = A.PAGINE.get(materia)
    if voce is None:
        raise _no("Cartella sconosciuta", HTTPStatus.NOT_FOUND)
    await verifica_voce(voce, livello)
    richiede_ente_dati()
    await _con_percorso()


@bp.get("/archivio/<materia>")
@autenticato(modulo=None)
async def archivio(materia: str):
    """`righe`: per ogni sede le sue cartelle e i file sparsi con il suo codice nella cartella della materia di ogni ambito;
    `altre`: cartelle senza una sede (da aprire a mano); `avvisi`: ambiti senza percorso o con una cartella che manca o non
    si vede. L'indice vale un quarto d'ora; `?aggiorna=1` rilegge le cartelle."""
    await _pagina_archivio(materia, G.MOSTRA)
    s = db_dati()
    ambiti = (await s.scalars((await scrittura.seleziona(s, Ambito)).order_by(Ambito.numero))).all()
    sedi = await _codici_sedi()
    aggiorna = request.args.get("aggiorna") == "1"

    def leggi() -> dict[str, list[Any]]:
        righe, altre, avvisi, visti = [], [], [], set()
        for a in ambiti:
            nome = f"{a.numero} – {a.nome}"
            try:
                radice = A.radice_ambito(a.percorso_manutenzione, nome)
                if radice.cartella in visti:  # più ambiti possono avere la stessa cartella
                    continue
                visti.add(radice.cartella)
                if not A.cartella_materia(radice, materia).is_dir():
                    avvisi.append(f"Ambito «{nome}»: manca la cartella {A.CARTELLE[materia]}")
                    continue
                i = _indice(radice, materia, sedi, aggiorna)
            except _ERRORI as e:
                avvisi.append(str(e).replace(". Nessun file è stato salvato", ""))
                continue
            for codice, v in i["sedi"].items():
                if x := sedi.get(codice):
                    righe.append({"ambito_id": a.id, "ambito": nome, "sede_id": x.id, "codice": x.codice, "denominazione": x.denominazione, **v})
            altre += [{"ambito_id": a.id, "ambito": nome, "cartella": c} for c in i["altre"]]
        return {"righe": sorted(righe, key=lambda r: r["codice"]), "altre": altre, "avvisi": avvisi}

    return {"cartella": A.CARTELLE[materia], **await asyncio.to_thread(leggi)}


async def _radice_materia(materia: str) -> A.Radice:
    a = await scrittura.leggi(db_dati(), Ambito, _intero(request.args.get("ambito_id"), "Ambito"))
    if a is None:
        raise _no("Ambito non trovato", HTTPStatus.NOT_FOUND)
    try:
        r = await asyncio.to_thread(A.radice_ambito, a.percorso_manutenzione, f"{a.numero} – {a.nome}")
        return A.Radice(await asyncio.to_thread(A.cartella_materia, r, materia), "")
    except _ERRORI as e:
        raise _errore_archivio(e) from e


@bp.get("/archivio/<materia>/sfoglia")
@autenticato(modulo=None)
async def archivio_sfoglia(materia: str):
    """Cartelle e file (tutti i formati) di ?ambito_id=&cartella= (relativa alla cartella della materia)."""
    await _pagina_archivio(materia, G.MOSTRA)
    radice = await _radice_materia(materia)
    try:
        return await asyncio.to_thread(A.sfoglia, radice, request.args.get("cartella") or "", True)
    except _ERRORI as e:
        raise _errore_archivio(e) from e


@bp.get("/archivio/<materia>/file")
@autenticato(modulo=None)
async def archivio_file(materia: str):
    """Un file della cartella (?ambito_id=&percorso=; PDF e immagini nel browser con `in_linea=1`): chiede «Usa»."""
    await _pagina_archivio(materia, G.USA)
    radice = await _radice_materia(materia)
    percorso = request.args.get("percorso") or ""
    try:
        f = await asyncio.to_thread(A.file_in, radice, percorso)
    except _ERRORI as e:
        raise _errore_archivio(e) from e
    return _invia(f, f.name, percorso)


# ------------------------------------------------------------------------------------------------------ fascicolo

def _materie_richieste() -> list[str]:
    scelte = [m for m in (request.args.get("materie") or "").split(",") if m]
    if ignote := [m for m in scelte if m not in MATERIE]:
        raise _no(f"Materia sconosciuta: {', '.join(ignote)}")
    return scelte


async def _padiglione(sede: Sede) -> Padiglione | None:
    """?padiglione_id=, che deve essere della sede."""
    if not request.args.get("padiglione_id"):
        return None
    p = await scrittura.leggi(db_dati(), Padiglione, _intero(request.args["padiglione_id"], "Padiglione"))
    if p is None or p.sede_id != sede.id:
        raise _no("Padiglione non trovato nella sede", HTTPStatus.NOT_FOUND)
    return p


async def _raccolta(sede_id: int, p: Padiglione | None = None) -> dict[str, Any]:
    return await F.raccogli(db_dati(), sede_id, _materie_richieste(), await _schede_visibili(), padiglione_id=p.id if p else None)


@bp.get("/scadenze")
@richiede_voce("manutenzione", "mostra", scheda=lambda _: FASCICOLO)
async def scadenze():
    """Tutte le scadenze dei registri che l'utente vede, con i rinnovi di Prev. incendi: passate e entro ?entro= giorni
    (predefinito 365, 0 = tutte); ?sede_id= e ?padiglione_id= per una sola sede."""
    richiede_ente_dati()
    giorni = _intero(request.args.get("entro") or "365", "Giorni")
    entro = None if giorni <= 0 else giorni
    s = await _sede(_intero(request.args["sede_id"], "Sede")) if request.args.get("sede_id") else None
    p = await _padiglione(s) if s else None
    righe = await S.elenco(db_dati(), await _schede_visibili(), entro, s.id if s else None, p.id if p else None)
    nascosti = sorted({t.titolo for t in S.con_scadenza()} - {t.titolo for t in S.con_scadenza(await _schede_visibili())})
    if await _vede("prevenzione_incendi.scadenze"):
        righe += [{"tabella": "sedi_attivita_pi", "registro": "Attività soggette (Prev. incendi)", "scheda": "prevenzione_incendi.attivita", "id": r["id"],
                   "materia": "antincendio", "etichetta_materia": "Prevenzione incendi", "etichetta": f"Attività {r['codice']} – {r['attivita']}"[:160],
                   "sede_id": r["sede_id"], "sede": r["sede"], "padiglione": None, "che_cosa": "Rinnovo periodico", "scadenza": r["prossimo_rinnovo"],
                   "giorni": r["giorni"], "esito": S.esito_scadenza(date.fromisoformat(r["prossimo_rinnovo"]))}
                  for r in await PIA.scadenze(db_dati(), entro) if s is None or r["sede_id"] == s.id]  # fmt: skip
    else:
        nascosti.append("Prevenzione incendi")
    righe.sort(key=lambda r: (r["scadenza"], r["sede"]))
    return {"scadenze": righe, "entro": giorni, "preavviso": S.PREAVVISO_GIORNI, "nascosti": nascosti}


@bp.get("/fascicolo/opzioni")
@richiede_voce("manutenzione", "mostra", scheda=lambda _: FASCICOLO)
async def fascicolo_opzioni():
    """Materie ed enti che controllano (con le materie proposte)."""
    return {"materie": [{"chiave": k, "etichetta": v} for k, v in MATERIE.items()],
            "enti": [{"chiave": k, "etichetta": v[0], "materie": list(v[1])} for k, v in F.ENTI.items()]}  # fmt: skip


@bp.get("/fascicolo")
@richiede_voce("manutenzione", "mostra", scheda=lambda _: FASCICOLO)
async def fascicolo():
    """Riepilogo della sede (?sede_id=&materie=a,b): voci, scadenze, documenti presenti, righe senza documento."""
    richiede_ente_dati()
    s = await _sede(_intero(request.args.get("sede_id"), "Sede"))
    schede, p = await _schede_visibili(), await _padiglione(s)
    r = await _raccolta(s.id, p)
    return {"sede": {"id": s.id, "codice": s.codice, "denominazione": s.denominazione, "in_costruzione": segnata(s)},
            "padiglione": {"id": p.id, "codice": p.codice, "nome": p.nome} if p else None,
            "nascosti": sorted(t.titolo for t in REGISTRI.values() if t.scheda not in schede), **F.riepilogo(r)}  # fmt: skip


@bp.get("/fascicolo/zip")
@richiede_voce("manutenzione", "usa", scheda=lambda _: FASCICOLO)
async def fascicolo_zip():
    """ZIP con Indice.xlsx, Riepilogo.html (e Riepilogo.pdf se il convertitore risponde) e i file per materia."""
    richiede_ente_dati()
    s = await _sede(_intero(request.args.get("sede_id"), "Sede"))
    p = await _padiglione(s)
    r = await _raccolta(s.id, p)
    conti = F.riepilogo(r)
    if conti["troppo_grande"]:
        raise _no(f"I file sono {conti['byte'] // 1024 // 1024} MB, il massimo è {F.max_byte() // 1024 // 1024} MB: scegli meno materie",
                  HTTPStatus.REQUEST_ENTITY_TOO_LARGE)  # fmt: skip
    schede = await _schede_visibili()
    nascosti = sorted({t.titolo for t in REGISTRI.values() if t.scheda not in schede})
    avvisi = [f"Registri non compresi, perché non visibili a chi ha preparato il fascicolo: {', '.join(nascosti)}."] if nascosti else []
    materie = _materie_richieste()
    titolo = f"Fascicolo della sede {s.codice} – {s.denominazione}" + (f", padiglione {p.codice} {p.nome or ''}".rstrip() if p else "")
    sottotitolo = f"{ente().nome} – {'materie: ' + ', '.join(MATERIE[m] for m in materie) if materie else 'tutte le materie'} – {date.today():%d/%m/%Y}"
    pagina = F.html(titolo, sottotitolo, r, avvisi).encode()
    extra = {"Riepilogo.html": pagina}
    try:
        extra["Riepilogo.pdf"] = await risorse().documenti.converti(pagina, "riepilogo.html", "pdf")
    except DocumentiError as e:
        log.warning("Fascicolo: PDF non prodotto, resta l'HTML: %s", e)
    uscita = tempfile.TemporaryFile(prefix="fascicolo-")  # noqa: SIM115 - lo chiude la risposta
    try:
        await asyncio.to_thread(F.scrivi_zip, uscita, titolo, r, extra)
    except BaseException:
        uscita.close()
        raise
    uscita.seek(0)
    audit(db(), utente(), "fascicolo", str(s.id), "PREPARATO", {"materie": materie, "documenti": conti["documenti"], "mancanti": conti["mancanti"]})
    await P._commit(db())
    nome = unicodedata.normalize("NFKD", f"fascicolo_{s.codice}{'_' + p.codice if p else ''}_{date.today():%Y%m%d}.zip").encode("ascii", "ignore").decode()
    return send_file(uscita, mimetype="application/zip", as_attachment=True, download_name=nome, conditional=False, max_age=0)


# --------------------------------------------------------------------------------------------------- nuovi impianti

nuovi_mostra = richiede_voce("manutenzione", "mostra", scheda=lambda _: NUOVI)
nuovi_usa = richiede_voce("manutenzione", "usa", scheda=lambda _: NUOVI)


@bp.get("/nuovi-impianti/opzioni")
@nuovi_mostra
async def nuovi_opzioni():
    """Tipi di impianto con le caratteristiche che servono alle loro regole, interventi e contenuti dei serbatoi."""
    usati = {t: sorted({c for r in N.REGOLE if t in r.tipi for c, _, _ in r.se}) for t in N.TIPI}
    descrizioni = {c["campo"]: c for c in T.descrivi("mt_nuovi_impianti")}
    return {"tipi": [{"chiave": k, "etichetta": v, "campi": usati[k]} for k, v in N.TIPI.items()], "operazioni": list(N.OPERAZIONI),
            "campi": {c: descrizioni[c] for c in sorted({x for v in usati.values() for x in v})}, "contenuti": list(N.CONTENUTI)}  # fmt: skip


async def _vista_impianti(righe: list[N.NuovoImpianto]) -> list[dict[str, Any]]:
    s = db_dati()
    ade: dict[int, list[N.Adempimento]] = {}
    for i in range(0, len(righe), 500):
        for a in await N.adempimenti(s, [r.id for r in righe[i:i + 500]]):
            ade.setdefault(a.impianto_id, []).append(a)
    sedi = {x.id: x for x in await P._per_id("sedi", {r.sede_id for r in righe})}
    ids = {r.contratto_id for r in righe} - {None}
    contratti = {c.id: c for c in (await s.scalars((await scrittura.seleziona(s, Contratto, anche_chiusi=True)).where(Contratto.id.in_(ids)))).all()} if ids else {}
    oggi = date.today()
    uscita = []
    for r in righe:
        c = contratti.get(r.contratto_id)
        voci = [{**T.riga(a), "etichetta_materia": MATERIE.get(a.materia, a.materia),
                 "titolo_registro": REGISTRI[a.registro].titolo if a.registro in REGISTRI else None,
                 "scheda_registro": REGISTRI[a.registro].scheda if a.registro in REGISTRI else None,
                 "scaduto": a.stato == "da fare" and bool(a.termine and a.termine < oggi)} for a in ade.get(r.id, [])]  # fmt: skip
        voci.sort(key=lambda v: (v["stato"] != "da fare", v["termine"] is None, v["termine"] or "", v["id"]))
        uscita.append({**T.riga(r), "etichetta": N.etichetta(r), "sede": T.etichetta("sedi", sedi.get(r.sede_id)),
                       "contratto": {"id": c.id, "codice": c.codice, "titolo": c.titolo} if c else None,
                       "aperti": sum(v["stato"] == "da fare" for v in voci), "scaduti": sum(v["scaduto"] for v in voci), "adempimenti": voci})  # fmt: skip
    return uscita


@bp.get("/nuovi-impianti")
@nuovi_mostra
async def nuovi_elenco():
    """Interventi con i loro adempimenti (?contratto_id=, ?sede_id=, ?aperti=1), dal più recente; al più 500."""
    richiede_ente_dati()
    m = N.NuovoImpianto
    q = select(m).where(D.valido(m)).order_by(m.id.desc())
    for campo in ("contratto_id", "sede_id"):
        if request.args.get(campo):
            q = q.where(getattr(m, campo) == _intero(request.args[campo], campo))
    if request.args.get("aperti") in ("1", "true"):
        q = q.where(m.id.in_(select(N.Adempimento.impianto_id).where(D.valido(N.Adempimento), N.Adempimento.stato == "da fare")))
    totale = await db_dati().scalar(q.with_only_columns(func.count(m.id)).order_by(None)) or 0
    righe = await _vista_impianti(list((await db_dati().scalars(q.limit(limite_righe(500)))).all()))
    return {"impianti": righe, "totale": totale, "aperti": sum(r["aperti"] for r in righe), "scaduti": sum(r["scaduti"] for r in righe)}


@bp.get("/nuovi-impianti/contratti")
@nuovi_usa
async def nuovi_contratti():
    """Contratti da indicare come esecutori dell'intervento (?q= codice, titolo): codice e titolo, al più 30."""
    richiede_ente_dati()
    q = await scrittura.seleziona(db_dati(), Contratto)
    for parola in (request.args.get("q") or "").split()[:6]:
        q = q.where(or_(Contratto.codice.contains(parola, autoescape=True), Contratto.titolo.contains(parola, autoescape=True)))
    return {"contratti": [{"id": c.id, "codice": c.codice, "titolo": c.titolo}
                          for c in (await db_dati().scalars(q.order_by(Contratto.id.desc()).limit(30))).all()]}  # fmt: skip


async def _dati_impianto(dati: dict[str, Any], *, completi: bool) -> dict[str, Any]:
    """Valori controllati come nella griglia; senza [completi] non si chiede la sede (anteprima degli adempimenti)."""
    contratto_id = dati.get("contratto_id")
    ammessi = T.campi_modificabili("mt_nuovi_impianti", None, nuova=True)
    campi = {k: v for k, v in dati.items() if k in ammessi}
    errori: list[dict] = []
    valori = await P._valida("mt_nuovi_impianti", campi, errori, {}, None, nuova=completi)
    P._rifiuta(errori)
    if not valori.get("tipo"):
        raise _no("Scegli il tipo di impianto")
    valori.setdefault("operazione", "installato")
    if contratto_id not in (None, ""):
        c = await scrittura.leggi(db_dati(), Contratto, _intero(contratto_id, "Contratto"))
        if c is None:
            raise _no("Contratto non trovato", HTTPStatus.NOT_FOUND)
        valori["contratto_id"] = c.id
    return await P._regole_pi("mt_nuovi_impianti", valori, None)


@bp.post("/nuovi-impianti/proposta")
@nuovi_mostra
async def nuovi_proposta():
    """Adempimenti per i dati indicati, senza salvare niente."""
    richiede_ente_dati()
    valori = await _dati_impianto(request.get_json(silent=True) or {}, completi=False)
    voci = N.proposta(valori)
    for v in voci:
        v["termine"] = _iso(v["termine"])
        v["titolo_registro"] = REGISTRI[v["registro"]].titolo if v["registro"] else None
    return {"adempimenti": voci}


async def crea_intervento(dati: dict[str, Any]) -> int:
    """L'intervento e i suoi adempimenti, senza commit: anche dalla consegna as built del BIM (routers/bim_consegna.py)."""
    valori = await _dati_impianto(dati, completi=True)
    risposte = {str(a.get("regola")): a for a in dati.get("adempimenti") or [] if isinstance(a, dict)}
    id_ = await P._crea("mt_nuovi_impianti", valori)
    for v in N.proposta(valori):
        r = risposte.get(v["regola"], {})
        campi = {"impianto_id": id_, "stato": r.get("stato") or "da fare", "motivo": r.get("motivo")}
        errori: list[dict] = []
        ade = await P._valida("mt_adempimenti", {**campi, "fatto_il": r.get("fatto_il"), "sede_id": valori["sede_id"], "che_cosa": v["che_cosa"],
                                                 "materia": v["materia"], "quando": v["quando"], "norma": v["norma"]}, errori, {"regola": v["regola"]}, None, nuova=True)  # fmt: skip
        if errori:
            await db_dati().rollback()
            P._rifiuta(errori)
        ade.update(regola=v["regola"], registro=v["registro"], termine_regola=v["termine"],
                   termine=_data(r.get("termine"), "Entro il") if r.get("termine") else v["termine"])  # fmt: skip
        if v["valutare"]:
            ade["note"] = f"Da valutare: {v['valutare']}"
        try:
            ade = await P._regole_pi("mt_adempimenti", ade, None)
        except ErroreApi as e:
            await db_dati().rollback()
            raise ErroreApi(e.stato, f"{v['che_cosa'][:80]}…: {e.detail}") from e
        await P._crea("mt_adempimenti", ade)
    audit(db(), utente(), "mt_nuovi_impianti", str(id_), "CREATO", {"contratto_id": valori.get("contratto_id"), "tipo": valori["tipo"]})
    return id_


@bp.post("/nuovi-impianti")
@nuovi_usa
async def nuovi_crea():
    """Salva l'intervento e i suoi adempimenti: {...impianto, "adempimenti": [{regola, stato, motivo, fatto_il, termine}]}.
    Le regole si ricalcolano qui: di quelle proposte e non nominate dal client nascono comunque gli adempimenti «da fare»."""
    richiede_ente_dati()
    id_ = await crea_intervento(request.get_json(silent=True) or {})
    await P._commit(db_dati(), db())
    nuovo = await db_dati().get(N.NuovoImpianto, id_)
    return (await _vista_impianti([nuovo]))[0], HTTPStatus.CREATED


@bp.put("/nuovi-impianti/<int:impianto_id>/contratto")
@nuovi_usa
async def nuovi_contratto(impianto_id: int):
    """Indica o toglie (null) il contratto che ha eseguito l'intervento."""
    richiede_ente_dati()
    r = await db_dati().get(N.NuovoImpianto, impianto_id)
    if r is None or r.valido_al is not None:
        raise _no("Intervento non trovato", HTTPStatus.NOT_FOUND)
    v = (request.get_json(silent=True) or {}).get("contratto_id")
    if v is not None and await scrittura.leggi(db_dati(), Contratto, _intero(v, "Contratto")) is None:
        raise _no("Contratto non trovato", HTTPStatus.NOT_FOUND)
    r.contratto_id = v if v is None else int(v)
    scrittura.segna_modifica(r, utente().username)
    await P._commit(db_dati())
    return (await _vista_impianti([r]))[0]


async def _adempimento_con_registro(adempimento_id: int) -> tuple[N.Adempimento, N.NuovoImpianto, str]:
    richiede_ente_dati()
    a = await db_dati().get(N.Adempimento, adempimento_id)
    if a is None or a.valido_al is not None:
        raise _no("Adempimento non trovato", HTTPStatus.NOT_FOUND)
    # il registro può essere nato dopo l'adempimento: si guarda di nuovo la regola
    tabella = a.registro if a.registro in REGISTRI else N.registro_di(N.PER_CODICE[a.regola]) if a.regola in N.PER_CODICE else None
    if tabella is None:
        raise _no("Questo adempimento non ha un registro in AURA", HTTPStatus.CONFLICT)
    await verifica_voce(REGISTRI[tabella].scheda, G.USA)
    impianto = await db_dati().get(N.NuovoImpianto, a.impianto_id)
    if a.riga_id is not None:
        r = await db_dati().get(REGISTRI[tabella].modello, a.riga_id)
        if r is not None and r.valido_al is None:
            raise _no(f"La riga c'è già: {REGISTRI[tabella].titolo}, ID {a.riga_id}", HTTPStatus.CONFLICT)
    return a, impianto, tabella


@bp.get("/nuovi-impianti/adempimenti/<int:adempimento_id>/riga")
@nuovi_usa
async def adempimento_riga(adempimento_id: int):
    """La riga del registro precompilata, prima di crearla: valori e colonne (con quelle obbligatorie che mancano)."""
    a, impianto, tabella = await _adempimento_con_registro(adempimento_id)
    valori = {k: T.serializza(v) for k, v in N.riga_registro(impianto, tabella, a.regola).items()}
    colonne = [c for c in T.descrivi(tabella) if not c["sola_lettura"] and (c["obbligatoria"] or c["campo"] in valori)]
    altri: dict[int, str] = {}
    riferimenti = {}
    for c in colonne:
        if c["tipo"] == "rif" and valori.get(c["campo"]) is not None:
            riferimenti[c["campo"]] = next((T.etichetta(c["rif"], x) for x in await P._per_id(c["rif"], {valori[c["campo"]]})), None)
    # righe dello stesso registro nella stessa sede: la riga potrebbe esserci già
    m = REGISTRI[tabella].modello
    if "sede_id" in m.__table__.columns:
        q = select(m).where(m.sede_id == impianto.sede_id, D.valido(m)).order_by(m.id.desc()).limit(50)
        altri = {r.id: REGISTRI[tabella].etichetta(r) or str(r.id) for r in (await db_dati().scalars(q)).all()}
    return {"tabella": tabella, "registro": REGISTRI[tabella].titolo, "valori": valori, "colonne": colonne, "riferimenti": riferimenti,
            "mancano": [c["campo"] for c in colonne if c["obbligatoria"] and valori.get(c["campo"]) is None],
            "esistenti": [{"id": k, "etichetta": v} for k, v in altri.items()]}  # fmt: skip


@bp.post("/nuovi-impianti/adempimenti/<int:adempimento_id>/riga")
@nuovi_usa
async def adempimento_crea_riga(adempimento_id: int):
    """Crea la riga nel registro ({"campi": {...}} completano o correggono quelli precompilati) o collega una riga che
    c'è già ({"riga_id": n}). L'adempimento resta «da fare»: lo chiude l'utente."""
    a, impianto, tabella = await _adempimento_con_registro(adempimento_id)
    dati = request.get_json(silent=True) or {}
    if dati.get("riga_id") is not None:
        t, r = await _riga(tabella, dati["riga_id"], G.USA, aperta=True)
        if (await D.luogo(db_dati(), t, r))[0] != impianto.sede_id:
            raise _no("La riga è di un'altra sede", HTTPStatus.CONFLICT)
        a.riga_id, a.registro = r.id, tabella
    else:
        base = {k: T.serializza(v) for k, v in N.riga_registro(impianto, tabella, a.regola).items()}
        errori: list[dict] = []
        valori = await P._valida(tabella, {**base, **(dati.get("campi") or {})}, errori, {}, None, nuova=True)
        P._rifiuta(errori)
        valori = await P._regole_pi(tabella, valori, None)
        try:
            nuovo = await P._crea(tabella, valori)
            await P._dopo_registro(tabella, nuovo)
        except P.DBAPIError as e:
            await db_dati().rollback()
            raise _no(f"Il database ha rifiutato la riga: {P.messaggio_errore(e)}") from e
        a.riga_id, a.registro = nuovo, tabella
    scrittura.segna_modifica(a, utente().username)
    for b in await N.adempimenti(db_dati(), [impianto.id]):  # gli altri adempimenti della stessa riga la trovano già
        if b.id != a.id and b.riga_id is None and N.stessa_riga(a, b):
            b.riga_id, b.registro = a.riga_id, tabella
    await P._commit(db_dati())
    return (await _vista_impianti([impianto]))[0], HTTPStatus.CREATED
