"""Contabilità → Liquidazione (23/12/2026): il giro delle fatture dal prelievo agli amministrativi.

da esaminare → in firma → firmata → trasmessa → liquidata, oppure respinta o contestata con un motivo. Qui: chi vede che cosa,
elenco, prelievo dalla fonte attiva, assegnazione ai contratti, stati. I documenti da firmare e il ricarico sono in
liquidazione_firma.py, l'invio in liquidazione_invio.py. Nessuna funzione fa commit, tranne [preleva] (un file alla volta).

Chi vede: Admin e Amministrativi tutte le fatture (ma liquidano solo quelli scelti in Amministrazione → Destinatari delle e-mail); il RUP quelle dei contratti di cui è RUP o assistente e quelle senza un
contratto riconosciuto; gli altri nessuna.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import secrets
import time
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from sqlalchemy import String, case, cast, func, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from common import destinatari_email as DE
from common import percorsi
from common.contabilita import controlli_fatture as CF
from common.contabilita import fatture as F
from common.contabilita.contratti_dati import dati_contratti
from common.contabilita.liquidazione_modelli import (
    CONTESTATA,
    DA_ESAMINARE,
    FIRMATA,
    IN_FIRMA,
    LIQUIDATA,
    PDF,
    RESPINTA,
    STATI,
    TRASMESSA,
    Documento,
    Evento,
    ImpostazioniLiquidazione,
    Pratica,
    Presa,
    Trasmissione,
)
from common.contabilita.modelli import Fattura, QuotaFattura
from common.contabilita.numeri import cent, euro, somma, testo
from common.contratti.modelli import OrdineLavoro
from common.models import nuovo_id

log = logging.getLogger("common.contabilita.liquidazione")

ALFABETO = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # senza 0, 1, I, L, O
ATTESTAZIONE_PREDEFINITA = {
    "titolo": "Attestazione per la liquidazione",
    "premessa": "Vista la fattura riportata di seguito, il sottoscritto dichiara che:",
    "voci": ["la prestazione è stata eseguita regolarmente ed è conforme al contratto;",
             "le quantità e i prezzi fatturati corrispondono a quanto ordinato ed eseguito;",
             "nulla osta alla liquidazione della fattura."],
}  # fmt: skip
TIPO_EMAIL = "liquidazioni"  # destinatari scelti in Amministrazione: ricevono le e-mail e liquidano
SECONDI_PRELIEVO = 25  # per richiesta: l'app continua finché ne restano
_ESTENSIONI = (".xml", ".p7m", ".zip", ".pdf")


class NonAmmesso(ValueError):
    """Operazione non possibile: il messaggio è per l'utente."""


class ErroreFonte(ValueError):
    """Il gestionale contabile non risponde come previsto: il messaggio è per l'utente."""


def errori_del_gestionale() -> tuple[type[Exception], ...]:
    """Gli errori dell'area del collegamento con un messaggio già adatto all'utente."""
    try:
        from common.cifratura import ErroreCifratura
        from common.contabilita.gestionale.soap import ErroreSoap
    except ImportError:
        return (ErroreFonte,)
    return (ErroreSoap, ErroreCifratura, ErroreFonte)


# --------------------------------------------------------------------------- chi vede e chi firma


@dataclass
class Ambito:
    """[contratti] None = tutti (Admin e Amministrativi)."""

    contratti: set[int] | None = field(default_factory=set)
    admin: bool = False
    amministrativo: bool = False
    liquida: bool = False  # scelto fra i destinatari «Liquidazioni»: scarica i firmati, segna liquidate, rimanda
    rup_email: str | None = None
    rup_nome: str | None = None
    messaggio: str | None = None

    @property
    def nessuno(self) -> bool:
        return self.contratti is not None and not self.rup_email

    def vede(self, contratti: Iterable[int]) -> bool:
        if self.contratti is None:
            return True
        suoi = set(contratti)
        return not self.nessuno and (not suoi or bool(suoi & self.contratti))

    def firma(self, contratti: Iterable[int]) -> bool:
        """Scarica per la firma, ricarica e trasmette: il RUP (o assistente) e l'Admin."""
        return self.admin or (self.contratti is not None and self.vede(contratti))

    def conferma(self, contratto_id: int) -> bool:
        return self.contratti is None or contratto_id in self.contratti


async def ambito(s: AsyncSession, sd: AsyncSession, utente) -> Ambito:
    from common import atti_aura as aa

    a = await aa.ambito_atti(s, sd, utente)
    if a.modalita == aa.AMBITO_TUTTI:
        liquida = a.admin or utente.username in {u.username for u in await DE.destinatari(s, utente.ente_id, TIPO_EMAIL)}
        return Ambito(None, admin=a.admin, amministrativo=not a.admin, liquida=liquida)
    if a.modalita == aa.AMBITO_RUP and a.rup_email:
        return Ambito({int(i) for i in await aa.contratti_del_rup(sd, a.rup_email)}, rup_email=a.rup_email, rup_nome=a.rup_nome)
    return Ambito(set(), messaggio="La liquidazione è dei RUP e degli Amministrativi: il tuo indirizzo e-mail non è nell'elenco dei RUP "
                                   "(Amministrazione → Organizzazione → RUP).")  # fmt: skip


