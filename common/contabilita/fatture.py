"""Registrazione delle fatture passive (23/12/2026): dal file alle tabelle `fatture*`, con abbinamento al contratto.

`registra` è l'unico ingresso, per i file caricati dall'utente e per quelli scaricati dal gestionale contabile. È
idempotente: la stessa fattura (partita IVA, numero, data) non si duplica, si aggiornano solo stato e pagamenti; se la
prima volta era un PDF e ora arriva l'XML, i dati dell'XML sostituiscono quelli letti dal PDF e le quote restano. Non fa
commit: lo fa chi chiama.

Abbinamento: per CIG (tabella dei CIG e CIG principale dei contratti), altrimenti CUP più partita IVA se il contratto è uno
solo. Le quote create così sono `proposta` finché l'utente non le conferma. Se una fattura riguarda più contratti e le
righe non dicono come si divide, AURA non divide: elenca i contratti in `dati.contratti_possibili`.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
import uuid
from calendar import monthrange
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import PurePosixPath
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from common import archivio
from common.contabilita import controlli_fatture as CF
from common.contabilita import fatturapa as FP
from common.contabilita.contratti_dati import (
    blocchi,
    cerca_per_cig,
    cerca_per_cup_e_fornitore,
    dati_contratti,
)
from common.contabilita.modelli import (
    EMESSO,
    STATI_FATTURA,
    Certificato,
    Fattura,
    ImpostazioniFatture,
    PagamentoFattura,
    QuotaFattura,
    RigaFattura,
    Sal,
)
from common.contabilita.numeri import CENT, cent, d, euro, somma, testo
from common.models import Ente
from common.dati_ente.modelli import Operatore

log = logging.getLogger("common.contabilita.fatture")

NFS = "nfs"
NUOVA, AGGIORNATA, INVARIATA, SCARTATA = "nuova", "aggiornata", "invariata", "scartata"
SECONDI_SCANSIONI = 45  # per ogni file (o zip): oltre, le scansioni che restano si registrano senza leggerle
_CINQUE = Decimal("0.00001")
_ORDINE_STATI = {"ricevuta": 0, "contestata": 0, "verificata": 1, "rifiutata": 2, "liquidata": 2, "pagata": 3}


@dataclass
class Esito:
    """Una voce per ogni documento trovato nel file (o per il file, se non si legge)."""

    file: str
    esito: str  # nuova, aggiornata, invariata, scartata
    messaggio: str
    fattura_id: str | None = None
    numero: str | None = None
    fornitore: str | None = None
    da_confermare: bool = False
    contratti: list[int] = field(default_factory=list)


@dataclass
class Impostazioni:
    giorni_pagamento: int = 60  # dalla data della fattura (enti sanitari: art. 4 D.Lgs. 231/2002)
    tolleranza: Decimal = Decimal("1.00")
    partita_iva: str | None = None
    fine_mese: bool = True  # 60 giorni data fattura fine mese
    scadenza_dal_file: bool = False  # vale prima la scadenza scritta dal fornitore


async def impostazioni_ente(sessione: AsyncSession, ente_id: str) -> Impostazioni:
    r = await sessione.get(ImpostazioniFatture, ente_id)
    x = Impostazioni(r.giorni_pagamento, r.tolleranza, r.partita_iva, r.fine_mese, r.scadenza_dal_file) if r else Impostazioni()
    # dal 25/12/2026 la partita IVA sta nei dati dell'ente (Amministrazione → Organizzazione → Dati per gli atti)
    dati = await sessione.scalar(select(Ente.dati_json).where(Ente.id == ente_id)) or {}
    x.partita_iva = dati.get("partita_iva") or x.partita_iva
    return x


def chiave(piva: str | None, cf: str | None, fornitore: str | None, numero: str, data: date | None, segno: int, ident: str) -> str:
    """Partita IVA|numero|data[|TD04]. Senza numero, data o fornitore non si riconosce un doppione: vale l'identificativo."""
    chi = piva or cf or fornitore
    if not (chi and numero and data):
        return f"?|{ident}"
    return "|".join([chi[:60].upper(), "".join(numero.split()).upper()[:60], data.isoformat(), *(["TD04"] if segno < 0 else [])])


