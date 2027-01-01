"""BIM → Consegna as built (31/12/2026, progettazione/aura_bim_consegna.md). Tutto sotto /api/v1/bim/consegna.

- `GET|PUT /config` colonne, classi degli asset e documenti attesi dell'ente · `GET /modelli?sede_id=` le versioni as built pronte
- `GET ''?sede_id=&contratto_id=&stato=` registro delle consegne · `POST ''` · `GET|PATCH|DELETE /<id>`
- `POST /<id>/controlla` controlli preliminari ed estrazione di locali e asset dagli indici dei modelli (in un thread)
- `GET /<id>/righe?tipo=` · `GET /<id>/confronto?tipo=` con l'elenco del gestionale caricato in BIM → Codici
- `GET /<id>/archivio?cartella=` · `POST /<id>/documenti` · `PATCH|DELETE /<id>/documenti/<documento>` · `GET` per aprirlo
- `GET /<id>/tabella?tipo=&formato=` una lista · `GET /<id>/excel` i due fogli per il gestionale · `GET /<id>/cobie` · `GET /<id>/pacchetto`
- `POST /<id>/stato` consegnata, accettata, respinta, di nuovo in preparazione · `GET|POST /<id>/impianti` interventi di Manutenzione → Nuovi impianti

«Mostra» legge; esportare, scaricare e modificare chiedono «Usa», e si modificano solo le consegne dei contratti visibili all'utente (come
Procedimento). Locali e asset sono la fotografia della consegna: qui non si correggono, si correggono nel modello."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import date, datetime
from http import HTTPStatus
from pathlib import Path
from typing import Annotated, Any, Literal

from flask import Blueprint, Response, request, send_file
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, or_, select
from sqlalchemy.orm import undefer
from sqlalchemy.orm.attributes import flag_modified

from auth.gruppi import permesso, richiede_voce, verifica_voce
from common import gruppi as GR
from common import percorsi
from common import ricerca_documenti as rd
from common.bim import archivio as A
from common.bim import codici as C
from common.bim import codici_controllo as CC
from common.bim import consegna as S
from common.bim import flussi as F
from common.bim import ontologia as O
from common.bim import verifiche as V
from common.bim.avvisi import CHIUSE
from common.bim.modelli import PRONTO, BimModello, BimSegnalazione, BimVerifica, BimVersione, adesso
from common.bim.modelli_consegna import (ACCETTATA, CONSEGNATA, IN_PREPARAZIONE, RESPINTA, STATI, BimConsegna, BimConsegnaConfig,
                                         BimConsegnaDocumento)  # fmt: skip
from common.dati_ente.modelli import Contratto, Sede
from common.manutenzione import nuovi_impianti as N
from common.manutenzione.documenti import valido
from common.patrimonio import fogli
from deps import audit, db, db_dati, db_dati_ente, ente_id, richiede_ente_dati, utente
from routers import bim as B
from routers import bim_codici as BC
from routers import bim_flussi as BF
from routers import manutenzione as MN
from routers import patrimonio as P
from web import ErroreApi, allegato, allegato_foglio, corpo, nessun_contenuto

bp = Blueprint("bim_consegna", __name__, url_prefix="/api/v1/bim/consegna")

VOCE, NUOVI = "bim.consegna", "manutenzione.nuovi_impianti"
FASE = "as_built"
MAX_ESITI = 500  # righe di una lista a video
# da → a; per tornare indietro serve dire perché
PASSAGGI = {IN_PREPARAZIONE: (CONSEGNATA,), CONSEGNATA: (ACCETTATA, RESPINTA, IN_PREPARAZIONE), RESPINTA: (IN_PREPARAZIONE,), ACCETTATA: (IN_PREPARAZIONE,)}
XLSX = fogli.FORMATI["xlsx"]

for _tipo in (S.ConsegnaNonValida, C.ConfigurazioneNonValida, V.VerificaNonValida, fogli.FoglioNonValido):
    bp.register_error_handler(_tipo, lambda e: ({"detail": str(e)}, HTTPStatus.UNPROCESSABLE_ENTITY))
bp.register_error_handler(A.ErroreArchivio, B.errore_archivio)


def _voce(livello: str):
    return richiede_voce("bim", livello, scheda=lambda _kw: VOCE)


def _no(messaggio: str, stato: HTTPStatus = HTTPStatus.UNPROCESSABLE_ENTITY) -> ErroreApi:
    return ErroreApi(stato, messaggio)


Testo = Annotated[str, StringConstraints(strip_whitespace=True)]


# --- configurazione -----------------------------------------------------------------------------------------


async def _config() -> tuple[dict[str, Any], BimConsegnaConfig | None]:
    riga = await db().get(BimConsegnaConfig, ente_id())
    return S.norma(riga.dati if riga else {}), riga


async def _config_out() -> dict[str, Any]:
    config, riga = await _config()
    return {"config": config, "predefinita": S.norma({}), "versione": riga.versione if riga else 0, "salvata": riga is not None, "speciali": S.SPECIALI,
            "semplici": S.SEMPLICI, "campi": S.CAMPI, "formati_codici": bool((await CC.configurazione(db(), ente_id()))["regole"]),
            "modificabile": GR.basta(await permesso(VOCE), GR.USA)}  # fmt: skip


@bp.get("/config")
@_voce("mostra")
async def leggi_config():
    return await _config_out()


class ConfigIn(BaseModel):
    config: dict[str, Any]
    versione: int = Field(ge=0)


@bp.put("/config")
@_voce("usa")
async def salva_config():
    """Vale per le estrazioni da qui in avanti: quelle già fatte restano come sono."""
    dati = corpo(ConfigIn)
    config = S.norma(dati.config)
    riga = await db().get(BimConsegnaConfig, ente_id(), with_for_update=True)
    if (riga.versione if riga else 0) != dati.versione:
        raise _no("Un collega ha appena cambiato le colonne: ricaricare la pagina", HTTPStatus.CONFLICT)
    if riga is None:
        db().add(BimConsegnaConfig(ente_id=ente_id(), dati=config, versione=1, modificato_da=utente().username))
    else:
        riga.dati, riga.versione, riga.modificato_da = config, riga.versione + 1, utente().username
    audit(db(), utente(), "bim_consegna_config", ente_id(), "MODIFICA", {t: [c["campo"] for c in config[t]] for t in S.TIPI})
    await db().commit()
    return await _config_out()


@bp.get("/modelli")
@_voce("mostra")
async def modelli_as_built():
    """?sede_id=: i modelli della sede con la fase «as built», ognuno con le versioni pronte (dalla più recente) e la loro approvazione."""
    if (sede := request.args.get("sede_id", type=int)) is None:
        raise _no("Indicare la sede")
    righe = (await db().execute(select(BimModello, BimVersione).join(BimVersione, BimVersione.modello_id == BimModello.id).where(
        BimModello.ente_id == ente_id(), BimModello.eliminato_il.is_(None), BimModello.sede_id == sede, BimModello.fase == FASE, BimVersione.stato == PRONTO)
        .order_by(BimModello.titolo, BimVersione.numero.desc()))).all()  # fmt: skip
    stati = await F.stati(db(), ente_id(), "versione", [v.id for _, v in righe])
    altri = await db().scalar(select(func.count()).select_from(BimModello).where(
        BimModello.ente_id == ente_id(), BimModello.eliminato_il.is_(None), BimModello.sede_id == sede, BimModello.fase != FASE))  # fmt: skip
    fuori: dict[str, dict[str, Any]] = {}
    for m, v in righe:
        fuori.setdefault(m.id, {"id": m.id, "titolo": m.titolo, "disciplina": m.disciplina, "contratto_id": m.contratto_id, "versioni": []})["versioni"].append(
            {"id": v.id, "numero": v.numero, "creato_il": B._iso(v.creato_il), "approvazione": stati[v.id]})  # fmt: skip
    return {"modelli": list(fuori.values()), "altre_fasi": altri or 0}


# --- registro -------------------------------------------------------------------------------------------------


async def _permessi() -> rd.Permessi:
    return await rd.permessi(db(), db_dati_ente(), utente(), ente_id())


async def _consegna(id_: str, *, scrivi: bool = False, aperta: bool = False, estratto: bool = False) -> BimConsegna:
    """[scrivi]: solo per i contratti visibili, con la riga bloccata fino al commit; [aperta]: solo finché è in preparazione."""
    q = select(BimConsegna).where(BimConsegna.id == id_, BimConsegna.ente_id == ente_id(), BimConsegna.eliminato_il.is_(None))
    if estratto:
        q = q.options(undefer(BimConsegna.estratto))
    # bloccando si rilegge anche ciò che la sessione ha già: la versione da confrontare è quella di adesso
    x = await db().scalar(q.with_for_update().execution_options(populate_existing=True) if scrivi else q)
    if x is None:
        raise _no("Consegna non trovata", HTTPStatus.NOT_FOUND)
    if scrivi:
        await _solo_miei(x.contratto_id)
    if aperta and x.stato != IN_PREPARAZIONE:
        raise _no(f"La consegna è «{STATI[x.stato].lower()}»: per cambiarla riportarla in preparazione", HTTPStatus.CONFLICT)
    return x


async def _solo_miei(contratto_id: int) -> None:
    if not (await _permessi()).contratto_visibile(str(contratto_id)):
        raise _no("Puoi preparare solo le consegne dei tuoi contratti", HTTPStatus.FORBIDDEN)


def _stessa(x: BimConsegna, versione: int) -> None:
    if x.versione != versione:
        raise _no("La consegna è stata cambiata da un altro utente: ricaricarla", HTTPStatus.CONFLICT)


def _cambiata(x: BimConsegna) -> None:
    x.versione += 1
    x.aggiornato_il = adesso()


async def _etichette(righe: list[BimConsegna]) -> tuple[dict[int, Any], dict[int, Any]]:
    return await B._righe(Sede, {x.sede_id for x in righe}), await B._righe(Contratto, {x.contratto_id for x in righe})


def _out(x: BimConsegna, sede: Any, contratto: Any) -> dict[str, Any]:
    r = (x.controllo or {}).get("riepilogo") or {}
    punti = (x.controllo or {}).get("punti") or []
    return {**{k: B._iso(getattr(x, k)) for k in ("id", "sede_id", "contratto_id", "titolo", "note", "stato", "destinatario", "consegnata_il", "esito_il", "motivo",
                                                  "versione", "versioni", "creato_da", "creato_il", "aggiornato_il")},
            "stato_nome": STATI[x.stato], "sede": {"id": sede.id, "codice": sede.codice, "nome": sede.denominazione} if sede else None,
            "contratto": {"id": contratto.id, "codice": contratto.codice, "titolo": contratto.titolo} if contratto else None,
            "controllata_il": (x.controllo or {}).get("quando"), "locali": (r.get("locali") or {}).get("totale"), "asset": (r.get("asset") or {}).get("totale"),
            "punti": {e: sum(p["esito"] == e for p in punti) for e in (S.OK, S.PROBLEMI, S.NON_ESEGUITO)} if punti else None}  # fmt: skip


@bp.get("")
@_voce("mostra")
async def registro():
    q = select(BimConsegna).where(BimConsegna.ente_id == ente_id(), BimConsegna.eliminato_il.is_(None))
    for campo in ("sede_id", "contratto_id"):
        if (n := request.args.get(campo, type=int)) is not None:
            q = q.where(getattr(BimConsegna, campo) == n)
    if stato := request.args.get("stato"):
        q = q.where(BimConsegna.stato == stato)
    righe = list((await db().scalars(q.order_by(BimConsegna.creato_il.desc()).limit(1000))).all())
    sedi, contratti = await _etichette(righe)
    return {"consegne": [_out(x, sedi.get(x.sede_id), contratti.get(x.contratto_id)) for x in righe], "stati": STATI}


class ConsegnaIn(BaseModel):
    sede_id: B.Id
    contratto_id: B.Id
    titolo: B.Titolo
    versioni: list[str] = Field(min_length=1, max_length=B.MAX_VERSIONI)
    note: Annotated[Testo, Field(max_length=5000)] | None = None


async def _scelti(sede_id: int, versioni: list[str]) -> tuple[CC.Scelti, CC.Scelti]:
    """Le versioni della consegna e gli altri modelli della sede (per i codici doppi): solo modelli as built, una versione ciascuno."""
    scelti, altri = await CC.pronti(db(), ente_id(), sede_id, versioni)
    if sbagliati := [m.titolo for m, _ in scelti if m.fase != FASE]:
        raise _no(f"«{sbagliati[0]}» non è un modello as built: la fase si cambia in BIM → Modelli")
    return scelti, altri


@bp.post("")
@_voce("usa")
async def nuova():
    dati = corpo(ConsegnaIn)
    richiede_ente_dati()
    await B._leggi_dati(Sede, dati.sede_id, "Sede")
    await B._leggi_dati(Contratto, dati.contratto_id, "Contratto")
    await _solo_miei(dati.contratto_id)
    versioni = list(dict.fromkeys(dati.versioni))
    await _scelti(dati.sede_id, versioni)
    x = BimConsegna(id=str(uuid.uuid4()), ente_id=ente_id(), sede_id=dati.sede_id, contratto_id=dati.contratto_id, titolo=dati.titolo, note=dati.note or None,
                    versioni=versioni, stato=IN_PREPARAZIONE, versione=1, creato_da=utente().username, creato_il=adesso(), aggiornato_il=adesso(),
                    storico=[_passo(IN_PREPARAZIONE)])  # fmt: skip
    db().add(x)
    audit(db(), utente(), "bim_consegna", x.id, "CREAZIONE", {"titolo": x.titolo, "sede_id": x.sede_id, "contratto_id": x.contratto_id})
    await db().commit()
    return await _intera(x), HTTPStatus.CREATED


def _passo(stato: str, giorno: date | None = None, nota: str | None = None) -> dict[str, Any]:
    return {"quando": adesso().isoformat(), "chi": utente().username, "stato": stato, "data": giorno.isoformat() if giorno else None, "nota": nota or None}


async def _documenti(id_: str) -> list[BimConsegnaDocumento]:
    return list((await db().scalars(select(BimConsegnaDocumento).where(BimConsegnaDocumento.consegna_id == id_, BimConsegnaDocumento.eliminato_il.is_(None))
                                    .order_by(BimConsegnaDocumento.tipo, BimConsegnaDocumento.nome))).all())  # fmt: skip


async def _estratto(x: BimConsegna, serve: bool = True) -> dict[str, Any] | None:
    testo = await db().scalar(select(BimConsegna.estratto).where(BimConsegna.id == x.id))
    if not testo:
        if serve:
            raise _no("Prima «Controlla ed estrai»: i dati dei modelli non sono ancora stati letti", HTTPStatus.CONFLICT)
        return None
    return (await asyncio.to_thread(V.decomprimi, testo))[0]


def _colonne(config: dict[str, Any]) -> dict[str, Any]:
    return {k: config[k] for k in (*S.TIPI, "classi_asset")}


async def _config_di(x: BimConsegna, estratto: dict[str, Any] | None) -> dict[str, Any]:
    """Le colonne con cui sono stati letti i modelli e i documenti attesi: quelli di adesso finché è in preparazione, poi quelli del giorno della
    consegna. Così un file riscaricato fra un anno è uguale a quello consegnato, anche se l'ente ha cambiato la configurazione."""
    config, _ = await _config()
    if estratto is None:
        return config
    attesi = config["documenti"] if x.stato == IN_PREPARAZIONE else (x.controllo or {}).get("documenti_attesi", config["documenti"])
    return {**estratto["config"], "documenti": attesi}


