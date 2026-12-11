"""A2 (da MikeOSS, docs/document-text-search.md) - ricerca testuale in tutti i documenti accessibili.

Cerca un testo letterale (2-500 caratteri, senza badare alle maiuscole) nel testo estratto dei
documenti (`testi_documenti`, aggiornato dal worker: common/testi_documenti.py). L'ordine è sempre:

1. **permessi** (`permessi`, `condizione`): le regole già in vigore per gli atti
   (common/atti_aura.ambito_atti, api/src/ambito_bozze.py), con gli atti visibili letti al momento
   dalla tabella delle bozze:
   - Admin e Amministrativi: tutti i documenti dell'ente (file dei contratti e atti);
   - RUP (gruppo RUP e/o e-mail nella tabella `rup` di NocoBase): i file dei contratti di cui è RUP
     (contratti.rup_email), gli atti di quei contratti e i propri atti senza contratto;
   - gli altri gruppi (e un RUP che non è nella tabella): solo i propri atti;
2. **ambito** (`Ambito`): un contratto, una fase di un contratto, tutti i documenti accessibili,
   i soli atti, un documento;
3. solo dopo, **conteggi ed estratti**: per ogni documento trovato il primo estratto, con lo
   scostamento (caratteri Unicode, da 0) e la pagina; la paginazione è per documento (1-20).

Ogni risposta porta la **copertura** (`copertura`): documenti indicizzati, in attesa, falliti,
con OCR incompleto, troppo grandi, esclusi. Zero risultati non provano che un testo manchi.

Database: su MySQL/MariaDB `LIKE` sulla colonna LONGTEXT con la collazione della tabella (quella di
`enti`, *_ci: senza maiuscole e, con utf8mb4_unicode_ci o utf8mb4_0900_ai_ci, senza accenti) e
`LOCATE` per la posizione; se c'è l'indice FULLTEXT ngram (0101, solo MySQL) si usa prima
`MATCH ... AGAINST` sul tratto alfanumerico più lungo del testo cercato, come prefiltro, e il LIKE
conferma sempre (RICERCA_DOCUMENTI_FULLTEXT=no lo spegne). Su SQLite (test) `lower(...) LIKE`.
"""

from __future__ import annotations

import os
import re
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import and_, case, false, func, literal, or_, select, text, union_all
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from common import testi_documenti as td
from common.models import Bozza, TestoDocumento

T = TestoDocumento

MIN_CARATTERI = 2
MAX_CARATTERI = 500
MAX_PER_PAGINA = 20
CONTESTO = 150  # caratteri prima e dopo il testo trovato nell'estratto
MAX_TESTO_ANTEPRIMA = 100_000  # caratteri restituiti dall'anteprima di un documento senza pagine

TUTTI, RUP, PROPRI = "tutti", "rup", "propri"
AMBITI = ("tutti", "atti", "contratto", "fase", "documento")

AVVISO = (
    "Zero risultati non provano che un testo manchi: la ricerca legge solo i documenti già "
    "indicizzati; quelli in attesa, non letti, scansionati senza OCR, troppo grandi o in formati "
    "non leggibili non sono stati cercati."
)


class RicercaNonValida(ValueError):
    pass


class RicercaTroppoLunga(RuntimeError):
    """La ricerca ha superato RICERCA_DOCUMENTI_TIMEOUT secondi (predefiniti 30) (solo MySQL: MAX_EXECUTION_TIME)."""


def _timeout_ms() -> int:
    try:
        return max(1000, int(float(os.environ.get("RICERCA_DOCUMENTI_TIMEOUT") or 30) * 1000))
    except ValueError:
        return 30_000


# --- permessi -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Permessi:
    ente_id: str
    utente_id: str
    modalita: str  # TUTTI, RUP, PROPRI
    contratti: frozenset[str] = frozenset()  # RUP: id (stringa) dei contratti di cui è RUP
    atti: frozenset[str] = frozenset()  # RUP e PROPRI: id delle bozze visibili (regole di «I miei atti»)

    def contratto_visibile(self, contratto_id: str | None) -> bool:
        return self.modalita == TUTTI or (self.modalita == RUP and str(contratto_id) in self.contratti)


