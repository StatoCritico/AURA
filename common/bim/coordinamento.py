"""BIM → Verifica progetto: gruppi di elementi, matrici, solo ciò che è cambiato, ricontrollo (progettazione/aura_bim_2.md).

Un gruppo dice i MODELLI, non le versioni: quando si usa si prende l'ultima versione pronta di ognuno. I filtri sono quelli
di Esplora. Una matrice è un elenco di coppie di gruppi: «Controlla tutto» mette in coda una bim_verifica per coppia.

Dove si risolvono i filtri: nel worker, dall'indice degli elementi, negli id degli elementi della versione. Al servizio vanno
in un file a parte della richiesta («elementi»), non nel campo `parametri`, che ha un limite di 1 MB: con un modello da
300.000 elementi l'elenco è di 2-3 MB. Gli id, a differenza dei GUID, ci sono sempre e non si ripetono.

Solo ciò che è cambiato: si provano le coppie con almeno un elemento aggiunto o modificato (spostato, girato, di forma o di
proprietà diverse: bim/src/server/confronto.js). Se il controllo precedente è proprio sulle versioni di prima e con gli stessi
criteri, le sue interferenze fra elementi rimasti uguali si riportano (`riportata`), e il risultato vale come un controllo
completo; altrimenti il risultato è `parziale` e lo si dice.

Ricontrollo: una verifica di tipo «ricontrollo» che riprova sulle ultime versioni solo le coppie di elementi indicate."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import undefer

from common.bim import archivio as A
from common.bim import esplora as E
from common.bim import raggruppa as R
from common.bim import verifiche as V
from common.bim.modelli import IN_CODA, IN_CORSO, PRONTO, BimEsitoStato, BimModello, BimSegnalazione, BimVerifica, BimVersione, adesso, copia_stati
from common.bim.modelli_coordinamento import RICONTROLLO, BimGruppo, BimMatrice, BimMatriceProva, BimRicontrollo

log = logging.getLogger("common.bim.coordinamento")

MAX_MODELLI = 20  # file .frag in una richiesta al servizio
MAX_COPPIE = 200  # coppie di una matrice
MAX_RICONTROLLO = 5000  # interferenze di un ricontrollo
MAX_DESCRIZIONE = 18_000  # la descrizione di una segnalazione si modifica fino a 20.000 caratteri
CRITERI = ("tipo", "tolleranza_mm", "distanza_mm")
# entrano nel controllo solo se un filtro per classe le nomina (come in bim/src/server/clash.js)
SENZA_MATERIA = {"ifcspace", "ifcopeningelement", "ifcopeningstandardcase", "ifcvirtualelement", "ifcspatialzone", "ifcvoidingfeature",
                 "ifcexternalspatialelement"}  # fmt: skip

_Elementi = Callable[[Path], Iterable[tuple[dict, dict]]]


def _scorri(percorso: Path) -> Iterable[tuple[dict, dict]]:
    """L'indice un elemento alla volta, senza tenerlo in memoria."""
    return A.CacheIndici(0).elementi(percorso)


# --- gruppi --------------------------------------------------------------------------------------------


def prova_gruppo(filtri: list[dict], modo: str = "tutti") -> Callable[[dict, dict], bool]:
    """(elemento, piani) → vero se l'elemento è nel gruppo. Locali, aperture ed elementi virtuali solo se nominati."""
    prova = E.filtro(filtri, modo)
    nomina = [E.filtro([f]) for f in filtri if f.get("campo") == "classe" and f.get("op", "=") in ("=", "contiene")]

    def dentro(e: dict, piani: dict) -> bool:
        if not prova(e, piani):
            return False
        return str(e.get("classe") or "").lower() not in SENZA_MATERIA or any(n(e, piani) for n in nomina)

    return dentro


def _con_piani(elementi: Iterable[tuple[dict, dict]]) -> Iterable[tuple[dict, dict]]:
    """(elemento, nomi dei piani)."""
    piani, di = {}, None
    for testata, e in elementi:
        if di is not testata or not piani:
            piani, di = E._piani(testata), testata
        yield e, piani


def anteprima(sorgenti: list[tuple[str, Iterable[tuple[dict, dict]]]], filtri: list[dict], modo: str) -> dict[str, Any]:
    """Quanti elementi prende un gruppo: per versione e per classe, con qualche esempio."""
    dentro = prova_gruppo(filtri, modo)
    per_versione: dict[str, int] = {}
    classi: Counter[str] = Counter()
    geometria, esempi = 0, []
    for versione, elementi in sorgenti:
        n = 0
        for e, piani in _con_piani(elementi):
            if not dentro(e, piani):
                continue
            n += 1
            classi[str(e.get("classe"))] += 1
            geometria += e.get("box") is not None
            if len(esempi) < 20:
                esempi.append({"versione": versione, "guid": e.get("guid"), "classe": e.get("classe"), "nome": e.get("nome"),
                               "piano": next(iter(E.valori(e, "piano", piani)), None)})  # fmt: skip
        per_versione[versione] = n
    return {"totale": sum(per_versione.values()), "con_geometria": geometria, "versioni": per_versione,
            "classi": [{"classe": c, "conteggio": n} for c, n in classi.most_common(50)], "esempi": esempi}  # fmt: skip


