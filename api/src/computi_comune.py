"""AURA – Contabilità: parti comuni ai controlli dei computi (routers/computi_verifiche.py e computi_tol.py). Un file XPWE e una bozza
diventano lo stesso `Computo`; qui stanno anche le classificazioni confermate (TOL e categorie SOA) con proposte e salvataggio."""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any, Literal

import contabilita_lavori as L
from deps import audit, db, db_dati_ente, ente_id, risorse, utente
from flask import request
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from web import ErroreApi

from common import ricerca_documenti as rd
from common.contabilita import classificazione as C
from common.contabilita import computo_bozza as B
from common.contabilita import prezzari_lettura as PL
from common.contabilita.modelli import BozzaComputo, ClassificazioneVoce, FileXpwe
from common.contabilita.numeri import testo
from common.contabilita.xpwe import DocumentoXpwe
from common.llm import testo_prompt

log = logging.getLogger("atti_api.contabilita")
SCHEDA = "contabilita.computi"
NON_VALIDO = HTTPStatus.UNPROCESSABLE_ENTITY
TEMPO_MODELLO = 90
Q = ClassificazioneVoce


@dataclass
class Computo:
    oggetto: str  # C.FILE, C.BOZZA
    riga: FileXpwe | BozzaComputo
    doc: DocumentoXpwe
    ambito: L.Ambito | None = None

    @property
    def id(self) -> str:
        return self.riga.id

    @property
    def titolo(self) -> str:
        return self.riga.titolo or getattr(self.riga, "nome_file", "")

    @property
    def bozza(self) -> BozzaComputo | None:
        return self.riga if self.oggetto == C.BOZZA else None

    @property
    def voci_bozza(self) -> list[dict[str, Any]] | None:
        return (self.riga.dati.get("voci") or []) if self.oggetto == C.BOZZA else None

    async def dati(self) -> list[tuple[str, Any]]:
        """Intestazione delle stampe: contratto e computo."""
        dati = await L.dati_testata(self.ambito) if self.ambito else []
        oggetto = (self.riga.oggetto if self.bozza else None) or self.doc.dati_generali.get("oggetto")
        return [*dati, *([("Oggetto", oggetto)] if oggetto else []), ("Computo", self.titolo + (f" (versione {self.riga.versione})" if self.bozza else ""))]


async def computo(oggetto: str, id_: str) -> Computo:
    """Il file o la bozza dell'ente, 404 altrimenti. Vale il permesso di Computi e SAL, controllato dalla rotta: chi può caricare un computo può
    anche confermarne TOL e categorie."""
    if oggetto == C.FILE:
        r = await L.riga(FileXpwe, id_, "File")
        doc = await L.documento(r)
    elif oggetto == C.BOZZA:
        r = await L.riga(BozzaComputo, id_, "Computo in preparazione")
        try:
            doc = await asyncio.to_thread(B.documento, r.dati, r.oggetto or r.titolo)
        except B.BozzaNonValida as e:
            raise ErroreApi(NON_VALIDO, str(e)) from e
    else:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Computo non trovato")
    a = await L.ambito(r.contratto_id, r.ordine_id) if r.contratto_id else None
    if not doc.voci:
        raise ErroreApi(NON_VALIDO, "Il computo non ha ancora voci")
    return Computo(oggetto, r, doc, a)


# --------------------------------------------------------------------------- classificazioni confermate


async def righe_di(oggetto_id: str, tipo: str, *, scrivi: bool = False) -> list[ClassificazioneVoce]:
    q = select(Q).where(Q.ente_id == ente_id(), Q.oggetto_id == oggetto_id, Q.tipo == tipo)
    return list((await db().scalars(q.with_for_update() if scrivi else q)).all())  # chi scrive tiene le righe: due salvataggi non si sovrappongono


def assegnate(righe: Iterable[ClassificazioneVoce]) -> dict[tuple[str, str], str]:
    return {(r.ambito, r.chiave): r.valore for r in righe if r.valore}