def netto_a_pagare(imponibile: Decimal | None, iva: Decimal | None, split: bool | None, ritenuta: Decimal | None) -> Decimal | None:
    """Quanto si paga al fornitore; None se non si sa se l'IVA è in scissione."""
    if imponibile is None or (iva is None) or (iva and split is None):
        return None
    return imponibile + (iva if iva and not split else Decimal(0)) - (ritenuta or Decimal(0))


# --------------------------------------------------------------------------- registrazione


async def registra(
    sessione: AsyncSession, ente_id: str, contenuto: bytes, nome: str, origine: str, utente: str | None,
    riferimento_esterno: str | None = None, stato: str | None = None, pagamenti: Iterable[Mapping[str, Any]] | None = None, *,
    sessione_dati: AsyncSession | None = None, archivio_dir: str | None = None, llm: Any = None, piva_ente: str | None = None,
    identificativo_sdi: str | None = None, data_ricezione: date | None = None, contratto_id: int | None = None,
    massimo: int = 50 * 1024 * 1024,
) -> list[Esito]:  # fmt: skip
    """Registra le fatture di un file (XML, .p7m, zip, PDF).

    [origine]: «nfs» per il gestionale contabile, qualunque altro valore per un file caricato (l'origine salvata è allora il
    tipo del file). [stato]: uno di STATI_FATTURA. [pagamenti]: [{"data", "importo", "riferimento"}]; riferimento = numero del
    mandato, che rende l'aggiornamento idempotente. [riferimento_esterno], [stato], [pagamenti] e [identificativo_sdi] valgono
    solo se il file contiene una fattura sola. [sessione_dati]: sessione delle tabelle dei contratti, se è un altro database.
    [archivio_dir]: cartella dell'archivio (predefinita dalla configurazione). [llm]: per i PDF incompleti, facoltativo.
    [contratto_id]: contratto scelto dall'utente per le fatture che AURA non sa abbinare da sola.
    """
    if stato is not None and stato not in STATI_FATTURA:
        raise ValueError(f"Stato non previsto: {stato}")
    if archivio_dir is None:
        from common.config import get_settings

        archivio_dir = get_settings().archivio_dir
    try:
        lettura = await asyncio.to_thread(FP.leggi_file, contenuto, nome, massimo)
    except FP.FatturaNonLeggibile as e:
        return [Esito(nome, SCARTATA, str(e))]
    esiti = [Esito(n, SCARTATA, m) for n, m in lettura.avvisi]
    quante = sum(len(f.fatture) or 1 for f in lettura.file)
    if quante != 1:
        riferimento_esterno = stato = pagamenti = identificativo_sdi = None
    impostazioni = await impostazioni_ente(sessione, ente_id)
    fine = time.monotonic() + SECONDI_SCANSIONI
    contesto = _Contesto(sessione, sessione_dati or sessione, ente_id, utente, archivio_dir, impostazioni)
    for file in lettura.file:
        fatture = file.fatture
        if file.tipo == "pdf":
            from common.contabilita.fattura_pdf import leggi_pdf

            try:
                fatture = [await leggi_pdf(file.contenuto, llm, piva_ente or impostazioni.partita_iva, ocr_ammesso=time.monotonic() < fine)]
            except FP.FatturaNonLeggibile as e:
                esiti.append(Esito(file.nome, SCARTATA, str(e)))
                continue
        percorso = None
        for letta in fatture:
            try:
                e, percorso = await contesto.una(file, letta, origine, percorso, riferimento_esterno, stato, pagamenti,
                                                 identificativo_sdi or file.identificativo_sdi, data_ricezione, contratto_id)  # fmt: skip
            except ValueError as errore:  # importo o data del gestionale non validi
                e = Esito(file.nome, SCARTATA, str(errore), numero=letta.numero or None, fornitore=letta.fornitore)
            esiti.append(e)
    return esiti


