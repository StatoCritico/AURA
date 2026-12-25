"""Contabilità → Liquidazione: documenti da firmare e ricarico dei firmati (23/12/2026).

Un lotto raccoglie i documenti scaricati insieme. Si preparano a gruppi (`prepara`), si prendono in uno ZIP, uno alla volta o
salvati in una cartella del computer, si firmano con il programma dell'ente e tornano tutti insieme con `ricarica`: ogni file si
riconosce dal contenuto, poi dal codice nel nome, e un file che non va bene non ferma gli altri.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import re
import time
import unicodedata
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import PurePosixPath
from typing import Any

from sqlalchemy import func, or_, select

from common import archivio
from common.contabilita import fattura_leggibile as FL
from common.contabilita import firma as FI
from common.contabilita import liquidazione as L
from common.contabilita.contratti_dati import dati_contratti
from common.contabilita.controlli_fatture import ERRORE, peggiore
from common.contabilita.liquidazione_modelli import (
    ATTESTAZIONE,
    CONTENUTI,
    DA_ESAMINARE,
    FIRMATA,
    IN_FIRMA,
    LIQUIDATA,
    ORIGINALE,
    PDF,
    STATI,
    TRASMESSA,
    Documento,
    Lotto,
    Pratica,
)
from common.contabilita.modelli import Fattura, QuotaFattura, RigaFattura
from common.contratti import assistenti
from common.contratti.modelli import RupAnagrafica
from common.models import nuovo_id

MAX_FATTURE = 500
MAX_FILE_ZIP = 1000
MAX_ZIP = 300 * 1024 * 1024  # decompresso
SECONDI_PREPARA = 20
_CODICE = re.compile(rf"F[-_ ]?([{L.ALFABETO}]{{4}})(?![A-Z0-9])")
OK, SOSTITUITO, DOPPIO, GIA_TRASMESSA = "firmato", "sostituito", "doppio", "gia_trasmessa"
NON_FIRMATO, MODIFICATO, NON_VALIDA, ALTRA_PERSONA = "non_firmato", "modificato", "firma_non_valida", "altra_persona"
NON_RICONOSCIUTO, ILLEGGIBILE = "non_riconosciuto", "illeggibile"


def nome_sicuro(t: str | None, massimo: int) -> str:
    piano = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", piano).strip("-")[:massimo].rstrip("-")


def _nome_file(codice: str, f: Fattura, estensione: str) -> str:
    return "_".join(x for x in (codice, nome_sicuro(f.fornitore, 40), nome_sicuro(f.numero, 30)) if x) + estensione


def _estensione_originale(f: Fattura) -> str:
    nome = (f.percorso or "").lower()
    return ".xml.p7m" if nome.endswith(".xml.p7m") else PurePosixPath(nome).suffix or ".xml"


# --------------------------------------------------------------------------- lotto


async def crea(g: L.Giro, ids: list[str], contenuto: str, conferme: list[str], *, conferma_avvisi: bool) -> tuple[Lotto, list[dict[str, Any]]]:
    """(lotto, escluse). [conferme]: le frasi dell'attestazione spuntate dal RUP: nel documento vanno solo quelle."""
    if contenuto not in CONTENUTI:
        raise L.NonAmmesso("Tipo di documento da firmare non previsto")
    if not 0 < len(ids) <= MAX_FATTURE:
        raise L.NonAmmesso(f"Scegli da 1 a {MAX_FATTURE} fatture")
    attestazione = None
    if contenuto == ATTESTAZIONE:
        testo = (await L.impostazioni(g.s, g.ente_id))["attestazione"]
        voci = [v for v in testo["voci"] if v in conferme]
        if not voci:
            raise L.NonAmmesso("Spunta le frasi che confermi: l'attestazione contiene solo quelle")
        attestazione = {**testo, "voci": voci}
    buone, escluse, con_errori = [], [], []
    for f, quote in await g.fatture(ids):
        p = await g.pratica(f)
        stato = L.stato_giro(f, p)
        motivo = None
        if not g.ambito.firma(q.contratto_id for q in quote):
            motivo = "La firma il RUP del contratto"
        elif stato not in (DA_ESAMINARE, IN_FIRMA, FIRMATA):
            motivo = f"È {STATI[stato].lower()}"
        elif f.da_confermare:
            motivo = "Dati letti da un PDF: confermali prima in Contabilità → Fatture"
        elif not f.percorso and contenuto == ORIGINALE:
            motivo = "Manca il file originale (fattura scritta a mano)"
        if motivo:
            escluse.append(L._esclusa(f, motivo))
            continue
        if peggiore(f.avvisi or []) == ERRORE:
            con_errori.append(L._esclusa(f, "; ".join(a["messaggio"] for a in f.avvisi if a["livello"] == ERRORE)))
        buone.append((f, p))
    if not buone:
        raise L.NonAmmesso("Nessuna delle fatture scelte si può mandare alla firma: " + "; ".join(f"{e['numero']}: {e['motivo']}" for e in escluse[:5])
                           if escluse else "Fatture non trovate")  # fmt: skip
    if con_errori and not conferma_avvisi:
        raise AvvisiDaConfermare(con_errori)
    oggi = date.today()
    n = await g.s.scalar(select(func.count()).select_from(Lotto).where(Lotto.ente_id == g.ente_id, Lotto.utente == g.username, Lotto.nome.like(f"{oggi}%")))
    lotto = Lotto(id=nuovo_id(), ente_id=g.ente_id, nome=f"{oggi}_{(n or 0) + 1:02d}", utente=g.username, firmatario=g.nome, contenuto=contenuto,
                  attestazione=attestazione, stato="aperto", created_at=datetime.now().replace(microsecond=0))  # fmt: skip
    g.s.add(lotto)
    await g.s.flush()
    per_file: dict[str, str] = {}  # più fatture nello stesso file originale: un documento solo da firmare
    for f, p in buone:
        await L._annulla_documento(g, p)
        nome = _nome_file(p.codice, f, _estensione_originale(f) if contenuto == ORIGINALE else ".pdf")
        if contenuto == ORIGINALE:
            nome = per_file.setdefault(f.sha256 or f.id, nome)
        doc = Documento(id=nuovo_id(), lotto_id=lotto.id, fattura_id=f.id, nome_file=nome, annullato=False)
        g.s.add(doc)
        p.documento_id = doc.id
        L._segna(p, IN_FIRMA, g.username)
        await g.evento(f.id, "in_firma", f"Messa alla firma nel lotto {lotto.nome}: {CONTENUTI[contenuto].lower()}",
                       {"attestazione": attestazione["voci"]} if attestazione else None)  # fmt: skip
    await g.s.flush()
    return lotto, escluse


