"""Collegamenti con ACDat esterni (common/acdat): indirizzi e SSRF, OAuth2, capacità, segnalazioni e conflitti, documenti e invii,
contro un ACDat finto con le parti di OpenCDE regolabili (acdat_finto.py). SQLite, nessuna rete.
    python common/tests/test_acdat.py
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from zoneinfo import ZoneInfo

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "common" / "tests")]

import httpx  # noqa: E402
from acdat_finto import BASE, DEPOSITO, PNG, TELECAMERA, AcdatFinto  # noqa: E402
from bim_finto import IFC  # noqa: E402
from sqlalchemy import select, update  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from common.acdat import accesso as ACC  # noqa: E402
from common.acdat import capacita as K  # noqa: E402
from common.acdat import documenti as D  # noqa: E402
from common.acdat import modelli as M  # noqa: E402
from common.acdat import rete as R  # noqa: E402
from common.acdat import segnalazioni as S  # noqa: E402
from common.acdat.allineamento import allinea_progetto  # noqa: E402
from common.acdat.cliente import ClienteAcdat, _parti, nome_file, normalizza_base  # noqa: E402
from common.bim import archivio as A  # noqa: E402
from common.bim import modelli as BM  # noqa: E402
from common.cifratura import cifra, decifra  # noqa: E402
from common.models import Base, Ente  # noqa: E402

FUSO = ZoneInfo("Europe/Rome")
CHIAVE = "chiave-di-prova"
IFC2 = IFC.replace(b"x.ifc", b"y.ifc")


class Indirizzi(unittest.IsolatedAsyncioTestCase):
    def test_ip(self):
        for ip in ("169.254.169.254", "127.0.0.1", "::1", "0.0.0.0", "100.100.100.200", "168.63.129.16", "192.0.0.192", "fd00:ec2::254", "fe80::1",
                   "224.0.0.1", "::ffff:169.254.169.254", "::ffff:127.0.0.1", "64:ff9b::a9fe:a9fe", "2002:7f00:1::"):  # fmt: skip
            for interna in (False, True):
                self.assertFalse(R.ip_ammesso(ip, interna), (ip, interna))
        for ip in ("10.0.0.5", "192.168.1.1", "172.17.0.3", "fd12::1"):
            self.assertEqual([R.ip_ammesso(ip, x) for x in (False, True)], [False, True], ip)
        self.assertTrue(R.ip_ammesso("93.184.216.34", False))

    def test_politica(self):
        p = R.Politica(BASE, ("deposito.example.net", ".cdn.example.com", "altro.example.org:8443"))
        for ok in (BASE + "/x", DEPOSITO + "/f?firma=1", "https://eu.cdn.example.com/x", "https://altro.example.org:8443/x"):
            self.assertEqual(p.controlla(ok), ok)
        for no in ("http://acdat.example.org/x", "https://cattivo.example/x", "https://acdat.example.org:22/x", "https://u:p@acdat.example.org/", "ftp://acdat.example.org",
                   "https://acdat.example.org.cattivo.example/", "https://cdn.example.com/", "https://altro.example.org/", "file:///etc/passwd", "javascript:alert(1)",
                   "https://acdat.example.org\\@cattivo.example/", "https://acdat.example.org/\r\nHost: x", "", None, 3, "https://xcdn.example.com/"):  # fmt: skip
            with self.subTest(no), self.assertRaises(R.IndirizzoRifiutato):
                p.controlla(no)
        for no in ("https://169.254.169.254/", "https://127.0.0.1/", "https://localhost/", "https://metadata.google.internal/", "https://[::1]/"):
            with self.subTest(no), self.assertRaises(R.IndirizzoRifiutato):
                R.Politica(no.rstrip("/"), rete_interna=True).controlla(no)
        R.Politica("http://10.0.0.9:8080", rete_interna=True).controlla("http://10.0.0.9:8080/foundation/versions")
        with self.assertRaises(R.IndirizzoRifiutato):
            R.Politica("https://10.0.0.9").controlla("https://10.0.0.9/")
        self.assertEqual([R.normalizza_host(x) for x in ("A.Example.org", ".example.org", "h:8443", "https://x", "a b", "")],
                         ["a.example.org", ".example.org", "h:8443", None, None, None])  # fmt: skip

    async def test_dns_e_connessione(self):
        """Il nome si risolve al momento di collegarsi: se anche un solo indirizzo è vietato non ci si collega."""
        for ips, interna in ((["10.0.0.1"], False), (["93.184.216.34", "127.0.0.1"], False), (["169.254.169.254"], True)):
            with mock.patch.object(R, "risolvi", return_value=ips), self.subTest(ips):
                async with ClienteAcdat(R.Politica(BASE, rete_interna=interna)) as c:
                    with self.assertRaises(R.IndirizzoRifiutato):
                        await c.scopri()
        with mock.patch.object(R, "risolvi", return_value=["93.184.216.34"]), self.assertRaises(R.IndirizzoRifiutato):
            await R.Politica("http://acdat.example.org", rete_interna=True).controlla_dns("http://acdat.example.org/")  # http solo in rete interna

    async def test_reindirizzamenti_e_token(self):
        visti = []

        def servizio(r: httpx.Request):
            visti.append((str(r.url), r.headers.get("Authorization")))
            if r.url.path == "/file":
                return httpx.Response(302, headers={"Location": f"{DEPOSITO}/vero"})
            if r.url.path == "/fuori":
                return httpx.Response(302, headers={"Location": "https://169.254.169.254/latest/meta-data"})
            if r.url.path == "/giro":
                return httpx.Response(302, headers={"Location": "/giro"})
            return httpx.Response(200, content=b"x" * 100)

        c = R.Canale(R.Politica(BASE, ("deposito.example.net",)), ACC.CredenzialiFisse("Bearer t"), httpx.AsyncClient(transport=httpx.MockTransport(servizio)))
        await c.chiedi("GET", f"{BASE}/file")
        self.assertEqual(visti, [(f"{BASE}/file", "Bearer t"), (f"{DEPOSITO}/vero", None)])  # al deposito il token non va
        for percorso, errore in (("/fuori", R.IndirizzoRifiutato), ("/giro", R.RispostaNonValida)):
            with self.assertRaises(errore):
                await c.chiedi("GET", BASE + percorso)
        with self.assertRaises(R.RispostaNonValida):  # una scrittura non si ripete altrove
            await c.chiedi("POST", f"{BASE}/file", corpo={})
        with self.assertRaises(R.RispostaNonValida):
            await c.chiedi("GET", f"{BASE}/x", massimo=50)

    def test_forme(self):
        self.assertEqual({normalizza_base(x) for x in (BASE, BASE + "/", BASE + "/foundation/versions", BASE + "/bcf/2.1", BASE + "/foundation")}, {BASE})
        self.assertEqual(normalizza_base(BASE + "/cde/foundation/versions"), BASE + "/cde")
        self.assertEqual([nome_file(x) for x in ("../../etc/passwd", "C:\\x\\a.ifc", "..", "a\x00b?.pdf", "", None)],
                         ["passwd", "a.ifc", "documento", "a b_.pdf", "documento", "documento"])  # fmt: skip
        self.assertLessEqual(len(nome_file("x" * 400 + ".ifc")), 180)
        self.assertTrue(nome_file("x" * 400 + ".ifc").endswith(".ifc"))
        parte = lambda a, b: {"url": BASE, "http_method": "PUT", "content_range_start": a, "content_range_end": b}  # noqa: E731
        self.assertEqual(len(_parti({"upload_file_parts": [parte(5, 9), parte(0, 4)]}, 10)), 2)
        for parti in ([], [parte(0, 4)], [parte(0, 5), parte(5, 9)], [parte(1, 9)], [parte(0, 10)], [{**parte(0, 9), "http_method": "DELETE"}]):
            with self.assertRaises(R.RispostaNonValida):
                _parti({"upload_file_parts": parti}, 10)

    def test_errori_senza_segreti(self):
        e = R.errore_http(400, json.dumps({"message": "no\u202e\x00 va"}).encode())
        self.assertEqual((type(e), str(e)), (R.Rifiutata, "L'ACDat ha rifiutato la richiesta (400): «no va»"))
        self.assertIsInstance(R.errore_http(503, b"<html>"), R.Irraggiungibile)
        self.assertIsInstance(R.errore_http(404, b""), R.NonOfferto)


class _ConDatabase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        (Path(self.t.name) / "archivio" / "BIM").mkdir(parents=True)
        self.base = Path(self.t.name) / "archivio" / "BIM"
        env = mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(self.base.parent), "AURA_SOTTOCARTELLA_BIM": "BIM"})
        env.start()
        self.addCleanup(env.stop)
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.t.name}/x.db")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.S = async_sessionmaker(self.motore, expire_on_commit=False)
        self.settings = SimpleNamespace(chiave_cifratura=CHIAVE, tz=FUSO, acdat_ca_file="")
        async with self.S() as db:
            e = Ente(codice="e", nome="Ente", dati_json={}, moduli_json=[])
            db.add(e)
            await db.commit()
            self.ente = e.id

    async def asyncTearDown(self):
        await self.motore.dispose()

    async def collega(self, f: AcdatFinto, verifica: bool = True, **campi) -> M.AcdatCollegamento:
        campi = {"nome": "Regione", "url_base": f.base, "tipo_accesso": "bearer", "segreto_cifrato": cifra("fisso", CHIAVE), "host_ammessi": ["deposito.example.net"]} | campi
        async with self.S() as db:
            c = M.AcdatCollegamento(ente_id=self.ente, **campi)
            db.add(c)
            await db.commit()
        if verifica:
            c = await K.verifica(self.S, self.settings, c.id, http=f.http())
        return c

    async def progetto(self, c, **campi) -> M.AcdatProgetto:
        async with self.S() as db:
            p = M.AcdatProgetto(ente_id=self.ente, collegamento_id=c.id, **({"esterno_id": "P1", "nome": "Ospedale", "sede_id": 7, "contratto_id": 9} | campi))
            db.add(p)
            await db.commit()
        return p

    async def righe(self, classe, *dove):
        async with self.S() as db:
            return list((await db.scalars(select(classe).where(*dove))).all())

    def cliente(self, f, c):
        return ACC.crea_cliente(self.S, self.settings, c, "", http=f.http())


class Capacita(_ConDatabase):
    def esiti(self, c):
        return {k: v["esito"] for k, v in K.con_prove(c).items()}

    async def test_completo_e_solo_letture(self):
        f = AcdatFinto()
        f.nuovo_topic()
        c = await self.collega(f)
        self.assertEqual((c.stato, c.esito), ("ok", None))
        self.assertEqual(c.capacita["api"]["bcf"]["versione"], "3.0")  # la più alta che AURA conosce
        self.assertEqual({k for k, v in self.esiti(c).items() if v == "si"}, {"accesso.versioni", "accesso.modo", "accesso.account", "documenti.versioni",
                                                                             "bcf.progetti", "bcf.segnalazioni", "bcf.commenti", "bcf.viste", "bcf.permessi"})  # fmt: skip
        for k in K.DA_USARE:
            v = K.con_prove(c)[k]
            self.assertEqual((v["esito"], v["usabile"], v["motivo"]), ("non_verificabile", True, K.DICHIARATA), k)
        self.assertEqual(f.scritture, [])  # mai dati di prova
        self.assertEqual({r.method for r in f.richieste if "document-versions" not in r.url.path}, {"GET"})

    async def test_solo_bcf_21_senza_foundation(self):
        c = await self.collega(AcdatFinto([("bcf", "2.1")], vecchio=True))
        self.assertEqual((c.stato, c.capacita["api"]["bcf"]["versione"]), ("parziale", "2.1"))
        self.assertTrue(K.usabile(c, "bcf.segnalazioni", "bcf.crea_segnalazioni"))
        self.assertEqual({v["motivo"] for k, v in K.con_prove(c).items() if k.startswith("documenti.")}, {"L'ACDat non la dichiara"})
        with self.assertRaisesRegex(K.CapacitaMancante, "non lo permette – Inviare documenti: L'ACDat non la dichiara"):
            K.richiedi(c, "documenti.invio")

    async def test_solo_documenti(self):
        c = await self.collega(AcdatFinto([("foundation", "1.1"), ("documents", "1.0")]))
        self.assertTrue(K.usabile(c, "documenti.selezione", "documenti.versioni"))
        self.assertFalse(K.usabile(c, "bcf.segnalazioni"))

    async def test_versione_futura(self):
        c = await self.collega(AcdatFinto([("foundation", "1.1"), ("bcf", "4.0"), ("documents", "2.0"), ("documents", "1.0"), ("nuova", "1.0")]))
        self.assertIn("versione 4.0: versione più recente", K.con_prove(c)["bcf.segnalazioni"]["motivo"])
        self.assertEqual(c.capacita["api"]["documents"]["versione"], "1.0")
        self.assertTrue(K.usabile(c, "documenti.selezione"))

    async def test_spento_lento_e_non_un_acdat(self):
        f = AcdatFinto()
        c = await self.collega(f)
        f.guasti["foundation"] = httpx.ConnectError("giù")
        c = await K.verifica(self.S, self.settings, c.id, http=f.http())
        self.assertEqual(c.stato, "non_raggiungibile")
        self.assertTrue(K.usabile(c, "bcf.segnalazioni"))  # la matrice di prima resta
        self.assertLess(c.prossima_verifica, BM.adesso() + timedelta(hours=2))
        f.guasti = {"/bcf/3.0/projects": 5.0}
        c = await K.verifica(self.S, self.settings, c.id, http=f.http(), tempo=0.3)
        self.assertEqual((c.stato, "troppo lento" in c.esito), ("non_raggiungibile", True))
        f.guasti = {"/": httpx.Response(200, content=b"<html>Benvenuti</html>")}
        c = await K.verifica(self.S, self.settings, c.id, http=f.http())
        self.assertEqual((c.stato, "JSON" in c.esito), ("non_valido", True))
        self.assertEqual([r.dettaglio["dopo"] for r in await self.righe(M.AcdatRegistro, M.AcdatRegistro.azione == "stato_cambiato")],
                         ["non_raggiungibile", "non_valido"])  # fmt: skip

    async def test_risposte_assurde(self):
        for corpo in (b"[]", b"{}", b'{"versions": 3}', b'{"versions": [null, 1, {"api_id": null}, {"api_id": {}, "version_id": []}]}', b"null", b"[" * 100_000):
            f = AcdatFinto()
            f.guasti["versions"] = httpx.Response(200, content=corpo)
            c = await self.collega(f)
            self.assertIn(c.stato, ("non_valido", "da_collegare", "parziale"), corpo[:30])

    async def test_comparse_e_sparite(self):
        f = AcdatFinto([("foundation", "1.1"), ("bcf", "3.0")])
        c = await self.collega(f)
        f.api.append(("documents", "1.0"))
        f.estensioni["project_actions"] = []
        await K.verifica(self.S, self.settings, c.id, http=f.http())
        r = (await self.righe(M.AcdatRegistro, M.AcdatRegistro.azione == "capacita_cambiate"))[0].dettaglio
        self.assertIn("Inviare documenti", r["comparse"])
        self.assertEqual(len(r["sparite"]), 1)
        self.assertTrue(r["sparite"][0].startswith("Creare segnalazioni: L'ACDat dice"))
        f.guasti["/topics"] = 500  # un guasto momentaneo non è una capacità sparita
        c = await K.verifica(self.S, self.settings, c.id, http=f.http())
        self.assertEqual(len(await self.righe(M.AcdatRegistro, M.AcdatRegistro.azione == "capacita_cambiate")), 1)
        self.assertFalse(K.usabile(c, "bcf.segnalazioni"))
        self.assertLess(c.prossima_verifica, BM.adesso() + timedelta(hours=2))

    async def test_dichiarata_ma_non_servita(self):
        """Visto con SiteKeep 1.0.1: la BCF API è nell'elenco ma al suo indirizzo risponde la pagina web, con 200."""
        f = AcdatFinto()
        f.guasti["/bcf/3.0/projects"] = httpx.Response(200, content=b"<!doctype html><html></html>")
        c = await self.collega(f)
        self.assertEqual((c.stato, K.con_prove(c)["bcf.crea_segnalazioni"]["esito"]), ("parziale", "no"))
        self.assertIn("non segue lo standard", K.con_prove(c)["bcf.segnalazioni"]["motivo"])
        self.assertTrue(K.usabile(c, "documenti.selezione"))

    async def test_permesso_negato(self):
        f = AcdatFinto()
        f.guasti["document-versions"] = 403
        c = await self.collega(f)
        self.assertFalse(K.usabile(c, "documenti.invio"))
        self.assertIn("403", K.con_prove(c)["documenti.invio"]["motivo"])

    async def test_api_su_host_non_ammesso(self):
        f = AcdatFinto()
        f.indirizzi["bcf", "3.0"] = f.indirizzi["bcf", "2.1"] = "https://169.254.169.254/bcf"
        c = await self.collega(f)
        self.assertNotIn("bcf", c.capacita["api"])
        self.assertIn("non ammesso", K.con_prove(c)["bcf.progetti"]["motivo"])
        self.assertFalse(any("169.254" in str(r.url) for r in f.richieste))

    async def test_prove(self):
        c = await self.collega(AcdatFinto())
        K.segna_prova(c, "documenti.invio")
        self.assertEqual(K.con_prove(c)["documenti.invio"]["esito"], "si")
        K.segna_prova(c, "documenti.invio", R.NonPermesso("no", 403))  # riguarda quella richiesta
        self.assertEqual(K.con_prove(c)["documenti.invio"]["esito"], "si")
        K.segna_prova(c, "documenti.selezione", R.NonOfferto("L'ACDat non ha questa risorsa (404)", 404))
        self.assertFalse(K.usabile(c, "documenti.selezione"))


