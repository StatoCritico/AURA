"""Documenti di avvio del contratto: dichiarazioni di assenza di conflitto di interessi del RUP e del
DEC o DL (decisione dell'utente dell'11/12/2026, progettazione/aura_contratti.md).

Quando gli amministrativi creano il contratto da una proposta, AURA scrive nella cartella
`01_Istruttoria` del contratto due documenti ODT:

    01_DichiarazioneConflittoRUP_<codice>.odt          del RUP
    01_DichiarazioneConflittoDEC_<codice>.odt          del DEC (servizi, forniture...)
    01_DichiarazioneConflittoDL_<codice>.odt           del DL (categoria L, lavori)

(Il «modulo RUP» è invece la schermata che il RUP compila in AURA, non un documento.)

**Modelli.** I modelli veri li fornisce l'ufficio: quando ci sono, si mettono nella cartella indicata
dalla variabile d'ambiente `AURA_MODELLI_DICHIARAZIONI` con i nomi `DichiarazioneConflittoRUP.odt`,
`DichiarazioneConflittoDEC.odt` e `DichiarazioneConflittoDL.odt` (se manca quello del DL vale quello
del DEC) e AURA li compila con i segnaposto `{{ codice }}`, `{{ oggetto_esteso }}`, `{{ nome }}`,
`{{ ruolo }}`, `{{ ruolo_esteso }}`, `{{ cig }}`, `{{ cup }}`, `{{ luogo }}`, `{{ data }}`
(common/odt.compila). Senza modello si scrive il **segnaposto** qui sotto ([TESTI]), che comincia con
«BOZZA – modello da sostituire con quello fornito dall'ufficio».

**Nessun codice fiscale né data di nascita** nei file (decisione dell'11/12): solo il nome del
dichiarante. Un file che esiste già non si sovrascrive.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

from common import odt

BOZZA = "BOZZA – modello da sostituire con quello fornito dall'ufficio"
DA_COMPILARE = "________________"
AMBIENTE_MODELLI = "AURA_MODELLI_DICHIARAZIONI"
NOME_FILE = "01_DichiarazioneConflitto{ruolo}_{codice}.odt"
NOME_MODELLO = "DichiarazioneConflitto{ruolo}.odt"

RUOLI = {
    "RUP": "Responsabile Unico del Progetto (RUP)",
    "DEC": "Direttore dell'esecuzione del contratto (DEC)",
    "DL": "Direttore dei lavori (DL)",
}

# Testo segnaposto (finché l'ufficio non fornisce i modelli). Segnaposto fra graffe: {nome}, {ruolo},
# {ruolo_esteso}, {codice}, {oggetto}, {luogo}, {data}.
TESTI: dict[str, Any] = {
    "titolo": "Dichiarazione di assenza di conflitto di interessi – {ruolo_esteso}",
    "dichiarante": "Il/La sottoscritto/a {nome}, in qualità di {ruolo_esteso} del contratto {codice} «{oggetto}»,",
    "dichiara": [
        "DICHIARA, ai sensi dell'art. 16 del D.Lgs. 31 marzo 2023, n. 36 e degli artt. 46 e 47 del D.P.R. "
        "28 dicembre 2000, n. 445, di non trovarsi in alcuna situazione di conflitto di interessi in relazione "
        "alla procedura e al contratto indicati;",
        "e si impegna a comunicare tempestivamente ogni situazione di conflitto di interessi che dovesse "
        "insorgere, astenendosi dal partecipare.",
    ],
    "luogo_data": "Luogo e data: {luogo}, {data}",
    "firma": "Firma ________________________________",
}


def _testo(v: Any) -> str:
    return str(v).strip() if v not in (None, "") else DA_COMPILARE


def _data(v: Any) -> str:
    if isinstance(v, date):
        return v.strftime("%d/%m/%Y")
    return _testo(v)


def ruolo_dec(categoria: str | None) -> str:
    """DL per i lavori (categoria L), DEC per le altre categorie."""
    return "DL" if (categoria or "").upper() == "L" else "DEC"


def cartella_modelli() -> Path | None:
    """La cartella dei modelli forniti dall'ufficio (variabile AURA_MODELLI_DICHIARAZIONI), se c'è."""
    v = os.environ.get(AMBIENTE_MODELLI, "").strip()
    return Path(v) if v else None


def _valori(ruolo: str, d: Mapping[str, Any]) -> dict[str, str]:
    """I valori del documento del [ruolo]: solo dati del contratto e nome del dichiarante."""
    nome = d.get("rup_nome") if ruolo == "RUP" else d.get("dec_nome")
    cig = d.get("cig")
    return {
        "codice": _testo(d.get("codice")), "oggetto": _testo(d.get("oggetto_esteso")),
        "oggetto_esteso": _testo(d.get("oggetto_esteso")), "nome": _testo(nome), "ruolo": ruolo,
        "ruolo_esteso": RUOLI[ruolo], "luogo": _testo(d.get("luogo")), "data": _data(d.get("data")),
        "cig": ", ".join(cig) if isinstance(cig, (list, tuple)) else (cig or ""), "cup": d.get("cup") or "",
    }  # fmt: skip


def paragrafi_dichiarazione(ruolo: str, d: Mapping[str, Any]) -> list[str]:
    """I paragrafi del segnaposto per [ruolo] ("RUP", "DEC" o "DL") con i dati [d]: codice,
    oggetto_esteso, rup_nome, dec_nome, cig, cup, luogo, data."""
    v = _valori(ruolo, d)
    righe = [BOZZA, TESTI["titolo"].format(**v), "", f"Contratto: {v['codice']}", f"Oggetto: {v['oggetto']}"]
    if v["cig"]:
        righe.append(f"CIG: {v['cig']}")
    if v["cup"]:
        righe.append(f"CUP: {v['cup']}")
    return [
        *righe,
        f"Dichiarante: {v['nome']} – {v['ruolo_esteso']}",
        "",
        TESTI["dichiarante"].format(**v),
        *[t.format(**v) for t in TESTI["dichiara"]],
        "",
        TESTI["luogo_data"].format(**v),
        TESTI["firma"],
    ]


def _documento(ruolo: str, d: Mapping[str, Any], modelli: Path | None) -> bytes:
    """Il modello dell'ufficio compilato, se c'è (per il DL vale anche quello del DEC); altrimenti il
    segnaposto."""
    if modelli is not None:
        for r in (ruolo, "DEC") if ruolo == "DL" else (ruolo,):
            modello = modelli / NOME_MODELLO.format(ruolo=r)
            if modello.is_file():
                return odt.compila(modello.read_bytes(), _valori(ruolo, d))
    return odt.nuovo_odt(paragrafi_dichiarazione(ruolo, d))


def scrivi_dichiarazioni(cartella_istruttoria: Path, d: Mapping[str, Any],
                         modelli: Path | None = None) -> tuple[list[Path], list[str]]:  # fmt: skip
    """Scrive le dichiarazioni del RUP e del DEC o DL (`dec_ruolo`, predefinito DEC) in
    [cartella_istruttoria] (che deve esistere), dai modelli in [modelli] (predefinita la cartella di
    AURA_MODELLI_DICHIARAZIONI) o dal segnaposto. Restituisce i file scritti o già presenti (non si
    sovrascrivono: avviso) e gli avvisi."""
    modelli = modelli if modelli is not None else cartella_modelli()
    scritti: list[Path] = []
    avvisi: list[str] = []
    codice = str(d.get("codice") or "senza_codice")
    dec = d.get("dec_ruolo") if d.get("dec_ruolo") in ("DEC", "DL") else "DEC"
    for ruolo in ("RUP", dec):
        file = cartella_istruttoria / NOME_FILE.format(ruolo=ruolo, codice=codice)
        if file.exists():
            avvisi.append(f"Il documento {file.name} esisteva già: non è stato sovrascritto")
        else:
            try:
                file.write_bytes(_documento(ruolo, d, modelli))
            except (OSError, odt.OdtNonValido) as e:
                avvisi.append(f"Documento {file.name} non scritto: {getattr(e, 'strerror', None) or e}")
                continue
        scritti.append(file)
    return scritti, avvisi
