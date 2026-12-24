"""Affitti – documenti (24/12/2026): quali modelli si usano da ogni tabella e i dati con cui nascono già compilati.

I modelli sono nel pacchetto pacchetto/aura_affitti (codici AFFITTI_…) e si importano da Amministrazione → Pacchetti: qui solo
le regole, senza HTTP. Il documento è un normale atto libero: si completa e si corregge nell'editor di Atti.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from common.affitti import analisi as A
from common.affitti import calcoli as C
from common.affitti import modelli as M

PREFISSO = "AFFITTI_"
MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre")
_ATT, _PAS = "affitti_attive", "affitti_passive"

# codice -> (titolo, tabelle da cui si crea con i dati già compilati)
DOCUMENTI: dict[str, tuple[str, tuple[str, ...]]] = {
    "AFFITTI_DISDETTA_LOCATORE": ("Disdetta dell'ente locatore", (_ATT,)),
    "AFFITTI_RECESSO_CONDUTTORE": ("Disdetta o recesso dell'ente conduttore", (_PAS,)),
    "AFFITTI_SOLLECITO": ("Sollecito e messa in mora", (_ATT,)),
    "AFFITTI_ISTAT": ("Aggiornamento ISTAT del canone", (_ATT,)),
    "AFFITTI_RIMBORSO_SPESE": ("Rimborso delle spese condominiali", (_ATT,)),
    "AFFITTI_CONTRATTO_ATTIVA": ("Contratto di locazione attiva, uso diverso", (_ATT,)),
    "AFFITTI_CONTRATTO_ABITATIVO": ("Contratto di locazione attiva, uso abitativo", (_ATT,)),
    "AFFITTI_CONTRATTO_FONDO": ("Contratto di affitto di fondo rustico", (_ATT,)),
    "AFFITTI_CONTRATTO_PASSIVA": ("Contratto di locazione passiva, uso diverso", (_PAS,)),
    "AFFITTI_VERBALE_CONSEGNA": ("Verbale di consegna o riconsegna", (_ATT, _PAS)),
    "AFFITTI_CONGRUITA": ("Richiesta di congruità", (_ATT, _PAS, "affitti_aste")),
    "AFFITTI_PRELAZIONE": ("Comunicazione per la prelazione", (_ATT,)),
    "AFFITTI_DETERMINA": ("Determinazione per locazioni e aste", (_ATT, _PAS, "affitti_aste")),
    "AFFITTI_AUTORIZZAZIONE_REGIONE": ("Autorizzazione regionale alla vendita", ("affitti_aste",)),
    "AFFITTI_INTERESSE_CULTURALE": ("Verifica dell'interesse culturale", ("affitti_aste",)),
    "AFFITTI_AVVISO_ASTA": ("Avviso d'asta", ("affitti_aste",)),
    "AFFITTI_DOMANDA_ASTA": ("Domanda di partecipazione all'asta", ("affitti_aste",)),
    "AFFITTI_OFFERTA_ASTA": ("Offerta economica", ("affitti_aste",)),
    "AFFITTI_VERBALE_ASTA": ("Verbale dell'asta", ("affitti_aste",)),
    "AFFITTI_ESITO_ASTA": ("Comunicazione dell'esito", ("affitti_offerte",)),
}

Valori = tuple[dict[str, Any], dict[str, Any]]  # risposte, valori


def _importo(v: Any) -> str | None:
    return None if v is None else f"{C.euro(v):.2f}"


def _numero(v: Any) -> str | None:
    return None if v is None else f"{Decimal(str(v)):.3f}".rstrip("0").rstrip(".").replace(".", ",")


def immobile(d: A.Dati, sede_id: int | None, porzione: str | None = None) -> str | None:
    s = d.sedi.get(sede_id)
    if s is None:
        return None
    return ", ".join(x for x in (s.denominazione, s.indirizzo, d.comuni.get(s.comune_id), porzione) if x)


def dalla_struttura(s: Any | None) -> dict[str, Any]:
    if s is None:
        return {}
    return {"struttura": s.descrizione, "struttura_sede": s.sede, "struttura_pec": s.pec, "firma_nome": s.responsabile, "firma_qualifica": s.qualifica,
            "struttura_email": ", ".join(x for x in (s.peo, f"tel. {s.telefono}" if s.telefono else "") if x)}  # fmt: skip


def _locazione(d: A.Dati, verso: str, c: Any) -> Valori:
    fine = C.scadenza_effettiva(c, d.oggi)
    v = {
        "controparte": c.controparte, "controparte_cf": c.controparte_cf, "controparte_indirizzo": c.contatti,
        "immobile": immobile(d, c.sede_id, c.porzione), "dati_catastali": c.dati_catastali, "superficie_mq": _numero(c.superficie_mq), "uso": c.uso,
        "data_stipula": c.data_stipula, "registrazione": c.registrazione, "data_decorrenza": c.data_decorrenza, "data_scadenza": fine,
        "canone_annuo": _importo(c.canone_annuo), "importo": _importo(c.canone_annuo), "periodicita": (c.periodicita or "").lower(),
        "rata": _importo(C.euro(Decimal(str(c.canone_annuo)) * M.MESI_RATA[c.periodicita] / 12)) if c.canone_annuo else None,
        "giorno_scadenza": str(c.giorno_scadenza) if c.giorno_scadenza else None, "deposito": _importo(c.deposito), "congruita": c.congruita, "atto": c.atto,
        "istat_percentuale": _numero(c.istat_percentuale),
    }  # fmt: skip
    r: dict[str, Any] = {"tipo": "attiva" if verso == "attive" else "passiva", "operazione_tipo": "dare" if verso == "attive" else "prendere",
                         "tipo_locazione": {M.USO_DIVERSO: "uso_diverso", M.ABITATIVA: "abitativa", M.FONDO: "fondo"}.get(c.tipo, "altro")}  # fmt: skip
    if verso == "attive":
        v |= _arretrati(d, c) | _spese(d, c)
    return r, v | _istat(d, verso, c)


def _arretrati(d: A.Dati, c: Any) -> dict[str, Any]:
    aperte = sorted((x for x in d.rate["attive"].get(c.id, []) if x.scadenza < d.oggi and C.residuo(x) > 0), key=lambda x: (x.scadenza, x.id))
    if not aperte:
        return {}
    interessi = sum((C.interessi(C.residuo(x), x.scadenza, d.oggi, d.tassi)[0] for x in aperte), Decimal(0))
    return {"rate": [{"descrizione": x.voce + (f" dal {x.periodo_dal:%d/%m/%Y} al {x.periodo_al:%d/%m/%Y}" if x.periodo_dal and x.periodo_al else ""),
                      "scadenza": x.scadenza.isoformat(), "importo": _importo(C.residuo(x))} for x in aperte],
            "totale": _importo(sum(C.residuo(x) for x in aperte)), "interessi": _importo(interessi)}  # fmt: skip


def _spese(d: A.Dati, c: Any) -> dict[str, Any]:
    """Quote non ancora rimborsate. `totale_spese`: il totale va nel campo `totale` solo nella richiesta di rimborso."""
    aperte = {x["id"]: x for x in A.da_recuperare(d)}
    righe = [(x, aperte[x.id]) for x in d.spese if x.locazione_id == c.id and x.id in aperte]
    if not righe:
        return {}
    return {"spese": [{"descrizione": f"{x.descrizione or x.fase}, esercizio {x.esercizio}", "importo": _importo(x.importo), "quota": _numero(x.quota_conduttore),
                       "dovuto": _importo(q["resta"])} for x, q in righe],
            "totale_spese": _importo(sum((q["resta"] for _, q in righe), Decimal(0)))}  # fmt: skip


def _istat(d: A.Dati, verso: str, c: Any) -> dict[str, Any]:
    """L'aggiornamento appena applicato (ultimo dello storico) o, se non c'è, quello maturato e da applicare."""
    p = C.istat(c, d.indici, d.oggi)
    if p is None or p["canone_dopo"] is None:
        ultimo = max((x for x in d.aggiornamenti if x.verso == verso and x.contratto_id == c.id), key=lambda x: (x.data, x.id), default=None)
        if ultimo is None:
            return {}
        p = {"ricorrenza": ultimo.data, "indice": ultimo.indice, "percentuale": ultimo.percentuale, "variazione": ultimo.variazione,
             "canone_prima": ultimo.canone_prima, "canone_dopo": ultimo.canone_dopo}  # fmt: skip
    anno, mese = p["indice"].split("-")
    return {"indice_mese": f"{MESI[int(mese) - 1]} {anno}", "indice_variazione": _numero(p["variazione"]), "istat_percentuale": _numero(p["percentuale"]),
            "canone_prima": _importo(p["canone_prima"]), "canone_dopo": _importo(p["canone_dopo"]), "data_effetto": p["ricorrenza"],
            "rata_istat": _importo(C.euro(Decimal(str(p["canone_dopo"])) * M.MESI_RATA[c.periodicita] / 12))}  # fmt: skip


def _asta(d: A.Dati, a: Any) -> Valori:
    offerte = sorted((o for o in d.offerte if o.asta_id == a.id), key=lambda o: o.id)
    stima = next(iter(d.stime_recenti(a.sede_id)), None)
    v = {
        "asta_oggetto": a.oggetto, "immobile": immobile(d, a.sede_id), "lotto": a.lotto, "esperimento": str(a.esperimento), "base": _importo(a.base),
        "importo": _importo(a.base), "cauzione": _importo(a.cauzione), "delibera": a.delibera, "atto": a.delibera, "data_avviso": a.pubblicazione,
        "termine_offerte": a.termine_offerte, "seduta": a.seduta, "aggiudicatario": a.aggiudicatario, "aggiudicazione": _importo(a.aggiudicazione),
        "stipula_entro": a.stipula_entro,
        "offerte": [{"offerente": o.offerente + (f" (prot. {o.protocollo})" if o.protocollo else ""), "esito": _esito(o)} for o in offerte],
    }  # fmt: skip
    if stima is not None:
        v |= {"valore": _importo(stima.valore), "stima": f"{stima.metodo.lower()} del {stima.data:%d/%m/%Y}" + (f" ({stima.autore})" if stima.autore else "")}
    vendita = a.scopo != "Locazione"
    r: dict[str, Any] = {"vendita": vendita, "operazione_tipo": "vendere" if vendita else "dare", "tipo": "aggiudicazione" if a.aggiudicatario else "indizione"}
    if a.stato == "Deserta" or offerte:
        r["deserta"] = a.stato == "Deserta"
    return r, v


def _esito(o: Any) -> str:
    if o.ammessa is None:
        return "da verificare"
    if not o.ammessa:
        return "esclusa"
    return "ammessa" + (f", offerta di euro {A._eur(o.importo).removesuffix(' €')}" if o.importo is not None else "")


def _offerta(d: A.Dati, o: Any) -> Valori:
    a = next((x for x in d.aste if x.id == o.asta_id), None)
    r, v = _asta(d, a) if a is not None else ({}, {})
    vinta = a is not None and a.aggiudicatario and a.aggiudicatario.strip().lower() == o.offerente.strip().lower()
    if o.ammessa is False:
        r["esito"] = "escluso"
    elif a is not None and a.aggiudicatario:
        r["esito"] = "aggiudicatario" if vinta else "non_aggiudicatario"
    return r, v | {"offerente": o.offerente, "motivo": o.motivo, "atto": None}


def compila(definizione: dict[str, Any], d: A.Dati, tabella: str | None, riga: Any | None, struttura: Any | None) -> Valori:
    """Risposte e valori iniziali, solo per le domande e i campi che il modello ha."""
    r: dict[str, Any] = {}
    v: dict[str, Any] = {}
    if riga is not None:
        if tabella in (_ATT, _PAS):
            r, v = _locazione(d, tabella.removeprefix("affitti_"), riga)
        elif tabella == "affitti_aste":
            r, v = _asta(d, riga)
        elif tabella == "affitti_offerte":
            r, v = _offerta(d, riga)
    codice = definizione.get("codice")
    if codice == "AFFITTI_RIMBORSO_SPESE":
        v["totale"] = v.get("totale_spese")
    if codice == "AFFITTI_ISTAT":
        v["rata"] = v.get("rata_istat")
    else:
        v.pop("data_effetto", None)  # negli altri modelli è la data del recesso
    if codice == "AFFITTI_PRELAZIONE":
        v.pop("importo", None)  # le nuove condizioni non sono quelle del contratto in corso
    v = {**dalla_struttura(struttura), "data_documento": d.oggi, **v}
    campi, domande = definizione.get("campi") or {}, {q["id"]: q for q in definizione.get("domande") or []}
    risposte = {k: x for k, x in r.items() if k in domande and (domande[k]["tipo"] != "scelta" or x in (domande[k].get("opzioni") or {}))}
    return risposte, {k: x.isoformat() if hasattr(x, "isoformat") else x for k, x in v.items() if k in campi and x not in (None, "", [])}
