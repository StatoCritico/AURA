"""«Visura attuale sintetica per soggetto» dell'Agenzia delle Entrate (catasto) in PDF: lettura e unione.

Il PDF che il servizio «immobili propri» produce per un soggetto (una visura per denominazione × provincia, anche
più visure in fila nello stesso file) ha per ogni comune e catasto un gruppo «N. Immobili siti nel Comune di X
(Codice A565) Catasto dei Fabbricati/Terreni» con una tabella (una riga per unità, celle su più linee), le annotazioni
(«Immobile 1: Annotazione: …»), il totale del gruppo, l'intestazione (titolari, codici fiscali, diritti e oneri reali) e
«DATI DERIVANTI DA»; in fondo «Totale Generale» e «Unità immobiliari n.». Le tabelle continuano sulla pagina dopo.

Come si legge: ogni cella della tabella è un blocco di testo a sé (BT…ET) del PDF, scritto subito dopo la cella «N.»
della sua riga. Si leggono quindi i blocchi con la loro posizione (pypdf, le stesse strutture interne della modalità
«layout» usata da lettore_visure/testo.py): la colonna di un blocco viene dalla posizione dei titoli della tabella, la
riga dall'ordine dei blocchi, le linee di una cella dalla loro altezza. Indirizzo e «dati derivanti da» stanno nella
stessa cella, separati da una linea vuota. Le intestazioni di pagina («Visura n.», «Data») stanno in un oggetto a parte:
si leggono dal testo semplice della pagina quando non compaiono fra i blocchi.

Controlli: unità lette contro «Unità immobiliari n.», somme di vani, m², m³, rendite, superfici e redditi contro i totali
dei gruppi e il «Totale Generale»; le differenze diventano avvisi (`VisuraSoggetto.avvisi`), mai eccezioni.

Dati personali: dei titolari si tengono solo diritto e quota; denominazione e codice fiscale solo per i soggetti con
codice fiscale numerico di 11 cifre (enti e società); delle persone fisiche nulla (né nome né codice fiscale).

Le unità usano i nomi dei campi del lettore delle visure (lettore_visure.lettore.CAMPI_UNITA), così
allinea.normalizza le accetta; `in_elenco` le dà nel formato degli elementi dell'elenco dell'ente (elenco_ente).
Nessun accesso alla rete.
"""

from __future__ import annotations

import io
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from common.patrimonio.lettore_visure import piani as P
from common.patrimonio.lettore_visure.lettore import intero_o_float, norma_categoria, numero
from common.patrimonio.lettore_visure.testo import MAX_PAGINE

log = logging.getLogger("aura.patrimonio")
logging.getLogger("pypdf").setLevel(logging.ERROR)

# ------------------------------------------------------------------ espressioni
RE_GRUPPO = re.compile(r"^(\d+)\.\s*Immobili siti nel Comune di\s+(.+?)\s*\(Codice\s*([A-Z0-9]+)\)\s*"
                       r"(?:Sezione\s+(.+?)\s+)?Catasto dei\s+(Fabbricati|Terreni)", re.I)  # fmt: skip
RE_VISURA = re.compile(r"Visura\s+n\.?\s*:?\s*([A-Z]{0,3}\d+/\d{4})", re.I)
RE_DATA = re.compile(r"Data\s*:?\s*(\d{2}/\d{2}/\d{4})(?:\s*-?\s*Ora\s*:?\s*([\d.:]+))?", re.I)
RE_SITUAZIONE = re.compile(r"Situazione degli atti informatizzati (?:al|dal)\s+(\d{2}/\d{2}/\d{4})", re.I)
RE_DIREZIONE = re.compile(r"Direzione Provinciale di\s+(.+?)\s*$", re.I | re.M)
RE_UFFICIO = re.compile(r"(Ufficio Provinciale\s*-\s*Territorio)", re.I)
RE_TIPO = re.compile(r"(Visura\s+(?:attuale|storica)[\w ]*?per soggetto)", re.I)
RE_RICHIESTA = re.compile(r"Dati della richiesta\s+(.*?)\s*$", re.I)
RE_PROVINCIA = re.compile(r"provincia di\s+(.+?)\s*$", re.I)
RE_SOGGETTO = re.compile(r"Soggetto individuato\s+(.+?)\s*\(\s*CF\s*:?\s*([A-Z0-9]{11,16})\s*\)", re.I)
RE_IMMOBILE = re.compile(r"^Immobile\s+(\d+)\s*:\s*(.*)$", re.I)
RE_ETICHETTA = re.compile(r"^([A-Z][A-Za-zàèéìòù' ]{2,30}):\s*(.*)$")
RE_TOTALE_GEN = re.compile(r"^Totale\s+Generale\s*:?\s*(.*)$", re.I)
RE_TOTALE = re.compile(r"^Totale\s*:\s*(.*)$", re.I)
RE_UNITA = re.compile(r"^Unit[àa]\s+immobiliari\s+n\.?\s*(\d+)", re.I)
RE_INTESTAZIONE = re.compile(r"^Intestazione degli immobili indicati al n\.?\s*(\d+)", re.I)
RE_DERIVANTI = re.compile(r"^DATI DERIVANTI DA\s*(.*)$")
RE_PAGINA = re.compile(r"^pag\s*:\s*(\d+)", re.I)
RE_PIE = re.compile(r"^(\*|\(cfr\.|Visura telematica|Rilasciata da|Tributi speciali|Ultima pagina|Fine)", re.I)
RE_CONSISTENZA = re.compile(r"([\d.,]+)\s*(vani|m²|m2|mq|m³|m3|mc)\b", re.I)
RE_SUP_TOTALE = re.compile(r"Totale\s*:\s*([\d.,]+)\s*m", re.I)
RE_SUP_ESCLUSE = re.compile(r"escluse\s+aree\s+scoperte\**\s*:?\s*([\d.,]+)\s*m", re.I)
RE_EURO = re.compile(r"Euro\s*([\d.,]+)", re.I)
RE_PIANO = re.compile(r"^(.*?)\s*\bPiano\b\s*(.*)$", re.I)
RE_CF_ENTE = re.compile(r"^\d{11}$")
RE_CF = re.compile(r"\b([A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]|\d{11})\*?")
RE_DIRITTO = re.compile(r"^\(\s*\w{1,4}\s*\)\s*(.*)$")
RE_QUOTA = re.compile(r"\b(\d+\s*/\s*\d+)\b")

