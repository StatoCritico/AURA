"""AURA – Affitti (23/12/2026): quadro, scadenze, morosità, rate, aggiornamento ISTAT, rimborsi condominiali, rendimento degli
immobili da reddito, controllo delle aste, indagini, elenco per la trasparenza.

Le tabelle si leggono e si scrivono con la griglia di Patrimonio (/api/v1/patrimonio/affitti_<tabella>). Qui i calcoli
(common/affitti), senza IA. Ogni rapporto ha la stessa forma: messaggio, colonne, righe; con `formato=xlsx` si scarica.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from http import HTTPStatus
from typing import Any

from flask import Blueprint, request
from sqlalchemy import select

from auth.gruppi import permesso, richiede_voce
from deps import db, db_dati, ente_id, richiede_ente_dati, utente
from routers.bozze import BozzaNuova, crea_bozza, redattore_atti
from web import ErroreApi, allegato
from common import gruppi as G
from common.affitti import analisi as A
from common.affitti import calcoli as C
from common.affitti import documenti as D
from common.affitti import foi as FOI
from common.affitti import modelli as M
from common.affitti.impostazioni import impostazioni, intestazione, predefinita
from common.models import ModelloAtto, Struttura
from common.dati_ente import scrittura
from common.patrimonio import fogli as F
from common.patrimonio.tabelle import serializza

bp = Blueprint("affitti", __name__, url_prefix="/api/v1/affitti")
VERSO = "any(attive,passive)"
_n = A._n
Colonne = list[tuple[str, str, str]]  # campo, etichetta, tipo (testo, euro, numero, data, percento)


def _intero(nome: str, predefinito: int, minimo: int, massimo: int) -> int:
    try:
        n = int(request.args.get(nome) or predefinito)
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"{nome}: numero intero") from e
    if not minimo <= n <= massimo:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"{nome}: da {minimo} a {massimo}")
    return n


async def _dati() -> A.Dati:
    richiede_ente_dati()
    return await A.leggi(db_dati())


async def _visibili(righe: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Solo le righe delle schede di Affitti che l'utente può vedere."""
    vedo = {s: G.basta(await permesso(f"affitti.{s}"), G.MOSTRA) for s in {r["scheda"] for r in righe}}
    return [r for r in righe if vedo[r["scheda"]]]


async def _rapporto(nome: str, scheda: str, colonne: Colonne, righe: list[dict[str, Any]], messaggio: str, **altro: Any):
    if request.args.get("formato") == "xlsx":
        if not G.basta(await permesso(f"affitti.{scheda}"), G.USA):
            raise ErroreApi(HTTPStatus.FORBIDDEN, "Per scaricare serve «Usa» su questa scheda di Affitti")
        corpo = [[float(v) if v.__class__.__name__ == "Decimal" else v for v in (r.get(c) for c, _, _ in colonne)] for r in righe]
        return allegato(F.scrivi("xlsx", [e for _, e, _ in colonne], corpo, nome), F.FORMATI["xlsx"], f"affitti_{nome}.xlsx")
    return {"messaggio": messaggio, "colonne": [{"campo": c, "etichetta": e, "tipo": t} for c, e, t in colonne],
            "righe": [{k: serializza(v) for k, v in r.items()} for r in righe], **altro}  # fmt: skip


@bp.get("/quadro")
@richiede_voce("affitti", "mostra", scheda=lambda k: "quadro")
async def quadro():
    return {"voci": [{**v, "valore": serializza(v["valore"])} for v in await _visibili(A.quadro(await _dati()))]}


