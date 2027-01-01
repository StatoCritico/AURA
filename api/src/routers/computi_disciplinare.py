"""Computi: disciplinare tecnico. Tutto sotto /api/v1/contabilita/disciplinari (progettazione/aura_computi_documenti.md).

    GET/POST /paragrafi                     archivio dei testi dell'ufficio; un testo nuovo nasce in bozza
    GET/PUT/DELETE /paragrafi/<id>          PUT con la versione (409 se un altro ha salvato): il testo torna in bozza
    POST /paragrafi/<id>/approva, /ritira   chi approva e quando restano scritti
    POST /paragrafi/importa                 un Word diviso per titoli: anteprima, poi `scelti` con `conferma`
    POST /paragrafi/proponi, /esempi        bozza del modello interno; testi di esempio di AURA. Sempre in bozza
    GET/POST ""                             disciplinari del contratto; uno nuovo si monta da un computo
    GET/PUT/DELETE /<id>, POST /<id>/ricerca   righe, voci senza testo, norme; cerca di nuovo i paragrafi
    GET  /<id>/documento?formato=docx|odt|pdf  sulla carta intestata: solo testi approvati

I testi sono dell'ente, non di un contratto: li modifica chi ha «Usa» su Computi e SAL. Un disciplinare segue il contratto del suo computo."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any

import computi_documenti as CD
import contabilita_lavori as L
from auth.gruppi import richiede_voce
from composizione import carta_intestata
from computi_documenti import NON_VALIDO, SCHEDA
from deps import audit, db, ente_id, risorse, utente
from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from web import ErroreApi, corpo, nessun_contenuto

from common.contabilita import disciplinare as D
from common.contabilita import disciplinare_word as W
from common.contabilita.modelli_documenti import APPROVATO, BOZZA_TESTO, Disciplinare, ParagrafoDisciplinare, VersioneParagrafo
from common.contabilita.xpwe import DocumentoXpwe
from common.contratti.unita import valori_carta
from common.documenti import DocumentiError
from common.llm import testo_prompt
from common.odt import OdtNonValido

log = logging.getLogger("atti_api.contabilita")
bp = Blueprint("computi_disciplinare", __name__, url_prefix="/api/v1/contabilita/disciplinari")
P, V = ParagrafoDisciplinare, VersioneParagrafo
TEMPO_MODELLO = 90
MAX_TESTO = 200_000
Voci = list[str]


def _adesso() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


class ParagrafoIn(BaseModel):
    titolo: str = Field(min_length=1, max_length=255)
    testo: str = Field("", max_length=MAX_TESTO)
    norme: Voci = Field(default_factory=list, max_length=200)
    capitoli: Voci = Field(default_factory=list, max_length=100)
    codici: Voci = Field(default_factory=list, max_length=300)
    parole: Voci = Field(default_factory=list, max_length=100)
    ordine: int = Field(0, ge=-100000, le=100000)
    note: str | None = Field(None, max_length=5000)


class SalvaParagrafo(ParagrafoIn):
    versione: int


class Versione(BaseModel):
    versione: int


class Argomento(BaseModel):
    lavorazione: str = Field(min_length=3, max_length=4000)


class NuovoDisciplinare(BaseModel):
    titolo: str = Field(min_length=1, max_length=255)
    oggetto: str | None = Field(None, max_length=1000)
    computo_tipo: str
    computo_id: str


class RigaIn(BaseModel):
    paragrafo_id: str
    capitolo: str = Field("", max_length=1000)


class SalvaDisciplinare(BaseModel):
    versione: int
    titolo: str = Field(min_length=1, max_length=255)
    oggetto: str | None = Field(None, max_length=1000)
    righe: list[RigaIn] = Field(max_length=1000)


# --------------------------------------------------------------------------- archivio dei testi


def _pulite(voci: Voci) -> Voci:
    return list(dict.fromkeys(t[:300] for v in voci if (t := " ".join(v.split()))))


def _paragrafo(p: ParagrafoDisciplinare, testo: bool = False) -> dict[str, Any]:
    r = {k: getattr(p, k) for k in ("id", "titolo", "norme", "capitoli", "codici", "parole", "ordine", "stato", "versione", "versione_approvata", "approvato_da", "origine", "note", "creato_da")}
    r |= {"approvato_il": p.approvato_il.isoformat() if p.approvato_il else None, "modificato_il": p.updated_at.isoformat() if p.updated_at else None}
    return r | ({"testo": p.testo} if testo else {})


async def _leggi(id_: str) -> ParagrafoDisciplinare:
    p = await db().get(P, id_)
    if p is None or p.ente_id != ente_id() or p.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Paragrafo non trovato")
    return p


def _versione(p_id: str, versione: int, titolo: str, testo: str, norme: Voci) -> VersioneParagrafo:
    return V(paragrafo_id=p_id, versione=versione, titolo=titolo, testo=testo, norme=norme, salvato_da=utente().username, salvato_il=_adesso())


async def _crea(m: ParagrafoIn, origine: str, nota: str | None = None) -> ParagrafoDisciplinare:
    p = P(ente_id=ente_id(), titolo=m.titolo.strip(), testo=m.testo.strip(), norme=_pulite(m.norme or D.norme_citate(m.testo.replace("*", ""))), capitoli=_pulite(m.capitoli), codici=_pulite(m.codici),
          parole=_pulite(m.parole), ordine=m.ordine, stato=BOZZA_TESTO, versione=1, origine=origine, note=nota or m.note, creato_da=utente().username)  # fmt: skip
    db().add(p)
    await db().flush()
    db().add(_versione(p.id, 1, p.titolo, p.testo, p.norme))
    audit(db(), utente(), "contab_disc_paragrafi", p.id, "CREATO", {"titolo": p.titolo, "origine": origine})
    return p


async def _tutti() -> list[ParagrafoDisciplinare]:
    return list((await db().scalars(select(P).where(P.ente_id == ente_id(), P.eliminato_il.is_(None)).order_by(P.ordine, P.titolo))).all())


@bp.get("/paragrafi")
@richiede_voce(SCHEDA, "mostra")
async def paragrafi():
    return {"paragrafi": [_paragrafo(p) for p in await _tutti()], "modello": risorse().llm is not None}


@bp.post("/paragrafi")
@richiede_voce(SCHEDA, "usa")
async def nuovo_paragrafo():
    p = await _crea(corpo(ParagrafoIn), "scritto")
    await db().commit()
    await db().refresh(p)
    return _paragrafo(p, True), HTTPStatus.CREATED


@bp.get("/paragrafi/<paragrafo_id>")
@richiede_voce(SCHEDA, "mostra")
async def leggi_paragrafo(paragrafo_id: str):
    p = await _leggi(paragrafo_id)
    versioni = (await db().scalars(select(V).where(V.paragrafo_id == p.id).order_by(V.versione.desc()))).all()
    return {**_paragrafo(p, True), "stato_norme": await D.stato_norme(db(), ente_id(), p.norme or []), "versioni": [
        {"versione": v.versione, "titolo": v.titolo, "testo": v.testo, "norme": v.norme, "salvato_da": v.salvato_da, "salvato_il": v.salvato_il.isoformat(),
         "approvato_da": v.approvato_da, "approvato_il": v.approvato_il.isoformat() if v.approvato_il else None} for v in versioni]}  # fmt: skip


@bp.put("/paragrafi/<paragrafo_id>")
@richiede_voce(SCHEDA, "usa")
async def salva_paragrafo(paragrafo_id: str):
    """Un testo cambiato torna in bozza; quello approvato prima resta nei documenti finché non si approva il nuovo. Cambiare solo ciò che
    serve ad abbinarlo (capitoli, codici, parole, ordine, note) non tocca l'approvazione."""
    p, m = await _leggi(paragrafo_id), corpo(SalvaParagrafo)
    titolo, testo, norme = m.titolo.strip(), m.testo.strip(), _pulite(m.norme)
    cambiato = (titolo, testo, norme) != (p.titolo, p.testo, p.norme or [])
    nuova = m.versione + 1
    valori = {"titolo": titolo, "testo": testo, "norme": norme, "capitoli": _pulite(m.capitoli), "codici": _pulite(m.codici), "parole": _pulite(m.parole), "ordine": m.ordine,
              "note": m.note, "versione": nuova, "updated_at": func.now()}  # fmt: skip
    if cambiato:
        valori["stato"] = BOZZA_TESTO
    elif p.versione_approvata == m.versione:
        valori["versione_approvata"] = nuova  # lo stesso testo con un numero di versione nuovo
    r = await db().execute(update(P).where(P.id == p.id, P.versione == m.versione).values(**valori).execution_options(synchronize_session=False))
    if not r.rowcount:
        raise CD.conflitto("Il paragrafo")
    v = _versione(p.id, nuova, titolo, testo, norme)
    if "versione_approvata" in valori:
        v.approvato_da, v.approvato_il = p.approvato_da, p.approvato_il
    db().add(v)
    audit(db(), utente(), "contab_disc_paragrafi", p.id, "MODIFICATO", {"titolo": titolo, "versione": nuova, "testo_cambiato": cambiato})
    await db().commit()
    await db().refresh(p)
    return _paragrafo(p, True)


