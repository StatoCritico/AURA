"""Impianti tecnici, cartelle dell'archivio per materia e U.O. degli ambiti via HTTP (23/12/2026).

    cd api/tests && python test_manutenzione_tecnici_api.py
"""

from __future__ import annotations

import unittest
from test_manutenzione_api import ENTE, P, BaseManutenzione
from test_manutenzione_fascicolo_api import M, PDF, Base, fra



class Impianti(BaseManutenzione):
    def test_solo_oggetti(self):
        c = self.entra()
        for t, campi in (("illum", {}), ("irai", {"tipo": "indirizzato"}), ("quadri", {"sigla": "QG"}), ("ups_ge", {"tipo": "UPS"}), ("uta", {})):
            r = self.crea(c, f"mt_{t}", sede_id=9, codice_impianto="X1", **campi)
            self.assertNotIn("prossimo_termine", r)
        self.crea(c, "mt_uta", 409, sede_id=9, messa_in_servizio=fra(5))
        self.assertEqual(c.get(f"{P}/mt_uta_controlli", base_url=ENTE).status_code, 404)

    def test_valutazione_da_fulmine(self):
        c = self.entra()
        v = self.crea(c, "mt_fulmini_valutazioni", sede_id=9, data=fra(-100), esito="servono misure di protezione")
        self.ok(c.patch(f"{P}/mt_fulmini_valutazioni/{v['id']}", base_url=ENTE, json={"misure_fatte_il": fra(-101)}), 409)
        self.ok(c.patch(f"{P}/mt_fulmini_valutazioni/{v['id']}", base_url=ENTE, json={"misure_fatte_il": fra(-1)}))


class Cartelle(Base):
    def test_cartelle_della_materia(self):
        c = self.entra()
        self.ambito(None)
        r = self.get(c, "/archivio/quadri")
        self.assertEqual((r["cartella"], r["righe"]), ("Quadri", []))
        self.assertTrue(r["avvisi"])
        self.ambito(r"MANUTENZIONE\Nord")
        self.assertTrue(any("manca la cartella Quadri" in a for a in self.get(c, "/archivio/quadri")["avvisi"]))
        q = self.archivio / "MANUTENZIONE" / "Nord" / "quadri"  # maiuscole diverse: è la stessa cartella
        (q / "d_1rav - Ospedale" / "Schemi").mkdir(parents=True)
        (q / "Rilievi" / "2024").mkdir(parents=True)
        (q / "d_1rav - Ospedale" / "Schemi" / "Piano terra.dwg").write_bytes(b"AC1032prova")
        (q / "Rilievi" / "2024" / "1RAV_QE1.pdf").write_bytes(PDF)
        r = self.get(c, "/archivio/quadri", aggiorna=1)
        self.assertEqual([(x["sede_id"], x["cartelle"], [f["percorso"] for f in x["file"]]) for x in r["righe"]],
                         [(9, ["d_1rav - Ospedale"], ["Rilievi/2024/1RAV_QE1.pdf"])])  # fmt: skip
        self.assertEqual([x["cartella"] for x in r["altre"]], ["Rilievi"])
        s = self.get(c, "/archivio/quadri/sfoglia", ambito_id=1, cartella="d_1rav - Ospedale/Schemi")
        self.assertEqual([f["nome"] for f in s["file"]], ["Piano terra.dwg"])
        f = c.get(f"{M}/archivio/quadri/file", base_url=ENTE, query_string={"ambito_id": 1, "percorso": s["file"][0]["percorso"]})
        self.assertEqual((f.status_code, f.data), (200, b"AC1032prova"))
        self.assertTrue(f.headers["Content-Disposition"].startswith("attachment"))
        self.get(c, "/archivio/quadri/file", 422, ambito_id=1, percorso="../../../prova.db")
        self.get(c, "/archivio/sconosciuta", 404)
        # il documento di un quadro finisce nella cartella della sede che c'è già, o in un'altra scelta fra quelle della sede
        i = self.crea(c, "mt_quadri", sede_id=9, sigla="QG")["id"]
        d = self.get(c, "/documenti", tabella="mt_quadri", riga_id=i)
        self.assertEqual((d["cartella"], d["sottocartelle"]), ("quadri/d_1rav - Ospedale", ["d_1rav - Ospedale/Schemi"]))
        self.carica(c, "mt_quadri", i, ("QG.dwg", b"AC1032x"), sottocartella=d["sottocartelle"][0], tipo="progetto o disegno")
        self.assertEqual(len(list((q / "d_1rav - Ospedale" / "Schemi").iterdir())), 2)
        self.carica(c, "mt_quadri", i, ("QG.pdf", PDF), sottocartella="Non c'è", stato=422)
        self.carica(c, "mt_quadri", i, ("QG.dwg", b"non un disegno"), stato=415)
        # togliere: il file resta; con ?file=1 si cancella, se nessun'altra riga lo usa
        doc = self.get(c, "/documenti", tabella="mt_quadri", riga_id=i)["documenti"][0]
        file = self.archivio / doc["percorso"]
        k = self.crea(c, "mt_quadri", sede_id=9, sigla="QG2")["id"]
        rel = doc["percorso"].removeprefix("MANUTENZIONE/Nord/")
        self.ok(c.post(f"{M}/documenti/collega", base_url=ENTE, json={"tabella": "mt_quadri", "riga_id": k, "tipo": "altro", "percorso": rel}), 201)
        self.assertEqual(c.delete(f"{M}/documenti/{doc['id']}?file=1", base_url=ENTE).status_code, 409)
        self.assertEqual(c.delete(f"{M}/documenti/{doc['id']}", base_url=ENTE).status_code, 204)
        self.assertTrue(file.is_file())
        altro = self.get(c, "/documenti", tabella="mt_quadri", riga_id=k)["documenti"][0]
        self.assertEqual(c.delete(f"{M}/documenti/{altro['id']}?file=1", base_url=ENTE).status_code, 204)
        self.assertFalse(file.exists())
        # una sede senza cartella prende il nome che ha già nelle altre cartelle dell'ambito
        i2 = self.crea(c, "mt_uta", sede_id=9)["id"]
        (self.archivio / "MANUTENZIONE" / "Nord" / "DICO" / "1RAV ravenna").mkdir(parents=True)
        self.assertEqual(self.get(c, "/documenti", tabella="mt_uta", riga_id=i2)["cartella"], "UTA/1RAV ravenna")
        # materia senza una cartella indicata: si dice, non se ne inventa una
        a = self.autorizzazione(c, materia="scarichi")
        self.assertIn("non è stata indicata", self.get(c, "/documenti", tabella="mt_autorizzazioni", riga_id=a)["avviso"])
        self.carica(c, "mt_autorizzazioni", a, ("a.pdf", PDF), stato=409)
        # ogni impianto censito nella sua cartella
        self.assertIn("manca la cartella ImpiantiTerra", self.get(c, "/archivio/impianti_terra")["avvisi"][0])
        (self.archivio / "MANUTENZIONE" / "Nord" / "ATEX").mkdir(exist_ok=True)
        for tabella, tipo, cartella in (("mt_fulmini_impianti", "LPS esterno", "Scariche_atm"), ("mt_terra", None, "ImpiantiTerra"), ("mt_atex", None, "ATEX"),
                                        ("mt_ped", "tubazione", "INAIL"), ("mt_sollevamento", "paranco o argano", "INAIL"), ("mt_ascensori", "ascensore", "Ascensori")):  # fmt: skip
            i = self.crea(c, tabella, sede_id=9, **({"tipo": tipo} if tipo else {}))["id"]
            self.assertEqual(self.get(c, "/documenti", tabella=tabella, riga_id=i)["cartella"], f"{cartella}/1RAV ravenna")


