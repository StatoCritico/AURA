"""Area contratti via HTTP: tabelle di riferimento, operatori (ricerca, autocompletamento,
importazione ed esportazione CSV), contratti con i filtri, codice degli appalti assegnato alla
nascita, contratti applicativi, ordini di lavoro, ruoli (anche mappati da un incarico), dati per
Crea atto; dati separati per ente.
    cd api/tests && python test_contratti_api.py
"""

from __future__ import annotations

import asyncio
import io
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import delete  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common.config import Settings  # noqa: E402
from common.contratti.modelli import (  # noqa: E402
    CategoriaContratto,
    ClassificazioneIntervento,
    CodiceAppalti,
    Contratto,
    ContrattoRuolo,
    OperatoreEconomico,
    OrdineLavoro,
    TipoContratto,
    TipoRuolo,
)
from common.models import Base, Ente, EnteDominio, Ruolo, User  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://aura.example.it"
ALTRO = "http://altro.example.it"
P = "/api/v1/contratti"


class ContrattiApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore) as db:
                for codice, dominio in (("ausl", "aura.example.it"), ("altro", "altro.example.it")):
                    ente = Ente(codice=codice, nome=codice, dati_json={}, moduli_json=[])
                    db.add(ente)
                    await db.flush()
                    db.add(EnteDominio(dominio=dominio, ente_id=ente.id))
                    db.add(User(ente_id=ente.id, username="tecnico", origine="LOCALE",
                                password_hash=pw.calcola(PASSWORD), ruoli=[Ruolo.REDATTORE]))  # fmt: skip
                db.add_all([
                    TipoContratto(id=1, codice="AFF_DIRETTO", nome="Affidamento diretto", macro="affidamento", ordine=1),
                    TipoContratto(id=2, codice="AQ", nome="Accordo quadro", macro="accordo_quadro", ordine=2),
                    TipoContratto(id=3, codice="APPLICATIVO", nome="Contratto applicativo", macro="contratto_applicativo", ordine=3),
                    TipoContratto(id=4, codice="INC_ENERGY", nome="Incarico Energy", macro="incarico_professionale", ordine=4),
                    CodiceAppalti(id=1, ccnn="CC01", denominazione="D.Lgs. 50/2016",
                                  vigenza_inizio=date(2016, 4, 19), vigenza_fine=date(2019, 4, 18)),
                    CodiceAppalti(id=5, ccnn="CC05", denominazione="D.Lgs. 36/2023",
                                  vigenza_inizio=date(2023, 7, 1), vigenza_fine=date(2024, 12, 30)),
                    CodiceAppalti(id=6, ccnn="CC06", denominazione="Correttivo",
                                  vigenza_inizio=date(2024, 12, 31)),
                    TipoRuolo(id=1, codice="RUP", nome="RUP"),
                    TipoRuolo(id=2, codice="CSE", nome="Coordinatore sicurezza esecuzione"),
                    CategoriaContratto(id=1, codice="LAVORI", nome="Lavori"),
                    CategoriaContratto(id=2, codice="SERVIZI", nome="Servizi"),
                    ClassificazioneIntervento(id=1, codice="MS", nome="Manutenzione straordinaria"),
                ])  # fmt: skip
                await db.commit()
            async with AsyncSession(motore) as db:
                from aiuti_gruppi import abilita_tecnici

                await abilita_tecnici(db, ('contratti',))
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False,
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name,
        )  # fmt: skip
        cls.app = create_app(settings)

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    def setUp(self):
        async def svuota():
            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                for modello in (ContrattoRuolo, OrdineLavoro, Contratto, OperatoreEconomico):
                    await c.execute(delete(modello))
            await motore.dispose()

        asyncio.run(svuota())
        self.c = self._client()

    def _client(self, base=ENTE):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=base, json={"username": "tecnico", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def _operatore(self, nome="Edil Romagna srl", piva="01234567890", **altro):
        return self._ok(self.c.post(f"{P}/operatori", base_url=ENTE,
                                    json={"ragione_sociale": nome, "partita_iva": piva, **altro}), 201)  # fmt: skip

    def _contratto(self, **dati):
        corpo = {"tipo_id": 1, "oggetto": "Manutenzione impianti", **dati}
        return self._ok(self.c.post(f"{P}/contratti", base_url=ENTE, json=corpo), 201)

    # --- test ---------------------------------------------------------------------------

    def test_serve_autenticazione(self):
        r = self.app.test_client().get(f"{P}/riferimenti", base_url=ENTE)
        self.assertEqual(r.status_code, 401)

    def test_riferimenti_e_tabelle(self):
        rif = self._ok(self.c.get(f"{P}/riferimenti", base_url=ENTE))
        self.assertEqual([t["codice"] for t in rif["tipi"]], ["AFF_DIRETTO", "AQ", "APPLICATIVO", "INC_ENERGY"])
        self.assertEqual([c["ccnn"] for c in rif["codici"]], ["CC01", "CC05", "CC06"])
        self.assertIn("incarico_professionale", rif["famiglie"])

        nuova = self._ok(self.c.post(f"{P}/tabelle/categorie", base_url=ENTE,
                                     json={"codice": "CONC", "nome": "Concessioni"}), 201)  # fmt: skip
        self._ok(self.c.post(f"{P}/tabelle/categorie", base_url=ENTE, json={"codice": "CONC", "nome": "Doppia"}), 409)
        self._ok(self.c.post(f"{P}/tabelle/tipi", base_url=ENTE, json={"nome": "Senza famiglia"}), 422)
        self._ok(self.c.post(f"{P}/tabelle/tipi", base_url=ENTE, json={"nome": "X", "macro": "boh"}), 422)
        modificata = self._ok(self.c.put(f"{P}/tabelle/categorie/{nuova['id']}", base_url=ENTE, json={"attivo": False}))
        self.assertFalse(modificata["attivo"])
        self._ok(self.c.delete(f"{P}/tabelle/categorie/{nuova['id']}", base_url=ENTE), 204)
        self._ok(self.c.get(f"{P}/tabelle/inesistente", base_url=ENTE), 404)

        codice = self._ok(self.c.post(f"{P}/tabelle/codici", base_url=ENTE, json={
            "ccnn": "CC07", "denominazione": "Prova", "vigenza_inizio": "2030-01-01"}), 201)  # fmt: skip
        self.assertEqual(codice["vigenza_inizio"], "2030-01-01")
        self._ok(self.c.delete(f"{P}/tabelle/codici/{codice['id']}", base_url=ENTE), 204)

        # una voce in uso non si cancella
        self._contratto(categoria_id=2)
        self._ok(self.c.delete(f"{P}/tabelle/categorie/2", base_url=ENTE), 409)

    def test_operatori_ricerca_e_autocompletamento(self):
        self._operatore("Edil Romagna srl", "01234567890", comune="Forlì")
        self._operatore("Romagna Impianti spa", "09876543210", comune="Rimini")
        self._operatore("Studio Bianchi", None, codice_fiscale="bncmra80a01h199z")
        # partita IVA doppia
        self._ok(self.c.post(f"{P}/operatori", base_url=ENTE,
                             json={"ragione_sociale": "Copia", "partita_iva": "IT 01234567890"}), 409)  # fmt: skip
        self._ok(self.c.post(f"{P}/operatori", base_url=ENTE, json={"ragione_sociale": "X", "partita_iva": "123"}), 422)
        self._ok(self.c.post(f"{P}/operatori", base_url=ENTE, json={"partita_iva": "11111111111"}), 422)

        elenco = self._ok(self.c.get(f"{P}/operatori", base_url=ENTE, query_string={"q": "romagna"}))
        self.assertEqual(elenco["totale"], 2)
        sugg = self._ok(self.c.get(f"{P}/operatori/autocompleta", base_url=ENTE, query_string={"q": "romagna"}))
        # prima chi inizia con il testo
        self.assertEqual([o["ragione_sociale"] for o in sugg["operatori"]], ["Romagna Impianti spa", "Edil Romagna srl"])
        sugg = self._ok(self.c.get(f"{P}/operatori/autocompleta", base_url=ENTE, query_string={"q": "BNCMRA"}))
        self.assertEqual(sugg["operatori"][0]["codice_fiscale"], "BNCMRA80A01H199Z")
        self.assertEqual(self._ok(self.c.get(f"{P}/operatori/autocompleta", base_url=ENTE))["operatori"], [])

        # l'altro ente non li vede
        altro = self._client(ALTRO)
        self.assertEqual(self._ok(altro.get(f"{P}/operatori", base_url=ALTRO))["totale"], 0)

    def test_operatori_csv(self):
        # tabella vuota: il modello con le sole intestazioni
        r = self.c.get(f"{P}/operatori/csv", base_url=ENTE)
        self.assertEqual(r.status_code, 200)
        self.assertIn("modello_operatori.csv", r.headers["Content-Disposition"])
        testo = r.get_data().decode("utf-8-sig")
        self.assertEqual(testo.strip().split(";")[:3], ["ragione_sociale", "codice_fiscale", "partita_iva"])

        csv = ("Ragione sociale;P.IVA;Codice fiscale;Città;PEC\n"
               "Edil Romagna srl;IT01234567890;;Forlì;edil@pec.it\n"
               ";;;;\n"
               "Senza piva valida;123;;;\n"
               "Studio Rossi;;RSSMRA80A01H199Z;Cesena;\n"
               ";09999999999;;;\n").encode("cp1252")  # fmt: skip
        esito = self._ok(self.c.post(f"{P}/operatori/importa", base_url=ENTE,
                                     data={"file": (io.BytesIO(csv), "operatori.csv")}, content_type="multipart/form-data"))  # fmt: skip
        self.assertEqual((esito["creati"], esito["aggiornati"]), (2, 0))
        self.assertEqual([s["riga"] for s in esito["scartati"]], [4, 6])

        # reimportazione: aggiorna senza duplicare (riconosciuto dalla partita IVA)
        csv2 = "ragione_sociale,partita_iva,telefono\nEdil Romagna S.r.l.,01234567890,0543 1\n".encode()
        esito = self._ok(self.c.post(f"{P}/operatori/importa", base_url=ENTE,
                                     data={"file": (io.BytesIO(csv2), "op.csv")}, content_type="multipart/form-data"))  # fmt: skip
        self.assertEqual((esito["creati"], esito["aggiornati"]), (0, 1))
        elenco = self._ok(self.c.get(f"{P}/operatori", base_url=ENTE))["operatori"]
        edil = next(o for o in elenco if o["partita_iva"] == "01234567890")
        self.assertEqual((edil["ragione_sociale"], edil["comune"], edil["telefono"]), ("Edil Romagna S.r.l.", "Forlì", "0543 1"))

        r = self.c.get(f"{P}/operatori/csv", base_url=ENTE)
        self.assertIn('filename="operatori.csv"', r.headers["Content-Disposition"])
        righe = r.get_data().decode("utf-8-sig").strip().splitlines()
        self.assertEqual(len(righe), 3)
        # il modello si scarica anche con la tabella piena
        r = self.c.get(f"{P}/operatori/csv", base_url=ENTE, query_string={"modello": "1"})
        self.assertEqual(len(r.get_data().decode("utf-8-sig").strip().splitlines()), 1)

        r = self.c.post(f"{P}/operatori/importa", base_url=ENTE,
                        data={"file": (io.BytesIO(b"x"), "op.pdf")}, content_type="multipart/form-data")  # fmt: skip
        self.assertEqual(r.status_code, 415)

    def test_contratti_filtri_e_codice_alla_nascita(self):
        op = self._operatore()
        a = self._contratto(data_nascita="2024-03-10", categoria_id=1, classificazione_id=1,
                            operatore_id=op["id"], cig="A0123", importo_aggiudicato="1234.50")  # fmt: skip
        self.assertEqual((a["anno"], a["ccnn"], a["macro"]), (2024, "CC05", "affidamento"))
        self.assertEqual(a["importo_aggiudicato"], 1234.5)
        self.assertEqual(a["schede"], ["ordini_lavoro", "ruoli"])
        b = self._contratto(data_nascita="2025-02-01", categoria_id=2)
        self.assertEqual(b["ccnn"], "CC06")
        c = self._contratto(tipo_id=4, anno=2025, oggetto="Diagnosi energetica")
        self.assertIsNone(c["ccnn"])  # senza data di nascita: nessun codice
        # il codice resta quello della nascita anche se la data cambia
        a2 = self._ok(self.c.put(f"{P}/contratti/{a['id']}", base_url=ENTE, json={"data_nascita": "2025-06-01"}))
        self.assertEqual(a2["ccnn"], "CC05")
        a2 = self._ok(self.c.put(f"{P}/contratti/{a['id']}", base_url=ENTE, json={"codice_id": 6}))
        self.assertEqual(a2["ccnn"], "CC06")

        def ids(**filtri):
            dati = self._ok(self.c.get(f"{P}/contratti", base_url=ENTE, query_string=filtri))
            return {x["id"] for x in dati["contratti"]}

        self.assertEqual(ids(anno=2024), {a["id"]})
        self.assertEqual(ids(anno=2025), {b["id"], c["id"]})
        self.assertEqual(ids(categoria_id=2), {b["id"]})
        self.assertEqual(ids(classificazione_id=1), {a["id"]})
        self.assertEqual(ids(operatore_id=op["id"]), {a["id"]})
        self.assertEqual(ids(macro="incarico_professionale"), {c["id"]})
        self.assertEqual(ids(macro="affidamento", categoria_id=1), {a["id"]})
        self.assertEqual(ids(q="a0123"), {a["id"]})
        self._ok(self.c.get(f"{P}/contratti", base_url=ENTE, query_string={"macro": "boh"}), 422)
        self._ok(self.c.get(f"{P}/contratti", base_url=ENTE, query_string={"anno": "x"}), 422)
        self.assertEqual(self._ok(self.c.get(f"{P}/contratti/anni", base_url=ENTE))["anni"], [2025, 2024])

        dettaglio = self._ok(self.c.get(f"{P}/contratti/{a['id']}", base_url=ENTE))
        self.assertEqual(dettaglio["operatore"], "Edil Romagna srl")
        # validazioni
        self._ok(self.c.post(f"{P}/contratti", base_url=ENTE, json={"tipo_id": 1}), 422)
        self._ok(self.c.post(f"{P}/contratti", base_url=ENTE, json={"tipo_id": 99, "oggetto": "x"}), 422)
        self._ok(self.c.post(f"{P}/contratti", base_url=ENTE, json={"tipo_id": 1, "oggetto": "x", "operatore_id": "nessuno"}), 422)
        # l'operatore con contratti non si cancella
        self._ok(self.c.delete(f"{P}/operatori/{op['id']}", base_url=ENTE), 409)
        # altro ente
        altro = self._client(ALTRO)
        self._ok(altro.get(f"{P}/contratti/{a['id']}", base_url=ALTRO), 404)

    def test_accordo_quadro_applicativi_e_ordini(self):
        aq = self._contratto(tipo_id=2, oggetto="AQ manutenzioni", data_nascita="2023-09-01")
        self.assertEqual(aq["schede"], ["applicativi", "ruoli"])
        ap = self._contratto(tipo_id=3, parent_id=aq["id"], oggetto="Applicativo 1")
        self.assertEqual(ap["schede"], ["ordini_lavoro", "ruoli"])
        # un affidamento non ha accordo quadro, e il padre deve essere un accordo quadro
        self._ok(self.c.post(f"{P}/contratti", base_url=ENTE, json={"tipo_id": 1, "oggetto": "x", "parent_id": aq["id"]}), 422)
        self._ok(self.c.post(f"{P}/contratti", base_url=ENTE, json={"tipo_id": 3, "oggetto": "x", "parent_id": ap["id"]}), 422)
        figli = self._ok(self.c.get(f"{P}/contratti/{aq['id']}/applicativi", base_url=ENTE))["contratti"]
        self.assertEqual([x["id"] for x in figli], [ap["id"]])
        self._ok(self.c.get(f"{P}/contratti/{ap['id']}/applicativi", base_url=ENTE), 409)
        self.assertEqual({x["id"] for x in self._ok(self.c.get(
            f"{P}/contratti", base_url=ENTE, query_string={"parent_id": aq["id"]}))["contratti"]}, {ap["id"]})  # fmt: skip

        # ordini di lavoro: numerati in automatico, solo per affidamenti e applicativi
        o1 = self._ok(self.c.post(f"{P}/contratti/{ap['id']}/ordini", base_url=ENTE,
                                  json={"progetto": "Pad. A", "data_avvio": "2024-01-10", "importo": 1000, "capitolo": "C1"}), 201)  # fmt: skip
        o2 = self._ok(self.c.post(f"{P}/contratti/{ap['id']}/ordini", base_url=ENTE, json={"importo": "500.25"}), 201)
        self.assertEqual((o1["numero"], o2["numero"]), (1, 2))
        self._ok(self.c.post(f"{P}/contratti/{ap['id']}/ordini", base_url=ENTE, json={"numero": 1}), 409)
        self._ok(self.c.post(f"{P}/contratti/{aq['id']}/ordini", base_url=ENTE, json={}), 409)
        elenco = self._ok(self.c.get(f"{P}/contratti/{ap['id']}/ordini", base_url=ENTE))
        self.assertEqual(elenco["totale_importo"], 1500.25)
        self._ok(self.c.put(f"{P}/ordini/{o2['id']}", base_url=ENTE, json={"numero": 1}), 409)
        mod = self._ok(self.c.put(f"{P}/ordini/{o2['id']}", base_url=ENTE, json={"capitolo": "C2"}))
        self.assertEqual((mod["numero"], mod["capitolo"]), (2, "C2"))
        self._ok(self.c.delete(f"{P}/ordini/{o2['id']}", base_url=ENTE), 204)

        # l'accordo quadro con applicativi non si cancella; l'applicativo sì, con gli ordini
        self._ok(self.c.delete(f"{P}/contratti/{aq['id']}", base_url=ENTE), 409)
        self._ok(self.c.delete(f"{P}/contratti/{ap['id']}", base_url=ENTE), 204)
        self._ok(self.c.delete(f"{P}/contratti/{aq['id']}", base_url=ENTE), 204)

    def test_ruoli_e_mappatura_da_incarico(self):
        lavori = self._contratto(oggetto="Lavori pad. B")
        incarico = self._contratto(tipo_id=4, oggetto="Incarico CSE")
        self.assertEqual(incarico["schede"], ["ruoli_mappati"])
        prof = self._operatore("Ing. Verdi", "05555555555")
        rup = self._ok(self.c.post(f"{P}/contratti/{lavori['id']}/ruoli", base_url=ENTE,
                                   json={"tipo_ruolo_id": 1, "persona": "Mario Rossi"}), 201)  # fmt: skip
        self.assertEqual((rup["ruolo"], rup["contratto_id"], rup["incarico_id"]), ("RUP", lavori["id"], None))
        # l'incarico mappa il ruolo CSE sul contratto dei lavori
        cse = self._ok(self.c.post(f"{P}/contratti/{incarico['id']}/ruoli", base_url=ENTE, json={
            "tipo_ruolo_id": 2, "contratto_id": lavori["id"], "persona": "Ing. Verdi", "operatore_id": prof["id"]}), 201)  # fmt: skip
        self.assertEqual((cse["contratto_id"], cse["incarico_id"], cse["operatore"]), (lavori["id"], incarico["id"], "Ing. Verdi"))
        self._ok(self.c.post(f"{P}/contratti/{lavori['id']}/ruoli", base_url=ENTE, json={"persona": "x"}), 422)
        self._ok(self.c.post(f"{P}/contratti/{lavori['id']}/ruoli", base_url=ENTE, json={"tipo_ruolo_id": 99}), 422)

        del_contratto = self._ok(self.c.get(f"{P}/contratti/{lavori['id']}/ruoli", base_url=ENTE))
        self.assertEqual({r["ruolo"] for r in del_contratto["ruoli"]}, {"RUP", "CSE"})
        self.assertNotIn("ruoli_mappati", del_contratto)
        dell_incarico = self._ok(self.c.get(f"{P}/contratti/{incarico['id']}/ruoli", base_url=ENTE))
        self.assertEqual([r["id"] for r in dell_incarico["ruoli_mappati"]], [cse["id"]])
        self.assertEqual(dell_incarico["ruoli_mappati"][0]["contratto"]["oggetto"], "Lavori pad. B")

        mod = self._ok(self.c.put(f"{P}/ruoli/{rup['id']}", base_url=ENTE, json={"persona": "Anna Neri"}))
        self.assertEqual(mod["persona"], "Anna Neri")

        atto = self._ok(self.c.get(f"{P}/contratti/{lavori['id']}/dati-atto", base_url=ENTE))
        self.assertEqual({(r["ruolo"], r["persona"]) for r in atto["ruoli"]}, {("RUP", "Anna Neri"), ("CSE", "Ing. Verdi")})
        self.assertEqual(atto["oggetto"], "Lavori pad. B")

        # cancellando l'incarico il ruolo resta sul contratto, senza incarico
        self._ok(self.c.delete(f"{P}/contratti/{incarico['id']}", base_url=ENTE), 204)
        ruoli = self._ok(self.c.get(f"{P}/contratti/{lavori['id']}/ruoli", base_url=ENTE))["ruoli"]
        self.assertEqual({r["incarico_id"] for r in ruoli}, {None})
        self._ok(self.c.delete(f"{P}/ruoli/{rup['id']}", base_url=ENTE), 204)

    def test_dati_atto(self):
        op = self._operatore()
        aq = self._contratto(tipo_id=2, oggetto="AQ", cig="AQ1")
        ap = self._contratto(tipo_id=3, parent_id=aq["id"], oggetto="Applicativo", data_nascita="2025-01-15",
                             operatore_id=op["id"], cig="B999", cup="J12", importo_contrattuale=5000)  # fmt: skip
        atto = self._ok(self.c.get(f"{P}/contratti/{ap['id']}/dati-atto", base_url=ENTE))
        self.assertEqual((atto["ccnn"], atto["cig"], atto["cup"], atto["macro"]), ("CC06", "B999", "J12", "contratto_applicativo"))
        self.assertEqual(atto["operatore"]["partita_iva"], "01234567890")
        self.assertEqual(atto["accordo_quadro"]["cig"], "AQ1")
        self.assertEqual(atto["importo_contrattuale"], 5000.0)


if __name__ == "__main__":
    unittest.main()
