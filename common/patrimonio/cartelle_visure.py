r"""Cartella delle visure scaricate da SISTER o dalla Consultazione personale (Patrimonio → Visure).

Contratto: progettazione/aura_visure_sister.md, sezione 2 (19/12/2026). La radice è la chiave
`visure` di common/percorsi.py (Amministrazione → Configurazione → Percorsi, predefinita `VISURE`):

    VISURE \ <numero>_<Ambito> \ <CODICE>_<Denominazione> \ aggiornata | storica | mappe
    VISURE \ _prove \ <utente AURA> \ aggiornata | storica | mappe       (canale personale, immobili senza sede)

- la cartella della sede si **riusa** se ne esiste già una che inizia con `<CODICE>_` (la
  denominazione può cambiare, la cartella no); lo stesso per l'ambito con `<numero>_`;
- nome del file: `<BELFIORE>[<sezione>]_F<foglio>_P<particella>[_S<sub>]_<F|T>_<tipo>_<AAAAMMGG>.<ext>`;
  con lo stesso nome e un'impronta diversa si aggiunge `_2`, `_3`…, con la stessa impronta non si riscrive;
- `indice.json` in ogni cartella di sede (e di prova): file, documento, immobile, sha256, byte, data,
  utente, lavoro;
- scritture atomiche: file temporaneo nella stessa cartella e `os.replace`.

Le funzioni sono sincrone (file system): le rotte le chiamano con `asyncio.to_thread` quando servono.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from common.percorsi import PercorsoNonValido

CHIAVE = "visure"  # chiave di common/percorsi.py
PROVE = "_prove"
INDICE = "indice.json"
TEMPORANEI = ".temporanei"  # file in arrivo dal servizio (stesso file system della destinazione)
MAX_DENOMINAZIONE = 60

# documento -> (sottocartella, tipo nel nome del file)
DOCUMENTI: dict[str, tuple[str, str]] = {
    "attuale_pdf": ("aggiornata", "attuale"),
    "attuale_xml": ("aggiornata", "attuale"),
    "storica_pdf": ("storica", "storica"),
    "storica_xml": ("storica", "storica"),
    "planimetria": ("mappe", "planimetria"),
    "elaborato": ("mappe", "elaborato"),
    "mappa": ("mappe", "mappa"),
    "mappa_vettoriale": ("mappe", "mappa_vettoriale"),
}
SOTTOCARTELLE = ("aggiornata", "storica", "mappe")
FORMATI = ("pdf", "xml", "cxf", "dxf", "zip")  # formati attesi (visure_documenti.formato)
_ESTENSIONE = re.compile(r"^[a-z0-9]{1,5}$")
# caratteri ammessi nei nomi delle cartelle: quelli di common/percorsi._SEGMENTO
_NON_AMMESSI = re.compile(r"[^A-Za-z0-9À-ÿ _.\-]")
_SPAZI = re.compile(r"\s+")


class CartellaVisureNonValida(PercorsoNonValido):
    """Percorso fuori dalla cartella delle visure o nome non ammesso."""


# --------------------------------------------------------------------------- nomi

def pulisci(testo: Any, massimo: int = MAX_DENOMINAZIONE) -> str:
    """Testo adatto a un nome di cartella (condivisione Windows): i caratteri non ammessi
    diventano spazi, gli spazi si riducono, al massimo `massimo` caratteri, niente punti o spazi
    in fondo (Windows li toglie) né "." / ".." da soli."""
    t = _SPAZI.sub(" ", _NON_AMMESSI.sub(" ", str(testo or ""))).strip()
    t = t[:massimo].rstrip(" .")
    return "" if t in (".", "..") else t


def nome_ambito(numero: int | str, nome: str | None) -> str:
    n = pulisci(numero, 5)
    if not n:
        raise CartellaVisureNonValida("Ambito senza numero")
    nome_pulito = pulisci(nome)
    return f"{n}_{nome_pulito}" if nome_pulito else f"{n}_"


def nome_sede(codice: str, denominazione: str | None) -> str:
    c = pulisci(codice, 10).replace(" ", "")
    if not c:
        raise CartellaVisureNonValida("Sede senza codice")
    d = pulisci(denominazione)
    return f"{c}_{d}" if d else f"{c}_"


def _token(v: Any) -> str:
    """Parte del nome del file (foglio, particella, subalterno, sezione): solo lettere e cifre."""
    t = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "", t).upper()


def nome_file(documento: str, immobile: dict[str, Any], estensione: str, quando: date | datetime | None = None) -> str:
    """`<BELFIORE>[<sezione>]_F<foglio>_P<particella>[_S<sub>]_<F|T>_<tipo>_<AAAAMMGG>.<ext>`.
    Senza Belfiore si usa il nome del comune (ripulito)."""
    if documento not in DOCUMENTI:
        raise CartellaVisureNonValida(f"Documento sconosciuto: {documento}")
    ext = (estensione or "").lower().lstrip(".")
    if not _ESTENSIONE.match(ext):
        raise CartellaVisureNonValida(f"Estensione non ammessa: {estensione!r}")
    comune = _token(immobile.get("belfiore")) or _token(immobile.get("comune")) or "X"
    sezione = _token(immobile.get("sezione"))
    foglio, particella = _token(immobile.get("foglio")), _token(immobile.get("particella"))
    if not foglio or not particella:
        raise CartellaVisureNonValida("Immobile senza foglio o particella")
    parti = [f"{comune}{sezione}", f"F{foglio}", f"P{particella}"]
    if sub := _token(immobile.get("subalterno")):
        parti.append(f"S{sub}")
    catasto = _token(immobile.get("catasto"))[:1]
    parti += [catasto if catasto in ("F", "T") else "FT", DOCUMENTI[documento][1], (quando or date.today()).strftime("%Y%m%d")]
    return f"{'_'.join(parti)}.{ext}"


def sottocartella(documento: str) -> str:
    if documento not in DOCUMENTI:
        raise CartellaVisureNonValida(f"Documento sconosciuto: {documento}")
    return DOCUMENTI[documento][0]


def formato(estensione: str | None) -> str:
    e = (estensione or "").lower().lstrip(".")
    return e if e in FORMATI else (e[:5] or "bin")


# --------------------------------------------------------------------------- cartelle

def _esistente(cartella: Path, prefisso: str) -> Path | None:
    """Prima cartella (in ordine di nome) di `cartella` che inizia con `prefisso`."""
    if not cartella.is_dir():
        return None
    trovate = sorted(p for p in cartella.iterdir() if p.is_dir() and p.name.startswith(prefisso))
    return trovate[0] if trovate else None


def cartella_ambito(radice: Path, numero: int | str, nome: str | None, crea: bool = True) -> Path | None:
    nuovo = nome_ambito(numero, nome)
    prefisso = nuovo.split("_", 1)[0] + "_"
    trovata = _esistente(radice, prefisso)
    if trovata is not None:
        return trovata
    if not crea:
        return None
    p = radice / nuovo
    p.mkdir(parents=True, exist_ok=True)
    return p


def cartella_sede(radice: Path, ambito_numero: int | str, ambito_nome: str | None, codice: str,
                  denominazione: str | None, crea: bool = True) -> Path | None:  # fmt: skip
    """Cartella della sede (con le tre sottocartelle se `crea`); None se manca e `crea` è falso."""
    ambito = cartella_ambito(radice, ambito_numero, ambito_nome, crea)
    if ambito is None:
        return None
    nuovo = nome_sede(codice, denominazione)
    trovata = _esistente(ambito, nuovo.split("_", 1)[0] + "_")
    if trovata is None:
        if not crea:
            return None
        trovata = ambito / nuovo
    if crea:
        for s in SOTTOCARTELLE:
            (trovata / s).mkdir(parents=True, exist_ok=True)
    return trovata


def nome_prove(utente: str) -> str:
    n = pulisci(utente).replace(" ", "_")
    if not n:
        raise CartellaVisureNonValida("Utente senza nome")
    return n


def cartella_prove(radice: Path, utente: str, crea: bool = True) -> Path | None:
    p = radice / PROVE / nome_prove(utente)
    if crea:
        for s in SOTTOCARTELLE:
            (p / s).mkdir(parents=True, exist_ok=True)
    elif not p.is_dir():
        return None
    return p


def confinato(radice: Path, relativo: str) -> Path:
    """Percorso dentro la radice delle visure: rifiuta percorsi assoluti, "..", segmenti vuoti o
    nascosti, collegamenti che escono dalla radice."""
    testo = (relativo or "").replace("\\", "/").strip()
    if not testo or testo.startswith("/") or re.match(r"^[A-Za-z]:", testo) or "\x00" in testo:
        raise CartellaVisureNonValida("Percorso non ammesso")
    parti = testo.split("/")  # segmenti grezzi: niente vuoti, ".", ".." né nascosti
    if any(p in ("", ".", "..") or p.startswith(".") for p in parti):
        raise CartellaVisureNonValida("Percorso non ammesso")
    base = radice.resolve()
    finale = (base / Path(*parti)).resolve()
    if finale == base or base not in finale.parents:
        raise CartellaVisureNonValida("Percorso fuori dalla cartella delle visure")
    return finale


def relativo(radice: Path, percorso: Path) -> str:
    return percorso.resolve().relative_to(radice.resolve()).as_posix()


# --------------------------------------------------------------------------- scrittura

def impronta(percorso: Path) -> str:
    h = hashlib.sha256()
    with percorso.open("rb") as f:
        for blocco in iter(lambda: f.read(1 << 20), b""):
            h.update(blocco)
    return h.hexdigest()


def _temporaneo(cartella: Path, nome: str) -> Path:
    fd, nome_tmp = tempfile.mkstemp(prefix=f".{nome}.", suffix=".tmp", dir=cartella)
    os.close(fd)
    return Path(nome_tmp)


def scrivi_atomico(destinazione: Path, contenuto: bytes) -> None:
    destinazione.parent.mkdir(parents=True, exist_ok=True)
    tmp = _temporaneo(destinazione.parent, destinazione.name)
    try:
        tmp.write_bytes(contenuto)
        os.replace(tmp, destinazione)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def cartella_temporanei(radice: Path) -> Path:
    """Cartella dei file in arrivo dal servizio (nascosta, dentro la radice: stesso file system)."""
    p = radice / TEMPORANEI
    p.mkdir(parents=True, exist_ok=True)
    return p


@dataclass
class Archiviato:
    percorso: Path  # assoluto
    sha256: str
    byte: int
    nuovo: bool  # False: c'era già un file uguale (stesso nome e stessa impronta)


def archivia(cartella: Path, documento: str, nome: str, sorgente: bytes | Path) -> Archiviato:
    """Mette il file nella sottocartella del documento: con lo stesso nome e la stessa impronta
    non si riscrive; con un'impronta diversa si prova `_2`, `_3`…  `sorgente` può essere un file
    temporaneo (viene spostato o copiato e poi tolto)."""
    if "/" in nome or "\\" in nome or nome.startswith(".") or not nome:
        raise CartellaVisureNonValida(f"Nome di file non ammesso: {nome!r}")
    dentro = cartella / sottocartella(documento)
    dentro.mkdir(parents=True, exist_ok=True)
    if isinstance(sorgente, Path):
        sha, byte = impronta(sorgente), sorgente.stat().st_size
    else:
        sha, byte = hashlib.sha256(sorgente).hexdigest(), len(sorgente)
    base = Path(nome)
    n = 1
    while True:
        candidato = dentro / (nome if n == 1 else f"{base.stem}_{n}{base.suffix}")
        if not candidato.exists():
            break
        if candidato.is_file() and impronta(candidato) == sha:
            if isinstance(sorgente, Path):
                sorgente.unlink(missing_ok=True)
            return Archiviato(candidato, sha, byte, False)
        n += 1
    if isinstance(sorgente, Path):
        tmp = _temporaneo(dentro, candidato.name)
        try:
            try:
                os.replace(sorgente, tmp)  # stesso file system: spostamento immediato
            except OSError:
                shutil.copyfile(sorgente, tmp)
                sorgente.unlink(missing_ok=True)
            os.replace(tmp, candidato)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    else:
        scrivi_atomico(candidato, sorgente)
    return Archiviato(candidato, sha, byte, True)


# --------------------------------------------------------------------------- indice.json

def leggi_indice(cartella: Path) -> list[dict[str, Any]]:
    try:
        d = json.loads((cartella / INDICE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    file = d.get("file") if isinstance(d, dict) else None
    return [x for x in file if isinstance(x, dict)] if isinstance(file, list) else []


def aggiorna_indice(cartella: Path, voce: dict[str, Any]) -> None:
    """Aggiunge (o sostituisce, per lo stesso file) la voce dell'indice della cartella di sede."""
    voci = [x for x in leggi_indice(cartella) if x.get("file") != voce.get("file")]
    voci.append(voce)
    voci.sort(key=lambda x: str(x.get("file")))
    contenuto = json.dumps({"versione": 1, "aggiornato": datetime.now().isoformat(timespec="seconds"), "file": voci},
                           ensure_ascii=False, indent=1).encode("utf-8")  # fmt: skip
    scrivi_atomico(cartella / INDICE, contenuto)


