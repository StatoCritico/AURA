"""Rigenera `ifc_classi.json.gz` (classi, tipi predefiniti e Pset standard di IFC4 e IFC4X3) da ifcopenshell.

Serve solo a chi mantiene il repository: a runtime AURA legge il file già pronto (common/bim/classi.py) e non ha
bisogno di ifcopenshell. Si tengono i soli identificatori (nomi, gerarchia, tipi, valori enumerati): le definizioni
testuali di buildingSMART non si copiano (licenza CC BY-ND 4.0, vedi README.md).

    pip install ifcopenshell==0.9.0.post1
    python common/bim/dati/genera_classi.py            # riscrive il file
    python common/bim/dati/genera_classi.py --verifica # esce con 1 se il file non corrisponde
"""

from __future__ import annotations

import gzip
import io
import json
import sys
from pathlib import Path

CARTELLA = Path(__file__).resolve().parent
FILE = CARTELLA / "ifc_classi.json.gz"
# nome in AURA → (schema di ifcopenshell, modelli dei Pset, versione ufficiale)
SCHEMI = {"IFC4": ("IFC4", "IFC4", "4.0.2.1"), "IFC4X3": ("IFC4X3_ADD2", "IFC4X3", "4.3.2.0")}


def nomi_italiani() -> dict[str, str]:
    righe = (CARTELLA / "nomi_it.tsv").read_text(encoding="utf-8").splitlines()
    return dict(r.split("\t")[:2] for r in righe if r and not r.startswith("#"))


def _tipi_predefiniti(entita) -> list[str]:
    for a in entita.all_attributes():
        if a.name() != "PredefinedType":
            continue
        tipo = a.type_of_attribute()
        while hasattr(tipo, "declared_type"):
            tipo = tipo.declared_type()
        return list(tipo.enumeration_items()) if hasattr(tipo, "enumeration_items") else []
    return []


def _proprieta(p) -> dict:
    r: dict = {"nome": p.Name}
    if p.is_a("IfcComplexPropertyTemplate"):
        return r | {"modo": "complessa"}
    if p.TemplateType:
        r["modo"] = p.TemplateType.removeprefix("P_").lower()  # singlevalue, enumeratedvalue, q_length...
    if p.PrimaryMeasureType:
        r["tipo"] = p.PrimaryMeasureType
    if p.Enumerators:
        r["valori"] = [v.wrappedValue for v in p.Enumerators.EnumerationValues]
    return r


def schema(nome: str) -> dict:
    import ifcopenshell.ifcopenshell_wrapper as w
    import ifcopenshell.util.pset as pset

    nome_schema, nome_pset, versione = SCHEMI[nome]
    s = w.schema_by_name(nome_schema)
    classi: dict[str, dict] = {}

    def visita(e, padre: str | None) -> None:
        c: dict = {"padre": padre}
        if e.is_abstract():
            c["astratta"] = True
        if tipi := _tipi_predefiniti(e):
            c["tipi"] = tipi
        classi[e.name()] = c
        for f in sorted(e.subtypes(), key=lambda x: x.name()):
            visita(f, e.name())

    visita(s.declaration_by_name("IfcRoot"), None)
    insiemi: dict[str, dict] = {}
    for modello in pset.PsetQto(nome_pset).templates:
        for t in modello.by_type("IfcPropertySetTemplate"):
            # «IfcPump», «IfcPump/CIRCULATOR», anche più d'uno separati da virgole
            applicabile = [x.strip() for x in (t.ApplicableEntity or "").split(",") if x.strip()]
            insiemi[t.Name] = {"classi": applicabile, "uso": t.TemplateType,
                               "proprieta": [_proprieta(p) for p in t.HasPropertyTemplates or ()]}  # fmt: skip
    return {"versione": versione, "classi": dict(sorted(classi.items())), "pset": dict(sorted(insiemi.items()))}


def genera() -> bytes:
    import ifcopenshell

    dati = {"fonte": "buildingSMART International, schema IFC e modelli dei Pset (soli identificatori)",
            "licenza_fonte": "CC BY-ND 4.0", "generato_con": f"ifcopenshell {ifcopenshell.version}",
            "schemi": {n: schema(n) for n in SCHEMI}}  # fmt: skip
    testo = json.dumps(dati, ensure_ascii=False, separators=(",", ":")).encode()
    uscita = io.BytesIO()
    with gzip.GzipFile(fileobj=uscita, mode="wb", compresslevel=9, mtime=0, filename="") as f:
        f.write(testo)
    return uscita.getvalue()


if __name__ == "__main__":
    nuovo = genera()
    if "--verifica" in sys.argv:
        uguale = FILE.is_file() and gzip.decompress(FILE.read_bytes()) == gzip.decompress(nuovo)
        print("Il file corrisponde" if uguale else "Il file NON corrisponde: rigenerarlo")
        sys.exit(0 if uguale else 1)
    FILE.write_bytes(nuovo)
    print(f"{FILE.name}: {len(nuovo)} byte")