async def ultime_pronte(db, ente_id: str, modelli: Iterable[str]) -> dict[str, BimVersione]:
    """modello → la sua ultima versione pronta. Chi manca è eliminato o non ha versioni pronte."""
    ids = list(dict.fromkeys(modelli))
    if not ids:
        return {}
    q = select(BimVersione).join(BimModello, BimModello.id == BimVersione.modello_id).where(
        BimVersione.modello_id.in_(ids), BimVersione.ente_id == ente_id, BimVersione.stato == PRONTO, BimModello.ente_id == ente_id,
        BimModello.eliminato_il.is_(None))  # fmt: skip
    return {v.modello_id: v for v in (await db.scalars(q.order_by(BimVersione.numero))).all()}


# --- parametri di una verifica ----------------------------------------------------------------------------


def parametri_servizio(p: dict[str, Any]) -> dict[str, Any]:
    """Solo ciò che il servizio conosce."""
    fuori = {k: p[k] for k in ("tipo", "tolleranza_mm", "distanza_mm", "massimo", "escludi_stesso_elemento") if k in p}
    if p.get("gruppi"):
        fuori["gruppi"] = {n: {"modelli": g["modelli"], "filtro": g.get("filtro") or {}} for n, g in p["gruppi"].items()}
    return fuori


def _firma(p: dict[str, Any]) -> str:
    """Che cosa si controlla e come: due verifiche con la stessa firma sono confrontabili."""
    gruppi = {n: {"modelli": sorted(g.get("modelli") or []), "filtri": g.get("filtri") or [], "modo": g.get("modo") or "tutti",
                  "filtro": g.get("filtro") or {}} for n, g in (p.get("gruppi") or {}).items()}  # fmt: skip
    return json.dumps([gruppi, *[p.get(k) for k in CRITERI], p.get("escludi_stesso_elemento", True)], sort_keys=True, ensure_ascii=False)


def continua(prima: BimVerifica | None, parametri: dict[str, Any], versioni: list[str]) -> bool:
    """Vero se [prima] è un controllo completo, con gli stessi criteri, proprio delle versioni da cui si guardano i cambiamenti."""
    if prima is None or prima.stato != PRONTO or (prima.riepilogo or {}).get("parziale") or len(prima.versioni) != len(versioni):
        return False
    da = parametri.get("cambiate_da") or {}
    return all(p == n or da.get(n) == p for p, n in zip(prima.versioni, versioni, strict=True)) and _firma(prima.parametri or {}) == _firma(parametri)


# --- matrici ------------------------------------------------------------------------------------------------


async def _gruppi(db, ente_id: str, ids: Iterable[str]) -> dict[str, BimGruppo]:
    q = select(BimGruppo).where(BimGruppo.ente_id == ente_id, BimGruppo.id.in_(set(ids)), BimGruppo.eliminato_il.is_(None))
    return {g.id: g for g in (await db.scalars(q)).all()}


async def prove(db, matrice_id: str) -> dict[str, list[tuple[BimMatriceProva, BimVerifica]]]:
    """Le verifiche fatte per ogni coppia della matrice, dalla più recente."""
    q = select(BimMatriceProva, BimVerifica).join(BimVerifica, BimVerifica.id == BimMatriceProva.verifica_id).where(
        BimMatriceProva.matrice_id == matrice_id, BimVerifica.eliminato_il.is_(None))  # fmt: skip
    per: dict[str, list] = {}
    for p, v in (await db.execute(q.order_by(BimMatriceProva.creato_il.desc()).limit(5000))).all():
        per.setdefault(p.coppia, []).append((p, v))
    return per


