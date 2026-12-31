"""AURA – Accesso agli atti (31/12/2026, progettazione/aura_accesso_atti.md): registro delle richieste, controinteressati, termini, documenti dal fascicolo,
copie oscurate, bozze delle lettere.

Permesso: scheda «Accesso agli atti» (`atti.accesso`); i documenti seguono anche le regole della ricerca nei documenti (common/ricerca_documenti.py). I dati
del richiedente non escono da qui: né scadenzario, né Chat AI, né registro delle attività. AURA prepara e non invia."""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from http import HTTPStatus
from pathlib import Path
from typing import Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select

from auth.gruppi import richiede_voce
from deps import audit, db, db_dati_ente, ente_id, impostazioni, risorse, utente
from web import ErroreApi, allegato, corpo
from common import archivio
from common import atti_aura as aa
from common import gruppi as G
from common import ricerca_documenti as rd
from common import testi_documenti as td
from common.accesso_atti import bozze as B
from common.accesso_atti import dati as D
from common.accesso_atti import norme as N
from common.accesso_atti import oscuramento as O
from common.accesso_atti import termini as T
from common.accesso_atti.modelli import SCHEDA, Controinteressato, DocumentoAccesso, Lettera, Richiesta
from common.dati_ente.modelli import Contratto
from common.dati_personali import DatiPersonaliNonDisponibili, trova_dati_personali
from common.documenti import DocumentiError
from common.models import TestoDocumento
from common.relazioni import html_relazione
from common.riservatezza import RISERVATO, rileva
from common.riservatezza.instradamento import con_livello

bp = Blueprint("accesso_atti", __name__, url_prefix="/api/v1/accesso-atti")
_mostra, _usa = richiede_voce(SCHEDA, G.MOSTRA), richiede_voce(SCHEDA, G.USA)
MIME = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "odt": "application/vnd.oasis.opendocument.text"}
INTEGRALE, OSCURATO, ESCLUSO = "integrale", "oscurato", "escluso"
MASSIMO_FASCICOLO = 500


def _rifiuta(testo: str, stato: HTTPStatus = HTTPStatus.UNPROCESSABLE_ENTITY) -> ErroreApi:
    return ErroreApi(stato, testo)


async def _richiesta(id_: int) -> Richiesta:
    r = await db().scalar(select(Richiesta).where(Richiesta.id == id_, Richiesta.ente_id == ente_id()))
    if r is None:
        raise _rifiuta("Richiesta non trovata", HTTPStatus.NOT_FOUND)
    return r


async def _figlie(modello: type, richieste: list[int]) -> dict[int, list[Any]]:
    uscita: dict[int, list[Any]] = {}
    if richieste:
        for x in (await db().scalars(select(modello).where(modello.richiesta_id.in_(richieste)).order_by(modello.id))).all():
            uscita.setdefault(x.richiesta_id, []).append(x)
    return uscita


async def _figlia(modello: type, id_: int) -> tuple[Any, Richiesta]:
    x = await db().get(modello, id_, populate_existing=True)
    if x is None:
        raise _rifiuta("Elemento non trovato", HTTPStatus.NOT_FOUND)
    return x, await _richiesta(x.richiesta_id)


def _iso(v: Any) -> Any:
    return v.isoformat(timespec="seconds") if isinstance(v, datetime) else v.isoformat() if isinstance(v, date) else v


CAMPI = ("id", "numero", "anno", "tipo", "richiedente", "contatti", "protocollo", "data", "contratto_id", "oggetto", "motivazione", "correzione_chiesta",
         "correzione_ricevuta", "aggiudicazione", "oscuramento_negato", "stato", "esito", "esito_motivo", "esito_data", "differita_al", "note")  # fmt: skip


def _riga(r: Richiesta, contro: list[Any], c: Any | None) -> dict[str, Any]:
    t = T.calcola(r, contro, date.today(), vecchio=D.vecchio_codice(c))
    aperta = r.stato in N.APERTI
    return {**{k: _iso(getattr(r, k)) for k in CAMPI}, "tipo_nome": N.TIPI[r.tipo], "contratto": f"{c.codice} – {c.oggetto_breve or c.titolo}" if c is not None else None,
            "scadenza": _iso(t.scadenza), "giorni": t.rimasti if aperta else None, "sospeso": t.sospeso and aperta, "provvisorio": t.provvisorio,
            "decidere_dal": _iso(t.decidere_dal), "consegnare_dal": _iso(t.consegnare_dal), "note_termini": t.note}  # fmt: skip


