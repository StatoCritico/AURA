"""Importazione dell'anagrafica dei RUP da un documento Word (.docx): lettura del testo, analisi
dei blocchi «Il sottoscritto … individuato quale», controlli sul codice fiscale, proposta
dell'e-mail da un modello e testi già composti per gli atti (progettazione/aura_rup.md).

Il formato del documento reale non è noto: l'analisi è tollerante (maiuscole, apostrofi
tipografici, spazi e a capo irregolari, titoli, forme al femminile, date con il mese in lettere)
e NON indovina: ciò che non riconosce resta con il testo originale e un avviso, e un blocco che
non si riesce a leggere torna come «non riconosciuto». Nessun dato va al modello linguistico.

Forma di un blocco (una persona):

    Il sottoscritto Ing. Mario Rossi,
    nato a Forlì il 1 marzo 1970 codice fiscale RSSMRA70C01D704X,
    in servizio presso l’U.O. Attività tecniche … individuato quale

Funzioni pure (nessun database): le usa common/contratti/rup_anagrafica.py.
"""

from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from lxml import etree

from common.riservatezza.rilevatore import carattere_controllo_cf

# --- lettura del documento -------------------------------------------------------------------

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MASSIMO_XML = 30 * 1024 * 1024  # document.xml decompresso: oltre è un file anomalo


class ErroreDocumento(ValueError):
    """Il file non è un documento Word leggibile."""


def _testo_paragrafo(p: etree._Element) -> str:
    """Testo di un paragrafo: le parti (w:t), le tabulazioni e gli a capo; il testo cancellato con
    le revisioni (w:delText) non conta, quello inserito sì."""
    parti: list[str] = []
    for el in p.iter():
        tag = el.tag
        if tag == f"{_W}t":
            parti.append(el.text or "")
        elif tag in (f"{_W}tab", f"{_W}ptab"):
            parti.append(" ")
        elif tag in (f"{_W}br", f"{_W}cr"):
            parti.append("\n")
        elif tag == f"{_W}noBreakHyphen":
            parti.append("-")
    return "".join(parti)


def paragrafi_docx(contenuto: bytes) -> list[str]:
    """I paragrafi del corpo del documento, nell'ordine (anche quelli dentro le tabelle)."""
    try:
        archivio = zipfile.ZipFile(io.BytesIO(contenuto))
    except zipfile.BadZipFile as e:
        raise ErroreDocumento("Il file non è un documento Word (.docx)") from e
    with archivio:
        try:
            info = archivio.getinfo("word/document.xml")
        except KeyError as e:
            raise ErroreDocumento("Il file non è un documento Word (.docx): manca il testo") from e
        if info.file_size > _MASSIMO_XML:
            raise ErroreDocumento("Il documento è troppo grande")
        xml = archivio.read(info)
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_comments=True)
    try:
        radice = etree.fromstring(xml, parser)
    except etree.XMLSyntaxError as e:
        raise ErroreDocumento("Il documento Word è danneggiato") from e
    corpo = radice.find(f"{_W}body")
    if corpo is None:
        return []
    return [_testo_paragrafo(p) for p in corpo.iter(f"{_W}p")]


# --- codice fiscale --------------------------------------------------------------------------

_OMOCODIA = "LMNPQRSTUV"  # cifre sostituite nei codici omocodici (0-9)
_NUM = f"[0-9{_OMOCODIA}]"
_RE_CF_FORMATO = re.compile(rf"^[A-Z]{{6}}{_NUM}{{2}}[ABCDEHLMPRST]{_NUM}{{2}}[A-Z]{_NUM}{{3}}[A-Z]$")
_MESI_CF = "ABCDEHLMPRST"


def pulisci_cf(cf: str | None) -> str:
    """Codice fiscale senza spazi, punti, trattini e caratteri invisibili (spazi unificatori,
    trattini morbidi, spazi a larghezza zero che Word lascia nei documenti): solo lettere e cifre,
    in maiuscolo (18/12/2026: «MNTLSN61P57C574X» con un carattere invisibile risultava sbagliato)."""
    return re.sub(r"[^A-Z0-9]", "", (cf or "").upper())


def problema_cf(cf: str | None) -> str | None:
    """None se il codice fiscale di persona fisica è formalmente corretto, altrimenti il motivo."""
    cf = pulisci_cf(cf)
    if len(cf) != 16:
        return f"il codice fiscale ha {len(cf)} caratteri invece di 16"
    if not _RE_CF_FORMATO.match(cf):
        return "il codice fiscale non ha la forma di quello di una persona"
    if carattere_controllo_cf(cf[:15]) != cf[15]:
        return "il carattere di controllo del codice fiscale non torna (errore di battitura?)"
    return None


def _cifre(s: str) -> str:
    return "".join(str(_OMOCODIA.index(c)) if c in _OMOCODIA else c for c in s)