class AvvisiDaConfermare(ValueError):
    def __init__(self, fatture: list[dict[str, Any]]):
        super().__init__("Alcune fatture hanno errori nei controlli: confermi di volerle firmare lo stesso?")
        self.fatture = fatture


async def lotto_di(g: L.Giro, lotto_id: str) -> Lotto:
    lotto = await g.s.get(Lotto, lotto_id)
    if lotto is None or lotto.ente_id != g.ente_id or not (lotto.utente == g.username or g.ambito.admin):
        raise LookupError("Lotto non trovato")
    return lotto


async def documenti_di(g: L.Giro, lotto: Lotto) -> list[Documento]:
    return list((await g.s.scalars(select(Documento).where(Documento.lotto_id == lotto.id, Documento.annullato.is_(False)).order_by(Documento.nome_file))).all())


async def prepara(g: L.Giro, lotto: Lotto, ente: str, secondi: float = SECONDI_PREPARA) -> None:
    """Scrive i file che mancano, finché c'è tempo: l'app richiama finché `da_preparare` è zero."""
    fine = time.monotonic() + secondi
    for doc in await documenti_di(g, lotto):
        if doc.sha256 or doc.errore:
            continue
        if time.monotonic() > fine:
            break
        f = await g.s.get(Fattura, doc.fattura_id)
        p = (await g.s.scalars(select(Pratica).where(Pratica.fattura_id == doc.fattura_id))).one()
        try:
            contenuto, percorso = await _contenuto(g, lotto, f, p.codice, ente)
        except (archivio.FileNonInArchivio, ValueError) as e:
            doc.errore = "Il file originale non è più nell'archivio" if isinstance(e, archivio.FileNonInArchivio) else str(e)
            L._segna(p, DA_ESAMINARE, g.username)
            await g.s.commit()
            continue
        if percorso is None:
            percorso = f"contabilita/liquidazione/{g.ente_id}/{date.today():%Y}/{doc.id}.pdf"
            await asyncio.to_thread(archivio.scrivi, g.archivio_dir, percorso, contenuto)
        doc.percorso, doc.sha256, doc.dimensione = percorso, hashlib.sha256(contenuto).hexdigest(), len(contenuto)
        await g.s.commit()


