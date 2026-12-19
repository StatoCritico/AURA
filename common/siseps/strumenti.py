"""Strumenti MCP dei dati SISEPS (servizio mcp-siseps, progettazione/aura_siseps.md).

Leggono solo la copia locale (tabelle siseps_*, aggiornate dal worker), mai ReportER in tempo reale.
Un ente per server (`Ambito.ente_id`). Strumenti (sola lettura):

- `elenca_strutture`     presidi e stabilimenti dell'azienda, con comune, distretto e sedi di AURA abbinate;
- `posti_letto`          posti letto per anno (al 31/12; anno in corso: ultimo mese) per stabilimento,
                         presidio, disciplina, distretto o sede, con il regime di ricovero;
- `giornate_degenza`     giornate di degenza, accessi in day hospital, dimessi e degenza media;
- `stato_aggiornamento`  fonte, ultimo controllo, ultima variazione, ultimo scaricamento, anni presenti.

Livello di dettaglio: il dato più fine di SISEPS è lo **stabilimento** (l'ospedale fisico) per disciplina.
Le sedi di AURA si collegano agli stabilimenti con gli abbinamenti (siseps_abbinamenti): quando uno
stabilimento corrisponde a più sedi, o l'abbinamento è a livello di presidio, il dato vale per quelle sedi
insieme e il risultato lo dice negli `avvisi` (nessuna ripartizione inventata, decisione dell'utente del
19/12/2026).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.mcp_server.protocollo import ErroreStrumento
from common.siseps import modelli as M

FONTE = ("SISEPS – ReportER, Regione Emilia-Romagna (Anagrafe strutture: posti letto per bilancio annuale; "
         "banca dati SDO: giornate e dimessi), copia locale di AURA")  # fmt: skip
MAX_RIGHE = 500
NON_ABBINATO = "(non abbinato a sedi di AURA)"
RAGGRUPPAMENTI = ("stabilimento", "presidio", "disciplina", "distretto", "sede", "azienda",
                  "stabilimento_disciplina")  # fmt: skip


@dataclass
class Ambito:
    ente_id: str
    ente_codice: str


@dataclass
class Definizione:
    nome: str
    titolo: str
    descrizione: str
    schema: dict[str, Any]
    funzione: Callable[[AsyncSession, Ambito, dict[str, Any]], Awaitable[dict[str, Any]]]
    extra: dict[str, Any] = field(default_factory=dict)


def _testo(v: Any) -> str:
    return " ".join(str(v or "").upper().split())


def _contiene(valore: str | None, cercato: str | None) -> bool:
    return not cercato or _testo(cercato) in _testo(valore)


async def _base(db: AsyncSession, amb: Ambito, **dati: Any) -> dict[str, Any]:
    imp = await M.impostazioni(db, amb.ente_id)
    return {"ente": amb.ente_codice, "azienda": imp.azienda if imp else None, **dati, "fonte": FONTE,
            "copia_aggiornata_il": imp.ultimo_scaricamento.isoformat() if imp and imp.ultimo_scaricamento else None,
            "data_ora": datetime.now().replace(microsecond=0).isoformat()}  # fmt: skip


# --------------------------------------------------------------------------- strutture e abbinamenti

@dataclass
class Strutture:
    per_nome: dict[tuple[str, str], M.SisepsStruttura]
    sedi: dict[str, list[dict[str, Any]]]  # struttura_id → sedi abbinate

    def stabilimento(self, nome: str) -> M.SisepsStruttura | None:
        return self.per_nome.get((M.STABILIMENTO, nome))

    def presidio(self, nome: str) -> M.SisepsStruttura | None:
        return self.per_nome.get((M.PRESIDIO, nome))

    def sedi_di(self, stabilimento: str, presidio: str) -> tuple[list[dict[str, Any]], str]:
        """Sedi dello stabilimento (o, in mancanza, del suo presidio) e il livello dell'abbinamento."""
        st = self.stabilimento(stabilimento)
        if st is not None and self.sedi.get(st.id):
            return self.sedi[st.id], M.STABILIMENTO
        p = self.presidio(presidio)
        if p is not None and self.sedi.get(p.id):
            return self.sedi[p.id], M.PRESIDIO
        return [], ""


