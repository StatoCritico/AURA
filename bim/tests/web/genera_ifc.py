"""Genera i modelli IFC sintetici delle prove del visualizzatore (nessun dato vero).

    python genera_ifc.py <cartella>

- edificio_v1.ifc / edificio_v2.ifc: due piani con muri, solai, pilastri, porte, finestre, locali e una scala composta;
  la v2 ha un muro tolto, un pilastro in più e una proprietà cambiata (per il confronto fra versioni);
- impianti.ifc: tubazioni che attraversano i muri (per le interferenze);
- lontano.ifc: coordinate geografiche, lontane dall'origine."""

import hashlib
import sys
from pathlib import Path

import ifcopenshell
import ifcopenshell.guid
import numpy as np
from ifcopenshell.api import run


def guid(nome: str) -> str:
    """GUID stabile: due versioni dello stesso elemento hanno lo stesso."""
    return ifcopenshell.guid.compress(hashlib.md5(nome.encode()).hexdigest())  # noqa: S324


class Modello:
    def __init__(self, titolo: str):
        self.f = f = run("project.create_file", version="IFC4")
        self.progetto = self._entita("IfcProject", titolo, "progetto")
        run("unit.assign_unit", f, length={"is_metric": True, "raw": "METERS"})
        contesto = run("context.add_context", f, context_type="Model")
        self.corpo = run("context.add_context", f, context_type="Model", context_identifier="Body",
                         target_view="MODEL_VIEW", parent=contesto)  # fmt: skip
        sito = self._entita("IfcSite", "Sito di prova", "sito")
        edificio = self._entita("IfcBuilding", "Edificio di prova", "edificio")
        run("aggregate.assign_object", f, products=[sito], relating_object=self.progetto)
        run("aggregate.assign_object", f, products=[edificio], relating_object=sito)
        self.piani = []
        for nome, quota in (("Piano terra", 0.0), ("Piano primo", 3.3)):
            p = self._entita("IfcBuildingStorey", nome, nome)
            p.Elevation = quota
            m = np.eye(4)
            m[2, 3] = quota
            run("geometry.edit_object_placement", f, product=p, matrix=m)
            run("aggregate.assign_object", f, products=[p], relating_object=edificio)
            self.piani.append(p)
        self.tipi, self.materiali = {}, {}

    def _entita(self, classe: str, nome: str, chiave: str):
        e = run("root.create_entity", self.f, ifc_class=classe, name=nome)
        e.GlobalId = guid(chiave)
        return e

    def _stile(self, nome: str, rgb):
        stile = run("style.add_style", self.f, name=nome)
        run("style.add_surface_style", self.f, style=stile, ifc_class="IfcSurfaceStyleShading",
            attributes={"SurfaceColour": {"Name": None, "Red": rgb[0], "Green": rgb[1], "Blue": rgb[2]}, "Transparency": rgb[3] if len(rgb) > 3 else 0.0})  # fmt: skip
        return stile

    def solido(self, classe, nome, piano, box, tipo=None, materiale=None, colore=None, pset=None, codice=None):
        """Parallelepipedo box = (x, y, z, dx, dy, dz) in metri assoluti."""
        f = self.f
        x, y, z, dx, dy, dz = box
        e = self._entita(classe, nome, f"{classe}/{nome}")
        if codice:
            e.Tag = codice
        profilo = f.createIfcRectangleProfileDef("AREA", None, f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((dx / 2, dy / 2))), dx, dy)
        estruso = f.createIfcExtrudedAreaSolid(profilo, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))),
                                               f.createIfcDirection((0.0, 0.0, 1.0)), dz)  # fmt: skip
        r = f.createIfcShapeRepresentation(self.corpo, "Body", "SweptSolid", [estruso])
        run("geometry.assign_representation", f, product=e, representation=r)
        if colore:
            run("style.assign_representation_styles", f, shape_representation=r, styles=[self._stile(classe, colore)])
        m = np.eye(4)
        m[:3, 3] = (x, y, z)
        run("geometry.edit_object_placement", f, product=e, matrix=m)
        if classe == "IfcSpace":
            run("aggregate.assign_object", f, products=[e], relating_object=self.piani[piano])
        elif piano is not None:
            run("spatial.assign_container", f, products=[e], relating_structure=self.piani[piano])
        if tipo:
            k = (classe, tipo)
            if k not in self.tipi:
                self.tipi[k] = self._entita(f"{classe}Type", tipo, f"tipo/{classe}/{tipo}")
            run("type.assign_type", f, related_objects=[e], relating_type=self.tipi[k])
        if materiale:
            if materiale not in self.materiali:
                self.materiali[materiale] = run("material.add_material", f, name=materiale)
            run("material.assign_material", f, products=[e], material=self.materiali[materiale])
        for n, valori in (pset or {}).items():
            run("pset.edit_pset", f, pset=run("pset.add_pset", f, product=e, name=n), properties=valori)
        return e

    def quantita(self, e, nome, valori):
        run("pset.edit_qto", self.f, qto=run("pset.add_qto", self.f, product=e, name=nome), properties=valori)

    def foro(self, muro, nome, box):
        a = self.solido("IfcOpeningElement", nome, None, box)
        run("feature.add_feature", self.f, feature=a, element=muro)
        return a

    def riempi(self, foro, elemento):
        run("feature.add_filling", self.f, opening=foro, element=elemento)


