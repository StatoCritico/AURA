"""Strategia antincendio (23/12/2026): migrazione 0190 e modelli, scadenze e superficie adeguata, incoerenze, fabbisogno,
modello Excel. Dati inventati."""

from __future__ import annotations

import re
import unittest
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from sqlalchemy import JSON, Boolean, Date, DateTime, Numeric, String, Text

from common.prevenzione_incendi import adeguamento_calcoli as AC
from common.prevenzione_incendi import fabbisogno as FB
from common.prevenzione_incendi import importa as I
from common.prevenzione_incendi import strategia as S

SQL = Path(__file__).resolve().parents[2] / "deploy" / "k8s" / "sql" / "0190_strategia_antincendio.sql"
OGGI = date(2026, 12, 23)


def scadenze_legge() -> list[dict]:
    """Le righe che la 0190 inserisce in pi_scadenze_legge."""
    righe = re.findall(
        r"^\s+\('((?:[^']|'')*)', '((?:[^']|'')*)', (\d), '((?:[^']|'')*)', (NULL|\d+), '([\d-]+)', (?:NULL|'[\d-]+'), '(?:[^']|'')*', (\d)",
        SQL.read_text(encoding="utf-8"), re.M)  # fmt: skip
    return [{"tipologia": t, "percorso": p, "step": int(n), "requisito": r, "percentuale": None if q == "NULL" else int(q),
             "scadenza": date.fromisoformat(d), "da_verificare": v == "1"} for t, p, n, r, q, d, v in righe]  # fmt: skip


LEGGE = scadenze_legge()


def struttura(**k) -> dict:
    return {"id": 1, "sede_id": 1, "denominazione": "Ospedale Nord", "tipologia": S.OSPEDALE, "percorso": "Per punti",
            "stato": "Non allineata", "step_raggiunto": 1, **k}  # fmt: skip


class Migrazione(unittest.TestCase):
    def test_colonne_della_0190_e_dei_modelli(self):
        testo = SQL.read_text(encoding="utf-8")
        tabelle = dict(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\) ENGINE", testo, re.S))
        self.assertEqual(set(tabelle), set(S.TABELLE))
        tipi = {"BIGINT": "intero", "INT": "intero", "SMALLINT": "intero", "TINYINT": "booleano", "DATE": "data",
                "DATETIME": "dataora", "TEXT": "testo_lungo", "JSON": "json"}  # fmt: skip

        def tipo(c) -> str:
            t = c.type
            for classe, nome in ((Boolean, "booleano"), (DateTime, "dataora"), (Date, "data"), (Text, "testo_lungo"), (JSON, "json")):
                if isinstance(t, classe):
                    return nome
            if isinstance(t, Numeric):
                return f"DECIMAL({t.precision},{t.scale})"
            return f"testo({t.length})" if isinstance(t, String) else "intero"

        for nome, corpo in tabelle.items():
            colonne = {}
            for riga in corpo.split("\n"):
                m = re.match(r"\s+(\w+) (BIGINT|INT|SMALLINT|TINYINT|DATETIME|DATE|TEXT|JSON|(?:VARCHAR|CHAR|DECIMAL)\([\d,]+\))(.*)", riga)
                if m and m[1] not in ("KEY", "PRIMARY", "CONSTRAINT"):
                    t = re.sub(r"(?:VARCHAR|CHAR)\((\d+)\)", r"testo(\1)", tipi.get(m[2], m[2]))
                    colonne[m[1]] = (t, " NOT NULL" not in m[3])
            modello = {c.name: (tipo(c), bool(c.nullable)) for c in S.TABELLE[nome].modello.__table__.columns}
            self.assertEqual(colonne, modello, nome)

    def test_scadenze_di_legge(self):
        self.assertEqual(len(LEGGE), 12)
        self.assertLessEqual({r["tipologia"] for r in LEGGE}, set(S.TIPOLOGIE))
        self.assertEqual({r["percorso"] for r in LEGGE}, {AC.TUTTI, S.ANTE_2015})