@bp.get("")
@_mostra
async def elenco():
    """Registro delle richieste, prima quelle da chiudere, con il termine calcolato."""
    righe = list((await db().scalars(select(Richiesta).where(Richiesta.ente_id == ente_id()))).all())
    contro = await _figlie(Controinteressato, [r.id for r in righe])
    contratti = await D.contratti(db_dati_ente(), {r.contratto_id for r in righe if r.contratto_id})
    uscita = [_riga(r, contro.get(r.id, []), contratti.get(r.contratto_id)) for r in righe]
    uscita.sort(key=lambda x: (x["stato"] not in N.APERTI, x["scadenza"] or "9999", -x["id"]))
    return {"richieste": uscita, "tipi": N.TIPI, "stati": N.STATI, "esiti": N.ESITI}


class RichiestaIn(BaseModel):
    tipo: Literal["documentale", "civico_semplice", "civico_generalizzato", "gara"]
    richiedente: str = Field(min_length=1, max_length=255)
    contatti: str | None = Field(None, max_length=255)
    protocollo: str | None = Field(None, max_length=60)
    data: date
    contratto_id: int | None = None
    oggetto: str = Field(min_length=1, max_length=10_000)
    motivazione: str | None = Field(None, max_length=10_000)
    correzione_chiesta: date | None = None
    correzione_ricevuta: date | None = None
    aggiudicazione: date | None = None
    oscuramento_negato: bool = False
    stato: Literal["Ricevuta", "In istruttoria", "Da correggere", "Conclusa", "Ritirata"] = N.RICEVUTA
    esito: Literal["Accoglimento", "Accoglimento parziale", "Differimento", "Diniego"] | None = None
    esito_motivo: str | None = Field(None, max_length=20_000)
    esito_data: date | None = None
    differita_al: date | None = None
    note: str | None = Field(None, max_length=10_000)

    @field_validator("*", mode="before")
    @classmethod
    def _vuoti(cls, v: Any) -> Any:
        return None if isinstance(v, str) and not v.strip() else v


async def _controlla(x: RichiestaIn) -> None:
    oggi = date.today()
    if x.data > oggi:
        raise _rifiuta("La data della richiesta è nel futuro")
    for campo, nome in (("correzione_chiesta", "La richiesta di correzione"), ("esito_data", "L'esito")):
        if (v := getattr(x, campo)) and v < x.data:
            raise _rifiuta(f"{nome} viene prima della richiesta")
    if x.correzione_ricevuta and (x.correzione_chiesta is None or x.correzione_ricevuta < x.correzione_chiesta):
        raise _rifiuta("La richiesta corretta arriva dopo la domanda di correzione: controlla le date")
    if x.stato == N.CONCLUSA and (not x.esito or not x.esito_data):
        raise _rifiuta("Per chiudere la richiesta servono esito e data")
    if x.esito and x.esito != N.ACCOLTA and not x.esito_motivo:
        raise _rifiuta(f"{x.esito}: scrivi il motivo")
    if x.esito == N.DIFFERITA and not x.differita_al:
        raise _rifiuta("Il differimento deve dire fino a quando")
    if x.contratto_id is not None and not await D.contratti(db_dati_ente(), [x.contratto_id]):
        raise _rifiuta("Contratto inesistente")


@bp.post("")
@_usa
async def crea():
    """Registra una richiesta di accesso; il numero è progressivo nell'anno."""
    x, s = corpo(RichiestaIn), db()
    await _controlla(x)
    ultimo = await s.scalar(select(func.max(Richiesta.numero)).where(Richiesta.ente_id == ente_id(), Richiesta.anno == x.data.year))
    r = Richiesta(ente_id=ente_id(), anno=x.data.year, numero=(ultimo or 0) + 1, creata_da=utente().username, **x.model_dump())
    s.add(r)
    await s.flush()
    audit(s, utente(), "accesso_atti", r.id, "CREATA", {"tipo": r.tipo})
    await s.commit()
    return await _scheda(r), HTTPStatus.CREATED


@bp.put("/<int:id_>")
@_usa
async def modifica(id_: int):
    """Salva i dati della richiesta. Anno e numero non cambiano."""
    x, s, r = corpo(RichiestaIn), db(), await _richiesta(id_)
    await _controlla(x)
    prima = r.stato
    if x.contratto_id != r.contratto_id and (await _figlie(DocumentoAccesso, [id_])).get(id_):
        raise _rifiuta("Ci sono già documenti scelti dal fascicolo di questo contratto: toglili prima di cambiarlo", HTTPStatus.CONFLICT)
    for k, v in x.model_dump().items():
        setattr(r, k, v)
    if prima != r.stato:
        audit(s, utente(), "accesso_atti", r.id, "STATO", {"da": prima, "a": r.stato})
    await s.commit()
    return await _scheda(r)


