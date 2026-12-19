r"""Cronologia del contratto con fonte obbligatoria per ogni evento (funzione D2 della relazione
«Funzioni di BetterCallClaude Italia utili ad AURA – rev. 2»; progettazione/aura_cronologia.md).

Regole riprese dalla skill `legal-chronology` di BetterCallClaude Italia (AGPL-3.0, come AURA:
SKILL.md, references/event-schema.md e date-normalization.md, scripts/timeline-render.mjs),
adattate ai contratti dell'Ufficio tecnico:

- **nessun evento senza fonte**: ogni evento porta almeno una fonte (tabella e campo, percorso del
  file, atto); un candidato senza fonte non entra (`unisci` lo rifiuta);
- **date parziali** con la loro precisione (giorno, mese, anno): «aprile 2025» resta un mese e
  non diventa mai il 1/4/2025 (la data al primo del periodo serve solo per l'ordinamento);
- **conflitti**: se due fonti affidabili datano diversamente lo stesso evento (eventi che in un
  contratto avvengono una sola volta: stipula, consegna, ultimazione...) si registrano tutte le
  date con le loro fonti e l'evento è segnalato; nessuna data è scelta in silenzio;
- **lacune**: i periodi senza eventi più lunghi della soglia sono segnalati (aiutano a vedere i
  documenti che mancano);
- **scadenze solo indicative**, calcolate in modo deterministico da un evento con fonte e da una
  regola configurabile con la sua base normativa (`REGOLE_SCADENZE`, `AURA_CRONOLOGIA_SCADENZE`).

Fonti, dalla più affidabile:
  1. dati strutturati (NocoBase e AURA): fonte = tabella e campo, affidabilità «alta»;
  2. documenti nelle cartelle delle fasi (`NN_Fase`, solo nomi v06 esatti; le altre con un avviso): fonte = percorso del file; la data
     scritta nel nome ha affidabilità «media», la data di modifica del file (ripiego dichiarato)
     «bassa» e non crea conflitti;
  3. (passo successivo) date trovate nel testo dei documenti dal modello linguistico interno,
     accettate solo se la frase citata è davvero nel testo.

Il modulo è puro (niente database né rete) tranne `documenti_cartella`, che legge il disco.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from common.fasi_contratti import cartella_fuori_elenco, fase_da_cartella

log = logging.getLogger("common.contratti.cronologia")

# --- tipi di evento ---------------------------------------------------------------------------

# chiave -> etichetta (l'app le riceve dall'API; le icone sono in frontend/src/lib/ui/contratti/cronologia.dart)
TIPI_EVENTO: dict[str, str] = {
    "avvio_procedura": "Avvio della procedura",
    "invito": "Invito / richiesta di offerta",
    "offerta": "Offerta",
    "controlli": "Controlli",
    "affidamento": "Affidamento",
    "atto": "Atto",
    "stipula": "Stipula del contratto",
    "inizio": "Inizio / consegna",
    "ordine": "Ordine di lavoro / ordinativo",
    "sospensione": "Sospensione",
    "ripresa": "Ripresa",
    "proroga": "Proroga",
    "variante": "Variante",
    "modifica": "Modifica contrattuale",
    "sal": "SAL / contabilità",
    "pagamento": "Fattura / pagamento",
    "subappalto": "Subappalto / subaffidamento",
    "ultimazione": "Ultimazione",
    "cre": "Certificato di regolare esecuzione",
    "collaudo": "Collaudo / verifica di conformità",
    "fine": "Scadenza del contratto",
    "cambio_fase": "Cambio di fase",
    "intervento": "Intervento",
    "ruolo": "Ruolo / incarico",
    "applicativo": "Contratto applicativo",
    "accesso_atti": "Accesso agli atti",
    "revoca": "Revoca / annullamento",
    "documento": "Documento",
    "scadenza": "Scadenza indicativa",
}

# eventi che in un contratto avvengono una sola volta: le fonti si riuniscono in un solo evento
# e date diverse da fonti affidabili sono un conflitto
TIPI_UNICI = frozenset({"avvio_procedura", "affidamento", "stipula", "inizio", "ultimazione", "cre", "collaudo", "fine"})

AFFIDABILITA = ("alta", "media", "bassa")  # dalla più alta
PRECISIONI = ("giorno", "mese", "anno")  # dalla più fine

SOGLIA_LACUNE_PREDEFINITA = 90  # giorni (BCC usa 30 per le cause; i contratti hanno tempi più lunghi)
FASI_CHIUSE = ("chiusura", "revoca")  # fasi del contratto (FASI_CONTRATTO) dopo le quali non si cercano lacune fino a oggi

AVVERTENZA = ("Cronologia ricostruita da dati e documenti: è uno strumento di lavoro. Date, conflitti e "
              "scadenze vanno verificati sugli atti; le scadenze sono solo indicative e non sostituiscono "
              "la verifica dei termini previsti dal contratto e dalla norma applicabile.")  # fmt: skip

MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
        "ottobre", "novembre", "dicembre")  # fmt: skip
_MESI_BREVI = {m[:3]: i + 1 for i, m in enumerate(MESI)}
_MESI_NUM = {m: i + 1 for i, m in enumerate(MESI)} | {"sett": 9}


# --- date con precisione ----------------------------------------------------------------------


@dataclass(frozen=True)
class DataParziale:
    """Data con precisione: per «mese» e «anno» `inizio` è il primo giorno del periodo e serve
    solo per ordinare; il testo mostrato rispetta la precisione."""

    inizio: date
    precisione: str = "giorno"

    def __post_init__(self):
        if self.precisione not in PRECISIONI:
            raise ValueError(f"Precisione non ammessa: {self.precisione}")

    @classmethod
    def mese(cls, anno: int, mese: int) -> DataParziale:
        return cls(date(anno, mese, 1), "mese")

    @classmethod
    def anno(cls, anno: int) -> DataParziale:
        return cls(date(anno, 1, 1), "anno")

    @property
    def fine(self) -> date:
        """Ultimo giorno del periodo."""
        d = self.inizio
        if self.precisione == "anno":
            return date(d.year, 12, 31)
        if self.precisione == "mese":
            return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])
        return d

    def compatibile(self, altra: DataParziale) -> bool:
        """Le due date possono indicare lo stesso giorno (i periodi si sovrappongono)."""
        return self.inizio <= altra.fine and altra.inizio <= self.fine

    def iso(self) -> str:
        """ISO con la sola parte nota: 2025-04-03, 2025-04, 2025."""
        d = self.inizio
        return {"giorno": d.isoformat(), "mese": f"{d.year:04d}-{d.month:02d}", "anno": f"{d.year:04d}"}[self.precisione]

    def testo(self) -> str:
        d = self.inizio
        if self.precisione == "anno":
            return str(d.year)
        if self.precisione == "mese":
            return f"{MESI[d.month - 1]} {d.year}"
        return d.strftime("%d/%m/%Y")

    def come_dict(self) -> dict:
        return {"data": self.iso(), "precisione": self.precisione, "data_testo": self.testo(),
                "dal": self.inizio.isoformat(), "al": self.fine.isoformat()}  # fmt: skip


def _giorno(anno: int, mese: int, giorno: int) -> date | None:
    try:
        return date(anno, mese, giorno)
    except ValueError:
        return None


def _anno(testo: str) -> int:
    a = int(testo)
    return 2000 + a if a < 100 else a  # due cifre: i documenti dell'archivio sono dal 2000 in poi


_ND, _NF = r"(?<!\d)", r"(?!\d)"
_NOMI_MESI = "|".join(sorted(list(_MESI_NUM) + list(_MESI_BREVI), key=len, reverse=True))
_SCHEMI_DATA: list[tuple[re.Pattern, str]] = [
    # 2025-04-03, 2025_04_03, 2025.04.03
    (re.compile(_ND + r"((?:19|20)\d\d)[-_.](0[1-9]|1[0-2])[-_.](0[1-9]|[12]\d|3[01])" + _NF), "amg"),
    # 20250403
    (re.compile(_ND + r"((?:19|20)\d\d)(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])" + _NF), "amg"),
    # 03/04/2025, 3.4.2025, 03-04-25, 03_04_2025 (sempre giorno/mese/anno)
    (re.compile(_ND + r"(0?[1-9]|[12]\d|3[01])[-_./](0?[1-9]|1[0-2])[-_./]((?:19|20)\d\d|\d\d)" + _NF), "gma"),
    # 3 aprile 2025, 03 apr 2025
    (re.compile(_ND + r"(0?[1-9]|[12]\d|3[01])\s*(?:°\s*)?(" + _NOMI_MESI + r")\.?\s+((?:19|20)\d\d)" + _NF, re.I), "gMa"),
    # aprile 2025
    (re.compile(r"\b(" + _NOMI_MESI + r")\.?\s+((?:19|20)\d\d)" + _NF, re.I), "Ma"),
    # 2025-04 (non seguito da un altro numero)
    (re.compile(_ND + r"((?:19|20)\d\d)[-_.](0[1-9]|1[0-2])" + r"(?![-_.]?\d)"), "am"),
    # 2025
    (re.compile(_ND + r"((?:19|20)\d\d)" + _NF), "a"),
]  # fmt: skip


# un numero d'ordine prima di «1 luglio 2025» (SAL 1, n. 1, OdL 2) non è il giorno
_NUMERO_PRIMA = re.compile(r"(\b(sal|n|nr|num|numero|odl|fattura)\.?|n°)\s*$", re.I)


def _mese_da_nome(nome: str) -> int | None:
    n = nome.lower().rstrip(".")
    return _MESI_NUM.get(n) or _MESI_BREVI.get(n[:3]) if n in _MESI_NUM or n in _MESI_BREVI else None


def data_da_testo(testo: str) -> tuple[DataParziale, str] | None:
    """La prima data riconosciuta nel testo (nome di file o frase), con la sua precisione, e il
    pezzo di testo da cui viene. Formati italiani: le date numeriche sono sempre giorno/mese/anno
    (3/4/2025 è il 3 aprile); i formati con il giorno vincono su quelli con solo mese o anno.
    Le date impossibili (31/02) non si accettano. None se non c'è una data."""
    if not testo:
        return None
    scartati: list[tuple[int, int]] = []  # date impossibili: i loro pezzi non valgono come mese o anno
    for schema, forma in _SCHEMI_DATA:
        for m in schema.finditer(testo):
            if any(m.start() < fine and inizio < m.end() for inizio, fine in scartati):
                continue
            g = m.groups()
            if forma == "amg":
                d = _giorno(int(g[0]), int(g[1]), int(g[2]))
                risultato = DataParziale(d) if d else None
            elif forma == "gma":
                d = _giorno(_anno(g[2]), int(g[1]), int(g[0]))
                risultato = DataParziale(d) if d else None
            elif forma == "gMa":
                if _NUMERO_PRIMA.search(testo[:m.start()]):
                    continue  # «SAL 1 luglio 2025», «n. 3 marzo 2025»: è un numero, la data è il mese
                mese = _mese_da_nome(g[1])
                d = _giorno(int(g[2]), mese, int(g[0])) if mese else None
                risultato = DataParziale(d) if d else None
            elif forma == "Ma":
                mese = _mese_da_nome(g[0])
                risultato = DataParziale.mese(int(g[1]), mese) if mese else None
            elif forma == "am":
                risultato = DataParziale.mese(int(g[0]), int(g[1]))
            else:
                risultato = DataParziale.anno(int(g[0]))
            if risultato is not None:
                return risultato, m.group(0)
            scartati.append(m.span())
    return None