async def conferme(tipo: str, oggetto_id: str, elenco: list[C.Articolo]) -> C.Conferme:
    """Quello che l'ente ha già confermato: per codice negli altri computi, per capitolo in tutti. Contano i soli computi non eliminati."""
    vivi = or_(and_(Q.oggetto == C.FILE, Q.oggetto_id.in_(select(FileXpwe.id).where(FileXpwe.ente_id == ente_id(), FileXpwe.eliminato_il.is_(None)))),
               and_(Q.oggetto == C.BOZZA, Q.oggetto_id.in_(select(BozzaComputo.id).where(BozzaComputo.ente_id == ente_id(), BozzaComputo.eliminato_il.is_(None)))))  # fmt: skip
    base = (Q.ente_id == ente_id(), Q.tipo == tipo, Q.ambito == C.ARTICOLO, Q.valore.is_not(None), vivi)
    out = C.Conferme()
    chiavi = sorted({PL.chiave(a.codice) for a in elenco if a.codice})
    for i in range(0, len(chiavi), 500):
        q = select(Q.chiave_prezzario, Q.valore, func.count(func.distinct(Q.oggetto_id))).where(*base, Q.oggetto_id != oggetto_id, Q.chiave_prezzario.in_(chiavi[i : i + 500]))
        for k, v, n in (await db().execute(q.group_by(Q.chiave_prezzario, Q.valore))).all():
            out.per_codice.setdefault(k, Counter())[v] += n
    capitoli = sorted({a.capitolo[:500] for a in elenco if a.capitolo})
    for i in range(0, len(capitoli), 200):
        q = select(Q.capitolo, Q.valore, func.count(func.distinct(Q.chiave_prezzario))).where(*base, Q.capitolo.in_(capitoli[i : i + 200])).group_by(Q.capitolo, Q.valore)
        for k, v, n in (await db().execute(q)).all():
            out.per_capitolo.setdefault(C.chiave_capitolo(k), Counter())[v] += n
    return out


@dataclass
class Classificato:
    computo: Computo
    righe: list[ClassificazioneVoce]
    articoli: list[C.Articolo] = field(default_factory=list)

    @property
    def assegnate(self) -> dict[tuple[str, str], str]:
        return assegnate(self.righe)

    def valori(self) -> dict[str, str | None]:
        """{chiave dell'articolo: valore}. Un articolo in categorie diverse può averne più d'uno: si scrivono tutti."""
        out: dict[str, list[str]] = {}
        confermate = self.assegnate
        for v in self.computo.doc.voci:
            x = C.valore(self.computo.doc, v, confermate)
            elenco = out.setdefault(C.chiave_articolo(self.computo.doc, v), [])
            if x and x not in elenco:
                elenco.append(x)
        return {k: ", ".join(v) or None for k, v in out.items()}


async def classificato(tipo: str, oggetto: str, id_: str, *, scrivi: bool = False) -> Classificato:
    c = await computo(oggetto, id_)
    return Classificato(c, await righe_di(c.id, tipo, scrivi=scrivi), await asyncio.to_thread(C.articoli, c.doc))


def _da_proporre(x: Classificato, risolti: dict[str, str | None]) -> list[C.Articolo]:
    """Senza i costi della sicurezza: si dividono in proporzione, salvo che l'utente scelga lui dove metterli."""
    return [a for a in x.articoli if not risolti.get(a.chiave) and not a.sicurezza]


async def risposta(x: Classificato, tipo: str, regole: Iterable[C.Regola], valori: dict[str, str]) -> dict[str, Any]:
    """Articoli con la scelta confermata o la proposta, e le categorie del computo."""
    confermate, risolti = {(r.ambito, r.chiave): r for r in x.righe}, x.valori()
    liberi = _da_proporre(x, risolti)
    proposte = await asyncio.to_thread(C.proponi, liberi, await conferme(tipo, x.computo.id, liberi), list(regole))
    articoli = []
    for a in x.articoli:
        r, p = confermate.get((C.ARTICOLO, a.chiave)), proposte.get(a.chiave)
        articoli.append({
            "chiave": a.chiave, "codice": a.codice, "descrizione": a.descrizione[:600], "um": a.um, "capitolo": a.capitolo, "categorie": a.categorie, "voci": a.voci, "importo": testo(a.importo),
            "sicurezza": a.sicurezza, "valore": risolti.get(a.chiave), "proprio": r.valore if r else None, "versione": r.versione if r else 0,
            "origine": r.origine if r and r.valore else None, "confermata_da": r.confermata_da if r else None, "confermata_il": r.confermata_il.isoformat() if r else None,
            "proposta": {"valore": p.valore, "origine": p.origine, "motivo": p.motivo} if p else None})  # fmt: skip
    categorie = []
    for nome in dict.fromkeys(k for a in x.articoli for k in a.categorie):
        r = confermate.get((C.CATEGORIA, k := C.chiave_categoria(nome)))
        categorie.append({"chiave": k, "nome": nome, "valore": r.valore if r else None, "versione": r.versione if r else 0, "confermata_da": r.confermata_da if r else None})
    b = x.computo.bozza
    return {"oggetto": x.computo.oggetto, "id": x.computo.id, "titolo": x.computo.titolo, "contratto_id": x.computo.riga.contratto_id, "versione": b.versione if b else None,
            "valori": valori, "origini": C.ORIGINI, "articoli": articoli, "categorie": categorie}  # fmt: skip


