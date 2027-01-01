"""Categorie SOA di un computo per i documenti di gara: importi, prevalente e scorporabili, classifica, manodopera, sicurezza.

Regole (verificate il 31/12/2026 su testi coordinati non ufficiali e su un commento di categoria, non sulla Gazzetta):
- D.Lgs. 36/2023, art. 100, comma 4: da 150.000 euro serve l'attestazione SOA; categorie nella tabella A dell'allegato II.12;
- allegato II.12, art. 2: classifiche e loro importi; la qualificazione vale fino alla classifica aumentata di un quinto;
- allegato II.12, art. 30: il concorrente singolo ha i requisiti della prevalente per tutto l'importo, oppure quelli della prevalente e
  delle scorporabili per i loro importi; ciò che manca nelle scorporabili si copre con la prevalente;
- scorporabile: importo sopra il 10% del totale dei lavori (allegato I.7, art. 40, comma 2, lettera f, numero 9) o da 150.000 euro: le due
  soglie sono alternative (delibera ANAC 278 del 7/7/2026). Tutte le scorporabili sono a qualificazione obbligatoria, perché il D.Lgs.
  209/2024 ha abrogato l'art. 12 del D.L. 47/2014. Sotto 150.000 euro bastano i requisiti semplificati (allegato II.12, art. 28);
- prevalente = categoria di importo più alto.
Soglie e classifiche sono costanti qui sotto, con la data. L'ultima parola è del progettista e del RUP.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from common.contabilita import classificazione as C
from common.contabilita.classificazione import Regola
from common.contabilita.documenti import Documento, Tabella
from common.contabilita.numeri import ZERO, cent, euro, somma
from common.contabilita.sal import _ripartisci
from common.contabilita.tol_computo import _DEMOLIZIONI, _ISOLAMENTO_TUBI, _elenco
from common.contabilita.xpwe import DocumentoXpwe
from common.contratti.soa import CATEGORIE_SOA

CENTO = Decimal(100)
VERIFICATO_IL = "31/12/2026"
SOGLIA_SOA = Decimal(150000)  # art. 100, comma 4
SOGLIA_PERCENTO = Decimal(10)  # allegato I.7, art. 40 (era 15 prima del D.Lgs. 209/2024)
QUINTO = Decimal("1.2")  # allegato II.12, art. 2, comma 2
CLASSIFICHE = (("I", Decimal(258000)), ("II", Decimal(516000)), ("III", Decimal(1033000)), ("III-bis", Decimal(1500000)), ("IV", Decimal(2582000)),
               ("IV-bis", Decimal(3500000)), ("V", Decimal(5165000)), ("VI", Decimal(10329000)), ("VII", Decimal(15494000)))  # fmt: skip
ILLIMITATA = "VIII"
FONTE = ("D.Lgs. 36/2023, art. 100, comma 4; allegato II.12, artt. 2, 28 e 30; allegato I.7, art. 40; delibera ANAC 278/2026 "
         f"(al {VERIFICATO_IL}, da testi coordinati non ufficiali e, per l'art. 28, l'allegato I.7 e la delibera, da un commento)")  # fmt: skip
PREVALENTE, SCORPORABILE, ASSORBITA = "prevalente", "scorporabile", "assorbita"
RUOLI = {PREVALENTE: "Prevalente", SCORPORABILE: "Scorporabile", ASSORBITA: "Sotto le soglie"}
VALORI = {k: f"{k} {t}" for k, t in CATEGORIE_SOA.items()}

REGOLE = (
    Regola("OS23", _DEMOLIZIONI, 40, "Per piccole demolizioni dentro un'altra lavorazione vale la categoria di quella"),
    Regola("OS28", _ISOLAMENTO_TUBI, 100),
    Regola("OS8", r"impermeabilizzazion\w*|guain\w*|membran\w* (?:bitum|imperm|elastom)\w*", 60),
    Regola("OS7", r"massett\w*|sottofond\w* (?:per|di) paviment\w*", 60),
    Regola("OS25", r"archeologic\w*"),
    Regola("OS2-A", r"restauro (?:di |del |della |degli |delle )?(?:superfici|affresch|dipint|stucch)\w*"),
    Regola("OS29", r"armamento ferroviari\w*|binari\w* ferroviar\w*"),
    Regola("OS4", r"ascensor\w*|montacarich\w*|montalettigh\w*|elevator\w*|scal\w* mobil\w*|servoscal\w*"),
    Regola("OS22", r"impiant\w* (?:di )?(?:depurazion|potabilizzazion)\w*|depurator\w*"),
    Regola("OS12-A", r"barrier\w* (?:stradal|di sicurezza stradal)\w*|guard ?rail"),
    Regola("OS9", r"semafor\w*|segnaletica luminosa"),
    Regola("OS10", r"segnaletica (?:stradale|orizzontale|verticale)"),
    Regola("OS20-B", r"sondagg\w*|geognostic\w*|prov\w* penetrometric\w*"),
    Regola("OS21", r"micropal\w*|pal[oi] (?:trivellat|battut|infiss|di fondazion)\w*|jet grouting|palancol\w*|tirant\w* di ancoraggio|consolidament\w* (?:di |del |dei )?(?:terren|fondazion)\w*"),
    Regola("OG10", r"media tensione|alta tensione|cabin\w* di trasformazione|illuminazione (?:pubblica|stradale)"),
    Regola("OG6", r"acquedott\w*|fognatur\w*|fognari\w*|gasdott\w*|irrigazion\w*|condott\w* interrat\w*|caditoi\w*|pozzett\w*"),
    Regola("OG3", r"conglomerat\w* bituminos\w*|asfalt\w*|tappet\w* (?:di|d) usura|binder|pavimentazion\w* stradal\w*"),
    Regola("OS32", r"struttur\w* (?:in|di) legno|trav\w* (?:in|di) legno|lamellar\w*|sola\w* (?:in|di) legno|x ?lam"),
    Regola("OS13", r"prefabbricat\w* (?:in )?(?:cemento|calcestruzzo|c a)"),
    Regola("OS18-B", r"facciat\w* continu\w*|facciat\w* ventilat\w*"),
    Regola("OS18-A", r"carpenteri\w* metallic\w*|struttur\w* (?:in|di) (?:acciaio|ferro)|profilat\w* (?:in|di) acciaio|acciaio (?:per carpenteria|s ?275|s ?355)"),
    Regola("OS19", r"telecomunicazion\w*|fibra ottica"),
    Regola("OS5", r"antintrusion\w*|posta pneumatica"),
    Regola("OS30", r"impiant\w* (?:elettric|di illuminazion|di terra|di rivelazion|citofon|videocitofon|telefonic|tv)\w*|cav[oi] (?:unipolar|multipolar|elettric|fg ?\d)\w*|quadr\w* elettric\w*|interruttor\w*|"
                  r"pres\w* (?:di corrente|elettric\w*|bipass\w*|schuko)|punt\w* (?:luce|presa|comando)|apparecch\w* (?:di illuminazion|illuminant)\w*|plafonier\w*|lampad\w*|canalin\w*|portacav\w*|"
                  r"rivelator\w*|gruppo (?:di continuita|elettrogeno)|dispersor\w*|cablaggi\w*|opere elettriche"),
    Regola("OS28", r"impiant\w* (?:termic|di climatizzazion|di condizionament|di riscaldament|di ventilazion)\w*|caldai\w*|radiator\w*|ventilconvettor\w*|pomp\w* di calore|grupp\w* frigorifer\w*|"
                  r"refrigerator\w*|trattamento (?:dell )?aria|canal\w* (?:per |dell |di )?aria|aeraulic\w*|circolator\w*"),
    Regola("OS3", r"impiant\w* (?:idric|idraulic|idro|sanitar|gas|antincendi|sprinkler)\w*|idrosanitar\w*|idrico sanitar\w*|lavab[oi]\b|vas\w* (?:igienic|wc|sospes)\w*|bidet|piatt\w* doccia|rubinett\w*|"
                 r"miscelator\w*|scald(?:acqua|abagn)\w*|idrant\w*|gas medical\w*|tub(?:azion)?\w* (?:in|di) (?:rame|multistrato|acciaio|polipropilene)"),
    Regola("OS24", r"opere a verde|prat[oi]\b|semina|alber\w*|piantumazion\w*|arredo urbano"),
    Regola("OS1", r"scav\w*|sbancament\w*|rinterr\w*|rilevat\w*|moviment\w* (?:di )?terra"),
    Regola("OS23", _DEMOLIZIONI),
    Regola("OS6", r"serrament\w*|infiss\w*|port[ae]\b|finestr\w*|vetr\w*|falegnameri\w*|parapett\w*|paviment\w* (?:in|di) (?:linoleum|pvc|gomma)"),
    Regola("OS7", r"intonac\w*|tinteggiatur\w*|pittur\w*|vernici\w*|paviment\w*|rivestiment\w*|controsoffitt\w*|cartongess\w*|isolament\w*|isolant\w*|cappott\w*|battiscop\w*|zoccolin\w*|tramezz\w*"),
    Regola("OG1", r"muratur\w*|calcestruzz\w*|casseform\w*|casser\w*|cemento armato|rete elettrosaldat\w*|acciaio (?:in barre|b ?450\w*)|sola\w* (?:in|di) latero|sola(?:io|i)\b|copertur\w*|tegol\w*|"
                 r"lattoneri\w*|grond\w*|pluvial\w*|ponteggi\w*|sogli[ae]\b|opere (?:edil|murari)\w*"),
)  # fmt: skip


def classifica(importo: Decimal, con_quinto: bool = False) -> str:
    """La più bassa che copre l'importo; `con_quinto`: contando l'aumento di un quinto (allegato II.12, art. 2, comma 2)."""
    return next((n for n, limite in CLASSIFICHE if importo <= (limite * QUINTO if con_quinto else limite)), ILLIMITATA)


@dataclass
class Riga:
    codice: str
    lavori: Decimal = ZERO
    sicurezza: Decimal = ZERO  # costi della sicurezza: voci della categoria e parte ripartita
    manodopera: Decimal = ZERO
    con_incidenza: Decimal = ZERO  # importo delle voci di cui si conosce la manodopera
    sicurezza_prezzi: Decimal | None = None  # sicurezza già compresa nei prezzi, dalle incidenze
    voci: int = 0
    ruolo: str = ASSORBITA
    percentuale: Decimal | None = None

    @property
    def totale(self) -> Decimal:
        return self.lavori + self.sicurezza

    @property
    def manodopera_percentuale(self) -> Decimal | None:
        return cent(self.manodopera * CENTO / self.con_incidenza) if self.con_incidenza else None

    @property
    def soa(self) -> bool:
        return self.totale >= SOGLIA_SOA


@dataclass
class Prospetto:
    righe: list[Riga] = field(default_factory=list)  # la prevalente, poi per importo
    totale: Decimal = ZERO  # lavori e sicurezza, comprese le voci senza categoria
    lavori: Decimal = ZERO
    sicurezza: Decimal = ZERO
    sicurezza_da_ripartire: Decimal = ZERO  # non attribuita alle categorie
    manodopera: Decimal | None = None
    con_incidenza: Decimal = ZERO
    senza: Decimal = ZERO
    voci_senza: list[int] = field(default_factory=list)
    voci_senza_importo: list[int] = field(default_factory=list)
    voci_senza_incidenza: list[int] = field(default_factory=list)
    importo_senza_incidenza: Decimal = ZERO
    ripartita: bool = True
    avvisi: list[str] = field(default_factory=list)

    @property
    def completo(self) -> bool:
        return bool(self.righe) and not self.voci_senza and not self.voci_senza_importo

    @property
    def manodopera_percentuale(self) -> Decimal | None:
        return cent(self.manodopera * CENTO / self.con_incidenza) if self.con_incidenza and self.manodopera is not None else None

    @property
    def prevalente(self) -> Decimal:
        """Importo della prevalente nel bando: con le categorie sotto le soglie, che non si scorporano."""
        return somma(r.totale for r in self.righe if r.ruolo != SCORPORABILE)


def calcola(doc: DocumentoXpwe, assegnate: C.Assegnate, *, ripartisci: bool = True) -> Prospetto:
    """`ripartisci`: i costi della sicurezza senza categoria si dividono fra le categorie in proporzione ai lavori; altrimenti restano a parte.
    La manodopera è importo × incidenza, arrotondata per articolo e categoria; chi non ha incidenza è fuori dai totali e si elenca."""
    p, righe = Prospetto(ripartita=ripartisci), {}
    mano: dict[tuple[str | None, int], list[Any]] = {}  # (categoria, articolo) -> [importo, manodopera %, sicurezza %]
    for v in doc.voci:
        imp = doc.importo(v)
        if imp is None:
            p.voci_senza_importo.append(v.numero)
            continue
        e, sicura, cat = doc.voce_elenco(v.voce_id), doc.di_sicurezza(v), C.valore(doc, v, assegnate)
        if sicura:
            p.sicurezza += imp
        else:
            p.lavori += imp
        if e.manodopera is None:
            p.voci_senza_incidenza.append(v.numero)
            p.importo_senza_incidenza += imp
        x = mano.setdefault((cat, e.id), [ZERO, e.manodopera, None if sicura else e.sicurezza])
        x[0] += imp
        if cat is None:
            if sicura:
                p.sicurezza_da_ripartire += imp
            else:
                p.senza += imp
                p.voci_senza.append(v.numero)
            continue
        r = righe.setdefault(cat, Riga(cat))
        r.voci += 1
        if sicura:
            r.sicurezza += imp
        else:
            r.lavori += imp
    for (cat, _), (imp, m, s) in mano.items():
        if m is not None:
            p.manodopera = (p.manodopera or ZERO) + cent(imp * m / CENTO)
            p.con_incidenza += imp
            if cat is not None:
                righe[cat].manodopera += cent(imp * m / CENTO)
                righe[cat].con_incidenza += imp
        if s is not None and cat is not None:
            righe[cat].sicurezza_prezzi = (righe[cat].sicurezza_prezzi or ZERO) + cent(imp * s / CENTO)
    # la parte di sicurezza delle voci ancora senza categoria resta da ripartire: si divide sul totale dei lavori
    if ripartisci and p.sicurezza_da_ripartire and any(r.lavori > 0 for r in righe.values()):
        quote = _ripartisci(p.sicurezza_da_ripartire, {**{k: r.lavori for k, r in righe.items() if r.lavori > 0}, **({None: p.senza} if p.senza > 0 else {})})
        for k, q in quote.items():
            if k is not None:
                righe[k].sicurezza += q
        p.sicurezza_da_ripartire = quote.get(None, ZERO)
    p.totale = p.lavori + p.sicurezza
    p.righe = sorted(righe.values(), key=lambda r: (-r.totale, r.codice))
    # base delle percentuali: se la sicurezza resta a parte si confrontano i soli importi divisi per categoria
    base = p.totale if ripartisci else p.totale - p.sicurezza_da_ripartire
    for n, r in enumerate(p.righe):
        r.percentuale = (r.totale * CENTO / base).quantize(Decimal("0.01"), ROUND_HALF_UP) if base > 0 else None
        if n == 0:
            r.ruolo = PREVALENTE
        elif r.soa or r.totale * CENTO > SOGLIA_PERCENTO * base:
            r.ruolo = SCORPORABILE
    p.avvisi = _avvisi(p)
    return p


def _avvisi(p: Prospetto) -> list[str]:
    out = []
    if p.voci_senza:
        out.append(f"Voci senza categoria: {len(p.voci_senza)}, per {euro(p.senza)} euro (n. {_elenco(p.voci_senza)}). Il prospetto è provvisorio")
    if p.voci_senza_importo:
        out.append(f"Voci senza quantità o senza prezzo, fuori dal conto: {len(p.voci_senza_importo)} (n. {_elenco(p.voci_senza_importo)})")
    if p.voci_senza_incidenza:
        out.append(f"Voci senza l'incidenza della manodopera: {len(p.voci_senza_incidenza)}, per {euro(p.importo_senza_incidenza)} euro (n. {_elenco(p.voci_senza_incidenza)}). "
                   "Il costo della manodopera è calcolato senza di loro")  # fmt: skip
    if p.sicurezza_da_ripartire and not p.ripartita:
        out.append(f"Costi della sicurezza a parte: {euro(p.sicurezza_da_ripartire)} euro, fuori dagli importi e dalle percentuali delle categorie")
    if not p.sicurezza:
        out.append("Nessuna voce segnata come costo della sicurezza: se il progetto ne ha, segnala nel computo")
    if len(p.righe) > 1 and p.righe[0].totale == p.righe[1].totale:
        out.append(f"{p.righe[0].codice} e {p.righe[1].codice} hanno lo stesso importo: la prevalente la sceglie il progettista")
    if any(r.totale < 0 for r in p.righe):
        out.append("C'è una categoria con importo negativo: controlla le voci in detrazione")
    if {"OS3", "OS28", "OS30"} <= {r.codice for r in p.righe}:
        out.append("Ci sono OS3, OS28 e OS30 insieme: valuta se si tratta di impianti tecnologici da appaltare come OG11")
    if p.righe and p.totale < SOGLIA_SOA:
        out.append(f"Importo totale sotto {euro(SOGLIA_SOA, 0)} euro: non serve l'attestazione SOA, bastano i requisiti dell'art. 28 dell'allegato II.12")
    return out


def qualificazione(r: Riga) -> str:
    if r.ruolo == ASSORBITA:
        return "Compresa nella prevalente"
    if not r.soa:
        return "Requisiti semplificati (all. II.12, art. 28)"
    c, q = classifica(r.totale), classifica(r.totale, True)
    return f"SOA {r.codice} classifica {c}" + (f" ({q} con l'aumento di un quinto)" if q != c else "")


def documento(p: Prospetto, elenco: list[C.Articolo], valori: Mapping[str, str | None], dati: list[tuple[str, Any]], intestazione: str | None = None) -> Documento:
    righe = [[r.codice, CATEGORIE_SOA[r.codice], RUOLI[r.ruolo], r.lavori, r.sicurezza, r.totale, r.percentuale, r.manodopera if r.con_incidenza else None, r.manodopera_percentuale, qualificazione(r)] for r in p.righe]
    totali = []
    if p.senza:
        totali.append(["", "Voci senza categoria", "", p.senza, None, None, None, None, None, ""])
    if p.sicurezza_da_ripartire:
        totali.append(["", "Costi della sicurezza a parte", "", None, p.sicurezza_da_ripartire, None, None, None, None, ""])
    totali.append(["", "Totale", "", p.lavori, p.sicurezza, p.totale, None, p.manodopera, p.manodopera_percentuale,
                   f"Prevalente per tutto l'importo: classifica {classifica(p.totale)}" if p.righe and p.totale >= SOGLIA_SOA else ""])  # fmt: skip
    dettaglio = [[valori.get(a.chiave) or "–", a.descrizione, a.codice, a.importo] for a in elenco]
    colonne = [("Categoria", "testo"), ("Descrizione", "testo"), ("Ruolo", "testo"), ("Lavori", "importo"), ("Sicurezza", "importo"), ("Totale", "importo"), ("%", "percento"),
               ("Manodopera", "importo"), ("Manod. %", "percento"), ("Qualificazione", "testo")]  # fmt: skip
    larghezze = [11, 48, 17, 15, 13, 15, 9, 14, 9, 34]
    note = [*p.avvisi, "La percentuale della manodopera è riferita alle sole voci che ne indicano l'incidenza."]
    if any(r.ruolo == ASSORBITA for r in p.righe):
        note.append(f"Con le categorie sotto le soglie la prevalente {p.righe[0].codice} vale {euro(p.prevalente)} euro (classifica {classifica(p.prevalente)}).")
    if p.ripartita and p.sicurezza:
        note.append("I costi della sicurezza senza una categoria propria sono divisi fra le categorie in proporzione ai lavori.")
    if somma(r.sicurezza_prezzi for r in p.righe):
        note.append(f"Sicurezza già compresa nei prezzi, dalle incidenze delle voci: {euro(somma(r.sicurezza_prezzi for r in p.righe))} euro (non è nella colonna Sicurezza).")
    note += [f"Riferimenti: {FONTE}.", "Prospetto preparato con AURA: categorie e ruoli li confermano il progettista e il RUP."]
    return Documento("Categorie dei lavori, manodopera e sicurezza", dati, [
        Tabella(colonne, righe, "Categorie", totali, larghezze),
        Tabella([("Categoria", "testo"), ("Lavorazione", "testo"), ("Codice", "testo"), ("Importo", "importo")], dettaglio, "Voci del computo", [], larghezze),
    ], note, ["Il progettista", "Il RUP"], intestazione, orizzontale=True, foglio="Categorie", bozza=not p.completo)  # fmt: skip