@dataclass
class Giro:
    """Ciò che serve a ogni operazione."""

    s: AsyncSession
    sd: AsyncSession
    ente_id: str
    username: str
    ambito: Ambito
    archivio_dir: str
    nome: str | None = None  # nome completo dell'utente
    email: str | None = None

    async def evento(self, fattura_id: str, azione: str, descrizione: str, dettaglio: dict[str, Any] | None = None) -> None:
        self.s.add(Evento(fattura_id=fattura_id, azione=azione, descrizione=descrizione, dettaglio=dettaglio, utente=self.username,
                          quando=datetime.now().replace(microsecond=0)))  # fmt: skip

    async def pratica(self, f: Fattura) -> Pratica:
        """La pratica della fattura, creata se manca con un codice breve unico nell'ente."""
        p = (await self.s.scalars(select(Pratica).where(Pratica.fattura_id == f.id))).first()
        for _ in range(8):
            if p is not None:
                return p
            nuova = Pratica(id=nuovo_id(), ente_id=self.ente_id, fattura_id=f.id, codice="F-" + "".join(secrets.choice(ALFABETO) for _ in range(4)),
                            stato=DA_ESAMINARE, rimandata=False, aggiornato_da=self.username)  # fmt: skip
            try:
                async with self.s.begin_nested():
                    self.s.add(nuova)
                    await self.s.flush()
                return nuova
            except IntegrityError:  # codice già usato, o pratica creata nello stesso momento
                p = (await self.s.scalars(select(Pratica).where(Pratica.fattura_id == f.id))).first()
        raise NonAmmesso("Codice della fattura non assegnato: riprova")

    async def fatture(self, ids: Iterable[str]) -> list[tuple[Fattura, list[QuotaFattura]]]:
        """Le fatture visibili all'utente con le loro quote, nell'ordine chiesto; quelle che non vede sono come inesistenti."""
        chiesti = list(dict.fromkeys(ids))
        q = select(Fattura).where(Fattura.ente_id == self.ente_id, Fattura.eliminato_il.is_(None), Fattura.id.in_(chiesti))
        trovate = {f.id: f for f in (await self.s.scalars(q)).all()}
        quote = await quote_di(self.s, trovate)
        return [(trovate[i], quote.get(i, [])) for i in chiesti if i in trovate and self.ambito.vede(x.contratto_id for x in quote.get(i, []))]

    async def fattura(self, fattura_id: str) -> tuple[Fattura, list[QuotaFattura]]:
        trovate = await self.fatture([fattura_id])
        if not trovate:
            raise LookupError("Fattura non trovata")
        return trovate[0]


async def quote_di(s: AsyncSession, ids: Iterable[str]) -> dict[str, list[QuotaFattura]]:
    out: dict[str, list[QuotaFattura]] = {}
    elenco = list(ids)
    if elenco:
        for q in (await s.scalars(select(QuotaFattura).where(QuotaFattura.fattura_id.in_(elenco)).order_by(QuotaFattura.contratto_id, QuotaFattura.id))).all():
            out.setdefault(q.fattura_id, []).append(q)
    return out


# --------------------------------------------------------------------------- impostazioni


async def impostazioni(s: AsyncSession, ente_id: str) -> dict[str, Any]:
    r = await s.get(ImpostazioniLiquidazione, ente_id)
    return {"contenuto": r.contenuto if r else PDF, "attestazione": (r.attestazione if r else None) or ATTESTAZIONE_PREDEFINITA,
            "max_mb": r.max_mb if r else 15, "oltre": r.oltre if r else "dividi", "salva_nel_contratto": bool(r and r.salva_nel_contratto)}  # fmt: skip


# --------------------------------------------------------------------------- stato ed elenco


def stato_giro(f: Fattura, p: Pratica | None) -> str:
    """Lo stato mostrato: quello della fattura prevale quando dice di più (liquidata nel gestionale, contestata in Fatture)."""
    if f.stato in ("liquidata", "pagata"):
        return LIQUIDATA
    if f.stato in ("contestata", "rifiutata"):
        return CONTESTATA if f.stato == "contestata" else RESPINTA
    return DA_ESAMINARE if p is None or p.stato in (CONTESTATA, RESPINTA) else p.stato


_STATO = case((Fattura.stato.in_(("liquidata", "pagata")), LIQUIDATA), (Fattura.stato == "contestata", CONTESTATA), (Fattura.stato == "rifiutata", RESPINTA),
              (or_(Pratica.stato.is_(None), Pratica.stato.in_((CONTESTATA, RESPINTA))), DA_ESAMINARE), else_=Pratica.stato)  # fmt: skip
