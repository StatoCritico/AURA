"""ACDat finto con le parti di OpenCDE regolabili (forme delle risposte dalle specifiche di buildingSMART, dati inventati).

    f = AcdatFinto(api=[("foundation", "1.1"), ("bcf", "2.1")]); http = f.http()

`api`: quelle dichiarate; `vecchio`: solo `/bcf/versions`, senza Foundation API; `guasti`: {parte del percorso: stato o eccezione
o secondi di attesa}; `scritture`: tutte le richieste che cambiano qualcosa, per provare che le verifiche non ne fanno."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import uuid
from typing import Any
from urllib.parse import parse_qs, unquote

import httpx

BASE = "https://acdat.example.org"
DEPOSITO = "https://deposito.example.net"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
COMPLETO = [("foundation", "1.1"), ("documents", "1.0"), ("bcf", "2.1"), ("bcf", "3.0")]
TELECAMERA = {"camera_view_point": {"x": 1, "y": 2, "z": 3}, "camera_direction": {"x": 0, "y": 1, "z": 0}, "camera_up_vector": {"x": 0, "y": 0, "z": 1},
              "field_of_view": 60, "aspect_ratio": 1.5}  # fmt: skip


class AcdatFinto:
    def __init__(self, api=None, base: str = BASE, vecchio: bool = False):
        self.base, self.vecchio = base, vecchio
        self.api = list(COMPLETO if api is None else api)
        self.indirizzi: dict[tuple[str, str], str] = {}  # api_base_url diversi dal solito
        self.guasti: dict[str, Any] = {}
        self.richieste: list[httpx.Request] = []
        self.scritture: list[tuple[str, str]] = []
        self.accesso = {"oauth2_auth_url": f"{base}/oauth/auth", "oauth2_token_url": f"{base}/oauth/token", "http_basic_supported": False,
                        "supported_oauth2_flows": ["authorization_code_grant"]}  # fmt: skip
        self.utente = {"id": "tecnico@example.org", "name": "Tecnico"}
        self.token = {"fisso"}  # validi adesso
        self.rinnovo: dict[str, bool] = {}  # token di rinnovo -> ancora buono
        self.codici: dict[str, str] = {}  # codice -> code_challenge
        self.client = {"aura": "segreto-client"}
        self.durata: int | None = 3600
        self.progetti = [{"project_id": "P1", "name": "Ospedale di prova"}]
        self.estensioni: dict[str, Any] = {"topic_type": ["Problema", "Clash"], "topic_status": ["Aperta", "Chiusa"], "topic_label": ["Impianti"],
                                           "snippet_type": [], "priority": ["Alta"], "users": ["tecnico@example.org"], "stage": [],
                                           "project_actions": ["createTopic"], "topic_actions": ["update", "createComment", "createViewpoint"]}  # fmt: skip
        self.topic: dict[str, dict[str, Any]] = {}
        self.commenti: dict[str, list[dict[str, Any]]] = {}
        self.viste: dict[str, list[dict[str, Any]]] = {}
        self.odata = True  # rispetta $top e $skip
        self.guid_suoi = False  # ignora i GUID mandati
        self.documenti: dict[str, list[dict[str, Any]]] = {}  # id -> versioni {contenuto, nome, titolo}
        self.scelti: list[tuple[str, int]] = []
        self.sessioni: dict[str, dict[str, Any]] = {}
        self.parti: dict[str, dict[int, bytes]] = {}
        self.cornice = False
        self.deposito = False  # file su un altro host
        self.autorizza_deposito = False  # chiede il token anche per il deposito
        self.metadati: list[dict[str, Any]] = []
        self.annullati: list[str] = []
        self.orologio = 0

    def http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self), follow_redirects=False)

    # --- dati -------------------------------------------------------------------------------------------------

    def adesso(self) -> str:
        self.orologio += 1
        return f"2026-12-24T10:{self.orologio // 60:02d}:{self.orologio % 60:02d}Z"

    def nuovo_topic(self, titolo: str = "Tubo contro trave", guid: str | None = None, **campi) -> str:
        g = guid or str(uuid.uuid4()).upper()
        self.topic[g] = {"guid": g, "server_assigned_id": f"ISSUE-{len(self.topic) + 1}", "title": titolo, "topic_type": "Clash", "topic_status": "Aperta",
                         "creation_date": self.adesso(), "creation_author": "esterno@example.org", "modified_date": self.adesso(), **campi}  # fmt: skip
        self.commenti.setdefault(g, [])
        self.viste.setdefault(g, [])
        return g

    def cambia(self, g: str, **campi) -> None:
        self.topic[g] |= {**campi, "modified_date": self.adesso(), "modified_author": "esterno@example.org"}

    def nuovo_documento(self, contenuto: bytes, nome: str = "modello.ifc", titolo: str = "Modello", id_: str | None = None) -> str:
        id_ = id_ or f"doc-{len(self.documenti) + 1}"
        self.documenti.setdefault(id_, []).append({"contenuto": contenuto, "nome": nome, "titolo": titolo})
        return id_

    def versione(self, id_: str, n: int) -> dict[str, Any]:
        v, radice = self.documenti[id_][n - 1], f"{self.base}/documents/1.0/documents/{id_}/versions/{n}"
        return {"links": {"document_version": {"url": radice}, "document_version_metadata": {"url": f"{radice}/metadata"},
                          "document_version_download": {"url": f"{DEPOSITO}/{id_}/{n}?firma=abc" if self.deposito else f"{radice}/download"},
                          "document_versions": {"url": f"{self.base}/documents/1.0/documents/{id_}/versions"},
                          "document_details": {"url": f"{self.base}/ui/{id_}"}},
                "version_number": f"v{n}", "version_index": n, "creation_date": "2026-12-20T08:00:00Z", "title": v["titolo"], "document_id": id_,
                "file_description": {"name": v["nome"], "size_in_bytes": v.get("dimensione", len(v["contenuto"]))}}  # fmt: skip

    # --- risposte -------------------------------------------------------------------------------------------------

    async def __call__(self, r: httpx.Request) -> httpx.Response:
        self.richieste.append(r)
        corpo = await r.aread()
        for parte, g in self.guasti.items():
            if parte in f"{r.method} {r.url.path}":
                if isinstance(g, Exception):
                    raise g
                if isinstance(g, float):
                    await asyncio.sleep(g)
                elif isinstance(g, httpx.Response):
                    return httpx.Response(g.status_code, headers=g.headers, content=g.content)
                else:
                    return httpx.Response(g, json={"message": f"guasto {g}"})
        p = r.url.path
        if str(r.url).startswith(DEPOSITO):
            return self._deposito(r, corpo)
        if p == "/foundation/versions" and not self.vecchio:
            return self._json({"versions": [{"api_id": a, "version_id": v, "detailed_version": "https://github.com/buildingSMART",
                                             "api_base_url": self.indirizzi.get((a, v), f"{self.base}/{a}/{v}")} for a, v in self.api]})  # fmt: skip
        if p == "/bcf/versions" and self.vecchio:
            return self._json({"versions": [{"version_id": v} for a, v in self.api if a == "bcf"]})
        if p in [f"/{a}/{v}/auth" for a, v in self.api]:
            return self._json(self.accesso)
        if p == "/oauth/token":
            return self._token(r, corpo)
        autorizzazione = r.headers.get("Authorization", "")
        if autorizzazione.removeprefix("Bearer ") not in self.token:
            return httpx.Response(401, json={"message": "serve il token"})
        if p in [f"/{a}/{v}/current-user" for a, v in self.api]:
            return self._json(self.utente)
        for a, v in self.api:
            if a in ("bcf", "documents") and p.startswith(f"/{a}/{v}/"):
                resto = [unquote(x) for x in r.url.raw_path.decode().split("?")[0].removeprefix(f"/{a}/{v}/").split("/")]
                if r.method != "GET" and resto != ["document-versions"]:
                    self.scritture.append((r.method, p))
                return self._bcf(r, resto, corpo) if a == "bcf" else self._documenti(r, resto, corpo)
        return httpx.Response(404, json={"message": "non c'è"})

    @staticmethod
    def _json(d: Any, stato: int = 200) -> httpx.Response:
        return httpx.Response(stato, json=d)

    def _token(self, r: httpx.Request, corpo: bytes) -> httpx.Response:
        d = {k: v[0] for k, v in parse_qs(corpo.decode()).items()}
        basic = r.headers.get("Authorization", "")
        nome, segreto = (base64.b64decode(basic[6:]).decode().split(":", 1) if basic.startswith("Basic ") else (d.get("client_id"), d.get("client_secret")))
        if self.client.get(nome, "") != (segreto or ""):
            return self._json({"error": "invalid_client"}, 401)
        tipo = d.get("grant_type")
        if tipo == "authorization_code":
            sfida = self.codici.pop(d.get("code", ""), None)
            if sfida is None or base64.urlsafe_b64encode(hashlib.sha256(d.get("code_verifier", "").encode()).digest()).decode().rstrip("=") != sfida:
                return self._json({"error": "invalid_grant"}, 400)
        elif tipo == "refresh_token":
            if not self.rinnovo.get(d.get("refresh_token", "")):  # già usato: si revoca tutto
                self.token.clear()
                return self._json({"error": "invalid_grant", "error_description": "token di rinnovo non valido"}, 400)
            self.rinnovo[d["refresh_token"]] = False
        elif tipo != "client_credentials":
            return self._json({"error": "unsupported_grant_type"}, 400)
        nuovo, rinnovo = f"acc-{uuid.uuid4().hex}", f"rin-{uuid.uuid4().hex}"
        self.token.add(nuovo)
        self.rinnovo[rinnovo] = True
        return self._json({"access_token": nuovo, "token_type": "Bearer", "expires_in": self.durata,
                           **({"refresh_token": rinnovo} if tipo != "client_credentials" else {})}, 201)  # fmt: skip

    def _bcf(self, r: httpx.Request, p: list[str], corpo: bytes) -> httpx.Response:
        if p == ["projects"]:
            return self._json(self.progetti)
        if len(p) < 3 or p[1] not in [x["project_id"] for x in self.progetti]:
            return httpx.Response(404, json={"message": "progetto inesistente"})
        d = json.loads(corpo) if corpo else {}
        if p[2] == "extensions":
            return self._json(self.estensioni)
        if p[2] != "topics":
            return httpx.Response(404)
        if len(p) == 3:
            if r.method == "POST":
                if d.get("guid") in self.topic:
                    return self._json({"message": "GUID già presente"}, 409)
                g = self.nuovo_topic(d["title"], None if self.guid_suoi else d.get("guid"), **{k: v for k, v in d.items() if k not in ("guid", "title")})
                self.topic[g]["creation_author"] = self.utente["id"]
                return self._json(self.topic[g], 201)
            voci = list(self.topic.values())
            if self.odata:
                salta, prendi = int(r.url.params.get("$skip", 0)), int(r.url.params.get("$top", 100))
                voci = voci[salta : salta + prendi]
            return self._json(voci)
        g = p[3]
        if g not in self.topic:
            return httpx.Response(404, json={"message": "topic inesistente"})
        if len(p) == 4:
            if r.method == "PUT":  # si sostituisce tutto: i campi che mancano spariscono
                fissi = {k: self.topic[g][k] for k in ("guid", "server_assigned_id", "creation_date", "creation_author")}
                self.topic[g] = {**fissi, **d, "modified_date": self.adesso(), "modified_author": self.utente["id"]}
            return self._json(self.topic[g])
        voci = {"comments": self.commenti, "viewpoints": self.viste}.get(p[4])
        if voci is None:
            return httpx.Response(404)
        if len(p) == 5:
            if r.method == "POST":
                x = {**d, "guid": str(uuid.uuid4()) if self.guid_suoi else d.get("guid") or str(uuid.uuid4())}
                if p[4] == "comments":
                    x |= {"date": self.adesso(), "author": self.utente["id"], "topic_guid": g}
                voci[g].append(x)
                self.cambia(g)
                return self._json(x, 201)
            if p[4] == "viewpoints":  # elementi e immagine si chiedono a parte
                return self._json([{**{k: v for k, v in x.items() if k != "components"}, **({"snapshot": {"snapshot_type": "png"}} if x.get("snapshot") else {})}
                                   for x in voci[g]])  # fmt: skip
            return self._json(voci[g])
        x = next((x for x in voci[g] if x["guid"] == p[5]), None)
        if x is None or len(p) != 7:
            return httpx.Response(404)
        if p[6] == "snapshot":
            return httpx.Response(200, content=base64.b64decode(x["snapshot"]["snapshot_data"]), headers={"Content-Type": "image/png"})
        parte = (x.get("components") or {}).get(p[6])
        return self._json({p[6]: parte}) if parte is not None else httpx.Response(404)

    def _documenti(self, r: httpx.Request, p: list[str], corpo: bytes) -> httpx.Response:
        d = json.loads(corpo) if corpo and p[0] in ("select-documents", "upload-documents", "document-versions", "istruzioni") else {}
        if p == ["document-versions"]:
            return self._json({"versions": [self.versione(i, len(self.documenti[i])) for i in d["document_ids"] if i in self.documenti]})
        if p == ["select-documents"]:
            s = uuid.uuid4().hex
            self.sessioni[s] = d
            return self._json({"select_documents_url": f"{self.base}/ui/scegli?s={s}", "expires_in": 60})
        if p[0] == "scelta":
            return self._json({"server_context": "contesto-1", "documents": [self.versione(i, n) for i, n in self.scelti]})
        if p == ["upload-documents"]:
            s = uuid.uuid4().hex
            self.sessioni[s] = d
            return self._json({"upload_ui_url": f"{self.base}/ui/invia?s={s}", "expires_in": 60, "max_size_in_bytes": 10**9})
        if p[0] == "istruzioni":
            s, radice = self.sessioni[p[1]], f"{self.base}/documents/1.0"
            fuori = []
            for f in d["files"]:
                n, meta, parti = f["size_in_bytes"], max(1, f["size_in_bytes"] // 2), []
                for i, (a, b) in enumerate(((0, meta - 1), (meta, n - 1))):
                    url = f"{DEPOSITO}/parte/{f['session_file_id']}/{i}" if self.deposito else f"{radice}/parte/{f['session_file_id']}/{i}"
                    parti.append({"url": url, "http_method": "PUT", "include_authorization": self.autorizza_deposito or not self.deposito,
                                  "content_range_start": a, "content_range_end": b,
                                  "additional_headers": {"values": [{"name": "Content-Length", "value": "1"}, {"name": "x-deposito", "value": "si"},
                                                                    {"name": "Host", "value": "cattivo.example"}]},
                                  **({"multipart_form_data": {"prefix": "PDw=", "suffix": "Pj4="}} if self.cornice else {})})  # fmt: skip
                fuori.append({"session_file_id": f["session_file_id"], "upload_file_parts": parti, **{
                    k: {"url": f"{radice}/{v}/{p[1]}/{f['session_file_id']}"} for k, v in (("upload_completion", "fine"), ("upload_cancellation", "annulla"))}})  # fmt: skip
            assert {f["session_file_id"] for f in d["files"]} == {f["session_file_id"] for f in s["files"]}
            return self._json({"server_context": "contesto-2", "documents_to_upload": fuori})
        if p[0] == "parte":
            self.parti.setdefault(p[1], {})[int(p[2])] = corpo
            return httpx.Response(200)
        if p[0] == "annulla":
            self.annullati.append(p[2])
            return httpx.Response(204)
        if p[0] == "fine":
            f = next(f for f in self.sessioni[p[1]]["files"] if f["session_file_id"] == p[2])
            contenuto = b"".join(self.parti[p[2]][i] for i in sorted(self.parti[p[2]]))
            id_ = self.nuovo_documento(contenuto, f["file_name"], f["file_name"].rsplit(".", 1)[0], f.get("document_id"))
            return httpx.Response(200, content=b"   \n " + json.dumps(self.versione(id_, len(self.documenti[id_]))).encode())
        if p[0] == "documents" and p[1] in self.documenti:
            n = int(p[3]) if len(p) > 3 else 0
            if len(p) == 4:
                return self._json(self.versione(p[1], n))
            if p[-1] == "metadata":
                return self._json({"metadata": self.metadati})
            if p[-1] == "download":
                return httpx.Response(200, content=self.documenti[p[1]][n - 1]["contenuto"])
        return httpx.Response(404, json={"message": "non c'è"})

    def _deposito(self, r: httpx.Request, corpo: bytes) -> httpx.Response:
        assert "Authorization" not in r.headers, "il token non deve arrivare al deposito"
        p = r.url.path.strip("/").split("/")
        if p[0] == "parte":
            self.parti.setdefault(p[1], {})[int(p[2])] = corpo
            return httpx.Response(200)
        return httpx.Response(200, content=self.documenti[p[0]][int(p[1]) - 1]["contenuto"])
