r"""A2 (da MikeOSS, docs/document-text-search.md) - testo estratto dei documenti, per la ricerca.

Per ogni documento dell'ente si conserva in `testi_documenti` (0101) il testo estratto, con le
pagine e l'impronta SHA-256 del contenuto (la «versione»). Lo aggiorna il worker con un giro
periodico (worker/src/ricerca_documenti.py, ogni RICERCA_DOCUMENTI_INTERVALLO_MINUTI):

1. **File della cartella CONTRATTI** (origine `contratti`): per ogni contratto valido di NocoBase la
   cartella `<AURA_ARCHIVIO_CONTRATTI>/<percorso_cartella>` (common/atti_aura.py); i file nelle
   sottocartelle `NN_Fase` hanno la fase. Le cartelle dei contratti applicativi dentro quella del
   loro accordo quadro appartengono all'applicativo. Si confrontano data di modifica e dimensione
   con quelle registrate: un file nuovo o cambiato va «in attesa», uno sparito si toglie (solo se
   la cartella si è letta: una condivisione non montata non cancella niente). File temporanei e di
   sistema (~$…, .~lock…, Thumbs.db, desktop.ini, .tmp…) non si registrano; i formati che non si
   leggono restano come `escluso`, le immagini come `ocr_incompleto` (sono scansioni).
2. **Testo degli atti** di AURA (origine `atto`): `bozze.contenuto_testo`, rilevato da
   `bozze.updated_at`; un atto eliminato si toglie.
3. **Estrazione** dei documenti in attesa, al massimo RICERCA_DOCUMENTI_MAX_FILE per giro: se
   l'impronta non è cambiata si riprende l'esito precedente senza rileggere il file; altrimenti il
   testo arriva dal converter (`/markdown?pagine=separate`: pagine dei PDF separate da \f) o, per
   txt/md/csv, dal file stesso. Le pagine scansionate le legge l'OCR del RAG dell'ente
   (common/scansioni.py) solo con RICERCA_DOCUMENTI_OCR_RAG=1; altrimenti il documento è
   `ocr_incompleto` (nessun testo cercabile) e la copertura lo dichiara. Errori temporanei
   (converter o RAG non raggiungibili) si ritentano fino a 3 volte, poi `fallito`.

Gli stati: in_attesa, indicizzato, fallito, ocr_incompleto, troppo_grande, escluso. La ricerca
(common/ricerca_documenti.py) legge solo gli `indicizzato`; gli altri entrano nella copertura.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from sqlalchemy import DateTime, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.documenti import DocumentiError
from common.models import Bozza, Ente, Fase, TestoDocumento

log = logging.getLogger("common.testi_documenti")

ORIGINE_CONTRATTI = "contratti"
ORIGINE_ATTO = "atto"

IN_ATTESA = "in_attesa"
INDICIZZATO = "indicizzato"
FALLITO = "fallito"
OCR_INCOMPLETO = "ocr_incompleto"
TROPPO_GRANDE = "troppo_grande"
ESCLUSO = "escluso"
STATI = (IN_ATTESA, INDICIZZATO, FALLITO, OCR_INCOMPLETO, TROPPO_GRANDE, ESCLUSO)

SALTO_PAGINA = "\f"  # separatore delle pagine nel testo del converter (pagine=separate)

# formati letti dal converter (pa-common + presentazioni), dal file stesso, o immagini (scansioni)
FORMATI_CONVERTER = {"pdf", "odt", "ods", "odp", "docx", "doc", "rtf", "xlsx", "xls", "pptx", "ppt", "p7m"}
FORMATI_TESTO = {"txt", "md", "csv"}
FORMATI_IMMAGINE = {"png", "jpg", "jpeg", "tif", "tiff", "bmp"}
# formati con pagine (le presentazioni passano dal PDF: una pagina per diapositiva)
FORMATI_CON_PAGINE = {"pdf", "pptx", "ppt", "odp"}

# file temporanei e di sistema (Office, LibreOffice, Windows, macOS, NAS): non si registrano
_FILE_DI_SISTEMA = {"thumbs.db", "desktop.ini", ".ds_store", "ehthumbs.db"}
_SUFFISSI_TEMPORANEI = {".tmp", ".temp", ".bak", ".lnk", ".crdownload", ".part", ".partial", ".swp"}
_CARTELLE_DI_SISTEMA = {"@eadir", "#recycle", "$recycle.bin", "system volume information", "~snapshot", ".snapshot"}

OCR_NON_ATTIVO = "Pagine scansionate: testo non letto (OCR non attivo per la ricerca, RICERCA_DOCUMENTI_OCR_RAG)"
IMMAGINE_SENZA_OCR = "Immagine: testo non letto (OCR non attivo per la ricerca, RICERCA_DOCUMENTI_OCR_RAG)"
FORMATO_NON_LETTO = "Formato non leggibile per la ricerca"


def _vero(valore: str | None, predefinito: bool) -> bool:
    if valore is None or not valore.strip():
        return predefinito
    return valore.strip().lower() in ("1", "true", "si", "sì", "yes", "on")


def _numero(valore: str | None, predefinito: float, minimo: float) -> float:
    try:
        return max(minimo, float(valore)) if valore not in (None, "") else predefinito
    except ValueError:
        return predefinito


@dataclass
class Impostazioni:
    """Variabili d'ambiente RICERCA_DOCUMENTI_* (lette qui per non toccare common/config.py)."""

    attiva: bool = True  # RICERCA_DOCUMENTI_ATTIVA: giro del worker
    intervallo_minuti: float = 10  # RICERCA_DOCUMENTI_INTERVALLO_MINUTI
    max_file: int = 200  # RICERCA_DOCUMENTI_MAX_FILE: estrazioni per giro
    max_mb: float = 25  # RICERCA_DOCUMENTI_MAX_MB: file più grandi = troppo_grande
    max_caratteri: int = 4_000_000  # RICERCA_DOCUMENTI_MAX_CARATTERI: oltre, testo troncato
    ocr_rag: bool = False  # RICERCA_DOCUMENTI_OCR_RAG: pagine scansionate lette dal RAG dell'ente
    timeout_ocr: float = 900  # RICERCA_DOCUMENTI_TIMEOUT_OCR (secondi per documento)
    max_tentativi: int = 3

    @classmethod
    def da_ambiente(cls, ambiente: dict[str, str] | None = None) -> Impostazioni:
        a = os.environ if ambiente is None else ambiente
        p = cls()
        return cls(
            attiva=_vero(a.get("RICERCA_DOCUMENTI_ATTIVA"), p.attiva),
            intervallo_minuti=_numero(a.get("RICERCA_DOCUMENTI_INTERVALLO_MINUTI"), p.intervallo_minuti, 1),
            max_file=int(_numero(a.get("RICERCA_DOCUMENTI_MAX_FILE"), p.max_file, 1)),
            max_mb=_numero(a.get("RICERCA_DOCUMENTI_MAX_MB"), p.max_mb, 0.01),
            max_caratteri=int(_numero(a.get("RICERCA_DOCUMENTI_MAX_CARATTERI"), p.max_caratteri, 1000)),
            ocr_rag=_vero(a.get("RICERCA_DOCUMENTI_OCR_RAG"), p.ocr_rag),
            timeout_ocr=_numero(a.get("RICERCA_DOCUMENTI_TIMEOUT_OCR"), p.timeout_ocr, 10),
        )


