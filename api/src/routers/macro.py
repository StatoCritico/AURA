"""Macro e procedure guidate (progettazione/aura_macro.md): `/api/v1/macro`.

- procedure (predefinite, proprie, condivise), controllo di un testo, catalogo delle operazioni, guida del linguaggio;
- esecuzioni: `avanza` va avanti fino a una pausa, alla fine o a 20 secondi. È una vista sincrona: l'interprete gira nel thread della
  richiesta e ogni operazione è una richiesta interna alla stessa API (macro_esecuzione.py), con la sessione di chi chiede. Mentre si aspetta
  un'operazione non c'è nessuna transazione aperta: ogni lettura e scrittura dello stato ha la sua sessione, breve;
- blocco: una sola `avanza` alla volta per esecuzione. Chi lavora rinnova il blocco ogni pochi secondi; se il processo cade il blocco scade
  e, se una scrittura era in corso, l'esecuzione diventa `da_verificare`."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import mimetypes
import re
import uuid
from contextlib import suppress
from datetime import datetime, timedelta
from http import HTTPStatus
from pathlib import Path
from typing import Any

from flask import Blueprint, current_app, request, send_file
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, update

import macro_catalogo
import macro_procedure as MP
from auth.gruppi import richiede_voce, verifica_voce
from common import archivio, cifratura
from common import gruppi as G
from common.macro import interprete as I
from common.macro import procedure as P
from common.macro.controlla import controlla_testo
from common.macro.errori import ErroreEsecuzione, ErroreRisposta
from common.macro.limiti import MAX_SORGENTE, misura
from common.macro.modelli import MacroEsecuzione, MacroFile, MacroProcedura
from common.models import AuditLog, Ruolo
from deps import audit, chiudi_db, db, ente_id, impostazioni, risorse, utente
from macro_esecuzione import INTERNA, Chiamante, Mittente
from web import ErroreApi, corpo, file_caricato, nessun_contenuto

log = logging.getLogger("atti_api.macro")
bp = Blueprint("macro", __name__, url_prefix="/api/v1/macro")
accesso = richiede_voce(tuple(G.MACRO.values()), G.MOSTRA)  # basta una riga «Macro»: quali procedure, lo dice MP.visibili
scrittura = richiede_voce(MP.VOCE, G.USA)

GUIDA = Path(P.__file__).parent / "guida.md"
SECONDI_BLOCCO = 45
SECONDI_BATTITO = 10
MAX_INSIEME = 3  # esecuzioni dello stesso utente che lavorano nello stesso momento
MAX_APERTE = 100
MAX_FILE = 200  # per esecuzione
MULTIPLO_FILE = 10  # in tutto, volte UPLOAD_MAX_MB
MAX_MACRO = 500  # per utente
CIFRATO = "cifrato:"


@bp.before_request
def _niente_macro_nelle_macro():
    if request.environ.get(INTERNA):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Una macro non può comandare altre macro: usa «chiama»")


def _no(messaggio: Any, stato: int = HTTPStatus.UNPROCESSABLE_ENTITY) -> ErroreApi:
    return ErroreApi(stato, messaggio)


def _ora() -> datetime:
    return datetime.now().replace(microsecond=0)


def _catalogo():
    return macro_catalogo.catalogo(current_app)


def _admin() -> bool:
    return Ruolo.ADMIN in (utente().ruoli or [])


# --------------------------------------------------------------------------- procedure


@bp.get("/procedure")
@accesso
async def elenco_procedure():
    """Le procedure dell'utente; con `pagina` quelle della pagina aperta (se la sottoscheda non ne ha, quelle della sua scheda)."""
    voci = await MP.visibili()
    if pagina := (request.args.get("pagina") or "").strip():
        voci = P.per_pagina(voci, pagina, lambda v: v.procedura.pagine) if await MP.attive_in(pagina) else []
    return {"procedure": [v.dati() for v in voci]}


async def _trova(codice: str) -> MP.Voce:
    if (v := await MP.trova(codice)) is None:
        raise _no("Procedura non trovata", HTTPStatus.NOT_FOUND)
    return v


@bp.get("/procedure/<codice>")
@accesso
async def leggi_procedura(codice: str):
    return (await _trova(codice)).dati(completa=True)


