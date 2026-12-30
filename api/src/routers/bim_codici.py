"""AURA – BIM (25/12/2026, progettazione/aura_bim_2.md): codici di locali e asset, confronto con il gestionale tecnico.
Regole e controlli in common/bim/codici.py. L'anagrafica resta nel gestionale: AURA legge i codici scritti nei modelli.

- `GET /codici` configurazione, avvisi, categorie dell'ontologia, esempio, ultimi elenchi · `PUT /codici` la salva (scheda Configurazione)
- `POST /codici/prova` {codice, tipo?, config?} il codice segmento per segmento, anche con una configurazione non ancora salvata
- `POST /codici/controllo` {sede_id, versioni, titolo?} controlla i modelli: gli esiti sono una bim_verifica di tipo «dati»
- `POST /codici/elenchi/leggi` (file) colonne e prime righe, senza salvare · `POST /codici/elenchi` (file, tipo, associazione, estratto_il)
  sostituisce l'ultimo elenco · `DELETE /codici/elenchi/<tipo>`
- `GET /codici/confronto?sede_id=&tipo=[&versioni=][&formato=xlsx|ods|csv][&esito=]` differenze fra modelli ed elenco
- `GET /codici/cerca?sede_id=&codice=|guid=` elementi con quel codice, impianti censiti e documenti che l'utente può vedere
- `GET /codici/impianto?tabella=&riga_id=` il percorso inverso: gli elementi dei modelli con il codice di un impianto censito

La lettura degli indici gira in un thread, dopo aver chiuso le transazioni."""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import Callable
from datetime import date
from http import HTTPStatus
from pathlib import Path
from typing import Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import undefer

from auth.gruppi import permesso, verifica_voce
from common import gruppi as GR
from common.bim import archivio as A
from common.bim import codici as C
from common.bim import codici_controllo as CC
from common.bim import verifiche as V
from common.bim.modelli import PRONTO, adesso, copia_stati
from common.bim.modelli_codici import BimCodici, BimCodiciElenco
from common.manutenzione.documenti import Documento
from common.manutenzione.documenti import luogo
from common.manutenzione.documenti import valido as in_vigore
from common.models import Ruolo
from common.dati_ente.db import colonne_tabella
from common.dati_ente.modelli import Sede
from common.patrimonio import fogli
from common.patrimonio.tabelle import REGISTRI_MT
from deps import audit, db, db_dati_ente, ente_id, utente
from routers import bim as B
from web import ErroreApi, allegato_foglio, corpo, file_caricato, nessun_contenuto

bp = Blueprint("bim_codici", __name__, url_prefix="/api/v1/bim")

MAX_FILE_MB = 20
MAX_ELEMENTI = 500  # elementi restituiti di una ricerca per codice
MAX_IMPIANTI = 50
ESITI = {"solo_modello": "Solo nel modello", "solo_gestionale": "Solo nel gestionale", "diversi": "Dati diversi", "uguali": "Uguali"}

for _tipo in (C.ConfigurazioneNonValida, fogli.FoglioNonValido, V.VerificaNonValida):
    bp.register_error_handler(_tipo, lambda e: ({"detail": str(e)}, HTTPStatus.UNPROCESSABLE_ENTITY))
bp.register_error_handler(A.ErroreArchivio, B.errore_archivio)


def _no(messaggio: str, stato: HTTPStatus = HTTPStatus.UNPROCESSABLE_ENTITY) -> ErroreApi:
    return ErroreApi(stato, messaggio)


# --- configurazione ---------------------------------------------------------------------------------------


async def _config() -> dict[str, Any]:
    return await CC.configurazione(db(), ente_id())


async def _config_usabile() -> dict[str, Any]:
    try:
        return await CC.configurazione_usabile(db(), ente_id())
    except CC.SenzaFormati as e:
        raise _no(str(e), HTTPStatus.CONFLICT) from e


async def _categorie() -> C.Categorie:
    return await CC.categorie(db(), ente_id())


