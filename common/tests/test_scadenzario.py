"""Scadenzario unico: lettura dei moduli, permessi, rinvii, viste. Dati inventati.
    python3 -m unittest common.tests.test_scadenzario
"""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import common.contabilita.modelli  # noqa: F401
import common.patrimonio.modelli  # noqa: F401
import common.procedimento.modelli  # noqa: F401
import common.esecuzione.modelli_materiali  # noqa: F401
import common.esecuzione.modelli_sicurezza  # noqa: F401
from common.esecuzione.modelli_verbali import REGISTRATO, Verbale
import common.trasparenza_sito.modelli  # noqa: F401
from common import collegamenti
import common.accesso_atti.modelli  # noqa: F401 (le tabelle di tutte le fonti, prima di create_all)
from common.dati_ente import prova
from common.dati_ente.modelli import Contratto, Sede
from common.models import Base, Ente, Struttura, User
from common.scadenzario import esistenti as E
from common.scadenzario import raccolta as R
from common.scadenzario import vista as V
from common.scadenzario.base import Scadenza
from common.scadenzario.modelli import LIBERE, Libera, Seguito

OGGI = date(2026, 12, 31)
RADICE = Path(__file__).resolve().parents[2]


def riga(chiave="a", giorni=10, voce="affitti.attive", **altro) -> Scadenza:
    return Scadenza("affitti", chiave, OGGI + timedelta(days=giorni), "Fine del contratto", voce, "Bar Prova", **altro)


def persona(i: str, nome: str = "", **altro) -> User:
    return User(id=i, ente_id="e", username=i, nome_completo=nome or i, email=f"{i}@example.it", attivo=True, **altro)


