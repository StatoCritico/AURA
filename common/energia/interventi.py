"""Energia – interventi di efficientamento realizzati (migrazione 0150; vedi common/energia/registro.py).

Una riga per intervento: struttura come scritta dall'ufficio, sede di AURA (facoltativa: «varie sedi»), anno di entrata
in esercizio, risparmi annui stimati. I risparmi possono essere negativi: un cogeneratore consuma più gas. Il risparmio
«prevalente» è il maggiore fra termico ed elettrico, come nel foglio dell'ufficio: non è una somma di energie diverse.
Per sommarle si usano i tep.
"""

from __future__ import annotations

import re
from collections import defaultdict
from decimal import Decimal
from typing import Any

from sqlalchemy import Numeric, SmallInteger, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from common.energia.edifici import (
    PERCORSO,
    cella,
    con_padiglione,
    controlla_padiglione,
    numero_cella,
    padiglioni_di,
    riconosce,
    righe_foglio,
    unito,
)
from common.energia.importa import Importatore, RigaImportata, codice_testo
from common.energia.registro import Sezione, Tabella
from common.dati_ente.modelli import IMPORTO, BaseDati, Sede, _fk, _i, _id, _Sistema
from common.patrimonio.in_costruzione import esclusioni

TEP_TERMICO, TEP_ELETTRICO = 0.086, 0.187  # tep per MWh, fattori usati dall'ufficio (elettrico: energia primaria)
ENERGIA = Numeric(14, 2)
STATI = ("Realizzato", "In corso", "Programmato")


class Intervento(_Sistema, BaseDati):
    """Intervento di efficientamento energetico."""

    __tablename__ = "energia_interventi"

    id: Mapped[int] = _id()
    sede_id: Mapped[int | None] = _fk("sedi", "Sede", aiuto="Vuota se riguarda più sedi")
    padiglione_id: Mapped[int | None] = _fk("padiglioni", "Padiglione", aiuto="Facoltativo: se riguarda un padiglione")  # 0152
    struttura: Mapped[str] = mapped_column(String(255), info=_i("Struttura", aiuto="Come scritta dall'ufficio, anche «varie sedi»"))
    intervento: Mapped[str] = mapped_column(String(255), info=_i("Intervento"))
    descrizione: Mapped[str | None] = mapped_column(Text, info=_i("Descrizione", tipo="testo_lungo"))
    anno: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Anno di esercizio", minimo=1990, massimo=2100))
    stato: Mapped[str] = mapped_column(String(12), default="Realizzato", info=_i("Stato", tipo="scelta", opzioni=list(STATI)))
    risparmio_termico_kwh: Mapped[Decimal | None] = mapped_column(ENERGIA, info=_i(
        "Risparmio termico kWh/anno", aiuto="Negativo se l'intervento consuma più combustibile (cogeneratore)"))
    risparmio_elettrico_kwh: Mapped[Decimal | None] = mapped_column(ENERGIA, info=_i("Risparmio elettrico kWh/anno"))
    risparmio_prevalente_kwh: Mapped[Decimal | None] = mapped_column(ENERGIA, info=_i(
        "Risparmio prevalente kWh/anno", aiuto="Vuoto: il maggiore fra termico ed elettrico"))
    risparmio_idrico_mc: Mapped[Decimal | None] = mapped_column(ENERGIA, info=_i("Risparmio idrico m³/anno"))
    risparmio_euro: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Risparmio economico €/anno"))
    costo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Costo dell'intervento €"))
    documento: Mapped[str | None] = mapped_column(String(400), info=_i("Documento", **PERCORSO))


TABELLE: dict[str, Tabella] = {
    "energia_interventi": Tabella(Intervento, "interventi", "anno",
                                  lambda o: " – ".join(str(x) for x in (o.intervento, o.anno) if x)),
}  # fmt: skip


