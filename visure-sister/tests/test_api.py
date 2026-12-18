# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AUSL della Romagna – AURA
from conftest import CHIAVE


def test_health_senza_chiave(client):
    r = client.get("/health", headers={"X-API-Key": ""})
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "sessioni": 0, "browser": True}


def test_chiave_obbligatoria(client):
    for h in ({"X-API-Key": ""}, {"X-API-Key": CHIAVE + "x"}, {"X-API-Key": "sbagliata"}):
        assert client.get("/sessioni?utente=1", headers=h).status_code == 401
        assert client.post("/sessioni", json={"utente": "1", "canale": "sister"}, headers=h).status_code == 401
        assert client.get("/lavori/abc", headers=h).status_code == 401
    assert client.get("/sessioni?utente=1").json() == {"sessione": None}


def test_config_senza_chiave(monkeypatch):
    import pytest

    from src.config import Config, ConfigurazioneNonValida

    monkeypatch.delenv("API_KEY", raising=False)
    with pytest.raises(ConfigurazioneNonValida):
        Config.da_ambiente()
    monkeypatch.setenv("API_KEY", "x" * 20)
    monkeypatch.setenv("SESSIONI_MASSIME", "3")
    c = Config.da_ambiente()
    assert c.sessioni_massime == 3 and c.inattivita_minuti == 30 and c.conserva_ore == 24 and c.pausa_secondi == 3
    assert c.log_pages is False


def test_sessioni_e_limite(client):
    r = client.post("/sessioni", json={"utente": "7", "canale": "sister"})
    assert r.status_code == 201
    d = r.json()
    assert d["stato"] == "accesso" and d["canale"] == "sister" and d["utente"] == "7"
    sid = d["sessione_id"]
    # stessa persona: stessa sessione
    r2 = client.post("/sessioni", json={"utente": "7", "canale": "sister"})
    assert r2.status_code == 200 and r2.json()["sessione_id"] == sid
    assert client.get("/sessioni?utente=7").json()["sessione"]["sessione_id"] == sid
    d = client.get(f"/sessioni/{sid}").json()
    for k in ("sessione_id", "utente", "canale", "stato", "pagina", "messaggio", "aperta_il", "ultima_attivita", "scade_il"):
        assert k in d
    assert client.post("/sessioni", json={"utente": "8", "canale": "personale"}).status_code == 201
    r = client.post("/sessioni", json={"utente": "9", "canale": "personale"})
    assert r.status_code == 429
    assert client.post("/sessioni", json={"utente": "9", "canale": "boh"}).status_code == 422
    assert client.get("/health").json()["sessioni"] == 2
    # schermo
    r = client.get(f"/sessioni/{sid}/schermo")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content[:2] == b"\xff\xd8"
    n = int(r.headers["X-Schermo-N"])
    assert n >= 1
    r = client.get(f"/sessioni/{sid}/schermo?dopo={n + 100}")
    assert r.status_code == 204
    # lavoro su sessione non pronta
    r = client.post(f"/sessioni/{sid}/lavori", json={"elementi": [{"catasto": "F", "comune": "X", "foglio": "1", "particella": "2", "documenti": ["attuale_pdf"]}]})
    assert r.status_code == 409
    assert client.app.state.sessioni.sessioni[sid].cdp is not None  # screencast CDP attivo
    # uscita
    r = client.post(f"/sessioni/{sid}/esci")
    assert r.json()["stato"] == "chiusa"
    assert client.post(f"/sessioni/{sid}/input", json={"tipo": "tasto", "tasto": "Enter"}).status_code == 409
    assert client.get("/sessioni/inesistente").status_code == 404


def test_input_non_ripetuto_nella_risposta(client):
    sid = client.post("/sessioni", json={"utente": "5", "canale": "personale"}).json()["sessione_id"]
    r = client.post(f"/sessioni/{sid}/input", content=b'{"tipo": "testo", "testo": 12345678}', headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and "12345678" not in r.text
    r = client.post(f"/sessioni/{sid}/input", content=b"PASSWORDSEGRETA", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and "PASSWORDSEGRETA" not in r.text
