"""R2 (MikeOSS) - Cronologia delle versioni dei documenti degli atti con impronta SHA-256.

Quando AURA scrive o consegna i byte di un documento di un atto (salvataggio nella cartella
CONTRATTI, scaricamento, verbale del controllo) chiama `registra_versione`. Decisione dell'utente
dell'11/12/2026: **è una versione solo se il documento cambia**. Il confronto è sull'impronta del
CONTENUTO (testo estratto e normalizzato, `impronta_del_contenuto`), non sui byte, che il
converter cambia a ogni conversione (date e metadati): lo stesso testo scaricato due volte, o in
ODT e in PDF, è una sola versione, che tiene l'elenco dei formati prodotti. Per una versione
nuova si calcola l'impronta SHA-256 dei byte (per verificare il file), si conserva una **copia**
nella cartella delle versioni e si aggiunge una riga a `versioni_documento` con un numero
progressivo per oggetto. Così:

- `verifica` ricalcola l'impronta del file nella cartella CONTRATTI e della copia e dice se il
  documento è «identico», «modificato fuori da AURA», «file mancante» o «non verificabile»
  (versioni senza impronta, come quelle salvate prima della cronologia);
- `ripristina` riscrive i byte di una versione (dalla copia, controllata) e, se il contenuto
  ripristinato è diverso dall'ultima versione, registra una versione nuova con origine 'sistema'
  e nota «ripristino della versione N»; se il file nella cartella era stato cambiato fuori da
  AURA, prima lo registra come versione ('importazione'), così nessuna modifica va persa;
- `confronta` mette a confronto il testo di due versioni (diff a righe);
- `pulisci_copie` (worker, una volta al giorno) elimina le copie più vecchie di
  AURA_VERSIONI_ANNI anni (predefinito 10; 0 = per sempre) che nessuna versione più recente usa;
  le righe restano, «copia eliminata per scadenza».

Le versioni non si cancellano: `segna_cancellate` le marca come «cancellate» (MikeOSS,
docs/tamper-evident-exports.md: un elenco che le togliesse attesterebbe di meno).

Cartella delle copie: `AURA_VERSIONI_DIR` se impostata, altrimenti `<ARCHIVIO_DIR>/versioni`
(la cartella dati dell'app, la stessa dei contorni della mappa e delle visure). Le copie sono
indirizzate dal contenuto, `<ente>/<sha[:2]>/<sha256>`: byte uguali = una sola copia, e una copia
alterata si riconosce perché la sua impronta non corrisponde più al nome.

Uso dai router:

    from common import versioni
    await versioni.registra_versione_sicura(sessione, ente_id=..., oggetto="bozza", oggetto_id=b.id,
                                            contenuto=byte, nome_file=file.name, percorso=str(file),
                                            formato="odt", origine="utente", autore_id=utente.id)
"""

from __future__ import annotations

import asyncio
import difflib
import hashlib
import io
import logging
import os
import re
import tempfile
import unicodedata
import zipfile
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath

from sqlalchemy import func, select, update

from common.models import VersioneDocumento

log = logging.getLogger(__name__)

AMBIENTE_CARTELLA = "AURA_VERSIONI_DIR"
ARCHIVIO_PREDEFINITO = "/var/lib/atti-pa/archivio"  # come common/config.Settings.archivio_dir
SOTTOCARTELLA = "versioni"

OGGETTI = ("bozza", "verbale")  # l'atto caricato in Controllo atti non è una versione (11/12)
ORIGINI = ("utente", "ia", "importazione", "sistema")

IDENTICO = "identico"
MODIFICATO = "modificato fuori da AURA"
MANCANTE = "file mancante"
NON_VERIFICABILE = "non verificabile"

MAX_RIGHE_CONFRONTO = 4000  # righe mostrate nel confronto (oltre: troncato)
_SHA = re.compile(r"^[0-9a-f]{64}$")


class VersioneNonRipristinabile(Exception):
    pass


class ConfrontoNonDisponibile(Exception):
    pass


# --- impronta e copie --------------------------------------------------------------------------


