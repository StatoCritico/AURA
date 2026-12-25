"""CRITER, F-gas, cabine e depositi via HTTP (23/12/2026): righe figlie che ricalcolano il padre, correzioni,
eliminazioni, griglia, importazione e permessi.

    cd api/tests && python test_manutenzione_criter_api.py
"""

from __future__ import annotations

import io
import unittest
from datetime import date, timedelta

from test_manutenzione_api import ENTE, BaseManutenzione, P


class _Comodi(BaseManutenzione):
    voci = ("manutenzione", "energia")

    def setUp(self):
        self.c = self.entra()

    def nuova(self, tabella, atteso=201, /, **campi):
        return self.crea(self.c, tabella, atteso, **campi)

    def cambia(self, tabella, id_, atteso=200, /, **campi):
        return self.ok(self.c.patch(f"{P}/{tabella}/{id_}", base_url=ENTE, json=campi), atteso)

    def leggi(self, tabella, id_):
        return self.ok(self.c.get(f"{P}/{tabella}/{id_}", base_url=ENTE))["riga"]

    def togli(self, tabella, id_):
        self.ok(self.c.delete(f"{P}/{tabella}/{id_}", base_url=ENTE), 204)

    def quante(self, tabella, **filtri):
        return len(self.ok(self.c.get(f"{P}/{tabella}", base_url=ENTE, query_string={f"f.{k}": v for k, v in filtri.items()}))["righe"])


