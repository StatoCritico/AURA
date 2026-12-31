"""Il lavoro del worker: regole proposte da un documento, un pezzo per volta; documento controllato, una regola per volta."""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.orm import undefer

from common import archivio, letture, registro_ia, riservatezza
from common.linee_guida import word
from common.linee_guida.modelli import (
    BOZZA, COMPLETATA, ERRORE, IN_CODA, IN_LETTURA, NON_CONFORME, LineaGuida, Revisione,
)  # fmt: skip
from common.linee_guida.regole import (
    MAX_REGOLE, PEZZO_REGOLE, REGOLE_PER_PEZZO, Controllo, RegoleProposte, da_proposte, esito,
)  # fmt: skip
from common.llm import LlmError, testo_prompt
from common.models import Ente

log = logging.getLogger("common.linee_guida")

MAX_TENTATIVI = 3


def _contesto(riga, oggetto: str, utente_id: str | None):
    r = riservatezza.usa_contesto(ente_id=riga.ente_id, contesto="linee_guida", lavoro=True, livello=riservatezza.INTERNO)
    return r, registro_ia.contesto_ia(oggetto=oggetto, oggetto_id=riga.id, utente_id=utente_id)


async def _apri(c: letture.Contesto, modello, ident: str, stato: str):
    """La riga se c'è lavoro, con il testo; il tentativo si conta prima di cominciare."""
    async with c.sessionmaker() as db:
        riga = await db.scalar(select(modello).where(modello.id == ident).options(undefer(modello.testo), undefer(modello.sezioni)))
        if riga is None or riga.stato != stato:
            return None, None
        riga.toccata_il, riga.tentativi = letture.ora(), riga.tentativi + 1
        ente = await db.get(Ente, riga.ente_id)
        await db.flush()
        db.expunge_all()
        await db.commit()
    if riga.tentativi > MAX_TENTATIVI + 1:  # il worker si è fermato più volte sullo stesso passo
        await _scrivi(c, riga, stato, stato=ERRORE, errore="Il lavoro non è riuscito: riprova più tardi")
        return None, None
    return riga, ente


async def _scrivi(c: letture.Contesto, riga, atteso: str, **valori) -> bool:
    """Scrive l'esito del passo, se nel frattempo nessuno ha annullato o eliminato."""
    async with c.sessionmaker() as db:
        r = await db.get(type(riga), riga.id)
        if r is None or r.stato != atteso:
            return False
        for k, v in valori.items():
            setattr(r, k, v)
        await db.commit()
        return True


async def _testo(c: letture.Contesto, riga, ente, stato: str) -> int | None:
    """Legge il file. None: letto (o no, e il lavoro è chiuso); n: riprovare."""
    try:
        contenuto = await asyncio.to_thread(archivio.leggi, c.settings.archivio_dir, riga.file_percorso)
        testo, sezioni, avviso = await letture.leggi(c, contenuto, riga.file_nome, ente)
    except letture.LetturaNonRiuscita as e:
        if e.temporaneo and riga.tentativi < MAX_TENTATIVI:
            await _scrivi(c, riga, stato, errore=str(e)[:1000])
            return 30 * riga.tentativi
        await _scrivi(c, riga, stato, errore=str(e)[:1000], stato=ERRORE)
        return None
    except archivio.FileNonInArchivio:
        await _scrivi(c, riga, stato, errore="Il file caricato non è più disponibile", stato=ERRORE)
        return None
    except Exception:  # noqa: BLE001
        log.exception("Documento %s non letto", riga.id)
        await _scrivi(c, riga, stato, errore="Il documento non si è potuto leggere", stato=ERRORE)
        return None
    altri = {"pezzi_totali": len(letture.pezzi(testo, None, PEZZO_REGOLE))} if isinstance(riga, LineaGuida) else {}
    await _scrivi(c, riga, stato, testo=testo, sezioni=sezioni, errore=avviso, tentativi=0, **altri)
    return 0