_COLONNE = ("id", "numero", "data", "tipo_documento", "segno", "fornitore", "fornitore_piva", "cig", "cup", "imponibile", "iva", "totale", "netto_a_pagare",
            "data_scadenza", "stato", "avvisi", "da_confermare", "origine", "causale", "percorso", "percorso_pdf", "nome_file")  # fmt: skip


def _visibili(g: Giro):
    q = select(Fattura).where(Fattura.ente_id == g.ente_id, Fattura.eliminato_il.is_(None))
    if g.ambito.contratti is None:
        return q
    if g.ambito.nessuno:
        return q.where(Fattura.id.is_(None))
    con_quota = select(QuotaFattura.fattura_id)
    return q.where(or_(Fattura.id.not_in(con_quota), Fattura.id.in_(con_quota.where(QuotaFattura.contratto_id.in_(sorted(g.ambito.contratti))))))


async def elenco(g: Giro, *, stati: list[str] | None = None, q: str | None = None, rup: str | None = None, contratto_id: int | None = None,
                 scadenza: str | None = None, avvisi: bool = False, pagina: int = 1, per_pagina: int = 100, oggi: date | None = None) -> dict[str, Any]:  # fmt: skip
    """Righe, totali e conteggi per stato (i conteggi non tengono conto del filtro sullo stato)."""
    oggi = oggi or date.today()
    base = _visibili(g).outerjoin(Pratica, Pratica.fattura_id == Fattura.id)
    for parola in (q or "").split()[:6]:
        p = f"%{parola}%"
        base = base.where(or_(Fattura.numero.like(p), Fattura.fornitore.like(p), Fattura.fornitore_piva.like(p), Pratica.codice.like(p),
                              cast(Fattura.cig, String(500)).like(p)))  # fmt: skip
    if rup and g.ambito.contratti is None:
        from common.contratti.assistenti import ids_del_rup

        suoi = sorted(int(i) for i in await ids_del_rup(g.sd, rup))
        base = base.where(Fattura.id.in_(select(QuotaFattura.fattura_id).where(QuotaFattura.contratto_id.in_(suoi))))
    if contratto_id:
        base = base.where(Fattura.id.in_(select(QuotaFattura.fattura_id).where(QuotaFattura.contratto_id == contratto_id)))
    if scadenza == "scadute":
        base = base.where(Fattura.data_scadenza < oggi)
    elif (scadenza or "").isdigit():
        base = base.where(Fattura.data_scadenza.between(oggi, oggi + timedelta(days=int(scadenza))))
    conteggi = {k: {"numero": 0, "totale": "0.00"} for k in STATI}
    for stato, n, totale in (await g.s.execute(base.with_only_columns(_STATO, func.count(), func.sum(Fattura.segno * Fattura.totale)).group_by(_STATO))).all():
        conteggi[stato] = {"numero": n, "totale": testo(cent(Decimal(str(totale or 0))))}
    if stati:
        base = base.where(_STATO.in_(stati))
    righe = (await g.s.execute(base.add_columns(Pratica).options(load_only(*(getattr(Fattura, c) for c in _COLONNE)))
                               .order_by(Fattura.data_scadenza.is_(None), Fattura.data_scadenza, Fattura.data, Fattura.id))).all()  # fmt: skip
    if avvisi:
        righe = [r for r in righe if CF.peggiore(r[0].avvisi or []) in (CF.ATTENZIONE, CF.ERRORE)]
    parte = righe[(pagina - 1) * per_pagina : pagina * per_pagina]
    return {"fatture": await viste(g, [(f, p) for f, p in parte], oggi), "trovate": len(righe), "pagina": pagina, "per_pagina": per_pagina,
            "conteggi": conteggi, "totale": testo(cent(somma(f.segno * f.totale for f, _ in righe if f.totale is not None)))}  # fmt: skip


async def viste(g: Giro, coppie: list[tuple[Fattura, Pratica | None]], oggi: date | None = None) -> list[dict[str, Any]]:
    oggi = oggi or date.today()
    ids = [f.id for f, _ in coppie]
    quote = await quote_di(g.s, ids)
    contratti = await dati_contratti(g.sd, {q.contratto_id for x in quote.values() for q in x}) if quote else {}
    ordini = {}
    if con_ordine := {q.ordine_id for x in quote.values() for q in x if q.ordine_id}:
        ordini = {o.id: o.numero for o in (await g.s.scalars(select(OrdineLavoro).where(OrdineLavoro.id.in_(con_ordine)))).all()}
    documenti, invii = {}, {}
    if doc := [p.documento_id for _, p in coppie if p and p.documento_id]:
        documenti = {d.id: d for d in (await g.s.scalars(select(Documento).where(Documento.id.in_(doc)))).all()}
    if tra := {p.trasmissione_id for _, p in coppie if p and p.trasmissione_id}:
        invii = {t.id: t for t in (await g.s.scalars(select(Trasmissione).where(Trasmissione.id.in_(tra)))).all()}
    return [_vista(g, f, p, quote.get(f.id, []), contratti, ordini, documenti.get(p.documento_id) if p else None,
                   invii.get(p.trasmissione_id) if p else None, oggi) for f, p in coppie]  # fmt: skip


