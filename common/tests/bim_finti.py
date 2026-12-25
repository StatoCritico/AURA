"""Finto bSDD (stesse rotte, parametri e forme di risposta dell'API vera, verificate il 24/12/2026; contenuti inventati),
ontologia e indice di prova per i test della voce BIM."""

from __future__ import annotations

from typing import Any

import httpx

DIZIONARIO = "https://identifier.buildingsmart.org/uri/prova/impianti/1.0"
_TESTATA = {"code": "impianti", "uri": DIZIONARIO, "name": "Impianti di prova", "version": "1.0", "organizationCodeOwner": "prova",
            "organizationNameOwner": "Organizzazione di prova", "defaultLanguageCode": "EN", "isLatestVersion": True, "isVerified": False,
            "isPrivate": False, "license": "CC BY 4.0", "licenseUrl": "https://creativecommons.org/licenses/by/4.0/", "status": "Active"}  # fmt: skip


def _uri(codice: str) -> str:
    return f"{DIZIONARIO}/class/{codice}"


class FintoBsdd:
    """[classi]: quante classi ha il dizionario (oltre 1000 servono più pagine)."""

    def __init__(self, classi: int = 4):
        self.richieste: list[httpx.Request] = []
        self.guasto: int | Exception | None = None
        self.lenti = 0  # quante risposte 429 prima di quella buona
        self.classi = [{"uri": _uri("Macchina"), "code": "Macchina", "name": "Machine", "classType": "Class", "referenceCode": "Macchina"},
                       {"uri": _uri("Gruppo"), "code": "Gruppo", "name": "Property group", "classType": "GroupOfProperties"}]
        self.classi += [{"uri": _uri(f"M{n}"), "code": f"M{n}", "name": f"Machine {n}", "classType": "Class", "referenceCode": f"M{n}",
                         "parentClassCode": "Macchina", "descriptionPart": f"Description {n}"} for n in range(classi - 2)]  # fmt: skip

    def http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self._rispondi))

    def _rispondi(self, r: httpx.Request) -> httpx.Response:
        self.richieste.append(r)
        if isinstance(self.guasto, Exception):
            raise self.guasto
        if self.lenti:
            self.lenti -= 1
            return httpx.Response(429, json={"statusCode": 429, "message": "Rate limit is exceeded."})
        if self.guasto:
            return httpx.Response(self.guasto, text="<html>errore</html>")
        p = r.url.params
        if r.url.path == "/api/Dictionary/v1/Classes":
            # senza Offset il limite predefinito e massimo è 1000, con Offset il predefinito è 100
            inizio, limite = int(p.get("Offset", 0)), min(int(p.get("Limit", 100 if "Offset" in p else 1000)), 1000)
            pagina = self.classi[inizio:inizio + limite]
            return httpx.Response(200, json={"classes": pagina, "classesTotalCount": len(self.classi), "classesOffset": inizio,
                                             "classesCount": len(pagina), **_TESTATA})  # fmt: skip
        if r.url.path == "/api/Dictionary/v1":
            return httpx.Response(200, json={"dictionaries": [_TESTATA], "totalCount": 1, "offset": 0, "count": 1})
        if r.url.path == "/api/Class/v1":
            uri = p["Uri"]
            if uri != _uri("Macchina"):
                return httpx.Response(400, json={"message": f"Class with URI '{uri}' not found", "uri": uri, "statusCode": 400})
            c = {"classType": "Class", "referenceCode": "Macchina", "code": "Macchina", "name": "Machine", "uri": uri,
                 "definition": "A machine", "dictionaryUri": DIZIONARIO, "relatedIfcEntityNames": ["IfcPump"]}
            if p.get("IncludeChildClassReferences") == "true":
                c["childClassReferences"] = [{"uri": _uri("M0"), "name": "Machine 0", "code": "M0"}]
            return httpx.Response(200, json=c)
        if r.url.path == "/api/Class/Properties/v1":
            uri = p["ClassUri"]
            tutte = [{"name": f"Base {n}", "uri": f"{uri}/prop/Pset_X/Base{n}", "dataType": "String", "ifcDataType": "IfcLabel",
                      "allowedValues": [{"uri": "u", "code": "A", "value": "A"}, {"uri": "u", "code": "B", "value": "B"}],
                      "propertyCode": f"Base{n}", "propertyUri": f"{DIZIONARIO}/prop/Base{n}", "propertySet": "Pset_X",
                      "propertyStatus": "Active", "propertyValueKind": "Single"} for n in range(1200)]  # fmt: skip
            inizio, limite = int(p.get("Offset", 0)), min(int(p.get("Limit", 100)), 1000)
            pagina = tutte[inizio:inizio + limite]
            return httpx.Response(200, json={"classUri": uri, "classProperties": pagina, "totalCount": len(tutte), "offset": inizio, "count": len(pagina)})
        if r.url.path == "/api/TextSearch/v2":
            return httpx.Response(200, json={"classes": [{"dictionaryUri": DIZIONARIO, "name": "Machine", "code": "Macchina", "uri": _uri("Macchina"),
                                                          "classType": "Class", "description": "A machine", "relatedIfcEntityNames": []}],
                                             "dictionaries": [{"uri": DIZIONARIO, "code": "impianti", "name": "Impianti di prova", "version": "1.0"}],
                                             "properties": [], "totalCount": 1, "offset": 0, "count": 1})  # fmt: skip
        return httpx.Response(404)


