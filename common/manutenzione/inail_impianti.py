"""Impianti di ogni pratica INAIL (31/12/2026, migrazione 0235; decisione dell'utente).

Una sede ha più pratiche; una pratica riguarda uno o più impianti della sua sede, tutti della stessa tipologia; un impianto può stare
in più pratiche (la vecchia scaduta e quella nuova, rinnovata con un generatore di calore in più). Il legame sta in
`mt_inail_impianti`, una riga per coppia: togliere un impianto chiude la riga, che resta nello storico.
Per il riscaldamento ad acqua calda l'impianto è quello di CRITER, con tutti i suoi generatori."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import String, select
from sqlalchemy.orm import Mapped, mapped_column

from common.dati_ente import scrittura
from common.dati_ente.modelli import ID, BaseDati, _fk, _i, _id, _Sistema
from common.manutenzione.base import STATI_CHIUSI, RegolaViolata

PRATICHE = "mt_inail_pratiche"
# «Riguarda» della pratica -> registro degli impianti di quella tipologia
TIPOLOGIE = {
    "riscaldamento ad acqua calda": "mt_criter_impianti", "attrezzatura a pressione": "mt_ped", "apparecchio di sollevamento": "mt_sollevamento",
    "impianto di messa a terra": "mt_terra", "protezione dalle scariche atmosferiche": "mt_fulmini_impianti",
    "impianto elettrico in luogo con pericolo di esplosione": "mt_atex"}  # fmt: skip
RIGUARDA_DI = {t: r for r, t in TIPOLOGIE.items()}


class PraticaImpianto(_Sistema, BaseDati):
    __tablename__ = "mt_inail_impianti"

    id: Mapped[int] = _id()
    pratica_id: Mapped[int] = _fk(PRATICHE, "Pratica INAIL", nullable=False)
    tabella: Mapped[str] = mapped_column(String(40), info=_i("Registro dell'impianto"))
    impianto_id: Mapped[int] = mapped_column(ID, info=_i("Impianto"))


def _registro(tabella: str):
    from common.manutenzione.registri import REGISTRI

    return REGISTRI[tabella]


async def legami(sessione, *, pratica_id: int | None = None, impianto: tuple[str, int] | None = None) -> list[PraticaImpianto]:
    q = (await scrittura.seleziona(sessione, PraticaImpianto)).order_by(PraticaImpianto.id)
    if pratica_id is not None:
        q = q.where(PraticaImpianto.pratica_id == pratica_id)
    if impianto is not None:
        q = q.where(PraticaImpianto.tabella == impianto[0], PraticaImpianto.impianto_id == impianto[1])
    return list((await sessione.scalars(q)).all())


async def conta(sessione, pratiche: Iterable[int]) -> None:
    """Aggiorna «Impianti collegati» delle pratiche."""
    from common.manutenzione.inail import PraticaInail

    await sessione.flush()
    for i in set(pratiche):
        p = await sessione.get(PraticaInail, i)
        n = len(await legami(sessione, pratica_id=i))
        if p is not None and p.n_impianti != n:
            p.n_impianti = n
    await sessione.flush()


async def aggiungi(sessione, pratica: Any, tabella: str, impianto: Any, chi: str | None, origine: str = "manuale") -> bool:
    """Collega un impianto alla pratica; False se lo era già. Sede e tipologia devono essere le stesse."""
    if any(x.pratica_id == pratica.id for x in await legami(sessione, impianto=(tabella, impianto.id))):
        return False
    if TIPOLOGIE.get(pratica.riguarda) != tabella:
        raise RegolaViolata(f"La pratica riguarda «{pratica.riguarda}»: gli impianti di una pratica sono tutti della stessa tipologia")
    if impianto.sede_id != pratica.sede_id:
        raise RegolaViolata("L'impianto e la pratica sono di due sedi diverse")
    sessione.add(PraticaImpianto(pratica_id=pratica.id, tabella=tabella, impianto_id=impianto.id, creato_da=chi, origine=origine))
    await sessione.flush()
    return True


async def togli(sessione, righe: Iterable[PraticaImpianto], chi: str | None) -> None:
    """Chiude i legami (restano nello storico) e aggiorna il numero nelle pratiche."""
    righe = list(righe)
    for r in righe:
        scrittura.chiudi(r, chi)
    await conta(sessione, {r.pratica_id for r in righe})


async def eliminata_pratica(sessione, o) -> None:
    await togli(sessione, await legami(sessione, pratica_id=o.id), o.modificato_da)


def eliminato_impianto(tabella: str):
    async def dopo(sessione, o) -> None:
        await togli(sessione, await legami(sessione, impianto=(tabella, o.id)), o.modificato_da)

    return dopo


async def controlla_sede(sessione, valori: dict[str, Any], attuale: Any) -> None:
    """Un impianto con pratiche collegate non cambia sede: prima si scollegano."""
    if attuale is None or valori.get("sede_id") in (None, attuale.sede_id) or attuale.__tablename__ not in RIGUARDA_DI:
        return
    if n := len(await legami(sessione, impianto=(attuale.__tablename__, attuale.id))):
        raise RegolaViolata(f"L'impianto ha {n} pratiche INAIL di questa sede: prima scollegale" if n > 1 else "L'impianto ha una pratica INAIL di questa sede: prima scollegala")


async def controlla_pratica(sessione, valori: dict[str, Any], attuale: Any) -> None:
    """Con impianti collegati non cambiano né la sede né ciò che la pratica riguarda."""
    if attuale is None or all(valori.get(c, getattr(attuale, c)) == getattr(attuale, c) for c in ("sede_id", "riguarda")):
        return
    if await legami(sessione, pratica_id=attuale.id):
        raise RegolaViolata("La pratica ha impianti collegati: prima di cambiare la sede o «Riguarda» scollegali")


# --------------------------------------------------------------------------------------------------- per le pagine

async def _generatori(sessione, impianti: list[int]) -> dict[int, str]:
    from common.manutenzione.criter import Generatore

    uscita: dict[int, list[str]] = {}
    if impianti:
        for x in await sessione.scalars((await scrittura.seleziona(sessione, Generatore)).where(Generatore.impianto_id.in_(impianti)).order_by(Generatore.id)):
            if x.stato != "dismesso":
                uscita.setdefault(x.impianto_id, []).append(x.descrizione or x.tipo)
    return {k: f"{len(v)} generator{'e' if len(v) == 1 else 'i'}: {', '.join(v)}" for k, v in uscita.items()}


async def voci(sessione, tabella: str, riga: Any) -> list[dict[str, Any]]:
    """Ciò che si può collegare a [riga]: gli impianti della tipologia e della sede di una pratica, o le pratiche di un impianto.
    Le righe già collegate ci sono sempre; quelle chiuse (dismesse, scadute) solo se collegate, tranne le pratiche accolte."""
    from common.manutenzione.inail import ACCOLTA, CHIUSE

    di_pratica = tabella == PRATICHE
    collegati = {(x.tabella, x.impianto_id) if di_pratica else (PRATICHE, x.pratica_id)
                 for x in await (legami(sessione, pratica_id=riga.id) if di_pratica else legami(sessione, impianto=(tabella, riga.id)))}  # fmt: skip
    altra = TIPOLOGIE.get(riga.riguarda) if di_pratica else PRATICHE
    uscita: list[dict[str, Any]] = []
    for nome in sorted({t for t, _ in collegati} | ({altra} if altra else set())):
        t = _registro(nome)
        q = (await scrittura.seleziona(sessione, t.modello)).where(t.modello.sede_id == riga.sede_id).order_by(t.modello.id)
        if not di_pratica:
            q = q.where(t.modello.riguarda == RIGUARDA_DI[tabella])
        righe = list((await sessione.scalars(q)).all())
        generatori = await _generatori(sessione, [r.id for r in righe]) if nome == "mt_criter_impianti" else {}
        for r in righe:
            collegata = (nome, r.id) in collegati
            chiusa = r.stato in (CHIUSE - {ACCOLTA} if nome == PRATICHE else STATI_CHIUSI)
            if chiusa and not collegata:
                continue
            uscita.append({"tabella": nome, "id": r.id, "etichetta": t.etichetta(r), "stato": r.stato, "dettaglio": generatori.get(r.id),
                           "collegata": collegata, "chiusa": chiusa})  # fmt: skip
    return uscita


async def cambia(sessione, tabella: str, riga: Any, collega: list[int], scollega: list[int], chi: str | None) -> tuple[int, int]:
    """Collega e scollega da una pratica i suoi impianti, o da un impianto le sue pratiche: quanti ne ha aggiunti e tolti."""
    di_pratica = tabella == PRATICHE
    altra = TIPOLOGIE.get(riga.riguarda) if di_pratica else PRATICHE
    if collega and altra is None:
        raise RegolaViolata("Per questa pratica non c'è un registro di impianti: cambia «Riguarda»")
    if set(collega) & set(scollega):
        raise RegolaViolata("La stessa riga è sia da collegare sia da scollegare")
    aggiunti, toccate = 0, set()
    for i in dict.fromkeys(collega):
        o = await scrittura.leggi(sessione, _registro(altra).modello, i, anche_chiusi=False)
        if o is None:
            raise RegolaViolata(f"{'Impianto' if di_pratica else 'Pratica'} {i} inesistente o eliminato")
        pratica, registro, impianto = (riga, altra, o) if di_pratica else (o, tabella, riga)
        aggiunti += await aggiungi(sessione, pratica, registro, impianto, chi)
        toccate.add(pratica.id)
    presenti = await (legami(sessione, pratica_id=riga.id) if di_pratica else legami(sessione, impianto=(tabella, riga.id)))
    via = [x for x in presenti if (x.impianto_id if di_pratica else x.pratica_id) in set(scollega)]
    await togli(sessione, via, chi)
    await conta(sessione, toccate)
    return aggiunti, len(via)


async def tutti(sessione) -> list[dict[str, Any]]:
    """I legami validi, per i controlli su tutte le sedi."""
    q = select(PraticaImpianto.pratica_id, PraticaImpianto.tabella, PraticaImpianto.impianto_id).where(PraticaImpianto.valido_al.is_(None))
    return [{"pratica_id": p, "tabella": t, "impianto_id": i} for p, t, i in (await sessione.execute(q.order_by(PraticaImpianto.id))).all()]
