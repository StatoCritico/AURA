"""Dalla risposta del modello alla cella: valore tipizzato, frase ritrovata nel documento, esito. Il modello copia, i controlli li fa Python."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

from common import letture as L
from common.ricerca import normalizza
from common.tabelle_estrazione.modelli import DA_CONTROLLARE, VERIFICATA, VUOTA

ISTRUZIONI = {
    "testo": "Copia il valore com'è scritto nel testo, il più breve possibile.",
    "importo": "Riporta l'importo com'è scritto nel testo, per esempio 15.000,00.",
    "data": "Riporta la data com'è scritta nel testo.",
    "si_no": "Rispondi «sì» o «no».",
    "scelta": "Rispondi con uno solo di questi valori: {opzioni}.",
}


class Risposta(BaseModel):
    presente: bool = Field(description="Vero se il testo contiene la risposta")
    valore: str | None = Field(default=None, description="La risposta, o null")
    frase: str | None = Field(default=None, description="La frase del testo da cui viene la risposta, copiata esattamente")


def istruzione(colonna: dict[str, Any]) -> str:
    return ISTRUZIONI[colonna["tipo"]].format(opzioni="; ".join(colonna.get("opzioni") or []))


def interpreta(tipo: str, grezzo: Any, opzioni: list[str] = ()) -> str | None:
    """Il valore nella forma con cui si conserva; ValueError se non è del tipo giusto. Vale anche per le correzioni a mano."""
    t = " ".join(str(grezzo if grezzo is not None else "").split())
    if not t:
        return None
    if tipo == "importo":
        numeri = L.importi_nel_testo(t, solo_euro=False)
        if len({p.valore for p in numeri}) != 1:
            raise ValueError("Importo non riconosciuto")
        return str(numeri[0].valore.quantize(Decimal("0.01")))
    if tipo == "data":
        trovate = {p.valore for p in L.date_nel_testo(t)}
        if len(trovate) != 1 or None in trovate:
            raise ValueError("Data non riconosciuta")
        return trovate.pop().isoformat()
    if tipo == "si_no":
        m = re.match(r"(si|no|vero|falso|true|false)\b", normalizza(t))
        if not m:
            raise ValueError("Rispondi sì o no")
        return "si" if m[1] in ("si", "vero", "true") else "no"
    if tipo == "scelta":
        uguali = [o for o in opzioni if normalizza(o) == normalizza(t.strip(" .«»\""))]
        if not uguali:
            raise ValueError(f"Valore fuori elenco: {t[:80]}")
        return uguali[0]
    return t[:4000]


def per_foglio(tipo: str, valore: str | None) -> Any:
    """Il valore per Excel: numeri, date e sì/no veri."""
    if valore in (None, ""):
        return None
    if tipo == "importo":
        return float(valore)
    if tipo == "data":
        return date.fromisoformat(valore)
    return {"si": "Sì", "no": "No"}[valore] if tipo == "si_no" else valore


def _nella_frase(tipo: str, valore: str, frase: str, testo: str) -> bool:
    if tipo == "importo":
        return any(p.valore == Decimal(valore) for p in L.importi_nel_testo(frase, solo_euro=False))
    if tipo == "data":
        return any(p.valore == date.fromisoformat(valore) for p in L.date_nel_testo(frase))
    if tipo == "testo":
        return L.trova_frase(frase, None, valore) is not None or normalizza(" ".join(valore.split())) in normalizza(" ".join(frase.split()))
    return True  # sì/no e scelte: li giustifica la frase, che una persona può rileggere


def valuta(colonna: dict[str, Any], r: Risposta, testo: str, sezioni: list[dict] | None, completo: bool) -> dict[str, Any]:
    """I campi della cella. Senza una frase ritrovata nel documento non è mai «verificata»."""
    cella: dict[str, Any] = {"esito": VUOTA, "valore": None, "frase": None, "pagina": None, "inizio": None, "fine": None, "motivo": None}
    if not r.presente or not (r.valore or "").strip():
        if completo:
            return cella | {"motivo": "Il documento non lo dice"}
        return cella | {"esito": DA_CONTROLLARE, "motivo": "Non trovato nei punti letti: il documento è lungo e il modello ne ha letto una parte"}
    trovata = L.trova_frase(testo, sezioni, r.frase)
    if trovata:
        cella |= {"frase": trovata.frase, "pagina": trovata.pagina, "inizio": trovata.inizio, "fine": trovata.fine}
    try:
        cella["valore"] = interpreta(colonna["tipo"], r.valore, colonna.get("opzioni") or [])
    except ValueError as e:
        return cella | ({"esito": DA_CONTROLLARE, "motivo": f"{e}: «{r.valore.strip()[:120]}»"} if trovata else {"motivo": f"{e}, senza una frase del documento"})
    if not trovata:
        if not (r.frase or "").strip():
            # «no» è spesso l'assenza di una clausola: non c'è una frase da citare, decide una persona
            return cella | {"esito": DA_CONTROLLARE, "motivo": "Nessuna frase: assenza da verificare"} if cella["valore"] == "no" else cella | {
                "valore": None, "motivo": "Risposta senza una frase del documento"}  # fmt: skip
        return cella | {"esito": DA_CONTROLLARE, "motivo": "La frase indicata non è nel documento"}
    if not _nella_frase(colonna["tipo"], cella["valore"], trovata.frase, testo):
        return cella | {"esito": DA_CONTROLLARE, "motivo": "Il valore non compare nella frase indicata"}
    return cella | {"esito": VERIFICATA, "motivo": trovata.motivo or None}