@dataclass
class _Contesto:
    s: AsyncSession
    sd: AsyncSession
    ente_id: str
    utente: str | None
    archivio_dir: str
    impostazioni: Impostazioni

    async def una(self, file: FP.FileLetto, letta: FP.FatturaLetta, origine: str, percorso: str | None, riferimento, stato, pagamenti,
                  sdi, ricezione, contratto_id) -> tuple[Esito, str | None]:  # fmt: skip
        pdf = file.tipo == "pdf"
        ident = str(uuid.uuid4())
        k = chiave(letta.fornitore_piva, letta.fornitore_cf, letta.fornitore, letta.numero, letta.data, letta.segno, ident)
        esistente = (await self.s.scalars(select(Fattura).where(Fattura.ente_id == self.ente_id, Fattura.chiave == k))).first()
        if esistente is None and pdf:  # lo stesso PDF ricaricato, anche se illeggibile
            impronta = hashlib.sha256(file.contenuto).hexdigest()
            esistente = (await self.s.scalars(select(Fattura).where(Fattura.ente_id == self.ente_id, Fattura.sha256 == impronta,
                                                                    Fattura.eliminato_il.is_(None)))).first()  # fmt: skip
        if esistente is None and riferimento:
            esistente = (await self.s.scalars(select(Fattura).where(
                Fattura.ente_id == self.ente_id, Fattura.riferimento_esterno == riferimento, Fattura.eliminato_il.is_(None))
                .where((Fattura.numero == letta.numero) | (Fattura.numero == "")))).first()  # fmt: skip
        if esistente is None:
            f = Fattura(id=ident, ente_id=self.ente_id, chiave=k, creato_da=self.utente, stato=stato or "ricevuta")
            percorso = percorso or await self._archivia(file)
            self._scrivi(f, file, letta, origine, percorso)
            await self._pdf_interno(f, file, letta)
            f.riferimento_esterno, f.identificativo_sdi, f.data_ricezione = riferimento, sdi, ricezione
            try:
                async with self.s.begin_nested():
                    self.s.add(f)
                    await self.s.flush()
            except IntegrityError:  # registrata nello stesso momento da un altro (utente o worker)
                esistente = (await self.s.scalars(select(Fattura).where(Fattura.ente_id == self.ente_id, Fattura.chiave == k))).first()
                if esistente is None:
                    raise
            else:
                self._righe(f, letta)
                await self._operatore(f)
                await abbina(self.s, self.sd, f, contratto_id, self.utente)
                await aggiorna_pagamenti(self.s, f, pagamenti or [], NFS if origine == NFS else "manuale")
                await rivedi(self.s, self.sd, f, self.impostazioni)
                if stato:
                    f.stato = stato  # quello dichiarato dal gestionale vale più di quello calcolato
                return self._esito(file, f, NUOVA, self._messaggio_nuova(f, letta), await self._contratti(f)), percorso

        f = esistente
        prima = (f.stato, f.riferimento_esterno, f.identificativo_sdi, f.data_ricezione, f.percorso_pdf)
        messaggio = "Già presente"
        cambiata = False
        if not pdf and f.origine in ("pdf", "manuale") or (not pdf and f.da_confermare):
            percorso = percorso or await self._archivia(file)
            if f.origine == "pdf":
                f.percorso_pdf = f.percorso
            self._scrivi(f, file, letta, origine, percorso)
            await self._pdf_interno(f, file, letta)
            await self.s.execute(delete(RigaFattura).where(RigaFattura.fattura_id == f.id))
            self._righe(f, letta)
            await self._operatore(f)
            if not await quote_di(self.s, f.id):
                await abbina(self.s, self.sd, f, contratto_id, self.utente)
            cambiata, messaggio = True, "Già presente come PDF o scritta a mano: ora i dati sono quelli dell'XML"
        elif pdf and f.origine == "pdf" and f.da_confermare and not f.numero and letta.numero:  # prima non si leggeva: ora sì
            self._scrivi(f, file, letta, origine, f.percorso)
            await self._operatore(f)
            if not await quote_di(self.s, f.id):
                await abbina(self.s, self.sd, f, contratto_id, self.utente)
            cambiata, messaggio = True, "Già presente: ora AURA ne ha letto i dati, controllali"
        elif pdf and not f.percorso_pdf and f.origine not in ("pdf", "manuale"):
            f.percorso_pdf = await self._archivia(file)
            messaggio = "Già presente dall'XML: il PDF è stato aggiunto come copia leggibile"
        f.riferimento_esterno = riferimento or f.riferimento_esterno
        f.identificativo_sdi = sdi or f.identificativo_sdi
        f.data_ricezione = f.data_ricezione or ricezione
        if stato and _ORDINE_STATI[stato] >= _ORDINE_STATI[f.stato]:  # il gestionale non riporta indietro una verifica fatta in AURA
            f.stato = stato
        cambiata = await aggiorna_pagamenti(self.s, f, pagamenti or [], NFS if origine == NFS else "manuale") or cambiata
        cambiata = cambiata or prima != (f.stato, f.riferimento_esterno, f.identificativo_sdi, f.data_ricezione, f.percorso_pdf)
        if cambiata:
            await rivedi(self.s, self.sd, f, self.impostazioni)
            messaggio = messaggio if messaggio != "Già presente" else "Già presente: aggiornati stato e pagamenti"
        return self._esito(file, f, AGGIORNATA if cambiata else INVARIATA, messaggio, await self._contratti(f)), percorso

    async def _archivia(self, file: FP.FileLetto) -> str:
        estensione = {"xml": ".xml", "p7m": ".xml.p7m", "pdf": ".pdf"}[file.tipo]
        return await self._scrivi_file(file.contenuto, estensione)

    async def _scrivi_file(self, contenuto: bytes, estensione: str) -> str:
        percorso = f"contabilita/fatture/{self.ente_id}/{date.today():%Y}/{uuid.uuid4()}{estensione}"
        await asyncio.to_thread(archivio.scrivi, self.archivio_dir, percorso, contenuto)
        return percorso

    async def _pdf_interno(self, f: Fattura, file: FP.FileLetto, letta: FP.FatturaLetta) -> None:
        """Il PDF che il fornitore ha incorporato nell'XML, per la lettura a video."""
        if file.xml is not None and f.percorso_pdf is None and letta.dati.get("allegati"):
            pdf = await asyncio.to_thread(FP.pdf_allegato, file.xml, letta.posizione)
            if pdf:
                f.percorso_pdf = await self._scrivi_file(pdf, ".pdf")

    def _scrivi(self, f: Fattura, file: FP.FileLetto, letta: FP.FatturaLetta, origine: str, percorso: str) -> None:
        for campo in ("tipo_documento", "segno", "data", "imponibile", "iva", "totale", "cassa", "ritenuta", "bollo", "split_payment",
                      "netto_a_pagare", "riepiloghi"):  # fmt: skip
            setattr(f, campo, getattr(letta, campo))
        for campo in ("imponibile", "iva", "totale", "cassa", "ritenuta", "bollo", "netto_a_pagare"):
            setattr(f, campo, cent(getattr(f, campo)))
        f.numero, f.fornitore = letta.numero[:60], (letta.fornitore or "")[:255] or None
        f.fornitore_piva, f.fornitore_cf = (letta.fornitore_piva or "")[:28] or None, (letta.fornitore_cf or "")[:16] or None
        f.causale, f.cig, f.cup = letta.causale, letta.cig, letta.cup
        f.chiave = chiave(f.fornitore_piva, f.fornitore_cf, f.fornitore, f.numero, f.data, f.segno, f.id)
        f.origine = NFS if origine == NFS else file.tipo
        f.da_confermare = file.tipo == "pdf"
        f.nome_file, f.percorso = file.nome[-255:], percorso
        f.sha256 = hashlib.sha256(file.contenuto).hexdigest()
        f.data_scadenza = letta.data_scadenza
        mantenuti = {k: v for k, v in (f.dati or {}).items() if k in ("storia_stati", "motivo_stato")}
        f.dati = {**letta.dati, **mantenuti, "controlli": CF.controlli_documento(letta) + [CF.voce("lettura", CF.ATTENZIONE, a) for a in letta.avvisi],
                  "posizione": letta.posizione, "scadenza_fonte": "file" if letta.data_scadenza else None}  # fmt: skip

    def _righe(self, f: Fattura, letta: FP.FatturaLetta) -> None:
        def q(v: Decimal | None) -> Decimal | None:
            return None if v is None else v.quantize(_CINQUE, ROUND_HALF_UP)

        for r in letta.righe:
            self.s.add(RigaFattura(
                fattura_id=f.id, numero=r["numero"], descrizione=r["descrizione"], quantita=q(r["quantita"]), um=(r["um"] or "")[:20] or None,
                prezzo=q(r["prezzo"]), totale=q(r["totale"]), aliquota=r["aliquota"], natura=(r["natura"] or "")[:5] or None))  # fmt: skip

    async def _operatore(self, f: Fattura) -> None:
        """L'operatore dell'anagrafica con la stessa partita IVA (o codice fiscale)."""
        for colonna, valore in ((Operatore.partita_iva, f.fornitore_piva), (Operatore.codice_fiscale, f.fornitore_cf)):
            if valore:
                trovato = (await self.sd.execute(select(Operatore.id, Operatore.denominazione).where(colonna == valore).limit(1))).first()
                if trovato:
                    f.operatore_id, f.fornitore = trovato.id, f.fornitore or trovato.denominazione
                    return

    async def _contratti(self, f: Fattura) -> list[int]:
        return list(dict.fromkeys(q.contratto_id for q in await quote_di(self.s, f.id)))

    def _messaggio_nuova(self, f: Fattura, letta: FP.FatturaLetta) -> str:
        if f.da_confermare:
            mancano = letta.dati["lettura"]["mancano"]
            return next(iter(letta.avvisi), None) or (f"Letta dal PDF, mancano {len(mancano)} dati: controllala e confermala" if mancano
                                                     else "Letta dal PDF: controllala e confermala")  # fmt: skip
        return "Registrata"

    def _esito(self, file: FP.FileLetto, f: Fattura, esito: str, messaggio: str, contratti: list[int]) -> Esito:
        return Esito(file.nome, esito, messaggio, f.id, f.numero or None, f.fornitore, f.da_confermare, contratti)