class RigaScelta(BaseModel):
    ambito: Literal["articolo", "categoria"] = "articolo"
    chiave: str = Field(min_length=64, max_length=64)
    valore: str | None = Field(None, max_length=10)  # vuoto: toglie
    versione: int = Field(0, ge=0)  # quella letta; 0 se la riga non c'era
    origine: Literal["manuale", "stesso_codice", "capitolo", "regola", "modello"] = "manuale"


class Scelte(BaseModel):
    righe: list[RigaScelta] = Field(min_length=1, max_length=20000)


def _adesso() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


_CONFLITTO = "Un collega ha appena cambiato queste scelte: riapri la pagina e ricontrolla"


async def salva(x: Classificato, tipo: str, scelte: Scelte, valori: dict[str, str]) -> None:
    """Scrive le conferme dell'utente. 409 se una riga è cambiata da quando l'ha letta."""
    presenti = {(r.ambito, r.chiave): r for r in x.righe}
    articoli = {a.chiave: a for a in x.articoli}
    categorie = {C.chiave_categoria(k): k for a in x.articoli for k in a.categorie}
    conta = Counter()
    for s in {(r.ambito, r.chiave): r for r in scelte.righe}.values():
        v = (s.valore or "").strip().upper() or None
        if v is not None and v not in valori:
            raise ErroreApi(NON_VALIDO, f"«{s.valore}» non è fra i valori ammessi")
        if s.chiave not in (articoli if s.ambito == C.ARTICOLO else categorie):
            raise ErroreApi(HTTPStatus.CONFLICT, "Il computo è cambiato: una delle voci non c'è più. Riapri la pagina")
        r = presenti.get((s.ambito, s.chiave))
        if r is not None and r.valore == v:
            continue
        if s.versione != (r.versione if r else 0):
            raise ErroreApi(HTTPStatus.CONFLICT, _CONFLITTO)
        if r is None:
            if v is None:
                continue
            a = articoli.get(s.chiave) if s.ambito == C.ARTICOLO else None
            r = Q(ente_id=ente_id(), oggetto=x.computo.oggetto, oggetto_id=x.computo.id, tipo=tipo, ambito=s.ambito, chiave=s.chiave, versione=0,
                  codice=(a.codice[:80] or None) if a else None, chiave_prezzario=PL.chiave(a.codice) or None if a and a.codice else None,
                  descrizione=(a.descrizione if a else categorie[s.chiave])[:500], capitolo=(a.capitolo[:500] or None) if a else None)  # fmt: skip
            db().add(r)
            x.righe.append(r)
        r.valore, r.origine, r.versione = v, s.origine, r.versione + 1
        r.confermata_da, r.confermata_il = utente().username, _adesso()
        conta[v or "tolte"] += 1
    if not conta:
        return
    audit(db(), utente(), "contab_classificazioni", x.computo.id, "CONFERMATE", {"tipo": tipo, "oggetto": x.computo.oggetto, "voci": dict(conta)})
    try:
        await db().commit()
    except IntegrityError as e:  # la stessa voce scritta nello stesso momento da un altro
        await db().rollback()
        raise ErroreApi(HTTPStatus.CONFLICT, _CONFLITTO) from e