def da_ignorare(nome: str) -> bool:
    """File temporaneo o di sistema (non si registra)."""
    n = nome.lower()
    return (
        n.startswith(("~$", ".~lock", "~", "."))
        or n in _FILE_DI_SISTEMA
        or PurePosixPath(n).suffix in _SUFFISSI_TEMPORANEI
    )


def cartella_da_ignorare(nome: str) -> bool:
    n = nome.lower()
    return n.startswith((".", "$", "~$")) or n in _CARTELLE_DI_SISTEMA


def formato(nome: str) -> str:
    return PurePosixPath(nome.lower()).suffix.lstrip(".")[:20]


def chiave(origine: str, riferimento: str) -> str:
    """Chiave univoca (per ente) del documento: impronta di origine e percorso o id della bozza."""
    return hashlib.sha256(f"{origine}:{riferimento}".encode()).hexdigest()


def impronta(contenuto: bytes | str) -> str:
    if isinstance(contenuto, str):
        contenuto = contenuto.encode("utf-8")
    return hashlib.sha256(contenuto).hexdigest()


_FASE = re.compile(r"^\d{2}_")
RICONTROLLO_ATTI_MS = 10 * 60 * 1000  # atti modificati negli ultimi 10 minuti: si confronta l'impronta


def pulisci(testo: str) -> str:
    """A capo uniformi e niente caratteri NUL (il database non li conserva bene)."""
    return testo.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")


