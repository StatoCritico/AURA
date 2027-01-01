"""Procedimento → Esecuzione → Sicurezza di cantiere (progettazione/aura_esecuzione_materiali_sicurezza.md). Tutto sotto /api/v1/esecuzione/sicurezza.

    GET  /<contratto>                    regole (notifica, CSP, CSE, PSC), dati della notifica, imprese con documenti e scadenze, documenti del cantiere
    PUT  /<contratto>/cantiere           dati del cantiere e data di invio della notifica
    GET  /<contratto>/notifica?formato=  notifica preliminare compilata: pdf, xlsx o ods. L'invio si fa fuori da AURA
    GET  /<contratto>/operatori?q=       imprese dell'archivio da aggiungere
    POST /<contratto>/imprese; PUT, DELETE /<contratto>/imprese/<impresa>; POST .../documenti
    POST /<contratto>/documenti          PSC, aggiornamenti, verbali del CSE; PUT, DELETE /<contratto>/documenti/<documento>; GET .../file, .../stampa

Solo imprese e documenti dell'impresa: i dati dei singoli lavoratori non si raccolgono."""

from __future__ import annotations

from datetime import date
from http import HTTPStatus
from typing import Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import or_

import esecuzione_documenti as ED
from auth.gruppi import richiede_voce
from common import gruppi as G
from common.contabilita import documenti as D
from common.dati_ente import scrittura
from common.dati_ente.modelli import Operatore
from common.esecuzione import sicurezza as S
from common.esecuzione.modelli_sicurezza import Cantiere, Impresa
from common.esecuzione.termini import termini
from deps import audit, db, db_dati, ente, ente_id, utente
from web import ErroreApi, allegato, corpo, modulo

bp = Blueprint("esecuzione_sicurezza", __name__, url_prefix="/api/v1/esecuzione/sicurezza")
AMBITI = ("impresa", "cantiere")
CON_SCADENZA = ("durc",)
AVVISO_PERSONE = "Carica solo documenti dell'impresa. Attestati, idoneità sanitarie, buste paga e documenti dei singoli lavoratori non vanno in AURA."


def _scheda(livello: str = G.MOSTRA):
    return richiede_voce("procedimento", livello, scheda=lambda _k: "esecuzione")


async def _operatori(ids: set[int]) -> dict[int, Operatore]:
    if not ids:
        return {}
    dbn = db_dati()
    return {o.id: o for o in await dbn.scalars((await scrittura.seleziona(dbn, Operatore, anche_chiusi=True)).where(Operatore.id.in_(ids)))}


def _codice(o: Operatore | None) -> str | None:
    """Partita IVA o codice fiscale dell'impresa. Il codice fiscale di 16 caratteri è di una persona: si scrive a mano nel documento."""
    if o is None:
        return None
    return o.partita_iva or (o.codice_fiscale if o.codice_fiscale and len(o.codice_fiscale) == 11 else None)


