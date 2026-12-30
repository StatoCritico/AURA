"""Catasto dell'ente dall'Agenzia delle Entrate (22/12/2026, migrazione 0133).

L'elenco degli immobili dell'ente (Visure → «Leggi l'elenco degli immobili dell'ente», `elenco_ente.py`: righe del
portale unite alle visure per soggetto) popola la tabella `catasto` con TUTTE le unità che l'Agenzia intesta
all'ente (decisione dell'utente del 22/12/2026: «l'archivio catastale non sbaglia»):

- un'unità già nel catasto di AURA (stesso comune, foglio, particella e subalterno; zeri iniziali e sezione a
  parte) si aggiorna con i dati della visura (classamento, rendita, indirizzo, piano…), la sede non cambia;
- un'unità nuova entra sulla **sede di ambito NXXX** del comune (1XXX, 2XXX…: decisione dell'utente), con
  `associata` = 0 e la sede proposta dal confronto; la sede di ambito si crea se manca (raggruppamento);
- un'unità in un comune che non è dell'ente (nessun ambito) entra senza sede, da sistemare a mano.

L'associazione alla sede vera si fa in Patrimonio → Identifica (mappa, tabelle, controlli): `associa` sposta la
riga sulla sede e mette `associata` = 1. Qui la logica pura (piano delle operazioni) e la sua esecuzione.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from common.patrimonio.codici_sede import valido

CODICE_AMBITO = "{n}XXX"
ORIGINE = "agenzia"


def codice_ambito(numero: int) -> str:
    return CODICE_AMBITO.format(n=int(numero))


def e_sede_ambito(codice: str | None) -> bool:
    return valido(codice) and str(codice).endswith("XXX")


def _n(x: Any) -> str:
    s = str(x if x is not None else "").strip().upper()
    return s.lstrip("0") or s


def identificativo(belfiore: Any, foglio: Any, particella: Any, subalterno: Any = None) -> tuple[str, str, str, str]:
    """Comune, foglio, particella, subalterno normalizzati (maiuscole, senza zeri iniziali, senza sezione)."""
    return (_n(belfiore), _n(foglio), _n(particella), _n(subalterno))


def _decimale(v: Any) -> Decimal | None:
    if v is None or v == "":
        return None
    s = str(v).replace("€", "").strip()
    if isinstance(v, str) and "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return Decimal(s)
    except (InvalidOperation, ValueError):
        return None


def _testo(v: Any, n: int) -> str | None:
    s = str(v).strip() if v is not None else ""
    return s[:n] if s else None


def _indirizzo_riga(d: dict) -> str | None:
    for k, v in d.items():
        if re.search(r"indirizz|ubicazion", str(k), re.I) and str(v).strip():
            return str(v).strip()
    return None


def valori(u: dict, oggi: date) -> dict[str, Any]:
    """Colonne della tabella catasto per un'unità dell'elenco (riga del portale con i dati della visura)."""
    d = u.get("dati") or {}
    tipo = str(u.get("catasto") or "").upper()[:1] or None
    sup = d.get("superficie_catastale")
    sezione = str(u.get("sezione") or "").strip()
    return {
        "tipo_catasto": tipo,
        "belfiore": _testo(u.get("belfiore") or d.get("codice_catastale"), 4),
        "sezione": sezione[:5] if sezione.isalpha() else None,
        "foglio": _testo(u.get("foglio"), 10) or "",
        "particella": _testo(u.get("particella"), 10) or "",
        "subalterno": _testo(u.get("subalterno"), 10) if tipo == "F" else None,
        "categoria": _testo(d.get("categoria"), 10),
        "classe": _testo(d.get("classe"), 10),
        "consistenza": _testo(d.get("consistenza"), 40),
        "superficie_catastale_mq": _decimale(sup) if tipo == "F" else None,
        "rendita_euro": _decimale(d.get("rendita_euro")),
        "qualita": _testo(d.get("qualita") or d.get("qualita_classe"), 60),
        "superficie_terreno_mq": _decimale(d.get("superficie_m2")) if tipo == "T" else None,
        "reddito_dominicale_euro": _decimale(d.get("reddito_dominicale_euro")),
        "reddito_agrario_euro": _decimale(d.get("reddito_agrario_euro")),
        "indirizzo_catastale": _testo(d.get("indirizzo") or u.get("indirizzo") or _indirizzo_riga(d), 255),
        "piano": _testo(d.get("piano"), 60),
        "graffati": u.get("graffati") or None,
        "dati_agenzia": {k: v for k, v in d.items() if v not in (None, "")} or None,
        "agenzia_visto_il": oggi,
    }


# colonne che l'Agenzia aggiorna sulle righe già presenti (mai sede, associata, principale, note)
AGGIORNABILI = ("tipo_catasto", "belfiore", "sezione", "categoria", "classe", "consistenza", "superficie_catastale_mq",
                "rendita_euro", "qualita", "superficie_terreno_mq", "reddito_dominicale_euro", "reddito_agrario_euro",
                "indirizzo_catastale", "piano", "graffati", "dati_agenzia", "agenzia_visto_il")  # fmt: skip


@dataclass
class Esistente:
    """Riga valida della tabella catasto (quello che serve per riconoscerla)."""

    id: int
    sede_id: int | None
    belfiore: str | None
    foglio: str
    particella: str
    subalterno: str | None
    associata: bool = True


@dataclass
class Piano:
    inserisci: list[dict] = field(default_factory=list)  # valori + "ambito" (numero) o None + proposta
    aggiorna: list[tuple[int, dict]] = field(default_factory=list)
    ambiti_da_creare: set[int] = field(default_factory=set)
    fuori_ente: list[dict] = field(default_factory=list)
    non_piu_presenti: list[int] = field(default_factory=list)  # righe dell'Agenzia che l'elenco non ha più

    def riepilogo(self) -> dict:
        return {"nuove": len(self.inserisci), "aggiornate": len(self.aggiorna), "fuori_ente": len(self.fuori_ente),
                "sedi_ambito_da_creare": sorted(self.ambiti_da_creare), "non_piu_presenti": len(self.non_piu_presenti)}


def pianifica(elenco: list[dict], esistenti: list[Esistente], ambito_di: dict[str, int], sede_ambito: dict[int, int],
              proposte: dict[str, dict] | None = None, origine_agenzia: set[int] | None = None,
              oggi: date | None = None) -> Piano:  # fmt: skip
    """Piano delle operazioni: `elenco` = unità dell'Agenzia (chiave, catasto, belfiore, foglio, particella,
    subalterno, dati, graffati); `ambito_di` = codice catastale del comune → numero dell'ambito; `sede_ambito` =
    numero dell'ambito → id della sede NXXX (se c'è); `proposte` = chiave → {sede_id, motivo};
    `origine_agenzia` = id delle righe già scritte da qui (per segnalare quelle che l'Agenzia non ha più)."""
    oggi = oggi or date.today()
    proposte = proposte or {}
    per_id: dict[tuple, list[Esistente]] = {}
    for e in esistenti:
        per_id.setdefault(identificativo(e.belfiore, e.foglio, e.particella, e.subalterno), []).append(e)
    usati: set[int] = set()
    piano = Piano()
    for u in elenco:
        v = valori(u, oggi)
        chiave = identificativo(v["belfiore"], v["foglio"], v["particella"], v["subalterno"])
        trovata = next((e for e in per_id.get(chiave, []) if e.id not in usati), None)
        if trovata is not None:
            usati.add(trovata.id)
            agg = {k: v[k] for k in AGGIORNABILI}
            p = proposte.get(str(u.get("chiave") or ""))
            if not trovata.associata and p and p.get("sede_id"):
                agg["sede_proposta_id"] = p["sede_id"]
                agg["proposta_motivo"] = str(p.get("motivo") or "")[:200] or None
            piano.aggiorna.append((trovata.id, agg))
            continue
        bel = str(v["belfiore"] or "").upper()
        numero = ambito_di.get(bel)
        riga = {**v, "chiave": u.get("chiave"), "comune": u.get("comune"), "ambito": numero, "associata": False}
        p = proposte.get(str(u.get("chiave") or ""))
        if p and p.get("sede_id"):
            riga["sede_proposta_id"] = p["sede_id"]
            riga["proposta_motivo"] = str(p.get("motivo") or "")[:200] or None
        if numero is None:
            piano.fuori_ente.append(riga)
        elif numero not in sede_ambito:
            piano.ambiti_da_creare.add(numero)
        piano.inserisci.append(riga)
    piano.non_piu_presenti = sorted(i for i in (origine_agenzia or set()) if i not in usati)
    return piano


def proposte_dal_confronto(da_abbinare: list[dict]) -> dict[str, dict]:
    """chiave → {sede_id, motivo} dalle proposte del confronto dell'elenco (elenco_ente.confronta)."""
    uscita = {}
    for x in da_abbinare or []:
        p = x.get("proposta") or {}
        if x.get("chiave") and p.get("sede_id"):
            uscita[str(x["chiave"])] = {"sede_id": int(p["sede_id"]), "motivo": p.get("motivo") or p.get("perche") or ""}
    return uscita


# --------------------------------------------------------------------------- nuova sede da una particella

_CARATTERI = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def codice_libero(ambito: int, comune: str | None, presi: set[str]) -> str | None:
    """Primo codice NXXX libero per una sede nuova: ambito + due lettere del comune + una lettera o cifra (come
    1ABC, 1ABD…); se sono tutti presi, il primo libero dell'ambito. None se l'ambito è pieno."""
    presi = {str(c).upper() for c in presi}
    lettere = re.sub(r"[^A-Z]", "", str(comune or "").upper())[:2]
    if len(lettere) == 2:
        for c in _CARATTERI:
            codice = f"{ambito}{lettere}{c}"
            if codice not in presi and codice != codice_ambito(ambito):
                return codice
    for a in _CARATTERI:
        for b in _CARATTERI:
            for c in _CARATTERI:
                codice = f"{ambito}{a}{b}{c}"
                if codice not in presi and codice != codice_ambito(ambito):
                    return codice
    return None


def nome_da_indirizzo(indirizzo: str | None, comune: str | None, tipo: str | None) -> str:
    """Denominazione proposta per la sede nuova: «Fabbricato via …, Comune» o «Terreno foglio …»."""
    ind = re.sub(r"\s+", " ", str(indirizzo or "")).strip().title()
    com = str(comune or "").strip().title()
    base = ("Terreno" if str(tipo or "").upper() == "T" else "Fabbricato") + (f" {ind}" if ind else "")
    return f"{base}, {com}" if com else base