L, P, S = 12.0, 8.0, 0.3  # lunghezza, profondità, spessore dei muri


def edificio(versione: int) -> ifcopenshell.file:
    m = Modello("Edificio sintetico")
    muro = (0.86, 0.83, 0.76)
    for n in (0, 1):
        z = 3.3 * n
        t = "PT" if n == 0 else "P1"
        m.solido("IfcSlab", f"Solaio {t}", n, (0, 0, z - 0.3, L, P, 0.3), "Laterocemento 30", "Calcestruzzo", (0.6, 0.6, 0.62),
                 {"Pset_SlabCommon": {"LoadBearing": True, "FireRating": "REI 120"}}, f"S{n}01")  # fmt: skip
        esterni = [("sud", (0, 0, z, L, S, 3)), ("nord", (0, P - S, z, L, S, 3)), ("ovest", (0, S, z, S, P - 2 * S, 3)), ("est", (L - S, S, z, S, P - 2 * S, 3))]
        for lato, box in esterni:
            e = m.solido("IfcWall", f"Muro {lato} {t}", n, box, "Esterno 30", "Laterizio", muro,
                         {"Pset_WallCommon": {"IsExternal": True, "FireRating": "REI 60" if versione == 1 or lato != "sud" else "REI 120", "ThermalTransmittance": 0.24 + 0.01 * n}}, f"M{n}{lato[0].upper()}")  # fmt: skip
            m.quantita(e, "Qto_WallBaseQuantities", {"GrossSideArea": max(box[3], box[4]) * 3.0, "NetVolume": box[3] * box[4] * 3.0})
            if lato == "sud":
                for k in (0, 1, 2):
                    if n == 0 and k == 1:
                        b = (5.4, 0, z, 1.2, S, 2.1)
                        porta = m.solido("IfcDoor", "Porta d'ingresso", n, (5.4, 0.1, z, 1.2, 0.08, 2.1), "Portoncino 120x210", "Acciaio", (0.45, 0.3, 0.2),
                                         {"Pset_DoorCommon": {"FireRating": "EI 60", "IsExternal": True}})  # fmt: skip
                        m.riempi(m.foro(e, f"Foro porta {t}", b), porta)
                    else:
                        x = 1.6 + 3.7 * k
                        f = m.solido("IfcWindow", f"Finestra {t}-{k + 1}", n, (x, 0.12, z + 0.9, 1.4, 0.06, 1.5), "Finestra 140x150", "Vetro", (0.55, 0.75, 0.9, 0.5),
                                     {"Pset_WindowCommon": {"ThermalTransmittance": 1.3}})  # fmt: skip
                        m.riempi(m.foro(e, f"Foro finestra {t}-{k + 1}", (x, 0, z + 0.9, 1.4, S, 1.5)), f)
        # il tramezzo del primo piano non ha la resistenza al fuoco: serve a far fallire l'IDS
        m.solido("IfcWall", f"Tramezzo A {t}", n, (6, S, z, 0.1, P - 2 * S - 2.5, 3), "Tramezzo 10", "Cartongesso", (0.95, 0.95, 0.93),
                 {"Pset_WallCommon": {"IsExternal": False, **({"FireRating": "EI 30"} if n == 0 else {})}})  # fmt: skip
        if versione == 1 or n == 1:
            m.solido("IfcWall", f"Tramezzo B {t}", n, (S, 4.2, z, 5.7, 0.1, 3), "Tramezzo 10", "Cartongesso", (0.95, 0.95, 0.93),
                     {"Pset_WallCommon": {"IsExternal": False, "FireRating": "EI 30"}})  # fmt: skip
        for i, x in enumerate((3.0, 9.0)):
            m.solido("IfcColumn", f"Pilastro {t}-{i + 1}", n, (x, 5.5, z, 0.3, 0.3, 3), "30x30", "Calcestruzzo", (0.55, 0.57, 0.6), {"Pset_ColumnCommon": {"LoadBearing": True}})
        for nome, box in ((f"Atrio {t}", (6.1, S, z, 5.6, P - 2 * S, 2.8)), (f"Ufficio {t}", (S, S, z, 5.7, 3.9, 2.8)), (f"Deposito {t}", (S, 4.3, z, 5.7, 3.4, 2.8))):
            m.solido("IfcSpace", nome, n, box, None, None, (0.6, 0.8, 0.6, 0.6))
    if versione == 2:
        m.solido("IfcColumn", "Pilastro PT-3", 0, (6.5, 6.8, 0, 0.3, 0.3, 3), "30x30", "Calcestruzzo", (0.55, 0.57, 0.6), {"Pset_ColumnCommon": {"LoadBearing": True}})
    m.solido("IfcRoof", "Copertura", 1, (-0.3, -0.3, 6.3, L + 0.6, P + 0.6, 0.25), "Piana", "Calcestruzzo", (0.65, 0.35, 0.28))
    scala = m._entita("IfcStair", "Scala principale", "IfcStair/principale")
    run("spatial.assign_container", m.f, products=[scala], relating_structure=m.piani[0])
    for i in range(10):
        g = m.solido("IfcStairFlight", f"Gradino {i + 1}", None, (10.2, 2.0 + 0.3 * i, 0, 1.4, 0.3, 0.165 * (i + 1)), "Gradino", "Calcestruzzo", (0.7, 0.7, 0.68))
        run("aggregate.assign_object", m.f, products=[g], relating_object=scala)
    return m.f


