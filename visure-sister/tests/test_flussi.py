# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AUSL della Romagna – AURA
"""Flussi completi con Chromium vero contro il portale finto."""
import hashlib
import logging

from aiuti import accedi, aspetta_lavoro, clic, stato
from conftest import aspetta

CODICE = "RSSMRA80A01H199Z"
TUTTI = ["attuale_pdf", "attuale_xml", "storica_pdf", "storica_xml", "planimetria", "elaborato", "mappa", "mappa_vettoriale"]


def _esiti(d):
    return {(r["chiave"], r["documento"]): r for r in d["risultati"]}


def test_accesso_sister_e_lavoro(client, portale, caplog):
    caplog.set_level(logging.DEBUG)
    sid = accedi(client, "11", "sister", CODICE)
    assert CODICE in portale.stato.codici_ricevuti  # il testo è arrivato alla pagina
    sess = client.get(f"/sessioni/{sid}").json()
    assert sess["stato"] == "pronta" and "sister3.agenziaentrate.gov.it" in sess["pagina"]
    corpo = {
        "riferimento": "aura-1",
        "elementi": [
            {"chiave": "c1", "catasto": "F", "provincia": "RA", "comune": "RAVENNA", "belfiore": "H199",
             "sezione": None, "foglio": "12", "particella": "345", "subalterno": "7", "documenti": TUTTI},
            {"chiave": "c2", "catasto": "T", "provincia": "FC", "comune": "CESENA", "foglio": "3",
             "particella": "21", "documenti": ["attuale_pdf", "planimetria"]},
            {"chiave": "c3", "catasto": "F", "provincia": "RA", "belfiore": "C553", "foglio": "1",
             "particella": "999", "documenti": ["attuale_pdf"]},
        ],
        "pausa_secondi": 0,
    }
    r = client.post(f"/sessioni/{sid}/lavori", json=corpo)
    assert r.status_code == 202, r.text
    lavoro = r.json()
    assert lavoro["stato"] == "in_coda" and lavoro["totale"] == 11
    aspetta(lambda: stato(client, sid) == "occupata", 10, 0.05)
    assert client.post(f"/sessioni/{sid}/input", json={"tipo": "tasto", "tasto": "Tab"}).status_code == 409
    d = aspetta_lavoro(client, lavoro["lavoro_id"])
    assert d["stato"] == "completato" and d["fatti"] == 11, d
    e = _esiti(d)
    for doc in ("attuale_pdf", "storica_pdf", "mappa"):
        assert e[("c1", doc)]["esito"] == "ok" and e[("c1", doc)]["file"]["estensione"] == "pdf", e[("c1", doc)]
    for doc in ("attuale_xml", "storica_xml"):
        assert e[("c1", doc)]["file"]["estensione"] == "xml" and e[("c1", doc)]["file"]["tipo_mime"] == "application/xml"
    planimetrie = [r for r in d["risultati"] if r["chiave"] == "c1" and r["documento"] == "planimetria"]
    assert len(planimetrie) == 2 and all(p["esito"] == "ok" for p in planimetrie)
    assert e[("c1", "elaborato")]["esito"] == "non_disponibile"
    assert e[("c1", "mappa_vettoriale")]["esito"] == "non_disponibile"
    assert e[("c2", "attuale_pdf")]["esito"] == "ok"
    assert e[("c2", "planimetria")]["esito"] == "non_disponibile"
    assert e[("c3", "attuale_pdf")]["esito"] == "errore" and "corrispondenza" in e[("c3", "attuale_pdf")]["messaggio"]
    assert e[("c1", "attuale_pdf")]["immobile"] == {"catasto": "F", "belfiore": "H199", "comune": "RAVENNA", "sezione": None, "foglio": "12", "particella": "345", "subalterno": "7"}
    # file: byte e impronta
    f = e[("c1", "storica_xml")]["file"]
    r = client.get(f"/lavori/{lavoro['lavoro_id']}/file/{f['nome']}")
    assert r.status_code == 200 and hashlib.sha256(r.content).hexdigest() == f["sha256"] and len(r.content) == f["byte"]
    assert b"tipo='S'" in r.content and b"H199|F|12|345|7" in r.content
    assert client.get(f"/lavori/{lavoro['lavoro_id']}/file/..%2Fx").status_code == 404
    assert client.get(f"/lavori/{lavoro['lavoro_id']}/file/inesistente.pdf").status_code == 404
    assert stato(client, sid) == "pronta"
    # cancellazione
    cartella = client.app.state.lavori.lavori[lavoro["lavoro_id"]].cartella
    assert any(cartella.iterdir())
    assert client.delete(f"/lavori/{lavoro['lavoro_id']}").json()["file_cancellati"] is True
    assert not cartella.exists()
    assert client.get(f"/lavori/{lavoro['lavoro_id']}/file/{f['nome']}").status_code == 404
    # logout pulito
    prima = (portale.stato.logout, portale.stato.chiusure_sister, portale.stato.esci_sister)
    assert client.post(f"/sessioni/{sid}/esci").json()["stato"] == "chiusa"
    dopo = (portale.stato.logout, portale.stato.chiusure_sister, portale.stato.esci_sister)
    assert dopo[0] == prima[0] + 1 and dopo[1] == prima[1] + 1 and dopo[2] >= prima[2]
    # il codice fiscale digitato non è finito nei log
    assert CODICE not in caplog.text
    assert "Enter" not in caplog.text