def voce_indice(cartella: Path, a: Archiviato, documento: str, immobile: dict[str, Any], *, utente: str | None,
                lavoro: int | str | None, quando: datetime | None = None) -> dict[str, Any]:  # fmt: skip
    return {
        "file": relativo(cartella, a.percorso), "documento": documento,
        "immobile": {k: immobile.get(k) for k in ("catasto", "belfiore", "comune", "sezione", "foglio", "particella", "subalterno")},
        "sha256": a.sha256, "byte": a.byte, "data": (quando or datetime.now()).isoformat(timespec="seconds"),
        "utente": utente, "lavoro": lavoro,
    }  # fmt: skip


# --------------------------------------------------------------------------- elenco

def elenca(cartella: Path) -> list[dict[str, Any]]:
    """File delle tre sottocartelle (niente file nascosti o temporanei), per sottocartella e nome."""
    uscita = []
    for s in SOTTOCARTELLE:
        d = cartella / s
        if not d.is_dir():
            continue
        for p in sorted(d.iterdir()):
            if not p.is_file() or p.name.startswith("."):
                continue
            st = p.stat()
            quando = datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")
            uscita.append({"sottocartella": s, "nome": p.name, "byte": st.st_size, "data": quando})
    return uscita


def scrivibile(radice: Path) -> tuple[bool, str | None]:
    """La radice esiste (o si crea) e ci si può scrivere: prova con un file temporaneo."""
    try:
        radice.mkdir(parents=True, exist_ok=True)
        tmp = _temporaneo(radice, "prova")
        tmp.unlink()
        return True, None
    except OSError as e:
        return False, f"{type(e).__name__}: {e}"
