"""Documento di strategia antincendio (23/12/2026): composizione dei testi e delle tabelle, controlli prima della firma,
file Word. Dati inventati (dati_strategia_finti.py)."""

from __future__ import annotations

import io
import json
import re
import unittest
import zipfile
from datetime import date
from decimal import Decimal
from xml.etree import ElementTree

from common.prevenzione_incendi import documento as D
from common.prevenzione_incendi import documento_controlli as C
from common.prevenzione_incendi import documento_docx as W
from common.prevenzione_incendi import strategia as S
from common.tests.dati_strategia_finti import dati, struttura, testo


def codici(d: D.Dati) -> list[str]:
    return [c["codice"] for c in C.controlla(d)]


def tabella(d: D.Dati, nome: str) -> dict:
    d.testi = [testo(f"[[tabella:{nome}]]")]
    return next(b for b in D.componi(d).blocchi if b["tipo"] in ("tabella", "elenco"))


class Composizione(unittest.TestCase):
    def test_schema_predefinito_completo(self):
        capitoli = D.capitoli_predefiniti()
        primi = [c["codice"] for c in capitoli if c["livello"] <= 2]
        self.assertEqual(primi, ["PREMESSE", "A", "A1", "A2", "A3", "A4", "A5", "B", "B1", "B2", "B3", "B4"])
        citate = {n for c in capitoli for n in re.findall(r"\[\[tabella:(\w+)\]\]", c["testo"] or "")}
        self.assertEqual(citate, set(D.TABELLE))  # tutte le tabelle hanno un posto
        documento = D.componi(dati())
        self.assertEqual({p["codice"] for p in documento.problemi}, {"tabella_vuota"})  # solo i finanziamenti
        json.dumps(documento.istantanea())  # si salva nel database
        scritto = json.dumps(documento.blocchi, ensure_ascii=False)
        for grezzo in ("{{", "[[", "None", D.NON_NOTO):
            self.assertNotIn(grezzo, scritto)
        self.assertEqual(documento.blocchi[-1], {"tipo": "firma", "ruolo": D.RUOLO_FIRMA, "nome": "Ing. Maria Rossi", "data": None})

    def test_testo_in_blocchi(self):
        documento = D.componi(dati(testi=[testo("Riga {{anno}}.\n\n- uno\n- due\n1) tre\nFine **{{ Scadenza_Step3 }}**", "Anno {{anno_successivo}}")]))
        self.assertEqual(documento.blocchi[:4], [
            {"tipo": "titolo", "livello": 1, "testo": "A1) Anno 2027"},
            {"tipo": "paragrafo", "testo": "Riga 2026."},
            {"tipo": "elenco", "voci": [{"marca": "•", "testo": "uno"}, {"marca": "•", "testo": "due"}, {"marca": "1)", "testo": "tre"}]},
            {"tipo": "paragrafo", "testo": "Fine **24/04/2027**"},
        ])

    def test_sconosciuti_mai_in_silenzio(self):
        for scritto, codice in (("{{pippo}}", "segnaposto_ignoto"), ("{{superficie}}", "segnaposto_ignoto"), ("{{anno", "segnaposto_ignoto"),
                                ("[[tabella:pippo]]", "tabella_ignota"), ("Vedi [[tabella:norme]]", "tabella_ignota"),
                                ("[[norme]]", "tabella_ignota")):  # fmt: skip
            d = dati(testi=[testo(scritto)])
            trovato = next(p for p in D.componi(d).problemi if p["codice"] == codice)
            self.assertEqual((trovato["gravita"], trovato["tabella"], trovato["id"]), ("errore", "pi_testi", 1), scritto)
            self.assertIn(scritto, json.dumps(D.componi(d).blocchi))  # resta visibile

    def test_valori_mancanti(self):
        d = dati(testi=[testo("{{totale_addetti}}")], pi_addetti=[])
        documento = D.componi(d)
        self.assertEqual(documento.blocchi[1]["testo"], D.NON_NOTO)
        self.assertEqual([p["codice"] for p in documento.problemi], ["valore_mancante"])

    def test_importi_e_conteggi(self):
        d = dati()
        valori = {n: s.valore(d) for n, s in D.SEGNAPOSTO.items()}
        attesi = {"fabbisogno_step3": "€ 2.500.000,00", "fabbisogno_step4": "€ 4.000.000,00", "fabbisogno_territorio": "€ 60.000,00",
                  "spesa_formazione": "€ 8.000,00", "spesa_sgsa_prevista": "€ 230.390,80", "totale_squadre": "4", "totale_addetti": "1.250",
                  "n_strutture_adeguate": "0", "n_strutture_non_adeguate": "1", "n_ospedali_adeguati": "1", "anno_fine_programma": "2029",
                  "rta": "Ing. Maria Rossi", "atto_addetti": "determina n. 12 del 1/7/2026", "scadenza_ambulatori_grandi": "24/04/2023"}  # fmt: skip
        self.assertEqual({k: valori[k] for k in attesi}, attesi)

    def test_ospedali_per_ambito(self):
        d = dati(testi=[testo("[[tabella:ospedali]]")])
        testi = [b["testo"] for b in D.componi(d).blocchi if "testo" in b]
        self.assertEqual(testi[1:5], ["Ambito Asti", "**Ospedale Nord**", "Superficie complessiva circa 42.000 m²; posti letto 310; stato: Allineata.",
                                      "Per lo step 3 (**24/04/2027**) servono circa € 2.500.000,00, per completare altri € 4.000.000,00."])  # fmt: skip
        self.assertIn("Superficie complessiva circa 5.740,50 m²; posti letto 60; stato: Adeguata.", testi)

    def test_territorio(self):
        d = dati()
        d["pi_strutture"][3].descrizione = None
        righe = [r["celle"] for r in tabella(d, "territorio")["righe"]]
        self.assertEqual(righe[0][:3], ["AT", "Amb. 500-1000 m²", "Ambulatori Centro, Piazza Grande, 7, Borgo Alto"])
        # l'indirizzo è già nel nome; senza testo AURA scrive stato e scadenze
        self.assertEqual(righe[1], ["LO", "Amb. oltre 1000 m²", "Casa della salute Sud, viale Verdi 12",
                                    "Lavori in corso. Raggiunto lo step con scadenza 24/04/2016. Da raggiungere: scadenze 24/04/2020 e 24/04/2023."])  # fmt: skip

    def test_sgsa_formazione_spese_gruppo(self):
        t = tabella(dati(), "sgsa_strutture")
        self.assertEqual(t["righe"][0]["celle"][2:], ["3", "2 giorno\n1 notte", "1 giorno\n2 notte", "Portineria"])
        self.assertEqual((t["righe"][-1]["stile"], t["righe"][-1]["celle"][2]), ("totale", "4"))
        t = tabella(dati(), "sgsa_sinottico")
        self.assertEqual([r["celle"] for r in t["righe"]], [["Ospedali", "8", "3"], ["Altre strutture sanitarie", "0", "1"], ["Totale", "8", "4"]])
        self.assertIn("1.250 al 01/07/2026", t["nota"])
        self.assertEqual([r["celle"][1] for r in tabella(dati(), "spese_sgsa")["righe"]], ["€ 24.000,00", "€ 206.390,80", "€ 230.390,80"])
        self.assertEqual(len(tabella(dati(), "formazione_svolta")["righe"]), 2)
        self.assertEqual([r["celle"][0] for r in tabella(dati(), "gruppo_di_lavoro")["righe"]], ["Ing. Maria Rossi", "Dott. Luca Bianchi"])

    def test_scadenze(self):
        righe = tabella(dati(), "scadenze_ospedali")["righe"]
        self.assertEqual([r["celle"][0] for r in righe if r["stile"] == "gruppo"], ["Oltre 25 posti letto", "Oltre 25 posti letto – Progetto ante 2015"])
        self.assertEqual(righe[3]["celle"][2], "24/04/2027 (prima della proroga: 24/04/2026)")


