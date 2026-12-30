"""Regole delle attività soggette di una sede e del loro storico delle pratiche (21/12/2026).

- Una sede può avere più attività con lo stesso numero dell'Allegato I (scelta dell'ufficio, 24/12/2026): una sola per
  tutta la sede, oppure una per impianto o padiglione. In questo caso devono distinguersi per padiglione o descrizione:
  due righe valide e non cessate uguali sono rifiutate.
- `numero` si ricava dal codice della sottoclasse (es. 68.3.B → 68).
- `prossimo_rinnovo` si calcola con calcoli.prossimo_rinnovo (5 anni, 10 per le attività 6, 7, 8, 64, 71, 72, 77:
  art. 5 D.P.R. 151/2011), se chi scrive non lo indica.
- Una pratica corretta o eliminata: l'attività si ricalcola dalle pratiche rimaste ([ricalcola_da_pratiche]).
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
    unito = {c: getattr(attuale, c) for c in ("sede_id", "padiglione_id", "descrizione", "attivita_id", "stato",
                                              "data_scia", "data_rinnovo", "prossimo_rinnovo")} if attuale is not None else {}  # fmt: skip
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
        mia = distinzione(unito.get("padiglione_id"), unito.get("descrizione"))
        if any(distinzione(x.padiglione_id, x.descrizione) == mia for x in await sessione.scalars(q)):
            raise RegolaViolata(f"La sede ha già un'attività n. {numero} attiva uguale a questa. Se è un altro impianto indica il "
                                "padiglione o una descrizione diversa; altrimenti correggi quella esistente")  # fmt: skip
    if "prossimo_rinnovo" not in valori and ({"data_scia", "data_rinnovo", "attivita_id"} & set(valori)):
        anni = a.rinnovo_anni if a is not None and a.rinnovo_anni else C.anni_rinnovo(numero)
        valori["prossimo_rinnovo"] = C.prossimo_rinnovo(data_scia=_data(unito.get("data_scia")),
                                                        data_rinnovo=_data(unito.get("data_rinnovo")), anni=anni,
                                                        altri=await _rinnovi(sessione, attuale))  # fmt: skip
    return valori


def distinzione(padiglione_id: Any, descrizione: Any) -> tuple[int | None, str]:
    """Che cosa distingue due attività con lo stesso numero nella stessa sede."""
    return (int(padiglione_id) if padiglione_id not in (None, "") else None, "".join(str(descrizione or "").split()).casefold())


async def _rinnovi(sessione: AsyncSession, sa: SedeAttivitaPI | None) -> list[date]:
    """Date dei rinnovi periodici nello storico delle pratiche."""
    if sa is None or sa.id is None:
        return []
    return list((await sessione.scalars(select(PraticaPI.data).where(
        PraticaPI.sede_attivita_id == sa.id, PraticaPI.valido_al.is_(None), PraticaPI.tipo == "Rinnovo periodico",
        PraticaPI.data.is_not(None), PraticaPI.data <= (sa.data_rinnovo or date.max)))).all())  # fmt: skip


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


def _applica(sa: SedeAttivitaPI, tipo: str | None, data: date | None, riferimenti: str | None) -> None:
    """Porta una pratica sull'attività, se è la più recente del suo genere."""
    if data is None or not tipo:
        return
    if tipo in TIPI_PERMESSO and (sa.data_scia is None or data >= sa.data_scia):
        sa.tipo_permesso, sa.data_scia = tipo, data
        sa.riferimenti = riferimenti or sa.riferimenti
    elif tipo == "Rinnovo periodico" and (sa.data_rinnovo is None or data >= sa.data_rinnovo):
        sa.data_rinnovo = data
        sa.riferimenti = riferimenti or sa.riferimenti
    elif tipo == "Cessazione":
        sa.stato = "cessata"


async def dopo_pratica(sessione: AsyncSession, valori: dict[str, Any]) -> None:
    """Aggiorna l'attività della sede con la pratica appena registrata (solo se è la più recente)."""
    sa = await sessione.get(SedeAttivitaPI, int(valori["sede_attivita_id"]))
    data = _data(valori.get("data"))
    if sa is None or data is None or not valori.get("tipo"):
        return
    _applica(sa, valori["tipo"], data, valori.get("riferimenti"))
    await _ricalcola_rinnovo(sessione, sa)


async def _ricalcola_rinnovo(sessione: AsyncSession, sa: SedeAttivitaPI) -> None:
    a = await _attivita(sessione, sa.attivita_id)
    anni = a.rinnovo_anni if a is not None and a.rinnovo_anni else C.anni_rinnovo(sa.numero)
    sa.prossimo_rinnovo = C.prossimo_rinnovo(data_scia=sa.data_scia, data_rinnovo=sa.data_rinnovo, anni=anni,
                                             altri=await _rinnovi(sessione, sa))


def foto_pratica(p: PraticaPI) -> dict[str, Any]:
    """I valori della pratica prima di correggerla o eliminarla, per [ricalcola_da_pratiche]."""
    return {c: getattr(p, c) for c in ("sede_attivita_id", "tipo", "data", "riferimenti")}


