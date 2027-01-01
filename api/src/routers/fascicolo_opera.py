"""Procedimento → Fascicolo dell'opera (progettazione/aura_esecuzione_varianti_fascicolo.md). Tutto sotto /api/v1/fascicolo.

    GET  /<contratto_id>?incarichi=tutti|1,2      documenti attesi e presenti per fase; a scelta anche gli incarichi collegati
    PUT  /<contratto_id>/attesi/<codice>          abbina file o segna «non necessario»
    POST /<contratto_id>/firme                    se i file indicati hanno una firma digitale
    GET  /<contratto_id>/pacchetti                registro dei pacchetti; GET /<contratto_id>/pacchetti/<id> con l'elenco dei file
    POST /<contratto_id>/pacchetti                prepara e scarica lo zip, e lo registra
    GET  /attesi                                  elenco dei documenti attesi; POST, PUT /attesi/<codice>, DELETE: solo l'amministratore

I file restano nella cartella del contratto. Il pacchetto si scarica e basta: AURA non lo conserva e non lo invia."""

from __future__ import annotations

import asyncio
import tempfile
import uuid
from datetime import date
from http import HTTPStatus
from typing import Any, Literal

from flask import Blueprint, request, send_file
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from auth.gruppi import richiede_voce
from common import atti_aura as aa
from common import gruppi as G
from common.contabilita.modelli import EMESSO, Certificato, Firmato, Sal
from common.manutenzione.archivio import pulisci
from common.models import Ruolo
from common.procedimento import fascicolo_opera as F
from common.procedimento.fascicolo_modelli import DocumentoAtteso, PacchettoFascicolo, SceltaFascicolo
from deps import audit, db, ente, ente_id, utente
from routers import procedimento as PR
from web import ErroreApi, corpo, nessun_contenuto

bp = Blueprint("fascicolo_opera", __name__, url_prefix="/api/v1/fascicolo")
NON_VALIDO = HTTPStatus.UNPROCESSABLE_ENTITY


def _scheda(livello: str = G.MOSTRA):
    return richiede_voce("procedimento", livello, scheda=lambda _k: "fascicolo")


def _solo_admin() -> None:
    if not utente().ha_ruolo(Ruolo.ADMIN):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "L'elenco dei documenti attesi lo cambia solo l'amministratore")


# --------------------------------------------------------------------------- lettura


async def _attesi() -> list[F.Atteso]:
    A = DocumentoAtteso
    return F.attesi((await db().scalars(select(A).where(A.ente_id == ente_id()))).all())


async def _sezione(d: PR.Dati, attesi: list[F.Atteso], ruolo: str | None = None) -> F.Sezione:
    fasi, info = await PR._stato_fasi(d, [])
    cartella = info["cartella"]
    file = await asyncio.to_thread(F.elenca, cartella, info["documenti"]) if cartella else []
    s = SceltaFascicolo
    scelte = {x.atteso: x for x in (await db().scalars(select(s).where(s.ente_id == ente_id(), s.contratto_id == d.c.id))).all()}
    atti: dict[str | None, list[dict[str, Any]]] = {}
    for b, fase in await PR._atti(d):
        atti.setdefault(fase, []).append({"id": b.id, "nome": (b.oggetto or "").strip() or b.tipologia_atto, "data": (b.data_adozione_prevista or b.created_at.date()).isoformat()})
    titolo = " ".join(x for x in (d.c.codice, d.c.titolo) if x) or f"Contratto {d.id}"
    x = F.sezione(d.id, titolo, cartella, fasi, file, attesi, scelte, atti, d.affidamento.natura, ruolo=ruolo, avvisi=info["avvisi"])
    F.dalla_contabilita(x.righe, await _contabilita(d))
    return x


