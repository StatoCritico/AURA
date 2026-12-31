"""Il lavoro del worker sulle tabelle: un documento letto o una cella riempita per volta. Lo stato è nel database: dopo un arresto si riprende
dalla prima cella non fatta. Mai una transazione aperta mentre il modello risponde."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import undefer

from common import archivio, letture, registro_ia, riservatezza
from common.llm import LlmError, testo_prompt
from common.models import Ente, TestoDocumento
from common.tabelle_estrazione.modelli import (
    ANNULLATA, COMPLETATA, DA_LEGGERE, ERRORE, FATTA, IN_CODA, IN_CORSO, LETTO, NON_LETTO, Cella, Riga, Tabella,
)  # fmt: skip
from common.tabelle_estrazione.valori import Risposta, istruzione, valuta

log = logging.getLogger("common.tabelle_estrazione")

MAX_TENTATIVI = 3
MINUTI_CELLA = 20  # oltre, la cella presa in carico è di un worker fermato


async def passo(c: letture.Contesto, tabella_id: str) -> int | None:
    """Un passo. None: finito (o annullato); 0: c'è altro da fare; n: riprovare fra n secondi."""
    async with c.sessionmaker() as db:
        tabella = await db.get(Tabella, tabella_id)
        if tabella is None or tabella.stato != IN_CODA:
            return None
        tabella.toccata_il = letture.ora()
        await _recupera(db, tabella_id)
        riga = await db.scalar(
            select(Riga).join(Cella, Cella.riga_id == Riga.id)
            .where(Riga.tabella_id == tabella_id, Riga.stato == DA_LEGGERE, Cella.stato == IN_CODA).order_by(Riga.posizione).limit(1))  # fmt: skip
        if riga is not None:
            ente = await db.get(Ente, tabella.ente_id)
            riga.tentativi += 1
            await db.flush()
            db.expunge_all()
            await db.commit()
            return await _leggi(c, riga, ente)
        q = select(Cella).join(Riga, Riga.id == Cella.riga_id).where(Cella.tabella_id == tabella_id, Cella.stato == IN_CODA).order_by(Riga.posizione, Cella.id)
        ordine = {col["id"]: i for i, col in enumerate(tabella.colonne)}
        prima = (await db.scalars(q.limit(1))).first()
        if prima is None:
            in_corso = await db.scalar(select(Cella.id).where(Cella.tabella_id == tabella_id, Cella.stato == IN_CORSO).limit(1))
            if in_corso is None:
                tabella.stato = COMPLETATA
            await db.commit()
            return None
        della_riga = (await db.scalars(select(Cella).where(Cella.riga_id == prima.riga_id, Cella.stato == IN_CODA))).all()
        cella_id = min(della_riga, key=lambda x: ordine.get(x.colonna_id, 99)).id
        q = select(Cella).where(Cella.id == cella_id, Cella.stato == IN_CODA)
        if db.bind.dialect.name != "sqlite":
            q = q.with_for_update(skip_locked=True)
        cella = await db.scalar(q)
        if cella is None:
            await db.commit()
            return 0
        colonna = next((x for x in tabella.colonne if x["id"] == cella.colonna_id), None)
        riga = await db.scalar(select(Riga).where(Riga.id == cella.riga_id).options(undefer(Riga.testo), undefer(Riga.sezioni)))
        if colonna is None:
            await db.delete(cella)
            await db.commit()
            return 0
        if riga.stato == NON_LETTO:
            cella.stato, cella.motivo = ERRORE, riga.errore
            await db.commit()
            return 0
        cella.stato, cella.avviata_il, cella.tentativi = IN_CORSO, letture.ora(), cella.tentativi + 1
        tentativo, testo, sezioni = cella.tentativi, riga.testo or "", riga.sezioni
        ente_id, utente_id = tabella.ente_id, tabella.utente_id
        await db.commit()
    valori, errore = None, None
    try:
        with riservatezza.usa_contesto(ente_id=ente_id, contesto="tabelle_estrazione", lavoro=True, livello=riservatezza.INTERNO), \
                registro_ia.contesto_ia(oggetto="tabella_estrazione", oggetto_id=tabella_id, utente_id=utente_id):  # fmt: skip
            valori = await rispondi(c.llm, colonna, testo, sezioni)
    except LlmError as e:
        errore = str(e)
    except Exception as e:  # noqa: BLE001 - una cella che non riesce non ferma le altre
        log.exception("Cella %s non riuscita", cella_id)
        errore = str(e) or type(e).__name__
    async with c.sessionmaker() as db:
        # se nel frattempo è stata annullata o rifatta, la risposta non serve più
        dove = (Cella.id == cella_id, Cella.stato == IN_CORSO, Cella.tentativi == tentativo)
        if errore is None:
            await db.execute(update(Cella).where(*dove).values(stato=FATTA, controllata=False, modello_llm=(c.llm.modello or "")[:100], **valori))
            attesa = 0
        else:
            ultimo = tentativo >= MAX_TENTATIVI or c.llm is None
            await db.execute(update(Cella).where(*dove).values(stato=ERRORE if ultimo else IN_CODA, motivo=errore[:500]))
            attesa = 0 if ultimo else 30 * tentativo
        await db.commit()
    return attesa


