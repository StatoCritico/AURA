r"""Archivio dei file della manutenzione (23/12/2026): dove stanno sul disco i documenti allegati alle righe dei registri.

La radice è la cartella dell'ambito della sede (`ambiti.percorso_manutenzione`, Patrimonio → Ambiti): un percorso relativo
all'archivio montato (`AURA_ARCHIVIO_CONTRATTI`, es. `MANUTENZIONE\Nord`) o un percorso di rete completo
(`\\server\condivisione\...`, o con la lettera del disco come lo vedono gli uffici, `T:\...`), che il server vede solo se
l'amministratore ha montato la condivisione e l'ha indicata in `AURA_ARCHIVI_RETE` (`\\server\condivisione=/mnt/archivi/a` o
`T:=/mnt/archivi/a`, più voci separate da «;»): ogni ambito può avere la sua. Senza percorso, o con un
percorso che il server non vede, non si scrive da nessun'altra parte: si dice che cosa manca e dove si compila.

Suddivisione dell'utente (23/12/2026), uguale in ogni ambito: una cartella per materia con nome fisso (CARTELLE), dentro
le cartelle delle sedi, che si riconoscono dal codice scritto nel nome, dovunque sia («1ABC città», «d_1ABC» o «d1ABC città via»,
«1ABC - Ospedale», «Ospedale città UPS/1ABC-UPS0001»), anche qualche livello più sotto (`indice`). Il file va nella cartella
della sede o nella sottocartella, già esistente, scelta da chi carica. Una materia senza cartella
in CARTELLE non si archivia: si dice, senza inventare una cartella nuova.

Il percorso completo del file resta scritto nella riga di `mt_documenti`, quindi cambiare la suddivisione (o la cartella
dell'ambito) vale solo per i file nuovi: quelli già archiviati si ritrovano dove sono.

Le funzioni sono sincrone (file system): le rotte le chiamano con `asyncio.to_thread`."""

from __future__ import annotations

import hashlib
import os
import re
from collections import Counter
from collections.abc import Container
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, BinaryIO

from common import percorsi
from common.formati import LEGACY, UFFICIO, elenco, tipo_reale
from common.manutenzione.base import MATERIE

# ------------------------------------------------------------------------------------------------------- suddivisione
# «/» separa i livelli; un livello che resta vuoto si salta. Segnaposto:
#   {cartella}    cartella fissa della materia (CARTELLE)
#   {sede}        cartella della sede (cartella_sede): quella che c'è già, altrimenti una nuova con il nome in uso
#   {padiglione}  codice e nome del padiglione (come sopra; vuoto se la riga non ha padiglione)
#   {materia}     etichetta della materia (INAIL, F-gas...)      {registro}  titolo della tabella (Autorizzazioni...)
#   {tipo}        tipo del documento (verbale, denuncia...)      {anno}      anno della data del documento
#   {riga}        etichetta della riga del registro
SUDDIVISIONE = "{cartella}/{sede}"
# Nome del file: `<AAAAMMGG>_<tipo>_<nome originale>.<est>`; con lo stesso nome si aggiunge _2, _3...
NOME_FILE = "{data}_{tipo}_{nome}"

# materia -> cartella dell'ambito. Le altre cartelle dell'ambito (accessi, strutture, verde...) per ora non sono in AURA.
CARTELLE: dict[str, str] = {
    "ascensori": "Ascensori", "aua": "AUA", "illum": "Illum", "irai": "IRAI", "acqua": "Legionella", "locali_medici": "LocaliUsoMedico",
    "quadri": "Quadri", "scariche_atm": "Scariche_atm", "ups_ge": "UPS_GE", "uta": "UTA", "antincendio": "VVF",
    "atex": "ATEX",  # voce propria (utente, 25/12/2026): cartella nuova, si crea al primo documento
    "impianti_terra": "ImpiantiTerra",  # indicazione dell'utente (24/12/2026): cartella distinta, anche per verbali e pratiche
    # ipotesi da confermare: pratiche INAIL e attrezzature a pressione nella cartella INAIL, apparecchiature con gas fluorurati in Frigo
    "inail": "INAIL", "ped": "INAIL", "sollevamento": "INAIL", "fgas": "Frigo",
}  # fmt: skip
# materie con la pagina «Documenti» (contenuto della cartella) -> voce del menu che dà il permesso
PAGINE: dict[str, str] = {
    **{m: f"manutenzione.{m}" for m in ("ascensori", "atex", "illum", "irai", "acqua", "locali_medici", "quadri", "scariche_atm", "ups_ge", "uta", "inail", "ped", "sollevamento", "fgas")},
    "aua": "manutenzione.autorizzazioni",
    "impianti_terra": "manutenzione.terra",
    "antincendio": "prevenzione_incendi.documenti",
}  # fmt: skip

