"""Amministrazione → Registro IA (S2, progettazione/mikeoss_registro.md): le attività svolte con l'IA
nell'ente, SOLO per l'amministratore (ruolo ADMIN, gruppo Admin). Idea presa da MikeOSS (modulo
audit e lib/auditExport.ts: filtri, pagine da 50, esportazione CSV con le formule neutralizzate).

- `GET  /api/v1/registro-ia`: elenco dal più recente, 50 righe per pagina, con i filtri (utente,
  funzione, destinazione, esito, oggetto, oggetto_id, periodo `dal`/`al` in AAAA-MM-GG, predefinito
  gli ultimi 30 giorni); ogni riga collegata al controllo delle uscite porta esito, categorie e
  motivo della riga di `riservatezza_uscite` (una sola vista, nessun doppione);
- `GET  /api/v1/registro-ia/esporta`: le stesse righe in CSV con «;» (al massimo 10.000);
- `GET  /api/v1/registro-ia/riepilogo`: conteggi per funzione, utente, destinazione ed esito nel
  periodo, caratteri inviati e ricevuti;
- `GET/PUT /api/v1/registro-ia/conservazione`: giorni di conservazione dell'ente (predefiniti 90,
  0 = non cancellare mai, con avviso), con la riga nel registro attività (audit).

Il registro contiene solo metadati: mai il contenuto dei testi né dati personali dei documenti.
"""

from __future__ import annotations

import csv
import io
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Literal

from flask import Blueprint
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select

from deps import amministratore_ente, audit, db, ente_id, utente
from web import allegato, corpo, parametri
from common import registro_ia as RI
from common.models import RegistroIa, RegistroIaEnte
from common.riservatezza.modelli import UscitaRegistrata

bp = Blueprint("registro_ia", __name__, url_prefix="/api/v1/registro-ia")

PER_PAGINA = 50
MAX_PAGINA = 100_000  # come MikeOSS: una pagina enorme non deve diventare un errore del database
MAX_ESPORTAZIONE = 10_000
GIORNI_PREDEFINITI = 30


class Filtri(BaseModel):
    utente: str | None = Field(None, max_length=255)
    funzione: str | None = Field(None, max_length=40)
    destinazione: Literal["interno", "esterno"] | None = None
    esito: Literal["riuscito", "errore", "rifiutato", "in_attesa", "segnalato"] | None = None
    oggetto: str | None = Field(None, max_length=40)
    oggetto_id: str | None = Field(None, max_length=64)
    dal: date | None = None
    al: date | None = None
    pagina: int = Field(1, ge=1)

    @model_validator(mode="after")
    def _periodo(self):
        if self.dal and self.al and self.dal > self.al:
            raise ValueError("Periodo non valido: «dal» è dopo «al»")
        self.pagina = min(self.pagina, MAX_PAGINA)
        return self

    def periodo(self) -> tuple[datetime, datetime]:
        al = self.al or date.today()
        dal = self.dal or (al - timedelta(days=GIORNI_PREDEFINITI - 1))
        return datetime.combine(dal, datetime.min.time()), datetime.combine(al + timedelta(days=1), datetime.min.time())


class ConservazioneIn(BaseModel):
    giorni: int | None = Field(None, ge=0, le=RI.CONSERVAZIONE_MASSIMA)  # None: predefiniti; 0: mai


def _condizioni(f: Filtri, con_periodo: bool = True) -> list:
    condizioni = [RegistroIa.ente_id == ente_id()]
    if con_periodo:
        dal, al = f.periodo()
        condizioni += [RegistroIa.creato_il >= dal, RegistroIa.creato_il < al]
    for colonna, valore in ((RegistroIa.utente, f.utente), (RegistroIa.funzione, f.funzione),
                            (RegistroIa.destinazione, f.destinazione), (RegistroIa.esito, f.esito),
                            (RegistroIa.oggetto, f.oggetto), (RegistroIa.oggetto_id, f.oggetto_id)):  # fmt: skip
        if valore:
            condizioni.append(colonna == valore.strip())
    return condizioni


async def _uscite(righe: list[RegistroIa]) -> dict[int, UscitaRegistrata]:
    ids = {r.uscita_id for r in righe if r.uscita_id}
    if not ids:
        return {}
    trovate = await db().scalars(select(UscitaRegistrata).where(UscitaRegistrata.id.in_(ids),
                                                                UscitaRegistrata.ente_id == ente_id()))  # fmt: skip
    return {u.id: u for u in trovate}