async def rispondi(llm, colonna: dict, testo: str, sezioni: list[dict] | None) -> dict:
    """La cella di una domanda su un documento."""
    if llm is None:
        raise LlmError("Modello di IA non disponibile")
    domanda = colonna["domanda"]
    parte, completo = letture.brani(testo, sezioni, f"{colonna['titolo']} {domanda} {' '.join(colonna.get('opzioni') or [])}")
    r = await letture.chiedi(llm, testo_prompt("tabelle_sistema"),
                             testo_prompt("tabelle_utente", domanda=domanda, istruzione=istruzione(colonna), testo=parte), Risposta)  # fmt: skip
    return valuta(colonna, r, testo, sezioni, completo)


async def _leggi(c: letture.Contesto, riga: Riga, ente) -> int:
    """Il testo del documento: dalla ricerca di AURA se viene da un contratto, altrimenti dal file caricato."""
    testo, sezioni, avviso, errore, temporaneo = "", None, None, None, False
    try:
        if riga.origine != "file":
            async with c.sessionmaker() as db:
                d = await db.scalar(select(TestoDocumento).where(TestoDocumento.id == riga.documento_id).options(undefer(TestoDocumento.testo)))
            if d is None or not (d.testo or "").strip():
                errore = (d and d.errore) or "Il testo del documento non è disponibile: AURA non l'ha ancora letto o è una scansione"
            else:
                testo, sezioni, avviso = letture.taglia(d.testo, d.sezioni)
        else:
            contenuto = await asyncio.to_thread(archivio.leggi, c.settings.archivio_dir, riga.file_percorso)
            testo, sezioni, avviso = await letture.leggi(c, contenuto, riga.nome, ente)
    except letture.LetturaNonRiuscita as e:
        errore, temporaneo = str(e), e.temporaneo
    except archivio.FileNonInArchivio:
        errore = "Il file caricato non è più disponibile"
    except Exception as e:  # noqa: BLE001
        log.exception("Documento %s non letto", riga.id)
        errore = str(e) or type(e).__name__
    riprova = errore is not None and temporaneo and riga.tentativi < MAX_TENTATIVI
    async with c.sessionmaker() as db:
        await db.execute(update(Riga).where(Riga.id == riga.id).values(
            stato=DA_LEGGERE if riprova else NON_LETTO if errore else LETTO, errore=(errore or avviso or "")[:1000] or None,
            testo=testo or None, sezioni=sezioni))  # fmt: skip
        await db.commit()
    return 30 * riga.tentativi if riprova else 0


async def _recupera(db, tabella_id: str) -> None:
    """Le celle rimaste a metà per un arresto del worker tornano in coda."""
    limite = letture.ora() - timedelta(minutes=MINUTI_CELLA)
    ferme = (Cella.tabella_id == tabella_id, Cella.stato == IN_CORSO, Cella.avviata_il < limite)
    await db.execute(update(Cella).where(*ferme, Cella.tentativi >= MAX_TENTATIVI).values(stato=ERRORE, motivo="Tempo massimo superato"))
    await db.execute(update(Cella).where(*ferme).values(stato=IN_CODA))


async def fermi(db, limite) -> list[str]:
    """Le tabelle con lavoro da fare che nessuno sta portando avanti."""
    return list((await db.scalars(select(Tabella.id).where(
        Tabella.stato == IN_CODA, (Tabella.toccata_il.is_(None)) | (Tabella.toccata_il < limite)))).all())  # fmt: skip


async def annulla(db, tabella: Tabella) -> None:
    await db.execute(update(Cella).where(Cella.tabella_id == tabella.id, Cella.stato.in_([IN_CODA, IN_CORSO])).values(stato=ANNULLATA))
    tabella.stato = ANNULLATA