class Accesso(_ConDatabase):
    async def oauth(self, f, **campi):
        c = await self.collega(f, verifica=False, tipo_accesso="oauth2", client_id="aura", segreto_cifrato=cifra("segreto-client", CHIAVE), **campi)
        async with self.S() as db:
            f.token.add("vecchio")
            f.rinnovo["rin-1"] = True
            a = M.AcdatAccesso(collegamento_id=c.id, user_id="u1", username="mrossi")
            ACC.conserva(a, {"access_token": "vecchio", "refresh_token": "rin-1", "expires_in": 3600}, CHIAVE)
            db.add(a)
            await db.commit()
        return c

    async def accesso(self):
        return (await self.righe(M.AcdatAccesso))[0]

    async def test_codice_con_pkce(self):
        f = AcdatFinto()
        c = await self.collega(f, verifica=False, tipo_accesso="oauth2", client_id="aura", segreto_cifrato=cifra("segreto-client", CHIAVE), ambito="documents bcf")
        v, sfida = ACC.nuovo_verificatore()
        async with ACC.crea_cliente(self.S, self.settings, c, anonimo=True, http=f.http()) as cl:
            url = httpx.URL(await ACC.indirizzo_autorizzazione(cl, c, "https://aura.example.it/ritorno", "stato", sfida))
            self.assertEqual({k: url.params[k] for k in ("client_id", "scope", "code_challenge_method", "state")},
                             {"client_id": "aura", "scope": "documents bcf", "code_challenge_method": "S256", "state": "stato"})  # fmt: skip
            f.codici["cod"] = sfida
            r = await ACC.token_da_codice(cl, c, CHIAVE, "cod", v, "https://aura.example.it/ritorno")
            self.assertIn(r["access_token"], f.token)
            with self.assertRaises(R.Rifiutata):  # il codice vale una volta
                await ACC.token_da_codice(cl, c, CHIAVE, "cod", v, "https://aura.example.it/ritorno")

    async def test_rinnovo_a_rotazione(self):
        f = AcdatFinto()
        c = await self.oauth(f)
        async with self.S() as db:
            await db.execute(update(M.AcdatAccesso).values(scade_il=BM.adesso()))
            await db.commit()
        async with ACC.crea_cliente(self.S, self.settings, c, "u1", http=f.http()) as cl:
            self.assertEqual((await cl.utente())["id"], "tecnico@example.org")
        salvato = json.loads(decifra((await self.accesso()).token_cifrato, CHIAVE))
        self.assertTrue(salvato["rinnovo"].startswith("rin-") and salvato["rinnovo"] != "rin-1")
        # un secondo cliente usa quello nuovo, senza rinnovare
        prima = sum(r.url.path == "/oauth/token" for r in f.richieste)
        async with ACC.crea_cliente(self.S, self.settings, c, "u1", http=f.http()) as cl:
            await cl.utente()
        self.assertEqual(sum(r.url.path == "/oauth/token" for r in f.richieste), prima)

    async def test_401_rinnova_una_volta_sola(self):
        f = AcdatFinto()
        c = await self.oauth(f)
        f.token.discard("vecchio")
        async with ACC.crea_cliente(self.S, self.settings, c, "u1", http=f.http()) as cl:
            await cl.utente()
            f.guasti["current-user"] = 401
            with self.assertRaises(R.AccessoNecessario):
                await cl.utente()
        self.assertEqual(sum(r.url.path == "/oauth/token" for r in f.richieste), 2)

    async def test_rinnovo_rifiutato(self):
        f = AcdatFinto()
        c = await self.oauth(f)
        f.token.clear()
        f.rinnovo.clear()
        async with ACC.crea_cliente(self.S, self.settings, c, "u1", http=f.http()) as cl:
            with self.assertRaisesRegex(R.AccessoNecessario, "collega di nuovo"):
                await cl.utente()
        self.assertFalse((await self.accesso()).valido)
        self.assertEqual(sum(r.url.path == "/oauth/token" for r in f.richieste), 1)  # il rifiuto non si ripete
        async with self.S() as db:
            with self.assertRaises(R.AccessoNecessario):
                await ACC.utente_da_usare(db, c, "u1")

    async def test_chi_scrive_usa_il_suo_account(self):
        c = await self.oauth(AcdatFinto())
        async with self.S() as db:
            with self.assertRaises(R.AccessoNecessario):
                await ACC.utente_da_usare(db, c, "u2")
            a = await db.scalar(select(M.AcdatAccesso))
            c.accesso_servizio = a.id
            self.assertEqual(await ACC.utente_da_usare(db, c, "u2"), "u1")  # legge con quello dei lavori automatici
            self.assertEqual(await ACC.utente_da_usare(db, c, None), "u1")
            with self.assertRaises(R.AccessoNecessario):
                await ACC.utente_da_usare(db, c, "u2", scrive=True)

    async def test_credenziali_del_client(self):
        f = AcdatFinto()
        for nel_corpo in (False, True):
            c = await self.collega(f, tipo_accesso="client_credentials", client_id="aura", segreto_cifrato=cifra("segreto-client", CHIAVE), segreto_nel_corpo=nel_corpo)
            self.assertEqual(c.capacita["account"]["id"], "tecnico@example.org")
        c = await self.collega(f, tipo_accesso="client_credentials", client_id="aura", segreto_cifrato=cifra("sbagliato", CHIAVE))
        self.assertEqual(c.stato, "da_collegare")

    async def test_scaduto_non_perde_la_matrice(self):
        f = AcdatFinto()
        c = await self.oauth(f)
        c = await K.verifica(self.S, self.settings, c.id, user_id="u1", http=f.http())
        self.assertTrue(K.usabile(c, "bcf.segnalazioni"))
        f.token.clear()
        f.rinnovo.clear()
        c = await K.verifica(self.S, self.settings, c.id, user_id="u1", http=f.http())
        self.assertEqual(c.stato, "da_collegare")
        self.assertTrue(K.usabile(c, "bcf.segnalazioni"))

    async def test_niente_segreti_nei_log(self):
        f = AcdatFinto()
        with self.assertLogs(level=logging.DEBUG) as registro:
            logging.getLogger("x").debug("-")
            c = await self.oauth(f)
            async with self.S() as db:
                await db.execute(update(M.AcdatAccesso).values(scade_il=BM.adesso()))
                await db.commit()
            await K.verifica(self.S, self.settings, c.id, user_id="u1", http=f.http())
        testo = "\n".join(r for r in registro.output if "aiosqlite" not in r)
        for segreto in ("vecchio", "rin-1", "acc-", "segreto-client"):
            self.assertNotIn(segreto, testo)


