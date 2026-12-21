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


def test_personale_solo_elenco_per_conto_di(client, portale):
    """21/12/2026: incaricato di un ente («Stai operando per conto di …») e lavoro «solo elenco»: tutti gli immobili con
    le colonne della riga, nessun documento, ricognizione dei comandi della visura (XML?)."""
    portale.stato.per_conto_di = "AZIENDA USL DI ESEMPIO 01234567890"
    try:
        sid = accedi(client, "41", "personale", CODICE)
        assert client.get(f"/sessioni/{sid}").json()["per_conto_di"] == {
            "nome": "AZIENDA USL DI ESEMPIO", "codice_fiscale": "01234567890"}
        r = client.post(f"/sessioni/{sid}/lavori", json={"riferimento": "elenco", "elementi": "tutti", "solo_elenco": True})
        assert r.status_code == 202, r.text
        d = aspetta_lavoro(client, r.json()["lavoro_id"], 120)
        assert d["stato"] == "completato", d
        assert d["solo_elenco"] is True and d["risultati"] == []
        assert d["messaggio"] == "3 immobili nell'elenco"
        per_chiave = {e["chiave"]: e for e in d["elenco"]}
        assert sorted(per_chiave) == ["F-H199--12-345-1", "F-H294--3-99-4", "T-H199--20-55-"]
        assert per_chiave["F-H199--12-345-1"]["dati"] == {"Indirizzo": "Via Roma 1", "Foglio": "12", "Particella": "345", "Sub": "1"}
        assert per_chiave["F-H199--12-345-1"]["provincia"] == "RAVENNA"
        ric = d["ricognizione"]
        assert ric["immobile"]["foglio"] == "12" and "errore" not in ric, ric
        assert "Attuale" in [p["testo"] for p in ric["visura"]["pulsanti"]]
        assert ric["xml"] is False
        assert d["note"] == []
        # «solo_elenco» non vale con un elenco di elementi
        r = client.post(f"/sessioni/{sid}/lavori", json={"elementi": [{"catasto": "F", "comune": "X", "foglio": "1",
                                                                       "particella": "2", "documenti": ["attuale_pdf"]}],
                                                          "solo_elenco": True})  # fmt: skip
        assert r.status_code == 422
    finally:
        portale.stato.per_conto_di = ""


def test_personale_tutte_le_denominazioni(client, portale):
    """21/12/2026: l'ente compare con più denominazioni (stesso codice fiscale): l'elenco percorre tutte le denominazioni
    × province; lo stesso immobile sotto due nomi è un elemento solo; il documento di un immobile della seconda
    denominazione si trova lo stesso."""
    from portale_finto import IMMOBILI_PERSONALI

    ra, ra_t = IMMOBILI_PERSONALI["RAVENNA"]
    rn = IMMOBILI_PERSONALI["RIMINI"][0]
    portale.stato.omonimi = {
        "AZIENDA USL DI ESEMPIO": {"RAVENNA": [ra, ra_t]},
        "AUSL DI ESEMPIO": {"RAVENNA": [ra, ("800001#800001#F#RA/40#1400#H199##2# #RAVENNA", "F", "Via di Prova 9")],
                            "RIMINI": [rn],
                            # 21/12/2026 sera: comune con l'apostrofo; terreno con un numero nel campo della sezione
                            "FORLI'": [("800002#800002#F#216#27#D704##8# #FORLI'", "F", "Via di Prova 1"),
                                       ("800003#800003#T#3#245#C574#2449## #CESENATICO", "T", "Terreno")]},
    }
    try:
        sid = accedi(client, "42", "personale", CODICE)
        r = client.post(f"/sessioni/{sid}/lavori", json={"elementi": "tutti", "solo_elenco": True})
        d = aspetta_lavoro(client, r.json()["lavoro_id"], 120)
        assert d["stato"] == "completato", d
        per_chiave = {e["chiave"]: e for e in d["elenco"]}
        # «RA/40»: sezione RA, foglio 40
        assert sorted(per_chiave) == ["F-D704--216-27-8", "F-H199--12-345-1", "F-H199-RA-40-1400-2", "F-H294--3-99-4",
                                      "T-C574--3-245-", "T-H199--20-55-"]  # fmt: skip
        assert per_chiave["T-C574--3-245-"]["codice_portale"] == "2449"
        assert per_chiave["F-D704--216-27-8"]["comune"] == "FORLI'"
        assert per_chiave["F-H199--12-345-1"]["soggetti"] == ["AZIENDA USL DI ESEMPIO", "AUSL DI ESEMPIO"]
        assert (per_chiave["F-H199-RA-40-1400-2"]["sezione"], per_chiave["F-H199-RA-40-1400-2"]["foglio"]) == ("RA", "40")
        assert per_chiave["F-H294--3-99-4"]["omonimo"] == 1
        albero = d["ricognizione"]["albero"]
        assert albero["omonimi"] == ["AZIENDA USL DI ESEMPIO", "AUSL DI ESEMPIO"]
        assert [x["province"] for x in albero["province"]] == [["RAVENNA"], ["RAVENNA", "RIMINI", "FORLI'"]]
        # visure per soggetto: una per denominazione × provincia (1 + 2), dopo l'elenco
        r = client.post(f"/sessioni/{sid}/lavori", json={"elementi": "tutti", "solo_elenco": True, "visure_soggetto": "sintetica"})
        assert r.status_code == 202, r.text
        d = aspetta_lavoro(client, r.json()["lavoro_id"], 180)
        assert d["stato"] == "completato", d
        assert d["messaggio"] == "6 immobili nell'elenco, 4 visure per soggetto"
        vs = [x for x in d["risultati"] if x["documento"] == "visura_soggetto"]
        assert [(x["chiave"], x["esito"], x["immobile"]["provincia"]) for x in vs] == [
            ("soggetto-1-1", "ok", "RAVENNA"), ("soggetto-2-1", "ok", "RAVENNA"), ("soggetto-2-2", "ok", "RIMINI"),
            ("soggetto-2-3", "ok", "FORLI'")]
        contenuto = client.get(f"/lavori/{r.json()['lavoro_id']}/file/{vs[2]['file']['nome']}").content
        assert contenuto.startswith(b"%PDF") and b"soggetto sintetica RIMINI AUSL DI ESEMPIO" in contenuto
        assert client.post(f"/sessioni/{sid}/lavori", json={"elementi": "tutti", "visure_soggetto": "sintetica",
                                                            "documenti": ["attuale_pdf"]}).status_code == 422
        # documento di un immobile che c'è solo sotto la seconda denominazione
        el = {k: per_chiave["F-H294--3-99-4"][k] for k in ("catasto", "provincia", "comune", "belfiore", "foglio", "particella",
                                                         "subalterno", "omonimo")}  # fmt: skip
        el.update(chiave="x", documenti=["attuale_pdf"])
        r = client.post(f"/sessioni/{sid}/lavori", json={"elementi": [el]})
        d = aspetta_lavoro(client, r.json()["lavoro_id"], 120)
        assert d["risultati"][0]["esito"] == "ok", d
    finally:
        portale.stato.omonimi = {}
        portale.stato.omonimo = ""
