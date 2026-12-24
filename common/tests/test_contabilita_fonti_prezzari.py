"""Contabilità, siti dei prezzari regionali: catalogo, riconoscimento delle edizioni, scaricamento, importazione (siti finti, nessuna rete).

    python -m unittest common.tests.test_contabilita_fonti_prezzari
"""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from common import rete
from common.contabilita import fonti_prezzari as F
from common.contabilita.modelli import EdizionePrezzario, FontePrezzario, Prezzario, VocePrezzario
from common.models import Base, Ente
from common.tests.test_contabilita_prezzari import foglio

ORA = datetime(2026, 12, 23, 5, 1)
ER = "https://territorio.regione.emilia-romagna.it/osservatorio/elenco_regionale_prezzi"


def prezzario(anno: int, voci: int = 250, prezzo: float = 5) -> bytes:
    return foglio(["Codice", "Descrizione", "U.M.", "Prezzo"], *[[f"A{n:03d}", f"Lavorazione di prova numero {n}", "m", prezzo + n] for n in range(voci)], titolo=str(anno))


def pagina_er(*anni: int) -> str:
    return "<html><body>" + "".join(f"""<a href="/osservatorio/{a}.pdf">Elenco prezzi anno {a} in formato pdf ( PDF - 13 MB )</a>
      <a href="/osservatorio/{a}.xlsx/@@download/file"><span>Elenco prezzi</span> anno {a} in formato xls ( Excel )</a>""" for a in anni) + "</body></html>"  # fmt: skip


class Sito:
    """Risposte per indirizzo: (stato, contenuto, intestazioni). Conta le richieste."""

    def __init__(self, **pagine):
        self.pagine, self.richieste = dict(pagine), []

    def __call__(self, r: httpx.Request) -> httpx.Response:
        self.richieste.append((r.method, str(r.url)))
        x = self.pagine.get(str(r.url))
        if callable(x):
            x = x()
        if x is None:
            return httpx.Response(404)
        stato, contenuto, intestazioni = x if isinstance(x, tuple) else (200, x, {})
        return httpx.Response(stato, content=contenuto, headers=intestazioni)

    def rete(self) -> F.Rete:
        return F.Rete(httpx.AsyncClient(transport=httpx.MockTransport(self)), pausa=0, attesa=0)


class ConSito(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        for p in (mock.patch.object(rete, "verifica_url", lambda u: u), mock.patch.object(rete, "_ip_connesso", lambda r: None)):
            p.start()
            self.addCleanup(p.stop)
        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.cartella.name}/p.db")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.s = async_sessionmaker(self.motore, expire_on_commit=False)()
        self.ente = Ente(codice="prova", nome="Ente di prova", dati_json={}, moduli_json=[])
        self.s.add(self.ente)
        await self.s.flush()

    async def asyncTearDown(self):
        await self.s.close()
        await self.motore.dispose()

    async def fonte(self, sigla: str, **altri) -> FontePrezzario:
        f = FontePrezzario(ente_id=self.ente.id, sigla=sigla, attiva=True, importa=True, da_controllare=True, errori=0, **altri)
        self.s.add(f)
        await self.s.commit()
        return f

    async def giro(self, f, sito, quando=ORA):
        e = await F.controlla(self.s, f, sito.rete(), self.cartella.name, quando)
        await self.s.commit()
        return e