def confermata(quote: list[QuotaFattura]) -> bool:
    return bool(quote) and not any(q.proposta for q in quote)


def _vista(g: Giro, f: Fattura, p: Pratica | None, quote, contratti, ordini, doc: Documento | None, invio: Trasmissione | None, oggi: date) -> dict[str, Any]:
    stato = stato_giro(f, p)
    aperta = stato in (DA_ESAMINARE, IN_FIRMA, FIRMATA, TRASMESSA)
    avvisi = [a for a in f.avvisi or [] if a.get("livello") in (CF.ATTENZIONE, CF.ERRORE, CF.INFO)]
    ids = [q.contratto_id for q in quote]
    return {
        "id": f.id, "codice": p.codice if p else None, "numero": f.numero, "data": f.data, "tipo_documento": f.tipo_documento, "segno": f.segno,
        "fornitore": f.fornitore, "cig": f.cig or [], "cup": f.cup or [], "causale": f.causale,
        **{k: testo(getattr(f, k)) for k in ("imponibile", "iva", "totale", "netto_a_pagare")},
        "scadenza": f.data_scadenza, "giorni": (f.data_scadenza - oggi).days if f.data_scadenza and aperta else None,
        "stato": stato, "stato_nome": STATI[stato], "stato_fattura": f.stato, "motivo": p.motivo if p else None, "rimandata": bool(p and p.rimandata),
        "contratti": [{"contratto_id": q.contratto_id, "codice": (c := contratti.get(q.contratto_id) or {}).get("codice"), "titolo": c.get("titolo"),
                       "rup_email": c.get("rup_email"), "ordine_id": q.ordine_id, "ordine": ordini.get(q.ordine_id), "imponibile": testo(q.imponibile),
                       "iva": testo(q.iva), "proposta": q.proposta, "mio": g.ambito.conferma(q.contratto_id)} for q in quote],
        "confermata": confermata(quote), "senza_cig_motivo": p.senza_cig_motivo if p else None,
        "pronta": stato == FIRMATA and (confermata(quote) or bool(p and p.senza_cig_motivo)),
        "avvisi": avvisi, "livello": CF.peggiore(avvisi), "da_confermare": f.da_confermare, "origine": f.origine, "nome_file": f.nome_file,
        "puo_firmare": g.ambito.firma(ids),
        "firma": None if doc is None else {"documento_id": doc.id, "lotto_id": doc.lotto_id, "nome": doc.nome_file, "firmato": doc.firmato_nome,
                                           "firmato_il": doc.firmato_il, "verifica": doc.verifica},
        "trasmissione": None if invio is None else {"id": invio.id, "stato": invio.stato, "canale": invio.canale, "quando": invio.created_at,
                                                    "utente": invio.utente},
        "data_liquidazione": p.data_liquidazione if p else None, "atto": p.atto if p else None, "importo_liquidato": testo(p.importo_liquidato) if p else None,
    }  # fmt: skip


async def storia(g: Giro, fattura_id: str) -> list[dict[str, Any]]:
    righe = (await g.s.scalars(select(Evento).where(Evento.fattura_id == fattura_id).order_by(Evento.quando.desc(), Evento.id.desc()).limit(200))).all()
    return [{"quando": e.quando, "utente": e.utente, "azione": e.azione, "descrizione": e.descrizione, "dettaglio": e.dettaglio} for e in righe]


# --------------------------------------------------------------------------- cambi di stato


def _segna(p: Pratica, stato: str, utente: str, motivo: str | None = None, rimandata: bool = False) -> None:
    p.stato, p.motivo, p.rimandata, p.aggiornato_da = stato, motivo, rimandata, utente


def stato_fattura(f: Fattura, stato: str, utente: str, motivo: str | None = None) -> None:
    """Cambia lo stato della fattura lasciando traccia nella storia che mostra anche la scheda Fatture."""
    if f.stato == stato:
        return
    voce = {"da": f.stato, "a": stato, "il": datetime.now().isoformat(timespec="minutes"), "utente": utente, "motivo": motivo}
    f.dati = {**(f.dati or {}), "storia_stati": [*(f.dati or {}).get("storia_stati", []), voce][-50:], "motivo_stato": motivo}
    f.stato = stato


