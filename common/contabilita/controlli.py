"""Controlli sui file XPWE e sui SAL (23/12/2026): AURA segnala, non corregge. Ogni avviso ha gravità, voce e spiegazione."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from common.contabilita import confronti
from common.contabilita.numeri import CENT, ZERO, euro
from common.contabilita.xpwe import ANALISI, LISTINO, SOLO_DESCRIZIONE, DocumentoXpwe

ERRORE, AVVISO, NOTA = "errore", "avviso", "nota"
GRAVITA = (ERRORE, AVVISO, NOTA)
MASSIMO = 500  # avvisi conservati per file
SOGLIA_QUANTITA = Decimal("5")  # percento oltre il computo


def _a(gravita: str, controllo: str, messaggio: str, voce: int | None = None, codice: str | None = None) -> dict[str, Any]:
    return {"gravita": gravita, "controllo": controllo, "messaggio": messaggio, "voce": voce, "codice": codice or None}


def _q(v: Decimal | None) -> str:
    return "–" if v is None else euro(v, max(2, -v.normalize().as_tuple().exponent if v else 2))


def ordina(avvisi: list[dict]) -> list[dict]:
    return sorted(avvisi, key=lambda a: (GRAVITA.index(a["gravita"]), a["voce"] or 0))[:MASSIMO]


def file(doc: DocumentoXpwe, oggi: date | None = None) -> list[dict[str, Any]]:
    """Controlli su un solo file."""
    oggi = oggi or date.today()
    out = [_a(AVVISO, "lettura", t) for t in doc.avvisi]
    richiamate = set()
    senza_data = 0
    for v in doc.voci:
        e = doc.voce_elenco(v.voce_id)
        codice = e.codice if e else None
        richiamate.add(v.voce_id)
        misure, q = doc.quantita_misure(v), doc.quantita(v)
        if e is None:
            out.append(_a(ERRORE, "orfana", "La voce richiama un articolo che non è nell'elenco prezzi del file: il suo importo non è nel totale", v.numero))
        elif e.prezzo is None:
            out.append(_a(ERRORE, "prezzo", "Manca il prezzo: l'importo non è nel totale", v.numero, codice))
        elif not e.prezzo and not e.flags & SOLO_DESCRIZIONE:
            out.append(_a(AVVISO, "prezzo", "Il prezzo è zero", v.numero, codice))
        if q is None:
            out.append(_a(ERRORE, "quantita", "Mancano la quantità e le misure: l'importo non è nel totale", v.numero, codice))
        elif not q:
            out.append(_a(NOTA, "quantita", "La quantità è zero", v.numero, codice))
        elif q < 0:
            out.append(_a(AVVISO, "negativa", f"La quantità della voce è negativa ({_q(q)}): le detrazioni superano le misure", v.numero, codice))
        if v.quantita is not None and misure is not None and abs(v.quantita - misure) >= Decimal(1).scaleb(-doc.decimali_quantita):
            out.append(_a(ERRORE, "misure", f"La quantità scritta è {_q(v.quantita)}, la somma delle misure è {_q(misure)}", v.numero, codice))
        for m in v.misure:
            if m.vedi_voce is not None and doc.voce_computo(m.vedi_voce) is None:
                out.append(_a(AVVISO, "vedi_voce", f"La riga «{m.descrizione[:60]}» richiama una voce che non c'è", v.numero, codice))
        if v.data is None:
            senza_data += 1
        elif v.data > oggi:
            out.append(_a(AVVISO, "data", f"La data della misura è nel futuro ({v.data:%d/%m/%Y})", v.numero, codice))
    if senza_data:
        out.append(_a(NOTA, "data", f"{senza_data} voci senza data"))
    per_codice: dict[str, list] = {}
    for e in doc.elenco:
        if e.codice.strip():
            per_codice.setdefault(e.codice.strip().upper(), []).append(e)
        elif e.id in richiamate:
            out.append(_a(NOTA, "codice", f"Articolo senza codice: «{e.testo[:60]}»"))
    for uguali in per_codice.values():
        prezzi = {e.prezzo for e in uguali}
        if len(uguali) > 1:
            if len(prezzi) > 1:
                testo = "/".join(euro(p) or "vuoto" for p in sorted(prezzi, key=lambda p: p or ZERO))
                out.append(_a(ERRORE, "codice", f"Il codice compare {len(uguali)} volte con prezzi diversi: {testo}", None, uguali[0].codice))
            else:
                out.append(_a(NOTA, "codice", f"Il codice compare {len(uguali)} volte nell'elenco, con lo stesso prezzo", None, uguali[0].codice))
    if doc.voci and doc.tipo != LISTINO and not any(doc.di_sicurezza(v) for v in doc.voci):
        incidenze = any((e := doc.voce_elenco(v.voce_id)) and e.sicurezza for v in doc.voci)
        out.append(_a(AVVISO, "sicurezza", "Nessuna voce è segnata come sicurezza" + (" (i prezzi hanno però una quota per la sicurezza)" if incidenze else "")
                      + ": per il SAL indica quali voci non si ribassano"))  # fmt: skip
    if any(e.flags & ANALISI and not e.analisi for e in doc.elenco):
        out.append(_a(NOTA, "analisi", "Alcuni prezzi sono segnati come «da analisi» ma l'analisi non è nel file"))
    return ordina(out)


def totale_atteso(doc: DocumentoXpwe, atteso: Decimal | None) -> dict[str, Any] | None:
    """Confronto con il totale scritto dall'utente (dalla stampa di PriMus)."""
    if atteso is None:
        return None
    t = doc.totale()
    diff = t - atteso
    if not diff:
        return {"uguale": True, "messaggio": f"Il totale coincide: {euro(t)} euro", "differenza": diff}
    testo = f"AURA calcola {euro(t)} euro, tu hai indicato {euro(atteso)}: {euro(abs(diff))} euro in {'più' if diff > 0 else 'meno'}"
    if abs(diff) <= CENT * max(len(doc.voci), 1):
        testo += ". Può essere un arrotondamento diverso"
    return {"uguale": False, "messaggio": testo, "differenza": diff}