class Controlli(unittest.TestCase):
    def test_documento_in_ordine(self):
        self.assertEqual(codici(dati()), ["tabella_vuota", "scadenza_da_verificare"])  # solo avvisi

    def _testo(self, contenuto: str) -> list[str]:
        return [c for c in codici(dati(testi=[testo(contenuto)])) if c != "scadenza_da_verificare"]

    def test_testi(self):
        casi = {
            "[da completare: priorità]": ["da_completare"],
            "Nel 2025 sono stati fatti lavori.": ["anno_vecchio"],
            "Delibera n. 4/2025 del 3/2/2025, D.L. 10/2025.": [],
            "Servono circa € 1.500.00,00.": ["importo_malformato"],
            "Servono 1.50.000,00 euro": ["importo_malformato"],
            "Servono € 1.500.000,00, € 60.000 e 206.390,80; il 35,50% è adeguato.": [],
            "Entro il 31/02/2027": ["data_inesistente"],
            "La scadenza è il 24/04/2027.": [],
            "Allineato alla scadenza del 24/04/2026.": ["scadenza_superata"],
            "Precedente scadenza 24/04/2026, attuale scadenza 24/04/2027": [],
            "La scadenza è il 25-04-2027.": ["scadenza_diversa"],
            "Per l'adeguamento alla scadenza del 2028 occorre altro.": ["scadenza_superata"],
            "Le scadenze del D.M. 19/3/2015 e la delibera del 29/6/2016 restano.": [],
            "Prossima scadenza periodica della SCIA: 25/01/2028. Lavori finiti il 3/3/2026.": [],
        }
        for contenuto, attesi in casi.items():
            self.assertEqual(self._testo(contenuto), attesi, contenuto)

    def test_tipologia_e_scadenze_citate(self):
        d = dati()
        d["pi_strutture"][2].descrizione = "Non ancora allineata alle scadenze 24-04-2020 e 24-04-2023."
        c = next(c for c in C.controlla(d) if c["codice"] == "scadenza_di_altra_tipologia")
        self.assertEqual((c["gravita"], c["tabella"], c["id"], c["campo"]), ("errore", "pi_strutture", 3, "descrizione"))
        self.assertIn("24/04/2020 e 24/04/2023", c["messaggio"])

    def test_squadre(self):
        d = dati()
        d["pi_sgsa"][0].addetti_squadra = 6
        trovati = [c for c in C.controlla(d) if c["codice"] == "somma_squadra"]
        self.assertEqual(len(trovati), 2)  # di giorno e di notte
        self.assertIn("di giorno 2 tecnici e 1 sanitari fanno 3, ma gli addetti della squadra sono 6", trovati[0]["messaggio"])

    def test_strutture_e_sgsa(self):
        d = dati()
        d["pi_strutture"].append(struttura(5, 3, "Nuova", None, "", sgsa=True))
        self.assertLessEqual({"senza_stato", "senza_tipologia", "senza_testo", "sgsa_senza_squadra"}, set(codici(d)))
        d = dati()
        d["pi_sgsa"][1].struttura_id, d["pi_sgsa"][1].sede_id = None, 3
        self.assertIn("sgsa_senza_squadra", codici(d))  # la casa della salute non ha più la squadra
        d = dati(pi_strutture=d["pi_strutture"][:2] + d["pi_strutture"][3:], pi_sgsa=d["pi_sgsa"])
        self.assertIn("sgsa_fuori_piano", codici(d))

    def test_indirizzi(self):
        for a, b, diversi in (("Sede, Viale Verdi 12", "V.le Verdi, 12/14", False), ("Sede via Lunga 38", "Via Lunga, 58", True),
                              ("Via Lunga", "Via Lunga, 58", False), ("Via Corta 3 - Borgo", "Via Lunga, 3", True),
                              ("Ospedale Nord", "Via Lunga, 3", False), ("P.zza F.lli Rossi, 5/A", "Piazza Fratelli Rossi 5", False),
                              ("Via XX Aprile, 5", "Via XX Aprile 7", True)):  # fmt: skip
            self.assertEqual(C.indirizzi_diversi(a, b), diversi, (a, b))
        d = dati()
        d["pi_sgsa"][0].denominazione = "Ospedale Nord, viale dei Tigli 99"
        c = next(c for c in C.controlla(d) if c["codice"] == "indirizzo_diverso")
        self.assertEqual((c["tabella"], c["id"]), ("pi_sgsa", 1))

    def test_stime_incoerenze_firma(self):
        d = dati()
        d["pi_stime"][0].importo = Decimal(9000000)
        self.assertIn("stima_diversa", codici(d))
        d = dati()
        d["pi_strutture"][1].data_scia_finale = None
        self.assertIn("adeguata_senza_scia", codici(d))  # da adeguamento_calcoli
        d = dati(pi_gruppo=[])
        controlli = C.controlla(d)
        self.assertEqual(controlli[0]["codice"], "senza_rta")  # gli errori per primi
        self.assertIn("intestazione_incompleta", codici(dati(edizione=S.Edizione(id=9, anno=2026, stato="Bozza"))))


