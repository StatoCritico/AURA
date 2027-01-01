"""BIM → Verifica progetto → Qualità (progettazione/aura_bim_informativa.md): che cosa dicono i controlli già fatti sui modelli di una sede.

Non controlla niente da sé: legge le verifiche (bim_verifiche) e le segnalazioni. Per ogni modello e per ogni controllo dà il numero dei problemi
con la verifica da cui viene, quando è stata fatta e su quale versione. Non c'è un voto unico: numeri di natura diversa non si sommano.

- «mai»: nessuna versione del modello è stata controllata. Il valore è None, non zero.
- «vecchio»: controllata una versione precedente, non l'ultima pronta.
- «fatto», «errore» (l'ultimo tentativo sull'ultima versione non è riuscito e non ce n'è uno buono), «in_corso».

- «niente»: il controllo è stato fatto ma nel modello non c'era nulla che riguardasse. Anche qui il valore è None: zero direbbe «a posto».

Una verifica su più modelli insieme si divide fra loro guardando gli esiti."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import or_, select

from common.bim import avvisi as AV
from common.bim import codici_controllo as CC
from common.bim import coordinamento as C
from common.bim import ids as I
from common.bim import ontologia as O
from common.bim import verifiche as V
from common.bim.automazioni import CONTROLLO_ONTOLOGIA
from common.bim.modelli import ERRORE, IN_CODA, IN_CORSO, PRONTO, BimEsitoStato, BimModello, BimSegnalazione, BimVerifica, BimVersione, adesso
from common.bim.modelli_coordinamento import BimMatrice, BimMatriceProva

ONTOLOGIA, IDS, CODICI, CLASH = "ontologia", "ids", "codici", "interferenze"
CONTROLLI = {ONTOLOGIA: "Dati mancanti (ontologia)", IDS: "IDS non rispettati", CODICI: "Codici da correggere", CLASH: "Interferenze da guardare"}
MAI, VECCHIO, FATTO, FALLITO, ATTESA, NIENTE = "mai", "vecchio", "fatto", "errore", "in_corso", "niente"
STATI = {MAI: "Mai controllato", VECCHIO: "Da ripetere", FATTO: "Controllato", FALLITO: "Non riuscito", ATTESA: "In corso", NIENTE: "Niente da controllare"}
MAX_VERSIONI = 6  # dell'andamento, dalla più recente
MAX_LETTE = 400  # verifiche di cui si aprono gli esiti in una richiesta: oltre, l'andamento più vecchio non si calcola


def tipo_controllo(v: Any) -> str | None:
    """A quale controllo appartiene una verifica; None per confronti e ricontrolli."""
    p = v.parametri or {}
    if v.tipo == "dati":
        return {CONTROLLO_ONTOLOGIA: ONTOLOGIA, CC.CONTROLLO: CODICI}.get(p.get("controllo"))
    return {"ids": IDS, "clash": CLASH}.get(v.tipo)


def serie(v: Any, coppie: dict[str, str], modello_di: dict[str, str]) -> str:
    """Verifiche con la stessa serie sono lo stesso controllo ripetuto: vale l'ultima. [coppie]: verifica → coppia di una matrice; [modello_di]:
    versione → modello: senza matrice, «A con B» e «A con C» sono due controlli."""
    p, tipo = v.parametri or {}, tipo_controllo(v)
    if tipo == IDS:
        return f"ids:{p.get('ids') or (v.riepilogo or {}).get('titolo') or v.titolo}"
    if tipo == CLASH:
        return f"matrice:{coppie[v.id]}" if v.id in coppie else f"clash:{[modello_di.get(x, x) for x in v.versioni]}:{C._firma(p)}"
    return tipo or ""


def valore(tipo: str, v: Any, versione: str, esiti: list[dict[str, Any]] | None, chiusi: set[str]) -> dict[str, Any]:
    """{valore, chiavi, almeno, note, vuoto} di una verifica finita per una delle sue versioni. [esiti]: None se bastano i numeri del riepilogo;
    [chiusi]: chiavi degli esiti già guardati (accettati, ignorati, risolti). `almeno`: la verifica si è fermata al massimo di esiti; `vuoto`: non ha controllato nessun elemento."""
    r, note = v.riepilogo or {}, []
    sola = len(set(v.versioni)) == 1
    almeno = False
    if tipo == ONTOLOGIA:
        n = r.get("mancanze") or 0
        if x := r.get("non_coperti"):
            note.append(("1 elemento di una classe" if x == 1 else f"{x} elementi di classi") + " che l'ontologia non descrive: non controllat" + ("o" if x == 1 else "i"))
        return {"valore": n, "chiavi": None, "almeno": False, "note": note, "vuoto": r.get("coperti") == 0}
    if tipo == IDS:
        specifiche = r.get("specifiche") or []
        if sola or not specifiche:
            falliti = {s["nome"] for s in specifiche if s.get("esito") == "non_superata"}
        else:
            # di una verifica su più modelli si attribuiscono a ognuno le specifiche con un suo elemento che non va
            falliti = {e.get("specifica") for e in esiti or [] if e.get("versione") == versione}
            if senza := r.get("senza_elemento"):
                note.append("Specifiche non superate da tutti i modelli insieme: " + ", ".join(senza[:5]))
                falliti |= set(senza)
        if saltate := I.saltate(r):
            note.append(("1 specifica non eseguita: " if len(saltate) == 1 else f"{len(saltate)} specifiche non eseguite: ") + ", ".join(saltate[:5]))
        return {"valore": len(falliti), "chiavi": None, "almeno": bool(r.get("troncato")) and not sola, "note": note,
                "vuoto": bool(specifiche) and all(s.get("esito") in ("non_eseguita", "non_applicabile") for s in specifiche)}  # fmt: skip
    if tipo == CODICI:
        if sola:
            n = r.get("da_correggere") or 0
        else:
            n, almeno = len({(e.get("guid"), e.get("id")) for e in esiti or [] if e.get("versione") == versione}), bool(r.get("troncato"))
        if r.get("avviso"):
            note.append(r["avviso"])
        return {"valore": n, "chiavi": None, "almeno": almeno, "note": note, "vuoto": r.get("elementi") == 0}
    i = v.versioni.index(versione)
    aperte = {e["chiave"] for e in esiti or [] if e["chiave"] not in chiusi and any((e.get(x) or {}).get("modello") == i for x in ("a", "b"))}
    if r.get("parziale"):
        note.append("Controllati solo gli elementi cambiati")
    return {"valore": len(aperte), "chiavi": aperte, "almeno": bool(r.get("troncato")), "note": note}


def scelta(elenco: list[Any]) -> Any | None:
    """La verifica che vale fra quelle della stessa serie sulla stessa versione, dalla più recente: l'ultima finita, meglio se completa (una fatta
    solo sugli elementi cambiati dice meno)."""
    finite = [v for v in elenco if v.stato == PRONTO]
    return next((v for v in finite if not (v.riepilogo or {}).get("parziale")), finite[0] if finite else None)


def servono_esiti(tipo: str, v: Any) -> bool:
    return tipo == CLASH or (tipo in (IDS, CODICI) and len(set(v.versioni)) > 1)


def riunisci(tipo: str, parti: list[tuple[Any, dict[str, Any]]]) -> dict[str, Any]:
    """Un solo numero dalle ultime verifiche di ogni serie (IDS diversi, coppie di una matrice). La stessa interferenza trovata da due coppie si
    conta una volta. [parti]: (verifica, valore)."""
    chiavi = [x["chiavi"] for _, x in parti if x["chiavi"] is not None]
    n = len(set().union(*chiavi)) if chiavi else sum(x["valore"] for _, x in parti)
    date_ = [v.finita_il for v, _ in parti if v.finita_il]
    if parti and all(x.get("vuoto") for _, x in parti):
        n = None
    return {"valore": n, "almeno": any(x["almeno"] for _, x in parti), "note": list(dict.fromkeys(t for _, x in parti for t in x["note"])),
            "data": min(date_).isoformat() if date_ else None,  # il numero è aggiornato quanto il controllo più vecchio che lo compone
            "verifiche": [{"id": v.id, "titolo": v.titolo, "data": v.finita_il.isoformat() if v.finita_il else None, "valore": x["valore"], "modelli": len(set(v.versioni))}
                          for v, x in sorted(parti, key=lambda p: (-p[1]["valore"], p[0].titolo))]}  # fmt: skip


def controllo(tipo: str, versioni: list[BimVersione], per_versione: dict[str, dict[str, list[Any]]], valori: dict[tuple[str, str], dict[str, Any]]) -> dict[str, Any]:
    """Il quadro di un controllo per un modello. [versioni]: le pronte, dalla più recente; [per_versione]: versione → serie → verifiche dalla più
    recente; [valori]: (verifica, versione) → valore, per quelle lette."""
    andamento = []
    for v in versioni:
        serie_ = per_versione.get(v.id) or {}
        parti = []
        intero = True
        for elenco in serie_.values():
            if (x := scelta(elenco)) is not None:
                if (x.id, v.id) in valori:
                    parti.append((x, valori[(x.id, v.id)]))
                else:
                    intero = False
        if parti and intero:
            andamento.append({"versione": v.id, "numero": v.numero, **riunisci(tipo, parti)})
    fuori: dict[str, Any] = {"stato": MAI, "valore": None, "data": None, "numero": None, "almeno": False, "note": [], "verifiche": [], "errore": None}
    if not versioni:
        return {**fuori, "andamento": []}
    ultime = [elenco[0] for elenco in (per_versione.get(versioni[0].id) or {}).values()]
    if andamento:
        a = andamento[0]
        fuori |= {k: a[k] for k in ("valore", "data", "numero", "almeno", "note", "verifiche")}
        fuori["stato"] = VECCHIO if a["versione"] != versioni[0].id else NIENTE if a["valore"] is None else FATTO
    if rotte := [v for v in ultime if v.stato == ERRORE]:
        fuori["errore"] = rotte[0].errore or "Il controllo non è riuscito"
        if fuori["stato"] not in (FATTO, NIENTE):
            fuori["stato"] = FALLITO
    if any(v.stato in (IN_CODA, IN_CORSO) for v in ultime):
        fuori["stato"] = ATTESA
    return {**fuori, "andamento": [{k: a[k] for k in ("numero", "valore", "data", "almeno")} for a in andamento]}


# --- database ----------------------------------------------------------------------------------------------------------


@dataclass
class Fatte:
    righe: list[BimVerifica]  # dalla più recente, senza esiti
    coppie: dict[str, str]  # verifica → coppia di una matrice
    modello_di: dict[str, str]  # versione → modello, anche di altre sedi
    ids: dict[str, str | None]  # IDS dell'archivio di adesso → impronta delle sue specifiche

    def serie(self, v: BimVerifica) -> str:
        return serie(v, self.coppie, self.modello_di)

    def cambiato(self, v: BimVerifica) -> bool:
        """L'IDS ha specifiche diverse da quelle della verifica."""
        p = v.parametri or {}
        return p.get("ids") in self.ids and p.get("impronta") != self.ids[p["ids"]]