async def _dati_notifica(d: ED.PR.Dati, x: Cantiere | None, imprese: list[Impresa], operatori: dict[int, Operatore], regole: list[S.Esito]) -> dict[str, Any]:
    """Il dato scritto dall'ufficio o, se manca, quello del contratto; `da_contratto`: i campi presi dal contratto."""
    from contabilita_lavori import nome_rup

    t = await termini(db(), ente_id(), d.id)
    e = ente()
    del_contratto: dict[str, Any] = {
        "natura_opera": d.c.titolo, "inizio": t.consegna or d.c.data_inizio, "durata_giorni": t.durata_giorni or d["durata_giorni"],
        "committente": {"nome": e.nome + (f" (codice fiscale {e.codice_fiscale})" if e.codice_fiscale else "")},
        "responsabile": {"nome": f"{rup} (RUP)"} if (rup := await nome_rup(d.c)) else None, "cse": {"nome": d["cse_nome"]} if d["cse_nome"] else None}  # fmt: skip
    esiti = {r.chiave: r.esito for r in regole}
    dati: dict[str, Any] = {"csp_dovuto": esiti["csp"], "cse_dovuto": esiti["cse"], "importo": d.c.importo}
    presi = []
    scritti = {k: getattr(x, k) for k in ("indirizzo", "natura_opera", "inizio", "durata_giorni", "lavoratori_max", "imprese_previste", "autonomi_previsti")} if x else {}
    scritti |= {k: v for k, v in ((x.soggetti if x else None) or {}).items() if (v or {}).get("nome")}
    for k in ("indirizzo", "natura_opera", "inizio", "durata_giorni", "lavoratori_max", "imprese_previste", "autonomi_previsti", "committente", "responsabile", "csp", "cse"):
        dati[k] = scritti.get(k)
        if dati[k] is None and del_contratto.get(k) is not None:
            dati[k] = del_contratto[k]
            presi.append(k)
    # se in cantiere ce ne sono già di più di quante previste, nella notifica va il numero vero
    autonomi = sum(1 for i in imprese if i.ruolo == S.AUTONOMO)
    for k, registrate in (("imprese_previste", sum(1 for i in imprese if i.in_cantiere) - autonomi), ("autonomi_previsti", autonomi)):
        dati[k] = max(dati[k], registrate) if dati[k] is not None else None
    dati["imprese"] = [S.riga_impresa(o.denominazione if (o := operatori.get(i.operatore_id)) else "Impresa non più in archivio", _codice(o), i.ruolo) for i in imprese]
    return {"dati": dati, "da_contratto": presi}


async def _tutto(d: ED.PR.Dati) -> dict[str, Any]:
    oggi = date.today()
    cantiere = (await ED.righe(Cantiere, d.c.id) or [None])[0]
    imprese = await ED.righe(Impresa, d.c.id)
    documenti = await ED.documenti(d.c.id, *AMBITI)
    operatori = await _operatori({i.operatore_id for i in imprese} | {x for x in (d.c.operatore_id, d["esecutrice_id"]) if x})
    # contano tutte le imprese passate dal cantiere, anche non insieme
    esecutrici = sum(1 for i in imprese if i.in_cantiere and i.ruolo != S.AUTONOMO)
    regole = S.regole(cantiere.imprese_previste if cantiere else None, esecutrici, cantiere.uomini_giorno if cantiere else None)
    esito = {r.chiave: r.esito for r in regole}
    elenco = []
    for i in imprese:
        o, suoi = operatori.get(i.operatore_id), [x for x in documenti if x.ambito == "impresa" and x.oggetto_id == i.id]
        elenco.append({k: getattr(i, k) for k in ("id", "operatore_id", "ruolo", "in_cantiere", "lavorazioni", "inizio", "fine", "patente_numero", "patente_punteggio", "patente_stato",
                                                  "patente_controllo_il", "patente_esenzione", "note", "versione")}
                      | {"nome": o.denominazione if o else "Impresa non più in archivio", "codice": _codice(o), "ruolo_nome": S.RUOLI.get(i.ruolo, i.ruolo),
                         "documenti": [ED.vista(x) for x in suoi], "controllo": S.valuta(i, suoi, oggi, esito["cse"])})  # fmt: skip
    elenco.sort(key=lambda i: (not i["controllo"]["presente"], i["controllo"]["in_regola"], i["nome"].casefold()))
    del_cantiere = [ED.vista(x) for x in documenti if x.ambito == "cantiere"]
    n = await _dati_notifica(d, cantiere, imprese, operatori, regole)
    campi = S.notifica(n["dati"])
    avvisi = []
    if not d.lavori:
        avvisi.append("Il contratto non è di lavori: queste regole valgono solo se c'è un cantiere (D.Lgs. 81/2008, art. 89 e allegato X).")
    if esito["cse"] == S.SI and n["dati"]["cse"] is None:
        avvisi.append("Serve il coordinatore per l'esecuzione, ma il nome non è scritto né qui né nel contratto.")
    if esito["psc"] == S.SI and not any(x["tipo"] == "psc" for x in del_cantiere):
        avvisi.append("Serve il PSC, ma non è registrato.")
    inviata = cantiere.notifica_inviata_il if cantiere else None
    if esito["notifica"] == S.SI and inviata is None:
        avvisi.append("La notifica preliminare serve prima dell'inizio dei lavori: scrivi quando è stata inviata.")
    if cantiere and inviata and S.notifica_da_aggiornare(cantiere.notifica_imprese, [i.operatore_id for i in imprese]):
        avvisi.append("Dopo l'invio della notifica sono entrate altre imprese: va aggiornata.")
    candidati = [{"operatore_id": x, "nome": operatori[x].denominazione, "ruolo": r} for x, r in ((d.c.operatore_id, S.AFFIDATARIA), (d["esecutrice_id"], S.ESECUTRICE))
                 if x in operatori and x not in {i.operatore_id for i in imprese}]  # fmt: skip
    return ED.testata(d) | {
        "regole": [r.come_dict() for r in regole], "avvisi": avvisi, "imprese": elenco, "documenti": del_cantiere, "candidati": candidati,
        "riepilogo": {"imprese": len(elenco), "presenti": sum(1 for i in elenco if i["controllo"]["presente"]), "da_sistemare": sum(1 for i in elenco if not i["controllo"]["in_regola"])},
        "cantiere": {k: getattr(cantiere, k) if cantiere else None for k in ("imprese_previste", "autonomi_previsti", "uomini_giorno", "lavoratori_max", "indirizzo", "natura_opera", "inizio",
                                                                            "durata_giorni", "soggetti", "notifica_inviata_il")} | {"versione": cantiere.versione if cantiere else 0},
        "notifica": {"campi": campi, "mancano": [c["nome"] for c in campi if c["manca"]], "da_contratto": n["da_contratto"], "valori": n["dati"]},
        "ruoli": S.RUOLI, "tipi_impresa": S.DOCUMENTI_IMPRESA, "tipi_cantiere": S.DOCUMENTI_CANTIERE, "esiti_pos": S.ESITI_POS, "stati_patente": S.STATI_PATENTE,
        "esenzioni": S.ESENZIONI, "giorni_durc": S.GIORNI_DURC, "crediti_minimi": S.CREDITI_MINIMI, "avviso_persone": AVVISO_PERSONE, "modificabile": await ED.modificabile(d)}  # fmt: skip