# --------------------------------------------------------------------------- quote e abbinamento


async def quote_di(s: AsyncSession, fattura_id: str) -> list[QuotaFattura]:
    return list((await s.scalars(select(QuotaFattura).where(QuotaFattura.fattura_id == fattura_id))).all())


def iva_della_quota(f: Fattura, imponibile: Decimal) -> Decimal | None:
    """L'IVA in proporzione all'imponibile (tutta, se la quota è l'intera fattura)."""
    if f.iva is None or not f.imponibile:
        return f.iva if f.imponibile == imponibile else None
    return f.iva if imponibile == f.imponibile else cent(f.iva * imponibile / f.imponibile)


async def abbina(s: AsyncSession, sd: AsyncSession, f: Fattura, contratto_id: int | None = None, utente: str | None = None) -> None:
    """Il CIG assegna la fattura al contratto da solo; CUP e partita IVA danno una proposta da confermare; altrimenti il contratto scelto dall'utente. Niente quote per i
    documenti che non sono del fornitore o senza imponibile."""
    dati = {k: v for k, v in (f.dati or {}).items() if k not in ("contratti_possibili", "abbinamento")}
    f.dati = dati
    if f.imponibile is None or f.tipo_documento in FP.NON_DEL_FORNITORE:
        return
    per_cig = await cerca_per_cig(sd, f.cig or [])
    contratti = list(dict.fromkeys(per_cig.values()))
    come, importi = "cig", {}
    if len(contratti) > 1:
        importi = await _ripartizione_per_riga(s, f, per_cig)
        if not importi:
            f.dati = {**dati, "contratti_possibili": contratti}
            return
    elif not contratti:
        contratti, come = await cerca_per_cup_e_fornitore(sd, f.cup or [], f.fornitore_piva), "cup_piva"
        if contratto_id and len(contratti) != 1:
            contratti, come = [contratto_id], "utente"
        if len(contratti) != 1:
            f.dati = {**dati, "contratti_possibili": contratti} if contratti else dati
            return
    for c in contratti:
        importo = importi.get(c, f.imponibile)
        q = QuotaFattura(fattura_id=f.id, contratto_id=c, imponibile=importo, iva=iva_della_quota(f, importo), proposta=come == "cup_piva", creato_da=utente)
        s.add(q)
        await s.flush()
        if len(contratti) == 1:
            await _abbina_certificato(s, f, q)
    f.dati = {**dati, "abbinamento": come}


