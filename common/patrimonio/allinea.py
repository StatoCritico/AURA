"""Allineamento dei dati catastali dalle visure archiviate (pagina Visure → Allinea dati).

1. `leggi_cartella`: legge i file della cartella del catasto, i PDF con il lettore di EuGEnio
   (lettore_visure) e i JSON salvati da "Scarica aggiornate/storiche" (risposte di visura-api);
2. `unifica`: un'unità per chiave catastale (catasto, comune, sezione, foglio, particella,
   subalterno), dalla visura attuale più recente (le storiche valgono solo dove manca un'attuale);
3. `confronta`: anteprima delle differenze con catasto_unita (nuove, modificate, invariate, da
   segnare come soppresse), che l'utente controlla prima di confermare;
4. `applica`: scrive nel database le sole voci confermate.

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
from common.patrimonio.tabelle import chiave_catasto

log = logging.getLogger("aura.patrimonio")

CAMPI_CONFRONTO = (
    "comune", "categoria", "classe", "consistenza", "unita_consistenza", "superficie_catastale", "rendita",
    "zona_censuaria", "microzona", "indirizzo", "piano", "qualita", "classe_terreno", "superficie_m2",
    "reddito_dominicale", "reddito_agrario", "titolarita", "intestata_ente",
)  # fmt: skip
MAX_FILE = 5000


def cf_ente() -> set[str]:
    """Codici fiscali / partite IVA dell'ente (es. AUSL della Romagna), separati da virgole."""
    return {x.strip().upper() for x in os.environ.get("PATRIMONIO_CF_ENTE", "").split(",") if x.strip()}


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
    """Unità del lettore (o di visura-api) nei campi di catasto_unita."""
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


def _norm(v: Any) -> str:
    t = str(v or "").strip().upper()
    return (t.lstrip("0") or "0") if t.isdigit() else t


def particelle_sede(s: dict[str, Any]) -> list[tuple[str, str]]:
    """(foglio, particella) di una sede: foglio/particella e altre_particelle ("12/45; 12/46",
    "fg 12 part 45", "12-45"), senza doppioni."""
    coppie: list[tuple[str, str]] = []
    if s.get("foglio") and s.get("particella"):
        coppie.append((str(s["foglio"]).strip(), str(s["particella"]).strip()))
    for pezzo in re.split(r"[;\n]+", s.get("altre_particelle") or ""):
        numeri = re.findall(r"[0-9A-Za-z]+", re.sub(r"(?i)\b(fg|foglio|part|particella|map|mappale)\.?", " ", pezzo))
        if len(numeri) >= 2 and (numeri[0], numeri[1]) not in coppie:
            coppie.append((numeri[0], numeri[1]))
    return coppie


def indice_particelle(sedi: list[dict[str, Any]]) -> dict[tuple[str, str, str], int]:
    """(codice comune, foglio, particella) → id della sede."""
    indice: dict[tuple[str, str, str], int] = {}
    for s in sedi:
        comune = (s.get("codice_comune") or "").upper()
        for fg, pt in particelle_sede(s):
            indice.setdefault((comune, _norm(fg), _norm(pt)), s["id"])
    return indice


def confronta(
    scelte: dict[str, tuple[dict[str, Any], FileLetto]],
    esistenti: list[dict[str, Any]],
    sedi: dict[tuple[str, str, str], int],
    sede_per_file: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Anteprima: nuove, modificate (campo → [prima, dopo]), invariate, da_sopprimere."""
    sede_per_file = sede_per_file or {}
    per_chiave = {chiave_testo(e): e for e in esistenti}
    nuove, modificate, invariate = [], [], 0
    for k, (u, f) in sorted(scelte.items()):
        e = per_chiave.get(k)
        if e is None:
            sede = sedi.get((u["codice_comune"], _norm(u["foglio"]), _norm(u["particella"]))) or sede_per_file.get(f.percorso)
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
    viste = {(u["catasto"], u["codice_comune"], _norm(u["foglio"]), _norm(u["particella"]))
             for u, f in scelte.values() if f.tipo == "attuale"}  # fmt: skip
    da_sopprimere = [
        {"chiave": chiave_testo(e), "id": e["id"]}
        for e in esistenti
        if not e.get("soppressa") and (e.get("fonte") or "").startswith("visura")
        and chiave_testo(e) not in scelte
        and (e["catasto"], (e.get("codice_comune") or "").upper(), _norm(e["foglio"]), _norm(e["particella"])) in viste
    ]  # fmt: skip
    return {"nuove": nuove, "modificate": modificate, "invariate": invariate, "da_sopprimere": da_sopprimere}


def _json1(v):
    return v.isoformat() if isinstance(v, date) else v


def _json(u: dict[str, Any]) -> dict[str, Any]:
    return {k: _json1(v) for k, v in u.items()}