@bp.get("/scadenze")
@richiede_voce("affitti", "mostra", scheda=lambda k: "scadenze")
async def scadenze():
    """Scadenze di contratti, garanzie, imposte, rate da pagare, condomini e aste entro `entro` giorni, comprese quelle passate."""
    entro = _intero("entro", 180, 1, 3660)
    righe = await _visibili(A.scadenze(await _dati(), entro))
    passate = sum(1 for r in righe if r["giorni"] < 0)
    return await _rapporto("scadenze", "scadenze", [
        ("data", "Data", "data"), ("giorni", "Giorni", "numero"), ("tipo", "Scadenza", "testo"), ("soggetto", "Riguarda", "testo"),
        ("sede", "Sede", "testo"), ("dettaglio", "Dettaglio", "testo")], righe,
        f"{_n(passate, 'passata', 'passate')}, {len(righe) - passate} entro {entro} giorni.")  # fmt: skip


@bp.get("/indagini")
@richiede_voce("affitti", "mostra", scheda=lambda k: "indagini")
async def indagini():
    """Anomalie da verificare su contratti, canoni, immobili, condomini e aste."""
    righe = await _visibili(A.indagini(await _dati()))
    return await _rapporto("indagini", "indagini", [
        ("gravita", "Gravità", "testo"), ("controllo", "Controllo", "testo"), ("soggetto", "Riguarda", "testo"), ("sede", "Sede", "testo"),
        ("dettaglio", "Che cosa risulta", "testo")], righe,
        f"{_n(len(righe), 'segnalazione', 'segnalazioni')}, {sum(1 for r in righe if r['gravita'] == 'alta')} con gravità alta. "
        "Sono verifiche automatiche sui dati inseriti: AURA non cambia nulla.")  # fmt: skip


@bp.get(f"/<{VERSO}:verso>/morosita")
@richiede_voce("affitti", "mostra", scheda=lambda k: k["verso"])
async def morosita(verso: str):
    """Rate scadute e non pagate, per contratto, con gli interessi legali maturati a oggi."""
    righe = A.morosita(await _dati(), verso)
    return await _rapporto(f"arretrati_{verso}", verso, [
        ("contratto", "Contratto", "testo"), ("sede", "Sede", "testo"), ("rate", "Rate", "numero"), ("dovuto", "Dovuto", "euro"),
        ("dal", "Dal", "data"), ("giorni", "Giorni", "numero"), ("interessi", "Interessi legali", "euro"), ("sollecito", "Ultimo sollecito", "data"),
        ("prescrizione", "Prescrizione", "data"), ("note", "Note", "testo")], righe,
        f"{_n(len(righe), 'contratto', 'contratti')} con rate scadute. La prescrizione conta 5 anni dalla scadenza o dall'ultimo "
        "sollecito, che la interrompe solo se è una messa in mora.")  # fmt: skip


@bp.get(f"/<{VERSO}:verso>/istat")
@richiede_voce("affitti", "mostra", scheda=lambda k: k["verso"])
async def istat(verso: str):
    """Aggiornamenti ISTAT maturati e non ancora applicati."""
    righe = A.aggiornamenti(await _dati(), verso)
    for r in righe:
        r["esito"] = {"da_applicare": "da applicare", "manca_indice": f"manca l'indice {r['indice']}", "invariato": "canone invariato"}[r["stato"]]
    passive = " Per le passive è l'aumento che il locatore può chiedere: applicalo solo dopo la richiesta." if verso == "passive" else ""
    return await _rapporto(f"istat_{verso}", verso, [
        ("contratto", "Contratto", "testo"), ("sede", "Sede", "testo"), ("ricorrenza", "Dal", "data"), ("indice", "Indice", "testo"),
        ("variazione", "FOI", "percento"), ("percentuale", "Quota", "percento"), ("canone_prima", "Canone", "euro"),
        ("canone_dopo", "Nuovo canone", "euro"), ("aumento", "Aumento annuo", "euro"), ("esito", "Esito", "testo"), ("avvisi", "Avvisi", "testo")],
        righe, f"{_n(len(righe), 'contratto', 'contratti')} con l'aggiornamento maturato.{passive}")  # fmt: skip


