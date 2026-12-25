"""Giro di aggiornamento dell'assistente specialistico: ogni notte (dopo SPECIALISTICA_ORA_NOTTURNA) e
con «Aggiorna ora» (POST /api/v1/specialistica/aggiorna). Lo esegue il **worker** (non
normattiva-sync): serve la coda per «Aggiorna ora», il giro dura a lungo (decine di minuti alla prima
indicizzazione) e usa anche servizi diversi da Normattiva (siti ufficiali, server di distribuzione,
modello di embedding). normattiva-sync resta il CronJob della libreria: tiene aggiornati, ogni notte,
anche gli articoli che questo giro ha messo in norme_articoli_versioni.

Per ogni ente con argomenti attivi, una riga di spec_aggiornamenti (origine notturno o manuale):

a) **testi**: per ogni fonte valida, testo vigente e passaggi (indicizza.py): stato vigente/abrogato
   da Normattiva ed EUR-Lex, nuovo indice solo se il testo è cambiato;
b) **novità**: i raccoglitori indicati negli elenchi (fonti_aggiornamento) con le parole chiave di
   tutti gli argomenti; ogni novità va negli argomenti di cui contiene le parole, come documento
   `notturno`, `da_verificare`, non confermato;
c) **archivio** (18/12/2026): copia leggibile degli atti nella cartella «normativa» di Amministrazione →
   Configurazione →
   Percorsi (archivio.py): file riscritti solo se il testo è cambiato, versioni superate in _storico;
d) **server di distribuzione**: legge indice.json e annota la versione disponibile (mai applicata).

Normativa regionale (11/12/2026): prima di tutto i **bandi** si riclassificano (scadenza passata →
`chiuso`; in arrivo con l'apertura raggiunta → `aperto`); i raccoglitori si chiamano anche per le
`fonti_aggiornamento` degli elenchi regionali e le loro novità vanno nell'elenco della regione
(`ambito = regionale`); i bandi FESR per gli enti pubblici entrano già confermati (e quelli già
noti si aggiornano); la vigenza letta da Demetra segna `abrogato` le fonti regionali abrogate.

Ogni errore (di una fonte, di un raccoglitore, del server) si registra nei dettagli e il giro
prosegue: esito OK senza errori, PARZIALE con errori, ERRORE se il giro si è fermato.
"""

from __future__ import annotations

import asyncio
import logging
import socket
from datetime import date, datetime, time, timedelta
from typing import Any

import httpx
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common import riservatezza
from common.specialistica import modelli as M
from common.specialistica import raccoglitori as R
from common.specialistica import server
from common.specialistica.indicizza import Indicizzatore, da_rileggere, fonti_da_indicizzare

log = logging.getLogger("common.specialistica.giro")

DURATA_MASSIMA = timedelta(hours=8)  # un giro IN_CORSO oltre questo tempo si è interrotto
# 20/12/2026: il giro scrive un «battito» ogni BATTITO (dettagli.battito, con la fase in corso); senza
# battito da BATTITO_MASSIMO il worker che lo eseguiva è stato fermato o ricostruito: il giro si chiude
# come interrotto e riparte una volta da solo (prima restava «in corso» per 8 ore e bloccava «Aggiorna ora»)
BATTITO = timedelta(seconds=10)  # 22/12/2026: ogni 10 secondi (prima 60), con l'avanzamento
BATTITO_MASSIMO = timedelta(minutes=15)
# passi del giro, nell'ordine, come si leggono in Archivi → Argomenti (dettagli.avanzamento)
PASSI = ("Scadenze dei bandi", "Testi delle norme", "Novità dai siti ufficiali", "Copia nell'archivio dei file",
         "Server di distribuzione")  # fmt: skip
REGIONALI = ("legge_regionale", "regolamento_regionale", "dgr")
MAX_ERRORI = 100


def _ora() -> datetime:
    return datetime.now().replace(microsecond=0)


def _giorno(v: str | None) -> date | None:
    try:
        return date.fromisoformat(v) if v else None
    except ValueError:
        return None


def esito_di(dettagli: dict) -> str:
    return "PARZIALE" if dettagli.get("errori") else "OK"


def identita_urn(urn: str | None) -> tuple | None:
    """Identità di un atto dalla URN, che non cambia tra «legge:1991;10» e «legge:1991-01-09;10»:
    (autorità, denominazione, anno, numero), o la data completa per gli atti senza numero."""
    if not urn:
        return None
    try:
        from common.normattiva import Urn

        u = Urn.parse(urn)
    except ValueError:
        return None
    return (u.autorita, u.denominazione, u.data[:4], u.numero) if u.numero else (u.autorita, u.denominazione, u.data, None)


