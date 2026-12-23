"""Corrispondenza dei contratti e protocollo informatico (progettazione/aura_corrispondenza.md).

    GET  /api/v1/corrispondenza?contratto_id=&verso=E|U|I|?&dal=&al=&testo=&da_verificare=1&escluse=1&formato=json|csv
    GET  /api/v1/corrispondenza/contratti                      contratti con corrispondenza visibile
    PUT  /api/v1/corrispondenza/<id>                           correzioni, nota, «non è corrispondenza»
    GET  /api/v1/corrispondenza/documenti/<id>/file            il file (PDF nel browser; gli altri formati con «Usa»)
    GET  /api/v1/corrispondenza/documenti/<id>/messaggio       testo e intestazioni di un'e-mail .eml o .msg
    GET  /api/v1/corrispondenza/<id>/allegato?n=               allegato della registrazione, scaricato dal protocollo
    GET  /api/v1/corrispondenza/da-collegare?contratto_id=     registrazioni con l'operatore, in nessun contratto
    POST /api/v1/corrispondenza/collega                        le aggiunge al contratto
    POST /api/v1/corrispondenza/aggiorna                       «Aggiorna ora»: il worker parte entro un minuto

    GET  /api/v1/protocollo/stato                              stato del collegamento (Procedimento → Protocollo)
    GET  /api/v1/protocollo/cerca?anno=&numero=                un numero: chi non vede tutti i contratti trova solo i propri
    GET  /api/v1/protocollo/impostazioni, PUT, POST prova      Archivi → Server MCP → Protocollo

Permessi: le schede procedimento.corrispondenza e procedimento.protocollo; dentro, i contratti visibili come nella ricerca nei documenti.
Il protocollo dell'ente contiene pratiche di cittadini e dipendenti: ogni ricerca per numero va nell'audit.
"""

from __future__ import annotations

import asyncio
import mimetypes
import re
import unicodedata
from datetime import date
from http import HTTPStatus

from flask import Blueprint, request
from pydantic import BaseModel, Field, field_validator

from auth.gruppi import richiede_voce, verifica_voce
from common import atti_aura as aa
from common import gruppi as G
from common import ricerca_documenti as rd
from common.cifratura import ErroreCifratura, cifra
from common.corrispondenza import aggiorna as A
from common.corrispondenza import elenco as E
from common.corrispondenza import messaggi
from common.corrispondenza import modelli as M
from common.corrispondenza import registro as REG
from common.protocollo.maggioli import SOLO_LETTURA, Collegamento, ErroreProtocollo, Protocollo
from common.rete import motivo_rifiuto_servizio
from deps import audit, db, db_nocobase_ente, ente_id, impostazioni, utente
from web import ErroreApi, allegato, corpo

bp = Blueprint("corrispondenza", __name__, url_prefix="/api/v1/corrispondenza")
bp_protocollo = Blueprint("protocollo", __name__, url_prefix="/api/v1/protocollo")

CREA_PROTOCOLLO = Protocollo  # sostituito nei test


def _scheda(chiave: str, livello: str):
    return richiede_voce("procedimento", livello, scheda=lambda _kwargs: chiave)


vede = _scheda("corrispondenza", G.MOSTRA)
usa = _scheda("corrispondenza", G.USA)
vede_protocollo = _scheda("protocollo", G.MOSTRA)
configura = richiede_voce("archivi", G.USA, scheda=lambda _kwargs: "server_mcp")


async def _permessi() -> rd.Permessi:
    return await rd.permessi(db(), db_nocobase_ente(), utente(), ente_id())


def _data(nome: str) -> date | None:
    valore = request.args.get(nome)
    try:
        return date.fromisoformat(valore) if valore else None
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Parametro {nome} non valido: AAAA-MM-GG") from e


def _non_trovata(cosa: str = "Corrispondenza") -> ErroreApi:
    return ErroreApi(HTTPStatus.NOT_FOUND, f"{cosa} non trovata" if cosa.endswith("a") else f"{cosa} non trovato")