class ControllaIn(BaseModel):
    sorgente: str = Field(max_length=MAX_SORGENTE)


async def _controlla(sorgente: str) -> dict[str, Any]:
    note = {c: x.procedura for c, x in P.predefinite().items()} | {v.procedura.codice: v.procedura for v in await MP.visibili()}
    catalogo = _catalogo()
    procedure, problemi = controlla_testo(sorgente, catalogo, note, set(P.pagine()))
    errori = [p.a_dati() for p in problemi if not p.avviso]
    if len(procedure) > 1:
        errori.append({"riga": procedure[1].riga, "colonna": 1, "messaggio": "Una macro contiene una sola procedura: salva le altre a parte"})
    p = procedure[0] if procedure else None
    return {"valida": not errori, "errori": errori, "avvisi": [x.a_dati() for x in problemi if x.avviso],
            "passi": P.passi(p, catalogo) if p else [], "operazioni": P.operazioni(p, catalogo) if p else [],
            "procedura": P.descrivi(p, catalogo) if p else None}  # fmt: skip


async def _valida_testo(sorgente: str) -> dict[str, Any]:
    esito = await _controlla(sorgente)
    if not esito["valida"]:
        e = esito["errori"][0]
        raise _no({"messaggio": f"La macro ha errori: riga {e['riga']}, {e['messaggio']}", "errori": esito["errori"]})
    return esito["procedura"]


@bp.post("/controlla")
@accesso
async def controlla():
    return await _controlla(corpo(ControllaIn).sorgente)


class ProceduraIn(BaseModel):
    sorgente: str = Field(max_length=MAX_SORGENTE)
    condivisa: bool = False


async def _valida(d: ProceduraIn, attuale: MacroProcedura | None = None) -> dict[str, Any]:
    """La procedura descritta, se il testo va bene e il codice è libero."""
    p = await _valida_testo(d.sorgente)
    if d.condivisa and not _admin():
        raise _no("Solo l'amministratore può condividere una macro con tutto l'ente", HTTPStatus.FORBIDDEN)
    if d.condivisa and not p["pagine"]:
        raise _no("Per condividere una macro scrivi in quali pagine compare: pagine patrimonio.sedi")
    codice = p["codice"]
    if codice in P.predefinite():
        raise _no(f"«{codice}» è il codice di una procedura predefinita: scegline un altro", HTTPStatus.CONFLICT)
    # una condivisa e una propria con lo stesso codice si coprirebbero a vicenda (anche in «chiama»)
    cerca = select(MacroProcedura.id).where(MacroProcedura.ente_id == ente_id(), MacroProcedura.codice == codice)
    if not d.condivisa:
        cerca = cerca.where(or_(MacroProcedura.user_id == utente().id, MacroProcedura.condivisa.is_(True)))
    if attuale is not None:
        cerca = cerca.where(MacroProcedura.id != attuale.id)
    if (await db().scalars(cerca.limit(1))).first():
        raise _no(f"Il codice «{codice}» è già usato: scegline un altro", HTTPStatus.CONFLICT)
    return p


@bp.post("/procedure")
@scrittura
async def crea_procedura():
    d = corpo(ProceduraIn)
    p = await _valida(d)
    quante = await db().scalar(select(func.count()).select_from(MacroProcedura).where(MacroProcedura.user_id == utente().id))
    if quante >= MAX_MACRO:
        raise _no(f"Hai già {MAX_MACRO} macro: elimina quelle che non servono")
    m = MacroProcedura(ente_id=ente_id(), user_id=utente().id, codice=p["codice"], titolo=p["titolo"], sorgente=d.sorgente, condivisa=d.condivisa)
    db().add(m)
    await db().flush()
    audit(db(), utente(), "macro_procedura", m.id, "CREA", {"codice": m.codice, "condivisa": m.condivisa})
    await db().commit()
    return (await _trova(m.codice)).dati(completa=True), HTTPStatus.CREATED