class FileWord(unittest.TestCase):
    PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + (300).to_bytes(4) + (60).to_bytes(4) + b"\x00" * 10

    def _xml(self, contenuto: bytes) -> dict[str, str]:
        with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
            file = {n: z.read(n).decode() for n in z.namelist() if n.endswith((".xml", ".rels"))}
        for nome, x in file.items():
            ElementTree.fromstring(x.encode())  # XML valido
            self.assertNotIn("None", x, nome)
        return file

    def test_struttura(self):
        documento = D.componi(dati()).istantanea()
        documento["intestazione"] |= {"ente": "Azienda <di prova>", "direzione": "Direzione & uffici"}
        f = self._xml(W.scrivi(documento, self.PNG))
        corpo, testa = f["word/document.xml"], f["word/header1.xml"]
        tabelle = [b for b in documento["blocchi"] if b["tipo"] == "tabella"]
        self.assertEqual(corpo.count("<w:tblHeader/>"), len(tabelle))  # intestazione ripetuta
        self.assertEqual(corpo.count("<w:cantSplit/>"), len(tabelle) + sum(len(t["righe"]) for t in tabelle))  # righe intere
        for pezzo in ("r:embed", "Direzione &amp; uffici", "Rev. 00", "del 01/12/2026", "DS 01", " PAGE ", " NUMPAGES "):
            self.assertIn(pezzo, testa)
        self.assertIn('<w:sz w:val="22"/>', f["word/styles.xml"])  # corpo 11
        self.assertIn(" TOC ", corpo)
        self.assertIn("updateFields", f["word/settings.xml"])
        self.assertIn("Azienda &lt;di prova&gt;", self._xml(W.scrivi(documento))["word/header1.xml"])  # senza logo il nome

    def test_da_sistemare_evidenziato(self):
        f = self._xml(W.scrivi(D.componi(dati(testi=[testo("Un {{pippo}} e \x0b un **forte**")])).istantanea()))
        self.assertEqual(f["word/document.xml"].count("<w:highlight"), 1)

    def test_pagine_del_sommario(self):
        blocchi = [{"tipo": "titolo", "livello": 1, "testo": x} for x in ("Premesse", "A) Primo", "A1) Secondo  titolo")]
        pagine = ["Sommario Premesse.......2", "A) Primo......3", "PREMESSE testo\nA) PRIMO", "altro", "A1) Secondo\ntitolo"]
        trovate = W.pagine_dei_titoli(pagine, blocchi)
        self.assertEqual(trovate, {1: 3, 2: 3, 3: 5})
        self.assertEqual(W.pagine_dei_titoli(pagine[:4], blocchi), {})  # ne manca uno: nessun numero
        f = self._xml(W.scrivi({"intestazione": {"titolo": "T", "anno": 2026}, "blocchi": blocchi}, pagine=trovate))
        self.assertNotIn("updateFields", f["word/settings.xml"])

    def test_immagini(self):
        self.assertEqual(W.dimensioni_immagine(self.PNG), (300, 60))
        jpeg = b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x11\x08" + (50).to_bytes(2) + (200).to_bytes(2) + b"\x00" * 12
        self.assertEqual(W.dimensioni_immagine(jpeg), (200, 50))
        self.assertIsNone(W.dimensioni_immagine(b"testo"))


class Formati(unittest.TestCase):
    def test_italiano(self):
        self.assertEqual((D.euro(Decimal("1234567.5")), D.numero_it(4377), D.data_it(date(2026, 1, 5)), D.mq_it(Decimal("800.00"))),
                         ("€ 1.234.567,50", "4.377", "05/01/2026", "800"))  # fmt: skip


if __name__ == "__main__":
    unittest.main()