def contro_computo(contabilita: DocumentoXpwe, computo: DocumentoXpwe, soglia: Decimal = SOGLIA_QUANTITA) -> list[dict[str, Any]]:
    """La contabilità (o una variante) rispetto al computo del contratto."""
    out = []
    for r in confronti.raffronta(computo, contabilita):
        voce = r.dopo.voci[0] if r.dopo.voci else None
        nome = r.codice or r.descrizione[:60]
        if r.stato == confronti.NUOVA:
            out.append(_a(AVVISO, "nuova", f"Voce che non è nel computo: {euro(r.dopo.importo)} euro. Serve un nuovo prezzo approvato o una variante", voce, nome))
            continue
        if r.prima.prezzi and r.dopo.prezzi and set(r.dopo.prezzi) - set(r.prima.prezzi):
            out.append(_a(ERRORE, "prezzo_diverso", f"Prezzo {'/'.join(map(euro, r.dopo.prezzi))} nella contabilità, {'/'.join(map(euro, r.prima.prezzi))} "
                          "nel computo", voce, nome))  # fmt: skip
        qa, qb = r.prima.quantita or ZERO, r.dopo.quantita or ZERO
        if qa > 0 and qb > qa * (1 + soglia / 100):
            out.append(_a(AVVISO, "oltre_computo", f"Quantità {_q(qb)} contro {_q(qa)} del computo: {euro((qb - qa) * 100 / qa)}% in più", voce, nome))
    return ordina(out)


def sal(numero: int, totale: Decimal | None, precedente: tuple[int, Decimal | None] | None, contratto: Decimal | None) -> list[dict[str, Any]]:
    """Il SAL rispetto al precedente e al contratto."""
    out = []
    if totale is None:
        return out
    if precedente and precedente[1] is not None and totale < precedente[1]:
        out.append(_a(ERRORE, "minore", f"Il SAL n. {numero} ({euro(totale)}) è minore del SAL n. {precedente[0]} ({euro(precedente[1])}): gli importi "
                      "sono progressivi dall'inizio dei lavori"))  # fmt: skip
    if contratto and totale > contratto:
        out.append(_a(AVVISO, "oltre_contratto", f"Il SAL supera l'importo affidato ({euro(contratto)}) di {euro(totale - contratto)} euro: controlla che ci "
                      "siano varianti o atti aggiuntivi"))  # fmt: skip
    return out


def periodo(prima: DocumentoXpwe, voci_prima, dopo: DocumentoXpwe, voci_dopo) -> list[dict[str, Any]]:
    """Quantità diminuite fra un SAL e il successivo."""
    return ordina([_a(AVVISO, "diminuita", f"La quantità scende da {_q(r.prima.quantita)} a {_q(r.dopo.quantita or ZERO)}", r.dopo.voci[0] if r.dopo.voci else None,
                      r.codice or r.descrizione[:60]) for r in confronti.raffronta(prima, dopo, voci_prima, voci_dopo)
                   if (r.prima.quantita or ZERO) > (r.dopo.quantita or ZERO)])  # fmt: skip


def riepilogo(avvisi: list[dict]) -> dict[str, int]:
    return {g: sum(1 for a in avvisi if a["gravita"] == g) for g in GRAVITA}