@bp.get("/<int:contratto_id>")
@_scheda()
async def sicurezza(contratto_id: int):
    return await _tutto(await ED.contratto(contratto_id))


# --------------------------------------------------------------------------- cantiere e notifica


class Soggetto(BaseModel):
    """Incaricato professionale: solo nome e indirizzo. Il codice fiscale si scrive a mano nel documento."""

    nome: str | None = Field(None, max_length=200)
    indirizzo: str | None = Field(None, max_length=300)


class CantiereIn(BaseModel):
    versione: int = 0
    imprese_previste: int | None = Field(None, ge=1, le=9999)
    autonomi_previsti: int | None = Field(None, ge=0, le=9999)
    uomini_giorno: int | None = Field(None, ge=0, le=10_000_000)
    lavoratori_max: int | None = Field(None, ge=1, le=30000)
    indirizzo: str | None = Field(None, max_length=300)
    natura_opera: str | None = Field(None, max_length=500)
    inizio: date | None = None
    durata_giorni: int | None = Field(None, ge=1, le=20000)
    soggetti: dict[Literal["committente", "responsabile", "csp", "cse"], Soggetto] | None = None
    notifica_inviata_il: date | None = None


@bp.put("/<int:contratto_id>/cantiere")
@_scheda(G.USA)
async def salva_cantiere(contratto_id: int):
    """Salva i dati del cantiere per le regole e per la notifica preliminare."""
    m = corpo(CantiereIn)
    d = await ED.contratto(contratto_id, scrivi=True)
    if m.notifica_inviata_il and m.notifica_inviata_il > date.today():
        ED.errore("La data di invio della notifica è nel futuro")
    valori = m.model_dump(exclude={"versione"})
    prima = (await ED.righe(Cantiere, d.c.id) or [None])[0]
    if m.notifica_inviata_il is None:
        valori["notifica_imprese"] = None
    elif prima is None or prima.notifica_inviata_il != m.notifica_inviata_il:  # invio nuovo: si ricordano le imprese di oggi
        valori["notifica_imprese"] = [i.operatore_id for i in await ED.righe(Impresa, d.c.id)]
    await ED.nuova_o_aggiorna(Cantiere, {"contratto_id": d.c.id}, m.versione, valori)
    audit(db(), utente(), "esec_cantieri", d.id, "SALVA", {"notifica_inviata_il": str(m.notifica_inviata_il) if m.notifica_inviata_il else None})
    await db().commit()
    return await _tutto(d)


