"""Modelli di atto e dati dell'ente.

I modelli arrivano con i pacchetti (routers/pacchetti.py) e si modificano nell'app; qui si
consultano. I "Dati
dell'ente" sono i campi con fonte "ente" dei modelli attivi (delibere di programmazione,
luogo, sezione del TAR...): li compila l'amministratore e valgono per tutti gli atti.
La carta intestata è l'ODT (in AURA anche un DOCX, convertito in ODT al caricamento) con i segnaposto {{intestazione}}, {{preambolo}},
{{dispositivo}} e {{chiusura}}.
"""

from datetime import datetime
from http import HTTPStatus
from typing import Any, Literal

from flask import Blueprint
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import undefer

from precompilazione import chiede_dichiarante
from composizione import FORMATI_DOCUMENTI, SEGNAPOSTO_CARTA, formato_documenti, impostazioni_ente, modello_compilato
from deps import amministratore_ente, audit, autenticato, db, ente_id, impostazioni, risorse, solo_admin, utente
from schemas import Schema
from web import ErroreApi, allegato, corpo, file_caricato, nessun_contenuto, out
from common import formati
from common.documenti import DocumentiError
from common.models import Ente, ModelloAtto, TipologiaAtto
from common.modelli import campi_ente
from common.contabilita.fatture import impostazioni_ente as impostazioni_fatture
from common.contabilita.modelli import ImpostazioniFatture
from common.contratti.unita import CAMPI_CARTA
from common.odt import OdtNonValido, con_parti, estrai_segnaposto
from common.riservatezza.rilevatore import piva_valida

bp = Blueprint("modelli", __name__, url_prefix="/api/v1")

MIME_ODT = "application/vnd.oasis.opendocument.text"


class ModelloOut(Schema):
    id: str
    codice: str
    versione: int
    titolo: str
    provvedimento: str
    tipologia_atto: str
    descrizione: str | None
    attivo: bool
    pacchetto: str | None  # pacchetto standard da cui deriva
    impronta: str | None
    impronta_base: str | None
    created_at: datetime | None


async def _attivi(sessione) -> list[ModelloAtto]:
    return list(
        (
            await sessione.scalars(
                select(ModelloAtto)
                .where(ModelloAtto.ente_id == ente_id(), ModelloAtto.attivo.is_(True))
                .order_by(ModelloAtto.provvedimento, ModelloAtto.titolo)
            )
        ).all()
    )


@bp.get("/modelli")
@autenticato()
async def elenco():
    """Modelli attivi, per la scelta "Che atto vuoi redigere?"."""
    sessione = db()
    tipologie = {
        t.codice: t.descrizione for t in (await sessione.scalars(select(TipologiaAtto))).all()
    }
    return [
        {
            **ModelloOut.model_validate(m).model_dump(mode="json"),
            "tipologia_descrizione": tipologie.get(m.tipologia_atto),
            # specificità componibili nel modello (moduli di regole): servono anche nel
            # controllo per scegliere le schede da applicare a un atto
            "specificita": (m.definizione_json or {}).get("regole", []),
            # AURA: fasi, tipi di contratto e codici in cui si usa (scelta in "Nuovo atto")
            "classificazione": (m.definizione_json or {}).get("classificazione"),
            # AURA (23/12/2026): dichiarazione in cui si sceglie chi dichiara
            "dichiarante": chiede_dichiarante(m.definizione_json or {}),
        }
        for m in await _attivi(sessione)
    ]


@bp.get("/modelli/tutti")
@solo_admin
async def tutti():
    righe = await db().scalars(
        select(ModelloAtto)
        .where(ModelloAtto.ente_id == ente_id())
        .order_by(ModelloAtto.codice, ModelloAtto.versione.desc())
    )
    return out(ModelloOut, righe.all())


@bp.get("/modelli/<modello_id>/sorgente")
@solo_admin
async def sorgente(modello_id: str):
    m = await db().scalar(
        select(ModelloAtto)
        .where(ModelloAtto.id == modello_id, ModelloAtto.ente_id == ente_id())
        .options(undefer(ModelloAtto.sorgente))
    )
    if m is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Modello non trovato")
    return allegato(m.sorgente.encode(), "application/yaml", f"{m.codice}_v{m.versione}.yaml")


# --- Dati dell'ente --------------------------------------------------------------------


class DatiEnteIn(BaseModel):
    valori: dict[str, Any] | None = None  # None: non cambiano
    formato_documenti: Literal["docx", "odt", "pdf"] | None = None
    partita_iva: str | None = None  # None: non cambia; vuota: si toglie


async def _stato_ente(sessione) -> dict:
    ente = await impostazioni_ente(sessione, ente_id())
    campi = campi_ente([modello_compilato(m) for m in await _attivi(sessione)])
    return {
        "campi": list(campi.values()),
        "valori": ente.dati_json or {},
        "partita_iva": (await impostazioni_fatture(sessione, ente.id)).partita_iva,
        "carta_intestata": ente.carta_intestata_nome,
        "segnaposto_carta": list(SEGNAPOSTO_CARTA),
        "segnaposto_unita": list(CAMPI_CARTA),
        "formato_documenti": await formato_documenti(sessione, ente.id),
        "formati_documenti": list(FORMATI_DOCUMENTI),
    }


