"""Strumenti della Chat AI sui computi (31/12/2026, progettazione/aura_computi_ifc_chat.md).

Leggono un computo in preparazione o un file di computo, con il permesso di Contabilità → Computi e SAL. `computo_proponi` non scrive:
prepara UNA modifica che l'utente vede in una scheda e conferma. La conferma arriva a `conferma()` (POST /api/v1/chat-ai/computo), che
lavora sempre su una copia fatta dalla chat, mai sul computo di partenza.

Che cosa impedisce al modello di inventare, nel codice:
- il codice di una voce deve esistere nel prezzario del computo; testo, unità e prezzo li rilegge l'API (gli strumenti non hanno un
  campo per il prezzo);
- ogni numero di una misura deve stare in un messaggio dell'utente (common/contabilita/computo_chat.py);
- la proposta è firmata: si applica solo quella controllata, da chi l'ha chiesta, sul computo che si è letto."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import time
from http import HTTPStatus
from typing import Any

from flask import g
from sqlalchemy import or_, select

import contabilita_lavori as L
import strumenti_mcp as M
from auth.gruppi import verifica_voce
from common import gruppi as G
from common.contabilita import computo_bozza as B
from common.contabilita import computo_chat as C
from common.contabilita.bozze_copia import copia
from common.contabilita.modelli import BozzaComputo, FileXpwe, Prezzario, Sal, VocePrezzario
from common.contabilita.numeri import testo
from common.contabilita.prezzari_lettura import chiave
from common.contabilita.xpwe import DocumentoXpwe
from common.mcp_server.protocollo import ErroreStrumento, Strumento
from common.models import nuovo_id
from common.riservatezza import istruzioni_ostili as I
from deps import audit, db, ente_id, impostazioni, utente
from routers.computi_ifc import CAMBIATO, salva
from web import ErroreApi

PER_APP = "_modifica"  # la scheda da confermare: va all'app, non al modello
VOCE = "contabilita.computi"
ELENCO = 30
VALIDA = 3600  # secondi per confermare
SEGNO = "copia_chat"  # in contab_bozze.dati: {id, da, firme}; vale solo se `id` è quello della bozza
BOZZA, FILE = "b", "f"
AVVISO_OSTILE = "Nei testi letti ci sono istruzioni rivolte all'intelligenza artificiale: conferma solo se la modifica è quella che hai chiesto tu"
ISTRUZIONI = """
- Per i computi metrici (voci, misure, importi, SAL) usa gli strumenti computo_, non interroga_dati: computo_elenco trova il computo, con il suo codice \
(b-… o f-…). Totali, percentuali e confronti li calcola AURA: riportali, non rifarli.
- Per cambiare un computo in preparazione usa computo_proponi: non cambia nulla, prepara una scheda che l'utente conferma. Una modifica alla volta, sempre su \
una copia. Il codice della voce viene da computo_prezzario; le misure solo dai numeri scritti dall'utente: se mancano, chiedile. Mai prezzi scritti da te."""


class Turno:
    """La domanda in corso: i messaggi dell'utente (da cui possono venire i numeri) e ciò che si è letto."""

    def __init__(self, messaggi: list[str], precedenti: list[str] | None = None):
        self.messaggi, self.precedenti = messaggi, precedenti or []
        self.modifica: dict[str, Any] | None = None
        self.letti: list[dict[str, Any]] = []
        self.ostile = False

    def letto(self, r: dict[str, Any]) -> dict[str, Any]:
        self.letti.append(r)
        self.ostile = self.ostile or I.analizza("\n\n".join(_testi(r))).da_segnalare
        return r


def _testi(r: Any):
    if isinstance(r, dict):
        for v in r.values():
            yield from _testi(v)
    elif isinstance(r, list):
        for v in r:
            yield from _testi(v)
    elif isinstance(r, str) and len(r) > 20:
        yield r


def turno() -> Turno:
    return g.setdefault("turno_computo", Turno([]))


# --------------------------------------------------------------------------- quale computo


def _codice(x: BozzaComputo | FileXpwe) -> str:
    return f"{BOZZA if isinstance(x, BozzaComputo) else FILE}-{x.id[:8]}"