async def _strutture(db: AsyncSession, ente_id: str) -> Strutture:
    righe = (await db.scalars(select(M.SisepsStruttura).where(M.SisepsStruttura.ente_id == ente_id))).all()
    sedi: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for a in (await db.scalars(select(M.SisepsAbbinamento).where(M.SisepsAbbinamento.ente_id == ente_id)
                               .order_by(M.SisepsAbbinamento.sede_codice))).all():  # fmt: skip
        sedi[a.struttura_id].append({"id": a.sede_id, "codice": a.sede_codice, "denominazione": a.sede_denominazione,
                                     "comune": a.sede_comune, "confermato": a.confermato, "origine": a.origine})  # fmt: skip
    return Strutture({(s.livello, s.nome): s for s in righe}, sedi)


def _etichetta_sedi(sedi: list[dict[str, Any]]) -> str:
    return " + ".join(f"{s['codice']} {s['denominazione'] or ''}".strip() for s in sedi) or NON_ABBINATO


# --------------------------------------------------------------------------- filtri comuni

_FILTRI = {
    "anno": {"type": "integer", "minimum": 1990, "maximum": 2100,
             "description": "Anno (predefinito: il più recente disponibile). Posti letto: al 31/12; anno in corso: "
                            "all'ultimo giorno dell'ultimo mese disponibile. Degenze: anno di dimissione."},
    "anni": {"type": "array", "items": {"type": "integer"}, "maxItems": 10,
             "description": "Più anni insieme, per confronti (in alternativa ad anno)."},
    "presidio": {"type": "string", "maxLength": 200, "description": "Presidio ospedaliero (anche parte del nome)."},
    "stabilimento": {"type": "string", "maxLength": 200,
                     "description": "Stabilimento = ospedale fisico (anche parte del nome, es. «CATTOLICA»)."},
    "sede": {"type": "string", "maxLength": 200,
             "description": "Sede di AURA: codice (es. 4A01) o parte della denominazione; vale tramite gli abbinamenti."},
    "disciplina": {"type": "string", "maxLength": 100,
                   "description": "Disciplina: codice ministeriale (es. 026) o parte del nome (es. MEDICINA)."},
    "distretto": {"type": "string", "maxLength": 100,
                  "description": "Distretto di ubicazione dello stabilimento (anche parte del nome del distretto)."},
    "tipo": {"type": "string", "enum": ["tutte", "pubbliche", "private"],
             "description": "Strutture pubbliche (dell'azienda e IRCCS pubblici), private accreditate o tutte "
                            "(predefinito: tutte, come i totali di SISEPS per l'azienda)."},
    "raggruppa": {"type": "string", "enum": list(RAGGRUPPAMENTI),
                  "description": "Livello del risultato (predefinito: stabilimento)."},
}  # fmt: skip


async def _anni(db: AsyncSession, modello, ente_id: str, args: dict[str, Any]) -> list[int]:
    disponibili = sorted((await db.scalars(select(modello.anno).where(modello.ente_id == ente_id).distinct())).all(),
                         reverse=True)  # fmt: skip
    if not disponibili:
        raise ErroreStrumento("Nessun dato nella copia locale: il worker non ha ancora scaricato SISEPS "
                              "(vedi stato_aggiornamento)")
    chiesti = args.get("anni") or ([args["anno"]] if args.get("anno") else [disponibili[0]])
    mancanti = [a for a in chiesti if a not in disponibili]
    if mancanti and len(mancanti) == len(chiesti):
        raise ErroreStrumento(f"Anni non disponibili: {', '.join(map(str, mancanti))} (presenti: "
                              f"{', '.join(map(str, disponibili))})")
    return [a for a in chiesti if a in disponibili]


def _sedi_cercate(st: Strutture, cercata: str) -> tuple[set[str], list[str]]:
    """Strutture (id) abbinate alla sede cercata e avvisi."""
    c = _testo(cercata)
    ids = {sid for sid, sedi in st.sedi.items() for s in sedi
           if _testo(s["codice"]) == c or c in _testo(s["denominazione"])}  # fmt: skip
    avvisi = []
    if not ids:
        avvisi.append(f"Nessuna struttura SISEPS è abbinata alla sede «{cercata}»: gli abbinamenti si fanno in "
                      "Archivi → Server MCP → Dati ospedalieri SISEPS.")  # fmt: skip
    return ids, avvisi