SEGNAPOSTO = ("cartella", "sede", "padiglione", "materia", "registro", "tipo", "anno", "riga")
AMBIENTE_RETE = "AURA_ARCHIVI_RETE"
DOVE = "Patrimonio → Ambiti, colonna «Percorso documenti manutenzione»"

IMMAGINI = frozenset({".jpg", ".jpeg", ".png", ".tif", ".tiff"})
CARICABILI = UFFICIO | LEGACY | IMMAGINI | {".pdf", ".p7m", ".dwg", ".dxf"}
# un file che c'è già nella cartella si può collegare anche in altri formati (messaggi, archivi)
COLLEGABILI = CARICABILI | {".dwf", ".xml", ".txt", ".csv", ".rtf", ".eml", ".msg", ".zip", ".7z"}
MAX_ELENCO = 1000  # voci mostrate di una cartella
LIVELLI_INDICE, MAX_INDICE = 4, 3000  # quanto si scende a cercare i codici delle sedi, e quante cartelle si aprono al più
_DI_SERVIZIO = frozenset({".bak", ".db", ".log", ".lnk", ".tmp", ".dwl", ".dwl2"})  # file che non sono documenti

_VIETATI = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_FIRME = {".pdf": (b"%PDF",), ".dwg": (b"AC1",), ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",), ".png": (b"\x89PNG",),
          ".tif": (b"II*\x00", b"MM\x00*"), ".tiff": (b"II*\x00", b"MM\x00*"),
          ".doc": (b"\xd0\xcf\x11\xe0",), ".xls": (b"\xd0\xcf\x11\xe0",), ".ppt": (b"\xd0\xcf\x11\xe0",)}  # fmt: skip


class ArchivioNonDisponibile(ValueError):
    """La cartella dell'ambito non è indicata o il server non la vede (messaggio per l'utente)."""


class PercorsoNonAmmesso(ValueError):
    """Percorso fuori dalla cartella dell'ambito, o nome non valido."""


class FileNonAmmesso(ValueError):
    """Formato non accettato o contenuto diverso dall'estensione."""


# --------------------------------------------------------------------------------------------------------------- nomi

def pulisci(testo: Any, massimo: int = 60) -> str:
    """Testo adatto al nome di una cartella o di un file su una condivisione Windows (accenti ammessi)."""
    t = re.sub(r"\s+", " ", _VIETATI.sub(" ", str(testo or ""))).strip(" .")
    return t[:massimo].rstrip(" .")


def _parti(percorso: str) -> list[str]:
    """Segmenti di un percorso relativo; rifiuta «..», nomi nascosti e caratteri non ammessi."""
    parti = [p for p in percorso.replace("\\", "/").split("/") if p not in ("", ".")]
    for p in parti:
        if p.startswith(".") or _VIETATI.search(p) or p != p.strip():
            raise PercorsoNonAmmesso(f"Nome di cartella o di file non ammesso: «{p}»")
    return parti


# -------------------------------------------------------------------------------------------------------------- radici

def _reti() -> list[tuple[str, Path]]:
    """Condivisioni di rete montate sul server: [("//server/condivisione", Path("/mnt/..."))], la più lunga prima."""
    voci = []
    for voce in (os.environ.get(AMBIENTE_RETE) or "").split(";"):
        rete, sep, locale = voce.partition("=")
        rete = "//" + rete.strip().replace("\\", "/").strip("/")
        if sep and len(rete) > 2 and locale.strip() and not re.match(r"//[A-Za-z]:", rete):
            voci.append((rete, Path(locale.strip())))
    return sorted(voci, key=lambda v: -len(v[0]))


