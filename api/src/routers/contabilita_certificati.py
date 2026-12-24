"""AURA – Contabilità: certificati di pagamento (23/12/2026), sul blueprint di contabilita_computi.py.

Un certificato nasce come bozza su un SAL registrato; finché è bozza il conto si rifà a ogni lettura. L'emissione lo fissa:
poi si può solo annullare, a partire dall'ultimo. Il conto è in common/contabilita/certificati.py."""

from __future__ import annotations

from datetime import UTC, date, datetime
from http import HTTPStatus
from typing import Any, Literal

import contabilita_lavori as L
from auth.gruppi import richiede_voce
from deps import audit, db, db_nocobase, ente_id, utente
from flask import request
from pydantic import BaseModel, Field
from routers.contabilita_computi import NON_VALIDO, Numero, bp, elenco, intero, sal_out
from web import ErroreApi, allegato, corpo, nessun_contenuto

from common.contabilita import certificati as C
from common.contabilita import documenti as D
from common.contabilita import fatture
from common.contabilita import prospetti as P
from common.contabilita.avanzamento import avanzamento
from common.contabilita.modelli import ANNULLATO, BOZZA, EMESSO, Certificato, Sal
from common.contabilita.numeri import d, euro

SCHEDA = "contabilita.certificati"


class Anticipazione(BaseModel):
    importo: Numero = None
    modo: Literal["proporzionale", "percentuale", "importo", "sospeso"] = "proporzionale"
    percentuale: Numero = None
    importo_progressivo: Numero = None
    gia_recuperato: Numero = None


class Precedente(BaseModel):
    numero: int | str | None = None
    data: date | None = None
    importo: Numero
    imponibili: dict[str, Numero] = Field(default_factory=dict)


class Detrazione(BaseModel):
    descrizione: str = Field("", max_length=300)
    importo: Numero
    riduce_imponibile: bool = False


class Subappaltatore(BaseModel):
    nome: str = Field("", max_length=300)
    importo: Numero


class Spunta(BaseModel):
    fatta: bool = False
    data: date | None = None
    nota: str | None = Field(None, max_length=500)


class Scelte(BaseModel):
    tipo: Literal["acconto", "saldo"] = "acconto"
    importo_contratto: Numero = None  # con le varianti, se diverso da quello del contratto
    ritenuta_percentuale: Numero = None
    garanzia_percentuale: Numero = None
    anticipazione: Anticipazione = Field(default_factory=Anticipazione)
    precedenti_a_mano: list[Precedente] = Field(default_factory=list, max_length=100)
    detrazioni_precedenti: Numero = None
    detrazioni: list[Detrazione] = Field(default_factory=list, max_length=50)
    subappaltatori: list[Subappaltatore] = Field(default_factory=list, max_length=50)
    regime_iva: Literal["scissione", "ordinario", "inversione"] = "scissione"
    criterio_iva: Literal["quota_principale", "per_aliquota"] = "quota_principale"
    data_riferimento: date | None = None  # adozione del SAL o, per il saldo, collaudo o CRE: da qui i termini
    giorni_pagamento: int = Field(30, ge=1, le=60)
    piu_finanziamenti: bool = False
    verifiche: dict[str, Spunta] = Field(default_factory=dict)


DI_OGNI_CERTIFICATO = ("tipo", "detrazioni", "subappaltatori", "verifiche", "data_riferimento")  # non passano al successivo


class DatiCertificato(BaseModel):
    sal_id: str
    numero: int = Field(ge=1, le=999)
    data: date | None = None
    scelte: Scelte = Field(default_factory=Scelte)
    note: str | None = Field(None, max_length=5000)


async def _emessi(a: L.Ambito) -> list[dict[str, Any]]:
    """Certificati emessi del contratto o dell'OdL, dal numero più basso."""
    r = await avanzamento(db(), ente_id(), a.contratto.id, a.ordine_id)
    return sorted((c for c in r["certificati"] if c["ordine_id"] == a.ordine_id), key=lambda c: c["numero"])


