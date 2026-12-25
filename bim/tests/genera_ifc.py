"""Genera gli IFC sintetici delle prove (tests/ifc). Serve ifcopenshell; i file sono versionati, quindi per eseguire le
prove Python non occorre. Geometrie note in metri, scritte in millimetri (o in piedi). GUID ricavati dai nomi: ogni
esecuzione produce gli stessi elementi.

    python tests/genera_ifc.py
"""

import math
import re
import uuid
import zipfile
from pathlib import Path

import ifcopenshell
import ifcopenshell.guid

CARTELLA = Path(__file__).parent / "ifc"


class Modello:
    def __init__(self, nome, schema="IFC4", piedi=False, origine=(0.0, 0.0, 0.0)):
        self.f = f = ifcopenshell.file(schema=schema)
        self.nome, self.v2, self.origine = nome, schema == "IFC2X3", origine
        self.scala = 1 / 0.3048 if piedi else 1000.0
        self.storia = None
        if self.v2:
            persona = f.create_entity("IfcPersonAndOrganization", f.create_entity("IfcPerson", FamilyName="Prova"),
                                      f.create_entity("IfcOrganization", Name="Prova"))
            app = f.create_entity("IfcApplication", persona.TheOrganization, "1", "Prova", "prova")
            self.storia = f.create_entity("IfcOwnerHistory", persona, app, None, "NOCHANGE", None, None, None, 0)
        metro = f.create_entity("IfcSIUnit", None, "LENGTHUNIT", None if piedi else "MILLI", "METRE")
        if piedi:
            esponenti = f.create_entity("IfcDimensionalExponents", 1, 0, 0, 0, 0, 0, 0)
            misura = f.create_entity("IfcMeasureWithUnit", f.create_entity("IfcRatioMeasure", 0.3048), metro)
            metro = f.create_entity("IfcConversionBasedUnit", esponenti, "LENGTHUNIT", "FOOT", misura)
        unita = f.create_entity("IfcUnitAssignment", [
            metro, f.create_entity("IfcSIUnit", None, "AREAUNIT", None, "SQUARE_METRE"),
            f.create_entity("IfcSIUnit", None, "VOLUMEUNIT", None, "CUBIC_METRE"),
            f.create_entity("IfcSIUnit", None, "MASSUNIT", "KILO", "GRAM")])
        self.contesto = f.create_entity("IfcGeometricRepresentationContext", None, "Model", 3, 1e-5, self.assi((0, 0, 0)), None)
        self.progetto = self.radice("IfcProject", "Progetto di prova", RepresentationContexts=[self.contesto], UnitsInContext=unita)
        self.sito = self.radice("IfcSite", "Sito", ObjectPlacement=self.posto(origine), CompositionType="ELEMENT")
        self.edificio = self.radice("IfcBuilding", "Edificio", ObjectPlacement=self.posto((0, 0, 0), su=self.sito), CompositionType="ELEMENT")
        self.piani = {}
        for n, z in (("Piano terra", 0.0), ("Piano primo", 3.5)):
            self.piani[n] = self.radice("IfcBuildingStorey", n, ObjectPlacement=self.posto((0, 0, z), su=self.edificio),
                                        CompositionType="ELEMENT", Elevation=z * self.scala)
        self.contenuti = {n: [] for n in self.piani}
        self.aggrega(self.progetto, [self.sito])
        self.aggrega(self.sito, [self.edificio])
        self.aggrega(self.edificio, list(self.piani.values()))

    def radice(self, classe, nome, guid=None, **altro):
        g = ifcopenshell.guid.compress(uuid.uuid5(uuid.NAMESPACE_URL, f"{classe}/{guid or nome}" if guid else f"{self.nome}/{classe}/{nome}").hex)
        return self.f.create_entity(classe, GlobalId=g, OwnerHistory=self.storia, Name=nome, **altro)

    def punto(self, *c):
        return self.f.create_entity("IfcCartesianPoint", [float(x) * self.scala for x in c])

    def verso(self, *c):
        return self.f.create_entity("IfcDirection", [float(x) for x in c])

    def assi(self, p, asse=None, x=None):
        return self.f.create_entity("IfcAxis2Placement3D", self.punto(*p), asse and self.verso(*asse), x and self.verso(*x))

    def posto(self, p, su=None, giro=0.0):
        x = (math.cos(math.radians(giro)), math.sin(math.radians(giro)), 0.0)
        return self.f.create_entity("IfcLocalPlacement", su and su.ObjectPlacement, self.assi(p, (0, 0, 1), x))

    def aggrega(self, padre, figli):
        self.radice("IfcRelAggregates", f"agg {padre.Name}", RelatingObject=padre, RelatedObjects=figli)

    def relazione(self, classe, nome, **altro):
        return self.radice(classe, nome, **altro)

    def prisma(self, classe, nome, p, profilo, altezza, piano="Piano terra", giro=0.0, guid=None, contenuto=True, **altro):
        """Profilo in pianta estruso in alto; p = posizione dell'origine del profilo, in metri, dal piano terra."""
        f = self.f
        linea = f.create_entity("IfcPolyline", [self.punto(*q) for q in [*profilo, profilo[0]]])
        solido = f.create_entity("IfcExtrudedAreaSolid", f.create_entity("IfcArbitraryClosedProfileDef", "AREA", None, linea),
                                 self.assi((0, 0, 0)), self.verso(0, 0, 1), float(altezza) * self.scala)
        rapp = f.create_entity("IfcShapeRepresentation", self.contesto, "Body", "SweptSolid", [solido])
        z = self.piani[piano].Elevation / self.scala
        e = self.radice(classe, nome, guid=guid, ObjectPlacement=self.posto((p[0], p[1], p[2] - z), su=self.piani[piano], giro=giro),
                        Representation=f.create_entity("IfcProductDefinitionShape", None, None, [rapp]), **altro)
        if contenuto:
            self.contenuti[piano].append(e)
        return e

    def scatola(self, classe, nome, box, **altro):
        x0, y0, z0, x1, y1, z1 = box
        a, b = x1 - x0, y1 - y0
        return self.prisma(classe, nome, (x0, y0, z0), [(0, 0), (a, 0), (a, b), (0, b)], z1 - z0, **altro)

    def proprieta(self, nome, valore, tipo="IfcLabel"):
        return self.f.create_entity("IfcPropertySingleValue", Name=nome, NominalValue=self.f.create_entity(tipo, valore))

    def pset(self, nome, proprieta, elementi):
        s = self.radice("IfcPropertySet", nome, HasProperties=proprieta)
        if elementi:
            self.radice("IfcRelDefinesByProperties", f"def {nome}", RelatedObjects=elementi, RelatingPropertyDefinition=s)
        return s

    def quantita(self, nome, valori, elementi):
        q = [self.f.create_entity(c, Name=n, **{campo: float(v)}) for c, n, campo, v in valori]
        s = self.radice("IfcElementQuantity", nome, Quantities=q)
        self.radice("IfcRelDefinesByProperties", f"def {nome}", RelatedObjects=elementi, RelatingPropertyDefinition=s)

    def scrivi(self):
        for n, e in self.contenuti.items():
            if e:
                self.radice("IfcRelContainedInSpatialStructure", f"cont {n}", RelatedElements=e, RelatingStructure=self.piani[n])
        percorso = CARTELLA / f"{self.nome}.ifc"
        testo = self.f.to_string()
        # data fissa nell'intestazione: il file cambia solo se cambia il contenuto
        testo = re.sub(r"(FILE_NAME\('[^']*',')[^']*(')", r"\g<1>2026-01-01T00:00:00\2", testo)
        percorso.write_text(testo, encoding="ascii", newline="\n")
        return percorso