@bp.post("/paragrafi/<paragrafo_id>/approva")
@richiede_voce(SCHEDA, "usa")
async def approva(paragrafo_id: str):
    """Una persona approva il testo che ha letto: `versione` è quella che ha davanti."""
    p, m = await _leggi(paragrafo_id), corpo(Versione)
    if not p.testo.strip():
        raise ErroreApi(NON_VALIDO, "Il paragrafo non ha testo")
    chi, quando = utente().username, _adesso()
    r = await db().execute(update(P).where(P.id == p.id, P.versione == m.versione).values(
        stato=APPROVATO, versione_approvata=m.versione, approvato_da=chi, approvato_il=quando, updated_at=func.now()).execution_options(synchronize_session=False))  # fmt: skip
    if not r.rowcount:
        raise CD.conflitto("Il paragrafo")
    await db().execute(update(V).where(V.paragrafo_id == p.id, V.versione == m.versione).values(approvato_da=chi, approvato_il=quando))
    audit(db(), utente(), "contab_disc_paragrafi", p.id, "APPROVATO", {"titolo": p.titolo, "versione": m.versione})
    await db().commit()
    await db().refresh(p)
    return _paragrafo(p, True)


@bp.post("/paragrafi/<paragrafo_id>/ritira")
@richiede_voce(SCHEDA, "usa")
async def ritira(paragrafo_id: str):
    """Toglie l'approvazione: il paragrafo non entra più nei documenti. Le versioni restano."""
    p, m = await _leggi(paragrafo_id), corpo(Versione)
    r = await db().execute(update(P).where(P.id == p.id, P.versione == m.versione).values(
        stato=BOZZA_TESTO, versione_approvata=None, approvato_da=None, approvato_il=None, updated_at=func.now()).execution_options(synchronize_session=False))  # fmt: skip
    if not r.rowcount:
        raise CD.conflitto("Il paragrafo")
    audit(db(), utente(), "contab_disc_paragrafi", p.id, "RITIRATO", {"titolo": p.titolo})
    await db().commit()
    await db().refresh(p)
    return _paragrafo(p, True)


