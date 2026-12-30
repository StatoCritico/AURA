"""Strumenti MCP dei dati dell'energia (servizio mcp-energia, progettazione/aura_energia_collegamenti.md).

SOLA lettura sulle tabelle `energia_*` di AURA, mai sulle fonti esterne:

- `cerca_sedi`               sedi per codice, nome o comune, con la superficie interna;
- `scheda_energetica`        tutte le sezioni dell'energia di una sede;
- `impianti`                 autoproduzione: tipo, potenza, stato, codici GAUDÌ;
- `consumi`                  consumi per anno, per vettore, sede, contatore o mese;
- `copertura_certificazioni` APE e diagnosi: obbligo per superficie, presenti, scaduti, mancanti;
- `comunita_energetiche`     CER, ruoli dell'ente, cabine primarie, POD;
- `pratiche_gse`             convenzioni, conto termico, CAR.

Riservatezza: le colonne restituite sono elencate una per una (`COLONNE`) e non comprendono nominativi, codici
fiscali, note libere né percorsi; i clienti nascosti (dati di terzi) non escono. Chi usa l'assistente legge questi dati anche
senza permessi sulla voce Energia: decisione dell'ufficio del 23/12/2026. Un archivio che manca (area non
installata o migrazione non applicata) si dice, senza errori.
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from common.energia import fonti as FO
from common.energia import registro
from common.mcp_server.protocollo import ErroreStrumento
from common.dati_ente.db import colonne_tabella
from common.dati_ente.modelli import Comune, Sede
from common.dati_ente.scrittura import seleziona
from common.patrimonio.in_costruzione import SUFFISSO, esclusioni, segnata

log = logging.getLogger("mcp_energia")

FONTE = "Archivi dell'energia di AURA"
MAX_RIGHE = 300
_A_POSTO = ("valido", "presente", "in_verifica", "non_dovuto", "per_padiglioni")

COLONNE: dict[str, tuple[str, ...]] = {
    "energia_impianti": ("sede_id", "codice", "denominazione", "tipo", "fv_tipologia", "copertura", "potenza_kw", "potenza_termica_kw",
                         "combustibile", "pod", "pdr", "gaudi_impianto", "gaudi_up", "censimp", "stato", "data_esercizio",
                         "anno_pratica_cb", "proprieta", "titolo_finanziamento", "cup", "valore"),
    "energia_contatori": ("sede_id", "vettore", "codice", "stato"),
    "energia_consumi": ("contatore_id", "anno", "mese", "consumo", "unita", "costo", "fonte"),
    "energia_cer": ("denominazione", "forma_giuridica", "stato", "data_costituzione", "data_adesione", "sito"),
    "energia_cer_cabine": ("cer_id", "codice_ac", "denominazione"),
    "energia_cer_ruoli": ("cer_id", "ruolo", "dal", "al"),
    "energia_cer_pod": ("cer_id", "pod", "sede_id", "ruolo", "potenza_kw", "dal", "al"),
    "energia_gse_convenzioni": ("tipo", "numero", "impianto_id", "sede_id", "pod", "decorrenza", "scadenza", "tariffa", "attivita", "stato"),
    "energia_gse_conto_termico": ("versione", "sede_id", "intervento_codice", "intervento", "modalita", "codice_richiesta", "stato",
                                  "data_invio", "data_ammissione", "data_avvio_lavori", "data_fine_lavori", "prossima_scadenza",
                                  "rate", "spesa_ammissibile", "incentivo_richiesto", "incentivo_riconosciuto", "attivita"),
    "energia_gse_car": ("impianto_id", "anno", "anno_avvio_pratica", "energia_elettrica_mwh", "calore_utile_mwh", "gas_smc", "pes",
                        "car", "certificati_bianchi", "stato"),
}  # fmt: skip

# etichette delle sezioni della scheda che possono contenere nomi, contatti, note o percorsi
_PERSONALE = re.compile(r"professionist|tecnico|referente|responsabile|\brup\b|destinatari|proprietari|intestatari|nominativ|cognome"
                        r"|\bnome\b|rappresentant|delegat|codice fiscale|e-?mail|\bpec\b|telefon|\bnote\b|document|cartella|percorso|\bfile\b"
                        r"|riferimento|utente|compilat|firm", re.IGNORECASE)  # fmt: skip


@dataclass
class Ambito:
    ente_codice: str


@dataclass
class Definizione:
    nome: str
    titolo: str
    descrizione: str
    schema: dict[str, Any]
    funzione: Callable[[AsyncSession, Ambito, dict[str, Any]], Awaitable[dict[str, Any]]]


class ArchivioAssente(ErroreStrumento):
    pass


# --------------------------------------------------------------------------- lettura


async def _modello(db: AsyncSession, tabella: str):
    t = registro.tabelle().get(tabella)
    if t is None or await colonne_tabella(db, tabella) is None:
        raise ArchivioAssente(f"L'archivio {tabella} non è ancora disponibile in questa installazione di AURA")
    return t.modello


async def _righe(db: AsyncSession, tabella: str, *condizioni: Callable[[Any], Any]) -> list:
    M = await _modello(db, tabella)
    return list((await db.scalars(select(M).where(M.valido_al.is_(None), *[c(M) for c in condizioni]).order_by(M.id))).all())


def _valore(v: Any) -> Any:
    if isinstance(v, datetime | date):
        return v.isoformat()
    return float(v) if isinstance(v, Decimal) else v


def _campi(tabella: str, o: Any, sedi: dict[int, Sede], impianti: dict[int, str] | None = None) -> dict[str, Any]:
    """Solo le colonne di COLONNE compilate; i riferimenti diventano codice e nome."""
    uscita: dict[str, Any] = {}
    for c in COLONNE[tabella]:
        v = getattr(o, c, None)
        if v is None or v == "" or c in ("cer_id", "contatore_id"):
            continue
        if c == "sede_id":
            uscita["sede"] = _nome_sede(sedi.get(v))
        elif c == "impianto_id":
            uscita["impianto"] = (impianti or {}).get(v, f"impianto {v}")
        else:
            uscita[c] = _valore(v)
    return uscita


def _nome_sede(s: Sede | None) -> str:
    return f"{s.codice} – {s.denominazione}{SUFFISSO if segnata(s) else ''}" if s else "(sede non trovata)"


async def _sedi(db: AsyncSession) -> dict[int, Sede]:
    return {s.id: s for s in (await db.scalars(await seleziona(db, Sede))).all()}


def _sede_unica(sedi: dict[int, Sede], cercata: str) -> Sede:
    t = " ".join(cercata.upper().split())
    esatte = [s for s in sedi.values() if s.codice.upper() == t]
    trovate = esatte or [s for s in sedi.values() if t in s.denominazione.upper()]
    if len(trovate) == 1:
        return trovate[0]
    if not trovate:
        raise ErroreStrumento(f"Nessuna sede corrisponde a «{cercata}»: usa cerca_sedi")
    raise ErroreStrumento(f"Più sedi corrispondono a «{cercata}»: indica il codice ({'; '.join(_nome_sede(s) for s in trovate[:10])})")


async def _filtro_sede(db: AsyncSession, args: dict[str, Any]) -> tuple[dict[int, Sede], int | None]:
    sedi = await _sedi(db)
    return sedi, _sede_unica(sedi, args["sede"]).id if args.get("sede") else None


def _risposta(amb: Ambito, avvisi: list[str] | None = None, **dati: Any) -> dict[str, Any]:
    return {"ente": amb.ente_codice, **dati, "avvisi": avvisi or [], "fonte": FONTE,
            "data_ora": datetime.now().replace(microsecond=0).isoformat()}  # fmt: skip


def _limita(righe: list, avvisi: list[str]) -> list:
    if len(righe) > MAX_RIGHE:
        avvisi.append(f"Elenco troncato a {MAX_RIGHE} righe su {len(righe)}: restringere i filtri.")
    return righe[:MAX_RIGHE]


# --------------------------------------------------------------------------- strumenti


async def cerca_sedi(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    comuni = {c.id: c.denominazione for c in (await db.scalars(await seleziona(db, Comune))).all()}
    parole = str(args.get("testo") or "").upper().split()
    righe = []
    for s in sorted((await _sedi(db)).values(), key=lambda x: x.codice):
        comune = comuni.get(s.comune_id)
        if s.dismessa and not args.get("anche_dismesse"):
            continue
        testo = f"{s.codice} {s.denominazione} {s.indirizzo or ''} {comune or ''}".upper()
        if all(p in testo for p in parole):
            righe.append({"codice": s.codice, "denominazione": s.denominazione, "tipo": s.tipo, "indirizzo": s.indirizzo, "comune": comune,
                          "superficie_interna_mq": _valore(s.superficie_interna_mq), "dismessa": bool(s.dismessa),
                          "in_costruzione": segnata(s)})  # fmt: skip
    avvisi: list[str] = []
    return _risposta(amb, avvisi, totale=len(righe), sedi=_limita(righe, avvisi))


def _senza_nomi(z: registro.Sezione) -> dict[str, Any]:
    d = z.come_dict()
    tenute = [i for i, c in enumerate(d["colonne"]) if not _PERSONALE.search(c)]
    return {"titolo": d["titolo"], "stato": d["stato"], "messaggio": d["messaggio"],
            "campi": {c["etichetta"]: c["valore"] for c in d["campi"] if not _PERSONALE.search(c["etichetta"])},
            "colonne": [d["colonne"][i] for i in tenute], "righe": [[r[i] for i in tenute if i < len(r)] for r in d["righe"]]}  # fmt: skip


async def scheda_energetica(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    sede = _sede_unica(await _sedi(db), args["sede"])
    nome, superficie = _nome_sede(sede), _valore(sede.superficie_interna_mq)
    sezioni, avvisi = [], []
    for area in registro.aree():
        if not (f := getattr(area, "scheda_sede", None)):
            continue
        try:
            for z in await f(db, sede):
                if z.scheda == "clienti_nascosti":
                    avvisi.append("La sede ha clienti nascosti: dati di terzi, si vedono solo in AURA.")
                else:
                    sezioni.append(_senza_nomi(z))
        except SQLAlchemyError as e:  # tabella dell'area non ancora creata
            log.warning("Scheda energetica, area %s non letta: %s", area.__name__, type(e).__name__)
            avvisi.append(f"Sezione «{area.__name__.rsplit('.', 1)[-1]}» non disponibile in questa installazione.")
    return _risposta(amb, avvisi, sede=nome, superficie_interna_mq=superficie, sezioni=sezioni)


async def impianti(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    sedi, sede_id = await _filtro_sede(db, args)
    tutte = await _righe(db, "energia_impianti")
    righe = [o for o in tutte if (sede_id is None or o.sede_id == sede_id)
             and all(not args.get(k) or str(getattr(o, k) or "").lower() == args[k].lower() for k in ("tipo", "stato"))]  # fmt: skip
    totali: dict[tuple, dict[str, Any]] = {}
    for o in righe:
        t = totali.setdefault((o.tipo, o.stato), {"tipo": o.tipo, "stato": o.stato, "impianti": 0, "potenza_kw": 0.0, "senza_potenza": 0})
        t["impianti"] += 1
        t["potenza_kw"] = round(t["potenza_kw"] + float(o.potenza_kw or 0), 2)
        t["senza_potenza"] += o.potenza_kw is None
    avvisi: list[str] = []
    return _risposta(amb, avvisi, totale=len(righe), totali=list(totali.values()),
                     impianti=[_campi("energia_impianti", o, sedi) for o in _limita(righe, avvisi)])  # fmt: skip


def _serie(righe: list, fonti: list[str]) -> tuple[list, bool]:
    """Consumi di un contatore in un anno, da UNA fonte sola (le altre raddoppierebbero il dato): prima quelle complete
    (12 mesi o valore annuo) nell'ordine scelto dall'amministratore (common/energia/fonti.py); fra le incomplete quella con
    più mesi. Restituisce le righe da sommare e se l'anno è completo."""
    per_fonte: dict[str, list] = defaultdict(list)
    for r in righe:
        per_fonte[r.fonte].append(r)

    def scelta(gruppo: list) -> tuple[list, bool]:
        mesi = [r for r in gruppo if r.mese]
        annuo = [r for r in gruppo if not r.mese]
        return (mesi, True) if len(mesi) == 12 else (annuo, True) if annuo else (mesi, False)

    def voto(gruppo: list) -> tuple:
        s, completo = scelta(gruppo)
        return completo, 0 if completo else len(s), -FO.posto(fonti, gruppo[0].fonte)

    return scelta(max(per_fonte.values(), key=voto))


