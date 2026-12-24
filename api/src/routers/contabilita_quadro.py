"""AURA – Quadro economico (Procedimento) e Riepilogo (Procedimento e Contabilità), 23-24/12/2026. Stesso blueprint delle fatture.

Il quadro si scrive prima dell'appalto, anche senza un contratto (GET /quadri/liberi, POST /quadri/<id>/collega), e poi per versioni.
Il Riepilogo classifica le fatture nelle sue voci e verifica i limiti di lavori e somme a disposizione.
Calcoli in common/contabilita/quadro.py e riepilogo.py, letture in quadro_dati.py, fogli in quadro_foglio.py e quadro_modello.py."""

from __future__ import annotations

import asyncio
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from http import HTTPStatus
from typing import Any

from flask import request
from pydantic import Field
from sqlalchemy import delete, func, or_, select, update

from auth.gruppi import richiede_voce
from deps import audit, db, db_nocobase, ente_id, impostazioni, richiede_ente_nocobase, utente
from routers.contabilita_comune import intestazione, rispondi
from routers.contabilita_fatture import STATI, Importo, _In, bp, non_valido
from web import ErroreApi, allegato, corpo, file_caricato, nessun_contenuto
from common.contabilita import quadro as Q
from common.contabilita import quadro_dati as QD
from common.contabilita import quadro_foglio as QF
from common.contabilita import quadro_modello as QM
from common.contabilita import riepilogo as R
from common.contabilita.contratti_dati import dati_contratti
from common.contabilita import documenti as D
from common.contabilita.documenti import Documento, Tabella
from common.contabilita.modelli import ContrattoDelQuadro, Fattura, QuadroEconomico, QuotaFattura, VoceQuadro
from common.contabilita.numeri import somma, testo
from common.nocobase.modelli import FASI_CONTRATTO, Contratto, Operatore

# Riepilogo è la stessa scheda in Contabilità e in Procedimento; il quadro si scrive in Procedimento → Quadro economico
SCHEDA = ("contabilita.riepilogo", "procedimento.riepilogo")
QUADRO = "procedimento.quadro"
LETTURA = (*SCHEDA, QUADRO)


def json(v: Any) -> Any:
    """Decimal → testo con il punto, anche dentro liste e dizionari."""
    if isinstance(v, Decimal):
        return testo(v)
    if isinstance(v, dict):
        return {k: json(x) for k, x in v.items()}
    return [json(x) for x in v] if isinstance(v, list | tuple) else v


# --------------------------------------------------------------------------- vista d'insieme


async def _situazioni() -> dict[int, Q.Situazione]:
    """I contratti con i filtri della richiesta: anno, rup (e-mail), operatore (id), stato (fase), q (parole), con_dati (solo
    quelli che hanno quadro, SAL o fatture)."""
    richiede_ente_nocobase()
    a = request.args
    filtro: list[Any] = []
    if a.get("anno"):
        if not a["anno"].isdigit():
            raise non_valido("Anno non valido")
        filtro.append(Contratto.anno == int(a["anno"]))
    if a.get("rup"):
        filtro.append(func.lower(Contratto.rup_email) == a["rup"].lower())
    if a.get("operatore"):
        if not a["operatore"].isdigit():
            raise non_valido("Operatore non valido")
        filtro.append(Contratto.operatore_id == int(a["operatore"]))
    if a.get("stato"):
        if a["stato"] not in FASI_CONTRATTO:
            raise non_valido("Fase del contratto non prevista")
        filtro.append(Contratto.stato == a["stato"])
    for parola in (a.get("q") or "").split()[:6]:
        p = f"%{parola}%"
        filtro.append(or_(Contratto.codice.like(p), Contratto.titolo.like(p), Contratto.cig.like(p),
                          Contratto.operatore_id.in_(select(Operatore.id).where(Operatore.denominazione.like(p)))))  # fmt: skip
    contratti = await dati_contratti(db_nocobase(), filtro=filtro)
    out = await QD.situazioni(db(), db_nocobase(), ente_id(), contratti)
    if a.get("con_dati") in ("1", "true"):
        out = {i: s for i, s in out.items() if s.quadri or s.sal or s.quote or s.certificati or s.atti or any(c["quote"] for c in s.collegati)}
    return dict(sorted(out.items(), key=lambda x: (-(x[1].contratto["anno"] or 0), x[1].contratto["codice"] or "")))