async def _ripartizione_per_riga(s: AsyncSession, f: Fattura, per_cig: dict[str, int]) -> dict[int, Decimal]:
    """{contratto: imponibile} se ogni riga dice il suo CIG e le righe fanno l'imponibile; altrimenti vuoto."""
    per_riga = (f.dati or {}).get("cig_per_riga") or {}
    await s.flush()
    out: dict[int, Decimal] = {}
    for r in (await s.scalars(select(RigaFattura).where(RigaFattura.fattura_id == f.id))).all():
        if not r.totale:
            continue
        c = per_cig.get(per_riga.get(str(r.numero), ""))
        if c is None:
            return {}
        out[c] = out.get(c, Decimal(0)) + r.totale
    out = {k: cent(v) for k, v in out.items()}
    return out if out and somma(out.values()) == f.imponibile else {}


async def _abbina_certificato(s: AsyncSession, f: Fattura, q: QuotaFattura) -> None:
    """Il certificato emesso dello stesso contratto con lo stesso importo (netto o lordo) e senza altre fatture; se la fattura
    dichiara il SAL, quello del SAL."""
    if f.segno < 0:
        return
    certificati = await certificati_di(s, f.ente_id, [q.contratto_id])
    usati = set((await s.scalars(select(QuotaFattura.certificato_id).join(Fattura, Fattura.id == QuotaFattura.fattura_id).where(
        QuotaFattura.contratto_id == q.contratto_id, QuotaFattura.certificato_id.is_not(None), Fattura.eliminato_il.is_(None)))).all())  # fmt: skip
    liberi = {k: c for k, c in certificati.items() if k not in usati and c["importo"] is not None}
    uguali = [k for k, c in liberi.items() if CF.confronta_certificato(q.imponibile, c["importo"], c["ritenuta"], CENT)[0]]
    numeri = {int(x) for x in (f.dati or {}).get("sal", []) if str(x).isdigit()}
    del_sal = [k for k in (uguali or liberi) if liberi[k]["sal_numero"] in numeri]
    scelti = uguali if len(uguali) == 1 else del_sal
    if len(scelti) == 1:
        q.certificato_id, q.ordine_id = scelti[0], certificati[scelti[0]]["ordine_id"]


