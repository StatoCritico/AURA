"""AURA – Contabilità: file XPWE, prospetti e confronti (23/12/2026, progettazione/aura_contabilita.md).

I SAL stanno in contabilita_sal.py e i certificati in contabilita_certificati.py, sullo stesso blueprint. Il file si archivia
com'è e non si modifica."""

from __future__ import annotations

import asyncio
import csv
import io
from datetime import UTC, date, datetime
from decimal import Decimal
from http import HTTPStatus
from typing import Any, Literal

import contabilita_lavori as L
from auth.gruppi import richiede_voce
from deps import audit, db, ente_id, impostazioni, utente
from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import select
from web import ErroreApi, allegato, corpo, nessun_contenuto

from common import archivio
from common.contabilita import confronti as F
from common.contabilita import controlli as K
from common.contabilita import documenti as D
from common.contabilita import prospetti as P
from common.contabilita import sal as S
from common.contabilita.avanzamento import avanzamento
from common.contabilita.certificati import per_json
from common.contabilita.modelli import ANNULLATO, COMPUTO, CONTABILITA, TIPI_FILE, Certificato, FileXpwe, Sal
from common.contabilita.numeri import ZERO, d
from common.contabilita.xpwe import XpweNonValido, leggi, scrivi

bp = Blueprint("contabilita_computi", __name__, url_prefix="/api/v1/contabilita")
SCHEDA = "contabilita.computi"
NON_VALIDO = HTTPStatus.UNPROCESSABLE_ENTITY
Numero = str | int | None  # importi e percentuali: testo, mai float
PER_PAGINA = 100


def numero(v: Any, nome: str) -> Decimal | None:
    try:
        return d(v)
    except ValueError as e:
        raise ErroreApi(NON_VALIDO, f"{nome}: {e}") from e


def giorno(v: Any, nome: str = "Data") -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError as e:
        raise ErroreApi(NON_VALIDO, f"{nome} non valida") from e


def intero(v: str | None) -> int | None:
    return int(v) if v and v.isdecimal() and len(v) < 12 else None


# ------------------------------------------------------------------ quadro del contratto


def _file(f: FileXpwe, dettagli: bool = False) -> dict[str, Any]:
    r = {"id": f.id, "contratto_id": f.contratto_id, "ordine_id": f.ordine_id, "tipo": f.tipo, "titolo": f.titolo, "nome_file": f.nome_file,
         "dimensione": f.dimensione, "data_documento": f.data_documento, "totale": f.totale, "numero_voci": (f.riepilogo or {}).get("numero_voci"),
         "note": f.note, "creato_da": f.creato_da, "caricato_il": f.created_at.isoformat() if f.created_at else None,
         "conteggi": K.riepilogo(f.avvisi or [])}  # fmt: skip
    if dettagli:
        r |= {"riepilogo": f.riepilogo, "avvisi": f.avvisi or []}
    return per_json(r)


def sal_out(s: Sal, certificati: dict[str, Certificato] | None = None) -> dict[str, Any]:
    c = (certificati or {}).get(s.id)
    return per_json({"id": s.id, "contratto_id": s.contratto_id, "ordine_id": s.ordine_id, "file_id": s.file_id, **L.dati_sal(s), "note": s.note,
                     "descrizione_criterio": S.descrivi(s.criterio) if s.file_id else "importi scritti a mano",
                     "certificato": {"id": c.id, "numero": c.numero, "stato": c.stato} if c else None})  # fmt: skip


async def elenco(modello, a: L.Ambito, *ordine):
    return (await db().scalars(select(modello).where(
        modello.ente_id == ente_id(), modello.contratto_id == a.contratto.id, modello.ordine_id.is_(None) if a.ordine is None else modello.ordine_id == a.ordine_id,
        modello.eliminato_il.is_(None)).order_by(*ordine))).all()  # fmt: skip


async def certificati_per_sal(a: L.Ambito) -> dict[str, Certificato]:
    return {c.sal_id: c for c in await elenco(Certificato, a, Certificato.numero) if c.sal_id and c.stato != ANNULLATO}