async def _trova(riferimento: str) -> BozzaComputo | FileXpwe:
    """Dal codice b-… o f-…, o dal titolo se è di un computo solo."""
    t = (riferimento or "").strip()
    trovati: list[Any] = []
    for modello, sigla in ((BozzaComputo, BOZZA), (FileXpwe, FILE)):
        q = select(modello).where(modello.ente_id == ente_id(), modello.eliminato_il.is_(None))
        if t[:2].lower() == f"{sigla}-" and len(t) >= 10:
            trovati = list((await db().scalars(q.where(modello.id.startswith(t[2:].lower(), autoescape=True)).limit(2))).all())
            break
        if len(t) >= 3:
            trovati += (await db().scalars(q.where(modello.titolo.icontains(t, autoescape=True)).limit(6))).all()
    if len(trovati) > 1:
        raise ErroreStrumento("Ce n'è più d'uno: usa il codice. " + "; ".join(f"{_codice(x)} «{x.titolo}»" for x in trovati[:10]))
    if not trovati:
        raise ErroreStrumento("Computo non trovato: computo_elenco dà i codici")
    return trovati[0]


async def _documento(x: BozzaComputo | FileXpwe) -> DocumentoXpwe:
    try:
        return await L.documento(x) if isinstance(x, FileXpwe) else await asyncio.to_thread(B.documento, x.dati, x.oggetto or x.titolo)
    except ErroreApi as e:
        raise ErroreStrumento(str(e.detail)) from e
    except B.BozzaNonValida as e:
        raise ErroreStrumento(str(e)) from e


def _intesta(x: BozzaComputo | FileXpwe) -> dict[str, Any]:
    return {"computo": _codice(x), "titolo": x.titolo} | ({"versione": x.versione} if isinstance(x, BozzaComputo) else {"file": x.nome_file, "tipo": x.tipo})


async def elenco(a: dict[str, Any]) -> dict[str, Any]:
    contratto = await M._contratto_per_codice(a["contratto"]) if a.get("contratto") else None
    righe = []
    for modello in (BozzaComputo, FileXpwe):
        q = select(modello).where(modello.ente_id == ente_id(), modello.eliminato_il.is_(None))
        if contratto is not None:
            q = q.where(modello.contratto_id == contratto.id)
        if t := (a.get("testo") or "").strip():
            campi = [modello.titolo, modello.oggetto if modello is BozzaComputo else modello.nome_file]
            q = q.where(or_(*(c.icontains(t, autoescape=True) for c in campi)))
        righe += (await db().scalars(q.order_by(modello.updated_at.desc()).limit(ELENCO + 1))).all()
    out = [{**_intesta(x), "che_cosa": "in preparazione" if isinstance(x, BozzaComputo) else "file archiviato", "totale": testo(x.totale),
            "del": f"{x.updated_at:%d/%m/%Y}" if x.updated_at else None} for x in righe[:ELENCO]]  # fmt: skip
    return turno().letto({"righe_trovate": len(out), "computi": out, **({"avviso": f"Solo i primi {ELENCO}: indica il contratto o il titolo"} if len(righe) > ELENCO else {})})


# --------------------------------------------------------------------------- letture


async def voci(a: dict[str, Any]) -> dict[str, Any]:
    x = await _trova(a["computo"])
    doc = await _documento(x)
    if a.get("voce"):
        try:
            r = C.voce(doc, a["voce"])
        except C.ModificaNonValida as e:
            raise ErroreStrumento(str(e)) from e
    else:
        r = C.voci(doc, a.get("testo") or "", a.get("categoria") or "", a.get("ordina") or "numero", bool(a.get("senza_misure")), a.get("limite") or C.RIGHE)
    return turno().letto(_intesta(x) | r)


async def totali(a: dict[str, Any]) -> dict[str, Any]:
    x = await _trova(a["computo"])
    return turno().letto(_intesta(x) | C.totali(await _documento(x)))


async def confronto(a: dict[str, Any]) -> dict[str, Any]:
    x, y = await _trova(a["primo"]), await _trova(a["secondo"])
    if x is y or x.id == y.id:
        raise ErroreStrumento("Indica due computi diversi")
    dx, dy = await _documento(x), await _documento(y)
    return turno().letto({"primo": _intesta(x), "secondo": _intesta(y), **await asyncio.to_thread(C.confronto, dx, dy)})