def _nome_documento(config: dict[str, Any], tipo: str) -> str:
    return next((d["nome"] for d in config["documenti"] if d["chiave"] == tipo), "Altro documento")


async def _punto_documenti(x: BimConsegna, config: dict[str, Any], estratto: dict[str, Any] | None) -> list[dict[str, Any]]:
    """I punti del controllo con quello dei documenti rifatto adesso: gli altri fotografano il momento del controllo."""
    punti = (x.controllo or {}).get("punti") or []
    if not punti or estratto is None:
        return punti
    nuovo = S.punto_documenti(S.tipi_asset(config, estratto, await _documenti(x.id)))
    return [nuovo if p["chiave"] == "documenti" else p for p in punti]


async def _intera(x: BimConsegna) -> dict[str, Any]:
    sedi, contratti = await _etichette([x])
    estratto, documenti = await _estratto(x, serve=False), await _documenti(x.id)
    config = await _config_di(x, estratto)
    versioni = {v.id: (m, v) for m, v in (await db().execute(select(BimModello, BimVersione).join(BimVersione, BimVersione.modello_id == BimModello.id).where(
        BimVersione.id.in_(x.versioni or []), BimVersione.ente_id == ente_id()))).all()}  # fmt: skip
    mio = GR.basta(await permesso(VOCE), GR.USA) and (await _permessi()).contratto_visibile(str(x.contratto_id))
    tipi = S.tipi_asset(config, estratto, documenti) if estratto else []
    sede, contratto = sedi.get(x.sede_id), contratti.get(x.contratto_id)
    return {**_out(x, sede, contratto), "punti_controllo": await _punto_documenti(x, config, estratto),
            "colonne_cambiate": estratto is not None and x.stato == IN_PREPARAZIONE and _colonne((await _config())[0]) != estratto["config"],
            "riepilogo": (x.controllo or {}).get("riepilogo"), "controllata_da": (x.controllo or {}).get("da"), "storico": x.storico or [],
            "modelli": [{"versione": i, "titolo": versioni[i][0].titolo, "numero": versioni[i][1].numero, "disciplina": versioni[i][0].disciplina,
                         "eliminato": versioni[i][0].eliminato_il is not None} if i in versioni else {"versione": i, "titolo": "Modello non trovato", "eliminato": True}
                        for i in x.versioni or []],
            "documenti": [_documento_out(d, config) for d in documenti], "tipi": tipi, "mancanti": S.mancanti_documenti(tipi, solo_obbligatori=False),
            "tipi_documento": [{"chiave": d["chiave"], "nome": d["nome"]} for d in config["documenti"]] + [{"chiave": S.ALTRO, "nome": "Altro documento"}],
            "modificabile": mio and x.stato == IN_PREPARAZIONE, "mia": mio, "passaggi": list(PASSAGGI[x.stato]) if mio else []}  # fmt: skip