@bp.delete("/paragrafi/<paragrafo_id>")
@richiede_voce(SCHEDA, "usa")
async def elimina_paragrafo(paragrafo_id: str):
    p = await _leggi(paragrafo_id)
    p.eliminato_il = _adesso()
    audit(db(), utente(), "contab_disc_paragrafi", p.id, "ELIMINATO", {"titolo": p.titolo})
    await db().commit()
    return nessun_contenuto()


@bp.post("/paragrafi/importa")
@richiede_voce(SCHEDA, "usa")
async def importa():
    """Un documento Word (`file`: docx, doc, odt) diviso ai titoli. Senza `conferma` è un'anteprima; con `conferma=1` entrano in bozza le sezioni
    di `scelti` (posizioni da 0, JSON). Il titolo che contiene la sezione è proposto come capitolo."""
    contenuto, nome = CD.caricato((".docx", ".doc", ".odt"), "un documento Word")
    if not nome.lower().endswith(".docx"):
        try:
            contenuto = await risorse().documenti.converti(contenuto, nome, "docx")
        except DocumentiError as e:
            raise ErroreApi(HTTPStatus.BAD_GATEWAY, f"Il documento non si converte ({e}): salvalo in .docx e ricaricalo") from e
    try:
        sezioni = await asyncio.to_thread(W.leggi_word, contenuto)
    except W.WordNonValido as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e
    noti = {p.titolo.casefold() for p in await _tutti()}
    if request.form.get("conferma") != "1":
        return {"sezioni": [{"posizione": i, "titolo": s.titolo, "livello": s.livello, "capitolo": s.capitolo, "testo": s.testo, "norme": s.norme, "presente": s.titolo.casefold() in noti}
                            for i, s in enumerate(sezioni)]}  # fmt: skip
    try:
        scelti = json.loads(request.form.get("scelti") or "[]")
        scelte = [sezioni[i] for i in dict.fromkeys(scelti) if isinstance(i, int) and 0 <= i < len(sezioni)]
    except (ValueError, TypeError) as e:
        raise ErroreApi(NON_VALIDO, "Sezioni scelte non valide") from e
    if not scelte:
        raise ErroreApi(NON_VALIDO, "Scegli almeno una sezione")
    primo = max([p.ordine for p in await _tutti()] or [0]) + 10
    for i, s in enumerate(scelte):
        capitoli = [s.capitolo.split(" – ")[-1]] if s.capitolo else []
        await _crea(ParagrafoIn(titolo=s.titolo, testo=s.testo[:MAX_TESTO], norme=s.norme[:200], capitoli=capitoli, ordine=primo + 10 * i), "word", f"Da «{nome}»")
    await db().commit()
    return {"importati": len(scelte)}, HTTPStatus.CREATED


