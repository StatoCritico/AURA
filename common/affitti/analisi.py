"""Affitti – letture sul database: quadro, scadenze, morosità, aggiornamenti ISTAT, rendimento degli immobili, aste, indagini.

Ogni funzione restituisce righe semplici (dict). `scheda` dice a quale scheda di Affitti appartiene la riga: l'API toglie quelle
delle schede che l'utente non può vedere.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from common.affitti import calcoli as C
from common.affitti import modelli as M
from common.dati_ente import scrittura
from common.dati_ente.modelli import Comune, Sede
from common.patrimonio.in_costruzione import Esclusioni, esclusioni

VERSI = {"attive": (M.LocazioneAttiva, M.Incasso), "passive": (M.LocazionePassiva, M.Pagamento)}
NOMI_VERSO = {"attive": "Locazione attiva", "passive": "Locazione passiva"}
DI_PROPRIETA = ("proprieta", "indisponibile")
STIMA_ANNI = 3
SOTTO_MERCATO = Decimal("0.90")  # canone attivo sotto il 90% del canone di mercato
SFORAMENTO = Decimal("1")


@dataclass
class Dati:
    """Tutte le tabelle di Affitti lette una volta per richiesta: sono poche centinaia di righe."""

    oggi: date
    sedi: dict[int, Any] = field(default_factory=dict)
    comuni: dict[int, str] = field(default_factory=dict)
    contratti: dict[str, list] = field(default_factory=dict)
    rate: dict[str, dict[int, list]] = field(default_factory=dict)
    condomini: dict[int, Any] = field(default_factory=dict)
    spese: list = field(default_factory=list)
    stime: list = field(default_factory=list)
    costi: list = field(default_factory=list)
    aste: list = field(default_factory=list)
    offerte: list = field(default_factory=list)
    aggiornamenti: list = field(default_factory=list)
    indici: dict[tuple[int, int], Decimal] = field(default_factory=dict)
    tassi: dict[int, Decimal] = field(default_factory=dict)
    in_costruzione: Esclusioni = field(default_factory=Esclusioni)  # sedi fuori dai dati per la trasparenza

    def sede(self, id_: int | None) -> str:
        s = self.sedi.get(id_)
        return f"{s.codice} – {s.denominazione}" if s is not None else ""

    def attivi(self, verso: str) -> list:
        return [c for c in self.contratti[verso] if c.stato in M.ATTIVI]

    def stime_recenti(self, sede_id: int | None) -> list:
        """Le stime degli ultimi anni in vigore: l'ultima della sede intera, se è la più recente, altrimenti una per porzione."""
        limite = C.piu_mesi(self.oggi, -12 * STIMA_ANNI)
        righe = sorted((s for s in self.stime if s.sede_id == sede_id and s.data >= limite), key=lambda s: (s.data, s.id), reverse=True)
        per: dict[str, Any] = {}
        for s in righe:
            per.setdefault((s.porzione or "").strip().lower(), s)
        intera = per.pop("", None)
        return [intera] if intera is not None else list(per.values())


async def leggi(s, oggi: date | None = None) -> Dati:
    async def tutte(modello):
        return list((await s.scalars(select(modello).where(modello.valido_al.is_(None)).order_by(modello.id))).all())

    d = Dati(oggi or date.today())
    d.sedi = {x.id: x for x in (await s.scalars((await scrittura.seleziona(s, Sede)).where(Sede.valido_al.is_(None)))).all()}
    d.in_costruzione = await esclusioni(s)
    d.comuni = {i: n for i, n in (await s.execute(select(Comune.id, Comune.denominazione))).all()}
    for verso, (contratto, rata) in VERSI.items():
        d.contratti[verso] = await tutte(contratto)
        per: dict[int, list] = defaultdict(list)
        for r in await tutte(rata):
            per[r.contratto_id].append(r)
        d.rate[verso] = per
    d.condomini = {x.id: x for x in await tutte(M.Condominio)}
    d.spese, d.stime, d.costi = await tutte(M.SpesaCondominiale), await tutte(M.Stima), await tutte(M.Costo)
    d.aste, d.offerte = await tutte(M.Asta), await tutte(M.Offerta)
    d.aggiornamenti = await tutte(M.Aggiornamento)
    d.indici = {(x.anno, x.mese): x.variazione for x in await tutte(M.IndiceFoi)}
    d.tassi = {x.anno: x.tasso for x in await tutte(M.TassoLegale)}
    return d


