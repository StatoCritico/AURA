"""BIM: permessi e isolamento fra enti su OGNI rotta dei router del BIM. Si percorre la mappa delle rotte dell'app, così una rotta
nuova che nessuno ha aggiunto qui fa fallire il test: per ognuna si prova senza accesso (401), con un gruppo senza la voce (403), con
«Mostra» (le scritture e gli scaricamenti danno 403) e da un altro ente (gli oggetti che non sono suoi danno 404, senza effetti).
    cd api/tests && python test_bim_permessi_api.py        (anche BIM_TEST_DB=mysql+aiomysql://…, come test_bim_api.py)"""

from __future__ import annotations

import asyncio
import gzip
import io
import unittest
import uuid
from datetime import date, datetime
from typing import Any

import test_bim_api as T
from bim_modelli_finti import elemento, modello
from sqlalchemy import func, inspect, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from common import gruppi as G
from common.bim import aggiornamenti  # noqa: F401 - le sue tabelle in Base.metadata
from common.bim import modelli as M
from common.bim import tavole as TV
from common.bim import verifiche as V
from common.bim.modelli_automazioni import BimAutomazione, BimAutomazioneEsecuzione, BimIds, BimIdsVersione
from common.bim.modelli_consegna import BimConsegna, BimConsegnaDocumento
from common.bim.modelli_coordinamento import BimGruppo, BimMatrice, BimMatriceProva, BimRicontrollo
from common.bim.modelli_flussi import BimApprovazione, BimSegnalazioneDocumento
from common.bim.modelli_informativa import BimConsegna as ConsegnaInformativa
from common.bim.modelli_informativa import BimCapitolato, BimInformativa, BimInformativaDocumento, BimOfferta, BimOffertaNota, BimPiano
from common.bim.modelli_lenti import BimLente
from common.bim.modelli_nuvole import BimNuvola
from common.bim.modelli_tavole import BimCartiglio, BimSerie, BimStampa, BimStampaTavola, BimTavola, BimTavolaRevisione
from common.models import Base, Ente, GruppoVoce, User

ENTE, ALTRO, P = T.ENTE, T.ALTRO, "/api/v1/bim"
ROUTER = {"bim", "bim_coordinamento", "bim_automazioni", "bim_flussi", "bim_lenti", "bim_tavole", "bim_codici", "bim_nuvole", "bim_ontologia",
          "bim_consegna", "bim_informativa", "bim_qualita"}
# scritture che «Mostra» può fare: ricerche e prove che non salvano niente, preferenze solo proprie
MOSTRA_PUO = {("POST", "/esplora"), ("POST", "/gruppi/anteprima"), ("POST", "/codici/prova"), ("PUT", "/avvisi/preferenze"), ("PUT", "/automazioni/<id_>/segui"),
              ("POST", "/ontologia/controlla")}  # fmt: skip
# letture che chiedono «Usa»: esportazioni, scaricamenti, archivio, elenco delle persone
SERVE_USA = {"/archivio", "/caricamenti/<id_>", "/versioni/<id_>/ifc", "/segnalazioni/esporta", "/segnalazioni/<id_>/archivio", "/giornale/esporta", "/giornale/<id_>/segnalazioni/proposta",
             "/consegna/<id_>/archivio", "/consegna/<id_>/tabella", "/consegna/<id_>/excel", "/consegna/<id_>/cobie", "/consegna/<id_>/pacchetto",
             "/consegna/<id_>/documenti/<documento>", "/ids/<id_>/file", "/utenti",
             "/nuvole/archivio", "/nuvole/<id_>/originale", "/ontologia/esporta", "/tavole/esporta", "/tavole/revisioni/<id_>/pdf",
             "/tavole/stampe/<id_>/file/<int:n>", "/tavole/stampe/<id_>/elenco",
             "/informativa/documenti/<id_>", "/informativa/capitolati/<id_>/word", "/informativa/capitolati/<id_>/livelli", "/informativa/<id_>/offerte/esporta", "/informativa/<id_>/offerte"}  # fmt: skip


def nuovo() -> str:
    return str(uuid.uuid4())


