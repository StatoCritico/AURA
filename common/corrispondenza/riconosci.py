r"""Riconosce la corrispondenza tra i documenti di un contratto. Modulo puro: niente database, disco né rete.

`analizza` legge un documento (nome, cartella di fase, inizio del testo, intestazioni se è un'e-mail) e dice se è
corrispondenza, il verso (E ingresso, U uscita, None non riconosciuto), la data con la sua fonte, il protocollo,
l'oggetto, il corrispondente e i protocolli citati. `raggruppa` riunisce i file dello stesso scambio (stesso
protocollo, o stesso nome con formato diverso: .docx, .pdf, .pdf.p7m).

Regola: ciò che non si riconosce resta vuoto e «da verificare», mai indovinato. La data di modifica del file è
l'ultimo ripiego e si dichiara.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import PurePosixPath
from typing import Any

from common.contratti.cronologia import DataParziale, data_da_testo

VERSIONE = 1  # si aumenta quando cambiano le regole: il worker rilegge tutti i documenti

ENTRATA, USCITA, INTERNA = "E", "U", "I"
INIZIO_TESTO = 6000  # caratteri letti dal documento: segnatura, intestazione, oggetto

# fonte della data, dalla più affidabile
F_PROTOCOLLO, F_EMAIL, F_NOME, F_TESTO, F_FILE = "protocollo", "email", "nome", "testo", "file"
FONTI = (F_PROTOCOLLO, F_EMAIL, F_NOME, F_TESTO, F_FILE)

# fasi v06 fatte di corrispondenza: 00_Corrisp, 08_Invito, 10_Quesiti, 21_Soccorso, 26_Accesso_Atti
FASI_CORRISPONDENZA = frozenset({"00", "08", "10", "21", "26"})
FASI_ESCLUSE = frozenset({"02", "99"})  # normativa e archivio delle versioni superate
FORMATI_EMAIL = frozenset({"eml", "msg"})

_ZERO = re.compile(r"[\u200b\ufeff\xad]")


def norma(testo: str | None) -> str:
    """Minuscolo, senza accenti, spazi semplici, «Azienda USL»/«A.U.S.L.»/... sempre «ausl»."""
    t = unicodedata.normalize("NFKD", _ZERO.sub("", testo or "").replace("’", "'"))
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold()
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\b(?:azienda\s+)?unita\s+sanitaria\s+locale\b|\bazienda\s+(?:u\.?\s?s\.?\s?l\.?)(?![a-z])|\ba\.\s?u\.\s?s\.\s?l\.?",
               "ausl", t)  # fmt: skip
    return re.sub(r"\bazienda ausl\b", "ausl", t)


# --------------------------------------------------------------------------- chi è l'ente

@dataclass
class Contesto:
    """Ciò che serve a capire il verso: nomi e domini di posta dell'ente, operatore del contratto."""

    nome_ente: str = ""
    domini: tuple[str, ...] = ()  # domini di posta dell'ente ("ausl.example.it": vale anche per pec.ausl.example.it)
    operatore: str | None = None
    email_operatore: tuple[str, ...] = ()

    def __post_init__(self):
        n = norma(self.nome_ente)
        if m := re.match(r"ausl\b.*?(\w{4,})$", n):
            self._ente = re.compile(r"\bausl\b(?:\W+\w+){0,3}?\W+" + re.escape(m.group(1)) + r"\b")
        else:
            self._ente = re.compile(r"\b" + re.escape(n) + r"\b") if len(n) >= 5 else None
        parole = [p for p in re.findall(r"\w{3,}", norma(self.operatore)) if p not in _FORME]
        self._operatore = re.compile(r"\b" + r"\W+(?:\w{1,3}\W+)?".join(map(re.escape, parole[:3])) + r"\b") if parole else None

    def ente_in(self, t: str) -> bool:
        return bool(self._ente and self._ente.search(t))

    def operatore_in(self, t: str) -> bool:
        return bool(self._operatore and self._operatore.search(t))

    def e_dell_ente(self, indirizzo: str | None) -> bool:
        dominio = (indirizzo or "").rpartition("@")[2].lower().strip("> ")
        return bool(dominio) and any(dominio == d or dominio.endswith("." + d) for d in self.domini)


