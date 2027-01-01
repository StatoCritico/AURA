"""AURA – Contabilità: computi in preparazione dal prezzario (25/12/2026), sul blueprint di contabilita_computi.py.

Conti, controlli e prospetti sono quelli dei file XPWE (common/contabilita/computo_bozza.py). Codice, testo, unità e prezzo delle voci
del prezzario si rileggono dal database a ogni salvataggio: quelli mandati dall'app non contano. Abbinamenti e scomposizione danno
solo proposte e non salvano nulla."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, date, datetime
from http import HTTPStatus
from typing import Any, Literal

import contabilita_lavori as L
from computi_comune import copia_classificazioni
from auth.gruppi import richiede_voce
from deps import audit, db, ente_id, impostazioni, risorse, utente
from flask import request
from pydantic import BaseModel, Field, ValidationError
from routers.contabilita_computi import NON_VALIDO, SCHEDA, _caricato, _file, bp, elenco, intero
from routers.contabilita_prezzari import _prezzario
from sqlalchemy import func, select, update
from web import ErroreApi, allegato, corpo, nessun_contenuto

from common import archivio
from common.contabilita import bozze_copia
from common.contabilita import classificazione as C
from common.contabilita import computo_bozza as B
from common.contabilita import computo_origini as O
from common.contabilita import controlli as K
from common.contabilita import documenti as D
from common.contabilita import planimetria as PL
from common.contabilita import prezzari as PZ
from common.contabilita import prospetti as P
from common.contabilita.certificati import per_json
from common.contabilita.modelli import COMPUTO, BozzaComputo, FileXpwe, Prezzario, VocePrezzario
from common.contabilita.numeri import d, testo
from common.contabilita.prezzari_lettura import INCIDENZE
from common.contabilita.xpwe import scrivi
from common.llm import testo_prompt

log = logging.getLogger("atti_api.contabilita")
TEMPO_MODELLO = 90
DOCUMENTI = ("computo", "elenco_prezzi", "manodopera")
V = VocePrezzario


class Misura(BaseModel):
    descrizione: str | None = Field(None, max_length=500)
    parti: str | None = Field(None, max_length=200)
    lunghezza: str | None = Field(None, max_length=200)
    larghezza: str | None = Field(None, max_length=200)
    altezza: str | None = Field(None, max_length=200)
    detrazione: bool = False
    origine: dict[str, Any] | None = None  # da un modello IFC o da una pianta (computo_origini.py): si conserva com'è


class VoceIn(BaseModel):
    voce_id: int | None = None  # prezzari_voci.id; vuoto: nuovo prezzo
    codice: str | None = Field(None, max_length=80)
    descrizione: str | None = Field(None, max_length=20000)
    um: str | None = Field(None, max_length=30)
    prezzo: str | None = Field(None, max_length=30)
    incidenze: dict[Literal["manodopera", "sicurezza", "materiali", "attrezzature"], str | None] | None = None  # di un nuovo prezzo, se si conoscono
    capitolo: str | None = Field(None, max_length=500)  # idem
    categoria: str | None = Field(None, max_length=255)
    sicurezza: bool = False
    quantita: str | None = Field(None, max_length=30)
    misure: list[Misura] = Field(default_factory=list, max_length=B.MAX_MISURE)
    da_verificare: bool = False
    motivo: str | None = Field(None, max_length=500)


class NuovaBozza(BaseModel):
    titolo: str = Field(min_length=1, max_length=255)
    oggetto: str | None = Field(None, max_length=1000)
    prezzario_id: str | None = None
    contratto_id: int | None = None
    ordine_id: str | None = None
    da: str | None = None  # bozza da copiare


class SalvaBozza(BaseModel):
    versione: int
    titolo: str = Field(min_length=1, max_length=255)
    oggetto: str | None = Field(None, max_length=1000)
    voci: list[VoceIn] = Field(max_length=B.MAX_VOCI)


class Intervento(BaseModel):
    testo: str = Field(min_length=5, max_length=4000)


async def _bozza(id_: str) -> BozzaComputo:
    return await L.riga(BozzaComputo, id_, "Computo in preparazione")


def _breve(b: BozzaComputo, prezzario: str | None) -> dict[str, Any]:
    return {"id": b.id, "titolo": b.titolo, "oggetto": b.oggetto, "contratto_id": b.contratto_id, "ordine_id": b.ordine_id, "prezzario_id": b.prezzario_id,
            "prezzario": prezzario, "totale": testo(b.totale), "numero_voci": len(b.dati.get("voci") or []), "versione": b.versione, "creato_da": b.creato_da,
            "modificato_il": b.updated_at.isoformat() if b.updated_at else None}  # fmt: skip


async def _documento(b: BozzaComputo):
    try:
        return await asyncio.to_thread(B.documento, b.dati, b.oggetto or b.titolo)
    except B.BozzaNonValida as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e


async def _intera(b: BozzaComputo) -> dict[str, Any]:
    p = await db().get(Prezzario, b.prezzario_id)
    return per_json({**_breve(b, p.nome if p else None), "voci": b.dati.get("voci") or [], **await asyncio.to_thread(B.riepiloga, b.dati, await _documento(b))})


async def _voci(ids: set[int], prezzario_id: str) -> dict[int, VocePrezzario]:
    out: dict[int, VocePrezzario] = {}
    tutti = sorted(ids)
    for i in range(0, len(tutti), 500):
        out |= {v.id: v for v in (await db().scalars(select(V).where(V.id.in_(tutti[i : i + 500]), V.prezzario_id == prezzario_id))).all()}
    return out


def _incidenze(valori: dict[str, str | None], n: int) -> dict[str, str | None]:
    out = {}
    for k, v in valori.items():
        try:
            p = d(v)
        except ValueError as e:
            raise ErroreApi(NON_VALIDO, f"Voce {n}, {k}: {e}") from e
        if p is not None and not 0 <= p <= 100:
            raise ErroreApi(NON_VALIDO, f"Voce {n}, {k}: è una percentuale fra 0 e 100")
        out[k] = testo(p)
    return out


def _misura(m: Misura) -> dict[str, Any]:
    origine = O.pulisci(m.origine)
    return m.model_dump(exclude_defaults=True, exclude={"origine"}) | ({"origine": origine} if origine else {})


async def _completa(voci: list[VoceIn], prezzario_id: str) -> dict[str, Any]:
    """Le voci come si salvano: quelle del prezzario con i suoi dati, le altre come nuovi prezzi."""
    del_prezzario = await _voci({v.voce_id for v in voci if v.voce_id is not None}, prezzario_id)
    codici = [v.codice.strip() for v in voci if v.voce_id is None and v.codice and v.codice.strip()]
    presenti = {c.casefold() for c in (await db().scalars(select(V.codice).where(V.prezzario_id == prezzario_id, V.codice.in_(codici)))).all()} if codici else set()
    out = []
    for n, v in enumerate(voci, 1):
        x = {"voce_id": v.voce_id, "categoria": (v.categoria or "").strip() or None, "sicurezza": v.sicurezza, "quantita": (v.quantita or "").strip() or None,
             "misure": [_misura(m) for m in v.misure], "da_verificare": v.da_verificare, "motivo": v.motivo if v.da_verificare else None}  # fmt: skip
        if v.voce_id is not None:
            p = del_prezzario.get(v.voce_id)
            if p is None:
                raise ErroreApi(NON_VALIDO, f"La voce {n} non è nel prezzario di questo computo: un computo usa un solo prezzario")
            x |= {"codice": p.codice, "descrizione": p.descrizione, "descrizione_ridotta": p.descrizione_ridotta, "um": p.um, "prezzo": testo(p.prezzo),
                  "incidenze": {k: testo(getattr(p, k)) for k in INCIDENZE}, "capitolo": p.capitolo}  # fmt: skip
        else:
            codice = (v.codice or "").strip()
            if not (v.descrizione or "").strip():
                raise ErroreApi(NON_VALIDO, f"Voce {n}: scrivi la descrizione")
            if codice.casefold() in presenti:
                raise ErroreApi(NON_VALIDO, f"Voce {n}: il codice {codice} è del prezzario. Scegli quella voce, o usa un altro codice per il nuovo prezzo")
            try:
                prezzo = d(v.prezzo)
            except ValueError as e:
                raise ErroreApi(NON_VALIDO, f"Voce {n}, prezzo: {e}") from e
            x |= {"codice": codice, "descrizione": v.descrizione.strip(), "um": (v.um or "").strip(), "prezzo": testo(prezzo)}
            if v.incidenze:
                x["incidenze"] = _incidenze(v.incidenze, n)
            if v.capitolo and v.capitolo.strip():
                x["capitolo"] = v.capitolo.strip()
        out.append(x)
    return {"voci": out}


@bp.get("/bozze")
@richiede_voce(SCHEDA, "mostra")
async def bozze():
    """Computi in preparazione del contratto (o OdL); senza contratto quelli che non ne indicano uno."""
    contratto_id = intero(request.args.get("contratto_id"))
    if contratto_id is None:
        righe = (await db().scalars(select(BozzaComputo).where(BozzaComputo.ente_id == ente_id(), BozzaComputo.contratto_id.is_(None), BozzaComputo.eliminato_il.is_(None))
                                    .order_by(BozzaComputo.updated_at.desc()).limit(200))).all()  # fmt: skip
    else:
        righe = await elenco(BozzaComputo, await L.ambito(contratto_id, request.args.get("ordine_id")), BozzaComputo.updated_at.desc())
    nomi = {i: n for i, n in (await db().execute(select(Prezzario.id, Prezzario.nome).where(Prezzario.id.in_({b.prezzario_id for b in righe})))).all()}
    return {"bozze": [_breve(b, nomi.get(b.prezzario_id)) for b in righe]}


@bp.post("/bozze")
@richiede_voce(SCHEDA, "usa")
async def nuova_bozza():
    m = corpo(NuovaBozza)
    a = await L.ambito(m.contratto_id, m.ordine_id) if m.contratto_id else None
    origine = await _bozza(m.da) if m.da else None
    p = await _prezzario(origine.prezzario_id if origine else m.prezzario_id)
    if not p.numero_voci:
        raise ErroreApi(NON_VALIDO, "Il prezzario scelto non ha voci")
    b = BozzaComputo(ente_id=ente_id(), contratto_id=a.contratto.id if a else None, ordine_id=a.ordine_id if a else None, prezzario_id=p.id, titolo=m.titolo.strip(),
                     oggetto=(m.oggetto or "").strip() or (origine.oggetto if origine else None), dati=bozze_copia.copia(origine.dati) if origine else {"voci": []},
                     totale=origine.totale if origine else None, versione=1, creato_da=utente().username)  # fmt: skip
    db().add(b)
    await db().flush()
    if origine:
        await copia_classificazioni(origine.id, C.BOZZA, b.id)
    audit(db(), utente(), "contab_bozze", b.id, "CREATA", {"titolo": b.titolo, "prezzario_id": p.id, "da": m.da})
    await db().commit()
    await db().refresh(b)
    return await _intera(b), HTTPStatus.CREATED


@bp.get("/bozze/<bozza_id>")
@richiede_voce(SCHEDA, "mostra")
async def leggi_bozza(bozza_id: str):
    return await _intera(await _bozza(bozza_id))


@bp.put("/bozze/<bozza_id>")
@richiede_voce(SCHEDA, "usa")
async def salva_bozza(bozza_id: str):
    """Salva tutte le voci. 409 se nel frattempo un altro ha salvato."""
    b, m = await _bozza(bozza_id), corpo(SalvaBozza)
    # oltre alle voci la bozza ha altri dati, che l'app non rimanda (per esempio le regole applicate): restano
    dati = {**b.dati, **await _completa(m.voci, b.prezzario_id)}
    try:
        doc = await asyncio.to_thread(B.documento, dati, m.oggetto)
    except B.BozzaNonValida as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e
    r = await db().execute(update(BozzaComputo).where(BozzaComputo.id == b.id, BozzaComputo.versione == m.versione).values(
        titolo=m.titolo.strip(), oggetto=(m.oggetto or "").strip() or None, dati=dati, totale=doc.totale(), versione=m.versione + 1, updated_at=func.now()
    ).execution_options(synchronize_session=False))  # fmt: skip
    if not r.rowcount:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il computo è stato salvato da un'altra finestra o da un collega: riaprilo prima di modificarlo")
    audit(db(), utente(), "contab_bozze", b.id, "MODIFICATA", {"voci": len(dati["voci"]), "totale": testo(doc.totale())})
    await db().commit()
    await db().refresh(b)
    return await _intera(b)


@bp.delete("/bozze/<bozza_id>")
@richiede_voce(SCHEDA, "usa")
async def elimina_bozza(bozza_id: str):
    b = await _bozza(bozza_id)
    b.eliminato_il = datetime.now(UTC).replace(tzinfo=None)
    audit(db(), utente(), "contab_bozze", b.id, "ELIMINATA", {"titolo": b.titolo})
    await db().commit()
    return nessun_contenuto()


# ------------------------------------------------------------------ proposte dal prezzario

_indici: dict[str, tuple[Any, B.Indice]] = {}  # l'ultimo prezzario usato: uno solo, per la memoria


async def _indice(p: Prezzario) -> B.Indice:
    versione = (p.updated_at, p.numero_voci, await db().scalar(select(func.max(V.id)).where(V.prezzario_id == p.id)))
    pronto = _indici.get(p.id)
    if pronto and pronto[0] == versione:
        return pronto[1]
    righe = (await db().execute(select(V.id, V.chiave, V.descrizione, V.capitolo, V.um).where(V.prezzario_id == p.id))).all()
    x = await asyncio.to_thread(B.indicizza, righe)
    _indici.clear()
    _indici[p.id] = (versione, x)
    return x


async def _proposte(b: BozzaComputo, righe: list[B.Lavorazione]) -> dict[str, Any]:
    indice = await _indice(await _prezzario(b.prezzario_id))
    proposte = await asyncio.to_thread(B.abbina, righe, indice)
    voci = await _voci({c[0] for p in proposte for c in p.candidati}, b.prezzario_id)
    return per_json({"esiti": B.ESITI, "proposte": [
        {"descrizione": p.lavorazione.descrizione, "codice": p.lavorazione.codice, "um": p.lavorazione.um, "quantita": testo(p.lavorazione.quantita),
         "categoria": p.lavorazione.categoria, "ricerca": p.lavorazione.ricerca, "misure": p.lavorazione.misure, "note": p.lavorazione.note, "esito": p.esito,
         "candidati": [{**PZ.voce_out(voci[i], False), "somiglianza": round(s * 100), "um_uguale": u} for i, s, u in p.candidati if i in voci]} for p in proposte]})  # fmt: skip


@bp.post("/bozze/<bozza_id>/abbina")
@richiede_voce(SCHEDA, "usa")
async def abbina_elenco(bozza_id: str):
    """Lavorazioni di un foglio (`file`: xlsx, xls, ods, csv) con le voci candidate del prezzario del computo. Non salva nulla."""
    b = await _bozza(bozza_id)
    contenuto, nome = _caricato()
    try:
        righe = await asyncio.to_thread(B.leggi_elenco, contenuto, nome)
    except B.BozzaNonValida as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e
    return await _proposte(b, righe)


@bp.post("/bozze/<bozza_id>/scomponi")
@richiede_voce(SCHEDA, "usa")
async def scomponi(bozza_id: str):
    """Le lavorazioni di un intervento descritto a parole, dal modello linguistico, con le voci candidate. Non salva nulla."""
    b, m = await _bozza(bozza_id), corpo(Intervento)
    llm = risorse().llm
    if llm is None:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "Il modello di intelligenza artificiale non è configurato: cerca le voci a mano o carica un elenco")
    id_ = b.id
    await db().commit()  # il modello può metterci molto: niente transazione aperta
    try:
        righe = await asyncio.wait_for(B.scomponi(llm, m.testo, testo_prompt), TEMPO_MODELLO)
    except Exception as e:  # noqa: BLE001 - tempo scaduto, modello fermo o risposta non valida
        log.info("Intervento non scomposto: %s", type(e).__name__)
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, "Il modello non ha risposto: riprova fra poco, o cerca le voci a mano") from e
    if not righe:
        raise ErroreApi(NON_VALIDO, "Dal testo non risulta un intervento: descrivi che cosa si fa e dove")
    return await _proposte(await _bozza(id_), righe)


class Correzione(BaseModel):
    """Di un locale (nome, altezza, bagno) o di un'apertura (larghezza, altezza)."""

    nome: str | None = Field(None, max_length=80)
    altezza: float | None = Field(None, gt=0.2, le=15)
    larghezza: float | None = Field(None, gt=0.2, le=15)
    bagno: bool | None = None
    escluso: bool = False