async def _calcola(a: L.Ambito, sal: Sal, scelte: dict[str, Any], data: date | None) -> dict[str, Any]:
    dati = C.componi_dati({**scelte, "data": C.per_json(data)}, sal.ripartizione or [], a.importo, await _emessi(a))
    if sal.file_id:
        dati["riscontro"] = (sal.criterio or {}).get("riscontro") or {}
    try:
        return C.calcola(dati)
    except ValueError as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e


def _out(c: Certificato, calcolo: dict | None = None) -> dict[str, Any]:
    calcolo = c.calcolo if c.stato != BOZZA else calcolo
    return C.per_json({
        "id": c.id, "contratto_id": c.contratto_id, "ordine_id": c.ordine_id, "sal_id": c.sal_id, "numero": c.numero, "data": c.data, "stato": c.stato,
        "tipo": (c.dati or {}).get("tipo") or C.ACCONTO, "scelte": c.dati or {}, "calcolo": calcolo, "importo": c.importo, "iva": c.iva, "totale": c.totale,
        "note": c.note, "emesso_il": c.emesso_il.isoformat() if c.emesso_il else None, "emesso_da": c.emesso_da,
        "verifiche": C.verifiche({**(c.dati or {}), "data": C.per_json(c.data)}, calcolo),
    })  # fmt: skip


async def _con_calcolo(c: Certificato) -> dict[str, Any]:
    if c.stato != BOZZA:
        return _out(c)
    try:
        sal = await L.riga(Sal, c.sal_id, "SAL del certificato")
        calcolo = await _calcola(await L.ambito(c.contratto_id, c.ordine_id), sal, c.dati or {}, c.data)
    except ErroreApi as e:
        return {**_out(c), "errore": e.detail}
    return _out(c, C.per_json(calcolo))


@bp.get("/certificati")
@richiede_voce(SCHEDA, "mostra")
async def certificati():
    """Certificati e SAL del contratto (o OdL), con una proposta per il prossimo: numero, SAL e scelte dell'ultimo."""
    a = await L.ambito(intero(request.args.get("contratto_id")), request.args.get("ordine_id"))
    righe, sal = await elenco(Certificato, a, Certificato.numero, Certificato.created_at), await elenco(Sal, a, Sal.numero)
    vivi = [c for c in righe if c.stato != ANNULLATO]
    usati = {c.sal_id for c in vivi}
    scelte: dict[str, Any] = C.per_json(Scelte(piu_finanziamenti=a.piu_finanziamenti).model_dump())
    if vivi:
        scelte |= {k: v for k, v in (vivi[-1].dati or {}).items() if k in scelte and k not in DI_OGNI_CERTIFICATO}
    if a.con_variante:  # vale l'importo aggiornato, non quello del certificato di prima
        scelte["importo_contratto"] = None
    numeri = [c.numero for c in vivi] + [n for x in scelte["precedenti_a_mano"] if (n := intero(str(x.get("numero") or "")))]
    libero = next((s for s in reversed(sal) if s.id not in usati), None)
    if libero is not None:
        scelte["data_riferimento"] = C.per_json(libero.data)
    return C.per_json({
        "certificati": [{k: v for k, v in _out(c).items() if k not in ("scelte", "calcolo", "verifiche")} for c in righe], "sal": [sal_out(s) for s in sal],
        "importo": a.importo, "proposta": {"numero": max(numeri, default=0) + 1, "sal_id": libero.id if libero else None, "scelte": scelte},
        "regimi_iva": C.REGIMI, "recuperi": C.RECUPERI,
    })  # fmt: skip