async def prepara_matrice(db, *, ente_id: str, matrice: BimMatrice, versioni: list[str] | None = None, cambiate_da: dict[str, str] | None = None,
                          dall_ultimo: bool = False, solo: list[str] | None = None, origine: str = "utente",
                          creato_da: str | None = None) -> tuple[list[str], list[dict[str, str]]]:  # fmt: skip
    """(id delle verifiche messe in coda, coppie saltate con il motivo), senza commit. Vedi avvia_matrice; in più:
    [dall_ultimo] solo gli elementi cambiati dall'ultimo controllo di ogni coppia, [solo] gli id delle coppie da controllare."""
    coppie = [c for c in matrice.dati.get("coppie") or [] if solo is None or c["id"] in solo]
    gruppi = await _gruppi(db, ente_id, [c[k] for c in coppie for k in ("a", "b")])
    pronte = await ultime_pronte(db, ente_id, [m for g in gruppi.values() for m in g.dati.get("modelli") or []])
    forzati: set[str] = set()
    if versioni is not None:
        q = select(BimVersione).join(BimModello, BimModello.id == BimVersione.modello_id).where(
            BimVersione.id.in_(set(versioni)), BimVersione.ente_id == ente_id, BimVersione.stato == PRONTO, BimModello.eliminato_il.is_(None))  # fmt: skip
        for v in (await db.scalars(q)).all():
            pronte[v.modello_id] = v
            forzati.add(v.modello_id)
    fatte = await prove(db, matrice.id)
    # versione → modello, anche per quelle dei controlli di prima
    vecchie = {x for c in coppie for _, v in fatte.get(c["id"], []) for x in v.versioni}
    modello_di = dict((await db.execute(select(BimVersione.id, BimVersione.modello_id).where(BimVersione.id.in_(vecchie)))).all()) if vecchie else {}
    ids, saltate = [], []
    for c in coppie:
        a, b = gruppi.get(c["a"]), gruppi.get(c["b"])
        nome = " / ".join(g.titolo if g else "gruppo eliminato" for g in (a, b))

        def salta(motivo: str, coppia=c, nome=nome) -> None:
            saltate.append({"coppia": coppia["id"], "nome": nome, "motivo": motivo})

        if a is None or b is None:
            salta("uno dei due gruppi è stato eliminato")
            continue
        modelli = list(dict.fromkeys([*(a.dati.get("modelli") or []), *(b.dati.get("modelli") or [])]))
        if versioni is not None and not forzati.intersection(modelli):
            salta("non riguarda i modelli indicati")
            continue
        usati = [m for m in modelli if m in pronte]
        vuoto = next((g.titolo for g in (a, b) if not any(m in pronte for m in g.dati.get("modelli") or [])), None)
        if vuoto is not None:
            salta(f"nessun modello del gruppo «{vuoto}» ha una versione pronta")
            continue
        if len(usati) > MAX_MODELLI:
            salta(f"troppi modelli insieme ({len(usati)}): al massimo {MAX_MODELLI}")
            continue
        scelte = [pronte[m].id for m in usati]
        lato = lambda g, posti=usati: {"modelli": [i for i, m in enumerate(posti) if m in (g.dati.get("modelli") or [])], "gruppo_id": g.id,  # noqa: E731
                                       "titolo": g.titolo, "filtri": g.dati.get("filtri") or [], "modo": g.dati.get("modo") or "tutti"}  # fmt: skip
        criteri = {k: c[k] if c.get(k) is not None else matrice.dati.get(k) for k in CRITERI}
        parametri = V.parametri_clash({**criteri, "gruppi": {"a": lato(a), "b": lato(b)}}, scelte)
        if mancano := len(modelli) - len(usati):
            parametri["modelli_mancanti"] = mancano
        parametri["matrice_id"], parametri["coppia"] = matrice.id, c["id"]

        finite = [v for _, v in fatte.get(c["id"], []) if v.stato == PRONTO]
        completa = next((v for v in finite if not (v.riepilogo or {}).get("parziale")), None)
        # le versioni degli stessi modelli nell'ultimo controllo completo
        prima = {modello_di.get(x): x for x in completa.versioni} if completa is not None else {}
        confrontabile = completa is not None and set(prima) == set(usati) and _firma(completa.parametri or {}) == _firma(parametri)
        if cambiate_da is not None or dall_ultimo:
            da = {v: cambiate_da[v] for v in scelte if v in (cambiate_da or {})}
            if confrontabile:
                # dalle versioni dell'ultimo controllo completo: così le interferenze rimaste uguali si possono riportare
                ultimo = {pronte[m].id: prima[m] for m in usati if prima[m] != pronte[m].id}
                da = ultimo if dall_ultimo or da else da
            if not da and (confrontabile or cambiate_da is not None):
                salta("niente di cambiato dall'ultimo controllo" if confrontabile else "non riguarda le versioni cambiate")
                continue
            if da:  # altrimenti è il primo controllo, o con criteri nuovi: si prova tutto
                parametri["cambiate_da"] = da
        senza = lambda p: {k: x for k, x in (p or {}).items() if k not in ("riprende", "riprende_anche")}  # noqa: E731
        if any(v.stato in (IN_CODA, IN_CORSO) and v.versioni == scelte and senza(v.parametri) == parametri for _, v in fatte.get(c["id"], [])):
            salta("già in coda")
            continue
        if finite:  # dall'ultimo controllo completo e dai parziali venuti dopo, dal più vecchio
            catena = [v.id for v in finite[: finite.index(completa) + 1 if completa is not None else None]]
            parametri["riprende"] = catena[-1]
            if anche := catena[:-1][:50]:
                parametri["riprende_anche"] = anche[::-1]
        v = BimVerifica(id=str(uuid.uuid4()), ente_id=ente_id, tipo="clash", titolo=f"{matrice.titolo}: {nome}"[:255], sede_id=matrice.sede_id,
                        versioni=scelte, parametri=parametri, stato=IN_CODA, creato_da=creato_da, creato_il=adesso())  # fmt: skip
        db.add(v)
        await db.flush()
        db.add(BimMatriceProva(verifica_id=v.id, matrice_id=matrice.id, coppia=c["id"], origine=origine[:20], creato_il=datetime.now()))
        ids.append(v.id)
    await db.flush()
    return ids, saltate