async def _ids_di_adesso(db, ente_id: str) -> dict[str, str | None]:
    fuori: dict[str, str | None] = {}
    for x in (await db.scalars(select(I.BimIds.id).where(I.BimIds.ente_id == ente_id, I.BimIds.eliminato_il.is_(None)))).all():
        v = await I.ultima_versione(db, x)
        fuori[x] = (v.riassunto or {}).get("impronta") if v is not None else None
    try:
        dati, _ = await I.dall_ontologia(db, ente_id)
        fuori[I.ONTOLOGIA] = I.impronta(await asyncio.to_thread(I.leggi, dati))
    except I.IdsNonValido:
        pass
    return fuori


async def _verifiche(db, ente_id: str, versioni: set[str], utente: str) -> Fatte:
    """Le verifiche che toccano le [versioni]. Fuori quelle delle matrici personali degli altri (come nell'elenco delle verifiche), delle coppie
    tolte da una matrice e degli IDS tolti dall'archivio: non sono più controlli dell'ente."""
    nascoste = select(BimMatriceProva.verifica_id).join(BimMatrice, BimMatrice.id == BimMatriceProva.matrice_id).where(
        BimMatrice.condivisa.is_(False), BimMatrice.creato_da != utente)  # fmt: skip
    q = select(BimVerifica.id, BimVerifica.versioni).where(BimVerifica.ente_id == ente_id, BimVerifica.eliminato_il.is_(None), BimVerifica.tipo.in_(("clash", "ids", "dati")),
                                                           BimVerifica.id.not_in(nascoste))  # fmt: skip
    ids = [i for i, vv in (await db.execute(q)).all() if versioni.intersection(vv or [])]
    righe: list[BimVerifica] = []
    coppie: dict[str, str] = {}
    for n in range(0, len(ids), 500):
        blocco = ids[n : n + 500]
        righe += (await db.scalars(select(BimVerifica).where(BimVerifica.id.in_(blocco)))).all()
        q = select(BimMatriceProva.verifica_id, BimMatriceProva.matrice_id, BimMatriceProva.coppia).where(BimMatriceProva.verifica_id.in_(blocco))
        coppie |= {v: f"{m}:{c}" for v, m, c in (await db.execute(q)).all()}
    ids_ = await _ids_di_adesso(db, ente_id)
    vive = {f"{m}:{c['id']}" for m, dati in (await db.execute(select(BimMatrice.id, BimMatrice.dati).where(
        BimMatrice.id.in_({x.split(":")[0] for x in coppie.values()}), BimMatrice.eliminato_il.is_(None)))).all() for c in dati.get("coppie") or []} if coppie else set()  # fmt: skip
    righe = [v for v in righe if (v.id not in coppie or coppie[v.id] in vive) and ((x := (v.parametri or {}).get("ids")) is None or v.tipo != "ids" or x in ids_)]
    righe.sort(key=lambda v: (v.finita_il or v.creato_il, v.creato_il, v.id), reverse=True)
    citate = {x for v in righe for x in v.versioni}
    modello_di = dict((await db.execute(select(BimVersione.id, BimVersione.modello_id).where(BimVersione.id.in_(citate)))).all()) if citate else {}
    return Fatte(righe, coppie, modello_di, ids_)


