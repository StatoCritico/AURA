"""Procedimento → Esecuzione → Materiali e CAM (progettazione/aura_esecuzione_materiali_sicurezza.md). Tutto sotto /api/v1/esecuzione/materiali.

    GET  /<contratto>                      registro dei materiali, documenti e che cosa manca
    GET  /<contratto>/voci?q=              voci dei computi del contratto da collegare
    POST /<contratto>/registro; PUT, DELETE /<contratto>/registro/<materiale>
    POST /<contratto>/registro/<materiale>/documenti      modulo con il file (campo `file`)
    PUT, DELETE /<contratto>/documenti/<documento>; GET .../file
    GET  /<contratto>/cam                  criteri dell'edizione scelta; PUT /<contratto>/cam/edizione
    PUT  /<contratto>/cam/criteri/<codice>; POST .../documenti
    GET  /<contratto>/cam/esporta?formato= tabella di verifica: xlsx, ods, csv o pdf

Letture con «Mostra» su tutti i contratti; scritture con «Usa» e solo sui contratti visibili all'utente, come in Procedimento."""

from __future__ import annotations

from datetime import date
from http import HTTPStatus
from typing import Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import select

import esecuzione_documenti as ED
from auth.gruppi import richiede_voce, verifica_voce
from common import gruppi as G
from common.contabilita import documenti as D
from common.contabilita.modelli import BozzaComputo, FileXpwe
from common.esecuzione import materiali as M
from common.esecuzione.modelli_materiali import CamContratto, CamVerifica, Materiale
from deps import audit, db, ente, ente_id, utente
from web import ErroreApi, allegato_foglio, corpo, modulo

bp = Blueprint("esecuzione_materiali", __name__, url_prefix="/api/v1/esecuzione/materiali")
AMBITI = ("materiale", "cam")
MAX_VOCI = 40


def _scheda(livello: str = G.MOSTRA):
    return richiede_voce("procedimento", livello, scheda=lambda _k: "esecuzione")


# --------------------------------------------------------------------------- registro


async def _registro(d: ED.PR.Dati) -> dict[str, Any]:
    oggi, docs = date.today(), await ED.documenti(d.c.id, "materiale")
    elenco = []
    for m in await ED.righe(Materiale, d.c.id):
        suoi = [x for x in docs if x.oggetto_id == m.id]
        elenco.append({k: getattr(m, k) for k in ("id", "nome", "fornitore", "marca_modello", "voce_codice", "voce_descrizione", "voce_fonte", "richiesta_il", "esito",
                                                  "motivo", "deciso_da", "deciso_il", "posa_dove", "posa_il", "note", "versione", "modificato_da")}
                      | {"documenti_richiesti": m.documenti_richiesti or [], "esito_nome": M.ESITI.get(m.esito, m.esito), "documenti": [ED.vista(x) for x in suoi],
                         "controllo": M.valuta(m, suoi, oggi)})  # fmt: skip
    conta = {k: sum(1 for m in elenco if m["esito"] == k) for k in M.ESITI}
    return ED.testata(d) | {"materiali": elenco, "riepilogo": conta | {"totale": len(elenco), "da_sistemare": sum(1 for m in elenco if not m["controllo"]["completo"])},
                            "esiti": M.ESITI, "tipi_documento": M.DOCUMENTI, "richiesti_predefiniti": list(M.RICHIESTI), "riferimento": M.RIFERIMENTO,
                            "modificabile": await ED.modificabile(d)}  # fmt: skip


@bp.get("/<int:contratto_id>")
@_scheda()
async def registro(contratto_id: int):
    return await _registro(await ED.contratto(contratto_id))


class VoceRif(BaseModel):
    tipo: Literal["bozza", "file"]
    id: str = Field(max_length=36)
    numero: int = Field(ge=1)


class MaterialeIn(BaseModel):
    nome: str = Field(min_length=1, max_length=255)
    fornitore: str | None = Field(None, max_length=200)
    marca_modello: str | None = Field(None, max_length=255)
    voce: VoceRif | None = None  # voce nuova; senza `voce` resta quella che c'è
    togli_voce: bool = False
    richiesta_il: date | None = None
    esito: Literal["in_esame", "accettato", "accettato_prescrizioni", "rifiutato"] = "in_esame"
    motivo: str | None = Field(None, max_length=2000)
    deciso_da: str | None = Field(None, max_length=150)
    deciso_il: date | None = None
    documenti_richiesti: list[str] = Field(default_factory=lambda: list(M.RICHIESTI), max_length=len(M.DOCUMENTI))
    posa_dove: str | None = Field(None, max_length=500)
    posa_il: date | None = None
    note: str | None = Field(None, max_length=5000)


