"""Computi: congruità dell'offerta. Tutto sotto /api/v1/contabilita/offerte (progettazione/aura_computi_documenti.md).

    GET/POST ""                    offerte del contratto (o senza contratto); POST con i dati del progetto già scritti
    GET  /progetto                 dati del progetto da contratto e computo (`contratto_id`, `computo_tipo`, `computo_id`), con la fonte
    GET/PUT/DELETE /<id>           dati e conti; PUT con la versione (409 se un altro ha salvato)
    GET  /<id>/modello             foglio Excel da far compilare all'operatore; GET /modello: vuoto
    POST /<id>/importa             legge il foglio compilato: anteprima, non salva
    GET  /<id>/prospetto?formato=  confronto in pdf, xlsx o ods
    GET  /<id>/lettera?formato=    richiesta di spiegazioni in bozza sulla carta intestata (docx, odt, pdf)

Nessun giudizio: AURA confronta e prepara le domande, decide il RUP."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any, Literal

import computi_documenti as CD
import contabilita_lavori as L
from auth.gruppi import richiede_voce
from composizione import carta_intestata
from computi_documenti import NON_VALIDO, SCHEDA
from deps import audit, db, db_dati, ente_id, utente
from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from web import ErroreApi, allegato, corpo, nessun_contenuto

from common import ccnl
from common.contabilita import congruita as C
from common.contabilita import congruita_foglio as F
from common.contabilita import documenti as D
from common.contabilita import prospetti as P
from common.contabilita.certificati import per_json
from common.contabilita.contratti_dati import dati_contratti
from common.contabilita.disciplinare_word import lettera as lettera_odt
from common.contabilita.modelli_documenti import Offerta
from common.contabilita.numeri import d, testo
from common.contratti.unita import valori_carta
from common.odt import OdtNonValido

bp = Blueprint("computi_offerta", __name__, url_prefix="/api/v1/contabilita/offerte")
Numero = str | None


class ProgettoIn(BaseModel):
    importo: Numero = Field(None, max_length=30)
    manodopera: Numero = Field(None, max_length=30)
    sicurezza: Numero = Field(None, max_length=30)
    spese_generali: Numero = Field(None, max_length=30)
    utile: Numero = Field(None, max_length=30)


class OffertaIn(BaseModel):
    ribasso: Numero = Field(None, max_length=30)
    base_ribasso: Literal["con_manodopera", "senza_manodopera"] = "con_manodopera"
    importo: Numero = Field(None, max_length=30)
    manodopera: Numero = Field(None, max_length=30)
    oneri_sicurezza: Numero = Field(None, max_length=30)
    materiali: Numero = Field(None, max_length=30)
    noli: Numero = Field(None, max_length=30)
    subappalti: Numero = Field(None, max_length=30)
    altri_costi: Numero = Field(None, max_length=30)
    spese_generali: Numero = Field(None, max_length=30)
    utile: Numero = Field(None, max_length=30)
    ccnl: str | None = Field(None, max_length=255)
    ccnl_progetto: str | None = Field(None, max_length=255)


class VoceIn(BaseModel):
    codice: str | None = Field(None, max_length=80)
    descrizione: str | None = Field(None, max_length=5000)
    um: str | None = Field(None, max_length=30)
    quantita: Numero = Field(None, max_length=30)
    prezzo_progetto: Numero = Field(None, max_length=30)
    manodopera_progetto: Numero = Field(None, max_length=30)
    prezzo_offerto: Numero = Field(None, max_length=30)
    manodopera: Numero = Field(None, max_length=30)
    materiali: Numero = Field(None, max_length=30)
    noli: Numero = Field(None, max_length=30)
    sicurezza: Numero = Field(None, max_length=30)
    spese_generali: Numero = Field(None, max_length=30)
    utile: Numero = Field(None, max_length=30)
    giustificazione: str | None = Field(None, max_length=5000)


class SquadraIn(BaseModel):
    qualifica: str | None = Field(None, max_length=255)
    ore: Numero = Field(None, max_length=30)
    costo: Numero = Field(None, max_length=30)
    riferimento: Numero = Field(None, max_length=30)
    fonte: str | None = Field(None, max_length=500)


class LetteraIn(BaseModel):
    giorni: int = Field(C.GIORNI_MASSIMI, ge=1, le=C.GIORNI_MASSIMI)
    escluse: list[str] = Field(default_factory=list, max_length=50)  # codici delle spiegazioni da non chiedere
    testi: dict[str, str] = Field(default_factory=dict, max_length=50)  # {codice: testo cambiato}
    aggiunte: list[str] = Field(default_factory=list, max_length=50)


class DatiIn(BaseModel):
    natura: Literal["lavori", "servizi", "servizi_intellettuali", "fornitura", "fornitura_posa"] = "lavori"
    progetto: ProgettoIn = Field(default_factory=ProgettoIn)
    offerta: OffertaIn = Field(default_factory=OffertaIn)
    voci: list[VoceIn] = Field(default_factory=list, max_length=F.MAX_RIGHE)
    squadra: list[SquadraIn] = Field(default_factory=list, max_length=200)
    lettera: LetteraIn = Field(default_factory=LetteraIn)


class NuovaOfferta(BaseModel):
    titolo: str = Field(min_length=1, max_length=255)
    operatore: str | None = Field(None, max_length=255)
    contratto_id: int | None = None
    dati: DatiIn = Field(default_factory=DatiIn)


class SalvaOfferta(BaseModel):
    versione: int
    titolo: str = Field(min_length=1, max_length=255)
    operatore: str | None = Field(None, max_length=255)
    note: str | None = Field(None, max_length=5000)
    dati: DatiIn


async def _riga(id_: str, scrivi: bool = False) -> Offerta:
    return await CD.riga(Offerta, id_, "Offerta", scrivi=scrivi)


def _breve(o: Offerta) -> dict[str, Any]:
    x = (o.dati or {}).get("offerta") or {}
    return {"id": o.id, "titolo": o.titolo, "operatore": o.operatore, "contratto_id": o.contratto_id, "versione": o.versione, "ribasso": x.get("ribasso"), "manodopera": x.get("manodopera"),
            "creato_da": o.creato_da, "modificato_il": o.updated_at.isoformat() if o.updated_at else None}  # fmt: skip


async def _calcolo(dati: dict[str, Any]) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(C.calcola, dati)
    except ValueError as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e


def _ccnl(testo_: str | None) -> str | None:
    """Che cosa sa AURA del CCNL scritto: il titolo se è un codice dell'archivio del CNEL. Le tabelle retributive non ci sono."""
    codice = (testo_ or "").strip()
    if not codice or " " in codice:
        return None
    x = ccnl.valida(codice)
    return f"{x.codice}: {x.titolo} ({x.stato_descrizione})" if x else f"«{codice}» non è nell'elenco dei CCNL di AURA: controlla il codice"