async def _esiti(db, ids: list[str]) -> dict[str, tuple[list[dict[str, Any]], set[str]]]:
    """verifica → (esiti, chiavi già guardate)."""
    fuori: dict[str, tuple[list[dict[str, Any]], set[str]]] = {}
    for n in range(0, len(ids), 20):  # poche alla volta: gli esiti possono essere grandi
        blocco = ids[n : n + 20]
        chiusi: dict[str, set[str]] = {}
        for v, k in (await db.execute(select(BimEsitoStato.verifica_id, BimEsitoStato.chiave).where(BimEsitoStato.verifica_id.in_(blocco), BimEsitoStato.stato != "nuovo"))).all():
            chiusi.setdefault(v, set()).add(k)
        testi = (await db.execute(select(BimVerifica.id, BimVerifica.esiti).where(BimVerifica.id.in_(blocco)))).all()
        for v, t in testi:
            fuori[v] = (await asyncio.to_thread(V.decomprimi, t), chiusi.get(v, set()))
    return fuori


async def modelli_sede(db, ente_id: str, sede_id: int) -> list[tuple[BimModello, list[BimVersione]]]:
    """I modelli della sede, ognuno con le versioni dalla più recente (anche quelle non pronte)."""
    modelli = (await db.scalars(select(BimModello).where(BimModello.ente_id == ente_id, BimModello.sede_id == sede_id, BimModello.eliminato_il.is_(None))
                                .order_by(BimModello.titolo, BimModello.id))).all()  # fmt: skip
    per: dict[str, list[BimVersione]] = {m.id: [] for m in modelli}
    if modelli:
        for v in (await db.scalars(select(BimVersione).where(BimVersione.modello_id.in_(per)).order_by(BimVersione.numero.desc()))).all():
            per[v.modello_id].append(v)
    return [(m, per[m.id]) for m in modelli]


