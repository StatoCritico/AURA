# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AURA
import sys
import time
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

from portale_finto import PortaleFinto  # noqa: E402
from src.config import Config  # noqa: E402

CHIAVE = "chiave-di-prova-0123456789"


@pytest.fixture(scope="session")
def server(tmp_path_factory):
    p = PortaleFinto(tmp_path_factory.mktemp("tls"))
    yield p
    p.ferma()


@pytest.fixture
def portale(server):
    server.stato.azzera()
    return server


@pytest.fixture
def config(tmp_path, portale):
    return Config(api_key=CHIAVE, sessioni_massime=2, dati=tmp_path / "dati", controllo_secondi=0.3, keepalive_secondi=1,
                  attesa_pagina=0.1, attesa_periodo=0.6, attesa_scarico=0.05, attesa_successivo=0.6, tempo_elemento=5,
                  tempo_file=1.5, argomenti_browser=portale.argomenti_browser(), ignora_errori_https=True)  # fmt: skip


@pytest.fixture
def client(config):
    from fastapi.testclient import TestClient

    from src.app import crea_app

    with TestClient(crea_app(config)) as c:
        c.headers.update({"X-API-Key": CHIAVE})
        yield c


def aspetta(funzione, secondi=30, passo=0.2):
    fine = time.time() + secondi
    while time.time() < fine:
        if v := funzione():
            return v
        time.sleep(passo)
    raise AssertionError("condizione non raggiunta in tempo")


def clic(client, sid, selettore):
    """Come farà l'interfaccia di AURA: solo /input; le coordinate si leggono dalla pagina."""
    sess = client.app.state.sessioni.sessioni[sid]

    async def leggi():
        e = sess.pagina.locator(selettore).first
        await e.wait_for(state="visible", timeout=15000)
        return await e.bounding_box()

    b = client.portal.call(leggi)
    r = client.post(f"/sessioni/{sid}/input", json={"tipo": "clic", "x": b["x"] + b["width"] / 2, "y": b["y"] + b["height"] / 2})
    assert r.status_code == 204, r.text


def scrivi(client, sid, testo, invio=False):
    assert client.post(f"/sessioni/{sid}/input", json={"tipo": "testo", "testo": testo}).status_code == 204
    if invio:
        assert client.post(f"/sessioni/{sid}/input", json={"tipo": "tasto", "tasto": "Enter"}).status_code == 204


def entra(client, sid):
    clic(client, sid, "#utente")
    scrivi(client, sid, "persona@example.it")
    clic(client, sid, "#password")
    scrivi(client, sid, "PASSWORD-FINTA-DA-NON-REGISTRARE", invio=True)
    clic(client, sid, "#otp")
    scrivi(client, sid, "OTP-424242", invio=True)


def accedi(client, utente="1"):
    r = client.post("/sessioni", json={"utente": utente, "canale": "e_distribuzione"})
    assert r.status_code == 201, r.text
    sid = r.json()["sessione_id"]
    entra(client, sid)
    aspetta(lambda: client.get(f"/sessioni/{sid}").json()["stato"] == "pronta")
    return sid


def lavora(client, sid, elementi, **altro):
    r = client.post(f"/sessioni/{sid}/lavori", json={"elementi": elementi, **altro})
    assert r.status_code == 202, r.text
    return r.json()["lavoro_id"]


def fine(client, lid, secondi=90):
    return aspetta(lambda: (d := client.get(f"/lavori/{lid}").json())["stato"] in ("completato", "fermato", "errore") and d, secondi)
