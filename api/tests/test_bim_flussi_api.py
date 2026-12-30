"""BIM, flussi via HTTP: note e cronologia, confronto con la precedente, storia di un elemento, assegnatario, storico, documenti e
avvisi delle segnalazioni, revisione e approvazione, permessi e isolamento fra enti. Stesso ambiente di test_bim_api.py.
    cd api/tests && python test_bim_flussi_api.py
Su un MySQL di prova con le migrazioni eseguite, una sede e due contratti: BIM_TEST_DB=mysql+aiomysql://... python test_bim_flussi_api.py
"""

from __future__ import annotations

import io
import unittest
from datetime import date, timedelta

import test_bim_api as T
from bim_finto import IFC, MURO, PORTA, SOLAIO, indice

B, ENTE, ALTRO = T.B, T.ENTE, T.ALTRO


class Flussi(unittest.TestCase):
    # l'ambiente di BimApi, senza ripeterne le prove
    for _n in ("setUpClass", "tearDownClass", "_sql", "_client", "_ok", "_no", "_coda", "_carica", "_pronta"):
        locals()[_n] = T.BimApi.__dict__[_n]
    del _n

    def _get(self, c, percorso, stato=200, base=ENTE):
        return self._ok(c.get(B + percorso, base_url=base), stato)

    def _utenti(self, c, q="", per="segnalazioni") -> dict[str, str]:
        return {u["utente"]: u["id"] for u in self._get(c, f"/utenti?q={q}&per={per}")}

    def _avvisi(self) -> list[str]:
        """«a chi: tipo» degli avvisi in coda, che poi si tolgono."""
        fuori = self._sql("SELECT u.username || ': ' || a.tipo FROM bim_avvisi a JOIN users u ON u.id = a.user_id ORDER BY a.id" if not T.URL_ESTERNO else
                          "SELECT CONCAT(u.username, ': ', a.tipo) FROM bim_avvisi a JOIN users u ON u.id = a.user_id ORDER BY a.id")  # fmt: skip
        self._sql("DELETE FROM bim_avvisi")
        return fuori

    def _versione(self, c, modello, coda: bytes, nota=None, elementi=None) -> str:
        r = self._ok(c.post(B + "/caricamenti", base_url=ENTE, json={"nome": "a.ifc", "dimensione": len(IFC + coda)}), 201)
        self._ok(c.put(f"{B}/caricamenti/{r['id']}/0", base_url=ENTE, data=IFC + coda))
        v = self._ok(c.post(f"{B}/modelli/{modello}/versioni", base_url=ENTE, json={"caricamento_id": r["id"], "nota": nota}), 201)
        with T.mock.patch("bim_finto.indice", lambda: {**indice(), "elementi": indice()["elementi"] if elementi is None else elementi}):
            self._coda()
        return v["id"]

    def test_cronologia_e_storia(self):
        c, let, altro = self._client(), self._client("lettore"), self._client(base=ALTRO)
        m = self._ok(c.post(B + "/modelli", base_url=ENTE, json={"titolo": "Storia", "sede_id": self.sede["id"]}), 201)["id"]
        muro, porta, solaio = indice()["elementi"]
        v1 = self._versione(c, m, b"1", "  Prima consegna ", [muro, porta])
        v2 = self._versione(c, m, b"2", None, [{**muro, "nome": "Muro nuovo", "id": 77}, solaio])
        v3 = self._versione(c, m, b"3", "", [{**muro, "nome": "Muro nuovo"}])
        d = self._get(c, f"/cronologia?modello_id={m}")
        self.assertEqual([(r["numero"], r["nota"], (r["precedente"] or {}).get("numero"), r["confronto"], r["approvazione"]) for r in d["righe"]],
                         [(3, None, 2, None, "in_lavorazione"), (2, None, 1, None, "in_lavorazione"), (1, "Prima consegna", None, None, "in_lavorazione")])
        self.assertEqual((d["righe"][2]["nota_da"], d["persone"], d["modelli"][0]["titolo"]), ("tecnico", [{"utente": "tecnico", "nome": "tecnico"}], "Storia"))
        # il confronto: in coda, poi con i conteggi del servizio; chiederlo di nuovo non ne fa un altro
        self._no(c.post(B + "/cronologia/confronti", base_url=ENTE, json={"versione_id": v1}), 409, "precedente")
        q = self._ok(c.post(B + "/cronologia/confronti", base_url=ENTE, json={"versione_id": v2}), 201)
        self.assertEqual((q["stato"], q["aggiunti"]), ("in_coda", None))
        self.assertEqual(self._ok(c.post(B + "/cronologia/confronti", base_url=ENTE, json={"versione_id": v2}))["id"], q["id"])
        self._coda()
        r = next(x for x in self._get(let, f"/cronologia?sede_id={self.sede['id']}")["righe"] if x["id"] == v2)["confronto"]
        self.assertEqual((r["stato"], r["aggiunti"], r["modificati"], r["tolti"]), ("pronto", 1, 1, 1))
        d = self._get(let, f"/cronologia/confronti/{q['id']}?tipo=modificato")
        self.assertEqual((d["totale"], d["elementi"][0]["guid"], d["elementi"][0]["campi"][0]["campo"], d["versioni"]), (1, SOLAIO, "nome", [v1, v2]))
        self.assertEqual(self._get(let, f"/cronologia/confronti/{q['id']}?per_pagina=2&pagina=2")["elementi"][0]["tipo"], "modificato")
        # filtri
        domani = date.today() + timedelta(days=1)
        for filtro, n in (("persona=tecnico", 3), ("persona=collega", 0), (f"dal={domani}", 0), (f"dal={date.today()}&al={date.today()}", 3), ("al=2020-01-01", 0)):
            self.assertEqual(self._get(c, f"/cronologia?modello_id={m}&{filtro}")["totale"], n, filtro)
        self._no(c.get(B + "/cronologia?dal=ieri", base_url=ENTE), 422)
        # nota modificabile dopo, da chi ha «Usa»
        self._no(let.patch(f"{B}/versioni/{v2}/nota", base_url=ENTE, json={"nota": "x"}), 403)
        self.assertEqual(self._ok(self._client("collega").patch(f"{B}/versioni/{v2}/nota", base_url=ENTE, json={"nota": "Tolta la porta"}))["nota_da"], "collega")
        self.assertIsNone(self._ok(c.patch(f"{B}/versioni/{v3}/nota", base_url=ENTE, json={"nota": " "}))["nota"])
        # storia
        def esiti(guid, chi=let, q=f"versione={v3}"):
            return [(r["versione"]["numero"], r["esito"]) for r in self._get(chi, f"/elementi/{guid}/storia?{q}")["righe"]]

        self.assertEqual(esiti(MURO), [(3, "invariato"), (2, "modificato"), (1, "presente")])
        self.assertEqual(esiti(PORTA, q=f"modello_id={m}"), [(3, "assente"), (2, "tolto"), (1, "presente")])
        self.assertEqual(esiti(SOLAIO), [(3, "tolto"), (2, "aggiunto"), (1, "assente")])
        s = self._get(let, f"/elementi/{MURO}/storia?versione={v1}")
        self.assertEqual((s["righe"][1]["campi"], s["righe"][2]["versione"]["nota"]), ([{"campo": "nome", "prima": "Muro 1", "dopo": "Muro nuovo"}], "Prima consegna"))
        self.assertFalse(self._get(let, f"/elementi/{'z' * 22}/storia?versione={v1}")["trovato"])
        self._no(let.get(f"{B}/elementi/xx/storia?versione={v1}", base_url=ENTE), 422)
        with T.mock.patch("routers.bim.MAX_VERSIONI", 2):
            s = self._get(let, f"/elementi/{MURO}/storia?versione={v1}")
            self.assertEqual((len(s["righe"]), s["altre_prima_di"]), (2, 2))
            self.assertEqual(esiti(MURO, q=f"versione={v1}&prima_di=2"), [(1, "presente")])
        (self.radice / "BIM" / self.sede["codice"] / m / "v02" / "indice.json.gz").unlink()
        self.assertEqual(esiti(MURO), [(3, "modificato"), (2, "non_letta"), (1, "presente")])  # la 3 si confronta con la 1
        for x in (f"/elementi/{MURO}/storia?versione={v1}", f"/cronologia/confronti/{q['id']}"):
            self.assertEqual(altro.get(B + x, base_url=ALTRO).status_code, 404, x)
        self.assertEqual(self._get(altro, "/cronologia", base=ALTRO)["righe"], [])

    def test_segnalazioni(self):
        c, collega, let = self._client(), self._client("collega"), self._client("lettore")
        self._no(let.get(B + "/utenti", base_url=ENTE), 403)
        ids = self._utenti(c)
        self.assertLessEqual({"tecnico", "collega", "lettore"}, set(ids))
        self.assertEqual(set(self._utenti(c, "colle")), {"collega"})
        self.assertNotIn("lettore", self._utenti(c, per="versione"))  # con «Mostra» non approva
        estraneo = self._sql(f"SELECT u.id FROM users u JOIN enti e ON e.id = u.ente_id WHERE e.codice = 'a{T.SUFFISSO}' AND u.username = 'tecnico'")[0]
        self._no(c.post(B + "/segnalazioni", base_url=ENTE, json={"titolo": "S", "assegnato_id": estraneo}), 422, "utente")
        self._avvisi()
        serie = self._ok(c.post(B + "/tavole/serie", base_url=ENTE, json={"titolo": "Serie", "sede_id": self.sede["id"]}), 201)["id"]
        t = self._ok(c.post(f"{B}/tavole/serie/{serie}/tavole", base_url=ENTE, json={"titolo": "Pianta"}), 201)["id"]
        tavola = {"tavola_id": t, "x": 12.5, "y": 30}
        self._no(c.post(B + "/segnalazioni", base_url=ENTE, json={"titolo": "S", "tavola": {**tavola, "tavola_id": "t-1"}}), 422, "tavola")
        s = self._ok(c.post(B + "/segnalazioni", base_url=ENTE, json={"titolo": "S", "assegnato_id": ids["collega"], "sede_id": self.sede["id"], "tavola": tavola}), 201)
        self.assertEqual((s["assegnato_a"], s["assegnato_id"], s["tavola"], s["sede"]["codice"], s["storico"], s["documenti"]),
                         ("collega", ids["collega"], tavola, self.sede["codice"], [], []))  # fmt: skip
        p = f"{B}/segnalazioni/{s['id']}"
        self.assertEqual(self._avvisi(), ["collega: assegnazione"])
        self._no(c.post(B + "/segnalazioni", base_url=ENTE, json={"titolo": "S", "tavola": {"tavola_id": "t"}}), 422)
        self.assertEqual([x["id"] for x in self._get(c, f"/segnalazioni?tavola_id={t}")], [s["id"]])
        self.assertEqual(self._get(c, "/segnalazioni?tavola_id=altra"), [])
        # stato: avvisa chi l'ha creata, non chi l'ha cambiata; «Da verificare» ha il suo avviso
        self._ok(collega.patch(p, base_url=ENTE, json={"stato": "Da verificare"}))
        self.assertEqual(self._avvisi(), ["tecnico: da_verificare"])
        self._ok(collega.post(p + "/commenti", base_url=ENTE, json={"testo": "Fatto"}), 201)
        self.assertEqual(self._avvisi(), ["tecnico: commento"])
        self._ok(c.patch(p, base_url=ENTE, json={"stato": "Risolta", "titolo": "S", "descrizione": "D"}))
        self.assertEqual(self._avvisi(), ["collega: stato"])
        self._ok(c.patch(p, base_url=ENTE, json={"titolo": "S"}))  # niente di cambiato
        self.assertEqual(self._avvisi(), [])
        d = self._get(let, f"/segnalazioni/{s['id']}")
        self.assertEqual({(x["campo"], x["prima"], x["dopo"], x["utente"]) for x in d["storico"]},
                         {("stato", "Aperta", "Da verificare", "collega"), ("stato", "Da verificare", "Risolta", "tecnico"), ("descrizione", None, "D", "tecnico")})
        # chi li spegne non ne riceve
        self.assertEqual(self._get(let, "/avvisi/preferenze")["attivi"], True)
        self._ok(collega.put(B + "/avvisi/preferenze", base_url=ENTE, json={"attivi": False}))
        self._ok(c.patch(p, base_url=ENTE, json={"stato": "Aperta"}))
        self.assertEqual(self._avvisi(), [])
        self._ok(collega.put(B + "/avvisi/preferenze", base_url=ENTE, json={"attivi": True}))
        # BCF: andata e ritorno di stato e nome; un nome cambiato fuori non è più l'utente di AURA
        self._ok(c.patch(p, base_url=ENTE, json={"stato": "Da verificare"}))
        b = c.get(f"{B}/segnalazioni/esporta?id={s['id']}&versione=3.0", base_url=ENTE).data
        importa = lambda x: self._ok(c.post(B + "/segnalazioni/importa", base_url=ENTE, data={"file": (io.BytesIO(x), "a.bcfzip")}))  # noqa: E731
        self.assertEqual(importa(b)["invariate"], 1)
        self.assertEqual(self._get(c, f"/segnalazioni/{s['id']}")["assegnato_id"], ids["collega"])
        self._sql(f"UPDATE bim_segnalazioni SET aggiornato_il='2020-01-01 00:00:00', creato_il='2020-01-01 00:00:00', assegnato_a='Ditta esterna' WHERE id='{s['id']}'")
        self.assertEqual(importa(b)["aggiornate"], 1)
        d = self._get(c, f"/segnalazioni/{s['id']}")
        self.assertEqual((d["assegnato_a"], d["assegnato_id"], d["stato"], d["tavola"]), ("collega", None, "Da verificare", tavola))
        self.assertEqual((d["storico"][0]["campo"], d["storico"][0]["prima"]), ("assegnato_a", "Ditta esterna"))
        # nome esterno a testo libero
        d = self._ok(c.patch(p, base_url=ENTE, json={"assegnato_id": None, "assegnato_a": "Impresa Rossi", "tavola": None}))
        self.assertEqual((d["assegnato_a"], d["assegnato_id"], d["tavola"]), ("Impresa Rossi", None, None))

    def test_commento_per_email(self):
        """Solo l'autore, con l'anteprima; un'e-mail per destinatario e la traccia nello storico (30/12/2026)."""
        c, collega, let = self._client(), self._client("collega"), self._client("lettore")
        ids = self._utenti(c)
        self._sql("DELETE FROM notifiche_email")
        s = self._ok(c.post(B + "/segnalazioni", base_url=ENTE, json={"titolo": "Quota", "assegnato_id": ids["collega"], "scadenza": "2030-01-31"}), 201)
        k = self._ok(c.post(f"{B}/segnalazioni/{s['id']}/commenti", base_url=ENTE, json={"testo": "Sollecito: risolvere"}), 201)
        p = f"{B}/segnalazioni/{s['id']}/commenti/{k['id']}/email"
        self.assertEqual([x["mio"] for x in self._get(collega, f"/segnalazioni/{s['id']}")["commenti"] + [k]], [False, True])
        self._no(collega.post(p, base_url=ENTE, json={"conferma": True}), 403, "Solo chi")
        self._no(let.post(p, base_url=ENTE, json={}), 403)
        self._no(c.post(p.replace(k["id"], "x"), base_url=ENTE, json={}), 404)
        self._no(c.post(p, base_url=ENTE, json={"destinatari": ["x"]}), 422, "utente attivo")
        prima = self._sql(f"SELECT id FROM enti WHERE codice = 'e{T.SUFFISSO}'")
        self._sql(f"UPDATE enti SET smtp_json = NULL WHERE id = '{prima[0]}'")
        self._sql("UPDATE users SET email = NULL WHERE username = 'lettore'")
        self._sql("UPDATE users SET email = 'collega@example.it' WHERE username = 'collega'")
        a = self._ok(c.post(p, base_url=ENTE, json={}))
        self.assertEqual(([x["nome"] for x in a["destinatari"]], a["posta"], a["inviata"]), (["collega"], False, False))
        for pezzo in ("Sollecito: risolvere", "31/01/2030", "tecnico ti scrive", "/bim"):
            self.assertIn(pezzo, a["testo"])
        self.assertIn(s["id"], a["testo"])
        self._no(c.post(p, base_url=ENTE, json={"conferma": True}), 409, "posta in uscita")
        self._sql(f"""UPDATE enti SET smtp_json = '{{"host": "smtp.example.it", "porta": 587, "mittente": "aura@example.it"}}' WHERE id = '{prima[0]}'""")
        try:
            self._no(c.post(p, base_url=ENTE, json={"destinatari": [], "conferma": True}), 422, "almeno un")
            self._no(c.post(p, base_url=ENTE, json={"destinatari": [ids["lettore"]], "conferma": True}), 422, "lettore")
            self.assertEqual(self._sql("SELECT COUNT(*) FROM notifiche_email WHERE origine = 'bim_commento'"), [0])
            self.assertTrue(self._ok(c.post(p, base_url=ENTE, json={"conferma": True}))["inviata"])
            self.assertEqual(self._sql("SELECT destinatario FROM notifiche_email WHERE origine = 'bim_commento'"), ["collega@example.it"])
            x = self._get(let, f"/segnalazioni/{s['id']}")["storico"][0]
            self.assertEqual((x["campo"], x["dopo"], x["utente"]), ("email", "collega", "tecnico"))
        finally:
            self._sql(f"UPDATE enti SET smtp_json = NULL WHERE id = '{prima[0]}'")
            self._sql("DELETE FROM notifiche_email")

    def test_documenti(self):
        c, let, altro = self._client(), self._client("lettore"), self._client(base=ALTRO)
        contratto = self._sql("SELECT id FROM contratti WHERE valido_al IS NULL AND codice = '25L07'")[0]
        s = self._ok(c.post(B + "/segnalazioni", base_url=ENTE, json={"titolo": "Doc", "contratto_id": contratto}), 201)
        p = f"{B}/segnalazioni/{s['id']}/documenti"
        cartella = self.radice / "25" / "L" / "25L07_DV_CaldaiaRiccione" / "docs"
        cartella.mkdir(parents=True, exist_ok=True)
        (cartella / "relazione.pdf").write_bytes(b"%PDF-1.4 prova")
        (cartella / "segreto.key").write_bytes(b"x")
        d = self._get(c, f"/segnalazioni/{s['id']}/archivio?cartella=25/L/25L07_DV_CaldaiaRiccione/docs")
        self.assertEqual([f["nome"] for f in d["file"]], ["relazione.pdf"])
        self.assertEqual((d["inizio"]["percorso"], d["cartella"]), ("25/L/25L07_DV_CaldaiaRiccione", "25/L/25L07_DV_CaldaiaRiccione/docs"))
        archivio = f"/segnalazioni/{s['id']}/archivio"
        self.assertEqual([x["percorso"] for x in self._get(c, archivio)["cartelle"]], ["25/L/25L07_DV_CaldaiaRiccione"])
        self.assertEqual(let.get(B + archivio, base_url=ENTE).status_code, 403)
        self.assertEqual(altro.get(B + archivio, base_url=ALTRO).status_code, 404)
        # il resto dell'archivio no: né sfogliando né scrivendo il percorso, nemmeno con un nome che comincia uguale o un link
        fuori = self.radice / "25" / "L" / "25L07_DV_CaldaiaRiccione2"
        fuori.mkdir(parents=True, exist_ok=True)
        (fuori / "x.pdf").write_bytes(b"%PDF-1.4")
        if not (cartella / "fuori").exists():
            (cartella / "fuori").symlink_to(fuori)
        for x in ("25", "25/L", "25/L/25L07_DV_CaldaiaRiccione2", "25/L/25L07_DV_CaldaiaRiccione/docs/fuori"):
            self._no(c.get(f"{B}{archivio}?cartella={x}", base_url=ENTE), 403, "sede o del contratto")
        for x in ("25/L/25L07_DV_CaldaiaRiccione2/x.pdf", "25/L/25L07_DV_CaldaiaRiccione/docs/fuori/x.pdf"):
            self._no(c.post(p, base_url=ENTE, json={"percorso": x}), 403, "sede o del contratto")
        # senza contratto: niente, finché un modello BIM della stessa sede non ne ha uno
        s2 = self._ok(c.post(B + "/segnalazioni", base_url=ENTE, json={"titolo": "Sede", "sede_id": self.sede["id"]}), 201)["id"]
        self.assertNotIn("25/L/25L07_DV_CaldaiaRiccione", [x["percorso"] for x in self._get(c, f"/segnalazioni/{s2}/archivio")["cartelle"]])
        self._ok(c.post(B + "/modelli", base_url=ENTE, json={"titolo": "Con contratto", "sede_id": self.sede["id"], "contratto_id": contratto}), 201)
        self.assertIn("25/L/25L07_DV_CaldaiaRiccione", [x["percorso"] for x in self._get(c, f"/segnalazioni/{s2}/archivio")["cartelle"]])
        for cattivo, stato in (("../../etc/passwd", 422), ("25/L/25L07_DV_CaldaiaRiccione/docs/segreto.key", 404), ("25/L/25L07_DV_CaldaiaRiccione/docs/manca.pdf", 404), ("/etc/passwd", 422)):
            self._no(c.post(p, base_url=ENTE, json={"percorso": cattivo}), stato)
        a = self._ok(c.post(p, base_url=ENTE, json={"percorso": "25/L/25L07_DV_CaldaiaRiccione/docs/relazione.pdf"}), 201)
        self._no(c.post(p, base_url=ENTE, json={"percorso": "25/L/25L07_DV_CaldaiaRiccione/docs/relazione.pdf"}), 409, "già")
        f = self._ok(c.post(p, base_url=ENTE, data={"file": (io.BytesIO(b"\xff\xd8foto"), "x/foto.JPG")}), 201)
        self.assertEqual((a["origine"], a["percorso"], f["origine"], f["nome"], f["percorso"]), ("archivio", "25/L/25L07_DV_CaldaiaRiccione/docs/relazione.pdf", "allegato", "foto.JPG", None))
        self._no(c.post(p, base_url=ENTE, data={"file": (io.BytesIO(b"MZ"), "a.exe")}), 415)
        self._no(let.post(p, base_url=ENTE, json={"percorso": "25/L/25L07_DV_CaldaiaRiccione/docs/relazione.pdf"}), 403)
        with let.get(f"{p}/{a['id']}", base_url=ENTE) as r:
            self.assertEqual((r.status_code, r.data, r.headers["X-Content-Type-Options"]), (200, b"%PDF-1.4 prova", "nosniff"))
        with let.get(f"{p}/{f['id']}", base_url=ENTE) as r:
            self.assertEqual((r.data, r.mimetype), (b"\xff\xd8foto", "image/jpeg"))
        self.assertEqual(altro.get(f"{p}/{a['id']}", base_url=ALTRO).status_code, 404)
        self.assertEqual(c.delete(f"{p}/{a['id']}", base_url=ENTE).status_code, 204)
        self.assertTrue((cartella / "relazione.pdf").is_file())  # il file dell'archivio non si tocca
        self._no(c.get(f"{p}/{a['id']}", base_url=ENTE), 404)
        d = self._get(c, f"/segnalazioni/{s['id']}")
        self.assertEqual(([x["nome"] for x in d["documenti"]], [(x["campo"], x["prima"], x["dopo"]) for x in d["storico"]]),
                         (["foto.JPG"], [("documento", "relazione.pdf", None), ("documento", None, "foto.JPG"), ("documento", None, "relazione.pdf")]))  # fmt: skip

    def test_approvazione(self):
        c, collega, let, altro = self._client(), self._client("collega"), self._client("lettore"), self._client(base=ALTRO)
        m, v1 = self._pronta(c, "Da approvare", b"a")
        ids = self._utenti(c)
        self._avvisi()

        def passa(chi, v, azione, stato=200, parola="", **k):
            r = chi.post(f"{B}/approvazioni/versione/{v}", base_url=ENTE, json={"azione": azione, **k})
            return self._ok(r) if stato == 200 else self._no(r, stato, parola)

        d = self._get(let, f"/approvazioni/versione/{v1}")
        self.assertEqual((d["stato"], d["registro"], d["azioni"], d["chi_carica_approva"]), ("in_lavorazione", [], [], False))
        self.assertEqual(set(self._get(c, f"/approvazioni/versione/{v1}")["azioni"]), {"condividi", "manda"})
        passa(let, v1, "condividi", 403)
        passa(c, v1, "boh", 422)
        passa(c, v1, "approva", 409, "In lavorazione")
        passa(c, v1, "condividi")
        passa(c, v1, "manda", 409, "Scegliere chi approva")
        passa(c, v1, "manda", 409, "Chi ha caricato", approva_id=ids["tecnico"])
        passa(c, v1, "manda", 409, "Chi ha caricato", approva_id=ids["collega"], verifica_id=ids["tecnico"])
        passa(c, v1, "manda", 422, "Usa", approva_id=ids["lettore"])
        self.assertEqual(self._avvisi(), [])
        passa(c, v1, "manda", approva_id=ids["collega"], verifica_id=ids["collega"], nota="Pronta")
        self.assertEqual(self._avvisi(), ["collega: approvazione"])
        passa(c, v1, "respingi", 409)
        passa(collega, v1, "approva", 409, "Prima serve")
        self.assertTrue(self._get(collega, f"/approvazioni?sede_id={self.sede['id']}")[0]["tocca_a_me"])
        passa(collega, v1, "respingi", 409, "motivo")
        passa(collega, v1, "respingi", nota="Mancano gli impianti")
        self.assertEqual(self._avvisi(), ["tecnico: approvazione"])
        passa(c, v1, "manda", approva_id=ids["collega"], verifica_id=ids["collega"])
        self.assertIsNone(self._get(c, f"/approvazioni/versione/{v1}")["verificata_il"])
        passa(collega, v1, "verificata")
        passa(collega, v1, "verificata", 409, "già")
        d = passa(collega, v1, "approva")
        self.assertEqual([(x["azione"], x["da"], x["a"], x["utente"], x["nota"]) for x in d["registro"]][:3],
                         [("approva", "in_verifica", "approvata", "collega", None), ("verificata", "in_verifica", "in_verifica", "collega", None),
                          ("manda", "respinta", "in_verifica", "tecnico", None)])  # fmt: skip
        self.assertEqual((len(d["registro"]), d["registro"][3]["nota"], d["registro"][4]["persone"]),
                         (6, "Mancano gli impianti", "Verifica: collega; Approva: collega"))  # fmt: skip
        # una versione successiva approvata supera la prima; dopo, la prima non si tocca più
        v2, v3 = self._versione(c, m, b"v2"), self._versione(c, m, b"v3")
        for v in (v2, v3):
            passa(c, v, "manda", approva_id=ids["collega"])
        passa(collega, v3, "approva")
        passa(collega, v2, "approva", 409, "successiva")
        self.assertEqual({v["numero"]: v["approvazione"] for v in self._get(c, f"/modelli/{m}")["versioni"]}, {1: "superata", 2: "in_verifica", 3: "approvata"})
        d = self._get(c, f"/approvazioni/versione/{v1}")
        self.assertEqual((d["azioni"], d["registro"][0]["azione"], d["registro"][0]["a"]), ([], "supera", "superata"))
        # riaprire: chi l'ha approvata, con il motivo
        passa(c, v3, "riapri", 409, "motivo")
        passa(c, v3, "riapri", 409, "approvata o un amministratore", nota="x")
        self.assertEqual(passa(collega, v3, "riapri", nota="Errore")["stato"], "in_lavorazione")
        # la regola la cambia solo un amministratore
        self._no(c.put(B + "/approvazioni/regola", base_url=ENTE, json={"chi_carica_approva": True}), 403, "amministratore")
        with T.mock.patch("routers.bim_flussi._amministratore", lambda: True):
            self._ok(c.put(B + "/approvazioni/regola", base_url=ENTE, json={"chi_carica_approva": True}))
        try:
            passa(c, v3, "manda", approva_id=ids["tecnico"])
            self.assertEqual(passa(c, v3, "approva")["stato"], "approvata")
        finally:
            with T.mock.patch("routers.bim_flussi._amministratore", lambda: True):
                self._ok(c.put(B + "/approvazioni/regola", base_url=ENTE, json={"chi_carica_approva": False}))
        for x in (f"/approvazioni/versione/{v1}", f"/approvazioni/boh/{v1}", "/approvazioni/versione/boh"):
            self.assertEqual(altro.get(B + x, base_url=ALTRO).status_code, 404, x)
        self.assertEqual(self._get(altro, "/approvazioni", base=ALTRO), [])
        self.assertEqual(self._get(c, "/approvazioni?oggetto_tipo=serie&ids=x"), [])
        # un modello non convertito non va in verifica
        self.servizio.guasti.append((422, "IFC non valido"))
        r = self._ok(self._carica(c, self._ok(c.post(B + "/modelli", base_url=ENTE, json={"titolo": "Rotto"}), 201)["id"], IFC + b"rotto"), 201)
        self._coda()
        passa(c, r["id"], "manda", 409, "convertito", approva_id=ids["collega"])


if __name__ == "__main__":
    unittest.main()
