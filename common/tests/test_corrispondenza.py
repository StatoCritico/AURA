"""Corrispondenza (common/corrispondenza) e client del protocollo (common/protocollo): riconoscimento, e-mail, ricostruzione,
correzioni che restano, incrocio con il protocollo, permessi, risposte. Cartelle temporanee e web service finto.
    python -m unittest common.tests.test_corrispondenza
"""

from __future__ import annotations

import unittest
from datetime import date
from email.message import EmailMessage

import httpx
from sqlalchemy import select, text, update

from common.corrispondenza import aggiorna as A
from common.corrispondenza import elenco as E
from common.corrispondenza import messaggi
from common.corrispondenza import modelli as M
from common.corrispondenza import registro as REG
from common.corrispondenza import riconosci as R
from common.models import Ente, EnteDominio
from common.protocollo.maggioli import Collegamento, ErroreProtocollo, Protocollo, leggi_data
from common.tests import protocollo_finto as PF
from common.tests.test_ricerca_documenti import C1, C5, Ambiente, scrivi

CTX = R.Contesto("Azienda USL della Costa", ("ausl.example.it",), "Impianti Nuovi S.r.l.")


def eml(da, a, oggetto, testo="Buongiorno", data="Mon, 09 Mar 2026 10:30:00 +0100") -> EmailMessage:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"] = da, a, oggetto, data
    m.set_content(testo)
    return m


class Riconoscimento(unittest.TestCase):
    def a(self, nome, testo=None, fase="48_Esecuzione", **k):
        return R.analizza(f"{fase}/{nome}", testo, CTX, fase=fase, **k)

    def test_uscita_con_segnatura(self):
        a = self.a("lettera.pdf", "Azienda USL della Costa\nProt. 2025/0123456/P del 03/04/2025\nSpett.le\nImpianti Nuovi S.r.l.\nOggetto: Richiesta documenti.\n\n"
                   "Con riferimento alla Vs. nota prot. n. 45/25 del 01/04/2025")  # fmt: skip
        self.assertEqual((a.verso, a.data, a.fonte_data, a.numero, a.anno, a.oggetto, a.corrispondente),
                         ("U", "2025-04-03", "protocollo", 123456, 2025, "Richiesta documenti", "Impianti Nuovi S.r.l."))  # fmt: skip
        self.assertEqual(a.citati, [{"numero": 45, "anno": 2025, "data": "2025-04-01"}])

    def test_destinatario_senza_nome(self):
        self.assertIsNone(self.a("nota.pdf", "Prot. 2026/0001000/P del 02/03/2026\nSpett.le Ditta\nOggetto: Richiesta").corrispondente)

    def test_entrata_con_il_numero_del_mittente(self):
        a = self.a("Prot 98765 del 12-05-2025.pdf", "IMPIANTI NUOVI SRL\nRimini, lì 10 maggio 2025\nProt. n. 51/25\nSpett.le A.U.S.L. della Costa\nOGGETTO: riscontro")
        self.assertEqual((a.verso, a.data, a.numero), ("E", "2025-05-12", 98765))
        self.assertEqual([c["numero"] for c in a.citati], [51])

    def test_non_e_corrispondenza(self):
        self.assertFalse(self.a("SAL 1.pdf", "Stato di avanzamento", fase="49_Contab").corrispondenza)
        self.assertFalse(self.a("determina.pdf", "Determinazione n. 12. Vista la nota prot. n. 4455 del 01/02/2025", fase="29_Contratto").corrispondenza)
        self.assertFalse(self.a("lettera contratto.pdf", None).corrispondenza)
        self.assertFalse(self.a("Prot 1 vecchia.pdf", None, fase="99_Archivio").corrispondenza)

    def test_incerto_resta_vuoto(self):
        a = self.a("sollecito.pdf", None, fase="00_Corrisp", mtime=1750000000000)
        self.assertEqual((a.verso, a.fonte_data, a.numero), (None, "file", None))
        self.assertIsNone(self.a("prot. 12.03.2025 x.pdf", None, fase="00_Corrisp").numero)  # è una data
        self.assertIsNone(self.a("invito 2026.pdf", None, fase="08_Invito").data)

    def test_email(self):
        m = messaggi.leggi(eml("Mario <mario@impianti.it>", "tecnico@pec.ausl.example.it", "Consegna").as_bytes(), "x.eml")
        a = self.a("x.eml", messaggio=m)
        self.assertEqual((a.verso, a.data, a.oggetto, a.corrispondente), ("E", "2026-03-09", "Consegna", "Mario"))
        m = messaggi.leggi(eml("a@ausl.example.it", "ditta@pec.it, b@ausl.example.it", "Ordine").as_bytes(), "x.eml")
        a = self.a("x.eml", messaggio=m)
        self.assertEqual((a.verso, a.corrispondente), ("U", "ditta@pec.it"))
        self.assertEqual(self.a("x.eml", messaggio=messaggi.leggi(eml("a@ausl.example.it", "b@ausl.example.it", "Interna").as_bytes(), "x.eml")).verso, "I")

    def test_busta_pec(self):
        busta = eml('"Per conto di: ditta@pec.it" <posta-certificata@gestore.it>', "ufficio@pec.ausl.example.it", "POSTA CERTIFICATA: Offerta")
        busta.add_attachment(eml("ditta@pec.it", "ufficio@pec.ausl.example.it", "Offerta", "Testo vero"), filename="postacert.eml")
        m = messaggi.leggi(busta.as_bytes(), "busta.eml")
        self.assertEqual((m.mittente, m.oggetto, m.testo), ("ditta@pec.it", "Offerta", "Testo vero"))
        self.assertTrue(messaggi.leggi(eml("x@gestore.it", "y@z.it", "CONSEGNA: Offerta").as_bytes(), "r.eml").ricevuta)
        with self.assertRaises(messaggi.MessaggioNonLeggibile):
            messaggi.leggi(b"non e' un messaggio di Outlook", "x.msg")

    def test_raggruppa(self):
        def d(i, percorso, **k):
            return R.Documento(i, percorso, percorso.split("/")[-1], R.Analisi(corrispondenza=True, **k))

        s = R.raggruppa([d("1", "00_Corrisp/Nota.docx", verso="U"), d("2", "00_Corrisp/Nota_signed.pdf.p7m", numero=7, anno=2026, data="2026-01-02", fonte_data="protocollo"),
                         d("3", "48_Esecuzione/prot 7 allegato.pdf", numero=7), d("4", "00_Corrisp/altro.pdf")])  # fmt: skip
        self.assertEqual([(x.chiave[:2], sorted(y.id for y in x.documenti)) for x in s], [("p:", ["1", "2", "3"]), ("f:", ["4"])])
        self.assertEqual((s[0].analisi.verso, s[0].analisi.data), ("U", "2026-01-02"))


