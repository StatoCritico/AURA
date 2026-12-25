"""Segnalazioni nei due sensi fra AURA (`bim_segnalazioni`) e la BCF API di un ACDat, per GUID.

**Dall'ACDat** (a mano o periodico): i topic nuovi si creano, quelli cambiati solo di là si aggiornano, commenti e viste nuovi si
aggiungono. **Verso l'ACDat** solo quello che una persona ha visto nell'anteprima e confermato.

Chi ha cambiato che cosa si capisce dal confronto con `acdat_segnalazioni.base`, i campi all'ultimo allineamento. Se sono
cambiati da tutte e due le parti è un **conflitto**: non si tocca niente finché una persona non sceglie quale tenere. Quello che è
stato eliminato in AURA non torna, quello che sparisce dall'ACDat in AURA resta."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import undefer

from common.acdat import capacita as K
from common.acdat.cliente import ClienteAcdat
from common.acdat.modelli import (ALLINEATA, CONFLITTO, ELIMINATA_QUI, ENTRATA, MODIFICATA_QUI, SPARITA, USCITA, AcdatCollegamento, AcdatProgetto,
                                  AcdatSegnalazione, registra)  # fmt: skip
from common.acdat.rete import ErroreAcdat, NonOfferto, Rifiutata, pulito
from common.bim import bcf as BCF
from common.bim.modelli import BimCommento, BimImpostazioni, BimSegnalazione, adesso

# campo di AURA -> campo della BCF API
CAMPI = {"titolo": "title", "descrizione": "description", "tipo": "topic_type", "stato": "topic_status", "priorita": "priority",
         "assegnato_a": "assigned_to", "scadenza": "due_date", "etichette": "labels"}  # fmt: skip
NOMI = {"titolo": "Titolo", "descrizione": "Descrizione", "tipo": "Tipo", "stato": "Stato", "priorita": "Priorità", "assegnato_a": "Assegnata a",
        "scadenza": "Scadenza", "etichette": "Etichette"}  # fmt: skip
_LUNGHEZZE = {"titolo": 500, "tipo": 100, "stato": 100, "priorita": 100, "assegnato_a": 255}
_VOCABOLARI = {"tipo": "tipi", "stato": "stati", "priorita": "priorita", "assegnato_a": "utenti", "etichette": "etichette"}
MAX_VISTE = 12 * 1024 * 1024  # come api/src/routers/bim.py
MAX_INVIO = 100
# campi di un topic che un PUT deve ripetere, altrimenti il servizio li cancella (Foundation API, 1.3)
_DA_RIPETERE = ("topic_type", "topic_status", "reference_links", "title", "priority", "index", "labels", "assigned_to", "stage", "description",
                "bim_snippet", "due_date")  # fmt: skip


async def numera(db, ente_id: str, o, campo: str, *gruppo) -> None:
    """INSERT con il progressivo successivo, in fila con l'API: stesso blocco (la riga delle impostazioni BIM dell'ente) di
    api/src/routers/bim.py."""
    if await db.scalar(select(BimImpostazioni.ente_id).where(BimImpostazioni.ente_id == ente_id)) is None:
        try:
            async with db.begin_nested():
                db.add(BimImpostazioni(ente_id=ente_id, dati={}))
        except IntegrityError:  # l'ha creata qualcun altro
            pass
    await db.execute(select(BimImpostazioni.ente_id).where(BimImpostazioni.ente_id == ente_id).with_for_update())
    ultimo = await db.scalar(select(func.max(getattr(type(o), campo))).where(*gruppo).with_for_update())
    setattr(o, campo, (ultimo or 0) + 1)
    db.add(o)
    await db.flush()


# --- forme ---------------------------------------------------------------------------------------------------


def _testo(v: Any, massimo: int | None = None) -> str | None:
    t = str(v).replace("\r\n", "\n").strip() if v is not None else ""
    return (t[:massimo].strip() if massimo else t) or None


def da_topic(t: dict[str, Any], fuso: ZoneInfo) -> dict[str, Any]:
    """I campi confrontabili di un topic della BCF API, come li conserva AURA."""
    c = {k: _testo(t.get(v), _LUNGHEZZE.get(k)) for k, v in CAMPI.items() if k not in ("etichette", "scadenza")}
    c["titolo"], c["tipo"], c["stato"] = c["titolo"] or "Senza titolo", c["tipo"] or BCF.TIPO, c["stato"] or BCF.STATO
    scade = BCF._data(_testo(t.get("due_date")), fuso)
    c["scadenza"] = scade.date().isoformat() if scade else None
    voci = t.get("labels")
    c["etichette"] = sorted({x for v in voci[:50] if (x := _testo(v, 100))}) if isinstance(voci, list) else []
    return {k: c[k] for k in CAMPI}


def da_aura(s: BimSegnalazione) -> dict[str, Any]:
    c = {k: _testo(getattr(s, k)) for k in CAMPI if k not in ("etichette", "scadenza")}
    c["scadenza"] = s.scadenza.isoformat() if s.scadenza else None
    c["etichette"] = sorted({x for v in s.etichette or [] if (x := _testo(v))})
    return {k: c[k] for k in CAMPI}


def diversi(a: dict[str, Any] | None, b: dict[str, Any] | None) -> list[str]:
    return [k for k in CAMPI if (a or {}).get(k) != (b or {}).get(k)]


def scrivi(s: BimSegnalazione, campi: dict[str, Any]) -> None:
    for k in CAMPI:
        v = campi.get(k)
        setattr(s, k, date.fromisoformat(v) if k == "scadenza" and v else v)


def _per_topic(campi: dict[str, Any], scelti: list[str], fuso: ZoneInfo) -> dict[str, Any]:
    fuori = {CAMPI[k]: campi[k] for k in scelti}
    if campi.get("scadenza") and "due_date" in fuori:
        fuori["due_date"] = datetime.combine(date.fromisoformat(campi["scadenza"]), time(), fuso).isoformat()
    return fuori


def _extra(t: dict[str, Any]) -> dict[str, Any] | None:
    e = {"fase": _testo(t.get("stage"), 200), "id_server": _testo(t.get("server_assigned_id"), 100),
         "indice": t["index"] if isinstance(t.get("index"), int) else None,
         "collegamenti": [x[:2000] for x in t.get("reference_links") or [] if isinstance(x, str)][:50]}  # fmt: skip
    return {k: v for k, v in e.items() if v not in (None, [])} or None


def viste_di(s: BimSegnalazione) -> list[dict[str, Any]]:
    return json.loads(s.viste) if s.viste else []


# --- dall'ACDat ad AURA ----------------------------------------------------------------------------------------


async def allinea(sessioni, cliente: ClienteAcdat, c: AcdatCollegamento, p: AcdatProgetto, fuso: ZoneInfo, *, utente: str | None = None,
                  tutto: bool = False) -> dict[str, Any]:  # fmt: skip
    """Legge i topic del progetto. [tutto]: rilegge commenti e viste anche di quelli che non risultano cambiati."""
    K.richiedi(c, "bcf.segnalazioni")
    conti = dict.fromkeys(("create", "aggiornate", "invariate", "conflitti", "sparite", "commenti", "viste"), 0)
    avvisi: list[str] = []
    try:
        p_estensioni = await cliente.estensioni(p.esterno_id)
    except NonOfferto:
        p_estensioni = None
    topic, troncato = await cliente.topic(p.esterno_id)
    if troncato:
        avvisi.append(f"Il progetto ha più di {len(topic)} segnalazioni: lette le prime")
    visti: set[str] = set()
    for t in topic:
        guid = BCF.guid_valido(t.get("guid"))
        if guid is None:
            avvisi.append(f"Segnalazione «{pulito(t.get('title'), 80)}» saltata: il GUID non è valido")
            continue
        visti.add(guid)
        try:
            await _un_topic(sessioni, cliente, c, p, t, guid, fuso, conti, avvisi, tutto)
        except NonOfferto:  # tolta fra l'elenco e la lettura
            visti.discard(guid)
    async with sessioni() as db:
        if not troncato:
            for a in (await db.scalars(select(AcdatSegnalazione).where(AcdatSegnalazione.progetto_id == p.id, AcdatSegnalazione.stato != SPARITA))).all():
                if a.guid not in visti:
                    a.stato = SPARITA
                    conti["sparite"] += 1
        q = await db.get(AcdatProgetto, p.id)
        if q is not None and p_estensioni is not None:
            q.estensioni = p_estensioni
        if any(conti[k] for k in ("create", "aggiornate", "conflitti", "sparite")) or utente:
            registra(db, c, "segnalazioni_lette", utente=utente, direzione=ENTRATA, oggetto=p.nome, dettaglio={**conti, "avvisi": avvisi[:20]},
                     esito="parziale" if conti["conflitti"] else "ok")  # fmt: skip
        await db.commit()
    return {**conti, "avvisi": avvisi[:50]}


def _quale(p: AcdatProgetto, a: AcdatSegnalazione | None, guid: str) -> tuple:
    """La segnalazione di AURA: quella già legata (il servizio può averle dato un GUID suo), altrimenti lo stesso GUID."""
    return BimSegnalazione.ente_id == p.ente_id, BimSegnalazione.id == a.segnalazione_id if a is not None and a.segnalazione_id else BimSegnalazione.guid == guid


async def _un_topic(sessioni, cliente, c, p, t, guid, fuso, conti, avvisi, tutto) -> None:
    async with sessioni() as db:
        a = await db.scalar(select(AcdatSegnalazione).where(AcdatSegnalazione.progetto_id == p.id, AcdatSegnalazione.guid == guid))
    if a is not None and a.stato == ELIMINATA_QUI:
        return
    remota, modificato = da_topic(t, fuso), _testo(t.get("modified_date"), 50)
    uguale = a is not None and a.remota == remota and a.remoto_modificato == modificato and modificato is not None and a.stato != SPARITA
    commenti, viste = [], []
    if tutto or not uguale:  # tutte le richieste prima di aprire la transazione
        diversi_guid = (a.guid_diversi or {}) if a is not None else {}
        if K.usabile(c, "bcf.commenti"):
            commenti = [x for x in await cliente.commenti(p.esterno_id, str(t["guid"])) if BCF.guid_valido(x.get("guid"))]
        if K.usabile(c, "bcf.viste"):
            gia = set(diversi_guid)
            async with sessioni() as db:
                if (testo := await db.scalar(select(BimSegnalazione.viste).where(*_quale(p, a, guid)))):
                    gia |= {v["guid"] for v in json.loads(testo)}
            for v in await cliente.viste(p.esterno_id, str(t["guid"])):
                g = BCF.guid_valido(v.get("guid"))
                if g is None or g in gia:
                    continue
                try:
                    viste.append(BCF.normalizza_vista({k: x for k, x in (await cliente.vista_intera(p.esterno_id, str(t["guid"]), v)).items()
                                                       if k not in ("format_version", "immagine")}))  # fmt: skip
                except BCF.BcfNonValido as e:
                    avvisi.append(f"«{remota['titolo'][:80]}»: una vista non è stata presa ({e})")

    async with sessioni() as db:
        a = await db.scalar(select(AcdatSegnalazione).where(AcdatSegnalazione.progetto_id == p.id, AcdatSegnalazione.guid == guid).with_for_update())
        s = await db.scalar(select(BimSegnalazione).options(undefer(BimSegnalazione.viste)).where(*_quale(p, a, guid)).with_for_update())
        if a is None:
            a = AcdatSegnalazione(ente_id=p.ente_id, progetto_id=p.id, guid=guid, stato=ALLINEATA)
            db.add(a)
        a.guid_esterno, a.id_server = str(t["guid"])[:100], _testo(t.get("server_assigned_id"), 100)
        esito = "invariate"
        if s is not None and s.eliminato_il is not None:
            a.segnalazione_id, a.stato, a.remota, a.remoto_modificato = s.id, ELIMINATA_QUI, remota, modificato
            await db.commit()
            return
        if s is None:
            s = BimSegnalazione(id=str(uuid.uuid4()), ente_id=p.ente_id, guid=guid, origine="bcf", sede_id=p.sede_id, contratto_id=p.contratto_id,
                                extra=_extra(t), viste=None, creato_da=(_testo(t.get("creation_author")) or BCF.AUTORE)[:255],
                                creato_il=BCF._data(_testo(t.get("creation_date")), fuso) or adesso(),
                                modificato_da=_testo(t.get("modified_author"), 255), aggiornato_il=BCF._data(modificato, fuso))  # fmt: skip
            scrivi(s, remota)
            await numera(db, p.ente_id, s, "numero", BimSegnalazione.ente_id == p.ente_id)
            a.base, a.stato, esito = remota, ALLINEATA, "create"
        else:
            qui = da_aura(s)
            cambiata_la, cambiata_qui = diversi(a.base, remota) if a.base else ["prima volta"], diversi(a.base, qui) if a.base else ["prima volta"]
            if not diversi(qui, remota):
                a.base, a.stato = remota, ALLINEATA
            elif a.base and not cambiata_qui:
                scrivi(s, remota)
                s.modificato_da, s.aggiornato_il = (_testo(t.get("modified_author")) or BCF.AUTORE)[:255], BCF._data(modificato, fuso) or adesso()
                a.base, a.stato, esito = remota, ALLINEATA, "aggiornate"
            elif a.base and not cambiata_la:
                a.stato = MODIFICATA_QUI
            else:
                esito = "conflitti" if a.stato != CONFLITTO or a.remota != remota else "invariate"
                a.stato = CONFLITTO
        a.segnalazione_id, a.remota, a.remoto_modificato, a.allineata_il = s.id, remota, modificato, adesso()
        aggiunte = await _aggiungi(db, s, a, commenti, viste, fuso, avvisi)
        conti["commenti"] += aggiunte[0]
        conti["viste"] += aggiunte[1]
        if esito == "invariate" and any(aggiunte):
            esito = "aggiornate"
        conti[esito] += 1
        await db.commit()


async def _aggiungi(db, s: BimSegnalazione, a: AcdatSegnalazione, commenti: list[dict], viste: list[dict], fuso, avvisi: list[str]) -> tuple[int, int]:
    """Commenti e viste che AURA non ha. I commenti qui non si modificano: se di là il testo è cambiato si aggiorna."""
    altri, n = a.guid_diversi or {}, 0
    gia = {x.guid: x for x in (await db.scalars(select(BimCommento).where(BimCommento.segnalazione_id == s.id))).all()}
    for x in commenti:
        g = BCF.guid_valido(x["guid"])
        g, testo = altri.get(g, g), _testo(x.get("comment"), 20_000) or ""
        vista = BCF.guid_valido(x.get("viewpoint_guid"))
        if (c := gia.get(g)) is not None:
            c.testo = testo or c.testo
            continue
        gia[g] = BimCommento(segnalazione_id=s.id, guid=g, testo=testo, vista_guid=altri.get(vista, vista),
                             autore=(_testo(x.get("author")) or BCF.AUTORE)[:255], data=BCF._data(_testo(x.get("date")), fuso) or adesso())  # fmt: skip
        db.add(gia[g])
        n += 1
    presenti = viste_di(s)
    ids = {v["guid"] for v in presenti}
    nuove = [v for v in viste if v["guid"] not in ids and v["guid"] not in altri]
    while nuove:
        testo = json.dumps([*presenti, *nuove], ensure_ascii=False)
        if len(testo) <= MAX_VISTE:
            s.viste = testo
            break
        nuove.pop()
        avvisi.append(f"«{s.titolo[:80]}»: troppe immagini, una vista non è stata presa")
    return n, len(nuove)


# --- conflitti ---------------------------------------------------------------------------------------------------


def confronto(a: AcdatSegnalazione, s: BimSegnalazione | None) -> list[dict[str, Any]]:
    """I campi diversi fra AURA e ACDat, con il valore dell'ultimo allineamento."""
    qui = da_aura(s) if s is not None else {}
    return [{"campo": k, "nome": NOMI[k], "aura": qui.get(k), "acdat": (a.remota or {}).get(k), "prima": (a.base or {}).get(k) if a.base else None}
            for k in diversi(qui, a.remota)]  # fmt: skip


