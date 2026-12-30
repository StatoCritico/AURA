"""Le operazioni di una macro come chiamate interne alla stessa API (progettazione/aura_macro.md).

Una chiamata è una richiesta WSGI vera, con il cookie, l'Host e l'indirizzo di chi ha chiesto di andare avanti: passa dalle stesse rotte, con
gli stessi permessi, controlli e registri di un clic. Si fa dal thread della richiesta (la vista `avanza` è sincrona) in un contesto nuovo:
la rotta chiamata ha la sua `g`, le sue sessioni del database e il suo utente, riletto ogni volta."""

from __future__ import annotations

import contextvars
import io
import json
import mimetypes
from collections.abc import Callable
from email.message import Message
from http import HTTPStatus
from typing import Any
from urllib.parse import quote, unquote

from werkzeug.datastructures import FileStorage, Headers, MultiDict
from werkzeug.exceptions import HTTPException
from werkzeug.http import parse_options_header
from werkzeug.routing import RequestRedirect
from werkzeug.test import EnvironBuilder, run_wsgi_app

from common.macro.catalogo import _SEGNAPOSTO, Operazione
from common.macro.espressioni import in_testo
from common.macro.interprete import Risultato

INTERNA = "aura.macro"  # nell'environ delle chiamate interne: le rotte /macro le rifiutano (niente macro che lanciano macro)
MAX_JSON = 32 * 1024 * 1024


class Mittente:
    """Chi ha chiesto di andare avanti: quello che serve per rifare la sua richiesta."""

    def __init__(self, environ: dict[str, Any]):
        self.schema = environ.get("wsgi.url_scheme", "http")
        self.host = environ.get("HTTP_HOST") or environ.get("SERVER_NAME", "localhost")
        self.indirizzo = environ.get("REMOTE_ADDR", "")
        self.intestazioni = {nome: environ[chiave] for nome, chiave in (
            ("Cookie", "HTTP_COOKIE"), ("Authorization", "HTTP_AUTHORIZATION"), ("User-Agent", "HTTP_USER_AGENT"),
            ("Accept-Language", "HTTP_ACCEPT_LANGUAGE")) if environ.get(chiave)}  # fmt: skip


def _campo_modulo(v: Any) -> str:
    """Un campo di form o di query: vero e falso come 1 e 0, elenchi e oggetti in JSON."""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, list | dict):
        return json.dumps(v, ensure_ascii=False)
    return in_testo(v)


def _query(dati: dict[str, Any]) -> MultiDict:
    q = MultiDict()
    for k, v in dati.items():
        for x in v if isinstance(v, list) else [v]:
            if x is not None:
                q.add(k, _campo_modulo(x))
    return q


class Chiamante:
    def __init__(self, app: Any, mittente: Mittente, leggi_file: Callable[[str], tuple[str, str, bytes]],
                 salva_file: Callable[[str, str, bytes], dict[str, Any]], massimo_file: int):  # fmt: skip
        """[leggi_file]: chiave → (nome, mime, contenuto) di un file dell'esecuzione; [salva_file]: il file prodotto → {file, nome, …}."""
        self.app, self.mittente = app, mittente
        self.leggi_file, self.salva_file, self.massimo_file = leggi_file, salva_file, massimo_file

    def indirizzo(self, op: Operazione, valori: dict[str, Any]) -> str:
        """Il percorso con i valori al posto dei segnaposto, controllato: deve portare proprio a quell'operazione."""
        modello = op.percorso_per(set(valori)) or op.percorso
        percorso = _SEGNAPOSTO.sub(lambda m: quote(in_testo(valori[m["nome"]]), safe="/" if m["tipo"] == "path" else ""), modello)
        try:
            trovata, _ = self.app.url_map.bind(self.mittente.host.split(":")[0] or "localhost").match(unquote(percorso), method=op.metodo)
        except (RequestRedirect, HTTPException):
            trovata = None
        if trovata != op.nome:
            raise ValueError(percorso)
        return percorso

    def esegui(self, op: Operazione, r: dict[str, Any]) -> Risultato:
        try:
            percorso = self.indirizzo(op, r["percorso"] or {})
        except ValueError:
            return Risultato(HTTPStatus.NOT_FOUND, {"detail": f"«{op.nome}»: indirizzo non valido con questi valori"})
        dati: dict[str, Any] = {}
        if r["file"] or r["modulo"] is not None:
            modulo: list[tuple[str, Any]] = [(k, _campo_modulo(v)) for k, v in (r["modulo"] or {}).items() if v is not None]
            for campo, chiavi in r["file"].items():
                for chiave in chiavi:
                    nome, mime, contenuto = self.leggi_file(chiave)
                    modulo.append((campo, FileStorage(io.BytesIO(contenuto), filename=nome, content_type=mime)))
            dati = {"data": MultiDict(modulo), "content_type": "multipart/form-data"}
        elif r["corpo"] is not None:
            dati = {"json": r["corpo"]}
        costruttore = EnvironBuilder(path=percorso, base_url=f"{self.mittente.schema}://{self.mittente.host}/", method=op.metodo,
                                     query_string=_query(r["parametri"] or {}), headers=Headers(self.mittente.intestazioni), **dati)  # fmt: skip
        try:
            environ = costruttore.get_environ()
        finally:
            costruttore.close()
        environ["REMOTE_ADDR"] = self.mittente.indirizzo
        environ[INTERNA] = True
        # l'applicazione senza ProxyFix: host, schema e indirizzo sono già quelli veri
        interna = type(self.app).wsgi_app.__get__(self.app)
        pezzi, stato, intestazioni = contextvars.Context().run(run_wsgi_app, interna, environ, True)
        return self._risultato(op, int(stato.split(" ", 1)[0]), intestazioni, b"".join(pezzi))

    def _risultato(self, op: Operazione, stato: int, h: Headers, contenuto: bytes) -> Risultato:
        mime = parse_options_header(h.get("Content-Type", ""))[0]
        disposizione = h.get("Content-Disposition", "")
        if 300 <= stato < 400:
            return Risultato(HTTPStatus.BAD_GATEWAY, {"detail": "L'operazione rimanda a un'altra pagina: non si può usare in una macro"})
        if mime == "application/json" and not disposizione.startswith("attachment"):
            if len(contenuto) > MAX_JSON:
                return Risultato(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"detail": "Risposta troppo grande: restringi con i filtri"})
            try:
                return Risultato(stato, json.loads(contenuto) if contenuto.strip() else None)
            except ValueError:
                return Risultato(HTTPStatus.BAD_GATEWAY, {"detail": "Risposta non leggibile"})
        if stato >= 400 or not contenuto:
            return Risultato(stato, None)
        if len(contenuto) > self.massimo_file:
            return Risultato(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"detail": f"Il file prodotto supera {self.massimo_file // 1024 // 1024} MB"})
        nome = nome_allegato(disposizione) or op.nome.rsplit(".", 1)[-1] + (mimetypes.guess_extension(mime or "") or "")
        return Risultato(stato, self.salva_file(nome, mime or "application/octet-stream", contenuto))


def nome_allegato(disposizione: str) -> str:
    m = Message()
    m["Content-Disposition"] = disposizione or "inline"
    nome = m.get_filename() or ""
    return nome.replace("\\", "/").rsplit("/", 1)[-1][:200]
