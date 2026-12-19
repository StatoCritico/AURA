"""Allineamento dei dati catastali dalle visure archiviate (pagina Visure → Allinea dati).

1. `leggi_cartella`: legge i file della cartella del catasto, i PDF con il lettore di EuGEnio
   (lettore_visure) e i JSON salvati da "Scarica aggiornate/storiche" (risposte di visura-api);
2. `unifica`: un'unità per chiave catastale (catasto, comune, sezione, foglio, particella,
   subalterno), dalla visura attuale più recente (le storiche valgono solo dove manca un'attuale);
3. `confronta`: anteprima delle differenze con la tabella `catasto` di NocoBase e i dettagli di
   catasto_visure (nuove, modificate, invariate, da chiudere), che l'utente controlla prima di
   confermare; l'API scrive poi le sole voci confermate (categoria e superficie nella tabella
   reale, il resto in catasto_visure; le unità non più in visura si chiudono con valido_al).

Le unità si riconoscono da comune (nome), sezione, foglio, particella e subalterno: la tabella
reale non ha né il catasto F/T né il codice Belfiore del comune.

Dati personali: intestatari e codici fiscali si leggono solo per ricavare la titolarità
("Proprietà per 1/1") e se l'unità è intestata all'ente (codici fiscali in PATRIMONIO_CF_ENTE),
poi si scartano: non entrano né nel database né nelle risposte dell'API.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from common.patrimonio.archivio_catasto import elenca, impronta
from common.patrimonio.tabelle import chiave_catasto, norma, norma_comune

log = logging.getLogger("aura.patrimonio")

# campi della tabella `catasto` di NocoBase: nome nell'unità letta -> colonna reale
CAMPI_REALI = {"categoria": "categoria", "superficie_catastale": "superficie_catastale_mq"}
# campi che la tabella reale non ha: vanno in catasto_visure (AURA)
CAMPI_DETTAGLIO = (
    "catasto", "codice_comune", "classe", "consistenza", "unita_consistenza", "rendita", "zona_censuaria",
    "microzona", "indirizzo", "piano", "qualita", "classe_terreno", "superficie_m2", "reddito_dominicale",
    "reddito_agrario", "titolarita", "intestata_ente",
)  # fmt: skip
CAMPI_CONFRONTO = (*CAMPI_REALI, *CAMPI_DETTAGLIO)
MAX_FILE = 5000


def cf_ente() -> set[str]:
    """Codici fiscali / partite IVA dell'ente (PATRIMONIO_CF_ENTE, separati da virgole)."""
    return {x.strip().upper() for x in os.environ.get("PATRIMONIO_CF_ENTE", "").split(",") if x.strip()}


def cf_predefinito(e: object | None = None) -> str:
    """Codice fiscale proposto negli import (censimento MEF, contratti ANAC): quello del profilo
    dell'ente (enti.codice_fiscale, migrazione 0118), altrimenti il primo di PATRIMONIO_CF_ENTE,
    altrimenti vuoto (va indicato a ogni import)."""
    cf = (getattr(e, "codice_fiscale", None) or "").strip().upper()
    if cf:
        return cf
    primi = [x.strip().upper() for x in os.environ.get("PATRIMONIO_CF_ENTE", "").split(",") if x.strip()]
    return primi[0] if primi else ""


@dataclass
class FileLetto:
    percorso: str  # relativo alla cartella del catasto
    impronta: str
    formato: str  # pdf | json
    esito: str  # letta | non_riconosciuta | senza_testo | errore
    nota: str = ""
    tipo: str = "attuale"  # attuale | storica
    data_visura: date | None = None
    unita: list[dict[str, Any]] = field(default_factory=list)

    def vista(self) -> dict[str, Any]:
        return {
            "file": self.percorso, "formato": self.formato, "esito": self.esito, "nota": self.nota,
            "tipo": self.tipo, "data_visura": self.data_visura.isoformat() if self.data_visura else None,
            "unita": len(self.unita),
        }  # fmt: skip


def _data_it(testo: str | None) -> date | None:
    if not testo:
        return None
    for f in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(testo[:10], f).date()
        except ValueError:
            continue
    return None


def _titolarita(diritti: list[str]) -> str | None:
    puliti = []
    for d in diritti:
        t = re.sub(r"\(.*?\)", "", d or "")
        t = re.sub(r"([aeiou])'(?=\s|$)", lambda m: "àèìòù"["aeiou".index(m.group(1))], t)  # Proprieta' → Proprietà
        t = re.sub(r"\s+", " ", t).strip(" ;,")
        if t and t not in puliti:
            puliti.append(t)
    return "; ".join(puliti)[:150] or None


