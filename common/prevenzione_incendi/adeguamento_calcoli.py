"""Adeguamento antincendio di una struttura: scadenze di legge applicabili, superficie adeguata, incoerenze (23/12/2026).

Funzioni pure (nessuna query): accettano oggetti ORM o dizionari con gli stessi nomi di campo delle tabelle pi_*
(common/prevenzione_incendi/strategia.py). Le date restano `date`: chi risponde in JSON le converte.

- [scadenze_di]           scadenze applicabili alla struttura, in ordine di data, con `raggiunta`
- [prossima]              la prima non raggiunta da oggi in poi (None se non ce ne sono)
- [scadute_non_raggiunte] quelle passate e non raggiunte
- [percentuale_adeguata]  % di superficie adeguata: quella dichiarata, altrimenti dai lotti
- [incoerenze]            segnalazioni: AURA avvisa, lo stato resta quello dichiarato dall'ufficio
- [situazione]            tutto insieme, per l'albero, la scheda e il documento
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from common.prevenzione_incendi.strategia import ALTRA, AMB_GRANDE, AMB_PICCOLO, ANTE_2015, OSPEDALE

TUTTI = "Tutti"
PER_LOTTI = "Per lotti"
STEP_FINALE = 4
# riga di pi_scadenze_legge per l'adempimento dell'art. 5 c. 2 (progetti ante 2015): non è uno step, lo chiude la SCIA finale
STEP_ADEMPIMENTO = 5
POSTI_LETTO_OSPEDALE = 26
_TITOLI = ("SCIA", "DIA", "CPI")


def campo(o: Any, nome: str) -> Any:
    """Valore di un campo, da un oggetto o da un dizionario."""
    return o.get(nome) if isinstance(o, dict) else getattr(o, nome, None)


def _valide(righe: Iterable[Any]) -> list[Any]:
    return [r for r in righe if campo(r, "valido_al") is None]


def _step(struttura: Any) -> int | None:
    """Step raggiunto; una struttura dichiarata «Adeguata» senza step li ha raggiunti tutti."""
    s = campo(struttura, "step_raggiunto")
    if s is None and campo(struttura, "stato") == "Adeguata":
        return STEP_FINALE
    return s


def _raggiunta(struttura: Any, step: int) -> bool:
    if step == STEP_ADEMPIMENTO:
        return campo(struttura, "data_scia_finale") is not None
    return (_step(struttura) or 0) >= step


def scadenze_di(struttura: Any, scadenze_legge: Iterable[Any]) -> list[dict[str, Any]]:
    """Scadenze di legge della struttura, in ordine di data. Il percorso «Progetto ante 2015» usa le sue righe (se per la
    tipologia ce ne sono), gli altri le righe «Tutti». Nessuna per le strutture «Non soggetta» e «Altra struttura»."""
    if campo(struttura, "stato") == "Non soggetta":
        return []
    tipo = [r for r in _valide(scadenze_legge) if campo(r, "tipologia") == campo(struttura, "tipologia")]
    righe = [r for r in tipo if campo(r, "percorso") == ANTE_2015] if campo(struttura, "percorso") == ANTE_2015 else []
    righe = righe or [r for r in tipo if campo(r, "percorso") == TUTTI]
    return [{
        "step": campo(r, "step"), "requisito": campo(r, "requisito"), "percentuale": campo(r, "percentuale"),
        "scadenza": campo(r, "scadenza"), "scadenza_precedente": campo(r, "scadenza_precedente"),
        "norma": campo(r, "norma"), "da_verificare": bool(campo(r, "da_verificare")),
        "raggiunta": _raggiunta(struttura, campo(r, "step")),
    } for r in sorted(righe, key=lambda r: (campo(r, "scadenza"), campo(r, "step")))]  # fmt: skip


def prossima(struttura: Any, scadenze_legge: Iterable[Any], oggi: date | None = None) -> dict[str, Any] | None:
    """Prima scadenza non raggiunta da oggi (compreso) in poi."""
    oggi = oggi or date.today()
    return next((s for s in scadenze_di(struttura, scadenze_legge) if not s["raggiunta"] and s["scadenza"] >= oggi), None)


def scadute_non_raggiunte(struttura: Any, scadenze_legge: Iterable[Any], oggi: date | None = None) -> list[dict[str, Any]]:
    """Scadenze passate e non raggiunte. Senza lo step raggiunto non si può dire: elenco vuoto (lo segnala [incoerenze])."""
    if _step(struttura) is None:
        return []
    oggi = oggi or date.today()
    return [s for s in scadenze_di(struttura, scadenze_legge) if not s["raggiunta"] and s["scadenza"] < oggi]


def _dec(v: Any) -> Decimal | None:
    return None if v is None else Decimal(str(v))


def percentuale_dai_lotti(struttura: Any, lotti: Iterable[Any]) -> Decimal | None:
    """Superficie dei lotti adeguati sul totale (superficie della struttura, o somma dei lotti se è maggiore o se
    manca). None se non ci sono lotti o mancano le superfici che servono."""
    lotti = _valide(lotti)
    if not lotti:
        return None
    misure = [(bool(campo(x, "adeguato")), _dec(campo(x, "superficie_mq"))) for x in lotti]
    totale = _dec(campo(struttura, "superficie_mq"))
    if any(mq is None and (adeguato or totale is None) for adeguato, mq in misure) or all(mq is None for _, mq in misure):
        return None  # nessun lotto misurato: lo 0% sarebbe un dato inventato
    totale = max(totale or Decimal(0), sum((mq for _, mq in misure if mq is not None), Decimal(0)))
    if totale <= 0:
        return None
    adeguata = sum((mq for adeguato, mq in misure if adeguato), Decimal(0))
    return (adeguata * 100 / totale).quantize(Decimal("0.01"), ROUND_HALF_UP)


def percentuale_adeguata(struttura: Any, lotti: Iterable[Any] = ()) -> Decimal | None:
    """% di superficie adeguata: quella scritta dall'ufficio, altrimenti calcolata dai lotti."""
    dichiarata = _dec(campo(struttura, "percentuale"))
    return dichiarata if dichiarata is not None else percentuale_dai_lotti(struttura, lotti)


