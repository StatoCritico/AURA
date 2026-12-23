# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AURA
import hashlib
import logging

import pytest
from conftest import CHIAVE, accedi, aspetta, clic, entra, fine, lavora
from portale_finto import POD, POD_NON_ORARIO, POD_RIGIDO, POD_SENZA_DATI, VALORI, csv_mese
from src import edistribuzione as E
from src import portale as P
from src import voci as V


def esiti(d):
    return [(r["pod"][-1], r["mese"], r["esito"]) for r in d["risultati"]]


# ------------------------------------------------------------------ funzioni pure

def test_blocchi_e_mese_del_file():
    assert E.blocchi(["2026-02", "2025-11", "2025-12", "2026-01", "2026-05"]) == [
        ["2025-11", "2025-12", "2026-01"], ["2026-02"], ["2026-05"]]  # fmt: skip
    assert E.mese_del_csv(csv_mese(2026, 5).encode()) == "2026-05"
    assert E.mese_del_csv(b"<html>errore</html>") is None


def test_classifica():
    login = "https://private.e-distribuzione.it/PortaleClienti/s/login/"
    home = "https://private.e-distribuzione.it/PortaleClienti/s/"
    assert P.classifica("e_distribuzione", login, "Entra") == "accesso"
    assert P.classifica("e_distribuzione", home, "Benvenuto nella tua area riservata") == "pronta"
    assert P.classifica("e_distribuzione", home + "curvedicarico", "") == "pronta"
    assert P.classifica("e_distribuzione", home, "caricamento") == "altro"
    assert P.classifica("e_distribuzione", home, "Additional security check is required") == "captcha"
    assert P.classifica("e_distribuzione", home, "", [("https://x/_Incapsula_Resource?a", "")]) == "captcha"
    assert P.classifica("e_distribuzione", "https://altrove.example.it/PortaleClienti/s/", "area riservata") == "altro"


def test_selettori_marcati():
    """Ogni valore del portale dice se è stato visto dal vero o se è da verificare."""
    import inspect

    for riga in inspect.getsource(P).splitlines():
        if riga.startswith(("ED_", "AU_", "URL_", "TESTI_")) and "=" in riga and "ED_GRANDEZZE" not in riga:
            assert "visto in produzione" in riga or "DA VERIFICARE" in riga or "indirizzo pubblico" in riga, riga


# ------------------------------------------------------------------ sessioni

def test_chiave_e_validazione(client):
    assert client.get("/health", headers={"X-API-Key": ""}).json()["browser"] is True
    assert client.get("/sessioni?utente=1", headers={"X-API-Key": "sbagliata"}).status_code == 401
    assert client.post("/sessioni", json={"utente": "1", "canale": "sister"}).status_code == 422
    sid = client.post("/sessioni", json={"utente": "1", "canale": "e_distribuzione"}).json()["sessione_id"]
    assert client.get(f"/sessioni/{sid}/schermo").content[:2] == b"\xff\xd8"
    assert client.post(f"/sessioni/{sid}/lavori", json={"elementi": [{"pod": POD, "mesi": ["2026-05"]}]}).status_code == 409
    r = client.post(f"/sessioni/{sid}/input", content=b"PAROLASEGRETA")
    assert r.status_code == 422 and "PAROLASEGRETA" not in r.text
    assert client.post(f"/sessioni/{sid}/esci").json()["stato"] == "chiusa"


def test_browser_dichiarato(client):
    """Il browser non si traveste: l'agente utente è quello di Chromium."""
    sid = client.post("/sessioni", json={"utente": "1", "canale": "e_distribuzione"}).json()["sessione_id"]
    pagina = client.app.state.sessioni.sessioni[sid].pagina

    async def ua():
        return await pagina.evaluate("navigator.userAgent")

    assert "HeadlessChrome" in client.portal.call(ua)


# ------------------------------------------------------------------ scarico