def _scelti(corpo: dict) -> set[int]:
    try:
        ids = {int(x) for x in corpo.get("contratti") or []}
    except (TypeError, ValueError) as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "contratti: elenco di id") from e
    if not ids:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scegli almeno un contratto")
    return ids


@bp.post(f"/<{VERSO}:verso>/istat")
@richiede_voce("affitti", "usa", scheda=lambda k: k["verso"])
async def applica_istat(verso: str):
    """Applica l'aggiornamento ai `contratti` scelti: canone nuovo, storico, e rate non pagate dalla ricorrenza in poi."""
    scelti = _scelti(request.get_json(silent=True) or {})
    d, s, chi = await _dati(), db_dati(), utente().username
    proposte = {p["id"]: p for p in A.aggiornamenti(d, verso) if p["stato"] in ("da_applicare", "invariato")}
    if mancano := scelti - set(proposte):
        raise ErroreApi(HTTPStatus.CONFLICT, f"Aggiornamento non più applicabile a {_n(len(mancano), 'contratto', 'contratti')}: ricarica l'elenco")
    rate = 0
    for c in d.contratti[verso]:
        if c.id not in scelti:
            continue
        p = proposte[c.id]
        nel_vecchio = {(x["periodo_dal"], x["periodo_al"]): x["importo"] for a in range(p["ricorrenza"].year, d.oggi.year + 2) for x in C.rate(c, a, d.oggi)}
        c.canone_annuo, c.ultimo_aggiornamento = p["canone_dopo"], p["ricorrenza"]
        scrittura.segna_modifica(c, chi)
        nel_nuovo = {(x["periodo_dal"], x["periodo_al"]): x["importo"] for a in range(p["ricorrenza"].year, d.oggi.year + 2) for x in C.rate(c, a, d.oggi)}
        for r in d.rate[verso].get(c.id, []):
            k = (r.periodo_dal, r.periodo_al)
            # solo le rate generate da AURA, non pagate e con l'importo di prima: quelle corrette a mano non si toccano
            if r.voce == M.CANONE and not r.pagato and r.periodo_dal and r.periodo_dal >= p["ricorrenza"] and C.euro(r.importo) == nel_vecchio.get(k):
                r.importo = nel_nuovo[k]
                scrittura.segna_modifica(r, chi)
                rate += 1
        await scrittura.inserisci(s, M.Aggiornamento, chi, {
            "verso": verso, "contratto_id": c.id, "data": p["ricorrenza"], "indice": p["indice"], "variazione": p["variazione"],
            "percentuale": p["percentuale"], "canone_prima": p["canone_prima"], "canone_dopo": p["canone_dopo"]})  # fmt: skip
    await s.commit()
    return {"aggiornati": len(scelti), "rate": rate}


@bp.route(f"/<{VERSO}:verso>/rate", methods=["GET"])
@richiede_voce("affitti", "mostra", scheda=lambda k: k["verso"])
async def anteprima_rate(verso: str):
    """Rate del canone dell'`anno` che mancano: anteprima di ciò che crea il POST."""
    d = await _dati()
    anno = _intero("anno", d.oggi.year, 2000, 2100)
    righe = _rate_mancanti(d, verso, anno)
    senza = [A.etichetta(verso, c) for c in d.attivi(verso) if c.tipo != M.COMODATO and not c.canone_annuo]
    ferme = [A.etichetta(verso, c) for c in d.attivi(verso) if c.canone_annuo and not C.rate(c, anno, d.oggi)]
    note = (f" Senza canone: {', '.join(senza[:5])}." if senza else "") + (f" Contratto finito prima: {', '.join(ferme[:5])}." if ferme else "")
    return await _rapporto(f"rate_{verso}_{anno}", verso, [
        ("contratto", "Contratto", "testo"), ("periodo_dal", "Dal", "data"), ("periodo_al", "Al", "data"), ("scadenza", "Scadenza", "data"),
        ("importo", "Importo", "euro")], righe, f"{_n(len(righe), 'rata', 'rate')} da creare per il {anno}.{note}")  # fmt: skip


