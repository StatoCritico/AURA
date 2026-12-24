"""Modulo Redazione: bozze personali di atti, compilate secondo un modello a 4 fasi.

Chi vede quali bozze lo decide l'ambito di "I miei atti" (common/atti_aura.ambito_atti, AURA):
Admin e Amministrativi tutte quelle dell'ente, un RUP quelle dei contratti di cui è RUP oggi (se
il RUP cambia, le vede il nuovo e non più il vecchio) più le proprie senza contratto, gli altri
solo le proprie (come in atti-pa); le aprono e le modificano allo stesso modo. Chi elimina:
common/atti_aura.puo_eliminare, per fase secondo la colonna «Gestione» (Admin tutto; Amministrativi
le fasi «Amministrativi» e «Mista»; RUP i suoi nelle fasi «RUP» e «Mista»; gli altri le proprie). La bozza conserva le risposte alle domande, i
valori dei campi e le personalizzazioni (capoversi facoltativi tolti o aggiunti, testi
riscritti); il testo dell'atto è composto dal modello a ogni salvataggio.
"""

import asyncio
import logging
from datetime import date, datetime, timedelta
from http import HTTPStatus
from pathlib import Path
from typing import Any, Literal

from common import atti_aura as aa
from common import foglio
from common.contratti import precompilazione as regole
from common.dati_personali import DatiPersonaliNonDisponibili, StatoDatiPersonali
from common.documenti import DocumentiError
from common.llm import LlmError, espandi_appunti
from common.models import AuditLog, Bozza, Fase, ModelloAtto, Ruolo, User
from common.normattiva import Urn
from common.normattiva.citazioni import citazione_riferimento
from common.odt import segnaposto_non_compilati
from common.verifica import verifica_riferimenti
from flask import Blueprint
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, func, select

import ambito_bozze as ab
import precompilazione as pre
from composizione import (
    aggiorna_bozza,
    carta_intestata,
    data_riferimento,
    documento_odt,
    struttura_atto,
    documento_odt_con_omissis,
    valuta,
)
from deps import audit, db, db_nocobase_ente, ente_id, impostazioni, redattore, risorse, utente
from routers.atti import (
    CartellaLibera,
    contratti_nocobase,
    contratto_nocobase,
    destinazione,
    ordine_dell_atto,
)
from routers.versioni import documento_cancellato, registra_documento  # R2: cronologia delle versioni
from common.versioni import impronta  # R2
from web import ErroreApi, allegato, corpo, nessun_contenuto, parametri

from auth.gruppi import con_voce, controlla_voce  # «Mostra» = sola consultazione

log = logging.getLogger("atti.bozze")

bp = Blueprint("bozze", __name__, url_prefix="/api/v1/bozze")
# AURA: oltre al ruolo, «Usa» sulla scheda Atti → I miei atti per creare, salvare, eliminare,
# archiviare, espandere con l'IA e scaricare il documento; le letture come prima
redattore_atti = con_voce(redattore, "atti.miei_atti")


class RiferimentoBozza(BaseModel):
    urn_atto: str
    articolo: str
    comma: str | None = None
    lettera: str | None = None
    citazione: str | None = None


class Personalizzazioni(BaseModel):
    esclusi: list[str] = []
    inclusi: list[str] = []
    testi: dict[str, str] = {}


class BozzaNuova(BaseModel):
    """AURA: l'atto nasce per un contratto (contratto_id) o libero (cartella scelta tra i
    percorsi dell'archivio), con la fase e il codice dei contratti (predefinito: quello
    vigente alla data dell'atto, o oggi)."""

    modello_id: str
    contratto_id: str | None = None
    # AURA (19/12/2026): ordine di lavoro dell'atto contabile (OdL con contabilità propria)
    ordine_id: str | None = None
    fase_id: str | None = None
    codice_id: str | None = None
    data_atto: date | None = None
    cartella: CartellaLibera | None = None
    # AURA (23/12/2026): chi dichiara, nelle dichiarazioni di conflitto di interessi (es. «RUP-DEC»)
    dichiarante: str | None = None


class Collocazione(BaseModel):
    """Contratto, fase, codice e cartella di un atto esistente (sostituiti per intero)."""

    contratto_id: str | None = None
    ordine_id: str | None = None
    fase_id: str | None = None
    codice_id: str | None = None
    cartella: CartellaLibera | None = None