def etichetta(verso: str, c) -> str:
    return M.TABELLE[f"affitti_{verso}"].etichetta(c)


# --------------------------------------------------------------------------- scadenze

def scadenze(d: Dati, entro: int = 365) -> list[dict[str, Any]]:
    """Scadenze passate ancora aperte e future entro [entro] giorni, dalla più vicina."""
    fino = d.oggi + timedelta(days=entro)
    uscita: list[dict[str, Any]] = []

    def metti(quando: date | None, scheda: str, tipo: str, soggetto: str, sede_id, dettaglio: str, tabella: str, id_: int, passate=False):
        if quando is not None and quando <= fino and (passate or quando >= d.oggi):
            uscita.append({"data": quando, "giorni": (quando - d.oggi).days, "tipo": tipo, "soggetto": soggetto, "sede": d.sede(sede_id),
                           "dettaglio": dettaglio, "scheda": scheda, "tabella": tabella, "id": id_})  # fmt: skip

    for verso in VERSI:
        tab = f"affitti_{verso}"
        for c in d.attivi(verso):
            chi = etichetta(verso, c)
            tacito = c.rinnovo == M.TACITO and not c.data_disdetta
            metti(C.scadenza_effettiva(c, d.oggi), verso, "Fine del contratto", chi, c.sede_id,
                  "Si rinnova da solo" if tacito else "Decidere rinnovo, nuova procedura o rilascio", tab, c.id, passate=True)
            metti(C.termine_disdetta(c, d.oggi), verso, "Termine per la disdetta", chi, c.sede_id, "Oltre questa data il contratto si rinnova", tab, c.id)
            r = C.ricorrenza(c.data_decorrenza, d.oggi)
            prossima = C.piu_mesi(c.data_decorrenza, 12 * (r.year - c.data_decorrenza.year + 1))
            fine = C.scadenza_effettiva(c, d.oggi)
            for quando in (r, prossima):
                if quando <= c.data_decorrenza or fine is not None and quando > fine:
                    continue
                if c.istat_percentuale and not (c.ultimo_aggiornamento and c.ultimo_aggiornamento >= quando):
                    metti(quando, verso, "Aggiornamento ISTAT", chi, c.sede_id, f"Quota {float(c.istat_percentuale):g}% della variazione FOI".replace(".", ","), tab, c.id, passate=True)
                pagata = any(x.voce == "Imposta di registro" and x.data_pagamento and x.data_pagamento >= quando - timedelta(days=60)
                             for x in d.rate[verso][c.id])  # fmt: skip
                if c.registro_modo == "Annuale" and not pagata:
                    metti(quando + timedelta(days=30), verso, "Imposta di registro", chi, c.sede_id, "Annualità: entro 30 giorni dalla ricorrenza", tab, c.id)
            metti(c.deposito_scadenza, verso, "Scadenza della garanzia", chi, c.sede_id, c.deposito_forma or "", tab, c.id, passate=True)
            if verso == "passive":
                for x in d.rate[verso][c.id]:
                    if C.residuo(x) > 0:
                        metti(x.scadenza, verso, "Rata da pagare", chi, c.sede_id, f"{x.voce}: {_eur(C.residuo(x))}", "affitti_pagamenti", x.id, passate=True)
    for x in d.spese:
        k = d.condomini.get(x.condominio_id)
        if k is not None and C.residuo(x) > 0:
            metti(x.scadenza, "condomini", "Spesa condominiale", k.denominazione, k.sede_id, f"{x.descrizione or x.fase} {x.esercizio}: {_eur(C.residuo(x))}",
                  "affitti_spese", x.id, passate=True)  # fmt: skip
    for a in d.aste:
        chi = M.TABELLE["affitti_aste"].etichetta(a)
        if a.stato == "Pubblicata":
            metti(a.termine_offerte, "aste", "Termine per le offerte", chi, a.sede_id, "", "affitti_aste", a.id)
            metti(a.seduta, "aste", "Seduta pubblica", chi, a.sede_id, "Poi registrare l'esito", "affitti_aste", a.id, passate=True)
        if a.stato == "Aggiudicata" and a.data_stipula is None:
            metti(a.stipula_entro, "aste", "Stipula del contratto", chi, a.sede_id, a.aggiudicatario or "", "affitti_aste", a.id, passate=True)
        if a.stato not in ("Annullata", "Stipulata", "Deserta") and a.prelazione not in ("Nessuna", "Rinunciata", "Esercitata"):
            metti(a.prelazione_scadenza, "aste", "Termine per la prelazione", chi, a.sede_id, a.prelazione, "affitti_aste", a.id, passate=True)
    return sorted(uscita, key=lambda x: (x["data"], x["tipo"], x["soggetto"]))


