"""Prev. incendi via HTTP: albero dell'adeguamento sul campione in SQLite.

    cd api/tests && python test_prevenzione_albero_api.py
"""

from __future__ import annotations

import unittest

from test_prevenzione_incendi_api import P, PI, PrevenzioneIncendiApi as _Base  # prepara anche i percorsi

from sqlalchemy import event
from sqlalchemy.engine import Engine
from test_patrimonio_api import ENTE

ALBERO = f"{PI}/adeguamento/albero"


class AlberoApi(_Base):
    test_attivita_pratiche_riepilogo_scadenze = None  # prove dell'altra area
    test_senza_login = None

    def _query(self, c, **k):
        """Risposta e numero di SELECT."""
        n = []

        def conta(conn, cursor, statement, *a):
            n.append(statement)

        event.listen(Engine, "before_cursor_execute", conta)
        try:
            r = self._ok(c.get(ALBERO, base_url=ENTE, query_string=k))
        finally:
            event.remove(Engine, "before_cursor_execute", conta)
        return r, len(n)

    def test_albero(self):
        c = self._client()
        self.assertEqual(self._ok(c.get(ALBERO, base_url=ENTE))["ambiti"], [])
        righe = self._ok(c.get(P + "/sedi", base_url=ENTE))
        sedi = [s for s in (righe.get("righe") or righe.get("items")) if s["tipo"] == "edificio" and not s["dismessa"]]
        voci = self._ok(c.get(P + "/pi_attivita", base_url=ENTE))
        ids = {r["codice"]: r["id"] for r in (voci.get("righe") or voci.get("items"))}
        a, b = sedi[0]["id"], sedi[1]["id"]
        for sede, codice, scia in ((a, "68.3.B", "2010-05-10"), (a, "74.1.A", None)):
            self._ok(c.post(P + "/sedi_attivita_pi", base_url=ENTE, json={
                "sede_id": sede, "attivita_id": ids[codice], "data_scia": scia}), 201)  # fmt: skip
        s1 = self._ok(c.post(P + "/pi_strutture", base_url=ENTE, json={
            "sede_id": a, "denominazione": "Ospedale Nord", "tipologia": "Oltre 25 posti letto", "stato": "Adeguata",
            "percorso": "Per lotti", "nel_documento": True}), 201)  # fmt: skip
        self._ok(c.post(P + "/pi_lotti", base_url=ENTE, json={
            "struttura_id": s1["id"], "nome": "Lotto 1", "superficie_mq": 300, "adeguato": True}), 201)  # fmt: skip
        self._ok(c.post(P + "/pi_lotti", base_url=ENTE, json={
            "struttura_id": s1["id"], "nome": "Lotto 2", "superficie_mq": 700, "adeguato": False}), 201)  # fmt: skip
        d, prima = self._query(c)
        self.assertEqual(d["totali"], {"sedi": 1, "sanitarie": {"totale": 1, "stati": {"scaduta": 1}},
                                       "altre": {"totale": 1, "stati": {"senza_data": 1}}})  # fmt: skip
        s = d["ambiti"][0]["sedi"][0]["strutture"][0]
        self.assertEqual((s["percentuale"], s["stato_dichiarato"], s["attivita"]["codice"]), (30.0, "Adeguata", "68.3.B"))
        self.assertTrue(any("lotti ancora da adeguare: Lotto 2" in m for m in s["avvisi"]), s["avvisi"])
        # altre righe: le stesse letture
        self._ok(c.post(P + "/pi_strutture", base_url=ENTE, json={
            "sede_id": b, "denominazione": "Ambulatorio Est", "tipologia": "Ambulatorio oltre 1000 m²", "stato": "Non allineata",
            "nel_documento": True}), 201)  # fmt: skip
        d, dopo = self._query(c)
        self.assertEqual((d["totali"]["sedi"], d["totali"]["sanitarie"]["totale"]), (2, 2))
        self.assertEqual(prima, dopo)
        self.assertGreaterEqual(self._query(c, tutte=1)[0]["totali"]["sedi"], len(sedi))

    def test_permesso(self):
        self.assertEqual(self.app.test_client().get(ALBERO, base_url=ENTE).status_code, 401)


del _Base

if __name__ == "__main__":
    unittest.main()
