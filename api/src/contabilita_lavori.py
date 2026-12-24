"""AURA – Contabilità dei lavori, parti usate dalle rotte di file, SAL e certificati (routers/contabilita_computi.py e
contabilita_certificati.py): ambito (contratto o OdL), file letti, contesto dei prospetti, salvataggio nella cartella."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import lru_cache
from http import HTTPStatus
from pathlib import Path
from typing import Any

from deps import db, db_nocobase_ente, ente_id, impostazioni, risorse
from flask import request
from routers.contabilita_comune import codici_contratto, contratto, intestazione, ordine
from sqlalchemy import select
from web import ErroreApi

from common import archivio
from common import atti_aura as aa
from common.contabilita import documenti as D
from common.contabilita import prospetti as P
from common.contabilita import sal as S
from common.contabilita.avanzamento import avanzamento
from common.contabilita.modelli import COMPUTO, FileXpwe, Sal
from common.contabilita.quadro import Situazione, varianti
from common.contabilita.quadro_dati import quadri_di
from common.contabilita.xpwe import DocumentoXpwe, XpweNonValido, leggi
from common.contratti import contabilita_odl as codl
from common.contratti.modelli import OrdineLavoro, PropostaContratto
from common.documenti import DocumentiError
from common.nocobase.modelli import Contratto, Operatore

CARTELLE_CONTABILITA = ("49_Contab", "47_Contab", "45_Contab")  # nomi della fase nelle versioni v06, v05 e v04


@dataclass
class Ambito:
    """Il contratto o il suo OdL con contabilità propria."""

    contratto: Contratto
    ordine: OrdineLavoro | None
    aggiornato: Decimal | None = None  # importo del contratto con le varianti del quadro economico vigente

    @property
    def ordine_id(self) -> str | None:
        return self.ordine.id if self.ordine else None

    @property
    def importo(self) -> Decimal | None:
        return self.ordine.importo if self.ordine else self.aggiornato if self.aggiornato is not None else self.contratto.importo

    @property
    def con_variante(self) -> bool:
        return self.ordine is None and self.aggiornato is not None and self.aggiornato != self.contratto.importo

    @property
    def nome(self) -> str:
        return f"{self.contratto.codice or self.contratto.id}{f' OdL {self.ordine.numero:02d}' if self.ordine else ''}"

    @property
    def piu_finanziamenti(self) -> bool:
        return "," in (self.contratto.__dict__.get("finanziamento") or "")


async def ambito(contratto_id: int | None, ordine_id: str | None) -> Ambito:
    c = await contratto(contratto_id)
    o = await ordine(c, ordine_id)
    if o is not None and not codl.contabilita_per_odl((await dizionario(c)).get("tipo")):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Nei contratti applicativi SAL e certificati seguono il contratto, non l'ordine di lavoro")
    return Ambito(c, o, None if o else await importo_aggiornato(c))


async def importo_aggiornato(c: Contratto) -> Decimal | None:
    quadri = (await quadri_di(db(), ente_id(), [c.id])).get(c.id) or []
    return varianti(Situazione(contratto={"importo": c.importo}, quadri=quadri))[1]


async def dizionario(c: Contratto) -> dict[str, Any]:
    return await aa.contratto(db(), ente_id(), str(c.id), dbn=db_nocobase_ente()) or {}


async def ribasso_proposto(c: Contratto) -> Decimal | None:
    """Lo sconto del modulo «Nuovi affidamenti» da cui è nato il contratto, se c'è."""
    return (await db().scalars(select(PropostaContratto.sconto_percentuale).where(
        PropostaContratto.ente_id == ente_id(), PropostaContratto.contratto_id == c.id,
        PropostaContratto.sconto_percentuale.is_not(None)).limit(1))).first()  # fmt: skip


@lru_cache(maxsize=6)
def _letto(cartella: str, percorso: str) -> DocumentoXpwe:  # i file archiviati non cambiano; il documento non si modifica
    return leggi(archivio.leggi(cartella, percorso))


async def documento(f: FileXpwe) -> DocumentoXpwe:
    try:
        return await asyncio.to_thread(_letto, impostazioni().archivio_dir, f.percorso)
    except archivio.FileNonInArchivio as e:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non è più nell'archivio di AURA") from e
    except XpweNonValido as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e


async def riga(modello, id_: str | None, nome: str):
    x = await db().get(modello, id_) if id_ else None
    if x is None or x.ente_id != ente_id() or x.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, f"{nome} non trovato")
    return x


async def nome_rup(c: Contratto) -> str | None:
    if not c.rup_email:
        return None
    elenco = await aa.elenco_rup(db_nocobase_ente())
    return next((r["nome"] for r in elenco if r["email"].lower() == c.rup_email.lower()), c.rup_email)


async def dati_testata(a: Ambito) -> list[tuple[str, Any]]:
    """Righe dell'intestazione dei documenti: quello che manca non compare."""
    c = a.contratto
    cig, cup = await codici_contratto(c)
    if a.ordine is not None and a.ordine.cup:
        cup = [a.ordine.cup]
    op = await db_nocobase_ente().get(Operatore, c.operatore_id) if c.operatore_id else None
    dati = [("Contratto", " – ".join(x for x in (c.codice, c.titolo) if x))]
    if a.ordine is not None:
        dati.append(("Ordine di lavoro", " – ".join(x for x in (f"n. {a.ordine.numero}", a.ordine.oggetto) if x)))
    dati += [("CIG", ", ".join(cig)), ("CUP", ", ".join(cup)), ("Impresa", " – P.IVA ".join(x for x in (op.denominazione, op.partita_iva) if x) if op else None),
             ("Importo, IVA esclusa", a.importo), ("RUP", await nome_rup(c)), ("Direttore dei lavori", c.__dict__.get("dec_nome"))]  # fmt: skip
    return [(k, v) for k, v in dati if v not in (None, "")]