# campi di ogni unità (nell'ordine; gli stessi nomi del lettore delle visure dove ci sono), più i campi propri della
# visura per soggetto: gruppo, n, pagina, annotazioni, titolarità e intestatari (aggiunti alla fine della lettura)
CAMPI = (
    "catasto", "comune", "codice_comune", "codice_catastale", "sezione", "sezione_nome", "foglio", "particella",
    "subalterno", "zona_censuaria", "microzona", "categoria", "classe", "consistenza", "unita_consistenza",
    "superficie_catastale", "superficie_escluse_aree_scoperte", "rendita_euro", "indirizzo", "piano", "piani",
    "piani_fuori_terra", "piani_interrati", "piano_piu_alto", "qualita", "porzione", "superficie_m2", "deduzioni",
    "reddito_dominicale_euro", "reddito_agrario_euro", "dati_derivanti_da", "dati_ulteriori",
)  # fmt: skip

# titoli delle colonne delle tabelle (testo senza spazi, minuscolo) → campo
TITOLI = {
    "n.": "n", "sezurbana": "sezione", "foglio": "foglio", "numero": "particella", "particella": "particella",
    "sub": "subalterno", "zonacens.": "zona_censuaria", "microzona": "microzona", "categoria": "categoria",
    "classe": "classe", "consistenza": "consistenza", "superficiecatastale": "superficie", "rendita": "rendita",
    "indirizzo": "altre", "datiderivantida": "altre", "indirizzodatiderivantida": "altre", "datiulteriori": "ulteriori",
    "porz": "porzione", "reddito": "reddito", "qualitàclasse": "qualita_classe", "qualità": "qualita_classe", "superficie(m²)": "superficie_t",
    "superficie(m2)": "superficie_t", "deduz.": "deduzioni", "dominicale": "dominicale", "agrario": "agrario",
    "haareca": "_ha_are_ca", "datianagrafici": "anagrafici", "codicefiscale": "cf", "dirittieonerireali": "diritti",
}  # fmt: skip
TITOLI_SOPRA = {"datiidentificativi", "datidiclassamento", "altreinformazioni"}  # titoli di gruppo
# pezzi di titoli scritti su due blocchi («Sez» + «Urbana», «Zona» + «Cens.»…): si uniscono per posizione
TITOLI_PEZZI = {"sez", "urbana", "zona", "cens.", "micro", "superficie", "catastale", "dati", "derivanti", "da"}


# ------------------------------------------------------------------ strutture
@dataclass
class Blocco:
    """Un oggetto di testo del PDF (BT…ET): una cella della tabella o un pezzo di testo libero."""

    x0: float
    x1: float
    dimensione: float
    righe: list[tuple[float, float, str]]  # (y, x0, testo), dall'alto in basso

    @property
    def testo(self) -> str:
        return " ".join(t for _, _, t in self.righe).strip()


@dataclass
class VisuraSoggetto:
    numero: str | None = None
    data: str | None = None  # data della visura (gg/mm/aaaa)
    ora: str | None = None
    situazione_al: str | None = None
    tipo: str | None = None  # «Visura attuale sintetica per soggetto»
    direzione: str | None = None  # Direzione Provinciale di …
    ufficio: str | None = None
    richiesta: str | None = None  # «Terreni e Fabbricati siti in tutta la provincia di …»
    provincia: str | None = None
    soggetto: str | None = None  # denominazione del soggetto individuato
    codice_fiscale: str | None = None
    pagine: list[int] = field(default_factory=list)  # pagine del file (da 1)
    gruppi: int = 0
    totali: dict[str, Any] = field(default_factory=dict)  # dichiarati: unita, vani, m2, m3, rendita, superficie_m2…
    unita: list[dict[str, Any]] = field(default_factory=list)
    avvisi: list[str] = field(default_factory=list)

    @property
    def fabbricati(self) -> int:
        return sum(1 for u in self.unita if u["catasto"] == "F")

    @property
    def terreni(self) -> int:
        return sum(1 for u in self.unita if u["catasto"] == "T")

    def riepilogo(self) -> dict[str, Any]:
        return {"numero": self.numero, "data": self.data, "provincia": self.provincia, "soggetto": self.soggetto,
                "pagine": f"{self.pagine[0]}-{self.pagine[-1]}" if self.pagine else "", "unita_lette": len(self.unita),
                "unita_dichiarate": self.totali.get("unita"), "fabbricati": self.fabbricati, "terreni": self.terreni,
                "avvisi": len(self.avvisi)}  # fmt: skip

    def vista(self) -> dict[str, Any]:
        return asdict(self)


# ------------------------------------------------------------------ estrazione dal PDF
def _apri(sorgente: str | Path | bytes):
    from pypdf import PdfReader

    r = PdfReader(io.BytesIO(sorgente) if isinstance(sorgente, (bytes, bytearray)) else str(sorgente))
    if r.is_encrypted:
        try:
            r.decrypt("")
        except Exception as e:
            raise ValueError("PDF cifrato con password") from e
    return r


def _blocchi_pagina(pagina) -> list[Blocco]:
    """I blocchi di testo della pagina nell'ordine del PDF, con posizione e linee. Usa le funzioni della modalità
    «layout» di pypdf (pypdf._text_extraction._layout_mode), che danno per ogni operatore di testo posizione e testo."""
    from pypdf._text_extraction._layout_mode import _fixed_width_page as F
    from pypdf.generic import ContentStream

    fonts = pagina._layout_mode_fonts()
    contenuto = pagina.get("/Contents")
    if contenuto is None:
        return []
    ops = iter(ContentStream(contenuto.get_object(), pagina.pdf, "bytes").operations)
    stato = F.TextStateManager()
    blocchi: list[Blocco] = []
    for operandi, op in ops:
        if op in (b"BT", b"q"):
            _, tjs = F.recurse_to_target_op(ops, stato, b"ET" if op == b"BT" else b"Q", fonts, True)
            tjs = [t for t in tjs if not t.rotated and t.font.interpretable and t.text]
            if not tjs:
                continue
            # un q…Q può contenere più BT: si separano dove la posizione «salta» indietro di molto
            gruppi: list[list] = [[]]
            for t in tjs:
                prec = gruppi[-1][-1] if gruppi[-1] else None
                if prec is not None and op == b"q" and (t.ty > prec.ty + 1 or (abs(t.ty - prec.ty) <= 1 and t.tx < prec.tx - 1)):
                    gruppi.append([])
                gruppi[-1].append(t)
            for g in gruppi:
                if g:
                    blocchi.append(_blocco(g))
        elif op == b"Tf":
            stato.set_font(F.resolve_font(fonts, operandi[0]), operandi[1])
        else:
            stato.set_state_param(op, operandi)
    return blocchi