class Adeguamento(unittest.TestCase):
    def test_scadenze_del_percorso(self):
        s = struttura(step_raggiunto=2)
        self.assertEqual([x["step"] for x in AC.scadenze_di(s, LEGGE)], [1, 2, 3, 4])
        self.assertEqual(AC.prossima(s, LEGGE, OGGI)["scadenza"], date(2027, 4, 24))
        self.assertEqual(AC.scadute_non_raggiunte(s, LEGGE, OGGI), [])
        self.assertEqual([x["step"] for x in AC.scadute_non_raggiunte(struttura(), LEGGE, OGGI)], [2])
        # progetto ante 2015: le sue righe; l'adempimento dell'art. 5 si chiude con la SCIA finale
        ante = struttura(percorso=S.ANTE_2015)
        self.assertEqual([x["step"] for x in AC.scadenze_di(ante, LEGGE)], [5, 4])
        self.assertEqual(AC.prossima(ante, LEGGE, OGGI)["step"], 5)
        self.assertEqual(AC.prossima({**ante, "data_scia_finale": date(2026, 5, 1)}, LEGGE, OGGI)["step"], 4)
        # un ambulatorio con quel percorso non ha righe sue: valgono le «Tutti»
        self.assertEqual(len(AC.scadenze_di(struttura(tipologia=S.AMB_GRANDE, percorso=S.ANTE_2015), LEGGE)), 3)
        self.assertEqual(AC.scadenze_di(struttura(tipologia=S.ALTRA), LEGGE), [])
        self.assertEqual(AC.scadenze_di(struttura(stato="Non soggetta"), LEGGE), [])
        self.assertIsNone(AC.prossima(struttura(stato="Adeguata", step_raggiunto=None), LEGGE, OGGI))
        # il giorno della scadenza non è ancora scaduta
        self.assertEqual(AC.prossima(s, LEGGE, date(2027, 4, 24))["step"], 3)
        self.assertEqual(AC.scadute_non_raggiunte(struttura(step_raggiunto=None), LEGGE, OGGI), [])

    def test_percentuale(self):
        lotti = [{"nome": "A", "superficie_mq": 300, "adeguato": True}, {"nome": "B", "superficie_mq": 700, "adeguato": False}]
        self.assertEqual(AC.percentuale_adeguata(struttura(), lotti), Decimal("30.00"))
        self.assertEqual(AC.percentuale_adeguata(struttura(superficie_mq=Decimal(1500)), lotti), Decimal("20.00"))
        self.assertEqual(AC.percentuale_adeguata(struttura(superficie_mq=500), lotti), Decimal("30.00"))  # mai oltre il 100%
        self.assertEqual(AC.percentuale_adeguata(struttura(percentuale=Decimal(55)), lotti), Decimal(55))
        self.assertIsNone(AC.percentuale_adeguata(struttura(), []))
        self.assertIsNone(AC.percentuale_adeguata(struttura(), [{"nome": "A", "superficie_mq": None, "adeguato": True}]))
        # le righe chiuse non contano
        self.assertEqual(AC.percentuale_adeguata(struttura(), [*lotti, {"nome": "C", "superficie_mq": 999, "adeguato": True,
                                                                        "valido_al": OGGI}]), Decimal("30.00"))  # fmt: skip

    def _codici(self, s, **k) -> set[str]:
        return {x["codice"] for x in AC.incoerenze(s, scadenze_legge=LEGGE, oggi=OGGI, **k)}

    def test_incoerenze(self):
        self.assertEqual(self._codici(struttura()), set())
        adeguata = struttura(stato="Adeguata", step_raggiunto=4)
        self.assertEqual(self._codici(adeguata), {"adeguata_senza_scia"})
        self.assertEqual(self._codici({**adeguata, "data_scia_finale": OGGI}), set())
        cpi = {"sede_id": 1, "numero": 68, "stato": "attiva", "tipo_permesso": "CPI"}
        self.assertEqual(self._codici(adeguata, attivita=[cpi]), set())
        # il CPI della sola centrale termica, quello cessato o di un'altra sede non bastano
        for altra in ({**cpi, "numero": 74}, {**cpi, "stato": "cessata"}, {**cpi, "sede_id": 2}):
            self.assertEqual(self._codici(adeguata, attivita=[altra]), {"adeguata_senza_scia"})
        self.assertEqual(self._codici({**adeguata, "tipologia": S.ALTRA}, attivita=[{**cpi, "numero": 74}]), set())
        self.assertEqual(self._codici(struttura(stato="Allineata")), {"allineata_step_scaduto"})
        self.assertEqual(self._codici(struttura(stato="Allineata", step_raggiunto=2)), set())
        self.assertEqual(self._codici(struttura(stato="Allineata", step_raggiunto=None)), {"step_mancante"})
        lotti = [{"nome": "A", "superficie_mq": 200, "adeguato": True}, {"nome": "B", "superficie_mq": 800, "adeguato": False}]
        self.assertEqual(self._codici(struttura(percorso="Per lotti", step_raggiunto=2), lotti=lotti), {"percentuale_insufficiente"})
        self.assertEqual(self._codici(struttura(posti_letto=20)), {"pochi_posti_letto"})
        self.assertEqual(self._codici(struttura(), posti_letto_sede=25), {"pochi_posti_letto"})
        self.assertEqual(self._codici(struttura(posti_letto=26), posti_letto_sede=5), set())
        self.assertEqual(self._codici(struttura(tipologia=S.AMB_PICCOLO, superficie_mq=1000.5, step_raggiunto=3)), {"tipologia_superficie"})
        self.assertEqual(self._codici(struttura(tipologia=S.AMB_PICCOLO, superficie_mq=1000, step_raggiunto=3)), set())
        self.assertEqual(self._codici(struttura(tipologia=S.AMB_GRANDE, superficie_mq=400, step_raggiunto=3)), {"ambulatorio_piccolo"})