class Misurazione(BaseModel):
    ruoli: dict[str, str] = Field(default_factory=dict, max_length=2000)
    unita: Literal["mm", "cm", "m"] | None = None
    lavori: list[str] = Field(default_factory=list, max_length=len(PL.LAVORI))
    ricerche: dict[str, str] = Field(default_factory=dict, max_length=len(PL.LAVORI))
    locali: dict[str, Correzione] = Field(default_factory=dict, max_length=5000)
    aperture: dict[str, Correzione] = Field(default_factory=dict, max_length=10000)
    altezza: float = Field(3.0, gt=1, le=15)
    altezza_porte: float = Field(2.1, gt=1, le=10)
    altezza_finestre: float = Field(1.4, gt=0.2, le=10)
    davanzale: float = Field(1.0, ge=0, le=5)
    altezza_rivestimento: float = Field(2.0, ge=0, le=15)
    muro_esterno: float = Field(0.3, gt=0.02, le=2)
    riquadrature: bool = False


@bp.post("/bozze/<bozza_id>/planimetria")
@richiede_voce(SCHEDA, "usa")
async def planimetria(bozza_id: str):
    """Una pianta in DXF (`file`, `scelte` JSON come Misurazione). Senza `lavori`: i layer, i locali e le aperture letti. Con `lavori`: le
    lavorazioni con le misure e le voci candidate. Il file non si archivia e non si salva nulla."""
    b = await _bozza(bozza_id)
    contenuto, _ = _caricato()
    try:
        m = Misurazione.model_validate_json(request.form.get("scelte") or "{}")
    except ValidationError as e:
        campo = ".".join(map(str, e.errors()[0]["loc"]))
        raise ErroreApi(NON_VALIDO, f"Valore non ammesso: {campo}") from e
    try:
        letta = await asyncio.to_thread(PL.leggi, contenuto, m.ruoli, m.unita)
        if not m.lavori:
            return {**letta.json(), "lavori": {k: {"nome": n, "ricerca": r, "um": u} for k, (n, r, u, _) in PL.LAVORI.items()}}
        par = PL.Parametri(**{k: getattr(m, k) for k in ("altezza", "altezza_porte", "altezza_finestre", "davanzale", "altezza_rivestimento", "muro_esterno", "riquadrature")})
        righe = await asyncio.to_thread(PL.quantita, letta, m.lavori, par, {k: v.model_dump(exclude_none=True) for k, v in m.locali.items()},
                                        {k: v.model_dump(exclude_none=True) for k, v in m.aperture.items()}, m.ricerche)  # fmt: skip
    except B.BozzaNonValida as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e
    if not righe:
        raise ErroreApi(NON_VALIDO, "Con queste scelte non c'è nulla da misurare: controlla i ruoli dei layer")
    return await _proposte(b, righe)