async def _etichette() -> dict[str, str]:
    dbn = db_nocobase_ente()
    return {} if dbn is None else {c["id"]: c["etichetta"] for c in await aa.contratti(db(), ente_id(), dbn=dbn) or []}


async def _collegamento(imp: M.ProtocolloImpostazioni | None) -> Protocollo:
    try:
        c = REG.collegamento(imp, impostazioni().chiave_cifratura) if imp is not None and imp.attivo else None
    except ErroreProtocollo as e:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e
    if c is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Il collegamento al protocollo non è attivo: Archivi → Server MCP → Protocollo")
    return CREA_PROTOCOLLO(c)


@bp.get("")
@vede
async def elenco():
    a = request.args
    verso = a.get("verso") or None
    if verso not in (None, "E", "U", "I", "?"):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Verso non valido")
    formato = a.get("formato") or "json"
    if formato not in ("json", "csv"):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Formato non ammesso: json o csv")
    if formato == "csv":
        await _esige_usa()
    contratto_id = (a.get("contratto_id") or "")[:36] or None
    dati = await E.elenco(db(), await _permessi(), contratto_id=contratto_id, verso=verso, dal=_data("dal"), al=_data("al"),
                          testo=(a.get("testo") or "")[:200], da_verificare=a.get("da_verificare") == "1", escluse=a.get("escluse") == "1")  # fmt: skip
    etichette = await _etichette()
    if formato == "csv":
        audit(db(), utente(), "corrispondenza", contratto_id or "tutti", "ESPORTA", {"righe": len(dati["righe"])})
        await db().commit()
        return allegato(E.csv_elenco(dati["righe"], etichette), "text/csv; charset=utf-8", "corrispondenza.csv")
    for r in dati["righe"]:
        r["contratto"] = etichette.get(r["contratto_id"]) or f"Contratto {r['contratto_id']}"
    imp = await M.impostazioni(db(), ente_id())
    return dati | {"protocollo_attivo": bool(imp and imp.attivo and imp.url), "in_corso": bool(imp and (imp.in_corso_dal or imp.richiesto_il))}


async def _esige_usa() -> None:
    await verifica_voce("procedimento.corrispondenza", G.USA)


@bp.get("/contratti")
@vede
async def contratti():
    conteggi = await E.contratti_con_corrispondenza(db(), await _permessi())
    etichette = await _etichette() if conteggi else {}
    ordine = {c: i for i, c in enumerate(etichette)}
    return sorted(({"id": c, "etichetta": etichette.get(c) or f"Contratto {c}", "scambi": n} for c, n in conteggi.items()),
                  key=lambda x: (ordine.get(x["id"], len(ordine)), x["etichetta"]))  # fmt: skip


class CorrezioneIn(BaseModel):
    """Un campo assente non cambia; [ripristina] toglie le correzioni e torna ai valori ricavati."""

    verso: str | None = Field(None, pattern="^[EUI]$")
    data: date | None = None
    oggetto: str | None = Field(None, max_length=2000)
    corrispondente: str | None = Field(None, max_length=300)
    numero: int | None = Field(None, ge=1, le=99999999)
    anno: int | None = Field(None, ge=1990, le=2100)
    nota: str | None = Field(None, max_length=1000)
    esclusa: bool | None = None
    ripristina: bool = False

    @field_validator("oggetto", "corrispondente", "nota")
    @classmethod
    def _spazi(cls, v: str | None) -> str | None:
        return (v or "").strip() or None