def _voce_panoramica(s: Q.Situazione) -> dict[str, Any]:
    a, c = Q.avanzamento(s), s.contratto
    verifiche = [*R.riepilogo(s)["verifiche"], *Q.quadratura(s)]
    return {"id": c["id"], **{k: c[k] for k in ("codice", "titolo", "anno", "stato", "operatore", "operatore_id", "rup_email", "accordo_quadro")},
            **{k: a[k] for k, _ in QF.GRANDEZZE}, "residui": a["residui"], "percentuali": a["percentuali"], "semaforo": Q.semaforo(verifiche),
            "problemi": [v["titolo"] for v in verifiche if v["esito"] in (Q.ERRORE, Q.ATTENZIONE)], "ha_quadro": bool(s.quadri)}  # fmt: skip


SOMMATE = ("aggiornato", "contabilizzato", "certificato", "fatturato", "liquidato", "pagato")


async def _panoramica() -> tuple[list[dict[str, Any]], dict[str, Decimal]]:
    voci = [_voce_panoramica(s) for s in (await _situazioni()).values()]
    if semaforo := request.args.get("semaforo"):
        voci = [v for v in voci if v["semaforo"] in semaforo.split(",")]
    # l'importo di un accordo quadro è già dentro i suoi contratti applicativi: nel totale non si conta due volte
    return voci, {k: somma(v[k] for v in voci if not (k == "aggiornato" and v["accordo_quadro"])) for k in SOMMATE}


@bp.get("/quadri/panoramica")
@richiede_voce(SCHEDA, "mostra")
async def panoramica():
    """Tutti i contratti con grandezze, residui e semaforo delle quadrature; pagina di 50 (massimo 200). I totali sono di tutto il
    risultato: gli accordi quadro non contano nell'importo dei contratti, perché ci sono i loro applicativi."""
    voci, totali = await _panoramica()
    try:
        pagina, per_pagina = max(int(request.args.get("pagina", 1)), 1), min(max(int(request.args.get("per_pagina", 50)), 1), 200)
    except ValueError as e:
        raise non_valido("Pagina non valida") from e
    s = db_nocobase()
    anni = [x for x in (await s.scalars(select(Contratto.anno).where(Contratto.valido_al.is_(None)).distinct().order_by(Contratto.anno.desc()))).all() if x]
    rup = [x for x in (await s.scalars(select(Contratto.rup_email).where(Contratto.valido_al.is_(None)).distinct().order_by(Contratto.rup_email))).all() if x]
    return json({"contratti": voci[(pagina - 1) * per_pagina : pagina * per_pagina], "totale": len(voci), "pagina": pagina, "per_pagina": per_pagina, "somme": totali,
                 "semafori": Counter(v["semaforo"] for v in voci), "anni": anni, "rup": rup, "fasi": list(FASI_CONTRATTO)})  # fmt: skip


