"""Anagrafica dei RUP e importazione da Word via HTTP (SQLite, tabella `rup` del campione di
common/dati_ente/prova.py): anteprima che non scrive nulla, conferma (nuovo, aggiorna solo i campi
scelti, invariato, nessuna disattivazione o cancellazione), tutto o niente sulle righe sbagliate,
e-mail dal modello e da un Active Directory finto, codice fiscale e data di nascita cifrati e
nascosti a chi ha «Mostra», permessi, audit e log senza dati personali, dati per Crea atto.

    cd api/tests && python test_rup_api.py
"""

from __future__ import annotations

import asyncio
import logging
import sys
import unittest
from pathlib import Path
from typing import ClassVar

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from test_contratti_api import ENTE, PASSWORD, P, _Base

from common.tests.test_rup_import import (
    CF_BIANCHI,
    CF_DE_LUCA,
    CF_ROSSI,
    CF_SBAGLIATO,
    docx,
)

# Paolo Bianco è già nella tabella rup del campione (id 1, RUP dei contratti); persone inventate
CF_BIANCO = __import__("common.tests.test_rup_import", fromlist=["cf"]).cf("BNCPLA72B10C573")

PARAGRAFI = [
    "Elenco RUP",
    "Il sottoscritto Ing. Mario Rossi,",
    f"nato a Forlì (FC) il 01/03/1970 codice fiscale {CF_ROSSI},",
    "in servizio presso l’U.O. Attività tecniche Forlì-Cesena individuato quale",
    (f"La sottoscritta Dott.ssa Giulia Bianchi, nata a Ravenna il 1° gennaio 1980 codice fiscale {CF_BIANCHI}, "
     "in servizio presso l’U.O. Progettazione individuata quale"),
    (f"La sottoscritta Arch. Maria Grazia De Luca, nata a Cesena il 10 agosto 1975 codice fiscale {CF_DE_LUCA}, "
     "in servizio presso l’U.O. Tecnica individuata quale"),
    # già presente (stesso nome): si aggiorna, l'e-mail resta quella usata dai contratti
    (f"Il sottoscritto Arch. Paolo Bianco, nato a Cesena il 10/02/1972 codice fiscale {CF_BIANCO}, "
     "in servizio presso l’U.O. Attività tecniche Forlì-Cesena individuato quale"),
    (f"Il sottoscritto Geom. Paolo Verdi, nato a Rimini il 03/04/1965 codice fiscale {CF_SBAGLIATO}, "
     "in servizio presso l’U.O. Impianti individuato quale"),
    "Il sottoscritto, vedi elenco allegato",
]
DATI_PERSONALI = (CF_ROSSI, CF_BIANCHI, CF_DE_LUCA, CF_BIANCO, "1970-03-01", "Forlì (FC)")


class AdFinto:
    """Active Directory finto: Giulia Bianchi ha un'e-mail diversa dal modello, Maria Grazia De Luca
    non c'è, gli altri come il modello."""

    chiamate: ClassVar[list] = []

    def __init__(self, config):
        self.config = config

    def autentica(self, username, password):
        return None  # il login dei test resta quello locale

    def cerca_email(self, username, password, persone, tempo_massimo=60.0):
        AdFinto.chiamate.append((username, len(persone)))
        if password != "giusta":
            raise PermissionError("Credenziali di Active Directory rifiutate dal server")
        out = []
        for nome, cognome in persone:
            if not nome:
                out.append(None)
            elif cognome == "Bianchi":
                out.append(["g.bianchi@esempio.it"])
            elif cognome == "De Luca":
                out.append([])
            else:
                out.append([f"{nome.lower()}.{cognome.lower()}@esempio.it"])
        return out