def _vista(r: RegistroIa, u: UscitaRegistrata | None) -> dict:
    return {
        "id": r.id, "data": r.creato_il.isoformat(timespec="seconds") if r.creato_il else None, "utente": r.utente,
        "funzione": r.funzione, "funzione_etichetta": RI.FUNZIONI.get(r.funzione, r.funzione), "compito": r.compito,
        "oggetto": r.oggetto, "oggetto_id": r.oggetto_id, "modello": r.modello, "provider": r.provider,
        "destinazione": r.destinazione, "livello": r.livello, "pseudonimizzato": bool(r.pseudonimizzato),
        "caratteri_inviati": r.caratteri_inviati or 0, "caratteri_ricevuti": r.caratteri_ricevuti or 0,
        "durata_ms": r.durata_ms or 0, "esito": r.esito, "segnalazioni": r.segnalazioni or {},
        "uscita": None if u is None else {"id": u.id, "esito": u.esito, "modalita": u.modalita,
                                          "categorie": u.categorie or [], "motivo": u.motivo},
    }  # fmt: skip


@bp.get("")
@amministratore_ente
async def elenco():
    f = parametri(Filtri)
    condizioni = _condizioni(f)
    totale = await db().scalar(select(func.count(RegistroIa.id)).where(*condizioni)) or 0
    righe = list((await db().scalars(select(RegistroIa).where(*condizioni)
                                     .order_by(RegistroIa.creato_il.desc(), RegistroIa.id.desc())
                                     .offset((f.pagina - 1) * PER_PAGINA).limit(PER_PAGINA))).all())  # fmt: skip
    uscite = await _uscite(righe)
    dal, al = f.periodo()
    return {
        "righe": [_vista(r, uscite.get(r.uscita_id)) for r in righe],
        "totale": totale, "pagina": f.pagina, "per_pagina": PER_PAGINA,
        "pagine": max(1, -(-totale // PER_PAGINA)),
        "dal": dal.date().isoformat(), "al": (al - timedelta(days=1)).date().isoformat(),
        "funzioni": RI.FUNZIONI, "esiti": RI.DESCRIZIONE_ESITI, "destinazioni": list(RI.DESTINAZIONI),
    }  # fmt: skip


def _cella(valore) -> str:
    """Testo di una cella del CSV: le formule (= + - @ all'inizio) diventano testo, come in MikeOSS."""
    s = "" if valore is None else str(valore)
    return f"'{s}" if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


@bp.get("/esporta")
@amministratore_ente
async def esporta():
    f = parametri(Filtri)
    righe = list((await db().scalars(select(RegistroIa).where(*_condizioni(f))
                                     .order_by(RegistroIa.creato_il.desc(), RegistroIa.id.desc())
                                     .limit(MAX_ESPORTAZIONE))).all())  # fmt: skip
    uscite = await _uscite(righe)
    intestazioni = ["Data e ora", "Utente", "Funzione", "Compito", "Oggetto", "Id oggetto", "Modello", "Provider",
                    "Destinazione", "Livello", "Pseudonimizzato", "Caratteri inviati", "Caratteri ricevuti",
                    "Durata (ms)", "Esito", "Controllo delle uscite", "Motivo del controllo", "Segnalazioni"]  # fmt: skip
    uscita = io.StringIO()
    w = csv.writer(uscita, delimiter=";", lineterminator="\r\n")
    w.writerow(intestazioni)
    for r in righe:
        u = uscite.get(r.uscita_id)
        segnalazioni = ", ".join(f"{k}={v}" for k, v in (r.segnalazioni or {}).items())
        w.writerow([_cella(x) for x in (
            r.creato_il.strftime("%d/%m/%Y %H:%M:%S") if r.creato_il else "", r.utente, RI.FUNZIONI.get(r.funzione, r.funzione),
            r.compito, r.oggetto, r.oggetto_id, r.modello, r.provider, r.destinazione, r.livello,
            "sì" if r.pseudonimizzato else "no", r.caratteri_inviati or 0, r.caratteri_ricevuti or 0, r.durata_ms or 0,
            RI.DESCRIZIONE_ESITI.get(r.esito, r.esito), u.esito if u else "", u.motivo if u else "", segnalazioni,
        )])  # fmt: skip
    nome = f"registro-ia-{date.today().isoformat()}.csv"
    return allegato(("﻿" + uscita.getvalue()).encode("utf-8"), "text/csv; charset=utf-8", nome)


@bp.get("/riepilogo")
@amministratore_ente
async def riepilogo():
    """Conteggi nel periodo (con gli stessi filtri dell'elenco, pagina esclusa)."""
    f = parametri(Filtri)
    q = select(RegistroIa.funzione, RegistroIa.utente, RegistroIa.destinazione, RegistroIa.esito,
               func.count(RegistroIa.id), func.sum(RegistroIa.caratteri_inviati),
               func.sum(RegistroIa.caratteri_ricevuti)).where(*_condizioni(f)).group_by(
        RegistroIa.funzione, RegistroIa.utente, RegistroIa.destinazione, RegistroIa.esito)  # fmt: skip
    per_funzione, per_utente, per_destinazione, per_esito = Counter(), Counter(), Counter(), Counter()
    totale = inviati = ricevuti = 0
    for funzione, utente_, destinazione, esito, n, ci, cr in (await db().execute(q)).all():
        per_funzione[funzione] += n
        per_utente[utente_ or "(automatico)"] += n
        per_destinazione[destinazione or "(non indicata)"] += n
        per_esito[esito] += n
        totale += n
        inviati += int(ci or 0)
        ricevuti += int(cr or 0)
    dal, al = f.periodo()

    def elenco_(c: Counter, etichette: dict | None = None) -> list[dict]:
        return [{"chiave": k, "etichetta": (etichette or {}).get(k, k), "conteggio": n} for k, n in c.most_common()]

    return {
        "dal": dal.date().isoformat(), "al": (al - timedelta(days=1)).date().isoformat(), "totale": totale,
        "caratteri_inviati": inviati, "caratteri_ricevuti": ricevuti,
        "per_funzione": elenco_(per_funzione, RI.FUNZIONI), "per_utente": elenco_(per_utente),
        "per_destinazione": elenco_(per_destinazione), "per_esito": elenco_(per_esito, RI.DESCRIZIONE_ESITI),
    }  # fmt: skip


async def _conservazione() -> dict:
    riga = await db().get(RegistroIaEnte, ente_id())
    scelti = riga.conservazione_giorni if riga is not None else None
    giorni = RI.CONSERVAZIONE_PREDEFINITA if scelti is None else scelti
    return {
        "giorni": giorni, "predefiniti": RI.CONSERVAZIONE_PREDEFINITA, "scelti_dall_ente": scelti is not None,
        "massimo": RI.CONSERVAZIONE_MASSIMA, "modificata_da": riga.modificata_da if riga else None,
        "avviso": _avviso_conservazione(giorni),
    }  # fmt: skip


def _avviso_conservazione(giorni: int) -> str | None:
    if giorni == 0:
        return ("Con 0 giorni il registro non si cancella mai e cresce senza limite: va motivato (es. "
                "richiesta del DPO) e ricontrollato.")
    if giorni < RI.CONSERVAZIONE_PREDEFINITA:
        return ("Meno di sei mesi: per i sistemi di IA ad alto rischio l'AI Act (regolamento UE 2024/1689, "
                "art. 26, par. 6) chiede di conservare i log almeno sei mesi. Va motivato (es. con il DPO).")
    return None


@bp.get("/conservazione")
@amministratore_ente
async def conservazione():
    return await _conservazione()


@bp.put("/conservazione")
@amministratore_ente
async def cambia_conservazione():
    dati = corpo(ConservazioneIn)
    sessione = db()
    riga = await sessione.get(RegistroIaEnte, ente_id())
    prima = riga.conservazione_giorni if riga else None
    if riga is None:
        riga = RegistroIaEnte(ente_id=ente_id())
        sessione.add(riga)
    riga.conservazione_giorni = dati.giorni
    riga.modificata_da = utente().username
    audit(sessione, utente(), "registro_ia", ente_id(), "CONSERVAZIONE", {"prima": prima, "dopo": dati.giorni})
    await sessione.commit()
    return await _conservazione()