async def leggibile(g: L.Giro, f: Fattura, codice: str) -> bytes:
    """Copia leggibile: il PDF ricevuto se la fattura è arrivata così, altrimenti quella di AURA."""
    if f.origine == "pdf" and f.percorso:
        return await asyncio.to_thread(archivio.leggi, g.archivio_dir, f.percorso)
    return await asyncio.to_thread(FL.pdf_fattura, f, await _righe(g, f), codice)


async def _righe(g: L.Giro, f: Fattura) -> list[RigaFattura]:
    return list((await g.s.scalars(select(RigaFattura).where(RigaFattura.fattura_id == f.id).order_by(RigaFattura.id))).all())


async def _contenuto(g: L.Giro, lotto: Lotto, f: Fattura, codice: str, ente: str) -> tuple[bytes, str | None]:
    """(contenuto, percorso se il file è già nell'archivio)."""
    if lotto.contenuto == ORIGINALE:
        return await asyncio.to_thread(archivio.leggi, g.archivio_dir, f.percorso), f.percorso
    if lotto.contenuto != ATTESTAZIONE:
        return await leggibile(g, f, codice), f.percorso if f.origine == "pdf" else None
    quote = (await L.quote_di(g.s, [f.id])).get(f.id, [])
    dati = await dati_contratti(g.sd, [q.contratto_id for q in quote if not q.proposta])
    contratti = [f"{x['codice']} - {x['titolo'] or ''}" for x in dati.values()]
    originale = await asyncio.to_thread(archivio.leggi, g.archivio_dir, f.percorso) if f.origine == "pdf" and f.percorso else None
    return await asyncio.to_thread(FL.pdf_con_attestazione, f, await _righe(g, f), codice, ente, lotto.attestazione, contratti, lotto.firmatario, originale), None


def vista_lotto(lotto: Lotto, documenti: list[Documento]) -> dict[str, Any]:
    return {
        "id": lotto.id, "nome": lotto.nome, "utente": lotto.utente, "contenuto": lotto.contenuto, "contenuto_nome": CONTENUTI.get(lotto.contenuto),
        "stato": lotto.stato, "creato_il": lotto.created_at,
        "totale": len(documenti),
        "da_preparare": sum(not d.sha256 and not d.errore for d in documenti), "firmati": sum(bool(d.firmato_sha256) for d in documenti),
        "con_errore": sum(bool(d.errore) for d in documenti),
        "documenti": [{"id": d.id, "fattura_id": d.fattura_id, "nome": d.nome_file, "dimensione": d.dimensione, "errore": d.errore,
                       "pronto": bool(d.sha256), "firmato": d.firmato_nome, "verifica": d.verifica} for d in documenti],
    }  # fmt: skip


async def zip_lotto(g: L.Giro, lotto: Lotto) -> bytes:
    documenti = await _pronti(g, lotto)

    def scrivi() -> bytes:
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
            for nome, percorso in documenti.items():
                z.writestr(nome, archivio.leggi(g.archivio_dir, percorso))
        return b.getvalue()

    return await asyncio.to_thread(scrivi)


async def _pronti(g: L.Giro, lotto: Lotto) -> dict[str, str]:
    documenti = await documenti_di(g, lotto)
    if any(not d.sha256 and not d.errore for d in documenti):
        raise L.NonAmmesso("I documenti non sono ancora tutti pronti")
    pronti = {d.nome_file: d.percorso for d in documenti if d.sha256}
    if not pronti:
        raise L.NonAmmesso("Nel lotto non c'è nessun documento da firmare")
    return pronti


