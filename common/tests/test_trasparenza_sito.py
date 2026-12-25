"""Trasparenza → Obblighi e Contratti pubblicati (common/trasparenza_sito): scadenze, lettura delle tre forme di pagina
(righe copiate dalla forma reale, con contenuti inventati), giro di controllo, confronto dei CIG.
    python -m unittest common.tests.test_trasparenza_sito
"""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from datetime import date, datetime
from types import SimpleNamespace as NS
from unittest import mock

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from common import rete
from common.contratti.cig import cig_valido
from common.models import Base, Ente
from common.trasparenza_sito import confronto as C
from common.trasparenza_sito import giro
from common.trasparenza_sito import lettura as L
from common.trasparenza_sito import obblighi as O
from common.trasparenza_sito.modelli import Obbligo, Pubblicato


def cig(n: int) -> str:
    corpo = f"{n:06X}"
    return f"B{corpo}{(int(corpo, 16) * 211 + 422) % 4091:03X}"


def riga_fabrik(n: int, codice: str, titolo: str = "Lavori di prova", data: str = "16-12-2026", link: str | None = None) -> str:
    link = f"https://dati.anticorruzione.it/superset/dashboard/dettaglio_cig/?cig={codice}" if link is None else link
    a = f'<a href="{link}">Link BDNCP</a>' if link else ""
    return (f'<tr id="list_87_com_fabrik_87_row_{n}" class="fabrik_row oddRow0"><td class="x k00___cig fabrik_element"> {codice} </td>'
            f'<td class="k00___stato_gara">in corso</td><td class="k00___tipo_di_avviso">Avvisi</td>'
            f'<td class="k00___titolo">{titolo}</td><td class="k00___link_bndcp">{a}</td>'
            f'<td class="k00___link_guue"></td><td class="k00___data_di_pubblicazione">{data}</td>'
            f'<td class="fabrik_actions"><a href="/procedure/details/85/{n}">Dettaglio</a></td></tr>')  # fmt: skip


def pagina_fabrik(righe: str) -> str:
    return ('<html><form id="listform_87_com_fabrik_87"><table><tr class="fabrik_row oddRow1"><td>CIG</td><td><input></td></tr>'
            f"{righe}</table></form></html>")  # fmt: skip


def riga_portale(n: int, oggetto: str, dal: str) -> str:
    return (f'<tr class="master-detail-list-line" data-id="{n}"><td class="categoria text">DOCUMENTO / TABELLA</td><td>0/0</td>'
            f'<td class="oggetto text">{oggetto}</td><td class="periodo-pubblicazione date"> {dal} <br> 31/12/2031 </td>'
            f'<td class="actions"><a href="/web/display/{n}">Apri</a></td></tr>')  # fmt: skip


VOCE = "https://portale.example.it/web/dettaglio?p_p_id=x&_menu_current-page-parent=10&_menu_current-page=16358"


class Rete:
    """Sito finto: percorso -> risposta (testo, stato o funzione della richiesta)."""

    def __init__(self, pagine):
        self.pagine, self.chieste = pagine, []

    def __call__(self, r: httpx.Request) -> httpx.Response:
        self.chieste.append(str(r.url))
        v = self.pagine.get(r.url.path, 404)
        v = v(r) if callable(v) else v
        return httpx.Response(v, text="") if isinstance(v, int) else httpx.Response(200, html=v)

    def leggi(self, url, filtro=None):
        async def principale():
            async with httpx.AsyncClient(transport=httpx.MockTransport(self)) as client:
                return await L.leggi(url, filtro, client)

        with mock.patch.object(rete, "verifica_url", lambda u: u), mock.patch.object(L, "PAUSA", 0):
            return asyncio.run(principale())