@bp.post("/paragrafi/esempi")
@richiede_voce(SCHEDA, "usa")
async def esempi():
    """Quattro testi generici scritti per AURA, in bozza e segnati «da verificare». Quelli già presenti non si ripetono."""
    noti = {p.titolo for p in await _tutti()}
    nuovi = [e for e in D.ESEMPI if e["titolo"] not in noti]
    for i, e in enumerate(nuovi):
        await _crea(ParagrafoIn(titolo=e["titolo"], testo=e["testo"], capitoli=e["capitoli"], parole=e["parole"], ordine=10 * (i + 1)), "esempio", "Testo di esempio di AURA: da verificare")
    await db().commit()
    return {"aggiunti": len(nuovi)}, HTTPStatus.CREATED


@bp.post("/paragrafi/proponi")
@richiede_voce(SCHEDA, "usa")
async def proponi():
    """Una bozza dal modello interno, per una lavorazione. Entra nell'archivio in bozza: nei documenti ci va solo se una persona la approva."""
    m, llm = corpo(Argomento), risorse().llm
    if llm is None:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "Il modello di intelligenza artificiale non è configurato: scrivi il testo a mano o importalo da un Word")
    await db().commit()  # il modello può metterci molto: niente transazione aperta
    schema = {"type": "object", "properties": {"titolo": {"type": "string"}, "testo": {"type": "string"}, "parole": {"type": "array", "maxItems": 10, "items": {"type": "string"}}},
              "required": ["titolo", "testo", "parole"]}  # fmt: skip
    try:
        r = await asyncio.wait_for(llm.dati_json(testo_prompt("disciplinare_sistema"), testo_prompt("disciplinare_utente", lavorazione=m.lavorazione), schema, interattiva=True), TEMPO_MODELLO)
    except Exception as e:  # noqa: BLE001 - tempo scaduto, modello fermo o risposta non valida
        log.info("Paragrafo del disciplinare non proposto: %s", type(e).__name__)
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, "Il modello non ha risposto: riprova fra poco, o scrivi il testo a mano") from e
    testo = r.get("testo") if isinstance(r.get("testo"), str) else ""
    if not testo.strip():
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, "Il modello non ha scritto un testo: riprova con altre parole")
    parole = [x for x in r.get("parole") or [] if isinstance(x, str)] if isinstance(r.get("parole"), list) else []
    citate = D.norme_citate(testo)
    nota = "Bozza del modello interno: da leggere e correggere prima di approvarla." + (f" Contiene norme da controllare: {'; '.join(citate)[:300]}." if citate else "")
    p = await _crea(ParagrafoIn(titolo=(str(r.get("titolo") or "").strip() or m.lavorazione.strip())[:255], testo=testo[:20000], parole=parole[:10]), "modello", nota)
    await db().commit()
    await db().refresh(p)
    return _paragrafo(p, True), HTTPStatus.CREATED