def con_pagine(pagine: list[str]) -> tuple[str, list[dict]]:
    """Testo unico delle pagine (separate da una riga vuota) e gli scostamenti di ciascuna."""
    parti, sezioni, posizione = [], [], 0
    for numero, pagina in enumerate(pagine, start=1):
        pagina = pulisci(pagina).strip("\n")
        if parti:
            parti.append("\n\n")
            posizione += 2
        parti.append(pagina)
        sezioni.append({"pagina": numero, "inizio": posizione, "fine": posizione + len(pagina)})
        posizione += len(pagina)
    return "".join(parti), sezioni


def da_markdown(markdown: str, fmt: str) -> tuple[str, list[dict] | None]:
    """Testo e pagine dal Markdown del converter: le pagine dei PDF sono separate da \\f."""
    markdown = markdown.replace("\x00", "")
    if fmt in FORMATI_CON_PAGINE:
        return con_pagine(markdown.split(SALTO_PAGINA))
    return pulisci(markdown.replace(SALTO_PAGINA, "\n\n")).strip("\n"), None


def pagina_di(sezioni: list[dict] | None, posizione: int) -> int | None:
    """Numero della pagina che contiene la posizione (carattere da 0), None senza pagine."""
    if not sezioni:
        return None
    for s in sezioni:  # in ordine; le righe vuote tra due pagine vanno alla successiva
        if posizione < s["fine"]:
            return s["pagina"]
    return sezioni[-1]["pagina"]


def testo_di_file(contenuto: bytes) -> str:
    try:
        return contenuto.decode("utf-8-sig")
    except UnicodeDecodeError:
        return contenuto.decode("latin-1")


# --- elenco dei file della cartella CONTRATTI -----------------------------------------------------


@dataclass
class FileTrovato:
    percorso: str  # relativo alla radice, con "/"
    nome: str
    contratto_id: str
    fase: str | None
    dimensione: int
    mtime: int  # millisecondi


@dataclass
class Elenco:
    file: list[FileTrovato] = field(default_factory=list)
    non_lette: set[str] = field(default_factory=set)  # contratti con la cartella non leggibile


def elenca_file(radice: Path, cartelle: dict[str, str]) -> Elenco:
    """File delle cartelle dei contratti ({id: cartella relativa}) sotto la radice. Lavoro su
    disco (anche di minuti su una condivisione di rete): da eseguire in un thread."""
    elenco = Elenco()
    normali = {cid: str(PurePosixPath(c.replace("\\", "/"))).strip("/") for cid, c in cartelle.items() if c}
    tutte = set(normali.values())
    for contratto_id, relativa in sorted(normali.items()):
        base = radice / relativa
        if not base.is_dir():
            continue  # cartella non ancora creata: nessun file
        errori: list[OSError] = []
        for attuale, sottocartelle, file in os.walk(base, onerror=errori.append):
            rel_attuale = PurePosixPath(Path(attuale).relative_to(radice).as_posix())
            # le cartelle di altri contratti (applicativi dentro il loro AQ) e quelle di sistema
            sottocartelle[:] = sorted(
                d for d in sottocartelle
                if not cartella_da_ignorare(d) and str(rel_attuale / d) not in tutte
            )  # fmt: skip
            dentro = rel_attuale.relative_to(relativa).parts if str(rel_attuale) != relativa else ()
            fase = dentro[0] if dentro and _FASE.match(dentro[0]) else None
            for nome in sorted(file):
                if da_ignorare(nome):
                    continue
                try:
                    st = os.stat(Path(attuale) / nome)
                except OSError as e:
                    errori.append(e)
                    continue
                elenco.file.append(FileTrovato(
                    percorso=str(rel_attuale / nome), nome=nome[:255], contratto_id=contratto_id, fase=fase,
                    dimensione=st.st_size, mtime=st.st_mtime_ns // 1_000_000,
                ))  # fmt: skip
        if errori:
            log.warning("Contratto %s: %d elementi della cartella non letti (%s)", contratto_id, len(errori), errori[0])
            elenco.non_lette.add(contratto_id)
    return elenco