def clash():
    m = Modello("clash")
    # 1. due travi che si incrociano: volume comune 0,3 × 0,3 × 0,5 = 0,045 m³, punto più interno a 150 mm dalle facce
    m.scatola("IfcBeam", "Trave X", (0, 0, 3, 4, 0.3, 3.5))
    m.scatola("IfcBeam", "Trave Y", (2, -2, 3, 2.3, 2, 3.5))
    # 2. un cubo di 20 cm al centro di un blocco di 1 m: nessun triangolo si tocca
    m.scatola("IfcBuildingElementProxy", "Blocco", (10, 0, 0, 11, 1, 1))
    m.scatola("IfcBuildingElementProxy", "Cubo interno", (10.4, 0.4, 0.4, 10.6, 0.6, 0.6))
    # 3. due pilastri a 50 mm
    m.scatola("IfcColumn", "Pilastro A", (20, 0, 0, 20.4, 0.4, 3))
    m.scatola("IfcColumn", "Pilastro B", (20.45, 0, 0, 20.85, 0.4, 3))
    # 4. la stessa lastra due volte
    m.scatola("IfcPlate", "Lastra", (30, 0, 0, 31, 0.02, 1))
    m.scatola("IfcPlate", "Lastra copia", (30, 0, 0, 31, 0.02, 1))
    # 5. solaio appoggiato con 5 mm di sovrapposizione e muro a filo
    m.scatola("IfcSlab", "Solaio 5 mm", (40, 0, 2.995, 44, 4, 3.2))
    m.scatola("IfcWall", "Muro sotto", (40, 0, 0, 44, 0.3, 3))
    m.scatola("IfcWall", "Muro a filo", (44, 0, 0, 44.3, 4, 3))
    # 6. solaio con una rientranza e pilastro a filo su tre lati: contatto dentro una forma concava
    m.prisma("IfcSlab", "Solaio con tasca", (50, 0, 3), [(0, 0), (4, 0), (4, 4), (2.4, 4), (2.4, 3.6), (2, 3.6), (2, 4), (0, 4)], 0.25)
    m.scatola("IfcColumn", "Pilastro in tasca", (52, 3.6, 0, 52.4, 4, 6))
    # 7. piatto di 8 mm che trafora una trave ruotata di 30°
    m.prisma("IfcBeam", "Trave ruotata", (60, 0, 3), [(0, 0), (4, 0), (4, 0.3), (0, 0.3)], 0.5, giro=30)
    m.prisma("IfcPlate", "Piatto 8 mm", (60 + 2 * math.cos(math.radians(30)), 1, 3.2), [(-1, -1), (1, -1), (1, 1), (-1, 1)], 0.008, giro=30)
    # 8. assieme: le due parti si compenetrano fra loro ma l'assieme non ha geometria
    a = m.radice("IfcElementAssembly", "Assieme", ObjectPlacement=m.posto((0, 0, 0), su=m.piani["Piano primo"]))
    m.contenuti["Piano primo"].append(a)
    parti = [m.scatola("IfcMember", f"Parte {i}", (70 + i * 0.05, 0, 4, 70.1 + i * 0.05, 1, 4.1), piano="Piano primo", contenuto=False) for i in (0, 1)]
    m.aggrega(a, parti)
    # 9. locale che contiene i pilastri: senza materia, non è un clash
    s = m.radice("IfcSpace", "101", ObjectPlacement=m.posto((19, -1, 0), su=m.piani["Piano terra"]), LongName="Locale tecnico")
    base = m.scatola("IfcBuildingElementProxy", "tmp", (0, 0, 0, 1, 1, 1), contenuto=False)
    s.Representation = base.Representation
    m.f.remove(base)
    profilo = s.Representation.Representations[0].Items[0]
    profilo.SweptArea.OuterCurve.Points = [m.punto(*q) for q in [(0, 0), (4, 0), (4, 3), (0, 3), (0, 0)]]
    profilo.Depth = 3000.0
    m.aggrega(m.piani["Piano terra"], [s])
    m.scrivi()