async def _contabilita(d: PR.Dati) -> dict[str, list[tuple[str, bool]]]:
    """SAL e certificati emessi di Contabilità, senza importi: numero e presenza della copia firmata."""
    out: dict[str, list[tuple[str, bool]]] = {}
    for codice, tipo, nome, m, altro in (("49-sal", "sal", "SAL", Sal, ()), ("49-certificati", "certificato", "certificato", Certificato, (Certificato.stato == EMESSO,))):
        righe = (await db().execute(select(m.id, m.numero).where(m.ente_id == ente_id(), m.contratto_id == d.c.id, m.eliminato_il.is_(None), *altro).order_by(m.numero))).all()
        firmati = set((await db().scalars(select(Firmato.oggetto_id).where(Firmato.ente_id == ente_id(), Firmato.tipo == tipo, Firmato.oggetto_id.in_([r.id for r in righe])))).all()) if righe else set()
        if righe:
            out[codice] = [(f"{nome} n. {r.numero}", r.id in firmati) for r in righe]
    return out


async def _incarichi(d: PR.Dati) -> list[dict[str, Any]]:
    """Gli incarichi collegati con un contratto, una volta sola anche con più ruoli."""
    out: dict[str, dict[str, Any]] = {}
    for x in await PR._incarichi(d):
        if x["contratto_id"]:
            v = out.setdefault(x["contratto_id"], {"contratto_id": x["contratto_id"], "contratto": x["contratto"], "oggetto": x["oggetto"], "nome": x["nome"], "ruoli": []})
            v["ruoli"].append(x["tipo_ruolo"] or x["titolo"])
    return list(out.values())


async def _sezioni(d: PR.Dati, chiesti: list[str]) -> list[F.Sezione]:
    """L'opera e gli incarichi [chiesti] (id, o «tutti»): solo quelli davvero collegati."""
    attesi = await _attesi()
    incarichi = {x["contratto_id"]: x for x in await _incarichi(d)} if chiesti else {}
    if chiesti != ["tutti"] and (estranei := [i for i in chiesti if i not in incarichi]):
        raise ErroreApi(NON_VALIDO, f"L'incarico {estranei[0]} non è collegato a questo contratto")
    sezioni = [await _sezione(d, attesi)]
    for i, x in incarichi.items():
        if chiesti == ["tutti"] or i in chiesti:
            sezioni.append(await _sezione(await PR._leggi(int(i)), attesi, ", ".join(dict.fromkeys(x["ruoli"]))))
    return sezioni


def _riga(r: F.Riga) -> dict[str, Any]:
    a, s = r.atteso, r.scelta
    return {"codice": a.codice, "fase": a.fase, "nome": a.nome, "stato": r.stato, "stato_nome": F.STATI[r.stato], "perche": r.perche, "riferimento": r.regola.riferimento if r.regola else "",
            "a_mano": r.a_mano, "file": [f.percorso for f in r.file], "file_spariti": r.mancano, "atti": r.atti, "non_necessario": bool(s and s.non_necessario),
            "motivo": s.motivo if s else None, "scelto_da": s.modificato_da if s and (s.non_necessario or s.abbinati) else None, "versione": s.versione if s else None}  # fmt: skip


def _vista(s: F.Sezione, modificabile: bool) -> dict[str, Any]:
    fasi = []
    for f in s.fasi:
        righe, file = [r for r in s.righe if r.atteso.fase == f.codice], [x for x in s.file if x.fase == f.codice]
        if righe or file:
            fasi.append({"codice": f.codice, "cartella": f.cartella, "nome": f.nome, "necessita": f.esito, "attesi": [_riga(r) for r in righe],
                         "file": [{"percorso": x.percorso, "nome": x.nome, "data": date.fromtimestamp(x.modificato).isoformat(), "byte": x.byte, "firmabile": F.firmabile(x.nome)} for x in file],
                         "atti": s.atti.get(f.codice, [])})  # fmt: skip
    return {"contratto_id": s.contratto_id, "titolo": s.titolo, "ruolo": s.ruolo, "fasi": fasi, "conti": s.conti(), "documenti": len(s.file), "byte": sum(f.byte for f in s.file),
            "cartella_trovata": s.cartella is not None, "avvisi": s.avvisi, "modificabile": modificabile}  # fmt: skip