class Segnalazioni(_ConDatabase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.f = AcdatFinto()
        self.c = await self.collega(self.f)
        self.p = await self.progetto(self.c)

    async def leggi(self, tutto=False):
        r = await allinea_progetto(self.S, self.settings, self.c, self.p, utente="mrossi", tutto=tutto, http=self.f.http())
        self.assertEqual(r["errori"], [])
        return r["segnalazioni"]

    async def cambia_qui(self, **campi):
        async with self.S() as db:
            await db.execute(update(BM.BimSegnalazione).values(**campi))
            await db.commit()

    async def legame(self):
        return (await self.righe(M.AcdatSegnalazione))[0]

    async def qui(self):
        return (await self.righe(BM.BimSegnalazione))[0]

    async def piano(self, *ids):
        async with self.cliente(self.f, self.c) as cl:
            return await S.piano(self.S, cl, self.c, self.p, list(ids), FUSO)

    async def invia(self, *ids):
        async with self.cliente(self.f, self.c) as cl:
            voci = await S.piano(self.S, cl, self.c, self.p, list(ids), FUSO)
            return await S.esegui(self.S, cl, self.c, self.p, voci, FUSO, "mrossi")

    async def test_in_entrata(self):
        g = self.f.nuovo_topic(description="Descrizione", labels=["B", "A"], due_date="2026-12-30T23:30:00Z", assigned_to="x@example.org")
        v = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        self.f.viste[g].append({"guid": v, "perspective_camera": TELECAMERA, "components": {"selection": [{"ifc_guid": "0aaaaaaaaaaaaaaaaaaaa1"}]},
                                "snapshot": {"snapshot_type": "png", "snapshot_data": __import__("base64").b64encode(PNG).decode()}})  # fmt: skip
        self.f.commenti[g].append({"guid": "11111111-bbbb-cccc-dddd-eeeeeeeeeeee", "date": "2026-12-24T09:00:00Z", "author": "y", "comment": "Ciao", "viewpoint_guid": v})
        r = await self.leggi()
        self.assertEqual({k: r[k] for k in ("create", "commenti", "viste")}, {"create": 1, "commenti": 1, "viste": 1})
        async with self.S() as db:
            from sqlalchemy.orm import undefer

            s = await db.scalar(select(BM.BimSegnalazione).options(undefer(BM.BimSegnalazione.viste)))
            cm = await db.scalar(select(BM.BimCommento))
        self.assertEqual((s.guid, s.numero, s.sede_id, s.contratto_id, s.etichette, s.scadenza.isoformat(), s.creato_da),
                         (g.lower(), 1, 7, 9, ["A", "B"], "2026-12-31", "esterno@example.org"))  # fmt: skip
        vista = json.loads(s.viste)[0]
        self.assertEqual((vista["format_version"], vista["snapshot"]["snapshot_type"], len(vista["components"]["selection"])), (2, "png", 1))
        self.assertEqual((cm.testo, cm.vista_guid, cm.data.hour), ("Ciao", v, 10))
        r = await self.leggi(True)  # rileggere non duplica
        self.assertEqual({k: r[k] for k in ("create", "aggiornate", "invariate", "commenti", "viste")},
                         {"create": 0, "aggiornate": 0, "invariate": 1, "commenti": 0, "viste": 0})  # fmt: skip

    async def test_cambiata_solo_di_la(self):
        g = self.f.nuovo_topic()
        await self.leggi()
        self.f.cambia(g, topic_status="Chiusa")
        self.assertEqual((await self.leggi())["aggiornate"], 1)
        self.assertEqual((await self.qui()).stato, "Chiusa")

    async def test_conflitto_mai_sovrascritto(self):
        g = self.f.nuovo_topic(description="uno")
        await self.leggi()
        self.f.cambia(g, topic_status="Chiusa")
        await self.cambia_qui(titolo="Titolo di AURA")
        for atteso in (1, 0):  # lo stesso conflitto si conta una volta
            self.assertEqual((await self.leggi())["conflitti"], atteso)
        s, a = await self.qui(), await self.legame()
        self.assertEqual((s.titolo, s.stato, self.f.topic[g]["title"], a.stato), ("Titolo di AURA", "Aperta", "Tubo contro trave", "conflitto"))
        self.assertEqual([(x["campo"], x["aura"], x["acdat"], x["prima"]) for x in S.confronto(a, s)],
                         [("titolo", "Titolo di AURA", "Tubo contro trave", "Tubo contro trave"), ("stato", "Aperta", "Chiusa", "Aperta")])  # fmt: skip
        self.assertEqual((await self.piano(s.id))[0]["azione"], "conflitto")
        # tenere AURA: non parte niente da solo, poi si invia
        async with self.S() as db:
            a, s = await db.get(M.AcdatSegnalazione, a.id), await db.get(BM.BimSegnalazione, s.id)
            S.risolvi(a, s, "aura", "mrossi")
            await db.commit()
        self.assertEqual(self.f.scritture, [])
        self.assertEqual((await self.invia(s.id))["riuscite"], 1)
        self.assertEqual((self.f.topic[g]["title"], self.f.topic[g]["topic_status"], self.f.topic[g]["description"]), ("Titolo di AURA", "Aperta", "uno"))
        self.assertEqual((await self.legame()).stato, "allineata")
        self.assertEqual((await self.leggi())["invariate"], 1)

    async def test_conflitto_tenendo_l_acdat(self):
        g = self.f.nuovo_topic()
        await self.leggi()
        self.f.cambia(g, title="Dall'ACDat")
        await self.cambia_qui(titolo="Da AURA")
        await self.leggi()
        async with self.S() as db:
            a, s = await db.scalar(select(M.AcdatSegnalazione)), await db.scalar(select(BM.BimSegnalazione))
            S.risolvi(a, s, "acdat", "mrossi")
            await db.commit()
        self.assertEqual(((await self.qui()).titolo, (await self.legame()).stato), ("Dall'ACDat", "allineata"))

    async def test_prima_volta_con_lo_stesso_guid(self):
        g = self.f.nuovo_topic()
        async with self.S() as db:
            db.add(BM.BimSegnalazione(ente_id=self.ente, guid=g.lower(), numero=1, titolo="Importata da un file", tipo="Clash", stato="Aperta"))
            await db.commit()
        self.assertEqual((await self.leggi())["conflitti"], 1)
        self.assertEqual((await self.qui()).titolo, "Importata da un file")

    async def test_eliminata_e_sparita(self):
        g = self.f.nuovo_topic()
        await self.leggi()
        await self.cambia_qui(eliminato_il=BM.adesso())
        self.f.cambia(g, title="Nuovo")
        await self.leggi()
        await self.leggi()
        self.assertEqual(((await self.legame()).stato, (await self.qui()).titolo), ("eliminata_qui", "Tubo contro trave"))
        await self.cambia_qui(eliminato_il=None)
        self.f.topic.clear()
        self.assertEqual((await self.leggi())["sparite"], 1)
        self.assertIsNone((await self.qui()).eliminato_il)

    async def test_senza_pagine(self):
        """Un servizio che non conosce $top e $skip manda sempre tutto: si legge una volta e basta."""
        for _ in range(3):
            self.f.nuovo_topic()
        self.f.odata = False
        self.assertEqual((await self.leggi())["create"], 3)

    async def test_un_topic_illeggibile_non_ferma_gli_altri(self):
        self.f.nuovo_topic(guid="non-un-guid")
        self.f.nuovo_topic(labels="testo", due_date="domani", title=None)
        r = await self.leggi()
        self.assertEqual((r["create"], len(r["avvisi"])), (1, 1))
        self.assertEqual((await self.qui()).titolo, "Senza titolo")

    async def _nuova(self, **campi):
        vista = {"guid": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", "format_version": 2, "perspective_camera": TELECAMERA}
        async with self.S() as db:
            s = BM.BimSegnalazione(ente_id=self.ente, guid="99999999-bbbb-cccc-dddd-eeeeeeeeeeee", numero=5, titolo="Da AURA", tipo="Problema", stato="Aperta",
                                   viste=json.dumps([vista]), **campi)  # fmt: skip
            db.add(s)
            await db.flush()
            db.add(BM.BimCommento(segnalazione_id=s.id, guid="88888888-bbbb-cccc-dddd-eeeeeeeeeeee", testo="Nota", autore="mrossi", vista_guid=vista["guid"]))
            await db.commit()
            return s

    async def test_invio_nuova(self):
        s = await self._nuova(priorita="Urgentissima")
        voce = (await self.piano(s.id))[0]
        self.assertEqual((voce["azione"], len(voce["viste"]), len(voce["commenti"])), ("crea", 1, 1))
        self.assertTrue(any("Urgentissima" in a for a in voce["avvisi"]))
        self.assertEqual(self.f.scritture, [])  # l'anteprima non scrive
        r = await self.invia(s.id)
        self.assertEqual((r["riuscite"], r["segnalazioni"][0]["commenti"], r["segnalazioni"][0]["viste"]), (1, 1, 1))
        g = s.guid
        self.assertNotIn("format_version", self.f.viste[g][0])
        self.assertEqual(self.f.commenti[g][0]["viewpoint_guid"], "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
        self.assertEqual((await self.piano(s.id))[0]["azione"], "niente")
        c = (await self.righe(M.AcdatCollegamento))[0]
        self.assertTrue(all(K.con_prove(c)[k]["esito"] == "si" for k in ("bcf.crea_segnalazioni", "bcf.crea_viste", "bcf.crea_commenti")))
        r = await self.leggi(True)  # quello che torna indietro non si duplica
        self.assertEqual((r["create"], r["conflitti"], r["commenti"], r["viste"]), (0, 0, 0, 0))

    async def test_invio_a_un_servizio_che_cambia_i_guid(self):
        self.f.guid_suoi = True
        s = await self._nuova()
        await self.invia(s.id)
        r = await self.leggi(True)
        self.assertEqual((r["create"], r["commenti"], r["viste"], len(await self.righe(BM.BimSegnalazione))), (0, 0, 0, 1))
        self.assertEqual((await self.piano(s.id))[0]["azione"], "niente")

    async def test_invio_interrotto_riprende(self):
        s = await self._nuova()
        self.f.guasti["/comments"] = 500
        with self.subTest("a metà"):
            async with self.cliente(self.f, self.c) as cl:
                self.f.guasti = {}
                voci = await S.piano(self.S, cl, self.c, self.p, [s.id], FUSO)
                self.f.guasti = {"POST /bcf/3.0/projects/P1/topics/" + s.guid + "/comments": 500}
                r = await S.esegui(self.S, cl, self.c, self.p, voci, FUSO, "mrossi")
            self.assertTrue(r["segnalazioni"][0]["parziale"])
        self.f.guasti = {}
        voce = (await self.piano(s.id))[0]
        self.assertEqual((voce["azione"], len(voce["viste"]), len(voce["commenti"])), ("aggiungi", 0, 1))

    async def test_modifica_tiene_i_campi_che_aura_non_ha(self):
        g = self.f.nuovo_topic(stage="Esecuzione", reference_links=["https://example.org/x"], description="d")
        await self.leggi()
        await self.cambia_qui(titolo="Cambiato")
        self.assertEqual((await self.piano((await self.qui()).id))[0]["campi"], [{"nome": "Titolo", "prima": "Tubo contro trave", "dopo": "Cambiato"}])
        await self.invia((await self.qui()).id)
        t = self.f.topic[g]
        self.assertEqual((t["title"], t["stage"], t["reference_links"], t["description"]), ("Cambiato", "Esecuzione", ["https://example.org/x"], "d"))

    async def test_impronta(self):
        s = await self._nuova()
        prima = S.impronta_piano(self.c, self.p, await self.piano(s.id))
        self.assertEqual(prima, S.impronta_piano(self.c, self.p, await self.piano(s.id)))
        await self.cambia_qui(titolo="Altro")
        self.assertNotEqual(prima, S.impronta_piano(self.c, self.p, await self.piano(s.id)))

    async def test_scrittura_non_permessa(self):
        self.f.estensioni["project_actions"] = []
        self.c = await K.verifica(self.S, self.settings, self.c.id, http=self.f.http())
        s = await self._nuova()
        self.assertEqual((await self.piano(s.id))[0]["azione"], "non_permesso")
        self.assertEqual((await self.invia(s.id))["segnalazioni"], [])
        self.assertEqual(self.f.scritture, [])


class Documenti(_ConDatabase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.f = AcdatFinto()
        self.c = await self.collega(self.f)
        self.p = await self.progetto(self.c)

    async def prendi(self, id_: str, n: int = 1, **opzioni) -> M.AcdatDocumento:
        async with self.cliente(self.f, self.c) as cl:
            v = await cl.versione(self.f.versione(id_, n)["links"]["document_version"]["url"])
            async with self.S() as db:
                d = await D.accoda(db, self.c, self.p, v, FUSO, opzioni=opzioni or None, utente="mrossi")
                await db.commit()
            return await D.importa(self.S, None, cl, d.id)

    async def test_ifc_diventa_versione(self):
        i = self.f.nuovo_documento(IFC)
        self.f.metadati = [{"name": "SHA-256", "value": [hashlib.sha256(IFC).hexdigest()], "data_type": "string"}]
        d = await self.prendi(i, disciplina="strutturale")
        (m,), (v,) = await self.righe(BM.BimModello), await self.righe(BM.BimVersione)
        self.assertEqual((m.sede_id, m.contratto_id, m.disciplina, m.titolo, v.numero, v.stato), (7, 9, "strutturale", "Modello", 1, "in_coda"))
        self.assertEqual((self.base / v.cartella / A.ORIGINALE).read_bytes(), IFC)
        self.assertEqual((d.stato, d.versione_id, d.metadati[0]["nome"]), ("importato", v.id, "SHA-256"))
        self.f.metadati = []
        self.f.nuovo_documento(IFC2, id_=i)
        await self.prendi(i, 2)  # stesso documento, stesso modello
        self.assertEqual([x.numero for x in await self.righe(BM.BimVersione)], [1, 2])
        self.assertEqual(len(await self.righe(BM.BimModello)), 1)
        self.assertEqual(list((self.base / A.CARICAMENTI).iterdir()), [])

    async def test_altro_file_e_deposito(self):
        self.f.deposito = True
        d = await self.prendi(self.f.nuovo_documento(b"%PDF", "../../Relazione.pdf", "Relazione"))
        self.assertTrue(d.percorso.startswith("_acdat/") and d.percorso.endswith("/Relazione.pdf"))
        self.assertEqual((self.base / d.percorso).read_bytes(), b"%PDF")

    async def test_rifiuti(self):
        i = self.f.nuovo_documento(b"MZ", "programma.exe")
        with self.assertRaisesRegex(D.ErroreDocumento, "non ammesso"):
            await self.prendi(i)
        for id_, prepara, errore in (("a", {}, A.ErroreArchivio), ("b", {"dimensione": 9999}, R.RispostaNonValida)):
            self.f.nuovo_documento(b"non un ifc" if id_ == "a" else IFC, id_=id_)
            self.f.documenti[id_][0] |= prepara
            with self.assertRaises(errore):
                await self.prendi(id_)
        self.f.nuovo_documento(IFC, id_="c")
        self.f.metadati = [{"name": "sha256", "value": ["0" * 64], "data_type": "string"}]
        with self.assertRaisesRegex(R.RispostaNonValida, "impronta"):
            await self.prendi("c")
        self.assertEqual((await self.righe(BM.BimModello), await self.righe(BM.BimVersione)), ([], []))
        self.assertEqual([x for x in self.base.rglob("*") if x.is_file()], [])

    async def test_versioni_nuove(self):
        i = self.f.nuovo_documento(IFC)
        await self.prendi(i)
        self.f.nuovo_documento(IFC2, id_=i)
        for automatico, stato in ((False, "proposto"), (True, "in_coda")):
            async with self.S() as db:
                await db.execute(update(M.AcdatProgetto).values(importa_nuovi=automatico))
                await db.commit()
                self.p = await db.get(M.AcdatProgetto, self.p.id)
            r = await allinea_progetto(self.S, self.settings, self.c, self.p, http=self.f.http())
            self.assertEqual(r["errori"], [])
            self.assertEqual((await self.righe(M.AcdatDocumento, M.AcdatDocumento.indice_esterno == 2))[0].stato, stato)
        self.f.nuovo_documento(IFC, id_=i)
        await allinea_progetto(self.S, self.settings, self.c, self.p, http=self.f.http())
        self.assertEqual((await self.righe(M.AcdatDocumento, M.AcdatDocumento.indice_esterno == 3))[0].stato, "in_coda")

    async def _invia(self):
        d = await self.prendi(self.f.nuovo_documento(IFC))
        async with self.S() as db:
            file = await D.piano_invio(db, self.c, self.p, [d.versione_id])
            for x in file:
                x["sessione"], x["documento_id"] = "s-1", None
            o = M.AcdatOperazione(ente_id=self.ente, collegamento_id=self.c.id, progetto_id=self.p.id, user_id="u1", username="mrossi", tipo="invio_documenti",
                                  dati={"file": file}, scade_il=BM.adesso())  # fmt: skip
            db.add(o)
            await db.commit()
        async with self.cliente(self.f, self.c) as cl:
            r = await cl.apri_invio([{"file_name": "modello.ifc", "session_file_id": "s-1"}], "https://aura.example.it/ritorno")
            return await D.invia(self.S, cl, o.id, f"{BASE}/documents/1.0/istruzioni/{r['url'].split('=')[1]}")

    async def test_invio_a_parti(self):
        for deposito, cornice in ((False, False), (True, True)):
            self.f.deposito, self.f.cornice = deposito, cornice
            r = await self._invia()
            self.assertEqual((r["riusciti"], r["file"][0]["errore"]), (1, None))
            contenuto = self.f.documenti[r["file"][0]["documento_id"]][-1]["contenuto"]
            meta = len(IFC) // 2
            self.assertEqual(contenuto, b"<<" + IFC[:meta] + b">>" + b"<<" + IFC[meta:] + b">>" if cornice else IFC)
            async with self.S() as db:  # per il secondo giro
                await db.execute(M.AcdatDocumento.__table__.delete())
                await db.commit()
        parti = [x for x in self.f.richieste if "/parte/" in x.url.path]
        self.assertTrue(all(x.headers["x-deposito"] == "si" and x.headers["Host"] != "cattivo.example" for x in parti))

    async def test_invio_con_token_a_un_altro_host(self):
        self.f.deposito = self.f.autorizza_deposito = True
        r = await self._invia()
        self.assertIn("credenziali a un altro host", r["file"][0]["errore"])
        self.assertEqual(self.f.annullati, ["s-1"])
        self.assertEqual(self.f.parti, {})


if __name__ == "__main__":
    unittest.main()
