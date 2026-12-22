"""Assistenza nella scelta del codice CPV: 4-5 proposte dal testo dell'affidamento (oggetto, motivazione,
tipo di intervento, categoria SOA, testo dei preventivi) e dalla natura della prestazione.

1. **fase lessicale** (sempre, senza modello): common/cpv/ricerca.py — parole, sinonimi, BM25 sulle
   descrizioni e sui percorsi, filtro e pesi per natura, solo codici proponibili, diversificazione;
2. **riordino con il modello** (facoltativo, se c'è il client LLM di AURA): una rosa di ROSA candidati
   della fase lessicale va al modello, che sceglie i migliori e scrive il motivo. Il modello può solo
   scegliere fra i candidati (un codice inventato si scarta) e non può proporre codici non
   proponibili o incoerenti con la natura. La richiesta passa dal client di AURA, quindi rispetta
   l'instradamento della riservatezza (modello interno o esterno, pseudonimi) e si registra nel
   Registro IA (funzione «cpv»). Se il modello non risponde o sbaglia, restano le proposte lessicali.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict, dataclass, field
from typing import Any

from common.cpv import codici as C
from common.cpv import ricerca as R
from common.cpv.vocabolario import Vocabolario, vocabolario

log = logging.getLogger("common.cpv")

ROSA = 30  # candidati mandati al modello
MAX_TESTO_LLM = 2500
TEMPO_MODELLO = 45  # secondi: oltre, restano le proposte già calcolate (22/12/2026: la finestra girava a vuoto)
MAX_CONTESTO_LLM = 3500
NATURE = ("lavori", "servizi", "servizi_intellettuali", "fornitura", "fornitura_posa")


@dataclass
class SuggerimentoCpv:
    codice: str  # "45331000-6"
    descrizione: str
    percorso: list[tuple[str, str]]  # (codice, descrizione) dalla divisione al codice stesso
    punteggio: float  # 0..1, relativo alla prima proposta
    motivo: str
    parole: list[str] = field(default_factory=list)
    livello: str = ""  # categoria | sottocategoria
    natura: str = ""  # forniture | lavori | servizi
    coerente: bool = True  # divisione coerente con la natura richiesta
    fonte: str = "lessicale"  # lessicale | modello

    def come_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["percorso"] = [{"codice": c, "descrizione": x} for c, x in self.percorso]
        return d


def _natura(natura: str | None) -> str | None:
    if natura in (None, "", "nessuna"):
        return None
    if natura not in NATURE:
        raise ValueError(f"Natura non prevista: {natura} (ammesse: {', '.join(NATURE)})")
    return natura


def _parole_trovate(t: R.Termini, radici: set[str]) -> list[str]:
    uscita = []
    for k in sorted(radici, key=lambda k: ("_" in k, -t.pesi.get(k, 0))):  # prima le parole, poi le coppie
        p = t.origine.get(k)
        if p and p not in uscita and not any(p in u for u in uscita):
            uscita.append(p)
    return uscita[:8]


def _motivo_lessicale(voc: Vocabolario, codice8: str, parole: list[str], natura: str | None) -> str:
    v = voc.voci[codice8]
    pezzi = []
    if parole:
        pezzi.append("Parole trovate: " + ", ".join(parole) + ".")
    antenati = [a.descrizione for a in reversed(voc.antenati(codice8))][1:]  # senza la divisione
    if antenati:
        pezzi.append("Nell'albero: " + " › ".join(antenati) + ".")
    natura_div = {"lavori": "lavori", "forniture": "forniture", "servizi": "servizi"}[v.natura]
    if natura:
        if C.coerente(codice8, natura):
            pezzi.append(f"Divisione {codice8[:2]} ({natura_div}), coerente con la natura della prestazione.")
        else:
            pezzi.append(f"Divisione {codice8[:2]} ({natura_div}): servizio connesso, da usare come CPV secondario.")
    else:
        pezzi.append(f"Divisione {codice8[:2]} ({natura_div}).")
    return " ".join(pezzi)


def _suggerimento(voc: Vocabolario, x: R.Trovato, massimo: float, t: R.Termini, natura: str | None,
                  motivo: str | None = None, fonte: str = "lessicale") -> SuggerimentoCpv:  # fmt: skip
    v = voc.voci[x.codice]
    parole = _parole_trovate(t, x.radici)
    return SuggerimentoCpv(
        codice=v.completo, descrizione=v.descrizione, percorso=voc.percorso(x.codice),
        punteggio=round(x.punteggio / massimo, 3) if massimo > 0 else 0.0,
        motivo=motivo or _motivo_lessicale(voc, x.codice, parole, natura), parole=parole,
        livello=C.LIVELLI[v.livello], natura=v.natura, coerente=C.coerente(x.codice, natura), fonte=fonte,
    )  # fmt: skip


def suggerisci_lessicale(voc: Vocabolario, testo: str, natura: str | None, limite: int = 5, *,
                         contesto: str | None = None) -> tuple[list[R.Trovato], list[R.Trovato], R.Termini]:  # fmt: skip
    """(proposte diversificate, rosa ordinata per punteggio, termini della domanda)."""
    rosa, t = R.classifica(voc, testo, natura, contesto=contesto)
    return R.diversifica(voc, rosa, limite), rosa, t


async def suggerisci(testo: str, natura: str | None, limite: int = 5, sessione=None, *,
                     contesto: str | None = None, llm=None) -> list[SuggerimentoCpv]:  # fmt: skip
    """4-5 codici CPV proponibili più probabili per il testo e la natura della prestazione.

    [testo]: oggetto, motivazione, tipo di intervento, categoria SOA (pesa di più); [contesto]: testo
    estratto dai preventivi (pesa meno); [sessione]: database di AURA (senza: il seme incluso);
    [llm]: client common.llm per il riordino (None: solo fase lessicale)."""
    natura = _natura(natura)
    limite = max(1, min(int(limite or 5), 10))
    voc = await vocabolario(sessione)
    scelti, rosa, t = suggerisci_lessicale(voc, testo or "", natura, limite, contesto=contesto)
    if not scelti:
        return []
    massimo = scelti[0].punteggio
    lessicali = [_suggerimento(voc, x, massimo, t, natura) for x in scelti]
    if llm is None:
        return lessicali
    try:
        return await asyncio.wait_for(_riordina(llm, voc, testo or "", contesto, natura, rosa[:ROSA], t, lessicali, limite), TEMPO_MODELLO)
    except Exception as e:  # noqa: BLE001 - il modello è facoltativo: restano le proposte lessicali
        log.warning("Riordino dei CPV con il modello non riuscito (%s): proposte lessicali", type(e).__name__)
        return lessicali


# --------------------------------------------------------------------------- seconda fase: il modello

SCHEMA_RIORDINO = {
    "type": "object",
    "properties": {
        "scelte": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"codice": {"type": "string"}, "motivo": {"type": "string"}},
                "required": ["codice", "motivo"],
            },
        }
    },
    "required": ["scelte"],
}


def _candidati_testo(voc: Vocabolario, rosa: list[R.Trovato]) -> str:
    righe = []
    for x in rosa:
        v = voc.voci[x.codice]
        percorso = " › ".join(d for _, d in voc.percorso(x.codice)[:-1])
        righe.append(f"- {v.completo} | {v.descrizione} | percorso: {percorso}")
    return "\n".join(righe)


async def _riordina(llm, voc: Vocabolario, testo: str, contesto: str | None, natura: str | None,
                    rosa: list[R.Trovato], t: R.Termini, lessicali: list[SuggerimentoCpv],
                    limite: int) -> list[SuggerimentoCpv]:  # fmt: skip
    from common.llm import testo_prompt
    from common.registro_ia import contesto_ia

    if not rosa:
        return lessicali
    sistema = testo_prompt("cpv_sistema")
    messaggio = testo_prompt(
        "cpv_utente",
        natura=C.ETICHETTE_NATURA.get(natura or "", "non indicata"),
        limite=str(limite),
        testo=testo[:MAX_TESTO_LLM],
        preventivo=(contesto or "")[:MAX_CONTESTO_LLM] or "(nessun preventivo)",
        candidati=_candidati_testo(voc, rosa),
    )
    with contesto_ia(funzione="cpv"):
        risposta = await llm.dati_json(sistema, messaggio, SCHEMA_RIORDINO, interattiva=True)
    per_otto = {x.codice: x for x in rosa}
    massimo = rosa[0].punteggio
    uscita: list[SuggerimentoCpv] = []
    for scelta in (risposta.get("scelte") or [])[: limite * 2]:
        if not isinstance(scelta, dict):
            continue
        s = C.separa(str(scelta.get("codice") or ""))
        x = per_otto.get(s[0]) if s else None
        if x is None or any(u.codice == voc.voci[x.codice].completo for u in uscita):
            continue  # codice inventato, fuori dalla rosa o ripetuto
        motivo = " ".join(str(scelta.get("motivo") or "").split())[:500]
        uscita.append(_suggerimento(voc, x, massimo, t, natura, motivo=motivo or None, fonte="modello"))
        if len(uscita) >= limite:
            break
    if not uscita:
        return lessicali
    # se il modello ne ha scelti meno del limite, si completano con le proposte lessicali
    for s in lessicali:
        if len(uscita) >= limite:
            break
        if all(u.codice != s.codice for u in uscita):
            uscita.append(s)
    # punteggio: l'ordine del modello (decrescente), senza perdere il valore lessicale
    for i, s in enumerate(uscita):
        s.punteggio = round(max(0.05, 1.0 - i * (0.8 / max(1, len(uscita)))), 3)
    return uscita
