"""AURA – Contabilità → Liquidazione: firma delle fatture e trasmissione agli amministrativi (23/12/2026).

Logica in common/contabilita/liquidazione*.py. Ogni rotta lavora solo sulle fatture che l'utente vede: il RUP quelle dei
suoi contratti e quelle senza contratto, Admin e Amministrativi tutte.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from decimal import Decimal
from functools import wraps
from http import HTTPStatus
from pathlib import Path
from typing import Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from auth.gruppi import richiede_voce
from deps import amministratore_ente, audit, db, db_nocobase, ente, ente_id, impostazioni, richiede_ente_nocobase, utente
from web import ErroreApi, allegato, corpo, limite_righe, nessun_contenuto
from common import archivio, percorsi
from common import atti_aura as aa
from common.contabilita import fatture as F
from common.contabilita import firma as FI
from common.contabilita import liquidazione as L
from common.contabilita import liquidazione_firma as LF
from common.contabilita import liquidazione_invio as LI
from common.contabilita.liquidazione_modelli import CONTENUTI, STATI, Documento, ImpostazioniLiquidazione, Lotto, Pratica, Trasmissione
from common.contabilita.numeri import d
from common.models import Ente

bp = Blueprint("contabilita_liquidazione", __name__, url_prefix="/api/v1/contabilita/liquidazione")
VOCE = "contabilita.liquidazione"
_NO = HTTPStatus.UNPROCESSABLE_ENTITY


def rotta(livello: str):
    """Permesso sulla scheda e messaggi per l'utente al posto degli errori della logica."""

    def decoratore(vista):
        @richiede_voce(VOCE, livello)
        @wraps(vista)
        async def protetta(*args, **kwargs):
            richiede_ente_nocobase()
            try:
                return await vista(*args, **kwargs)
            except LF.AvvisiDaConfermare as e:
                await db().rollback()
                raise ErroreApi(HTTPStatus.CONFLICT, {"messaggio": str(e), "codice": "avvisi", "fatture": e.fatture}) from e
            except LF.AltraPersona as e:
                await db().rollback()
                raise ErroreApi(HTTPStatus.CONFLICT, {"messaggio": str(e), "codice": "altra_persona"}) from e
            except L.NonAmmesso as e:
                await db().rollback()
                raise ErroreApi(_NO, str(e)) from e
            except LookupError as e:
                if not e.args or not isinstance(e.args[0], str) or type(e) is not LookupError:
                    raise
                raise ErroreApi(HTTPStatus.NOT_FOUND, str(e)) from e
            except PermissionError as e:
                raise ErroreApi(HTTPStatus.FORBIDDEN, str(e)) from e
            except archivio.FileNonInArchivio as e:
                raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non è più nell'archivio di AURA") from e

        return protetta

    return decoratore


async def giro() -> L.Giro:
    u = utente()
    a = await L.ambito(db(), db_nocobase(), u)
    return L.Giro(db(), db_nocobase(), ente_id(), u.username, a, impostazioni().archivio_dir, a.rup_nome or u.nome_completo or u.username,
                  (u.email or a.rup_email or "").strip() or None)  # fmt: skip


def _max_byte() -> int:
    return impostazioni().upload_max_mb * 1024 * 1024


class Scelta(BaseModel):
    fatture: list[str] = Field(min_length=1, max_length=LF.MAX_FATTURE)


# --------------------------------------------------------------------------- situazione, elenco, scheda


