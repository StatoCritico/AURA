"""Sedi in costruzione (26/12/2026, common/patrimonio/in_costruzione.py): due sedi inventate con le stesse righe in ogni area, una
in uso e una in costruzione. Quella in costruzione non esce da nessuna rendicontazione, resta in tutte le pagine di lavoro e
rientra nelle rendicontazioni quando si toglie il segno.

    cd api/tests && python test_sedi_costruzione_api.py
"""

from __future__ import annotations

import asyncio
import json
import unittest
from datetime import date
from io import BytesIO
from unittest import mock

import openpyxl
import test_energia_edifici_api as base
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from test_patrimonio_api import ENTE

from common.models import AuditLog
from common.patrimonio import import_mef

P, API = base.P, "/api/v1"
ANNO = date.today().year
CANTIERE, IN_USO = "4CAN", "4USO"
VOCI = ("patrimonio", "energia", "manutenzione", "affitti", "prevenzione_incendi", "contratti", "bim", "archivi", "trasparenza")
INTESTAZIONE = ("Amministrazione Denominazione;Amministrazione Codice Fiscale;ID bene;Natura del bene;Comune del bene;Codice Comune del bene;"
                "Indirizzo;Numero Civico;Fonte Georeferenziazione;Latitudine;Longitudine;Identificativo catastale;Superficie (mq);ID Compendio;"
                "Descrizione Compendio\r\n")  # fmt: skip


def riga_mef(n: int, via: str) -> str:
    return (f"AUSL;[00000000000];{n};FABBRICATO;Cesena;C573;{via};{n};IDENTIFICATIVI_CATASTALI;44,1;12,2;C573:::{n}:1::9;900;C{n};"
            f"Compendio {n}\r\n")  # fmt: skip