@bp.get("/quadri/panoramica/esporta")
@richiede_voce(SCHEDA, "usa")
async def esporta_panoramica():
    voci, totali = await _panoramica()
    righe = [[v["codice"], v["titolo"], v["operatore"], v["rup_email"], v["stato"], *(v[k] for k in SOMMATE), v["residui"]["da_fatturare"], v["residui"]["da_pagare"],
              QF.ESITI[v["semaforo"]]] for v in voci]  # fmt: skip
    nomi = dict(QF.GRANDEZZE)
    colonne = [("Contratto", "testo"), ("Titolo", "testo"), ("Operatore", "testo"), ("RUP", "testo"), ("Fase", "testo"), *((nomi[k], "importo") for k in SOMMATE),
               ("Da fatturare", "importo"), ("Da pagare", "importo"), ("Quadratura", "testo")]  # fmt: skip
    totale = ["Totale", *[None] * 4, *(totali[k] for k in SOMMATE), somma(r[11] for r in righe), somma(r[12] for r in righe), None]
    if request.args.get("formato") == "csv":
        from routers.contabilita_fatture import _csv

        return allegato(_csv([c for c, _ in colonne], righe), "text/csv; charset=utf-8", "contratti_avanzamento.csv")
    return await rispondi(Documento(
        titolo="Avanzamento economico dei contratti", intestazione=intestazione(), orizzontale=True, foglio="Contratti", dati=[("Situazione al", date.today())],
        tabelle=[Tabella(colonne, righe, totali=[totale], larghezze=[12, 44, 28, 26, 14, *[15] * 8, 16])],
        note=["Importi IVA esclusa. Vuoto = dato che AURA non ha. Gli accordi quadro non sono sommati nell'importo: ci sono i loro applicativi."]), "contratti_avanzamento")  # fmt: skip


# --------------------------------------------------------------------------- un contratto


async def _situazione(contratto_id: int) -> Q.Situazione:
    richiede_ente_nocobase()
    s = await QD.situazione(db(), db_nocobase(), ente_id(), contratto_id)
    if s is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto non trovato")
    return s


def _vista(q: dict[str, Any]) -> dict[str, Any]:
    return {**q, "fase_nome": Q.FASI[q["fase"]], "voci": [{**v, "iva": Q.iva_voce(v)} for v in q["voci"]], "totali": Q.totali(q["voci"])}


@bp.get("/contratti/<int:contratto_id>/quadro")
@richiede_voce(LETTURA, "mostra")
async def scheda_contratto(contratto_id: int):
    """Versioni del quadro, riepilogo (limiti, voci, fatture classificate, incarichi collegati), avanzamento, quadratura e certificati."""
    s = await _situazione(contratto_id)
    verifiche, riepilogo = Q.quadratura(s), R.riepilogo(s)
    c = s.contratto
    quadri = [_vista(q) for q in s.quadri]
    vigente = s.vigente
    precedente = max((q for q in s.quadri if vigente and q["versione"] < vigente["versione"]), key=lambda q: q["versione"], default=None)
    return json({
        "contratto": {k: c[k] for k in ("id", "codice", "titolo", "operatore", "importo", "stato", "accordo_quadro", "cig", "cup", "natura", "rup_email")},
        "tipo_predefinito": Q.tipo_predefinito(c["natura"]), **_riferimenti(),
        "quadri": quadri, "avanzamento": Q.avanzamento(s), "quadratura": verifiche, "semaforo": Q.semaforo(verifiche),
        "riepilogo": {**riepilogo, "fatture": [{**x, "stato_nome": STATI[x["stato"]]} for x in riepilogo["fatture"]]},
        "voci_possibili": [{"codice": v["codice"], "descrizione": v["descrizione"], "sezione": v["sezione"]}
                           for v in (vigente["voci"] if vigente else Q.voci_predefinite(riepilogo["tipo"])) if v["codice"] != Q.ECONOMIE],
        "collegati": [{k: v for k, v in x.items() if k != "quote"} | {"fatture": len(x["quote"])} for x in s.collegati],
        "tolleranza": s.tolleranza, "confronto": Q.confronta(precedente["voci"], vigente["voci"]) if precedente else None,
        "confronto_con": precedente["nome"] if precedente else None,
        "ordini": [{**o, "avanzamento": Q.avanzamento(s, o["id"])} for o in s.ordini],
        "certificati": [{k: x[k] for k in ("id", "numero", "data", "importo", "iva", "ritenuta", "sal_numero", "ordine_id")} for x in s.certificati],
        "applicativi": s.applicativi, "accordo": s.accordo,
    })  # fmt: skip