def dati_cf(cf: str) -> tuple[int, int, int, str] | None:
    """(anno a due cifre, mese, giorno, sesso 'M'/'F') dal codice fiscale formalmente corretto."""
    cf = pulisci_cf(cf)
    if problema_cf(cf):
        return None
    anno = int(_cifre(cf[6:8]))
    mese = _MESI_CF.index(cf[8]) + 1
    giorno = int(_cifre(cf[9:11]))
    sesso = "F" if giorno > 40 else "M"
    return anno, mese, giorno - 40 if giorno > 40 else giorno, sesso


def _lettere(s: str) -> str:
    return "".join(c for c in senza_accenti(s).upper() if "A" <= c <= "Z")


def _consonanti_vocali(s: str) -> tuple[str, str]:
    lettere = _lettere(s)
    return "".join(c for c in lettere if c not in "AEIOU"), "".join(c for c in lettere if c in "AEIOU")


def codice_cognome(cognome: str) -> str:
    """Le tre lettere del cognome nel codice fiscale."""
    cons, voc = _consonanti_vocali(cognome)
    return (cons + voc + "XXX")[:3]


def codice_nome(nome: str) -> str:
    """Le tre lettere del nome nel codice fiscale (con 4 o più consonanti: 1ª, 3ª e 4ª)."""
    cons, voc = _consonanti_vocali(nome)
    if len(cons) >= 4:
        return cons[0] + cons[2] + cons[3]
    return (cons + voc + "XXX")[:3]


# --- date ------------------------------------------------------------------------------------

MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
        "ottobre", "novembre", "dicembre")  # fmt: skip
_MESI_BREVI = {"gen": 1, "genn": 1, "feb": 2, "febbr": 2, "mar": 3, "apr": 4, "mag": 5, "giu": 6, "lug": 7,
               "ago": 8, "set": 9, "sett": 9, "ott": 10, "nov": 11, "dic": 12}  # fmt: skip
_RE_MESE = "|".join([*MESI, *sorted(_MESI_BREVI, key=len, reverse=True)])
RE_DATA_NUMERICA = re.compile(r"(?<!\d)(\d{1,2})\s*[./\-]\s*(\d{1,2})\s*[./\-]\s*(\d{4}|\d{2})(?!\d)")
RE_DATA_ESTESA = re.compile(rf"(?<!\d)(\d{{1,2}})\s*(?:°|º|\s)\s*({_RE_MESE})\.?\s+(\d{{4}})(?!\d)", re.IGNORECASE)

# formato della data come è scritta nel documento, per riscriverla uguale negli atti:
# «gg/mm/aaaa», «g.m.aaaa», «gg-mm-aa»… (g/m senza zero davanti), «g mese aaaa», «g° mese aaaa»
NUMERICO = "gg/mm/aaaa"
ESTESO = "g mese aaaa"
ESTESO_ORDINALE = "g° mese aaaa"
_RE_FORMATO_NUMERICO = re.compile(r"^(gg?)([./\-])(mm?)\2(aaaa|aa)$")


def _mese(parola: str) -> int:
    p = parola.lower().rstrip(".")
    return MESI.index(p) + 1 if p in MESI else _MESI_BREVI[p]


def cerca_data(testo: str, oggi: date | None = None) -> tuple[re.Match, date | None, str, list[str]] | None:
    """La prima data del testo: (corrispondenza, data o None se impossibile, formato, avvisi)."""
    oggi = oggi or date.today()  # noqa: DTZ011 (solo per l'anno a due cifre)
    trovate = [m for m in (RE_DATA_NUMERICA.search(testo), RE_DATA_ESTESA.search(testo)) if m]
    if not trovate:
        return None
    m = min(trovate, key=lambda x: x.start())
    avvisi: list[str] = []
    if m.re is RE_DATA_ESTESA:
        g, me, a = int(m.group(1)), _mese(m.group(2)), int(m.group(3))
        formato = ESTESO_ORDINALE if re.search(r"\d\s*[°º]", m.group(0)) else ESTESO
        if m.group(2).lower().rstrip(".") not in MESI:
            avvisi.append(f"mese abbreviato «{m.group(2)}»: negli atti si scrive per intero")
    else:
        g, me, a = int(m.group(1)), int(m.group(2)), m.group(3)
        sep = re.search(r"[./\-]", m.group(0)).group(0)  # type: ignore[union-attr]
        formato = f"{'g' * len(m.group(1))}{sep}{'m' * len(m.group(2))}{sep}{'a' * len(a)}"
        if len(a) == 2:
            # un RUP è maggiorenne: l'anno a due cifre si legge nel secolo che lo rende possibile
            secolo = 2000 if 2000 + int(a) <= oggi.year - 18 else 1900
            avvisi.append(f"anno scritto con due cifre ({a}): letto come {secolo + int(a)}")
            a = secolo + int(a)
        a = int(a)
    try:
        return m, date(a, me, g), formato, avvisi
    except ValueError:
        return m, None, formato, [*avvisi, f"la data «{m.group(0)}» non esiste"]


