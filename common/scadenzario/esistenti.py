"""Le scadenze che AURA ha già, lette con le funzioni dei loro moduli (nessuna regola riscritta qui) e tradotte in [Scadenza]. Ogni funzione ha la
firma di common/scadenzario/base.py: solo lettura, comprese le scadenze passate non risolte.

`peso` alto (ipotesi da rivedere con l'ufficio): rinnovi antincendio, registri della Manutenzione, fatture, disdette, imposta di registro e
prelazione degli affitti, opzioni dei contratti, comunicazioni ad ARERA.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from common.scadenzario.base import Scadenza

ALTO = "alto"


def _iso(v: str) -> date:
    return date.fromisoformat(v[:10])


# --------------------------------------------------------------------------- prevenzione incendi


async def antincendio(s, dbd, ente_id: str, entro: int) -> list[Scadenza]:
    from common.prevenzione_incendi import attivita as A

    return [Scadenza("antincendio", f"attivita:{r['id']}", _iso(r["prossimo_rinnovo"]), "Rinnovo periodico antincendio", "prevenzione_incendi.scadenze",
                     r["sede"], f"Attività {r['codice']} – {r['descrizione'] or r['attivita']}", ("Attività soggette", "Attività delle sedi"), r["id"],
                     sede_id=r["sede_id"], peso=ALTO) for r in await A.scadenze(dbd, entro)]  # fmt: skip


async def adeguamento(s, dbd, ente_id: str, entro: int) -> list[Scadenza]:
    from common.prevenzione_incendi import sgsa
    from common.prevenzione_incendi.strategia import ScadenzaLegge

    oggi = date.today()
    out = [Scadenza("adeguamento", f"struttura:{r['id']}", _iso(r["scadenza"]), "Rinnovo di SCIA o CPI della struttura", "prevenzione_incendi.adeguamento",
                    r["struttura"], "Non è fra le attività soggette", ("Adeguamento", "Piano delle strutture"), r["id"], sede_id=r["sede_id"], peso=ALTO)
           for r in await sgsa.scadenze_strutture(dbd, entro, oggi)]  # fmt: skip
    if await sgsa.strutture_da_adeguare(dbd):
        for r in sgsa.prossime_scadenze_legge(await sgsa.valide(dbd, ScadenzaLegge), oggi, oggi + timedelta(days=entro)):
            dettaglio = f"Step {r['step']}{' – ' + r['requisito'] if r['requisito'] else ''}{' (da verificare)' if r['da_verificare'] else ''}"
            out.append(Scadenza("adeguamento", f"legge:{r['id']}", _iso(r["scadenza"]), "Scadenza di legge dell'adeguamento antincendio",
                                "prevenzione_incendi.riferimenti", r["tipologia"], dettaglio, ("Riferimenti", "Scadenze di legge"), r["id"], peso=ALTO))  # fmt: skip
    return out


# --------------------------------------------------------------------------- manutenzione

_AUT = "Autorizzazioni"
# tabella -> schede dove si apre la riga
MANUTENZIONE: dict[str, tuple[str, ...]] = {
    "mt_autorizzazioni": (_AUT, "AUA ed emissioni", "Titoli"),
    "mt_emissioni_impianti": (_AUT, "AUA ed emissioni", "Impianti"),
    "mt_scarichi": (_AUT, "Scarichi, fosse e pozzi", "Scarichi e fosse"),
    "mt_pozzi": (_AUT, "Scarichi, fosse e pozzi", "Pozzi"),
    "mt_inail_pratiche": ("Impianti meccanici", "INAIL", "Pratiche CIVA"),
    "mt_criter_impianti": ("Impianti meccanici", "CRITER", "Impianti"),
    "mt_fgas_dichiarazioni": ("Impianti meccanici", "F-gas", "Dichiarazioni annuali"),
    "mt_acqua_impianti": ("Sanità", "Acque a uso umano", "Impianti idrici"),
    "mt_adempimenti": ("Nuovi impianti", "Tutti gli adempimenti"),
    "mt_depositi": ("Cabine e depositi", "Depositi"),
}


async def manutenzione(s, dbd, ente_id: str, entro: int) -> list[Scadenza]:
    from common.manutenzione import stato as S

    out = []
    for r in await S.elenco(dbd, None, entro):
        schede = MANUTENZIONE.get(r["tabella"], ())
        if r["tabella"] == "mt_autorizzazioni" and r["materia"] == "scarichi":
            schede = (_AUT, "Scarichi, fosse e pozzi", "Titoli")
        out.append(Scadenza("manutenzione", f"{r['tabella']}:{r['id']}", _iso(r["scadenza"]), r["che_cosa"] or r["registro"], r["scheda"], r["sede"],
                            " – ".join(x for x in (r["etichetta"], r["padiglione"]) if x), schede, r["id"] if schede else None, sede_id=r["sede_id"], peso=ALTO))  # fmt: skip
    return out


# --------------------------------------------------------------------------- affitti

AFFITTI: dict[str, tuple[str, ...]] = {
    "affitti_attive": ("Locazioni attive", "Contratti"), "affitti_passive": ("Locazioni passive", "Contratti"),
    "affitti_pagamenti": ("Locazioni passive", "Pagamenti"), "affitti_spese": ("Spese condominiali", "Spese"), "affitti_aste": ("Aste", "Procedure"),
}  # fmt: skip
_AFFITTI_ALTI = ("Termine per la disdetta", "Imposta di registro", "Termine per la prelazione", "Stipula del contratto")


async def affitti(s, dbd, ente_id: str, entro: int) -> list[Scadenza]:
    from common.affitti import analisi as A

    out = []
    for r in A.scadenze(await A.leggi(dbd, date.today()), entro):
        # la data è nella chiave: lo stesso contratto ha più ricorrenze dello stesso tipo
        out.append(Scadenza("affitti", f"{r['tabella']}:{r['id']}:{r['tipo']}:{r['data']:%Y%m%d}", r["data"], r["tipo"], f"affitti.{r['scheda']}", r["soggetto"],
                            " – ".join(x for x in (r["sede"], r["dettaglio"]) if x), AFFITTI.get(r["tabella"], ()), r["id"],
                            peso=ALTO if r["tipo"] in _AFFITTI_ALTI else "normale"))  # fmt: skip
    return out


# --------------------------------------------------------------------------- energia


async def energia(s, dbd, ente_id: str, entro: int) -> list[Scadenza]:
    from common.energia import arera, edifici, gse, rendicontazioni
    from common.energia.forniture import APERTE
    from common.energia.riferimenti import attivi, nomi_sedi

    limite = date.today() + timedelta(days=entro)
    out: list[Scadenza] = []

    def metti(chiave: str, quando: date | None, titolo: str, scheda: str, oggetto: str, dettaglio: str, percorso: tuple[str, ...], id_, **altro: Any) -> None:
        if quando is not None and quando <= limite:
            out.append(Scadenza("energia", chiave, quando, titolo, f"energia.{scheda}", oggetto, dettaglio, percorso, id_, **altro))

    r = await arera.riepilogo(dbd)
    for a in r["scadenze"]:
        metti(f"arera:{a['id']}", _iso(a["scadenza"]), f"ARERA: {a['tipo']}", "arera", f"Anno {a['anno']}", f"Stato: {a['stato']}",
              ("ARERA", "Contributo" if a["tipo"] in (arera.CONTRIBUTO, arera.COMUNICAZIONE, arera.SEPARAZIONE) else "Indagini"), a["id"], peso=ALTO)  # fmt: skip
    for v in r["variazioni"]:
        metti(f"arera_anagrafica:{v['id']}", _iso(v["termine"]), "ARERA: variazione da comunicare", "arera", v["voce"], "", ("ARERA", "Anagrafica"), v["id"], peso=ALTO)
    for x in await edifici.copertura(dbd, "ape"):  # il migliore APE di ogni edificio: quelli superati non contano
        if x["data_scadenza"] and x["stato"] in ("scaduto", "in_scadenza", "valido"):
            metti(f"ape:{x['sede_id']}:{x['padiglione_id'] or ''}", x["data_scadenza"], "Scadenza dell'APE", "ape", f"{x['codice']} – {x['denominazione']}",
                  "", ("APE", "Copertura delle sedi"), None, sede_id=x["sede_id"])  # fmt: skip
    convenzioni = [c for c in await attivi(dbd, "energia_gse_convenzioni") if c.stato not in ("scaduta", "risolta")]
    termico = [c for c in await attivi(dbd, "energia_gse_conto_termico") if c.stato not in ("conclusa", "respinta", "annullata")]
    sedi = await nomi_sedi(dbd, [c.sede_id for c in (*convenzioni, *termico)])
    for c in convenzioni:
        metti(f"gse:{c.id}", c.scadenza, "Convenzione GSE", "gse", gse.TABELLE["energia_gse_convenzioni"].etichetta(c), sedi.get(c.sede_id, ""),
              ("GSE", "Convenzioni"), c.id, sede_id=c.sede_id)  # fmt: skip
    for c in termico:
        metti(f"conto_termico:{c.id}", c.prossima_scadenza, c.scadenza_descrizione or "Conto termico", "gse", gse.TABELLE["energia_gse_conto_termico"].etichetta(c),
              sedi.get(c.sede_id, ""), ("GSE", "Conto termico"), c.id, sede_id=c.sede_id)  # fmt: skip
    for x in await attivi(dbd, "energia_rendicontazioni"):
        if x.stato not in ("inviata", "chiusa", "non dovuta"):
            metti(f"rendicontazione:{x.id}", x.scadenza, f"Rendicontazione: {x.destinatario}", "rendicontazioni", rendicontazioni.TABELLE["energia_rendicontazioni"].etichetta(x),
                  f"Stato: {x.stato}", ("Rendicontazioni",), None)  # fmt: skip
    for z in await attivi(dbd, "energia_convenzioni"):
        if z.stato in APERTE:
            metti(f"fornitura:{z.id}", z.data_fine, "Fine della convenzione di fornitura", "utenze", z.nome, z.fornitore or "", ("Utenze", "Convenzioni"), z.id)
    return out


# --------------------------------------------------------------------------- fatture, trasparenza


async def fatture(s, dbd, ente_id: str, entro: int) -> list[Scadenza]:
    from sqlalchemy import select

    from common.contabilita import fatture as F
    from common.contabilita.contratti_dati import blocchi, dati_contratti
    from common.contabilita.modelli import Fattura, QuotaFattura
    from common.contabilita.numeri import euro

    aperte, pagati = await F.da_pagare(s, ente_id, Fattura.data_scadenza <= date.today() + timedelta(days=entro), limite=5000)
    di: dict[str, int] = {}
    for b in blocchi(f.id for f in aperte):
        for f, c in (await s.execute(select(QuotaFattura.fattura_id, QuotaFattura.contratto_id).where(QuotaFattura.fattura_id.in_(b)))).all():
            di.setdefault(f, c)
    contratti = await dati_contratti(dbd, set(di.values())) if di else {}
    out = []
    for f in aperte:
        c = contratti.get(di.get(f.id)) or {}
        resta = None if f.netto_a_pagare is None else f.netto_a_pagare - pagati.get(f.id, 0)
        out.append(Scadenza("fatture", f"fattura:{f.id}", f.data_scadenza, "Fattura da pagare", "contabilita.fatture", f"{f.fornitore or '–'}, n. {f.numero}",
                            " – ".join(x for x in (c.get("codice"), f"resta {euro(resta)} €" if resta is not None else None) if x), ("Fatture",), None,
                            contratto_id=di.get(f.id), responsabile=c.get("rup_email"), peso=ALTO))  # fmt: skip
    return out


async def trasparenza(s, dbd, ente_id: str, entro: int) -> list[Scadenza]:
    from sqlalchemy import select

    from common.trasparenza_sito import obblighi as O
    from common.trasparenza_sito.modelli import Obbligo

    limite, out = date.today() + timedelta(days=entro), []
    for o in (await s.scalars(select(Obbligo).where(Obbligo.ente_id == ente_id, Obbligo.attivo.is_(True)).order_by(Obbligo.ordine))).all():
        x = O.situazione(o)
        if x.scadenza is not None and x.scadenza <= limite and x.stato in ("scaduto", "in_scadenza", "ok"):
            out.append(Scadenza("trasparenza", f"obbligo:{o.id}", x.scadenza, "Obbligo di pubblicazione", "trasparenza.obblighi", o.titolo,
                                o.norma or "", ("Obblighi",), None, responsabile=o.responsabile_email))  # fmt: skip
    return out


# --------------------------------------------------------------------------- contratti e cantieri

FAMIGLIE = {"accordo_quadro": "Accordi quadro", "contratto_applicativo": "Contratti applicativi", "gara": "Gare", "global": "Global"}  # le altre: Diretti


def schede_contratto(famiglia: str | None) -> tuple[str, str]:
    return "Contratti", FAMIGLIE.get(famiglia or "", "Diretti")


async def contratti(s, dbd, ente_id: str, entro: int) -> list[Scadenza]:
    from sqlalchemy import or_, select

    from common.contratti import famiglia
    from common.cruscotto import regole as R
    from common.dati_ente import scrittura
    from common.dati_ente.db import colonne_presenti
    from common.dati_ente.modelli import Contratto, TipoContratto
    from common.procedimento.modelli import ProcedimentoDati

    limite = date.today() + timedelta(days=entro)
    colonne = set(await colonne_presenti(dbd, Contratto))
    q = (await scrittura.seleziona(dbd, Contratto)).where(or_(Contratto.stato.is_(None), Contratto.stato.not_in(R.FINITI)))
    tipi = dict((await dbd.execute(select(TipoContratto.id, TipoContratto.sigla))).all())
    dati = {d.contratto_id: d for d in await s.scalars(select(ProcedimentoDati).where(ProcedimentoDati.ente_id == ente_id))}
    out = []
    for c in (await dbd.scalars(q.order_by(Contratto.id))).all():
        d = dati.get(str(c.id))
        if d is not None and d.data_ultimazione:
            continue
        fine = R.fine_contratto(c.data_fine, inizio=(d.data_consegna if d else None) or c.data_inizio, durata=c.durata_giorni if "durata_giorni" in colonne else None,
                                sospensione=d.giorni_sospensione if d else None, proroga=d.giorni_proroga if d else None)  # fmt: skip
        comuni = {"voce": "contratti.contratti", "oggetto": f"{c.codice or 'senza codice'} – {c.titolo}", "id": c.id, "contratto_id": c.id, "responsabile": c.rup_email,
                  "percorso": schede_contratto(famiglia(c.categoria, tipi.get(c.tipo_contratto_id), c.padre_id, c.codice))}  # fmt: skip
        if fine is not None and fine <= limite:
            out.append(Scadenza("contratti", f"contratto:{c.id}:fine", fine, "Fine del contratto", **comuni))
        opzione = c.data_opzione if "data_opzione" in colonne else None
        if opzione is not None and date.today() <= opzione <= limite:  # passata la data l'opzione è persa: non resta da fare
            out.append(Scadenza("contratti", f"contratto:{c.id}:opzione", opzione, "Termine per l'opzione", peso=ALTO, **comuni))
    return out


async def cantieri(s, dbd, ente_id: str, entro: int) -> list[Scadenza]:
    from common import atti_aura as aa
    from common.patrimonio import cantieri as C

    elenco = await C.cantieri_scaduti(dbd, date.today() + timedelta(days=entro + 1))  # «scaduti» rispetto alla fine del periodo
    await C.rup_dei_cantieri(s, dbd, ente_id, elenco, {r["email"].strip().lower() for r in await aa.elenco_rup(dbd) if r["attivo"]})
    out = []
    for c in elenco:
        sede = c.oggetto == C.SEDE
        out.append(Scadenza("cantieri", f"{c.oggetto}:{c.id}", c.scadenza, "Fine lavori prevista", "patrimonio.sedi" if sede else "patrimonio.padiglioni",
                            c.etichetta, ", ".join(c.contratti), ("Sedi",) if sede else ("Padiglioni",), c.id, sede_id=c.sede_id, responsabile=next(iter(sorted(c.rup)), None)))  # fmt: skip
    return out


# fonte -> (nome per l'utente, funzione)
ESISTENTI = {
    "antincendio": ("Prev. incendi: attività soggette", antincendio), "adeguamento": ("Prev. incendi: adeguamento", adeguamento),
    "manutenzione": ("Manutenzione", manutenzione), "affitti": ("Affitti", affitti), "energia": ("Energia", energia), "fatture": ("Fatture", fatture),
    "trasparenza": ("Trasparenza", trasparenza), "contratti": ("Contratti", contratti), "cantieri": ("Sedi in costruzione", cantieri),
}  # fmt: skip
