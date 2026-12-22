"""Strumenti MCP dell'assistente specialistico (servizio mcp-specialistica, progettazione/aura_specialistica.md,
sezione «Server MCP»).

Le stesse funzioni servono:
- al servizio `mcp-specialistica` (mcp-specialistica/src/servizio.py), che le espone con il protocollo MCP
  di common/mcp_server/protocollo.py su `http://mcp-specialistica:8000/mcp`;
- all'assistente di AURA come **ripiego** quando il server MCP è disattivato o non risponde
  (common/specialistica/sorgente.py): il risultato è identico perché la funzione è la stessa.

Strumenti (sola lettura, un ente per server: `Ambito.ente_id`):
`elenca_argomenti`, `elenca_regioni`, `cerca_fonti`, `fonti_argomento`, `testo_fonte`, `bandi_aperti`.
Ogni risultato porta `ente` (codice), `fonte` e `data_ora`. Gli errori di uso (argomento o fonte che non
esistono) sono `ErroreStrumento`: il protocollo li restituisce con `isError: true`.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.mcp_server.protocollo import ErroreStrumento, valida_argomenti
from common.specialistica import modelli as M
from common.specialistica import sottoargomenti as SA
from common.specialistica import recupero
from common.specialistica import regioni as RG

FONTE = "Indice delle fonti ufficiali dell'assistente specialistico di AURA"
MAX_TESTO = 30000  # caratteri al massimo restituiti da testo_fonte
DESTINATARI = ("enti_pubblici", "imprese", "cittadini", "terzo_settore", "universita_ricerca", "scuole",
               "professionisti", "altri")  # fmt: skip


@dataclass
class Ambito:
    """Ente servito dal server (uno per server) e risorse per la ricerca."""

    ente_id: str
    ente_codice: str
    embedding: Any = None  # common.embedding.ClientEmbedding, None = solo ricerca per parole
    oggi: date | None = None  # nei test

    def giorno(self) -> date:
        return self.oggi or date.today()


@dataclass
class Definizione:
    nome: str
    titolo: str
    descrizione: str
    schema: dict[str, Any]
    funzione: Callable[[AsyncSession, Ambito, dict[str, Any]], Awaitable[dict[str, Any]]]
    extra: dict[str, Any] = field(default_factory=dict)


def _base(amb: Ambito, **dati: Any) -> dict[str, Any]:
    return {"ente": amb.ente_codice, **dati, "fonte": FONTE, "data_ora": datetime.now().replace(microsecond=0).isoformat()}


async def _regione(db: AsyncSession, amb: Ambito, richiesta: str | None) -> str | None:
    """Regione chiesta: None = quella dell'ente; "" o "nessuna" = solo fonti nazionali e UE."""
    if richiesta is None:
        return await RG.regione_ente(db, amb.ente_id)
    richiesta = richiesta.strip().lower()
    if richiesta in ("", "nessuna"):
        return None
    if richiesta not in await RG.codici(db, amb.ente_id):
        raise ErroreStrumento(f"Regione sconosciuta: {richiesta} (vedi elenca_regioni)")
    return richiesta


async def _argomento(db: AsyncSession, amb: Ambito, codice: str) -> M.SpecArgomento:
    a = await recupero.argomento(db, amb.ente_id, codice)
    if a is None:
        raise ErroreStrumento(f"Argomento sconosciuto o disattivato: {codice} (vedi elenca_argomenti)")
    return a


def _sotto(a: M.SpecArgomento, args: dict[str, Any]) -> dict[str, Any] | None:
    codice = str(args.get("sottoargomento") or "").strip().lower()
    if not codice:
        return None
    s = SA.trova(a, codice)
    if s is None:
        raise ErroreStrumento(f"Sottoargomento sconosciuto per {a.codice}: {codice} (vedi elenca_argomenti)")
    return s


def _giorno(d: date | None) -> str | None:
    return d.isoformat() if d else None