async def _intera(o: Offerta) -> dict[str, Any]:
    offerta = o.dati.get("offerta") or {}
    return per_json({**_breve(o), "note": o.note, "dati": o.dati, "calcolo": await _calcolo(o.dati), "basi": C.BASI, "nature": C.NATURE,
                     "ccnl": {k: _ccnl(offerta.get(k)) for k in ("ccnl", "ccnl_progetto")}})  # fmt: skip


def _dati(m: DatiIn) -> dict[str, Any]:
    """I dati come si salvano: numeri con il punto. Un numero scritto male è un errore con il nome del campo."""
    x = m.model_dump()
    gruppi = [("progetto", C.CAMPI_PROGETTO, [x["progetto"]]), ("offerta", C.CAMPI_OFFERTA, [x["offerta"]]), ("voce", C.CAMPI_VOCE, x["voci"]), ("manodopera", C.CAMPI_SQUADRA, x["squadra"])]
    for gruppo, campi, righe in gruppi:
        for n, r in enumerate(righe, 1):
            for k, nome in campi.items():
                try:
                    r[k] = testo(d(r[k]))
                except ValueError as e:
                    raise ErroreApi(NON_VALIDO, f"{f'{gruppo.capitalize()} {n}, ' if gruppo in ('voce', 'manodopera') else ''}{nome}: {e}") from e
    return x


@bp.get("")
@richiede_voce(SCHEDA, "mostra")
async def elenco():
    righe = (await db().scalars(select(Offerta).where(*CD.di_chi(Offerta, request.args.get("contratto_id", type=int))).order_by(Offerta.updated_at.desc()).limit(200))).all()
    return {"offerte": [_breve(o) for o in righe]}


