"""Catasto dell'ente dall'Agenzia (22/12/2026): piano del popolamento (aggiorna, inserisce sulla sede di ambito, fuori
dall'ente, non più presenti), codice e nome di una sede nuova, riquadri dei comuni, fogli e particelle dal WFS (finto),
proposte dalla posizione delle sedi, ricerca di un comune su SQLite.
    PYTHONPATH=. python -m pytest common/tests/test_catasto_ente.py
"""

from __future__ import annotations

import asyncio
import unittest
from datetime import date
from decimal import Decimal

from common.patrimonio import catasto_agenzia as CA
from common.patrimonio import catasto_ricerca as CR

GML = """<wfs:FeatureCollection xmlns:CP="http://mapserver.gis.umn.edu/mapserver"
  xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:wfs="http://www.opengis.net/wfs/2.0">{}</wfs:FeatureCollection>"""
FOGLIO = """<wfs:member><CP:CadastralZoning gml:id="Z.{rif}"><gml:boundedBy><gml:Envelope srsName="x">
  <gml:lowerCorner>{s} {o}</gml:lowerCorner><gml:upperCorner>{n} {e}</gml:upperCorner></gml:Envelope></gml:boundedBy>
  <CP:NATIONALCADASTRALZONINGREFERENCE>{rif}</CP:NATIONALCADASTRALZONINGREFERENCE></CP:CadastralZoning></wfs:member>"""
PARTICELLA = """<wfs:member><CP:CadastralParcel><CP:msGeometry><gml:Polygon><gml:exterior><gml:LinearRing>
  <gml:posList>{}</gml:posList></gml:LinearRing></gml:exterior></gml:Polygon></CP:msGeometry>
  <CP:NATIONALCADASTRALREFERENCE>{}</CP:NATIONALCADASTRALREFERENCE></CP:CadastralParcel></wfs:member>"""
QUADRATO = "44.4060 12.1850 44.4075 12.1850 44.4075 12.1875 44.4060 12.1875 44.4060 12.1850"


def el(cat, bel, fg, part, sub=None, **dati):
    return {"catasto": cat, "belfiore": bel, "sezione": None, "foglio": fg, "particella": part, "subalterno": sub,
            "chiave": f"{cat}-{bel}--{fg}-{part}-{sub or ''}", "comune": "PROVA", "dati": dati}  # fmt: skip