class Vista(unittest.TestCase):
    def chi(self, i="u1", **voci):
        return V.Chi(i, f"{i}@example.it", {k.replace("__", "."): v for k, v in voci.items()})

    def contorno(self, seguiti=(), libere=()):
        return V.Contorno({(s.fonte, s.chiave): s for s in seguiti}, list(libere), {i: persona(i) for i in ("u1", "u2", "u3")})

    def test_si_vede_solo_con_il_permesso_della_scheda(self):
        righe = [riga(), riga("b", voce="contratti.garanzie"), riga("c", voce="inesistente.x")]
        visti = V.componi(righe, self.contorno(), self.chi(affitti__attive="mostra", home="mostra"), OGGI)
        self.assertEqual([(r["chiave"], r["modificabile"]) for r in visti], [("a", False)])
        self.assertEqual(visti[0]["percorso"], "/vai/affitti/locazioni-attive")
        self.assertEqual(len(V.componi(righe, self.contorno(), V.Chi("x", "", {}, True), OGGI)), 3)

    def test_rinvio_non_cambia_la_data(self):
        s = Seguito(fonte="affitti", chiave="a", rinviata_al=OGGI + timedelta(days=60), rinvio_data=OGGI - timedelta(days=5), rinvio_motivo="Attesa parere")
        chi = self.chi(affitti__attive="usa")
        (r,) = V.componi([riga(giorni=-5)], self.contorno([s]), chi, OGGI)
        self.assertEqual((r["giorni"], r["rinvio"]["attivo"]), (-5, True))
        self.assertTrue(V.nella_vista(r, "scadute"))
        self.assertEqual(V.filtra([r], senza_rinviate=True), [])
        (r,) = V.componi([riga(giorni=30)], self.contorno([s]), chi, OGGI)  # nel modulo la data è cambiata: il rinvio non vale più
        self.assertIsNone(r["rinvio"])

    def test_responsabile_e_mie(self):
        c = self.contorno([Seguito(fonte="affitti", chiave="b", responsabile_id="u2", sostituto_id="u1")])
        righe = [riga("a", responsabile="U1@example.it"), riga("b", responsabile="u3@example.it"), riga("c", responsabile="fuori@example.it")]
        visti = {r["chiave"]: r for r in V.componi(righe, c, self.chi(affitti__attive="mostra"), OGGI)}
        self.assertEqual([visti[k]["responsabile"] for k in "abc"], ["u1", "u2", "fuori@example.it"])
        self.assertEqual([visti[k]["mia"] for k in "abc"], [True, True, False])
        self.assertEqual([visti[k]["dal_modulo"] for k in "abc"], [True, False, True])

    def test_libere(self):
        x = Libera(id="l1", ente_id="e", data=OGGI, titolo="Rinnovo firma", creata_da_id="u1", peso="normale")
        y = Libera(id="l2", ente_id="e", data=OGGI, titolo="Rapporto", creata_da_id="u1", voce="contratti.contratti", peso="normale")
        c = self.contorno([Seguito(fonte=LIBERE, chiave="l1", responsabile_id="u2")], [x, y])
        self.assertEqual(len(V.componi([], c, self.chi("u1"), OGGI)), 2)
        self.assertEqual([r["chiave"] for r in V.componi([], c, self.chi("u2"), OGGI)], ["l1"])
        self.assertEqual([(r["chiave"], r["modificabile"]) for r in V.componi([], c, self.chi("u3", contratti__contratti="mostra"), OGGI)], [("l2", False)])

    def test_viste(self):
        righe = V.componi([riga(str(g), g) for g in (-1, 0, 7, 8, 90, 200)], self.contorno(), self.chi(affitti__attive="mostra"), OGGI)
        self.assertEqual(V.conti(righe), {"scadute": 1, "7": 2, "30": 3, "90": 4, "180": 4})

    def test_responsabile_della_struttura(self):
        strutture = {"d": Struttura(id="d", codice="D", descrizione="Direzione", responsabile="Ing. Ada Prova"),
                     "u": Struttura(id="u", codice="U", descrizione="Ufficio", padre_id="d", responsabile="Dott.ssa Bea Esempio")}  # fmt: skip
        ada, bea, ugo = persona("ada", "Prova Ada"), persona("bea", "Bea Esempio", struttura_id="u"), persona("ugo", "Ugo Terzi", struttura_id="u")
        self.assertIs(V.capo(ugo, strutture, [ada, bea, ugo]), bea)
        self.assertIs(V.capo(bea, strutture, [ada, bea, ugo]), ada)  # chi è già il responsabile: quello sopra
        self.assertIsNone(V.capo(ada, strutture, [ada, bea, ugo]))
        self.assertIsNone(V.capo(ugo, strutture, [ugo, persona("a1", "Bea Esempio"), persona("a2", "Bea Esempio")]))  # omonimi


class Percorsi(unittest.TestCase):
    def test_portano_a_pagine_vere(self):
        """Le schede scritte in esistenti.py ci sono nell'elenco che la prova dell'interfaccia riscrive."""
        testo = (RADICE / "progettazione" / "aura_collegamenti.md").read_text(encoding="utf-8")
        da_provare = [("energia" if t == "mt_depositi" else "manutenzione", s) for t, s in E.MANUTENZIONE.items()]
        da_provare += [("manutenzione", ("Autorizzazioni", "Scarichi, fosse e pozzi", "Titoli"))] + [("affitti", s) for s in E.AFFITTI.values()]
        da_provare += [("contratti", E.schede_contratto(f)) for f in ("affidamento", *E.FAMIGLIE)] + [("patrimonio", ("Sedi",)), ("patrimonio", ("Padiglioni",))]
        da_provare += [("prevenzione_incendi", s) for s in (("Attività soggette", "Attività delle sedi"), ("Adeguamento", "Piano delle strutture"), ("Riferimenti", "Scadenze di legge"))]
        da_provare += [("energia", s) for s in (("ARERA", "Contributo"), ("ARERA", "Indagini"), ("ARERA", "Anagrafica"), ("APE", "Copertura delle sedi"), ("GSE", "Convenzioni"),
                                               ("GSE", "Conto termico"), ("Rendicontazioni",), ("Utenze", "Convenzioni"))]  # fmt: skip
        da_provare += [("contabilita", ("Fatture",)), ("trasparenza", ("Obblighi",)), ("procedimento", ("Riepilogo",))]
        for voce, schede in da_provare:
            self.assertIn(f"`{collegamenti.percorso(voce, *schede)}`", testo)