async def prepara(sessione, tabella: str, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    """Il prevalente segue termico ed elettrico finché non è scritto a mano un valore diverso."""
    await controlla_padiglione(sessione, valori, attuale)
    campi = ("risparmio_termico_kwh", "risparmio_elettrico_kwh")
    if "risparmio_prevalente_kwh" in valori and valori["risparmio_prevalente_kwh"] is not None:
        return valori
    if attuale is None or {*campi, "risparmio_prevalente_kwh"} & set(valori):
        prima = prevalente(*(getattr(attuale, c, None) for c in campi))
        scritto = getattr(attuale, "risparmio_prevalente_kwh", None)
        if scritto is None or "risparmio_prevalente_kwh" in valori or prima is not None and Decimal(scritto) == Decimal(prima):
            valori["risparmio_prevalente_kwh"] = prevalente(*unito(valori, attuale, *campi).values())
    return valori


def prevalente(termico, elettrico):
    valori = [v for v in (termico, elettrico) if v is not None]
    return max(valori) if valori else None


def tep(termico, elettrico) -> float:
    return (float(termico or 0) * TEP_TERMICO + float(elettrico or 0) * TEP_ELETTRICO) / 1000


# --------------------------------------------------------------------------- riepilogo

def somma(righe: list[Intervento]) -> dict[str, Any]:
    def di(campo: str) -> float:
        return float(sum((getattr(r, campo) or Decimal(0) for r in righe), Decimal(0)))

    termico, elettrico = di("risparmio_termico_kwh"), di("risparmio_elettrico_kwh")
    return {"numero": len(righe), "termico_kwh": termico, "elettrico_kwh": elettrico, "tep": round(tep(termico, elettrico), 1),
            "prevalente_kwh": di("risparmio_prevalente_kwh"), "idrico_mc": di("risparmio_idrico_mc"),
            "euro": di("risparmio_euro")}  # fmt: skip


async def riepilogo(sessione, dal: int | None = None, al: int | None = None) -> dict[str, Any]:
    """Interventi realizzati per anno e per sede; quelli in corso o programmati si contano a parte. Senza le sedi in
    costruzione (`in_costruzione`)."""
    es = await esclusioni(sessione)
    tutti = es.filtra((await sessione.scalars(select(Intervento).where(Intervento.valido_al.is_(None)))).all())
    righe = [r for r in tutti if r.stato == "Realizzato" and (dal is None or (r.anno or 0) >= dal) and (al is None or (r.anno or 9999) <= al)]
    per_anno, per_sede = defaultdict(list), defaultdict(list)
    for r in righe:
        per_anno[r.anno].append(r)
        per_sede[r.sede_id].append(r)
    sedi = {s.id: f"{s.codice} – {s.denominazione}" for s in (await sessione.scalars(
        select(Sede).where(Sede.id.in_([i for i in per_sede if i])))).all()} if any(per_sede) else {}  # fmt: skip
    return {
        "totale": somma(righe), "da_realizzare": sum(1 for r in tutti if r.stato != "Realizzato"),
        "anni": [{"anno": a, **somma(rr)} for a, rr in sorted(per_anno.items(), key=lambda x: x[0] or 9999)],
        "sedi": sorted(({"sede_id": i, "sede": sedi.get(i, "Più sedi o sede non indicata"), **somma(rr)}
                        for i, rr in per_sede.items()), key=lambda x: -x["tep"]),
        "in_costruzione": es.come_dict(),
        "fattori": {"termico": TEP_TERMICO, "elettrico": TEP_ELETTRICO},
    }  # fmt: skip


async def scheda_sede(sessione, sede) -> list[Sezione]:
    righe = list((await sessione.scalars(select(Intervento).where(
        Intervento.sede_id == sede.id, Intervento.valido_al.is_(None)).order_by(Intervento.anno.desc(), Intervento.id))).all())  # fmt: skip
    if not righe:
        return []
    s = somma([r for r in righe if r.stato == "Realizzato"])
    from common.energia.registro import testo

    codici = {p.id: p.codice for p in await padiglioni_di(sessione, sede.id)}
    z = Sezione("Interventi di efficientamento", "interventi", "informazione",
                    f"Realizzati: {s['numero']}, risparmio stimato {testo(round(s['termico_kwh']))} kWh termici e "
                    f"{testo(round(s['elettrico_kwh']))} kWh elettrici all'anno",
                    colonne=["Anno", "Intervento", "Stato", "Termico kWh", "Elettrico kWh", "Risparmio €"],
                    righe=[[r.anno, r.intervento, r.stato, r.risparmio_termico_kwh, r.risparmio_elettrico_kwh, r.risparmio_euro]
                           for r in righe])  # fmt: skip
    con_padiglione(z, [codici.get(r.padiglione_id) for r in righe])
    return [z]


# --------------------------------------------------------------------------- importatore

_COL = {"struttura sanitaria", "intervento efficientamento energetico", "anno di entrata in esercizio"}
_TERMICO, _ELETTRICO = "stima risparmio energetico kwh termici", "stima risparmio energetico kwh elettrici"


def _leggi(fogli) -> list[RigaImportata]:
    """Foglio degli interventi: una riga per intervento; i totali e le note in fondo non hanno il titolo e si saltano.
    La sede è quella della colonna facoltativa «Codice sede», altrimenti il nome della struttura, da abbinare."""
    uscita = []
    for nome, n, r, col in righe_foglio(fogli, _COL):
        struttura, titolo = cella(r, col, "struttura sanitaria"), cella(r, col, "intervento efficientamento energetico")
        if not struttura or not titolo:
            continue
        avvisi: list[str] = []
        note = cella(r, col, "note")
        idrico = re.search(r"risparmio idrico (?:di )?([\d.]+(?:,\d+)?)\s*m(?:³|3|c)", str(note or ""), re.I)
        anno = numero_cella(cella(r, col, "anno di entrata in esercizio"))
        valori: dict[str, Any] = {
            "struttura": str(struttura), "intervento": str(titolo)[:255], "descrizione": cella(r, col, "descrizione"),
            "anno": int(anno) if anno else None, "stato": cella(r, col, "stato"),
            "risparmio_termico_kwh": _intero(r, col, _TERMICO), "risparmio_elettrico_kwh": _intero(r, col, _ELETTRICO),
            "risparmio_prevalente_kwh": _intero(r, col, "risparmio energetico prevalente kwh"),
            "risparmio_euro": numero_cella(cella(r, col, "stima risparmio economico")),
            "risparmio_idrico_mc": numero_cella(idrico[1]) if idrico else None, "note": note,
        }  # fmt: skip
        if all(valori[k] is None for k in ("risparmio_termico_kwh", "risparmio_elettrico_kwh", "risparmio_euro")):
            avvisi.append("Nessun risparmio leggibile: se nel file ci sono formule, aprilo in Excel e salvalo")
        codice = codice_testo(cella(r, col, "codice sede"))
        valori["padiglione_codice"] = codice_testo(cella(r, col, "padiglione"))
        if codice:
            valori["sede_codice"] = codice
        elif re.match(r"(varie|più|diverse) sedi", str(struttura), re.I):
            avvisi.append("Riguarda più sedi: importata senza sede")
        else:
            valori["sede_codice"] = str(struttura)
        uscita.append(RigaImportata("energia_interventi", valori, ("struttura", "intervento", "anno"), f"{nome} riga {n}", avvisi))
    return uscita


def _intero(r, col, nome: str):
    v = numero_cella(cella(r, col, nome))
    return None if v is None else round(v, 2)


IMPORTATORI = [Importatore("interventi", "Interventi di efficientamento", "interventi", riconosce(_COL, 10), _leggi)]