def impronta(contenuto: bytes) -> str:
    """SHA-256 esadecimale (minuscolo) dei byte."""
    return hashlib.sha256(contenuto).hexdigest()


def impronta_file(percorso: Path) -> str:
    h = hashlib.sha256()
    with open(percorso, "rb") as f:
        for blocco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blocco)
    return h.hexdigest()


def cartella_versioni(archivio_dir: str | None = None) -> Path:
    """Cartella delle copie: AURA_VERSIONI_DIR, altrimenti <archivio_dir|ARCHIVIO_DIR>/versioni."""
    if os.environ.get(AMBIENTE_CARTELLA):
        return Path(os.environ[AMBIENTE_CARTELLA])
    return Path(archivio_dir or os.environ.get("ARCHIVIO_DIR") or ARCHIVIO_PREDEFINITO) / SOTTOCARTELLA


def _segmento(ente_id: str) -> str:
    return re.sub(r"[^\w-]", "_", str(ente_id)) or "_"


def percorso_copia(ente_id: str, sha256: str) -> str:
    """Percorso relativo della copia (indirizzata dal contenuto)."""
    return f"{_segmento(ente_id)}/{sha256[:2]}/{sha256}"


def _assoluto(cartella: Path, relativo: str) -> Path:
    base = Path(cartella).resolve()
    pieno = (base / PurePosixPath(relativo)).resolve()
    if base not in pieno.parents:
        raise ValueError(f"Copia fuori dalla cartella delle versioni: {relativo}")
    return pieno