async def cambia_stato(g: Giro, ids: list[str], azione: str, motivo: str | None) -> dict[str, Any]:
    """contesta, respingi (con motivo), riapri, riprendi (torna «firmata» con il documento già firmato). Una fattura che non si può
    cambiare non ferma le altre."""
    motivo = " ".join((motivo or "").split())
    if azione in ("contesta", "respingi") and len(motivo) < 5:
        raise NonAmmesso("Scrivi il motivo")
    fatte, escluse = [], []
    for f, quote in await g.fatture(ids):
        p = await g.pratica(f)
        stato = stato_giro(f, p)
        if not g.ambito.firma(q.contratto_id for q in quote) and not g.ambito.amministrativo:
            escluse.append(_esclusa(f, "Non sei il RUP di questo contratto"))
        elif azione in ("contesta", "respingi"):
            if stato not in (DA_ESAMINARE, IN_FIRMA, FIRMATA):
                escluse.append(_esclusa(f, f"È già {STATI[stato].lower()}" + (": la rimandano gli amministrativi" if stato == TRASMESSA else "")))
                continue
            nuovo = CONTESTATA if azione == "contesta" else RESPINTA
            _segna(p, nuovo, g.username, motivo)
            stato_fattura(f, "contestata" if nuovo == CONTESTATA else "rifiutata", g.username, motivo)
            await _annulla_documento(g, p)
            await g.evento(f.id, azione, f"{STATI[nuovo]}: {motivo}")
            fatte.append(f.id)
        elif azione == "riapri":
            if stato not in (CONTESTATA, RESPINTA):
                escluse.append(_esclusa(f, f"È {STATI[stato].lower()}: non c'è niente da riaprire"))
                continue
            _segna(p, DA_ESAMINARE, g.username)
            stato_fattura(f, "ricevuta", g.username)
            await g.evento(f.id, azione, "Riaperta: torna da esaminare")
            fatte.append(f.id)
        elif azione == "riprendi":
            doc = await g.s.get(Documento, p.documento_id) if p.documento_id else None
            if stato != DA_ESAMINARE or doc is None or not doc.firmato_sha256 or doc.annullato:
                escluse.append(_esclusa(f, "Non c'è un documento già firmato da riprendere"))
                continue
            _segna(p, FIRMATA, g.username)
            await g.evento(f.id, azione, f"Ripreso il documento già firmato «{doc.firmato_nome}»")
            fatte.append(f.id)
        else:
            raise NonAmmesso("Operazione non prevista")
    await g.s.flush()
    return {"fatte": fatte, "escluse": escluse}


def _esclusa(f: Fattura, motivo: str) -> dict[str, Any]:
    return {"id": f.id, "numero": f.numero, "fornitore": f.fornitore, "motivo": motivo}


async def _annulla_documento(g: Giro, p: Pratica) -> None:
    if p.documento_id and (doc := await g.s.get(Documento, p.documento_id)) is not None:
        doc.annullato = True
    p.documento_id = None


# --------------------------------------------------------------------------- assegnazione ai contratti


async def assegna(g: Giro, fattura_id: str, quote: list[dict[str, Any]]) -> None:
    """Sostituisce le quote. Chi non è RUP di un contratto può indicarlo lo stesso: la quota resta da confermare dal suo RUP."""
    f, attuali = await g.fattura(fattura_id)
    p = await g.pratica(f)
    if (stato := stato_giro(f, p)) in (TRASMESSA, LIQUIDATA):
        raise NonAmmesso(f"La fattura è {STATI[stato].lower()}: l'assegnazione non si cambia più")
    if f.da_confermare or f.imponibile is None:
        raise NonAmmesso("I dati della fattura vengono da un PDF e vanno prima confermati in Contabilità → Fatture")
    chieste: dict[tuple[int, str | None], Decimal] = {}
    for q in quote:
        chiave = (q["contratto_id"], q.get("ordine_id") or None)
        if chiave in chieste:
            raise NonAmmesso("Lo stesso contratto è indicato due volte")
        importo = cent(q["imponibile"]) if q.get("imponibile") is not None else (f.imponibile if len(quote) == 1 else None)
        if importo is None or (importo <= 0 and f.imponibile != 0):
            raise NonAmmesso("Indica l'imponibile di ogni quota, maggiore di zero")
        chieste[chiave] = importo
    totale = somma(chieste.values())
    if totale > f.imponibile:
        raise NonAmmesso(f"Le quote ({euro(totale)} €) superano l'imponibile della fattura ({euro(f.imponibile)} €)")
    contratti = await dati_contratti(g.sd, {c for c, _ in chieste})
    for c, ordine_id in chieste:
        if c not in contratti:
            raise NonAmmesso("Contratto non trovato")
        if ordine_id:
            o = await g.s.get(OrdineLavoro, ordine_id)
            if o is None or o.ente_id != g.ente_id or o.contratto_id != c:
                raise NonAmmesso("L'ordine di lavoro è di un altro contratto")
    presenti = {(q.contratto_id, q.ordine_id): q for q in attuali}
    for k, q in presenti.items():
        if k not in chieste:
            await g.s.delete(q)
    resto = f.iva
    for i, ((c, ordine_id), importo) in enumerate(chieste.items()):
        ultima = i == len(chieste) - 1 and totale == f.imponibile
        iva = resto if ultima else F.iva_della_quota(f, importo)  # l'ultima prende gli arrotondamenti
        resto = None if resto is None or iva is None else resto - iva
        q = presenti.get((c, ordine_id))
        if q is None:
            q = QuotaFattura(fattura_id=f.id, contratto_id=c, ordine_id=ordine_id, creato_da=g.username)
            g.s.add(q)
        q.imponibile, q.iva, q.proposta = importo, iva, not g.ambito.conferma(c)
    if chieste:
        p.senza_cig_motivo = None
    nomi = ", ".join(f"{contratti[c]['codice']}{' (da confermare)' if not g.ambito.conferma(c) else ''} {euro(v)} €" for (c, _), v in chieste.items())
    await g.evento(f.id, "contratti", f"Assegnata a: {nomi}" if chieste else "Tolta l'assegnazione ai contratti")
    await F.rivedi(g.s, g.sd, f)


