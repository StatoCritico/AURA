"""I passi del controllo nel worker: lettura del file, dati e conti (senza modello), norme e checklist (common/verifica.py, la stessa verifica
di «I miei atti» e «Controllo atti»), premesse contro dispositivo (modello, come proposta)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import undefer

from common import archivio, letture, registro_ia, riservatezza
from common.controllo_firma import controlli as C
from common.controllo_firma import dati
from common.controllo_firma.esito import (
    CON_RILIEVI, DA_CORREGGERE, DA_VALUTARE, NON_APPLICABILE, NON_FATTO, SUPERATO, controllo, ordina, rilievo,
)  # fmt: skip
from common.controllo_firma.modelli import COMPLETATO, ERRORE, IN_CODA, ControlloFirma
from common.llm import LlmError, testo_prompt
from common.models import Checklist, Ente
from common.testi_documenti import pagina_di
from common.verifica import EsitoRiferimento, RisultatoAnalisi, analizza

log = logging.getLogger("common.controllo_firma")

MAX_TENTATIVI = 3
MAX_PARTE = 12_000  # caratteri di premesse e dispositivo dati al modello


class Contrasto(BaseModel):
    frase_premesse: str
    frase_dispositivo: str
    motivo: str


class Contrasti(BaseModel):
    contraddizioni: list[Contrasto] = Field(description="Vuoto se non ce ne sono")


async def passo(c: letture.Contesto, ident: str) -> int | None:
    async with c.sessionmaker() as db:
        r = await db.scalar(select(ControlloFirma).where(ControlloFirma.id == ident).options(undefer(ControlloFirma.testo), undefer(ControlloFirma.sezioni)))
        if r is None or r.stato != IN_CODA:
            return None
        r.toccato_il, r.tentativi = letture.ora(), r.tentativi + 1
        ente = await db.get(Ente, r.ente_id)
        await db.flush()
        db.expunge_all()
        await db.commit()
    if r.tentativi > MAX_TENTATIVI:  # il worker si è fermato più volte sullo stesso passo
        await _scrivi(c, ident, stato=ERRORE, errore="Il controllo non è riuscito: riprova più tardi")
        return None
    try:
        with riservatezza.usa_contesto(ente_id=r.ente_id, contesto="controllo_firma", lavoro=True, livello=riservatezza.INTERNO), \
                registro_ia.contesto_ia(oggetto="controllo_firma", oggetto_id=ident, utente_id=r.utente_id):  # fmt: skip
            if r.passo == 0:
                testo, sezioni, avviso = r.testo, r.sezioni, None
                if testo is None:
                    contenuto = await asyncio.to_thread(archivio.leggi, c.settings.archivio_dir, r.file_percorso)
                    testo, sezioni, avviso = await letture.leggi(c, contenuto, r.file_nome, ente)
                nuovi = {"testo": testo, "sezioni": sezioni, "errore": avviso}
                fatti, trovati = [], []
            else:
                nuovi = {}
                fatti, trovati = await (_dati, _norme, _premesse)[r.passo - 1](c, r)
    except letture.LetturaNonRiuscita as e:
        if e.temporaneo and r.tentativi < MAX_TENTATIVI:
            return 30 * r.tentativi
        await _scrivi(c, ident, stato=ERRORE, errore=str(e)[:1000])
        return None
    except archivio.FileNonInArchivio:
        await _scrivi(c, ident, stato=ERRORE, errore="Il file caricato non è più disponibile")
        return None
    except Exception as e:  # noqa: BLE001 - si ritenta; poi il controllo resta «non fatto» e lo si dice
        log.exception("Controllo %s, passo %d non riuscito", ident, r.passo)
        if r.tentativi < MAX_TENTATIVI:
            return 30 * r.tentativi
        if r.passo == 0:
            await _scrivi(c, ident, stato=ERRORE, errore=str(e)[:1000])
            return None
        nuovi, trovati = {}, []
        fatti = [controllo(k, NON_FATTO, "Errore durante il controllo") for k in PASSI[r.passo]]
    ultimo = r.passo == 3
    if ultimo:
        nuovi |= {"stato": COMPLETATO, "completato_il": letture.ora()}
    if not await _scrivi(c, ident, controlli=r.controlli + fatti, rilievi=ordina(r.rilievi + trovati), passo=r.passo + 1, tentativi=0, **nuovi):
        return None
    return None if ultimo else 0


PASSI = {1: ("codici", "importi", "nomi", "date", "conti", "vuoti", "allegati"), 2: ("norme", "checklist", "dati_personali"), 3: ("premesse",)}


async def _scrivi(c: letture.Contesto, ident: str, **valori) -> bool:
    async with c.sessionmaker() as db:
        r = await db.get(ControlloFirma, ident)
        if r is None or r.stato != IN_CODA:
            return False
        for k, v in valori.items():
            setattr(r, k, v)
        await db.commit()
        return True


async def _dati(c: letture.Contesto, r: ControlloFirma):
    async with c.sessionmaker() as db:
        contratto = await dati.del_contratto(db, r.ente_id, r.contratto_id)
        file = await dati.file_del_contratto(db, r.ente_id, r.contratto_id) if contratto else []
    dichiarati = r.richiesta.get("allegati") or []
    atto = C.Atto(r.testo or "", r.sezioni, contratto, [*file, *dichiarati] or None, r.richiesta.get("mancanze") or [])
    fatti, trovati = [], []
    for f in C.DETERMINISTICI:
        x, y = f(atto)
        fatti.append(x)
        trovati += y
    return fatti, trovati


async def _norme(c: letture.Contesto, r: ControlloFirma):
    async with c.sessionmaker() as db:
        schede = [s for s in [await db.get(Checklist, i) for i in r.richiesta.get("checklist") or []] if s is not None]
        ra = await analizza(db, c.normattiva, c.llm, r.testo or "", r.data_riferimento, schede, c.settings, ente_id=r.ente_id)
    return da_analisi(ra, r.testo or "", r.sezioni, bool(schede), c.llm is not None)


def da_analisi(ra: RisultatoAnalisi, testo: str, sezioni: list[dict] | None, con_schede: bool, con_modello: bool) -> tuple[list[dict], list[dict]]:
    """Gli esiti di common/verifica.py come controlli e rilievi."""
    trovati: list[dict[str, Any]] = []

    def aggiungi(codice: str, gravita: str, titolo: str, dettaglio: str, dove: tuple[int, int] | None) -> None:
        trovati.append(rilievo(codice, gravita, titolo, dettaglio[:1000], dove, testo=testo, pagina=pagina_di(sezioni, dove[0]) if dove else None))

    titoli = {EsitoRiferimento.ABROGATO: "Norma abrogata", EsitoRiferimento.NON_TROVATO: "Norma non trovata",
              EsitoRiferimento.PARTIZIONE_INESISTENTE: "Articolo, comma o lettera inesistente"}  # fmt: skip
    non_verificate = 0
    for v in ra.riferimenti:
        dove = tuple(v["occorrenze"][0]) if v.get("occorrenze") else None
        if v["esito"] in titoli:
            aggiungi("norme", DA_CORREGGERE, titoli[v["esito"]], f"{v['testo']}: {'; '.join(v['avvisi'])}", dove)
        elif v["esito"] != EsitoRiferimento.VIGENTE:
            non_verificate += 1
        coerenza = v.get("coerenza") or {}
        if coerenza.get("esito") == "NON_CONFORME":
            aggiungi("norme", DA_VALUTARE, "Norma forse non pertinente", f"{v['testo']}: {coerenza.get('motivazione') or ''}", dove)
    norme = [x for x in trovati if x["controllo"] == "norme"]
    fatti = [controllo("norme", NON_FATTO if non_verificate else CON_RILIEVI if norme else SUPERATO if ra.riferimenti else NON_APPLICABILE,
                       f"{non_verificate} norme non verificate: Normattiva non ha risposto" if non_verificate
                       else f"Norme controllate: {len(ra.riferimenti)}" if ra.riferimenti else "L'atto non cita norme")]  # fmt: skip

    falliti = 0
    for v in ra.checklist:
        if v["esito"] == "ERRORE":
            falliti += 1
        elif v["esito"] in ("NON_CONFORME", "DUBBIO"):
            t = letture.trova_frase(testo, sezioni, v.get("evidenza"))
            aggiungi("checklist", DA_CORREGGERE if v["esito"] == "NON_CONFORME" and v.get("obbligatorio") else DA_VALUTARE, v["titolo"],
                     " ".join(x for x in (v.get("motivazione"), v.get("suggerimento")) if x), (t.inizio, t.fine) if t else None)  # fmt: skip
    if not con_schede:
        fatti.append(controllo("checklist", NON_FATTO, "Nessuna checklist per questo tipo di atto"))
    elif not con_modello or falliti:
        fatti.append(controllo("checklist", NON_FATTO, f"{falliti} punti non valutati" if falliti else "Modello di IA non disponibile"))
    else:
        fatti.append(controllo("checklist", CON_RILIEVI if any(x["controllo"] == "checklist" for x in trovati) else SUPERATO, f"Punti valutati: {len(ra.checklist)}"))

    for v in ra.dati_personali:
        aggiungi("dati_personali", DA_CORREGGERE if v["priorita"] == "ALTA" else DA_VALUTARE, "Dato personale da non pubblicare",
                 f"{v['categoria'].replace('_', ' ').capitalize()}: {v.get('motivo') or 'valuta se oscurarlo nella copia da pubblicare'}", (v["inizio"], v["fine"]))  # fmt: skip
    valutati = ra.dati_personali_stato == "VALUTATI"
    fatti.append(controllo("dati_personali", CON_RILIEVI if ra.dati_personali else SUPERATO if valutati else NON_FATTO,
                           "" if valutati else ra.dati_personali_errore or "Rilevamento non attivo"))  # fmt: skip
    return fatti, trovati


async def _premesse(c: letture.Contesto, r: ControlloFirma):
    parti = C.dividi(r.testo or "")
    if parti is None:
        return [controllo("premesse", NON_APPLICABILE, "L'atto non ha un dispositivo (DETERMINA, DELIBERA, DISPONE...)")], []
    if c.llm is None:
        return [controllo("premesse", NON_FATTO, "Modello di IA non disponibile")], []
    premesse, dispositivo = parti
    try:
        risposta = await letture.chiedi(c.llm, testo_prompt("controllofirma_sistema"), testo_prompt(
            "controllofirma_utente", premesse=premesse[-MAX_PARTE:], dispositivo=dispositivo[:MAX_PARTE]), Contrasti)  # fmt: skip
    except LlmError as e:
        return [controllo("premesse", NON_FATTO, f"Il modello non ha risposto: {e}"[:300])], []
    trovati = []
    for x in risposta.contraddizioni[:10]:
        a, b = letture.trova_frase(premesse, None, x.frase_premesse), letture.trova_frase(r.testo, r.sezioni, x.frase_dispositivo)
        if a is None or b is None:
            continue  # il modello ha citato una frase che non c'è
        trovati.append(rilievo("premesse", DA_VALUTARE, "Premesse e dispositivo forse in contrasto", f"Premesse: «{a.frase}». {x.motivo}"[:1000],
                               (b.inizio, b.fine), testo=r.testo, pagina=b.pagina))  # fmt: skip
    letto = len(premesse) <= MAX_PARTE and len(dispositivo) <= MAX_PARTE
    if not letto:
        return [controllo("premesse", NON_FATTO, "Atto lungo: il modello ne ha letto solo una parte")], trovati
    return [controllo("premesse", CON_RILIEVI if trovati else SUPERATO, "Proposta del modello: da rileggere")], trovati


async def fermi(db, limite) -> list[str]:
    q = select(ControlloFirma.id).where(ControlloFirma.stato == IN_CODA, (ControlloFirma.toccato_il.is_(None)) | (ControlloFirma.toccato_il < limite))
    return list((await db.scalars(q)).all())