async def annulla(g: L.Giro, lotto: Lotto) -> None:
    """Le fatture non ancora firmate tornano da esaminare; quelle già firmate restano."""
    for doc in await documenti_di(g, lotto):
        p = (await g.s.scalars(select(Pratica).where(Pratica.fattura_id == doc.fattura_id))).first()
        if not doc.firmato_sha256 and p is not None and p.documento_id == doc.id:
            doc.annullato, p.documento_id = True, None
            if p.stato == IN_FIRMA:
                L._segna(p, DA_ESAMINARE, g.username)
            await g.evento(doc.fattura_id, "annullata", f"Tolta dal lotto {lotto.nome}: torna da esaminare")
    lotto.stato, lotto.chiuso_il = "annullato", datetime.now().replace(microsecond=0)
    await g.s.flush()


# --------------------------------------------------------------------------- ricarico dei firmati


def _riga(file: str, esito: str, messaggio: str, **altro: Any) -> dict[str, Any]:
    return {"file": file, "esito": esito, "messaggio": messaggio, **altro}


def apri_zip(file: Iterable[tuple[str, bytes]], max_byte: int) -> tuple[list[tuple[str, bytes]], list[dict[str, Any]]]:
    """I file caricati, con gli ZIP aperti (anche uno dentro l'altro, un livello)."""
    buoni, no, totale = [], [], 0
    da_aprire = [(n, c, 0) for n, c in file]
    while da_aprire:
        nome, contenuto, livello = da_aprire.pop(0)
        if not contenuto.startswith(b"PK\x03\x04"):
            buoni.append((nome, contenuto))
            continue
        if livello > 1:
            no.append(_riga(nome, ILLEGGIBILE, "ZIP dentro uno ZIP: estrai i file"))
            continue
        try:
            with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
                voci = [i for i in z.infolist() if not i.is_dir() and "__MACOSX" not in i.filename and not PurePosixPath(i.filename).name.startswith(".")]
                if len(voci) + len(buoni) > MAX_FILE_ZIP:
                    no.append(_riga(nome, ILLEGGIBILE, f"Troppi file: al massimo {MAX_FILE_ZIP}"))
                    continue
                for i in voci:
                    interno = PurePosixPath(i.filename.replace("\\", "/")).name
                    with z.open(i) as f:
                        dati = f.read(max_byte + 1)
                    totale += len(dati)
                    if totale > MAX_ZIP:
                        no.append(_riga(nome, ILLEGGIBILE, "ZIP troppo grande: dividilo"))
                        break
                    if len(dati) > max_byte:
                        no.append(_riga(interno, ILLEGGIBILE, f"File oltre {max_byte // 1048576} MB"))
                    else:
                        da_aprire.append((interno, dati, livello + 1))
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, OSError) as e:
            no.append(_riga(nome, ILLEGGIBILE, "ZIP protetto da password" if isinstance(e, RuntimeError) else "ZIP rovinato"))
    return buoni, no


@dataclass
class _Atteso:
    doc: Documento
    pratica: Pratica
    fattura: Fattura
    contratti: list[int]


@dataclass
class _Attesi:
    """I documenti che l'utente può ricaricare, per impronta e per codice."""

    per_impronta: dict[tuple[str, int], list[_Atteso]] = field(default_factory=dict)
    per_codice: dict[str, _Atteso] = field(default_factory=dict)
    persone: dict[int | None, list[dict[str, Any]]] = field(default_factory=dict)
    pagine: dict[str, str | None] = field(default_factory=dict)


async def ricarica(g: L.Giro, file: list[tuple[str, bytes]], *, sostituisci: bool = False, motivo_altra_persona: str | None = None,
                   chiave_cifratura: str = "") -> list[dict[str, Any]]:  # fmt: skip
    """Un esito per file. Salva dopo ogni file riconosciuto."""
    attesi = await _attesi(g)
    motivo = " ".join((motivo_altra_persona or "").split()) or None
    if motivo and len(motivo) < 10:
        raise L.NonAmmesso("Scrivi per esteso perché il documento è firmato da un'altra persona")
    esiti = []
    for nome, contenuto in file:
        try:
            letto = await asyncio.to_thread(FI.analizza, contenuto)
        except FI.FirmaNonLeggibile as e:
            esiti.append(_riga(nome, ILLEGGIBILE, str(e)))
            continue
        riga = await _uno(g, attesi, nome, contenuto, letto, sostituisci, motivo, chiave_cifratura)
        esiti.append(riga)
    return esiti


