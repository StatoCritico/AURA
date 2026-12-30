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
    def test_pratica_del_singolo_impianto(self):
        """La pratica INAIL sta sull'impianto, più impianti possono avere la stessa; di un'altra sede no (30/12/2026)."""
        c = self.entra()
        p = self.crea(c, PRAT, sede_id=9, riguarda="attrezzatura a pressione", tipo="immatricolazione", data="2026-01-31")["id"]
        for tabella, tipo in (("mt_ped", "tubazione"), ("mt_ped", "autoclave o sterilizzatrice"), ("mt_sollevamento", "paranco o argano")):
            self.assertEqual(self.crea(c, tabella, sede_id=9, tipo=tipo, pratica_inail_id=p)["pratica_inail_id"], p)
        self.crea(c, "mt_terra", 409, sede_id=50, pratica_inail_id=p)
        t = self.crea(c, "mt_terra", sede_id=9, pratica_inail_id=p)["id"]
        self.ok(c.patch(f"{P}/mt_terra/{t}", base_url=ENTE, json={"sede_id": 50}), 409)
        self.ok(c.patch(f"{P}/mt_terra/{t}", base_url=ENTE, json={"sede_id": 50, "pratica_inail_id": None}))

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