@bp.get("/contratti/<int:contratto_id>/quadro/documento")
@richiede_voce(SCHEDA, "usa")
async def documento_avanzamento(contratto_id: int):
    s = await _situazione(contratto_id)
    nome = f"riepilogo_{s.contratto['codice'] or contratto_id}"
    if request.args.get("formato") == "csv":  # le fatture classificate
        from routers.contabilita_fatture import _csv

        tabella = QF.tabella_fatture(R.riepilogo(s))
        return allegato(_csv([c for c, _ in tabella.colonne], tabella.righe), "text/csv; charset=utf-8", f"{nome}.csv")
    return await rispondi(QF.documento_avanzamento(s, intestazione(), date.today()), nome)


async def _di_un_quadro(contratto_id: int, collegato_id: int) -> ContrattoDelQuadro | None:
    C = ContrattoDelQuadro
    return (await db().scalars(select(C).where(C.ente_id == ente_id(), C.contratto_id == contratto_id, C.collegato_id == collegato_id))).one_or_none()


class CollegatoIn(_In):
    voce: str | None = Field(None, max_length=20)
    percentuale: Importo = None
    escluso: bool = False


@bp.put("/contratti/<int:contratto_id>/collegati/<int:collegato_id>")
@richiede_voce(SCHEDA, "usa")
async def scrivi_collegato(contratto_id: int, collegato_id: int):
    """Voce del quadro e parte (percentuale) di un incarico o servizio; `escluso` lo toglie dal riepilogo."""
    dati = corpo(CollegatoIn)
    richiede_ente_nocobase()
    if contratto_id == collegato_id:
        raise non_valido("Un contratto non si collega a se stesso")
    if len(await dati_contratti(db_nocobase(), [contratto_id, collegato_id])) < 2:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto non trovato")
    percentuale = Decimal(100) if dati.percentuale is None else dati.percentuale
    if not 0 < percentuale <= 100:
        raise non_valido("La parte va da più di 0 a 100%")
    r = await _di_un_quadro(contratto_id, collegato_id)
    if r is None:
        r = ContrattoDelQuadro(ente_id=ente_id(), contratto_id=contratto_id, collegato_id=collegato_id, creato_da=utente().username)
        db().add(r)
    r.voce, r.percentuale, r.escluso = (dati.voce or "").upper() or None, percentuale, dati.escluso
    audit(db(), utente(), "quadro_economico", str(contratto_id), "COLLEGA", {"contratto": collegato_id, "voce": r.voce, "percentuale": testo(percentuale), "escluso": dati.escluso})
    await db().commit()
    return nessun_contenuto()


@bp.delete("/contratti/<int:contratto_id>/collegati/<int:collegato_id>")
@richiede_voce(SCHEDA, "usa")
async def togli_collegato(contratto_id: int, collegato_id: int):
    """Toglie la scelta dell'ufficio: un incarico che viene dai ruoli torna con la voce proposta da AURA, gli altri spariscono."""
    r = await _di_un_quadro(contratto_id, collegato_id)
    if r is not None:
        await db().delete(r)
        audit(db(), utente(), "quadro_economico", str(contratto_id), "SCOLLEGA", {"contratto": collegato_id})
        await db().commit()
    return nessun_contenuto()


class VoceFatturaIn(_In):
    voce: str | None = Field(None, max_length=20)


@bp.put("/quote/<quota_id>/voce")
@richiede_voce(SCHEDA, "usa")
async def classifica_quota(quota_id: str):
    """La voce del quadro di una fattura; vuota = la classifica AURA."""
    q = await db().get(QuotaFattura, quota_id)
    f = await db().get(Fattura, q.fattura_id) if q is not None else None
    if f is None or f.ente_id != ente_id() or f.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Fattura non trovata")
    q.voce_quadro = (corpo(VoceFatturaIn).voce or "").upper() or None
    audit(db(), utente(), "fattura", f.id, "VOCE_QUADRO", {"contratto_id": q.contratto_id, "voce": q.voce_quadro})
    await db().commit()
    return nessun_contenuto()


