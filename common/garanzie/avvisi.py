"""Garanzie: avvisi su un contratto e le sue garanzie. Modulo puro, senza IA: ogni avviso dice che cosa risulta, quanto manca e la norma."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from common.garanzie import modelli as M
from common.garanzie import norme as N
from common.garanzie.calcolo import DOVUTA, ZERO, Dovuto, Posizione, dovuto, euro, svincolo
from common.garanzie.dati import FASI
from common.procedimento import regole as R

ALTA, MEDIA, BASSA = "alta", "media", "bassa"
TOLLERANZA = Decimal(1)  # euro: gli arrotondamenti delle compagnie
_FINALI = ("collaudo", "verifica", "consegna")


@dataclass(frozen=True)
class Avviso:
    codice: str
    gravita: str
    avviso: str
    dettaglio: str
    contratto_id: int
    garanzia_id: int | None = None
    tipo: str = ""
    mancano: Decimal | None = None
    norma: str = ""


def _prestate(garanzie: Iterable[Any], tipo: str) -> list[Any]:
    return [g for g in garanzie if g.tipo == tipo and g.stato == M.ATTIVA]


def avvisi(p: Posizione, garanzie: list[Any], tassi: Mapping[int, Decimal] | None = None, oggi: date | None = None) -> list[Avviso]:
    oggi, out = oggi or date.today(), []

    def metti(codice: str, gravita: str, avviso: str, dettaglio: str, g: Any = None, tipo: str = "", mancano: Decimal | None = None, norma: str = "") -> None:
        out.append(Avviso(codice, gravita, avviso, dettaglio, p.id, g.id if g is not None else None, tipo or (g.tipo if g is not None else ""), mancano, norma))

    for tipo in dict.fromkeys(g.tipo for g in garanzie if g.stato == M.ATTIVA):
        _importo(p, tipo, _prestate(garanzie, tipo), tassi, oggi, metti)
    for g in garanzie:
        if g.stato == M.ATTIVA:
            _riga(p, g, oggi, metti)
    if p.stato in FASI:
        _mancanti(p, garanzie, tassi, oggi, metti)
    return out


def _importo(p: Posizione, tipo: str, righe: list[Any], tassi, oggi: date, metti) -> None:
    """Somma delle garanzie attive dello stesso tipo (la polizza e le sue appendici) contro il dovuto."""
    if any(g.forma == M.RITENUTA for g in righe):
        return  # al posto della garanzia c'è la ritenuta del 10% sui SAL (art. 117 c. 4)
    prima = next((g for g in righe if g.importo_dovuto is not None), righe[0])
    d = dovuto(p, tipo, prima, tassi, oggi=oggi)
    if any(g.importo_prestato is None for g in righe):
        metti("senza_importo", MEDIA, "Importo prestato non scritto", "Senza l'importo AURA non può confrontarlo con il dovuto", prima)
        return
    if d.importo is None:
        return
    prestato = sum((Decimal(str(g.importo_prestato)) for g in righe), ZERO)
    manca = d.importo - prestato
    if manca > TOLLERANZA:
        aumentato = p.importo_iniziale is not None and p.aggiornato is not None and p.aggiornato > p.importo_iniziale
        vecchio = dovuto(p, tipo, None if d.manuale else prima, tassi, importo=p.importo_iniziale, oggi=oggi) if aumentato else None
        if vecchio is not None and vecchio.importo is not None and vecchio.importo - prestato <= TOLLERANZA and tipo in (M.DEFINITIVA, M.CAR):
            metti("integrazione", ALTA, "Contratto aumentato, garanzia non integrata",
                  f"Il contratto è passato da {euro(p.importo_iniziale)} a {euro(p.aggiornato)}: dovuti {euro(d.importo)}, prestati {euro(prestato)}, mancano {euro(manca)}", prima, mancano=manca, norma=d.norma)  # fmt: skip
        else:
            metti("insufficiente", ALTA, "Importo insufficiente", f"Dovuti {euro(d.importo)} ({d.formula}), prestati {euro(prestato)}: mancano {euro(manca)}", prima, mancano=manca, norma=d.norma)
    if d.massimale_rct is not None and (v := prima.massimale_rct) is not None and Decimal(str(v)) < d.massimale_rct:
        metti("massimale", ALTA, "Massimale RCT insufficiente", f"Dovuti {euro(d.massimale_rct)}, in polizza {euro(v)}", prima, mancano=d.massimale_rct - Decimal(str(v)), norma=d.norma)


def _riga(p: Posizione, g: Any, oggi: date, metti) -> None:
    if g.scadenza and g.tipo not in (M.PROVVISORIA, M.DECENNALE):
        if g.scadenza < oggi:
            metti("scaduta", ALTA, "Scaduta e non svincolata", f"È scaduta il {g.scadenza:%d/%m/%Y}: chiedi la proroga o registra lo svincolo", g)
        elif p.fine and g.scadenza < p.fine and p.stato in FASI and p.certificato is None:
            metti("scade_prima", ALTA, "Scade prima della fine", f"Scade il {g.scadenza:%d/%m/%Y}, la fine prevista è il {p.fine:%d/%m/%Y}", g, norma=N.SVINCOLO_MASSIMO.norma)
    if g.tipo == M.CAR and p.consegna and g.decorrenza and g.decorrenza > p.consegna:
        metti("car_tardi", ALTA, "Decorre dopo la consegna dei lavori", f"Consegna il {p.consegna:%d/%m/%Y}, polizza dal {g.decorrenza:%d/%m/%Y}: andava consegnata {N.GIORNI_CAR} giorni prima", g, norma=N.CAR)
    if g.controllo == M.NON_CONFERMATA:
        metti("non_confermata", ALTA, "Non confermata dal garante", f"Controllo del {g.controllo_data:%d/%m/%Y}" if g.controllo_data else "", g)
    elif g.controllo != M.CONFERMATA and g.forma not in (M.RITENUTA, "Cauzione"):
        metti("da_controllare", BASSA, "Controllo presso il garante da fare", "Chiedi conferma al garante con i recapiti del suo sito o degli albi, non con quelli scritti nella polizza", g)
    s = svincolo(p, g)
    if s is not None and s.da_registrare > TOLLERANZA:
        metti("svincolo", MEDIA if s.totale else BASSA, "Svincolo da comunicare", f"Svincolabili {euro(s.svincolabile)}, registrati {euro(g.svincolato or 0)}: {s.formula}", g, norma=s.norma)


def _mancanti(p: Posizione, garanzie: list[Any], tassi, oggi: date, metti) -> None:
    ci_sono = {g.tipo for g in garanzie if g.stato != "Sostituita"}
    if p.codice_appalti != R.C36:
        return  # regole non calcolate: lo dice la pagina, contratto per contratto (Calcoli)
    speciali = {M.BUON_ADEMPIMENTO, M.RISOLUZIONE} & ci_sono
    for tipo in (M.DEFINITIVA, M.ANTICIPAZIONE, M.CAR, M.DECENNALE):
        if tipo in ci_sono or tipo == M.DEFINITIVA and speciali or tipo == M.ANTICIPAZIONE and not p.anticipazione:
            continue
        if tipo in (M.CAR, M.DECENNALE) and (p.natura != R.LAVORI or p.accordo_quadro) or tipo == M.DECENNALE and p.stato not in _FINALI:
            continue
        if tipo == M.ANTICIPAZIONE and p.recuperato is not None and p.recuperato >= p.anticipazione:
            continue
        if tipo in (M.DEFINITIVA, M.CAR) and p.certificato and p.certificato < oggi:
            continue  # già collaudato: non serve più
        d: Dovuto = dovuto(p, tipo, None, tassi, oggi=oggi)
        if d.stato == DOVUTA:
            metti("manca", ALTA, f"Manca: {tipo.lower()}", f"Dovuti {euro(d.importo)} ({d.formula})", tipo=tipo, mancano=d.importo, norma=d.norma)
        elif d.stato == "da valutare":
            quanto = f"Se chiesta sono {euro(d.importo)}. " if d.importo is not None else ""
            come = "Registra la garanzia o, se non è stata richiesta, una riga «Non richiesta» con la motivazione." if tipo == M.DEFINITIVA else "Registra la polizza se è prevista dal contratto."
            metti("da_valutare", MEDIA, f"Da valutare: {tipo.lower()}", f"{quanto}{' '.join(d.note)} {come}".strip(), tipo=tipo, mancano=None, norma=d.norma)
    if p.stato in _FINALI and p.certificato and M.RATA_SALDO not in ci_sono and p.certificato + timedelta(days=730) > oggi and p.natura == R.LAVORI:
        metti("rata_saldo", MEDIA, "Garanzia per la rata di saldo", "Prima di pagare il saldo serve la garanzia pari alla rata, più gli interessi legali fino al collaudo definitivo", tipo=M.RATA_SALDO, norma=N.NORMA_RATA)