def _scrivi_atomico(destinazione: Path, contenuto: bytes) -> None:
    """Scrive (o sostituisce) il file con un temporaneo nella stessa cartella e una rinomina."""
    destinazione.parent.mkdir(parents=True, exist_ok=True)
    fd, temporaneo = tempfile.mkstemp(dir=destinazione.parent, prefix=".aura-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(contenuto)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporaneo, destinazione)
    finally:
        if os.path.exists(temporaneo):
            os.unlink(temporaneo)


def salva_copia(cartella: Path, ente_id: str, contenuto: bytes, sha256: str) -> str:
    """Conserva la copia (se non c'è già una copia integra con la stessa impronta)."""
    relativo = percorso_copia(ente_id, sha256)
    destinazione = _assoluto(cartella, relativo)
    if destinazione.is_file() and impronta_file(destinazione) == sha256:
        return relativo
    _scrivi_atomico(destinazione, contenuto)
    return relativo


def leggi_copia(cartella: Path, versione: VersioneDocumento) -> bytes:
    """I byte della copia, solo se integri (impronta uguale a quella registrata)."""
    if versione.copia_eliminata_il is not None:
        raise VersioneNonRipristinabile(f"La copia della versione {versione.numero} è stata eliminata per scadenza")
    if not versione.percorso_copia or not versione.sha256:
        raise VersioneNonRipristinabile(f"La versione {versione.numero} non ha una copia conservata")
    try:
        contenuto = _assoluto(cartella, versione.percorso_copia).read_bytes()
    except (FileNotFoundError, ValueError) as e:
        raise VersioneNonRipristinabile(f"La copia della versione {versione.numero} non si trova più") from e
    if impronta(contenuto) != versione.sha256:
        raise VersioneNonRipristinabile(f"La copia della versione {versione.numero} è stata alterata")
    return contenuto


# --- registrazione -----------------------------------------------------------------------------


def formato_di(nome_file: str | None, formato: str | None = None) -> str | None:
    f = (formato or Path(nome_file or "").suffix.lstrip(".")).lower()
    return f[:10] or None


async def _prossimo_numero(sessione, ente_id: str, oggetto: str, oggetto_id: str) -> int:
    massimo = await sessione.scalar(
        select(func.max(VersioneDocumento.numero)).where(
            VersioneDocumento.ente_id == ente_id,
            VersioneDocumento.oggetto == oggetto,
            VersioneDocumento.oggetto_id == str(oggetto_id),
        )
    )
    return (massimo or 0) + 1


async def ultima(sessione, ente_id: str, oggetto: str, oggetto_id: str, *,
                 anche_cancellate: bool = False) -> VersioneDocumento | None:  # fmt: skip
    query = select(VersioneDocumento).where(
        VersioneDocumento.ente_id == ente_id,
        VersioneDocumento.oggetto == oggetto,
        VersioneDocumento.oggetto_id == str(oggetto_id),
    )
    if not anche_cancellate:
        query = query.where(VersioneDocumento.cancellata_il.is_(None))
    return await sessione.scalar(query.order_by(VersioneDocumento.numero.desc()).limit(1))


async def impronta_del_contenuto(contenuto: bytes, formato: str | None) -> str:
    """Impronta del CONTENUTO (decisione dell'11/12/2026: è una versione nuova solo se il documento
    cambia): SHA-256 del testo estratto (ODT, DOCX, PDF senza metadati) con spazi e fine riga
    normalizzati, così data di creazione e metadati del converter non contano. Se il testo non
    si può estrarre (formato sconosciuto, file illeggibile o senza testo) vale l'impronta dei byte."""
    try:
        testo = normalizza_testo(await testo_documento(contenuto, formato))
    except ConfrontoNonDisponibile:
        testo = ""
    if not testo:
        return impronta(contenuto)
    return hashlib.sha256(("testo\n" + testo).encode("utf-8")).hexdigest()


def normalizza_testo(testo: str) -> str:
    """Forma canonica Unicode e tutti gli spazi (anche i fine riga, che nel PDF dipendono
    dall'impaginazione) ridotti a uno spazio."""
    return " ".join(unicodedata.normalize("NFC", testo or "").split())


def _aggiungi_formato(v: VersioneDocumento, formato: str | None) -> None:
    formati = list(v.formati or ([v.formato] if v.formato else []))
    if formato and formato not in formati:
        v.formati = [*formati, formato]
    elif v.formati is None and formati:
        v.formati = formati


async def _impronta_contenuto_di(v: VersioneDocumento, cartella: Path) -> str | None:
    """L'impronta del contenuto di una versione registrata prima della colonna: dalla copia."""
    if v.impronta_contenuto:
        return v.impronta_contenuto
    try:
        contenuto = await asyncio.to_thread(leggi_copia, cartella, v)
    except VersioneNonRipristinabile:
        return None
    v.impronta_contenuto = await impronta_del_contenuto(contenuto, v.formato)
    return v.impronta_contenuto


async def registra_versione(
    sessione,
    *,
    ente_id: str,
    oggetto: str,
    oggetto_id: str,
    contenuto: bytes,
    nome_file: str,
    percorso: str | None = None,
    formato: str | None = None,
    origine: str = "utente",
    autore_id: str | None = None,
    nota: str | None = None,
    cartella: Path | None = None,
    salta_se_uguale: bool = True,
    sorgente: bytes | None = None,
    formato_sorgente: str | None = "odt",
) -> VersioneDocumento:
    """Registra i byte appena scritti (o consegnati) come versione dell'oggetto, ma SOLO se il
    contenuto è cambiato rispetto all'ultima versione non cancellata (`salta_se_uguale`).

    Il contenuto si confronta con `impronta_del_contenuto`, calcolata su `sorgente` se c'è (il
    documento da cui AURA ha prodotto quello consegnato, es. l'ODT composto prima della
    conversione in PDF: così ODT e PDF dello stesso testo sono la stessa versione), altrimenti sui
    byte consegnati. Se il contenuto è uguale non nasce una versione: all'ultima si aggiunge il
    formato prodotto (`formati`) e, se non aveva ancora un file nella cartella CONTRATTI e ora ce
    n'è uno, gli si collega quel file (impronta dei byte, dimensione e copia sono del file).
    Altrimenti: impronta SHA-256 dei byte, copia nella cartella delle versioni, numero
    progressivo. Una copia non riuscita non ferma la registrazione (verificabile sul file della
    cartella, non ripristinabile). La transazione la chiude chi chiama."""
    if oggetto not in OGGETTI:
        raise ValueError(f"Oggetto sconosciuto: {oggetto}")
    if origine not in ORIGINI:
        raise ValueError(f"Origine sconosciuta: {origine}")
    cartella = cartella or cartella_versioni()
    formato = formato_di(nome_file, formato)
    sha = impronta(contenuto)
    if sorgente is not None:
        contenuto_id = await impronta_del_contenuto(sorgente, formato_sorgente)
    else:
        contenuto_id = await impronta_del_contenuto(contenuto, formato)
    precedente = await ultima(sessione, ente_id, oggetto, oggetto_id) if salta_se_uguale else None
    if precedente is not None and (
        precedente.sha256 == sha or await _impronta_contenuto_di(precedente, cartella) == contenuto_id
    ):
        _aggiungi_formato(precedente, formato)
        if percorso and not precedente.percorso:
            copia = await _copia(cartella, ente_id, contenuto, sha, oggetto, oggetto_id)
            precedente.percorso, precedente.nome_file = percorso, (nome_file or "documento")[:255]
            precedente.sha256, precedente.dimensione, precedente.formato = sha, len(contenuto), formato
            precedente.percorso_copia = copia
        await sessione.flush()
        return precedente
    v = VersioneDocumento(
        ente_id=ente_id,
        oggetto=oggetto,
        oggetto_id=str(oggetto_id),
        numero=await _prossimo_numero(sessione, ente_id, oggetto, oggetto_id),
        nome_file=(nome_file or "documento")[:255],
        percorso=percorso,
        percorso_copia=await _copia(cartella, ente_id, contenuto, sha, oggetto, oggetto_id),
        sha256=sha,
        impronta_contenuto=contenuto_id,
        dimensione=len(contenuto),
        formato=formato,
        formati=[formato] if formato else [],
        origine=origine,
        autore_id=autore_id,
        nota=(nota or None) and nota[:500],
    )
    sessione.add(v)
    await sessione.flush()
    return v


async def _copia(cartella: Path, ente_id: str, contenuto: bytes, sha: str, oggetto: str, oggetto_id: str) -> str | None:
    try:
        return await asyncio.to_thread(salva_copia, cartella, ente_id, contenuto, sha)
    except (OSError, ValueError) as e:
        log.warning("Versioni: copia di %s %s non conservata in %s: %s", oggetto, oggetto_id, cartella, e)
        return None


async def registra_versione_sicura(sessione, **dati) -> VersioneDocumento | None:
    """`registra_versione` dentro un punto di salvataggio: se la registrazione non riesce (es.
    migrazione 0100 non ancora eseguita) si annota nel log e l'operazione principale (salvataggio,
    scaricamento) prosegue. È il gancio usato dai router."""
    try:
        async with sessione.begin_nested():
            return await registra_versione(sessione, **dati)
    except Exception as e:  # noqa: BLE001 - la cronologia non deve fermare il lavoro
        log.warning("Versioni: %s %s non registrata: %s", dati.get("oggetto"), dati.get("oggetto_id"), e)
        return None


async def elenco(sessione, ente_id: str, oggetto: str, oggetto_id: str) -> list[VersioneDocumento]:
    """Tutte le versioni dell'oggetto, comprese le cancellate, dalla più recente."""
    return list(
        (
            await sessione.scalars(
                select(VersioneDocumento)
                .where(
                    VersioneDocumento.ente_id == ente_id,
                    VersioneDocumento.oggetto == oggetto,
                    VersioneDocumento.oggetto_id == str(oggetto_id),
                )
                .order_by(VersioneDocumento.numero.desc())
            )
        ).all()
    )


async def versione(sessione, ente_id: str, oggetto: str, oggetto_id: str, numero: int) -> VersioneDocumento | None:
    return await sessione.scalar(
        select(VersioneDocumento).where(
            VersioneDocumento.ente_id == ente_id,
            VersioneDocumento.oggetto == oggetto,
            VersioneDocumento.oggetto_id == str(oggetto_id),
            VersioneDocumento.numero == numero,
        )
    )


async def segna_cancellate(sessione, ente_id: str, oggetto: str, oggetto_id: str) -> int:
    """Marca come «cancellate» le versioni dell'oggetto (che resta nella cronologia)."""
    r = await sessione.execute(
        update(VersioneDocumento)
        .where(
            VersioneDocumento.ente_id == ente_id,
            VersioneDocumento.oggetto == oggetto,
            VersioneDocumento.oggetto_id == str(oggetto_id),
            VersioneDocumento.cancellata_il.is_(None),
        )
        .values(cancellata_il=func.now())
        .execution_options(synchronize_session=False)
    )
    return r.rowcount or 0


async def segna_cancellate_sicuro(sessione, ente_id: str, oggetto: str, oggetto_id: str) -> None:
    try:
        async with sessione.begin_nested():
            await segna_cancellate(sessione, ente_id, oggetto, oggetto_id)
    except Exception as e:  # noqa: BLE001
        log.warning("Versioni: %s %s non segnate come cancellate: %s", oggetto, oggetto_id, e)


# --- conservazione delle copie (decisione dell'11/12/2026: 10 anni) ---------------------------

AMBIENTE_ANNI = "AURA_VERSIONI_ANNI"
ANNI_PREDEFINITI = 10


def anni_conservazione() -> int:
    """Anni di conservazione delle copie (AURA_VERSIONI_ANNI, predefinito 10; 0 = per sempre)."""
    try:
        return max(0, int(os.environ.get(AMBIENTE_ANNI, ANNI_PREDEFINITI)))
    except ValueError:
        log.warning("Versioni: %s non è un numero, uso %d anni", AMBIENTE_ANNI, ANNI_PREDEFINITI)
        return ANNI_PREDEFINITI


def _anni_fa(adesso: datetime, anni: int) -> datetime:
    try:
        return adesso.replace(year=adesso.year - anni)
    except ValueError:  # 29 febbraio
        return adesso.replace(year=adesso.year - anni, day=28)


async def pulisci_copie(sessione, cartella: Path | None = None, anni: int | None = None,
                        adesso: datetime | None = None) -> int:  # fmt: skip
    """Elimina le COPIE conservate da AURA delle versioni create da più di `anni` anni, solo se
    nessuna versione più recente usa la stessa copia (le copie sono condivise tra versioni con
    gli stessi byte). Le righe restano, con impronta, autore e data, segnate «copia eliminata per
    scadenza» (`copia_eliminata_il`): non si scaricano né si ripristinano più. I file nella
    cartella CONTRATTI non si toccano mai. Restituisce il numero di copie eliminate; la
    transazione la chiude questa funzione."""
    anni = anni_conservazione() if anni is None else anni
    if anni <= 0:
        return 0
    cartella = cartella or cartella_versioni()
    adesso = adesso or datetime.now()
    limite = _anni_fa(adesso, anni)
    scadute = (
        await sessione.scalars(
            select(VersioneDocumento.percorso_copia)
            .where(
                VersioneDocumento.created_at < limite,
                VersioneDocumento.percorso_copia.is_not(None),
                VersioneDocumento.copia_eliminata_il.is_(None),
            )
            .distinct()
        )
    ).all()
    eliminate = 0
    for copia in scadute:
        ancora_usata = await sessione.scalar(
            select(func.count()).select_from(VersioneDocumento).where(
                VersioneDocumento.percorso_copia == copia, VersioneDocumento.created_at >= limite
            )
        )
        if ancora_usata:
            continue
        try:
            file = _assoluto(cartella, copia)
            await asyncio.to_thread(file.unlink, missing_ok=True)
        except (OSError, ValueError) as e:
            log.warning("Versioni: copia %s non eliminata: %s", copia, e)
            continue
        await sessione.execute(
            update(VersioneDocumento)
            .where(VersioneDocumento.percorso_copia == copia, VersioneDocumento.copia_eliminata_il.is_(None))
            .values(copia_eliminata_il=adesso)
            .execution_options(synchronize_session=False)
        )
        eliminate += 1
    await sessione.commit()
    return eliminate


# --- verifica ----------------------------------------------------------------------------------


@dataclass
class Verifica:
    esito: str  # IDENTICO, MODIFICATO, MANCANTE, NON_VERIFICABILE
    file: str | None  # stato del file nella cartella: identico, modificato..., file mancante; None se non c'è
    copia: str | None  # stato della copia conservata (stessi valori); None se non c'è
    sha256_file: str | None = None  # impronta calcolata ora sul file della cartella
    sha256_copia: str | None = None
    messaggio: str = ""

    def out(self) -> dict:
        return asdict(self)


def _stato(percorso: Path | None, atteso: str) -> tuple[str, str | None]:
    if percorso is None or not percorso.is_file():
        return MANCANTE, None
    sha = impronta_file(percorso)
    return (IDENTICO if sha == atteso else MODIFICATO), sha


def verifica_sincrona(v: VersioneDocumento, cartella: Path, percorso_ammesso: Callable[[Path], bool] | None = None) -> Verifica:
    """Ricalcola le impronte del file nella cartella CONTRATTI (se la versione ne ha uno) e della
    copia. L'esito è quello del file nella cartella; senza file, quello della copia."""
    if not v.sha256 or not _SHA.match(v.sha256):
        return Verifica(NON_VERIFICABILE, None, None,
                        messaggio="Versione registrata senza impronta: non si può dire se il file è quello scritto da AURA")  # fmt: skip
    stato_file = sha_file = None
    if v.percorso:
        p = Path(v.percorso)
        if percorso_ammesso is not None and not percorso_ammesso(p):
            stato_file = MANCANTE  # fuori dall'archivio: per AURA il file non c'è più
        else:
            stato_file, sha_file = _stato(p, v.sha256)
    stato_copia = sha_copia = None
    if v.percorso_copia and v.copia_eliminata_il is None:
        try:
            stato_copia, sha_copia = _stato(_assoluto(cartella, v.percorso_copia), v.sha256)
        except ValueError:
            stato_copia = MANCANTE
    esito = stato_file or stato_copia or NON_VERIFICABILE
    messaggi = {
        IDENTICO: "Il file è identico a quello scritto da AURA",
        MODIFICATO: "Il file è stato modificato fuori da AURA dopo il salvataggio",
        MANCANTE: "Il file non si trova più dove AURA lo aveva salvato",
        NON_VERIFICABILE: "Nessun file da verificare per questa versione",
    }
    messaggio = messaggi[esito]
    if esito == NON_VERIFICABILE and v.copia_eliminata_il is not None:
        messaggio = "Copia eliminata per scadenza e nessun file nella cartella da verificare"
    if v.percorso is None and stato_copia:
        messaggio = {IDENTICO: "La copia conservata da AURA è integra",
                     MODIFICATO: "La copia conservata da AURA è stata alterata",
                     MANCANTE: "La copia conservata da AURA non si trova più"}[stato_copia]  # fmt: skip
    return Verifica(esito, stato_file, stato_copia, sha_file, sha_copia, messaggio)


async def verifica(v: VersioneDocumento, cartella: Path | None = None,
                   percorso_ammesso: Callable[[Path], bool] | None = None) -> Verifica:  # fmt: skip
    return await asyncio.to_thread(verifica_sincrona, v, cartella or cartella_versioni(), percorso_ammesso)


# --- ripristino --------------------------------------------------------------------------------


async def ripristina(
    sessione,
    v: VersioneDocumento,
    *,
    autore_id: str | None,
    cartella: Path | None = None,
    destinazione: Path | None = None,
    percorso_ammesso: Callable[[Path], bool] | None = None,
) -> tuple[VersioneDocumento, bool, Path]:
    """Riscrive i byte della versione `v` (presi dalla copia, controllata) e registra la nuova
    versione (origine 'sistema', nota «ripristino della versione N»), se il contenuto ripristinato
    è diverso da quello dell'ultima versione; restituisce (versione, nuova, file scritto).

    Dove: il file della versione nella cartella CONTRATTI, se c'è ed è nell'archivio (se nel
    frattempo è stato cambiato fuori da AURA, il contenuto trovato si registra prima come
    versione 'importazione'); altrimenti un file nuovo nella `destinazione` (la cartella
    dell'atto), senza sovrascrivere. Senza né l'uno né l'altra: VersioneNonRipristinabile."""
    if v.cancellata_il is not None:
        raise VersioneNonRipristinabile(f"La versione {v.numero} è cancellata")
    if not v.sha256:
        raise VersioneNonRipristinabile(f"La versione {v.numero} non è verificabile: non si ripristina")
    cartella = cartella or cartella_versioni()
    contenuto = await asyncio.to_thread(leggi_copia, cartella, v)
    bersaglio = Path(v.percorso) if v.percorso else None
    if bersaglio is not None and percorso_ammesso is not None and not percorso_ammesso(bersaglio):
        bersaglio = None
    if bersaglio is not None:
        if bersaglio.is_file():
            trovato = await asyncio.to_thread(bersaglio.read_bytes)
            if impronta(trovato) != v.sha256:
                await registra_versione(
                    sessione, ente_id=v.ente_id, oggetto=v.oggetto, oggetto_id=v.oggetto_id, contenuto=trovato,
                    nome_file=bersaglio.name, percorso=str(bersaglio), formato=v.formato, origine="importazione",
                    autore_id=None, cartella=cartella,
                    nota=f"contenuto trovato nella cartella prima del ripristino della versione {v.numero}",
                )  # fmt: skip
        await asyncio.to_thread(_scrivi_atomico, bersaglio, contenuto)
    elif destinazione is not None:
        from common.atti_aura import salva_documento

        bersaglio = await asyncio.to_thread(salva_documento, destinazione, v.nome_file, contenuto)
    else:
        raise VersioneNonRipristinabile(
            "La versione non ha un file nella cartella dell'archivio e l'atto non ha una cartella di salvataggio"
        )
    prima = await ultima(sessione, v.ente_id, v.oggetto, v.oggetto_id)
    nuova = await registra_versione(
        sessione, ente_id=v.ente_id, oggetto=v.oggetto, oggetto_id=v.oggetto_id, contenuto=contenuto,
        nome_file=bersaglio.name, percorso=str(bersaglio), formato=v.formato, origine="sistema",
        autore_id=autore_id, nota=f"ripristino della versione {v.numero}", cartella=cartella,
    )  # fmt: skip
    # contenuto uguale all'ultima versione: nessuna versione nuova (decisione dell'11/12/2026)
    return nuova, prima is None or nuova.id != prima.id, bersaglio


# --- confronto ---------------------------------------------------------------------------------

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def testo_docx(contenuto: bytes) -> str:
    """Testo dei paragrafi di un DOCX (word/document.xml), senza programmi esterni."""
    from lxml import etree

    try:
        with zipfile.ZipFile(io.BytesIO(contenuto)) as zf:
            radice = etree.fromstring(zf.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, etree.XMLSyntaxError) as e:
        raise ConfrontoNonDisponibile(f"DOCX non leggibile: {e}") from e
    righe = []
    for p in radice.iter(_W + "p"):
        parti = []
        for el in p.iter(_W + "t", _W + "tab", _W + "br"):
            if el.tag == _W + "t":
                parti.append(el.text or "")
            else:
                parti.append("\t" if el.tag == _W + "tab" else "\n")
        righe.append("".join(parti))
    return "\n".join(righe)


def testo_pdf(contenuto: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as e:  # pragma: no cover - pypdf c'è nell'immagine dell'API
        raise ConfrontoNonDisponibile("Lettura dei PDF non disponibile") from e
    logging.getLogger("pypdf").setLevel(logging.ERROR)  # come common/patrimonio/lettore_visure
    try:
        lettore = PdfReader(io.BytesIO(contenuto))
        return "\n".join((p.extract_text() or "") for p in lettore.pages)
    except Exception as e:  # noqa: BLE001
        raise ConfrontoNonDisponibile(f"PDF non leggibile: {e}") from e


async def testo_documento(contenuto: bytes, formato: str | None, documenti=None) -> str:
    """Testo di un documento con gli strumenti di AURA: ODT (common/odt), DOCX (XML), PDF
    (pypdf); per gli altri formati il converter (Markdown), se disponibile."""
    f = (formato or "").lower()
    if f == "odt":
        from common.odt import OdtNonValido, estrai_testo

        try:
            return estrai_testo(contenuto)
        except OdtNonValido as e:
            raise ConfrontoNonDisponibile(str(e)) from e
    if f == "docx":
        return await asyncio.to_thread(testo_docx, contenuto)
    if f in ("pdf", "pdfa"):
        return await asyncio.to_thread(testo_pdf, contenuto)
    if documenti is None:
        raise ConfrontoNonDisponibile(f"Confronto non disponibile per il formato {f or 'sconosciuto'}")
    try:
        return await documenti.markdown(contenuto, f"documento.{f or 'bin'}")
    except Exception as e:  # noqa: BLE001
        raise ConfrontoNonDisponibile(f"Testo del documento non estratto: {e}") from e


def _righe(testo: str) -> list[str]:
    return [r.rstrip() for r in (testo or "").replace("\r\n", "\n").split("\n")]


def confronta_testi(prima: str, dopo: str, contesto: int = 2) -> dict:
    """Diff a righe tra due testi: righe uguali (solo `contesto` attorno alle modifiche, le
    altre riassunte in un «salto»), tolte e aggiunte, con i conteggi."""
    a, b = _righe(prima), _righe(dopo)
    righe: list[dict] = []
    aggiunte = tolte = 0
    for gruppo in difflib.SequenceMatcher(None, a, b, autojunk=False).get_grouped_opcodes(contesto):
        if righe:
            righe.append({"tipo": "salto"})
        for op, i1, i2, j1, j2 in gruppo:
            if op == "equal":
                righe += [{"tipo": "uguale", "testo": t} for t in a[i1:i2]]
                continue
            if op in ("replace", "delete"):
                righe += [{"tipo": "tolta", "testo": t} for t in a[i1:i2]]
                tolte += i2 - i1
            if op in ("replace", "insert"):
                righe += [{"tipo": "aggiunta", "testo": t} for t in b[j1:j2]]
                aggiunte += j2 - j1
    troncato = len(righe) > MAX_RIGHE_CONFRONTO
    return {
        "identici": aggiunte == 0 and tolte == 0,
        "aggiunte": aggiunte,
        "tolte": tolte,
        "righe": righe[:MAX_RIGHE_CONFRONTO],
        "troncato": troncato,
    }


async def confronta(a: VersioneDocumento, b: VersioneDocumento, *, cartella: Path | None = None, documenti=None) -> dict:
    """Confronto testuale tra le copie conservate di due versioni (a = precedente, b = successiva)."""
    cartella = cartella or cartella_versioni()
    testi = []
    for v in (a, b):
        try:
            contenuto = await asyncio.to_thread(leggi_copia, cartella, v)
        except VersioneNonRipristinabile as e:
            raise ConfrontoNonDisponibile(str(e)) from e
        testi.append(await testo_documento(contenuto, v.formato, documenti))
    return {"da": a.numero, "a": b.numero, **confronta_testi(*testi)}


def versione_out(v: VersioneDocumento, autori: dict[str, str] | None = None) -> dict:
    return {
        "id": v.id,
        "numero": v.numero,
        "oggetto": v.oggetto,
        "oggetto_id": v.oggetto_id,
        "nome_file": v.nome_file,
        "percorso": v.percorso,
        "formato": v.formato,
        "sha256": v.sha256,
        "verificabile": bool(v.sha256),
        "ripristinabile": bool(v.sha256 and v.percorso_copia and v.cancellata_il is None
                               and v.copia_eliminata_il is None),
        "copia_eliminata": v.copia_eliminata_il is not None,
        "copia_eliminata_il": v.copia_eliminata_il and v.copia_eliminata_il.isoformat(),
        "formati": list(v.formati or ([v.formato] if v.formato else [])),
        "dimensione": v.dimensione,
        "origine": v.origine,
        "autore_id": v.autore_id,
        "autore": (autori or {}).get(v.autore_id) if v.autore_id else None,
        "nota": v.nota,
        "created_at": v.created_at and v.created_at.isoformat(),
        "cancellata": v.cancellata_il is not None,
        "cancellata_il": v.cancellata_il and v.cancellata_il.isoformat(),
    }