def impronta_confronto(a: AcdatSegnalazione, s: BimSegnalazione | None) -> str:
    """Di quello che la persona ha visto: se intanto cambia, la scelta non vale più."""
    return impronta([confronto(a, s), a.remoto_modificato])


def risolvi(a: AcdatSegnalazione, s: BimSegnalazione, tieni: str, utente: str) -> None:
    """`acdat`: in AURA vanno i valori dell'ACDat. `aura`: restano quelli di AURA, da inviare (con anteprima e conferma)."""
    if tieni == "acdat":
        scrivi(s, a.remota)
        s.modificato_da, s.aggiornato_il = utente, adesso()
        a.base, a.stato = dict(a.remota), ALLINEATA
    else:
        a.base = dict(a.remota)
        a.stato = MODIFICATA_QUI if diversi(da_aura(s), a.remota) else ALLINEATA


# --- da AURA all'ACDat ---------------------------------------------------------------------------------------------


def impronta(dati: Any) -> str:
    return hashlib.sha256(json.dumps(dati, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _vista_da_inviare(v: dict[str, Any]) -> dict[str, Any] | None:
    corpo = {k: x for k, x in v.items() if k in ("guid", "index", "orthogonal_camera", "perspective_camera", "lines", "clipping_planes", "snapshot", "components")}
    if corpo.get("perspective_camera") and corpo.get("orthogonal_camera"):  # una sola telecamera
        corpo.pop("orthogonal_camera")
    telecamera = corpo.get("perspective_camera") or corpo.get("orthogonal_camera")
    if not telecamera:  # senza telecamera è ammessa solo l'immagine
        corpo = {k: x for k, x in corpo.items() if k in ("guid", "index", "snapshot")}
    return corpo if telecamera or corpo.get("snapshot") else None


async def piano(sessioni, cliente: ClienteAcdat, c: AcdatCollegamento, p: AcdatProgetto, ids: list[str], fuso: ZoneInfo) -> list[dict[str, Any]]:
    """Che cosa partirebbe per ogni segnalazione, letto lo stato di adesso dell'ACDat. Non cambia niente da nessuna parte."""
    K.richiedi(c, "bcf.segnalazioni")
    async with sessioni() as db:
        righe = (await db.scalars(select(BimSegnalazione).options(undefer(BimSegnalazione.viste)).where(
            BimSegnalazione.id.in_(ids[:MAX_INVIO]), BimSegnalazione.ente_id == p.ente_id, BimSegnalazione.eliminato_il.is_(None))
            .order_by(BimSegnalazione.numero))).all()  # fmt: skip
        legami = {a.segnalazione_id: a for a in (await db.scalars(select(AcdatSegnalazione).where(
            AcdatSegnalazione.progetto_id == p.id, AcdatSegnalazione.segnalazione_id.in_([s.id for s in righe])))).all()}  # fmt: skip
        commenti: dict[str, list[BimCommento]] = {}
        for x in (await db.scalars(select(BimCommento).where(BimCommento.segnalazione_id.in_([s.id for s in righe])).order_by(BimCommento.data))).all():
            commenti.setdefault(x.segnalazione_id, []).append(x)
    try:
        estensioni = await cliente.estensioni(p.esterno_id)
    except ErroreAcdat:
        estensioni = p.estensioni or {}
    return [await _voce_piano(cliente, c, p, s, legami.get(s.id), commenti.get(s.id, []), estensioni, fuso) for s in righe]


async def _voce_piano(cliente, c, p, s, a, commenti, estensioni, fuso) -> dict[str, Any]:
    qui, avvisi = da_aura(s), []
    voce: dict[str, Any] = {"segnalazione_id": s.id, "guid": s.guid, "numero": s.numero, "titolo": s.titolo, "azione": "niente", "campi": [], "corpo": None,
                            "commenti": [], "viste": [], "avvisi": avvisi}  # fmt: skip
    esterno = a.guid_esterno if a is not None else s.guid
    if a is not None and a.stato == CONFLITTO:
        return voce | {"azione": "conflitto", "motivo": "Risolvi prima il conflitto nella scheda Segnalazioni"}
    try:
        attuale = await cliente.leggi_topic(p.esterno_id, esterno)
    except NonOfferto:
        attuale = None
    la_commenti: set[str | None] = set()
    la_viste: set[str | None] = set()
    altri = {v: k for k, v in ((a.guid_diversi or {}) if a is not None else {}).items()}
    if attuale is None:
        if a is not None:
            return voce | {"azione": "conflitto", "motivo": "Nell'ACDat questa segnalazione non c'è più"}
        if not K.usabile(c, "bcf.crea_segnalazioni"):
            return voce | {"azione": "non_permesso", "motivo": K.con_prove(c)["bcf.crea_segnalazioni"]["motivo"]}
        pieni = [k for k in CAMPI if qui[k]]
        voce.update(azione="crea", campi=[{"nome": NOMI[k], "prima": None, "dopo": qui[k]} for k in pieni],
                    corpo={"guid": s.guid, **_per_topic(qui, pieni, fuso)})  # fmt: skip
        cambiati = pieni
    else:
        remota = da_topic(attuale, fuso)
        cambiati = diversi(qui, remota)
        if a is None and cambiati:
            return voce | {"azione": "conflitto", "motivo": "Nell'ACDat c'è già una segnalazione con lo stesso GUID e dati diversi: aggiorna dall'ACDat"}
        if a is not None and diversi(a.base, remota) and cambiati:
            return voce | {"azione": "conflitto", "motivo": "Nel frattempo è cambiata anche nell'ACDat: aggiorna dall'ACDat e risolvi il conflitto"}
        if cambiati and not K.usabile(c, "bcf.modifica_segnalazioni"):
            return voce | {"azione": "non_permesso", "motivo": K.con_prove(c)["bcf.modifica_segnalazioni"]["motivo"]}
        permesse = (attuale.get("authorization") or {}).get("topic_actions") if isinstance(attuale.get("authorization"), dict) else None
        if cambiati and isinstance(permesse, list) and "update" not in permesse:
            return voce | {"azione": "non_permesso", "motivo": "L'ACDat dice che l'account collegato non può modificare questa segnalazione"}
        if cambiati:
            voce.update(azione="modifica", campi=[{"nome": NOMI[k], "prima": remota[k], "dopo": qui[k]} for k in cambiati],
                        corpo={**{k: attuale[k] for k in _DA_RIPETERE if attuale.get(k) is not None}, **_per_topic(qui, cambiati, fuso)})  # fmt: skip
        la_commenti = {BCF.guid_valido(x.get("guid")) for x in await cliente.commenti(p.esterno_id, esterno)} if commenti else set()
        la_viste = {BCF.guid_valido(x.get("guid")) for x in await cliente.viste(p.esterno_id, esterno)} if s.viste else set()
    voce["topic"] = str((attuale or {}).get("guid") or s.guid)
    voce["remoto"] = [remota, _testo(attuale.get("modified_date"))] if attuale is not None else None
    for v in viste_di(s):
        if v["guid"] in la_viste or altri.get(v["guid"]) in la_viste:
            continue
        if (corpo := _vista_da_inviare(v)) is None:
            continue
        if not K.usabile(c, "bcf.crea_viste"):
            avvisi.append("Le viste non partono: l'ACDat non lo permette")
            break
        foto = (corpo.get("snapshot") or {}).get("snapshot_data") or ""
        voce["viste"].append({"guid": v["guid"], "impronta": impronta(corpo), "immagine_kb": round(len(foto) * 3 / 4 / 1024), "corpo": corpo})
    for x in commenti:
        if x.guid in la_commenti or altri.get(x.guid) in la_commenti or not x.testo.strip():
            continue
        if not K.usabile(c, "bcf.crea_commenti"):
            avvisi.append("I commenti non partono: l'ACDat non lo permette")
            break
        corpo = {"guid": x.guid, "comment": x.testo}
        if x.vista_guid:
            corpo["viewpoint_guid"] = altri.get(x.vista_guid, x.vista_guid)
        voce["commenti"].append({"guid": x.guid, "testo": x.testo, "autore": x.autore, "data": x.data.isoformat(), "corpo": corpo})
    if voce["azione"] == "niente" and (voce["commenti"] or voce["viste"]):
        voce["azione"] = "aggiungi"
    for k in cambiati:
        noti = estensioni.get(_VOCABOLARI.get(k, ""))
        valori = qui[k] if isinstance(qui[k], list) else [qui[k]] if qui[k] else []
        if noti is not None and (fuori := [x for x in valori if x not in noti]):
            avvisi.append(f"{NOMI[k]}: «{', '.join(fuori)}» non è tra i valori del progetto ({', '.join(noti[:12]) or 'nessuno'}): l'ACDat può rifiutarlo")
    if voce["commenti"]:
        avvisi.append("Nell'ACDat i commenti risulteranno scritti dall'account collegato, non dagli autori di AURA")
    return voce


def pubblico(voci: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Il piano da mostrare: senza i corpi delle richieste e le immagini."""
    return [{**{k: v for k, v in x.items() if k not in ("corpo", "remoto", "topic")},
             "viste": [{"guid": v["guid"], "immagine_kb": v["immagine_kb"]} for v in x["viste"]],
             "commenti": [{k: y[k] for k in ("testo", "autore", "data")} for y in x["commenti"]]} for x in voci]  # fmt: skip


def impronta_piano(c: AcdatCollegamento, p: AcdatProgetto, voci: list[dict[str, Any]]) -> str:
    """Di tutto ciò che partirebbe, verso dove, e dello stato dell'ACDat su cui si basa."""
    return impronta([c.url_base, p.esterno_id, [[x["guid"], x["azione"], x["corpo"], x.get("remoto"), [v["impronta"] for v in x["viste"]],
                                                 [y["corpo"] for y in x["commenti"]]] for x in voci]])  # fmt: skip


def testo_uscita(voci: list[dict[str, Any]]) -> str:
    """Il testo che esce, per il controllo delle uscite (common/riservatezza)."""
    fuori = []
    for x in voci:
        if x["corpo"]:
            fuori += [str(v) for v in x["corpo"].values() if isinstance(v, str | list)]
        fuori += [y["testo"] for y in x["commenti"]]
    return "\n".join(fuori)


async def esegui(sessioni, cliente: ClienteAcdat, c: AcdatCollegamento, p: AcdatProgetto, voci: list[dict[str, Any]], fuso: ZoneInfo,
                 utente: str) -> dict[str, Any]:  # fmt: skip
    """Manda il piano confermato. Ogni segnalazione si salva appena riuscita: un errore a metà non fa rimandare le altre."""
    esiti = []
    for x in voci:
        if x["azione"] not in ("crea", "modifica", "aggiungi"):
            continue
        fatto: dict[str, Any] = {"numero": x["numero"], "titolo": x["titolo"], "azione": x["azione"], "commenti": 0, "viste": 0, "errore": None}
        topic, risposta, diversi_guid = x["topic"], None, {}
        try:
            if x["azione"] == "crea":
                risposta = await _provata(sessioni, c, "bcf.crea_segnalazioni", cliente.crea_topic(p.esterno_id, x["corpo"]))
                topic = str(risposta.get("guid") or topic)
            elif x["azione"] == "modifica":
                risposta = await _provata(sessioni, c, "bcf.modifica_segnalazioni", cliente.cambia_topic(p.esterno_id, topic, x["corpo"]))
            for v in x["viste"]:
                r = await _provata(sessioni, c, "bcf.crea_viste", cliente.crea_vista(p.esterno_id, topic, v["corpo"]))
                fatto["viste"] += 1
                if (g := BCF.guid_valido(r.get("guid"))) and g != v["guid"]:
                    diversi_guid[g] = v["guid"]
            nuovi = {v: k for k, v in diversi_guid.items()}
            for y in x["commenti"]:
                corpo = {**y["corpo"], **({"viewpoint_guid": nuovi[g]} if (g := y["corpo"].get("viewpoint_guid")) in nuovi else {})}
                r = await _provata(sessioni, c, "bcf.crea_commenti", cliente.crea_commento(p.esterno_id, topic, corpo))
                fatto["commenti"] += 1
                if (g := BCF.guid_valido(r.get("guid"))) and g != y["guid"]:
                    diversi_guid[g] = y["guid"]
        except ErroreAcdat as e:
            fatto["errore"] = ("Nell'ACDat c'è già una segnalazione con questo GUID: aggiorna dall'ACDat" if isinstance(e, Rifiutata) and e.stato == 409
                               else str(e))  # fmt: skip
        fatto["parziale"] = bool(fatto["errore"] and (risposta is not None or fatto["viste"] or fatto["commenti"]))
        if fatto["errore"] is None or fatto["parziale"]:
            await _dopo_invio(sessioni, cliente, p, x, topic, risposta, diversi_guid, fuso)
        async with sessioni() as db:
            registra(db, c, "segnalazione_inviata", utente=utente, direzione=USCITA, oggetto=f"n. {x['numero']} – {x['titolo']}",
                     esito="ok" if fatto["errore"] is None else "parziale" if fatto["parziale"] else "errore",
                     dettaglio={"progetto": p.nome, "azione": x["azione"], "guid": x["guid"], "campi": [y["nome"] for y in x["campi"]],
                                "commenti": fatto["commenti"], "viste": fatto["viste"], "errore": fatto["errore"]})  # fmt: skip
            await db.commit()
        esiti.append(fatto)
    return {"segnalazioni": esiti, "riuscite": sum(e["errore"] is None for e in esiti), "non_riuscite": sum(e["errore"] is not None for e in esiti)}


async def _provata(sessioni, c: AcdatCollegamento, chiave: str, richiesta):
    """Esegue e annota l'esito della prova, se non si sapeva."""
    errore = None
    try:
        return await richiesta
    except ErroreAcdat as e:
        errore = e
        raise
    finally:
        await annota(sessioni, c, chiave, errore)


async def annota(sessioni, c: AcdatCollegamento, chiave: str, errore: ErroreAcdat | None = None) -> None:
    # un 404 della BCF API può voler dire che manca il progetto o il topic, non la funzione
    if isinstance(errore, NonOfferto) and errore.stato == 404 and chiave.startswith("bcf."):
        return
    prima = (c.prove or {}).get(chiave) or {}
    if errore is None and prima.get("esito") == K.SI:
        return
    async with sessioni() as db:
        riga = await db.scalar(select(AcdatCollegamento).where(AcdatCollegamento.id == c.id).with_for_update())
        if riga is not None:
            K.segna_prova(riga, chiave, errore)
            c.prove = riga.prove
            await db.commit()


async def _dopo_invio(sessioni, cliente, p, x, topic: str, risposta, diversi_guid: dict[str, str], fuso) -> None:
    """Il nuovo punto di partenza è quello che l'ACDat dice di avere adesso."""
    try:
        t = await cliente.leggi_topic(p.esterno_id, topic)
    except ErroreAcdat:
        t = risposta or {}
    async with sessioni() as db:
        s = await db.scalar(select(BimSegnalazione).where(BimSegnalazione.id == x["segnalazione_id"]))
        a = await db.scalar(select(AcdatSegnalazione).where(AcdatSegnalazione.progetto_id == p.id, AcdatSegnalazione.guid == (BCF.guid_valido(topic) or x["guid"]))
                            .with_for_update())  # fmt: skip
        if a is None:
            a = AcdatSegnalazione(ente_id=p.ente_id, progetto_id=p.id, guid=BCF.guid_valido(topic) or x["guid"], segnalazione_id=x["segnalazione_id"])
            db.add(a)
        a.guid_esterno = topic[:100]
        a.segnalazione_id = x["segnalazione_id"]
        if t.get("title"):
            remota = da_topic(t, fuso)
            a.remota, a.base, a.remoto_modificato = remota, remota, _testo(t.get("modified_date"), 50)
            a.id_server = _testo(t.get("server_assigned_id"), 100) or a.id_server
        a.guid_diversi = {**(a.guid_diversi or {}), **diversi_guid} or None
        a.stato = MODIFICATA_QUI if s is not None and a.remota and diversi(da_aura(s), a.remota) else ALLINEATA
        a.allineata_il = adesso()
        await db.commit()
