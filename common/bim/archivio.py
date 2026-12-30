"""File della voce BIM nella cartella «bim» dell'archivio montato (common/percorsi.py, predefinita BIM):

    <bim>/<sede o _senza_sede>/<modello_id>/v<NN>/{originale.ifc, modello.frag, indice.json.gz}
    <bim>/_giornale/<contratto_id>/<pagina>/<uuid>.<ext>      allegati del giornale dei lavori
    <bim>/_segnalazioni/<segnalazione>/<uuid>.<ext>           allegati delle segnalazioni
    <bim>/.caricamenti/<id>/{parziale, <n>.ok}                caricamenti a pezzi in corso

Regole: nel database solo percorsi relativi; ogni percorso si risolve (link simbolici compresi) e deve restare sotto
la sua radice; i file grandi si leggono e si scrivono a blocchi, mai interi in memoria; si scrive in un file
provvisorio e poi si rinomina. Le funzioni sono sincrone: dall'API e dal worker vanno chiamate con asyncio.to_thread.
"""

from __future__ import annotations

import errno
import gzip
import hashlib
import json
import logging
import math
import os
import re
import shutil
import threading
import uuid
import zipfile
from collections import OrderedDict
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

log = logging.getLogger("common.bim.archivio")

BLOCCO = 1024 * 1024
PEZZO = 8 * 1024 * 1024
MARGINE_DISCO = 256 * 1024 * 1024  # spazio che resta sempre libero
MAX_INDICE = 1024 * 1024 * 1024  # JSON decompresso
ORIGINALE, FRAG, INDICE = "originale.ifc", "modello.frag", "indice.json.gz"
CARICAMENTI, GIORNALE, SEGNALAZIONI, SENZA_SEDE = ".caricamenti", "_giornale", "_segnalazioni", "_senza_sede"
ESTENSIONI = (".ifc", ".ifczip")
_ID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")


class ErroreArchivio(Exception):
    """Messaggio per l'utente; `stato` = codice HTTP. `temporaneo`: ritentare può servire (cartella non montata)."""

    def __init__(self, messaggio: str, stato: int = 422, temporaneo: bool = False):
        super().__init__(messaggio)
        self.stato = stato
        self.temporaneo = temporaneo


def spiega(e: OSError, base: Path) -> ErroreArchivio:
    """Errore del sistema in parole dell'utente (senza il percorso intero del file)."""
    if e.errno in (errno.EROFS, errno.EACCES, errno.EPERM):
        return ErroreArchivio(f"La cartella {base} è in sola lettura per AURA: serve il permesso di scrittura", 503, True)
    if e.errno in (errno.ENOSPC, errno.EDQUOT):
        return ErroreArchivio(f"Spazio esaurito nella cartella {base}", 507, True)
    if e.errno in (errno.ENOTCONN, errno.EIO, errno.ESTALE, errno.EHOSTDOWN, errno.ENODEV):
        return ErroreArchivio(f"La cartella {base} non risponde: la condivisione di rete è scollegata", 503, True)
    return ErroreArchivio(f"Errore dell'archivio BIM: {e.strerror or type(e).__name__}", 503, True)


# --- cartelle ------------------------------------------------------------------------------------


def dentro(base: Path, relativo: str) -> Path:
    """Percorso assoluto di [relativo] sotto [base], anche dopo aver seguito i link simbolici."""
    testo = (relativo or "").replace("\\", "/")
    p = PurePosixPath(testo)
    if "\0" in testo or p.is_absolute() or ".." in p.parts or re.match(r"^[A-Za-z]:", testo):
        raise ErroreArchivio("Percorso non ammesso")
    radice = base.resolve()
    pieno = (radice / p).resolve()
    if pieno != radice and radice not in pieno.parents:
        raise ErroreArchivio("Percorso fuori dall'archivio")
    return pieno


def pronta(radice: Path, base: Path, scrittura: bool = False) -> None:
    """La radice deve essere montata; con [scrittura] la cartella «bim» si crea se manca e deve essere scrivibile."""
    if not radice.is_dir():
        raise ErroreArchivio(f"La cartella {radice} non esiste o non è montata: controllare la condivisione dell'archivio "
                             "(AURA_ARCHIVIO_CONTRATTI)", 503, True)  # fmt: skip
    if scrittura:
        try:
            base.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise spiega(e, base) from e
        if not os.access(base, os.W_OK):
            raise ErroreArchivio(f"La cartella {base} è in sola lettura per AURA: serve il permesso di scrittura", 503, True)
    elif not base.is_dir():
        raise ErroreArchivio(f"La cartella {base} non esiste: si crea con il primo caricamento o da Percorsi", 503, True)