@bp.get("/lavori")
@richiede_voce(SCHEDA, "mostra")
async def lavori():
    """File e SAL di un contratto (o OdL). Senza contratto: i file caricati senza indicarlo."""
    contratto_id = intero(request.args.get("contratto_id"))
    if contratto_id is None:
        file = (await db().scalars(select(FileXpwe).where(FileXpwe.ente_id == ente_id(), FileXpwe.contratto_id.is_(None), FileXpwe.eliminato_il.is_(None))
                                   .order_by(FileXpwe.created_at.desc()).limit(200))).all()  # fmt: skip
        return {"file": [_file(f) for f in file], "sal": []}
    a = await L.ambito(contratto_id, request.args.get("ordine_id"))
    file, sal = await elenco(FileXpwe, a, FileXpwe.created_at.desc()), await elenco(Sal, a, Sal.numero)
    certificati, presenti = await certificati_per_sal(a), a.contratto.__dict__
    return per_json({"file": [_file(f) for f in file], "sal": [sal_out(s, certificati) for s in sal], "importo": a.importo,
                     "importo_sicurezza": presenti.get("importo_sicurezza") if a.ordine is None else None, "iva_percentuale": presenti.get("iva_percentuale"),
                     "ribasso_proposto": await L.ribasso_proposto(a.contratto)})  # fmt: skip


@bp.get("/avanzamento")
@richiede_voce("contabilita", "mostra")
async def leggi_avanzamento():
    """Ultimo SAL e certificati emessi del contratto; con `ordine_id` solo quelli dell'OdL."""
    a = await L.ambito(intero(request.args.get("contratto_id")), request.args.get("ordine_id"))
    r = await avanzamento(db(), ente_id(), a.contratto.id, a.ordine_id)
    r["per_ordine"] = [{"ordine_id": k, **v} for k, v in r["per_ordine"].items()]
    residuo = a.importo - r["progressivo"] if a.importo is not None and r["progressivo"] is not None else None
    return per_json({**r, "importo": a.importo, "residuo": residuo})


# ------------------------------------------------------------------ file


def _caricato() -> tuple[bytes, str]:
    f = request.files.get("file")
    if f is None or not f.filename:
        raise ErroreApi(NON_VALIDO, "Scegli un file .xpwe")
    limite = impostazioni().upload_max_mb * 1024 * 1024
    contenuto = f.read(limite + 1)
    if len(contenuto) > limite:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"File troppo grande: il massimo è {impostazioni().upload_max_mb} MB")
    return contenuto, f.filename.replace("\\", "/").rsplit("/", 1)[-1][-255:]