@bp.get("/<int:contratto_id>")
@_scheda()
async def leggi(contratto_id: int):
    """Il fascicolo: `incarichi` = «tutti» o gli id separati da virgole."""
    d = await PR._leggi(contratto_id)
    p = await PR._permessi()
    chiesti = [x.strip() for x in (request.args.get("incarichi") or "").split(",") if x.strip()]
    sezioni = await _sezioni(d, chiesti)
    return {"sezioni": [_vista(s, p.contratto_visibile(s.contratto_id)) for s in sezioni], "incarichi": await _incarichi(d), "stati": F.STATI,
            "destinatari": [{"codice": k, "nome": v["nome"], "fasi": v["fasi"]} for k, v in F.destinatari().items()], "max_byte": F.max_byte(),
            "modificabile": p.contratto_visibile(d.id), "amministratore": utente().ha_ruolo(Ruolo.ADMIN)}  # fmt: skip


# --------------------------------------------------------------------------- scelte sul contratto


class SceltaIn(BaseModel):
    non_necessario: bool = False
    motivo: str | None = Field(None, max_length=1000)
    abbinati: list[str] = Field(default_factory=list, max_length=50)
    versione: int | None = None  # quella letta; vuota se non c'era una scelta


@bp.put("/<int:contratto_id>/attesi/<codice>")
@_scheda(G.USA)
async def scegli(contratto_id: int, codice: str):
    """Sostituisce la scelta sul documento atteso; senza abbinati e senza «non necessario» si torna al riconoscimento automatico."""
    m = corpo(SceltaIn)
    d = await PR._leggi(contratto_id, scrivi=True)
    attesi = await _attesi()
    if not any(a.codice == codice and a.attivo for a in attesi):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Documento atteso non trovato")
    motivo = (m.motivo or "").strip() or None
    if m.non_necessario and motivo is None:
        raise ErroreApi(NON_VALIDO, "Scrivi il motivo per cui il documento non è necessario")
    if m.non_necessario and m.abbinati:
        raise ErroreApi(NON_VALIDO, "Un documento non necessario non ha file abbinati: scegli una delle due cose")
    s = SceltaFascicolo
    riga = await db().scalar(select(s).where(s.ente_id == ente_id(), s.contratto_id == d.c.id, s.atteso == codice))
    vecchi = set(riga.abbinati or []) if riga else set()
    abbinati = list(dict.fromkeys(x.replace("\\", "/").strip("/") for x in m.abbinati))
    if set(abbinati) - vecchi:
        cartella, avviso = await PR._cartella(d)
        if cartella is None:
            raise ErroreApi(HTTPStatus.CONFLICT, avviso or "Cartella del contratto non trovata")
        presenti = {p for _, p, _ in await asyncio.to_thread(PR._elenca, cartella)}
        if fuori := [x for x in abbinati if x not in presenti and x not in vecchi]:
            raise ErroreApi(NON_VALIDO, f"«{fuori[0].rsplit('/', 1)[-1]}» non è fra i documenti delle fasi del contratto")
    valori = {"non_necessario": m.non_necessario, "motivo": motivo if m.non_necessario else None, "abbinati": abbinati or None, "modificato_da": utente().username[:150]}
    cambiata = ErroreApi(HTTPStatus.CONFLICT, "Un collega ha appena cambiato questo documento: riapri il fascicolo")
    if riga is None:
        if m.versione is not None:
            raise cambiata
        db().add(s(ente_id=ente_id(), contratto_id=d.c.id, atteso=codice, versione=1, **valori))
        try:
            await db().flush()
        except IntegrityError as e:
            await db().rollback()
            raise cambiata from e
    else:
        r = await db().execute(update(s).where(s.id == riga.id, s.versione == (m.versione or 0)).values(**valori, versione=riga.versione + 1).execution_options(synchronize_session=False))
        if not r.rowcount:
            raise cambiata
    audit(db(), utente(), "fascicolo_opera", d.id, "SCELTA", {"documento": codice, "non_necessario": m.non_necessario, "abbinati": abbinati})
    await db().commit()
    if riga is not None:
        await db().refresh(riga)
    sezione = await _sezione(d, attesi)
    r = next((r for r in sezione.righe if r.atteso.codice == codice), None)
    return _riga(r) if r else nessun_contenuto()


