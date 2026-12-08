"""Portale Bitrix24 finto per i test (httpx.MockTransport): profile, scope, crm.type.list,
crm.item.fields, user.get, crm.item.get/update e batch, con utenti ed elementi in memoria.
Nessuna rete: si usa al posto del portale vero."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import parse_qsl

import httpx

URL = "https://portale.example.it/rest/7/codicesegreto123/"


def _annida(coppie: list[tuple[str, str]]) -> dict[str, Any]:
    """Il contrario di http_build_query: `fields[a][0]=1` -> {"fields": {"a": {"0": "1"}}}."""
    out: dict[str, Any] = {}
    for chiave, valore in coppie:
        parti = re.findall(r"[^\[\]]+", chiave)
        d = out
        for p in parti[:-1]:
            d = d.setdefault(p, {})
        d[parti[-1]] = valore
    return out


def _lista(v: Any) -> Any:
    if isinstance(v, dict) and all(k.isdigit() for k in v):
        return [int(x) for _, x in sorted(v.items(), key=lambda kv: int(kv[0]))]
    return v


class Bitrix24Finto:
    def __init__(self, utenti=None, elementi=None, entita: int = 1044, scope=("crm", "user")):
        # utenti: [{"ID": "11", "EMAIL": "...", "ACTIVE": True, "NAME": "...", "LAST_NAME": "..."}]
        self.utenti = list(utenti or [])
        # elementi: {id: {"id": id, "title": ..., "ufCrm13Rup": 5, "assignedById": 5}}
        self.elementi = dict(elementi or {})
        self.entita = entita
        self.scope = list(scope)
        self.chiamate: list[tuple[str, Any]] = []  # (metodo, parametri) anche dentro batch
        self.richieste_http = 0
        self.errori_update: set[int] = set()  # elementi il cui aggiornamento fallisce
        self.limite_una_volta = False  # la prima richiesta risponde QUERY_LIMIT_EXCEEDED
        self.url_visti: list[str] = []

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._gestisci)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=self.transport())

    def _gestisci(self, r: httpx.Request) -> httpx.Response:
        self.richieste_http += 1
        self.url_visti.append(str(r.url))
        if not str(r.url).startswith(URL):
            return httpx.Response(401, json={"error": "NO_AUTH_FOUND", "error_description": "Wrong auth"})
        if self.limite_una_volta:
            self.limite_una_volta = False
            return httpx.Response(503, json={"error": "QUERY_LIMIT_EXCEEDED"})
        metodo = str(r.url)[len(URL):]
        parametri = json.loads(r.content or b"{}")
        try:
            return httpx.Response(200, json={"result": self._metodo(metodo, parametri), "total": self._totale})
        except _Errore as e:
            return httpx.Response(400, json={"error": e.codice, "error_description": e.descrizione})

    _totale = None

    def _metodo(self, metodo: str, p: dict[str, Any]) -> Any:
        self._totale = None
        if metodo == "batch":
            ok, ko = {}, {}
            for nome, cmd in p["cmd"].items():
                m, _, q = cmd.partition("?")
                try:
                    ok[nome] = self._metodo(m, _annida(parse_qsl(q, keep_blank_values=True)))
                except _Errore as e:
                    ko[nome] = {"error": e.codice, "error_description": e.descrizione}
            return {"result": ok or [], "result_error": ko or []}
        self.chiamate.append((metodo, p))
        if metodo == "profile":
            return {"ID": "7", "ADMIN": True, "NAME": "Servizio", "LAST_NAME": "AURA"}
        if metodo == "scope":
            return self.scope
        if metodo == "crm.type.list":
            return {"types": [{"id": 13, "entityTypeId": self.entita, "title": "Contratti"},
                              {"id": 15, "entityTypeId": 1046, "title": "Interventi"}]}  # fmt: skip
        if metodo == "crm.item.fields":
            return {"fields": {
                "id": {"type": "integer", "title": "ID", "isReadOnly": True},
                "title": {"type": "string", "title": "Nome"},
                "assignedById": {"type": "user", "title": "Responsabile"},
                "ufCrm13Rup": {"type": "user", "title": "RUP"},
            }}  # fmt: skip
        if metodo == "user.get":
            filtro = p.get("FILTER") or {}
            utenti = self.utenti
            if "EMAIL" in filtro:
                utenti = [u for u in utenti if u["EMAIL"].lower() == str(filtro["EMAIL"]).lower()]
            if filtro.get("ACTIVE") in (True, "Y", "true"):
                utenti = [u for u in utenti if u.get("ACTIVE")]
            self._totale = len(utenti)
            return utenti[:50]
        if metodo in ("crm.item.get", "crm.item.update"):
            if int(p["entityTypeId"]) != self.entita:
                raise _Errore("NOT_FOUND", "Tipo non trovato")
            i = int(p["id"])
            if i not in self.elementi:
                raise _Errore("NOT_FOUND", "Elemento non trovato")
            if metodo == "crm.item.get":
                return {"item": dict(self.elementi[i])}
            if i in self.errori_update:
                raise _Errore("ACCESS_DENIED", "Modifica non permessa")
            for k, v in (p.get("fields") or {}).items():
                v = _lista(v)
                self.elementi[i][k] = [int(x) for x in v] if isinstance(v, list) else int(v)
            return {"item": dict(self.elementi[i])}
        raise _Errore("ERROR_METHOD_NOT_FOUND", f"Metodo {metodo}")

    def metodi(self, nome: str) -> list[Any]:
        return [p for m, p in self.chiamate if m == nome]


class _Errore(Exception):
    def __init__(self, codice: str, descrizione: str):
        self.codice, self.descrizione = codice, descrizione