class RupApi(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.app.state.settings = cls.app.state.settings.model_copy(update={"chiave_cifratura": "chiave-di-prova-rup", "secondo_fattore_amministratori": False})
        cls.app.state.authenticator = AdFinto
        asyncio.run(cls._prepara())

    @classmethod
    async def _prepara(cls):
        """Utente «lettore» con «Mostra» su Contratti."""
        from auth import password as pw
        from sqlalchemy import select
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

        from common import gruppi as G
        from common.models import Ente, GruppoVoce, Ruolo, User

        motore = create_async_engine(cls.url)
        async with AsyncSession(motore) as db:
            ente = (await db.scalars(select(Ente).where(Ente.codice == "ausl"))).one()
            gruppi = await G.assicura_gruppi(db, ente.id)
            visitatori = gruppi["VISITATORI"]
            for voce in (*G.foglie_di("contratti"), "amministrazione.rup"):
                gv = await db.get(GruppoVoce, (visitatori.id, voce))
                if gv is None:
                    db.add(GruppoVoce(gruppo_id=visitatori.id, voce=voce, permesso=G.MOSTRA))
                else:
                    gv.permesso = G.MOSTRA
            u = User(ente_id=ente.id, username="lettore", origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                     ruoli=[Ruolo.REDATTORE])  # fmt: skip
            G.assegna(u, visitatori)
            db.add(u)
            capo = User(ente_id=ente.id, username="capo", origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                        ruoli=[Ruolo.ADMIN])  # fmt: skip
            G.assegna(capo, gruppi["ADMIN"])
            db.add(capo)
            await db.commit()
        await motore.dispose()

    def setUp(self):
        self._ad(False)

    def _ad(self, attivo: bool):
        """Active Directory configurato per l'ente (dopo il login: con AD il login locale cambia)."""
        import json

        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        valore = json.dumps({"url": "ldaps://dc.esempio.local", "dominio": "esempio.local",
                             "base_dn": "DC=esempio,DC=local"}) if attivo else None  # fmt: skip

        async def scrivi():
            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                await c.execute(text("UPDATE enti SET ldap_json = :v WHERE codice = 'ausl'"), {"v": valore})
            await motore.dispose()

        asyncio.run(scrivi())

    def _sql_scrivi(self, sql: str):
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        async def scrivi():
            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                await c.execute(text(sql))
            await motore.dispose()

        asyncio.run(scrivi())

    def _client_di(self, nome):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": nome, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _anteprima(self, c, stato=200, paragrafi=PARAGRAFI, **campi):
        import io

        dati = {"file": (io.BytesIO(docx(paragrafi)), "Elenco RUP.docx"), **campi}
        r = c.post(P + "/rup/import/anteprima", base_url=ENTE, data=dati, content_type="multipart/form-data")
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def _anteprima_file(self, c, contenuto: bytes, nome: str, stato=200, **campi):
        import io

        dati = {"file": (io.BytesIO(contenuto), nome), **campi}
        r = c.post(P + "/rup/import/anteprima", base_url=ENTE, data=dati, content_type="multipart/form-data")
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def _conferma(self, c, righe, stato=200, modalita="importazione"):
        return self._invia(c, "post", "/rup/import/conferma",
                           {"file": "Elenco RUP.docx", "righe": righe, "modalita": modalita}, stato)  # fmt: skip

    @staticmethod
    def _riga(r, **dati):
        return {"indice": r["indice"], "rup_id": r["rup_id"], "dati": {**r["dati"], **dati},
                "campi": [d["campo"] for d in r["differenze"] if d["proposta"]]}  # fmt: skip

    def test_1_impostazioni_senza_dominio_predefinito(self):
        c = self._client()
        self.assertFalse(self._get(c, "/rup/import/impostazioni")["ad_configurato"])
        self._ad(True)
        imp = self._get(c, "/rup/import/impostazioni")
        self.assertEqual(imp["modello"], "")
        self.assertTrue(imp["ad_configurato"])
        self._invia(c, "put", "/rup/import/impostazioni", {"modello": "{nome}.{cognome}"}, 422)
        self._invia(c, "put", "/rup/import/impostazioni", {"modello": "{nome}.{cognome}@esempio.it", "cognomi": "tutti"})
        self.assertEqual(self._get(c, "/rup/import/impostazioni")["modello"], "{nome}.{cognome}@esempio.it")

    def test_2_anteprima_conferma_e_reimportazione(self):
        c = self._client()
        self._invia(c, "put", "/rup/import/impostazioni", {"modello": "{nome}.{cognome}@esempio.it"})
        prima = self._sql("SELECT COUNT(*) FROM rup")[0][0]
        self._ad(True)
        with self.assertLogs("atti_api", level="INFO") as registro:
            a = self._anteprima(c, ad_utente="importatore", ad_password="giusta")
        self.assertEqual(self._sql("SELECT COUNT(*) FROM rup")[0][0], prima)  # l'anteprima non scrive
        self.assertEqual(self._sql("SELECT COUNT(*) FROM rup_anagrafica")[0][0], 0)
        self.assertTrue(a["ad"]["consultato"])
        righe = {(r["cognome"] or f"#{r['indice']}"): r for r in a["righe"]}
        self.assertEqual(righe["#1"]["azione"], "non_riconosciuto")
        self.assertEqual(righe["#1"]["testo"], "Elenco RUP")
        self.assertEqual(a["righe"][-1]["azione"], "non_riconosciuto")
        self.assertEqual(a["righe"][-1]["testo"], "Il sottoscritto, vedi elenco allegato")
        rossi, bianchi, de_luca = righe["Rossi"], righe["Bianchi"], righe["De Luca"]
        self.assertEqual((rossi["azione"], rossi["email"]["proposta"], rossi["email"]["stato"]),
                         ("nuovo", "mario.rossi@esempio.it", "confermata_ad"))
        self.assertEqual((bianchi["email"]["proposta"], bianchi["email"]["provenienza"], bianchi["email"]["stato"]),
                         ("g.bianchi@esempio.it", "ad", "corretta_ad"))
        self.assertEqual((de_luca["email"]["proposta"], de_luca["email"]["stato"]),
                         ("mariagrazia.deluca@esempio.it", "non_trovata_ad"))
        self.assertEqual(rossi["testi"]["dichiarazione"],
                         f"Il sottoscritto Ing. Mario Rossi, nato a Forlì (FC) il 01/03/1970 codice fiscale {CF_ROSSI},")
        self.assertEqual(bianchi["testi"]["servizio"], "in servizio presso l’U.O. Progettazione individuata quale")
        bianco = righe["Bianco"]
        self.assertEqual((bianco["azione"], bianco["rup_id"], bianco["corrispondenza"]), ("aggiorna", 1, "nome"))
        self.assertEqual(bianco["email"]["proposta"], "paolo.bianco@ausl.example.it")  # quella dei contratti
        campi = {d["campo"]: d for d in bianco["differenze"]}
        self.assertEqual(campi["titolo"]["attuale"], "Ing.")
        self.assertEqual(campi["titolo"]["nuovo"], "Arch.")
        self.assertIn("codice_fiscale", campi)
        self.assertIn("email", campi)  # AD dice paolo.bianco@esempio.it: proposta, ma non scelta
        self.assertFalse(campi["email"]["proposta"])
        verdi = righe["Verdi"]
        self.assertEqual(verdi["azione"], "da_sistemare")
        self.assertFalse(verdi["selezionata"])
        # nei log solo conteggi
        testo_log = "\n".join(registro.output)
        for dato in DATI_PERSONALI:
            self.assertNotIn(dato, testo_log)

        # conferma: i tre nuovi, l'aggiornamento di Bianco solo per titolo e unità operativa
        scelte = [self._riga(r) for r in (rossi, bianchi, de_luca)]
        aggiorna = self._riga(bianco)
        aggiorna["campi"] = ["titolo", "unita_operativa"]
        with self.assertLogs("atti_api", level="INFO") as registro:
            esito = self._conferma(c, [*scelte, aggiorna])
        self.assertEqual((esito["nuovi"], esito["aggiornati"]), (3, 1))
        for dato in DATI_PERSONALI:
            self.assertNotIn(dato, "\n".join(registro.output))
        self.assertEqual(self._sql("SELECT COUNT(*) FROM rup")[0][0], prima + 3)
        self.assertEqual(self._sql("SELECT titolo, email, attivo FROM rup WHERE id = 1")[0],
                         ("Arch.", "paolo.bianco@ausl.example.it", 1))  # fmt: skip
        nuovo = self._sql("SELECT nome, email, titolo, nome_firma, attivo FROM rup WHERE email = 'mario.rossi@esempio.it'")[0]
        self.assertEqual(nuovo, ("Mario Rossi", "mario.rossi@esempio.it", "Ing.", "Ing. Mario Rossi", 1))
        # cifrati a riposo: né il codice fiscale né la data in chiaro nel database
        for cifrato, data in self._sql("SELECT codice_fiscale_cifrato, data_nascita_cifrata FROM rup_anagrafica"):
            for dato in DATI_PERSONALI[:5]:
                self.assertNotIn(dato, (cifrato or "") + (data or ""))
        # Bianco: solo i campi scelti (niente codice fiscale), con l'origine dell'importazione
        cf_bianco, uo, fonte = self._sql("SELECT codice_fiscale_cifrato, unita_operativa, fonte_import "
                                         "FROM rup_anagrafica WHERE rup_id = 1")[0]  # fmt: skip
        self.assertEqual((cf_bianco, uo, fonte), (None, "U.O. Attività tecniche Forlì-Cesena", "Elenco RUP.docx"))
        # audit: chi, quanti, il file; nessun dato personale
        (dettaglio,) = self._sql("SELECT dettaglio FROM audit_log WHERE entita = 'contratti.rup' AND azione = 'IMPORTA'")[0]
        self.assertIn('"nuovi": 3', dettaglio)
        self.assertIn("Elenco RUP.docx", dettaglio)
        for dato in DATI_PERSONALI:
            self.assertNotIn(dato, dettaglio)

        # seconda volta: i tre sono invariati (riconosciuti dal codice fiscale), Bianco ha ancora il CF da aggiungere
        a = self._anteprima(c)
        righe = {(r["cognome"] or f"#{r['indice']}"): r for r in a["righe"]}
        for cognome in ("Rossi", "Bianchi", "De Luca"):
            self.assertEqual((righe[cognome]["azione"], righe[cognome]["corrispondenza"]), ("invariato", "codice_fiscale"))
        self.assertEqual(righe["Bianco"]["azione"], "aggiorna")
        self.assertEqual(righe["Rossi"]["email"]["stato"], "esistente")  # AD non consultato: e-mail del RUP presente
        self.assertFalse(a["ad"]["consultato"])

        # nessun RUP assente dal file si disattiva o si cancella
        self.assertEqual(self._sql("SELECT attivo FROM rup WHERE id = 2")[0][0], 1)

    def test_3_tutto_o_niente_e_controlli(self):
        c = self._client()
        self._invia(c, "put", "/rup/import/impostazioni", {"modello": "{nome}.{cognome}@esempio.it"})
        a = self._anteprima(c, paragrafi=PARAGRAFI[:2] + PARAGRAFI[2:4] + [PARAGRAFI[7]])
        verdi = next(r for r in a["righe"] if r["cognome"] == "Verdi")
        prima = self._sql("SELECT COUNT(*) FROM rup")[0][0]
        nuova = {"indice": 50, "rup_id": None, "dati": {"nome": "Anna", "cognome": "Neri", "email": "anna.neri@esempio.it"}}
        r = self._conferma(c, [nuova, self._riga(verdi)], 422)
        self.assertIn("riga", r["detail"])
        self.assertIn("controllo", r["detail"])
        self.assertEqual(self._sql("SELECT COUNT(*) FROM rup")[0][0], prima)  # nulla scritto
        # e-mail di un altro RUP
        doppia = {"indice": 1, "rup_id": None, "dati": {"nome": "Paolo", "cognome": "Bianchi",
                                                        "email": "luca.verdi@ausl.example.it"}}  # fmt: skip
        self.assertIn("già di un altro RUP", self._conferma(c, [doppia], 422)["detail"])
        # file che non è un elenco: PDF, archivio danneggiato
        for contenuto, nome in ((b"%PDF-1.7 prova", "rup.pdf"), (b"PK\x03\x04 danneggiato", "rup.docx")):
            self._anteprima_file(c, contenuto, nome, 422)

    def test_4_ad_credenziali_rifiutate(self):
        c = self._client()
        self._ad(True)
        a = self._anteprima(c, ad_utente="importatore", ad_password="sbagliata")
        self.assertFalse(a["ad"]["consultato"])
        self.assertIn("rifiutate", a["ad"]["messaggio"])

    def test_5_permessi_e_riservati(self):
        # tecnico (Usa): vede codice fiscale e data; lettore (Mostra): no, e non importa
        c = self._client()
        self._invia(c, "put", "/rup/import/impostazioni", {"modello": "{nome}.{cognome}@esempio.it"})
        a = self._anteprima(c)
        rossi = next((r for r in a["righe"] if r["cognome"] == "Rossi"), None)
        if rossi and rossi["azione"] == "nuovo":
            self._conferma(c, [self._riga(rossi)])
        elenco = {r["email"]: r for r in self._get(c, "/rup")["rup"]}
        self.assertEqual(elenco["mario.rossi@esempio.it"]["codice_fiscale"], CF_ROSSI)
        self.assertEqual(elenco["mario.rossi@esempio.it"]["data_nascita"], "1970-03-01")
        lettore = self._client_di("lettore")
        r = self._get(lettore, "/rup")
        self.assertFalse(r["riservati_visibili"])
        mario = next(x for x in r["rup"] if x["email"] == "mario.rossi@esempio.it")
        self.assertIsNone(mario["codice_fiscale"])
        self.assertIsNone(mario["data_nascita"])
        self.assertTrue(mario["codice_fiscale_presente"])
        self.assertNotIn(CF_ROSSI, str(r))
        import io

        for percorso in ("/rup/import/anteprima", "/rup/import/conferma"):
            risposta = lettore.post(P + percorso, base_url=ENTE, content_type="multipart/form-data",
                                    data={"file": (io.BytesIO(docx(PARAGRAFI)), "x.docx")})  # fmt: skip
            self.assertEqual(risposta.status_code, 403, percorso)
        risposta = lettore.put(P + f"/rup/{mario['id']}", base_url=ENTE, json={"titolo": "Dott."})
        self.assertEqual(risposta.status_code, 403)
        # modifica a mano (Usa); l'e-mail non si cambia da qui
        m = self._invia(c, "put", f"/rup/{mario['id']}", {"unita_operativa": "U.O. Nuova", "forma": "maschile"})
        self.assertEqual(m["unita_operativa"], "U.O. Nuova")
        self._invia(c, "put", f"/rup/{mario['id']}", {"email": "x@esempio.it"}, 422)
        self._invia(c, "put", f"/rup/{mario['id']}", {"codice_fiscale": CF_SBAGLIATO}, 422)

    def test_6_dati_per_crea_atto(self):
        c = self._client()
        self._invia(c, "put", "/rup/import/impostazioni", {"modello": "{nome}.{cognome}@esempio.it"})
        a = self._anteprima(c)
        bianco = next(r for r in a["righe"] if r["cognome"] == "Bianco")
        riga = self._riga(bianco)
        riga["campi"] = sorted({*riga["campi"], "codice_fiscale", "forma", "luogo_nascita", "data_nascita",
                                "unita_operativa", "nome", "cognome", "titolo"})  # fmt: skip
        self._conferma(c, [riga])
        rup = self._get(c, "/contratti/1/dati-atto")["rup"]
        self.assertEqual(rup["email"], "paolo.bianco@ausl.example.it")
        self.assertEqual(rup["dichiarazione"],
                         f"Il sottoscritto Arch. Paolo Bianco, nato a Cesena il 10/02/1972 codice fiscale {CF_BIANCO},")
        self.assertEqual(rup["servizio"], "in servizio presso l’U.O. Attività tecniche Forlì-Cesena individuato quale")
        self.assertEqual(rup["segnaposto"]["rup_codice_fiscale"], CF_BIANCO)
        self.assertEqual(rup["segnaposto"]["rup_nato"], "nato")
        # chi ha solo «Mostra» su Contratti e niente su Atti non vede il codice fiscale
        lettore = self._client_di("lettore")
        rup = self._get(lettore, "/contratti/1/dati-atto")["rup"]
        self.assertEqual(rup["segnaposto"]["rup_codice_fiscale"], "")
        self.assertNotIn(CF_BIANCO, rup["dichiarazione"])

    def test_7_precompilazione_della_bozza(self):
        from types import SimpleNamespace

        from routers.bozze import _precompila

        modello = SimpleNamespace(definizione_json={"campi": {"rup_dichiarazione": {}, "cig": {}}})
        bozza = SimpleNamespace(valori_json={}, codice_id=None, fase_id=None)
        _precompila(bozza, modello, {"codici": {}, "fasi": {}}, {"cig": "A1"}, None,
                    {"rup_dichiarazione": "Il sottoscritto …", "rup_servizio": "in servizio …"})  # fmt: skip
        self.assertEqual(bozza.valori_json, {"cig": "A1", "rup_dichiarazione": "Il sottoscritto …"})


    def test_8_aggiornamento_da_csv(self):
        """Aggiornamento: chiave nome+cognome dei RUP presenti, che non cambiano; gli altri campi del
        file sovrascrivono; le righe senza corrispondenza non si aggiungono; una sola conferma."""
        c = self._client()
        csv = ("Cognome;Nome;Titolo;U.O.;Sesso\n"
               "VERDI;luca;Geom.;U.O. Manutenzioni città;M\n"
               "Neri;Anna;Arch.;U.O. Altro;F\n").encode("cp1252")  # fmt: skip
        prima = self._sql("SELECT COUNT(*) FROM rup")[0][0]
        a = self._anteprima_file(c, csv, "aggiorna.csv", modalita="aggiornamento")
        self.assertEqual((a["modalita"], a["lettura"]["formato"]), ("aggiornamento", "csv"))
        self.assertIn("Windows-1252", a["lettura"]["dettagli"][0])
        self.assertEqual({x["intestazione"]: x["campo"] for x in a["lettura"]["colonne"]}["U.O."], "unita_operativa")
        righe = {r["cognome"]: r for r in a["righe"]}
        self.assertEqual(righe["Neri"]["azione"], "non_presente")
        verdi = righe["Verdi"]
        self.assertEqual((verdi["azione"], verdi["rup_id"]), ("aggiorna", 2))
        campi = {d["campo"] for d in verdi["differenze"]}
        self.assertNotIn("nome_rup", campi)
        self.assertTrue({"titolo", "unita_operativa", "forma"} <= campi)
        self.assertTrue(all(d["proposta"] for d in verdi["differenze"]))
        self.assertIn("vuoto", a["nota"])
        # una riga nuova in Aggiornamento si rifiuta
        nuova = {"indice": 9, "rup_id": None, "dati": {"nome": "Anna", "cognome": "Neri", "email": "a.neri@esempio.it"}}
        self.assertIn("non si aggiungono", self._conferma(c, [nuova], 422, "aggiornamento")["detail"])
        # anche se il client chiede di cambiare il nome, non cambia
        riga = self._riga(verdi)
        riga["campi"] = [*riga["campi"], "nome_rup"]
        esito = self._conferma(c, [riga], modalita="aggiornamento")
        self.assertEqual((esito["nuovi"], esito["aggiornati"]), (0, 1))
        self.assertEqual(self._sql("SELECT COUNT(*) FROM rup")[0][0], prima)
        self.assertEqual(self._sql("SELECT nome, titolo FROM rup WHERE id = 2")[0], ("Luca Verdi", "Geom."))
        self.assertEqual(self._sql("SELECT unita_operativa, forma, nome, cognome FROM rup_anagrafica WHERE rup_id = 2")[0],
                         ("U.O. Manutenzioni città", "maschile", "Luca", "Verdi"))  # fmt: skip
        # un campo vuoto non cancella: riga con la sola U.O. vuota
        a = self._anteprima_file(c, b"Nome;Cognome;U.O.;Titolo\nLuca;Verdi;;Geom.\n", "x.csv", modalita="aggiornamento")
        self.assertEqual(a["righe"][0]["azione"], "invariato")

    def test_9_email_a_cascata_sui_contratti(self):
        """Il cambio di e-mail di un RUP sposta sulla nuova e-mail anche i suoi contratti."""
        c = self._client()
        contratti = self._sql("SELECT COUNT(*) FROM contratti WHERE lower(rup_email) = 'paolo.bianco@ausl.example.it'")[0][0]
        self.assertGreater(contratti, 0)
        csv = b"Nome,Cognome,E-mail\nPaolo,Bianco,p.bianco@esempio.it\n"
        a = self._anteprima_file(c, csv, "x.csv")  # Importazione: proposta da accettare
        (bianco,) = a["righe"]
        email = next(d for d in bianco["differenze"] if d["campo"] == "email")
        self.assertFalse(email["proposta"])
        self.assertEqual((email["attuale"], email["nuovo"], email["contratti"]),
                         ("paolo.bianco@ausl.example.it", "p.bianco@esempio.it", contratti))  # fmt: skip
        riga = self._riga(bianco, email="p.bianco@esempio.it")
        riga["campi"] = ["email"]
        esito = self._conferma(c, [riga])
        self.assertEqual((esito["email_cambiate"], esito["contratti_aggiornati"]), (1, contratti))
        self.assertEqual(self._sql("SELECT email FROM rup WHERE id = 1")[0][0], "p.bianco@esempio.it")
        self.assertEqual(self._sql("SELECT COUNT(*) FROM contratti WHERE rup_email = 'p.bianco@esempio.it'")[0][0], contratti)
        self.assertEqual(self._sql("SELECT COUNT(*) FROM contratti WHERE lower(rup_email) = 'paolo.bianco@ausl.example.it'")[0][0], 0)
        dettagli = [d for (d,) in self._sql("SELECT dettaglio FROM audit_log WHERE entita = 'contratti.rup' AND azione = 'IMPORTA'")]
        self.assertTrue(any(f'"contratti_aggiornati": {contratti}' in d for d in dettagli), dettagli)
        # i dati per gli atti seguono la nuova e-mail
        self.assertEqual(self._get(c, "/contratti/1/dati-atto")["rup"]["email"], "p.bianco@esempio.it")


    def test_10_ricontrolla_righe_corrette(self):
        """Correzioni al volo nell'anteprima: data scritta a mano, codice fiscale, coerenza; nulla si scrive."""
        c = self._client()
        prima = self._sql("SELECT COUNT(*) FROM rup")[0][0]
        dati = {"nome": "Roberta", "cognome": "Gialli", "forma": "femminile", "luogo_nascita": "Rimini",
                "codice_fiscale": "gllrrt79e64h294y", "unita_operativa": "U.O. Prova", "email": "r.gialli@esempio.it"}  # fmt: skip
        r = self._invia(c, "post", "/rup/import/ricontrolla", {"righe": [
            {"indice": 1, "rup_id": None, "dati": dati, "data_scritta": "24/05/1979"},
            {"indice": 2, "rup_id": None, "dati": {**dati, "codice_fiscale": "GLLRRT79E64H29"}, "data_scritta": "31/02/1979"},
            {"indice": 3, "rup_id": None, "dati": dati, "data_scritta": "25 maggio 1979"},
        ]}, 200)["righe"]  # fmt: skip
        self.assertEqual(r[0]["bloccanti"], [])
        self.assertEqual(r[0]["errori"], 0)
        self.assertEqual(r[0]["dati"]["data_nascita"], "1979-05-24")
        self.assertEqual(r[0]["dati"]["codice_fiscale"], "GLLRRT79E64H294Y")
        self.assertIn("La sottoscritta Roberta Gialli", r[0]["testi"]["dichiarazione"])
        self.assertTrue(any("non esiste" in b for b in r[1]["bloccanti"]), r[1])
        self.assertTrue(any("14 caratteri" in b for b in r[1]["bloccanti"]), r[1])
        self.assertTrue(any("non corrisponde" in a["testo"] for a in r[2]["avvisi"]), r[2])
        self.assertEqual(r[2]["bloccanti"], [])
        self.assertEqual(self._sql("SELECT COUNT(*) FROM rup")[0][0], prima)
        # «Mostra» non basta
        lettore = self._client_di("lettore")
        risposta = lettore.post(P + "/rup/import/ricontrolla", base_url=ENTE, json={"righe": [{"indice": 1, "dati": dati}]})
        self.assertEqual(risposta.status_code, 403)

    def test_x1_amministratore_corregge_nome_ed_email(self):
        """Solo l'amministratore cambia «Nome e cognome» e l'e-mail; i contratti seguono l'e-mail."""
        tecnico, capo = self._client(), self._client_di("capo")
        csv = b"Nome,Cognome,E-mail\nGiulia,Neri,giulia.neri@esempio.it\n"
        a = self._anteprima_file(tecnico, csv, "n.csv")
        self._conferma(tecnico, [self._riga(a["righe"][0])])
        rid = self._sql("SELECT id FROM rup WHERE email = 'giulia.neri@esempio.it'")[0][0]
        self._sql_scrivi(f"UPDATE contratti SET rup_email = 'giulia.neri@esempio.it' WHERE id = 2")
        r = tecnico.put(P + f"/rup/{rid}", base_url=ENTE, json={"email": "g.neri@esempio.it"})
        self.assertEqual(r.status_code, 422, r.get_data(as_text=True))
        self.assertIn("amministratore", r.get_data(as_text=True))
        # nome e cognome separati (Usa): cambia anche il nome della tabella RUP
        self._invia(tecnico, "put", f"/rup/{rid}", {"nome": "Giulia Maria"})
        self.assertEqual(self._sql(f"SELECT nome FROM rup WHERE id = {rid}")[0][0], "Giulia Maria Neri")
        self._invia(capo, "put", f"/rup/{rid}", {"nome_rup": "Giulia M. Neri"})
        self.assertEqual(self._sql(f"SELECT nome FROM rup WHERE id = {rid}")[0][0], "Giulia M. Neri")
        self._invia(capo, "put", f"/rup/{rid}", {"email": "G.Neri@esempio.it"})
        self.assertEqual(self._sql(f"SELECT email FROM rup WHERE id = {rid}")[0][0], "g.neri@esempio.it")
        self.assertEqual(self._sql("SELECT rup_email FROM contratti WHERE id = 2")[0][0], "g.neri@esempio.it")
        # e-mail di un altro RUP: rifiutata, con il suggerimento di unirli
        altra = self._sql("SELECT email FROM rup WHERE id = 1")[0][0]
        r = capo.put(P + f"/rup/{rid}", base_url=ENTE, json={"email": altra})
        self.assertEqual(r.status_code, 422)
        self.assertIn("Unisci RUP", r.get_data(as_text=True))

    def test_x2_unisci_due_rup(self):
        """Stessa persona inserita due volte: resta uno, i contratti dell'altro passano a lui."""
        tecnico, capo = self._client(), self._client_di("capo")
        csv = (b"Nome,Cognome,E-mail,Codice fiscale,Luogo di nascita\n"
               b"Anna,Verdi,anna.verdi@esempio.it,,\n"
               b"Anna Maria,Verdi,annamaria.verdi@esempio.it,VRDNMR80A41C573F,Cesena\n")  # fmt: skip
        a = self._anteprima_file(tecnico, csv, "d.csv")
        self._conferma(tecnico, [self._riga(r) for r in a["righe"] if r["azione"] == "nuovo"])
        tieni = self._sql("SELECT id FROM rup WHERE email = 'anna.verdi@esempio.it'")[0][0]
        doppione = self._sql("SELECT id FROM rup WHERE email = 'annamaria.verdi@esempio.it'")[0][0]
        self._sql_scrivi("UPDATE contratti SET rup_email = 'annamaria.verdi@esempio.it' WHERE id = 3")
        self.assertEqual(tecnico.get(P + f"/rup/unione?tieni={tieni}&doppione={doppione}", base_url=ENTE).status_code, 403)
        v = self._get(capo, "/rup/unione", tieni=tieni, doppione=doppione)
        self.assertEqual((v["doppione"]["contratti"], v["doppione"]["codice_fiscale"]), (1, "VRDNMR80A41C573F"))
        esito = self._invia(capo, "post", f"/rup/{tieni}/unisci",
                            {"doppione_id": doppione, "scelte": {"nome": "doppione", "nome_rup": "doppione"}})  # fmt: skip
        self.assertEqual(esito["contratti_spostati"], 1)
        self.assertEqual(self._sql("SELECT rup_email FROM contratti WHERE id = 3")[0][0], "anna.verdi@esempio.it")
        self.assertEqual(self._sql(f"SELECT nome, attivo FROM rup WHERE id = {tieni}")[0], ("Anna Maria Verdi", 1))
        self.assertEqual(self._sql(f"SELECT attivo FROM rup WHERE id = {doppione}")[0][0], 0)
        elenco = {r["id"]: r for r in self._get(capo, "/rup")["rup"]}
        self.assertEqual((elenco[tieni]["codice_fiscale"], elenco[tieni]["luogo_nascita"], elenco[tieni]["nome"]),
                         ("VRDNMR80A41C573F", "Cesena", "Anna Maria"))  # fmt: skip
        self.assertIsNone(elenco[doppione]["codice_fiscale"])
        self.assertEqual(elenco[doppione]["fonte_import"], f"unito nel RUP id {tieni}")
        r = capo.post(P + f"/rup/{tieni}/unisci", base_url=ENTE, json={"doppione_id": tieni})
        self.assertEqual(r.status_code, 422)

    def _nuovi_rup(self, c, csv: bytes) -> dict[str, int]:
        a = self._anteprima_file(c, csv, "e.csv")
        self._conferma(c, [self._riga(r) for r in a["righe"] if r["azione"] == "nuovo"])
        return {e: i for i, e in self._sql("SELECT id, email FROM rup")}

    def test_x3_colonna_contratti(self):
        """Colonna «Contratti»: contratti correnti con l'e-mail del RUP, tutti i tipi insieme."""
        tecnico = self._client()
        ids = self._nuovi_rup(tecnico, b"Nome,Cognome,E-mail\nCarlo,Gialli,carlo.gialli@esempio.it\n")
        self._sql_scrivi("UPDATE contratti SET rup_email = 'Carlo.Gialli@esempio.it' WHERE id IN (5, 6)")
        self._sql_scrivi("UPDATE contratti SET valido_al = '2020-01-01' WHERE id = 6")  # chiuso: non si conta
        elenco = {r["id"]: r for r in self._get(tecnico, "/rup")["rup"]}
        self.assertEqual(elenco[ids["carlo.gialli@esempio.it"]]["contratti"], 1)
        attesi = dict(self._sql("SELECT lower(rup_email), COUNT(*) FROM contratti WHERE valido_al IS NULL "
                                "AND rup_email IS NOT NULL GROUP BY lower(rup_email)"))  # fmt: skip
        for r in elenco.values():
            self.assertEqual(r["contratti"], attesi.get((r["email"] or "").lower(), 0), r["email"])
        self.assertTrue(all("contratti" in r for r in self._get(self._client_di("lettore"), "/rup")["rup"]))

    def test_x4_elimina_rup(self):
        """Elimina RUP: solo l'amministratore; con contratti serve il RUP a cui riversarli."""
        tecnico, capo = self._client(), self._client_di("capo")
        ids = self._nuovi_rup(tecnico, b"Nome,Cognome,E-mail\nDario,Blu,dario.blu@esempio.it\n"
                                       b"Elena,Rosa,elena.rosa@esempio.it\n")  # fmt: skip
        gialli, blu, rosa = ids["carlo.gialli@esempio.it"], ids["dario.blu@esempio.it"], ids["elena.rosa@esempio.it"]
        # non amministratore: 403, anche per l'anteprima
        self.assertEqual(tecnico.get(P + f"/rup/{blu}/eliminazione", base_url=ENTE).status_code, 403)
        self.assertEqual(tecnico.delete(P + f"/rup/{blu}", base_url=ENTE).status_code, 403)
        self.assertEqual(self._get(capo, f"/rup/{blu}/eliminazione")["da_riversare"], 0)
        # 0 contratti: basta la conferma
        self.assertEqual(self._invia(capo, "delete", f"/rup/{blu}")["contratti_spostati"], 0)
        self.assertEqual(self._sql(f"SELECT COUNT(*) FROM rup WHERE id = {blu}")[0][0], 0)
        self.assertEqual(self._sql(f"SELECT COUNT(*) FROM rup_anagrafica WHERE rup_id = {blu}")[0][0], 0)
        self._invia(capo, "delete", f"/rup/{blu}", stato=404)
        # con contratti (uno corrente, uno chiuso: test_x3)
        v = self._get(capo, f"/rup/{gialli}/eliminazione")
        self.assertEqual((v["contratti"], v["contratti_chiusi"], v["da_riversare"]), (1, 1, 2))
        r = self._invia(capo, "delete", f"/rup/{gialli}", stato=422)
        self.assertIn("riversarli", str(r))
        self._invia(capo, "delete", f"/rup/{gialli}?riversa_a={gialli}", stato=422)
        self._invia(capo, "delete", f"/rup/{gialli}?riversa_a=99999", stato=422)
        self.assertEqual(self._sql(f"SELECT COUNT(*) FROM rup WHERE id = {gialli}")[0][0], 1)
        esito = self._invia(capo, "delete", f"/rup/{gialli}", {"riversa_a": rosa})
        self.assertEqual((esito["contratti_spostati"], esito["riversati_a"]), (2, rosa))
        self.assertEqual(self._sql("SELECT rup_email FROM contratti WHERE id IN (5, 6) ORDER BY id"),
                         [("elena.rosa@esempio.it",), ("elena.rosa@esempio.it",)])  # fmt: skip
        self.assertEqual(self._sql(f"SELECT COUNT(*) FROM rup WHERE id = {gialli}")[0][0], 0)
        self.assertEqual(self._sql(f"SELECT COUNT(*) FROM rup_anagrafica WHERE rup_id = {gialli}")[0][0], 0)
        dettagli = [d for (d,) in self._sql("SELECT dettaglio FROM audit_log WHERE entita = 'contratti.rup' AND azione = 'ELIMINA'")]
        self.assertTrue(any('"contratti_spostati": 2' in d for d in dettagli), dettagli)
        self.assertFalse(any("@" in d for d in dettagli), dettagli)

    def test_x5_unisci_ed_elimina_il_doppione(self):
        """Casella «Elimina il doppione dopo l'unione»: il doppione non resta."""
        tecnico, capo = self._client(), self._client_di("capo")
        ids = self._nuovi_rup(tecnico, b"Nome,Cognome,E-mail\nFranco,Viola,franco.viola@esempio.it\n"
                                       b"Franco Maria,Viola,francomaria.viola@esempio.it\n")  # fmt: skip
        tieni, doppione = ids["franco.viola@esempio.it"], ids["francomaria.viola@esempio.it"]
        self._sql_scrivi("UPDATE contratti SET rup_email = 'francomaria.viola@esempio.it' WHERE id = 4")
        esito = self._invia(capo, "post", f"/rup/{tieni}/unisci", {"doppione_id": doppione, "elimina_doppione": True})
        self.assertEqual((esito["contratti_spostati"], esito["doppione_eliminato"]), (1, True))
        self.assertEqual(self._sql("SELECT rup_email FROM contratti WHERE id = 4")[0][0], "franco.viola@esempio.it")
        self.assertEqual(self._sql(f"SELECT COUNT(*) FROM rup WHERE id = {doppione}")[0][0], 0)
        self.assertEqual(self._sql(f"SELECT COUNT(*) FROM rup_anagrafica WHERE rup_id = {doppione}")[0][0], 0)
        self.assertEqual(self._sql(f"SELECT attivo FROM rup WHERE id = {tieni}")[0][0], 1)

if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    unittest.main()
