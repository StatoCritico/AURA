"""BIM → Verifica progetto → Automazioni: che cosa controllare da soli quando arriva una versione nuova di un modello.

Un'automazione vale per un modello, per i modelli di una sede o per tutti quelli dell'ente, e fa uno o più di: confronto con la
versione precedente, matrici di interferenze (common/bim/coordinamento.py), IDS (common/bim/ids.py), controllo dell'ontologia,
codici di locali e asset (common/bim/codici_controllo.py).

- Ogni passo diventa una o più righe di bim_verifiche, la coda che il worker già lavora: niente si esegue qui.
- Un'esecuzione è una riga: in_coda → [avvia] (mette in coda le verifiche, una transazione breve) → in_corso → [chiudi], quando
  tutte le verifiche sono finite. Se il worker si ferma in mezzo si riprende dalla riga.
- `chiave` è unica per automazione: l'id della versione. Una riconversione o un riavvio non rifanno niente.
- Problemi: interferenze, elementi che non superano l'IDS, mancanze dell'ontologia, codici da correggere. Il confronto fra versioni informa e basta.
  «Nuovi» rispetto all'ultima verifica uguale; se non c'è un prima, sono nuovi tutti."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import undefer

from common.bim import avvisi
from common.bim import bcf as BCF
from common.bim import codici_controllo as CC
from common.bim import ids as I
from common.bim import segnalazioni as SE
from common.bim import verifiche as V
from common.bim.modelli import (ERRORE, IN_CODA, PRONTO, BimEsitoStato, BimModello, BimVerifica, BimVersione,
                                adesso)  # fmt: skip
from common.bim.modelli_automazioni import (ESEC_ERRORE, ESEC_FINITA, ESEC_IN_CODA, ESEC_IN_CORSO, BimAutomazione, BimAutomazioneEsecuzione,
                                            BimAutomazioneSeguace)  # fmt: skip

try:  # lavoro «coordinamento»: gruppi, matrici, raggruppamento delle interferenze
    from common.bim import coordinamento, raggruppa
    from common.bim.modelli_coordinamento import BimMatrice
except ImportError:  # senza, un passo con le matrici dice di non essere stato eseguito
    coordinamento = raggruppa = BimMatrice = None

log = logging.getLogger("common.bim.automazioni")

CONTROLLO_ONTOLOGIA = "ontologia"
MAX_MATRICI = MAX_IDS = 20
MAX_SEGNALAZIONI = 50  # per esecuzione: oltre, il resto si segnala a mano dalla verifica
RECUPERO = timedelta(days=2)  # versioni convertite mentre il worker si fermava
NOMI = {"confronto": "Confronto con la versione precedente", "matrice": "Interferenze", "ids": "IDS", "ontologia": "Controllo dell'ontologia",
        "codici": "Codici di locali e asset"}
FATTO, FALLITO, SALTATO, ATTESA = "fatto", "errore", "saltato", "in_corso"


class AutomazioneNonValida(ValueError):
    """Messaggio per l'utente."""


# --- passi ----------------------------------------------------------------------------------------------


def norma_passi(p: dict[str, Any]) -> dict[str, Any]:
    """{confronto, ontologia, codici, matrici:[id], solo_cambiati, ids:[id]}: almeno un passo."""
    fuori = {"confronto": bool(p.get("confronto")), "ontologia": bool(p.get("ontologia")), "codici": bool(p.get("codici")), "solo_cambiati": bool(p.get("solo_cambiati")),
             "matrici": list(dict.fromkeys(str(x) for x in p.get("matrici") or [])), "ids": list(dict.fromkeys(str(x) for x in p.get("ids") or []))}  # fmt: skip
    if len(fuori["matrici"]) > MAX_MATRICI or len(fuori["ids"]) > MAX_IDS:
        raise AutomazioneNonValida(f"Al massimo {MAX_MATRICI} matrici e {MAX_IDS} IDS per automazione")
    if not any(fuori[k] for k in ("confronto", "ontologia", "codici", "matrici", "ids")):
        raise AutomazioneNonValida("Scegliere almeno un controllo da eseguire")
    return fuori