async def _attesi(g: L.Giro) -> _Attesi:
    q = (select(Documento, Pratica, Fattura).join(Pratica, Pratica.documento_id == Documento.id).join(Fattura, Fattura.id == Pratica.fattura_id)
         .where(Pratica.ente_id == g.ente_id, Documento.annullato.is_(False), Documento.sha256.is_not(None), Fattura.eliminato_il.is_(None),
                or_(Pratica.stato.in_((DA_ESAMINARE, IN_FIRMA, FIRMATA)), Pratica.updated_at > datetime.now() - timedelta(days=90)))
         )  # fmt: skip
    righe = (await g.s.execute(q)).all()
    quote: dict[str, list[QuotaFattura]] = {}
    ids = [f.id for _, _, f in righe]
    for i in range(0, len(ids), 500):
        quote |= await L.quote_di(g.s, ids[i : i + 500])
    uscita = _Attesi()
    for d, p, f in righe:
        contratti = [x.contratto_id for x in quote.get(f.id, [])]
        if g.ambito.firma(contratti):
            x = _Atteso(d, p, f, contratti)
            uscita.per_impronta.setdefault((d.sha256, d.dimensione), []).append(x)
            uscita.per_codice[p.codice] = x
    return uscita


def codice_nel_nome(nome: str) -> str | None:
    m = _CODICE.search(nome.upper())
    return f"F-{m.group(1)}" if m else None


async def _uno(g: L.Giro, attesi: _Attesi, nome: str, contenuto: bytes, letto: FI.FileFirmato, sostituisci: bool, motivo: str | None,
               chiave_cifratura: str) -> dict[str, Any]:  # fmt: skip
    dal_nome = attesi.per_codice.get(codice_nel_nome(nome) or "")
    trovato, livello, riscritto = await _cerca(g, attesi, letto, dal_nome)
    if trovato is None:
        if dal_nome is not None:
            dati = _dati(dal_nome)
            if letto.firme:
                return _riga(nome, MODIFICATO, "Dal nome è il documento di questa fattura, ma il contenuto firmato non è quello scaricato da AURA: "
                                               "scaricalo di nuovo e firma quello", **dati)  # fmt: skip
            xades = b"Signature" in letto.documento[-20000:] and b"xmldsig" in letto.documento
            return _riga(nome, NON_FIRMATO, "Firma XAdES dentro l'XML: AURA riconosce p7m e PDF firmati" if xades else "Il file non contiene una firma", **dati)
        return _riga(nome, NON_RICONOSCIUTO, "Non corrisponde a nessuno dei documenti scaricati per la firma"
                     + ("" if letto.firme else " e non è firmato"))  # fmt: skip
    x = trovato[0]
    dati = _dati(x)
    firme = letto.firme if riscritto else FI.firme_del_documento(letto, livello, x.doc.dimensione)
    if not firme:
        return _riga(nome, NON_FIRMATO, "È il documento scaricato, ma senza firma", **dati)
    stato = L.stato_giro(x.fattura, x.pratica)
    if stato in (TRASMESSA, LIQUIDATA):
        return _riga(nome, GIA_TRASMESSA, f"La fattura è già {STATI[stato].lower()}: il documento non si cambia", **dati)
    sha = hashlib.sha256(contenuto).hexdigest()
    if x.doc.firmato_sha256 == sha:
        return _riga(nome, DOPPIO, "Già caricato", **dati)
    if errori := [e for f in firme for e in f.errori]:
        return _riga(nome, NON_VALIDA, "; ".join(dict.fromkeys(errori)), firme=[f.vista() for f in firme], **dati)
    avvisi = [a for f in firme for a in f.avvisi]
    if riscritto:
        avvisi.append("Il programma di firma ha riscritto il PDF: le pagine sono uguali a quelle scaricate")
    elif livello == len(letto.contenuti) - 1 and len(letto.documento) > x.doc.dimensione:
        originale = await asyncio.to_thread(archivio.leggi, g.archivio_dir, x.doc.percorso)
        if not await asyncio.to_thread(FI.aggiunte_innocue, originale, letto.documento):
            return _riga(nome, MODIFICATO, "Dopo lo scarico le pagine del PDF sono state cambiate (testo, note o timbri aggiunti)", **dati)
    persona = await _persona(g, attesi, x, firme, chiave_cifratura)
    if persona is False and not motivo:
        chi = ", ".join(dict.fromkeys(f.firmatario or "sconosciuto" for f in firme))
        return _riga(nome, ALTRA_PERSONA, f"Firmato da {chi}, che non risulta il RUP: per accettarlo scrivi il motivo", firme=[f.vista() for f in firme], **dati)
    if persona is None:
        avvisi.append("Il nome nel certificato non si può confrontare con quello dell'utente")
    if x.doc.firmato_sha256 and not sostituisci:
        return _riga(nome, DOPPIO, f"Per questa fattura c'è già «{x.doc.firmato_nome}»: per usare questo scegli «Sostituisci»", **dati)
    esito = SOSTITUITO if x.doc.firmato_sha256 else OK
    verifica = await _registra_firma(g, trovato, nome, contenuto, firme, avvisi, persona, motivo)
    messaggio = "Firma integra" + (f"; {len(trovato)} fatture nello stesso file" if len(trovato) > 1 else "")
    return _riga(nome, esito, messaggio, firme=verifica["firme"], avvisi=verifica["avvisi"], **dati)