def _rate_mancanti(d: A.Dati, verso: str, anno: int) -> list[dict[str, Any]]:
    uscita = []
    for c in d.attivi(verso):
        ci_sono = [(r.periodo_dal, r.periodo_al or r.periodo_dal) for r in d.rate[verso].get(c.id, []) if r.voce == M.CANONE and r.periodo_dal]
        for x in C.rate(c, anno, d.oggi):
            if not any(dal <= x["periodo_al"] and al >= x["periodo_dal"] for dal, al in ci_sono):  # nessun periodo coperto due volte
                uscita.append({"id": c.id, "contratto": A.etichetta(verso, c), **x})
    return uscita


@bp.post(f"/<{VERSO}:verso>/rate")
@richiede_voce("affitti", "usa", scheda=lambda k: k["verso"])
async def crea_rate(verso: str):
    """Crea le rate mancanti dell'`anno`. Rilanciata non crea doppioni."""
    d, s = await _dati(), db_dati()
    anno = _intero("anno", d.oggi.year, 2000, 2100)
    righe = _rate_mancanti(d, verso, anno)
    for x in righe:
        await scrittura.inserisci(s, A.VERSI[verso][1], utente().username, {
            "contratto_id": x["id"], "voce": M.CANONE, "periodo_dal": x["periodo_dal"], "periodo_al": x["periodo_al"],
            "scadenza": x["scadenza"], "importo": x["importo"]})  # fmt: skip
    await s.commit()
    return {"create": len(righe), "anno": anno}


@bp.get("/condomini/rimborsi")
@richiede_voce("affitti", "mostra", scheda=lambda k: "condomini")
async def rimborsi():
    """Quote delle spese condominiali da chiedere o già chieste ai conduttori."""
    righe = A.da_recuperare(await _dati())
    return await _rapporto("rimborsi", "condomini", [
        ("condominio", "Condominio", "testo"), ("conduttore", "Conduttore", "testo"), ("esercizio", "Esercizio", "testo"),
        ("descrizione", "Spesa", "testo"), ("importo", "Quota dell'ente", "euro"), ("quota", "A carico del conduttore", "euro"),
        ("resta", "Da rimborsare", "euro"), ("richiesta", "Chiesto il", "data"), ("limite", "Entro il", "data"), ("stato", "Stato", "testo")],
        righe, f"{_n(len(righe), 'quota', 'quote')} da recuperare. Il conduttore paga entro due mesi dalla richiesta (L. 392/1978, art. 9).")  # fmt: skip


@bp.get("/immobili")
@richiede_voce("affitti", "mostra", scheda=lambda k: "reddito")
async def immobili():
    """Rendimento degli immobili da reddito, con i costi dell'`anno`."""
    d = await _dati()
    anno = _intero("anno", d.oggi.year, 2000, 2100)
    righe = A.immobili(d, anno)
    return await _rapporto("rendimento", "reddito", [
        ("sede", "Immobile", "testo"), ("comune", "Comune", "testo"), ("stato", "Stato", "testo"), ("canone", "Canone annuo", "euro"),
        ("mercato", "Canone di mercato", "euro"), ("scostamento", "Scostamento", "percento"), ("nota", "Nota", "testo"), ("valore", "Valore", "euro"),
        ("costi", f"Costi {anno}", "euro"), ("lordo", "Resa lorda", "percento"), ("netto", "Resa netta", "percento")], righe,
        f"{_n(len(righe), 'immobile', 'immobili')}. Valore e canone di mercato vengono dalle stime degli ultimi {A.STIMA_ANNI} anni; i costi "
        "sono quelli inseriti più le spese condominiali non rimborsate. I comodati sono gratuiti per titolo: niente confronto con il mercato.")  # fmt: skip