@bp.get("/progetto")
@richiede_voce(SCHEDA, "mostra")
async def progetto():
    """Quello che AURA sa del progetto, con la fonte di ogni valore; con un computo anche le sue voci, da giustificare una per una."""
    contratto_id = request.args.get("contratto_id", type=int)
    c = (await dati_contratti(db_dati(), [contratto_id])).get(contratto_id) if contratto_id is not None and await L.contratto(contratto_id) else None
    totale = sicurezza = incidenze = None
    voci: list[dict[str, Any]] = []
    if request.args.get("computo_id"):
        doc, _, _ = await CD.computo(request.args.get("computo_tipo"), request.args["computo_id"])
        lavori = [v for v in doc.voci if not doc.di_sicurezza(v)]
        totale, sicurezza = doc.totale(), doc.totale(v for v in doc.voci if doc.di_sicurezza(v))
        incidenze = await asyncio.to_thread(P.incidenze, P.Contesto(doc, lavori))
        quantita: dict[int, Any] = {}
        for v in lavori:
            if (q := doc.quantita(v)) is not None:
                quantita[v.voce_id] = quantita.get(v.voce_id, 0) + q
        for e in doc.elenco:
            if e.id in quantita:
                voci.append({"codice": e.codice, "descrizione": e.testo[:5000], "um": e.um, "quantita": testo(quantita[e.id]), "prezzo_progetto": testo(e.prezzo), "manodopera_progetto": testo(e.manodopera)})
    r = C.progetto_da(c, incidenze, totale, sicurezza)
    if c and c.get("natura"):
        r["natura"] = {"lavori": "lavori", "servizi": "servizi", "servizi_intellettuali": "servizi_intellettuali", "fornitura": "fornitura", "fornitura_posa": "fornitura_posa"}.get(c["natura"])
    return per_json({**r, "operatore": c.get("operatore") if c else None, "voci": voci[: F.MAX_RIGHE]})


@bp.post("")
@richiede_voce(SCHEDA, "usa")
async def nuova():
    m = corpo(NuovaOfferta)
    if m.contratto_id is not None:
        await L.contratto(m.contratto_id)
    await CD.scrivibile(m.contratto_id)
    dati = _dati(m.dati)
    await _calcolo(dati)
    o = Offerta(ente_id=ente_id(), contratto_id=m.contratto_id, titolo=m.titolo.strip(), operatore=(m.operatore or "").strip() or None, dati=dati, versione=1, creato_da=utente().username)
    db().add(o)
    await db().flush()
    audit(db(), utente(), "contab_offerte", o.id, "CREATA", {"titolo": o.titolo, "contratto_id": o.contratto_id})
    await db().commit()
    await db().refresh(o)
    return await _intera(o), HTTPStatus.CREATED


@bp.get("/modello")
@richiede_voce(SCHEDA, "usa")
async def modello_vuoto():
    return allegato(await asyncio.to_thread(F.modello, None, "", None, L.intestazione()), D.FORMATI["xlsx"], "Giustificazioni dell_offerta.xlsx")


@bp.get("/<offerta_id>")
@richiede_voce(SCHEDA, "mostra")
async def leggi(offerta_id: str):
    return await _intera(await _riga(offerta_id))


@bp.put("/<offerta_id>")
@richiede_voce(SCHEDA, "usa")
async def salva(offerta_id: str):
    o, m = await _riga(offerta_id, True), corpo(SalvaOfferta)
    dati = _dati(m.dati)
    await _calcolo(dati)
    r = await db().execute(update(Offerta).where(Offerta.id == o.id, Offerta.versione == m.versione).values(
        titolo=m.titolo.strip(), operatore=(m.operatore or "").strip() or None, note=m.note, dati=dati, versione=m.versione + 1, updated_at=func.now()).execution_options(synchronize_session=False))  # fmt: skip
    if not r.rowcount:
        raise CD.conflitto("Il confronto")
    audit(db(), utente(), "contab_offerte", o.id, "MODIFICATA", {"titolo": m.titolo.strip(), "voci": len(dati["voci"])})
    await db().commit()
    await db().refresh(o)
    return await _intera(o)