def _documento_out(d: BimConsegnaDocumento, config: dict[str, Any]) -> dict[str, Any]:
    return {**{k: B._iso(getattr(d, k)) for k in ("id", "tipo", "nome", "percorso", "dimensione", "copre", "creato_da", "creato_il")},
            "tipo_nome": _nome_documento(config, d.tipo)}  # fmt: skip


@bp.get("/<id_>")
@_voce("mostra")
async def leggi(id_: str):
    return await _intera(await _consegna(id_))


class ConsegnaModifica(BaseModel):
    versione: int
    titolo: B.Titolo | None = None
    note: Annotated[Testo, Field(max_length=5000)] | None = None
    versioni: list[str] | None = Field(default=None, min_length=1, max_length=B.MAX_VERSIONI)


@bp.patch("/<id_>")
@_voce("usa")
async def modifica(id_: str):
    """Cambiando le versioni dei modelli il controllo e gli elenchi estratti non valgono più: si rifanno."""
    x = await _consegna(id_, scrivi=True, aperta=True)
    dati = corpo(ConsegnaModifica)
    _stessa(x, dati.versione)
    if dati.titolo:
        x.titolo = dati.titolo
    if "note" in dati.model_fields_set:
        x.note = dati.note or None
    if dati.versioni is not None and (nuove := list(dict.fromkeys(dati.versioni))) != x.versioni:
        await _scelti(x.sede_id, nuove)
        x.versioni, x.controllo, x.estratto = nuove, None, None
    _cambiata(x)
    audit(db(), utente(), "bim_consegna", x.id, "MODIFICA", {"campi": sorted(dati.model_fields_set - {"versione"})})
    await db().commit()
    return await _intera(x)