class FirmeIn(BaseModel):
    percorsi: list[str] = Field(min_length=1, max_length=20)  # i file si leggono per intero: pochi alla volta


@bp.post("/<int:contratto_id>/firme")
@_scheda()
async def firme(contratto_id: int):
    """Legge i file e dice se c'è una firma digitale e di chi. Non dice che è valida."""
    m = corpo(FirmeIn)
    d = await PR._leggi(contratto_id)
    cartella, avviso = await PR._cartella(d)
    if cartella is None:
        raise ErroreApi(HTTPStatus.CONFLICT, avviso or "Cartella del contratto non trovata")
    presenti = {p for _, p, _ in await asyncio.to_thread(PR._elenca, cartella)}
    out = []
    for p in dict.fromkeys(m.percorsi):
        if p not in presenti or not aa.dentro(cartella / p, [cartella]):
            out.append({"percorso": p, "firme": None, "firmatari": [], "integra": None, "testo": "File non trovato"})
            continue
        try:
            out.append({"percorso": p, **await asyncio.to_thread(F.firma_di, cartella, p)})
        except OSError:
            out.append({"percorso": p, "firme": None, "firmatari": [], "integra": None, "testo": "File non leggibile"})
    return {"file": out, "avvertenza": F.FI.AVVERTENZA}


# --------------------------------------------------------------------------- pacchetti


class EsclusoIn(BaseModel):
    contratto_id: str = Field(max_length=36)
    percorso: str = Field(max_length=1000)


class PacchettoIn(BaseModel):
    destinatario: Literal["collaudatore", "enti", "archivio", "altro"]
    descrizione: str | None = Field(None, max_length=255)
    fasi: list[str] = Field(default_factory=list, max_length=100)  # vuoto: tutte
    esclusi: list[EsclusoIn] = Field(default_factory=list, max_length=5000)
    incarichi: list[str] = Field(default_factory=list, max_length=100)