async def permessi(db: AsyncSession, dbn: AsyncSession | None, user, ente_id: str) -> Permessi:
    """I permessi dell'utente sui documenti, dalle stesse regole di «I miei atti»: gli atti visibili
    si leggono ora dalla tabella delle bozze (contratto e autore attuali), così la ricerca filtra
    con le sole colonne di testi_documenti e gli indici."""
    from common import atti_aura as aa

    amb = await aa.ambito_atti(db, dbn, user)
    if amb.modalita == aa.AMBITO_TUTTI:
        return Permessi(ente_id, user.id, TUTTI)
    propri_liberi = and_(Bozza.owner_id == user.id, Bozza.contratto_id.is_(None))
    if amb.modalita == aa.AMBITO_RUP and amb.rup_email:
        contratti = frozenset(await aa.contratti_del_rup(dbn, amb.rup_email))
        visibili = or_(Bozza.contratto_id.in_(sorted(contratti)), propri_liberi) if contratti else propri_liberi
        atti = (await db.scalars(select(Bozza.id).where(Bozza.ente_id == ente_id, visibili))).all()
        return Permessi(ente_id, user.id, RUP, contratti, frozenset(atti))
    atti = (await db.scalars(select(Bozza.id).where(Bozza.ente_id == ente_id, Bozza.owner_id == user.id))).all()
    return Permessi(ente_id, user.id, PROPRI, atti=frozenset(atti))


def rami(p: Permessi) -> list:
    """Le condizioni dei documenti visibili, una per «ramo» (file dei contratti, atti): la ricerca
    le unisce con UNION ALL, perché con un OR MySQL non userebbe gli indici (va su tutto l'ente)."""
    base = T.ente_id == p.ente_id
    if p.modalita == TUTTI:
        return [base]
    elenco = []
    if p.modalita == RUP and p.contratti:
        elenco.append(and_(base, T.origine == td.ORIGINE_CONTRATTI, T.contratto_id.in_(sorted(p.contratti))))
    if p.atti:
        elenco.append(and_(base, T.origine == td.ORIGINE_ATTO, T.bozza_id.in_(sorted(p.atti))))
    return elenco or [false()]


def condizione(p: Permessi):
    """Documenti visibili, in una sola condizione (conteggi e letture di un documento)."""
    r = rami(p)
    return r[0] if len(r) == 1 else or_(*r)


# --- ambito ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Ambito:
    tipo: str = "tutti"  # AMBITI
    contratto_id: str | None = None
    fase: str | None = None  # "09" o "09_Atto"
    documento_id: str | None = None

    @classmethod
    def da_valori(cls, tipo: str | None = None, contratto_id: Any = None, fase: str | None = None,
                  documento_id: str | None = None) -> Ambito:  # fmt: skip
        """Ambito da parametri liberi (API, assistente); errore se incompleto."""
        contratto = str(contratto_id).strip() if contratto_id not in (None, "") else None
        fase = (fase or "").strip() or None
        tipo = (tipo or "").strip() or ("documento" if documento_id else "fase" if fase else
                                        "contratto" if contratto else "tutti")  # fmt: skip
        if tipo not in AMBITI:
            raise RicercaNonValida(f"Ambito non valido: {tipo} (ammessi: {', '.join(AMBITI)})")
        if tipo in ("contratto", "fase") and not contratto:
            raise RicercaNonValida("Indica il contratto")
        if tipo == "fase" and not fase:
            raise RicercaNonValida("Indica la fase")
        if tipo == "documento" and not documento_id:
            raise RicercaNonValida("Indica il documento")
        if contratto and len(contratto) > 36:
            raise RicercaNonValida("Contratto non valido")
        return cls(tipo, contratto, fase, documento_id)

    def condizione(self):
        if self.tipo == "atti":
            return T.origine == td.ORIGINE_ATTO
        if self.tipo == "contratto":
            return T.contratto_id == self.contratto_id
        if self.tipo == "fase":
            fase = T.fase == self.fase
            if re.fullmatch(r"\d{2}", self.fase or ""):
                fase = T.fase.like(f"{self.fase}\\_%", escape="\\")
            return and_(T.contratto_id == self.contratto_id, fase)
        if self.tipo == "documento":
            return T.id == self.documento_id
        return literal(True)

    def out(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v is not None}