def aggiungi_mesi(d: date, mesi: int) -> date:
    """Stesso giorno [mesi] mesi dopo; se quel giorno non esiste, l'ultimo del mese (31/8 + 6
    mesi = 28/2 o 29/2). Nessuna proroga per festivi o sabati: il risultato è indicativo."""
    a, m = divmod(d.month - 1 + mesi, 12)
    anno, mese = d.year + a, m + 1
    return date(anno, mese, min(d.day, calendar.monthrange(anno, mese)[1]))


# --- fonti, candidati ed eventi ---------------------------------------------------------------


@dataclass
class Fonte:
    """Da dove viene un evento. tipo: campo (tabella e campo di un database), file (documento
    nella cartella del contratto), atto (atto di AURA), testo (frase di un documento),
    calcolo (scadenza indicativa: regola + evento a cui si ancora)."""

    tipo: str
    etichetta: str
    affidabilita: str
    data: DataParziale | None = None  # la data che questa fonte attesta
    tabella: str | None = None
    campo: str | None = None
    riga_id: str | None = None
    percorso: str | None = None  # file: relativo alla cartella del contratto, con "/"
    frase: str | None = None
    nota: str | None = None

    def __post_init__(self):
        if self.affidabilita not in AFFIDABILITA:
            raise ValueError(f"Affidabilità non ammessa: {self.affidabilita}")

    def vuota(self) -> bool:
        """Una fonte che non dice dove guardare non vale come fonte."""
        if self.tipo == "campo":
            return not (self.tabella and self.campo)
        if self.tipo == "file":
            return not self.percorso
        if self.tipo == "testo":
            return not (self.percorso and self.frase)
        return not self.etichetta

    def chiave(self) -> str:
        return "|".join(str(x or "") for x in (self.tipo, self.tabella, self.campo, self.riga_id, self.percorso, self.frase))

    def come_dict(self) -> dict:
        out = {k: v for k, v in {
            "tipo": self.tipo, "etichetta": self.etichetta, "affidabilita": self.affidabilita,
            "tabella": self.tabella, "campo": self.campo, "riga_id": self.riga_id, "percorso": self.percorso,
            "frase": self.frase, "nota": self.nota,
        }.items() if v is not None}  # fmt: skip
        if self.data is not None:
            out.update({"data": self.data.iso(), "precisione": self.data.precisione, "data_testo": self.data.testo()})
        return out