async def avvia_matrice(db, *, ente_id: str, matrice_id: str, versioni: list[str] | None = None, cambiate_da: dict[str, str] | None = None,
                        origine: str = "utente", creato_da: str | None = None) -> list[str]:  # fmt: skip
    """Mette in coda una verifica per ogni coppia della matrice, senza commit; gli id delle verifiche (vuoto se la matrice non
    c'è più o non c'è niente da fare). Si usa l'ultima versione pronta di ogni modello.

    [versioni]     id di versioni da usare al posto delle ultime; si controllano solo le coppie che riguardano i loro modelli.
    [cambiate_da]  {versione nuova: versione precedente}: solo gli elementi aggiunti o modificati. Se la coppia ha già un
                   controllo completo con gli stessi criteri si parte dalle versioni di quello, che possono essere più vecchie.
    Gli stati già dati agli esiti si riprendono dal controllo precedente della stessa coppia."""
    m = await db.scalar(select(BimMatrice).where(BimMatrice.id == matrice_id, BimMatrice.ente_id == ente_id, BimMatrice.eliminato_il.is_(None)))
    if m is None:
        return []
    return (await prepara_matrice(db, ente_id=ente_id, matrice=m, versioni=versioni, cambiate_da=cambiate_da, origine=origine, creato_da=creato_da))[0]


async def situazione(db, matrici: list[BimMatrice]) -> dict[str, dict[str, dict[str, Any]]]:
    """matrice → coppia → ultimo controllo finito e quello in corso, con i numeri da mostrare."""
    fuori: dict[str, dict[str, dict[str, Any]]] = {}
    mostrate: list[dict[str, Any]] = []
    for m in matrici:
        per = fuori[m.id] = {}
        for coppia, righe in (await prove(db, m.id)).items():
            ultima = righe[0][1]
            finita = next((v for _, v in righe if v.stato == PRONTO), None)
            d: dict[str, Any] = {"controlli": len(righe), "stato": ultima.stato, "errore": ultima.errore, "ultimo": None}
            if finita is not None:
                r = finita.riepilogo or {}
                d["ultimo"] = {"verifica_id": finita.id, "data": finita.finita_il.isoformat() if finita.finita_il else None, "trovati": r.get("trovati"),
                               "nuovi": r.get("nuovi", r.get("trovati")), "spariti": r.get("spariti"), "parziale": bool(r.get("parziale")),
                               "solo_cambiati": bool((finita.parametri or {}).get("cambiate_da")), "troncato": bool(r.get("troncato")),
                               "avvisi": r.get("avvisi") or [], "versioni": finita.versioni}  # fmt: skip
                mostrate.append(d["ultimo"])
            per[coppia] = d
    conti: dict[str, int] = {}
    ids = [u["verifica_id"] for u in mostrate]
    for i in range(0, len(ids), 500):
        q = select(BimEsitoStato.verifica_id, func.count()).where(BimEsitoStato.verifica_id.in_(ids[i : i + 500]), BimEsitoStato.stato != "nuovo")
        conti.update((await db.execute(q.group_by(BimEsitoStato.verifica_id))).all())
    for u in mostrate:
        u["da_guardare"] = max(0, (u["trovati"] or 0) - conti.get(u["verifica_id"], 0))
    return fuori


# --- esecuzione (worker) ---------------------------------------------------------------------------------------

_File = Callable[[BimVersione, str], Awaitable[Path]]


