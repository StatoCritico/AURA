"""Pratiche INAIL per edificio, documenti attesi degli impianti censiti e scadenze di tutte le sedi via HTTP (24/12/2026).

    cd api/tests && python test_manutenzione_inail_api.py
"""

from __future__ import annotations

import unittest

from test_manutenzione_api import ENTE, P
from test_manutenzione_fascicolo_api import PDF, Base, M, fra

PRAT = "mt_inail_pratiche"


class Pratiche(Base):
    def test_termine_stato_e_dati_rifiutati(self):
        c = self.entra()
        v = self.crea(c, PRAT, sede_id=9, riguarda="attrezzatura a pressione", tipo="richiesta di prima verifica periodica", data="2026-01-31")
        self.assertEqual((v["stato"], v["termine"]), ("in corso", "2026-03-17"))  # 45 giorni
        self.crea(c, PRAT, 409, sede_id=9, riguarda="altro", tipo="altro")  # presentata, ma senza data
        d = self.crea(c, PRAT, sede_id=9, riguarda="riscaldamento ad acqua calda", tipo="denuncia dell'impianto", stato="da presentare", termine=fra(20))
        self.crea(c, PRAT, 409, sede_id=9, riguarda="altro", tipo="altro", data=fra(2))
        self.crea(c, PRAT, 409, sede_id=9, riguarda="altro", tipo="altro", data="2026-01-31", data_esito="2026-01-01")
        r = {x["id"]: x for x in self.get(c, "/scadenze", sede_id=9)["scadenze"] if x["tabella"] == PRAT}
        self.assertEqual((r[v["id"]]["esito"], r[d["id"]]["giorni"]), ("scaduta", 20))
        self.ok(c.patch(f"{P}/{PRAT}/{v['id']}", base_url=ENTE, json={"stato": "accolta"}))  # chiusa: non conta più
        self.assertNotIn(v["id"], [x["id"] for x in self.get(c, "/scadenze", sede_id=9)["scadenze"] if x["tabella"] == PRAT])

    def test_cartella_secondo_l_impianto(self):
        c = self.entra()
        self.ambito("MANUTENZIONE/Nord")
        for riguarda, cartella in (("impianto di messa a terra", "ImpiantiTerra"), ("protezione dalle scariche atmosferiche", "Scariche_atm"),
                                   ("attrezzatura a pressione", "INAIL"), ("riscaldamento ad acqua calda", "INAIL")):  # fmt: skip
            i = self.crea(c, PRAT, sede_id=9, riguarda=riguarda, tipo="altro", data="2026-01-31")["id"]
            self.assertEqual(self.get(c, "/documenti", tabella=PRAT, riga_id=i)["cartella"].split("/")[0], cartella)