def test_input_mai_nei_log_anche_in_errore(client, caplog):
    caplog.set_level(logging.DEBUG)
    sid = client.post("/sessioni", json={"utente": "12", "canale": "personale"}).json()["sessione_id"]
    segreto = "PASSWORD-SEGRETISSIMA-42"
    sess = client.app.state.sessioni.sessioni[sid]

    async def chiudi_pagina():
        await sess.pagina.close()

    assert client.post(f"/sessioni/{sid}/input", json={"tipo": "testo", "testo": segreto}).status_code == 204
    client.portal.call(chiudi_pagina)
    r = client.post(f"/sessioni/{sid}/input", json={"tipo": "testo", "testo": segreto})
    assert r.status_code in (409, 502)
    assert segreto not in r.text and segreto not in caplog.text


def test_personale_tutti(client, portale, caplog):
    caplog.set_level(logging.DEBUG)
    sid = accedi(client, "21", "personale", CODICE)
    r = client.post(f"/sessioni/{sid}/lavori", json={
        "riferimento": "prove", "elementi": "tutti",
        "documenti": ["attuale_pdf", "attuale_xml", "storica_pdf", "planimetria", "elaborato", "mappa", "mappa_vettoriale"],
    })
    assert r.status_code == 202, r.text
    assert r.json()["totale"] == 0  # si conosce dopo aver letto l'elenco
    d = aspetta_lavoro(client, r.json()["lavoro_id"], 180)
    assert d["stato"] == "completato", d
    assert d["totale"] == 21 and d["fatti"] == 21
    e = _esiti(d)
    chiavi = sorted({k for k, _ in e})
    assert chiavi == ["F-H199--12-345-1", "F-H294--3-99-4", "T-H199--20-55-"], chiavi
    f1 = "F-H199--12-345-1"
    assert e[(f1, "attuale_pdf")]["esito"] == "ok"
    assert e[(f1, "storica_pdf")]["esito"] == "ok"
    assert e[(f1, "planimetria")]["esito"] == "ok"  # con una pagina «in elaborazione» prima
    for doc in ("attuale_xml", "elaborato", "mappa_vettoriale", "mappa"):
        assert e[(f1, doc)]["esito"] == "non_disponibile", (doc, e[(f1, doc)])
    t = "T-H199--20-55-"
    assert e[(t, "mappa")]["esito"] == "ok" and e[(t, "planimetria")]["esito"] == "non_disponibile"
    assert e[("F-H294--3-99-4", "attuale_pdf")]["esito"] == "ok"
    assert e[(f1, "attuale_pdf")]["immobile"]["comune"] == "RAVENNA"
    lid = r.json()["lavoro_id"]
    for (chiave, doc), ris in e.items():
        if ris["esito"] == "ok":
            c = client.get(f"/lavori/{lid}/file/{ris['file']['nome']}").content
            assert c.startswith(b"%PDF")
    c = client.get(f"/lavori/{lid}/file/{e[(f1, 'storica_pdf')]['file']['nome']}").content
    assert b"Storica Analitica" in c and b"100001#100001#F#12#345" in c and b"metodo=Salva" in c
    c = client.get(f"/lavori/{lid}/file/{e[(f1, 'planimetria')]['file']['nome']}").content
    assert b"planimetria PA4" in c
    assert CODICE not in caplog.text