@bp.delete("/<id_>")
@_voce("usa")
async def elimina(id_: str):
    """Solo in preparazione: una consegna già passata al gestore resta nel registro."""
    x = await _consegna(id_, scrivi=True, aperta=True)
    if any(p["stato"] == CONSEGNATA for p in x.storico or []):
        raise _no("La consegna è già stata al gestore: resta nel registro", HTTPStatus.CONFLICT)
    x.eliminato_il = adesso()
    audit(db(), utente(), "bim_consegna", x.id, "ELIMINAZIONE", {"titolo": x.titolo})
    await db().commit()
    return nessun_contenuto()


# --- controllo ed estrazione ------------------------------------------------------------------------------------


class SoloVersione(BaseModel):
    versione: int


async def _punti_ids(titoli: dict[str, str]) -> dict[str, Any]:
    """L'ultima verifica finita di ogni IDS su ogni versione della consegna."""
    ultime: dict[tuple[str, str], BimVerifica] = {}
    for v in (await db().scalars(select(BimVerifica).where(BimVerifica.ente_id == ente_id(), BimVerifica.tipo == "ids", BimVerifica.stato == PRONTO, BimVerifica.eliminato_il.is_(None))
                                 .order_by(BimVerifica.finita_il.desc(), BimVerifica.creato_il.desc()).limit(1000))).all():  # fmt: skip
        quale = str((v.parametri or {}).get("ids") or (v.riepilogo or {}).get("titolo") or v.titolo)
        for i in set(v.versioni or []) & titoli.keys():
            ultime.setdefault((i, quale), v)
    coperte = {i for i, _ in ultime}
    fatte = {v.id: v for v in ultime.values()}
    return S.punto_ids([(v.titolo, v.riepilogo or {}, f"{(v.finita_il or v.creato_il):%d/%m/%Y}") for v in fatte.values()]
                       + [(t, None, None) for i, t in titoli.items() if i not in coperte])  # fmt: skip


async def _punto_segnalazioni(x: BimConsegna) -> dict[str, Any]:
    righe = (await db().scalars(select(BimSegnalazione).where(
        BimSegnalazione.ente_id == ente_id(), BimSegnalazione.eliminato_il.is_(None), func.lower(BimSegnalazione.stato).not_in(CHIUSE),
        or_(BimSegnalazione.sede_id == x.sede_id, BimSegnalazione.contratto_id == x.contratto_id)).order_by(BimSegnalazione.numero))).all()  # fmt: skip
    if righe:
        return S.punto("segnalazioni", S.PROBLEMI, S._n(len(righe), "segnalazione ancora aperta", "segnalazioni ancora aperte"),
                       (f"n. {s.numero}: {s.titolo} ({s.stato})" for s in righe))  # fmt: skip
    return S.punto("segnalazioni", S.OK, "Nessuna segnalazione aperta sulla sede o sul contratto")


@bp.post("/<id_>/controlla")
@_voce("usa")
async def controlla(id_: str):
    """I controlli non fermano la consegna: dicono punto per punto che cosa è a posto, che cosa no e che cosa non si è potuto controllare."""
    x = await _consegna(id_, scrivi=True, aperta=True)
    _stessa(x, corpo(SoloVersione).versione)
    versione, sede_id = x.versione, x.sede_id
    scelti, altri = await _scelti(sede_id, x.versioni)
    config, _ = await _config()
    codici, categorie = await CC.configurazione(db(), ente_id()), await CC.categorie(db(), ente_id())
    onto = await O.carica(db(), ente_id())
    sede = await B._leggi_dati(Sede, sede_id, "Sede")
    codice_sede = sede.codice
    titoli = {v.id: f"{m.titolo} (v{v.numero})" for m, v in scelti}
    schemi = {v.id: v.schema_ifc for _, v in scelti}
    stati = await F.stati(db(), ente_id(), "versione", titoli)
    p_ids, p_segnalazioni = await _punti_ids(titoli), await _punto_segnalazioni(x)
    base = await B._base()
    obbligatorie = any(p.obbligatoria for c in onto.classi.values() for p in c.proprieta)

    def lavora() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        if codici["regole"]:
            r, esiti = C.controlla(codici, categorie, BC._da_leggere(base, scelti), BC._da_leggere(base, altri), codice_sede)
            p_codici = S.punto_codici(r, esiti, codice_sede)
        else:
            p_codici = S.punto("codici", S.NON_ESEGUITO, "I formati dei codici non sono configurati: BIM → Verifica progetto → Codici → Formati")
        if obbligatorie:
            p_onto = S.punto_ontologia([(titoli[m.versione], O.controlla({"schema": schemi[m.versione], "elementi": (e for _, e in m.elementi)}, onto))
                                        for m in BC._da_leggere(base, scelti)])  # fmt: skip
        else:
            p_onto = S.punto("ontologia", S.NON_ESEGUITO, "L'ontologia dell'ente non ha proprietà obbligatorie: BIM → Configurazione → Ontologia")
        return p_codici, p_onto, {**S.estrai(config, codici, BC._da_leggere(base, scelti)), "config": _colonne(config)}

    p_codici, p_onto, estratto = await BC._calcola(lavora)  # chiude la transazione: la riga non resta bloccata durante la lettura
    compresso = await asyncio.to_thread(V.comprimi, [estratto])

    x = await _consegna(id_, scrivi=True, aperta=True)
    _stessa(x, versione)
    non_approvate = [t for i, t in titoli.items() if stati[i] != F.APPROVATA]
    p_approvazione = (S.punto("approvazione", S.PROBLEMI, S._n(len(non_approvate), "versione non approvata", "versioni non approvate"), non_approvate)
                      if non_approvate else S.punto("approvazione", S.OK, "Tutte le versioni sono approvate"))  # fmt: skip
    tipi = S.tipi_asset(config, estratto, await _documenti(x.id))
    x.controllo = {"quando": adesso().isoformat(), "da": utente().username, "riepilogo": estratto["riepilogo"],
                   "punti": [p_codici, p_onto, p_ids, p_segnalazioni, p_approvazione, S.punto_dati(estratto["riepilogo"]), S.punto_documenti(tipi)]}  # fmt: skip
    x.estratto = compresso
    _cambiata(x)
    audit(db(), utente(), "bim_consegna", x.id, "CONTROLLO", {"punti": {p["chiave"]: p["esito"] for p in x.controllo["punti"]},
                                                              **{t: estratto["riepilogo"][t]["totale"] for t in S.TIPI}})  # fmt: skip
    await db().commit()
    return await _intera(x)