def _dischi() -> list[tuple[str, Path]]:
    """Dischi di rete degli uffici montati sul server: [("T:", Path("/mnt/..."))]."""
    voci = [v.partition("=") for v in (os.environ.get(AMBIENTE_RETE) or "").split(";")]
    return [(a.strip()[:2].upper(), Path(b.strip())) for a, _, b in voci if re.fullmatch(r"[A-Za-z]:[\\/]?", a.strip()) and b.strip()]


def _base(percorso: str) -> tuple[Path, str, str]:
    """(cartella montata, prefisso da salvare, resto) di un percorso salvato o dell'ambito."""
    p = (percorso or "").strip()
    for disco, locale in _dischi():
        if p[:2].lower() == disco.lower() and p[2:3] in ("", "\\", "/"):
            return locale, disco + "/", p[2:]
    if p.startswith(("\\\\", "//")):
        rete = "//" + p.replace("\\", "/").strip("/")
        for prefisso, locale in _reti():
            if rete.lower() == prefisso.lower() or rete.lower().startswith(prefisso.lower() + "/"):
                return locale, prefisso + "/", rete[len(prefisso):]
        raise ArchivioNonDisponibile(
            f"«{percorso}» è un percorso di rete che il server di AURA non vede. Indica il percorso relativo all'archivio "
            f"({DOVE}) oppure chiedi all'amministratore di montare la condivisione e di indicarla in {AMBIENTE_RETE}")
    if re.match(r"^[A-Za-z]:", p):
        raise ArchivioNonDisponibile(
            f"«{percorso}» è un disco di un computer: il server di AURA non lo vede. Chiedi all'amministratore di montare la condivisione e di "
            f"indicarla in {AMBIENTE_RETE}, oppure scrivi il percorso relativo all'archivio ({DOVE})")
    if p.startswith(("/", "\\")):
        raise ArchivioNonDisponibile(f"«{percorso}» non è un percorso relativo all'archivio: togli la barra iniziale ({DOVE})")
    return percorsi.radice(), "", p


def _dentro(base: Path, parti: list[str]) -> Path:
    """base/parti, che deve restare dentro base anche seguendo i collegamenti."""
    finale = base.joinpath(*parti)
    b = base.resolve()
    if finale.resolve() != b and b not in finale.resolve().parents:
        raise PercorsoNonAmmesso("Percorso fuori dalla cartella dell'archivio")
    return finale


@dataclass(frozen=True)
class Radice:
    """Cartella dei documenti di un ambito: [cartella] sul disco, [salvato] com'è scritta nelle righe."""

    cartella: Path
    salvato: str  # relativo all'archivio ("MANUTENZIONE/Nord") o "//server/condivisione/..."

    def salva(self, file: Path) -> str:
        """Percorso del file da scrivere nella riga."""
        return "/".join(x for x in (self.salvato, file.relative_to(self.cartella).as_posix()) if x)


def radice_ambito(percorso: str | None, ambito: str) -> Radice:
    """La cartella dell'ambito. ArchivioNonDisponibile con il motivo se manca o non si vede: niente ripieghi."""
    if not (percorso or "").strip():
        raise ArchivioNonDisponibile(
            f"L'ambito «{ambito}» non ha la cartella dei documenti della manutenzione: compilala in {DOVE}. Nessun file è stato salvato")
    base, prefisso, resto = _base(percorso or "")
    if not base.is_dir():
        raise ArchivioNonDisponibile(f"L'archivio non è montato sul server di AURA ({base}): avvisa l'amministratore")
    try:
        parti = _parti(resto)
        cartella = _dentro(base, parti)
    except PercorsoNonAmmesso as e:
        raise ArchivioNonDisponibile(f"Cartella dell'ambito «{ambito}» non valida: {e} ({DOVE})") from e
    if not parti and not prefisso:
        raise ArchivioNonDisponibile(f"La cartella dell'ambito «{ambito}» non può essere tutto l'archivio: indica una sottocartella ({DOVE})")
    return Radice(cartella, (prefisso + "/".join(parti)).rstrip("/"))


def file_salvato(percorso: str) -> Path:
    """Il file di una riga di mt_documenti, dal percorso salvato (che non dipende dalla suddivisione né dall'ambito)."""
    base, _, resto = _base(percorso)
    parti = _parti(resto)
    if not parti:
        raise PercorsoNonAmmesso("Percorso del file vuoto")
    return _dentro(base, parti)


# ------------------------------------------------------------------------------------------------------ suddivisione