class MaterialeModifica(MaterialeIn):
    versione: int


async def _voci_computo(d: ED.PR.Dati) -> list[dict[str, Any]]:
    """Le voci di tutti i computi del contratto (in preparazione e archiviati), come sono scritte lì."""
    import contabilita_lavori as LAV

    await verifica_voce("contabilita.computi", G.MOSTRA)
    out = []
    for b in await db().scalars(select(BozzaComputo).where(BozzaComputo.ente_id == ente_id(), BozzaComputo.contratto_id == d.c.id, BozzaComputo.eliminato_il.is_(None))):
        out += [{"tipo": "bozza", "id": b.id, "numero": n, "titolo": b.titolo, "codice": v.get("codice"), "descrizione": v.get("descrizione_ridotta") or v.get("descrizione"),
                 "um": v.get("um"), "_testo": v.get("descrizione")} for n, v in enumerate((b.dati or {}).get("voci") or [], 1)]  # fmt: skip
    for f in await db().scalars(select(FileXpwe).where(FileXpwe.ente_id == ente_id(), FileXpwe.contratto_id == d.c.id, FileXpwe.eliminato_il.is_(None))):
        try:
            doc = await LAV.documento(f)
        except ErroreApi:  # un file illeggibile o perso non blocca gli altri
            continue
        for n, v in enumerate(doc.voci, 1):
            if (e := doc.voce_elenco(v.voce_id)) is not None:
                out.append({"tipo": "file", "id": f.id, "numero": n, "titolo": f.titolo or f.nome_file, "codice": e.codice, "descrizione": e.descrizione_ridotta or e.descrizione,
                            "um": e.um, "_testo": e.descrizione})  # fmt: skip
    return out


@bp.get("/<int:contratto_id>/voci")
@_scheda()
async def voci(contratto_id: int):
    d = await ED.contratto(contratto_id)
    parole = (request.args.get("q") or "").casefold().split()[:8]
    tutte = await _voci_computo(d)
    trovate = [v for v in tutte if all(p in f"{v['codice']} {v['descrizione']} {v['_testo']}".casefold() for p in parole)]
    return {"voci": [{k: str(x)[:300] if k == "descrizione" and x else x for k, x in v.items() if k != "_testo"} for v in trovate[:MAX_VOCI]], "totale": len(trovate), "nel_contratto": len(tutte)}


async def _valori(d: ED.PR.Dati, m: MaterialeIn) -> dict[str, Any]:
    if not m.nome.strip():
        ED.errore("Scrivi il nome del materiale")
    if set(m.documenti_richiesti) - set(M.DOCUMENTI):
        ED.errore("Tipo di documento non previsto")
    if m.richiesta_il and m.richiesta_il > date.today():
        ED.errore("La data della richiesta è nel futuro")
    ED.errore(M.errore_decisione(m.esito, m.motivo, m.deciso_da, m.deciso_il, m.richiesta_il, date.today()))
    v = m.model_dump(exclude={"voce", "togli_voce", "versione"}) | {"nome": m.nome.strip(), "documenti_richiesti": list(dict.fromkeys(m.documenti_richiesti))}
    if m.esito == M.IN_ESAME:  # tornando in esame la decisione vecchia non resta scritta
        v |= {"motivo": None, "deciso_da": None, "deciso_il": None}
    if m.voce:
        x = next((x for x in await _voci_computo(d) if (x["tipo"], x["id"], x["numero"]) == (m.voce.tipo, m.voce.id, m.voce.numero)), None)
        if x is None:
            ED.errore("La voce non è nei computi di questo contratto: cercala di nuovo")
        v |= {"voce_codice": (x["codice"] or "")[:80] or None, "voce_descrizione": (x["descrizione"] or "")[:500] or None,
              "voce_fonte": {k: x[k] for k in ("tipo", "id", "numero", "titolo")}}  # fmt: skip
    elif m.togli_voce:
        v |= {"voce_codice": None, "voce_descrizione": None, "voce_fonte": None}
    return v


