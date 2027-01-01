"""File .ics delle scadenze: formato (RFC 5545), eventi delle aree, collegamenti.
    python -m unittest common.tests.test_calendario"""

import re
import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace as N

from common import calendario as C

RADICE = Path(__file__).resolve().parents[2]
ORA = datetime(2026, 6, 1, 8, 0, tzinfo=UTC)
A = "https://aura.example.it"


def leggi(contenuto: bytes) -> list[dict[str, list[str]]]:
    """Gli eventi del file, con le righe ricomposte: {PROPRIETÀ;PARAMETRI: [valori]}."""
    testo = contenuto.decode().replace("\r\n ", "")
    eventi = []
    for blocco in testo.split("\r\nBEGIN:VEVENT\r\n")[1:]:
        e: dict[str, list[str]] = {}
        for riga in blocco.split("\r\nEND:VEVENT\r\n")[0].strip().split("\r\n"):
            nome, _, valore = riga.partition(":")
            e.setdefault(nome, []).append(valore)
        eventi.append(e)
    return eventi


def evento(**k) -> C.Evento:
    return C.Evento(**{"uid": "x-1", "data": date(2026, 6, 30), "titolo": "Prova", "categoria": "contratti", **k})


class Formato(unittest.TestCase):
    def test_file(self):
        f = C.ics([evento()], "ente.aura", [7], ORA)
        self.assertTrue(f.startswith(b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n") and f.endswith(b"END:VCALENDAR\r\n"))
        self.assertNotIn(b"\n", f.replace(b"\r\n", b""))
        e = leggi(f)[0]
        self.assertEqual((e["UID"], e["DTSTART;VALUE=DATE"], e["DTEND;VALUE=DATE"], e["DTSTAMP"]), (["x-1@ente.aura"], ["20260630"], ["20260701"], ["20260601T080000Z"]))
        self.assertEqual((e["BEGIN"], e["TRIGGER"], e["ACTION"]), (["VALARM"], ["-P6DT15H"], ["DISPLAY"]))
        self.assertEqual(leggi(C.ics([], "e", adesso=ORA)), [])

    def test_promemoria(self):
        def trigger(*g):
            return leggi(C.ics([evento()], "e", g, ORA))[0].get("TRIGGER")

        self.assertEqual(trigger(0), ["PT9H"])
        self.assertEqual(trigger(1), ["-PT15H"])  # la vigilia alle 9
        self.assertEqual(trigger(1, 30, 1), ["-P29DT15H", "-PT15H"])
        self.assertIsNone(trigger())

    def test_righe_a_75_ottetti(self):
        titolo = "Perché l’impianto è già «scaduto»: àèìòù € 😀 " * 9
        f = C.ics([evento(titolo=titolo, dettaglio="x" * 400)], "e", adesso=ORA)
        for riga in f.split(b"\r\n"):
            self.assertLessEqual(len(riga), 75)
            riga.decode()  # nessun carattere spezzato
        self.assertEqual(leggi(f)[0]["SUMMARY"], [titolo])
        self.assertEqual(C.piega("a" * 75), "a" * 75)
        self.assertEqual(C.piega("a" * 76), "a" * 75 + "\r\n a")

    def test_caratteri_speciali(self):
        self.assertEqual(C.testo("a;b,c\\d\r\ne\x00f\rg"), "a\\;b\\,c\\\\d\\nef\\ng")
        # un titolo non può aggiungere righe al file
        f = C.ics([evento(titolo="x\r\nEND:VEVENT\r\nBEGIN:VEVENT")], "e", adesso=ORA)
        self.assertEqual(len(leggi(f)), 1)

    def test_uid(self):
        a, b = (leggi(C.ics([evento(data=g)], "e", adesso=ORA))[0] for g in (date(2026, 6, 30), date(2026, 7, 30)))
        self.assertEqual(a["UID"], b["UID"])  # la data cambia, l'evento è lo stesso
        dopo = leggi(C.ics([evento()], "e", adesso=ORA.replace(hour=9)))[0]
        self.assertGreater(int(dopo["SEQUENCE"][0]), int(a["SEQUENCE"][0]))
        u = [e["UID"][0] for e in leggi(C.ics([evento(), evento()], "e", adesso=ORA))]
        self.assertEqual(len(set(u)), 2)


class Aree(unittest.TestCase):
    def test_affitti(self):
        riga = {"tipo": "Aggiornamento ISTAT", "soggetto": "Bar Prova", "sede": "1ABC", "dettaglio": "", "scheda": "attive", "tabella": "affitti_attive", "id": 3}
        e = C.affitti([riga | {"data": date(2026, 1, 1)}, riga | {"data": date(2027, 1, 1)}, riga | {"data": date(2026, 1, 1), "tipo": "Fine del contratto"}], A)
        self.assertEqual([x.uid for x in e], ["affitti-attive-3-aggiornamento-istat-2026", "affitti-attive-3-aggiornamento-istat-2027", "affitti-attive-3-fine-del-contratto"])
        self.assertEqual(e[0].url, f"{A}/vai/affitti/locazioni-attive/contratti")
        self.assertEqual(e[0].titolo, "Aggiornamento ISTAT: 1ABC")
        asta = C.affitti([riga | {"data": date(2026, 1, 1), "tipo": "Stipula del contratto", "scheda": "aste", "tabella": "affitti_aste", "dettaglio": "Mario Prova"}], A)
        self.assertNotIn("Prova", leggi(C.ics(e + asta, "e", adesso=ORA)).__repr__())

    def test_fatture(self):
        f = N(id="f1", numero="12", fornitore="Impresa Prova", data_scadenza=date(2026, 7, 1))
        e = C.fatture([{"f": f, "contratti": [{"codice": "26L01"}], "resta": Decimal("1234.5")}, {"f": N(id="f2", data_scadenza=None), "contratti": [], "resta": None}], None)
        self.assertEqual(len(e), 1)
        self.assertIn("1.234,50 euro", e[0].dettaglio)
        self.assertIsNone(e[0].url)
        self.assertIn("In AURA: Contabilità → Fatture", leggi(C.ics(e, "e", adesso=ORA))[0]["DESCRIPTION"][0])

    def test_antincendio_e_manutenzione(self):
        a = {"id": 1, "prossimo_rinnovo": "2026-08-01", "sede": "1ABC", "codice": "68.3.B", "descrizione": None, "attivita": "Ospedali"}
        s, legge = {"id": 2, "scadenza": "2026-08-02", "struttura": "Nord"}, {"id": 3, "scadenza": "2026-08-03", "tipologia": "Ricovero", "step": 2, "requisito": None, "norma": "D.M. 19/3/2015", "da_verificare": True}
        e = C.antincendio([a], [s], [legge], A)
        self.assertEqual([x.data.day for x in e], [1, 2, 3])
        self.assertIn("Da verificare", e[2].dettaglio)
        m = C.manutenzione([{"tabella": "asc", "id": 5, "scadenza": "2026-09-01", "registro": "Ascensori", "etichetta": "M1", "sede": "1ABC", "padiglione": None, "che_cosa": "Verifica"}], A)
        self.assertEqual((m[0].titolo, m[0].dettaglio), ("Ascensori: M1", "1ABC\nVerifica"))
        self.assertEqual([x.data.day for x in C.nel_periodo(e, date(2026, 8, 2), date(2026, 8, 2))], [2])

    def test_gli_indirizzi_esistono(self):
        """Ogni pagina usata qui è fra quelle che il test dell'app ha aperto davvero."""
        elenco = set(re.findall(r"^- `(/vai/[^`]+)`", (RADICE / "progettazione/aura_collegamenti.md").read_text("utf-8"), re.M))
        from common import collegamenti

        pagine = [("affitti", *x) for x in C._SCHEDE_AFFITTI.values()] + [("contratti", "Contratti", x) for x in ("Diretti", *C._FAMIGLIE.values())]
        for parti in re.findall(r"pagina\(indirizzo, ([^)]*)\)", (RADICE / "common/calendario.py").read_text("utf-8")):
            if "*" not in parti and ", f," not in parti:
                pagine.append(tuple(re.findall(r'"([^"]+)"', parti)))
        self.assertGreater(len(pagine), 12)
        for p in pagine:
            with self.subTest(pagina=p):
                self.assertTrue(collegamenti.percorso(*p) in elenco | {"/vai/procedimento/esecuzione/verbali-e-ordini"}, p)


if __name__ == "__main__":
    unittest.main()