async def file_del_contratto(a: Ambito, tipo: str) -> FileXpwe | None:
    """L'ultimo file di quel tipo del contratto o dell'OdL."""
    return (await db().scalars(select(FileXpwe).where(
        FileXpwe.ente_id == ente_id(), FileXpwe.contratto_id == a.contratto.id, FileXpwe.ordine_id.is_(None) if a.ordine is None else FileXpwe.ordine_id == a.ordine_id,
        FileXpwe.tipo == tipo, FileXpwe.eliminato_il.is_(None)).order_by(FileXpwe.created_at.desc()).limit(1))).first()  # fmt: skip


async def contesto_file(f: FileXpwe, voci=None, sal: Sal | None = None) -> P.Contesto:
    """Contesto dei prospetti per un file, o per il SAL che ne è ricavato."""
    doc = await documento(f)
    c = P.Contesto(doc, doc.voci if voci is None else voci, nome_file=f.nome_file, intestazione=intestazione())
    if not f.contratto_id:
        c.dati = [("Oggetto", doc.dati_generali["oggetto"])] if doc.dati_generali.get("oggetto") else []
        return c
    a = await ambito(f.contratto_id, f.ordine_id)
    await _completa(c, a, sal)
    if f.tipo != COMPUTO and (g := await file_del_contratto(a, COMPUTO)):
        c.computo = await documento(g)
    return c


async def _completa(c: P.Contesto, a: Ambito, sal: Sal | None) -> None:
    c.dati, c.importo_contratto = await dati_testata(a), a.importo
    if sal is not None:
        c.sal = dati_sal(sal)
        r = await avanzamento(db(), ente_id(), a.contratto.id, a.ordine_id)
        numeri = {i: n for i, n in (await db().execute(select(Sal.id, Sal.numero).where(Sal.ente_id == ente_id(), Sal.contratto_id == a.contratto.id))).all()}
        c.precedenti = [p for p in r["certificati"] if p["ordine_id"] == a.ordine_id and numeri.get(p["sal_id"], 0) < sal.numero]


def dati_sal(s: Sal) -> dict[str, Any]:
    return {k: getattr(s, k) for k in ("numero", "data", "criterio", "lavori_lordo", "ribasso", "lavori_netto", "sicurezza", "altri_non_ribassabili", "totale", "ripartizione")}


async def contesto_sal(s: Sal) -> P.Contesto:
    if s.file_id:
        f = await riga(FileXpwe, s.file_id, "File del SAL")
        return await contesto_file(f, S.voci(await documento(f), s.criterio), s)
    c = P.Contesto(DocumentoXpwe(), [], intestazione=intestazione())
    await _completa(c, await ambito(s.contratto_id, s.ordine_id), s)
    return c


# ------------------------------------------------------------------ file prodotti


def nome_sicuro(*parti: Any) -> str:
    return re.sub(r"[^A-Za-z0-9._ -]+", "_", " ".join(str(p) for p in parti if p)).strip(" ._")[:120] or "documento"


def formato_chiesto() -> str:
    f = (request.args.get("formato") or "pdf").lower()
    if f not in D.FORMATI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Formato non previsto: xlsx, ods o pdf")
    return f


async def converti(doc: D.Documento, formato: str) -> bytes:
    contenuto = await asyncio.to_thread(D.xlsx, doc)
    if formato == "xlsx":
        return contenuto
    try:
        return await risorse().documenti.converti(contenuto, "documento.xlsx", formato)
    except DocumentiError as e:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, f"Conversione in {formato} non riuscita: {e}. Prova con xlsx") from e


async def cartella_contabilita(a: Ambito) -> Path:
    """Cartella 49_Contab del contratto (con la sottocartella dell'OdL). Deve esistere già: AURA crea solo quella dell'OdL."""
    try:
        base = await aa.cartella_contratto(db(), await dizionario(a.contratto), ente_id())
    except aa.CartellaNonValida as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Cartella del contratto non valida: {e}") from e
    if base is None or not await asyncio.to_thread(base.is_dir):
        raise ErroreApi(HTTPStatus.CONFLICT, "La cartella del contratto non esiste nell'archivio dei file: scarica il documento")
    nomi = [f.nome_sottocartella for f in await aa.fasi_ente(db(), ente_id()) if f.codice == codl.CODICE_FASE_CONTABILITA]
    for nome in dict.fromkeys((*nomi, *CARTELLE_CONTABILITA)):
        cartella = base / aa.sottocartella_sicura(nome)
        if await asyncio.to_thread(cartella.is_dir):
            break
    else:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Nella cartella del contratto manca «{CARTELLE_CONTABILITA[0]}»: creala o scarica il documento")
    if a.ordine is not None:
        cartella = cartella / codl.sottocartella_contabile(a.ordine.numero)
    if not aa.dentro(cartella, await aa.radici_consentite(db(), ente_id())):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La cartella è fuori dall'archivio")
    return cartella


async def archivia(a: Ambito, contenuto: bytes, nome: str, estensione: str) -> str:
    """Salva nella cartella del contratto senza sovrascrivere; restituisce cartella e nome del file."""
    cartella = await cartella_contabilita(a)
    try:
        p = await asyncio.to_thread(aa.salva_documento, cartella, aa.nome_file(nome, date.today(), estensione), contenuto)
    except OSError as e:
        raise ErroreApi(HTTPStatus.CONFLICT, "Non riesco a scrivere nella cartella del contratto: controlla i permessi della condivisione") from e
    return "/".join(p.parts[-3 if a.ordine is not None else -2 :])
