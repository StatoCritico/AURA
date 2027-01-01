"""API della simulazione 4D e 5D: collegamenti, permessi (chi ha solo il BIM non riceve importi), 409, versioni nuove di modello e cronoprogramma, computo, tabella.

    cd api/tests && python test_bim_simulazione_api.py
"""

from __future__ import annotations

import asyncio
import csv
import io
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

import prova_procedure as PP  # noqa: E402
from bim_modelli_finti import elemento, modello  # noqa: E402
from sqlalchemy import select, update  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.bim.modelli import BimModello  # noqa: E402
from common.bim.modelli_simulazione import BimSimulazioneAttivita  # noqa: E402
from common.config import Settings  # noqa: E402
from common.contabilita.modelli import BozzaComputo, Sal  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.esecuzione.modelli_cronoprogramma import AttivitaCronoprogramma, Cronoprogramma  # noqa: E402
from common.models import AuditLog, Base, Ente, EnteDominio, GruppoVoce, User  # noqa: E402
from common.tests.test_ricerca_documenti import C1, PAOLO, scrivi  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://macro.example.it"  # lo stesso di prova_procedure
U = "/api/v1/bim/simulazione"
D = date.fromisoformat
MURI = [{"campo": "classe", "op": "=", "valore": "IFCWALL"}]


def guid(n):
    return f"{n:022d}"


def crono(ente, contratto, numero, stato, righe):
    v = Cronoprogramma(id=f"c{contratto}-{numero}", ente_id=ente, contratto_id=contratto, numero=numero, nome=f"Cronoprogramma n. {numero}", stato=stato, inizio=D("2027-03-01"))
    att = []
    for n, (codice, nome, inizio, fine, importo, altro) in enumerate(righe):
        att.append(AttivitaCronoprogramma(id=f"a{contratto}-{numero}-{codice}", cronoprogramma_id=v.id, ordine=n, codice=codice, nome=nome, inizio=D(inizio) if inizio else None,
                                          fine=D(fine) if fine else None, importo=Decimal(importo) if importo else None, **{"avanzamento": Decimal(0), **altro}))  # fmt: skip
    return [v, *att]


RIGHE = [("1", "Edili", "2027-03-01", "2027-03-20", "3000", {}), ("2", "Demolizioni", "2027-03-01", "2027-03-10", "1000", {"padre_id": "a1-1-1", "avanzamento": Decimal(30)}),
         ("3", "Murature", "2027-03-11", "2027-03-20", "2000", {"padre_id": "a1-1-1"}), ("4", "Impianti", None, None, "500", {}), ("5", "Collaudo", "2027-03-25", "2027-03-25", None, {"cardine": True})]  # fmt: skip