async def _modificabile(codice: str) -> MacroProcedura:
    """La macro propria o, per l'amministratore, una condivisa."""
    if codice in P.predefinite():
        raise _no("Le procedure predefinite non si modificano: duplicala con un altro codice", HTTPStatus.CONFLICT)
    chi = MacroProcedura.user_id == utente().id
    if _admin():
        chi = or_(chi, MacroProcedura.condivisa.is_(True))
    m = (await db().scalars(select(MacroProcedura).where(MacroProcedura.ente_id == ente_id(), MacroProcedura.codice == codice, chi).limit(1))).first()
    if m is None:
        raise _no("Macro non trovata fra le tue", HTTPStatus.NOT_FOUND)
    if m.condivisa and not _admin():  # l'aveva condivisa quando era amministratore
        raise _no("Una macro condivisa la modifica solo l'amministratore", HTTPStatus.FORBIDDEN)
    return m


@bp.put("/procedure/<codice>")
@scrittura
async def modifica_procedura(codice: str):
    d = corpo(ProceduraIn)
    m = await _modificabile(codice)
    p = await _valida(d, m)
    m.codice, m.titolo, m.sorgente, m.condivisa, m.aggiornata_il = p["codice"], p["titolo"], d.sorgente, d.condivisa, _ora()
    audit(db(), utente(), "macro_procedura", m.id, "MODIFICA", {"codice": m.codice, "condivisa": m.condivisa})
    await db().commit()
    return (await _trova(m.codice)).dati(completa=True)


@bp.delete("/procedure/<codice>")
@scrittura
async def elimina_procedura(codice: str):
    m = await _modificabile(codice)
    audit(db(), utente(), "macro_procedura", m.id, "ELIMINA", {"codice": m.codice})
    await db().delete(m)
    await db().commit()
    return nessun_contenuto()


@bp.get("/operazioni")
@accesso
async def elenco_operazioni():
    """Il catalogo: `testo` (parole nel nome, nel percorso o nella descrizione), `voce` (chiave del menu), al più 300."""
    parole = (request.args.get("testo") or "").lower().split()
    voce = (request.args.get("voce") or "").strip()
    trovate = []
    for o in _catalogo().operazioni.values():
        if voce and not any(v.split(":")[0] == voce or v.startswith(voce + ".") for v in o.voci) and not o.nome.startswith(voce.split(".")[0]):
            continue
        if all(p in f"{o.nome} {o.percorso} {o.descrizione}".lower() for p in parole):
            trovate.append(o)
    return {"totale": len(trovate), "operazioni": [
        {"nome": o.nome, "metodo": o.metodo, "percorso": re.sub(r"<any\([^)]*\):", "<", o.percorso), "testo": o.leggibile(), "descrizione": o.descrizione,
         "classe": o.classe, "voci": o.voci, "segnaposto": list(o.segnaposto()), "aperti": o.aperti,
         **{gruppo: [{"nome": c.nome, "obbligatorio": c.obbligatorio, "tipo": c.tipo, "valori": c.valori} for c in getattr(o, gruppo)]
            for gruppo in ("parametri", "corpo", "modulo", "file")}} for o in trovate[:300]]}  # fmt: skip


@bp.get("/guida")
@accesso
async def guida():
    """La guida del linguaggio, in Markdown."""
    return current_app.response_class(GUIDA.read_text(encoding="utf-8"), content_type="text/markdown; charset=utf-8")


# --------------------------------------------------------------------------- esecuzioni


class EsecuzioneIn(BaseModel):
    codice: str | None = Field(None, max_length=120)
    sorgente: str | None = Field(None, max_length=MAX_SORGENTE)
    valori: dict[str, Any] = Field(default_factory=dict)


def _dati_esecuzione(e: MacroEsecuzione, vista: dict[str, Any] | None = None, dopo: int = 0) -> dict[str, Any]:
    v = vista or _leggi(e.vista)
    stato = I.ANNULLATA if e.da_annullare and v["stato"] not in I.FINITE else v["stato"]
    return {"id": e.id, "codice": e.codice, "titolo": e.titolo, "stato": stato, "istruzione": e.istruzione, "istruzioni": e.istruzioni,
            "eventi": [x for x in v["eventi"] if x["n"] > dopo], "richiesta": v["richiesta"] if stato != I.ANNULLATA else None, "errore": v["errore"],
            "attesa": v["attesa"], "creata_il": e.creata_il, "aggiornata_il": e.aggiornata_il}  # fmt: skip