def _blocco(tjs) -> Blocco:
    righe: list[list] = []
    for t in tjs:
        for r in righe:
            if abs(r[0] - t.ty) <= 1.0:
                r[1].append(t)
                break
        else:
            righe.append([t.ty, [t]])
    uscita = []
    for y, pezzi in sorted(righe, key=lambda r: -r[0]):
        testo, fine = "", None
        for t in pezzi:
            if fine is not None and t.tx - fine > 1.5 and not testo.endswith(" ") and not t.text.startswith(" "):
                testo += " "
            testo += t.text
            fine = t.displaced_tx
        testo = re.sub(r"\s+", " ", testo.replace("\u00a0", " ")).strip()
        if testo:
            uscita.append((y, min(t.tx for t in pezzi), testo))
    return Blocco(min(t.tx for t in tjs), max(t.displaced_tx for t in tjs), max(float(t.font_size) for t in tjs), uscita)


def estrai(sorgente: str | Path | bytes, max_pagine: int = MAX_PAGINE) -> tuple[list[list[Blocco]], list[str]]:
    """(blocchi di ogni pagina, testo semplice di ogni pagina, solo dove servono le intestazioni)."""
    r = _apri(sorgente)
    pagine, testi = [], []
    for i, p in enumerate(r.pages):
        if i >= max_pagine:
            break
        try:
            b = _blocchi_pagina(p)
        except Exception as e:  # noqa: BLE001 - pagina illeggibile: si va avanti
            log.warning("visura per soggetto: pagina %d non leggibile (%s)", i + 1, e)
            b = []
        pagine.append(b)
        testo_blocchi = "\n".join(x.testo for x in b)
        if RE_VISURA.search(testo_blocchi):
            testi.append("")
        else:
            try:
                testi.append(p.extract_text() or "")
            except Exception:  # noqa: BLE001
                testi.append("")
    return pagine, testi


# ------------------------------------------------------------------ dalla pagina alle «righe» di lettura
@dataclass
class Colonna:
    campo: str
    x0: float
    x1: float
    sotto: list[tuple[str, float]] = field(default_factory=list)  # sottocolonne (ha, are, ca) con il centro


@dataclass
class Evento:
    tipo: str  # testo | riga
    pagina: int
    testo: str = ""
    tabella: str = ""  # immobili | intestazione
    celle: dict[str, list[Blocco]] = field(default_factory=dict)


def _chiave_titolo(b: Blocco) -> str:
    return re.sub(r"\s+", "", b.testo).lower()


def _unisci_pezzi(titoli: list[Blocco]) -> list[Blocco]:
    """I titoli spezzati in più blocchi (uno per linea) si uniscono ai blocchi che si sovrappongono in orizzontale."""
    interi = [b for b in titoli if _chiave_titolo(b) in TITOLI or _chiave_titolo(b) in TITOLI_SOPRA]
    pezzi = [b for b in titoli if b not in interi]
    gruppi: list[list[Blocco]] = []
    for b in pezzi:
        for g in gruppi:
            if any(b.x0 < a.x1 and a.x0 < b.x1 for a in g):
                g.append(b)
                break
        else:
            gruppi.append([b])
    for g in gruppi:
        righe = sorted((r for b in g for r in b.righe), key=lambda r: (-r[0], r[1]))
        interi.append(Blocco(min(b.x0 for b in g), max(b.x1 for b in g), max(b.dimensione for b in g), righe))
    return interi


def _colonne(titoli: list[Blocco]) -> list[Colonna]:
    col: dict[str, Colonna] = {}
    sotto = None
    for b in _unisci_pezzi(titoli):
        k = _chiave_titolo(b)
        campo = TITOLI.get(k)
        if campo == "_ha_are_ca":
            sotto = b
            continue
        if not campo:
            continue
        if campo in col:  # «Indirizzo» e «Dati derivanti da» in due blocchi: una colonna sola
            c = col[campo]
            c.x0, c.x1 = min(c.x0, b.x0), max(c.x1, b.x1)
        else:
            col[campo] = Colonna(campo, b.x0, b.x1)
    if "superficie_t" in col:
        c = col["superficie_t"]
        if sotto is not None:  # centri approssimati delle parole «ha», «are», «ca» nella riga dei sottotitoli
            t = sotto.righe[0][2] if sotto.righe else "ha are ca"
            largo = (sotto.x1 - sotto.x0) / max(1, len(t))
            for m in re.finditer(r"\S+", t):
                c.sotto.append((m.group(0).lower(), sotto.x0 + largo * (m.start() + m.end()) / 2))
        else:  # pagine di continuazione: senza sottotitoli, tre sottocolonne uguali sotto il titolo
            c.sotto = [(n, c.x0 + (c.x1 - c.x0) * f) for n, f in (("ha", 1 / 6), ("are", 3 / 6), ("ca", 5 / 6))]
    if "reddito" in col:
        r = col.pop("reddito")
        if "dominicale" not in col and "agrario" not in col:  # continuazione: due sottocolonne divise a metà titolo
            centro = (r.x0 + r.x1) / 2
            col["dominicale"] = Colonna("dominicale", r.x0, centro)
            col["agrario"] = Colonna("agrario", centro, r.x1 + (r.x1 - r.x0) / 2)
    return sorted(col.values(), key=lambda c: c.x1)


def _colonna(b: Blocco, colonne: list[Colonna]) -> Colonna | None:
    """La colonna di un blocco: la prima (da sinistra) che finisce dopo l'inizio del blocco."""
    for c in colonne:
        if b.x0 < c.x1 - 0.5:
            return c
    return None


def _titolo_tabella(b: Blocco) -> bool:
    k = _chiave_titolo(b)
    return k in TITOLI or k in TITOLI_SOPRA or k in TITOLI_PEZZI or k in {"sezurbana", "zonacens.", "microzona"}


