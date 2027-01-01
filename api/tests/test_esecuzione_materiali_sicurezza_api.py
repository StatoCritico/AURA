"""API di Procedimento → Esecuzione → Materiali e CAM e Sicurezza di cantiere: permessi, registro, criteri, imprese, file, 409.
    cd api/tests && python test_esecuzione_materiali_sicurezza_api.py
Con AURA_SCRIVI_DATI=1 riscrive i dati di prova di Flutter (frontend/src/test/dati/esecuzione_materiali_sicurezza.json).
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from openpyxl import load_workbook  # noqa: E402
from sqlalchemy import select, text, update  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.config import Settings  # noqa: E402
from common.contabilita.modelli import BozzaComputo  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.models import AuditLog, Base, Ente, EnteDominio, GruppoVoce, User  # noqa: E402
from common.tests.test_ricerca_documenti import C1, PAOLO  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE, ALTRO = "http://esec.example.it", "http://altro.example.it"
M, S = "/api/v1/esecuzione/materiali", "/api/v1/esecuzione/sicurezza"
OGGI = date.today()
PDF = b"%PDF-1.4 prova"


def giorno(n: int) -> str:
    return (OGGI + timedelta(n)).isoformat()


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cartella = tempfile.TemporaryDirectory()
        cls.radice = Path(cls.cartella.name) / "CONTRATTI"
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(cls.radice)
        (cls.radice / C1).mkdir(parents=True)
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        from main import create_app

        async def dati():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            async with async_sessionmaker(motore, expire_on_commit=False)() as db:
                ente, altro = Ente(codice="ausl", nome="Azienda USL di Esempio", codice_fiscale="00000000000", dati_json={}), Ente(codice="altro", nome="Altro ente", dati_json={})
                db.add_all([ente, altro])
                await db.flush()
                for e, dominio in ((ente, "esec.example.it"), (altro, "altro.example.it")):
                    db.add(EnteDominio(dominio=dominio, ente_id=e.id))
                gruppi = await G.assicura_gruppi(db, ente.id)
                gruppi_altro = await G.assicura_gruppi(db, altro.id)
                for nome, gruppo, email in (("admin", "ADMIN", None), ("paolo", "RUP", PAOLO), ("tecnico", "TECNICI", None), ("lettore", "VISITATORI", None), ("spento", "ENERGIA", None)):
                    u = User(ente_id=ente.id, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD), email=email)
                    G.assegna(u, gruppi[gruppo])
                    db.add(u)
                u = User(ente_id=altro.id, username="admin", origine="LOCALE", password_hash=pw.calcola(PASSWORD))
                G.assegna(u, gruppi_altro["ADMIN"])
                db.add(u)
                await db.flush()
                for g, permesso in (("RUP", G.USA), ("TECNICI", G.USA), ("VISITATORI", G.MOSTRA), ("ENERGIA", G.INATTIVO)):
                    await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == gruppi[g].id, GruppoVoce.voce.like("procedimento%")).values(permesso=permesso))
                await db.execute(text("UPDATE contratti SET natura='lavori', importo=90000, cse_nome='Ing. Bianchi', durata_giorni=120, data_avvio_procedura='2026-03-01' WHERE id=1"))
                db.add(BozzaComputo(id="bozza-1", ente_id=ente.id, contratto_id=1, prezzario_id="p", titolo="Computo",
                                    dati={"voci": [{"codice": "A01", "descrizione": "Scavo a mano", "um": "m3"}, {"codice": "B02", "descrizione": "Tubo multistrato isolato", "um": "m"}]}))  # fmt: skip
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        cls.app = create_app(Settings(
            secondo_fattore_amministratori=False, _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=1, rabbitmq_url="amqp://n:n@127.0.0.1:1/",
            chiave_cifratura="chiave-di-prova-dei-segreti"))  # fmt: skip

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        cls.cartella.cleanup()

    def c(self, utente="admin", base=ENTE):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=base, json={"username": utente, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

        def chiama(metodo, percorso, atteso=200, **k):
            r = getattr(c, metodo)(percorso, base_url=base, **k)
            self.assertEqual(r.status_code, atteso, f"{metodo} {percorso}: {r.data[:600]!r}")
            return r.get_json(silent=True) if r.is_json else r

        return chiama

    def file(self, nome_file="scheda.pdf", contenuto=PDF, **campi):
        return {"data": {**campi, "file": (io.BytesIO(contenuto), nome_file)}, "content_type": "multipart/form-data"}

    def azioni(self, entita):
        async def leggi():
            motore = create_async_engine(self.url)
            async with async_sessionmaker(motore)() as db:
                out = list(await db.scalars(select(AuditLog.azione).where(AuditLog.entita == entita)))
            await motore.dispose()
            return out

        return asyncio.run(leggi())

    def test_1_permessi(self):
        lettore, tecnico, spento, paolo = self.c("lettore"), self.c("tecnico"), self.c("spento"), self.c("paolo")
        for base in (M, S):
            self.assertFalse(lettore("get", f"{base}/1")["modificabile"])
            self.assertFalse(tecnico("get", f"{base}/1")["modificabile"])
            self.assertTrue(paolo("get", f"{base}/1")["modificabile"])
            spento("get", f"{base}/1", 403)
            paolo("get", f"{base}/999", 404)
            self.c("admin", ALTRO)("get", f"{base}/1", 404)  # un altro ente non vede i contratti
        scritture = [("post", f"{M}/1/registro", {"nome": "Tubo"}), ("put", f"{M}/1/registro/x", {"nome": "Tubo", "versione": 1}), ("delete", f"{M}/1/registro/x", None),
                     ("post", f"{M}/1/registro/x/documenti", None), ("put", f"{M}/1/documenti/x", {"tipo": "dop", "nome": "x", "versione": 1}), ("delete", f"{M}/1/documenti/x", None),
                     ("put", f"{M}/1/cam/edizione", {"edizione": "2025"}), ("put", f"{M}/1/cam/criteri/3.1.1", {}), ("post", f"{M}/1/cam/criteri/3.1.1/documenti", None),
                     ("put", f"{S}/1/cantiere", {}), ("post", f"{S}/1/imprese", {"operatore_id": 1, "ruolo": "affidataria"}), ("put", f"{S}/1/imprese/x", {"ruolo": "affidataria", "versione": 1}),
                     ("delete", f"{S}/1/imprese/x", None), ("post", f"{S}/1/imprese/x/documenti", None), ("post", f"{S}/1/documenti", None),
                     ("put", f"{S}/1/documenti/x", {"tipo": "pos", "nome": "x", "versione": 1}), ("delete", f"{S}/1/documenti/x", None)]  # fmt: skip
        for metodo, percorso, dati in scritture:
            k = {"json": dati} if dati is not None else self.file(tipo="verbale_cse", data=giorno(-1)) if metodo == "post" else {}
            lettore(metodo, percorso, 403, **k)
            k = {"json": dati} if dati is not None else self.file(tipo="verbale_cse", data=giorno(-1)) if metodo == "post" else {}
            tecnico(metodo, percorso, 403, **k)  # «Usa», ma il contratto non è suo
        for percorso in (f"{M}/1/cam/esporta?formato=csv", f"{S}/1/notifica?formato=xlsx", f"{S}/1/documenti/x/stampa"):
            lettore("get", percorso, 403)

    def test_2_registro(self):
        a = self.c("admin")
        r = a("get", f"{M}/1")
        self.assertEqual((r["materiali"], r["riepilogo"]["totale"]), ([], 0))
        voci = a("get", f"{M}/1/voci", query_string={"q": "tubo ISOLATO"})
        self.assertEqual([(v["codice"], v["numero"]) for v in voci["voci"]], [("B02", 2)])
        for sbagliato in ({"nome": " "}, {"nome": "x", "esito": "rifiutato", "deciso_da": "DL", "deciso_il": giorno(-1)}, {"nome": "x", "richiesta_il": giorno(1)},
                          {"nome": "x", "esito": "accettato"}, {"nome": "x", "documenti_richiesti": ["inventato"]}, {"nome": "x", "voce": {"tipo": "bozza", "id": "bozza-1", "numero": 9}}):  # fmt: skip
            a("post", f"{M}/1/registro", 422, json=sbagliato)
        nuovo = {"nome": "Tubo multistrato", "fornitore": "Idro S.r.l.", "richiesta_il": giorno(-10), "voce": {"tipo": "bozza", "id": "bozza-1", "numero": 2}}
        r = a("post", f"{M}/1/registro", 201, json=nuovo)
        m = r["materiali"][0]
        self.assertEqual((m["voce_codice"], m["voce_fonte"]["titolo"], m["esito"], m["versione"]), ("B02", "Computo", "in_esame", 1))
        self.assertEqual(m["controllo"]["mancano"], ["Scheda tecnica: manca", "DoP e marcatura CE: manca", "Decisione sull'accettazione"])
        # documenti
        base = f"{M}/1/registro/{m['id']}/documenti"
        a("post", base, 422, **self.file("scheda.exe", tipo="dop"))
        a("post", base, 422, **self.file("scheda.pdf", b"non un pdf", tipo="dop"))
        a("post", base, 422, **self.file("scheda.pdf", b"", tipo="dop"))
        a("post", base, 422, **self.file("scheda.pdf", b"%PDF-" + b"0" * 1024 * 1024, tipo="dop"))
        a("post", base, 422, **self.file(tipo="pos"))
        a("post", base, 422, **self.file(tipo="dop", data=giorno(-1), scadenza=giorno(-2)))
        a("post", base, 422, data={"tipo": "dop"}, content_type="multipart/form-data")  # né file né nome
        a("post", base, 201, **self.file("../../fuori.pdf", tipo="scheda_tecnica"))
        self.assertFalse((self.radice / "fuori.pdf").exists())
        r = a("post", base, 201, **self.file("dop.pdf", tipo="dop", data=giorno(-5), scadenza=giorno(-1), nome="DoP n. 12"))
        self.assertEqual(len(list((self.radice / C1 / "48_Esecuzione" / "Materiali").glob("*.pdf"))), 2)
        m = r["materiali"][0]
        self.assertIn("DoP e marcatura CE: scaduto", m["controllo"]["mancano"][0])
        d = next(x for x in m["documenti"] if x["tipo"] == "dop")
        lettore = self.c("lettore")
        x = lettore("get", f"{M}/1/documenti/{d['id']}/file")
        self.assertEqual((x.data, x.headers["Content-Disposition"][:6]), (PDF, "inline"))
        lettore("get", f"{M}/5/documenti/{d['id']}/file", 404)
        lettore("get", f"{S}/1/documenti/{d['id']}/file", 404)  # non è un documento della sicurezza
        r = a("post", base, 201, **self.file("foto.png", b"\x89PNG", tipo="campionatura"))
        foto = next(x for x in r["materiali"][0]["documenti"] if x["tipo"] == "campionatura")
        lettore("get", f"{M}/1/documenti/{foto['id']}/file", 403)
        a("put", f"{M}/1/documenti/{d['id']}", 422, json={"tipo": "dop", "nome": "DoP", "versione": 1, "esito": "idoneo"})
        a("put", f"{M}/1/documenti/{d['id']}", json={"tipo": "dop", "nome": "DoP n. 12", "data": giorno(-5), "scadenza": giorno(200), "versione": 1})
        a("put", f"{M}/1/documenti/{d['id']}", 409, json={"tipo": "dop", "nome": "DoP n. 12", "versione": 1})
        # decisione, con due persone insieme
        deciso = {"nome": "Tubo multistrato", "richiesta_il": giorno(-10), "esito": "accettato", "deciso_da": "Direttore dei lavori", "deciso_il": giorno(-2), "versione": 1}
        r = a("put", f"{M}/1/registro/{m['id']}", json=deciso)
        m = r["materiali"][0]
        self.assertEqual((m["esito_nome"], m["versione"], m["voce_codice"], m["controllo"]["completo"]), ("Accettato", 2, "B02", True))
        self.assertIn("ricarica", a("put", f"{M}/1/registro/{m['id']}", 409, json=deciso)["detail"])
        a("put", f"{M}/5/registro/{m['id']}", 404, json=deciso)
        r = a("put", f"{M}/1/registro/{m['id']}", json={"nome": "Tubo multistrato", "togli_voce": True, "versione": 2})
        self.assertEqual((r["materiali"][0]["voce_codice"], r["materiali"][0]["deciso_da"]), (None, None))
        a("delete", f"{M}/1/registro/{m['id']}", 204)
        self.assertEqual(a("get", f"{M}/1")["materiali"], [])
        a("get", f"{M}/1/documenti/{d['id']}/file", 404)  # con il materiale escono anche i suoi documenti
        a("put", f"{M}/1/registro/{m['id']}", 404, json=deciso)
        self.assertTrue(list((self.radice / C1 / "48_Esecuzione" / "Materiali").glob("*DoP*")))  # il file resta
        self.assertTrue({"CREA", "MODIFICA", "ELIMINA"} <= set(self.azioni("esec_materiali")))

    def test_3_cam(self):
        a = self.c("paolo")
        r = a("get", f"{M}/1/cam")
        self.assertEqual((r["scelta"], r["proposta"], [e["codice"] for e in r["edizioni"]]), (None, "2025", ["2025", "2022"]))
        a("put", f"{M}/1/cam/criteri/3.1.1", 409, json={"applicabile": True})
        a("get", f"{M}/1/cam/esporta?formato=csv", 409)
        a("put", f"{M}/1/cam/edizione", 422, json={"edizione": "1999"})
        r = a("put", f"{M}/1/cam/edizione", json={"edizione": "2025"})
        self.assertEqual((r["scelta"]["edizione"], r["avanzamento"]["percentuale"], r["scelta"]["versione"]), ("2025", 0, 1))
        a("put", f"{M}/1/cam/edizione", 409, json={"edizione": "2022", "motivo": "x"})  # versione 0: qualcuno l'ha già scelta
        a("put", f"{M}/1/cam/edizione", 422, json={"edizione": "2022", "versione": 1})
        a("put", f"{M}/1/cam/criteri/9.9", 404, json={"applicabile": True})
        a("put", f"{M}/1/cam/criteri/2.2.1", 422, json={"applicabile": False})
        a("put", f"{M}/1/cam/criteri/3.1.1", 422, json={"applicabile": True, "verificato": True})
        a("put", f"{M}/1/cam/criteri/2.2.1", json={"applicabile": False, "motivo": "Solo impianti, nessuna area esterna"})
        a("put", f"{M}/1/cam/criteri/2.2.1", 409, json={"applicabile": True})
        d = a("post", f"{M}/1/cam/criteri/3.1.1/documenti", 201, **self.file("relazione.pdf", tipo="cam"))
        a("put", f"{M}/1/cam/criteri/3.1.1", 404, json={"applicabile": True, "verificato": True, "prova_documento_id": "inesistente"})
        r = a("put", f"{M}/1/cam/criteri/3.1.1", json={"applicabile": True, "verificato": True, "prova_documento_id": d["id"]})
        c = next(x for x in r["criteri"] if x["codice"] == "3.1.1")
        self.assertEqual((c["stato"], c["verificato_da"], c["verificato_il"], r["avanzamento"]["fatti"]), ("Verificato", "paolo", OGGI.isoformat(), 2))
        foglio = load_workbook(io.BytesIO(a("get", f"{M}/1/cam/esporta?formato=xlsx").data)).active
        self.assertEqual((foglio.max_row - 1, foglio["A1"].value), (len(r["criteri"]), "Criterio"))
        a("delete", f"{M}/1/documenti/{d['id']}", 204)
        r = a("get", f"{M}/1/cam")
        self.assertEqual((next(x for x in r["criteri"] if x["codice"] == "3.1.1")["fatto"], r["avanzamento"]["fatti"]), (False, 1))
        a("put", f"{M}/1/cam/edizione", json={"edizione": "2022", "motivo": "Progetto validato prima", "versione": 1})
        r = a("put", f"{M}/1/cam/edizione", json={"edizione": "2025", "motivo": "Errore", "versione": 2})
        self.assertEqual(r["avanzamento"]["fatti"], 1)  # le verifiche dell'edizione 2025 sono rimaste

    def test_4_sicurezza(self):
        a = self.c("paolo")
        r = a("get", f"{S}/1")
        esiti = lambda r: {x["chiave"]: x["esito"] for x in r["regole"]}  # noqa: E731
        self.assertEqual(set(esiti(r).values()), {"non_verificabile"})
        self.assertEqual([(c["operatore_id"], c["ruolo"]) for c in r["candidati"]], [(1, "affidataria")])
        n = {c["numero"]: c for c in r["notifica"]["campi"]}
        self.assertEqual((n[7]["valore"], n[9]["valore"], n[2]["manca"], n[3]["valore"]), ("Ing. Bianchi", "120 giorni", True, "Azienda USL di Esempio (codice fiscale 00000000000)"))
        # dati del cantiere
        a("put", f"{S}/1/cantiere", 422, json={"imprese_previste": 0})
        a("put", f"{S}/1/cantiere", 422, json={"notifica_inviata_il": giorno(1)})
        r = a("put", f"{S}/1/cantiere", json={"imprese_previste": 1, "uomini_giorno": 199, "autonomi_previsti": 0, "indirizzo": "Via Prova 1", "lavoratori_max": 5})
        self.assertEqual(esiti(r), {"notifica": "no", "csp": "no", "cse": "no", "psc": "no"})
        a("put", f"{S}/1/cantiere", 409, json={"imprese_previste": 2})
        # imprese
        self.assertEqual([o["id"] for o in a("get", f"{S}/1/operatori", query_string={"q": "edilcostr"})["operatori"]], [1])
        self.assertEqual(a("get", f"{S}/1/operatori", query_string={"q": "%"})["operatori"], [])
        a("post", f"{S}/1/imprese", 404, json={"operatore_id": 999, "ruolo": "affidataria"})
        a("post", f"{S}/1/imprese", 422, json={"operatore_id": 2, "ruolo": "autonomo", "in_cantiere": False})
        r = a("post", f"{S}/1/imprese", 201, json={"operatore_id": 1, "ruolo": "affidataria", "patente_numero": "PC-1", "patente_punteggio": 30, "patente_controllo_il": giorno(-3)})
        prima = r["nuova"]
        a("post", f"{S}/1/imprese", 409, json={"operatore_id": 1, "ruolo": "subappaltatrice"})
        r = a("put", f"{S}/1/cantiere", json={"imprese_previste": 1, "uomini_giorno": 199, "autonomi_previsti": 0, "indirizzo": "Via Prova 1", "lavoratori_max": 5, "notifica_inviata_il": giorno(-1), "versione": 1,
                                              "soggetti": {"csp": {"nome": "Arch. Verdi"}}})  # fmt: skip
        self.assertFalse(any("altre imprese" in x for x in r["avvisi"]))
        r = a("post", f"{S}/1/imprese", 201, json={"operatore_id": 2, "ruolo": "subappaltatrice", "patente_punteggio": 10, "patente_numero": "PC-2"})
        seconda = r["nuova"]
        self.assertEqual(esiti(r), {"notifica": "si", "csp": "no", "cse": "si", "psc": "si"})
        self.assertTrue(any("altre imprese" in x for x in r["avvisi"]) and any("Serve il PSC" in x for x in r["avvisi"]))
        # documenti dell'impresa
        base = f"{S}/1/imprese/{prima}/documenti"
        a("post", base, 422, **self.file("durc.pdf", tipo="durc"))  # senza data né scadenza
        a("post", base, 422, **self.file("x.pdf", tipo="psc"))
        a("post", base, 201, **self.file("durc.pdf", tipo="durc", data=giorno(-10)))
        a("post", base, 201, **self.file("itp.pdf", tipo="itp"))
        r = a("post", base, 201, **self.file("pos.pdf", tipo="pos", data=giorno(-10)))
        i = next(x for x in r["imprese"] if x["id"] == prima)
        self.assertEqual(next(d["scadenza"] for d in i["documenti"] if d["tipo"] == "durc"), giorno(110))
        self.assertEqual(i["controllo"]["problemi"], ["POS: manca la verifica del CSE"])
        pos = next(d for d in i["documenti"] if d["tipo"] == "pos")
        verifica = {"tipo": "pos", "nome": "POS", "data": giorno(-10), "versione": 1, "esito": "idoneo"}
        a("put", f"{S}/1/documenti/{pos['id']}", 422, json=verifica)
        r = a("put", f"{S}/1/documenti/{pos['id']}", json=verifica | {"esito_da": "Ing. Bianchi", "esito_il": giorno(-2)})
        self.assertTrue(next(x for x in r["imprese"] if x["id"] == prima)["controllo"]["in_regola"])
        self.assertEqual((r["imprese"][0]["id"], r["riepilogo"]["da_sistemare"]), (seconda, 1))  # prima quelle da sistemare
        self.assertTrue(any("meno di 15" in x for x in r["imprese"][0]["controllo"]["problemi"]))
        r = a("put", f"{S}/1/imprese/{seconda}", json={"ruolo": "subappaltatrice", "patente_esenzione": "soa_iii", "patente_numero": "PC-2", "patente_controllo_il": giorno(0), "versione": 1})
        i = next(x for x in r["imprese"] if x["id"] == seconda)
        self.assertEqual((i["controllo"]["patente"]["stato"], i["patente_numero"]), ("ok", None))
        a("put", f"{S}/1/imprese/{seconda}", 409, json={"ruolo": "subappaltatrice", "versione": 1})
        # PSC e verbale scritto in AURA
        a("post", f"{S}/1/documenti", 422, **self.file("psc.pdf", tipo="pos"))
        a("post", f"{S}/1/documenti", 422, data={"tipo": "verbale_cse", "testo": "Riunione"}, content_type="multipart/form-data")
        a("post", f"{S}/1/documenti", 201, **self.file("psc.pdf", tipo="psc", data=giorno(-20)))
        r = a("post", f"{S}/1/documenti", 201, data={"tipo": "verbale_cse", "numero": "1", "data": giorno(-1), "testo": "Presenti le imprese.\n=1+1"}, content_type="multipart/form-data")
        v = next(d for d in r["documenti"] if d["tipo"] == "verbale_cse")
        foglio = load_workbook(io.BytesIO(a("get", f"{S}/1/documenti/{v['id']}/stampa?formato=xlsx").data)).active
        celle = {c.value: c.data_type for riga in foglio.iter_rows() for c in riga if c.value}
        self.assertEqual(celle["=1+1"], "s")
        a("get", f"{S}/1/documenti/{v['id']}/file", 404)
        # notifica
        foglio = load_workbook(io.BytesIO(a("get", f"{S}/1/notifica?formato=xlsx").data)).active
        testo = "\n".join(str(c.value) for riga in foglio.iter_rows() for c in riga if c.value)
        for atteso in ("Via Prova 1", "Edilcostruzioni Romagna S.r.l., 01234567890", "€ 90.000,00", "(in subappalto)", "Arch. Verdi", "120 giorni", "2 imprese, 0 lavoratori autonomi"):
            self.assertIn(atteso, testo)
        self.assertIn("SALVA", self.azioni("esec_cantieri"))
        if os.environ.get("AURA_SCRIVI_DATI"):
            m = self.c("admin")
            r1 = m("post", f"{M}/1/registro", 201, json={"nome": "Tubo multistrato", "fornitore": "Idro S.r.l.", "voce": {"tipo": "bozza", "id": "bozza-1", "numero": 2}})
            m("post", f"{M}/1/registro/{r1['nuovo']}/documenti", 201, **self.file("scheda.pdf", tipo="scheda_tecnica"))
            fuori = {"materiali": m("get", f"{M}/1"), "cam_vuoto": m("get", f"{M}/5/cam"), "cam": m("get", f"{M}/1/cam"), "sicurezza": m("get", f"{S}/1"), "materiali_vuoto": m("get", f"{M}/5"),
                     "sicurezza_vuoto": m("get", f"{S}/5"), "voci": m("get", f"{M}/1/voci"), "operatori": m("get", f"{S}/1/operatori")}  # fmt: skip
            (RADICE / "frontend/src/test/dati/esecuzione_materiali_sicurezza.json").write_text(json.dumps(fuori, ensure_ascii=False, indent=1) + "\n")
        a("delete", f"{S}/1/imprese/{seconda}", 204)
        self.assertEqual(len(a("get", f"{S}/1")["imprese"]), 1)

    def test_5_contratto_senza_cartella(self):
        a = self.c("admin")
        r = a("post", f"{M}/5/registro", 201, json={"nome": "Mattoni"})
        base = f"{M}/5/registro/{r['nuovo']}/documenti"
        self.assertIn("senza file", a("post", base, 409, **self.file(tipo="dop"))["detail"])
        r = a("post", base, 201, data={"tipo": "dop", "nome": "DoP in cantiere"}, content_type="multipart/form-data")
        self.assertIn("DoP e marcatura CE: registrato senza file", r["materiali"][0]["controllo"]["avvisi"])


if __name__ == "__main__":
    unittest.main()
