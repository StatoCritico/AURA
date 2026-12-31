"""Incongruenze fra le fonti e punti critici di un immobile (31/12/2026): regole esplicite, senza IA.

Ogni regola confronta ciò che dicono due schede di AURA, o una scheda e la data di oggi. Una fonte che chi chiede non vede non genera
segnalazioni: è già fra i mancanti. Gravità 1-3; il peso del capitolo per lo scopo del dossier (immobile.yaml) le mette in ordine."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from common.affitti.calcoli import scadenza_effettiva
from common.redazione.dati_sede import DatiSede
from common.redazione.progetto import gma, num, quanti
from common.redazione.schede_sede import NOMI_APE, Scheda, unita

ALTA, MEDIA, BASSA = 3, 2, 1
GRAVITA = {ALTA: "alta", MEDIA: "media", BASSA: "bassa"}


@dataclass(frozen=True)
class Rilievo:
    codice: str
    capitolo: str
    gravita: int
    testo: str
    confronto: str = ""  # le due fonti che non tornano; vuoto = non è un'incongruenza ma un punto da risolvere


class _Loc:
    """Una riga di locazione con gli attributi che servono a scadenza_effettiva."""

    def __init__(self, riga: Mapping[str, Any]):
        self.__dict__.update(riga)


def _scarto(a: float, b: float) -> float:
    return abs(a - b) / max(a, b) * 100 if max(a, b) else 0.0


def _titolo(d: DatiSede) -> list[Rilievo]:
    if not d.visibile("sede"):
        return []
    possesso, out = d.sede.get("possesso"), []
    corso = [x for x in d.passive if x["stato"] == "In corso"]
    if not possesso:
        out.append(Rilievo("sede_senza_titolo", "titolo", ALTA, "La sede non ha un titolo di possesso in AURA."))
    if possesso == "locazione" and d.visibile("passive") and not corso:
        out.append(Rilievo("locazione_senza_contratto", "titolo", ALTA, "La sede risulta in locazione, ma non c'è una locazione passiva in corso.", "Scheda della sede e locazioni passive"))
    if possesso in ("proprieta", "indisponibile") and any(not x["porzione"] for x in corso):
        out.append(Rilievo("proprieta_in_affitto", "titolo", ALTA, "La sede risulta di proprietà, ma c'è una locazione passiva in corso su tutta la sede.", "Scheda della sede e locazioni passive"))
    # solo il segno «intestata all'ente»: i nomi degli intestatari AURA non li conserva
    segni = {v["intestata_ente"] for v in d.titolarita.values() if v["intestata_ente"] is not None and not v["soppressa"]}
    if possesso in ("proprieta", "indisponibile") and False in segni:
        n = sum(v["intestata_ente"] is False and not v["soppressa"] for v in d.titolarita.values())
        out.append(Rilievo("intestatario_diverso", "titolo", ALTA, f"La sede risulta di proprietà, ma nelle visure {quanti(n, 'unità catastale non è intestata', 'unità catastali non sono intestate')} all'ente.", "Scheda della sede e visure"))
    if possesso in ("locazione", "comodato", "concessione") and True in segni:
        out.append(Rilievo("ente_intestatario", "titolo", MEDIA, f"La sede risulta in {possesso}, ma ci sono unità catastali intestate all'ente.", "Scheda della sede e visure"))
    if d.sede.get("dismessa") and any(x["aperto"] for x in d.contratti):
        out.append(Rilievo("dismessa_con_contratti", "contratti", MEDIA, "La sede è segnata come dismessa, ma ha contratti aperti.", "Scheda della sede e contratti"))
    return out


def _catasto(d: DatiSede, oggi: date, limite: int) -> list[Rilievo]:
    if not d.visibile("catasto"):
        return []
    if not d.catasto:
        return [Rilievo("senza_catasto", "catasto", ALTA, "Nessuna unità catastale è collegata alla sede.")]
    if not d.visibile("visure"):
        return []
    senza = [x for x in d.catasto if x["id"] not in d.titolarita]
    soppresse = [x for x in d.catasto if (d.titolarita.get(x["id"]) or {}).get("soppressa")]
    vecchie = [x for x in d.catasto if (g := (d.titolarita.get(x["id"]) or {}).get("data_visura")) and (oggi - g).days > limite]
    elenco = lambda righe: "; ".join(unita(x) for x in righe[:5]) + (f" e altre {len(righe) - 5}" if len(righe) > 5 else "")  # noqa: E731
    out = []
    if senza:
        out.append(Rilievo("senza_visura", "catasto", MEDIA, f"Unità catastali senza visura ({len(senza)}): {elenco(senza)}.", "Catasto in AURA e visure"))
    if soppresse:
        out.append(Rilievo("soppressa", "catasto", ALTA, f"Unità non più presenti nell'ultima visura ({len(soppresse)}): {elenco(soppresse)}.", "Catasto in AURA e visure"))
    if vecchie:
        out.append(Rilievo("visura_vecchia", "catasto", MEDIA, f"Visure con più di {limite} giorni ({len(vecchie)}): {elenco(vecchie)}."))
    return out


def _superfici(d: DatiSede, scarti: Mapping[str, float]) -> list[Rilievo]:
    if not d.visibile("sede"):
        return []
    v = d.superfici
    out = [Rilievo("superfici", "superfici", MEDIA, x, "Superfici della sede e dei suoi archivi") for x in d.controlli_superfici]
    interna, lorda = v.get("interna"), v.get("lorda")
    confronti = ((interna, v.get("padiglioni_interna"), "interna della sede", "interna dei padiglioni sommati", "misurate", MEDIA),
                 (lorda or interna, v.get("catastale"), "lorda della sede" if lorda else "interna della sede", "catastale", "catastale", MEDIA),
                 (interna, v.get("antincendio"), "interna della sede", "della struttura antincendio", "catastale", BASSA))  # fmt: skip
    for a, b, na, nb, limite, gravita in confronti:
        if a and b and (s := _scarto(a, b)) > scarti[limite]:
            out.append(Rilievo(f"scarto_{nb.split()[0]}", "superfici", gravita, f"La superficie {na} ({num(a)} m²) e quella {nb} ({num(b)} m²) differiscono del {num(s, 0)}%.",
                               f"Superficie {na} e superficie {nb}"))  # fmt: skip
    if (locata := v.get("locata_attiva")) and interna and locata > interna * 1.01:
        out.append(Rilievo("locata_oltre", "superfici", ALTA, f"La superficie data in locazione ({num(locata)} m²) supera quella interna della sede ({num(interna)} m²).", "Locazioni attive e superfici"))
    return out


def _locazioni(d: DatiSede, oggi: date, scopo: str) -> list[Rilievo]:
    out = []
    for righe, nome in ((d.attive, "attiva"), (d.passive, "passiva")):
        for x in righe:
            if x["stato"] != "In corso":
                continue
            chi = f"La locazione {nome}{' ' + x['riferimento'] if x['riferimento'] else ''}"
            fine = scadenza_effettiva(_Loc(x), oggi)
            if fine is None:
                out.append(Rilievo("locazione_senza_scadenza", "locazioni", MEDIA, f"{chi} è in corso ma non ha una scadenza."))
            elif fine < oggi:
                out.append(Rilievo("locazione_scaduta", "locazioni", ALTA, f"{chi} è in corso ma è scaduta il {gma(fine)}.", "Stato e scadenza della locazione"))
            if not x["registrazione"] and not x["data_registrazione"] and x["registro_modo"] != "Non dovuta":
                out.append(Rilievo("non_registrata", "locazioni", MEDIA, f"{chi} non ha gli estremi di registrazione."))
    if scopo == "vendita" and any(x["stato"] == "In corso" for x in d.attive):
        out.append(Rilievo("occupata", "locazioni", ALTA, "Una parte dell'immobile è data in locazione: si vende con i contratti in corso."))
    return out


def _antincendio(d: DatiSede, oggi: date) -> list[Rilievo]:
    out = []
    for x in d.attivita_pi:
        nome = f"Attività soggetta {x['codice']}"
        if x["prossimo_rinnovo"] and x["prossimo_rinnovo"] < oggi:
            out.append(Rilievo("rinnovo_scaduto", "antincendio", ALTA, f"{nome}: rinnovo scaduto il {gma(x['prossimo_rinnovo'])}."))
        elif x["stato"] == "attiva" and not (x["data_scia"] or x["data_rinnovo"]):
            out.append(Rilievo("senza_titolo_pi", "antincendio", ALTA, f"{nome}: nessuna SCIA o certificato in AURA."))
    for s in d.strutture_pi:
        if s["stato"] in ("Non allineata", "Parzialmente adeguata", "Lavori in corso", "Prossima all'allineamento"):
            out.append(Rilievo("non_adeguata", "antincendio", ALTA if s["stato"] == "Non allineata" else MEDIA, f"{s['denominazione']}: stato dell'adeguamento antincendio «{s['stato'].lower()}»."))
        if s["prossima_scadenza"] and s["prossima_scadenza"] < oggi:
            out.append(Rilievo("scadenza_pi", "antincendio", ALTA, f"{s['denominazione']}: scadenza antincendio passata il {gma(s['prossima_scadenza'])}."))
        if s["stato"] == "Adeguata" and d.attivita_pi and all(x["prossimo_rinnovo"] and x["prossimo_rinnovo"] < oggi for x in d.attivita_pi):
            out.append(Rilievo("adeguata_ma_scaduta", "antincendio", ALTA, f"{s['denominazione']} risulta adeguata, ma tutti i rinnovi delle attività soggette sono scaduti.",
                               "Adeguamento e attività soggette"))  # fmt: skip
    return out


def _energia(d: DatiSede, scopo: str) -> list[Rilievo]:
    if not d.visibile("ape"):
        return []
    grave = ALTA if scopo in ("vendita", "locazione") else BASSA
    if not d.ape:
        return [Rilievo("senza_ape", "energia", grave, "Nessun attestato di prestazione energetica in AURA.")]
    if not any(x["situazione"] in ("valido", "in_scadenza") for x in d.ape):
        return [Rilievo("ape_non_valido", "energia", grave, f"L'attestato di prestazione energetica è {NOMI_APE[d.ape[0]['situazione']]}.")]
    return []


def _impianti(d: DatiSede) -> list[Rilievo]:
    out = []
    for m in d.manutenzione.get("materie") or []:
        scadute = [x for x in m["righe"] if x["esito"] == "scaduta"]
        if scadute:
            primo = scadute[0]
            out.append(Rilievo(f"scaduto_{m['materia']}", "impianti", ALTA, f"{m['etichetta']}: {quanti(len(scadute), 'scadenza passata', 'scadenze passate')}, la più vecchia del {gma(date.fromisoformat(primo['scadenza']))} "
                               f"({primo['etichetta']})."))  # fmt: skip
        elif m["senza_data"]:
            out.append(Rilievo(f"senza_data_{m['materia']}", "impianti", BASSA, f"{m['etichetta']}: {quanti(m['senza_data'], 'riga', 'righe')} senza data di scadenza."))
    return out


def _contratti(d: DatiSede, oggi: date) -> list[Rilievo]:
    out = []
    oltre = [x for x in d.contratti if x["aperto"] and x["data_fine"] and x["data_fine"] < oggi]
    if oltre:
        out.append(Rilievo("contratti_oltre_fine", "contratti", MEDIA, f"Contratti aperti con la data di fine passata: {', '.join(x['codice'] or x['titolo'] for x in oltre[:8])}.", "Fase e data di fine del contratto"))
    return out


def rilievi(d: DatiSede, scopo: str, oggi: date, configurazione: Mapping[str, Any]) -> list[Rilievo]:
    """I rilievi, dal più importante: gravità per peso del capitolo; a parità, nell'ordine dei capitoli."""
    limiti, capitoli = configurazione["limiti_eta"], configurazione["scopi"][scopo]["capitoli"]
    tutti = [*_titolo(d), *_catasto(d, oggi, limiti["visura"]), *_superfici(d, configurazione["scarti"]), *_locazioni(d, oggi, scopo), *_antincendio(d, oggi),
             *_energia(d, scopo), *_impianti(d), *_contratti(d, oggi)]  # fmt: skip
    if d.visibile("sede") and (d.sede.get("latitudine") is None or d.sede.get("longitudine") is None):
        tutti.append(Rilievo("senza_posizione", "posizione", BASSA, "La sede non ha coordinate."))
    pesi, posti = {k: p for k, p in capitoli}, {k: i for i, (k, _) in enumerate(capitoli)}
    return sorted(tutti, key=lambda x: (-x.gravita * pesi.get(x.capitolo, 1), -x.gravita, posti.get(x.capitolo, 99)))


def eta(schede: list[Scheda], oggi: date, limiti: Mapping[str, int]) -> list[list[Any]]:
    """Righe [documento, data, giorni, esito]: prima quelli senza data e i più vecchi."""
    righe = []
    for s in schede:
        for nome, quando in s.date:
            chiave = "visura" if nome.startswith("Visura") else "titolo_antincendio" if nome.startswith("Titolo antincendio") else "diagnosi" if nome.startswith("Diagnosi") else "altro"
            if nome == "APE":  # ha una scadenza sua: la controlla _energia
                giorni = None if quando is None else (oggi - quando).days
                righe.append([nome, quando, giorni, "senza data" if quando is None else "vedi scadenza"])
            else:
                giorni = None if quando is None else (oggi - quando).days
                righe.append([nome, quando, giorni, "senza data" if giorni is None else f"vecchio: oltre {limiti[chiave]} giorni" if giorni > limiti[chiave] else "recente"])
    return sorted(righe, key=lambda r: -(r[2] if r[2] is not None else 10**6))
