"""Non è una prova: serve l'API vera (SQLite, archivio provvisorio) e il visualizzatore già costruito sulla stessa porta, per
bim/tests/web/prova_tavole.mjs. Due sedi, i modelli di bim/tests/web già convertiti dal server finto.
    python servi_bim_tavole.py <porta> <bim/dist/web> <cartella dei modelli convertiti>"""

from __future__ import annotations

import asyncio
import gzip
import json
import shutil
import sys
import uuid
from pathlib import Path

import test_bim_api as Base
from flask import Flask, Response, send_from_directory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

import common.bim.modelli_tavole  # noqa: F401
from common.bim.modelli import BimModello, BimVersione

PORTA, WEB, MODELLI = int(sys.argv[1]), Path(sys.argv[2]).resolve(), Path(sys.argv[3])
CSP = ("default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; connect-src 'self'; "
       "img-src 'self' data: blob:; font-src 'self'; frame-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'")  # fmt: skip
PAGINA = """<!doctype html><meta charset=utf-8><title>Prova</title><style>html,body{margin:0;height:100%}iframe{border:0;width:100%;height:100%}</style>
<iframe id=v src=/bim3d/index.html></iframe><script src=/ospite.js></script>"""
OSPITE = """window.messaggi=[];window.manda=(m)=>document.getElementById('v').contentWindow.postMessage(m,location.origin);
window.addEventListener('message',(e)=>{if(e.origin===location.origin)window.messaggi.push(e.data)});"""


async def semina(url: str, sedi: list[int], base: Path) -> dict[str, str]:
    m = create_async_engine(url)
    fuori = {}
    async with AsyncSession(m) as s:
        ente = (await s.execute(text("SELECT id FROM enti WHERE codice = :c"), {"c": "e" + Base.SUFFISSO})).scalar_one()
        for i, d in enumerate(sorted(MODELLI.iterdir())):
            if not (d / "modello.frag").exists():
                continue
            nome = d.name.rsplit("-", 1)[0]
            modello = BimModello(id=str(uuid.uuid4()), ente_id=ente, sede_id=sedi[i % len(sedi)], titolo=nome, disciplina="architettonico")
            s.add(modello)
            await s.flush()
            cartella = f"prova/{modello.id}/v01"
            v = BimVersione(id=str(uuid.uuid4()), ente_id=ente, modello_id=modello.id, numero=1, nome_file=nome + ".ifc", sha256="0" * 64, dimensione=1,
                            stato="pronto", cartella=cartella)  # fmt: skip
            s.add(v)
            dove = base / cartella
            dove.mkdir(parents=True)
            shutil.copy(d / "modello.frag", dove)
            (dove / "indice.json.gz").write_bytes(gzip.compress((d / "indice.json").read_bytes()))
            fuori[nome] = v.id
        await s.commit()
    await m.dispose()
    return fuori


def main() -> None:
    Base.BimApi.setUpClass()
    app = Base.BimApi.app
    c = Base.BimApi._client()
    sedi = [s["id"] for s in c.get(Base.B + "/sedi", base_url=Base.ENTE).get_json()][:2]
    versioni = asyncio.run(semina(Base.BimApi.url, sedi, Base.BimApi.radice / "BIM"))
    print(json.dumps({"versioni": versioni, "sedi": sedi, "archivio": str(Base.BimApi.radice)}), flush=True)
    pagine = Flask("pagine")

    @pagine.get("/")
    def inizio():
        r = Response(PAGINA, mimetype="text/html")
        entrata = app.test_client().post("/api/v1/auth/login", base_url=Base.ENTE, json={"username": "tecnico", "password": Base.PASSWORD})
        for k in entrata.headers.getlist("Set-Cookie"):  # la sessione del tecnico di prova
            r.headers.add("Set-Cookie", "; ".join(x for x in k.split("; ") if not x.lower().startswith(("domain", "secure"))))
        return r

    @pagine.get("/ospite.js")
    def ospite():
        return Response(OSPITE, mimetype="text/javascript")

    @pagine.get("/favicon.ico")
    def icona():
        return Response(status=204)

    @pagine.get("/bim3d/<path:p>")
    def visualizzatore(p: str):
        return send_from_directory(WEB, p)

    @pagine.after_request
    def intestazioni(r):
        r.headers["Content-Security-Policy"] = CSP
        return r

    from werkzeug.serving import WSGIRequestHandler, run_simple

    class Zitto(WSGIRequestHandler):
        def log_request(self, *a):
            pass

    host = Base.ENTE.removeprefix("http://")

    def con_dominio(ambiente, avvia):
        if not ambiente["PATH_INFO"].startswith("/api/"):
            return pagine.wsgi_app(ambiente, avvia)
        ambiente["HTTP_HOST"] = host  # l'ente si riconosce dal dominio
        return app.wsgi_app(ambiente, avvia)

    run_simple("127.0.0.1", PORTA, con_dominio, threaded=True, request_handler=Zitto)


if __name__ == "__main__":
    main()