class Scadenze(unittest.TestCase):
    def test_periodi(self):
        self.assertEqual(O.fine_periodo("trimestrale", date(2026, 12, 22)), date(2026, 9, 30))
        self.assertEqual(O.fine_periodo("trimestrale", date(2027, 1, 1)), date(2026, 12, 31))
        self.assertEqual(O.fine_periodo("semestrale", date(2026, 12, 22)), date(2026, 6, 30))
        self.assertEqual(O.fine_periodo("annuale", date(2026, 12, 22)), date(2025, 12, 31))
        self.assertIsNone(O.fine_periodo("tempestivo", date(2026, 12, 22)))
        for f, a, b in (("trimestrale", date(2026, 9, 30), date(2026, 12, 31)), ("trimestrale", date(2025, 12, 31), date(2026, 3, 31)),
                        ("semestrale", date(2026, 6, 30), date(2026, 12, 31)), ("annuale", date(2025, 12, 31), date(2026, 12, 31))):  # fmt: skip
            self.assertEqual(O.periodo_successivo(f, a), b)

    def test_situazione(self):
        def o(frequenza="annuale", url="https://x.it", manuale=None, **c):
            return Obbligo(codice="x", titolo="x", frequenza=frequenza, url=url, ultima_manuale=manuale, controllo=c or None)

        oggi = date(2026, 12, 22)
        # elenco 2025 pubblicato l'8 gennaio 2026: ora tocca al 2026, entro il 30 gennaio 2027
        s = O.situazione(o(esito="ok", ultima="2026-01-08"), oggi)
        self.assertEqual((s.stato, s.scadenza, s.giorni), ("ok", date(2027, 1, 30), 39))
        s = O.situazione(o(esito="ok", ultima="2026-01-08"), date(2027, 1, 10))
        self.assertEqual((s.stato, s.scadenza), ("in_scadenza", date(2027, 1, 30)))
        self.assertEqual(O.situazione(o(esito="ok", ultima="2026-01-08"), date(2027, 2, 1)).stato, "scaduto")
        self.assertEqual(O.situazione(o("trimestrale", esito="ok", ultima="2026-11-06"), oggi).stato, "ok")
        self.assertEqual(O.situazione(o("tempestivo", esito="vuota"), oggi).stato, "vuota")
        self.assertEqual(O.situazione(o("tempestivo", esito="errore", ultima="2026-11-06"), oggi).stato, "errore")
        self.assertEqual(O.situazione(o("tempestivo", esito="ok"), oggi).stato, "ok")
        self.assertEqual(O.situazione(o("annuale", esito="ok"), oggi).stato, "da_controllare")  # senza data
        self.assertEqual(O.situazione(o(), oggi).stato, "da_controllare")
        self.assertEqual(O.situazione(o(url=None), oggi).stato, "da_configurare")
        self.assertEqual(O.situazione(o(url=None, manuale=date(2026, 3, 1)), oggi).stato, "ok")

    def test_niente_sanita_ne_locazioni(self):
        testo = " ".join(o["norma"] + o["codice"] for o in O.PREDEFINITI)
        self.assertNotIn("Art. 41", testo)
        self.assertNotIn("locazion", testo.lower())
        self.assertEqual(len({o["codice"] for o in O.PREDEFINITI}), len(O.PREDEFINITI))