async def gia_nell_elenco(db: AsyncSession, argomento_id: str, regione: str, urn: str | None,
                          celex: str | None) -> M.SpecFonte | None:  # fmt: skip
    """Fonte valida dello stesso elenco con lo stesso atto (stessa URN, anche scritta diversamente, o CELEX)."""
    q = select(M.SpecFonte).where(M.SpecFonte.argomento_id == argomento_id, M.SpecFonte.regione == regione,
                                  M.SpecFonte.valido_al.is_(None))  # fmt: skip
    if celex:
        if (f := await db.scalar(q.where(M.SpecFonte.celex == celex).limit(1))) is not None:
            return f
    identita = identita_urn(urn)
    if identita is None:
        return None
    for f in (await db.scalars(q.where(M.SpecFonte.urn.is_not(None)))).all():
        if identita_urn(f.urn) == identita:
            return f
    return None


async def accoda(db: AsyncSession, ente_id: str, origine: str, utente: str | None = None,
                 adesso: datetime | None = None) -> M.SpecAggiornamento:  # fmt: skip
    """Nuovo giro in coda (senza commit); se ce n'è già uno in coda o in corso, quello."""
    esistente = await db.scalar(select(M.SpecAggiornamento).where(
        M.SpecAggiornamento.ente_id == ente_id, M.SpecAggiornamento.stato.in_((M.IN_CODA, M.IN_CORSO))))  # fmt: skip
    if esistente is not None:
        return esistente
    riga = M.SpecAggiornamento(ente_id=ente_id, origine=origine, stato=M.IN_CODA, richiesto_da=utente,
                               created_at=adesso or _ora())  # fmt: skip
    db.add(riga)
    await db.flush()
    return riga


async def dovuti(sessionmaker: async_sessionmaker[AsyncSession], ora_notturna: int,
                 adesso: datetime | None = None) -> list[str]:  # fmt: skip
    """Giri da eseguire: quelli in coda e, passata l'ora notturna, uno notturno per ogni ente con
    argomenti attivi che oggi non l'ha ancora avuto (si accoda qui)."""
    adesso = adesso or _ora()
    async with sessionmaker() as db:
        soglia = datetime.combine(adesso.date(), time(max(0, min(23, ora_notturna)), 0))
        if adesso >= soglia:
            enti = (await db.scalars(select(M.SpecArgomento.ente_id).where(M.SpecArgomento.attivo.is_(True))
                                     .distinct())).all()  # fmt: skip
            for ente_id in enti:
                fatto = await db.scalar(select(M.SpecAggiornamento.id).where(
                    M.SpecAggiornamento.ente_id == ente_id, M.SpecAggiornamento.origine == M.NOTTURNO,
                    M.SpecAggiornamento.created_at >= soglia).limit(1))  # fmt: skip
                if fatto is None:
                    await accoda(db, ente_id, M.NOTTURNO, adesso=adesso)
        ids = list((await db.scalars(select(M.SpecAggiornamento.id).where(M.SpecAggiornamento.stato == M.IN_CODA)
                                     .order_by(M.SpecAggiornamento.created_at))).all())  # fmt: skip
        await db.commit()
        return ids


def _battito(r: M.SpecAggiornamento) -> datetime | None:
    testo = (r.dettagli or {}).get("battito")
    try:
        return datetime.fromisoformat(testo) if testo else r.inizio
    except (TypeError, ValueError):
        return r.inizio