@bp.get("/situazione")
@rotta("mostra")
async def situazione():
    """Ciò che serve alla schermata: chi è l'utente, fonte delle fatture, canali, lotti aperti, impostazioni."""
    g = await giro()
    fonte: dict[str, Any]
    try:
        async with L.fonte_attiva(db(), ente_id(), impostazioni()) as x:
            fonte = {"tipo": x.tipo, "descrizione": x.descrizione, "avviso": x.avviso}
            if x.tipo == "cartella" and not await asyncio.to_thread(x.fonte.radice.is_dir):
                fonte["manca"] = f"La cartella {x.fonte.radice} non c'è o non è raggiungibile: si sceglie in Archivi → Percorsi"
    except (L.NonAmmesso, percorsi.PercorsoNonValido, *L.errori_del_gestionale()) as e:  # configurazione incompleta
        fonte = {"tipo": None, "descrizione": "nessuna fonte", "manca": str(e)}
    lotti = (await db().scalars(select(Lotto).where(Lotto.ente_id == ente_id(), Lotto.stato == "aperto", Lotto.utente == g.username)
                                .order_by(Lotto.created_at.desc()).limit(20))).all()  # fmt: skip
    a, imp = g.ambito, await L.impostazioni(db(), ente_id())
    e = await db().get(Ente, ente_id())
    return {
        "ruolo": "tutti" if a.contratti is None else "rup" if a.rup_email else "nessuno", "admin": a.admin, "liquida": a.liquida, "messaggio": a.messaggio,
        "rup": await aa.elenco_rup(db_nocobase()) if a.contratti is None else [], "fonte": fonte, "canali": await LI.canali(g, impostazioni(), e),
        "lotti": [LF.vista_lotto(x, await LF.documenti_di(g, x)) for x in lotti],
        "stati": STATI, "contenuti": CONTENUTI, "impostazioni": imp, "avvertenza_firma": FI.AVVERTENZA,
        "cause_rifiuto": list(L.CF.CAUSE_RIFIUTO.values()), "max_mb": impostazioni().upload_max_mb,
    }  # fmt: skip


def _intero(nome: str, predefinito: int, massimo: int) -> int:
    v = request.args.get(nome) or ""
    return min(max(int(v), 1), massimo) if v.isdigit() else predefinito


@bp.get("/fatture")
@rotta("mostra")
async def elenco():
    """Filtri: stato (più d'uno con la virgola), q, rup (Admin e Amministrativi), contratto, scadenza (scadute o giorni), avvisi=1."""
    g, v = await giro(), request.args
    stati = [s for s in (v.get("stato") or "").split(",") if s in STATI]
    contratto = v.get("contratto") or ""
    return await L.elenco(g, stati=stati, q=v.get("q"), rup=v.get("rup"), contratto_id=int(contratto) if contratto.isdigit() else None,
                          scadenza=v.get("scadenza"), avvisi=v.get("avvisi") == "1", pagina=_intero("pagina", 1, 100000), per_pagina=_intero("per_pagina", 100, 500))  # fmt: skip


async def _scheda(g: L.Giro, fattura_id: str) -> dict[str, Any]:
    f, _ = await g.fattura(fattura_id)
    p = (await db().scalars(select(Pratica).where(Pratica.fattura_id == f.id))).first()
    dati = f.dati or {}
    righe = await LF._righe(g, f)
    return {**(await L.viste(g, [(f, p)]))[0], "storia": await L.storia(g, f.id), "contratti_possibili": dati.get("contratti_possibili") or [],
            "righe": [{"numero": r.numero, "descrizione": r.descrizione, "totale": F.in_json(r.totale)} for r in righe[:200]], "sal": dati.get("sal") or [],
            "ha_pdf_fornitore": bool(f.percorso_pdf), "ha_originale": bool(f.percorso)}  # fmt: skip


@bp.get("/fatture/<fattura_id>")
@rotta("mostra")
async def scheda(fattura_id: str):
    return await _scheda(await giro(), fattura_id)


@bp.get("/fatture/<fattura_id>/leggibile")
@rotta("mostra")
async def leggibile(fattura_id: str):
    """La fattura in PDF, da vedere nell'app: quella di AURA o, con `fornitore=1`, il PDF che il fornitore ha messo nel file."""
    g = await giro()
    f, _ = await g.fattura(fattura_id)
    if request.args.get("fornitore") == "1" and f.percorso_pdf:
        return allegato(await asyncio.to_thread(archivio.leggi, g.archivio_dir, f.percorso_pdf), "application/pdf", "fattura_fornitore.pdf", True)
    codice = await db().scalar(select(Pratica.codice).where(Pratica.fattura_id == f.id))
    return allegato(await LF.leggibile(g, f, codice or "non ancora assegnato"), "application/pdf", "fattura.pdf", True)


