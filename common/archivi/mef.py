"""Censimento MEF dell'ente: salvataggio delle righe (tabella mef_immobili di AURA) e confronto
con le sedi e il catasto REALI (progettazione/aura_dati_ente.md).

Il censimento non crea sedi: le sedi hanno un codice NXXX deciso dall'ufficio (e
specchiato in Bitrix24). Si producono solo proposte, con anteprima e conferma:
- sedi: ogni sede del censimento (compendio o indirizzo) si abbina a una sede reale per
  particella catastale (una sua unità ha comune, foglio e particella di un'unità della tabella
  catasto) o, in mancanza, per comune e indirizzo; per le abbinate si propongono i soli dati
  mancanti (coordinate, superficie interna, comune); le non abbinate restano "da valutare";
- catasto: le unità del censimento delle sedi abbinate che la tabella catasto non ha si
  propongono come nuove unità (origine "aura"); quelle già presenti non si toccano.
Usato dall'API (file caricato, pulsanti "Confronta") e dal worker (scaricamento dal sito del MEF)."""

from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.archivi.modelli import MefImmobile
from common.dati_ente import scrittura
from common.dati_ente.db import colonne_tabella
from common.dati_ente.modelli import Catasto, Comune, Sede
from common.patrimonio import import_mef
from common.patrimonio.in_costruzione import esclusioni
from common.patrimonio.tabelle import norma, norma_comune

TABELLA_SEDI = "sedi"
TABELLA_UNITA = "catasto"
# dato del censimento -> colonna reale che si può proporre di completare
CAMPI_SEDI = {"lat": "latitudine", "lon": "longitudine", "superficie_mq": "superficie_interna_mq", "comune": "comune_id"}
CAMPI_UNITA = {"comune_catastale": "comune_catastale_id", "foglio": "foglio", "particella": "particella",
               "subalterno": "subalterno"}  # fmt: skip


async def salva_censimento(db: AsyncSession, ente_id: str, anno: int, righe: list[dict[str, Any]]) -> int:
    """Sostituisce le righe dell'ente per l'anno con quelle date (già filtrate per l'ente)."""
    await db.execute(delete(MefImmobile).where(MefImmobile.ente_id == ente_id, MefImmobile.anno == anno))
    for r in righe:
        db.add(MefImmobile.da_riga(ente_id, anno, r))
    await db.flush()
    return len(righe)


async def riepilogo(db: AsyncSession, ente_id: str) -> dict[str, Any]:
    """Anni importati con numero di righe, fabbricati, terreni e data dell'ultima importazione."""
    q = (select(MefImmobile.anno, MefImmobile.natura, func.count(), func.max(MefImmobile.importato_il),
                func.max(MefImmobile.amministrazione))
         .where(MefImmobile.ente_id == ente_id)
         .group_by(MefImmobile.anno, MefImmobile.natura))
    anni: dict[int, dict[str, Any]] = {}
    for anno, natura, n, quando, amministrazione in (await db.execute(q)).all():
        a = anni.setdefault(anno, {"anno": anno, "righe": 0, "fabbricati": 0, "terreni": 0, "importato_il": None,
                                   "amministrazione": amministrazione})
        a["righe"] += n
        if (natura or "").upper() == "FABBRICATO":
            a["fabbricati"] += n
        elif (natura or "").upper() == "TERRENO":
            a["terreni"] += n
        if quando and (a["importato_il"] is None or quando > a["importato_il"]):
            a["importato_il"] = quando
    return {"anni": sorted(anni.values(), key=lambda a: -a["anno"])}


async def righe_censimento(db: AsyncSession, ente_id: str, anno: int) -> list[dict[str, Any]]:
    q = select(MefImmobile).where(MefImmobile.ente_id == ente_id, MefImmobile.anno == anno).order_by(MefImmobile.id)
    return [m.come_riga() for m in (await db.scalars(q)).all()]


async def ultimo_anno(db: AsyncSession, ente_id: str) -> int | None:
    return await db.scalar(select(func.max(MefImmobile.anno)).where(MefImmobile.ente_id == ente_id))


def _indirizzo(testo) -> str:
    """Indirizzo confrontabile: maiuscole, senza punteggiatura, abbreviazioni comuni sciolte."""
    t = norma_comune(testo)
    for corto, lungo in (("V LE ", "VIALE "), ("P ZZA ", "PIAZZA "), ("P ZA ", "PIAZZA "), ("C SO ", "CORSO ")):
        t = t.replace(corto, lungo)
    t = re.sub(r"^V ", "VIA ", t)
    return re.sub(r"\s+", " ", t).strip()


async def _reali(dbn: AsyncSession) -> tuple[dict[int, Sede], dict[int, Comune], list[Catasto]]:
    sedi = {s.id: s for s in (await dbn.scalars(await scrittura.seleziona(dbn, Sede))).all()}
    comuni = {c.id: c for c in (await dbn.scalars(await scrittura.seleziona(dbn, Comune, anche_chiusi=True))).all()}
    unita = list((await dbn.scalars(await scrittura.seleziona(dbn, Catasto))).all())
    return sedi, comuni, unita