class Fabbisogno(unittest.TestCase):
    def test_somme_e_confronto(self):
        strutture = [
            struttura(id=1), struttura(id=2, sede_id=2, denominazione="Ospedale Sud", percorso=S.ANTE_2015),
            struttura(id=3, sede_id=3, denominazione="Poliambulatorio Est", tipologia=S.AMB_GRANDE),
            struttura(id=4, sede_id=9, denominazione="Magazzino", tipologia=S.ALTRA), struttura(id=5, valido_al=OGGI),
        ]  # fmt: skip

        def i(n, sid, importo, step=None, **k):
            return {"id": n, "struttura_id": sid, "descrizione": f"Lavori {n}", "importo": importo, "step": step,
                    "stato": "Programmato", "compreso_altrove": False, **k}  # fmt: skip

        interventi = [
            i(1, 1, Decimal("100.50"), 3), i(2, 1, 200), i(3, 2, 1000), i(4, 2, 50, 3), i(5, 3, 30), i(6, 4, 7),
            i(7, 1, 9999, 3, stato="Completato"), i(8, 1, 9999, 3, compreso_altrove=True), i(9, 1, None, 3),
            i(10, 5, 9999), i(11, 1, 9999, 3, valido_al=OGGI),
        ]  # fmt: skip
        stime = [
            {"id": 1, "anno": 2025, "voce": "Terzo step", "tipologia": "Ospedali", "step": 3, "importo": 90},
            {"id": 2, "anno": 2025, "voce": "Quarto step", "tipologia": "Ospedali", "step": 4, "importo": 2000},
            {"id": 3, "anno": 2025, "voce": "Territorio", "tipologia": "Territorio", "step": None, "importo": 30},
            {"id": 4, "anno": 2024, "voce": "Vecchia", "tipologia": "Ospedali", "step": 3, "importo": 1},
        ]
        r = FB.calcola(strutture, interventi, stime, LEGGE, {1: {"numero": 1, "nome": "Nord"}, 2: {"numero": 1, "nome": "Nord"},
                                                            3: {"numero": 2, "nome": "Est"}}, OGGI)  # fmt: skip
        t = r["totali"]
        self.assertEqual((t["ospedali"], t["territorio"], t["totale"], t["interventi"], t["senza_importo"]),
                         (Decimal("1350.50"), 37, Decimal("1387.50"), 7, 1))  # fmt: skip
        self.assertEqual([(x["scadenza"], x["totale"], x["step"], x["scaduta"]) for x in r["per_scadenza"]], [
            (date(2023, 4, 24), 30, [3], True), (date(2027, 4, 24), Decimal("100.50"), [3], False),
            (date(2029, 4, 24), 1250, [4], False), (None, 7, [], False)])  # fmt: skip
        self.assertEqual([(x["ambito"], x["totale"]) for x in r["per_ambito"]],
                         [("Nord", Decimal("1350.50")), ("Est", 30), (FB.SENZA_AMBITO, 7)])  # fmt: skip
        self.assertEqual(r["per_struttura"][0]["per_scadenza"], [{"scadenza": date(2027, 4, 24), "importo": Decimal("100.50")},
                                                                 {"scadenza": date(2029, 4, 24), "importo": 200}])  # fmt: skip
        self.assertEqual(sum(x["totale"] for x in r["per_struttura"]), t["totale"])
        self.assertEqual([x["id"] for x in r["senza_importo"]], [9])
        self.assertEqual([x["id"] for x in r["compresi_altrove"]], [8])
        self.assertEqual({x["id"]: x["differenza"] for x in r["stime"]}, {1: Decimal("10.50"), 2: -750, 3: 7, 4: None})
        self.assertEqual(FB.per_json(r)["per_scadenza"][1]["scadenza"], "2027-04-24")


class ModelloExcel(unittest.TestCase):
    def test_fogli_titoli_e_valori(self):
        import openpyxl

        libro = openpyxl.load_workbook(BytesIO(I.modello_xlsx()))
        self.assertEqual(libro.sheetnames, [I.LEGGIMI, *[f.nome for f in I.FOGLI], I.VALORI])
        for f in I.FOGLI:
            titoli = [c.value.replace(" *", "") for c in libro[f.nome][1]]
            self.assertEqual(titoli, [c.titolo for c in I.colonne(f)])
            self.assertEqual(len(titoli), len(set(titoli)), f.nome)
        ammessi = [[c.value for c in col if c.value] for col in libro[I.VALORI].columns]
        self.assertIn(["Strutture: Stato", *S.STATI], ammessi)
        # il modello vuoto non ha righe da importare
        self.assertEqual(I.leggi({n: [[c.value for c in r] for r in libro[n].rows] for n in libro.sheetnames}).fogli, [])

    def test_ogni_tabella_modificabile_ha_il_suo_foglio(self):
        self.assertEqual({f.tabella for f in I.FOGLI}, set(S.TABELLE) - {"pi_scadenze_legge"} | {"sedi_attivita_pi"})


if __name__ == "__main__":
    unittest.main()