async def certificati_di(s: AsyncSession, ente_id: str, contratti: Iterable[int]) -> dict[str, dict[str, Any]]:
    """{id: certificato emesso}: la ritenuta è quella del solo certificato (nella tabella è progressiva)."""
    ids = list(contratti)
    if not ids:
        return {}
    righe = (await s.execute(select(Certificato, Sal.numero, Sal.data).outerjoin(Sal, Sal.id == Certificato.sal_id).where(
        Certificato.ente_id == ente_id, Certificato.contratto_id.in_(ids), Certificato.stato == EMESSO, Certificato.eliminato_il.is_(None))
        .order_by(Certificato.contratto_id, Certificato.numero))).all()  # fmt: skip
    out, progressivo = {}, {}
    for c, sal_numero, sal_data in righe:
        k = (c.contratto_id, c.ordine_id)
        ritenuta = None if c.ritenuta is None else c.ritenuta - progressivo.get(k, Decimal(0))
        if c.ritenuta is not None:
            progressivo[k] = c.ritenuta
        out[c.id] = {"id": c.id, "contratto_id": c.contratto_id, "ordine_id": c.ordine_id, "numero": c.numero, "data": c.data, "importo": c.importo,
                     "iva": c.iva, "ritenuta": ritenuta, "ritenuta_progressiva": c.ritenuta, "recupero_anticipazione": c.recupero_anticipazione,
                     "sal_id": c.sal_id, "sal_numero": sal_numero, "sal_data": sal_data, "dati": c.dati or {}, "calcolo": c.calcolo or {}}  # fmt: skip
    return out


# --------------------------------------------------------------------------- pagamenti, scadenza, controlli


async def pagamenti_di(s: AsyncSession, fattura_id: str) -> list[PagamentoFattura]:
    return list((await s.scalars(select(PagamentoFattura).where(PagamentoFattura.fattura_id == fattura_id)
                                 .order_by(PagamentoFattura.data, PagamentoFattura.id))).all())  # fmt: skip


async def aggiorna_pagamenti(s: AsyncSession, f: Fattura, pagamenti: Iterable[Mapping[str, Any]], origine: str) -> bool:
    """Aggiunge i pagamenti che mancano e corregge quelli con lo stesso numero di mandato. Vero se cambia qualcosa."""
    presenti, cambiata = await pagamenti_di(s, f.id), False
    for p in pagamenti:
        importo = cent(d(p.get("importo")))
        if importo is None or importo <= 0:
            raise ValueError("L'importo del pagamento deve essere maggiore di zero")
        quando = p.get("data")
        if isinstance(quando, str) and quando:
            quando = date.fromisoformat(quando[:10])
        elif isinstance(quando, datetime):
            quando = quando.date()
        riferimento = (str(p.get("riferimento") or "").strip())[:60] or None
        c_e = next((x for x in presenti if (x.riferimento == riferimento if riferimento else (x.riferimento, x.data, x.importo) == (None, quando or None, importo))), None)
        if c_e is None:
            c_e = PagamentoFattura(fattura_id=f.id, data=quando or None, importo=importo, riferimento=riferimento, origine=origine)
            s.add(c_e)
            presenti.append(c_e)
            cambiata = True
        elif (c_e.data, c_e.importo) != (quando or None, importo):
            c_e.data, c_e.importo, cambiata = quando or None, importo, True
    await s.flush()
    return cambiata


