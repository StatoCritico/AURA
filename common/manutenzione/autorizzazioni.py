"""Titoli di AUA e scarichi (funzione 1): ogni autorizzazione rilasciata o chiesta a un ente per una sede.

Emissioni, scarichi e pozzi (emissioni.py, scarichi.py) puntano qui; un solo permesso, la scheda Autorizzazioni, per tutti,
perché uno scarico può stare dentro l'AUA."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import Date, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from common.manutenzione.base import MATERIE, InSede, RegolaViolata, Tabella, aggiungi_mesi, data, unito
from common.nocobase.modelli import BaseNocobase, _i, _id, _Sistema

MATERIE_TITOLI = ("aua", "scarichi")
STATI = ("da presentare", "presentata", "in integrazione", "rilasciata", "in rinnovo", "diniego", "cessata", "non dovuta")


class Autorizzazione(_Sistema, InSede, BaseNocobase):
    __tablename__ = "mt_autorizzazioni"

    id: Mapped[int] = _id()
    materia: Mapped[str] = mapped_column(String(20), info=_i(
        "Materia", tipo="scelta", opzioni=list(MATERIE_TITOLI), aiuto="; ".join(f"{k} = {MATERIE[k]}" for k in MATERIE_TITOLI)))
    tipo: Mapped[str] = mapped_column(String(100), info=_i("Tipo", aiuto="Es. AUA, adesione ad autorizzazione generale, concessione"))
    oggetto: Mapped[str | None] = mapped_column(String(255), info=_i("Oggetto"))
    ente: Mapped[str | None] = mapped_column(String(100), info=_i("Ente competente", aiuto="Es. Arpae, Comune, INAIL, Regione"))
    stato: Mapped[str] = mapped_column(String(20), default="da presentare", info=_i("Stato", tipo="scelta", opzioni=list(STATI)))
    data_presentazione: Mapped[date | None] = mapped_column(Date, info=_i("Presentata il"))
    protocollo: Mapped[str | None] = mapped_column(String(100), info=_i("Protocollo della domanda"))
    atto: Mapped[str | None] = mapped_column(String(100), info=_i("Atto", aiuto="Numero dell'autorizzazione"))
    data_rilascio: Mapped[date | None] = mapped_column(Date, info=_i("Rilasciata il"))
    durata_mesi: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Durata (mesi)", aiuto="Es. 180 per l'AUA (15 anni)"))
    scadenza: Mapped[date | None] = mapped_column(Date, info=_i(
        "Scadenza", aiuto="Se manca: rilascio + durata; si può correggere"))
    anticipo_mesi: Mapped[int | None] = mapped_column(SmallInteger, info=_i(
        "Rinnovo: anticipo (mesi)", aiuto="Mesi prima della scadenza entro cui chiedere il rinnovo (6 per l'AUA)"))
    termine_rinnovo: Mapped[date | None] = mapped_column(Date, info=_i(
        "Chiedere il rinnovo entro", sola_lettura=True, aiuto="Scadenza meno l'anticipo; senza anticipo è la scadenza"))
    titolare: Mapped[str | None] = mapped_column(String(100), info=_i("Titolare", aiuto="Se diverso dall'ente (es. gestore del calore)"))
    referente: Mapped[str | None] = mapped_column(String(100), info=_i("Referente"))


async def prepara(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    u = unito(valori, attuale, "data_presentazione", "data_rilascio", "durata_mesi", "scadenza", "anticipo_mesi")
    rilascio, scad = data(u["data_rilascio"]), data(u["scadenza"])
    if valori.get("scadenza") is None and {"data_rilascio", "durata_mesi"} & set(valori) and rilascio and u["durata_mesi"]:
        scad = valori["scadenza"] = aggiungi_mesi(rilascio, int(u["durata_mesi"]))
    if rilascio and scad and scad < rilascio:
        raise RegolaViolata("La scadenza è prima della data di rilascio")
    valori["termine_rinnovo"] = aggiungi_mesi(scad, -int(u["anticipo_mesi"] or 0)) if scad else None
    return valori


def etichetta(o: Autorizzazione) -> str:
    return " – ".join(x for x in (o.tipo, o.atto, o.oggetto) if x)[:120]


TABELLE = [Tabella("mt_autorizzazioni", Autorizzazione, "manutenzione.autorizzazioni", "aua", "Autorizzazioni e pratiche",
                   etichetta, ordine="termine_rinnovo", scadenza="termine_rinnovo", prepara=prepara)]  # fmt: skip