@bp.get("/<int:contratto_id>/notifica")
@_scheda(G.USA)
async def documento_notifica(contratto_id: int):
    """La notifica preliminare con i dati che AURA conosce; il resto resta da scrivere."""
    from contabilita_lavori import converti, formato_chiesto

    d, formato = await ED.contratto(contratto_id), formato_chiesto()
    r = await _tutto(d)
    righe = [[c["numero"], c["nome"], "" if c["numero"] == 1 else "DA SCRIVERE" if c["manca"] else c["valore"]] for c in r["notifica"]["campi"]]
    for x in righe:
        if isinstance(x[2], date):
            x[2] = x[2].strftime("%d/%m/%Y")
        elif x[0] == 13 and not isinstance(x[2], str):
            from common.contabilita.numeri import euro

            x[2] = f"€ {euro(x[2])}"
        else:
            x[2] = str(x[2])
    doc = D.Documento("Notifica preliminare", [("Contratto", " – ".join(x for x in (d.c.codice, d.c.titolo) if x)), ("Riferimento", "D.Lgs. 81/2008, art. 99 e allegato XII")],
                      [D.Tabella([("N.", "intero"), ("Contenuto", "testo"), ("Dato", "testo")], righe, larghezze=[5, 38, 52])],
                      ["Prima dell'invio completa i dati mancanti e i codici fiscali delle persone. Si trasmette prima dell'inizio dei lavori ad AUSL e Ispettorato del lavoro e, per i lavori "
                       "pubblici, al prefetto, con il portale della regione se c'è. Una copia si affigge in cantiere."],
                      ["Il committente o il responsabile dei lavori"], intestazione=ente().nome, foglio="Notifica", bozza=bool(r["notifica"]["mancano"]))  # fmt: skip
    audit(db(), utente(), "esec_cantieri", d.id, "NOTIFICA", {"formato": formato})
    await db().commit()
    return allegato(await converti(doc, formato), D.FORMATI[formato], f"Notifica preliminare {d.c.codice or d.id}.{formato}")


# --------------------------------------------------------------------------- imprese


@bp.get("/<int:contratto_id>/operatori")
@_scheda()
async def cerca_operatori(contratto_id: int):
    """Operatori economici dell'archivio, per nome o partita IVA."""
    await ED.contratto(contratto_id)
    dbn, q = db_dati(), await scrittura.seleziona(db_dati(), Operatore)
    for p in (request.args.get("q") or "").split()[:6]:
        p = p.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        q = q.where(or_(Operatore.denominazione.like(f"%{p}%", escape="\\"), Operatore.partita_iva.like(f"{p}%", escape="\\")))
    trovati = await dbn.scalars(q.order_by(Operatore.denominazione).limit(40))
    return {"operatori": [{"id": o.id, "nome": o.denominazione, "codice": _codice(o), "localita": o.localita, "tipo": o.tipo} for o in trovati]}


class ImpresaIn(BaseModel):
    ruolo: Literal["affidataria", "esecutrice", "subappaltatrice", "autonomo"]
    in_cantiere: bool = True
    lavorazioni: str | None = Field(None, max_length=500)
    inizio: date | None = None
    fine: date | None = None
    patente_numero: str | None = Field(None, max_length=60)
    patente_punteggio: int | None = Field(None, ge=0, le=100)
    patente_stato: Literal["attiva", "sospesa", "revocata"] | None = None
    patente_controllo_il: date | None = None
    patente_esenzione: Literal["soa_iii", "fornitura", "intellettuale", "estero"] | None = None
    note: str | None = Field(None, max_length=5000)