class Raccolta(unittest.TestCase):
    def test_moduli_veri_e_uno_rotto(self):
        async def principale():
            with tempfile.TemporaryDirectory() as cartella:
                motore = create_async_engine(f"sqlite+aiosqlite:///{cartella}/x.db")
                async with motore.begin() as c:
                    await c.run_sync(Base.metadata.create_all)
                await prova.prepara(motore)
                sessioni = async_sessionmaker(motore, expire_on_commit=False)
                oggi = date.today()
                async with sessioni() as s:
                    ente = Ente(codice="e", nome="Ente", dati_json={}, moduli_json=[])
                    s.add(ente)
                    await s.flush()
                    uno, due = (await s.execute(Contratto.__table__.select().order_by(Contratto.id).limit(2))).all()
                    await s.execute(update(Contratto).values(data_fine=None))
                    await s.execute(update(Contratto).where(Contratto.id == uno.id).values(stato="esecuzione", data_fine=oggi - timedelta(days=3)))
                    await s.execute(update(Contratto).where(Contratto.id == due.id).values(stato="esecuzione", data_fine=oggi, durata_giorni=100, data_inizio=oggi, data_opzione=oggi + timedelta(days=9)))
                    await s.execute(update(Sede).where(Sede.id == 9).values(in_costruzione=True, fine_lavori_prevista=oggi + timedelta(days=20)))
                    s.add(Verbale(ente_id=ente.id, contratto_id=due.id, tipo="consegna", modalita="totale", numero=1, data=oggi - timedelta(days=30), oggetto="c", fase="47",
                                  stato=REGISTRATO))  # fmt: skip
                    await s.commit()
                async def rotto(*_):
                    raise RuntimeError("modulo in errore")
                with mock.patch.dict(E.ESISTENTI, affitti=("Affitti", rotto)), self.assertLogs("aura.scadenzario", "ERROR"):
                    r = await R.raccogli(sessioni, ente.id)
                self.assertEqual(r.mancanti, [{"fonte": "affitti", "nome": "Affitti"}])
                trovate = {(x.fonte, x.titolo, (x.data - oggi).days) for x in r.righe}
                self.assertLessEqual({("contratti", "Fine del contratto", -3), ("contratti", "Fine del contratto", 100), ("contratti", "Termine per l'opzione", 9),
                                      ("cantieri", "Fine lavori prevista", 20)}, trovate)
                lavori = next(x for x in r.righe if x.fonte == "esecuzione")  # consegna 30 giorni fa, 100 giorni di tempo
                self.assertEqual(((lavori.data - oggi).days, lavori.contratto_id, lavori.voce, lavori.peso), (70, due.id, "procedimento.esecuzione", "alto"))
                self.assertIn(f"`{collegamenti.percorso('procedimento', lavori.percorso[0])}`", (RADICE / "progettazione" / "aura_collegamenti.md").read_text(encoding="utf-8"))  # fmt: skip
                self.assertEqual(len({(x.fonte, x.chiave) for x in r.righe}), len(r.righe))
                solo = await R.raccogli(sessioni, ente.id, con_dati=False)
                self.assertEqual((solo.righe, solo.mancanti), ([], []))
                R.azzera()
                prima = await R.leggi(sessioni, ente.id)
                self.assertEqual(prima.mancanti, [])
                self.assertIs(await R.leggi(sessioni, ente.id), prima)
                self.assertIsNot(await R.leggi(sessioni, ente.id, aggiorna=True), prima)
                await motore.dispose()

        asyncio.run(principale())


if __name__ == "__main__":
    unittest.main()