@bp.get("/aste/controlli")
@richiede_voce("affitti", "mostra", scheda=lambda k: "aste")
async def controlli_aste():
    """Che cosa manca a ogni asta prima dell'avviso, offerte ricevute e migliore offerta ammessa."""
    righe = A.aste(await _dati())
    return await _rapporto("aste", "aste", [
        ("asta", "Asta", "testo"), ("stato", "Stato", "testo"), ("base", "Base", "euro"), ("manca", "Manca prima dell'avviso", "testo"),
        ("offerte", "Offerte", "numero"), ("ammesse", "Ammesse", "numero"), ("migliore", "Migliore ammessa", "euro"),
        ("offerente", "Offerente", "testo"), ("note", "Da verificare", "testo")], righe, f"{_n(len(righe), 'asta', 'aste')} in elenco.")  # fmt: skip


@bp.get("/trasparenza")
@richiede_voce("affitti", "mostra", scheda=lambda k: "quadro")
async def trasparenza():
    """Canoni versati e percepiti nell'`anno` (D.Lgs. 33/2013, art. 30), senza i nomi delle controparti."""
    d = await _dati()
    anno = _intero("anno", date.today().year, 2000, 2100)
    righe = await _visibili(A.trasparenza(d, anno))
    return await _rapporto(f"canoni_{anno}", "quadro", [
        ("tipo", "Canone", "testo"), ("immobile", "Immobile", "testo"), ("indirizzo", "Indirizzo", "testo"), ("comune", "Comune", "testo"),
        ("contratto", "Tipo di contratto", "testo"), ("canone", "Canone annuo", "euro"), ("importo", f"Importo {anno}", "euro")], righe,
        f"{_n(len(righe), 'contratto', 'contratti')} nel {anno}. L'importo somma le rate del canone pagate nell'anno.",
        in_costruzione=d.in_costruzione.come_dict())  # fmt: skip


# --------------------------------------------------------------------------- indice FOI dall'ISTAT (24/12/2026)

async def _stato_foi() -> dict[str, Any]:
    i = await impostazioni(db(), ente_id())
    anno, mese = FOI.mese_atteso(date.today())
    da_poco = i is not None and i.foi_ultimo is not None and datetime.now() - i.foi_ultimo < timedelta(minutes=10)
    in_corso = i is not None and (i.foi_richiesto is not None or i.foi_esito == FOI.IN_CORSO and da_poco)
    return {"in_corso": in_corso, "ultimo": serializza(i.foi_ultimo) if i else None,
            "esito": i.foi_esito if i else None, "messaggio": i.foi_messaggio if i else None,
            "manca": None if (anno, mese) in await FOI.presenti(db_dati()) else f"{mese:02d}/{anno}"}  # fmt: skip


@bp.get("/indici/istat")
@richiede_voce("affitti", "mostra", scheda=lambda k: "indici")
async def stato_foi():
    """Ultimo controllo dell'indice FOI e mese che manca."""
    richiede_ente_dati()
    return await _stato_foi()


@bp.post("/indici/istat")
@richiede_voce("affitti", "usa", scheda=lambda k: "indici")
async def aggiorna_foi():
    """Chiede l'aggiornamento: lo esegue il worker entro un minuto, perché l'ISTAT può rispondere dopo più di un minuto."""
    richiede_ente_dati()
    i = await impostazioni(db(), ente_id(), crea=True)
    i.foi_richiesto = datetime.now()
    await db().commit()
    return await _stato_foi(), HTTPStatus.ACCEPTED


# --------------------------------------------------------------------------- documenti (24/12/2026)

async def _strutture() -> list[Struttura]:
    return list((await db().scalars(select(Struttura).where(Struttura.ente_id == ente_id(), Struttura.attiva.is_(True)).order_by(Struttura.descrizione))).all())


