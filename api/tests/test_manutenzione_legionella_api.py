"""Legionella via HTTP (25/12/2026): lettura dei PDF della cartella, conferma dei campioni, registro degli eventi, frequenza del TLL,
frequenza del TLL; caldaie di CRITER che finiscono in PED o INAIL; referenti e sottoscrizioni.

    cd api/tests && python test_manutenzione_legionella_api.py
"""

from __future__ import annotations

import asyncio
import io
import unittest
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from test_manutenzione_api import ENTE, BaseManutenzione, P

L = "/api/v1/manutenzione/legionella"
GIORNO = "2026_02_12_prelievi"


def pdf(righe: list[str]) -> bytes:
    """Un PDF di una pagina con il testo, senza librerie."""
    testo = "BT /F1 10 Tf 40 780 Td 14 TL " + " ".join(f"({r.replace('(', chr(92) + '(').replace(')', chr(92) + ')')}) Tj T*" for r in righe) + " ET"
    oggetti = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length %d >>\nstream\n%s\nendstream" % (len(testo.encode("latin-1")), testo.encode("latin-1")),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]  # fmt: skip
    uscita, posti = b"%PDF-1.4\n", []
    for i, o in enumerate(oggetti, 1):
        posti.append(len(uscita))
        uscita += b"%d 0 obj\n%s\nendobj\n" % (i, o)
    x = len(uscita)
    uscita += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % p for p in posti)
    return uscita + b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % x


def rapporto(n: int, punto: str, valore: str) -> bytes:
    return pdf([f"Rapporto di prova n. 26X0000{n}", "Data prelievo: 12/02/2026", f"Punto di prelievo: {punto}", "Temperatura acqua 48,5 C",
                f"Legionella spp {valore} UFC/L UNI EN ISO 11731:2017", "Il responsabile del laboratorio di prova"])  # fmt: skip


