"""Incrocio della corrispondenza con il protocollo informatico (common/protocollo/maggioli.py). Sola lettura.

1. Ogni numero trovato nelle cartelle si cerca nel protocollo. La registrazione vale solo se concorda con il documento
   per data, corrispondente o oggetto: una lettera ricevuta può portare il numero del mittente, che nel protocollo
   dell'ente è tutt'altro. Se non concorda, la riga resta com'è, «da verificare», e la registrazione non si conserva.
2. Una volta al giorno si cercano le registrazioni di ogni operatore con partita IVA. Quelle che nell'oggetto hanno il
   CIG o il codice del contratto si collegano da sole; le altre si propongono e le collega l'utente.
"""

from __future__ import annotations

import logging
import re
from datetime import date, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.cifratura import ErroreCifratura, decifra
from common.corrispondenza import modelli as M
from common.corrispondenza.aggiorna import DatiContratto, completa, da_verificare, dati_contratti
from common.corrispondenza.riconosci import F_FILE, chiave_protocollo, norma
from common.models import Ente
from common.protocollo.maggioli import Collegamento, ErroreProtocollo, Protocollo, Registrazione

log = logging.getLogger("common.corrispondenza.registro")

MAX_LETTURE = 200  # numeri cercati per giro
MAX_ERRORI = 3  # errori di rete di fila: il giro si ferma e riprende al successivo
C, P = M.Corrispondenza, M.ProtocolloRegistrazione


def collegamento(imp: M.ProtocolloImpostazioni | None, chiave_cifratura: str) -> Collegamento | None:
    if imp is None or not imp.url:
        return None
    try:
        cid = decifra(imp.segreto_cifrato, chiave_cifratura, "Il CID del protocollo") if imp.segreto_cifrato else ""
    except ErroreCifratura as e:
        raise ErroreProtocollo(str(e), True) from e
    return Collegamento(imp.url, imp.utente or "", imp.ruolo or "", imp.codice_amministrazione or "", imp.codice_aoo or "", cid, imp.operazioni or {})


async def salva(db: AsyncSession, ente_id: str, r: Registrazione, operatore_id: int | None = None) -> M.ProtocolloRegistrazione:
    riga = await db.scalar(select(P).where(P.ente_id == ente_id, P.anno == r.anno, P.numero == r.numero))
    if riga is None:
        riga = P(ente_id=ente_id, anno=r.anno, numero=r.numero, completa=r.completa, riservato=False)
        db.add(riga)
    riga.id_documento = r.id_documento or riga.id_documento
    riga.data, riga.verso = r.data or riga.data, r.verso or riga.verso
    riga.operatore_id = operatore_id or riga.operatore_id
    if r.completa:
        riga.completa, riga.riservato = True, r.riservato
        riga.classifica = (r.classifica or "")[:255] or None
    if riga.riservato:  # di un documento riservato AURA tiene solo numero, data e verso
        riga.oggetto, riga.corrispondenti, riga.allegati = None, None, None
    else:
        riga.oggetto = r.oggetto or riga.oggetto
        riga.corrispondenti = r.corrispondenti or riga.corrispondenti
        if r.completa:
            riga.allegati = [a.come_dict() for a in r.allegati] or None
    riga.letto_il = M.adesso()
    await db.flush()
    return riga


def _parole(t: str | None) -> set[str]:
    return {p for p in re.findall(r"\w{4,}", norma(t)) if not p.isdigit()}


def concorda(c: M.Corrispondenza, r: Registrazione) -> bool:
    """La registrazione è davvero quella del documento: stessa data (± 1 giorno), stesso corrispondente o oggetto simile."""
    if r.data and c.data and c.precisione == "giorno" and c.fonte_data not in (None, F_FILE) and abs((r.data.date() - c.data).days) <= 1:
        return True
    if _parole(c.corrispondente) & _parole(" ".join(r.corrispondenti)):
        return True
    a, b = _parole(c.oggetto), _parole(r.oggetto)
    return bool(a and b) and len(a & b) / min(len(a), len(b)) >= 0.6