def codice_nel_nome(nome: str, codici: Container[str]) -> str | None:
    """Il primo codice di sede scritto nel nome come parola intera: «d_1ABC città», «1ABC-UPS0001», «1 ABC Ospedale» sì,
    «12 ABC» sì (ambito 12), «1ABCD» no. In testa vale anche il prefisso attaccato di distretto o territorio: «d1ABC», «t1ABC». [codici] in maiuscolo."""
    parole = re.findall(r"[^\W_]+", nome.upper())
    for i, p in enumerate(parole):
        if p in codici:
            return p
        if len(p) <= 2 and i + 1 < len(parole) and len(parole[i + 1]) == 3 and p + parole[i + 1] in codici:  # «1 2ABC» è 2ABC
            return p + parole[i + 1]
        if i == 0 and p[0] in "DT" and p[1:] in codici:
            return p[1:]
    return None


def _sottocartelle(madre: Path) -> list[str]:
    try:
        return sorted((p.name for p in madre.iterdir() if p.is_dir() and not p.name.startswith(".")), key=str.lower)
    except FileNotFoundError:
        return []
    except OSError as e:
        raise ArchivioNonDisponibile(f"Cartella non leggibile: {madre} ({e.strerror or type(e).__name__})") from e


def _esistente(madre: Path, nome: str) -> str:
    """[nome], o la cartella che c'è già scritta con altre maiuscole (il server le distingue, Windows no)."""
    return next((n for n in _sottocartelle(madre) if n.lower() == nome.lower()), nome)


def _cartella_codice(madre: Path, codice: str) -> str:
    """La cartella con quel codice nel nome, o una nuova con il solo codice (padiglioni)."""
    codice = pulisci(codice, 20)
    if not codice:
        raise PercorsoNonAmmesso("Codice non valido")
    return next((n for n in _sottocartelle(madre) if codice_nel_nome(n, {codice.upper()})), codice)


@dataclass(frozen=True)
class DatiSede:
    """Quello che serve per riconoscere o nominare la cartella di una sede. [codici]: tutti i codici delle sedi."""

    codice: str
    denominazione: str = ""
    comune: str = ""
    categoria: str = ""
    codici: frozenset[str] = frozenset()


def _sede_dei_figli(cartella: Path, codici: Container[str]) -> str | None:
    """Il codice comune alle sottocartelle di una cartella che non lo ha nel nome («Ospedale città UPS/1ABC-UPS0001»)."""
    trovati = {c for n in _sottocartelle(cartella) if (c := codice_nel_nome(n, codici))}
    return trovati.pop() if len(trovati) == 1 else None


def cartella_sede(ambito: Path, materia: Path, s: DatiSede) -> str:
    """Cartella della sede dentro quella della materia. Nell'ordine: quella che c'è (prima chi comincia con il codice o
    con il prefisso «d_», «t_» o «d», «t»), quella che contiene solo oggetti della sede, il nome che la sede ha già nelle altre
    cartelle dell'ambito, un nome nuovo: codice e comune per gli ospedali, «d_» o «t_», codice e denominazione per distretti
    e territorio, codice e denominazione per le altre."""
    codice = pulisci(s.codice, 20)
    if not codice:
        raise PercorsoNonAmmesso("Codice della sede non valido")
    uno, codici = {codice.upper()}, s.codici or frozenset({codice.upper()})
    in_testa = re.compile(rf"([a-z]_|[dt])?{re.escape(codice)}(?![^\W_])", re.I)
    nomi = _sottocartelle(materia)
    con_codice = [n for n in nomi if codice_nel_nome(n, uno)]
    if con_codice:
        return min(con_codice, key=lambda n: (in_testa.match(n) is None, len(n)))
    if n := next((n for n in nomi if _sede_dei_figli(materia / n, codici) == codice.upper()), None):
        return n
    altrove = Counter(n for m in _sottocartelle(ambito) for n in _sottocartelle(ambito / m) if in_testa.match(n))
    if altrove:
        return min(altrove, key=lambda n: (-altrove[n], len(n), n))
    if s.categoria == "ospedale" and s.comune:
        return f"{codice} {pulisci(s.comune).lower()}"
    prefisso = {"distretto": "d_", "territorio": "t_"}.get(s.categoria, "")
    return pulisci(f"{prefisso}{codice} {s.denominazione}", 80)


