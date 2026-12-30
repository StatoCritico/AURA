"""Il servizio `bim` finto con in più POST /api/ids: ogni specifica fallisce sugli elementi indicati in `falliti`."""

from __future__ import annotations

import json
import re

import httpx

from common.tests.bim_finto import MURO, ServizioFinto

IDS = """<ids xmlns="http://standards.buildingsmart.org/IDS"><info><title>Requisiti del fuoco</title></info><specifications>
<specification name="Muri REI" ifcVersion="IFC4"><applicability minOccurs="1" maxOccurs="unbounded"><entity><name><simpleValue>IFCWALL</simpleValue></name></entity></applicability>
<requirements><property cardinality="required"><propertySet><simpleValue>Pset_WallCommon</simpleValue></propertySet><baseName><simpleValue>FireRating</simpleValue></baseName></property></requirements></specification>
<specification name="Almeno una scala" ifcVersion="IFC4"><applicability minOccurs="1" maxOccurs="unbounded"><entity><name><simpleValue>IFCSTAIR</simpleValue></name></entity></applicability>
<requirements/></specification></specifications></ids>""".encode()  # fmt: skip


class ServizioConIds(ServizioFinto):
    def __init__(self):
        super().__init__()
        self.falliti: list[str] = [MURO]
        self.scala = True  # la seconda specifica è superata
        self.ids_ricevuti: list[tuple[dict, dict]] = []  # (specifiche, parametri)

    async def __call__(self, r: httpx.Request) -> httpx.Response:
        if r.url.path != "/api/ids" or self.guasti:
            return await super().__call__(r)
        corpo = await r.aread()
        self.richieste.append((r.url.path, corpo))
        parti = {re.search(rb'name="(\w+)"', p).group(1).decode(): p.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n", 1)[0]
                 for p in corpo.split(b"--" + r.headers["content-type"].split("boundary=")[1].encode()) if b"\r\n\r\n" in p}  # fmt: skip
        ids, p = json.loads(parti["ids"]), json.loads(parti["parametri"])
        self.ids_ricevuti.append((ids, p))
        esiti = [{"chiave": f"s0.{g}", "specifica": ids["specifiche"][0]["nome"], "versione": p["versioni"][0], "id": 10, "guid": g, "classe": "IfcWall",
                  "nome": "Muro 1", "superato": False, "motivi": ["Manca la proprietà FireRating"], "motivo": "Manca la proprietà FireRating"} for g in self.falliti]  # fmt: skip
        n, falliti = len(ids["specifiche"]), len(esiti)
        spec = [{"nome": s["nome"], "esito": "superata", "applicabili": 3, "superati": 3, "falliti": 0} for s in ids["specifiche"]]
        spec[0] |= {"esito": "non_superata" if falliti else "superata", "falliti": falliti, "superati": 3 - falliti}
        if n > 1 and not self.scala:
            spec[1] |= {"esito": "non_superata", "applicabili": 0, "superati": 0}
        return httpx.Response(200, json={"riepilogo": {
            "file": p["file"], "titolo": ids["titolo"], "versioni": p["versioni"], "specifiche": spec, "superate": sum(s["esito"] == "superata" for s in spec),
            "non_superate": sum(s["esito"] == "non_superata" for s in spec), "non_eseguite": 0, "elementi_falliti": falliti}, "esiti": esiti})  # fmt: skip
