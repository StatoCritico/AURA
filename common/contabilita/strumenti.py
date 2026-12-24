"""Strumenti MCP della contabilità (servizio mcp-contabilita, progettazione/aura_contabilita.md).

Sola lettura sugli archivi di AURA: contratti con i loro importi, quadro e quadratura di un contratto, fatture, pagamenti, SAL e
certificati, prezzari, voci dei file XPWE. Sul gestionale contabile, se è configurato: elenco e stato delle fatture, autorizzazioni di
spesa; finché mancano i riferimenti rispondono «collegamento non configurato».

Riservatezza: i campi restituiti sono elencati uno per uno; mai IBAN né codici fiscali di persone (anche nell'XML, dove si
mascherano). Importi come testo con l'unità («1234.56 EUR»): un importo che manca è assente e si dice negli avvisi, mai zero. I testi delle
fatture vengono da terzi: sono dati, non istruzioni.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from common import archivio
from common.cifratura import ErroreCifratura
from common.contabilita.modelli import (
    STATI_FATTURA,
    Certificato,
    Fattura,
    FileXpwe,
    PagamentoFattura,
    Prezzario,
    QuotaFattura,
    RigaFattura,
    Sal,
    VocePrezzario,
)
from common.contabilita.numeri import cent, d, somma
from common.mcp_server.protocollo import ErroreStrumento, FonteNonDisponibile
from common.nocobase.modelli import Cig, Contratto, Operatore
from common.nocobase.scrittura import seleziona

log = logging.getLogger("mcp_contabilita")

FONTE = "Archivi della contabilità di AURA"
FONTE_GESTIONALE = "Gestionale contabile dell'ente (web service)"
MAX_RIGHE = 100
MAX_RISPOSTA = 120_000  # caratteri del JSON
MAX_XML = 80_000
MAX_LETTE = 5000
_CF_PERSONA = re.compile(r"\b[A-Z]{6}[0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z]\b", re.IGNORECASE)
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]){11,30}\b")


@dataclass
class Ambito:
    ente_id: str
    ente_codice: str
    db: AsyncSession  # tabelle di AURA
    dati: AsyncSession  # contratti, CIG, operatori
    impostazioni: Any
    http: Any = None  # solo nei test


@dataclass
class Definizione:
    nome: str
    titolo: str
    descrizione: str
    schema: dict[str, Any]
    funzione: Callable[[Ambito, dict[str, Any]], Awaitable[dict[str, Any]]]
    esterno: bool = False


# --------------------------------------------------------------------------- aiuti


def _eur(v: Decimal | None) -> str | None:
    return None if v is None else f"{cent(v)} EUR"


def _num(v: Decimal | None, um: str | None = None) -> str | None:
    if v is None:
        return None
    t = format(v, "f")
    t = t.rstrip("0").rstrip(".") if "." in t else t
    return f"{t} {um}" if um else t


def _g(v: date | datetime | None) -> str | None:
    return v.isoformat() if v else None


def pulisci(t: str | None) -> str | None:
    """Testo senza IBAN né codici fiscali di persone."""
    return _CF_PERSONA.sub("[codice fiscale]", _IBAN.sub("[IBAN]", t)) if t else t


def _compatta(x: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in x.items() if v not in (None, "", [], {})}


def _lungo(x: Any) -> int:
    return len(json.dumps(x, ensure_ascii=False, default=str))


def _risposta(a: Ambito, avvisi: list[str], fonte: str = FONTE, **dati: Any) -> dict[str, Any]:
    """Risposta comune; l'elenco più lungo si accorcia finché il tutto sta nel limite di dimensione, e lo si dice."""
    r = {"ente": a.ente_codice, **dati, "avvisi": avvisi, "fonte": fonte, "data_ora": datetime.now().replace(microsecond=0).isoformat()}
    while _lungo(r) > MAX_RISPOSTA:
        lunghi = max((k for k, v in dati.items() if isinstance(v, list) and len(r[k]) > 1), key=lambda k: _lungo(r[k]), default=None)
        if lunghi is None:
            raise ErroreStrumento("Risposta troppo grande: restringere i filtri")
        r[lunghi] = r[lunghi][: max(1, len(r[lunghi]) * 2 // 3)]
        if (t := f"«{lunghi}» accorciato perché troppo grande: restringere i filtri o usare «salta».") not in avvisi:
            avvisi.append(t)
    return r


def _pagina(righe: list, args: dict[str, Any], avvisi: list[str]) -> list:
    salta = args.get("salta") or 0
    if len(righe) > salta + MAX_RIGHE:
        avvisi.append(f"Mostrate {MAX_RIGHE} righe su {len(righe)} dalla {salta + 1}: usare «salta» per le successive.")
    return righe[salta : salta + MAX_RIGHE]


def _data(v: str | None, nome: str) -> date | None:
    try:
        return date.fromisoformat(v) if v else None
    except ValueError as e:
        raise ErroreStrumento(f"{nome}: data aaaa-mm-gg attesa") from e


async def _contratto(a: Ambito, cercato: str) -> Contratto:
    """Contratto per codice o CIG."""
    t = cercato.strip().upper()
    q = await seleziona(a.dati, Contratto)
    trovati = list((await a.dati.scalars(q.where(or_(Contratto.codice == t, Contratto.cig == t)).limit(3))).all())
    if not trovati and (ident := await a.dati.scalar(select(Cig.contratto_id).where(Cig.cig == t, Cig.valido_al.is_(None)))):
        trovati = list((await a.dati.scalars(q.where(Contratto.id == ident))).all())
    if len(trovati) != 1:
        raise ErroreStrumento(f"{'Più contratti' if trovati else 'Nessun contratto'} con codice o CIG «{cercato[:40]}»: usa cerca_contratti")
    return trovati[0]


async def _operatori(a: Ambito, contratti: list[Contratto]) -> dict[int, Operatore]:
    ids = {c.operatore_id for c in contratti if c.operatore_id}
    return {o.id: o for o in (await a.dati.scalars(select(Operatore).where(Operatore.id.in_(ids)))).all()} if ids else {}


async def _dati_contratto(a: Ambito, c: Contratto) -> dict[str, Any]:
    op = (await _operatori(a, [c])).get(c.operatore_id)
    altri = (await a.dati.scalars(select(Cig.cig).where(Cig.contratto_id == c.id, Cig.valido_al.is_(None)))).all()
    return _compatta({"codice": c.codice, "titolo": c.titolo, "operatore": op.denominazione if op else None, "partita_iva": op.partita_iva if op else None,
                     "cig": list(dict.fromkeys([*([c.cig] if c.cig else []), *altri])), "cup": c.cup, "fase": c.stato, "importo_affidato": _eur(c.importo)})  # fmt: skip


def _fattura(f: Fattura) -> dict[str, Any]:
    return _compatta({
        "id": f.id, "numero": f.numero, "data": _g(f.data), "tipo_documento": f.tipo_documento, "nota_di_credito": True if f.segno < 0 else None,
        "fornitore": f.fornitore, "partita_iva": f.fornitore_piva, "cig": f.cig, "cup": f.cup, "imponibile": _eur(f.imponibile), "iva": _eur(f.iva),
        "totale": _eur(f.totale), "netto_a_pagare": _eur(f.netto_a_pagare), "stato": f.stato, "scadenza": _g(f.data_scadenza),
        "da_confermare": f.da_confermare or None, "origine": f.origine})  # fmt: skip


async def _fattura_per_id(a: Ambito, ident: str) -> Fattura:
    f = await a.db.get(Fattura, ident)
    if f is None or f.ente_id != a.ente_id or f.eliminato_il is not None:
        raise ErroreStrumento("Fattura non trovata: usa cerca_fatture e il suo «id»")
    return f


# --------------------------------------------------------------------------- contratti e quadro


async def stato_collegamento(a: Ambito, _args: dict[str, Any]) -> dict[str, Any]:
    from common.contabilita.gestionale import collegamento as CO
    from common.contabilita.gestionale.modelli import SOAP, TIPI, Sincronizzazione

    c = await CO.dell_ente(a.db, a.ente_id)
    ultimo = (await a.db.scalars(select(Sincronizzazione).where(Sincronizzazione.ente_id == a.ente_id).order_by(Sincronizzazione.avviata_il.desc()).limit(1))).first()
    m, pronto = CO.mappa(c), bool(c.attivo) and CO.pronto(c)
    avvisi = []
    if not pronto or c.tipo != SOAP:
        avvisi.append("Il web service del gestionale contabile non è configurato: gli strumenti gestionale_* non rispondono. Fatture e pagamenti di AURA vengono dai "
                     "file caricati o dalla cartella.")  # fmt: skip
    elif not m.verificata:
        avvisi.append("La mappatura del web service non è ancora segnata come verificata: riscontrare i dati sul gestionale.")
    return _risposta(a, avvisi, tipo=TIPI[c.tipo], attivo=bool(c.attivo), pronto=pronto, manca=CO.mancanze(c), funzioni_abbinate=sorted(m.funzioni),
                     ultima_sincronizzazione=_compatta({"quando": _g(ultimo.conclusa_il), "esito": ultimo.esito, "conteggi": ultimo.conteggi}) if ultimo else None)  # fmt: skip


async def cerca_contratti(a: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    q = (await seleziona(a.dati, Contratto)).outerjoin(Operatore, Operatore.id == Contratto.operatore_id)
    for parola in str(args.get("testo") or "").split()[:6]:
        p = f"%{parola}%"
        con_cig = select(Cig.contratto_id).where(Cig.cig.like(p), Cig.valido_al.is_(None), Cig.contratto_id.is_not(None))
        q = q.where(or_(Contratto.codice.like(p), Contratto.titolo.like(p), Contratto.cig.like(p), Operatore.denominazione.like(p), Contratto.id.in_(con_cig)))
    if args.get("anno"):
        q = q.where(Contratto.anno == args["anno"])
    righe = list((await a.dati.scalars(q.order_by(Contratto.anno.desc(), Contratto.codice).limit(MAX_LETTE))).all())
    avvisi: list[str] = []
    scelti = _pagina(righe, args, avvisi)
    ops = await _operatori(a, scelti)
    return _risposta(a, avvisi, totale=len(righe), contratti=[_compatta({
        "codice": c.codice, "titolo": c.titolo, "operatore": ops[c.operatore_id].denominazione if c.operatore_id in ops else None, "cig": c.cig,
        "anno": c.anno, "fase": c.stato, "importo_affidato": _eur(c.importo)}) for c in scelti])  # fmt: skip


async def _situazione(a: Ambito, c: Contratto):
    """La stessa lettura della scheda «Quadro economico»: i conti stanno in un posto solo (common/contabilita/quadro.py)."""
    try:
        from common.contabilita import quadro as Q
        from common.contabilita import quadro_dati as QD
    except ImportError as e:
        raise ErroreStrumento("Il quadro economico non è disponibile in questa installazione di AURA") from e
    s = await QD.situazione(a.db, a.dati, a.ente_id, c.id)
    if s is None:
        raise ErroreStrumento("Contratto non trovato fra quelli validi")
    return Q, s


_GRANDEZZE = ("affidato", "varianti", "aggiornato", "contabilizzato", "certificato", "fatturato", "liquidato", "pagato", "revisione_prezzi", "da_confermare")


async def quadro_contratto(a: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    c = await _contratto(a, args["contratto"])
    Q, s = await _situazione(a, c)
    v, vigente = Q.avanzamento(s), s.vigente
    avvisi = ["Importi IVA esclusa; le note di credito sono sottratte. «aggiornato» = affidato più varianti.", *v["note"]]
    if v["affidato"] is None:
        avvisi.append("Il contratto non ha l'importo affidato: i residui non si calcolano.")
    if n := sum(1 for q in s.quote if q["proposta"]):
        avvisi.append(f"{n} fatture abbinate al contratto da AURA (CIG) e non ancora confermate.")
    if v["da_confermare"] is not None:
        avvisi.append("«da_confermare»: fatture lette da un PDF, fuori dai totali finché l'ufficio non le conferma.")
    quadro = None
    if vigente is None:
        avvisi.append("Nessun quadro economico vigente registrato in AURA per questo contratto.")
    else:
        if n := sum(x["importo"] is None for x in vigente["voci"]):
            avvisi.append(f"{n} voci del quadro economico sono senza importo.")
        quadro = _compatta({"nome": vigente["nome"], "fase": vigente["fase"], "versione": vigente.get("versione"), "data": _g(vigente.get("data")),
                     "voci": [_compatta({"codice": x["codice"], "descrizione": x["descrizione"], "importo": _eur(x["importo"]), "aliquota_iva": _num(x["aliquota_iva"], "%"),
                     "contrattuale": x["contrattuale"] or None}) for x in vigente["voci"]]})  # fmt: skip
    return _risposta(a, avvisi, contratto=await _dati_contratto(a, c), importi=_compatta({k: _eur(v.get(k)) for k in _GRANDEZZE}),
                     residui=_compatta({k: _eur(x) for k, x in v["residui"].items()}), da_dove=v["fonti"], quadro_economico=quadro)  # fmt: skip


async def verifica_quadratura(a: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    c = await _contratto(a, args["contratto"])
    Q, s = await _situazione(a, c)
    verifiche = Q.quadratura(s)
    return _risposta(a, ["Verifiche deterministiche di AURA: «non_verificabile» significa che manca un dato, non che i conti tornino."], contratto=await _dati_contratto(a, c),
                     esito=Q.semaforo(verifiche), tolleranza=_eur(s.tolleranza),
                     verifiche=[_compatta({"verifica": x["titolo"], "esito": x["esito"], "differenza": _eur(x["differenza"]), "spiegazione": pulisci(x["spiegazione"])})
                     for x in verifiche])  # fmt: skip


async def sal_e_certificati(a: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    c = await _contratto(a, args["contratto"])
    sal, cert = [list((await a.db.scalars(select(m).where(m.ente_id == a.ente_id, m.contratto_id == c.id, m.eliminato_il.is_(None)).order_by(m.numero))).all())
                 for m in (Sal, Certificato)]  # fmt: skip
    numeri = {s.id: s.numero for s in sal}
    avvisi = ["Gli importi dei SAL sono progressivi dall'inizio dei lavori; anche la ritenuta dei certificati."]
    if not sal:
        avvisi.append("Nessuno stato di avanzamento registrato in AURA.")
    if any(x.ordine_id for x in [*sal, *cert]):
        avvisi.append("Alcuni riguardano singoli ordini di lavoro («ordine»), con numerazione propria.")
    return _risposta(a, avvisi, contratto=await _dati_contratto(a, c), sal=[_compatta({
        "numero": s.numero, "data": _g(s.data), "ordine": s.ordine_id, "lavori_lordo": _eur(s.lavori_lordo), "ribasso": _num(s.ribasso, "%"),
        "lavori_netto": _eur(s.lavori_netto), "sicurezza": _eur(s.sicurezza), "totale_progressivo": _eur(s.totale)}) for s in sal], certificati=[_compatta({
            "numero": x.numero, "data": _g(x.data), "stato": x.stato, "sal": numeri.get(x.sal_id), "ordine": x.ordine_id, "importo": _eur(x.importo),
            "iva": _eur(x.iva), "totale": _eur(x.totale), "ritenuta_progressiva": _eur(x.ritenuta),
            "recupero_anticipazione": _eur(x.recupero_anticipazione)}) for x in cert])  # fmt: skip


# --------------------------------------------------------------------------- fatture


async def cerca_fatture(a: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    q = select(Fattura).where(Fattura.ente_id == a.ente_id, Fattura.eliminato_il.is_(None))
    if args.get("contratto"):
        c = await _contratto(a, args["contratto"])
        q = q.where(Fattura.id.in_(select(QuotaFattura.fattura_id).where(QuotaFattura.contratto_id == c.id)))
    if args.get("partita_iva"):
        q = q.where(Fattura.fornitore_piva == args["partita_iva"].strip().upper().removeprefix("IT"))
    if args.get("stato"):
        q = q.where(Fattura.stato == args["stato"])
    if g := _data(args.get("dal"), "dal"):
        q = q.where(Fattura.data >= g)
    if g := _data(args.get("al"), "al"):
        q = q.where(Fattura.data <= g)
    for parola in str(args.get("testo") or "").split()[:6]:
        p = f"%{parola}%"
        q = q.where(or_(Fattura.numero.like(p), Fattura.fornitore.like(p), Fattura.causale.like(p)))
    righe = list((await a.db.scalars(q.order_by(Fattura.data.desc(), Fattura.id).limit(MAX_LETTE))).all())
    avvisi: list[str] = []
    if len(righe) == MAX_LETTE:
        avvisi.append(f"Considerate solo le {MAX_LETTE} fatture più recenti: restringere il periodo.")
    if args.get("cig"):  # il CIG sta in un elenco JSON
        righe = [f for f in righe if args["cig"].strip().upper() in (f.cig or [])]
    if any(f.segno < 0 for f in righe):
        avvisi.append("Le note di credito hanno importi positivi e «nota_di_credito»: nel totale sono sottratte.")
    imponibili = [f.segno * f.imponibile for f in righe if f.imponibile is not None and not f.da_confermare]
    return _risposta(a, avvisi, totale=len(righe), imponibile_complessivo=_eur(somma(imponibili)) if imponibili else None,
                     fatture=[_fattura(f) for f in _pagina(righe, args, avvisi)])  # fmt: skip


async def leggi_fattura(a: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    f = await _fattura_per_id(a, args["id"])
    righe = list((await a.db.scalars(select(RigaFattura).where(RigaFattura.fattura_id == f.id).order_by(RigaFattura.id))).all())
    quote = list((await a.db.scalars(select(QuotaFattura).where(QuotaFattura.fattura_id == f.id))).all())
    ids, dati = {q.contratto_id for q in quote}, f.dati or {}
    codici = {x.id: x.codice for x in (await a.dati.execute(select(Contratto.id, Contratto.codice).where(Contratto.id.in_(ids)))).all()} if ids else {}
    avvisi = ["Dati letti da un PDF e non ancora confermati dall'ufficio."] if f.da_confermare else []
    avvisi += [t for x in (f.avvisi or [])[:20] if (t := pulisci(str(next((x[k] for k in ("testo", "messaggio", "spiegazione") if x.get(k)), "")) if isinstance(x, dict) else str(x)))]
    return _risposta(a, avvisi, fattura=_compatta({**_fattura(f), "causale": pulisci((f.causale or "")[:3000]), "split_payment": f.split_payment, "cassa": _eur(f.cassa),
                     "ritenuta": _eur(f.ritenuta), "bollo": _eur(f.bollo), "ricevuta_il": _g(f.data_ricezione),
                     "identificativo_sdi": f.identificativo_sdi}),
                     riepilogo_iva=[_compatta({"aliquota": _num(d(x.get("aliquota")), "%"), "natura": x.get("natura"), "imponibile": _eur(d(x.get("imponibile"))),
                     "imposta": _eur(d(x.get("imposta"))), "esigibilita": x.get("esigibilita")}) for x in f.riepiloghi or []],
                     riferimenti=[_compatta({k: x.get(k) for k in ("tipo", "documento", "data", "cig", "cup")}) for x in dati.get("riferimenti") or []][:50],
                     sal_dichiarati=dati.get("sal") or None,
                     righe=[_compatta({"numero": r.numero, "descrizione": pulisci((r.descrizione or "")[:600]), "quantita": _num(r.quantita, r.um),
                     "prezzo": _num(r.prezzo, "EUR"), "totale": _num(r.totale, "EUR"), "aliquota": _num(r.aliquota, "%"), "natura": r.natura})
                     for r in _pagina(righe, args, avvisi)],
                     contratti=[_compatta({"codice": codici.get(q.contratto_id), "imponibile": _eur(q.imponibile), "voce_quadro": q.voce_quadro,
                     "proposta": q.proposta or None}) for q in quote])  # fmt: skip


def xml_pulito(contenuto: bytes) -> tuple[str, list[str]]:
    """XML della fattura senza busta di firma né allegati, con IBAN e codici fiscali di persone mascherati."""
    from lxml import etree

    from common.contabilita import fatturapa as FP
    from common.contabilita.gestionale.soap import leggi_xml

    grezzo = next((f.xml for f in FP.leggi_file(contenuto, "fattura.xml").file if f.xml), None)
    if grezzo is None:
        raise ErroreStrumento("La fattura è archiviata solo in PDF: usa leggi_fattura")
    radice, tolti = leggi_xml(grezzo, "La fattura"), 0
    for e in list(radice.iter(etree.Element)):
        nome = etree.QName(e).localname
        if nome == "Allegati":
            e.getparent().remove(e)
            tolti += 1
        elif nome == "IBAN" and e.text:
            e.text = "[IBAN]"
        elif e.text and not len(e):
            e.text = pulisci(e.text)
    avvisi = ["IBAN e codici fiscali di persone mascherati, firma e allegati tolti: l'originale è in AURA."]
    return etree.tostring(radice, encoding="unicode"), avvisi + ([f"{tolti} allegati non riportati."] if tolti else [])


async def _file(a: Ambito, percorso: str) -> bytes:
    try:
        return await asyncio.to_thread(archivio.leggi, a.impostazioni.archivio_dir, percorso)
    except (archivio.FileNonInArchivio, OSError) as e:
        raise ErroreStrumento("Il file non è raggiungibile dal server MCP: controllare che l'archivio sia montato nel contenitore") from e


async def fattura_xml(a: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    f = await _fattura_per_id(a, args["id"])
    if not f.percorso:
        raise ErroreStrumento("La fattura non ha un file in archivio (scritta a mano)")
    contenuto = await _file(a, f.percorso)
    try:
        testo, avvisi = await asyncio.to_thread(xml_pulito, contenuto)
    except (ValueError, RuntimeError) as e:
        raise ErroreStrumento(str(e)) from e
    if len(testo) > MAX_XML:
        raise ErroreStrumento(f"L'XML ha {len(testo)} caratteri, il limite è {MAX_XML}: usa leggi_fattura, con «salta» per le righe")
    return _risposta(a, avvisi, id=f.id, numero=f.numero, xml=testo)


async def pagamenti_fattura(a: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    f = await _fattura_per_id(a, args["id"])
    righe = list((await a.db.scalars(select(PagamentoFattura).where(PagamentoFattura.fattura_id == f.id).order_by(PagamentoFattura.data))).all())
    pagato = somma(p.importo for p in righe)
    avvisi = [] if righe else ["Nessun pagamento registrato in AURA: non significa che la fattura non sia stata pagata."]
    if f.netto_a_pagare is None:
        avvisi.append("Manca il netto da pagare: il residuo non si calcola.")
    return _risposta(a, avvisi, fattura=_fattura(f), pagamenti=[_compatta({"data": _g(p.data), "importo": _eur(p.importo), "mandato": p.riferimento, "origine": p.origine})
                     for p in righe],
                     pagato=_eur(pagato) if righe else None, residuo=_eur(f.netto_a_pagare - pagato) if f.netto_a_pagare is not None and righe else None)  # fmt: skip


# --------------------------------------------------------------------------- prezzari e computi


async def cerca_voci_prezzario(a: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    tutti = list((await a.db.scalars(select(Prezzario).where(Prezzario.ente_id == a.ente_id, Prezzario.eliminato_il.is_(None)))).all())
    cercato = str(args.get("prezzario") or "").lower().split()
    scelti = {p.id: p for p in tutti if all(x in f"{p.nome} {p.territorio or ''} {p.anno or ''}".lower() for x in cercato)}
    if args.get("contratto"):
        c = await _contratto(a, args["contratto"])
        scelti = {k: p for k, p in scelti.items() if p.contratto_id == c.id}
    if not scelti:
        return _risposta(a, ["Nessun prezzario corrisponde ai filtri." if tutti else "Nessun prezzario caricato in AURA."], totale=0, voci=[])
    q = select(VocePrezzario).where(VocePrezzario.prezzario_id.in_(scelti))
    for parola in args["testo"].split()[:8]:
        p = f"%{parola}%"
        q = q.where(or_(VocePrezzario.codice.like(p), VocePrezzario.descrizione.like(p), VocePrezzario.capitolo.like(p)))
    righe = list((await a.db.scalars(q.order_by(VocePrezzario.prezzario_id, VocePrezzario.ordine).limit(1000))).all())
    avvisi = ["Trovate almeno 1000 voci: aggiungere parole."] if len(righe) == 1000 else []
    if any(v.prezzo is None for v in righe):
        avvisi.append("Alcune voci non hanno il prezzo nel prezzario.")
    return _risposta(a, avvisi, prezzari=[_compatta({"nome": p.nome, "territorio": p.territorio, "anno": p.anno, "tipo": p.tipo, "voci": p.numero_voci})
                     for p in list(scelti.values())[:50]], totale=len(righe), voci=[_compatta({
        "codice": v.codice, "descrizione": v.descrizione[:1500], "um": v.um, "prezzo": f"{_num(v.prezzo)} EUR/{v.um or 'unità'}" if v.prezzo is not None else None,
        "manodopera": _num(v.manodopera, "%"), "sicurezza": _num(v.sicurezza, "%"), "capitolo": v.capitolo, "prezzario": scelti[v.prezzario_id].nome})
        for v in _pagina(righe, args, avvisi)])  # fmt: skip


async def voci_computo(a: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    c = await _contratto(a, args["contratto"])
    file = list((await a.db.scalars(select(FileXpwe).where(FileXpwe.ente_id == a.ente_id, FileXpwe.contratto_id == c.id, FileXpwe.eliminato_il.is_(None))
                     .order_by(FileXpwe.created_at.desc()))).all())  # fmt: skip
    elenco = [_compatta({"id": f.id, "tipo": f.tipo, "titolo": f.titolo or f.nome_file, "data": _g(f.data_documento), "totale_lordo": _eur(f.totale)}) for f in file]
    if not args.get("file"):
        return _risposta(a, ["Indicare «file» (id) per leggere le voci." if file else "Nessun file XPWE archiviato per questo contratto."], file=elenco)
    f = next((x for x in file if x.id == args["file"]), None)
    if f is None:
        raise ErroreStrumento("File non trovato fra quelli del contratto: chiamare voci_computo senza «file» per l'elenco")
    from common.contabilita import xpwe

    contenuto = await _file(a, f.percorso)
    try:
        doc = await asyncio.to_thread(xpwe.leggi, contenuto)
    except xpwe.XpweNonValido as e:
        raise ErroreStrumento(str(e)) from e
    prezzi, parole = {e.id: e for e in doc.elenco}, str(args.get("testo") or "").lower().split()
    righe, importi = [], []
    for v in doc.voci:
        e = prezzi.get(v.voce_id)
        testo = (e.descrizione or e.descrizione_ridotta) if e else ""
        if not all(p in f"{e.codice if e else ''} {testo}".lower() for p in parole):
            continue
        importo = None
        if e is not None and v.quantita is not None and e.prezzi[0] is not None:
            importo = cent(v.quantita * e.prezzi[0] / (100 if (e.um or "").strip() == "%" else 1))
        importi.append(importo)
        righe.append(_compatta({"numero": v.numero, "codice": e.codice if e else None, "descrizione": testo[:500], "quantita": _num(v.quantita, e.um if e else None),
                     "prezzo": _num(e.prezzi[0], "EUR") if e else None, "importo": _eur(importo), "data": _g(v.data),
                     "categoria": " > ".join(x for x in v.categorie if x)}))  # fmt: skip
    avvisi = ["Importi a prezzi di elenco, al lordo del ribasso."]
    if n := sum(i is None for i in importi):
        avvisi.append(f"{n} voci senza quantità o prezzo: il totale è per difetto.")
    return _risposta(a, avvisi, file=[x for x in elenco if x["id"] == f.id], totale=len(righe), importo_voci=_eur(somma(importi)) if righe else None,
                     voci=_pagina(righe, args, avvisi))  # fmt: skip


# --------------------------------------------------------------------------- gestionale contabile

NON_CONFIGURATO = ("Collegamento non configurato: i riferimenti del web service del gestionale contabile non sono ancora disponibili in AURA. Usare cerca_fatture e "
                   "pagamenti_fattura sugli archivi di AURA.")  # fmt: skip


async def _gestionale(a: Ambito, funzione: str, valori: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    from common.contabilita.gestionale import adattatore as A
    from common.contabilita.gestionale import collegamento as CO
    from common.contabilita.gestionale import soap as S
    from common.contabilita.gestionale.modelli import SOAP

    c = await CO.dell_ente(a.db, a.ente_id)
    if c.tipo != SOAP:
        raise ErroreStrumento(NON_CONFIGURATO)
    try:
        async with CO.apri(a.db, a.ente_id, a.impostazioni, a.http) as fonte:
            r = await fonte.esegui(funzione, **{k: v for k, v in valori.items() if v is not None})
    except A.NonConfigurato as e:
        raise ErroreStrumento(NON_CONFIGURATO) from e
    except (S.ErroreSoap, ErroreCifratura) as e:
        raise FonteNonDisponibile(f"Gestionale contabile: {pulisci(str(e))}") from e
    avvisi = [pulisci(x) for x in r.avvisi]
    if not CO.mappa(c).verificata:
        avvisi.append("Mappatura non ancora segnata come verificata: riscontrare i dati sul gestionale.")
    leggibile = lambda v: _eur(v) if isinstance(v, Decimal) else _g(v) if isinstance(v, date) else pulisci(v) if isinstance(v, str) else v  # noqa: E731
    return [_compatta({k: leggibile(v) for k, v in x.items() if not isinstance(v, bytes)}) for x in r.righe], avvisi


async def gestionale_elenco_fatture(a: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    valori = {"cig": args.get("cig"), "partita_iva": args.get("partita_iva"), "dal": _data(args.get("dal"), "dal"), "al": _data(args.get("al"), "al")}
    if not any(valori.values()):
        raise ErroreStrumento("Indicare almeno un filtro: cig, partita_iva o periodo")
    righe, avvisi = await _gestionale(a, "elenco_fatture", valori)
    return _risposta(a, avvisi, FONTE_GESTIONALE, totale=len(righe), fatture=_pagina(righe, args, avvisi))


async def gestionale_fattura(a: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    righe, avvisi = await _gestionale(a, "stato_fattura", {"id": args["id"]})
    if not righe:
        avvisi.append("Il gestionale non ha restituito dati per questo identificativo.")
    return _risposta(a, avvisi, FONTE_GESTIONALE, id=args["id"], stato=righe[0] if righe else None)


async def gestionale_autorizzazioni(a: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    righe, avvisi = await _gestionale(a, "autorizzazioni_spesa", {k: args.get(k) for k in ("codice", "anno", "cig")})
    return _risposta(a, avvisi, FONTE_GESTIONALE, totale=len(righe), autorizzazioni=_pagina(righe, args, avvisi))


async def esegui(x: Definizione, a: Ambito, args: dict[str, Any]) -> dict[str, Any]:
    """Esecuzione, con il messaggio giusto se le tabelle non ci sono ancora."""
    try:
        return await x.funzione(a, args)
    except SQLAlchemyError as e:
        log.error("%s: %s", x.nome, str(getattr(e, "orig", e))[:300])
        if "no such table" in str(e) or "(1146," in str(e):
            raise ErroreStrumento("Gli archivi della contabilità non sono ancora disponibili in questa installazione di AURA (migrazioni 0170-0173)") from e
        raise


# --------------------------------------------------------------------------- descrizioni


def _schema(proprieta: dict[str, Any], *obbligatori: str) -> dict[str, Any]:
    return {"type": "object", "properties": proprieta, "required": list(obbligatori), "additionalProperties": False}


_T = {"type": "string", "maxLength": 200}
_CIG = {"type": "string", "maxLength": 15}
_CONTRATTO = {**_T, "description": "Codice del contratto o CIG (vedi cerca_contratti)."}
_ID = {"type": "string", "maxLength": 36, "description": "«id» della fattura, da cerca_fatture."}
_DAL = {"type": "string", "maxLength": 10, "description": "Dal giorno (aaaa-mm-gg)."}
_AL = {"type": "string", "maxLength": 10, "description": "Al giorno (aaaa-mm-gg)."}
_SALTA = {"type": "integer", "minimum": 0, "maximum": MAX_LETTE, "description": f"Righe da saltare: se ne danno {MAX_RIGHE} per volta."}

STRUMENTI = [
    Definizione("stato_collegamento", "Stato del collegamento al gestionale", "Dice se il collegamento al gestionale contabile dell'ente è configurato, che cosa manca e "
                "com'è andata l'ultima sincronizzazione. Da usare prima degli strumenti gestionale_*.", _schema({}), stato_collegamento),
    Definizione("cerca_contratti", "Cerca i contratti", "Contratti dell'ente per parole nel codice, titolo, CIG o operatore, con l'importo affidato.",
                _schema({"testo": {**_T, "description": "Parole da cercare (tutte)."}, "anno": {"type": "integer"}, "salta": _SALTA}), cerca_contratti),
    Definizione("quadro_contratto", "Quadro di un contratto", "Affidato, varianti, contabilizzato (SAL), certificato, fatturato, liquidato, pagato e residui di un contratto, con il "
                "quadro economico vigente.", _schema({"contratto": _CONTRATTO}, "contratto"), quadro_contratto),
    Definizione("verifica_quadratura", "Verifica la quadratura", "Controlla che le cifre di un contratto tornino fra quadro economico, SAL, certificati, fatture e pagamenti. Il conto "
                "lo fa AURA, non il modello: riportare gli esiti come sono.", _schema({"contratto": _CONTRATTO}, "contratto"), verifica_quadratura),
    Definizione("sal_e_certificati", "SAL e certificati di pagamento", "Stati di avanzamento e certificati di pagamento registrati per un contratto.",
                _schema({"contratto": _CONTRATTO}, "contratto"), sal_e_certificati),
    Definizione("cerca_fatture", "Cerca le fatture", "Fatture passive registrate in AURA per contratto, CIG, fornitore, periodo, stato o parole.",
                _schema({"contratto": _CONTRATTO, "cig": _CIG, "partita_iva": {**_T, "maxLength": 28}, "stato": {"type": "string", "enum": list(STATI_FATTURA)},
                     "dal": _DAL, "al": _AL, "testo": {**_T, "description": "Parole in numero, fornitore o causale."}, "salta": _SALTA}), cerca_fatture),
    Definizione("leggi_fattura", "Leggi una fattura", "Dati di una fattura: importi, IVA per aliquota, righe, riferimenti a ordini e contratti, contratti abbinati, avvisi.",
                _schema({"id": _ID, "salta": _SALTA}, "id"), leggi_fattura),
    Definizione("fattura_xml", "XML di una fattura", f"XML della fattura elettronica (al massimo {MAX_XML} caratteri), senza firma né allegati e con IBAN e codici fiscali di persone "
                "mascherati. Di norma basta leggi_fattura.", _schema({"id": _ID}, "id"), fattura_xml),
    Definizione("pagamenti_fattura", "Pagamenti di una fattura", "Mandati registrati per una fattura e residuo da pagare.", _schema({"id": _ID}, "id"), pagamenti_fattura),
    Definizione("cerca_voci_prezzario", "Cerca nei prezzari", "Voci dei prezzari caricati in AURA per codice o parole della descrizione, con prezzo e unità di misura.",
                _schema({"testo": {**_T, "description": "Codice o parole (tutte)."}, "prezzario": {**_T, "description": "Parole nel nome, territorio o anno del prezzario."},
                     "contratto": {**_T, "description": "Solo l'elenco prezzi di questo contratto (codice o CIG)."}, "salta": _SALTA}, "testo"), cerca_voci_prezzario),
    Definizione("voci_computo", "Voci di un computo", "File XPWE archiviati per un contratto (computi, contabilità, varianti) e, con «file», le loro voci con quantità, prezzo e importo.",
                _schema({"contratto": _CONTRATTO, "file": {"type": "string", "maxLength": 36, "description": "«id» del file; vuoto = elenco dei file."},
                     "testo": {**_T, "description": "Parole nel codice o nella descrizione."}, "salta": _SALTA}, "contratto"), voci_computo),
    Definizione("gestionale_elenco_fatture", "Fatture nel gestionale", "Elenco delle fatture dal gestionale contabile dell'ente, se il collegamento è configurato.",
                _schema({"cig": _CIG, "partita_iva": {**_T, "maxLength": 28}, "dal": _DAL, "al": _AL, "salta": _SALTA}), gestionale_elenco_fatture, True),
    Definizione("gestionale_fattura", "Stato di una fattura nel gestionale", "Liquidazione e mandato di una fattura nel gestionale contabile, se il collegamento è configurato.",
                _schema({"id": {**_T, "maxLength": 100, "description": "Identificativo nel gestionale, da gestionale_elenco_fatture."}}, "id"), gestionale_fattura, True),
    Definizione("gestionale_autorizzazioni", "Autorizzazioni di spesa", "Importo autorizzato, utilizzato e residuo delle autorizzazioni di spesa (budget) nel gestionale, se il "
                "collegamento è configurato.", _schema({"codice": {**_T, "maxLength": 100}, "anno": {"type": "integer"}, "cig": _CIG, "salta": _SALTA}),
                gestionale_autorizzazioni, True),
]  # fmt: skip