@bp.delete("/<int:id_>")
@_usa
async def elimina(id_: int):
    """Elimina una richiesta scritta per errore, con controinteressati, documenti scelti e bozze. Quelle concluse restano."""
    s, r = db(), await _richiesta(id_)
    if r.stato == N.CONCLUSA:
        raise _rifiuta("Una richiesta conclusa resta nel registro", HTTPStatus.CONFLICT)
    percorsi = []
    for modello in (Controinteressato, DocumentoAccesso, Lettera):
        for x in (await _figlie(modello, [id_])).get(id_, []):
            percorsi += [p for p in (getattr(x, "copia", None), getattr(x, "lavoro", None)) if p]
            await s.delete(x)
    await s.delete(r)
    audit(s, utente(), "accesso_atti", id_, "ELIMINATA", {"numero": f"{r.numero}/{r.anno}"})
    await s.commit()
    for p in percorsi:
        archivio.elimina(impostazioni().archivio_dir, p)
    return "", HTTPStatus.NO_CONTENT


async def _scheda(r: Richiesta) -> dict[str, Any]:
    contro = (await _figlie(Controinteressato, [r.id])).get(r.id, [])
    documenti = (await _figlie(DocumentoAccesso, [r.id])).get(r.id, [])
    lettere = (await _figlie(Lettera, [r.id])).get(r.id, [])
    c = (await D.contratti(db_dati_ente(), [r.contratto_id])).get(r.contratto_id) if r.contratto_id else None
    nomi = {x.nome.strip().lower() for x in contro}
    proposti = [p for p in await D.imprese(db_dati_ente(), c) if p["nome"].lower() not in nomi] if c is not None and r.tipo in N.CON_CONTROINTERESSATI else []
    visibili = await _visibili(r, documenti)
    return {
        "richiesta": _riga(r, contro, c),
        "controinteressati": [{**{k: _iso(getattr(x, k)) for k in ("id", "nome", "contatti", "comunicazione", "ricevuta", "opposizione", "opposizione_testo", "avviso_ricevuto")},
                               "opposizione_entro": _iso(T.opposizione_entro(x))} for x in contro],
        "proposti": proposti,
        "documenti": [_documento(x) if x.id in visibili else {"id": x.id, "nome": "Documento non visibile con i tuoi permessi", "nascosto": True} for x in documenti],
        "lettere": [{"id": x.id, "tipo": x.tipo, "titolo": x.titolo, "testo": x.testo, "aggiornata_il": _iso(x.aggiornata_il)} for x in lettere],
        "tipi_lettera": B.LETTERE,
    }  # fmt: skip


@bp.get("/<int:id_>")
@_mostra
async def scheda(id_: int):
    """La richiesta con termini, controinteressati (e imprese proposte), documenti e bozze."""
    return await _scheda(await _richiesta(id_))


@bp.get("/contratti")
@_mostra
async def contratti():
    """Contratti da collegare, cercati per codice, CIG o oggetto."""
    dbd = db_dati_ente()
    if dbd is None:
        return {"voci": []}
    q = select(Contratto.id, Contratto.codice, Contratto.oggetto_breve, Contratto.titolo).where(Contratto.valido_al.is_(None))
    for p in (request.args.get("q") or "").split()[:6]:
        q = q.where(Contratto.codice.contains(p, autoescape=True) | Contratto.titolo.contains(p, autoescape=True) | Contratto.cig.contains(p, autoescape=True))
    righe = (await dbd.execute(q.order_by(Contratto.anno.desc(), Contratto.codice.desc()).limit(30))).all()
    return {"voci": [{"id": x.id, "etichetta": f"{x.codice} – {x.oggetto_breve or x.titolo}"} for x in righe]}


# --------------------------------------------------------------------------- controinteressati

class ControinteressatoIn(BaseModel):
    nome: str = Field(min_length=1, max_length=255)
    contatti: str | None = Field(None, max_length=255)
    comunicazione: date | None = None
    ricevuta: date | None = None
    opposizione: date | None = None
    opposizione_testo: str | None = Field(None, max_length=20_000)
    avviso_ricevuto: date | None = None


def _controlla_contro(x: ControinteressatoIn, r: Richiesta) -> None:
    if x.comunicazione and x.comunicazione < r.data:
        raise _rifiuta("La comunicazione viene prima della richiesta")
    for campo, nome in (("ricevuta", "La ricezione"), ("opposizione", "L'opposizione"), ("avviso_ricevuto", "L'avviso")):
        if (v := getattr(x, campo)) and (x.comunicazione is None or v < x.comunicazione):
            raise _rifiuta(f"{nome} viene dopo la comunicazione: scrivi anche quella data")