@bp.post("/<int:contratto_id>/pacchetti")
@_scheda(G.USA)
async def prepara(contratto_id: int):
    """Lo zip con i file scelti e l'indice (xlsx e HTML). Si scrive su un file temporaneo, si registra e si scarica."""
    m = corpo(PacchettoIn)
    d = await PR._leggi(contratto_id, scrivi=True)
    sezioni = await _sezioni(d, m.incarichi)
    fasi = set(m.fasi) or None
    if fasi and (ignote := fasi - {f.codice for f in sezioni[0].fasi}):
        raise ErroreApi(NON_VALIDO, f"Fase sconosciuta: {sorted(ignote)[0]}")
    voci = F.scegli(sezioni, fasi, {(x.contratto_id, x.percorso) for x in m.esclusi})
    if not voci:
        raise ErroreApi(NON_VALIDO, "Con queste scelte non c'è nessun file da mettere nel pacchetto")
    byte = sum(v.file.byte for v in voci)
    if byte > F.max_byte():
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"I file sono {byte // F.PEZZO} MB, il massimo è {F.max_byte() // F.PEZZO} MB: scegli meno fasi o documenti")
    mancanti = sum(s.conti(fasi)[F.MANCANTE] for s in sezioni)
    nome_dest, descrizione = F.destinatari()[m.destinatario]["nome"], (m.descrizione or "").strip() or None
    titolo = f"Fascicolo dell'opera – {sezioni[0].titolo}"
    info = [(k, v) for k, v in (("Ente", ente().nome), ("Destinatario", nome_dest), ("Descrizione", descrizione), ("Preparato il", date.today()), ("Documenti attesi mancanti", str(mancanti)),
                                ("Fasi", ", ".join(sorted(fasi)) if fasi else "tutte")) if v]  # fmt: skip
    # la sessione non tiene una transazione aperta mentre si scrive lo zip
    await db().commit()
    uscita = tempfile.TemporaryFile(prefix="fascicolo-")  # noqa: SIM115 - lo chiude la risposta
    try:
        try:
            esito = await asyncio.to_thread(F.scrivi_zip, uscita, titolo, sezioni, voci, fasi, info)
        except F.PacchettoTroppoGrande as e:
            raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, str(e)) from e
        except OSError as e:
            raise ErroreApi(HTTPStatus.CONFLICT, "Un file non si legge fino in fondo, o manca lo spazio sul server: riprova") from e
        buone = [v for v in voci if v.errore is None]
        if not buone:
            raise ErroreApi(HTTPStatus.CONFLICT, "I file scelti non sono più nella cartella: riapri il fascicolo")
        nome = f"{pulisci(f'Fascicolo {d.c.codice or d.id} {m.destinatario} {date.today():%Y%m%d}', 100)}.zip"
        x = PacchettoFascicolo(ente_id=ente_id(), contratto_id=d.c.id, destinatario=m.destinatario, descrizione=descrizione, nome_file=nome, fasi=sorted(fasi) if fasi else None,
                               contenuto=[{"contratto_id": v.sezione.contratto_id, "percorso": v.file.percorso, "nome": v.nome, "sha256": v.sha256, "byte": v.file.byte} for v in buone],
                               documenti=len(buone), mancanti=mancanti, dimensione=esito["byte"], sha256=esito["sha256"], creato_da=utente().username[:150])  # fmt: skip
        db().add(x)
        await db().flush()
        audit(db(), utente(), "fascicolo_opera", d.id, "PACCHETTO", {"id": x.id, "destinatario": m.destinatario, "documenti": len(buone), "sha256": esito["sha256"], "incarichi": m.incarichi})
        await db().commit()
        uscita.seek(0)
    except BaseException:
        uscita.close()
        raise
    r = send_file(uscita, mimetype="application/zip", as_attachment=True, download_name=nome.encode("ascii", "ignore").decode(), conditional=False, max_age=0)
    r.headers["X-Impronta-SHA256"] = esito["sha256"]
    return r


def _pacchetto(x: PacchettoFascicolo) -> dict[str, Any]:
    dest = F.destinatari().get(x.destinatario, {"nome": x.destinatario})
    return {"id": x.id, "destinatario": x.destinatario, "destinatario_nome": dest["nome"], "descrizione": x.descrizione, "nome_file": x.nome_file, "fasi": x.fasi, "documenti": x.documenti,
            "mancanti": x.mancanti, "dimensione": x.dimensione, "sha256": x.sha256, "creato_da": x.creato_da, "creato_il": x.creato_il.isoformat() if x.creato_il else None}  # fmt: skip


@bp.get("/<int:contratto_id>/pacchetti")
@_scheda()
async def pacchetti(contratto_id: int):
    """I pacchetti preparati per il contratto, dal più recente."""
    d, p = await PR._leggi(contratto_id), PacchettoFascicolo
    righe = (await db().scalars(select(p).where(p.ente_id == ente_id(), p.contratto_id == d.c.id).order_by(p.creato_il.desc(), p.id))).all()
    return {"pacchetti": [_pacchetto(x) for x in righe]}


@bp.get("/<int:contratto_id>/pacchetti/<pacchetto_id>")
@_scheda()
async def pacchetto(contratto_id: int, pacchetto_id: str):
    """Un pacchetto con l'elenco dei file e la loro impronta."""
    d = await PR._leggi(contratto_id)
    x = await db().get(PacchettoFascicolo, pacchetto_id)
    if x is None or x.ente_id != ente_id() or x.contratto_id != d.c.id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Pacchetto non trovato")
    return _pacchetto(x) | {"contenuto": x.contenuto or []}