@bp.post("/certificati/calcola")
@richiede_voce(SCHEDA, "mostra")
async def calcola_certificato():
    """Conto con le scelte indicate, senza salvare."""
    m = corpo(DatiCertificato)
    sal = await L.riga(Sal, m.sal_id, "SAL")
    scelte = C.per_json(m.scelte.model_dump())
    r = await _calcola(await L.ambito(sal.contratto_id, sal.ordine_id), sal, scelte, m.data)
    return C.per_json({"calcolo": r, "verifiche": C.verifiche({**scelte, "data": C.per_json(m.data)}, r)})


def _fissa(c: Certificato, r: dict[str, Any]) -> None:
    c.calcolo = C.per_json(r)
    c.importo, c.iva, c.totale, c.ritenuta, c.recupero_anticipazione = r["credito"], r["iva"], r["totale"], r["ritenuta"], r["recupero"]


async def _salva(c: Certificato | None):
    m, nuovo = corpo(DatiCertificato), c is None
    sal = await L.riga(Sal, m.sal_id, "SAL")
    a = await L.ambito(sal.contratto_id, sal.ordine_id)
    if c is not None and (c.contratto_id, c.ordine_id) != (sal.contratto_id, sal.ordine_id):
        raise ErroreApi(NON_VALIDO, "Il SAL è di un altro contratto o ordine di lavoro")
    altri = [x for x in await elenco(Certificato, a, Certificato.numero) if x.stato != ANNULLATO and (c is None or x.id != c.id)]
    if any(x.numero == m.numero for x in altri):
        raise ErroreApi(HTTPStatus.CONFLICT, f"Il certificato n. {m.numero} c'è già")
    if m.scelte.tipo == C.ACCONTO and (x := next((x for x in altri if x.sal_id == sal.id), None)):
        raise ErroreApi(HTTPStatus.CONFLICT, f"Sul SAL n. {sal.numero} c'è già il certificato n. {x.numero}: sullo stesso SAL si può fare solo il saldo")
    scelte = C.per_json(m.scelte.model_dump())
    r = await _calcola(a, sal, scelte, m.data)
    c = c or Certificato(ente_id=ente_id(), contratto_id=a.contratto.id, ordine_id=a.ordine_id, creato_da=utente().username, stato=BOZZA)
    c.sal_id, c.numero, c.data, c.dati, c.note = sal.id, m.numero, m.data, scelte, m.note
    _fissa(c, r)
    db().add(c)
    await db().flush()
    audit(db(), utente(), "contab_certificati", c.id, "CREATO" if nuovo else "MODIFICATO", {"contratto_id": c.contratto_id, "numero": c.numero, "importo": str(c.importo)})
    await db().commit()
    await db().refresh(c)
    return _out(c, C.per_json(r)), HTTPStatus.CREATED if nuovo else HTTPStatus.OK


async def _bozza(certificato_id: str) -> Certificato:
    c = await L.riga(Certificato, certificato_id, "Certificato")
    if c.stato != BOZZA:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Il certificato n. {c.numero} è {c.stato}: non si modifica")
    return c


@bp.post("/certificati")
@richiede_voce(SCHEDA, "usa")
async def crea_certificato():
    return await _salva(None)


@bp.get("/certificati/<certificato_id>")
@richiede_voce(SCHEDA, "mostra")
async def leggi_certificato(certificato_id: str):
    return await _con_calcolo(await L.riga(Certificato, certificato_id, "Certificato"))


@bp.put("/certificati/<certificato_id>")
@richiede_voce(SCHEDA, "usa")
async def modifica_certificato(certificato_id: str):
    return await _salva(await _bozza(certificato_id))


@bp.delete("/certificati/<certificato_id>")
@richiede_voce(SCHEDA, "usa")
async def elimina_certificato(certificato_id: str):
    c = await _bozza(certificato_id)
    c.eliminato_il = datetime.now(UTC).replace(tzinfo=None)
    audit(db(), utente(), "contab_certificati", c.id, "ELIMINATO", {"numero": c.numero})
    await db().commit()
    return nessun_contenuto()


