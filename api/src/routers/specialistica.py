"""Assistente specialistico per argomenti (AURA, progettazione/aura_specialistica.md).

- `GET /argomenti`, `GET /argomenti/<codice>/fonti`: argomenti con i conteggi e fonti di un argomento
  (chi vede l'Assistente o Archivi → Argomenti);
- fonti aggiunte a mano, modificate, confermate (le novità notturne da verificare) e tolte
  (cancellazione logica): Archivi → Argomenti «Usa». Modificare il contenuto di una fonte del
  pacchetto la rende `manuale` (la modifica dell'amministratore prevale sui pacchetti successivi);
- `GET /stato`, `POST /aggiorna`: ultimo giro, server di distribuzione, ricerca web; «Aggiorna ora»
  accoda il giro al worker;
- `GET/PUT /server`, `POST /server/controlla`, `POST /server/applica`: server di distribuzione degli
  elenchi; la versione disponibile si applica solo con «Applica» (importazione come pacchetto);
- normativa regionale (11/12/2026): `GET /regioni` (regioni del pacchetto con i siti ufficiali),
  `GET/PUT /impostazioni` (`{regione}` dell'ente, predefinita emilia_romagna), conteggi `regionali`
  e `bandi_aperti` per regione in `GET /argomenti?regione=`, filtri `ambito` e `regione` delle
  fonti, campi `ambito`, `regione` e dei bandi nelle fonti;
- `GET/PUT /ricerca-web`, `POST /ricerca-web/prova`: motore di ricerca (chiave cifrata, mai
  restituita: `chiave_impostata`; `chiave: ""` la toglie, chiave assente la lascia), domini
  preferiti, risultati massimi (Archivi → Ricerca web). SearXNG (20/12/2026): `indirizzo` del
  server (es. http://searxng:8080; `""` lo toglie) e `chiave_searxng` facoltativa (cifrata, come la
  chiave); l'indirizzo può stare nella rete interna di Docker, quindi lo imposta solo
  l'amministratore dell'ente e si controlla solo la forma (common/rete.py, motivo_rifiuto_servizio).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from http import HTTPStatus
from typing import Literal

import httpx
from flask import Blueprint, request
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, or_, select

from auth.gruppi import controlla_voce, richiede_voce
from deps import audit, autenticato, db, ente_id, impostazioni, notifica, risorse, utente
from web import ErroreApi, corpo, nessun_contenuto
from common import cifratura, coda, rete
from common.models import PacchettoImportato, Ruolo
from common.pacchetti import PacchettoNonValido, analizza, da_zip, importa, leggi_pacchetto
from common.specialistica import giro, server
from common.specialistica import modelli as M
from common.specialistica import regioni as RG
from common.specialistica import sottoargomenti as SA
from common.specialistica import ricerca_web as W
from common.specialistica.formato import FONTI, STATI, TIPI_DOCUMENTO, TIPI_NORMA, TIPI_UE, DocumentoIn, NormaIn
from common.specialistica.importa import _scrivi, _togli_passaggi
from common.specialistica.indicizza import Indicizzatore, scheda
from common.specialistica.recupero import url_fonte

bp = Blueprint("specialistica", __name__, url_prefix="/api/v1/specialistica")

# consultazione: chi vede l'Assistente o la scheda Argomenti
vede_argomenti = lambda vista: autenticato(modulo=None)(  # noqa: E731
    controlla_voce(("atti.assistente", "archivi.argomenti"), "mostra")(vista))
vede_stato = lambda vista: autenticato(modulo=None)(  # noqa: E731
    controlla_voce(("archivi.argomenti", "archivi.ricerca_web", "atti.assistente"), "mostra")(vista))
usa_argomenti = richiede_voce("archivi.argomenti", "usa")
vede_ricerca_web = richiede_voce("archivi.ricerca_web", "mostra")
usa_ricerca_web = richiede_voce("archivi.ricerca_web", "usa")


# --- schemi ---------------------------------------------------------------------------------


class FonteIn(BaseModel):
    tipo: str
    estremi: str = Field(min_length=3, max_length=500)
    titolo: str | None = None
    breve: str | None = Field(None, max_length=300)
    urn: str | None = None
    celex: str | None = None
    url: str | None = None
    fonte: str | None = None
    stato: Literal["vigente", "abrogato", "da_verificare"] = "vigente"
    sostituito_da: str | None = Field(None, max_length=300)
    etichette: list[str] = []
    chiave: str | None = Field(None, max_length=120)
    data: str | None = None
    note: str | None = None
    # normativa regionale e bandi
    ambito: Literal["nazionale", "ue", "regionale"] | None = None
    regione: str | None = Field(None, max_length=40)
    scadenza: str | None = None
    apertura: str | None = None
    destinatari: list[str] | None = None
    stato_bando: Literal["aperto", "chiuso", "in_arrivo"] | None = None
    programma: str | None = Field(None, max_length=200)
    dotazione: str | None = Field(None, max_length=500)


class FonteModifica(BaseModel):
    tipo: str | None = None
    estremi: str | None = Field(None, min_length=3, max_length=500)
    titolo: str | None = None
    breve: str | None = Field(None, max_length=300)
    urn: str | None = None
    celex: str | None = None
    url: str | None = None
    fonte: str | None = None
    stato: Literal["vigente", "abrogato", "da_verificare"] | None = None
    sostituito_da: str | None = Field(None, max_length=300)
    etichette: list[str] | None = None
    data: str | None = None
    note: str | None = None
    confermata: bool | None = None
    ambito: Literal["nazionale", "ue", "regionale"] | None = None
    regione: str | None = Field(None, max_length=40)
    scadenza: str | None = None
    apertura: str | None = None
    destinatari: list[str] | None = None
    stato_bando: Literal["aperto", "chiuso", "in_arrivo"] | None = None
    programma: str | None = Field(None, max_length=200)
    dotazione: str | None = Field(None, max_length=500)


class ImpostazioniIn(BaseModel):
    regione: str = Field(min_length=2, max_length=40)


class ServerIn(BaseModel):
    url: str | None = Field(None, max_length=500)


class RicercaWebIn(BaseModel):
    provider: Literal["nessuno", "brave", "tavily", "anthropic", "searxng"] | None = None
    chiave: str | None = Field(None, max_length=500)
    indirizzo: str | None = Field(None, max_length=500)  # searxng; "" lo toglie
    chiave_searxng: str | None = Field(None, max_length=500)  # searxng, facoltativa; "" la toglie
    domini_preferiti: list[str] | None = None
    max_risultati: int | None = Field(None, ge=1, le=20)


class ProvaIn(BaseModel):
    domanda: str = Field(min_length=2, max_length=400)


# --- viste ----------------------------------------------------------------------------------


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def vista_fonte(f: M.SpecFonte) -> dict:
    return {
        "id": f.id, "chiave": f.chiave, "categoria": f.categoria, "tipo": f.tipo, "estremi": f.estremi,
        "titolo": f.titolo, "breve": f.breve, "urn": f.urn, "celex": f.celex, "url": f.url,
        "link": url_fonte(f), "fonte": f.fonte, "data": f.data, "stato": f.stato,
        "sostituito_da": f.sostituito_da, "etichette": f.etichette or [], "origine": f.origine,
        "confermata": f.confermata, "raccoglitore": f.raccoglitore, "note": f.note,
        "testo_aggiornato_il": _iso(f.testo_aggiornato_il), "ultimo_controllo": _iso(f.ultimo_controllo),
        "errore": f.errore, "ambito": f.ambito or M.NAZIONALE, "regione": f.regione or None,
        "scadenza": _giorno(f.scadenza), "apertura": _giorno(f.apertura), "destinatari": f.destinatari or [],
        "stato_bando": f.stato_bando, "programma": f.programma, "dotazione": f.dotazione,
    }  # fmt: skip


def _giorno(d: date | None) -> str | None:
    return d.isoformat() if d else None


async def conteggi(sessione, argomento_id: str, regione: str | None = None, oggi: date | None = None) -> dict:
    """Conteggi delle fonti nazionali e UE più quelle della `regione` (quelle che l'assistente usa
    per la regione); `regionali` = fonti della regione, `bandi_aperti` = bandi usabili oggi."""
    regioni = [M.NESSUNA_REGIONE] + ([regione] if regione else [])
    valide = (M.SpecFonte.argomento_id == argomento_id, M.SpecFonte.valido_al.is_(None),
              M.SpecFonte.regione.in_(regioni))  # fmt: skip
    righe = (await sessione.execute(select(M.SpecFonte.categoria, M.SpecFonte.stato, M.SpecFonte.confermata,
                                           M.SpecFonte.regione, M.SpecFonte.origine, func.count()).where(*valide)
                                    .group_by(M.SpecFonte.categoria, M.SpecFonte.stato, M.SpecFonte.confermata,
                                              M.SpecFonte.regione, M.SpecFonte.origine))).all()  # fmt: skip
    c = {"norme": 0, "vigenti": 0, "abrogate": 0, "documenti": 0, "da_verificare": 0, "passaggi": 0,
         "regionali": 0, "bandi_aperti": 0, "documenti_ente": 0}  # fmt: skip
    for categoria, stato, confermata, reg, origine, n in righe:
        if origine == M.CARTELLA:
            c["documenti_ente"] += n  # cartella NORMATIVA: solo per «Integra con il RAG», non fonti ufficiali
            continue
        if reg and confermata:
            c["regionali"] += n
        if not confermata or stato == M.DA_VERIFICARE:
            c["da_verificare"] += n
            if not confermata:
                continue
        if categoria == M.NORMA:
            c["norme"] += n
            if stato == M.VIGENTE:
                c["vigenti"] += n
            elif stato == M.ABROGATO:
                c["abrogate"] += n
        else:
            c["documenti"] += n
    c["passaggi"] = await sessione.scalar(
        select(func.count()).select_from(M.SpecPassaggio).join(M.SpecFonte, M.SpecFonte.id == M.SpecPassaggio.fonte_id)
        .where(M.SpecPassaggio.argomento_id == argomento_id, M.SpecFonte.origine != M.CARTELLA, *valide)) or 0  # fmt: skip
    oggi = oggi or date.today()
    bandi = (await sessione.scalars(select(M.SpecFonte).where(*valide, M.SpecFonte.confermata.is_(True),
                                                               M.SpecFonte.tipo == M.BANDO))).all()  # fmt: skip
    c["bandi_aperti"] = sum(1 for b in bandi if b.bando_usabile(oggi))
    return c


async def elenco_argomenti(sessione, ente: str, con_conteggi: bool = True, regione: str | None = None) -> list[dict]:
    righe = (await sessione.scalars(select(M.SpecArgomento).where(M.SpecArgomento.ente_id == ente,
                                                                   M.SpecArgomento.attivo.is_(True))
                                    .order_by(M.SpecArgomento.ordine, M.SpecArgomento.nome))).all()  # fmt: skip
    uscita = []
    for a in righe:
        v = {"codice": a.codice, "nome": a.nome, "descrizione": a.descrizione, "ordine": a.ordine,
             "versione": a.versione, "aggiornato_il": _iso(a.aggiornato_il),
             "sottoargomenti": SA.pubblico(a)}  # fmt: skip
        if con_conteggi:
            v["conteggi"] = await conteggi(sessione, a.id, regione)
        uscita.append(v)
    return uscita


async def ricerca_web_disponibile(sessione, ente: str) -> bool:
    return W.configurazione(await M.impostazioni(sessione, ente), impostazioni()).disponibile


async def _argomento(codice: str) -> M.SpecArgomento:
    a = await db().scalar(select(M.SpecArgomento).where(M.SpecArgomento.ente_id == ente_id(),
                                                         M.SpecArgomento.codice == codice))  # fmt: skip
    if a is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Argomento non trovato")
    return a


async def _fonte(fonte_id: str) -> M.SpecFonte:
    f = await db().get(M.SpecFonte, fonte_id)
    if f is None or f.ente_id != ente_id() or f.valido_al is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Fonte non trovata")
    return f


# --- argomenti e fonti --------------------------------------------------------------------------


@bp.get("/argomenti")
@vede_argomenti
async def argomenti():
    sessione = db()
    regione = (request.args.get("regione") or "").strip() or await RG.regione_ente(sessione, ente_id())
    return await elenco_argomenti(sessione, ente_id(), regione=regione)


@bp.get("/argomenti/<codice>/fonti")
@vede_argomenti
async def fonti(codice: str):
    a = await _argomento(codice)
    q = select(M.SpecFonte).where(M.SpecFonte.argomento_id == a.id, M.SpecFonte.valido_al.is_(None))
    if tipo := request.args.get("tipo"):
        q = q.where(or_(M.SpecFonte.tipo == tipo, M.SpecFonte.categoria == tipo))
    if stato := request.args.get("stato"):
        q = q.where(M.SpecFonte.confermata.is_(False) | (M.SpecFonte.stato == stato) if stato == M.DA_VERIFICARE
                    else M.SpecFonte.stato == stato)  # fmt: skip
    if ambito := request.args.get("ambito"):
        q = q.where(M.SpecFonte.ambito == ambito)
    if regione := request.args.get("regione"):
        q = q.where(M.SpecFonte.regione == regione)
    if testo := (request.args.get("q") or "").strip():
        like = f"%{testo}%"
        q = q.where(or_(M.SpecFonte.estremi.ilike(like), M.SpecFonte.titolo.ilike(like), M.SpecFonte.breve.ilike(like),
                        M.SpecFonte.chiave.ilike(like)))  # fmt: skip
    righe = (await db().scalars(q.order_by(M.SpecFonte.categoria.desc(), M.SpecFonte.estremi))).all()
    return [vista_fonte(f) for f in righe]


def _chiave(estremi: str, esistenti: set[str]) -> str:
    base = unicodedata.normalize("NFKD", estremi.lower()).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")[:80] or "fonte"
    chiave, n = base, 1
    while chiave in esistenti:
        n += 1
        chiave = f"{base}-{n}"
    return chiave


def _voce(dati: dict, chiave: str):
    """La fonte come voce del formato degli elenchi (stessi controlli dei pacchetti)."""
    tipo = dati.get("tipo")
    try:
        if tipo in TIPI_DOCUMENTO:
            campi = ("tipo", "estremi", "titolo", "url", "stato", "etichette", "data")
            if tipo == M.BANDO:
                campi += CAMPI_BANDO
            return DocumentoIn.model_validate({k: dati.get(k) for k in campi if dati.get(k) is not None}
                                              | {"chiave": chiave})  # fmt: skip
        if tipo in TIPI_NORMA:
            campi = ("tipo", "estremi", "titolo", "breve", "urn", "celex", "url", "stato", "sostituito_da", "etichette")
            voce = {k: dati.get(k) for k in campi if dati.get(k) is not None} | {"chiave": chiave}
            voce["fonte"] = dati.get("fonte") or ("normattiva" if dati.get("urn") else "eurlex" if dati.get("celex") else "altra")
            return NormaIn.model_validate(voce)
    except ValidationError as e:
        errori = "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors())
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Fonte non valida: {errori}") from e
    raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY,
                    f"Tipo non previsto: ammessi {', '.join(TIPI_NORMA + TIPI_DOCUMENTO)}")  # fmt: skip


CAMPI_BANDO = ("scadenza", "apertura", "destinatari", "stato_bando", "programma", "dotazione")


async def _ambito(sessione, f: M.SpecFonte, ambito: str | None, regione: str | None) -> None:
    """Ambito e regione della fonte: regionale solo con una regione esistente; senza ambito si
    ricava dal tipo (UE per CELEX e atti UE)."""
    if regione and not ambito:
        ambito = M.REGIONALE
    if ambito is None:
        ambito = M.UE if (f.celex or f.tipo in TIPI_UE) else M.NAZIONALE
    if ambito == M.REGIONALE:
        if not regione:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Indica la regione delle fonti regionali")
        if regione not in await RG.codici(sessione, ente_id()):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Regione sconosciuta: {regione}")
        f.ambito, f.regione = M.REGIONALE, regione
    else:
        f.ambito, f.regione = ambito, M.NESSUNA_REGIONE


async def _scheda(sessione, f: M.SpecFonte) -> None:
    """Il passaggio «scheda» subito (la fonte si trova da ora); il testo al prossimo giro."""
    await _togli_passaggi(sessione, f)
    await Indicizzatore(None).salva(sessione, f, [scheda(f)])


@bp.post("/argomenti/<codice>/fonti")
@usa_argomenti
async def aggiungi_fonte(codice: str):
    a = await _argomento(codice)
    dati = corpo(FonteIn)
    if dati.fonte and dati.fonte not in FONTI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Fonte non prevista: ammesse {', '.join(FONTI)}")
    sessione = db()
    f = M.SpecFonte(ente_id=ente_id(), argomento_id=a.id, origine=M.MANUALE, confermata=True,
                    creato_da=utente().username, modificato_da=utente().username, note=dati.note,
                    tipo=dati.tipo, celex=dati.celex)  # fmt: skip
    await _ambito(sessione, f, dati.ambito, (dati.regione or "").strip() or None)
    # la chiave è unica nell'elenco (nazionale o della regione) dell'argomento
    esistenti = set((await sessione.scalars(select(M.SpecFonte.chiave).where(
        M.SpecFonte.argomento_id == a.id, M.SpecFonte.regione == f.regione))).all())  # fmt: skip
    chiave = (dati.chiave or "").strip().lower() or _chiave(dati.estremi, esistenti)
    if chiave in esistenti:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Esiste già una fonte con la chiave {chiave} in questo elenco dell'argomento")
    voce = _voce(dati.model_dump(), chiave)
    f.chiave = chiave
    _scrivi(f, voce)
    f.impronta_pacchetto = None
    if dati.fonte:
        f.fonte = dati.fonte
    sessione.add(f)
    await sessione.flush()
    await _scheda(sessione, f)
    audit(sessione, utente(), "spec_fonte", f.id, "CREATA", {"argomento": codice, "chiave": chiave,
                                                             "regione": f.regione or None})  # fmt: skip
    await sessione.commit()
    return vista_fonte(f), HTTPStatus.CREATED


CONTENUTO = ("tipo", "estremi", "titolo", "breve", "urn", "celex", "url", "sostituito_da", "etichette", "data", "fonte",
             *CAMPI_BANDO)  # fmt: skip


@bp.put("/fonti/<fonte_id>")
@usa_argomenti
async def modifica_fonte(fonte_id: str):
    f = await _fonte(fonte_id)
    dati = corpo(FonteModifica).model_dump(exclude_unset=True)
    sessione = db()
    contenuto = {k: v for k, v in dati.items() if k in CONTENUTO}
    if "ambito" in dati or "regione" in dati:
        regione = dati.get("regione") if "regione" in dati else (f.regione or None)
        ambito = dati.get("ambito") if "ambito" in dati else (None if "regione" in dati else f.ambito)
        prima = f.regione
        await _ambito(sessione, f, ambito, (regione or "").strip() or None)
        if f.regione != prima and await sessione.scalar(select(M.SpecFonte.id).where(
                M.SpecFonte.argomento_id == f.argomento_id, M.SpecFonte.regione == f.regione,
                M.SpecFonte.chiave == f.chiave, M.SpecFonte.id != f.id)):  # fmt: skip
            raise ErroreApi(HTTPStatus.CONFLICT, f"Esiste già una fonte con la chiave {f.chiave} in quell'elenco")
        if f.origine == M.PACCHETTO and f.regione != prima:
            f.origine, f.impronta_pacchetto = M.MANUALE, None
    if contenuto:
        attuale = vista_fonte(f)
        unione = {k: attuale.get(k) for k in CONTENUTO} | {"stato": dati.get("stato") or f.stato} | contenuto
        if unione.get("tipo") != M.BANDO:  # i campi dei bandi valgono solo per i bandi
            unione = {k: v for k, v in unione.items() if k not in CAMPI_BANDO}
        if unione.get("fonte") and unione["fonte"] not in FONTI:
            unione["fonte"] = None
        voce = _voce(unione, f.chiave)
        _scrivi(f, voce)
        if unione.get("fonte"):
            f.fonte = unione["fonte"]
        f.impronta_pacchetto = None
        if f.origine == M.PACCHETTO:
            f.origine = M.MANUALE  # la modifica dell'amministratore prevale sul pacchetto
        await _scheda(sessione, f)
    if dati.get("stato") is not None:
        f.stato = dati["stato"]
    if "note" in dati:
        f.note = dati["note"]
    if dati.get("confermata") is True and not f.confermata:
        f.confermata = True
        if f.stato == M.DA_VERIFICARE and "stato" not in dati:
            f.stato = M.VIGENTE
    elif dati.get("confermata") is False:
        f.confermata = False
    f.modificato_da = utente().username
    f.updated_at = M.adesso()
    audit(sessione, utente(), "spec_fonte", f.id, "MODIFICATA", {"campi": sorted(dati)})
    await sessione.commit()
    return vista_fonte(f)


@bp.delete("/fonti/<fonte_id>")
@usa_argomenti
async def togli_fonte(fonte_id: str):
    f = await _fonte(fonte_id)
    f.valido_al = M.adesso()
    f.modificato_da = utente().username
    sessione = db()
    audit(sessione, utente(), "spec_fonte", f.id, "TOLTA", {"chiave": f.chiave})
    await sessione.commit()
    return nessun_contenuto()


# --- regioni e regione dell'ente -------------------------------------------------------------------


@bp.get("/regioni")
@vede_argomenti
async def regioni():
    return await RG.elenco(db(), ente_id())


def vista_impostazioni(regione: str) -> dict:
    return {"regione": regione}


@bp.get("/impostazioni")
@vede_stato
async def leggi_impostazioni():
    return vista_impostazioni(await RG.regione_ente(db(), ente_id()))


@bp.put("/impostazioni")
@usa_argomenti
async def imposta_impostazioni():
    dati = corpo(ImpostazioniIn)
    sessione = db()
    regione = dati.regione.strip()
    if regione not in await RG.codici(sessione, ente_id()):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Regione sconosciuta: {regione}")
    imp = await M.impostazioni(sessione, ente_id(), crea=True)
    imp.regione = regione
    imp.modificato_da = utente().username
    imp.updated_at = M.adesso()
    audit(sessione, utente(), "spec_impostazioni", ente_id(), "REGIONE", {"regione": regione})
    await sessione.commit()
    return vista_impostazioni(regione)


# --- stato e giro ---------------------------------------------------------------------------------


def vista_giro(r: M.SpecAggiornamento | None) -> dict | None:
    if r is None:
        return None
    return {"id": r.id, "origine": r.origine, "stato": r.stato, "inizio": _iso(r.inizio), "fine": _iso(r.fine),
            "esito": r.esito, "dettagli": r.dettagli or {}, "richiesto_da": r.richiesto_da,
            "creato_il": _iso(r.created_at)}  # fmt: skip


@bp.get("/stato")
@vede_stato
async def stato():
    sessione = db()
    ultimo = await sessione.scalar(select(M.SpecAggiornamento).where(M.SpecAggiornamento.ente_id == ente_id())
                                   .order_by(M.SpecAggiornamento.created_at.desc()).limit(1))  # fmt: skip
    imp = await M.impostazioni(sessione, ente_id())
    conf = W.configurazione(imp, impostazioni())
    return {"ultimo_giro": vista_giro(ultimo), "server": server.stato(imp),
            "ricerca_web": {"provider": conf.provider, "configurata": conf.disponibile}}  # fmt: skip


@bp.post("/aggiorna")
@usa_argomenti
async def aggiorna():
    sessione = db()
    riga = await giro.accoda(sessione, ente_id(), M.MANUALE, utente().username)
    await sessione.commit()
    await notifica(coda.ARCHIVI, {"giro_specialistica_id": riga.id})
    return vista_giro(riga), HTTPStatus.ACCEPTED


# --- server di distribuzione -------------------------------------------------------------------


@bp.get("/server")
@vede_stato
async def leggi_server():
    return server.stato(await M.impostazioni(db(), ente_id()))


@bp.put("/server")
@usa_argomenti
async def imposta_server():
    dati = corpo(ServerIn)
    url = (dati.url or "").strip() or None
    if url and not re.match(r"^https?://\S+$", url):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "L'indirizzo deve iniziare con http:// o https://")
    sessione = db()
    imp = await M.impostazioni(sessione, ente_id(), crea=True)
    if url != imp.server_url:
        imp.server_url = url
        imp.server_versione_disponibile = imp.server_zip = imp.server_sha256 = imp.server_note = None
        imp.server_errore = imp.server_ultimo_controllo = None
    imp.modificato_da = utente().username
    audit(sessione, utente(), "spec_impostazioni", ente_id(), "SERVER", {"url": url})
    await sessione.commit()
    return server.stato(imp)


@bp.post("/server/controlla")
@usa_argomenti
async def controlla_server():
    sessione = db()
    imp = await M.impostazioni(sessione, ente_id(), crea=True)
    if not imp.server_url:
        raise ErroreApi(HTTPStatus.CONFLICT, "Indirizzo del server di distribuzione non impostato")
    await sessione.commit()  # nessuna transazione aperta mentre si aspetta il server
    async with httpx.AsyncClient(timeout=server.TIMEOUT) as http:
        esito = await server.controlla(http, imp)
    await sessione.commit()
    return esito


@bp.post("/server/applica")
@usa_argomenti
async def applica_server():
    """Scarica lo zip della versione disponibile e lo importa come pacchetto (azioni proposte)."""
    sessione = db()
    imp = await M.impostazioni(sessione, ente_id(), crea=True)
    await sessione.commit()  # lo scarico può durare minuti: nessuna transazione aperta
    try:
        async with httpx.AsyncClient(timeout=server.TIMEOUT) as http:
            contenuto = await server.scarica_zip(http, imp)
        pacchetto = leggi_pacchetto(da_zip(contenuto))
    except server.ServerErrore as e:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e
    except PacchettoNonValido as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    if pacchetto.specialistica is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Lo zip non contiene gli elenchi (cartella specialistica/)")
    voci = await analizza(sessione, ente_id(), pacchetto)
    resoconto = await importa(sessione, ente_id(), pacchetto, {}, utente().id)
    if not resoconto.errori:  # la versione proposta dal server è quella installata
        imp.versione_installata = imp.server_versione_disponibile or pacchetto.manifesto.versione
    riga = PacchettoImportato(ente_id=ente_id(), nome=pacchetto.manifesto.nome, versione=pacchetto.manifesto.versione,
                              descrizione=pacchetto.manifesto.descrizione, stato="IMPORTATO",
                              analisi_json=[v.come_dict() for v in voci], resoconto_json=resoconto.come_dict(),
                              caricato_da=utente().id, importato_il=func.now())  # fmt: skip
    sessione.add(riga)
    await sessione.flush()
    audit(sessione, utente(), "pacchetto", riga.id, "IMPORTATO",
          {"pacchetto": pacchetto.manifesto.etichetta, "origine": "server di distribuzione"})  # fmt: skip
    await sessione.commit()
    return {"resoconto": resoconto.come_dict(), "server": server.stato(imp)}


# --- ricerca web --------------------------------------------------------------------------------


def vista_ricerca_web(imp: M.SpecImpostazioni | None) -> dict:
    conf = W.configurazione(imp, impostazioni())
    return {"provider": conf.provider, "chiave_impostata": bool(imp and imp.ricerca_chiave_cifrata),
            "indirizzo": conf.indirizzo or "",
            "chiave_searxng_impostata": bool(imp and imp.ricerca_searxng_chiave_cifrata),
            "domini_preferiti": conf.domini, "max_risultati": conf.max_risultati,
            "disponibile": conf.disponibile, "anthropic_disponibile": impostazioni().llm_provider == "anthropic",
            "provider_ammessi": list(W.PROVIDER)}  # fmt: skip


@bp.get("/ricerca-web")
@vede_ricerca_web
async def leggi_ricerca_web():
    return vista_ricerca_web(await M.impostazioni(db(), ente_id()))


@bp.put("/ricerca-web")
@usa_ricerca_web
async def imposta_ricerca_web():
    dati = corpo(RicercaWebIn).model_dump(exclude_unset=True)
    sessione = db()
    imp = await M.impostazioni(sessione, ente_id(), crea=True)
    if dati.get("provider"):
        if dati["provider"] == "anthropic" and impostazioni().llm_provider != "anthropic":
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY,
                            "Il motore Anthropic si usa solo con LLM_PROVIDER=anthropic")  # fmt: skip
        imp.ricerca_provider = dati["provider"]
    if "indirizzo" in dati:
        indirizzo = (dati["indirizzo"] or "").strip()
        # SSRF: l'indirizzo del server SearXNG può essere interno (http://searxng:8080), quindi solo
        # l'amministratore dell'ente lo imposta, come i server MCP (Archivi → Server MCP)
        if indirizzo != (imp.ricerca_indirizzo or "") and not utente().ha_ruolo(Ruolo.ADMIN):
            raise ErroreApi(HTTPStatus.FORBIDDEN, "L'indirizzo del server SearXNG lo imposta solo l'amministratore dell'ente")
        if indirizzo and (motivo := rete.motivo_rifiuto_servizio(indirizzo)):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, motivo)
        imp.ricerca_indirizzo = indirizzo.rstrip("/") or None
    for campo, colonna in (("chiave", "ricerca_chiave_cifrata"), ("chiave_searxng", "ricerca_searxng_chiave_cifrata")):
        if campo not in dati:
            continue
        chiave = (dati[campo] or "").strip()
        if not chiave:
            setattr(imp, colonna, None)
        else:
            try:
                setattr(imp, colonna, cifratura.cifra(chiave, impostazioni().chiave_cifratura))
            except cifratura.ErroreCifratura as e:
                raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, str(e)) from e
    if "domini_preferiti" in dati:
        imp.ricerca_domini = W.normalizza_domini(dati["domini_preferiti"] or [])
    if dati.get("max_risultati"):
        imp.ricerca_max_risultati = dati["max_risultati"]
    imp.modificato_da = utente().username
    imp.updated_at = M.adesso()
    segreti = ("chiave", "chiave_searxng")
    audit(sessione, utente(), "spec_impostazioni", ente_id(), "RICERCA_WEB",
          {"campi": sorted(k for k in dati if k not in segreti) + [k for k in segreti if k in dati]})  # fmt: skip
    await sessione.commit()
    return vista_ricerca_web(imp)


@bp.post("/ricerca-web/prova")
@usa_ricerca_web
async def prova_ricerca_web():
    dati = corpo(ProvaIn)
    sessione = db()
    conf = W.configurazione(await M.impostazioni(sessione, ente_id()), impostazioni())
    if not conf.disponibile:
        raise ErroreApi(HTTPStatus.CONFLICT, "Ricerca web non configurata: scegli il motore e inserisci la chiave "
                                             "(per SearXNG l'indirizzo del server)")  # fmt: skip
    try:
        async with httpx.AsyncClient(timeout=conf.timeout) as http:
            esito = await W.cerca(http, conf, dati.domanda, ente_id=ente_id(), utente=utente().username,
                                  sessione=sessione, contesto="prova della ricerca web")  # fmt: skip
    except W.RicercaWebNegata as e:
        await sessione.commit()  # il registro delle uscite
        raise ErroreApi(HTTPStatus.FORBIDDEN, str(e)) from e
    except W.RicercaWebErrore as e:
        await sessione.commit()
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e
    await sessione.commit()
    return esito.come_dict()


def embedding():
    return risorse().embedding