async def chiudi_interrotti(sessionmaker: async_sessionmaker[AsyncSession], adesso: datetime | None = None,
                            in_corso_qui: set[str] | None = None) -> int:  # fmt: skip
    """Chiude come interrotti i giri IN_CORSO senza battito da BATTITO_MASSIMO (worker fermato o
    ricostruito) o iniziati da più di DURATA_MASSIMA, tranne quelli che questo worker sta eseguendo
    (`in_corso_qui`); ognuno riparte una volta, con un giro nuovo in coda («ripresa automatica»)."""
    adesso = adesso or _ora()
    in_corso_qui = in_corso_qui or set()
    async with sessionmaker() as db:
        righe = (await db.scalars(select(M.SpecAggiornamento).where(M.SpecAggiornamento.stato == M.IN_CORSO))).all()
        chiuse = []
        for r in righe:
            if r.id in in_corso_qui:
                continue
            battito = _battito(r)
            if not ((r.inizio and r.inizio < adesso - DURATA_MASSIMA) or (battito and battito < adesso - BATTITO_MASSIMO)):
                continue
            r.stato, r.esito, r.fine = M.ERRORE, "ERRORE", adesso
            r.dettagli = {**(r.dettagli or {}), "errori": [*(r.dettagli or {}).get("errori", []),
                                                           "giro interrotto (worker fermato o ricostruito)"]}  # fmt: skip
            chiuse.append(r)
        await db.flush()
        for r in chiuse:
            if (r.dettagli or {}).get("ripresa_di"):
                continue  # già una ripresa: non si riprova all'infinito
            nuovo = await accoda(db, r.ente_id, r.origine, "ripresa automatica", adesso=adesso)
            if nuovo.stato == M.IN_CODA and not nuovo.dettagli:
                nuovo.dettagli = {"ripresa_di": r.id}
        await db.commit()
        return len(chiuse)


async def prendi(sessionmaker: async_sessionmaker[AsyncSession], giro_id: str, worker: str | None = None) -> bool:
    async with sessionmaker() as db:
        q = select(M.SpecAggiornamento).where(M.SpecAggiornamento.id == giro_id, M.SpecAggiornamento.stato == M.IN_CODA)
        if db.bind.dialect.name != "sqlite":
            q = q.with_for_update(skip_locked=True)
        riga = await db.scalar(q)
        if riga is None:
            return False
        riga.stato, riga.inizio, riga.worker = M.IN_CORSO, _ora(), worker or socket.gethostname()
        riga.dettagli = {"argomenti": {}, "raccoglitori": {}, "server": None, "errori": []}
        await db.commit()
        return True