# --------------------------------------------------------------------------- disciplinari


async def _riga(id_: str, scrivi: bool = False) -> Disciplinare:
    return await CD.riga(Disciplinare, id_, "Disciplinare", scrivi=scrivi)


def _breve(d: Disciplinare) -> dict[str, Any]:
    return {k: getattr(d, k) for k in ("id", "titolo", "oggetto", "contratto_id", "ordine_id", "computo_tipo", "computo_id", "versione", "creato_da")} | {
        "paragrafi": len((d.dati or {}).get("righe") or []), "modificato_il": d.updated_at.isoformat() if d.updated_at else None}  # fmt: skip


async def _montato(d: Disciplinare) -> dict[str, Any]:
    """Le righe del documento con lo stato di ogni testo, le voci del computo senza testo e le norme."""
    avvisi: list[str] = []
    try:
        doc, _, computo = await CD.computo(d.computo_tipo, d.computo_id)
    except ErroreApi as e:
        if e.stato != HTTPStatus.NOT_FOUND:
            raise
        doc, computo = DocumentoXpwe(), "tolto da AURA"
        avvisi.append("Il computo da cui è nato non c'è più: restano i paragrafi, ma non si sa quali voci coprono")
    elenco, tutti = D.articoli(doc), await _tutti()
    abbinati = {a.paragrafo_id: a for a in await asyncio.to_thread(D.abbina, elenco, tutti)}
    per_id = {p.id: p for p in tutti}
    righe = []
    for r in d.dati.get("righe") or []:
        p, a = per_id.get(r["paragrafo_id"]), abbinati.get(r["paragrafo_id"])
        if p is None:
            avvisi.append(f"«{r.get('titolo') or 'Un paragrafo'}» non è più nell'archivio: toglilo o scegline un altro")
        righe.append({"paragrafo_id": r["paragrafo_id"], "capitolo": r.get("capitolo") or "", "titolo": p.titolo if p else r.get("titolo"), "presente": p is not None,
                      "entra": bool(p and p.versione_approvata), "stato": p.stato if p else None, "modifiche_in_bozza": bool(p and p.versione_approvata and p.stato != APPROVATO),
                      "motivo": a.motivo if a else D.MOTIVI[D.A_MANO], "voci": [elenco[i].codice or elenco[i].descrizione[:40] for i in a.articoli] if a else []})  # fmt: skip
    presenti = {r["paragrafo_id"] for r in righe}
    mancano = D.senza_testo(elenco, list(abbinati.values()), presenti)
    testi = await _approvati([per_id[i] for i in presenti if i in per_id])
    norme = await D.stato_norme(db(), ente_id(), [n for r in righe if (v := testi.get(r["paragrafo_id"])) for n in v.norme or []])
    return {**_breve(d), "computo": computo, "righe": righe, "senza_testo": [a.json() for a in mancano], "norme": norme, "avvisi": avvisi, "articoli": len(elenco),
            "altri": [{"id": p.id, "titolo": p.titolo, "stato": p.stato} for p in tutti if p.id not in presenti]}  # fmt: skip


