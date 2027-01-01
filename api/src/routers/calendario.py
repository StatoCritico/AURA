"""Scadenze nel calendario (.ics). Tutto sotto /api/v1/calendario (common/calendario.py, progettazione/aura_esecuzione.md).

    GET /                  categorie con il permesso dell'utente e quante scadenze hanno nel periodo
    GET /scadenze.ics      il file con le categorie scelte (categorie=a,b), il periodo (dal, al), i promemoria (promemoria=7,1)

Tutte e due: `miei=1` per i soli contratti dell'utente (contratti e lavori in corso). Solo uno scaricamento, mai un indirizzo pubblico.
Il file porta i dati fuori da AURA: ogni categoria chiede «Usa» sulla sua scheda, come le altre esportazioni; con «Mostra» si vede che c'è."""

from __future__ import annotations

import logging
from datetime import date, timedelta
from http import HTTPStatus
from typing import Any

from flask import Blueprint, request
from sqlalchemy.exc import SQLAlchemyError

from auth.gruppi import richiede_voce
from common import calendario as C
from common import gruppi as G
from common import posta
from common.models import Ruolo
from deps import audit, db, db_dati_ente, ente, ente_id, utente
from web import ErroreApi, allegato

log = logging.getLogger("atti_api.calendario")
bp = Blueprint("calendario", __name__, url_prefix="/api/v1/calendario")
MASSIMO_ANNI = 5
PROMEMORIA = (0, 1, 3, 7, 15, 30, 60, 90)
NON_VALIDO = HTTPStatus.UNPROCESSABLE_ENTITY


class Scelta:
    """Chi chiede, il periodo e i permessi, letti una volta sola."""

    def __init__(self, voci: dict[str, str] | None, dal: date, al: date, solo: frozenset[str] | None, indirizzo: str | None):
        self.voci, self.dal, self.al, self.solo, self.indirizzo = voci, dal, al, solo, indirizzo
        self.oggi = date.today()
        self.entro = (al - self.oggi).days

    def usa(self, chiave: str) -> bool:
        return self.voci is None or G.basta(self.voci.get(chiave), G.USA)

    def vede(self, chiave: str) -> bool:
        return self.voci is None or G.basta(self.voci.get(chiave), G.MOSTRA)


def _registri() -> set[str]:
    from common.manutenzione import stato as S

    return {t.scheda for t in S.con_scadenza()}


def _schede(categoria: str) -> set[str]:
    """Le schede su cui serve «Usa»: ne basta una, poi ogni riga segue la sua."""
    return {"contratti": {"contratti.contratti"}, "verbali": {"procedimento.esecuzione"}, "affitti": {"affitti.scadenze"},
            "antincendio": {"prevenzione_incendi.scadenze", "prevenzione_incendi.adeguamento", "prevenzione_incendi.riferimenti"},
            "fatture": {"contabilita.fatture"}, **{k: {v} for k, v in C.DALLO_SCADENZARIO.items()}}.get(categoria) or _registri()  # fmt: skip


def _giorno(nome: str, predefinito: date) -> date:
    v = request.args.get(nome)
    if not v:
        return predefinito
    try:
        return date.fromisoformat(v)
    except ValueError as e:
        raise ErroreApi(NON_VALIDO, f"{nome}: data non valida (AAAA-MM-GG)") from e


async def _scelta() -> Scelta:
    from routers.procedimento import _permessi

    dal = _giorno("dal", date.today())
    al = _giorno("al", dal + timedelta(days=365))
    if al < dal:
        raise ErroreApi(NON_VALIDO, "La fine del periodo è prima dell'inizio")
    if (al - dal).days > 366 * MASSIMO_ANNI:
        raise ErroreApi(NON_VALIDO, f"Al massimo {MASSIMO_ANNI} anni")
    voci = None if Ruolo.ADMIN in (utente().ruoli or []) else (await G.voci_utente(db(), utente()))[1]
    solo = None
    if request.args.get("miei") == "1":
        from common import atti_aura as aa

        # chi vede tutti i contratti può essere anche RUP: «i miei» sono quelli della sua e-mail
        p = await _permessi()
        solo = p.contratti or frozenset(await aa.contratti_del_rup(db_dati_ente(), utente().email))
    return Scelta(voci, dal, al, solo, await posta.indirizzo_app(db(), ente()))


