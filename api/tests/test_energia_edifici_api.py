"""Energia via HTTP (23/12/2026), dati inventati sul campione in SQLite: importazione dei fogli dell'ufficio (rotta
comune POST /energia/importa: anteprima, abbinamento della sede, conferma, rilancio, permessi), scheda della sede, copertura di
APE e diagnosi, regole di impianti, APE e officine dalla griglia.

    cd api/tests && python test_energia_edifici_api.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from io import BytesIO
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

import openpyxl  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

from common.config import Settings  # noqa: E402
from common.models import GruppoVoce  # noqa: E402

P = "/api/v1/patrimonio"
EN = "/api/v1/energia"
SEDE, SENZA_SUPERFICIE, DISMESSA, TERRENO = 9, 8, 300, 320  # id delle sedi del campione (common/nocobase/prova.py)


def foglio(**fogli) -> bytes:
    libro = openpyxl.Workbook()
    libro.remove(libro.active)
    for nome, righe in fogli.items():
        f = libro.create_sheet(nome)
        for r in righe:
            f.append(r)
    b = BytesIO()
    libro.save(b)
    return b.getvalue()


def file_ape(stato="Valido") -> bytes:
    return foglio(
        APE=[["COD", "Sede", "Data redazione", "Data scadenza", "Stato", "Codice_SACE", "Professionista"],
             ["1VEC", "Corpo A", datetime(2023, 11, 28), datetime(2033, 11, 28), stato, "00001-000001-2023", "ING. PROVA"],
             ["1VEC", None, datetime(2014, 1, 17), None, "Da aggiornare", "00001-000002-2014", "ING. PROVA"]],
        DE=[["COD", "Sede", "Data redazione", "Professionista", "RT"],
            ["1VEC", "Corpo A", "30/08/20219", "ING. PROVA", "SI"],
            ["9ZZ", "Ignota", datetime(2020, 1, 1), "ING. PROVA", "SI"]])  # fmt: skip


class EnergiaEdificiApi(unittest.TestCase):
    def setUp(self):
        from main import create_app

        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.url = f"sqlite+aiosqlite:///{self.cartella.name}/prova.db"
        prepara_db(self.url)
        self.permessi({"energia": "usa"})
        self.app = create_app(Settings(
            _env_file=None, database_url=self.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=self.cartella.name, upload_max_mb=5))  # fmt: skip
        self.c = self.app.test_client()
        r = self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def permessi(self, voci: dict[str, str]) -> None:
        """Permesso di ogni voce (una principale vale per tutte le sue schede) per il gruppo Tecnici."""
        async def scrivi():
            from aiuti_gruppi import abilita_tecnici

            from common import gruppi as G

            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                await abilita_tecnici(db, tuple(voci))
                for voce, p in voci.items():
                    for gv in (await db.scalars(select(GruppoVoce).where(GruppoVoce.voce.in_(G.foglie_di(voce))))).all():
                        gv.permesso = p
                await db.commit()
            await motore.dispose()

        asyncio.run(scrivi())

    def ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def importa(self, contenuto: bytes, conferma=False, abbinamenti=None, nome="elenco.xlsx", stato=200, **campi):
        r = self.c.post(f"{EN}/importa", base_url=ENTE, content_type="multipart/form-data", data={
            "file": (BytesIO(contenuto), nome), "conferma": "1" if conferma else "0",
            "abbinamenti": json.dumps(abbinamenti or {}), **campi})  # fmt: skip
        return self.ok(r, stato)

    def crea(self, tabella: str, _http=201, **campi):
        return self.ok(self.c.post(f"{P}/{tabella}", base_url=ENTE, json=campi), _http)

    def righe(self, tabella: str):
        return self.ok(self.c.get(f"{P}/{tabella}", base_url=ENTE))["righe"]

    def scheda(self, sede: int):
        r = self.ok(self.c.get(f"{EN}/sedi/{sede}", base_url=ENTE))
        return {z["scheda"]: z for z in r["sezioni"]}

    # ----------------------------------------------------------------- importazione

    def test_importa_anteprima_abbinamento_conferma_rilancio(self):
        a = self.importa(file_ape())
        self.assertEqual({x["codice"] for x in a["importatori"]}, {"ape", "diagnosi"})
        self.assertEqual((a["conteggi"]["senza_sede"], a["conteggi"]["nuove"], a["applicata"]), (4, 0, False))
        self.assertEqual({m["riferimento"]: m["righe"] for m in a["sedi_mancanti"]}, {"1VEC": 3, "9ZZ": 1})
        # con la sede scelta: anteprima, niente scritto
        a = self.importa(file_ape(), abbinamenti={"1VEC": SEDE})
        self.assertEqual((a["conteggi"]["nuove"], a["conteggi"]["senza_sede"]), (3, 1))
        self.assertTrue(any("illeggibile" in x for r in a["righe"] for x in r["avvisi"]))
        self.assertEqual(self.righe("energia_ape"), [])
        # conferma: la sede scelta si ricorda; la riga senza sede resta fuori
        a = self.importa(file_ape(), conferma=True, abbinamenti={"1VEC": SEDE})
        self.assertEqual((a["conteggi"]["nuove"], a["conteggi"]["errori"], a["applicata"]), (3, 0, True))
        per = {r["codice_sace"]: r for r in self.righe("energia_ape")}
        self.assertEqual(per["00001-000002-2014"]["data_scadenza"], "2024-01-17")  # predefinita: +10 anni
        (d,) = self.righe("energia_diagnosi")
        self.assertEqual((d["data_redazione"], d["relazione_tecnica"], d["sede_id"]), (None, True, SEDE))
        # rilancio senza abbinamenti: tutto invariato
        a = self.importa(file_ape(), conferma=True)
        self.assertEqual((a["conteggi"]["invariate"], a["conteggi"]["nuove"], a["conteggi"]["aggiornate"]), (3, 0, 0))
        # file cambiato: si aggiorna la stessa riga
        a = self.importa(file_ape("Annullato"), conferma=True)
        self.assertEqual((a["conteggi"]["aggiornate"], a["conteggi"]["invariate"]), (1, 2))
        self.assertEqual(len(self.righe("energia_ape")), 2)

    def test_importa_rifiuti(self):
        self.importa(b"non un foglio", stato=422)
        self.importa(foglio(X=[["a", "b"]]), stato=422)
        r = self.c.post(f"{EN}/importa", base_url=ENTE, data={}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 422)

    def test_csv_modello_importazione_e_permessi(self):
        r = self.ok(self.c.get(f"{EN}/importa", base_url=ENTE))
        self.assertIn("energia_consumi", [m["tabella"] for m in r["modelli_csv"]])
        m = self.c.get(f"{EN}/importa/modello?tabella=energia_ape", base_url=ENTE)
        self.assertEqual(m.status_code, 200)
        self.assertTrue(m.get_data().decode("utf-8-sig").startswith("tabella;sede;padiglione;Descrizione;Data di redazione;"))
        self.assertEqual(self.c.get(f"{EN}/importa/modello?tabella=sedi", base_url=ENTE).status_code, 404)
        csv = "tabella;sede;Descrizione;Data di redazione\nenergia_ape;1VEC;Edificio;05/03/2024\n".encode("cp1252")
        r = self.importa(csv, conferma=True, nome="ape.csv", abbinamenti={"1VEC": 1})
        self.assertEqual((r["conteggi"]["nuove"], r["importatori"][0]["codice"]), (1, "csv_energia_ape"))
        self.assertEqual(self.importa(csv, conferma=True, nome="ape.csv")["conteggi"]["invariate"], 1)
        self.assertEqual(self.righe("energia_ape")[0]["data_redazione"], "2024-03-05")
        self.permessi({"energia": "mostra"})
        self.assertEqual(self.ok(self.c.get(f"{EN}/importa", base_url=ENTE))["modelli_csv"], [])
        self.assertEqual(self.c.get(f"{EN}/importa/modello?tabella=energia_ape", base_url=ENTE).status_code, 403)

    def test_importa_permessi(self):
        self.permessi({"energia": "mostra"})
        self.importa(file_ape(), stato=403)
        # «usa» solo sugli APE: del file si leggono solo quelli
        self.permessi({"energia.ape": "usa"})
        a = self.importa(file_ape(), abbinamenti={"1VEC": SEDE})
        self.assertEqual([x["codice"] for x in a["importatori"]], ["ape"])
        self.assertEqual(a["conteggi"]["nuove"], 2)

    def test_importa_impianti_e_stato(self):
        contenuto = foglio(FV=[
            ["Edificio", "ubicazione", "Pot\n(kWp)", "Tipologia", "anno costruzione", "valore", "Note"],
            ["EDIFICIO A", "VIA A", 34, "Tetto piano", datetime(2023, 6, 19), 61200, None],
            ["EDIFICIO B", "VIA B", 16, "Pensilina", datetime(2024, 9, 30), 1, "in corso di completamento"]])  # fmt: skip
        a = self.importa(contenuto, conferma=True, abbinamenti={"EDIFICIO A": SEDE, "EDIFICIO B": SEDE})
        self.assertEqual(a["conteggi"]["nuove"], 2)
        per = {r["denominazione"]: r for r in self.righe("energia_impianti")}
        self.assertEqual((per["EDIFICIO A"]["stato"], per["EDIFICIO B"]["stato"]), ("esercizio", "esercizio"))
        # l'impianto va avanti in AURA: reimportare il file vecchio non lo riporta indietro
        self.ok(self.c.put(f"{P}/energia_impianti/{per['EDIFICIO B']['id']}", base_url=ENTE, json={"stato": "dismesso"}))
        a = self.importa(contenuto, conferma=True)
        self.assertEqual(a["conteggi"]["invariate"], 2)

    def test_solo_campi_vuoti(self):
        self.importa(file_ape(), conferma=True, abbinamenti={"1VEC": SEDE})
        i = next(r["id"] for r in self.righe("energia_ape") if r["codice_sace"] == "00001-000001-2023")
        corretti = {"professionista": "ING. CORRETTO", "descrizione": None}
        self.ok(self.c.put(f"{P}/energia_ape/{i}", base_url=ENTE, json=corretti))
        a = self.importa(file_ape("Annullato"), solo_vuoti="1")
        r = next(x for x in a["righe"] if x["esito"] == "aggiornate")
        self.assertEqual((a["conteggi"]["aggiornate"], a["conteggi"]["campi_tenuti"], r["campi"]), (1, 2, ["descrizione"]))
        self.importa(file_ape("Annullato"), conferma=True, solo_vuoti="1")
        r = next(r for r in self.righe("energia_ape") if r["id"] == i)
        self.assertEqual((r["professionista"], r["stato"], r["descrizione"]), ("ING. CORRETTO", "Valido", "Corpo A"))
        self.importa(file_ape("Annullato"), conferma=True)  # senza la casella il file prevale
        r = next(r for r in self.righe("energia_ape") if r["id"] == i)
        self.assertEqual((r["professionista"], r["stato"]), ("ING. PROVA", "Annullato"))

    # ----------------------------------------------------------------- impianti senza sede

    def _progetti(self, *righe):
        return foglio(F=[["TIPO", "CUP", "RUP", "Intervento", "luogo", "Ambito", "Potenza kWp", "POD"],
                         *(["X", None, None, nome, luogo, ambito, 50, None] for nome, luogo, ambito in righe)])  # fmt: skip

    def _sedi(self):
        return {s["codice"]: s["id"] for s in self.righe("sedi")}

    def test_impianti_senza_sede_sull_ambito(self):
        dati = self._progetti(("Casa A", "FAENZA", "RN"), ("Casa B", "Faenza", None), ("Casa C", "LUOGO IGNOTO", None),
                              ("Casa D", "ALTRO LUOGO", 6))  # fmt: skip
        a = self.importa(dati)
        self.assertEqual((a["conteggi"]["nuove"], a["conteggi"]["da_associare"], a["conteggi"]["senza_sede"]), (3, 3, 1))
        per = {m["riferimento"]: m for m in a["sedi_mancanti"]}
        self.assertEqual({k: (m["ambito"] or {}).get("numero") for k, m in per.items()},
                         {"FAENZA": 2, "Faenza": 2, "LUOGO IGNOTO": None, "ALTRO LUOGO": 6})  # fmt: skip
        self.assertTrue(all(m["ambiti_ammessi"] for m in per.values()))
        self.assertEqual(len(a["ambiti"]), 6)
        self.assertTrue(any("sede di ambito 2XXX" in x for x in a["righe"][0]["avvisi"]))
        self.assertTrue(any("colonna Ambito del file dice «RN»" in x for x in a["righe"][0]["avvisi"]))
        self.assertNotIn("2XXX", self._sedi())  # l'anteprima non crea nulla
        # conferma, con l'ambito scelto a mano dove il file non basta
        a = self.importa(dati, conferma=True, ambiti=json.dumps({"LUOGO IGNOTO": 1}))
        self.assertEqual((a["conteggi"]["nuove"], a["conteggi"]["errori"], a["conteggi"]["da_associare"]), (4, 0, 4))
        sedi = self._sedi()
        imp = {r["denominazione"]: r for r in self.righe("energia_impianti")}
        self.assertEqual([imp[f"Casa {x}"]["sede_id"] for x in "ABCD"], [sedi["2XXX"], sedi["2XXX"], sedi["1XXX"], sedi["6XXX"]])
        self.assertEqual(self.importa(dati, conferma=True)["conteggi"]["invariate"], 4)  # l'ambito scelto resta

        r = self.ok(self.c.get(f"{EN}/impianti/da_associare", base_url=ENTE))
        self.assertEqual((r["totale"], [(g["numero"], len(g["impianti"])) for g in r["ambiti"]], r["modificabile"]),
                         (4, [(1, 1), (2, 2), (6, 1)], True))  # fmt: skip
        associa = f"{EN}/impianti/associa"
        for corpo, stato in (({}, 422), ({"id": imp["Casa A"]["id"], "sede_id": sedi["2XXX"]}, 422), ({"id": 9999, "sede_id": SEDE}, 404),
                             ({"id": imp["Casa A"]["id"], "sede_id": 9999}, 404)):  # fmt: skip
            self.assertEqual(self.c.post(associa, base_url=ENTE, json=corpo).status_code, stato, corpo)
        x = self.ok(self.c.post(associa, base_url=ENTE, json={"id": imp["Casa D"]["id"], "sede_id": 50}))
        self.assertTrue(x["ricordato"])
        self.assertEqual(self.c.post(associa, base_url=ENTE, json={"id": imp["Casa D"]["id"], "sede_id": SEDE}).status_code, 409)
        self.assertEqual([c["sede_id"] for c in self.righe("energia_codici_sede") if c["riferimento"] == "ALTRO LUOGO"], [50])
        # reimportare: l'associato resta dov'è, un impianto nuovo dello stesso luogo va sulla stessa sede
        a = self.importa(self._progetti(("Casa D", "ALTRO LUOGO", 6), ("Casa E", "ALTRO LUOGO", 6)), conferma=True)
        self.assertEqual((a["conteggi"]["invariate"], a["conteggi"]["nuove"], a["conteggi"]["da_associare"]), (1, 1, 0))
        self.permessi({"energia": "mostra"})
        self.assertEqual(self.c.post(associa, base_url=ENTE, json={}).status_code, 403)

    def test_stesso_luogo_piu_sedi(self):
        """Un nome di luogo può valere per più sedi: associarne uno non sposta gli altri e non si ricorda finché discordano."""
        dati = self._progetti(("Uno", "Rimini centro", None), ("Due", "Rimini centro", None))
        self.importa(dati, conferma=True)
        imp = {r["denominazione"]: r["id"] for r in self.righe("energia_impianti")}
        for nome, sede in (("Uno", SEDE), ("Due", 50)):
            self.assertFalse(self.ok(self.c.post(f"{EN}/impianti/associa", base_url=ENTE, json={"id": imp[nome], "sede_id": sede}))["ricordato"])
        a = self.importa(dati, conferma=True)
        self.assertEqual((a["conteggi"]["invariate"], a["conteggi"]["da_associare"], a["sedi_mancanti"]), (2, 0, []))
        # anche scegliendo una sede per il luogo, gli impianti già associati restano
        self.importa(self._progetti(("Uno", "Rimini centro", None), ("Tre", "Rimini centro", None)), conferma=True,
                     abbinamenti={"Rimini centro": 100})  # fmt: skip
        self.assertEqual({r["denominazione"]: r["sede_id"] for r in self.righe("energia_impianti")}, {"Uno": SEDE, "Due": 50, "Tre": 100})

    # ----------------------------------------------------------------- interventi e diagnosi con revisioni

    def test_interventi(self):
        dati = foglio(I=[["Struttura sanitaria", "Intervento efficientamento energetico", "Anno di entrata in esercizio",
                          "Stima risparmio energetico kWh termici", "Stima risparmio energetico kWh elettrici", "Stima risparmio economico"],
                         ["OSPEDALE A", "Caldaie", 2021, 1000, 0, 80], ["OSPEDALE A", "Cogeneratore", 2022, -500, 2000, 300],
                         ["Varie sedi", "LED", 2022, 0, 100, 10]])  # fmt: skip
        a = self.importa(dati)
        self.assertEqual((a["conteggi"]["nuove"], a["conteggi"]["senza_sede"], [m["riferimento"] for m in a["sedi_mancanti"]]), (1, 2, ["OSPEDALE A"]))
        a = self.importa(dati, conferma=True, abbinamenti={"OSPEDALE A": SEDE})
        self.assertEqual((a["conteggi"]["nuove"], a["conteggi"]["errori"]), (3, 0))
        self.assertEqual(self.importa(dati, conferma=True)["conteggi"]["invariate"], 3)
        per = {r["intervento"]: r for r in self.righe("energia_interventi")}
        self.assertEqual((float(per["Cogeneratore"]["risparmio_prevalente_kwh"]), per["LED"]["sede_id"], per["LED"]["stato"]), (2000, None, "Realizzato"))
        r = self.ok(self.c.get(f"{EN}/edifici/interventi", base_url=ENTE))
        self.assertEqual((r["totale"]["termico_kwh"], r["totale"]["elettrico_kwh"], [x["anno"] for x in r["anni"]]), (500, 2100, [2021, 2022]))
        self.assertIn("Realizzati: 2", self.scheda(SEDE)["interventi"]["messaggio"])
        self.permessi({"energia": "inattivo", "energia.ape": "usa"})
        self.assertEqual(self.c.get(f"{EN}/edifici/interventi", base_url=ENTE).status_code, 403)

    def test_diagnosi_revisioni(self):
        for stato in ("Superata", "Da verificare"):
            self.crea("energia_diagnosi", sede_id=SEDE, descrizione="Sede", data_redazione="2025-08-01", stato=stato, revisione="REV01")
        r = self.ok(self.c.get(f"{EN}/edifici/copertura?tipo=diagnosi", base_url=ENTE))
        s = next(x for x in r["sedi"] if x["sede_id"] == SEDE)
        self.assertEqual((s["stato"], s["numero"]), ("in_verifica", 1))

    def test_padiglione_autonomo(self):
        """Un padiglione con energia propria: APE e diagnosi sue, che non valgono per la sede (0152)."""
        sede = next(s for s in self.ok(self.c.get(f"{P}/padiglioni", base_url=ENTE))["righe"] if s["id"] == 2)["sede_id"]
        self.ok(self.c.put(f"{P}/padiglioni/2", base_url=ENTE, json={"energia_autonoma": True, "superficie_interna_mq": "700,5"}))
        codice = next(s for s in self.ok(self.c.get(f"{P}/sedi", base_url=ENTE))["righe"] if s["id"] == sede)["codice"]
        dati = foglio(DE=[["cod", "sede", "data redazione", "RT", "professionista", "padiglione"],
                          [codice, "Padiglione", datetime(2026, 5, 1), None, "Ing. X", "001"],
                          [codice, "Altro", datetime(2026, 5, 1), None, "Ing. X", "ignoto"]])  # fmt: skip
        a = self.importa(dati, conferma=True)
        self.assertEqual((a["conteggi"]["nuove"], a["conteggi"]["errori"]), (2, 0))
        self.assertTrue(any("Padiglione «ignoto» non trovato" in x for r in a["righe"] for x in r["avvisi"]))
        r = self.ok(self.c.get(f"{EN}/edifici/copertura?tipo=diagnosi", base_url=ENTE))
        righe = {x["padiglione_id"]: x for x in r["sedi"] if x["sede_id"] == sede}
        self.assertEqual((righe[2]["stato"], righe[2]["superficie_mq"], righe[2]["numero"], righe[None]["numero"]), ("presente", 700.5, 1, 1))
        z = self.scheda(sede)["diagnosi"]
        self.assertEqual(z["colonne"][0], "Padiglione")
        self.assertIn("Padiglione 1RAV001: Diagnosi: presente", z["messaggio"])
        i = self.crea("energia_interventi", sede_id=sede, padiglione_id=2, struttura="S", intervento="LED")
        self.assertEqual(i["padiglione_id"], 2)
        self.crea("energia_interventi", 409, sede_id=50, padiglione_id=2, struttura="S", intervento="LED")

    # ----------------------------------------------------------------- scheda della sede e copertura

    def test_scheda_sede(self):
        z = self.scheda(SEDE)
        self.assertEqual((z["ape"]["stato"], z["diagnosi"]["stato"]), ("manca", "manca"))
        self.assertIn("obbligo dai 250 m²", z["ape"]["messaggio"])
        self.assertNotIn("autoproduzione", z)
        z = self.scheda(SENZA_SUPERFICIE)
        self.assertEqual(z["ape"]["stato"], "attenzione")
        self.assertIn("da verificare", z["ape"]["messaggio"])
        for s in (DISMESSA, TERRENO):
            self.assertEqual(self.scheda(s), {})
        self.assertEqual(self.c.get(f"{EN}/sedi/99999", base_url=ENTE).status_code, 404)
        self.crea("energia_ape", sede_id=SEDE, data_redazione="2025-02-01", codice_sace="X")
        o = self.crea("energia_officine", sede_id=SEDE, denominazione="Officina", codice_ditta="abe00000x")
        self.assertEqual(o["codice_ditta"], "ABE00000X")
        self.crea("energia_impianti", sede_id=SEDE, denominazione="FV 1", potenza_kw="100,5", data_esercizio="2020-01-01")
        self.crea("energia_impianti", sede_id=SEDE, denominazione="CHP", tipo="Cogenerazione", potenza_kw=50, stato="esercizio",
                  officina_id=o["id"], anno_pratica_cb=2021)  # fmt: skip
        self.crea("energia_clienti_nascosti", sede_id=SEDE, uso="Bar")
        z = self.scheda(SEDE)
        self.assertEqual((z["ape"]["stato"], z["autoproduzione"]["stato"], z["officine"]["stato"], z["clienti_nascosti"]["stato"]),
                         ("ok", "attenzione", "ok", "attenzione"))  # fmt: skip
        self.assertIn("senza officina elettrica collegata: 1 ", z["autoproduzione"]["messaggio"])
        self.assertIn("100,50", json.dumps(z["autoproduzione"]))
        self.assertIn("ABE00000X", json.dumps(z["autoproduzione"]["righe"]))
        # una sezione segue il permesso della sua scheda
        self.permessi({"energia.officine": "inattivo", "energia.ape": "mostra"})
        self.assertEqual({"officine", "ape"} & set(self.scheda(SEDE)), {"ape"})

    def test_copertura(self):
        self.crea("energia_ape", sede_id=SEDE, data_redazione="2014-01-17", stato="Valido")
        r = self.ok(self.c.get(f"{EN}/edifici/copertura", base_url=ENTE))
        per = {s["sede_id"]: s for s in r["sedi"]}
        self.assertEqual(set(per) & {1, DISMESSA, TERRENO}, set())
        self.assertEqual((per[SEDE]["obbligo"], per[SEDE]["stato"], per[SEDE]["data_scadenza"]), ("si", "scaduto", "2024-01-17"))
        self.assertEqual(per[SENZA_SUPERFICIE]["stato"], "da_verificare")
        self.assertEqual((per[50]["stato"], r["soglia_mq"], sum(r["conteggi"].values())), ("mancante", 250, len(per)))
        d = self.ok(self.c.get(f"{EN}/edifici/copertura?tipo=diagnosi", base_url=ENTE))
        self.assertEqual(d["soglia_mq"], 500)
        self.assertEqual(self.c.get(f"{EN}/edifici/copertura?tipo=x", base_url=ENTE).status_code, 422)
        self.permessi({"energia.diagnosi": "inattivo"})
        self.assertEqual(self.c.get(f"{EN}/edifici/copertura?tipo=diagnosi", base_url=ENTE).status_code, 403)
        self.assertEqual(self.c.get(f"{EN}/edifici/copertura?tipo=ape", base_url=ENTE).status_code, 200)

    # ----------------------------------------------------------------- regole

    def test_regole(self):
        i = self.crea("energia_impianti", sede_id=SEDE, denominazione="Studio FV", stato="studio", fv_tipologia="pensilina",
                      pod="it001 e00000001", pdr="123", padiglione_id=2)  # fmt: skip
        self.assertEqual((i["stato"], i["pod"], i["pdr"], i["tipo"]), ("studio", "IT001E00000001", "00000000000123", "Fotovoltaico"))
        for campi in ({"pod": "da chiedere"}, {"pdr": "abc"}, {"padiglione_id": 1}, {"anno_pratica_cb": 2020}, {"potenza_kw": -1},
                      {"tipo": "Cogenerazione", "fv_tipologia": "tetto"}):  # fmt: skip
            self.crea("energia_impianti", 409, sede_id=SEDE, denominazione="X", **campi)
        r = self.c.put(f"{P}/energia_impianti/{i['id']}", base_url=ENTE, json={"tipo": "Cogenerazione"})
        self.assertEqual(r.status_code, 409)  # resterebbe la tipologia del fotovoltaico
        self.ok(self.c.put(f"{P}/energia_impianti/{i['id']}", base_url=ENTE, json={"tipo": "Cogenerazione", "fv_tipologia": None}))
        self.crea("energia_impianti", 422, sede_id=SEDE, denominazione="X", stato="inventato")
        # APE: la scadenza predefinita segue la redazione, quella scritta a mano no
        a = self.crea("energia_ape", sede_id=SEDE, data_redazione="2020-05-01")
        self.assertEqual((a["data_scadenza"], a["stato"]), ("2030-05-01", "Valido"))
        a = self.ok(self.c.put(f"{P}/energia_ape/{a['id']}", base_url=ENTE, json={"data_redazione": "2021-05-01"}))
        self.assertEqual(a["data_scadenza"], "2031-05-01")
        self.crea("energia_ape", 409, sede_id=SEDE, data_redazione="2020-05-01", data_scadenza="2019-01-01")


if __name__ == "__main__":
    os.chdir(Path(__file__).parent)
    unittest.main()