def _base(*colonne):
    return select(*colonne).select_from(T)


# --- testo cercato --------------------------------------------------------------------------------


def valida(testo: str | None) -> str:
    """Il testo da cercare, letterale (spazi e punteggiatura compresi)."""
    testo = (testo or "").replace("\x00", "")
    if not testo.strip() or len(testo) < MIN_CARATTERI:
        raise RicercaNonValida(f"Scrivi almeno {MIN_CARATTERI} caratteri")
    if len(testo) > MAX_CARATTERI:
        raise RicercaNonValida(f"Al massimo {MAX_CARATTERI} caratteri")
    return testo


def _dialetto(db: AsyncSession) -> str:
    return db.bind.dialect.name if db.bind is not None else "sqlite"


def _normalizzato(testo: str) -> tuple[str, list[int]]:
    """Testo senza accenti e senza maiuscole, con la posizione originale di ogni carattere."""
    caratteri, indici = [], []
    for i, c in enumerate(testo):
        n = "".join(x for x in unicodedata.normalize("NFD", c) if not unicodedata.combining(x)).casefold()
        caratteri.append(n)
        indici.extend([i] * len(n))
    return "".join(caratteri), indici


def trova(testo: str, q: str) -> int:
    """Posizione (da 0) di q nel testo senza badare a maiuscole e accenti, -1 se non c'è."""
    t, indici = _normalizzato(testo)
    i = t.find(_normalizzato(q)[0])
    return indici[i] if i >= 0 else -1


def _contiene(db: AsyncSession, q: str):
    if _dialetto(db) in ("mysql", "mariadb"):
        return T.testo.contains(q, autoescape=True)  # collazione *_ci della tabella
    return T.testo.icontains(q, autoescape=True)


def _posizione(db: AsyncSession, q: str):
    """Posizione (da 1) della prima occorrenza, con le stesse regole del LIKE."""
    if _dialetto(db) in ("mysql", "mariadb"):
        return func.locate(q, T.testo)
    return func.instr(func.lower(T.testo), q.lower())


_FULLTEXT: dict[int, tuple[float, int | None]] = {}  # motore -> (quando, ngram_token_size o None)
_RE_TRATTO = re.compile(r"\w+")


async def _fulltext(db: AsyncSession) -> int | None:
    """ngram_token_size se l'indice FULLTEXT ngram c'è e si può usare, altrimenti None."""
    if _dialetto(db) not in ("mysql", "mariadb") or os.environ.get("RICERCA_DOCUMENTI_FULLTEXT", "").lower() in ("no", "0", "false"):
        return None
    chiave = id(db.bind)
    adesso = time.monotonic()
    if chiave in _FULLTEXT and adesso - _FULLTEXT[chiave][0] < 600:
        return _FULLTEXT[chiave][1]
    try:
        c = await db.scalar(text(
            "SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = DATABASE() "
            "AND TABLE_NAME = 'testi_documenti' AND INDEX_NAME = 'ft_testi_documenti_testo'"))  # fmt: skip
        dimensione = int(await db.scalar(text("SELECT @@ngram_token_size"))) if c else None
    except Exception:  # noqa: BLE001 - MariaDB senza la variabile, permessi: niente prefiltro
        dimensione = None
    _FULLTEXT[chiave] = (adesso, dimensione)
    return dimensione