class Legionella(BaseManutenzione):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cartella_acqua = Path(cls.cartella.name) / "archivio" / "ZONA" / "Legionella"
        dove = cls.cartella_acqua / GIORNO
        dove.mkdir(parents=True)
        (dove / "26X00001-Italiano.pdf").write_bytes(rapporto(1, "Lavabo calda camera 1", "2.100"))
        (dove / "26X00002-Italiano.pdf").write_bytes(rapporto(2, "Lavabo calda camera 2", "< 50"))
        (dove / "foto.jpg").write_bytes(b"x")

    def ambito(self, c):
        ambito = self.ok(c.get(f"{P}/sedi/9", base_url=ENTE))["riga"]["ambito_id"]

        async def scrivi():
            motore = create_async_engine(self.url)
            async with motore.begin() as db:
                await db.execute(text("UPDATE ambiti SET percorso_manutenzione = 'ZONA' WHERE id = :i"), {"i": ambito})
            await motore.dispose()

        asyncio.run(scrivi())
        return ambito

    def test_importazione(self):
        c = self.entra()
        a, imp = self.ambito(c), self.crea(c, "mt_acqua_impianti", sede_id=9)
        self.assertEqual((imp["valutazione_mesi"], imp["campionamento_mesi"]), (12, 6))
        prima = [self.ok(c.get(f"{P}/{t}", base_url=ENTE))["totale"] for t in ("mt_acqua_campioni", "mt_acqua_campagne")]
        r = self.ok(c.get(f"{L}/rapporti", base_url=ENTE, query_string={"ambito_id": a, "cartella": GIORNO}))
        self.assertEqual([(f["nome"], f["importato"]) for f in r["file"]], [("26X00001-Italiano.pdf", False), ("26X00002-Italiano.pdf", False)])
        r = self.ok(c.post(f"{L}/rapporti/leggi", base_url=ENTE, json={"ambito_id": a, "file": [f["percorso"] for f in r["file"]]}))["righe"]
        self.assertEqual([(x["rapporto"], x["data"], x["ufc_l"], x["limite"], x["acqua"], x["temperatura"]) for x in r],
                         [("26X00001", "2026-02-12", 2100, None, "calda", 48.5), ("26X00002", "2026-02-12", 0, 50, "calda", 48.5)])  # fmt: skip
        self.assertEqual(self.ok(c.get(f"{P}/mt_acqua_campioni", base_url=ENTE))["totale"], prima[0])  # la lettura non salva
        righe = [{**x, "impianto_id": imp["id"]} for x in r]
        corpo = {"ambito_id": a, "evento": True, "laboratorio": "Laboratorio di prova", "righe": righe}
        self.ok(c.post(f"{L}/rapporti/importa", base_url=ENTE, json={**corpo, "righe": [{**righe[0], "acqua": "tiepida"}]}), 422)
        self.assertEqual(self.ok(c.get(f"{P}/mt_acqua_campagne", base_url=ENTE))["totale"], prima[1])  # tutto o niente
        e = self.ok(c.post(f"{L}/rapporti/importa", base_url=ENTE, json=corpo), 201)
        self.assertEqual((e["campioni"], len(e["campagne"]), len(e["eventi"])), (2, 1, 1))
        k = self.ok(c.get(f"{P}/mt_acqua_campagne/{e['campagne'][0]}", base_url=ENTE))["riga"]
        self.assertEqual((k["n_campioni"], k["n_positivi"], k["massimo"]), (2, 1, 2100))
        self.assertIn("dal 20% in su: disinfezione", k["indicazione"])
        self.assertEqual(self.ok(c.get(f"{P}/mt_acqua_impianti/{imp['id']}", base_url=ENTE))["riga"]["prossimo_campionamento"], "2026-08-12")
        ev = self.ok(c.get(f"{P}/mt_legionella_eventi/{e['eventi'][0]}", base_url=ENTE))["riga"]
        self.assertEqual((ev["numero"], ev["tipo"], ev["periodo"], ev["stato"], ev["ubicazione"]), (1, "campione positivo", "12/02/2026", "aperto", "Lavabo calda camera 1"))
        self.ok(c.post(f"{L}/rapporti/importa", base_url=ENTE, json=corpo), 409)  # gli stessi file non si importano due volte
        r = self.ok(c.get(f"{L}/rapporti", base_url=ENTE, query_string={"ambito_id": a, "cartella": GIORNO}))
        self.assertTrue(all(f["importato"] for f in r["file"]))
        self.ok(c.post(f"{L}/rapporti/leggi", base_url=ENTE, json={"ambito_id": a, "file": ["../../fuori.pdf"]}), 422)

    def test_frequenza_del_tll(self):
        c, t = self.entra(), "mt_acqua_impianti"
        i = self.crea(c, t, sede_id=50)
        self.crea(c, "mt_acqua_campagne", impianto_id=i["id"], data="2026-03-10")
        leggi = lambda: self.ok(c.get(f"{P}/{t}/{i['id']}", base_url=ENTE))["riga"]
        self.assertEqual(leggi()["prossimo_campionamento"], "2026-09-10")
        self.ok(c.patch(f"{P}/{t}/{i['id']}", base_url=ENTE, json={"tll_mesi": 6}), 409)
        self.ok(c.patch(f"{P}/{t}/{i['id']}", base_url=ENTE, json={"tll_mesi": 1, "tll_motivo": "evento n. 1"}))
        self.assertEqual(leggi()["prossimo_campionamento"], "2026-04-10")

    def test_registro_in_excel(self):
        c = self.entra()
        e = self.crea(c, "mt_legionella_eventi", sede_id=100, tipo="caso sospetto", descrizione="Caso segnalato", dal="2026-05-01")
        self.crea(c, "mt_legionella_eventi", 409, sede_id=100, tipo="altro", descrizione="x", numero=1)
        self.crea(c, "mt_legionella_azioni", evento_id=e["id"], descrizione="Campioni", tipo="campionamento", dal="2026-05-02")
        r = c.get(f"{L}/registro", base_url=ENTE, query_string={"sede_id": 100})
        self.assertEqual(r.status_code, 200)
        manda = lambda sede, conferma: self.ok(c.post(f"{L}/registro/importa", base_url=ENTE, data={
            "file": (io.BytesIO(r.data), "registro.xlsx"), "sede_id": str(sede), "conferma": conferma}))  # fmt: skip
        self.assertTrue(manda(100, "0")["eventi"][0]["presente"])
        self.assertEqual(manda(100, "1")["creati"], 0)
        self.assertNotIn("creati", manda(50, "0"))
        self.assertEqual(manda(50, "1")["creati"], 1)
        n = self.ok(c.get(f"{P}/mt_legionella_eventi", base_url=ENTE, query_string={"f.sede_id": 50, "f.tipo": "caso sospetto"}))["righe"][0]
        self.assertEqual((n["descrizione"], n["ultima_azione"]), ("Caso segnalato", "02/05/2026 – campionamento"))


