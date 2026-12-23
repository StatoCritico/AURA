"""Energia, forniture via HTTP (23/12/2026) sul campione di NocoBase in SQLite: contatori con la griglia di Patrimonio
(codici, doppioni, padiglione), importazione dei contatori e dei consumi, punti di una convenzione, modulo Excel di
adesione (analisi, controllo, compilazione, mappatura ricordata), agevolazioni, scheda della sede, permessi.

    cd api/tests && python test_energia_forniture_api.py
"""

from __future__ import annotations

import asyncio
import base64
import io
import os
import sys
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from openpyxl import Workbook, load_workbook  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from common.config import Settings  # noqa: E402
from common.tests.test_energia_forniture import modulo_elettrico, modulo_gas  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

P = "/api/v1/patrimonio"
E = "/api/v1/energia"
FO = E + "/forniture"
MESI = ("Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno", "Luglio", "Agosto", "Settembre", "Ottobre", "Novembre", "Dicembre")
EE = "Energia elettrica"
POD1, POD2 = "IT001E00000001", "IT001E00000002"
warnings.filterwarnings("ignore", message="Data Validation extension")


def foglio_consumi(sede: str) -> bytes:
    wb = Workbook()
    f = wb.active
    f.title = "POD"
    f.append(["AOO", None, "POD", "Indirizzo forn", "Comune Fornitura", "MT", "Pimp", "Pdisp", "V", "SEDE"])
    f.append(["X", None, POD1, "Viale Rossi, 12", "Bologna", "MT", 100, 120, 15000, sede])
    f.append(["X", None, POD2, "Via Verdi, 3", "Bologna", "bT", 10, 11, 380, "vecchio codice"])
    e = wb.create_sheet("elet")
    e.append(["Ordina", "Anno Fattura", "POD", "Consumi(k Wh) F1", "Consumi(k Wh) F2", "Consumi(k Wh) F3", "Totale (€)"])
    for m in range(1, 13):
        e.append([f"{POD1}-2025-1-{m}", 2025, POD1, 100 * m, 10, 1, 50.5])
    e.append(["IT001E00000099-2025-1-1", 2025, "IT001E00000099", 1, 1, 1, 1])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def modulo_con_mesi() -> bytes:
    wb = load_workbook(io.BytesIO(modulo_elettrico()))
    for j, m in enumerate(MESI, start=22):
        wb["Forniture"].cell(6, j, f"{m} 2027")
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


class FornitureApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        prepara_db(cls.url)
        cls.permesso("usa")
        cls.env = mock.patch.dict(os.environ, {"AURA_CATASTO_DIR": str(Path(cls.cartella.name) / "catasto")})
        cls.env.start()
        cls.app = create_app(Settings(
            _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=5,
        ))  # fmt: skip

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.cartella.cleanup()

    @classmethod
    def permesso(cls, livello: str) -> None:
        async def scrivi():
            from aiuti_gruppi import abilita_tecnici

            motore = create_async_engine(cls.url)
            async with AsyncSession(motore) as db:
                await abilita_tecnici(db, ("energia",))
                await db.execute(text("UPDATE gruppo_voci SET permesso = :p WHERE voce LIKE 'energia.%'"), {"p": livello})
                await db.commit()
            await motore.dispose()

        asyncio.run(scrivi())

    def _client(self):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def _file(self, c, percorso, contenuto, nome="f.xlsx", **campi):
        return self._ok(c.post(percorso, base_url=ENTE, data={"file": (io.BytesIO(contenuto), nome), **campi}))

    def test_1_contatori_importazione_e_consumi(self):
        c = self._client()
        sede = self._ok(c.get(P + "/sedi", base_url=ENTE))["righe"][0]
        # griglia: il codice prende la forma unica, un doppione e un POD sbagliato si rifiutano
        r = self._ok(c.post(P + "/energia_contatori", base_url=ENTE, json={"vettore": "Gas", "codice": "12", "sede_id": sede["id"],
                                                                           "accise": "Agevolate", "aliquota_iva": 10}), 201)  # fmt: skip
        self.assertEqual((r["codice"], r["stato"], r["fonte_sincronizzazione"]), ("00000000000012", "attivo", "manuale"))
        r = c.post(P + "/energia_contatori", base_url=ENTE, json={"vettore": "Gas", "codice": "00000000000012"})
        self.assertEqual((r.status_code, "c'è già" in r.get_json()["detail"]), (409, True))
        self.assertEqual(c.post(P + "/energia_contatori", base_url=ENTE, json={"vettore": EE, "codice": "IT1"}).status_code, 409)
        # consumi prima dei contatori: punti elencati, niente si salva
        dati = foglio_consumi(sede["codice"])
        d = self._file(c, FO + "/consumi/importa", dati, conferma="1")
        self.assertEqual((d["conteggi"]["nuove"], d["conteggi"]["senza_contatore"]), (0, 13))
        # contatori dal foglio, con la sede da abbinare
        d = self._file(c, E + "/importa", dati)
        self.assertEqual(([x["codice"] for x in d["importatori"]], d["conteggi"]["nuove"], d["conteggi"]["senza_sede"]),
                         (["contatori_consumi"], 2, 1))  # fmt: skip
        d = self._file(c, E + "/importa", dati, conferma="1", abbinamenti=f'{{"vecchio codice": {sede["id"]}}}')
        self.assertEqual(d["conteggi"]["nuove"], 3)
        d = self._file(c, FO + "/consumi/importa", dati)
        self.assertEqual((d["applicata"], d["conteggi"]["nuove"], d["anni"]), (False, 13, [{"vettore": EE, "anno": 2025, "righe": 13}]))
        self._file(c, FO + "/consumi/importa", dati, conferma="1")
        d = self._file(c, FO + "/consumi/importa", dati, conferma="1")
        self.assertEqual((d["conteggi"]["invariate"], d["conteggi"]["nuove"], d["contatori_mancanti"]), (13, 0, []))
        righe = self._ok(c.get(P + "/energia_consumi", base_url=ENTE, query_string={"per_pagina": 100}))["righe"]
        marzo = next(x for x in righe if x["mese"] == 3)
        self.assertEqual((marzo["consumo"], marzo["f1"], marzo["costo"], marzo["unita"], marzo["fonte"]), (311.0, 300.0, 50.5, "kWh", "foglio"))
        self.assertEqual(c.post(P + "/energia_consumi", base_url=ENTE, json={"anno": 2025}).status_code, 403)  # sola lettura
        # scheda della sede
        z = self._ok(c.get(f"{E}/sedi/{sede['id']}", base_url=ENTE))["sezioni"]
        contatori = next(x for x in z if x["titolo"] == "Contatori")
        self.assertEqual(len(contatori["righe"]), 3)
        self.assertIn([EE, POD1, "–", "–", "2025", "7.932", "kWh", "–", "attivo"], contatori["righe"])
        # agevolazioni
        r = c.get(FO + "/agevolazioni", base_url=ENTE)
        self.assertEqual(r.status_code, 200)
        self.assertEqual([x[1] for x in load_workbook(io.BytesIO(r.data)).active.iter_rows(values_only=True)][1:], ["00000000000012"])

    def test_2_convenzione_e_modulo(self):
        c = self._client()
        ids = {x["codice"]: x["id"] for x in self._ok(c.get(P + "/energia_contatori", base_url=ENTE))["righe"]}
        nuova = {"nome": "Luce prova 1", "vettore": EE, "data_inizio": "2027-01-01", "data_fine": "2026-01-01"}
        self.assertEqual(c.post(P + "/energia_convenzioni", base_url=ENTE, json=nuova).status_code, 409)
        self.assertEqual(c.post(P + "/energia_convenzioni", base_url=ENTE, json={**nuova, "data_fine": None, "contratto": "ZZZ"}).status_code, 409)
        z = self._ok(c.post(P + "/energia_convenzioni", base_url=ENTE, json={**nuova, "data_fine": "2027-12-31", "lotto": "1"}), 201)["id"]
        punti = f"{FO}/convenzioni/{z}/punti"
        base = {"convenzione_id": z, "nome": "Modulo A.xlsx", "file_base64": base64.b64encode(modulo_elettrico()).decode()}
        r = c.post(FO + "/moduli/compila", base_url=ENTE, json=base)
        self.assertEqual((r.status_code, "non ha punti" in r.get_json()["detail"]), (422, True))
        # punti: solo i contatori del vettore; toglierli chiude la riga, rimetterli la riapre
        self.assertNotIn("00000000000012", [x["codice"] for x in self._ok(c.get(punti, base_url=ENTE))["contatori"]])
        self.assertEqual(c.put(punti, base_url=ENTE, json={"contatori": [ids["00000000000012"]]}).status_code, 422)
        self.assertEqual(self._ok(c.put(punti, base_url=ENTE, json={"contatori": [ids[POD1], ids[POD2]]}))["aggiunti"], 2)
        self.assertEqual(self._ok(c.put(punti, base_url=ENTE, json={"contatori": [ids[POD1]]}))["tolti"], 1)
        self.assertEqual(self._ok(c.put(punti, base_url=ENTE, json={"contatori": [ids[POD1], ids[POD2]]}))["aggiunti"], 1)
        self.assertEqual(self._ok(c.get(P + "/energia_convenzioni_punti", base_url=ENTE))["totale"], 2)
        # modulo: analisi, vettore sbagliato, controllo, mappatura ricordata, file
        a = self._ok(c.post(FO + "/moduli/analizza", base_url=ENTE, json=base))
        self.assertEqual((a["foglio"], a["dati_ente"]["nome"]), ("Forniture", "ausl"))
        gas = {**base, "file_base64": base64.b64encode(modulo_gas()).decode()}
        self.assertEqual(c.post(FO + "/moduli/analizza", base_url=ENTE, json=gas).status_code, 422)
        self.assertEqual(c.post(FO + "/moduli/analizza", base_url=ENTE, json={**base, "file_base64": "AAAA"}).status_code, 422)
        mappatura = {"valori": {x["chiave"]: x["suggerito"] for x in a["colonne"] if x["suggerito"] is not None},
                     "ente": {"partita_iva": "01234567890"}, "consumi": "mensili"}  # fmt: skip
        self._ok(c.put(f"{FO}/convenzioni/{z}/mappatura", base_url=ENTE, json=mappatura))
        a = self._ok(c.post(FO + "/moduli/analizza", base_url=ENTE, json=base))
        self.assertEqual((a["mappatura"]["consumi"], a["dati_ente"]["partita_iva"]), ("mensili", "01234567890"))
        k = self._ok(c.post(FO + "/moduli/compila", base_url=ENTE, json={**base, "mappatura": mappatura, "solo_controllo": True}))
        self.assertEqual(k["punti"], 2)
        senza = {x["intestazione"]: x["punti"] for x in k["mancanti"]}
        self.assertEqual(senza["Quantitativo Stimato annuo (kWh)"], [POD2])  # un solo contatore ha i consumi
        self.assertEqual(senza["CAP"], [POD1, POD2])
        self.assertTrue(any("ultimo anno completo noto (2025)" in x for x in k["avvisi"]), k["avvisi"])
        self.assertTrue(any(POD2 in x and "senza alcun consumo" in x for x in k["avvisi"]))
        r = c.post(FO + "/moduli/compila", base_url=ENTE, json={**base, "mappatura": mappatura})
        self.assertEqual((r.status_code, r.headers["Content-Disposition"]), (200, 'attachment; filename="Modulo_A_compilato.xlsx"'))
        f = load_workbook(io.BytesIO(r.data))["Forniture"]
        riga = next(i for i in (7, 8) if f[f"D{i}"].value == POD1)
        self.assertEqual([f[f"{x}{riga}"].value for x in "ABFGJLM"], ["ausl", "01234567890", 15000, 100, 7932, "Rossi", "12"])
        # scheda della sede: convenzione in corso o no
        sede = self._ok(c.get(f"{P}/energia_contatori/{ids[POD1]}", base_url=ENTE))["riga"]["sede_id"]
        s = next(x for x in self._ok(c.get(f"{E}/sedi/{sede}", base_url=ENTE))["sezioni"] if x["scheda"] == "utenze")
        self.assertEqual((s["stato"], "00000000000012" in s["messaggio"], POD1 in s["messaggio"]), ("attenzione", True, False))

    def test_2b_consumi_del_modulo(self):
        """Ordine: volume scritto a mano sul punto, ultimo anno completo, stima del contatore; diviso 12 o mese per mese."""
        c = self._client()
        z = self._ok(c.get(P + "/energia_convenzioni", base_url=ENTE))["righe"][0]["id"]
        ids = {x["codice"]: x["id"] for x in self._ok(c.get(P + "/energia_contatori", base_url=ENTE))["righe"]}
        for k in (POD1, POD2):
            self._ok(c.put(f"{P}/energia_contatori/{ids[k]}", base_url=ENTE, json={"consumo_annuo": 1200}))
        base = {"convenzione_id": z, "nome": "m.xlsx", "file_base64": base64.b64encode(modulo_con_mesi()).decode()}

        def compila(consumi):
            corpo = {**base, "mappatura": {"consumi": consumi}}
            avvisi = " | ".join(self._ok(c.post(FO + "/moduli/compila", base_url=ENTE, json={**corpo, "solo_controllo": True}))["avvisi"])
            f = load_workbook(io.BytesIO(c.post(FO + "/moduli/compila", base_url=ENTE, json=corpo).data))["Forniture"]
            return {f[f"D{r}"].value: (f[f"J{r}"].value, [f.cell(r, j).value for j in range(22, 34)]) for r in (7, 8)}, avvisi

        righe, avvisi = compila("annuo")
        self.assertEqual(righe[POD1], (7932, [661] * 12))  # 2025 completo, non la stima di 1200
        self.assertEqual(righe[POD2], (1200, [100] * 12))
        self.assertIn(f"1 punti senza un anno completo di consumi: usato il consumo stimato del contatore ({POD2})", avvisi)
        self.assertIn("(2025), diviso per 12", avvisi)
        righe, _ = compila("mensili")
        self.assertEqual((righe[POD1][1][0], righe[POD1][1][11], righe[POD2][1]), (111, 1211, [100] * 12))
        punto = next(x for x in self._ok(c.get(P + "/energia_convenzioni_punti", base_url=ENTE))["righe"] if x["contatore_id"] == ids[POD1])
        self._ok(c.put(f"{P}/energia_convenzioni_punti/{punto['id']}", base_url=ENTE, json={"volume_stimato": 79320}))
        righe, avvisi = compila("annuo")
        self.assertEqual(righe[POD1], (79320, [6610] * 12))
        self.assertIn("volume scritto a mano", avvisi)
        self.assertEqual(compila("mensili")[0][POD1][1][0], 1110)  # stesso andamento, volume scritto a mano

    def test_2c_classe_di_tensione(self):
        c = self._client()
        z = self._ok(c.get(P + "/energia_convenzioni", base_url=ENTE))["righe"][0]["id"]
        self._ok(c.put(f"{P}/energia_convenzioni/{z}", base_url=ENTE, json={"classe_tensione": "BT"}))
        self.assertEqual(c.put(f"{P}/energia_convenzioni/{z}", base_url=ENTE, json={"classe_tensione": "XX"}).status_code, 422)
        self.assertEqual(c.put(f"{P}/energia_convenzioni/{z}", base_url=ENTE, json={"vettore": "Gas"}).status_code, 409)
        d = self._ok(c.get(f"{FO}/convenzioni/{z}/punti", base_url=ENTE))
        self.assertEqual(d["convenzione"]["classe_tensione"], "BT")
        self.assertEqual({x["codice"]: x["classe_tensione"] for x in d["contatori"]}, {POD1: "MT", POD2: "BT", "IT001E00000099": None})
        corpo = {"convenzione_id": z, "file_base64": base64.b64encode(modulo_elettrico()).decode(), "solo_controllo": True}
        k = self._ok(c.post(FO + "/moduli/compila", base_url=ENTE, json=corpo))
        self.assertIn(f"Il lotto è in BT ma 1 punti sono di un'altra classe di tensione: {POD1} (MT)", k["avvisi"])

    def test_2d_teleriscaldamento(self):
        from datetime import datetime

        wb = Workbook()
        f = wb.active
        f.title = "TLR"
        f.append(["Chiave", "fattura", "tipo", "data", "scadenza", "mese", "Ann", "consumi", "€ parziale", "€ totale"])
        for t in "CFVE":
            f.append([f"2024-1-{t}-1", "X", t, None, None, datetime(2024, 1, 1), 1, 100, 10, None])
        b = io.BytesIO()
        wb.save(b)
        c = self._client()
        sede = self._ok(c.get(P + "/sedi", base_url=ENTE))["righe"][0]["id"]
        d = self._file(c, E + "/importa", b.getvalue())
        (m,) = d["sedi_mancanti"]
        self.assertEqual((m["riferimento"], m["righe"], m["ambiti_ammessi"]), ("Teleriscaldamento (foglio TLR)", 3, False))
        self._file(c, E + "/importa", b.getvalue(), conferma="1", abbinamenti=f'{{"{m["riferimento"]}": {sede}}}')
        self.assertEqual(self._file(c, E + "/importa", b.getvalue())["conteggi"]["invariate"], 3)  # abbinamento ricordato
        d = self._file(c, FO + "/consumi/importa", b.getvalue(), conferma="1")
        self.assertEqual((d["conteggi"]["nuove"], {x["vettore"] for x in d["anni"]}),
                         (3, {"Teleriscaldamento", "Teleraffrescamento", "Vapore"}))  # fmt: skip
        self.assertTrue(any("1 righe di energia elettrica" in x for x in d["avvisi"]))

    def test_3_permessi(self):
        self.permesso("mostra")
        try:
            c = self._client()
            z = self._ok(c.get(P + "/energia_convenzioni", base_url=ENTE))["righe"][0]["id"]
            self._ok(c.get(f"{FO}/convenzioni/{z}/punti", base_url=ENTE))
            for r in (c.put(f"{FO}/convenzioni/{z}/punti", base_url=ENTE, json={"contatori": []}),
                      c.post(FO + "/moduli/analizza", base_url=ENTE, json={}), c.get(FO + "/agevolazioni", base_url=ENTE),
                      c.post(FO + "/consumi/importa", base_url=ENTE), c.put(f"{FO}/convenzioni/{z}/mappatura", base_url=ENTE, json={})):  # fmt: skip
                self.assertEqual(r.status_code, 403)
        finally:
            self.permesso("usa")

    def test_4_dodicesimi(self):
        from routers.energia_forniture import dodicesimi

        for annuo in (12000, 100, 234325, 0.05):
            self.assertAlmostEqual(sum(dodicesimi(annuo)), annuo, places=6)


if __name__ == "__main__":
    unittest.main()