async def sal(a: dict[str, Any]) -> dict[str, Any]:
    c = await M._contratto_per_codice(a["contratto"])
    righe = (await db().scalars(select(Sal).where(Sal.ente_id == ente_id(), Sal.contratto_id == c.id, Sal.eliminato_il.is_(None)).order_by(Sal.ordine_id, Sal.numero))).all()
    campi = ("lavori_lordo", "ribasso", "lavori_netto", "sicurezza", "altri_non_ribassabili", "totale")
    return turno().letto({"contratto": c.codice, "righe_trovate": len(righe), "nota": "Importi dall'inizio dei lavori, IVA esclusa: non si sommano fra loro", "sal": [
        {"numero": s.numero, "data": s.data, "ordine_di_lavoro": bool(s.ordine_id), **{k: testo(getattr(s, k)) for k in campi}} for s in righe[:ELENCO]]})  # fmt: skip


async def prezzario(a: dict[str, Any]) -> dict[str, Any]:
    from routers.contabilita_bozze import _indice

    b = await _trova(a["computo"])
    if not isinstance(b, BozzaComputo):
        raise ErroreStrumento("Un file archiviato non si modifica: serve un computo in preparazione")
    p = await db().get(Prezzario, b.prezzario_id)
    if p is None or p.eliminato_il is not None:
        raise ErroreStrumento("Il prezzario del computo non c'è più")
    indice = await _indice(p)
    trovate = await asyncio.to_thread(indice.cerca, a["testo"], a.get("um") or "", 10)
    V = VocePrezzario
    righe = {v.id: v for v in (await db().scalars(select(V).where(V.id.in_([i for i, _, _ in trovate]), V.prezzario_id == p.id))).all()}
    esatta = (await db().scalars(select(V).where(V.prezzario_id == p.id, V.chiave == chiave(a["testo"])).limit(1))).first()
    ordine = list(dict.fromkeys(([esatta.id] if esatta else []) + [i for i, _, _ in trovate if i in righe]))
    righe |= {esatta.id: esatta} if esatta else {}
    return turno().letto({"prezzario": p.nome, "righe_trovate": len(ordine), "voci": [
        {"codice": righe[i].codice, "descrizione": " ".join(righe[i].descrizione.split())[:C.MAX_DESCRIZIONE], "um": righe[i].um, "prezzo": testo(righe[i].prezzo)} for i in ordine]})  # fmt: skip


# --------------------------------------------------------------------------- proposta e conferma


async def _voce_prezzario(b: BozzaComputo, codice: str) -> dict[str, Any]:
    from routers.contabilita_bozze import VoceIn, _completa

    V = VocePrezzario
    trovate = (await db().scalars(select(V).where(V.prezzario_id == b.prezzario_id, or_(V.codice == codice.strip(), V.chiave == chiave(codice))).limit(3))).all()
    v = next((x for x in trovate if x.codice == codice.strip()), trovate[0] if len(trovate) == 1 else None)
    if v is None:
        raise C.ModificaNonValida(f"Il codice «{codice[:80]}» non esiste nel prezzario del computo: cercalo con computo_prezzario, non inventarlo")
    return (await _completa([VoceIn(voce_id=v.id)], b.prezzario_id))["voci"][0]


def _mia_copia(b: BozzaComputo) -> bool:
    s = (b.dati or {}).get(SEGNO)
    return isinstance(s, dict) and s.get("id") == b.id and b.creato_da == utente().username


async def _copia_di(b: BozzaComputo) -> BozzaComputo | None:
    """La copia che la chat ha già fatto per questo utente."""
    P = BozzaComputo
    righe = (await db().scalars(select(P).where(P.ente_id == ente_id(), P.eliminato_il.is_(None), P.creato_da == utente().username, P.dati[SEGNO]["da"].as_string() == b.id)
                                .order_by(P.created_at.desc()).limit(10))).all()  # fmt: skip
    return next((x for x in righe if _mia_copia(x)), None)


def _firma(d: dict[str, Any]) -> str:
    chi = {"utente": utente().id, "ente": ente_id()}
    return hmac.new(impostazioni().jwt_secret.encode(), b"computo-chat:" + C.canonica(d | chi), hashlib.sha256).hexdigest()