def stato_dai_pagamenti(f: Fattura, pagato: Decimal) -> None:
    """Pagata quando i pagamenti coprono il netto; se poi se ne toglie uno torna liquidata."""
    if f.segno < 0 or f.netto_a_pagare is None:
        return
    if pagato and pagato >= f.netto_a_pagare - CENT and f.stato in ("ricevuta", "verificata", "liquidata"):
        f.stato = "pagata"
    elif f.stato == "pagata" and pagato and pagato < f.netto_a_pagare - CENT:
        f.stato = "liquidata"


def calcola_scadenza(f: Fattura, pagato: Decimal, impostazioni: Impostazioni) -> None:
    """La prossima scadenza: i giorni scelti dall'ente dalla data della fattura, portati a fine mese se l'ente lo ha scelto. Con
    `scadenza_dal_file` vale prima quella del fornitore (la prima rata non coperta dai pagamenti). Quella scritta dall'utente non si tocca."""
    dati = dict(f.dati or {})
    if dati.get("scadenza_fonte") == "utente":
        return
    rate = sorted((p["scadenza"], Decimal(p.get("importo") or 0)) for p in dati.get("pagamenti_previsti", []) if p.get("scadenza"))
    if rate and impostazioni.scadenza_dal_file:
        coperto = Decimal(0)
        for scadenza, importo in rate:
            coperto += importo
            f.data_scadenza = date.fromisoformat(scadenza)
            if coperto > pagato + CENT:
                break
        dati["scadenza_fonte"] = "file"
    elif (da := f.data or f.data_ricezione) is not None:
        g = da + timedelta(days=impostazioni.giorni_pagamento)
        if impostazioni.fine_mese:
            g = g.replace(day=monthrange(g.year, g.month)[1])
        f.data_scadenza = g
        dati["scadenza_fonte"] = (f"{impostazioni.giorni_pagamento} giorni dalla {'data della fattura' if f.data else 'ricezione'}"
                                  + (", fine mese" if impostazioni.fine_mese else ""))  # fmt: skip
    f.dati = dati


async def da_pagare(s: AsyncSession, ente_id: str, *filtro: Any, limite: int) -> tuple[list[Fattura], dict[str, Decimal]]:
    """Fatture ancora da pagare (non le note di credito né i PDF da confermare), dalla scadenza più vicina, e quanto è già pagato di ognuna.
    Le usano lo scadenzario delle fatture e quello unico (common/scadenzario)."""
    q = select(Fattura).where(Fattura.ente_id == ente_id, Fattura.eliminato_il.is_(None), Fattura.stato.not_in(("pagata", "rifiutata")), Fattura.segno > 0,
                              Fattura.da_confermare.is_(False), *filtro)  # fmt: skip
    fatture = list((await s.scalars(q.order_by(Fattura.data_scadenza.is_(None), Fattura.data_scadenza, Fattura.numero).limit(limite))).all())
    pagati: dict[str, Decimal] = {}
    for b in blocchi(f.id for f in fatture):
        for i, x in (await s.execute(select(PagamentoFattura.fattura_id, PagamentoFattura.importo).where(PagamentoFattura.fattura_id.in_(b)))).all():
            pagati[i] = pagati.get(i, Decimal(0)) + x
    return fatture, pagati


async def simili_a(s: AsyncSession, f: Fattura) -> list[dict[str, Any]]:
    """Altre fatture dello stesso fornitore: stesso numero (anche con un'altra data), o stessa data e stesso totale."""
    if not f.fornitore_piva:
        return []
    q = select(Fattura.id, Fattura.numero, Fattura.data, Fattura.totale).where(
        Fattura.ente_id == f.ente_id, Fattura.id != f.id, Fattura.eliminato_il.is_(None), Fattura.fornitore_piva == f.fornitore_piva,
        Fattura.segno == f.segno)  # fmt: skip
    return [{"id": r.id, "numero": r.numero, "data": r.data} for r in (await s.execute(q)).all()
            if (r.numero == f.numero and r.numero) or (r.data == f.data and r.data and r.totale == f.totale and r.totale is not None)]  # fmt: skip