def _tipo() -> str:
    if (t := request.args.get("tipo")) not in S.TIPI:
        raise _no("Il tipo è locali o asset")
    return t


@bp.get("/<id_>/righe")
@_voce("mostra")
async def righe(id_: str):
    """?tipo=locali|asset&q=&senza=<campo>: le righe estratte, al più MAX_ESITI a video (tutte si scaricano)."""
    x = await _consegna(id_)
    tipo, estratto = _tipo(), await _estratto(x)
    config = await _config_di(x, estratto)
    q, senza = (request.args.get("q") or "").strip().casefold(), request.args.get("senza")
    scelte = [r for r in estratto[tipo] if (not senza or r["valori"].get(senza) in (None, "")) and (not q or any(q in str(v).casefold() for v in r["valori"].values()))]
    return {"colonne": [{k: c[k] for k in ("campo", "titolo", "obbligatorio")} for c in config[tipo]], "totale": len(scelte),
            "righe": [{"guid": r["guid"], "versione": r["versione"], "classe": r["classe"], "valori": r["valori"]} for r in scelte[:MAX_ESITI]]}  # fmt: skip


# --- confronto con l'elenco del gestionale ------------------------------------------------------------------------


async def _confronta(x: BimConsegna, tipo: str) -> dict[str, Any]:
    """Il confronto di BIM → Codici sulle versioni della consegna; [ErroreApi] 409 se manca l'elenco o la regola dei codici."""
    codici, categorie = await BC._config_usabile(), await BC._categorie()
    elenco = await BC._elenco(tipo, righe=True)
    if elenco is None:
        raise _no(f"Manca l'elenco {'dei locali' if tipo == 'locali' else 'degli asset'} esportato dal gestionale: si carica in BIM → Verifica progetto → Codici → Confronto",
                  HTTPStatus.CONFLICT)  # fmt: skip
    sede = await B._leggi_dati(Sede, x.sede_id, "Sede")
    codice_sede, testo, associazione, vista = sede.codice, elenco.righe, elenco.associazione, BC._elenco_out(elenco)
    scelti, _ = await _scelti(x.sede_id, x.versioni)
    base = await B._base()
    r = await BC._calcola(lambda: C.confronta(codici, categorie, tipo, BC._da_leggere(base, scelti), V.decomprimi(testo), associazione, codice_sede))
    return {**r, "elenco": vista}


@bp.get("/<id_>/confronto")
@_voce("mostra")
async def confronto(id_: str):
    x = await _consegna(id_)
    r = await _confronta(x, _tipo())
    conti = r["riepilogo"]
    return {"nuovi": conti["solo_modello"], "presenti": conti["uguali"], "diversi": conti["diversi"], "solo_gestionale": conti["solo_gestionale"], "note": r["note"], "elenco": r["elenco"],
            "righe": [{**{k: y[k] for k in ("codice", "descrizione", "piano", "differenze")}, "esito": S.ESITI[y["esito"]]} for y in r["righe"]]}  # fmt: skip


# --- documenti --------------------------------------------------------------------------------------------------


async def _cartelle(x: BimConsegna) -> list[dict[str, str]]:
    """Sulla stessa sede ci sono modelli di contratti di altri: le loro cartelle non si propongono."""
    return await BF._cartelle_ammesse(x, (await _permessi()).contratto_visibile)


@bp.get("/<id_>/archivio")
@_voce("usa")
async def sfoglia(id_: str):
    """Come GET /bim/segnalazioni/<id>/archivio: solo le cartelle della sede e dei contratti visibili all'utente, per chi prepara la consegna."""
    x = await _consegna(id_)
    await _solo_miei(x.contratto_id)
    richiede_ente_dati()
    ammesse = await _cartelle(x)
    if not (cartella := request.args.get("cartella", "").strip("/")):
        return {"cartella": "", "cartelle": ammesse, "file": [], "troncato": False}
    radice = percorsi.radice()
    relativa = (await asyncio.to_thread(A.dentro, radice, cartella)).relative_to(radice.resolve()).as_posix()
    if not BF._ammesso(relativa, ammesse):
        raise _no("Si possono scegliere solo i file della sede o del contratto della consegna", HTTPStatus.FORBIDDEN)
    return {**await asyncio.to_thread(A.naviga, radice, relativa, tuple(B.ALLEGATI)), "inizio": next(c for c in ammesse if BF._ammesso(relativa, [c]))}


class DocumentiIn(BaseModel):
    percorsi: list[Annotated[str, Field(min_length=1, max_length=1000)]] = Field(min_length=1, max_length=100)
    tipo: str = Field(max_length=40)
    copre: dict[str, Any]


def _controlla_tipo(config: dict[str, Any], tipo: str) -> None:
    if tipo != S.ALTRO and tipo not in {d["chiave"] for d in config["documenti"]}:
        raise _no("Il tipo di documento non è fra quelli attesi")