def normalizza(u: dict[str, Any], *, data_visura: date | None, titolarita: str | None,
               intestata_ente: bool | None, codice_comune: str | None = None, comune: str | None = None) -> dict[str, Any]:  # fmt: skip
    """Unità del lettore (o di visura-api) in forma comune (campi di catasto e catasto_visure)."""
    catasto = (u.get("catasto") or "F").upper()[:1]

    def s(v):
        if v is None:
            return None
        t = str(v).strip()
        return t or None

    return {
        "catasto": catasto,
        "comune": s(u.get("comune")) or comune,
        "codice_comune": (s(u.get("codice_comune")) or codice_comune or "").upper(),
        "sezione": (s(u.get("sezione")) or "").upper(),
        "foglio": s(u.get("foglio")) or "",
        "particella": s(u.get("particella")) or "",
        "subalterno": s(u.get("subalterno")) or "",
        "categoria": s(u.get("categoria")),
        "classe": s(u.get("classe")) if catasto == "F" else None,
        "classe_terreno": s(u.get("classe")) if catasto == "T" else None,
        "consistenza": u.get("consistenza"),
        "unita_consistenza": s(u.get("unita_consistenza")),
        "superficie_catastale": u.get("superficie_catastale"),
        "rendita": u.get("rendita_euro"),
        "zona_censuaria": s(u.get("zona_censuaria")),
        "microzona": s(u.get("microzona")),
        "indirizzo": s(u.get("indirizzo")),
        "piano": s(u.get("piano")),
        "qualita": s(u.get("qualita")),
        "superficie_m2": u.get("superficie_m2"),
        "reddito_dominicale": u.get("reddito_dominicale_euro"),
        "reddito_agrario": u.get("reddito_agrario_euro"),
        "titolarita": titolarita,
        "intestata_ente": intestata_ente,
        "data_visura": data_visura,
    }


