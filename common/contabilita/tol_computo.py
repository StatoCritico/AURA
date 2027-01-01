"""TOL di un computo: proposta per ogni voce, importo e peso di ogni tipologia, pesi di un SAL, indice sintetico.

Allegato II.2-bis del D.Lgs. 36/2023, art. 4 e tabelle B e C (letto il 31/12/2026 su un testo coordinato non ufficiale):
- il progettista divide l'importo dei lavori fra le TOL, con precedenza a quelle specializzate; ogni voce sta in una sola TOL;
- peso = importo della TOL / importo complessivo dei lavori;
- i costi della sicurezza si ripartiscono fra le TOL secondo la loro incidenza o in proporzione ai pesi. In proporzione non cambiano
  nessun peso: perciò qui restano fuori dal conto, salvo quelli a cui l'utente dà una TOL. Nei pesi di un SAL non entrano mai;
- con la tabella B le TOL sotto il 4% si possono escludere (`semplifica`); la tabella C vuole tutte le TOL;
- i rifiuti stanno nella TOL della lavorazione, tranne che per le TOL 4, 9, 10, 18 e 19, dove si guarda la TOL 20.

I pesi hanno due decimali e, quando ogni voce ha la sua TOL, sommano esattamente 100: la revisione (revisione.py) lo pretende.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Any

from common.contabilita import classificazione as C
from common.contabilita.classificazione import Regola
from common.contabilita.documenti import Documento, Tabella
from common.contabilita.indici_tol import TOL
from common.contabilita.numeri import CENT, ZERO, euro, somma
from common.contabilita.xpwe import DocumentoXpwe, VoceComputo

CENTO = Decimal(100)
SOGLIA_MINORI = Decimal(4)  # percento, art. 4: solo con la tabella B
CON_RIFIUTI = (4, 9, 10, 18, 19)
FONTE = "D.Lgs. 36/2023, allegato II.2-bis, art. 4 e tabelle B e C"
VALORI = {str(n): f"TOL.{n} {t}" for n, t in TOL.items()}

_DEMOLIZIONI = r"demoli\w*|rimozion\w*|smontaggi\w*|disfaciment\w*|spicconatur\w*|raschiatur\w*|asportazion\w*|svellimento"
_ISOLAMENTO_TUBI = r"(?:coibentazion|coibentator|isolament|guain)\w* (?:\w+ ){0,5}(?:tub|canal|condott)\w*"  # non è l'isolamento di pareti e tetti
# L'ordine conta: prima le tipologie specializzate, in fondo le opere edili. Testo di prezzari_lettura.norma.
REGOLE = (
    Regola("20", r"conferimento|smaltimento|oneri? di (?:discarica|smaltimento|conferimento)|discarica", 60,
           "La TOL 20 vale per i rifiuti delle TOL 4, 9, 10, 18 e 19; per le altre lavorazioni usa la TOL della lavorazione"),
    Regola("4", _DEMOLIZIONI, 40),
    Regola("15", _ISOLAMENTO_TUBI, 100),
    Regola("1", r"massett\w*|sottofond\w* (?:per|di) paviment\w*|impermeabilizzazion\w*|guain\w*|membran\w* (?:bitum|imperm|elastom)\w*", 60),
    Regola("3", r"scav\w* archeologic\w*|archeologic\w*|restauro (?:di |del |della |degli |delle )?(?:superfici|affresch|dipint|stucch|lapide)\w*"),
    Regola("18", r"armamento ferroviari\w*|binari\w* ferroviar\w*|travers\w* ferroviar\w*"),
    Regola("10", r"(?:fresa|scavo meccanizzato) (?:\w+ ){0,4}galleri\w*"),
    Regola("9", r"scav\w* (?:\w+ ){0,3}galleri\w*|galleri\w* natural\w*"),
    Regola("12", r"dragagg\w*|opere marittime|scoglier\w*|difes\w* spondal\w*|opere fluviali"),
    Regola("16", r"impiant\w* (?:di )?(?:depurazion|potabilizzazion)\w*|depurator\w*|potabilizzator\w*"),
    Regola("17", r"segnaletica (?:stradale|orizzontale|verticale)|semafor\w*|barrier\w* (?:stradal|di sicurezza stradal)\w*|guard ?rail|telecomunicazion\w*"),
    Regola("19", r"micropal\w*|pal[oi] (?:trivellat|battut|infiss|di fondazion)\w*|jet grouting|palancol\w*|sondagg\w*|geognostic\w*|prov\w* penetrometric\w*|tirant\w* di ancoraggio"),
    Regola("13", r"cabin\w* (?:elettric\w*|di trasformazione)|media tensione|alta tensione|illuminazione (?:pubblica|stradale)|line\w* aere\w*"),
    Regola("5", r"conglomerat\w* bituminos\w*|asfalt\w*|tappet\w* (?:di|d) usura|binder|pavimentazion\w* stradal\w*"),
    Regola("11", r"acquedott\w*|fognatur\w*|fognari\w*|gasdott\w*|irrigazion\w*|pozzett\w*|caditoi\w*|condott\w* interrat\w*"),
    Regola("8", r"struttur\w* (?:in|di) legno|trav\w* (?:in|di) legno|lamellar\w*|sola\w* (?:in|di) legno|x ?lam"),
    Regola("7", r"calcestruzz\w*|casseform\w*|casser\w*|acciaio (?:in barre|b ?450\w*|per (?:cemento|calcestruzzo) armato)|rete elettrosaldat\w*|cemento armato|sola\w* (?:in|di) latero"),
    Regola("6", r"carpenteri\w* metallic\w*|struttur\w* (?:in|di) (?:acciaio|ferro)|profilat\w* (?:in|di) acciaio|trav\w* (?:in|di) acciaio|acciaio (?:per carpenteria|s ?275|s ?355)"),
    Regola("14", r"impiant\w* (?:elettric|di illuminazion|di terra|antintrusion|di rivelazion|citofon|videocitofon|di videosorv|fotovoltaic|telefonic)\w*|cav[oi] (?:unipolar|multipolar|elettric|"
                 r"fg ?\d)\w*|quadr\w* elettric\w*|interruttor\w*|pres\w* (?:di corrente|elettric\w*|bipass\w*|schuko)|punt\w* (?:luce|presa|comando)|apparecch\w* (?:di illuminazion|illuminant)\w*|"
                 r"plafonier\w*|lampad\w*|canalin\w*|portacav\w*|rivelator\w*|gruppo (?:di continuita|elettrogeno)|dispersor\w*|cablaggi\w*|opere elettriche"),
    Regola("15", r"impiant\w* (?:idric|idraulic|idro|sanitar|termic|meccanic|di climatizzazion|di condizionament|di riscaldament|di ventilazion|gas|antincendi|sprinkler)\w*|idrosanitar\w*|idrico sanitar\w*|"
                 r"caldai\w*|radiator\w*|ventilconvettor\w*|pomp\w* di calore|grupp\w* frigorifer\w*|refrigerator\w*|trattamento (?:dell )?aria|canal\w* (?:per |dell |di )?aria|aeraulic\w*|lavab[oi]\b|"
                 r"vas\w* (?:igienic|wc|sospes)\w*|bidet|piatt\w* doccia|rubinett\w*|miscelator\w*|scald(?:acqua|abagn)\w*|tub(?:azion)?\w* (?:in|di) (?:rame|multistrato|acciaio|polipropilene)|idrant\w*|gas medical\w*|"
                 r"valvol\w*|elettropomp\w*|circolator\w*"),
    Regola("4", r"scav\w*|sbancament\w*|rinterr\w*|rilevat\w*|moviment\w* (?:di )?terra|trasport\w* (?:\w+ ){0,3}(?:risult|terr)\w*|opere a verde|prat[oi]\b|semina|alber\w*|piantumazion\w*|" + _DEMOLIZIONI),
    Regola("1", r"muratur\w*|intonac\w*|tinteggiatur\w*|pittur\w*|vernici\w*|paviment\w*|rivestiment\w*|controsoffitt\w*|cartongess\w*|tramezz\w*|parete|pareti|serrament\w*|infiss\w*|port[ae]\b|finestr\w*|"
                r"isolament\w*|isolant\w*|cappott\w*|copertur\w*|tegol\w*|lattoneri\w*|grond\w*|pluvial\w*|sogli[ae]\b|battiscop\w*|zoccolin\w*|vetr\w*|ponteggi\w*|sola(?:io|i)\b|opere (?:edil|murari)\w*|"
                r"falegnameri\w*|fabbro|marmi|scal[ae]\b|parapett\w*"),
)  # fmt: skip


def pesi(importi: Mapping[int, Decimal], totale: Decimal) -> dict[int, Decimal]:
    """Peso % a due decimali sul `totale`. Se gli importi fanno tutto il totale i pesi sommano 100: i centesimi che avanzano vanno a
    chi ha il resto più grande, a parità alla TOL con l'importo maggiore."""
    if totale <= 0:
        return dict.fromkeys(importi, ZERO)
    veri = {k: v * CENTO / totale for k, v in importi.items()}
    if somma(importi.values()) != totale:
        return {k: v.quantize(CENT, ROUND_HALF_UP) for k, v in veri.items()}
    out = {k: v.quantize(CENT, ROUND_FLOOR) for k, v in veri.items()}
    avanzo = int((CENTO - somma(out.values())) / CENT)
    for k in sorted(veri, key=lambda k: (veri[k] - out[k], importi[k]), reverse=True)[:avanzo]:
        out[k] += CENT
    return out