async def _elenco(tipo: str, righe: bool = False) -> BimCodiciElenco | None:
    q = select(BimCodiciElenco).where(BimCodiciElenco.ente_id == ente_id(), BimCodiciElenco.tipo == tipo, BimCodiciElenco.eliminato_il.is_(None))
    if righe:
        q = q.options(undefer(BimCodiciElenco.righe))
    return await db().scalar(q.order_by(BimCodiciElenco.creato_il.desc()).limit(1))


def _elenco_out(x: BimCodiciElenco | None) -> dict[str, Any] | None:
    return {k: B._iso(getattr(x, k)) for k in ("id", "tipo", "nome_file", "estratto_il", "associazione", "numero_righe", "creato_da", "creato_il")} if x else None


async def _tutto() -> dict[str, Any]:
    c, categorie = await _config(), await _categorie()
    return {"config": c, "avvisi": C.avvisi(c, categorie.nomi), "categorie": sorted(categorie.nomi), "esempio": C.ESEMPIO, "regole": C.REGOLE,
            "campi": C.CAMPI, "configurabile": GR.basta(await permesso("bim.configurazione"), GR.USA),
            "elenchi": {t: _elenco_out(await _elenco(t)) for t in C.TIPI}}  # fmt: skip


@bp.get("/codici")
@B._voce("mostra", "verifica")
async def leggi_codici():
    return await _tutto()


class ConfigIn(BaseModel):
    config: dict[str, Any]


@bp.put("/codici")
@B._voce("usa", "configurazione")
async def salva_codici():
    dati = C.norma(corpo(ConfigIn).config)
    riga = await db().get(BimCodici, ente_id())
    if riga is None:
        db().add(BimCodici(ente_id=ente_id(), dati=dati, modificato_da=utente().username))
    else:
        riga.dati, riga.modificato_da, riga.aggiornato_il = dati, utente().username, adesso()
    audit(db(), utente(), "bim_codici", ente_id(), "MODIFICA", {"formati": [f["nome"] for f in dati["formati"]], "regole": len(dati["regole"])})
    await db().commit()
    return await _tutto()


class ProvaIn(BaseModel):
    codice: str = Field(max_length=C.MAX_CODICE)
    tipo: Literal[C.TIPI] | None = None
    formati: list[str] | None = None
    config: dict[str, Any] | None = None  # bozza ancora da salvare


@bp.post("/codici/prova")
@B._voce("mostra", "verifica")
async def prova_codice():
    """Il codice con ogni formato chiesto (di un tipo, indicati, o tutti), dal più vicino."""
    dati = corpo(ProvaIn)
    config = C.norma(dati.config) if dati.config is not None else await _config()
    categorie = await _categorie()
    nomi = set(dati.formati or [])
    if not nomi:
        nomi = {n for r in config["regole"] if dati.tipo in (None, r["tipo"]) for n in r["formati"]} or {f["nome"] for f in config["formati"]}
    codice = dati.codice.strip()
    prove = []
    for f in config["formati"]:
        if f["nome"] in nomi:
            r = C.leggi(f, codice, categorie.nomi)
            r["attesi"] = [{"nome": s["nome"], "regola": C.descrivi(s), "separatori": s["separatori"]} for s in f["segmenti"]]
            prove.append(r)
    if not prove:
        raise _no("Nessun formato da provare: definirne almeno uno")
    prove.sort(key=lambda r: -r["avanti"])  # ordinamento stabile: a parità l'ordine dei formati
    return {"codice": codice, "valido": prove[0]["valido"], "prove": prove, "avvisi": C.avvisi(config, categorie.nomi)}


# --- modelli della sede ---------------------------------------------------------------------------------------


async def _pronti(sede_id: int, versioni: list[str] | None = None) -> tuple[CC.Scelti, CC.Scelti]:
    return await CC.pronti(db(), ente_id(), sede_id, versioni)


def _da_leggere(base: Path, scelti: CC.Scelti) -> list[C.Modello]:
    return CC.da_leggere(base, scelti, B._indici().elementi)


def _fonte(scelti: CC.Scelti) -> list[dict[str, Any]]:
    return [{"versione": v.id, "modello": m.id, "titolo": m.titolo, "disciplina": m.disciplina, "numero": v.numero, "convertito_il": B._iso(v.convertito_il)}
            for m, v in scelti]  # fmt: skip