@bp.get("/fatture/<fattura_id>/firmato")
@rotta("usa")
async def scarica_firmato(fattura_id: str):
    g = await giro()
    f, _ = await g.fattura(fattura_id)
    p = (await db().scalars(select(Pratica).where(Pratica.fattura_id == f.id))).first()
    doc = await db().get(Documento, p.documento_id) if p and p.documento_id else None
    if doc is None or not doc.firmato_percorso:
        raise LookupError("Documento firmato non presente")
    contenuto = await asyncio.to_thread(archivio.leggi, g.archivio_dir, doc.firmato_percorso)
    return allegato(contenuto, LI._MIME.get(Path(doc.firmato_nome).suffix, "application/octet-stream"), doc.firmato_nome)


@bp.post("/fatture/<fattura_id>/firmato")
@rotta("usa")
async def carica_firmato(fattura_id: str):
    """Il documento firmato di questa fattura (PDF firmato o p7m), anche senza un lotto."""
    g, file = await giro(), request.files.get("file")
    if file is None:
        raise L.NonAmmesso("Nessun file")
    contenuto = await asyncio.to_thread(file.read, _max_byte() + 1)
    if len(contenuto) > _max_byte():
        raise L.NonAmmesso(f"File oltre {impostazioni().upload_max_mb} MB")
    nome = Path((file.filename or "file").replace("\\", "/")).name
    await LF.carica_libero(g, fattura_id, nome, contenuto, motivo_altra_persona=request.form.get("motivo"), chiave_cifratura=impostazioni().chiave_cifratura)
    audit(db(), utente(), "liquidazione", fattura_id, "FIRMATO", {"file": nome[:200], "motivo": request.form.get("motivo")})
    await db().commit()
    return await _scheda(g, fattura_id)


@bp.get("/fatture/<fattura_id>/originale")
@rotta("usa")
async def scarica_originale(fattura_id: str):
    g = await giro()
    f, _ = await g.fattura(fattura_id)
    if not f.percorso:
        raise LookupError("File originale non presente")
    nome = F.nome_originale(f)
    return allegato(await asyncio.to_thread(archivio.leggi, g.archivio_dir, f.percorso), LI._MIME.get(Path(nome).suffix.lower(), "application/octet-stream"), nome)


# --------------------------------------------------------------------------- prelievo


class PrelievoIn(BaseModel):
    dal: date | None = None
    al: date | None = None
    solo_cartella: bool = False


@bp.post("/preleva")
@rotta("usa")
async def preleva():
    """Prende le fatture nuove dalla fonte attiva; con `rimasti` > 0 l'app richiama."""
    dati = corpo(PrelievoIn)
    g = await giro()
    if g.ambito.nessuno:
        raise PermissionError(g.ambito.messaggio)
    try:
        esito = await L.preleva(g, impostazioni(), dal=dati.dal, al=dati.al, solo_cartella=dati.solo_cartella)
    except L.ErroreFonte as e:
        await db().rollback()
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, {"messaggio": f"Il gestionale contabile non risponde: {e}", "codice": "gestionale"}) from e
    if esito["nuove"]:
        audit(db(), utente(), "liquidazione", ente_id(), "PRELIEVO", {"fonte": esito["fonte"], "nuove": esito["nuove"]})
        await db().commit()
    return esito


# --------------------------------------------------------------------------- stati e contratti


class StatoIn(Scelta):
    azione: Literal["contesta", "respingi", "riapri", "riprendi"]
    motivo: str | None = Field(None, max_length=2000)


@bp.post("/fatture/stato")
@rotta("usa")
async def stato():
    dati = corpo(StatoIn)
    esito = await L.cambia_stato(await giro(), dati.fatture, dati.azione, dati.motivo)
    audit(db(), utente(), "liquidazione", ente_id(), dati.azione.upper(), {"fatture": esito["fatte"], "motivo": dati.motivo})
    await db().commit()
    return esito