def scrivi_data(d: date | None, formato: str | None = NUMERICO) -> str:
    """La data nel [formato] in cui era scritta nel documento (predefinito gg/mm/aaaa)."""
    if d is None:
        return ""
    if formato in (ESTESO, ESTESO_ORDINALE):
        giorno = f"{d.day}°" if formato == ESTESO_ORDINALE and d.day == 1 else str(d.day)
        return f"{giorno} {MESI[d.month - 1]} {d.year}"
    m = _RE_FORMATO_NUMERICO.match(formato or "") or _RE_FORMATO_NUMERICO.match(NUMERICO)
    gg, sep, mm, aa = m.groups()  # type: ignore[union-attr]
    giorno = f"{d.day:02d}" if gg == "gg" else str(d.day)
    mese = f"{d.month:02d}" if mm == "mm" else str(d.month)
    anno = f"{d.year % 100:02d}" if aa == "aa" else str(d.year)
    return f"{giorno}{sep}{mese}{sep}{anno}"


def formato_valido(formato: str | None) -> bool:
    return formato in (ESTESO, ESTESO_ORDINALE) or bool(_RE_FORMATO_NUMERICO.match(formato or ""))


# --- titoli ----------------------------------------------------------------------------------

# titoli professionali e accademici riconosciuti davanti al nome (anche senza punti o spazi);
# si conservano come sono scritti nel documento
_TITOLI = (
    r"dott\.?\s*ssa", r"d\.?\s*ssa", r"dott\.?\s*(?:ing|arch)\.?", r"dott", r"dr\.?\s*ssa", r"dr",
    r"ing", r"arch", r"geom", r"avv", r"rag", r"prof\.?\s*ssa", r"prof", r"sig\.?\s*ra", r"sig",
    r"per\.?\s*ind", r"p\.?\s*i", r"p\.?\s*ind", r"perito\s+(?:industriale|edile)", r"ingegnere", r"architetto",
    r"geometra", r"dottore(?:ssa)?",
)  # fmt: skip
_RE_TITOLO = re.compile(rf"^(?:{'|'.join(_TITOLI)})(?:\.|\b)\s*", re.IGNORECASE)
# una parola breve con il punto all'inizio del nome: forse un titolo che non è nell'elenco
_RE_FORSE_TITOLO = re.compile(r"^([A-Za-zÀ-ÿ]{1,6}\.(?:\s*[A-Za-zÀ-ÿ]{1,6}\.)*)\s+")


def separa_titolo(testo: str) -> tuple[str | None, str, list[str]]:
    """(titolo come scritto, resto, avvisi) dal nome con il titolo davanti."""
    resto = testo.strip()
    titoli: list[str] = []
    avvisi: list[str] = []
    while True:
        m = _RE_TITOLO.match(resto)
        if not m or not m.group(0).strip():
            break
        titoli.append(re.sub(r"\s+", " ", m.group(0).strip()))
        resto = resto[m.end():].lstrip()
    if not titoli:
        m = _RE_FORSE_TITOLO.match(resto)
        if m:
            avvisi.append(f"«{m.group(1)}» sembra un titolo ma non è tra quelli noti: tenuto come titolo, da verificare")
            titoli.append(m.group(1))
            resto = resto[m.end():]
    return (" ".join(titoli) or None), resto.strip(), avvisi


# --- nome e cognome --------------------------------------------------------------------------

# particelle dei cognomi (De Luca, Dalla Valle, D'Angelo è già una parola sola)
PARTICELLE = frozenset({"de", "del", "della", "delle", "dei", "degli", "dell", "di", "da", "dal", "dalla",
                        "dalle", "dai", "lo", "la", "li", "le", "van", "von", "mac", "mc", "san", "santo", "santa"})  # fmt: skip
NOME_DOPPIO = "nome_doppio"  # tre o più parole: l'ultima è il cognome (Maria Grazia Rossi)
COGNOME_DOPPIO = "cognome_doppio"  # tre o più parole: la prima è il nome (Mario Rossi Bianchi)
_APOSTROFI = "'’‘ʼ`´"


