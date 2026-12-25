"""AUA ed emissioni, scarichi e pozzi, locali medici, acqua e legionella via HTTP: ricalcolo del padre da capo dopo
correzioni, spostamenti ed eliminazioni, riepiloghi, importazione e permessi.

    cd api/tests && python test_manutenzione_ambiente_api.py
"""

from __future__ import annotations

import asyncio
import io
import unittest
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from test_manutenzione_api import ENTE, BaseManutenzione, P

from common.models import GruppoVoce


class Base(BaseManutenzione):
    def leggi(self, c, tabella, id_):
        return self.ok(c.get(f"{P}/{tabella}/{id_}", base_url=ENTE))["riga"]

    def cambia(self, c, tabella, id_, atteso=200, /, **campi):
        return self.ok(c.patch(f"{P}/{tabella}/{id_}", base_url=ENTE, json=campi), atteso)

    def elimina(self, c, tabella, id_):
        self.assertEqual(c.delete(f"{P}/{tabella}/{id_}", base_url=ENTE).status_code, 204)


class Emissioni(Base):
    def test_analisi_correzioni_ed_eliminazioni(self):
        c, t, f = self.entra(), "mt_emissioni_impianti", "mt_emissioni_controlli"
        a = self.crea(c, t, sede_id=9, tipo="caldaia", potenza_mw=2.5, data_esercizio="2010-01-01", frequenza_analisi_mesi=12)
        self.assertEqual((a["classificazione"], a["termine_domanda"], a["prossima_scadenza"]), ("medio impianto di combustione", "2028-01-01", "2028-01-01"))
        self.assertEqual(a["da_completare"], "ultima analisi")
        b = self.crea(c, t, sede_id=9, tipo="caldaia", potenza_mw="0,8")
        vecchio = self.crea(c, f, impianto_id=a["id"], tipo="analisi alle emissioni", data="2024-02-29")
        nuovo = self.crea(c, f, impianto_id=a["id"], tipo="analisi alle emissioni", data="2026-01-31")
        self.crea(c, f, impianto_id=a["id"], tipo="controllo dell'ente", data="2026-06-01")  # non è un'analisi
        r = self.leggi(c, t, a["id"])
        self.assertEqual((r["ultima_analisi"], r["prossima_scadenza"], r["prossimo_adempimento"]), ("2026-01-31", "2027-01-31", "analisi alle emissioni"))
        self.cambia(c, f, nuovo["id"], data="2025-08-31")
        self.assertEqual(self.leggi(c, t, a["id"])["prossima_analisi"], "2026-08-31")
        self.cambia(c, f, nuovo["id"], impianto_id=b["id"])  # spostata: si ricalcolano tutti e due
        self.assertEqual(self.leggi(c, t, a["id"])["prossima_analisi"], "2025-02-28")
        self.assertEqual(self.leggi(c, t, b["id"])["ultima_analisi"], "2025-08-31")
        self.elimina(c, f, vecchio["id"])
        r = self.leggi(c, t, a["id"])
        self.assertEqual((r["ultima_analisi"], r["prossima_analisi"], r["prossima_scadenza"]), (None, None, "2028-01-01"))
        self.assertEqual(self.cambia(c, t, a["id"], adeguamento="domanda presentata")["prossima_scadenza"], "2030-01-01")
        self.assertIsNone(self.cambia(c, t, a["id"], stato="dismesso")["prossima_scadenza"])

    def test_rifiuti(self):
        c, t = self.entra(), "mt_emissioni_impianti"
        self.crea(c, t, 409, sede_id=9, tipo="caldaia", potenza_mw=1200)  # kW scritti per MW
        self.crea(c, t, 409, sede_id=9, tipo="caldaia", potenza_mw=0)
        self.crea(c, t, 409, sede_id=9, tipo="caldaia", potenza_mw=3, potenza_aggregata_mw=2)
        a = self.crea(c, t, sede_id=9, tipo="gruppo elettrogeno", potenza_mw=1.5, servizio="emergenza")
        domani = (date.today() + timedelta(days=1)).isoformat()
        self.crea(c, "mt_emissioni_controlli", 409, impianto_id=a["id"], tipo="altro", data=domani)
        self.crea(c, "mt_emissioni_controlli", impianto_id=a["id"], tipo="altro", data=date.today().isoformat())
        self.elimina(c, t, a["id"])
        self.crea(c, "mt_emissioni_controlli", 409, impianto_id=a["id"], tipo="altro", data="2026-01-01")

    def test_riepilogo_aggregazione(self):
        c, t = self.entra(), "mt_emissioni_impianti"
        for p, s in ((0.6, "ordinario"), (0.3, "ordinario"), (0.5, "riserva")):
            self.crea(c, t, sede_id=100, tipo="caldaia", potenza_mw=p, servizio=s)
        voce = lambda: next(s for s in self.ok(c.get("/api/v1/manutenzione/emissioni/riepilogo", base_url=ENTE))["sedi"] if s["sede_id"] == 100)
        self.assertEqual((voce()["potenza_mw"], voce()["aggregazione_da_valutare"]), (0.9, False))  # la riserva non conta
        x = self.crea(c, t, sede_id=100, tipo="caldaia", potenza_mw=0.1)
        self.assertEqual((voce()["potenza_mw"], voce()["aggregazione_da_valutare"]), (1.0, True))
        self.cambia(c, t, x["id"], potenza_aggregata_mw=1)
        self.assertFalse(voce()["aggregazione_da_valutare"])


