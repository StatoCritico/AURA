"""Energia – importazione da CSV (23/12/2026).

Un CSV si può caricare ovunque si carica un foglio di calcolo, in due forme:
- il foglio dell'ufficio salvato in CSV: lo leggono gli stessi importatori dei file Excel (importa.leggi_fogli);
- il **CSV di AURA**, uno per tabella: colonna «tabella» (es. energia_ape), poi le colonne con il nome che hanno nella
  griglia (o il loro nome tecnico). La sede si scrive con il codice nella colonna «sede», il padiglione in «padiglione»; per gli
  impianti senza sede «luogo» e «ambito». Le colonne che mancano non cambiano. Il modello vuoto si scarica dall'app.

I consumi hanno la loro strada (importa_forniture.leggi_consumi) perché si agganciano ai contatori.
"""

from __future__ import annotations

from typing import Any

from common.energia.importa import Fogli, Importatore, RigaImportata, intestazioni, norma

SEDE, PADIGLIONE, LUOGO, AMBITO = "sede", "padiglione", "luogo", "ambito"
CONSUMI = "energia_consumi"
# tabelle importabili e colonne che riconoscono la riga già presente (aggiorna invece di duplicare)
CHIAVI: dict[str, tuple[str, ...]] = {
    "energia_ape": ("sede_id", "descrizione", "data_redazione"),  # con il codice SACE conta quello
    "energia_diagnosi": ("sede_id", "descrizione", "data_redazione", "revisione", "data_revisione"),
    "energia_clienti_nascosti": ("riferimento_sede", "uso", "comune"),
    "energia_interventi": ("struttura", "intervento", "anno"),
    "energia_impianti": ("tipo", "denominazione"),
    "energia_contatori": ("vettore", "codice"),
    "energia_codici_sede": ("fonte", "riferimento"),
    "energia_officine": ("denominazione",),
    "energia_cer": ("denominazione",),
    "energia_convenzioni": ("nome", "lotto"),
}
NOMI = {
    "energia_ape": "APE", "energia_diagnosi": "Diagnosi energetiche", "energia_clienti_nascosti": "Clienti finali nascosti",
    "energia_interventi": "Interventi di efficientamento", "energia_impianti": "Impianti (fotovoltaico, cogenerazione…)",
    "energia_contatori": "Contatori", "energia_codici_sede": "Codici vecchi delle sedi", "energia_officine": "Officine elettriche",
    "energia_cer": "Comunità energetiche", "energia_convenzioni": "Convenzioni di fornitura",
}  # fmt: skip


def _colonne(tabella: str) -> list[dict[str, Any]]:
    """Colonne che un CSV può riempire: niente colonne di sistema o in sola lettura né riferimenti ad altre righe (id)."""
    from common.patrimonio import tabelle as T

    return [c for c in T.descrivi(tabella) if not c["sistema"] and (not c["sola_lettura"] or c["campo"] in CHIAVI[tabella]) and c["tipo"] not in ("rif", "json") and c["campo"] != "id" and not (tabella == "energia_impianti" and c["campo"] == "riferimento_sede")]  # lo scrive l'importazione


def _riferimenti(tabella: str) -> set[str]:
    from common.patrimonio import tabelle as T

    return {c["campo"] for c in T.descrivi(tabella)} & {"sede_id", "padiglione_id"}


def tabelle() -> dict[str, tuple[str, str]]:
    """Tabelle importabili: {nome: (scheda, nome per l'utente)}."""
    from common.energia import registro as R

    return {t: (R.tabelle()[t].scheda, NOMI[t]) for t in CHIAVI}


def titoli(tabella: str) -> list[str]:
    """Intestazione del CSV di AURA."""
    rif = _riferimenti(tabella)
    fisse = ["tabella", *([SEDE] if "sede_id" in rif else []), *([PADIGLIONE] if "padiglione_id" in rif else []),
             *([LUOGO, AMBITO] if tabella == "energia_impianti" else [])]  # fmt: skip
    if tabella == CONSUMI:
        return ["tabella", "vettore", "codice", "anno", "mese", "consumo", "f1", "f2", "f3", "reattiva", "potenza_max", "costo"]
    # un'etichetta uguale a una colonna fissa o ripetuta: si usa il nome tecnico
    viste = {norma(x) for x in fisse}
    uscita = []
    for c in _colonne(tabella):
        e = c["etichetta"] if norma(c["etichetta"]) not in viste else c["campo"]
        viste.add(norma(e))
        uscita.append(e)
    return fisse + uscita


def _campi(tabella: str) -> dict[str, str]:
    """Intestazione (normalizzata) → colonna: vale sia il nome tecnico sia quello della griglia."""
    fissi = {"tabella", SEDE, PADIGLIONE, LUOGO, AMBITO}
    uscita: dict[str, str] = {}
    for c in _colonne(tabella):
        for k in (c["campo"], norma(c["etichetta"])):
            if k not in fissi:
                uscita.setdefault(k, c["campo"])
    return uscita


def righe(fogli: Fogli, tabella: str):
    """(foglio, numero di riga, {intestazione: valore}) delle righe della tabella."""
    for nome, contenuto in fogli.items():
        if (trovata := intestazioni(contenuto, {"tabella"}, 1)) is None:
            continue
        i, col = trovata
        for n, r in enumerate(contenuto[i + 1:], start=i + 2):
            if norma(r[col["tabella"]] if col["tabella"] < len(r) else None) == tabella:
                yield nome, n, {k: r[j] for k, j in col.items() if j < len(r) and r[j] not in (None, "")}


def _leggi(fogli: Fogli, tabella: str) -> list[RigaImportata]:
    campi, rif = _campi(tabella), _riferimenti(tabella)
    uscita: list[RigaImportata] = []
    ignote_dette = False
    for nome, n, r in righe(fogli, tabella):
        valori = {campi[k]: v for k, v in r.items() if k in campi}
        if "sede_id" in rif:
            valori["sede_codice"] = r.get(SEDE)
        if "padiglione_id" in rif:
            valori["padiglione_codice"] = r.get(PADIGLIONE)
        avvisi = []
        ignote = [k for k in r if k not in campi and k not in ("tabella", SEDE, PADIGLIONE, LUOGO, AMBITO)]
        if ignote and not ignote_dette:
            avvisi.append(f"Colonne non riconosciute, non importate: {', '.join(ignote)}")
            ignote_dette = True
        uscita.append(RigaImportata(tabella, valori, _chiave(tabella, valori), f"{nome} riga {n}", avvisi,
                                    luoghi=tuple(x.strip() for x in str(r.get(LUOGO) or "").split("|") if x.strip()),
                                    ambito=str(r[AMBITO]) if r.get(AMBITO) else None))  # fmt: skip
    return uscita


def _chiave(tabella: str, valori: dict[str, Any]) -> tuple[str, ...]:
    if tabella == "energia_diagnosi":  # come in edifici.py: ciò che manca nel file non serve a riconoscere la riga
        date = ("data_redazione",) if valori.get("data_redazione") else ()
        revisione = ("revisione", "data_revisione") if valori.get("revisione") or valori.get("data_revisione") else ()
        return ("sede_id", "descrizione", *date, *revisione)
    return ("codice_sace",) if tabella == "energia_ape" and valori.get("codice_sace") else CHIAVI[tabella]


def importatori() -> list[Importatore]:
    return [Importatore(f"csv_{t}", f"CSV di AURA: {nome}", scheda, lambda f, t=t: next(righe(f, t), None) is not None,
                        lambda f, t=t: _leggi(f, t)) for t, (scheda, nome) in tabelle().items()]  # fmt: skip