class Catalogo(unittest.TestCase):
    def test_completo(self):
        c = F.catalogo()
        self.assertEqual(len(c), 22)  # 19 Regioni, 2 Province autonome, cratere 2016
        for f in c.values():
            self.assertTrue(f.pagina.startswith("https://"), f.sigla)
            self.assertTrue(f.automatica or f.motivo, f.sigla)
            self.assertTrue(f.file or not f.automatica, f.sigla)

    def trova(self, sigla, coppie, anno=None, variante=None):
        return F.scegli(F.catalogo()[sigla], coppie, anno, variante)

    def test_formato_preferito_e_anno_piu_recente(self):
        t, _ = self.trova("ER", [("https://x/25.xml", "Elenco prezzi anno 2025 in formato xml"), ("https://x/26.xlsx", "Elenco prezzi anno 2026 in formato xls"),
                                 ("https://x/26.xml", "Elenco prezzi anni 2026 in formato xml"), ("https://x/n.pdf", "Chiarimento sul prezzario 2027")])  # fmt: skip
        self.assertEqual((t.anno, t.formato, t.file[0][0]), (2026, "XML", "https://x/26.xml"))
        # l'anno nuovo vince sul formato preferito: all'inizio può uscire solo l'Excel
        t, _ = self.trova("ER", [("https://x/26.xml", "Elenco prezzi anno 2026 in formato xml"), ("https://x/27.xlsx", "Elenco prezzi anno 2027 in formato xls")])
        self.assertEqual((t.anno, t.formato), (2027, "Excel"))

    def test_versione_piu_alta_a_parita_di_anno(self):
        base = "https://g.it/data/2026-{0}/2026_{0}_XML.zip"
        t, _ = self.trova("PIE", [(base.format(0), "XML"), (base.format(1), "XML")])
        self.assertIn("/2026-1/", t.file[0][0])

    def test_zone_e_file_da_unire(self):
        coppie = [("https://d.it/download/2027-firenze-xml.zip", ""), ("https://d.it/download/2027-massa-carrara-xml.zip", "")]
        self.assertEqual(self.trova("TOS", coppie), (None, ["firenze", "massa-carrara"]))
        t, zone = self.trova("TOS", coppie, variante="firenze")
        self.assertEqual((t.variante, len(t.file), zone), ("firenze", 1, []))
        t, _ = self.trova("VDA", [(f"https://v.it/allegato.aspx?pk={n}", f"0{n}_{x}_2026") for n, x in enumerate(("OPERE_EDILI", "OPERE_EDILI", "IMPIANTI_MECCANICI", "IMPIANTI_MECCANICI",
                                                                                                       "IMPIANTI_ELETTRICI", "IMPIANTI_ELETTRICI"), 1)])  # fmt: skip
        self.assertEqual([u[-1] for u, _ in t.file], ["2", "4", "6"])

    def test_basilicata_il_file_aggiornato(self):
        b = "https://b.it/wp-content/uploads/2026/0{}/INFRA_Prezzario_Regionale_Basilicata_2026{}.xml"
        t, _ = self.trova("BAS", [(b.format(7, ""), "Prezzario"), (b.format(8, "-nuovo"), "Prezzario")])
        self.assertIn("-nuovo", t.file[0][0])

    def test_quando_tocca(self):
        f = SimpleNamespace(attiva=True, da_controllare=False, ultimo_controllo=None)
        self.assertFalse(F.dovuta(f, ORA.replace(hour=4), 5))
        self.assertTrue(F.dovuta(f, ORA, 5))
        f.ultimo_controllo = ORA
        self.assertFalse(F.dovuta(f, ORA.replace(hour=23), 5))
        self.assertTrue(F.dovuta(f, ORA.replace(day=24), 5))
        self.assertFalse(F.dovuta(f, ORA.replace(day=24, hour=12), 5))  # di giorno mai
        self.assertFalse(F.dovuta(f, ORA.replace(day=24), -1))
        f.da_controllare = True
        self.assertTrue(F.dovuta(f, ORA, -1))

    def test_una_volta_alla_settimana(self):
        """Domenica alle 3: 20 e 27 dicembre 2026. Se il server era spento si recupera la notte dopo."""
        notte = datetime(2026, 12, 27, 3, 1)
        self.assertEqual(F.soglia(notte, 3, 7), datetime(2026, 12, 27, 3))
        self.assertEqual(F.soglia(datetime(2026, 12, 27, 2), 3, 7), datetime(2026, 12, 20, 3))
        self.assertEqual(F.soglia(datetime(2026, 12, 30, 12), 3, 7), datetime(2026, 12, 27, 3))
        f = SimpleNamespace(attiva=False, da_controllare=False, ultimo_controllo=datetime(2026, 12, 20, 3, 5))
        self.assertFalse(F.dovuta(f, datetime(2026, 12, 26, 3, 1), 3, 7))
        self.assertTrue(F.dovuta(f, notte, 3, 7))
        self.assertTrue(F.dovuta(f, datetime(2026, 12, 28, 4), 3, 7))
        f.ultimo_controllo = datetime(2026, 12, 28, 4)
        self.assertFalse(F.dovuta(f, datetime(2026, 12, 29, 4), 3, 7))
        self.assertTrue(F.dovuta(f, datetime(2027, 1, 3, 3), 3, 7))
        self.assertTrue(F.di_notte(datetime(2026, 1, 1, 0, 30), 22))

    def test_nome_del_file(self):
        self.assertEqual(F.nome_file("https://x/a%20b.xlsx/@@download/file"), "a b.xlsx")
        self.assertEqual(F.nome_file("https://x/allegato.aspx?pk=1", 'attachment; filename="02 Opere/edili.xlsx"'), "02 Opere_edili.xlsx")