class Criter(_Comodi):
    def test_potenze_scadenze_correzioni(self):
        imp = self.nuova("mt_criter_impianti", sede_id=9, targa="er 001", descrizione="Centrale")["id"]
        self.assertIn("nessun generatore", self.leggi("mt_criter_impianti", imp)["da_fare"])
        g1 = self.nuova("mt_criter_generatori", impianto_id=imp, tipo="generatore a gas (metano o GPL)", potenza_kw=20, installato_il="2010-05-01")["id"]
        k1 = self.nuova("mt_criter_controlli", generatore_id=g1, data="2026-03-31", bollino="B1")
        self.assertEqual((k1["rapporto"], k1["trasmettere_entro"]), ("1", "2026-06-29"))
        self.assertEqual(self.leggi("mt_criter_generatori", g1)["prossimo_controllo"], "2028-03-31")
        # il secondo generatore porta l'impianto a 35 kW: cadenza annuale anche per il primo
        g2 = self.nuova("mt_criter_generatori", impianto_id=imp, tipo="generatore a gas (metano o GPL)", potenza_kw=15, installato_il="2010-05-01")["id"]
        self.nuova("mt_criter_controlli", generatore_id=g2, data="2026-05-31", bollino="B2")
        i = self.leggi("mt_criter_impianti", imp)
        self.assertEqual((i["potenza_totale_kw"], i["prossimo_termine"], i["targa"]), (35.0, "2027-03-31", "ER 001"))
        self.assertIn("29/06/2026", i["da_fare"])
        # un controllo più vecchio aggiunto dopo non riporta indietro la scadenza; correzione ed eliminazione sì
        self.nuova("mt_criter_controlli", generatore_id=g1, data="2024-03-01")
        self.assertEqual(self.leggi("mt_criter_generatori", g1)["ultimo_controllo"], "2026-03-31")
        self.cambia("mt_criter_controlli", k1["id"], data="2026-02-28")
        self.assertEqual(self.leggi("mt_criter_impianti", imp)["prossimo_termine"], "2027-02-28")
        self.togli("mt_criter_controlli", k1["id"])
        self.assertEqual(self.leggi("mt_criter_impianti", imp)["prossimo_termine"], "2025-03-01")
        # dismesso il primo restano 15 kW: di nuovo ogni 2 anni
        self.cambia("mt_criter_generatori", g1, stato="dismesso")
        i = self.leggi("mt_criter_impianti", imp)
        self.assertEqual((i["potenza_totale_kw"], i["prossimo_termine"]), (15.0, "2028-05-31"))
        self.cambia("mt_criter_impianti", imp, disattivato_dal="2026-06-01")
        self.assertIsNone(self.leggi("mt_criter_impianti", imp)["prossimo_termine"])
        self.cambia("mt_criter_impianti", imp, disattivato_dal=None)
        self.assertEqual(self.leggi("mt_criter_impianti", imp)["prossimo_termine"], "2028-05-31")
        # eliminare l'impianto chiude generatori e controlli
        self.togli("mt_criter_impianti", imp)
        self.assertEqual(self.quante("mt_criter_generatori", impianto_id=imp), 0)
        self.assertEqual(self.quante("mt_criter_controlli", generatore_id=g2), 0)
        self.nuova("mt_criter_generatori", 409, impianto_id=imp, tipo="cogeneratore")

    def test_regole(self):
        imp = self.nuova("mt_criter_impianti", sede_id=50, targa="ER2", responsabile="terzo responsabile")["id"]
        self.assertIn("terzo responsabile", self.leggi("mt_criter_impianti", imp)["da_fare"])
        self.nuova("mt_criter_impianti", 409, sede_id=50, targa="er2")
        self.cambia("mt_criter_impianti", imp, 200, targa="ER2")
        self.nuova("mt_criter_impianti", 409, sede_id=50, incarico_dal="2026-01-02", incarico_al="2026-01-01")
        g = self.nuova("mt_criter_generatori", impianto_id=imp, tipo="macchina frigorifera o pompa di calore", potenza_kw=100)["id"]
        self.nuova("mt_criter_generatori", 409, impianto_id=imp, tipo="cogeneratore", potenza_kw=-1)
        domani = (date.today() + timedelta(days=1)).isoformat()
        self.nuova("mt_criter_controlli", 409, generatore_id=g, data=domani)
        self.nuova("mt_criter_controlli", 409, generatore_id=g, data="2026-02-01", trasmesso_il="2026-01-01")
        # prescrizioni aperte: il loro termine viene prima del controllo; chiuse, torna il controllo
        k = self.nuova("mt_criter_controlli", generatore_id=g, data="2026-02-01", esito="con prescrizioni", prescrizioni_entro="2026-07-31", bollino="x")
        self.assertEqual((k["rapporto"], k["trasmettere_entro"]), ("2", "2026-03-03"))
        i = self.leggi("mt_criter_impianti", imp)
        self.assertEqual((i["prossimo_termine"], i["termine_di"][:12]), ("2026-07-31", "prescrizioni"))
        self.cambia("mt_criter_controlli", k["id"], prescrizioni_chiuse="2026-06-01")
        self.assertEqual(self.leggi("mt_criter_impianti", imp)["prossimo_termine"], "2028-02-01")
        # la colonna del padre è fissa
        self.cambia("mt_criter_controlli", k["id"], 422, generatore_id=g + 1)

    def test_griglia_e_foglio(self):
        imp = self.nuova("mt_criter_impianti", sede_id=9, targa="ER3")["id"]
        g = self.nuova("mt_criter_generatori", impianto_id=imp, tipo="scambiatore di teleriscaldamento", potenza_kw=300)["id"]
        r = self.ok(self.c.post(f"{P}/mt_criter_controlli/blocco", base_url=ENTE, json={"nuove": [
            {"generatore_id": g, "data": "2022-01-31"}, {"generatore_id": g, "data": "2025-01-31"}]}))  # fmt: skip
        self.assertEqual(self.leggi("mt_criter_impianti", imp)["prossimo_termine"], "2029-01-31")
        self.ok(self.c.post(f"{P}/mt_criter_controlli/blocco", base_url=ENTE, json={"elimina": [r["create"][1]]}))
        self.assertEqual(self.leggi("mt_criter_impianti", imp)["prossimo_termine"], "2026-01-31")
        foglio = f"Generatore;Data;Tipo;Esito\n{g};15/02/2026;efficienza energetica;positivo\n"
        r = self.ok(self.c.post(f"{P}/mt_criter_controlli/importa", base_url=ENTE, data={"file": (io.BytesIO(foglio.encode()), "c.csv"), "conferma": "1"}))
        self.assertTrue(r["applicata"], r)
        self.assertEqual(self.leggi("mt_criter_impianti", imp)["prossimo_termine"], "2030-02-15")