def senza_accenti(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def _maiuscola(parola: str) -> str:
    """ROSSI -> Rossi, D'ANGELO -> D'Angelo, ROSSI-BIANCHI -> Rossi-Bianchi."""
    return re.sub(rf"[^\s\-{_APOSTROFI}]+", lambda m: m.group(0)[:1].upper() + m.group(0)[1:].lower(), parola)


def _tutto_maiuscolo(parola: str) -> bool:
    lettere = [c for c in parola if c.isalpha()]
    return len(lettere) > 1 and all(c.isupper() for c in lettere)


def _unita(parole: list[str]) -> list[list[str]]:
    """Le parole raggruppate con le particelle: [De, Luca, Rossi] -> [[De, Luca], [Rossi]]."""
    gruppi: list[list[str]] = []
    attesa: list[str] = []
    for p in parole:
        attesa.append(p)
        if senza_accenti(p).lower().rstrip(_APOSTROFI) not in PARTICELLE:
            gruppi.append(attesa)
            attesa = []
    if attesa:
        gruppi.append(attesa)
    return gruppi


def separa_nome(completo: str, cf: str | None, regola: str = NOME_DOPPIO) -> tuple[str, str, list[str], list[str]]:
    """(nome, cognome, avvisi, informazioni). Prima il codice fiscale (le lettere di nome e
    cognome), poi il maiuscolo (ROSSI Mario), le particelle (Anna De Luca), infine [regola]."""
    parole = completo.split()
    info: list[str] = []
    avvisi: list[str] = []
    if len(parole) < 2:
        return completo.strip(), "", [f"«{completo.strip()}»: manca il nome o il cognome"], info
    maiuscole = [_tutto_maiuscolo(p) for p in parole]
    if any(maiuscole):
        parole = [_maiuscola(p) if m else p for p, m in zip(parole, maiuscole)]
        info.append("parole in maiuscolo riportate con l'iniziale maiuscola")
    cf_ok = cf and not problema_cf(cf)
    if cf_ok:
        cf = pulisci_cf(cf)
        trovate = []
        for k in range(1, len(parole)):
            for nome, cognome in ((parole[:k], parole[k:]), (parole[k:], parole[:k])):
                if codice_cognome(" ".join(cognome)) == cf[:3] and codice_nome(" ".join(nome)) == cf[3:6]:
                    trovate.append((" ".join(nome), " ".join(cognome)))
        trovate = list(dict.fromkeys(trovate))
        if len(trovate) == 1:
            nome, cognome = trovate[0]
            if len(parole) > 2 or parole.index(nome.split()[0]) != 0:
                info.append("nome e cognome distinti con le lettere del codice fiscale")
            return nome, cognome, [], info
        if len(trovate) > 1:
            avvisi.append("nome e cognome ambigui anche con il codice fiscale: verificare")
        else:
            avvisi.append("le lettere di nome e cognome non corrispondono al codice fiscale: verificare")
    if any(maiuscole) and not all(maiuscole):
        cognome = [p for p, m in zip(parole, maiuscole) if m]
        nome = [p for p, m in zip(parole, maiuscole) if not m]
        info.append("cognome riconosciuto perché scritto in maiuscolo")
        return " ".join(nome), " ".join(cognome), avvisi, info
    if len(parole) == 2:
        return parole[0], parole[1], avvisi, info
    # tre o più parole: la prima particella dopo la prima parola apre il cognome
    for i, p in enumerate(parole[1:], 1):
        if senza_accenti(p).lower().rstrip(_APOSTROFI) in PARTICELLE:
            return " ".join(parole[:i]), " ".join(parole[i:]), avvisi, info
    if regola == COGNOME_DOPPIO:
        nome, cognome = parole[:1], parole[1:]
    else:
        nome, cognome = parole[:-1], parole[-1:]
    if not cf_ok or not avvisi:
        avvisi.append(f"«{' '.join(parole)}»: tre o più parole, verificare quali sono il nome e il cognome")
    return " ".join(nome), " ".join(cognome), avvisi, info


# --- analisi dei blocchi ---------------------------------------------------------------------

_APO = f"[{_APOSTROFI}]"
_RE_INIZIO = re.compile(r"\b(Il|La)\s+sottoscritt([oa])\b", re.IGNORECASE)
_RE_NATO = re.compile(r"(?:^|[\s,;])nat([oa])\s+(?:a|ad|in)\s+", re.IGNORECASE)
_RE_IL = re.compile(r"(?:^|[\s,;])(?:il|in\s+data|in\s+data\s+del)\s*$", re.IGNORECASE)
_RE_ETICHETTA_CF = re.compile(
    r"(?:codice\s+fiscale|cod\.?\s*fisc\.?|c\.\s?f\.|\bc\.?f\b)\s*(?:n\.?|nr\.?)?\s*[:.]?\s*", re.IGNORECASE)
_RE_CF_TESTO = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{6}\s?[0-9LMNPQRSTUVlmnpqrstuv]{2}[A-Za-z][0-9LMNPQRSTUVlmnpqrstuv]{2}"
                          r"\s?[A-Za-z][0-9LMNPQRSTUVlmnpqrstuv]{3}[A-Za-z])(?![A-Za-z0-9])")  # fmt: skip
_RE_SERVIZIO = re.compile(r"in\s+servizio\s+presso\s+", re.IGNORECASE)
_RE_INDIVIDUATO = re.compile(r"\bindividuat([oa])\s+quale\b", re.IGNORECASE)
_RE_ARTICOLO = re.compile(rf"^(l\s*{_APO}\s*|la\s+|il\s+|lo\s+)", re.IGNORECASE)
_PUNTEGGIATURA = " ,;:.\n\t"

MASCHILE = "maschile"
FEMMINILE = "femminile"
_FORMA = {"o": MASCHILE, "a": FEMMINILE}