class BozzaModifica(BaseModel):
    """Le chiavi presenti sostituiscono per intero quelle salvate."""

    risposte: dict[str, Any] | None = None
    valori: dict[str, Any] | None = None
    personalizzazioni: Personalizzazioni | None = None
    riferimenti: list[RiferimentoBozza] | None = None


class FiltroBozze(BaseModel):
    q: str | None = None
    # AURA: id del contratto, "libero" per gli atti senza contratto
    contratto_id: str | None = None
    # AURA: e-mail del RUP dei contratti; vuoto o "tutti" = tutti. Per un RUP il server lo
    # ignora e usa sempre il suo (ambito_atti)
    rup: str | None = None


def _sintesi(b: Bozza, ctx: dict | None = None) -> dict:
    """ctx: fasi {id: Fase}, contratti {id: dict}, codici {id: dict} per le etichette."""
    ctx = ctx or {}
    fase = ctx.get("fasi", {}).get(b.fase_id) if b.fase_id else None
    contratto = ctx.get("contratti", {}).get(b.contratto_id) if b.contratto_id else None
    codice = ctx.get("codici", {}).get(b.codice_id) if b.codice_id else None
    ordine = ctx.get("ordini", {}).get(b.ordine_id) if b.ordine_id else None
    return {
        "contratto_id": b.contratto_id,
        "contratto": contratto and contratto["etichetta"],
        # AURA (19/12/2026): ordine di lavoro dell'atto contabile, «26L05 OdL 02»
        "ordine_id": b.ordine_id,
        "ordine": ordine,
        "fase_id": b.fase_id,
        "fase": fase and {"id": fase.id, "codice": fase.codice, "nome": fase.nome},
        "codice_id": b.codice_id,
        "codice": codice and codice["nome"],
        "percorso_salvataggio": b.percorso_salvataggio,
        "ultimo_file": b.ultimo_file,
        "id": b.id,
        "oggetto": b.oggetto,
        "modello": b.modello.titolo,
        "provvedimento": b.modello.provvedimento,
        "tipologia_atto": b.tipologia_atto,
        "fasi_complete": b.fasi_complete,
        "fasi_totali": len(b.modello.definizione_json.get("fasi", [])),
        "data_adozione_prevista": b.data_adozione_prevista and b.data_adozione_prevista.isoformat(),
        "updated_at": b.updated_at and b.updated_at.isoformat(),
        # AURA: autore dell'atto (l'elenco può contenere atti di altri utenti)
        "proprio": b.owner_id == utente().id,
        "autore": ctx.get("autori", {}).get(b.owner_id),
    }


async def _bozza_propria(sessione, bozza_id: str, *, elimina: bool = False) -> Bozza:
    """La bozza, se l'utente la vede nel suo ambito di "I miei atti" (AURA); per eliminarla
    serve esserne l'autore o l'amministratore."""
    bozza = await sessione.get(Bozza, bozza_id)
    if bozza is None or bozza.ente_id != ente_id() or not await _accessibile(sessione, bozza, elimina=elimina):
        # stessa risposta per inesistente e altrui: non si rivela l'esistenza di atti di altri
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Bozza non trovata")
    return bozza


# AURA: le regole sono in ambito_bozze, comuni a verifiche e Home
_accessibile = ab.accessibile
_profilo = ab.profilo


async def _contesto(sessione, bozze: list[Bozza]) -> dict:
    """Etichette di fasi, contratti e codici per l'elenco e il dettaglio."""
    fasi = {f.id: f for f in await aa.fasi_ente(sessione, ente_id(), anche_inattive=True)}
    contratti = {}
    if any(b.contratto_id for b in bozze):
        contratti = {c["id"]: c for c in await contratti_nocobase(sessione) or []}
    codici = {c["id"]: c for c in (await aa.codici(sessione, ente_id(), dbn=db_nocobase_ente()))[0]}
    ordini = {}
    if any(b.ordine_id for b in bozze):
        from common.contratti.modelli import OrdineLavoro
        from common.contratti.odl import nome_odl

        q = select(OrdineLavoro).where(OrdineLavoro.ente_id == ente_id(), OrdineLavoro.id.in_({b.ordine_id for b in bozze if b.ordine_id}))
        for o in (await sessione.scalars(q)).all():
            c = contratti.get(str(o.contratto_id))
            ordini[o.id] = nome_odl(c and c.get("codice"), o.numero)
    altri = {b.owner_id for b in bozze if b.owner_id != utente().id}
    autori = {utente().id: utente().nome_completo or utente().username}
    if altri:
        for u in (await sessione.scalars(select(User).where(User.id.in_(altri)))).all():
            autori[u.id] = u.nome_completo or u.username
    return {"fasi": fasi, "contratti": contratti, "codici": codici, "autori": autori, "ordini": ordini}


