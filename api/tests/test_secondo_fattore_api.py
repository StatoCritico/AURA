"""AURA S1 – secondo fattore TOTP obbligatorio per gli amministratori (e per nessun altro):
accesso locale, Active Directory (finta) e Keycloak (realm finto), attivazione obbligatoria con
il codice QR e i 10 codici di recupero, verifica del codice (giusto, sbagliato, già usato), codici
di recupero monouso, token intermedio (scaduto, usato per altre API), sessioni senza il secondo
fattore, cambio di gruppo, rigenerazione dei codici, azzeramento (Amministrazione e enti.py),
blocco dei tentativi, SECONDO_FATTORE_AMMINISTRATORI=false.
    cd api/tests && python test_secondo_fattore_api.py
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

import httpx  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

import test_aura_amministrazione_api as aa  # noqa: E402  (AD e Keycloak finti)
from auth import password as pw  # noqa: E402
from common import secondo_fattore as SF  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import AuditLog, Base, Ente, EnteDominio, Modulo, Ruolo, SecondoFattore, User  # noqa: E402

A = "http://aura.ausl.example.it"
PASSWORD = "Password-di-prova-1"
PASSWORD_ADMIN = "Password-admin-lunga-1"
ISSUER = "https://sso.example.it/realms/ausl"
ME = "/api/v1/auth/me"
SFP = "/api/v1/auth/secondo-fattore"
COOKIE_SF = "aura_secondo_fattore"
COOKIE_SESSIONE = "atti_pa_token"
ADMIN = ["admin", "admin2", "admin3", "admin4", "admin5", "admin6", "admin7"]


def _cookie(risposta, nome: str) -> str | None:
    for intestazione in risposta.headers.getlist("Set-Cookie"):
        chiave, _, resto = intestazione.partition("=")
        if chiave == nome:
            return resto.split(";", 1)[0]
    return None


class SecondoFattoreApi(unittest.TestCase):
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
                a = Ente(codice="ausl", nome="AUSL della Romagna", moduli_json=list(Modulo.TUTTI), dati_json={},
                         ldap_json={"url": "ldaps://dc.ausl.local", "dominio": "ausl.local", "base_dn": "DC=ausl,DC=local"})  # fmt: skip
                db.add(a)
                await db.flush()
                db.add(EnteDominio(dominio="aura.ausl.example.it", ente_id=a.id))
                for nome in ADMIN:
                    db.add(User(ente_id=a.id, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD_ADMIN),
                                ruoli=[Ruolo.ADMIN]))  # fmt: skip
                db.add(User(ente_id=a.id, username="mario", origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                            ruoli=[Ruolo.REDATTORE]))  # fmt: skip
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        comuni = dict(_env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False,
                      llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name,
                      chiave_cifratura="c" * 32, keycloak_issuer=ISSUER, keycloak_client_id="aura",
                      keycloak_client_secret="segreto-ambiente")  # fmt: skip
        cls.settings = Settings(**comuni)
        cls.app = create_app(cls.settings, authenticator=aa.AdFinto)
        cls.kc = aa.KeycloakFinto(ISSUER, "aura", "segreto-ambiente")
        cls.app.state.oidc_http = httpx.AsyncClient(transport=httpx.MockTransport(cls.kc))
        # la stessa installazione con SECONDO_FATTORE_AMMINISTRATORI=false
        cls.app_spenta = create_app(Settings(**comuni, secondo_fattore_amministratori=False), authenticator=aa.AdFinto)
        # orologio dei codici: avanza di un passo (30 s) a ogni codice generato dai test
        cls.adesso = 1_800_000_000.0
        cls.orologio = mock.patch.object(SF, "orologio", lambda: cls.adesso)
        cls.orologio.start()

    @classmethod
    def tearDownClass(cls):
        cls.orologio.stop()
        cls.cartella.cleanup()

    # --- aiuti ---------------------------------------------------------------------------

    def _ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True)[:500])
        return r.get_json()

    def _avanza(self, passi=1):
        type(self).adesso += SF.PERIODO * passi

    def _codice(self, segreto: str) -> str:
        """Codice del passo successivo (l'orologio avanza: i codici non si ripetono)."""
        self._avanza()
        return SF.codice(segreto, SF.passo(self.adesso))

    def _login(self, username, password=PASSWORD_ADMIN, modo="locale", app=None, atteso=200):
        c = (app or self.app).test_client()
        r = c.post("/api/v1/auth/login", base_url=A, json={"username": username, "password": password, "modo": modo})
        return c, self._ok(r, atteso), r

    def _attiva(self, c) -> tuple[str, dict]:
        """Attivazione obbligatoria completata: segreto e risposta (sessione e codici)."""
        dati = self._ok(c.post(f"{SFP}/attivazione", base_url=A))
        segreto = dati["segreto"].replace(" ", "")
        return segreto, self._ok(c.post(f"{SFP}/attivazione/conferma", base_url=A, json={"codice": self._codice(segreto)}))

    def _riga(self, username) -> SecondoFattore | None:
        async def leggi():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                u = await db.scalar(select(User).where(User.username == username))
                riga = await db.get(SecondoFattore, u.id) if u else None
            await motore.dispose()
            return riga

        return asyncio.run(leggi())

    def _admin_con_fattore(self, username):
        """Amministratore che ha già attivato il secondo fattore: client con la sessione e segreto."""
        c, dati, _ = self._login(username)
        if dati["secondo_fattore"]["attivazione"]:
            segreto, _ = self._attiva(c)
            return c, segreto
        raise AssertionError("secondo fattore già attivo: usare un altro amministratore")

    def _keycloak(self, c=None):
        c = c or self.app.test_client()
        r = c.get("/api/v1/auth/oidc/inizia", base_url=A)
        self.assertEqual(r.status_code, 302, r.get_data(as_text=True))
        q = parse_qs(urlparse(r.location).query)
        codice = self.kc.autorizza(r.location)
        return c, c.get(f"/api/v1/auth/oidc/callback?code={codice}&state={q['state'][0]}", base_url=A)

    # --- test ----------------------------------------------------------------------------

    def test_non_amministratore_entra_come_prima(self):
        c, dati, r = self._login("mario", PASSWORD)
        self.assertNotIn("secondo_fattore", dati)
        self.assertEqual(dati["utente"]["username"], "mario")
        self.assertIsNone(_cookie(r, COOKIE_SF))
        self._ok(c.get(ME, base_url=A))
        self.assertFalse(self._ok(c.get(SFP, base_url=A))["obbligatorio"])
        self.assertIsNone(self._riga("mario"))

    def test_attivazione_obbligatoria_e_verifica(self):
        c, dati, r = self._login("admin")
        # niente sessione: solo il token intermedio, nel suo cookie
        self.assertEqual(dati["secondo_fattore"], {"richiesto": True, "attivazione": True, "username": "admin",
                                                   "scadenza_minuti": 5})  # fmt: skip
        self.assertNotIn("utente", dati)
        self.assertNotIn("token", dati)
        self.assertIsNone(_cookie(r, COOKIE_SESSIONE))
        self.assertIn(f"Path={SFP}", next(h for h in r.headers.getlist("Set-Cookie") if h.startswith(COOKIE_SF)))
        self.assertEqual(c.get(ME, base_url=A).status_code, 401)
        stato = self._ok(c.get(f"{SFP}/stato", base_url=A))
        self.assertEqual((stato["richiesto"], stato["attivazione"], stato["modo"]), (True, True, "locale"))
        # senza attivazione non si verifica niente
        self.assertEqual(c.post(f"{SFP}/verifica", base_url=A, json={"codice": "123456"}).status_code, 409)
        # attivazione: QR, chiave per l'inserimento manuale, emittente «AURA – <ente>»
        att = self._ok(c.post(f"{SFP}/attivazione", base_url=A))
        self.assertEqual(att["emittente"], "AURA – AUSL della Romagna")
        self.assertEqual(att["account"], "admin")
        self.assertTrue(att["uri"].startswith("otpauth://totp/"))
        self.assertTrue(att["qr_png"].startswith("iVBORw0KGgo"))  # PNG in base64
        segreto = att["segreto"].replace(" ", "")
        self.assertIn(f"secret={segreto}", att["uri"])
        # ricaricando la pagina il segreto proposto resta lo stesso (il QR già inquadrato vale)
        self.assertEqual(self._ok(c.post(f"{SFP}/attivazione", base_url=A))["segreto"], att["segreto"])
        riga = self._riga("admin")
        self.assertIsNone(riga.attivato_il)
        self.assertNotIn(segreto, riga.segreto_cifrato)  # salvato cifrato
        # codice sbagliato: rifiutato (e contato nei tentativi)
        self.assertEqual(c.post(f"{SFP}/attivazione/conferma", base_url=A, json={"codice": "000000"}).status_code, 422)
        codice = self._codice(segreto)
        dati = self._ok(c.post(f"{SFP}/attivazione/conferma", base_url=A, json={"codice": codice}))
        self.assertEqual(dati["utente"]["username"], "admin")
        self.assertEqual(len(dati["codici_recupero"]), 10)
        self.assertTrue(all(cr in dati["testo_codici"] for cr in dati["codici_recupero"]))
        self._ok(c.get(ME, base_url=A))  # dentro
        riga = self._riga("admin")
        self.assertIsNotNone(riga.attivato_il)
        self.assertEqual(len(riga.codici_recupero), 10)
        self.assertFalse(set(dati["codici_recupero"]) & set(riga.codici_recupero))  # solo le impronte
        mio = self._ok(c.get(SFP, base_url=A))
        self.assertTrue(mio["obbligatorio"] and mio["attivo"] and mio["attivato_il"])
        self.assertEqual(mio["codici_rimasti"], 10)
        # il token intermedio non vale più (token_version cresciuta)
        self.assertFalse(self._ok(c.get(f"{SFP}/stato", base_url=A))["richiesto"])

        # accesso successivo: codice a 6 cifre
        c2, dati, _ = self._login("admin")
        self.assertFalse(dati["secondo_fattore"]["attivazione"])
        self.assertEqual(c2.post(f"{SFP}/attivazione", base_url=A).status_code, 409)  # già attivo
        self.assertEqual(c2.post(f"{SFP}/verifica", base_url=A, json={"codice": "999999"}).status_code, 422)
        self.assertEqual(c2.post(f"{SFP}/verifica", base_url=A, json={"codice": codice}).status_code, 422)  # già usato
        nuovo = self._codice(segreto)
        dati = self._ok(c2.post(f"{SFP}/verifica", base_url=A, json={"codice": f"{nuovo[:3]} {nuovo[3:]}"}))
        self.assertEqual(dati["utente"]["username"], "admin")
        self._ok(c2.get(ME, base_url=A))
        # lo stesso codice non vale per un altro accesso
        c3, _, _ = self._login("admin")
        self.assertEqual(c3.post(f"{SFP}/verifica", base_url=A, json={"codice": nuovo}).status_code, 422)
        # finestra di ±1 passo: il codice del passo precedente (non ancora usato) vale
        self._avanza(3)
        vecchio = SF.codice(segreto, SF.passo(self.adesso) - 1)
        self._ok(c3.post(f"{SFP}/verifica", base_url=A, json={"codice": vecchio}))
        # registro: attivazione e accessi con il secondo fattore, tentativi falliti
        registro = self._registro("admin")
        self.assertIn("SECONDO_FATTORE_ATTIVATO", [a for a, _ in registro])
        self.assertIn({"modo": "locale", "secondo_fattore": "codice"}, [d for a, d in registro if a == "LOGIN"])
        self.assertGreaterEqual(sum(1 for a, d in registro if a == "FALLITO" and d["motivo"] == "secondo_fattore"), 3)

    def _registro(self, username) -> list[tuple[str, dict]]:
        async def leggi():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                u = await db.scalar(select(User).where(User.username == username))
                righe = (await db.scalars(select(AuditLog).where(
                    (AuditLog.user_id == u.id) | (AuditLog.entita_id == username)).order_by(AuditLog.id))).all()  # fmt: skip
            await motore.dispose()
            return [(r.azione, r.dettaglio or {}) for r in righe]

        return asyncio.run(leggi())

    def test_codici_di_recupero_monouso_e_rigenerati(self):
        c, dati, _ = self._login("admin2")
        segreto, attivato = self._attiva(c)
        codici = attivato["codici_recupero"]
        c2, _, _ = self._login("admin2")
        dati = self._ok(c2.post(f"{SFP}/verifica", base_url=A, json={"codice": codici[0].lower()}))
        self.assertEqual(dati["codici_recupero_rimasti"], 9)
        self._ok(c2.get(ME, base_url=A))
        c3, _, _ = self._login("admin2")
        self.assertEqual(c3.post(f"{SFP}/verifica", base_url=A, json={"codice": codici[0]}).status_code, 422)
        self.assertEqual(self._ok(c2.get(SFP, base_url=A))["codici_rimasti"], 9)
        # nuovi codici dal menu utente: serve un codice dell'app; i vecchi non valgono più
        r = c2.post(f"{SFP}/codici-recupero", base_url=A, json={"codice": "111111"})
        self.assertEqual(r.status_code, 422)  # la sessione resta
        self._ok(c2.get(ME, base_url=A))
        nuovi = self._ok(c2.post(f"{SFP}/codici-recupero", base_url=A, json={"codice": self._codice(segreto)}))
        self.assertEqual(len(nuovi["codici_recupero"]), 10)
        self.assertEqual(nuovi["codici_rimasti"], 10)
        self.assertFalse(set(nuovi["codici_recupero"]) & set(codici))
        self.assertEqual(c3.post(f"{SFP}/verifica", base_url=A, json={"codice": codici[1]}).status_code, 422)
        self._ok(c3.post(f"{SFP}/verifica", base_url=A, json={"codice": nuovi["codici_recupero"][5]}))
        # chi non ha il secondo fattore non rigenera niente
        m, _, _ = self._login("mario", PASSWORD)
        self.assertEqual(m.post(f"{SFP}/codici-recupero", base_url=A, json={"codice": "123456"}).status_code, 409)

    def test_token_intermedio(self):
        c, _, r = self._login("admin3")
        intermedio = _cookie(r, COOKIE_SF)
        self.assertTrue(intermedio)
        # usato per altre API: non è una sessione (né come Bearer né come cookie di sessione)
        anonimo = self.app.test_client()
        self.assertEqual(anonimo.get(ME, base_url=A, headers={"Authorization": f"Bearer {intermedio}"}).status_code, 401)
        anonimo.set_cookie(COOKIE_SESSIONE, intermedio, domain="aura.ausl.example.it", path="/api")
        self.assertEqual(anonimo.get(ME, base_url=A).status_code, 401)
        self.assertEqual(c.get("/api/v1/amministrazione/utenti", base_url=A).status_code, 401)
        self.assertEqual(c.get(SFP, base_url=A).status_code, 401)
        # e un token di sessione non vale come token intermedio
        _, dati_mario, _ = self._login("mario", PASSWORD)
        falso = self.app.test_client()
        falso.set_cookie(COOKIE_SF, dati_mario["token"], domain="aura.ausl.example.it", path=SFP)
        self.assertEqual(falso.post(f"{SFP}/attivazione", base_url=A).status_code, 401)
        # da un altro dominio non vale
        altro = self.app.test_client()
        altro.set_cookie(COOKIE_SF, intermedio, domain="altro.example.it", path=SFP)
        self.assertEqual(altro.post(f"{SFP}/attivazione", base_url="http://altro.example.it").status_code, 401)
        # scaduto (5 minuti)
        from auth import secondo_fattore as sf

        with mock.patch.object(sf, "DURATA_MINUTI", -1):
            scaduto, _, _ = self._login("admin3")
        self.assertEqual(scaduto.post(f"{SFP}/attivazione", base_url=A).status_code, 401)
        self.assertFalse(self._ok(scaduto.get(f"{SFP}/stato", base_url=A))["richiesto"])
        # «Torna all'accesso»: il cookie si cancella
        self._ok(c.post(f"{SFP}/annulla", base_url=A), 204)
        self.assertEqual(c.post(f"{SFP}/attivazione", base_url=A).status_code, 401)

    def test_sessione_senza_secondo_fattore_rifiutata(self):
        """Sessione di un amministratore aperta senza secondo fattore (prima dell'aggiornamento):
        non vale; con la funzione spenta sì."""
        from auth.token import crea_token

        async def admin():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                u = await db.scalar(select(User).where(User.username == "admin4"))
            await motore.dispose()
            return u

        u = asyncio.run(admin())
        vecchia = crea_token(u, self.settings)
        c = self.app.test_client()
        self.assertEqual(c.get(ME, base_url=A, headers={"Authorization": f"Bearer {vecchia}"}).status_code, 401)
        c = self.app_spenta.test_client()
        self._ok(c.get(ME, base_url=A, headers={"Authorization": f"Bearer {vecchia}"}))

    def test_funzione_spenta(self):
        c, dati, r = self._login("admin5", app=self.app_spenta)
        self.assertNotIn("secondo_fattore", dati)
        self.assertEqual(dati["utente"]["username"], "admin5")
        self.assertIsNone(_cookie(r, COOKIE_SF))
        self._ok(c.get(ME, base_url=A))
        self.assertFalse(self._ok(c.get(SFP, base_url=A))["obbligatorio"])

    def test_blocco_dei_tentativi(self):
        c, _, _ = self._login("admin6")
        self._ok(c.post(f"{SFP}/attivazione", base_url=A))
        for _ in range(5):
            self.assertEqual(c.post(f"{SFP}/attivazione/conferma", base_url=A, json={"codice": "000000"}).status_code, 422)
        self.assertEqual(c.post(f"{SFP}/attivazione/conferma", base_url=A, json={"codice": "000000"}).status_code, 429)
        # il blocco vale anche per la password
        self._login("admin6", atteso=429)

    def test_active_directory_cambio_di_gruppo_e_azzeramento(self):
        # utente AD nuovo: Visitatori, entra come prima
        rossi, dati, _ = self._login("rossi", "ad-ok", modo="ldap")
        self.assertNotIn("secondo_fattore", dati)
        self._ok(rossi.get(ME, base_url=A))
        # l'amministratore lo mette in Admin: la sua sessione non vale più, al prossimo accesso attiva
        admin, _ = self._admin_con_fattore("admin7")
        gruppi = {g["codice"]: g for g in self._ok(admin.get("/api/v1/amministrazione/gruppi", base_url=A))["gruppi"]}
        utenti = {u["username"]: u for u in self._ok(admin.get("/api/v1/amministrazione/utenti", base_url=A))}
        self._ok(admin.put(f"/api/v1/amministrazione/utenti/{utenti['rossi']['id']}/gruppo", base_url=A,
                           json={"gruppo_id": gruppi["ADMIN"]["id"]}))  # fmt: skip
        self.assertEqual(rossi.get(ME, base_url=A).status_code, 401)
        rossi, dati, _ = self._login("rossi", "ad-ok", modo="ldap")
        self.assertEqual(dati["secondo_fattore"]["attivazione"], True)
        segreto, _ = self._attiva(rossi)
        self._ok(rossi.get(ME, base_url=A))
        self.assertEqual(self._registro("rossi")[-1], ("LOGIN", {"modo": "ldap", "secondo_fattore": "attivazione"}))
        # Amministrazione → Organizzazione → Utenti: chi ha il secondo fattore; azzeramento di un altro amministratore
        elenco = self._ok(admin.get("/api/v1/amministrazione/secondo-fattore", base_url=A))
        self.assertTrue(elenco["obbligatorio"])
        self.assertIn(utenti["rossi"]["id"], elenco["utenti"])
        io = self._ok(admin.get(ME, base_url=A))
        self.assertEqual(admin.delete(f"/api/v1/amministrazione/secondo-fattore/{io['id']}", base_url=A).status_code, 409)
        self.assertEqual(rossi.delete(f"/api/v1/amministrazione/secondo-fattore/{utenti['mario']['id']}", base_url=A).status_code, 404)
        m, _, _ = self._login("mario", PASSWORD)
        self.assertEqual(m.delete(f"/api/v1/amministrazione/secondo-fattore/{utenti['rossi']['id']}", base_url=A).status_code, 403)
        self._ok(admin.delete(f"/api/v1/amministrazione/secondo-fattore/{utenti['rossi']['id']}", base_url=A), 204)
        self.assertEqual(rossi.get(ME, base_url=A).status_code, 401)  # sessioni chiuse
        self.assertIsNone(self._riga("rossi"))
        self.assertIn(("SECONDO_FATTORE_AZZERATO", {"username": "rossi"}),
                      [(a, d) for a, d in self._registro("admin7")])  # fmt: skip
        rossi, dati, _ = self._login("rossi", "ad-ok", modo="ldap")
        self.assertTrue(dati["secondo_fattore"]["attivazione"])  # da attivare di nuovo
        segreto, _ = self._attiva(rossi)
        # torna in Visitatori: non è più obbligato, il segreto resta
        self._ok(admin.put(f"/api/v1/amministrazione/utenti/{utenti['rossi']['id']}/gruppo", base_url=A,
                           json={"gruppo_id": None}))  # fmt: skip
        rossi, dati, _ = self._login("rossi", "ad-ok", modo="ldap")
        self.assertNotIn("secondo_fattore", dati)
        self.assertIsNotNone(self._riga("rossi").attivato_il)

    def test_keycloak(self):
        c, r = self._keycloak()
        self.assertEqual((r.status_code, r.location), (302, "/"))
        self.assertTrue(_cookie(r, COOKIE_SESSIONE))  # utente nuovo in Visitatori: come prima
        lbianchi = self._ok(c.get(ME, base_url=A))
        # diventa amministratore (con la funzione spenta per chi lo sposta: qui conta solo lui)
        admin, _, _ = self._login("admin4", app=self.app_spenta)
        gruppi = {g["codice"]: g for g in self._ok(admin.get("/api/v1/amministrazione/gruppi", base_url=A))["gruppi"]}
        self._ok(admin.put(f"/api/v1/amministrazione/utenti/{lbianchi['id']}/gruppo", base_url=A,
                           json={"gruppo_id": gruppi["ADMIN"]["id"]}))  # fmt: skip
        c, r = self._keycloak()
        self.assertEqual((r.status_code, r.location), (302, "/"))
        self.assertIsNone(_cookie(r, COOKIE_SESSIONE))  # niente sessione
        self.assertTrue(_cookie(r, COOKIE_SF))
        self.assertEqual(c.get(ME, base_url=A).status_code, 401)
        stato = self._ok(c.get(f"{SFP}/stato", base_url=A))
        self.assertEqual((stato["richiesto"], stato["attivazione"], stato["modo"], stato["username"]),
                         (True, True, "keycloak", "lbianchi"))  # fmt: skip
        segreto, dati = self._attiva(c)
        self.assertEqual(dati["utente"]["username"], "lbianchi")
        self._ok(c.get(ME, base_url=A))
        # accesso successivo con Keycloak: codice
        c, r = self._keycloak()
        self.assertFalse(self._ok(c.get(f"{SFP}/stato", base_url=A))["attivazione"])
        self._ok(c.post(f"{SFP}/verifica", base_url=A, json={"codice": self._codice(segreto)}))
        self._ok(c.get(ME, base_url=A))

    def test_cambio_password_mantiene_la_sessione(self):
        """Con la password iniziale da cambiare: prima il secondo fattore, poi il cambio, e la
        nuova sessione resta valida."""
        async def da_cambiare():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                e = await db.scalar(select(Ente))
                db.add(User(ente_id=e.id, username="nuovoadmin", origine="LOCALE", ruoli=[Ruolo.ADMIN],
                            password_hash=pw.calcola(PASSWORD_ADMIN), cambio_password=True))  # fmt: skip
                await db.commit()
            await motore.dispose()

        asyncio.run(da_cambiare())
        c, _, _ = self._login("nuovoadmin")
        _, dati = self._attiva(c)
        self.assertTrue(dati["utente"]["cambio_password"])
        r = c.put("/api/v1/auth/password", base_url=A, json={"attuale": PASSWORD_ADMIN, "nuova": "Nuova-password-admin-2"})
        self._ok(r)
        self._ok(c.get(ME, base_url=A))
        self._ok(c.get("/api/v1/amministrazione/gruppi", base_url=A))

    def test_enti_py_azzera_secondo_fattore(self):
        def enti(*argomenti, esito=0):
            r = subprocess.run(
                [sys.executable, str(RADICE / "deploy" / "enti.py"), *argomenti],
                env={**os.environ, "DATABASE_URL": self.url}, capture_output=True, text=True, cwd=self.cartella.name,
            )  # fmt: skip
            self.assertEqual(r.returncode, esito, r.stderr)
            return r.stdout

        c, _ = self._admin_con_fattore("admin5")
        self._ok(c.get(ME, base_url=A))
        self.assertIn("azzerato", enti("azzera-secondo-fattore", "ausl", "admin5"))
        self.assertIsNone(self._riga("admin5"))
        self.assertEqual(c.get(ME, base_url=A).status_code, 401)  # sessioni chiuse
        self.assertIn("niente da azzerare", enti("azzera-secondo-fattore", "ausl", "admin5"))
        enti("azzera-secondo-fattore", "ausl", "nessuno", esito=1)
        enti("azzera-secondo-fattore", "inesistente", esito=1)
        _, dati, _ = self._login("admin5")
        self.assertTrue(dati["secondo_fattore"]["attivazione"])


if __name__ == "__main__":
    unittest.main()
