"""Contabilità → Liquidazione via HTTP (23/12/2026) sul campione in SQLite: prelievo dalla cartella, elenco e permessi, firma
(CAdES e PAdES), ricarico in blocco, contratti, e-mail agli amministrativi con un server SMTP finto, doppio invio, errori,
liquidazione, rinvio, copia nella cartella del contratto. Persone e fatture inventate.

    cd api/tests && python test_contabilita_liquidazione_api.py
"""

from __future__ import annotations

import asyncio
import io
import os
import smtplib
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from pypdf import PdfReader  # noqa: E402
from sqlalchemy import select, text, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from common.config import Settings  # noqa: E402
from common.tests import fatture_finte as FF  # noqa: E402
from common.tests.firme_finte import Persona  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

B = "/api/v1/contabilita/liquidazione"
CF = "BNCPLA70A01H501S"
UTENTI = {  # contratti del campione: 1, 2, 4 di Paolo Bianco; 5 di Luca Verdi
    "p.bianco": ("RUP", "paolo.bianco@ausl.example.it", "Paolo Bianco"),
    "l.verdi": ("RUP", "luca.verdi@ausl.example.it", "Luca Verdi"),
    "amm": ("AMMINISTRATIVI", "amm@esempio.it", "Ada Neri"),
    "admin2": ("ADMIN", "admin@esempio.it", "Admin Prova"),
    "tec": ("TECNICI", "tec@esempio.it", "Teo Tecnico"),
}