class SediInCostruzioneApi(unittest.TestCase):
    permessi, ok, crea, righe = (getattr(base.EnergiaEdificiApi, n) for n in ("permessi", "ok", "crea", "righe"))

    def setUp(self):
        base.EnergiaEdificiApi.setUp(self)
        self.permessi(dict.fromkeys(VOCI, "usa"))
        self.edizione = None
        self.id = {c: self._popola(c, n) for n, c in enumerate((CANTIERE, IN_USO), start=1)}

    def get(self, percorso: str, **query):
        return self.ok(self.c.get(f"{API}/{percorso}", base_url=ENTE, query_string=query))

    def modifica(self, tabella: str, id_: int, _http=200, **campi):
        return self.ok(self.c.put(f"{P}/{tabella}/{id_}", base_url=ENTE, json=campi), _http)

    def _popola(self, codice: str, n: int) -> int:
        """Una sede con una riga in ogni area."""
        cantiere = {"in_costruzione": True, "fine_lavori_prevista": f"{ANNO + 1}-06-30"} if codice == CANTIERE else {}
        nome = f"Struttura {codice}"
        sede = self.crea("sedi", codice=codice, denominazione=nome, tipo="edificio", categoria="ospedale", ambito_id=4, comune_id=15,
                         indirizzo=f"Via Prova {codice}, {n}", latitudine=44.1 + n / 100, longitudine=12.2, superficie_interna_mq=3000, **cantiere)["id"]
        self.crea("padiglioni", codice=f"{codice}001", sede_id=sede, nome=f"Corpo {codice}")
        self.crea("catasto", sede_id=sede, foglio=str(n), particella="1", comune_catastale_id=15)
        contratto = self.crea("affitti_passive", sede_id=sede, controparte="Locatore di prova", tipo=self._scelta("affitti_passive", "tipo"),
                              data_decorrenza=f"{ANNO - 1}-01-01", canone_annuo=12000, stato=self._scelta("affitti_passive", "stato", "In corso"))  # fmt: skip
        self.assertTrue(contratto["id"])
        impianto = self.crea("energia_impianti", sede_id=sede, denominazione=f"Impianto {codice}", tipo="Fotovoltaico", stato="esercizio",
                             potenza_kw=100)["id"]  # fmt: skip
        self.crea("energia_arera_produzioni", anno=ANNO - 1, impianto_id=impianto, potenza_lorda_kw=100, generazione_lorda_kwh=5000)
        pod = f"IT001E0000000{n}"
        self.crea("energia_contatori", sede_id=sede, vettore="Energia elettrica", codice=pod, accise="Esente")
        cer = self.crea("energia_cer", denominazione=f"CER {codice}")["id"]
        self.crea("energia_cer_pod", cer_id=cer, pod=pod, ruolo="consumer", potenza_kw=50, sede_id=sede)
        self.crea("energia_ape", sede_id=sede, data_redazione=f"{ANNO - 1}-01-01", codice_sace=f"00001-00000{n}-2025")
        self.crea("energia_interventi", sede_id=sede, struttura=nome, intervento="Lampade", anno=ANNO - 1, stato="Realizzato",
                  risparmio_elettrico_kwh=1000)  # fmt: skip
        self.crea("mt_emissioni_impianti", sede_id=sede, tipo="caldaia", potenza_mw=2)
        struttura = self.crea("pi_strutture", sede_id=sede, denominazione=nome, tipologia="Oltre 25 posti letto", stato="Non allineata", sgsa=True)["id"]
        self.crea("pi_interventi", struttura_id=struttura, descrizione=f"Porte {codice}", importo=1000 * n)
        self.crea("pi_sgsa", sede_id=sede, struttura_id=struttura, denominazione=nome, ospedale=True, addetti_squadra=5)
        self.crea("sedi_attivita_pi", sede_id=sede, attivita_id=self._attivita(), data_scia="2020-01-01")
        return sede

    def _scelta(self, tabella: str, campo: str, voluta: str | None = None) -> str:
        c = next(c for c in self.get("patrimonio/tabelle")[tabella]["colonne"] if c["campo"] == campo)
        return voluta if voluta in c["opzioni"] else c["opzioni"][0]

    def _attivita(self) -> int:
        righe = self.righe("pi_attivita")
        return righe[0]["id"] if righe else self.crea("pi_attivita", codice="68.5.C", numero=68, sottoclasse=5, categoria="C", descrizione="Strutture sanitarie",
                                                      rinnovo_anni=5)["id"]  # fmt: skip

    def _xlsx(self, percorso: str, **query) -> str:
        r = self.c.get(f"{API}/{percorso}", base_url=ENTE, query_string=query)
        self.assertEqual(r.status_code, 200, r.data[:300])
        foglio = openpyxl.load_workbook(BytesIO(r.data)).active
        return json.dumps([[str(v) for v in riga] for riga in foglio.iter_rows(values_only=True)], ensure_ascii=False)

    def _mef(self, quale: str):
        righe = import_mef.leggi_file("x.csv", (INTESTAZIONE + riga_mef(1, f"Via Prova {CANTIERE}") + riga_mef(2, f"Via Prova {IN_USO}")).encode("cp1252"))

        async def finte(*_a):
            return righe

        async def prova():
            from common.archivi import mef

            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as s:
                r = await getattr(mef, f"confronta_{quale}")(s, s, "x", 2023)
            await motore.dispose()
            return r

        with mock.patch("common.archivi.mef.righe_censimento", finte):
            return asyncio.run(prova())

    def rendicontazioni(self) -> dict[str, tuple[str, dict]]:
        """Uscita → (solo il contenuto rendicontato, il conto delle sedi escluse che va a video)."""
        edizione = self.edizione
        if edizione is None:
            r = self.c.post(f"{API}/prevenzione-incendi/strategia/edizioni", base_url=ENTE, json={"anno": ANNO})
            edizione = self.edizione = self.ok(r, 201)["id"]
            self.crea("pi_testi", edizione_id=edizione, codice="Z9", titolo="Prova", ordine=999,
                      testo="[[tabella:ospedali]]\n[[tabella:riepilogo_stati]]\n{{n_ospedali}} ospedali, {{fabbisogno_ospedali}}")  # fmt: skip
        risposte = {
            "mef_sedi": self._mef("sedi"), "mef_catasto": self._mef("catasto"),
            "affitti": self.get("affitti/trasparenza", anno=ANNO), "arera": self.get("energia/arera/produzioni", anno=ANNO - 1),
            "esonero": self.get("energia/arera/riepilogo"), "cer": self.get("energia/gse/cer/riepilogo"),
            "ape": self.get("energia/edifici/copertura", tipo="ape"), "diagnosi": self.get("energia/edifici/copertura", tipo="diagnosi"),
            "interventi": self.get("energia/edifici/interventi"), "emissioni": self.get("manutenzione/emissioni/riepilogo"),
            "squadre": self.get("prevenzione-incendi/sgsa/squadre"), "piani": self.get("prevenzione-incendi/sgsa/piani"),
            "fabbisogno": self.get("prevenzione-incendi/fabbisogno"),
            "documento": self.get(f"prevenzione-incendi/strategia/edizioni/{edizione}/anteprima"),
        }  # fmt: skip
        uscita = {}
        for nome, r in risposte.items():
            fuori = r.pop("in_costruzione")
            uscita[nome] = (json.dumps(r, ensure_ascii=False), fuori)
        uscita["controlli"] = (json.dumps(self.get(f"prevenzione-incendi/strategia/edizioni/{edizione}/controlli"), ensure_ascii=False), None)
        uscita["arera_xlsx"] = (self._xlsx("energia/arera/produzioni/esporta", anno=ANNO - 1), None)
        uscita["agevolazioni"] = (self._xlsx("energia/forniture/agevolazioni"), None)
        uscita["affitti_xlsx"] = (self._xlsx("affitti/trasparenza", anno=ANNO, formato="xlsx"), None)
        return uscita

    # --------------------------------------------------------------------------- prove

    def test_fuori_dalle_rendicontazioni_e_poi_dentro(self):
        prima = self.rendicontazioni()
        senza_nomi = {"esonero", "squadre", "cer", "interventi"}  # qui la sede si vede dai numeri
        for nome, (testo, fuori) in prima.items():
            if nome != "cer":  # la CER del cantiere resta in elenco: sono i suoi POD a non contare
                self.assertNotIn(CANTIERE, testo, nome)
            if fuori is not None:
                self.assertEqual((fuori["numero"], fuori["codici"]), (1, [CANTIERE]), nome)
                self.assertEqual(fuori["testo"], f"1 sede in costruzione esclusa: {CANTIERE}", nome)
            if nome not in senza_nomi | {"controlli", "mef_sedi"}:
                self.assertIn(IN_USO, testo, nome)
        leggi = {k: json.loads(v[0]) for k, v in prima.items()}
        self.assertEqual((leggi["esonero"]["impianti"], leggi["esonero"]["potenza_kw"]), (1, 100))
        self.assertEqual(leggi["squadre"]["totale"], {"strutture": 1, "squadra": 5, "compartimento": 0})
        self.assertEqual({c["denominazione"]: c["pod"] for c in leggi["cer"]["cer"]}, {f"CER {CANTIERE}": 0, f"CER {IN_USO}": 1})
        self.assertEqual(leggi["fabbisogno"]["totali"]["totale"], 2000)
        self.assertEqual([x["criterio"] for x in leggi["mef_sedi"]["abbinate"]], ["particella"])
        self.assertEqual(leggi["mef_sedi"]["non_abbinate"], [])  # il compendio del cantiere non torna come «da valutare»
        self.assertIn("1 ospedali", prima["documento"][0])
        # tolto il segno, la sede entra da adesso; il cambio è nel registro delle attività
        self.modifica("sedi", self.id[CANTIERE], in_costruzione=False)
        dopo = self.rendicontazioni()
        for nome, (testo, fuori) in dopo.items():
            if fuori is not None:
                self.assertEqual((fuori["numero"], fuori["testo"]), (0, ""), nome)
            if nome not in senza_nomi | {"controlli", "mef_sedi"}:
                self.assertIn(CANTIERE, testo, nome)
        self.assertIn("2 ospedali", dopo["documento"][0])
        self.assertEqual(json.loads(dopo["squadre"][0])["totale"]["strutture"], 2)
        self.assertEqual(self._registro(), ["IN_COSTRUZIONE", "FINE_COSTRUZIONE"])

    def _registro(self) -> list[str]:
        async def leggi():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as s:
                r = list(await s.scalars(select(AuditLog.azione).where(AuditLog.entita == "sedi").order_by(AuditLog.id)))
            await motore.dispose()
            return r

        return asyncio.run(leggi())

    def test_nelle_pagine_di_lavoro(self):
        sede = self.id[CANTIERE]
        voci = {v["id"]: v["etichetta"] for v in self.get("patrimonio/sedi/voci")["voci"]}
        self.assertEqual(voci[sede], f"{CANTIERE} – Struttura {CANTIERE} (in costruzione)")
        self.assertEqual(voci[self.id[IN_USO]], f"{IN_USO} – Struttura {IN_USO}")
        for t in ("padiglioni", "catasto", "affitti_passive", "energia_impianti", "energia_contatori", "energia_cer_pod", "energia_ape",
                  "energia_interventi", "mt_emissioni_impianti", "pi_strutture", "pi_sgsa", "sedi_attivita_pi"):  # fmt: skip
            self.assertIn(sede, [r["sede_id"] for r in self.righe(t)], t)
        mappa = {s["id"]: s["in_costruzione"] for s in self.get("patrimonio/mappa/sedi")["sedi"]}
        self.assertEqual((mappa[sede], mappa[self.id[IN_USO]]), (True, False))
        self.assertEqual([r["codice"] for r in self.get("patrimonio/sedi", **{"f.in_costruzione": "1"})["righe"]], [CANTIERE])
        self.assertNotIn(CANTIERE, [r["codice"] for r in self.get("patrimonio/sedi", **{"f.in_costruzione": "0"})["righe"]])
        self.assertIn(CANTIERE, [s["codice"] for s in self.get("bim/sedi") if s["in_costruzione"]])
        scadenze = self.get("prevenzione-incendi/scadenze", entro=0)
        self.assertIn(True, [s["in_costruzione"] for s in scadenze["scadenze"] + scadenze["senza_scadenza"]])
        self.assertTrue(self.get(f"prevenzione-incendi/sedi/{sede}")["sede"]["in_costruzione"])
        self.assertTrue(self.get(f"manutenzione/stato/{sede}")["sede"]["in_costruzione"])
        self.assertIn(CANTIERE, json.dumps(self.get("prevenzione-incendi/adeguamento/albero")))
        canoni = next(v for v in self.get("affitti/quadro")["voci"] if v["titolo"] == "Canoni passivi all'anno")
        self.assertEqual(canoni["valore"], 24000)  # conti interni: ci sono tutte e due le sedi
        ape = next(z for z in self.get(f"energia/sedi/{sede}")["sezioni"] if z["scheda"] == "ape")
        self.assertIn("in costruzione", ape["messaggio"])
        self.assertEqual(len(ape["righe"]), 1)
        stato = self.get("patrimonio/in-costruzione")
        self.assertEqual((stato["codici"], stato["attiva"], stato["sedi"][0]["fine_lavori_prevista"]), ([CANTIERE], True, f"{ANNO + 1}-06-30"))
        self.assertIn("esclusa", {r["decisione"] for r in stato["rendicontazioni"]})

    def test_non_insieme_a_dismessa(self):
        sede = self.id[CANTIERE]
        r = self.c.put(f"{P}/sedi/{sede}", base_url=ENTE, json={"dismessa": True})
        self.assertEqual(r.status_code, 409, r.get_data(as_text=True))
        self.modifica("sedi", sede, dismessa=True, in_costruzione=False)
        r = self.c.post(f"{P}/sedi/blocco", base_url=ENTE, json={"modifiche": [{"id": sede, "campi": {"in_costruzione": True}}]})
        self.assertEqual(r.status_code, 409, r.get_data(as_text=True))
        self.assertFalse(self.get(f"patrimonio/sedi/{sede}")["riga"]["in_costruzione"])
        self.assertIs(self.modifica("sedi", self.id[IN_USO], in_costruzione=None)["in_costruzione"], False)  # vuoto = no

    def test_importazione_da_foglio(self):
        def importa(righe: str, conferma: str):
            return self.ok(self.c.post(f"{P}/sedi/importa", base_url=ENTE, content_type="multipart/form-data",
                                       data={"file": (BytesIO(righe.encode()), "sedi.csv"), "conferma": conferma}))  # fmt: skip

        foglio = f"ID;Codice;In costruzione;Fine lavori prevista\n{self.id[IN_USO]};{IN_USO};sì;31/12/{ANNO + 2}\n"
        a = importa(foglio, "0")
        self.assertEqual(a["modificate"][0]["differenze"], {"in_costruzione": [False, True], "fine_lavori_prevista": [None, f"{ANNO + 2}-12-31"]})
        self.assertTrue(importa(foglio, "1")["applicata"])
        self.assertEqual(self.get("patrimonio/in-costruzione")["codici"], [CANTIERE, IN_USO])
        # il nome della sede esportato con «(in costruzione)» si riconosce anche dopo, quando il segno non c'è più
        self.modifica("sedi", self.id[IN_USO], in_costruzione=False)
        r = self.ok(self.c.post(f"{P}/padiglioni/importa", base_url=ENTE, content_type="multipart/form-data", data={
            "file": (BytesIO(f"Codice;Sede (nome)\n{IN_USO}002;{IN_USO} – Struttura {IN_USO} (in costruzione)\n".encode()), "p.csv")}))  # fmt: skip
        self.assertEqual((r["errori"], r["nuove"][0]["campi"]["sede_id"]), ([], self.id[IN_USO]))

    def test_senza_le_colonne_tutto_come_prima(self):
        """Database senza la migrazione 0231: nessun errore, nessuna sede in costruzione."""
        async def togli():
            from common.dati_ente.db import azzera_cache

            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                await c.execute(text("ALTER TABLE sedi DROP COLUMN in_costruzione"))
                await c.execute(text("ALTER TABLE sedi DROP COLUMN fine_lavori_prevista"))
            await motore.dispose()
            azzera_cache()

        asyncio.run(togli())
        for nome, (testo, fuori) in self.rendicontazioni().items():
            if fuori is not None:
                self.assertEqual(fuori["numero"], 0, nome)
        self.assertNotIn("in_costruzione", self.get("patrimonio/sedi")["righe"][0])
        self.assertIn(CANTIERE, [r["codice"] for r in self.get("patrimonio/sedi", **{"f.in_costruzione": "0"})["righe"]])
        self.assertEqual(self.get("patrimonio/sedi", **{"f.in_costruzione": "1"})["righe"], [])
        self.assertEqual(self.crea("sedi", codice="4NUO", denominazione="Nuova", tipo="edificio", ambito_id=4)["codice"], "4NUO")
        self.modifica("sedi", self.id[CANTIERE], denominazione="Altro nome")
        self.get(f"prevenzione-incendi/sedi/{self.id[CANTIERE]}")
        self.get("manutenzione/scadenze")
        self.get("bim/sedi")
        stato = self.get("patrimonio/in-costruzione")
        self.assertEqual((stato["numero"], stato["attiva"]), (0, False))


if __name__ == "__main__":
    unittest.main()