@dataclass
class Candidato:
    """Un fatto datato con una fonte, prima della riconciliazione."""

    tipo: str
    data: DataParziale
    descrizione: str
    fonte: Fonte
    fase: str | None = None  # codice della fase v06 (cartella NN_Fase riconosciuta), se viene da un file

    def __post_init__(self):
        if self.tipo not in TIPI_EVENTO:
            raise ValueError(f"Tipo di evento sconosciuto: {self.tipo}")
        if self.fonte.data is None:
            self.fonte.data = self.data


@dataclass
class Evento:
    id: str
    tipo: str
    data: DataParziale
    descrizione: str
    fonti: list[Fonte]
    fase: str | None = None
    conflitto: list[dict] = field(default_factory=list)  # [{data..., fonti: [indici]}]
    indicativa: bool = False
    ancorata_a: str | None = None

    @property
    def affidabilita(self) -> str:
        return min((f.affidabilita for f in self.fonti), key=AFFIDABILITA.index)

    def come_dict(self, oggi: date | None = None) -> dict:
        oggi = oggi or date.today()
        return {
            "id": self.id, "tipo": self.tipo, "tipo_etichetta": TIPI_EVENTO[self.tipo], **self.data.come_dict(),
            "anno": self.data.inizio.year, "descrizione": self.descrizione, "fase": self.fase,
            "fonti": [f.come_dict() for f in self.fonti], "affidabilita": self.affidabilita,
            "conflitto": self.conflitto or None, "indicativa": self.indicativa, "ancorata_a": self.ancorata_a,
            "futura": self.data.inizio > oggi,
        }  # fmt: skip