async def rivedi(s: AsyncSession, sd: AsyncSession, f: Fattura, impostazioni: Impostazioni | None = None) -> list[dict[str, Any]]:
    """Dopo ogni modifica: stato, scadenza e controlli aggiornati. Salva in `avvisi` quelli che non sono a posto e
    restituisce tutti."""
    impostazioni = impostazioni or await impostazioni_ente(s, f.ente_id)
    await s.flush()
    quote = await quote_di(s, f.id)
    pagato = somma(p.importo for p in await pagamenti_di(s, f.id))
    if not f.da_confermare:
        stato_dai_pagamenti(f, pagato)
    calcola_scadenza(f, pagato, impostazioni)
    contratti = await dati_contratti(sd, [q.contratto_id for q in quote]) if quote else {}
    certificati = await certificati_di(s, f.ente_id, contratti)
    voci = list((f.dati or {}).get("controlli", []))
    if f.da_confermare:
        voci.insert(0, CF.voce("da_confermare", CF.ATTENZIONE, "Dati letti da un PDF e non ancora confermati: non entrano nei totali"))
    intestata = ((f.dati or {}).get("cessionario") or {}).get("piva")
    if impostazioni.partita_iva and intestata and intestata != impostazioni.partita_iva:
        voci.append(CF.voce("cessionario", CF.ERRORE, f"La fattura è intestata a un altro soggetto (partita IVA {intestata})"))
    fattura = {k: getattr(f, k) for k in ("numero", "segno", "imponibile", "cig", "cup", "fornitore_piva", "dati")}
    voci += CF.controlli_contratto(fattura, [{"contratto_id": q.contratto_id, "certificato_id": q.certificato_id, "imponibile": q.imponibile} for q in quote],
                                   contratti, certificati, await simili_a(s, f), impostazioni.tolleranza)  # fmt: skip
    if pagato and f.netto_a_pagare is not None and pagato > f.netto_a_pagare + CENT:
        voci.append(CF.voce("pagato", CF.ERRORE, f"Pagati {euro(pagato)} euro, più del netto da pagare ({euro(f.netto_a_pagare)})", pagato - f.netto_a_pagare))
    if any(q.proposta for q in quote):
        voci.append(CF.voce("proposta", CF.INFO, "Abbinamento al contratto proposto da AURA: confermalo"))
    f.avvisi = [v for v in voci if v["livello"] != CF.OK]
    await s.flush()
    return voci


async def rivedi_contratto(s: AsyncSession, sd: AsyncSession, ente_id: str, contratto_id: int) -> int:
    """Rifà i controlli delle fatture di un contratto (es. dopo l'emissione di un certificato). Quante."""
    q = select(Fattura).where(Fattura.ente_id == ente_id, Fattura.eliminato_il.is_(None),
                              Fattura.id.in_(select(QuotaFattura.fattura_id).where(QuotaFattura.contratto_id == contratto_id)))  # fmt: skip
    fatture = (await s.scalars(q)).all()
    impostazioni = await impostazioni_ente(s, ente_id)
    for f in fatture:
        await rivedi(s, sd, f, impostazioni)
    return len(fatture)


def nome_originale(f: Fattura) -> str:
    """Nome per lo scarico, solo caratteri sicuri."""
    base = PurePosixPath(f.nome_file or "fattura").name
    return "".join(c if c.isascii() and (c.isalnum() or c in "._- ") else "_" for c in base)[-120:] or "fattura"


async def conta_riferimento(s: AsyncSession, ente_id: str, riferimento: str) -> int:
    """Quante fatture hanno già questo identificativo del gestionale (per scaricare solo le nuove)."""
    return (await s.scalar(select(func.count()).select_from(Fattura).where(
        Fattura.ente_id == ente_id, Fattura.riferimento_esterno == riferimento, Fattura.eliminato_il.is_(None)))) or 0  # fmt: skip


def in_json(v: Decimal | None) -> str | None:
    return testo(cent(v))
