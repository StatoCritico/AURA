"""Unità operative dei RUP e dati dell'unità operativa nella carta intestata (23/12/2026).

Le unità operative sono le strutture dell'ente (Amministrazione → Organizzazione → Strutture organizzative). Un RUP ne ha
una o più: la principale e quelle che dirige ad interim (`rup_anagrafica.unita_json`). Se nessuno le ha indicate vale il
testo «Unità operativa» dell'anagrafica, cercato fra le strutture.

La carta intestata è una sola per l'ente: i segnaposto `{{uo_…}}` prendono i dati dell'unità operativa dell'affidamento.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from common.contratti.rup_anagrafica import chiave_nome

# segnaposto della carta intestata -> campo della struttura
CAMPI_CARTA = {
    "uo_nome": "descrizione", "uo_direttore": "responsabile", "uo_qualifica": "qualifica", "uo_telefono": "telefono",
    "uo_fax": "fax", "uo_email": "peo", "uo_pec": "pec", "uo_sede": "sede",
}  # fmt: skip


def _chiave(testo: str | None) -> str:
    """Nome confrontabile, senza «U.O.» né «Unità operativa» davanti."""
    return chiave_nome(re.sub(r"^\s*(u\.?\s*o\.?(?:\s|(?=[A-Z]))|unit[àa]'?\s+operativa\s)", "", testo or "", flags=re.I))


def trova(strutture: Iterable[Any], testo: str | None) -> Any | None:
    """La struttura con questo nome o codice (senza badare ad accenti e maiuscole), se è una sola."""
    k = _chiave(testo)
    trovate = [s for s in strutture if k and k in (_chiave(s.descrizione), chiave_nome(s.codice))]
    return trovate[0] if len(trovate) == 1 else None


def valori_carta(struttura: Any | None) -> dict[str, str]:
    """I valori dei segnaposto `{{uo_…}}`; senza struttura tutti vuoti (le righe che li contengono restano vuote)."""
    return {k: str(getattr(struttura, campo, None) or "").strip() for k, campo in CAMPI_CARTA.items()}


def unita(scheda: Mapping[str, Any], strutture: Iterable[Any]) -> list[dict[str, Any]]:
    """Le unità operative del RUP, prima la principale: [{id, nome, codice, interim}]. [scheda]: Scheda.dati."""
    per_id = {s.id: s for s in strutture}
    voci = [(per_id[v["struttura_id"]], bool(v.get("interim"))) for v in scheda.get("unita") or [] if v.get("struttura_id") in per_id]
    if not voci and (s := trova(per_id.values(), scheda.get("unita_operativa"))) is not None:
        voci = [(s, False)]
    voci.sort(key=lambda v: v[1])
    return [{"id": s.id, "nome": s.descrizione, "codice": s.codice, "interim": i} for s, i in voci]


def con_articolo(nome: str) -> str:
    """«l’U.O. …», «il Servizio …», «la Direzione …»."""
    n = nome.strip()
    prima = chiave_nome(n.split()[0]) if n else ""
    if n[:1].upper() in "AEIOU":
        return f"l’{n}"
    if prima in ("struttura", "direzione", "divisione", "sezione", "area"):
        return f"la {n}"
    return f"lo {n}" if re.match(r"s[^aeiou]|z|ps|gn", n, re.I) else f"il {n}"


def testo_servizio(principale: str | None, elenco: list[dict[str, Any]], scelta: str | None) -> str | None:
    """«l’U.O. A» oppure, se l'affidamento è di un'unità diretta ad interim, «l’U.O. A e, con incarico ad interim, presso
    l’U.O. B». [principale]: come sta nell'anagrafica, con l'articolo; [scelta]: id dell'unità dell'affidamento."""
    prima = next((u for u in elenco if not u["interim"]), None)
    testo = principale or (con_articolo(prima["nome"]) if prima else None)
    u = next((u for u in elenco if u["id"] == scelta), None)
    if u is None or not u["interim"]:
        return con_articolo(u["nome"]) if u is not None and u is not prima else testo
    altra = con_articolo(u["nome"])
    return f"{testo} e, con incarico ad interim, presso {altra}" if testo else f"{altra} (con incarico ad interim)"