def cartella_materia(radice: Radice, materia: str) -> Path:
    """La cartella fissa della materia nell'ambito (può non esistere ancora)."""
    if materia not in CARTELLE:
        raise ArchivioNonDisponibile(f"Per «{MATERIE.get(materia, materia)}» non è stata indicata una cartella dell'archivio: il file non è stato salvato")
    return radice.cartella / _esistente(radice.cartella, CARTELLE[materia])


def sottocartelle(cartella: Path, livelli: int = 3, massimo: int = 200) -> list[str]:
    """Le sottocartelle già presenti, relative, fino a [livelli] di profondità (per scegliere dove caricare)."""
    uscita: list[str] = []

    def scendi(qui: Path, rel: str, n: int) -> None:
        for nome in _sottocartelle(qui):
            if len(uscita) >= massimo:
                return
            uscita.append(rel + nome)
            if n > 1:
                scendi(qui / nome, rel + nome + "/", n - 1)

    scendi(cartella, "", livelli)
    return uscita


def destinazioni(radice: Radice, materia: str, trovate: list[str], predefinita: Path) -> list[str]:
    """Cartelle fra cui sceglie chi carica: quelle della sede e le loro sottocartelle, relative alla materia, senza la
    predefinita."""
    base = cartella_materia(radice, materia)
    prima = predefinita.relative_to(base).as_posix()
    tutte = [prima] * predefinita.is_dir() + [c for c in trovate if c != prima]
    uscita = [x for c in tutte for x in (c, *(f"{c}/{s}" for s in sottocartelle(base / c, 2, 60)))]
    return [x for x in dict.fromkeys(uscita) if x != prima][:300]


def indice(radice: Radice, materia: str, codici: Container[str]) -> dict[str, Any]:
    """Dove sono i documenti di ogni sede nella cartella di una materia: {"sedi": {codice: {"cartelle": [...], "file": [...]}},
    "altre": [cartelle del primo livello senza una sede]}. Una cartella riconosciuta non si apre oltre; nelle altre si
    scende di LIVELLI_INDICE livelli, cercando il codice anche nel nome dei file. Percorsi relativi alla materia."""
    base = cartella_materia(radice, materia)
    sedi: dict[str, dict[str, list[Any]]] = {}
    altre: list[str] = []
    viste = 0

    def di(codice: str) -> dict[str, list[Any]]:
        return sedi.setdefault(codice, {"cartelle": [], "file": []})

    def scendi(cartella: Path, rel: str, livello: int) -> bool:
        """True se ha trovato almeno una sede."""
        nonlocal viste
        viste += 1
        trovata = False
        try:
            with os.scandir(cartella) as voci:
                nomi = sorted(((v.name, v.is_dir(follow_symlinks=False), v) for v in voci if not v.name.startswith((".", "~$"))), key=lambda x: x[0].lower())
        except OSError as e:
            if not rel:
                raise ArchivioNonDisponibile(f"Cartella non leggibile: {cartella} ({e.strerror or type(e).__name__})") from e
            return False
        for nome, e_cartella, voce in nomi:
            c = codice_nel_nome(nome, codici)
            if not e_cartella:
                if c and rel and Path(nome).suffix.lower() not in _DI_SERVIZIO:
                    st = voce.stat()
                    di(c)["file"].append({"nome": nome, "percorso": rel + nome, "byte": st.st_size, "data": datetime.fromtimestamp(st.st_mtime).date().isoformat()})
                    trovata = True
                continue
            if c or (not rel and (c := _sede_dei_figli(cartella / nome, codici))):
                di(c)["cartelle"].append(rel + nome)
                trovata = True
                continue
            sotto = livello < LIVELLI_INDICE and viste < MAX_INDICE and scendi(cartella / nome, rel + nome + "/", livello + 1)
            trovata = trovata or sotto
            if not rel:
                altre.append(nome)
        return trovata

    if base.is_dir():
        scendi(base, "", 1)
    return {"sedi": sedi, "altre": altre}