@bp.post("/<int:contratto_id>/registro")
@_scheda(G.USA)
async def nuovo_materiale(contratto_id: int):
    """Aggiunge un materiale al registro."""
    m = corpo(MaterialeIn)
    d = await ED.contratto(contratto_id, scrivi=True)
    x = Materiale(ente_id=ente_id(), contratto_id=d.c.id, creato_da=utente().username[:150], modificato_da=utente().username[:150], **await _valori(d, m))
    db().add(x)
    await db().flush()
    audit(db(), utente(), "esec_materiali", x.id, "CREA", {"contratto_id": d.c.id, "nome": x.nome, "esito": x.esito})
    await db().commit()
    return await _registro(d) | {"nuovo": x.id}, HTTPStatus.CREATED


@bp.put("/<int:contratto_id>/registro/<materiale_id>")
@_scheda(G.USA)
async def modifica_materiale(contratto_id: int, materiale_id: str):
    """Modifica un materiale o scrive la decisione sull'accettazione."""
    m = corpo(MaterialeModifica)
    d = await ED.contratto(contratto_id, scrivi=True)
    x = await ED.riga(Materiale, materiale_id, d.c.id, "Materiale")
    prima = x.esito
    await ED.aggiorna(x, m.versione, await _valori(d, m))
    audit(db(), utente(), "esec_materiali", x.id, "MODIFICA", {"contratto_id": d.c.id, "esito": m.esito, "esito_prima": prima})
    await db().commit()
    return await _registro(d)


@bp.delete("/<int:contratto_id>/registro/<materiale_id>")
@_scheda(G.USA)
async def elimina_materiale(contratto_id: int, materiale_id: str):
    d = await ED.contratto(contratto_id, scrivi=True)
    x = await ED.riga(Materiale, materiale_id, d.c.id, "Materiale")
    return await ED.elimina(x, "esec_materiali", {"nome": x.nome, "esito": x.esito}, "materiale")


@bp.post("/<int:contratto_id>/registro/<materiale_id>/documenti")
@_scheda(G.USA)
async def carica_documento(contratto_id: int, materiale_id: str):
    """Carica o registra un documento del materiale."""
    m = modulo(ED.DocumentoIn)
    d = await ED.contratto(contratto_id, scrivi=True)
    x = await ED.riga(Materiale, materiale_id, d.c.id, "Materiale")
    await ED.carica(d, m, request.files.get("file"), "materiale", x.id, M.DOCUMENTI, "Materiali")
    return await _registro(d), HTTPStatus.CREATED


@bp.put("/<int:contratto_id>/documenti/<documento_id>")
@_scheda(G.USA)
async def modifica_documento(contratto_id: int, documento_id: str):
    """Corregge i dati di un documento, per esempio la scadenza."""
    m = corpo(ED.DocumentoModifica)
    d = await ED.contratto(contratto_id, scrivi=True)
    await ED.modifica(d.c.id, documento_id, m, AMBITI, M.DOCUMENTI)
    return {"fatto": True}


@bp.delete("/<int:contratto_id>/documenti/<documento_id>")
@_scheda(G.USA)
async def elimina_documento(contratto_id: int, documento_id: str):
    d = await ED.contratto(contratto_id, scrivi=True)
    return await ED.togli(d.c.id, documento_id, AMBITI)


@bp.get("/<int:contratto_id>/documenti/<documento_id>/file")
@_scheda()
async def file_documento(contratto_id: int, documento_id: str):
    return await ED.scarica(await ED.contratto(contratto_id), documento_id, AMBITI)


# --------------------------------------------------------------------------- criteri ambientali minimi