async def _calcola(funzione: Callable[[], Any]) -> Any:
    await B._libera()
    return await asyncio.to_thread(funzione)


def _sede_id() -> int:
    if (n := request.args.get("sede_id", type=int)) is None:
        raise _no("Indicare la sede")
    return n


# --- controllo ----------------------------------------------------------------------------------------------


class ControlloIn(BaseModel):
    sede_id: B.Id
    versioni: list[str] | None = Field(default=None, max_length=B.MAX_VERSIONI)  # vuoto: l'ultima pronta di ogni modello
    titolo: B.Titolo | None = None


@bp.post("/codici/controllo")
@B._voce("usa", "verifica")
async def controlla_codici():
    """Gli stati (accettato, ignorato…) dell'ultimo controllo degli stessi modelli si riprendono."""
    dati = corpo(ControlloIn)
    config, categorie = await _config_usabile(), await _categorie()
    sede = await B._leggi_dati(Sede, dati.sede_id, "Sede")
    codice_sede = sede.codice
    scelti, altri = await _pronti(dati.sede_id, dati.versioni or None)
    if not scelti:
        raise _no("La sede non ha modelli pronti", HTTPStatus.CONFLICT)
    if len(scelti) > B.MAX_VERSIONI:
        raise _no(f"Al massimo {B.MAX_VERSIONI} modelli per volta: sceglierli")
    base = await B._base()
    fonte = _fonte(scelti)
    riepilogo, esiti = await _calcola(lambda: C.controlla(config, categorie, _da_leggere(base, scelti), _da_leggere(base, altri), codice_sede))
    esiti = V.con_chiavi(esiti)
    v = await CC.nuova_verifica(db(), ente_id=ente_id(), sede_id=dati.sede_id, scelti=scelti, stato=PRONTO, creato_da=utente().username, titolo=dati.titolo)
    v.esiti, v.finita_il = await asyncio.to_thread(V.comprimi, esiti), adesso()
    db().add(v)
    await db().flush()
    if riprende := v.parametri.get("riprende"):
        riepilogo |= await copia_stati(db(), v.id, await B._verifica(riprende, esiti=True), {e["chiave"] for e in esiti})
    v.riepilogo = riepilogo
    audit(db(), utente(), "bim_verifica", v.id, "CREAZIONE", {"tipo": "dati", "controllo": "codici", "titolo": v.titolo})
    await db().commit()
    return {**B._verifica_out(v), "modelli": fonte}, HTTPStatus.CREATED


# --- elenco del gestionale --------------------------------------------------------------------------------------


async def _foglio() -> tuple[str, bytes, list[str], list[list[Any]]]:
    f = file_caricato()
    contenuto = f.read(MAX_FILE_MB * 1024 * 1024 + 1)
    if len(contenuto) > MAX_FILE_MB * 1024 * 1024:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"File troppo grande: massimo {MAX_FILE_MB} MB")
    nome = Path((f.filename or "elenco").replace("\\", "/")).name[-255:]
    titoli, righe = await asyncio.to_thread(fogli.leggi, contenuto, nome, request.form.get("foglio") or None)
    if len(set(titoli)) < len(titoli):
        doppi = sorted({t for t in titoli if titoli.count(t) > 1})
        raise fogli.FoglioNonValido(f"Due colonne hanno lo stesso titolo: {', '.join(x or '(vuoto)' for x in doppi[:5])}")
    return nome, contenuto, titoli, righe


def _tipo_elenco(v: str | None) -> str:
    if v not in C.TIPI:
        raise _no("Il tipo è locali o asset")
    return v


async def _ricordata(tipo: str) -> dict[str, Any] | None:
    """Le colonne associate l'ultima volta, anche se l'elenco è stato tolto."""
    return await db().scalar(select(BimCodiciElenco.associazione).where(BimCodiciElenco.ente_id == ente_id(), BimCodiciElenco.tipo == tipo)
                             .order_by(BimCodiciElenco.creato_il.desc(), BimCodiciElenco.eliminato_il.is_(None).desc()).limit(1))  # fmt: skip


