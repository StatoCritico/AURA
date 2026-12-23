"""Strategia antincendio via HTTP (23/12/2026) sul campione in SQLite: regole delle tabelle pi_* dalla scheda e dalla
griglia, contratti nei selettori, fabbisogno, importazione da Excel, ricalcolo dell'attività dalle pratiche. Dati inventati.

    cd api/tests && python test_strategia_antincendio_api.py
"""

from __future__ import annotations

import asyncio
import io
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

import openpyxl  # noqa: E402
from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from common.config import Settings  # noqa: E402
from common.models import GruppoVoce  # noqa: E402
from common.tests.test_strategia_antincendio import LEGGE  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402
from test_prevenzione_incendi_api import aggiungi_dati  # noqa: E402

P = "/api/v1/patrimonio"
PI = "/api/v1/prevenzione-incendi"
OSP = {"tipologia": "Oltre 25 posti letto", "stato": "Non allineata", "percorso": "Per punti", "step_raggiunto": 1}


class StrategiaApi(unittest.TestCase):
    def setUp(self):
        from main import create_app

        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.url = f"sqlite+aiosqlite:///{self.cartella.name}/prova.db"
        prepara_db(self.url)
        aggiungi_dati(self.url)

        async def dati():
            from aiuti_gruppi import abilita_tecnici

            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                for n, r in enumerate(LEGGE):
                    await c.execute(text(
                        "INSERT INTO pi_scadenze_legge (tipologia, percorso, step, requisito, percentuale, scadenza, da_verificare, uuid, "
                        "valido_dal, origine, creato_il) VALUES (:tipologia, :percorso, :step, :requisito, :percentuale, :scadenza, "
                        ":da_verificare, :u, '2026-01-01', 'import', '2026-01-01 00:00:00')"),
                        {**r, "scadenza": r["scadenza"].isoformat(), "u": f"s{n}"})  # fmt: skip
            async with AsyncSession(motore) as db:
                await abilita_tecnici(db, ("prevenzione_incendi",))
            await motore.dispose()

        asyncio.run(dati())
        env = mock.patch.dict(os.environ, {"AURA_CATASTO_DIR": str(Path(self.cartella.name) / "catasto")})
        env.start()
        self.addCleanup(env.stop)
        self.app = create_app(Settings(
            _env_file=None, database_url=self.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=self.cartella.name, upload_max_mb=5))  # fmt: skip
        self.c = self.app.test_client()
        self._ok(self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD}))
        self.sedi = {r["codice"]: r["id"] for r in self._get(P + "/sedi")["righe"]}

    def _ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json(silent=True)

    def _get(self, percorso, stato=200, **q):
        return self._ok(self.c.get(percorso, base_url=ENTE, query_string=q), stato)

    def _crea(self, tabella, codice_http=201, /, **campi):
        return self._ok(self.c.post(f"{P}/{tabella}", base_url=ENTE, json=campi), codice_http)

    def _cambia(self, tabella, id_, codice_http=200, /, **campi):
        return self._ok(self.c.put(f"{P}/{tabella}/{id_}", base_url=ENTE, json=campi), codice_http)

    def _elimina(self, tabella, id_, stato=204):
        return self._ok(self.c.delete(f"{P}/{tabella}/{id_}", base_url=ENTE), stato)

    def _blocco(self, tabella, stato=200, **corpo):
        return self._ok(self.c.post(f"{P}/{tabella}/blocco", base_url=ENTE, json=corpo), stato)

    def _sql(self, sql):
        async def leggi():
            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                r = await c.execute(text(sql))
                righe = r.all() if r.returns_rows else []
            await motore.dispose()
            return righe

        return asyncio.run(leggi())

    # ------------------------------------------------------------------ regole

    def test_regole_delle_strutture_e_dei_lotti(self):
        rav, rau = self.sedi["1RAV"], self.sedi["1RAU"]
        pad = self._sql(f"SELECT id FROM padiglioni WHERE sede_id = {rav} ORDER BY id LIMIT 1")[0][0]
        a = self._crea("pi_strutture", sede_id=rav, denominazione="Ospedale Nord", **OSP)
        # nello stesso edificio ci può stare un'altra struttura, non la stessa
        self._crea("pi_strutture", sede_id=rav, denominazione="Consultorio", **OSP)
        r = self._crea("pi_strutture", 409, sede_id=rav, denominazione=" ospedale  NORD", **OSP)
        self.assertIn("C'è già la struttura", r["detail"])
        self._crea("pi_strutture", sede_id=rav, padiglione_id=pad, denominazione="Ospedale Nord", **OSP)
        self.assertIn("altra sede", self._crea("pi_strutture", 409, sede_id=rau, padiglione_id=pad, denominazione="X", **OSP)["detail"])
        b = self._crea("pi_strutture", sede_id=rau, denominazione="Ospedale Nord", **OSP)
        self._cambia("pi_strutture", a["id"], posti_letto=40)
        self._cambia("pi_strutture", a["id"], 409, posti_letto=-1)
        self._cambia("pi_strutture", a["id"], 409, percentuale=101)
        self._cambia("pi_strutture", a["id"], 409, sede_id=rau)
        # anche dalla griglia, e niente resta salvato a metà
        self._blocco("pi_strutture", 409, modifiche=[{"id": a["id"], "campi": {"posti_letto": 99}}],
                     nuove=[{"sede_id": rav, "denominazione": "Consultorio", **OSP}])  # fmt: skip
        self.assertEqual(self._get(f"{P}/pi_strutture/{a['id']}")["riga"]["posti_letto"], 40)
        # eliminata e riscritta nello stesso salvataggio
        self._blocco("pi_strutture", elimina=[b["id"]], nuove=[{"sede_id": rau, "denominazione": "Ospedale Nord", **OSP}])

        la = self._crea("pi_lotti", struttura_id=a["id"], nome="Lotto 1", adeguato=True, padiglione_id=pad)  # senza data: ammesso
        self._crea("pi_lotti", 409, struttura_id=a["id"], nome="Lotto 2", superficie_mq=-5)
        cons = self._get(f"{P}/pi_strutture", q="Consultorio")["righe"][0]["id"]
        self._crea("pi_interventi", 409, struttura_id=cons, lotto_id=la["id"], descrizione="Porte")
        self._crea("pi_interventi", struttura_id=a["id"], lotto_id=la["id"], descrizione="Porte")
        self._cambia("pi_lotti", la["id"], 409, struttura_id=cons)
        # SGSA: una riga per sede e nome
        self._crea("pi_sgsa", sede_id=rav, struttura_id=a["id"], denominazione="Ospedale Nord")
        self._crea("pi_sgsa", sede_id=rav, denominazione="Consultorio")
        self._crea("pi_sgsa", 409, sede_id=rav, denominazione="CONSULTORIO")
        self._crea("pi_sgsa", 409, sede_id=rau, struttura_id=a["id"], denominazione="Altro")
        self._crea("pi_gruppo", 409, nome="Ing. Maria Rossi", dal="2026-02-01", al="2026-01-01")

    def test_edizione_firmata(self):
        e = self._crea("pi_edizioni", anno=2026, revisione="00")
        self._crea("pi_edizioni", 409, anno=2026, revisione=" 00")
        self._crea("pi_edizioni", anno=2026, revisione="01")
        t = self._crea("pi_testi", edizione_id=e["id"], codice="A1", titolo="Premessa")
        self._cambia("pi_edizioni", e["id"], 409, stato="Firmata", data_firma="2026-12-23")  # solo con «Firma»
        self._sql("UPDATE pi_edizioni SET stato = 'Firmata', data_firma = '2026-12-23' WHERE id = " + str(e["id"]))
        self._cambia("pi_edizioni", e["id"], documento="strategia/2026.pdf", note="protocollata")
        self._cambia("pi_edizioni", e["id"], 409, titolo="Altro")
        self._cambia("pi_edizioni", e["id"], 409, stato="Bozza", titolo="Altro")
        self._cambia("pi_testi", t["id"], 409, testo="Nuovo")
        self._crea("pi_testi", 409, edizione_id=e["id"], codice="A2", titolo="Ambito")
        self._elimina("pi_testi", t["id"], 409)
        self._elimina("pi_edizioni", e["id"], 409)
        self._blocco("pi_testi", 409, modifiche=[{"id": t["id"], "campi": {"testo": "Nuovo"}}])
        self._cambia("pi_edizioni", e["id"], 409, stato="Bozza")  # solo con «Riapri»

    # ------------------------------------------------------------------ contratti nei selettori

    def test_contratti_nei_selettori(self):
        voci = self._get(P + "/contratti/voci")["voci"]
        self.assertTrue(voci)
        k = voci[0]
        s = self._crea("pi_strutture", sede_id=self.sedi["1RAV"], denominazione="Ospedale Nord", **OSP)
        i = self._crea("pi_interventi", struttura_id=s["id"], descrizione="Porte REI", contratto_id=k["id"])
        self.assertEqual(self._get(P + "/pi_interventi")["etichette"]["contratto_id"], {str(k["id"]): k["etichetta"]})
        self.assertEqual(self._get(f"{P}/pi_interventi/{i['id']}")["etichette"]["contratto_id"], {str(k["id"]): k["etichetta"]})
        self._cambia("pi_interventi", i["id"], 422, contratto_id=999999)
        # Patrimonio non diventa una seconda strada per i contratti
        self.assertEqual(self.c.get(P + "/contratti", base_url=ENTE).status_code, 404)
        self.assertEqual(self.c.get(f"{P}/contratti/{k['id']}", base_url=ENTE).status_code, 404)
        # esportata e reimportata
        foglio = self.c.get(P + "/pi_interventi/esporta", base_url=ENTE, query_string={"formato": "xlsx"}).data
        r = self._ok(self.c.post(P + "/pi_interventi/importa", base_url=ENTE, data={"file": (io.BytesIO(foglio), "a.xlsx")}))
        self.assertEqual((r["invariate"], r["conteggi"]["errori"]), (1, 0))

    # ------------------------------------------------------------------ attività soggette

    def test_pratiche_ricalcolo_e_senza_scadenza(self):
        rav = self.sedi["1RAV"]
        att = {r["codice"]: r["id"] for r in self._get(P + "/pi_attivita")["righe"]}
        # dalla griglia: numero e rinnovo calcolati come dalla scheda
        n = self._blocco("sedi_attivita_pi", nuove=[{"sede_id": rav, "attivita_id": att["74.1.A"], "descrizione": "Caldaia"}])["create"][0]
        self._blocco("sedi_attivita_pi", 409, nuove=[{"sede_id": rav, "attivita_id": att["74.1.A"], "descrizione": " caldaia"}])
        s = self._get(PI + "/scadenze", entro=0)
        self.assertEqual((s["scadenze"], [(x["id"], x["codice"], x["prossimo_rinnovo"]) for x in s["senza_scadenza"]]), ([], [(n, "74.1.A", None)]))
        etichetta = "1RAV – att. 74 – Caldaia"
        self.assertEqual(self._get(P + "/sedi_attivita_pi/voci")["voci"], [{"id": n, "etichetta": etichetta}])

        def pratica(tipo, data, stato=201, **k):
            return self._crea("pi_pratiche", stato, sede_attivita_id=n, tipo=tipo, data=data, **k)

        def adesso():
            r = self._get(f"{P}/sedi_attivita_pi/{n}")["riga"]
            return (r["tipo_permesso"], r["data_scia"], r["data_rinnovo"], r["prossimo_rinnovo"], r["riferimenti"], r["stato"])

        pratica("DIA", "2015-03-01", riferimenti="prot. 1")
        scia = pratica("SCIA", "2020-03-01", riferimenti="prot. 2")
        rin = pratica("Rinnovo periodico", "2025-03-01", riferimenti="prot. 3")
        self.assertEqual(self._get(P + "/pi_pratiche")["etichette"]["sede_attivita_id"], {str(n): etichetta})
        self.assertEqual(adesso(), ("SCIA", "2020-03-01", "2025-03-01", "2030-03-01", "prot. 3", "attiva"))
        self.assertEqual(self._get(PI + "/scadenze")["senza_scadenza"], [])
        self._cambia("pi_pratiche", rin["id"], data="2024-04-01")  # data corretta all'indietro
        self.assertEqual(adesso()[2:4], ("2024-04-01", "2029-04-01"))
        self._elimina("pi_pratiche", rin["id"])
        self.assertEqual(adesso(), ("SCIA", "2020-03-01", None, "2025-03-01", "prot. 2", "attiva"))
        self._blocco("pi_pratiche", elimina=[scia["id"]])  # dalla griglia
        self.assertEqual(adesso(), ("DIA", "2015-03-01", None, "2020-03-01", "prot. 1", "attiva"))
        fine = pratica("Cessazione", "2026-01-01")
        self.assertEqual(adesso()[5], "cessata")
        self._elimina("pi_pratiche", fine["id"])
        self.assertEqual(adesso()[5], "attiva")
        # una correzione che non tocca le date lascia il rinnovo scritto a mano
        self._cambia("sedi_attivita_pi", n, prossimo_rinnovo="2027-07-07")
        dia = self._get(P + "/pi_pratiche")["righe"][0]
        self._cambia("pi_pratiche", dia["id"], riferimenti="prot. 1 bis")
        self.assertEqual(adesso()[3:5], ("2027-07-07", "prot. 1 bis"))

    # ------------------------------------------------------------------ fabbisogno

    def test_fabbisogno(self):
        s = self._crea("pi_strutture", sede_id=self.sedi["1RAV"], denominazione="Ospedale Nord", **{**OSP, "percorso": "Progetto ante 2015"})
        self._crea("pi_interventi", struttura_id=s["id"], descrizione="Tutto", importo="1.000,50")
        self._crea("pi_interventi", struttura_id=s["id"], descrizione="Da stimare")
        self._crea("pi_stime", anno=2026, voce="Quarto step", tipologia="Ospedali", step=4, importo=2000)
        r = self._get(PI + "/fabbisogno")
        self.assertEqual((r["totali"]["ospedali"], r["totali"]["senza_importo"]), (1000.5, 1))
        self.assertEqual([(x["scadenza"], x["totale"]) for x in r["per_scadenza"]], [("2029-04-24", 1000.5)])
        self.assertEqual(r["stime"][0]["differenza"], -999.5)
        self.assertEqual(r["per_ambito"][0]["numero"], 1)

    # ------------------------------------------------------------------ importazione

    def _cartella(self, **fogli) -> bytes:
        """Il modello scaricato, compilato: {foglio: [{titolo: valore}]}."""
        libro = openpyxl.load_workbook(io.BytesIO(self.c.get(PI + "/strategia/modello.xlsx", base_url=ENTE).data))
        for nome, righe in fogli.items():
            ws = libro[nome.replace("_", " ")]
            dove = {c.value.replace(" *", ""): c.column for c in ws[1]}
            for n, r in enumerate(righe, start=2):
                for titolo, v in r.items():
                    ws.cell(n, dove[titolo], v)
        out = io.BytesIO()
        libro.save(out)
        return out.getvalue()

    def _importa(self, contenuto, conferma=False, stato=200):
        return self._ok(self.c.post(PI + "/strategia/importa", base_url=ENTE, data={
            "file": (io.BytesIO(contenuto), "strategia.xlsx"), "conferma": "1" if conferma else "0"}), stato)  # fmt: skip

    def test_importazione(self):
        contratto = self._sql("SELECT codice FROM contratti WHERE codice IS NOT NULL ORDER BY id LIMIT 1")[0][0]

        def st(sede, nome, **k):
            return {"Sede": sede, "Nome nel documento": nome, "Tipologia": "Oltre 25 posti letto", "Stato": "Allineata", **k}

        def lav(struttura, testo, **k):
            return {"Struttura": struttura, "Intervento": testo, **k}

        dati = {
            "Strutture": [
                st("1RAV", "Ospedale Nord", **{"Superficie m²": 1000, "Superficie adeguata %": 0.4, "Note": "da file"}),
                st("1RAV", "Consultorio", Padiglione=1), st(None, "Ospedale Sud"), st("9ZZZ", "Casa della salute"),
                st("1RAU", "Ospedale Ovest", Stato="Boh"), st("1rav", "OSPEDALE NORD"), st("1RAU", "Omonima"), st("2FBR", "Omonima"),
            ],
            "Lotti": [{"Struttura": "ospedale nord", "Lotto o blocco": "A", "Superficie m²": 300, "Adeguato": "sì"},
                      {"Struttura": "Ospedale Sud", "Lotto o blocco": "B"}],
            "Finanziamenti": [{"Finanziamento": "Fondo prova", "Codice": "F1", "Importo €": 5000}],
            "Interventi": [
                lav("Ospedale Nord", "Porte REI", **{"Lotto": "A", "Per lo step": 3, "Importo stimato €": 1500.5, "Finanziamento": "F1", "Contratto": contratto}),
                lav("Ospedale Nord", "Porte REI", **{"Per lo step": 4}), lav("Ospedale Sud", "Impianto"), lav("Ospedale Ovest", "Scale"),
                lav("Omonima", "Porte"), lav("Omonima", "Porte", Sede="1RAU"), lav("Mai vista", "Porte"),
            ],
            "SGSA": [{"Sede": "1RAV", "Struttura": "Ospedale Nord", "Nome nel documento": "Ospedale Nord", "Ospedale": "sì", "Addetti squadra (SQA)": 5}],
            "Addetti": [{"Data": date(2026, 1, 1), "Addetti designati": 120}],
            "Piani_emergenza": [{"Sede": "1RAV", "Revisione": "2", "Data": date(2025, 5, 5)}],
            "Edizioni": [{"Anno": 2026, "Revisione": "00"}],
            "Testi": [{"Edizione": "2026 – 00", "Codice": "A1", "Titolo": "Premessa"}, {"Edizione": 2026, "Codice": "A2", "Titolo": "Ambito"},
                      {"Edizione": 2030, "Codice": "A1", "Titolo": "X"}],
            "Attività": [
                {"Sede": "1RAV", "Attività soggetta": "74.1.A", "Descrizione": "Caldaia", "Tipo di permesso": "SCIA", "Data SCIA / permesso": date(2022, 5, 1)},
                {"Sede": "1RAV", "Attività soggetta": "74.1.A", "Descrizione": "Seconda caldaia"},
                {"Sede": "1RAV", "Attività soggetta": "68.3.B", "Prossimo rinnovo": "31/12/2027"}, {"Sede": "1RAV", "Attività soggetta": "99.9.C"},
            ],
        }  # fmt: skip
        file = self._cartella(**dati)
        r = self._importa(file)
        motivi = {(x["foglio"], x["riga"]): x.get("motivo") for x in r["righe"] if x.get("motivo")}
        self.assertFalse(r["applicata"])
        self.assertEqual(self._sql("SELECT COUNT(*) FROM pi_strutture")[0][0], 0)  # l'anteprima non scrive
        self.assertEqual({(x["foglio"], x["riga"], x["codice"]) for x in r["sedi_da_indicare"]}, {("Strutture", 4, None), ("Strutture", 5, "9ZZZ")})
        self.assertEqual(r["sedi_non_trovate"], ["9ZZZ"])
        self.assertEqual(set(motivi), {("Strutture", n) for n in (4, 5, 6, 7)} | {("Lotti", 3)} | {("Interventi", n) for n in (4, 5, 6, 8)}
                         | {("Testi", 4), ("Attività", 5)})  # fmt: skip
        # chi dipende da una struttura scartata ha lo stesso motivo
        for dipende, da in ((("Lotti", 3), ("Strutture", 4)), (("Interventi", 4), ("Strutture", 4)), (("Interventi", 5), ("Strutture", 6))):
            self.assertTrue(motivi[dipende].startswith(motivi[da]), motivi[dipende])
        self.assertIn("ripetuta", motivi[("Strutture", 7)])
        self.assertIn("indica la sede", motivi[("Interventi", 6)])
        self.assertIn("percentuale", next(x for x in r["righe"] if x["foglio"] == "Strutture" and x["riga"] == 2)["avvisi"][0])
        self.assertEqual((r["fogli_ignorati"], r["colonne_ignorate"]), ([], []))

        salvato = self._importa(file, conferma=True)
        self.assertTrue(salvato["applicata"])
        self.assertEqual(salvato["conteggi"], r["conteggi"])
        i = self._get(P + "/pi_interventi")
        self.assertEqual(len(i["righe"]), 3)
        primo = next(x for x in i["righe"] if x["importo"])
        self.assertEqual((primo["importo"], primo["stato"], primo["origine"]), (1500.5, "Da programmare", "import"))
        self.assertTrue(primo["lotto_id"] and primo["finanziamento_id"] and primo["contratto_id"])
        a = {x["numero"]: x for x in self._get(P + "/sedi_attivita_pi")["righe"] if x["prossimo_rinnovo"]}
        self.assertEqual((a[74]["prossimo_rinnovo"], a[68]["prossimo_rinnovo"]), ("2027-05-01", "2027-12-31"))

        # reimportare non duplica
        ancora = self._importa(file, conferma=True)["conteggi"]
        self.assertEqual((ancora["nuove"], ancora["aggiornate"], ancora["invariate"]), (0, 0, r["conteggi"]["nuove"]))
        # una cella vuota non cancella, una piena aggiorna
        r = self._importa(self._cartella(Strutture=[st("1RAV", "Ospedale nord", Stato="Lavori in corso")]), conferma=True)
        self.assertEqual(r["conteggi"]["aggiornate"], 1)
        s = next(x for x in self._get(P + "/pi_strutture")["righe"] if x["denominazione"] == "Ospedale nord")
        self.assertEqual((s["stato"], s["note"], s["superficie_mq"]), ("Lavori in corso", "da file", 1000))

    def test_importa_edizione_firmata(self):
        """Documento già firmato fuori da AURA: solo l'amministratore, con data e file; la copia comprende i testi importati."""
        ed = {"Anno": 2025, "Revisione": "00", "Stato": "Firmata", "Firmata il": date(2025, 12, 22)}
        testi = [{"Edizione": "2025 – 00", "Codice": "A1", "Titolo": "Premessa", "Testo": "Anno {{anno}}"}]
        file = self._cartella(Edizioni=[{**ed, "File firmato": "strategia/2025.pdf"}], Testi=testi)
        self.assertIn("amministratore", self._importa(file)["righe"][0]["motivo"])
        with mock.patch("common.models.User.ha_ruolo", lambda *_: True):
            self.assertIn("File firmato", self._importa(self._cartella(Edizioni=[ed]))["righe"][0]["motivo"])
            self.assertEqual(self._importa(file, conferma=True)["conteggi"]["nuove"], 2)
            self.assertEqual(self._importa(file, conferma=True)["conteggi"]["invariate"], 2)
        e = self._get(PI + "/strategia/edizioni")["edizioni"][0]
        self.assertEqual((e["stato"], e["congelata"], e["data_firma"]), ("Firmata", True, "2025-12-22"))
        blocchi = self._get(f"{PI}/strategia/edizioni/{e['id']}/anteprima")["blocchi"]
        self.assertIn("Anno 2025", [b.get("testo") for b in blocchi])

    def test_importazione_errori_e_permessi(self):
        self._importa(b"non e un foglio", stato=422)
        self._importa(self._cartella(), stato=422)
        libro = openpyxl.Workbook()
        libro.active.title = "Strutture"
        libro.active.append(["Colonna", "Altra"])
        libro.active.append([1, 2])
        out = io.BytesIO()
        libro.save(out)
        self.assertIn("mancano i titoli", self._importa(out.getvalue(), stato=422)["detail"])
        dati = {"Addetti": [{"Data": date(2026, 1, 1), "Addetti designati": 3}], "Gruppo": [{"Nome e cognome": "Ing. Maria Rossi"}]}

        async def solo_mostra(voce):
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                for gv in (await db.scalars(select(GruppoVoce).where(GruppoVoce.voce == voce))).all():
                    gv.permesso = "mostra"
                await db.commit()
            await motore.dispose()

        asyncio.run(solo_mostra("prevenzione_incendi.riferimenti"))
        r = self._importa(self._cartella(**dati), stato=403)
        self.assertEqual(r["detail"], "Non hai il permesso di modificare: Gruppo")
        dati.pop("Gruppo")
        self.assertEqual(self._importa(self._cartella(**dati), conferma=True)["conteggi"]["nuove"], 1)


if __name__ == "__main__":
    unittest.main()