def _abbina(proposte: list[dict], unita_mef: list[dict], sedi: dict[int, Sede], comuni: dict[int, Comune],
            unita: list[Catasto]) -> dict[str, tuple[int, str]]:  # fmt: skip
    """{codice_mef della sede del censimento: (id della sede reale, criterio)}."""
    def comune_unita(u: Catasto) -> str:
        c = comuni.get(u.comune_catastale_id or (sedi[u.sede_id].comune_id if u.sede_id in sedi else None))
        return norma_comune(c.denominazione) if c else ""

    per_particella: dict[tuple[str, str, str], set[int]] = {}
    for u in unita:
        if u.sede_id in sedi:
            per_particella.setdefault((comune_unita(u), norma(u.foglio), norma(u.particella)), set()).add(u.sede_id)
    voti: dict[str, Counter] = {}
    for u in unita_mef:
        for sede_id in per_particella.get((norma_comune(u.get("comune")), norma(u.get("foglio")), norma(u.get("particella"))), ()):
            voti.setdefault(u["sede_codice_mef"], Counter())[sede_id] += 1
    per_indirizzo: dict[tuple[str, str], int] = {}
    for s in sedi.values():
        c = comuni.get(s.comune_id)
        if s.indirizzo and c:
            per_indirizzo.setdefault((norma_comune(c.denominazione), _indirizzo(s.indirizzo)), s.id)
    abbinate: dict[str, tuple[int, str]] = {}
    for p in proposte:
        if p["codice_mef"] in voti:
            abbinate[p["codice_mef"]] = (voti[p["codice_mef"]].most_common(1)[0][0], "particella")
            continue
        chiave = (norma_comune(p.get("comune")), _indirizzo(p.get("indirizzo")))
        if chiave[1] and chiave in per_indirizzo:
            abbinate[p["codice_mef"]] = (per_indirizzo[chiave], "indirizzo")
    return abbinate


def _differenze_sede(p: dict, s: Sede, comuni_per_nome: dict[str, int]) -> dict[str, list]:
    """Dati del censimento che mancano nella sede reale (non si sovrascrive mai un valore)."""
    diff: dict[str, list] = {}
    if s.latitudine is None and s.longitudine is None and p.get("lat") is not None and p.get("lon") is not None:
        diff["latitudine"] = [None, round(float(p["lat"]), 6)]
        diff["longitudine"] = [None, round(float(p["lon"]), 6)]
    if s.superficie_interna_mq is None and p.get("superficie_mq"):
        diff["superficie_interna_mq"] = [None, round(float(p["superficie_mq"]), 2)]
    if s.comune_id is None and (cid := comuni_per_nome.get(norma_comune(p.get("comune")))):
        diff["comune_id"] = [None, cid]
    return diff


async def confronta_sedi(db: AsyncSession, dbn: AsyncSession, ente_id: str, anno: int) -> dict[str, Any]:
    """Anteprima: sedi del censimento abbinate (con i dati mancanti da completare) e non abbinate. Quelle abbinate a una sede in
    costruzione restano fuori da entrambi gli elenchi: il conto e i codici sono in `in_costruzione`."""
    es = await esclusioni(dbn)
    righe = await righe_censimento(db, ente_id, anno)
    proposte = import_mef.sedi_da_mef(righe, anno)
    sedi, comuni, unita = await _reali(dbn)
    abbinate_ids = _abbina(proposte, import_mef.unita_da_mef(righe, anno), sedi, comuni, unita)
    comuni_per_nome = {norma_comune(c.denominazione): c.id for c in comuni.values()}
    abbinate, non_abbinate = [], []
    for p in proposte:
        if p["codice_mef"] in abbinate_ids:
            sede_id, criterio = abbinate_ids[p["codice_mef"]]
            s = sedi[sede_id]
            if not es.tiene(sede_id):
                continue
            abbinate.append({"chiave": p["codice_mef"], "nome": p["nome"], "comune": p.get("comune"),
                             "indirizzo": p.get("indirizzo"), "sede_id": s.id, "sede": f"{s.codice} – {s.denominazione}",
                             "criterio": criterio, "differenze": _differenze_sede(p, s, comuni_per_nome)})  # fmt: skip
        else:
            non_abbinate.append({"chiave": p["codice_mef"], "nome": p["nome"], "comune": p.get("comune"),
                                 "indirizzo": p.get("indirizzo"), "n_beni": p.get("n_beni")})  # fmt: skip
    return {"anno": anno, "proposte": len(proposte), "abbinate": abbinate, "non_abbinate": non_abbinate,
            "con_differenze": sum(1 for a in abbinate if a["differenze"]), "in_costruzione": es.come_dict()}  # fmt: skip