async def ricalcola_da_pratiche(sessione: AsyncSession, prima: dict[str, Any]) -> None:
    """Pratica corretta o eliminata ([prima]: i valori che aveva): toglie dall'attività ciò che veniva da quella pratica e
    riapplica le pratiche rimaste, dalla più vecchia. Una data scritta a mano sull'attività, diversa da quella della
    pratica, resta. Da chiamare dopo aver salvato (flush) la modifica."""
    sa = await sessione.get(SedeAttivitaPI, int(prima["sede_attivita_id"]))
    if sa is None:
        return
    date_prima = (sa.data_scia, sa.data_rinnovo)
    if prima["tipo"] in TIPI_PERMESSO and sa.data_scia == prima["data"] and sa.tipo_permesso == prima["tipo"]:
        sa.tipo_permesso = sa.data_scia = None
    elif prima["tipo"] == "Rinnovo periodico" and sa.data_rinnovo == prima["data"]:
        sa.data_rinnovo = None
    elif prima["tipo"] == "Cessazione" and sa.stato == "cessata":
        sa.stato = "attiva"
    if prima["riferimenti"] and sa.riferimenti == prima["riferimenti"]:
        sa.riferimenti = None
    rimaste = (await sessione.scalars(select(PraticaPI).where(PraticaPI.sede_attivita_id == sa.id, PraticaPI.valido_al.is_(None))
                                      .order_by(PraticaPI.data, PraticaPI.id))).all()  # fmt: skip
    for p in rimaste:
        _applica(sa, p.tipo, p.data, p.riferimenti)
    if sa.stato != "cessata" and prima["tipo"] == "Cessazione":  # torna attiva: non deve ripeterne un'altra
        await prepara_attivita_sede(sessione, {"stato": sa.stato}, sa)
    if (sa.data_scia, sa.data_rinnovo) != date_prima or prima["tipo"] == "Rinnovo periodico":
        await _ricalcola_rinnovo(sessione, sa)


async def scadenze(sessione: AsyncSession, entro_giorni: int | None = 365, oggi: date | None = None) -> list[dict[str, Any]]:
    """Attività valide e non cessate con il prossimo rinnovo entro [entro_giorni] (None: tutte), anche
    già scadute, in ordine di scadenza; `giorni` < 0 = scaduta."""
    oggi = oggi or date.today()
    q = _righe_scadenze().where(SedeAttivitaPI.stato != "cessata", SedeAttivitaPI.prossimo_rinnovo.is_not(None))
    q = q.order_by(SedeAttivitaPI.prossimo_rinnovo)
    if entro_giorni is not None:
        q = q.where(SedeAttivitaPI.prossimo_rinnovo <= oggi + timedelta(days=entro_giorni))
    return await _con_cantieri(sessione, [_scadenza(r, oggi) for r in (await sessione.execute(q)).all()])


async def senza_scadenza(sessione: AsyncSession) -> list[dict[str, Any]]:
    """Attività attive senza prossimo rinnovo (manca la data della SCIA, del CPI o del rinnovo): non compaiono in [scadenze]."""
    q = _righe_scadenze().where(SedeAttivitaPI.stato == "attiva", SedeAttivitaPI.prossimo_rinnovo.is_(None))
    q = q.order_by(SedeAttivitaPI.sede_id, SedeAttivitaPI.numero)
    return await _con_cantieri(sessione, [_scadenza(r, date.today()) for r in (await sessione.execute(q)).all()])


async def _con_cantieri(sessione: AsyncSession, righe: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Le scadenze di un cantiere sono vere e restano in elenco (e nell'e-mail interna), riconoscibili."""
    from common.patrimonio.in_costruzione import SUFFISSO, Esclusioni, esclusioni

    es = await esclusioni(sessione) if righe else Esclusioni()
    return [r | {"in_costruzione": es.fuori(r["sede_id"], r["padiglione_id"]), "sede": r["sede"] + (SUFFISSO if r["sede_id"] in es.sedi else "")}
            for r in righe]  # fmt: skip


def _righe_scadenze():
    from common.dati_ente.modelli import Comune, Sede

    # colonne scelte: di Sede alcune esistono solo dopo la loro migrazione
    return (select(SedeAttivitaPI, AttivitaPI, Sede.id, Sede.codice, Sede.denominazione, Sede.num_pos, Comune.provincia)
            .join(AttivitaPI, AttivitaPI.id == SedeAttivitaPI.attivita_id)
            .join(Sede, Sede.id == SedeAttivitaPI.sede_id)
            .outerjoin(Comune, Comune.id == Sede.comune_id)
            .where(SedeAttivitaPI.valido_al.is_(None)))  # fmt: skip


def _scadenza(riga, oggi: date) -> dict[str, Any]:
    sa, a, sede_id, codice, denominazione, num_pos, provincia = riga
    d = sa.prossimo_rinnovo
    return {
        "id": sa.id, "sede_id": sede_id, "padiglione_id": sa.padiglione_id, "sede": f"{codice} – {denominazione}", "codice": a.codice,
        "attivita": a.descrizione[:160], "descrizione": sa.descrizione, "tipo_permesso": sa.tipo_permesso,
        "riferimenti": sa.riferimenti, "num_pos": num_pos, "comando": C.comando_vvf(provincia),
        "prossimo_rinnovo": d.isoformat() if d else None, "giorni": (d - oggi).days if d else None,
    }  # fmt: skip