@bp.post("/codici/elenchi/leggi")
@B._voce("usa", "verifica")
async def leggi_elenco():
    tipo = _tipo_elenco(request.form.get("tipo"))
    nome, _, titoli, righe = await _foglio()
    return {"nome_file": nome, "titoli": titoli, "totale": len(righe), "righe": [[B._iso(v) for v in r] for r in righe[:5]],
            "associazione": C.proponi(titoli, await _ricordata(tipo))}  # fmt: skip


@bp.post("/codici/elenchi")
@B._voce("usa", "verifica")
async def importa_elenco():
    """Entrano in AURA solo le colonne associate. L'elenco di prima perde le righe: resta che c'è stato."""
    tipo = _tipo_elenco(request.form.get("tipo"))
    nome, contenuto, titoli, righe = await _foglio()
    try:
        associazione = C.norma_associazione(json.loads(request.form.get("associazione") or "{}"), titoli)
        estratto = date.fromisoformat(request.form["estratto_il"]) if request.form.get("estratto_il") else None
    except ValueError as e:
        raise e if isinstance(e, C.ConfigurazioneNonValida) else _no("Colonne associate o data non leggibili") from e
    if estratto and estratto > date.today():
        raise _no("La data di esportazione è nel futuro")
    estratte, vuote = C.estrai(titoli, righe, associazione)
    if not estratte:
        raise _no(f"Nella colonna «{associazione['codice']}» non c'è nessun codice")
    for x in (await db().scalars(select(BimCodiciElenco).where(BimCodiciElenco.ente_id == ente_id(), BimCodiciElenco.tipo == tipo,
                                                               BimCodiciElenco.eliminato_il.is_(None)))).all():  # fmt: skip
        x.eliminato_il, x.righe = adesso(), None
    nuovo = BimCodiciElenco(id=str(uuid.uuid4()), ente_id=ente_id(), tipo=tipo, nome_file=nome, sha256=hashlib.sha256(contenuto).hexdigest(), estratto_il=estratto,
                            associazione=associazione, numero_righe=len(estratte), righe=await asyncio.to_thread(V.comprimi, estratte),
                            creato_da=utente().username, creato_il=adesso())  # fmt: skip
    db().add(nuovo)
    audit(db(), utente(), "bim_codici_elenco", nuovo.id, "IMPORTAZIONE", {"tipo": tipo, "file": nome, "righe": len(estratte)})
    await db().commit()
    return {**_elenco_out(nuovo), "senza_codice": vuote}, HTTPStatus.CREATED


@bp.delete("/codici/elenchi/<tipo>")
@B._voce("usa", "verifica")
async def togli_elenco(tipo: str):
    x = await _elenco(_tipo_elenco(tipo))
    if x is None:
        raise _no("Non c'è un elenco da togliere", HTTPStatus.NOT_FOUND)
    x.eliminato_il, x.righe = adesso(), None
    audit(db(), utente(), "bim_codici_elenco", x.id, "ELIMINAZIONE", {"tipo": tipo, "file": x.nome_file})
    await db().commit()
    return nessun_contenuto()


