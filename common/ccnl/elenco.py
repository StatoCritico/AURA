"""L'elenco dei CCNL in memoria: dalle tabelle `ccnl_contratti` e `ccnl_ateco` o, finché sono vuote, dal
seme minimo incluso in AURA (`dati/seme.yaml`, pochi CCNL di settore con la fonte CNEL citata).

API e worker tengono una copia in memoria (circa 1.700 CCNL e 5.000 collegamenti ATECO, poche centinaia
di KB): si ricontrolla sul database al più ogni RICONTROLLO secondi (numero di righe e data dell'ultima
modifica) e si ricarica solo se è cambiata.
"""

from __future__ import annotations

import logging
import math
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from common.ccnl import settori as S
from common.ccnl import testo as T

log = logging.getLogger("common.ccnl")

SEME = Path(__file__).with_name("dati") / "seme.yaml"
RICONTROLLO = 300  # secondi


@dataclass
class Voce:
    codice: str
    titolo: str
    macrosettore: str = ""
    sottosezione: str | None = None
    tipo: str | None = None
    stato: str = "vigente"
    di_settore: bool = False
    dirigenti: bool = False
    firmatari_datoriali: str | None = None
    firmatari_sindacali: str | None = None
    firmatari_altri: str | None = None
    confederazioni: dict[str, bool] = field(default_factory=dict)
    principale: bool = False
    inizio: date | None = None
    scadenza: date | None = None
    datori: int | None = None
    dipendenti: int | None = None
    anno_dati: int | None = None
    divisioni: list[str] = field(default_factory=list)
    valido: bool = True

    @property
    def settore(self) -> str:
        return S.MACROSETTORI.get(self.macrosettore, self.macrosettore)

    @property
    def scaduto(self) -> bool:
        """Scadenza contrattuale passata: il CCNL resta applicabile (ultrattivo) fino al rinnovo."""
        return bool(self.scadenza and self.scadenza < date.today())

    @property
    def proponibile(self) -> bool:
        """Si può proporre per un appalto: nell'archivio, vigente, per i lavoratori dipendenti non dirigenti."""
        return self.valido and self.stato == "vigente" and not self.dirigenti and (self.tipo or "dipendenti") == "dipendenti"

    @property
    def stato_descrizione(self) -> str:
        if not self.valido:
            return "non più nell'archivio del CNEL"
        if self.stato != "vigente":
            return self.stato
        return "vigente, scaduto e in attesa di rinnovo (ultrattivo)" if self.scaduto else "vigente"

    def come_dict(self, elenco: "Elenco | None" = None, completo: bool = False) -> dict[str, Any]:
        d: dict[str, Any] = {
            "codice": self.codice, "titolo": self.titolo, "macrosettore": self.macrosettore, "settore": self.settore,
            "stato": self.stato, "stato_descrizione": self.stato_descrizione, "valido": self.valido,
            "di_settore": self.di_settore, "principale": self.principale, "proponibile": self.proponibile,
            "scadenza": self.scadenza.isoformat() if self.scadenza else None, "scaduto": self.scaduto,
            "dipendenti": self.dipendenti, "anno_dati": self.anno_dati,
            "divisioni": [{"codice": c, "descrizione": S.descrizione_divisione(c)} for c in self.divisioni],
        }  # fmt: skip
        if completo:
            d.update({
                "sottosezione": self.sottosezione, "tipo": self.tipo, "dirigenti": self.dirigenti,
                "firmatari_datoriali": self.firmatari_datoriali, "firmatari_sindacali": self.firmatari_sindacali,
                "firmatari_altri": self.firmatari_altri, "datori": self.datori,
                "inizio": self.inizio.isoformat() if self.inizio else None,
                "confederazioni": [S.CONFEDERAZIONI.get(k.replace("_", " "), k) for k, v in sorted(self.confederazioni.items()) if v],
                "attivita": [{"codice": a, "descrizione": x} for a, x in (elenco.attivita_di(self.codice) if elenco else [])],
            })  # fmt: skip
        return d


# InfoCcnl: la voce dell'elenco (come_dict per il JSON)
InfoCcnl = Voce