def cartella_documento(radice: Radice, contesto: dict[str, Any], modello: str | None = None, sottocartella: str = "") -> Path:
    """Cartella del documento secondo la SUDDIVISIONE. [contesto]: sede = DatiSede, padiglione = (codice, nome) o None; materia =
    chiave di MATERIE; registro, tipo, riga = testo; data = data del documento. [sottocartella]: scelta da chi
    carica al posto della suddivisione, relativa alla cartella della materia; deve esserci già."""
    if parti := _parti(sottocartella or ""):
        scelta = _dentro(cartella_materia(radice, str(contesto.get("materia"))), parti)
        if not scelta.is_dir():
            raise PercorsoNonAmmesso("La cartella scelta non esiste")
        return scelta
    qui = radice.cartella
    for livello in (modello or SUDDIVISIONE).split("/"):
        valori: dict[str, str] = {}
        for s in re.findall(r"{(\w+)}", livello):
            if s not in SEGNAPOSTO:
                raise PercorsoNonAmmesso(f"Segnaposto sconosciuto nella suddivisione delle cartelle: {{{s}}}")
            v = contesto.get(s)
            if s == "sede":
                valori[s] = cartella_sede(radice.cartella, qui, v) if v else ""
            elif s == "padiglione":
                valori[s] = _cartella_codice(qui, v[0]) if v else ""
            elif s == "cartella":
                valori[s] = cartella_materia(Radice(qui, ""), str(contesto.get("materia"))).name
            elif s == "materia":
                valori[s] = pulisci(MATERIE.get(str(v), v))
            elif s == "anno":
                valori[s] = str((contesto.get("data") or date.today()).year)
            else:
                valori[s] = pulisci(v)
        nome = pulisci(livello.format(**valori), 150)
        if nome:
            qui = qui / nome
    return _dentro(radice.cartella, list(qui.relative_to(radice.cartella).parts))


def nome_file(originale: str, tipo: str, quando: date) -> str:
    p = Path(re.split(r"[\\/]", originale or "")[-1])
    est = p.suffix.lower()
    base = p.name[: len(p.name) - len(p.suffix)]
    if est == ".p7m" and Path(base).suffix.lower() in CARICABILI:  # «verbale.pdf.p7m»
        est, base = Path(base).suffix.lower() + est, Path(base).stem
    return NOME_FILE.format(data=f"{quando:%Y%m%d}", tipo=pulisci(tipo, 30).replace(" ", "-"), nome=pulisci(base, 80) or "documento") + est


# -------------------------------------------------------------------------------------------------- lettura, scrittura

def controlla_contenuto(nome: str, contenuto: bytes) -> str:
    """Estensione ammessa e contenuto che le corrisponde; FileNonAmmesso altrimenti."""
    est = Path(nome or "").suffix.lower()
    if est not in CARICABILI:
        raise FileNonAmmesso(f"«{nome}»: formato non ammesso ({elenco(CARICABILI)})")
    if not contenuto:
        raise FileNonAmmesso(f"«{nome}»: il file è vuoto")
    giusto = (tipo_reale(contenuto) == est if est in UFFICIO
              else any(contenuto.startswith(f) for f in _FIRME[est]) if est in _FIRME else True)  # fmt: skip
    if not giusto:
        raise FileNonAmmesso(f"«{nome}»: il contenuto non corrisponde all'estensione")
    return est


def impronta(file: Path | BinaryIO) -> str:
    h = hashlib.sha256()
    f = file.open("rb") if isinstance(file, Path) else file
    try:
        for blocco in iter(lambda: f.read(1 << 20), b""):
            h.update(blocco)
    finally:
        if isinstance(file, Path):
            f.close()
    return h.hexdigest()


@dataclass(frozen=True)
class Scritto:
    file: Path
    sha256: str
    byte: int
    nuovo: bool = True  # False: c'era già un file uguale


