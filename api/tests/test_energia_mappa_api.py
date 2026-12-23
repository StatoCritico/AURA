"""Energia → impianti sulla mappa via HTTP: elenco, salvataggio e cancellazione della geometria, permessi, sede senza
coordinate. Se il modello degli impianti (common/energia/produzione.py) non c'è ancora si usa una tabella finta.
    cd api/tests && python test_energia_mappa_api.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import unittest
from datetime import date
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from aiuti_gruppi import usa_ovunque
from sqlalchemy import JSON, Numeric, String, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.orm import Mapped, mapped_column
from test_patrimonio_api import ENTE, _Base

from common.energia import geometria as GE
from common.energia import produzione
from common.nocobase.modelli import BaseNocobase, _fk, _i, _id, _Sistema

E = "/api/v1/energia/impianti"

if not hasattr(produzione, "Impianto"):

    class Impianto(_Sistema, BaseNocobase):
        """Tabella finta con le colonne del contratto usate dalla mappa."""

        __tablename__ = "energia_impianti"
        id: Mapped[int] = _id()
        sede_id: Mapped[int | None] = _fk("sedi", "Sede")
        codice: Mapped[str | None] = mapped_column(String(40), info=_i("Codice"))
        denominazione: Mapped[str | None] = mapped_column(String(200), info=_i("Denominazione"))
        tipo: Mapped[str] = mapped_column(String(30), info=_i("Tipo"))
        fv_tipologia: Mapped[str | None] = mapped_column(String(20), info=_i("Tipologia"))
        potenza_kw: Mapped[float | None] = mapped_column(Numeric(12, 3), info=_i("Potenza"))
        stato: Mapped[str] = mapped_column(String(20), info=_i("Stato"))
        geometria: Mapped[dict | None] = mapped_column(JSON, info=_i("Geometria"))

    produzione.Impianto = Impianto


class MappaImpiantiApi(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        asyncio.run(usa_ovunque(cls.url))
        asyncio.run(cls._prepara())
        if "energia_impianti" not in cls.app.blueprints:  # finché la riga non è in main.py
            from routers import energia_impianti

            cls.app.register_blueprint(energia_impianti.bp)

    @classmethod
    async def _prepara(cls):
        motore = create_async_engine(cls.url)
        async with motore.begin() as c:
            await c.run_sync(lambda x: produzione.Impianto.__table__.create(x, checkfirst=True))
            sedi = (await c.execute(text("SELECT id, latitudine, longitudine FROM sedi ORDER BY id"))).all()
            cls.sede = next(s for s in sedi if s[1] and s[2])
            cls.altra = next(s[0] for s in sedi if s[0] != cls.sede[0])
            await c.execute(text(f"UPDATE sedi SET latitudine=NULL, longitudine=NULL WHERE id={cls.altra}"))
            for id_, sede, tipo, tip, stato in ((1, cls.sede[0], "Fotovoltaico", None, "studio"),
                                                (2, cls.sede[0], "Cogenerazione", None, "esercizio"),
                                                (3, cls.altra, "Fotovoltaico", "terra", "progetto")):  # fmt: skip
                await c.execute(produzione.Impianto.__table__.insert().values(
                    id=id_, sede_id=sede, denominazione=f"Impianto {id_}", tipo=tipo, fv_tipologia=tip, stato=stato,
                    potenza_kw=50))
            await c.execute(produzione.Impianto.__table__.insert().values(
                id=4, sede_id=cls.sede[0], denominazione="Chiuso", tipo="Altro", stato="dismesso",
                valido_al=date(2020, 1, 1)))
        await motore.dispose()

    def _anello(self, lato=20.0):
        lat, lon = float(self.sede[1]), float(self.sede[2])
        kx, ky = GE.metri_per_grado(lat)
        return [[lon + a / kx, lat + b / ky] for a, b in ((0, 0), (lato, 0), (lato, lato), (0, lato))]

    def _scrivi(self, sql):
        async def fa():
            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                await c.execute(text(sql))
            await motore.dispose()

        asyncio.run(fa())

    def _put(self, c, id_, corpo, stato=200):
        r = c.put(f"{E}/{id_}/geometria", base_url=ENTE, json=corpo)
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def _elenco(self, c, **q):
        r = c.get(f"{E}/mappa", base_url=ENTE, query_string=q)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def test_disegno_salvataggio_cancellazione(self):
        c = self._client()
        d = self._elenco(c)
        self.assertEqual((len(d["impianti"]), d["da_disegnare"], d["modificabile"]), (3, 3, True))
        self.assertEqual({x["id"]: x["forma"] for x in d["impianti"]}, {1: "superfici", 2: "punto", 3: "superfici"})
        self.assertEqual([x["id"] for x in self._elenco(c, sede_id=self.altra)["impianti"]], [3])
        self.assertIsNone(self._elenco(c, sede_id=self.altra)["impianti"][0]["sede"]["lat"])
        self.assertEqual(c.get(f"{E}/mappa", base_url=ENTE, query_string={"sede_id": "x"}).status_code, 422)

        g = {"tipo": "superfici", "superfici": [{"anello": self._anello(), "quota_m": 9}]}
        self.assertIn("tetto, terra o pensilina", self._put(c, 1, {"geometria": g}, 422)["detail"])
        self._put(c, 1, {"geometria": g, "fv_tipologia": "balcone"}, 422)
        r = self._put(c, 1, {"geometria": g, "fv_tipologia": "tetto"})
        self.assertEqual((r["impianto"]["fv_tipologia"], r["impianto"]["geometria"]["area_m2"], r["avvisi"]), ("tetto", 400.0, []))
        self.assertIn("incrociano", self._put(c, 1, {"geometria": {"tipo": "superfici", "superfici": [
            {"anello": [self._anello()[i] for i in (0, 2, 1, 3)], "quota_m": 9}]}}, 422)["detail"])
        self._put(c, 1, {"geometria": {"tipo": "punto", "lon": 12, "lat": 42}}, 422)
        lat, lon = float(self.sede[1]), float(self.sede[2])
        self._put(c, 2, {"geometria": {"tipo": "punto", "lon": lon + 0.05, "lat": lat}}, 422)  # oltre 2 km
        r = self._put(c, 2, {"geometria": {"tipo": "punto", "lon": lon, "lat": lat, "livello": "interrato"}, "fv_tipologia": "terra"})
        self.assertEqual((r["impianto"]["geometria"]["livello"], r["impianto"]["fv_tipologia"]), ("interrato", None))
        self.assertIn("non ha coordinate", self._put(c, 3, {"geometria": g})["avvisi"][0])  # sede senza punto
        self._put(c, 4, {"geometria": g}, 404)  # riga chiusa
        self._put(c, 99, {"geometria": g}, 404)
        self._put(c, 1, ["x"], 422)

        d = self._elenco(c)  # riletti dal database
        self.assertEqual(d["da_disegnare"], 0)
        self.assertEqual(next(x for x in d["impianti"] if x["id"] == 1)["geometria"]["area_m2"], 400.0)
        righe = self._sql("SELECT modificato_da, geometria FROM energia_impianti WHERE id=1")
        self.assertEqual((righe[0][0], json.loads(righe[0][1])["superfici"][0]["altezza_m"]), ("tecnico", 0.3))
        azioni = self._sql("SELECT azione FROM audit_log WHERE entita='energia_impianti' ORDER BY id")
        self.assertEqual([a[0] for a in azioni], ["DISEGNATO"] * 3)

        # «Mostra»: si legge, non si scrive
        self._scrivi("UPDATE gruppo_voci SET permesso='mostra' WHERE voce='energia.autoproduzione'")
        try:
            self.assertFalse(self._elenco(c)["modificabile"])
            self._put(c, 1, {"geometria": g}, 403)
            self.assertEqual(c.delete(f"{E}/1/geometria", base_url=ENTE).status_code, 403)
        finally:
            self._scrivi("UPDATE gruppo_voci SET permesso='usa' WHERE voce='energia.autoproduzione'")
        self.assertEqual(self.app.test_client().get(f"{E}/mappa", base_url=ENTE).status_code, 401)

        for _ in range(2):  # la seconda volta non fa niente
            self.assertEqual(c.delete(f"{E}/1/geometria", base_url=ENTE).status_code, 200)
        self.assertIsNone(self._sql("SELECT geometria FROM energia_impianti WHERE id=1")[0][0])  # NULL, non «null»
        self.assertEqual(self._elenco(c)["da_disegnare"], 1)

    def test_potenza_confermata_e_impianto_nuovo(self):
        c = self._client()
        g = {"tipo": "superfici", "superfici": [{"anello": self._anello(), "quota_m": 9, "posa": "aderente", "inclinazione": 60, "azimut": 90}]}
        # la potenza stimata si restituisce soltanto; in archivio va quella confermata
        r = self._put(c, 1, {"geometria": g, "fv_tipologia": "tetto"})["impianto"]
        self.assertEqual((r["potenza_kw"], r["stima_kw"], r["geometria"]["area_moduli_m2"]), (50.0, 160.0, 800.0))
        r = self._put(c, 1, {"geometria": g, "fv_tipologia": "tetto", "potenza_kw": "155,5"})["impianto"]
        self.assertEqual(r["potenza_kw"], 155.5)
        d = json.loads(self._sql("SELECT dettaglio FROM audit_log WHERE entita='energia_impianti' ORDER BY id DESC LIMIT 1")[0][0])
        self.assertEqual((d["potenza_kw"], d["potenza_precedente"]), (155.5, 50.0))
        self._put(c, 1, {"geometria": g, "potenza_kw": -3}, 409)
        self._put(c, 1, {"geometria": g, "potenza_kw": "tanta"}, 422)

        def nuovo(atteso=201, **dati):
            r = c.post(f"{E}/disegna", base_url=ENTE, json={
                "tipo": "Fotovoltaico", "fv_tipologia": "tetto", "sede_id": self.sede[0], "denominazione": "FV nuovo",
                "potenza_kw": 80, "geometria": g, **dati})
            self.assertEqual(r.status_code, atteso, r.get_data(as_text=True))
            return r.get_json()

        prima = self._sql("SELECT COUNT(*) FROM energia_impianti")[0][0]
        for dati, codice, testo in (({"denominazione": " "}, 422, "nome"), ({"sede_id": None}, 422, "sede"), ({"sede_id": 9999}, 422, "Sede"),
                                    ({"tipo": "Eolico"}, 422, "ammessi"), ({"fv_tipologia": None}, 422, "tetto, terra"),
                                    ({"potenza_kw": -1}, 409, "negativa"), ({"geometria": {"tipo": "punto"}}, 422, "superficie")):  # fmt: skip
            self.assertIn(testo, nuovo(codice, **dati)["detail"])
        self.assertEqual(self._sql("SELECT COUNT(*) FROM energia_impianti")[0][0], prima)
        try:
            i = nuovo()["impianto"]
            self.assertEqual((i["stato"], i["potenza_kw"], i["fv_tipologia"], i["geometria"]["area_m2"], i["sede"]["id"]),
                             ("studio", 80.0, "tetto", 400.0, self.sede[0]))
            riga = self._sql(f"SELECT creato_da, origine FROM energia_impianti WHERE id={i['id']}")[0]
            self.assertEqual(tuple(riga), ("tecnico", "aura"))
            self.assertEqual(self._sql("SELECT azione, entita_id FROM audit_log ORDER BY id DESC LIMIT 1")[0], ("CREATO_DALLA_MAPPA", str(i["id"])))
            # solare termico: la potenza confermata è quella termica; cogenerazione: un punto, anche senza potenza
            i = nuovo(tipo="Solare termico", fv_tipologia=None, potenza_kw=30, stato="esercizio")["impianto"]
            self.assertEqual((i["potenza_kw"], i["stima_kw"], i["stato"]), (30.0, None, "esercizio"))
            self.assertEqual(self._sql(f"SELECT potenza_kw, potenza_termica_kw FROM energia_impianti WHERE id={i['id']}")[0], (None, 30))
            punto = {"tipo": "punto", "lon": float(self.sede[2]), "lat": float(self.sede[1]), "livello": "terra"}
            i = nuovo(tipo="Cogenerazione", potenza_kw=None, geometria=punto)["impianto"]
            self.assertEqual((i["potenza_kw"], i["fv_tipologia"], i["forma"]), (None, None, "punto"))
            self._scrivi("UPDATE gruppo_voci SET permesso='mostra' WHERE voce='energia.autoproduzione'")
            nuovo(403)
        finally:
            self._scrivi("UPDATE gruppo_voci SET permesso='usa' WHERE voce='energia.autoproduzione'")
            self._scrivi("DELETE FROM energia_impianti WHERE id > 4")
            self._scrivi("UPDATE energia_impianti SET geometria=NULL, potenza_kw=50, fv_tipologia=NULL WHERE id=1")
            self._scrivi("DELETE FROM audit_log WHERE entita='energia_impianti'")


if __name__ == "__main__":
    unittest.main()