RICONOSCIUTO = "riconosciuto"
NON_RICONOSCIUTO = "non_riconosciuto"

ERRORE = "errore"  # il dato manca o è sbagliato: la riga va sistemata prima di importarla
ATTENZIONE = "attenzione"  # da verificare
INFORMAZIONE = "info"


@dataclass
class Avviso:
    livello: str
    testo: str


@dataclass
class Candidato:
    """Un RUP letto dal documento (o un pezzo di testo non riconosciuto)."""

    indice: int
    testo: str  # testo originale del blocco
    stato: str = RICONOSCIUTO
    titolo: str | None = None
    nome: str | None = None
    cognome: str | None = None
    forma: str | None = None  # maschile / femminile, come scritto nel documento
    luogo_nascita: str | None = None
    data_nascita: date | None = None
    data_nascita_formato: str | None = None
    codice_fiscale: str | None = None
    unita_operativa: str | None = None
    articolo_uo: str | None = None  # «l’», «la »... davanti all'unità operativa, come scritto
    testo_seguente: str | None = None  # quello che segue «individuato quale»
    email: str | None = None  # dalla colonna e-mail dei file tabellari
    origine: str | None = None  # «riga 5» nei file tabellari
    avvisi: list[Avviso] = field(default_factory=list)

    def avvisa(self, livello: str, testo: str) -> None:
        self.avvisi.append(Avviso(livello, testo))

    @property
    def nome_completo(self) -> str:
        return " ".join(x for x in (self.nome, self.cognome) if x)

    def out(self) -> dict[str, Any]:
        d = asdict(self)
        d["data_nascita"] = self.data_nascita.isoformat() if self.data_nascita else None
        d["nome_completo"] = self.nome_completo
        return d