def _id(tipo: str, fonti: list[Fonte], data: DataParziale) -> str:
    base = tipo if tipo in TIPI_UNICI else f"{tipo}|{data.iso()}|{fonti[0].chiave()}"
    return "e-" + hashlib.sha1(base.encode()).hexdigest()[:12]


def _ordine_fonte(c: Candidato) -> tuple:
    return (AFFIDABILITA.index(c.fonte.affidabilita), PRECISIONI.index(c.data.precisione), c.data.inizio)


def unisci(candidati: list[Candidato]) -> list[Evento]:
    """Riconciliazione (passo 3 di legal-chronology), deterministica:

    - candidati senza fonte: scartati (nessun evento senza fonte);
    - eventi unici (TIPI_UNICI): le fonti affidabili (alta, media) formano un solo evento; le date
      compatibili (anche di precisione diversa: «aprile 2025» e 3/4/2025) si riuniscono, quelle
      incompatibili diventano varianti del conflitto, ciascuna con le sue fonti; la data
      dell'evento è la più antica (per l'ordinamento), la descrizione quella della fonte più
      affidabile. Le fonti deboli (data di modifica del file) non creano conflitti: se c'è già una
      fonte affidabile restano come semplici documenti, altrimenti ciascuna è un evento a sé;
    - gli altri eventi restano distinti; si riuniscono solo i doppioni (stesso tipo, data e
      descrizione)."""
    validi = [c for c in candidati if c.fonte is not None and not c.fonte.vuota()]
    if len(validi) < len(candidati):
        log.debug("cronologia: %d candidati senza fonte scartati", len(candidati) - len(validi))
    eventi: list[Evento] = []
    per_tipo: dict[str, list[Candidato]] = {}
    altri: list[Candidato] = []
    for c in validi:
        (per_tipo.setdefault(c.tipo, []) if c.tipo in TIPI_UNICI else altri).append(c)
    for tipo, gruppo in per_tipo.items():
        forti = sorted([c for c in gruppo if c.fonte.affidabilita != "bassa"], key=_ordine_fonte)
        deboli = [c for c in gruppo if c.fonte.affidabilita == "bassa"]
        if not forti:
            altri.extend(deboli)  # nessuna fonte affidabile: ciascun documento resta un evento
            continue
        for c in deboli:  # c'è già una fonte affidabile: il documento resta, senza conflitto
            altri.append(Candidato("documento", c.data, c.descrizione, c.fonte, c.fase))
        varianti: list[tuple[DataParziale, list[Candidato]]] = []
        for c in forti:
            for v in varianti:
                if v[0].compatibile(c.data):
                    v[1].append(c)
                    break
            else:
                varianti.append((c.data, [c]))
        fonti = [c.fonte for _d, membri in varianti for c in membri]
        principale = forti[0]
        data = min((d for d, _m in varianti), key=lambda d: (d.inizio, PRECISIONI.index(d.precisione)))
        conflitto = []
        if len(varianti) > 1:
            # ogni variante con gli indici delle sue fonti in `fonti`
            posizioni = {id(f): i for i, f in enumerate(fonti)}
            for d, membri in sorted(varianti, key=lambda v: v[0].inizio):
                conflitto.append({**d.come_dict(), "fonti": [posizioni[id(c.fonte)] for c in membri]})
        fase = next((c.fase for c in forti if c.fase), None)
        eventi.append(Evento(_id(tipo, fonti, data), tipo, data, principale.descrizione, fonti, fase, conflitto))
    doppioni: dict[tuple, Evento] = {}
    for c in altri:
        chiave = (c.tipo, c.data, c.descrizione.strip().lower())
        if chiave in doppioni:
            if all(f.chiave() != c.fonte.chiave() for f in doppioni[chiave].fonti):
                doppioni[chiave].fonti.append(c.fonte)
            continue
        e = Evento(_id(c.tipo, [c.fonte], c.data), c.tipo, c.data, c.descrizione, [c.fonte], c.fase)
        doppioni[chiave] = e
        eventi.append(e)
    return ordina(eventi)