@bp.get("/codici/confronto")
@B._voce("mostra", "verifica")
async def confronto():
    tipo, sede_id = _tipo_elenco(request.args.get("tipo")), _sede_id()
    formato = request.args.get("formato")
    if formato:
        await verifica_voce("bim.verifica", GR.USA)  # scaricare è un'azione
        if formato not in fogli.FORMATI:
            raise _no("formato: xlsx, ods o csv")
    config, categorie = await _config_usabile(), await _categorie()
    x = await _elenco(tipo, righe=True)
    if x is None:
        raise _no("Manca l'elenco esportato dal gestionale: caricarlo", HTTPStatus.CONFLICT)
    sede = await B._leggi_dati(Sede, sede_id, "Sede")
    codice_sede, testo, associazione, elenco = sede.codice, x.righe, x.associazione, _elenco_out(x)
    scelti, _ = await _pronti(sede_id, [v for v in (request.args.get("versioni") or "").split(",") if v] or None)
    if not scelti:
        raise _no("La sede non ha modelli pronti", HTTPStatus.CONFLICT)
    base, fonte = await B._base(), _fonte(scelti)
    r = await _calcola(lambda: C.confronta(config, categorie, tipo, _da_leggere(base, scelti), V.decomprimi(testo), associazione, codice_sede))
    if esito := request.args.get("esito"):
        r["righe"] = [y for y in r["righe"] if y["esito"] == esito]
    if formato:
        titoli = {f["versione"]: f"{f['titolo']} (v{f['numero']})" for f in fonte}
        righe = []
        for y in r["righe"]:
            if y["esito"] == "uguali" and not esito:
                continue  # si scaricano le differenze
            comuni = [ESITI[y["esito"]], y["codice"], y["descrizione"], y["piano"]]
            chi = [", ".join(dict.fromkeys(titoli[e["versione"]] for e in y["elementi"])), ", ".join(str(e["guid"]) for e in y["elementi"])]
            for d in y["differenze"] or [{}]:
                righe.append([*comuni, d.get("dato"), d.get("modello"), d.get("gestionale"), *chi])
        titolo = ["Esito", "Codice", "Descrizione", "Piano", "Dato diverso", "Nel modello", "Nel gestionale", "Modelli", "GUID"]
        return allegato_foglio(titolo, righe, f"codici_{tipo}_{codice_sede}", formato, "Differenze")
    return {**r, "elenco": elenco, "modelli": fonte, "sede": codice_sede}


# --- dal codice agli elementi, agli impianti censiti e ai loro documenti, e ritorno ----------------------------------


