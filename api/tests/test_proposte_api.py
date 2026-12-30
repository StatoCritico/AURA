"""Modulo RUP («Contratti → Nuovi affidamenti») e attivazione degli amministrativi via HTTP (SQLite, campione
di common/dati_ente/prova.py), CIG e CUP dei contratti (20/12/2026):
- RUP (solo chi è nella tabella `rup`: altrimenti 403): più bozze, salvataggio parziale, natura dalla categoria,
  importi calcolati, allegati PDF (testo estratto, controllo degli importi), «Invia» con errori → 422 con il
  dizionario, «Invia» giusto → inviata ed e-mail agli Attivatori (Amministrazione → Organizzazione → Gruppi); CPV e CCNL non sono
  del RUP;
- amministrativo: titolo con titoli simili e conferma, CPV e CCNL (assistenze non installate: 503), presa in
  carico, respinta, assegnazione, creazione del contratto con cartella 01_Istruttoria (riepilogo, dichiarazioni,
  preventivo spostato dall'archivio);
- permessi: un RUP non vede i moduli di un altro e non può prendere in carico;
- CIG e CUP dei contratti.
Persone e indirizzi inventati.
    cd api/tests && python -m pytest test_proposte_api.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from test_contratti_api import ENTE, PASSWORD, P, _Base  # noqa: E402

from common import odt  # noqa: E402

PP = "/api/v1/contratti"
UTENTI = {  # nome utente -> (gruppo, e-mail, sigla)
    "rup.uno": ("RUP", "rup.uno@esempio.it", None),
    "rup.due": ("RUP", "rup.due@esempio.it", None),
    "amm.uno": ("AMMINISTRATIVI", "amm.uno@esempio.it", "AU"),
    "amm.due": ("AMMINISTRATIVI", "amm.due@esempio.it", "AD"),
    "amm.senza": ("AMMINISTRATIVI", "amm.senza@esempio.it", None),
}
COMPLETA = {
    "categoria": "L", "dec_nome": "Ing. Carla Esempio", "dec_email": "carla.esempio@esempio.it", "dec_esterno": False,
    "cse_nome": "Geom. Ugo Prova", "cse_esterno": True, "soa_categorie": ["og1", "OS28"], "tipo_intervento": "manutenzione_straordinaria",
    "cpv_rup": "45261000-4", "oggetto_rup": "Rifacimento della copertura del padiglione principale",
    "motivazione": "Infiltrazioni d'acqua nei reparti", "cup": ["J91B25000010005", "A12B26000000001"],
    "finanziamento": "regione", "opzione": True, "importo_opzioni": 10000, "data_completamento": "2027-06-30",
    "data_opzione": "2027-12-31", "sicurezza": "psc_specifico", "importo_base": 100000, "oneri_sicurezza": 5000,
    "sconto_tipo": "percentuale", "sconto_percentuale": 10, "manodopera_tipo": "euro", "manodopera_euro": 42000,
    "iva_percentuale": 22, "piu_preventivi": True, "numero_preventivi": 3, "operatore_nome": "Edilizia Esempio S.r.l.",
    "operatore_piva": "01234567890", "dichiara_esperienze": True, "dichiara_congruita": True,
}  # fmt: skip
ESTESO = "Lavori di rifacimento della copertura del padiglione principale dell'Ospedale di prova"
PRIMA_PRENDI = "Prima prendi in carico l'affidamento o assegnalo a un collega"
NON_RUP = "Il tuo utente non è registrato come RUP: chiedi all'ufficio amministrativo di aggiungerti"


def pdf_con_testo(righe):
    """PDF minimo con alcune righe di testo (Helvetica), leggibile da pypdf."""
    flusso = "BT /F1 11 Tf 50 750 Td 14 TL " + " ".join(f"({r}) '" for r in righe) + " ET"
    oggetti = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(flusso)} >>\nstream\n{flusso}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    out = "%PDF-1.4\n"
    posizioni = []
    for i, o in enumerate(oggetti, 1):
        posizioni.append(len(out.encode("latin-1")))
        out += f"{i} 0 obj\n{o}\nendobj\n"
    xref = len(out.encode("latin-1"))
    out += f"xref\n0 {len(oggetti) + 1}\n0000000000 65535 f \n" + "".join(f"{p:010d} 00000 n \n" for p in posizioni)
    out += f"trailer\n<< /Size {len(oggetti) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    return out.encode("latin-1")


class _ConLlm:
    """Le risorse dell'API con un modello linguistico finto (o nessuno)."""

    def __init__(self, vere, llm):
        self._vere, self.llm = vere, llm

    def __getattr__(self, nome):
        return getattr(self._vere, nome)


PREVENTIVO = pdf_con_testo(["Preventivo n. 12 - Edilizia Esempio S.r.l.", "Lavori a corpo euro 100.000,00",
                                "Oneri della sicurezza 5.000,00 euro", "Totale offerta 95.000,00 euro", "IVA 22%"])


