"""BIM → Correzioni (31/12/2026): la coda `bim_correzioni`, con le stesse regole di bim.py (presa in carico con UPDATE condizionato,
battito, ripresa dopo un'interruzione, tentativi).

Due lavori: la lettura dei dati veri dall'IFC (poi si scarica l'Excel) e la scrittura dell'IFC corretto. La scrittura fa, nell'ordine:
file nuovo con il servizio `bim`, rilettura dei valori scritti, conversione, confronto con la versione di partenza. Se manca un valore
chiesto o cambia qualcosa di non chiesto la versione NON si crea e il motivo resta nella correzione. L'originale non si tocca mai."""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import tempfile
import uuid
from pathlib import Path

from sqlalchemy import func, or_, select, update

import bim_automazioni
from bim import SENZA_BATTITO, LavoriBim, LavoroPerso, _decomprimi
from common.bim import archivio as A
from common.bim import correzioni as K
from common.bim.cliente import LavoroRifiutato
from common.bim.modelli import ERRORE, IN_CODA, IN_CORSO, PRONTO, BimImpostazioni, BimModello, BimVersione, adesso
from common.bim.modelli_correzioni import DA_COMPILARE, FATTA, LETTURA, SCRITTURA, BimCorrezione
from common.models import AuditLog

log = logging.getLogger("worker.bim_correzioni")


class CodaSemplice(LavoriBim):
    """Una tabella con le colonne di _Coda ed `eliminato_il`, un lavoro per volta: `esegui_uno(id)` fa il lavoro."""

    classe: type

    async def esegui_uno(self, id_: str) -> None:
        raise NotImplementedError

    async def _verifica(self, id_: str) -> None:  # chiamata da LavoriBim._esegui
        await self.esegui_uno(id_)

    async def giro(self) -> int:
        await self._riprendi()
        if self._lavori or not (id_ := await self._prendi(self.classe)):
            return 0
        t = asyncio.create_task(self._esegui(self.classe, id_))
        self._lavori.add(t)
        t.add_done_callback(self._lavori.discard)
        return 1

    async def _riprendi(self) -> None:
        c = self.classe
        fermi = or_(c.battito_il.is_(None), c.battito_il < adesso() - SENZA_BATTITO)
        if not self._ripreso:  # riavvio nello stesso contenitore
            fermi = or_(fermi, c.worker.like(f"{self.nome.rsplit(':', 1)[0]}:%"))
        async with self.sessionmaker() as db:
            persi = await db.execute(update(c).where(c.stato == IN_CORSO, fermi, c.tentativi >= self.massimo_tentativi).values(
                stato=ERRORE, worker=None, errore="Interrotto più volte: il worker si ferma durante questo lavoro (memoria del server?)"))  # fmt: skip
            r = await db.execute(update(c).where(c.stato == IN_CORSO, fermi).values(
                stato=IN_CODA, worker=None, prossimo_il=None, errore="Ripreso dopo un'interruzione"))  # fmt: skip
            await db.commit()
        if r.rowcount or persi.rowcount:
            log.info("%s: %d lavori interrotti rimessi in coda, %d abbandonati", c.__tablename__, r.rowcount, persi.rowcount)
        self._ripreso = True

    async def _prendi(self, classe) -> str | None:
        async with self.sessionmaker() as db:
            for id_ in (await db.scalars(select(classe.id).where(classe.stato == IN_CODA, classe.eliminato_il.is_(None), or_(
                    classe.prossimo_il.is_(None), classe.prossimo_il <= adesso())).order_by(classe.creato_il).limit(20))).all():  # fmt: skip
                r = await db.execute(update(classe).where(classe.id == id_, classe.stato == IN_CODA).values(
                    stato=IN_CORSO, worker=self.nome, battito_il=adesso(), tentativi=classe.tentativi + 1, errore=None))  # fmt: skip
                await db.commit()
                if r.rowcount:
                    return id_
        return None


