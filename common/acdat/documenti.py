"""Documenti nei due sensi con la Documents API 1.0 di un ACDat.

**Da prendere**: la persona sceglie nelle pagine dell'ACDat (lo standard non ha un elenco né una ricerca); AURA mette in coda e
il worker scarica. Un IFC diventa una versione di un modello BIM con la sede e il contratto del progetto; gli altri file vanno in
`<bim>/_acdat/<collegamento>/…`. Poi si controlla se ci sono versioni nuove dei documenti seguiti: si propongono, o si prendono
da sole se il progetto lo prevede.

**Da inviare**: versioni BIM scelte da una persona, con anteprima e conferma; cartella e metadati si indicano nelle pagine
dell'ACDat, poi il worker manda le parti."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select, update

from common import percorsi
from common.acdat import capacita as K
from common.acdat.cliente import ClienteAcdat
from common.acdat.modelli import (ENTRATA, IMPORTATO, IN_CODA, INVIATO, PROPOSTO, USCITA, AcdatCollegamento, AcdatDocumento, AcdatOperazione,
                                  AcdatProgetto, registra)  # fmt: skip
from common.acdat.rete import ErroreAcdat, NonOfferto, NonPermesso, Rifiutata, RispostaNonValida
from common.acdat.segnalazioni import annota, impronta, numera
from common.bim import archivio as A
from common.bim import bcf as BCF
from common.bim.modelli import ERRORE as VERSIONE_IN_ERRORE
from common.bim.modelli import IN_CODA as DA_CONVERTIRE
from common.bim.modelli import BimModello, BimVersione, adesso, impostazioni_ente

log = logging.getLogger("common.acdat")

CARTELLA = "_acdat"
MAX_SCELTI, MAX_INVIO = 200, 50
# si conservano senza aprirli; i programmi eseguibili no
ESTENSIONI = {".pdf", ".p7m", ".docx", ".doc", ".odt", ".xlsx", ".xls", ".ods", ".csv", ".txt", ".rtf", ".pptx", ".odp", ".jpg", ".jpeg", ".png", ".webp",
              ".heic", ".tif", ".tiff", ".svg", ".dwg", ".dxf", ".dwf", ".dwfx", ".dgn", ".rvt", ".rfa", ".nwc", ".nwd", ".skp", ".pln", ".zip", ".7z", ".bcf",
              ".bcfzip", ".ids", ".xml", ".json", ".ifcxml", ".gml", ".e57", ".las", ".laz", ".ply", ".glb", ".gltf", ".mpp", ".xer", ".eml", ".msg", ".mp4"}  # fmt: skip
_IMPRONTA = re.compile(r"sha-?256", re.I)


class ErroreDocumento(Exception):
    """Messaggio per l'utente: ritentare non serve."""


def e_ifc(nome: str) -> bool:
    return nome.lower().endswith(A.ESTENSIONI)


def motivo_rifiuto(nome: str, dimensione: int | None, massimo_mb: int) -> str | None:
    est = Path(nome).suffix.lower()
    if not e_ifc(nome) and est not in ESTENSIONI:
        return f"Formato {est or 'senza estensione'} non ammesso"
    if dimensione is not None and dimensione > massimo_mb * 1024 * 1024:
        return f"File troppo grande: massimo {massimo_mb} MB per questo collegamento"
    return None


# --- da prendere -------------------------------------------------------------------------------------------------