def _scrivi(valore: Any) -> str:
    """Lo stato in JSON, cifrato se c'è CHIAVE_CIFRATURA: le variabili possono contenere dati personali che altrove AURA salva solo cifrati."""
    testo = json.dumps(valore, ensure_ascii=False, separators=(",", ":"), default=str)
    chiave = impostazioni().chiave_cifratura
    return CIFRATO + cifratura.cifra(testo, chiave) if chiave else testo


def _leggi(testo: str) -> dict[str, Any]:
    if testo.startswith(CIFRATO):
        try:
            testo = cifratura.decifra(testo.removeprefix(CIFRATO), impostazioni().chiave_cifratura, "Lo stato")
        except cifratura.ErroreCifratura:
            raise _no("Questa esecuzione non si può più leggere (è cambiata la chiave di cifratura): ricomincia da capo", HTTPStatus.CONFLICT) from None
    return json.loads(testo)


def _scrivi_interno(vista: dict[str, Any], interno: dict[str, Any]) -> str:
    """A esecuzione finita variabili e testi non servono più: resta il conto delle operazioni."""
    return _scrivi({"conteggi": interno["conteggi"]} if vista["stato"] in I.FINITE else interno)


@bp.post("/esecuzioni")
@accesso
async def crea_esecuzione():
    d = corpo(EsecuzioneIn)
    if bool(d.codice) == bool(d.sorgente):
        raise _no("Indica il codice di una procedura oppure il testo di una macro")
    try:
        misura(d.valori, 100_000)
    except ErroreEsecuzione:
        raise _no("Valori di partenza troppo grandi") from None
    if d.codice:
        v = await _trova(d.codice)
        if not v.eseguibile:
            raise _no(v.motivo, HTTPStatus.FORBIDDEN)
        sorgente, origine = v.sorgente, v.origine
    else:
        await verifica_voce(MP.VOCE, G.USA)
        await _valida_testo(d.sorgente)
        sorgente, origine = d.sorgente, "testo"
    p = MP.letta(sorgente)
    aperte = await db().scalar(select(func.count()).select_from(MacroEsecuzione).where(
        MacroEsecuzione.user_id == utente().id, MacroEsecuzione.stato.not_in((*I.FINITE, I.ERRORE))))  # fmt: skip
    if aperte >= MAX_APERTE:
        raise _no(f"Hai {aperte} esecuzioni lasciate a metà: annulla quelle che non servono")
    vista, interno = I.nuova(sorgente, d.valori)
    e = MacroEsecuzione(id=str(uuid.uuid4()), ente_id=ente_id(), user_id=utente().id, codice=p.codice, titolo=p.titolo, stato=I.PRONTA,
                        istruzione=0, istruzioni=len(I.programma(sorgente).passi), vista=_scrivi(vista), interno=_scrivi(interno),
                        da_annullare=False, creata_il=_ora(), aggiornata_il=_ora())  # fmt: skip
    db().add(e)
    audit(db(), utente(), "macro", e.id, "AVVIO", {"codice": p.codice, "titolo": p.titolo, "origine": origine})
    await db().commit()
    return _dati_esecuzione(e), HTTPStatus.CREATED


@bp.get("/esecuzioni")
@accesso
async def elenco_esecuzioni():
    """Le ultime 100 dell'utente, senza gli eventi."""
    c = MacroEsecuzione
    righe = (await db().execute(select(c.id, c.codice, c.titolo, c.stato, c.istruzione, c.istruzioni, c.da_annullare, c.creata_il, c.aggiornata_il)
                                .where(c.user_id == utente().id, c.ente_id == ente_id()).order_by(c.creata_il.desc(), c.id).limit(100))).all()  # fmt: skip
    uscita = []
    for r in righe:
        d = dict(r._mapping)
        if d.pop("da_annullare") and d["stato"] not in I.FINITE:
            d["stato"] = I.ANNULLATA
        uscita.append(d)
    return {"esecuzioni": uscita}


async def _esecuzione(id_: str) -> MacroEsecuzione:
    e = await db().get(MacroEsecuzione, id_, populate_existing=True)
    if e is None or e.user_id != utente().id or e.ente_id != ente_id():
        raise _no("Esecuzione non trovata", HTTPStatus.NOT_FOUND)
    return e