class QuotaIn(BaseModel):
    contratto_id: int
    ordine_id: str | None = Field(None, max_length=36)
    imponibile: Decimal | None = None

    @field_validator("imponibile", mode="before")
    @classmethod
    def _importo(cls, v: Any) -> Decimal | None:
        return d(v)


class QuoteIn(BaseModel):
    quote: list[QuotaIn] = Field(max_length=50)


@bp.put("/fatture/<fattura_id>/contratti")
@rotta("usa")
async def contratti(fattura_id: str):
    g = await giro()
    dati = corpo(QuoteIn)
    await L.assegna(g, fattura_id, [q.model_dump() for q in dati.quote])
    audit(db(), utente(), "liquidazione", fattura_id, "CONTRATTI", {"contratti": [q.contratto_id for q in dati.quote]})
    await db().commit()
    trovate = await g.fatture([fattura_id])
    return await _scheda(g, fattura_id) if trovate else {"id": fattura_id, "passata": True}  # ora è di un altro RUP


@bp.post("/fatture/conferma-contratti")
@rotta("usa")
async def conferma_contratti():
    esito = await L.conferma_contratti(await giro(), corpo(Scelta).fatture)
    audit(db(), utente(), "liquidazione", ente_id(), "CONTRATTI_CONFERMATI", {"fatture": esito["fatte"]})
    await db().commit()
    return esito


class MotivoIn(BaseModel):
    motivo: str | None = Field(None, max_length=2000)


@bp.put("/fatture/<fattura_id>/senza-cig")
@rotta("usa")
async def senza_cig(fattura_id: str):
    g = await giro()
    await L.senza_cig(g, fattura_id, corpo(MotivoIn).motivo)
    audit(db(), utente(), "liquidazione", fattura_id, "SENZA_CIG")
    await db().commit()
    return await _scheda(g, fattura_id)


# --------------------------------------------------------------------------- lotti da firmare


class LottoIn(Scelta):
    contenuto: str = Field(max_length=12)
    conferme: list[str] = Field(default_factory=list, max_length=30)
    conferma_avvisi: bool = False


async def _vista_lotto(g: L.Giro, lotto: Lotto) -> dict[str, Any]:
    return LF.vista_lotto(lotto, await LF.documenti_di(g, lotto))


@bp.post("/lotti")
@rotta("usa")
async def crea_lotto():
    dati, g = corpo(LottoIn), await giro()
    lotto, escluse = await LF.crea(g, dati.fatture, dati.contenuto, dati.conferme, conferma_avvisi=dati.conferma_avvisi)
    audit(db(), utente(), "liquidazione", lotto.id, "LOTTO", {"nome": lotto.nome, "contenuto": lotto.contenuto, "attestazione": lotto.attestazione,
                                                              "avvisi_confermati": dati.conferma_avvisi})  # fmt: skip
    await db().commit()
    return {"lotto": await _vista_lotto(g, lotto), "escluse": escluse}, HTTPStatus.CREATED


@bp.get("/lotti/<lotto_id>")
@rotta("mostra")
async def leggi_lotto(lotto_id: str):
    g = await giro()
    return await _vista_lotto(g, await LF.lotto_di(g, lotto_id))


@bp.post("/lotti/<lotto_id>/prepara")
@rotta("usa")
async def prepara_lotto(lotto_id: str):
    """Scrive i documenti che mancano; con `da_preparare` > 0 l'app richiama."""
    g = await giro()
    lotto = await LF.lotto_di(g, lotto_id)
    await LF.prepara(g, lotto, ente().nome)
    return await _vista_lotto(g, lotto)


@bp.get("/lotti/<lotto_id>/zip")
@rotta("usa")
async def zip_lotto(lotto_id: str):
    g = await giro()
    lotto = await LF.lotto_di(g, lotto_id)
    return allegato(await LF.zip_lotto(g, lotto), "application/zip", f"da_firmare_{lotto.nome}.zip")