def _filtra(righe: list, st: Strutture, args: dict[str, Any]) -> tuple[list, list[str]]:
    avvisi: list[str] = []
    ids_sede: set[str] | None = None
    if args.get("sede"):
        ids_sede, avvisi = _sedi_cercate(st, args["sede"])
    tipo = args.get("tipo") or "tutte"
    disc = _testo(args.get("disciplina"))
    scelte = []
    for r in righe:
        s = st.stabilimento(r.stabilimento)
        p = st.presidio(r.presidio)
        if not _contiene(r.presidio, args.get("presidio")) or not _contiene(r.stabilimento, args.get("stabilimento")):
            continue
        if disc and not (r.disciplina_codice == disc.zfill(3) if disc.isdigit() else disc in _testo(r.disciplina)):
            continue
        if args.get("distretto") and not _contiene(s.distretto if s else None, args["distretto"]):
            continue
        pubblica = s.pubblica if s is not None else None
        if tipo == "pubbliche" and pubblica is False or tipo == "private" and pubblica is not False:
            continue
        if ids_sede is not None and not ({s.id if s else None, p.id if p else None} & ids_sede):
            continue
        scelte.append(r)
    if ids_sede:
        avvisi += _avvisi_sedi(scelte, st)
    return scelte, avvisi


def _avvisi_sedi(righe: list, st: Strutture) -> list[str]:
    avvisi, visti = [], set()
    for r in righe:
        if (r.presidio, r.stabilimento) in visti:
            continue
        visti.add((r.presidio, r.stabilimento))
        sedi, livello = st.sedi_di(r.stabilimento, r.presidio)
        if livello == M.PRESIDIO:
            avvisi.append(f"«{r.stabilimento}» è abbinato alle sedi solo tramite il presidio «{r.presidio}»: il dato "
                          f"è dello stabilimento e vale per {_etichetta_sedi(sedi)} insieme.")
        elif len(sedi) > 1:
            avvisi.append(f"Il dato di «{r.stabilimento}» vale per più sedi insieme ({_etichetta_sedi(sedi)}): "
                          "SISEPS non lo divide per sede.")
        if any(not s["confermato"] for s in sedi):
            avvisi.append(f"L'abbinamento di «{r.stabilimento}» alle sedi è una proposta di AURA non ancora confermata.")
    return avvisi


def _chiave(r, st: Strutture, raggruppa: str) -> dict[str, Any]:
    if raggruppa == "azienda":
        return {}
    if raggruppa == "presidio":
        return {"presidio": r.presidio}
    if raggruppa == "disciplina":
        return {"disciplina_codice": r.disciplina_codice, "disciplina": r.disciplina}
    if raggruppa == "distretto":
        s = st.stabilimento(r.stabilimento)
        return {"distretto": (s.distretto if s and s.distretto else "(distretto non noto)")}
    if raggruppa == "sede":
        sedi, _livello = st.sedi_di(r.stabilimento, r.presidio)
        return {"sedi": _etichetta_sedi(sedi)}
    base = {"presidio": r.presidio, "stabilimento": r.stabilimento}
    if raggruppa == "stabilimento_disciplina":
        base |= {"disciplina_codice": r.disciplina_codice, "disciplina": r.disciplina}
    return base


def _somma(righe: list, st: Strutture, raggruppa: str, campi: tuple[str, ...], extra=None) -> list[dict[str, Any]]:
    gruppi: dict[tuple, dict[str, Any]] = {}
    for r in righe:
        chiave = {"anno": r.anno, **_chiave(r, st, raggruppa)}
        if extra:
            chiave |= extra(r)
        k = tuple(chiave.items())
        g = gruppi.setdefault(k, {**chiave, **{c: 0 for c in campi}})
        for c in campi:
            g[c] += getattr(r, c) or 0
    return list(gruppi.values())