@bp.put("/<int:id_>")
@usa
async def correggi(id_: int):
    dati = corpo(CorrezioneIn).model_dump(exclude_unset=True)
    sessione, p = db(), await _permessi()
    c = await E.riga(sessione, p, id_)
    if c is None:
        raise _non_trovata()
    if dati.pop("ripristina", False):
        c.manuale = None
    if "esclusa" in dati:
        c.esclusa = bool(dati.pop("esclusa"))
    if "nota" in dati:
        c.nota = dati.pop("nota")
    manuale = dict(c.manuale or {})
    for k, v in dati.items():
        manuale[k] = v.isoformat() if isinstance(v, date) else v
    if ("numero" in dati or "anno" in dati) and bool(manuale.get("numero", c.numero)) != bool(manuale.get("anno", c.anno)):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Del protocollo servono numero e anno")
    c.manuale = manuale or None
    c.modificato_da = utente().username[:100]
    if any(k in dati for k in ("numero", "anno")) and c.registrazione_id:
        reg = await sessione.get(M.ProtocolloRegistrazione, c.registrazione_id)
        if reg is None or (reg.anno, reg.numero) != (manuale.get("anno"), manuale.get("numero")):
            c.registrazione_id = c.esito_protocollo = c.controllato_il = None
    await sessione.flush()
    await A.ricomponi(sessione, ente_id(), c.contratto_id)
    if c.collegata:
        A.correggi(c)
        c.da_verificare = A.da_verificare(c)
    audit(sessione, utente(), "corrispondenza", str(id_), "CORREGGE", {"campi": sorted(dati), "esclusa": c.esclusa})
    await sessione.commit()
    return await E.riga_completa(sessione, p, id_)


def _nome_ascii(nome: str) -> str:
    return re.sub(r'["\\\r\n]', "", unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()) or "documento"


async def _file(documento_id: str) -> tuple[M.CorrispondenzaDocumento, bytes]:
    trovato = await E.file_documento(db(), await _permessi(), documento_id[:36])
    if trovato is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Documento non trovato: può essere stato spostato, riprova tra qualche minuto")
    d, pieno = trovato
    try:
        return d, await asyncio.to_thread(pieno.read_bytes)
    except OSError as e:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non si legge dalla cartella dei contratti") from e


async def _rispondi_file(contenuto: bytes, nome: str):
    """PDF nel browser, anche dentro la busta di firma .p7m; gli altri formati sono uno scaricamento («Usa»)."""
    if nome.lower().endswith(".p7m"):
        from pa_common import ingresso
        from pa_common.errori import FileNonValido

        try:
            f = await asyncio.to_thread(ingresso.verifica, contenuto, nome)
            if f.estensione.lstrip(".").lower() == "pdf":
                contenuto, nome = f.contenuto, f.nome
        except FileNonValido:
            pass  # si scarica com'è
    pdf = contenuto[:1024].lstrip().startswith(b"%PDF-")
    if not pdf:
        await _esige_usa()
    mime = "application/pdf" if pdf else mimetypes.guess_type(nome)[0] or "application/octet-stream"
    return allegato(contenuto, mime, _nome_ascii(nome), in_linea=pdf)


@bp.get("/documenti/<documento_id>/file")
@vede
async def file(documento_id: str):
    d, contenuto = await _file(documento_id)
    audit(db(), utente(), "corrispondenza", str(d.corrispondenza_id), "APRE_FILE", {"documento": d.documento_id})
    await db().commit()
    return await _rispondi_file(contenuto, d.nome)


@bp.get("/documenti/<documento_id>/messaggio")
@vede
async def messaggio(documento_id: str):
    d, contenuto = await _file(documento_id)
    if (d.formato or "") not in ("eml", "msg"):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il documento non è un'e-mail")
    try:
        m = await asyncio.to_thread(messaggi.leggi, contenuto, d.nome)
    except messaggi.MessaggioNonLeggibile as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    audit(db(), utente(), "corrispondenza", str(d.corrispondenza_id), "APRE_FILE", {"documento": d.documento_id})
    await db().commit()
    return {"nome": d.nome, "da": " ".join(x for x in (m.nome_mittente, f"<{m.mittente}>" if m.mittente else None) if x), "a": m.destinatari,
            "data": m.data.isoformat() if m.data else None, "oggetto": m.oggetto, "testo": m.testo, "allegati": m.allegati}  # fmt: skip