class _PonteFermo:
    """Per le sole transizioni di stato, senza chiamate."""

    def __init__(self, catalogo: Any):
        self.catalogo = catalogo


async def _cambia_stato(e: MacroEsecuzione, azione: str) -> None:
    """Applica `interrotta` o `annulla` a un'esecuzione già bloccata da chi chiama, e la libera."""
    vista, interno = _leggi(e.vista), _leggi(e.interno)
    getattr(I.Interprete(vista, interno, _PonteFermo(_catalogo())), azione)()
    e.vista, e.interno, e.stato, e.blocco, e.blocco_fino, e.aggiornata_il = _scrivi(vista), _scrivi_interno(vista, interno), vista["stato"], None, None, _ora()


@bp.get("/esecuzioni/<id_>")
@accesso
async def leggi_esecuzione(id_: str):
    """Lo stato; con `dopo` = n solo gli eventi successivi. Se il processo è caduto durante una scrittura diventa `da_verificare`."""
    try:
        dopo = max(0, int(request.args.get("dopo", 0)))
    except ValueError:
        raise _no("«dopo» deve essere un numero") from None
    e = await _esecuzione(id_)
    if (e.stato not in (*I.FINITE, I.DA_VERIFICARE) and e.blocco is not None and e.blocco_fino < datetime.now()
            and _leggi(e.interno).get("in_corso") and await _blocca(e.id, str(uuid.uuid4()))):  # fmt: skip
        e = await _esecuzione(id_)
        await _cambia_stato(e, "interrotta")
        await db().commit()
    return _dati_esecuzione(e, dopo=dopo)


async def _blocca(id_: str, chiave: str) -> bool:
    ora = datetime.now()
    c = MacroEsecuzione
    esito = await db().execute(update(c).where(c.id == id_, or_(c.blocco.is_(None), c.blocco_fino < ora)).values(
        blocco=chiave, blocco_fino=ora + timedelta(seconds=SECONDI_BLOCCO)).execution_options(synchronize_session=False))  # fmt: skip
    return esito.rowcount == 1


# --------------------------------------------------------------------------- avanza


class AvanzaIn(BaseModel):
    richiesta_id: str | None = Field(None, max_length=40)
    risposta: Any = None
    dopo: int = Field(0, ge=0)


class _Annullata(Exception):
    """L'utente ha premuto «Annulla» mentre la macro lavorava."""


class _BloccoPerso(Exception):
    """Un'altra richiesta ha ripreso l'esecuzione."""


