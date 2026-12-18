# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AUSL della Romagna – AURA
"""Accesso assistito simulato: solo con /schermo e /input, come farà l'interfaccia di AURA.
Le coordinate dei controlli si leggono dalla pagina (white-box) per non dipendere dai pixel."""

from conftest import aspetta


def centro(client, sessione_id, selettore):
    sess = client.app.state.sessioni.sessioni[sessione_id]

    async def leggi():
        loc = sess.pagina.locator(selettore).first
        await loc.wait_for(state="visible", timeout=15000)
        return await loc.bounding_box()

    box = client.portal.call(leggi)
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def clic(client, sid, selettore):
    x, y = centro(client, sid, selettore)
    r = client.post(f"/sessioni/{sid}/input", json={"tipo": "clic", "x": x, "y": y})
    assert r.status_code == 204, r.text


def url(client, sid):
    return client.app.state.sessioni.sessioni[sid].pagina.url


def stato(client, sid):
    return client.get(f"/sessioni/{sid}").json()["stato"]


def accedi(client, utente, canale, codice="RSSMRA80A01H199Z"):
    r = client.post("/sessioni", json={"utente": utente, "canale": canale})
    assert r.status_code == 201, r.text
    sid = r.json()["sessione_id"]
    aspetta(lambda: "/sam/UI/Login" in url(client, sid))
    clic(client, sid, "#codice")
    assert client.post(f"/sessioni/{sid}/input", json={"tipo": "testo", "testo": codice}).status_code == 204
    assert client.post(f"/sessioni/{sid}/input", json={"tipo": "tasto", "tasto": "Enter"}).status_code == 204
    aspetta(lambda: "/PortaleWeb/home" in url(client, sid))
    if canale == "sister":
        assert stato(client, sid) == "accesso"  # nell'area riservata ma non ancora in SISTER
        clic(client, sid, "#sister")
        aspetta(lambda: "/Servizi/scelta" in url(client, sid))
        clic(client, sid, "#conferma")  # scelta della convenzione fatta dall'utente
    aspetta(lambda: stato(client, sid) == "pronta")
    return sid


def aspetta_lavoro(client, lavoro_id, secondi=120):
    return aspetta(
        lambda: (lambda d: d if d["stato"] in ("completato", "fermato", "errore") else None)(
            client.get(f"/lavori/{lavoro_id}").json()
        ),
        secondi,
        0.5,
    )