# --- giro ---------------------------------------------------------------------------------------


def _ms(quando: datetime | None) -> int | None:
    return int(quando.timestamp() * 1000) if quando else None


def _stato_iniziale(fmt: str, impostazioni: Impostazioni) -> tuple[str, str | None]:
    if fmt in FORMATI_CONVERTER or fmt in FORMATI_TESTO:
        return IN_ATTESA, None
    if fmt in FORMATI_IMMAGINE:
        return (IN_ATTESA, None) if impostazioni.ocr_rag else (OCR_INCOMPLETO, IMMAGINE_SENZA_OCR)
    return ESCLUSO, FORMATO_NON_LETTO


class Indicizzatore:
    """Il giro di aggiornamento dei testi (chiamato dal worker). `documenti`: DocumentiClient
    del converter; `rag_http` e `chiave_cifratura`: per l'OCR del RAG dell'ente (facoltativo);
    `nocobase_ente`: codice dell'ente a cui appartengono i contratti (vuoto = tutti gli enti)."""

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], sessionmaker_nocobase, documenti,
                 impostazioni: Impostazioni | None = None, *, rag_http=None, chiave_cifratura: str = "",
                 nocobase_ente: str | None = None):  # fmt: skip
        self.sessionmaker = sessionmaker
        self.sessionmaker_nocobase = sessionmaker_nocobase or sessionmaker
        self.documenti = documenti
        self.impostazioni = impostazioni or Impostazioni.da_ambiente()
        self.rag_http = rag_http
        self.chiave_cifratura = chiave_cifratura
        self.nocobase_ente = (nocobase_ente or "").strip() or None

    async def giro(self) -> dict[str, int]:
        """Allinea file e atti di tutti gli enti attivi, poi estrae i documenti in attesa."""
        esiti = {"nuovi": 0, "cambiati": 0, "tolti": 0, "estratti": 0}
        async with self.sessionmaker() as db:
            enti = (await db.scalars(select(Ente).where(Ente.attivo.is_(True)))).all()
        for ente in enti:
            for k, n in (await self.allinea_atti(ente.id)).items():
                esiti[k] += n
            if self.nocobase_ente is None or ente.codice == self.nocobase_ente:
                for k, n in (await self.allinea_contratti(ente.id)).items():
                    esiti[k] += n
        esiti["estratti"] = await self.estrai_in_attesa()
        return esiti

    # --- file della cartella CONTRATTI ---

    async def _cartelle(self, db: AsyncSession, ente_id: str) -> tuple[Path | None, dict[str, str] | None]:
        from common import atti_aura as aa

        radice = await aa.percorso(db, aa.CHIAVE_CONTRATTI, ente_id) or aa.radice_contratti()
        async with self.sessionmaker_nocobase() as dbn:
            contratti = await aa.contratti(db, ente_id, dbn=dbn)
        if contratti is None:
            return radice, None
        return radice, {c["id"]: c["cartella"] for c in contratti if c.get("cartella")}

    async def allinea_contratti(self, ente_id: str) -> dict[str, int]:
        esiti = {"nuovi": 0, "cambiati": 0, "tolti": 0}
        async with self.sessionmaker() as db:
            radice, cartelle = await self._cartelle(db, ente_id)
        if radice is None or cartelle is None:
            return esiti
        if not radice.is_dir():  # condivisione non montata: non si cancella niente
            log.warning("Ricerca nei documenti: la cartella CONTRATTI %s non è raggiungibile", radice)
            return esiti
        elenco = await asyncio.to_thread(elenca_file, radice, cartelle)
        trovati = {chiave(ORIGINE_CONTRATTI, f.percorso): f for f in elenco.file}
        async with self.sessionmaker() as db:
            righe = (await db.execute(
                select(TestoDocumento.id, TestoDocumento.chiave, TestoDocumento.mtime, TestoDocumento.dimensione,
                       TestoDocumento.contratto_id, TestoDocumento.fase)
                .where(TestoDocumento.ente_id == ente_id, TestoDocumento.origine == ORIGINE_CONTRATTI)
            )).all()  # fmt: skip
            registrate = {r.chiave: r for r in righe}
            da_togliere = [r.id for k, r in registrate.items()
                           if k not in trovati and r.contratto_id not in elenco.non_lette]  # fmt: skip
            for i in range(0, len(da_togliere), 500):
                await db.execute(delete(TestoDocumento).where(TestoDocumento.id.in_(da_togliere[i:i + 500])))
            esiti["tolti"] = len(da_togliere)
            for k, f in trovati.items():
                r = registrate.get(k)
                if r is None:
                    stato, errore = _stato_iniziale(formato(f.nome), self.impostazioni)
                    db.add(TestoDocumento(
                        ente_id=ente_id, chiave=k, origine=ORIGINE_CONTRATTI, contratto_id=f.contratto_id, fase=f.fase,
                        percorso=f.percorso, nome=f.nome, formato=formato(f.nome), dimensione=f.dimensione,
                        mtime=f.mtime, stato=stato, ultimo_esito=None if stato == IN_ATTESA else stato, errore=errore,
                    ))  # fmt: skip
                    esiti["nuovi"] += 1
                elif (r.mtime, r.dimensione) != (f.mtime, f.dimensione):
                    stato, errore = _stato_iniziale(formato(f.nome), self.impostazioni)
                    valori: dict[str, Any] = {"mtime": f.mtime, "dimensione": f.dimensione, "contratto_id": f.contratto_id,
                                              "fase": f.fase}  # fmt: skip
                    if stato == IN_ATTESA:
                        valori |= {"stato": IN_ATTESA, "tentativi": 0}
                    await db.execute(update(TestoDocumento).where(TestoDocumento.id == r.id).values(**valori))
                    esiti["cambiati"] += 1
                elif (r.contratto_id, r.fase) != (f.contratto_id, f.fase):
                    await db.execute(update(TestoDocumento).where(TestoDocumento.id == r.id)
                                     .values(contratto_id=f.contratto_id, fase=f.fase))  # fmt: skip
                if (esiti["nuovi"] + esiti["cambiati"]) % 500 == 499:
                    await db.commit()
            await db.commit()
        return esiti

    # --- testo degli atti ---

    async def allinea_atti(self, ente_id: str) -> dict[str, int]:
        esiti = {"nuovi": 0, "cambiati": 0, "tolti": 0}
        async with self.sessionmaker() as db:
            bozze = (await db.execute(
                select(Bozza.id, Bozza.updated_at, Bozza.created_at, Bozza.contratto_id, Bozza.fase_id, Bozza.oggetto)
                .where(Bozza.ente_id == ente_id)
            )).all()  # fmt: skip
            righe = {r.bozza_id: r for r in (await db.execute(
                select(TestoDocumento.id, TestoDocumento.bozza_id, TestoDocumento.mtime, TestoDocumento.sha256)
                .where(TestoDocumento.ente_id == ente_id, TestoDocumento.origine == ORIGINE_ATTO)
            )).all()}  # fmt: skip
            presenti = {b.id for b in bozze}
            tolte = [r.id for bid, r in righe.items() if bid not in presenti]
            if tolte:
                await db.execute(delete(TestoDocumento).where(TestoDocumento.id.in_(tolte)))
            esiti["tolti"] = len(tolte)
            fasi = {f.id: f.nome_sottocartella for f in (await db.scalars(select(Fase).where(Fase.ente_id == ente_id))).all()}
            # orologio del database, che scrive updated_at (il fuso può essere diverso dal worker)
            recente = _ms(await db.scalar(select(func.now(type_=DateTime)))) - RICONTROLLO_ATTI_MS
            fatti = 0
            for b in bozze:
                mtime = _ms(b.updated_at or b.created_at)
                r = righe.get(b.id)
                # updated_at ha la precisione del secondo: un atto modificato di recente si ricontrolla
                # con l'impronta, perché due modifiche nello stesso secondo hanno la stessa data
                if r is not None and r.mtime == mtime and (mtime or 0) < recente:
                    continue
                if fatti >= self.impostazioni.max_file:
                    break  # il resto al prossimo giro
                testo = pulisci(await db.scalar(select(Bozza.contenuto_testo).where(Bozza.id == b.id)) or "")
                troncato = len(testo) > self.impostazioni.max_caratteri
                testo = testo[: self.impostazioni.max_caratteri]
                if r is not None and r.mtime == mtime and r.sha256 == impronta(testo):
                    continue
                stato = INDICIZZATO if testo.strip() else ESCLUSO
                valori = dict(
                    contratto_id=b.contratto_id, fase=fasi.get(b.fase_id), nome=((b.oggetto or "").strip() or "Atto senza oggetto")[:255],
                    formato="atto", dimensione=len(testo), mtime=mtime, sha256=impronta(testo), testo=testo,
                    caratteri=len(testo), sezioni=None, stato=stato, ultimo_esito=stato, tentativi=0,
                    errore=("Testo troncato: la parte finale non è cercabile" if troncato
                            else None if testo.strip() else "Atto senza testo"),
                    indicizzato_il=datetime.now().replace(microsecond=0),
                )  # fmt: skip
                if r is None:
                    db.add(TestoDocumento(ente_id=ente_id, chiave=chiave(ORIGINE_ATTO, b.id), origine=ORIGINE_ATTO,
                                          bozza_id=b.id, **valori))  # fmt: skip
                    esiti["nuovi"] += 1
                else:
                    await db.execute(update(TestoDocumento).where(TestoDocumento.id == r.id).values(**valori))
                    esiti["cambiati"] += 1
                fatti += 1
            await db.commit()
        return esiti

    # --- estrazione ---

    async def estrai_in_attesa(self, limite: int | None = None) -> int:
        """Estrae il testo dei documenti in attesa (i più vecchi prima). Si ferma dopo tre errori
        temporanei di fila (converter o RAG non raggiungibili): li riprende il giro successivo."""
        limite = limite or self.impostazioni.max_file
        async with self.sessionmaker() as db:
            ids = (await db.scalars(
                select(TestoDocumento.id)
                .where(TestoDocumento.origine == ORIGINE_CONTRATTI, TestoDocumento.stato == IN_ATTESA)
                .order_by(TestoDocumento.aggiornato_il, TestoDocumento.id).limit(limite)
            )).all()  # fmt: skip
        fatti, temporanei = 0, 0
        for documento_id in ids:
            esito = await self.estrai(documento_id)
            fatti += 1
            temporanei = temporanei + 1 if esito == IN_ATTESA else 0
            if temporanei >= 3:
                log.warning("Ricerca nei documenti: estrazione sospesa dopo tre errori temporanei di fila")
                break
        return fatti

    async def estrai(self, documento_id: str) -> str:
        """Estrae il testo di un documento in attesa e ne registra l'esito (che restituisce)."""
        from common import atti_aura as aa

        async with self.sessionmaker() as db:
            riga = await db.get(TestoDocumento, documento_id)
            if riga is None or riga.stato != IN_ATTESA:
                return riga.stato if riga else ESCLUSO
            radice = await aa.percorso(db, aa.CHIAVE_CONTRATTI, riga.ente_id) or aa.radice_contratti()
            ente = await db.get(Ente, riga.ente_id)
            valori = await self._estrai_file(riga, radice, ente)
            if valori.get("stato") == IN_ATTESA:
                riga.tentativi = (riga.tentativi or 0) + 1
                if riga.tentativi >= self.impostazioni.max_tentativi:
                    valori["stato"] = FALLITO
            for k, v in valori.items():
                setattr(riga, k, v)
            if riga.stato != IN_ATTESA:
                riga.ultimo_esito = riga.stato
                riga.indicizzato_il = datetime.now().replace(microsecond=0)
            await db.commit()
            return riga.stato

    async def _estrai_file(self, riga: TestoDocumento, radice: Path | None, ente) -> dict[str, Any]:
        imp = self.impostazioni
        if radice is None:
            return {"stato": IN_ATTESA, "errore": "Cartella CONTRATTI non configurata"}
        percorso = radice / riga.percorso
        try:
            dimensione = (await asyncio.to_thread(percorso.stat)).st_size
            if dimensione > imp.max_mb * 1024 * 1024:
                return {"stato": TROPPO_GRANDE, "dimensione": dimensione, "testo": None, "sezioni": None, "caratteri": None,
                        "errore": f"File di {dimensione / 1024 / 1024:.1f} MB, oltre il limite di {imp.max_mb:g} MB"}  # fmt: skip
            contenuto = await asyncio.to_thread(percorso.read_bytes)
        except FileNotFoundError:
            return {"stato": ESCLUSO, "errore": "File non più presente"}  # lo toglie il prossimo giro
        except OSError as e:
            return {"stato": IN_ATTESA, "errore": f"File non leggibile: {e}"[:1000]}
        sha = impronta(contenuto)
        if sha == riga.sha256 and riga.ultimo_esito and riga.ultimo_esito != IN_ATTESA:
            return {"stato": riga.ultimo_esito, "dimensione": len(contenuto)}  # stesso contenuto: stesso esito
        base = {"sha256": sha, "dimensione": len(contenuto), "testo": None, "sezioni": None, "caratteri": None}
        fmt = riga.formato or formato(riga.nome)
        try:
            if fmt in FORMATI_TESTO:
                testo, sezioni = pulisci(testo_di_file(contenuto)), None
            elif fmt in FORMATI_IMMAGINE:
                testo, sezioni = con_pagine(await self._ocr(contenuto, riga.nome, ente))
            else:
                try:
                    markdown = await self.documenti.markdown(contenuto, riga.nome, pagine_separate=True)
                    testo, sezioni = da_markdown(markdown, fmt)
                except DocumentiError as e:
                    if not e.scansionato:
                        raise
                    if not imp.ocr_rag:
                        return base | {"stato": OCR_INCOMPLETO, "errore": OCR_NON_ATTIVO}
                    testo, sezioni = con_pagine(await self._ocr(contenuto, riga.nome, ente))
        except DocumentiError as e:
            if e.stato == 413:
                return base | {"stato": TROPPO_GRANDE, "errore": str(e)[:1000]}
            return base | {"stato": FALLITO if e.definitivo else IN_ATTESA, "errore": str(e)[:1000]}
        except _OcrNonRiuscito as e:
            return base | {"stato": IN_ATTESA if e.temporaneo else OCR_INCOMPLETO, "errore": str(e)[:1000]}
        errore = None
        if len(testo) > imp.max_caratteri:
            testo = testo[: imp.max_caratteri]
            sezioni = [s for s in sezioni or [] if s["inizio"] < len(testo)] or None
            errore = f"Testo troncato a {imp.max_caratteri} caratteri: la parte finale non è cercabile"
        return base | {"stato": INDICIZZATO, "testo": testo, "sezioni": sezioni, "caratteri": len(testo), "errore": errore}

    async def _ocr(self, contenuto: bytes, nome: str, ente) -> list[str]:
        """Pagine lette dall'OCR del RAG dell'ente (common/scansioni.py)."""
        from common import scansioni

        if not self.impostazioni.ocr_rag:
            raise _OcrNonRiuscito(IMMAGINE_SENZA_OCR)
        rag = scansioni.rag_dell_ente(self.rag_http, ente, self.chiave_cifratura) if self.rag_http else None
        try:
            return await scansioni.pagine_dal_rag(rag, contenuto, nome, timeout=self.impostazioni.timeout_ocr)
        except scansioni.ScansioneNonLetta as e:
            raise _OcrNonRiuscito(str(e), e.temporaneo) from e


class _OcrNonRiuscito(Exception):
    def __init__(self, messaggio: str, temporaneo: bool = False):
        super().__init__(messaggio)
        self.temporaneo = temporaneo