def test_scarico_completo(client, portale, caplog):
    caplog.set_level(logging.DEBUG)
    sid = accedi(client)
    lid = lavora(client, sid, [{"pod": POD, "mesi": ["2025-11", "2025-12", "2026-01", "2026-02"]},
                               {"pod": POD_NON_ORARIO, "mesi": ["2026-01"]}, {"pod": POD_SENZA_DATI, "mesi": ["2026-01", "2026-02"]},
                               {"pod": POD_RIGIDO, "mesi": ["2026-01", "2026-02"]}])  # fmt: skip
    d = fine(client, lid)
    assert d["stato"] == "completato" and d["fatti"] == d["totale"] == 9
    assert esiti(d) == [("1", "2025-11", "ok"), ("1", "2025-12", "ok"), ("1", "2026-01", "ok"), ("1", "2026-02", "ok"),
                        ("3", "2026-01", "non_disponibile"), ("2", "2026-01", "non_disponibile"), ("2", "2026-02", "non_disponibile"),
                        ("4", "2026-01", "ok"), ("4", "2026-02", "ok")]  # fmt: skip
    assert "non orario" in d["risultati"][4]["messaggio"]
    f = d["risultati"][1]["file"]
    b = client.get(f"/lavori/{lid}/file/{f['nome']}").content
    assert b.decode() == csv_mese(2025, 12) and hashlib.sha256(b).hexdigest() == f["sha256"]
    assert client.get(f"/lavori/{lid}/file/..%2F..%2Fx.csv").status_code == 404
    assert client.get(f"/sessioni/{sid}").json()["stato"] == "pronta"
    # le credenziali arrivano al portale e a nessun altro
    assert portale.stato.credenziali[0]["password"] == "PASSWORD-FINTA-DA-NON-REGISTRARE"
    testo = caplog.text + repr(d) + client.get(f"/sessioni/{sid}").text
    assert not any(x in testo for x in ("PASSWORD-FINTA", "OTP-424242", "persona@example.it", CHIAVE))
    assert client.delete(f"/lavori/{lid}").json()["file_cancellati"] is True
    assert client.get(f"/lavori/{lid}/file/{f['nome']}").status_code == 404


def test_scarico_perso_e_pagina_in_ritardo(client, portale):
    """Un file che non arriva si richiede; se la pagina mostra ancora il mese prima, non si archivia il mese sbagliato."""
    portale.stato.perdi_scarico, portale.stato.ritardo_ms = 2, 900  # più lento delle attese del servizio (0,6 s)
    d = fine(client, lavora(client, accedi(client), [{"pod": POD, "mesi": ["2026-03", "2026-04", "2026-05"]}]))
    assert [e for _p, _m, e in esiti(d)] == ["ok"] * 3
    for r in d["risultati"]:
        dati = client.get(f"/lavori/{d['lavoro_id']}/file/{r['file']['nome']}").content
        assert E.mese_del_csv(dati) == r["mese"]


def test_captcha_ferma_e_riprende(client, portale):
    portale.stato.captcha_dopo = 2
    sid = accedi(client)
    lid = lavora(client, sid, [{"pod": POD, "mesi": ["2026-01", "2026-02", "2026-03", "2026-04"]}])
    d = aspetta(lambda: (x := client.get(f"/lavori/{lid}").json())["stato"] == "in_pausa" and x)
    assert d["motivo"] == "captcha" and d["fatti"] == 2
    s = client.get(f"/sessioni/{sid}").json()
    assert s["stato"] == "attesa" and "persona" in s["messaggio"]
    assert portale.stato.captcha_risolti == 0  # il servizio non tocca il controllo
    clic(client, sid, "#umano")  # lo completa l'utente
    d = fine(client, lid)
    assert d["stato"] == "completato" and [e for *_x, e in esiti(d)] == ["ok"] * 4
    assert portale.stato.scarichi == [f"{POD} 2026-0{m}" for m in (1, 2, 3, 4)]  # niente scaricato due volte


def test_sessione_scaduta_durante_il_lavoro(client, portale):
    portale.stato.scade_dopo = 1
    sid = accedi(client)
    lid = lavora(client, sid, [{"pod": POD, "mesi": ["2026-01", "2026-02"]}])
    d = aspetta(lambda: (x := client.get(f"/lavori/{lid}").json())["stato"] == "in_pausa" and x)
    assert d["motivo"] == "accesso" and len(portale.stato.credenziali) == 2
    entra(client, sid)
    d = fine(client, lid)
    assert d["stato"] == "completato" and [e for *_x, e in esiti(d)] == ["ok"] * 2