class Client(unittest.IsolatedAsyncioTestCase):
    async def test_operazioni_e_lettura(self):
        f = PF.Finto([PF.documento(2026, 12, "2026-03-09T10:00:00.000+0100", "P", "Prova & <b>", ["IMPIANTI NUOVI SRL"])])
        p = Protocollo(Collegamento(PF.URL, "u&", "r", cid="x@sicraweb"), http=f.http())
        p.c.azioni = await p.operazioni()
        r = await p.leggi(2026, 12)
        self.assertEqual((r.verso, r.oggetto, r.corrispondenti, r.id_documento, r.allegati[0].nome), ("U", "Prova & <b>", ["IMPIANTI NUOVI SRL"], 120, "lettera.pdf"))
        self.assertEqual(f.richieste[-1][0], "leggiDocumentoPlus")
        self.assertIsNone(await p.leggi(2026, 13))
        self.assertEqual((await p.con_allegati(120)).allegati[0].contenuto, PF.PDF)
        for vietata in ("annullaDocumento", "inserisciProtocolloEAnagraficaString"):
            with self.assertRaises(ErroreProtocollo):
                await p._chiama(vietata, [])
        with self.assertRaises(ErroreProtocollo):  # mai per codice fiscale di persona
            await p.per_partita_iva("RSSMRA80A01H501U")

    async def test_errori(self):
        f = PF.Finto()
        p = Protocollo(Collegamento(PF.URL, cid="!u/segreta@x"), http=f.http())
        f.guasto = httpx.ConnectError("http://...segreta")
        with self.assertRaises(ErroreProtocollo) as e:
            await p.leggi(2026, 1)
        self.assertFalse(e.exception.definitivo)
        self.assertNotIn("segreta", str(e.exception))
        for corpo in ('<!DOCTYPE x [<!ENTITY a "b">]><x/>', "pagina <html> qualunque"):
            http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r, c=corpo: httpx.Response(200, text=c)))
            with self.assertRaises(ErroreProtocollo):
                await Protocollo(Collegamento(PF.URL), http=http).leggi(2026, 1)

    def test_date(self):
        self.assertEqual([str(leggi_data(x)) for x in ("2026-03-09T10:00:00.000+0100", "09/03/2026 10:00", "31/02/2026", "")],
                         ["2026-03-09 10:00:00", "2026-03-09 10:00:00", "None", "None"])  # fmt: skip