class Impianti(Base):
    def legami(self, c, tabella, riga, atteso=200, **corpo):
        if corpo:
            return self.ok(c.put(f"{M}/inail/legami", base_url=ENTE, json={"tabella": tabella, "riga_id": riga, **corpo}), atteso)
        return self.get(c, "/inail/legami", atteso, tabella=tabella, riga_id=riga)

    def test_piu_impianti_e_piu_pratiche(self):
        """Una pratica ha più impianti della stessa tipologia e sede; un impianto sta nella pratica vecchia e in quella nuova (31/12/2026)."""
        c = self.entra()
        pratica = lambda **v: self.crea(c, PRAT, **{"sede_id": 9, "riguarda": "attrezzatura a pressione", "tipo": "immatricolazione", "data": "2020-01-31", **v})["id"]  # noqa: E731
        vecchia, nuova = pratica(stato="accolta"), pratica(data="2026-01-31")
        a, b = (self.crea(c, "mt_ped", sede_id=9, tipo="tubazione", descrizione=d)["id"] for d in ("Vecchia", "Nuova"))
        altrove = self.crea(c, "mt_ped", sede_id=50, tipo="tubazione")["id"]
        paranco = self.crea(c, "mt_sollevamento", sede_id=9, tipo="paranco o argano")["id"]
        r = self.legami(c, PRAT, vecchia, collega=[a])
        self.assertEqual((r["aggiunti"], r["lato"], [(v["id"], v["collegata"]) for v in r["voci"] if v["id"] in (a, b)]), (1, "impianti", [(a, True), (b, False)]))
        self.assertEqual(self.legami(c, PRAT, nuova, collega=[a, b])["aggiunti"], 2)
        self.assertEqual(self.legami(c, PRAT, nuova, collega=[a])["aggiunti"], 0)  # c'era già
        self.legami(c, PRAT, nuova, 409, collega=[altrove])
        self.legami(c, "mt_sollevamento", paranco, 409, collega=[nuova])  # un'altra tipologia
        self.legami(c, "mt_uta", 1, 422)
        n = lambda i: self.ok(c.get(f"{P}/{PRAT}/{i}", base_url=ENTE))["riga"]["n_impianti"]  # noqa: E731
        self.assertEqual((n(vecchia), n(nuova)), (1, 2))
        self.ok(c.patch(f"{P}/{PRAT}/{vecchia}", base_url=ENTE, json={"stato": "scaduta"}))
        v = self.legami(c, "mt_ped", a)
        self.assertEqual((v["lato"], [(x["id"], x["collegata"], x["stato"]) for x in v["voci"] if x["id"] in (vecchia, nuova)]), ("pratiche", [(vecchia, True, "scaduta"), (nuova, True, "in corso")]))
        self.assertEqual([x["id"] for x in self.legami(c, "mt_ped", b)["voci"] if x["id"] in (vecchia, nuova)], [nuova])  # la scaduta non si propone più
        mie = lambda: [x for x in self.get(c, "/inail/collegamenti")["collegamenti"] if x["pratica_id"] in (vecchia, nuova)]  # noqa: E731
        self.assertEqual(len(mie()), 3)
        # con i collegamenti non cambiano sede e tipologia
        self.ok(c.patch(f"{P}/mt_ped/{a}", base_url=ENTE, json={"sede_id": 50}), 409)
        self.ok(c.patch(f"{P}/{PRAT}/{nuova}", base_url=ENTE, json={"riguarda": "impianto di messa a terra"}), 409)
        self.ok(c.patch(f"{P}/{PRAT}/{nuova}", base_url=ENTE, json={"n_impianti": 7}), 422)  # lo scrive AURA
        # scollegare, eliminare l'impianto, eliminare la pratica
        self.assertEqual((self.legami(c, "mt_ped", a, scollega=[nuova])["tolti"], n(nuova)), (1, 1))
        self.ok(c.delete(f"{P}/mt_ped/{b}", base_url=ENTE), 204)
        self.assertEqual(n(nuova), 0)
        self.ok(c.delete(f"{P}/{PRAT}/{vecchia}", base_url=ENTE), 204)
        self.assertEqual(mie(), [])
        self.ok(c.patch(f"{P}/mt_ped/{a}", base_url=ENTE, json={"sede_id": 50}))

    def test_impianto_termico_di_criter(self):
        """La denuncia che AURA prepara da CRITER ha già il suo impianto; con «altro» non ci sono impianti da scegliere."""
        c = self.entra()
        i = self.crea(c, "mt_criter_impianti", sede_id=9, descrizione="Centrale")["id"]
        self.crea(c, "mt_criter_generatori", impianto_id=i, tipo="generatore a gas (metano o GPL)", descrizione="Caldaia 1", fluido="acqua calda", potenza_kw=100)
        v = next(x for x in self.legami(c, "mt_criter_impianti", i)["voci"] if x["collegata"])
        r = self.legami(c, PRAT, v["id"])
        self.assertEqual([(x["tabella"], x["id"], x["dettaglio"]) for x in r["voci"] if x["collegata"]], [("mt_criter_impianti", i, "1 generatore: Caldaia 1")])
        altro = self.crea(c, PRAT, sede_id=9, riguarda="altro", tipo="altro", data="2026-01-31")["id"]
        self.assertEqual((self.legami(c, PRAT, altro)["registro"], self.legami(c, PRAT, altro)["voci"]), (None, []))
        self.legami(c, PRAT, altro, 409, collega=[i])

    def test_documenti_attesi_e_mancanti(self):
        c = self.entra()
        self.ambito("MANUTENZIONE/Nord")
        a = self.crea(c, "mt_ascensori", sede_id=9, matricola="A1")
        self.assertEqual((a["doc_presenti"], a["doc_mancanti"]), (None, "dichiarazione di conformità, libretto"))
        riga = lambda: self.ok(c.get(f"{P}/mt_ascensori/{a['id']}", base_url=ENTE))["riga"]  # noqa: E731
        d = self.carica(c, "mt_ascensori", a["id"], ("dico.pdf", PDF), tipo="dichiarazione di conformità")["documenti"][0]
        self.assertEqual((riga()["doc_presenti"], riga()["doc_mancanti"]), ("dichiarazione di conformità", "libretto"))
        self.ok(c.put(f"{M}/documenti/{d['id']}", base_url=ENTE, json={"tipo": "libretto"}))
        self.assertEqual(riga()["doc_mancanti"], "dichiarazione di conformità")
        # impianti vecchi: la dichiarazione di rispondenza vale come quella di conformità
        self.ok(c.put(f"{M}/documenti/{d['id']}", base_url=ENTE, json={"tipo": "dichiarazione di rispondenza"}))
        self.assertEqual((riga()["doc_presenti"], riga()["doc_mancanti"]), ("dichiarazione di rispondenza", "libretto"))
        self.ok(c.put(f"{M}/documenti/{d['id']}", base_url=ENTE, json={"tipo": "libretto"}))
        v = next(v for m in self.get(c, "/fascicolo", sede_id=9)["materie"] for v in m["voci"] if v["tabella"] == "mt_ascensori")
        self.assertEqual((v["senza_documento"], v["mancano"]), (True, "dichiarazione di conformità"))
        self.ok(c.delete(f"{M}/documenti/{d['id']}", base_url=ENTE), 204)
        self.assertEqual((riga()["doc_presenti"], riga()["doc_mancanti"]), (None, "dichiarazione di conformità, libretto"))
        self.ok(c.patch(f"{P}/mt_ascensori/{a['id']}", base_url=ENTE, json={"doc_mancanti": "x"}), 422)  # la scrive AURA
        # più righe insieme dalla griglia
        n = self.ok(c.post(f"{P}/mt_ped/blocco", base_url=ENTE, json={"nuove": [{"sede_id": 9, "tipo": "tubazione"}, {"sede_id": 9, "tipo": "tubazione"}]}))["create"]
        self.assertTrue(all(self.ok(c.get(f"{P}/mt_ped/{i}", base_url=ENTE))["riga"]["doc_mancanti"] for i in n))
        self.crea(c, "mt_ped", 409, sede_id=9, tipo="tubazione", ps_bar=-1)

    def test_padiglione(self):
        c = self.entra()
        p = [self.crea(c, "padiglioni", sede_id=50, codice=f"2FBR{k}", nome=f"Corpo {k}")["id"] for k in ("0PX", "0PY")]
        for nome, dove in (("TUTTA", None), ("DIPX", p[0]), ("DIPY", p[1])):
            self.crea(c, "mt_uta", sede_id=50, sigla=nome, padiglione_id=dove)
            self.autorizzazione(c, sede_id=50, padiglione_id=dove, scadenza=fra(5), oggetto=nome)
        f = self.get(c, "/fascicolo", sede_id=50, padiglione_id=p[0])
        testo = " ".join(v["etichetta"] for m in f["materie"] for v in m["voci"])
        self.assertTrue("TUTTA" in testo and "DIPX" in testo and "DIPY" not in testo, testo)
        self.assertEqual(f["padiglione"]["codice"], "2FBR0PX")
        s = self.get(c, "/scadenze", sede_id=50, padiglione_id=p[0])["scadenze"]
        self.assertEqual(sorted(x["etichetta"].split(" – ")[-1] for x in s), ["DIPX", "TUTTA"])
        self.get(c, "/fascicolo", 404, sede_id=9, padiglione_id=p[0])  # padiglione di un'altra sede


class Scadenze(Base):
    voci = ("manutenzione.autorizzazioni", "manutenzione.fascicolo")

    def test_tutte_le_sedi_in_ordine(self):
        c = self.entra()
        for sede, g in ((9, 30), (50, -4), (100, 500)):
            self.autorizzazione(c, sede_id=sede, scadenza=fra(g))
        r = self.get(c, "/scadenze")
        mie = [x for x in r["scadenze"] if x["tabella"] == "mt_autorizzazioni"]
        self.assertEqual([(x["sede_id"], x["giorni"], x["esito"]) for x in mie], [(50, -4, "scaduta"), (9, 30, "in_scadenza")])
        self.assertEqual(len([x for x in self.get(c, "/scadenze", entro=0)["scadenze"] if x["tabella"] == "mt_autorizzazioni"]), 3)
        self.get(c, "/scadenze", 404, sede_id=987654)


if __name__ == "__main__":
    unittest.main()