def selezione(parametri: dict[str, Any], indici: list[Path], cambi: list[dict[str, set] | None] | None, cercati: list[set[str]],
              elementi: _Elementi = _scorri) -> tuple[dict[str, Any] | None, list[dict[str, int]]]:  # fmt: skip
    """Il file «elementi» per il servizio (None se bastano i parametri) e, per ogni modello, guid → id degli elementi [cercati].
    [cambi]: per ogni modello {guid cambiati}, None se il modello è quello di prima."""
    lati = {}
    for nome, g in (parametri.get("gruppi") or {}).items():
        if g.get("filtri"):
            lati[nome] = (g["modelli"], prova_gruppo(g["filtri"], g.get("modo") or "tutti"))
    scelti: dict[str, list] = {n: [[] if i in modelli else None for i in range(len(indici))] for n, (modelli, _) in lati.items()}
    cambiati: list[list[int] | None] = [None] * len(indici)
    id_di: list[dict[str, int]] = [{} for _ in indici]
    for i, percorso in enumerate(indici):
        cambio = cambi[i] if cambi else None
        qui = [(scelti[n][i], prova) for n, (modelli, prova) in lati.items() if i in modelli]
        if not qui and cambio is None and not cercati[i]:
            continue
        nuovi, visti = set(), {}
        for e, piani in _con_piani(elementi(percorso)):
            id_, guid = e.get("id"), e.get("guid")
            for dove, prova in qui:
                if prova(e, piani):
                    dove.append(id_)
            if guid in cercati[i]:
                id_di[i].setdefault(guid, id_)
            if cambio is not None:
                # senza GUID, o con un GUID ripetuto, non si può sapere: si riprova
                if not guid or guid in cambio["cambiati"]:
                    nuovi.add(id_)
                elif guid in visti:
                    nuovi.update((id_, visti[guid]))
                if guid:
                    visti.setdefault(guid, id_)
        if cambio is not None:
            cambiati[i] = sorted(nuovi)
            cambio["presenti"] = set(visti)
    if not lati and not cambi:
        return None, id_di
    return {**scelti, **({"cambiati": cambiati} if cambi else {})}, id_di


def _riporta(prima: list[dict], cambi: list[dict[str, set] | None], id_di: list[dict[str, int]], trovate: set[str]) -> list[dict]:
    """Le interferenze di prima fra elementi rimasti uguali, con gli id della versione nuova."""
    fuori = []
    for e in prima:
        lati = {}
        for lato in ("a", "b"):
            x = e.get(lato) or {}
            i, guid = x.get("modello"), x.get("guid")
            if not isinstance(i, int) or not 0 <= i < len(cambi) or not guid:
                break
            if (c := cambi[i]) is not None:
                if guid in c["cambiati"] or guid not in id_di[i]:  # cambiato o tolto
                    break
                x = {**x, "id": id_di[i][guid]}
            lati[lato] = x
        if len(lati) == 2 and e["chiave"] not in trovate:
            fuori.append({**e, **lati, "riportata": True})
    return fuori


async def esegui_clash(v: BimVerifica, versioni: list[BimVersione], precedenti: dict[str, BimVersione], prima: BimVerifica | None,
                       cliente, file: _File) -> tuple[dict[str, Any], list[dict]]:  # fmt: skip
    """(riepilogo, esiti) di una verifica di interferenze. [precedenti]: id → versione, per `cambiate_da`; [prima]: la verifica
    ripresa, con gli esiti."""
    p = v.parametri or {}
    cambi: list[dict[str, set] | None] | None = None
    avvisi: list[str] = []
    if p.get("modelli_mancanti"):
        avvisi.append(f"{p['modelli_mancanti']} modelli dei gruppi non hanno una versione pronta: non sono nel controllo")
    if da := p.get("cambiate_da"):
        cambi = []
        for x in versioni:
            if (vecchia := da.get(x.id)) is None:
                cambi.append(None)
                continue
            if vecchia not in precedenti:
                raise V.VerificaNonValida("La versione precedente da cui guardare i cambiamenti non c'è più")
            r = await cliente.confronta(await file(precedenti[vecchia], A.INDICE), await file(x, A.INDICE))
            cambi.append({"cambiati": {e.get("guid") for k in ("aggiunti", "modificati") for e in r.get(k) or []}})
            avvisi += [a for a in (r.get("riepilogo") or {}).get("avvisi") or [] if a not in avvisi]
    seguito = cambi is not None and continua(prima, p, v.versioni)
    vecchi = await asyncio.to_thread(V.decomprimi, prima.esiti) if seguito else []
    cercati: list[set[str]] = [set() for _ in versioni]
    for e in vecchi:
        for lato in ("a", "b"):
            x = e.get(lato) or {}
            if isinstance(i := x.get("modello"), int) and 0 <= i < len(versioni) and cambi[i] is not None and x.get("guid"):
                cercati[i].add(x["guid"])
    serve = cambi is not None or any(g.get("filtri") for g in (p.get("gruppi") or {}).values())
    scelti = None
    id_di: list[dict[str, int]] = [{} for _ in versioni]
    if serve:
        indici = [await file(x, A.INDICE) for x in versioni]
        scelti, id_di = await asyncio.to_thread(selezione, p, indici, cambi, cercati)
    r = await cliente.clash([await file(x, A.FRAG) for x in versioni], parametri_servizio(p), scelti)
    esiti, riepilogo = list(r.get("esiti") or []), dict(r.get("riepilogo") or {})
    if cambi is not None:
        riepilogo["riprovate"] = len(esiti)
        if seguito:
            riportate = _riporta(vecchi, cambi, id_di, {e.get("chiave") for e in esiti})
            esiti = sorted([*esiti, *riportate], key=lambda e: (e.get("distanza_mm") or 0, str(e.get("chiave"))))
            riepilogo["riportate"], riepilogo["trovati"] = len(riportate), len(esiti)
            riepilogo["incerte"] = (riepilogo.get("incerte") or 0) + ((prima.riepilogo or {}).get("incerte") or 0)
            if (prima.riepilogo or {}).get("troncato"):
                riepilogo["troncato"] = True
                avvisi.append("Il controllo precedente si era fermato al massimo di esiti: qualche interferenza può mancare")
        else:
            riepilogo["parziale"] = True
    riepilogo["avvisi"] = [*(riepilogo.get("avvisi") or []), *avvisi]
    return riepilogo, esiti