async def _dettaglio(sessione, bozza: Bozza) -> dict:
    valutazione = await valuta(sessione, bozza, _profilo(bozza))
    m = bozza.modello
    return {
        **_sintesi(bozza, await _contesto(sessione, [bozza])),
        "modello": {
            "id": m.id,
            "codice": m.codice,
            "versione": m.versione,
            "titolo": m.titolo,
            "provvedimento": m.provvedimento,
            "formula_dispositivo": valutazione.m.d.formula_dispositivo,
            "foglio": valutazione.m.d.foglio is not None,  # AURA: si scarica in Excel, ODS o PDF
        },
        "risposte": bozza.risposte_json or {},
        "valori": bozza.valori_json or {},
        "personalizzazioni": bozza.personalizzazioni_json or {},
        "riferimenti": bozza.riferimenti_json or [],
        "stato": valutazione.riepilogo(),
    }


def _riferimenti(dati: list[RiferimentoBozza]) -> list[dict]:
    risultato = []
    for r in dati:
        try:
            urn = Urn.parse(r.urn_atto).atto
        except ValueError as e:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
        risultato.append(
            {
                "urn_atto": urn,
                "articolo": r.articolo,
                "comma": r.comma,
                "lettera": r.lettera,
                "citazione": r.citazione
                or citazione_riferimento(urn, r.articolo, r.comma, r.lettera),
            }
        )
    return risultato


@bp.get("")
@redattore_atti
async def elenco():
    filtro = parametri(FiltroBozze)
    q = filtro.q
    sessione = db()
    dbn = db_nocobase_ente()
    ambito = await aa.ambito_atti(sessione, dbn, utente())
    query = select(Bozza).where(Bozza.ente_id == ente_id()).order_by(Bozza.updated_at.desc())
    # AURA: ambito di chi guarda (ambito_bozze); il filtro per RUP lo restringe, mai lo allarga
    condizione, del_rup_ids = await ab.filtro_visibili(sessione, ambito)
    if condizione is not None:
        query = query.where(condizione)
    rup = (filtro.rup or "").strip()
    rup = None if rup.lower() in ("", "tutti") else rup
    if rup and ambito.modalita != aa.AMBITO_RUP:
        # per un RUP il parametro `rup` non conta: vede sempre i suoi contratti. Il filtro per RUP
        # di Admin e Amministrativi conta il solo RUP, non l'assistente (19/12/2026)
        query = query.where(Bozza.contratto_id.in_(sorted(await aa.contratti_del_rup(dbn, rup, anche_assistente=False))))
    if q:
        query = query.where(Bozza.oggetto.like(f"%{q}%"))
    if filtro.contratto_id == "libero":
        query = query.where(Bozza.contratto_id.is_(None))
    elif filtro.contratto_id:
        query = query.where(Bozza.contratto_id == filtro.contratto_id)
    bozze = list((await sessione.scalars(query)).unique().all())
    ctx = await _contesto(sessione, bozze)
    out = []
    for b in bozze:
        v = _sintesi(b, ctx)
        fase = ctx["fasi"].get(b.fase_id) if b.fase_id else None
        v["eliminabile"] = aa.puo_eliminare(ambito, autore=b.owner_id == utente().id,
                                            del_rup=b.contratto_id in del_rup_ids,
                                            gestione=aa.gestione_fase(fase.codice) if fase else None)
        out.append(v)
    return out


