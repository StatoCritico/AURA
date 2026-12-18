"""Citazioni verificate sul testo sorgente (proposta A1, progettazione/mikeoss_citazioni.md).

Le risposte dell'assistente sui documenti citano la fonte con una frase breve copiata dal
testo, in un formato semplice anche per un modello locale:

    [Delibera 45.pdf, parte 3: «il contributo è di 15.000 euro»]

(si accettano anche «§3», «sezione 3», «parti 3-4», le virgolette "…" e “…”, e la forma
senza frase, quella di prima). Qui si estraggono le citazioni dalla risposta e si cerca ogni
frase nel testo del documento citato, con tolleranza crescente:

1. testo identico, a meno degli spazi e delle varianti tipografiche di apostrofi, virgolette
   e trattini → ``verificata``;
2. maiuscole e minuscole diverse → ``verificata_con_tolleranza``;
3. punteggiatura diversa o assente (si confrontano le sole parole) → idem;
4. parole spezzate dal trattino a fine riga nel testo estratto («contri-» a capo «buto»),
   solo se il testo ha davvero un trattino a fine riga → idem.

La frase si cerca prima nella parte citata, poi a cavallo con le parti vicine (una frase
spezzata tra due parti), poi nelle altre parti dello stesso documento: trovata altrove è
``sezione_diversa`` con la parte giusta. Una frase con l'ellissi («…», «...», «[…]») si
spezza nei suoi pezzi, che devono comparire in ordine e vicini; i tentativi sono limitati
(frasi ripetute) e oltre il limite la frase risulta non trovata. Se il testo del documento
non è disponibile la citazione è ``documento_non_leggibile``: mai un esito negativo che il
testo non dimostra.

Il modulo non sa da dove viene il testo: riceve un dizionario doc_id → ``Fonte`` (nome e
parti numerate da 1). Le fonti si costruiscono dai passaggi del RAG (``fonti_da_passaggi``),
dalle parti lette dalle azioni, o da un testo qualsiasi (``Fonte.da_testo``, per esempio i
documenti trovati dalla ricerca). La lettura completa di un documento, quando i passaggi non
bastano, la fa ``verifica_risposta`` con una funzione fornita da chi chiama (al massimo una
lettura per documento, nella stessa richiesta).

Idea e algoritmo ripresi da MikeOSS (backend/src/modules/chat/engine/verifyCitations.ts,
AGPL-3.0), riscritti in Python con espressioni regolari al posto della mappa dei caratteri
normalizzati.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field

log = logging.getLogger("common.citazioni")

VERIFICATA = "verificata"
TOLLERANZA = "verificata_con_tolleranza"
SEZIONE_DIVERSA = "sezione_diversa"
NON_VERIFICATA = "non_verificata"
NON_LEGGIBILE = "documento_non_leggibile"
ESITI = (VERIFICATA, TOLLERANZA, SEZIONE_DIVERSA, NON_VERIFICATA, NON_LEGGIBILE)

MAX_CITAZIONI = 60  # per risposta: oltre restano non verificate
MAX_FRASE = 1000  # caratteri della frase citata (il prompt chiede ~20 parole)
MIN_PAROLE = 2  # una parola sola si trova ovunque: non prova nulla
MAX_PEZZI = 8  # pezzi di una frase con l'ellissi
MAX_DISTANZA = 1500  # caratteri tra un pezzo e il successivo
MAX_TENTATIVI = 64  # ricerche per livello quando i pezzi si ripetono
CONTESTO = 220  # caratteri di contesto prima e dopo l'estratto, per l'app
MAX_ESTRATTO = 2000
SEPARATORE_PARTI = "\n\n"

# --- Riconoscimento delle citazioni nella risposta -------------------------------------------

# Una parentesi quadra con dentro testo o frasi tra virgolette (che possono contenere [ ] ;)
_QUADRA = re.compile(r"\[((?:[^\[\]«»“”\"\n]|«[^»\n]*»|“[^”\n]*”|\"[^\"\n]*\")+)\]")
# Più citazioni nella stessa parentesi, separate da punto e virgola fuori dalle virgolette
_ELEMENTO = re.compile(r"(?:[^;«»“”\"]|«[^»]*»|“[^”]*”|\"[^\"]*\")+")
_CITAZIONE = re.compile(
    r"""\s*(?P<documento>[^\[\]«»“”"\n;]{1,200}?)\s*,\s*
    (?:parte|parti|§+|sez(?:ione|ioni|\.)?)\s*(?P<da>\d{1,4})
    (?:\s*(?:-|–|—|e|a)\s*(?P<a>\d{1,4})(?!\d))?
    (?:\s*[—–-]\s*[^:«»“”"\[\];]{0,150}?)?          # titolo della parte, come nell'apertura del passaggio
    (?:\s*[:,]?\s*(?:«(?P<f1>[^»]*)»|“(?P<f2>[^”]*)”|"(?P<f3>[^"]*)"))?
    \s*""",
    re.VERBOSE | re.IGNORECASE,
)
_ELLISSI = re.compile(r"\[\s*(?:\.{3,}|…)\s*\]|\(\s*(?:\.{3,}|…)\s*\)|\.{3,}|…")
_PAROLA = re.compile(r"\w+")


@dataclass
class Citazione:
    """Una citazione come l'ha scritta il modello."""

    indice: int  # ordine nella risposta, da 0
    marcatore: str  # il testo esatto nella risposta, per sostituirlo con il pulsante nell'app
    documento: str
    sezione: int
    sezione_fine: int | None
    frase: str


def estrai_citazioni(testo: str) -> list[Citazione]:
    """Citazioni nella risposta, nell'ordine. Una parentesi con più citazioni separate da «;»
    dà un marcatore per ciascuna solo se è una citazione sola; altrimenti il marcatore è la
    parentesi intera per la prima e vuoto per le altre (l'app mostra i pulsanti insieme)."""
    citazioni: list[Citazione] = []
    for m in _QUADRA.finditer(testo or ""):
        if m.end() < len(testo) and testo[m.end()] == "(":  # collegamento Markdown [testo](indirizzo)
            continue
        elementi = [e.group(0) for e in _ELEMENTO.finditer(m.group(1))]
        trovate = []
        for e in elementi:
            c = _CITAZIONE.fullmatch(e)
            if c is None or not _PAROLA.search(c.group("documento")):
                trovate = []  # una parte non è una citazione: la parentesi non lo è
                break
            frase = next((c.group(g) for g in ("f1", "f2", "f3") if c.group(g) is not None), "")
            da = int(c.group("da"))
            a = int(c.group("a")) if c.group("a") else None
            trovate.append((c.group("documento").strip(), da, a if a and a > da else None, frase.strip()))
        for i, (documento, da, a, frase) in enumerate(trovate):
            citazioni.append(Citazione(len(citazioni), m.group(0) if i == 0 else "", documento, da, a, frase))
    return citazioni


# --- Testo sorgente ----------------------------------------------------------------------------


@dataclass
class Fonte:
    """Testo di un documento citabile: parti numerate da 1 (come nelle etichette dei prompt).
    ``completa`` se ci sono tutte le parti (non solo i passaggi trovati); ``senza_parti`` se il
    testo non ha parti (documento intero in ``sezioni[1]``: la parte citata non si controlla)."""

    doc_id: str
    nome: str
    sezioni: dict[int, str] = field(default_factory=dict)
    completa: bool = False
    senza_parti: bool = False
    leggibile: bool = True
    _viste: list[_Vista] | None = field(default=None, repr=False, compare=False)

    @classmethod
    def da_testo(cls, doc_id: str, nome: str, testo: str | None) -> Fonte:
        """Documento intero, senza parti (per esempio un risultato della ricerca)."""
        return cls(doc_id, nome, {1: testo} if testo else {}, completa=True, senza_parti=True, leggibile=bool(testo))

    def aggiungi(self, sezioni: dict[int, str], completa: bool = False) -> None:
        for numero, testo in sezioni.items():
            if testo and (numero not in self.sezioni or len(testo) > len(self.sezioni[numero])):
                self.sezioni[numero] = testo
        self.completa = self.completa or completa
        self._viste = None

    def viste(self) -> list[_Vista]:
        """Parti consecutive unite in un testo solo (le frasi a cavallo di due parti), con
        l'inizio di ogni parte per ritrovarla."""
        if self._viste is None:
            self._viste = []
            for numero in sorted(self.sezioni):
                ultima = self._viste[-1] if self._viste else None
                if ultima is None or ultima.parti[-1][0] != numero - 1:
                    ultima = _Vista()
                    self._viste.append(ultima)
                ultima.aggiungi(numero, self.sezioni[numero])
        return self._viste


@dataclass
class _Vista:
    testo: str = ""
    parti: list[tuple[int, int, int]] = field(default_factory=list)  # (numero, inizio, fine)
    _a_capo: bool | None = None

    def aggiungi(self, numero: int, testo: str) -> None:
        if self.testo:
            self.testo += SEPARATORE_PARTI
        inizio = len(self.testo)
        self.testo += testo
        self.parti.append((numero, inizio, len(self.testo)))

    def intervallo(self, prima: int, ultima: int) -> tuple[int, int] | None:
        dentro = [(i, f) for n, i, f in self.parti if prima <= n <= ultima]
        return (dentro[0][0], dentro[-1][1]) if dentro else None

    def parte_di(self, posizione: int) -> int:
        for numero, inizio, fine in self.parti:
            if posizione < fine + len(SEPARATORE_PARTI):
                return numero
        return self.parti[-1][0]

    @property
    def a_capo_spezzato(self) -> bool:
        if self._a_capo is None:
            self._a_capo = bool(_TRATTINO_A_CAPO.search(self.testo))
        return self._a_capo


def fonti_da_passaggi(passaggi: Iterable[dict], fonti: dict[str, Fonte] | None = None) -> dict[str, Fonte]:
    """Fonti dai passaggi della ricerca del RAG (doc_id, file_name, parent_index da 0, content):
    il testo intero di ogni passaggio, anche quando nel prompt è stato troncato."""
    fonti = {} if fonti is None else fonti
    for p in passaggi:
        try:
            doc_id, nome, numero = str(p["doc_id"]), str(p.get("file_name") or ""), int(p["parent_index"]) + 1
        except (KeyError, TypeError, ValueError):
            continue
        fonte = fonti.setdefault(doc_id, Fonte(doc_id, nome))
        fonte.aggiungi({numero: str(p.get("content") or "")})
    return fonti


# --- Ricerca della frase -------------------------------------------------------------------------

# Varianti tipografiche che valgono come lo stesso carattere anche al primo livello
_VARIANTI = {
    "'": "'’‘`´ʼ",
    '"': '"“”«»„',
    "-": "-‐‑‒–—−",
}
_EQUIVALENTI = {c: base for base, varianti in _VARIANTI.items() for c in varianti}
_TRATTINI = "-­‐‑"
_TRATTINO_A_CAPO = re.compile(rf"\w[{_TRATTINI}][ \t]*(?:\r\n|\r|\n)[ \t]*\w")
_SPEZZATURA = rf"(?:[{_TRATTINI}][ \t]*(?:\r\n|\r|\n)[ \t]*)?"

ESATTO, MAIUSCOLE, PUNTEGGIATURA, A_CAPO = range(4)


def _carattere(c: str) -> str:
    base = _EQUIVALENTI.get(c)
    return "[" + re.escape(_VARIANTI[base]) + "]" if base else re.escape(c)


def _modello(pezzo: str, livello: int) -> re.Pattern | None:
    """Espressione regolare del pezzo di frase al livello di tolleranza indicato."""
    if livello in (ESATTO, MAIUSCOLE):
        parole = pezzo.split()
        if not parole:
            return None
        corpo = r"\s+".join("".join(_carattere(c) for c in p) for p in parole)
        # una frase che inizia o finisce con una parola non la prende a metà di un'altra
        inizio = r"(?<!\w)" if re.match(r"\w", pezzo.strip()) else ""
        fine = r"(?!\w)" if re.search(r"\w$", pezzo.strip()) else ""
        return re.compile(inizio + corpo + fine, re.IGNORECASE if livello == MAIUSCOLE else 0)
    parole = _PAROLA.findall(pezzo)
    if not parole:
        return None
    if livello == A_CAPO:  # tra due lettere della stessa parola può esserci «-» e un a capo
        parole = [
            "".join(re.escape(c) + (_SPEZZATURA if c.isalpha() and p[i + 1].isalpha() else "")
                    if i + 1 < len(p) else re.escape(c) for i, c in enumerate(p))
            for p in parole
        ]  # fmt: skip
    else:
        parole = [re.escape(p) for p in parole]
    return re.compile(r"(?<!\w)" + r"[\W_]+".join(parole) + r"(?!\w)", re.IGNORECASE)


def pezzi_della_frase(frase: str) -> list[str]:
    """La frase divisa all'ellissi; i pezzi senza lettere né cifre si scartano."""
    return [p.strip() for p in _ELLISSI.split(frase) if _PAROLA.search(p)]


@dataclass
class _Trovata:
    livello: int
    inizio: int
    fine: int


class _Cercatore:
    """Ricerca di una frase in un testo, con le espressioni compilate una volta per richiesta."""

    def __init__(self):
        self._modelli: dict[tuple[str, int], re.Pattern | None] = {}

    def modello(self, pezzo: str, livello: int) -> re.Pattern | None:
        chiave = (pezzo, livello)
        if chiave not in self._modelli:
            self._modelli[chiave] = _modello(pezzo, livello)
        return self._modelli[chiave]

    def cerca(self, vista: _Vista, pezzi: list[str], da: int = 0, a: int | None = None,
              tocca: tuple[int, int] | None = None) -> _Trovata | None:  # fmt: skip
        """Prima occorrenza dei pezzi in ordine e vicini, al livello più basso possibile.
        `da`/`a` limitano il testo; `tocca` chiede che il risultato si sovrapponga a quel
        tratto (la parte citata) quando si cerca a cavallo con le parti vicine."""
        testo = vista.testo if a is None else vista.testo[:a]
        livelli = [ESATTO, MAIUSCOLE, PUNTEGGIATURA] + ([A_CAPO] if vista.a_capo_spezzato else [])
        for livello in livelli:
            modelli = [self.modello(p, livello) for p in pezzi]
            if any(m is None for m in modelli):
                continue
            trovata = _catena(testo, modelli, da, tocca)
            if trovata:
                return _Trovata(livello, trovata[0], trovata[1])
        return None


def _catena(testo: str, modelli: list[re.Pattern], da: int, tocca: tuple[int, int] | None) -> tuple[int, int] | None:
    """Pezzi in ordine, ciascuno entro MAX_DISTANZA dal precedente; si ritenta dalle occorrenze
    successive (frasi ripetute) fino a MAX_TENTATIVI, poi la frase risulta non trovata."""
    tentativi = 0

    def cerca(i: int, posizione: int, fine_precedente: int | None) -> int | None:
        nonlocal tentativi
        while tentativi < MAX_TENTATIVI:
            tentativi += 1
            m = modelli[i].search(testo, posizione)
            if m is None:
                return None
            if fine_precedente is not None and m.start() - fine_precedente > MAX_DISTANZA:
                return None
            if i + 1 == len(modelli):
                return m.end()
            fine = cerca(i + 1, m.end(), m.end())
            if fine is not None:
                return fine
            posizione = m.start() + 1
        return None

    posizione = da
    while tentativi < MAX_TENTATIVI:
        tentativi += 1
        primo = modelli[0].search(testo, posizione)
        if primo is None:
            return None
        fine = primo.end() if len(modelli) == 1 else cerca(1, primo.end(), primo.end())
        if fine is not None and (tocca is None or (primo.start() < tocca[1] and fine > tocca[0])):
            return primo.start(), fine
        posizione = primo.start() + 1
    return None


# --- Verifica ------------------------------------------------------------------------------------


def _chiave_nome(nome: str) -> str:
    return " ".join(unicodedata.normalize("NFC", nome).casefold().split())


def _senza_estensione(nome: str) -> str:
    return re.sub(r"\.[a-z0-9]{2,5}$", "", nome)


class Verificatore:
    """Verifica le citazioni sulle fonti di una richiesta (cache delle espressioni e delle
    viste condivisa tra le citazioni)."""

    def __init__(self, fonti: dict[str, Fonte]):
        self.fonti = fonti
        self.cercatore = _Cercatore()

    def documenti(self, nome: str) -> list[Fonte]:
        """Fonti con quel nome: identico a meno di maiuscole e spazi, poi senza estensione."""
        chiave = _chiave_nome(nome)
        uguali = [f for f in self.fonti.values() if _chiave_nome(f.nome) == chiave]
        if uguali:
            return uguali
        chiave = _senza_estensione(chiave)
        return [f for f in self.fonti.values() if _senza_estensione(_chiave_nome(f.nome)) == chiave]

    def verifica(self, c: Citazione) -> dict:
        """Esito della citazione. ``definitivo`` (solo interno) è falso quando l'esito potrebbe
        cambiare leggendo il documento intero."""
        r = {
            "indice": c.indice, "marcatore": c.marcatore, "documento": c.documento, "doc_id": None,
            "sezione": c.sezione, "sezione_fine": c.sezione_fine, "frase": c.frase,
            "esito": NON_VERIFICATA, "sezione_trovata": None, "estratto": "", "prima": "", "dopo": "",
            "motivo": "", "definitivo": True,
        }  # fmt: skip
        if c.indice >= MAX_CITAZIONI:
            return {**r, "motivo": "Troppe citazioni nella risposta: questa non è stata verificata"}
        candidati = self.documenti(c.documento)
        if not candidati:
            return {**r, "motivo": "Il documento citato non è tra quelli consultati per la risposta"}
        r["doc_id"] = candidati[0].doc_id
        leggibili = [f for f in candidati if f.leggibile and f.sezioni]
        frase = unicodedata.normalize("NFC", c.frase)
        pezzi = pezzi_della_frase(frase)
        if not frase:
            r["motivo"] = "La citazione non riporta la frase del documento: non si può verificare"
            for f in leggibili:
                if c.sezione in f.sezioni:
                    r["dopo"] = f.sezioni[c.sezione][: CONTESTO * 2]
                    break
            return r
        if len(frase) > MAX_FRASE or len(pezzi) > MAX_PEZZI:
            return {**r, "motivo": "Frase citata troppo lunga per la verifica"}
        if sum(len(_PAROLA.findall(p)) for p in pezzi) < MIN_PAROLE:
            return {**r, "motivo": "Frase citata troppo breve per la verifica"}
        if not leggibili:
            return {**r, "esito": NON_LEGGIBILE, "definitivo": all(f.completa or not f.leggibile for f in candidati),
                    "motivo": "Il testo del documento non è disponibile: la citazione non è stata verificata"}  # fmt: skip
        migliore = None
        for fonte in leggibili:
            esito = self._nella_fonte(fonte, c, pezzi)
            if esito and (migliore is None or _ordine(esito) < _ordine(migliore)):
                migliore = esito
            if migliore and migliore["esito"] in (VERIFICATA, TOLLERANZA):
                break
        if migliore:
            definitivo = migliore["esito"] != SEZIONE_DIVERSA or all(
                fonte.completa or fonte.senza_parti or _parti_note(fonte, c) for fonte in leggibili)
            return {**r, **migliore, "definitivo": definitivo}
        completo = all(f.completa for f in leggibili) and len(leggibili) == len(candidati)
        return {**r, "doc_id": leggibili[0].doc_id, "definitivo": completo,
                "motivo": "La frase non compare nel testo del documento" if completo
                else "La frase non compare nei passaggi consultati"}  # fmt: skip

    def _nella_fonte(self, fonte: Fonte, c: Citazione, pezzi: list[str]) -> dict | None:
        ultima = c.sezione_fine or c.sezione
        viste = fonte.viste()
        if fonte.senza_parti:
            trovata = self.cercatore.cerca(viste[0], pezzi)
            return _risultato(fonte, viste[0], trovata, VERIFICATA, None) if trovata else None
        # 1. nella parte citata (o nell'intervallo), 2. a cavallo con le parti vicine
        for vista in viste:
            tratto = vista.intervallo(c.sezione, ultima)
            if tratto is None:
                continue
            trovata = self.cercatore.cerca(vista, pezzi, da=tratto[0], a=tratto[1])
            if trovata is None:
                vicine = vista.intervallo(c.sezione - 1, ultima + 1)
                trovata = self.cercatore.cerca(vista, pezzi, da=vicine[0], a=vicine[1], tocca=tratto)
            if trovata:
                return _risultato(fonte, vista, trovata, None, None)
        # 3. nelle altre parti dello stesso documento
        for vista in viste:
            trovata = self.cercatore.cerca(vista, pezzi)
            if trovata:
                parte = vista.parte_di(trovata.inizio)
                if c.sezione <= parte <= ultima:  # (non dovrebbe succedere: già cercata sopra)
                    return _risultato(fonte, vista, trovata, None, None)
                return _risultato(fonte, vista, trovata, SEZIONE_DIVERSA, parte)
        return None


def _parti_note(fonte: Fonte, c: Citazione) -> bool:
    return all(n in fonte.sezioni for n in range(c.sezione, (c.sezione_fine or c.sezione) + 1))


def _ordine(r: dict) -> int:
    return (VERIFICATA, TOLLERANZA, SEZIONE_DIVERSA).index(r["esito"])


def _risultato(fonte: Fonte, vista: _Vista, t: _Trovata, esito: str | None, parte: int | None) -> dict:
    testo = vista.testo
    if esito is None:
        esito = VERIFICATA if t.livello == ESATTO else TOLLERANZA
    trovata = vista.parte_di(t.inizio)
    # il contesto per l'app resta nelle parti dove sta la frase
    inizio_parte = next(i for n, i, _ in vista.parti if n == trovata)
    fine_parte = next(f for n, _, f in vista.parti if n == vista.parte_di(max(t.inizio, t.fine - 1)))
    estratto = testo[t.inizio: t.fine]
    if len(estratto) > MAX_ESTRATTO:
        estratto = estratto[:MAX_ESTRATTO] + " […]"
    return {
        "doc_id": fonte.doc_id,
        "esito": esito,
        "sezione_trovata": parte if parte is not None else (None if fonte.senza_parti else trovata),
        "estratto": estratto,
        "prima": testo[max(inizio_parte, t.inizio - CONTESTO): t.inizio],
        "dopo": testo[t.fine: min(fine_parte, t.fine + CONTESTO)],
        "motivo": f"Frase trovata nella parte {parte}, non in quella citata" if esito == SEZIONE_DIVERSA
        else _DIFFERENZE[t.livello],
    }


_DIFFERENZE = {
    ESATTO: "",
    MAIUSCOLE: "Frase trovata con maiuscole o minuscole diverse",
    PUNTEGGIATURA: "Frase trovata con punteggiatura o maiuscole diverse",
    A_CAPO: "Frase trovata con parole spezzate dal trattino a fine riga",
}


def _pubblico(r: dict) -> dict:
    return {k: v for k, v in r.items() if k != "definitivo"}


def verifica_citazioni(testo: str, fonti: dict[str, Fonte]) -> list[dict]:
    """Citazioni della risposta con l'esito, usando solo le fonti date (nessuna lettura)."""
    v = Verificatore(fonti)
    return [_pubblico(v.verifica(c)) for c in estrai_citazioni(testo)]


# doc_id -> parti del documento (numerate da 1), oppure (parti, completo) se la lettura può
# essersi fermata prima della fine; None o un'eccezione se il documento non si legge
Lettore = Callable[[str], Awaitable["dict[int, str] | tuple[dict[int, str], bool] | None"]]


async def verifica_risposta(testo: str, fonti: dict[str, Fonte], leggi: Lettore | None = None,
                            max_letture: int = 10) -> list[dict]:  # fmt: skip
    """Come ``verifica_citazioni``, ma se un esito potrebbe cambiare con il documento intero
    (parte citata non tra i passaggi, frase non trovata nei passaggi) legge il documento con
    ``leggi(doc_id)`` – una volta per documento e al massimo ``max_letture`` documenti – e
    ripete la verifica. Se la lettura non riesce, le citazioni ancora in dubbio diventano
    ``documento_non_leggibile`` (non «non verificata»: il testo non lo dimostra)."""
    citazioni = estrai_citazioni(testo)
    if not citazioni:
        return []
    v = Verificatore(fonti)
    risultati = [v.verifica(c) for c in citazioni]
    da_leggere = list(dict.fromkeys(r["doc_id"] for r in risultati if not r["definitivo"] and r["doc_id"]))
    if leggi is None or not da_leggere:
        return [_pubblico(r) for r in risultati]
    non_letti = set()
    for doc_id in da_leggere[:max_letture]:
        fonte = fonti[doc_id]
        completo = True
        try:
            sezioni = await leggi(doc_id)
        except Exception as e:  # noqa: BLE001 - qualunque errore: documento non leggibile ora
            log.warning("Citazioni: lettura del documento %s non riuscita: %s", doc_id, e)
            sezioni = None
        if isinstance(sezioni, tuple):
            sezioni, completo = sezioni
        if sezioni:
            fonte.aggiungi(sezioni, completa=completo)
            if not completo:
                non_letti.add(doc_id)
        else:
            non_letti.add(doc_id)
    v = Verificatore(fonti)
    finali = []
    for c, r in zip(citazioni, risultati, strict=True):
        if not r["definitivo"]:
            r = v.verifica(c)
            if not r["definitivo"] and r["doc_id"] in non_letti and r["esito"] == NON_VERIFICATA:
                r = {**r, "esito": NON_LEGGIBILE,
                     "motivo": "Il documento non si è potuto leggere per intero: la citazione non è stata verificata"}  # fmt: skip
        finali.append(_pubblico(r))
    return finali


# --- Lettura delle parti dal RAG -----------------------------------------------------------------

SEZIONI_PER_RICHIESTA = 50  # massimo della lettura in ordine del RAG
MAX_SEZIONI_LETTURA = 400  # oltre il documento resta letto in parte


def lettore_rag(rag, sessione: str, max_sezioni: int = MAX_SEZIONI_LETTURA) -> Lettore:
    """Funzione che legge tutte le parti di un documento della sessione del RAG (lettura in
    ordine, a pagine di 50 come le azioni). Gli errori passano a ``verifica_risposta``."""

    async def leggi(doc_id: str) -> tuple[dict[int, str], bool]:
        sezioni: dict[int, str] = {}
        da = 0
        while len(sezioni) < max_sezioni:
            r = await rag.sezioni(sessione, doc_id, da, SEZIONI_PER_RICHIESTA)
            pagina = r.get("sections") or []
            for s in pagina:
                sezioni[int(s["index"]) + 1] = str(s.get("content") or "")
            if len(pagina) < SEZIONI_PER_RICHIESTA:
                return sezioni, True
            da = int(pagina[-1]["index"]) + 1
        return sezioni, False  # documento molto lungo: letto in parte

    return leggi


# --- Ganci per l'assistente ----------------------------------------------------------------------


async def citazioni_della_risposta(testo: str, passaggi: Iterable[dict] = (), rag=None, sessione: str | None = None,
                                   altre_fonti: dict[str, Fonte] | None = None) -> list[dict]:  # fmt: skip
    """Citazioni di una risposta dell'assistente verificate sui passaggi del RAG (e su
    ``altre_fonti``, per esempio i documenti trovati dalla ricerca); se non bastano, sulle parti
    del documento lette dalla sessione del RAG. Non fallisce mai: in caso di errore imprevisto
    restituisce l'elenco vuoto (la risposta resta senza verifica, come prima)."""
    try:
        fonti = dict(altre_fonti or {})
        fonti_da_passaggi(passaggi, fonti)
        leggi = lettore_rag(rag, sessione) if rag is not None and sessione else None
        return await verifica_risposta(testo, fonti, leggi)
    except Exception:  # noqa: BLE001 - la verifica non deve far perdere la risposta
        log.exception("Citazioni: verifica non riuscita")
        return []


# --- Assistente specialistico: etichette delle fonti ([N1], [D1], [R1], [W1]) -----------------------

_ETICHETTA_BLOCCO = re.compile(r"^<<< \[([NDRW]\d{1,3})\] (.*?) >>>$", re.MULTILINE)
_ETICHETTA_RISPOSTA = re.compile(r"\[([NDRW]\d{1,3})\]")
UFFICIALI = ("N", "D")  # norme e documenti ufficiali (sentenze, pareri, regole tecniche); R = RAG, W = web
MAX_ESTRATTO_FONTE = 600


def _passaggi_dei_blocchi(blocchi: Iterable[str]) -> dict[str, tuple[str, str]]:
    """{etichetta: (intestazione, testo)} dei passaggi dati al modello (common/specialistica/contesto.py)."""
    trovate: dict[str, tuple[str, str]] = {}
    for b in blocchi or []:
        m = _ETICHETTA_BLOCCO.match(b or "")
        if m and m.group(1) not in trovate:
            corpo = (b[m.end():]).strip().removesuffix("<<< fine >>>").strip()
            trovate[m.group(1)] = (m.group(2).strip(), corpo)
    return trovate


def etichette_dei_blocchi(blocchi: Iterable[str]) -> dict[str, str]:
    """{etichetta: intestazione} dei passaggi dati al modello."""
    return {e: v[0] for e, v in _passaggi_dei_blocchi(blocchi).items()}


def con_fonti_ufficiali(blocchi: Iterable[str]) -> bool:
    """True se tra i passaggi c'è almeno una norma o un documento ufficiale ([N…] o [D…])."""
    return any(e.startswith(UFFICIALI) for e in etichette_dei_blocchi(blocchi))


def verifica_etichette(testo: str, blocchi: Iterable[str]) -> list[dict]:
    """Le etichette citate nella risposta dello specialistico, nell'ordine in cui compaiono (una volta
    ciascuna): esito «presente» con l'intestazione del passaggio (estremi della fonte), o «inesistente»
    se il modello cita un'etichetta che non era tra i passaggi ricevuti (fonte inventata)."""
    note = etichette_dei_blocchi(blocchi)
    viste: list[dict] = []
    for m in _ETICHETTA_RISPOSTA.finditer(testo or ""):
        e = m.group(1)
        if any(v["etichetta"] == e for v in viste):
            continue
        viste.append({"etichetta": e, "esito": "presente" if e in note else "inesistente", "fonte": note.get(e)})
    return viste


def citazioni_delle_etichette(testo: str, blocchi: Iterable[str], citazioni: list[dict] | None = None) -> list[dict]:
    """Le citazioni da mostrare come pulsanti nell'app (campo `citazioni`): quelle dei documenti della
    sessione (`citazioni`, A1) più una per ogni etichetta [N1]… scritta nella risposta, con esito
    «fonte_presente» (estremi e inizio del passaggio ricevuto) o «fonte_inesistente», nell'ordine del
    testo e con indici progressivi (l'app sostituisce i marcatori uno dopo l'altro)."""
    passaggi = _passaggi_dei_blocchi(blocchi)
    voci: list[tuple[float, dict]] = []
    da = 0
    ultima = -1.0
    for c in citazioni or []:  # già nell'ordine del testo; senza marcatore = stessa parentesi della precedente
        if c.get("marcatore"):
            i = (testo or "").find(c["marcatore"], da)
            if i >= 0:
                da = i + len(c["marcatore"])
                ultima = float(i)
        voci.append((ultima + 0.001 * (len(voci) + 1) if not c.get("marcatore") else ultima, dict(c)))
    for m in _ETICHETTA_RISPOSTA.finditer(testo or ""):
        e = m.group(1)
        intestazione, corpo = passaggi.get(e, ("", ""))
        presente = e in passaggi
        voci.append((float(m.start()), {
            "marcatore": m.group(0), "etichetta": e, "documento": intestazione or f"Fonte {m.group(0)}",
            "sezione": 0, "sezione_fine": None, "frase": "",
            "esito": "fonte_presente" if presente else "fonte_inesistente",
            "sezione_trovata": None,
            "estratto": "", "prima": "", "dopo": corpo[:MAX_ESTRATTO_FONTE],
            "motivo": ("Passaggio ricevuto dall'assistente insieme alla domanda" if presente else
                       "Questa etichetta non era tra le fonti ricevute: la fonte potrebbe essere inventata"),
        }))
    voci.sort(key=lambda v: v[0])
    risultato = []
    for n, (_pos, c) in enumerate(voci):
        c["indice"] = n
        risultato.append(c)
    return risultato