@bp.get("/<int:id_>/allegato")
@vede
async def allegato_protocollo(id_: int):
    sessione = db()
    c = await E.riga(sessione, await _permessi(), id_)
    reg = await sessione.get(M.ProtocolloRegistrazione, c.registrazione_id) if c is not None and c.registrazione_id else None
    if reg is None or reg.riservato or not reg.id_documento:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Allegato non trovato")
    try:
        n = int(request.args.get("n") or 0)
        trovata = await (await _collegamento(await M.impostazioni(sessione, ente_id()))).con_allegati(reg.id_documento)
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Parametro n non valido") from e
    except ErroreProtocollo as e:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e
    if trovata is None or trovata.riservato or (trovata.anno, trovata.numero) != (reg.anno, reg.numero) or not 0 <= n < len(trovata.allegati):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Allegato non trovato nel protocollo")
    a = trovata.allegati[n]
    if not a.contenuto:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, "Il protocollo non ha restituito il contenuto dell'allegato")
    audit(sessione, utente(), "corrispondenza", str(id_), "APRE_ALLEGATO", {"protocollo": f"{reg.numero}/{reg.anno}", "allegato": n})
    await sessione.commit()
    return await _rispondi_file(a.contenuto, a.nome)


async def _contratto_visibile(contratto_id: str) -> None:
    if not (await _permessi()).contratto_visibile(contratto_id):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto non trovato")


@bp.get("/da-collegare")
@vede
async def da_collegare():
    contratto_id = (request.args.get("contratto_id") or "")[:36]
    await _contratto_visibile(contratto_id)
    dbn = db_nocobase_ente()
    dati = (await A.dati_contratti(dbn)).get(contratto_id) if dbn is not None else None
    if dati is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto non trovato")
    righe = await E.da_collegare(db(), ente_id(), contratto_id, dati.operatore_id)
    return {"operatore": dati.operatore, "partita_iva": bool(dati.partita_iva), "righe": [E.registrazione_out(r) for r in righe]}


class CollegaIn(BaseModel):
    contratto_id: str = Field(max_length=36)
    registrazioni: list[int] = Field(min_length=1, max_length=500)


@bp.post("/collega")
@usa
async def collega():
    dati = corpo(CollegaIn)
    await _contratto_visibile(dati.contratto_id)
    dbn = db_nocobase_ente()
    contratto = (await A.dati_contratti(dbn)).get(dati.contratto_id) if dbn is not None else None
    if contratto is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto non trovato")
    tutti = (await _permessi()).modalita == rd.TUTTI
    sessione, fatte = db(), 0
    for i in dict.fromkeys(dati.registrazioni):
        reg = await sessione.get(M.ProtocolloRegistrazione, i)
        # chi non vede tutti i contratti collega solo le registrazioni con l'operatore di quel contratto
        if reg is None or reg.ente_id != ente_id() or reg.riservato or (not tutti and (reg.operatore_id is None or reg.operatore_id != contratto.operatore_id)):
            raise ErroreApi(HTTPStatus.NOT_FOUND, "Registrazione non trovata")
        await REG.collega(sessione, ente_id(), dati.contratto_id, reg, utente().username)
        fatte += 1
    audit(sessione, utente(), "corrispondenza", dati.contratto_id, "COLLEGA", {"registrazioni": fatte})
    await sessione.commit()
    return {"collegate": fatte}


@bp.post("/aggiorna")
@usa
async def aggiorna():
    sessione = db()
    imp = await M.impostazioni(sessione, ente_id(), crea=True)
    if imp.in_corso_dal is None:
        imp.richiesto_il = M.adesso()
        audit(sessione, utente(), "corrispondenza", ente_id(), "AGGIORNA_ORA")
        await sessione.commit()
    return {"in_corso": True}, HTTPStatus.ACCEPTED


# --------------------------------------------------------------------------- protocollo

def _iso(v) -> str | None:
    return v.isoformat() if v else None