class ScarichiPozzi(Base):
    def test_scarico(self):
        c = self.entra()
        s = self.crea(c, "mt_scarichi", sede_id=9, acque="domestiche", recapito="suolo", trattamento="fossa Imhoff")
        self.assertEqual((s["da_completare"], s["prossima_scadenza"]), ("autorizzazione allo scarico", None))
        self.crea(c, "mt_scarichi_interventi", scarico_id=s["id"], tipo="autocontrollo", data="2026-05-31")
        s = self.cambia(c, "mt_scarichi", s["id"], autocontrollo_mesi=6)
        self.assertEqual((s["prossima_scadenza"], s["prossimo_adempimento"]), ("2026-11-30", "autocontrollo dello scarico"))

    def test_pozzo(self):
        c, t = self.entra(), "mt_pozzi_prelievi"
        p = self.crea(c, "mt_pozzi", sede_id=50, uso="irrigazione aree verdi", volume_annuo_mc=3000, comunicazione_entro="31/1", primo_anno=2024)
        self.assertEqual((p["comunicazione_entro"], p["anno_da_comunicare"], p["prossima_scadenza"]), ("31/01", 2024, "2025-01-31"))
        a = self.crea(c, t, pozzo_id=p["id"], anno=2024, volume_mc=3000, comunicato_il="2025-01-20")
        self.assertFalse(a["oltre_concessione"])
        b = self.crea(c, t, pozzo_id=p["id"], anno=2025, volume_mc="3000,01")
        self.assertTrue(b["oltre_concessione"])
        self.assertEqual(self.leggi(c, "mt_pozzi", p["id"])["prossima_scadenza"], "2026-01-31")
        self.cambia(c, t, b["id"], comunicato_il="2026-01-31")
        self.assertEqual(self.leggi(c, "mt_pozzi", p["id"])["prossima_scadenza"], "2027-01-31")
        self.crea(c, t, 409, pozzo_id=p["id"], anno=2025)  # un anno una volta sola
        self.elimina(c, t, a["id"])
        self.assertEqual(self.leggi(c, "mt_pozzi", p["id"])["anno_da_comunicare"], 2024)
        self.cambia(c, "mt_pozzi", p["id"], 409, comunicazione_entro="31/02")
        self.cambia(c, "mt_pozzi", p["id"], volume_annuo_mc=4000)
        self.assertFalse(self.leggi(c, t, b["id"])["oltre_concessione"])


class LocaliMedici(Base):
    def test_solo_documenti(self):
        c, t = self.entra(), "mt_locali_medici"
        a = self.crea(c, t, sede_id=9, data="2026-01-10", riferimento="Tav. 3")
        self.assertEqual((a["tipo"], a["superato"]), ("planimetria", False))
        self.crea(c, t, 409, sede_id=9, data="2099-01-10")
        self.cambia(c, t, a["id"], 409, sottoscritto_il="2026-01-09")
        self.cambia(c, t, a["id"], sottoscritto_il="2026-01-10")