def _scarica_libero(libero: list[Blocco], pagina: int, eventi: list[Evento]) -> None:
    """Il testo libero accumulato diventa linee, in ordine di altezza (pezzi alla stessa altezza uniti)."""
    linee = sorted(([y, x, t] for b in libero for y, x, t in b.righe), key=lambda r: (-r[0], r[1]))
    unite: list[list] = []
    for y, x, t in linee:
        if unite and abs(unite[-1][0] - y) <= 2.0:
            unite[-1][2] += " " + t
        else:
            unite.append([y, x, t])
    for _, _, t in unite:
        eventi.append(Evento("testo", pagina, testo=re.sub(r"\s+", " ", t).strip()))
    libero.clear()


def eventi_pagine(pagine: list[list[Blocco]]) -> list[Evento]:
    """Da blocchi a eventi: linee di testo libero (blocchi fuori tabella, rimessi in ordine di altezza) e righe delle
    tabelle (celle per colonna)."""
    eventi: list[Evento] = []
    for ip, blocchi in enumerate(pagine, start=1):
        libero: list[Blocco] = []
        titoli: list[Blocco] = []
        colonne: list[Colonna] = []
        tabella = ""
        riga: Evento | None = None

        for b in blocchi:
            if titoli and not _titolo_tabella(b):  # fine dei titoli: si decide che tabella è
                colonne = _colonne(titoli)
                campi = {c.campo for c in colonne}
                tabella = "immobili" if "foglio" in campi else ("intestazione" if "anagrafici" in campi else "")
                titoli = []
                if not tabella:
                    colonne = []
            if _titolo_tabella(b) and b.dimensione < 9.6 and (titoli or not colonne or _chiave_titolo(b) in TITOLI_SOPRA
                                                              or _chiave_titolo(b) == "n."):  # fmt: skip
                if not titoli:
                    _scarica_libero(libero, ip, eventi)
                    riga = None
                titoli.append(b)
                continue
            if colonne:
                fuori = b.dimensione >= 9.6 or RE_DERIVANTI.match(b.testo) or RE_PAGINA.match(b.testo)
                c = None if fuori else _colonna(b, colonne)
                if c is not None:
                    if c.campo == "n" and re.fullmatch(r"\d{1,4}", b.testo):
                        riga = Evento("riga", ip, tabella=tabella, celle={"n": [b]})
                        eventi.append(riga)
                    elif riga is not None:
                        riga.celle.setdefault(c.campo, []).append(b)
                        if c.campo == "superficie_t" and c.sotto:
                            centro = (b.x0 + b.x1) / 2
                            nome = min(c.sotto, key=lambda s: abs(s[1] - centro))[0]
                            riga.celle.setdefault("sup_" + nome, []).append(b)
                    continue
                colonne, tabella, riga = [], "", None
            libero.append(b)
        _scarica_libero(libero, ip, eventi)
    return eventi


# ------------------------------------------------------------------ dalle righe alle unità
def _linee(blocchi: list[Blocco] | None) -> list[str]:
    return [t for b in (blocchi or []) for _, _, t in b.righe]


def _testo(blocchi: list[Blocco] | None) -> str:
    return " ".join(_linee(blocchi)).strip()


def _paragrafi(b: Blocco) -> list[str]:
    """Le linee di una cella divise dove c'è una linea vuota (salto più alto di 1,5 righe)."""
    par: list[list[str]] = []
    prec = None
    for y, _, t in b.righe:
        if prec is None or prec - y > 1.5 * max(b.dimensione, 6):
            par.append([])
        par[-1].append(t)
        prec = y
    return [_unisci_linee(p) for p in par]


def _unisci_linee(linee: list[str]) -> str:
    s = ""
    for t in linee:
        s = (s + t) if s.endswith("-") and re.match(r"^[\dTSs]", t) else (s + " " + t if s else t)
    return re.sub(r"\s+", " ", s).strip()


INDIRIZZO_INIZIO = re.compile(r"^(VIA|VIALE|V\.LE|PIAZZA|PIAZZALE|P\.ZZA|P\.LE|CORSO|LARGO|VICOLO|STRADA|BORGO|CONTRADA|"
                              r"LOCALITA'?|LOCALITÀ|FRAZIONE|LUNGO\w*|GALLERIA|CIRCONVALLAZIONE|SALITA|PIAZZETTA|"
                              r"VIA\w*|RIONE|CALLE|CAMPO|FONDAMENTA|STRADELLO|TRAVERSA|PODERE|CASE)\b", re.I)  # fmt: skip


def _indirizzo_derivanti(blocchi: list[Blocco] | None, catasto: str) -> tuple[str | None, str | None]:
    """(indirizzo con piano, dati derivanti da) dalla cella «Indirizzo / Dati derivanti da»."""
    par = [p for b in (blocchi or []) for p in _paragrafi(b)]
    if not par:
        return None, None
    if catasto == "T":
        return None, " ".join(par)
    if len(par) == 1:
        if RE_PIANO.match(par[0]) and len(par[0]) < 120 or INDIRIZZO_INIZIO.match(par[0]) and not re.search(r"\d{2}/\d{2}/\d{4}", par[0]):
            return par[0], None
        return None, par[0]
    return par[0], " ".join(par[1:])


def _piano(indirizzo: str | None) -> tuple[str | None, str | None]:
    if not indirizzo:
        return None, None
    m = RE_PIANO.match(indirizzo)
    if not m:
        return indirizzo, None
    piano = re.sub(r"\s*-\s*", "-", m.group(2)).strip(" -;,") or None
    return m.group(1).strip(" ,;") or None, piano


def _euro(linee: list[str]) -> list[float]:
    out = []
    for t in linee:
        m = RE_EURO.search(t)
        if m and (v := numero(m.group(1))) is not None:
            out.append(v)
    return out


def _num_testo(v: str | None) -> str | None:
    v = (v or "").strip()
    return None if v in ("", "-") else v


IDENTIFICATIVI = ("sezione", "foglio", "particella", "subalterno")