def _eur(v) -> str:
    return f"{v:,.2f} €".replace(",", "§").replace(".", ",").replace("§", ".")


# --------------------------------------------------------------------------- morosità, ISTAT

def morosita(d: Dati, verso: str = "attive") -> list[dict[str, Any]]:
    """Per contratto, anche cessato: rate scadute non pagate, età della più vecchia, interessi legali maturati."""
    uscita = []
    for c in d.contratti[verso]:
        aperte = [r for r in d.rate[verso].get(c.id, []) if r.scadenza < d.oggi and C.residuo(r) > 0]
        if not aperte:
            continue
        interessi, mancano = Decimal(0), set()
        for r in aperte:
            i, m = C.interessi(C.residuo(r), r.scadenza, d.oggi, d.tassi)
            interessi += i
            mancano |= set(m)
        prima = min(aperte, key=lambda r: r.scadenza)
        prescrive = min(C.piu_mesi(max(r.scadenza, r.sollecito or r.scadenza), 12 * C.PRESCRIZIONE_ANNI) for r in aperte)
        uscita.append({
            "id": c.id, "contratto": etichetta(verso, c), "sede": d.sede(c.sede_id), "rate": len(aperte), "dovuto": sum(C.residuo(r) for r in aperte),
            "dal": prima.scadenza, "giorni": (d.oggi - prima.scadenza).days, "interessi": interessi,
            "sollecito": max((r.sollecito for r in aperte if r.sollecito), default=None), "prescrizione": prescrive,
            "note": f"Manca il tasso legale {', '.join(map(str, sorted(mancano)))}" if mancano else "",
        })  # fmt: skip
    return sorted(uscita, key=lambda x: -x["dovuto"])


def aggiornamenti(d: Dati, verso: str) -> list[dict[str, Any]]:
    uscita = []
    for c in d.attivi(verso):
        if (p := C.istat(c, d.indici, d.oggi)) is not None:
            uscita.append({"id": c.id, "contratto": etichetta(verso, c), "sede": d.sede(c.sede_id), **p, "avvisi": "; ".join(p["avvisi"])})
    return sorted(uscita, key=lambda x: (x["ricorrenza"], x["id"]))


def da_recuperare(d: Dati) -> list[dict[str, Any]]:
    """Quote delle spese condominiali a carico dei conduttori, non ancora rimborsate."""
    contratti = {c.id: c for c in d.contratti["attive"]}
    uscita = []
    for x in d.spese:
        if not x.quota_conduttore or x.locazione_id not in contratti:
            continue
        quota = C.euro(x.importo * x.quota_conduttore / 100)
        resta = quota - C.euro(x.rimborsato)
        if resta <= 0:
            continue
        k, c = d.condomini.get(x.condominio_id), contratti[x.locazione_id]
        limite = C.piu_mesi(x.richiesta, 2) if x.richiesta else None
        uscita.append({"id": x.id, "condominio": k.denominazione if k else "", "conduttore": c.controparte, "esercizio": x.esercizio,
                       "descrizione": x.descrizione or x.fase, "importo": x.importo, "quota": quota, "resta": resta, "richiesta": x.richiesta,
                       "limite": limite, "stato": "da chiedere" if limite is None else "scaduto" if limite < d.oggi else "in attesa"})  # fmt: skip
    return sorted(uscita, key=lambda x: (x["stato"] != "da chiedere", x["esercizio"], x["id"]))


# --------------------------------------------------------------------------- immobili da reddito