class Archivio(Ambiente):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        async with self.fabbrica() as db:
            await db.execute(update(Ente).values(nome="Azienda USL della Costa"))
            db.add(EnteDominio(dominio="aura.ausl.example.it", ente_id=self.ente_id))
            await db.execute(text("UPDATE operatori SET denominazione='IMPIANTI NUOVI SRL', partita_iva='09876543210' WHERE id=(SELECT operatore_id FROM contratti WHERE id=1)"))
            await db.commit()
        scrivi(self.radice, f"{C1}/00_Corrisp/Richiesta.txt", "Azienda USL della Costa\nProt. 2026/0001000/P del 02/03/2026\nSpett.le Impianti Nuovi srl\nOggetto: Richiesta di documenti\n")
        scrivi(self.radice, f"{C1}/00_Corrisp/Risposta.txt", "Impianti Nuovi srl\nProt. 2026/0001020/A del 09/03/2026\nSpett.le Azienda USL della Costa\nOggetto: Invio documenti\n\n"
               "In riscontro alla Vostra nota prot. n. 1000/2026 del 02/03/2026")  # fmt: skip
        scrivi(self.radice, f"{C1}/00_Corrisp/mail.eml", eml("ditta@impianti.it", "x@ausl.example.it", "Sopralluogo").as_bytes())
        scrivi(self.radice, f"{C1}/00_Corrisp/incerta.txt", "senza dati")
        scrivi(self.radice, f"{C5}/00_Corrisp/Altra.txt", "Azienda USL della Costa\nProt. 2026/0002000/P del 02/03/2026\nSpett.le Ditta X\nOggetto: Altro contratto")
        self.ric = A.Ricostruzione(self.fabbrica, self.fabbrica, ente_archivio="ausl")

    async def giro(self):
        await self.indicizzatore.giro()
        return await self.ric.giro()

    async def righe(self, utente="admin", **k):
        async with self.fabbrica() as db:
            return await E.elenco(db, await self.permessi(utente), **k)

    async def test_ricostruzione_e_risposte(self):
        await self.giro()
        r = await self.righe(contratto_id="1")
        self.assertEqual([(x["verso"], x["data_testo"], x["protocollo"]) for x in r["righe"][:3]],
                         [("U", "02/03/2026", "1000/2026"), ("E", "09/03/2026", "1020/2026"), ("E", "09/03/2026", None)])  # fmt: skip
        self.assertEqual(r["righe"][1]["in_risposta_a"], r["righe"][0]["id"])
        self.assertEqual(r["righe"][0]["risposte"], [r["righe"][1]["id"]])
        self.assertEqual((r["conteggi"]["E"], r["conteggi"]["U"], r["conteggi"][""], r["da_verificare"]), (2, 1, 1, 1))
        self.assertEqual((await self.giro())["documenti"], 0)  # nulla di cambiato: nulla da rileggere

    async def test_permessi(self):
        await self.giro()
        self.assertEqual({x["contratto_id"] for x in (await self.righe())["righe"]}, {"1", "5"})
        self.assertEqual({x["contratto_id"] for x in (await self.righe("paolo"))["righe"]}, {"1"})
        self.assertTrue((await self.righe("tecnico"))["senza_contratti"])
        altra = (await self.righe(contratto_id="5"))["righe"][0]
        async with self.fabbrica() as db:
            paolo = await self.permessi("paolo")
            self.assertIsNone(await E.riga(db, paolo, altra["id"]))
            self.assertIsNone(await E.file_documento(db, paolo, altra["documenti"][0]["id"]))
            self.assertIsNotNone(await E.file_documento(db, await self.permessi("admin"), altra["documenti"][0]["id"]))
        self.assertEqual((await self.righe("paolo", contratto_id="5"))["righe"], [])

    async def test_correzioni_restano(self):
        await self.giro()
        incerta = next(x for x in (await self.righe(contratto_id="1"))["righe"] if x["verso"] is None)
        async with self.fabbrica() as db:
            c = await db.get(M.Corrispondenza, incerta["id"])
            c.manuale = {"verso": "U", "data": "2026-02-01"}
            await db.flush()
            await A.ricomponi(db, self.ente_id, "1")
            await db.commit()
        async with self.fabbrica() as db:
            await A.azzera(db, self.ente_id)
            await db.commit()
        await self.giro()
        x = next(x for x in (await self.righe(contratto_id="1"))["righe"] if x["id"] == incerta["id"])
        self.assertEqual((x["verso"], x["data"], x["da_verificare"]), ("U", "2026-02-01", False))

    async def test_file_tolto_e_numero_trovato_dopo(self):
        await self.giro()
        prima = {x["documenti"][0]["nome"]: x["id"] for x in (await self.righe(contratto_id="1"))["righe"]}
        (self.radice / C1 / "00_Corrisp/mail.eml").unlink()
        scrivi(self.radice, f"{C1}/00_Corrisp/incerta.txt", "Azienda USL della Costa\nProt. 2026/0003000/P del 05/03/2026\nSpett.le Impianti Nuovi srl")
        await self.giro()
        dopo = {x["documenti"][0]["nome"]: x for x in (await self.righe(contratto_id="1"))["righe"]}
        self.assertNotIn("mail.eml", dopo)
        self.assertEqual((dopo["incerta.txt"]["id"], dopo["incerta.txt"]["numero"]), (prima["incerta.txt"], 3000))

    async def test_incrocio(self):
        await self.giro()
        f = PF.Finto([PF.documento(2026, 1000, "2026-03-02T09:00:00", "P", "Richiesta documentazione CIG", ["IMPIANTI NUOVI SRL"]),
                      PF.documento(2026, 1020, "2026-07-01T09:00:00", "A", "Certificato medico", ["ROSSI MARIO"])],
                     per_iva={"09876543210": [PF.documento(2026, 1500, "10/04/2026", "A", "Fine lavori 25L07", ["IMPIANTI NUOVI SRL"]),
                                              PF.documento(2026, 1600, "11/04/2026", "A", "Listino", ["IMPIANTI NUOVI SRL"])]})  # fmt: skip
        async with self.fabbrica() as db:
            codice = await db.scalar(text("SELECT codice FROM contratti WHERE id=1"))
            db.add(M.ProtocolloImpostazioni(ente_id=self.ente_id, attivo=True, url=PF.URL, utente="u", ruolo="r", operazioni={o: "" for o in PF.OPERAZIONI}))
            await db.commit()
        f.per_iva["09876543210"][0]["oggetto"] = f"Fine lavori {codice}"
        incrocio = REG.Incrocio(self.fabbrica, self.fabbrica, "", ente_archivio="ausl", crea=f.crea)
        esito = await incrocio.giro(date(2026, 12, 23))
        self.assertEqual((esito["trovati"], esito["collegati"]), (1, 1))
        r = {x["numero"]: x for x in (await self.righe(contratto_id="1"))["righe"]}
        self.assertEqual((r[1000]["oggetto"], r[1000]["esito_protocollo"], r[1000]["allegati_protocollo"][0]["nome"]), ("Richiesta documentazione CIG", "TROVATO", "lettera.pdf"))
        self.assertEqual((r[1020]["oggetto"], r[1020]["esito_protocollo"], r[1020]["da_verificare"]), ("Invio documenti", "DIVERSO", True))  # non è la sua
        self.assertEqual((r[1500]["documenti"], r[1500]["collegata"], r[1500]["verso"]), ([], True, "E"))
        async with self.fabbrica() as db:
            self.assertIsNone(await db.scalar(select(M.ProtocolloRegistrazione).where(M.ProtocolloRegistrazione.numero == 1020)))  # niente dati estranei
            operatore = (await A.dati_contratti(db))["1"].operatore_id
            self.assertEqual([x.numero for x in await E.da_collegare(db, self.ente_id, "1", operatore)], [1600])
        await self.giro()  # la ricostruzione non toglie le righe collegate
        self.assertIn(1500, {x["numero"] for x in (await self.righe(contratto_id="1"))["righe"]})
        n = len(f.richieste)
        await incrocio.giro(date(2026, 12, 23))
        self.assertLessEqual(len(f.richieste) - n, 1)  # i numeri già trovati e gli operatori di oggi non si richiedono

    async def test_riservato_e_guasto(self):
        await self.giro()
        f = PF.Finto([PF.documento(2026, 1000, "2026-03-02T09:00:00", "P", "Segreto", ["X"], riservato="S")])
        async with self.fabbrica() as db:
            db.add(M.ProtocolloImpostazioni(ente_id=self.ente_id, attivo=True, url=PF.URL))
            await db.commit()
        incrocio = REG.Incrocio(self.fabbrica, self.fabbrica, "", crea=f.crea)
        await incrocio.giro(date(2026, 12, 23))
        async with self.fabbrica() as db:
            reg = await db.scalar(select(M.ProtocolloRegistrazione))
            self.assertEqual((reg.riservato, reg.oggetto, reg.allegati), (True, None, None))
            await db.execute(update(M.Corrispondenza).values(registrazione_id=None, controllato_il=None))
            await db.commit()
        f.guasto = httpx.ConnectError("giù")
        await incrocio.giro(date(2026, 12, 24))
        async with self.fabbrica() as db:
            imp = await M.impostazioni(db, self.ente_id)
            self.assertEqual((imp.errore, imp.in_corso_dal), (True, None))
            self.assertEqual(await db.scalar(select(M.Corrispondenza.controllato_il).where(M.Corrispondenza.numero == 1000)), None)  # si riprova


if __name__ == "__main__":
    unittest.main()