class Elenco:
    def __init__(self, voci: list[Voce], attivita: list[tuple[str, str, int, str | None]] | None = None, *,
                 versione: str | None, fonte: str, firma: Any = None):  # fmt: skip
        self.voci: dict[str, Voce] = {v.codice: v for v in voci}
        self.versione = versione
        self.fonte = fonte  # "seme" | "database"
        self.firma = firma
        # attività ATECO: (ccnl, ateco, livello, descrizione)
        self.descrizioni_ateco: dict[str, str] = {}
        self.ccnl_di_ateco: dict[str, set[str]] = defaultdict(set)  # sottocategoria o divisione -> CCNL
        self._attivita_di: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for ccnl, ateco, livello, descrizione in attivita or []:
            if ccnl not in self.voci:
                continue
            self.ccnl_di_ateco[ateco].add(ccnl)
            if livello >= 6:
                self._attivita_di[ccnl].append((ateco, descrizione or ""))
                if descrizione:
                    self.descrizioni_ateco[ateco] = descrizione
        for v in self.voci.values():
            for d in v.divisioni:
                self.ccnl_di_ateco[d].add(v.codice)
        # specificità: un CCNL che copre molte divisioni (terziario, studi professionali) è meno indicativo
        self.specificita: dict[str, float] = {
            c: 1.0 / (1.0 + 0.35 * math.log(max(1, len(v.divisioni)))) for c, v in self.voci.items()
        }
        self._massimo_dipendenti = max([v.dipendenti or 0 for v in self.voci.values()] + [1])
        self._indice: IndiceAteco | None = None

    def __len__(self) -> int:
        return len(self.voci)

    @property
    def validi(self) -> int:
        return sum(1 for v in self.voci.values() if v.valido)

    def voce(self, codice: str | None) -> Voce | None:
        c = S.normalizza_codice(codice)
        return self.voci.get(c) if c else None

    def attivita_di(self, codice: str) -> list[tuple[str, str]]:
        return sorted(self._attivita_di.get(codice, []))

    def peso_diffusione(self, codice: str) -> float:
        """0.6..1: quanti dipendenti lo applicano (scala logaritmica), a parità di settore."""
        v = self.voci[codice]
        if not v.dipendenti:
            return 0.6
        return 0.6 + 0.4 * math.log10(1 + v.dipendenti) / math.log10(1 + self._massimo_dipendenti)

    def indice(self) -> "IndiceAteco":
        if self._indice is None:
            self._indice = IndiceAteco(self)
        return self._indice


class IndiceAteco:
    """Ricerca lessicale (BM25) nelle descrizioni delle sottocategorie ATECO collegate ai CCNL e nei titoli
    dei CCNL: dal testo dell'affidamento alle attività, dalle attività ai CCNL."""

    K1, B = 1.2, 0.6

    def __init__(self, elenco: Elenco):
        self.documenti: dict[str, Counter] = {}
        for ateco, descrizione in elenco.descrizioni_ateco.items():
            rad = T.radici(f"{descrizione} {S.descrizione_divisione(ateco[:2])}")
            self.documenti[f"a:{ateco}"] = Counter(rad + T.bigrammi(rad))
        for c, v in elenco.voci.items():
            rad = T.radici(v.titolo)
            self.documenti[f"c:{c}"] = Counter(rad + T.bigrammi(rad))
        self.df: Counter = Counter()
        for doc in self.documenti.values():
            self.df.update(doc.keys())
        self.n = max(1, len(self.documenti))
        self.lunghezza_media = sum(sum(d.values()) for d in self.documenti.values()) / self.n

    def idf(self, termine: str) -> float:
        df = self.df.get(termine, 0)
        return math.log(1 + (self.n - df + 0.5) / (df + 0.5))

    def cerca(self, termini: dict[str, float], prefisso: str = "", limite: int = 30) -> list[tuple[str, float, set[str]]]:
        """[(chiave senza prefisso, punteggio, termini trovati)] per i documenti che iniziano con [prefisso]."""
        uscita = []
        for chiave, doc in self.documenti.items():
            if not chiave.startswith(prefisso):
                continue
            lunghezza = sum(doc.values())
            punteggio, trovati = 0.0, set()
            for t, peso in termini.items():
                f = doc.get(t)
                if not f:
                    continue
                trovati.add(t)
                punteggio += peso * self.idf(t) * f * (self.K1 + 1) / (
                    f + self.K1 * (1 - self.B + self.B * lunghezza / self.lunghezza_media))
            if punteggio > 0:
                uscita.append((chiave[len(prefisso):], punteggio, trovati))
        uscita.sort(key=lambda x: -x[1])
        return uscita[:limite]