@bp.delete("/<offerta_id>")
@richiede_voce(SCHEDA, "usa")
async def elimina(offerta_id: str):
    o = await _riga(offerta_id, True)
    o.eliminato_il = datetime.now(UTC).replace(tzinfo=None)
    audit(db(), utente(), "contab_offerte", o.id, "ELIMINATA", {"titolo": o.titolo})
    await db().commit()
    return nessun_contenuto()


@bp.get("/<offerta_id>/modello")
@richiede_voce(SCHEDA, "usa")
async def modello(offerta_id: str):
    o = await _riga(offerta_id)
    return allegato(await asyncio.to_thread(F.modello, o.dati, o.titolo, o.operatore, L.intestazione()), D.FORMATI["xlsx"], f"{L.nome_sicuro('Giustificazioni', o.titolo)}.xlsx")


@bp.post("/<offerta_id>/importa")
@richiede_voce(SCHEDA, "usa")
async def importa(offerta_id: str):
    """Il foglio compilato dall'operatore. I dati di gara restano quelli di AURA: se nel foglio sono diversi lo dice. Non salva."""
    o = await _riga(offerta_id, True)
    contenuto, nome = CD.caricato((".xlsx", ".xlsm"), "il foglio compilato")
    try:
        letto = await asyncio.to_thread(F.leggi, contenuto)
    except F.FoglioNonValido as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e
    miei = o.dati.get("progetto") or {}
    diversi = [C.CAMPI_PROGETTO[k] for k, v in letto["progetto"].items() if v is not None and d(v) != d(miei.get(k))]
    if diversi:
        letto["avvisi"].append(f"Nel foglio i dati di gara sono diversi da quelli di AURA, che restano: {', '.join(diversi)}")
    offerta = {**(o.dati.get("offerta") or {}), **letto["offerta"]}
    dati = {**o.dati, "offerta": offerta, "voci": letto["voci"], "squadra": letto["squadra"]}
    return per_json({"nome_file": nome, "operatore": letto["operatore"], "avvisi": letto["avvisi"], "dati": dati, "calcolo": await _calcolo(dati)})


async def _testata(o: Offerta) -> list[tuple[str, Any]]:
    if o.contratto_id is None:
        return []
    return [(k, v) for k, v in await L.dati_testata(await L.ambito(o.contratto_id, None)) if k in ("Contratto", "CIG", "CUP")]


@bp.get("/<offerta_id>/prospetto")
@richiede_voce(SCHEDA, "usa")
async def prospetto(offerta_id: str):
    o, formato = await _riga(offerta_id), L.formato_chiesto()
    doc = F.prospetto(o.dati, await _calcolo(o.dati), o.titolo, o.operatore, await _testata(o), L.intestazione())
    return allegato(await L.converti(doc, formato), D.FORMATI[formato], f"{L.nome_sicuro('Confronto offerta', o.titolo)}.{formato}")


@bp.get("/<offerta_id>/lettera")
@richiede_voce(SCHEDA, "usa")
async def lettera(offerta_id: str):
    """La richiesta di spiegazioni in bozza: si completa, si protocolla e si firma fuori da AURA."""
    o = await _riga(offerta_id)
    scelte = LetteraIn.model_validate(o.dati.get("lettera") or {})
    richieste = [{**r, "testo": scelte.testi.get(r["codice"], "").strip() or r["testo"]} for r in (await _calcolo(o.dati))["spiegazioni"] if r["codice"] not in scelte.escluse]
    richieste += [{"testo": t.strip()} for t in scelte.aggiunte if t.strip()]
    if not richieste:
        raise ErroreApi(NON_VALIDO, "Non ci sono spiegazioni da chiedere: scrivine una o completa i dati dell'offerta")
    righe = C.lettera(o.dati, o.titolo, o.operatore, richieste, scelte.giorni, [(k, str(v)) for k, v in await _testata(o)])
    try:
        odt = await asyncio.to_thread(lettera_odt, await carta_intestata(db(), ente_id()), righe, valori_carta(await CD.struttura(o.contratto_id)))
    except OdtNonValido as e:
        raise ErroreApi(NON_VALIDO, f"Carta intestata non leggibile: {e}") from e
    return await CD.consegna(odt, f"Richiesta di spiegazioni {o.titolo}")