async def applica_sedi(db: AsyncSession, dbn: AsyncSession, ente_id: str, anno: int, utente: str | None,
                       scelte: set[str] | str) -> int:  # fmt: skip
    """Completa le sedi abbinate scelte con i dati mancanti; restituisce quante sono cambiate."""
    anteprima = await confronta_sedi(db, dbn, ente_id, anno)
    cambiate = 0
    for a in anteprima["abbinate"]:
        if not a["differenze"] or (scelte != "tutte" and a["chiave"] not in scelte):
            continue
        s = await scrittura.leggi(dbn, Sede, a["sede_id"])
        for colonna, (_prima, dopo) in a["differenze"].items():
            setattr(s, colonna, Decimal(str(dopo)) if isinstance(dopo, float) else dopo)
        nota = f"Dal censimento MEF {anno} ({a['chiave']}): {', '.join(a['differenze'])}"
        s.note = f"{s.note} | {nota}" if s.note else nota
        scrittura.segna_modifica(s, utente)
        cambiate += 1
    return cambiate


def _chiave_unita(comune: str, foglio, particella, subalterno) -> tuple[str, str, str, str]:
    return (norma_comune(comune), norma(foglio), norma(particella), norma(subalterno) if subalterno else "")


async def confronta_catasto(db: AsyncSession, dbn: AsyncSession, ente_id: str, anno: int) -> dict[str, Any]:
    """Anteprima: unità del censimento delle sedi abbinate che la tabella catasto non ha (nuove),
    già presenti, e unità di sedi non abbinate (senza sede, da valutare). Niente per le sedi in costruzione."""
    es = await esclusioni(dbn)
    righe = await righe_censimento(db, ente_id, anno)
    proposte = import_mef.sedi_da_mef(righe, anno)
    unita_mef = import_mef.unita_da_mef(righe, anno)
    sedi, comuni, unita = await _reali(dbn)
    abbinate = _abbina(proposte, unita_mef, sedi, comuni, unita)
    comuni_per_nome = {norma_comune(c.denominazione): c.id for c in comuni.values()}

    def comune_reale(u: Catasto) -> str:
        c = comuni.get(u.comune_catastale_id or (sedi[u.sede_id].comune_id if u.sede_id in sedi else None))
        return c.denominazione if c else ""

    presenti = {_chiave_unita(comune_reale(u), u.foglio, u.particella, u.subalterno) for u in unita}
    nuove, gia_presenti, senza_sede = [], 0, []
    for u in unita_mef:
        k = _chiave_unita(u.get("comune"), u.get("foglio"), u.get("particella"), u.get("subalterno"))
        if k in presenti:
            gia_presenti += 1
            continue
        voce = {"chiave": u["codice_mef"], "comune": u.get("comune"), "catasto": u.get("catasto"), "foglio": u.get("foglio"),
                "particella": u.get("particella"), "subalterno": u.get("subalterno"), "id_bene_mef": u.get("id_bene_mef")}  # fmt: skip
        if u["sede_codice_mef"] not in abbinate:
            senza_sede.append(voce)
            continue
        sede_id = abbinate[u["sede_codice_mef"]][0]
        if not es.tiene(sede_id):
            continue
        voce |= {"sede_id": sede_id, "sede": f"{sedi[sede_id].codice} – {sedi[sede_id].denominazione}",
                 "comune_catastale_id": comuni_per_nome.get(norma_comune(u.get("comune")))}  # fmt: skip
        nuove.append(voce)
    return {"anno": anno, "proposte": len(unita_mef), "nuove": nuove, "gia_presenti": gia_presenti, "senza_sede": senza_sede,
            "in_costruzione": es.come_dict()}  # fmt: skip


async def applica_catasto(db: AsyncSession, dbn: AsyncSession, ente_id: str, anno: int, utente: str | None,
                          scelte: set[str] | str) -> int:  # fmt: skip
    """Inserisce nella tabella catasto le unità nuove scelte (origine "aura", non principali)."""
    anteprima = await confronta_catasto(db, dbn, ente_id, anno)
    inserite = 0
    for n in anteprima["nuove"]:
        if scelte != "tutte" and n["chiave"] not in scelte:
            continue
        await scrittura.inserisci(dbn, Catasto, utente, {
            "sede_id": n["sede_id"], "comune_catastale_id": n["comune_catastale_id"],
            "foglio": str(n["foglio"])[:10], "particella": str(n["particella"])[:10],
            "subalterno": (str(n["subalterno"])[:10] if n.get("subalterno") else None), "principale": False,
            "note": f"Censimento MEF {anno}, bene {n['id_bene_mef']} ({'terreno' if n['catasto'] == 'T' else 'fabbricato'})",
        })  # fmt: skip
        inserite += 1
    return inserite


async def stato_tabelle(dbn: AsyncSession | None) -> dict[str, Any]:
    """Per la pagina: tabelle reali dei dati e colonne che il confronto può completare."""
    stato = {}
    for tabella, campi, modello in ((TABELLA_SEDI, CAMPI_SEDI, Sede), (TABELLA_UNITA, CAMPI_UNITA, Catasto)):
        colonne = await colonne_tabella(dbn, modello.__tablename__) if dbn is not None else None
        stato[tabella] = {
            "esiste": colonne is not None,
            "colonne_usate": {k: v for k, v in campi.items() if colonne and v in colonne},
            "colonne_mancanti": [k for k, v in campi.items() if not colonne or v not in colonne],
            "attese": [{"nome": k, "descrizione": f"→ {v} (in archivio)", "sinonimi": [v]} for k, v in campi.items()],
        }
    return stato