# --------------------------------------------------------------------------- documenti attesi dell'ente


class AttesoIn(BaseModel):
    fase: str = Field(pattern=r"^\d{2}$")
    nome: str = Field(min_length=2, max_length=200)
    parole: str | None = Field(None, max_length=500)
    natura: Literal["tutti", "lavori", "altri"] = "tutti"
    obbligo: Literal["regola", "sempre", "casi"] = "regola"
    attivo: bool = True


async def _elenco_attesi() -> dict[str, Any]:
    fasi = [{"codice": f.codice, "nome": f.nome_sottocartella} for f in await aa.fasi_ente(db(), ente_id())]
    return {"attesi": [{**{k: getattr(a, k) for k in ("codice", "fase", "nome", "parole", "natura", "obbligo", "attivo", "origine")}, "natura_nome": F.NATURE[a.natura],
                        "obbligo_nome": F.OBBLIGHI[a.obbligo]} for a in await _attesi()], "fasi": fasi, "nature": F.NATURE, "obblighi": F.OBBLIGHI,
            "modificabile": utente().ha_ruolo(Ruolo.ADMIN)}  # fmt: skip


@bp.get("/attesi")
@_scheda()
async def attesi():
    """I documenti attesi per fase: quelli di partenza e le scelte dell'ente."""
    return await _elenco_attesi()


async def _scrivi_atteso(codice: str, m: AttesoIn, azione: str) -> None:
    if m.fase not in {f.codice for f in await aa.fasi_ente(db(), ente_id())}:
        raise ErroreApi(NON_VALIDO, f"La fase {m.fase} non c'è")
    A = DocumentoAtteso
    x = await db().scalar(select(A).where(A.ente_id == ente_id(), A.codice == codice))
    if x is None:
        x = A(ente_id=ente_id(), codice=codice)
        db().add(x)
    x.fase, x.nome, x.parole, x.natura, x.obbligo, x.attivo = m.fase, m.nome.strip(), (m.parole or "").strip() or None, m.natura, m.obbligo, m.attivo
    x.modificato_da = utente().username[:150]
    audit(db(), utente(), "fascicolo_attesi", codice, azione, m.model_dump())
    await db().commit()


@bp.post("/attesi")
@_scheda(G.USA)
async def nuovo_atteso():
    """Aggiunge un documento atteso per tutti i contratti dell'ente."""
    _solo_admin()
    await _scrivi_atteso(f"ente-{uuid.uuid4().hex[:12]}", corpo(AttesoIn), "CREATO")
    return await _elenco_attesi(), HTTPStatus.CREATED


@bp.put("/attesi/<codice>")
@_scheda(G.USA)
async def modifica_atteso(codice: str):
    """Cambia o spegne un documento atteso, per tutti i contratti dell'ente."""
    _solo_admin()
    if not any(a.codice == codice for a in await _attesi()):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Documento atteso non trovato")
    await _scrivi_atteso(codice, corpo(AttesoIn), "MODIFICATO")
    return await _elenco_attesi()


@bp.delete("/attesi/<codice>")
@_scheda(G.USA)
async def ripristina_atteso(codice: str):
    """Un documento di partenza torna com'era; uno aggiunto dall'ente si spegne (gli abbinamenti già fatti restano)."""
    _solo_admin()
    A = DocumentoAtteso
    x = await db().scalar(select(A).where(A.ente_id == ente_id(), A.codice == codice))
    if x is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Questo documento non è stato cambiato dall'ente")
    if codice in F.di_partenza():
        await db().delete(x)
    else:
        x.attivo = False
    audit(db(), utente(), "fascicolo_attesi", codice, "RIPRISTINATO" if codice in F.di_partenza() else "SPENTO", {"nome": x.nome})
    await db().commit()
    return await _elenco_attesi()