class VoceIn(_In):
    codice: str = Field(min_length=1, max_length=20)
    sezione: str = Field("A", pattern=r"^[A-Z]$")
    descrizione: str = Field(min_length=1, max_length=255)
    importo: Importo = None
    aliquota_iva: Importo = None
    contrattuale: bool = False
    fonte: str | None = Field(None, max_length=150)


class QuadroIn(_In):
    nome: str = Field(min_length=1, max_length=150)
    tipo: str = Q.LAVORI
    fase: str = "affidamento"
    data: date | None = None
    atto: str | None = Field(None, max_length=255)
    importo_atto: Importo = None
    note: str | None = Field(None, max_length=5000)
    voci: list[VoceIn] | None = Field(None, max_length=QF.MASSIMO_VOCI)


class LiberoIn(QuadroIn):
    nome: str | None = Field(None, max_length=150)
    fase: str = "iniziale"
    oggetto: str = Field(min_length=1, max_length=255)
    cup: str | None = Field(None, max_length=15)


class CollegaIn(_In):
    contratto_id: int


class NuovoIn(QuadroIn):
    nome: str | None = Field(None, max_length=150)
    tipo: str | None = None
    da: str | None = None  # id della versione da duplicare


def _controlla(tipo: str, fase: str, voci: list[VoceIn] | None) -> list[dict[str, Any]] | None:
    if tipo not in Q.TIPI:
        raise non_valido("Tipo di quadro non previsto")
    if fase not in Q.FASI:
        raise non_valido("Fase del quadro non prevista")
    if voci is None:
        return None
    ripetuti = [c for c, n in Counter(v.codice.upper() for v in voci).items() if n > 1]
    if ripetuti:
        raise non_valido("Codice ripetuto: " + ", ".join(ripetuti))
    for v in voci:
        if v.aliquota_iva is not None and not 0 <= v.aliquota_iva <= 100:
            raise non_valido(f"Voce {v.codice}: aliquota IVA non valida")
    return Q.riordina([{**v.model_dump(), "codice": v.codice.upper(), "ordine": 0} for v in voci])


async def _scrivi_voci(quadro_id: str, voci: list[dict[str, Any]]) -> None:
    await db().execute(delete(VoceQuadro).where(VoceQuadro.quadro_id == quadro_id))
    db().add_all([VoceQuadro(quadro_id=quadro_id, **{k: v[k] for k in QD.CAMPI_VOCE}) for v in voci])
    await db().flush()


async def _rendi_vigente(q: QuadroEconomico) -> None:
    if q.contratto_id is None:
        q.vigente = True
        return
    await db().execute(update(QuadroEconomico).where(QuadroEconomico.ente_id == ente_id(), QuadroEconomico.contratto_id == q.contratto_id, QuadroEconomico.id != q.id)
                       .values(vigente=False).execution_options(synchronize_session="fetch"))  # fmt: skip
    q.vigente = True


async def _quadro(quadro_id: str) -> QuadroEconomico:
    richiede_ente_nocobase()
    q = await db().get(QuadroEconomico, quadro_id)
    if q is None or q.ente_id != ente_id() or q.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Quadro economico non trovato")
    return q


async def _versione(q: QuadroEconomico) -> dict[str, Any]:
    if q.contratto_id is None:
        return next(x for x in await QD.quadri_liberi(db(), ente_id()) if x["id"] == q.id)
    return next(x for x in (await QD.quadri_di(db(), ente_id(), [q.contratto_id]))[q.contratto_id] if x["id"] == q.id)


def _riferimenti() -> dict[str, Any]:
    return {"tipi": Q.TIPI, "fasi": Q.FASI, "fonti": {Q.LAVORI: Q.FONTE_LAVORI, Q.SERVIZI_FORNITURE: Q.FONTE_SERVIZI}}