@bp.post("/file")
@richiede_voce(SCHEDA, "usa")
async def carica_file():
    """Un file XPWE (`file`, anche .zip): anteprima con totale e controlli; con `conferma=1` si archivia. Campi: `tipo`,
    `contratto_id`, `ordine_id`, `titolo`, `data_documento`, `totale_atteso` (dalla stampa di PriMus)."""
    m = request.form
    contenuto, nome = _caricato()
    a = await L.ambito(intero(m["contratto_id"]), m.get("ordine_id")) if m.get("contratto_id") else None
    try:
        doc = await asyncio.to_thread(leggi, contenuto)
    except XpweNonValido as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e
    tipo = m.get("tipo") or (CONTABILITA if doc.tipo == CONTABILITA else COMPUTO)
    if tipo not in TIPI_FILE:
        raise ErroreApi(NON_VALIDO, "Tipo di file non previsto: computo, contabilita o variante")
    avvisi, riepilogo = await asyncio.to_thread(K.file, doc), await asyncio.to_thread(P.riepilogo, doc)
    if a is not None and tipo != COMPUTO and (base := await L.file_del_contratto(a, COMPUTO)):
        avvisi = K.ordina(avvisi + await asyncio.to_thread(K.contro_computo, doc, await L.documento(base)))
    esito = per_json({"tipo": tipo, "tipo_file": doc.tipo, "riepilogo": riepilogo, "avvisi": avvisi, "conteggi": K.riepilogo(avvisi),
                      "confronto": K.totale_atteso(doc, numero(m.get("totale_atteso"), "Totale atteso")), "salvato": False})  # fmt: skip
    if m.get("conferma") != "1":
        return esito
    if not doc.voci:
        raise ErroreApi(NON_VALIDO, "Il file non ha voci misurate: se è un elenco prezzi caricalo nella scheda Prezzari")
    data = giorno(m.get("data_documento"), "Data del documento")
    arch = await asyncio.to_thread(archivio.salva, impostazioni().archivio_dir, contenuto, nome)
    doppio = (await db().scalars(select(FileXpwe.id).where(
        FileXpwe.ente_id == ente_id(), FileXpwe.sha256 == arch.sha256, FileXpwe.eliminato_il.is_(None), FileXpwe.tipo == tipo,
        FileXpwe.contratto_id.is_(None) if a is None else FileXpwe.contratto_id == a.contratto.id,
        FileXpwe.ordine_id.is_(None) if a is None or a.ordine is None else FileXpwe.ordine_id == a.ordine_id).limit(1))).first()  # fmt: skip
    if doppio:
        await asyncio.to_thread(archivio.elimina, impostazioni().archivio_dir, arch.percorso)
        raise ErroreApi(HTTPStatus.CONFLICT, "Questo file è già stato caricato per lo stesso contratto")
    f = FileXpwe(ente_id=ente_id(), contratto_id=a.contratto.id if a else None, ordine_id=a.ordine_id if a else None, tipo=tipo,
                 titolo=(m.get("titolo") or "").strip()[:255] or None, nome_file=nome, percorso=arch.percorso, sha256=arch.sha256, dimensione=arch.dimensione,
                 data_documento=data, totale=riepilogo["totale"], riepilogo=per_json(riepilogo), avvisi=per_json(avvisi), creato_da=utente().username)  # fmt: skip
    db().add(f)
    await db().flush()
    audit(db(), utente(), "contab_file", f.id, "CARICATO", {"nome": nome, "contratto_id": f.contratto_id, "tipo": tipo, "totale": str(f.totale)})
    await db().commit()
    await db().refresh(f)
    return {**esito, "salvato": True, "file": _file(f)}, HTTPStatus.CREATED


@bp.get("/file/<file_id>")
@richiede_voce(SCHEDA, "mostra")
async def leggi_file(file_id: str):
    return _file(await L.riga(FileXpwe, file_id, "File"), True)


class ModificaFile(BaseModel):
    tipo: Literal["computo", "contabilita", "variante"] | None = None
    titolo: str | None = Field(None, max_length=255)
    data_documento: date | None = None
    note: str | None = Field(None, max_length=5000)


@bp.put("/file/<file_id>")
@richiede_voce(SCHEDA, "usa")
async def modifica_file(file_id: str):
    f, m = await L.riga(FileXpwe, file_id, "File"), corpo(ModificaFile)
    for k in m.model_fields_set:
        if k != "tipo" or m.tipo:
            setattr(f, k, getattr(m, k))
    audit(db(), utente(), "contab_file", f.id, "MODIFICATO", per_json(m.model_dump(exclude_unset=True)))
    await db().commit()
    await db().refresh(f)
    return _file(f, True)


@bp.delete("/file/<file_id>")
@richiede_voce(SCHEDA, "usa")
async def elimina_file(file_id: str):
    f = await L.riga(FileXpwe, file_id, "File")
    sal = (await db().scalars(select(Sal).where(Sal.ente_id == ente_id(), Sal.contratto_id == f.contratto_id, Sal.eliminato_il.is_(None)))).all()
    usato = [s.numero for s in sal if f.id in (s.file_id, (s.criterio or {}).get("altro_file_id"))]
    if usato:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Il file serve al SAL n. {', '.join(map(str, usato))}: elimina prima il SAL")
    f.eliminato_il = datetime.now(UTC).replace(tzinfo=None)
    audit(db(), utente(), "contab_file", f.id, "ELIMINATO", {"nome": f.nome_file})
    await db().commit()
    return nessun_contenuto()