class Popolamento(unittest.TestCase):
    def test_piano(self):
        esistenti = [CA.Esistente(1, 9, "Z001", "0120", "1450", "1"), CA.Esistente(2, 30, "Z001", "5", "5", "1", associata=False),
                     CA.Esistente(3, 9, "Z001", "7", "7", None)]  # fmt: skip
        elenco = [el("F", "Z001", "120", "1450", "01", categoria="B/2", rendita_euro=10.5, superficie_catastale=300),
                  el("F", "Z001", "5", "5", "1"), el("F", "Z001", "6", "6", "2", indirizzo="VIA ROMA n. 1"),
                  el("T", "Z002", "1", "1", qualita="SEMINATIVO", superficie_m2=3855, reddito_dominicale_euro="1.234,50"),
                  el("F", "Z003", "2", "2", "1")]  # fmt: skip
        piano = CA.pianifica(elenco, esistenti, {"Z001": 1, "Z002": 6}, {1: 30}, {"F-Z001--6-6-2": {"sede_id": 9, "motivo": "vicino"},
                             "F-Z001--5-5-1": {"sede_id": 8, "motivo": "indirizzo"}}, origine_agenzia={2, 3}, oggi=date(2026, 12, 22))  # fmt: skip
        agg = dict(piano.aggiorna)
        self.assertEqual(sorted(agg), [1, 2])
        self.assertEqual((agg[1]["categoria"], agg[1]["rendita_euro"], agg[1]["superficie_catastale_mq"]), ("B/2", Decimal("10.5"), Decimal("300")))
        self.assertNotIn("sede_id", agg[1])
        self.assertNotIn("sede_proposta_id", agg[1])  # già associata: niente proposta
        self.assertEqual(agg[2]["sede_proposta_id"], 8)  # ancora sulla sede di ambito: la proposta si aggiorna
        nuove = {r["foglio"]: r for r in piano.inserisci}
        self.assertEqual(sorted(nuove), ["1", "2", "6"])
        self.assertEqual((nuove["6"]["ambito"], nuove["6"]["sede_proposta_id"], nuove["6"]["indirizzo_catastale"]), (1, 9, "VIA ROMA n. 1"))
        t = nuove["1"]
        self.assertEqual((t["tipo_catasto"], t["subalterno"], t["qualita"], t["superficie_terreno_mq"], t["reddito_dominicale_euro"]),
                         ("T", None, "SEMINATIVO", Decimal("3855"), Decimal("1234.50")))  # fmt: skip
        self.assertEqual(piano.ambiti_da_creare, {6})
        self.assertEqual([r["belfiore"] for r in piano.fuori_ente], ["Z003"])
        self.assertEqual(piano.non_piu_presenti, [3])
        self.assertEqual(piano.riepilogo()["nuove"], 3)

    def test_codice_e_nome(self):
        self.assertEqual(CA.codice_libero(1, "Ravenna", {"1RAA", "1RAB"}), "1RAC")
        self.assertEqual(CA.codice_libero(2, "", {"2AAA"}), "2AAB")
        self.assertNotEqual(CA.codice_libero(1, "XX", {f"1XX{c}" for c in "ABCDEFGHIJKLMNOPQRSTUVWYZ0123456789"}), "1XXX")
        self.assertTrue(CA.e_sede_ambito("3XXX"))
        self.assertFalse(CA.e_sede_ambito("1RAV"))
        self.assertEqual(CA.nome_da_indirizzo("VIA  ROMA n. 1", "RAVENNA", "F"), "Fabbricato Via Roma N. 1, Ravenna")
        self.assertEqual(CA.nome_da_indirizzo(None, "Cesena", "T"), "Terreno, Cesena")