@bp.post("/<int:id_>/controinteressati")
@_usa
async def aggiungi_controinteressato(id_: int):
    """Aggiunge un controinteressato, proposto dalle imprese del contratto o scritto a mano."""
    x, r = corpo(ControinteressatoIn), await _richiesta(id_)
    _controlla_contro(x, r)
    db().add(Controinteressato(richiesta_id=id_, **x.model_dump()))
    await db().commit()
    return await _scheda(r), HTTPStatus.CREATED


@bp.put("/controinteressati/<int:id_>")
@_usa
async def modifica_controinteressato(id_: int):
    """Date di comunicazione, ricezione e opposizione del controinteressato."""
    x = corpo(ControinteressatoIn)
    c, r = await _figlia(Controinteressato, id_)
    _controlla_contro(x, r)
    for k, v in x.model_dump().items():
        setattr(c, k, v)
    await db().commit()
    return await _scheda(r)


@bp.delete("/controinteressati/<int:id_>")
@_usa
async def togli_controinteressato(id_: int):
    c, r = await _figlia(Controinteressato, id_)
    await db().delete(c)
    await db().commit()
    return await _scheda(r)


# --------------------------------------------------------------------------- documenti

async def _permessi() -> rd.Permessi:
    return await rd.permessi(db(), db_dati_ente(), utente(), ente_id())


async def _visibili(r: Richiesta, documenti: list[DocumentoAccesso]) -> set[int]:
    """I documenti che l'utente può vedere: valgono i permessi di adesso sul contratto, non quelli di chi li ha scelti."""
    if not documenti:
        return set()
    p = await _permessi()
    return {x.id for x in documenti} if p.contratto_visibile(str(r.contratto_id)) else set()


async def _mio(id_: int) -> tuple[DocumentoAccesso, Richiesta]:
    d, r = await _figlia(DocumentoAccesso, id_)
    if d.id not in await _visibili(r, [d]):
        raise _rifiuta("Documento non trovato", HTTPStatus.NOT_FOUND)
    return d, r


def _documento(x: DocumentoAccesso) -> dict[str, Any]:
    a = x.analisi or {}
    dati = a.get("dati") or []
    return {"id": x.id, "nome": x.nome, "formato": x.formato, "decisione": x.decisione, "motivo": x.motivo, "impedimento": O.ammesso(x.formato),
            "copia_il": _iso(x.copia_il), "pagine": len(a.get("pagine") or []), "dati": len(dati), "da_confermare": sum(1 for v in dati if v.get("copri") is None)}  # fmt: skip


@bp.get("/<int:id_>/fascicolo")
@_mostra
async def fascicolo(id_: int):
    """I file del fascicolo del contratto che l'utente può vedere, da scegliere per la richiesta."""
    r = await _richiesta(id_)
    if r.contratto_id is None:
        return {"documenti": [], "avviso": "Collega prima il contratto"}
    q = select(TestoDocumento.id, TestoDocumento.nome, TestoDocumento.fase, TestoDocumento.formato).where(
        rd.condizione(await _permessi()), TestoDocumento.origine == td.ORIGINE_CONTRATTI, TestoDocumento.contratto_id == str(r.contratto_id))
    if testo := (request.args.get("q") or "").strip():
        q = q.where(TestoDocumento.nome.contains(testo, autoescape=True))
    righe = (await db().execute(q.order_by(TestoDocumento.fase, TestoDocumento.nome).limit(MASSIMO_FASCICOLO + 1))).all()
    avviso = "Nessun file visibile nel fascicolo: la cartella può essere vuota o fuori dai tuoi permessi" if not righe else None
    if len(righe) > MASSIMO_FASCICOLO:
        avviso = f"Primi {MASSIMO_FASCICOLO} file: cerca per nome"
    return {"documenti": [{"id": x.id, "nome": x.nome, "fase": x.fase, "impedimento": O.ammesso(x.formato)} for x in righe[:MASSIMO_FASCICOLO]], "avviso": avviso}


class Scelti(BaseModel):
    documenti: list[str] = Field(min_length=1, max_length=100)


@bp.post("/<int:id_>/documenti")
@_usa
async def aggiungi_documenti(id_: int):
    """Aggiunge alla richiesta i file scelti dal fascicolo."""
    ids, r = set(corpo(Scelti).documenti), await _richiesta(id_)
    q = select(TestoDocumento).where(rd.condizione(await _permessi()), TestoDocumento.origine == td.ORIGINE_CONTRATTI,
                                     TestoDocumento.contratto_id == str(r.contratto_id), TestoDocumento.id.in_(ids))  # fmt: skip
    trovati = list((await db().scalars(q)).all())
    if len(trovati) != len(ids):
        raise _rifiuta("Un documento non c'è più o non è nel fascicolo del contratto: ricarica l'elenco", HTTPStatus.NOT_FOUND)
    gia = {x.documento_id for x in (await _figlie(DocumentoAccesso, [id_])).get(id_, [])}
    db().add_all([DocumentoAccesso(richiesta_id=id_, documento_id=x.id, nome=x.nome, percorso=x.percorso, formato=x.formato) for x in trovati if x.id not in gia])
    await db().commit()
    return await _scheda(r), HTTPStatus.CREATED