async def controlla_riga(db: AsyncSession, c: M.Corrispondenza, protocollo: Protocollo) -> str:
    """Cerca il numero della riga nel protocollo e ne registra l'esito."""
    r = await protocollo.leggi(c.anno, c.numero)
    c.controllato_il = M.adesso()
    c.registrazione_id = None
    if r is None:
        c.esito_protocollo = M.NON_TROVATO
    elif concorda(c, r):
        reg = await salva(db, c.ente_id, r)
        c.registrazione_id = reg.id
        completa(c, reg)
        return M.TROVATO
    else:
        c.esito_protocollo = M.DIVERSO
    c.da_verificare = da_verificare(c)
    return c.esito_protocollo


async def collega(db: AsyncSession, ente_id: str, contratto_id: str, reg: M.ProtocolloRegistrazione, utente: str | None = None) -> M.Corrispondenza:
    """Aggiunge la registrazione alla corrispondenza del contratto (o completa la riga che c'è già)."""
    chiave = chiave_protocollo(reg.anno, reg.numero)
    c = await db.scalar(select(C).where(C.ente_id == ente_id, C.contratto_id == contratto_id,
                                        or_(C.chiave == chiave, and_(C.anno == reg.anno, C.numero == reg.numero))).limit(1))  # fmt: skip
    if c is None:
        c = C(ente_id=ente_id, contratto_id=contratto_id, chiave=chiave, precisione="giorno", collegata=True, esclusa=False, email=False)
        db.add(c)
    c.registrazione_id, c.controllato_il, c.esclusa = reg.id, M.adesso(), False
    c.modificato_da = (utente or c.modificato_da or "")[:100] or None
    completa(c, reg)
    await db.flush()
    return c


def contratto_nell_oggetto(oggetto: str | None, contratti: dict[str, DatiContratto]) -> str | None:
    """Il contratto citato nell'oggetto con il CIG o il codice di AURA; None se nessuno o più d'uno."""
    t = re.sub(r"[\s.\-]", "", (oggetto or "").upper())
    parole = set(re.findall(r"[A-Z0-9]+", (oggetto or "").upper()))
    trovati = {i for i, d in contratti.items() if (d.cig and len(d.cig) == 10 and d.cig in t) or (d.codice and len(d.codice) >= 5 and d.codice.upper() in parole)}
    return trovati.pop() if len(trovati) == 1 else None


