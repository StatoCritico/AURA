"""Patrimonio via HTTP sulle tabelle REALI dei dati (campione su SQLite, common/dati_ente/prova.py):
descrizione delle colonne (sistema in sola lettura, facoltative v7/v8), CRUD con filtri e ricerca,
regole di scrittura (origine "aura", modificato_da, nessuna cancellazione: valido_al), rifiuti
dei trigger, modifica a blocchi (tutto o niente), ente dei dati, esportazione e reimportazione
(.ods/.xlsx) con anteprima, mappa, visure con visura-api finto e allineamento della tabella
catasto (con catasto_visure).
    cd api/tests && python test_patrimonio_api.py
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

import httpx  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

import common.patrimonio.modelli  # noqa: E402,F401 - visure e catasto_visure in Base.metadata
from auth import password as pw  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, Ruolo, User  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.patrimonio import fogli  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://aura.example.it"
ALTRO = "http://altro.example.it"
P = "/api/v1/patrimonio"


def prepara_db(url: str, versione: str = "v8") -> None:
    async def dati():
        motore = create_async_engine(url)
        async with motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(motore, versione=versione)
        async with AsyncSession(motore) as db:
            for codice, dominio in (("ausl", "aura.example.it"), ("altro", "altro.example.it")):
                ente = Ente(codice=codice, nome=codice, dati_json={}, moduli_json=[])
                if codice == "ausl":  # territorio dal profilo dell'ente (migrazione 0118)
                    ente.territorio, ente.mappa_riquadro_json = "Provincia", [[43.70, 11.40], [44.80, 12.85]]
                db.add(ente)
                await db.flush()
                db.add(EnteDominio(dominio=dominio, ente_id=ente.id))
                db.add(User(ente_id=ente.id, username="tecnico", origine="LOCALE",
                            password_hash=pw.calcola(PASSWORD), ruoli=[Ruolo.REDATTORE]))  # fmt: skip
            await db.commit()
        async with AsyncSession(motore) as db:
            from aiuti_gruppi import abilita_tecnici

            await abilita_tecnici(db, ("patrimonio",))
        await motore.dispose()

    asyncio.run(dati())


class _Base(unittest.TestCase):
    versione = "v8"

    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.catasto = Path(cls.cartella.name) / "catasto"
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        prepara_db(cls.url, cls.versione)
        cls.env = mock.patch.dict(os.environ, {"AURA_CATASTO_DIR": str(cls.catasto), "VISURA_API_URL": "http://visure"})
        cls.env.start()
        settings = Settings(
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=5,
        )  # fmt: skip
        cls.app = create_app(settings)

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.cartella.cleanup()

    def _client(self, base=ENTE):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=base, json={"username": "tecnico", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _post(self, c, percorso, corpo, base=ENTE, stato=200):
        r = c.post(P + percorso, base_url=base, json=corpo)
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def _get(self, c, percorso, base=ENTE, stato=200, **query):
        r = c.get(P + percorso, base_url=base, query_string=query)
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def _sql(self, sql: str):
        async def leggi():
            motore = create_async_engine(self.url)
            async with motore.connect() as c:
                righe = (await c.execute(text(sql))).all()
            await motore.dispose()
            return righe

        return asyncio.run(leggi())


class PatrimonioApi(_Base):
    def test_00_superfici_della_sede(self):
        c = self._client()
        sede = self._get(c, "/sedi", per_pagina=1)["righe"][0]["id"]
        c.put(f"{P}/sedi/{sede}", base_url=ENTE, json={"superficie_interna_mq": "1000", "superficie_lorda_mq": "900"})
        d = self._get(c, f"/sedi/{sede}/superfici")
        voci = {v["chiave"]: v for v in d["voci"]}
        self.assertEqual((voci["interna"]["valore"], voci["interna"]["campo"]), (1000.0, "superficie_interna_mq"))
        self.assertIn("scambiate", " ".join(d["controlli"]))
        self.assertTrue(all(v["misura"] and v["comprende"] and v["fonte"] for v in d["voci"]))
        self.assertIn("catastale", voci)
        self.assertFalse({"locata_attiva", "locata_passiva"} & set(voci))  # il gruppo non vede Affitti
        self._get(c, "/sedi/999999/superfici", stato=404)
        self.assertEqual(self.app.test_client().get(f"{P}/sedi/{sede}/superfici", base_url=ENTE).status_code, 401)
        mappa = {s["id"]: s for s in self._get(c, "/mappa/sedi", anche_senza_posizione="1")["sedi"]}
        self.assertEqual(mappa[sede]["superficie_interna_mq"], 1000.0)
        c.put(f"{P}/sedi/{sede}", base_url=ENTE, json={"superficie_interna_mq": None, "superficie_lorda_mq": None})

    def test_01_crud_filtri_blocco(self):
        c = self._client()
        self.assertEqual(self.app.test_client().get(P + "/sedi", base_url=ENTE).status_code, 401)
        d = self._get(c, "/tabelle")
        colonne = {x["campo"]: x for x in d["sedi"]["colonne"]}
        self.assertTrue(d["sedi"]["dei_dati"])
        self.assertTrue(colonne["uuid"]["sola_lettura"] and colonne["uuid"]["sistema"])
        self.assertIn("superficie_scoperta_mq", colonne)  # v8 e script del 28/10
        self.assertIn("superficie_lorda_mq", colonne)  # dal 23/12/2026: soglie di APE e diagnosi se manca l'interna
        self.assertEqual(colonne["possesso"]["opzioni"][:2], ["indisponibile", "proprieta"])
        campi = list(colonne)
        self.assertLess(campi.index("centro_costo"), campi.index("uuid"))  # sistema in fondo

        nuova = self._post(c, "/sedi", {"codice": "1RAZ", "denominazione": "Poliambulatorio Lido Adriano",
                                        "tipo": "Edificio", "ambito_id": 1, "comune_id": 51, "latitudine": "44,4",
                                        "longitudine": 12.29, "possesso": "locazione"}, stato=201)  # fmt: skip
        self.assertEqual((nuova["tipo"], nuova["latitudine"], nuova["origine"], nuova["creato_da"]),
                         ("edificio", 44.4, "aura", "tecnico"))  # fmt: skip
        self.assertEqual(nuova["dismessa"], False)
        self.assertTrue(nuova["uuid"])
        r = self._post(c, "/sedi", {"codice": "2XYZ", "denominazione": "X", "tipo": "edificio", "ambito_id": 1}, stato=422)
        self.assertIn("incoerente con l ambito", r["detail"])  # trigger di coerenza
        self._post(c, "/sedi", {"codice": "X", "denominazione": "X", "tipo": "edificio", "ambito_id": 1}, stato=422)
        self._post(c, "/sedi", {"codice": "1XXX", "denominazione": "X", "tipo": "casa", "ambito_id": 1}, stato=422)
        self._post(c, "/sedi", {"codice": "1XXX", "tipo": "edificio", "ambito_id": 1}, stato=422)  # denominazione
        self._post(c, "/sedi", {"codice": "1XXX", "denominazione": "X", "tipo": "edificio", "ambito_id": 99}, stato=422)
        self._post(c, "/sedi", {"codice": "1RAV", "denominazione": "Doppia", "tipo": "edificio", "ambito_id": 1}, stato=409)
        self._post(c, "/sedi", {"codice": "1XXX", "denominazione": "X", "tipo": "edificio", "ambito_id": 1,
                                "uuid": "a"}, stato=422)  # colonna di sistema  # fmt: skip

        # sottomenu delle sedi (mappatura su tipo, possesso, dismessa)
        immobili = self._get(c, "/sedi", **{"f.tipo": "edificio", "f.dismessa": "0"})
        self.assertEqual(sorted(x["codice"] for x in immobili["righe"]), ["1RAU", "1RAV", "1RAZ", "2FBR", "4CCE"])
        # immobili da reddito: campo apposito sedi.da_reddito (v10, 29/11/2026)
        reddito = self._get(c, "/sedi", **{"f.da_reddito": "1"})
        self.assertEqual([x["codice"] for x in reddito["righe"]], ["5TPR"])
        self.assertEqual([x["codice"] for x in self._get(c, "/sedi", **{"f.tipo": "terreno"})["righe"]], ["5TPR"])
        dismessi = self._get(c, "/sedi", **{"f.tipo": "edificio", "f.dismessa": "1"})
        self.assertEqual([x["codice"] for x in dismessi["righe"]], ["6RAB"])
        self.assertEqual(immobili["etichette"]["ambito_id"]["1"], "1 – Ravenna")
        self.assertEqual(self._get(c, "/sedi", q="brisighella")["totale"], 1)
        self._get(c, "/sedi", stato=422, **{"f.inesistente": "1"})
        v = self._get(c, "/sedi/voci", **{"f.con_padiglioni": "1"})["voci"]
        self.assertEqual([x["etichetta"] for x in v], ["1RAU – Casa Circondariale", '1RAV – Ospedale "S. Maria delle Croci" Ravenna'])
        sch = self._get(c, "/sedi/9")
        self.assertEqual([x["etichetta"] for x in sch["collegati"]["padiglioni"]], ["1RAV001 – Blocco 001", "1RAV002 – Blocco 002"])
        self.assertEqual([x["etichetta"] for x in sch["collegati"]["catasto"]], ["fg 120 part 1450 sub 1"])
        self.assertEqual(len(self._get(c, "/ambiti/1")["collegati"]["sedi"]), 4)
        # cartella dei documenti della manutenzione degli ambiti (22/12/2026): due ambiti possono avere la stessa
        self._post(c, "/ambiti/blocco", {"modifiche": [
            {"id": 1, "campi": {"percorso_manutenzione": r"MANUTENZIONE\Nord"}},
            {"id": 2, "campi": {"percorso_manutenzione": r"MANUTENZIONE\Nord"}}]})  # fmt: skip
        self.assertEqual([self._get(c, f"/ambiti/{i}")["riga"]["percorso_manutenzione"] for i in (1, 2)], [r"MANUTENZIONE\Nord"] * 2)
        for buono in (r"\\server\condivisione\Tecnici\Manut. 2026", r"T:\Tecniche\Città", None):
            self._post(c, "/ambiti/blocco", {"modifiche": [{"id": 2, "campi": {"percorso_manutenzione": buono}}]})
        for sbagliato in (r"MANUTENZIONE\..\altro", "a|b"):
            self._post(c, "/ambiti/blocco", {"modifiche": [{"id": 2, "campi": {"percorso_manutenzione": sbagliato}}]}, stato=422)

        # blocco: un errore annulla tutto
        r = c.post(P + "/sedi/blocco", base_url=ENTE, json={
            "modifiche": [{"id": 9, "campi": {"superficie_verde_mq": "12.500,5"}}, {"id": 50, "campi": {"anno_affidamento": "boh"}}]})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.get_json()["detail"]["errori"][0]["id"], 50)
        self.assertEqual(self._get(c, "/sedi/9")["riga"]["superficie_verde_mq"], 77086.98)
        esito = self._post(c, "/sedi/blocco", {
            "modifiche": [{"id": 9, "campi": {"superficie_verde_mq": "12.500,5"}}],
            "nuove": [{"codice": "4ZZZ", "denominazione": "Casa della salute", "tipo": "edificio", "ambito_id": 4}],
            "elimina": []})  # fmt: skip
        self.assertEqual((esito["modificate"], len(esito["create"])), (1, 1))
        riga = self._get(c, "/sedi/9")["riga"]
        self.assertEqual((riga["superficie_verde_mq"], riga["modificato_da"]), (12500.5, "tecnico"))
        self._post(c, "/sedi/blocco", {"modifiche": [{"id": 9, "campi": {"creato_il": "2020-01-01"}}]}, stato=422)
        # "elimina": la riga resta, con la validità chiusa
        r = c.delete(f"{P}/sedi/{esito['create'][0]}", base_url=ENTE)
        self.assertEqual(r.status_code, 204)
        self.assertEqual(self._get(c, "/sedi", q="4ZZZ")["totale"], 0)
        chiusa = self._get(c, "/sedi", q="4ZZZ", storico="1")["righe"][0]
        self.assertIsNotNone(chiusa["valido_al"])
        self.assertEqual(self._sql("SELECT COUNT(*) FROM sedi WHERE codice = '4ZZZ'")[0][0], 1)

        # un altro ente non vede i dati dell'ente
        c2 = self._client(ALTRO)
        self._get(c2, "/sedi", base=ALTRO, stato=404)
        self._get(c2, "/sedi/9", base=ALTRO, stato=404)
        self.assertEqual(c2.patch(f"{P}/sedi/9", base_url=ALTRO, json={"denominazione": "x"}).status_code, 404)

        # mappa: solo le sedi con le coordinate, con il riepilogo delle altre
        d = self._get(c, "/mappa/sedi")
        m = d["sedi"]
        self.assertEqual(sorted((x["codice"], x["comune"]) for x in m), [("1RAV", "Ravenna (RA)"), ("1RAZ", "Ravenna (RA)")])
        self.assertEqual({x["tipo"] for x in m}, {"edificio"})
        # i raggruppamenti territoriali (1TTT, entità di area) non vanno sulla mappa né nel conteggio
        tutte = self._get(c, "/sedi", per_pagina=500)
        ragg = sum(1 for x in tutte["righe"] if x.get("tipo") == "raggruppamento")
        self.assertGreaterEqual(ragg, 1)
        totale = tutte["totale"] - ragg
        self.assertNotIn("1TTT", {x["codice"] for x in m})
        self.assertEqual((d["diagnosi"]["totale"], d["diagnosi"]["con_coordinate"]), (totale, 2))
        self.assertIn(f"{totale} sedi, 2 con coordinate", d["diagnosi"]["messaggio"])
        self.assertEqual(d["diagnosi"]["esiti"]["vuote"], totale - 2)
        # coordinate scambiate (lon nella latitudine): corrette sulla mappa e segnalate
        r = c.patch(P + "/sedi/9", base_url=ENTE, json={"latitudine": "12,1862", "longitudine": 44.4067})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        rav = next(x for x in self._get(c, "/mappa/sedi")["sedi"] if x["codice"] == "1RAV")
        self.assertEqual((rav["lat"], rav["lon"], rav["invertite"]), (44.4067, 12.1862, True))
        self.assertEqual(c.patch(P + "/sedi/9", base_url=ENTE, json={"latitudine": 44.4067, "longitudine": 12.1862}).status_code, 200)
        cfg = self._get(c, "/mappa/config")
        fonti = {f["id"]: f for f in cfg["fonti"]}
        self.assertTrue({"mappa", "ortofoto", "catasto", "fabbricati"} <= set(fonti))
        # vista d'apertura e nome del territorio dal profilo dell'ente
        self.assertEqual((cfg["riquadro"], cfg["territorio"]), ([[43.70, 11.40], [44.80, 12.85]], "Provincia"))
        self.assertEqual((cfg["centro"], cfg["zoom"]), ([44.25, 12.125], 9))
        # mappa e ortofoto dal browser (CORS aperto), il catasto solo dal server
        self.assertEqual(fonti["mappa"]["diretta"]["url"], "https://tile.openstreetmap.org/{z}/{x}/{y}.png")
        self.assertIn("Ortofoto_AgEA_{anno}", fonti["ortofoto"]["diretta"]["url"])  # AGEA, tutta Italia
        self.assertEqual(fonti["ortofoto"]["anni"], [2024, 2023, 2022])
        self.assertEqual(cfg["edifici3d"], "https://eugenio.statocritico.it")
        self.assertNotIn("diretta", fonti["catasto"])
        self.assertEqual((fonti["fabbricati"]["zoom_min"], fonti["catasto"]["zoom_min"]), (16, 16))
        r = c.get(P + "/mappa/tessere/catasto/5/1/1.png", base_url=ENTE)  # fuori dagli zoom: tessera vuota
        self.assertEqual((r.status_code, r.mimetype), (200, "image/png"))
        # ortofoto dal proxy (ripiego): un anno alla volta, l'anno chiesto va nell'indirizzo della fonte
        chieste = []

        async def finta(_self, url, **_):
            chieste.append(url)
            return httpx.Response(200, content=b"jpeg", headers={"Content-Type": "image/jpeg"})

        with mock.patch("httpx.AsyncClient.get", finta):
            r = c.get(P + "/mappa/tessere/ortofoto/12/2185/1490.png?anno=2023", base_url=ENTE)
            self.assertEqual((r.status_code, r.mimetype, r.data), (200, "image/jpeg", b"jpeg"))
            self.assertEqual(chieste, ["https://geoportale.agea.gov.it/image/rest/services/AgEA/Ortofoto_AgEA_2023/ImageServer/tile/12/1490/2185"])
            self.assertEqual(c.get(P + "/mappa/tessere/ortofoto/12/2185/1490.png?anno=1999", base_url=ENTE).status_code, 422)
        # fonte che non risponde: 502 con il motivo (non più una tessera trasparente muta)
        with mock.patch("httpx.AsyncClient.get", side_effect=httpx.ConnectError("certificato non riconosciuto")):
            r = c.get(P + "/mappa/tessere/mappa/10/545/373.png", base_url=ENTE)
            self.assertEqual(r.status_code, 502)
            self.assertIn("certificato non riconosciuto", r.get_data(as_text=True))
            prova_t = self._get(c, "/mappa/prova-tessere")["fonti"]
            self.assertFalse(prova_t["mappa"]["ok"])
            self.assertIn("ConnectError", prova_t["mappa"]["motivo"])
        # contorni catastali (WFS AdE finto): la particella della tabella catasto (120/1450) vicina al
        # punto, poi dal file conservato senza richiamare il WFS
        gml = """<wfs:FeatureCollection xmlns:CP="http://mapserver.gis.umn.edu/mapserver"
          xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:wfs="http://www.opengis.net/wfs/2.0">{}</wfs:FeatureCollection>"""
        membro = """<wfs:member><CP:CadastralParcel><CP:msGeometry><gml:Polygon><gml:exterior><gml:LinearRing>
          <gml:posList>{}</gml:posList></gml:LinearRing></gml:exterior></gml:Polygon></CP:msGeometry>
          <CP:NATIONALCADASTRALREFERENCE>{}</CP:NATIONALCADASTRALREFERENCE></CP:CadastralParcel></wfs:member>"""
        dentro = "44.4060 12.1850 44.4075 12.1850 44.4075 12.1875 44.4060 12.1875 44.4060 12.1850"
        lontana = "44.4080 12.1880 44.4090 12.1880 44.4090 12.1890 44.4080 12.1880"
        risposta = gml.format(membro.format(dentro, "H199A011900.77") + membro.format(lontana, "H199A012000.1450"))
        chieste.clear()

        async def wfs(_self, url, **_):
            chieste.append(url)
            return httpx.Response(200, content=risposta.encode(), headers={"Content-Type": "text/xml"})

        with mock.patch("httpx.AsyncClient.get", wfs):
            d = self._get(c, "/mappa/contorni", ids="9,50,9")
            self.assertEqual(len(chieste), 1)  # la sede 50 non ha coordinate
            self.assertIn("TYPENAMES=CP:CadastralParcel", chieste[0])
            k = d["contorni"]["9"]
            self.assertEqual((k["esito"], [p["rif"] for p in k["particelle"]]), ("catasto", ["H199A012000.1450"]))
            self.assertEqual(k["particelle"][0]["foglio"], 120)
            self.assertEqual(k["geometria"]["type"], "MultiPolygon")
            self.assertEqual(k["geometria"]["coordinates"][0][0][0], [12.188, 44.408])  # lon, lat
            self.assertEqual(self._get(c, "/mappa/contorni", ids="9")["contorni"]["9"], k)
            self.assertEqual(len(chieste), 1)
            self.assertEqual(d["in_attesa"], [])
            # riepilogo del giro notturno (nessun giro ancora): file pronti e finestra predefinita
            rie = self._get(c, "/mappa/contorni/riepilogo")
            self.assertEqual((rie["ultimo_giro"], rie["file_pronti"], rie["finestra"]), (None, 1, "01:30-05:30"))
        with mock.patch("httpx.AsyncClient.get", side_effect=httpx.ConnectError("rete assente")):
            r = c.patch(P + "/sedi/9", base_url=ENTE, json={"latitudine": 44.4068, "longitudine": 12.1862})
            self.assertEqual(r.status_code, 200)  # punto cambiato: si ricalcola, l'errore torna leggibile
            d = self._get(c, "/mappa/contorni", ids="9")
            self.assertEqual((d["contorni"], list(d["errori"])), ({}, ["9"]))
            self.assertIn("rete assente", d["errori"]["9"])
        self.assertEqual(c.patch(P + "/sedi/9", base_url=ENTE, json={"latitudine": 44.4067, "longitudine": 12.1862}).status_code, 200)

    def test_015_suggerimenti(self):
        c = self._client()
        voci = lambda tabella, campo, q, **x: self._get(c, f"/{tabella}/suggerimenti/{campo}", q=q, **x)  # noqa: E731
        # i valori già usati nella colonna
        nome = self._sql("SELECT denominazione FROM sedi WHERE denominazione IS NOT NULL ORDER BY id LIMIT 1")[0][0]
        self.assertIn(nome, voci("sedi", "denominazione", nome[:6].lower())["voci"])
        self.assertEqual(voci("sedi", "denominazione", "")["voci"], [])
        self.assertEqual(voci("sedi", "denominazione", "%")["voci"], [])  # % non è un carattere jolly
        # gli elenchi di AURA: provincia dai comuni, nome utente anche dall'e-mail (solo dell'ente, chi scrive ne vede i nomi)
        self.assertTrue(voci("comuni", "provincia", self._sql("SELECT provincia FROM comuni WHERE provincia IS NOT NULL LIMIT 1")[0][0])["voci"])
        voci("sedi", "id", "1", stato=404)
        voci("sedi", "inesistente", "1", stato=404)
        self._get(self.app.test_client(), "/sedi/suggerimenti/denominazione", q="a", stato=401)

    def test_02_esporta_importa(self):
        c = self._client()
        for formato, valore in (("ods", 13000), ("xlsx", 14000)):
            r = c.get(P + "/sedi/esporta", base_url=ENTE, query_string={"formato": formato})
            self.assertEqual(r.status_code, 200, r.data[:300])
            titoli, righe = fogli.leggi(r.data, f"x.{formato}")
            self.assertIn("Ambito (nome)", titoli)
            i_cod, i_sup = titoli.index("Codice"), titoli.index("Superficie interna m²")
            riga = next(x for x in righe if x[i_cod] == "1RAV")
            riga[i_sup] = valore
            nuova = [None] * len(titoli)
            nuova[i_cod] = "6Z9" + formato[0].upper()
            nuova[titoli.index("Denominazione")] = f"Nuova sede {formato}"
            nuova[titoli.index("Tipo")] = "edificio"
            nuova[titoli.index("Ambito (nome)")] = "6 – Rimini"
            contenuto = fogli.scrivi(formato, titoli + ["Colonna strana"], [r + [1] for r in righe] + [nuova + [2]])
            dati = {"file": (io.BytesIO(contenuto), f"sedi.{formato}")}
            a = c.post(P + "/sedi/importa", base_url=ENTE, data=dati, content_type="multipart/form-data").get_json()
            self.assertEqual(a["conteggi"], {"nuove": 1, "modificate": 1, "errori": 0}, a)
            self.assertEqual(a["colonne_ignorate"], ["Colonna strana"])
            self.assertFalse(a["applicata"])
            dati = {"file": (io.BytesIO(contenuto), f"sedi.{formato}"), "conferma": "1"}
            a = c.post(P + "/sedi/importa", base_url=ENTE, data=dati, content_type="multipart/form-data").get_json()
            self.assertTrue(a["applicata"], a)
            nuove = self._get(c, "/sedi", q=f"Nuova sede {formato}")["righe"]
            self.assertEqual((nuove[0]["ambito_id"], nuove[0]["origine"]), (6, "aura"))
            self.assertEqual(self._get(c, "/sedi/9")["riga"]["superficie_interna_mq"], valore)
        # errori: niente si applica
        contenuto = fogli.scrivi("csv", ["ID", "Anno di affidamento"], [[99999, 1990], [9, "x"]])
        a = c.post(P + "/sedi/importa", base_url=ENTE, data={"file": (io.BytesIO(contenuto), "s.csv"), "conferma": "1"},
                   content_type="multipart/form-data").get_json()  # fmt: skip
        self.assertFalse(a["applicata"])
        self.assertEqual(a["conteggi"]["errori"], 2, a)

    def test_03_visure(self):
        c = self._client()
        risposta = {"request_id": "req_F_1450", "tipo_catasto": "F", "status": "completed", "timestamp": "2026-11-20T10:00:00",
                    "data": {"immobili": [
                        {"Foglio": "120", "Particella": "1450", "Sub": "1", "Categoria": "B/2", "Classe": "2",
                         "Consistenza": "42300", "Rendita": "98.450,00"},
                        {"Foglio": "120", "Particella": "1450", "Sub": "2", "Categoria": "C/6", "Classe": "1",
                         "Consistenza": "20", "Rendita": "1.200,00"}]}}  # fmt: skip
        richieste = []
        coda_piena = {"attiva": False}

        def gestore(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/visura" and coda_piena["attiva"]:
                return httpx.Response(429, json={"detail": "coda piena"})
            if req.url.path == "/visura":
                corpo = json.loads(req.content)
                richieste.append(corpo)
                return httpx.Response(200, json={"request_ids": [f"req_F_{corpo['particella']}"], "status": "queued"})
            if req.url.path == "/health":
                return httpx.Response(200, json={"status": "healthy", "authenticated": True, "queue_size": 0})
            if req.url.path == "/visura/req_F_1450":
                return httpx.Response(200, json=risposta)
            return httpx.Response(200, json={"status": "error", "error": "particella inesistente"})

        trasporto = httpx.MockTransport(gestore)
        originale = httpx.AsyncClient.__init__

        def init(self_, *a, **kw):
            kw["transport"] = trasporto
            originale(self_, *a, **kw)

        with mock.patch.object(httpx.AsyncClient, "__init__", init):
            st = self._get(c, "/visure/stato")
            self.assertTrue(st["visura_api"]["autenticato"])
            elenco = {x["id"]: x for x in self._get(c, "/visure/sedi", **{"f.dismessa": "0"})["sedi"]}
            self.assertEqual(elenco[9]["particelle"], ["120/1450"])
            self.assertEqual(elenco[50]["particelle"], ["30/210"])
            e = self._post(c, "/visure/scarica", {"tipo": "attuale", "sede_ids": [9, 50, 8], "catasto": "F"})
            self.assertEqual(len(e["richieste"]), 2)
            self.assertEqual(len(e["errori"]), 1)  # 1RAU senza unità catastali
            self.assertEqual((richieste[0]["provincia"], richieste[0]["comune"]), ("Ravenna", "RAVENNA"))
            self._post(c, "/visure/scarica", {"tipo": "storica", "sede_ids": [9]}, stato=501)
            a = self._post(c, "/visure/aggiorna", {})
            self.assertEqual((a["completate"], a["errori"], a["in_coda"]), (1, 1, 0))
            coda_piena["attiva"] = True
            e = self._post(c, "/visure/scarica", {"tipo": "attuale", "sede_ids": [9], "catasto": "F"})
            self.assertEqual((len(e["richieste"]), len(e["errori"])), (0, 1))
        # registro delle visure (audit_log): chi, quando, immobile, esito; anche la richiesta rifiutata
        registro = self._get(c, "/visure/registro")["registro"]
        self.assertEqual(sorted(r["esito"] for r in registro), ["COMPLETATA", "ERRORE", "RICHIESTA", "RICHIESTA", "RIFIUTATA"])
        self.assertEqual(registro[0]["esito"], "RIFIUTATA")  # la più recente prima
        self.assertEqual((registro[0]["foglio"], registro[0]["particella"], registro[0]["sede_id"]), ("120", "1450", 9))
        self.assertIn("errore", registro[0])
        fatta = next(r for r in registro if r["esito"] == "COMPLETATA")
        self.assertEqual((fatta["richiesta"], fatta["comune"], fatta["unita_lette"]), ("req_F_1450", "Ravenna", 2))
        self.assertTrue(all(r["utente"] and r["quando"] for r in registro))
        self.assertEqual(self._get(c, "/visure/registro", dal="2100-01-01")["registro"], [])
        self.assertEqual(len(list(self.catasto.rglob("*.json"))), 1)

        an = self._post(c, "/visure/allinea/anteprima", {})
        self.assertEqual((an["conteggi"]["nuove"], an["conteggi"]["modificate"]), (1, 1), an)
        self.assertEqual(an["nuove"][0]["sede_id"], 9)
        self.assertIn("rendita", an["modificate"][0]["differenze"])
        ok = self._post(c, "/visure/allinea/conferma", {"nuove": "tutte", "modificate": "tutte"})
        self.assertEqual((ok["applicate"]["nuove"], ok["applicate"]["modificate"]), (1, 1), ok)
        unita = {u["subalterno"]: u for u in self._get(c, "/catasto", **{"f.sede_id": "9"})["righe"]}
        self.assertEqual(sorted(unita), ["1", "2"])
        self.assertEqual((unita["2"]["categoria"], unita["2"]["origine"], unita["2"]["comune_catastale_id"]), ("C/6", "aura", 51))
        dettagli = {d["catasto_id"]: d for d in self._get(c, "/catasto_visure")["righe"]}
        self.assertEqual((dettagli[1]["rendita"], dettagli[1]["tipo_catasto"], dettagli[1]["fonte"]), (98450.0, "F", "visura_api"))
        self.assertEqual(dettagli[unita["2"]["id"]]["rendita"], 1200.0)
        self._post(c, "/catasto_visure", {"rendita": 1}, stato=403)  # la scrive solo l'allineamento
        an = self._post(c, "/visure/allinea/anteprima", {})
        self.assertEqual((an["conteggi"]["nuove"], an["conteggi"]["modificate"]), (0, 0), an)
        visure = self._get(c, "/visure")["righe"]
        self.assertEqual(sorted(v["stato"] for v in visure), ["allineata", "errore"])


class PatrimonioV7(_Base):
    """Schema di produzione prima della migrazione 08 e degli script del 28/10."""

    versione = "v7"

    def test_colonne_facoltative(self):
        c = self._client()
        colonne = [x["campo"] for x in self._get(c, "/tabelle")["sedi"]["colonne"]]
        self.assertNotIn("superficie_scoperta_mq", colonne)
        s = self._post(c, "/sedi", {"codice": "1RAZ", "denominazione": "Nuova", "tipo": "edificio", "ambito_id": 1}, stato=201)
        self.assertNotIn("superficie_scoperta_mq", s)
        self._post(c, "/sedi", {"codice": "1RAY", "denominazione": "Nuova", "tipo": "edificio", "ambito_id": 1,
                                "superficie_scoperta_mq": 3}, stato=422)  # fmt: skip
        r = c.put(f"{P}/sedi/9", base_url=ENTE, json={"note": "prova v7"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(len(self._get(c, "/sedi", **{"f.tipo": "edificio"})["righe"]), 6)
        # prima della v10 il sottomenu Immobili da reddito è vuoto, senza errore
        self.assertEqual(self._get(c, "/sedi", **{"f.da_reddito": "1"})["righe"], [])
        self.assertNotIn("da_reddito", colonne)


if __name__ == "__main__":
    unittest.main()
