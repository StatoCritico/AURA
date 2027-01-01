"""Giornale dei lavori (BIM → Cantiere).

**Norma**: D.Lgs. 31 marzo 2023, n. 36, allegato II.14, articolo 12 «Documenti contabili» (testo vigente dal
31/12/2024 su Normattiva, letto il 24/12/2026):
- comma 1: lo tengono il direttore dei lavori o, se delegati, i direttori operativi o gli ispettori di cantiere; i
  documenti si firmano contestualmente alla compilazione rispettando la cronologia di inserimento;
- comma 1, lettera a), numeri 1-10: che cosa si annota per ciascun giorno, almeno ([CONTENUTI]);
- comma 4: se ha delegato, il direttore dei lavori verifica le annotazioni e aggiunge osservazioni, prescrizioni e
  avvertenze, con data e firma, di seguito all'ultima annotazione;
- comma 9: con i metodi e strumenti di gestione informativa digitale (art. 43 del codice) i documenti contabili sono
  interoperabili con i modelli: per questo le lavorazioni possono indicare i GUID degli elementi;
- comma 10: contabilità digitale con formati aperti, autenticità, sicurezza e provenienza dei dati.
L'articolo 14 del D.M. 7 marzo 2018, n. 49 (linee guida sotto il codice del 2016) elencava gli stessi contenuti: può
interessare i contratti di quel regime.

**Scelte di AURA** (non dettate dalla norma): una pagina per giorno e per contratto; numero progressivo per contratto,
rettifiche comprese; una pagina chiusa non cambia più, si aggiunge una rettifica che la richiama con il motivo; alla
chiusura si registra l'impronta SHA-256 del contenuto. La chiusura in AURA NON è una firma digitale: la stampa ha lo
spazio per le firme."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any

NORMA = "D.Lgs. 36/2023, allegato II.14, art. 12, comma 1, lettera a)"

RUOLI = {"direttore_lavori": "Direttore dei lavori", "direttore_operativo": "Direttore operativo", "ispettore_cantiere": "Ispettore di cantiere"}
DELEGATI = ("direttore_operativo", "ispettore_cantiere")

# numero della lettera a) -> campo della pagina
CONTENUTI = {
    1: ("lavorazioni", "Ordine, modo e attività con cui progrediscono le lavorazioni"),
    2: ("operai", "Qualifica e numero degli operai impiegati"),
    3: ("mezzi", "Attrezzatura tecnica impiegata"),
    4: ("forniture", "Provviste fornite dall'esecutore, con le fatture quietanzate"),
    5: ("annotazioni.circostanze", "Circostanze e avvenimenti che possono influire sui lavori"),
    6: ("disposizioni", "Disposizioni e ordini di servizio del RUP e del direttore dei lavori"),
    7: ("annotazioni.relazioni_rup", "Relazioni indirizzate al RUP"),
    8: ("annotazioni.verbali", "Processi verbali di accertamento di fatti o di esperimento di prove"),
    9: ("annotazioni.contestazioni", "Contestazioni, sospensioni e riprese dei lavori"),
    10: ("annotazioni.varianti", "Varianti ritualmente disposte, modifiche o aggiunte ai prezzi"),
}
# annotazioni facoltative della pagina; infortuni e andamento sono nel n. 4, idrometria e terreni nel n. 5
ANNOTAZIONI = {
    "circostanze": CONTENUTI[5][1], "idrometria": "Osservazioni idrometriche", "terreni": "Natura dei terreni e particolarità utili",
    "infortuni": "Eventi infortunistici", "andamento": "Altro sull'andamento tecnico ed economico dei lavori",
    "relazioni_rup": CONTENUTI[7][1], "verbali": CONTENUTI[8][1], "contestazioni": CONTENUTI[9][1], "varianti": CONTENUTI[10][1],
}  # fmt: skip

CAMPI = ("data", "sede_id", "meteo", "temperatura_min", "temperatura_max", "operai", "mezzi", "lavorazioni", "forniture", "disposizioni",
         "osservazioni", "annotazioni", "compilato_da", "ruolo_compilatore")  # fmt: skip


class PaginaNonValida(ValueError):
    pass


def _semplice(v: Any) -> Any:
    if isinstance(v, datetime | date):
        return v.isoformat()
    return format(v, ".1f") if isinstance(v, Decimal | float) else v


def impronta(pagina, allegati: list) -> str:
    """SHA-256 del contenuto della pagina e degli allegati: se cambia qualcosa dopo la chiusura si vede."""
    dati = {c: _semplice(getattr(pagina, c)) for c in ("contratto_id", "progressivo", "rettifica_di", "motivo_rettifica", *CAMPI)}
    dati["temperatura_min"], dati["temperatura_max"] = (
        None if v is None else format(Decimal(str(v)), ".1f") for v in (pagina.temperatura_min, pagina.temperatura_max))  # fmt: skip
    dati["chiuso_da"], dati["chiuso_il"] = pagina.chiuso_da, _semplice(pagina.chiuso_il)
    dati["allegati"] = sorted([a.nome, a.sha256] for a in allegati)
    return hashlib.sha256(json.dumps(dati, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def da_completare(pagina) -> list[str]:
    """Che cosa manca per chiudere. Un giorno senza lavori si chiude lo stesso, ma va detto (osservazioni,
    sospensione, circostanze): la pagina vuota non si chiude."""
    mancano = []
    if not (pagina.compilato_da or "").strip():
        mancano.append("chi tiene il giornale")
    if pagina.ruolo_compilatore not in RUOLI:
        mancano.append("il ruolo di chi tiene il giornale (direttore dei lavori, direttore operativo, ispettore di cantiere)")
    note = [pagina.osservazioni, pagina.disposizioni, *(pagina.annotazioni or {}).values()]
    if not pagina.lavorazioni and not any((n or "").strip() for n in note):
        mancano.append("le lavorazioni del giorno (o un'annotazione che dica perché non ce ne sono)")
    return mancano


def avvisi(pagina, ultima: date | None) -> list[str]:
    """Osservazioni che non impediscono di salvare."""
    testi = []
    if ultima and pagina.data < ultima and not pagina.rettifica_di:
        testi.append(f"La data è anteriore all'ultima pagina ({ultima:%d/%m/%Y}): il giornale segue l'ordine cronologico (art. 12, c. 1)")
    if pagina.lavorazioni and not pagina.operai:
        testi.append("Ci sono lavorazioni ma nessun operaio (art. 12, c. 1, lett. a, n. 2)")
    if not (pagina.meteo or "").strip():
        testi.append("Mancano le osservazioni meteorologiche (art. 12, c. 1, lett. a, n. 5)")
    return testi


def proposta(precedente) -> dict[str, Any]:
    """Quello che di solito resta uguale il giorno dopo: operai, mezzi, chi tiene il giornale. È una proposta da
    confermare: le lavorazioni e il tempo non si copiano mai."""
    if precedente is None:
        return {"da_pagina": None, "da_data": None, "operai": [], "mezzi": [], "compilato_da": None, "ruolo_compilatore": None, "sede_id": None}
    return {"da_pagina": precedente.progressivo, "da_data": precedente.data.isoformat(), "operai": precedente.operai or [],
            "mezzi": precedente.mezzi or [], "compilato_da": precedente.compilato_da,
            "ruolo_compilatore": precedente.ruolo_compilatore, "sede_id": precedente.sede_id}  # fmt: skip


# --- stampa ------------------------------------------------------------------------------------------


def _gradi(v: Any) -> str:
    return "" if v is None else f"{Decimal(str(v)):.1f}".replace(".", ",") + " °C"


def _gruppi(impronta_: str) -> str:
    """L'impronta a gruppi di 16: senza spazi non va a capo e la tabella esce dalla pagina."""
    return " ".join(impronta_[i : i + 16] for i in range(0, len(impronta_), 16))