async def conferma_contratti(g: Giro, ids: list[str]) -> dict[str, Any]:
    """Conferma in blocco le quote proposte da AURA, per i contratti dell'utente."""
    fatte, escluse = [], []
    contratti: dict[int, dict[str, Any]] = {}
    for f, quote in await g.fatture(ids):
        proposte = [q for q in quote if q.proposta]
        mie = [q for q in proposte if g.ambito.conferma(q.contratto_id)]
        if not quote:
            escluse.append(_esclusa(f, "Nessun contratto riconosciuto dal CIG: scegli il contratto"))
        elif proposte and not mie:
            escluse.append(_esclusa(f, "Il contratto proposto è di un altro RUP"))
        if not mie:
            continue
        contratti |= await dati_contratti(g.sd, {q.contratto_id for q in mie} - set(contratti))
        for q in mie:
            q.proposta = False
        await g.evento(f.id, "contratti", "Contratto confermato: " + ", ".join(str((contratti.get(q.contratto_id) or {}).get("codice")) for q in mie))
        await F.rivedi(g.s, g.sd, f)
        fatte.append(f.id)
    return {"fatte": fatte, "escluse": escluse}


async def senza_cig(g: Giro, fattura_id: str, motivo: str | None) -> None:
    """Motivazione per trasmettere una fattura senza contratto; vuota per toglierla."""
    f, quote = await g.fattura(fattura_id)
    motivo = " ".join((motivo or "").split()) or None
    if motivo and len(motivo) < 10:
        raise NonAmmesso("Scrivi il motivo per esteso: arriva agli amministrativi con la fattura")
    if motivo and confermata(quote):
        raise NonAmmesso("La fattura ha già un contratto confermato")
    p = await g.pratica(f)
    if stato_giro(f, p) in (TRASMESSA, LIQUIDATA):
        raise NonAmmesso("La fattura è già stata trasmessa")
    p.senza_cig_motivo, p.aggiornato_da = motivo, g.username
    await g.evento(f.id, "senza_cig", f"Fattura senza CIG: {motivo}" if motivo else "Tolta la motivazione «fattura senza CIG»")


# --------------------------------------------------------------------------- fonte delle fatture


class FonteCartella:
    """File deposti in una sottocartella dell'archivio, anche PDF. Sola lettura. Stesse funzioni dell'adattatore del collegamento."""

    tipo = "cartella"

    def __init__(self, radice: Path, max_byte: int):
        self.radice, self.max_byte = radice, max_byte

    async def elenca(self, **_filtri: Any) -> tuple[list[Any], list[str]]:
        return await asyncio.to_thread(self._elenco)

    async def leggi(self, id_: str) -> tuple[bytes, str]:
        return await asyncio.to_thread(self._leggi, id_)

    def _elenco(self) -> tuple[list[Any], list[str]]:
        if not self.radice.is_dir():
            raise NonAmmesso(f"La cartella delle fatture non c'è o non è raggiungibile: {self.radice}. Si sceglie in Archivi → Percorsi")
        uscita, avvisi = [], []
        for cartella, sotto, nomi in os.walk(self.radice, onerror=lambda e: avvisi.append(f"Cartella non leggibile: {Path(e.filename or '').name}")):
            rel = Path(cartella).relative_to(self.radice)
            sotto[:] = sorted(s for s in sotto if not s.startswith((".", "~"))) if len(rel.parts) < 4 else []
            for n in sorted(nomi):
                if not n.startswith((".", "~")) and n.lower().endswith(_ESTENSIONI):
                    uscita.append(SimpleNamespace(id=(rel / n).as_posix(), nome_file=n))
        return uscita, avvisi

    def _leggi(self, id_: str) -> tuple[bytes, str]:
        base = self.radice.resolve()
        f = (base / id_).resolve()
        if base not in f.parents or not f.is_file():
            raise NonAmmesso("File non più presente nella cartella")
        if f.stat().st_size > self.max_byte:
            raise NonAmmesso(f"File oltre {self.max_byte // 1048576} MB")
        try:
            return f.read_bytes(), f.name
        except OSError as e:
            raise NonAmmesso(f"File non leggibile: {e.strerror or 'errore di rete'}") from e