class _Ponte:
    """Il mondo dell'interprete dentro l'API. Ogni metodo apre e chiude la sua sessione del database."""

    def __init__(self, esecuzione_id: str, chiave: str, catalogo: Any):
        self.app = current_app._get_current_object()
        self.id, self.chiave, self.catalogo = esecuzione_id, chiave, catalogo
        self.interprete: I.Interprete | None = None
        self.massimo = impostazioni().upload_max_mb * 1024 * 1024
        self.cartella = impostazioni().archivio_dir
        self.fuso = impostazioni().tz
        self.chiamante = Chiamante(self.app, Mittente(request.environ), self._contenuto, self._salva_file, self.massimo * MULTIPLO_FILE)
        self.noti: dict[str, MacroFile] = {}

    def con_db(self, lavoro: Any) -> Any:
        """Esegue `lavoro(sessione)` sul loop dell'applicazione, con una sessione sua."""

        async def gira():
            async with risorse().sessionmaker() as s:
                return await lavoro(s)

        return self.app.ciclo.esegui(gira())

    def esegui(self, op: Any, r: dict[str, Any]) -> Any:
        return self.chiamante.esegui(op, r)

    def adesso(self) -> datetime:
        return datetime.now(self.fuso)

    def salva(self, finito: bool = False) -> None:
        i = self.interprete
        istruzione, istruzioni = i.avanzamento()
        valori = {"vista": _scrivi(i.v), "interno": _scrivi_interno(i.v, i.s), "stato": i.v["stato"], "istruzione": istruzione, "istruzioni": istruzioni,
                  "aggiornata_il": _ora()}  # fmt: skip
        if finito:
            valori |= {"blocco": None, "blocco_fino": None}

        async def scrivi(s):
            c = MacroEsecuzione
            esito = await s.execute(update(c).where(c.id == self.id, c.blocco == self.chiave).values(**valori).execution_options(synchronize_session=False))
            annulla = await s.scalar(select(c.da_annullare).where(c.id == self.id))
            await s.commit()
            return esito.rowcount, annulla

        righe, annulla = self.con_db(scrivi)
        if righe != 1:
            raise _BloccoPerso
        if annulla and not finito:
            i.s["in_corso"] = None  # se era prima di una scrittura, non si fa più
            raise _Annullata

    def da_annullare(self) -> bool:
        return bool(self.con_db(lambda s: s.scalar(select(MacroEsecuzione.da_annullare).where(MacroEsecuzione.id == self.id))))

    def procedura(self, codice: str) -> str:
        async def cerca():
            try:
                return await MP.sorgente_da_chiamare(codice)
            finally:
                await chiudi_db()

        sorgente = self.app.ciclo.esegui(cerca())
        if sorgente is None:
            raise ErroreEsecuzione(f"La procedura «{codice}» non esiste o non è fra quelle che puoi usare")
        return sorgente

    # file

    def _riga(self, chiave: str) -> MacroFile | None:
        if chiave not in self.noti:
            f = self.con_db(lambda s: s.get(MacroFile, chiave))
            if f is None or f.esecuzione_id != self.id:  # i file di altre esecuzioni non si vedono, nemmeno le proprie
                return None
            self.noti[chiave] = f
        return self.noti[chiave]

    def file(self, chiave: str) -> dict[str, Any] | None:
        f = self._riga(chiave)
        return None if f is None else _dati_file(f)

    def _contenuto(self, chiave: str) -> tuple[str, str, bytes]:
        f = self._riga(chiave)
        try:
            return f.nome, f.mime, archivio.leggi(self.cartella, f.percorso)
        except (AttributeError, archivio.FileNonInArchivio):
            raise ErroreEsecuzione("Il file non c'è più: i file delle macro si conservano 7 giorni") from None

    def _salva_file(self, nome: str, mime: str, contenuto: bytes) -> dict[str, Any]:
        f = self.con_db(lambda s: _nuovo_file(s, self.id, self.cartella, self.massimo, nome, mime, contenuto, False))
        self.noti[f.id] = f
        return _dati_file(f)


def _dati_file(f: MacroFile) -> dict[str, Any]:
    return {"file": f.id, "nome": f.nome, "dimensione": f.dimensione, "mime": f.mime}


async def _nuovo_file(s, esecuzione_id: str, cartella: str, massimo: int, nome: str, mime: str, contenuto: bytes, caricato: bool) -> MacroFile:
    quanti, byte = (await s.execute(select(func.count(), func.coalesce(func.sum(MacroFile.dimensione), 0))
                                    .where(MacroFile.esecuzione_id == esecuzione_id))).one()  # fmt: skip
    if quanti >= MAX_FILE or byte + len(contenuto) > massimo * MULTIPLO_FILE:
        raise ErroreEsecuzione(f"Troppi file in questa esecuzione (al massimo {MAX_FILE} e {massimo * MULTIPLO_FILE // 1024 // 1024} MB in tutto)")
    archiviato = await asyncio.to_thread(archivio.salva, cartella, contenuto, nome)
    f = MacroFile(esecuzione_id=esecuzione_id, nome=nome[-255:], mime=mime[:150], dimensione=len(contenuto), percorso=archiviato.percorso, caricato=caricato)
    s.add(f)
    await s.commit()
    return f


@accesso
async def _prepara(id_: str) -> dict[str, Any]:
    """Controlla l'utente, legge l'esecuzione e prende il blocco. Al ritorno non c'è nessuna sessione aperta."""
    d = corpo(AvanzaIn)
    e = await _esecuzione(id_)
    chiave = str(uuid.uuid4())
    c = MacroEsecuzione
    if not (e.stato in I.FINITE or e.da_annullare):
        insieme = await db().scalar(select(func.count()).select_from(c).where(
            c.user_id == utente().id, c.id != id_, c.blocco.is_not(None), c.blocco_fino > datetime.now()))  # fmt: skip
        if insieme >= MAX_INSIEME:
            raise _no(f"Hai già {insieme} macro al lavoro: aspetta che una si fermi", HTTPStatus.CONFLICT)
        if not await _blocca(id_, chiave):
            raise _no("La macro sta già lavorando: aspetta qualche secondo", HTTPStatus.CONFLICT)
        await db().commit()
        e = await _esecuzione(id_)  # dopo il blocco: lo stato è quello vero
    return {"richiesta": d, "esecuzione": e, "chiave": chiave, "utente": utente().id, "ente": ente_id(),
            "finita": e.stato in I.FINITE or e.da_annullare}  # fmt: skip