async def _colloca(sessione, bozza: Bozza, dati: BozzaNuova | Collocazione, giorno: date) -> None:
    """Contratto, fase, codice (predefinito: vigente nel giorno) e cartella di destinazione."""
    if dati.fase_id:
        fase = await sessione.get(Fase, dati.fase_id)
        if fase is None or fase.ente_id != ente_id():
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Fase inesistente")
        if not fase.attiva and fase.id != bozza.fase_id:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Fase non attiva")
    elenco, _ = await aa.codici(sessione, ente_id(), dbn=db_nocobase_ente())
    if dati.codice_id:
        if not any(c["id"] == dati.codice_id for c in elenco):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Codice dei contratti inesistente")
        codice_id = dati.codice_id
    else:
        # contratto: il CCNN assegnato alla nascita (dati di AURA); altrimenti il vigente nel giorno
        c = await contratto_nocobase(sessione, dati.contratto_id) if dati.contratto_id else None
        if c and c.get("codice_id") and any(x["id"] == c["codice_id"] for x in elenco):
            codice_id = c["codice_id"]
        else:
            vigente = aa.codice_vigente(elenco, giorno)
            codice_id = vigente and vigente["id"]
    cartella = None if dati.contratto_id else dati.cartella
    ordine_id = dati.ordine_id if dati.contratto_id else None
    if ordine_id:  # dell'ente e del contratto, non in un contratto applicativo (atti.ordine_dell_atto)
        await ordine_dell_atto(sessione, await contratto_nocobase(sessione, dati.contratto_id) or {"id": None}, ordine_id)
    percorso, _motivo = await destinazione(sessione, dati.contratto_id, dati.fase_id, cartella, ordine_id)
    if percorso is None and dati.contratto_id and dati.cartella is not None:
        # contratto senza cartella nell'archivio: vale quella scelta come per l'atto libero
        percorso, _motivo = await destinazione(sessione, None, dati.fase_id, dati.cartella)
    bozza.contratto_id = dati.contratto_id
    bozza.ordine_id = ordine_id
    bozza.fase_id = dati.fase_id
    bozza.codice_id = codice_id
    bozza.percorso_salvataggio = percorso


def _precompila(bozza: Bozza, modello: ModelloAtto, ctx: dict, contratto: dict | None,
                data_atto: date | None = None, rup: dict[str, str] | None = None) -> None:
    """Valori iniziali dai dati dell'atto: codice e fase nei campi indicati dalla
    classificazione del modello, CIG e CUP dal contratto, i segnaposto del RUP del contratto
    (rup_dichiarazione, rup_servizio, rup_codice_fiscale... common/contratti/rup_anagrafica.py)
    nei campi del modello che hanno quei nomi."""
    d = modello.definizione_json or {}
    campi = d.get("campi", {})
    cl = d.get("classificazione") or {}
    valori = dict(bozza.valori_json or {})
    codice = ctx["codici"].get(bozza.codice_id) if bozza.codice_id else None
    fase = ctx["fasi"].get(bozza.fase_id) if bozza.fase_id else None
    if cl.get("campo_codice") and codice:
        valori.setdefault(cl["campo_codice"], codice["nome"])
    if cl.get("campo_fase") and fase:
        valori.setdefault(cl["campo_fase"], f"{fase.codice} {fase.nome}")
    if data_atto and "data_adozione" in campi:
        valori.setdefault("data_adozione", data_atto.isoformat())
    for chiave in ("cig", "cup"):
        if contratto and contratto.get(chiave) and chiave in campi:
            valori.setdefault(chiave, str(contratto[chiave]))
    # nomi comuni dei modelli dell'Ufficio tecnico (22/12/2026)
    for chiave, colonna in (("oggetto_contratto", "oggetto"), ("operatore_denominazione", "operatore")):
        if contratto and contratto.get(colonna) and chiave in campi:
            valori.setdefault(chiave, str(contratto[colonna]))
    for chiave, valore in (rup or {}).items():
        if valore and chiave in campi:
            valori.setdefault(chiave, valore)
    bozza.valori_json = valori