async def _eventi(categoria: str, s: Scelta) -> list[C.Evento]:
    dbn = db_dati_ente()
    if dbn is None or not any(s.usa(x) for x in _schede(categoria)):
        return []
    if categoria == "contratti":
        eventi = await C.contratti(dbn, s.indirizzo, s.solo)
    elif categoria == "verbali":
        eventi = await C.verbali(db(), dbn, ente_id(), s.indirizzo, s.solo)
    elif categoria in C.DALLO_SCADENZARIO:
        eventi = await C.dallo_scadenzario(db(), dbn, ente_id(), categoria, s.entro, s.indirizzo, s.solo)
    elif categoria == "affitti":
        from common.affitti import analisi as A

        righe = A.scadenze(await A.leggi(dbn), s.entro)
        eventi = C.affitti([r for r in righe if s.usa(f"affitti.{r['scheda']}")], s.indirizzo)
    elif categoria == "antincendio":
        from common.prevenzione_incendi import attivita as PA
        from common.prevenzione_incendi import sgsa
        from common.prevenzione_incendi.strategia import ScadenzaLegge

        attivita = await PA.scadenze(dbn, s.entro) if s.usa("prevenzione_incendi.scadenze") else []
        strutture = await sgsa.scadenze_strutture(dbn, s.entro, s.oggi) if s.usa("prevenzione_incendi.adeguamento") else []
        legge = sgsa.prossime_scadenze_legge(await sgsa.valide(dbn, ScadenzaLegge), s.oggi, s.al) if s.usa("prevenzione_incendi.riferimenti") else []
        eventi = C.antincendio(attivita, strutture, legge, s.indirizzo)
    elif categoria == "manutenzione":
        from common.manutenzione import stato as S

        eventi = C.manutenzione(await S.elenco(dbn, {x for x in _registri() if s.usa(x)}, s.entro), s.indirizzo)
    else:
        from routers.contabilita_fatture import _aperte

        eventi = C.fatture(await _aperte(), s.indirizzo)
    return C.nel_periodo(eventi, s.dal, s.al)


@bp.get("")
@richiede_voce("home", G.MOSTRA)
async def categorie():
    """Che cosa si può mettere nel file. Una categoria che l'utente non vede non compare."""
    s = await _scelta()
    uscita: list[dict[str, Any]] = []
    for codice, (nome, descrizione) in C.CATEGORIE.items():
        if db_dati_ente() is None or not any(s.vede(x) for x in _schede(codice)):
            continue
        riga = {"codice": codice, "nome": nome, "descrizione": descrizione, "scaricabile": any(s.usa(x) for x in _schede(codice)), "eventi": None, "errore": None}
        if riga["scaricabile"]:
            try:
                riga["eventi"] = len(await _eventi(codice, s))
            except SQLAlchemyError:
                log.exception("Calendario, scadenze di %s non lette", codice)
                riga["errore"] = "Non riesco a leggere queste scadenze: avvisa l'amministratore"
        uscita.append(riga)
    return {"categorie": uscita, "dal": s.dal.isoformat(), "al": s.al.isoformat(), "promemoria": list(PROMEMORIA), "con_collegamenti": s.indirizzo is not None}


@bp.get("/scadenze.ics")
@richiede_voce("home", G.MOSTRA)
async def scarica():
    scelte = [x for x in dict.fromkeys((request.args.get("categorie") or "").split(",")) if x]
    if not scelte or (ignote := [x for x in scelte if x not in C.CATEGORIE]):
        raise ErroreApi(NON_VALIDO, f"Categoria sconosciuta: {', '.join(ignote)}" if scelte else "Scegli almeno una categoria")
    try:
        promemoria = [int(x) for x in (request.args.get("promemoria") or "").split(",") if x]
    except ValueError as e:
        raise ErroreApi(NON_VALIDO, "Promemoria: giorni separati da virgole") from e
    if set(promemoria) - set(PROMEMORIA):
        raise ErroreApi(NON_VALIDO, f"Promemoria: {', '.join(map(str, PROMEMORIA))} giorni prima")
    s = await _scelta()
    eventi: list[C.Evento] = []
    for x in scelte:
        if not any(s.usa(k) for k in _schede(x)):
            raise ErroreApi(HTTPStatus.FORBIDDEN, f"{C.CATEGORIE[x][0]}: per scaricare serve il permesso «Usa»")
        eventi += await _eventi(x, s)
    if not eventi:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Nessuna scadenza nel periodo scelto")
    audit(db(), utente(), "calendario", ente_id(), "SCARICATO", {"categorie": scelte, "eventi": len(eventi), "dal": s.dal.isoformat(), "al": s.al.isoformat()})
    await db().commit()
    return allegato(C.ics(eventi, f"{ente_id()}.aura", promemoria), "text/calendar; charset=utf-8", "scadenze_aura.ics")