class LavoriCorrezioni(CodaSemplice):
    classe = BimCorrezione

    async def esegui_uno(self, id_: str) -> None:
        async with self.sessionmaker() as db:
            c = await db.get(BimCorrezione, id_)
            v = await db.scalar(select(BimVersione).join(BimModello, BimModello.id == BimVersione.modello_id).where(
                BimVersione.id == c.versione_id, BimVersione.ente_id == c.ente_id, BimModello.eliminato_il.is_(None)))  # fmt: skip
            base = await self._cartella(db, c.ente_id, True)
        if v is None:
            raise LavoroRifiutato("Il modello di questa correzione è stato eliminato")
        ifc = await self._file(base, v, A.ORIGINALE)
        if c.fase == LETTURA:
            await self._leggi(c, base, ifc)
        elif c.fase == SCRITTURA:
            await self._scrivi(c, v, base, ifc)
        else:  # non dovrebbe capitare: la riga torna com'era
            await self._aggiorna(BimCorrezione, id_, stato=PRONTO, worker=None)

    async def _leggi(self, c: BimCorrezione, base: Path, ifc: Path) -> None:
        elementi = await asyncio.to_thread(K.leggi_json, base, c.cartella, K.RICHIESTA)
        letto = await self.cliente.leggi_dati(ifc, [e["guid"] for e in elementi], K.proprieta_chieste(c.richiesta["colonne"]))
        await asyncio.to_thread(K.salva_json, base, c.cartella, K.LETTURA, letto)
        problemi = {k: len(letto.get(k) or []) for k in ("ripetuti", "mancanti")}
        await self._aggiorna(BimCorrezione, c.id, stato=PRONTO, worker=None, errore=None, fase=DA_COMPILARE, tentativi=0, esito={"lettura": problemi},
                             revisione=BimCorrezione.revisione + 1)  # fmt: skip

    async def _scrivi(self, c: BimCorrezione, v: BimVersione, base: Path, ifc: Path) -> None:
        righe = await asyncio.to_thread(K.leggi_json, base, c.cartella, c.riepilogo["file"])
        chieste = K.modifiche(righe, c.svuota)
        if not chieste:
            raise LavoroRifiutato("Non c'è nessuna modifica da scrivere")
        await self._ultima(v)
        with tempfile.TemporaryDirectory(prefix="bim-", dir=os.environ.get("ARCHIVI_TMP") or None) as t:
            t = Path(t)
            nuovo, uscita = t / "corretto.ifc", t / "nuovo"
            uscita.mkdir()
            scritto = await self.cliente.scrivi_dati(ifc, chieste, nuovo)
            proprieta = [list(x) for x in dict.fromkeys((p["pset"], p["nome"]) for m in chieste for p in m["proprieta"])]
            riletto: list[str] = []
            for i in range(0, max(1, len(proprieta)), 100):  # il servizio legge al massimo 200 proprietà per volta
                pezzo = proprieta[i : i + 100]
                in_pezzo = {tuple(p) for p in pezzo}
                letto = await self.cliente.leggi_dati(nuovo, [m["guid"] for m in chieste], pezzo)
                riletto += K.non_scritte(letto, [{**m, "attributi": m["attributi"] if i == 0 else {}, "proprieta": [
                    p for p in m["proprieta"] if (p["pset"], p["nome"]) in in_pezzo]} for m in chieste], pezzo)  # fmt: skip
            if riletto:
                raise LavoroRifiutato(f"Versione non creata: rileggendo il file scritto {len(riletto)} valori non sono quelli chiesti ({'; '.join(riletto[:3])})")
            esito = await self.cliente.converti(nuovo, uscita)
            prima = t / "prima.json"
            if (v.componenti or None) == (esito.get("componenti") or None):
                await asyncio.to_thread(_decomprimi, await self._file(base, v, A.INDICE), prima)
            else:  # l'indice di partenza è di un'altra versione della libreria: le sue differenze non sarebbero della correzione
                di_prima = t / "prima"
                di_prima.mkdir()
                await self.cliente.converti(ifc, di_prima)
                prima = di_prima / "indice.json"
            confronto = await self.cliente.confronta(prima, uscita / "indice.json")
            if altre := K.non_chieste(confronto, chieste):
                raise LavoroRifiutato(f"Versione non creata: nel modello corretto cambiano anche {len(altre)} cose non chieste ({'; '.join(altre[:3])}). Il file di partenza non è stato toccato")
            await self._pubblica(c, v, base, nuovo, uscita, esito, righe, {
                "scrittura": scritto, "confronto": {k: x for k, x in (confronto.get("riepilogo") or {}).items() if k != "avvisi"},
                "avvisi": (confronto.get("riepilogo") or {}).get("avvisi") or [], "valori": len(K.applicabili(righe, c.svuota))})  # fmt: skip

    async def _ultima(self, v: BimVersione, db=None) -> None:
        async def prova(s) -> None:
            ultimo = await s.scalar(select(func.max(BimVersione.numero)).where(BimVersione.modello_id == v.modello_id, BimVersione.stato != ERRORE))
            if (ultimo or 0) > v.numero:
                raise LavoroRifiutato(f"Versione non creata: intanto il modello è arrivato alla versione {ultimo} e la correzione è sulla {v.numero}. Va rifatta su quella nuova")

        if db is not None:
            return await prova(db)
        async with self.sessionmaker() as s:
            await prova(s)

    async def _pubblica(self, c: BimCorrezione, v: BimVersione, base: Path, ifc: Path, convertito: Path, esito: dict, righe: list, dettagli: dict) -> None:
        """La versione nuova, già convertita. File prima, riga dopo, tutto o niente."""
        # la cartella del modello è quella delle altre versioni, anche se intanto è cambiata la sede
        dove = f"{v.cartella.rsplit('/', 1)[0]}/.arrivo-{uuid.uuid4().hex}"
        try:
            sha, dimensione = await asyncio.to_thread(A.deposita, base, ifc, dove, 1 << 50)
            await asyncio.to_thread(A.salva_risultato, base, dove, convertito)
            async with self.sessionmaker() as db:
                # le numerazioni dell'ente si fanno una alla volta, come nell'API
                await db.execute(select(BimImpostazioni.ente_id).where(BimImpostazioni.ente_id == c.ente_id).with_for_update())
                riga = await db.scalar(select(BimCorrezione).where(BimCorrezione.id == c.id, BimCorrezione.worker == self.nome, BimCorrezione.stato == IN_CORSO,
                                                                  BimCorrezione.eliminato_il.is_(None)).with_for_update())  # fmt: skip
                m = await db.scalar(select(BimModello).where(BimModello.id == v.modello_id, BimModello.eliminato_il.is_(None)))
                if riga is None or m is None:
                    raise LavoroPerso
                await self._ultima(v, db)
                # una versione non convertita non ferma la correzione, ma il suo numero è preso
                numero = await db.scalar(select(func.max(BimVersione.numero)).where(BimVersione.modello_id == v.modello_id)) + 1
                definitiva = f"{v.cartella.rsplit('/', 1)[0]}/v{numero:02d}"
                nuova = BimVersione(id=str(uuid.uuid4()), ente_id=c.ente_id, modello_id=v.modello_id, numero=numero, nome_file=K.nome_corretto(v.nome_file), sha256=sha,
                                    dimensione=dimensione, schema_ifc=str(esito.get("schema") or "")[:30] or None, componenti=esito.get("componenti"),
                                    statistiche={**(esito.get("statistiche") or {}), "avvisi": esito.get("avvisi") or []}, cartella=definitiva, stato=PRONTO,
                                    nota=K.nota_versione(righe, c.svuota, v.numero, c.nota), nota_da=c.confermato_da, nota_il=adesso(), creato_da=c.confermato_da,
                                    creato_il=adesso(), convertito_il=adesso())  # fmt: skip
                db.add(nuova)
                m.aggiornato_il = adesso()
                riga.stato, riga.fase, riga.worker, riga.errore, riga.versione_nuova_id, riga.esito = PRONTO, FATTA, None, None, nuova.id, {**dettagli, "numero": numero}
                riga.revisione += 1
                db.add(AuditLog(ente_id=c.ente_id, entita="bim_versione", entita_id=nuova.id, azione="CREAZIONE", dettaglio={
                                "utente": c.confermato_da, "modello": m.titolo, "numero": numero, "correzione": c.id, "da_versione": v.numero}))  # fmt: skip
                await db.flush()
                await asyncio.to_thread(A.sposta, base, dove, definitiva)
                dove = definitiva
                await db.commit()
        except BaseException:
            await asyncio.shield(asyncio.to_thread(shutil.rmtree, A.dentro(base, dove), True))
            raise
        log.info("BIM: correzione %s, creata la versione %s", c.id, numero)
        await bim_automazioni.dopo_conversione(self.sessionmaker, nuova.id)