@bp.get("/documenti/<documento_id>/file")
@rotta("usa")
async def file_documento(documento_id: str):
    """Un documento da firmare, per chi li salva in una cartella del computer."""
    g = await giro()
    doc = await db().get(Documento, documento_id)
    if doc is None or doc.annullato or not doc.percorso:
        raise LookupError("Documento non trovato")
    await LF.lotto_di(g, doc.lotto_id)
    contenuto = await asyncio.to_thread(archivio.leggi, g.archivio_dir, doc.percorso)
    return allegato(contenuto, LI._MIME.get(Path(doc.nome_file).suffix, "application/octet-stream"), doc.nome_file)


@bp.delete("/lotti/<lotto_id>")
@rotta("usa")
async def annulla_lotto(lotto_id: str):
    g = await giro()
    lotto = await LF.lotto_di(g, lotto_id)
    await LF.annulla(g, lotto)
    audit(db(), utente(), "liquidazione", lotto.id, "LOTTO_ANNULLATO", {"nome": lotto.nome})
    await db().commit()
    return nessun_contenuto()


@bp.post("/lotti/<lotto_id>/chiudi")
@rotta("usa")
async def chiudi_lotto(lotto_id: str):
    """Toglie il lotto finito dall'elenco."""
    g = await giro()
    lotto = await LF.lotto_di(g, lotto_id)
    documenti = await LF.documenti_di(g, lotto)
    if mancano := sum(not x.firmato_sha256 and not x.errore for x in documenti):
        raise L.NonAmmesso(f"Mancano {mancano} documenti firmati: caricali o annulla il lotto")
    lotto.stato, lotto.chiuso_il = "chiuso", datetime.now().replace(microsecond=0)
    await db().commit()
    return {"messaggio": "Lotto chiuso"}


# --------------------------------------------------------------------------- ricarico dei firmati


@bp.post("/firmati")
@rotta("usa")
async def firmati():
    """Multipart, campo `file` ripetuto (documenti firmati o ZIP). L'app divide i caricamenti grandi in più richieste."""
    g = await giro()
    caricati = request.files.getlist("file")
    if not caricati:
        raise L.NonAmmesso("Nessun file")
    massimo, file, no = _max_byte(), [], []
    for x in caricati:
        nome = Path((x.filename or "file").replace("\\", "/")).name
        contenuto = await asyncio.to_thread(x.read, massimo + 1)
        if len(contenuto) > massimo:
            no.append(LF._riga(nome, LF.ILLEGGIBILE, f"File oltre {impostazioni().upload_max_mb} MB"))
        else:
            file.append((nome, contenuto))
    buoni, rovinati = await asyncio.to_thread(LF.apri_zip, file, massimo)
    return await _ricarica(g, buoni, [*no, *rovinati])


async def _ricarica(g: L.Giro, file: list[tuple[str, bytes]], no: list[dict[str, Any]]) -> dict[str, Any]:
    v = request.form if request.form else (request.get_json(silent=True) or {})
    esiti = await LF.ricarica(g, file, sostituisci=str(v.get("sostituisci") or "").lower() in ("1", "true"), motivo_altra_persona=v.get("motivo"),
                              chiave_cifratura=impostazioni().chiave_cifratura)  # fmt: skip
    buoni = [e for e in esiti if e["esito"] in (LF.OK, LF.SOSTITUITO)]
    audit(db(), utente(), "liquidazione", ente_id(), "FIRMATI", {"file": len(file) + len(no), "accettati": len(buoni), "motivo": v.get("motivo")})
    await db().commit()
    return {"esiti": [*esiti, *no], "accettati": len(buoni), "avvertenza": FI.AVVERTENZA}


# --------------------------------------------------------------------------- trasmissione


class AnteprimaIn(Scelta):
    nota: str | None = Field(None, max_length=4000)
    nuovo_invio: bool = False


