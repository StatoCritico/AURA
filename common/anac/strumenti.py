"""Strumenti MCP dei contratti pubblici dell'ente (servizio mcp-anac, progettazione/aura_anac.md). Sola lettura.

- `cerca_contratti`       CIG dell'ente per parole dell'oggetto, anno, CUP, CPV, importo, centro di costo;
- `scheda_cig`            tutto ciò che ANAC ha su un CIG, con il contratto di AURA;
- `verifica_cig`          codice di controllo, presenza in ANAC (copia, poi servizio in linea), correzioni;
- `confronta_registro`    contratti di AURA contro ANAC: dati mancanti e valori diversi;
- `contratti_operatore`   contratti dell'ente con un operatore economico;
- `schede_mancanti`       contratti di AURA senza aggiudicazione, avvio o fine in ANAC;
- `stato_aggiornamento`   quanto è recente la copia e che cosa manca agli open data.

Leggono la copia locale (tabelle anac_*); solo `verifica_cig` può chiedere ad ANAC in linea. I codici fiscali
delle persone fisiche non escono mai.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.anac import confronto as C
from common.anac import in_linea
from common.anac import modelli as M
from common.anac.aggiorna import giorno
from common.archivi.anac import ATTRIBUZIONE, norma_cf
from common.contratti.cig import cig_valido, correzioni_possibili, messaggio_cig, normalizza
from common.mcp_server.protocollo import ErroreStrumento

MASSIMO = 100
AVVISO_ASSENZA = ("Negli open data di ANAC mancano quasi tutti i micro-affidamenti (scheda AD5) e per gli SmartCIG c'è solo "
                  "l'anagrafica: un CIG assente non è per forza sbagliato né non comunicato.")  # fmt: skip
CF_PERSONA = re.compile(r"^[A-Z]{6}[0-9A-Z]{2}[A-Z][0-9A-Z]{2}[A-Z][0-9A-Z]{3}[A-Z]$")


@dataclass
class Ambito:
    ente_id: str
    ente_codice: str
    dbn: AsyncSession | None = None  # contratti di AURA; None se non sono di questo ente
    cerca_in_linea: Callable[[str], Awaitable[dict[str, Any] | None]] = in_linea.cerca


@dataclass
class Definizione:
    nome: str
    titolo: str
    descrizione: str
    schema: dict[str, Any]
    funzione: Callable[[AsyncSession, Ambito, dict[str, Any]], Awaitable[dict[str, Any]]]


def pulisci(v: Any) -> Any:
    """JSON senza vuoti e senza codici fiscali di persone."""
    if isinstance(v, dict):
        return {k: p for k, x in v.items() if (p := pulisci(x)) not in (None, "", [], {})}
    if isinstance(v, (list, tuple)):
        return [pulisci(x) for x in v]
    if isinstance(v, str) and CF_PERSONA.match(v.strip().upper()):
        return "(codice fiscale di persona fisica, non mostrato)"
    if isinstance(v, datetime):
        return v.isoformat()
    return C.leggibile(v)


async def _base(db: AsyncSession, amb: Ambito) -> dict[str, Any]:
    imp = await M.impostazioni(db, amb.ente_id)
    if imp is None or not await db.scalar(select(M.AnacCig.id).where(M.AnacCig.ente_id == amb.ente_id).limit(1)):
        raise ErroreStrumento("La copia dei dati ANAC non è ancora stata scaricata: Archivi → Server MCP → Contratti "
                              "pubblici (ANAC) → «Aggiorna ora»")  # fmt: skip
    return {"ente": amb.ente_codice, "fonte": ATTRIBUZIONE,
            "copia_aggiornata_il": imp.ultimo_scaricamento.isoformat() if imp.ultimo_scaricamento else None}  # fmt: skip


def _dbn(amb: Ambito) -> AsyncSession:
    if amb.dbn is None:
        raise ErroreStrumento("I contratti di AURA non sono disponibili per questo ente")
    return amb.dbn


def _riga(x: M.AnacCig) -> dict[str, Any]:
    return {"cig": x.cig, "smartcig": x.smartcig or None, "anno": x.anno, "data": x.data_pubblicazione, "oggetto": x.oggetto,
            "natura": x.natura, "importo_lotto": x.importo, "procedura": x.procedura, "esito": x.esito, "cpv": x.cpv,
            "centro_costo": x.centro_costo, "cig_accordo_quadro": x.cig_accordo_quadro}  # fmt: skip


async def _per_cig(amb: Ambito) -> dict[str, C.Voce]:
    return {v.cig: v for v in await C.cig_di_aura(amb.dbn)} if amb.dbn is not None else {}


# --------------------------------------------------------------------------- strumenti

async def cerca_contratti(db: AsyncSession, amb: Ambito, a: dict[str, Any]) -> dict[str, Any]:
    base = await _base(db, amb)
    X = M.AnacCig
    q = select(X).where(X.ente_id == amb.ente_id)
    for parola in (a.get("testo") or "").split():
        q = q.where(or_(X.oggetto.icontains(parola, autoescape=True), X.oggetto_gara.icontains(parola, autoescape=True)))
    if a.get("anno"):
        q = q.where(X.anno == a["anno"])
    if a.get("natura"):
        q = q.where(X.natura == a["natura"].upper())
    if a.get("cpv"):
        q = q.where(X.cpv.startswith(re.sub(r"\D", "", a["cpv"])[:8].rstrip("0") or "0"))
    if a.get("centro_costo"):
        q = q.where(X.centro_costo.icontains(a["centro_costo"], autoescape=True))
    if a.get("importo_da") is not None:
        q = q.where(X.importo >= Decimal(str(a["importo_da"])))
    if a.get("importo_a") is not None:
        q = q.where(X.importo <= Decimal(str(a["importo_a"])))
    if a.get("cup"):
        cup = normalizza(a["cup"])
        con_cup = [s.cig for s in (await db.scalars(select(M.AnacScheda).where(
            M.AnacScheda.ente_id == amb.ente_id, M.AnacScheda.tipo == "cup"))).all() if s.dati.get("cup", "").upper() == cup]  # fmt: skip
        q = q.where(X.cig.in_(con_cup[:5000]))
    di_aura = await _per_cig(amb)
    if a.get("solo_in_aura"):
        _dbn(amb)
        q = q.where(X.cig.in_(list(di_aura)))
    totale, somma = await _totali(db, q)
    limite = min(int(a.get("limite") or 20), MASSIMO)
    righe = (await db.scalars(q.order_by(X.data_pubblicazione.desc(), X.cig).limit(limite))).all()
    return pulisci({**base, "trovati": totale, "somma_importi_lotto": somma, "mostrati": len(righe), "contratti": [
        _riga(x) | {"contratto_aura": di_aura[x.cig].nome if x.cig in di_aura else None} for x in righe]})  # fmt: skip


async def _totali(db: AsyncSession, q) -> tuple[int, Any]:
    s = q.subquery()
    return tuple((await db.execute(select(func.count(), func.sum(s.c.importo)).select_from(s))).one())


async def scheda_cig(db: AsyncSession, amb: Ambito, a: dict[str, Any]) -> dict[str, Any]:
    base = await _base(db, amb)
    cig = normalizza(a["cig"])
    anac = (await C.cig_di(db, amb.ente_id, [cig])).get(cig)
    schede = (await C.schede_di(db, amb.ente_id, [cig])).get(cig, {})
    voce = (await _per_cig(amb)).get(cig)
    if anac is None and not schede:
        raise ErroreStrumento(f"CIG {cig} non presente nella copia dei dati ANAC dell'ente: provare con verifica_cig. {AVVISO_ASSENZA}")
    return pulisci({
        **base, "cig": cig, "anagrafica": (_riga(anac) | {"oggetto_gara": anac.oggetto_gara, "importo_sicurezza": anac.importo_sicurezza,
                                                          "numero_gara": anac.numero_gara, "cui": anac.cui, "pnrr": anac.pnrr,
                                                          "stato": anac.stato, "altri_dati": anac.dati}) if anac else None,
        "schede": {t: schede[t] for t in M.TIPI_SCHEDA if t in schede},
        "schede_assenti": [t for t in ("aggiudicazioni", "avvio-contratto", "fine-contratto") if t not in schede],
        "contratto_aura": voce.nome if voce else None,
        "avviso": "Per gli SmartCIG ANAC pubblica solo l'anagrafica." if anac is not None and anac.smartcig else None})  # fmt: skip


async def verifica_cig(db: AsyncSession, amb: Ambito, a: dict[str, Any]) -> dict[str, Any]:
    cig = normalizza(a["cig"])
    valido = cig_valido(cig)
    di_aura = await _per_cig(amb)
    r: dict[str, Any] = {"ente": amb.ente_codice, "fonte": ATTRIBUZIONE, "cig": cig, "codice_di_controllo": "valido" if valido
                         else messaggio_cig(cig), "contratto_aura": di_aura[cig].nome if cig in di_aura else None}  # fmt: skip
    if not valido:
        proposte = correzioni_possibili(cig, 20)
        presenti = await C.cig_di(db, amb.ente_id, proposte)
        r["trovato"] = False
        r["correzioni_presenti_in_anac"] = [_riga(x) for x in presenti.values()]
        r["altre_correzioni_possibili"] = [p for p in proposte if p not in presenti][:5]
        return pulisci(r)
    locale = (await C.cig_di(db, amb.ente_id, [cig])).get(cig)
    if locale is not None and not a.get("in_linea"):
        return pulisci({**r, "trovato": True, "origine": "copia locale", "dati": _riga(locale)})
    try:
        dati = await amb.cerca_in_linea(cig)
    except in_linea.NonRaggiungibile as e:
        return pulisci({**r, "trovato": True if locale else None, "dati": _riga(locale) if locale else None,
                        "avviso": f"Servizio in linea di ANAC non raggiungibile ({e}): esito dalla sola copia locale. {AVVISO_ASSENZA}"})  # fmt: skip
    if dati is None:
        return pulisci({**r, "trovato": bool(locale), "dati": _riga(locale) if locale else None, "origine": "ANAC in linea",
                        "avviso": "ANAC in linea non ha questo CIG."})  # fmt: skip
    imp = await M.impostazioni(db, amb.ente_id)
    altro_ente = bool(imp and imp.codice_fiscale and dati.get("cf_stazione_appaltante")
                      and norma_cf(dati["cf_stazione_appaltante"]) != norma_cf(imp.codice_fiscale))  # fmt: skip
    return pulisci({**r, "trovato": True, "origine": "ANAC in linea", "dati": dati,
                    "avviso": "Il CIG è di un'altra stazione appaltante." if altro_ente else None})  # fmt: skip


def _filtra(voci: list[C.Voce], a: dict[str, Any]) -> list[C.Voce]:
    """Per anno del contratto e per testo (codice o titolo)."""
    if a.get("anno"):
        voci = [v for v in voci if v.contratto is not None and v.contratto.anno == a["anno"]]
    for parola in (a.get("contratto") or "").upper().split():
        voci = [v for v in voci if parola in v.nome.upper()]
    return voci


async def confronta_registro(db: AsyncSession, amb: Ambito, a: dict[str, Any]) -> dict[str, Any]:
    base = await _base(db, amb)
    voci = _filtra(await C.confronta(db, _dbn(amb), amb.ente_id), a)
    tipo = a.get("tipo") or "differenze"
    assenti = [v for v in voci if v.anac is None and not v.schede]
    scelte = {"differenze": [v for v in voci if v.differenze], "mancanti": [v for v in voci if v.mancanti],
              "assenti": assenti, "note": [v for v in voci if v.note]}[tipo]  # fmt: skip
    limite = min(int(a.get("limite") or 30), MASSIMO)
    righe = []
    for v in scelte[:limite]:
        riga: dict[str, Any] = {"cig": v.cig, "contratto": v.nome}
        if tipo == "differenze":
            riga["differenze"] = {C.ETICHETTE[k]: {"aura": C.leggibile(p), "anac": C.leggibile(d)} for k, (p, d) in v.differenze.items()}
        elif tipo == "mancanti":
            riga["dati_anac"] = {C.ETICHETTE[k]: x for k, x in v.mancanti.items()}
        riga["note"] = v.note
        righe.append(riga)
    return pulisci({**base, "cig_in_aura": len(voci), "con_differenze": sum(bool(v.differenze) for v in voci),
                    "con_dati_da_completare": sum(bool(v.mancanti) for v in voci), "assenti_da_anac": len(assenti),
                    "tipo": tipo, "mostrati": len(righe), "su": len(scelte), "righe": righe,
                    "avviso": AVVISO_ASSENZA if tipo == "assenti" else
                    "Le differenze non dicono chi ha ragione. Per importare: Archivi → Popola da banche dati → Contratti."})  # fmt: skip


async def contratti_operatore(db: AsyncSession, amb: Ambito, a: dict[str, Any]) -> dict[str, Any]:
    base = await _base(db, amb)
    cercato = " ".join(a["operatore"].upper().split())
    if len(cercato) < 3:
        raise ErroreStrumento("Indicare almeno tre lettere della denominazione, o la partita IVA")
    codice = norma_cf(cercato)
    per_codice = bool(re.fullmatch(r"\d{11}", codice) or CF_PERSONA.match(codice))
    trovati: dict[str, dict[str, Any]] = {}
    q = select(M.AnacScheda).where(M.AnacScheda.ente_id == amb.ente_id, M.AnacScheda.tipo == "aggiudicatari")
    async for s in await db.stream_scalars(q):
        nome, cf = s.dati.get("denominazione") or "", norma_cf(s.dati.get("codice_fiscale"))
        if (cf == codice) if per_codice else all(p in nome.upper() for p in cercato.split()):
            trovati[s.cig] = {"operatore": nome, "codice_fiscale": cf, "ruolo": s.dati.get("ruolo")}
    if not trovati:
        return pulisci({**base, "trovati": 0, "avviso": "Nessun contratto: gli SmartCIG e i micro-affidamenti non hanno "
                                                        "l'aggiudicatario negli open data di ANAC."})  # fmt: skip
    codici = list(trovati)
    anac = await C.cig_di(db, amb.ente_id, codici)
    schede = await C.schede_di(db, amb.ente_id, codici, ["aggiudicazioni"])
    di_aura = await _per_cig(amb)
    righe, somma = [], Decimal(0)
    for c in codici:
        aggiudicato = C.riassunto(None, schede.get(c, {})).get("aggiudicato")
        somma += aggiudicato or 0
        x = anac.get(c)
        righe.append({**(_riga(x) if x else {"cig": c}), **trovati[c], "importo_aggiudicato": aggiudicato,
                      "contratto_aura": di_aura[c].nome if c in di_aura else None})  # fmt: skip
    righe.sort(key=lambda r: str(r.get("data") or ""), reverse=True)
    operatori = sorted({f"{t['operatore']} ({t['codice_fiscale']})" if not CF_PERSONA.match(t["codice_fiscale"]) else t["operatore"]
                        for t in trovati.values()})  # fmt: skip
    return pulisci({**base, "trovati": len(righe), "operatori": operatori[:30], "somma_aggiudicata": somma,
                    "contratti": righe[:min(int(a.get("limite") or 30), MASSIMO)],
                    "avviso": "Somma dei soli CIG con una sola aggiudicazione comunicata; SmartCIG e micro-affidamenti esclusi."})  # fmt: skip


async def schede_mancanti(db: AsyncSession, amb: Ambito, a: dict[str, Any]) -> dict[str, Any]:
    base = await _base(db, amb)
    voci = _filtra(await C.confronta(db, _dbn(amb), amb.ente_id), a)
    oggi = date.today()
    gruppi: dict[str, list[C.Voce]] = {"senza_aggiudicazione": [], "senza_avvio": [], "termine_passato_senza_fine": []}
    for v in voci:
        if v.anac is None or v.anac.smartcig:
            continue
        if "aggiudicazioni" not in v.schede:
            gruppi["senza_aggiudicazione"].append(v)
        elif "avvio-contratto" not in v.schede:
            gruppi["senza_avvio"].append(v)
        elif "fine-contratto" not in v.schede:
            termini = [t for x in v.schede["avvio-contratto"] if (t := giorno(x.get("data_termine_contrattuale")))]
            if termini and max(termini) < oggi:
                gruppi["termine_passato_senza_fine"].append(v)
    limite = min(int(a.get("limite") or 30), MASSIMO)
    return pulisci({**base, "conteggi": {k: len(x) for k, x in gruppi.items()}, "elenco": {
        k: [{"cig": v.cig, "contratto": v.nome, "data_cig": v.anac.data_pubblicazione, "importo_lotto": v.anac.importo}
            for v in x[:limite]] for k, x in gruppi.items()},
        "avviso": "Secondo gli open data, che ANAC aggiorna una volta al mese: prima di sollecitare controllare la "
                  "piattaforma. Il termine passato può dipendere da proroghe non comunicate."})  # fmt: skip


async def stato_aggiornamento(db: AsyncSession, amb: Ambito, _a: dict[str, Any]) -> dict[str, Any]:
    imp = await M.impostazioni(db, amb.ente_id)
    X, S, F = M.AnacCig, M.AnacScheda, M.AnacFile
    anni = (await db.execute(select(X.anno, func.count()).where(X.ente_id == amb.ente_id).group_by(X.anno).order_by(X.anno))).all()
    schede = dict((await db.execute(select(S.tipo, func.count()).where(S.ente_id == amb.ente_id).group_by(S.tipo))).all())
    n_file, ultimo = (await db.execute(select(func.count(), func.max(F.data_fonte)).where(F.ente_id == amb.ente_id))).one()
    dati = {"ente": amb.ente_codice, "fonte": ATTRIBUZIONE, "scaricata": bool(anni), "cig_per_anno": {str(a): n for a, n in anni},
            "schede": schede, "file_letti": n_file, "ultimo_file_anac": ultimo, "avviso": AVVISO_ASSENZA}  # fmt: skip
    if imp is not None:
        dati |= {"ultima_verifica": imp.ultima_verifica, "ultimo_scaricamento": imp.ultimo_scaricamento, "esito": imp.esito,
                 "messaggio": imp.messaggio, "in_corso": imp.avanzamento if imp.in_corso_dal else None}  # fmt: skip
    return pulisci(dati)


# --------------------------------------------------------------------------- definizioni

def _schema(obbligatori: tuple[str, ...] = (), **proprieta: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": proprieta, "required": list(obbligatori), "additionalProperties": False}


_ANNO = {"type": "integer", "minimum": 2000, "maximum": 2100}
_LIMITE = {"type": "integer", "minimum": 1, "maximum": MASSIMO, "description": "Righe da mostrare"}
_CIG = {"type": "string", "minLength": 8, "maxLength": 14, "description": "CIG o SmartCIG (10 caratteri)"}
_FILTRI = {"anno": _ANNO | {"description": "Anno del contratto in AURA"},
           "contratto": {"type": "string", "maxLength": 200, "description": "Codice o parole del titolo del contratto"},
           "limite": _LIMITE}  # fmt: skip

STRUMENTI = [
    Definizione("cerca_contratti", "Cerca contratti dell'ente", "Cerca fra i CIG dell'ente pubblicati da ANAC.", _schema(
        testo={"type": "string", "maxLength": 200, "description": "Parole dell'oggetto (tutte)"}, anno=_ANNO,
        natura={"type": "string", "enum": ["LAVORI", "SERVIZI", "FORNITURE"]}, cup={"type": "string", "maxLength": 15},
        cpv={"type": "string", "maxLength": 12, "description": "Codice CPV o sua parte iniziale"},
        centro_costo={"type": "string", "maxLength": 200}, importo_da={"type": "number"}, importo_a={"type": "number"},
        solo_in_aura={"type": "boolean", "description": "Solo i CIG dei contratti presenti in AURA"}, limite=_LIMITE), cerca_contratti),
    Definizione("scheda_cig", "Scheda di un CIG", "Tutti i dati ANAC di un CIG dell'ente: anagrafica, aggiudicazione, "
                "aggiudicatari, CUP, avvio, SAL, varianti, subappalti, fine, collaudo.", _schema(("cig",), cig=_CIG), scheda_cig),
    Definizione("verifica_cig", "Verifica un CIG", "Controlla se un CIG è scritto bene ed esiste in ANAC (copia locale, poi "
                "servizio in linea, che ha anche RUP e micro-affidamenti); se è sbagliato propone le correzioni.", _schema(
        ("cig",), cig=_CIG, in_linea={"type": "boolean", "description": "Chiedi comunque ad ANAC in linea"}), verifica_cig),
    Definizione("confronta_registro", "Confronta AURA con ANAC", "Contratti di AURA contro ANAC: valori diversi, dati che "
                "mancano in AURA, CIG assenti da ANAC, casi da vedere a mano.", _schema(
        tipo={"type": "string", "enum": ["differenze", "mancanti", "assenti", "note"]}, **_FILTRI), confronta_registro),
    Definizione("contratti_operatore", "Contratti di un operatore", "Contratti dell'ente aggiudicati a un operatore economico, "
                "per denominazione o partita IVA.", _schema(
        ("operatore",), operatore={"type": "string", "minLength": 3, "maxLength": 200}, limite=_LIMITE), contratti_operatore),
    Definizione("schede_mancanti", "Schede mancanti in ANAC", "Contratti di AURA per cui ANAC non ha l'aggiudicazione, l'avvio o "
                "(a termine passato) la fine.", _schema(**_FILTRI), schede_mancanti),
    Definizione("stato_aggiornamento", "Stato della copia ANAC", "Quando è stata aggiornata la copia, CIG per anno, schede "
                "presenti e limiti degli open data.", _schema(), stato_aggiornamento),
]  # fmt: skip
