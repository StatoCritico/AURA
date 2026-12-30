"""IFC minimi per le prove, scritti senza librerie: scatole in metri con nome, classe, piano e proprietà. I GUID vengono dai
nomi: lo stesso elemento in due versioni ha lo stesso GUID."""

from __future__ import annotations

import hashlib

_CIFRE = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"


def guid(nome: str) -> str:
    n = int.from_bytes(hashlib.md5(nome.encode(), usedforsecurity=False).digest(), "big")
    fuori = ""
    for _ in range(22):
        n, r = divmod(n, 64)
        fuori = _CIFRE[r] + fuori
    return fuori


def scatole(modello: str, elementi: list[tuple[str, str, tuple[float, ...], dict[str, dict[str, str]]]], piani=(("Piano terra", 0.0), ("Piano primo", 4.0))) -> bytes:
    """elementi: (classe, nome, (x0, y0, z0, x1, y1, z1), {pset: {proprietà: testo}}); il piano è l'ultimo sotto z0."""
    righe: list[str] = []

    def r(testo: str) -> str:
        righe.append(f"#{len(righe) + 1}={testo};")
        return f"#{len(righe)}"

    punto = lambda *c: r(f"IFCCARTESIANPOINT(({','.join(f'{x:.6f}' for x in c)}))")  # noqa: E731
    posto = lambda p, su="$": r(f"IFCLOCALPLACEMENT({su},{r(f'IFCAXIS2PLACEMENT3D({punto(*p)},$,$)')})")  # noqa: E731
    contesto = r(f"IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,{r(f'IFCAXIS2PLACEMENT3D({punto(0, 0, 0)},$,$)')},$)")
    unita = r(f"IFCUNITASSIGNMENT(({r('IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.)')},{r('IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.)')}))")
    progetto = r(f"IFCPROJECT('{guid(modello + 'p')}',$,'{modello}',$,$,$,$,({contesto}),{unita})")
    base = posto((0, 0, 0))
    edificio = r(f"IFCBUILDING('{guid(modello + 'e')}',$,'Edificio',$,$,{base},$,$,.ELEMENT.,$,$,$)")
    r(f"IFCRELAGGREGATES('{guid(modello + 'a1')}',$,$,$,{progetto},({edificio}))")
    livelli = [(r(f"IFCBUILDINGSTOREY('{guid(modello + n)}',$,'{n}',$,$,{posto((0, 0, z), base)},$,$,.ELEMENT.,{z:.3f})"), z, []) for n, z in piani]
    r(f"IFCRELAGGREGATES('{guid(modello + 'a2')}',$,$,$,{edificio},({','.join(x[0] for x in livelli)}))")
    for classe, nome, (x0, y0, z0, x1, y1, z1), pset in elementi:
        linea = r(f"IFCPOLYLINE(({','.join(punto(*p) for p in ((0, 0), (x1 - x0, 0), (x1 - x0, y1 - y0), (0, y1 - y0), (0, 0)))}))")
        profilo = r(f"IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,$,{linea})")
        solido = r(f"IFCEXTRUDEDAREASOLID({profilo},$,{r('IFCDIRECTION((0.,0.,1.))')},{z1 - z0:.6f})")
        corpo = r(f"IFCSHAPEREPRESENTATION({contesto},'Body','SweptSolid',({solido}))")
        forma = r(f"IFCPRODUCTDEFINITIONSHAPE($,$,({corpo}))")
        coda = ",$" if classe.upper() in ("IFCWALL", "IFCSLAB", "IFCPIPESEGMENT", "IFCBEAM", "IFCSPACE") else ""
        if classe.upper() == "IFCSPACE":
            e = r(f"IFCSPACE('{guid(nome)}',$,'{nome}',$,$,{posto((x0, y0, z0), base)},{forma},$,.ELEMENT.,$,$)")
        else:
            e = r(f"{classe.upper()}('{guid(nome)}',$,'{nome}',$,$,{posto((x0, y0, z0), base)},{forma},$" + coda + ")")
        [x for x in livelli if x[1] <= z0 + 1e-9][-1][2].append(e)
        for nome_pset, valori in pset.items():
            prop = [r(f"IFCPROPERTYSINGLEVALUE('{k}',$,IFCLABEL('{v}'),$)") for k, v in valori.items()]
            s = r(f"IFCPROPERTYSET('{guid(nome + nome_pset)}',$,'{nome_pset}',$,({','.join(prop)}))")
            r(f"IFCRELDEFINESBYPROPERTIES('{guid(nome + nome_pset + 'r')}',$,$,$,({e}),{s})")
    for i, (piano, _, dentro) in enumerate(livelli):
        if dentro:
            r(f"IFCRELCONTAINEDINSPATIALSTRUCTURE('{guid(f'{modello}c{i}')}',$,$,$,({','.join(dentro)}),{piano})")
    testa = ("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\nFILE_NAME('x.ifc','2026-01-01T00:00:00',(''),(''),'','','');\n"
             "FILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n")  # fmt: skip
    return (testa + "\n".join(righe) + "\nENDSEC;\nEND-ISO-10303-21;\n").encode()