class Lettura(unittest.TestCase):
    def test_date_e_filtro(self):
        self.assertEqual(L.leggi_date("dal 18/12/2026 al 31-12-2031, 2026-10-13 e 6 Novembre 2026"),
                         [date(2026, 12, 18), date(2031, 12, 31), date(2026, 10, 13), date(2026, 11, 6)])  # fmt: skip
        self.assertEqual(L.leggi_date("99/99/2026"), [])
        self.assertTrue(L.passa_filtro("ELENCO UO ATTIVITA' TECNICHE 2025", "attività tecniche"))
        self.assertFalse(L.passa_filtro("ELENCO UO FISICA MEDICA", "attività tecniche|patrimonio"))

    def test_tabella_a_pagine(self):
        tutte = [riga_fabrik(i, cig(i)) for i in range(1, 236)]

        def pagina(r):
            n, da = int(r.url.params["limit87"]) if "limit87" in r.url.params else 10, int(r.url.params.get("limitstart87", 0))
            return pagina_fabrik("".join(tutte[da: da + n]))

        sito = Rete({"/lavori": pagina})
        letta = sito.leggi("https://sito.example.it/lavori?limitstart87=10")
        self.assertEqual((letta.forma, letta.totale, len(letta.righe), letta.ultima), ("tabella", 235, 235, date(2026, 12, 16)))
        self.assertEqual(len(sito.chieste), 4)  # la pagina e tre da 100
        r = letta.righe[0]
        self.assertEqual((r.riga, r.cig, r.oggetto, r.tipo), ("87-1", cig(1), "Lavori di prova", "Avvisi"))
        self.assertIn(f"cig={cig(1)}", r.link_bdncp)
        self.assertEqual(r.link_dettaglio, "https://sito.example.it/procedure/details/85/1")

    def test_tabella_che_ripete_l_ultima_pagina_si_ferma(self):
        righe = "".join(riga_fabrik(i, cig(i)) for i in range(100))
        self.assertEqual(Rete({"/x": pagina_fabrik(righe)}).leggi("https://s.it/x").totale, 100)

    def test_tabella_vuota(self):
        letta = Rete({"/x": pagina_fabrik("")}).leggi("https://s.it/x")
        self.assertEqual((letta.forma, letta.riepilogo()["esito"]), ("tabella", "vuota"))

    def test_portale(self):
        voce = '<a data-idmenuitem="16358" data-mainurl="/web/papca/igrid/264782">Voce</a><a data-idmenuitem="1" data-mainurl="/no">x</a>'
        lista = ("<p>Sono stati trovati 9 risultati in 1 pagine.</p><table>"
                 + riga_portale(1, "Progetti 2026 - U.O. Logistica", "18/12/2026")
                 + riga_portale(2, "Progetti 2025 - UU.OO. ATTIVITA&#39; TECNICHE", "08/01/2026") + "</table>")  # fmt: skip
        sito = Rete({"/web/dettaglio": voce, "/web/papca/igrid/264782/16358": lista})
        letta = sito.leggi(VOCE)
        self.assertEqual((letta.forma, letta.totale, letta.ultima), ("portale", 9, date(2026, 12, 18)))
        # con il filtro conta solo la riga dell'ufficio: la data è la sua, non quella degli altri
        letta = sito.leggi(VOCE, "attività tecniche")
        self.assertEqual((letta.totale, letta.ultima), (1, date(2026, 1, 8)))
        letta = sito.leggi(VOCE, "edilizia")
        self.assertEqual(letta.riepilogo()["esito"], "vuota")
        self.assertIn("fra le 2 più recenti di 9", letta.messaggio)

    def test_portale_vuoto_e_non_riconosciuto(self):
        voce = '<a data-idmenuitem="16358" data-mainurl="/l">Voce</a>'
        vuoto = "<p>Sono stati trovati 0 risultati in 0 pagine.</p>"
        self.assertTrue(Rete({"/web/dettaglio": voce, "/l/16358": vuoto}).leggi(VOCE).vuota)
        for pagine in ({"/web/dettaglio": voce, "/l/16358": "<p>Manutenzione</p>"}, {"/web/dettaglio": "<p></p>"}, {"/web/dettaglio": 503},
                       {"/web/dettaglio": '<a data-idmenuitem="16358" data-mainurl="https://altro.it/x">V</a>'}):  # fmt: skip
            with self.assertRaises(L.PaginaNonLetta):
                Rete(pagine).leggi(VOCE)

    def test_pagina(self):
        html = "<main><p>Ultimo aggiornamento: 28-05-2024</p><p>Ultima modifica il Martedì, 16 Gennaio 2025 14:36</p><p>01/02/2026</p></main>"
        letta = Rete({"/p": html}).leggi("https://s.it/p")
        self.assertEqual((letta.forma, letta.ultima, letta.riepilogo()["esito"]), ("pagina", date(2025, 1, 16), "ok"))

    def test_indirizzi_interni_rifiutati(self):
        with self.assertRaises(L.PaginaNonLetta):
            asyncio.run(L.leggi("http://127.0.0.1/x"))
        interno = [(2, 1, 6, "", ("172.28.0.9", 443))]
        with mock.patch.object(rete.socket, "getaddrinfo", return_value=interno):
            self.assertIn("rete interna", L.motivo_rifiuto("https://sito.ente.example/p") or "")
            with mock.patch.dict("os.environ", {"TRASPARENZA_HOST_INTERNI": "sito.ente.example"}):
                self.assertIsNone(L.motivo_rifiuto("https://sito.ente.example/p"))
                self.assertIsNotNone(L.motivo_rifiuto("https://altro.ente.example/p"))