# --------------------------------------------------------------------------- seme

def dal_seme(percorso: Path = SEME) -> Elenco:
    dati = yaml.safe_load(percorso.read_text(encoding="utf-8")) or {}
    voci = []
    for x in dati.get("contratti") or []:
        codice = str(x["codice"]).upper()
        voci.append(Voce(
            codice=codice, titolo=str(x["titolo"]), macrosettore=codice[0], stato="vigente", di_settore=True,
            principale=bool(x.get("principale")), dipendenti=x.get("dipendenti"),
            divisioni=[str(d).zfill(2) for d in x.get("divisioni") or []],
            confederazioni={S.SINDACALI_MAGGIORI: bool(x.get("principale"))},
        ))  # fmt: skip
    return Elenco(voci, versione=str(dati.get("versione") or "seme"), fonte="seme")


# --------------------------------------------------------------------------- copia in memoria

_corrente: Elenco | None = None
_controllato: float | None = None


def corrente() -> Elenco:
    global _corrente
    if _corrente is None:
        _corrente = dal_seme()
    return _corrente


def imposta(e: Elenco | None) -> None:
    """Sostituisce la copia in memoria (dopo un aggiornamento; None = da rileggere)."""
    global _corrente, _controllato
    _corrente = e
    _controllato = None if e is None else time.monotonic()


def _voce_da_riga(r) -> Voce:
    return Voce(
        codice=r.codice, titolo=r.titolo, macrosettore=r.macrosettore, sottosezione=r.sottosezione, tipo=r.tipo,
        stato=r.stato or "vigente", di_settore=bool(r.di_settore), dirigenti=bool(r.dirigenti),
        firmatari_datoriali=r.firmatari_datoriali, firmatari_sindacali=r.firmatari_sindacali,
        firmatari_altri=r.firmatari_altri, confederazioni=dict(r.confederazioni or {}), principale=bool(r.principale),
        inizio=r.inizio, scadenza=r.scadenza, datori=r.datori, dipendenti=r.dipendenti, anno_dati=r.anno_dati,
        divisioni=[d for d in (r.divisioni_ateco or "").split(",") if d], valido=bool(r.valido),
    )  # fmt: skip


async def _firma(sessione) -> tuple[int, str, int] | None:
    from sqlalchemy import func, select

    from common.ccnl.modelli import CcnlAteco, ContrattoCollettivo

    n, ultima = (await sessione.execute(select(func.count(), func.max(ContrattoCollettivo.modificato_il)))).one()
    if not n:
        return None
    collegamenti = await sessione.scalar(select(func.count()).select_from(CcnlAteco))
    return int(n), str(ultima), int(collegamenti or 0)


async def dal_database(sessione) -> Elenco | None:
    from sqlalchemy import select

    from common.ccnl.modelli import AggiornamentoCcnl, CcnlAteco, ContrattoCollettivo

    firma = await _firma(sessione)
    if firma is None:
        return None
    voci = [_voce_da_riga(r) for r in (await sessione.scalars(select(ContrattoCollettivo))).all()]
    attivita = [(r.ccnl, r.ateco, int(r.livello), r.descrizione) for r in (await sessione.scalars(select(CcnlAteco))).all()]
    versione = await sessione.scalar(
        select(AggiornamentoCcnl.versione).where(AggiornamentoCcnl.stato == "fatto", AggiornamentoCcnl.versione.is_not(None))
        .order_by(AggiornamentoCcnl.concluso_il.desc(), AggiornamentoCcnl.id.desc()).limit(1))  # fmt: skip
    return Elenco(voci, attivita, versione=versione, fonte="database", firma=firma)


async def elenco(sessione=None) -> Elenco:
    """La copia in memoria, ricontrollata sul database (se c'è la sessione) al più ogni RICONTROLLO secondi.
    Un errore del database lascia la copia di prima (o il seme)."""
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
        log.warning("Elenco dei CCNL non letto dal database: si usa la copia in memoria", exc_info=True)
        _controllato = time.monotonic()
    return attuale