def _pulisci(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip(_PUNTEGGIATURA + " ")


def _avanzo(testo: str) -> str:
    """Testo non interpretato tra due parti riconosciute (vuoto se sono solo spazi e virgole)."""
    return _pulisci(testo)


# caratteri invisibili che Word lascia nel testo (trattino morbido, spazi a larghezza zero, BOM)
_INVISIBILI = re.compile("[\u00ad\u200b\u200c\u200d\u2060\ufeff]")


def analizza_blocco(indice: int, originale: str, regola: str = NOME_DOPPIO, oggi: date | None = None) -> Candidato:
    """Un blocco che comincia con «Il sottoscritto» / «La sottoscritta»."""
    t = re.sub(r"\s+", " ", _INVISIBILI.sub("", originale).replace("\u00a0", " ")).strip()
    c = Candidato(indice=indice, testo=originale.strip())
    inizio = _RE_INIZIO.match(t)
    if not inizio:
        c.stato = NON_RICONOSCIUTO
        c.avvisa(ERRORE, "il testo non comincia con «Il sottoscritto» o «La sottoscritta»")
        return c
    forme = {"sottoscritto": _FORMA[inizio.group(2).lower()]}
    resto_pos = inizio.end()

    nato = _RE_NATO.search(t, resto_pos)
    individuato = _RE_INDIVIDUATO.search(t, resto_pos)
    cf_etichetta = _RE_ETICHETTA_CF.search(t, resto_pos)
    cf_m = _RE_CF_TESTO.search(t, cf_etichetta.end() if cf_etichetta else resto_pos)
    # fine della zona del nome: «nato a», altrimenti l'etichetta o il codice fiscale
    fine_nome = min((x.start() for x in (nato, cf_etichetta, cf_m, individuato) if x), default=len(t))
    zona_nome = _pulisci(t[resto_pos:fine_nome])
    if not zona_nome or (not nato and not cf_m and not individuato):
        c.stato = NON_RICONOSCIUTO
        c.avvisa(ERRORE, "non trovo nome, luogo di nascita e codice fiscale nella forma attesa")
        return c
    c.titolo, nome_completo, avvisi_titolo = separa_titolo(zona_nome)
    for a in avvisi_titolo:
        c.avvisa(ATTENZIONE, a)
    if not nome_completo:
        c.stato = NON_RICONOSCIUTO
        c.avvisa(ERRORE, "manca il nome")
        return c

    # nascita: «nato a <luogo> il <data>»
    pos = fine_nome
    if nato:
        forme["nato"] = _FORMA[nato.group(1).lower()]
        pos = nato.end()
        fine_nascita = min((x.start() for x in (cf_etichetta, cf_m, individuato) if x and x.start() >= pos), default=len(t))
        zona = t[pos:fine_nascita]
        data = cerca_data(zona, oggi)
        if data:
            m, c.data_nascita, c.data_nascita_formato, avvisi_data = data
            for a in avvisi_data:
                c.avvisa(ERRORE if c.data_nascita is None else ATTENZIONE, a)
            prima = zona[:m.start()]
            il = _RE_IL.search(prima)
            if il:
                prima = prima[:il.start()]
            else:
                c.avvisa(INFORMAZIONE, "manca «il» prima della data di nascita")
            c.luogo_nascita = _pulisci(prima) or None
            extra = _avanzo(zona[m.end():])
            if extra:
                c.avvisa(ATTENZIONE, f"testo non interpretato dopo la data di nascita: «{extra}»")
        else:
            c.luogo_nascita = _pulisci(re.sub(r"\s(?:il|in data)\s.*$", "", zona, flags=re.IGNORECASE)) or None
            c.avvisa(ERRORE, f"data di nascita non riconosciuta in «{_pulisci(zona)}»")
        if not c.luogo_nascita:
            c.avvisa(ERRORE, "manca il luogo di nascita")
        pos = fine_nascita
    else:
        c.avvisa(ERRORE, "manca «nato a» / «nata a»: luogo e data di nascita non trovati")

    # codice fiscale
    if cf_m:
        cf = pulisci_cf(cf_m.group(1))
        if not cf_etichetta:
            c.avvisa(ATTENZIONE, "codice fiscale trovato senza la scritta «codice fiscale»")
        elif _avanzo(t[cf_etichetta.end():cf_m.start()]):
            c.avvisa(ATTENZIONE, f"testo tra «codice fiscale» e il codice: «{_avanzo(t[cf_etichetta.end():cf_m.start()])}»")
        c.codice_fiscale = cf
        pos = max(pos, cf_m.end())
    elif cf_etichetta:
        # c'è la scritta ma il codice non ha la forma giusta: si tiene come scritto, da correggere
        dopo = t[cf_etichetta.end():]
        fine = min((x.start() for x in (_RE_SERVIZIO.search(dopo), _RE_INDIVIDUATO.search(dopo)) if x), default=len(dopo))
        scritto = _pulisci(dopo[:fine].split(",")[0])
        c.codice_fiscale = pulisci_cf(scritto) or None
        if c.codice_fiscale and not problema_cf(c.codice_fiscale):
            # giusto, ma scritto con spazi o caratteri in mezzo (anche invisibili): si tiene ripulito
            c.avvisa(INFORMAZIONE, f"codice fiscale scritto con spazi o altri caratteri in mezzo: «{scritto}», "
                                   f"letto come {c.codice_fiscale}")
        else:
            c.avvisa(ERRORE, f"codice fiscale non valido: «{scritto}»" if scritto else "codice fiscale mancante")
        pos = max(pos, cf_etichetta.end() + len(dopo[:fine].split(",")[0]))
    else:
        c.avvisa(ERRORE, "codice fiscale mancante")
    if c.codice_fiscale and cf_m:
        problema = problema_cf(c.codice_fiscale)
        if problema:
            c.avvisa(ERRORE, f"codice fiscale non valido: {problema}")

    # servizio: «in servizio presso l’<U.O.> individuato quale»
    servizio = _RE_SERVIZIO.search(t, pos)
    if servizio:
        tra = _avanzo(t[pos:servizio.start()])
        if tra:
            c.avvisa(ATTENZIONE, f"testo non interpretato: «{tra}»")
        fine_uo = individuato.start() if individuato and individuato.start() > servizio.end() else len(t)
        uo = t[servizio.end():fine_uo]
        art = _RE_ARTICOLO.match(uo)
        if art:
            # «l ’» -> «l’»; «la », «il » restano con lo spazio
            scritto = art.group(1)
            c.articolo_uo = re.sub(r"\s+", "", scritto) if scritto.strip()[-1:] in _APOSTROFI else scritto.strip() + " "
            uo = uo[art.end():]
        c.unita_operativa = _pulisci(uo) or None
        if not c.unita_operativa:
            c.avvisa(ERRORE, "manca l'unità operativa dopo «in servizio presso»")
    else:
        c.avvisa(ERRORE, "manca «in servizio presso»: unità operativa non trovata")
        if individuato:
            tra = _avanzo(t[pos:individuato.start()])
            if tra:
                c.avvisa(ATTENZIONE, f"testo non interpretato: «{tra}»")
    if individuato:
        forme["individuato"] = _FORMA[individuato.group(1).lower()]
        seguito = _pulisci(t[individuato.end():])
        if seguito:
            c.testo_seguente = seguito
            c.avvisa(INFORMAZIONE, f"dopo «individuat{individuato.group(1).lower()} quale» c'è altro testo: «{seguito}»")
    else:
        c.avvisa(ATTENZIONE, "manca «individuato quale» / «individuata quale»")

    # forma (maschile o femminile) come scritta nel documento, senza dedurla dal nome
    valori = set(forme.values())
    if len(valori) == 1:
        c.forma = valori.pop()
    else:
        dettaglio = ", ".join(f"«{k}» {v}" for k, v in forme.items())
        c.avvisa(ERRORE, f"forme maschili e femminili mescolate ({dettaglio}): sceglierla")

    # nome e cognome
    c.nome, c.cognome, avvisi_nome, info_nome = separa_nome(nome_completo, c.codice_fiscale, regola)
    for a in avvisi_nome:
        c.avvisa(ATTENZIONE if c.cognome else ERRORE, a)
    for a in info_nome:
        c.avvisa(INFORMAZIONE, a)
    _coerenza_cf(c)
    return c


def _coerenza_cf(c: Candidato) -> None:
    """Codice fiscale ↔ data di nascita e forma (solo avvisi: non si corregge nulla)."""
    if not c.codice_fiscale or problema_cf(c.codice_fiscale):
        return
    anno, mese, giorno, sesso = dati_cf(c.codice_fiscale)  # type: ignore[misc]
    if c.data_nascita and (c.data_nascita.year % 100, c.data_nascita.month, c.data_nascita.day) != (anno, mese, giorno):
        c.avvisa(ATTENZIONE, "la data di nascita non corrisponde a quella del codice fiscale")
    forma_cf = FEMMINILE if sesso == "F" else MASCHILE
    if c.forma and c.forma != forma_cf:
        c.avvisa(ATTENZIONE, f"il testo è al {c.forma} ma il codice fiscale è di una persona di sesso {sesso}")


def analizza_testo(paragrafi: list[str], regola: str = NOME_DOPPIO, oggi: date | None = None) -> list[Candidato]:
    """Divide il testo nei blocchi «Il sottoscritto / La sottoscritta» e li analizza. Il testo che
    sta fuori dai blocchi (titoli, intestazioni, righe isolate) torna come «non riconosciuto»."""
    testo = "\n".join(paragrafi)
    inizi = [m.start() for m in _RE_INIZIO.finditer(testo)]
    candidati: list[Candidato] = []

    def libero(pezzo: str) -> None:
        if pezzo.strip(_PUNTEGGIATURA + " "):
            c = Candidato(indice=len(candidati) + 1, testo=pezzo.strip(), stato=NON_RICONOSCIUTO)
            c.avvisa(ATTENZIONE, "testo fuori da un blocco «Il sottoscritto … individuato quale»")
            candidati.append(c)

    libero(testo[: inizi[0]] if inizi else testo)
    for i, inizio in enumerate(inizi):
        blocco = testo[inizio: inizi[i + 1] if i + 1 < len(inizi) else len(testo)]
        # dopo «individuato quale» possono esserci righe che non appartengono al RUP (un'altra
        # persona scritta in un'altra forma, un'intestazione): se c'è una nascita o un codice
        # fiscale, quel testo è un blocco a parte, non riconosciuto
        fine = _RE_INDIVIDUATO.search(blocco)
        coda = ""
        if fine:
            capo = blocco.find("\n", fine.end())
            dopo = blocco[capo:] if capo >= 0 else ""
            if dopo.strip() and (_RE_NATO.search(dopo) or _RE_CF_TESTO.search(dopo) or _RE_ETICHETTA_CF.search(dopo)):
                blocco, coda = blocco[:capo], dopo
        candidati.append(analizza_blocco(len(candidati) + 1, blocco, regola, oggi))
        libero(coda)
    for i, c in enumerate(candidati, 1):
        c.indice = i
    return candidati


def analizza_docx(contenuto: bytes, regola: str = NOME_DOPPIO, oggi: date | None = None) -> list[Candidato]:
    return analizza_testo(paragrafi_docx(contenuto), regola, oggi)


# --- e-mail dal modello ----------------------------------------------------------------------

SEGNAPOSTO_EMAIL = ("{nome}", "{cognome}", "{iniziale_nome}", "{iniziale_cognome}")
TUTTI = "tutti"  # Maria Grazia -> mariagrazia; De Luca Rossi -> delucarossi
PRIMO = "primo"  # Maria Grazia -> maria; De Luca Rossi -> deluca (la particella resta col cognome)
_RE_EMAIL = re.compile(r"^[a-z0-9][a-z0-9._%+\-]*@[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?)+$")


@dataclass
class RegoleEmail:
    """Come si compone l'e-mail: modello con i segnaposto e regole per nomi e cognomi multipli."""

    modello: str = ""
    nomi: str = TUTTI
    cognomi: str = TUTTI
    separatore: str = ""  # tra le parti di un nome o cognome multiplo: "", ".", "-" o "_"
    parole_multiple: str = NOME_DOPPIO  # nomi di tre o più parole senza codice fiscale utile

    @classmethod
    def da_dict(cls, d: dict | None) -> RegoleEmail:
        d = d or {}
        r = cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__ and isinstance(v, str)})
        r.nomi = r.nomi if r.nomi in (TUTTI, PRIMO) else TUTTI
        r.cognomi = r.cognomi if r.cognomi in (TUTTI, PRIMO) else TUTTI
        r.separatore = r.separatore if r.separatore in ("", ".", "-", "_") else ""
        r.parole_multiple = r.parole_multiple if r.parole_multiple in (NOME_DOPPIO, COGNOME_DOPPIO) else NOME_DOPPIO
        r.modello = r.modello.strip()
        return r