def attivita_della_struttura(struttura: Any, attivita: Iterable[Any]) -> list[Any]:
    """Attività soggette non cessate della sede; per un padiglione valutato da solo, le sue e quelle senza padiglione."""
    pad = campo(struttura, "padiglione_id")
    return [a for a in _valide(attivita)
            if campo(a, "sede_id") == campo(struttura, "sede_id") and campo(a, "stato") != "cessata"
            and (pad is None or campo(a, "padiglione_id") in (None, pad))]  # fmt: skip


def _ha_titolo(struttura: Any, attivita: Iterable[Any]) -> bool:
    """SCIA finale, oppure SCIA/DIA/CPI: per ospedali e ambulatori quello dell'attività 68 (il CPI della sola centrale
    termica non riguarda la struttura), per le altre strutture di un'attività qualsiasi."""
    if campo(struttura, "data_scia_finale") is not None:
        return True
    sanitaria = campo(struttura, "tipologia") != ALTRA
    return any(campo(a, "tipo_permesso") in _TITOLI and (not sanitaria or campo(a, "numero") == 68)
               for a in attivita_della_struttura(struttura, attivita))  # fmt: skip


def _it(n: Any) -> str:
    return f"{Decimal(str(n)).normalize():f}".replace(".", ",")


def incoerenze(struttura: Any, *, lotti: Iterable[Any] = (), attivita: Iterable[Any] = (), scadenze_legge: Iterable[Any] = (),
               posti_letto_sede: int | None = None, oggi: date | None = None) -> list[dict[str, str]]:  # fmt: skip
    """Segnalazioni [{"codice", "messaggio"}] fra ciò che l'ufficio ha dichiarato e gli altri dati."""
    oggi = oggi or date.today()
    lotti, scadenze_legge = _valide(lotti), list(scadenze_legge)
    stato, tipologia, step = campo(struttura, "stato"), campo(struttura, "tipologia"), _step(struttura)
    uscita: list[dict[str, str]] = []

    def segnala(codice: str, messaggio: str) -> None:
        uscita.append({"codice": codice, "messaggio": messaggio})

    if stato == "Adeguata":
        if not _ha_titolo(struttura, attivita):
            segnala("adeguata_senza_scia", "Adeguata, ma manca la SCIA finale e nessuna attività della sede ha SCIA o CPI"
                    + ("" if tipologia == ALTRA else " per la struttura sanitaria (att. 68)"))  # fmt: skip
        aperti = [str(campo(x, "nome")) for x in lotti if not campo(x, "adeguato")]
        if aperti:
            segnala("adeguata_lotti_aperti", f"Adeguata, ma con lotti ancora da adeguare: {', '.join(aperti)}")

    applicabili = scadenze_di(struttura, scadenze_legge)
    passate = [s for s in applicabili if s["scadenza"] < oggi and s["step"] != STEP_ADEMPIMENTO]
    if passate and step is None:
        segnala("step_mancante", "Step raggiunto non indicato, con scadenze di legge già passate")
    if stato == "Allineata" and step is not None:
        mancanti = [s for s in passate if not s["raggiunta"]]
        if mancanti:
            u = mancanti[-1]
            segnala("allineata_step_scaduto", f"Allineata, ma lo step {u['step']} è scaduto il {u['scadenza']:%d/%m/%Y} "
                    f"e lo step raggiunto è {step}")  # fmt: skip

    percentuale = percentuale_adeguata(struttura, lotti)
    if campo(struttura, "percorso") == PER_LOTTI and percentuale is not None:
        # richiesta dagli step già scaduti o dichiarati raggiunti
        richieste = [s for s in applicabili if s["percentuale"] and (s["scadenza"] < oggi or s["raggiunta"])]
        r = max(richieste, key=lambda s: s["percentuale"], default=None)
        if r is not None and percentuale < r["percentuale"]:
            segnala("percentuale_insufficiente", f"Superficie adeguata {_it(percentuale)}%: per lo step {r['step']} serve "
                    f"almeno il {r['percentuale']}%")  # fmt: skip
    dichiarata, calcolata = _dec(campo(struttura, "percentuale")), percentuale_dai_lotti(struttura, lotti)
    if dichiarata is not None and calcolata is not None and abs(dichiarata - calcolata) > 1:
        segnala("percentuale_diversa", f"Superficie adeguata scritta {_it(dichiarata)}%, dai lotti {_it(calcolata)}%")

    if tipologia == OSPEDALE:
        posti = campo(struttura, "posti_letto")
        posti = posti_letto_sede if posti is None else posti
        if posti is not None and posti < POSTI_LETTO_OSPEDALE:
            segnala("pochi_posti_letto", f"Tipologia «{OSPEDALE}», ma i posti letto sono {posti}")
    mq = _dec(campo(struttura, "superficie_mq"))
    if tipologia in (AMB_GRANDE, AMB_PICCOLO) and mq is not None:
        giusta = AMB_GRANDE if mq > 1000 else AMB_PICCOLO if mq > 500 else None
        if giusta is None:
            segnala("ambulatorio_piccolo", f"Tipologia «{tipologia}», ma la superficie è {_it(mq)} m² (non oltre 500)")
        elif giusta != tipologia:
            segnala("tipologia_superficie", f"Tipologia «{tipologia}», ma la superficie è {_it(mq)} m²: «{giusta}»")
    return uscita


def situazione(struttura: Any, *, lotti: Iterable[Any] = (), attivita: Iterable[Any] = (), scadenze_legge: Iterable[Any] = (),
               posti_letto_sede: int | None = None, oggi: date | None = None) -> dict[str, Any]:  # fmt: skip
    """Percentuale, scadenze e incoerenze della struttura in un colpo solo. `lotti`: solo quelli della struttura."""
    lotti, attivita, scadenze_legge = list(lotti), list(attivita), list(scadenze_legge)
    return {
        "percentuale": percentuale_adeguata(struttura, lotti),
        "scadenze": scadenze_di(struttura, scadenze_legge),
        "prossima": prossima(struttura, scadenze_legge, oggi),
        "scadute": scadute_non_raggiunte(struttura, scadenze_legge, oggi),
        "incoerenze": incoerenze(struttura, lotti=lotti, attivita=attivita, scadenze_legge=scadenze_legge,
                                 posti_letto_sede=posti_letto_sede, oggi=oggi),
    }  # fmt: skip