class DecisioneIn(BaseModel):
    decisione: Literal["integrale", "oscurato", "escluso"]
    motivo: str | None = Field(None, max_length=5_000)


@bp.put("/documenti/<int:id_>")
@_usa
async def decidi_documento(id_: int):
    """Integrale, con parti oscurate o escluso, con il motivo."""
    x = corpo(DecisioneIn)
    d, r = await _mio(id_)
    if x.decisione == OSCURATO and (motivo := O.ammesso(d.formato)):
        raise _rifiuta(motivo)
    if x.decisione == ESCLUSO and not (x.motivo or "").strip():
        raise _rifiuta("Scrivi perché il documento è escluso")
    d.decisione, d.motivo = x.decisione, (x.motivo or "").strip() or None
    await db().commit()
    return await _scheda(r)


@bp.delete("/documenti/<int:id_>")
@_usa
async def togli_documento(id_: int):
    """Toglie il documento dalla richiesta con la sua copia oscurata. L'originale non si tocca."""
    d, r = await _mio(id_)
    percorsi = [p for p in (d.copia, d.lavoro) if p]
    await db().delete(d)
    await db().commit()
    for p in percorsi:
        archivio.elimina(impostazioni().archivio_dir, p)
    return await _scheda(r)


# --------------------------------------------------------------------------- oscuramento

async def _originale(d: DocumentoAccesso) -> bytes:
    """Il file del fascicolo, letto sotto la cartella dei contratti."""
    radice = await aa.percorso(db(), aa.CHIAVE_CONTRATTI, ente_id()) or aa.radice_contratti()
    await db().commit()  # niente transazione aperta mentre si legge dalla rete

    def leggi() -> bytes:
        base = Path(radice).resolve()
        file = (base / d.percorso.replace("\\", "/")).resolve()
        if base not in file.parents or not file.is_file():
            raise FileNotFoundError
        if file.stat().st_size > impostazioni().upload_max_mb * 1024 * 1024:
            raise O.NonOscurabile(f"Il file supera {impostazioni().upload_max_mb} MB")
        return file.read_bytes()

    try:
        return await asyncio.to_thread(leggi)
    except (OSError, TypeError) as e:
        raise _rifiuta("Il file non si legge dalla cartella dei contratti: può essere stato spostato", HTTPStatus.CONFLICT) from e


async def _pdf(d: DocumentoAccesso) -> bytes:
    """Il PDF su cui sono state cercate le parti da coprire; rifiuta se l'originale è cambiato nel frattempo."""
    originale = await _originale(d)
    if d.sha256 != td.impronta(originale):
        raise _rifiuta("Il documento è cambiato dopo l'analisi: ripetila", HTTPStatus.CONFLICT)
    return archivio.leggi(impostazioni().archivio_dir, d.lavoro) if d.lavoro else originale


def _vista(d: DocumentoAccesso) -> dict[str, Any]:
    a = d.analisi or {}
    return {"id": d.id, "nome": d.nome, "copia_il": _iso(d.copia_il), "pagine": a.get("pagine") or [], "dati": a.get("dati") or [],
            "intere": a.get("intere") or [], "escluse": a.get("escluse") or [], "viste": a.get("viste") or []}  # fmt: skip


@bp.get("/documenti/<int:id_>/oscuramento")
@_mostra
async def oscuramento(id_: int):
    """Pagine del documento, dati proposti e scelte fatte."""
    return _vista((await _mio(id_))[0])


@bp.post("/documenti/<int:id_>/oscuramento")
@_usa
async def inizia_oscuramento(id_: int):
    """Legge le pagine del documento (un Word prima diventa PDF). Le scelte di prima si azzerano."""
    d, _ = await _mio(id_)
    if motivo := O.ammesso(d.formato):
        raise _rifiuta(motivo)
    try:
        originale = await _originale(d)
        lavoro, contenuto = None, originale
        if (d.formato or "").lower() in O.DA_CONVERTIRE:
            contenuto = await risorse().documenti.converti(originale, d.nome, "pdf")
        pagine = await asyncio.to_thread(O.pagine, contenuto)
    except O.NonOscurabile as e:
        raise _rifiuta(str(e)) from e
    except DocumentiError as e:
        raise _rifiuta("La conversione in PDF non è riuscita: AURA non può produrre la copia oscurata", HTTPStatus.BAD_GATEWAY) from e
    if contenuto is not originale:
        lavoro = (await asyncio.to_thread(archivio.salva, impostazioni().archivio_dir, contenuto, "lavoro.pdf")).percorso
    vecchi = [p for p in (d.lavoro, d.copia) if p]
    d.sha256, d.lavoro, d.copia, d.copia_sha256, d.copia_il, d.copia_da = td.impronta(originale), lavoro, None, None, None, None
    d.decisione = OSCURATO
    d.analisi = {"pagine": [{"pagina": p.numero, "senza_testo": p.senza_testo, "immagini": p.immagini, "cercata": False} for p in pagine], "dati": [], "intere": [], "escluse": [], "viste": []}
    await db().commit()
    for p in vecchi:
        archivio.elimina(impostazioni().archivio_dir, p)
    return _vista(d)