async def quadro(db, ente_id: str, sede_id: int, utente: str) -> dict[str, Any]:
    """Ogni modello della sede con i suoi controlli e le segnalazioni aperte."""
    modelli = await modelli_sede(db, ente_id, sede_id)
    pronte = {m.id: [v for v in vv if v.stato == PRONTO][:MAX_VERSIONI] for m, vv in modelli}
    ordine = {v.id: i for vv in pronte.values() for i, v in enumerate(vv)}  # 0 = l'ultima
    fatte = await _verifiche(db, ente_id, set(ordine), utente) if ordine else Fatte([], {}, {}, {})
    # controllo → versione → serie → verifiche dalla più recente
    per: dict[str, dict[str, dict[str, list[BimVerifica]]]] = {t: {} for t in CONTROLLI}
    for x in fatte.righe:
        if (t := tipo_controllo(x)) is not None:
            for v in set(x.versioni) & ordine.keys():
                per[t].setdefault(v, {}).setdefault(fatte.serie(x), []).append(x)
    # di ogni serie serve l'ultima finita; gli esiti si aprono dalle versioni più recenti
    servono = [(ordine[v], t, v, x) for t, vv in per.items() for v, ss in vv.items() for elenco in ss.values()
               if (x := scelta(elenco)) is not None]  # fmt: skip
    servono.sort(key=lambda s: s[0])
    da_aprire = list(dict.fromkeys(x.id for _, t, _, x in servono if servono_esiti(t, x)))
    aperte = await _esiti(db, da_aprire[:MAX_LETTE])
    valori = {(x.id, v): valore(t, x, v, *(aperte[x.id] if x.id in aperte else (None, set()))) for _, t, v, x in servono if x.id in aperte or not servono_esiti(t, x)}
    segnalazioni, senza_modello = await _segnalazioni(db, ente_id, sede_id, {v.id: m.id for m, vv in modelli for v in vv})
    cambiati = {x.id for x in fatte.righe if x.tipo == "ids" and fatte.cambiato(x)}
    fuori = []
    for m, vv in modelli:
        ultima = vv[0] if vv else None
        controlli = {t: controllo(t, pronte[m.id], per[t], valori) for t in CONTROLLI}
        if vecchi := [x["titolo"] for x in controlli[IDS]["verifiche"] if x["id"] in cambiati]:
            controlli[IDS]["note"] = ["Requisiti cambiati dopo il controllo: " + ", ".join(vecchi[:5]), *controlli[IDS]["note"]]
            if controlli[IDS]["stato"] in (FATTO, NIENTE):
                controlli[IDS]["stato"] = VECCHIO
        fuori.append({"id": m.id, "titolo": m.titolo, "disciplina": m.disciplina, "fase": m.fase,
                      "ultima_versione": {"id": ultima.id, "numero": ultima.numero, "stato": ultima.stato, "creato_il": ultima.creato_il.isoformat()} if ultima else None,
                      "ultima_pronta": {"id": pronte[m.id][0].id, "numero": pronte[m.id][0].numero} if pronte[m.id] else None,
                      "controlli": controlli, "segnalazioni": segnalazioni.get(m.id, 0)})  # fmt: skip
    return {"modelli": fuori, "segnalazioni_senza_modello": senza_modello, "andamento_parziale": len(da_aprire) > MAX_LETTE, "adesso": adesso().isoformat()}


