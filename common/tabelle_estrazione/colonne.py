"""Colonne delle tabelle: tipi, controllo, modelli pronti e intestazioni dei registri."""

from __future__ import annotations

import re
import uuid
from typing import Any

from common.garanzie.modelli import TIPI as TIPI_GARANZIA

MAX_DOCUMENTI = 100
MAX_COLONNE = 15
MAX_OPZIONI = 12
TIPI = {"testo": "Testo", "importo": "Importo", "data": "Data", "si_no": "Sì/No", "scelta": "Scelta"}


class ColonneNonValide(ValueError):
    pass


def _c(campo: str, titolo: str, domanda: str, tipo: str = "testo", *opzioni: str) -> dict[str, Any]:
    return {"campo": campo, "titolo": titolo, "domanda": domanda, "tipo": tipo, "opzioni": list(opzioni)}


# modello -> (titolo, colonne). Il `campo` lega la colonna all'intestazione del registro (REGISTRI)
PRONTI: dict[str, tuple[str, list[dict[str, Any]]]] = {
    "garanzie": ("Garanzie e polizze", [
        _c("tipo", "Tipo", "Che tipo di garanzia o polizza è?", "scelta", *TIPI_GARANZIA),
        _c("garante", "Garante", "Chi è il garante, cioè la compagnia o la banca che presta la garanzia?"),
        _c("numero", "Numero", "Qual è il numero della polizza o della fideiussione?"),
        _c("importo", "Importo garantito", "Qual è l'importo garantito (somma garantita o massimale)?", "importo"),
        _c("emissione", "Data di emissione", "In che data è stata emessa?", "data"),
        _c("scadenza", "Data di scadenza", "In che data finisce la garanzia?", "data"),
        _c("cig", "CIG", "Qual è il CIG indicato?"),
        _c("beneficiario", "Beneficiario", "Chi è il beneficiario o la stazione appaltante garantita?"),
        _c("escussione", "Rinuncia all'escussione", "Il garante rinuncia al beneficio della preventiva escussione del debitore principale?", "si_no"),
    ]),
    "contratti": ("Contratti", [
        _c("oggetto", "Oggetto", "Qual è l'oggetto del contratto?"),
        _c("operatore", "Operatore economico", "Qual è la ragione sociale dell'appaltatore o affidatario?"),
        _c("importo", "Importo", "Qual è l'importo del contratto, IVA esclusa?", "importo"),
        _c("cig", "CIG", "Qual è il CIG?"),
        _c("cup", "CUP", "Qual è il CUP?"),
        _c("stipula", "Data di stipula", "In che data è stato firmato?", "data"),
        _c("durata", "Durata", "Quanto dura il contratto o entro quanti giorni finiscono le prestazioni?"),
        _c("penale", "Penale", "Quale penale è prevista per il ritardo?"),
        _c("proroga", "Proroga prevista", "È prevista un'opzione di proroga?", "si_no"),
    ]),
    "preventivi": ("Preventivi", [
        _c("operatore", "Operatore economico", "Quale ditta ha fatto il preventivo?"),
        _c("data", "Data", "Qual è la data del preventivo?", "data"),
        _c("oggetto", "Oggetto", "Che cosa offre il preventivo?"),
        _c("importo", "Importo senza IVA", "Qual è il totale senza IVA?", "importo"),
        _c("sicurezza", "Oneri di sicurezza", "Qual è l'importo degli oneri della sicurezza?", "importo"),
        _c("validita", "Validità", "Per quanto tempo vale l'offerta?"),
        _c("iva_inclusa", "IVA inclusa", "Il totale indicato comprende l'IVA?", "si_no"),
    ]),
    "ape": ("Attestati di prestazione energetica", [
        _c("codice", "Codice APE", "Qual è il codice identificativo dell'attestato?"),
        _c("indirizzo", "Indirizzo", "A quale indirizzo è l'immobile?"),
        _c("classe", "Classe energetica", "Qual è la classe energetica?", "scelta", "A4", "A3", "A2", "A1", "B", "C", "D", "E", "F", "G"),
        _c("superficie", "Superficie utile riscaldata", "Quanti metri quadrati è la superficie utile riscaldata?"),
        _c("emissione", "Data di emissione", "In che data è stato emesso?", "data"),
        _c("scadenza", "Valido fino al", "Fino a quale data è valido?", "data"),
        _c("certificatore", "Certificatore", "Chi è il soggetto certificatore?"),
    ]),
    "subappalti": ("Subappalti", [
        _c("subappaltatore", "Subappaltatore", "Qual è la ragione sociale del subappaltatore?"),
        _c("piva", "Partita IVA", "Qual è la partita IVA o il codice fiscale del subappaltatore?"),
        _c("lavorazioni", "Lavorazioni", "Quali lavorazioni o prestazioni sono subappaltate?"),
        _c("importo", "Importo", "Qual è l'importo del subappalto?", "importo"),
        _c("sicurezza", "Oneri di sicurezza", "Qual è l'importo degli oneri della sicurezza del subappalto?", "importo"),
        _c("istanza", "Data dell'istanza", "Qual è la data della richiesta di autorizzazione?", "data"),
        _c("autorizzazione", "Data dell'autorizzazione", "In che data è stato autorizzato?", "data"),
        _c("cig", "CIG", "Qual è il CIG?"),
    ]),
}