def test_scadenza_per_inattivita(config, portale):
    from fastapi.testclient import TestClient

    from conftest import INTESTAZIONI
    from src.app import crea_app

    config.inattivita_minuti = 0.05  # 3 secondi
    with TestClient(crea_app(config)) as c:
        c.headers.update(INTESTAZIONI)
        sid = c.post("/sessioni", json={"utente": "31", "canale": "personale"}).json()["sessione_id"]
        prima = portale.stato.logout
        d = aspetta(lambda: (lambda s: s if s["stato"] == "scaduta" else None)(c.get(f"/sessioni/{sid}").json()), 20)
        assert "inattività" in d["messaggio"] and d["scade_il"] is None
        assert portale.stato.logout == prima + 1
        assert c.get("/health").json()["sessioni"] == 0
        # la sessione finita resta visibile all'utente, e una nuova si può aprire
        assert c.get("/sessioni?utente=31").json()["sessione"]["stato"] == "scaduta"
        assert c.post("/sessioni", json={"utente": "31", "canale": "personale"}).status_code == 201


def test_logout_allo_spegnimento(config, portale):
    from fastapi.testclient import TestClient

    from conftest import INTESTAZIONI
    from src.app import crea_app

    app = crea_app(config)
    with TestClient(app) as c:
        c.headers.update(INTESTAZIONI)
        sid = accedi(c, "41", "sister")
        prima = (portale.stato.logout, portale.stato.chiusure_sister)
    assert portale.stato.logout == prima[0] + 1 and portale.stato.chiusure_sister == prima[1] + 1
    assert app.state.sessioni.sessioni[sid].stato == "chiusa"


def test_portale_chiude_la_sessione(client, portale):
    sid = accedi(client, "51", "personale")
    clic(client, sid, "#sister")  # SISTER senza convenzione nel portale finto: ok, cambia solo pagina
    sess = client.app.state.sessioni.sessioni[sid]

    async def esci_dal_portale():
        await sess.pagina.goto("https://iampe.agenziaentrate.gov.it/sam/UI/Login?realm=/agenziaentrate")

    client.portal.call(esci_dal_portale)
    aspetta(lambda: stato(client, sid) == "scaduta")


def test_personale_portale_lento(client, portale):
    """19/12/2026: con il portale lento a passare da «Omonimi» alle province l'elenco risultava
    «non trovato»; ora il servizio aspetta la pagina nuova a ogni passo."""
    portale.stato.ritardo_omonimi_s = 2.5
    try:
        sid = accedi(client, "21", "personale", CODICE)
        r = client.post(f"/sessioni/{sid}/lavori", json={
            "riferimento": "prove", "elementi": "tutti", "documenti": ["attuale_pdf"],
        })
        assert r.status_code == 202, r.text
        d = aspetta_lavoro(client, r.json()["lavoro_id"], 240)
        assert d["stato"] == "completato", d
        assert d["totale"] == 3 and d["fatti"] == 3
        assert all(x["esito"] == "ok" for x in _esiti(d).values())
    finally:
        portale.stato.ritardo_omonimi_s = 0.0