async def _segnalazioni(db, ente_id: str, sede_id: int, modello_di: dict[str, str]) -> tuple[dict[str, int], int]:
    """(modello → segnalazioni aperte che lo riguardano, quelle della sede senza un modello). Una segnalazione su due modelli conta per
    tutti e due. Il numero è di adesso: non serve un controllo."""
    q = select(BimSegnalazione.versioni, BimSegnalazione.stato, BimSegnalazione.sede_id).where(BimSegnalazione.ente_id == ente_id, BimSegnalazione.eliminato_il.is_(None))
    per: dict[str, int] = {}
    senza = 0
    for versioni, stato, sede in (await db.execute(q)).all():
        if AV.chiusa(stato):
            continue
        suoi = {modello_di[v] for v in versioni or [] if isinstance(v, str) and v in modello_di}
        for m in suoi:
            per[m] = per.get(m, 0) + 1
        senza += not suoi and sede == sede_id
    return per, senza


# --- controlli che mancano -------------------------------------------------------------------------------------------------


async def possibili(db, ente_id: str, sede_id: int, utente: str) -> dict[str, Any]:
    """Che cosa si può mettere in coda: IDS dell'archivio, matrici della sede, e perché un controllo non si può fare."""
    impedimenti = {}
    if not (await O.carica(db, ente_id)).classi:
        impedimenti[ONTOLOGIA] = "L'ontologia dell'ente è vuota: BIM → Configurazione → Ontologia"
    try:
        await CC.configurazione_usabile(db, ente_id)
    except CC.SenzaFormati as e:
        impedimenti[CODICI] = str(e)
    ids = [{"id": x.id, "titolo": x.titolo} for x in
           (await db.scalars(select(I.BimIds).where(I.BimIds.ente_id == ente_id, I.BimIds.eliminato_il.is_(None)).order_by(I.BimIds.titolo))).all()]  # fmt: skip
    try:
        await I.dall_ontologia(db, ente_id)
        ids.insert(0, {"id": I.ONTOLOGIA, "titolo": I.TITOLO_ONTOLOGIA})
    except I.IdsNonValido:
        pass
    q = select(BimMatrice).where(BimMatrice.ente_id == ente_id, BimMatrice.eliminato_il.is_(None), or_(BimMatrice.sede_id == sede_id, BimMatrice.sede_id.is_(None)),
                                 or_(BimMatrice.condivisa.is_(True), BimMatrice.creato_da == utente))  # fmt: skip
    matrici = [{"id": m.id, "titolo": m.titolo, "coppie": len(m.dati.get("coppie") or [])} for m in (await db.scalars(q.order_by(BimMatrice.titolo))).all()]
    if not ids:
        impedimenti[IDS] = "Nessun IDS nell'archivio: BIM → Verifica progetto → IDS"
    if not matrici:
        impedimenti[CLASH] = "Nessuna matrice di interferenze per questa sede: BIM → Verifica progetto → Gruppi e matrici"
    return {"ids": ids, "matrici": matrici, "impedimenti": impedimenti}


