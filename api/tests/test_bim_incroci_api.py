"""BIM: ciò che succede fra i lavori diversi (progettazione/aura_bim_2.md): serie di tavole e approvazione, automazioni e segnalazioni con
storico e avvisi, oggetti personali, eliminazione di un modello, richieste simultanee.
    cd api/tests && python test_bim_incroci_api.py
Su un MySQL di prova, con una sede e due contratti (BIM_TEST_DB=…, come test_bim_api.py): anche le prove con richieste insieme."""

from __future__ import annotations

import asyncio
import hashlib
import io
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import test_bim_api as T
from bim_finto import IFC
from bim_ids_finto import IDS, ServizioConIds
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from test_bim_tavole import pdf

from common.bim import codici as C
from common.bim.modelli_tavole import BimSerie

B, ENTE = T.B, T.ENTE


class Incroci(unittest.TestCase):
    for _n in ("tearDownClass", "_sql", "_client", "_ok", "_no", "_coda", "_carica", "_pronta"):
        locals()[_n] = T.BimApi.__dict__[_n]
    del _n

    @classmethod
    def setUpClass(cls):
        T.BimApi.setUpClass.__func__(cls)
        cls.servizio = ServizioConIds()
        cls.utenti = {u["utente"]: u["id"] for u in cls._client().get(B + "/utenti", base_url=ENTE).get_json()}

    def setUp(self):
        self.c, self.collega = self._client(), self._client("collega")
        # le segnalazioni di una prova non devono arrivare nell'altra
        self._sql("DELETE FROM bim_avvisi")

    def _avvisi(self) -> list[tuple[str, str]]:
        dove = f"FROM bim_avvisi a JOIN users u ON u.id = a.user_id JOIN enti e ON e.id = a.ente_id WHERE e.codice = 'e{T.SUFFISSO}' ORDER BY a.id"
        fuori = list(zip(self._sql(f"SELECT u.username {dove}"), self._sql(f"SELECT a.titolo {dove}"), strict=True))
        self._sql("DELETE FROM bim_avvisi")
        return fuori

    def _fai(self, c, metodo, percorso, stato=200, **k):
        return self._ok(getattr(c, metodo)(B + percorso, base_url=ENTE, **k), stato)

    # --- tavole e approvazioni ----------------------------------------------------------------------------------

    def _serie(self, tavole=1) -> tuple[str, list[dict]]:
        s = self._fai(self.c, "post", "/tavole/serie", 201, json={"titolo": "PE", "sede_id": self.sede["id"]})["id"]
        return s, [self._fai(self.c, "post", f"/tavole/serie/{s}/tavole", 201, json={"titolo": f"T{i}"}) for i in range(tavole)]

    def _approva(self, serie: str) -> None:
        self._fai(self.c, "post", f"/approvazioni/serie/{serie}", json={"azione": "manda", "approva_id": self.utenti["collega"]})
        self._fai(self.collega, "post", f"/approvazioni/serie/{serie}", json={"azione": "approva"})

    def _stampa(self, tavole: list[dict], c=None, scopo="stampa", **altro) -> dict:
        c = c or self.c
        s = self._fai(c, "post", "/tavole/stampe", 201, json={"tavole": [t["id"] for t in tavole], "scopo": scopo, **altro})
        for t in tavole if altro.get("sorgente") != "emessa" else ():
            dati = pdf(Path(self.t.name) / "x.pdf", 420, 297, "0 0 m 100 100 l S").read_bytes()
            self._fai(c, "put", f"/tavole/stampe/{s['id']}/tavole/{t['id']}", data=dati, query_string={
                "da": 0, "totale": len(dati), "sha256": hashlib.sha256(dati).hexdigest(), "foglio_del": t["aggiornato_il"]})  # fmt: skip
        return s

    def _filigrana(self, tavole: list[dict], **altro) -> bool:
        """La stampa unita porta «NON APPROVATA»?"""
        from pypdf import PdfReader

        s = self._stampa(tavole, opzioni={"non_approvata": True, "elenco": False}, **altro)
        self._fai(self.c, "post", f"/tavole/stampe/{s['id']}/componi", 202, json={})
        for _ in range(100):
            if (x := self._fai(self.c, "get", f"/tavole/stampe/{s['id']}"))["stato"] != "in_corso":
                break
            time.sleep(0.1)
        self.assertEqual(x["stato"], "pronta", x["errore"])
        return b"NON APPROVATA" in PdfReader(io.BytesIO(self.c.get(f"{B}/tavole/stampe/{s['id']}/file/0", base_url=ENTE).data)).pages[0].get_contents().get_data()

    def test_serie_approvata(self):
        """Creata, verificata, approvata: etichetta, cartiglio e filigrana; chi cambia un disegno toglie l'approvazione."""
        s, [t] = self._serie()
        stato = lambda: self._fai(self.c, "get", f"/tavole/serie/{s}")["stato"]  # noqa: E731
        self.assertTrue(self._filigrana([t]))
        self._no(self.c.post(f"{B}/approvazioni/serie/{s}", base_url=ENTE, json={"azione": "manda", "approva_id": self.utenti["tecnico"]}), 409, "caricato")
        self._no(self.c.post(f"{B}/approvazioni/serie/{s}", base_url=ENTE, json={"azione": "manda", "approva_id": self.utenti["lettore"]}), 422, "Usa")
        e = self._stampa([t], scopo="emissione", revisione={"descrizione": "Emissione"})
        rev = self._fai(self.c, "post", "/tavole/revisioni", 201, json={"stampa_id": e["id"]})[0]
        self._approva(s)
        self.assertEqual(stato(), "approvata")
        d = self._fai(self.c, "get", f"/tavole/{t['id']}")
        self.assertEqual((d["stato_nome"], d["contorno"]["valori"]["stato"]), ("Approvata", "Approvata"))
        self.assertFalse(self._filigrana([d]))
        self.assertFalse(self._filigrana([d], sorgente="emessa"))  # da quando è stata emessa non è cambiata
        self._fai(self.c, "patch", f"/tavole/{t['id']}", json={"miniatura": None})  # non è una modifica
        self._fai(self.c, "patch", f"/tavole/serie/{s}", json={"note": "solo interne"})
        self.assertEqual(stato(), "approvata")
        self._avvisi()
        n = self._fai(self.c, "patch", f"/tavole/{t['id']}", json={"foglio": {**d["foglio"], "campi": {"disegnatore": "X"}}, "aggiornato_il": d["aggiornato_il"]})
        self.assertEqual((n["stato"], n["contorno"]["valori"]["stato"]), ("in_lavorazione", "In lavorazione"))
        self.assertTrue(self._filigrana([n]))
        self.assertTrue(self._filigrana([n], sorgente="emessa"))
        self.assertEqual([(a, "non è più «Approvata»" in b) for a, b in self._avvisi()], [("collega", True)])
        r = self._fai(self.c, "get", f"/approvazioni/serie/{s}")["registro"][0]
        self.assertEqual((r["azione"], r["da"], r["a"], r["utente"], r["nota"]), ("cambiata", "approvata", "in_lavorazione", "tecnico", f"modificata la tavola {t['numero']}"))
        self.assertEqual(rev["stato_serie"], "in_lavorazione")

    def test_cambi_che_tolgono_l_approvazione(self):
        for cambia in (lambda s, t: self._fai(self.c, "post", f"/tavole/serie/{s}/tavole", 201, json={"titolo": "Nuova"}),
                       lambda s, t: self._fai(self.c, "post", f"/tavole/{t[0]['id']}/duplica", 201, json={}),
                       lambda s, t: self.c.delete(f"{B}/tavole/{t[1]['id']}", base_url=ENTE),
                       lambda s, t: self._fai(self.c, "patch", f"/tavole/{t[0]['id']}", json={"titolo": "Altro"}),
                       lambda s, t: self._fai(self.c, "patch", f"/tavole/serie/{s}", json={"campi": {"approvato_da": "Io"}})):  # fmt: skip
            s, t = self._serie(2)
            self._approva(s)
            cambia(s, t)
            self.assertEqual(self._fai(self.c, "get", f"/tavole/serie/{s}")["stato"], "in_lavorazione")
        # anche durante la verifica: chi ha verificato aveva visto altro
        s, t = self._serie()
        self._fai(self.c, "post", f"/approvazioni/serie/{s}", json={"azione": "manda", "approva_id": self.utenti["collega"], "verifica_id": self.utenti["collega"]})
        self._fai(self.collega, "post", f"/approvazioni/serie/{s}", json={"azione": "verificata"})
        self._fai(self.c, "patch", f"/tavole/{t[0]['id']}", json={"titolo": "Altro"})
        self._no(self.collega.post(f"{B}/approvazioni/serie/{s}", base_url=ENTE, json={"azione": "approva"}), 409)

    def test_stampa_di_un_altro(self):
        _, tavole = self._serie()
        e = self._stampa(tavole, scopo="emissione", revisione={"descrizione": "x"})
        self._no(self.collega.post(B + "/tavole/revisioni", base_url=ENTE, json={"stampa_id": e["id"]}), 403, "altro utente")
        self._no(self.collega.delete(f"{B}/tavole/stampe/{e['id']}", base_url=ENTE), 403, "altro utente")
        self._fai(self.c, "post", "/tavole/revisioni", 201, json={"stampa_id": e["id"]})
        self._no(self.c.post(B + "/tavole/revisioni", base_url=ENTE, json={"stampa_id": e["id"]}), 409, "già chiusa")

    # --- oggetti personali ---------------------------------------------------------------------------------------

    def test_personali(self):
        lente = {"titolo": "Mia lente segreta", "dati": {"formato": 1, "regole": [{"nome": "Regola segreta", "filtri": [], "colore": "#ff0000"}]}}
        mia = self._fai(self.c, "post", "/lenti", 201, json=lente)["id"]
        _, [t] = self._serie()
        foglio = {**t["foglio"], "annotazioni": [{"tipo": "legenda", "id": "l", "x": 10, "y": 10, "larga": 50, "lente": mia}]}
        self._no(self.collega.patch(f"{B}/tavole/{t['id']}", base_url=ENTE, json={"foglio": foglio, "aggiornato_il": t["aggiornato_il"]}), 422, "personale")
        n = self._fai(self.c, "patch", f"/tavole/{t['id']}", json={"foglio": foglio, "aggiornato_il": t["aggiornato_il"]})  # la mia sì: la legenda si vede
        self._fai(self.collega, "patch", f"/tavole/{t['id']}", json={"foglio": {**foglio, "campi": {"a": "b"}}, "aggiornato_il": n["aggiornato_il"]})  # c'era già
        # matrice personale: né nelle automazioni di un altro, né i suoi controlli nell'elenco
        m, _ = self._pronta(self.c, "Personale", b"pers")
        g = self._fai(self.c, "post", "/gruppi", 201, json={"titolo": "G", "modelli": [m]})["id"]
        x = self._fai(self.c, "post", "/matrici", 201, json={"titolo": "Matrice segreta", "coppie": [{"a": g, "b": g}]})["id"]
        self._no(self.collega.post(B + "/automazioni", base_url=ENTE, json={"titolo": "x", "passi": {"matrici": [x]}}), 422, "condivisa")
        self._fai(self.c, "post", f"/matrici/{x}/controlla", 202, json={})
        elenco = lambda c: [v["titolo"] for v in self._fai(c, "get", "/verifiche?matrici=1") if "segreta" in v["titolo"]]  # noqa: E731
        self.assertEqual((len(elenco(self.c)), elenco(self.collega)), (1, []))
        self._coda()

    # --- automazioni, segnalazioni, avvisi ---------------------------------------------------------------------------

    def _automazione(self, modello, **altro) -> tuple[str, str]:
        g = self._fai(self.c, "post", "/gruppi", 201, json={"titolo": "Tutto", "modelli": [modello], "condivisa": True})["id"]
        x = self._fai(self.c, "post", "/matrici", 201, json={"titolo": "Matrice", "condivisa": True, "coppie": [{"a": g, "b": g}]})["id"]
        ids = self._ok(self.c.post(B + "/ids", base_url=ENTE, data={"file": (io.BytesIO(IDS), "r.ids")}), 201)["id"]
        self._fai(self.c, "put", "/codici", json={"config": C.ESEMPIO})
        a = self._fai(self.c, "post", "/automazioni", 201, json={"titolo": "Controlli", "modello_id": modello, "segnalazioni": True, "passi": {
            "matrici": [x], "ids": [ids], "codici": True, "confronto": True}, **altro})["id"]  # fmt: skip
        return a, x

    def test_automazione_segnala_e_avvisa(self):
        """Interferenze, IDS e codici dalla coda; la segnalazione che ne nasce ha storico e avvisi come le altre."""
        m, _ = self._pronta(self.c, "Impianti", b"auto1")
        a, x = self._automazione(m)
        self._fai(self.collega, "put", f"/automazioni/{a}/segui", json={"quando": "problemi"})
        prima = max([s["numero"] for s in self._fai(self.c, "get", "/segnalazioni")] or [0])
        self._ok(self._carica(self.c, m, IFC + b"auto2"), 201)
        for _ in range(4):
            self._coda()
        [e] = self._fai(self.c, "get", f"/automazioni/{a}/esecuzioni")
        self.assertEqual({p["tipo"]: p["stato"] for p in e["passi"]}, {"confronto": "fatto", "matrice": "fatto", "ids": "fatto", "codici": "fatto"}, e)
        self.assertEqual([s["numero"] for s in e["segnalazioni"]], [prima + 1])
        self.assertEqual([chi for chi, _ in self._avvisi()], ["collega"])
        s = self._fai(self.c, "get", f"/segnalazioni/{e['segnalazioni'][0]['id']}")
        self.assertEqual((s["creato_da"], [(p["campo"], p["dopo"]) for p in s["storico"]]), ("automazione «Controlli»", [("creazione", "automazione «Controlli»")]))
        # chi segue l'automazione segue anche le sue segnalazioni: stati di Ricontrolla e della bacheca compresi
        for stato in ("Da verificare", "Chiusa"):
            self._fai(self.c, "patch", f"/segnalazioni/{s['id']}", json={"stato": stato})
        self._fai(self.c, "post", f"/segnalazioni/{s['id']}/commenti", 201, json={"testo": "Guardare"})
        self.assertEqual([(chi, t[:12]) for chi, t in self._avvisi()], [("collega", "Da verificar"), ("collega", "«Chiusa» la "), ("collega", "Commento all")])
        # il BCF non porta l'automazione fuori e non la perde al ritorno
        b = self.c.get(f"{B}/segnalazioni/esporta?id={s['id']}", base_url=ENTE).data
        self._ok(self.c.post(B + "/segnalazioni/importa", base_url=ENTE, data={"file": (io.BytesIO(b), "a.bcfzip")}))
        self._fai(self.c, "patch", f"/segnalazioni/{s['id']}", json={"stato": "Aperta"})
        self.assertEqual([chi for chi, _ in self._avvisi()], ["collega"])
        # riconvertire non ripete i controlli
        v = self._fai(self.c, "get", f"/modelli/{m}")["ultima_versione"]["id"]
        self._fai(self.c, "post", f"/versioni/{v}/riconverti")
        self._coda()
        self.assertEqual(len(self._fai(self.c, "get", f"/automazioni/{a}/esecuzioni")), 1)
        self._ricontrolla_e_elimina(m, a, x, s["id"], v)

    def _ricontrolla_e_elimina(self, m, a, x, s, v):
        r = self._fai(self.c, "post", f"/segnalazioni/{s}/ricontrolla", 202)
        self._coda()
        self.assertEqual(self._fai(self.c, "get", f"/ricontrolli/{r['id']}")["stato"], "pronto")
        self._fai(self.c, "post", "/segnalazioni", 201, json={"titolo": "Sulla versione", "versioni": [v]})
        # il modello si elimina con un controllo in coda: niente resta appeso e ogni pagina si apre
        self._fai(self.c, "post", f"/matrici/{x}/controlla", 202, json={})
        self._fai(self.c, "post", f"/automazioni/{a}/esegui", 202, json={})
        self.assertEqual(self.c.delete(f"{B}/modelli/{m}", base_url=ENTE).status_code, 204)
        for _ in range(4):
            self._coda()
        self.assertEqual({e["stato"] for e in self._fai(self.c, "get", f"/automazioni/{a}/esecuzioni")}, {"finita", "errore"})
        self.assertEqual(self._sql("SELECT COUNT(*) FROM bim_verifiche WHERE stato IN ('in_coda', 'in_corso')"), [0])
        self.assertIn("eliminato", self._fai(self.c, "get", f"/matrici/{x}")["coppie"][0]["controllo"]["errore"] or "")
        self.assertIn("nessun modello", self._fai(self.c, "post", f"/matrici/{x}/controlla", 202, json={})["saltate"][0]["motivo"])
        self.assertEqual(self._no(self.c.post(f"{B}/automazioni/{a}/esegui", base_url=ENTE, json={}), 409, "Nessun modello"), None)
        for p in (f"/automazioni/{a}", "/automazioni", f"/segnalazioni/{s}", "/gruppi", "/matrici", "/esecuzioni", "/cronologia", "/approvazioni", "/verifiche"):
            self._fai(self.c, "get", p)
        # l'automazione rimasta si può ancora rinominare e spegnere
        self.assertFalse(self._fai(self.c, "patch", f"/automazioni/{a}", json={"titolo": "Vecchia", "attiva": False})["attiva"])

    def test_sede_eliminata(self):
        """La serie e il rilievo di una sede che i dati non mostrano più restano leggibili."""

        async def sposta():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                await db.execute(update(BimSerie).where(BimSerie.id == s).values(sede_id=999_999))
                await db.commit()
            await motore.dispose()

        s, [t] = self._serie()
        asyncio.run(sposta())
        self.assertIsNone(self._fai(self.c, "get", f"/tavole/serie/{s}")["sede"])
        self.assertEqual(self._fai(self.c, "get", f"/tavole/{t['id']}")["contorno"]["valori"]["sede"], "")
        self._fai(self.c, "get", f"/approvazioni/serie/{s}")

    # --- richieste insieme (SQLite non ha blocchi di riga) -----------------------------------------------------------------

    def _insieme(self, n, fai) -> list[int]:
        """[fai](client, i) in [n] richieste contemporanee: i codici di stato."""
        client = [self._client() for _ in range(n)]
        with ThreadPoolExecutor(n) as p:
            return sorted(r.status_code for r in p.map(lambda i: fai(client[i], i), range(n)))

    @unittest.skipUnless(T.URL_ESTERNO, "serve MySQL (BIM_TEST_DB)")
    def test_insieme(self):
        n = 8
        ids = self._ok(self.c.post(B + "/ids", base_url=ENTE, data={"file": (io.BytesIO(IDS), "r.ids")}), 201)["id"]
        r = self._insieme(n, lambda c, i: c.post(f"{B}/ids/{ids}/versioni", base_url=ENTE, data={"file": (io.BytesIO(IDS + b"<!-- %d -->" % i), "r.ids")}))
        self.assertEqual(r, [201] * n)
        self.assertEqual([v["numero"] for v in self._fai(self.c, "get", f"/ids/{ids}")["elenco_versioni"]], list(range(n + 1, 0, -1)))
        r = self._insieme(n, lambda c, i: c.post(B + "/segnalazioni", base_url=ENTE, json={"titolo": f"Insieme {i}"}))
        self.assertEqual(r, [201] * n)
        numeri = [s["numero"] for s in self._fai(self.c, "get", "/segnalazioni")]
        self.assertEqual(len(numeri), len(set(numeri)))
        s, [t] = self._serie()
        r = self._insieme(n, lambda c, i: c.post(f"{B}/tavole/serie/{s}/tavole", base_url=ENTE, json={"titolo": f"I{i}", "numero": f"N-{i}"}))
        self.assertEqual(r, [201] * n)
        self.assertEqual(sorted(x["ordine"] for x in self._fai(self.c, "get", f"/tavole/serie/{s}/tavole")), list(range(1, n + 2)))
        # lo stesso esito segnalato più volte insieme: una segnalazione sola
        _, v = self._pronta(self.c, "Esiti insieme", b"insieme")
        k = self._fai(self.c, "post", "/verifiche", 201, json={"tipo": "dati", "titolo": "D", "versioni": [v], "riepilogo": {}, "esiti": [{"chiave": "k", "guid": "g"}]})["id"]
        r = self._insieme(n, lambda c, i: c.post(f"{B}/verifiche/{k}/segnalazioni", base_url=ENTE, json={"chiavi": ["k"]}))
        self.assertEqual(r, [201] * n)
        self.assertEqual(sum(x["titolo"] == "DATI: g" for x in self._fai(self.c, "get", "/segnalazioni")), 1)
        r = self._insieme(n, lambda c, i: c.put(f"{B}/verifiche/{k}/esiti/k", base_url=ENTE, json={"stato": "accettato"}))
        self.assertEqual(r, [200] * n)
        # il primo passaggio di una serie: uno passa, gli altri sanno perché no
        for _ in range(3):
            s, _t = self._serie()
            r = self._insieme(n, lambda c, i, s=s: c.post(f"{B}/approvazioni/serie/{s}", base_url=ENTE, json={"azione": "condividi"}))
            self.assertEqual(r, [200] + [409] * (n - 1))
        # la stessa emissione chiusa due volte: una revisione sola, e il suo PDF c'è
        e = self._stampa([t], scopo="emissione", revisione={"descrizione": "x"})
        r = self._insieme(4, lambda c, i: c.post(B + "/tavole/revisioni", base_url=ENTE, json={"stampa_id": e["id"]}))
        self.assertEqual(r, [201] + [409] * 3)
        [rev] = self._fai(self.c, "get", f"/tavole/{t['id']}/revisioni")
        self.assertTrue(self.c.get(f"{B}/tavole/revisioni/{rev['id']}/pdf", base_url=ENTE).data.startswith(b"%PDF"))
        self.assertEqual(len(list((self.radice / "BIM" / "_tavole" / "revisioni" / t["id"]).iterdir())), 1)
        # due emissioni diverse della stessa tavola, con indici scelti a mano: l'ordine non si ripete
        t = self._fai(self.c, "get", f"/tavole/{t['id']}")
        due = [self._stampa([t], scopo="emissione", revisione={"descrizione": "x", "indice": i})["id"] for i in ("X1", "X2")]
        self.assertEqual(self._insieme(2, lambda c, i: c.post(B + "/tavole/revisioni", base_url=ENTE, json={"stampa_id": due[i]})), [201, 201])
        self.assertEqual([x["ordine"] for x in self._fai(self.c, "get", f"/tavole/{t['id']}/revisioni")], [3, 2, 1])

    @unittest.skipUnless(T.URL_ESTERNO, "serve MySQL (BIM_TEST_DB)")
    def test_due_worker(self):
        """Due worker sulla stessa coda: ogni verifica una volta sola e una sola esecuzione dell'automazione, senza numeri doppi."""
        m, _ = self._pronta(self.c, "Due", b"due1")
        a, _x = self._automazione(m)
        self._ok(self._carica(self.c, m, IFC + b"due2"), 201)
        self.servizio.richieste.clear()

        async def gira():
            from sqlalchemy.ext.asyncio import async_sessionmaker

            motori = [create_async_engine(self.url) for _ in range(2)]
            lavori = [T.W.LavoriBim(async_sessionmaker(m_, expire_on_commit=False), self.settings, self.servizio.cliente()) for m_ in motori]
            for i, w in enumerate(lavori):
                w.nome, w._ripreso = f"w{i}:1", True

            async def uno(w):
                for _ in range(6):
                    await w.giro()
                    await w.attendi()

            await asyncio.gather(*map(uno, lavori))
            for m_ in motori:
                await m_.dispose()

        asyncio.run(gira())
        [e] = self._fai(self.c, "get", f"/automazioni/{a}/esecuzioni")
        self.assertEqual((e["stato"], len(e["segnalazioni"])), ("finita", 1))
        fatte = [r for r, _ in self.servizio.richieste]
        self.assertEqual({r: fatte.count(r) for r in set(fatte)}, {r: 1 for r in set(fatte)})


if __name__ == "__main__":
    unittest.main(verbosity=2)