# «Manda al registro»: intestazioni del foglio da importare nella griglia. Le tabelle sono di altri moduli (common/garanzie, common/subappalti):
# se cambiano le etichette o i sinonimi dell'importazione si cambia solo qui
REGISTRI: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "garanzie": ("Garanzie e polizze", [
        ("contratto", "Contratto"), ("cig", "CIG"), ("tipo", "Tipo"), ("garante", "Garante"), ("numero", "Numero"), ("importo", "Importo prestato €"),
        ("emissione", "Data di emissione"), ("scadenza", "Scadenza"), ("nota", "Note")]),
    "subappalti": ("Subappalti", [
        ("contratto", "Codice contratto o CIG"), ("cig", "CIG"), ("subappaltatore", "Impresa"), ("piva", "Codice fiscale o partita IVA"),
        ("lavorazioni", "Lavorazioni"), ("importo", "Importo €"), ("sicurezza", "Oneri della sicurezza €"), ("istanza", "Data dell'istanza"),
        ("autorizzazione", "Data dell'atto"), ("nota", "Note")]),
}  # fmt: skip


def controlla(colonne: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Le colonne ripulite, ognuna con il suo identificativo stabile."""
    if not colonne:
        raise ColonneNonValide("Serve almeno una colonna")
    if len(colonne) > MAX_COLONNE:
        raise ColonneNonValide(f"Al massimo {MAX_COLONNE} colonne")
    pulite, titoli, visti = [], set(), set()
    for n, c in enumerate(colonne, 1):
        titolo, domanda = (re.sub(r"\s+", " ", str(c.get(k) or "")).strip() for k in ("titolo", "domanda"))
        if not titolo or not domanda:
            raise ColonneNonValide(f"Colonna {n}: servono titolo e domanda")
        if len(titolo) > 80 or len(domanda) > 500:
            raise ColonneNonValide(f"Colonna {n}: titolo fino a 80 caratteri, domanda fino a 500")
        if titolo.lower() in titoli:
            raise ColonneNonValide(f"Ci sono due colonne «{titolo}»")
        titoli.add(titolo.lower())
        tipo = c.get("tipo") or "testo"
        if tipo not in TIPI:
            raise ColonneNonValide(f"Colonna {n}: tipo sconosciuto")
        opzioni = [str(o).strip()[:80] for o in c.get("opzioni") or [] if str(o).strip()] if tipo == "scelta" else []
        if tipo == "scelta" and not 2 <= len(opzioni) <= MAX_OPZIONI:
            raise ColonneNonValide(f"Colonna «{titolo}»: da 2 a {MAX_OPZIONI} valori fra cui scegliere")
        ident = c.get("id")
        if not isinstance(ident, str) or not re.fullmatch(r"[a-z0-9]{1,20}", ident) or ident in visti:
            ident = uuid.uuid4().hex[:12]
        visti.add(ident)
        campo = c.get("campo") if isinstance(c.get("campo"), str) and re.fullmatch(r"[a-z_]{1,30}", c["campo"]) else None
        pulite.append({"id": ident, "titolo": titolo, "domanda": domanda, "tipo": tipo, "opzioni": opzioni, "campo": campo})
    return pulite


def registro_di(colonne: list[dict[str, Any]]) -> list[str]:
    """I registri per cui la tabella ha le colonne: quelle proprie del registro, non solo importo e CIG."""
    campi = {c.get("campo") for c in colonne}
    return [r for r, proprio in (("garanzie", "garante"), ("subappalti", "subappaltatore")) if proprio in campi]