async def oggetti(url: str, base, codice: str, sede: int, contratto: int) -> dict[str, Any]:
    """Uno di ogni oggetto del BIM nell'ente [codice]: nome -> id."""
    motore = create_async_engine(url)
    async with AsyncSession(motore, expire_on_commit=False) as db:
        e = await db.scalar(select(Ente.id).where(Ente.codice == codice))
        chi, ora = "tecnico", datetime.now().replace(microsecond=0)
        m, versioni = modello(db, base, e, sede, "Riservato", [[elemento(1, "IfcWall", "Muro")], [elemento(1, "IfcWall", "Muro 2")]])
        await db.flush()
        esiti = [{"chiave": "k1", "tipo": "rigido", "distanza_mm": -5, "a": {"modello": 0, "guid": f"{1:022d}"}, "b": {"modello": 0, "guid": f"{2:022d}"}}]
        x = {k: nuovo() for k in ("caricamento", "vista", "ricerca", "segnalazione", "documento", "commento", "clash", "confronto", "ricontrollo", "giornale", "allegato", "gruppo",
                                  "matrice", "ids", "automazione", "lente", "serie", "tavola", "revisione", "cartiglio", "stampa", "nuvola", "consegna", "consegna_doc",
                                  "informativa", "capitolato", "offerta", "nota", "piano", "consegna_inf", "documento_informativa")}  # fmt: skip
        comuni = {"ente_id": e, "creato_da": chi}
        verifica = {**comuni, "versioni": versioni, "stato": "pronto", "riepilogo": {}, "esiti": V.comprimi(esiti)}
        foglio = TV.foglio_vuoto()
        db.add_all([
            M.BimCaricamento(id=x["caricamento"], nome="a.ifc", dimensione=5, pezzo=5, **comuni),
            M.BimVista(id=x["vista"], titolo="V", dati={}, condivisa=True, **comuni), M.BimRicerca(id=x["ricerca"], titolo="R", dati={}, condivisa=True, **comuni),
            M.BimSegnalazione(id=x["segnalazione"], guid=nuovo(), numero=9001, titolo="Riservata", tipo="Problema", stato="Aperta", **comuni),
            M.BimVerifica(id=x["clash"], tipo="clash", titolo="C", parametri={}, **verifica), M.BimVerifica(id=x["confronto"], tipo="confronto", titolo="Q", **verifica),
            M.BimVerifica(id=x["ricontrollo"], tipo="ricontrollo", titolo="K", parametri={}, **{**verifica, "esiti": None}),
            M.BimGiornale(id=x["giornale"], contratto_id=contratto, data=date(2020, 1, 1), giorno=f"{contratto}|2020-01-01", progressivo=9001, stato="bozza", **comuni),
            BimGruppo(id=x["gruppo"], titolo="G", dati={"modelli": [m], "filtri": [], "modo": "tutti"}, condivisa=True, **comuni),
            BimMatrice(id=x["matrice"], titolo="Mx", condivisa=True, dati={"tipo": "rigido", "tolleranza_mm": 1, "distanza_mm": 0, "coppie": [
                {"id": "c1", "a": x["gruppo"], "b": x["gruppo"]}]}, **comuni),
            BimIds(id=x["ids"], titolo="I", **comuni), BimAutomazione(id=x["automazione"], titolo="A", passi={"confronto": True}, attiva=False, **comuni),
            BimLente(id=x["lente"], titolo="L", dati={"formato": 1, "regole": [], "altri": {}}, condivisa=True, **comuni),
            BimSerie(id=x["serie"], sede_id=sede, titolo="Serie", **comuni), BimCartiglio(id=x["cartiglio"], nome="Cx", dati=TV.cartiglio_aura(), **comuni),
            BimStampa(id=x["stampa"], opzioni={}, **comuni),
            BimNuvola(id=x["nuvola"], titolo="N", nome_file="n.las", formato="las", dimensione=1, cartella=f"_nuvole/{x['nuvola']}", stato="pronto",
                      impronta="i" * 36, **comuni),
            BimConsegna(id=x["consegna"], sede_id=sede, contratto_id=contratto, titolo="Riservata", versioni=versioni[1:], **comuni),
            BimInformativa(id=x["informativa"], oggetto="Riservato", **comuni),
            BimApprovazione(id=nuovo(), ente_id=e, oggetto_tipo="versione", oggetto_id=versioni[0], gruppo=m, ordine=1, stato="condivisa"),
        ])  # fmt: skip
        await db.flush()
        sua = {**comuni, "informativa_id": x["informativa"]}
        db.add_all([
            BimCapitolato(id=x["capitolato"], numero=1, titolo="C", stato="bozza", sezioni=[], livelli=[], **sua), BimOfferta(id=x["offerta"], concorrente="O", risposte={}, **sua),
            BimPiano(id=x["piano"], numero=1, differenze={}, **sua), ConsegnaInformativa(id=x["consegna_inf"], titolo="C", scadenza=date(2026, 1, 1), **sua),
            BimInformativaDocumento(id=x["documento_informativa"], di="piano", nome="p.pdf", tipo="application/pdf", dimensione=1, sha256="0", percorso="_informativa/p.pdf", **sua),
        ])  # fmt: skip
        await db.flush()
        db.add(BimOffertaNota(id=x["nota"], ente_id=e, offerta_id=x["offerta"], sezione="usi", commissario="C", testo="Riservata", utente=chi))
        db.add(BimTavola(id=x["tavola"], serie_id=x["serie"], numero="A-1", numero_vivo="A-1", titolo="Tav", ordine=1, foglio=foglio, **comuni))
        await db.flush()
        db.add_all([
            BimConsegnaDocumento(id=x["consegna_doc"], consegna_id=x["consegna"], tipo="manuale", nome="m.pdf", percorso="m.pdf", copre={"modo": "tutto"}),
            M.BimEsitoStato(verifica_id=x["clash"], chiave="k1", segnalazione_id=x["segnalazione"]),
            M.BimCommento(id=x["commento"], segnalazione_id=x["segnalazione"], testo="Riservato", autore=chi),
            BimSegnalazioneDocumento(id=x["documento"], segnalazione_id=x["segnalazione"], origine="allegato", nome="d.pdf", tipo="application/pdf", percorso="_segnalazioni/d.pdf"),
            M.BimGiornaleAllegato(id=x["allegato"], giornale_id=x["giornale"], nome="a.pdf", tipo="application/pdf", dimensione=1, sha256="0", percorso="_giornale/a.pdf"),
            BimMatriceProva(verifica_id=x["clash"], matrice_id=x["matrice"], coppia="c1", creato_il=ora),
            BimRicontrollo(verifica_id=x["ricontrollo"], segnalazione_id=x["segnalazione"], creato_il=ora),
            BimIdsVersione(id=nuovo(), ids_id=x["ids"], numero=1, nome_file="i.ids", sha256="0", dimensione=1, contenuto=gzip.compress(b"<ids/>"), riassunto={}),
            BimAutomazioneEsecuzione(id=nuovo(), ente_id=e, automazione_id=x["automazione"], versione_id=versioni[0], chiave=versioni[0], stato="finita"),
            BimTavolaRevisione(id=x["revisione"], ente_id=e, tavola_id=x["tavola"], indice="00", ordine=1, descrizione="d", data=date.today(), autore="a", numero="A-1",
                               titolo="Tav", foglio=foglio, contorno={}, percorso="_tavole/revisioni/x.pdf", dimensione=1, sha256="0"),
            BimStampaTavola(stampa_id=x["stampa"], tavola_id=x["tavola"], posizione=0, numero="A-1", titolo="Tav"),
        ])  # fmt: skip
        await db.commit()
    await motore.dispose()
    return {**x, "modello": m, "versione": versioni[1], "versione1": versioni[0], "ente": e}