def impianti() -> ifcopenshell.file:
    m = Modello("Impianti sintetici")
    for n in (0, 1):
        z = 3.3 * n + 2.5
        t = "PT" if n == 0 else "P1"
        m.solido("IfcPipeSegment", f"Tubo dorsale {t}", n, (1, 6.6, z, 10.8, 0.12, 0.12), "DN100", "Acciaio", (0.85, 0.2, 0.2), {"Pset_PipeSegmentTypeCommon": {"NominalDiameter": 100.0}})
        for i, x in enumerate((2.0, 4.5, 7.5)):
            m.solido("IfcPipeSegment", f"Tubo {t}-{i + 1}", n, (x, 1, z, 0.06, 5.6, 0.06), "DN50", "Acciaio", (0.85, 0.2, 0.2), {"Pset_PipeSegmentTypeCommon": {"NominalDiameter": 50.0}})
    m.solido("IfcPump", "Pompa P1", 0, (10.5, 6.4, 0, 0.6, 0.6, 0.9), "In linea", "Ghisa", (0.15, 0.45, 0.3))
    return m.f


def lontano() -> ifcopenshell.file:
    """Due blocchi con coordinate geografiche: la libreria sposta il modello vicino all'origine, l'IFC no."""
    m = Modello("Coordinate geografiche")
    x, y, z = 712_000.0, 4_928_000.0, 25.0
    m.solido("IfcWall", "Muro lontano", 0, (x, y, z, 10, 0.3, 3), "Esterno 30", "Laterizio", (0.86, 0.83, 0.76))
    m.solido("IfcColumn", "Pilastro lontano", 0, (x + 20, y + 5, z, 0.4, 0.4, 4), "40x40", "Calcestruzzo", (0.55, 0.57, 0.6))
    return m.f


if __name__ == "__main__":
    dove = Path(sys.argv[1])
    dove.mkdir(parents=True, exist_ok=True)
    for nome, f in (("edificio_v1", edificio(1)), ("edificio_v2", edificio(2)), ("impianti", impianti()), ("lontano", lontano())):
        f.write(str(dove / f"{nome}.ifc"))
        print(nome, len(f.by_type("IfcProduct")), "prodotti")