@bp_protocollo.get("/stato")
@vede_protocollo
async def stato():
    from common.corrispondenza.strumenti import STRUMENTI, Ambito, stato_protocollo

    imp = await M.impostazioni(db(), ente_id())
    p = await _permessi()
    base = {"attivo": bool(imp and imp.attivo and imp.url), "in_corso": bool(imp and (imp.in_corso_dal or imp.richiesto_il)),
            "ultimo_giro": _iso(imp.ultimo_giro) if imp else None, "errore": bool(imp and imp.errore), "messaggio": imp.messaggio if imp else None,
            "strumenti": [{"nome": s.nome, "titolo": s.titolo, "descrizione": s.descrizione} for s in STRUMENTI]}  # fmt: skip
    if p.modalita == rd.TUTTI:
        s = await stato_protocollo(db(), Ambito(ente_id(), ""), {})
        base |= {k: s[k] for k in ("scambi", "trovati_nel_protocollo", "non_trovati", "non_concordanti")}
    return base


@bp_protocollo.get("/cerca")
@vede_protocollo
async def cerca():
    try:
        anno, numero = int(request.args.get("anno") or ""), int(request.args.get("numero") or "")
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scrivi anno e numero di protocollo") from e
    if not 1990 <= anno <= 2100 or not 1 <= numero <= 99999999:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Anno o numero di protocollo non valido")
    sessione, p = db(), await _permessi()
    righe = []
    if p.modalita != rd.PROPRI:
        trovate = (await sessione.scalars(E.select(M.Corrispondenza).where(*E.visibili(p), M.Corrispondenza.anno == anno,
                                                                           M.Corrispondenza.numero == numero))).all()  # fmt: skip
        righe = [await E.riga_completa(sessione, p, c.id) for c in trovate]
        etichette = await _etichette() if righe else {}
        for r in righe:
            r["contratto"] = etichette.get(r["contratto_id"]) or f"Contratto {r['contratto_id']}"
    # Decisione del 24/12/2026: la ricerca per numero e' di tutti quelli che hanno la scheda. Vale cio' che puo' leggere l'utenza
    # del web service; le registrazioni riservate restano senza oggetto e ogni ricerca va nell'audit.
    registrazione, avviso = None, None
    try:
        trovata = await (await _collegamento(await M.impostazioni(sessione, ente_id()))).leggi(anno, numero)
        if trovata is None:
            avviso = f"Nel protocollo non c'è il numero {numero} del {anno}."
        else:
            registrazione = E.registrazione_out(await REG.salva(sessione, ente_id(), trovata))
    except (ErroreProtocollo, ErroreApi) as e:
        if not righe:
            raise e if isinstance(e, ErroreApi) else ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e
        avviso = str(e)  # la lettera c'e' comunque, dalle cartelle
    audit(sessione, utente(), "protocollo", f"{numero}/{anno}", "CERCA", {"trovato": bool(registrazione or righe)})
    await sessione.commit()
    return {"registrazione": registrazione, "corrispondenza": righe, "avviso": avviso}


class ImpostazioniIn(BaseModel):
    attivo: bool | None = None
    url: str | None = Field(None, max_length=500)
    utente: str | None = Field(None, max_length=100)
    ruolo: str | None = Field(None, max_length=100)
    codice_amministrazione: str | None = Field(None, max_length=100)
    codice_aoo: str | None = Field(None, max_length=100)
    cid: str | None = Field(None, max_length=300)  # si scrive, non si rilegge; "" lo toglie


def _impostazioni_out(imp: M.ProtocolloImpostazioni | None) -> dict:
    if imp is None:
        return {"attivo": False, "cid_impostato": False, "operazioni": [], "mancanti": [], "in_corso": False}
    offerte = {o.lower() for o in imp.operazioni or {}}
    return {"attivo": imp.attivo, "url": imp.url, "utente": imp.utente, "ruolo": imp.ruolo, "codice_amministrazione": imp.codice_amministrazione,
            "codice_aoo": imp.codice_aoo, "cid_impostato": bool(imp.segreto_cifrato), "provato_il": _iso(imp.provato_il),
            "operazioni": [o for o in SOLO_LETTURA if o.lower() in offerte], "ultimo_giro": _iso(imp.ultimo_giro), "messaggio": imp.messaggio,
            "errore": imp.errore, "in_corso": bool(imp.in_corso_dal or imp.richiesto_il)}  # fmt: skip