async def _battito(sessionmaker, id_: str, chiave: str) -> None:
    """Rinnova il blocco finché il processo è vivo, anche durante un'operazione lunga."""
    c = MacroEsecuzione
    while True:
        await asyncio.sleep(SECONDI_BATTITO)
        try:
            async with sessionmaker() as s:
                await s.execute(update(c).where(c.id == id_, c.blocco == chiave).values(
                    blocco_fino=datetime.now() + timedelta(seconds=SECONDI_BLOCCO)).execution_options(synchronize_session=False))  # fmt: skip
                await s.commit()
        except Exception as e:  # noqa: BLE001 - si riprova al prossimo battito
            log.warning("Blocco della macro %s non rinnovato: %r", id_, e)


@bp.post("/esecuzioni/<id_>/avanza")
def avanza(id_: str):
    """Risponde alla domanda aperta (se c'è `risposta`) e va avanti fino a una pausa, alla fine o a 20 secondi."""
    ciclo = current_app.ciclo
    mandati = request.get_json(silent=True)
    ha_risposta = isinstance(mandati, dict) and "risposta" in mandati

    async def prepara():
        try:
            return await _prepara(id_)
        finally:
            await chiudi_db()

    dati = ciclo.esegui(prepara())
    e, d = dati["esecuzione"], dati["richiesta"]
    if dati["finita"]:
        if ha_risposta:
            raise _no("L'esecuzione è finita", HTTPStatus.CONFLICT)
        return _dati_esecuzione(e, dopo=d.dopo)
    battito = asyncio.run_coroutine_threadsafe(_battito(risorse().sessionmaker, id_, dati["chiave"]), ciclo.loop)
    vista, interno = _leggi(e.vista), _leggi(e.interno)
    ponte = _Ponte(id_, dati["chiave"], _catalogo())
    i = ponte.interprete = I.Interprete(vista, interno, ponte)
    errore: ErroreApi | None = None
    try:
        try:
            if interno["in_corso"] and vista["stato"] != I.DA_VERIFICARE:
                i.interrotta()  # il processo di prima è caduto a metà di una scrittura
            else:
                i.avanza(d.risposta if ha_risposta else I.NIENTE, d.richiesta_id)
        except ErroreRisposta as x:
            errore = _no(x.messaggio, x.stato)
        except _Annullata:
            i.annulla()
        except _BloccoPerso:
            raise
        except Exception:  # noqa: BLE001 - errore del motore: se una scrittura era partita non si sa se è stata fatta
            log.exception("Errore imprevisto nella macro %s", id_)
            if interno["in_corso"]:
                i.interrotta()
            else:
                i.fallita("Errore interno della macro")
        if ponte.da_annullare():
            i.annulla()
        ponte.salva(finito=True)
    except _BloccoPerso:
        raise _no("La macro è stata ripresa da un'altra finestra: ricarica la pagina", HTTPStatus.CONFLICT) from None
    finally:
        battito.cancel()
        with suppress(Exception):
            ponte.con_db(lambda s: _libera(s, id_, dati["chiave"]))
    if vista["stato"] in (*I.FINITE, I.ERRORE) and errore is None:
        ponte.con_db(lambda s: _registra_fine(s, dati, e, vista, interno))
    if errore is not None:
        raise errore
    e.istruzione, e.istruzioni = i.avanzamento()
    return _dati_esecuzione(e, vista, d.dopo)


async def _libera(s, id_: str, chiave: str) -> None:
    c = MacroEsecuzione
    await s.execute(update(c).where(c.id == id_, c.blocco == chiave).values(blocco=None, blocco_fino=None).execution_options(synchronize_session=False))
    await s.commit()