class Controllo(ConSito):
    async def test_fonte_spenta_avvisa_e_poi_scarica(self):
        f = await self.fonte("ER")
        f.attiva = False
        sito = Sito(**{ER: pagina_er(2026), self.excel(2026): prezzario(2026)})
        e = await self.giro(f, sito)
        self.assertEqual((e.stato, e.motivo, e.file, len(sito.richieste)), (F.ANNUNCIATA, F.PRIMA, [], 1))  # solo la pagina
        await self.s.commit()
        self.assertIsNone(await self.giro(f, sito))
        f.attiva = True
        e = await self.giro(f, sito)
        self.assertEqual((e.stato, e.motivo, e.anno), (F.SCARICATA, F.PRIMA, 2026))
        await self.s.commit()
        self.assertEqual([x.stato for x in await self.s.scalars(select(EdizionePrezzario))], [F.SCARICATA])  # l'avviso ha lasciato il posto

    def excel(self, anno):
        return f"https://territorio.regione.emilia-romagna.it/osservatorio/{anno}.xlsx/@@download/file"

    async def test_prima_poi_invariata_poi_corretta_poi_nuova(self):
        f = await self.fonte("ER")
        sito = Sito(**{ER: pagina_er(2025, 2026), self.excel(2026): (200, prezzario(2026), {"etag": '"a"'})})
        e = await self.giro(f, sito)
        self.assertEqual((e.motivo, e.anno, e.stato, f.esito, f.da_controllare), (F.PRIMA, 2026, F.SCARICATA, F.PRIMA, False))
        p = await F.importa(self.s, e, F.catalogo()["ER"], self.cartella.name)
        await self.s.commit()
        self.assertEqual((e.stato, p.nome, p.numero_voci, p.tipo), (F.IMPORTATA, "Prezzario Emilia-Romagna 2026", 250, "regionale"))

        self.assertIsNone(await self.giro(f, sito))
        self.assertEqual(f.esito, F.INVARIATA)
        # stesso contenuto con un'altra etichetta: nessuna edizione
        sito.pagine[self.excel(2026)] = (200, prezzario_uguale := (await self._contenuto(e)), {"etag": '"b"'})
        self.assertIsNone(await self.giro(f, sito))
        self.assertTrue(e.file[0]["firma"].startswith('"b"'))
        self.assertTrue(prezzario_uguale)
        # stesso indirizzo, contenuto corretto
        sito.pagine[self.excel(2026)] = (200, prezzario(2026, prezzo=6), {"etag": '"c"'})
        c = await self.giro(f, sito, ORA.replace(day=24))
        self.assertEqual((c.motivo, f.esito), (F.CORRETTA, F.CORRETTA))
        q = await F.importa(self.s, c, F.catalogo()["ER"], self.cartella.name)
        self.assertEqual(q.nome, "Prezzario Emilia-Romagna 2026 (file aggiornato il 24/12/2026)")
        self.assertNotEqual(q.id, p.id)
        await self.s.commit()
        # anno nuovo
        sito.pagine |= {ER: pagina_er(2025, 2026, 2027), self.excel(2027): prezzario(2027)}
        n = await self.giro(f, sito, ORA.replace(day=25))
        self.assertEqual((n.motivo, n.anno), (F.NUOVA, 2027))
        # la pagina torna indietro: non si riscarica l'edizione vecchia
        sito.pagine[ER] = pagina_er(2026)
        self.assertIsNone(await self.giro(f, sito, ORA.replace(day=26)))
        self.assertEqual(await self.s.scalar(select(func.count()).select_from(EdizionePrezzario)), 3)

    async def _contenuto(self, e):
        from common import archivio

        return archivio.leggi(self.cartella.name, e.file[0]["percorso"])

    async def test_senza_etichetta_decide_l_impronta(self):
        f = await self.fonte("ER")
        contenuto = prezzario(2026)
        sito = Sito(**{ER: pagina_er(2026), self.excel(2026): contenuto})
        self.assertIsNotNone(await self.giro(f, sito))
        self.assertIsNone(await self.giro(f, sito))

    async def test_errori_del_sito(self):
        f = await self.fonte("ER")
        self.assertIsNone(await self.giro(f, Sito()))
        self.assertEqual((f.esito, f.errori), (F.ERRORE, 1))
        self.assertIn("404", f.messaggio)
        sito = Sito(**{ER: (503, b"", {})})
        await self.giro(f, sito)
        self.assertEqual((f.errori, len(sito.richieste)), (2, F.TENTATIVI))
        await self.giro(f, Sito(**{ER: "<html>pagina rifatta</html>"}))
        self.assertIn("non riconosce più", f.messaggio)
        await self.giro(f, Sito(**{ER: pagina_er(2026), self.excel(2026): "<!DOCTYPE html><html>Accedi</html>"}))
        self.assertIn("pagina web", f.messaggio)
        self.assertEqual(f.errori, 4)
        await self.giro(f, Sito(**{ER: pagina_er(2026), self.excel(2026): prezzario(2026)}))
        self.assertEqual((f.errori, f.messaggio), (0, None))

    async def test_connessione_che_cade_una_volta(self):
        cade = iter([True, False])

        def pagina():
            if next(cade):
                raise httpx.ConnectError("reset")
            return pagina_er(2026)

        f = await self.fonte("ER")
        self.assertIsNotNone(await self.giro(f, Sito(**{ER: pagina, self.excel(2026): prezzario(2026)})))

    async def test_elenco_json_con_richiesta_post(self):
        url = "https://prezzariogestione.regione.sardegna.it/api/apillppv2-years-v2"
        zip_ = "https://prezzariogestione.regione.sardegna.it/data/2026-0/2026_XLS.zip"
        dati = {"data": {"years": {"2025": {"a": [{"title": "2025 XLS", "url": zip_.replace("2026", "2025")}]}, "2026": {"a": [{"title": "Prezzario 2026", "url": zip_}, {"title": "x", "url": None}]}}}}
        sito = Sito(**{url: json.dumps(dati), zip_: prezzario(2026)})
        e = await self.giro(await self.fonte("SAR"), sito)
        self.assertEqual((e.anno, e.file[0]["url"]), (2026, zip_))
        self.assertEqual(sito.richieste[0], ("POST", url))

    async def test_pagina_dell_edizione(self):
        base = F.catalogo()["TN"].pagina
        sito = Sito(**{base: '<a href="http://www.elencoprezzi2025.provincia.tn.it/">Anno 2025</a><a href="http://www.elencoprezzi2027.provincia.tn.it/">Anno 2027</a>',
                       "http://www.elencoprezzi2027.provincia.tn.it/": '<a href="Downloads/EPPAT_2027_XPWE.zip">XPWE</a>',
                       "http://www.elencoprezzi2027.provincia.tn.it/Downloads/EPPAT_2027_XPWE.zip": b"PK"})  # fmt: skip
        e = await self.giro(await self.fonte("TN"), sito)
        self.assertEqual((e.anno, e.formato), (2027, "XPWE"))

    async def test_collegamento_composto_dai_dati_della_pagina(self):
        file = "https://prezzario.regione.veneto.it/?_rq_=0%090%090%09printexp2024&expMode=0&l1Id=7&l1Cod=2027"
        sito = Sito(**{"https://prezzario.regione.veneto.it/": '<li data-item="6" data-cod="2026">x</li><li data-item="7" data-cod="2027">y</li>', file: b"<prezzario/>"})
        e = await self.giro(await self.fonte("VE"), sito)
        self.assertEqual((e.anno, e.file[0]["url"]), (2027, file))

    async def test_zona_da_scegliere(self):
        base = F.catalogo()["TOS"].pagina
        d = "https://dati.toscana.it/dataset/prezzario-lavori-2027"
        file = f"{d}/resource/1/download/2027-siena-xml.zip"
        sito = Sito(**{base: f'<a href="{d}">2027</a>', d: f'<a href="{file}">Siena</a><a href="{file.replace("siena", "pisa")}">Pisa</a>', file: b"PK"})
        f = await self.fonte("TOS")
        self.assertIsNone(await self.giro(f, sito))
        self.assertEqual((f.esito, f.varianti), (F.SCEGLI, ["pisa", "siena"]))
        f.variante = "siena"
        e = await self.giro(f, sito)
        self.assertEqual((e.variante, F.nome_edizione(F.catalogo()["TOS"], e)), ("siena", "Prezzario Toscana, Siena 2027"))

    async def test_solo_avviso(self):
        f = await self.fonte("CAL")
        base = F.catalogo()["CAL"].pagina
        sito = Sito(**{base: '<a href="/wp-content/uploads/2025/06/x-Articoli.pdf">Articoli</a>'})
        e = await self.giro(f, sito)
        self.assertEqual((e.stato, e.file, len(sito.richieste)), (F.ANNUNCIATA, [], 1))
        self.assertIsNone(await self.giro(f, sito))
        sito.pagine[base] = '<a href="/wp-content/uploads/2027/02/y-Articoli.pdf">Articoli</a>'
        self.assertEqual((await self.giro(f, sito)).motivo, F.NUOVA)

    async def _edizione(self, contenuto: bytes, nome="p.xlsx") -> EdizionePrezzario:
        from common import archivio

        a = archivio.salva(self.cartella.name, contenuto, nome)
        e = EdizionePrezzario(ente_id=self.ente.id, sigla="ER", anno=2026, motivo=F.PRIMA, stato=F.SCARICATA, trovata_il=ORA,
                              file=[{"url": "u", "nome": nome, "percorso": a.percorso, "sha256": a.sha256, "byte": a.dimensione, "firma": None}])  # fmt: skip
        self.s.add(e)
        await self.s.commit()
        return e

    async def importa(self, e, forza=False):
        p = await F.importa(self.s, e, F.catalogo()["ER"], self.cartella.name, forza)
        await self.s.commit()
        return p

    async def test_non_importa_da_sola_cio_che_e_dubbio(self):
        poche = await self._edizione(prezzario(2026, voci=5))
        self.assertIsNone(await self.importa(poche))
        self.assertEqual((poche.stato, poche.voci), (F.DA_VEDERE, 5))
        self.assertEqual((await self.importa(poche, forza=True)).numero_voci, 5)  # l'utente può

        rotto = await self._edizione(b"non e' un prezzario", "p.pdf")
        self.assertIsNone(await self.importa(rotto, forza=True))
        self.assertEqual(rotto.stato, F.DA_VEDERE)

        incerto = await self._edizione(prezzario(2026, prezzo=9))
        letto = F.leggi_file([(prezzario(2026), "p.xlsx")])
        letto.incerto = True
        with mock.patch.object(F, "leggi_file", return_value=letto):
            self.assertIsNone(await self.importa(incerto, forza=True))  # prezzi dubbi: mai, nemmeno su richiesta
        self.assertIn("quale sia il prezzo", incerto.messaggio)
        self.assertEqual(await self.s.scalar(select(func.count()).select_from(Prezzario)), 1)
        self.assertEqual(await self.s.scalar(select(func.count()).select_from(VocePrezzario)), 5)

    async def test_file_gia_caricato_a_mano(self):
        e = await self._edizione(prezzario(2026))
        p = Prezzario(ente_id=self.ente.id, nome="A mano", tipo="regionale", numero_voci=1, sha256=e.file[0]["sha256"])
        self.s.add(p)
        await self.s.commit()
        self.assertEqual((await self.importa(e)).id, p.id)
        self.assertEqual((e.stato, e.prezzario_id), (F.IMPORTATA, p.id))


if __name__ == "__main__":
    unittest.main()