async def _voci_filtrate(f: FileXpwe):
    """Voci secondo i parametri: `q` (parole in codice e descrizione), `categoria`, `capitolo` (percorsi), `dal`, `al`,
    `sicurezza=1`, `sal_id` (solo quelle del SAL), `fino_voce`."""
    p, doc = request.args, await L.documento(f)
    voci = doc.voci
    if p.get("sal_id"):
        s = await L.riga(Sal, p["sal_id"], "SAL")
        if s.file_id != f.id:
            raise ErroreApi(NON_VALIDO, "Il SAL è ricavato da un altro file")
        voci = S.voci(doc, s.criterio)
    parole = (p.get("q") or "").upper().split()[:8]
    categoria, capitolo = p.get("categoria"), p.get("capitolo")
    dal, al, fino = giorno(p.get("dal")), giorno(p.get("al")), intero(p.get("fino_voce"))

    def va(v) -> bool:
        e = doc.voce_elenco(v.voce_id)
        testo = f"{e.codice} {e.descrizione} {e.descrizione_ridotta} {v.wbs}".upper() if e else ""
        return (all(w in testo for w in parole)
                and (not categoria or S.dentro(S.percorso(v.categorie), [categoria]))
                and (not capitolo or bool(e and S.dentro(S.percorso(e.capitolo), [capitolo])))
                and (not dal or bool(v.data and v.data >= dal)) and (not al or bool(v.data and v.data <= al))
                and (not fino or v.numero <= fino) and (p.get("sicurezza") != "1" or doc.di_sicurezza(v)))  # fmt: skip

    return doc, [v for v in voci if va(v)]


@bp.get("/file/<file_id>/voci")
@richiede_voce(SCHEDA, "mostra")
async def voci_file(file_id: str):
    """Voci del file con il totale di quelle filtrate; `pagina` da 1, 100 per pagina."""
    f = await L.riga(FileXpwe, file_id, "File")
    doc, voci = await _voci_filtrate(f)
    pagina = max(intero(request.args.get("pagina")) or 1, 1)
    righe, avvisi = [], {}
    for a in f.avvisi or []:
        if a.get("voce"):
            avvisi.setdefault(a["voce"], []).append(a["messaggio"])
    for v in voci[(pagina - 1) * PER_PAGINA : pagina * PER_PAGINA]:
        e = doc.voce_elenco(v.voce_id)
        righe.append({"numero": v.numero, "data": v.data, "codice": e.codice if e else None, "descrizione": e.testo if e else "Voce che non è nell'elenco prezzi del file",
                      "um": e.um if e else None, "quantita": doc.quantita(v), "prezzo": e.prezzo if e else None, "importo": doc.importo(v),
                      "categoria": S.percorso(v.categorie), "sicurezza": doc.di_sicurezza(v), "misure": len(v.misure), "avvisi": avvisi.get(v.numero, [])})  # fmt: skip
    return per_json({"voci": righe, "totale_voci": len(voci), "importo": doc.totale(voci), "pagina": pagina, "per_pagina": PER_PAGINA})


@bp.get("/file/<file_id>/progressivi")
@richiede_voce(SCHEDA, "mostra")
async def progressivi(file_id: str):
    """Per scegliere l'ultima voce del SAL: ogni voce con l'importo lordo progressivo dall'inizio del file."""
    doc = await L.documento(await L.riga(FileXpwe, file_id, "File"))
    totale, righe = ZERO, []
    for v in doc.voci:
        e = doc.voce_elenco(v.voce_id)
        totale += doc.importo(v) or ZERO
        righe.append({"numero": v.numero, "data": v.data, "codice": e.codice if e else None, "descrizione": (e.descrizione_ridotta or e.testo)[:120] if e else None, "progressivo": totale})
    return per_json({"voci": righe})