async def _registra_firma(g: L.Giro, trovato: list[_Atteso], nome: str, contenuto: bytes, firme: list[FI.Firma], avvisi: list[str], persona: bool | None,
                          motivo: str | None) -> dict[str, Any]:  # fmt: skip
    """Archivia il file firmato e segna firmate le sue fatture. Fa commit."""
    sha = hashlib.sha256(contenuto).hexdigest()
    verifica = {"firme": [f.vista() for f in firme], "avvisi": list(dict.fromkeys(avvisi)), "avvertenza": FI.AVVERTENZA,
                "persona": {True: "corrisponde", False: "altra", None: "non_confrontabile"}[persona], "motivo_altra_persona": motivo if persona is False else None}  # fmt: skip
    estensione = ".p7m" if any(f.tipo == "cades" for f in firme) else ".pdf"
    percorso = f"contabilita/liquidazione/{g.ente_id}/{date.today():%Y}/{nuovo_id()}{estensione}"
    await asyncio.to_thread(archivio.scrivi, g.archivio_dir, percorso, contenuto)
    for y in trovato:  # più fatture nello stesso file
        d = y.doc
        d.firmato_nome, d.firmato_percorso, d.firmato_sha256, d.firmato_dimensione = _nome_firmato(d.nome_file, estensione), percorso, sha, len(contenuto)
        d.verifica, d.firmato_da, d.firmato_il = verifica, g.username, datetime.now().replace(microsecond=0)
        L._segna(y.pratica, FIRMATA, g.username)
        if y.fattura.stato == "ricevuta":
            L.stato_fattura(y.fattura, "verificata", g.username, "Firmata dal RUP")
        await g.evento(y.fattura.id, "firmata", f"Documento firmato caricato: {nome}; firmatario {', '.join(f.firmatario or 'sconosciuto' for f in firme)}"
                       + (f"; accettato con motivo: {motivo}" if persona is False else ""), {"sha256": sha, "originale": d.sha256, "esito": "integra"})  # fmt: skip
    await g.s.commit()
    return verifica


class AltraPersona(ValueError):
    """Il firmatario non risulta il RUP: si accetta solo con un motivo."""