async def _avvisi_fatture(c: Certificato) -> None:
    """I controlli delle fatture del contratto dipendono dai certificati emessi: si rifanno nella stessa transazione."""
    await db().flush()
    await fatture.rivedi_contratto(db(), db_nocobase(), ente_id(), c.contratto_id)


@bp.post("/certificati/<certificato_id>/emetti")
@richiede_voce(SCHEDA, "usa")
async def emetti_certificato(certificato_id: str):
    """Rifà il conto e lo blocca. Le verifiche non spuntate non impediscono l'emissione: restano scritte nel documento."""
    c = await _bozza(certificato_id)
    if c.data is None:
        raise ErroreApi(NON_VALIDO, "Indica la data del certificato")
    a, sal = await L.ambito(c.contratto_id, c.ordine_id), await L.riga(Sal, c.sal_id, "SAL del certificato")
    emessi = await _emessi(a)
    if emessi and emessi[-1]["numero"] >= c.numero:
        raise ErroreApi(HTTPStatus.CONFLICT, f"C'è già il certificato n. {emessi[-1]['numero']} emesso: i certificati si emettono in ordine di numero")
    r = await _calcola(a, sal, c.dati or {}, c.data)
    if not r["emettibile"]:
        motivo = "pagamenti diretti e detrazioni superano il credito dell'impresa" if r["credito"] > 0 else f"il credito dell'impresa è {euro(r['credito'])} euro"
        raise ErroreApi(NON_VALIDO, f"Il certificato non si può emettere: {motivo}")
    _fissa(c, r)
    c.stato, c.emesso_il, c.emesso_da = EMESSO, datetime.now(UTC).replace(tzinfo=None), utente().username
    audit(db(), utente(), "contab_certificati", c.id, "EMESSO", {"numero": c.numero, "importo": str(c.importo)})
    await _avvisi_fatture(c)
    await db().commit()
    await db().refresh(c)
    return _out(c)


class Annulla(BaseModel):
    motivo: str = Field(min_length=3, max_length=1000)


@bp.post("/certificati/<certificato_id>/annulla")
@richiede_voce(SCHEDA, "usa")
async def annulla_certificato(certificato_id: str):
    c, m = await L.riga(Certificato, certificato_id, "Certificato"), corpo(Annulla)
    if c.stato != EMESSO:
        raise ErroreApi(HTTPStatus.CONFLICT, "Si annullano solo i certificati emessi")
    ultimo = (await _emessi(await L.ambito(c.contratto_id, c.ordine_id)))[-1]
    if ultimo["id"] != c.id:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Il certificato n. {ultimo['numero']} si basa su questo: annulla prima quello")
    c.stato = ANNULLATO
    c.note = "\n".join(x for x in (c.note, f"Annullato: {m.motivo}") if x)
    audit(db(), utente(), "contab_certificati", c.id, "ANNULLATO", {"numero": c.numero, "motivo": m.motivo})
    await _avvisi_fatture(c)
    await db().commit()
    await db().refresh(c)
    return _out(c)


async def _valido(c: Certificato) -> dict[str, Any]:
    x = await _con_calcolo(c)
    if not x["calcolo"]:
        raise ErroreApi(NON_VALIDO, x.get("errore") or "Il certificato non ha un conto valido")
    return x


async def documento_certificato(c: Certificato) -> D.Documento:
    a, x = await L.ambito(c.contratto_id, c.ordine_id), await _valido(c)
    sal = await db().get(Sal, c.sal_id) if c.sal_id else None
    doc = P.certificato(c.numero, c.data, c.stato == BOZZA, await L.dati_testata(a), x["calcolo"], x["verifiche"], L.dati_sal(sal) if sal else None,
                        L.intestazione(), await L.nome_rup(a.contratto), c.note)  # fmt: skip
    if c.stato == ANNULLATO:
        doc.titolo += " – ANNULLATO"
    return doc