@bp.get("/file/<file_id>/voci/<int:numero_voce>")
@richiede_voce(SCHEDA, "mostra")
async def misure_voce(file_id: str, numero_voce: int):
    doc = await L.documento(await L.riga(FileXpwe, file_id, "File"))
    if not 1 <= numero_voce <= len(doc.voci):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Voce non trovata")
    v = doc.voci[numero_voce - 1]
    e = doc.voce_elenco(v.voce_id)
    misure = [{"descrizione": m.descrizione, "parti": m.parti_testo, "lunghezza": m.lunghezza_testo, "larghezza": m.larghezza_testo, "altezza": m.altezza_testo,
               "quantita": None if m.commento else (m.quantita if m.parziale else doc.quantita_riga(m)), "parziale": m.parziale,
               "vedi_voce": x.numero if m.vedi_voce is not None and (x := doc.voce_computo(m.vedi_voce)) else None} for m in v.misure]  # fmt: skip
    return per_json({"numero": v.numero, "misure": misure, "quantita": doc.quantita(v), "somma_misure": doc.quantita_misure(v), "wbs": v.wbs,
                     "capitolo": S.percorso(e.capitolo) if e else "", "manodopera": e.manodopera if e else None, "incidenza_sicurezza": e.sicurezza if e else None})  # fmt: skip


async def originale(f: FileXpwe) -> bytes:
    try:
        return await asyncio.to_thread(archivio.leggi, impostazioni().archivio_dir, f.percorso)
    except archivio.FileNonInArchivio as e:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non è più nell'archivio di AURA") from e


@bp.get("/file/<file_id>/originale")
@richiede_voce(SCHEDA, "usa")
async def scarica_originale(file_id: str):
    f = await L.riga(FileXpwe, file_id, "File")
    return allegato(await originale(f), "application/octet-stream", L.nome_sicuro(f.nome_file))


@bp.get("/file/<file_id>/esporta")
@richiede_voce(SCHEDA, "usa")
async def esporta_file(file_id: str):
    """Voci filtrate (stessi parametri dell'elenco) in un file nuovo: `formato` xpwe, xlsx o csv."""
    f = await L.riga(FileXpwe, file_id, "File")
    doc, voci = await _voci_filtrate(f)
    if not voci:
        raise ErroreApi(NON_VALIDO, "Nessuna voce da esportare con questi filtri")
    formato = (request.args.get("formato") or "xlsx").lower()
    nome = L.nome_sicuro(f.nome_file.rsplit(".", 1)[0], "voci" if len(voci) < len(doc.voci) else "")
    if formato == "xpwe":
        if orfane := [v.numero for v in voci if doc.voce_elenco(v.voce_id) is None]:
            raise ErroreApi(NON_VALIDO, f"Le voci {', '.join(map(str, orfane[:10]))} non hanno l'articolo nell'elenco prezzi: in XPWE non si possono scrivere")
        return allegato(await asyncio.to_thread(scrivi, doc.con_voci(voci)), "application/xml", f"{nome}.xpwe")
    colonne, righe = P.esporta_voci(P.Contesto(doc, voci))
    if formato == "csv":
        b = io.StringIO()
        w = csv.writer(b, delimiter=";", lineterminator="\r\n")
        w.writerow([c for c, _ in colonne])
        w.writerows([[_cella(x) for x in r] for r in righe])
        return allegato("\ufeff" + b.getvalue(), "text/csv; charset=utf-8", f"{nome}.csv")
    if formato != "xlsx":
        raise ErroreApi(NON_VALIDO, "Formato non previsto: xpwe, xlsx o csv")
    foglio = D.Documento("Voci", [("File", f.nome_file)], [D.Tabella(colonne, righe, larghezze=[*P.LARGHEZZE, 10, 22, 22, 22, 12, 28, 10, 10])], foglio="Voci", orizzontale=True)
    return allegato(await asyncio.to_thread(D.xlsx, foglio), D.FORMATI["xlsx"], f"{nome}.xlsx")