@dataclass
class Scomposizione:
    importi: dict[int, Decimal] = field(default_factory=dict)  # per TOL, dalla più pesante
    pesi: dict[int, Decimal] = field(default_factory=dict)
    totale: Decimal = ZERO  # base dei pesi
    lavori: Decimal = ZERO  # voci che devono avere una TOL
    senza: Decimal = ZERO  # importo delle voci senza TOL
    voci_senza: list[int] = field(default_factory=list)
    voci_senza_importo: list[int] = field(default_factory=list)
    sicurezza: Decimal = ZERO  # costi della sicurezza fuori dai pesi
    tolte: dict[int, Decimal] = field(default_factory=dict)  # TOL sotto il 4%, escluse
    avvisi: list[str] = field(default_factory=list)

    @property
    def somma_pesi(self) -> Decimal:
        return somma(self.pesi.values())

    @property
    def completa(self) -> bool:
        return not self.voci_senza and not self.voci_senza_importo and self.somma_pesi == CENTO and all(v >= 0 for v in self.importi.values())


Parte = tuple[DocumentoXpwe, VoceComputo, int]  # documento, voce, segno (-1: da togliere)


def scomponi(parti: Iterable[Parte], assegnate: C.Assegnate, *, semplifica: bool = False, sicurezza: bool = True) -> Scomposizione:
    """`sicurezza` False: i costi della sicurezza non contano nemmeno se hanno una TOL (pesi di un SAL)."""
    r = Scomposizione()
    importi: dict[int, Decimal] = {}
    for doc, v, segno in parti:
        imp = doc.importo(v)
        if imp is None:
            r.voci_senza_importo.append(v.numero)
            continue
        imp *= segno
        t = C.valore(doc, v, assegnate)
        if doc.di_sicurezza(v) and (t is None or not sicurezza):
            r.sicurezza += imp
            continue
        r.lavori += imp
        if t is None:
            r.senza += imp
            if imp:
                r.voci_senza.append(v.numero)
        else:
            importi[int(t)] = importi.get(int(t), ZERO) + imp
    importi = {k: v for k, v in importi.items() if v}
    r.totale = r.lavori
    r.importi = dict(sorted(importi.items(), key=lambda x: (-x[1], x[0])))
    r.pesi = pesi(r.importi, r.totale)
    if semplifica and r.totale > 0:
        r.tolte = {k: v for k, v in r.importi.items() if v * CENTO < SOGLIA_MINORI * r.totale}
        if r.tolte and len(r.tolte) < len(r.importi):
            r.totale -= somma(r.tolte.values())
            r.pesi = pesi({k: v for k, v in r.importi.items() if k not in r.tolte}, r.totale)
        else:
            r.tolte = {}
    r.avvisi = _avvisi(r)
    return r


