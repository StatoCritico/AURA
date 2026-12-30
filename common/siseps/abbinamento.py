"""Abbinamento degli stabilimenti di SISEPS alle sedi di AURA (19/12/2026).

SISEPS dà i dati per stabilimento (l'ospedale fisico, con indirizzo e comune dall'anagrafe «Ospedali»);
le sedi di AURA (tabella `sedi`, codice NXXX) sono i comprensori del patrimonio. Uno stabilimento può
corrispondere a più sedi (ospedale su più comprensori) e una sede a più stabilimenti: l'abbinamento è
molti-a-molti e **non ripartisce** i dati (decisione dell'utente del 19/12/2026: niente ripartizioni
inventate). Gli strumenti MCP avvisano quando un dato vale per più sedi insieme.

AURA propone gli abbinamenti (origine «proposta», da confermare) per gli stabilimenti pubblici mai rivisti,
confrontando comune, parole del nome e indirizzo; l'utente li conferma, li toglie o ne aggiunge
(Archivi → Server MCP → Dati ospedalieri SISEPS). Uno stabilimento rivisto dall'utente non riceve più proposte.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.patrimonio.in_costruzione import esclusioni, rendicontabile
from common.siseps import modelli as M

SOGLIA = 0.55  # punteggio minimo di una proposta (stesso comune e almeno un altro indizio forte)
MASSIMO = 3  # proposte al massimo per stabilimento
_VUOTE = {"OSPEDALE", "OSP", "PRESIDIO", "OSPEDALIERO", "DI", "DEL", "DELLA", "DELLE", "DEI", "DEGLI", "E", "IL", "LA",
          "LO", "SAN", "S", "SANTA", "VIA", "VIALE", "PIAZZA", "PIAZZALE", "CORSO", "LARGO", "N", "NUOVO", "SEDE",
          "AUSL", "USL", "AZIENDA", "PRIVATO", "SRL", "IRCCS"}  # fmt: skip
_OSPEDALE = re.compile(r"\b(OSPEDAL|OSP\b|PRESIDIO|NOSOCOMIO|POLICLINICO)")


def norm(testo: str | None) -> str:
    t = unicodedata.normalize("NFKD", testo or "").encode("ascii", "ignore").decode().upper()
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", t).split())


def parole(testo: str | None) -> set[str]:
    return {p for p in norm(testo).split() if p not in _VUOTE and not p.isdigit() and len(p) > 1}


def civico(testo: str | None) -> str | None:
    m = re.search(r"\b(\d{1,4})\b", norm(testo).replace(" N ", " "))
    return m.group(1) if m else None


@dataclass
class Sede:
    id: int
    codice: str | None
    denominazione: str | None
    comune: str | None = None
    indirizzo: str | None = None
    localita: str | None = None
    dismessa: bool = False
    in_costruzione: bool = False
    categoria: str | None = None  # ospedale, distretto, supporto... (sedi.categoria)


def punteggio(struttura: M.SisepsStruttura, sede: Sede) -> tuple[float, str]:
    """Somiglianza (0-1) e motivo leggibile."""
    motivi: list[str] = []
    p = 0.0
    comune_s, comune_d = norm(struttura.comune), norm(sede.comune)
    nome_s = parole(struttura.nome)
    if comune_s and comune_d and comune_s == comune_d:
        p += 0.35
        motivi.append("stesso comune")
    elif comune_d and comune_d in norm(struttura.nome):
        p += 0.3
        motivi.append("comune nel nome")
    elif comune_s and comune_d:
        return 0.0, "comune diverso"
    nome_d = parole(sede.denominazione) | parole(sede.localita)
    comuni_nome = nome_s & nome_d
    if comuni_nome:
        p += min(0.3, 0.15 * len(comuni_nome))
        motivi.append("nome: " + ", ".join(sorted(comuni_nome)).lower())
    if sede.categoria == "ospedale" or _OSPEDALE.search(norm(sede.denominazione)):
        p += 0.15
        motivi.append("sede ospedaliera")
    via_s, via_d = parole(struttura.indirizzo), parole(sede.indirizzo)
    if via_s and via_d and via_s & via_d:
        p += 0.15
        motivi.append("stessa via")
        n_s, n_d = civico(struttura.indirizzo), civico(sede.indirizzo)
        if n_s and n_d and n_s == n_d:
            p += 0.1
            motivi.append("stesso civico")
    return round(min(p, 1.0), 3), "; ".join(motivi)


def proposte(struttura: M.SisepsStruttura, sedi: list[Sede]) -> list[tuple[Sede, float, str]]:
    # SISEPS elenca strutture attive: una sede in costruzione non si propone, ma si può abbinare a mano
    valutate = [(s, *punteggio(struttura, s)) for s in sedi if not s.dismessa and rendicontabile(s)]
    buone = sorted((v for v in valutate if v[1] >= SOGLIA), key=lambda v: (-v[1], v[0].codice or ""))
    return buone[:MASSIMO]


async def sedi_di_aura(db_dati: AsyncSession) -> list[Sede]:
    """Sedi (con il comune) dalle tabelle dei dati."""
    from common.dati_ente.modelli import Comune, Sede as SedeN

    cantieri = (await esclusioni(db_dati)).sedi
    righe = (await db_dati.execute(
        select(SedeN.id, SedeN.codice, SedeN.denominazione, Comune.denominazione, SedeN.indirizzo, SedeN.localita,
               SedeN.dismessa, SedeN.categoria).outerjoin(Comune, Comune.id == SedeN.comune_id).where(SedeN.valido_al.is_(None))
        .order_by(SedeN.codice))).all()  # fmt: skip
    return [Sede(id=int(r[0]), codice=r[1], denominazione=r[2], comune=r[3], indirizzo=r[4], localita=r[5],
                 dismessa=bool(r[6]), in_costruzione=int(r[0]) in cantieri, categoria=r[7]) for r in righe]  # fmt: skip


async def proponi(db: AsyncSession, ente_id: str, sedi: list[Sede]) -> int:
    """Proposte per gli stabilimenti pubblici senza abbinamenti e mai rivisti (i presidi si abbinano solo a
    mano). Restituisce il numero di proposte create (senza commit)."""
    strutture = (await db.scalars(select(M.SisepsStruttura).where(
        M.SisepsStruttura.ente_id == ente_id, M.SisepsStruttura.livello == M.STABILIMENTO,
        M.SisepsStruttura.rivista.is_(False), M.SisepsStruttura.pubblica.isnot(False)))).all()  # fmt: skip
    if not strutture:
        return 0
    con_abbinamenti = set((await db.scalars(select(M.SisepsAbbinamento.struttura_id).where(
        M.SisepsAbbinamento.ente_id == ente_id))).all())  # fmt: skip
    create = 0
    for st in strutture:
        if st.id in con_abbinamenti:
            continue
        for sede, p, motivo in proposte(st, sedi):
            db.add(M.SisepsAbbinamento(ente_id=ente_id, struttura_id=st.id, sede_id=sede.id, sede_codice=sede.codice,
                                       sede_denominazione=sede.denominazione, sede_comune=sede.comune,
                                       origine=M.PROPOSTA, confermato=False, punteggio=p, motivo=motivo[:300]))  # fmt: skip
            create += 1
    return create


def vista_sede(sede: Sede) -> dict[str, Any]:
    return {"id": sede.id, "codice": sede.codice, "denominazione": sede.denominazione, "comune": sede.comune,
            "indirizzo": sede.indirizzo, "dismessa": sede.dismessa, "in_costruzione": sede.in_costruzione, "categoria": sede.categoria}  # fmt: skip
