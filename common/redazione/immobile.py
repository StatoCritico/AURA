"""Dossier dell'immobile (31/12/2026): ciò che AURA sa di una sede, ordinato secondo lo scopo (vendita, locazione, lavori, ispezione).

I capitoli, i loro pesi, i documenti da avere e l'età massima dei dati sono in immobile.yaml; le regole sulle incongruenze in
immobile_regole.py. Nessun valore di mercato. È un documento riservato: solo modello interno. I nomi delle controparti delle locazioni
compaiono solo nelle tabelle, a chi può vedere le locazioni; i codici fiscali mai.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from common.redazione import progetto as P
from common.redazione import schede_sede as SC
from common.redazione.base import Contesto, Domanda, Raccolta, Sezione, Tipo
from common.redazione.dati_sede import DatiSede, leggi
from common.redazione.immobile_regole import GRAVITA, eta, rilievi
from common.redazione.progetto import Risposte, gma
from common.relazioni import Tabella

AVVERTENZE = ("Il dossier riporta i dati presenti in AURA alla data indicata. Non stima il valore di mercato e non sostituisce la verifica notarile, "
              "ipotecaria, urbanistica ed edilizia. I punti segnalati sono da controllare sui documenti originali.")  # fmt: skip


@cache
def configurazione() -> dict[str, Any]:
    return yaml.safe_load((Path(__file__).parent / "immobile.yaml").read_text("utf-8"))


def elenco_domande() -> list[Domanda]:
    return [
        Domanda("scopo", "A che cosa serve il dossier?", "scelta", tuple((k, v["nome"]) for k, v in configurazione()["scopi"].items()), True, "Decide l'ordine dei capitoli e che cosa pesa di più"),
        Domanda("dettagli", "C'è altro da sapere? Per esempio la parte dell'immobile interessata", "testo_lungo"),
        Domanda("documenti", "Quali documenti ci sono già, fuori da AURA? Uno per riga", "testo_lungo"),
    ]  # fmt: skip


async def domande(c: Contesto, soggetto: dict[str, Any]) -> list[Domanda]:
    return elenco_domande()


async def raccogli(c: Contesto, soggetto: dict[str, Any], risposte: dict[str, Any]) -> Raccolta:
    sede_id = P.scelta_sede(soggetto)
    if sede_id is None:
        raise LookupError("Per il dossier serve una sede")
    out = componi(Risposte(elenco_domande(), risposte), await leggi(c, sede_id), date.today())
    out.sede_id, out.contratto_id = sede_id, soggetto.get("contratto_id")
    return out


def componi(r: Risposte, d: DatiSede, oggi: date) -> Raccolta:
    conf = configurazione()
    scopo = r("scopo") if r("scopo") in conf["scopi"] else "vendita"
    s = conf["scopi"][scopo]
    trovati = rilievi(d, scopo, oggi, conf)
    schede = {k: SC.SCHEDE[k](d) for k, _ in s["capitoli"]}
    identita = SC.identita(d)
    righe_doc, senza = P.documenti(s["documenti"], d, r("documenti"))
    necessari = [x for x, y, z in righe_doc if y == "Sì" and z not in (P.IN_AURA, P.DICHIARATO)]
    gravi = [x for x in trovati if x.gravita == 3]
    evidenza = [schede[k].titolo.lower() for k, peso in s["capitoli"] if peso == 3]
    conteggi = (f"Punti da risolvere: {len(trovati)}, di cui {len(gravi)} di gravità alta. " if trovati else "Le regole di controllo non segnalano punti critici. ") + (
        f"Documenti necessari che mancano: {len(necessari)}." if necessari else "I documenti necessari risultano presenti.")  # fmt: skip
    dettagli = r("dettagli")
    sezioni = [
        Sezione("sintesi", "Sintesi", {"immobile": identita.dati, "scopo": s["nome"], "in_evidenza": [schede[k].testo for k, peso in s["capitoli"] if peso == 3],
                                       "conteggi": conteggi, "primi_punti": [x.testo for x in trovati[:3]], **({"precisazioni": dettagli} if dettagli else {})},
                fonti=identita.fonti, istruzioni="Scrivi la sintesi del dossier in due paragrafi: che cos'è l'immobile e la situazione per lo scopo indicato, poi i punti più importanti. "
                "Non dare valori di mercato e non dire se l'operazione conviene.",
                testo=f"{identita.testo}\nScopo del dossier: {s['nome'].lower()}. In evidenza: {', '.join(evidenza)}. {conteggi}" + (f"\nPrecisazioni: {dettagli}" if dettagli else ""),
                da_verificare=[] if r("scopo") else ["Da verificare: scopo del dossier non indicato, si è considerata la vendita."]),
        Sezione("punti_critici", "Punti critici, dal più importante",
                tabelle=[Tabella("Punti critici", ["N.", "Gravità", "Capitolo", "Punto"], [[str(i), GRAVITA[x.gravita], schede[x.capitolo].titolo if x.capitolo in schede else x.capitolo, x.testo]
                                                                                        for i, x in enumerate(trovati, 1)])] if trovati else [],
                testo=("L'ordine dipende dalla gravità e dal peso del capitolo per questo scopo. " if trovati else "Nessun punto critico secondo le regole di AURA. ") + " ".join(s["controlli"])),
    ]  # fmt: skip
    for n, (k, _) in enumerate(s["capitoli"], 1):
        x = schede[k]
        suoi = [y.testo for y in trovati if y.capitolo == k]
        sezioni.append(Sezione(k, f"{n}. {x.titolo}", x.dati, x.tabelle, x.fonti, testo=x.testo, da_verificare=([x.testo] if x.vuota else []) + [f"Da verificare: {y}" for y in suoi]))
    incongruenze = [x for x in trovati if x.confronto]
    righe_eta = eta([identita, *schede.values()], oggi, conf["limiti_eta"])
    sezioni += [
        Sezione("incongruenze", "Incongruenze fra le fonti", tabelle=[Tabella("Incongruenze", ["Che cosa non torna", "Fonti a confronto"], [[x.testo, x.confronto] for x in incongruenze])] if incongruenze else [],
                testo="AURA non sceglie quale fonte sia giusta: va corretta quella sbagliata." if incongruenze else "Le fonti visibili non si contraddicono, secondo le regole di AURA."),
        Sezione("eta", "Età dei dati", tabelle=[Tabella("Data di ogni dato", ["Documento o dato", "Data", "Età in giorni", "Esito"], [[a, b, "" if g is None else str(g), e] for a, b, g, e in righe_eta])] if righe_eta else [],
                testo=f"Età calcolata al {gma(oggi)}. I limiti oltre i quali un dato è segnato come vecchio sono scelte dell'ufficio, non termini di legge."
                + ("" if righe_eta else " Da verificare: nessun dato ha una data."), da_verificare=[f"Da verificare: {a} ({e})." for a, _, _, e in righe_eta if e.startswith("vecchio") or e == "senza data"][:15]),
        Sezione("documenti", "Documenti", tabelle=[Tabella(f"Documenti per: {s['nome'].lower()}", ["Documento", "Necessario", "Situazione"], righe_doc)], testo="Ciò che c'è e ciò che va reperito."),
        Sezione("avvertenze", "Avvertenze", testo=AVVERTENZE),
        P.sezione_firma("Il tecnico che ha verificato il dossier"),
    ]  # fmt: skip
    out = Raccolta(f"Dossier dell'immobile {d.nome}", f"{s['nome']}, dati al {gma(oggi)}", sezioni, senza + d.mancanti_permessi())
    out.mancanti += verifica(out)
    return out


def verifica(r: Raccolta, testi: Mapping[str, str] | None = None) -> list[str]:
    return P.controlla(r, None, testi)


TIPO = Tipo("immobile", "Dossier dell'immobile", "Catasto, titolo, locazioni, superfici, impianti ed energia di una sede, con incongruenze e documenti mancanti, secondo lo scopo", "sede", domande, raccogli,
            ("patrimonio.sedi",), riservata=True)  # fmt: skip