@bp_protocollo.get("/impostazioni")
@configura
async def leggi_impostazioni():
    return _impostazioni_out(await M.impostazioni(db(), ente_id()))


@bp_protocollo.put("/impostazioni")
@configura
async def salva_impostazioni():
    dati = corpo(ImpostazioniIn).model_dump(exclude_unset=True)
    sessione = db()
    imp = await M.impostazioni(sessione, ente_id(), crea=True)
    if "url" in dati:
        url = (dati["url"] or "").strip()
        url = re.sub(r"\?wsdl$", "", url, flags=re.I)
        if url and (motivo := motivo_rifiuto_servizio(url)):
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, motivo)
        if url != (imp.url or ""):
            imp.operazioni = imp.provato_il = None
        imp.url = url or None
    for k in ("utente", "ruolo", "codice_amministrazione", "codice_aoo"):
        if k in dati:
            setattr(imp, k, (dati[k] or "").strip() or None)
    if dati.get("cid") is not None:
        try:
            imp.segreto_cifrato = cifra(dati["cid"].strip(), impostazioni().chiave_cifratura) if dati["cid"].strip() else None
        except ErroreCifratura as e:
            raise ErroreApi(HTTPStatus.CONFLICT, str(e)) from e
    if dati.get("attivo") is not None:
        if dati["attivo"] and not (imp.url and imp.operazioni):
            raise ErroreApi(HTTPStatus.CONFLICT, "Prima «Prova collegamento»: si attiva dopo una prova riuscita")
        imp.attivo = dati["attivo"]
    imp.modificato_da = utente().username[:100]
    audit(sessione, utente(), "protocollo", ente_id(), "IMPOSTAZIONI", {"campi": sorted(dati)})
    await sessione.commit()
    return _impostazioni_out(imp)


class ProvaIn(BaseModel):
    anno: int | None = Field(None, ge=1990, le=2100)
    numero: int | None = Field(None, ge=1, le=99999999)


@bp_protocollo.post("/prova")
@configura
async def prova():
    """Legge il WSDL (operazioni offerte) e, se indicato, un numero di protocollo noto. Del numero si riferisce solo la data."""
    dati = corpo(ProvaIn)
    sessione = db()
    imp = await M.impostazioni(sessione, ente_id(), crea=True)
    try:
        c = REG.collegamento(imp, impostazioni().chiave_cifratura)
        if c is None:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scrivi e salva l'indirizzo del web service")
        operazioni = await CREA_PROTOCOLLO(c).operazioni()
        offerte = {o.lower() for o in operazioni}
        lettura = [o for o in SOLO_LETTURA if o.lower() in offerte]
        if not {"leggidocumentoplus", "leggiprotocollostring"} & offerte:
            raise ErroreProtocollo("Il servizio risponde ma non è il «Protocollo Iride compatibile» atteso. Operazioni offerte: "
                                   + ", ".join(sorted(operazioni)[:30]), True)  # fmt: skip
        imp.operazioni, imp.provato_il = operazioni, M.adesso()
        esito = {"ok": True, "operazioni": lettura, "mancanti": [o for o in SOLO_LETTURA if o not in lettura]}
        if dati.anno and dati.numero:
            r = await CREA_PROTOCOLLO(Collegamento(**{**c.__dict__, "azioni": operazioni})).leggi(dati.anno, dati.numero)
            esito["numero"] = {"trovato": r is not None, "data": r.data.date().isoformat() if r and r.data else None, "verso": r.verso if r else None}
    except ErroreProtocollo as e:
        await sessione.rollback()
        return {"ok": False, "errore": str(e)}
    audit(sessione, utente(), "protocollo", ente_id(), "PROVA", {"numero": bool(dati.numero)})
    await sessione.commit()
    return esito