class Giro:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], normattiva, settings, *,
                 http: httpx.AsyncClient | None = None, embedding=None, raccoglitori: dict | None = None,
                 oggi: date | None = None):  # fmt: skip
        self.sessionmaker = sessionmaker
        self.normattiva = normattiva
        self.settings = settings
        self.http = http
        self.embedding = embedding
        self.raccoglitori = raccoglitori
        self.oggi = oggi
        self._giro_id: str | None = None
        self._fase = "avvio"
        self._avanzamento: dict[str, Any] = {}

    def fase(self, testo: str) -> None:
        """Fase in corso, scritta con il prossimo battito (dettagli.fase), visibile in Archivi → Argomenti."""
        self._fase = testo[:200]

    def passo(self, numero: int, totale: int | None = None) -> None:
        """Comincia il passo [numero] di PASSI (da 1), con quante voci ha se si sa."""
        self._avanzamento = {"passo": numero, "passi": len(PASSI), "nome": PASSI[numero - 1], "fatti": 0,
                             "totale": totale, "dettaglio": None, "inizio_passo": _ora().isoformat()}  # fmt: skip

    def avanza(self, dettaglio: str | None = None, *, fatti: int | None = None, totale: int | None = None, **conti: int) -> None:
        """Voci già lavorate nel passo e che cosa si sta facendo adesso; [conti]: aggiornate, invariate, errori, novita."""
        a = self._avanzamento
        if dettaglio is not None:
            a["dettaglio"] = dettaglio[:200]
        if fatti is not None:
            a["fatti"] = fatti
        if totale is not None:
            a["totale"] = totale
        if conti:
            a["conti"] = {**a.get("conti", {}), **conti}

    async def _scrivi_battito(self) -> None:
        async with self.sessionmaker() as db:
            riga = await db.get(M.SpecAggiornamento, self._giro_id)
            if riga is not None and riga.stato == M.IN_CORSO:
                riga.dettagli = {**{k: v for k, v in (riga.dettagli or {}).items() if k in ("ripresa_di",)},
                                 "fase": self._fase, "avanzamento": dict(self._avanzamento),
                                 "battito": _ora().isoformat()}  # fmt: skip
                await db.commit()

    async def _battiti(self) -> None:
        """Ogni BATTITO scrive fase e ora nel giro: se il worker muore, i battiti si fermano."""
        while True:
            try:
                await self._scrivi_battito()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - un battito perso non ferma il giro
                log.warning("Battito del giro %s non scritto", self._giro_id, exc_info=True)
            await asyncio.sleep(BATTITO.total_seconds())

    def _attivi(self) -> set[str] | None:
        testo = getattr(self.settings, "specialistica_raccoglitori", "") or ""
        scelti = {x.strip() for x in testo.split(",") if x.strip()}
        return scelti or None

    async def esegui(self, giro_id: str) -> str:
        """Esegue un giro già preso in carico; l'esito."""
        async with self.sessionmaker() as db:
            riga = await db.get(M.SpecAggiornamento, giro_id)
            ente_id = riga.ente_id
            ripresa_di = (riga.dettagli or {}).get("ripresa_di")
        dettagli: dict[str, Any] = {"argomenti": {}, "raccoglitori": {}, "server": None, "bandi": None,
                                    "archivio": None, "errori": []}  # fmt: skip
        if ripresa_di:
            dettagli["ripresa_di"] = ripresa_di
        self._giro_id = giro_id
        battiti = asyncio.create_task(self._battiti())
        proprio = self.http is None
        # reindirizzamenti seguiti a mano da common/rete.py; nessun proxy
        http = self.http or httpx.AsyncClient(timeout=30, follow_redirects=False, verify=R.contesto_tls())
        stato = M.COMPLETATO
        try:
            with riservatezza.usa_contesto(ente_id=ente_id, contesto="assistente specialistico (giro)", lavoro=True):
                self.fase("bandi")
                self.passo(1)
                await self._bandi(ente_id, dettagli)
                await self._testi(ente_id, http, dettagli)
                self.passo(3)
                await self._novita(ente_id, http, dettagli)
                self.fase("archivio dei file")
                self.passo(4)
                await self._archivio(ente_id, http, dettagli)
                self.fase("server di distribuzione")
                self.passo(5)
                await self._server(ente_id, http, dettagli)
            esito = esito_di(dettagli)
        except asyncio.CancelledError:
            # worker fermato (riavvio, ricostruzione): il giro torna in coda e riparte al prossimo avvio
            battiti.cancel()
            await asyncio.gather(battiti, return_exceptions=True)
            await self._rimetti_in_coda(giro_id, dettagli)
            if proprio:
                await http.aclose()
            raise
        except Exception as e:  # noqa: BLE001 - il giro si chiude con l'errore
            log.exception("Giro dell'assistente specialistico %s interrotto", giro_id)
            dettagli["errori"].append(f"giro interrotto: {e or type(e).__name__}")
            esito, stato = "ERRORE", M.ERRORE
        finally:
            battiti.cancel()
            await asyncio.gather(battiti, return_exceptions=True)
            if proprio and not http.is_closed:
                await http.aclose()
        dettagli["errori"] = dettagli["errori"][:MAX_ERRORI]
        async with self.sessionmaker() as db:
            riga = await db.get(M.SpecAggiornamento, giro_id)
            if riga is not None:
                riga.stato, riga.esito, riga.fine, riga.dettagli = stato, esito, _ora(), dettagli
                await db.commit()
        log.info("Giro dell'assistente specialistico %s: %s", giro_id, esito)
        return esito

    async def _rimetti_in_coda(self, giro_id: str, dettagli: dict) -> None:
        """Giro interrotto dall'arresto del worker: torna IN_CODA (una volta sola, poi si chiude)."""
        try:
            async with self.sessionmaker() as db:
                riga = await db.get(M.SpecAggiornamento, giro_id)
                if riga is None or riga.stato != M.IN_CORSO:
                    return
                if (riga.dettagli or {}).get("ripreso"):
                    riga.stato, riga.esito, riga.fine = M.ERRORE, "ERRORE", _ora()
                    riga.dettagli = {**dettagli, "errori": [*dettagli.get("errori", []), "giro interrotto due volte"]}
                else:
                    riga.stato, riga.inizio, riga.worker = M.IN_CODA, None, None
                    riga.dettagli = {"ripreso": True, "fase": f"interrotto durante: {self._fase}"}
                await db.commit()
            log.warning("Giro dell'assistente specialistico %s interrotto dall'arresto del worker", giro_id)
        except Exception:  # noqa: BLE001 - all'arresto: ci pensa chiudi_interrotti
            log.warning("Giro %s non rimesso in coda", giro_id, exc_info=True)

    def _indicizzatore(self, http) -> Indicizzatore:
        return Indicizzatore(self.normattiva, http, self.embedding, oggi=self.oggi or date.today(),
                             max_articoli=getattr(self.settings, "specialistica_max_articoli", 600),
                             pausa=getattr(self.settings, "specialistica_pausa_secondi", 0.0))  # fmt: skip

    async def _bandi(self, ente_id: str, dettagli: dict) -> None:
        """Bandi scaduti → chiuso; in arrivo con l'apertura raggiunta → aperto."""
        oggi = self.oggi or date.today()
        chiusi = aperti = 0
        async with self.sessionmaker() as db:
            righe = (await db.scalars(select(M.SpecFonte).where(
                M.SpecFonte.ente_id == ente_id, M.SpecFonte.tipo == M.BANDO, M.SpecFonte.valido_al.is_(None),
                M.SpecFonte.stato_bando.in_((M.APERTO, M.IN_ARRIVO))))).all()  # fmt: skip
            for f in righe:
                if f.scadenza is not None and f.scadenza < oggi:
                    f.stato_bando = M.CHIUSO
                    chiusi += 1
                elif f.stato_bando == M.IN_ARRIVO and f.apertura is not None and f.apertura <= oggi:
                    f.stato_bando = M.APERTO
                    aperti += 1
                else:
                    continue
                f.modificato_da = "giro notturno"
            await db.commit()
        dettagli["bandi"] = {"chiusi": chiusi, "aperti": aperti}

    async def _testi(self, ente_id: str, http, dettagli: dict) -> None:
        indicizzatore = self._indicizzatore(http)
        giorni = getattr(self.settings, "specialistica_giorni_indirizzi", 7)
        async with self.sessionmaker() as db:
            argomenti = (await db.scalars(select(M.SpecArgomento).where(
                M.SpecArgomento.ente_id == ente_id, M.SpecArgomento.attivo.is_(True)).order_by(M.SpecArgomento.ordine))).all()  # fmt: skip
            # quante fonti in tutto, prima di cominciare: il contatore conta tutti gli argomenti insieme
            elenchi = {}
            for a in argomenti:
                tutte = await fonti_da_indicizzare(db, ente_id, a.id)
                da_fare = [f for f in tutte if da_rileggere(f, self.oggi or date.today(), giorni)]
                elenchi[a.id] = ([f.id for f in da_fare], len(tutte) - len(da_fare))
            nomi = [(a.id, a.codice, a.nome) for a in argomenti]
            await db.commit()  # da qui una transazione breve per fonte, mai aperta durante uno scarico (indicizza.libera)
            self.passo(2, sum(len(ids) for ids, _ in elenchi.values()))
            fatti = 0
            totali = {"aggiornate": 0, "invariate": 0, "errori": 0}
            for argomento_id, codice, nome in nomi:
                conti = {"fonti": 0, "aggiornate": 0, "invariate": 0, "errori": 0, "chiamate": 0}
                ids, conti["rimandate"] = elenchi[argomento_id]  # rimandate = lette di recente: tocca a un'altra notte
                for fonte_id in ids:
                    f = await db.get(M.SpecFonte, fonte_id, populate_existing=True)
                    fatti += 1
                    if f is None or f.valido_al is not None:
                        continue  # tolta dall'elenco nel frattempo
                    chiave = f.chiave
                    self.avanza(f"{nome}: {f.estremi or chiave}", fatti=fatti - 1, **totali)
                    conti["fonti"] += 1
                    self.fase(f"testi delle fonti: {nome} {conti['fonti']}/{len(ids)}")
                    try:
                        e = await indicizzatore.indicizza(db, f)
                        await db.commit()
                    except Exception as ex:  # noqa: BLE001 - una fonte non ferma il giro
                        await db.rollback()
                        log.exception("Fonte %s non indicizzata", chiave)
                        conti["errori"] += 1
                        totali["errori"] += 1
                        dettagli["errori"].append(f"{codice}/{chiave}: {ex or type(ex).__name__}")
                        continue
                    conti["chiamate"] += e.chiamate
                    if e.stato == "errore":
                        conti["errori"] += 1
                        totali["errori"] += 1
                        dettagli["errori"].append(f"{codice}/{chiave}: {e.messaggio}")
                    else:
                        esito = "aggiornate" if e.stato == "aggiornata" else "invariate"
                        conti[esito] += 1
                        totali[esito] += 1
                if conti["aggiornate"]:
                    if (a := await db.get(M.SpecArgomento, argomento_id, populate_existing=True)) is not None:
                        a.aggiornato_il = _ora()
                    await db.commit()
                dettagli["argomenti"][codice] = conti

    async def _novita(self, ente_id: str, http, dettagli: dict) -> None:
        registro = self.raccoglitori or R.registro()
        attivi = self._attivi()
        async with self.sessionmaker() as db:
            argomenti = (await db.scalars(select(M.SpecArgomento).where(
                M.SpecArgomento.ente_id == ente_id, M.SpecArgomento.attivo.is_(True)))).all()  # fmt: skip
            # raccoglitore -> {(argomento_id, regione): parole chiave}; regione '' = elenco nazionale
            richieste: dict[str, dict[tuple[str, str], list[str]]] = {}
            pagine: dict[str, list[str]] = {}  # raccoglitore -> pagine da sorvegliare
            subito: set[str] = set()  # pagine di cui almeno un elenco vuole gli atti già presenti
            # raccoglitore -> pagina -> elenchi che la sorvegliano, con le parole chiave della voce che
            # la indica (le novità dei portali vanno solo lì; un elenco può avere più voci dei portali,
            # es. pagine di settore senza parole chiave e la Gazzetta Ufficiale con le parole chiave)
            per_pagina: dict[str, dict[str, dict[tuple[str, str], list[str]]]] = {}
            elenchi = [(a.id, M.NESSUNA_REGIONE, a.sorveglianza) for a in argomenti]
            regionali = (await db.scalars(select(M.SpecElencoRegionale).where(
                M.SpecElencoRegionale.ente_id == ente_id, M.SpecElencoRegionale.attivo.is_(True),
                M.SpecElencoRegionale.argomento_id.in_([a.id for a in argomenti] or [""])))).all()  # fmt: skip
            elenchi += [(r.argomento_id, r.regione, r.sorveglianza) for r in regionali]
            for argomento_id, regione, sorveglianza in elenchi:
                for s in sorveglianza or []:
                    nome = s.get("raccoglitore")
                    if nome in registro and (attivi is None or nome in attivi):
                        richieste.setdefault(nome, {})[(argomento_id, regione)] = list(s.get("parole_chiave") or [])
                        for pagina in s.get("pagine") or []:
                            if not s.get("solo_novita"):
                                subito.add(pagina)
                            if pagina not in pagine.setdefault(nome, []):
                                pagine[nome].append(pagina)
                            per_pagina.setdefault(nome, {}).setdefault(pagina, {})[(argomento_id, regione)] = \
                                list(s.get("parole_chiave") or [])
            if not richieste:
                return
            url_noti = set((await db.scalars(select(M.SpecFonte.url).where(
                M.SpecFonte.ente_id == ente_id, M.SpecFonte.url.is_not(None)))).all())  # fmt: skip
            url_regionali = set((await db.scalars(select(M.SpecFonte.url).where(
                M.SpecFonte.ente_id == ente_id, M.SpecFonte.url.is_not(None), M.SpecFonte.valido_al.is_(None),
                M.SpecFonte.regione != M.NESSUNA_REGIONE))).all())  # fmt: skip
            imp = await M.impostazioni(db, ente_id, crea=True)
            stati = dict(imp.raccoglitori or {})
            await db.commit()
        indicizzatore = self._indicizzatore(http)
        # avanzamento: una voce per ogni pagina da leggere, una per ogni raccoglitore che non ha pagine
        pesi = {nome: max(1, len(pagine.get(nome) or [])) for nome in richieste}
        self.avanza(totale=sum(pesi.values()))
        prima = trovate = 0
        for nome, per_elenco in sorted(richieste.items()):
            self.fase(f"novità: raccoglitore {nome}")
            self.avanza(nome.replace("_", " "), fatti=prima, novita=trovate)
            inizio, prima = prima, prima + pesi[nome]
            parole = sorted({p for ps in per_elenco.values() for p in ps})
            ctx = R.Contesto(http, parole, dict(stati.get(nome) or {}), url_noti, self.settings,
                             url_regionali=url_regionali, pagine=list(pagine.get(nome) or []),
                             pagine_solo_novita=set(pagine.get(nome) or []) - subito,
                             avanza=lambda i, testo, inizio=inizio: self.avanza(testo, fatti=inizio + i))  # fmt: skip
            voce = {"esito": "OK", "novita": 0, "errore": None}
            try:
                novita = await registro[nome](ctx)
            except R.RaccoglitoreSaltato as e:
                voce.update(esito="SALTATO", errore=str(e))
                dettagli["raccoglitori"][nome] = voce
                continue
            except Exception as e:  # noqa: BLE001 - best effort: si registra e si prosegue
                log.warning("Raccoglitore %s non riuscito: %r", nome, e)
                voce.update(esito="ERRORE", errore=(str(e) or type(e).__name__)[:500])
                dettagli["raccoglitori"][nome] = voce
                dettagli["errori"].append(f"raccoglitore {nome}: {voce['errore']}")
                continue
            stati[nome] = ctx.stato
            async with self.sessionmaker() as db:
                for i, n in enumerate(novita, 1):
                    self.fase(f"novità: raccoglitore {nome}, atto {i}/{len(novita)}")
                    self.avanza(f"{nome.replace('_', ' ')}: atto {i} di {len(novita)}, {n.estremi}")
                    elenchi_pagina = per_pagina.get(nome, {}).get(n.pagina) if n.pagina else None
                    for (argomento_id, regione), parole_arg in per_elenco.items():
                        if n.regione and regione and n.regione != regione:
                            continue  # novità di un'altra regione
                        if elenchi_pagina is not None:
                            if (argomento_id, regione) not in elenchi_pagina:
                                continue  # pagina sorvegliata da altri elenchi (portali)
                            parole_arg = elenchi_pagina[(argomento_id, regione)]
                        if n.tipo in REGIONALI and not regione:
                            continue  # leggi regionali e delibere solo negli elenchi regionali
                        # una novità già nota (es. bando da aggiornare) si aggiorna anche senza parole
                        corrisponde = not parole_arg or ctx.corrisponde_a(parole_arg, n)
                        if not corrisponde and n.url not in url_noti:
                            continue
                        destinazione = n.regione or regione
                        if n.pagina and regione and n.tipo not in REGIONALI:
                            destinazione = M.NESSUNA_REGIONE  # atto dello Stato o UE da una pagina regionale: elenco nazionale
                        esito = await self._aggiungi(db, ente_id, argomento_id, n, indicizzatore,
                                                     destinazione, solo_aggiorna=not corrisponde)  # fmt: skip
                        await db.commit()
                        if esito == "nuova":
                            voce["novita"] += 1
                            trovate += 1
                        elif esito == "aggiornata":
                            voce["aggiornate"] = voce.get("aggiornate", 0) + 1
                if ctx.vigenza:
                    voce["abrogate"] = await self._vigenza(db, ente_id, ctx.vigenza, nome)
                await db.commit()
            url_noti |= {n.url for n in novita}
            dettagli["raccoglitori"][nome] = voce
        async with self.sessionmaker() as db:
            imp = await M.impostazioni(db, ente_id, crea=True)
            imp.raccoglitori = stati
            await db.commit()

    async def _vigenza(self, db: AsyncSession, ente_id: str, vigenza: dict[str, dict], nome: str) -> int:
        """Le fonti regionali che il raccoglitore ha trovato abrogate diventano `abrogato`."""
        n = 0
        righe = (await db.scalars(select(M.SpecFonte).where(
            M.SpecFonte.ente_id == ente_id, M.SpecFonte.url.in_(list(vigenza)), M.SpecFonte.valido_al.is_(None)))).all()  # fmt: skip
        for f in righe:
            v = vigenza.get(f.url) or {}
            if v.get("stato") == M.ABROGATO and f.stato != M.ABROGATO:
                f.stato = M.ABROGATO
                f.sostituito_da = f.sostituito_da or v.get("sostituito_da")
                f.dettagli = {**(f.dettagli or {}), "vigenza": {"fonte": nome, "il": _ora().isoformat(),
                                                                "abrogata_da": v.get("sostituito_da")}}  # fmt: skip
                f.modificato_da = "giro notturno"
                n += 1
        return n

    async def _aggiungi(self, db: AsyncSession, ente_id: str, argomento_id: str, n: R.Novita,
                        indicizzatore: Indicizzatore, regione: str = M.NESSUNA_REGIONE,
                        solo_aggiorna: bool = False) -> str | None:  # fmt: skip
        """Aggiunge la novità all'elenco (nazionale o della regione) dell'argomento: «nuova»;
        «aggiornata» se è un bando notturno già presente (stato e scadenza); None se c'era già."""
        regione = regione or M.NESSUNA_REGIONE
        gia = await db.scalar(select(M.SpecFonte).where(
            M.SpecFonte.argomento_id == argomento_id, M.SpecFonte.regione == regione,
            or_(M.SpecFonte.url == n.url, M.SpecFonte.chiave == n.chiave)).limit(1))  # fmt: skip
        if gia is None and (n.urn or n.celex):
            gia = await gia_nell_elenco(db, argomento_id, regione, n.urn, n.celex)
        if gia is not None:
            if gia.bando and gia.origine == M.NOTTURNO and n.tipo == M.BANDO:
                nuovi = (_giorno(n.scadenza), _giorno(n.apertura), n.stato_bando, list(n.destinatari))
                if nuovi != (gia.scadenza, gia.apertura, gia.stato_bando, gia.destinatari or []):
                    gia.scadenza, gia.apertura, gia.stato_bando, gia.destinatari = nuovi
                    gia.modificato_da = "giro notturno"
                    return "aggiornata"
            return None
        if solo_aggiorna:
            return None
        if n.tipo == M.BANDO and n.stato_bando not in (M.APERTO, M.IN_ARRIVO):
            return None  # un bando chiuso non noto non serve
        confermata = bool(n.confermata)
        f = M.SpecFonte(ente_id=ente_id, argomento_id=argomento_id, categoria=n.categoria, chiave=n.chiave, tipo=n.tipo,
                        estremi=n.estremi[:500], titolo=n.titolo, url=n.url[:1000], data=n.data,
                        urn=n.urn, celex=n.celex,
                        fonte=n.fonte or {"corte_conti": "corteconti", "mit_pareri": "mit", "gse_regole_tecniche": "gse",
                                          "cassazione_ambiente": "cassazione"}.get(n.raccoglitore, "altra"),
                        stato=M.VIGENTE if confermata else M.DA_VERIFICARE,
                        etichette=[p.replace(" ", "_") for p in n.etichette][:10],
                        origine=M.NOTTURNO, confermata=confermata, raccoglitore=n.raccoglitore,
                        creato_da="giro notturno", regione=regione,
                        ambito=M.REGIONALE if regione else M.NAZIONALE)  # fmt: skip
        if n.tipo == M.BANDO:
            f.scadenza, f.apertura, f.destinatari = _giorno(n.scadenza), _giorno(n.apertura), list(n.destinatari)
            f.stato_bando, f.programma, f.dotazione = n.stato_bando, n.programma, n.dotazione
        db.add(f)
        await db.commit()
        fonte_id = f.id
        try:
            await indicizzatore.indicizza(db, f)  # per poterla valutare prima di confermarla
        except Exception as e:  # noqa: BLE001
            await db.rollback()  # la fonte è già salvata: resta in elenco con il suo errore
            if (f := await db.get(M.SpecFonte, fonte_id, populate_existing=True)) is not None:
                f.errore = str(e)[:2000]
        return "nuova"

    async def _archivio(self, ente_id: str, http, dettagli: dict) -> None:
        """Copia degli atti nella cartella dell'archivio (archivio.py); un errore non ferma il giro."""
        if not getattr(self.settings, "specialistica_archivio", True):
            return
        from common.specialistica.archivio import Archivio

        archivio = Archivio(http, oggi=self.oggi or date.today(),
                            scarica_originali=getattr(self.settings, "specialistica_archivio_originali", True),
                            fase=self.fase, avanza=self.avanza, indicizzatore=self._indicizzatore(http))  # fmt: skip
        async with self.sessionmaker() as db:
            try:
                esito = await archivio.aggiorna(db, ente_id)
                await db.commit()
            except Exception as e:  # noqa: BLE001 - es. cartella di rete non scrivibile
                await db.rollback()
                log.exception("Archivio della normativa non aggiornato")
                dettagli["errori"].append(f"archivio: {e or type(e).__name__}")
                return
        dettagli["archivio"] = {k: v for k, v in esito.items() if k != "errori_dettaglio"}
        dettagli["errori"] += [f"archivio {x}" for x in esito.get("errori_dettaglio") or []]

    async def _server(self, ente_id: str, http, dettagli: dict) -> None:
        async with self.sessionmaker() as db:
            imp = await M.impostazioni(db, ente_id)
            if imp is None or not imp.server_url:
                return
            await db.commit()  # nessuna transazione aperta mentre si aspetta il server
            async with httpx.AsyncClient(timeout=server.TIMEOUT) as client:  # server dell'ente: senza SSRF
                stato = await server.controlla(self.http or client, imp)
            await db.commit()
        dettagli["server"] = stato
        if stato.get("errore"):
            dettagli["errori"].append(f"server di distribuzione: {stato['errore']}")