def test_ferma_in_pausa_e_uscita(client, portale):
    portale.stato.captcha_dopo = 1
    sid = accedi(client)
    lid = lavora(client, sid, [{"pod": POD, "mesi": ["2026-01", "2026-02"]}])
    assert client.post(f"/lavori/{lid}/riprendi").status_code == 409
    aspetta(lambda: client.get(f"/lavori/{lid}").json()["stato"] == "in_pausa")
    d = client.post(f"/lavori/{lid}/ferma").json()
    assert d["stato"] == "fermato" and d["fatti"] == 1
    assert client.get(f"/lavori/{lid}/file/{d['risultati'][0]['file']['nome']}").status_code == 200  # il file pronto resta


def test_sessione_scaduta_senza_lavoro(client, portale):
    """Il portale chiude la sessione: si rientra nella stessa finestra, non se ne apre un'altra."""
    sid = accedi(client)
    portale.stato.autenticato = False
    client.post(f"/sessioni/{sid}/input", json={"tipo": "ricarica"})
    aspetta(lambda: client.get(f"/sessioni/{sid}").json()["stato"] == "accesso")
    assert "entra di nuovo" in client.get(f"/sessioni/{sid}").json()["messaggio"]
    entra(client, sid)
    aspetta(lambda: client.get(f"/sessioni/{sid}").json()["stato"] == "pronta")


# ------------------------------------------------------------------ grandezza

def test_significato():
    s = V.significato
    assert s("Energia ATTIVA immessa in rete") == {"natura": "attiva", "verso": "immessa"}
    assert s("Reattiva") == {"natura": "reattiva"} and s("Induttiva") == {"natura": "reattiva", "tipo": "induttiva"}
    assert s("Attiva e reattiva") == {} and s("Prelievo") == {"verso": "prelevata"} and s("Attivazione") == {}
    r = V.SIGNIFICATO["reattiva_prelevata"]
    assert not V.compatibile(s("Reattiva induttiva"), r) and V.compatibile(s("Reattiva"), r)
    assert V.bastano({}, V.SIGNIFICATO["attiva_prelevata"]) and not V.bastano({"natura": "attiva"}, V.SIGNIFICATO["attiva_immessa"])
    assert not V.Voce(1, 1, "pulsante", "Attiva il servizio", None).dice and V.Voce(1, 1, "pulsante", "Energia immessa", None).dice


def scarica(client, *grandezze, mesi=("2026-01",), pod=POD):
    return fine(client, lavora(client, accedi(client), [{"pod": pod, "grandezza": g, "mesi": list(mesi)} for g in grandezze]))


def controlla_file(client, d):
    """Ogni file contiene i valori della grandezza chiesta (diversi nel portale finto)."""
    for r in d["risultati"]:
        assert r["esito"] == "ok", r
        b = client.get(f"/lavori/{d['lavoro_id']}/file/{r['file']['nome']}").content.decode()
        assert f'"{VALORI[r["grandezza"]]}";' in b, r
        assert E.mese_del_csv(b.encode()) == r["mese"]


@pytest.mark.parametrize("variante, grandezze", [
    ("tendina", ["attiva_prelevata", "attiva_immessa", "reattiva_induttiva_prelevata", "reattiva_capacitiva_prelevata"]),
    ("separati", ["attiva_immessa", "reattiva_prelevata", "reattiva_immessa"]),
    ("elenco", ["attiva_immessa", "attiva_prelevata", "reattiva_immessa"]),
])  # fmt: skip
def test_grandezza_scelta(client, portale, variante, grandezze):
    portale.stato.variante = variante
    d = scarica(client, *grandezze, mesi=("2026-01", "2026-02"))
    assert [(r["grandezza"], r["mese"]) for r in d["risultati"]] == [(g, m) for g in grandezze for m in ("2026-01", "2026-02")]
    controlla_file(client, d)
    assert portale.stato.trappole == 0
    viste = " ".join(d["ricognizione"])
    assert "immessa" in viste.lower() and "Mario Rossi" not in viste and POD not in viste