async def passo_regole(c: letture.Contesto, ident: str) -> int | None:
    """Un pezzo del documento di partenza → regole proposte."""
    riga, ente = await _apri(c, LineaGuida, ident, IN_LETTURA)
    if riga is None:
        return None
    if not riga.testo:
        return await _testo(c, riga, ente, IN_LETTURA)
    tratti = letture.pezzi(riga.testo, None, PEZZO_REGOLE)
    if riga.pezzi_fatti >= len(tratti) or len(riga.regole) >= MAX_REGOLE:
        await _scrivi(c, riga, IN_LETTURA, stato=BOZZA, tentativi=0)
        return None
    a, b = tratti[riga.pezzi_fatti]
    r, i = _contesto(riga, "linea_guida", riga.creata_da)
    try:
        if c.llm is None:
            raise LlmError("Modello di IA non disponibile")
        with r, i:
            proposte = await letture.chiedi(c.llm, testo_prompt("linee_sistema"), testo_prompt(
                "linee_regole", parte=f"parte {riga.pezzi_fatti + 1} di {len(tratti)}", massimo=str(REGOLE_PER_PEZZO), testo=riga.testo[a:b]), RegoleProposte)  # fmt: skip
    except Exception as e:  # noqa: BLE001 - modello fermo o uscita non consentita: si ritenta, poi lo si dice
        log.warning("Passo di %s non riuscito: %s", riga.id, e)
        if riga.tentativi < MAX_TENTATIVI and c.llm is not None:
            return 30 * riga.tentativi
        await _scrivi(c, riga, IN_LETTURA, stato=ERRORE, errore=f"Regole non proposte: {e}"[:1000])
        return None
    regole = riga.regole + da_proposte(proposte.regole, riga.testo, riga.sezioni, riga.regole)
    finito = riga.pezzi_fatti + 1 >= len(tratti) or len(regole) >= MAX_REGOLE
    await _scrivi(c, riga, IN_LETTURA, regole=regole, pezzi_fatti=riga.pezzi_fatti + 1, tentativi=0, stato=BOZZA if finito else IN_LETTURA)
    return None if finito else 0


async def passo_revisione(c: letture.Contesto, ident: str) -> int | None:
    """Una regola sul documento."""
    riga, ente = await _apri(c, Revisione, ident, IN_CODA)
    if riga is None:
        return None
    if not riga.testo:
        return await _testo(c, riga, ente, IN_CODA)
    n = next((i for i, e in enumerate(riga.esiti) if e["stato"] == "da_fare"), None)
    if n is None:
        await _chiudi(c, riga)
        return None
    regola = riga.esiti[n]["regola"]
    parte, completo = letture.brani(riga.testo, riga.sezioni, f"{regola['tema']} {regola['posizione']} {regola['inaccettabile']}")
    r, i = _contesto(riga, "linea_guida_revisione", riga.utente_id)
    try:
        if c.llm is None:
            raise LlmError("Modello di IA non disponibile")
        with r, i:
            risposta = await letture.chiedi(c.llm, testo_prompt("linee_sistema"), testo_prompt(
                "linee_controllo", testo=parte, **{k: regola.get(k) or "non indicato" for k in ("tema", "posizione", "accettabile", "inaccettabile")}), Controllo)  # fmt: skip
        nuovo = esito(regola, risposta, riga.testo, riga.sezioni, completo)
    except Exception as e:  # noqa: BLE001 - modello fermo o uscita non consentita: si ritenta, poi lo si dice
        log.warning("Passo di %s non riuscito: %s", riga.id, e)
        if riga.tentativi < MAX_TENTATIVI and c.llm is not None:
            return 30 * riga.tentativi
        nuovo = {**riga.esiti[n], "stato": "errore", "motivo": f"Non controllata: {e}"[:500]}
    esiti = [nuovo if i == n else e for i, e in enumerate(riga.esiti)]
    ok = await _scrivi(c, riga, IN_CODA, esiti=esiti, tentativi=0, modello_llm=(getattr(c.llm, "modello", None) or "")[:100] or None)
    return 0 if ok else None


async def _chiudi(c: letture.Contesto, riga: Revisione) -> None:
    """Finite le regole: per un .docx si prova subito dove andrebbero le proposte, così a video si sa prima di scaricarlo."""
    esiti = riga.esiti
    if riga.file_nome.lower().endswith(".docx"):
        try:
            contenuto = await asyncio.to_thread(archivio.leggi, c.settings.archivio_dir, riga.file_percorso)
            _, dove = await asyncio.to_thread(word.con_proposte, contenuto, proposte(esiti))
            esiti = [{**e, "nel_word": dove.get(e["regola"]["id"])} for e in esiti]
        except Exception:  # noqa: BLE001 - la copia Word è un di più: gli esiti restano
            log.exception("Proposte della revisione %s non collocate nel documento", riga.id)
    await _scrivi(c, riga, IN_CODA, stato=COMPLETATA, esiti=esiti, completata_il=letture.ora(), tentativi=0)


def proposte(esiti: list[dict]) -> list[word.Proposta]:
    """Le proposte per la copia Word: i punti non conformi e le clausole mancanti con un testo, se non scartati."""
    return [
        word.Proposta(e["regola"]["id"], e["frase"] or "", e["testo_proposto"], f"{e['regola']['tema']}: {e['motivo'] or 'da rivedere'}")
        for e in esiti
        if e["testo_proposto"] and not e["scartata"] and (e["esito"] == NON_CONFORME or not e["frase"])
    ]


async def fermi(db, limite) -> list[tuple[str, str]]:
    trovati = []
    for nome, modello, stato in (("linee", LineaGuida, IN_LETTURA), ("revisioni", Revisione, IN_CODA)):
        q = select(modello.id).where(modello.stato == stato, (modello.toccata_il.is_(None)) | (modello.toccata_il < limite))
        trovati += [(nome, i) for i in (await db.scalars(q)).all()]
    return trovati
