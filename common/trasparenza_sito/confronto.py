"""Confronto dei CIG dei contratti di AURA con quelli pubblicati sul sito. Calcolo deterministico, nessuna IA.

Le tabelle del sito sono di tutto l'ente, AURA ha i contratti dell'ufficio: una riga del sito che AURA non conosce è
normale e non è un errore. Un contratto di AURA che non risulta sul sito è «da verificare», non «inadempiente»: può
avere un altro CIG, essere pubblicato altrove o non essere soggetto (si esclude con un motivo).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.contratti.cig import cig_valido, correzioni_possibili, messaggio_cig, normalizza
from common.dati_ente.modelli import CATEGORIE_CONTRATTO, Cig, Contratto, Operatore
from common.trasparenza_sito.modelli import Esclusione, Obbligo, Pubblicato

ANNO_DAL = 2024  # gli obblighi della delibera ANAC 264/2023 valgono dalle procedure del 2024
NON_LAVORI = ("F", "I", "S", "E", "U")  # categorie che non stanno fra le procedure per lavori
SCHEDA_CIG = "https://dati.anticorruzione.it/superset/dashboard/dettaglio_cig/?cig={}"
SENZA_CIG = {"", "-", "ND", "N.D.", "NN", "ESENTE", "NONDOVUTO", "0000000000"}


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


async def leggi(db: AsyncSession, dbn: AsyncSession, ente_id: str, anno_dal: int = ANNO_DAL) -> dict[str, Any]:
    obblighi = {o.id: o for o in (await db.scalars(select(Obbligo).where(
        Obbligo.ente_id == ente_id, Obbligo.attivo.is_(True), Obbligo.tabella.is_not(None)))).all()}  # fmt: skip
    pubblicati = [p for p in (await db.scalars(select(Pubblicato).where(Pubblicato.ente_id == ente_id))).all()
                  if p.obbligo_id in obblighi]  # fmt: skip
    esclusi = {e.contratto_id: e for e in (await db.scalars(select(Esclusione).where(Esclusione.ente_id == ente_id))).all()}
    contratti = (await dbn.scalars(select(Contratto).where(Contratto.valido_al.is_(None), Contratto.anno >= anno_dal)
                                   .order_by(Contratto.anno.desc(), Contratto.codice))).all()  # fmt: skip
    codici: dict[int, list[str]] = defaultdict(list)
    if contratti:
        for contratto_id, cig in (await dbn.execute(select(Cig.contratto_id, Cig.cig).where(
                Cig.valido_al.is_(None), Cig.stato != "annullato", Cig.contratto_id.in_([c.id for c in contratti]))
                .order_by(Cig.id))).all():  # fmt: skip
            codici[contratto_id].append(normalizza(cig))
    operatori = {o.id: o for o in (await dbn.scalars(select(Operatore).where(
        Operatore.id.in_({c.operatore_id for c in contratti if c.operatore_id})))).all()}  # fmt: skip
    return confronta(contratti, codici, pubblicati, obblighi, esclusi, operatori)


def riga_sito(p: Pubblicato, obblighi: dict[int, Obbligo]) -> dict[str, Any]:
    o = obblighi[p.obbligo_id]
    return {"id": p.id, "cig": p.cig, "data": _iso(p.data), "oggetto": p.oggetto, "tabella": o.tabella, "elenco": o.titolo,
            "link_bdncp": p.link_bdncp, "link_documento": p.link_documento, "link_dettaglio": p.link_dettaglio}  # fmt: skip


def confronta(contratti, codici: dict[int, list[str]], pubblicati, obblighi: dict[int, Obbligo], esclusi: dict,
              operatori: dict) -> dict[str, Any]:  # fmt: skip
    per_cig: dict[str, list[Pubblicato]] = defaultdict(list)
    for p in pubblicati:
        if c := normalizza(p.cig):
            per_cig[c].append(p)
    esiti: dict[str, list[dict]] = {"da_verificare": [], "senza_cig": [], "con_segnalazioni": [], "pubblicati": [], "esclusi": []}
    noti: set[str] = set()
    for c in contratti:
        cig = list(dict.fromkeys(x for x in [normalizza(c.cig), *codici.get(c.id, [])] if x and x not in SENZA_CIG))
        noti.update(cig)
        op = operatori.get(c.operatore_id)
        riga = {"contratto_id": c.id, "codice": c.codice, "oggetto": c.oggetto_esteso or c.titolo, "anno": c.anno,
                "categoria": c.categoria, "categoria_nome": CATEGORIE_CONTRATTO.get(c.categoria, c.categoria), "cig": cig,
                "operatore": getattr(op, "denominazione", None), "rup": c.rup_email, "importo": float(c.importo) if c.importo is not None else None,
                "determina": " del ".join(x for x in (c.determina_numero, f"{c.determina_data:%d/%m/%Y}" if c.determina_data else None) if x) or None,
                "segnalazioni": []}  # fmt: skip
        if c.id in esclusi:
            esiti["esclusi"].append({**riga, "motivo": esclusi[c.id].motivo, "escluso_da": esclusi[c.id].utente})
            continue
        if not cig:
            esiti["senza_cig"].append(riga)
            continue
        trovate = [p for x in cig for p in per_cig.get(x, [])]
        note = riga["segnalazioni"]
        for x in cig:
            if not cig_valido(x):
                vicini = [v for v in correzioni_possibili(x, 50) if v in per_cig]
                note.append(f"CIG {x}: " + (f"sul sito c'è {', '.join(vicini)}, che differisce di un carattere" if vicini
                                             else messaggio_cig(x) or "non valido"))  # fmt: skip
        if not trovate:
            esiti["da_verificare"].append(riga)
            continue
        riga["sito"] = [riga_sito(p, obblighi) for p in trovate]
        assenti = [x for x in cig if x not in per_cig]
        if assenti:
            note.append(f"Altri CIG del contratto non trovati sul sito: {', '.join(assenti)}")
        note += [n for p in trovate for n in note_riga(p, obblighi)]
        if c.categoria in NON_LAVORI and any(obblighi[p.obbligo_id].tabella == "lavori" for p in trovate):
            note.append(f"È fra le procedure per lavori, ma in AURA è «{riga['categoria_nome']}»")
        doppie = [n for n, q in Counter(obblighi[p.obbligo_id].titolo for p in trovate).items() if q > 1 and len(cig) == 1]
        note += [f"Ripetuto in «{n}»" for n in doppie]
        riga["segnalazioni"] = note = list(dict.fromkeys(note))
        esiti["con_segnalazioni" if note else "pubblicati"].append(riga)
    return {
        "conteggi": {**{k: len(v) for k, v in esiti.items()}, "contratti": len(contratti), "righe_sito": len(pubblicati)},
        **esiti,
        "righe_da_controllare": righe_da_controllare(pubblicati, per_cig, obblighi),
        "noti": sorted(noti),
    }


def note_riga(p: Pubblicato, obblighi: dict[int, Obbligo]) -> list[str]:
    """Che cosa non va in una riga del sito, da sola."""
    c, elenco = normalizza(p.cig), obblighi[p.obbligo_id].titolo
    note = []
    if not p.link_bdncp:
        note.append(f"Manca il link alla banca dati ANAC in «{elenco}»")
    elif c and "cig=" in p.link_bdncp and normalizza(p.link_bdncp.split("cig=", 1)[1].split("&", 1)[0]) != c:
        note.append(f"Il link alla banca dati ANAC in «{elenco}» porta a un altro CIG")
    return note


def righe_da_controllare(pubblicati, per_cig: dict[str, list], obblighi: dict[int, Obbligo]) -> list[dict[str, Any]]:
    """Righe del sito (di tutti gli uffici) con un CIG mancante o non valido, ripetuto nello stesso elenco o presente sia
    fra i lavori sia fra forniture e servizi, o con il link ANAC assente o sbagliato. Le più recenti prima."""
    out = []
    for p in pubblicati:
        c, note = normalizza(p.cig), []
        if c in SENZA_CIG:
            note.append("CIG mancante")
        elif not cig_valido(c):
            note.append(messaggio_cig(c) or "CIG non valido")
        else:
            gemelle = [q for q in per_cig[c] if q.id != p.id or q.riga != p.riga]
            if any(q.obbligo_id == p.obbligo_id for q in gemelle):
                note.append("CIG ripetuto nello stesso elenco")
            tabelle = {obblighi[q.obbligo_id].tabella for q in gemelle} | {obblighi[p.obbligo_id].tabella}
            if {"lavori", "servizi_forniture"} <= tabelle:
                note.append("Presente sia fra i lavori sia fra forniture e servizi")
        note += note_riga(p, obblighi)
        if note:
            out.append({**riga_sito(p, obblighi), "segnalazioni": note})
    return sorted(out, key=lambda r: r["data"] or "", reverse=True)


COLONNE_PORTALE = ("Tipo Atto", "Oggetto", "Cig", "Operatori Economici Consultati", "Link Piattaforma Approvvigionamento",
                   "Link BDNCP")  # fmt: skip


def righe_portale(da_verificare: list[dict[str, Any]]) -> list[tuple[str, ...]]:
    """Le righe da pubblicare con le colonne del portale (una per CIG valido). AURA non conosce gli operatori consultati
    e il link della piattaforma: restano vuoti, da completare."""
    return [("", r["oggetto"] or "", c, "", "", SCHEDA_CIG.format(c)) for r in da_verificare for c in r["cig"] if cig_valido(c)]