def _contesto(testo: str, inizio: int, fine: int) -> str:
    return " ".join(f"{testo[max(0, inizio - 60):inizio]}[{testo[inizio:fine]}]{testo[fine:fine + 60]}".split())


def _aggiungi(dati: list[dict[str, Any]], pagina: O.Pagina, trovati: list[tuple[int, int, str, str | None]], copri: bool | None = None) -> list[dict[str, Any]]:
    """I dati con i tratti nuovi della pagina. Un tratto già compreso in un altro non si ripete; se lo supera ne nasce uno solo, più lungo, da confermare
    di nuovo. Con `copri` vero (testo aggiunto a mano) il tratto è già confermato."""
    uscita = list(dati)
    for inizio, fine, categoria, motivo in sorted(trovati, key=lambda x: (x[0] - x[1], x[0])):
        tocca = [x for x in uscita if x["pagina"] == pagina.numero and x["inizio"] < fine and inizio < x["fine"]]
        if any(x["inizio"] <= inizio and fine <= x["fine"] for x in tocca):
            if copri:
                uscita = [{**x, "copri": True} if x in tocca else x for x in uscita]
            continue
        da, al = min([inizio, *(x["inizio"] for x in tocca)]), max([fine, *(x["fine"] for x in tocca)])
        uscita = [x for x in uscita if x not in tocca]
        uscita.append({"id": f"{pagina.numero}-{da}-{al}", "pagina": pagina.numero, "inizio": da, "fine": al, "testo": pagina.testo[da:al], "categoria": categoria,
                       "motivo": motivo, "contesto": _contesto(pagina.testo, da, al), "copri": copri})  # fmt: skip
    return sorted(uscita, key=lambda x: (x["pagina"], x["inizio"]))


async def _salva_analisi(d: DocumentoAccesso, a: dict[str, Any]) -> None:
    """Le scelte nuove; la copia fatta con quelle di prima non vale più e si toglie."""
    vecchia = d.copia if a != (d.analisi or {}) else None
    if vecchia:
        d.copia = d.copia_sha256 = d.copia_il = d.copia_da = None
    d.analisi = a
    await db().commit()
    if vecchia:
        archivio.elimina(impostazioni().archivio_dir, vecchia)


async def _pagina(d: DocumentoAccesso, numero: int) -> O.Pagina:
    pagine = await asyncio.to_thread(O.pagine, await _pdf(d))
    if not 1 <= numero <= len(pagine):
        raise _rifiuta("Pagina inesistente")
    return pagine[numero - 1]


@bp.post("/documenti/<int:id_>/oscuramento/pagine/<int:numero>")
@_usa
async def cerca_dati(id_: int, numero: int):
    """Propone i dati personali da coprire in una pagina: regole fisse (codici fiscali, IBAN, recapiti) e modello interno. Una pagina per volta."""
    d, _ = await _mio(id_)
    if not d.analisi:
        raise _rifiuta("Avvia prima l'analisi del documento", HTTPStatus.CONFLICT)
    p, avviso = await _pagina(d, numero), None
    trovati = [(x.inizio, x.fine, x.categoria, None) for x in rileva(p.testo) if x.categoria not in ("MARCATURA_RISERVATO", "POD", "PDR")]
    llm = risorse().llm
    if p.senza_testo:
        avviso = "Pagina senza testo: AURA non può leggerla. Guardala e scegli se coprirla tutta, lasciarla fuori o darla così"
    elif llm is None:
        avviso = "Modello non disponibile: cercati solo codici fiscali, IBAN e recapiti. Aggiungi a mano nomi e indirizzi"
    else:
        try:
            with con_livello(RISERVATO):
                trovati += [(x.inizio, x.fine, x.categoria, x.motivo) for x in await trova_dati_personali(llm, p.testo, interattiva=True)]
        except DatiPersonaliNonDisponibili:
            avviso = "Il modello non ha risposto: cercati solo codici fiscali, IBAN e recapiti. Riprova o aggiungi a mano"
    d, _ = await _mio(id_)  # riletto: la risposta del modello può durare e intanto qualcuno può aver scelto
    a = dict(d.analisi or {})
    a["dati"] = _aggiungi(a.get("dati") or [], p, trovati)
    a["pagine"] = [{**x, "cercata": True, "avviso": avviso} if x["pagina"] == numero else x for x in a["pagine"]]
    await _salva_analisi(d, a)
    return _vista(d)