@bp.post("/<id_>/documenti")
@_voce("usa")
async def collega_documenti(id_: str):
    """I file restano dove sono: la consegna tiene il collegamento."""
    x = await _consegna(id_, scrivi=True, aperta=True)
    dati = corpo(DocumentiIn)
    richiede_ente_dati()
    config, _ = await _config()
    _controlla_tipo(config, dati.tipo)
    copre = S.norma_copertura(dati.copre, await _estratto(x, serve=dati.copre.get("modo") != "tutto"))
    ammesse, radice = await _cartelle(x), percorsi.radice()
    gia = {(d.percorso, d.tipo) for d in await _documenti(x.id)}
    for p in dict.fromkeys(dati.percorsi):
        file = await asyncio.to_thread(A.dentro, radice, p)
        relativo = file.relative_to(radice.resolve()).as_posix()
        if not BF._ammesso(relativo, ammesse):
            raise _no("Si possono scegliere solo i file della sede o del contratto della consegna", HTTPStatus.FORBIDDEN)
        if file.suffix.lower() not in B.ALLEGATI or not await asyncio.to_thread(file.is_file):
            raise _no(f"«{file.name}» non è nell'archivio, o è di un tipo che non si può collegare", HTTPStatus.NOT_FOUND)
        if (relativo, dati.tipo) in gia:
            raise _no(f"«{file.name}» è già nella consegna con questo tipo: cambiare a che cosa si riferisce", HTTPStatus.CONFLICT)
        db().add(BimConsegnaDocumento(id=str(uuid.uuid4()), consegna_id=x.id, tipo=dati.tipo, nome=file.name[-255:], percorso=relativo,
                                      dimensione=(await asyncio.to_thread(file.stat)).st_size, copre=copre, creato_da=utente().username, creato_il=adesso()))  # fmt: skip
    _cambiata(x)
    audit(db(), utente(), "bim_consegna", x.id, "DOCUMENTI", {"tipo": dati.tipo, "percorsi": dati.percorsi[:20], "quanti": len(dati.percorsi)})
    await db().commit()
    return await _intera(x), HTTPStatus.CREATED


async def _documento(x: BimConsegna, documento: str) -> BimConsegnaDocumento:
    d = await db().get(BimConsegnaDocumento, documento)
    if d is None or d.consegna_id != x.id or d.eliminato_il is not None:
        raise _no("Documento non trovato", HTTPStatus.NOT_FOUND)
    return d


class DocumentoModifica(BaseModel):
    tipo: str = Field(max_length=40)
    copre: dict[str, Any]


@bp.patch("/<id_>/documenti/<documento>")
@_voce("usa")
async def modifica_documento(id_: str, documento: str):
    x = await _consegna(id_, scrivi=True, aperta=True)
    d = await _documento(x, documento)
    dati = corpo(DocumentoModifica)
    _controlla_tipo((await _config())[0], dati.tipo)
    d.copre, d.tipo = S.norma_copertura(dati.copre, await _estratto(x, serve=dati.copre.get("modo") != "tutto")), dati.tipo
    _cambiata(x)
    audit(db(), utente(), "bim_consegna", x.id, "DOCUMENTO", {"nome": d.nome, "tipo": d.tipo, "modo": d.copre["modo"]})
    await db().commit()
    return await _intera(x)


@bp.delete("/<id_>/documenti/<documento>")
@_voce("usa")
async def togli_documento(id_: str, documento: str):
    """Toglie il collegamento; il file resta nell'archivio."""
    x = await _consegna(id_, scrivi=True, aperta=True)
    d = await _documento(x, documento)
    d.eliminato_il = adesso()
    _cambiata(x)
    audit(db(), utente(), "bim_consegna", x.id, "DOCUMENTO_TOLTO", {"nome": d.nome})
    await db().commit()
    return await _intera(x)


@bp.get("/<id_>/documenti/<documento>")
@_voce("usa")
async def apri_documento(id_: str, documento: str):
    d = await _documento(await _consegna(id_), documento)
    richiede_ente_dati()
    p = await asyncio.to_thread(A.dentro, percorsi.radice(), d.percorso)
    if not await asyncio.to_thread(p.is_file):
        raise _no("Il file non è più nell'archivio: è stato spostato o eliminato", HTTPStatus.NOT_FOUND)
    mime = B.ALLEGATI.get(p.suffix.lower(), "application/octet-stream")
    r = send_file(p, mimetype=mime, as_attachment=mime not in B.IN_LINEA, download_name=d.nome, conditional=True)
    r.headers["Cache-Control"], r.headers["X-Content-Type-Options"] = "private, max-age=0, must-revalidate", "nosniff"
    return r


# --- uscite -------------------------------------------------------------------------------------------------------


async def _dati_sede(x: BimConsegna) -> tuple[dict[str, Any], str]:
    sedi, contratti = await _etichette([x])
    s, c = sedi.get(x.sede_id), contratti.get(x.contratto_id)
    indirizzo = " ".join(y for y in (s.indirizzo, s.localita) if y) if s else None
    return ({"codice": s.codice if s else str(x.sede_id), "nome": s.denominazione if s else None, "indirizzo": indirizzo or None},
            " ".join(y for y in (c.codice, c.titolo) if y) if c else str(x.contratto_id))  # fmt: skip


def _nome(cosa: str, sede: dict[str, Any]) -> str:
    return "".join(ch if ch.isascii() and (ch.isalnum() or ch in "-_") else "_" for ch in f"{cosa}_{sede['codice']}_{date.today():%Y%m%d}")


@bp.get("/<id_>/tabella")
@_voce("usa")
async def scarica_tabella(id_: str):
    """?tipo=&formato=xlsx|ods|csv: tutte le righe di una lista, con le colonne che vanno nel foglio."""
    x = await _consegna(id_)
    tipo, estratto = _tipo(), await _estratto(x)
    config = await _config_di(x, estratto)
    titoli, dati = S.tabella(config, tipo, estratto[tipo])
    sede, _ = await _dati_sede(x)
    return allegato_foglio(titoli, dati, _nome(tipo, sede), None, tipo.capitalize())


