"""BIM, libreria comune: archivio (percorsi, pezzi, .ifczip, indice), Esplora, BCF 2.1 e 3.0, verifiche, giornale.
    cd common/tests && python test_bim.py
"""

from __future__ import annotations

import base64
import errno
import gzip
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "common" / "tests")]

import httpx  # noqa: E402
from bim_finto import IFC, MURO, PORTA, SOLAIO, ServizioFinto, indice  # noqa: E402

from common.bim import archivio as A  # noqa: E402
from common.bim import bcf as BCF  # noqa: E402
from common.bim import cliente as C  # noqa: E402
from common.bim import esplora as E  # noqa: E402
from common.bim import giornale as G  # noqa: E402
from common.bim import verifiche as V  # noqa: E402

ID = "11111111-2222-3333-4444-555555555555"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


class Archivio(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.radice = Path(self.t.name) / "archivio"
        self.base = self.radice / "BIM"
        self.base.mkdir(parents=True)

    def _errore(self, f, *a, stato=None):
        with self.assertRaises(A.ErroreArchivio) as c:
            f(*a)
        if stato:
            self.assertEqual(c.exception.stato, stato, str(c.exception))
        return c.exception

    def test_percorsi_mai_fuori(self):
        fuori = Path(self.t.name) / "segreto"
        fuori.mkdir()
        (fuori / "x.ifc").write_bytes(IFC)
        (self.radice / "link").symlink_to(fuori)
        (self.radice / "link.ifc").symlink_to(fuori / "x.ifc")
        (self.radice / "interno").symlink_to(self.base)
        (self.radice / "a.ifc").write_bytes(IFC)
        for p in ("../segreto/x.ifc", "/etc/passwd", "BIM/../../segreto", "link/x.ifc", "link.ifc", "C:\\x.ifc", "..\\segreto", "a\0b"):
            self._errore(A.dentro, self.radice, p)
        d = A.naviga(self.radice, "")
        self.assertEqual((d["cartelle"], [f["nome"] for f in d["file"]]), (["BIM", "interno"], ["a.ifc"]))
        self._errore(A.naviga, self.radice, "link")
        self._errore(A.naviga, self.radice, "assente", stato=404)

    def test_cartella_non_montata_o_in_sola_lettura(self):
        manca = Path(self.t.name) / "manca"
        e = self._errore(A.pronta, manca, manca / "BIM", True, stato=503)
        self.assertTrue(e.temporaneo and "montata" in str(e))
        self.assertFalse(manca.exists())
        with mock.patch.object(A.os, "access", return_value=False):
            self.assertIn("sola lettura", str(self._errore(A.pronta, self.radice, self.base, True, stato=503)))
            self.assertIn("sola lettura", A.stato_cartella(self.radice, self.base)["messaggio"])
        for codice, parola in ((errno.EROFS, "sola lettura"), (errno.ENOSPC, "Spazio"), (errno.EHOSTDOWN, "non risponde")):
            self.assertIn(parola, str(A.spiega(OSError(codice, "x"), self.base)))
        with mock.patch.object(A.shutil, "disk_usage", return_value=SimpleNamespace(free=10)):
            self._errore(A.controlla_spazio, self.base, 5, stato=507)

    def test_caricamento_a_pezzi(self):
        dati = os.urandom(25)
        A.apri_caricamento(self.base, ID)

        def manda(n, corpo):
            return A.scrivi_pezzo(self.base, ID, n, 25, 10, io.BytesIO(corpo))

        manda(2, dati[20:])  # anche in disordine
        self.assertEqual(self._errore(A.file_caricato, self.base, ID, 25, 10).stato, 409)
        self._errore(manda, 0, dati[:9])  # interrotto: non conta
        self._errore(manda, 0, dati[:11])
        self._errore(manda, 3, b"")
        self.assertEqual(A.ricevuti(self.base, ID), {2})
        manda(0, dati[:10])
        manda(1, b"x" * 10)
        manda(1, dati[10:20])  # rimandato
        self.assertEqual(A.file_caricato(self.base, ID, 25, 10).read_bytes(), dati)
        self._errore(A.scrivi_pezzo, self.base, "../..", 0, 25, 10, io.BytesIO(b""), stato=404)
        A.chiudi_caricamento(self.base, ID)
        self._errore(manda, 0, dati[:10], stato=410)
        A.apri_caricamento(self.base, ID)
        os.utime(self.base / ".caricamenti" / ID, (1, 1))
        self.assertEqual(A.pulisci_orfani(self.base, {ID}, 1), 0)
        self.assertEqual(A.pulisci_orfani(self.base, set(), 1), 1)

    def _zip(self, voci: dict[str, bytes]) -> Path:
        p = Path(self.t.name) / "x.ifczip"
        with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
            for n, c in voci.items():
                z.writestr(n, c)
        return p

    def test_deposito_ifc_e_ifczip(self):
        import hashlib

        sha = hashlib.sha256(IFC).hexdigest()
        p = self._zip({"cartella/modello.IFC": IFC, "leggimi.txt": b"x"})
        self.assertEqual(A.deposita(self.base, p, "s/m/v01", 10**6), (sha, len(IFC)))
        self.assertEqual((self.base / "s/m/v01/originale.ifc").read_bytes(), IFC)
        self.assertEqual(self._errore(A.deposita, self.base, p, "s/m/v02", 10**6, "0" * 64).stato, 409)
        self._errore(A.deposita, self.base, self._zip({"a.ifc": IFC, "b.ifc": IFC}), "s/m/v02", 10**6)
        self.assertIn("STEP", str(self._errore(A.deposita, self.base, self._zip({"a.ifcxml": b"<x/>"}), "s/m/v02", 10**6)))
        self._errore(A.deposita, self.base, self._zip({"a.ifc": IFC + b" " * 10**6}), "s/m/v02", 10**5, stato=413)  # bomba
        altro = Path(self.t.name) / "a.ifc"
        altro.write_bytes(b"%PDF-1.4")
        self.assertIn("STEP", str(self._errore(A.deposita, self.base, altro, "s/m/v02", 10**6)))
        self.assertEqual([x for x in self.base.rglob("*.tmp")], [])
        self.assertEqual(A.cartella_versione("../1A", ID, 3), f"1A/{ID}/v03")
        self.assertEqual(A.cartella_versione(None, ID, 12), f"_senza_sede/{ID}/v12")

    def _indice(self, nome: str, dati: dict | bytes) -> Path:
        p = self.base / nome
        p.write_bytes(gzip.compress(dati if isinstance(dati, bytes) else json.dumps(dati).encode()))
        return p

    def test_cache_degli_indici_limitata(self):
        uno, due = self._indice("a.gz", indice(5)), self._indice("b.gz", indice(6))
        peso = len(json.dumps(indice(6)))
        c = A.CacheIndici(peso + 10)
        self.assertEqual(len(list(c.elementi(uno))), 7)
        self.assertEqual(len(c._dati), 1)
        self.assertEqual(len(list(c.elementi(due))), 8)
        self.assertEqual(len(c._dati), 1)  # il primo è uscito
        piccola = A.CacheIndici(10)
        letti = list(piccola.elementi(uno))
        self.assertEqual([e for _, e in letti], indice(5)["elementi"])
        self.assertEqual(letti[0][0]["piani"][0]["nome"], "Terra")  # testata completa anche senza cache
        self.assertEqual(piccola.occupati, 0)
        for rotto in (b"[]", b'{"elementi":[{"a":1}', b'{"elementi":[{"a":1} {"b"', b"\xff\xfe", b'{"a" 1}'):
            self._errore(lambda r: list(piccola.elementi(self._indice("r.gz", r))), rotto, stato=409)
        (self.base / "t.gz").write_bytes(uno.read_bytes()[:40])
        self._errore(lambda: list(c.elementi(self.base / "t.gz")), stato=409)
        self._errore(lambda: list(c.elementi(self.base / "assente.gz")), stato=409)


class Esplora(unittest.TestCase):
    def cerca(self, *filtri, **k):
        d = indice(2)
        return E.cerca([("v1", ((d, e) for e in d["elementi"]))], [dict(zip(("campo", "op", "valore"), f, strict=False)) for f in filtri], **k)

    def n(self, *filtri, **k):
        return self.cerca(*filtri, **k)["totale"]

    def test_filtri(self):
        self.assertEqual(self.n(), 4)
        self.assertEqual(self.n(("classe", "=", "IfcWall")), 2)
        self.assertEqual(self.n(("classe", "!=", "IFCWALL")), 2)
        self.assertEqual(self.n(("piano", "=", "terra")), 3)
        self.assertEqual(self.n(("materiale", "contiene", "intona")), 2)
        self.assertEqual(self.n(("materiale", "manca")), 1)
        self.assertEqual(self.n(("pset.Pset_WallCommon.FireRating", "esiste")), 2)
        self.assertEqual(self.n(("pset.*.FireRating", "contiene", "60")), 1)
        self.assertEqual(self.n(("pset.Note.uso.sigla.a", "=", "=1+1")), 2)  # punti nei nomi
        self.assertEqual(self.n(("pset.*.IsExternal", "=", "true")), 2)
        self.assertEqual(self.n(("pset.*.IsExternal", "=", False)), 1)
        self.assertEqual(self.n(("quantita.NetVolume", ">", "1,5")), 1)
        self.assertEqual(self.n(("quantita.NetVolume", ">=", 1.5)), 3)
        self.assertEqual(self.n(("quantita.Width", "<", 1)), 1)
        self.assertEqual(self.n(("classe", "=", "IFCDOOR"), ("classe", "=", "IFCSLAB")), 0)
        self.assertEqual(self.n(("classe", "=", "IFCDOOR"), ("classe", "=", "IFCSLAB"), modo="uno"), 2)
        for f in (("boh", "=", 1), ("classe", "~", 1), ("quantita.X", ">", "a"), ("classe", "="), ("pset.X", "esiste")):
            with self.assertRaises(E.RicercaNonValida):
                self.n(f)

    def test_gruppi_pagine_campi(self):
        r = self.cerca(("quantita.NetVolume", "esiste"), raggruppa="classe", per_pagina=1, pagina=2, con_guid=True)
        self.assertEqual((r["totale"], len(r["righe"]), r["righe"][0]["id"], len(r["elementi"])), (3, 1, 11, 3))
        self.assertEqual(r["gruppi"][0], {"valore": "IFCWALL", "conteggio": 2, "quantita": {"NetVolume": 3.0, "Height": 6.0}})
        self.assertIn("quantita.NetVolume", r["colonne"])
        self.assertIn({"valore": None, "conteggio": 1, "quantita": {"Width": 0.9}}, self.cerca(raggruppa="materiale")["gruppi"])
        d = indice(2)
        c = E.campi((d, e) for e in d["elementi"])
        self.assertEqual((c["classi"]["IFCWALL"], c["piani"]), (2, {"Terra": 3, "Primo": 1}))
        self.assertEqual(c["quantita"], ["Height", "NetVolume", "Width"])

    def test_esportazione_senza_formule(self):
        import openpyxl

        d = indice()
        sorgenti = lambda: [("v1", ((d, e) for e in d["elementi"]))]  # noqa: E731
        colonne = ["classe", "nome", "pset.Note.uso.sigla.a", "quantita.NetVolume"]
        f = openpyxl.load_workbook(io.BytesIO(E.esporta_xlsx(sorgenti(), [], "tutti", colonne, {"v1": "=Mod"}))).active
        celle = {(c.value, c.data_type) for r in f.iter_rows() for c in r}
        for atteso in ("=Mod", "=SOMMA(A1)", "=1+1"):
            self.assertIn((atteso, "s"), celle)
        self.assertIn((10, "n"), celle)
        testo = E.esporta_csv(sorgenti(), [], "tutti", colonne, {"v1": "M"}).decode("utf-8-sig")
        self.assertIn("'=SOMMA(A1)", testo)
        self.assertIn(";1,5\r\n", testo)
        self.assertEqual(json.loads(E.esporta_json(sorgenti(), [], "tutti", colonne, {}))["totale"], 3)


def _topic() -> dict:
    vista = {
        "guid": "9bcdeac0-18ea-48fc-8c70-897f07c0bc94", "format_version": 2, "index": 1,
        "perspective_camera": {"camera_view_point": {"x": 1.5, "y": -2.0, "z": 10.0}, "camera_direction": {"x": 0.0, "y": 1.0, "z": 0.0},
                               "camera_up_vector": {"x": 0.0, "y": 0.0, "z": 1.0}, "field_of_view": 60.0, "aspect_ratio": 1.0},
        "components": {"selection": [{"ifc_guid": MURO, "authoring_tool_id": "77", "originating_system": "CAD"}],
                       "coloring": [{"color": "FF5252", "components": [{"ifc_guid": PORTA, "authoring_tool_id": None}]}],
                       "visibility": {"default_visibility": True, "exceptions": [{"ifc_guid": SOLAIO, "authoring_tool_id": None}],
                                      "view_setup_hints": {"spaces_visible": True, "space_boundaries_visible": False, "openings_visible": False}}},
        "clipping_planes": [{"location": {"x": 0.0, "y": 0.0, "z": 3.0}, "direction": {"x": 0.0, "y": 0.0, "z": 1.0}}],
        "lines": [{"start_point": {"x": 0.0, "y": 0.0, "z": 0.0}, "end_point": {"x": 1.0, "y": 1.0, "z": 1.0}}],
        "snapshot": {"snapshot_type": "png", "snapshot_data": base64.b64encode(PNG).decode()},
    }  # fmt: skip
    return {
        "guid": "ae93c5d2-36b4-4a4b-ab4b-43b0e5ad0903", "titolo": "Trave & <pilastro> «à»", "descrizione": "Riga 1\nRiga 2", "tipo": "Interferenza",
        "stato": "Aperta", "priorita": "Alta", "assegnato_a": "rossi", "scadenza": date(2027, 1, 15), "etichette": ["strutture", "urgente"],
        "creato_il": datetime(2026, 7, 1, 9, 30), "creato_da": "bianchi", "modificato_il": datetime(2026, 12, 1, 10, 0), "modificato_da": "verdi",
        "commenti": [{"guid": "8ba4fab0-f32e-42c6-a932-b0d0fa2364f1", "data": datetime(2026, 7, 2, 8, 0), "autore": "verdi", "testo": "Visto",
                      "vista_guid": vista["guid"]}],
        "viste": [vista],
        "extra": {"indice": 4, "fase": "Esecutivo", "collegamenti": ["https://esempio.it/1"], "topic_collegati": [ID],
                  "documenti": [{"guid": ID, "url": "https://esempio.it/d.pdf", "descrizione": "Disegno"}],
                  "file": [{"nome": "a.ifc", "riferimento": None, "data": None, "ifc_project": MURO, "esterno": True}]},
    }  # fmt: skip


def _bcf(voci: dict[str, bytes]) -> bytes:
    u = io.BytesIO()
    with zipfile.ZipFile(u, "w", zipfile.ZIP_DEFLATED) as z:
        for n, c in voci.items():
            z.writestr(n, c)
    return u.getvalue()


MARKUP = b"""
   <?xml version="1.0" encoding="UTF-8"?>
   <Markup><Topic Guid="AE93C5D2-36b4-4a4b-ab4b-43b0e5ad0903" TopicType="Issue" TopicStatus="Active"><Title>%s</Title>
   <CreationDate>2026-08-07T00:42:24.000Z</CreationDate><CreationAuthor>a@example.org</CreationAuthor></Topic>
   <Viewpoints Guid="9bcdeac0-18ea-48fc-8c70-897f07c0bc94"><Viewpoint>v.bcfv</Viewpoint></Viewpoints></Markup>"""


class Bcf(unittest.TestCase):
    def test_andata_e_ritorno(self):
        for versione in BCF.VERSIONI:
            with self.subTest(versione):
                letto = BCF.leggi(BCF.scrivi([_topic()], versione, "Ente", ID))
                self.assertEqual((letto["versione"], letto["avvisi"]), (versione, []))
                self.assertEqual(letto["topic"], [_topic()])

    def test_file_di_esempio_della_libreria(self):
        esempio = Path("/home/claude/engine_components/resources/topics.bcf")
        if not esempio.exists():
            self.skipTest("file di esempio di That Open non presente")
        letto = BCF.leggi(esempio.read_bytes())
        # le immagini «.jpeg» di quel file sono in realtà icone .ico: si avvisa e non si importano
        self.assertEqual(([t["titolo"] for t in letto["topic"]], len(letto["avvisi"])), (["A", "B"], 2))
        self.assertTrue(all("non PNG né JPEG" in a for a in letto["avvisi"]))
        b = letto["topic"][1]
        self.assertAlmostEqual(b["viste"][0]["perspective_camera"]["camera_view_point"]["z"], 2.0317435264587402)
        self.assertEqual(len(b["viste"][0]["components"]["selection"]), 2)
        for versione in BCF.VERSIONI:
            di_nuovo = BCF.leggi(BCF.scrivi(letto["topic"], versione))["topic"]
            for prima, dopo in zip(letto["topic"], di_nuovo, strict=True):
                self.assertEqual(prima, dopo)

    def test_tolleranza_e_difese(self):
        t = BCF.leggi(_bcf({"AE93/markup.bcf": MARKUP % b"Ciao"}))  # senza bcf.version, spazi prima dell'XML, vista mancante
        self.assertEqual((t["topic"][0]["guid"], t["topic"][0]["creato_il"]), ("ae93c5d2-36b4-4a4b-ab4b-43b0e5ad0903", datetime(2026, 8, 7, 2, 42, 24)))
        self.assertIn("manca il file della vista", t["avvisi"][0])
        segreto = Path(tempfile.mkdtemp()) / "s"
        segreto.write_text("SEGRETO")
        for dtd in (b'<!DOCTYPE x [<!ENTITY e SYSTEM "file://%s">]>' % str(segreto).encode(),
                    b'<!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY e "&a;&a;&a;&a;">]>'):  # fmt: skip
            r = BCF.leggi(_bcf({"x/markup.bcf": dtd + (MARKUP % b"&e;").split(b"?>", 1)[1]}))
            self.assertEqual(r["topic"], [])
            self.assertIn("DTD", r["avvisi"][0])
        with mock.patch.object(BCF, "MAX_XML", 1000):
            self.assertIn("troppo grande", BCF.leggi(_bcf({"x/markup.bcf": MARKUP % (b"a" * 5000)}))["avvisi"][0])
        with mock.patch.object(BCF, "MAX_TOTALE", 1000), self.assertRaises(BCF.BcfNonValido):
            BCF.leggi(_bcf({f"{i}/markup.bcf": MARKUP % (b"a" * 600) for i in range(5)}))
        with mock.patch.object(BCF, "MAX_VOCI", 3), self.assertRaises(BCF.BcfNonValido):
            BCF.leggi(_bcf({str(i): b"" for i in range(5)}))
        for non in (b"", b"PK\x03\x04rotto", _bcf({"a.txt": b"x"}), _bcf({"bcf.version": b'<Version VersionId="1.0"/>'})):
            with self.assertRaises(BCF.BcfNonValido):
                BCF.leggi(non)
        buono = bytearray(BCF.scrivi([_topic()]))
        with zipfile.ZipFile(io.BytesIO(buono)) as z:
            i = next(x for x in z.infolist() if x.filename.endswith("markup.bcf"))
        p = i.header_offset + 30 + len(i.filename) + 40
        buono[p : p + 20] = b"\xff" * 20
        self.assertIn("danneggiato", BCF.leggi(bytes(buono))["avvisi"][0])

    def test_vista_dal_visualizzatore(self):
        v = _topic()["viste"][0]
        self.assertEqual(BCF.normalizza_vista({**v, "ignoto": 1}), v)
        senza = {k: x for k, x in v.items() if k != "snapshot"}
        foto = "data:image/png;base64," + base64.b64encode(PNG).decode()
        self.assertEqual(BCF.normalizza_vista({**senza, "immagine": foto})["snapshot"], v["snapshot"])
        y_in_alto = BCF.normalizza_vista({"format_version": 1, "clipping_planes": [{"location": {"x": 1, "y": 3, "z": -2}, "direction": {"x": 0, "y": 1, "z": 0}}]})
        self.assertEqual(y_in_alto["clipping_planes"][0], {"location": {"x": 1.0, "y": 2.0, "z": 3.0}, "direction": {"x": 0.0, "y": -0.0, "z": 1.0}})
        for rotta in ([], {"perspective_camera": {"field_of_view": 60}}, {"lines": [{"start_point": {"x": "nan", "y": 0, "z": 0}}]}, {"immagine": "data:image/svg+xml;base64,PHN2Zz4="}):
            with self.assertRaises(BCF.BcfNonValido):
                BCF.normalizza_vista(rotta)


class Verifiche(unittest.TestCase):
    def test_parametri_esiti_e_segnalazione(self):
        p = V.parametri_clash({"gruppi": {"a": {"modelli": ["v2"], "filtro": {"classi": ["IFCWALL"]}}, "b": {"modelli": [0]}}}, ["v1", "v2"])
        self.assertEqual((p["gruppi"]["a"], p["gruppi"]["b"]), ({"modelli": [1], "filtro": {"classi": ["IFCWALL"]}}, {"modelli": [0], "filtro": {}}))
        for cattivo in ({"tipo": "boh"}, {"gruppi": {"a": {"modelli": [5]}}}, {"tolleranza_mm": -1}, {"gruppi": {"a": {"modelli": []}}}):
            with self.assertRaises(V.VerificaNonValida):
                V.parametri_clash(cattivo, ["v1"])
        esiti = V.con_chiavi([{"chiave": "a"}, {"chiave": "a"}, {"chiave": "è / strana", "x": 1}, {"guid": MURO}, {"guid": PORTA}])
        self.assertEqual(len({e["chiave"] for e in esiti}), 5)
        molti = [{"chiave": str(i), "n": "è" * 50} for i in range(3000)]
        self.assertTrue(V.comprimi(molti).startswith("gz:"))
        self.assertEqual(V.decomprimi(V.comprimi(molti)), molti)
        self.assertEqual(V.decomprimi(V.comprimi(esiti)), esiti)
        s = V.segnalazione(ServizioFinto().clash["esiti"][0], "clash", "Muri/porte")
        self.assertEqual(s["titolo"], "Interferenza: Muro 1 – Porta")
        self.assertIn("Si compenetrano di 12,5 mm.", s["descrizione"])
        cam = s["viste"][0]["perspective_camera"]
        self.assertGreater(cam["camera_view_point"]["z"], 3)  # da sopra: Z in alto
        d, su = cam["camera_direction"], cam["camera_up_vector"]
        self.assertAlmostEqual(sum(d[a] * su[a] for a in "xyz"), 0)
        self.assertEqual(BCF.leggi(BCF.scrivi([{**_topic(), "viste": s["viste"]}], "3.0"))["topic"][0]["viste"][0]["components"]["selection"][1]["ifc_guid"], PORTA)
        self.assertEqual(V.segnalazione({"chiave": "x", "guid": None}, "ids", "T")["viste"], [])
        for tipo, mm, testo in (("rigido", -100.0, "si compenetrano di 100 mm"), ("distanza", 35, "a 35 mm"), ("rigido", 0, "si toccano"),
                                ("rigido", -12.5, "si compenetrano di 12,5 mm"), ("duplicati", 0, "sono uno sull'altro"), ("rigido", None, "")):  # fmt: skip
            self.assertEqual(V.misura_clash({"tipo": tipo, "distanza_mm": mm}), testo)
        descrizione = V.segnalazione({"tipo": "rigido", "distanza_mm": -100, "a": {"nome": "A"}, "b": {"nome": "B"}}, "clash", "T")["descrizione"]
        self.assertIn("\nSi compenetrano di 100 mm.\n", descrizione)

    def test_limiti_del_servizio_spiegati(self):
        """Il 413 del servizio dice quale variabile alzare."""
        import httpx

        from common.bim.cliente import LavoroRifiutato, _errore

        for corpo, atteso in (({"errore": "File troppo grande", "dettagli": "massimo 300 MB (BIM_MASSIMO_MB)"}, "aumentare BIM_MASSIMO_MB"),
                              ({"errore": "Modello troppo grande per la memoria assegnata al servizio BIM", "dettagli": "limite 3072 MB (BIM_MEMORIA_MB)"},
                               "aumentare BIM_MEMORIA_MB")):  # fmt: skip
            e = _errore(httpx.Response(413), json.dumps(corpo).encode())
            self.assertIsInstance(e, LavoroRifiutato)
            self.assertIn(corpo["dettagli"], str(e))
            self.assertIn(atteso, str(e))
            self.assertIn("«Riconverti»", str(e))


class Giornale(unittest.TestCase):
    def pagina(self, **k):
        base = dict.fromkeys(("id", "sede_id", "meteo", "temperatura_min", "temperatura_max", "operai", "mezzi", "lavorazioni", "forniture", "disposizioni",
                              "osservazioni", "annotazioni", "compilato_da", "ruolo_compilatore", "chiuso_da", "chiuso_il", "impronta", "rettifica_di",
                              "motivo_rettifica", "dl_nome", "dl_osservazioni", "dl_verificato_da", "dl_verificato_il"))  # fmt: skip
        return SimpleNamespace(**{**base, "contratto_id": 1, "progressivo": 1, "data": date(2026, 12, 1), "stato": "bozza", **k})

    def test_contenuti_impronta_stampa(self):
        self.assertEqual(sorted(G.CONTENUTI), list(range(1, 11)))
        campi = {c.split(".")[-1] for c, _ in G.CONTENUTI.values()}
        self.assertTrue(campi <= set(G.CAMPI) | set(G.ANNOTAZIONI))
        self.assertEqual(len(G.da_completare(self.pagina())), 3)
        ferma = self.pagina(compilato_da="Rossi", ruolo_compilatore="ispettore_cantiere", annotazioni={"contestazioni": "Lavori sospesi"})
        self.assertEqual(G.da_completare(ferma), [])
        from decimal import Decimal

        a, b = self.pagina(temperatura_min=2.0), self.pagina(temperatura_min=Decimal("2.0"))
        self.assertEqual(G.impronta(a, []), G.impronta(b, []))  # prima e dopo il database
        self.assertNotEqual(G.impronta(a, []), G.impronta(self.pagina(temperatura_min=2.1), []))
        self.assertIn("anteriore", G.avvisi(self.pagina(), date(2026, 12, 2))[0])
        p = self.pagina(lavorazioni=[{"testo": "<b>Getto</b>", "elementi": [{"guid": MURO}]}], rettifica_di="x", ruolo_compilatore="direttore_operativo")
        from common.relazioni import html_relazione

        html = html_relazione("G", "", G.sezioni([(p, [], 7)]))
        for t in ("&lt;b&gt;Getto", MURO, "Rettifica della pagina n. 7", "BOZZA", "da eseguire"):
            self.assertIn(t, html)


class Cliente(unittest.IsolatedAsyncioTestCase):
    async def test_errori_del_servizio(self):
        s = ServizioFinto()
        with tempfile.TemporaryDirectory() as t:
            ifc, uscita = Path(t) / "a.ifc", Path(t) / "u"
            ifc.write_bytes(IFC)
            uscita.mkdir()
            self.assertEqual((await s.cliente().converti(ifc, uscita))["schema"], "IFC4")
            self.assertEqual(s.richieste[-1][1], IFC)
            self.assertEqual(sorted(p.name for p in uscita.iterdir()), ["indice.json", "modello.frag"])
            casi = [((429, "x", {"Retry-After": "33"}), C.ServizioOccupato), ((422, "IFC rotto"), C.LavoroRifiutato), ((500, "x"), C.ErroreServizio),
                    ((503, "x"), C.ServizioSpento), (httpx.ConnectError("x"), C.ServizioSpento), (httpx.ReadTimeout("x"), C.ErroreServizio),
                    (httpx.RemoteProtocolError("x"), C.ErroreServizio)]  # fmt: skip
            for guasto, atteso in casi:
                s.guasti = [guasto]
                with self.assertRaises(atteso) as c:
                    await s.cliente().converti(ifc, uscita)
                if atteso is C.ServizioOccupato:
                    self.assertEqual(c.exception.attesa, 33)
            with self.assertRaises(C.ServizioSpento):
                await s.cliente("sbagliata").converti(ifc, uscita)
            s.in_corso, fatte = 1, len(s.richieste)
            with self.assertRaises(C.ServizioOccupato):
                await s.cliente().converti(ifc, uscita)
            self.assertEqual(len(s.richieste), fatte)  # il file non è partito
            with self.assertRaises(C.ServizioSpento):
                await C.ClienteBim("").versione()


if __name__ == "__main__":
    unittest.main()