async def _elementi_con(sede_id: int, prova: Callable[[C.Letto], bool]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(elementi con il loro codice, modelli letti)."""
    config = await _config_usabile()
    scelti, _ = await _pronti(sede_id)
    if not scelti:
        return [], []
    base, fonte = await B._base(), _fonte(scelti)

    def cerca() -> list[dict[str, Any]]:
        trovati = []
        for x in C.scorri(config, _da_leggere(base, scelti)):
            if prova(x):
                trovati.append({**x.riferimento(), "codice": x.codice, "piano": x.piano, "tipo": x.regola["tipo"], "modello": x.modello.titolo})
                if len(trovati) >= MAX_ELEMENTI:
                    break
        return trovati

    return await _calcola(cerca), fonte


async def _impianti(codice: str) -> list[dict[str, Any]]:
    """Righe dei registri degli impianti con quel codice, solo delle schede che l'utente vede, con i documenti di ognuna; poi i
    documenti che hanno il codice nel nome."""
    dbn = db_dati_ente()
    chiave = C.normale(codice)
    if dbn is None or len(chiave) < 3:
        return []
    _, voci = await GR.voci_utente(db(), utente())
    admin = Ruolo.ADMIN in (utente().ruoli or [])
    livelli = {t.nome: GR.USA if admin else voci.get(t.scheda) for t in REGISTRI_MT.values()}
    visibili = {n for n, x in livelli.items() if GR.basta(x, GR.MOSTRA)}
    righe: list[tuple[str, Any]] = []
    for t in REGISTRI_MT.values():
        reali = await colonne_tabella(dbn, t.nome) if t.nome in visibili and "codice_impianto" in t.modello.__table__.columns else None
        if not reali or "codice_impianto" not in reali:
            continue
        col = t.modello.codice_impianto
        piatto = func.upper(func.replace(func.replace(func.replace(col, "_", "-"), ".", "-"), " ", ""))
        righe += [(t.nome, r) for r in (await dbn.scalars(select(t.modello).where(piatto == chiave, in_vigore(t.modello)).limit(MAX_IMPIANTI))).all()]
    documenti: list[Documento] = []
    if await colonne_tabella(dbn, "mt_documenti"):
        per_tabella: dict[str, list[int]] = {}
        for n, r in righe:
            per_tabella.setdefault(n, []).append(r.id)
        for n, ids in per_tabella.items():
            documenti += (await dbn.scalars(select(Documento).where(Documento.tabella == n, Documento.riga_id.in_(ids), in_vigore(Documento)))).all()
        simile = func.upper(func.replace(Documento.nome, "_", "-")).contains(chiave, autoescape=True)
        gia = {d.id for d in documenti}
        documenti += [d for d in (await dbn.scalars(select(Documento).where(simile, Documento.tabella.in_(visibili), in_vigore(Documento))
                                                    .limit(MAX_IMPIANTI))).all() if d.id not in gia]  # fmt: skip
    fuori: dict[tuple[str, int], dict[str, Any]] = {}
    for n, r in righe:
        t = REGISTRI_MT[n]
        fuori[n, r.id] = {"tabella": n, "riga_id": r.id, "registro": t.titolo, "scheda": t.scheda, "etichetta": t.etichetta(r), "codice": r.codice_impianto,
                          "documenti": []}  # fmt: skip
    for d in documenti:
        if (d.tabella, d.riga_id) not in fuori:  # solo il documento ha il codice nel nome
            t = REGISTRI_MT[d.tabella]
            riga = await dbn.get(t.modello, d.riga_id)
            fuori[d.tabella, d.riga_id] = {"tabella": d.tabella, "riga_id": d.riga_id, "registro": t.titolo, "scheda": t.scheda,
                                           "etichetta": t.etichetta(riga) if riga else "", "codice": None, "documenti": []}  # fmt: skip
        fuori[d.tabella, d.riga_id]["documenti"].append({"id": d.id, "nome": d.nome, "tipo": d.tipo, "data": B._iso(d.data),
                                                         "apribile": GR.basta(livelli[d.tabella], GR.USA)})  # fmt: skip
    return list(fuori.values())


@bp.get("/codici/cerca")
@B._voce("mostra", ("bim.verifica", "bim.visualizzatore", "bim.esplora"))
async def cerca_codice():
    """?sede_id= con `codice` (intero o una parte) oppure `guid` dell'elemento scelto nel modello. Gli impianti e i documenti si
    cercano per il codice intero."""
    sede_id, guid = _sede_id(), (request.args.get("guid") or "").strip()
    chiave = C.normale(request.args.get("codice"))
    if not guid and len(chiave) < 3:
        raise _no("Scrivere almeno tre caratteri del codice")
    elementi, fonte = await _elementi_con(sede_id, (lambda x: x.e.get("guid") == guid) if guid else (lambda x: chiave in x.chiave))
    codici = list(dict.fromkeys(x["codice"] for x in elementi if x["codice"]))
    if not guid and not codici:
        codici = [(request.args.get("codice") or "").strip()]  # può essere censito anche se nel modello non c'è
    esatti = [c for c in codici if C.normale(c) == chiave] or codici
    impianti = await _impianti(esatti[0]) if len(esatti) == 1 else []
    return {"elementi": elementi, "troncato": len(elementi) >= MAX_ELEMENTI, "modelli": fonte, "codice": esatti[0] if len(esatti) == 1 else None,
            "impianti": impianti, "impianti_cercati": len(esatti) == 1}  # fmt: skip


@bp.get("/codici/impianto")
@B._voce("mostra", "visualizzatore")
async def impianto_nel_modello():
    t = REGISTRI_MT.get(request.args.get("tabella") or "")
    dbn = db_dati_ente()
    if t is None or dbn is None:
        raise _no("Registro sconosciuto")
    await verifica_voce(t.scheda, GR.MOSTRA)
    r = await dbn.get(t.modello, request.args.get("riga_id", type=int) or 0)
    codice = getattr(r, "codice_impianto", None)
    if r is None or not codice:
        raise _no("La riga non ha un codice impianto", HTTPStatus.NOT_FOUND)
    sede_id, _ = await luogo(dbn, t, r)
    sede = await B._leggi_dati(Sede, sede_id, "Sede") if sede_id else None
    if sede is None:
        raise _no("La riga non ha una sede", HTTPStatus.CONFLICT)
    vista = {"id": sede.id, "codice": sede.codice, "nome": sede.denominazione}
    chiave = C.normale(codice)
    elementi, fonte = await _elementi_con(sede_id, lambda x: x.chiave == chiave)
    usati = {e["versione"] for e in elementi}
    return {"codice": codice, "sede": vista, "elementi": elementi, "modelli": [f for f in fonte if f["versione"] in usati], "modelli_letti": len(fonte)}