class ImpresaNuova(ImpresaIn):
    operatore_id: int


class ImpresaModifica(ImpresaIn):
    versione: int


def _valori(m: ImpresaIn) -> dict[str, Any]:
    if m.inizio and m.fine and m.fine < m.inizio:
        ED.errore("La fine è prima dell'inizio")
    if m.patente_controllo_il and m.patente_controllo_il > date.today():
        ED.errore("La data del controllo è nel futuro")
    if not m.in_cantiere and m.ruolo != S.AFFIDATARIA:
        ED.errore("Solo l'impresa affidataria può non lavorare in cantiere, se affida tutto ad altri")
    v = m.model_dump(exclude={"versione", "operatore_id"}) | {"patente_numero": (m.patente_numero or "").strip() or None}
    if m.patente_esenzione:  # o la patente o il motivo per cui non serve
        v |= {"patente_numero": None, "patente_punteggio": None, "patente_stato": None}
    return v


@bp.post("/<int:contratto_id>/imprese")
@_scheda(G.USA)
async def nuova_impresa(contratto_id: int):
    """Aggiunge un'impresa o un lavoratore autonomo al cantiere."""
    m = corpo(ImpresaNuova)
    d = await ED.contratto(contratto_id, scrivi=True)
    if await scrittura.leggi(db_dati(), Operatore, m.operatore_id, anche_chiusi=False) is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Impresa non trovata nell'archivio degli operatori")
    if await ED.righe(Impresa, d.c.id, Impresa.operatore_id == m.operatore_id):
        raise ErroreApi(HTTPStatus.CONFLICT, "Questa impresa è già nel cantiere")
    x = Impresa(ente_id=ente_id(), contratto_id=d.c.id, operatore_id=m.operatore_id, creato_da=utente().username[:150], modificato_da=utente().username[:150], **_valori(m))
    db().add(x)
    await db().flush()
    audit(db(), utente(), "esec_imprese", x.id, "CREA", {"contratto_id": d.c.id, "operatore_id": m.operatore_id, "ruolo": m.ruolo})
    await db().commit()
    return await _tutto(d) | {"nuova": x.id}, HTTPStatus.CREATED


@bp.put("/<int:contratto_id>/imprese/<impresa_id>")
@_scheda(G.USA)
async def modifica_impresa(contratto_id: int, impresa_id: str):
    """Modifica ruolo, periodo e patente a crediti di un'impresa."""
    m = corpo(ImpresaModifica)
    d = await ED.contratto(contratto_id, scrivi=True)
    x = await ED.riga(Impresa, impresa_id, d.c.id, "Impresa")
    await ED.aggiorna(x, m.versione, _valori(m))
    audit(db(), utente(), "esec_imprese", x.id, "MODIFICA", {"contratto_id": d.c.id, "ruolo": m.ruolo, "patente": m.patente_punteggio, "esenzione": m.patente_esenzione})
    await db().commit()
    return await _tutto(d)


@bp.delete("/<int:contratto_id>/imprese/<impresa_id>")
@_scheda(G.USA)
async def elimina_impresa(contratto_id: int, impresa_id: str):
    d = await ED.contratto(contratto_id, scrivi=True)
    x = await ED.riga(Impresa, impresa_id, d.c.id, "Impresa")
    return await ED.elimina(x, "esec_imprese", {"operatore_id": x.operatore_id}, "impresa")


# --------------------------------------------------------------------------- documenti


