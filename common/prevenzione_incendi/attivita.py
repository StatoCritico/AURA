"""Regole delle attività soggette di una sede e del loro storico delle pratiche (21/12/2026).

- Una sede può avere N attività soggette, ciascuna di un tipo (numero dell'Allegato I) diverso: due righe valide
  e non cessate con lo stesso numero nella stessa sede sono rifiutate.
- `numero` si ricava dal codice della sottoclasse (es. 68.3.B → 68).
- `prossimo_rinnovo` si calcola dall'ultimo rinnovo o dalla SCIA/CPI + 5 anni (10 per le attività 6, 7, 8, 64,
  71, 72, 77: art. 5 D.P.R. 151/2011), se chi scrive non lo indica.
- Una pratica nuova aggiorna l'attività: SCIA, DIA, CPI → tipo di permesso, riferimenti, data; Rinnovo periodico →
  ultimo rinnovo; Cessazione → stato «cessata». La pratica ricorda la sottoclasse e la categoria dell'attività
  di quel momento.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.prevenzione_incendi import calcoli as C
from common.prevenzione_incendi.modelli import TIPI_PERMESSO, AttivitaPI, PraticaPI, SedeAttivitaPI


class RegolaViolata(ValueError):
    """Valore rifiutato da una regola della prevenzione incendi (messaggio per l'utente)."""


async def _attivita(sessione: AsyncSession, attivita_id) -> AttivitaPI | None:
    return await sessione.get(AttivitaPI, int(attivita_id)) if attivita_id not in (None, "") else None


async def prepara_attivita_sede(sessione: AsyncSession, valori: dict[str, Any], attuale: SedeAttivitaPI | None = None) -> dict[str, Any]:
    """Completa e controlla i valori di una riga di sedi_attivita_pi prima di salvarla."""
    unito = {c: getattr(attuale, c) for c in ("sede_id", "attivita_id", "stato", "data_scia", "data_rinnovo",
                                              "prossimo_rinnovo")} if attuale is not None else {}  # fmt: skip
    unito.update(valori)
    a = await _attivita(sessione, unito.get("attivita_id"))
    if a is not None:
        valori["numero"] = a.numero
    numero = valori.get("numero", getattr(attuale, "numero", None))
    if unito.get("sede_id") and numero and unito.get("stato") != "cessata":
        q = select(SedeAttivitaPI).where(SedeAttivitaPI.sede_id == int(unito["sede_id"]), SedeAttivitaPI.numero == numero,
                                         SedeAttivitaPI.valido_al.is_(None), SedeAttivitaPI.stato != "cessata")  # fmt: skip
        if attuale is not None:
            q = q.where(SedeAttivitaPI.id != attuale.id)
        if (await sessione.scalars(q.limit(1))).first() is not None:
            raise RegolaViolata(f"La sede ha già un'attività n. {numero} attiva: ogni attività soggetta della sede è di un "
                                "tipo diverso (correggi quella esistente o segnala cessata la vecchia)")  # fmt: skip
    if "prossimo_rinnovo" not in valori and ({"data_scia", "data_rinnovo", "attivita_id"} & set(valori)):
        anni = a.rinnovo_anni if a is not None and a.rinnovo_anni else C.anni_rinnovo(numero)
        valori["prossimo_rinnovo"] = C.prossimo_rinnovo(data_scia=_data(unito.get("data_scia")),
                                                        data_rinnovo=_data(unito.get("data_rinnovo")), anni=anni)  # fmt: skip
    return valori


def _data(v) -> date | None:
    if v in (None, ""):
        return None
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


async def prepara_pratica(sessione: AsyncSession, valori: dict[str, Any]) -> dict[str, Any]:
    """Pratica nuova: sottoclasse e categoria di allora, se non indicate."""
    sa = await sessione.get(SedeAttivitaPI, int(valori["sede_attivita_id"])) if valori.get("sede_attivita_id") else None
    if sa is None:
        raise RegolaViolata("La pratica deve riferirsi a un'attività soggetta della sede")
    a = await _attivita(sessione, sa.attivita_id)
    if a is not None:
        valori.setdefault("codice_attivita", a.codice)
        valori.setdefault("categoria", a.categoria)
    return valori


async def dopo_pratica(sessione: AsyncSession, valori: dict[str, Any]) -> None:
    """Aggiorna l'attività della sede con la pratica appena registrata (solo se è la più recente)."""
    sa = await sessione.get(SedeAttivitaPI, int(valori["sede_attivita_id"]))
    data = _data(valori.get("data"))
    tipo = valori.get("tipo")
    if sa is None or data is None or not tipo:
        return
    if tipo in TIPI_PERMESSO and (sa.data_scia is None or data >= sa.data_scia):
        sa.tipo_permesso, sa.data_scia = tipo, data
        sa.riferimenti = valori.get("riferimenti") or sa.riferimenti
    elif tipo == "Rinnovo periodico" and (sa.data_rinnovo is None or data >= sa.data_rinnovo):
        sa.data_rinnovo = data
        sa.riferimenti = valori.get("riferimenti") or sa.riferimenti
    elif tipo == "Cessazione":
        sa.stato = "cessata"
    a = await _attivita(sessione, sa.attivita_id)
    anni = a.rinnovo_anni if a is not None and a.rinnovo_anni else C.anni_rinnovo(sa.numero)
    sa.prossimo_rinnovo = C.prossimo_rinnovo(data_scia=sa.data_scia, data_rinnovo=sa.data_rinnovo, anni=anni)


async def scadenze(sessione: AsyncSession, entro_giorni: int | None = 365, oggi: date | None = None) -> list[dict[str, Any]]:
    """Attività valide e non cessate con il prossimo rinnovo entro [entro_giorni] (None: tutte), anche
    già scadute, in ordine di scadenza; `giorni` < 0 = scaduta."""
    from common.nocobase.modelli import Comune, Sede

    oggi = oggi or date.today()
    q = (select(SedeAttivitaPI, AttivitaPI, Sede, Comune)
         .join(AttivitaPI, AttivitaPI.id == SedeAttivitaPI.attivita_id)
         .join(Sede, Sede.id == SedeAttivitaPI.sede_id)
         .outerjoin(Comune, Comune.id == Sede.comune_id)
         .where(SedeAttivitaPI.valido_al.is_(None), SedeAttivitaPI.stato != "cessata",
                SedeAttivitaPI.prossimo_rinnovo.is_not(None))
         .order_by(SedeAttivitaPI.prossimo_rinnovo))  # fmt: skip
    if entro_giorni is not None:
        q = q.where(SedeAttivitaPI.prossimo_rinnovo <= oggi + timedelta(days=entro_giorni))
    uscita = []
    for sa, a, s, c in (await sessione.execute(q)).all():
        uscita.append({
            "id": sa.id, "sede_id": s.id, "sede": f"{s.codice} – {s.denominazione}", "codice": a.codice,
            "attivita": a.descrizione[:160], "descrizione": sa.descrizione, "tipo_permesso": sa.tipo_permesso,
            "riferimenti": sa.riferimenti, "num_pos": getattr(s, "num_pos", None),
            "comando": C.comando_vvf(c.provincia if c else None),
            "prossimo_rinnovo": sa.prossimo_rinnovo.isoformat(), "giorni": (sa.prossimo_rinnovo - oggi).days,
        })  # fmt: skip
    return uscita


_ = PraticaPI
