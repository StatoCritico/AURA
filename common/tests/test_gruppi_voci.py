"""AURA – voci del menu per i permessi dei gruppi (common/gruppi.py): struttura della tabella e
confronto con frontend/src/lib/stato/voci_menu.dart (la stessa tabella).
    python -m unittest common.tests.test_gruppi_voci
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE))

from common import gruppi as G


# schede aggiunte dopo la migrazione 0080 (righe della matrice create da assicura_gruppi)
SCHEDE_DOPO_0080 = {"amministrazione.stato_servizi", "amministrazione.riservatezza", "amministrazione.rup",
                    "archivi.webhook", "patrimonio.identifica", "archivi.argomenti", "archivi.ricerca_web",
                    "amministrazione.registro_ia",  # S2
                    *G.MACRO.values(),  # 26 e 30/12/2026: le righe «Macro»
                    "contratti.assistenti", "contratti.proposte", "contratti.presa_in_carico",
                    # 21/12/2026: Manutenzione con le schede, Prev. incendi
                    "manutenzione.sedi", "manutenzione.padiglioni", "prevenzione_incendi.sedi",
                    "prevenzione_incendi.attivita", "prevenzione_incendi.scadenze", "prevenzione_incendi.squadra",
                    "prevenzione_incendi.elenco", "prevenzione_incendi.documenti",
                    "prevenzione_incendi.elenco",
                    # 23/12/2026: Prev. incendi, schede della strategia antincendio
                    "prevenzione_incendi.adeguamento", "prevenzione_incendi.programma",
                    "prevenzione_incendi.documento", "prevenzione_incendi.riferimenti",
                    # 22/12/2026: Trasparenza → Obblighi e Contratti pubblicati
                    "trasparenza.obblighi", "trasparenza.contratti",
                    # 23/12/2026: registri di Manutenzione, Energia con le schede
                    *(k for k, _, p in G.VOCI_MENU if p in ("manutenzione", "energia", "affitti", "procedimento", "contabilita", "bim", "programmazione")),
                    # 31/12/2026
                    "contratti.garanzie", "contratti.subappalti", "atti.tabelle", "atti.linee_guida", "atti.relazioni", "atti.accesso"}
# voci della 0080 che oggi sono principali con schede (le schede prendono il loro permesso)
DIVENTATE_PRINCIPALI = {"manutenzione", "energia"}


class VociMenu(unittest.TestCase):
    def test_principali_nell_ordine_del_menu(self):
        self.assertEqual(list(G.PRINCIPALI), ["home", "patrimonio", "programmazione", "contratti", "atti", "procedimento", "contabilita", "bim", "affitti", "manutenzione",
                                              "prevenzione_incendi", "energia",
                                              "archivi", "trasparenza", "strumenti", "amministrazione"])  # fmt: skip

    def test_schede(self):
        self.assertEqual(len(set(G.VOCI)), len(G.VOCI_MENU))  # chiavi uniche
        for chiave, etichetta, principale in G.VOCI_MENU:
            self.assertNotEqual(etichetta, "Guida")  # non è una funzione
            if principale is not None:
                self.assertIn(principale, G.PRINCIPALI)
                self.assertTrue(chiave.startswith(principale + "."), chiave)
            else:
                self.assertNotIn(".", chiave)
        # le schede della prima riga di ogni voce, nell'ordine delle barre
        self.assertEqual([G.VOCI[k] for k in G.SECONDARIE["atti"]][:2], ["I miei atti", "Assistente"])  # 19/12/2026
        self.assertEqual([G.VOCI[k] for k in G.SECONDARIE["patrimonio"]][:2], ["Mappa", "Sedi"])
        self.assertEqual([G.VOCI[k] for k in G.SECONDARIE["contratti"]][0], "Contratti")
        self.assertEqual([G.VOCI[k] for k in G.SECONDARIE["trasparenza"]], ["Obblighi", "Contratti pubblicati", "Verifiche ANAC", "Anticorruzione", "Performance"])
        self.assertEqual([G.VOCI[k] for k in G.SECONDARIE["strumenti"]][-2:], ["Ricerche e feedback", "Macro"])
        self.assertEqual(G.SECONDARIE["home"], [])
        # si memorizzano le schede e le principali senza schede
        self.assertEqual(set(G.FOGLIE), {k for k, _, p in G.VOCI_MENU if p} | {"home"})
        # 21/12/2026: Manutenzione con Sedi e Padiglioni, Prev. incendi fra Manutenzione ed Energia
        self.assertEqual([G.VOCI[k] for k in G.SECONDARIE["manutenzione"]][:5],
                         ["Sedi", "Padiglioni", "Fascicolo", "Nuovi impianti", "Autorizzazioni"])
        self.assertEqual([G.VOCI[k] for k in G.SECONDARIE["prevenzione_incendi"]],
                         ["Sedi", "Adeguamento", "Attività soggette", "Scadenze", "Documenti VVF", "Elenco DPR 151", "SGSA",
                          "Programma e risorse", "Documento di strategia", "Riferimenti"])  # fmt: skip
        # 23/12/2026: Procedimento nasce con i permessi di Contratti e di «I miei atti»
        self.assertEqual([G.VOCI[k] for k in G.SECONDARIE["procedimento"]],
                         ["Quadro economico", "Collegamenti", "Fasi", "Attività", "Corrispondenza", "Protocollo", "Revisione prezzi", "Riepilogo",
                          "Esecuzione", "CRE e collaudo", "Fascicolo dell'opera"])  # fmt: skip
        self.assertEqual([G.VOCI[k] for k in G.SECONDARIE["contabilita"]][0], "Riepilogo")
        self.assertIn("contabilita.prezzari", G.FOGLIE)  # 24/12/2026: i prezzari solo qui
        self.assertEqual(G.voci_precedenti("procedimento.fasi"), ("contratti.contratti", "contratti"))
        self.assertEqual(G.voci_precedenti("procedimento.corrispondenza"), ("atti.miei_atti", "atti"))
        # 24/12/2026: Riepilogo prende il permesso già dato alla scheda che sostituisce
        self.assertEqual(G.voci_precedenti("procedimento.riepilogo"), ("procedimento.economico", "contratti.contratti", "contratti"))
        self.assertEqual(G.voci_precedenti("contabilita.riepilogo"), ("contabilita.quadro", "contratti.contratti", "contratti"))
        # 22/12/2026: Obblighi e Contratti pubblicati nascono con il permesso della scheda Contratti
        self.assertEqual(G.voci_precedenti("trasparenza.obblighi"), ("contratti.contratti", "contratti"))
        self.assertEqual(G.voci_precedenti("prevenzione_incendi.squadra"), ("manutenzione", "manutenzione.sedi"))
        # 23/12/2026: le schede della strategia nascono con il permesso di Attività soggette
        for k in ("adeguamento", "programma", "documento", "riferimenti"):
            self.assertEqual(G.voci_precedenti(f"prevenzione_incendi.{k}"),
                             ("prevenzione_incendi.attivita", "manutenzione", "manutenzione.sedi"))  # fmt: skip

    def test_permessi_delle_principali_e_voci_precedenti(self):
        foglie = {k: G.INATTIVO for k in G.FOGLIE} | {"contratti.operatori": G.MOSTRA, "atti.fasi": G.USA}
        tutte = G.con_principali(foglie)
        self.assertEqual((tutte["contratti"], tutte["atti"], tutte["patrimonio"]), (G.MOSTRA, G.USA, G.INATTIVO))
        self.assertEqual(G.voce_precedente("patrimonio.sedi"), "patrimonio")
        self.assertEqual(G.voce_precedente("trasparenza.verifiche_anac"), "trasparenza")
        self.assertEqual(G.voce_precedente("atti.assistente"), "assistente")
        self.assertEqual(G.voce_precedente("home"), "home")
        # Assistenti (19/12/2026) nasce con il permesso della scheda Contratti (o della vecchia voce)
        self.assertEqual(G.voci_precedenti("contratti.assistenti"), ("contratti.contratti", "contratti"))
        self.assertEqual(G.foglie_di("home"), ["home"])
        self.assertEqual(G.foglie_di("contratti"), [*G.SECONDARIE["contratti"], "contratti.macro"])

    def test_bim(self):
        """24/12/2026: le schede nascono con il permesso di Patrimonio → Sedi; ACDat e Configurazione solo per Admin."""
        self.assertEqual([G.VOCI[k] for k in G.SECONDARIE["bim"]],
                         ["Sedi", "Modelli", "Visualizzatore", "Esplora", "Tavole", "Verifica progetto", "Cantiere e BCF",
                          "Gestione informativa", "Consegna as built", "ACDat", "Configurazione"])
        for k in G.SECONDARIE["bim"]:
            with self.subTest(k):
                if k in ("bim.acdat", "bim.configurazione"):
                    self.assertNotIn("patrimonio", G.voci_precedenti(k)[0])
                    self.assertEqual(G.permesso_iniziale("TECNICI", k), G.INATTIVO)
                else:
                    self.assertEqual(G.voci_precedenti(k), ("patrimonio.sedi",))
                    self.assertEqual(G.permesso_iniziale("TECNICI", k), G.MOSTRA)
                self.assertEqual(G.permesso_iniziale(G.ADMIN, k), G.USA)

    def test_rup_passata_ad_amministrazione(self):
        """23/12/2026: «Usa» resta «Usa» anche fra i permessi personali; chi consultava soltanto non vede Amministrazione."""
        import asyncio

        from sqlalchemy import delete
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

        from common.models import Base, Ente, GruppoVoce, User, UtenteVoce

        async def prova():
            motore = create_async_engine("sqlite+aiosqlite://")
            async with motore.begin() as c:
                await c.run_sync(lambda x: Base.metadata.create_all(x, tables=[
                    Base.metadata.tables[t] for t in ("enti", "strutture", "gruppi", "gruppo_voci", "users", "utente_voci")]))  # fmt: skip
            async with AsyncSession(motore, expire_on_commit=False) as db:
                ente = Ente(codice="prova", nome="Ente di prova", dati_json={}, moduli_json=[])
                db.add(ente)
                await db.flush()
                gruppi = await G.assicura_gruppi(db, ente.id)
                await db.execute(delete(GruppoVoce).where(GruppoVoce.voce == "amministrazione.rup"))
                for codice, permesso in (("AMMINISTRATIVI", G.USA), ("TECNICI", G.MOSTRA)):
                    db.add(GruppoVoce(gruppo_id=gruppi[codice].id, voce="contratti.rup", permesso=permesso))
                u = User(ente_id=ente.id, username="uno", origine="LOCALE", ruoli=[])
                G.assegna(u, gruppi["TECNICI"])
                db.add(u)
                await db.flush()
                db.add(UtenteVoce(user_id=u.id, voce="contratti.rup", permesso=G.USA))
                await db.commit()
                gruppi = await G.assicura_gruppi(db, ente.id)
                await db.commit()
                voci = {c: (await G.voci_gruppo(db, gruppi[c]))["amministrazione.rup"] for c in ("AMMINISTRATIVI", "TECNICI")}
                return voci, await G.voci_personali(db, u)

        voci, personali = asyncio.run(prova())
        self.assertEqual(voci, {"AMMINISTRATIVI": G.USA, "TECNICI": G.INATTIVO})
        self.assertEqual(personali, {"amministrazione.rup": G.USA})

    def test_schede_della_strategia_antincendio(self):
        """23/12/2026: per i gruppi salvati prima, le quattro schede nuove hanno il permesso di Attività soggette (non quello
        di SGSA, l'ex Squadra antincendio); dove Prev. incendi non c'era ancora vale quello di Manutenzione."""
        import asyncio

        from sqlalchemy import delete
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

        from common.models import Base, Ente, GruppoVoce

        nuove = [f"prevenzione_incendi.{k}" for k in ("adeguamento", "programma", "documento", "riferimenti")]
        prima = {  # righe salvate di ogni gruppo
            "TECNICI": {"prevenzione_incendi.attivita": G.USA, "prevenzione_incendi.squadra": G.INATTIVO},
            "ENERGIA": {"prevenzione_incendi.attivita": G.INATTIVO, "prevenzione_incendi.squadra": G.USA},
            "RUP": {"manutenzione": G.USA},  # prima delle schede di Manutenzione
            "PROVVEDITORE": {"manutenzione.sedi": G.USA, "manutenzione.padiglioni": G.INATTIVO},
        }

        async def prova():
            motore = create_async_engine("sqlite+aiosqlite://")
            async with motore.begin() as c:
                await c.run_sync(lambda x: Base.metadata.create_all(x, tables=[
                    Base.metadata.tables[t] for t in ("enti", "strutture", "gruppi", "gruppo_voci", "users", "utente_voci")]))  # fmt: skip
            async with AsyncSession(motore, expire_on_commit=False) as db:
                ente = Ente(codice="prova", nome="Ente di prova", dati_json={}, moduli_json=[])
                db.add(ente)
                await db.flush()
                gruppi = await G.assicura_gruppi(db, ente.id)
                for codice, righe in prima.items():
                    await db.execute(delete(GruppoVoce).where(GruppoVoce.gruppo_id == gruppi[codice].id, (
                        GruppoVoce.voce.like("prevenzione_incendi.%") | GruppoVoce.voce.like("manutenzione%"))))  # fmt: skip
                    db.add_all(GruppoVoce(gruppo_id=gruppi[codice].id, voce=v, permesso=p) for v, p in righe.items())
                await db.commit()
                gruppi = await G.assicura_gruppi(db, ente.id)
                await db.commit()
                return {c: await G.voci_gruppo(db, gruppi[c]) for c in prima}

        voci = asyncio.run(prova())
        attesi = {"TECNICI": G.USA, "ENERGIA": G.INATTIVO, "RUP": G.USA, "PROVVEDITORE": G.USA}
        for codice, permesso in attesi.items():
            self.assertEqual({voci[codice][k] for k in nuove}, {permesso}, codice)
        # le righe che c'erano restano; le altre schede di Prev. incendi ereditano ancora da Manutenzione
        self.assertEqual((voci["TECNICI"]["prevenzione_incendi.squadra"], voci["ENERGIA"]["prevenzione_incendi.squadra"]),
                         (G.INATTIVO, G.USA))  # fmt: skip
        for codice in ("RUP", "PROVVEDITORE"):
            for k in ("sedi", "attivita", "scadenze", "elenco", "squadra"):
                self.assertEqual(voci[codice][f"prevenzione_incendi.{k}"], G.USA, (codice, k))

    def test_allineate_al_frontend(self):
        dart = (RADICE / "frontend" / "src" / "lib" / "stato" / "voci_menu.dart").read_text(encoding="utf-8")
        trovate = re.findall(r"VocePermessi\(\s*'([^']+)',\s*'((?:[^'\\]|\\.)*)',\s*(?:'([^']+)'|null)\)", dart)
        self.assertEqual([(k, e.replace("\\'", "'"), p or None) for k, e, p in trovate], list(G.VOCI_MENU))

    def test_migrazione_0080_con_le_stesse_voci(self):
        sql = (RADICE / "deploy" / "k8s" / "sql" / "0080_gruppi_voci_secondarie.sql").read_text(encoding="utf-8")
        coppie = re.findall(r"SELECT '([a-z_.]+)'(?: AS voce)?, '([a-z_]+)'", sql)
        # le schede aggiunte dopo la 0080 non vi compaiono: le loro righe le crea l'API
        # (assicura_gruppi) con il permesso iniziale
        # stesso insieme di voci; l'ordine del menu può cambiare dopo la 0080 (19/12/2026: Sedi, Contratti, Assistente)
        coppie = [c for c in coppie if c[0] not in DIVENTATE_PRINCIPALI]
        self.assertEqual(sorted(coppie), sorted((f, G.voce_precedente(f)) for f in G.FOGLIE if f not in SCHEDE_DOPO_0080))

    def test_righe_macro(self):
        """30/12/2026: una riga «Macro» sotto ogni voce principale tranne AURA-Home, ultima; non è una scheda e non fa comparire la voce."""
        self.assertEqual(set(G.MACRO), set(G.PRINCIPALI) - {"home"})
        self.assertEqual(G.RIGHE_MACRO, {f"{p}.macro" for p in G.PRINCIPALI if p not in ("home", "strumenti")})
        for p, riga in G.MACRO.items():
            self.assertEqual([k for k, _, x in G.VOCI_MENU if x == p][-1], riga)
            self.assertEqual(riga in G.SECONDARIE[p], p == "strumenti")
            self.assertIn(riga, G.foglie_di(p))
            self.assertIn(riga, G.FOGLIE)
        tutte = G.con_principali({k: G.USA if k in G.RIGHE_MACRO else G.INATTIVO for k in G.FOGLIE})
        self.assertEqual((tutte["patrimonio"], tutte["patrimonio.macro"]), (G.INATTIVO, G.USA))
        for codice, riga, atteso in (("TECNICI", "patrimonio.macro", G.USA), ("TECNICI", "archivi.macro", G.INATTIVO), ("TECNICI", "bim.macro", G.USA),
                                     ("PATRIMONIO", "affitti.macro", G.USA), ("RUP", "affitti.macro", G.INATTIVO), (G.ADMIN, "archivi.macro", G.USA),
                                     (G.VISITATORI, "patrimonio.macro", G.INATTIVO), (G.VISITATORI, "strumenti.macro", G.INATTIVO)):  # fmt: skip
            self.assertEqual(G.permesso_iniziale(codice, riga), atteso, (codice, riga))

    def test_permessi_predefiniti(self):
        """1/12/2026: Strumenti «Usa» per tutti, Archivi e Amministrazione «Inattivo» tranne Admin,
        il resto «Mostra»; la migrazione 0081 tocca le stesse voci, una volta sola."""
        for codice in ("VISITATORI", "TECNICI", "NUOVO_GRUPPO"):
            self.assertEqual(G.permesso_iniziale(codice, "strumenti.da_pdf"), G.USA)
            self.assertEqual(G.permesso_iniziale(codice, "strumenti.feedback"), G.USA)
            self.assertEqual(G.permesso_iniziale(codice, "strumenti.macro"), G.INATTIVO if codice == "VISITATORI" else G.USA)
            self.assertEqual(G.permesso_iniziale(codice, "archivi.popola"), G.INATTIVO)
            self.assertEqual(G.permesso_iniziale(codice, "amministrazione.utenti"), G.INATTIVO)
            self.assertEqual(G.permesso_iniziale(codice, "patrimonio.sedi"), G.MOSTRA)
            self.assertEqual(G.permesso_iniziale(codice, "home"), G.MOSTRA)
        self.assertEqual({G.permesso_iniziale(G.ADMIN, f) for f in G.FOGLIE}, {G.USA})
        sql = (RADICE / "deploy" / "k8s" / "sql" / "0081_gruppi_permessi_predefiniti.sql").read_text(encoding="utf-8")
        self.assertIn("aura_migrazioni_una_volta", sql)
        self.assertIn("'strumenti.%'", sql)
        self.assertIn("'archivi.%'", sql)
        self.assertIn("'amministrazione.%'", sql)
        kustomization = (RADICE / "deploy" / "k8s" / "kustomization.yaml").read_text(encoding="utf-8")
        self.assertIn("sql/0081_gruppi_permessi_predefiniti.sql", kustomization)


if __name__ == "__main__":
    unittest.main()