async def riprendi(db, v: BimVerifica, prima: BimVerifica, chiavi: set[str], parziale: bool) -> dict[str, int]:
    """Stati, note e segnalazioni dal controllo precedente e, se dopo ce ne sono stati di parziali, anche da quelli."""
    conti = await copia_stati(db, v.id, prima, chiavi)
    note = {e["chiave"] for e in V.decomprimi(prima.esiti)}
    if anche := (v.parametri or {}).get("riprende_anche"):
        await db.flush()
        q = select(BimVerifica).options(undefer(BimVerifica.esiti)).where(BimVerifica.id.in_(anche), BimVerifica.ente_id == v.ente_id)
        altre = {x.id: x for x in (await db.scalars(q)).all()}
        adesso_ = {s.chiave: s for s in (await db.scalars(select(BimEsitoStato).where(BimEsitoStato.verifica_id == v.id))).all()}
        for id_ in anche:
            if id_ not in altre:
                continue
            note |= {e["chiave"] for e in V.decomprimi(altre[id_].esiti)}
            for s in (await db.scalars(select(BimEsitoStato).where(BimEsitoStato.verifica_id == id_))).all():
                if s.chiave in chiavi and (s.stato != "nuovo" or s.nota or s.segnalazione_id):
                    if (mio := adesso_.get(s.chiave)) is None:
                        db.add(mio := BimEsitoStato(verifica_id=v.id, chiave=s.chiave))
                        adesso_[s.chiave] = mio
                    mio.stato, mio.nota, mio.segnalazione_id, mio.modificato_da = s.stato, s.nota, s.segnalazione_id, s.modificato_da
        conti["nuovi"] = len(chiavi - note)
    # in un controllo parziale chi manca non è sparito: non è stato riprovato
    return {"nuovi": conti["nuovi"]} if parziale else conti


# --- ricontrollo -------------------------------------------------------------------------------------------------


async def interferenze_di(db, ente_id: str, segnalazione_id: str) -> list[tuple[BimVerifica, dict]]:
    """Le interferenze legate a una segnalazione, ognuna dalla verifica più recente in cui compare."""
    legami = (await db.execute(select(BimEsitoStato.verifica_id, BimEsitoStato.chiave).join(BimVerifica, BimVerifica.id == BimEsitoStato.verifica_id).where(
        BimEsitoStato.segnalazione_id == segnalazione_id, BimVerifica.ente_id == ente_id, BimVerifica.tipo == "clash")
        .order_by(BimVerifica.creato_il.desc(), BimVerifica.id))).all()  # fmt: skip
    mancano = {c for _, c in legami}
    per: dict[str, set[str]] = {}
    for verifica, chiave in legami:
        per.setdefault(verifica, set()).add(chiave)
    fuori = []
    for id_, chiavi in per.items():
        if not mancano:
            break
        if not (prese := chiavi & mancano):
            continue
        v = await db.scalar(select(BimVerifica).options(undefer(BimVerifica.esiti)).where(BimVerifica.id == id_))
        for e in await asyncio.to_thread(V.decomprimi, v.esiti):
            if e.get("chiave") in prese:
                fuori.append((v, e))
                mancano.discard(e["chiave"])
    return fuori