async def _precompila_odl(sessione, bozza: Bozza, modello: ModelloAtto, contratto: dict | None) -> None:
    """AURA, contabilità per OdL (19/12/2026, common/contratti/contabilita_odl.py), solo nei campi che
    il modello ha: i segnaposto dell'OdL (odl_nome, odl_importo, odl_data_avvio...), il CUP dell'OdL
    se ne ha uno, e il prossimo numero di SAL e di certificato di pagamento, contato sugli atti dello
    stesso OdL (negli OdL con contabilità propria) o del contratto (contratti applicativi e atti senza OdL)."""
    from common.contratti import contabilita_odl as codl
    from common.contratti.modelli import OrdineLavoro

    campi = (modello.definizione_json or {}).get("campi", {})
    if not contratto or not campi:
        return
    valori = dict(bozza.valori_json or {})
    ordine = await sessione.get(OrdineLavoro, bozza.ordine_id) if bozza.ordine_id else None
    if ordine is not None:
        for chiave, valore in codl.segnaposto(ordine, contratto.get("codice"), contabilita_propria=True).items():
            if chiave in campi:
                valori.setdefault(chiave, valore)
        if ordine.cup and "cup" in campi and valori.get("cup") in (None, "", contratto.get("cup")):
            valori["cup"] = ordine.cup
    if set(campi) & set(codl.CAMPI_NUMERAZIONE):
        atti = await codl.atti_per_ordine(sessione, ente_id(), contratto["id"])
        if ordine is not None:
            gia = atti.get(ordine.id, [])
        elif codl.contabilita_per_odl(contratto.get("tipo")):
            gia = atti.get(None, [])  # atti del contratto non collegati a un OdL
        else:
            gia = [a for lista in atti.values() for a in lista]  # contratto applicativo: tutto il contratto
        for chiave, numero in codl.prossimi_numeri(gia).items():
            if chiave in campi:
                valori.setdefault(chiave, str(numero))
    bozza.valori_json = valori


async def _rup_del_contratto(sessione, modello: ModelloAtto, contratto: dict | None) -> dict[str, str] | None:
    """I segnaposto del RUP del contratto, solo se il modello ha campi con quei nomi."""
    from common.cifratura import ErroreCifratura
    from common.contratti import rup_anagrafica as ra

    campi = (modello.definizione_json or {}).get("campi", {})
    if not contratto or not contratto.get("rup_email") or not set(campi) & set(ra.SEGNAPOSTO):
        return None
    chiave = risorse().settings.chiave_cifratura or None
    try:
        return await ra.segnaposto_per_email(sessione, db_nocobase_ente(), ente_id(), contratto["rup_email"], chiave)
    except ErroreCifratura:
        return await ra.segnaposto_per_email(sessione, db_nocobase_ente(), ente_id(), contratto["rup_email"], None)


async def _precompila_dai_dati(sessione, bozza: Bozza, modello: ModelloAtto, codice: str | None, dichiarante: str | None) -> None:
    """AURA (23/12/2026): domande e campi già compilati con tutto ciò che AURA sa del contratto (contratto, operatore,
    modulo del RUP, anagrafica, unità operativa, altri atti dello stesso contratto) e, nelle dichiarazioni, con i ruoli e
    i dati del dichiarante. Regole in common/contratti/precompilazione.py, letture in api/src/precompilazione.py."""
    definizione = modello.definizione_json or {}
    if not bozza.contratto_id:
        return
    risposte, valori = await pre.compila_dichiarante(sessione, definizione, bozza.contratto_id, dichiarante,
                                                     bozza.risposte_json or {}, bozza.valori_json or {})  # fmt: skip
    dati = await pre.raccogli(sessione, bozza.contratto_id, codice)
    if dati is not None:
        risposte, valori = regole.compila(definizione, dati, risposte, valori, await pre.altri_atti(sessione, bozza.contratto_id))
    bozza.risposte_json, bozza.valori_json = risposte, valori


@bp.post("")
@redattore_atti
async def crea():
    sessione = db()
    bozza, precompilati = await crea_bozza(sessione, corpo(BozzaNuova))
    return {**await _dettaglio(sessione, bozza), "precompilati": precompilati}, HTTPStatus.CREATED