_FORME = {"srl", "spa", "snc", "sas", "scarl", "soc", "coop", "societa", "ditta", "impresa", "studio", "ing", "arch", "geom", "dott", "the",
          "srls", "consorzio", "unipersonale", "tecnico", "associato"}  # fmt: skip


# --------------------------------------------------------------------------- protocollo

@dataclass(frozen=True)
class Protocollo:
    numero: int
    anno: int | None = None
    data: date | None = None
    verso: str | None = None

    def come_dict(self) -> dict[str, Any]:
        return {"numero": self.numero, "anno": self.anno, "data": self.data.isoformat() if self.data else None}


_DATA = r"(?:0?[1-9]|[12]\d|3[01])[/.\-](?:0?[1-9]|1[0-2])[/.\-](?:(?:19|20)\d\d|\d\d)(?!\d)"
_RE_PROTOCOLLO = re.compile(
    r"(?<![a-z])(?:prot(?:ocollo|\.|(?![a-z]))|p\.\s?g\.|pg(?=[\s./:]*\d))"
    r"(?:\s*(?:gen(?:erale|\.)?|informatico|aziendale|int(?:erno|\.)?|uscita|entrata|arrivo|partenza))?"
    r"\s*(?:n(?:\.|°|º|r\.?|um\.?|umero|o)?(?![a-z]))?\s*[:.]?\s*/?\s*"
    r"(?:(?P<a1>(?:19|20)\d\d)\s?[/\-_ ]\s?(?P<n1>\d{3,8})(?:\s?[/\-]\s?(?P<v1>[apeui])(?![a-z]))?"
    rf"|(?!{_DATA})(?P<n2>\d{{1,8}})(?!\d)"
    r"(?:\s?/\s?(?P<a2>(?:19|20)\d\d|\d\d)(?!\d|\s?[/.\-]\s?\d))?(?:\s?[/\-]\s?(?P<v2>[apeui])(?![a-z]))?)"
    rf"(?:\s*(?:,|-|–)?\s*(?:del(?:l')?|in data|data|d\.d\.)?\s*:?\s*(?P<d>{_DATA}))?",
    re.I,
)
# parole prima del numero: è un protocollo citato, non quello del documento
_CITATO = re.compile(r"(?:\bvs\b|\bvostr\w*|\brif\w*|riscontro|rispost\w|seguito|\bnota\b|\bpec\b|lettera|comunicazion\w|richiest\w|offert\w|"
                     r"determin\w*|deliber\w*|trasmess\w|acquisit\w|registrat\w|precedent\w|agli atti|assunt\w)[^.;\n]{0,45}$")  # fmt: skip
_VERSI = {"a": ENTRATA, "e": ENTRATA, "p": USCITA, "u": USCITA, "i": INTERNA}


def _data_numerica(t: str | None) -> date | None:
    if not t:
        return None
    g, m, a = (int(x) for x in re.split(r"[/.\-]", t))
    try:
        return date(a + 2000 if a < 100 else a, m, g)
    except ValueError:
        return None


def protocolli(testo: str, *, nel_nome: bool = False) -> tuple[list[Protocollo], list[Protocollo]]:
    """(protocolli del documento, protocolli citati). Nel testo il protocollo del documento sta all'inizio."""
    t = norma(testo)
    propri: list[Protocollo] = []
    citati: list[Protocollo] = []
    for m in _RE_PROTOCOLLO.finditer(t):
        numero = int(m["n1"] or m["n2"])
        d = _data_numerica(m["d"])
        anno = int(m["a1"] or m["a2"] or 0) or None
        if anno is not None and anno < 100:
            anno += 2000
        if not numero or (anno and not 1990 <= anno <= date.today().year + 1):
            continue
        p = Protocollo(numero, anno or (d.year if d else None), d, _VERSI.get((m["v1"] or m["v2"] or "").lower()))
        citato = not nel_nome and (m.start() > 2000 or _CITATO.search(t[max(0, m.start() - 80):m.start()]))
        elenco = citati if citato else propri
        if all((p.numero, p.anno) != (x.numero, x.anno) for x in elenco):
            elenco.append(p)
    chiavi = {(p.numero, p.anno) for p in propri}
    return propri, [p for p in citati if (p.numero, p.anno) not in chiavi]


