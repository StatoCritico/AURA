"""Il vocabolario CPV in memoria: dalla tabella `cpv_codici` o, finché è vuota, dal seme incluso in AURA
(`dati/cpv_2008_it.tsv.gz`, elenco pubblico dell'Unione europea, vedi dati/README.md).

API e worker tengono una copia in memoria (9454 codici, pochi MB) con l'indice della ricerca: la copia
si ricontrolla sul database al più ogni RICONTROLLO secondi (numero di codici e data dell'ultima
modifica) e si ricarica solo se è cambiata.
"""

from __future__ import annotations

import gzip
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from common.cpv import codici as C

log = logging.getLogger("common.cpv")

SEME = Path(__file__).with_name("dati") / "cpv_2008_it.tsv.gz"
# accanto al seme: versione, data, sha256 e numero di codici (lo legge anche il controllo mensile sul
# repository di AURA, common/cpv/aggiornamento.py)
MANIFESTO = SEME.with_name("versione.json")


def leggi_manifesto(percorso: Path = MANIFESTO) -> dict[str, Any]:
    """Il file di versione del seme ({} se manca o non è leggibile)."""
    import json

    try:
        d = json.loads(percorso.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


VERSIONE_SEME = str(leggi_manifesto().get("versione") or "2008")[:30] + " (seme)"
RICONTROLLO = 300  # secondi


@dataclass
class Voce:
    codice: str  # 8 cifre
    controllo: str
    descrizione: str
    padre: str | None = None
    descrizioni: dict[str, str] | None = None
    valido: bool = True
    controllo_calcolato: bool = False
    foglia: bool = False  # nessun codice valido più preciso sotto (calcolato dal Vocabolario)

    @property
    def livello(self) -> int:
        return C.livello(self.codice)

    @property
    def natura(self) -> str:
        return C.natura_divisione(self.codice)

    @property
    def proponibile(self) -> bool:
        return C.proponibile(self.codice, self.controllo, foglia=self.foglia, valido=self.valido)

    @property
    def motivo_non_proponibile(self) -> str | None:
        return C.motivo_non_proponibile(self.codice, self.controllo, foglia=self.foglia, valido=self.valido)

    @property
    def completo(self) -> str:
        return f"{self.codice}-{self.controllo}"


@dataclass
class InfoCpv:
    codice: str  # "45331000-6"
    codice8: str
    descrizione: str
    livello: int
    livello_nome: str
    natura: str
    proponibile: bool
    valido: bool
    padre: str | None
    non_proponibile: str | None = None  # perché non si può scegliere
    percorso: list[tuple[str, str]] = field(default_factory=list)  # divisione → … → codice stesso
    descrizioni: dict[str, str] | None = None
    figli: int = 0

    def come_dict(self, con_lingue: bool = False) -> dict[str, Any]:
        d = {
            "codice": self.codice, "codice8": self.codice8, "descrizione": self.descrizione,
            "livello": self.livello, "livello_nome": self.livello_nome, "natura": self.natura,
            "proponibile": self.proponibile, "non_proponibile": self.non_proponibile, "valido": self.valido,
            "padre": self.padre,
            "percorso": [{"codice": c, "descrizione": d} for c, d in self.percorso], "figli": self.figli,
        }  # fmt: skip
        if con_lingue:
            d["descrizioni"] = self.descrizioni or {}
        return d


class Vocabolario:
    def __init__(self, voci: list[Voce], *, versione: str | None, fonte: str, firma: Any = None):
        self.voci: dict[str, Voce] = {v.codice: v for v in voci}
        self.versione = versione
        self.fonte = fonte  # "seme" | "database"
        self.firma = firma
        for v in self.voci.values():
            if v.padre is None or v.padre not in self.voci:
                v.padre = C.padre_calcolato(v.codice, self.voci)
        self.figli: dict[str | None, list[str]] = {}
        for c in sorted(self.voci):
            self.figli.setdefault(self.voci[c].padre, []).append(c)
        for c, v in self.voci.items():
            v.foglia = not any(self.voci[f].valido for f in self.figli.get(c, ()))
        self._indice = None

    def __len__(self) -> int:
        return len(self.voci)

    @property
    def validi(self) -> int:
        return sum(1 for v in self.voci.values() if v.valido)

    def voce(self, codice: str | None) -> Voce | None:
        s = C.separa(codice)
        return self.voci.get(s[0]) if s else None

    def antenati(self, codice8: str) -> list[Voce]:
        """Dal padre alla divisione."""
        uscita, visti = [], set()
        p = self.voci[codice8].padre if codice8 in self.voci else None
        while p and p in self.voci and p not in visti:
            visti.add(p)
            uscita.append(self.voci[p])
            p = self.voci[p].padre
        return uscita

    def percorso(self, codice8: str) -> list[tuple[str, str]]:
        voce = self.voci.get(codice8)
        if voce is None:
            return []
        catena = [*reversed(self.antenati(codice8)), voce]
        return [(v.completo, v.descrizione) for v in catena]

    def info(self, codice: str | None) -> InfoCpv | None:
        v = self.voce(codice)
        if v is None:
            return None
        return InfoCpv(
            codice=v.completo, codice8=v.codice, descrizione=v.descrizione, livello=v.livello,
            livello_nome=C.LIVELLI[v.livello], natura=v.natura, proponibile=v.proponibile, valido=v.valido,
            non_proponibile=v.motivo_non_proponibile,
            padre=self.voci[v.padre].completo if v.padre in self.voci else None,
            percorso=self.percorso(v.codice), descrizioni=v.descrizioni,
            figli=sum(1 for f in self.figli.get(v.codice, ()) if self.voci[f].valido),
        )  # fmt: skip

    def indice(self):
        """Indice della ricerca lessicale (common/cpv/ricerca.py), costruito alla prima richiesta."""
        if self._indice is None:
            from common.cpv.ricerca import Indice

            inizio = time.perf_counter()
            self._indice = Indice(self)
            log.info("Indice CPV costruito in %.2f s (%d codici)", time.perf_counter() - inizio, len(self.voci))
        return self._indice


# --------------------------------------------------------------------------- seme

def leggi_seme(percorso: Path | bytes = SEME) -> list[tuple[str, str, str]]:
    """[(codice8, controllo, descrizione italiana)] dal seme (TSV compresso: «codice-controllo», descrizione).
    `percorso` può essere anche il contenuto del file (scaricato dal repository)."""
    import io

    uscita = []
    sorgente = io.BytesIO(percorso) if isinstance(percorso, (bytes, bytearray)) else percorso
    with gzip.open(sorgente, "rt", encoding="utf-8") as f:
        next(f)  # intestazione
        for riga in f:
            codice, _, descrizione = riga.rstrip("\n").partition("\t")
            s = C.separa(codice)
            if s and s[1] is not None:
                uscita.append((s[0], s[1], descrizione.strip()))
    return uscita


def dal_seme() -> Vocabolario:
    voci = [Voce(c, k, d, descrizioni={"it": d}) for c, k, d in leggi_seme()]
    return Vocabolario(voci, versione=VERSIONE_SEME, fonte="seme")


# --------------------------------------------------------------------------- copia in memoria

_corrente: Vocabolario | None = None
_controllato: float | None = None  # ultimo controllo sul database (None: mai)


def corrente() -> Vocabolario:
    """La copia in memoria (il seme se il database non è ancora stato letto)."""
    global _corrente
    if _corrente is None:
        _corrente = dal_seme()
    return _corrente


def imposta(v: Vocabolario | None) -> None:
    """Sostituisce la copia in memoria (dopo un aggiornamento; None = da rileggere)."""
    global _corrente, _controllato
    _corrente = v
    _controllato = None if v is None else time.monotonic()


async def _firma(sessione) -> tuple[int, str] | None:
    from sqlalchemy import func, select

    from common.cpv.modelli import CodiceCpv

    n, ultima = (await sessione.execute(select(func.count(), func.max(CodiceCpv.modificato_il)))).one()
    return (int(n or 0), str(ultima)) if n else None


async def dal_database(sessione) -> Vocabolario | None:
    """Il vocabolario della tabella cpv_codici (None se è vuota)."""
    from sqlalchemy import select

    from common.cpv.modelli import AggiornamentoCpv, CodiceCpv

    firma = await _firma(sessione)
    if firma is None:
        return None
    righe = (await sessione.execute(select(
        CodiceCpv.codice, CodiceCpv.controllo, CodiceCpv.descrizione_it, CodiceCpv.padre, CodiceCpv.descrizioni,
        CodiceCpv.valido, CodiceCpv.controllo_calcolato))).all()  # fmt: skip
    voci = [Voce(r[0], r[1], r[2], padre=r[3], descrizioni=r[4] or None, valido=bool(r[5]),
                 controllo_calcolato=bool(r[6])) for r in righe]  # fmt: skip
    versione = await sessione.scalar(
        select(AggiornamentoCpv.versione).where(AggiornamentoCpv.stato == "fatto", AggiornamentoCpv.versione.is_not(None))
        .order_by(AggiornamentoCpv.concluso_il.desc(), AggiornamentoCpv.id.desc()).limit(1))  # fmt: skip
    return Vocabolario(voci, versione=versione, fonte="database", firma=firma)


async def vocabolario(sessione=None) -> Vocabolario:
    """La copia in memoria, ricontrollata sul database (se c'è la sessione) al più ogni RICONTROLLO
    secondi. Un errore del database lascia la copia di prima (o il seme)."""
    global _controllato
    attuale = corrente()
    if sessione is None or (_controllato is not None and time.monotonic() - _controllato < RICONTROLLO):
        return attuale
    try:
        firma = await _firma(sessione)
        _controllato = time.monotonic()
        if firma is None or firma == attuale.firma:
            return attuale
        nuovo = await dal_database(sessione)
        if nuovo is not None:
            imposta(nuovo)
            return nuovo
    except Exception:  # noqa: BLE001 - tabella mancante (migrazione non eseguita), database irraggiungibile
        log.warning("Vocabolario CPV non letto dal database: si usa la copia in memoria", exc_info=True)
        _controllato = time.monotonic()
    return attuale
