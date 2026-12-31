"""Rilievi, controlli ed esito. L'esito dice se i controlli eseguiti sono superati: non è un giudizio di legittimità."""

from __future__ import annotations

import uuid
from typing import Any

BLOCCANTE, DA_CORREGGERE, DA_VALUTARE = "bloccante", "da_correggere", "da_valutare"
GRAVITA = {BLOCCANTE: "Da risolvere prima della firma", DA_CORREGGERE: "Da correggere", DA_VALUTARE: "Da valutare"}
_ORDINE = list(GRAVITA)

SUPERATO, CON_RILIEVI, NON_FATTO, NON_APPLICABILE = "superato", "con_rilievi", "non_fatto", "non_applicabile"

APERTO, ACCETTATO, IGNORATO = "aperto", "accettato", "ignorato"

SUPERATI, CORREGGERE, NON_FIRMARE = "superati", "da_correggere", "non_firmare"
ESITI = {SUPERATI: "Controlli superati", CORREGGERE: "Da correggere", NON_FIRMARE: "Non firmare prima di aver risolto"}
NOTA = "L'esito riguarda solo i controlli elencati: non è un giudizio sulla legittimità dell'atto."

CONTROLLI = {
    "codici": "CIG e CUP", "importi": "Importi del contratto", "nomi": "Operatore e RUP", "date": "Date", "conti": "Somme, IVA e importi in lettere",
    "vuoti": "Parti vuote e segnaposto", "allegati": "Allegati citati", "norme": "Norme citate", "checklist": "Checklist",
    "dati_personali": "Dati personali", "premesse": "Premesse e dispositivo",
}  # fmt: skip


def rilievo(controllo: str, gravita: str, titolo: str, dettaglio: str, posizione: tuple[int, int] | None = None, *, testo: str = "",
            pagina: int | None = None, atteso: str | None = None, da: str | None = None, a: str | None = None) -> dict[str, Any]:  # fmt: skip
    """[da] e [a]: la correzione proposta, se il punto è certo."""
    inizio, fine = posizione or (None, None)
    return {"id": uuid.uuid4().hex[:12], "controllo": controllo, "gravita": gravita, "titolo": titolo, "dettaglio": dettaglio,
            "frase": testo[inizio:fine] if posizione else None, "inizio": inizio, "fine": fine, "pagina": pagina, "atteso": atteso,
            "da": da, "a": a, "decisione": APERTO, "motivo": None, "applicato": False}  # fmt: skip


def controllo(codice: str, stato: str, nota: str = "") -> dict[str, Any]:
    return {"codice": codice, "titolo": CONTROLLI[codice], "stato": stato, "nota": nota}


def ordina(rilievi: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(rilievi, key=lambda r: (_ORDINE.index(r["gravita"]), r["inizio"] if r["inizio"] is not None else 10**9))


def esito(controlli: list[dict[str, Any]], rilievi: list[dict[str, Any]], superato: bool = False) -> str:
    """Il migliore solo se tutti i controlli sono stati fatti, nessun rilievo è aperto e nessuno bloccante è stato ignorato. Un rilievo accettato
    resta aperto finché non si corregge l'atto e non si rifà il controllo. [superato]: l'atto è cambiato dopo."""
    aperti = [r for r in rilievi if r["decisione"] != IGNORATO]
    if any(r["gravita"] == BLOCCANTE and not r["applicato"] for r in aperti):
        return NON_FIRMARE
    ignorati = any(r["gravita"] == BLOCCANTE and r["decisione"] == IGNORATO for r in rilievi)
    if aperti or ignorati or superato or any(c["stato"] == NON_FATTO for c in controlli):
        return CORREGGERE
    return SUPERATI