@dataclass
class Fonte:
    fonte: Any
    descrizione: str
    avviso: str | None = None  # perché non si usa il gestionale

    @property
    def tipo(self) -> str:
        return self.fonte.tipo


@asynccontextmanager
async def fonte_attiva(s: AsyncSession, ente_id: str, settings: Any, solo_cartella: bool = False) -> AsyncIterator[Fonte]:
    """Il gestionale contabile, se il collegamento è attivo; altrimenti la cartella configurata lì o in Archivi → Percorsi."""
    avviso = None
    if not solo_cartella:
        try:
            from common.contabilita.gestionale import adattatore as A
            from common.contabilita.gestionale import collegamento as CO
        except ImportError:  # area del collegamento non installata
            avviso = "Il collegamento al gestionale contabile non è disponibile"
        else:
            gestore = CO.apri(s, ente_id, settings)
            try:
                fonte = await gestore.__aenter__()
            except A.NonConfigurato as e:
                avviso = str(e)
            else:
                try:
                    if fonte.tipo == "soap":
                        yield Fonte(fonte, "gestionale contabile")
                    else:
                        yield Fonte(fonte, f"cartella {fonte.radice}", "Le fatture arrivano da una cartella: il gestionale non è ancora collegato")
                finally:
                    await gestore.__aexit__(None, None, None)
                return
    cartella = await percorsi.percorso_ente(s, ente_id, "fatture")
    yield Fonte(FonteCartella(cartella, settings.upload_max_mb * 1024 * 1024), f"cartella {cartella}", avviso)


async def preleva(g: Giro, settings: Any, *, dal: date | None = None, al: date | None = None, solo_cartella: bool = False,
                  secondi: float = SECONDI_PRELIEVO) -> dict[str, Any]:  # fmt: skip
    """Prende dalla fonte attiva i file nuovi e li registra. Salva dopo ogni file: un'interruzione non perde il lavoro fatto. `rimasti` > 0:
    ce ne sono altri, si richiama."""
    try:
        async with fonte_attiva(g.s, g.ente_id, settings, solo_cartella) as x:
            if x.tipo == "soap":
                esito = await _dal_gestionale(g, x.fonte, settings, dal, al)
            else:
                esito = await _dalla_cartella(g, x.fonte, settings, secondi)
            return {"fonte": x.tipo, "descrizione": x.descrizione, "avviso": x.avviso, **esito}
    except errori_del_gestionale() as e:
        raise ErroreFonte(str(e)) from e


async def _dalla_cartella(g: Giro, fonte: Any, settings: Any, secondi: float) -> dict[str, Any]:
    documenti, avvisi = await fonte.elenca()
    prese = {p.riferimento: p.versione for p in (await g.s.execute(select(Presa.riferimento, Presa.versione).where(
        Presa.ente_id == g.ente_id, Presa.esito != "scartata"))).all()}  # fmt: skip
    fine, file, rimasti, gia = time.monotonic() + secondi, [], 0, 0
    versioni = await asyncio.to_thread(lambda: {d.id: _versione(fonte.radice / d.id) for d in documenti})
    for i, d in enumerate(documenti):
        if versioni[d.id] and prese.get(d.id[:400]) == versioni[d.id]:
            gia += 1
            continue
        if time.monotonic() > fine:
            rimasti = sum(1 for y in documenti[i:] if not versioni[y.id] or prese.get(y.id[:400]) != versioni[y.id])
            break
        try:
            contenuto, nome = await fonte.leggi(d.id)
        except (NonAmmesso, *errori_del_gestionale()) as e:
            file.append({"file": d.id, "esito": F.SCARTATA, "messaggio": str(e)})
            continue
        esito = await _un_file(g, settings, contenuto, nome, d.id, versioni[d.id])
        if esito is None:
            gia += 1
        else:
            file += esito
    return {"file": file, "gia_presi": gia, "rimasti": rimasti, "avvisi": avvisi, "nuove": sum(x["esito"] == F.NUOVA for x in file)}


def _versione(f: Path) -> str | None:
    try:
        st = f.stat()
        return f"{st.st_size}-{int(st.st_mtime)}"
    except OSError:
        return None