# --------------------------------------------------------------------------- analisi di un documento

@dataclass
class Messaggio:
    """Intestazioni di un'e-mail (common/corrispondenza/messaggi.py)."""

    mittente: str | None = None
    nome_mittente: str | None = None
    destinatari: list[str] = field(default_factory=list)
    oggetto: str | None = None
    data: datetime | None = None
    testo: str = ""
    allegati: list[str] = field(default_factory=list)
    ricevuta: bool = False  # ricevuta PEC di accettazione o consegna


@dataclass
class Analisi:
    corrispondenza: bool = False
    verso: str | None = None
    data: str | None = None  # ISO, con la sola parte nota (2025-04)
    fonte_data: str | None = None
    numero: int | None = None
    anno: int | None = None
    oggetto: str | None = None
    corrispondente: str | None = None
    citati: list[dict[str, Any]] = field(default_factory=list)
    ricevuta: bool = False
    email: bool = False

    def come_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v not in (None, [], False)}

    @classmethod
    def da_dict(cls, d: dict[str, Any] | None) -> Analisi:
        return cls(**{k: v for k, v in (d or {}).items() if k in cls.__dataclass_fields__})


_NOME_CORRISPONDENZA = re.compile(
    r"\bpec\b|\be ?mail\b|\bmail\b|\blettera\b(?! contratt| di incarico| d'incarico| commerciale)|\bnota\b(?! spes| di credito| credito)|\bcomunicazion|"
    r"\bsollecit|\bdiffid|\briscontr|\brispost|\btrasmission|\binvito\b|\bconvocazion|\bpreavvis|\bcontestazion|\bcorrisp|"
    r"\brichiesta (?!offerta economica)|\bosservazion|\bquesit|\bchiariment")  # fmt: skip
_ENTRATA = re.compile(r"\b(?:in )?(?:ingresso|arrivo|entrata|ricevut[aoe]|in arrivo|pervenut[aoe])\b|\bda (?:ditta|impresa|operatore)\b")
_USCITA = re.compile(r"\b(?:in )?(?:uscita|partenza|inviat[aoe]|spedit[aoe]|trasmess[aoe])\b|\b(?:a|alla) (?:ditta|impresa|operatore)\b")
_DESTINATARIO = re.compile(r"\bspett\.? ?(?:le|li|\.mo|abile|abili)?\b|\begr(?:egio|egi|\.)|\bgent(?:ile|ili|\.mo|\.ma|\.le|\.)|\balla c\. ?a\.|"
                           r"\b(?:all'|alla |a )attenzione\b|\balla ditta\b|\balla societa\b|\ball'impresa\b|\ball'operatore\b|\ball'ausl\b|\bdestinatari\w?:")  # fmt: skip
_OGGETTO = re.compile(r"^[ \t>*_#|]*ogg(?:etto|\.)[ \t*_]*[:\-–.][ \t*_]*(?P<o>.+(?:\n(?![ \t]*\n)[^\n]+){0,3})", re.I | re.M)
_FINE_OGGETTO = re.compile(r"\n[ \t>*_#|]*(?:spett|egr|gent|con (?:la|riferimento)|in (?:riferimento|relazione|riscontro|merito)|si (?:comunica|trasmette|invia)|"
                           r"visto|premesso|vista|il sottoscritto|la sottoscritta|buongiorno|cig\b|prot|facendo|a seguito|la presente|come da|data)", re.I)  # fmt: skip
_LUOGO_DATA = re.compile(r"(?:^|\n)[ \t>*_#|]*(?:data[ \t]*:?|[A-ZÀ-Ý][\w'À-ÿ .]{2,30}?,?)[ \t]*(?:l[iìí]'?|il|addì)?[ \t]*,?[ \t]*"
                         rf"(?P<d>{_DATA}|\d{{1,2}}°?[ \t]+[a-z]{{3,9}}[ \t]+(?:19|20)\d\d)", re.I)  # fmt: skip