def identificativi(celle: dict[str, list[Blocco]]) -> list[dict[str, str | None]]:
    """Sezione, foglio, particella e subalterno della riga, uno per linea: più linee sono unità «graffate» (più
    identificativi per la stessa unità). Nelle linee dopo la prima, sezione, foglio e particella mancanti si
    riprendono dalla linea sopra."""
    linee: list[list] = []
    for campo in IDENTIFICATIVI:
        for b in celle.get(campo) or []:
            for y, _, t in b.righe:
                for r in linee:
                    if abs(r[0] - y) <= 1.0:
                        r[1][campo] = _num_testo(t)
                        break
                else:
                    linee.append([y, {campo: _num_testo(t)}])
    # una linea con solo sezione o foglio (cella centrata in altezza) va con la linea più vicina che ha la particella
    piene = [r for r in linee if r[1].get("particella") or r[1].get("subalterno")]
    for r in [r for r in linee if r not in piene]:
        if piene:
            vicina = min(piene, key=lambda p: abs(p[0] - r[0]))
            for k, x in r[1].items():
                vicina[1].setdefault(k, x)
            linee.remove(r)
    uscita: list[dict[str, str | None]] = []
    for _, d in sorted(linee, key=lambda r: -r[0]):
        ident = {k: d.get(k) for k in IDENTIFICATIVI}
        if uscita:
            for k in ("sezione", "foglio", "particella"):
                ident[k] = ident[k] or uscita[-1][k]
        uscita.append(ident)
    return uscita or [{k: None for k in IDENTIFICATIVI}]


def _con_identificativi(u: dict[str, Any], celle: dict[str, list[Blocco]]) -> None:
    ident = identificativi(celle)
    u.update(ident[0])
    if len(ident) > 1:
        u["graffati"] = ident[1:]


def unita_fabbricato(celle: dict[str, list[Blocco]]) -> dict[str, Any]:
    u: dict[str, Any] = {"catasto": "F"}
    _con_identificativi(u, celle)
    for k in ("zona_censuaria", "microzona"):
        u[k] = _num_testo(_testo(celle.get(k)))
    u["categoria"] = norma_categoria(_testo(celle.get("categoria"))) or _num_testo(_testo(celle.get("categoria")))
    u["classe"] = _num_testo(_testo(celle.get("classe")))
    u["consistenza"] = u["unita_consistenza"] = None
    m = RE_CONSISTENZA.search(_testo(celle.get("consistenza")))
    if m:
        u["consistenza"] = intero_o_float(numero(m.group(1)))
        un = m.group(2).lower()
        u["unita_consistenza"] = "vani" if un == "vani" else ("m³" if un in ("m³", "m3", "mc") else "m²")
    sup = _testo(celle.get("superficie"))
    m1, m2 = RE_SUP_TOTALE.search(sup), RE_SUP_ESCLUSE.search(sup)
    u["superficie_catastale"] = intero_o_float(numero(m1.group(1))) if m1 else None
    u["superficie_escluse_aree_scoperte"] = intero_o_float(numero(m2.group(1))) if m2 else None
    euro = _euro(_linee(celle.get("rendita")))
    u["rendita_euro"] = intero_o_float(euro[0]) if euro else None
    indirizzo, derivanti = _indirizzo_derivanti(celle.get("altre"), "F")
    u["indirizzo"], u["piano"] = _piano(indirizzo)
    liv, altri = P.livelli(u["piano"])
    u.update(P.riassumi(liv, altri))
    u["dati_derivanti_da"] = derivanti
    u["dati_ulteriori"] = _num_testo(_testo(celle.get("ulteriori")))
    return u


def unita_terreno(celle: dict[str, list[Blocco]]) -> dict[str, Any]:
    u: dict[str, Any] = {"catasto": "T"}
    _con_identificativi(u, celle)
    qc = sorted(celle.get("qualita_classe") or [], key=lambda b: b.x0)
    # una porzione per linea della colonna «Porz» (o della qualità): le altre colonne si allineano per altezza
    righe_porz = [(y, t) for b in (celle.get("porzione") or []) for y, _, t in b.righe]
    righe_qual = [(y, t) for b in qc[:1] for y, _, t in b.righe]
    altezze = [y for y, _ in (righe_porz if len(righe_porz) >= len(righe_qual) else righe_qual)] or [0.0]
    k = len(altezze)

    def colonna(blocchi: list[Blocco] | None) -> list[str | None]:
        linee = [(y, t) for b in (blocchi or []) for y, _, t in b.righe]
        if k == 1:
            return [_num_testo(" ".join(t for _, t in linee))]
        uscita: list[str | None] = []
        for y0 in altezze:
            vicine = [t for y, t in linee if abs(y - y0) <= 2.0]
            uscita.append(_num_testo(" ".join(vicine)))
        return uscita

    porz, qualita, classi, dedu = colonna(celle.get("porzione")), colonna(qc[:1]), colonna(qc[1:2]), colonna(celle.get("deduzioni"))
    sup_col = {n: colonna(celle.get("sup_" + n)) for n in ("ha", "are", "ca")}
    # redditi: le linee «Euro» in ordine (le «Lire» sotto o sopra si saltano), una per porzione
    dom = _euro(_linee(celle.get("dominicale")))
    agr = _euro(_linee(celle.get("agrario")))
    porzioni = []
    for i in range(k):
        mq = None
        if any(sup_col[n][i] for n in ("ha", "are", "ca")):
            mq = sum(int(re.sub(r"\D", "", sup_col[n][i] or "0") or 0) * f for n, f in (("ha", 10000), ("are", 100), ("ca", 1)))
        porzioni.append({"porzione": porz[i], "qualita": qualita[i], "classe": classi[i], "superficie_m2": mq,
                         "deduzioni": dedu[i], "reddito_dominicale_euro": intero_o_float(dom[i]) if i < len(dom) else None,
                         "reddito_agrario_euro": intero_o_float(agr[i]) if i < len(agr) else None})  # fmt: skip
    if k > 1 and (len(dom) > k or len(agr) > k):
        u["nota"] = "redditi delle porzioni non allineati"
    p0 = porzioni[0]
    u["porzione"] = ",".join(p["porzione"] for p in porzioni if p["porzione"]) or None
    if k == 1 and len(dom) + len(agr) > 2:
        u["nota"] = "più redditi in una riga senza porzioni: letto il primo"
    u["qualita"] = " / ".join(dict.fromkeys(p["qualita"] for p in porzioni if p["qualita"])) or None
    u["classe"] = p0["classe"] if k == 1 else (" / ".join(p["classe"] or "-" for p in porzioni) if any(p["classe"] for p in porzioni) else None)
    sup = [p["superficie_m2"] for p in porzioni if p["superficie_m2"] is not None]
    u["superficie_m2"] = sum(sup) if sup else None
    u["deduzioni"] = p0["deduzioni"] if k == 1 else (" / ".join(p["deduzioni"] or "-" for p in porzioni) if any(dedu) else None)
    for c in ("reddito_dominicale_euro", "reddito_agrario_euro"):
        v = [p[c] for p in porzioni if p[c] is not None]
        u[c] = intero_o_float(round(sum(v), 2)) if v else None
    if k > 1:
        u["porzioni"] = porzioni
    _, derivanti = _indirizzo_derivanti(celle.get("altre"), "T")
    u["dati_derivanti_da"] = derivanti
    u["dati_ulteriori"] = _num_testo(_testo(celle.get("ulteriori")))
    return u