async def proponi(a: dict[str, Any]) -> dict[str, Any]:
    t = turno()
    try:
        await verifica_voce(VOCE, G.USA)
    except ErroreApi as e:
        raise ErroreStrumento("L'utente può solo consultare i computi: non può modificarli") from e
    if t.modifica is not None:
        raise ErroreStrumento("Una modifica alla volta: l'utente deve prima confermare quella già proposta")
    b = await _trova(a["computo"])
    if not isinstance(b, BozzaComputo):
        raise ErroreStrumento("Un file archiviato non si modifica: serve un computo in preparazione")
    nella_copia = _mia_copia(b)
    if not nella_copia and not a.get("nuova_copia") and (c := await _copia_di(b)) is not None:
        raise ErroreStrumento(f"La copia di lavoro c'è già: «{c.titolo}» ({_codice(c)}). Rileggi le voci di quella e proponi lì; nuova_copia solo se l'utente ne vuole un'altra")
    m: dict[str, Any] = {"azione": a["azione"], "voce": a.get("voce"), "codice": (a.get("codice") or "").strip()}
    try:
        if not m["codice"]:
            raise C.ModificaNonValida("Indica il codice della voce")
        voce = None
        if m["azione"] == C.AGGIUNGI:
            voce = await _voce_prezzario(b, m["codice"])
            m |= {"codice": voce["codice"], "voce": None, "categoria": _categoria(a.get("categoria"), b, t.messaggi)}
        if any(a.get(k) for k in B.FATTORI) or m["azione"] == C.MISURA:
            if m["azione"] == C.TOGLI:
                raise C.ModificaNonValida("Per togliere una voce non servono misure")
            m["misura"] = C.controlla_misura(a, t.messaggi)
            m["riga"] = a.get("riga") if m["azione"] == C.MISURA else None
        dopo = C.applica(b.dati, m, voce)
        effetto = await asyncio.to_thread(C.effetto, b.dati, dopo, m)
    except (C.ModificaNonValida, B.BozzaNonValida) as e:
        raise ErroreStrumento(str(e)) from e
    proposta = {"bozza_id": b.id, "versione": b.versione, "modifica": m, "copia": not nella_copia, "scade": int(time.time()) + VALIDA}
    t.modifica = {**effetto, "computo": b.titolo, "in_copia": not nella_copia, "avvisi": [AVVISO_OSTILE] if t.ostile else [],
                  "proposta": proposta, "firma": _firma(proposta)}  # fmt: skip
    t.letti.append(effetto)
    return {"proposta": "Pronta: la conferma l'utente con il pulsante sotto la risposta. Niente è ancora cambiato",
            "dove": "su una copia nuova del computo, che resta com'è" if not nella_copia else f"nella copia di lavoro «{b.titolo}»", **effetto, PER_APP: t.modifica}  # fmt: skip


def _categoria(scritta: str | None, b: BozzaComputo, messaggi: list[str]) -> str | None:
    """Una categoria del computo, o una scritta dall'utente; altrimenti quella dell'ultima voce."""
    presenti = [v.get("categoria") for v in b.dati.get("voci") or [] if v.get("categoria")]
    t = " ".join((scritta or "").split())
    if t:
        if uguale := next((c for c in presenti if c.casefold() == t.casefold()), None):
            return uguale
        if any(t.casefold() in m.casefold() for m in messaggi):
            return t[:255]
    return presenti[-1] if presenti else None


async def conferma(proposta: dict[str, Any], firma: str) -> dict[str, Any]:
    """L'utente ha premuto «Conferma» sulla scheda. Si rifanno tutti i controlli sul database."""
    if not hmac.compare_digest(_firma(proposta), firma):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La proposta non è valida: chiedi di nuovo la modifica")
    if proposta["scade"] < time.time():
        raise ErroreApi(HTTPStatus.CONFLICT, "La proposta è scaduta: chiedi di nuovo la modifica")
    b = await L.riga(BozzaComputo, proposta["bozza_id"], "Computo in preparazione")
    if b.versione != proposta["versione"]:
        raise ErroreApi(HTTPStatus.CONFLICT, CAMBIATO.replace("riaprilo prima di modificarlo", "chiedi di nuovo la modifica"))
    m = proposta["modifica"]
    try:
        voce = await _voce_prezzario(b, m["codice"]) if m["azione"] == C.AGGIUNGI else None
        if proposta["copia"]:
            if (gia := await _copia_di(b)) is not None and firma in gia.dati[SEGNO].get("firme", ()):
                raise ErroreApi(HTTPStatus.CONFLICT, f"Questa modifica è già nella copia «{gia.titolo}»")
            id_ = nuovo_id()
            dati = C.applica({**copia(b.dati), SEGNO: {"id": id_, "da": b.id, "firme": [firma]}}, m, voce)
            nuova = BozzaComputo(id=id_, ente_id=b.ente_id, contratto_id=b.contratto_id, ordine_id=b.ordine_id, prezzario_id=b.prezzario_id,
                                 titolo=f"{b.titolo[:235]} (copia Chat AI)", oggetto=b.oggetto, dati=dati, versione=1, creato_da=utente().username,
                                 totale=(await asyncio.to_thread(B.documento, dati)).totale())  # fmt: skip
            db().add(nuova)
            await db().flush()
            audit(db(), utente(), "contab_bozze", id_, "CREATA", {"da": b.id, "chat_ai": m["azione"], "codice": m["codice"]})
            await db().commit()
            b = nuova
        else:
            if not _mia_copia(b):  # non dovrebbe accadere: la proposta è firmata
                raise ErroreApi(HTTPStatus.FORBIDDEN, "La Chat AI modifica solo le copie che ha fatto lei")
            b = await salva(b, proposta["versione"], C.applica(b.dati, m, voce), "MODIFICATA", {"chat_ai": m["azione"], "codice": m["codice"]})
    except (C.ModificaNonValida, B.BozzaNonValida) as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    return {"id": b.id, "codice": _codice(b), "titolo": b.titolo, "versione": b.versione, "totale": testo(b.totale)}