async def avvia_ricontrollo(db, *, ente_id: str, interferenze: list[tuple[BimVerifica, dict]], segnalazione: BimSegnalazione | None = None,
                            creato_da: str | None = None) -> BimVerifica:  # fmt: skip
    """Mette in coda il ricontrollo sulle ultime versioni pronte, senza commit."""
    if not interferenze:
        raise V.VerificaNonValida("Non ci sono interferenze da ricontrollare")
    if len(interferenze) > MAX_RICONTROLLO:
        raise V.VerificaNonValida(f"Troppe interferenze insieme: al massimo {MAX_RICONTROLLO}")
    vecchie = {x for v, _ in interferenze for x in v.versioni}
    righe = {x.id: x for x in (await db.scalars(select(BimVersione).where(BimVersione.id.in_(vecchie), BimVersione.ente_id == ente_id))).all()}
    pronte = await ultime_pronte(db, ente_id, [x.modello_id for x in righe.values()])
    versioni: list[str] = []
    modelli: dict[str, dict[str, Any]] = {}
    prove_: dict[str, dict[str, Any]] = {}
    for v, e in interferenze:
        coppia: dict[str, Any] = {"chiave": e["chiave"], "prima_mm": e.get("distanza_mm")}
        for lato in ("a", "b"):
            x = e.get(lato) or {}
            i = x.get("modello")
            vecchia = righe.get(v.versioni[i]) if isinstance(i, int) and 0 <= i < len(v.versioni) else None
            nuova = pronte.get(vecchia.modello_id) if vecchia else None
            if nuova is not None and nuova.id not in versioni:
                versioni.append(nuova.id)
            if nuova is not None:
                m = modelli.setdefault(nuova.id, {"versione": nuova.id, "da": vecchia.numero, "a": nuova.numero})
                m["da"] = max(m["da"], vecchia.numero)
            coppia[lato] = {"versione": versioni.index(nuova.id) if nuova else None, **{k: x.get(k) for k in ("guid", "classe", "nome")}}
        criteri = {k: (v.parametri or {}).get(k) for k in (*CRITERI, "escludi_stesso_elemento")}
        prove_.setdefault(json.dumps(criteri, sort_keys=True), {"criteri": criteri, "coppie": []})["coppie"].append(coppia)
    if len(versioni) > MAX_MODELLI:
        raise V.VerificaNonValida(f"Troppi modelli insieme: al massimo {MAX_MODELLI}")
    titoli = dict((await db.execute(select(BimVersione.id, BimModello.titolo).join(BimModello, BimModello.id == BimVersione.modello_id).where(
        BimVersione.id.in_(versioni)))).all()) if versioni else {}  # fmt: skip
    prima = interferenze[0][0]
    r = BimVerifica(id=str(uuid.uuid4()), ente_id=ente_id, tipo=RICONTROLLO, titolo=f"Ricontrollo: {segnalazione.titolo if segnalazione else prima.titolo}"[:255],
                    sede_id=prima.sede_id, versioni=versioni, esiti=None, stato=IN_CODA, creato_da=creato_da, creato_il=adesso(),
                    parametri={"prove": list(prove_.values()), "modelli": [{**m, "titolo": titoli.get(i)} for i, m in modelli.items()]})  # fmt: skip
    db.add(r)
    await db.flush()
    db.add(BimRicontrollo(verifica_id=r.id, segnalazione_id=segnalazione.id if segnalazione else None, da_verifica_id=prima.id, creato_il=datetime.now()))
    await db.flush()
    return r


def _cerca(percorsi: list[Path], guid: list[set[str]], elementi: _Elementi = _scorri) -> list[dict[str, dict]]:
    """Per ogni indice, guid → elemento (quello con la geometria, se il GUID è ripetuto)."""
    fuori = []
    for percorso, voluti in zip(percorsi, guid, strict=True):
        trovati: dict[str, dict] = {}
        for _, e in elementi(percorso) if voluti else ():
            if (g := e.get("guid")) in voluti and (g not in trovati or trovati[g].get("box") is None):
                trovati[g] = {"id": e["id"], "box": e.get("box")}
        fuori.append(trovati)
    return fuori