async def crea_bozza(sessione, dati: BozzaNuova, risposte: dict[str, Any] | None = None, valori: dict[str, Any] | None = None) -> tuple[Bozza, int]:
    """La bozza nuova, già salvata, e quanti dati sono già compilati. [risposte] e [valori]: dati di partenza di chi la crea da un'altra
    voce del menu (Affitti → Documenti)."""
    modello = await sessione.get(ModelloAtto, dati.modello_id)
    if modello is None or not modello.attivo or modello.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Modello di atto inesistente o non attivo")
    bozza = Bozza(
        ente_id=ente_id(),
        owner_id=utente().id,
        modello_id=modello.id,
        modello=modello,
        tipologia_atto=modello.tipologia_atto,
        risposte_json=dict(risposte or {}),
        valori_json=dict(valori or {}),
        personalizzazioni_json={},
        riferimenti_json=[],
    )
    await _colloca(sessione, bozza, dati, dati.data_atto or datetime.now(impostazioni().tz).date())
    contratto = await contratto_nocobase(sessione, dati.contratto_id) if dati.contratto_id else None
    rup = await _rup_del_contratto(sessione, modello, contratto)
    ctx = await _contesto(sessione, [bozza])
    await _precompila_odl(sessione, bozza, modello, contratto)  # il CUP dell'OdL prima di quello del contratto
    codice = ctx["codici"].get(bozza.codice_id) if bozza.codice_id else None
    if contratto:
        await _precompila_dai_dati(sessione, bozza, modello, codice and codice["nome"], dati.dichiarante)
    _precompila(bozza, modello, ctx, contratto, dati.data_atto, rup)
    precompilati = len(bozza.risposte_json or {}) + len(bozza.valori_json or {})
    aggiorna_bozza(bozza, await valuta(sessione, bozza, _profilo(bozza)))
    sessione.add(bozza)
    await sessione.flush()
    audit(sessione, utente(), "bozza", bozza.id, "CREATA",
          {"modello": modello.codice, "contratto": bozza.contratto_id, "fase": bozza.fase_id})  # fmt: skip
    await sessione.commit()
    await sessione.refresh(bozza)  # date scritte dal database
    return bozza, precompilati


@bp.get("/<bozza_id>")
@redattore_atti
async def dettaglio(bozza_id: str):
    sessione = db()
    return await _dettaglio(sessione, await _bozza_propria(sessione, bozza_id))


@bp.put("/<bozza_id>")
@redattore_atti
async def aggiorna(bozza_id: str):
    dati = corpo(BozzaModifica)
    sessione = db()
    bozza = await _bozza_propria(sessione, bozza_id)
    if dati.risposte is not None:
        bozza.risposte_json = dati.risposte
    if dati.valori is not None:
        bozza.valori_json = dati.valori
    if dati.personalizzazioni is not None:
        bozza.personalizzazioni_json = dati.personalizzazioni.model_dump()
        # un capoverso riscritto ma tornato uguale al testo standard non è più personalizzato
        valutazione = await valuta(sessione, bozza, _profilo(bozza))
        bozza.personalizzazioni_json = {
            **bozza.personalizzazioni_json,
            "testi": valutazione.testi_effettivi(),
        }
    if dati.riferimenti is not None:
        bozza.riferimenti_json = _riferimenti(dati.riferimenti)
    aggiorna_bozza(bozza, await valuta(sessione, bozza, _profilo(bozza)))
    # il salvataggio è automatico mentre si scrive: nel registro al massimo una modifica
    # ogni 5 minuti per bozza
    ultima = await sessione.scalar(
        select(func.max(AuditLog.created_at)).where(
            AuditLog.entita == "bozza",
            AuditLog.entita_id == bozza.id,
            AuditLog.azione == "MODIFICATA",
        )
    )
    adesso = await sessione.scalar(select(func.now(type_=DateTime)))
    if ultima is None or adesso is None or (adesso - ultima) > timedelta(minutes=5):
        audit(sessione, utente(), "bozza", bozza.id, "MODIFICATA")
    await sessione.commit()
    await sessione.refresh(bozza)
    return await _dettaglio(sessione, bozza)


@bp.put("/<bozza_id>/collocazione")
@redattore_atti
async def colloca(bozza_id: str):
    """Cambia contratto, fase, codice o cartella dell'atto (i file già salvati restano)."""
    dati = corpo(Collocazione)
    sessione = db()
    bozza = await _bozza_propria(sessione, bozza_id)
    giorno = bozza.data_adozione_prevista or datetime.now(impostazioni().tz).date()
    await _colloca(sessione, bozza, dati, giorno)
    audit(sessione, utente(), "bozza", bozza.id, "COLLOCATA",
          {"contratto": bozza.contratto_id, "fase": bozza.fase_id, "percorso": bozza.percorso_salvataggio})  # fmt: skip
    await sessione.commit()
    await sessione.refresh(bozza)
    return await _dettaglio(sessione, bozza)


@bp.delete("/<bozza_id>")
@redattore_atti
async def elimina(bozza_id: str):
    sessione = db()
    bozza = await _bozza_propria(sessione, bozza_id, elimina=True)
    await sessione.delete(bozza)
    await documento_cancellato(sessione, "bozza", bozza_id)  # R2: le versioni restano, «cancellate»
    audit(sessione, utente(), "bozza", bozza_id, "ELIMINATA")
    await sessione.commit()
    return nessun_contenuto()


