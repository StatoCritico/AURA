"""Padiglioni in costruzione e promemoria della fine dei lavori (30/12/2026): un padiglione in costruzione dentro una sede in uso
resta fuori dalle rendicontazioni con ciò che gli è collegato, la sede ci resta; il RUP riceve l'avviso nei giorni previsti.

    cd api/tests && python test_cantieri_api.py
"""

from __future__ import annotations

import asyncio
import json
import unittest
from datetime import date, timedelta
from unittest import mock

import test_sedi_costruzione_api as base
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from test_patrimonio_api import ENTE

API, P, ANNO = base.API, base.P, base.ANNO
SEDE, PAD = "4USO", "4USO009"


class CantieriApi(unittest.TestCase):
    permessi, ok, crea, righe, get, modifica, _scelta, _attivita, _xlsx, _mef, rendicontazioni = (
        getattr(base.SediInCostruzioneApi, n) for n in ("permessi", "ok", "crea", "righe", "get", "modifica", "_scelta", "_attivita", "_xlsx", "_mef",
                                                        "rendicontazioni"))  # fmt: skip
    _popola = base.SediInCostruzioneApi._popola

    def setUp(self):
        base.base.EnergiaEdificiApi.setUp(self)
        self.permessi(dict.fromkeys(base.VOCI, "usa"))
        self.edizione = None
        self.sede = self._popola(SEDE, 2)

    def sql(self, *comandi: str):
        async def fai():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as s:
                r = None
                for c in comandi:
                    r = await s.execute(text(c))
                righe = r.all() if r.returns_rows else None
                await s.commit()
            await motore.dispose()
            return righe

        return asyncio.run(fai())

    def _padiglione(self, **campi) -> int:
        """Il padiglione in costruzione con una riga in ogni area che ha il padiglione."""
        p = self.crea("padiglioni", codice=PAD, sede_id=self.sede, nome="Corpo nuovo", energia_autonoma=True, superficie_interna_mq=1000,
                      in_costruzione=True, **campi)["id"]  # fmt: skip
        dove = {"sede_id": self.sede, "padiglione_id": p}
        impianto = self.crea("energia_impianti", **dove, denominazione="Impianto cantiere", tipo="Fotovoltaico", stato="esercizio", potenza_kw=30)["id"]
        self.crea("energia_arera_produzioni", anno=ANNO - 1, impianto_id=impianto, potenza_lorda_kw=30, generazione_lorda_kwh=700)
        contatore = self.crea("energia_contatori", **dove, vettore="Energia elettrica", codice="IT001E00000099", accise="Esente")["id"]
        cer = next(c["id"] for c in self.righe("energia_cer"))
        self.crea("energia_cer_pod", cer_id=cer, pod="IT001E00000099", ruolo="consumer", potenza_kw=9, sede_id=self.sede, contatore_id=contatore)
        self.crea("energia_ape", **dove, data_redazione=f"{ANNO - 1}-02-01", codice_sace="00009-000009-2025")
        self.crea("energia_interventi", **dove, struttura="Corpo nuovo", intervento="Pompa", anno=ANNO - 1, stato="Realizzato", risparmio_elettrico_kwh=50)
        self.crea("mt_emissioni_impianti", **dove, tipo="caldaia", potenza_mw=4)
        s = self.crea("pi_strutture", **dove, denominazione="Corpo nuovo cantiere", tipologia="Oltre 25 posti letto", stato="Non allineata", sgsa=True)["id"]
        self.crea("pi_interventi", struttura_id=s, descrizione="Porte cantiere", importo=7000)
        self.crea("pi_sgsa", sede_id=self.sede, struttura_id=s, denominazione="Corpo nuovo cantiere", ospedale=True, addetti_squadra=3)
        # anche un lotto della struttura della sede può essere il padiglione in costruzione
        principale = next(x["id"] for x in self.righe("pi_strutture") if x["denominazione"] == f"Struttura {SEDE}")
        lotto = self.crea("pi_lotti", struttura_id=principale, padiglione_id=p, nome="Lotto cantiere", superficie_mq=500, adeguato=False)["id"]
        self.crea("pi_interventi", struttura_id=principale, lotto_id=lotto, descrizione="Lotto del cantiere", importo=400)
        return p

    def test_fuori_solo_il_padiglione(self):
        senza = self.rendicontazioni()  # la sede da sola
        p = self._padiglione()
        con = self.rendicontazioni()
        per_padiglione = {"arera", "esonero", "cer", "ape", "interventi", "emissioni", "squadre", "fabbisogno", "documento"}
        for nome, (contenuto, fuori) in con.items():
            if nome not in ("diagnosi", "arera_xlsx", "agevolazioni", "affitti_xlsx", "controlli"):
                ora, prima = json.loads(contenuto), json.loads(senza[nome][0])
                if nome == "cer":  # gli avvisi sono verifiche di lavoro: contano anche i POD del cantiere
                    ora, prima = ora["cer"], prima["cer"]
                self.assertEqual(ora, prima, nome)  # la rendicontazione è quella di prima
            if fuori is not None and nome in per_padiglione:
                self.assertEqual((fuori["numero"], fuori["sedi"], fuori["testo"]), (1, [], f"1 padiglione in costruzione escluso: {PAD}"), nome)
        self.assertNotIn("IT001E00000099", con["agevolazioni"][0])
        self.assertNotIn("cantiere", con["arera_xlsx"][0])
        self.assertNotIn(PAD, con["diagnosi"][0])
        # tolto il segno, entra tutto
        self.modifica("padiglioni", p, in_costruzione=False)
        dopo = self.rendicontazioni()
        leggi = {k: json.loads(v[0]) for k, v in dopo.items()}
        self.assertEqual((leggi["esonero"]["impianti"], leggi["esonero"]["potenza_kw"]), (2, 130))
        self.assertEqual(leggi["squadre"]["totale"]["strutture"], 2)
        self.assertEqual(leggi["fabbisogno"]["totali"]["totale"], 2000 + 7000 + 400)
        self.assertEqual(leggi["cer"]["cer"][0]["pod"], 2)
        self.assertEqual(leggi["emissioni"]["sedi"][0]["potenza_mw"], 6)
        self.assertIn(PAD, dopo["ape"][0])
        self.assertTrue(all(v[1]["testo"] == "" for v in dopo.values() if v[1] is not None))
        azioni = [r[0] for r in self.sql("SELECT azione FROM audit_log WHERE entita = 'padiglioni' ORDER BY id")]
        self.assertEqual(azioni, ["IN_COSTRUZIONE", "FINE_COSTRUZIONE"])

    def test_nelle_pagine_di_lavoro(self):
        p = self._padiglione(fine_lavori_prevista=f"{ANNO + 1}-06-30")
        voci = {v["id"]: v["etichetta"] for v in self.get("patrimonio/padiglioni/voci")["voci"]}
        self.assertEqual(voci[p], f"{PAD} – Corpo nuovo (in costruzione)")
        self.assertEqual([r["codice"] for r in self.get("patrimonio/padiglioni", **{"f.in_costruzione": "1"})["righe"]], [PAD])
        self.assertIn(p, [r["padiglione_id"] for r in self.righe("energia_impianti")])
        stato = self.get("patrimonio/in-costruzione")
        self.assertEqual((stato["testo"], stato["padiglioni"][0]["fine_lavori_prevista"]), (f"1 padiglione in costruzione escluso: {PAD}", f"{ANNO + 1}-06-30"))
        ape = next(z for z in self.get(f"energia/sedi/{self.sede}")["sezioni"] if z["scheda"] == "ape")
        self.assertIn(f"Padiglione {PAD}: in costruzione", ape["messaggio"])
        # con tutta la sede in costruzione il padiglione non si conta a parte
        self.modifica("sedi", self.sede, in_costruzione=True)
        self.assertEqual(self.get("patrimonio/in-costruzione")["testo"], f"1 sede in costruzione esclusa: {SEDE}")

    # --------------------------------------------------------------------------- promemoria della fine dei lavori

    def apri(self, giorno: date) -> list[dict]:
        """Apre AURA in un giorno finto: gli avvisi che compaiono (e che poi risultano visti)."""
        class Oggi(date):
            @classmethod
            def today(cls):
                return giorno

        with mock.patch("routers.patrimonio_cantieri.date", Oggi):
            voci = self.get("patrimonio/cantieri/scadenze")["cantieri"]
            if voci:
                corpo = {"cantieri": [{"oggetto": v["oggetto"], "id": v["id"]} for v in voci]}
                self.ok(self.c.post(f"{P}/cantieri/visti", base_url=ENTE, json=corpo))
                self.assertEqual(self.get("patrimonio/cantieri/scadenze")["cantieri"], [])  # una volta al giorno
        return voci

    def test_promemoria(self):
        fine = date(ANNO, 3, 1)
        p = self._padiglione(fine_lavori_prevista=fine.isoformat())
        gruppo = self.sql("SELECT g.codice FROM users u JOIN gruppi g ON g.id = u.gruppo_id JOIN enti e ON e.id = u.ente_id WHERE e.codice = 'ausl'")[0][0]
        giorno = lambda n: fine + timedelta(days=n)  # noqa: E731
        # nessun contratto collegato: agli Amministrativi, dicendolo
        self.sql("UPDATE gruppi SET codice = 'AMMINISTRATIVI_X' WHERE codice = 'AMMINISTRATIVI' AND codice <> '%s'" % gruppo)
        self.assertEqual(self.apri(giorno(0)), [])
        self.assertEqual(self.apri(giorno(1)), [])  # l'utente di prova non è un amministrativo
        self.sql(f"UPDATE gruppi SET codice = 'AMMINISTRATIVI' WHERE codice = '{gruppo}'")
        voci = self.apri(giorno(1))
        self.assertEqual([(v["oggetto"], v["id"], v["sede_id"], v["giorni"], v["modifica"]) for v in voci], [("padiglione", p, self.sede, 1, True)])
        self.assertIn("RUP", voci[0]["motivo"])
        self.assertEqual([n for n in range(2, 70) if self.apri(giorno(n))], [2, 3, 30, 60])
        # la data nuova fa ricominciare
        self.modifica("padiglioni", p, fine_lavori_prevista=giorno(100).isoformat())
        self.assertEqual([n for n in range(90, 106) if self.apri(giorno(n))], [101, 102, 103])
        # con un contratto collegato l'avviso è del suo RUP, non più degli Amministrativi
        self.sql("INSERT INTO rup (nome, email, attivo) VALUES ('Rup di prova', 'rup@prova.test', 1)",
                 "UPDATE users SET email = 'altro@prova.test'")  # fmt: skip
        contratto = self._contratto(p)
        self.assertEqual([v["motivo"] for v in self.apri(giorno(133))], ["Nessun contratto di lavori collegato dice chi è il RUP"])  # il RUP non entra in AURA
        self.sql("UPDATE users SET email = 'rup@prova.test'")
        self.assertEqual([v["motivo"] for v in self.apri(giorno(163))], [f"Sei il RUP: {contratto}"])
        # dopo un'assenza un avviso solo, con i giorni saltati e tutti i cantieri scaduti, anche quello che oggi non chiederebbe l'avviso
        self.modifica("sedi", self.sede, in_costruzione=True, fine_lavori_prevista=giorno(300).isoformat())
        self.assertEqual([v["oggetto"] for v in self.apri(giorno(301))], ["sede", "padiglione"])
        self.assertEqual([v["oggetto"] for v in self.apri(giorno(302))], ["sede", "padiglione"])
        voci = {v["oggetto"]: v["arretrati"] for v in self.apri(giorno(365))}
        self.assertEqual(voci, {"sede": [giorno(n).isoformat() for n in (303, 330, 360)], "padiglione": [giorno(n).isoformat() for n in (310, 340)]})
        self.modifica("sedi", self.sede, in_costruzione=False)
        self.modifica("padiglioni", p, in_costruzione=False)
        self.assertEqual(self.apri(giorno(500)), [])

    def _contratto(self, padiglione: int) -> str:
        """Un contratto di lavori collegato al padiglione dal modello BIM."""
        ente = self.sql("SELECT id FROM enti WHERE codice = 'ausl'")[0][0]
        self.sql(
            "INSERT INTO contratti (uuid, valido_dal, origine, creato_il, codice, anno, categoria, progressivo, titolo, oggetto_breve, rup_email, sigla_operatore, stato) VALUES "
            f"('c-1', '{ANNO}-01-01', 'aura', '{ANNO}-01-01 00:00:00', '26L77', 2026, 'L', 77, 'Corpo nuovo', 'CorpoNuovo', 'RUP@prova.test', 'XX', 'Esecuzione')",
            "INSERT INTO bim_modelli (id, ente_id, sede_id, padiglione_id, contratto_id, titolo, disciplina, fase, creato_il, aggiornato_il) "
            f"SELECT 'm-1', '{ente}', {self.sede}, {padiglione}, id, 'Modello', 'altro', 'stato_di_fatto', creato_il, creato_il FROM contratti "
            "WHERE uuid = 'c-1'")  # fmt: skip
        return "26L77"


if __name__ == "__main__":
    unittest.main()