def problema_modello(modello: str) -> str | None:
    """None se il modello dell'e-mail è utilizzabile, altrimenti il motivo."""
    m = (modello or "").strip()
    if not m:
        return None
    if m.count("@") != 1 or not m.split("@")[1] or "{" in m.split("@")[1]:
        return "il modello deve avere una sola @ seguita dal dominio, senza segnaposto"
    sconosciuti = set(re.findall(r"\{[^}]*\}", m)) - set(SEGNAPOSTO_EMAIL)
    if sconosciuti:
        return f"segnaposto sconosciuti: {', '.join(sorted(sconosciuti))} (ammessi: {', '.join(SEGNAPOSTO_EMAIL)})"
    if not any(s in m for s in SEGNAPOSTO_EMAIL):
        return "il modello non contiene né {nome} né {cognome}"
    prova = m
    for s in SEGNAPOSTO_EMAIL:
        prova = prova.replace(s, "a")
    if not _RE_EMAIL.match(prova.lower()):
        return "il modello non produce un indirizzo e-mail valido"
    return None


def parte_email(testo: str) -> str:
    """Minuscolo, senza accenti, apostrofi, spazi e segni: «D’Àmico» -> «damico»."""
    return re.sub(r"[^a-z0-9]", "", senza_accenti(testo or "").lower())