async def _cam(d: ED.PR.Dati) -> dict[str, Any]:
    scelta = (await ED.righe(CamContratto, d.c.id) or [None])[0]
    proposta, spiegazione = M.proposta(d.affidamento.data)
    out = ED.testata(d) | {"edizioni": M.edizioni(), "proposta": proposta, "proposta_motivo": spiegazione, "scelta": None, "criteri": [], "avanzamento": None, "prove": [],
                           "edizione": None, "tipi_documento": M.DOCUMENTI, "modificabile": await ED.modificabile(d)}  # fmt: skip
    if scelta is None:
        return out
    out["scelta"] = {"edizione": scelta.edizione, "motivo": scelta.motivo, "versione": scelta.versione, "scelta_da": scelta.modificato_da, "scelta_il": scelta.updated_at.date()}
    e = M.edizione(scelta.edizione)
    if e is None:
        return out
    docs = await ED.documenti(d.c.id, *AMBITI)
    risposte = {r.criterio: r for r in await ED.righe(CamVerifica, d.c.id, CamVerifica.edizione == scelta.edizione)}
    criteri = M.tabella(e, risposte, {x.id: x for x in docs})
    materiali = {m.id: m.nome for m in await ED.righe(Materiale, d.c.id)}
    prove = [ED.vista(x) | {"di": f"criterio {x.oggetto_id}" if x.ambito == "cam" else materiali[x.oggetto_id]} for x in docs if x.ambito == "cam" or x.oggetto_id in materiali]
    return out | {"criteri": criteri, "avanzamento": M.avanzamento(criteri), "prove": prove, "edizione": {k: v for k, v in e.items() if k not in ("criteri", "gruppi")}}


@bp.get("/<int:contratto_id>/cam")
@_scheda()
async def cam(contratto_id: int):
    return await _cam(await ED.contratto(contratto_id))


class EdizioneIn(BaseModel):
    edizione: str = Field(max_length=20)
    motivo: str | None = Field(None, max_length=500)
    versione: int = 0  # 0: il contratto non ne ha ancora una


@bp.put("/<int:contratto_id>/cam/edizione")
@_scheda(G.USA)
async def scegli_edizione(contratto_id: int):
    """Fissa l'edizione dei CAM del contratto. Cambiarla vuole il motivo; le verifiche fatte con l'altra restano."""
    m = corpo(EdizioneIn)
    d = await ED.contratto(contratto_id, scrivi=True)
    if M.edizione(m.edizione) is None:
        ED.errore("Edizione dei CAM non in archivio")
    motivo = (m.motivo or "").strip() or None
    if m.versione and motivo is None:
        ED.errore("Scrivi perché cambi l'edizione")
    await ED.nuova_o_aggiorna(CamContratto, {"contratto_id": d.c.id}, m.versione, {"edizione": m.edizione, "motivo": motivo})
    audit(db(), utente(), "esec_cam_contratti", d.id, "EDIZIONE", {"edizione": m.edizione, "motivo": motivo})
    await db().commit()
    return await _cam(d)


class CriterioIn(BaseModel):
    applicabile: bool | None = None
    motivo: str | None = Field(None, max_length=1000)
    verificato: bool = False
    prova: str | None = Field(None, max_length=1000)
    prova_documento_id: str | None = Field(None, max_length=36)
    versione: int = 0


async def _criterio(d: ED.PR.Dati, codice: str) -> str:
    """L'edizione del contratto, se il criterio ne fa parte."""
    scelta = (await ED.righe(CamContratto, d.c.id) or [None])[0]
    if scelta is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Prima scegli l'edizione dei CAM di questo contratto")
    if codice not in {c["codice"] for c in (M.edizione(scelta.edizione) or {}).get("criteri", [])}:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Criterio non presente nell'edizione scelta")
    return scelta.edizione


@bp.put("/<int:contratto_id>/cam/criteri/<codice>")
@_scheda(G.USA)
async def verifica_criterio(contratto_id: int, codice: str):
    """Scrive se il criterio si applica, se è verificato e con quale prova."""
    m = corpo(CriterioIn)
    d = await ED.contratto(contratto_id, scrivi=True)
    edizione = await _criterio(d, codice)
    ED.errore(M.errore_verifica(m.applicabile, m.motivo, m.verificato, m.prova, m.prova_documento_id))
    if m.prova_documento_id:
        x = await ED.riga(ED.Documento, m.prova_documento_id, d.c.id, "Documento")
        if x.ambito not in AMBITI:
            ED.errore("Come prova si collega un documento dei materiali o dei CAM")
    chiave = {"contratto_id": d.c.id, "edizione": edizione, "criterio": codice}
    prima = (await db().scalars(select(CamVerifica).filter_by(ente_id=ente_id(), **chiave))).first()
    # chi e quando restano finché non cambia la prova
    gia = prima is not None and prima.verificato and (prima.prova, prima.prova_documento_id) == (m.prova, m.prova_documento_id)
    valori = m.model_dump(exclude={"versione"}) | {
        "verificato_il": (prima.verificato_il if gia else date.today()) if m.verificato else None,
        "verificato_da": (prima.verificato_da if gia else utente().username[:150]) if m.verificato else None}  # fmt: skip
    await ED.nuova_o_aggiorna(CamVerifica, chiave, m.versione, valori)
    audit(db(), utente(), "esec_cam_verifiche", d.id, "VERIFICA", {"edizione": edizione, "criterio": codice, "applicabile": m.applicabile, "verificato": m.verificato})
    await db().commit()
    return await _cam(d)


