"""Albero dell'adeguamento antincendio: ambiti → sedi → strutture del documento e attività soggette, con lo stato.

Logica pura: riceve le righe già lette e non interroga il database.

- La struttura del documento è l'attività sanitaria (n. 68) della sede: se c'è anche l'attività 68 censita stanno
  nello stesso ramo e si contano una volta. Senza, la struttura si vede lo stesso, con l'avviso «attività 68 non
  censita» quando la tipologia la richiede.
- Lo stato di un ramo è il peggiore fra quelli dei figli, nell'ordine di [STATI]. Per una struttura è il peggiore fra
  lo stato dichiarato dall'ufficio, che resta visibile così com'è, e quello del permesso dell'attività 68.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from typing import Any

from common.patrimonio.in_costruzione import segnata
from common.prevenzione_incendi import calcoli as C
from common.prevenzione_incendi import strategia as S

SANITARIA = 68  # Allegato I del D.P.R. 151/2011: strutture sanitarie
GIORNI = 180

SCADUTA, NON_ALLINEATA, IN_SCADENZA, IN_ADEGUAMENTO, SENZA_DATA, IN_PROGETTO, IN_REGOLA, NON_SOGGETTA = (
    "scaduta", "non_allineata", "in_scadenza", "in_adeguamento", "senza_data", "in_progetto", "in_regola", "non_soggetta")  # fmt: skip
# dal peggiore al migliore
STATI: dict[str, str] = {
    SCADUTA: "Scaduta", NON_ALLINEATA: "Non allineata", IN_SCADENZA: "In scadenza", IN_ADEGUAMENTO: "In adeguamento",
    SENZA_DATA: "Senza data", IN_PROGETTO: "In progetto", IN_REGOLA: "In regola", NON_SOGGETTA: "Non soggetta",
}  # fmt: skip
_GRAVITA = {k: i for i, k in enumerate(STATI)}

# stato dichiarato della struttura (strategia.STATI) → stato dell'albero
DA_DICHIARATO = {
    "Adeguata": IN_REGOLA, "Allineata": IN_REGOLA, "Prossima all'allineamento": IN_ADEGUAMENTO,
    "Parzialmente adeguata": IN_ADEGUAMENTO, "Lavori in corso": IN_ADEGUAMENTO,
    "Non allineata": NON_ALLINEATA, "Non soggetta": NON_SOGGETTA,
}  # fmt: skip
# tipologie che superano le soglie dell'attività 68 (25 posti letto, 500 m²)
CON_ATTIVITA_68 = frozenset({S.OSPEDALE, S.AMB_GRANDE, S.AMB_PICCOLO})


def peggiore(stati: Iterable[str | None]) -> str | None:
    return min((s for s in stati if s), key=_GRAVITA.__getitem__, default=None)


def stato_scadenza(scadenza: date | None, oggi: date, giorni: int = GIORNI) -> str:
    if scadenza is None:
        return SENZA_DATA
    if scadenza < oggi:
        return SCADUTA
    return IN_SCADENZA if scadenza <= oggi + timedelta(days=giorni) else IN_REGOLA


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def _numero(v) -> float | None:
    return float(v) if v is not None else None


def _attivita(riga, voce, padiglioni: dict[int, str], oggi: date, giorni: int) -> dict[str, Any]:
    rinnovo = riga.prossimo_rinnovo or C.prossimo_rinnovo(
        data_scia=riga.data_scia, data_rinnovo=riga.data_rinnovo, anni=voce.rinnovo_anni or C.anni_rinnovo(voce.numero))
    return {
        "id": riga.id, "numero": voce.numero, "codice": voce.codice, "categoria": voce.categoria,
        "attivita": voce.descrizione, "descrizione": riga.descrizione, "padiglione_id": riga.padiglione_id,
        "padiglione": padiglioni.get(riga.padiglione_id), "sanitaria": voce.numero == SANITARIA,
        "tipo_permesso": riga.tipo_permesso, "data_scia": _iso(riga.data_scia), "data_rinnovo": _iso(riga.data_rinnovo),
        "prossimo_rinnovo": _iso(rinnovo),
        "stato": IN_PROGETTO if riga.stato == "in progetto" else stato_scadenza(rinnovo, oggi, giorni),
    }  # fmt: skip


def _struttura(riga, padiglioni: dict[int, str], esito: dict[str, Any]) -> dict[str, Any]:
    def legge(s: dict | None) -> dict | None:
        return {"step": s["step"], "scadenza": _iso(s["scadenza"]), "requisito": s["requisito"]} if s else None

    return {
        "id": riga.id, "denominazione": riga.denominazione, "padiglione_id": riga.padiglione_id,
        "padiglione": padiglioni.get(riga.padiglione_id), "sanitaria": True, "tipologia": riga.tipologia,
        "stato_dichiarato": riga.stato, "step": riga.step_raggiunto,
        "percentuale": _numero(esito.get("percentuale")),
        "prossima_legge": legge(esito.get("prossima")), "scaduta_legge": legge((esito.get("scadute") or [None])[-1]),
        "prossimo_rinnovo": _iso(riga.prossima_scadenza), "avvisi": [i["messaggio"] for i in esito.get("incoerenze") or ()],
        "attivita": None,
    }  # fmt: skip


def _unisci(strutture: list[dict], sanitarie: list[dict]) -> list[dict]:
    """Mette ogni attività 68 nella sua struttura (stesso padiglione, poi quella dell'intera sede, poi la prima
    libera). Restituisce le attività 68 rimaste senza struttura."""
    sole = []
    for a in sanitarie:
        libere = [s for s in strutture if s["attivita"] is None]
        scelta = (next((s for s in libere if a["padiglione_id"] and s["padiglione_id"] == a["padiglione_id"]), None)
                  or next((s for s in libere if s["padiglione_id"] is None), None)
                  or next(iter(libere), None))  # fmt: skip
        if scelta is None:
            sole.append(a)
        else:
            scelta["attivita"] = a
    return sole


def _stato_struttura(s: dict, ha_68: bool, oggi: date, giorni: int) -> None:
    a = s["attivita"]
    permesso = a["stato"] if a else None
    if s["prossimo_rinnovo"] and (a is None or a["stato"] == SENZA_DATA):  # la data scritta sulla struttura
        permesso = stato_scadenza(date.fromisoformat(s["prossimo_rinnovo"]), oggi, giorni)
    elif a and a["prossimo_rinnovo"]:
        s["prossimo_rinnovo"] = a["prossimo_rinnovo"]
    s["stato"] = peggiore((DA_DICHIARATO.get(s["stato_dichiarato"], SENZA_DATA), permesso))
    s["attivita_68_mancante"] = (not ha_68 and s["tipologia"] in CON_ATTIVITA_68 and s["stato_dichiarato"] != "Non soggetta")


def _conteggio(nodi: list[dict]) -> dict[str, Any]:
    stati = dict.fromkeys(STATI, 0)
    for n in nodi:
        stati[n["stato"]] += 1
    return {"totale": len(nodi), "stati": {k: v for k, v in stati.items() if v}}


def conteggi(sedi: list[dict]) -> dict[str, Any]:
    """Sanitarie (le strutture e le attività 68 senza struttura) e altre attività."""
    nodi = [n for s in sedi for n in (*s["strutture"], *s["attivita"])]
    return {"sedi": len(sedi), "sanitarie": _conteggio([n for n in nodi if n["sanitaria"]]),
            "altre": _conteggio([n for n in nodi if not n["sanitaria"]])}  # fmt: skip


def costruisci(*, ambiti, sedi, padiglioni, attivita, strutture, valuta: Callable[[Any], dict[str, Any]],
               oggi: date | None = None, giorni: int = GIORNI, tutte: bool = False) -> dict[str, Any]:  # fmt: skip
    """L'albero. [attivita]: coppie (riga della sede, voce dell'Allegato I). [valuta]: per una struttura,
    il risultato di adeguamento_calcoli.situazione. [tutte]: anche gli edifici in uso senza attività né strutture."""
    oggi = oggi or date.today()
    nomi = {p.id: " – ".join(v for v in (p.codice, p.nome) if v) for p in padiglioni}
    per_sede: dict[int, list] = defaultdict(list)
    for riga, voce in attivita:
        if riga.stato != "cessata":
            per_sede[riga.sede_id].append(_attivita(riga, voce, nomi, oggi, giorni))
    strutture_sede: dict[int, list] = defaultdict(list)
    for r in sorted(strutture, key=lambda r: (r.ordine is None, r.ordine or 0, r.denominazione or "")):
        strutture_sede[r.sede_id].append(_struttura(r, nomi, valuta(r)))
    rami: dict[int, list] = defaultdict(list)
    for sede in sorted(sedi, key=lambda s: s.codice):
        att, strut = per_sede.get(sede.id, []), strutture_sede.get(sede.id, [])
        if not att and not strut and not (tutte and sede.tipo == "edificio" and not sede.dismessa):
            continue
        att.sort(key=lambda a: (not a["sanitaria"], a["codice"], a["id"]))
        sanitarie = [a for a in att if a["sanitaria"]]
        sole = _unisci(strut, sanitarie)
        for s in strut:
            _stato_struttura(s, bool(sanitarie), oggi, giorni)
        rami[sede.ambito_id].append({
            "id": sede.id, "codice": sede.codice, "denominazione": sede.denominazione, "dismessa": bool(sede.dismessa),
            "in_costruzione": segnata(sede),
            "stato": peggiore(n["stato"] for n in (*strut, *att)),
            "strutture": strut, "attivita": [*sole, *(a for a in att if not a["sanitaria"])]})  # fmt: skip
    uscita = [{"id": a.id, "numero": a.numero, "nome": a.nome, "stato": peggiore(s["stato"] for s in rami[a.id]),
               "conteggi": conteggi(rami[a.id]), "sedi": rami[a.id]}
              for a in sorted(ambiti, key=lambda a: a.numero) if rami.get(a.id)]  # fmt: skip
    return {"oggi": oggi.isoformat(), "giorni": giorni, "stati": [{"chiave": k, "etichetta": v} for k, v in STATI.items()],
            "ambiti": uscita, "totali": conteggi([s for a in uscita for s in a["sedi"]])}  # fmt: skip
