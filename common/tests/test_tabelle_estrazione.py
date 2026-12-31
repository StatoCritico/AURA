"""Tabelle di estrazione: valori tipizzati, frase ritrovata nel documento, brani dei documenti lunghi, Excel con le fonti e per il registro.
    python -m unittest common.tests.test_tabelle_estrazione
"""

from __future__ import annotations

import io
import re
import unittest
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

from common import letture as L
from common.controllo_firma.modelli import ControlloFirma
from common.linee_guida.modelli import LineaGuida, Revisione, VersioneLinea
from common.tabelle_estrazione import colonne as C
from common.tabelle_estrazione import foglio
from common.tabelle_estrazione.modelli import Cella, ModelloColonne, Riga, Tabella
from common.tabelle_estrazione.valori import Risposta, interpreta, valuta

RADICE = Path(__file__).resolve().parents[2]
POLIZZA = "Polizza n. 12345\nGarante: Compagnia Esempio Assicurazioni S.p.A.\n\nLa somma garantita è di euro 15.000,00.\nScadenza: 31 dicembre 2027."
PAGINE = [{"pagina": 1, "inizio": 0, "fine": 66}, {"pagina": 2, "inizio": 66, "fine": len(POLIZZA)}]


def _col(tipo, *opzioni):
    return {"id": "c", "titolo": "T", "domanda": "D?", "tipo": tipo, "opzioni": list(opzioni)}


class Valori(unittest.TestCase):
    def test_interpreta(self):
        for tipo, scritto, atteso in (
            ("importo", "€ 1.234.567,8", "1234567.80"), ("importo", "15.000", "15000.00"), ("importo", "1234.56", "1234.56"),
            ("data", "4 maggio 2026", "2026-05-04"), ("data", "1° marzo 2026", "2026-03-01"), ("data", "04/05/26", "2026-05-04"),
            ("si_no", "Sì, rinuncia", "si"), ("si_no", "No", "no"), ("testo", "  a \n b ", "a b"), ("testo", "", None),
        ):  # fmt: skip
            self.assertEqual(interpreta(tipo, scritto), atteso, scritto)
        self.assertEqual(interpreta("scelta", "Definitiva.", ["definitiva", "altra"]), "definitiva")
        for tipo, scritto in (("importo", "da 10 a 20 euro"), ("data", "31/02/2026"), ("si_no", "forse"), ("scelta", "x")):
            with self.assertRaises(ValueError):
                interpreta(tipo, scritto, ["a"])

    def test_importi_e_date_nel_testo(self):
        t = "Il 12/05/2026 si impegnano € 1.000,00 oltre a 220,00 euro (art. 50, comma 1) per 36 mesi, totale 1.220,00."
        self.assertEqual([p.valore for p in L.importi_nel_testo(t)], [Decimal("1000.00"), Decimal("220.00"), Decimal("1220.00")])
        self.assertEqual([p.valore.isoformat() for p in L.date_nel_testo(t)], ["2026-05-12"])

    def test_cella_verificata_con_pagina(self):
        x = valuta(_col("importo"), Risposta(presente=True, valore="15.000,00", frase="la somma garantita è di euro 15.000,00"), POLIZZA, PAGINE, True)
        self.assertEqual((x["esito"], x["valore"], x["pagina"]), ("verificata", "15000.00", 2))
        self.assertEqual(POLIZZA[x["inizio"] : x["fine"]], "La somma garantita è di euro 15.000,00")

    def test_senza_frase_mai_verificata(self):
        inventata = Risposta(presente=True, valore="20.000,00", frase="La somma garantita è di euro 20.000,00")
        x = valuta(_col("importo"), inventata, POLIZZA, PAGINE, True)
        self.assertEqual((x["esito"], x["frase"]), ("da_controllare", None))
        x = valuta(_col("importo"), Risposta(presente=True, valore="20.000,00", frase="La somma garantita è di euro 15.000,00"), POLIZZA, PAGINE, True)
        self.assertEqual((x["esito"], x["motivo"]), ("da_controllare", "Il valore non compare nella frase indicata"))
        x = valuta(_col("testo"), Risposta(presente=True, valore="Banca X"), POLIZZA, PAGINE, True)
        self.assertEqual((x["esito"], x["valore"]), ("vuota", None))
        x = valuta(_col("si_no"), Risposta(presente=True, valore="no"), POLIZZA, PAGINE, True)
        self.assertEqual(x["esito"], "da_controllare")
        self.assertEqual(valuta(_col("testo"), Risposta(presente=False), POLIZZA, PAGINE, True)["esito"], "vuota")
        self.assertEqual(valuta(_col("testo"), Risposta(presente=False), POLIZZA, PAGINE, False)["esito"], "da_controllare")  # letto in parte

    def test_brani_di_un_documento_lungo(self):
        riempitivo = "Disposizioni varie sull'organizzazione. " * 60
        pagine = [riempitivo] * 20
        pagine[14] = riempitivo + "La penale per il ritardo è di 200 euro al giorno."
        testo, sezioni = L.td.con_pagine(pagine)
        parte, completo = L.brani(testo, sezioni, "Quale penale è prevista per il ritardo?")
        self.assertFalse(completo)
        self.assertLessEqual(len(parte), L.MAX_BRANI + 500)
        self.assertIn("[pagina 15]", parte)
        self.assertIn("penale per il ritardo è di 200", parte)
        self.assertTrue(L.brani(POLIZZA, PAGINE, "x")[1])