class Incrocio:
    def __init__(self, sessioni: async_sessionmaker[AsyncSession], sessioni_archivio: async_sessionmaker[AsyncSession] | None, chiave_cifratura: str,
                 *, ente_archivio: str = "", crea=Protocollo):  # fmt: skip
        self.sessioni = sessioni
        self.sessioni_archivio = sessioni_archivio or sessioni
        self.chiave = chiave_cifratura
        self.ente_archivio = (ente_archivio or "").strip()
        self.crea = crea

    async def giro(self, oggi: date | None = None) -> dict[str, int]:
        totale = {"letti": 0, "trovati": 0, "collegati": 0}
        async with self.sessioni() as db:
            enti = (await db.execute(select(Ente.id, Ente.codice).join(M.ProtocolloImpostazioni, M.ProtocolloImpostazioni.ente_id == Ente.id)
                                     .where(Ente.attivo.is_(True), M.ProtocolloImpostazioni.attivo.is_(True)))).all()  # fmt: skip
        for ente_id, codice in enti:
            if self.ente_archivio and codice != self.ente_archivio:
                continue
            for k, n in (await self.ente(ente_id, oggi or date.today())).items():
                totale[k] += n
        return totale

    async def ente(self, ente_id: str, oggi: date) -> dict[str, int]:
        esito = {"letti": 0, "trovati": 0, "collegati": 0}
        messaggio, errore = "", False
        async with self.sessioni() as db:
            imp = await M.impostazioni(db, ente_id)
            richiesto = imp.richiesto_il is not None
            imp.in_corso_dal, imp.richiesto_il = M.adesso(), None
            fatto_oggi = imp.operatori_il == oggi and not richiesto
            await db.commit()
        try:
            c = collegamento(imp, self.chiave)
            if c is None:
                raise ErroreProtocollo("Manca l'indirizzo del protocollo", True)
            protocollo = self.crea(c)
            await self._numeri(ente_id, protocollo, esito, richiesto)
            if not fatto_oggi:
                await self._operatori(ente_id, protocollo, esito)
            messaggio = f"{esito['letti']} numeri cercati, {esito['trovati']} trovati, {esito['collegati']} registrazioni collegate ai contratti"
        except ErroreProtocollo as e:
            messaggio, errore = str(e), True
        except Exception as e:  # noqa: BLE001 - il giro non deve restare «in corso»
            log.exception("Incrocio con il protocollo non riuscito")
            messaggio, errore = f"Errore interno ({type(e).__name__}): vedere il log del worker", True
        async with self.sessioni() as db:
            imp = await M.impostazioni(db, ente_id)
            imp.in_corso_dal, imp.ultimo_giro, imp.errore = None, M.adesso(), errore
            if esito["letti"] or not fatto_oggi or errore:
                imp.messaggio = messaggio
            if not errore and not fatto_oggi:
                imp.operatori_il = oggi
            await db.commit()
        return esito

    async def _numeri(self, ente_id: str, protocollo: Protocollo, esito: dict[str, int], tutti: bool) -> None:
        ieri, settimana = M.adesso() - timedelta(days=1), M.adesso() - timedelta(days=7)
        da_fare = [C.controllato_il.is_(None), and_(C.esito_protocollo == M.ERRORE, C.controllato_il < ieri),
                   and_(C.esito_protocollo == M.NON_TROVATO, C.controllato_il < settimana)]  # fmt: skip
        if tutti:
            da_fare.append(C.esito_protocollo.in_([M.ERRORE, M.NON_TROVATO]))
        async with self.sessioni() as db:
            ids = (await db.scalars(select(C.id).where(C.ente_id == ente_id, C.numero.is_not(None), C.anno.is_not(None), C.esclusa.is_(False),
                                                       C.registrazione_id.is_(None), or_(*da_fare))
                                    .order_by(C.controllato_il.is_not(None), C.id.desc()).limit(MAX_LETTURE))).all()  # fmt: skip
        di_fila = 0
        for i in ids:
            async with self.sessioni() as db:
                riga = await db.get(C, i)
                if riga is None:
                    continue
                try:
                    if await controlla_riga(db, riga, protocollo) == M.TROVATO:
                        esito["trovati"] += 1
                    di_fila = 0
                except ErroreProtocollo as e:
                    di_fila += 1
                    if not e.definitivo:
                        if di_fila >= MAX_ERRORI:
                            raise
                        continue
                    if di_fila >= MAX_ERRORI:  # accesso rifiutato o servizio diverso: inutile insistere
                        raise
                    riga.esito_protocollo, riga.controllato_il = M.ERRORE, M.adesso()
                esito["letti"] += 1
                await db.commit()

    async def _operatori(self, ente_id: str, protocollo: Protocollo, esito: dict[str, int]) -> None:
        async with self.sessioni_archivio() as dbn:
            contratti = await dati_contratti(dbn)
        per_operatore: dict[int, dict[str, DatiContratto]] = {}
        for i, d in contratti.items():
            if d.partita_iva and d.operatore_id:
                per_operatore.setdefault(d.operatore_id, {})[i] = d
        di_fila = 0
        for operatore_id, suoi in per_operatore.items():
            try:
                trovate = await protocollo.per_partita_iva(next(iter(suoi.values())).partita_iva)
                di_fila = 0
            except ErroreProtocollo:
                di_fila += 1
                if di_fila >= MAX_ERRORI:
                    raise
                continue
            async with self.sessioni() as db:
                for r in trovate:
                    reg = await salva(db, ente_id, r, operatore_id)
                    contratto_id = None if reg.riservato else contratto_nell_oggetto(reg.oggetto, suoi)
                    if contratto_id and not await db.scalar(select(C.id).where(C.ente_id == ente_id, C.contratto_id == contratto_id,
                                                                               C.anno == reg.anno, C.numero == reg.numero).limit(1)):  # fmt: skip
                        await collega(db, ente_id, contratto_id, reg)
                        esito["collegati"] += 1
                await db.commit()