def _elenco(n: list[int]) -> str:
    return ", ".join(map(str, n[:10])) + ("…" if len(n) > 10 else "")


def _avvisi(r: Scomposizione) -> list[str]:
    out = []
    if r.voci_senza:
        out.append(f"Voci senza TOL: {len(r.voci_senza)}, per {euro(r.senza)} euro (n. {_elenco(r.voci_senza)}). I pesi sommano {euro(r.somma_pesi)}% e non 100%")
    if r.voci_senza_importo:
        out.append(f"Voci senza quantità o senza prezzo, fuori dal conto: {len(r.voci_senza_importo)} (n. {_elenco(r.voci_senza_importo)})")
    if negative := [k for k, v in r.importi.items() if v < 0]:
        out.append(f"Importo negativo per {', '.join(f'TOL.{k}' for k in negative)}: controlla le voci in detrazione, un peso non può essere negativo")
    if r.sicurezza:
        out.append(f"Costi della sicurezza senza TOL: {euro(r.sicurezza)} euro. Si intendono divisi in proporzione ai pesi, che così non cambiano")
    if r.tolte:
        out.append(f"Escluse le TOL sotto il {euro(SOGLIA_MINORI, 0)}% ({', '.join(f'TOL.{k}' for k in r.tolte)}): si può solo con la tabella B, e i pesi delle altre sono riproporzionati")
    if 20 in r.importi and not any(k in r.importi for k in CON_RIFIUTI):
        out.append("C'è la TOL 20 ma nessuna delle TOL 4, 9, 10, 18 e 19: per le altre lavorazioni i rifiuti stanno nella TOL della lavorazione")
    if minime := [k for k, v in r.pesi.items() if not v and r.importi[k]]:
        out.append(f"Peso inferiore a 0,01% per {', '.join(f'TOL.{k}' for k in minime)}: nella revisione non compaiono")
    return out