@bp.get("/quadri/liberi")
@richiede_voce(QUADRO, "mostra")
async def quadri_liberi():
    """I quadri scritti prima dell'appalto e non ancora collegati a un contratto."""
    return json({**_riferimenti(), "tipo_predefinito": Q.LAVORI, "quadri": [_vista(q) for q in await QD.quadri_liberi(db(), ente_id())]})


@bp.get("/quadri/modello")
@richiede_voce(QUADRO, "mostra")
async def modello_quadro():
    """Il modello Excel vuoto con tutte le voci: `tipo` = lavori o servizi_forniture."""
    tipo = request.args.get("tipo") or Q.LAVORI
    if tipo not in Q.TIPI:
        raise non_valido("Tipo di quadro non previsto")
    voci = Q.voci_predefinite(tipo)
    voci[0]["descrizione"] = Q.DA_AFFIDARE[tipo]
    contenuto = await asyncio.to_thread(QM.crea, {"tipo": tipo, "voci": voci}, None, intestazione())
    return allegato(contenuto, D.FORMATI["xlsx"], f"quadro_economico_{'lavori' if tipo == Q.LAVORI else 'servizi_e_forniture'}.xlsx")


@bp.post("/quadri/leggi-foglio")
@richiede_voce(QUADRO, "usa")
async def leggi_foglio():
    """Le voci di un foglio Excel (il modello compilato o uno dell'ufficio), da mostrare prima di creare il quadro."""
    voci, avvisi = await _voci_dal_foglio()
    if not any(v["contrattuale"] for v in voci):
        voci = [{**v, "contrattuale": v["sezione"] == "A" and v["codice"] != "A4"} for v in voci]
    return json({"voci": voci, "totali": Q.totali(voci), "avvisi": avvisi})


async def _voci_dal_foglio() -> tuple[list[dict[str, Any]], list[str]]:
    limite = min(impostazioni().upload_max_mb, 10) * 1024 * 1024
    contenuto = file_caricato().read(limite + 1)
    if len(contenuto) > limite:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Foglio troppo grande")
    try:
        return await asyncio.to_thread(QF.leggi_voci, contenuto)
    except ValueError as e:
        raise non_valido(str(e)) from e


@bp.post("/contratti/<int:contratto_id>/quadri")
@richiede_voce(QUADRO, "usa")
async def nuovo_quadro(contratto_id: int):
    """Nuova versione, che diventa quella vigente: copia di `da`, oppure con le `voci` date, oppure con le voci predefinite e gli
    importi che AURA conosce già."""
    dati = corpo(NuovoIn)
    richiede_ente_nocobase()
    contratto = (await dati_contratti(db_nocobase(), [contratto_id])).get(contratto_id)
    if contratto is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto non trovato")
    esistenti = (await QD.quadri_di(db(), ente_id(), [contratto_id])).get(contratto_id, [])
    origine = next((q for q in esistenti if q["id"] == dati.da), None)
    if dati.da and origine is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "La versione da copiare non c'è")
    tipo = dati.tipo or (origine or {}).get("tipo") or Q.tipo_predefinito(contratto["natura"])
    voci = _controlla(tipo, dati.fase, dati.voci)
    if voci is None:
        voci = origine["voci"] if origine else Q.precompila(contratto, await QD.proposta_di(db(), ente_id(), contratto), tipo, dati.fase)
    quante = sum(q["fase"] == dati.fase for q in esistenti)
    nome = dati.nome or {"variante": f"Variante n. {quante + 1}"}.get(dati.fase, Q.FASI[dati.fase].split(" (")[0])
    ultima = await db().scalar(select(func.max(QuadroEconomico.versione)).where(QuadroEconomico.ente_id == ente_id(), QuadroEconomico.contratto_id == contratto_id)) or 0
    q = QuadroEconomico(ente_id=ente_id(), contratto_id=contratto_id, versione=ultima + 1, nome=nome, tipo=tipo, fase=dati.fase, data=dati.data, atto=dati.atto or None,
                        importo_atto=dati.importo_atto, note=dati.note or None, creato_da=utente().username)  # fmt: skip
    db().add(q)
    await db().flush()
    await _scrivi_voci(q.id, voci)
    await _rendi_vigente(q)
    audit(db(), utente(), "quadro_economico", q.id, "CREATO", {"contratto_id": contratto_id, "fase": q.fase, "versione": q.versione, "da": dati.da})
    await db().commit()
    return json(_vista(await _versione(q))), HTTPStatus.CREATED