def stato_cartella(radice: Path, base: Path) -> dict[str, Any]:
    """Per la configurazione: che cosa c'è e che cosa si può fare, senza creare nulla."""
    dati: dict[str, Any] = {"radice": str(radice), "cartella": str(base), "radice_esiste": radice.is_dir(),
                            "esiste": base.is_dir(), "scrivibile": False, "spazio_libero": None, "messaggio": None}  # fmt: skip
    if not dati["radice_esiste"]:
        dati["messaggio"] = f"La cartella {radice} non esiste o non è montata"
        return dati
    dove = base if dati["esiste"] else radice
    dati["scrivibile"] = os.access(dove, os.W_OK)
    if not dati["scrivibile"]:
        dati["messaggio"] = f"La cartella {dove} è in sola lettura per AURA"
    elif not dati["esiste"]:
        dati["messaggio"] = "La cartella si crea con il primo caricamento"
    try:
        dati["spazio_libero"] = shutil.disk_usage(dove).free
    except OSError:
        pass
    return dati


def controlla_spazio(base: Path, serve: int) -> None:
    try:
        libero = shutil.disk_usage(base).free
    except OSError as e:
        raise spiega(e, base) from e
    if libero < serve + MARGINE_DISCO:
        raise ErroreArchivio(f"Spazio insufficiente nell'archivio: servono {_mb(serve)} MB, liberi {_mb(libero)} MB", 507, True)


def _mb(byte: int) -> int:
    return math.ceil(byte / 1024 / 1024)


def _segmento(testo: str | None) -> str:
    pulito = re.sub(r"[^A-Za-z0-9_-]", "", testo or "")[:40]
    return pulito or SENZA_SEDE


def cartella_versione(sede: str | None, modello_id: str, numero: int) -> str:
    return f"{_segmento(sede)}/{modello_id}/v{numero:02d}"


def naviga(radice: Path, relativo: str, estensioni: tuple[str, ...] = ESTENSIONI) -> dict[str, Any]:
    """Sottocartelle e file (IFC, o con le [estensioni] chieste) di una cartella dell'archivio, per scegliere un file già presente."""
    cartella = dentro(radice, relativo)
    if not radice.is_dir():
        pronta(radice, radice)
    if not cartella.is_dir():
        raise ErroreArchivio("Cartella non trovata", 404)
    cartelle, file, troncato = [], [], False
    try:
        with os.scandir(cartella) as voci:
            for v in voci:
                if v.name.startswith((".", "~$")):
                    continue
                try:
                    if v.is_symlink():
                        dentro(radice, "/".join(x for x in (relativo.strip("/"), v.name) if x))  # un link verso fuori non si mostra
                    if v.is_dir():
                        cartelle.append(v.name)
                    elif v.is_file() and v.name.lower().endswith(estensioni):
                        s = v.stat()
                        file.append({"nome": v.name, "dimensione": s.st_size, "modificato_il": int(s.st_mtime)})
                except (OSError, ErroreArchivio):
                    continue
                if len(cartelle) + len(file) >= 5000:
                    troncato = True
                    break
    except OSError as e:
        raise spiega(e, cartella) from e
    rel = cartella.relative_to(radice.resolve()).as_posix()
    return {"cartella": "" if rel == "." else rel, "cartelle": sorted(cartelle, key=str.lower),
            "file": sorted(file, key=lambda f: f["nome"].lower()), "troncato": troncato}  # fmt: skip


# --- caricamenti a pezzi --------------------------------------------------------------------------


def _caricamento(base: Path, id_: str) -> Path:
    if not _ID.match(id_):
        raise ErroreArchivio("Caricamento non trovato", 404)
    return dentro(base, f"{CARICAMENTI}/{id_}")


def numero_pezzi(dimensione: int, pezzo: int) -> int:
    return max(1, math.ceil(dimensione / pezzo))


def apri_caricamento(base: Path, id_: str) -> None:
    try:
        cartella = _caricamento(base, id_)
        cartella.mkdir(parents=True)
        (cartella / "parziale").touch()
    except OSError as e:
        raise spiega(e, base) from e