# ------------------------------------------------------------------ documenti e archiviazione


async def _contesto(b: BozzaComputo) -> P.Contesto:
    doc = await _documento(b)
    if not doc.voci:
        raise ErroreApi(NON_VALIDO, "Il computo non ha ancora voci")
    c = P.Contesto(doc, doc.voci, dati=[("Oggetto", b.oggetto or b.titolo)], intestazione=L.intestazione(), nome_file=b.titolo)
    if b.contratto_id:
        c.dati = await L.dati_testata(await L.ambito(b.contratto_id, b.ordine_id)) + c.dati
    p = await db().get(Prezzario, b.prezzario_id)
    c.dati.append(("Prezzario", p.nome if p else None))
    return c


@bp.get("/bozze/<bozza_id>/documenti/<nome>")
@richiede_voce(SCHEDA, "usa")
async def documento_bozza(bozza_id: str, nome: str):
    """Prospetto: computo, elenco_prezzi, manodopera (`formato` pdf, xlsx, ods), oppure `misure` con le righe di misura."""
    b = await _bozza(bozza_id)
    if nome not in (*DOCUMENTI, "misure"):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Prospetto non previsto")
    formato, c = L.formato_chiesto(), await _contesto(b)
    doc = P.computo_con_misure(c) if nome == "misure" else P.COSTRUTTORI[nome](c)
    doc.note = [P.AVVERTENZA_BOZZA if n == P.AVVERTENZA else n for n in doc.note]
    return allegato(await L.converti(doc, formato), D.FORMATI[formato], f"{L.nome_sicuro(doc.titolo, b.titolo)}.{formato}")