def immobili(d: Dati, anno: int | None = None) -> list[dict[str, Any]]:
    """Sedi segnate «Immobile da reddito» o con una locazione attiva: canone, valore, costi dell'[anno], rendimento."""
    anno = anno or d.oggi.year
    per: dict[int, list] = defaultdict(list)
    for c in d.attivi("attive"):
        per[c.sede_id].append(c)
    uscita = []
    for s in d.sedi.values():
        contratti = per.get(s.id, [])
        if not contratti and not getattr(s, "da_reddito", None):
            continue
        stime = d.stime_recenti(s.id)
        valore = sum((x.valore for x in stime if x.valore), Decimal(0)) or None
        mercato = sum((x.canone for x in stime if x.canone), Decimal(0)) or None
        canone = sum((c.canone_annuo or Decimal(0) for c in contratti), Decimal(0))
        # un comodato è gratuito per titolo: non è un canone sotto il mercato, il confronto vale solo per chi paga
        comodati = sum(c.tipo == M.COMODATO for c in contratti)
        solo_comodato = bool(contratti) and comodati == len(contratti)
        costi = sum((x.importo for x in d.costi if x.sede_id == s.id and x.anno == anno), Decimal(0)) + sum(
            (x.importo - (x.rimborsato or 0) for x in d.spese if x.esercizio == anno and (k := d.condomini.get(x.condominio_id)) and k.sede_id == s.id),
            Decimal(0))  # fmt: skip
        uscita.append({
            "id": s.id, "sede": d.sede(s.id), "comune": d.comuni.get(s.comune_id, ""), "contratti": len(contratti),
            "stato": "in comodato" if solo_comodato else "locato" if contratti else "sfitto", "canone": canone, "mercato": mercato,
            "scostamento": round(float((canone / mercato - 1) * 100), 1) if mercato and contratti and not comodati else None,
            "nota": "Comodato: canone nullo per titolo, fuori dal confronto con il mercato" if solo_comodato else
                    f"{comodati} contratti su {len(contratti)} in comodato: niente confronto con il mercato, che vale per tutto l'immobile" if comodati else "", "valore": valore, "costi": costi,
            "lordo": round(float(canone / valore * 100), 2) if valore else None,
            "netto": round(float((canone - costi) / valore * 100), 2) if valore else None,
        })  # fmt: skip
    return sorted(uscita, key=lambda x: x["sede"])


# --------------------------------------------------------------------------- aste

def aste(d: Dati) -> list[dict[str, Any]]:
    """Ogni asta aperta con ciò che manca prima dell'avviso, le offerte e la migliore ammessa."""
    uscita = []
    for a in d.aste:
        if a.stato in ("Annullata", "Stipulata"):
            continue
        s = d.sedi.get(a.sede_id)
        manca = C.mancanze_asta(a, s is not None and s.tipo == "terreno", bool(d.stime_recenti(a.sede_id)))
        offerte = [o for o in d.offerte if o.asta_id == a.id]
        ammesse = sorted((o for o in offerte if o.ammessa and o.importo), key=lambda o: -o.importo)
        note = []
        if a.pubblicazione and a.termine_offerte and (a.termine_offerte - a.pubblicazione).days < C.AVVISO_ASTA_GIORNI:
            note.append(f"Meno di {C.AVVISO_ASTA_GIORNI} giorni fra avviso e termine")
        if ammesse and a.base and ammesse[0].importo < a.base:
            note.append("Migliore offerta sotto la base")
        if len(ammesse) > 1 and ammesse[0].importo == ammesse[1].importo:
            note.append("Offerte uguali: gara fra i pari offerenti")
        if a.aggiudicazione and a.base and a.aggiudicazione < a.base:
            note.append("Aggiudicata sotto la base")
        uscita.append({"id": a.id, "asta": M.TABELLE["affitti_aste"].etichetta(a), "sede": d.sede(a.sede_id), "stato": a.stato, "base": a.base,
                       "manca": ", ".join(manca), "offerte": len(offerte), "ammesse": len(ammesse), "migliore": ammesse[0].importo if ammesse else None,
                       "offerente": ammesse[0].offerente if ammesse else "", "note": "; ".join(note)})  # fmt: skip
    return uscita


# --------------------------------------------------------------------------- indagini