def ricevuti(base: Path, id_: str) -> set[int]:
    try:
        return {int(p.stem) for p in _caricamento(base, id_).glob("*.ok") if p.stem.isdigit()}
    except OSError as e:
        raise spiega(e, base) from e


def scrivi_pezzo(base: Path, id_: str, n: int, dimensione: int, pezzo: int, flusso: BinaryIO) -> int:
    """Scrive il pezzo [n] (da 0) al suo posto nel file parziale. Un pezzo si può rimandare. La sua lunghezza deve
    essere quella attesa: una connessione interrotta non lascia un pezzo «ricevuto»."""
    if not 0 <= n < numero_pezzi(dimensione, pezzo):
        raise ErroreArchivio(f"Pezzo {n} fuori dal file: sono {numero_pezzi(dimensione, pezzo)}, numerati da 0")
    atteso = min(pezzo, dimensione - n * pezzo)
    cartella = _caricamento(base, id_)
    segno = cartella / f"{n}.ok"
    try:
        segno.unlink(missing_ok=True)
        with open(cartella / "parziale", "r+b") as f:
            f.seek(n * pezzo)
            scritti = 0
            while blocco := flusso.read(min(BLOCCO, atteso - scritti + 1)):
                if scritti + len(blocco) > atteso:
                    raise ErroreArchivio(f"Pezzo {n} troppo lungo: attesi {atteso} byte")
                f.write(blocco)
                scritti += len(blocco)
        if scritti != atteso:
            raise ErroreArchivio(f"Pezzo {n} incompleto: {scritti} byte su {atteso}. Rimandarlo")
        segno.touch()
    except FileNotFoundError as e:
        raise ErroreArchivio("Caricamento scaduto o annullato: ricominciare", 410) from e
    except OSError as e:
        raise spiega(e, base) from e
    return scritti


def file_caricato(base: Path, id_: str, dimensione: int, pezzo: int) -> Path:
    """Il file completo, se ci sono tutti i pezzi."""
    mancano = set(range(numero_pezzi(dimensione, pezzo))) - ricevuti(base, id_)
    if mancano:
        elenco = ", ".join(map(str, sorted(mancano)[:10]))
        raise ErroreArchivio(f"Caricamento incompleto: mancano {len(mancano)} pezzi ({elenco}{'…' if len(mancano) > 10 else ''})", 409)
    parziale = _caricamento(base, id_) / "parziale"
    if not parziale.is_file() or parziale.stat().st_size != dimensione:
        raise ErroreArchivio("Caricamento scaduto o annullato: ricominciare", 410)
    return parziale


def chiudi_caricamento(base: Path, id_: str) -> None:
    shutil.rmtree(_caricamento(base, id_), ignore_errors=True)


def pulisci_orfani(base: Path, vivi: set[str], ore: int) -> int:
    """Cartelle di caricamento senza riga nel database (es. database ripristinato), ferme da [ore]."""
    import time

    radice = base / CARICAMENTI
    tolte = 0
    if radice.is_dir():
        for c in radice.iterdir():
            if c.is_dir() and not c.is_symlink() and _ID.match(c.name) and c.name not in vivi and c.stat().st_mtime < time.time() - ore * 3600:
                shutil.rmtree(c, ignore_errors=True)
                tolte += 1
    return tolte


# --- originale della versione ----------------------------------------------------------------------


def _apri_ifc(sorgente: Path):
    """(flusso dell'IFC, dimensione, chiusura). Un .ifczip deve contenere un solo .ifc."""
    with open(sorgente, "rb") as f:
        firma = f.read(4)
    if firma[:2] != b"PK":
        return open(sorgente, "rb"), sorgente.stat().st_size, None
    try:
        z = zipfile.ZipFile(sorgente)
    except (zipfile.BadZipFile, OSError) as e:
        raise ErroreArchivio("Il file .ifczip non è un archivio ZIP leggibile") from e
    interni = [i for i in z.infolist() if not i.is_dir() and not i.filename.startswith("__MACOSX/")]
    ifc = [i for i in interni if i.filename.lower().endswith(".ifc")]
    if len(ifc) != 1:
        z.close()
        if any(i.filename.lower().endswith((".ifcxml", ".xml")) for i in interni):
            raise ErroreArchivio("Il file .ifczip contiene un IFC-XML: serve un IFC in formato STEP (.ifc)")
        raise ErroreArchivio(f"Il file .ifczip deve contenere un solo file .ifc (trovati {len(ifc)})")
    if ifc[0].flag_bits & 0x1:
        z.close()
        raise ErroreArchivio("Il file .ifczip è protetto da password")
    try:
        return z.open(ifc[0]), ifc[0].file_size, z
    except (NotImplementedError, RuntimeError, zipfile.BadZipFile) as e:
        z.close()
        raise ErroreArchivio("Il file .ifczip usa una compressione non supportata") from e