@bp.post("/trasmissioni/anteprima")
@rotta("usa")
async def anteprima():
    dati, g = corpo(AnteprimaIn), await giro()
    piano = await LI.prepara(g, dati.fatture, nuovo_invio=dati.nuovo_invio)
    await db().commit()  # le pratiche nate ora hanno il loro codice
    predefiniti, altri = await LI.destinatari(g)
    e = await db().get(Ente, ente_id())
    parti = []
    for n, (voci, con_allegati) in enumerate(piano.parti):
        oggetto, testo, _ = LI.componi(piano, n, e.nome, g.nome, dati.nota, await LI.posta.indirizzo_app(db(), e), dati.nuovo_invio)
        parti.append({"oggetto": oggetto, "testo": testo, "fatture": [v.fattura.id for v in voci], "colonne": LI.COLONNE, "righe": LI.tabella(piano, voci),
                      "allegati": [{"nome": a["nome"], "dimensione": a["dimensione"]} for v in voci for a in v.allegati] if con_allegati else []})  # fmt: skip
    return {"parti": parti, "bloccate": piano.bloccate, "avvisi": piano.avvisi, "destinatari": predefiniti, "altri": altri, "rispondi_a": g.email,
            "canali": await LI.canali(g, impostazioni(), e)}  # fmt: skip


class TrasmissioneIn(Scelta):
    chiave: str = Field(min_length=16, max_length=64, pattern=r"^[A-Za-z0-9-]+$")
    canale: str = Field("email", max_length=12)
    destinatari: list[str] | None = Field(None, max_length=30)
    nota: str | None = Field(None, max_length=4000)
    nuovo_invio: bool = False
    salva_nel_contratto: bool = False


@bp.post("/trasmissioni")
@rotta("usa")
async def trasmetti():
    dati, g = corpo(TrasmissioneIn), await giro()
    e = await db().get(Ente, ente_id())
    t, gia = await LI.trasmetti(g, e, impostazioni(), dati.fatture, chiave=dati.chiave, canale=dati.canale, indirizzi=dati.destinatari, nota=dati.nota,
                                nuovo_invio=dati.nuovo_invio)  # fmt: skip
    risposta: dict[str, Any] = {"trasmissione": LI.vista(t), "gia_inviata": gia}
    if not gia:
        audit(db(), utente(), "liquidazione", t.id, "TRASMISSIONE", {"canale": t.canale, "stato": t.stato, "destinatari": t.destinatari, "fatture": dati.fatture})
        inviate = [i for m in t.messaggi or [] if m["stato"] == "inviata" for i in m["fatture"]]
        if dati.salva_nel_contratto and inviate:
            risposta["copia"] = await LI.salva_nel_contratto(g, inviate)
        await db().commit()
    return risposta


async def _trasmissione(g: L.Giro, trasmissione_id: str) -> Trasmissione:
    t = await db().get(Trasmissione, trasmissione_id)
    if t is None or t.ente_id != ente_id() or (g.ambito.contratti is not None and t.utente != g.username):
        raise LookupError("Trasmissione non trovata")
    return t


@bp.get("/trasmissioni")
@rotta("mostra")
async def trasmissioni():
    """Le ultime 200: quelle dell'utente, tutte per Admin e Amministrativi."""
    g = await giro()
    q = select(Trasmissione).where(Trasmissione.ente_id == ente_id())
    if g.ambito.contratti is not None:
        q = q.where(Trasmissione.utente == g.username)
    return {"trasmissioni": [LI.vista(t) for t in (await db().scalars(q.order_by(Trasmissione.created_at.desc()).limit(limite_righe(200)))).all()]}


class EsitoIn(BaseModel):
    arrivata: bool


@bp.post("/trasmissioni/<trasmissione_id>/esito")
@rotta("usa")
async def esito_trasmissione(trasmissione_id: str):
    """Per un invio interrotto a metà: l'utente dice se l'e-mail è arrivata."""
    g, dati = await giro(), corpo(EsitoIn)
    t = await _trasmissione(g, trasmissione_id)
    await LI.risolvi(g, t, dati.arrivata)
    audit(db(), utente(), "liquidazione", t.id, "ESITO", {"arrivata": dati.arrivata})
    await db().commit()
    return LI.vista(t)


@bp.post("/fatture/salva-nel-contratto")
@rotta("usa")
async def salva_nel_contratto():
    esito = await LI.salva_nel_contratto(await giro(), corpo(Scelta).fatture)
    audit(db(), utente(), "liquidazione", ente_id(), "COPIA_CONTRATTO", {"file": len(esito["salvati"])})
    await db().commit()
    return esito