def scrivi(cartella: Path, nome: str, contenuto: bytes) -> Scritto:
    """Scrive il file senza mai coprirne un altro: O_EXCL sul nome, con _2, _3... se c'è già (anche fra due caricamenti
    contemporanei). Con lo stesso nome e lo stesso contenuto si usa quello che c'è."""
    if _VIETATI.search(nome) or nome.startswith(".") or not nome:
        raise PercorsoNonAmmesso(f"Nome di file non ammesso: «{nome}»")
    sha = hashlib.sha256(contenuto).hexdigest()
    try:
        cartella.mkdir(parents=True, exist_ok=True)
        punto = nome.find(".", 1) if nome.lower().endswith(".p7m") else nome.rfind(".")
        stelo, est = (nome[:punto], nome[punto:]) if punto > 0 else (nome, "")
        for n in range(1, 1000):
            file = cartella / (nome if n == 1 else f"{stelo}_{n}{est}")
            try:
                f = file.open("xb")
            except FileExistsError:
                if file.is_file() and file.stat().st_size == len(contenuto) and impronta(file) == sha:
                    return Scritto(file, sha, len(contenuto), False)
                continue
            try:
                with f:
                    f.write(contenuto)
            except BaseException:
                file.unlink(missing_ok=True)  # solo il file appena creato qui, rimasto a metà
                raise
            return Scritto(file, sha, len(contenuto))
    except OSError as e:
        raise ArchivioNonDisponibile(f"Non si può scrivere nella cartella {cartella}: {e.strerror or type(e).__name__}") from e
    raise PercorsoNonAmmesso(f"Troppi file con lo stesso nome: «{nome}»")


def sfoglia(radice: Radice, relativo: str = "", tutti: bool = False) -> dict[str, Any]:
    """Cartelle e file (collegabili, o [tutti]) dentro la cartella dell'ambito o di una materia."""
    parti = _parti(relativo or "")
    cartella = _dentro(radice.cartella, parti)
    if not cartella.is_dir():
        if parti:
            raise PercorsoNonAmmesso("Cartella inesistente")
        return {"cartella": "", "cartelle": [], "file": [], "altri": 0}
    cartelle, file, altri = [], [], 0
    base = radice.cartella.resolve()
    try:
        voci = sorted(cartella.iterdir(), key=lambda p: p.name.lower())
    except OSError as e:
        raise ArchivioNonDisponibile(f"Cartella non leggibile: {e.strerror or type(e).__name__}") from e
    for p in voci:
        if p.name.startswith((".", "~$")) or base not in p.resolve().parents:
            continue
        rel = "/".join([*parti, p.name])
        if p.is_dir():
            cartelle.append({"nome": p.name, "percorso": rel})
        elif p.is_file() and (p.suffix.lower() not in _DI_SERVIZIO if tutti else p.suffix.lower() in COLLEGABILI):
            st = p.stat()
            file.append({"nome": p.name, "percorso": rel, "byte": st.st_size, "data": datetime.fromtimestamp(st.st_mtime).date().isoformat()})
    altri = max(0, len(cartelle) - MAX_ELENCO) + max(0, len(file) - MAX_ELENCO)
    return {"cartella": "/".join(parti), "cartelle": cartelle[:MAX_ELENCO], "file": file[:MAX_ELENCO], "altri": altri}


def file_in(radice: Radice, relativo: str) -> Path:
    """Un file di qualunque formato dentro la cartella."""
    parti = _parti(relativo or "")
    if not parti:
        raise PercorsoNonAmmesso("Scegli un file")
    return _dentro(radice.cartella, parti)


def file_da_collegare(radice: Radice, relativo: str) -> Path:
    """Il file già presente nella cartella dell'ambito."""
    parti = _parti(relativo or "")
    if not parti:
        raise PercorsoNonAmmesso("Scegli un file")
    file = _dentro(radice.cartella, parti)
    if not file.is_file():
        raise PercorsoNonAmmesso("File inesistente nella cartella dell'ambito")
    if file.suffix.lower() not in COLLEGABILI:
        raise FileNonAmmesso(f"«{file.name}»: formato non ammesso ({elenco(COLLEGABILI)})")
    return file


def elimina(percorso: str) -> None:
    """Cancella il file di un documento, dopo la conferma dell'utente. Un file che non c'è più va bene così."""
    f = file_salvato(percorso)
    try:
        if f.is_file():
            f.unlink()
    except OSError as e:
        raise ArchivioNonDisponibile(f"Il file non si può cancellare: {e.strerror or type(e).__name__}") from e


def presente(percorso: str) -> tuple[bool, int, str | None]:
    """(il file c'è, byte, motivo se non c'è) senza eccezioni: per gli elenchi e il fascicolo."""
    try:
        f = file_salvato(percorso)
        return (True, f.stat().st_size, None) if f.is_file() else (False, 0, "File non trovato sul disco")
    except (ArchivioNonDisponibile, PercorsoNonAmmesso) as e:
        return False, 0, str(e)
    except OSError as e:
        return False, 0, f"File non leggibile: {e.strerror or type(e).__name__}"