class UnitaOperativa(BaseManutenzione):
    voci = ("patrimonio",)

    def test_uo_dell_ambito(self):
        import asyncio
        from sqlalchemy import select
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
        from common.models import Ente, Struttura

        async def prepara():
            m = create_async_engine(self.url)
            async with AsyncSession(m) as db:
                e = (await db.scalars(select(Ente))).first()
                db.add(Struttura(id="s-1", ente_id=e.id, codice="UO-1", descrizione="Manutenzione Nord"))
                await db.commit()
            await m.dispose()

        asyncio.run(prepara())
        c = self.entra()
        col = {x["campo"]: x for x in self.ok(c.get(f"{P}/tabelle", base_url=ENTE))["ambiti"]["colonne"]}["struttura_id"]
        self.assertEqual((col["tipo"], col["opzioni"]), ("scelta", ["UO-1 – Manutenzione Nord"]))
        for scritto in ("UO-1 – Manutenzione Nord", "uo-1"):
            r = self.ok(c.patch(f"{P}/ambiti/1", base_url=ENTE, json={"struttura_id": scritto}))
            self.assertEqual(r["struttura_id"], "UO-1 – Manutenzione Nord")
        self.assertEqual(self.ok(c.get(f"{P}/ambiti/1", base_url=ENTE))["riga"]["struttura_id"], "UO-1 – Manutenzione Nord")
        self.ok(c.patch(f"{P}/ambiti/1", base_url=ENTE, json={"struttura_id": "UO-9"}), 422)
        f = c.get(f"{P}/ambiti/esporta", base_url=ENTE, query_string={"formato": "csv"}).get_data(as_text=True)
        self.assertIn("UO-1 – Manutenzione Nord", f)
        self.assertEqual(len(self.ok(c.get(f"{P}/ambiti", base_url=ENTE, query_string={"f.struttura_id": "UO-1 – Manutenzione Nord"}))["righe"]), 1)


if __name__ == "__main__":
    unittest.main()