def frase_fulltext(q: str, ngram: int) -> str | None:
    """Il tratto alfanumerico più lungo del testo cercato, tra virgolette (frase in BOOLEAN MODE):
    ogni documento che contiene il testo contiene anche quel tratto, quindi il prefiltro non perde
    risultati. None se non c'è un tratto lungo almeno quanto un ngram."""
    tratti = [t for t in _RE_TRATTO.findall(q) if len(t) >= ngram]
    return f'"{max(tratti, key=len)}"' if tratti else None


async def _condizione_testo(db: AsyncSession, q: str) -> list:
    condizioni = [_contiene(db, q)]
    ngram = await _fulltext(db)
    if ngram and (frase := frase_fulltext(q, ngram)):
        condizioni.insert(0, text("MATCH (testi_documenti.testo) AGAINST (:frase_ft IN BOOLEAN MODE)").bindparams(frase_ft=frase))
    return condizioni


# --- ricerca --------------------------------------------------------------------------------------


@dataclass
class Risultato:
    id: str
    nome: str
    origine: str
    contratto_id: str | None
    fase: str | None
    percorso: str | None
    formato: str | None
    bozza_id: str | None
    pagina: int | None = None
    inizio: int | None = None  # scostamento (da 0) del testo trovato nel documento
    fine: int | None = None
    estratto: str = ""
    evidenza: tuple[int, int] | None = None  # posizione del testo trovato nell'estratto

    def out(self) -> dict:
        d = dict(self.__dict__)
        d["evidenza"] = list(self.evidenza) if self.evidenza else None
        return d


async def _estratto(db: AsyncSession, documento_id: str, posizione: int, lunghezza: int, contesto: int) -> tuple[str, tuple[int, int]]:
    """Estratto intorno alla posizione (da 1): tagliato agli spazi, con «…» ai bordi."""
    inizio = max(1, posizione - contesto)
    richiesto = lunghezza + 2 * contesto
    pezzo = await db.scalar(select(func.substr(T.testo, inizio, richiesto)).where(T.id == documento_id)) or ""
    a, b = posizione - inizio, posizione - inizio + lunghezza
    fine_documento = len(pezzo) < richiesto
    sinistra, destra = 0, len(pezzo)
    if inizio > 1 and (s := pezzo.find(" ", 0, a)) >= 0:
        sinistra = s + 1  # niente parola tagliata all'inizio
    if not fine_documento and (d := pezzo.rfind(" ", b)) >= b:
        destra = d
    prefisso = "…" if inizio > 1 else ""
    suffisso = "" if fine_documento else "…"
    return f"{prefisso}{pezzo[sinistra:destra]}{suffisso}", (len(prefisso) + a - sinistra, len(prefisso) + b - sinistra)