async def _registra_fine(s, dati: dict[str, Any], e: MacroEsecuzione, vista: dict[str, Any], interno: dict[str, Any]) -> None:
    dettaglio = {"codice": e.codice, "stato": vista["stato"], "errore": (vista["errore"] or "")[:500] or None, "operazioni": interno["conteggi"]}
    s.add(AuditLog(ente_id=dati["ente"], user_id=dati["utente"], entita="macro", entita_id=e.id, azione="FINE", dettaglio=dettaglio))
    await s.commit()


@bp.post("/esecuzioni/<id_>/annulla")
@accesso
async def annulla(id_: str):
    """Ferma l'esecuzione. Se sta lavorando si ferma prima della prossima scrittura; ciò che è già fatto resta."""
    e = await _esecuzione(id_)
    if e.stato in I.FINITE:
        return _dati_esecuzione(e)
    if not await _blocca(id_, str(uuid.uuid4())):
        await db().execute(update(MacroEsecuzione).where(MacroEsecuzione.id == id_).values(da_annullare=True).execution_options(synchronize_session=False))
        await db().commit()
        return _dati_esecuzione(await _esecuzione(id_))
    e = await _esecuzione(id_)
    await _cambia_stato(e, "annulla")
    audit(db(), utente(), "macro", e.id, "FINE", {"codice": e.codice, "stato": e.stato, "operazioni": _leggi(e.interno)["conteggi"]})
    await db().commit()
    return _dati_esecuzione(e)


# --------------------------------------------------------------------------- file


@bp.post("/esecuzioni/<id_>/file")
@accesso
async def carica_file(id_: str):
    """Un file per la richiesta aperta (campo `file`). La risposta ad `avanza` è l'elenco dei `file`."""
    e = await _esecuzione(id_)
    richiesta = _leggi(e.vista)["richiesta"] or {}
    if e.stato != I.IN_ATTESA or richiesta.get("tipo") != "file" or e.da_annullare:
        raise _no("La macro non sta aspettando un file", HTTPStatus.CONFLICT)
    f = file_caricato()
    nome = re.sub(r"[\x00-\x1f\x7f]", "", (f.filename or "").replace("\\", "/").rsplit("/", 1)[-1]).strip()[-200:] or "documento"
    try:
        I.controlla_tipo(nome, richiesta["tipi"])
    except ErroreRisposta as x:
        raise _no(x.messaggio, HTTPStatus.UNSUPPORTED_MEDIA_TYPE) from None
    massimo = impostazioni().upload_max_mb * 1024 * 1024
    contenuto = f.read(massimo + 1)
    if len(contenuto) > massimo:
        raise _no(f"File troppo grande (al massimo {impostazioni().upload_max_mb} MB)", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
    if not contenuto:
        raise _no("Il file è vuoto")
    mime = mimetypes.guess_type(nome)[0] or "application/octet-stream"
    try:
        riga = await _nuovo_file(db(), id_, impostazioni().archivio_dir, massimo, nome, mime, contenuto, True)
    except ErroreEsecuzione as x:
        raise _no(x.messaggio, HTTPStatus.REQUEST_ENTITY_TOO_LARGE) from None
    return {"file": riga.id, "nome": riga.nome, "dimensione": riga.dimensione}, HTTPStatus.CREATED


@bp.get("/esecuzioni/<id_>/file/<file_id>")
@accesso
async def scarica_file(id_: str, file_id: str):
    await _esecuzione(id_)
    f = await db().get(MacroFile, file_id)
    if f is None or f.esecuzione_id != id_:
        raise _no("File non trovato: i file delle macro si conservano 7 giorni", HTTPStatus.NOT_FOUND)
    try:
        contenuto = await asyncio.to_thread(archivio.leggi, impostazioni().archivio_dir, f.percorso)
    except archivio.FileNonInArchivio:
        raise _no("File non trovato: i file delle macro si conservano 7 giorni", HTTPStatus.NOT_FOUND) from None
    risposta = send_file(io.BytesIO(contenuto), mimetype=f.mime, as_attachment=True, download_name=f.nome)
    risposta.headers["X-Content-Type-Options"] = "nosniff"
    return risposta