class Api(unittest.TestCase):
    def setUp(self):
        self.cartella = tempfile.TemporaryDirectory()
        base = Path(self.cartella.name)
        os.environ["AURA_ARCHIVIO_CONTRATTI"], os.environ["AURA_SOTTOCARTELLA_BIM"] = str(base / "CONTRATTI"), "BIM"
        scrivi(base / "CONTRATTI", f"{C1}/01_Istruttoria/x.txt", "x")
        (base / "CONTRATTI" / "BIM").mkdir(parents=True, exist_ok=True)
        self.url = f"sqlite+aiosqlite:///{self.cartella.name}/prova.db"
        from main import create_app

        async def dati():
            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            async with async_sessionmaker(motore, expire_on_commit=False)() as db:
                ente = Ente(codice="esempio", nome="Azienda USL di Esempio", dati_json={}, moduli_json=["redazione"])
                altro = Ente(codice="altro", nome="Altro", dati_json={}, moduli_json=[])
                db.add_all([ente, altro])
                await db.flush()
                self.ente_id = ente.id
                db.add(EnteDominio(dominio="macro.example.it", ente_id=ente.id))
                gruppi = await G.assicura_gruppi(db, ente.id)
                permessi = {"paolo": ("RUP", "usa", "mostra", "mostra"), "bim": ("TECNICI", "usa", "inattivo", "mostra"), "senzaimporti": ("DIRIGENTE", "mostra", "mostra", "inattivo"),
                            "fuori": ("VISITATORI", "inattivo", "usa", "usa")}  # fmt: skip
                chiavi = list(gruppi)
                for nome, (gruppo, *pp) in permessi.items():
                    if gruppo not in gruppi:
                        gruppo = next(k for k in chiavi if k not in ("ADMIN", "RUP", "TECNICI", "VISITATORI"))
                    u = User(ente_id=ente.id, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD), email=PAOLO if nome == "paolo" else None)
                    G.assegna(u, gruppi[gruppo])
                    db.add(u)
                    await db.flush()
                    for voce, p in zip(("bim.visualizzatore", "procedimento.esecuzione", "contabilita.computi"), pp, strict=True):
                        r = await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == gruppi[gruppo].id, GruppoVoce.voce == voce).values(permesso=p))
                        assert r.rowcount, (gruppo, voce)
                uno = [elemento(1, "IFCWALL", "Muro 1"), elemento(2, "IFCWALL", "Muro 2"), elemento(3, "IFCSLAB", "Solaio"), elemento(4, "IFCSPACE", "Locale")]
                due = [elemento(1, "IFCWALL", "Muro 1"), elemento(3, "IFCSLAB", "Solaio"), elemento(5, "IFCWALL", "Muro 5")]
                self.modello, self.v = modello(db, base / "CONTRATTI" / "BIM", ente.id, 1, "Architettonico", [uno, due, None])
                self.modello2, self.w = modello(db, base / "CONTRATTI" / "BIM", ente.id, 1, "Strutture", [[elemento(9, "IFCBEAM", "Trave")]])
                _, (self.altrui,) = modello(db, base / "CONTRATTI" / "BIM", altro.id, 1, "Di altri", [uno])
                await db.flush()
                await db.execute(update(BimModello).where(BimModello.id == self.modello).values(contratto_id=1))
                db.add_all(crono(ente.id, 1, 1, "vigente", RIGHE))
                db.add_all(crono(ente.id, 5, 1, "vigente", [("1", "Unica", "2027-01-01", "2027-01-02", "10", {})]))
                db.add_all([Sal(ente_id=ente.id, contratto_id=1, numero=1, data=D("2027-03-12"), totale=Decimal("900")), Sal(ente_id=ente.id, contratto_id=1, numero=2, totale=Decimal(5))])

                def riga(n, v, **k):
                    return {"origine": {"tipo": "ifc", "versione": v, "guid": guid(n)}, "lunghezza": "1", **k}

                db.add(BozzaComputo(id="b1", ente_id=ente.id, contratto_id=1, prezzario_id="p", titolo="Computo", dati={"voci": [
                    {"codice": "A", "descrizione": "Muro", "categoria": "Edili > murature", "misure": [riga(1, self.v[0]), riga(2, self.v[0]), riga(3, self.v[0], detrazione=True)]},
                    {"codice": "B", "descrizione": "Boh", "categoria": "Altro", "misure": [riga(3, self.v[0])]}]}))  # fmt: skip
                db.add(BozzaComputo(id="b2", ente_id=ente.id, contratto_id=1, prezzario_id="p", titolo="A mano", dati={"voci": []}))
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        self.app = create_app(Settings(
            secondo_fattore_amministratori=False, _env_file=None, database_url=self.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="esempio",
            llm_provider="ollama", llm_model="prova", archivio_dir=self.cartella.name, upload_max_mb=1, rabbitmq_url="amqp://n:n@127.0.0.1:1/"))  # fmt: skip

    def tearDown(self):
        os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        os.environ.pop("AURA_SOTTOCARTELLA_BIM", None)
        self.cartella.cleanup()

    def c(self, utente="paolo"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": utente, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

        def chiama(metodo, percorso, atteso=200, **k):
            r = getattr(c, metodo)(U + percorso, base_url=ENTE, **k)
            self.assertEqual(r.status_code, atteso, r.data[:600].decode("utf-8", "replace"))
            return r.get_json(silent=True) if r.is_json else r

        return chiama

    def nel_db(self, *righe, fai=()):
        async def vai():
            motore = create_async_engine(self.url)
            async with async_sessionmaker(motore, expire_on_commit=False)() as db:
                db.add_all(righe)
                r = [(await db.execute(q)).all() if q.is_select else await db.execute(q) for q in fai]
                await db.commit()
            await motore.dispose()
            return r

        return asyncio.run(vai())

    def collega(self, c, versione, *voci, atteso=200, contratto=1, aperte=None):
        return c("post", f"/{contratto}/collega", atteso, json={"versione": versione, "versioni": aperte or [self.v[0]], "voci": list(voci)})

    def voce(self, codice, *aggiungi, tipo=None, versione=None, **altro):
        return {"attivita_id": f"a1-1-{codice}", "tipo": tipo, "elementi": [{"versione": versione or self.v[0], "aggiungi": [guid(n) for n in aggiungi], **altro}]}

    def preparata(self, c):
        return self.collega(c, 0, self.voce("2", 3, tipo="demolizione"), self.voce("3", filtri=MURI))

    def test_collegare(self):
        c = self.c()
        r = c("get", f"/contratti?versioni={self.v[0]}")["contratti"]
        self.assertEqual([(x["id"], x["del_modello"], x["cronoprogramma"], x["simulazione"]) for x in r], [(1, True, True, False), (5, False, True, False)])
        d = c("get", f"/1?versioni={self.v[0]}")
        self.assertEqual((d["versione"], d["collegamenti"], d["attivita_non_collegate"], d["permessi"]), (0, [], 4, {"cronoprogramma": True, "importi": True, "collega": True}))
        self.assertEqual((d["dal"], d["al"]), ("2027-03-01", "2027-03-25"))
        e = d["economia"]  # la stessa curva del cronoprogramma: l'attività senza date resta fuori e si dice
        self.assertEqual((e["dal"], e["previsto"][0], e["previsto"][1], e["previsto"][10], e["previsto"][-1]), ("2027-02-28", "0.00", "100.00", "1000.00", "3000.00"))
        self.assertEqual([s["importo"] for s in e["sal"]], ["900.00"])
        self.assertEqual(len(e["avvisi"]), 2)
        d = self.preparata(c)
        self.assertEqual((d["versione"], d["attivita_non_collegate"], d["da_confermare"], d["persi"]), (1, 2, 0, []))
        x = {y["attivita_id"]: y for y in d["collegamenti"]}
        self.assertEqual((x["a1-1-2"]["tipo"], x["a1-1-2"]["modelli"][0]["a_mano"], x["a1-1-3"]["modelli"][0]["da_regola"]), ("demolizione", [guid(3)], [guid(1), guid(2)]))
        # si aggiunge e si toglie senza riscrivere il resto
        d = self.collega(c, 1, self.voce("3", 3), self.voce("2", togli=[guid(3)]))
        x = {y["attivita_id"]: y for y in d["collegamenti"]}
        self.assertEqual((x["a1-1-3"]["modelli"][0]["a_mano"], x["a1-1-3"]["modelli"][0]["filtri"][0]["campo"], x["a1-1-2"]["modelli"], x["a1-1-2"]["tipo"]), ([guid(3)], "classe", [], "demolizione"))
        d = self.collega(c, 2, self.voce("3", togli=[guid(3)], filtri=[]))  # costruzione e niente elementi: come mai collegata
        self.assertEqual([y["attivita_id"] for y in d["collegamenti"]], ["a1-1-2"])
        self.assertEqual(self.nel_db(fai=[select(AuditLog.azione).where(AuditLog.entita == "bim_simulazioni")])[0], [("COLLEGATA",)] * 3)

    def test_errori(self):
        c = self.c()
        self.collega(c, 0, self.voce("1", 1), atteso=422)  # un gruppo
        self.collega(c, 0, self.voce("77", 1), atteso=422)
        self.collega(c, 0, self.voce("3", 88), atteso=422)  # non è nel modello
        self.collega(c, 0, self.voce("3", filtri=[{"campo": "boh", "op": "=", "valore": "x"}]), atteso=422)
        self.collega(c, 0, self.voce("5", 1, tipo="solo_tempo"), atteso=422)
        self.collega(c, 0, self.voce("3", 1, versione=self.v[2]), atteso=409)  # non convertita
        self.collega(c, 0, self.voce("3", 1, versione=self.altrui), atteso=404)
        self.collega(c, 3, self.voce("3", 1), atteso=409)
        self.assertEqual(c("get", "/1")["versione"], 0)  # nessun errore ha salvato qualcosa
        self.preparata(c)
        self.collega(c, 0, self.voce("3", 1), atteso=409)
        self.collega(c, 7, self.voce("3", 1), atteso=409)
        c("get", "/999", 404)
        c("get", f"/1?versioni={self.altrui}", 404)
        c("delete", "/1/collegamenti/x?versione=1", 404)
        self.assertEqual(c("get", "/1")["versione"], 1)
        self.collega(c, 0, {"attivita_id": "a5-1-1", "elementi": []}, atteso=403, contratto=5)  # non è un suo contratto
        self.assertFalse(c("get", "/5")["permessi"]["collega"])

    def test_permessi(self):
        self.c("fuori")("get", "/contratti", 403)
        b, s = self.c("bim"), self.c("senzaimporti")
        self.assertEqual(b("get", f"/contratti?versioni={self.v[0]}")["contratti"], [])
        b("get", "/1", 404)
        self.collega(b, 0, self.voce("3", 1), atteso=403)
        d = s("get", f"/1?versioni={self.v[0]}")
        self.assertEqual((d["permessi"], "economia" in d, "importo" in str(d["attivita"])), ({"cronoprogramma": True, "importi": False, "collega": False}, False, False))
        self.preparata(self.c())
        self.assertEqual([x["id"] for x in b("get", "/contratti")["contratti"]], [1])
        r = b("get", f"/1?versioni={self.v[0]}")
        self.assertEqual([(x["nome"], x["inizio"]) for x in r["attivita"]], [("Demolizioni", "2027-03-01"), ("Murature", "2027-03-11")])
        self.assertEqual((r["attivita_non_collegate"], r["permessi"]), (2, {"cronoprogramma": False, "importi": False, "collega": False}))
        testo = str(r)
        for vietato in ("importo", "economia", "avanzamento", "previsto", "Impianti", "3000"):
            self.assertNotIn(vietato, testo)
        self.collega(b, 1, self.voce("3", 1), atteso=403)
        b("post", "/1/riallinea", 403, json={"versione": 1})
        b("get", "/1/computi", 403)
        b("post", "/1/proposta", 403, json={"versioni": [self.v[0]], "bozza_id": "b1"})
        s("get", "/1/computi", 403)
        s("get", f"/1/tabella?versioni={self.v[0]}", 403)  # solo «Mostra» sul Visualizzatore
        self.collega(s, 1, self.voce("3", 1), atteso=403)
        titoli = self.foglio(b("get", f"/1/tabella?versioni={self.v[0]}&formato=csv&giorno=2027-03-15"))[0]
        self.assertEqual(len(titoli), 7)
        self.assertNotIn("mporto", str(titoli))

    @staticmethod
    def foglio(r):
        return list(csv.reader(io.StringIO(r.data.decode("utf-8-sig")), delimiter=";"))

    def test_modello_nuovo(self):
        c = self.c()
        self.collega(c, 0, self.voce("3", 1, 2, filtri=MURI), self.voce("2", 9, versione=self.w[0]), aperte=[self.v[0]])
        d = c("get", f"/1?versioni={self.v[1]}")
        x = {y["attivita_id"]: y for y in d["collegamenti"]}
        m = x["a1-1-3"]["modelli"][0]
        self.assertEqual((m["da_regola"], m["a_mano"], m["n_persi"], m["persi"]), ([guid(1), guid(5)], [guid(1)], 1, [{"guid": guid(2), "nome": "IfcWall Muro 2"}]))
        self.assertEqual((x["a1-1-2"]["modelli"], x["a1-1-2"]["altri_modelli"]), ([], ["Strutture"]))
        d = self.collega(c, 1, self.voce("3", versione=self.v[1], togli_persi=True), aperte=[self.v[1]])
        self.assertEqual({y["attivita_id"]: y for y in d["collegamenti"]}["a1-1-3"]["modelli"][0]["n_persi"], 0)

    def nuovo_cronoprogramma(self):
        righe = [("1", "Opere", "2027-04-01", "2027-04-30", "3500", {}), ("2", "Scavi", "2027-04-01", "2027-04-02", "500", {"padre_id": "a1-2-1"}),
                 ("3", "Demolizioni", "2027-04-03", "2027-04-10", "1000", {"padre_id": "a1-2-1"})]  # fmt: skip
        self.nel_db(*crono(self.ente_id, 1, 2, "vigente", righe), fai=[update(Cronoprogramma).where(Cronoprogramma.id == "c1-1").values(stato="superato")])

    def test_cronoprogramma_nuovo(self):
        c = self.c()
        self.preparata(c)
        self.nuovo_cronoprogramma()
        d = c("get", f"/1?versioni={self.v[0]}")
        self.assertEqual((d["cronoprogramma"]["numero"], d["da_confermare"]), (2, 1))
        x = d["collegamenti"][0]
        self.assertEqual((x["attivita_id"], x["tipo"], x["modelli"][0]["a_mano"]), ("a1-2-3", "demolizione", [guid(3)]))
        self.assertIn("era 2, ora è 3", x["da_controllare"])
        perso = d["persi"][0]
        self.assertEqual((perso["codice"], perso["nome"], perso["regole"], perso["scelti"]), ("3", "Murature", 1, 0))
        d = c("post", "/1/riallinea", json={"versione": 1, "versioni": [self.v[0]]})
        self.assertEqual((d["da_confermare"], d["versione"], d["collegamenti"][0]["da_controllare"], len(d["persi"])), (0, 2, None, 1))
        sposta = {"versione": 2, "versioni": [self.v[0]]}
        c("post", f"/1/collegamenti/{perso['id']}/sposta", 422, json=sposta | {"attivita_id": "a1-2-3"})  # ha già i suoi
        c("post", f"/1/collegamenti/{perso['id']}/sposta", 422, json=sposta | {"attivita_id": "a1-2-1"})  # gruppo
        d = c("post", f"/1/collegamenti/{perso['id']}/sposta", json=sposta | {"attivita_id": "a1-2-2"})
        self.assertEqual((d["persi"], {y["attivita_id"] for y in d["collegamenti"]}), ([], {"a1-2-2", "a1-2-3"}))
        d = c("delete", f"/1/collegamenti/{perso['id']}?versione={d['versione']}&versioni={self.v[0]}")
        self.assertEqual(len(d["collegamenti"]), 1)
        self.assertEqual(len(self.nel_db(fai=[select(BimSimulazioneAttivita.id)])[0]), 2)  # eliminazione logica
        # senza un cronoprogramma vigente i collegamenti restano, fra i persi
        self.nel_db(fai=[update(Cronoprogramma).values(stato="superato")])
        d = c("get", f"/1?versioni={self.v[0]}")
        self.assertEqual((d["cronoprogramma"], d["attivita"], len(d["persi"]), d["dal"]), (None, [], 1, None))

    def test_computo(self):
        c = self.c()
        r = c("get", f"/1/computi?versioni={self.v[1]}")
        self.assertEqual(r, {"computi": [{"id": "b1", "titolo": "Computo", "misure": 4}], "altri": 1})
        self.assertEqual(c("get", f"/1/computi?versioni={self.w[0]}")["computi"], [])
        r = c("post", "/1/proposta", json={"versioni": [self.v[1]], "bozza_id": "b1"})["righe"]
        self.assertEqual([(x["gruppo"], x["attivita_id"], x["elementi"], x["non_trovati"], x["detrazioni"]) for x in r], [("Edili > murature", "a1-1-3", 1, 1, 1), ("Altro", None, 1, 0, 0)])
        self.assertEqual(r[0]["modelli"], [{"versione": self.v[1], "guid": [guid(1)]}])
        self.assertEqual(c("get", "/1")["versione"], 0)
        c("post", "/1/proposta", 404, json={"versioni": [self.v[1]], "bozza_id": "x"})
        c("post", "/5/proposta", 404, json={"versioni": [self.v[1]], "bozza_id": "b1"})

    def test_tabella(self):
        c = self.c()
        self.preparata(c)
        u = f"/1/tabella?versioni={self.v[0]},{self.w[0]}&formato=csv&giorno="
        f = self.foglio(c("get", u + "2027-03-15"))
        righe = {r[1]: r for r in f[1:]}
        self.assertEqual(righe["Demolizioni"][:7], ["2", "Demolizioni", "Demolizione", "01/03/2027", "10/03/2027", "Finita", "1"])
        self.assertEqual(righe["Murature"][5:7] + [righe["Murature"][-1]], ["In corso", "2", "1000,0"])
        self.assertEqual(righe["Impianti"][5], "Senza date")
        self.assertEqual(righe["Elementi senza attività"][6], "1")  # la trave; il locale non conta
        self.assertEqual(righe["Importo previsto cumulato al 15/03/2027"][-1], "2000,0")
        self.assertEqual(righe["SAL registrati fino al 15/03/2027: n. 1 del 12/03/2027"][-1], "900,0")
        self.assertIn("SAL registrati fino al 11/03/2027: nessuno", {r[1] for r in self.foglio(c("get", u + "2027-03-11"))})
        self.assertNotIn("Edili", righe)  # i gruppi raddoppierebbero gli importi
        passato = (date.today() - timedelta(400)).isoformat()
        self.assertEqual({r[1]: r for r in self.foglio(c("get", u + passato))}["Demolizioni"][7:10], ["0,0", "30,0", "Avanti"])
        f = self.foglio(c("get", u + "2027-03-15&elenco=elementi"))
        stati = {r[3]: (r[7], r[9]) for r in f[1:]}
        self.assertEqual(stati, {"Muro 1": ("In corso", "Murature"), "Muro 2": ("In corso", "Murature"), "Solaio": ("Demolito o rimosso", "Demolizioni"), "Trave": ("Senza attività", "")})
        self.assertNotIn("mporto", str(f))
        for formato in ("xlsx", "ods"):
            self.assertGreater(len(c("get", f"/1/tabella?versioni={self.v[0]}&formato={formato}").data), 500)
        c("get", u + "ieri", 422)
        c("get", "/1/tabella", 422)
        c("get", u + "2027-03-15&formato=pdf", 200)  # vale il primo formato
        c("get", f"/1/tabella?versioni={self.v[0]}&formato=pdf", 422)

    def test_procedura_guidata(self):
        self.preparata(self.c())
        cliente = PP.entra(self.app, "paolo")
        sorgente = (RADICE / "common/macro/procedure/bim_simulazione.aura").read_text("utf-8")
        for che in ("Le attività", "Gli elementi"):
            e = PP.prova_procedura(self.app, cliente, sorgente, {"che": che, "versioni": "Architettonico"})
            self.assertEqual(e[:2], ("CONCLUSA", ""))


if __name__ == "__main__":
    unittest.main()