async def cerca(db: AsyncSession, p: Permessi, testo: str, ambito: Ambito | None = None, *, offset: int = 0,
                limite: int = 10, contesto: int = CONTESTO, con_copertura: bool = True) -> dict:  # fmt: skip
    """Documenti visibili all'utente, nell'ambito, che contengono il testo (letterale, senza
    maiuscole): per ognuno il primo estratto con pagina e scostamento. Paginazione per documento:
    `prossimo` è l'offset della pagina successiva (None se non ce ne sono altri)."""
    q = valida(testo)
    ambito = ambito or Ambito()
    if not 1 <= limite <= MAX_PER_PAGINA:
        raise RicercaNonValida(f"Documenti per pagina: da 1 a {MAX_PER_PAGINA}")
    offset = max(0, int(offset))
    # 1. permessi e ambito, 2. testo: solo gli id, ordinati (la posizione si calcola dopo, sui pochi)
    colonne = (T.id, T.nome, T.origine, T.contratto_id, T.fase, T.percorso, T.formato, T.bozza_id, T.sezioni)
    filtro = [ambito.condizione(), T.stato == td.INDICIZZATO, *(await _condizione_testo(db, q))]
    selezioni = [_base(*colonne).where(ramo, *filtro) for ramo in rami(p)]
    if len(selezioni) == 1:
        stmt = selezioni[0].order_by(T.contratto_id, T.fase, T.nome, T.id)
    else:
        u = union_all(*selezioni).subquery()
        stmt = select(u).order_by(u.c.contratto_id, u.c.fase, u.c.nome, u.c.id)
    stmt = stmt.offset(offset).limit(limite + 1)
    if _dialetto(db) in ("mysql", "mariadb"):  # MariaDB lo ignora (commento)
        stmt = stmt.prefix_with(f"/*+ MAX_EXECUTION_TIME({_timeout_ms()}) */")
    try:
        righe = (await db.execute(stmt)).all()
    except OperationalError as e:
        if "3024" in str(e.orig):  # tempo massimo superato
            raise RicercaTroppoLunga("Ricerca troppo lunga: restringi l'ambito (un contratto) o usa un testo più preciso") from e
        raise
    altri = len(righe) > limite
    risultati = []
    for r in righe[:limite]:
        ris = Risultato(r.id, r.nome, r.origine, r.contratto_id, r.fase, r.percorso, r.formato, r.bozza_id)
        posizione = await db.scalar(select(_posizione(db, q)).where(T.id == r.id))
        if not posizione:  # LIKE senza accenti (collazione *_ai_ci) ma LOCATE con: «perche» in «PERCHÉ»
            posizione = trova(await db.scalar(select(T.testo).where(T.id == r.id)) or "", q) + 1
        if posizione:
            ris.inizio, ris.fine = posizione - 1, posizione - 1 + len(q)
            ris.pagina = td.pagina_di(r.sezioni, ris.inizio)
            ris.estratto, ris.evidenza = await _estratto(db, r.id, posizione, len(q), contesto)
        risultati.append(ris)
    risposta = {
        "testo": q,
        "ambito": ambito.out(),
        "risultati": [r.out() for r in risultati],
        "offset": offset,
        "prossimo": offset + limite if altri else None,
    }
    if con_copertura:
        risposta["copertura"] = await copertura(db, p, ambito)
    return risposta


async def copertura(db: AsyncSession, p: Permessi, ambito: Ambito | None = None) -> dict:
    """Quanti documenti visibili nell'ambito sono cercabili e quanti no, per stato."""
    ambito = ambito or Ambito()
    parziale = case((and_(T.stato == td.INDICIZZATO, T.errore.is_not(None)), 1), else_=0)
    righe = (await db.execute(
        _base(T.stato, func.count(T.id), func.sum(parziale), func.max(T.indicizzato_il))
        .where(condizione(p), ambito.condizione()).group_by(T.stato)
    )).all()  # fmt: skip
    per_stato = {s: 0 for s in td.STATI}
    parziali, ultimo = 0, None
    for stato, n, parz, quando in righe:
        per_stato[stato] = per_stato.get(stato, 0) + int(n)
        parziali += int(parz or 0)
        if quando and (ultimo is None or quando > ultimo):
            ultimo = quando
    non_cercati = sum(per_stato[s] for s in (td.IN_ATTESA, td.FALLITO, td.OCR_INCOMPLETO, td.TROPPO_GRANDE))
    return {
        "totale": sum(per_stato.values()),
        "indicizzati": per_stato[td.INDICIZZATO],
        "parziali": parziali,  # indicizzati con il testo troncato
        "in_attesa": per_stato[td.IN_ATTESA],
        "falliti": per_stato[td.FALLITO],
        "ocr_incompleto": per_stato[td.OCR_INCOMPLETO],
        "troppo_grandi": per_stato[td.TROPPO_GRANDE],
        "esclusi": per_stato[td.ESCLUSO],
        "completa": non_cercati == 0 and parziali == 0,
        "ultimo_aggiornamento": ultimo.isoformat() if ultimo else None,
        "avviso": AVVISO,
    }


