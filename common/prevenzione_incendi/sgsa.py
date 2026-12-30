"""Riepiloghi del SGSA, delle risorse e delle scadenze di legge (23/12/2026), dalle tabelle di
common/prevenzione_incendi/strategia.py. Funzioni pure sulle righe; le letture stanno in fondo.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.prevenzione_incendi import strategia as S


def _n(v) -> float:
    return float(v or 0)


def _somma(righe: Iterable, campo: str) -> float:
    return round(sum(_n(getattr(r, campo)) for r in righe), 2)


# --------------------------------------------------------------------------- squadre e piani di emergenza


def composizione_incoerente(r) -> list[str]:
    """I turni in cui tecnici e sanitari non fanno il totale della squadra. Un turno senza numeri non si controlla."""
    if r.addetti_squadra is None:
        return []
    errori = []
    for nome, tecnici, sanitari in (("giorno", r.tecnici_giorno, r.sanitari_giorno), ("notte", r.tecnici_notte, r.sanitari_notte)):
        if (tecnici, sanitari) != (None, None) and (somma := (tecnici or 0) + (sanitari or 0)) != r.addetti_squadra:
            errori.append(f"di {nome} {somma} invece di {r.addetti_squadra}")
    return errori


def riepilogo_squadre(righe: Sequence) -> dict[str, Any]:
    def gruppo(sotto: list) -> dict[str, int]:
        return {"strutture": len(sotto), "squadra": sum(r.addetti_squadra or 0 for r in sotto),
                "compartimento": sum(r.addetti_compartimento or 0 for r in sotto)}  # fmt: skip

    return {
        "ospedali": gruppo([r for r in righe if r.ospedale]),
        "altre": gruppo([r for r in righe if not r.ospedale]),
        "totale": gruppo(list(righe)),
        "senza_numero": sum(r.addetti_squadra is None for r in righe),
        "incoerenti": [{"id": r.id, "denominazione": r.denominazione, "errori": e} for r in righe if (e := composizione_incoerente(r))],
    }  # fmt: skip


def controllo_piani(squadre: Sequence, piani: Sequence, nomi: dict[int, str]) -> dict[str, Any]:
    """Sedi soggette a SGSA (quelle di pi_sgsa) senza piano di emergenza e il piano più recente delle altre. Niente revisioni
    a tempo (decisione dell'utente, 30/12/2026): i piani li gestisce un altro servizio, e se valgono ancora si controlla quando
    si rivede il documento di strategia; l'esito sta nella nota del piano."""
    ultimi: dict[int, Any] = {}
    for p in sorted(piani, key=lambda p: (p.data or date.min, p.id)):
        ultimi[p.sede_id] = p
    sedi = dict.fromkeys(r.sede_id for r in squadre)
    return {
        "sedi": len(sedi),
        "senza_piano": [{"sede_id": i, "sede": nomi.get(i, str(i))} for i in sedi if i not in ultimi],
        "piani": [
            {"id": p.id, "sede_id": p.sede_id, "sede": nomi.get(p.sede_id, str(p.sede_id)), "revisione": p.revisione,
             "data": p.data.isoformat() if p.data else None, "atto": p.atto, "note": p.note}
            for p in sorted(ultimi.values(), key=lambda p: nomi.get(p.sede_id, ""))
        ],
    }  # fmt: skip


# --------------------------------------------------------------------------- formazione, spese, finanziamenti


def totali_formazione(righe: Sequence, anno: int | None = None) -> dict[str, Any]:
    scelte = [r for r in righe if anno is None or r.anno == anno]

    def gruppo(sotto: list) -> dict[str, float]:
        return {"edizioni_previste": sum(r.edizioni_previste or 0 for r in sotto),
                "edizioni_svolte": sum(r.edizioni_svolte or 0 for r in sotto),
                "costo_previsto": _somma(sotto, "costo_previsto"), "costo_sostenuto": _somma(sotto, "costo_sostenuto")}  # fmt: skip

    return {"anno": anno, "anni": sorted({r.anno for r in righe}, reverse=True), "totale": gruppo(scelte),
            "tipi": [{"tipo": t, **gruppo(sotto)} for t in S.TIPI_CORSO if (sotto := [r for r in scelte if r.tipo == t])]}  # fmt: skip


def spese_per_anno(spese: Sequence, formazione: Sequence) -> list[dict[str, Any]]:
    """Per anno, dal più recente: spese del SGSA e, a parte, quelle della formazione (lette da pi_formazione)."""
    uscita = []
    for anno in sorted({r.anno for r in (*spese, *formazione)}, reverse=True):
        s, f = [r for r in spese if r.anno == anno], [r for r in formazione if r.anno == anno]
        v = {"anno": anno, "previsto": _somma(s, "previsto"), "sostenuto": _somma(s, "sostenuto"),
             "formazione_prevista": _somma(f, "costo_previsto"), "formazione_sostenuta": _somma(f, "costo_sostenuto")}  # fmt: skip
        v["totale_previsto"] = round(v["previsto"] + v["formazione_prevista"], 2)
        v["totale_sostenuto"] = round(v["sostenuto"] + v["formazione_sostenuta"], 2)
        uscita.append(v)
    return uscita


def impegni(finanziamenti: Sequence, interventi: Sequence) -> dict[str, Any]:
    """Impegnato di ogni finanziamento: somma degli interventi collegati, senza quelli con il costo già compreso in
    un'altra struttura. `senza_importo`: interventi collegati che non hanno ancora una stima."""
    righe = []
    for f in finanziamenti:
        collegati = [i for i in interventi if i.finanziamento_id == f.id and not i.compreso_altrove]
        impegnato = _somma(collegati, "importo")
        importo = None if f.importo is None else round(float(f.importo), 2)
        righe.append({"id": f.id, "nome": f.nome, "codice": f.codice, "anno": f.anno, "stato": f.stato, "importo": importo,
                      "interventi": len(collegati), "senza_importo": sum(i.importo is None for i in collegati),
                      "impegnato": impegnato, "residuo": None if importo is None else round(importo - impegnato, 2)})  # fmt: skip
    return {"finanziamenti": righe, "importo": round(sum(_n(r["importo"]) for r in righe), 2),
            "impegnato": round(sum(r["impegnato"] for r in righe), 2)}  # fmt: skip


# --------------------------------------------------------------------------- scadenze


def prossime_scadenze_legge(righe: Sequence, oggi: date, entro: date | None = None) -> list[dict[str, Any]]:
    """Scadenze di legge da oggi in avanti (fino a [entro]), con i giorni che mancano."""
    return [{"id": r.id, "tipologia": r.tipologia, "percorso": r.percorso, "step": r.step, "requisito": r.requisito,
             "percentuale": r.percentuale, "scadenza": r.scadenza.isoformat(), "norma": r.norma,
             "da_verificare": bool(r.da_verificare), "giorni": (r.scadenza - oggi).days}
            for r in sorted(righe, key=lambda r: (r.scadenza, r.tipologia, r.step))
            if r.scadenza >= oggi and (entro is None or r.scadenza <= entro)]  # fmt: skip


async def valide(sessione: AsyncSession, modello) -> list:
    return list((await sessione.scalars(select(modello).where(modello.valido_al.is_(None)).order_by(modello.id))).all())


async def nomi_sedi(sessione: AsyncSession, ids: Iterable[int]) -> dict[int, str]:
    from common.dati_ente.modelli import Sede

    q = select(Sede.id, Sede.codice, Sede.denominazione).where(Sede.id.in_(set(ids)))
    return {i: f"{c} – {d}" for i, c, d in (await sessione.execute(q)).all()}


async def scadenze_strutture(sessione: AsyncSession, entro_giorni: int, oggi: date) -> list[dict[str, Any]]:
    """Rinnovi di SCIA e CPI scritti nelle strutture, scaduti o entro [entro_giorni]. Restano fuori quelli che la
    stessa sede ha già, con la stessa data, fra le attività soggette."""
    from common.prevenzione_incendi.modelli import SedeAttivitaPI

    q = (select(S.Struttura).where(S.Struttura.valido_al.is_(None), S.Struttura.prossima_scadenza.is_not(None),
                                   S.Struttura.prossima_scadenza <= oggi + timedelta(days=entro_giorni))
         .order_by(S.Struttura.prossima_scadenza, S.Struttura.id))  # fmt: skip
    strutture = (await sessione.scalars(q)).all()
    if not strutture:
        return []
    q = select(SedeAttivitaPI.sede_id, SedeAttivitaPI.prossimo_rinnovo).where(
        SedeAttivitaPI.valido_al.is_(None), SedeAttivitaPI.stato != "cessata",
        SedeAttivitaPI.sede_id.in_({s.sede_id for s in strutture}))  # fmt: skip
    gia = {tuple(r) for r in (await sessione.execute(q)).all()}
    return [{"id": s.id, "sede_id": s.sede_id, "struttura": s.denominazione, "scadenza": s.prossima_scadenza.isoformat(),
             "giorni": (s.prossima_scadenza - oggi).days}
            for s in strutture if (s.sede_id, s.prossima_scadenza) not in gia]  # fmt: skip


async def strutture_da_adeguare(sessione: AsyncSession) -> bool:
    """C'è almeno una struttura con l'adeguamento da finire: solo allora le scadenze di legge da sole fanno
    partire l'e-mail del lunedì."""
    q = select(S.Struttura.id).where(S.Struttura.valido_al.is_(None), S.Struttura.stato.not_in(("Adeguata", "Non soggetta")))
    return (await sessione.scalar(q.limit(1))) is not None