def ordina(eventi: list[Evento]) -> list[Evento]:
    """In ordine di data (a parità: prima il periodo più lungo, che apre il periodo), poi tipo."""
    ordine_tipi = list(TIPI_EVENTO)
    return sorted(eventi, key=lambda e: (e.data.inizio, -PRECISIONI.index(e.data.precisione),
                                         ordine_tipi.index(e.tipo), e.descrizione, e.id))  # fmt: skip


# --- lacune -----------------------------------------------------------------------------------


def lacune(eventi: list[Evento], soglia_giorni: int, oggi: date | None = None, *, aperto: bool = False) -> list[dict]:
    """Periodi di almeno [soglia_giorni] senza eventi (come findGaps di timeline-render.mjs).
    Si contano gli eventi già avvenuti e non le scadenze indicative; per una data parziale vale
    la fine del periodo per chi precede e l'inizio per chi segue (nessuna lacuna inventata
    dentro «aprile 2025»). Con [aperto] (contratto non chiuso) anche il periodo dall'ultimo evento
    a oggi."""
    oggi = oggi or date.today()
    reali = [e for e in eventi if not e.indicativa and e.data.inizio <= oggi]
    trovate: list[dict] = []
    fine_precedente: date | None = None
    for e in sorted(reali, key=lambda e: e.data.inizio):
        if fine_precedente is not None:
            giorni = (e.data.inizio - fine_precedente).days
            if giorni >= soglia_giorni:
                trovate.append({"dal": fine_precedente.isoformat(), "al": e.data.inizio.isoformat(), "giorni": giorni,
                                "fino_a_oggi": False, "prima_di": e.id})  # fmt: skip
        fine = min(e.data.fine, oggi)
        fine_precedente = fine if fine_precedente is None else max(fine_precedente, fine)
    if aperto and fine_precedente is not None and (oggi - fine_precedente).days >= soglia_giorni:
        trovate.append({"dal": fine_precedente.isoformat(), "al": oggi.isoformat(),
                        "giorni": (oggi - fine_precedente).days, "fino_a_oggi": True, "prima_di": None})  # fmt: skip
    return trovate


# --- scadenze indicative ----------------------------------------------------------------------


@dataclass(frozen=True)
class RegolaScadenza:
    """Scadenza indicativa: [mesi] e [giorni] dopo l'evento [ancora] (con data al giorno), se
    non c'è ancora uno degli eventi [salvo] dopo l'ancora. [base]: la norma da citare, sempre
    da verificare (il termine può essere diverso nel contratto o nel codice applicabile)."""

    ancora: str
    etichetta: str
    base: str
    mesi: int = 0
    giorni: int = 0
    salvo: tuple[str, ...] = ()