class Caldaie(BaseManutenzione):
    voci = ("manutenzione", "energia")

    def test_vapore_in_ped_acqua_calda_in_inail(self):
        c = self.entra()
        i = self.crea(c, "mt_criter_impianti", sede_id=9, targa="X1", descrizione="Centrale")
        elenco = lambda t: self.ok(c.get(f"{P}/{t}", base_url=ENTE))["righe"]
        g = self.crea(c, "mt_criter_generatori", impianto_id=i["id"], tipo="generatore a gas (metano o GPL)", potenza_kw=35, fluido="acqua calda", descrizione="C1")
        self.assertEqual(elenco("mt_inail_pratiche"), [])  # 35 kW esatti: la denuncia non serve
        v = self.crea(c, "mt_criter_generatori", impianto_id=i["id"], tipo="generatore a gas (metano o GPL)", potenza_kw=500, fluido="vapore", descrizione="V1")
        self.assertEqual([(x["tipo"], x["descrizione"], x["generatore_id"], x["doc_mancanti"]) for x in elenco("mt_ped")],
                         [("generatore di vapore", "V1", v["id"], "dichiarazione di conformità, libretto")])  # fmt: skip
        self.assertEqual(elenco("mt_inail_pratiche"), [])  # il vapore non conta nella denuncia del riscaldamento
        for _ in range(2):
            self.ok(c.patch(f"{P}/mt_criter_generatori/{g['id']}", base_url=ENTE, json={"potenza_kw": 200}))
        p = elenco("mt_inail_pratiche")
        self.assertEqual([(x["riguarda"], x["stato"], x["oggetto"], x["termine"]) for x in p], [("riscaldamento ad acqua calda", "da presentare", "Centrale", None)])
        self.assertEqual(c.delete(f"{P}/mt_inail_pratiche/{p[0]['id']}", base_url=ENTE).status_code, 204)
        self.ok(c.patch(f"{P}/mt_criter_generatori/{g['id']}", base_url=ENTE, json={"potenza_kw": 210}))
        self.assertEqual((elenco("mt_inail_pratiche"), len(elenco("mt_ped"))), ([], 1))  # tolta a mano: non torna

    def test_valori_proposti(self):
        c = self.entra()
        p = self.crea(c, "mt_pozzi", sede_id=9, primo_anno=2025)
        self.assertEqual((p["comunicazione_entro"], p["prossima_scadenza"]), ("31/01", "2026-01-31"))
        d = self.crea(c, "mt_depositi", sede_id=9)
        self.assertEqual(self.crea(c, "mt_depositi_serbatoi", deposito_id=d["id"], ultima_tenuta="2024-05-10")["prossima_tenuta"], "2029-05-10")
        e = self.crea(c, "mt_emissioni_impianti", sede_id=9, tipo="gruppo elettrogeno", potenza_mw=1.2, servizio="emergenza", data_esercizio="2010-01-01")
        self.assertIn("500 ore", e["da_completare"])
        e = self.ok(c.patch(f"{P}/mt_emissioni_impianti/{e['id']}", base_url=ENTE, json={"esenzione_500": "no"}))
        self.assertNotIn("500 ore", e["da_completare"] or "")
        x = self.crea(c, "mt_atex", sede_id=9, zona="2", sostanza="metano")
        self.assertEqual(x["doc_mancanti"], "dichiarazione di conformità, progetto o disegno")


class Referenti(BaseManutenzione):
    def test_regole(self):
        c, t = self.entra(), "mt_referenti"
        domani = (date.today() + timedelta(days=1)).isoformat()
        self.crea(c, t, 409, sede_id=9, nome="A", email="non valida")
        self.crea(c, t, 409, sede_id=9, nome="A", prossima_richiesta=domani)  # senza e-mail
        self.crea(c, t, 409, sede_id=9, nome="A", email="a@example.it", ruolo="altro", prossima_richiesta=domani)
        r = self.crea(c, t, sede_id=9, nome="A", email="a@example.it", prossima_richiesta=domani)
        self.assertEqual(r["ogni_mesi"], 12)
        s = self.crea(c, "mt_sottoscrizioni", referente_id=r["id"], programmata_il=domani, sede_id=50)
        self.assertEqual((s["stato"], s["sede_id"]), ("da inviare", 9))  # la sede è quella del referente
        u = f"{P}/mt_sottoscrizioni/{s['id']}"
        self.ok(c.patch(u, base_url=ENTE, json={"stato": "inviata"}), 409)
        self.ok(c.patch(u, base_url=ENTE, json={"sottoscritta_il": "2026-01-10"}), 409)  # senza protocollo


class SenzaUsa(BaseManutenzione):
    voci = ("prevenzione_incendi",)

    def test_vietato(self):
        c = self.entra()
        self.ok(c.post(f"{L}/rapporti/leggi", base_url=ENTE, json={}), 403)
        self.ok(c.get(f"{L}/registro", base_url=ENTE, query_string={"sede_id": 9}), 403)


if __name__ == "__main__":
    unittest.main()