class Smtp:
    """Server di posta finto: conserva i messaggi veri; `guasto` lo fa fallire."""

    messaggi: list = []
    guasto: Exception | None = None
    guasto_dopo: int | None = None

    def __init__(self, *_a, **_k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def starttls(self, **_):
        pass

    def send_message(self, m):
        if self.guasto and (self.guasto_dopo is None or len(self.messaggi) >= self.guasto_dopo):
            raise self.guasto
        self.messaggi.append(m)
        return {}


class LiquidazioneApi(unittest.TestCase):
    def setUp(self):
        from main import create_app

        self.t = tempfile.TemporaryDirectory()
        base = Path(self.t.name)
        self.archivio = base / "CONTRATTI"
        for x in ("FATTURE", "25/L/25L07_DV_CaldaiaRiccione"):
            (self.archivio / x).mkdir(parents=True)
        self.url = f"sqlite+aiosqlite:///{base}/prova.db"
        prepara_db(self.url)
        asyncio.run(self._prepara())
        Smtp.messaggi, Smtp.guasto, Smtp.guasto_dopo = [], None, None
        for p in (mock.patch.dict(os.environ, {"AURA_ARCHIVIO_CONTRATTI": str(self.archivio)}), mock.patch.object(smtplib, "SMTP", Smtp)):
            p.start()
            self.addCleanup(p.stop)
        self.app = create_app(Settings(_env_file=None, database_url=self.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl", llm_provider="ollama",
                                       llm_model="prova", archivio_dir=str(base / "archivio"), chiave_cifratura="chiave-di-prova",
                                       secondo_fattore_amministratori=False))  # fmt: skip
        self.rup, self.altro, self.amm = self._c("p.bianco"), self._c("l.verdi"), self._c("amm")
        self.bianco = Persona("Paolo", "Bianco", CF)

    def tearDown(self):
        self.t.cleanup()

    async def _prepara(self):
        from auth import password as pw

        from common import gruppi as G
        from common.contratti.modelli import RupAnagrafica
        from common.contratti.rup_anagrafica import impronta_cf
        from common.models import Ente, GruppoVoce, User
        from common.nocobase.modelli import Cig, Contratto

        motore = create_async_engine(self.url)
        async with AsyncSession(motore) as db:
            ente = (await db.scalars(select(Ente).where(Ente.codice == "ausl"))).one()
            ente.smtp_json = {"host": "smtp.esempio.it", "mittente": "AURA <aura@esempio.it>"}
            self.ente_id = ente.id
            gruppi = await G.assicura_gruppi(db, ente.id)
            for nome, (gruppo, email, completo) in UTENTI.items():
                u = User(ente_id=ente.id, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD), email=email, nome_completo=completo)
                G.assegna(u, gruppi[gruppo])
                db.add(u)
                if gruppo != "ADMIN":
                    gv = await db.get(GruppoVoce, (gruppi[gruppo].id, "contabilita.liquidazione"))
                    if gv is None:
                        db.add(GruppoVoce(gruppo_id=gruppi[gruppo].id, voce="contabilita.liquidazione", permesso="usa"))
                    else:
                        gv.permesso = "usa"
                    await db.flush()
            db.add(RupAnagrafica(ente_id=ente.id, rup_id=1, email="paolo.bianco@ausl.example.it", codice_fiscale_impronta=impronta_cf(CF, "chiave-di-prova")))
            await db.execute(update(Contratto).where(Contratto.id == 1).values(cig=FF.CIG1))
            await db.execute(update(Cig).where(Cig.contratto_id == 1).values(cig=FF.CIG1))
            await db.execute(update(Contratto).where(Contratto.id == 5).values(cig=FF.CIG2))
            await db.commit()
        await motore.dispose()

    def _sql(self, sql: str):
        async def f():
            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                r = await c.execute(text(sql))
                righe = r.all() if r.returns_rows else None
            await motore.dispose()
            return righe

        return asyncio.run(f())

    def _c(self, nome):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": nome, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _x(self, c, metodo, percorso, corpo=None, stato=200, **k):
        r = getattr(c, metodo)(B + percorso, base_url=ENTE, **({"json": corpo} if corpo is not None else {}), **k)
        self.assertEqual(r.status_code, stato, r.data[:900])
        return r.get_json() if r.is_json else r.data

    def _deponi(self, **file: bytes):
        for nome, contenuto in file.items():
            nome = nome.replace("__", ".")
            (self.archivio / "FATTURE" / nome).write_bytes(contenuto)

    def _elenco(self, c, **q):
        return self._x(c, "get", "/fatture", query_string=q)

    def _per_numero(self, c=None):
        return {f["numero"]: f for f in self._elenco(c or self.rup)["fatture"]}

    def _carica(self, c, file, stato=200, **campi):
        return self._x(c, "post", "/firmati", stato=stato, data={"file": [(io.BytesIO(b), n) for n, b in file], **campi}, content_type="multipart/form-data")

    def _lotto(self, ids, c=None, **altro):
        c = c or self.rup
        lotto = self._x(c, "post", "/lotti", {"fatture": ids, "contenuto": "pdf", "conferma_avvisi": True, **altro}, 201)["lotto"]
        while lotto["da_preparare"]:
            lotto = self._x(c, "post", f"/lotti/{lotto['id']}/prepara")
        return lotto

    def _zip(self, lotto, c=None) -> dict[str, bytes]:
        with zipfile.ZipFile(io.BytesIO(self._x(c or self.rup, "get", f"/lotti/{lotto['id']}/zip"))) as z:
            return {n: z.read(n) for n in z.namelist()}

    def _firmate(self, *file: bytes):
        """Preleva, firma tutto quello che il RUP vede e conferma i contratti; [fatture]."""
        self._deponi(**{f"f{i}__xml": b for i, b in enumerate(file)})
        self._x(self.rup, "post", "/preleva", {})
        ids = [f["id"] for f in self._elenco(self.rup, stato="da_esaminare")["fatture"]]
        originali = self._zip(self._lotto(ids))
        r = self._carica(self.rup, [(n.replace(".pdf", "-signed.pdf"), self.bianco.pades(b)) for n, b in originali.items()])
        self.assertEqual(r["accettati"], len(ids), r)
        self._x(self.rup, "post", "/fatture/conferma-contratti", {"fatture": ids})
        return ids

    # ------------------------------------------------------------------ prove

    def test_giro_completo(self):
        self._deponi(a__xml=FF.semplice(), b__xml=FF.semplice("13/PA", cig_=FF.CIG2, cup=None), c__xml=FF.semplice("14/PA", cig_=None, cup=None),
                     rotto__xml=b"<ciao/>", meta__xml=FF.metadati("a.xml", "123"))  # fmt: skip
        r = self._x(self.rup, "post", "/preleva", {})
        self.assertEqual((r["fonte"], r["nuove"], r["rimasti"]), ("cartella", 3, 0))
        self.assertIn("FATTURE", r["descrizione"])
        per_file = {x["file"]: x for x in r["file"]}
        self.assertEqual(per_file["rotto.xml"]["esito"], "scartata")
        self.assertNotIn("meta.xml", per_file)
        self.assertNotIn("numero", per_file["b.xml"])  # è di un altro RUP: niente dati
        r = self._x(self.rup, "post", "/preleva", {})  # di nuovo: niente di nuovo, il file rotto si ritenta
        self.assertEqual((r["nuove"], r["gia_presi"], [x["file"] for x in r["file"]]), (0, 4, ["rotto.xml"]))
        self._deponi(copia_di_a__xml=FF.semplice())
        self.assertEqual(self._x(self.rup, "post", "/preleva", {})["nuove"], 0)
        self.assertEqual((self.archivio / "FATTURE" / "a.xml").read_bytes(), FF.semplice())

        # chi vede che cosa
        self.assertEqual({k: set(self._per_numero(c)) for k, c in (("rup", self.rup), ("altro", self.altro), ("amm", self.amm), ("tec", self._c("tec")))},
                         {"rup": {"12/PA", "14/PA"}, "altro": {"13/PA", "14/PA"}, "amm": {"12/PA", "13/PA", "14/PA"}, "tec": set()})  # fmt: skip
        f = self._per_numero()
        a, c = f["12/PA"], f["14/PA"]
        self.assertEqual((a["stato"], a["contratti"][0]["codice"], a["contratti"][0]["proposta"], a["totale"]), ("da_esaminare", "25L07", False, "12200.00"))
        self.assertLess(a["giorni"], 0)
        di_verdi = self._per_numero(self.altro)["13/PA"]["id"]
        for metodo, percorso in (("get", f"/fatture/{di_verdi}"), ("get", f"/fatture/{di_verdi}/leggibile"), ("get", f"/fatture/{di_verdi}/originale")):
            self._x(self.rup, metodo, percorso, stato=404)
        self._x(self.rup, "put", f"/fatture/{di_verdi}/contratti", {"quote": []}, 404)
        self._x(self.rup, "post", "/lotti", {"fatture": [di_verdi], "contenuto": "pdf"}, 422)
        self.assertEqual(self._x(self.amm, "get", "/fatture", query_string={"rup": "luca.verdi@ausl.example.it"})["trovate"], 1)
        testo = PdfReader(io.BytesIO(self._x(self.rup, "get", f"/fatture/{a['id']}/leggibile"))).pages[0].extract_text()
        for x in ("12/PA", "Impresa Esempio", FF.CIG1, "12.200,00", "scissione dei pagamenti"):
            self.assertIn(x, testo)
        self.assertNotIn(FF.IBAN, testo)

        # firma con attestazione: solo le frasi spuntate
        sit = self._x(self.rup, "get", "/situazione")
        voci = sit["impostazioni"]["attestazione"]["voci"]
        self.assertEqual((sit["ruolo"], [x["disponibile"] for x in sit["canali"]]), ("rup", [True, True]))
        self._x(self.rup, "post", "/lotti", {"fatture": [a["id"]], "contenuto": "attestazione", "conferma_avvisi": True}, 422)
        lotto = self._lotto([a["id"], c["id"]], contenuto="attestazione", conferme=[voci[0], "frase mai proposta"])
        originali = self._zip(lotto)
        nome_a = next(n for n in originali if "12-PA" in n)
        self.assertRegex(nome_a, r"^F-[2-9A-Z]{4}_Impresa-Esempio-S-r-l_12-PA\.pdf$")
        testo = PdfReader(io.BytesIO(originali[nome_a])).pages[0].extract_text()
        self.assertIn(voci[0][:40], testo)
        self.assertNotIn("nulla osta", testo)
        self.assertNotIn("mai proposta", testo)
        self.assertEqual(self._per_numero()["12/PA"]["stato"], "in_firma")

        # ricarico: uno buono, uno senza firma, uno estraneo, uno manomesso
        nome_c = next(n for n in originali if n != nome_a)
        manomesso = bytearray(self.bianco.pades(originali[nome_c]))
        manomesso[len(originali[nome_c]) + 5] ^= 1
        r = self._carica(self.rup, [("qualunque nome.p7m", self.bianco.cades(originali[nome_a])), (nome_c, originali[nome_c]),
                                    ("estraneo.pdf", FF.pdf("altro")), ("x_" + nome_c, bytes(manomesso))])  # fmt: skip
        self.assertEqual([e["esito"] for e in r["esiti"]], ["firmato", "non_firmato", "non_riconosciuto", "firma_non_valida"], r)
        self.assertEqual(r["esiti"][0]["firme"][0]["firmatario"], "PAOLO BIANCO")
        self.assertNotIn(CF, str(r))
        r = self._carica(self.rup, [("uno.p7m", self.bianco.cades(originali[nome_a]))])
        self.assertEqual(r["esiti"][0]["esito"], "doppio")
        self.assertEqual(self._carica(self.rup, [("uno.p7m", self.bianco.cades(originali[nome_a]))], sostituisci="1")["esiti"][0]["esito"], "sostituito")
        r = self._carica(self.rup, [(nome_c, self.bianco.pades(originali[nome_c]))])
        self.assertEqual(r["accettati"], 1)

        # contratto: bloccata finché non è confermato, o con il motivo
        an = self._x(self.rup, "post", "/trasmissioni/anteprima", {"fatture": [a["id"], c["id"]]})
        self.assertEqual([len(an["parti"]), [x["id"] for x in an["bloccate"]]], [1, [c["id"]]])  # il CIG assegna da solo, senza CIG serve il motivo
        corpo = {"fatture": [a["id"], c["id"]], "chiave": "chiave-di-prova-0001"}
        self._x(self.rup, "post", "/trasmissioni", corpo, 422)
        self.assertEqual(self._x(self.rup, "post", "/fatture/conferma-contratti", {"fatture": [a["id"], c["id"]]})["fatte"], [])
        self._x(self.rup, "put", f"/fatture/{c['id']}/senza-cig", {"motivo": "boh"}, 422)
        self._x(self.rup, "put", f"/fatture/{c['id']}/senza-cig", {"motivo": "Spesa economale, il CIG non è richiesto"})
        an = self._x(self.rup, "post", "/trasmissioni/anteprima", {"fatture": [a["id"], c["id"]], "nota": "Urgente"})
        self.assertEqual(([x["email"] for x in an["destinatari"]], an["bloccate"], an["rispondi_a"]), (["amm@esempio.it"], [], "paolo.bianco@ausl.example.it"))
        self._x(self.rup, "post", "/trasmissioni", {**corpo, "destinatari": ["estraneo@altrove.it"]}, 422)
        self.assertEqual(Smtp.messaggi, [])

        # invio, poi la stessa richiesta: un'e-mail sola
        r = self._x(self.rup, "post", "/trasmissioni", {**corpo, "nota": "Urgente", "salva_nel_contratto": True})
        self.assertEqual((r["trasmissione"]["stato"], r["gia_inviata"]), ("inviata", False), r)
        self.assertTrue(self._x(self.rup, "post", "/trasmissioni", corpo)["gia_inviata"])
        self._x(self.rup, "post", "/trasmissioni", {**corpo, "chiave": "chiave-di-prova-0002"}, 422)  # già trasmessa
        self.assertEqual(len(Smtp.messaggi), 1)
        m = Smtp.messaggi[0]
        self.assertEqual((m["Reply-To"], m["To"]), ("paolo.bianco@ausl.example.it", "amm@esempio.it"))
        allegati = {x.get_filename(): x.get_payload(decode=True) for x in m.iter_attachments()}
        self.assertEqual(len(allegati), 4)
        self.assertIn(FF.semplice(), allegati.values())
        corpo_testo = m.get_body(("plain",)).get_content()
        for x in ("Urgente", FF.CIG1, FF.CUP1, "25L07", "10.000,00", "12.200,00", "Spesa economale"):
            self.assertIn(x, corpo_testo)
        self.assertEqual([p.name for p in (self.archivio / "25/L/25L07_DV_CaldaiaRiccione/49_Contab").iterdir()], [nome_a + ".p7m"])
        self.assertEqual(self._x(self.rup, "post", "/fatture/salva-nel-contratto", {"fatture": [a["id"]]}), {"salvati": [], "avvisi": []})
        self.assertEqual(self._carica(self.rup, [("z.p7m", self.bianco.cades(originali[nome_a]))], sostituisci="1")["esiti"][0]["esito"], "gia_trasmessa")
        self._x(self.rup, "put", f"/fatture/{a['id']}/contratti", {"quote": [{"contratto_id": 2}]}, 422)

        # amministrativi: rimandano una, liquidano l'altra
        self._x(self.rup, "post", "/fatture/liquida", {"voci": [{"fattura_id": a["id"]}], "data": "2026-12-20", "atto": "DET 1"}, 403)
        r = self._x(self.amm, "post", "/fatture/rimanda", {"fatture": [c["id"]], "motivo": "Manca il DURC"})
        self.assertEqual((r["fatte"], r["email"]), ([c["id"]], 1))
        self.assertIn("Manca il DURC", self._sql("SELECT testo FROM notifiche_email WHERE destinatario = 'paolo.bianco@ausl.example.it'")[0][0])
        x = self._per_numero()["14/PA"]
        self.assertEqual((x["stato"], x["rimandata"], x["motivo"]), ("da_esaminare", True, "Manca il DURC"))
        r = self._x(self.amm, "post", "/fatture/liquida", {"voci": [{"fattura_id": a["id"], "importo": "99999999"}], "data": "2026-12-20", "atto": "DET 1"})
        self.assertEqual(len(r["escluse"]), 1)
        r = self._x(self.amm, "post", "/fatture/liquida", {"voci": [{"fattura_id": a["id"]}, {"fattura_id": c["id"]}], "data": "2026-12-20", "atto": "DET 1"})
        self.assertEqual((r["fatte"], len(r["escluse"])), ([a["id"]], 1))
        s = self._x(self.amm, "get", f"/fatture/{a['id']}")
        self.assertEqual((s["stato"], s["stato_fattura"], s["importo_liquidato"], s["atto"]), ("liquidata", "liquidata", "10000.00", "DET 1"))
        azioni = [e["azione"] for e in reversed(s["storia"])]
        self.assertEqual(azioni[0], "prelevata")
        self.assertEqual(azioni[-3:], ["trasmessa", "salvata", "liquidata"])
        # la rimandata riparte con il documento già firmato
        self._x(self.rup, "post", "/fatture/stato", {"fatture": [c["id"]], "azione": "riprendi"})
        self.assertEqual(self._x(self.rup, "post", "/trasmissioni", {"fatture": [c["id"]], "chiave": "chiave-di-prova-0003"})["trasmissione"]["stato"], "inviata")
        self.assertEqual(len(self._x(self.rup, "get", "/trasmissioni")["trasmissioni"]), 2)
        self.assertEqual(self._x(self.altro, "get", "/trasmissioni")["trasmissioni"], [])

    def test_firmato_libero_e_da_liquidare(self):
        """Il firmato di una fattura senza lotto, la trasmissione senza e-mail e la pagina degli Amministrativi scelti."""
        self._deponi(a__xml=FF.semplice(), b__xml=FF.semplice("15/PA"))
        self._x(self.rup, "post", "/preleva", {})
        f = {n: x["id"] for n, x in self._per_numero().items()}
        a, b = f["12/PA"], f["15/PA"]

        def carica(c, i, contenuto, nome="firmato.p7m", stato=200, **campi):
            return self._x(c, "post", f"/fatture/{i}/firmato", stato=stato, data={"file": (io.BytesIO(contenuto), nome), **campi}, content_type="multipart/form-data")

        estraneo, verdi = FF.pdf("stampa del gestionale"), Persona("Luca", "Verdi", "VRDLCU70A01H501S")
        carica(self.rup, a, estraneo, "x.pdf", 422)  # senza firma
        carica(self.rup, a, self.bianco.cades(FF.semplice("15/PA")), stato=422)  # è l'altra fattura
        self.assertEqual(carica(self.rup, a, verdi.cades(estraneo), stato=409)["detail"]["codice"], "altra_persona")
        carica(self.amm, a, self.bianco.cades(estraneo), stato=403)
        s = carica(self.rup, a, self.bianco.cades(estraneo))  # stampa firmata: non è il file di AURA, lo dice
        self.assertEqual(s["stato"], "firmata")
        self.assertTrue(any("non è quello che AURA conosce" in x for x in s["firma"]["verifica"]["avvisi"]), s["firma"])
        s = carica(self.rup, b, self.bianco.cades(FF.semplice("15/PA")))  # il file originale firmato
        self.assertEqual((s["stato"], s["firma"]["verifica"]["avvisi"]), ("firmata", []))
        self.assertEqual(self._x(self.rup, "get", "/situazione")["lotti"], [])

        self._x(self.rup, "post", "/fatture/conferma-contratti", {"fatture": [a, b]})
        t = self._x(self.rup, "post", "/trasmissioni", {"fatture": [a, b], "chiave": "chiave-di-prova-0200", "canale": "pagina"})["trasmissione"]
        self.assertEqual((t["stato"], t["destinatari"], Smtp.messaggi), ("inviata", [], []))
        self._x(self.rup, "post", "/fatture/firmati/zip", {}, 403)
        with zipfile.ZipFile(io.BytesIO(self._x(self.amm, "post", "/fatture/firmati/zip", {}))) as z:
            self.assertEqual(sorted(z.read(n) for n in z.namelist() if n.endswith(".p7m"))[0][:1], b"0")
            self.assertEqual(len(z.namelist()), 2)
        with zipfile.ZipFile(io.BytesIO(self._x(self.amm, "post", "/fatture/firmati/zip", {"fatture": [a]}))) as z:
            self.assertEqual(len(z.namelist()), 1)

        # scelto un altro amministrativo: chi non è scelto vede ma non liquida
        async def scegli():
            from common import destinatari_email as DE
            from common import gruppi as G
            from common.models import User

            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                gruppi = await G.assicura_gruppi(db, self.ente_id)
                u = User(ente_id=self.ente_id, username="amm2", origine="LOCALE", password_hash="x", nome_completo="Bea Blu")  # senza e-mail
                G.assegna(u, gruppi["AMMINISTRATIVI"])
                db.add(u)
                await db.flush()
                await DE.imposta(db, self.ente_id, "liquidazioni", [u.id])
                await db.commit()
            await motore.dispose()

        corpo = {"voci": [{"fattura_id": a}], "data": "2026-12-20"}
        self.assertTrue(self._x(self.amm, "get", "/situazione")["liquida"])
        asyncio.run(scegli())
        self.assertFalse(self._x(self.amm, "get", "/situazione")["liquida"])
        self._x(self.amm, "post", "/fatture/liquida", corpo, 403)
        self._sql("DELETE FROM email_destinatari")
        self.assertEqual(self._x(self.amm, "post", "/fatture/liquida", corpo)["fatte"], [a])  # l'atto è facoltativo
        self.assertIsNone(self._x(self.amm, "get", f"/fatture/{a}")["atto"])
        carica(self.rup, a, self.bianco.cades(estraneo), stato=422)  # liquidata: non si cambia

    def test_smtp_guasto_e_invio_di_nuovo(self):
        ids = self._firmate(FF.semplice(), FF.semplice("20/PA"))
        Smtp.guasto = smtplib.SMTPServerDisconnected("chiuso")
        r = self._x(self.rup, "post", "/trasmissioni", {"fatture": ids, "chiave": "chiave-di-prova-0010"})
        self.assertEqual(r["trasmissione"]["stato"], "non_inviata")
        self.assertIn("chiuso", r["trasmissione"]["messaggi"][0]["errore"])
        self.assertEqual({f["stato"] for f in self._per_numero().values()}, {"firmata"})
        Smtp.guasto = None
        self.assertEqual(self._x(self.rup, "post", "/trasmissioni", {"fatture": ids, "chiave": "chiave-di-prova-0011"})["trasmissione"]["stato"], "inviata")
        r = self._x(self.rup, "post", "/trasmissioni", {"fatture": ids[:1], "chiave": "chiave-di-prova-0012", "nuovo_invio": True})
        self.assertIn("Nuovo invio", Smtp.messaggi[-1]["Subject"])
        # un nuovo invio fallito lascia la fattura trasmessa, con l'invio di prima
        prima = r["trasmissione"]["id"]
        Smtp.guasto = OSError("rete")
        self._x(self.rup, "post", "/trasmissioni", {"fatture": ids[:1], "chiave": "chiave-di-prova-0013", "nuovo_invio": True})
        f = self._x(self.rup, "get", f"/fatture/{ids[0]}")
        self.assertEqual((f["stato"], f["trasmissione"]["id"]), ("trasmessa", prima))

    def test_divisione_e_guasto_a_meta(self):
        ids = self._firmate(*[FF.semplice(f"{n}/PA").replace(
            b"</FatturaElettronicaBody>", FF.allegato("foto.zip", os.urandom(200_000), "ZIP").encode() + b"</FatturaElettronicaBody>") for n in range(30, 34)])
        self._x(self._c("admin2"), "put", "/impostazioni", {"contenuto": "pdf", "max_mb": 1, "oltre": "dividi", "salva_nel_contratto": False})
        self._x(self.rup, "put", "/impostazioni", {"contenuto": "pdf", "max_mb": 1, "oltre": "dividi", "salva_nel_contratto": False}, 403)
        an = self._x(self.rup, "post", "/trasmissioni/anteprima", {"fatture": ids})
        self.assertGreater(len(an["parti"]), 1)
        self.assertEqual(sorted(i for p in an["parti"] for i in p["fatture"]), sorted(ids))
        Smtp.guasto, Smtp.guasto_dopo = smtplib.SMTPException("pieno"), 1
        r = self._x(self.rup, "post", "/trasmissioni", {"fatture": ids, "chiave": "chiave-di-prova-0020"})["trasmissione"]
        self.assertEqual(r["stato"], "parziale")
        partite = {i for m in r["messaggi"] if m["stato"] == "inviata" for i in m["fatture"]}
        self.assertEqual({f["id"] for f in self._elenco(self.rup, stato="trasmessa")["fatture"]}, partite)
        self.assertEqual({f["id"] for f in self._elenco(self.rup, stato="firmata")["fatture"]}, set(ids) - partite)
        self.assertLess(len(Smtp.messaggi[0].as_bytes()), 1.1 * 1024 * 1024)

    def test_invio_interrotto(self):
        """Il programma si ferma dopo aver preso le fatture: niente secondo invio finché l'utente non dice com'è andata."""
        ids = self._firmate(FF.semplice())
        with mock.patch("common.contabilita.liquidazione_invio.CanaleEmail.manda", side_effect=RuntimeError("spento")):
            self._x(self.rup, "post", "/trasmissioni", {"fatture": ids, "chiave": "chiave-di-prova-0030"}, 500)
        self._x(self.rup, "post", "/trasmissioni", {"fatture": ids, "chiave": "chiave-di-prova-0031"}, 422)
        t = self._x(self.rup, "get", "/trasmissioni")["trasmissioni"][0]
        self.assertEqual((t["stato"], t["incerta"]), ("in_corso", False))
        self._x(self.rup, "post", f"/trasmissioni/{t['id']}/esito", {"arrivata": False}, 422)
        self._sql("UPDATE liquidazione_trasmissioni SET created_at = '2026-01-01 00:00:00'")
        self.assertEqual(self._x(self.rup, "post", f"/trasmissioni/{t['id']}/esito", {"arrivata": False})["stato"], "non_inviata")
        self.assertEqual(self._x(self.rup, "post", "/trasmissioni", {"fatture": ids, "chiave": "chiave-di-prova-0032"})["trasmissione"]["stato"], "inviata")
        self.assertEqual(len(Smtp.messaggi), 1)

    def test_firmato_sparito_o_cambiato(self):
        ids = self._firmate(FF.semplice())
        percorso = self._sql("SELECT firmato_percorso FROM liquidazione_documenti")[0][0]
        f = Path(self.t.name) / "archivio" / percorso
        f.write_bytes(f.read_bytes() + b"x")
        r = self._x(self.rup, "post", "/trasmissioni", {"fatture": ids, "chiave": "chiave-di-prova-0040"})
        self.assertIn("non è più quello verificato", r["trasmissione"]["messaggi"][0]["errore"])
        self.assertEqual(Smtp.messaggi, [])

    def test_altra_persona_e_codice_fiscale(self):
        self._deponi(a__xml=FF.semplice())
        self._x(self.rup, "post", "/preleva", {})
        a = self._per_numero()["12/PA"]
        nome, originale = next(iter(self._zip(self._lotto([a["id"]])).items()))
        self.assertEqual(self._carica(self.altro, [(nome, self.bianco.pades(originale))])["esiti"][0]["esito"], "non_riconosciuto")
        estraneo, omonimo = Persona("Ugo", "Prova"), Persona("Paolo", "Bianco", "BNCPLA80A01H501X")
        for p in (estraneo, omonimo):  # l'omonimo ha un altro codice fiscale
            r = self._carica(self.rup, [(nome, p.pades(originale))])
            self.assertEqual(r["esiti"][0]["esito"], "altra_persona")
        r = self._carica(self.rup, [(nome, estraneo.pades(originale))], motivo="Firma il sostituto del RUP, delega del 1/12")
        self.assertEqual(r["accettati"], 1)
        v = self._x(self.rup, "get", f"/fatture/{a['id']}")["firma"]["verifica"]
        self.assertEqual(v["persona"], "altra")
        self.assertIn("non verifica", v["avvertenza"].lower())

    def test_originale_e_lotto_del_fornitore(self):
        """Due fatture nello stesso file: un documento solo da firmare vale per tutte e due."""
        self._deponi(lotto__xml=FF.lotto())
        admin = self._c("admin2")
        self._x(admin, "post", "/preleva", {})
        ids = [f["id"] for f in self._elenco(admin)["fatture"]]
        self.assertEqual(len(ids), 2)
        file = self._zip(self._lotto(ids, admin, contenuto="originale"), admin)
        self.assertEqual(list(file.values()), [FF.lotto()])
        r = self._carica(admin, [("a.xml.p7m", Persona("Admin", "Prova").cades(FF.lotto()))])
        self.assertEqual((r["accettati"], r["esiti"][0]["messaggio"]), (1, "Firma integra; 2 fatture nello stesso file"))
        self.assertEqual({f["stato"] for f in self._elenco(admin)["fatture"]}, {"firmata"})

    def test_zip_e_chiusura(self):
        self._deponi(a__xml=FF.semplice(), b__xml=FF.semplice("21/PA"))
        self._x(self.rup, "post", "/preleva", {})
        ids = [f["id"] for f in self._per_numero().values()]
        lotto = self._lotto(ids)
        file = self._zip(lotto)
        self._x(self.rup, "post", f"/lotti/{lotto['id']}/chiudi", {}, 422)
        self.assertEqual(self._carica(self.rup, [(n + ".p7m", self.bianco.cades(b)) for n, b in file.items()])["accettati"], 2)
        self.assertEqual(self._x(self.rup, "post", f"/lotti/{lotto['id']}/chiudi", {})["messaggio"], "Lotto chiuso")
        self.assertEqual(self._x(self.rup, "get", "/situazione")["lotti"], [])
        # gli stessi in uno ZIP: già caricati; uno ZIP rovinato non ferma niente
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("x/uno.pdf", FF.pdf("prova"))
        r = self._carica(self.rup, [("tutti.zip", b.getvalue()), ("rotto.zip", b.getvalue()[:60])])
        self.assertEqual([e["esito"] for e in r["esiti"]], ["non_riconosciuto", "illeggibile"])

    def test_contratti_quote_e_stati(self):
        self._deponi(a__xml=FF.semplice(cig_=None, cup=None))
        self._x(self.rup, "post", "/preleva", {})
        i = self._per_numero()["12/PA"]["id"]
        q = lambda *x: {"quote": [{"contratto_id": c, "imponibile": v} for c, v in x]}  # noqa: E731
        self._x(self.rup, "put", f"/fatture/{i}/contratti", q((1, "9000"), (2, "2000")), 422)
        r = self._x(self.rup, "put", f"/fatture/{i}/contratti", q((1, "3333.33"), (5, "6666.67")))
        self.assertEqual([(x["codice"], x["proposta"], x["iva"]) for x in r["contratti"]], [("25L07", False, "733.33"), ("26L19", True, "1466.67")])
        self.assertFalse(r["confermata"])
        self.assertEqual(self._x(self.altro, "post", "/fatture/conferma-contratti", {"fatture": [i]})["fatte"], [i])
        self.assertTrue(self._x(self.rup, "get", f"/fatture/{i}")["confermata"])
        # passata a un altro RUP: sparisce dall'elenco di chi l'ha passata
        self.assertTrue(self._x(self.rup, "put", f"/fatture/{i}/contratti", q((5, "10000")))["passata"])
        self.assertEqual(self._per_numero(), {})
        self._x(self.altro, "post", "/fatture/stato", {"fatture": [i], "azione": "contesta"}, 422)
        self._x(self.altro, "post", "/fatture/stato", {"fatture": [i], "azione": "contesta", "motivo": "Importo maggiore del SAL"})
        f = self._x(self.altro, "get", f"/fatture/{i}")
        self.assertEqual((f["stato"], f["stato_fattura"], f["motivo"]), ("contestata", "contestata", "Importo maggiore del SAL"))
        self._x(self.altro, "post", "/lotti", {"fatture": [i], "contenuto": "pdf"}, 422)
        self._x(self.altro, "post", "/fatture/stato", {"fatture": [i], "azione": "riapri"})
        self.assertEqual(self._x(self.altro, "get", f"/fatture/{i}")["stato"], "da_esaminare")

    def test_avvisi_da_confermare(self):
        self._deponi(a__xml=FF.semplice().replace(b"<Imposta>2200.00", b"<Imposta>1000.00"))
        self._x(self.rup, "post", "/preleva", {})
        a = self._per_numero()["12/PA"]
        self.assertEqual(a["livello"], "errore", a["avvisi"])
        r = self._x(self.rup, "post", "/lotti", {"fatture": [a["id"]], "contenuto": "pdf"}, 409)
        self.assertEqual((r["detail"]["codice"], r["detail"]["fatture"][0]["id"]), ("avvisi", a["id"]))
        self._lotto([a["id"]])

    def test_percorsi_e_destinatari(self):
        admin = self._c("admin2")
        A = "/api/v1/amministrazione"
        percorsi = {p["chiave"]: p for p in admin.get(A + "/percorsi", base_url=ENTE).get_json()["percorsi"]}
        self.assertEqual([(percorsi[k]["sottocartella"], percorsi[k]["esiste"]) for k in ("fatture",)], [("FATTURE", True)])
        (self.archivio / "Uffici" / "Arrivo").mkdir(parents=True)
        (self.archivio / "Uffici" / "Arrivo" / "a.xml").write_bytes(FF.semplice())
        r = admin.put(A + "/percorsi", base_url=ENTE, json={"sottocartelle": {"fatture": "Uffici/Arrivo"}})
        self.assertEqual(r.status_code, 200, r.data)
        r = self._x(self.rup, "post", "/preleva", {})
        self.assertEqual((r["nuove"], r["descrizione"].endswith("Uffici/Arrivo")), (1, True))
        self._x(admin, "put", "/impostazioni", {"contenuto": "attestazione", "max_mb": 10, "oltre": "dividi", "salva_nel_contratto": True,
                                                "attestazione": {"titolo": "Visto", "premessa": "", "voci": ["Prima frase", "  ", "Prima frase"]}})  # fmt: skip
        self.assertEqual(self._x(self.rup, "get", "/situazione")["impostazioni"]["attestazione"]["voci"], ["Prima frase"])
        r = admin.get(A + "/email-destinatari", base_url=ENTE).get_json()
        tipo = next(x for x in r["tipi"] if x["codice"] == "liquidazioni")
        self.assertEqual([x["email"] for x in tipo["effettivi"]], ["amm@esempio.it"])  # ripiego: gli Amministrativi

    def test_gestionale_e_permessi(self):
        ids = self._firmate(FF.semplice())
        corpo = {"fatture": ids, "chiave": "chiave-di-prova-0050", "canale": "gestionale"}
        self._x(self.rup, "post", "/trasmissioni", corpo, 422)
        self._x(self.amm, "post", "/trasmissioni", {"fatture": ids, "chiave": "chiave-di-prova-0051"}, 422)
        self._sql("UPDATE gruppo_voci SET permesso = 'mostra' WHERE voce = 'contabilita.liquidazione'")
        self._x(self.rup, "get", "/fatture")
        for metodo, percorso, dati in (("post", "/preleva", {}), ("post", "/trasmissioni", corpo), ("get", f"/fatture/{ids[0]}/firmato", None)):
            self._x(self.rup, metodo, percorso, dati, 403)


if __name__ == "__main__":
    unittest.main()