# Regole predefinite. Fonti verificate il 06/12/2026:
# - D.Lgs. 36/2023 art. 116 c. 2: il collaudo finale o la verifica di conformità si completa non
#   oltre sei mesi dall'ultimazione dei lavori o delle prestazioni (fino a un anno nei casi di
#   particolare complessità dell'allegato II.14); D.Lgs. 50/2016 art. 102 c. 3: stesso termine.
# - Certificato di regolare esecuzione: non oltre tre mesi dall'ultimazione (D.Lgs. 50/2016
#   art. 102 c. 2; per il D.Lgs. 36/2023 l'allegato II.14).
# Si sostituiscono con la variabile AURA_CRONOLOGIA_SCADENZE (JSON: lista di oggetti con i campi
# di RegolaScadenza; "[]" le toglie tutte).
REGOLE_SCADENZE: tuple[RegolaScadenza, ...] = (
    RegolaScadenza("ultimazione", "Collaudo o verifica di conformità: termine indicativo",
                   "6 mesi dall'ultimazione (art. 116 c. 2 D.Lgs. 36/2023; art. 102 c. 3 D.Lgs. 50/2016)",
                   mesi=6, salvo=("collaudo",)),
    RegolaScadenza("ultimazione", "Certificato di regolare esecuzione: termine indicativo",
                   "3 mesi dall'ultimazione (art. 102 c. 2 D.Lgs. 50/2016; allegato II.14 D.Lgs. 36/2023)",
                   mesi=3, salvo=("cre", "collaudo")),
)  # fmt: skip


def regole_scadenze() -> tuple[RegolaScadenza, ...]:
    """Le regole configurate (AURA_CRONOLOGIA_SCADENZE) o quelle predefinite; una
    configurazione non valida si ignora (con un avviso nel log)."""
    valore = os.environ.get("AURA_CRONOLOGIA_SCADENZE", "").strip()
    if not valore:
        return REGOLE_SCADENZE
    try:
        regole = []
        for r in json.loads(valore):
            regola = RegolaScadenza(ancora=r["ancora"], etichetta=r["etichetta"], base=r["base"],
                                    mesi=int(r.get("mesi", 0)), giorni=int(r.get("giorni", 0)),
                                    salvo=tuple(r.get("salvo", ())))  # fmt: skip
            if regola.ancora not in TIPI_EVENTO:
                raise ValueError(f"tipo di evento sconosciuto: {regola.ancora}")
            regole.append(regola)
        return tuple(regole)
    except (ValueError, KeyError, TypeError) as e:
        log.warning("AURA_CRONOLOGIA_SCADENZE non valida (%s): uso le regole predefinite", e)
        return REGOLE_SCADENZE


def scadenze(eventi: list[Evento], regole: tuple[RegolaScadenza, ...] | None = None) -> list[Evento]:
    """Scadenze indicative ancorate a un evento con fonte (mai scadenze «fluttuanti»): solo da
    ancore con la data al giorno e senza conflitto (con date in conflitto il termine non si può
    calcolare: si risolve prima il conflitto). Il calcolo è aritmetico (aggiungi_mesi + giorni),
    senza proroghe per festivi."""
    regole = regole_scadenze() if regole is None else regole
    risultato = []
    for r in regole:
        for ancora in [e for e in eventi if e.tipo == r.ancora and not e.indicativa]:
            if ancora.data.precisione != "giorno" or ancora.conflitto:
                continue
            if any(e.tipo in r.salvo and e.data.fine >= ancora.data.inizio for e in eventi):
                continue
            scade = aggiungi_mesi(ancora.data.inizio, r.mesi) + timedelta(days=r.giorni)
            fonte = Fonte("calcolo", f"{r.base}, da «{ancora.descrizione}» del {ancora.data.testo()}", "bassa",
                          DataParziale(scade), nota="indicativa: verificare")  # fmt: skip
            data = DataParziale(scade)
            risultato.append(Evento("s-" + hashlib.sha1(f"{r.etichetta}|{ancora.id}".encode()).hexdigest()[:12],
                                    "scadenza", data, r.etichetta, [fonte, *ancora.fonti], indicativa=True,
                                    ancorata_a=ancora.id))  # fmt: skip
    return risultato


# --- documenti nelle cartelle delle fasi ------------------------------------------------------

