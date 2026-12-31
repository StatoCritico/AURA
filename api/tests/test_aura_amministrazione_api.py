"""AURA – amministrazione: gruppi e permessi delle voci, utenti spostati tra i gruppi,
Active Directory e Keycloak (primo accesso in Visitatori), richiede_voce per gli altri
router, strutture a tre colonne (eliminazione con utenti, CSV), percorsi dell'archivio.
    cd api/tests && python test_aura_amministrazione_api.py
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

import httpx  # noqa: E402
import jwt  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from auth.ldap import UtenteAD  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, Modulo, Ruolo, User  # noqa: E402

A = "http://aura.ausl.example.it"  # Keycloak dall'ambiente (KEYCLOAK_*), AD configurato
B = "http://aura.altro.example.it"  # Keycloak configurato dall'amministratore
PASSWORD = "Password-di-prova-1"
PASSWORD_ADMIN = "Password-admin-lunga-1"
ISSUER = "https://sso.example.it/realms/ausl"
ISSUER_B = "https://sso.altro.example.it/realms/ente"


class AdFinto:
    """Active Directory simulata: accetta solo la password "ad-ok"."""

    def __init__(self, config):
        self.config = config

    def autentica(self, username, password):
        if password != "ad-ok":
            return None
        return UtenteAD(username=username.lower(), nome_completo="Mario Rossi", email=f"{username}@ausl.example.it",
                        gruppi=["CN=Dipendenti,OU=Gruppi,DC=ausl,DC=local"])  # fmt: skip


class KeycloakFinto:
    """Realm di Keycloak in memoria (discovery, JWKS, token, userinfo) per httpx.MockTransport."""

    def __init__(self, issuer: str, client_id: str, segreto: str | None):
        self.issuer, self.client_id, self.segreto = issuer, client_id, segreto
        self.chiave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.codici: dict[str, dict] = {}  # code -> {challenge, nonce, claims}
        self.claims = {"preferred_username": "lbianchi", "email": "luca.bianchi@ausl.example.it", "name": "Luca Bianchi"}

    def jwks(self) -> dict:
        k = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.chiave.public_key()))
        return {"keys": [{**k, "kid": "k1", "use": "sig", "alg": "RS256"}]}

    def autorizza(self, url: str) -> str:
        """Simula il login sulla pagina di Keycloak: restituisce il codice per il callback."""
        q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        assert q["client_id"] == self.client_id and q["code_challenge_method"] == "S256"
        codice = f"codice-{len(self.codici)}"
        self.codici[codice] = {"challenge": q["code_challenge"], "nonce": q["nonce"], "redirect_uri": q["redirect_uri"]}
        return codice

    def __call__(self, richiesta: httpx.Request) -> httpx.Response:
        url = str(richiesta.url)
        if not url.startswith(self.issuer):
            return httpx.Response(404)
        percorso = url[len(self.issuer):]
        if percorso == "/.well-known/openid-configuration":
            return httpx.Response(200, json={
                "issuer": self.issuer,
                "authorization_endpoint": f"{self.issuer}/protocol/openid-connect/auth",
                "token_endpoint": f"{self.issuer}/protocol/openid-connect/token",
                "userinfo_endpoint": f"{self.issuer}/protocol/openid-connect/userinfo",
                "jwks_uri": f"{self.issuer}/protocol/openid-connect/certs",
                "code_challenge_methods_supported": ["plain", "S256"],
            })  # fmt: skip
        if percorso == "/protocol/openid-connect/certs":
            return httpx.Response(200, json=self.jwks())
        if percorso == "/protocol/openid-connect/userinfo":
            return httpx.Response(200, json={"sub": "u-1", "groups": ["/aura"]})
        if percorso == "/protocol/openid-connect/token":
            dati = {k: v[0] for k, v in parse_qs(richiesta.content.decode()).items()}
            c = self.codici.pop(dati.get("code"), None)
            if c is None or dati.get("client_id") != self.client_id or dati.get("client_secret") != self.segreto:
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Code not valid"})
            sfida = base64.urlsafe_b64encode(hashlib.sha256(dati["code_verifier"].encode()).digest()).rstrip(b"=").decode()
            if sfida != c["challenge"] or dati.get("redirect_uri") != c["redirect_uri"]:
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "PKCE verification failed"})
            ora = int(time.time())
            id_token = jwt.encode(
                {"iss": self.issuer, "aud": self.client_id, "sub": "u-1", "iat": ora, "exp": ora + 300,
                 "nonce": c["nonce"], **self.claims},
                self.chiave, algorithm="RS256", headers={"kid": "k1"},
            )  # fmt: skip
            return httpx.Response(200, json={"id_token": id_token, "access_token": "at", "token_type": "Bearer"})
        return httpx.Response(404)


class AuraAmministrazione(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from flask import Blueprint

        from auth.gruppi import richiede_voce
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.archivio = Path(cls.cartella.name) / "CONTRATTI"
        cls.archivio.mkdir()
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(cls.archivio)
        url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore) as db:
                a = Ente(codice="ausl", nome="AUSL", moduli_json=list(Modulo.TUTTI), dati_json={},
                         ldap_json={"url": "ldaps://dc.ausl.local", "dominio": "ausl.local", "base_dn": "DC=ausl,DC=local",
                                    "gruppi": {"REDATTORE": "ATTI-PA-Redattori"}})  # fmt: skip
                b = Ente(codice="altro", nome="Altro", moduli_json=list(Modulo.TUTTI), dati_json={})
                db.add_all([a, b])
                await db.flush()
                db.add_all([
                    EnteDominio(dominio="aura.ausl.example.it", ente_id=a.id),
                    EnteDominio(dominio="aura.altro.example.it", ente_id=b.id),
                    User(ente_id=a.id, username="admin", origine="LOCALE",
                         password_hash=pw.calcola(PASSWORD_ADMIN), ruoli=[Ruolo.ADMIN]),
                    User(ente_id=b.id, username="admin", origine="LOCALE",
                         password_hash=pw.calcola(PASSWORD_ADMIN), ruoli=[Ruolo.ADMIN]),
                ])  # fmt: skip
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            secondo_fattore_amministratori=False,  # AURA S1: accesso degli admin con la sola password
            _env_file=None, database_url=url, jwt_secret="x" * 40, cookie_secure=False, llm_provider="ollama",
            llm_model="prova", archivio_dir=cls.cartella.name, chiave_cifratura="c" * 32,
            keycloak_issuer=ISSUER, keycloak_client_id="aura", keycloak_client_secret="segreto-ambiente",
        )  # fmt: skip
        cls.app = create_app(settings, authenticator=AdFinto)
        cls.kc = KeycloakFinto(ISSUER, "aura", "segreto-ambiente")
        cls.kc_b = KeycloakFinto(ISSUER_B, "aura-b", "segreto-b")
        cls.app.state.oidc_http = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda r: (cls.kc_b if str(r.url).startswith(ISSUER_B) else cls.kc)(r)))

        # un router di un altro modulo che usa richiede_voce
        prova = Blueprint("prova_voci", __name__, url_prefix="/api/v1/prova")

        @prova.get("/contratti")
        @richiede_voce("contratti", "mostra")
        async def leggi():
            return {"ok": True}

        @prova.post("/contratti")
        @richiede_voce("contratti", "usa")
        async def scrivi():
            return {"ok": True}

        @prova.post("/contratti/<scheda>")
        @richiede_voce("contratti", "usa", scheda=lambda kw: kw.get("scheda"))
        async def scrivi_scheda(scheda):
            return {"ok": scheda}

        cls.app.register_blueprint(prova)
        cls.url = url

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        cls.cartella.cleanup()

    # --- aiuti ---------------------------------------------------------------------------

    def _login(self, base, username, password=PASSWORD_ADMIN, modo="locale", atteso=200):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=base, json={"username": username, "password": password, "modo": modo})
        self.assertEqual(r.status_code, atteso, r.get_data(as_text=True)[:300])
        return c, r.get_json()

    def _ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True)[:500])
        return r.get_json()

    def _gruppi(self, c, base=A):
        return {g["codice"]: g for g in self._ok(c.get("/api/v1/amministrazione/gruppi", base_url=base))["gruppi"]}

    def _utente(self, c, username, base=A):
        return next(u for u in self._ok(c.get("/api/v1/amministrazione/utenti", base_url=base)) if u["username"] == username)

    def _keycloak(self, base=A, kc=None):
        """Accesso completo con Keycloak: inizia -> (login su Keycloak) -> callback."""
        kc = kc or self.kc
        c = self.app.test_client()
        r = c.get("/api/v1/auth/oidc/inizia", base_url=base)
        self.assertEqual(r.status_code, 302, r.get_data(as_text=True))
        self.assertTrue(r.location.startswith(f"{kc.issuer}/protocol/openid-connect/auth?"), r.location)
        q = parse_qs(urlparse(r.location).query)
        self.assertEqual(q["redirect_uri"][0], f"{base}/api/v1/auth/oidc/callback")
        codice = kc.autorizza(r.location)
        r = c.get(f"/api/v1/auth/oidc/callback?code={codice}&state={q['state'][0]}", base_url=base)
        return c, r

    # --- gruppi --------------------------------------------------------------------------

    def test_gruppi_predefiniti_e_matrice(self):
        from common import gruppi as G

        c, dati = self._login(A, "admin")
        self.assertEqual(dati["utente"]["gruppo"]["codice"], "ADMIN")
        self.assertTrue(all(p == "usa" for p in dati["utente"]["voci"].values()))
        risposta = self._ok(c.get("/api/v1/amministrazione/gruppi", base_url=A))
        self.assertEqual([g["nome"] for g in risposta["gruppi"]],
                         ["Admin", "Amministrativi", "RUP", "Tecnici", "Energia", "Provveditore", "Patrimonio", "Visitatori"])
        voci = {v["chiave"]: v for v in risposta["voci"]}
        self.assertEqual(len(risposta["voci"]), len(G.VOCI_MENU) - len(G.SEMPRE))
        self.assertEqual(risposta["voci"][0]["chiave"], "patrimonio")  # AURA-Home è di tutti: non si regola
        self.assertEqual([k for k, v in voci.items() if v["principale"] is None],
                         ["patrimonio", "programmazione", "contratti", "atti", "procedimento", "contabilita", "bim", "affitti", "manutenzione", "prevenzione_incendi", "energia", "archivi",
                          "trasparenza", "strumenti", "amministrazione"])  # fmt: skip
        self.assertEqual((voci["patrimonio.sedi"]["principale"], voci["patrimonio.sedi"]["etichetta"]), ("patrimonio", "Sedi"))
        self.assertEqual([v["etichetta"] for v in voci.values() if v["principale"] == "prevenzione_incendi"],
                         ["Sedi", "Adeguamento", "Attività soggette", "Scadenze", "Documenti VVF", "Elenco DPR 151", "SGSA",
                          "Programma e risorse", "Documento di strategia", "Riferimenti", "Macro"])  # fmt: skip
        self.assertFalse(any(k.split(".")[-1] == "guida" or v["etichetta"] == "Guida" for k, v in voci.items()))
        self.assertTrue(voci["patrimonio.sedi"]["memorizzata"] and not voci["patrimonio"]["memorizzata"])
        gruppi = {g["codice"]: g for g in risposta["gruppi"]}
        self.assertEqual(set(gruppi["ADMIN"]["voci"]), set(G.FOGLIE))
        self.assertEqual(set(gruppi["ADMIN"]["voci"].values()), {"usa"})
        # predefiniti (1/12/2026): Strumenti «Usa», Archivi, Amministrazione e Affitti «Inattivo», il resto «Mostra»
        for codice in ("VISITATORI", "PROVVEDITORE"):
            self.assertEqual(gruppi[codice]["voci"], {k: G.permesso_iniziale(codice, k) for k in G.FOGLIE})
            self.assertEqual({gruppi[codice]["voci"][k] for k in G.FOGLIE if k.startswith("strumenti.") and k != "strumenti.macro"}, {"usa"})
            self.assertEqual({gruppi[codice]["voci"][k] for k in G.FOGLIE if k.startswith(("archivi.", "amministrazione.", "affitti."))},
                             {"inattivo"})  # fmt: skip
            self.assertEqual(gruppi[codice]["voci"]["patrimonio.sedi"], "mostra")
        self.assertIn("ADMIN", gruppi["ADMIN"]["ruoli"])
        self.assertEqual(gruppi["VISITATORI"]["ruoli"], [])
        self.assertEqual((gruppi["ADMIN"]["eliminabile"], gruppi["VISITATORI"]["eliminabile"], gruppi["RUP"]["eliminabile"]),
                         (False, False, True))  # fmt: skip
        # Admin: tutto «Usa», non si elimina; Visitatori: niente ruoli, non si elimina né si rinomina
        url = f"/api/v1/amministrazione/gruppi/{gruppi['ADMIN']['id']}"
        self.assertEqual(c.put(url, base_url=A, json={"voci": {"home": "inattivo"}}).status_code, 409)
        self.assertEqual(c.put(url, base_url=A, json={"voci": {"patrimonio.sedi": "mostra"}}).status_code, 409)
        self.assertEqual(c.delete(url, base_url=A).status_code, 409)
        url = f"/api/v1/amministrazione/gruppi/{gruppi['VISITATORI']['id']}"
        self.assertEqual(c.put(url, base_url=A, json={"ruoli": ["REDATTORE"]}).status_code, 409)
        self.assertEqual(c.put(url, base_url=A, json={"nome": "Ospiti"}).status_code, 409)
        self.assertEqual(c.delete(url, base_url=A).status_code, 409)
        g = self._ok(c.put(url, base_url=A, json={"voci": {"amministrazione": "inattivo"}}))
        self.assertEqual(g["voci"]["amministrazione.gruppi"], "inattivo")
        # gli altri si personalizzano, anche scheda per scheda
        url = f"/api/v1/amministrazione/gruppi/{gruppi['TECNICI']['id']}"
        g = self._ok(c.put(url, base_url=A, json={"voci": {"patrimonio": "usa", "trasparenza.anticorruzione": "inattivo"}}))
        self.assertTrue(all(g["voci"][k] == "usa" for k in G.SECONDARIE["patrimonio"]))
        self.assertEqual((g["voci"]["trasparenza.anticorruzione"], g["voci"]["trasparenza.verifiche_anac"], g["voci"]["home"]),
                         ("inattivo", "mostra", "mostra"))  # fmt: skip
        self.assertEqual(c.put(url, base_url=A, json={"voci": {"patrimonio": "tutto"}}).status_code, 422)
        self.assertEqual(c.put(url, base_url=A, json={"voci": {"inesistente": "usa"}}).status_code, 422)
        self.assertEqual(c.put(url, base_url=A, json={"voci": {"patrimonio.guida": "usa"}}).status_code, 422)
        self.assertEqual(c.put(url, base_url=A, json={"ruoli": ["ADMIN"]}).status_code, 422)
        # principale e schede insieme: la principale vale per tutte, poi le schede indicate
        g = self._ok(c.put(url, base_url=A, json={"voci": {"patrimonio": "inattivo", "patrimonio.mappa": "mostra"}}))
        self.assertEqual((g["voci"]["patrimonio.mappa"], g["voci"]["patrimonio.sedi"]), ("mostra", "inattivo"))
        # la lettura restituisce le schede salvate
        self.assertEqual(self._gruppi(c)["TECNICI"]["voci"]["patrimonio.mappa"], "mostra")
        # gruppi dell'ente aggiunti ed eliminati
        nuovo = self._ok(c.post("/api/v1/amministrazione/gruppi", base_url=A, json={"nome": "Ufficio gare"}), 201)
        self.assertEqual(set(nuovo["voci"]), set(G.FOGLIE))
        # nasce con i permessi predefiniti: Strumenti «Usa», Archivi, Amministrazione e Affitti «Inattivo», il resto «Mostra»
        self.assertEqual((nuovo["voci"]["strumenti.da_pdf"], nuovo["voci"]["archivi.popola"], nuovo["voci"]["amministrazione.utenti"],
                          nuovo["voci"]["contratti.operatori"]), ("usa", "inattivo", "inattivo", "mostra"))  # fmt: skip
        self.assertEqual(self._gruppi(c)["VISITATORI"]["ordine"] > nuovo["ordine"], True)
        self.assertEqual(c.post("/api/v1/amministrazione/gruppi", base_url=A, json={"nome": "ufficio gare"}).status_code, 409)
        self.assertEqual(c.delete(f"/api/v1/amministrazione/gruppi/{nuovo['id']}", base_url=A).status_code, 204)
        # solo l'amministratore
        anonimo = self.app.test_client()
        self.assertEqual(anonimo.get("/api/v1/amministrazione/gruppi", base_url=A).status_code, 401)

    def test_elimina_gruppo_con_utenti(self):
        """Un gruppo con utenti si elimina solo indicando dove spostarli (non in Admin); anche i
        predefiniti tranne Admin e Visitatori, che non si ricreano."""
        admin, _ = self._login(B, "admin")
        gruppi = self._gruppi(admin, B)
        self._ok(admin.post("/api/v1/ente/utenti", base_url=B, json={
            "username": "energetico", "gruppo_id": gruppi["ENERGIA"]["id"], "password": PASSWORD}), 201)  # fmt: skip
        url = f"/api/v1/amministrazione/gruppi/{gruppi['ENERGIA']['id']}"
        r = admin.delete(url, base_url=B)
        self.assertEqual(r.status_code, 409)
        self.assertIn("1 utenti", r.get_json()["detail"])
        self.assertEqual(admin.delete(f"{url}?sposta_in={gruppi['ADMIN']['id']}", base_url=B).status_code, 422)
        self.assertEqual(admin.delete(f"{url}?sposta_in={gruppi['ENERGIA']['id']}", base_url=B).status_code, 422)
        self.assertEqual(admin.delete(f"{url}?sposta_in={gruppi['VISITATORI']['id']}", base_url=B).status_code, 204)
        dopo = self._gruppi(admin, B)
        self.assertNotIn("ENERGIA", dopo)  # non si ricrea
        energetico = self._utente(admin, "energetico", B)
        self.assertEqual(energetico["gruppo_id"], dopo["VISITATORI"]["id"])
        self.assertEqual(dopo["VISITATORI"]["utenti"], 1)
        # un predefinito senza utenti si elimina subito
        self.assertEqual(admin.delete(f"/api/v1/amministrazione/gruppi/{dopo['PROVVEDITORE']['id']}", base_url=B).status_code, 204)
        self.assertNotIn("PROVVEDITORE", self._gruppi(admin, B))

    def test_permessi_salvati_per_voce_principale(self):
        """Compatibilità: le righe salvate per voce principale (prima delle schede) si estendono
        alle schede e poi si tolgono."""
        from common import gruppi as G
        from common.models import Gruppo, GruppoVoce

        admin, _ = self._login(A, "admin")
        nuovo = self._ok(admin.post("/api/v1/amministrazione/gruppi", base_url=A, json={"nome": "Vecchio stile"}), 201)

        async def vecchie():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                await db.execute(GruppoVoce.__table__.delete().where(GruppoVoce.gruppo_id == nuovo["id"]))
                db.add_all([GruppoVoce(gruppo_id=nuovo["id"], voce=v, permesso=p) for v, p in
                            [("home", "usa"), ("contratti", "usa"), ("anticorruzione", "inattivo"),
                             ("feedback", "inattivo"), ("strumenti", "usa"), ("trasparenza", "inattivo")]])  # fmt: skip
                await db.commit()
                self.assertIsNotNone(await db.get(Gruppo, nuovo["id"]))
            await motore.dispose()

        asyncio.run(vecchie())
        g = self._gruppi(admin)["VECCHIO_STILE"]
        self.assertEqual(set(g["voci"]), set(G.FOGLIE))
        self.assertTrue(all(g["voci"][k] == "usa" for k in G.SECONDARIE["contratti"]))
        self.assertEqual((g["voci"]["home"], g["voci"]["trasparenza.anticorruzione"], g["voci"]["trasparenza.verifiche_anac"],
                          g["voci"]["trasparenza.performance"], g["voci"]["strumenti.feedback"], g["voci"]["strumenti.da_pdf"],
                          g["voci"]["patrimonio.sedi"]),
                         ("mostra", "inattivo", "inattivo", "mostra", "inattivo", "usa", "mostra"))  # fmt: skip
        self.assertEqual(admin.delete(f"/api/v1/amministrazione/gruppi/{g['id']}", base_url=A).status_code, 204)

    def test_duplica_e_svuota(self):
        """Duplica: stessi permessi e ruoli del gruppo di partenza; Svuota: tutte le voci a «Inattivo»."""
        from common import gruppi as G

        admin, _ = self._login(A, "admin")
        gruppi = self._gruppi(admin)
        tecnici = gruppi["TECNICI"]
        copia = self._ok(admin.post("/api/v1/amministrazione/gruppi", base_url=A,
                                    json={"nome": "Copia di Tecnici", "copia_da": tecnici["id"]}), 201)  # fmt: skip
        g = self._gruppi(admin)["COPIA_DI_TECNICI"]
        self.assertEqual(g["voci"], tecnici["voci"])
        self.assertEqual(sorted(g["ruoli"]), sorted(tecnici["ruoli"]))
        # da Admin: voci a «Usa», ruoli no
        da_admin = self._ok(admin.post("/api/v1/amministrazione/gruppi", base_url=A,
                                       json={"nome": "Quasi admin", "copia_da": gruppi["ADMIN"]["id"]}), 201)  # fmt: skip
        g2 = self._gruppi(admin)["QUASI_ADMIN"]
        self.assertEqual({k for k, p in g2["voci"].items() if p != "usa"}, {"home"})  # AURA-Home: sempre «Mostra»
        self.assertEqual(g2["ruoli"], [])
        # svuota: tutte le voci principali a «Inattivo» (si estende alle schede)
        self._ok(admin.put(f"/api/v1/amministrazione/gruppi/{copia['id']}", base_url=A,
                           json={"voci": {p: "inattivo" for p in G.PRINCIPALI}}))  # fmt: skip
        g = self._gruppi(admin)["COPIA_DI_TECNICI"]
        self.assertEqual({k for k, p in g["voci"].items() if p != "inattivo"}, {"home"}, g["voci"])
        self.assertEqual(self._gruppi(admin)["TECNICI"]["voci"], tecnici["voci"])  # l'originale non cambia
        self.assertEqual(admin.post("/api/v1/amministrazione/gruppi", base_url=A,
                                    json={"nome": "X", "copia_da": "inesistente"}).status_code, 404)  # fmt: skip
        for x in (copia, da_admin):
            self.assertEqual(admin.delete(f"/api/v1/amministrazione/gruppi/{x['id']}", base_url=A).status_code, 204)

    def test_permessi_per_scheda_nelle_api(self):
        """richiede_voce: la principale vale il permesso più ampio fra le schede; con `scheda`
        conta quella della richiesta. /auth/me dà schede e principali."""
        admin, _ = self._login(A, "admin")
        gruppi = self._gruppi(admin)
        self._ok(admin.post("/api/v1/amministrazione/gruppi", base_url=A, json={"nome": "Solo operatori"}), 201)
        gruppi = self._gruppi(admin)
        g = gruppi["SOLO_OPERATORI"]
        self._ok(admin.put(f"/api/v1/amministrazione/gruppi/{g['id']}", base_url=A, json={"voci": {
            "contratti": "inattivo", "contratti.operatori": "usa", "patrimonio": "inattivo", "patrimonio.mappa": "mostra",
            "energia": "inattivo"}}))  # fmt: skip
        self._ok(admin.post("/api/v1/ente/utenti", base_url=A, json={
            "username": "operatori1", "gruppo_id": g["id"], "password": PASSWORD}), 201)  # fmt: skip
        u, _ = self._login(A, "operatori1", PASSWORD)
        dati = self._ok(u.put("/api/v1/auth/password", base_url=A, json={"attuale": PASSWORD, "nuova": PASSWORD + "x"}))
        voci = dati["utente"]["voci"]
        self.assertEqual((voci["contratti"], voci["contratti.operatori"], voci["contratti.codici"]), ("usa", "usa", "inattivo"))
        self.assertEqual((voci["patrimonio"], voci["patrimonio.sedi"], voci["energia"]), ("mostra", "inattivo", "inattivo"))
        self.assertEqual(u.post("/api/v1/prova/contratti", base_url=A).status_code, 200)  # la principale: la più ampia
        self.assertEqual(u.post("/api/v1/prova/contratti/codici", base_url=A).status_code, 403)
        self.assertEqual(u.post("/api/v1/prova/contratti/operatori", base_url=A).status_code, 200)
        self.assertEqual(admin.delete(f"/api/v1/amministrazione/gruppi/{g['id']}?sposta_in={gruppi['VISITATORI']['id']}",
                                      base_url=A).status_code, 204)  # fmt: skip

    def test_permessi_personali(self):
        """21/12/2026, Gruppi → Singoli utenti: «da gruppo» predefinito; un permesso personale prevale sul gruppo,
        «gruppo» lo toglie; nel gruppo Admin non ce ne sono."""
        admin, _ = self._login(A, "admin")
        gruppi = self._gruppi(admin)
        self._ok(admin.post("/api/v1/ente/utenti", base_url=A, json={
            "username": "personale1", "gruppo_id": gruppi["VISITATORI"]["id"], "password": PASSWORD}), 201)  # fmt: skip
        nuovo = self._utente(admin, "personale1")
        r = self._ok(admin.get(f"/api/v1/amministrazione/utenti/{nuovo['id']}/voci", base_url=A))
        self.assertEqual(set(r["voci"].values()), {"gruppo"})
        self.assertFalse(r["bloccato"])
        self.assertEqual(r["effettivi"]["contratti"], "mostra")
        self.assertIn("prevenzione_incendi.attivita", r["voci"])
        r = self._ok(admin.put(f"/api/v1/amministrazione/utenti/{nuovo['id']}/voci", base_url=A, json={"voci": {
            "contratti.contratti": "usa", "strumenti.da_pdf": "inattivo"}}))  # fmt: skip
        self.assertEqual((r["voci"]["contratti.contratti"], r["voci"]["contratti.operatori"]), ("usa", "gruppo"))
        self.assertEqual((r["effettivi"]["contratti"], r["effettivi"]["strumenti.da_pdf"]), ("usa", "inattivo"))
        u, dati = self._login(A, "personale1", PASSWORD)
        u.put("/api/v1/auth/password", base_url=A, json={"attuale": PASSWORD, "nuova": PASSWORD + "x"})
        self.assertEqual(u.post("/api/v1/prova/contratti", base_url=A).status_code, 200)
        # torna «da gruppo»
        r = self._ok(admin.put(f"/api/v1/amministrazione/utenti/{nuovo['id']}/voci", base_url=A,
                               json={"voci": {"contratti.contratti": "gruppo"}}))  # fmt: skip
        self.assertEqual((r["voci"]["contratti.contratti"], r["voci"]["strumenti.da_pdf"]), ("gruppo", "inattivo"))
        self.assertEqual(u.post("/api/v1/prova/contratti", base_url=A).status_code, 403)
        # valori non validi e gruppo Admin
        self.assertEqual(admin.put(f"/api/v1/amministrazione/utenti/{nuovo['id']}/voci", base_url=A,
                                   json={"voci": {"contratti.contratti": "tutto"}}).status_code, 422)  # fmt: skip
        self.assertEqual(admin.put(f"/api/v1/amministrazione/utenti/{nuovo['id']}/voci", base_url=A,
                                   json={"voci": {"inesistente": "usa"}}).status_code, 422)  # fmt: skip
        io_admin = self._utente(admin, "admin")
        self.assertTrue(self._ok(admin.get(f"/api/v1/amministrazione/utenti/{io_admin['id']}/voci", base_url=A))["bloccato"])
        self.assertEqual(admin.put(f"/api/v1/amministrazione/utenti/{io_admin['id']}/voci", base_url=A,
                                   json={"voci": {"contratti.contratti": "mostra"}}).status_code, 409)  # fmt: skip

    def test_active_directory_visitatori_e_frecce(self):
        """Primo accesso AD in Visitatori (con email); freccia verso RUP: ruoli e voci del gruppo."""
        admin, _ = self._login(A, "admin")
        u, dati = self._login(A, "gverdi", "ad-ok", modo="ldap")
        self.assertEqual(dati["utente"]["gruppo"]["codice"], "VISITATORI")
        self.assertEqual(dati["utente"]["email"], "gverdi@ausl.example.it")
        self.assertEqual(dati["utente"]["ruoli"], [])
        self.assertEqual(set(dati["utente"]["voci"].values()), {"mostra", "usa", "inattivo"})
        self.assertEqual((dati["utente"]["voci"]["contratti"], dati["utente"]["voci"]["strumenti"],
                          dati["utente"]["voci"]["archivi"]), ("mostra", "usa", "inattivo"))  # fmt: skip
        # richiede_voce: Visitatori leggono ma non modificano
        self.assertEqual(u.get("/api/v1/prova/contratti", base_url=A).status_code, 200)
        self.assertEqual(u.post("/api/v1/prova/contratti", base_url=A).status_code, 403)

        gruppi = self._gruppi(admin)
        rup = gruppi["RUP"]
        self._ok(admin.put(f"/api/v1/amministrazione/gruppi/{rup['id']}", base_url=A,
                           json={"voci": {"contratti": "usa", "energia": "inattivo"}}))  # fmt: skip
        gverdi = self._utente(admin, "gverdi")
        self.assertEqual(gverdi["gruppo_id"], gruppi["VISITATORI"]["id"])
        r = self._ok(admin.put(f"/api/v1/amministrazione/utenti/{gverdi['id']}/gruppo", base_url=A,
                               json={"gruppo_id": rup["id"]}))  # fmt: skip
        self.assertEqual(r["gruppo_id"], rup["id"])
        me = self._ok(u.get("/api/v1/auth/me", base_url=A))
        self.assertEqual(me["gruppo"]["codice"], "RUP")
        self.assertEqual(me["ruoli"], [Ruolo.REDATTORE, Ruolo.CONTROLLORE, Ruolo.ANTICORRUZIONE_REFERENTE])
        self.assertEqual((me["voci"]["contratti"], me["voci"]["energia"]), ("usa", "inattivo"))
        self.assertEqual(u.post("/api/v1/prova/contratti", base_url=A).status_code, 200)
        # i ruoli del gruppo cambiano: gli utenti si riallineano subito
        self._ok(admin.put(f"/api/v1/amministrazione/gruppi/{rup['id']}", base_url=A, json={"ruoli": ["CONTROLLORE"]}))
        self.assertEqual(self._ok(u.get("/api/v1/auth/me", base_url=A))["ruoli"], ["CONTROLLORE"])
        # al nuovo accesso resta nel gruppo assegnato
        _, dati = self._login(A, "gverdi", "ad-ok", modo="ldap")
        self.assertEqual(dati["utente"]["gruppo"]["codice"], "RUP")
        # freccia verso sinistra: torna in Visitatori
        r = self._ok(admin.put(f"/api/v1/amministrazione/utenti/{gverdi['id']}/gruppo", base_url=A, json={"gruppo_id": None}))
        self.assertEqual(r["gruppo_id"], gruppi["VISITATORI"]["id"])
        self.assertEqual(self._ok(u.get("/api/v1/auth/me", base_url=A))["ruoli"], [])
        # l'amministratore non si toglie da Admin
        io_admin = self._utente(admin, "admin")
        self.assertEqual(admin.put(f"/api/v1/amministrazione/utenti/{io_admin['id']}/gruppo", base_url=A,
                                   json={"gruppo_id": None}).status_code, 409)  # fmt: skip

    def test_utente_locale_nel_gruppo(self):
        admin, _ = self._login(A, "admin")
        gruppi = self._gruppi(admin)
        r = self._ok(admin.post("/api/v1/ente/utenti", base_url=A, json={
            "username": "tecnico1", "nome_completo": "Tecnico", "email": "t@ausl.example.it",
            "gruppo_id": gruppi["TECNICI"]["id"], "password": PASSWORD,
        }), 201)  # fmt: skip
        self.assertEqual((r["gruppo_id"], r["ruoli"]), (gruppi["TECNICI"]["id"], [Ruolo.REDATTORE]))
        r = self._ok(admin.post("/api/v1/ente/utenti", base_url=A, json={"username": "senzagruppo", "password": PASSWORD}), 201)
        self.assertEqual(r["gruppo_id"], gruppi["VISITATORI"]["id"])
        # nel gruppo Admin vale la password lunga
        r = admin.post("/api/v1/ente/utenti", base_url=A, json={
            "username": "admin2", "gruppo_id": gruppi["ADMIN"]["id"], "password": "Corta-pass-12"})  # fmt: skip
        self.assertEqual(r.status_code, 422)

    # --- Keycloak ------------------------------------------------------------------------

    def test_keycloak_primo_accesso_in_visitatori(self):
        anonimo = self.app.test_client()
        ente = self._ok(anonimo.get("/api/v1/auth/ente", base_url=A))
        self.assertTrue(ente["accesso_keycloak"])
        self.assertEqual(ente["etichetta_keycloak"], "Keycloak")
        c, r = self._keycloak()
        self.assertEqual((r.status_code, r.location), (302, "/"), r.get_data(as_text=True))
        me = self._ok(c.get("/api/v1/auth/me", base_url=A))
        self.assertEqual((me["username"], me["email"], me["nome_completo"]), ("lbianchi", "luca.bianchi@ausl.example.it", "Luca Bianchi"))
        self.assertEqual((me["origine"], me["gruppo"]["codice"]), ("OIDC", "VISITATORI"))
        # stesso utente anche da Active Directory (stesso nome utente): nessun doppione
        _, dati = self._login(A, "lbianchi", "ad-ok", modo="ldap")
        self.assertEqual(dati["utente"]["id"], me["id"])

    def test_keycloak_errori(self):
        c = self.app.test_client()
        r = c.get("/api/v1/auth/oidc/inizia", base_url=A)
        codice = self.kc.autorizza(r.location)
        # state diverso
        r = c.get(f"/api/v1/auth/oidc/callback?code={codice}&state=falso", base_url=A)
        self.assertEqual(r.status_code, 302)
        self.assertIn("accesso_errore=", r.location)
        # senza il cookie dell'avvio
        r = self.app.test_client().get(f"/api/v1/auth/oidc/callback?code={codice}&state=x", base_url=A)
        self.assertIn("accesso_errore=", r.location)
        # errore restituito da Keycloak (es. login annullato)
        r = c.get("/api/v1/auth/oidc/callback?error=access_denied&error_description=annullato", base_url=A)
        self.assertIn("annullato", r.location)
        # utente locale con lo stesso nome: rifiutato
        vecchio = dict(self.kc.claims)
        self.kc.claims["preferred_username"] = "admin"
        try:
            _, r = self._keycloak()
            self.assertIn("accesso_errore=", r.location)
            self.assertIn("utente%20locale", r.location)
        finally:
            self.kc.claims = vecchio

    def test_keycloak_configurato_dall_amministratore(self):
        admin, _ = self._login(B, "admin")
        # Ente B: Keycloak dell'ambiente disponibile ma qui si configura un realm proprio
        acc = self._ok(admin.get("/api/v1/ente/accesso", base_url=B))
        self.assertTrue(acc["keycloak"]["da_ambiente"])
        self.assertNotIn("gruppi_predefiniti", acc)
        corpo = {"accesso_locale": True, "ldap": None, "keycloak_attivo": True,
                 "keycloak": {"issuer": ISSUER_B + "/", "client_id": "aura-b", "client_secret": "segreto-b",
                              "etichetta": "Accedi con SSO"}}  # fmt: skip
        acc = self._ok(admin.put("/api/v1/ente/accesso", base_url=B, json=corpo))
        self.assertEqual((acc["keycloak"]["issuer"], acc["keycloak"]["segreto_impostato"]), (ISSUER_B, True))
        self.assertNotIn("segreto-b", json.dumps(acc))
        prova = self._ok(admin.post("/api/v1/ente/accesso/keycloak/prova", base_url=B, json={}))
        self.assertEqual(prova["esito"], "OK", prova)
        self.assertEqual(prova["redirect_uri"], f"{B}/api/v1/auth/oidc/callback")
        # risalvando senza segreto resta quello salvato
        corpo["keycloak"]["client_secret"] = None
        self._ok(admin.put("/api/v1/ente/accesso", base_url=B, json=corpo))
        self.assertEqual(self.app.test_client().get("/api/v1/auth/ente", base_url=B).get_json()["etichetta_keycloak"],
                         "Accedi con SSO")  # fmt: skip
        c, r = self._keycloak(B, self.kc_b)
        self.assertEqual(r.location, "/", r.location)
        self.assertEqual(self._ok(c.get("/api/v1/auth/me", base_url=B))["gruppo"]["codice"], "VISITATORI")
        # disattivato: niente pulsante e niente avvio
        corpo["keycloak_attivo"] = False
        self.assertFalse(self._ok(admin.put("/api/v1/ente/accesso", base_url=B, json=corpo))["keycloak"]["attivo"])
        self.assertFalse(self.app.test_client().get("/api/v1/auth/ente", base_url=B).get_json()["accesso_keycloak"])
        r = self.app.test_client().get("/api/v1/auth/oidc/inizia", base_url=B)
        self.assertIn("accesso_errore=", r.location)

    def test_accesso_senza_gruppi_ad(self):
        admin, _ = self._login(A, "admin")
        acc = self._ok(admin.get("/api/v1/ente/accesso", base_url=A))
        self.assertNotIn("gruppi", acc["ldap"])  # la vecchia mappatura non si mostra più
        self.assertNotIn("ruoli", acc)

    # --- strutture -----------------------------------------------------------------------

    def test_strutture_tre_colonne_e_csv(self):
        admin, _ = self._login(A, "admin")
        vuoto = admin.get("/api/v1/ente/strutture/esporta", base_url=B)
        self.assertEqual(vuoto.status_code, 401)  # token dell'ente A sul dominio B
        b, _ = self._login(B, "admin")
        r = b.get("/api/v1/ente/strutture/esporta", base_url=B)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data.decode("utf-8-sig").strip(), "codice;descrizione;padre;telefono;fax;peo;pec;sede;responsabile;qualifica")

        csv = ("codice;descrizione;padre;telefono;peo;pec;sede;responsabile;qualifica\n"
               "UT;Ufficio tecnico;;0543 1;ut@ausl.example.it;;Forlì;Anna Neri;Dirigente\n"
               "UT.1;Manutenzioni;UT;;;;;;\n")  # fmt: skip
        carica = lambda testo, conferma="1": b.post("/api/v1/ente/strutture/importa", base_url=B, content_type="multipart/form-data",  # noqa: E731
                                      data={"file": (io.BytesIO(testo.encode()), "strutture.csv"), "conferma": conferma})  # fmt: skip
        r = self._ok(carica(csv))
        self.assertEqual((r["create"], r["aggiornate"], r["scritto"]), (2, 0, True))
        strutture = {s["codice"]: s for s in self._ok(b.get("/api/v1/ente/strutture", base_url=B))}
        self.assertEqual((strutture["UT"]["peo"], strutture["UT"]["responsabile"]), ("ut@ausl.example.it", "Anna Neri"))
        # utenti: freccia verso la struttura
        nuovo = self._ok(b.post("/api/v1/ente/utenti", base_url=B, json={"username": "operaio", "password": PASSWORD}), 201)
        r = self._ok(b.put(f"/api/v1/amministrazione/utenti/{nuovo['id']}/struttura", base_url=B,
                           json={"struttura_id": strutture["UT.1"]["id"]}))  # fmt: skip
        self.assertEqual(r["struttura_id"], strutture["UT.1"]["id"])
        # il CSV esporta i dati presenti e la reimportazione non sposta gli utenti
        esportato = b.get("/api/v1/ente/strutture/esporta", base_url=B).data.decode("utf-8-sig")
        self.assertIn("UT.1;Manutenzioni;UT;", esportato)
        self.assertIn("Anna Neri;Dirigente", esportato)
        r = self._ok(carica(esportato.replace("Anna Neri", "Paolo Gialli"), ""))  # anteprima: non cambia niente
        self.assertEqual((r["scritto"], r["invariate"], r["differenze"]), (False, 1, [
            {"codice": "UT", "descrizione": "Ufficio tecnico", "nuova": False, "cambi": [{"campo": "responsabile", "prima": "Anna Neri", "dopo": "Paolo Gialli"}]}]))
        self.assertIn("Anna Neri", b.get("/api/v1/ente/strutture/esporta", base_url=B).data.decode("utf-8-sig"))
        r = self._ok(carica(esportato.replace("Anna Neri", "Paolo Gialli")))
        self.assertEqual((r["create"], r["aggiornate"]), (0, 2))
        # senza la colonna «padre» la gerarchia resta, e lo si dice
        r = self._ok(carica("codice;descrizione\nUT.1;Manutenzioni e impianti\nUT;Ufficio tecnico\nNUOVA;Una nuova\n"))
        self.assertEqual([d["codice"] for d in r["differenze"]], ["UT.1", "NUOVA"])
        self.assertEqual(len(r["avvisi"]), 2)
        strutture = {s["codice"]: s for s in self._ok(b.get("/api/v1/ente/strutture", base_url=B))}
        self.assertEqual((strutture["UT.1"]["padre_id"], strutture["NUOVA"]["padre_id"]), (strutture["UT"]["id"], None))
        self.assertEqual(b.delete(f"/api/v1/ente/strutture/{strutture['NUOVA']['id']}", base_url=B).status_code, 204)
        self.assertEqual(self._utente(b, "operaio", B)["struttura_id"], strutture["UT.1"]["id"])
        strutture = {s["codice"]: s for s in self._ok(b.get("/api/v1/ente/strutture", base_url=B))}
        self.assertEqual(strutture["UT"]["responsabile"], "Paolo Gialli")
        self.assertEqual(carica(csv.replace("ut@ausl.example.it", "non-valida")).status_code, 422)
        # eliminazione: con le sottostanti no; con utenti serve la conferma (forza)
        self.assertEqual(b.delete(f"/api/v1/ente/strutture/{strutture['UT']['id']}", base_url=B).status_code, 409)
        r = b.delete(f"/api/v1/ente/strutture/{strutture['UT.1']['id']}", base_url=B)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json()["detail"]["utenti"], 1)
        self.assertEqual(b.delete(f"/api/v1/ente/strutture/{strutture['UT.1']['id']}?forza=1", base_url=B).status_code, 204)
        self.assertIsNone(self._utente(b, "operaio", B)["struttura_id"])  # tornato tra i senza struttura
        r = b.put(f"/api/v1/amministrazione/utenti/{nuovo['id']}/struttura", base_url=B, json={"struttura_id": "nessuna"})
        self.assertEqual(r.status_code, 404)

    # --- percorsi ------------------------------------------------------------------------

    def test_percorsi(self):
        from common import percorsi as P

        admin, _ = self._login(A, "admin")
        p = self._ok(admin.get("/api/v1/amministrazione/percorsi", base_url=A))
        self.assertEqual(p["radice"], str(self.archivio))
        self.assertTrue(p["radice_esiste"])
        voci = {x["chiave"]: x for x in p["percorsi"]}
        # contratti: la radice stessa (regole v03: AA\\X\\AAXNN_SIGLA_Oggetto sotto CONTRATTI)
        self.assertEqual(list(voci), ["contratti", "catasto", "energia", "normativa", "visure", "bim", "fatture"])
        self.assertEqual(voci["normativa"]["sottocartella"], "NORMATIVA")  # archivio dell'assistente specialistico
        # visure da SISTER per ambito e sede (progettazione/aura_visure_sister.md, 19/12/2026)
        self.assertEqual((voci["visure"]["sottocartella"], voci["visure"]["esiste"]), ("VISURE", False))
        self.assertIn("ambito e sede", voci["visure"]["etichetta"])
        self.assertEqual((voci["contratti"]["sottocartella"], voci["contratti"]["percorso"]), (".", str(self.archivio)))
        self.assertTrue(voci["contratti"]["esiste"])
        self.assertEqual(voci["energia"]["sottocartella"], "ENERGIA")
        self.assertFalse(voci["energia"]["esiste"])
        # personalizzazione, validazione, ritorno al predefinito
        p = self._ok(admin.put("/api/v1/amministrazione/percorsi", base_url=A,
                               json={"sottocartelle": {"energia": "Energia\\2026", "catasto": "Catasto"}}))  # fmt: skip
        voci = {x["chiave"]: x for x in p["percorsi"]}
        self.assertEqual((voci["energia"]["sottocartella"], voci["energia"]["personalizzata"]), ("Energia/2026", True))
        for errato in ("../fuori", "/assoluto/..", "a/../../b", "x" * 101):
            r = admin.put("/api/v1/amministrazione/percorsi", base_url=A, json={"sottocartelle": {"energia": errato}})
            self.assertEqual(r.status_code, 422, errato)
        self.assertEqual(admin.put("/api/v1/amministrazione/percorsi", base_url=A,
                                   json={"sottocartelle": {"altro": "X"}}).status_code, 422)  # fmt: skip
        r = self._ok(admin.post("/api/v1/amministrazione/percorsi/crea-cartelle", base_url=A))
        self.assertEqual(len(r["create"]), 6)  # energia, catasto, normativa, visure, fatture, bim
        self.assertTrue((self.archivio / "Energia" / "2026").is_dir())
        self.assertTrue(all(x["esiste"] for x in r["percorsi"]))
        p = self._ok(admin.put("/api/v1/amministrazione/percorsi", base_url=A, json={"sottocartelle": {"catasto": ""}}))
        self.assertEqual({x["chiave"]: x for x in p["percorsi"]}["catasto"]["sottocartella"], "CATASTO")
        # tutti gli utenti li leggono (pagina Archivi), solo l'amministratore li cambia
        u, _ = self._login(A, "pneri", "ad-ok", modo="ldap")
        self.assertEqual(u.get("/api/v1/amministrazione/percorsi", base_url=A).status_code, 200)
        self.assertEqual(u.put("/api/v1/amministrazione/percorsi", base_url=A, json={"sottocartelle": {}}).status_code, 403)

        # funzione per gli altri moduli
        self.assertEqual(P.percorso("energia"), self.archivio / "ENERGIA")
        self.assertEqual(P.percorso("energia", {"energia": "Energia/2026"}), self.archivio / "Energia" / "2026")
        self.assertEqual(P.percorso("contratti"), self.archivio)

        async def dal_database():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                ente = await db.scalar(select(Ente).where(Ente.codice == "ausl"))
                risultato = await P.percorso_ente(db, ente.id, "energia")
            await motore.dispose()
            return risultato

        self.assertEqual(asyncio.run(dal_database()), self.archivio / "Energia" / "2026")


if __name__ == "__main__":
    unittest.main()
