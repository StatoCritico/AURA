"""Moduli di avvio del contratto: modulo RUP e modulo DEC (10/12/2026, progettazione/aura_contratti.md).

Quando gli amministrativi creano il contratto da una proposta, AURA scrive nella cartella
`01_Istruttoria` del contratto due documenti ODT (common/odt.nuovo_odt):

    01_ModuloRUP_<codice>.odt   accettazione dell'incarico di RUP e dichiarazione sul conflitto di interessi
    01_ModuloDEC_<codice>.odt   accettazione dell'incarico di DEC (o DL) e dichiarazione sul conflitto di interessi

con i dati del contratto (codice, oggetto esteso, CIG e CUP se ci sono, importo stimato, procedura,
finanziamento) e l'anagrafica del RUP (e del DEC, se è anche lui nell'anagrafica dei RUP) presa da
`rup_anagrafica` (common/contratti/rup_anagrafica.py, segnaposto `rup_*`).

**I TESTI SONO UNA BOZZA DA VALIDARE**: stanno tutti qui sotto ([TESTI]), in un solo punto facile da
sostituire, e ogni documento comincia con la scritta «BOZZA – testo da validare». I campi mancanti
restano come righe da compilare a mano («________»). Un file che esiste già non si sovrascrive.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from common import odt

BOZZA = "BOZZA – testo da validare"
DA_COMPILARE = "________________"
NOME_RUP = "01_ModuloRUP_{codice}.odt"
NOME_DEC = "01_ModuloDEC_{codice}.odt"

# Testi dei moduli (da validare con l'ufficio). Segnaposto fra graffe: {sottoscritto}, {nato},
# {nome}, {luogo_nascita}, {data_nascita}, {codice_fiscale}, {unita_operativa}, {codice}, {oggetto},
# {ruolo}, {ruolo_esteso}.
TESTI: dict[str, Any] = {
    "titolo_rup": "Accettazione dell'incarico di Responsabile Unico del Progetto (RUP) e dichiarazione di assenza di "
                  "conflitto di interessi",
    "titolo_dec": "Accettazione dell'incarico di {ruolo_esteso} e dichiarazione di assenza di conflitto di interessi",
    "premessa": "{sottoscritto} {nome}, {nato} a {luogo_nascita} il {data_nascita}, codice fiscale {codice_fiscale}, "
                "in servizio presso {unita_operativa},",
    "vista": "vista la proposta di contratto {codice} «{oggetto}»,",
    "accetta_rup": "DICHIARA di accettare l'incarico di Responsabile Unico del Progetto (art. 15 del D.Lgs. 31 marzo "
                   "2023, n. 36) per il contratto indicato;",
    "accetta_dec": "DICHIARA di accettare l'incarico di {ruolo_esteso} per il contratto indicato;",
    "conflitto": [
        "DICHIARA inoltre, ai sensi dell'art. 16 del D.Lgs. 31 marzo 2023, n. 36 e degli artt. 46 e 47 del "
        "D.P.R. 28 dicembre 2000, n. 445, consapevole delle sanzioni penali previste dall'art. 76 del medesimo "
        "decreto per le dichiarazioni mendaci:",
        "– di non avere, direttamente o indirettamente, un interesse finanziario, economico o altro interesse "
        "personale che possa essere percepito come una minaccia alla propria imparzialità e indipendenza nel "
        "contesto della procedura;",
        "– di non trovarsi in alcuna delle situazioni di conflitto di interessi previste dall'art. 7 del D.P.R. "
        "16 aprile 2013, n. 62 e dal Codice di comportamento aziendale;",
        "– di impegnarsi a comunicare tempestivamente qualsiasi situazione di conflitto di interessi che dovesse "
        "insorgere nel corso della procedura o dell'esecuzione del contratto, astenendosi dal partecipare.",
    ],
    "privacy": "Dichiara di essere informato/a che i dati personali raccolti saranno trattati, anche con strumenti "
               "informatici, esclusivamente nell'ambito del procedimento per il quale la dichiarazione viene resa.",
    "luogo_data": "Luogo e data: {luogo}, {data}",
    "firma": "Firma ________________________________",
}

RUOLI_DEC = {"DEC": "Direttore dell'esecuzione del contratto (DEC)", "DL": "Direttore dei lavori (DL)"}


def _testo(v: Any) -> str:
    return str(v).strip() if v not in (None, "") else DA_COMPILARE


def _euro(v: Any) -> str:
    if v in (None, ""):
        return DA_COMPILARE
    testo = f"{float(Decimal(str(v))):,.2f}".replace(",", "§").replace(".", ",").replace("§", ".")
    return f"{testo} €"


def _data(v: Any) -> str:
    if isinstance(v, date):
        return v.strftime("%d/%m/%Y")
    return _testo(v)


def _persona(anagrafica: Mapping[str, str] | None, nome: str | None) -> dict[str, str]:
    """Segnaposto della persona (dai segnaposto `rup_*` di rup_anagrafica, se ci sono)."""
    a = anagrafica or {}
    return {
        "sottoscritto": a.get("rup_sottoscritto") or "Il/La sottoscritto/a",
        "nato": a.get("rup_nato") or "nato/a",
        "nome": a.get("rup_nome_completo") or a.get("rup_nome") or _testo(nome),
        "luogo_nascita": _testo(a.get("rup_luogo_nascita")),
        "data_nascita": _testo(a.get("rup_data_nascita")),
        "codice_fiscale": _testo(a.get("rup_codice_fiscale")),
        "unita_operativa": _testo(a.get("rup_unita_operativa")),
    }


def _dati_contratto(d: Mapping[str, Any]) -> list[str]:
    righe = [
        f"Contratto: {_testo(d.get('codice'))}",
        f"Oggetto: {_testo(d.get('oggetto_esteso'))}",
    ]
    if d.get("cig"):
        righe.append(f"CIG: {', '.join(d['cig']) if isinstance(d['cig'], (list, tuple)) else d['cig']}")
    if d.get("cup"):
        righe.append(f"CUP: {d['cup']}")
    righe += [
        f"Importo stimato: {_euro(d.get('importo_stimato'))}",
        f"Procedura: {_testo(d.get('procedura'))}",
        f"Finanziamento: {_testo(d.get('finanziamento'))}",
        f"RUP: {_testo(d.get('rup_nome'))}",
        f"DEC/DL: {_testo(d.get('dec_nome'))}",
    ]
    return righe


def paragrafi_modulo(tipo: str, d: Mapping[str, Any]) -> list[str]:
    """I paragrafi del modulo [tipo] ("RUP" o "DEC") con i dati [d]: codice, oggetto_esteso, cig, cup,
    importo_stimato, procedura e finanziamento (etichette), rup_nome, dec_nome, dec_ruolo ("DEC" o "DL"),
    anagrafica_rup e anagrafica_dec (segnaposto rup_* o None), luogo, data."""
    ruolo = d.get("dec_ruolo") if d.get("dec_ruolo") in RUOLI_DEC else "DEC"
    campi = {"codice": _testo(d.get("codice")), "oggetto": _testo(d.get("oggetto_esteso")), "ruolo": ruolo,
             "ruolo_esteso": RUOLI_DEC[ruolo], "luogo": _testo(d.get("luogo")), "data": _data(d.get("data"))}  # fmt: skip
    if tipo == "RUP":
        campi |= _persona(d.get("anagrafica_rup"), d.get("rup_nome"))
        titolo, accetta = TESTI["titolo_rup"], TESTI["accetta_rup"]
    else:
        campi |= _persona(d.get("anagrafica_dec"), d.get("dec_nome"))
        titolo, accetta = TESTI["titolo_dec"], TESTI["accetta_dec"]
    return [
        BOZZA,
        titolo.format(**campi),
        "",
        *_dati_contratto(d),
        "",
        TESTI["premessa"].format(**campi),
        TESTI["vista"].format(**campi),
        accetta.format(**campi),
        *[t.format(**campi) for t in TESTI["conflitto"]],
        "",
        TESTI["privacy"],
        "",
        TESTI["luogo_data"].format(**campi),
        TESTI["firma"],
    ]


def scrivi_moduli(cartella_istruttoria: Path, d: Mapping[str, Any]) -> tuple[list[Path], list[str]]:
    """Scrive i moduli RUP e DEC in [cartella_istruttoria] (che deve esistere). Restituisce i file
    scritti o già presenti (non si sovrascrivono: avviso) e gli avvisi."""
    scritti: list[Path] = []
    avvisi: list[str] = []
    codice = str(d.get("codice") or "senza_codice")
    for tipo, nome in (("RUP", NOME_RUP), ("DEC", NOME_DEC)):
        file = cartella_istruttoria / nome.format(codice=codice)
        if file.exists():
            avvisi.append(f"Il modulo {file.name} esisteva già: non è stato sovrascritto")
        else:
            try:
                file.write_bytes(odt.nuovo_odt(paragrafi_modulo(tipo, d)))
            except OSError as e:
                avvisi.append(f"Modulo {file.name} non scritto: {e.strerror or e}")
                continue
        scritti.append(file)
    return scritti, avvisi