# Fasi v06 (common/fasi_contratti.FASI_V06) -> (tipo predefinito, [(parole nel nome, tipo)]): le
# parole si cercano nel nome del file in minuscolo, con "_" e "-" come spazi; la prima che
# corrisponde decide. Gli eventi unici (stipula, consegna, ultimazione...) nascono solo dal
# documento che li nomina, non da ogni file della fase (polizze, corrispondenza...). Si leggono solo
# le cartelle con i nomi v06 esatti (common/fasi_contratti.fase_da_cartella, dal 18/12/2026).
REGOLE_FASI: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "01": ("documento", []),
    "05": ("avvio_procedura", []),
    "08": ("invito", []),
    "12": ("offerta", []),
    "13": ("offerta", []),
    "14": ("offerta", []),
    "20": ("controlli", []),
    "23": ("atto", [(r"affidament|aggiudicaz", "affidamento")]),
    "25": ("documento", []),
    "26": ("accesso_atti", []),
    "29": ("documento", [(r"\bcontratt|stipul|scrittura privata|lettera contratto", "stipula")]),
    "40": ("documento", []),
    "41": ("modifica", []),
    "42": ("modifica", []),
    "43": ("variante", []),
    "44": ("ordine", []),
    "45": ("pagamento", []),
    "47": ("documento", [(r"consegn|avvio|inizio lavori", "inizio")]),
    "48": ("documento", [(r"ripres", "ripresa"), (r"sospens", "sospensione")]),
    "49": ("sal", [(r"fattur|mandat|liquidaz", "pagamento")]),
    "50": ("subappalto", []),
    "51": ("subappalto", []),
    "52": ("proroga", []),
    "53": ("sospensione", [(r"ripres", "ripresa")]),
    "54": ("documento", [(r"ultimaz|fine (dei )?lavori", "ultimazione")]),
    "59": ("controlli", []),
    "91": ("documento", [(r"\bcre\b|regolare esecuzione", "cre")]),
    "93": ("documento", []),
    "95": ("documento", [(r"collaud|conformit", "collaudo")]),
    "98": ("revoca", []),
}  # fmt: skip
# fasi che non raccontano la storia del contratto: normativa e versioni superate
FASI_ESCLUSE = frozenset({"02", "99"})
_FILE_IGNORATI = re.compile(r"^(\.|~\$)|^(thumbs\.db|desktop\.ini)$", re.I)
LIMITE_FILE = 2000


def tipo_da_file(fase: str | None, nome: str) -> str:
    """Tipo di evento di un documento dalla sua fase e dal nome."""
    if fase is None or fase not in REGOLE_FASI:
        return "documento"
    predefinito, regole = REGOLE_FASI[fase]
    testo = re.sub(r"[_\-]+", " ", nome.lower())
    return next((tipo for parole, tipo in regole if re.search(parole, testo)), predefinito)


def _descrizione_file(relativo: str, nome: str) -> str:
    """Nome del file come descrizione dell'evento; nelle sottocartelle degli OdL dentro una cartella di
    fase («49_Contab/OdL 02/...», contabilità per OdL dal 19/12/2026) con l'OdL davanti: «OdL 02: SAL 1»."""
    from common.contratti.odl import cartella_odl, numero_da_cartella

    parti = relativo.split("/")
    if len(parti) >= 3 and (n := numero_da_cartella(parti[1])) is not None:
        return f"{cartella_odl(n)}: {nome}"
    return nome


def documenti_cartella(cartella: Path, *, limite: int = LIMITE_FILE) -> tuple[list[Candidato], list[str]]:
    """Candidati dai file della cartella del contratto: quelli nella cartella stessa e quelli
    (anche nelle sottocartelle) delle cartelle di fase con il nome v06 esatto
    (common/fasi_contratti.fase_da_cartella), tranne normativa (02) e archivio (99). Le altre
    sottocartelle non si leggono: la cartella _Lavoro e i contratti applicativi dentro l'accordo
    quadro senza dirlo, quelle con un nome che non è nell'elenco delle fasi (nomi v04/v05 come
    09_Atto, nomi liberi) con un avviso che le elenca (dal 18/12/2026 AURA riconosce solo le fasi v06).
    Data: quella scritta nel nome (affidabilità media) o, in mancanza, la data di modifica del file
    (ripiego dichiarato, affidabilità bassa). Restituisce anche gli avvisi (cartelle fuori elenco,
    file oltre il limite)."""
    candidati: list[Candidato] = []
    avvisi: list[str] = []
    if not cartella.is_dir():
        return candidati, avvisi
    da_leggere: list[tuple[Path, str | None]] = []
    fuori_elenco: list[str] = []
    for voce in sorted(cartella.iterdir(), key=lambda p: p.name.lower()):
        if voce.is_file():
            da_leggere.append((voce, None))
        elif not voce.is_dir() or voce.is_symlink():
            continue
        elif (fase := fase_da_cartella(voce.name)) is not None:
            if fase in FASI_ESCLUSE:
                continue
            for radice, cartelle, file in os.walk(voce):
                cartelle[:] = sorted(c for c in cartelle if not c.startswith("."))
                da_leggere.extend((Path(radice) / f, fase) for f in sorted(file))
        elif cartella_fuori_elenco(voce.name):
            fuori_elenco.append(voce.name)
    if fuori_elenco:
        avvisi.append("Cartelle non nell'elenco delle fasi, non lette: " + ", ".join(fuori_elenco))
    for percorso, fase in da_leggere:
        if _FILE_IGNORATI.search(percorso.name) or percorso.is_symlink():
            continue
        if len(candidati) >= limite:
            avvisi.append(f"La cartella ha più di {limite} documenti: la cronologia mostra solo i primi {limite}")
            break
        relativo = percorso.relative_to(cartella).as_posix()
        tipo = tipo_da_file(fase, percorso.stem)
        trovata = data_da_testo(percorso.stem)
        if trovata is not None:
            data, pezzo = trovata
            fonte = Fonte("file", relativo, "media", data, percorso=relativo, nota=f"data nel nome del file («{pezzo}»)")
        else:
            try:
                data = DataParziale(datetime.fromtimestamp(percorso.stat().st_mtime).date())
            except OSError:
                continue
            fonte = Fonte("file", relativo, "bassa", data, percorso=relativo,
                          nota="data di modifica del file (ripiego: poco affidabile)")  # fmt: skip
        candidati.append(Candidato(tipo, data, _descrizione_file(relativo, percorso.stem), fonte, fase))
    return candidati, avvisi