async def carica_libero(g: L.Giro, fattura_id: str, nome: str, contenuto: bytes, *, motivo_altra_persona: str | None = None, chiave_cifratura: str = "") -> None:
    """Il documento firmato di una fattura precisa, anche se non viene da un lotto: la firma e il file li gestisce chi firma. Se il
    contenuto non è quello che AURA conosce lo accetta e lo scrive fra gli avvisi."""
    f, quote = await g.fattura(fattura_id)
    contratti = [q.contratto_id for q in quote]
    if not g.ambito.firma(contratti):
        raise PermissionError("Il documento firmato lo carica il RUP del contratto")
    p = await g.pratica(f)
    stato = L.stato_giro(f, p)
    if stato not in (DA_ESAMINARE, IN_FIRMA, FIRMATA):
        raise L.NonAmmesso(f"La fattura è {STATI[stato].lower()}: il documento non si cambia")
    if f.da_confermare:
        raise L.NonAmmesso("Dati letti da un PDF: confermali prima in Contabilità → Fatture")
    motivo = " ".join((motivo_altra_persona or "").split()) or None
    if motivo and len(motivo) < 10:
        raise L.NonAmmesso("Scrivi per esteso perché il documento è firmato da un'altra persona")
    try:
        letto = await asyncio.to_thread(FI.analizza, contenuto)
    except FI.FirmaNonLeggibile as e:
        raise L.NonAmmesso(str(e)) from e
    if not letto.firme:
        raise L.NonAmmesso("Il file non contiene una firma digitale (PDF firmato o p7m)")
    if errori := [e for x in letto.firme for e in x.errori]:
        raise L.NonAmmesso("; ".join(dict.fromkeys(errori)))
    interno = hashlib.sha256(letto.documento).hexdigest()
    altra = (await g.s.scalars(select(Fattura).where(Fattura.ente_id == g.ente_id, Fattura.sha256 == interno, Fattura.id != f.id, Fattura.eliminato_il.is_(None)))).first()
    if altra is not None and f.sha256 != interno:
        raise L.NonAmmesso(f"È il documento di un'altra fattura: {altra.fornitore or ''} n. {altra.numero}")
    doc = await g.s.get(Documento, p.documento_id) if p.documento_id else None
    noti = [(d, n) for d, n in ((doc.sha256, doc.dimensione) if doc else (None, None), (f.sha256, None)) if d]
    uguale = interno in {d for d, _ in noti} or bool(doc and doc.sha256 and FI.corrisponde(letto, doc.sha256, doc.dimensione))
    avvisi = [a for x in letto.firme for a in x.avvisi]
    if not uguale:
        avvisi.append("Il documento firmato non è quello che AURA conosce: controlla che sia di questa fattura")
    attesi, x = _Attesi(), _Atteso(doc, p, f, contratti)
    persona = await _persona(g, attesi, x, letto.firme, chiave_cifratura)
    if persona is False and not motivo:
        chi = ", ".join(dict.fromkeys(y.firmatario or "sconosciuto" for y in letto.firme))
        raise AltraPersona(f"Firmato da {chi}, che non risulta il RUP: per accettarlo scrivi il motivo")
    if persona is None:
        avvisi.append("Il nome nel certificato non si può confrontare con quello dell'utente")
    if doc is None:
        adesso = datetime.now().replace(microsecond=0)
        lotto = Lotto(id=nuovo_id(), ente_id=g.ente_id, nome=f"{adesso:%Y-%m-%d} {p.codice}", utente=g.username, firmatario=g.nome,
                      contenuto=ORIGINALE if interno == f.sha256 else PDF, stato="chiuso", created_at=adesso, chiuso_il=adesso)  # fmt: skip
        g.s.add(lotto)
        await g.s.flush()
        estensione = _estensione_originale(f) if interno == f.sha256 else ".pdf" if letto.documento.startswith(b"%PDF-") else ".xml"
        x.doc = Documento(id=nuovo_id(), lotto_id=lotto.id, fattura_id=f.id, nome_file=_nome_file(p.codice, f, estensione), sha256=interno,
                          dimensione=len(letto.documento), annullato=False)  # fmt: skip
        g.s.add(x.doc)
        p.documento_id = x.doc.id
        await g.s.flush()
    await _registra_firma(g, [x], nome, contenuto, letto.firme, avvisi, persona, motivo)


def _nome_firmato(nome: str, estensione: str) -> str:
    return f"{nome}.p7m" if estensione == ".p7m" else f"{nome.removesuffix('.pdf')}_firmato.pdf"


def _dati(x: _Atteso) -> dict[str, Any]:
    return {"fattura_id": x.fattura.id, "numero": x.fattura.numero, "fornitore": x.fattura.fornitore, "codice": x.pratica.codice}


