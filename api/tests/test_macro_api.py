"""API delle macro (/api/v1/macro) su un'applicazione vera con SQLite: catalogo aggiornato, procedure, esecuzioni, conferme, file,
isolamento fra utenti ed enti, interruzioni, permessi, tentativi ostili, esempi della guida, pulizia del worker.
    cd api/tests && python test_macro_api.py
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import prova_procedure as prova  # applicazione e dati di prova

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from auth import password as pw
from common import gruppi as G
from common.macro import interprete as I
from common.macro import procedure as P
from common.macro import sicurezza as S
from common.macro.catalogo import FILE
from common.macro.nomi import NOMI, SE_SCRIVE
from common.macro.modelli import MacroEsecuzione, MacroFile, pulisci
from common.models import AuditLog, Ente, EnteDominio, Gruppo, GruppoVoce, Modulo, Ruolo, User

B = "/api/v1/macro"
TESTA = 'procedura {codice}\ntitolo "Prova"\npagine {pagina}\n'
CHIAVE = "chiave-di-prova-per-la-cifratura-0123456789"


def macro(corpo: str, codice: str = "mie.prova", pagina: str = "strumenti.macro") -> str:
    return TESTA.format(codice=codice, pagina=pagina) + corpo


class MacroApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        base = Path(cls.cartella.name)
        prova.crea_app(base)  # il database pronto
        impostazioni = prova.impostazioni(base).model_copy(update={"chiave_cifratura": CHIAVE, "upload_max_mb": 1})
        cls.app = create_app(impostazioni)
        cls.url = impostazioni.database_url

        async def utenti(s):
            ente = (await s.scalars(select(Ente))).one()
            altro = Ente(codice="altro", nome="Altro ente", dati_json={}, moduli_json=list(Modulo.TUTTI))
            s.add(altro)
            await s.flush()
            s.add(EnteDominio(dominio="altro.example.it", ente_id=altro.id))
            s.add(User(ente_id=altro.id, username="estraneo", origine="LOCALE", password_hash=pw.calcola(prova.PASSWORD), ruoli=[Ruolo.ADMIN]))
            await G.assicura_gruppi(s, ente.id)
            for nome, permesso in (("consulta", G.MOSTRA), ("opera", G.USA), ("niente", G.INATTIVO)):
                gruppo = Gruppo(ente_id=ente.id, codice=nome.upper(), nome=nome, ordine=20, ruoli=[])
                s.add(gruppo)
                await s.flush()
                s.add_all([GruppoVoce(gruppo_id=gruppo.id, voce=v, permesso=permesso) for v in G.FOGLIE])
                s.add(User(ente_id=ente.id, username=nome, origine="LOCALE", gruppo_id=gruppo.id, password_hash=pw.calcola(prova.PASSWORD), ruoli=[]))
            # nel gruppo predefinito Amministrativi, con i permessi iniziali
            amm = (await s.scalars(select(Gruppo).where(Gruppo.codice == "AMMINISTRATIVI"))).one()
            s.add(User(ente_id=ente.id, username="ammin", origine="LOCALE", gruppo_id=amm.id, password_hash=pw.calcola(prova.PASSWORD), ruoli=[]))
            await s.commit()

        cls.sql(utenti)

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    @classmethod
    def sql(cls, lavoro):
        async def gira():
            motore = create_async_engine(cls.url)
            async with AsyncSession(motore, expire_on_commit=False) as s:
                r = await lavoro(s)
                await s.commit()
            await motore.dispose()
            return r

        return asyncio.run(gira())

    def cliente(self, utente="admin", ente=prova.ENTE):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ente, json={"username": utente, "password": prova.PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def chiama(self, c, metodo, percorso, stato=200, ente=prova.ENTE, **altro):
        r = getattr(c, metodo)(B + percorso, base_url=ente, **altro)
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True)[:500])
        return r.get_json() if r.is_json else r

    def avvia(self, c, sorgente=None, codice=None, **altro):
        e = self.chiama(c, "post", "/esecuzioni", 201, json={"sorgente": sorgente, "codice": codice, **altro})
        self.assertEqual(e["stato"], I.PRONTA)
        return self.avanti(c, e)

    def avanti(self, c, e, *risposta, stato=200, richiesta_id=None):
        corpo = {} if not risposta else {"risposta": risposta[0], "richiesta_id": richiesta_id or (e["richiesta"] or {}).get("id")}
        return self.chiama(c, "post", f"/esecuzioni/{e['id']}/avanza", stato, json=corpo)

    def messaggi(self, e):
        return [x["testo"] for x in e["eventi"] if x["tipo"] in ("messaggio", "avviso")]

    # ----------------------------------------------------------------------- catalogo

    def test_catalogo_aggiornato(self):
        """La copia per gli autori è quella delle rotte di oggi: `python3 api/src/macro_catalogo.py --scrivi`."""
        import macro_catalogo as MC

        c = MC.costruisci(self.app)
        self.assertEqual(FILE.read_text(encoding="utf-8"), MC.testo_json(c), "python3 api/src/macro_catalogo.py --scrivi")
        self.assertEqual(FILE.with_suffix(".md").read_text(encoding="utf-8"), MC.testo_md(c))
        # ogni rotta è nel catalogo o è vietata apposta; gli elenchi di sicurezza.py non hanno nomi vecchi
        rotte = {r.endpoint for r in self.app.url_map.iter_rules()}
        self.assertEqual({r for r in rotte if r not in c}, {r for r in rotte if S.classe(r, "GET") == S.VIETATA})
        self.assertEqual(S.ELENCATE - rotte, set())
        self.assertEqual([n for n in (*NOMI, *SE_SCRIVE) if n not in c], [])
        self.assertEqual([n for n in SE_SCRIVE if c.get(n).classe != S.LIBERA], [])
        for o in c.operazioni.values():
            if o.metodo == "DELETE":
                self.assertNotEqual(o.classe, S.LIBERA, o.nome)
            self.assertNotRegex(o.nome, r"^(auth|macro|chat_ai|secondo_fattore)")
        for nome in ("ente.reimposta_password", "gruppi.aggiorna_gruppo", "mcp.nuova_chiave", "strumenti_mcp.approva", "riservatezza.cambia_modalita",
                     "registro_ia.cambia_conservazione", "prevenzione_documento.firma"):  # fmt: skip
            self.assertEqual(c.get(nome).classe, S.A_MANO, nome)

    def test_operazioni(self):
        c = self.cliente()
        r = self.chiama(c, "get", "/operazioni?testo=contatori")
        self.assertTrue(r["operazioni"])
        r = self.chiama(c, "get", "/operazioni?voce=affitti")
        self.assertTrue(all("affitti" in json.dumps(o) for o in r["operazioni"]))
        crea = self.chiama(c, "get", "/operazioni?testo=patrimonio.crea")["operazioni"][0]
        self.assertEqual((crea["classe"], crea["segnaposto"]), ("libera", ["tabella"]))

    # ----------------------------------------------------------------------- procedure

    def test_procedure_e_permessi(self):
        def codici(utente, pagina=""):
            return [p["codice"] for p in self.chiama(self.cliente(utente), "get", f"/procedure?pagina={pagina}")["procedure"]]

        self.assertIn("patrimonio.sedi.nuova", codici("admin", "patrimonio.sedi"))
        self.assertIn("patrimonio.sedi.nuova", codici("admin", "patrimonio.sedi%23Scheda senza procedure sue"))
        self.chiama(self.cliente("niente"), "get", "/procedure", 403)
        c = self.cliente("consulta")
        self.chiama(c, "get", "/procedure/patrimonio.sedi.nuova", 404)  # «Macro» a «Mostra»: solo quelle di sola lettura
        self.assertEqual({p["permesso"] for p in self.chiama(c, "get", "/procedure")["procedure"]}, {"mostra"})
        self.permessi("CONSULTA", {"patrimonio.macro": G.USA})
        self.addCleanup(self.permessi, "CONSULTA", {"patrimonio.macro": G.MOSTRA})
        nuova = self.chiama(c, "get", "/procedure/patrimonio.sedi.nuova")
        self.assertEqual((nuova["eseguibile"], nuova["origine"]), (False, "predefinita"))
        self.assertTrue(nuova["motivo"] and nuova["passi"] and nuova["sorgente"])
        self.chiama(c, "post", "/esecuzioni", 403, json={"codice": "patrimonio.sedi.nuova"})
        self.chiama(c, "post", "/esecuzioni", 403, json={"sorgente": macro('mostra "x"\n')})  # «Mostra»: solo quelle pronte
        self.assertEqual(self.avvia(c, codice="patrimonio.sedi.dati_mancanti")["stato"], I.CONCLUSA)
        self.assertEqual(self.app.test_client().get(B + "/procedure", base_url=prova.ENTE).status_code, 401)

    def permessi(self, gruppo, voci):
        async def f(s):
            g = (await s.scalars(select(Gruppo).where(Gruppo.codice == gruppo))).one()
            for voce, p in voci.items():
                await s.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == g.id, GruppoVoce.voce == voce).values(permesso=p))
        self.sql(f)

    def test_riga_macro_di_ogni_voce(self):
        def elenco(utente, pagina=None):
            r = self.chiama(self.cliente(utente), "get", "/procedure" + (f"?pagina={pagina}" if pagina else ""))
            return {p["codice"]: p for p in r["procedure"]}

        tutte, casa = elenco("opera"), elenco("opera", "home")
        voci = {c: {x.split("#")[0].split(".")[0] for x in p["pagine"]} for c, p in tutte.items()}
        solo_casa = {c for c in casa if voci[c] == {"home"}}
        self.assertTrue(solo_casa)
        self.permessi("OPERA", {"patrimonio.macro": G.INATTIVO})
        try:
            senza = elenco("opera")
            self.assertEqual(elenco("opera", "patrimonio.sedi"), {})
            self.assertNotIn("patrimonio.sedi.nuova", senza)
            self.assertFalse([c for c in senza if voci[c] <= {"patrimonio", "home"} and "patrimonio" in voci[c]])
            # le altre voci restano
            self.assertEqual({c for c in tutte if voci[c] - {"patrimonio", "home"}}, {c for c in senza if voci[c] - {"home"}})
            self.chiama(self.cliente("opera"), "post", "/esecuzioni", 404, json={"codice": "patrimonio.sedi.nuova"})
            self.permessi("OPERA", {"patrimonio.macro": G.MOSTRA})
            self.assertEqual({p["permesso"] for p in elenco("opera", "patrimonio.sedi").values()}, {"mostra"})
            # Home: basta una riga attiva, e non serve quella di Strumenti
            self.permessi("OPERA", dict.fromkeys(G.MACRO.values(), G.INATTIVO) | {"energia.macro": G.USA})
            self.assertEqual(set(elenco("opera", "home")), solo_casa)
            self.chiama(self.cliente("opera"), "post", "/esecuzioni", 403, json={"sorgente": macro('mostra "x"\n')})
            self.permessi("OPERA", {"energia.macro": G.INATTIVO})
            self.chiama(self.cliente("opera"), "get", "/procedure", 403)
        finally:
            self.permessi("OPERA", dict.fromkeys(G.MACRO.values(), G.USA))

    def test_procedura_di_piu_voci(self):
        """Basta una delle sue voci, con la pagina e la riga «Macro» insieme; AURA-Home conta solo se è l'unica pagina."""
        import macro_procedure as MP

        def accesso(pagine, permesso="usa", **voci):
            return MP._accesso(MP.analizza(TESTA.format(codice="x.y", pagina=pagine) + f"permesso {permesso}\n" + 'mostra "x"\n')[0],
                               {k.replace("__", "."): v for k, v in voci.items()})  # fmt: skip

        due = "patrimonio.sedi, contratti.contratti"
        sedi, contratti = {"patrimonio__sedi": G.USA}, {"contratti__contratti": G.USA}
        self.assertEqual(accesso(due, **sedi, **contratti, contratti__macro=G.USA), (True, True))
        self.assertEqual(accesso(due, **sedi, contratti__macro=G.USA), (False, False))  # la riga di una voce non vale per l'altra
        self.assertEqual(accesso(due, patrimonio__sedi=G.MOSTRA, patrimonio__macro=G.USA), (True, False))
        self.assertEqual(accesso(due, **sedi, patrimonio__macro=G.MOSTRA), (False, False))
        self.assertEqual(accesso(due, "mostra", **sedi, patrimonio__macro=G.MOSTRA), (True, True))
        self.assertEqual(accesso("home", energia__macro=G.USA), (True, True))
        self.assertEqual(accesso("home, patrimonio.sedi", energia__macro=G.USA), (False, False))
        self.assertEqual(accesso("home, patrimonio.sedi", patrimonio__macro=G.USA), (True, True))

    def test_procedura_di_un_gruppo(self):
        """`gruppi amministrativi`: chi non è in quel gruppo non la vede e non la può chiamare, anche con «Usa» ovunque."""
        codice = "contabilita.fatture.termini"
        for utente, vede in (("admin", True), ("ammin", True), ("opera", False), ("consulta", False)):
            codici = {p["codice"] for p in self.chiama(self.cliente(utente), "get", "/procedure")["procedure"]}
            self.assertEqual(codice in codici, vede, utente)
        c = self.cliente("opera")
        self.chiama(c, "get", f"/procedure/{codice}", 404)
        self.chiama(c, "post", "/esecuzioni", 404, json={"codice": codice})
        self.assertEqual(self.avvia(c, macro(f"chiama {codice}\n"))["stato"], I.ERRORE)

    def test_non_si_propone_cio_che_si_fermerebbe(self):
        """Chi ha «Usa» sulla pagina ma non il ruolo o la voce di una rotta chiamata lo sa prima di cominciare."""
        def procedure(utente):
            return {p["codice"]: p for p in self.chiama(self.cliente(utente), "get", "/procedure")["procedure"]}

        opera = procedure("opera")  # «Usa» ovunque, nessun ruolo interno
        self.assertTrue(opera["patrimonio.sedi.nuova"]["eseguibile"])
        for codice, parola in (("atti.modelli.pubblica", "Gestore dei modelli"), ("atti.fasi.nuova", "amministratore"), ("contratti.tipi_ruolo.importa", "amministratore")):
            self.assertFalse(opera[codice]["eseguibile"], codice)
            self.assertIn(parola, opera[codice]["motivo"])
        self.chiama(self.cliente("opera"), "post", "/esecuzioni", 403, json={"codice": "atti.fasi.nuova"})
        self.assertEqual([c for c, p in procedure("admin").items() if not p["eseguibile"]], [])

        def moduli(elenco):
            async def cambia(s):
                await s.execute(update(Ente).where(Ente.codice == "ente").values(moduli_json=elenco))
            self.sql(cambia)

        moduli([m for m in Modulo.TUTTI if m != Modulo.PERFORMANCE])
        try:
            spente = {c for c, p in procedure("admin").items() if not p["eseguibile"]}
        finally:
            moduli(list(Modulo.TUTTI))
        self.assertTrue(spente and all("performance" in c or "trasparenza" in c or "relazioni" in c for c in spente), spente)

    def test_macro_proprie_e_condivise(self):
        a, o, x = self.cliente(), self.cliente("opera"), self.cliente("estraneo", "http://altro.example.it")
        testo = macro('mostra "uno"\n', "mie.una", "patrimonio.sedi")
        self.chiama(o, "post", "/procedure", 403, json={"sorgente": testo, "condivisa": True})
        r = self.chiama(o, "post", "/procedure", 201, json={"sorgente": testo})
        self.assertEqual((r["origine"], r["eseguibile"]), ("mia", True))
        self.chiama(o, "post", "/procedure", 409, json={"sorgente": testo})
        self.chiama(a, "get", "/procedure/mie.una", 404)
        self.chiama(a, "put", "/procedure/mie.una", 404, json={"sorgente": testo})
        r = self.chiama(o, "put", "/procedure/mie.una", json={"sorgente": testo.replace("mie.una", "mie.due")})
        self.assertEqual(r["codice"], "mie.due")
        self.chiama(a, "post", "/procedure", 201, json={"sorgente": macro('mostra "c"\n', "comune.a", "patrimonio.sedi"), "condivisa": True})
        self.assertEqual(self.chiama(o, "get", "/procedure/comune.a")["origine"], "condivisa")
        self.chiama(o, "put", "/procedure/comune.a", 404, json={"sorgente": testo})
        self.chiama(o, "delete", "/procedure/comune.a", 404)
        self.chiama(o, "post", "/procedure", 409, json={"sorgente": macro('mostra "c"\n', "comune.a")})
        self.chiama(x, "get", "/procedure/comune.a", 404, ente="http://altro.example.it")
        self.chiama(o, "delete", "/procedure/patrimonio.sedi.nuova", 409)
        self.chiama(o, "post", "/procedure", 409, json={"sorgente": macro('mostra "c"\n', "patrimonio.sedi.nuova")})
        r = self.chiama(o, "post", "/procedure", 422, json={"sorgente": macro("mosta 1\n")})
        self.assertEqual(r["detail"]["errori"][0]["riga"], 4)
        self.chiama(o, "delete", "/procedure/mie.due", 204)
        self.chiama(a, "delete", "/procedure/comune.a", 204)

    def test_controlla(self):
        c = self.cliente()
        r = self.chiama(c, "post", "/controlla", json={"sorgente": macro("esegui patrimonio.elimina percorso {tabella: \"sedi\", id_: 1}\n")})
        self.assertEqual((r["valida"], r["operazioni"]), (True, [{"nome": "patrimonio.elimina", "classe": "conferma"}]))
        r = self.chiama(c, "post", "/controlla", json={"sorgente": macro("esegui auth.login\nesegui ente.crea_utente\n")})
        self.assertEqual([x["riga"] for x in r["errori"]], [4, 5])
        self.assertFalse(r["valida"])

    # ----------------------------------------------------------------------- esecuzioni

    def test_giro_completo(self):
        """La procedura vera che crea una sede: domande, scrittura con l'utente giusto, ripresa da un'altra sessione, registro."""
        c = self.cliente("opera")
        e = self.avvia(c, codice="patrimonio.sedi.nuova", valori={"nome": "Sede proposta", "ambito_id": "faenza"})
        self.assertEqual((e["stato"], e["richiesta"]["tipo"], e["richiesta"]["predefinito"]), (I.IN_ATTESA, "scelta", 1))
        c = self.cliente("opera")
        e = self.chiama(c, "get", f"/esecuzioni/{e['id']}")
        e = self.avanti(c, e, 0)
        self.avanti(c, e, "sbagliato", stato=422)
        self.avanti(c, e, "1ZZZ", richiesta_id="vecchia", stato=409)
        e = self.avanti(c, e, "1ZZZ")
        self.assertEqual(e["richiesta"]["predefinito"], "Sede proposta")
        for x in ("Sede di prova", 0, None, None, "Via Prova 1", True):
            e = self.avanti(c, e, x)
        self.assertEqual((e["stato"], e["istruzione"]), (I.CONCLUSA, e["istruzioni"]))
        r = c.get("/api/v1/patrimonio/sedi?f.codice=1ZZZ", base_url=prova.ENTE).get_json()["righe"][0]
        self.assertEqual((r["denominazione"], r["modificato_da"] or r["creato_da"]), ("Sede di prova", "opera"))
        n = e["eventi"][-2]["n"]
        self.assertEqual(len(self.chiama(c, "get", f"/esecuzioni/{e['id']}?dopo={n}")["eventi"]), 1)
        self.avanti(c, e, True, stato=409)
        azioni = self.sql(lambda s: s.scalars(select(AuditLog.azione).where(AuditLog.entita_id == e["id"]).order_by(AuditLog.id)))
        self.assertEqual(sorted(azioni), ["AVVIO", "FINE"])
        self.assertIn(e["id"], [x["id"] for x in self.chiama(c, "get", "/esecuzioni")["esecuzioni"]])

    def test_eliminazione_con_conferma(self):
        c = self.cliente()
        riga = c.post("/api/v1/patrimonio/padiglioni", base_url=prova.ENTE, json={"sede_id": 9, "codice": "1RAV009", "nome": "Prova"}).get_json()
        riga = riga.get("riga", riga)
        testo = macro('prova\n  esegui patrimonio.elimina percorso {tabella: "padiglioni", id_: %d}\nse errore\n  mostra "no"\nfine\n' % riga["id"])
        e = self.avvia(c, testo)
        self.assertEqual((e["richiesta"]["tipo"], e["richiesta"]["pericolo"]), ("conferma", True))
        self.assertIn("eliminazione", e["richiesta"]["testo"])
        valida = lambda: c.get("/api/v1/patrimonio/padiglioni?f.codice=1RAV009", base_url=prova.ENTE).get_json()["totale"] == 1  # noqa: E731
        self.assertEqual((self.avanti(c, e, False)["stato"], valida()), (I.ANNULLATA, True))
        e = self.avvia(c, testo)
        self.assertEqual(self.avanti(c, e, True)["stato"], I.CONCLUSA)
        self.assertFalse(valida())

    def test_file(self):
        c = self.cliente("opera")
        e = self.avvia(c, macro('carica f "Foglio" tipi "csv, xlsx" obbligatorio multiplo\n'
                                'esegui patrimonio.importa percorso {tabella: "sedi"} file {file: f[0]} come a\nmostra "{{a.conteggi.errori}}"\n'
                                'esegui patrimonio.esporta percorso {tabella: "sedi"} parametri {formato: "csv"} come x\nscarica x "Élenco/../sedi"\n'))  # fmt: skip
        su = f"/esecuzioni/{e['id']}/file"
        self.chiama(c, "post", su, 415, data={"file": (io.BytesIO(b"x"), "a.exe")})
        self.chiama(c, "post", su, 413, data={"file": (io.BytesIO(b"x" * (1024 * 1024 + 5)), "a.csv")})
        self.chiama(c, "post", su, 422, data={"file": (io.BytesIO(b""), "a.csv")})
        self.chiama(self.cliente("admin"), "post", su, 404, data={"file": (io.BytesIO(b"x"), "a.csv")})
        f = self.chiama(c, "post", su, 201, data={"file": (io.BytesIO(b"codice;denominazione\n1QQQ;Prova\n"), "../../sedi.csv")})
        self.assertEqual(f["nome"], "sedi.csv")
        e = self.avanti(c, e, [f["file"]])
        self.assertEqual((e["stato"], self.messaggi(e)), (I.CONCLUSA, ["2"]), e["errore"])
        dato = next(x for x in e["eventi"] if x["tipo"] == "file")
        self.assertEqual(dato["nome"], "Élenco_.._sedi.csv")
        r = self.chiama(c, "get", f"{su}/{dato['file']}")
        self.assertIn(b"Codice", r.data)
        self.assertIn("attachment", r.headers["Content-Disposition"])
        for altro in ("admin", "consulta"):
            self.chiama(self.cliente(altro), "get", f"{su}/{dato['file']}", 404)
        # un file di un'altra esecuzione, anche propria, non si usa scrivendone il codice
        e = self.avvia(c, macro('esegui patrimonio.importa percorso {tabella: "sedi"} file {file: {file: "%s"}}\n' % f["file"]))
        self.assertIn("serve un file", e["errore"])

    def test_isolamento(self):
        c = self.cliente("opera")
        e = self.avvia(c, macro('chiedi x testo "X"\nmostra x\n'))
        for utente, ente in (("admin", prova.ENTE), ("consulta", prova.ENTE), ("estraneo", "http://altro.example.it")):
            altro = self.cliente(utente, ente)
            self.chiama(altro, "get", f"/esecuzioni/{e['id']}", 404, ente=ente)
            self.chiama(altro, "post", f"/esecuzioni/{e['id']}/avanza", 404, ente=ente, json={"risposta": "a", "richiesta_id": e["richiesta"]["id"]})
            self.chiama(altro, "post", f"/esecuzioni/{e['id']}/annulla", 404, ente=ente)
            self.assertNotIn(e["id"], json.dumps(self.chiama(altro, "get", "/esecuzioni", ente=ente)))
        self.assertEqual(self.chiama(c, "post", f"/esecuzioni/{e['id']}/annulla")["stato"], I.ANNULLATA)

    def test_permesso_perso_a_meta(self):
        c = self.cliente("opera")
        e = self.avvia(c, macro('chiedi x testo "X"\nesegui patrimonio.crea percorso {tabella: "padiglioni"} corpo {sede_id: 9, codice: "1RAV008", nome: x}\n'))

        def permesso(p):
            async def f(s):
                g = (await s.scalars(select(Gruppo).where(Gruppo.codice == "OPERA"))).one()
                await s.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == g.id, GruppoVoce.voce.like("patrimonio.%")).values(permesso=p))
            self.sql(f)

        permesso(G.MOSTRA)
        try:
            e = self.avanti(c, e, "Nuovo")
            self.assertEqual(e["stato"], I.ERRORE)
            self.assertIn("Solo consultazione", e["errore"])
        finally:
            permesso(G.USA)
        self.assertEqual(self.avanti(c, e, "riprova")["stato"], I.CONCLUSA)

    def test_stato_cifrato(self):
        c = self.cliente("opera")
        e = self.avvia(c, macro('chiedi x testo "X"\nchiedi y testo "Y"\nmostra "{{x}}"\n'))
        e = self.avanti(c, e, "RSSMRA70A01H199Z")
        leggi = lambda: self.sql(lambda s: s.get(MacroEsecuzione, e["id"]))  # noqa: E731
        r = leggi()
        self.assertTrue(r.interno.startswith("cifrato:") and r.vista.startswith("cifrato:"))
        self.assertNotIn("RSSMRA", r.interno + r.vista)
        prima = len(r.interno)
        self.avanti(c, e, None)
        self.assertLess(len(leggi().interno), min(prima, 400))  # finita: le variabili non restano

    # ----------------------------------------------------------------------- interruzioni e blocco

    def test_due_avanza_insieme(self):
        c, c2 = self.cliente("opera"), self.cliente("opera")
        e = self.chiama(c, "post", "/esecuzioni", 201, json={"sorgente": macro("imposta i = 0\nmentre i < 400\n  imposta i = i + 1\n"
                        '  esegui patrimonio.voci percorso {tabella: "ambiti"} come a\nfine\nesegui patrimonio.crea percorso {tabella: "padiglioni"} corpo {sede_id: 9, codice: "1RAV007", nome: "Mai"}\n')})  # fmt: skip
        esito = {}
        t = threading.Thread(target=lambda: esito.update(r=c.post(f"{B}/esecuzioni/{e['id']}/avanza", base_url=prova.ENTE, json={}).get_json()))
        t.start()
        time.sleep(0.5)
        self.chiama(c2, "post", f"/esecuzioni/{e['id']}/avanza", 409, json={})
        self.assertEqual(self.chiama(c2, "post", f"/esecuzioni/{e['id']}/annulla")["stato"], I.ANNULLATA)
        t.join(60)
        self.assertEqual(esito["r"]["stato"], I.ANNULLATA)
        r = c.get("/api/v1/patrimonio/padiglioni?f.codice=1RAV007", base_url=prova.ENTE).get_json()
        self.assertEqual(r["totale"], 0)  # annullata prima della scrittura

    def test_processo_caduto(self):
        c = self.cliente("opera")
        e = self.chiama(c, "post", "/esecuzioni", 201, json={"sorgente": macro('esegui patrimonio.crea percorso {tabella: "ambiti"} corpo {numero: 6, nome: "Doppio"}\nmostra "ok"\n')})
        vista, interno = I.nuova(macro('esegui patrimonio.crea percorso {tabella: "ambiti"} corpo {numero: 6, nome: "Doppio"}\nmostra "ok"\n'))
        vista["stato"] = I.IN_CORSO
        interno["in_corso"] = {"operazione": "patrimonio.crea", "percorso": {"tabella": "ambiti"}, "parametri": None, "corpo": {"numero": 5, "nome": "X"},
                               "modulo": None, "file": {}}  # fmt: skip

        def caduto(fino):
            self.sql(lambda s: s.execute(update(MacroEsecuzione).where(MacroEsecuzione.id == e["id"]).values(
                vista=json.dumps(vista), interno=json.dumps(interno), stato=I.IN_CORSO, blocco="morto", blocco_fino=fino)))  # fmt: skip

        caduto(datetime.now() + timedelta(seconds=30))
        self.chiama(c, "post", f"/esecuzioni/{e['id']}/avanza", 409, json={})  # forse lavora ancora
        caduto(datetime.now() - timedelta(seconds=1))
        r = self.chiama(c, "get", f"/esecuzioni/{e['id']}")
        self.assertEqual(r["stato"], I.DA_VERIFICARE)
        self.assertIn("numero: 5", r["richiesta"]["dettagli"])
        caduto(datetime.now() - timedelta(seconds=1))
        r = self.avanti(c, e)
        self.assertEqual(r["stato"], I.DA_VERIFICARE)
        self.assertEqual(self.avanti(c, r)["stato"], I.DA_VERIFICARE)
        r = self.avanti(c, r, "salta")
        self.assertEqual((r["stato"], self.messaggi(r)), (I.CONCLUSA, ["ok"]))

    # ----------------------------------------------------------------------- tentativi ostili

    def test_ostile(self):
        c = self.cliente()
        # testo non valido: non parte nemmeno
        for corpo in ('esegui auth.login corpo {username: "admin"}', "esegui macro.crea_esecuzione", "esegui chat_ai.messaggio", "esegui ente.crea_utente",
                      'esegui bozze.crea corpo {password: "x"}'):  # fmt: skip
            self.chiama(c, "post", "/esecuzioni", 422, json={"sorgente": macro(corpo + "\n")})
        # valori che cercano di cambiare rotta
        for valore in ("../auth/me", "..", "{tabella}", "%2e%2e", "x/y", "?a=1", "#", "a\x00b"):
            e = self.avvia(c, macro('chiedi x testo "X"\nesegui bozze.dettaglio percorso {bozza_id: x} come r\n'))
            e = self.avanti(c, e, valore)
            self.assertEqual((e["stato"], "utente" in str(e["eventi"]).lower()), (I.ERRORE, False), valore)
        # intestazioni e campi interni non si passano
        for corpo in ({"codice": "a", "sorgente": "b"}, {}, {"sorgente": "x" * 300_000}, {"codice": "patrimonio.sedi.nuova", "valori": {"a": "x" * 200_000}}):
            self.chiama(c, "post", "/esecuzioni", 422, json=corpo)

    def test_niente_macro_dalle_macro(self):
        from macro_esecuzione import INTERNA

        c = self.cliente()
        r = c.get(B + "/procedure", base_url=prova.ENTE, environ_overrides={INTERNA: True})
        self.assertEqual(r.status_code, 403)

    def test_errore_del_motore(self):
        """Un'eccezione imprevista durante una scrittura: non si sa se è fatta, si chiede."""
        import macro_esecuzione as ME

        c = self.cliente("opera")
        vera = ME.Chiamante.esegui
        ME.Chiamante.esegui = lambda *a: (_ for _ in ()).throw(RuntimeError("rotto"))
        try:
            with self.assertLogs("atti_api.macro", "ERROR"):
                e = self.avvia(c, macro('esegui patrimonio.crea percorso {tabella: "ambiti"} corpo {numero: 5, nome: "X"}\n'))
        finally:
            ME.Chiamante.esegui = vera
        self.assertEqual(e["stato"], I.DA_VERIFICARE)

    # ----------------------------------------------------------------------- guida e pulizia

    def test_guida(self):
        r = self.chiama(self.cliente("consulta"), "get", "/guida")
        self.assertTrue(r.headers["Content-Type"].startswith("text/markdown"))
        cliente = self.cliente()
        for esempio in re.findall(r"```aura\n(.*?)```", r.get_data(as_text=True), re.S):
            esito, errore, _ = prova.prova_procedura(self.app, cliente, esempio)
            self.assertEqual((esito, errore), ("CONCLUSA", ""), esempio[:100])

    def test_procedure_predefinite_modello(self):
        cliente = self.cliente()
        for x in P.predefinite().values():
            if x.file == "patrimonio.aura":
                esito, errore, _ = prova.prova_procedura(self.app, cliente, x.sorgente)
                self.assertNotEqual(esito, prova.SBAGLIATA, f"{x.procedura.codice}: {errore}")

    def test_sedi_in_costruzione_fuori_dagli_elenchi_ufficiali(self):
        """Le procedure che contano da sole per il documento di strategia, il riesame o la Regione saltano i cantieri; tolto il segno rientrano."""
        c = self.cliente()

        def patrimonio(metodo, percorso, **corpo):
            r = getattr(c, metodo)(f"/api/v1/patrimonio/{percorso}", base_url=prova.ENTE, json=corpo)
            self.assertLess(r.status_code, 300, r.get_data(as_text=True))
            return r.get_json()

        eventi = [patrimonio("post", "pi_eventi", sede_id=sede, data="2026-05-04", gravita="Principio di incendio", descrizione=f"Prova {sede}")["id"]
                  for sede in (8, 50)]  # fmt: skip

        def righe(codice, titolo):
            e = self.avvia(c, codice=codice)
            tabelle = [x for x in e["eventi"] if x["tipo"] == "tabella" and x["titolo"] == titolo]
            return json.dumps(tabelle, ensure_ascii=False), self.messaggi(e)

        try:
            for segno in (True, False):
                patrimonio("put", "sedi/50", in_costruzione=segno)
                for codice, titolo in (("prevenzione_incendi.eventi.riepilogo", "Eventi per sede"),
                                       ("prevenzione_incendi.eventi.regione", "Da inserire nel portale regionale")):  # fmt: skip
                    testo, messaggi = righe(codice, titolo)
                    self.assertIn("1RAU", testo)
                    self.assertEqual("2FBR" in testo, not segno, (codice, segno))
                    self.assertEqual(any("in costruzione lasciate fuori" in m for m in messaggi), segno, (codice, messaggi))
        finally:
            patrimonio("put", "sedi/50", in_costruzione=False)
            for i in eventi:
                c.delete(f"/api/v1/patrimonio/pi_eventi/{i}", base_url=prova.ENTE)

    def test_chiudi_il_cantiere_di_un_padiglione(self):
        """«Chiudi il cantiere» dall'avviso della fine lavori: il cantiere è già proposto; con dei dati mancanti decide l'utente."""
        c = self.cliente()

        def riga(**campi):
            r = c.put("/api/v1/patrimonio/padiglioni/2", base_url=prova.ENTE, json=campi) if campi else c.get("/api/v1/patrimonio/padiglioni/2", base_url=prova.ENTE)
            self.assertLess(r.status_code, 300, r.get_data(as_text=True))
            return r.get_json().get("riga") or r.get_json()

        riga(in_costruzione=True, fine_lavori_prevista="2026-03-01")
        e = self.avvia(c, codice="patrimonio.sedi.chiudi_cantiere", valori={"cantiere": "padiglione-2"})
        self.assertEqual((e["richiesta"]["nome"], e["richiesta"]["predefinito"]), ("cantiere", 0))
        e = self.avanti(c, e, 0)
        while e["richiesta"]["tipo"] != "conferma":  # indirizzo e superficie: lasciati vuoti
            e = self.avanti(c, e, None)
        self.assertTrue(any("decidi tu" in m for m in self.messaggi(e)), self.messaggi(e))
        e = self.avanti(c, e, True)
        while e["stato"] not in I.FINITE:
            e = self.avanti(c, e)
        self.assertEqual(e["stato"], I.CONCLUSA, e.get("errore"))
        r = riga()
        self.assertEqual((r["in_costruzione"], r["fine_lavori_prevista"]), (False, None))

    def test_pulizia(self):
        c = self.cliente("opera")
        e = self.avvia(c, macro('carica f "F" tipi "csv"\n'))
        f = self.chiama(c, "post", f"/esecuzioni/{e['id']}/file", 201, data={"file": (io.BytesIO(b"x"), "a.csv")})
        archivio = Path(self.cartella.name) / "archivio"
        percorso = archivio / self.sql(lambda s: s.get(MacroFile, f["file"])).percorso
        self.assertTrue(percorso.is_file())
        self.assertEqual(self.sql(lambda s: pulisci(s, str(archivio))), (0, 0))
        file, esecuzioni = self.sql(lambda s: pulisci(s, str(archivio), datetime.now() + timedelta(days=8)))
        self.assertGreaterEqual(file, 1)
        self.assertEqual((esecuzioni, percorso.exists()), (0, False))
        self.assertGreaterEqual(self.sql(lambda s: pulisci(s, str(archivio), datetime.now() + timedelta(days=91)))[1], 1)
        self.chiama(c, "get", f"/esecuzioni/{e['id']}", 404)


if __name__ == "__main__":
    unittest.main()