@bp.post("/quadri")
@richiede_voce(QUADRO, "usa")
async def nuovo_libero():
    """Un quadro prima dell'appalto, senza contratto: con le `voci` date o con quelle predefinite."""
    dati = corpo(LiberoIn)
    richiede_ente_nocobase()
    voci = _controlla(dati.tipo, dati.fase, dati.voci)
    if voci is None:
        voci = Q.voci_predefinite(dati.tipo)
        voci[0]["descrizione"] = Q.DA_AFFIDARE[dati.tipo]
    q = QuadroEconomico(ente_id=ente_id(), contratto_id=None, versione=1, nome=dati.nome or "Iniziale", tipo=dati.tipo, fase=dati.fase, data=dati.data, atto=dati.atto or None,
                        importo_atto=dati.importo_atto, note=dati.note or None, oggetto=dati.oggetto.strip(), cup=(dati.cup or "").strip().upper() or None,
                        creato_da=utente().username)  # fmt: skip
    db().add(q)
    await db().flush()
    await _scrivi_voci(q.id, voci)
    audit(db(), utente(), "quadro_economico", q.id, "CREATO", {"oggetto": q.oggetto})
    await db().commit()
    return json(_vista(await _versione(q))), HTTPStatus.CREATED


@bp.post("/quadri/<quadro_id>/collega")
@richiede_voce(QUADRO, "usa")
async def collega_quadro(quadro_id: str):
    """Il quadro scritto prima dell'appalto diventa una versione del contratto: la vigente, se il contratto non ne ha altre."""
    q = await _quadro(quadro_id)
    contratto_id = corpo(CollegaIn).contratto_id
    if q.contratto_id is not None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il quadro è già di un contratto")
    if contratto_id not in await dati_contratti(db_nocobase(), [contratto_id]):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto non trovato")
    esistenti = (await QD.quadri_di(db(), ente_id(), [contratto_id])).get(contratto_id, [])
    ultima = await db().scalar(select(func.max(QuadroEconomico.versione)).where(QuadroEconomico.ente_id == ente_id(), QuadroEconomico.contratto_id == contratto_id)) or 0
    q.contratto_id, q.versione, q.vigente = contratto_id, ultima + 1, not esistenti
    audit(db(), utente(), "quadro_economico", q.id, "COLLEGATO", {"contratto_id": contratto_id})
    await db().commit()
    return json(_vista(await _versione(q)))


@bp.put("/quadri/<quadro_id>")
@richiede_voce(QUADRO, "usa")
async def modifica_quadro(quadro_id: str):
    """Dati e voci della versione. Risposta con `avvisi` se una voce tolta era usata da qualche fattura."""
    q = await _quadro(quadro_id)
    dati = corpo(QuadroIn)
    voci = _controlla(dati.tipo, dati.fase, dati.voci)
    for k in ("nome", "tipo", "fase", "data", "importo_atto"):
        setattr(q, k, getattr(dati, k))
    q.atto, q.note = dati.atto or None, dati.note or None
    avvisi = []
    if voci is not None:
        await _scrivi_voci(q.id, voci)
        if q.vigente and q.contratto_id is not None:
            codici = {v["codice"] for v in voci}
            usate = {x for x in (await db().scalars(select(QuotaFattura.voce_quadro).where(QuotaFattura.contratto_id == q.contratto_id).distinct())).all() if x}
            if perse := sorted(usate - codici):
                avvisi.append(f"Ci sono fatture sulle voci {', '.join(perse)}, che il quadro non ha più: compaiono fra quelle senza voce")
    audit(db(), utente(), "quadro_economico", q.id, "MODIFICATO", {"totale": testo(Q.totali(voci)["totale"]) if voci is not None else None})
    await db().commit()
    return json({**_vista(await _versione(q)), "avvisi": avvisi})