def deposita(base: Path, sorgente: Path, cartella: str, massimo: int, atteso: str | None = None) -> tuple[str, int]:
    """Copia l'IFC di [sorgente] (estratto, se è un .ifczip) in <cartella>/originale.ifc: (sha256, dimensione). [atteso]
    è l'impronta dichiarata del file ricevuto. La copia si legge a blocchi, con [massimo] byte anche decompressi."""
    try:
        if atteso and impronta(sorgente) != atteso.lower():
            raise ErroreArchivio("Il file arrivato non è uguale a quello di partenza (impronta SHA-256 diversa): ricaricarlo", 409)
        flusso, dimensione, contenitore = _apri_ifc(sorgente)
        provvisorio: Path | None = None
        try:
            if dimensione > massimo:
                raise ErroreArchivio(f"File troppo grande: {_mb(dimensione)} MB, massimo {_mb(massimo)} MB", 413)
            controlla_spazio(base, dimensione)
            inizio = flusso.read(256)
            if b"ISO-10303-21" not in inizio:
                raise ErroreArchivio("Il file non è un IFC in formato STEP: all'inizio manca «ISO-10303-21»")
            destinazione = dentro(base, f"{cartella}/{ORIGINALE}")
            destinazione.parent.mkdir(parents=True, exist_ok=True)
            provvisorio = destinazione.with_name(f".{uuid.uuid4().hex}.tmp")
            h, n, blocco = hashlib.sha256(), 0, inizio
            with open(provvisorio, "wb") as f:
                while blocco:
                    n += len(blocco)
                    if n > massimo:  # la dimensione dichiarata nello ZIP può essere falsa
                        raise ErroreArchivio(f"File troppo grande: massimo {_mb(massimo)} MB", 413)
                    h.update(blocco)
                    f.write(blocco)
                    blocco = flusso.read(BLOCCO)
                f.flush()
                os.fsync(f.fileno())
            os.replace(provvisorio, destinazione)
            return h.hexdigest(), n
        except (zipfile.BadZipFile, EOFError) as e:
            raise ErroreArchivio("Il file .ifczip è danneggiato") from e
        finally:
            flusso.close()
            if contenitore is not None:
                contenitore.close()
            if provvisorio is not None:
                provvisorio.unlink(missing_ok=True)
    except OSError as e:
        raise spiega(e, base) from e