def descrivi_copertura(c: dict) -> str:
    """Copertura in una riga, per il prompt dell'assistente e i messaggi."""
    parti = [f"{c['indicizzati']} documenti cercati su {c['totale']}"]
    for chiave, nome in (("in_attesa", "in attesa di lettura"), ("falliti", "non letti per errore"),
                         ("ocr_incompleto", "scansioni senza testo (OCR)"), ("troppo_grandi", "troppo grandi"),
                         ("esclusi", "in formati non leggibili"), ("parziali", "letti solo in parte")):  # fmt: skip
        if c.get(chiave):
            parti.append(f"{c[chiave]} {nome}")
    return ", ".join(parti)


async def documento(db: AsyncSession, p: Permessi, documento_id: str) -> TestoDocumento | None:
    """Il documento, se l'utente lo vede (permessi applicati come per la ricerca)."""
    riga = (await db.execute(_base(T.id).where(condizione(p), T.id == documento_id))).first()
    return await db.get(TestoDocumento, documento_id) if riga else None


async def testo_documento(db: AsyncSession, p: Permessi, documento_id: str, pagina: int | None = None) -> dict | None:
    """Testo di un documento (di una pagina, se ha pagine) per l'anteprima; None se non è visibile."""
    d = await documento(db, p, documento_id)
    if d is None:
        return None
    sezioni = d.sezioni or []
    vista = {"id": d.id, "nome": d.nome, "origine": d.origine, "contratto_id": d.contratto_id, "fase": d.fase,
             "percorso": d.percorso, "formato": d.formato, "stato": d.stato, "errore": d.errore,
             "pagine": len(sezioni) or None, "pagina": None, "inizio": 0}  # fmt: skip
    if d.stato != td.INDICIZZATO:
        return vista | {"testo": ""}
    if sezioni:
        numero = pagina or 1
        s = next((s for s in sezioni if s["pagina"] == numero), None)
        if s is None:
            raise RicercaNonValida(f"Pagina inesistente: il documento ha {len(sezioni)} pagine")
        pezzo = await db.scalar(select(func.substr(T.testo, s["inizio"] + 1, s["fine"] - s["inizio"])).where(T.id == d.id))
        return vista | {"pagina": numero, "inizio": s["inizio"], "testo": pezzo or ""}
    pezzo = await db.scalar(select(func.substr(T.testo, 1, MAX_TESTO_ANTEPRIMA)).where(T.id == d.id)) or ""
    return vista | {"testo": pezzo, "troncato": (d.caratteri or 0) > MAX_TESTO_ANTEPRIMA}


async def contratti_cercabili(db: AsyncSession, p: Permessi) -> dict[str, int]:
    """{id del contratto: documenti} dei contratti con documenti visibili."""
    righe = (await db.execute(
        _base(T.contratto_id, func.count(T.id)).where(condizione(p), T.contratto_id.is_not(None)).group_by(T.contratto_id)
    )).all()  # fmt: skip
    return {str(c): int(n) for c, n in righe}


# --- assistente -----------------------------------------------------------------------------------
# I migliori estratti per una domanda in linguaggio naturale: la ricerca è letterale, quindi dalla
# domanda si prendono i termini (frasi tra virgolette, codici e numeri, parole significative ridotte
# alla radice), si cerca ciascuno e si tengono i documenti che ne contengono di più.

_PAROLE_VUOTE_EXTRA = {
    "documento", "documenti", "contratto", "contratti", "testo", "dice", "dicono", "trova", "trovare", "cerca",
    "cercare", "clausola", "clausole", "presente", "presenti", "prevede", "previsto", "prevista", "riguarda",
    "nell", "negli", "della", "delle", "degli", "questo", "questa", "sono", "essere", "quali", "quale",
    "atto", "atti", "esiste", "esistono", "elenca", "indica", "spiega", "riassumi", "tutti", "tutte",
}
_RE_FRASE = re.compile(r'"([^"]{2,200})"|«([^»]{2,200})»|“([^”]{2,200})”')
_RE_CODICE = re.compile(r"\b(?=[\w./-]*\d)[\w./-]{3,40}\b")
_RE_PAROLA = re.compile(r"[^\W\d_]{4,}")
MAX_TERMINI = 6