class Ricerca(unittest.TestCase):
    def test_riquadri_e_tessere(self):
        r = CR.riquadro_comune("039014")  # Ravenna
        self.assertTrue(12.0 < r[0] < 12.1 and 44.1 < r[1] < 44.3 and 12.3 < r[2] < 12.45 and 44.6 < r[3] < 44.7, r)
        self.assertEqual(CR.provincia_e_regione("039014"), ("RA", "Emilia-Romagna"))
        self.assertIsNone(CR.riquadro_comune("999999"))
        tt = CR.tessere([12.0, 44.0, 12.1, 44.05])
        self.assertEqual(len(tt), 3 * 2)
        self.assertEqual(tt[0], (44.0, 12.0, 44.04, 12.04))
        self.assertEqual(tt[-1][2:], (44.05, 12.1))

    def test_fogli_particelle_proposte(self):
        testo = GML.format(FOGLIO.format(rif="Z001A012000", s=44.40, o=12.18, n=44.41, e=12.19)
                           + FOGLIO.format(rif="Z001_00050A", s=44.42, o=12.20, n=44.43, e=12.21))  # fmt: skip
        fogli = CR.leggi_fogli(testo)
        self.assertEqual([(f.rif, f.sezione, f.foglio, f.riquadro) for f in fogli],
                         [("Z001A012000", "A", 120, [12.18, 44.40, 12.19, 44.41]), ("Z001_00050A", "", 5, [12.20, 44.42, 12.21, 44.43])])
        with self.assertRaises(ValueError):
            CR.leggi_fogli("<ServiceExceptionReport>Richiesta non valida</ServiceExceptionReport>")
        chieste = []

        async def richiedi(url):
            chieste.append(url)
            if "CadastralZoning" in url:
                return testo.encode()
            return GML.format(PARTICELLA.format(QUADRATO, "Z001A012000.1450") + PARTICELLA.format(QUADRATO, "Z001A012000.9")).encode()

        f = asyncio.run(CR.fogli_del_comune(richiedi, [12.18, 44.40, 12.22, 44.44]))
        self.assertEqual(len(f), 2)  # stesso foglio in più tessere: una volta
        ps = asyncio.run(CR.particelle_del_foglio(richiedi, fogli[0], {"1450"}))
        self.assertEqual([p.rif for p in ps], ["Z001A012000.1450"])
        # riquadro con troppe particelle: «Richiesta non valida», poi diviso in quattro
        chieste.clear()

        async def troppe(url):
            chieste.append(url)
            if "STARTINDEX=0&BBOX=44.400000,12.180000,44.410000,12.190000" in url:
                return b'<ServiceExceptionReport><ServiceException>Richiesta non valida</ServiceException></ServiceExceptionReport>'
            return GML.format(PARTICELLA.format(QUADRATO, "Z001A012000.1450")).encode()

        self.assertEqual([p.rif for p in asyncio.run(CR.particelle_del_foglio(troppe, fogli[0], {"1450"}))], ["Z001A012000.1450"])
        self.assertEqual(len(chieste), 2)  # il riquadro intero e il primo quarto
        lat, lon = CR.centro(ps[0])
        self.assertAlmostEqual(lat, 44.40675, places=4)
        geo = {"Z001A012000.1450": {"geometria": CR.geometria(ps[0]), "lat": lat, "lon": lon}}
        dentro = CR.proposte_dalla_posizione(geo, [CR.PuntoSede(9, 44.4067, 12.1862, "1RAV – Ospedale")])
        self.assertEqual(dentro["Z001A012000.1450"]["sede_id"], 9)
        self.assertIn("nella particella", dentro["Z001A012000.1450"]["motivo"])
        vicino = CR.proposte_dalla_posizione(geo, [CR.PuntoSede(8, 44.4077, 12.1862, "1RAU")])  # ~22 m a nord
        self.assertIn("a 22 m", vicino["Z001A012000.1450"]["motivo"])
        self.assertEqual(CR.proposte_dalla_posizione(geo, [CR.PuntoSede(8, 44.4200, 12.1862, "lontana")]), {})

    def test_cerca_comune_sqlite(self):
        from sqlalchemy import select
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

        from common.models import Base, Ente
        from common.patrimonio.modelli import CatastoFoglio, CatastoParticella, CatastoRicerca

        testo = GML.format(FOGLIO.format(rif="H199A012000", s=44.40, o=12.18, n=44.41, e=12.19))

        async def richiedi(url):
            if "CadastralZoning" in url:
                return testo.encode()
            return GML.format(PARTICELLA.format(QUADRATO, "H199A012000.1450")).encode()

        async def prova():
            motore = create_async_engine("sqlite+aiosqlite://")
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore) as s:
                e = Ente(codice="prova", nome="prova", dati_json={}, moduli_json=[])
                s.add(e)
                await s.flush()
                eid = e.id
                await s.commit()
                self.assertTrue(await CR.installata(s))
                self.assertEqual(await CR.ente_unico(s), eid)
                r = await CR.cerca_comune(s, eid, "h199", "039014", {(120, "1450"), (120, "77")}, richiedi, pausa=0)
                self.assertEqual((r["fogli"], r["nuove"], r["trovate"], r["mancanti"]), (1, 1, 1, 1))
                p = (await s.scalars(select(CatastoParticella))).one()
                self.assertEqual((p.rif, p.foglio, p.numero, p.geometria["type"]), ("H199A012000.1450", 120, "1450", "Polygon"))
                self.assertEqual((await s.scalars(select(CatastoFoglio))).one().riquadro, [12.18, 44.40, 12.19, 44.41])
                ric = (await s.scalars(select(CatastoRicerca))).one()
                self.assertEqual((ric.stato, ric.trovate, ric.mancanti, ric.riquadri_fatti > 0), ("fatta", 1, 1, True))
                # seconda volta: i fogli sono già letti, la particella pure
                r = await CR.cerca_comune(s, eid, "H199", "039014", {(120, "1450")}, richiedi, pausa=0)
                self.assertEqual(r["nuove"], 0)
                stati = await CR.stato_ricerche(s, eid)
                self.assertEqual(stati["H199"]["stato"], "fatta")
            await motore.dispose()

        asyncio.run(prova())


if __name__ == "__main__":
    unittest.main()