# --------------------------------------------------------------------------- amministrativi


class FirmatiIn(BaseModel):
    fatture: list[str] = Field(default_factory=list, max_length=LF.MAX_FATTURE)


@bp.post("/fatture/firmati/zip")
@rotta("usa")
async def firmati_zip():
    """I documenti firmati delle fatture da liquidare in uno zip: tutte se non se ne indicano."""
    contenuto, quanti = await LI.zip_firmati(await giro(), corpo(FirmatiIn).fatture or None)
    audit(db(), utente(), "liquidazione", ente_id(), "SCARICATI", {"documenti": quanti})
    await db().commit()
    return allegato(contenuto, "application/zip", f"da_liquidare_{date.today()}.zip")


class VoceLiquidata(BaseModel):
    fattura_id: str = Field(max_length=36)
    importo: Decimal | None = None

    @field_validator("importo", mode="before")
    @classmethod
    def _importo(cls, v: Any) -> Decimal | None:
        return d(v)


class LiquidaIn(BaseModel):
    voci: list[VoceLiquidata] = Field(min_length=1, max_length=LF.MAX_FATTURE)
    data: date
    atto: str | None = Field(None, max_length=100)
    mandato: str | None = Field(None, max_length=60)
    data_mandato: date | None = None


@bp.post("/fatture/liquida")
@rotta("usa")
async def liquida():
    dati = corpo(LiquidaIn)
    esito = await LI.liquida(await giro(), [v.model_dump() for v in dati.voci], dati.data, dati.atto, (dati.mandato or "").strip() or None, dati.data_mandato)
    audit(db(), utente(), "liquidazione", ente_id(), "LIQUIDATE", {"fatture": esito["fatte"], "atto": dati.atto, "mandato": dati.mandato})
    await db().commit()
    return esito


class RimandaIn(Scelta):
    motivo: str = Field(max_length=2000)


@bp.post("/fatture/rimanda")
@rotta("usa")
async def rimanda():
    dati = corpo(RimandaIn)
    esito = await LI.rimanda(await giro(), await db().get(Ente, ente_id()), dati.fatture, dati.motivo)
    audit(db(), utente(), "liquidazione", ente_id(), "RIMANDATE", {"fatture": esito["fatte"], "motivo": dati.motivo})
    await db().commit()
    return esito


# --------------------------------------------------------------------------- impostazioni


class AttestazioneIn(BaseModel):
    titolo: str = Field(min_length=3, max_length=200)
    premessa: str = Field("", max_length=1000)
    voci: list[str] = Field(min_length=1, max_length=30)

    @field_validator("voci")
    @classmethod
    def _voci(cls, v: list[str]) -> list[str]:
        voci = list(dict.fromkeys(" ".join(x.split()) for x in v if x.strip()))
        if not voci or any(len(x) > 500 for x in voci):
            raise ValueError("Scrivi da 1 a 30 frasi, ciascuna fino a 500 caratteri")
        return voci


class ImpostazioniIn(BaseModel):
    contenuto: Literal["pdf", "attestazione", "originale"]
    attestazione: AttestazioneIn | None = None  # None: il testo proposto da AURA
    max_mb: int = Field(ge=1, le=100)
    oltre: Literal["dividi", "collegamento"]
    salva_nel_contratto: bool


@bp.put("/impostazioni")
@amministratore_ente
async def salva_impostazioni():
    dati = corpo(ImpostazioniIn).model_dump()
    r = await db().get(ImpostazioniLiquidazione, ente_id())
    if r is None:
        r = ImpostazioniLiquidazione(ente_id=ente_id())
        db().add(r)
    for k, v in dati.items():
        setattr(r, k, v)
    r.aggiornato_da = utente().username
    audit(db(), utente(), "liquidazione", ente_id(), "IMPOSTAZIONI", dati)
    await db().commit()
    return await L.impostazioni(db(), ente_id())