def termini(domanda: str) -> list[str]:
    """Termini letterali da cercare per una domanda: frasi tra virgolette, codici e numeri (CIG,
    importi, date, articoli), parole significative (radice italiana se lunghe)."""
    from common.ricerca import _PAROLE_VUOTE, _stemmer, normalizza

    scelti: list[str] = []

    def aggiungi(t: str) -> None:
        t = t.strip(" .,;:")
        if len(t) >= MIN_CARATTERI and t.lower() not in (s.lower() for s in scelti):
            scelti.append(t[:MAX_CARATTERI])

    for m in _RE_FRASE.finditer(domanda):
        aggiungi(next(g for g in m.groups() if g))
    resto = _RE_FRASE.sub(" ", domanda)
    for m in _RE_CODICE.finditer(resto):
        aggiungi(m.group())
    parole = []
    for p in _RE_PAROLA.findall(resto):
        n = normalizza(p)
        if n in _PAROLE_VUOTE or n in _PAROLE_VUOTE_EXTRA:
            continue
        radice = _stemmer().stemWord(p.lower()) if len(p) >= 6 else p.lower()
        parole.append(radice if len(radice) >= 4 else p.lower())
    for p in sorted(dict.fromkeys(parole), key=len, reverse=True):
        aggiungi(p)
    return scelti[:MAX_TERMINI]


@dataclass
class EstrattiArchivio:
    """Estratti per l'assistente: blocchi per il prompt, fonti per l'app, documenti per la verifica
    delle citazioni ({id: {nome, …, sezioni: [{pagina, inizio, fine, testo}]}}), copertura."""

    termini: list[str]
    blocchi: str = ""
    fonti: list[dict] = field(default_factory=list)
    documenti: dict[str, dict] = field(default_factory=dict)
    copertura: dict = field(default_factory=dict)
    ambito: dict = field(default_factory=dict)
    testi: dict[str, dict] = field(default_factory=dict)  # per le citazioni verificate (non va all'app)

    def nota(self) -> str:
        """Riga per il prompt (fuori dai delimitatori: testo di AURA, non dei documenti)."""
        from common.llm import neutralizza_delimitatori

        cercati = ", ".join(f"«{neutralizza_delimitatori(t)}»" for t in self.termini) or "nessun termine utile"
        return (f"Ricerca nell'archivio dei documenti (testo letterale: {cercati}): {len(self.documenti)} documenti "
                f"con risultati; copertura: {descrivi_copertura(self.copertura)}. {AVVISO}")  # fmt: skip

    def risposta(self) -> dict:
        return {"copertura": self.copertura, "ricerca": {"termini": self.termini, "ambito": self.ambito},
                "documenti_archivio": self.documenti}  # fmt: skip