async def titoli(db, ente_id: str, passi: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    """Nomi di matrici e IDS usati dai passi: {matrici: {id: titolo}, ids: {id: titolo}}. Chi manca è stato eliminato."""
    matrici, ids = ({x for p in passi for x in p.get(k) or []} for k in ("matrici", "ids"))
    fuori: dict[str, dict[str, str]] = {"matrici": {}, "ids": {I.ONTOLOGIA: I.TITOLO_ONTOLOGIA}}
    if matrici and BimMatrice is not None:
        fuori["matrici"] = dict((await db.execute(select(BimMatrice.id, BimMatrice.titolo).where(
            BimMatrice.id.in_(matrici), BimMatrice.ente_id == ente_id, BimMatrice.eliminato_il.is_(None)))).all())  # fmt: skip
    if ids:
        fuori["ids"] |= dict((await db.execute(select(I.BimIds.id, I.BimIds.titolo).where(
            I.BimIds.id.in_(ids), I.BimIds.ente_id == ente_id, I.BimIds.eliminato_il.is_(None)))).all())  # fmt: skip
    return fuori


# --- quali automazioni e quali versioni ---------------------------------------------------------------------


def _riguarda(modello: BimModello):
    return or_(BimAutomazione.modello_id == modello.id,
               BimAutomazione.modello_id.is_(None) & or_(BimAutomazione.sede_id.is_(None), BimAutomazione.sede_id == modello.sede_id))  # fmt: skip


async def per_versione(db, versione_id: str) -> list[str]:
    """Le esecuzioni da fare per una versione appena convertita, create se non ci sono già; con commit. Vale per le versioni
    caricate da quando l'automazione è accesa: riconvertirne una vecchia non fa partire niente."""
    riga = (await db.execute(select(BimVersione, BimModello).join(BimModello, BimModello.id == BimVersione.modello_id).where(
        BimVersione.id == versione_id, BimVersione.stato == PRONTO, BimModello.eliminato_il.is_(None)))).first()  # fmt: skip
    if riga is None:
        return []
    v, m = riga
    q = select(BimAutomazione.id).where(BimAutomazione.ente_id == v.ente_id, BimAutomazione.attiva.is_(True), BimAutomazione.eliminato_il.is_(None),
                                        or_(BimAutomazione.attiva_dal.is_(None), BimAutomazione.attiva_dal <= v.creato_il), _riguarda(m))  # fmt: skip
    fuori = []
    for a in (await db.scalars(q)).all():
        if id_ := await crea(db, ente_id=v.ente_id, automazione_id=a, versione_id=v.id, chiave=v.id):
            fuori.append(id_)
    return fuori


async def crea(db, *, ente_id: str, automazione_id: str, versione_id: str, chiave: str, origine: str = "versione",
               creato_da: str | None = None) -> str | None:  # fmt: skip
    """L'esecuzione in coda, con commit; None se con quella chiave c'è già."""
    if await db.scalar(select(BimAutomazioneEsecuzione.id).where(BimAutomazioneEsecuzione.automazione_id == automazione_id,
                                                                 BimAutomazioneEsecuzione.chiave == chiave)):  # fmt: skip
        return None
    e = BimAutomazioneEsecuzione(id=str(uuid.uuid4()), ente_id=ente_id, automazione_id=automazione_id, versione_id=versione_id, chiave=chiave,
                                 origine=origine, stato=ESEC_IN_CODA, creato_da=creato_da, creato_il=adesso())  # fmt: skip
    db.add(e)
    try:
        await db.commit()
    except IntegrityError:  # un altro worker, nello stesso momento
        await db.rollback()
        return None
    return e.id


async def ultime_versioni(db, a: BimAutomazione) -> list[str]:
    """L'ultima versione pronta di ogni modello che l'automazione guarda, per «Esegui adesso»."""
    q = select(BimVersione.id, BimVersione.modello_id).join(BimModello, BimModello.id == BimVersione.modello_id).where(
        BimVersione.ente_id == a.ente_id, BimVersione.stato == PRONTO, BimModello.eliminato_il.is_(None))  # fmt: skip
    if a.modello_id:
        q = q.where(BimModello.id == a.modello_id)
    elif a.sede_id is not None:
        q = q.where(BimModello.sede_id == a.sede_id)
    return list({m: id_ for id_, m in (await db.execute(q.order_by(BimModello.titolo, BimVersione.numero))).all()}.values())


# --- esecuzione -------------------------------------------------------------------------------------------------


async def _precedente(db, v: BimVersione) -> BimVersione | None:
    return await db.scalar(select(BimVersione).where(BimVersione.modello_id == v.modello_id, BimVersione.numero < v.numero, BimVersione.stato == PRONTO)
                           .order_by(BimVersione.numero.desc()).limit(1))  # fmt: skip


async def avvia(db, esecuzione_id: str) -> None:
    """Mette in coda le verifiche di un'esecuzione, in una sola transazione con il cambio di stato; con commit."""
    e = await db.scalar(select(BimAutomazioneEsecuzione).where(BimAutomazioneEsecuzione.id == esecuzione_id,
                                                               BimAutomazioneEsecuzione.stato == ESEC_IN_CODA).with_for_update(skip_locked=True))  # fmt: skip
    if e is None:
        return
    a = await db.get(BimAutomazione, e.automazione_id)
    riga = (await db.execute(select(BimVersione, BimModello).join(BimModello, BimModello.id == BimVersione.modello_id).where(
        BimVersione.id == e.versione_id, BimModello.eliminato_il.is_(None)))).first()  # fmt: skip
    if riga is None or riga[0].stato != PRONTO:
        e.stato, e.errore, e.finita_il = ESEC_ERRORE, "Il modello è stato eliminato o la versione non è pronta", adesso()
        await db.commit()
        return
    v, m = riga
    p, chi = norma_passi(a.passi), f"automazione «{a.titolo}»"[:255]
    prima = await _precedente(db, v)
    nomi = await titoli(db, a.ente_id, [p])
    passi: list[dict[str, Any]] = []

    async def passo(tipo: str, titolo: str, fai) -> None:
        """Un passo che non parte non ferma gli altri."""
        x: dict[str, Any] = {"tipo": tipo, "titolo": titolo, "stato": ATTESA, "verifiche": [], "esito": None}
        try:
            async with db.begin_nested():
                x["verifiche"] = await fai()
            if not x["verifiche"]:
                x["stato"], x["esito"] = SALTATO, "Non c'è niente da controllare"
        except _Salta as s:
            x["stato"], x["esito"] = SALTATO, str(s)
        except (I.IdsNonValido, V.VerificaNonValida) as s:
            x["stato"], x["esito"] = FALLITO, str(s)
        except Exception:
            log.exception("BIM: automazione %s, passo %s", a.id, tipo)
            x["stato"], x["esito"] = FALLITO, "Il controllo non è partito per un errore imprevisto"
        passi.append(x)

    def verifica(tipo: str, titolo: str, versioni: list[str], parametri: dict[str, Any] | None = None) -> str:
        r = BimVerifica(id=str(uuid.uuid4()), ente_id=a.ente_id, tipo=tipo, titolo=titolo[:255], sede_id=m.sede_id, versioni=versioni,
                        parametri=parametri, stato=IN_CODA, creato_da=chi, creato_il=adesso())  # fmt: skip
        db.add(r)
        return r.id

    if p["confronto"]:
        async def confronto():
            if prima is None:
                raise _Salta("È la prima versione pronta di questo modello")
            return [verifica("confronto", f"{m.titolo}: versione {prima.numero} → {v.numero}", [prima.id, v.id])]

        await passo("confronto", NOMI["confronto"], confronto)
    for id_ in p["matrici"]:
        async def matrice(id_=id_):
            if coordinamento is None:
                raise _Salta("Le matrici di interferenze non sono installate")
            if id_ not in nomi["matrici"]:
                raise _Salta("La matrice è stata eliminata")
            da = {v.id: prima.id} if p["solo_cambiati"] and prima is not None else None
            return await coordinamento.avvia_matrice(db, ente_id=a.ente_id, matrice_id=id_, versioni=[v.id], cambiate_da=da, origine="automazione",
                                                     creato_da=chi)  # fmt: skip

        await passo("matrice", f"{NOMI['matrice']}: {nomi['matrici'].get(id_, 'matrice eliminata')}", matrice)
    for id_ in p["ids"]:
        async def ids(id_=id_):
            if id_ not in nomi["ids"]:
                raise _Salta("L'IDS è stato tolto dall'archivio")
            return [await I.avvia(db, ente_id=a.ente_id, ids_id=id_, versioni=[v.id], sede_id=m.sede_id, creato_da=chi)]

        await passo("ids", f"{NOMI['ids']}: {nomi['ids'].get(id_, 'IDS eliminato')}", ids)
    if p["ontologia"]:
        async def ontologia():
            parametri = {"controllo": CONTROLLO_ONTOLOGIA, "modelli": [m.id]}
            if r := await I.precedente_di(db, a.ente_id, "dati", parametri):
                parametri["riprende"] = r
            return [verifica("dati", f"Ontologia: {m.titolo} (v{v.numero})", [v.id], parametri)]

        await passo("ontologia", NOMI["ontologia"], ontologia)
    if p["codici"]:
        async def codici():
            if m.sede_id is None:
                raise _Salta("Il modello non ha una sede: i codici si controllano sede per sede")
            try:
                await CC.configurazione_usabile(db, a.ente_id)
            except CC.SenzaFormati as x:
                raise _Salta(str(x)) from x
            r = await CC.nuova_verifica(db, ente_id=a.ente_id, sede_id=m.sede_id, scelti=[(m, v)], stato=IN_CODA, creato_da=chi)
            db.add(r)
            return [r.id]

        await passo("codici", NOMI["codici"], codici)
    e.passi, e.stato = passi, ESEC_IN_CORSO
    await db.commit()


class _Salta(Exception):
    """Il passo non ha niente da fare: il motivo."""


def conta(v: BimVerifica) -> tuple[int, int]:
    """(problemi, problemi nuovi) di una verifica finita."""
    r = v.riepilogo or {}
    if v.tipo == "ids":
        problemi, altri = sum(s.get("falliti") or 0 for s in r.get("specifiche") or []), len(r.get("senza_elemento") or [])
        altri_nuovi = r.get("senza_elemento_nuove", altri)
    else:
        problemi, altri, altri_nuovi = {"clash": r.get("trovati"), "dati": r.get("esiti") if r.get("controllo") == CC.CONTROLLO else r.get("mancanze")}.get(v.tipo) or 0, 0, 0
    return problemi + altri, (min(problemi, r["nuovi"]) if isinstance(r.get("nuovi"), int) else problemi) + altri_nuovi


def senza_elemento(riepilogo: dict[str, Any]) -> list[str]:
    """Le specifiche di un IDS non superate senza un elemento da indicare: «ce ne vuole almeno uno», «non ce ne deve essere nessuno»."""
    return [s["nome"] for s in riepilogo.get("specifiche") or [] if s.get("esito") == "non_superata" and not s.get("falliti")]


def in_parole(v: BimVerifica) -> str:
    """L'esito di una verifica in una frase."""
    if v.stato == ERRORE:
        return v.errore or "Verifica non riuscita"
    r = v.riepilogo or {}
    n = lambda x, uno, molti: f"{x} {uno if x == 1 else molti}"  # noqa: E731
    problemi, nuovi = conta(v)
    if v.tipo == "confronto":
        return ", ".join(f"{r.get(k) or 0} {k}" for k in ("aggiunti", "tolti", "modificati"))
    if v.tipo == "clash":
        t = n(problemi, "interferenza", "interferenze")
    elif v.tipo == "ids":
        t = f"{n(r.get('superate') or 0, 'specifica superata', 'specifiche superate')}, {r.get('non_superate') or 0} non superate"
        t += f", {r['non_eseguite']} non eseguite" if r.get("non_eseguite") else ""
        t += f", {n(r['elementi_falliti'], 'elemento', 'elementi')} da correggere" if r.get("elementi_falliti") else ""
    elif r.get("controllo") == CC.CONTROLLO:
        t = f"{n(r.get('da_correggere') or 0, 'elemento', 'elementi')} da correggere su {r.get('elementi') or 0} da codificare"
        t += "".join(f", {k}: {x}" for k, x in (r.get("per_tipo") or {}).items()) + (f"; {r['avviso']}" if r.get("avviso") else "")
    else:
        t = f"{n(problemi, 'proprietà', 'proprietà')} da correggere, {r.get('non_coperti') or 0} elementi non descritti"
    return t + (f" ({n(nuovi, 'nuova', 'nuove')})" if problemi and nuovi != problemi else "") + (", solo sugli elementi cambiati" if r.get("parziale") else "")


async def chiudi(db, esecuzione_id: str) -> bool:
    """Se le verifiche dell'esecuzione sono finite tutte: esito dei passi, segnalazioni, avvisi. Con commit; vero se chiusa."""
    e = await db.get(BimAutomazioneEsecuzione, esecuzione_id)
    if e is None or e.stato != ESEC_IN_CORSO:
        return False
    ids = [x for p in e.passi or [] for x in p["verifiche"]]
    righe = {x.id: x for x in (await db.scalars(select(BimVerifica).where(BimVerifica.id.in_(ids)))).all()} if ids else {}
    if any(x.stato not in (PRONTO, ERRORE) and x.eliminato_il is None for x in righe.values()):
        await db.rollback()
        return False
    # da qui si scrive: la riga si blocca e si ricontrolla, due worker non chiudono la stessa esecuzione
    e = await db.scalar(select(BimAutomazioneEsecuzione).where(BimAutomazioneEsecuzione.id == esecuzione_id, BimAutomazioneEsecuzione.stato == ESEC_IN_CORSO)
                        .with_for_update().execution_options(populate_existing=True))  # fmt: skip
    if e is None:
        await db.rollback()
        return False
    a = await db.get(BimAutomazione, e.automazione_id)
    passi, problemi, nuovi = [], 0, 0
    for p in e.passi or []:
        sue = [righe[x] for x in p["verifiche"] if x in righe and righe[x].eliminato_il is None]
        if p["stato"] == ATTESA:
            conti = [conta(x) for x in sue if x.stato == PRONTO]
            p = {**p, "problemi": sum(x[0] for x in conti), "nuovi": sum(x[1] for x in conti)}
            if not sue:
                p["stato"], p["esito"] = SALTATO, "Le verifiche sono state eliminate"
            elif rotte := [x for x in sue if x.stato == ERRORE]:
                p["stato"] = FALLITO
                p["esito"] = in_parole(rotte[0]) + (f" (non riuscite {len(rotte)} verifiche su {len(sue)})" if len(sue) > 1 else "")
            else:
                p["stato"] = FATTO
                p["esito"] = in_parole(sue[0]) if len(sue) == 1 else f"{len(sue)} coppie: {p['problemi']} interferenze, {p['nuovi']} nuove"
            problemi, nuovi = problemi + p["problemi"], nuovi + p["nuovi"]
        passi.append(p)
    e.passi, e.problemi, e.nuovi, e.finita_il = passi, problemi, nuovi, adesso()
    e.stato = ESEC_ERRORE if any(p["stato"] == FALLITO for p in passi) else ESEC_FINITA
    if a.segnalazioni:
        try:
            async with db.begin_nested():
                e.segnalazioni = await _segnala(db, a, [x for x in righe.values() if x.tipo == "clash" and x.stato == PRONTO and x.eliminato_il is None])
        except Exception:
            log.exception("BIM: automazione %s, segnalazioni", a.id)
            e.errore = "Le segnalazioni non sono state create per un errore imprevisto: si possono creare a mano dalla verifica"
    await _avvisa(db, a, e)
    await db.commit()
    return True


# --- segnalazioni -----------------------------------------------------------------------------------------------------


def _gruppi(esiti: list[dict[str, Any]]) -> list[tuple[str, list[dict[str, Any]]]]:
    """(titolo, interferenze) dei gruppi: con il raggruppamento del coordinamento, altrimenti per elemento A."""
    if raggruppa is not None:
        per = {x["chiave"]: x for x in esiti}
        return [(g["titolo"], [per[c] for c in g["chiavi"]]) for g in raggruppa.raggruppa(esiti)]
    per: dict[str, list] = defaultdict(list)
    for x in esiti:
        per[(x.get("a") or {}).get("guid") or x["chiave"]].append(x)
    return [(V._breve(g[0].get("a")), g) for g in per.values()]


def _campi_segnalazione(titolo: str, esiti: list[dict[str, Any]], v: BimVerifica) -> dict[str, Any]:
    if coordinamento is not None and hasattr(coordinamento, "segnalazione_gruppo"):
        return coordinamento.segnalazione_gruppo(titolo, esiti, v.titolo)
    campi = V.segnalazione(esiti[0], "clash", v.titolo)
    if len(esiti) > 1:
        campi["titolo"] = f"{len(esiti)} interferenze: {titolo}"[:500]
        campi["descrizione"] = f"{len(esiti)} interferenze da risolvere insieme. La prima:\n{campi['descrizione']}"
    return campi


async def _segnala(db, a: BimAutomazione, verifiche: list[BimVerifica]) -> list[dict[str, Any]]:
    """Una segnalazione per ogni gruppo di interferenze nuove, cioè senza segnalazione e non ancora valutate né presenti prima."""
    create: list[dict[str, Any]] = []
    da_creare: list[tuple[BimVerifica, dict[str, BimEsitoStato], list[dict[str, Any]], dict[str, Any]]] = []
    # prima si legge e si raggruppa, che può essere lungo; i numeri (e il blocco sulla riga dell'ente) si prendono solo alla fine
    for v in verifiche:
        if len(da_creare) >= MAX_SEGNALAZIONI:
            break
        await db.refresh(v, ["esiti"])
        prima = await db.scalar(select(BimVerifica).options(undefer(BimVerifica.esiti)).where(
            BimVerifica.id == v.parametri["riprende"], BimVerifica.ente_id == a.ente_id)) if (v.parametri or {}).get("riprende") else None  # fmt: skip
        note = {x["chiave"] for x in await asyncio.to_thread(V.decomprimi, prima.esiti)} if prima is not None else set()
        stati = {s.chiave: s for s in (await db.scalars(select(BimEsitoStato).where(BimEsitoStato.verifica_id == v.id))).all()}
        valutata = lambda s: s is not None and (s.segnalazione_id or s.stato != "nuovo")  # noqa: E731, B023
        esiti = [x for x in await asyncio.to_thread(V.decomprimi, v.esiti) if x["chiave"] not in note and not x.get("riportata") and not valutata(stati.get(x["chiave"]))]
        for titolo, gruppo in (await asyncio.to_thread(_gruppi, esiti))[: MAX_SEGNALAZIONI - len(da_creare)]:
            da_creare.append((v, stati, gruppo, _campi_segnalazione(titolo, gruppo, v)))
    for v, stati, gruppo, campi in da_creare:
        s = await SE.crea(db, ente_id=a.ente_id, origine="clash", automazione=a.id, creato_da=v.creato_da, sede_id=v.sede_id, versioni=v.versioni,
                          etichette=[a.titolo[:100]], titolo=campi["titolo"], descrizione=campi["descrizione"], tipo=campi["tipo"],
                          viste=_viste_testo(campi["viste"]))  # fmt: skip
        for x in gruppo:
            if (riga := stati.get(x["chiave"])) is None:
                db.add(riga := BimEsitoStato(verifica_id=v.id, chiave=x["chiave"], stato="nuovo"))
            riga.segnalazione_id, riga.modificato_da = s.id, v.creato_da
        create.append({"id": s.id, "numero": s.numero, "titolo": s.titolo, "interferenze": len(gruppo)})
    return create


def _viste_testo(viste: list[dict[str, Any]]) -> str | None:
    return json.dumps([BCF.normalizza_vista(x) for x in viste], ensure_ascii=False) if viste else None


# --- avvisi ------------------------------------------------------------------------------------------------------------


async def _avvisa(db, a: BimAutomazione, e: BimAutomazioneEsecuzione) -> None:
    seguaci = (await db.scalars(select(BimAutomazioneSeguace).where(BimAutomazioneSeguace.automazione_id == a.id))).all()
    chi = [s.user_id for s in seguaci if s.quando == "tutte" or e.nuovi or e.stato == ESEC_ERRORE]
    if not chi:
        return
    v, m = (await db.execute(select(BimVersione, BimModello).join(BimModello, BimModello.id == BimVersione.modello_id).where(BimVersione.id == e.versione_id))).first()
    n = e.nuovi or 0
    fine = "un controllo non è riuscito" if e.stato == ESEC_ERRORE and not n else f"{n} problem{'a nuovo' if n == 1 else 'i nuovi'}" if n else "nessun problema nuovo"
    righe = [f"Automazione «{a.titolo}» sul modello «{m.titolo}», versione {v.numero}.", "",
             *[f"- {p['titolo']}: {p['esito'] or p['stato']}" for p in e.passi or []]]  # fmt: skip
    if e.segnalazioni:
        righe += ["", f"Segnalazioni create: {', '.join(f'n. {s["numero"]}' for s in e.segnalazioni)}."]
    try:
        async with db.begin_nested():
            await avvisi.accoda(db, ente_id=a.ente_id, destinatari=chi, tipo="automazione", titolo=f"{m.titolo} (v{v.numero}): {fine}"[:500],
                                testo="\n".join(righe), scheda="Verifica progetto", oggetto_id=e.id)  # fmt: skip
    except Exception:  # un avviso che non parte non riapre l'esecuzione
        log.exception("BIM: automazione %s, avvisi", a.id)


# --- per il worker ----------------------------------------------------------------------------------------------------------


async def da_seguire(db) -> tuple[list[str], list[str]]:
    """(esecuzioni da avviare, esecuzioni in corso), le più vecchie prima."""
    righe = (await db.execute(select(BimAutomazioneEsecuzione.id, BimAutomazioneEsecuzione.stato).where(
        BimAutomazioneEsecuzione.stato.in_((ESEC_IN_CODA, ESEC_IN_CORSO))).order_by(BimAutomazioneEsecuzione.creato_il).limit(200))).all()  # fmt: skip
    return [i for i, s in righe if s == ESEC_IN_CODA], [i for i, s in righe if s == ESEC_IN_CORSO]


async def convertite_di_recente(db, adesso_: datetime | None = None) -> list[str]:
    """Versioni convertite negli ultimi giorni: se il worker si è fermato prima di guardare le automazioni si recuperano."""
    if await db.scalar(select(BimAutomazione.id).where(BimAutomazione.attiva.is_(True), BimAutomazione.eliminato_il.is_(None)).limit(1)) is None:
        return []
    da = (adesso_ or adesso()) - RECUPERO
    return list((await db.scalars(select(BimVersione.id).where(BimVersione.stato == PRONTO, BimVersione.convertito_il >= da).order_by(BimVersione.creato_il))).all())


async def fallisci(db, esecuzione_id: str, motivo: str) -> None:
    await db.execute(update(BimAutomazioneEsecuzione).where(BimAutomazioneEsecuzione.id == esecuzione_id, BimAutomazioneEsecuzione.stato.in_(
        (ESEC_IN_CODA, ESEC_IN_CORSO))).values(stato=ESEC_ERRORE, errore=motivo, finita_il=adesso()))  # fmt: skip
    await db.commit()