class Fgas(_Comodi):
    def test_apparecchiatura(self):
        a = self.nuova("mt_fgas_apparecchiature", sede_id=9, tipo="gruppo frigorifero per climatizzazione", gas="R-410A", carica_kg=30)
        self.assertEqual((a["gwp"], a["co2eq_t"], a["controllo_mesi"], a["doc_mancanti"]), (2088.0, 62.64, 6, "libretto"))
        a = a["id"]
        # cambiando gas il GWP segue la tabella, corretto a mano resta
        self.assertEqual(self.cambia("mt_fgas_apparecchiature", a, rilevamento=True)["controllo_mesi"], 12)
        self.assertEqual(self.cambia("mt_fgas_apparecchiature", a, gas="R-32")["gwp"], 675.0)
        self.assertEqual(self.cambia("mt_fgas_apparecchiature", a, gwp=700)["co2eq_t"], 21.0)
        self.assertEqual(self.cambia("mt_fgas_apparecchiature", a, carica_kg=10)["gwp"], 700.0)
        self.assertIsNone(self.cambia("mt_fgas_apparecchiature", a, gas="altro")["gwp"])
        self.assertIn("01/01/2025", self.nuova("mt_fgas_apparecchiature", sede_id=50, tipo="refrigerazione", gas="R-404A", carica_kg=4)["divieto_ricarica"])

    def test_dichiarazioni_annuali(self):
        t = "mt_fgas_dichiarazioni"
        a = self.nuova(t, sede_id=9, anno=2025)
        self.assertIsNone(a["prossima_scadenza"])  # nessun termine inventato
        self.nuova(t, 409, sede_id=9, anno=2025)
        self.nuova(t, sede_id=50, anno=2025)
        self.assertEqual(self.cambia(t, a["id"], termine="2027-05-31")["prossima_scadenza"], "2027-05-31")
        self.assertIsNone(self.cambia(t, a["id"], presentata_il="2026-05-20")["prossima_scadenza"])


class Energia(_Comodi):
    def test_cabina(self):
        c = self.nuova("mt_cabine", sede_id=9, pod="it001e 12345678", interfaccia="esterna", pg_installata_il="2024-02-29")
        self.assertEqual((c["pod"], c["da_fare"]), ("IT001E12345678", "dichiarazione di adeguatezza da inviare"))
        c = self.cambia("mt_cabine", c["id"], adeguatezza="inviata al distributore", adeguatezza_del="2024-01-31")
        self.assertIn("da rifare", c["da_fare"])

    def test_deposito(self):
        d = self.nuova("mt_depositi", sede_id=9, descrizione="Gruppi", presentata_il="2025-05-01", registro="cartaceo")["id"]
        s1 = self.nuova("mt_depositi_serbatoi", deposito_id=d, capacita_m3=10, tenuta_mesi=12, ultima_tenuta="2026-01-31")
        self.assertEqual(s1["prossima_tenuta"], "2027-01-31")
        r = self.leggi("mt_depositi", d)
        self.assertEqual((r["capacita_m3"], r["adempimento"], r["prossimo_termine"]), (10.0, "nessuno", "2027-01-31"))
        s2 = self.nuova("mt_depositi_serbatoi", deposito_id=d, capacita_m3="0,001")["id"]
        r = self.leggi("mt_depositi", d)
        self.assertEqual((r["adempimento"], r["prossimo_termine"]), ("comunicazione di attività e registro semplificato", "2026-02-28"))
        self.cambia("mt_depositi_serbatoi", s2, capacita_m3=20)
        self.assertIn("licenza", self.leggi("mt_depositi", d)["da_fare"])
        self.togli("mt_depositi_serbatoi", s2)
        self.assertEqual(self.leggi("mt_depositi", d)["adempimento"], "nessuno")
        self.cambia("mt_depositi", d, 409, prospetto_anno=date.today().year)
        self.cambia("mt_depositi", d, stato="dismesso")
        self.assertIsNone(self.leggi("mt_depositi_serbatoi", s1["id"])["prossima_tenuta"])


class Permessi(BaseManutenzione):
    voci = ("manutenzione",)

    def test_le_cabine_seguono_energia(self):
        c = self.entra()
        self.crea(c, "mt_cabine", 403, sede_id=9)
        self.crea(c, "mt_depositi", 403, sede_id=9)
        self.crea(c, "mt_fgas_apparecchiature", sede_id=9, tipo="refrigerazione", gas="R-134a")


class SoloEnergia(BaseManutenzione):
    voci = ("energia",)

    def test_non_scrive_i_registri_della_manutenzione(self):
        c = self.entra()
        self.crea(c, "mt_criter_impianti", 403, sede_id=9)
        self.crea(c, "mt_fgas_apparecchiature", 403, sede_id=9, tipo="refrigerazione", gas="R-134a")
        self.crea(c, "mt_depositi", sede_id=9)


if __name__ == "__main__":
    unittest.main()