async def consumi(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    sedi, sede_id = await _filtro_sede(db, args)
    vettore, codice = (args.get("vettore") or "").lower(), (args.get("codice") or "").upper()
    contatori = {o.id: o for o in await _righe(db, "energia_contatori") if (sede_id is None or o.sede_id == sede_id)
                 and vettore in o.vettore.lower() and (not codice or str(o.codice).upper() == codice)}  # fmt: skip
    if not contatori:
        return _risposta(amb, ["Nessun contatore corrisponde ai filtri."], contatori=0, righe=[])
    tutti = [r for r in await _righe(db, "energia_consumi") if r.contatore_id in contatori and r.consumo is not None]
    disponibili = sorted({r.anno for r in tutti}, reverse=True)
    anni = args.get("anni") or disponibili[:1]
    livello = args.get("dettaglio") or "vettore"
    serie: dict[tuple[int, int], list] = defaultdict(list)
    for r in tutti:
        if r.anno in anni:
            serie[(r.contatore_id, r.anno)].append(r)
    fonti = await FO.ordine(db, FO.CONSUMI)
    gruppi: dict[tuple, dict[str, Any]] = {}
    parziali, con_annuo, insieme = 0, 0, defaultdict(set)
    for (cid, anno), righe in serie.items():
        scelte, completo = _serie(righe, fonti)
        c = contatori[cid]
        parziali += not completo
        if livello == "mese" and not all(r.mese for r in scelte):
            con_annuo += 1
            continue
        for r in scelte:
            chiave = {"anno": anno, **({"mese": r.mese} if livello == "mese" else {}), "vettore": c.vettore,
                      **({"sede": _nome_sede(sedi.get(c.sede_id)) if c.sede_id else "(senza sede)"} if livello in ("sede", "contatore") else {}),
                      **({"codice": c.codice, "fonte": r.fonte} if livello == "contatore" else {}), "unita": r.unita}  # fmt: skip
            k = tuple(chiave.values())
            g = gruppi.setdefault(k, {**chiave, "consumo": Decimal(0), "costo": None})
            g["consumo"] += r.consumo
            if r.costo is not None:
                g["costo"] = (g["costo"] or Decimal(0)) + r.costo
            insieme[k].add(cid)
    uscita = [{**g, "consumo": float(g["consumo"]), "costo": _valore(g["costo"]), "contatori": len(insieme[k])}
              for k, g in sorted(gruppi.items(), key=lambda x: tuple(map(str, x[0])))]  # fmt: skip
    avvisi = []
    if parziali:
        avvisi.append(f"{parziali} serie annuali di contatori sono incomplete (meno di 12 mesi): il totale è per difetto.")
    if con_annuo:
        avvisi.append(f"{con_annuo} contatori hanno solo il valore annuo e non compaiono nel dettaglio per mese.")
    senza = len(contatori) - len({cid for cid, _ in serie})
    if senza:
        avvisi.append(f"{senza} contatori su {len(contatori)} non hanno consumi negli anni {', '.join(map(str, anni)) or '–'}.")
    if any(g["costo"] is not None for g in gruppi.values()):
        avvisi.append("I costi sono quelli della fonte: possono mancare per alcuni contatori.")
    return _risposta(amb, avvisi, anni_disponibili=disponibili, contatori=len(contatori), righe=_limita(uscita, avvisi))


async def copertura_certificazioni(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    """Obbligo e situazione secondo l'area edifici (common/energia/edifici.py: soglie, scadenze, stati)."""
    from common.energia import edifici

    tipo = args.get("tipo") or "ape"
    await _modello(db, f"energia_{tipo}")
    if not hasattr(edifici, "copertura"):
        raise ArchivioAssente("La copertura di APE e diagnosi non è ancora disponibile in questa installazione di AURA")
    righe, conteggi = [], defaultdict(int)
    es = await esclusioni(db)
    for r in await edifici.copertura(db, tipo, es=es):
        conteggi[f"obbligo {r['obbligo']}: {r['stato']}".replace("_", " ")] += 1
        if (args.get("obbligo") and r["obbligo"] != args["obbligo"]) or (args.get("solo_da_fare") and r["stato"] in _A_POSTO):
            continue
        righe.append({k: _valore(r.get(k)) for k in ("codice", "denominazione", "superficie_mq", "superficie_tipo", "obbligo", "stato", "numero",
                                                     "data_redazione", "data_scadenza")})  # fmt: skip
    avvisi = ["L'obbligo segue le soglie dell'ufficio sulla superficie interna o, se manca, su quella lorda (superficie_tipo dice quale); "
              "senza superficie è da verificare. I codici con 3 caratteri dopo quello della sede sono padiglioni autonomi, valutati a parte."]
    if fuori := es.come_dict()["testo"]:
        avvisi.append(f"{fuori}: l'obbligo comincia con l'uso dell'edificio.")
    if tipo == "diagnosi":
        avvisi.append("La diagnosi non scade: «oltre_10_anni» segnala soltanto quelle fatte da più di 10 anni.")
    return _risposta(amb, avvisi, tipo=tipo, conteggi=dict(conteggi), totale=len(righe), sedi=_limita(righe, avvisi))


async def comunita_energetiche(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    sedi = await _sedi(db)
    avvisi: list[str] = []
    collegate: dict[str, dict[int, list]] = {}
    for nome in ("cabine", "ruoli", "pod"):
        collegate[nome] = defaultdict(list)
        try:
            for o in await _righe(db, f"energia_cer_{nome}"):
                collegate[nome][o.cer_id].append(_campi(f"energia_cer_{nome}", o, sedi))
        except ArchivioAssente as e:
            avvisi.append(str(e))
    # i POD senza sede possono essere di altri membri, anche persone fisiche: si contano soltanto
    altrui = {k: sum("sede" not in p for p in v) for k, v in collegate["pod"].items()}
    cer = [{**_campi("energia_cer", o, sedi), "ruoli_dell_ente": collegate["ruoli"][o.id],
            "cabine_primarie": collegate["cabine"][o.id], "pod": [p for p in collegate["pod"][o.id] if "sede" in p],
            "pod_senza_sede": altrui.get(o.id, 0)}
           for o in await _righe(db, "energia_cer")]  # fmt: skip
    return _risposta(amb, avvisi, totale=len(cer), cer=_limita(cer, avvisi))


async def pratiche_gse(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    sedi, sede_id = await _filtro_sede(db, args)
    tipi = [args["archivio"]] if args.get("archivio") else ["convenzioni", "conto_termico", "car"]
    avvisi: list[str] = []
    nomi, sede_impianto = {}, {}
    try:
        for o in await _righe(db, "energia_impianti"):
            nomi[o.id], sede_impianto[o.id] = o.denominazione, o.sede_id
    except ArchivioAssente:
        pass
    uscita: dict[str, Any] = {}
    for t in tipi:
        tabella = f"energia_gse_{t}"
        try:
            righe = await _righe(db, tabella)
        except ArchivioAssente as e:
            avvisi.append(str(e))
            continue
        if sede_id is not None:
            righe = [o for o in righe if (getattr(o, "sede_id", None) or sede_impianto.get(getattr(o, "impianto_id", None))) == sede_id]
        if args.get("attivita"):
            righe = [o for o in righe if str(getattr(o, "attivita", "") or "").lower() == args["attivita"]]
        uscita[t] = {"totale": len(righe), "righe": [_campi(tabella, o, sedi, nomi) for o in _limita(righe, avvisi)]}
    return _risposta(amb, avvisi, **uscita)


# --------------------------------------------------------------------------- descrizioni


def _schema(proprieta: dict[str, Any], *obbligatori: str) -> dict[str, Any]:
    return {"type": "object", "properties": proprieta, "required": list(obbligatori), "additionalProperties": False}


_SEDE = {"type": "string", "maxLength": 200, "description": "Sede: codice o parte del nome (vedi cerca_sedi)."}
_TESTO = {"type": "string", "maxLength": 100}

STRUMENTI = [
    Definizione("cerca_sedi", "Cerca le sedi", "Sedi dell'ente per codice, nome, indirizzo o comune, con la superficie interna. "
                "Serve a trovare il codice da usare negli altri strumenti.",
                _schema({"testo": {**_TESTO, "description": "Parole da cercare (tutte); vuoto = tutte le sedi."},
                         "anche_dismesse": {"type": "boolean", "description": "Anche le sedi dismesse."}}), cerca_sedi),
    Definizione("scheda_energetica", "Scheda energetica di una sede", "Tutti i dati dell'energia di una sede: certificazioni, impianti, "
                "contatori, curve, comunità energetiche, pratiche GSE, con gli avvisi su ciò che manca.",
                _schema({"sede": _SEDE}, "sede"), scheda_energetica),
    Definizione("impianti", "Impianti di autoproduzione", "Impianti di produzione (fotovoltaico, cogenerazione…) con potenza, stato "
                "(studio, progetto, lavori, allacciamento, esercizio, dismesso) e codici GAUDÌ, e i totali per tipo e stato.",
                _schema({"sede": _SEDE, "tipo": {**_TESTO, "description": "Es. Fotovoltaico, Cogenerazione."},
                         "stato": {"type": "string", "enum": ["studio", "progetto", "lavori", "allacciamento", "esercizio", "dismesso"]}}),
                impianti),
    Definizione("consumi", "Consumi", "Consumi di energia elettrica, gas, acqua e teleriscaldamento per anno. Per ogni contatore e anno si "
                "usa una fonte sola, quella che prevale nelle impostazioni di AURA. Riporta sempre l'unità di misura e gli avvisi.",
                _schema({"sede": _SEDE, "vettore": {**_TESTO, "description": "Es. Energia elettrica, Gas, Acqua, Teleriscaldamento."},
                         "codice": {**_TESTO, "description": "Codice di un punto (POD, PDR…)."},
                         "anni": {"type": "array", "items": {"type": "integer"}, "maxItems": 10,
                                  "description": "Predefinito: l'ultimo anno disponibile."},
                         "dettaglio": {"type": "string", "enum": ["vettore", "sede", "contatore", "mese"],
                                       "description": "Livello del risultato (predefinito: vettore)."}}), consumi),
    Definizione("copertura_certificazioni", "Copertura di APE e diagnosi", "Per ogni edificio in uso (non dismesso né in costruzione): obbligo di APE o diagnosi secondo "
                "la superficie (interna o, se manca, lorda), documenti presenti o mancanti; APE scaduti o in scadenza entro 12 mesi. "
                "Le diagnosi non scadono: quelle con più di 10 anni sono solo segnalate (oltre_10_anni).",
                _schema({"tipo": {"type": "string", "enum": ["ape", "diagnosi"], "description": "Predefinito: ape."},
                         "obbligo": {"type": "string", "enum": ["si", "no", "da_verificare"]},
                         "solo_da_fare": {"type": "boolean", "description": "Esclude le sedi già a posto."}}), copertura_certificazioni),
    Definizione("comunita_energetiche", "Comunità energetiche (CER)", "CER a cui l'ente aderisce: stato, ruoli dell'ente, cabine primarie "
                "e POD delle sedi dell'ente.", _schema({}), comunita_energetiche),
    Definizione("pratiche_gse", "Pratiche GSE", "Convenzioni con il GSE (SSP, RID, Conto energia…), pratiche del conto termico e "
                "cogenerazione ad alto rendimento (CAR), con attività istituzionale o commerciale.",
                _schema({"archivio": {"type": "string", "enum": ["convenzioni", "conto_termico", "car"], "description": "Vuoto = tutti."},
                         "sede": _SEDE, "attivita": {"type": "string", "enum": ["istituzionale", "commerciale"]}}), pratiche_gse),
]  # fmt: skip