def _cella(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, date):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, Decimal):
        return format(v, "f").replace(".", ",")
    v = str(v)
    return f"'{v}" if v[:1] in ("=", "+", "-", "@", "\t") else v  # un testo del file non diventa mai una formula


@bp.get("/file/<file_id>/documenti/<nome>")
@richiede_voce(SCHEDA, "usa")
async def documento_file(file_id: str, nome: str):
    """Prospetto di tutto il file: libretto, registro, sommario, elenco_prezzi, computo, situazione, manodopera."""
    f = await L.riga(FileXpwe, file_id, "File")
    if nome not in P.COSTRUTTORI or nome in ("sal", "conto_finale"):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Prospetto non previsto")
    formato = L.formato_chiesto()
    doc = P.COSTRUTTORI[nome](await L.contesto_file(f))
    return allegato(await L.converti(doc, formato), D.FORMATI[formato], f"{L.nome_sicuro(P.TITOLI[nome], f.nome_file.rsplit('.', 1)[0])}.{formato}")


# ------------------------------------------------------------------ confronti


async def _raffronto() -> tuple[list[F.Riga], str, str, FileXpwe]:
    """`a` e `b`: file; `sal_a` e `sal_b` in alternativa: SAL ricavati da un file. `per_categoria=1`, `solo_differenze=1`."""
    lati = []
    for lato in ("a", "b"):
        if request.args.get(f"sal_{lato}"):
            s = await L.riga(Sal, request.args[f"sal_{lato}"], "SAL")
            if not s.file_id:
                raise ErroreApi(NON_VALIDO, f"Il SAL n. {s.numero} è scritto a mano: non ha voci da confrontare")
            f = await L.riga(FileXpwe, s.file_id, "File del SAL")
            doc = await L.documento(f)
            lati.append((f, doc, S.voci(doc, s.criterio), f"SAL n. {s.numero} ({f.titolo or f.nome_file})"))
        else:
            f = await L.riga(FileXpwe, request.args.get(lato), "File")
            lati.append((f, await L.documento(f), None, f"{f.titolo or f.nome_file} ({f.tipo})"))
    (fa, da, va, na), (_, doc_b, vb, nb) = lati
    righe = await asyncio.to_thread(F.raffronta, da, doc_b, va, vb, request.args.get("per_categoria") == "1")
    return righe, na, nb, fa


@bp.get("/raffronto")
@richiede_voce(SCHEDA, "mostra")
async def raffronto():
    righe, na, nb, _ = await _raffronto()
    mostrate = [r for r in righe if r.stato != F.UGUALE] if request.args.get("solo_differenze") == "1" else righe
    return per_json({"a": na, "b": nb, "totali": F.totali(righe), "stati": F.STATI, "righe": [
        {"codice": r.codice, "descrizione": r.descrizione[:400], "um": r.um, "categoria": r.categoria, "quantita_a": r.prima.quantita, "quantita_b": r.dopo.quantita,
         "prezzo_a": r.prima.prezzo, "prezzo_b": r.dopo.prezzo, "importo_a": r.prima.importo, "importo_b": r.dopo.importo, "differenza": r.differenza,
         "scostamento": r.scostamento, "stato": r.stato} for r in mostrate]})  # fmt: skip


@bp.get("/raffronto/documento")
@richiede_voce(SCHEDA, "usa")
async def raffronto_documento():
    """Quadro di raffronto completo: `solo_differenze` vale solo a video, così i totali del documento tornano."""
    formato = L.formato_chiesto()
    righe, na, nb, f = await _raffronto()
    dati = await L.dati_testata(await L.ambito(f.contratto_id, f.ordine_id)) if f.contratto_id else []
    return allegato(await L.converti(P.raffronto(righe, na, nb, dati, L.intestazione()), formato), D.FORMATI[formato], f"Quadro di raffronto.{formato}")


import routers.contabilita_bozze  # noqa: E402,F401
import routers.contabilita_certificati  # noqa: E402,F401 - aggiungono le loro rotte a questo blueprint
import routers.contabilita_sal  # noqa: E402,F401