def _parti(testo: str, regola: str, separatore: str, cognome: bool) -> str:
    parole = (testo or "").split()
    if not parole:
        return ""
    gruppi = _unita(parole) if cognome else [[p] for p in parole]
    if regola == PRIMO:
        gruppi = gruppi[:1]
    return separatore.join(parte_email("".join(g)) for g in gruppi if parte_email("".join(g)))


def email_da_modello(nome: str | None, cognome: str | None, regole: RegoleEmail) -> str | None:
    """L'e-mail proposta dal modello; None senza modello o senza nome e cognome."""
    if not regole.modello or problema_modello(regole.modello) or not nome or not cognome:
        return None
    n = _parti(nome, regole.nomi, regole.separatore, cognome=False)
    c = _parti(cognome, regole.cognomi, regole.separatore, cognome=True)
    if not n or not c:
        return None
    email = (regole.modello.replace("{nome}", n).replace("{cognome}", c)
             .replace("{iniziale_nome}", n[0]).replace("{iniziale_cognome}", c[0])).lower()  # fmt: skip
    return email if _RE_EMAIL.match(email) else None


def email_valida(email: str | None) -> bool:
    return bool(email and _RE_EMAIL.match(email.strip().lower()))


# --- testi composti per gli atti -------------------------------------------------------------


def forme_testo(forma: str | None) -> dict[str, str]:
    """Le parole che cambiano con la forma; senza forma nota entrambe («Il/La sottoscritto/a»)."""
    if forma == MASCHILE:
        return {"sottoscritto": "Il sottoscritto", "nato": "nato", "individuato": "individuato"}
    if forma == FEMMINILE:
        return {"sottoscritto": "La sottoscritta", "nato": "nata", "individuato": "individuata"}
    return {"sottoscritto": "Il/La sottoscritto/a", "nato": "nato/a", "individuato": "individuato/a"}


def testi_atto(d: dict[str, Any]) -> dict[str, str]:
    """Le due righe che oggi si copiano a mano nei modelli di atto, dai dati del RUP:

        Il sottoscritto <Titolo> <Nome Cognome>, nato a <luogo> il <data> codice fiscale <CF>,
        in servizio presso l’<U.O.> individuato quale

    [d]: titolo, nome, cognome (o nome_completo), forma, luogo_nascita, data_nascita (date),
    data_nascita_formato, codice_fiscale, unita_operativa, articolo_uo. Le parti mancanti
    restano fuori, senza segnaposto."""
    f = forme_testo(d.get("forma"))
    completo = d.get("nome_completo") or " ".join(x for x in (d.get("nome"), d.get("cognome")) if x)
    chi = " ".join(x for x in (d.get("titolo"), completo) if x)
    riga1 = f"{f['sottoscritto']} {chi},"
    if d.get("luogo_nascita") or d.get("data_nascita"):
        riga1 += f" {f['nato']}"
        if d.get("luogo_nascita"):
            riga1 += f" a {d['luogo_nascita']}"
        if d.get("data_nascita"):
            riga1 += f" il {scrivi_data(d['data_nascita'], d.get('data_nascita_formato'))}"
    if d.get("codice_fiscale"):
        riga1 += f" codice fiscale {d['codice_fiscale']}"
    riga1 = riga1.removesuffix(",")
    riga1 += ","
    articolo = d.get("articolo_uo") if d.get("articolo_uo") is not None else "l’"
    riga2 = f"in servizio presso {articolo}{d['unita_operativa']} " if d.get("unita_operativa") else ""
    riga2 += f"{f['individuato']} quale"
    return {"dichiarazione": riga1, "servizio": riga2}