def leggi_file(percorso: Path, cartella: Path, cf: set[str] | None = None) -> FileLetto:
    cf = cf if cf is not None else cf_ente()
    relativo = str(percorso.relative_to(cartella))
    f = FileLetto(relativo, impronta(percorso), percorso.suffix.lower().lstrip("."), "letta")
    if f.formato == "pdf":
        from common.patrimonio.lettore_visure import lettore

        v = lettore.leggi_pdf(percorso, includi_intestatari=True)
        f.esito, f.nota = v.esito, v.nota
        f.tipo = "storica" if "storica" in (v.tipo_visura or "") else "attuale"
        f.data_visura = _data_it(v.data_visura)
        diritti = [i.get("diritto", "") for i in v.intestatari if i.get("diritto")]
        codici = {c for i in v.intestatari for c in (i.get("codici_fiscali") or "").split(";") if c}
        intestata = (bool(codici & cf) if codici else None) if cf else None
        tit = _titolarita(diritti)
        f.unita = [normalizza(u, data_visura=f.data_visura, titolarita=tit, intestata_ente=intestata) for u in v.unita]
        return f
    # JSON salvato da "Scarica aggiornate/storiche": {"richiesta": {...}, "risposta": {...}}
    from common.patrimonio.visura_client import titolarita_da_risposta, unita_da_risposta

    try:
        dati = json.loads(percorso.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        f.esito, f.nota = "errore", f"JSON non leggibile: {e}"
        return f
    richiesta = dati.get("richiesta") or {}
    risposta = dati.get("risposta") if "risposta" in dati else dati
    if (risposta or {}).get("status") not in (None, "completed"):
        f.esito, f.nota = "errore", f"richiesta non completata: {risposta.get('error') or risposta.get('status')}"
        return f
    f.tipo = "storica" if richiesta.get("storica") else "attuale"
    f.data_visura = _data_it(dati.get("scaricata_il") or (risposta or {}).get("timestamp"))
    titolari = titolarita_da_risposta(risposta or {})
    tit = _titolarita([d for d, _ in titolari])
    codici = {c.upper() for _, c in titolari if c}
    intestata = (bool(codici & cf) if codici else None) if cf else None
    f.unita = [
        normalizza(u, data_visura=f.data_visura, titolarita=tit, intestata_ente=intestata,
                   codice_comune=richiesta.get("codice_comune"), comune=richiesta.get("comune"))
        for u in unita_da_risposta(risposta or {})
    ]  # fmt: skip
    if not f.unita:
        f.esito, f.nota = "non_riconosciuta", "nessun immobile nella risposta di visura-api"
    return f


def leggi_cartella(cartella: Path, gia_lette: dict[str, FileLetto] | None = None) -> list[FileLetto]:
    """Tutti i file di visura della cartella; `gia_lette` (impronta → FileLetto) evita di rileggerli."""
    cf = cf_ente()
    uscita = []
    for p in elenca(cartella)[:MAX_FILE]:
        try:
            if gia_lette and (imp := impronta(p)) in gia_lette:
                uscita.append(gia_lette[imp])
                continue
            uscita.append(leggi_file(p, cartella, cf))
        except Exception as e:  # noqa: BLE001 - un file rovinato non ferma gli altri
            log.warning("Visura %s non letta: %s", p, e)
            uscita.append(FileLetto(str(p.relative_to(cartella)), "", p.suffix.lower().lstrip("."), "errore", str(e)[:200]))
    return uscita


def chiave_testo(u) -> str:
    return "|".join(chiave_catasto(u))


def unifica(files: list[FileLetto]) -> dict[str, tuple[dict[str, Any], FileLetto]]:
    """Un'unità per chiave: prima le visure attuali, poi la data più recente, poi l'ordine dei file."""
    scelte: dict[str, tuple[dict[str, Any], FileLetto]] = {}

    def peso(f: FileLetto):
        return (f.tipo == "attuale", f.data_visura or date.min)

    for f in files:
        if f.esito != "letta":
            continue
        for u in f.unita:
            if not (u.get("foglio") and u.get("particella")):
                continue
            k = chiave_testo(u)
            if k not in scelte or peso(f) >= peso(scelte[k][1]):
                scelte[k] = (u, f)
    return scelte


def _uguali(a, b) -> bool:
    if isinstance(a, float | int) and isinstance(b, float | int) and not isinstance(a, bool):
        return abs(float(a) - float(b)) < 0.005
    return (a if a not in ("",) else None) == (b if b not in ("",) else None)


_norm = norma


def indice_particelle(esistenti: list[dict[str, Any]]) -> dict[tuple[str, str, str], int]:
    """(comune, foglio, particella) → sede delle unità catastali già presenti: un'unità nuova di
    una particella nota va alla stessa sede."""
    indice: dict[tuple[str, str, str], int] = {}
    for e in esistenti:
        if e.get("sede_id"):
            indice.setdefault((norma_comune(e.get("comune")), _norm(e.get("foglio")), _norm(e.get("particella"))), e["sede_id"])
    return indice


def confronta(
    scelte: dict[str, tuple[dict[str, Any], FileLetto]],
    esistenti: list[dict[str, Any]],
    sedi: dict[tuple[str, str, str], int],
    sede_per_file: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Anteprima rispetto alle unità della tabella `catasto` di NocoBase (con i dati dell'ultima
    visura di catasto_visure): nuove, modificate (campo → [prima, dopo]), invariate, da_sopprimere
    (unità di particelle visurate che non compaiono più: la riga si chiude con valido_al)."""
    sede_per_file = sede_per_file or {}
    per_chiave = {chiave_testo(e): e for e in esistenti}
    nuove, modificate, invariate = [], [], 0
    for k, (u, f) in sorted(scelte.items()):
        e = per_chiave.get(k)
        if e is None:
            sede = sedi.get((norma_comune(u.get("comune")), _norm(u["foglio"]), _norm(u["particella"]))) or sede_per_file.get(f.percorso)
            nuove.append({"chiave": k, "dati": _json(u), "sede_id": sede, "file": f.percorso})
            continue
        diff = {c: [_json1(e.get(c)), _json1(u.get(c))] for c in CAMPI_CONFRONTO
                if u.get(c) is not None and not _uguali(e.get(c), u.get(c))}  # fmt: skip
        if e.get("soppressa"):
            diff["soppressa"] = [True, False]
        if diff:
            modificate.append({"chiave": k, "id": e["id"], "differenze": diff, "file": f.percorso})
        else:
            invariate += 1
    # unità già allineate da visura, di particelle viste in una visura attuale, ma non più presenti
    viste = {(norma_comune(u.get("comune")), _norm(u["foglio"]), _norm(u["particella"]))
             for u, f in scelte.values() if f.tipo == "attuale"}  # fmt: skip
    da_sopprimere = [
        {"chiave": chiave_testo(e), "id": e["id"]}
        for e in esistenti
        if not e.get("soppressa") and (e.get("fonte") or "").startswith("visura")
        and chiave_testo(e) not in scelte
        and (norma_comune(e.get("comune")), _norm(e["foglio"]), _norm(e["particella"])) in viste
    ]  # fmt: skip
    return {"nuove": nuove, "modificate": modificate, "invariate": invariate, "da_sopprimere": da_sopprimere}


def _json1(v):
    return v.isoformat() if isinstance(v, date) else v


def _json(u: dict[str, Any]) -> dict[str, Any]:
    return {k: _json1(v) for k, v in u.items()}
