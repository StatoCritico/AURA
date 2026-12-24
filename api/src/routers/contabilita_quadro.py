"""AURA – Contabilità: quadro economico, avanzamento e quadratura dei contratti (23/12/2026). Stesso blueprint delle fatture.
Calcoli in common/contabilita/quadro.py, letture in quadro_dati.py."""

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
from common.contabilita.contratti_dati import dati_contratti
from common.contabilita.documenti import Documento, Tabella
from common.contabilita.modelli import QuadroEconomico, QuotaFattura, VoceQuadro
from common.contabilita.numeri import somma, testo
from common.nocobase.modelli import FASI_CONTRATTO, Contratto, Operatore

SCHEDA = "contabilita.quadro"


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
        out = {i: s for i, s in out.items() if s.quadri or s.sal or s.quote or s.certificati or s.atti}
    return dict(sorted(out.items(), key=lambda x: (-(x[1].contratto["anno"] or 0), x[1].contratto["codice"] or "")))


def _voce_panoramica(s: Q.Situazione) -> dict[str, Any]:
    a, c = Q.avanzamento(s), s.contratto
    verifiche = Q.quadratura(s)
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
@richiede_voce(SCHEDA, "mostra")
async def scheda_contratto(contratto_id: int):
    """Versioni del quadro, avanzamento (contratto e OdL), voci, quadratura, certificati e fatture del contratto."""
    s = await _situazione(contratto_id)
    verifiche = Q.quadratura(s)
    c = s.contratto
    quadri = [_vista(q) for q in s.quadri]
    vigente = s.vigente
    precedente = max((q for q in s.quadri if vigente and q["versione"] < vigente["versione"]), key=lambda q: q["versione"], default=None)
    return json({
        "contratto": {k: c[k] for k in ("id", "codice", "titolo", "operatore", "importo", "stato", "accordo_quadro", "cig", "cup", "natura", "rup_email")},
        "tipo_predefinito": Q.tipo_predefinito(c["natura"]), "tipi": Q.TIPI, "fasi": Q.FASI, "fonti": {Q.LAVORI: Q.FONTE_LAVORI, Q.SERVIZI_FORNITURE: Q.FONTE_SERVIZI},
        "quadri": quadri, "avanzamento": Q.avanzamento(s), "voci": Q.per_voce(s), "quadratura": verifiche, "semaforo": Q.semaforo(verifiche),
        "tolleranza": s.tolleranza, "confronto": Q.confronta(precedente["voci"], vigente["voci"]) if precedente else None,
        "confronto_con": precedente["nome"] if precedente else None,
        "ordini": [{**o, "avanzamento": Q.avanzamento(s, o["id"])} for o in s.ordini],
        "certificati": [{k: x[k] for k in ("id", "numero", "data", "importo", "iva", "ritenuta", "sal_numero", "ordine_id")} for x in s.certificati],
        "fatture": [{**{k: q[k] for k in ("fattura_id", "numero", "data", "fornitore", "segno", "imponibile", "iva", "stato", "da_confermare", "certificato_id", "voce_quadro",
                                          "ordine_id", "proposta", "pagato", "data_scadenza")}, "stato_nome": STATI[q["stato"]]} for q in s.quote],
        "applicativi": s.applicativi, "accordo": s.accordo,
    })  # fmt: skip


@bp.get("/contratti/<int:contratto_id>/quadro/documento")
@richiede_voce(SCHEDA, "usa")
async def documento_avanzamento(contratto_id: int):
    s = await _situazione(contratto_id)
    return await rispondi(QF.documento_avanzamento(s, intestazione(), date.today()), f"avanzamento_{s.contratto['codice'] or contratto_id}")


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
    return next(x for x in (await QD.quadri_di(db(), ente_id(), [q.contratto_id]))[q.contratto_id] if x["id"] == q.id)


@bp.post("/contratti/<int:contratto_id>/quadri")
@richiede_voce(SCHEDA, "usa")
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


@bp.put("/quadri/<quadro_id>")
@richiede_voce(SCHEDA, "usa")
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
        if q.vigente:
            codici = {v["codice"] for v in voci}
            usate = {x for x in (await db().scalars(select(QuotaFattura.voce_quadro).where(QuotaFattura.contratto_id == q.contratto_id).distinct())).all() if x}
            if perse := sorted(usate - codici):
                avvisi.append(f"Ci sono fatture sulle voci {', '.join(perse)}, che il quadro non ha più: compaiono fra quelle senza voce")
    audit(db(), utente(), "quadro_economico", q.id, "MODIFICATO", {"totale": testo(Q.totali(voci)["totale"]) if voci is not None else None})
    await db().commit()
    return json({**_vista(await _versione(q)), "avvisi": avvisi})


@bp.post("/quadri/<quadro_id>/vigente")
@richiede_voce(SCHEDA, "usa")
async def rendi_vigente(quadro_id: str):
    q = await _quadro(quadro_id)
    await _rendi_vigente(q)
    audit(db(), utente(), "quadro_economico", q.id, "VIGENTE", {"versione": q.versione})
    await db().commit()
    return json(_vista(await _versione(q)))


@bp.delete("/quadri/<quadro_id>")
@richiede_voce(SCHEDA, "usa")
async def elimina_quadro(quadro_id: str):
    """Toglie una versione; se era la vigente torna valida la precedente."""
    q = await _quadro(quadro_id)
    q.eliminato_il, era = datetime.now().replace(microsecond=0), q.vigente
    q.vigente = False
    await db().flush()
    if era:
        altra = (await db().scalars(select(QuadroEconomico).where(QuadroEconomico.ente_id == ente_id(), QuadroEconomico.contratto_id == q.contratto_id,
                                                                  QuadroEconomico.eliminato_il.is_(None)).order_by(QuadroEconomico.versione.desc()).limit(1))).first()  # fmt: skip
        if altra is not None:
            altra.vigente = True
    audit(db(), utente(), "quadro_economico", q.id, "ELIMINATO", {"versione": q.versione})
    await db().commit()
    return nessun_contenuto()


@bp.get("/quadri/<quadro_id>/esporta")
@richiede_voce(SCHEDA, "usa")
async def esporta_quadro(quadro_id: str):
    """La versione in xlsx (si può reimportare), ods o pdf; `confronto=1` aggiunge le differenze con la versione precedente."""
    q = await _quadro(quadro_id)
    s = await _situazione(q.contratto_id)
    questa = next(x for x in s.quadri if x["id"] == q.id)
    prima = max((x for x in s.quadri if x["versione"] < q.versione), key=lambda x: x["versione"], default=None) if request.args.get("confronto") == "1" else None
    return await rispondi(QF.documento(questa, s.contratto, intestazione(), prima, vuote=request.args.get("formato") == "xlsx"), f"quadro_{s.contratto['codice'] or q.contratto_id}_v{q.versione}")


@bp.post("/quadri/<quadro_id>/importa")
@richiede_voce(SCHEDA, "usa")
async def importa_quadro(quadro_id: str):
    """Voci da un foglio xlsx (`file`): senza `conferma=1` è un'anteprima con le differenze; con la conferma sostituisce le voci."""
    q = await _quadro(quadro_id)
    limite = min(impostazioni().upload_max_mb, 10) * 1024 * 1024
    contenuto = file_caricato().read(limite + 1)
    if len(contenuto) > limite:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Foglio troppo grande")
    try:
        voci, avvisi = await asyncio.to_thread(QF.leggi_voci, contenuto)
    except ValueError as e:
        raise non_valido(str(e)) from e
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
