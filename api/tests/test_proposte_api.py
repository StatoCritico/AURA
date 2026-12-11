"""Proposte di contratto dei RUP e presa in carico degli amministrativi via HTTP (SQLite, campione di
common/nocobase/prova.py), CIG e CUP dei contratti (10-11/12/2026):
- RUP (solo chi è nella tabella `rup`: altrimenti 403): crea una bozza, salva un contenuto parziale,
  «Crea» con errori → 422 con il dizionario degli errori, «Crea» giusto → inviata ed e-mail agli
  amministrativi; gli oggetti esteso e compatto non sono del RUP;
- amministrativo: «Crea contratto» senza presa in carico → 422; prende in carico; senza oggetto esteso
  confermato → 422; conferma l'oggetto esteso (compatto generato); respinge (e-mail al RUP); il RUP
  corregge e rimanda; l'amministrativo assegna a un collega (e-mail) e crea il contratto con la sigla
  dell'assegnatario → codice, cartella con 01_Istruttoria e 03_Invito, due dichiarazioni ODT senza
  codice fiscale, CUP collegati; RUP tolto dalla tabella `rup` → 422;
- permessi: un RUP non vede i moduli di un altro e non può prendere in carico;
- CIG: aggiunta, duplicato su un altro contratto → 409, un solo principale e contratti.cig aggiornato;
- CUP: più CUP per contratto, principale = contratti.cup; accordi quadro solo L o S.
Persone e indirizzi inventati.
    cd api/tests && python -m pytest test_proposte_api.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from test_contratti_api import ENTE, PASSWORD, P, _Base  # noqa: E402

from common import odt  # noqa: E402

UTENTI = {  # nome utente -> (gruppo, e-mail, sigla)
    "rup.uno": ("RUP", "rup.uno@esempio.it", None),
    "rup.due": ("RUP", "rup.due@esempio.it", None),
    "amm.uno": ("AMMINISTRATIVI", "amm.uno@esempio.it", "AU"),
    "amm.due": ("AMMINISTRATIVI", "amm.due@esempio.it", "AD"),
    "amm.senza": ("AMMINISTRATIVI", "amm.senza@esempio.it", None),
}
COMPLETA = {
    "categoria": "L", "oggetto_rup": "Rifacimento della copertura del padiglione principale",
    "motivazione": "Infiltrazioni d'acqua nei reparti", "importo_stimato": 120000, "importo_opzioni": 10000,
    "procedura": "negoziata", "finanziamento": "pnrr", "cup": ["J91B25000010005", "A12B26000000001"],
    "ambito": "RA", "dec_nome": "Ing. Carla Esempio", "dec_email": "carla.esempio@esempio.it",
}  # fmt: skip
ESTESO = "Lavori di rifacimento della copertura del padiglione principale dell'Ospedale di prova"
PRIMA_PRENDI = "Prima prendi in carico la proposta o assegnala a un collega"
CONFERMA = "Conferma o scrivi l'oggetto esteso"
NON_RUP = "Il tuo utente non è registrato come RUP: chiedi all'ufficio amministrativo di aggiungerti"


class ProposteApi(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.archivio = tempfile.TemporaryDirectory()
        cls._radice_prima = os.environ.get("AURA_ARCHIVIO_CONTRATTI")
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = cls.archivio.name
        asyncio.run(cls._prepara())

    @classmethod
    def tearDownClass(cls):
        if cls._radice_prima is None:
            os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        else:
            os.environ["AURA_ARCHIVIO_CONTRATTI"] = cls._radice_prima
        cls.archivio.cleanup()
        super().tearDownClass()

    @classmethod
    async def _prepara(cls):
        from auth import password as pw
        from sqlalchemy import insert, select, text
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

        from common import gruppi as G
        from common.models import Ente, Ruolo, User
        from common.nocobase.modelli import Rup

        motore = create_async_engine(cls.url)
        async with AsyncSession(motore) as db:
            ente = (await db.scalars(select(Ente).where(Ente.codice == "ausl"))).one()
            ente.smtp_json = {"host": "smtp.esempio.it", "mittente": "AURA <aura@esempio.it>"}
            gruppi = await G.assicura_gruppi(db, ente.id)
            for nome, (gruppo, email, sigla) in UTENTI.items():
                u = User(ente_id=ente.id, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                         email=email, nome_completo=nome.replace(".", " ").title(), sigla_contratti=sigla,
                         ruoli=[Ruolo.REDATTORE])  # fmt: skip
                G.assegna(u, gruppi[gruppo])
                db.add(u)
            # il primo RUP è nella tabella rup; il secondo no: non può scrivere proposte (403)
            await db.execute(insert(Rup.__table__).values(id=50, nome="Rup Uno", email="rup.uno@esempio.it", attivo=True))
            await db.commit()
            await db.execute(text("SELECT 1"))
        await motore.dispose()

    def _c(self, nome):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": nome, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _email(self, destinatario):
        return [r[0] for r in self._sql(f"SELECT oggetto FROM notifiche_email WHERE destinatario = '{destinatario}'")]

    def _scrivi(self, sql: str):
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        async def esegui():
            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                await c.execute(text(sql))
            await motore.dispose()

        asyncio.run(esegui())

    def _errore(self, c, percorso, messaggio, corpo=None):
        r = c.post(P + percorso, base_url=ENTE, json=corpo)
        self.assertEqual(r.status_code, 422, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["errore"], messaggio)
        return r.get_json()

    def _pronta(self, rup, **altri):
        """Una proposta completa del RUP, inviata."""
        b = self._invia(rup, "post", "/proposte", {**COMPLETA, "finanziamento": "aziendale", "cup": None, **altri}, stato=201)
        self.assertEqual(b["errori"], {})
        self._invia(rup, "post", f"/proposte/{b['id']}/invia")
        return b["id"]

    def test_1_percorso_completo(self):
        rup, amm, altro_rup = self._c("rup.uno"), self._c("amm.uno"), self._c("rup.due")
        # bozza e salvataggio parziale
        b = self._invia(rup, "post", "/proposte", {}, stato=201)
        self.assertEqual((b["stato"], b["rup_email"]), ("bozza", "rup.uno@esempio.it"))
        self.assertIn("categoria", b["errori"])
        self.assertNotIn("sedi", b)
        pid = b["id"]
        s = self._invia(rup, "put", f"/proposte/{pid}", {"oggetto_rup": "Tetto", "categoria": "l", "importo_stimato": 5})
        self.assertEqual((s["categoria"], s["importo_stimato"]), ("L", 5.0))
        self.assertIn("oggetto_rup", s["errori"])
        # Crea con errori: 422 e dizionario; l'oggetto esteso non è del RUP
        r = rup.post(P + f"/proposte/{pid}/invia", base_url=ENTE)
        self.assertEqual(r.status_code, 422)
        errori = r.get_json()["errori"]
        self.assertTrue({"oggetto_rup", "motivazione", "procedura", "dec_nome"} <= set(errori))
        self.assertNotIn("oggetto_esteso", errori)
        self.assertTrue(r.get_json()["errore"])
        # il RUP non scrive oggetto esteso, compatto, sedi né la propria e-mail: si ignorano
        s = self._invia(rup, "put", f"/proposte/{pid}", {"oggetto_esteso": "x", "oggetto_compatto": "y" * 30,
                                                          "sedi": [9], "rup_email": "altro@esempio.it"})  # fmt: skip
        self.assertEqual((s["oggetto_esteso"], s["oggetto_compatto"], s["rup_email"]), (None, None, "rup.uno@esempio.it"))
        # gli altri non la vedono
        self._get(altro_rup, f"/proposte/{pid}", atteso=404)
        self._get(amm, f"/proposte/{pid}", atteso=404)  # bozza: non ancora agli amministrativi
        self.assertEqual(self._get(altro_rup, "/proposte")["proposte"], [])
        # Crea giusto: inviata, e-mail agli amministrativi
        s = self._invia(rup, "put", f"/proposte/{pid}", {**COMPLETA, "stato": "creata", "id": "ignorato"})
        self.assertEqual((s["errori"], s["stato"], s["cup"]), ({}, "bozza", COMPLETA["cup"]))
        self.assertEqual((s["oggetto_esteso_proposto"], s["oggetto_compatto_proposto"]),
                         (COMPLETA["oggetto_rup"], "RifacimentoCopertura"))  # fmt: skip
        i = self._invia(rup, "post", f"/proposte/{pid}/invia")
        self.assertEqual((i["stato"], i["oggetto_compatto"], i["avvisi"]), ("inviata", None, []))
        self.assertIn("AURA – nuova proposta di contratto da Rup Uno", self._email("amm.uno@esempio.it"))
        self.assertTrue(self._email("amm.due@esempio.it"))
        self._invia(rup, "put", f"/proposte/{pid}", {"note_rup": "x"}, stato=409)  # sola lettura
        self._invia(rup, "delete", f"/proposte/{pid}", stato=409)
        # permessi: un RUP non prende in carico
        self._invia(rup, "post", f"/proposte/{pid}/prendi", stato=403)
        self._get(rup, "/presa-in-carico", atteso=403)
        # amministrativo: la pagina parte dalle inviate
        self.assertEqual([x["id"] for x in self._get(amm, "/presa-in-carico")["proposte"]], [pid])
        self.assertEqual(self._get(amm, "/proposte", tutte="1")["proposte"][0]["id"], pid)
        self._get(rup, "/proposte", atteso=403, tutte="1")
        # Crea contratto senza presa in carico: 422, nulla di creato
        self._errore(amm, f"/proposte/{pid}/crea-contratto", PRIMA_PRENDI)
        self.assertEqual(self._get(amm, f"/proposte/{pid}")["stato"], "inviata")
        pr = self._invia(amm, "post", f"/proposte/{pid}/prendi")
        self.assertEqual((pr["stato"], pr["presa_da_nome"], pr["assegnatario_nome"]), ("presa_in_carico", "Amm Uno", "Amm Uno"))
        self.assertEqual(self._get(amm, "/presa-in-carico")["proposte"], [])  # non più fra le inviate
        self.assertEqual([x["id"] for x in self._get(amm, "/presa-in-carico", stato="presa_in_carico")["proposte"]], [pid])
        # oggetto esteso non confermato: 422
        e = self._errore(amm, f"/proposte/{pid}/crea-contratto", CONFERMA)
        self.assertIn("oggetto_esteso", e["errori"])
        # l'amministrativo modifica solo l'oggetto esteso; il compatto è generato
        self._invia(amm, "put", f"/proposte/{pid}/oggetti", {"oggetto_esteso": ESTESO, "note_amministrativo": "x"}, stato=422)
        self._invia(amm, "put", f"/proposte/{pid}/oggetti", {"oggetto_compatto": "Altro"}, stato=422)
        self._invia(amm, "put", f"/proposte/{pid}/oggetti", {"oggetto_esteso": "  "}, stato=422)
        o = self._invia(amm, "put", f"/proposte/{pid}/oggetti", {"oggetto_esteso": ESTESO})
        self.assertEqual((o["oggetto_esteso"], o["oggetto_compatto"], o["oggetto_confermato"]),
                         (ESTESO, "LavoriRifacimento", True))  # fmt: skip
        self._invia(amm, "post", f"/proposte/{pid}/respingi", {"motivo": ""}, stato=422)
        rs = self._invia(amm, "post", f"/proposte/{pid}/respingi", {"motivo": "Manca la durata"})
        self.assertEqual(rs["stato"], "respinta")
        self.assertIn("AURA – proposta di contratto da correggere", self._email("rup.uno@esempio.it"))
        # il RUP corregge e rimanda
        c = self._invia(rup, "put", f"/proposte/{pid}", {"durata_giorni": 180})
        self.assertEqual((c["stato"], c["motivo_respinta"], c["modificabile"]), ("respinta", "Manca la durata", True))
        self.assertEqual(self._invia(rup, "post", f"/proposte/{pid}/invia")["stato"], "inviata")
        self.assertIn("AURA – proposta di contratto corretta da Rup Uno", self._email("amm.uno@esempio.it"))
        self._errore(amm, f"/proposte/{pid}/crea-contratto", PRIMA_PRENDI)  # di nuovo inviata: va ripresa
        # assegnatari e sigle
        a = self._get(amm, "/contratti/assegnatari")
        self.assertEqual({x["username"]: x["sigla"] for x in a["assegnatari"]},
                         {"amm.uno": "AU", "amm.due": "AD", "amm.senza": None})  # fmt: skip
        id_due = next(x["id"] for x in a["assegnatari"] if x["username"] == "amm.due")
        id_senza = next(x["id"] for x in a["assegnatari"] if x["username"] == "amm.senza")
        self._invia(amm, "post", f"/proposte/{pid}/assegna", {"assegnatario_id": id_senza}, stato=422)  # senza sigla
        self._invia(amm, "post", f"/proposte/{pid}/assegna", {"assegnatario_id": "nessuno"}, stato=422)
        self._invia(amm, "post", f"/proposte/{pid}/assegna", {}, stato=422)
        self._invia(amm, "put", f"/sigle/{id_senza}", {"sigla": "AS"}, stato=403)  # solo l'amministratore
        # assegna a collega: presa in carico, e-mail al collega
        ag = self._invia(amm, "post", f"/proposte/{pid}/assegna", {"assegnatario_id": id_due})
        self.assertEqual((ag["stato"], ag["assegnatario_nome"], ag["presa_da_nome"], ag["avvisi"]),
                         ("presa_in_carico", "Amm Due", "Amm Uno", []))  # fmt: skip
        self.assertIn("AURA – ti è stata assegnata una proposta di contratto", self._email("amm.due@esempio.it"))
        # crea il contratto, senza corpo: con l'assegnatario registrato (il collega)
        cr = self._invia(amm, "post", f"/proposte/{pid}/crea-contratto", stato=201)
        k = cr["contratto"]
        self.assertEqual((k["codice"], k["sigla_operatore"], k["stato"], k["origine"]), ("26L20", "AD", "istruttoria", "aura"))
        self.assertEqual((k["oggetto_compatto"], k["oggetto_esteso"], k["oggetto_rup"]),
                         ("LavoriRifacimento", ESTESO, COMPLETA["oggetto_rup"]))  # fmt: skip
        self.assertEqual((k["titolo"], k["importo_base"], k["procedura"], k["ambito"], k["proposta_id"]),
                         (ESTESO, 120000.0, "negoziata", "RA", pid))  # fmt: skip
        self.assertEqual((k["rup_email"], k["referente_amministrativo"], k["dec_nome"]),
                         ("rup.uno@esempio.it", "amm.due@esempio.it", "Ing. Carla Esempio"))  # fmt: skip
        self.assertEqual((k["cup"], [x["codice"] for x in k["cup_tutti"]]), ("J91B25000010005", COMPLETA["cup"]))
        self.assertEqual(cr["cartella"], "CONTRATTI\\26\\L\\26L20_AD_LavoriRifacimento")
        cartella = Path(self.archivio.name) / "26" / "L" / "26L20_AD_LavoriRifacimento"
        self.assertTrue((cartella / "01_Istruttoria").is_dir() and (cartella / "03_Invito").is_dir())
        self.assertEqual(sorted(p.name for p in (cartella / "01_Istruttoria").iterdir()),
                         ["01_DichiarazioneConflittoDL_26L20.odt", "01_DichiarazioneConflittoRUP_26L20.odt"])  # fmt: skip
        for nome in ("RUP", "DL"):
            testo = odt.estrai_testo((cartella / "01_Istruttoria" / f"01_DichiarazioneConflitto{nome}_26L20.odt").read_bytes())
            self.assertIn("BOZZA – modello da sostituire con quello fornito dall'ufficio", testo)
            self.assertIn("26L20", testo)
            self.assertIn(ESTESO, testo)
            self.assertNotIn("codice fiscale", testo.lower())
            self.assertNotIn("nato/a", testo)
        self.assertEqual(len(cr["documenti"]), 2)
        self.assertEqual(cr["avvisi"], [])
        self.assertIn("AURA – contratto 26L20 creato dalla tua proposta", self._email("rup.uno@esempio.it"))
        self.assertIn("AURA – ti è stato assegnato il contratto 26L20", self._email("amm.due@esempio.it"))
        fin = self._get(rup, f"/proposte/{pid}")
        self.assertEqual((fin["stato"], fin["contratto_codice"], fin["assegnatario_nome"]), ("creata", "26L20", "Amm Due"))
        self._invia(amm, "post", f"/proposte/{pid}/crea-contratto", stato=409)  # già creato
        self._invia(amm, "post", f"/proposte/{pid}/assegna", {"assegnatario_id": id_due}, stato=409)
        # riprova cartella: nulla si sovrascrive
        rp = self._invia(amm, "post", f"/proposte/{pid}/cartella")
        self.assertTrue(any("esisteva già" in x for x in rp["avvisi"]))
        # il contratto si legge con i CUP e si trova nell'elenco
        self.assertEqual(self._get(amm, f"/contratti/{k['id']}")["cup_tutti"][1]["principale"], False)

    def test_2_solo_i_rup_e_rup_tolto(self):
        rup, rup2, amm = self._c("rup.uno"), self._c("rup.due"), self._c("amm.uno")
        # chi non è nella tabella rup non scrive proposte
        r = rup2.post(P + "/proposte", base_url=ENTE, json={})
        self.assertEqual((r.status_code, r.get_json()["detail"]), (403, NON_RUP))
        e = self._get(rup2, "/proposte")
        self.assertEqual((e["sono_rup"], e["messaggio"]), (False, NON_RUP))
        self.assertEqual((self._get(rup, "/proposte")["sono_rup"], self._get(rup, "/proposte")["messaggio"]), (True, None))
        # il RUP tolto dalla tabella prima della creazione: 422, nessun contratto
        pid = self._pronta(rup)
        pr = self._invia(amm, "post", f"/proposte/{pid}/prendi")
        self.assertEqual(pr["avvisi"], [])
        self._invia(amm, "put", f"/proposte/{pid}/oggetti", {"oggetto_esteso": ESTESO})
        self._scrivi("UPDATE rup SET attivo = 0 WHERE id = 50")
        try:
            self._errore(amm, f"/proposte/{pid}/crea-contratto",
                         "rup.uno@esempio.it non è più fra i RUP attivi (Contratti → RUP): aggiungilo o riattivalo "
                         "prima di creare il contratto")  # fmt: skip
            self.assertEqual(self._get(amm, f"/proposte/{pid}")["stato"], "presa_in_carico")
            self._invia(rup, "post", "/proposte", {}, stato=403)
        finally:
            self._scrivi("UPDATE rup SET attivo = 1 WHERE id = 50")
        cr = self._invia(amm, "post", f"/proposte/{pid}/crea-contratto", stato=201)
        self.assertEqual((cr["contratto"]["rup_email"], cr["contratto"]["sigla_operatore"]), ("rup.uno@esempio.it", "AU"))
        # presa in carico senza sigla: avviso; Crea contratto 422
        senza = self._c("amm.senza")
        pid2 = self._pronta(rup)
        p2 = self._invia(senza, "post", f"/proposte/{pid2}/prendi")
        self.assertTrue(any("sigla" in x for x in p2["avvisi"]))
        self._invia(senza, "put", f"/proposte/{pid2}/oggetti", {"oggetto_esteso": ESTESO})
        self._invia(senza, "post", f"/proposte/{pid2}/crea-contratto", stato=422)
        # bozza eliminabile solo dal suo RUP
        d = self._invia(rup, "post", "/proposte", {}, stato=201)
        self._invia(rup2, "delete", f"/proposte/{d['id']}", stato=404)
        self._invia(rup, "delete", f"/proposte/{d['id']}", stato=204)

    def test_3_accordo_quadro_solo_l_o_s(self):
        rup = self._c("rup.uno")
        b = self._invia(rup, "post", "/proposte", {**COMPLETA, "categoria": "F", "tipo_contratto_id": 1}, stato=201)
        self.assertIn("L (lavori) o S", b["errori"]["categoria"])
        # applicativo: eredita la categoria del suo accordo quadro (24S05)
        a = self._invia(rup, "put", f"/proposte/{b['id']}", {"tipo_contratto_id": 2, "procedura": "contratto_applicativo",
                                                              "padre_id": 2})  # fmt: skip
        self.assertEqual((a["categoria"], a["errori"]), ("S", {}))
        self._invia(self._c("tecnico"), "post", "/contratti", {"anno": 2026, "categoria": "F", "oggetto_breve": "X",
                                                               "titolo": "X", "tipo_contratto_id": 1}, stato=422)  # fmt: skip

    def test_4_cig(self):
        c = self._c("tecnico")
        tutti = self._get(c, "/contratti/1/cig")
        self.assertEqual([x["cig"] for x in tutti["cig"]], ["B123456789"])
        self.assertFalse(tutti["cig"][0]["valido"])  # il CIG del campione non torna
        r = c.post(P + "/contratti/1/cig", base_url=ENTE, json={"cig": "945275977F"})
        self.assertEqual(r.status_code, 422)
        self.assertIn("controllo", r.get_json()["detail"])
        n = self._invia(c, "post", "/contratti/1/cig", {"cig": "7873253de6", "tipo": "lotto"}, stato=201)
        self.assertEqual((n["cig"], n["sistema"], n["valido"], n["principale"]), ("7873253DE6", "simog", True, False))
        self._invia(c, "post", "/contratti/4/cig", {"cig": "7873253DE6"}, stato=409)  # di un altro contratto
        self._invia(c, "post", "/contratti/1/cig", {"cig": "7873253DE6"}, stato=409)  # già qui
        # il nuovo principale: uno solo, contratti.cig aggiornato
        p = self._invia(c, "put", f"/cig/{n['id']}", {"tipo": "principale"})
        self.assertTrue(p["principale"])
        k = self._get(c, "/contratti/1")
        self.assertEqual(k["cig"], "7873253DE6")
        self.assertEqual([x["cig"] for x in k["cig_tutti"] if x["principale"]], ["7873253DE6"])
        self.assertEqual(self._get(c, "/contratti/1/dati-atto")["cig_tutti"], ["B123456789", "7873253DE6"])
        # primo CIG di un contratto senza CIG: diventa il principale
        z = self._invia(c, "post", "/contratti/4/cig", {"cig": "Z43256D3A4"}, stato=201)
        self.assertEqual(self._get(c, "/contratti/4")["cig"], "Z43256D3A4")
        g = self._get(c, "/cig/codice/Z43256D3A4")
        self.assertEqual(g["contratto"]["codice"], "23I34")
        self.assertIn("7873253DE6", self._get(c, "/cig/codice/7873253DE7")["correzioni"])
        # forza: un CIG che non torna, con una nota
        f = self._invia(c, "post", "/contratti/4/cig", {"cig": "945275977F", "forza": True}, stato=201)
        self.assertIn("non torna", f["note"])
        # chiusura del principale: contratti.cig si svuota; la ricerca trova anche i CIG non principali
        self._invia(c, "delete", f"/cig/{z['id']}", stato=204)
        self.assertIsNone(self._get(c, "/contratti/4")["cig"])
        self.assertEqual(self._codici(c, q="945275977f"), ["23I34"])
        # PUT del contratto con cig: la tabella segue
        self._invia(c, "put", "/contratti/4", {"cig": "B16115C15A"})
        self.assertEqual([x["cig"] for x in self._get(c, "/contratti/4/cig")["cig"] if x["principale"]], ["B16115C15A"])
        self._invia(c, "put", "/contratti/4", {"cig": "B123456789"}, stato=422)  # non valido
        self._invia(c, "put", "/contratti/3", {"cig": "B16115C15A"}, stato=409)

    def test_5_cup(self):
        c = self._c("tecnico")
        self.assertEqual([x["codice"] for x in self._get(c, "/contratti/1/cup")["cup"]], ["J91B25000010005"])
        n = self._invia(c, "post", "/contratti/1/cup", {"codice": "a12b26000000009", "descrizione": "Progetto"}, stato=201)
        self.assertEqual((n["codice"], n["principale"]), ("A12B26000000009", False))
        self._invia(c, "post", "/contratti/1/cup", {"codice": "A12B26000000009"}, stato=409)
        self._invia(c, "post", "/contratti/1/cup", {"codice": "X"}, stato=422)
        self._invia(c, "put", f"/contratti/1/cup/{n['cup_id']}", {"principale": True})
        k = self._get(c, "/contratti/1")
        self.assertEqual((k["cup"], [x["principale"] for x in k["cup_tutti"]]), ("A12B26000000009", [True, False]))
        # lo stesso CUP su un altro contratto dello stesso progetto
        self._invia(c, "post", "/contratti/4/cup", {"cup_id": n["cup_id"]}, stato=201)
        self.assertEqual(self._get(c, "/contratti/4")["cup"], "A12B26000000009")
        self.assertEqual(next(x for x in self._get(c, "/cup", q="a12b")["cup"] if x["codice"] == "A12B26000000009")["contratti"], 2)
        self._invia(c, "put", f"/cup/{n['cup_id']}", {"descrizione": "Progetto aggiornato"})
        self._invia(c, "delete", f"/contratti/1/cup/{n['cup_id']}", stato=204)
        self.assertIsNone(self._get(c, "/contratti/1")["cup"])
        self._invia(c, "put", "/contratti/1", {"cup": "J91B25000010005"})
        self.assertEqual(self._get(c, "/contratti/1")["cup"], "J91B25000010005")
        self._invia(c, "put", "/contratti/1", {"cup": "sbagliato"}, stato=422)
        self._invia(c, "post", "/cup", {"codice": "B12C26000000001"}, stato=201)
        self._invia(c, "post", "/cup", {"codice": "B12C26000000001"}, stato=409)

    def test_6_riferimenti_e_sigle(self):
        c = self._c("tecnico")
        r = self._get(c, "/riferimenti")
        self.assertIn("negoziata", [x["codice"] for x in r["procedure"]])
        self.assertTrue(next(x for x in r["finanziamenti"] if x["codice"] == "pnrr")["cup_obbligatorio"])
        self.assertEqual(r["categorie_accordo_quadro"], ["L", "S"])
        self.assertIn("dec_nome", r["obbligatori"])


class SigleAdmin(_Base):
    """La sigla la assegna l'amministratore (ruolo ADMIN), unica."""

    def test_sigla(self):
        async def admin():
            from sqlalchemy import select
            from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

            from common import gruppi as G
            from common.models import User

            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                for u in (await db.scalars(select(User).where(User.username == "tecnico"))).all():
                    G.assegna(u, (await G.assicura_gruppi(db, u.ente_id))["ADMIN"])
                await db.commit()
            await motore.dispose()

        asyncio.run(admin())
        c = self._client()
        uid = self._sql("SELECT id FROM users WHERE username = 'tecnico' AND ente_id = (SELECT id FROM enti WHERE codice = 'ausl')")[0][0]
        self.assertEqual(self._invia(c, "put", f"/sigle/{uid}", {"sigla": "TE"})["sigla"], "TE")
        self._invia(c, "put", f"/sigle/{uid}", {"sigla": "te"}, stato=422)
        self.assertEqual(self._sql(f"SELECT sigla_contratti FROM users WHERE id = '{uid}'")[0][0], "TE")


if __name__ == "__main__":
    unittest.main()