async def estratti_per_assistente(db: AsyncSession, p: Permessi, ambito: Ambito, domanda: str, *,
                                  budget: int = 8000, max_documenti: int = 5, contesto: int = 300) -> EstrattiArchivio:  # fmt: skip
    """I documenti che contengono più termini della domanda e i loro estratti (al più uno per
    termine), fino a `budget` caratteri, tra i delimitatori <<< >>> con nome e pagina."""
    from common.llm import neutralizza_delimitatori

    risultato = EstrattiArchivio(termini=termini(domanda), ambito=ambito.out())
    risultato.copertura = await copertura(db, p, ambito)
    trovati: dict[str, list[tuple[str, dict]]] = {}
    for termine in risultato.termini:
        r = await cerca(db, p, termine, ambito, limite=MAX_PER_PAGINA, contesto=contesto, con_copertura=False)
        for ris in r["risultati"]:
            trovati.setdefault(ris["id"], []).append((termine, ris))
    migliori = sorted(trovati.items(), key=lambda kv: (-len(kv[1]), kv[1][0][1]["nome"]))[:max_documenti]
    blocchi, usati = [], 0
    for documento_id, elenco in migliori:
        presi: list[int] = []
        for termine, ris in elenco:
            if ris["inizio"] is None or any(abs(ris["inizio"] - x) < contesto for x in presi):
                continue  # niente estratti che si sovrappongono nello stesso documento
            resto = budget - usati
            if resto < 300:
                break
            estratto = ris["estratto"] if len(ris["estratto"]) <= resto else ris["estratto"][:resto] + " […]"
            # «parte N» come i passaggi del RAG (le citazioni verificate di A1 riconoscono «parte»):
            # per i documenti dell'archivio la parte è la pagina; senza pagine, parte 1
            parte = ris["pagina"] or 1
            etichetta = f"{ris['nome']}, parte {parte}"
            contesto_doc = " · ".join(x for x in (
                f"pagina {ris['pagina']}" if ris["pagina"] else None,
                f"contratto {ris['contratto_id']}" if ris["contratto_id"] else None,
                f"fase {ris['fase']}" if ris["fase"] else None,
                "atto di AURA" if ris["origine"] == td.ORIGINE_ATTO else None,
            ) if x)  # fmt: skip
            intestazione = neutralizza_delimitatori(f"{etichetta}{' — ' + contesto_doc if contesto_doc else ''}")
            blocchi.append(f"<<< {intestazione} >>>\n{neutralizza_delimitatori(estratto)}\n<<< fine >>>")
            usati += len(estratto)
            presi.append(ris["inizio"])
            risultato.fonti.append({"documento": ris["nome"], "parte": parte, "pagina": ris["pagina"],
                                    "id": documento_id, "origine": "archivio"})  # fmt: skip
            doc = risultato.documenti.setdefault(documento_id, {
                "nome": ris["nome"], "origine": ris["origine"], "contratto_id": ris["contratto_id"], "fase": ris["fase"],
                "percorso": ris["percorso"], "sezioni": [],
            })  # fmt: skip
            doc["sezioni"].append({"parte": parte, "pagina": ris["pagina"], "inizio": ris["inizio"], "fine": ris["fine"],
                                   "termine": termine, "testo": estratto, "etichetta": etichetta})  # fmt: skip
    risultato.blocchi = "\n\n".join(blocchi)
    risultato.testi = await _testi_per_citazioni(db, risultato.documenti)
    return risultato


MAX_TESTO_CITAZIONI = 200_000  # documento senza pagine: testo letto per verificare le citazioni


async def _testi_per_citazioni(db: AsyncSession, documenti: dict[str, dict]) -> dict[str, dict]:
    """Testo sorgente degli estratti, per verificare le citazioni (A1, common/citazioni.Fonte):
    {id: {nome, sezioni: {parte: testo della pagina}, senza_parti}}; senza pagine il testo intero
    (al più MAX_TESTO_CITAZIONI caratteri) come parte 1."""
    testi: dict[str, dict] = {}
    for documento_id, doc in documenti.items():
        sezioni_doc = await db.scalar(select(T.sezioni).where(T.id == documento_id)) or []
        pagine = {s["pagina"] for s in doc["sezioni"] if s["pagina"]}
        parti: dict[int, str] = {}
        for s in sezioni_doc:
            if s["pagina"] in pagine:
                parti[s["pagina"]] = await db.scalar(
                    select(func.substr(T.testo, s["inizio"] + 1, s["fine"] - s["inizio"])).where(T.id == documento_id)) or ""
        if not parti:
            parti = {1: await db.scalar(select(func.substr(T.testo, 1, MAX_TESTO_CITAZIONI)).where(T.id == documento_id)) or ""}
        testi[documento_id] = {"nome": doc["nome"], "sezioni": parti, "senza_parti": not sezioni_doc}
    return testi