def impianto():
    """Un tubo che attraversa la «Trave X» di clash.ifc: primo elemento e quindi spostamento interno diversi."""
    m = Modello("impianto")
    m.scatola("IfcPipeSegment", "Tubo lontano", (100, 100, 10, 101, 100.1, 10.1))
    m.scatola("IfcPipeSegment", "Tubo", (0.95, -1, 3.2, 1.05, 1, 3.3))
    m.scrivi()


def lontano():
    """Coordinate cartografiche nel posizionamento del sito."""
    m = Modello("lontano", origine=(700000.0, 4900000.0, 25.0))
    m.scatola("IfcBeam", "Trave X", (0, 0, 3, 4, 0.3, 3.5))
    m.scatola("IfcBeam", "Trave Y", (2, -2, 3, 2.3, 2, 3.5))
    m.scrivi()


def dati(nome="dati", versione=1):
    m = Modello(nome)
    f = m.f
    muro = m.scatola("IfcWall", "Muro 1", (1, 2, 3.5, 6, 2.3 if versione == 1 else 2.35, 6.5), piano="Piano primo", guid="muro1", Tag="M-001")
    porta = m.scatola("IfcDoor", "Porta 1", (2, 2, 3.5, 2.9, 2.1, 5.6), piano="Piano primo", guid="porta1", OverallHeight=2100.0)
    if versione == 1:
        m.scatola("IfcFurniture", "Armadio", (4, 3, 3.5, 5, 3.5, 5.5), piano="Piano primo", guid="armadio")
    else:
        m.scatola("IfcFurniture", "Tavolo", (4, 3, 3.5, 5, 3.5, 4.3), piano="Piano primo", guid="tavolo")

    comune = m.pset("Pset_WallCommon", [m.proprieta("Reference", "TIPO"), m.proprieta("IsExternal", False, "IfcBoolean")], [])
    tipo = m.radice("IfcWallType", "Muro 30 cm", PredefinedType="SOLIDWALL", HasPropertySets=[comune])
    m.radice("IfcRelDefinesByType", "tipo muro", RelatedObjects=[muro], RelatingType=tipo)
    m.pset("Pset_WallCommon", [
        m.proprieta("IsExternal", True, "IfcBoolean"), m.proprieta("FireRating", "REI 120" if versione == 1 else "REI 60"),
        m.proprieta("ThermalTransmittance", 0.28, "IfcThermalTransmittanceMeasure"),
        f.create_entity("IfcPropertyEnumeratedValue", Name="Status", EnumerationValues=[f.create_entity("IfcLabel", "NEW")]),
        f.create_entity("IfcPropertyBoundedValue", Name="Temperatura", UpperBoundValue=f.create_entity("IfcReal", 30.0),
                        LowerBoundValue=f.create_entity("IfcReal", 5.0)),
        f.create_entity("IfcPropertyListValue", Name="Colori", ListValues=[f.create_entity("IfcLabel", x) for x in ("bianco", "grigio")]),
        f.create_entity("IfcComplexProperty", Name="Finitura", UsageName="uso", HasProperties=[m.proprieta("Interna", "intonaco à è")]),
    ], [muro])
    m.quantita("Qto_WallBaseQuantities", [
        ("IfcQuantityLength", "Length", "LengthValue", 5000), ("IfcQuantityArea", "NetSideArea", "AreaValue", 13.11),
        ("IfcQuantityVolume", "NetVolume", "VolumeValue", 4.5), ("IfcQuantityWeight", "GrossWeight", "WeightValue", 9000),
        ("IfcQuantityCount", "Pezzi", "CountValue", 3)], [muro])
    cls, iso = (f.create_entity("IfcMaterial", Name=n) for n in ("Calcestruzzo", "Lana di roccia"))
    strati = f.create_entity("IfcMaterialLayerSet", [f.create_entity("IfcMaterialLayer", x, s) for x, s in ((cls, 200.0), (iso, 100.0))], "Strati")
    uso = f.create_entity("IfcMaterialLayerSetUsage", strati, "AXIS2", "POSITIVE", 0.0)
    m.radice("IfcRelAssociatesMaterial", "mat muro", RelatedObjects=[muro], RelatingMaterial=uso)
    legno = f.create_entity("IfcMaterial", Name="Legno")
    m.radice("IfcRelAssociatesMaterial", "mat porta", RelatedObjects=[porta], RelatingMaterial=legno)
    sistema = f.create_entity("IfcClassification", Name="Uniclass 2015")
    voce = f.create_entity("IfcClassificationReference", None, "EF_25_10", "Walls", sistema)
    m.radice("IfcRelAssociatesClassification", "classe muro", RelatedObjects=[muro], RelatingClassification=voce)
    m.scrivi()


def piedi():
    m = Modello("piedi", schema="IFC2X3", piedi=True)
    t = m.scatola("IfcBeam", "Trave in piedi", (1, 2, 3, 5, 2.3, 3.5))
    m.quantita("BaseQuantities", [("IfcQuantityLength", "Length", "LengthValue", 4 / 0.3048)], [t])
    m.scrivi()


if __name__ == "__main__":
    CARTELLA.mkdir(exist_ok=True)
    clash()
    impianto()
    lontano()
    dati()
    dati("dati_v2", 2)
    piedi()
    with zipfile.ZipFile(CARTELLA / "piedi.ifczip", "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo("piedi.ifc", (2026, 1, 1, 0, 0, 0)), (CARTELLA / "piedi.ifc").read_bytes(), zipfile.ZIP_DEFLATED)