def _limita(righe: list[dict], avvisi: list[str]) -> list[dict]:
    if len(righe) > MAX_RIGHE:
        avvisi.append(f"Risultato troncato a {MAX_RIGHE} righe su {len(righe)}: restringere i filtri o raggruppare.")
        return righe[:MAX_RIGHE]
    return righe


# --------------------------------------------------------------------------- strumenti

async def elenca_strutture(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    st = await _strutture(db, amb.ente_id)
    tipo = args.get("tipo") or "tutte"
    testo = args.get("testo")
    presidi: dict[str, dict[str, Any]] = {}
    for (livello, nome), s in sorted(st.per_nome.items(), key=lambda x: x[0][1]):
        if livello != M.STABILIMENTO:
            continue
        if tipo == "pubbliche" and s.pubblica is False or tipo == "private" and s.pubblica is not False:
            continue
        if testo and not any(_contiene(v, testo) for v in (s.nome, s.presidio, s.comune, s.distretto)) and not any(
                _contiene(x["denominazione"], testo) or _testo(x["codice"]) == _testo(testo) for x in st.sedi.get(s.id, [])):
            continue
        p_nome = s.presidio or "(presidio non noto)"
        p = st.presidio(p_nome)
        voce = presidi.setdefault(p_nome, {"presidio": p_nome, "pubblico": p.pubblica if p else s.pubblica,
                                           "sedi_del_presidio": st.sedi.get(p.id, []) if p else [],
                                           "stabilimenti": []})  # fmt: skip
        voce["stabilimenti"].append({
            "stabilimento": s.nome, "tipo": s.tipo, "pubblico": s.pubblica, "indirizzo": s.indirizzo,
            "comune": s.comune, "provincia": s.provincia, "distretto": s.distretto, "attivo": s.attiva,
            "sedi": st.sedi.get(s.id, []),
        })  # fmt: skip
    avvisi = []
    if not presidi:
        avvisi.append("Nessuna struttura nella copia locale (o nessuna corrisponde alla ricerca).")
    senza = sum(1 for p in presidi.values() for s in p["stabilimenti"] if not s["sedi"] and s["pubblico"] is not False)
    if senza:
        avvisi.append(f"{senza} stabilimenti pubblici non sono abbinati a sedi di AURA.")
    return await _base(db, amb, livello_dettaglio="stabilimento (ospedale fisico); i presidi raggruppano più stabilimenti",
                       presidi=list(presidi.values()), avvisi=avvisi)  # fmt: skip


async def posti_letto(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    anni = await _anni(db, M.SisepsPostiLetto, amb.ente_id, args)
    st = await _strutture(db, amb.ente_id)
    righe = (await db.scalars(select(M.SisepsPostiLetto).where(
        M.SisepsPostiLetto.ente_id == amb.ente_id, M.SisepsPostiLetto.anno.in_(anni)))).all()  # fmt: skip
    righe, avvisi = _filtra(righe, st, args)
    raggruppa = args.get("raggruppa") or "stabilimento"
    campi = ("day_hospital", "ordinario", "day_surgery", "totale")
    date = {r.anno: r.data_rilevazione for r in righe}
    gruppi = _somma(righe, st, raggruppa, campi)
    regime = args.get("regime") or "tutti"
    if regime != "tutti":
        for g in gruppi:
            g["posti_letto"] = g[regime]
            for c in campi:
                g.pop(c)
    totale = {a: {c: sum(getattr(r, c) for r in righe if r.anno == a) for c in campi} for a in anni}
    if not righe:
        avvisi.append("Nessun posto letto con questi filtri.")
    gruppi.sort(key=lambda g: (-g["anno"], *[str(v) for k, v in g.items() if k not in campi and k != "anno"]))
    return await _base(db, amb, anni=anni, data_rilevazione={str(a): date.get(a) for a in anni}, raggruppa=raggruppa,
                       regime=regime, righe=_limita(gruppi, avvisi), totale_per_anno={str(a): t for a, t in totale.items()},
                       note=["Posti letto dichiarati nell'Anagrafe regionale delle strutture: pubblici compresi quelli "
                             "a pagamento, privati solo accreditati; esclusi OBI e nido.",
                             "Il dettaglio più fine è lo stabilimento per disciplina: i valori per sede valgono tramite "
                             "gli abbinamenti, senza ripartizioni."],
                       avvisi=avvisi)  # fmt: skip


async def giornate_degenza(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    anni = await _anni(db, M.SisepsDegenza, amb.ente_id, args)
    st = await _strutture(db, amb.ente_id)
    righe = (await db.scalars(select(M.SisepsDegenza).where(
        M.SisepsDegenza.ente_id == amb.ente_id, M.SisepsDegenza.anno.in_(anni)))).all()  # fmt: skip
    righe, avvisi = _filtra(righe, st, args)
    raggruppa = args.get("raggruppa") or "stabilimento"
    campi = ("giornate_ordinario", "accessi_dh", "dimessi_ordinario", "dimessi_dh")
    gruppi = _somma(righe, st, raggruppa, campi)
    regime = args.get("regime") or "tutti"
    for g in gruppi:
        g["degenza_media_ordinaria"] = round(g["giornate_ordinario"] / g["dimessi_ordinario"], 2) if g["dimessi_ordinario"] else None
        if regime == "ordinario":
            g.pop("accessi_dh"), g.pop("dimessi_dh")
        elif regime == "day_hospital":
            g.pop("giornate_ordinario"), g.pop("dimessi_ordinario"), g.pop("degenza_media_ordinaria")
    provvisori = sorted({r.anno for r in righe if r.provvisorio})
    if provvisori:
        avvisi.append(f"Dati provvisori per {', '.join(map(str, provvisori))} (anno in corso nella banca dati SDO).")
    if not righe:
        avvisi.append("Nessun dato di degenza con questi filtri.")
    gruppi.sort(key=lambda g: (-g["anno"], *[str(v) for k, v in g.items() if k not in campi and k not in ("anno", "degenza_media_ordinaria")]))
    totale = {}
    for a in anni:
        t = {c: sum(getattr(r, c) for r in righe if r.anno == a) for c in campi}
        t["degenza_media_ordinaria"] = round(t["giornate_ordinario"] / t["dimessi_ordinario"], 2) if t["dimessi_ordinario"] else None
        totale[str(a)] = t
    return await _base(db, amb, anni=anni, raggruppa=raggruppa, regime=regime, righe=_limita(gruppi, avvisi),
                       totale_per_anno=totale,
                       note=["Banca dati SDO (schede di dimissione ospedaliera), per anno di dimissione e disciplina di "
                             "dimissione; esclusi i neonati sani. In day hospital le giornate sono accessi.",
                             "Degenza media ordinaria = giornate in regime ordinario / dimessi in regime ordinario.",
                             "Il dettaglio più fine è lo stabilimento: i valori per sede valgono tramite gli abbinamenti."],
                       avvisi=avvisi)  # fmt: skip


async def stato_aggiornamento(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    imp = await M.impostazioni(db, amb.ente_id)
    anni_pl = (await db.execute(select(M.SisepsPostiLetto.anno, func.max(M.SisepsPostiLetto.data_rilevazione),
                                       func.count()).where(M.SisepsPostiLetto.ente_id == amb.ente_id)
                                .group_by(M.SisepsPostiLetto.anno).order_by(M.SisepsPostiLetto.anno.desc()))).all()  # fmt: skip
    anni_dg = (await db.execute(select(M.SisepsDegenza.anno, func.max(M.SisepsDegenza.provvisorio), func.count())
                                .where(M.SisepsDegenza.ente_id == amb.ente_id).group_by(M.SisepsDegenza.anno)
                                .order_by(M.SisepsDegenza.anno.desc()))).all()  # fmt: skip
    versioni = (await db.scalars(select(M.SisepsVersione).where(M.SisepsVersione.ente_id == amb.ente_id)
                                 .order_by(M.SisepsVersione.id.desc()).limit(10))).all()  # fmt: skip
    stato = (imp.stato if imp else None) or {}
    return await _base(
        db, amb,
        attivo=bool(imp and imp.attivo), azienda_codice=imp.azienda_codice if imp else None,
        ultima_verifica=imp.ultima_verifica.isoformat() if imp and imp.ultima_verifica else None,
        ultima_variazione=imp.ultima_variazione.isoformat() if imp and imp.ultima_variazione else None,
        ultimo_scaricamento=imp.ultimo_scaricamento.isoformat() if imp and imp.ultimo_scaricamento else None,
        esito=imp.esito if imp else None, messaggio=imp.messaggio if imp else None,
        fonti={f: {k: stato.get(f, {}).get(k) for k in ("data_aggiornamento", "verificato_il", "variato_il",
                                                         "scaricato_il", "esito", "messaggio", "anni", "righe")}
               for f in M.FONTI},
        posti_letto=[{"anno": a, "data_rilevazione": d, "righe": n} for a, d, n in anni_pl],
        degenze=[{"anno": a, "provvisorio": bool(p), "righe": n} for a, p, n in anni_dg],
        ultimi_controlli=[{"fonte": v.fonte, "controllato_il": v.controllato_il.isoformat(), "esito": v.esito,
                           "motivo": v.motivo, "data_aggiornamento": v.data_aggiornamento, "righe": v.righe,
                           "messaggio": v.messaggio} for v in versioni],
        note=["ReportER aggiorna i dati a intervalli irregolari: AURA controlla ogni notte se sono variati e li "
              "scarica se variati e comunque almeno una volta a settimana."],
    )  # fmt: skip


_TIPO = _FILTRI["tipo"]
STRUMENTI: list[Definizione] = [
    Definizione(
        "elenca_strutture", "Presidi e stabilimenti ospedalieri",
        "Elenca presidi e stabilimenti (ospedali fisici) dell'azienda in SISEPS con indirizzo, comune, distretto, "
        "pubblico o privato accreditato, e le sedi di AURA abbinate. Usalo per trovare i nomi esatti prima di "
        "posti_letto e giornate_degenza. Un presidio può avere più stabilimenti (ospedali distinti).",
        {"type": "object", "properties": {
            "testo": {"type": "string", "maxLength": 200,
                      "description": "Cerca nel nome, nel presidio, nel comune, nel distretto o nelle sedi abbinate."},
            "tipo": _TIPO,
        }, "additionalProperties": False},
        elenca_strutture),
    Definizione(
        "posti_letto", "Posti letto ospedalieri",
        "Posti letto (Anagrafe regionale delle strutture) dell'azienda per anno, raggruppati per stabilimento, "
        "presidio, disciplina, distretto, sede di AURA o azienda, con il regime (day hospital, ordinario, day surgery, "
        "totale). Il dato più fine è lo stabilimento per disciplina: per una sede vale tramite gli abbinamenti, e gli "
        "avvisi dicono quando un dato riguarda più sedi insieme.",
        {"type": "object", "properties": {**_FILTRI, "regime": {
            "type": "string", "enum": ["tutti", "ordinario", "day_hospital", "day_surgery", "totale"],
            "description": "Solo un regime (predefinito: tutti, con il totale)."}}, "additionalProperties": False},
        posti_letto),
    Definizione(
        "giornate_degenza", "Giornate di degenza e dimessi",
        "Giornate di degenza in regime ordinario, accessi in day hospital, dimessi e degenza media (banca dati SDO) "
        "dell'azienda per anno di dimissione, raggruppati per stabilimento, presidio, disciplina di dimissione, "
        "distretto, sede di AURA o azienda. L'anno in corso è provvisorio. Per una sede vale tramite gli abbinamenti.",
        {"type": "object", "properties": {**_FILTRI, "regime": {
            "type": "string", "enum": ["tutti", "ordinario", "day_hospital"],
            "description": "Solo un regime (predefinito: tutti)."}}, "additionalProperties": False},
        giornate_degenza),
    Definizione(
        "stato_aggiornamento", "Stato della copia dei dati SISEPS",
        "Dice da dove vengono i dati, quando AURA li ha controllati e scaricati l'ultima volta, la data di "
        "aggiornamento pubblicata da ReportER per ogni fonte, gli anni presenti e gli ultimi controlli.",
        {"type": "object", "properties": {}, "additionalProperties": False},
        stato_aggiornamento),
]
