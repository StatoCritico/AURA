"""Registro npm e servizio `bim` finti per i test degli aggiornamenti della libreria BIM. I vincoli sono quelli veri delle
versioni di dicembre 2026 (registry.npmjs.org), ridotti ai campi usati."""

from __future__ import annotations

from urllib.parse import unquote

import httpx

URL = "http://bim.prova:8080"
_PEER = {"three": ">=0.182.0", "web-ifc": ">=0.0.77"}
INIZIALI = {
    "@thatopen/components": ("3.6.1", "engine_components", {**_PEER, "@thatopen/fragments": "~3.6.0"}),
    "@thatopen/components-front": ("3.6.2", "engine_components",
                                   {**_PEER, "@thatopen/fragments": "~3.6.0", "@thatopen/components": "^3.6.0"}),
    "@thatopen/fragments": ("3.6.2", "engine_fragment", _PEER),
    "web-ifc": ("0.0.81", "engine_web-ifc", {}),
    "three": ("0.184.0", "three.js", {}),
}  # fmt: skip


class Rete:
    def __init__(self):
        self.servizio = True
        self.risposta_servizio = {"servizio": "0.1.0", "node": "22", "componenti": {p: v for p, (v, _, _) in INIZIALI.items()}}
        self.guasti: dict[str, int] = {}
        self.richieste: list[str] = []
        self.registro = {}
        for p, (v, repo, peer) in INIZIALI.items():
            sviluppo = {"three": INIZIALI["three"][0]} if p == "@thatopen/components-front" else {}
            self.registro[p] = {"name": p, "dist-tags": {"latest": v}, "time": {v: "2026-12-08T18:04:01.118Z"},
                                "versions": {v: {"peerDependencies": peer, "devDependencies": sviluppo, "repository": {
                                    "url": f"git+https://github.com/ThatOpen/{repo}.git#main"}}}}  # fmt: skip

    def pubblica(self, pacchetto: str, versione: str, *, ultima: bool = True, **campi) -> None:
        d = self.registro[pacchetto]
        base = next(iter(d["versions"].values()))
        d["versions"][versione] = {**base, **campi}
        d["time"][versione] = "2026-12-20T10:00:00.000Z"
        if ultima:
            d["dist-tags"]["latest"] = versione

    def trasporto(self) -> httpx.MockTransport:
        def rispondi(r: httpx.Request) -> httpx.Response:
            percorso = r.url.raw_path.decode()
            self.richieste.append(percorso)
            if str(r.url).startswith(URL):
                if not self.servizio:
                    raise httpx.ConnectError("rifiutata", request=r)
                return httpx.Response(200, json=self.risposta_servizio)
            nome = unquote(percorso.lstrip("/"))
            if nome in self.guasti:
                return httpx.Response(self.guasti[nome])
            return httpx.Response(200, json=self.registro[nome])

        return httpx.MockTransport(rispondi)
