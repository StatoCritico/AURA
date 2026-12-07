"""Anagrafica dei RUP e importazione da Word via HTTP (SQLite, tabella `rup` del campione di
common/nocobase/prova.py): anteprima che non scrive nulla, conferma (nuovo, aggiorna solo i campi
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
        cls.app.state.settings = cls.app.state.settings.model_copy(update={"chiave_cifratura": "chiave-di-prova-rup"})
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
            for voce in G.foglie_di("contratti"):
                gv = await db.get(GruppoVoce, (visitatori.id, voce))
                if gv is None:
                    db.add(GruppoVoce(gruppo_id=visitatori.id, voce=voce, permesso=G.MOSTRA))
                else:
                    gv.permesso = G.MOSTRA
            u = User(ente_id=ente.id, username="lettore", origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                     ruoli=[Ruolo.REDATTORE])  # fmt: skip
            G.assegna(u, visitatori)
            db.add(u)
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

    def _conferma(self, c, righe, stato=200):
        return self._invia(c, "post", "/rup/import/conferma", {"file": "Elenco RUP.docx", "righe": righe}, stato)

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
        self.assertEqual(bianco["email"]["proposta"], "paolo.bianco@auslromagna.it")  # quella dei contratti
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
                         ("Arch.", "paolo.bianco@auslromagna.it", 1))  # fmt: skip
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
                                                        "email": "luca.soprani@auslromagna.it"}}  # fmt: skip
        self.assertIn("già di un altro RUP", self._conferma(c, [doppia], 422)["detail"])
        # l'e-mail usata dai contratti non si cambia
        cambia = {"indice": 1, "rup_id": 1, "dati": {"nome": "Paolo", "cognome": "Bianco", "email": "p.bianco@esempio.it"},
                  "campi": ["email"]}  # fmt: skip
        self.assertIn("contratti", self._conferma(c, [cambia], 422)["detail"])
        # file non Word
        import io

        r = c.post(P + "/rup/import/anteprima", base_url=ENTE, content_type="multipart/form-data",
                   data={"file": (io.BytesIO(b"testo"), "rup.txt")})  # fmt: skip
        self.assertEqual(r.status_code, 415)
        r = c.post(P + "/rup/import/anteprima", base_url=ENTE, content_type="multipart/form-data",
                   data={"file": (io.BytesIO(b"non zip"), "rup.docx")})  # fmt: skip
        self.assertEqual(r.status_code, 422)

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
        self.assertEqual(rup["email"], "paolo.bianco@auslromagna.it")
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


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    unittest.main()