async def conosciuti(db, c: AcdatCollegamento, voci: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Le voci scelte nell'ACDat, da mostrare: con quelle già prese e quelle che AURA rifiuta."""
    righe = (await db.scalars(select(AcdatDocumento).where(AcdatDocumento.collegamento_id == c.id,
                                                           AcdatDocumento.esterno_id.in_({v["documento_id"] for v in voci})))).all()  # fmt: skip
    gia = {(r.esterno_id, r.versione_esterna): r for r in righe}
    modelli = {r.esterno_id: r.modello_id for r in righe if r.modello_id}
    fuori = []
    for v in voci:
        r = gia.get((v["documento_id"], v["versione"]))
        fuori.append({k: v[k] for k in ("documento_id", "versione", "titolo", "nome_file", "dimensione", "creato")} | {
            "ifc": e_ifc(v["nome_file"]), "gia_preso": bool(r and r.stato in (IMPORTATO, INVIATO)), "modello_id": modelli.get(v["documento_id"]),
            "rifiuto": motivo_rifiuto(v["nome_file"], v["dimensione"], c.massimo_mb)})  # fmt: skip
    return fuori


async def accoda(db, c: AcdatCollegamento, p: AcdatProgetto | None, v: dict[str, Any], fuso, *, stato: str = IN_CODA, segue: bool = True,
                 opzioni: dict[str, Any] | None = None, user_id: str | None = None, utente: str | None = None) -> AcdatDocumento | None:  # fmt: skip
    """La riga del documento, in coda per il worker (o proposta). None se questa versione c'è già."""
    d = await db.scalar(select(AcdatDocumento).where(AcdatDocumento.collegamento_id == c.id, AcdatDocumento.esterno_id == v["documento_id"],
                                                     AcdatDocumento.versione_esterna == v["versione"]).with_for_update())  # fmt: skip
    if d is not None and (d.stato in (IMPORTATO, INVIATO, "in_corso") or stato == PROPOSTO):
        return None
    if motivo := motivo_rifiuto(v["nome_file"], v["dimensione"], c.massimo_mb):
        if stato == IN_CODA:
            raise ErroreDocumento(f"«{v['nome_file']}»: {motivo}")
    if d is None:
        d = AcdatDocumento(id=str(uuid.uuid4()), ente_id=c.ente_id, collegamento_id=c.id, esterno_id=v["documento_id"], versione_esterna=v["versione"],
                           direzione=ENTRATA)  # fmt: skip
        db.add(d)
    d.progetto_id, d.indice_esterno, d.titolo, d.nome_file = p.id if p else None, v["indice"], v["titolo"], v["nome_file"]
    d.dimensione, d.link, d.creato_esterno = v["dimensione"], v["link"], BCF._data(v["creato"], fuso)
    d.stato, d.segue, d.opzioni, d.errore, d.tentativi, d.prossimo_il = stato, segue, opzioni, None, 0, None
    d.richiesto_da, d.richiesto_nome = user_id, utente
    return d


async def versioni_nuove(sessioni, cliente: ClienteAcdat, c: AcdatCollegamento, p: AcdatProgetto, fuso) -> dict[str, int]:
    """Versioni più nuove dei documenti seguiti del progetto: proposte, o in coda se il progetto le prende da solo."""
    async with sessioni() as db:
        righe = (await db.scalars(select(AcdatDocumento).where(
            AcdatDocumento.collegamento_id == c.id, AcdatDocumento.progetto_id == p.id, AcdatDocumento.segue.is_(True)))).all()  # fmt: skip
    ultime: dict[str, AcdatDocumento] = {}
    for r in righe:
        if r.stato in (IMPORTATO, INVIATO) and (r.esterno_id not in ultime or r.indice_esterno > ultime[r.esterno_id].indice_esterno):
            ultime[r.esterno_id] = r
    conti = {"controllati": len(ultime), "nuovi": 0}
    if not ultime:
        return conti
    K.richiedi(c, "documenti.versioni")
    ids = list(ultime)
    for i in range(0, len(ids), 100):
        for v in await cliente.ultime_versioni(ids[i : i + 100]):
            prima = ultime.get(v["documento_id"])
            if prima is None or v["indice"] <= prima.indice_esterno:
                continue
            async with sessioni() as db:
                nuovo = await accoda(db, c, p, v, fuso, stato=IN_CODA if p.importa_nuovi and not motivo_rifiuto(v["nome_file"], v["dimensione"], c.massimo_mb)
                                     else PROPOSTO, opzioni={"modello_id": prima.modello_id} if prima.modello_id else None)  # fmt: skip
                if nuovo is not None:
                    conti["nuovi"] += 1
                    registra(db, c, "versione_nuova", direzione=ENTRATA, oggetto=f"{v['titolo']} ({v['versione']})", dettaglio={"progetto": p.nome})
                    await db.commit()
    return conti


async def _codice_sede(dbn, sede_id: int | None) -> str | None:
    if dbn is None or sede_id is None:
        return None
    from common.dati_ente import scrittura
    from common.dati_ente.modelli import Sede

    s = await scrittura.leggi(dbn, Sede, sede_id)
    return s.codice if s is not None else None


async def importa(sessioni, sessioni_dati, cliente: ClienteAcdat, documento_id: str) -> AcdatDocumento:
    """Scarica un documento in corso di lavorazione e lo registra (worker). Il file passa dai caricamenti di common/bim."""
    async with sessioni() as db:
        d = await db.get(AcdatDocumento, documento_id)
        c = await db.get(AcdatCollegamento, d.collegamento_id)
        p = await db.get(AcdatProgetto, d.progetto_id) if d.progetto_id else None
        base = await percorsi.percorso_ente(db, d.ente_id, "bim")
        imp = await impostazioni_ente(db, d.ente_id)
    K.richiedi(c, "documenti.scaricamento")
    if motivo := motivo_rifiuto(d.nome_file, d.dimensione, c.massimo_mb):
        raise ErroreDocumento(motivo)
    massimo = c.massimo_mb * 1024 * 1024
    await asyncio.to_thread(A.pronta, percorsi.radice(), base, True)
    await asyncio.to_thread(A.controlla_spazio, base, (d.dimensione or 0) * 2)
    arrivo = str(uuid.uuid4())
    await asyncio.to_thread(A.apri_caricamento, base, arrivo)
    try:
        file = A.dentro(base, f"{A.CARICAMENTI}/{arrivo}/parziale")
        link, metadati, sha = await _scarica(sessioni, cliente, c, d, file, massimo)
        if e_ifc(d.nome_file):
            fatto = await _versione_bim(sessioni, sessioni_dati, d, p, base, file, imp["dimensione_massima_mb"] * 1024 * 1024)
        else:
            relativo = f"{CARTELLA}/{c.id}/{hashlib.sha256(d.esterno_id.encode()).hexdigest()[:16]}/{d.id}/{d.nome_file}"
            await asyncio.to_thread(_sposta, file, A.dentro(base, relativo), base)
            fatto = {"percorso": relativo}
    finally:
        await asyncio.to_thread(A.chiudi_caricamento, base, arrivo)
    async with sessioni() as db:
        d = await db.get(AcdatDocumento, documento_id)
        d.stato, d.errore, d.finito_il, d.worker, d.sha256 = IMPORTATO, fatto.pop("nota", None), adesso(), None, sha
        d.link, d.metadati = link, metadati
        for k, v in fatto.items():
            setattr(d, k, v)
        c = await db.get(AcdatCollegamento, d.collegamento_id)
        registra(db, c, "documento_preso", utente=d.richiesto_nome, direzione=ENTRATA, oggetto=f"{d.titolo} ({d.versione_esterna})",
                 dettaglio={"file": d.nome_file, "byte": d.dimensione, "sha256": sha, "modello_id": d.modello_id})  # fmt: skip
        await db.commit()
    return d


async def _scarica(sessioni, cliente: ClienteAcdat, c, d: AcdatDocumento, file: Path, massimo: int):
    """(link, metadati, sha256). Un indirizzo di scaricamento può scadere: si richiede una volta alla risorsa del documento."""
    link = dict(d.link or {})
    if not link.get("document_version_download"):
        raise RispostaNonValida("L'ACDat non ha dato l'indirizzo per scaricare il documento")
    try:
        _, sha = await cliente.scarica(link["document_version_download"], file, massimo, d.dimensione)
    except (NonOfferto, NonPermesso, Rifiutata):
        if not link.get("document_version"):
            raise
        nuova = await cliente.versione(link["document_version"])
        if nuova["documento_id"] != d.esterno_id or nuova["versione"] != d.versione_esterna or not nuova["link"].get("document_version_download"):
            raise
        link = nuova["link"]
        _, sha = await cliente.scarica(link["document_version_download"], file, massimo, d.dimensione)
    await annota(sessioni, c, "documenti.scaricamento")
    metadati = None
    if link.get("document_version_metadata"):
        try:
            metadati = await cliente.metadati(link["document_version_metadata"])
        except ErroreAcdat as e:
            log.info("Metadati di un documento non letti: %s", type(e).__name__)
    for m in metadati or []:
        # alcuni servizi dichiarano l'impronta: se c'è deve tornare
        if _IMPRONTA.fullmatch(m["nome"]) and m["valore"] and re.fullmatch(r"[0-9a-fA-F]{64}", m["valore"][0]) and m["valore"][0].lower() != sha:
            raise RispostaNonValida("Il file arrivato non ha l'impronta SHA-256 dichiarata dall'ACDat")
    return link, metadati, sha


def _sposta(da: Path, a: Path, base: Path) -> None:
    try:
        a.parent.mkdir(parents=True, exist_ok=True)
        da.replace(a)
    except OSError as e:
        raise A.spiega(e, base) from e


async def _versione_bim(sessioni, sessioni_dati, d: AcdatDocumento, p: AcdatProgetto | None, base: Path, file: Path, massimo: int) -> dict[str, Any]:
    """Una versione del modello, come quelle caricate dall'interfaccia: la converte il worker del BIM."""
    scelte = d.opzioni or {}
    async with sessioni() as db:
        m = None
        # lo stesso documento va sempre nello stesso modello
        modello_id = scelte.get("modello_id") or await db.scalar(select(AcdatDocumento.modello_id).where(
            AcdatDocumento.collegamento_id == d.collegamento_id, AcdatDocumento.esterno_id == d.esterno_id, AcdatDocumento.modello_id.is_not(None)).limit(1))  # fmt: skip
        if modello_id:
            m = await db.scalar(select(BimModello).where(BimModello.id == modello_id, BimModello.ente_id == d.ente_id, BimModello.eliminato_il.is_(None)))
        if m is None:
            m = BimModello(id=str(uuid.uuid4()), ente_id=d.ente_id, titolo=(scelte.get("titolo") or d.titolo)[:255], sede_id=p.sede_id if p else None,
                           contratto_id=p.contratto_id if p else None, disciplina=scelte.get("disciplina") or (p.disciplina if p else "altro"),
                           fase=scelte.get("fase") or (p.fase if p else "progetto"), creato_da=d.richiesto_nome or "ACDat", note="Preso da un ACDat")  # fmt: skip
    codice = None
    if sessioni_dati is not None:
        async with sessioni_dati() as dbn:
            codice = await _codice_sede(dbn, m.sede_id)
    dove = A.cartella_arrivo(codice, m.id)
    try:
        sha, dimensione = await asyncio.to_thread(A.deposita, base, file, dove, massimo)
        async with sessioni() as db:
            if await db.get(BimModello, m.id) is None:
                db.add(m)
                await db.flush()
            uguale = await db.scalar(select(BimVersione).where(BimVersione.modello_id == m.id, BimVersione.sha256 == sha,
                                                               BimVersione.stato != VERSIONE_IN_ERRORE).limit(1))  # fmt: skip
            if uguale is not None:
                await asyncio.to_thread(A.butta, base, dove)
                return {"modello_id": m.id, "versione_id": uguale.id, "nota": f"Il file era già in AURA: versione {uguale.numero}"}
            v = BimVersione(id=str(uuid.uuid4()), ente_id=d.ente_id, modello_id=m.id, nome_file=str(Path(d.nome_file).with_suffix(".ifc"))[-255:],
                            sha256=sha, dimensione=dimensione, stato=DA_CONVERTIRE, cartella=dove, creato_da=d.richiesto_nome or "ACDat", creato_il=adesso())  # fmt: skip
            await numera(db, d.ente_id, v, "numero", BimVersione.modello_id == m.id)
            v.cartella = A.cartella_versione(codice, m.id, v.numero)
            await asyncio.to_thread(A.sposta, base, dove, v.cartella)
            dove = v.cartella
            await db.execute(update(BimModello).where(BimModello.id == m.id).values(aggiornato_il=adesso()))
            await db.commit()
            return {"modello_id": m.id, "versione_id": v.id}
    except BaseException:
        await asyncio.to_thread(A.butta, base, dove)
        raise


# --- da inviare ----------------------------------------------------------------------------------------------------


async def piano_invio(db, c: AcdatCollegamento, p: AcdatProgetto | None, versioni: list[str]) -> list[dict[str, Any]]:
    """I file che partirebbero: versioni BIM dell'ente, con il documento dell'ACDat che aggiornano se si conosce."""
    righe = (await db.execute(select(BimVersione, BimModello).join(BimModello, BimModello.id == BimVersione.modello_id).where(
        BimVersione.id.in_(versioni[:MAX_INVIO]), BimVersione.ente_id == c.ente_id, BimModello.eliminato_il.is_(None))
        .order_by(BimModello.titolo, BimVersione.numero))).all()  # fmt: skip
    fuori = []
    for v, m in righe:
        noto = await db.scalar(select(AcdatDocumento).where(AcdatDocumento.collegamento_id == c.id, AcdatDocumento.modello_id == m.id,
                                                            AcdatDocumento.stato.in_((IMPORTATO, INVIATO)))
                               .order_by(AcdatDocumento.indice_esterno.desc()).limit(1))  # fmt: skip
        fuori.append({"versione_id": v.id, "modello_id": m.id, "titolo": m.titolo, "numero": v.numero, "nome_file": v.nome_file, "dimensione": v.dimensione,
                      "sha256": v.sha256, "cartella": v.cartella, "documento_id": noto.esterno_id if noto else None,
                      "aggiorna": f"{noto.titolo} ({noto.versione_esterna})" if noto else None,
                      "gia_presente": bool(noto and noto.versione_id == v.id)})  # fmt: skip
    return fuori


def impronta_invio(c: AcdatCollegamento, p: AcdatProgetto | None, file: list[dict[str, Any]]) -> str:
    return impronta([c.url_base, p.id if p else None, [[f["versione_id"], f["sha256"], f["nome_file"], f["documento_id"]] for f in file]])


def intestazione_ifc(percorso: Path) -> str:
    """L'HEADER dell'IFC, dove i programmi scrivono autore e organizzazione: per il controllo delle uscite."""
    with open(percorso, "rb") as f:
        return f.read(64 * 1024).split(b"ENDSEC;", 1)[0].decode("latin-1")


async def invia(sessioni, cliente: ClienteAcdat, operazione_id: str, url: str) -> dict[str, Any]:
    """Dopo il passaggio nel browser (worker): istruzioni, parti, chiusura, un file alla volta."""
    async with sessioni() as db:
        o = await db.get(AcdatOperazione, operazione_id)
        c = await db.get(AcdatCollegamento, o.collegamento_id)
        p = await db.get(AcdatProgetto, o.progetto_id) if o.progetto_id else None
        base = await percorsi.percorso_ente(db, o.ente_id, "bim")
    file = o.dati["file"]
    contesto, istruzioni = await cliente.istruzioni_invio(url, [{"session_file_id": f["sessione"], "size_in_bytes": f["dimensione"]} for f in file])
    esiti = []
    for f in file:
        fatto: dict[str, Any] = {"nome_file": f["nome_file"], "titolo": f["titolo"], "errore": None}
        try:
            if f["sessione"] not in istruzioni:
                raise RispostaNonValida("L'ACDat non ha dato istruzioni per questo file")
            percorso = A.dentro(base, f"{f['cartella']}/{A.ORIGINALE}")
            if not await asyncio.to_thread(percorso.is_file) or await asyncio.to_thread(A.impronta, percorso) != f["sha256"]:
                raise ErroreDocumento("Il file nell'archivio non è più quello dell'anteprima: non è partito")

            async def segna(fatte: int, totale: int) -> None:
                async with sessioni() as db:
                    await db.execute(update(AcdatOperazione).where(AcdatOperazione.id == operazione_id).values(battito_il=adesso()))
                    await db.commit()

            v = await cliente.invia_file(percorso, f["dimensione"], istruzioni[f["sessione"]], segna)
            await annota(sessioni, c, "documenti.invio")
            fatto |= {"documento_id": v["documento_id"], "versione": v["versione"]}
            async with sessioni() as db:
                d = await db.scalar(select(AcdatDocumento).where(AcdatDocumento.collegamento_id == c.id, AcdatDocumento.esterno_id == v["documento_id"],
                                                                 AcdatDocumento.versione_esterna == v["versione"]))  # fmt: skip
                if d is None:
                    d = AcdatDocumento(ente_id=c.ente_id, collegamento_id=c.id, esterno_id=v["documento_id"], versione_esterna=v["versione"])
                    db.add(d)
                d.progetto_id, d.indice_esterno, d.titolo, d.nome_file, d.dimensione = p.id if p else None, v["indice"], v["titolo"], v["nome_file"], f["dimensione"]
                d.link, d.direzione, d.stato, d.modello_id, d.versione_id, d.sha256 = v["link"], USCITA, INVIATO, f["modello_id"], f["versione_id"], f["sha256"]
                d.richiesto_da, d.richiesto_nome, d.finito_il, d.segue = o.user_id, o.username, adesso(), True
                await db.commit()
        except (ErroreAcdat, ErroreDocumento, A.ErroreArchivio) as e:
            fatto["errore"] = str(e)
        async with sessioni() as db:
            registra(db, c, "documento_inviato", utente=o.username, direzione=USCITA, oggetto=f"{f['titolo']} v{f['numero']} – {f['nome_file']}",
                     esito="errore" if fatto["errore"] else "ok",
                     dettaglio={"byte": f["dimensione"], "sha256": f["sha256"], "versione_acdat": fatto.get("versione"), "errore": fatto["errore"]})  # fmt: skip
            await db.commit()
        esiti.append(fatto)
    if contesto and p is not None:
        async with sessioni() as db:
            await db.execute(update(AcdatProgetto).where(AcdatProgetto.id == p.id).values(contesto_documenti=contesto))
            await db.commit()
    return {"file": esiti, "riusciti": sum(e["errore"] is None for e in esiti), "non_riusciti": sum(e["errore"] is not None for e in esiti)}