# categorie inventate per i test: non sono quelle di nessun ente
ONTOLOGIA: dict[str, Any] = {
    "formato": "aura-ontologia-bim", "versione": 1,
    "classi": [
        {"codice": "IMP", "nome": "Impianti"},
        {"codice": "PMP", "nome": "Pompe", "padre": "IMP", "classe_ifc": "IfcPump", "codice_categoria": "PMP", "colore": "#1F77B4",
         "descrizione": "Pompe di ogni tipo, \"anche\" in vasca\nseconda riga: è così",
         "proprieta": [
             {"pset": "Ente_Asset", "nome": "Codice", "tipo": "testo", "obbligatoria": True, "valori": {"modello": "PMP-[0-9]{3}"}},
             {"pset": "Ente_Asset", "nome": "Potenza", "tipo": "IfcPowerMeasure", "unita": "kW", "obbligatoria": True,
              "valori": {"minimo": 0.5, "massimo": 100}},
             {"pset": "Ente_Asset", "nome": "Stato", "tipo": "testo", "valori": {"ammessi": ["buono", "da sostituire"]},
              "uri": "https://example.org/prop/stato"}]},
        {"codice": "PMP.CIR", "nome": "Circolatori", "padre": "PMP", "classe_ifc": "IfcPump", "tipo_predefinito": "CIRCULATOR"},
        {"codice": "MUR", "nome": "Muri", "classe_ifc": "IfcWall",
         "proprieta": [{"pset": "Pset_WallCommon", "nome": "IsExternal", "tipo": "booleano", "obbligatoria": True}]},
        {"codice": "QDR", "nome": "Quadri", "padre": "IMP", "codice_categoria": "QDR", "classe_ifc": "IfcElectricDistributionBoard"},
    ],
    "relazioni": [{"da": "PMP", "tipo": "parte_di", "a": "IMP"}, {"da": "QDR", "tipo": "alimenta", "a": "PMP"},
                  {"da": "QDR", "tipo": "alimenta", "a": "QDR"}, {"da": "PMP", "tipo": "in_garanzia_con", "a": "IMP"}],
}  # fmt: skip


def elemento(n: int, classe: str, **altro: Any) -> dict[str, Any]:
    """Un elemento come lo scrive il servizio `bim` in indice.json."""
    return {"id": n, "guid": f"GuidDiProva{n:011d}", "classe": classe, "tipo": None, "tipo_predefinito": None, "nome": f"Elemento {n}",
            "codice": None, "piano": 90, "materiali": [], "classificazioni": [], "pset": {}, "quantita": {}, "box": None, "geometria": None} | altro  # fmt: skip


def _asset(**p: Any) -> dict[str, Any]:
    return {"Ente_Asset": p}


INDICE: dict[str, Any] = {
    "schema": "IFC4", "progetto": {"nome": "Prova"}, "unita": {}, "piani": [{"id": 90, "guid": "p", "nome": "Piano terra", "quota": 0}],
    "elementi": [
        elemento(1, "IfcPump", pset=_asset(Codice="PMP-001", Potenza=5, Stato="buono")),
        elemento(2, "IfcPump", tipo_predefinito="CIRCULATOR", pset=_asset(Codice="7", Potenza=500)),
        elemento(3, "IfcWallStandardCase", pset={"Pset_WallCommon": {"IsExternal": False}}, quantita={"NetSideArea": 12.5},
                 materiali=["Laterizio"]),
        elemento(4, "IfcWall", quantita={"NetSideArea": 7.5}),
        elemento(5, "IfcDoor", nome="Porta REI"),
        elemento(6, "IfcBuildingElementProxy", nome="QDR-01"),
    ],
    "spaziale": {},
}  # fmt: skip