# --- risultato --------------------------------------------------------------------------------


def costruisci(candidati: list[Candidato], *, soglia_lacune: int = SOGLIA_LACUNE_PREDEFINITA,
               oggi: date | None = None, aperto: bool = False,
               regole: tuple[RegolaScadenza, ...] | None = None) -> dict:
    """Cronologia completa: eventi riconciliati e scadenze indicative (in ordine), lacune,
    conteggi per tipo e riepilogo."""
    oggi = oggi or date.today()
    eventi = unisci(candidati)
    eventi = ordina(eventi + scadenze(eventi, regole))
    buchi = lacune(eventi, soglia_lacune, oggi, aperto=aperto)
    conteggi: dict[str, int] = {}
    for e in eventi:
        conteggi[e.tipo] = conteggi.get(e.tipo, 0) + 1
    return {
        "eventi": [e.come_dict(oggi) for e in eventi],
        "lacune": buchi,
        "tipi": [{"tipo": t, "etichetta": TIPI_EVENTO[t], "conteggio": conteggi[t]} for t in TIPI_EVENTO if t in conteggi],
        "riepilogo": {"eventi": sum(1 for e in eventi if not e.indicativa),
                      "conflitti": sum(1 for e in eventi if e.conflitto), "lacune": len(buchi),
                      "scadenze": sum(1 for e in eventi if e.indicativa),
                      "senza_data_affidabile": sum(1 for e in eventi if e.affidabilita == "bassa" and not e.indicativa)},
        "soglia_lacune": soglia_lacune,
        "oggi": oggi.isoformat(),
        "avvertenza": AVVERTENZA,
    }  # fmt: skip


# --- esportazione -----------------------------------------------------------------------------

INTESTAZIONI = ["Data", "Precisione", "Tipo", "Descrizione", "Fonte", "Affidabilità", "Conflitto", "Note"]


def _fonti_testo(e: dict) -> str:
    return "; ".join(f"{f['etichetta']}" + (f" (data {f['data_testo']})" if f.get("data_testo") else "") for f in e["fonti"])


def righe_esportazione(cronologia: dict) -> list[list[str]]:
    """Una riga per evento e una per lacuna (nella posizione giusta), per CSV e DOCX."""
    prima = {l["prima_di"]: l for l in cronologia["lacune"] if l["prima_di"]}
    righe = []
    for e in cronologia["eventi"]:
        if (l := prima.get(e["id"])) is not None:
            righe.append(["", "", "LACUNA", f"Nessun evento documentato dal {l['dal']} al {l['al']} ({l['giorni']} giorni)",
                          "", "", "", ""])  # fmt: skip
        conflitto = " / ".join(v["data_testo"] for v in e["conflitto"]) if e["conflitto"] else ""
        note = "indicativa: verificare" if e["indicativa"] else ""
        righe.append([e["data_testo"], e["precisione"], e["tipo_etichetta"], e["descrizione"], _fonti_testo(e),
                      e["affidabilita"], conflitto, note])  # fmt: skip
    for l in cronologia["lacune"]:
        if l["fino_a_oggi"]:
            righe.append(["", "", "LACUNA", f"Nessun evento documentato dal {l['dal']} a oggi ({l['giorni']} giorni)",
                          "", "", "", ""])  # fmt: skip
    return righe


def csv_cronologia(cronologia: dict) -> str:
    import csv
    import io

    uscita = io.StringIO()
    w = csv.writer(uscita, delimiter=";")
    w.writerow(INTESTAZIONI)
    w.writerows(righe_esportazione(cronologia))
    return "﻿" + uscita.getvalue()  # BOM: Excel apre l'UTF-8 con gli accenti