class Giro(unittest.TestCase):
    def test_controllo_salvataggio_ed_errore(self):
        async def principale():
            with tempfile.TemporaryDirectory() as cartella:
                motore = create_async_engine(f"sqlite+aiosqlite:///{cartella}/t.db")
                async with motore.begin() as c:
                    await c.run_sync(Base.metadata.create_all)
                S = async_sessionmaker(motore, expire_on_commit=False)
                async with S() as db:
                    ente = Ente(codice="ausl", nome="Ente", dati_json={}, moduli_json=[])
                    db.add(ente)
                    await db.flush()
                    self.assertEqual(await O.assicura(db, ente.id), len(O.PREDEFINITI))
                    self.assertEqual(await O.assicura(db, ente.id), 0)
                    lavori = await db.scalar(select(Obbligo).where(Obbligo.codice == "procedure_lavori"))
                    lavori.url, lavori.url_portale = "https://s.it/lavori", "https://p.it/voce"
                    await db.commit()
                    self.assertEqual(await giro.da_controllare(db, ente.id, None), [lavori.id])  # mai controllato
                righe = [L.Riga("87-1", "Uno", date(2026, 12, 1), cig(1)), L.Riga("87-2", "Due", None, "X" * 60)]

                async def lettore(url, filtro):
                    return L.Lettura("tabella", righe, 2, date(2026, 12, 1)) if "lavori" in url else L.Lettura("portale", [], 0)

                self.assertEqual(await giro.controlla(S, lavori.id, lettore), "ok")
                self.assertEqual(await giro.controlla(S, lavori.id, lettore), "ok")  # rilettura: niente doppioni

                async def rotto(url, filtro):
                    raise L.PaginaNonLetta("Il sito non risponde")

                async with S() as db:
                    o = await db.get(Obbligo, lavori.id)
                    self.assertEqual((o.controllo["elementi"], o.controllo_portale["esito"]), (2, "vuota"))
                    self.assertEqual(await giro.da_controllare(db, ente.id, None), [])
                    self.assertEqual(await giro.da_controllare(db, ente.id, datetime(2100, 1, 1)), [lavori.id])
                self.assertEqual(await giro.controlla(S, lavori.id, rotto), "errore")
                async with S() as db:
                    o = await db.get(Obbligo, lavori.id)
                    self.assertEqual((o.controllo["ultima"], o.controllo["messaggio"]), ("2026-12-01", "Il sito non risponde"))
                    self.assertEqual(len((await db.scalars(select(Pubblicato))).all()), 2)  # le righe di prima restano
                await motore.dispose()

        asyncio.run(principale())