class Acqua(Base):
    def test_impianto_e_scadenze(self):
        c, t = self.entra(), "mt_acqua_impianti"
        i = self.crea(c, t, sede_id=9, descrizione="Rete", classe="A")
        self.assertEqual((i["valutazione_mesi"], i["campionamento_mesi"], i["prossima_scadenza"]), (12, 6, "2029-01-12"))
        self.assertEqual(self.cambia(c, t, i["id"], rischio_molto_elevato=True)["campionamento_mesi"], 3)
        self.cambia(c, t, i["id"], campionamento_mesi=2)
        self.assertEqual(self.cambia(c, t, i["id"], rischio_molto_elevato=False)["campionamento_mesi"], 2)  # scelta dell'utente
        self.crea(c, "mt_acqua_valutazioni", impianto_id=i["id"], tipo="rischio legionella", data="2026-06-30")
        v = self.crea(c, "mt_acqua_valutazioni", impianto_id=i["id"], tipo="distribuzione interna (D.Lgs. 18/2023)", data="2026-05-31")
        self.assertEqual(self.leggi(c, t, i["id"])["prossima_distribuzione"], "2032-05-31")
        self.elimina(c, "mt_acqua_valutazioni", v["id"])
        k = self.crea(c, "mt_acqua_campagne", impianto_id=i["id"], data="2026-10-31", motivo="periodica")
        self.crea(c, "mt_acqua_campagne", impianto_id=i["id"], data="2026-11-30", motivo="ricampionamento")
        r = self.leggi(c, t, i["id"])
        self.assertEqual((r["prossima_distribuzione"], r["prossima_valutazione"], r["prossimo_campionamento"]), ("2029-01-12", "2027-06-30", "2026-12-31"))
        m = self.crea(c, "mt_acqua_misure", impianto_id=i["id"], campagna_id=k["id"], misura="Sostituire i terminali", termine="2026-12-01")
        self.assertEqual(m["stato"], "aperta")
        r = self.leggi(c, t, i["id"])
        self.assertEqual((r["prossima_scadenza"], r["misure_aperte"], r["prossimo_adempimento"]), ("2026-12-01", 1, "misura correttiva: Sostituire i terminali"))
        self.assertEqual(self.cambia(c, "mt_acqua_misure", m["id"], chiusa_il="2026-12-20")["stato"], "chiusa")
        self.assertEqual(self.leggi(c, t, i["id"])["prossima_scadenza"], "2026-12-31")
        altro = self.crea(c, t, sede_id=50, descrizione="Altra")
        self.crea(c, "mt_acqua_misure", 409, impianto_id=altro["id"], campagna_id=k["id"], misura="x")

    def test_campioni_e_indicazione(self):
        c = self.entra()
        i = self.crea(c, "mt_acqua_impianti", sede_id=9, descrizione="Rete", classe="A")
        k = self.crea(c, "mt_acqua_campagne", impianto_id=i["id"], data="2026-11-02", motivo="periodica")
        r = self.ok(c.post(f"{P}/mt_acqua_campioni/blocco", base_url=ENTE, json={"nuove": [
            {"campagna_id": k["id"], "punto": f"Punto {n}", "ufc_l": u} for n, u in enumerate([0, 0, 0, 1000])]}))  # fmt: skip
        g = self.leggi(c, "mt_acqua_campagne", k["id"])
        self.assertEqual((g["n_campioni"], g["n_positivi"], g["massimo"]), (4, 1, 1000))
        self.assertIn("sotto il 30%", g["indicazione"])
        ultimo = r["create"][-1]
        self.assertEqual(self.leggi(c, "mt_acqua_campioni", ultimo)["fascia"], "101-1.000")
        self.cambia(c, "mt_acqua_campioni", ultimo, ufc_l=1001)
        self.assertIn("dal 20% in su", self.leggi(c, "mt_acqua_campagne", k["id"])["indicazione"])
        self.cambia(c, "mt_acqua_impianti", i["id"], classe="C")
        self.assertIn("non applicata", self.leggi(c, "mt_acqua_campagne", k["id"])["indicazione"])
        self.elimina(c, "mt_acqua_campioni", ultimo)
        self.assertEqual(self.leggi(c, "mt_acqua_campagne", k["id"])["massimo"], 0)
        self.crea(c, "mt_acqua_campioni", 409, campagna_id=k["id"], punto="x", ufc_l=-1)
        self.cambia(c, "mt_acqua_campagne", k["id"], 409, deciso_il="2026-11-01")


class SoloAcqua(Base):
    voci = ("manutenzione.acqua",)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        async def nasconde():
            motore = create_async_engine(cls.url)
            async with AsyncSession(motore) as db:
                for gv in (await db.scalars(select(GruppoVoce).where(GruppoVoce.voce.in_(("manutenzione.autorizzazioni", "manutenzione.locali_medici"))))).all():
                    gv.permesso = "inattivo"
                await db.commit()
            await motore.dispose()

        asyncio.run(nasconde())

    def test_permessi_per_scheda(self):
        c = self.entra()
        self.crea(c, "mt_acqua_impianti", sede_id=9, descrizione="Rete")
        self.crea(c, "mt_scarichi", 403, sede_id=9, acque="domestiche", recapito="suolo")
        self.crea(c, "mt_locali_medici", 403, sede_id=9, data="2026-01-10")
        self.assertEqual(c.get("/api/v1/manutenzione/emissioni/riepilogo", base_url=ENTE).status_code, 403)


if __name__ == "__main__":
    unittest.main()