async def metti_in_coda(db, *, ente_id: str, sede_id: int, utente: str, modelli: list[str] | None, controlli: Iterable[str], ids: list[str],
                        matrici: list[str], rifai: bool = False) -> dict[str, Any]:  # fmt: skip
    """I controlli che mancano sull'ultima versione pronta di ogni modello: niente di già fatto o già in coda. Con [rifai]
    si ripetono anche quelli fatti (l'ontologia o i formati dei codici possono essere cambiati), mai quelli in coda. Senza commit.
    {verifiche: [id], saltati: [{modello, controllo, motivo}]}."""
    tutti = [(m, next((v for v in vv if v.stato == PRONTO), None)) for m, vv in await modelli_sede(db, ente_id, sede_id)]
    scelti = [(m, v) for m, v in tutti if modelli is None or m.id in modelli]
    saltati = [{"modello": m.titolo, "controllo": None, "motivo": "nessuna versione pronta"} for m, v in scelti if v is None]
    scelti = [(m, v) for m, v in scelti if v is not None]
    prima = await _verifiche(db, ente_id, {v.id for _, v in scelti}, utente)
    validi = (IN_CODA, IN_CORSO) if rifai else (IN_CODA, IN_CORSO, PRONTO)
    fatti = {(v, prima.serie(x)) for x in prima.righe if x.stato in validi and tipo_controllo(x) and not (x.tipo == "ids" and prima.cambiato(x)) for v in x.versioni}
    nuove: list[str] = []
    controlli = list(dict.fromkeys(controlli))
    if CODICI in controlli:
        await CC.configurazione_usabile(db, ente_id)
    if ONTOLOGIA in controlli and not (await O.carica(db, ente_id)).classi:
        raise V.VerificaNonValida("L'ontologia dell'ente è vuota: aggiungere o importare le classi")
    if IDS in controlli and not ids:
        raise V.VerificaNonValida("Scegliere almeno un IDS")
    if CLASH in controlli and not matrici:
        raise V.VerificaNonValida("Scegliere almeno una matrice di interferenze")

    def fatto(m: BimModello, tipo: str) -> None:
        saltati.append({"modello": m.titolo, "controllo": tipo, "motivo": "già controllato o già in coda"})

    for m, v in scelti:
        if ONTOLOGIA in controlli:
            if (v.id, ONTOLOGIA) in fatti:
                fatto(m, ONTOLOGIA)
            else:
                nuove.append(await _ontologia(db, ente_id, m, v, utente))
        if CODICI in controlli:
            if (v.id, CODICI) in fatti:
                fatto(m, CODICI)
            else:
                r = await CC.nuova_verifica(db, ente_id=ente_id, sede_id=sede_id, scelti=[(m, v)], stato=IN_CODA, creato_da=utente)
                db.add(r)
                nuove.append(r.id)
        for i in ids if IDS in controlli else ():
            if (v.id, f"ids:{i}") in fatti:
                fatto(m, IDS)
            else:
                nuove.append(await I.avvia(db, ente_id=ente_id, ids_id=i, versioni=[v.id], sede_id=sede_id, creato_da=utente))
    if CLASH in controlli and scelti:
        q = select(BimMatrice).where(BimMatrice.id.in_(matrici), BimMatrice.ente_id == ente_id, BimMatrice.eliminato_il.is_(None),
                                     or_(BimMatrice.condivisa.is_(True), BimMatrice.creato_da == utente))  # fmt: skip
        trovate = {x.id: x for x in (await db.scalars(q)).all()}
        if set(matrici) - trovate.keys():
            raise V.VerificaNonValida("Una matrice scelta non c'è più")
        for x in trovate.values():
            presi, altri = await _matrice(db, ente_id, x, [v.id for _, v in scelti], validi, utente)
            nuove += presi
            saltati += altri
    return {"verifiche": nuove, "saltati": saltati}


