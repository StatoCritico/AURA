"""Recupero dei passaggi delle fonti ufficiali di un argomento (indice locale spec_passaggi).

Come common/ricerca.py (stesse radici italiane, stessi sinonimi, stessa fusione per rango):
- **lessicale** BM25 sulle radici salvate con il passaggio (`termini`), più quelle di estremi,
  titolo e breve della fonte (una citazione come «decreto 192» trova la norma);
- **semantica** se c'è il modello di embedding e i passaggi hanno il vettore.

Filtri: argomento, solo fonti valide e confermate (le novità notturne da verificare no), «solo
vigenti» (esclude le abrogate), etichette, **regione** (fonti nazionali e UE più quelle della regione
scelta; senza regione solo le nazionali e UE) e **bandi** (solo aperti o in arrivo, per gli enti
pubblici e con la scadenza non passata), **sottoargomento** (sottoargomenti.py: prima le sue fonti e, se
i passaggi non bastano, il resto dell'argomento). Al più MAX_PER_FONTE passaggi della stessa fonte, perché
la risposta poggi su più fonti quando ce ne sono. Gli indici lessicali stanno in memoria finché
l'argomento non cambia (numero e ultimo id dei passaggi, ultima modifica delle fonti).
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.ricerca import Risultato, fondi, radici, semantica, termini_domanda
from common.specialistica import modelli as M
from common.specialistica import sottoargomenti as SA
from common.specialistica.indicizza import byte_in_vettore

log = logging.getLogger("common.specialistica")

MAX_PER_FONTE = 3
SOGLIA_SEMANTICA = 0.45
SOGLIA_RELATIVA = 0.2


@dataclass
class Trovato:
    passaggio_id: int
    fonte: M.SpecFonte
    riferimento: str
    testo: str
    punteggio: float
    semantica: bool = False

    def come_dict(self) -> dict:
        f = self.fonte
        return {"id": self.passaggio_id, "fonte_id": f.id, "chiave": f.chiave, "estremi": f.estremi,
                "titolo": f.titolo, "tipo": f.tipo, "categoria": f.categoria, "stato": f.stato,
                "riferimento": self.riferimento, "testo": self.testo, "url": url_fonte(f),
                "ambito": f.ambito, "regione": f.regione or None,
                "scadenza": f.scadenza.isoformat() if f.scadenza else None, "stato_bando": f.stato_bando,
                "punteggio": round(self.punteggio, 4)}  # fmt: skip


def url_fonte(f: M.SpecFonte) -> str | None:
    if f.url:
        return f.url
    if f.urn:
        return f"https://www.normattiva.it/uri-res/N2Ls?{f.urn}"
    if f.celex:
        return f"https://eur-lex.europa.eu/legal-content/IT/TXT/?uri=CELEX:{f.celex}"
    return None


@dataclass
class _Indice:
    firma: tuple
    righe: list[tuple[int, str, str | None, str]] = field(default_factory=list)  # id, fonte_id, rif, testo
    freq: list[dict[str, int]] = field(default_factory=list)
    lung: list[int] = field(default_factory=list)
    df: dict[str, int] = field(default_factory=dict)
    vettori: dict[int, list[float]] | None = None


_CACHE: dict[str, _Indice] = {}


async def _firma(db: AsyncSession, argomento_id: str) -> tuple:
    n, ultimo = (await db.execute(select(func.count(M.SpecPassaggio.id), func.max(M.SpecPassaggio.id)).where(
        M.SpecPassaggio.argomento_id == argomento_id))).one()  # fmt: skip
    modifica = await db.scalar(select(func.max(M.SpecFonte.updated_at)).where(M.SpecFonte.argomento_id == argomento_id))
    return (n, ultimo, str(modifica))


async def _indice(db: AsyncSession, argomento_id: str, fonti: dict[str, M.SpecFonte]) -> _Indice:
    firma = await _firma(db, argomento_id)
    indice = _CACHE.get(argomento_id)
    if indice is not None and indice.firma == firma:
        return indice
    indice = _Indice(firma)
    titoli: dict[str, list[str]] = {}
    for f in fonti.values():
        titoli[f.id] = radici(" ".join(x for x in (f.estremi, f.breve, f.titolo) if x))
    righe = await db.execute(select(M.SpecPassaggio.id, M.SpecPassaggio.fonte_id, M.SpecPassaggio.riferimento,
                                    M.SpecPassaggio.testo, M.SpecPassaggio.termini)
                             .where(M.SpecPassaggio.argomento_id == argomento_id))  # fmt: skip
    for pid, fonte_id, rif, testo, termini in righe.all():
        parole = (termini or "").split() + titoli.get(fonte_id, [])
        freq: dict[str, int] = {}
        for p in parole:
            freq[p] = freq.get(p, 0) + 1
        indice.righe.append((pid, fonte_id, rif, testo))
        indice.freq.append(freq)
        indice.lung.append(len(parole))
        for p in freq:
            indice.df[p] = indice.df.get(p, 0) + 1
    _CACHE[argomento_id] = indice
    return indice


def _bm25(indice: _Indice, domanda: str, ammessi: set[str]) -> list[Risultato]:
    termini = termini_domanda(domanda)
    if not termini or not indice.righe:
        return []
    n = len(indice.righe)
    media = sum(indice.lung) / n or 1
    risultati = []
    for (pid, fonte_id, _, _), freq, lung in zip(indice.righe, indice.freq, indice.lung):
        if fonte_id not in ammessi:
            continue
        punteggio = 0.0
        parole = []
        for t, peso in termini.items():
            tf = freq.get(t, 0)
            if not tf:
                continue
            df = indice.df.get(t, 0)
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            punteggio += peso * idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * lung / media))
            parole.append(t)
        if punteggio > 0:
            risultati.append(Risultato(str(pid), punteggio, parole))
    risultati.sort(key=lambda r: -r.punteggio)
    if risultati:
        minimo = risultati[0].punteggio * SOGLIA_RELATIVA
        risultati = [r for r in risultati if r.punteggio >= minimo]
    return risultati[:100]


async def _semantici(db: AsyncSession, indice: _Indice, argomento_id: str, domanda: str, embedding,
                     ammessi: set[str]) -> list[Risultato]:  # fmt: skip
    if embedding is None:
        return []
    if indice.vettori is None:
        righe = await db.execute(select(M.SpecPassaggio.id, M.SpecPassaggio.vettore).where(
            M.SpecPassaggio.argomento_id == argomento_id, M.SpecPassaggio.vettore.is_not(None)))  # fmt: skip
        indice.vettori = {pid: byte_in_vettore(v) for pid, v in righe.all() if v}
    if not indice.vettori:
        return []
    try:
        [q] = await embedding.vettori([domanda], domanda=True)
    except Exception as e:  # noqa: BLE001 - la ricerca resta per parole
        log.info("Ricerca semantica delle fonti non disponibile: %s", e)
        return []
    from common.ricerca import unitario

    fonti_di = {pid: fid for pid, fid, _, _ in indice.righe}
    vettori = {str(pid): v for pid, v in indice.vettori.items() if fonti_di.get(pid) in ammessi}
    return semantica(unitario(q), vettori, SOGLIA_SEMANTICA)


async def fonti_ammesse(db: AsyncSession, argomento_id: str, *, solo_vigenti: bool = True,
                        etichette: list[str] | None = None, regione: str | None = None,
                        oggi: date | None = None, tipi: list[str] | None = None,
                        cartella: bool = False, sotto: dict | None = None) -> dict[str, M.SpecFonte]:  # fmt: skip
    """Fonti che l'assistente può usare; `tipi`: tipi (es. legge, bando) o categorie (norma, documento).
    I documenti dell'ente nella cartella NORMATIVA (origine `cartella`) non sono fonti ufficiali: solo
    con `cartella=True` («Integra con il RAG») e allora solo loro. `sotto`: solo le fonti del sottoargomento."""
    regioni = [M.NESSUNA_REGIONE] + ([regione] if regione else [])
    q = select(M.SpecFonte).where(M.SpecFonte.argomento_id == argomento_id, M.SpecFonte.valido_al.is_(None),
                                  M.SpecFonte.confermata.is_(True), M.SpecFonte.regione.in_(regioni))  # fmt: skip
    q = q.where(M.SpecFonte.origine == M.CARTELLA) if cartella else q.where(M.SpecFonte.origine != M.CARTELLA)
    if solo_vigenti:
        q = q.where(M.SpecFonte.stato != M.ABROGATO)
    oggi = oggi or date.today()
    fonti = {f.id: f for f in (await db.scalars(q)).all() if not f.bando or f.bando_usabile(oggi)}
    if etichette:
        cercate = set(etichette)
        fonti = {i: f for i, f in fonti.items() if cercate & set(f.etichette or [])}
    if tipi:
        ammessi = set(tipi)
        fonti = {i: f for i, f in fonti.items() if f.tipo in ammessi or f.categoria in ammessi}
    if sotto:
        fonti = {i: f for i, f in fonti.items() if SA.appartiene(f, sotto)}
    return fonti


async def argomento(db: AsyncSession, ente_id: str, codice: str) -> M.SpecArgomento | None:
    return await db.scalar(select(M.SpecArgomento).where(M.SpecArgomento.ente_id == ente_id,
                                                          M.SpecArgomento.codice == codice,
                                                          M.SpecArgomento.attivo.is_(True)))  # fmt: skip


async def cerca(db: AsyncSession, ente_id: str, codice: str, domanda: str, *, quanti: int = 8,
                solo_vigenti: bool = True, etichette: list[str] | None = None, embedding=None,
                regione: str | None = None, oggi: date | None = None,
                tipi: list[str] | None = None, cartella: bool = False,
                sottoargomento: str | None = None) -> list[Trovato]:  # fmt: skip
    """Passaggi più pertinenti alla domanda nelle fonti dell'argomento (nazionali e UE, più quelle
    della `regione`), nell'ordine di pertinenza. Con il `sottoargomento` prima i passaggi delle sue fonti;
    se sono meno di quelli chiesti, in coda quelli del resto dell'argomento (la risposta non resta senza
    basi). Un codice sconosciuto vale come nessun sottoargomento."""
    a = await argomento(db, ente_id, codice)
    if a is None or not domanda.strip():
        return []
    fonti = await fonti_ammesse(db, a.id, solo_vigenti=solo_vigenti, etichette=etichette, regione=regione, oggi=oggi,
                                tipi=tipi, cartella=cartella)
    if not fonti:
        return []
    tutte = {f.id: f for f in (await db.scalars(select(M.SpecFonte).where(M.SpecFonte.argomento_id == a.id))).all()}
    indice = await _indice(db, a.id, tutte)
    sotto = SA.trova(a, sottoargomento)
    del_sotto = {i for i, f in fonti.items() if SA.appartiene(f, sotto)} if sotto else set(fonti)
    fusi: list[Risultato] = []
    for ammessi in (del_sotto, set(fonti) - del_sotto):
        if ammessi and len(fusi) < quanti:
            lessicali = _bm25(indice, domanda, ammessi)
            semantici = await _semantici(db, indice, a.id, domanda, embedding, ammessi)
            fusi += fondi(lessicali, semantici) if semantici else lessicali
    righe = {str(pid): (fid, rif, testo) for pid, fid, rif, testo in indice.righe}
    uscita: list[Trovato] = []
    per_fonte: dict[str, int] = {}
    for r in fusi:
        fid, rif, testo = righe[r.id]
        if per_fonte.get(fid, 0) >= MAX_PER_FONTE:
            continue
        per_fonte[fid] = per_fonte.get(fid, 0) + 1
        uscita.append(Trovato(int(r.id), fonti[fid], rif or "", testo, r.punteggio, r.semantica))
        if len(uscita) >= quanti:
            break
    return uscita


def svuota_cache() -> None:
    _CACHE.clear()