def _pulita(s: str | None, massimo: int = 500) -> str | None:
    s = re.sub(r"[*_#|]{1,3}", " ", s or "")
    s = re.sub(r"\s+", " ", s).strip(" :-–\t").lstrip(".")
    s = re.sub(r"(?<!\.\w)\.$", "", s)  # il punto finale sì, quello di «S.r.l.» no
    return s[:massimo] or None


def base_nome(nome: str) -> str:
    """Nome senza estensioni né segni della firma: «Lettera_signed.pdf.p7m» e «Lettera.docx» → «lettera»."""
    n = nome
    while (s := PurePosixPath(n).suffix) and re.fullmatch(r"\.(?:p7m|pdf|docx?|odt|rtf|eml|msg|txt|xlsx?|ods|zip|tsd|m7m|jpe?g|png|tiff?)", s, re.I):
        n = n[: -len(s)]
    n = re.sub(r"[ _\-.(]*(?:signed|firmat[oa]|sign|f\.to|firma digitale)\)?$", "", n, flags=re.I)
    return re.sub(r"[\s_]+", " ", n).strip().lower()


def _oggetto(testo: str) -> str | None:
    m = _OGGETTO.search(testo[:INIZIO_TESTO])
    if not m:
        return None
    o = m["o"]
    if f := _FINE_OGGETTO.search(o):
        o = o[: f.start()]
    return _pulita(o)


def _oggetto_da_nome(nome: str) -> str | None:
    n = _RE_PROTOCOLLO.sub(" ", re.sub(r"_+", " ", base_nome(nome)))
    n = re.sub(rf"\b(?:{_DATA}|(?:19|20)\d\d[-.]\d\d[-.]\d\d|(?:19|20)\d{{6}})", " ", n)
    n = _pulita(n)
    return n[:1].upper() + n[1:] if n else None


def _destinatario(testo: str) -> str | None:
    """Prima riga utile dopo «Spett.le», «Egr.», «Alla ditta»."""
    m = re.search(r"(?:^|\n)[ \t>*_#|]*(?:spett\.?[ ]?(?:le|li|abile)?|egr(?:egio|\.)|gent(?:ile|\.mo|\.ma|\.)|alla ditta|alla società|all[’']impresa)[ \t]*\.?(?P<r>[^\n]*(?:\n+[^\n]+)?)",
                  testo[:3000], re.I)  # fmt: skip
    if not m:
        return None
    for riga in m["r"].split("\n"):
        if re.match(r"[\s*_#|]*(?:oggetto|ogg\.|rif\.|prot|data)\b", riga, re.I):
            return None  # il nome manca e la lettera va avanti
        r = _pulita(re.sub(r"^(?:ditta|impresa|società)\b[\s:]*", "", riga.strip(" *_#|"), flags=re.I), 200)
        if r and len(r) > 2:
            return r
    return None


def _verso_testo(testo: str, c: Contesto) -> str | None:
    t = norma(testo[:3500])
    m = _DESTINATARIO.search(t)
    prima, dopo = (t[: m.start()], t[m.start(): m.start() + 260]) if m else (t[:500], "")
    if m:
        if c.ente_in(dopo):
            return ENTRATA if not c.operatore_in(dopo) else None
        if c.operatore_in(dopo) or c.ente_in(prima):
            return USCITA
    if c.operatore_in(prima) and not c.ente_in(prima):
        return ENTRATA
    return None


def _verso_nome(nome: str, cartelle: str) -> str | None:
    for t in (norma(re.sub(r"[_\-]+", " ", base_nome(nome))), norma(re.sub(r"[_\-]+", " ", cartelle))):
        e, u = bool(_ENTRATA.search(t)), bool(_USCITA.search(t))
        if e != u:
            return ENTRATA if e else USCITA
    return None