@bp.get("/<id_>/excel")
@_voce("usa")
async def scarica_excel(id_: str):
    """Il file per il gestionale: due fogli. ?righe=tutte | nuovi | nuovi_diversi, secondo l'elenco del gestionale già caricato."""
    x = await _consegna(id_)
    quali, estratto = request.args.get("righe") or "tutte", await _estratto(x)
    config = await _config_di(x, estratto)
    sede, _ = await _dati_sede(x)
    tiene = lambda _t, _r: True  # noqa: E731
    if quali != "tutte":
        if quali not in ("nuovi", "nuovi_diversi"):
            raise _no("righe: tutte, nuovi o nuovi_diversi")
        ammessi = {"nuovo"} if quali == "nuovi" else {"nuovo", "diverso"}
        stati = {t: S.stati_gestionale(await _confronta(x, t)) for t in S.TIPI if estratto[t]}
        # senza codice non si può confrontare: la riga resta, è fra quelle da completare
        tiene = lambda t, r: stati[t].get(C.normale(r["valori"].get("codice")), "nuovo") in ammessi  # noqa: E731
    contenuto = await asyncio.to_thread(S.foglio_gestionale, config, estratto, tiene)
    audit(db(), utente(), "bim_consegna", x.id, "ESPORTAZIONE", {"che_cosa": "gestionale", "righe": quali})
    await db().commit()
    return allegato(contenuto, XLSX, f"{_nome('gestionale', sede)}.xlsx")


async def _cobie(x: BimConsegna, config: dict[str, Any], estratto: dict[str, Any]) -> bytes:
    sede, contratto = await _dati_sede(x)
    righe = await _documenti(x.id)
    posti = S.posti_documenti(righe, lambda t: _nome_documento(config, t))
    documenti = [{"nome": posti[d.id][1], "tipo_nome": _nome_documento(config, d.tipo), "copre": d.copre, "cartella": posti[d.id][0]} for d in righe]
    chi, quando = x.creato_da or utente().username, datetime.fromisoformat((x.controllo or {}).get("quando") or adesso().isoformat())
    return await asyncio.to_thread(S.cobie, estratto, documenti, chi, quando, sede, contratto)


@bp.get("/<id_>/cobie")
@_voce("usa")
async def scarica_cobie(id_: str):
    x = await _consegna(id_)
    estratto = await _estratto(x)
    config = await _config_di(x, estratto)
    contenuto = await _cobie(x, config, estratto)
    sede, _ = await _dati_sede(x)
    audit(db(), utente(), "bim_consegna", x.id, "ESPORTAZIONE", {"che_cosa": "COBie"})
    await db().commit()
    return allegato(contenuto, XLSX, f"{_nome('COBie', sede)}.xlsx")