@bp.get("/<bozza_id>/controllo-rapido")
@redattore_atti
async def controllo_rapido(bozza_id: str):
    """Controlli immediati, senza LLM: campi obbligatori, segnaposto, riferimenti normativi."""
    sessione = db()
    bozza = await _bozza_propria(sessione, bozza_id)
    valutazione = await valuta(sessione, bozza, _profilo(bozza))
    testo = valutazione.testo()
    giorno = data_riferimento(bozza, datetime.now(impostazioni().tz).date())
    riepilogo = valutazione.riepilogo()
    mancanti = [
        f"Fase {f['numero']} - {c['etichetta']}"
        for f in riepilogo["fasi"]
        for c in f["campi"]
        if c["mancante"]
    ]
    mancanti += [f"Domande iniziali - {q['testo']}" for q in riepilogo["domande"] if q["mancante"]]
    return {
        "data_riferimento": giorno,
        "campi_obbligatori_mancanti": mancanti,
        "blocchi": riepilogo["blocchi"],
        "segnaposto": segnaposto_non_compilati(testo),
        "riferimenti": await verifica_riferimenti(
            sessione, risorse().normattiva, testo, giorno, ente_id()
        ),
        # i dati personali li rileva il modello: nella verifica completa, non qui
        "dati_personali": [],
        "dati_personali_stato": StatoDatiPersonali.NON_VALUTATI,
    }


MIME = {
    "odt": "application/vnd.oasis.opendocument.text",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
    "pdfa": "application/pdf",
    # AURA, modelli Excel
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
}
Formato = Literal["odt", "docx", "pdf", "pdfa", "xlsx", "ods"]


class DocumentoQuery(BaseModel):
    formato: Formato = "odt"
    omissis: bool = False


class ArchiviaIn(BaseModel):
    formato: Formato = "odt"


def _estensione(formato: str) -> str:
    return "pdf" if formato == "pdfa" else formato


async def _documento(sessione, bozza: Bozza, formato: str, omissis: bool) -> bytes:
    """Il documento dell'atto nel formato chiesto: un foglio di calcolo se il modello è un foglio
    (common/foglio.py), altrimenti il testo sulla carta intestata."""
    valutazione = await valuta(sessione, bozza, _profilo(bozza))
    if valutazione.m.d.foglio is None:
        if formato in ("xlsx", "ods"):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Questo modello produce un testo: scegli ODT, DOCX o PDF")
        return await _testo(sessione, bozza, formato, omissis)
    if formato not in foglio.FORMATI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY,
                        "Questo modello produce un foglio di calcolo: scegli Excel, OpenDocument o PDF")  # fmt: skip
    if omissis:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La versione con omissis non è disponibile per i fogli di calcolo")
    try:
        xlsx = await asyncio.to_thread(foglio.compila, valutazione)
    except foglio.FoglioNonValido as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Foglio non compilato: {e}") from e
    documenti = risorse().documenti
    if formato != "xlsx":
        try:
            return await documenti.converti(xlsx, "atto.xlsx", formato)
        except DocumentiError as e:
            raise ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e
    try:
        calcolato = await documenti.converti(xlsx, "atto.xlsx", "xlsx")
        return await asyncio.to_thread(foglio.con_risultati, xlsx, calcolato)
    except Exception as e:  # noqa: BLE001 - senza risultati il foglio è valido: li calcola Excel all'apertura
        log.warning("Foglio %s consegnato senza i risultati delle formule: %s", bozza.id, e)
        return xlsx


async def _testo(sessione, bozza: Bozza, formato: str, omissis: bool) -> bytes:
    """Il testo dell'atto sulla carta intestata (odt composto, gli altri convertiti)."""
    valutazione = await valuta(sessione, bozza, _profilo(bozza))
    carta = await carta_intestata(sessione, bozza.ente_id)
    struttura = await struttura_atto(sessione, bozza)
    try:
        odt = (
            await documento_odt_con_omissis(
                carta, valutazione, risorse().llm if impostazioni().llm_dati_personali else None, struttura
            )
            if omissis
            else documento_odt(carta, valutazione, evidenzia=not formato.startswith("pdf"), struttura=struttura)
        )
    except DatiPersonaliNonDisponibili as e:
        # mai un documento "con omissis" con i dati in chiaro
        raise ErroreApi(
            HTTPStatus.SERVICE_UNAVAILABLE,
            f"Documento con omissis non disponibile: rilevamento dei dati personali non "
            f"riuscito ({e}). Riprovare più tardi.",
        ) from e
    if formato == "odt":
        return odt
    try:
        return await risorse().documenti.converti(odt, "atto.odt", formato)
    except DocumentiError as e:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e