class ScelteIn(BaseModel):
    dati: dict[str, bool | None] = Field(default_factory=dict)  # id del dato -> copri
    intere: list[int] | None = None  # pagine da coprire tutte
    escluse: list[int] | None = None  # pagine da lasciare fuori
    viste: list[int] | None = None  # pagine senza testo guardate: si danno così
    aggiungi: str | None = Field(None, min_length=2, max_length=500)  # testo da coprire ovunque


@bp.put("/documenti/<int:id_>/oscuramento")
@_usa
async def scegli(id_: int):
    """Conferma o scarta i dati uno per uno, sceglie le pagine e aggiunge a mano un testo da coprire."""
    x = corpo(ScelteIn)
    d, _ = await _mio(id_)
    if not d.analisi:
        raise _rifiuta("Avvia prima l'analisi del documento", HTTPStatus.CONFLICT)
    nuovi: list[tuple[O.Pagina, list[tuple[int, int, str, str | None]]]] = []
    if x.aggiungi:
        cercato = x.aggiungi.strip().lower()
        for p in await asyncio.to_thread(O.pagine, await _pdf(d)):
            t, i, qui = p.testo.lower(), 0, []
            while len(t) == len(p.testo) and cercato and (i := t.find(cercato, i)) >= 0:
                qui.append((i, i + len(cercato), "AGGIUNTO", None))
                i += len(cercato)
            if qui:
                nuovi.append((p, qui))
        if not nuovi:
            raise _rifiuta(f"«{x.aggiungi}» non si trova nel testo: può essere spezzato fra due righe o dentro un'immagine")
        d, _ = await _mio(id_)
    a = dict(d.analisi or {})
    a["dati"] = [{**v, "copri": x.dati[v["id"]]} if v["id"] in x.dati else v for v in a.get("dati") or []]
    for p, qui in nuovi:
        a["dati"] = _aggiungi(a["dati"], p, qui, True)
    numeri = {p["pagina"] for p in a["pagine"]}
    for k in ("intere", "escluse", "viste"):
        if (v := getattr(x, k)) is not None:
            a[k] = sorted(set(v) & numeri)
    await _salva_analisi(d, a)
    return _vista(d)


@bp.post("/documenti/<int:id_>/copia")
@_usa
async def produci_copia(id_: int):
    """Produce la copia oscurata, dopo che ogni pagina è stata cercata e ogni dato confermato o scartato."""
    d, r = await _mio(id_)
    a = d.analisi or {}
    intere, escluse, viste = (set(a.get(k) or []) for k in ("intere", "escluse", "viste"))
    decise = intere | escluse
    if not a.get("pagine"):
        raise _rifiuta("Avvia prima l'analisi del documento", HTTPStatus.CONFLICT)
    if da_cercare := [p["pagina"] for p in a["pagine"] if not p.get("cercata") and p["pagina"] not in decise]:
        raise _rifiuta(f"Pagine non ancora controllate: {', '.join(map(str, da_cercare[:10]))}", HTTPStatus.CONFLICT)
    if cieche := [p["pagina"] for p in a["pagine"] if p["senza_testo"] and p["pagina"] not in decise | viste]:
        raise _rifiuta(f"Pagine senza testo da decidere: {', '.join(map(str, cieche[:10]))}", HTTPStatus.CONFLICT)
    if dubbi := sum(1 for x in a["dati"] if x["copri"] is None and x["pagina"] not in decise):
        raise _rifiuta(f"Dati ancora da confermare o scartare: {dubbi}", HTTPStatus.CONFLICT)
    coperture = [O.Copertura(x["pagina"], x["inizio"], x["fine"]) for x in a["dati"] if x["copri"]]
    try:
        copia = await asyncio.to_thread(O.oscura, await _pdf(d), coperture, intere, escluse)
    except O.NonOscurabile as e:
        raise _rifiuta(str(e)) from e
    salvata = await asyncio.to_thread(archivio.salva, impostazioni().archivio_dir, copia.contenuto, "copia.pdf")
    d, r = await _mio(id_)
    if (d.analisi or {}) != a:
        archivio.elimina(impostazioni().archivio_dir, salvata.percorso)
        raise _rifiuta("Le scelte sono cambiate durante il lavoro: riprova", HTTPStatus.CONFLICT)
    vecchia, d.copia, d.copia_sha256 = d.copia, salvata.percorso, salvata.sha256
    d.copia_il, d.copia_da, d.decisione = datetime.now().replace(microsecond=0), utente().username, OSCURATO
    audit(db(), utente(), "accesso_atti", r.id, "COPIA_OSCURATA", {"documento": d.id, "pagine": copia.pagine, "coperture": copia.coperte, "sha256": salvata.sha256})
    await db().commit()
    if vecchia:
        archivio.elimina(impostazioni().archivio_dir, vecchia)
    return {"pagine": copia.pagine, "coperte": copia.coperte, "copia_il": _iso(d.copia_il)}


