"""Procedimento → Fascicolo dell'opera via HTTP (dati inventati).
    cd api/tests && python test_fascicolo_opera_api.py
"""

from __future__ import annotations

import hashlib
import io
import os
import unittest
import zipfile
from unittest import mock

from test_esecuzione_varianti_api import Base_, _utente, modello

from common.models import Bozza
from common.tests.test_ricerca_documenti import C1, scrivi

U = "/api/v1/fascicolo"


class Fascicolo(Base_):
    DOMINIO = "fascicolo.example.it"

    @classmethod
    def file(cls):
        scrivi(cls.radice, f"{C1}/29_Contratto/Contratto firmato.pdf", b"%PDF-1.4 contratto")
        scrivi(cls.radice, f"{C1}/54_Ultimazione/scansione.pdf", b"%PDF-1.4 fine")
        scrivi(cls.radice, f"{C1}/99_Archivio/vecchio.txt", b"vecchio")

    @classmethod
    async def altro(cls, db, ente):
        db.add(Bozza(ente_id=ente.id, contratto_id="1", modello_id=await modello(db, ente), tipologia_atto="CERTIFICATO", oggetto="Verbale", owner_id=await _utente(db, "paolo")))

    @staticmethod
    def attesi(r, i=0):
        return {a["codice"]: a for f in r["sezioni"][i]["fasi"] for a in f["attesi"]}

    def test_1_lettura(self):
        r = self.c()("get", f"{U}/1")
        a = self.attesi(r)
        self.assertEqual((a["29-contratto"]["stato"], a["54-ultimazione"]["stato"], a["47-consegna"]["stato"]), ("presente", "da_verificare", "mancante"))
        self.assertTrue(a["47-consegna"]["perche"] and "36/2023" in a["47-consegna"]["riferimento"])
        self.assertEqual((len(r["sezioni"]), r["sezioni"][0]["documenti"], [x["contratto_id"] for x in r["incarichi"]], r["amministratore"]), (1, 3, ["4"], False))
        r = self.c()("get", f"{U}/1", query_string={"incarichi": "tutti"})
        self.assertEqual((len(r["sezioni"]), "Direttore dei lavori" in r["sezioni"][1]["ruolo"], r["sezioni"][1]["cartella_trovata"]), (2, True, False))
        self.assertTrue(r["sezioni"][1]["avvisi"])
        self.c()("get", f"{U}/1", 422, query_string={"incarichi": "2"})  # non collegato
        self.c()("get", f"{U}/999", 404)

    def test_2_scelte(self):
        a = self.c()
        url = f"{U}/1/attesi/54-ultimazione"
        x = a("put", url, json={"abbinati": ["54_Ultimazione/scansione.pdf"]})
        self.assertEqual((x["stato"], x["a_mano"], x["versione"], x["scelto_da"]), ("presente", True, 1, "paolo"))
        a("put", url, 409, json={"abbinati": []})  # senza dire la versione letta
        a("put", url, 422, json={"non_necessario": True, "versione": 1})
        a("put", url, 422, json={"abbinati": ["../../../etc/passwd"], "versione": 1})
        a("put", url, 422, json={"abbinati": ["54_Ultimazione/non c'è.pdf"], "versione": 1})
        a("put", url, 422, json={"non_necessario": True, "motivo": "x", "abbinati": ["54_Ultimazione/scansione.pdf"], "versione": 1})
        x = a("put", url, json={"non_necessario": True, "motivo": "Consegna anticipata", "versione": 1})
        self.assertEqual((x["stato"], x["perche"], x["versione"]), ("non_necessario", "Consegna anticipata", 2))
        a("put", url, 409, json={"versione": 1})
        self.assertEqual(a("put", url, json={"versione": 2})["stato"], "da_verificare")
        a("put", f"{U}/1/attesi/non-esiste", 404, json={})

    def test_3_firme(self):
        r = self.c("lettore")("post", f"{U}/1/firme", json={"percorsi": ["29_Contratto/Contratto firmato.pdf", "../../../etc/passwd"]})
        self.assertEqual([x["testo"] for x in r["file"]], ["Nessuna firma digitale", "File non trovato"])
        self.assertIn("Non verifica", r["avvertenza"])

    def test_4_pacchetto(self):
        a = self.c()
        corpo = {"destinatario": "collaudatore", "descrizione": "Per il collaudo", "fasi": ["29", "54", "47"], "esclusi": [{"contratto_id": "1", "percorso": "54_Ultimazione/scansione.pdf"}]}
        r = a("post", f"{U}/1/pacchetti", json=corpo)
        z = zipfile.ZipFile(io.BytesIO(r.data))
        self.assertEqual(len(z.namelist()), 3)
        self.assertTrue(any(n.endswith("/29_Contratto/Contratto firmato.pdf") for n in z.namelist()))
        p = a("get", f"{U}/1/pacchetti")["pacchetti"][0]
        self.assertEqual((p["sha256"], p["dimensione"], p["documenti"], p["creato_da"], p["destinatario_nome"]), (hashlib.sha256(r.data).hexdigest(), len(r.data), 1, "paolo", "Collaudatore"))
        self.assertEqual(r.headers["X-Impronta-SHA256"], p["sha256"])
        self.assertGreaterEqual(p["mancanti"], 1)
        d = a("get", f"{U}/1/pacchetti/{p['id']}")
        self.assertEqual(d["contenuto"][0]["sha256"], hashlib.sha256(b"%PDF-1.4 contratto").hexdigest())
        a("get", f"{U}/2/pacchetti/{p['id']}", 404)
        a("post", f"{U}/1/pacchetti", 422, json={**corpo, "fasi": ["47"]})  # nessun file
        a("post", f"{U}/1/pacchetti", 422, json={**corpo, "fasi": ["88"]})
        a("post", f"{U}/1/pacchetti", 422, json={**corpo, "destinatario": "stampa"})
        tutto = zipfile.ZipFile(io.BytesIO(a("post", f"{U}/1/pacchetti", json={"destinatario": "archivio", "incarichi": ["4"]}).data))
        self.assertEqual(len(tutto.namelist()), 5)
        scrivi(self.radice, f"{C1}/58_Doc_Tecnica/grande.bin", os.urandom(1200000))
        with mock.patch.dict(os.environ, {"AURA_FASCICOLO_MAX_MB": "1"}):
            a("post", f"{U}/1/pacchetti", 413, json={"destinatario": "archivio"})
        self.assertEqual(len(a("get", f"{U}/1/pacchetti")["pacchetti"]), 2)  # quelli non riusciti non si registrano

    def test_5_attesi_dell_ente(self):
        admin, paolo = self.c("admin"), self.c()
        nuovo = {"fase": "29", "nome": "Patto di integrità", "parole": "integrit", "obbligo": "sempre"}
        paolo("post", f"{U}/attesi", 403, json=nuovo)
        self.assertFalse(paolo("get", f"{U}/attesi")["modificabile"])
        admin("post", f"{U}/attesi", 422, json={**nuovo, "fase": "88"})
        r = admin("post", f"{U}/attesi", 201, json=nuovo)
        mio = next(x for x in r["attesi"] if x["origine"] == "ente")
        self.assertEqual(self.attesi(paolo("get", f"{U}/1"))[mio["codice"]]["stato"], "da_verificare")  # nella fase c'è già un altro file
        r = admin("put", f"{U}/attesi/29-polizza", json={"fase": "29", "nome": "Polizza", "attivo": False})
        self.assertNotIn("29-polizza", self.attesi(paolo("get", f"{U}/1")))
        r = admin("delete", f"{U}/attesi/29-polizza")
        self.assertEqual(next(x for x in r["attesi"] if x["codice"] == "29-polizza")["origine"], "aura")
        r = admin("delete", f"{U}/attesi/{mio['codice']}")
        self.assertFalse(next(x for x in r["attesi"] if x["codice"] == mio["codice"])["attivo"])
        admin("delete", f"{U}/attesi/29-polizza", 404)
        admin("put", f"{U}/attesi/niente", 404, json=nuovo)

    def test_6_permessi(self):
        for chi in ("tecnico", "lettore"):  # «Usa» senza il contratto, e «Mostra»
            c = self.c(chi)
            self.assertFalse(c("get", f"{U}/1")["modificabile"])
            c("put", f"{U}/1/attesi/47-consegna", 403, json={})
            c("post", f"{U}/1/pacchetti", 403, json={"destinatario": "archivio"})
        self.sql("UPDATE gruppo_voci SET permesso='inattivo' WHERE voce='procedimento.fascicolo' AND permesso='mostra'")
        for p in ("1", "attesi", "1/pacchetti"):
            self.c("lettore")("get", f"{U}/{p}", 403)


if __name__ == "__main__":
    unittest.main()