async def _matrice(db, ente_id: str, m: BimMatrice, versioni: list[str], validi: tuple[str, ...], utente: str) -> tuple[list[str], list[dict[str, Any]]]:
    """Le coppie di una matrice che nessuno ha ancora provato su tutte le versioni di adesso."""
    solo, saltati = [], []
    prove = await C.prove(db, m.id)
    gruppi = await C._gruppi(db, ente_id, [c[k] for c in m.dati.get("coppie") or [] for k in ("a", "b")])
    pronte = await C.ultime_pronte(db, ente_id, [x for g in gruppi.values() for x in g.dati.get("modelli") or []])
    for c in m.dati.get("coppie") or []:
        suoi = {x for k in ("a", "b") if c[k] in gruppi for x in gruppi[c[k]].dati.get("modelli") or []}
        attese = {pronte[x].id for x in suoi if x in pronte}
        if any(v.stato in validi and set(v.versioni) == attese and not (v.riepilogo or {}).get("parziale") for _, v in prove.get(c["id"], [])):
            saltati.append({"modello": m.titolo, "controllo": CLASH, "motivo": "coppia già controllata o già in coda"})
        else:
            solo.append(c["id"])
    if not solo:
        return [], saltati
    nuove, altre = await C.prepara_matrice(db, ente_id=ente_id, matrice=m, versioni=versioni, solo=solo, creato_da=utente)
    return nuove, saltati + [{"modello": f"{m.titolo}: {x['nome']}", "controllo": CLASH, "motivo": x["motivo"]} for x in altre]


async def _ontologia(db, ente_id: str, m: BimModello, v: BimVersione, utente: str) -> str:
    """Come il passo «ontologia» delle automazioni (common/bim/automazioni.py)."""
    parametri: dict[str, Any] = {"controllo": CONTROLLO_ONTOLOGIA, "modelli": [m.id]}
    if r := await I.precedente_di(db, ente_id, "dati", parametri):
        parametri["riprende"] = r
    x = BimVerifica(id=str(uuid.uuid4()), ente_id=ente_id, tipo="dati", titolo=f"Ontologia: {m.titolo} (v{v.numero})"[:255], sede_id=m.sede_id, versioni=[v.id],
                    parametri=parametri, stato=IN_CODA, creato_da=utente, creato_il=adesso())  # fmt: skip
    db.add(x)
    await db.flush()
    return x.id
