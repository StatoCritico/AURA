"""AURA – Energia: curve quartorarie (`/curve/…`) e portali con l'accesso dell'utente (`/portali/…`).
Progetto: progettazione/aura_energia_curve.md.

- Le misure stanno nei file della cartella «energia» (common/energia/curve_dati.py), l'indice in `energia_curve`.
- La sessione del portale è SEMPRE dell'utente AURA della richiesta. Clic, testo e tasti passano alla pagina del
  portale e non si registrano mai, né nei log né nel registro delle attività.
- `GET /portali/lavori/<id>` archivia i mesi pronti (idempotente) e, a lavoro concluso, cancella i temporanei.

Permessi: scheda Energia → Curve di carico, «Mostra» per consultare, «Usa» per accesso, scarichi e importazioni.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import date, datetime
from http import HTTPStatus
from pathlib import Path
from typing import Any

import httpx
from auth.gruppi import richiede_voce
from deps import audit, db, db_dati, ente_id, richiede_ente_dati, utente
from flask import Blueprint, current_app, request
from sqlalchemy import select
from web import ErroreApi, allegato, nessun_contenuto

from common import percorsi
from common.energia import curve as C
from common.energia import curve_archivio as CA
from common.energia import curve_dati as CD
from common.energia.portali import (
    CANALI,
    CONCLUSI,
    GRANDEZZE_ED,
    MESI_INDIETRO,
    ClientPortali,
    ErroreServizio,
    configurato,
    valida_input,
)  # fmt: skip
from common.dati_ente import scrittura
from common.dati_ente.modelli import Sede

log = logging.getLogger("atti_api.energia.portali")
bp = Blueprint("energia_portali", __name__, url_prefix="/api/v1/energia")
mostra = richiede_voce("energia", "mostra", scheda=lambda _kw: "curve")
usa = richiede_voce("energia", "usa", scheda=lambda _kw: "curve")
MAX_FILE_IMPORTATI = 60
MAX_SECONDI = 80  # poi l'importazione di un archivio si ferma e la pagina la fa riprendere: i proxy aspettano 180 s
MAX_GIORNI = {"quarto": 31, "ora": 93, "giorno": 1100}  # punti del grafico, non limiti dei dati
_trasporto: httpx.AsyncBaseTransport | None = None  # i test mettono un servizio finto
_blocchi: dict[int, asyncio.Lock] = {}  # un'archiviazione alla volta per lavoro (per processo)


def _no(messaggio: str, stato: int = HTTPStatus.UNPROCESSABLE_ENTITY) -> ErroreApi:
    return ErroreApi(stato, messaggio)


async def _radice() -> Path:
    return await percorsi.percorso_ente(db(), ente_id(), "energia")


# =========================================================================== curve

async def _punti() -> dict[str, C.Punto]:
    richiede_ente_dati()
    return await C.punti(db_dati())


async def _punto(codice: Any, *, nuovo: bool = False) -> C.Punto:
    """Punto conosciuto; con `nuovo` anche un POD mai visto (importazione a mano)."""
    try:
        codice = CD.valida_codice(str(codice or ""))
    except CD.CurvaNonValida as e:
        raise _no(str(e)) from None
    codice = C._pod(codice) or codice
    p = (await _punti()).get(codice)
    if p is None:
        if not nuovo or C._pod(codice) is None:
            raise _no("Punto non trovato: né contatore, né impianto, né POD con curve in archivio", HTTPStatus.NOT_FOUND)
        p = C.Punto(codice, "pod")
    return p


def _grandezza(v: Any) -> str:
    try:
        return CD.valida_grandezza(str(v or ""))
    except CD.CurvaNonValida as e:
        raise _no(str(e)) from None


def _giorni() -> tuple[date, date]:
    try:
        dal, al = date.fromisoformat(request.args.get("dal", "")), date.fromisoformat(request.args.get("al", ""))
    except ValueError:
        raise _no("Periodo non valido: dal e al nel formato AAAA-MM-GG") from None
    if al < dal:
        raise _no("La data finale viene prima di quella iniziale")
    if (al - dal).days > 366 * 10:
        raise _no("Periodo troppo lungo")
    return dal, al


@bp.get("/curve/punti")
@mostra
async def curve_punti():
    """Punti (POD e impianti) con le grandezze in archivio; `sede_id` per una sola sede."""
    punti = await _punti()
    sede_id = request.args.get("sede_id", type=int)
    sedi = {s.id: f"{s.codice} – {s.denominazione}" for s in (await db_dati().scalars(
        await scrittura.seleziona(db_dati(), Sede))).all()}  # fmt: skip
    return {"punti": [{"codice": p.codice, "tipo": p.tipo, "descrizione": p.descrizione, "sede_id": p.sede_id,
                       "sede": sedi.get(p.sede_id), "impianto_id": p.impianto_id, "grandezze": p.grandezze, "tensione": p.tensione,
                       "immette": p.immette}
                      for p in punti.values() if sede_id is None or p.sede_id == sede_id],
            "grandezze": [{"chiave": k, "etichetta": e, "unita": u} for k, (e, u) in CD.GRANDEZZE.items()],
            "ultimo_mese_chiuso": C.ultimo_mese_chiuso()}  # fmt: skip


@bp.get("/curve/copertura")
@mostra
async def curve_copertura():
    """Mesi completi, incompleti e mancanti di un punto e di una grandezza (predefinito: ultimi 18 mesi chiusi)."""
    p, g = await _punto(request.args.get("codice"), nuovo=True), _grandezza(request.args.get("grandezza"))
    al = request.args.get("al") or C.ultimo_mese_chiuso()
    try:
        dal = request.args.get("dal") or CD.sposta_mese(CD.valida_mese(al), 1 - MESI_INDIETRO)
        righe = (await db_dati().scalars(select(C.Curva).where(C.Curva.codice == p.codice, C.Curva.grandezza == g,
                                                                   C.Curva.valido_al.is_(None)))).all()  # fmt: skip
        return {"codice": p.codice, "grandezza": g, "unita": CD.GRANDEZZE[g][1], "mesi": C.copertura(righe, dal, al)}
    except CD.CurvaNonValida as e:
        raise _no(str(e)) from None


async def _leggi(p: C.Punto, g: str, dal: date, al: date) -> CD.Serie:
    try:
        return await asyncio.to_thread(CD.leggi_periodo, await _radice(), p.codice, g, dal, al)
    except CD.CurvaNonValida as e:
        raise _no(str(e), HTTPStatus.CONFLICT) from None


@bp.get("/curve/serie")
@mostra
async def curve_serie():
    """Valori per il grafico: `passo` quarto, ora o giorno (senza: secondo la durata). Un buco è `null`, mai zero."""
    p, g = await _punto(request.args.get("codice"), nuovo=True), _grandezza(request.args.get("grandezza"))
    dal, al = _giorni()
    giorni = (al - dal).days + 1
    passo = request.args.get("passo") or ("quarto" if giorni <= 7 else "ora" if giorni <= 31 else "giorno")
    if passo not in MAX_GIORNI:
        raise _no("Passo non valido: quarto, ora o giorno")
    if giorni > MAX_GIORNI[passo]:
        raise _no(f"Con questo dettaglio il grafico arriva a {MAX_GIORNI[passo]} giorni: scarica il file o riduci il periodo")
    serie = await _leggi(p, g, dal, al)
    if passo == "quarto" and CD.mesi_orari(serie):  # misure orarie: un valore ogni quarto d'ora non c'è
        passo = "ora"
    punti = await asyncio.to_thread(CD.raggruppa, serie, dal, al, passo)
    return {"codice": p.codice, "grandezza": g, "unita": CD.GRANDEZZE[g][1], "passo": passo, "punti": punti,
            "presenti": len(serie), "attesi": CD.attesi_periodo(serie, dal, al), "orarie": sorted(CD.mesi_orari(serie)), "totale": float(sum(serie.values()))}  # fmt: skip


@bp.get("/curve/scarica")
@mostra
async def curve_scarica():
    """CSV (`csv`: un intervallo per riga; `giornaliero`: 96 colonne come e-distribuzione) o Excel (`xlsx`)."""
    p, g = await _punto(request.args.get("codice"), nuovo=True), _grandezza(request.args.get("grandezza"))
    dal, al = _giorni()
    formato = request.args.get("formato", "csv")
    if formato not in ("csv", "giornaliero", "xlsx"):
        raise _no("Formato non valido: csv, giornaliero o xlsx")
    if formato == "xlsx" and (al - dal).days > 366 * 2:
        raise _no("In Excel al massimo due anni per file: riduci il periodo o scarica il CSV")
    serie = await _leggi(p, g, dal, al)
    if not serie:
        raise _no("Nessuna misura in archivio nel periodo", HTTPStatus.NOT_FOUND)
    nome = f"{p.codice}_{g}_{dal:%Y%m%d}_{al:%Y%m%d}"
    if formato == "xlsx":
        etichetta, unita = CD.GRANDEZZE[g]
        b = await asyncio.to_thread(CD.esporta_xlsx, serie, f"{p.codice} – {etichetta}", unita)
        return allegato(b, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{nome}.xlsx")
    try:
        dati = await asyncio.to_thread(CD.esporta_csv, serie, formato)
    except CD.CurvaNonValida as e:
        raise _no(str(e)) from None
    return allegato(dati, "text/csv; charset=utf-8", f"{nome}.csv")


async def _registra(p: C.Punto, g: str, serie: CD.Serie, fonte: str, *, prova: bool = False,
                    sostituisci: bool = False, passo: int = CD.PASSO) -> list[dict[str, Any]]:  # fmt: skip
    try:
        return await C.registra(db_dati(), await _radice(), p, g, serie, fonte, utente().username, prova=prova,
                                sostituisci=sostituisci, passo=passo)  # fmt: skip
    except CD.CurvaNonValida as e:
        raise _no(str(e), HTTPStatus.CONFLICT) from None
    except OSError as e:
        log.error("Archivio delle curve non scrivibile: %s", type(e).__name__)
        raise _no("La cartella «energia» non è scrivibile: controlla Amministrazione → Configurazione → Percorsi", HTTPStatus.CONFLICT) from None


@bp.post("/curve/importa")
@usa
async def curve_importa():
    """File CSV (`files`, uno o più) di un punto e di una grandezza: anteprima, con `conferma=1` salva. Il file di
    e-distribuzione non contiene il POD: si sceglie; se il nome del file ne porta un altro la riga è un errore. Il file
    confermato dall'utente sostituisce anche i valori di una fonte che prevale: l'anteprima lo dice (`avviso`)."""
    p, g = await _punto(request.form.get("codice"), nuovo=True), _grandezza(request.form.get("grandezza"))
    if (g == "produzione") != (p.tipo == "impianto"):
        raise _no("La produzione si carica sull'impianto, le altre grandezze sul POD")
    arrivati = request.files.getlist("files")
    if not arrivati or len(arrivati) > MAX_FILE_IMPORTATI:
        raise _no(f"Scegli da 1 a {MAX_FILE_IMPORTATI} file CSV")
    conferma = request.form.get("conferma") == "1"
    esiti, tutte = [], {CD.PASSO: {}, CD.ORARIO: {}}
    for f in arrivati:
        e: dict[str, Any] = {"file": f.filename}
        esiti.append(e)
        try:
            if p.tipo == "pod" and (altro := CD.pod_dal_nome(f.filename)) and altro != p.codice:
                raise CD.CurvaNonValida(f"il nome del file riporta un altro POD ({altro})")
            letta = await asyncio.to_thread(CD.leggi_csv, f.read(), True)
        except CD.CurvaNonValida as x:
            e["errore"] = str(x)
            continue
        diversi = sum(1 for passo, s in letta.per_passo() for t, v in s.items() if t in tutte[passo] and tutte[passo][t] != v)
        if diversi:
            e["errore"] = f"{diversi} valori diversi da un altro file scelto per lo stesso periodo: file non usato"
            continue
        e |= {"mesi": sorted({m for _, s in letta.per_passo() for m in CD.per_mese(s)}), "valori": len(letta.serie) + len(letta.oraria),
              "avvisi": letta.avvisi + (["misure orarie, non ogni 15 minuti"] if letta.oraria else [])}  # fmt: skip
        for passo, s in letta.per_passo():
            tutte[passo].update(s)
    async with C.SCRITTURA:
        per_mese: dict[str, dict[str, Any]] = {}
        for passo in (CD.ORARIO, CD.PASSO):
            if tutte[passo]:
                per_mese |= {m["mese"]: m for m in await _registra(p, g, tutte[passo], "file", prova=not conferma, sostituisci=True, passo=passo)}
        mesi = [per_mese[m] for m in sorted(per_mese)]
        if conferma:
            await db_dati().commit()
    if conferma and mesi:
        audit(db(), utente(), "energia_curve", p.codice, "IMPORTA", {"grandezza": g, "mesi": [m["mese"] for m in mesi]})
        await db().commit()
    return {"codice": p.codice, "grandezza": g, "unita": CD.GRANDEZZE[g][1], "file": esiti, "mesi": mesi,
            "applicata": conferma and bool(mesi)}  # fmt: skip


@bp.post("/curve/importa-archivio")
@usa
async def curve_importa_archivio():
    """Molti punti in un file (`file`): ZIP di CSV con il POD nel nome o nella cartella, oppure Excel con un POD per colonna
    e un'ora per riga. Anteprima per punto; con `conferma=1` salva. A differenza del file singolo non sostituisce i valori di
    una fonte che prevale: sono tanti mesi insieme, l'utente non può controllarli uno per uno.
    Dopo MAX_SECONDI si ferma e dà in `restanti` i punti non ancora fatti: si rimanda lo stesso file con `solo` = quei POD."""
    inizio = time.monotonic()
    f, g = request.files.get("file"), _grandezza(request.form.get("grandezza") or "attiva_prelevata")
    if f is None or not f.filename:
        raise _no("Scegli un file .zip, .xlsx o .csv")
    if g == "produzione":
        raise _no("La produzione si carica sull'impianto, un file alla volta")
    conferma = request.form.get("conferma") == "1"
    try:
        lette, scartati = await asyncio.to_thread(CA.leggi, f.read(), f.filename)
    except CD.CurvaNonValida as e:
        raise _no(str(e)) from None
    noti = await _punti()
    sedi = {s.id: f"{s.codice} – {s.denominazione}" for s in (await db_dati().scalars(
        await scrittura.seleziona(db_dati(), Sede))).all()}  # fmt: skip
    if solo := {x for x in (request.form.get("solo") or "").split(",") if x}:
        lette, scartati = {k: v for k, v in lette.items() if k in solo}, []
    esiti, restanti = [], sorted(lette)
    for codice, letta in sorted(lette.items()):
        if esiti and time.monotonic() - inizio > MAX_SECONDI:
            break
        restanti.remove(codice)
        p = noti.get(codice) or C.Punto(codice, "pod")
        mesi: dict[str, dict[str, Any]] = {}
        if conferma:
            async with C.SCRITTURA:
                for passo, serie in letta.per_passo():
                    mesi |= {m["mese"]: m for m in await _registra(p, g, serie, "file", passo=passo)}
                await db_dati().commit()  # un punto alla volta: un errore più avanti non perde quelli già fatti
        else:
            for passo, serie in letta.per_passo():
                mesi |= {m["mese"]: m for m in await _registra(p, g, serie, "file", prova=True, passo=passo)}
        esiti.append(_esito_punto(p, sedi.get(p.sede_id), list(mesi.values()), letta.avvisi, noto=codice in noti))
    if conferma and esiti:
        audit(db(), utente(), "energia_curve", "archivio", "IMPORTA", {"grandezza": g, "punti": [e["codice"] for e in esiti]})
        await db().commit()
    return {"grandezza": g, "unita": CD.GRANDEZZE[g][1], "punti": esiti, "scartati": scartati, "restanti": restanti,
            "applicata": conferma and bool(esiti)}


def _esito_punto(p: C.Punto, sede: str | None, mesi: list[dict[str, Any]], avvisi: list[str], noto: bool) -> dict[str, Any]:
    conta = {k: sum(m["esito"] == k for m in mesi) for k in ("nuovo", "aggiornato", "invariato")}
    conta["registro"] = sum(m["esito"] in (C.DA_REGISTRARE, C.REGISTRATO) for m in mesi)
    testi = list(avvisi)
    if not noto:
        testi.insert(0, "POD senza contatore in AURA: le misure si salvano, ma senza la sede")
    if tenuti := [m["mese"] for m in mesi if m["conservati"]]:
        testi.append(f"valori di una fonte che prevale non sostituiti in {len(tenuti)} mesi")
    return {"codice": p.codice, "sede": sede, "tensione": p.tensione, "dal": min((m["mese"] for m in mesi), default=None),
            "al": max((m["mese"] for m in mesi), default=None), "nuovi": conta["nuovo"], "aggiornati": conta["aggiornato"],
            "invariati": conta["invariato"], "da_registrare": conta["registro"], "incompleti": sum(m["presenti"] < m["attesi"] for m in mesi),
            "orari": sum(m["passo"] == CD.ORARIO for m in mesi), "totale": round(sum(m["totale"] for m in mesi), 3),
            "avvisi": testi}  # fmt: skip


# =========================================================================== portali: accesso

async def _servizio(azione: Callable[[ClientPortali], Awaitable[Any]], timeout: float = 30.0) -> Any:
    try:
        async with ClientPortali(timeout=timeout, transport=_trasporto) as c:
            return await azione(c)
    except ErroreServizio as e:
        raise ErroreApi(e.stato, e.messaggio) from None


def _uid() -> str:
    return str(utente().id)


async def _sessione(c: ClientPortali) -> dict[str, Any]:
    s = await c.sessione_di(_uid())
    if not s or s.get("stato") in ("chiusa", "scaduta", "errore"):
        raise _no("Nessun accesso aperto: scegli il portale e apri l'accesso", HTTPStatus.CONFLICT)
    return s


@bp.get("/portali/servizio")
@mostra
async def portali_servizio():
    esito: dict[str, Any] = {"configurato": configurato(), "raggiungibile": False}
    if configurato():
        try:
            async with ClientPortali(timeout=5, transport=_trasporto) as c:
                s = await c.salute()
            esito.update(raggiungibile=True, browser=s.get("browser"), sessioni=s.get("sessioni"))
        except ErroreServizio as e:
            esito["errore"] = e.messaggio
    return {"servizio": esito, "canali": [{"chiave": k, "etichetta": e, "automatico": a} for k, (e, a) in CANALI.items()]}


@bp.get("/portali/accesso")
@usa
async def accesso_stato():
    return {"sessione": await _servizio(lambda c: c.sessione_di(_uid()))}


@bp.post("/portali/accesso")
@usa
async def accesso_apri():
    canale = (request.get_json(silent=True) or {}).get("canale")
    if canale not in CANALI:
        raise _no("Portale non valido")
    s = await _servizio(lambda c: c.apri(_uid(), canale), 60)
    audit(db(), utente(), "energia_portali", canale, "ACCESSO", {})
    await db().commit()
    return {"sessione": s}


@bp.get("/portali/accesso/schermo")
@usa
async def accesso_schermo():
    dopo = request.args.get("dopo", type=int)

    async def leggi(c):
        return await c.schermo((await _sessione(c))["sessione_id"], dopo)

    r = await _servizio(leggi)
    if r is None:
        return nessun_contenuto()
    return current_app.response_class(r[0], mimetype="image/jpeg", headers={
        "Cache-Control": "no-store", **({"X-Schermo-N": str(r[1])} if r[1] is not None else {})})  # fmt: skip


@bp.post("/portali/accesso/input")
@usa
async def accesso_input():
    """Clic, testo, tasti verso la pagina del portale. Il corpo NON si registra mai."""
    try:
        azione = valida_input(request.get_json(silent=True))
    except ErroreServizio as e:
        raise ErroreApi(e.stato, e.messaggio) from None

    async def manda(c):
        await c.input((await _sessione(c))["sessione_id"], azione)

    await _servizio(manda)
    return nessun_contenuto()


@bp.post("/portali/accesso/esci")
@usa
async def accesso_esci():
    async def esci(c):
        s = await c.sessione_di(_uid())
        return (await c.esci(s["sessione_id"])).get("stato") if s else "chiusa"

    return {"stato": await _servizio(esci, 60)}


# =========================================================================== portali: lavori

def _lavoro_json(l: C.PortaleLavoro) -> dict[str, Any]:
    r = l.richiesta or {}
    return {"id": l.id, "canale": l.canale, "utente": l.utente, "mio": l.utente_id == _uid(), "stato": l.stato,
            "messaggio": l.messaggio, "totale": l.totale, "fatti": l.fatti, "grandezze": r.get("grandezze") or [], "dal": r.get("dal"),
            "al": r.get("al"), "punti": len({e["pod"] for e in r.get("elementi") or []}), "risultati": l.risultati or [],
            "ricognizione": r.get("ricognizione"), "concluso": l.concluso_il is not None,
            "creato_il": l.creato_il.isoformat(timespec="seconds"),
            "concluso_il": l.concluso_il.isoformat(timespec="seconds") if l.concluso_il else None}  # fmt: skip


async def _lavoro(id_: int, *, mio: bool = False) -> C.PortaleLavoro:
    richiede_ente_dati()
    l = await db_dati().get(C.PortaleLavoro, id_, populate_existing=True)
    if l is None or l.valido_al is not None:
        raise _no("Lavoro non trovato", HTTPStatus.NOT_FOUND)
    if mio and l.utente_id != _uid():
        raise _no("Il lavoro è di un altro utente: usa il suo accesso al portale", HTTPStatus.FORBIDDEN)
    return l


def mesi_da_chiedere(stati: list[dict[str, Any]], solo_mancanti: bool) -> list[str]:
    """I mesi da chiedere al portale: tutti, o quelli mancanti e incompleti. L'ultimo mese archiviato si richiede
    sempre (skill load-curve: può essere stato scaricato prima della chiusura o rettificato)."""
    if not solo_mancanti:
        return [s["mese"] for s in stati]
    presenti = [s["mese"] for s in stati if s["stato"] != "mancante"]
    return [s["mese"] for s in stati if s["stato"] != "completo" or s["mese"] == presenti[-1]]


@bp.post("/portali/lavori")
@usa
async def lavori_crea():
    """Scarico da e-distribuzione: {"codici": [POD…], "grandezze": [chiave…], "dal": "AAAA-MM", "al": "AAAA-MM",
    "solo_mancanti": true}. Senza grandezze: attiva prelevata. I mesi fuori dai 18 del portale e il mese in corso si tolgono, con un avviso."""
    corpo = request.get_json(silent=True) or {}
    grandezze = corpo.get("grandezze") or ["attiva_prelevata"]
    if not isinstance(grandezze, list) or any(g not in GRANDEZZE_ED for g in grandezze):
        raise _no("Dal portale si scaricano: " + ", ".join(CD.GRANDEZZE[g][0].lower() for g in GRANDEZZE_ED))
    grandezze = [g for g in GRANDEZZE_ED if g in grandezze]
    codici = corpo.get("codici")
    if not isinstance(codici, list) or not 1 <= len(codici) <= 300:
        raise _no("Scegli da 1 a 300 punti")
    minimo, massimo = CD.sposta_mese(C.ultimo_mese_chiuso(), 1 - MESI_INDIETRO), C.ultimo_mese_chiuso()
    avvisi = []
    try:
        dal, al = CD.valida_mese(corpo.get("dal") or minimo), CD.valida_mese(corpo.get("al") or massimo)
    except CD.CurvaNonValida as e:
        raise _no(str(e)) from None
    if dal < minimo:
        avvisi.append(f"Il portale va indietro di {MESI_INDIETRO} mesi: si parte da {minimo}")
        dal = minimo
    if al > massimo:
        avvisi.append(f"Il mese in corso non è disponibile: ci si ferma a {massimo}")
        al = massimo
    if al < dal:
        raise _no(f"Nessun mese disponibile nel periodo: il portale dà da {minimo} a {massimo}")
    punti = await _punti()
    elementi = []
    for codice in dict.fromkeys(str(x) for x in codici):
        p = punti.get(codice) or await _punto(codice, nuovo=True)
        if p.tipo != "pod":
            raise _no(f"{p.codice}: dal portale si scaricano i POD, non gli impianti")
        righe = (await db_dati().scalars(select(C.Curva).where(C.Curva.codice == p.codice, C.Curva.grandezza.in_(grandezze),
                                                                   C.Curva.valido_al.is_(None)))).all()  # fmt: skip
        for g in grandezze:
            stati = C.copertura([r for r in righe if r.grandezza == g], dal, al)
            if mesi := mesi_da_chiedere(stati, corpo.get("solo_mancanti", True) is not False):
                elementi.append({"pod": p.codice, "grandezza": g, "mesi": mesi})
    richiesta = {"grandezze": grandezze, "dal": dal, "al": al, "elementi": elementi}

    async def crea(c):
        s = await _sessione(c)
        if s["canale"] != "e_distribuzione" or s["stato"] != "pronta":
            raise _no("Prima entra nel portale di e-distribuzione nella scheda Accedi", HTTPStatus.CONFLICT)
        return await c.crea_lavoro(s["sessione_id"], {"elementi": elementi})

    r = await _servizio(crea)
    id_ = await scrittura.inserisci(db_dati(), C.PortaleLavoro, utente().username, {
        "utente_id": _uid(), "utente": utente().username, "canale": "e_distribuzione", "lavoro_servizio": r["lavoro_id"],
        "stato": r["stato"], "richiesta": richiesta, "risultati": [], "totale": r["totale"], "fatti": 0})  # fmt: skip
    await db_dati().commit()
    audit(db(), utente(), "energia_portali", str(id_), "LAVORO", {"punti": len(codici), "dal": dal, "al": al, "grandezze": grandezze})
    await db().commit()
    return {**_lavoro_json(await _lavoro(id_)), "avvisi": avvisi}, HTTPStatus.CREATED


@bp.get("/portali/lavori")
@mostra
async def lavori_elenco():
    richiede_ente_dati()
    righe = (await db_dati().scalars(select(C.PortaleLavoro).where(C.PortaleLavoro.valido_al.is_(None))
                                         .order_by(C.PortaleLavoro.id.desc()).limit(30))).all()  # fmt: skip
    return {"lavori": [{k: v for k, v in _lavoro_json(l).items() if k != "risultati"} for l in righe]}


async def _aggiorna(l: C.PortaleLavoro) -> C.PortaleLavoro:
    """Interroga il servizio, archivia i mesi nuovi e registra gli esiti. Un mese già archiviato non si riscarica."""
    async with _blocchi.setdefault(l.id, asyncio.Lock()):
        l = await _lavoro(l.id)
        if l.concluso_il:
            _blocchi.pop(l.id, None)
            return l
        try:
            async with ClientPortali(transport=_trasporto) as c:
                try:
                    stato = await c.lavoro(l.lavoro_servizio)
                except ErroreServizio as e:
                    if e.stato != HTTPStatus.NOT_FOUND:
                        raise
                    l.stato, l.concluso_il = "errore", datetime.now().replace(microsecond=0)
                    l.messaggio = "Il servizio è stato riavviato: i mesi già archiviati restano, avvia un nuovo scarico"
                    await db_dati().commit()
                    return l
                fatti = {(r["pod"], r["grandezza"], r["mese"]): r for r in l.risultati or [] if not r.get("da_riprovare")}
                punti, completo = None, True
                for r in stato.get("risultati") or []:
                    k = (r["pod"], g := r["grandezza"], r["mese"])
                    if k in fatti:
                        continue
                    esito = {"pod": r["pod"], "grandezza": g, "mese": r["mese"], "esito": r["esito"], "messaggio": r.get("messaggio") or ""}
                    if r["esito"] == "ok":
                        punti = punti or await _punti()
                        try:
                            b = await c.file_lavoro(l.lavoro_servizio, r["file"]["nome"], r["file"]["sha256"])
                            letta = await asyncio.to_thread(CD.leggi_csv, b)
                            if list(letta.per_mese()) != [r["mese"]]:
                                raise CD.CurvaNonValida("il file contiene un altro mese: non archiviato")
                            if g != "attiva_prelevata" and any(letta.serie.values()) and letta.serie == await asyncio.to_thread(
                                    CD.leggi_mese, await _radice(), r["pod"], "attiva_prelevata", r["mese"]):  # fmt: skip
                                raise CD.CurvaNonValida("il file è identico all'attiva prelevata: la pagina del portale non ha "
                                                        "cambiato grandezza, non archiviato")  # fmt: skip
                            async with C.SCRITTURA:
                                m = (await _registra(punti.get(r["pod"]) or C.Punto(r["pod"], "pod"), g, letta.serie,
                                                     l.canale))[0]  # fmt: skip
                                await db_dati().commit()
                            esito |= {"archivio": m["esito"], "presenti": m["presenti"], "attesi": m["attesi"],
                                      "totale": m["totale"], "messaggio": "; ".join([*letta.avvisi, *filter(None, [m["avviso"]])])}  # fmt: skip
                        except CD.CurvaNonValida as e:
                            esito |= {"esito": "errore", "messaggio": str(e)}
                        except ErroreServizio as e:
                            esito |= {"esito": "errore", "messaggio": e.messaggio, "da_riprovare": True}
                            completo = False
                    fatti[k] = esito
                l = await _lavoro(l.id)
                l.risultati, l.fatti = list(fatti.values()), int(stato.get("fatti") or 0)
                l.stato, l.messaggio = stato["stato"], (stato.get("messaggio") or "")[:500] or None
                if stato.get("ricognizione") and not l.richiesta.get("ricognizione"):
                    l.richiesta = {**l.richiesta, "ricognizione": stato["ricognizione"]}
                if stato["stato"] in CONCLUSI and completo:
                    l.concluso_il = datetime.now().replace(microsecond=0)
                await db_dati().commit()
                if l.concluso_il:
                    try:
                        await c.cancella(l.lavoro_servizio)
                    except ErroreServizio:
                        log.info("Temporanei del lavoro %s non cancellati: scadono da soli", l.id)
        except ErroreServizio as e:
            raise ErroreApi(e.stato, e.messaggio) from None
    return l


@bp.get("/portali/lavori/<int:id_>")
@mostra
async def lavori_stato(id_: int):
    return _lavoro_json(await _aggiorna(await _lavoro(id_)))


@bp.post("/portali/lavori/<int:id_>/riprendi")
@usa
async def lavori_riprendi(id_: int):
    l = await _lavoro(id_, mio=True)
    await _servizio(lambda c: c.riprendi(l.lavoro_servizio))
    return _lavoro_json(await _aggiorna(l))


@bp.delete("/portali/lavori/<int:id_>")
@usa
async def lavori_ferma(id_: int):
    """Ferma il lavoro; i mesi già scaricati si archiviano."""
    l = await _lavoro(id_, mio=True)
    if not l.concluso_il:
        await _servizio(lambda c: c.ferma(l.lavoro_servizio), 130)
        l = await _aggiorna(l)
    return _lavoro_json(l)


@bp.post("/portali/raccolti")
@usa
async def raccolti_archivia():
    """File che l'utente ha scaricato da sé nella pagina del portale: {"file": nome, "codice", "grandezza"} archivia,
    {"file": nome, "scarta": true} lo butta. Non c'è anteprima: i valori di una fonte che prevale restano (per sostituirli
    si scarica il file e si importa a mano). Se il formato non è una curva quartoraria il file resta scaricabile."""
    corpo = request.get_json(silent=True) or {}
    p = g = None
    if not corpo.get("scarta"):
        p, g = await _punto(corpo.get("codice"), nuovo=True), _grandezza(corpo.get("grandezza"))
        if (g == "produzione") != (p.tipo == "impianto"):
            raise _no("La produzione si carica sull'impianto, le altre grandezze sul POD")

    async def prendi(c):
        s = await c.sessione_di(_uid())
        r = next((x for x in (s or {}).get("raccolti") or [] if x["nome"] == corpo.get("file")), None)
        if r is None:
            raise _no("File non trovato tra quelli scaricati", HTTPStatus.NOT_FOUND)
        mesi = []
        if p is not None:
            try:
                letta = await asyncio.to_thread(CD.leggi_csv, await c.raccolto(s["sessione_id"], r["nome"], r["sha256"]))
            except CD.CurvaNonValida as e:
                raise _no(f"{e}. Scarica il file e mandalo a chi segue AURA: serve a riconoscere il formato") from None
            async with C.SCRITTURA:
                mesi = await _registra(p, g, letta.serie, s["canale"])
                await db_dati().commit()
        await c.togli_raccolto(s["sessione_id"], r["nome"])
        return mesi

    return {"mesi": await _servizio(prendi)}


@bp.get("/portali/raccolti/<nome>")
@usa
async def raccolti_file(nome: str):
    async def prendi(c):
        s = await c.sessione_di(_uid())
        r = next((x for x in (s or {}).get("raccolti") or [] if x["nome"] == nome), None)
        if r is None:
            raise _no("File non trovato tra quelli scaricati", HTTPStatus.NOT_FOUND)
        return await c.raccolto(s["sessione_id"], r["nome"], r["sha256"])

    return allegato(await _servizio(prendi, 120), "text/csv; charset=utf-8", nome)