class Permessi(unittest.TestCase):
    for _n in ("tearDownClass", "_sql", "_client", "_ok", "_no"):
        locals()[_n] = T.BimApi.__dict__[_n]
    del _n

    @classmethod
    def setUpClass(cls):
        T.BimApi.setUpClass.__func__(cls)
        base = cls.radice / "BIM"
        base.mkdir(exist_ok=True)
        cls.o = asyncio.run(oggetti(cls.url, base, "e" + T.SUFFISSO, cls.sede["id"], cls.contratto[0]))
        asyncio.run(cls._senza_voce())
        cls.rotte = sorted({(m, r.rule[len(P):]) for r in cls.app.url_map.iter_rules() if r.endpoint.split(".")[0] in ROUTER for m in r.methods - {"HEAD", "OPTIONS"}})

    @classmethod
    async def _senza_voce(cls):
        """L'utente «collega» dell'altro ente resta senza la voce BIM."""
        motore = create_async_engine(cls.url)
        async with AsyncSession(motore) as db:
            ente = await db.scalar(select(Ente.id).where(Ente.codice == "a" + T.SUFFISSO))
            gruppi = await G.assicura_gruppi(db, ente)
            u = await db.scalar(select(User).where(User.ente_id == ente, User.username == "collega"))
            usati = set((await db.scalars(select(User.gruppo_id).where(User.ente_id == ente, User.username != "collega"))).all())
            vuoto = next(g for n, g in gruppi.items() if n != "ADMIN" and g.id not in usati)
            for v in (await db.scalars(select(GruppoVoce).where(GruppoVoce.gruppo_id == vuoto.id))).all():
                if v.voce == "bim" or v.voce.startswith("bim."):
                    v.permesso = G.INATTIVO
            G.assegna(u, vuoto)
            await db.commit()
        await motore.dispose()

    def _percorso(self, r: str) -> str:
        """La rotta con gli id veri degli oggetti dell'ente."""
        o = self.o
        per = {"/caricamenti": "caricamento", "/viste": "vista", "/ricerche": "ricerca", "/modelli": "modello", "/versioni": "versione", "/segnalazioni": "segnalazione",
               "/cronologia/confronti": "confronto", "/verifiche": "clash", "/ricontrolli": "ricontrollo", "/giornale": "giornale", "/gruppi": "gruppo", "/matrici": "matrice",
               "/ids": "ids", "/automazioni": "automazione", "/lenti": "lente", "/nuvole": "nuvola", "/tavole/serie": "serie", "/tavole/cartigli": "cartiglio",
               "/tavole/revisioni": "revisione", "/tavole/stampe": "stampa", "/tavole": "tavola", "/approvazioni/<tipo>": "versione", "/consegna": "consegna",
               "/informativa": "informativa", "/informativa/capitolati": "capitolato", "/informativa/offerte": "offerta", "/informativa/note": "nota",
               "/informativa/piani": "piano", "/informativa/consegne": "consegna_inf", "/informativa/documenti": "documento_informativa"}  # fmt: skip
        testa = r.split("/<id_>")[0]
        if "<id_>" in r and "/ontologia" not in r:
            self.assertIn(testa, per, "rotta nuova: aggiungere un oggetto di prova")
        id_ = o[per[testa]] if testa in per else "1"
        for a, b in {"<id_>": id_, "<tipo>": "locali" if "/codici" in r else "versione", "<codice>": "atto_organizzativo", "<int:n>": "0", "<chiave>": "k1", "<allegato_id>": o["allegato"], "<coppia>": "c1",
                     "<documento>": o["consegna_doc" if "/consegna/" in r else "documento"], "<guid>": f"{1:022d}", "<impronta>": "i" * 36, "<int:da>": "0", "<int:a>": "12", "<tavola_id>": o["tavola"], "<commento_id>": o["commento"]}.items():  # fmt: skip
            r = r.replace(a, b)
        self.assertNotIn("<", r)
        return P + r

    def _tutte(self, c, base):
        for metodo, rotta in self.rotte:
            yield metodo, rotta, c.open(self._percorso(rotta), method=metodo, base_url=base, **({} if metodo == "GET" else {"json": {}}))

    def test_1_senza_accesso(self):
        for metodo, rotta, r in self._tutte(self.app.test_client(), ENTE):
            self.assertEqual(r.status_code, 401, (metodo, rotta))

    def test_2_senza_la_voce(self):
        for metodo, rotta, r in self._tutte(self._client("collega", ALTRO), ALTRO):
            with self.subTest(rotta=f"{metodo} {rotta}"):
                self.assertEqual(r.status_code, 403, r.get_data(as_text=True)[:200])

    def test_3_solo_mostra(self):
        prima = self._conta()
        for metodo, rotta, r in self._tutte(self._client("lettore"), ENTE):
            with self.subTest(rotta=f"{metodo} {rotta}"):
                if rotta in SERVE_USA if metodo == "GET" else (metodo, rotta) not in MOSTRA_PUO:
                    self.assertEqual(r.status_code, 403, r.get_data(as_text=True)[:200])
                else:
                    self.assertNotIn(r.status_code, (401, 403, 500), r.get_data(as_text=True)[:200])
        self.assertEqual({k: v for k, v in self._conta().items() if v != prima[k]}, {})

    def test_4_da_un_altro_ente(self):
        """Con «Usa» nel proprio ente: ogni oggetto di un altro ente è «non trovato», anche con un corpo giusto."""
        c, o, prima = self._client(base=ALTRO), self.o, self._conta()
        corpi = {"/segnalazioni/<id_>/commenti": {"testo": "x"}, "/verifiche/<id_>/segnalazioni": {"chiavi": ["k1"]}, "/verifiche/<id_>/esiti/<chiave>": {"stato": "accettato"},
                 "/verifiche/<id_>/esiti": {"stato": "accettato", "chiavi": ["k1"]}, "/verifiche/<id_>/ricontrolla": {"chiavi": ["k1"]},
                 "/giornale/<id_>/rettifica": {"motivo": "sbagliata"}, "/giornale/<id_>/verifica-dl": {"nome": "x"},
                 "/modelli/<id_>/versioni": {"percorso": "a.ifc"}, "/gruppi/<id_>": {"titolo": "x", "modelli": [o["modello"]]},
                 "/matrici/<id_>": {"titolo": "x", "coppie": [{"a": o["gruppo"], "b": o["gruppo"]}]}, "/approvazioni/<tipo>/<id_>": {"azione": "condividi"},
                 "/tavole/serie/<id_>/duplica": {"titolo": "x"}, "/tavole/serie/<id_>/ordina": {"tavole": [o["tavola"]]}, "/tavole/serie/<id_>/tavole": {"titolo": "x"},
                 "/giornale/<id_>/segnalazioni": {"titolo": "x", "parte": "disposizioni"}, "/consegna/<id_>/stato": {"versione": 1, "stato": "consegnata"},
                 "/consegna/<id_>/controlla": {"versione": 1}, "/consegna/<id_>/documenti": {"percorsi": ["m.pdf"], "tipo": "altro", "copre": {"modo": "tutto"}},
                 "/informativa/<id_>/offerte": {"concorrente": "x"}, "/informativa/<id_>/consegne": {"titolo": "x", "scadenza": "2026-01-01"},
                 "/informativa/offerte/<id_>/note": {"sezione": "usi", "commissario": "x", "testo": "x"}, "/informativa/capitolati/<id_>/ids": {"revisione": 1},
                 "/nuvole/<id_>/libera": {"cosa": "originale", "conferma": "N"}, "/nuvole/<id_>/allineamento": {"modo": "file"}}  # fmt: skip
        for metodo, rotta in self.rotte:
            if "<" not in rotta or rotta.startswith(("/ontologia", "/codici/elenchi", "/informativa/adempimenti")):
                continue  # senza oggetti (sotto), id numerici di altre righe, o un tipo e non un id
            with self.subTest(rotta=f"{metodo} {rotta}"):
                percorso = self._percorso(rotta) + (f"?versione={o['versione']}" if "/elementi/" in rotta else "")
                dati = {"data": {"file": (io.BytesIO(b"%PDF-1"), "a.pdf")}} if rotta.endswith("/allegati") else {} if metodo == "GET" else {"json": corpi.get(rotta, {})}
                self.assertEqual((r := c.open(percorso, method=metodo, base_url=ALTRO, **dati)).status_code, 404, r.get_data(as_text=True)[:300])
        # gli id che stanno nel corpo o nell'indirizzo
        sede, vers = self.sede["id"], [o["versione"]]
        altri = [("post", "/verifiche", {"tipo": "clash", "titolo": "x", "versioni": vers}), ("post", "/verifiche", {
                     "tipo": "dati", "titolo": "x", "versioni": vers, "riepilogo": {}, "esiti": []}),
                 ("post", "/esplora", {"versioni": vers}), ("post", "/gruppi/anteprima", {"modelli": [o["modello"]]}),
                 ("post", "/gruppi", {"titolo": "x", "modelli": [o["modello"]]}), ("post", "/matrici", {"titolo": "x", "coppie": [{"a": o["gruppo"], "b": o["gruppo"]}]}),
                 ("post", "/cronologia/confronti", {"versione_id": o["versione"]}), ("post", "/ids/esegui", {"ids": ["ontologia"], "versioni": vers}),
                 ("post", "/ids/esegui", {"ids": [o["ids"]], "versioni": vers}), ("post", "/automazioni", {"titolo": "x", "modello_id": o["modello"], "passi": {"confronto": True}}),
                 ("post", "/automazioni", {"titolo": "x", "passi": {"matrici": [o["matrice"]]}}), ("post", "/automazioni", {"titolo": "x", "passi": {"ids": [o["ids"]]}}),
                 ("post", "/segnalazioni", {"titolo": "x", "versioni": vers}), ("post", "/segnalazioni", {"titolo": "x", "tavola": {"tavola_id": o["tavola"], "x": 1, "y": 1}}),
                 ("post", "/tavole/stampe", {"tavole": [o["tavola"]]}), ("post", "/tavole/revisioni", {"stampa_id": o["stampa"]}),
                 ("post", "/nuvole", {"titolo": "x", "caricamento_id": o["caricamento"]}), ("get", f"/tavole/piani?versioni={o['versione']}", None),
                 ("get", f"/tavole/revisioni/confronto?prima={o['revisione']}&dopo={o['revisione']}", None),
                 # la sede e i contratti sono di un altro ente: questo non li vede
                 ("post", "/tavole/serie", {"titolo": "x", "sede_id": sede}), ("post", "/codici/controllo", {"sede_id": sede}),
                 ("get", f"/codici/cerca?sede_id={sede}&codice=ABCDE", None), ("get", f"/codici/confronto?sede_id={sede}&tipo=locali", None),
                 ("post", "/consegna", {"sede_id": sede, "contratto_id": 1, "titolo": "x", "versioni": vers}),
                 ("post", "/qualita/controlla", {"sede_id": sede, "controlli": ["ontologia"]}), ("get", f"/informativa/adempimenti?informativa={o['informativa']}", None),
                 ("put", f"/informativa/adempimenti/piano?informativa={o['informativa']}", {"stato": "fatto"}), ("post", "/informativa", {"oggetto": "x", "contratto_id": 1}),
                 ("post", "/nuvole", {"titolo": "x", "percorso": "a.las"}), ("get", "/nuvole/archivio", None)]  # fmt: skip
        for metodo, percorso, corpo in altri:
            with self.subTest(rotta=f"{metodo} {percorso} {corpo}"):
                r = c.open(P + percorso, method=metodo.upper(), base_url=ALTRO, **({"json": corpo} if corpo is not None else {}))
                self.assertIn(r.status_code, (404, 409, 422), r.get_data(as_text=True)[:300])
        # gli elenchi: niente dell'altro ente, nemmeno chiedendolo per id
        for rotta in [r for m, r in self.rotte if m == "GET" and "<" not in r]:
            for q in ("", f"?sede_id={sede}&modello_id={o['modello']}&serie_id={o['serie']}&ids={o['versione1']}&id={o['segnalazione']}&tavola_id={o['tavola']}&matrici=1"):
                testo = c.get(P + rotta + q, base_url=ALTRO).get_data().decode(errors="replace")
                self.assertFalse([k for k, v in o.items() if k != "ente" and v in testo], (rotta, q))
        self.assertEqual({k: v for k, v in self._conta().items() if v != prima[k]}, {})

    def test_5_elenchi_aggiornati(self):
        self.assertGreater(len(self.rotte), 150)
        self.assertLessEqual({("GET", r) for r in SERVE_USA} | MOSTRA_PUO, set(self.rotte))

    def _conta(self) -> dict[str, int]:
        """Righe delle tabelle del BIM (senza le preferenze, che ognuno cambia per sé)."""

        async def conta():
            motore = create_async_engine(self.url)
            async with motore.connect() as c:
                nomi = await c.run_sync(lambda s: inspect(s).get_table_names())
                fuori = {t: await c.scalar(select(func.count()).select_from(Base.metadata.tables[t])) for t in sorted(nomi)
                         if t.startswith("bim_") and t in Base.metadata.tables and t not in ("bim_avvisi_preferenze", "bim_automazioni_seguaci", "bim_impostazioni")}  # fmt: skip
            await motore.dispose()
            return fuori

        return asyncio.run(conta())


if __name__ == "__main__":
    unittest.main(verbosity=2)
