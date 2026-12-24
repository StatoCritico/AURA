"""Stato di avanzamento ricavato da un file XPWE (23/12/2026). Il formato NON porta i SAL: porta solo le voci misurate, con
una data. Come in PriMus un SAL è «tutto fino alla voce n»; perciò l'utente sceglie il criterio:

- `voci`: dalla prima voce fino alla numero `fino_voce` (posizione nel file, quella che PriMus stampa);
- `tutto`: il file intero è il progressivo (un file per ogni SAL);
- `data`: le voci con la data fino a `fino_data` (le voci copiate in PriMus possono avere date vecchie: da ricontrollare);
- `differenza`: il file meno un altro file (`altro_file_id`).

Gli importi sono progressivi dall'inizio dei lavori, IVA esclusa. Il ribasso si applica al totale dei lavori, non ai
prezzi, dopo aver tolto la sicurezza e ciò che l'utente indica come non soggetto a ribasso.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

from common.contabilita.numeri import ZERO, cent, d, euro, somma
from common.contabilita.xpwe import DocumentoXpwe, VoceComputo

TUTTO, VOCI, DATA, DIFFERENZA = "tutto", "voci", "data", "differenza"
MODI = (VOCI, TUTTO, DATA, DIFFERENZA)
SEPARATORE = " > "


def percorso(livelli: tuple[str, ...]) -> str:
    return SEPARATORE.join(x for x in livelli if x)


def dentro(p: str, scelti: list[str]) -> bool:
    return any(p == s or p.startswith(s + SEPARATORE) for s in scelti if s)


def scelta(doc: DocumentoXpwe, regola: dict | None) -> Callable[[VoceComputo], bool]:
    """Le voci che la regola prende: `flag` (voci segnate della sicurezza nel file), `categorie`, `capitoli`, `codici`."""
    r = regola or {}
    categorie, capitoli = r.get("categorie") or [], r.get("capitoli") or []
    codici = {str(c).strip().upper() for c in r.get("codici") or []}

    def prende(v: VoceComputo) -> bool:
        e = doc.voce_elenco(v.voce_id)
        return ((bool(r.get("flag")) and doc.di_sicurezza(v)) or dentro(percorso(v.categorie), categorie)
                or bool(e and (dentro(percorso(e.capitolo), capitoli) or e.codice.strip().upper() in codici)))  # fmt: skip

    return prende


def voci(doc: DocumentoXpwe, criterio: dict | None) -> list[VoceComputo]:
    """Le voci del file comprese nel SAL (con `differenza`: tutte, poi si toglie l'altro file)."""
    c = criterio or {}
    modo = c.get("modo") or TUTTO
    if modo == VOCI:
        n = int(c.get("fino_voce") or 0)
        if not 1 <= n <= len(doc.voci):
            raise ValueError(f"Indica l'ultima voce del SAL, da 1 a {len(doc.voci)}")
        return [v for v in doc.voci if v.numero <= n]
    if modo == DATA:
        if not c.get("fino_data"):
            raise ValueError("Indica la data fino a cui contare le voci")
        limite = date.fromisoformat(str(c["fino_data"])[:10])
        return [v for v in doc.voci if v.data and v.data <= limite]
    if modo not in MODI:
        raise ValueError("Criterio del SAL non previsto")
    return list(doc.voci)


def _ripartisci(totale: Decimal, pesi: dict[Any, Decimal]) -> dict[Any, Decimal]:
    """Il totale diviso in proporzione ai pesi, al centesimo; la differenza di arrotondamento va sulla quota più grande."""
    s = somma(pesi.values())
    if not pesi or not s:
        return {k: ZERO for k in pesi}
    quote = {k: cent(totale * v / s) for k, v in pesi.items()}
    quote[max(pesi, key=lambda k: abs(pesi[k]))] += totale - somma(quote.values())
    return quote


def ricava(doc: DocumentoXpwe, criterio: dict, ribasso: Decimal, altro: DocumentoXpwe | None = None) -> dict[str, Any]:
    """Importi progressivi del SAL. Nel criterio, oltre a `modo`: `sicurezza` e `altri` (regole di `scelta`),
    `incidenza_sicurezza` (la quota IncSIC dei prezzi non si ribassa), `manodopera_esclusa` (la quota IncMDO non si
    ribassa), `prezzi_ribassati` (il ribasso è già nei prezzi), `aliquota` predefinita e `aliquote` {categoria: aliquota}. ValueError con un messaggio per l'utente."""
    if criterio.get("prezzi_ribassati"):
        ribasso = ZERO
    if ribasso is None or not ZERO <= ribasso < 100:
        raise ValueError("Il ribasso va da 0 a meno di 100 per cento")
    parti = [(doc, v, 1) for v in voci(doc, criterio)]
    if criterio.get("modo") == DIFFERENZA:
        if altro is None:
            raise ValueError("Scegli il file da togliere")
        parti += [(altro, v, -1) for v in altro.voci]
    regole = {id(x): (scelta(x, criterio.get("sicurezza")), scelta(x, criterio.get("altri"))) for x in (doc, altro) if x is not None}
    predefinita = d(criterio.get("aliquota"))
    aliquote = {k: d(v) for k, v in (criterio.get("aliquote") or {}).items()}
    somme: dict[Decimal | None, list[Decimal]] = {}  # aliquota -> [lavori, sicurezza, altri]
    senza_importo, senza_incidenza = [], 0
    for x, v, segno in parti:
        imp = x.importo(v)
        if imp is None:
            senza_importo.append(v.numero)
            continue
        imp *= segno
        p = percorso(v.categorie)
        al = next((a for k, a in sorted(aliquote.items(), key=lambda t: -len(t[0])) if dentro(p, [k])), predefinita)
        quota = somme.setdefault(al, [ZERO, ZERO, ZERO])
        sicurezza, altri = regole[id(x)]
        if sicurezza(v):
            quota[1] += imp
        elif altri(v):
            quota[2] += imp
        else:
            e = x.voce_elenco(v.voce_id)
            s = cent(imp * (e.sicurezza or ZERO) / 100) if criterio.get("incidenza_sicurezza") else ZERO
            m = cent(imp * (e.manodopera or ZERO) / 100) if criterio.get("manodopera_esclusa") else ZERO
            if (criterio.get("incidenza_sicurezza") and e.sicurezza is None) or (criterio.get("manodopera_esclusa") and e.manodopera is None):
                senza_incidenza += 1
            quota[0] += imp - s - m
            quota[1] += s
            quota[2] += m
    lordo, sicurezza, altri = (somma(q[i] for q in somme.values()) for i in range(3))
    r = componi(lordo, ribasso, sicurezza, altri)
    tolto = _ripartisci(lordo - r["lavori_netto"], {k: q[0] for k, q in somme.items()})
    ripartizione = []
    for al in sorted(somme, key=lambda a: -1 if a is None else a, reverse=True):
        q = somme[al]
        for nome, imp in (("Lavori al netto del ribasso", q[0] - tolto[al]), ("Sicurezza", q[1]), ("Altri importi non soggetti a ribasso", q[2])):
            if imp:
                ripartizione.append({"voce": nome, "importo": imp, "aliquota_iva": al})
    avvisi = []
    if senza_importo:
        avvisi.append(f"{len(senza_importo)} voci senza quantità o senza prezzo non sono nel totale: "
                      f"{', '.join(map(str, senza_importo[:10]))}{'…' if len(senza_importo) > 10 else ''}")  # fmt: skip
    if senza_incidenza:
        avvisi.append(f"{senza_incidenza} voci non hanno nel file l'incidenza richiesta: per loro si ribassa tutto il prezzo")
    segnate = [v for x, v, s in parti if s > 0 and x is doc and doc.di_sicurezza(v) and not regole[id(doc)][0](v) and not regole[id(doc)][1](v)]
    if segnate:
        avvisi.append(f"{len(segnate)} voci ({euro(doc.totale(segnate))} euro) nel file sono segnate come sicurezza ma qui si ribassano: conferma se è giusto")
    elif not sicurezza:
        avvisi.append("Nessun importo per la sicurezza: se nel contratto c'è, indica quali voci o categorie la contengono")
    if criterio.get("modo") == DATA:
        avvisi.append("SAL scelto per data: le voci copiate in PriMus tengono spesso la data vecchia, controlla l'elenco delle voci")
    if criterio.get("modo") == DATA and (n := sum(1 for v in doc.voci if not v.data)):
        avvisi.append(f"{n} voci senza data sono rimaste fuori dal SAL")
    return {**r, "ripartizione": ripartizione, "lordo_voci": lordo + sicurezza + altri, "numero_voci": sum(1 for *_, s in parti if s > 0), "avvisi": avvisi}


def riscontro(calcolato: Decimal, atteso: Decimal | None) -> dict[str, Any]:
    """Totale lordo delle voci contro quello stampato da PriMus (facoltativo): resta nel criterio del SAL e, se manca o non
    coincide, il certificato lo dice."""
    return {"calcolato": calcolato, "atteso": atteso, "uguale": atteso is not None and atteso == calcolato}


def componi(lordo: Decimal, ribasso: Decimal, sicurezza: Decimal, altri: Decimal) -> dict[str, Decimal]:
    netto = lordo - cent(lordo * ribasso / 100)
    return {"lavori_lordo": lordo, "ribasso": ribasso, "lavori_netto": netto, "sicurezza": sicurezza, "altri_non_ribassabili": altri,
            "totale": netto + sicurezza + altri}  # fmt: skip


def verifica_ripartizione(ripartizione: list[dict], totale: Decimal) -> None:
    s = somma(d(r.get("importo")) for r in ripartizione)
    if s != totale:
        raise ValueError(f"La ripartizione per aliquota IVA fa {euro(s)} euro, il SAL {euro(totale)}: devono coincidere")


def descrivi(criterio: dict | None) -> str:
    c = criterio or {}
    return {VOCI: f"voci da 1 a {c.get('fino_voce')} del file", DATA: f"voci con data fino al {_it(c.get('fino_data'))}",
            DIFFERENZA: "differenza fra due file", TUTTO: "tutte le voci del file"}.get(c.get("modo"), "importi scritti a mano")  # fmt: skip


def _it(t: Any) -> str:
    t = str(t or "")
    return f"{t[8:10]}/{t[5:7]}/{t[:4]}" if len(t) >= 10 else t