def analizza(percorso: str, testo: str | None, contesto: Contesto, *, fase: str | None = None, mtime: int | None = None,
             messaggio: Messaggio | None = None) -> Analisi:  # fmt: skip
    """[percorso] del file (con le cartelle dopo quella del contratto, se note); [mtime] in millisecondi."""
    p = PurePosixPath(percorso)
    nome, cartelle = p.name, " ".join(p.parts[-3:-1])
    codice_fase = (fase or "")[:2]
    a = Analisi(email=messaggio is not None)
    if codice_fase in FASI_ESCLUSE:
        return a
    testo = (testo or "")[:INIZIO_TESTO]
    nome_leggibile = re.sub(r"_+", " ", base_nome(nome))
    del_nome, _ = protocolli(nome_leggibile, nel_nome=True)
    del_testo, citati = protocolli(testo or (messaggio.testo[:INIZIO_TESTO] if messaggio else ""))
    if messaggio is not None:  # i protocolli scritti in un'e-mail sono citati, il suo è nel nome del file
        citati, del_testo = del_testo + citati, []
        in_oggetto, _ = protocolli(messaggio.oggetto or "", nel_nome=True)
        citati = in_oggetto + citati
    nome_dice = bool(_NOME_CORRISPONDENZA.search(norma(nome_leggibile)))
    a.corrispondenza = (codice_fase in FASI_CORRISPONDENZA or messaggio is not None or bool(del_nome) or bool(del_testo)
                        or (nome_dice and (not testo or bool(_DESTINATARIO.search(norma(testo[:3500]))))))  # fmt: skip
    if not a.corrispondenza:
        return a

    # protocollo: quello nel nome del file, se c'è; nel testo una lettera ricevuta può avere anche il numero del
    # mittente: vale la segnatura dell'ente (anno/numero o numero lungo con data), gli altri sono citati
    scelto = del_nome[0] if del_nome else None
    if scelto is None and del_testo:
        scelto = max(del_testo, key=lambda x: (x.verso is not None, len(str(x.numero)) >= 5, x.data is not None))
    if scelto is not None:
        gemello = next((x for x in del_testo if x.numero == scelto.numero), None)
        d = scelto.data or (gemello.data if gemello else None)
        a.numero, a.anno = scelto.numero, scelto.anno or (gemello.anno if gemello else None)
        a.verso = scelto.verso or (gemello.verso if gemello else None)
        if d:
            a.data, a.fonte_data = d.isoformat(), F_PROTOCOLLO
    a.citati = [x.come_dict() for x in [y for y in del_testo if y.numero != a.numero] + citati if x.numero != a.numero][:10]

    if messaggio is not None:
        a.ricevuta = messaggio.ricevuta
        a.oggetto = _pulita(messaggio.oggetto)
        if messaggio.data and a.data is None:
            a.data, a.fonte_data = messaggio.data.date().isoformat(), F_EMAIL
        if a.verso is None and messaggio.mittente:
            a.verso = USCITA if contesto.e_dell_ente(messaggio.mittente) else ENTRATA if contesto.domini else None
        if a.verso == USCITA:
            esterni = [d for d in messaggio.destinatari if not contesto.e_dell_ente(d)]
            if messaggio.destinatari and not esterni:
                a.verso = INTERNA
            a.corrispondente = _pulita(", ".join((esterni or messaggio.destinatari)[:3]), 200)
        else:
            a.corrispondente = _pulita(messaggio.nome_mittente or messaggio.mittente, 200)
    if a.verso is None:
        a.verso = _verso_testo(testo, contesto) or _verso_nome(nome, cartelle)
    if a.data is None:
        trovata = data_da_testo(re.sub(r"_+", "_", nome))
        if trovata and trovata[0].precisione == "giorno":
            a.data, a.fonte_data = trovata[0].iso(), F_NOME
        elif (m := _LUOGO_DATA.search(testo[:3500])) and (d := data_da_testo(m["d"])) and d[0].precisione == "giorno":
            a.data, a.fonte_data = d[0].iso(), F_TESTO
        elif trovata and trovata[0].precisione == "mese":
            a.data, a.fonte_data = trovata[0].iso(), F_NOME
        elif mtime:
            a.data, a.fonte_data = datetime.fromtimestamp(mtime / 1000).date().isoformat(), F_FILE
    if a.anno is None and a.numero and a.data and a.fonte_data != F_FILE:
        a.anno = int(a.data[:4])
    a.oggetto = a.oggetto or _oggetto(testo) or _oggetto_da_nome(nome)
    if a.corrispondente is None:
        if a.verso == USCITA:
            a.corrispondente = _destinatario(testo)
        if a.corrispondente is None and contesto.operatore and a.verso != INTERNA and contesto.operatore_in(norma(testo + " " + nome_leggibile)):
            a.corrispondente = contesto.operatore
    return a