@bp.post("/<int:contratto_id>/cam/criteri/<codice>/documenti")
@_scheda(G.USA)
async def carica_prova(contratto_id: int, codice: str):
    """Carica un documento di prova per un criterio (il collegamento si fa salvando il criterio)."""
    m = modulo(ED.DocumentoIn)
    d = await ED.contratto(contratto_id, scrivi=True)
    await _criterio(d, codice)
    x = await ED.carica(d, m, request.files.get("file"), "cam", codice, M.DOCUMENTI, "CAM")
    return ED.vista(x), HTTPStatus.CREATED


COLONNE = [("Criterio", "codice"), ("Titolo", "titolo"), ("Gruppo", "gruppo_nome"), ("Compete a", "compete_nome"), ("Che cosa si verifica", "verifica"), ("Documento di prova", "prova"),
           ("Stato", "stato"), ("Motivo", "motivo"), ("Prova", None), ("Verificato il", "verificato_il"), ("Verificato da", "verificato_da"), ("Riferimento", "riferimento"),
           ("Confrontato con il decreto", None), ("Nota", "nota")]  # fmt: skip


@bp.get("/<int:contratto_id>/cam/esporta")
@_scheda(G.USA)
async def esporta_cam(contratto_id: int):
    """La tabella di verifica dei CAM da scaricare."""
    from contabilita_lavori import converti

    d = await ED.contratto(contratto_id)
    r = await _cam(d)
    if r["edizione"] is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Prima scegli l'edizione dei CAM di questo contratto")

    def cella(c: dict[str, Any], titolo: str, campo: str | None) -> Any:
        if titolo == "Prova":
            return "; ".join(x for x in (c["prova_documento"], c["prova_testo"]) if x) or None
        return c[campo] if campo else ("No" if c["da_verificare"] else "Sì")

    formato, nome = request.args.get("formato") or "xlsx", f"CAM {d.c.codice or d.id}"
    audit(db(), utente(), "esec_cam_verifiche", d.id, "ESPORTA", {"formato": formato})
    await db().commit()
    if formato != "pdf":
        return allegato_foglio([t for t, _ in COLONNE], [[cella(c, t, k) for t, k in COLONNE] for c in r["criteri"]], nome, formato if formato in ("xlsx", "ods", "csv") else None, "CAM")
    from web import allegato

    a, e = r["avanzamento"], r["edizione"]
    scelte = [x for x in COLONNE if x[0] in ("Criterio", "Titolo", "Compete a", "Documento di prova", "Stato", "Motivo", "Prova", "Verificato il")]
    doc = D.Documento(
        "Verifica dei criteri ambientali minimi", [("Contratto", " – ".join(x for x in (d.c.codice, d.c.titolo) if x)), ("Impresa", d.operatore.denominazione if d.operatore else None),
        ("Edizione", f"{e['titolo']} ({e['pubblicazione']})"), ("Completato", f"{a['percentuale']}%: {a['fatti']} criteri su {a['totale']}")],
        [D.Tabella([(t, "data" if t == "Verificato il" else "testo") for t, _ in scelte], [[cella(c, t, k) for t, k in scelte] for c in r["criteri"] if c["conta"]],
                   larghezze=[9, 28, 14, 34, 16, 24, 28, 12])],
        ["Titoli e indicazioni sono di AURA e non sostituiscono il decreto.", *([f"{n} criteri non sono ancora stati confrontati con il testo del decreto."] if (n := sum(1 for c in r["criteri"] if c["conta"] and c["da_verificare"])) else [])],
        intestazione=ente().nome, orizzontale=True, foglio="CAM")  # fmt: skip
    return allegato(await converti(doc, "pdf"), "application/pdf", f"{nome}.pdf")