@bp.get("/ente")
@autenticato()
async def dati_ente():
    return await _stato_ente(db())


@bp.put("/ente")
@amministratore_ente
async def aggiorna_dati_ente():
    dati = corpo(DatiEnteIn)
    sessione = db()
    ente = await impostazioni_ente(sessione, ente_id())
    piva = None if dati.partita_iva is None else dati.partita_iva.upper().replace(" ", "").removeprefix("IT")
    if piva and not piva_valida(piva):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY,
                        f"La partita IVA {piva} non è valida: deve avere 11 cifre e la cifra di controllo non torna. Ricontrolla le cifre")  # fmt: skip
    if dati.valori is not None or piva is not None:
        prima = ente.dati_json or {}
        nuovi = dict(prima) if dati.valori is None else {
            k: (v.strip() if isinstance(v, str) else v)
            for k, v in dati.valori.items()
            if v not in (None, "")
        }  # fmt: skip
        nuovi.pop("partita_iva", None)
        if tieni := (prima.get("partita_iva") if piva is None else piva):
            nuovi["partita_iva"] = tieni
        ente.dati_json = nuovi
        if piva == "" and (vecchie := await sessione.get(ImpostazioniFatture, ente.id)):
            vecchie.partita_iva = None  # scritta nei termini di pagamento prima del 25/12/2026: tolta anche lì
        audit(sessione, utente(), "ente", ente.id, "DATI_AGGIORNATI", {"campi": sorted(ente.dati_json)})
    if dati.formato_documenti:
        ente.formato_documenti = dati.formato_documenti
        audit(sessione, utente(), "ente", ente.id, "FORMATO_DOCUMENTI", {"formato": dati.formato_documenti})
    await sessione.commit()
    return await _stato_ente(sessione)


@bp.post("/ente/carta-intestata")
@amministratore_ente
async def carica_carta():
    """Carta intestata (.odt, o .docx convertito in ODT) con i segnaposto delle quattro parti
    dell'atto."""
    file = file_caricato()
    limite = impostazioni().upload_max_mb * 1024 * 1024
    contenuto = file.read(limite + 1)
    if len(contenuto) > limite:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "File troppo grande")
    nome = file.filename or "carta_intestata.odt"
    estensione = ("." + nome.rsplit(".", 1)[-1].lower()) if "." in nome else ""
    if estensione not in formati.TESTI:
        raise ErroreApi(
            HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
            f"Formato non ammesso: la carta intestata è un {formati.elenco(formati.TESTI)}",
        )
    if estensione in formati.TESTI_OFFICE:
        # i segnaposto si compilano nell'ODT: il DOCX si converte una volta, al caricamento
        if formati.tipo_reale(contenuto) != estensione:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"{nome}: il contenuto non è un DOCX")
        try:
            contenuto = await risorse().documenti.converti(contenuto, nome, "odt")
        except DocumentiError as e:
            raise ErroreApi(HTTPStatus.BAD_GATEWAY, f"Conversione del DOCX in ODT non riuscita: {e}") from e
        nome = f"{nome.rsplit('.', 1)[0]}.odt"
    try:
        contenuto = con_parti(contenuto)  # la carta dell'ufficio com'è: i quattro segnaposto li aggiunge AURA
        presenti = set(estrai_segnaposto(contenuto))
    except OdtNonValido as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    mancanti = [s for s in SEGNAPOSTO_CARTA if s not in presenti]
    if mancanti:
        raise ErroreApi(
            HTTPStatus.UNPROCESSABLE_ENTITY,
            "Nella carta intestata mancano i segnaposto: "
            + ", ".join(f"{{{{{s}}}}}" for s in mancanti),
        )
    sessione = db()
    ente = await impostazioni_ente(sessione, ente_id())
    ente.carta_intestata = contenuto
    ente.carta_intestata_nome = nome
    audit(sessione, utente(), "ente", ente.id, "CARTA_INTESTATA", {"file": ente.carta_intestata_nome})
    await sessione.commit()
    return await _stato_ente(sessione), HTTPStatus.CREATED


@bp.get("/ente/carta-intestata")
@autenticato()
async def scarica_carta():
    ente = await db().scalar(
        select(Ente).where(Ente.id == ente_id()).options(undefer(Ente.carta_intestata))
    )
    if ente is None or not ente.carta_intestata:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Carta intestata non caricata")
    return allegato(ente.carta_intestata, MIME_ODT, ente.carta_intestata_nome or "carta.odt")


@bp.delete("/ente/carta-intestata")
@amministratore_ente
async def elimina_carta():
    sessione = db()
    ente = await impostazioni_ente(sessione, ente_id())
    ente.carta_intestata = None
    ente.carta_intestata_nome = None
    audit(sessione, utente(), "ente", ente.id, "CARTA_INTESTATA_RIMOSSA")
    await sessione.commit()
    return nessun_contenuto()