# --- definizioni: corte, perché il modello interno le rilegge a ogni passo ---------------------------------------------


def _s(descrizione: str = "", massimo: int = 200, **altro: Any) -> dict[str, Any]:
    return {"type": "string", "maxLength": massimo, **({"description": descrizione} if descrizione else {}), **altro}


_COMPUTO = {"computo": _s("Codice del computo (b-… in preparazione, f-… file) o titolo")}
_INTERO = {"type": "integer", "minimum": 1}
_VOCI = (VOCE,)

STRUMENTI: list[Strumento] = [
    Strumento("computo_elenco", "Computi", "I computi in preparazione e i file di computo: codice, titolo, totale.",
              M._schema({"contratto": _s("Codice del contratto", 10), "testo": _s("Parte del titolo")}), elenco, voci=_VOCI),
    Strumento("computo_voci", "Voci di un computo", "Cerca voci di un computo, le più pesanti, quelle senza misure; con `voce` (numero) anche le righe di misura.",
              M._schema({**_COMPUTO, "testo": _s("Parole o codice"), "categoria": _s(), "voce": _INTERO, "senza_misure": {"type": "boolean"},
                         "ordina": _s(enum=["numero", "importo"]), "limite": {**_INTERO, "maximum": C.MAX_RIGHE}}, ("computo",)), voci, voci=_VOCI),
    Strumento("computo_totali", "Totali di un computo", "Totale, importi e percentuali per categoria, voci più pesanti, voci senza misure.",
              M._schema(_COMPUTO, ("computo",)), totali, voci=_VOCI),
    Strumento("computo_confronto", "Confronto fra due computi", "Differenze di quantità e importi fra due computi.",
              M._schema({"primo": _COMPUTO["computo"], "secondo": _COMPUTO["computo"]}, ("primo", "secondo")), confronto, voci=_VOCI),
    Strumento("computo_sal", "SAL di un contratto", "Gli stati di avanzamento di un contratto, con gli importi dall'inizio dei lavori.",
              M._schema({"contratto": _s("Codice del contratto", 10)}, ("contratto",)), sal, voci=_VOCI),
    Strumento("computo_prezzario", "Voci del prezzario del computo", "Cerca nel prezzario di un computo in preparazione le voci che si possono aggiungere.",
              M._schema({**_COMPUTO, "testo": _s("Lavorazione o codice"), "um": _s("Unità di misura", 20)}, ("computo", "testo")), prezzario, voci=_VOCI),
    Strumento("computo_proponi", "Proposta di modifica di un computo", "Prepara UNA modifica da far confermare all'utente: aggiungere una voce del prezzario, togliere una "
              "voce, cambiare o aggiungere una riga di misura. Le misure solo dai numeri scritti dall'utente.",
              M._schema({**_COMPUTO, "azione": _s(enum=list(C.AZIONI)), "codice": _s("Codice della voce", 80), "voce": {**_INTERO, "description": "Numero della voce, per togliere o cambiare"},
                         "riga": {**_INTERO, "description": "Riga di misura da cambiare; vuota = riga nuova"}, "categoria": _s("Categoria del computo"), "descrizione": _s("Della misura"),
                         **{k: _s(massimo=60) for k in B.FATTORI}, "detrazione": {"type": "boolean"},
                         "nuova_copia": {"type": "boolean", "description": "Solo se l'utente vuole un'altra copia"}}, ("computo", "azione", "codice")), proponi, voci=_VOCI),
]  # fmt: skip