async def _approvati(elenco: list[ParagrafoDisciplinare]) -> dict[str, VersioneParagrafo]:
    """{paragrafo: la sua versione approvata}."""
    if not elenco:
        return {}
    versioni = (await db().scalars(select(V).where(V.paragrafo_id.in_([p.id for p in elenco])))).all()
    buone = {(p.id, p.versione_approvata) for p in elenco}
    return {v.paragrafo_id: v for v in versioni if (v.paragrafo_id, v.versione) in buone}


async def _proposte(d_tipo: str, d_id: str) -> list[dict[str, Any]]:
    doc, _, _ = await CD.computo(d_tipo, d_id)
    elenco, tutti = D.articoli(doc), await _tutti()
    titoli = {p.id: p.titolo for p in tutti}
    return [{"paragrafo_id": a.paragrafo_id, "capitolo": a.capitolo, "titolo": titoli[a.paragrafo_id]} for a in await asyncio.to_thread(D.abbina, elenco, tutti)]


@bp.get("")
@richiede_voce(SCHEDA, "mostra")
async def elenco_disciplinari():
    condizioni = CD.di_chi(Disciplinare, request.args.get("contratto_id", type=int), request.args.get("ordine_id"))
    return {"disciplinari": [_breve(d) for d in (await db().scalars(select(Disciplinare).where(*condizioni).order_by(Disciplinare.updated_at.desc()).limit(200))).all()]}


@bp.post("")
@richiede_voce(SCHEDA, "usa")
async def nuovo():
    m = corpo(NuovoDisciplinare)
    doc, x, _ = await CD.computo(m.computo_tipo, m.computo_id)
    if not doc.voci:
        raise ErroreApi(NON_VALIDO, "Il computo non ha ancora voci")
    d = Disciplinare(ente_id=ente_id(), contratto_id=x.contratto_id, ordine_id=x.ordine_id, titolo=m.titolo.strip(), oggetto=(m.oggetto or "").strip() or getattr(x, "oggetto", None),
                     computo_tipo=m.computo_tipo, computo_id=x.id, dati={"righe": await _proposte(m.computo_tipo, x.id), "tolti": []}, versione=1, creato_da=utente().username)  # fmt: skip
    db().add(d)
    await db().flush()
    audit(db(), utente(), "contab_disciplinari", d.id, "CREATO", {"titolo": d.titolo, "computo": x.id, "paragrafi": len(d.dati["righe"])})
    await db().commit()
    await db().refresh(d)
    return await _montato(d), HTTPStatus.CREATED


@bp.get("/<disciplinare_id>")
@richiede_voce(SCHEDA, "mostra")
async def leggi(disciplinare_id: str):
    return await _montato(await _riga(disciplinare_id))


async def _scrivi(d: Disciplinare, versione: int, valori: dict[str, Any], azione: str) -> dict[str, Any]:
    r = await db().execute(update(Disciplinare).where(Disciplinare.id == d.id, Disciplinare.versione == versione).values(
        **valori, versione=versione + 1, updated_at=func.now()).execution_options(synchronize_session=False))  # fmt: skip
    if not r.rowcount:
        raise CD.conflitto("Il disciplinare")
    audit(db(), utente(), "contab_disciplinari", d.id, azione, {"paragrafi": len(valori["dati"]["righe"])})
    await db().commit()
    await db().refresh(d)
    return await _montato(d)


@bp.put("/<disciplinare_id>")
@richiede_voce(SCHEDA, "usa")
async def salva(disciplinare_id: str):
    """L'elenco dei paragrafi nell'ordine scelto. Quelli tolti a mano non tornano con una nuova ricerca."""
    d, m = await _riga(disciplinare_id, True), corpo(SalvaDisciplinare)
    titoli = {p.id: p.titolo for p in await _tutti()} | {r["paragrafo_id"]: r.get("titolo") for r in d.dati.get("righe") or [] if r.get("titolo")}
    righe, visti = [], set()
    for r in m.righe:
        if r.paragrafo_id not in titoli:
            raise ErroreApi(NON_VALIDO, "Un paragrafo scelto non è nell'archivio")
        if r.paragrafo_id in visti:
            raise ErroreApi(NON_VALIDO, f"«{titoli[r.paragrafo_id]}» compare due volte")
        visti.add(r.paragrafo_id)
        righe.append({"paragrafo_id": r.paragrafo_id, "capitolo": r.capitolo.strip(), "titolo": titoli[r.paragrafo_id]})
    prima = {r["paragrafo_id"] for r in d.dati.get("righe") or []}
    tolti = [i for i in dict.fromkeys([*(d.dati.get("tolti") or []), *(prima - visti)]) if i not in visti]
    return await _scrivi(d, m.versione, {"titolo": m.titolo.strip(), "oggetto": (m.oggetto or "").strip() or None, "dati": {"righe": righe, "tolti": tolti}}, "MODIFICATO")


