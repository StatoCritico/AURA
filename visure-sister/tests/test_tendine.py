# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AUSL della Romagna – AURA
"""Caselle a discesa dalla pagina remota (21/12/2026): il clic su un <select> apre un elenco disegnato dentro la
pagina (lo screencast lo mostra), il clic su una voce la sceglie con l'evento change, Esc lo chiude."""

from aiuti import centro, clic, url
from conftest import aspetta


def _elenco(client, sid):
    sess = client.app.state.sessioni.sessioni[sid]

    async def leggi():
        return await sess.pagina.evaluate(
            """() => { const h = document.querySelector('[data-aura-tendina]'); if (!h) return null;
                return Array.from(h.shadowRoot.querySelectorAll('.v')).map(v => {
                  const r = v.getBoundingClientRect(); return [v.textContent, r.x + r.width / 2, r.y + r.height / 2]; }); }"""
        )

    return client.portal.call(leggi)


def _valore(client, sid):
    sess = client.app.state.sessioni.sessioni[sid]

    async def leggi():
        return await sess.pagina.evaluate("document.getElementById('conv').value")

    return client.portal.call(leggi)


def test_scelta_dalla_casella_a_discesa(client):
    r = client.post("/sessioni", json={"utente": "tendine", "canale": "sister"})
    sid = r.json()["sessione_id"]
    aspetta(lambda: "/sam/UI/Login" in url(client, sid))
    clic(client, sid, "#codice")
    client.post(f"/sessioni/{sid}/input", json={"tipo": "testo", "testo": "RSSMRA80A01H199Z"})
    client.post(f"/sessioni/{sid}/input", json={"tipo": "tasto", "tasto": "Enter"})
    aspetta(lambda: "/PortaleWeb/home" in url(client, sid))
    clic(client, sid, "#sister")
    aspetta(lambda: "/Servizi/scelta" in url(client, sid))
    assert _valore(client, sid) == "1"
    # clic sulla casella: l'elenco si apre dentro la pagina
    clic(client, sid, "#conv")
    voci = aspetta(lambda: _elenco(client, sid))
    assert [v[0] for v in voci] == ["AUSL DELLA ROMAGNA", "ALTRA CONVENZIONE"]
    # clic sulla seconda voce: scelta fatta, elenco chiuso
    _, x, y = voci[1]
    assert client.post(f"/sessioni/{sid}/input", json={"tipo": "clic", "x": x, "y": y}).status_code == 204
    aspetta(lambda: _valore(client, sid) == "2")
    assert _elenco(client, sid) is None
    # Esc chiude senza scegliere
    clic(client, sid, "#conv")
    aspetta(lambda: _elenco(client, sid))
    client.post(f"/sessioni/{sid}/input", json={"tipo": "tasto", "tasto": "Escape"})
    aspetta(lambda: _elenco(client, sid) is None)
    assert _valore(client, sid) == "2"
    assert centro(client, sid, "#conferma")
    client.delete(f"/sessioni/{sid}")
