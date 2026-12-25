"""Ricostruzione della corrispondenza dai documenti delle cartelle dei contratti (la chiama il worker).

Parte da `testi_documenti` (common/testi_documenti.py): i file di ogni contratto con il testo già estratto. Si leggono
solo i file nuovi o cambiati; un contratto si ricompone quando cambia uno dei suoi file, l'operatore o le regole. Le e-mail
.eml e .msg, che la ricerca non indicizza, si leggono dal disco. Le correzioni dell'utente e le righe aggiunte dal
protocollo restano sempre.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common import atti_aura as aa
from common import testi_documenti as td
from common.corrispondenza import messaggi
from common.corrispondenza import modelli as M
from common.corrispondenza import riconosci as R
from common.models import Ente, EnteDominio, TestoDocumento
from common.dati_ente import scrittura
from common.dati_ente.modelli import Contratto, Operatore

log = logging.getLogger("common.corrispondenza.aggiorna")

MAX_EMAIL = 40 * 1024 * 1024
MAX_DOCUMENTI = 3000  # documenti esaminati per giro (il primo giro prosegue nei successivi)
T, D, C = TestoDocumento, M.CorrispondenzaDocumento, M.Corrispondenza


@dataclass
class DatiContratto:
    codice: str | None
    titolo: str | None
    operatore: str | None
    operatore_id: int | None
    partita_iva: str | None
    cig: str | None


async def dati_contratti(dbn: AsyncSession) -> dict[str, DatiContratto]:
    operatori = {o.id: o for o in (await dbn.scalars(await scrittura.seleziona(dbn, Operatore, anche_chiusi=True))).all()}
    dati = {}
    for c in (await dbn.scalars(await scrittura.seleziona(dbn, Contratto, anche_chiusi=True))).all():
        o = operatori.get(c.operatore_id)
        piva = next((x for x in ((o.partita_iva or "").strip(), (o.codice_fiscale or "").strip()) if len(x) == 11 and x.isdigit()), None) if o else None
        dati[str(c.id)] = DatiContratto(c.codice, c.titolo, o.denominazione if o else None, c.operatore_id, piva, (c.cig or "").strip().upper() or None)
    return dati


async def domini_ente(db: AsyncSession, ente: Ente) -> tuple[str, ...]:
    """Domini di posta dell'ente: dagli indirizzi scritti nei suoi dati e nella posta in uscita, e dal sito."""
    import re

    testo = f"{ente.dati_json or ''} {[v for k, v in (ente.smtp_json or {}).items() if 'cifrat' not in k]}"
    trovati = {m.lower() for m in re.findall(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)", testo)}
    for host in (await db.scalars(select(EnteDominio.dominio).where(EnteDominio.ente_id == ente.id))).all():
        parti = host.lower().split(":")[0].split(".")
        if len(parti) >= 3 and not host.endswith((".localhost", ".local")):
            trovati.add(".".join(parti[1:]))  # aura.ausl.example.it -> ausl.example.it
    return tuple(sorted(trovati))


def _versione(r: Any, operatore: str | None) -> str:
    # l'attesa del testo non è una versione definitiva: quando il testo arriva il documento si rilegge
    import hashlib

    return f"{R.VERSIONE}:{r.mtime}:{r.dimensione}:{r.stato}:{hashlib.sha1((operatore or '').encode()).hexdigest()[:8]}"


class Ricostruzione:
    def __init__(self, sessioni: async_sessionmaker[AsyncSession], sessioni_archivio: async_sessionmaker[AsyncSession] | None = None,
                 *, ente_archivio: str = ""):  # fmt: skip
        self.sessioni = sessioni
        self.sessioni_archivio = sessioni_archivio or sessioni
        self.ente_archivio = (ente_archivio or "").strip()

    async def giro(self) -> dict[str, int]:
        esito = {"documenti": 0, "contratti": 0}
        async with self.sessioni() as db:
            enti = (await db.scalars(select(Ente).where(Ente.attivo.is_(True)))).all()
        for ente in enti:
            if not self.ente_archivio or ente.codice == self.ente_archivio:
                for k, n in (await self.ente(ente)).items():
                    esito[k] += n
        return esito

    async def ente(self, ente: Ente) -> dict[str, int]:
        async with self.sessioni_archivio() as dbn:
            contratti = await dati_contratti(dbn)
        async with self.sessioni() as db:
            domini = await domini_ente(db, ente)
            radice = await aa.percorso(db, aa.CHIAVE_CONTRATTI, ente.id) or aa.radice_contratti()
            presenti = {r.id: r for r in (await db.execute(
                select(T.id, T.contratto_id, T.percorso, T.nome, T.fase, T.formato, T.mtime, T.dimensione, T.stato)
                .where(T.ente_id == ente.id, T.origine == td.ORIGINE_CONTRATTI, T.contratto_id.is_not(None)))).all()}  # fmt: skip
            noti = {r.documento_id: r for r in (await db.execute(
                select(D.documento_id, D.contratto_id, D.percorso, D.versione).where(D.ente_id == ente.id))).all()}  # fmt: skip
        da_leggere, cambiati = [], set()
        for i, r in presenti.items():
            dati = contratti.get(r.contratto_id)
            v = _versione(r, dati.operatore if dati else None)
            n = noti.get(i)
            if n is None or n.versione != v or n.percorso != r.percorso or n.contratto_id != r.contratto_id:
                da_leggere.append((r, v))
                if n is not None and n.contratto_id != r.contratto_id:
                    cambiati.add(n.contratto_id)
        spariti = [i for i in noti if i not in presenti]
        cambiati |= {noti[i].contratto_id for i in spariti}
        da_leggere = sorted(da_leggere, key=lambda x: (x[0].contratto_id, x[0].percorso))
        if len(da_leggere) > MAX_DOCUMENTI:  # fino alla fine del contratto: mai un contratto a metà
            ultimo = da_leggere[MAX_DOCUMENTI][0].contratto_id
            da_leggere = [x for i, x in enumerate(da_leggere) if i < MAX_DOCUMENTI or x[0].contratto_id == ultimo]
        for i in range(0, len(spariti), 500):
            async with self.sessioni() as db:
                await db.execute(delete(D).where(D.documento_id.in_(spariti[i:i + 500])))
                await db.commit()
        per_contratto: dict[str, list] = defaultdict(list)
        for r, v in da_leggere:
            per_contratto[r.contratto_id].append((r, v))
        for cid in sorted(cambiati | set(per_contratto)):
            dati = contratti.get(cid)
            contesto = R.Contesto(ente.nome or "", domini, dati.operatore if dati else None)
            async with self.sessioni() as db:
                for r, v in per_contratto.get(cid, []):
                    await self._esamina(db, ente.id, r, v, contesto, radice)
                await db.flush()
                await ricomponi(db, ente.id, cid)
                await db.commit()
        return {"documenti": len(da_leggere), "contratti": len(cambiati | set(per_contratto))}

    async def _esamina(self, db: AsyncSession, ente_id: str, r: Any, versione: str, contesto: R.Contesto, radice: Path | None) -> None:
        testo = await db.scalar(select(func.substr(T.testo, 1, R.INIZIO_TESTO)).where(T.id == r.id))
        messaggio = None
        if (r.formato or "") in R.FORMATI_EMAIL and radice is not None and (r.dimensione or 0) <= MAX_EMAIL:
            try:
                messaggio = messaggi.leggi(await asyncio.to_thread((radice / r.percorso).read_bytes), r.nome)
            except (OSError, messaggi.MessaggioNonLeggibile) as e:
                log.info("Corrispondenza: %s: %s", type(e).__name__, r.id)
        analisi = R.analizza(r.percorso, testo, contesto, fase=r.fase, mtime=r.mtime, messaggio=messaggio)
        riga = await db.get(D, r.id)
        if riga is None:
            riga = D(documento_id=r.id, ente_id=ente_id)
            db.add(riga)
        elif riga.contratto_id != r.contratto_id:
            riga.corrispondenza_id = None
        riga.contratto_id, riga.percorso, riga.nome, riga.fase, riga.formato = r.contratto_id, r.percorso, r.nome, r.fase, r.formato
        riga.versione, riga.analisi = versione, analisi.come_dict()


async def ricomponi(db: AsyncSession, ente_id: str, contratto_id: str) -> None:
    """Riporta nelle righe di `corrispondenza` gli scambi che risultano dai documenti del contratto."""
    documenti = {d.documento_id: d for d in (await db.scalars(select(D).where(D.ente_id == ente_id, D.contratto_id == contratto_id))).all()}
    righe = {c.id: c for c in (await db.scalars(select(C).where(C.ente_id == ente_id, C.contratto_id == contratto_id))).all()}
    scambi = R.raggruppa([R.Documento(d.documento_id, d.percorso, d.nome, R.Analisi.da_dict(d.analisi), d.formato) for d in documenti.values()])
    libere = dict(righe)
    per_chiave = {c.chiave: c for c in righe.values()}
    # prima chi ha la stessa chiave, poi chi aveva già uno dei file (es. il numero di protocollo letto più tardi)
    abbinate: list[tuple[R.Scambio, M.Corrispondenza | None]] = []
    for s in scambi:
        c = per_chiave.get(s.chiave)
        if c is not None:
            libere.pop(c.id, None)
        abbinate.append((s, c))
    nuove: set[str] = set()
    for i, (s, c) in enumerate(abbinate):
        if c is None:
            c = next((libere.pop(x) for d in s.documenti if (x := documenti[d.id].corrispondenza_id) in libere), None)
            abbinate[i] = (s, c)
    for d in documenti.values():
        d.corrispondenza_id = None
    for s, c in abbinate:
        if c is None:
            if s.chiave in nuove:
                continue
            c = C(ente_id=ente_id, contratto_id=contratto_id, chiave=s.chiave, collegata=False, esclusa=False)
            db.add(c)
        nuove.add(s.chiave)
        c.chiave = s.chiave
        applica(c, s.analisi)
        await db.flush()
        for d in s.documenti:
            documenti[d.id].corrispondenza_id = c.id
    for c in libere.values():
        if c.collegata:
            continue  # dal protocollo: resta anche senza file
        await db.delete(c)
    await db.flush()
    for c in [c for _, c in abbinate if c is not None] + [c for c in libere.values() if c.collegata]:
        if c.registrazione_id and (reg := await db.get(M.ProtocolloRegistrazione, c.registrazione_id)):
            completa(c, reg)


def applica(c: M.Corrispondenza, a: R.Analisi) -> None:
    """Valori ricavati dai file, poi le correzioni dell'utente."""
    prima = (c.numero, c.anno)
    dp = R.data_parziale(a.data)
    c.verso, c.data, c.precisione, c.fonte_data = a.verso, dp.inizio if dp else None, dp.precisione if dp else "giorno", a.fonte_data
    c.numero, c.anno, c.oggetto, c.corrispondente = a.numero, a.anno, a.oggetto, (a.corrispondente or "")[:300] or None
    c.citati, c.email = a.citati or None, a.email
    correggi(c)
    if (c.numero, c.anno) != prima:  # numero nuovo: va cercato nel protocollo
        c.registrazione_id = c.esito_protocollo = c.controllato_il = None
    c.da_verificare = da_verificare(c)


def correggi(c: M.Corrispondenza) -> None:
    for k, v in (c.manuale or {}).items():
        if k == "data":
            c.data, c.precisione, c.fonte_data = date.fromisoformat(v) if v else None, "giorno", "utente"
        elif k in M.CORREGGIBILI:
            setattr(c, k, v)


def da_verificare(c: M.Corrispondenza) -> bool:
    return c.verso is None or c.data is None or c.fonte_data == R.F_FILE or c.precisione != "giorno" or c.esito_protocollo == M.DIVERSO


def completa(c: M.Corrispondenza, reg: M.ProtocolloRegistrazione) -> None:
    """La registrazione di protocollo è la fonte più sicura: prevale sui valori ricavati dai file, non sulle correzioni."""
    if reg.data:
        c.data, c.precisione, c.fonte_data = reg.data.date(), "giorno", R.F_PROTOCOLLO
    c.numero, c.anno = reg.numero, reg.anno
    c.verso = reg.verso or c.verso
    if not reg.riservato:
        c.oggetto = reg.oggetto or c.oggetto
        c.corrispondente = (", ".join(reg.corrispondenti or [])[:300] or None) or c.corrispondente
    c.esito_protocollo = M.TROVATO
    correggi(c)
    c.da_verificare = da_verificare(c)


async def azzera(db: AsyncSession, ente_id: str) -> None:
    """Rilegge tutti i documenti al prossimo giro («Ricostruisci»); correzioni e collegamenti restano."""
    await db.execute(update(D).where(D.ente_id == ente_id).values(versione=""))