@bp.get("/documenti/<int:id_>/copia")
@_usa
async def scarica_copia(id_: int):
    """La copia oscurata, da ricontrollare prima della consegna. L'originale si apre dal fascicolo del contratto."""
    d, _ = await _mio(id_)
    if not d.copia:
        raise _rifiuta("La copia oscurata non è ancora stata prodotta", HTTPStatus.NOT_FOUND)
    nome = "".join(c if c.isascii() and (c.isalnum() or c in "-_ ") else "_" for c in Path(d.nome).stem)[:80]
    return allegato(archivio.leggi(impostazioni().archivio_dir, d.copia), "application/pdf", f"{nome} - copia oscurata.pdf")


# --------------------------------------------------------------------------- bozze delle lettere

class LetteraIn(BaseModel):
    tipo: Literal["controinteressati", "accoglimento", "parziale", "diniego"]


@bp.post("/<int:id_>/lettere")
@_usa
async def crea_lettere(id_: int):
    """Prepara la bozza dai dati della richiesta; quella ai controinteressati, una per ognuno non ancora avvisato. Nessun invio."""
    tipo, r, s = corpo(LetteraIn).tipo, await _richiesta(id_), db()
    contro = (await _figlie(Controinteressato, [id_])).get(id_, [])
    documenti = (await _figlie(DocumentoAccesso, [id_])).get(id_, [])
    c = (await D.contratti(db_dati_ente(), [r.contratto_id])).get(r.contratto_id) if r.contratto_id else None
    comune = {"contratto": c.codice if c is not None else "", "consegnare_dal": T.calcola(r, contro, date.today(), vecchio=D.vecchio_codice(c)).consegnare_dal}
    if tipo == B.CONTROINTERESSATI:
        if not (destinatari := [x for x in contro if not x.comunicazione]):
            raise _rifiuta("Nessun controinteressato da avvisare: aggiungilo, o togli la data della comunicazione", HTTPStatus.CONFLICT)
        testi = [B.componi(tipo, r, documenti, contro, scritto_a=x, **comune) for x in destinatari]
    else:
        testi = [B.componi(tipo, r, documenti, contro, **comune)]
    s.add_all([Lettera(richiesta_id=id_, tipo=tipo, titolo=t[:255], testo=x, creata_da=utente().username) for t, x in testi])
    await s.commit()
    return await _scheda(r), HTTPStatus.CREATED


class TestoLettera(BaseModel):
    titolo: str = Field(min_length=1, max_length=255)
    testo: str = Field(min_length=1, max_length=50_000)


@bp.put("/lettere/<int:id_>")
@_usa
async def modifica_lettera(id_: int):
    x = corpo(TestoLettera)
    y, r = await _figlia(Lettera, id_)
    y.titolo, y.testo = x.titolo, x.testo
    await db().commit()
    return await _scheda(r)


@bp.delete("/lettere/<int:id_>")
@_usa
async def elimina_lettera(id_: int):
    y, r = await _figlia(Lettera, id_)
    await db().delete(y)
    await db().commit()
    return await _scheda(r)


@bp.get("/lettere/<int:id_>/file")
@_usa
async def scarica_lettera(id_: int):
    """La bozza in Word o LibreOffice, da completare e protocollare fuori da AURA."""
    formato = request.args.get("formato", "docx")
    if formato not in MIME:
        raise _rifiuta("Formato: docx o odt")
    y, r = await _figlia(Lettera, id_)
    pagina, nome = html_relazione(y.titolo, "Bozza", [{"testo": y.testo}]), f"accesso {r.numero}-{r.anno} {y.tipo}.{formato}"
    await db().commit()  # niente transazione aperta durante la conversione
    try:
        contenuto = await risorse().documenti.converti(pagina.encode(), "lettera.html", formato)
    except DocumentiError as e:
        raise _rifiuta(str(e), HTTPStatus.BAD_GATEWAY) from e
    return allegato(contenuto, MIME[formato], nome)