@bp.post("/<disciplinare_id>/ricerca")
@richiede_voce(SCHEDA, "usa")
async def ricerca(disciplinare_id: str):
    """Aggiunge i paragrafi che ora riguardano il computo e non c'erano (testi nuovi, voci cambiate). Quelli tolti a mano no."""
    d, m = await _riga(disciplinare_id, True), corpo(Versione)
    righe, tolti = list(d.dati.get("righe") or []), d.dati.get("tolti") or []
    presenti = {r["paragrafo_id"] for r in righe} | set(tolti)
    for nuova in await _proposte(d.computo_tipo, d.computo_id):
        if nuova["paragrafo_id"] not in presenti:
            ultimo = max((i for i, r in enumerate(righe) if r.get("capitolo") == nuova["capitolo"]), default=len(righe) - 1)
            righe.insert(ultimo + 1, nuova)
    return await _scrivi(d, m.versione, {"dati": {"righe": righe, "tolti": tolti}}, "AGGIORNATO")


@bp.delete("/<disciplinare_id>")
@richiede_voce(SCHEDA, "usa")
async def elimina(disciplinare_id: str):
    d = await _riga(disciplinare_id, True)
    d.eliminato_il = _adesso()
    audit(db(), utente(), "contab_disciplinari", d.id, "ELIMINATO", {"titolo": d.titolo})
    await db().commit()
    return nessun_contenuto()


@bp.get("/<disciplinare_id>/documento")
@richiede_voce(SCHEDA, "usa")
async def documento(disciplinare_id: str):
    """Il disciplinare sulla carta intestata, con le norme citate in fondo. Entrano solo i testi approvati, nella versione approvata."""
    d = await _riga(disciplinare_id)
    x = await _montato(d)
    tutti = {p.id: p for p in await _tutti()}
    testi = await _approvati([tutti[r["paragrafo_id"]] for r in x["righe"] if r["entra"]])
    capitoli: list[dict[str, Any]] = []
    for r in x["righe"]:
        v = testi.get(r["paragrafo_id"])
        if v is None:
            continue
        titolo = r["capitolo"] or D.SENZA_CAPITOLO
        if not capitoli or capitoli[-1]["titolo"] != titolo:
            capitoli.append({"titolo": titolo, "paragrafi": []})
        capitoli[-1]["paragrafi"].append({"titolo": v.titolo, "testo": v.testo, "voci": r["voci"]})
    if not capitoli:
        raise ErroreApi(NON_VALIDO, "Nessun paragrafo approvato: apri l'archivio dei testi, leggi quelli in bozza e approvali")
    dati = [("Oggetto", d.oggetto)] if d.oggetto else []
    if d.contratto_id:
        dati += [(k, str(v)) for k, v in await L.dati_testata(await L.ambito(d.contratto_id, d.ordine_id)) if k in ("Contratto", "Ordine di lavoro", "CIG", "CUP")]
    carta, fissi = await carta_intestata(db(), ente_id()), valori_carta(await CD.struttura(d.contratto_id))
    try:
        odt = await asyncio.to_thread(W.componi, carta, d.titolo, dati, capitoli, x["norme"], fissi)
    except OdtNonValido as e:
        raise ErroreApi(NON_VALIDO, f"Carta intestata non leggibile: {e}") from e
    return await CD.consegna(odt, d.titolo)
