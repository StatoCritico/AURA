"""Energia → Curve di carico via HTTP con un servizio portali-energia finto (httpx.MockTransport) e una cartella
temporanea: importazione con anteprima, copertura, serie, scarichi, accesso dell'utente AURA, input mai registrati,
lavori archiviati una volta sola, pausa per CAPTCHA, file raccolti, permessi. Dati inventati.
    cd api/tests && python -m unittest test_energia_portali_api
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

import httpx
import openpyxl
from auth import password as pw
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

import common.patrimonio.modelli  # noqa: F401
from common import gruppi as G
from common.config import Settings
from common.energia import curve as C
from common.energia import curve_dati as CD
from common.models import Base, Ente, EnteDominio, GruppoVoce, Ruolo, User
from common.nocobase import prova

PASSWORD = "Password-di-prova-1"
ENTE = "http://aura.example.it"
P = "/api/v1/energia"
POD, POD2 = "IT001E00000001", "IT001E00000002"
SEGRETO = "PasswordSegreta-SPID-123"
ULTIMO = C.ultimo_mese_chiuso()
PRIMA = CD.sposta_mese(ULTIMO, -1)


def csv_mese(mese: str, valore: str = "0,5", giorni: int = 31) -> bytes:
    """CSV come quello del portale (giorno doppio di ottobre compreso)."""
    serie = {t: CD.Decimal(valore.replace(",", ".")) for t in CD.istanti_mese(mese)}
    righe = [";".join(CD.intestazione_giornaliera())]
    for r in CD.righe_giornaliere(serie)[:giorni]:
        if CD._doppia_ora(r[0]):
            righe.append(f'"{r[0]:%d/%m/%Y}";' + "".join(f'"{valore if i < 12 else 0}";' for i in range(96)))
            righe.append(f'"{r[0]:%d/%m/%Y}";' + "".join(f'"{valore if i >= 8 else 0}";' for i in range(96)))
        else:
            righe.append(f'"{r[0]:%d/%m/%Y}";' + "".join(f'"{0 if v is None else valore}";' for v in r[1:]))
    return "\n".join(righe).encode()


def prepara_db(url: str) -> None:
    async def dati():
        motore = create_async_engine(url)
        async with motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(motore)
        async with AsyncSession(motore, expire_on_commit=False) as s:
            ente = Ente(codice="ausl", nome="ausl", dati_json={}, moduli_json=[])
            s.add(ente)
            await s.flush()
            id_ente = ente.id
            s.add(EnteDominio(dominio="aura.example.it", ente_id=id_ente))
            utenti = {n: User(ente_id=id_ente, username=n, origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                              ruoli=[Ruolo.REDATTORE]) for n in ("energetico", "collega", "lettore", "escluso")}  # fmt: skip
            s.add_all(utenti.values())
            await s.commit()
            gruppi = await G.assicura_gruppi(s, id_ente)
            for gruppo, valore in (("ENERGIA", G.USA), (G.VISITATORI, G.MOSTRA), ("TECNICI", G.INATTIVO)):
                for voce in G.foglie_di("energia"):
                    gv = await s.get(GruppoVoce, (gruppi[gruppo].id, voce))
                    if gv is None:
                        s.add(GruppoVoce(gruppo_id=gruppi[gruppo].id, voce=voce, permesso=valore))
                    else:
                        gv.permesso = valore
            for nome, gruppo in (("energetico", "ENERGIA"), ("collega", "ENERGIA"), ("lettore", G.VISITATORI), ("escluso", "TECNICI")):
                G.assegna(utenti[nome], gruppi[gruppo])
                if "REDATTORE" not in (utenti[nome].ruoli or []):
                    utenti[nome].ruoli = [*(utenti[nome].ruoli or []), "REDATTORE"]
            await s.commit()
        await motore.dispose()

    asyncio.run(dati())


class ServizioFinto:
    def __init__(self):
        self.chiamate: list[tuple[str, str, bytes]] = []
        self.sessioni: dict[str, dict] = {}
        self.lavori: dict[str, dict] = {}
        self.file: dict[str, bytes] = {}

    def conta(self, metodo, percorso):
        return sum(m == metodo and p == percorso for m, p, _c in self.chiamate)

    def pronto(self, lavoro, pod, mese, dati, grandezza="attiva_prelevata"):
        nome = f"{pod}_{grandezza}_{mese}.csv"
        self.file[nome] = dati
        l = self.lavori[lavoro]
        l["fatti"] += 1
        l["risultati"].append({"pod": pod, "grandezza": grandezza, "mese": mese, "esito": "ok", "messaggio": "",
                               "file": {"nome": nome, "byte": len(dati), "sha256": hashlib.sha256(dati).hexdigest()}})  # fmt: skip

    def __call__(self, r: httpx.Request) -> httpx.Response:
        self.chiamate.append((r.method, r.url.path, r.content))
        if r.headers.get("X-API-Key") != "chiave-servizio":
            return httpx.Response(401, json={"detail": "no"})
        parti, corpo = r.url.path.strip("/").split("/"), json.loads(r.content) if r.content else {}
        if parti == ["health"]:
            return httpx.Response(200, json={"status": "ok", "sessioni": 0, "browser": True})
        if parti == ["sessioni"] and r.method == "POST":
            s = {"sessione_id": f"s{len(self.sessioni) + 1}", "utente": corpo["utente"], "canale": corpo["canale"],
                 "stato": "accesso", "raccolti": []}  # fmt: skip
            self.sessioni[corpo["utente"]] = s
            return httpx.Response(201, json=s)
        if parti == ["sessioni"]:
            return httpx.Response(200, json={"sessione": self.sessioni.get(r.url.params["utente"])})
        if parti[0] == "sessioni":
            s = next(x for x in self.sessioni.values() if x["sessione_id"] == parti[1])
            if parti[2] == "schermo":
                if r.url.params.get("dopo") == "7":
                    return httpx.Response(204)
                return httpx.Response(200, content=b"\xff\xd8\xff", headers={"X-Schermo-N": "7"})
            if parti[2] == "input":
                return httpx.Response(204)
            if parti[2] == "esci":
                s["stato"] = "chiusa"
                return httpx.Response(200, json={"stato": "chiusa"})
            if parti[2] == "raccolti":
                if r.method == "DELETE":
                    s["raccolti"] = [x for x in s["raccolti"] if x["nome"] != parti[3]]
                    return httpx.Response(204)
                return httpx.Response(200, content=self.file[parti[3]])
            lid = f"L{len(self.lavori) + 1}"
            self.lavori[lid] = {"lavoro_id": lid, "stato": "in_corso", "fatti": 0, "risultati": [], "messaggio": "",
                                "totale": sum(len(e["mesi"]) for e in corpo["elementi"])}  # fmt: skip
            return httpx.Response(202, json=self.lavori[lid])
        l = self.lavori.get(parti[1])
        if l is None:
            return httpx.Response(404, json={"detail": "lavoro non trovato"})
        if r.method == "DELETE":
            del self.lavori[parti[1]]
            return httpx.Response(200, json={})
        if parti[2:] == ["ferma"]:
            l["stato"] = "fermato"
        if parti[2:] == ["riprendi"]:
            l["stato"] = "in_corso"
        if parti[2:3] == ["file"]:
            return httpx.Response(200, content=self.file[parti[3]])
        return httpx.Response(200, json=l)


class _Registro(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.testi: list[str] = []

    def emit(self, r):
        self.testi.append(r.getMessage() + repr(r.args) + str(r.exc_info))


class EnergiaPortaliApi(unittest.TestCase):
    def setUp(self):
        from main import create_app
        from routers import energia_portali

        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        archivio = Path(self.t.name) / "CONTRATTI"
        archivio.mkdir()
        self.energia = archivio / "ENERGIA"
        self.url = f"sqlite+aiosqlite:///{self.t.name}/prova.db"
        prepara_db(self.url)
        self.servizio = ServizioFinto()
        for p in (mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(archivio), "PORTALI_ENERGIA_URL": "http://p:8000",
                                               "PORTALI_ENERGIA_API_KEY": "chiave-servizio"}),
                  mock.patch.object(energia_portali, "_trasporto", httpx.MockTransport(self.servizio))):  # fmt: skip
            p.start()
            self.addCleanup(p.stop)
        energia_portali._blocchi.clear()
        self.app = create_app(Settings(_env_file=None, database_url=self.url, jwt_secret="x" * 40, cookie_secure=False,
                                       nocobase_ente="ausl", llm_provider="ollama", llm_model="prova",
                                       archivio_dir=self.t.name, upload_max_mb=5))  # fmt: skip
        self.c = self._client("energetico")

    def _client(self, nome):
        c = self.app.test_client()
        self.assertEqual(c.post("/api/v1/auth/login", base_url=ENTE, json={"username": nome, "password": PASSWORD}).status_code, 200)
        return c

    def _r(self, metodo, percorso, stato=200, c=None, **kw):
        r = getattr(c or self.c, metodo)(P + percorso, base_url=ENTE, **kw)
        self.assertEqual(r.status_code, stato, r.get_data()[:500])
        return r

    def _j(self, *a, **kw):
        return self._r(*a, **kw).get_json()

    def _importa(self, file, stato=200, **campi):
        return self._j("post", "/curve/importa", stato, data={
            "codice": POD, "grandezza": "attiva_prelevata", **campi, "files": [(io.BytesIO(b), n) for n, b in file]})  # fmt: skip

    def _sql(self, sql):
        async def leggi():
            motore = create_async_engine(self.url)
            async with motore.connect() as c:
                righe = (await c.execute(text(sql))).all()
            await motore.dispose()
            return righe

        return asyncio.run(leggi())

    def _accedi(self, canale="e_distribuzione"):
        s = self._j("post", "/portali/accesso", json={"canale": canale, "utente": "un-altro"})["sessione"]
        self.servizio.sessioni[s["utente"]]["stato"] = "pronta"
        return self.servizio.sessioni[s["utente"]]

    # ------------------------------------------------------------------ curve

    def test_importa_anteprima_conferma_rilancio(self):
        file = [("ExportData_a.csv", csv_mese("2026-10")), ("ExportData_b.csv", csv_mese("2026-09"))]
        a = self._importa(file)
        self.assertEqual((a["applicata"], [m["esito"] for m in a["mesi"]]), (False, ["nuovo", "nuovo"]))
        self.assertFalse(self.energia.exists())
        self.assertEqual(self._sql("SELECT count(*) FROM energia_curve")[0][0], 0)
        a = self._importa(file, conferma="1")
        self.assertEqual((a["applicata"], a["mesi"][1]["presenti"], a["mesi"][1]["totale"]), (True, 2980, 1490.0))
        self.assertTrue((self.energia / "curve" / POD / "attiva_prelevata" / "2026-10.csv.gz").is_file())
        self.assertEqual([m["esito"] for m in self._importa(file, conferma="1")["mesi"]], ["invariato"] * 2)
        cop = self._j("get", f"/curve/copertura?codice={POD}&grandezza=attiva_prelevata&dal=2026-08&al=2026-10")
        self.assertEqual([m["stato"] for m in cop["mesi"]], ["mancante", "completo", "completo"])
        s = self._j("get", f"/curve/serie?codice={POD}&grandezza=attiva_prelevata&dal=2026-10-25&al=2026-10-25")
        self.assertEqual((s["passo"], len(s["punti"]), s["totale"]), ("quarto", 100, 50.0))
        s = self._j("get", f"/curve/serie?codice={POD}&grandezza=attiva_prelevata&dal=2026-08-31&al=2026-09-01&passo=giorno")
        self.assertEqual(s["punti"], [["2026-08-31", None], ["2026-09-01", 48.0]])
        # il file scaricato da AURA si può ricaricare
        q = f"/curve/scarica?codice={POD}&grandezza=attiva_prelevata&dal=2026-10-01&al=2026-10-31"
        for formato, presenti in (("csv", 2980), ("giornaliero", 2976)):
            b = self._r("get", f"{q}&formato={formato}").get_data()
            self.assertEqual(len(CD.leggi_csv(b).serie), presenti)
        self.assertEqual(self._r("get", f"{q}&formato=xlsx").get_data()[:2], b"PK")
        punti = {p["codice"]: p for p in self._j("get", "/curve/punti")["punti"]}
        self.assertEqual(punti[POD]["grandezze"]["attiva_prelevata"]["mesi"], 2)
        # la griglia comune vede l'indice, in sola lettura
        r = self.c.get("/api/v1/patrimonio/energia_curve", base_url=ENTE)
        self.assertEqual(r.status_code, 200, r.get_data()[:300])

    def test_importa_rifiuta(self):
        a = self._importa([(f"curva_{POD2}_2026-05.csv", csv_mese("2026-05")), ("x.csv", b"<html></html>")], conferma="1")
        self.assertIn("altro POD", a["file"][0]["errore"])
        self.assertIn("pagina web", a["file"][1]["errore"])
        self.assertFalse(a["applicata"])
        a = self._importa([("a.csv", csv_mese("2026-05")), ("b.csv", csv_mese("2026-05", "0,7"))])
        self.assertIn("valori diversi", a["file"][1]["errore"])
        self._importa([("a.csv", csv_mese("2026-05"))], 422, grandezza="produzione")
        self._importa([("a.csv", csv_mese("2026-05"))], 422, codice="../../etc")
        self._importa([("a.csv", csv_mese("2026-05"))], 404, codice="NONESISTE")

    def test_permessi(self):
        lettore, escluso = self._client("lettore"), self._client("escluso")
        self._r("get", "/curve/punti", c=lettore)
        self._r("get", "/portali/lavori", c=lettore)
        for percorso in ("/portali/accesso", "/portali/accesso/schermo"):
            self._r("get", percorso, 403, c=lettore)
        self._r("post", "/portali/accesso", 403, c=lettore, json={"canale": "e_distribuzione"})
        self._r("post", "/portali/lavori", 403, c=lettore, json={})
        self._r("post", "/curve/importa", 403, c=lettore, data={})
        self._r("post", "/curve/importa-archivio", 403, c=lettore, data={})
        self._r("get", "/curve/punti", 403, c=escluso)

    def test_importa_archivio_di_piu_punti(self):
        """ZIP con il POD nel nome: anteprima, conferma, rilancio; poi le misure orarie dello stesso mese non sostituiscono."""
        def archivio(**file):
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as z:
                for n, d in file.items():
                    z.writestr(n.replace("__", "/") + ".csv", d)
            return b.getvalue()

        def invia(dati, nome="curve.zip", stato=200, **campi):
            return self._j("post", "/curve/importa-archivio", stato, data={"file": (io.BytesIO(dati), nome), **campi})

        dati = archivio(**{f"a_{POD}": csv_mese(ULTIMO), f"{POD2}__x": csv_mese(PRIMA), f"b_{POD}": csv_mese(PRIMA), "senza": csv_mese(PRIMA)})
        r = invia(dati)
        self.assertEqual([(p["codice"], p["nuovi"], p["dal"], p["al"]) for p in r["punti"]], [(POD, 2, PRIMA, ULTIMO), (POD2, 1, PRIMA, PRIMA)])
        self.assertEqual((r["applicata"], [x["file"] for x in r["scartati"]]), (False, ["senza.csv"]))
        self.assertIn("senza contatore", r["punti"][1]["avvisi"][0])
        self.assertEqual(self._sql("SELECT count(*) FROM energia_curve")[0][0], 0)
        self.assertTrue(invia(dati, conferma="1")["applicata"])
        self.assertEqual(self._sql("SELECT count(*), min(passo_minuti) FROM energia_curve")[0], (3, 15))
        self.assertEqual([p["invariati"] for p in invia(dati, conferma="1")["punti"]], [2, 1])
        with mock.patch("routers.energia_portali.MAX_SECONDI", -1):  # tempo finito: un punto per volta, gli altri da riprendere
            r = invia(dati, conferma="1")
            self.assertEqual(([p["codice"] for p in r["punti"]], r["restanti"]), ([POD], [POD2]))
            r = invia(dati, conferma="1", solo=POD2)
            self.assertEqual(([p["codice"] for p in r["punti"]], r["restanti"], r["scartati"]), ([POD2], [], []))
        # Excel con un'ora per riga: il mese già quartorario resta, quello nuovo è orario
        prima = CD.sposta_mese(PRIMA, -1)
        libro = openpyxl.Workbook()
        libro.active.append(["Data_Ora", POD])
        for m in (prima, PRIMA):
            for k in sorted({t.astimezone(CD.ROMA).replace(tzinfo=None) for t in CD.istanti_mese(m) if t.minute == 0}):
                libro.active.append([k, 3])
        b = io.BytesIO()
        libro.save(b)
        [p] = invia(b.getvalue(), "storico.xlsx", conferma="1")["punti"]
        self.assertEqual((p["nuovi"], p["invariati"], p["orari"]), (1, 1, 1))
        s = self._j("get", f"/curve/serie?codice={POD}&grandezza=attiva_prelevata&dal={prima}-03&al={prima}-03&passo=quarto")
        self.assertEqual((s["passo"], s["presenti"], s["attesi"], s["orarie"]), ("ora", 24, 24, [prima]))
        self._r("get", f"/curve/scarica?codice={POD}&grandezza=attiva_prelevata&dal={prima}-03&al={prima}-03&formato=giornaliero", 422)
        for dati, nome in ((b"x", "a.zip"), (b"x", "a.xlsx"), (archivio(), "a.zip")):
            invia(dati, nome, 422)
        invia(archivio(**{f"a_{POD}": csv_mese(PRIMA)}), stato=422, grandezza="produzione")

    # ------------------------------------------------------------------ portali

    def test_accesso_e_input_mai_registrati(self):
        registro = _Registro()
        logging.getLogger().addHandler(registro)
        self.addCleanup(logging.getLogger().removeHandler, registro)
        self._r("get", "/portali/accesso/schermo", 409)
        self._r("post", "/portali/accesso", 422, json={"canale": "sister"})
        s = self._accedi()
        self.assertEqual(s["utente"], self._sql("SELECT id FROM users WHERE username='energetico'")[0][0])
        r = self._r("get", "/portali/accesso/schermo")
        self.assertEqual((r.headers["X-Schermo-N"], r.headers["Cache-Control"], r.mimetype), ("7", "no-store", "image/jpeg"))
        self._r("get", "/portali/accesso/schermo?dopo=7", 204)
        self._r("post", "/portali/accesso/input", 204, json={"tipo": "testo", "testo": SEGRETO})
        self.assertIn(SEGRETO.encode(), self.servizio.chiamate[-1][2])
        r = self._r("post", "/portali/accesso/input", 422, json={"tipo": SEGRETO})
        self.assertNotIn(SEGRETO, r.get_data(as_text=True))
        self.assertNotIn(SEGRETO, repr(registro.testi) + repr(self._sql("SELECT * FROM audit_log")))
        # la sessione è solo sua: un collega non la vede
        self.assertIsNone(self._j("get", "/portali/accesso", c=self._client("collega"))["sessione"])
        self.assertEqual(self._j("post", "/portali/accesso/esci")["stato"], "chiusa")
        st = self._j("get", "/portali/servizio")
        self.assertEqual([c["automatico"] for c in st["canali"]], [True, False])
        self.assertNotIn("chiave-servizio", json.dumps(st))

    def test_lavoro_archiviato_una_volta(self):
        self._r("post", "/portali/lavori", 409, json={"codici": [POD]})  # senza accesso
        self._accedi()
        self._importa([("a.csv", csv_mese(PRIMA))], conferma="1")
        l = self._j("post", "/portali/lavori", 201, json={"codici": [POD], "dal": "2020-01", "al": "2099-01"})
        self.assertEqual(len(l["avvisi"]), 2)
        mesi = json.loads(next(c for m, p, c in self.servizio.chiamate if p.endswith("/lavori")))["elementi"][0]["mesi"]
        self.assertEqual((len(mesi), mesi[-1]), (18, ULTIMO))  # anche l'ultimo mese archiviato, che può essere cambiato
        self.servizio.pronto("L1", POD, PRIMA, csv_mese(PRIMA, "0,6"))
        self.servizio.lavori["L1"].update(stato="in_pausa", messaggio="controllo")
        d = self._j("get", f"/portali/lavori/{l['id']}")
        self.assertEqual((d["stato"], d["messaggio"], d["risultati"][0]["archivio"]), ("in_pausa", "controllo", "aggiornato"))
        self._r("post", f"/portali/lavori/{l['id']}/riprendi", 403, c=self._client("collega"))
        self.assertEqual(self._j("post", f"/portali/lavori/{l['id']}/riprendi")["stato"], "in_corso")
        self.servizio.pronto("L1", POD, ULTIMO, csv_mese(PRIMA))  # mese sbagliato: non si archivia
        self.servizio.lavori["L1"]["stato"] = "completato"
        d = self._j("get", f"/portali/lavori/{l['id']}")
        self.assertTrue(d["concluso"])
        self.assertIn("altro mese", d["risultati"][1]["messaggio"])
        self.assertEqual(self.servizio.conta("GET", f"/lavori/L1/file/{POD}_attiva_prelevata_{PRIMA}.csv"), 1)
        self.assertEqual(self.servizio.lavori, {})  # temporanei cancellati
        self._j("get", f"/portali/lavori/{l['id']}")  # rilancio: nessuna chiamata, nessun errore
        riga = self._sql(f"SELECT totale, fonte FROM energia_curve WHERE mese = '{PRIMA}'")[0]
        self.assertAlmostEqual(float(riga[0]), len(CD.istanti_mese(PRIMA)) * 0.6, 3)
        self.assertEqual(riga[1], "e_distribuzione")

    def test_piu_grandezze(self):
        """Attiva immessa e reattiva: elementi separati; un file identico all'attiva prelevata non si archivia."""
        self._accedi()
        self._importa([("a.csv", csv_mese(ULTIMO))], conferma="1")
        self._r("post", "/portali/lavori", 422, json={"codici": [POD], "grandezze": ["produzione"]})
        g = ["reattiva_induttiva_prelevata", "attiva_immessa"]
        l = self._j("post", "/portali/lavori", 201, json={"codici": [POD], "grandezze": g, "dal": ULTIMO, "al": ULTIMO})
        self.assertEqual((sorted(l["grandezze"]), l["punti"], l["totale"]), (sorted(g), 1, 2))
        self.servizio.pronto("L1", POD, ULTIMO, csv_mese(ULTIMO), "attiva_immessa")
        self.servizio.pronto("L1", POD, ULTIMO, csv_mese(ULTIMO, "0,1"), "reattiva_induttiva_prelevata")
        self.servizio.lavori["L1"]["stato"] = "completato"
        d = self._j("get", f"/portali/lavori/{l['id']}")
        self.assertEqual([(r["grandezza"], r["esito"]) for r in d["risultati"]],
                         [("attiva_immessa", "errore"), ("reattiva_induttiva_prelevata", "ok")])  # fmt: skip
        self.assertIn("identico all'attiva prelevata", d["risultati"][0]["messaggio"])
        self.assertEqual(sorted(x[0] for x in self._sql("SELECT grandezza FROM energia_curve")),
                         ["attiva_prelevata", "reattiva_induttiva_prelevata"])  # fmt: skip

    def test_lavoro_fermato_e_servizio_riavviato(self):
        self._accedi()
        l = self._j("post", "/portali/lavori", 201, json={"codici": [POD, POD2]})
        self.servizio.pronto("L1", POD, ULTIMO, csv_mese(ULTIMO))
        d = self._j("delete", f"/portali/lavori/{l['id']}")
        self.assertEqual((d["stato"], d["concluso"], len(d["risultati"])), ("fermato", True, 1))
        l = self._j("post", "/portali/lavori", 201, json={"codici": [POD]})
        self.servizio.lavori.clear()
        d = self._j("get", f"/portali/lavori/{l['id']}")
        self.assertEqual((d["stato"], d["concluso"]), ("errore", True))

    def test_file_raccolti(self):
        s = self._accedi("acquirente_unico")
        self._r("post", "/portali/lavori", 409, json={"codici": [POD]})
        for nome, b in (("0001.csv", csv_mese("2026-05")), ("0002.csv", b"colonna;altra\nx;y\n")):
            self.servizio.file[nome] = b
            s["raccolti"].append({"nome": nome, "sha256": hashlib.sha256(b).hexdigest(), "byte": len(b)})
        m = self._j("post", "/portali/raccolti", json={"file": "0001.csv", "codice": POD, "grandezza": "attiva_prelevata"})["mesi"]
        self.assertEqual((m[0]["mese"], m[0]["esito"]), ("2026-05", "nuovo"))
        self._r("post", "/portali/raccolti", 422, json={"file": "0002.csv", "codice": POD, "grandezza": "attiva_prelevata"})
        self.assertEqual(self._r("get", "/portali/raccolti/0002.csv").get_data(), b"colonna;altra\nx;y\n")
        self._j("post", "/portali/raccolti", json={"file": "0002.csv", "scarta": True})
        self.assertEqual(self._j("get", "/portali/accesso")["sessione"]["raccolti"], [])


if __name__ == "__main__":
    unittest.main()