class Confronto(unittest.TestCase):
    def setUp(self):
        self.obblighi = {1: Obbligo(id=1, titolo="Affidamenti diretti", tabella="affidamenti"),
                         2: Obbligo(id=2, titolo="Procedure per lavori", tabella="lavori"),
                         3: Obbligo(id=3, titolo="Forniture e servizi", tabella="servizi_forniture")}  # fmt: skip

    def _c(self, id_, codice, categoria="L"):
        return NS(id=id_, codice=f"26{categoria}{id_:02}", cig=codice, titolo=f"Contratto {id_}", oggetto_esteso=None, anno=2026,
                  categoria=categoria, operatore_id=None, rup_email=None, importo=None, determina_numero="12", determina_data=date(2026, 5, 4))  # fmt: skip

    def _p(self, id_, obbligo, codice, link=True):
        return Pubblicato(id=id_, obbligo_id=obbligo, riga=str(id_), cig=codice, oggetto="x", data=date(2026, 1, id_),
                          link_bdncp=(f"https://dati.anticorruzione.it/?cig={codice}" if link is True else link))  # fmt: skip

    def test_esiti(self):
        self.assertTrue(cig_valido(cig(5)))
        sbagliato = cig(5)[:-1] + ("0" if cig(5)[-1] != "0" else "1")
        contratti = [self._c(1, cig(1)), self._c(2, cig(2)), self._c(3, None), self._c(4, cig(4), "S"), self._c(5, sbagliato),
                     self._c(6, cig(6)), self._c(7, cig(7)), self._c(8, "ND")]  # fmt: skip
        pubblicati = [self._p(1, 1, cig(1)), self._p(4, 2, cig(4)), self._p(5, 1, cig(5)), self._p(6, 1, cig(6).lower(), link=None),
                      self._p(7, 3, cig(99)), self._p(8, 2, cig(99)), self._p(9, 2, None), self._p(10, 1, "B12"),
                      self._p(11, 1, cig(77), link=f"https://dati.anticorruzione.it/?cig={cig(78)}")]  # fmt: skip
        d = C.confronta(contratti, {1: [cig(1), cig(40)]}, pubblicati, self.obblighi, {7: NS(motivo="Centrale", utente="R")}, {})
        ids = {k: [r["contratto_id"] for r in d[k]] for k in ("da_verificare", "senza_cig", "con_segnalazioni", "pubblicati", "esclusi")}
        self.assertEqual(ids, {"da_verificare": [2, 5], "senza_cig": [3, 8], "con_segnalazioni": [1, 4, 6], "pubblicati": [], "esclusi": [7]})
        note = {r["contratto_id"]: " ".join(r["segnalazioni"]) for k in ("da_verificare", "con_segnalazioni") for r in d[k]}
        self.assertIn(cig(40), note[1])
        self.assertIn("in AURA è «Servizi»", note[4])
        self.assertIn(f"sul sito c'è {cig(5)}", note[5])
        self.assertIn("Manca il link", note[6])
        sito = {r["id"]: " ".join(r["segnalazioni"]) for r in d["righe_da_controllare"]}
        self.assertEqual(set(sito), {6, 7, 8, 9, 10, 11})
        self.assertIn("sia fra i lavori", sito[7])
        self.assertIn("mancante", sito[9])
        self.assertIn("altro CIG", sito[11])
        self.assertEqual([r["id"] for r in d["righe_da_controllare"]][0], 11)  # le più recenti prima
        # nel file per il portale solo i CIG validi, con il link alla scheda ANAC
        self.assertEqual(C.righe_portale(d["da_verificare"]), [("", "Contratto 2", cig(2), "", "", C.SCHEDA_CIG.format(cig(2)))])

    def test_ripetuto(self):
        d = C.confronta([self._c(1, cig(1))], {}, [self._p(1, 2, cig(1)), self._p(2, 2, cig(1))], self.obblighi, {}, {})
        self.assertIn("Ripetuto in «Procedure per lavori»", d["con_segnalazioni"][0]["segnalazioni"])
        self.assertEqual(d["conteggi"]["contratti"], 1)


if __name__ == "__main__":
    unittest.main()