@bp.post("/<int:contratto_id>/imprese/<impresa_id>/documenti")
@_scheda(G.USA)
async def carica_documento_impresa(contratto_id: int, impresa_id: str):
    """Carica o registra un documento dell'impresa. Per il DURC, senza scadenza si contano i giorni di validità dalla data."""
    m = modulo(ED.DocumentoIn)
    d = await ED.contratto(contratto_id, scrivi=True)
    x = await ED.riga(Impresa, impresa_id, d.c.id, "Impresa")
    await ED.carica(d, m, request.files.get("file"), "impresa", x.id, S.DOCUMENTI_IMPRESA, "Sicurezza", scadenza_obbligatoria=CON_SCADENZA,
                    proponi_scadenza=lambda tipo, data: S.scadenza_durc(data) if tipo == "durc" else None)  # fmt: skip
    return await _tutto(d), HTTPStatus.CREATED


@bp.post("/<int:contratto_id>/documenti")
@_scheda(G.USA)
async def carica_documento_cantiere(contratto_id: int):
    """Registra PSC, aggiornamento, verbale del CSE o copia della notifica: con il file, o con il testo del verbale."""
    m = modulo(ED.DocumentoIn)
    d = await ED.contratto(contratto_id, scrivi=True)
    if m.testo and m.tipo != "verbale_cse":
        ED.errore("Il testo si scrive solo per i verbali del CSE")
    if m.tipo == "verbale_cse":
        if m.data is None:
            ED.errore("Scrivi la data del verbale")
        m = m.model_copy(update={"nome": m.nome or f"Verbale di coordinamento{f' n. {m.numero}' if m.numero else ''} del {m.data:%d/%m/%Y}"})
    await ED.carica(d, m, request.files.get("file"), "cantiere", None, S.DOCUMENTI_CANTIERE, "Sicurezza")
    return await _tutto(d), HTTPStatus.CREATED


@bp.put("/<int:contratto_id>/documenti/<documento_id>")
@_scheda(G.USA)
async def modifica_documento(contratto_id: int, documento_id: str):
    """Corregge i dati di un documento o scrive la verifica del POS da parte del CSE."""
    m = corpo(ED.DocumentoModifica)
    d = await ED.contratto(contratto_id, scrivi=True)
    x = await ED.riga(ED.Documento, documento_id, d.c.id, "Documento")
    await ED.modifica(d.c.id, documento_id, m, AMBITI, S.DOCUMENTI_IMPRESA if x.ambito == "impresa" else S.DOCUMENTI_CANTIERE, CON_SCADENZA)
    return await _tutto(d)


@bp.delete("/<int:contratto_id>/documenti/<documento_id>")
@_scheda(G.USA)
async def elimina_documento(contratto_id: int, documento_id: str):
    d = await ED.contratto(contratto_id, scrivi=True)
    return await ED.togli(d.c.id, documento_id, AMBITI)


@bp.get("/<int:contratto_id>/documenti/<documento_id>/file")
@_scheda()
async def file_documento(contratto_id: int, documento_id: str):
    return await ED.scarica(await ED.contratto(contratto_id), documento_id, AMBITI)


@bp.get("/<int:contratto_id>/documenti/<documento_id>/stampa")
@_scheda(G.USA)
async def stampa_verbale(contratto_id: int, documento_id: str):
    """Il verbale del CSE scritto in AURA, da firmare fuori: poi si carica la copia firmata."""
    from contabilita_lavori import converti, formato_chiesto

    d, formato = await ED.contratto(contratto_id), formato_chiesto()
    x = await ED.riga(ED.Documento, documento_id, d.c.id, "Documento")
    if x.tipo != "verbale_cse" or not x.testo:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il documento non ha un testo scritto in AURA")
    doc = D.Documento("Verbale di coordinamento", [("Contratto", " – ".join(t for t in (d.c.codice, d.c.titolo) if t)), ("Impresa", d.operatore.denominazione if d.operatore else None),
                      ("Numero", x.numero), ("Data", x.data)], testo=x.testo.split("\n"), firme=["Il coordinatore per l'esecuzione", "L'impresa"], intestazione=ente().nome, foglio="Verbale")  # fmt: skip
    audit(db(), utente(), "esec_documentazione", x.id, "STAMPA", {"contratto_id": d.c.id})
    await db().commit()
    return allegato(await converti(doc, formato), D.FORMATI[formato], f"Verbale CSE {d.c.codice or d.id} {x.data or ''}".strip() + f".{formato}")