def _giorno(d: date | datetime | None) -> str:
    return "" if d is None else d.strftime("%d/%m/%Y %H:%M" if isinstance(d, datetime) else "%d/%m/%Y")


def sezioni(pagine: list[tuple[Any, list, int | None]], segnalazioni: dict[str, list[dict[str, Any]]] | None = None) -> list[dict[str, Any]]:
    """Le pagine nella forma di common/relazioni.html_relazione. [pagine]: (pagina, allegati, numero rettificato). [segnalazioni]: quelle
    nate da ogni pagina (giornale_segnalazioni.di_pagine), solo se chi stampa le vuole: non fanno parte della pagina né dell'impronta."""
    risultato = []
    for p, allegati, rettificata in pagine:
        titolo = f"Pagina n. {p.progressivo} – {_giorno(p.data)}"
        if p.rettifica_di:
            titolo += f" – Rettifica della pagina n. {rettificata}"
        if p.stato != "chiuso":
            titolo += " – BOZZA, pagina non chiusa"
        testi = []
        if p.motivo_rettifica:
            testi.append(f"Motivo della rettifica: {p.motivo_rettifica}")
        tempo = [x for x in (p.meteo, f"min {_gradi(p.temperatura_min)}" if p.temperatura_min is not None else None,
                             f"max {_gradi(p.temperatura_max)}" if p.temperatura_max is not None else None) if x]  # fmt: skip
        testi.append("Condizioni meteorologiche: " + (", ".join(tempo) or "non annotate"))
        tabelle = [
            {"titolo": CONTENUTI[1][1], "intestazioni": ["Lavorazione", "Luogo", "Elementi del modello"],
             "righe": [[x.get("testo"), x.get("luogo"), ", ".join(e.get("guid", "") for e in x.get("elementi") or [])] for x in p.lavorazioni or []]
             or [["Nessuna lavorazione annotata", "", ""]]},
            {"titolo": CONTENUTI[2][1], "intestazioni": ["Impresa", "Qualifica", "Numero"],
             "righe": [[x.get("impresa"), x.get("qualifica"), x.get("numero")] for x in p.operai or []] or [["Nessuno annotato", "", ""]]},
            {"titolo": CONTENUTI[3][1], "intestazioni": ["Impresa", "Attrezzatura", "Numero"],
             "righe": [[x.get("impresa"), x.get("descrizione"), x.get("numero")] for x in p.mezzi or []] or [["Nessuna annotata", "", ""]]},
        ]  # fmt: skip
        altre = [(CONTENUTI[4][1], p.forniture), (CONTENUTI[6][1], p.disposizioni),
                 *[(etichetta, (p.annotazioni or {}).get(k)) for k, etichetta in ANNOTAZIONI.items()], ("Osservazioni", p.osservazioni)]  # fmt: skip
        if righe := [[a, b] for a, b in altre if (b or "").strip()]:
            tabelle.append({"titolo": "Annotazioni", "intestazioni": ["Voce", "Testo"], "righe": righe})
        if allegati:
            tabelle.append({"titolo": "Allegati", "intestazioni": ["File", "Impronta SHA-256"], "righe": [[a.nome, _gruppi(a.sha256)] for a in allegati]})
        if nate := (segnalazioni or {}).get(p.id):
            tabelle.append({"titolo": f"Segnalazioni aperte da questa pagina, con lo stato al {date.today():%d/%m/%Y} (non fanno parte della pagina)",
                            "intestazioni": ["Numero", "Stato", "Nata da", "Titolo"],
                            "righe": [[s["numero"], s["stato"], s["parte_nome"], s["titolo"]] for s in nate]})  # fmt: skip
        firme = [["Compilato da", f"{p.compilato_da or ''} ({RUOLI.get(p.ruolo_compilatore, 'ruolo non indicato')})", ""]]
        if p.stato == "chiuso":
            firme.append(["Chiusa in AURA", f"{p.chiuso_da} il {_giorno(p.chiuso_il)}", f"SHA-256 {_gruppi(p.impronta or '')}"])
        if p.dl_verificato_il:
            firme.append(["Verifica del direttore dei lavori (art. 12, c. 4)", f"{p.dl_nome or p.dl_verificato_da} il {_giorno(p.dl_verificato_il)}",
                          p.dl_osservazioni or "Nessuna osservazione"])  # fmt: skip
        elif p.ruolo_compilatore in DELEGATI:
            firme.append(["Verifica del direttore dei lavori (art. 12, c. 4)", "da eseguire", ""])
        firme.append(["Firma", "", ""])
        tabelle.append({"titolo": "Compilazione e firme", "intestazioni": ["Voce", "Chi e quando", "Note"], "righe": firme})
        risultato.append({"titolo": titolo, "testo": "\n".join(testi), "tabelle": tabelle})
    return risultato