# ------------------------------------------------------------------ totali
def _superficie_haareca(s: str) -> int | None:
    """«76.16.53» o « .85.41» (ettari.are.centiare) in m²."""
    m = re.search(r"(\d*)\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})", s)
    if not m:
        return None
    return int(m.group(1) or 0) * 10000 + int(m.group(2)) * 100 + int(m.group(3))


def totali_da_testo(s: str) -> dict[str, Any]:
    t: dict[str, Any] = {}
    for chiave, rx in (("vani", r"vani\s*([\d.,]+)"), ("m2", r"m²\s*([\d.,]+)"), ("m3", r"m³\s*([\d.,]+)"),
                       ("rendita", r"Rendita\s*:?\s*Euro\s*([\d.,]+)"),
                       ("reddito_dominicale", r"Dominicale\s*Euro\s*([\d.,]+)"),
                       ("reddito_agrario", r"Agrario\s*Euro\s*([\d.,]+)")):  # fmt: skip
        m = re.search(rx, s, re.I)
        if m and (v := numero(m.group(1))) is not None:
            t[chiave] = v
    m = re.search(r"Superficie\s*([\d .]+)", s, re.I)
    if m and (v := _superficie_haareca(m.group(1))) is not None:
        t["superficie_m2"] = v
    return t


def somme(unita: list[dict]) -> dict[str, float]:
    s = {"vani": 0.0, "m2": 0.0, "m3": 0.0, "rendita": 0.0, "superficie_m2": 0.0, "reddito_dominicale": 0.0,
         "reddito_agrario": 0.0}  # fmt: skip
    for u in unita:
        if u["catasto"] == "F":
            k = {"vani": "vani", "m²": "m2", "m³": "m3"}.get(u.get("unita_consistenza") or "")
            if k and u.get("consistenza") is not None:
                s[k] += float(u["consistenza"])
            s["rendita"] += float(u.get("rendita_euro") or 0)
        else:
            s["superficie_m2"] += float(u.get("superficie_m2") or 0)
            s["reddito_dominicale"] += float(u.get("reddito_dominicale_euro") or 0)
            s["reddito_agrario"] += float(u.get("reddito_agrario_euro") or 0)
    return s


def _confronta_totali(dichiarati: dict, unita: list[dict], dove: str) -> list[str]:
    s = somme(unita)
    avvisi = []
    for k, v in dichiarati.items():
        if k not in s:
            continue
        tolleranza = 0.011 * max(1, len(unita)) if k in ("rendita", "reddito_dominicale", "reddito_agrario", "vani") else 0.5
        if abs(s[k] - float(v)) > tolleranza:
            avvisi.append(f"{dove}: {k} dichiarato {v:g}, somma delle unità lette {round(s[k], 2):g}")
    return avvisi


# ------------------------------------------------------------------ intestazione e titolarità
def _diritto(testo: str) -> tuple[str | None, str | None]:
    t = (testo or "").strip()
    m = RE_DIRITTO.match(t)
    if m:
        t = m.group(1)
    t = re.sub(r"([aeiou])'(?=\s|$)", lambda x: "àèìòù"["aeiou".index(x.group(1))], t)  # Proprieta' → Proprietà
    t = re.sub(r"\s+", " ", t).strip(" ;,")
    q = RE_QUOTA.search(t)
    return (t or None), (re.sub(r"\s+", "", q.group(1)) if q else None)


def intestatario(celle: dict[str, list[Blocco]]) -> dict[str, Any]:
    """Una riga dell'intestazione, senza dati personali: per le persone fisiche solo diritto e quota."""
    cf_testo = _testo(celle.get("cf")).replace("*", "").strip().upper()
    m = RE_CF.search(cf_testo)
    cf = m.group(1) if m else None
    diritto, quota = _diritto(_testo(celle.get("diritti")))
    ente = bool(cf and RE_CF_ENTE.match(cf))
    x: dict[str, Any] = {"persona_fisica": (not ente) if cf else None, "diritto": diritto, "quota": quota}
    if ente:
        x["denominazione"] = _testo(celle.get("anagrafici")) or None
        x["codice_fiscale"] = cf
    return x


# ------------------------------------------------------------------ lettura
def _intestazione_pagina(testo: str, v: VisuraSoggetto) -> None:
    for attr, rx, gr in (("numero", RE_VISURA, 1), ("situazione_al", RE_SITUAZIONE, 1), ("direzione", RE_DIREZIONE, 1),
                         ("ufficio", RE_UFFICIO, 1), ("tipo", RE_TIPO, 1)):  # fmt: skip
        if getattr(v, attr) is None and (m := rx.search(testo)):
            setattr(v, attr, re.sub(r"\s+", " ", m.group(gr)).strip())
    if v.data is None and (m := RE_DATA.search(testo)):
        v.data, v.ora = m.group(1), m.group(2)


