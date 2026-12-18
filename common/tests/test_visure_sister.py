"""Cartella delle visure da SISTER (common/patrimonio/cartelle_visure.py) e client del servizio visure-sister
(common/patrimonio/visure_sister.py): nomi di ambito, sede e file, riuso delle cartelle, suffissi _2/_3,
nessuna riscrittura a parità di impronta, indice.json, _prove, scritture atomiche, percorsi confinati;
chiave X-API-Key, errori in italiano, schermata a blocchi, input validati senza ripetere il testo.
    python -m unittest common.tests.test_visure_sister
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import httpx

from common import percorsi
from common.patrimonio import cartelle_visure as CV
from common.patrimonio.visure_sister import (
    ClientSister,
    ErroreServizio,
    InputNonValido,
    valida_input,
)

IMMOBILE = {"catasto": "F", "belfiore": "H199", "comune": "RAVENNA", "sezione": None, "foglio": "120",
            "particella": "1450", "subalterno": "7"}  # fmt: skip


class Cartelle(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.radice = Path(self._tmp.name) / "VISURE"

    def tearDown(self):
        self._tmp.cleanup()

    def test_chiave_dei_percorsi(self):
        self.assertEqual(percorsi.SOTTOCARTELLE["visure"][1], "VISURE")
        with mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": self._tmp.name}):
            self.assertEqual(percorsi.percorso("visure"), Path(self._tmp.name) / "VISURE")
            self.assertEqual(percorsi.percorso("visure", {"visure": "Catasto\\Visure"}), Path(self._tmp.name) / "Catasto/Visure")

    def test_nomi(self):
        self.assertEqual(CV.nome_ambito(1, "Ravenna"), "1_Ravenna")
        self.assertEqual(CV.nome_sede("1RAV", 'Ospedale "S. Maria delle Croci" Ravenna'), "1RAV_Ospedale S. Maria delle Croci Ravenna")
        self.assertEqual(CV.nome_sede("1A23", "Casa/della:Salute*  di   Lugo?"), "1A23_Casa della Salute di Lugo")
        lungo = CV.nome_sede("2FBR", "x" * 100)
        self.assertEqual(len(lungo), len("2FBR_") + CV.MAX_DENOMINAZIONE)
        self.assertEqual(CV.nome_sede("2FBR", "Sede... "), "2FBR_Sede")  # niente punti in fondo (Windows)
        self.assertEqual(CV.pulisci(".."), "")
        with self.assertRaises(CV.CartellaVisureNonValida):
            CV.nome_sede("", "X")
        self.assertTrue(percorsi._SEGMENTO.match(CV.nome_sede("1RAV", "Forlì – Morgagni/Pierantoni")))

    def test_nome_file(self):
        g = date(2026, 12, 19)
        self.assertEqual(CV.nome_file("attuale_pdf", IMMOBILE, "PDF", g), "H199_F120_P1450_S7_F_attuale_20261219.pdf")
        self.assertEqual(CV.nome_file("storica_xml", IMMOBILE, ".xml", g), "H199_F120_P1450_S7_F_storica_20261219.xml")
        t = {"catasto": "T", "belfiore": "c573", "sezione": "a", "foglio": "0100", "particella": "50/1"}
        self.assertEqual(CV.nome_file("mappa_vettoriale", t, "cxf", g), "C573A_F0100_P501_T_mappa_vettoriale_20261219.cxf")
        self.assertEqual(CV.nome_file("planimetria", {**IMMOBILE, "belfiore": None}, "pdf", g)[:9], "RAVENNA_F")
        for errato in ("p/df", "", "..", "toolong"):
            with self.assertRaises(CV.CartellaVisureNonValida):
                CV.nome_file("attuale_pdf", IMMOBILE, errato, g)
        with self.assertRaises(CV.CartellaVisureNonValida):
            CV.nome_file("altro", IMMOBILE, "pdf", g)
        with self.assertRaises(CV.CartellaVisureNonValida):
            CV.nome_file("attuale_pdf", {"belfiore": "H199"}, "pdf", g)
        self.assertEqual([CV.sottocartella(d) for d in ("attuale_xml", "storica_pdf", "elaborato")], ["aggiornata", "storica", "mappe"])

    def test_cartella_sede_riusata(self):
        s = CV.cartella_sede(self.radice, 1, "Ravenna", "1RAV", "Ospedale Ravenna")
        self.assertEqual(s, self.radice / "1_Ravenna" / "1RAV_Ospedale Ravenna")
        self.assertTrue(all((s / x).is_dir() for x in ("aggiornata", "storica", "mappe")))
        # la denominazione (o il nome dell'ambito) cambia: la cartella resta quella
        self.assertEqual(CV.cartella_sede(self.radice, 1, "Ravenna nuovo", "1RAV", "Ospedale S. Maria delle Croci"), s)
        # un codice che inizia come un altro non lo confonde
        altra = CV.cartella_sede(self.radice, 1, "Ravenna", "1RA", "Altro")
        self.assertNotEqual(altra, s)
        self.assertIsNone(CV.cartella_sede(self.radice, 2, "Faenza", "2FBR", "X", crea=False))
        self.assertFalse((self.radice / "2_Faenza").exists())
        self.assertEqual(CV.cartella_sede(self.radice, 1, "Ravenna", "1RAV", "Y", crea=False), s)

    def test_prove(self):
        p = CV.cartella_prove(self.radice, "mario.rossi")
        self.assertEqual(p, self.radice / "_prove" / "mario.rossi")
        self.assertTrue((p / "mappe").is_dir())
        self.assertIsNone(CV.cartella_prove(self.radice, "altro", crea=False))
        self.assertEqual(CV.nome_prove("Mario Rossi"), "Mario_Rossi")

    def test_archivia_idempotente_e_suffissi(self):
        s = CV.cartella_sede(self.radice, 1, "Ravenna", "1RAV", "Ospedale")
        nome = "H199_F120_P1450_S7_F_attuale_20261219.pdf"
        a = CV.archivia(s, "attuale_pdf", nome, b"uno")
        self.assertTrue(a.nuovo)
        self.assertEqual(a.percorso, s / "aggiornata" / nome)
        self.assertEqual(a.sha256, hashlib.sha256(b"uno").hexdigest())
        mtime = a.percorso.stat().st_mtime_ns
        b = CV.archivia(s, "attuale_pdf", nome, b"uno")  # stessa impronta: non si riscrive
        self.assertFalse(b.nuovo)
        self.assertEqual((b.percorso, b.percorso.stat().st_mtime_ns), (a.percorso, mtime))
        c = CV.archivia(s, "attuale_pdf", nome, b"due")
        self.assertEqual(c.percorso.name, nome.replace(".pdf", "_2.pdf"))
        d = CV.archivia(s, "attuale_pdf", nome, b"tre")
        self.assertEqual(d.percorso.name, nome.replace(".pdf", "_3.pdf"))
        self.assertFalse(CV.archivia(s, "attuale_pdf", nome, b"due").nuovo)  # trova la _2
        # sorgente da file temporaneo: spostato, nessun temporaneo rimasto
        tmp = CV.cartella_temporanei(self.radice) / "x.part"
        tmp.write_bytes(b"<xml/>")
        e = CV.archivia(s, "attuale_xml", nome.replace(".pdf", ".xml"), tmp)
        self.assertTrue(e.nuovo and not tmp.exists())
        self.assertEqual(e.percorso.read_bytes(), b"<xml/>")
        tmp.write_bytes(b"<xml/>")
        self.assertFalse(CV.archivia(s, "attuale_xml", nome.replace(".pdf", ".xml"), tmp).nuovo)
        self.assertFalse(tmp.exists())
        self.assertEqual([x.name for x in s.rglob(".*")], [])  # niente temporanei
        with self.assertRaises(CV.CartellaVisureNonValida):
            CV.archivia(s, "attuale_pdf", "../fuori.pdf", b"x")
        elenco = CV.elenca(s)
        self.assertEqual([(x["sottocartella"], x["nome"]) for x in elenco][:1], [("aggiornata", nome)])
        self.assertEqual(len(elenco), 4)
        self.assertTrue(all(x["data"] for x in elenco))

    def test_scrittura_atomica(self):
        dest = self.radice / "a.bin"
        dest.parent.mkdir(parents=True)
        dest.write_bytes(b"vecchio")
        with mock.patch("common.patrimonio.cartelle_visure.os.replace", side_effect=OSError("disco pieno")):
            with self.assertRaises(OSError):
                CV.scrivi_atomico(dest, b"nuovo")
        self.assertEqual(dest.read_bytes(), b"vecchio")  # il file non resta a metà
        self.assertEqual([p.name for p in self.radice.iterdir()], ["a.bin"])  # temporaneo tolto

    def test_indice(self):
        s = CV.cartella_sede(self.radice, 1, "Ravenna", "1RAV", "Ospedale")
        a = CV.archivia(s, "planimetria", "H199_F120_P1450_S7_F_planimetria_20261219.pdf", b"p")
        CV.aggiorna_indice(s, CV.voce_indice(s, a, "planimetria", IMMOBILE, utente="tecnico", lavoro=3))
        CV.aggiorna_indice(s, CV.voce_indice(s, a, "planimetria", IMMOBILE, utente="tecnico", lavoro=4))  # stessa voce
        voci = CV.leggi_indice(s)
        self.assertEqual(len(voci), 1)
        v = voci[0]
        self.assertEqual((v["file"], v["documento"], v["lavoro"], v["utente"]),
                         ("mappe/H199_F120_P1450_S7_F_planimetria_20261219.pdf", "planimetria", 4, "tecnico"))  # fmt: skip
        self.assertEqual((v["sha256"], v["byte"], v["immobile"]["belfiore"]), (a.sha256, 1, "H199"))
        self.assertEqual(json.loads((s / "indice.json").read_text())["versione"], 1)
        (s / "indice.json").write_text("rotto")
        self.assertEqual(CV.leggi_indice(s), [])

    def test_confinato(self):
        s = CV.cartella_sede(self.radice, 1, "Ravenna", "1RAV", "Ospedale")
        f = CV.archivia(s, "mappa", "H199_F120_P1450_F_mappa_20261219.pdf", b"m").percorso
        rel = CV.relativo(self.radice, f)
        self.assertEqual(rel, "1_Ravenna/1RAV_Ospedale/mappe/H199_F120_P1450_F_mappa_20261219.pdf")
        self.assertEqual(CV.confinato(self.radice, rel), f.resolve())
        self.assertEqual(CV.confinato(self.radice, rel.replace("/", "\\")), f.resolve())
        fuori = Path(self._tmp.name) / "segreto.txt"
        fuori.write_text("x")
        (self.radice / "collegamento").symlink_to(fuori)
        for errato in ("../segreto.txt", "/etc/passwd", "C:/Windows", "1_Ravenna/../../segreto.txt", "", ".",
                       ".temporanei/x.part", "collegamento", "a//../b", "1_Ravenna/./x", "x\x00y"):  # fmt: skip
            with self.assertRaises(CV.CartellaVisureNonValida, msg=errato):
                CV.confinato(self.radice, errato)

    def test_scrivibile(self):
        self.assertEqual(CV.scrivibile(self.radice), (True, None))
        self.assertEqual(list(self.radice.iterdir()), [])
        f = Path(self._tmp.name) / "file"
        f.write_text("x")
        ok, errore = CV.scrivibile(f / "sotto")
        self.assertFalse(ok)
        self.assertTrue(errore)


class ServizioFinto:
    def __init__(self):
        self.ricevute: list[tuple[str, str, bytes]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.ricevute.append((req.method, req.url.path, req.content))
        if req.headers.get("X-API-Key") != "segreta":
            return httpx.Response(403, json={"detail": "API Key non valida"})
        if req.url.path == "/health":
            return httpx.Response(200, json={"status": "ok", "sessioni": 0, "browser": True})
        if req.url.path == "/sessioni" and req.method == "POST":
            return httpx.Response(201, json={"sessione_id": "s1", "stato": "accesso"})
        if req.url.path == "/sessioni":
            return httpx.Response(200, json={"sessione": None})
        if req.url.path == "/sessioni/s1/schermo":
            if req.url.params.get("dopo") == "4":
                return httpx.Response(204)
            return httpx.Response(200, content=b"\xff\xd8jpeg", headers={"X-Schermo-N": "4", "Content-Type": "image/jpeg"})
        if req.url.path == "/sessioni/s1/input":
            return httpx.Response(204)
        if req.url.path == "/sessioni/s1/lavori":
            return httpx.Response(409, json={"detail": "Sessione occupata da un altro lavoro"})
        if req.url.path == "/lavori/L1/file/a.pdf":
            return httpx.Response(200, content=b"%PDF-1.4 visura")
        if req.url.path == "/lavori/L9":
            return httpx.Response(404, json={"detail": "Lavoro non trovato"})
        return httpx.Response(500, text="errore")


class Client(unittest.TestCase):
    def _c(self, servizio, chiave="segreta"):
        return ClientSister("http://aura-visure:8000/", chiave, transport=httpx.MockTransport(servizio))

    def test_chiamate(self):
        servizio = ServizioFinto()

        async def prova():
            async with self._c(servizio) as c:
                self.assertTrue((await c.salute())["browser"])
                self.assertEqual((await c.apri_sessione("u1", "personale"))["sessione_id"], "s1")
                self.assertIsNone(await c.sessione_di("u1"))
                self.assertEqual(await c.schermo("s1"), (b"\xff\xd8jpeg", 4))
                self.assertIsNone(await c.schermo("s1", 4))
                await c.input("s1", valida_input({"tipo": "testo", "testo": "abc"}))
                with self.assertRaises(ErroreServizio) as e:
                    await c.crea_lavoro("s1", "7", "tutti", documenti=["attuale_pdf"])
                self.assertEqual((e.exception.stato, e.exception.messaggio), (409, "Sessione occupata da un altro lavoro"))
                with tempfile.TemporaryDirectory() as d:
                    dest = Path(d) / "a.part"
                    sha = hashlib.sha256(b"%PDF-1.4 visura").hexdigest()
                    self.assertEqual(await c.scarica_file("L1", "a.pdf", dest, sha), (15, sha))
                    with self.assertRaises(ErroreServizio):
                        await c.scarica_file("L1", "a.pdf", dest, "0" * 64)  # file arrivato diverso
                    with self.assertRaises(ErroreServizio):
                        await c.scarica_file("L1", "../segreto", dest)
                with self.assertRaises(ErroreServizio) as e:
                    await c.lavoro("L9")
                self.assertEqual(e.exception.stato, 404)
                with self.assertRaises(ErroreServizio):
                    await c.lavoro("../x")
                with self.assertRaises(ErroreServizio) as e:
                    await c.apri_sessione("u1", "altro")
                self.assertEqual(e.exception.stato, 422)

        asyncio.run(prova())
        corpo = json.loads(next(c for m, p, c in servizio.ricevute if p == "/sessioni" and m == "POST"))
        self.assertEqual(corpo, {"utente": "u1", "canale": "personale"})
        lavoro = json.loads(next(c for _m, p, c in servizio.ricevute if p.endswith("/lavori")))
        self.assertEqual((lavoro["elementi"], lavoro["documenti"], lavoro["riferimento"]), ("tutti", ["attuale_pdf"], "7"))

    def test_errori_in_italiano(self):
        async def prova():
            async with self._c(ServizioFinto(), chiave="sbagliata") as c:
                with self.assertRaises(ErroreServizio) as e:
                    await c.sessione_di("u1")
                self.assertIn("VISURA_API_KEY", e.exception.messaggio)

            def giu(_req):
                raise httpx.ConnectError("rifiutata")

            async with self._c(giu) as c:
                with self.assertRaises(ErroreServizio) as e:
                    await c.salute()
                self.assertEqual((e.exception.messaggio, e.exception.stato), ("Il servizio delle visure non risponde", 502))
            async with self._c(lambda r: httpx.Response(503, json={"detail": 5})) as c:
                with self.assertRaises(ErroreServizio) as e:
                    await c.salute()
                self.assertIn("occupato", e.exception.messaggio)
            async with self._c(lambda r: httpx.Response(429, json={"detail": "Too many"})) as c:
                with self.assertRaises(ErroreServizio) as e:
                    await c.apri_sessione("u1", "sister")
                self.assertEqual(e.exception.stato, 429)
                self.assertIn("Troppi accessi", e.exception.messaggio)
            async with self._c(lambda r: httpx.Response(502, json={"detail": "pulsante non trovato"})) as c:
                with self.assertRaises(ErroreServizio) as e:
                    await c.input("s1", {"tipo": "indietro"})
                self.assertEqual(e.exception.messaggio, "Il comando non è riuscito sulla pagina dell'Agenzia: pulsante non trovato")
            async with self._c(lambda r: httpx.Response(409, json={})) as c:
                with self.assertRaises(ErroreServizio) as e:
                    await c.input("s1", {"tipo": "indietro"})
                self.assertEqual(e.exception.stato, 409)

        asyncio.run(prova())
        with mock.patch.dict(os.environ, {"VISURA_URL": ""}):
            with self.assertRaises(ErroreServizio) as e:
                ClientSister()
            self.assertIn("VISURA_URL", e.exception.messaggio)

    def test_input(self):
        self.assertEqual(valida_input({"tipo": "clic", "x": 10.0, "y": 799, "altro": 1}), {"tipo": "clic", "x": 10, "y": 799})
        self.assertEqual(valida_input({"tipo": "tasto", "tasto": "Shift+Tab"}), {"tipo": "tasto", "tasto": "Shift+Tab"})
        self.assertEqual(valida_input({"tipo": "rotella", "x": 1, "y": 2, "dy": -300})["dy"], -300)
        self.assertEqual(valida_input({"tipo": "indietro", "x": 5}), {"tipo": "indietro"})
        segreto = "PasswordSegreta!123"
        for errato in ({"tipo": "clic", "x": 1280, "y": 1}, {"tipo": "clic", "x": True, "y": 1}, {"tipo": "tasto", "tasto": segreto},
                       {"tipo": "testo", "testo": segreto * 40}, {"tipo": "testo", "testo": ""}, {"tipo": "eval"}, [segreto]):  # fmt: skip
            with self.assertRaises(InputNonValido) as e:
                valida_input(errato)
            self.assertNotIn(segreto, e.exception.messaggio)


if __name__ == "__main__":
    unittest.main()