async def _file(certificato_id: str) -> tuple[Certificato, L.Ambito, str, str]:
    c, formato = await L.riga(Certificato, certificato_id, "Certificato"), L.formato_chiesto()
    a = await L.ambito(c.contratto_id, c.ordine_id)
    return c, a, f"{a.nome} Certificato di pagamento {c.numero:02d}{'' if c.stato == EMESSO else f' {c.stato.upper()}'}", formato


@bp.get("/certificati/<certificato_id>/documento")
@richiede_voce(SCHEDA, "usa")
async def scarica_certificato(certificato_id: str):
    c, _, nome, formato = await _file(certificato_id)
    return allegato(await L.converti(await documento_certificato(c), formato), D.FORMATI[formato], f"{L.nome_sicuro(nome)}.{formato}")


@bp.post("/certificati/<certificato_id>/archivia")
@richiede_voce(SCHEDA, "usa")
async def archivia_certificato(certificato_id: str):
    """Salva il certificato emesso nella cartella 49_Contab del contratto, senza sovrascrivere."""
    c, a, nome, formato = await _file(certificato_id)
    if c.stato != EMESSO:
        raise ErroreApi(HTTPStatus.CONFLICT, "Nella cartella si salvano solo i certificati emessi")
    await L.cartella_contabilita(a)  # prima di convertire
    percorso = await L.archivia(a, await L.converti(await documento_certificato(c), formato), nome, formato)
    audit(db(), utente(), "contab_certificati", c.id, "ARCHIVIATO", {"percorso": percorso})
    await db().commit()
    return {"percorso": percorso}


@bp.get("/certificati/<certificato_id>/valori")
@richiede_voce(SCHEDA, "mostra")
async def valori_certificato(certificato_id: str):
    """Valori da copiare in un altro documento e, in `sa1`, quelli della scheda ANAC di avanzamento (promemoria)."""
    c = await L.riga(Certificato, certificato_id, "Certificato")
    k = (await _valido(c))["calcolo"]
    sal = await db().get(Sal, c.sal_id) if c.sal_id else None
    data_sal = f"{sal.data:%d/%m/%Y}" if sal and sal.data else ""
    righe: list[tuple[str, str]] = [("Certificato n.", str(c.numero)), ("Data", f"{c.data:%d/%m/%Y}" if c.data else "")]
    if sal:
        righe += [("SAL n.", str(sal.numero)), ("Lavori a tutto il", data_sal)]
    righe += [(e, euro(d(k[n]))) for e, n in (("Importo progressivo, IVA esclusa", "netto_progressivo"), ("Ritenuta progressiva sui contributi", "ritenuta"),
              ("Ritenuta di garanzia progressiva", "garanzia"), ("Recupero progressivo dell'anticipazione", "recupero"), ("Detrazioni progressive", "detrazioni"),
              ("Certificati precedenti", "precedenti"), ("Credito, IVA esclusa", "credito"))]  # fmt: skip
    for r in k["iva_righe"]:
        righe += [(f"Imponibile al {euro(d(r['aliquota']))}%", euro(d(r["imponibile"]))), (f"IVA al {euro(d(r['aliquota']))}%", euro(d(r["iva"])))]
    righe += [("Totale con IVA", euro(d(k["totale"]))), ("Importo in lettere", k["importo_in_lettere"])]
    sa1 = [("Denominazione dell'avanzamento", f"SAL n. {sal.numero}" if sal else f"Certificato n. {c.numero}"), ("Data di avanzamento", data_sal),
           ("Importo cumulato, IVA esclusa", euro(d(k["netto_progressivo"]))), ("Modalità di pagamento", "da scegliere in piattaforma"),
           ("Avanzamento (puntuale, in anticipo, in ritardo)", "da scegliere in piattaforma")]  # fmt: skip
    return {"righe": [{"nome": n, "valore": v} for n, v in righe], "sa1": [{"nome": n, "valore": v} for n, v in sa1],
            "testo": "\n".join(f"{n}\t{v}" for n, v in righe), "testo_sa1": "\n".join(f"{n}\t{v}" for n, v in sa1)}  # fmt: skip