class ProposteApi(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # dati del RUP cifrati nell'anagrafica (dichiarazioni di conflitto di interessi, 21/12/2026)
        cls.app.state.settings = cls.app.state.settings.model_copy(update={"chiave_cifratura": "chiave-di-prova-dich"})
        cls.archivio = tempfile.TemporaryDirectory()
        cls._radice_prima = os.environ.get("AURA_ARCHIVIO_CONTRATTI")
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = cls.archivio.name
        asyncio.run(cls._prepara())

    @classmethod
    def tearDownClass(cls):
        if cls._radice_prima is None:
            os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        else:
            os.environ["AURA_ARCHIVIO_CONTRATTI"] = cls._radice_prima
        cls.archivio.cleanup()
        super().tearDownClass()

    @classmethod
    async def _prepara(cls):
        from auth import password as pw
        from sqlalchemy import insert, select, text
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

        from common import gruppi as G
        from common.models import Ente, Ruolo, User
        from common.dati_ente.modelli import Rup

        motore = create_async_engine(cls.url)
        async with AsyncSession(motore) as db:
            ente = (await db.scalars(select(Ente).where(Ente.codice == "ausl"))).one()
            ente.smtp_json = {"host": "smtp.esempio.it", "mittente": "AURA <aura@esempio.it>"}
            from common.models import Modulo

            ente.moduli_json = list(Modulo.TUTTI)  # anche Atti: la dichiarazione si crea anche liberamente
            gruppi = await G.assicura_gruppi(db, ente.id)
            for nome, (gruppo, email, sigla) in UTENTI.items():
                u = User(ente_id=ente.id, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                         email=email, nome_completo="Alba Urbani" if sigla is None and gruppo == "AMMINISTRATIVI"
                         else nome.replace(".", " ").title(), sigla_contratti=sigla,  # Alba Urbani: iniziali già di amm.uno
                         ruoli=[Ruolo.REDATTORE])  # fmt: skip
                G.assegna(u, gruppi[gruppo])
                db.add(u)
            await db.flush()
            # attivatore scelto per le e-mail: amm.uno (amm.due resta fra gli Amministrativi, senza avviso)
            from common import destinatari_email as DE

            uno = (await db.scalars(select(User).where(User.username == "amm.uno", User.ente_id == ente.id))).one()
            await DE.imposta(db, ente.id, DE.ATTIVATORI, [uno.id])
            # il primo RUP è nella tabella rup; il secondo no: non può scrivere proposte (403)
            await db.execute(insert(Rup.__table__).values(id=50, nome="Rup Uno", email="rup.uno@esempio.it", attivo=True))
            # la tabella `rup` vera non ha tutte le colonne facoltative del modello (22/12/2026: errore 500 della
            # pagina «Nuovi affidamenti» con «Unknown column rup.createdAt»): qui come nelle installazioni reali
            for colonna in ("createdAt", "updatedAt", "titolo", "nome_firma"):
                await db.execute(text(f'ALTER TABLE rup DROP COLUMN "{colonna}"'))
            # anagrafica del RUP (dati inventati) e un professionista esterno (il CSE) in Operatori
            from common.cifratura import cifra
            from common.contratti.modelli import RupAnagrafica
            from common.dati_ente.modelli import Operatore

            db.add(RupAnagrafica(ente_id=ente.id, rup_id=50, email="rup.uno@esempio.it", nome="Rup", cognome="Uno",
                                 titolo="Ing.", forma="femminile", luogo_nascita="Paese di Prova (PR)",
                                 data_nascita_cifrata=cifra("1980-03-04", "chiave-di-prova-dich"),
                                 data_nascita_formato="gg/mm/aaaa",
                                 codice_fiscale_cifrato=cifra("UNORUP80C44H501X", "chiave-di-prova-dich"),
                                 unita_operativa="U.O. Attività Tecniche di Prova", articolo_uo="l’"))  # fmt: skip
            await db.execute(insert(Operatore.__table__).values(
                denominazione="Ugo Prova", tipo="professionista", codice_fiscale="PRVUGO70A01H501Z",
                ordine_professionale="dei Geometri", numero_iscrizione="1234"))  # fmt: skip
            # il gruppo RUP scrive atti (I miei atti «Usa»: nell'ente vero lo decide l'amministratore)
            from common.models import GruppoVoce

            await db.flush()
            gv = await db.get(GruppoVoce, (gruppi["RUP"].id, "atti.miei_atti"))
            if gv is None:
                db.add(GruppoVoce(gruppo_id=gruppi["RUP"].id, voce="atti.miei_atti", permesso="usa"))
            else:
                gv.permesso = "usa"
            # il modello unico delle dichiarazioni (pacchetto pacchetto/aura_dichiarazioni)
            from common import pacchetti as PK

            pacchetto = PK.leggi_pacchetto(PK.da_cartella(RADICE / "pacchetto" / "aura_dichiarazioni"))
            await PK.importa(db, ente.id, pacchetto)
            await db.commit()
            await db.execute(text("SELECT 1"))
        await motore.dispose()

    def _c(self, nome):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": nome, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _email(self, destinatario):
        return [r[0] for r in self._sql(f"SELECT oggetto FROM notifiche_email WHERE destinatario = '{destinatario}'")]

    def _scrivi(self, sql: str):
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        async def esegui():
            motore = create_async_engine(self.url)
            async with motore.begin() as c:
                await c.execute(text(sql))
            await motore.dispose()

        asyncio.run(esegui())

    def _errore(self, c, percorso, messaggio, corpo=None):
        r = c.post(PP + percorso, base_url=ENTE, json=corpo)
        self.assertEqual(r.status_code, 422, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["errore"], messaggio)
        return r.get_json()

    def _p(self, c, metodo, percorso, corpo=None, stato=200):
        r = getattr(c, metodo)(PP + percorso, base_url=ENTE, json=corpo)
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def _gp(self, c, percorso, atteso=200, **query):
        r = c.get(PP + percorso, base_url=ENTE, query_string=query)
        self.assertEqual(r.status_code, atteso, r.get_data(as_text=True))
        return r.get_json()

    def _allega(self, c, pid, contenuto, nome="preventivo.pdf", tipo="preventivo", stato=201):
        r = c.post(PP + f"/proposte/{pid}/allegati", base_url=ENTE, content_type="multipart/form-data",
                   data={"tipo": tipo, "file": (BytesIO(contenuto), nome)})  # fmt: skip
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def _pronta(self, rup, **altri):
        """Un modulo completo del RUP, con il preventivo, inviato."""
        b = self._p(rup, "post", "/proposte", {**COMPLETA, "finanziamento": "aziendale", "cup": None, **altri}, stato=201)
        self._allega(rup, b["id"], PREVENTIVO)
        self.assertEqual(self._gp(rup, f"/proposte/{b['id']}")["errori"], {})
        self._p(rup, "post", f"/proposte/{b['id']}/invia")
        return b["id"]

    def _attiva(self, amm, pid, prendi=True):
        if prendi:
            self._p(amm, "post", f"/proposte/{pid}/prendi")
        self._p(amm, "put", f"/proposte/{pid}/amministrativo", {"oggetto_esteso": ESTESO, "conferma_titolo": True,
                                                                "cpv": "45261000-4", "ccnl": "Edilizia industria"})  # fmt: skip

    def test_1_percorso_completo(self):
        rup, amm, altro_rup = self._c("rup.uno"), self._c("amm.uno"), self._c("rup.due")
        rif = self._gp(rup, "/proposte/riferimenti")
        self.assertEqual((rif["sono_rup"], rif["amministrativo"]), (True, False))
        # common.cpv e common.ccnl ci sono (integrazione del 20/12/2026)
        self.assertTrue(rif["cpv_disponibile"] and rif["ccnl_disponibile"])
        self.assertEqual(rif["soa_frequenti"], ["OG1", "OG11", "OS28", "OS30"])
        self.assertTrue(self._gp(amm, "/proposte/riferimenti")["amministrativo"])
        # due bozze in parallelo; la prima con un salvataggio parziale
        b = self._p(rup, "post", "/proposte", {}, stato=201)
        altra = self._p(rup, "post", "/proposte", {"oggetto_rup": "Urgente"}, stato=201)
        self.assertEqual((b["stato"], b["rup_email"], b["finanziamento"]), ("bozza", "rup.uno@esempio.it", "aziendale"))
        self.assertIn("categoria", b["errori"])
        pid = b["id"]
        s = self._p(rup, "put", f"/proposte/{pid}", {"oggetto_rup": "Tetto", "categoria": "l", "importo_base": 5})
        self.assertEqual((s["categoria"], s["natura"], s["importo_base"]), ("L", "lavori", 5.0))
        self.assertIn("soa_categorie", s["campi"])
        self.assertIn("oggetto_rup", s["errori"])
        self.assertEqual(len(self._gp(rup, "/proposte")["proposte"]), 2)
        # Invia con errori: 422 e dizionario; CPV e CCNL non sono del RUP
        r = rup.post(PP + f"/proposte/{pid}/invia", base_url=ENTE)
        self.assertEqual(r.status_code, 422)
        errori = r.get_json()["errori"]
        self.assertTrue({"oggetto_rup", "motivazione", "dec_nome", "allegati", "sicurezza"} <= set(errori))
        self.assertFalse({"cpv", "ccnl", "oggetto_esteso"} & set(errori))
        s = self._p(rup, "put", f"/proposte/{pid}", {"oggetto_esteso": "x", "cpv": "45000000-7", "ccnl": "x",
                                                    "rup_email": "altro@esempio.it"})  # fmt: skip
        self.assertEqual((s["oggetto_esteso"], s["cpv"], s["ccnl"], s["rup_email"]), (None, None, None, "rup.uno@esempio.it"))
        # gli altri non la vedono
        self._gp(altro_rup, f"/proposte/{pid}", atteso=404)
        self._gp(amm, f"/proposte/{pid}", atteso=404)  # bozza: non ancora agli amministrativi
        self.assertEqual(self._gp(altro_rup, "/proposte")["proposte"], [])
        # modulo completo, importi calcolati; il preventivo
        s = self._p(rup, "put", f"/proposte/{pid}", {**COMPLETA, "stato": "creata", "id": "ignorato"})
        self.assertEqual((s["errori"], s["stato"], s["cup"], s["soa_categorie"]),
                         ({"allegati": "Allega il preventivo (PDF o immagine)"}, "bozza", COMPLETA["cup"], ["OG1", "OS28"]))  # fmt: skip
        self.assertEqual((s["valore_complessivo"], s["importo_contrattuale"], s["sconto_euro"], s["manodopera_percentuale"]),
                         (115000.0, 95000.0, 10000.0, 40.0))  # fmt: skip
        self._allega(rup, pid, b"MZ eseguibile", nome="virus.exe", stato=415)
        self._allega(rup, pid, b"non un pdf", nome="finto.pdf", stato=415)
        a = self._allega(rup, pid, PREVENTIVO)
        self.assertTrue(a["allegati"][0]["testo_estratto"])
        self.assertEqual(a["proposta"]["errori"], {})
        self.assertTrue(a["proposta"]["controllo_importi"]["coerente"], a["proposta"]["controllo_importi"])
        foto = self._allega(rup, pid, b"\xff\xd8\xff\xe0 foto", nome="altro.jpg", tipo="altro_preventivo")
        r = rup.get(PP + f"/proposte/{pid}/allegati/{a['allegati'][0]['id']}", base_url=ENTE)
        self.assertEqual((r.status_code, r.data[:4]), (200, b"%PDF"))
        self.assertIn("attachment", r.headers["Content-Disposition"])
        r = rup.get(PP + f"/proposte/{pid}/allegati/{a['allegati'][0]['id']}?in_linea=1", base_url=ENTE)
        self.assertIn("inline", r.headers["Content-Disposition"])
        self._p(rup, "delete", f"/proposte/{pid}/allegati/{foto['allegati'][0]['id']}", stato=204)
        # soglia: opzioni comprese sotto 150.000 €
        s = self._p(rup, "put", f"/proposte/{pid}", {"importo_opzioni": 45000})
        self.assertIn("valore_complessivo", s["errori"])
        self._p(rup, "put", f"/proposte/{pid}", {"importo_opzioni": 10000})
        # Invia giusto: inviata, e-mail agli Attivatori (scelto amm.uno: non amm.due)
        # un raggruppamento è rifiutato all'invio come lo sarebbe all'attivazione (30/12/2026)
        buono = self._p(rup, "put", f"/proposte/{pid}", {"cpv_rup": "45000000-7"})["cpv_rup"]
        self.assertEqual(buono, "45000000-7")
        r = rup.post(PP + f"/proposte/{pid}/invia", base_url=ENTE)
        self.assertEqual((r.status_code, list(r.get_json()["errori"])), (422, ["cpv_rup"]))
        self.assertIn("raggruppamento", r.get_json()["errori"]["cpv_rup"])
        self._p(rup, "put", f"/proposte/{pid}", {"cpv_rup": "45261000-4"})
        i = self._p(rup, "post", f"/proposte/{pid}/invia")
        self.assertEqual(i["stato"], "inviata")
        self.assertIn("AURA – nuovo affidamento da Rup Uno: si può procedere", self._email("amm.uno@esempio.it"))
        self.assertEqual(self._email("amm.due@esempio.it"), [])
        self._p(rup, "put", f"/proposte/{pid}", {"note_rup": "x"}, stato=409)  # sola lettura
        self._p(rup, "delete", f"/proposte/{pid}", stato=409)
        self._p(rup, "delete", f"/proposte/{altra['id']}", stato=204)  # l'altra bozza
        # permessi: un RUP non prende in carico
        self._p(rup, "post", f"/proposte/{pid}/prendi", stato=403)
        self._gp(rup, "/proposte", atteso=403, vista="amministrativi")
        # amministrativo: la sezione parte dalle inviate
        elenco = self._gp(amm, "/proposte", vista="amministrativi")
        self.assertEqual(([x["id"] for x in elenco["proposte"]], elenco["conteggi"]), ([pid], {"inviata": 1}))
        # CPV e CCNL: proposte di AURA (common.cpv con il seme, common.ccnl con il suo seme)
        s = self._p(amm, "post", f"/proposte/{pid}/cpv/suggerisci", {})
        self.assertTrue(s["suggerimenti"] and all(x["codice"][:2] == "45" for x in s["suggerimenti"]))
        self.assertFalse(any(x["codice"].endswith("-0") for x in s["suggerimenti"]))
        self._p(amm, "post", f"/proposte/{pid}/ccnl/suggerisci", {})
        # Crea contratto senza presa in carico: 422, nulla di creato
        self._errore(amm, f"/proposte/{pid}/crea-contratto", PRIMA_PRENDI)
        pr = self._p(amm, "post", f"/proposte/{pid}/prendi")
        self.assertEqual((pr["stato"], pr["presa_da_nome"], pr["assegnatario_nome"]), ("presa_in_carico", "Amm Uno", "Amm Uno"))
        # titolo, CPV e CCNL mancanti: una sola risposta con tutto
        r = amm.post(PP + f"/proposte/{pid}/crea-contratto", base_url=ENTE)
        self.assertEqual((r.status_code, set(r.get_json()["errori"])), (422, {"oggetto_esteso", "cpv", "ccnl"}))
        # titoli simili (contratto 25L07 del campione: «Sostituzione caldaia…»; nessuno simile qui)
        sim = self._gp(amm, f"/proposte/{pid}/titoli-simili", titolo="Sostituzione della caldaia della sede")
        self.assertEqual(sim["simili"][0]["codice"], "25L07")
        self._p(amm, "put", f"/proposte/{pid}/amministrativo", {"oggetto_esteso": "  ", "conferma_titolo": True}, stato=422)
        self._p(amm, "put", f"/proposte/{pid}/amministrativo", {"cpv": "4526"}, stato=422)
        o = self._p(amm, "put", f"/proposte/{pid}/amministrativo", {"oggetto_esteso": ESTESO, "conferma_titolo": True,
                                                                    "cpv": "45261000-4", "ccnl": "Edilizia industria"})  # fmt: skip
        self.assertEqual((o["oggetto_esteso"], o["oggetto_compatto"], o["oggetto_confermato"], o["cpv"]),
                         (ESTESO, "LavoriRifacimento", True, "45261000-4"))  # fmt: skip
        self.assertIn("simili", o)
        # un titolo cambiato senza conferma toglie la conferma
        o = self._p(amm, "put", f"/proposte/{pid}/amministrativo", {"oggetto_esteso": ESTESO + " bis"})
        self.assertFalse(o["oggetto_confermato"])
        self._p(amm, "put", f"/proposte/{pid}/amministrativo", {"oggetto_esteso": ESTESO, "conferma_titolo": True})
        # controllo degli importi chiesto dall'amministrativo (modello non raggiungibile: resta il testo)
        ci = self._p(amm, "post", f"/proposte/{pid}/controllo-importi")
        self.assertIn(ci["metodo"], ("testo", "modello"))
        rs = self._p(amm, "post", f"/proposte/{pid}/respingi", {"motivo": "Manca il secondo preventivo"})
        self.assertEqual(rs["stato"], "respinta")
        self.assertTrue(any(x.startswith("AURA – affidamento respinto: Lavori di rif") for x in self._email("rup.uno@esempio.it")))
        self.assertTrue(any("rup.uno@esempio.it" in x for x in rs["avvisi"]), rs["avvisi"])  # a chi parte l'e-mail
        self.assertEqual(self._gp(rup, "/proposte")["proposte"][0]["stato"], "respinta")  # in cima all'elenco del RUP
        c = self._p(rup, "put", f"/proposte/{pid}", {"note_rup": "Aggiunto"})
        self.assertEqual((c["stato"], c["motivo_respinta"], c["modificabile"]), ("respinta", "Manca il secondo preventivo", True))
        self.assertEqual(self._p(rup, "post", f"/proposte/{pid}/invia")["stato"], "inviata")
        self.assertIn("AURA – affidamento corretto da Rup Uno: si può procedere", self._email("amm.uno@esempio.it"))
        # assegnatari e sigle
        a = self._gp(amm, "/proposte/assegnatari")
        self.assertEqual({x["username"]: x["sigla"] for x in a["assegnatari"]},
                         {"amm.uno": "AU", "amm.due": "AD", "amm.senza": None})  # fmt: skip
        id_due = next(x["id"] for x in a["assegnatari"] if x["username"] == "amm.due")
        id_senza = next(x["id"] for x in a["assegnatari"] if x["username"] == "amm.senza")
        self._p(amm, "post", f"/proposte/{pid}/assegna", {"assegnatario_id": id_senza}, stato=422)  # senza sigla
        self._p(amm, "post", f"/proposte/{pid}/assegna", {"assegnatario_id": "nessuno"}, stato=422)
        self._p(amm, "put", f"/proposte/sigle/{id_senza}", {"sigla": "AS"}, stato=403)  # solo l'amministratore
        ag = self._p(amm, "post", f"/proposte/{pid}/assegna", {"assegnatario_id": id_due})
        self.assertEqual((ag["stato"], ag["assegnatario_nome"], ag["presa_da_nome"]), ("presa_in_carico", "Amm Due", "Amm Uno"))
        self.assertIn("AURA – ti è stato assegnato un affidamento", self._email("amm.due@esempio.it"))
        # crea il contratto, senza corpo: con l'assegnatario registrato (il collega)
        cr = self._p(amm, "post", f"/proposte/{pid}/crea-contratto", stato=201)
        k = cr["contratto"]
        self.assertEqual((k["codice"], k["sigla_operatore"], k["stato"], k["origine"], k["tipo_sigla"]),
                         ("26L20", "AD", "istruttoria", "aura", "AD"))  # fmt: skip
        self.assertEqual((k["oggetto_compatto"], k["oggetto_esteso"], k["oggetto_rup"], k["titolo"]),
                         ("LavoriRifacimento", ESTESO, COMPLETA["oggetto_rup"], ESTESO))  # fmt: skip
        self.assertEqual((k["importo"], k["importo_base"], k["importo_opzioni"], k["importo_sicurezza"], k["importo_manodopera"]),
                         (95000.0, 100000.0, 10000.0, 5000.0, 42000.0))  # fmt: skip
        self.assertEqual((k["natura"], k["cpv"], k["ccnl"], k["sicurezza"], k["data_fine"], k["data_opzione"]),
                         ("lavori", "45261000-4", "Edilizia industria", "psc_specifico", "2027-12-31", "2027-12-31"))  # fmt: skip
        self.assertEqual((k["procedura"], k["proposta_id"], k["cse_nome"], k["operatore_id"]),
                         ("affidamento_diretto", pid, "Geom. Ugo Prova", 1))  # fmt: skip  (stessa partita IVA)
        self.assertEqual((k["rup_email"], k["referente_amministrativo"], k["dec_nome"]),
                         ("rup.uno@esempio.it", "amm.due@esempio.it", "Ing. Carla Esempio"))  # fmt: skip
        self.assertEqual((k["cup"], [x["codice"] for x in k["cup_tutti"]]), ("J91B25000010005", COMPLETA["cup"]))
        self.assertEqual(cr["cartella"], "CONTRATTI\\26\\L\\26L20_AD_LavoriRifacimento")
        cartella = Path(self.archivio.name) / "26" / "L" / "26L20_AD_LavoriRifacimento"
        self.assertEqual(sorted(p.name for p in (cartella / "01_Istruttoria").iterdir()),
                         ["01_DichiarazioneConflittoCSE_26L20.odt", "01_DichiarazioneConflittoDL_26L20.odt",
                          "01_DichiarazioneConflittoRUP_26L20.odt", "01_ModuloRUP_26L20.odt", "preventivo.pdf"])  # fmt: skip
        testi = {nome: odt.estrai_testo((cartella / "01_Istruttoria" / f"01_DichiarazioneConflitto{nome}_26L20.odt").read_bytes())
                 for nome in ("RUP", "DL", "CSE")}  # fmt: skip
        for testo in testi.values():
            self.assertIn(ESTESO, testo)
            self.assertIn("art. 16 del D.Lgs. 36/2023", testo)
        # RUP (dipendente): dati dell'anagrafica, decifrati, al femminile; CIG e CUP nella premessa
        for atteso in ("la sottoscritta Ing. Rup Uno, nata a Paese di Prova (PR) il 04/03/1980",
                       "Codice Fiscale UNORUP80C44H501X", "in servizio presso l’U.O. Attività Tecniche di Prova",
                       "DI INCOMPATIBILITÀ", "CUP: J91B25000010005, A12B26000000001", "art. 35-bis D.Lgs. 165/2001"):  # fmt: skip
            self.assertIn(atteso, testi["RUP"])
        # DL dipendente senza anagrafica: righe da completare
        self.assertIn("Ing. Carla Esempio, nato/a a …… il ……, Codice Fiscale ……", testi["DL"])
        self.assertIn("DL (Direttore dei Lavori)", testi["DL"])
        # CSE esterno: dichiarazione dei professionisti con i dati di Operatori
        for atteso in ("CSE (Coordinatore della Sicurezza in fase di Esecuzione), IN MERITO ALL'ASSENZA DI CAUSE DI "
                       "CONFLITTO DI INTERESSE E DI ASTENSIONE OBBLIGATORIA", "Codice Fiscale PRVUGO70A01H501Z",
                       "all'Albo dei Geometri", "al numero 1234", "Art. 2. Ambito di applicazione"):  # fmt: skip
            self.assertIn(atteso, testi["CSE"])
        self.assertNotIn("DI INCOMPATIBILITÀ", testi["CSE"])
        self.assertNotIn("UNORUP80C44H501X", testi["CSE"] + testi["DL"])
        modulo = odt.estrai_testo((cartella / "01_Istruttoria" / "01_ModuloRUP_26L20.odt").read_bytes())
        for atteso in ("OG1, OS28", "95.000,00 €", "45261000-4", "Edilizia Esempio S.r.l.", "Geom. Ugo Prova"):
            self.assertIn(atteso, modulo)
        self.assertEqual(len(cr["documenti"]), 5)
        self.assertTrue(any("dati anagrafici di Ing. Carla Esempio non trovati" in x for x in cr["avvisi"]), cr["avvisi"])
        self.assertFalse(any("non è nell'anagrafica" in x for x in cr["avvisi"]))
        self.assertIn("AURA – contratto 26L20 creato dal tuo modulo RUP", self._email("rup.uno@esempio.it"))
        self.assertIn("AURA – ti è stato assegnato il contratto 26L20", self._email("amm.due@esempio.it"))
        fin = self._gp(rup, f"/proposte/{pid}")
        self.assertEqual((fin["stato"], fin["contratto_codice"], fin["assegnatario_nome"]), ("creata", "26L20", "Amm Due"))
        # il preventivo è stato spostato: non più nell'archivio dell'app, si scarica dalla cartella del contratto
        self.assertTrue(fin["allegati"][0]["spostato_in"].endswith("01_Istruttoria/preventivo.pdf"))
        self.assertFalse(any(Path(self.cartella.name, "proposte").rglob("*.pdf")))
        r = rup.get(PP + f"/proposte/{pid}/allegati/{fin['allegati'][0]['id']}", base_url=ENTE)
        self.assertEqual((r.status_code, r.data[:4]), (200, b"%PDF"))
        self._p(amm, "post", f"/proposte/{pid}/crea-contratto", stato=409)  # già creato
        self._p(amm, "post", f"/proposte/{pid}/assegna", {"assegnatario_id": id_due}, stato=409)
        rp = self._p(amm, "post", f"/proposte/{pid}/cartella")
        self.assertTrue(any("esisteva già" in x for x in rp["avvisi"]))
        self.assertEqual(self._get(amm, f"/contratti/{k['id']}")["cup_tutti"][1]["principale"], False)

    def test_0_pagina_con_le_colonne_vere_di_rup(self):
        """Le due chiamate con cui si apre la pagina, per il RUP, l'amministrativo e l'admin."""
        for c, sono_rup in ((self._c("rup.uno"), True), (self._c("amm.uno"), False), (self._admin(), False)):
            self.assertEqual(self._gp(c, "/proposte/riferimenti")["sono_rup"], sono_rup)
            self.assertEqual(self._gp(c, "/proposte")["sono_rup"], sono_rup)

    def test_1b_dichiarazione_libera_da_atti(self):
        """Atti → Crea atto con il modello unico e il contratto 26L20 (creato nel test 1): oggetto e dati del RUP
        del contratto già compilati, ruolo RUP e forma femminile."""
        rup = self._c("rup.uno")
        modello = self._sql("SELECT id FROM modelli_atto WHERE codice = 'AURA_DICH_CONFLITTO'")[0][0]
        contratto = self._sql("SELECT id FROM contratti WHERE codice = '26L20'")
        if not contratto:
            self.skipTest("contratto 26L20 non creato (test 1)")
        r = rup.post("/api/v1/bozze", base_url=ENTE, json={"modello_id": modello, "contratto_id": str(contratto[0][0])})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        b = r.get_json()
        valori = b.get("valori") or b.get("valori_json") or {}
        risposte = b.get("risposte") or b.get("risposte_json") or {}
        self.assertEqual(valori.get("oggetto_contratto"), ESTESO)
        self.assertEqual((valori.get("dichiarante_nome"), valori.get("dichiarante_codice_fiscale")),
                         ("Ing. Rup Uno", "UNORUP80C44H501X"))  # fmt: skip
        self.assertEqual((risposte.get("ruoli"), risposte.get("genere")), (["rup"], "f"))
        self.assertEqual(valori.get("cup"), "J91B25000010005, A12B26000000001")  # tutti quelli del modulo
        self.assertGreater(b["precompilati"], 8)
        # chi può dichiarare, e la dichiarazione del CSE esterno con i dati di Operatori
        chi = rup.get("/api/v1/atti/dichiaranti", base_url=ENTE, query_string={"contratto_id": contratto[0][0]}).get_json()
        self.assertEqual([(x["sigla"], x["esterno"]) for x in chi], [("RUP", False), ("DL", False), ("CSE", True)])
        r = rup.post("/api/v1/bozze", base_url=ENTE, json={"modello_id": modello, "contratto_id": str(contratto[0][0]),
                                                          "dichiarante": "CSE"})  # fmt: skip
        b = r.get_json()
        self.assertEqual((b["risposte"]["ruoli"], b["risposte"]["esterno"]), (["cse"], True))
        self.assertEqual((b["valori"]["dichiarante_codice_fiscale"], b["valori"]["albo_numero"]), ("PRVUGO70A01H501Z", "1234"))
        self.assertNotIn("UNORUP80C44H501X", str(b["valori"]))  # mai i dati di un'altra persona

    def test_1c_stessa_persona_rup_e_dec(self):
        """La dichiarazione rifatta per un contratto in cui il RUP è anche DEC ha già i due ruoli."""
        rup, amm = self._c("rup.uno"), self._c("amm.uno")
        pid = self._pronta(rup, categoria="F", natura="fornitura", sicurezza="informativa_forniture", soa_categorie=None,
                           iva_percentuale=None, dec_nome="Ing. Rup Uno", dec_email="rup.uno@esempio.it")  # fmt: skip
        self._attiva(amm, pid)
        k = self._p(amm, "post", f"/proposte/{pid}/crea-contratto", stato=201)["contratto"]
        modello = self._sql("SELECT id FROM modelli_atto WHERE codice = 'AURA_DICH_CONFLITTO'")[0][0]
        r = self._admin().post("/api/v1/bozze", base_url=ENTE, json={"modello_id": modello, "contratto_id": str(k["id"])})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        b = r.get_json()
        self.assertEqual((b["risposte"]["ruoli"], b["risposte"]["genere"]), (["rup", "dec"], "f"))
        self.assertEqual(b["valori"]["dichiarante_codice_fiscale"], "UNORUP80C44H501X")

    def test_2_solo_i_rup_e_rup_tolto(self):
        rup, rup2, amm = self._c("rup.uno"), self._c("rup.due"), self._c("amm.uno")
        r = rup2.post(PP + "/proposte", base_url=ENTE, json={})
        self.assertEqual((r.status_code, r.get_json()["detail"]), (403, NON_RUP))
        e = self._gp(rup2, "/proposte")
        self.assertEqual((e["sono_rup"], e["messaggio"]), (False, NON_RUP))
        # il RUP tolto dalla tabella prima della creazione: 422, nessun contratto
        pid = self._pronta(rup, categoria="F", natura="fornitura", sicurezza="informativa_forniture",
                           soa_categorie=None, iva_percentuale=None, operatore_nome="Studio Tecnico Rossi",
                           operatore_piva=None)  # fmt: skip
        self._attiva(amm, pid)
        self._scrivi("UPDATE rup SET attivo = 0 WHERE id = 50")
        try:
            self._errore(amm, f"/proposte/{pid}/crea-contratto",
                         "rup.uno@esempio.it non è più fra i RUP attivi (Amministrazione → Organizzazione → RUP): aggiungilo o riattivalo "
                         "prima di creare il contratto")  # fmt: skip
            self.assertEqual(self._gp(amm, f"/proposte/{pid}")["stato"], "presa_in_carico")
            self._p(rup, "post", "/proposte", {}, stato=403)
        finally:
            self._scrivi("UPDATE rup SET attivo = 1 WHERE id = 50")
        cr = self._p(amm, "post", f"/proposte/{pid}/crea-contratto", stato=201)
        k = cr["contratto"]
        # fornitura: niente manodopera, IVA né CSE; l'operatore trovato nell'anagrafica per nome
        self.assertEqual((k["rup_email"], k["sigla_operatore"], k["natura"], k["importo_manodopera"], k["operatore_id"]),
                         ("rup.uno@esempio.it", "AU", "fornitura", None, 2))  # fmt: skip
        # presa in carico senza sigla: avviso; Crea contratto 422
        senza = self._c("amm.senza")
        pid2 = self._pronta(rup, categoria="I", natura=None, sicurezza="informativa_intellettuali")
        p2 = self._p(senza, "post", f"/proposte/{pid2}/prendi")
        self.assertTrue(any("sigla" in x for x in p2["avvisi"]))
        self.assertEqual(p2["natura"], "servizi_intellettuali")
        self._attiva(senza, pid2, prendi=False)
        self._p(senza, "post", f"/proposte/{pid2}/crea-contratto", stato=422)
        # incarico professionale (I): anche questo nasce in istruttoria (19/12/2026)
        pid3 = self._pronta(rup, categoria="I", natura=None, sicurezza="informativa_intellettuali")
        self._attiva(amm, pid3)
        k = self._p(amm, "post", f"/proposte/{pid3}/crea-contratto", stato=201)["contratto"]
        self.assertEqual((k["categoria"], k["stato"]), ("I", "istruttoria"))
        # bozza eliminabile solo dal suo RUP
        d = self._p(rup, "post", "/proposte", {}, stato=201)
        self._p(rup2, "delete", f"/proposte/{d['id']}", stato=404)
        self._p(rup, "delete", f"/proposte/{d['id']}", stato=204)

    def test_3_destinatari_email_e_utenze(self):
        rup, amm = self._c("rup.uno"), self._c("amm.uno")
        # categoria U (utenze): fuori dal modulo (19/12/2026): non è tra le categorie e non si può inviare
        rif = self._gp(rup, "/proposte/riferimenti")
        self.assertNotIn("U", [c["codice"] for c in rif["categorie"]])
        b = self._p(rup, "post", "/proposte", {**COMPLETA, "finanziamento": "aziendale", "cup": None, "categoria": "U",
                                               "natura": "fornitura", "sicurezza": "informativa_forniture",
                                               "soa_categorie": None}, stato=201)  # fmt: skip
        self._allega(rup, b["id"], PREVENTIVO)
        self.assertIn("utenze", self._gp(rup, f"/proposte/{b['id']}")["errori"]["categoria"])
        r = rup.post(PP + f"/proposte/{b['id']}/invia", base_url=ENTE)
        self.assertEqual(r.status_code, 422)
        # le e-mail degli Attivatori le configura solo l'amministratore
        self.assertEqual(amm.get("/api/v1/amministrazione/email-destinatari", base_url=ENTE).status_code, 403)
        # l'API degli Amministrativi: senza attivatori scelti (tabella vuota) ricevono tutti gli Amministrativi
        self._scrivi("DELETE FROM email_destinatari")
        self._pronta(rup)
        self.assertTrue(self._email("amm.due@esempio.it"))

    def test_3b_autocompletamento_dl_cse(self):
        """DL e CSE: affidatari di incarichi professionali con il ruolo attivo (campione: 23I34, Studio Tecnico
        Rossi, DL e CSE); la casella resta libera."""
        rup = self._c("rup.uno")
        for ruolo, tipo in (("dl", "Direttore dei lavori"), ("cse", "Coordinatore per la sicurezza in esecuzione")):
            r = self._gp(rup, "/proposte/persone", ruolo=ruolo)
            self.assertEqual([(x["nome"], x["contratti"], x["ruoli"]) for x in r["persone"]][:1],
                             [("Studio Tecnico Rossi", ["23I34"], [tipo])])  # fmt: skip
            self.assertTrue(all(not x["contratti"] for x in r["persone"][1:]))  # gli altri: dall'anagrafica
        self.assertEqual(self._gp(rup, "/proposte/persone", ruolo="dl", q="rossi")["persone"][0]["nome"], "Studio Tecnico Rossi")
        self.assertEqual(self._gp(rup, "/proposte/persone", ruolo="dl", q="bianchi")["persone"], [])
        self._gp(rup, "/proposte/persone", 422, ruolo="rup")
        # il DEC non conta; un ruolo chiuso o con la data di fine passata, o l'incarico in chiusura, sparisce
        self._scrivi("UPDATE ruoli SET data_fine = '2020-01-01' WHERE id = 1")
        self._scrivi("UPDATE ruoli SET tipo_ruolo = 'CSE' WHERE id = 2")  # sigla: riconosciuta
        try:
            con_incarico = lambda r: [x["nome"] for x in self._gp(rup, "/proposte/persone", ruolo=r)["persone"] if x["contratti"]]  # noqa: E731
            self.assertEqual(con_incarico("dl"), [])
            self.assertEqual(len(con_incarico("cse")), 1)
            self._scrivi("UPDATE contratti SET stato = 'chiusura' WHERE id = 4")
            self.assertEqual(con_incarico("cse"), [])
        finally:
            self._scrivi("UPDATE ruoli SET data_fine = NULL WHERE id = 1")
            self._scrivi("UPDATE ruoli SET tipo_ruolo = 'Coordinatore per la sicurezza in esecuzione' WHERE id = 2")
            self._scrivi("UPDATE contratti SET stato = 'verifica' WHERE id = 4")

    def test_3c_suggerimenti_dagli_operatori(self):
        """DL, CSE, DEC e operatore dall'anagrafica (22/12/2026): per nome, e-mail, partita IVA; l'operatore anche
        per la categoria dell'affidamento."""
        rup = self._c("rup.uno")
        # il RUP dell'anagrafica è un dipendente: trovato dall'e-mail
        r = self._gp(rup, "/proposte/persone", ruolo="dec", email="RUP.UNO@esempio.it")["persone"]
        self.assertEqual([(x["nome"], x["esterno"], x["email"]) for x in r], [("Rup Uno", False, "rup.uno@esempio.it")])
        self.assertEqual(self._gp(rup, "/proposte/persone", ruolo="dec", email="nessuno@esempio.it")["persone"], [])
        self._scrivi("UPDATE operatori SET pec = 'studio@pec.esempio.it' WHERE id = 2")
        r = self._gp(rup, "/proposte/persone", ruolo="dl", email="studio@pec.esempio.it")["persone"]
        self.assertEqual([(x["nome"], x["esterno"]) for x in r], [("Studio Tecnico Rossi", True)])
        # operatore: senza testo solo chi ha contratti nella categoria
        for cat in ("L", "I"):
            atteso = {x[0] for x in self._sql("SELECT DISTINCT o.denominazione FROM operatori o JOIN contratti c ON "
                                              f"c.operatore_id = o.id WHERE c.categoria = '{cat}' AND o.valido_al IS NULL")}  # fmt: skip
            trovati = self._gp(rup, "/proposte/operatori", categoria=cat)["operatori"]
            self.assertEqual({x["denominazione"] for x in trovati}, atteso)
            self.assertTrue(trovati and all(x["contratti_categoria"] > 0 for x in trovati))
        self.assertEqual(self._gp(rup, "/proposte/operatori")["operatori"], [])
        piva = self._sql("SELECT partita_iva FROM operatori WHERE partita_iva IS NOT NULL ORDER BY id")[0][0]
        r = self._gp(rup, "/proposte/operatori", q=f"IT {piva}", esatto="1")["operatori"]
        self.assertEqual([x["partita_iva"] for x in r], [piva])
        self.assertEqual(self._gp(rup, "/proposte/operatori", q=piva[:6], esatto="1")["operatori"], [])
        self.assertEqual(self._gp(rup, "/proposte/operatori", q="%%")["operatori"], [])  # niente caratteri jolly

    def test_3d_oneri_e_controllo_importi(self):
        """Predefiniti in %, oneri inclusi, e il controllo che non dice «coerenti» con il modulo vuoto."""
        rup = self._c("rup.uno")
        p = self._p(rup, "post", "/proposte", {}, stato=201)
        self.assertEqual((p["sconto_tipo"], p["manodopera_tipo"], p["oneri_sicurezza_tipo"], p["oneri_inclusi"]),
                         ("percentuale", "percentuale", "percentuale", False))  # fmt: skip
        pid = p["id"]
        a = self._allega(rup, pid, PREVENTIVO)["proposta"]["controllo_importi"]
        self.assertIsNone(a["coerente"], a)
        c = self._p(rup, "post", f"/proposte/{pid}/controllo-importi")
        self.assertIsNone(c["coerente"], c)
        self.assertIn(100000.0, [x["valore"] for x in c["individuati"]])
        s = self._p(rup, "put", f"/proposte/{pid}", {
            **COMPLETA, "importo_base": 105000, "oneri_inclusi": True, "oneri_sicurezza": 5000, "oneri_sicurezza_tipo": "euro"})
        self.assertEqual((s["importo_contrattuale"], s["valore_complessivo"], s["controllo_importi"]["coerente"]),
                         (95000.0, 115000.0, True), s["controllo_importi"])  # fmt: skip
        s = self._p(rup, "put", f"/proposte/{pid}", {"sconto_percentuale": 8, "importo_preventivo": 1})
        # l'importo del preventivo non si reinserisce: vale quello contrattuale calcolato
        self.assertEqual((s["controllo_importi"]["coerente"], s["importo_contrattuale"]), (False, 97000.0))
        self.assertEqual(float(self._sql(f"SELECT importo_preventivo FROM proposte_contratto WHERE id = '{pid}'")[0][0]), 97000.0)
        # offerta a prezzi unitari: dal totale offerto lo sconto all'indietro
        s = self._p(rup, "put", f"/proposte/{pid}", {"sconto_tipo": "offerta_pu", "importo_offerto": 95000})  # oneri inclusi, come la base
        self.assertEqual((s["sconto_euro"], s["sconto_percentuale"], s["importo_contrattuale"]), (10000.0, 10.0, 95000.0))
        s = self._p(rup, "put", f"/proposte/{pid}", {"oneri_sicurezza_tipo": "percentuale", "oneri_sicurezza_percentuale": 5})
        self.assertEqual((s["oneri_sicurezza"], s["importo_contrattuale"]), (5000.0, 95000.0))
        self._p(rup, "delete", f"/proposte/{pid}", stato=204)
        vuoto = self._p(rup, "post", "/proposte", {}, stato=201)["id"]
        self._allega(rup, vuoto, pdf_con_testo(["Proposta di affiancamento senza prezzi"]))
        c = self._p(rup, "post", f"/proposte/{vuoto}/controllo-importi")
        self.assertIsNone(c["coerente"])
        self.assertIn("non ha individuato importi", c["messaggi"][0])
        self._p(rup, "delete", f"/proposte/{vuoto}", stato=204)

    def test_3e_compila_dal_preventivo_cpv_e_compatto(self):
        """22/12/2026: gli importi compilati dal preventivo, il CPV proposto dal RUP e l'oggetto compatto dell'amministrativo."""
        rup, amm = self._c("rup.uno"), self._c("amm.uno")
        pid = self._p(rup, "post", "/proposte", {}, stato=201)["id"]
        self.assertEqual(self._gp(rup, f"/proposte/{pid}")["iva_percentuale"], 22)
        self._p(rup, "put", f"/proposte/{pid}", {"categoria": "L", "natura": "lavori", "cpv_rup": "45261000-4"})
        self._allega(rup, pid, PREVENTIVO)
        r = self._p(rup, "post", f"/proposte/{pid}/compila-importi", {})
        p = r["proposta"]
        self.assertEqual((p["importo_base"], p["oneri_sicurezza"], p["sconto_euro"], p["importo_contrattuale"]),
                         (100000.0, 5000.0, 10000.0, 95000.0), r)  # fmt: skip
        self.assertEqual((p["cpv_rup"], p["controllo_importi"]["coerente"]), ("45261000-4", True))
        self._p(rup, "put", f"/proposte/{pid}", {"importo_base": 120000})
        r = self._p(rup, "post", f"/proposte/{pid}/compila-importi", {})
        self.assertEqual((r["compilati"].get("importo_base"), r["proposta"]["importo_base"]), (None, 120000.0))
        r = self._p(rup, "post", f"/proposte/{pid}/compila-importi", {"sostituisci": True})
        self.assertEqual(r["proposta"]["importo_base"], 100000.0)
        # proposte CPV immediate, senza il modello
        s = self._p(rup, "post", f"/proposte/{pid}/cpv/suggerisci", {"testo": "rifacimento copertura", "natura": "lavori", "rapido": True})
        self.assertTrue(s, s)
        c = {**COMPLETA, "manodopera_tipo": "euro"}
        self._p(rup, "put", f"/proposte/{pid}", {**c, "cup": None})
        self._p(rup, "post", f"/proposte/{pid}/invia")
        self._p(amm, "post", f"/proposte/{pid}/prendi")
        o = self._p(amm, "put", f"/proposte/{pid}/amministrativo", {"oggetto_esteso": ESTESO})
        self.assertEqual(o["oggetto_compatto"], "LavoriRifacimento")
        self._p(amm, "put", f"/proposte/{pid}/amministrativo", {"oggetto_compatto": "Non Valido"}, stato=422)
        o = self._p(amm, "put", f"/proposte/{pid}/amministrativo", {"oggetto_compatto": "Copertura_Padiglione"})
        o = self._p(amm, "put", f"/proposte/{pid}/amministrativo", {"oggetto_esteso": ESTESO + " bis"})
        self.assertEqual(o["oggetto_compatto"], "Copertura_Padiglione")  # quello scritto a mano resta
        self._p(amm, "post", f"/proposte/{pid}/compila-importi", {}, stato=403)
        self._p(amm, "post", f"/proposte/{pid}/respingi", {"motivo": "Prova"})
        self._p(rup, "delete", f"/proposte/{pid}", stato=409)  # respinta: si corregge, non si elimina

    def test_3f_motivazione_dal_preventivo(self):
        """23/12/2026: la bozza della motivazione dal preventivo e dagli appunti del RUP; non si salva da sola."""
        import routers.proposte as rp

        class Llm:
            chiamate: list = []
            errore = False

            async def dati_json(self, sistema, testo, schema, *, interattiva=False):
                self.chiamate.append(testo)
                if self.errore:
                    raise RuntimeError("modello fermo")
                return {"motivazione": "La copertura perde. [DA COMPLETARE: da quando]", "da_completare": ["Da quando"]}

        rup, amm = self._c("rup.uno"), self._c("amm.uno")
        pid = self._p(rup, "post", "/proposte", {}, stato=201)["id"]
        via = f"/proposte/{pid}/motivazione/suggerisci"
        self._p(rup, "post", via, {}, stato=422)  # nessun preventivo
        self._p(rup, "put", f"/proposte/{pid}", {"natura": "lavori", "oggetto_rup": "Copertura del padiglione"})
        self._allega(rup, pid, PREVENTIVO)
        vere, llm = rp.risorse, Llm()
        try:
            rp.risorse = lambda: _ConLlm(vere(), None)
            self._p(rup, "post", via, {}, stato=503)
            rp.risorse = lambda: _ConLlm(vere(), llm)
            r = self._p(rup, "post", via, {"appunti": "infiltrazioni in corsia"})
            self.assertEqual((r["testo"], r["da_completare"], len(r["file"])),
                             ("La copertura perde. [DA COMPLETARE: da quando]", ["Da quando"], 1))  # fmt: skip
            for atteso in ("Copertura del padiglione", "infiltrazioni in corsia", "Totale offerta"):
                self.assertIn(atteso, llm.chiamate[-1])
            self.assertIsNone(self._gp(rup, f"/proposte/{pid}")["motivazione"])
            llm.errore = True
            self._p(rup, "post", via, {}, stato=502)
            self._p(amm, "post", via, {}, stato=404)  # bozza del RUP: l'attivatore non la vede
        finally:
            rp.risorse = vere
        righe = self._sql("SELECT COUNT(*) FROM audit_log WHERE azione = 'PROPONE_MOTIVAZIONE'")
        self.assertEqual(righe[0][0], 1)

    def test_4c_aggiungi_contratto_con_cartella(self):
        """«Aggiungi contratto» (21/12/2026): accordo quadro con l'oggetto compatto proposto da AURA e la cartella
        con la fase 01_Istruttoria nell'archivio CONTRATTI."""
        c = self._c("tecnico")
        aq = self._sql("SELECT id FROM tipi_contratto WHERE sigla = 'AQ'")[0][0]
        r = c.post(PP + "/contratti?cartella=1", base_url=ENTE, json={
            "anno": 2026, "categoria": "S", "sigla_operatore": "AS", "tipo_contratto_id": aq,
            "oggetto_esteso": "Manutenzione del verde delle sedi di pianura"})  # fmt: skip
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        n = r.get_json()
        self.assertEqual(n["oggetto_breve"], "ManutenzioneVerdeSedi")
        self.assertTrue(n["cartella"], n)
        self.assertTrue((Path(self.archivio.name) / n["cartella"].replace("\\", "/") / "01_Istruttoria").is_dir(), n)
        # senza ?cartella la cartella non si crea (come prima)
        r = c.post(PP + "/contratti", base_url=ENTE, json={"anno": 2026, "categoria": "S", "sigla_operatore": "AS",
                                                             "oggetto_esteso": "Pulizia dei vetri delle sedi"})  # fmt: skip
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertNotIn("cartella", r.get_json())

    def test_4_contratto_campi_nuovi(self):
        c = self._c("tecnico")
        r = self._get(c, "/riferimenti")
        self.assertIn("affidamento_diretto", [x["codice"] for x in r["procedure"]])
        self.assertIn("regione", [x["codice"] for x in r["finanziamenti"]])
        self.assertEqual(r["categorie_accordo_quadro"], ["L", "S"])
        self.assertIn("lavori", [x["codice"] for x in r["nature"]])
        k = self._invia(c, "put", "/contratti/1", {"cpv": "45331000-6", "natura": "lavori", "ccnl": "Metalmeccanici",
                                                   "finanziamento": ["regione", "stato"]})  # fmt: skip
        self.assertEqual((k["cpv"], k["natura"], k["ccnl"], k["finanziamento"]),
                         ("45331000-6", "lavori", "Metalmeccanici", "stato,regione"))  # fmt: skip
        self._invia(c, "put", "/contratti/1", {"cpv": "4533"}, stato=422)
        self._invia(c, "put", "/contratti/1", {"natura": "altro"}, stato=422)
        self._invia(c, "post", "/contratti", {"anno": 2026, "categoria": "F", "oggetto_breve": "X",
                                              "titolo": "X", "tipo_contratto_id": 1}, stato=422)  # AQ solo L o S

    def test_4b_assistenze_cpv_ccnl(self):
        """Con i pacchetti common.cpv e common.ccnl (qui finti, in sys.modules) l'endpoint della proposta compone
        il testo (oggetto e motivazione; preventivi come contesto) e passa natura e CPV."""
        import types
        from dataclasses import dataclass

        chiamate = {}

        @dataclass
        class Suggerimento:
            codice: str
            descrizione: str
            percorso: list
            punteggio: float
            motivo: str
            parole: list

        async def cpv(testo, natura, limite=5, sessione=None, *, contesto=None, llm=None):
            chiamate["cpv"] = (testo, natura, limite, contesto)
            return [Suggerimento("45261000-4", "Lavori di copertura", [("45000000-7", "Lavori")], 0.9, "parole", ["copertura"])]

        class Ccnl:
            def come_dict(self):
                return {"codice": "F012", "titolo": "Edilizia industria", "punteggio": 0.8}

        async def ccnl(testo, natura, cpv=None, limite=5, sessione=None, *, contesto=None, llm=None):
            chiamate["ccnl"] = (natura, cpv)
            return [Ccnl()]

        finti = {"common.cpv": types.SimpleNamespace(suggerisci=cpv, proponibile=lambda c: c != "45000000-7"),
                 "common.ccnl": types.SimpleNamespace(suggerisci=ccnl)}  # fmt: skip
        vecchi = {k: sys.modules.get(k) for k in finti}
        sys.modules.update(finti)
        try:
            rup, amm = self._c("rup.uno"), self._c("amm.uno")
            pid = self._pronta(rup)
            self.assertTrue(self._gp(amm, "/proposte/riferimenti")["cpv_disponibile"])
            r = self._p(amm, "post", f"/proposte/{pid}/cpv/suggerisci", {"testo": "Tetto"})
            self.assertEqual((r["suggerimenti"][0]["codice"], r["suggerimenti"][0]["percorso"]),
                             ("45261000-4", [["45000000-7", "Lavori"]]))  # fmt: skip
            testo, natura, limite, contesto = chiamate["cpv"]
            self.assertTrue(testo.startswith("Tetto") and "Infiltrazioni" in testo)
            self.assertEqual((natura, limite), ("lavori", 5))
            self.assertIn("Totale offerta", contesto)
            self._p(amm, "post", f"/proposte/{pid}/prendi")
            self._p(amm, "put", f"/proposte/{pid}/amministrativo", {"cpv": "45000000-7"}, stato=422)  # raggruppamento
            self._p(amm, "put", f"/proposte/{pid}/amministrativo", {"cpv": "45261000-4"})
            r = self._p(amm, "post", f"/proposte/{pid}/ccnl/suggerisci")
            self.assertEqual(r["suggerimenti"][0]["codice"], "F012")
            self.assertEqual(chiamate["ccnl"], ("lavori", ["45261000-4"]))
        finally:
            for k, v in vecchi.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v

    def test_5_cig(self):
        c = self._c("tecnico")
        tutti = self._get(c, "/contratti/1/cig")
        self.assertEqual([x["cig"] for x in tutti["cig"]], ["B123456789"])
        self.assertFalse(tutti["cig"][0]["valido"])  # il CIG del campione non torna
        r = c.post(P + "/contratti/1/cig", base_url=ENTE, json={"cig": "945275977F"})
        self.assertEqual(r.status_code, 422)
        self.assertIn("controllo", r.get_json()["detail"])
        n = self._invia(c, "post", "/contratti/1/cig", {"cig": "7873253de6", "tipo": "lotto"}, stato=201)
        self.assertEqual((n["cig"], n["sistema"], n["valido"], n["principale"]), ("7873253DE6", "simog", True, False))
        self._invia(c, "post", "/contratti/4/cig", {"cig": "7873253DE6"}, stato=409)  # di un altro contratto
        self._invia(c, "post", "/contratti/1/cig", {"cig": "7873253DE6"}, stato=409)  # già qui
        # il nuovo principale: uno solo, contratti.cig aggiornato
        p = self._invia(c, "put", f"/cig/{n['id']}", {"tipo": "principale"})
        self.assertTrue(p["principale"])
        k = self._get(c, "/contratti/1")
        self.assertEqual(k["cig"], "7873253DE6")
        self.assertEqual([x["cig"] for x in k["cig_tutti"] if x["principale"]], ["7873253DE6"])
        self.assertEqual(self._get(c, "/contratti/1/dati-atto")["cig_tutti"], ["B123456789", "7873253DE6"])
        # primo CIG di un contratto senza CIG: diventa il principale
        z = self._invia(c, "post", "/contratti/4/cig", {"cig": "Z43256D3A4"}, stato=201)
        self.assertEqual(self._get(c, "/contratti/4")["cig"], "Z43256D3A4")
        g = self._get(c, "/cig/codice/Z43256D3A4")
        self.assertEqual(g["contratto"]["codice"], "23I34")
        self.assertIn("7873253DE6", self._get(c, "/cig/codice/7873253DE7")["correzioni"])
        # forza: un CIG che non torna, con una nota
        f = self._invia(c, "post", "/contratti/4/cig", {"cig": "945275977F", "forza": True}, stato=201)
        self.assertIn("non torna", f["note"])
        # chiusura del principale: contratti.cig si svuota; la ricerca trova anche i CIG non principali
        self._invia(c, "delete", f"/cig/{z['id']}", stato=204)
        self.assertIsNone(self._get(c, "/contratti/4")["cig"])
        self.assertEqual(self._codici(c, q="945275977f"), ["23I34"])
        # PUT del contratto con cig: la tabella segue
        self._invia(c, "put", "/contratti/4", {"cig": "B16115C15A"})
        self.assertEqual([x["cig"] for x in self._get(c, "/contratti/4/cig")["cig"] if x["principale"]], ["B16115C15A"])
        self._invia(c, "put", "/contratti/4", {"cig": "B123456789"}, stato=422)  # non valido
        self._invia(c, "put", "/contratti/3", {"cig": "B16115C15A"}, stato=409)

    def test_6_cup(self):
        c = self._c("tecnico")
        self.assertEqual([x["codice"] for x in self._get(c, "/contratti/1/cup")["cup"]], ["J91B25000010005"])
        n = self._invia(c, "post", "/contratti/1/cup", {"codice": "a12b26000000009", "descrizione": "Progetto"}, stato=201)
        self.assertEqual((n["codice"], n["principale"]), ("A12B26000000009", False))
        self._invia(c, "post", "/contratti/1/cup", {"codice": "A12B26000000009"}, stato=409)
        self._invia(c, "post", "/contratti/1/cup", {"codice": "X"}, stato=422)
        self._invia(c, "put", f"/contratti/1/cup/{n['cup_id']}", {"principale": True})
        k = self._get(c, "/contratti/1")
        self.assertEqual((k["cup"], [x["principale"] for x in k["cup_tutti"]]), ("A12B26000000009", [True, False]))
        # lo stesso CUP su un altro contratto dello stesso progetto
        self._invia(c, "post", "/contratti/4/cup", {"cup_id": n["cup_id"]}, stato=201)
        self.assertEqual(self._get(c, "/contratti/4")["cup"], "A12B26000000009")
        self.assertEqual(next(x for x in self._get(c, "/cup", q="a12b")["cup"] if x["codice"] == "A12B26000000009")["contratti"], 2)
        self._invia(c, "put", f"/cup/{n['cup_id']}", {"descrizione": "Progetto aggiornato"})
        self._invia(c, "delete", f"/contratti/1/cup/{n['cup_id']}", stato=204)
        self.assertIsNone(self._get(c, "/contratti/1")["cup"])
        self._invia(c, "put", "/contratti/1", {"cup": "J91B25000010005"})
        self.assertEqual(self._get(c, "/contratti/1")["cup"], "J91B25000010005")
        self._invia(c, "put", "/contratti/1", {"cup": "sbagliato"}, stato=422)
        self._invia(c, "post", "/cup", {"codice": "B12C26000000001"}, stato=201)
        self._invia(c, "post", "/cup", {"codice": "B12C26000000001"}, stato=409)

    def _admin(self):
        """Il client di «tecnico» nel gruppo ADMIN."""
        async def admin():
            from sqlalchemy import select
            from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

            from common import gruppi as G
            from common.models import User

            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                for u in (await db.scalars(select(User).where(User.username == "tecnico"))).all():
                    G.assegna(u, (await G.assicura_gruppi(db, u.ente_id))["ADMIN"])
                await db.commit()
            await motore.dispose()

        asyncio.run(admin())
        return self._client()

    def test_7_attivatori_solo_amministrativi(self):
        """Gli Attivatori si scelgono solo fra gli Amministrativi (20/12/2026)."""
        c = self._admin()
        uid = {n: self._sql(f"SELECT id FROM users WHERE username = '{n}'")[0][0] for n in ("amm.due", "rup.uno")}
        r = c.get("/api/v1/amministrazione/email-destinatari", base_url=ENTE)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        att = next(t for t in r.get_json()["tipi"] if t["codice"] == "attivatori")
        self.assertEqual({u["username"] for u in att["candidati"]}, {"amm.uno", "amm.due", "amm.senza"})
        self.assertEqual(att["solo_gruppo"], "Amministrativi")
        url = "/api/v1/amministrazione/email-destinatari/attivatori"
        r = c.put(url, base_url=ENTE, json={"utenti": [uid["amm.due"], uid["rup.uno"]]})
        self.assertEqual(r.status_code, 422)
        self.assertIn("solo fra gli utenti attivi del gruppo Amministrativi", r.get_data(as_text=True))
        r = c.put(url, base_url=ENTE, json={"utenti": [uid["amm.due"]]})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        att = next(t for t in r.get_json()["tipi"] if t["codice"] == "attivatori")
        self.assertEqual([e["email"] for e in att["effettivi"]], ["amm.due@esempio.it"])
        # una scelta di prima fuori dal gruppo (es. utente spostato) non riceve: vale il ripiego (Amministrativi)
        self._scrivi(f"UPDATE email_destinatari SET user_id = '{uid['rup.uno']}'")
        att = next(t for t in c.get("/api/v1/amministrazione/email-destinatari", base_url=ENTE).get_json()["tipi"]
                   if t["codice"] == "attivatori")  # fmt: skip
        self.assertEqual({e["email"] for e in att["effettivi"]},
                         {"amm.uno@esempio.it", "amm.due@esempio.it", "amm.senza@esempio.it"})  # fmt: skip
        uno = self._sql("SELECT id FROM users WHERE username = 'amm.uno'")[0][0]
        self.assertEqual(c.put(url, base_url=ENTE, json={"utenti": [uno]}).status_code, 200)  # come all'inizio


    def test_8_interim_carta_docx_e_operatore(self):
        """RUP con un'unità ad interim: la sceglie, la carta intestata ha i dati di quella; documenti in .docx (o .odt se la
        conversione non va); operatore non censito aggiunto dopo e collegato al contratto (23/12/2026)."""

        class Converter:
            async def converti(self, contenuto, nome, formato):
                return formato.encode() + contenuto

        rup, amm, admin = self._c("rup.uno"), self._c("amm.uno"), self._admin()
        ids = []
        for codice, nome, tel in (("UA", "U.O. Prima Esempio", "000 1"), ("UB", "U.O. Seconda Esempio", "000 2")):
            r = admin.post("/api/v1/ente/strutture", base_url=ENTE, json={"codice": codice, "descrizione": nome, "telefono": tel, "fax": "000 9"})
            self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
            ids.append(r.get_json()["id"])
        self._p(admin, "put", "/rup/50", {"unita": [{"struttura_id": i} for i in ids]}, stato=422)  # due principali
        self._p(admin, "put", "/rup/50", {"unita": [{"struttura_id": "x"}]}, stato=422)
        d = self._p(admin, "put", "/rup/50", {"unita": [{"struttura_id": ids[1], "interim": True}, {"struttura_id": ids[0]}],
                                              "qualifica": "Dirigente Ingegnere"})  # fmt: skip
        self.assertEqual([(u["id"], u["interim"]) for u in d["unita_operative"]], [(ids[0], False), (ids[1], True)])
        self.assertEqual((d["unita_operativa"], d["qualifica"]), ("U.O. Prima Esempio", "Dirigente Ingegnere"))
        self._p(admin, "put", "/rup/50", {"unita_operativa": "Altra"}, stato=422)
        e = admin.get("/api/v1/ente", base_url=ENTE).get_json()
        self.assertEqual((e["formato_documenti"], e["carta_intestata"]), ("docx", None))
        carta = odt.nuovo_odt(["{{uo_nome}} tel. {{uo_telefono}} fax {{uo_fax}}", ""])
        r = admin.post("/api/v1/ente/carta-intestata", base_url=ENTE, content_type="multipart/form-data", data={"file": (BytesIO(carta), "carta.odt")})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        prima = getattr(self.app.state, "documenti", None)
        self.app.state.documenti = Converter()
        try:
            self.assertEqual(len(self._gp(rup, "/proposte/riferimenti")["unita_operative"]), 2)
            nuovo = {**COMPLETA, "finanziamento": "aziendale", "cup": None, "operatore_id": None, "operatore_nome": "Ditta Mai Vista", "operatore_piva": "00743110157"}
            b = self._p(rup, "post", "/proposte", nuovo, stato=201)
            self._allega(rup, b["id"], PREVENTIVO)
            r = rup.post(PP + f"/proposte/{b['id']}/invia", base_url=ENTE)
            self.assertEqual((r.status_code, list(r.get_json()["errori"])), (422, ["struttura_id"]))
            self._p(rup, "put", f"/proposte/{b['id']}", {"struttura_id": "x"}, stato=422)
            s = self._p(rup, "put", f"/proposte/{b['id']}", {"struttura_id": ids[1]})
            self.assertEqual(s["struttura_nome"], "U.O. Seconda Esempio")
            i = self._p(rup, "post", f"/proposte/{b['id']}/invia")
            self.assertEqual(i["operatore_da_censire"]["denominazione"], "Ditta Mai Vista")
            self._attiva(amm, b["id"])
            cr = self._p(amm, "post", f"/proposte/{b['id']}/crea-contratto", stato=201)
        finally:
            self.app.state.documenti = prima
        self.assertEqual(cr["operatore_da_censire"]["tipo"], "impresa")
        file = [Path(self.archivio.name, *Path(x).parts) for x in cr["documenti"] if "Dichiarazione" in x or "ModuloRUP" in x]
        self.assertTrue(file and all(f.suffix == ".docx" and f.is_file() for f in file), file)
        testo = {f.name: odt.estrai_testo(f.read_bytes().removeprefix(b"docx")) for f in file}
        t = next(v for k, v in testo.items() if "ConflittoRUP" in k)
        self.assertTrue(t.startswith("U.O. Seconda Esempio tel. 000 2 fax 000 9\nDICHIARAZIONE DEL RUP"), t[:200])
        self.assertIn("Dirigente Ingegnere in servizio presso l’U.O. Prima Esempio e, con incarico ad interim, presso l’U.O. Seconda Esempio,", " ".join(t.split()))
        self.assertTrue(testo[next(k for k in testo if "ConflittoCSE" in k)].startswith("U.O. Seconda Esempio"))  # anche l'esterno
        # l'operatore si aggiunge e si collega
        o = self._p(admin, "post", "/operatori", {"denominazione": "Ditta Mai Vista", "partita_iva": "00743110157"}, stato=201)
        self.assertEqual(self._p(admin, "post", f"/proposte/{b['id']}/operatore", {"operatore_id": o["id"]})["contratto_codice"], cr["contratto"]["codice"])
        self.assertEqual(self._sql(f"SELECT operatore_id FROM contratti WHERE id = {cr['contratto']['id']}")[0][0], o["id"])
        self._p(admin, "post", f"/proposte/{b['id']}/operatore", {"operatore_id": 999999}, stato=404)
        r = admin.put("/api/v1/ente", base_url=ENTE, json={"formato_documenti": "odt"})
        self.assertEqual(r.get_json()["formato_documenti"], "odt")
        self._scrivi("UPDATE rup_anagrafica SET unita_json = NULL WHERE rup_id = 50")
        self._scrivi("UPDATE enti SET carta_intestata = NULL, carta_intestata_nome = NULL")


class SigleAdmin(_Base):
    """La sigla la assegna l'amministratore (ruolo ADMIN), unica."""

    def _sigla(self, c, uid, corpo, stato=200):
        r = c.put(PP + f"/proposte/sigle/{uid}", base_url=ENTE, json=corpo)
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True))
        return r.get_json()

    def test_sigla(self):
        async def admin():
            from sqlalchemy import select
            from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

            from common import gruppi as G
            from common.models import Ente, User

            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                ausl = await db.scalar(select(Ente.id).where(Ente.codice == "ausl"))
                for u in (await db.scalars(select(User).where(User.username == "tecnico"))).all():
                    gruppi = await G.assicura_gruppi(db, u.ente_id)
                    G.assegna(u, gruppi["ADMIN"])
                    if u.ente_id == ausl:
                        a = User(ente_id=ausl, username="amm.sigla", origine="LOCALE", nome_completo="Amm Sigla", ruoli=[])
                        db.add(a)
                        G.assegna(a, gruppi["AMMINISTRATIVI"])
                await db.commit()
            await motore.dispose()

        asyncio.run(admin())
        c = self._client()
        uid = self._sql("SELECT id FROM users WHERE username = 'tecnico' AND ente_id = (SELECT id FROM enti WHERE codice = 'ausl')")[0][0]
        self.assertEqual(self._sigla(c, uid, {"sigla": "TE"})["sigla"], "TE")
        self._sigla(c, uid, {"sigla": "te"}, stato=422)
        # 23/12/2026: all'accesso l'amministratore vede gli Amministrativi senza sigla
        amm = self._sql("SELECT u.id FROM users u JOIN gruppi g ON g.id = u.gruppo_id WHERE g.codice = 'AMMINISTRATIVI' "
                        "AND u.attivo AND u.ente_id = (SELECT id FROM enti WHERE codice = 'ausl') ORDER BY u.username")  # fmt: skip
        self.assertTrue(amm)
        mancanti = lambda: {x["id"] for x in c.get(PP + "/proposte/sigle/mancanti", base_url=ENTE).json["utenti"]}  # noqa: E731
        sigla = lambda: self._sql(f"SELECT sigla_contratti FROM users WHERE id = '{amm[0][0]}'")[0][0]  # noqa: E731
        self._sigla(c, amm[0][0], {"sigla": None})
        self.assertNotIn(amm[0][0], mancanti())  # iniziale di nome e cognome, scritta da AURA
        iniziali = sigla()
        self.assertRegex(iniziali, "^[A-Z]{2}$")
        self._sigla(c, amm[0][0], {"sigla": None})
        self._sigla(c, uid, {"sigla": iniziali})
        self.assertIn(amm[0][0], mancanti())  # già di un altro: resta vuota
        self.assertIsNone(sigla())
        self._sigla(c, uid, {"sigla": "TE"})
        self.assertNotIn(uid, mancanti())  # il tecnico non è un amministrativo
        self._sigla(c, amm[0][0], {"sigla": "ZQ"})
        self.assertNotIn(amm[0][0], mancanti())
        self.assertEqual(self._sql(f"SELECT sigla_contratti FROM users WHERE id = '{uid}'")[0][0], "TE")


if __name__ == "__main__":
    unittest.main()