async def _un_file(g: Giro, settings: Any, contenuto: bytes, nome: str, riferimento: str, versione: str | None) -> list[dict[str, Any]] | None:
    """None se questo file era già stato preso, anche con un altro nome."""
    sha = hashlib.sha256(contenuto).hexdigest()
    presa = (await g.s.scalars(select(Presa).where(Presa.ente_id == g.ente_id, Presa.sha256 == sha))).first()
    if presa is not None and presa.esito != "scartata":
        return None
    try:
        async with g.s.begin_nested():
            esiti = await F.registra(g.s, g.ente_id, contenuto, nome, "xml", g.username, sessione_dati=g.sd, archivio_dir=g.archivio_dir,
                                     massimo=max(settings.upload_max_mb, 50) * 1024 * 1024)  # fmt: skip
            buone = [e for e in esiti if e.esito != F.SCARTATA]
            ignorata = not buone and any("Sistema di Interscambio" in e.messaggio for e in esiti)
            if presa is None:
                presa = Presa(ente_id=g.ente_id, sha256=sha)
                g.s.add(presa)
            presa.fonte, presa.riferimento, presa.versione, presa.utente = "cartella", riferimento[:400], versione, g.username
            presa.esito = "registrata" if buone else "ignorata" if ignorata else "scartata"
            presa.messaggio = "; ".join(e.messaggio for e in esiti)[:2000] or None
            presa.fatture, presa.presa_il = [e.fattura_id for e in buone], datetime.now().replace(microsecond=0)
            for e in buone:
                if e.esito == F.NUOVA:
                    await g.evento(e.fattura_id, "prelevata", f"Presa dalla cartella delle fatture: {riferimento}", {"sha256": sha})
            await g.s.flush()
        await g.s.commit()
    except SQLAlchemyError as e:
        log.error("File %s non registrato: %s", nome[:80], type(e).__name__)
        return [{"file": riferimento, "esito": F.SCARTATA, "messaggio": "Errore nel salvataggio: riprova"}]
    if ignorata:
        return []
    return [await _esito_visibile(g, riferimento, e) for e in esiti]


async def _esito_visibile(g: Giro, riferimento: str, e: F.Esito) -> dict[str, Any]:
    """I dati di una fattura di un altro RUP non si mostrano a chi ha premuto il pulsante."""
    if e.fattura_id and not g.ambito.vede(e.contratti):
        return {"file": riferimento, "esito": e.esito, "messaggio": "Registrata: è di un contratto di un altro RUP", "fattura_id": None}
    return {"file": riferimento, "esito": e.esito, "messaggio": e.messaggio, "fattura_id": e.fattura_id, "numero": e.numero, "fornitore": e.fornitore}


async def _dal_gestionale(g: Giro, fonte: Any, settings: Any, dal: date | None, al: date | None) -> dict[str, Any]:
    """Confronto e registrazione dell'area del collegamento: solo le fatture dei contratti di AURA e gli aggiornamenti di quelle già
    presenti. Un errore del gestionale arriva all'utente, che può scegliere la cartella."""
    from common.contabilita.gestionale import sincronizza as SI

    dal = dal or date.today() - timedelta(days=120)
    piano = await SI.prepara(g.s, g.sd, g.ente_id, fonte, dal=dal, al=al)
    esito = await SI.applica(g.s, g.sd, g.ente_id, fonte, piano, None, g.username, archivio_dir=g.archivio_dir, massimo=max(settings.upload_max_mb, 50) * 1048576)
    non_salvate = {x["chiave"]: x["messaggio"] for x in esito["non_salvate"]}
    nuove = [v for v in piano.voci if v.esito == SI.NUOVA]
    trovate = {}
    if nuove:
        q = select(Fattura).where(Fattura.ente_id == g.ente_id, Fattura.eliminato_il.is_(None), Fattura.riferimento_esterno.in_([v.chiave[:100] for v in nuove]))
        trovate = {f.riferimento_esterno: f for f in (await g.s.scalars(q)).all()}
    quote = await quote_di(g.s, [f.id for f in trovate.values()])
    file = []
    for v in nuove:
        f = trovate.get(v.chiave[:100])
        if v.chiave in non_salvate or f is None:
            file.append({"file": v.chiave, "esito": F.SCARTATA, "messaggio": non_salvate.get(v.chiave, "Non registrata")})
            continue
        await g.evento(f.id, "prelevata", f"Presa dal gestionale contabile, identificativo {v.chiave}")
        file.append(await _esito_visibile(g, v.chiave, F.Esito(v.chiave, F.NUOVA, "Registrata", f.id, f.numero, f.fornitore, False,
                                                               [q.contratto_id for q in quote.get(f.id, [])])))  # fmt: skip
    file += [{"file": v.chiave, "esito": F.SCARTATA, "messaggio": v.messaggio} for v in piano.voci if v.esito == SI.ERRORE]
    await g.s.commit()
    senza = sum(v.esito == SI.SENZA_CONTRATTO for v in piano.voci)
    avvisi = [*piano.avvisi, *piano.errori, *([f"{senza} fatture del gestionale non hanno un CIG dei contratti di AURA: non sono state prese"] if senza else [])]
    return {"file": file, "gia_presi": sum(v.esito == SI.INVARIATA for v in piano.voci), "rimasti": 0, "avvisi": avvisi,
            "nuove": sum(x["esito"] == F.NUOVA for x in file), "aggiornate": esito["aggiornate"]}  # fmt: skip