@bp.get("/<bozza_id>/documento")
@redattore_atti
@controlla_voce("atti.miei_atti", "usa")  # uno scaricamento
async def documento(bozza_id: str):
    """Documento sulla carta intestata dell'ente; `omissis=true` oscura i dati personali."""
    q = parametri(DocumentoQuery)
    sessione = db()
    bozza = await _bozza_propria(sessione, bozza_id)
    contenuto = await _documento(sessione, bozza, q.formato, q.omissis)
    estensione = _estensione(q.formato)
    nome = f"atto{'-omissis' if q.omissis else ''}.{estensione}"
    # R2: versione nuova solo se il contenuto (testo dell'ODT composto) è cambiato; con omissis mai
    # (è un derivato da pubblicare): l'impronta dei byte consegnati resta nel registro attività
    if not q.omissis:
        sorgente = contenuto if q.formato == "odt" else await _testo(sessione, bozza, "odt", False)
        await registra_documento(sessione, "bozza", bozza.id, contenuto, nome, formato=q.formato,
                                 nota=f"scaricamento {q.formato.upper()}", sorgente=sorgente)  # fmt: skip
    audit(
        sessione,
        utente(),
        "bozza",
        bozza.id,
        "DOCUMENTO",
        {"formato": q.formato, "omissis": q.omissis, "sha256": impronta(contenuto)},  # R2
    )
    await sessione.commit()
    return allegato(contenuto, MIME[q.formato], nome)


@bp.post("/<bozza_id>/archivia")
@redattore_atti
async def archivia(bozza_id: str):
    """AURA: salva il documento nella cartella dell'atto (contratto/fase o cartella scelta per
    l'atto libero) senza sovrascrivere i file già presenti."""
    dati = corpo(ArchiviaIn)
    sessione = db()
    bozza = await _bozza_propria(sessione, bozza_id)
    if not bozza.percorso_salvataggio:
        raise ErroreApi(HTTPStatus.CONFLICT, "L'atto non ha una cartella di salvataggio: scegli contratto e fase o la cartella")
    cartella = Path(bozza.percorso_salvataggio)
    if not aa.dentro(cartella, await aa.radici_consentite(sessione, bozza.ente_id)):
        raise ErroreApi(HTTPStatus.CONFLICT, "La cartella dell'atto non è più tra i percorsi dell'archivio")
    contenuto = await _documento(sessione, bozza, dati.formato, False)
    estensione = _estensione(dati.formato)
    giorno = bozza.data_adozione_prevista or datetime.now(impostazioni().tz).date()
    try:
        file = aa.salva_documento(cartella, aa.nome_file(bozza.oggetto, giorno, estensione), contenuto)
    except OSError as e:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, f"Salvataggio nella cartella non riuscito: {e.strerror or e}") from e
    bozza.ultimo_file = str(file)
    # R2: il primo salvataggio è la versione 1, poi una versione nuova solo se il contenuto cambia
    sorgente = contenuto if dati.formato == "odt" else await _testo(sessione, bozza, "odt", False)
    await registra_documento(sessione, "bozza", bozza.id, contenuto, file.name, percorso=str(file),
                             formato=dati.formato, sorgente=sorgente)  # fmt: skip
    audit(sessione, utente(), "bozza", bozza.id, "ARCHIVIATA", {"file": str(file), "formato": dati.formato})
    await sessione.commit()
    return {"file": str(file), "nome": file.name, "cartella": str(cartella)}


class EspandiIn(BaseModel):
    sezione: str = Field(min_length=1, max_length=100)
    appunti: str = Field(min_length=3, max_length=5000)
    oggetto: str = ""


@bp.post("/espandi")
@redattore_atti
async def espandi():
    """Riscrive appunti sintetici in linguaggio amministrativo (LLM)."""
    dati = corpo(EspandiIn)
    llm = risorse().llm
    if llm is None:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "Modello linguistico non configurato")
    try:
        testo = await espandi_appunti(llm, dati.sezione, dati.appunti, dati.oggetto)
    except LlmError as e:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e
    return {"testo": testo}
