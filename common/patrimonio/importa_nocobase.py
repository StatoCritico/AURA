"""Importazione degli export di NocoBase (CSV/xlsx) nelle tabelle del Patrimonio, con una mappa
delle colonne in YAML (deploy/manutenzione/nocobase_patrimonio.yaml). Usato da
deploy/manutenzione/importa_nocobase.py.

Mappa, per tabella:
    sedi:
      chiave: nocobase_id            # come si riconosce una riga già importata (nocobase_id o codice)
      colonne:
        "ID": nocobase_id
        "Nome sede": denominazione
        "Ambito": ambito_id@nome      # riferimento: cerca l'ambito per nome (o @codice, @nocobase_id)
        "Tipo": tipologia
      valori:                        # traduzioni di valori (facoltative)
        tipologia: {"Fabbricato": immobile, "Terreno agricolo": terreno}
Le colonne del file non presenti nella mappa vanno in `extra` (JSON), così nessun dato si perde
e si possono mappare dopo. Senza mappa per una tabella le colonne si riconoscono per nome del
campo o etichetta (come la reimportazione dalla griglia).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from common.patrimonio import tabelle

ORDINE = ("ambiti", "comuni", "sedi", "padiglioni", "catasto")


def norma(t: Any) -> str:
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", t)


@dataclass
class Colonna:
    campo: str | None  # None = in extra
    rif_per: str | None = None  # nome | codice | nocobase_id


@dataclass
class RigaPronta:
    numero: int
    campi: dict[str, Any] = field(default_factory=dict)
    riferimenti: dict[str, tuple[str, str, Any]] = field(default_factory=dict)  # campo → (tabella, per, valore)
    extra: dict[str, Any] = field(default_factory=dict)
    errori: list[str] = field(default_factory=list)


def colonne_da_mappa(tabella: str, titoli: list[str], mappa: dict[str, Any] | None) -> dict[int, Colonna]:
    descr = {c["campo"]: c for c in tabelle.descrivi(tabella)}
    conf = (mappa or {}).get(tabella) or {}
    esplicite = {norma(k): v for k, v in (conf.get("colonne") or {}).items()}
    automatiche = {}
    for c in descr.values():
        automatiche[norma(c["campo"])] = c["campo"]
        automatiche[norma(c["etichetta"])] = c["campo"]
    uscita: dict[int, Colonna] = {}
    for i, t in enumerate(titoli):
        destinazione = esplicite.get(norma(t)) or (None if conf.get("solo_mappa") else automatiche.get(norma(t)))
        if not destinazione:
            uscita[i] = Colonna(None)
            continue
        campo, _, per = str(destinazione).partition("@")
        if campo not in descr:
            raise ValueError(f"{tabella}: la mappa indica la colonna sconosciuta «{campo}» per «{t}»")
        if descr[campo]["tipo"] == "rif" and not per:
            per = "id"
        uscita[i] = Colonna(campo, per or None)
    return uscita


def prepara(tabella: str, titoli: list[str], righe: list[list[Any]], mappa: dict[str, Any] | None) -> list[RigaPronta]:
    """Righe convertite nei tipi delle colonne, con i riferimenti da risolvere e le colonne in più."""
    colonne = colonne_da_mappa(tabella, titoli, mappa)
    traduzioni = {k: {norma(a): b for a, b in v.items()} for k, v in (((mappa or {}).get(tabella) or {}).get("valori") or {}).items()}
    descr = {c["campo"]: c for c in tabelle.descrivi(tabella)}
    uscita = []
    for n, r in enumerate(righe, start=2):
        p = RigaPronta(n)
        for i, col in colonne.items():
            v = r[i] if i < len(r) else None
            if v in (None, ""):
                continue
            if col.campo is None:
                p.extra[titoli[i]] = tabelle.serializza(v)
                continue
            if col.campo in traduzioni:
                v = traduzioni[col.campo].get(norma(v), v)
            if col.rif_per and col.rif_per != "id":
                p.riferimenti[col.campo] = (descr[col.campo]["rif"], col.rif_per, v)
                continue
            try:
                p.campi[col.campo] = tabelle.converti(tabella, col.campo, v)
            except tabelle.ValoreNonValido as e:
                p.errori.append(f"riga {n}: {e}")
        uscita.append(p)
    return uscita