def scheda_fonte(f: M.SpecFonte) -> dict[str, Any]:
    v = {"chiave": f.chiave, "categoria": f.categoria, "tipo": f.tipo, "estremi": f.estremi, "titolo": f.titolo,
         "breve": f.breve, "stato": f.stato, "sostituito_da": f.sostituito_da, "data": f.data,
         "etichette": f.etichette or [], "ambito": f.ambito or M.NAZIONALE, "regione": f.regione or None,
         "url": recupero.url_fonte(f)}  # fmt: skip
    if f.bando:
        v.update({"scadenza": _giorno(f.scadenza), "apertura": _giorno(f.apertura), "stato_bando": f.stato_bando,
                  "destinatari": f.destinatari or [], "programma": f.programma, "dotazione": f.dotazione})  # fmt: skip
    return v


# --- strumenti -----------------------------------------------------------------------------------


async def elenca_argomenti(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    regione = await _regione(db, amb, args.get("regione"))
    righe = (await db.scalars(select(M.SpecArgomento).where(M.SpecArgomento.ente_id == amb.ente_id,
                                                             M.SpecArgomento.attivo.is_(True))
                              .order_by(M.SpecArgomento.ordine, M.SpecArgomento.nome))).all()  # fmt: skip
    uscita = []
    for a in righe:
        fonti = await recupero.fonti_ammesse(db, a.id, regione=regione, oggi=amb.giorno())
        uscita.append({
            "codice": a.codice, "nome": a.nome, "descrizione": a.descrizione, "versione": a.versione,
            "aggiornato_il": a.aggiornato_il.isoformat() if a.aggiornato_il else None,
            "fonti": {"norme": sum(f.categoria == M.NORMA for f in fonti.values()),
                      "documenti": sum(f.categoria != M.NORMA for f in fonti.values()),
                      "regionali": sum(bool(f.regione) for f in fonti.values()),
                      "bandi_aperti": sum(f.bando for f in fonti.values())},
            "regione_con_elenchi": await RG.ha_elenchi(db, a.id, regione) if regione else None,
            "sottoargomenti": SA.pubblico(a),
        })  # fmt: skip
    return _base(amb, regione=regione, argomenti=uscita)


async def elenca_regioni(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    return _base(amb, regione_ente=await RG.regione_ente(db, amb.ente_id), regioni=await RG.elenco(db, amb.ente_id))


async def cerca_fonti(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    a = await _argomento(db, amb, args["argomento"])
    regione = await _regione(db, amb, args.get("regione"))
    domanda = str(args["domanda"]).strip()
    if not domanda:
        raise ErroreStrumento("La domanda è vuota")
    sotto = _sotto(a, args)
    trovati = await recupero.cerca(db, amb.ente_id, a.codice, domanda, quanti=int(args.get("quanti") or 8),
                                   solo_vigenti=args.get("solo_vigenti", True) is not False, tipi=args.get("tipi"),
                                   etichette=args.get("etichette"), embedding=amb.embedding, regione=regione,
                                   oggi=amb.giorno(), sottoargomento=sotto and sotto["codice"])  # fmt: skip
    passaggi = []
    for t in trovati:
        d = t.come_dict()
        d.pop("id", None)
        d.pop("fonte_id", None)
        passaggi.append(d)
    con_elenchi = await RG.ha_elenchi(db, a.id, regione) if regione else True
    avvisi = []
    nome_regione = await RG.nome(db, amb.ente_id, regione) if regione else None
    if regione and not con_elenchi:
        avvisi.append(f"Per l'argomento {a.nome} non ci sono ancora le fonti della regione {nome_regione}: "
                      "solo fonti nazionali ed europee.")  # fmt: skip
    return _base(amb, argomento={"codice": a.codice, "nome": a.nome}, regione=regione, regione_nome=nome_regione,
                 sottoargomento={"codice": sotto["codice"], "nome": sotto["nome"]} if sotto else None,
                 regione_con_elenchi=con_elenchi, passaggi=passaggi, avvisi=avvisi)  # fmt: skip


async def fonti_argomento(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    a = await _argomento(db, amb, args["argomento"])
    regione = await _regione(db, amb, args.get("regione"))
    fonti = await recupero.fonti_ammesse(db, a.id, solo_vigenti=args.get("solo_vigenti", False) is True,
                                         regione=regione, oggi=amb.giorno(), tipi=args.get("tipi"),
                                         sotto=_sotto(a, args))  # fmt: skip
    elenco = list(fonti.values())
    if ambito := args.get("ambito"):
        elenco = [f for f in elenco if (f.ambito or M.NAZIONALE) == ambito]
    if testo := str(args.get("testo") or "").strip().lower():
        elenco = [f for f in elenco if any(testo in (x or "").lower() for x in (f.estremi, f.titolo, f.breve, f.chiave))]
    elenco.sort(key=lambda f: (f.categoria != M.NORMA, f.ambito == M.REGIONALE, f.estremi))
    limite = int(args.get("limite") or 100)
    return _base(amb, argomento={"codice": a.codice, "nome": a.nome}, regione=regione, totale=len(elenco),
                 fonti=[scheda_fonte(f) for f in elenco[:limite]])  # fmt: skip


_ARTICOLO = re.compile(r"(?:^|,\s*)art\.\s*([0-9]+(?:\s*-?\s*[a-z]+)?)", re.IGNORECASE)


def _norma_articolo(valore: str) -> str:
    v = valore.strip().lower()
    v = re.sub(r"^(art(icolo)?\.?)\s*", "", v)
    return re.sub(r"[\s-]+", "", v)


async def testo_fonte(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    a = await _argomento(db, amb, args["argomento"])
    chiave = str(args["fonte"]).strip()
    regioni = [M.NESSUNA_REGIONE]
    if (r := await _regione(db, amb, args.get("regione"))) is not None:
        regioni.append(r)
    candidati = (await db.scalars(select(M.SpecFonte).where(
        M.SpecFonte.argomento_id == a.id, M.SpecFonte.valido_al.is_(None), M.SpecFonte.confermata.is_(True),
        M.SpecFonte.regione.in_(regioni), or_(M.SpecFonte.chiave == chiave, M.SpecFonte.estremi == chiave)))).all()  # fmt: skip
    if not candidati:
        raise ErroreStrumento(f"Fonte non trovata nell'argomento {a.codice}: {chiave} (vedi fonti_argomento)")
    f = sorted(candidati, key=lambda x: x.regione != M.NESSUNA_REGIONE)[0]
    righe = (await db.execute(select(M.SpecPassaggio.riferimento, M.SpecPassaggio.testo)
                              .where(M.SpecPassaggio.fonte_id == f.id).order_by(M.SpecPassaggio.ordine))).all()  # fmt: skip
    articolo = _norma_articolo(str(args.get("articolo") or "")) if args.get("articolo") else None
    passaggi, totale, troncato = [], 0, False
    for rif, testo in righe:
        if articolo:
            m = _ARTICOLO.search(rif or "")
            if not m or _norma_articolo(m.group(1)) != articolo:
                continue
        if totale + len(testo) > MAX_TESTO:
            troncato = True
            break
        passaggi.append({"riferimento": rif, "testo": testo})
        totale += len(testo)
    avvisi = []
    if articolo and not passaggi:
        avvisi.append(f"Nessun passaggio dell'articolo {args.get('articolo')} nell'indice della fonte")
    if troncato:
        avvisi.append(f"Testo oltre {MAX_TESTO} caratteri: restituiti i primi passaggi (chiedere un articolo)")
    if f.stato == M.ABROGATO:
        avvisi.append("Fonte ABROGATA" + (f": sostituita da {f.sostituito_da}" if f.sostituito_da else ""))
    return _base(amb, argomento={"codice": a.codice, "nome": a.nome}, fonte_scheda=scheda_fonte(f),
                 passaggi=passaggi, troncato=troncato, avvisi=avvisi)  # fmt: skip


def _bando_aperto(f: M.SpecFonte, oggi: date, destinatari: str | None) -> bool:
    return (f.stato_bando in (M.APERTO, M.IN_ARRIVO) and (f.scadenza is None or f.scadenza >= oggi)
            and (not destinatari or destinatari in (f.destinatari or [])))  # fmt: skip


async def bandi_aperti(db: AsyncSession, amb: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    regione = await _regione(db, amb, args.get("regione"))
    destinatari = args.get("destinatari", M.ENTI_PUBBLICI) or None
    q = select(M.SpecArgomento).where(M.SpecArgomento.ente_id == amb.ente_id, M.SpecArgomento.attivo.is_(True))
    if args.get("argomento"):
        argomenti = [await _argomento(db, amb, args["argomento"])]
    else:
        argomenti = list((await db.scalars(q.order_by(M.SpecArgomento.ordine))).all())
    regioni = [M.NESSUNA_REGIONE] + ([regione] if regione else [])
    oggi = amb.giorno()
    visti: dict[tuple, dict] = {}
    for a in argomenti:
        righe = (await db.scalars(select(M.SpecFonte).where(
            M.SpecFonte.argomento_id == a.id, M.SpecFonte.valido_al.is_(None), M.SpecFonte.confermata.is_(True),
            M.SpecFonte.categoria == M.DOCUMENTO, M.SpecFonte.tipo == M.BANDO, M.SpecFonte.regione.in_(regioni)))).all()  # fmt: skip
        for f in righe:
            if not _bando_aperto(f, oggi, destinatari):
                continue
            chiave = (f.regione, f.url or f.chiave)
            if chiave in visti:
                visti[chiave]["argomenti"].append(a.codice)
            else:
                visti[chiave] = {**scheda_fonte(f), "argomenti": [a.codice]}
    bandi = sorted(visti.values(), key=lambda b: (b["scadenza"] is None, b["scadenza"] or "", b["estremi"]))
    return _base(amb, regione=regione, destinatari=destinatari, bandi=bandi)


# --- descrittori ---------------------------------------------------------------------------------

_REGIONE = {"type": "string", "maxLength": 40,
            "description": "Codice della regione (vedi elenca_regioni). Se manca: la regione dell'ente. "
                           "\"nessuna\": solo fonti nazionali ed europee."}  # fmt: skip
_ARGOMENTO = {"type": "string", "maxLength": 40,
              "description": "Codice dell'argomento (vedi elenca_argomenti), es. energia, ambiente, antincendio."}  # fmt: skip
_SOTTO = {"type": "string", "maxLength": 40,
          "description": "Codice del sottoargomento (vedi elenca_argomenti), es. cantieri per sicurezza. Se manca: "
                         "tutto l'argomento."}  # fmt: skip
_TIPI = {"type": "array", "maxItems": 20, "items": {"type": "string"},
         "description": "Solo questi tipi di fonte (es. decreto_legislativo, legge_regionale, bando) o "
                        "categorie (norma, documento)."}  # fmt: skip

STRUMENTI: list[Definizione] = [
    Definizione(
        "elenca_argomenti", "Argomenti dell'assistente specialistico",
        "Elenca gli argomenti (ambiente, edilizia, lavori pubblici, antincendio, energia, sicurezza, impianti, sanità, urbanistica, fisco...) "
        "con i sottoargomenti e il numero di fonti ufficiali usabili (norme, documenti, regionali, bandi aperti) per la regione.",
        {"type": "object", "properties": {"regione": _REGIONE}, "additionalProperties": False},
        elenca_argomenti),
    Definizione(
        "elenca_regioni", "Regioni e province autonome",
        "Elenca regioni e province autonome con i siti ufficiali e se ci sono gli elenchi regionali delle fonti; "
        "indica anche la regione in cui opera l'ente.",
        {"type": "object", "properties": {}, "additionalProperties": False},
        elenca_regioni),
    Definizione(
        "cerca_fonti", "Cerca nelle fonti ufficiali",
        "Cerca nelle fonti ufficiali vigenti di un argomento (norme per articolo e comma, sentenze, pareri, regole "
        "tecniche, bandi aperti agli enti pubblici) i passaggi più pertinenti alla domanda. Fonti nazionali ed "
        "europee più quelle della regione. Ogni passaggio ha estremi, riferimento (articolo, comma), testo, url, "
        "ambito e regione: citare sempre gli estremi.",
        {"type": "object", "properties": {
            "domanda": {"type": "string", "maxLength": 2000, "description": "Domanda o parole da cercare."},
            "argomento": _ARGOMENTO,
            "sottoargomento": _SOTTO,
            "regione": _REGIONE,
            "solo_vigenti": {"type": "boolean", "description": "Escludi le norme abrogate (predefinito: sì)."},
            "tipi": _TIPI,
            "etichette": {"type": "array", "maxItems": 20, "items": {"type": "string"},
                          "description": "Solo le fonti con almeno una di queste etichette."},
            "quanti": {"type": "integer", "minimum": 1, "maximum": 30, "description": "Passaggi al massimo (8)."},
        }, "required": ["domanda", "argomento"], "additionalProperties": False},
        cerca_fonti),
    Definizione(
        "fonti_argomento", "Fonti di un argomento",
        "Elenco delle fonti ufficiali di un argomento (nazionali, UE e della regione) con estremi, stato, ambito e "
        "url; filtri per ambito, tipo, testo negli estremi o nel titolo.",
        {"type": "object", "properties": {
            "argomento": _ARGOMENTO,
            "sottoargomento": _SOTTO,
            "regione": _REGIONE,
            "ambito": {"type": "string", "enum": list(M.AMBITI), "description": "nazionale, ue o regionale."},
            "tipi": _TIPI,
            "testo": {"type": "string", "maxLength": 200, "description": "Testo da cercare in estremi e titolo."},
            "solo_vigenti": {"type": "boolean", "description": "Escludi le abrogate (predefinito: no)."},
            "limite": {"type": "integer", "minimum": 1, "maximum": 500, "description": "Fonti al massimo (100)."},
        }, "required": ["argomento"], "additionalProperties": False},
        fonti_argomento),
    Definizione(
        "testo_fonte", "Testo di una fonte",
        "Passaggi indicizzati di una fonte (per articolo e comma, o per paragrafo), anche di un solo articolo. "
        "La fonte si indica con la chiave (vedi fonti_argomento) o con gli estremi esatti.",
        {"type": "object", "properties": {
            "argomento": _ARGOMENTO,
            "fonte": {"type": "string", "maxLength": 500, "description": "Chiave della fonte o estremi esatti."},
            "articolo": {"type": "string", "maxLength": 20, "description": "Solo questo articolo, es. 3 o 2-bis."},
            "regione": _REGIONE,
        }, "required": ["argomento", "fonte"], "additionalProperties": False},
        testo_fonte),
    Definizione(
        "bandi_aperti", "Bandi aperti",
        "Bandi aperti o in arrivo con la scadenza non passata (nazionali e della regione), per destinatari "
        "(predefinito enti_pubblici), di un argomento o di tutti; con scadenza, apertura, programma, dotazione e url.",
        {"type": "object", "properties": {
            "argomento": _ARGOMENTO,
            "regione": _REGIONE,
            "destinatari": {"type": "string", "enum": list(DESTINATARI),
                            "description": "Destinatari del bando (predefinito enti_pubblici)."},
        }, "additionalProperties": False},
        bandi_aperti),
]

PER_NOME = {d.nome: d for d in STRUMENTI}


async def esegui(db: AsyncSession, amb: Ambito, nome: str, argomenti: dict[str, Any]) -> dict[str, Any]:
    """Esegue lo strumento con gli argomenti validati sullo schema (ErroreStrumento se non valgono)."""
    d = PER_NOME.get(nome)
    if d is None:
        raise ErroreStrumento(f"Strumento sconosciuto: {nome}")
    if errore := valida_argomenti(argomenti, d.schema):
        raise ErroreStrumento(errore)
    return await d.funzione(db, amb, argomenti)