async def copia_classificazioni(da_id: str, oggetto: str, a_id: str, chiavi: dict[str, str] | None = None, nuovi: DocumentoXpwe | None = None) -> int:
    """Le conferme di un computo in un altro (duplicato, archiviato, passato a un altro prezzario). `chiavi`: articoli che cambiano codice, con
    il documento `nuovi` in cui si leggono codice e testo. Non fa il commit."""
    viste, articoli = set(), {a.chiave: a for a in C.articoli(nuovi)} if nuovi is not None else {}
    for r in (await db().scalars(select(Q).where(Q.ente_id == ente_id(), Q.oggetto_id == da_id, Q.valore.is_not(None)).order_by(Q.confermata_il.desc()))).all():
        chiave = (chiavi or {}).get(r.chiave, r.chiave) if r.ambito == C.ARTICOLO else r.chiave
        if (r.tipo, r.ambito, chiave) in viste:  # due voci diventate la stessa: vale l'ultima conferma
            continue
        viste.add((r.tipo, r.ambito, chiave))
        a = articoli.get(chiave)
        db().add(Q(ente_id=r.ente_id, oggetto=oggetto, oggetto_id=a_id, tipo=r.tipo, ambito=r.ambito, chiave=chiave, codice=a.codice[:80] or None if a else r.codice,
                   chiave_prezzario=PL.chiave(a.codice) or None if a else r.chiave_prezzario, descrizione=a.descrizione[:500] if a else r.descrizione,
                   capitolo=a.capitolo[:500] or None if a else r.capitolo, valore=r.valore, origine=r.origine, versione=1, confermata_da=r.confermata_da, confermata_il=r.confermata_il))  # fmt: skip
    return len(viste)


# --------------------------------------------------------------------------- modello interno, a richiesta


class ChiediModello(BaseModel):
    chiavi: list[str] = Field(default_factory=list, max_length=C.MAX_MODELLO)  # vuoto: le prime senza scelta e senza proposta


async def chiedi_modello(x: Classificato, m: ChiediModello, regole: Iterable[C.Regola], tipo: str, valori: dict[str, str], cosa: str) -> dict[str, Any]:
    """Proposte del modello interno per le voci rimaste. Non salva nulla."""
    from common.riservatezza.instradamento import UscitaBloccata, con_livello
    from common.riservatezza.uscite import RISERVATO

    llm = risorse().llm
    if llm is None:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "Il modello di intelligenza artificiale non è configurato: scegli a mano")
    liberi = _da_proporre(x, x.valori())
    if m.chiavi:
        rimasti = [a for a in liberi if a.chiave in set(m.chiavi)]
    else:
        proposte = C.proponi(liberi, await conferme(tipo, x.computo.id, liberi), list(regole))
        rimasti = [a for a in liberi if a.chiave not in proposte]
    gruppo = rimasti[: C.MAX_MODELLO]
    await db().commit()  # il modello può metterci molto: niente transazione aperta
    out: dict[str, C.Proposta] = {}
    fermo = None
    try:
        with con_livello(RISERVATO):  # solo il modello dell'ente
            async with asyncio.timeout(TEMPO_MODELLO):
                for i in range(0, len(gruppo), C.PER_CHIAMATA):
                    out |= await C.dal_modello(llm, gruppo[i : i + C.PER_CHIAMATA], valori, cosa, testo_prompt)
    except UscitaBloccata as e:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, "Serve il modello interno dell'ente, che non è configurato: scegli a mano") from e
    except Exception as e:
        log.info("Voci non classificate dal modello: %s", type(e).__name__)
        if not out:
            raise ErroreApi(HTTPStatus.BAD_GATEWAY, "Il modello non ha risposto: riprova fra poco, o scegli a mano") from e
        fermo = "Il modello si è fermato prima della fine: ci sono solo le prime proposte"
    return {"proposte": {k: {"valore": p.valore, "origine": p.origine, "motivo": p.motivo} for k, p in out.items()}, "chieste": len(gruppo),
            "rimaste": len(rimasti) - len(gruppo), "avviso": fermo}  # fmt: skip


def vero(nome: str, predefinito: bool = False) -> bool:
    v = request.args.get(nome)
    return predefinito if v is None else v == "1"