async def _modelli() -> dict[str, ModelloAtto]:
    """I modelli degli affitti importati e attivi, per codice; di ogni codice la versione più recente."""
    righe = (await db().scalars(select(ModelloAtto).where(
        ModelloAtto.ente_id == ente_id(), ModelloAtto.attivo.is_(True), ModelloAtto.codice.in_(list(D.DOCUMENTI))).order_by(ModelloAtto.versione))).all()  # fmt: skip
    return {m.codice: m for m in righe}


@bp.get("/documenti")
@richiede_voce("affitti", "mostra", scheda=lambda k: "documenti")
async def documenti():
    """Modelli di documento degli affitti, da quali tabelle si creano e intestazione in uso."""
    richiede_ente_dati()
    ci_sono, strutture = await _modelli(), await _strutture()
    i, usata, pred = await impostazioni(db(), ente_id()), await intestazione(db(), ente_id()), predefinita(strutture)
    return {
        "modelli": [{"codice": c, "titolo": t, "tabelle": list(tab), "installato": c in ci_sono,
                     "descrizione": (ci_sono[c].definizione_json or {}).get("descrizione") if c in ci_sono else None} for c, (t, tab) in D.DOCUMENTI.items()],
        "intestazione": {"scelta": i.struttura_id if i else None, "usata": usata.descrizione if usata else None,
                         "predefinita": pred.descrizione if pred else None,
                         "mancano": [e for e, v in (("responsabile", usata.responsabile), ("qualifica", usata.qualifica), ("PEC", usata.pec),
                                                    ("e-mail", usata.peo), ("telefono", usata.telefono)) if not v] if usata else []},
        "strutture": [{"id": s.id, "nome": s.descrizione} for s in strutture],
    }  # fmt: skip


@bp.put("/documenti/intestazione")
@richiede_voce("affitti", "usa", scheda=lambda k: "documenti")
async def scegli_intestazione():
    """La struttura che intesta i documenti degli affitti; `struttura_id` vuoto = la predefinita."""
    scelta = (request.get_json(silent=True) or {}).get("struttura_id") or None
    if scelta is not None and scelta not in {s.id for s in await _strutture()}:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Struttura inesistente o non attiva")
    i = await impostazioni(db(), ente_id(), crea=True)
    i.struttura_id = scelta
    await db().commit()
    return {"scelta": scelta}


@bp.post("/documenti")
@redattore_atti
@richiede_voce("affitti", "usa", scheda=lambda k: "documenti")
async def crea_documento():
    """Un atto libero dal `modello`; con `tabella` e `id` i dati della riga sono già compilati. Si completa in Atti."""
    corpo = request.get_json(silent=True) or {}
    codice, tabella, riga = str(corpo.get("modello") or ""), corpo.get("tabella"), None
    if codice not in D.DOCUMENTI:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Documento sconosciuto")
    modello = (await _modelli()).get(codice)
    if modello is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Modello non ancora importato: carica il pacchetto «Documenti degli affitti» da Amministrazione → Pacchetti")
    d = await _dati()
    if tabella is not None:
        if tabella not in D.DOCUMENTI[codice][1]:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Questo documento non si crea da qui")
        if not G.basta(await permesso(f"affitti.{M.TABELLE[tabella].scheda}"), G.MOSTRA):
            raise ErroreApi(HTTPStatus.FORBIDDEN, "Non puoi vedere questa scheda di Affitti")
        righe = {"affitti_attive": d.contratti["attive"], "affitti_passive": d.contratti["passive"], "affitti_aste": d.aste, "affitti_offerte": d.offerte}[tabella]
        riga = next((x for x in righe if x.id == corpo.get("id")), None)
        if riga is None:
            raise ErroreApi(HTTPStatus.NOT_FOUND, "Riga non trovata: forse è stata chiusa")
    risposte, valori = D.compila(modello.definizione_json or {}, d, tabella, riga, await intestazione(db(), ente_id()))
    bozza, precompilati = await crea_bozza(db(), BozzaNuova(modello_id=modello.id), risposte, valori)
    return {"id": bozza.id, "precompilati": precompilati}, HTTPStatus.CREATED