@bp.get("/bozze/<bozza_id>/xpwe")
@richiede_voce(SCHEDA, "usa")
async def xpwe_bozza(bozza_id: str):
    b = await _bozza(bozza_id)
    c = await _contesto(b)
    return allegato(await asyncio.to_thread(scrivi, c.doc), "application/xml", f"{L.nome_sicuro(b.titolo)}.xpwe")


@bp.post("/bozze/<bozza_id>/archivia")
@richiede_voce(SCHEDA, "usa")
async def archivia_bozza(bozza_id: str):
    """La bozza com'è adesso diventa un file XPWE fra i file del contratto; la bozza resta. Con errori nei controlli non si archivia."""
    b = await _bozza(bozza_id)
    c = await _contesto(b)
    riepilogo_bozza = await asyncio.to_thread(B.riepiloga, b.dati, c.doc)
    if errori := [a for a in riepilogo_bozza["avvisi"] if a["gravita"] == K.ERRORE]:
        raise ErroreApi(NON_VALIDO, f"Prima correggi: voce {errori[0]['voce'] or '–'}, {errori[0]['messaggio']}" + (f" (e altri {len(errori) - 1})" if len(errori) > 1 else ""))
    contenuto = await asyncio.to_thread(scrivi, c.doc)
    nome = f"{L.nome_sicuro(b.titolo)}.xpwe"
    arch = await asyncio.to_thread(archivio.salva, impostazioni().archivio_dir, contenuto, nome)
    riepilogo, avvisi = await asyncio.to_thread(P.riepilogo, c.doc), riepilogo_bozza["avvisi"]
    f = FileXpwe(ente_id=ente_id(), contratto_id=b.contratto_id, ordine_id=b.ordine_id, tipo=COMPUTO, titolo=f"{b.titolo} (v{b.versione})"[:255], nome_file=nome,
                 percorso=arch.percorso, sha256=arch.sha256, dimensione=arch.dimensione, data_documento=date.today(), totale=riepilogo["totale"],
                 riepilogo=per_json(riepilogo), avvisi=per_json(avvisi), creato_da=utente().username)  # fmt: skip
    db().add(f)
    await db().flush()
    await copia_classificazioni(b.id, C.FILE, f.id)  # TOL e categorie SOA confermate restano con il computo
    audit(db(), utente(), "contab_file", f.id, "CARICATO", {"nome": nome, "contratto_id": f.contratto_id, "da_bozza": b.id, "totale": str(f.totale)})
    await db().commit()
    await db().refresh(f)
    return {"file": _file(f)}, HTTPStatus.CREATED