# --------------------------------------------------------------------------- indici


def indici_revisione(progetto: Scomposizione, valori: Mapping[tuple[int, str], Decimal], base: str, periodo: list[str], sal: Scomposizione | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    """(indici pronti per revisione.calcola, indici mancanti «TOL.4 09/2026»). `sal`: anche i pesi del SAL (tabella C)."""
    tol = [k for k, v in progetto.pesi.items() if v] + [k for k, v in (sal.pesi if sal else {}).items() if v and not progetto.pesi.get(k)]
    out, mancano = [], []
    for k in tol:
        mancano += [f"TOL.{k} {m[5:]}/{m[:4]}" for m in dict.fromkeys((base, *periodo)) if (k, m) not in valori]
        x = {"nome": VALORI[str(k)], "peso": _t(progetto.pesi.get(k, ZERO)), "base": _t(valori.get((k, base))), "periodo": [_t(valori.get((k, m))) for m in periodo]}
        if sal is not None:
            x["peso_sal"] = _t(sal.pesi.get(k, ZERO))
        out.append(x)
    return out, mancano


def _t(v: Decimal | None) -> str | None:
    return None if v is None else format(v, "f")


def sintetico(pesi_: Mapping[int, Decimal], valori: Mapping[tuple[int, str], Decimal], base: str, mesi: Iterable[str]) -> dict[str, Decimal]:
    """Indice sintetico per mese, base 100 nel mese `base`: Σ peso × indice del mese / indice di base. Solo i mesi con tutti gli indici."""
    tol = [k for k, v in pesi_.items() if v]
    if not tol or any((k, base) not in valori for k in tol):
        return {}
    return {m: somma(pesi_[k] * valori[k, m] / valori[k, base] for k in tol).quantize(Decimal("0.001"), ROUND_HALF_UP)
            for m in mesi if m >= base and all((k, m) in valori for k in tol)}  # fmt: skip


# --------------------------------------------------------------------------- stampa


def documento(r: Scomposizione, elenco: list[C.Articolo], valori: Mapping[str, str | None], dati: list[tuple[str, Any]], intestazione: str | None = None) -> Documento:
    """Scomposizione da allegare al progetto. `valori`: {chiave dell'articolo: TOL confermata}."""
    righe = [["", k, TOL[k], v, r.pesi.get(k) if k not in r.tolte else None] for k, v in r.importi.items()]
    totali = [["", None, "Totale delle voci con TOL", somma(r.importi.values()), r.somma_pesi]]
    if r.senza:
        totali.append(["", None, "Voci senza TOL", r.senza, None])
    totali.append(["", None, "Totale dei lavori", r.lavori, None])
    if r.sicurezza:
        totali.append(["", None, "Costi della sicurezza", r.sicurezza, None])
    ordine = {str(k): n for n, k in enumerate(r.importi)}
    dettaglio = [[a.codice, int(valori[a.chiave]) if valori.get(a.chiave) else None, a.descrizione, a.importo]
                 for a in sorted(elenco, key=lambda a: (ordine.get(valori.get(a.chiave) or "", 99), a.voci[0]))]  # fmt: skip
    return Documento("Scomposizione dei lavori per TOL", dati, [
        Tabella([("", "testo"), ("TOL", "intero"), ("Tipologia omogenea di lavorazioni", "testo"), ("Importo", "importo"), ("Peso %", "percento")], righe, "Importo e peso per TOL", totali,
                [16, 8, 70, 16, 10]),
        Tabella([("Codice", "testo"), ("TOL", "intero"), ("Lavorazione", "testo"), ("Importo", "importo")], dettaglio, "Voci del computo", [], [16, 8, 70, 16, 10]),
    ], [*r.avvisi, f"Riferimento: {FONTE}. Pesi arrotondati a due decimali.",
        "Prospetto preparato con AURA: lo verifica e lo firma il progettista."],
        ["Il progettista"], intestazione, foglio="TOL", bozza=not r.completa)  # fmt: skip