class Colonne(unittest.TestCase):
    def test_modelli_pronti_validi(self):
        for _, colonne in C.PRONTI.values():
            self.assertEqual(len(C.controlla(colonne)), len(colonne))
        for registro, (_, intestazioni) in C.REGISTRI.items():  # ogni campo del registro ha la sua colonna nel modello pronto
            campi = {c["campo"] for c in C.PRONTI[registro][1]}
            self.assertLessEqual({c for c, _ in intestazioni} - {"contratto", "nota"}, campi)
            self.assertEqual(C.registro_di(C.PRONTI[registro][1]), [registro])

    def test_intestazioni_che_la_griglia_importa(self):
        from common.garanzie.modelli import Garanzia
        from common.subappalti.modelli import Subappalto
        for registro, modello in (("garanzie", Garanzia), ("subappalti", Subappalto)):
            noti = {"CIG"}  # riconosciuto per tutte le tabelle di common/gestione.py
            for c in modello.__table__.columns:
                noti |= {c.info.get("etichetta"), *c.info.get("sinonimi", ())}
            self.assertLessEqual({t for _, t in C.REGISTRI[registro][1]}, noti)

    def test_limiti(self):
        base = {"titolo": "A", "domanda": "a?"}
        for errate in ([], [base, base], [{"titolo": "A"}], [base | {"tipo": "scelta", "opzioni": ["uno"]}],
                       [base | {"titolo": f"A{i}"} for i in range(C.MAX_COLONNE + 1)]):  # fmt: skip
            with self.assertRaises(C.ColonneNonValide):
                C.controlla(errate)
        una = C.controlla([base])
        self.assertEqual(C.controlla(una)[0]["id"], una[0]["id"])


class Fogli(unittest.TestCase):
    def setUp(self):
        self.colonne = C.controlla(C.PRONTI["garanzie"][1])
        per_campo = {c["campo"]: c["id"] for c in self.colonne}

        def cella(valore, esito="verificata", **altro):
            return {"stato": "fatta", "esito": esito, "valore": valore, "valore_corretto": None, "corretta": False, "controllata": False, "pagina": 2,
                    "frase": "=SOMMA(A1)", "motivo": None, **altro}  # fmt: skip

        self.righe = [{"nome": "=polizza.pdf", "contratto_id": "1", "celle": {
            per_campo["garante"]: cella("Compagnia Esempio"), per_campo["importo"]: cella("15000.00", "da_controllare"),
            per_campo["scadenza"]: cella("2027-12-31", corretta=True, valore_corretto="2028-01-31")}}]  # fmt: skip

    def test_excel_con_fonti(self):
        wb = load_workbook(io.BytesIO(foglio.xlsx("Prova", self.colonne, self.righe)))
        dati, fonti = wb.worksheets
        self.assertEqual(fonti.title, "Fonti")
        titoli = [c.value for c in dati[1]]
        riga = dict(zip(titoli, dati[2], strict=True))
        self.assertEqual(riga["Importo garantito"].value, 15000)
        self.assertEqual(riga["Importo garantito"].fill.fgColor.rgb, "00FFF2CC")
        self.assertEqual(riga["Data di scadenza"].value.date().isoformat(), "2028-01-31")  # la correzione vale più della proposta
        self.assertTrue(all(c.data_type != "f" for f in wb for r in f.iter_rows() for c in r))  # mai formule
        scadenza = next(r for r in fonti.iter_rows(min_row=2, values_only=True) if r[1] == "Data di scadenza")
        self.assertEqual((scadenza[2], scadenza[3].date().isoformat(), scadenza[4].date().isoformat()), ("Corretta a mano", "2027-12-31", "2028-01-31"))

    def test_registro_senza_celle_incerte(self):
        contenuto, saltate = foglio.per_registro("garanzie", self.colonne, self.righe, {"1": "26L01"})
        ws = load_workbook(io.BytesIO(contenuto)).active
        riga = dict(zip([c.value for c in ws[1]], [c.value for c in ws[2]], strict=True))
        self.assertEqual((riga["Contratto"], riga["Garante"], riga["Importo prestato €"], saltate), ("26L01", "Compagnia Esempio", None, 1))


class Migrazioni(unittest.TestCase):
    def test_tabelle_uguali_ai_modelli(self):
        sql = "\n".join((RADICE / "deploy" / "k8s" / "sql" / f).read_text(encoding="utf-8")
                        for f in ("0245_tabelle_estrazione.sql", "0246_linee_guida.sql", "0249_controllo_firma.sql"))  # fmt: skip
        for m in (Tabella, Riga, Cella, ModelloColonne, LineaGuida, VersioneLinea, Revisione, ControlloFirma):
            corpo = re.search(rf"CREATE TABLE IF NOT EXISTS {m.__tablename__} \((.*?)\n\) ENGINE", sql, re.DOTALL)[1]
            colonne = {r.split()[0] for r in corpo.splitlines() if r.strip() and not re.match(r"\s*(--|KEY|UNIQUE|CONSTRAINT)", r)}
            self.assertEqual(colonne, set(m.__table__.columns.keys()), m.__tablename__)


if __name__ == "__main__":
    unittest.main()