@bp.get("/<id_>/pacchetto")
@_voce("usa")
async def scarica_pacchetto(id_: str):
    """Zip con IFC, elenchi, documenti e indice, composto mentre si scarica: i modelli possono pesare gigabyte."""
    x = await _consegna(id_)
    estratto = await _estratto(x)
    config = await _config_di(x, estratto)
    richiede_ente_dati()
    base, radice = await B._base(), percorsi.radice()
    sede, _ = await _dati_sede(x)
    versioni = (await db().execute(select(BimModello, BimVersione).join(BimVersione, BimVersione.modello_id == BimModello.id).where(
        BimVersione.id.in_(x.versioni), BimVersione.ente_id == ente_id()).order_by(BimModello.titolo))).all()  # fmt: skip
    documenti = await _documenti(x.id)
    posti = S.posti_documenti(documenti, lambda t: _nome_documento(config, t))

    def percorsi_file() -> list[dict[str, Any]]:
        file = [{"nome": f"IFC/{S.nome_file(f'{m.titolo}_v{v.numero:02d}.ifc')}", "che_cosa": f"Modello as built «{m.titolo}», versione {v.numero}",
                 "origine": A.dentro(base, f"{v.cartella}/{A.ORIGINALE}")} for m, v in versioni]  # fmt: skip
        for d in documenti:
            try:
                origine = A.dentro(radice, d.percorso)
            except A.ErroreArchivio:
                origine = Path("/nessuno") / d.id  # fuori dall'archivio: nell'indice risulta mancante
            file.append({"nome": "/".join(posti[d.id]), "che_cosa": _nome_documento(config, d.tipo), "origine": origine})
        return file

    file = await asyncio.to_thread(percorsi_file)
    punti, mancanti = await _punto_documenti(x, config, estratto), S.mancanti_documenti(S.tipi_asset(config, estratto, documenti), solo_obbligatori=False)
    pronti = [("Dati/locali_e_asset.xlsx", "Elenchi per il gestionale tecnico", await asyncio.to_thread(S.foglio_gestionale, config, estratto)),
              ("Dati/COBie.xlsx", "Elenchi secondo la struttura COBie", await _cobie(x, config, estratto)),
              ("Dati/consegna.json", "Riepilogo della consegna", json.dumps({
                  "titolo": x.titolo, "sede": sede["codice"], "stato": x.stato, "controllo": {**(x.controllo or {}), "punti": punti}}, ensure_ascii=False, indent=2).encode())]  # fmt: skip
    audit(db(), utente(), "bim_consegna", x.id, "ESPORTAZIONE", {"che_cosa": "pacchetto", "modelli": len(versioni), "documenti": len(documenti)})
    await B._libera()
    return Response(S.scrivi_pacchetto(file, pronti, punti, mancanti), mimetype="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{_nome("consegna", sede)}.zip"', "Cache-Control": "no-store"})  # fmt: skip


# --- stato ----------------------------------------------------------------------------------------------------------


class StatoIn(BaseModel):
    versione: int
    stato: Literal[tuple(STATI)]
    data: date | None = None
    destinatario: Annotated[Testo, Field(max_length=255)] | None = None
    nota: Annotated[Testo, Field(max_length=5000)] | None = None
    confermo_problemi: bool = False


@bp.post("/<id_>/stato")
@_voce("usa")
async def cambia_stato(id_: str):
    """Consegnare con punti da vedere o non eseguiti si può, ma va confermato: restano scritti nel registro."""
    x = await _consegna(id_, scrivi=True)
    dati = corpo(StatoIn)
    _stessa(x, dati.versione)
    if dati.stato not in PASSAGGI[x.stato]:
        raise _no(f"Da «{STATI[x.stato]}» non si passa a «{STATI[dati.stato]}»", HTTPStatus.CONFLICT)
    giorno = dati.data or date.today()
    if giorno > date.today():
        raise _no("La data è nel futuro")
    if dati.stato == CONSEGNATA:
        estratto = await _estratto(x)
        config = await _config_di(x, estratto)
        punti = await _punto_documenti(x, config, estratto)
        if (aperti := [p for p in punti if p["esito"] != S.OK]) and not dati.confermo_problemi:
            raise _no("Restano punti da vedere: " + "; ".join(f"{p['nome']} – {p['sintesi']}" for p in aperti) + ". Confermare per consegnare lo stesso.", HTTPStatus.CONFLICT)
        x.controllo = {**x.controllo, "punti": punti, "documenti_attesi": config["documenti"]}
        x.consegnata_il, x.destinatario, x.esito_il, x.motivo = giorno, dati.destinatario or None, None, None
    elif dati.stato == IN_PREPARAZIONE:
        if not dati.nota:
            raise _no("Scrivere perché la consegna torna in preparazione")
        x.esito_il = None
    else:
        if x.consegnata_il and giorno < x.consegnata_il:
            raise _no("L'esito non può venire prima della consegna")
        if dati.stato == RESPINTA and not dati.nota:
            raise _no("Scrivere il motivo per cui il gestore l'ha respinta")
        x.esito_il, x.motivo = giorno, dati.nota if dati.stato == RESPINTA else None
    x.stato, x.storico = dati.stato, [*(x.storico or []), _passo(dati.stato, giorno, dati.nota)]
    _cambiata(x)
    audit(db(), utente(), "bim_consegna", x.id, "STATO", {"stato": dati.stato, "data": giorno.isoformat(), "nota": dati.nota})
    await db().commit()
    return await _intera(x)


# --- impianti che aprono adempimenti --------------------------------------------------------------------------------


async def _proposte(x: BimConsegna) -> list[dict[str, Any]]:
    """Gli impianti riconosciuti nei modelli, con gli adempimenti che aprirebbero e l'intervento che c'è già (dalla consegna o con lo stesso codice)."""
    elenco = S.impianti_nuovi(await _estratto(x))
    dbn = db_dati_ente()
    presenti = list((await dbn.scalars(select(N.NuovoImpianto).where(valido(N.NuovoImpianto), N.NuovoImpianto.sede_id == x.sede_id))).all()) if dbn is not None else []
    per_id, per_codice = {r.id: r for r in presenti}, {C.normale(r.codice_impianto): r.id for r in presenti if r.codice_impianto}
    aperti = {i["chiave"]: i["id"] for i in x.impianti or [] if i["id"] in per_id}
    for i in elenco:
        i["tipo_nome"] = N.TIPI[i["tipo"]]
        i["intervento"] = aperti.get(i["chiave"]) or (per_codice.get(C.normale(i["codice_impianto"])) if i["codice_impianto"] else None)
        i["adempimenti"] = [{k: B._iso(a[k]) for k in ("regola", "che_cosa", "quando", "norma", "valutare")} for a in N.proposta({"tipo": i["tipo"], "operazione": "installato"})]
    return elenco


@bp.get("/<id_>/impianti")
@_voce("mostra")
async def impianti(id_: str):
    x = await _consegna(id_)
    richiede_ente_dati()
    vede = await permesso(NUOVI)
    if not GR.basta(vede, GR.MOSTRA):
        raise _no("Gli adempimenti stanno in Manutenzione → Nuovi impianti: il tuo gruppo non li vede", HTTPStatus.CONFLICT)
    return {"impianti": await _proposte(x), "nota": S.IMPIANTI_NOTA, "puo_aprire": GR.basta(vede, GR.USA) and (await _permessi()).contratto_visibile(str(x.contratto_id))}


class ImpiantoScelto(BaseModel):
    chiave: str = Field(max_length=100)
    descrizione: Annotated[Testo, Field(max_length=255)] | None = None
    potenza_kw: float | None = Field(default=None, ge=0, le=10_000_000, allow_inf_nan=False)


class ImpiantiIn(BaseModel):
    versione: int
    scelti: list[ImpiantoScelto] = Field(min_length=1, max_length=200)
    data_fine_lavori: date | None = None
    data_esercizio: date | None = None
    data_conformita: date | None = None


@bp.post("/<id_>/impianti")
@_voce("usa")
async def apri_impianti(id_: str):
    """Apre in Manutenzione → Nuovi impianti gli interventi scelti, con i loro adempimenti: solo quelli che l'utente conferma, tutti o nessuno."""
    x = await _consegna(id_, scrivi=True)
    await verifica_voce(NUOVI, GR.USA)
    dati = corpo(ImpiantiIn)
    _stessa(x, dati.versione)
    richiede_ente_dati()
    proposte = {i["chiave"]: i for i in await _proposte(x)}
    date_ = {k: v.isoformat() for k in ("data_fine_lavori", "data_esercizio", "data_conformita") if (v := getattr(dati, k))}
    creati = []
    for s in {s.chiave: s for s in dati.scelti}.values():
        i = proposte.get(s.chiave)
        if i is None:
            raise _no("Un impianto scelto non è più nella consegna: ricaricare")
        if i["intervento"]:
            raise _no(f"«{i['descrizione'] or i['tipo_nome']}» è già in Manutenzione → Nuovi impianti", HTTPStatus.CONFLICT)
        id_intervento = await MN.crea_intervento({
            "tipo": i["tipo"], "operazione": "installato", "sede_id": x.sede_id, "contratto_id": x.contratto_id, "descrizione": s.descrizione or i["descrizione"],
            "ubicazione": i["ubicazione"], "codice_impianto": i["codice_impianto"], **date_, **({"potenza_kw": s.potenza_kw} if s.potenza_kw is not None else {})})  # fmt: skip
        creati.append({"chiave": s.chiave, "id": id_intervento})
    x.impianti = [*[y for y in x.impianti or [] if y["chiave"] not in {c["chiave"] for c in creati}], *creati]
    flag_modified(x, "impianti")
    _cambiata(x)
    audit(db(), utente(), "bim_consegna", x.id, "NUOVI_IMPIANTI", {"creati": [c["id"] for c in creati]})
    await P._commit(db_dati(), db())
    return {"creati": len(creati), "impianti": await _proposte(x), "versione": x.versione}, HTTPStatus.CREATED