async def _cerca(g: L.Giro, attesi: _Attesi, letto: FI.FileFirmato, dal_nome: _Atteso | None) -> tuple[list[_Atteso] | None, int, bool]:
    """Il documento scaricato che sta dentro il file: prima quello indicato dal nome (di solito è lui), poi tutti."""

    def prova(sha: str, dimensione: int) -> tuple[int, bool] | None:
        return FI.corrisponde(letto, sha, dimensione)

    if dal_nome is not None and (r := prova(dal_nome.doc.sha256, dal_nome.doc.dimensione)):
        return attesi.per_impronta[(dal_nome.doc.sha256, dal_nome.doc.dimensione)], *r

    def tutti():
        per_dimensione: dict[int, set[str]] = {}
        for sha, dimensione in attesi.per_impronta:
            per_dimensione.setdefault(dimensione, set()).add(sha)
        for i, c in enumerate(letto.contenuti):
            pdf, h, fatto = c.startswith(b"%PDF-"), hashlib.sha256(), 0
            for dimensione in sorted(per_dimensione):  # un solo passaggio sui byte: l'impronta dei primi N si prende strada facendo
                if dimensione > len(c):
                    break
                h.update(memoryview(c)[fatto:dimensione])
                fatto = dimensione
                if (pdf or dimensione == len(c)) and (sha := h.copy().hexdigest()) in per_dimensione[dimensione]:
                    return (sha, dimensione), i
        return None

    if r := await asyncio.to_thread(tutti):
        return attesi.per_impronta[r[0]], r[1], False
    if dal_nome is not None and dal_nome.doc.nome_file.endswith(".pdf") and any(f.tipo == "pades" for f in letto.firme):
        originale = await asyncio.to_thread(archivio.leggi, g.archivio_dir, dal_nome.doc.percorso)
        pagine = await asyncio.to_thread(FI.impronta_pagine, originale)
        if await asyncio.to_thread(FI.corrisponde, letto, dal_nome.doc.sha256, dal_nome.doc.dimensione, pagine):
            return [dal_nome], len(letto.contenuti) - 1, True
    return None, 0, False


async def _persona(g: L.Giro, attesi: _Attesi, x: _Atteso, firme: list[FI.Firma], chiave_cifratura: str) -> bool | None:
    """Vero se una firma è dell'utente o del RUP (o assistente) di uno dei contratti della fattura."""
    persone = await _persone(g, attesi, None, chiave_cifratura)
    for c in x.contratti:
        persone = persone + await _persone(g, attesi, c, chiave_cifratura)
    esiti = [FI.stessa_persona(f, p["cf_uguale"](f), p["nome"]) for f in firme for p in persone]
    return True if True in esiti else None if None in esiti or not esiti else False


async def _persone(g: L.Giro, attesi: _Attesi, contratto_id: int | None, chiave_cifratura: str) -> list[dict[str, Any]]:
    """[{"nome", "cf_uguale"}] dell'utente (None) o del RUP e dell'assistente del contratto. Il codice fiscale non si decifra: si
    confronta l'impronta."""
    if contratto_id in attesi.persone:
        return attesi.persone[contratto_id]
    from common.contratti.rup_anagrafica import impronta_cf
    from common.dati_ente.modelli import Contratto

    rup = await assistenti.rup_attivi(g.sd)
    if contratto_id is None:
        email = {assistenti.norm(g.ambito.rup_email or g.email)}
    else:
        email = {assistenti.norm(await g.sd.scalar(select(Contratto.rup_email).where(Contratto.id == contratto_id)))}
        if await assistenti.disponibile(g.sd):
            email.add(assistenti.norm(await g.sd.scalar(select(Contratto.assistente_rup_email).where(Contratto.id == contratto_id))))
    impronte = {assistenti.norm(a.email): a.codice_fiscale_impronta for a in (await g.s.scalars(select(RupAnagrafica).where(
        RupAnagrafica.ente_id == g.ente_id, func.lower(RupAnagrafica.email).in_(email)))).all()}  # fmt: skip
    nomi = [(e, rup[e].nome) for e in email if e in rup]
    if contratto_id is None and not nomi:
        nomi = [(assistenti.norm(g.email), g.nome)]

    def confronto(impronta: str | None):
        def cf_uguale(f: FI.Firma) -> bool | None:
            return impronta_cf(f.codice_fiscale, chiave_cifratura) == impronta if impronta and chiave_cifratura and f.codice_fiscale else None

        return cf_uguale

    attesi.persone[contratto_id] = [{"nome": n, "cf_uguale": confronto(impronte.get(e))} for e, n in nomi]
    return attesi.persone[contratto_id]