def _provincia(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip().upper()
    try:
        from common.patrimonio.province import PROVINCE

        compatto = s.replace(" ", "")
        for nome in PROVINCE.values():
            n = nome.upper()
            if n.replace(" ", "") == compatto and n != s:
                return n
    except ImportError:  # pragma: no cover
        pass
    return s


def leggi_eventi(eventi: list[Evento], testi_pagina: list[str] | None = None) -> list[VisuraSoggetto]:
    """Le visure dagli eventi delle pagine (separato dall'estrazione per i test)."""
    testi_pagina = testi_pagina or []
    visure: list[VisuraSoggetto] = []
    v: VisuraSoggetto | None = None
    gruppo: dict[str, Any] | None = None
    gruppi: dict[int, dict] = {}
    stato = ""  # "", annotazioni, intestazione, derivanti, chiusa
    ultima_ann: dict | None = None
    pagina_vista = 0
    tot_gen: dict[str, Any] = {}

    def chiudi():
        nonlocal v
        if v is None:
            return
        _chiudi_visura(v, gruppi, tot_gen)
        visure.append(v)
        v = None

    def nuova(pagina: int) -> VisuraSoggetto:
        nonlocal gruppo, stato, tot_gen, ultima_ann
        chiudi()
        gruppi.clear()
        gruppo, stato, ultima_ann, tot_gen = None, "", None, {}
        return VisuraSoggetto()

    for ev in eventi:
        if ev.pagina != pagina_vista:  # nuova pagina: intestazione (dai blocchi o dal testo semplice)
            pagina_vista = ev.pagina
            testo_p = "\n".join(e.testo for e in eventi if e.pagina == ev.pagina and e.tipo == "testo")
            if not RE_VISURA.search(testo_p) and ev.pagina - 1 < len(testi_pagina):
                testo_p = testi_pagina[ev.pagina - 1] + "\n" + testo_p
            m = RE_VISURA.search(testo_p)
            mp = re.search(r"^pag\s*:\s*(\d+)", testo_p, re.I | re.M)
            numero_p = m.group(1) if m else None
            if v is None or (numero_p and v.numero and numero_p != v.numero) or (not numero_p and mp and mp.group(1) == "1"):
                v = nuova(ev.pagina)
            _intestazione_pagina(testo_p, v)
            if not v.pagine or v.pagine[-1] != ev.pagina:
                v.pagine.append(ev.pagina)
        assert v is not None
        if ev.tipo == "riga":
            if ev.tabella == "immobili" and gruppo is not None:
                stato = ""
                n = int(_testo(ev.celle.get("n")))
                u = unita_terreno(ev.celle) if gruppo["catasto"] == "T" else unita_fabbricato(ev.celle)
                u = {"catasto": u["catasto"], "comune": gruppo["comune"], "codice_comune": gruppo["belfiore"],
                     "codice_catastale": gruppo["codice"], **{k: x for k, x in u.items() if k != "catasto"}}  # fmt: skip
                u = {k: u.get(k) for k in CAMPI} | {k: x for k, x in u.items() if k not in CAMPI}
                if gruppo["sezione"] and not u.get("sezione"):
                    u["sezione"] = gruppo["sezione"]
                u["sezione_nome"] = gruppo["sezione_nome"]
                u.update({"gruppo": gruppo["n"], "n": n, "pagina": ev.pagina, "annotazioni": []})
                atteso = len(gruppo["unita"]) + 1
                if n != atteso:
                    v.avvisi.append(f"gruppo {gruppo['n']}: riga n. {n} dove era attesa la n. {atteso}")
                gruppo["unita"].append(u)
                v.unita.append(u)
            elif ev.tabella == "intestazione" and gruppo is not None and stato == "intestazione":
                gruppo["intestatari"].append(intestatario(ev.celle))
            continue
        t = ev.testo
        if not t or RE_PAGINA.match(t):
            continue
        if m := RE_GRUPPO.match(t):
            codice = m.group(3).upper()
            gruppo = {"n": int(m.group(1)), "comune": re.sub(r"\s+", " ", m.group(2)).strip(), "codice": codice,
                      "belfiore": codice[:4], "sezione": codice[4:] or None, "sezione_nome": m.group(4),
                      "catasto": "T" if m.group(5).lower().startswith("t") else "F", "unita": [], "intestatari": [],
                      "totali": {}, "derivanti": []}  # fmt: skip
            if gruppo["n"] in gruppi:
                v.avvisi.append(f"gruppo {gruppo['n']} ripetuto")
            gruppi[gruppo["n"]] = gruppo
            v.gruppi = len(gruppi)
            stato = ""
            continue
        if m := RE_SOGGETTO.search(t):
            v.soggetto = v.soggetto or re.sub(r"\s+", " ", m.group(1)).strip()
            v.codice_fiscale = v.codice_fiscale or m.group(2).upper()
            continue
        if m := RE_RICHIESTA.match(t):
            v.richiesta = v.richiesta or m.group(1)
            if v.provincia is None and (mp := RE_PROVINCIA.search(m.group(1))):
                v.provincia = _provincia(mp.group(1))
            continue
        if m := RE_TOTALE_GEN.match(t):
            tot_gen.update(totali_da_testo(m.group(1)))
            stato = "chiusa"
            continue
        if m := RE_UNITA.match(t):
            tot_gen["unita"] = int(m.group(1))
            stato = "chiusa"
            continue
        if m := RE_TOTALE.match(t):
            if gruppo is not None:
                gruppo["totali"].update(totali_da_testo(m.group(1)))
            stato = ""
            continue
        if m := RE_INTESTAZIONE.match(t):
            n = int(m.group(1))
            gruppo = gruppi.get(n, gruppo)
            if n not in gruppi:
                v.avvisi.append(f"intestazione del gruppo {n} senza il gruppo")
            stato = "intestazione"
            continue
        if m := RE_DERIVANTI.match(t):
            if gruppo is not None:
                gruppo["derivanti"].append(m.group(1))
            stato = "derivanti"
            continue
        if m := RE_IMMOBILE.match(t):
            stato = "annotazioni"
            ultima_ann = None
            n = int(m.group(1))
            if gruppo is not None and 1 <= n <= len(gruppo["unita"]):
                ultima_ann = gruppo["unita"][n - 1]
                ultima_ann["annotazioni"].append(m.group(2).strip())
            elif gruppo is not None:
                v.avvisi.append(f"gruppo {gruppo['n']}: annotazione per l'immobile {n}, che non c'è")
            continue
        if stato == "annotazioni" and ultima_ann is not None:
            if RE_ETICHETTA.match(t) or not ultima_ann["annotazioni"]:
                ultima_ann["annotazioni"].append(t)
            else:
                ultima_ann["annotazioni"][-1] += " " + t
            continue
        if stato == "derivanti" and gruppo is not None and not RE_PIE.match(t) and not _riga_intestazione_pagina(t):
            gruppo["derivanti"][-1] += " " + t
            continue
        # altro testo (intestazioni di pagina, note a piè di pagina): non serve
    chiudi()
    return visure


def _riga_intestazione_pagina(t: str) -> bool:
    return bool(RE_VISURA.search(t) or RE_DATA.match(t) or RE_DIREZIONE.match(t) or RE_UFFICIO.match(t)
                or RE_SITUAZIONE.search(t) or re.match(r"^(Servizi Catastali|Visura (attuale|storica))", t, re.I))  # fmt: skip


def _titolo_diritto(d: str) -> str:
    """«Proprietà superficiaria 1/1 diritto di superficie per la durata…» → «Proprietà superficiaria 1/1»."""
    m = re.match(r"^(.*?\d+\s*/\s*\d+)", d)
    return (m.group(1) if m else d).strip()


def _chiudi_visura(v: VisuraSoggetto, gruppi: dict[int, dict], tot_gen: dict) -> None:
    cf_soggetto = (v.codice_fiscale or "").upper()
    for g in gruppi.values():
        intestatari = g["intestatari"]
        propri = [x for x in intestatari if x.get("codice_fiscale") and x["codice_fiscale"] == cf_soggetto]
        diritti = [x["diritto"] for x in (propri or intestatari) if x.get("diritto")]
        titolarita = "; ".join(dict.fromkeys(_titolo_diritto(d) for d in diritti))[:150] or None
        for u in g["unita"]:
            u["titolarita"] = titolarita
            u["quota"] = propri[0]["quota"] if propri else None
            u["diritto"] = "; ".join(dict.fromkeys(diritti)) or None
            u["intestata_ente"] = (bool(propri) if cf_soggetto else None) if intestatari else None
            u["intestatari"] = [dict(x) for x in intestatari]
            u["intestatari_n"] = len(intestatari)
            u["derivanti_intestazione"] = " ".join(g["derivanti"]).strip() or None
        if not intestatari and g["unita"]:
            v.avvisi.append(f"gruppo {g['n']} ({g['comune']}): intestazione non letta")
        v.avvisi.extend(_confronta_totali(g["totali"], g["unita"], f"gruppo {g['n']} ({g['comune']})"))
    v.totali = dict(tot_gen)
    dich = tot_gen.get("unita")
    if dich is None:
        v.avvisi.append("«Unità immobiliari n.» non trovato")
    elif dich != len(v.unita):
        v.avvisi.append(f"unità lette {len(v.unita)}, dichiarate {dich}")
    v.avvisi.extend(_confronta_totali({k: x for k, x in tot_gen.items() if k != "unita"}, v.unita, "totale generale"))
    if not v.numero:
        v.avvisi.append("numero della visura non trovato")
    for u in v.unita:
        u["visura"] = v.numero
        u["data_visura"] = v.data
        u["provincia"] = v.provincia


def leggi(sorgente: str | Path | bytes, max_pagine: int = MAX_PAGINE) -> list[VisuraSoggetto]:
    """Le visure per soggetto contenute nel PDF (una per «Visura n.»), con le unità e i controlli."""
    pagine, testi = estrai(sorgente, max_pagine)
    return leggi_eventi(eventi_pagine(pagine), testi)


# ------------------------------------------------------------------ elenco dell'ente
def in_elenco(visure: list[VisuraSoggetto]) -> list[dict[str, Any]]:
    """Le unità come elementi dell'elenco dell'ente (elenco_ente.confronta): chiave catastale, provincia e `dati`
    (indirizzo, classamento, visura); la stessa unità in più visure (più denominazioni) è un elemento solo, con le
    denominazioni in `soggetti`."""
    per_chiave: dict[str, dict] = {}
    uscita: list[dict] = []
    nascosti = {"catasto", "comune", "codice_comune", "sezione", "foglio", "particella", "subalterno", "provincia",
                "intestatari", "porzioni", "annotazioni", "graffati"}  # fmt: skip
    for v in visure:
        for u in v.unita:
            el = {"catasto": u["catasto"], "provincia": v.provincia, "comune": u.get("comune"),
                  "belfiore": u.get("codice_comune"), "sezione": u.get("sezione"), "foglio": u.get("foglio"),
                  "particella": u.get("particella"), "subalterno": u.get("subalterno") if u["catasto"] == "F" else None}  # fmt: skip
            el["chiave"] = "-".join(str(el[k] or "") for k in ("catasto", "belfiore", "sezione", "foglio", "particella", "subalterno"))
            if u.get("graffati"):  # gli altri identificativi della stessa unità (graffati)
                el["graffati"] = [dict(g) for g in u["graffati"]]
            if el["chiave"] in per_chiave:
                gia = per_chiave[el["chiave"]]
                if v.soggetto and v.soggetto not in gia["soggetti"]:
                    gia["soggetti"].append(v.soggetto)
                continue
            dati = {k: x for k, x in u.items() if k not in nascosti and x not in (None, "", [])}
            if u.get("annotazioni"):
                dati["annotazioni"] = " | ".join(u["annotazioni"])
            el["dati"] = dati
            el["soggetti"] = [v.soggetto] if v.soggetto else []
            per_chiave[el["chiave"]] = el
            uscita.append(el)
    return uscita


# ------------------------------------------------------------------ unione dei PDF
def unisci_pdf(sorgenti: list[Path | str | bytes], destinazione: Path | str, segnalibri: list[str] | None = None) -> int:
    """Un PDF unico dai PDF dati, nell'ordine, con un segnalibro sulla prima pagina di ognuno (se `segnalibri`).
    Restituisce il numero di pagine scritte."""
    from pypdf import PdfWriter

    if segnalibri is not None and len(segnalibri) != len(sorgenti):
        raise ValueError("servono tanti segnalibri quante sorgenti")
    w = PdfWriter()
    pagine = 0
    for i, s in enumerate(sorgenti):
        r = _apri(s)
        titolo = segnalibri[i] if segnalibri else None
        w.append(r, outline_item=titolo) if titolo else w.append(r)
        pagine += len(r.pages)
    destinazione = Path(destinazione)
    destinazione.parent.mkdir(parents=True, exist_ok=True)
    with open(destinazione, "wb") as f:
        w.write(f)
    return pagine


def segnalibro(v: VisuraSoggetto) -> str:
    """Titolo del segnalibro di una visura: provincia, soggetto, numero."""
    return " – ".join(x for x in (v.provincia, v.soggetto, f"visura {v.numero}" if v.numero else None) if x)