async def esegui_ricontrollo(v: BimVerifica, versioni: list[BimVersione], cliente, file: _File) -> tuple[dict[str, Any], list[dict]]:
    p = v.parametri or {}
    coppie = [c for g in p["prove"] for c in g["coppie"]]
    guid: list[set[str]] = [set() for _ in versioni]
    for c in coppie:
        for lato in ("a", "b"):
            if c[lato]["versione"] is not None and c[lato]["guid"]:
                guid[c[lato]["versione"]].add(c[lato]["guid"])
    ora = await asyncio.to_thread(_cerca, [await file(x, A.INDICE) for x in versioni], guid)
    esiti = []
    for g in p["prove"]:
        da_provare, posti = [], []
        for c in g["coppie"]:
            esito = {"chiave": c["chiave"], "a": c["a"], "b": c["b"], "prima_mm": c["prima_mm"], "distanza_mm": None}
            esiti.append(esito)
            stato, testo, ids = _prima_di_provare(c, ora)
            esito["esito"], esito["testo"] = stato, testo
            if stato == "da_provare":
                da_provare.append([c["a"]["versione"], ids[0], c["b"]["versione"], ids[1]])
                posti.append(esito)
        if not da_provare:
            continue
        lato = lambda k: [sorted({c[k + 1] for c in da_provare if c[k] == i}) for i in range(len(versioni))]  # noqa: B023,E731
        criteri = {k: x for k, x in g["criteri"].items() if x is not None}
        r = await cliente.clash([await file(x, A.FRAG) for x in versioni], {**criteri, "massimo": len(da_provare) + 1},
                                {"a": lato(0), "b": lato(2), "coppie": da_provare})  # fmt: skip
        trovate = {e["coppia"]: e for e in r.get("esiti") or []}
        incerte = set((r.get("riepilogo") or {}).get("coppie_incerte") or [])
        for i, esito in enumerate(posti):
            if (e := trovate.get(i)) is not None:
                misura = V.misura_clash(e)
                esito.update(esito="presente", distanza_mm=e.get("distanza_mm"), punto=e.get("punto"), box=e.get("box"),
                             testo=f"c'è ancora: {misura}" if misura else "c'è ancora")  # fmt: skip
            elif i in incerte:
                esito.update(esito="risolta", incerta=True, testo="non risulta più, ma il contatto è complesso ed è stato esaminato a campione: guardarlo nel modello")
            else:
                esito.update(esito="risolta", testo="non c'è più")
    conti = Counter(e["esito"] for e in esiti)
    riepilogo = {"interferenze": len(esiti), "risolte": conti["risolta"], "presenti": conti["presente"], "assenti": conti["assente"],
                 "non_verificabili": conti["non_verificabile"], "modelli": p.get("modelli") or [],
                 "versioni_nuove": any(m["a"] != m["da"] for m in p.get("modelli") or [])}  # fmt: skip
    # si propone soltanto: la segnalazione la chiude una persona
    dubbi = conti["assente"] or any(e.get("incerta") for e in esiti)
    riepilogo["proposta"] = None if conti["presente"] or conti["non_verificabile"] else "controlla" if dubbi else "chiudi"
    return riepilogo, esiti


def _prima_di_provare(c: dict, ora: list[dict[str, dict]]) -> tuple[str, str, list[int]]:
    ids = []
    for lato in ("a", "b"):
        x = c[lato]
        nome = R.nome_elemento(x)
        if x["versione"] is None:
            return "non_verificabile", f"il modello di {nome} è stato eliminato", []
        if not x["guid"]:
            return "non_verificabile", f"{nome} non ha un GUID: non si può ritrovare nella versione nuova", []
        trovato = ora[x["versione"]].get(x["guid"])
        if trovato is None:
            return "assente", f"elemento non più presente: {nome}", []
        if trovato["box"] is None:
            return "non_verificabile", f"{nome} non ha più una geometria", []
        ids.append(trovato["id"])
    return "da_provare", "", ids


# --- segnalazione di un gruppo ---------------------------------------------------------------------------------------


def segnalazione_gruppo(titolo: str, esiti: list[dict[str, Any]], titolo_verifica: str) -> dict[str, Any]:
    """Titolo, descrizione e vista della segnalazione che raccoglie più interferenze."""
    if len(esiti) == 1:
        return V.segnalazione(esiti[0], "clash", titolo_verifica)
    guid = Counter(g for e in esiti for g in {(e.get(lato) or {}).get("guid") for lato in ("a", "b")} if g)
    comune = next((g for g, n in guid.most_common(1) if n == len(esiti)), None)
    righe, lunghezza = [], 0
    for i, e in enumerate(esiti, 1):
        misura = V.misura_clash(e)
        riga = f"{i}. {V._elemento(e.get('a'))} – {V._elemento(e.get('b'))}{f': {misura}' if misura else ''}"
        if lunghezza + len(riga) > MAX_DESCRIZIONE:
            righe.append(f"… e altre {len(esiti) - i + 1}: l'elenco completo è negli esiti della verifica.")
            break
        righe.append(riga)
        lunghezza += len(riga) + 1
    vista = V.vista_su(R.riquadro(esiti), None, list(guid))
    if vista is not None:
        rossi = [comune] if comune else list(dict.fromkeys(g for e in esiti if (g := (e.get("a") or {}).get("guid"))))
        gruppi = (("FF3B30", rossi), ("34C759", [g for g in guid if g not in set(rossi)]))
        vista["components"]["coloring"] = [{"color": c, "components": [{"ifc_guid": g, "authoring_tool_id": None} for g in x]} for c, x in gruppi if x]
    return {"titolo": f"{len(esiti)} interferenze: {titolo}"[:500], "tipo": "Interferenza", "viste": [vista] if vista else [],
            "descrizione": "\n".join([f"{len(esiti)} interferenze da risolvere insieme ({titolo}).", *righe, f"Dalla verifica «{titolo_verifica}»."])}  # fmt: skip
