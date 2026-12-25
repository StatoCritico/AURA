"""Servizio `bim` finto per i test (httpx.MockTransport): conversione, clash, confronto, con guasti a richiesta."""

from __future__ import annotations

import io
import json
import zipfile

import httpx

from common.bim.cliente import ClienteBim

CHIAVE = "chiave-di-prova"
MURO, PORTA, SOLAIO = "0aaaaaaaaaaaaaaaaaaaa1", "0AAAAAAAAAAAAAAAAAAAA1", "1bbbbbbbbbbbbbbbbbbbb2"  # i primi due differiscono per le maiuscole

IFC = (b"ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\nFILE_NAME('x.ifc','',(''),(''),'','','');\nFILE_SCHEMA(('IFC4'));\n"
       b"ENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n")  # fmt: skip


def indice(muri: int = 1) -> dict:
    elementi = [
        {"id": 10 + i, "guid": MURO if i == 0 else f"2{i:021d}", "classe": "IFCWALL", "tipo": "Muro 30", "nome": f"Muro {i + 1}", "codice": None,
         "piano": 1, "materiali": ["Laterizio", "Intonaco"], "pset": {"Pset_WallCommon": {"FireRating": "REI 120", "IsExternal": True},
                                                                       "Note.uso": {"sigla.a": "=1+1"}},
         "quantita": {"NetVolume": 1.5, "Height": 3.0}, "box": [0, 0, 0, 1, 1, 3]} for i in range(muri)]  # fmt: skip
    elementi += [
        {"id": 100, "guid": PORTA, "classe": "IFCDOOR", "tipo": None, "nome": "Porta à", "codice": "P1", "piano": 1, "materiali": [],
         "pset": {"Pset_DoorCommon": {"FireRating": "EI 60", "IsExternal": False}}, "quantita": {"Width": "0,90"}, "box": None},
        {"id": 101, "guid": SOLAIO, "classe": "IFCSLAB", "tipo": None, "nome": "=SOMMA(A1)", "codice": None, "piano": 2,
         "materiali": ["Calcestruzzo"], "pset": {}, "quantita": {"NetVolume": 10.0}, "box": [0, 0, 3, 5, 5, 3.3]},
    ]  # fmt: skip
    return {"schema": "IFC4", "progetto": {"nome": "Prova \"elementi\": [1, 2]"}, "elementi": elementi,
            "piani": [{"id": 1, "guid": "p1", "nome": "Terra", "quota": 0}, {"id": 2, "guid": "p2", "nome": "Primo", "quota": 3}], "spaziale": {}}  # fmt: skip


class ServizioFinto:
    """`guasti`: coda di risposte (codice, intestazioni) o eccezioni httpx da dare al posto di quella giusta."""

    def __init__(self):
        self.guasti: list = []
        self.richieste: list[tuple[str, bytes]] = []
        self.in_corso = 0
        self.clash = {"riepilogo": {"coppie_provate": 3, "trovati": 1, "troncato": False, "secondi": 0.1}, "esiti": [
            {"chiave": "ab12", "a": {"modello": 0, "id": 10, "guid": MURO, "classe": "IFCWALL", "nome": "Muro 1"},
             "b": {"modello": 1, "id": 100, "guid": PORTA, "classe": "IFCDOOR", "nome": "Porta"}, "tipo": "rigido", "distanza_mm": -12.5,
             "punto": [1, 2, 3], "box": [0, 1, 2, 2, 3, 4]}]}  # fmt: skip

    async def __call__(self, r: httpx.Request) -> httpx.Response:
        corpo = await r.aread()
        if r.url.path == "/versione":
            return httpx.Response(200, json={"servizio": "1.0.0", "componenti": {"web-ifc": "0.0.81"}, "node": "22"})
        if r.url.path == "/healthz":
            return httpx.Response(200, json={"stato": "ok", "in_corso": self.in_corso, "parallele": 1})
        self.richieste.append((r.url.path, corpo))
        if r.headers.get("X-API-Key") != CHIAVE:
            return httpx.Response(401, json={"errore": "chiave"})
        if self.guasti:
            g = self.guasti.pop(0)
            if isinstance(g, Exception):
                raise g
            return httpx.Response(g[0], json={"errore": g[1], "dettagli": None}, headers=g[2] if len(g) > 2 else {})
        if r.url.path == "/api/converti":
            uscita = io.BytesIO()
            with zipfile.ZipFile(uscita, "w") as z:
                z.writestr("modello.frag", b"FRAG" + corpo[:20])
                z.writestr("indice.json", json.dumps(indice(), ensure_ascii=False))
                z.writestr("esito.json", json.dumps({"schema": "IFC4", "statistiche": {"elementi": 3}, "avvisi": [], "componenti": {"web-ifc": "0.0.81"}}))
            return httpx.Response(200, content=uscita.getvalue())
        if r.url.path == "/api/clash":
            return httpx.Response(200, json=self.clash)
        return httpx.Response(200, json={"riepilogo": {"aggiunti": 1, "tolti": 1, "modificati": 1, "invariati": 0}, "aggiunti": [
            {"id": 1, "guid": MURO, "classe": "IFCWALL", "nome": "M"}], "tolti": [{"id": 2, "guid": PORTA, "classe": "IFCDOOR", "nome": "P"}],
            "modificati": [{"id": 3, "guid": SOLAIO, "classe": "IFCSLAB", "nome": "S", "modifiche": [{"campo": "nome", "prima": "a", "dopo": "b"}]}]})  # fmt: skip

    def cliente(self, chiave: str = CHIAVE) -> ClienteBim:
        return ClienteBim("http://bim:8080", chiave, http=httpx.AsyncClient(transport=httpx.MockTransport(self)))