@pytest.mark.parametrize("variante, grandezza, vista", [
    ("", "attiva_immessa", None),  # la pagina non ha comandi
    ("tendina", "reattiva_prelevata", "tendina: Energia reattiva induttiva prelevata"),  # solo induttiva e capacitiva
    ("elenco", "reattiva_induttiva_prelevata", "voce: Energia reattiva immessa"),
    ("muta", "attiva_immessa", "pulsante: Immessa"),  # la pagina non conferma la scelta
])  # fmt: skip
def test_grandezza_non_trovata(client, portale, variante, grandezza, vista):
    portale.stato.variante = variante
    d = scarica(client, grandezza)
    assert esiti(d) == [("1", "2026-01", "errore")] and not portale.stato.scarichi
    assert d["risultati"][0]["messaggio"] == "voce non trovata sulla pagina: importa il CSV a mano"
    assert vista is None or any(vista in x for x in d["ricognizione"]), d["ricognizione"]


def test_grandezza_che_torna_indietro_e_intestazione(client, portale):
    """Se la pagina non tiene la scelta o il file dice un'altra grandezza, niente curve con il nome sbagliato."""
    portale.stato.variante = "torna"
    d = scarica(client, "attiva_immessa")
    assert "torna a un'altra grandezza" in d["risultati"][0]["messaggio"] and not portale.stato.scarichi
    portale.stato.variante, portale.stato.titolo = "elenco", "Energia attiva prelevata kWh"
    d = fine(client, lavora(client, d["sessione_id"], [{"pod": POD, "grandezza": "attiva_immessa", "mesi": ["2026-01"]},
                                                       {"pod": POD, "mesi": ["2026-01"]}]))  # fmt: skip
    assert [r["esito"] for r in d["risultati"]] == ["errore", "ok"]
    assert "un'altra grandezza" in d["risultati"][0]["messaggio"]


def test_grandezza_senza_misure(client, portale):
    portale.stato.variante = "separati"
    d = scarica(client, "attiva_immessa", pod=POD_SENZA_DATI)
    assert esiti(d) == [("2", "2026-01", "non_disponibile")]


@pytest.mark.parametrize("corpo", [{}, {"elementi": []}, {"elementi": [{"pod": "X", "mesi": ["2026-01"]}]},
                                   {"elementi": [{"pod": POD, "mesi": ["2026-13"]}]},
                                   {"elementi": [{"pod": POD, "mesi": ["2026-01"]}] * 2},
                                   {"elementi": [{"pod": POD, "grandezza": "produzione", "mesi": ["2026-01"]}]}])  # fmt: skip
def test_lavori_non_validi(corpo):
    from src.lavori import valida_elementi
    from src.sessioni import ErroreSessione

    with pytest.raises(ErroreSessione):
        valida_elementi(corpo.get("elementi"))


def test_acquirente_unico_raccoglie_i_file(client):
    """Portale Consumi: nessuno scarico automatico; il file che l'utente scarica dalla pagina si raccoglie."""
    r = client.post("/sessioni", json={"utente": "1", "canale": "acquirente_unico"})
    sid = r.json()["sessione_id"]
    assert client.post(f"/sessioni/{sid}/lavori", json={"elementi": [{"pod": POD, "mesi": ["2026-05"]}]}).status_code == 422
    clic(client, sid, "#scarica")
    f = aspetta(lambda: client.get(f"/sessioni/{sid}").json()["raccolti"])[0]
    assert f["nome_originale"] == "letture.csv" and "percorso" not in f
    b = client.get(f"/sessioni/{sid}/raccolti/{f['nome']}").content
    assert hashlib.sha256(b).hexdigest() == f["sha256"]
    assert client.delete(f"/sessioni/{sid}/raccolti/{f['nome']}").status_code == 204
    assert client.get(f"/sessioni/{sid}").json()["raccolti"] == []
    assert client.get(f"/sessioni/{sid}/raccolti/{f['nome']}").status_code == 404