# --------------------------------------------------------------------------- file dello stesso scambio

@dataclass
class Documento:
    id: str
    percorso: str
    nome: str
    analisi: Analisi
    formato: str | None = None


@dataclass
class Scambio:
    chiave: str
    documenti: list[Documento]
    analisi: Analisi  # valori riuniti, dal documento più affidabile


def _peso(d: Documento) -> tuple:
    a = d.analisi
    return (FONTI.index(a.fonte_data) if a.fonte_data else len(FONTI), not a.email, a.verso is None, not d.nome.lower().endswith((".pdf", ".p7m")),
            d.percorso)  # fmt: skip


def chiave_protocollo(anno: int | None, numero: int) -> str:
    return f"p:{anno or 0}/{numero}"


def raggruppa(documenti: list[Documento]) -> list[Scambio]:
    """Gli scambi di un contratto: stesso nome nella stessa cartella, poi stesso protocollo. Le ricevute PEC vanno con
    il messaggio che ha lo stesso oggetto (da sole non sono uno scambio)."""
    gruppi: dict[str, list[Documento]] = {}
    ricevute = [d for d in documenti if d.analisi.ricevuta]
    for d in sorted(documenti, key=lambda d: d.percorso):
        if d.analisi.corrispondenza and not d.analisi.ricevuta:
            gruppi.setdefault(f"{PurePosixPath(d.percorso).parent}/{base_nome(d.nome)}".lower(), []).append(d)
    scambi: dict[str, list[Documento]] = {}
    for posto, membri in gruppi.items():
        con = next((x.analisi for x in sorted(membri, key=_peso) if x.analisi.numero), None)
        chiave = chiave_protocollo(con.anno, con.numero) if con else "f:" + hashlib.sha1(posto.encode()).hexdigest()
        scambi.setdefault(chiave, []).extend(membri)
    # lo stesso numero scritto una volta con l'anno e una senza è lo stesso protocollo, se l'anno è uno solo
    for chiave in [k for k in scambi if k.startswith("p:0/")]:
        uguali = [k for k in scambi if k != chiave and k.startswith("p:") and k.partition("/")[2] == chiave.partition("/")[2]]
        if len(uguali) == 1:
            scambi[uguali[0]].extend(scambi.pop(chiave))
    risultato = []
    for chiave, membri in scambi.items():
        membri.sort(key=_peso)
        uniti = Analisi(corrispondenza=True, email=any(m.analisi.email for m in membri))
        for m in membri:
            for campo in ("verso", "data", "numero", "oggetto", "corrispondente"):
                if getattr(uniti, campo) is None and (v := getattr(m.analisi, campo)) is not None:
                    setattr(uniti, campo, v)
                    if campo == "data":
                        uniti.fonte_data = m.analisi.fonte_data
            if uniti.anno is None and m.analisi.numero == uniti.numero:
                uniti.anno = m.analisi.anno
            uniti.citati += [c for c in m.analisi.citati if c not in uniti.citati]
        risultato.append(Scambio(chiave, membri, uniti))
    for r in ricevute:
        oggetto = norma(re.sub(r"^\s*(?:accettazione|avvenuta consegna|consegna|avviso di mancata consegna)\s*:\s*", "", r.analisi.oggetto or "", flags=re.I))
        for s in risultato:
            if oggetto and s.analisi.email and norma(s.analisi.oggetto).endswith(oggetto):
                s.documenti.append(r)
                break
    return risultato


def data_parziale(iso: str | None) -> DataParziale | None:
    if not iso:
        return None
    p = [int(x) for x in iso.split("-")]
    return DataParziale(date(*p)) if len(p) == 3 else DataParziale.mese(*p) if len(p) == 2 else DataParziale.anno(p[0])