def impronta(percorso: Path) -> str:
    with open(percorso, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def cartella_arrivo(sede: str | None, modello_id: str) -> str:
    """Dove si copia l'originale prima di avere il numero della versione."""
    return f"{_segmento(sede)}/{modello_id}/.arrivo-{uuid.uuid4().hex}"


def sposta(base: Path, da: str, a: str) -> None:
    try:
        destinazione = dentro(base, a)
        if destinazione.exists():  # una cartella rimasta da un commit fallito non si sovrascrive
            os.rename(destinazione, destinazione.with_name(f"{destinazione.name}.vecchia-{uuid.uuid4().hex[:8]}"))
        os.rename(dentro(base, da), destinazione)
    except OSError as e:
        raise spiega(e, base) from e


def butta(base: Path, cartella: str) -> None:
    """Dopo un deposito non riuscito: l'originale appena copiato e le cartelle rimaste vuote."""
    try:
        c = dentro(base, cartella)
        (c / ORIGINALE).unlink(missing_ok=True)
        c.rmdir()
        c.parent.rmdir()
    except (OSError, ErroreArchivio):
        pass


def salva_risultato(base: Path, cartella: str, estratti: Path) -> None:
    """Mette accanto all'originale modello.frag e indice.json.gz prodotti dal servizio (in [estratti])."""
    destinazione = dentro(base, cartella)
    try:
        for nome, finale in (("modello.frag", FRAG), ("indice.json", INDICE)):
            prov = destinazione / f".{uuid.uuid4().hex}.tmp"
            try:
                with open(estratti / nome, "rb") as da, open(prov, "wb") as a:
                    if finale.endswith(".gz"):
                        with gzip.GzipFile(filename="", mode="wb", fileobj=a, compresslevel=6, mtime=0) as z:
                            shutil.copyfileobj(da, z, BLOCCO)
                    else:
                        shutil.copyfileobj(da, a, BLOCCO)
                    a.flush()
                    os.fsync(a.fileno())
                os.replace(prov, destinazione / finale)
            finally:
                prov.unlink(missing_ok=True)
    except OSError as e:
        raise spiega(e, base) from e


# --- allegati del giornale e delle segnalazioni ------------------------------------------------------


def salva_allegato(base: Path, contratto_id: int, pagina_id: str, estensione: str, flusso: BinaryIO, massimo: int) -> tuple[str, int, str]:
    """(percorso relativo, dimensione, sha256)."""
    return salva_file(base, f"{GIORNALE}/{int(contratto_id)}/{pagina_id}/{uuid.uuid4()}{estensione}", flusso, massimo)


def salva_file(base: Path, relativo: str, flusso: BinaryIO, massimo: int) -> tuple[str, int, str]:
    """Scrive [flusso] in [relativo]: (percorso relativo, dimensione, sha256)."""
    destinazione = dentro(base, relativo)
    prov = destinazione.with_suffix(".tmp")
    h, n = hashlib.sha256(), 0
    try:
        destinazione.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(prov, "wb") as f:
                while blocco := flusso.read(BLOCCO):
                    n += len(blocco)
                    if n > massimo:
                        raise ErroreArchivio(f"Allegato troppo grande: massimo {_mb(massimo)} MB", 413)
                    h.update(blocco)
                    f.write(blocco)
            if not n:
                raise ErroreArchivio("L'allegato è vuoto")
            os.replace(prov, destinazione)
        finally:
            prov.unlink(missing_ok=True)
    except OSError as e:
        raise spiega(e, base) from e
    return relativo, n, h.hexdigest()


# --- indice degli elementi ----------------------------------------------------------------------------

_SPAZI = re.compile(r"[ \t\r\n]*")


def _salta(testo: str, i: int) -> int:
    return _SPAZI.match(testo, i).end()


def scorri(testo: str) -> Iterator[tuple[str, Any]]:
    """Chiavi e valori di primo livello dell'indice; gli elementi uno alla volta come («elemento», {...}), senza
    costruire in memoria tutto l'albero."""
    leggi = json.JSONDecoder().raw_decode
    i = _salta(testo, 0)
    if testo[i : i + 1] != "{":
        raise ValueError("indice non valido")
    i = _salta(testo, i + 1)
    while testo[i : i + 1] != "}":
        chiave, i = leggi(testo, i)
        i = _salta(testo, i)
        if testo[i : i + 1] != ":":
            raise ValueError("indice non valido")
        i = _salta(testo, i + 1)
        if chiave == "elementi" and testo[i : i + 1] == "[":
            i = _salta(testo, i + 1)
            while testo[i : i + 1] != "]":
                elemento, i = leggi(testo, i)
                yield "elemento", elemento
                i = _salta(testo, i)
                if testo[i : i + 1] == ",":
                    i = _salta(testo, i + 1)
                elif testo[i : i + 1] != "]":
                    raise ValueError("indice non valido")
            i += 1
        else:
            valore, i = leggi(testo, i)
            yield chiave, valore
        i = _salta(testo, i)
        if testo[i : i + 1] == ",":
            i = _salta(testo, i + 1)
        elif testo[i : i + 1] != "}":
            raise ValueError("indice non valido")


class CacheIndici:
    """Indici degli elementi in memoria, al massimo [massimo] byte di JSON (LRU). Un indice più grande del limite si
    scorre dal testo ogni volta, un elemento alla volta, senza tenerlo."""

    def __init__(self, massimo: int):
        self.massimo = massimo
        self._dati: OrderedDict[tuple, tuple[int, dict, list]] = OrderedDict()
        self._blocco = threading.Lock()
        self._lettura = threading.Lock()  # una lettura alla volta: due insieme raddoppierebbero la memoria

    @property
    def occupati(self) -> int:
        return sum(v[0] for v in self._dati.values())

    def _presente(self, chiave: tuple):
        with self._blocco:
            if (v := self._dati.get(chiave)) is not None:
                self._dati.move_to_end(chiave)
            return v

    def trova(self, percorso: Path, guid: str) -> tuple[dict, dict] | None:
        """(testata, elemento) di un GUID, senza mettere l'indice in memoria se non c'è già."""
        try:
            s = percorso.stat()
        except OSError:
            s = None  # il motivo lo dice elementi()
        if s is None or self._presente((str(percorso), s.st_mtime_ns, s.st_size)) is not None:
            return next(((t, e) for t, e in self.elementi(percorso) if e.get("guid") == guid), None)
        with self._lettura:
            try:
                return trova_elemento(_leggi_testo(percorso), guid)
            except (ValueError, RecursionError) as e:
                raise ErroreArchivio("L'indice degli elementi è danneggiato: riconvertire la versione", 409) from e

    def elementi(self, percorso: Path) -> Iterator[tuple[dict, dict]]:
        """(testata, elemento) per ogni elemento. La testata si completa durante lo scorrimento."""
        try:
            s = percorso.stat()
        except FileNotFoundError as e:
            raise ErroreArchivio("Manca l'indice degli elementi: riconvertire la versione", 409) from e
        except OSError as e:
            raise spiega(e, percorso.parent) from e
        chiave = (str(percorso), s.st_mtime_ns, s.st_size)
        if (v := self._presente(chiave)) is None:
            with self._lettura:
                if (v := self._presente(chiave)) is None:
                    testo = _leggi_testo(percorso)
                    if len(testo) > self.massimo:
                        yield from _con_testata(testo)
                        return
                    testata: dict[str, Any] = {}
                    elementi = []
                    for k, x in _controllato(testo):
                        if k == "elemento":
                            elementi.append(x)
                        else:
                            testata[k] = x
                    v = (len(testo), testata, elementi)
                    del testo
                    with self._blocco:
                        self._dati[chiave] = v
                        while self.occupati > self.massimo and len(self._dati) > 1:
                            self._dati.popitem(last=False)
        for x in v[2]:
            yield v[1], x


def trova_elemento(testo: str, guid: str) -> tuple[dict, dict] | None:
    """(testata con i soli piani, elemento) dal testo di un indice, leggendo solo l'oggetto che contiene il GUID: per la storia di un
    elemento gli indici sono anche venti, e leggerli per intero dura secondi l'uno. None se il GUID non c'è."""
    leggi, scritto, da = json.JSONDecoder().raw_decode, json.dumps(guid), 0
    while (dove := testo.find(scritto, da)) >= 0:
        da, i = dove + 1, dove
        for _ in range(500):  # la graffa dell'elemento è poco prima; oltre, il GUID sta dentro un altro dato
            if (i := testo.rfind("{", 0, i)) < 0:
                break
            try:
                x, fine = leggi(testo, i)
            except ValueError:
                continue
            if fine > dove:
                if x.get("guid") == guid and "classe" in x:
                    for m in re.finditer(r'"piani"\s*:\s*(?=\[)', testo):
                        piani, _ = leggi(testo, m.end())
                        if all(isinstance(p, dict) and "quota" in p for p in piani):
                            return {"piani": piani}, x
                    return {"piani": []}, x
                break
    return None


def _controllato(testo: str) -> Iterator[tuple[str, Any]]:
    try:
        yield from scorri(testo)
    except (ValueError, IndexError, RecursionError) as e:
        raise ErroreArchivio("L'indice degli elementi è danneggiato: riconvertire la versione", 409) from e


def _con_testata(testo: str) -> Iterator[tuple[dict, dict]]:
    # prima la testata (piani, progetto), che nel file può stare anche dopo gli elementi
    testata = {k: v for k, v in _controllato(testo) if k != "elemento"}
    for k, x in _controllato(testo):
        if k == "elemento":
            yield testata, x


def _leggi_testo(percorso: Path) -> str:
    try:
        with gzip.open(percorso, "rb") as f:
            dati = f.read(MAX_INDICE + 1)
    except (EOFError, gzip.BadGzipFile) as e:
        raise ErroreArchivio("L'indice degli elementi è danneggiato: riconvertire la versione", 409) from e
    except OSError as e:
        raise spiega(e, percorso.parent) from e
    if len(dati) > MAX_INDICE:
        raise ErroreArchivio("Indice troppo grande per le ricerche", 413)
    try:
        return dati.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ErroreArchivio("L'indice degli elementi è danneggiato: riconvertire la versione", 409) from e