@bp.post("/quadri/<quadro_id>/vigente")
@richiede_voce(QUADRO, "usa")
async def rendi_vigente(quadro_id: str):
    q = await _quadro(quadro_id)
    await _rendi_vigente(q)
    audit(db(), utente(), "quadro_economico", q.id, "VIGENTE", {"versione": q.versione})
    await db().commit()
    return json(_vista(await _versione(q)))


@bp.delete("/quadri/<quadro_id>")
@richiede_voce(QUADRO, "usa")
async def elimina_quadro(quadro_id: str):
    """Toglie una versione; se era la vigente torna valida la precedente."""
    q = await _quadro(quadro_id)
    q.eliminato_il, era = datetime.now().replace(microsecond=0), q.vigente
    q.vigente = False
    await db().flush()
    if era and q.contratto_id is not None:
        altra = (await db().scalars(select(QuadroEconomico).where(QuadroEconomico.ente_id == ente_id(), QuadroEconomico.contratto_id == q.contratto_id,
                                                                  QuadroEconomico.eliminato_il.is_(None)).order_by(QuadroEconomico.versione.desc()).limit(1))).first()  # fmt: skip
        if altra is not None:
            altra.vigente = True
    audit(db(), utente(), "quadro_economico", q.id, "ELIMINATO", {"versione": q.versione})
    await db().commit()
    return nessun_contenuto()


@bp.get("/quadri/<quadro_id>/esporta")
@richiede_voce(QUADRO, "usa")
async def esporta_quadro(quadro_id: str):
    """La versione in xlsx (con le formule, si può reimportare), ods o pdf; `confronto=1` aggiunge le differenze con la versione precedente."""
    q = await _quadro(quadro_id)
    questa = await _versione(q)
    contratto = {} if q.contratto_id is None else (await _situazione(q.contratto_id)).contratto
    nome = f"quadro_{contratto.get('codice') or q.contratto_id or 'iniziale'}_v{q.versione}"
    confronto = request.args.get("confronto") == "1" and q.contratto_id is not None
    if request.args.get("formato") == "xlsx" and not confronto:
        return allegato(await asyncio.to_thread(QM.crea, questa, contratto, intestazione()), D.FORMATI["xlsx"], f"{nome}.xlsx")
    altre = (await QD.quadri_di(db(), ente_id(), [q.contratto_id]))[q.contratto_id] if confronto else []
    prima = max((x for x in altre if x["versione"] < q.versione), key=lambda x: x["versione"], default=None)
    return await rispondi(QF.documento(questa, contratto, intestazione(), prima, vuote=request.args.get("formato") == "xlsx"), nome)


@bp.post("/quadri/<quadro_id>/importa")
@richiede_voce(QUADRO, "usa")
async def importa_quadro(quadro_id: str):
    """Voci da un foglio xlsx (`file`): senza `conferma=1` è un'anteprima con le differenze; con la conferma sostituisce le voci."""
    q = await _quadro(quadro_id)
    voci, avvisi = await _voci_dal_foglio()
    prima = await _versione(q)
    # il foglio di un altro programma può non dire quali voci sono affidate: restano quelle di prima
    note = {v["codice"]: v["contrattuale"] for v in prima["voci"]}
    if not any(v["contrattuale"] for v in voci):
        voci = [{**v, "contrattuale": note.get(v["codice"], v["sezione"] == "A")} for v in voci]
    esito = {"voci": voci, "totali": Q.totali(voci), "confronto": Q.confronta(prima["voci"], voci), "avvisi": avvisi, "applicata": False}
    if request.form.get("conferma") == "1":
        await _scrivi_voci(q.id, voci)
        audit(db(), utente(), "quadro_economico", q.id, "IMPORTATO", {"voci": len(voci)})
        await db().commit()
        esito["applicata"] = True
    return json(esito)
