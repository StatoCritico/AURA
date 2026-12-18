# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AUSL della Romagna – AURA
import sys
import time
from pathlib import Path

import pytest

RADICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RADICE))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from portale_finto import PortaleFinto  # noqa: E402
from src.config import Config  # noqa: E402

CHIAVE = "chiave-di-prova-0123456789"
INTESTAZIONI = {"X-API-Key": CHIAVE}


@pytest.fixture(scope="session")
def portale(tmp_path_factory):
    p = PortaleFinto(tmp_path_factory.mktemp("tls"))
    yield p
    p.ferma()


@pytest.fixture
def config(tmp_path, portale):
    return Config(
        api_key=CHIAVE,
        sessioni_massime=2,
        inattivita_minuti=30,
        conserva_ore=24,
        pausa_secondi=0,
        dati=tmp_path / "dati",
        controllo_secondi=0.3,
        keepalive_secondi=1,
        verifica_sessione_secondi=2,
        attesa_documento_secondi=20,
        argomenti_browser=portale.argomenti_browser(),
        ignora_errori_https=True,
    )


@pytest.fixture
def client(config):
    from fastapi.testclient import TestClient

    from src.app import crea_app

    app = crea_app(config)
    with TestClient(app) as c:
        c.headers.update(INTESTAZIONI)
        yield c


def aspetta(funzione, secondi=20, passo=0.2):
    """Ripete funzione() finché restituisce un valore vero."""
    fine = time.time() + secondi
    while time.time() < fine:
        v = funzione()
        if v:
            return v
        time.sleep(passo)
    raise AssertionError("condizione non raggiunta in tempo")
