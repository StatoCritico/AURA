"""Le informazioni di una sede messe in frasi, tabelle e fonti (31/12/2026): le usano DOCFAP, DIP e dossier dell'immobile.

Ogni funzione prende [DatiSede] e dà una [Scheda]: una frase già pronta, i fatti per il modello, le tabelle, le fonti e le date dei dati."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from common.patrimonio.superfici import VOCI
from common.redazione.base import Fonte
from common.redazione.dati_sede import NON_VISIBILE, DatiSede, giorno
from common.redazione.progetto import eur, gma, num, quanti
from common.relazioni import Tabella

NOMI_APE = {"valido": "valido", "in_scadenza": "in scadenza", "scaduto": "scaduto", "da_aggiornare": "da aggiornare", "senza_data": "senza data di scadenza",
            "redazione": "in redazione"}  # fmt: skip
TITOLI = {"proprieta": "proprietà", "indisponibile": "proprietà, patrimonio indisponibile", "locazione": "locazione", "comodato": "comodato", "concessione": "concessione"}


@dataclass
class Scheda:
    chiave: str
    titolo: str
    testo: str
    dati: dict[str, Any] = field(default_factory=dict)
    tabelle: list[Tabella] = field(default_factory=list)
    fonti: list[Fonte] = field(default_factory=list)
    date: list[tuple[str, date | None]] = field(default_factory=list)  # (documento, data) per l'età dei dati
    vuota: bool = False


def _assente(d: DatiSede, chiave: str, titolo: str, fonti: tuple[str, ...], niente: str) -> Scheda:
    """Nessun dato: perché manca o perché chi chiede non lo vede."""
    nascoste = [d.nascoste[k] for k in fonti if k in d.nascoste]
    testo = f"{', '.join(nascoste)}: {NON_VISIBILE}." if nascoste else niente
    return Scheda(chiave, titolo, f"Da verificare: {testo[0].lower() if not nascoste else testo[0]}{testo[1:]}", vuota=True)


def _con_nascoste(d: DatiSede, testo: str, fonti: tuple[str, ...]) -> str:
    nascoste = [d.nascoste[k] for k in fonti if k in d.nascoste]
    return f"{testo} Da verificare: {', '.join(nascoste)}, {NON_VISIBILE}." if nascoste else testo


def identita(d: DatiSede) -> Scheda:
    s = d.sede
    parti = [f"La sede è {d.nome}" + (f", in {d.indirizzo}" if d.indirizzo else "") + "."]
    if s.get("destinazione"):
        parti.append(f"Destinazione d'uso: {s['destinazione']}.")
    if d.padiglioni:
        parti.append(f"È composta da {len(d.padiglioni)} padiglioni." if len(d.padiglioni) > 1 else "Ha un padiglione censito.")
    if s.get("posti_letto"):
        parti.append(f"Posti letto: {s['posti_letto']}.")
    if s.get("in_costruzione"):
        parti.append("La sede è segnata in costruzione" + (f", con fine lavori prevista il {gma(s['fine_lavori_prevista'])}." if s.get("fine_lavori_prevista") else "."))
    if s.get("dismessa"):
        parti.append("La sede è segnata come dismessa.")
    return Scheda("sede", "La sede", _con_nascoste(d, " ".join(parti), ("sede", "padiglioni")), {"sede": d.nome, "indirizzo": d.indirizzo or None, "destinazione": s.get("destinazione"),
                  "posti_letto": s.get("posti_letto"), "padiglioni": [p["nome"] or p["codice"] for p in d.padiglioni]}, fonti=[d.fonte()],
                  date=[("Scheda della sede", giorno(s.get("modificato_il")))] if s.get("modificato_il") else [])  # fmt: skip


def titolo_possesso(d: DatiSede) -> Scheda:
    if not d.visibile("sede"):
        return _assente(d, "titolo", "Titolo di possesso", ("sede",), "")
    s = d.sede
    if not s.get("possesso"):
        return Scheda("titolo", "Titolo di possesso", "Da verificare: nella scheda della sede manca il titolo di possesso.", fonti=[d.fonte()], vuota=True)
    testo = f"Titolo di possesso indicato in AURA: {TITOLI.get(s['possesso'], s['possesso'])}"
    if s.get("possesso_dettaglio"):
        testo += f" ({s['possesso_dettaglio']})"
    if s.get("data_affidamento") or s.get("anno_affidamento"):
        testo += f", dal {gma(s['data_affidamento']) if s.get('data_affidamento') else s['anno_affidamento']}"
    return Scheda("titolo", "Titolo di possesso", testo + ". L'atto di provenienza va allegato e controllato.",
                  {"titolo": TITOLI.get(s["possesso"], s["possesso"]), "dettaglio": s.get("possesso_dettaglio")}, fonti=[d.fonte()])  # fmt: skip


def unita(x: dict[str, Any]) -> str:
    """«foglio 12, particella 345, subalterno 2» (con la sezione, se c'è)."""
    return ", ".join(p for p in (f"sezione {x['sezione']}" if x["sezione"] else "", f"foglio {x['foglio']}", f"particella {x['particella']}",
                                 f"subalterno {x['subalterno']}" if x["subalterno"] else "") if p)  # fmt: skip


def catasto(d: DatiSede) -> Scheda:
    if not d.catasto:
        return _assente(d, "catasto", "Catasto e visure", ("catasto",), "nessuna unità catastale collegata alla sede.")
    righe, date_ = [], []
    for x in d.catasto:
        v = d.titolarita.get(x["id"]) or {}
        terreno = x["tipo_catasto"] == "T"
        righe.append([unita(x), "Terreni" if terreno else "Fabbricati", x["categoria"] or "", x["superficie_terreno_mq"] if terreno else x["superficie_catastale_mq"],
                      x["rendita_euro"], v.get("titolarita") or "", gma(v["data_visura"]) if v.get("data_visura") else "nessuna visura"])  # fmt: skip
        if v.get("data_visura"):
            date_.append((f"Visura: {unita(x)}", v["data_visura"]))
    terreni = sum(x["tipo_catasto"] == "T" for x in d.catasto)
    n = len(d.catasto)
    testo = f"Alla sede sono collegate {n} unità catastali ({n - terreni} ai Fabbricati, {terreni} ai Terreni)." if n > 1 else f"Alla sede è collegata un'unità catastale: {unita(d.catasto[0])}."
    return Scheda("catasto", "Catasto e visure", _con_nascoste(d, testo, ("visure",)), {"unita_catastali": [unita(x) for x in d.catasto][:20], "numero_unita": n},
                  [Tabella("Unità catastali", ["Unità", "Catasto", "Categoria", "Superficie m²", "Rendita €", "Titolarità", "Visura del"], righe)],
                  [d.fonte("patrimonio.catasto", "Catasto in AURA")] + ([d.fonte("patrimonio.visure", "Visure allineate")] if date_ else []), date_)  # fmt: skip


def superfici(d: DatiSede) -> Scheda:
    if not d.superfici:
        return _assente(d, "superfici", "Superfici", ("sede",), "nessuna superficie compilata.")
    righe = [[v.nome, Decimal(str(d.superfici[v.chiave])), v.misura, v.fonte] for v in VOCI if v.chiave in d.superfici]
    principale = next(((n, d.superfici[k]) for k, n in (("interna", "interna"), ("lorda", "lorda")) if d.superfici.get(k)), None)
    testo = f"Superficie {principale[0]}: {num(principale[1])} m²." if principale else "Da verificare: mancano la superficie interna e quella lorda."
    return Scheda("superfici", "Superfici", testo, {"superfici_m2": {v.nome: num(d.superfici[v.chiave]) for v in VOCI if v.chiave in d.superfici}},
                  [Tabella("Superfici, ciascuna con la sua definizione", ["Superficie", "m²", "Che cosa misura", "Da dove viene"], righe)],
                  [d.fonte("patrimonio.sedi", "Superfici della sede")])  # fmt: skip


def antincendio(d: DatiSede) -> Scheda:
    chiavi = ("adeguamento", "attivita_pi")
    if not (d.strutture_pi or d.attivita_pi):
        return _assente(d, "antincendio", "Prevenzione incendi", chiavi, "nessuna attività soggetta né struttura di adeguamento in AURA.")
    parti, tabelle, fonti, date_ = [], [], [], []
    for x in d.strutture_pi:
        parti.append(f"{x['denominazione']}: stato dell'adeguamento «{x['stato'].lower()}»" + (f", superficie adeguata {num(x['percentuale'])}%" if x["percentuale"] is not None else "") + ".")
    if d.strutture_pi:
        fonti.append(d.fonte("prevenzione_incendi.adeguamento", "Adeguamento antincendio"))
        aperti = [x for x in d.interventi_pi if x["stato"] != "Completato"]
        if aperti:
            tabelle.append(Tabella("Interventi di adeguamento da completare", ["Intervento", "Categoria", "Step", "Importo stimato €", "Stato", "Fine prevista"],
                                   [[x["descrizione"], x["categoria"] or "", x["step"] or "completo", x["importo"], x["stato"], x["data_prevista"]] for x in aperti]))  # fmt: skip
    if d.attivita_pi:
        parti.append(f"Attività soggette ai controlli (D.P.R. 151/2011): {len(d.attivita_pi)}.")
        fonti.append(d.fonte("prevenzione_incendi.sedi", "Attività soggette della sede"))
        tabelle.append(Tabella("Attività soggette", ["Codice", "Attività", "Titolo", "Data", "Prossimo rinnovo"],
                               [[x["codice"], x["descrizione"] or (x["attivita"] or "")[:120], x["tipo_permesso"] or "", x["data_rinnovo"] or x["data_scia"], x["prossimo_rinnovo"]]
                                for x in d.attivita_pi]))  # fmt: skip
        date_ = [(f"Titolo antincendio {x['codice']}", x["data_rinnovo"] or x["data_scia"]) for x in d.attivita_pi]
    return Scheda("antincendio", "Prevenzione incendi", _con_nascoste(d, " ".join(parti), chiavi), {
        "strutture": [{"nome": x["denominazione"], "stato": x["stato"], "tipologia": x["tipologia"], "prossima_scadenza": x["prossima_scadenza"]} for x in d.strutture_pi],
        "attivita_soggette": [f"{x['codice']} {x['descrizione'] or ''}".strip() for x in d.attivita_pi]}, tabelle, fonti, date_)  # fmt: skip


def energia(d: DatiSede) -> Scheda:
    chiavi = ("ape", "diagnosi", "interventi_energia")
    if not (d.ape or d.diagnosi or d.interventi_energia):
        return _assente(d, "energia", "Energia", chiavi, "nessun APE, diagnosi o intervento energetico in AURA.")
    parti, tabelle, fonti, date_ = [], [], [], []
    if d.ape:
        x = d.ape[0]
        parti.append(f"Attestato di prestazione energetica più recente: classe {x['classe_energetica'] or 'non indicata'}, {NOMI_APE[x['situazione']]}"
                     + (f", scadenza {gma(x['data_scadenza'])}" if x["data_scadenza"] else "") + ".")  # fmt: skip
        tabelle.append(Tabella("Attestati di prestazione energetica", ["Descrizione", "Classe", "EPgl,nren kWh/m² anno", "Redatto il", "Scadenza", "Situazione"],
                               [[a["descrizione"] or "", a["classe_energetica"] or "", a["epgl"], a["data_redazione"], a["data_scadenza"], NOMI_APE[a["situazione"]]] for a in d.ape]))  # fmt: skip
        fonti.append(d.fonte("energia.ape", "APE"))
        date_ += [("APE", a["data_redazione"]) for a in d.ape[:3]]
    if d.diagnosi:
        x = d.diagnosi[-1]
        consumi = [f"{num(x[k], 0)} kWh/anno {n}" for k, n in (("consumo_termico_kwh", "termici"), ("consumo_elettrico_kwh", "elettrici")) if x[k] is not None]
        quando = x["data_revisione"] or x["data_redazione"]
        parti.append("Diagnosi energetica vigente" + (f" del {gma(quando)}" if quando else "") + (f": consumi di {' e '.join(consumi)}" if consumi else "") + ".")
        fonti.append(d.fonte("energia.diagnosi", "Diagnosi energetica"))
        date_.append(("Diagnosi energetica", quando))
    if d.interventi_energia:
        tabelle.append(Tabella("Interventi di efficienza energetica", ["Intervento", "Anno", "Stato", "Costo €"],
                               [[x["intervento"], str(x["anno"] or ""), x["stato"], x["costo"]] for x in d.interventi_energia]))  # fmt: skip
        fonti.append(d.fonte("energia.interventi", "Interventi di efficienza energetica"))
    return Scheda("energia", "Energia", _con_nascoste(d, " ".join(parti) or "Interventi di efficienza energetica nella tabella.", chiavi),
                  {"riepilogo": parti, "interventi": [f"{x['intervento']} ({x['stato'].lower()})" for x in d.interventi_energia]}, tabelle, fonti, date_)  # fmt: skip


def impianti(d: DatiSede) -> Scheda:
    m = d.manutenzione
    if not m.get("materie"):
        return _assente(d, "impianti", "Impianti e autorizzazioni", ("manutenzione",), "nessun impianto o autorizzazione nei registri di Manutenzione.")
    righe = [[x["etichetta"], x["testo"], x["prossima"] and date.fromisoformat(x["prossima"])] for x in m["materie"]]
    da_vedere = [[x["etichetta"], r["etichetta"], {"scaduta": "scaduta", "in_scadenza": "in scadenza", "senza_data": "senza data", "ok": "incompleta"}[r["esito"]],
                  date.fromisoformat(r["scadenza"]) if r["scadenza"] else None] for x in m["materie"] for r in x["righe"]]  # fmt: skip
    tabelle = [Tabella("Registri degli impianti", ["Materia", "Situazione", "Scadenza più vicina"], righe)]
    if da_vedere:
        tabelle.append(Tabella("Righe da sistemare", ["Materia", "Impianto o autorizzazione", "Esito", "Scadenza"], da_vedere[:30]))
    return Scheda("impianti", "Impianti e autorizzazioni", _con_nascoste(d, f"Registri degli impianti e delle autorizzazioni della sede: {m['testo']}.", ("manutenzione",)),
                  {"situazione": m["testo"], "materie": {x["etichetta"]: x["testo"] for x in m["materie"]}}, tabelle, [d.fonte("manutenzione", "Registri di Manutenzione")])  # fmt: skip


def contratti(d: DatiSede) -> Scheda:
    if not d.contratti:
        return _assente(d, "contratti", "Contratti", ("contratti",), "nessun contratto recente collegato alla sede.")
    aperti = [x for x in d.contratti if x["aperto"]]
    return Scheda("contratti", "Contratti", f"Contratti collegati alla sede: {quanti(len(aperti), 'aperto', 'aperti')} e {quanti(len(d.contratti) - len(aperti), 'chiuso', 'chiusi')} negli ultimi anni.",
                  {"contratti_aperti": [{"codice": x["codice"], "oggetto": x["titolo"], "fase": x["stato"], "fine": x["data_fine"]} for x in aperti][:12]},
                  [Tabella("Contratti della sede", ["Codice", "Oggetto", "Operatore", "Fase", "Importo €", "Inizio", "Fine"],
                           [[x["codice"] or "", x["titolo"], x["operatore"] or "", x["stato"], x["importo"], x["data_inizio"], x["data_fine"]] for x in d.contratti[:30]])],
                  [Fonte(f"Contratto {x['codice'] or x['id']}", "contratti.contratti", x["id"]) for x in d.contratti[:10]])  # fmt: skip


def bim(d: DatiSede) -> Scheda:
    if not d.bim:
        return _assente(d, "bim", "Modelli informativi", ("bim",), "nessun modello BIM della sede.")
    return Scheda("bim", "Modelli informativi", f"Modelli BIM della sede: {len(d.bim)}.", {"modelli": [f"{x['titolo']} ({x['disciplina']})" for x in d.bim][:15]},
                  [Tabella("Modelli BIM", ["Modello", "Disciplina", "Fase", "Aggiornato il"], [[x["titolo"], x["disciplina"], x["fase"].replace("_", " "), giorno(x["aggiornato_il"])] for x in d.bim])],
                  [d.fonte("bim.modelli", "Modelli BIM")], [(f"Modello BIM: {x['titolo']}", giorno(x["aggiornato_il"])) for x in d.bim[:3]])  # fmt: skip


def locazioni(d: DatiSede) -> Scheda:
    """I nomi delle controparti solo nella tabella: non passano al modello."""
    if not (d.attive or d.passive):
        return _assente(d, "locazioni", "Locazioni", ("attive", "passive"), "nessuna locazione collegata alla sede.")
    tabelle, fonti, parti = [], [], []
    for righe, nome, chi, voce in ((d.attive, "attive", "Conduttore", "affitti.attive"), (d.passive, "passive", "Locatore", "affitti.passive")):
        if righe:
            corso = [x for x in righe if x["stato"] == "In corso"]
            parti.append(f"Locazioni {nome}: {len(corso)} in corso" + (f", per un canone di {eur(sum(x['canone_annuo'] or 0 for x in corso))} all'anno." if corso else "."))
            tabelle.append(Tabella(f"Locazioni {nome}", ["Riferimento", chi, "Porzione", "Uso", "m²", "Canone annuo €", "Decorrenza", "Scadenza", "Stato"],
                                   [[x["riferimento"] or "", x["controparte"], x["porzione"] or "tutta la sede", x["uso"] or "", x["superficie_mq"], x["canone_annuo"], x["data_decorrenza"],
                                     x["data_scadenza"], x["stato"]] for x in righe]))  # fmt: skip
            fonti.append(d.fonte(voce, f"Locazioni {nome}"))
    if not d.attive and d.visibile("attive"):
        parti.append("Nessuna parte risulta data in locazione.")
    return Scheda("locazioni", "Locazioni", _con_nascoste(d, " ".join(parti), ("attive", "passive")), {"riepilogo": parti}, tabelle, fonti)


def posizione(d: DatiSede) -> Scheda:
    s = d.sede
    if s.get("latitudine") is None or s.get("longitudine") is None:
        return _assente(d, "posizione", "Posizione", ("sede",), "la sede non ha coordinate.")
    return Scheda("posizione", "Posizione", f"{d.indirizzo or 'Indirizzo non indicato'}. Coordinate: latitudine {str(s['latitudine']).replace('.', ',')}, "
                  f"longitudine {str(s['longitudine']).replace('.', ',')}. La mappa è in Patrimonio → Mappa.", {"indirizzo": d.indirizzo}, fonti=[d.fonte("patrimonio.mappa", "Mappa")])  # fmt: skip


SCHEDE: dict[str, Callable[[DatiSede], Scheda]] = {
    "sede": identita, "titolo": titolo_possesso, "catasto": catasto, "superfici": superfici, "locazioni": locazioni, "antincendio": antincendio, "impianti": impianti,
    "energia": energia, "contratti": contratti, "bim": bim, "posizione": posizione,
}  # fmt: skip