def indagini(d: Dati) -> list[dict[str, Any]]:
    """Anomalie da verificare, dalle più gravi. Sono segnalazioni: AURA non cambia nessun dato."""
    uscita: list[dict[str, Any]] = []

    def segnala(gravita: str, scheda: str, controllo: str, soggetto: str, sede_id, dettaglio: str, tabella: str, id_: int | None):
        uscita.append({"gravita": gravita, "controllo": controllo, "soggetto": soggetto, "sede": d.sede(sede_id), "dettaglio": dettaglio,
                       "scheda": scheda, "tabella": tabella, "id": id_})  # fmt: skip

    for verso in VERSI:
        for c in d.attivi(verso):
            _contratto(d, verso, c, lambda g, k, t, c=c, v=verso: segnala(g, v, k, etichetta(v, c), c.sede_id, t, f"affitti_{v}", c.id))
    occupate = {c.sede_id for c in d.attivi("attive")}
    liberi: dict[int, list[str]] = defaultdict(list)  # comune -> immobili di proprietà senza uso
    for s in d.sedi.values():
        if s.tipo == "edificio" and s.possesso in DI_PROPRIETA and s.id not in occupate and (s.dismessa or getattr(s, "da_reddito", None)):
            liberi[s.comune_id].append(s.codice)
    passive = {c.sede_id for c in d.attivi("passive")}
    al_mq = sorted(float(c.canone_annuo / c.superficie_mq) for c in d.attivi("passive") if c.canone_annuo and c.superficie_mq)
    mediana = al_mq[len(al_mq) // 2] if len(al_mq) >= 5 else None
    for c in d.attivi("passive"):
        s, chi = d.sedi.get(c.sede_id), etichetta("passive", c)
        if s is not None and (l := liberi.get(s.comune_id)):
            segnala("media", "passive", "Alternativa di proprietà", chi, c.sede_id, f"Nello stesso comune immobili dell'ente senza uso: {', '.join(l[:5])}", "affitti_passive", c.id)
        if s is not None and s.possesso in DI_PROPRIETA:
            segnala("media", "passive", "Titolo incoerente", chi, c.sede_id, "La sede in Patrimonio risulta di proprietà", "affitti_passive", c.id)
        if mediana and c.canone_annuo and c.superficie_mq and float(c.canone_annuo / c.superficie_mq) > 1.5 * mediana:
            costo = float(c.canone_annuo / c.superficie_mq)
            segnala("bassa", "passive", "Costo al m² alto", chi, c.sede_id, f"{_eur(costo)} al m² all'anno, la mediana è {_eur(mediana)}", "affitti_passive", c.id)
    for s in d.sedi.values():
        if s.possesso == "locazione" and not s.dismessa and s.id not in passive:
            segnala("media", "passive", "Sede in locazione senza contratto", s.denominazione, s.id, "In Patrimonio il possesso è «locazione»", "sedi", s.id)
        if s.id in occupate and not getattr(s, "da_reddito", None):
            segnala("bassa", "reddito", "Non segnata da reddito", s.denominazione, s.id, "Ha una locazione attiva: segnare «Immobile da reddito» in Patrimonio → Sedi", "sedi", s.id)
    for x in immobili(d):
        s = d.sedi[x["id"]]
        if x["stato"] == "sfitto":
            perso = f": canone di mercato non riscosso {_eur(x['mercato'])} all'anno" if x["mercato"] else ""
            segnala("media", "reddito", "Immobile sfitto", s.denominazione, s.id, f"Da reddito, senza locazione attiva{perso}", "sedi", s.id)
        if not d.stime_recenti(s.id):
            segnala("bassa", "reddito", "Stima mancante o vecchia", s.denominazione, s.id, f"Nessuna stima negli ultimi {STIMA_ANNI} anni", "sedi", s.id)
        if s.possesso and s.possesso not in DI_PROPRIETA:
            segnala("alta", "reddito", "Titolo da verificare", s.denominazione, s.id, f"Dato in locazione o da reddito, ma il possesso è «{s.possesso}»", "sedi", s.id)
    for m in morosita(d):
        c = next(x for x in d.contratti["attive"] if x.id == m["id"])
        if m["giorni"] > 60:
            segnala("alta", "attive", "Morosità", m["contratto"], c.sede_id, f"{_eur(m['dovuto'])} da {m['giorni']} giorni, {m['rate']} rate", "affitti_attive", m["id"])
        if (m["prescrizione"] - d.oggi).days < 365:
            segnala("alta", "attive", "Prescrizione vicina", m["contratto"], c.sede_id,
                    f"La rata più vecchia si prescrive il {m['prescrizione']:%d/%m/%Y}: serve un atto che la interrompa", "affitti_attive", m["id"])  # fmt: skip
    for r in da_recuperare(d):
        if r["stato"] != "in attesa":
            testo = "Rimborso mai chiesto" if r["stato"] == "da chiedere" else "Rimborso chiesto da più di due mesi"
            k = d.condomini.get(next(x.condominio_id for x in d.spese if x.id == r["id"]))
            segnala("media", "condomini", "Spese da recuperare", r["conduttore"], k.sede_id if k else None, f"{testo}: {_eur(r['resta'])}, {r['condominio']} {r['esercizio']}",
                    "affitti_spese", r["id"])  # fmt: skip
    for a in aste(d):
        sede_id = next(x.sede_id for x in d.aste if x.id == a["id"])
        if a["manca"] and a["stato"] == "Pubblicata":
            segnala("alta", "aste", "Avviso pubblicato con mancanze", a["asta"], sede_id, a["manca"], "affitti_aste", a["id"])
        if a["note"]:
            segnala("alta", "aste", "Asta da verificare", a["asta"], sede_id, a["note"], "affitti_aste", a["id"])
    ordine = {"alta": 0, "media": 1, "bassa": 2}
    return sorted(uscita, key=lambda x: (ordine[x["gravita"]], x["controllo"], x["soggetto"]))


def _contratto(d: Dati, verso: str, c, segnala) -> None:
    fine = C.scadenza_effettiva(c, d.oggi)
    oneroso = c.tipo != M.COMODATO
    if fine is not None and fine < d.oggi and c.stato != M.SENZA_TITOLO:
        segnala("alta", "Contratto scaduto", f"Scaduto il {fine:%d/%m/%Y} e ancora «{c.stato}»")
    if c.stato == M.SENZA_TITOLO:
        segnala("alta", "Occupazione senza titolo", "Regolarizzare o rilasciare; l'indennità resta dovuta fino alla riconsegna (art. 1591 c.c.)")
    if c.data_scadenza is None and c.stato == M.IN_CORSO:
        segnala("media", "Senza scadenza", "Manca la data di scadenza: niente avvisi")
    if oneroso and not c.canone_annuo:
        segnala("alta" if verso == "attive" else "media", "Senza canone", "Manca il canone annuo")
    if not c.registrazione and c.data_stipula and (d.oggi - c.data_stipula).days > 30:
        segnala("alta", "Registrazione", "Mancano gli estremi: la registrazione va fatta entro 30 giorni dalla stipula")
    if (p := C.istat(c, d.indici, d.oggi)) is not None and p["stato"] == "da_applicare" and verso == "attive":
        segnala("media", "ISTAT non applicato", f"Dal {p['ricorrenza']:%d/%m/%Y}: {_eur(p['aumento'])} in più all'anno")
    if oneroso and c.canone_annuo:
        congruo = c.canone_congruo
        if congruo is None and verso == "attive" and len([x for x in d.attivi("attive") if x.sede_id == c.sede_id]) == 1:
            stime = [x.canone for x in d.stime_recenti(c.sede_id) if x.canone]
            congruo = sum(stime) if stime and (not c.porzione or len(stime) == 1) else None
        if congruo and verso == "attive" and c.canone_annuo < congruo * SOTTO_MERCATO:
            segnala("alta", "Canone sotto mercato", f"{_eur(c.canone_annuo)} contro {_eur(congruo)}: {_eur(congruo - c.canone_annuo)} in meno all'anno")
        if congruo and verso == "passive" and c.canone_annuo > congruo + SFORAMENTO:
            segnala("alta", "Canone oltre il congruo", f"{_eur(c.canone_annuo)} contro {_eur(congruo)}")
        if verso == "passive" and not c.congruita:
            segnala("media", "Congruità mancante", "Nessun parere di congruità sul canone")
        if verso == "attive" and (not c.deposito_forma or c.deposito_forma == "Nessuna"):
            segnala("bassa", "Senza garanzia", "Nessun deposito né fideiussione")
        if c.deposito and c.deposito_forma == "Contante" and c.tipo in (M.USO_DIVERSO, M.ABITATIVA) and c.deposito > c.canone_annuo / 4 + SFORAMENTO:
            segnala("bassa", "Deposito oltre 3 mensilità", f"{_eur(c.deposito)} contro un massimo di {_eur(c.canone_annuo / 4)} (L. 392/1978, art. 11)")
    if c.deposito_scadenza and c.deposito_scadenza < d.oggi:
        segnala("alta" if verso == "attive" else "bassa", "Garanzia scaduta", f"Scaduta il {c.deposito_scadenza:%d/%m/%Y}")


# --------------------------------------------------------------------------- quadro e trasparenza

def _n(quanti: int, uno: str, molti: str) -> str:
    return f"{quanti} {uno if quanti == 1 else molti}"


def quadro(d: Dati) -> list[dict[str, Any]]:
    """Cifre della prima pagina, ognuna con la scheda da cui dipende."""
    voci = []

    def metti(scheda: str, titolo: str, valore, nota: str = "", tipo: str = "euro"):
        voci.append({"scheda": scheda, "titolo": titolo, "valore": valore, "nota": nota, "tipo": tipo})

    for verso, titolo in (("attive", "Canoni attivi all'anno"), ("passive", "Canoni passivi all'anno")):
        attivi = d.attivi(verso)
        metti(verso, titolo, sum((c.canone_annuo or Decimal(0) for c in attivi), Decimal(0)), _n(len(attivi), "contratto", "contratti"))
    m = morosita(d)
    metti("attive", "Canoni scaduti da incassare", sum((x["dovuto"] for x in m), Decimal(0)), _n(len(m), "contratto", "contratti"))
    da_pagare = [r for rr in d.rate["passive"].values() for r in rr if r.scadenza < d.oggi and C.residuo(r) > 0]
    metti("passive", "Rate scadute da pagare", sum((C.residuo(r) for r in da_pagare), Decimal(0)), _n(len(da_pagare), "rata", "rate"))
    a = [x for x in aggiornamenti(d, "attive") if x["aumento"]]
    metti("attive", "ISTAT da applicare", sum((x["aumento"] for x in a), Decimal(0)), f"all'anno, {_n(len(a), 'contratto', 'contratti')}")
    r = da_recuperare(d)
    metti("condomini", "Spese condominiali da recuperare", sum((x["resta"] for x in r), Decimal(0)), _n(len(r), "quota", "quote"))
    i = immobili(d)
    metti("reddito", "Immobili da reddito", len(i), _n(sum(1 for x in i if x["stato"] == "sfitto"), "sfitto", "sfitti"), "numero")
    metti("aste", "Aste aperte", sum(1 for x in d.aste if x.stato in ("In preparazione", "Pubblicata", "Aggiudicata")), "", "numero")
    return voci


def trasparenza(d: Dati, anno: int) -> list[dict[str, Any]]:
    """D.Lgs. 33/2013, art. 30: canoni di locazione versati o percepiti nell'anno. Senza il nome della controparte e
    senza le sedi in costruzione (quelle tolte: `d.in_costruzione.come_dict()`)."""
    uscita = []
    for verso, nome in (("attive", "Percepito"), ("passive", "Versato")):
        for c in d.contratti[verso]:
            pagato = sum((C.euro(r.pagato) for r in d.rate[verso].get(c.id, []) if r.voce == M.CANONE and r.data_pagamento and r.data_pagamento.year == anno),
                         Decimal(0))  # fmt: skip
            in_vigore = c.stato in M.ATTIVI and c.data_decorrenza.year <= anno
            if not pagato and not in_vigore or not d.in_costruzione.tiene(c.sede_id):
                continue
            s = d.sedi.get(c.sede_id)
            uscita.append({"id": c.id, "tipo": nome, "immobile": s.denominazione if s else "", "indirizzo": (s.indirizzo or "") if s else "",
                           "comune": d.comuni.get(s.comune_id, "") if s else "", "contratto": c.tipo, "canone": c.canone_annuo if in_vigore else None,
                           "importo": pagato, "scheda": verso})  # fmt: skip
    return uscita
