"""Curve quartorarie e orarie: lettura dei file, archivio compresso e riepilogo del mese (nessun database).

Archivio: `<cartella energia>/curve/<codice>/<grandezza>/<AAAA-MM>.csv.gz`, una riga per intervallo:
`2026-10-25T02:00+02:00;12,5` = inizio dell'intervallo in ora locale con lo scarto da UTC. Così il giorno del cambio
dell'ora ha davvero 23 o 25 ore e le due ore «02» di ottobre restano distinte.

CSV di e-distribuzione (formato visto sul portale, skill load-curve): intestazione `Giorno;00:00-00:15;…`, una riga per
giorno con 96 valori, decimali con la virgola. Il giorno di ottobre ha DUE righe con la stessa data: la prima in ora
legale (fino alle 03:00), la seconda in ora solare (dalle 02:00); quello di marzo ha a zero gli intervalli 02:00-03:00,
che non esistono. Il totale del mese è sempre la somma di tutte le celle del file.

Misure orarie (archivi storici dell'ufficio): un mese è tutto quartorario o tutto orario, mai misto; un valore orario non
si divide in quarti. Le due ore «02» di ottobre arrivano di solito già sommate: l'ora doppia resta una sola.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import os
import re
import uuid
from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from common.calcoli.energia import fascia

ROMA = ZoneInfo("Europe/Rome")
PASSO, ORARIO = 15, 60  # minuti

# chiave -> (etichetta, unità)
GRANDEZZE: dict[str, tuple[str, str]] = {
    "attiva_prelevata": ("Attiva prelevata", "kWh"),
    "attiva_immessa": ("Attiva immessa", "kWh"),
    "reattiva_prelevata": ("Reattiva prelevata", "kvarh"),
    "reattiva_induttiva_prelevata": ("Reattiva induttiva prelevata", "kvarh"),
    "reattiva_capacitiva_prelevata": ("Reattiva capacitiva prelevata", "kvarh"),
    "reattiva_immessa": ("Reattiva immessa", "kvarh"),
    "produzione": ("Produzione", "kWh"),
}
CODICE = re.compile(r"^[A-Z0-9][A-Z0-9_\-]{2,39}$")  # POD o codice dell'impianto: è il nome di una cartella
MESE = re.compile(r"^(20\d{2})-(0[1-9]|1[0-2])$")
_GIORNO = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")
_LIMITE_BYTE = 40 * 1024 * 1024

Serie = dict[datetime, Decimal]  # inizio dell'intervallo (UTC) -> valore


class CurvaNonValida(ValueError):
    """File o parametro rifiutato, con il messaggio per l'utente."""


@dataclass
class Letta:
    serie: Serie = field(default_factory=dict)  # quartoraria
    avvisi: list[str] = field(default_factory=list)
    oraria: Serie = field(default_factory=dict)

    def per_mese(self) -> dict[str, Serie]:
        return per_mese(self.serie)

    def per_passo(self) -> list[tuple[int, Serie]]:
        """Le serie presenti, prima quella oraria: dove ci sono entrambe la quartoraria la sostituisce."""
        return [(p, s) for p, s in ((ORARIO, self.oraria), (PASSO, self.serie)) if s]


def per_mese(serie: Serie) -> dict[str, Serie]:
    uscita: dict[str, Serie] = defaultdict(dict)
    for t, v in serie.items():
        uscita[mese_di(t)][t] = v
    return dict(sorted(uscita.items()))


# --------------------------------------------------------------------------- tempi

def mese_di(t: datetime) -> str:
    return f"{t.astimezone(ROMA):%Y-%m}"


def valida_mese(m: str) -> str:
    if not MESE.match(m or ""):
        raise CurvaNonValida("Mese non valido: AAAA-MM")
    return m


def sposta_mese(m: str, n: int) -> str:
    a, b = divmod(int(m[:4]) * 12 + int(m[5:]) - 1 + n, 12)
    return f"{a:04d}-{b + 1:02d}"


def mesi_tra(dal: str, al: str) -> list[str]:
    valida_mese(dal), valida_mese(al)
    n = (int(al[:4]) - int(dal[:4])) * 12 + int(al[5:]) - int(dal[5:])
    if n < 0:
        raise CurvaNonValida("Il mese finale viene prima di quello iniziale")
    if n > 240:
        raise CurvaNonValida("Periodo troppo lungo")
    return [sposta_mese(dal, i) for i in range(n + 1)]


def _mezzanotte(g: date) -> datetime:
    return datetime(g.year, g.month, g.day, tzinfo=ROMA).astimezone(UTC)


def istanti(dal: date, al: date) -> list[datetime]:
    """Tutti gli intervalli (UTC) dei giorni da `dal` ad `al` compresi: 92, 96 o 100 per giorno."""
    t, fine = _mezzanotte(dal), _mezzanotte(al + timedelta(days=1))
    uscita = []
    while t < fine:
        uscita.append(t)
        t += timedelta(minutes=PASSO)
    return uscita


def istanti_mese(m: str) -> list[datetime]:
    a, b = int(m[:4]), int(m[5:])
    return istanti(date(a, b, 1), date(a, b, monthrange(a, b)[1]))


def attesi_mese(m: str, passo: int = PASSO) -> int:
    """Intervalli di un mese completo. Orari: le due ore 02 di ottobre contano una, perché arrivano sommate."""
    a, b = int(m[:4]), int(m[5:])
    n = len(istanti_mese(m))
    return n if passo == PASSO else n // 4 - any(_doppia_ora(date(a, b, g)) for g in range(1, monthrange(a, b)[1] + 1))


def passo_di(serie: Serie) -> int:
    """Passo di un mese archiviato: orario se tutte le misure sono all'inizio di un'ora (almeno due)."""
    return ORARIO if len(serie) > 1 and all(t.minute == 0 for t in serie) else PASSO


def mesi_orari(serie: Serie) -> set[str]:
    return {m for m, s in per_mese(serie).items() if passo_di(s) == ORARIO}


def _istante(g: date, slot: int, solare: bool = False) -> datetime | None:
    """Istante UTC dello slot 0-95 in ora locale; None se quell'ora non esiste (marzo). `solare` = seconda ora 02."""
    locale = datetime(g.year, g.month, g.day, slot // 4, slot % 4 * PASSO, tzinfo=ROMA, fold=1 if solare else 0)
    t = locale.astimezone(UTC)
    return t if t.astimezone(ROMA).replace(tzinfo=None) == locale.replace(tzinfo=None) else None


def _doppia_ora(g: date) -> bool:
    return len(istanti(g, g)) == 100


# --------------------------------------------------------------------------- lettura

def _testo(byte: bytes) -> str:
    if len(byte) > _LIMITE_BYTE:
        raise CurvaNonValida("File troppo grande")
    for c in ("utf-8-sig", "cp1252"):
        try:
            return byte.decode(c)
        except UnicodeDecodeError:
            continue
    raise CurvaNonValida("Il file non è un testo leggibile")


def _numero(v: str, dove: str) -> Decimal | None:
    v = v.strip()
    if not v or v == "-":
        return None
    if "," in v:  # 1.234,5 (italiano)
        v = v.replace(".", "").replace(",", ".")
    try:
        d = Decimal(v)
    except InvalidOperation as e:
        raise CurvaNonValida(f"{dove}: valore non numerico") from e
    if not d.is_finite():
        raise CurvaNonValida(f"{dove}: valore non numerico")
    return d


def leggi_csv(byte: bytes, orarie: bool = False) -> Letta:
    """CSV di e-distribuzione (una riga per giorno, 96 colonne) o elenco «data e ora di inizio;valore». Con `orarie`
    anche le misure ogni ora: elenco, «data;ORA;kWh» e righe con il totale del giorno e 24 valori."""
    testo = _testo(byte)
    if re.match(r"\s*(<!doctype|<html|<\?xml)", testo, re.I):
        raise CurvaNonValida("Il file è una pagina web, non un CSV: lo scarico non è riuscito")
    righe = [r for r in csv.reader(io.StringIO(testo), delimiter=";") if any(c.strip() for c in r)]
    if any(re.search("codice misuratore|costante k", " ".join(r), re.I) for r in righe[:2]):
        raise CurvaNonValida("Il file contiene le letture mensili del contatore, non la curva di carico")
    giornaliere = [_giorno_a_24_ore(r) for r in righe] if orarie else []
    if orarie and _e_oraria(righe):
        letta = _leggi_ore(righe)
    elif any(giornaliere):  # anno con il formato cambiato a metà: parte ogni 15 minuti, parte ogni ora
        letta = _leggi_giorni([r for r, g in zip(righe, giornaliere, strict=True) if not g])
        for g, valori in filter(None, giornaliere):
            for h, v in enumerate(valori):
                if v is not None and (t := _istante(g, h * 4)) is not None:
                    letta.oraria[t] = letta.oraria.get(t, Decimal(0)) + v
    elif any(_GIORNO.match(r[0].strip()) and len(r) >= 97 for r in righe):
        letta = _leggi_giorni(righe)
    else:
        letta = _leggi_elenco(righe)
        if len(letta.serie) > 1:
            ordinati = sorted(letta.serie)
            minimo = min(b - a for a, b in zip(ordinati, ordinati[1:], strict=False))
            if minimo == timedelta(minutes=ORARIO) and orarie and passo_di(letta.serie) == ORARIO:
                letta.serie, letta.oraria = {}, letta.serie
            elif minimo > timedelta(minutes=PASSO):
                raise CurvaNonValida("Le misure non sono quartorarie: serve un valore ogni 15 minuti")
    if not letta.serie and not letta.oraria:
        raise CurvaNonValida("Nel file non ci sono misure quartorarie riconoscibili")
    if letta.oraria:
        letta.oraria = _scarta_dubbi(letta.oraria, letta.avvisi)
    return letta


def _data(v: Any) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    m = _GIORNO.match(str(v or "").strip()[:10])
    try:
        return date(int(m[3]), int(m[2]), int(m[1])) if m else None
    except ValueError:
        return None


def _giorno_a_24_ore(r: list[str]) -> tuple[date, list[Decimal | None]] | None:
    """Riga «giorno;…;ATTIVA;totale del giorno;24 valori orari». Si accetta solo se i valori fanno il totale."""
    g = _data(r[0]) if r else None
    i = next((i for i, v in enumerate(r[:6]) if v.strip().upper() == "ATTIVA"), None)
    if g is None or i is None:
        return None
    totale, *valori = [_numero(v, f"{g:%d/%m/%Y}") for v in r[i + 1:i + 26]]
    if len(valori) != 24 or totale is None or abs(sum((v or Decimal(0) for v in valori), Decimal(0)) - totale) > max(Decimal(1), totale / 1000):
        raise CurvaNonValida(f"{g:%d/%m/%Y}: i 24 valori non corrispondono al totale del giorno")
    return g, valori


def _e_oraria(righe: list[list[str]]) -> bool:
    return [c.strip().lower() for c in righe[0][:3]] == ["data", "ora", "kwh"]


def _leggi_ore(righe: list[list[str]]) -> Letta:
    """«data;ORA;kWh» con l'ora da 1 a 24 (l'ora 1 comincia a mezzanotte)."""
    letta = Letta()
    for n, r in enumerate(righe[1:], start=2):
        g = _data(r[0])
        if g is None or len(r) < 3 or not r[1].strip().isdigit() or not 1 <= int(r[1]) <= 24:
            raise CurvaNonValida(f"Riga {n}: attesi data, ora da 1 a 24 e valore")
        v, t = _numero(r[2], f"Riga {n}"), _istante(g, (int(r[1]) - 1) * 4)
        if v is not None and t is not None:
            letta.oraria[t] = v
    return letta


def leggi_matrice(righe: list[list[Any]]) -> dict[str, Letta]:
    """Foglio con un'ora per riga e un POD per colonna: prima colonna la data (e ora), seconda facoltativa l'ora da 1 a
    24; i POD stanno in una delle prime tre righe. Una cella vuota è una misura che manca, non uno zero."""
    testata = next((i for i, r in enumerate(righe[:3]) if sum(1 for v in r if pod_dal_nome(str(v or ""))) >= 1), None)
    if testata is None:
        raise CurvaNonValida("Nel foglio non c'è una riga con i POD in testa alle colonne")
    colonne = {j: p for j, v in enumerate(righe[testata]) if (p := pod_dal_nome(str(v or "")))}
    con_ora = any(str(r[1] or "").strip().lower() == "ora" for r in righe[: testata + 1] if len(r) > 1)
    uscita = {p: Letta() for p in colonne.values()}
    if len(uscita) < len(colonne):
        raise CurvaNonValida("Lo stesso POD compare in due colonne")
    for n, r in enumerate(righe[testata + 1:], start=testata + 2):
        if not r or r[0] is None:
            continue
        g = _data(r[0])
        ora = (int(r[1]) - 1 if isinstance(r[1], int | float) else None) if con_ora else r[0].hour if isinstance(r[0], datetime) else None
        if g is None or ora is None or not 0 <= ora < 24 or (not con_ora and r[0].minute):
            raise CurvaNonValida(f"Riga {n}: attesa la data con un'ora intera")
        t = _istante(g, ora * 4)
        if t is None:  # ora che non esiste a marzo
            continue
        for j, p in colonne.items():
            v = r[j] if j < len(r) else None
            if v is None or v == "":
                continue
            if isinstance(v, str) or isinstance(v, bool):
                raise CurvaNonValida(f"Riga {n}, {p}: valore non numerico")
            uscita[p].oraria[t] = Decimal(str(round(v, 3)))
    for l in uscita.values():
        l.oraria = _scarta_dubbi(l.oraria, l.avvisi)
    return uscita


def _scarta_dubbi(serie: Serie, avvisi: list[str]) -> Serie:
    """Errori tipici degli archivi orari ricavati da altri file, da non prendere per misure:
    - nel giorno del cambio dell'ora di ottobre tutte le ore dalle 03 a zero (seconda riga del distributore persa);
    - mesi con misure solo in poche ore fisse del giorno (24 valori orari letti come quarti d'ora: valori sbagliati);
    - valori lontanissimi dagli altri: restano, ma si segnalano."""
    giorni: dict[date, dict[int, datetime]] = defaultdict(dict)
    ore: dict[str, set[int]] = defaultdict(set)
    quante: dict[str, int] = defaultdict(int)
    for t in serie:
        l = t.astimezone(ROMA)
        giorni[l.date()][l.hour] = t
        ore[f"{l:%Y-%m}"].add(l.hour)
        quante[f"{l:%Y-%m}"] += 1
    via: set[datetime] = set()
    for g, hh in giorni.items():
        dopo = [t for h, t in hh.items() if h >= 3]
        if _doppia_ora(g) and len(dopo) > 12 and not any(serie[t] for t in dopo) and any(serie[t] for h, t in hh.items() if h < 3):
            via.update(dopo)
            avvisi.append(f"{g:%d/%m/%Y} (cambio dell'ora): dalle 03 tutti zeri, considerati mancanti")
    parziali = [m for m, hh in ore.items() if len(hh) <= 8 and quante[m] > 3 * len(hh)]
    if parziali:
        via.update(t for t in serie if mese_di(t) in parziali)
        avvisi.append(f"{', '.join(sorted(parziali))}: misure solo in poche ore fisse del giorno, mesi non usati")
    buona = {t: v for t, v in serie.items() if t not in via}
    if len(buona) > 100:
        ordinati = sorted(buona.values())
        alto = ordinati[len(ordinati) * 99 // 100]
        strani = [t for t, v in buona.items() if alto and v > alto * Decimal("2.5")]
        if strani:
            primo = max(strani, key=lambda t: buona[t])
            avvisi.append(f"{len(strani)} valori molto più alti degli altri, il massimo {_fmt(buona[primo])} il "
                          f"{primo.astimezone(ROMA):%d/%m/%Y %H:%M}: da controllare")  # fmt: skip
    return buona


def _leggi_giorni(righe: list[list[str]]) -> Letta:
    letta = Letta()
    giorni: dict[date, list[list[Decimal | None]]] = {}
    for n, r in enumerate(righe, start=1):
        m = _GIORNO.match(r[0].strip())
        if not m:
            if n > 1 and any(re.fullmatch(r"-?[\d.,]+", v.strip()) for v in r[1:7]):  # non un'intestazione ripetuta a metà file
                letta.avvisi.append(f"riga {n} senza data: saltata")
            continue
        try:
            g = date(int(m[3]), int(m[2]), int(m[1]))
        except ValueError as e:
            raise CurvaNonValida(f"Riga {n}: data non valida") from e
        giorni.setdefault(g, []).append([_numero(v, f"Riga {n}, colonna {c}") for c, v in enumerate(r[1:97], start=2)])
    for g, copie in giorni.items():
        doppia = _doppia_ora(g)
        if len(copie) > (2 if doppia else 1):
            raise CurvaNonValida(f"Il giorno {g:%d/%m/%Y} compare {len(copie)} volte nel file")
        if doppia and len(copie) == 1:
            letta.avvisi.append(f"{g:%d/%m/%Y}: una sola riga nel giorno del cambio dell'ora, la seconda ora 02 manca")
        for i, valori in enumerate(copie):
            seconda = doppia and i == 1
            for slot, v in enumerate(valori):
                if v is None:
                    continue
                if doppia and len(copie) == 2 and not 8 <= slot < 12:
                    # 00-02 sta nella prima riga, dalle 03 in poi nella seconda: gli zeri dell'altra sono riempitivi
                    if (slot < 8) == seconda:
                        if not v:
                            continue
                        letta.avvisi.append(f"{g:%d/%m/%Y}: valore inatteso nella riga {i + 1} del cambio dell'ora, sommato")
                t = _istante(g, slot, solare=seconda)
                if t is None:  # ora che non esiste nel giorno di marzo
                    if not v:
                        continue
                    t = _istante(g, 12)
                    letta.avvisi.append(f"{g:%d/%m/%Y}: valore in un'ora che non esiste (cambio dell'ora), sommato alle 03:00")
                letta.serie[t] = letta.serie.get(t, Decimal(0)) + v
    letta.avvisi = list(dict.fromkeys(letta.avvisi))
    return letta


_FORMATI = ("%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S")


def _leggi_elenco(righe: list[list[str]]) -> Letta:
    """Una riga per intervallo: `data e ora di INIZIO;valore` (es. la produzione dal portale dell'inverter o le curve
    scaricate da AURA). Senza scarto da UTC, un'ora ripetuta nel giorno di ottobre è la seconda (solare)."""
    letta = Letta()
    for n, r in enumerate(righe, start=1):
        if len(r) < 2:
            continue
        testo = r[0].strip().replace("T", " ")
        t = None
        try:
            t = datetime.fromisoformat(r[0].strip())
        except ValueError:
            for f in _FORMATI:
                try:
                    t = datetime.strptime(testo, f)
                    break
                except ValueError:
                    continue
        if t is None:
            if n > 1:
                raise CurvaNonValida(f"Riga {n}: attesa «data e ora di inizio;valore»")
            continue
        v = _numero(r[1], f"Riga {n}")
        if v is None:
            continue
        if t.minute % PASSO or t.second:
            raise CurvaNonValida(f"Riga {n}: le misure devono essere ogni {PASSO} minuti")
        if t.tzinfo is None:
            slot = t.hour * 4 + t.minute // PASSO
            u = _istante(t.date(), slot)
            if u is None:
                if v:
                    raise CurvaNonValida(f"Riga {n}: ora che non esiste (cambio dell'ora)")
                continue
            if u in letta.serie and _doppia_ora(t.date()):
                u = _istante(t.date(), slot, solare=True)
        else:
            u = t.astimezone(UTC)
        if u in letta.serie:
            raise CurvaNonValida(f"Riga {n}: intervallo ripetuto")
        letta.serie[u] = v
    return letta


# --------------------------------------------------------------------------- archivio

def valida_codice(codice: str) -> str:
    c = re.sub(r"\s", "", codice or "").upper()
    if not CODICE.match(c):
        raise CurvaNonValida("Codice del punto non valido (POD o codice dell'impianto)")
    return c


def valida_grandezza(g: str) -> str:
    if g not in GRANDEZZE:
        raise CurvaNonValida("Grandezza non valida")
    return g


def percorso_relativo(codice: str, grandezza: str, mese: str) -> str:
    return f"curve/{valida_codice(codice)}/{valida_grandezza(grandezza)}/{valida_mese(mese)}.csv.gz"


def _fmt(v: Decimal) -> str:
    return f"{v.normalize():f}".replace(".", ",") if v else "0"


def codifica(serie: Serie) -> bytes:
    righe = ["inizio;valore"]
    righe += [f"{t.astimezone(ROMA).isoformat(timespec='minutes')};{_fmt(v)}" for t, v in sorted(serie.items())]
    return ("\n".join(righe) + "\n").encode()


def leggi_mese(radice: Path, codice: str, grandezza: str, mese: str) -> Serie:
    p = radice / percorso_relativo(codice, grandezza, mese)
    if not p.is_file():
        return {}
    try:
        return _leggi_elenco(list(csv.reader(io.StringIO(gzip.decompress(p.read_bytes()).decode()), delimiter=";"))).serie
    except (OSError, EOFError, ValueError) as e:
        raise CurvaNonValida(f"Il file della curva {codice} {mese} non si legge: va scaricato di nuovo") from e


def scrivi_mese(radice: Path, codice: str, grandezza: str, mese: str, nuova: Serie, unisci: bool = True) -> tuple[Serie, str, bool]:
    """Unisce le misure nuove a quelle archiviate (le nuove sostituiscono: il distributore può rettificare un mese) e
    scrive il file; senza `unisci` il mese si riscrive da capo (cambia il passo). Dà la serie completa, l'impronta del
    contenuto e se è cambiato qualcosa."""
    vecchia = leggi_mese(radice, codice, grandezza, mese)
    serie = {**vecchia, **nuova} if unisci else dict(nuova)
    dati = codifica(serie)
    impronta = hashlib.sha256(dati).hexdigest()
    p = radice / percorso_relativo(codice, grandezza, mese)
    if serie == vecchia and p.is_file():
        return serie, impronta, False
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{uuid.uuid4().hex}.part")
    try:
        tmp.write_bytes(gzip.compress(dati, mtime=0))
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)
    return serie, impronta, True


@dataclass
class Riepilogo:
    attesi: int
    presenti: int
    totale: Decimal
    massimo: Decimal | None
    massimo_il: datetime | None  # ora locale, senza fuso
    fasce: dict[str, Decimal]


def riepiloga(serie: Serie, mese: str, passo: int = PASSO) -> Riepilogo:
    fasce = {"F1": Decimal(0), "F2": Decimal(0), "F3": Decimal(0)}
    massimo = quando = None
    for t in sorted(serie):
        v, locale = serie[t], t.astimezone(ROMA).replace(tzinfo=None)
        fasce[fascia(locale)] += v
        if passo == ORARIO and locale.hour == 2 and _doppia_ora(locale.date()):
            continue  # due ore sommate: non è una potenza
        if massimo is None or v > massimo:
            massimo, quando = v, locale
    return Riepilogo(attesi_mese(mese, passo), len(serie), sum(fasce.values(), Decimal(0)), massimo, quando, fasce)


# --------------------------------------------------------------------------- viste ed esportazioni

def leggi_periodo(radice: Path, codice: str, grandezza: str, dal: date, al: date) -> Serie:
    inizio, fine = _mezzanotte(dal), _mezzanotte(al + timedelta(days=1))
    uscita: Serie = {}
    for m in mesi_tra(f"{dal:%Y-%m}", f"{al:%Y-%m}"):
        uscita.update({t: v for t, v in leggi_mese(radice, codice, grandezza, m).items() if inizio <= t < fine})
    return uscita


def _attesi(serie: Serie, dal: date, al: date) -> list[datetime]:
    """Istanti in cui si aspetta una misura: ogni quarto d'ora o, nei mesi orari, ogni ora (una sola 02 a ottobre)."""
    orari = mesi_orari(serie)
    uscita = []
    for t in istanti(dal, al):
        l = t.astimezone(ROMA)
        if f"{l:%Y-%m}" in orari and (t.minute or (l.fold and t not in serie)):
            continue
        uscita.append(t)
    return uscita


def attesi_periodo(serie: Serie, dal: date, al: date) -> int:
    return len(_attesi(serie, dal, al))


def raggruppa(serie: Serie, dal: date, al: date, passo: str) -> list[tuple[str, float | None]]:
    """Punti del grafico: `quarto`, `ora` o `giorno`; None dove manca anche un solo intervallo (il buco si vede)."""
    gruppi: dict[str, list[Decimal | None]] = {}
    for t in _attesi(serie, dal, al):
        locale = t.astimezone(ROMA)
        if passo == "quarto":
            k = locale.isoformat(timespec="minutes")
        elif passo == "ora":
            k = locale.replace(minute=0).isoformat(timespec="minutes")
        elif passo == "giorno":
            k = f"{locale:%Y-%m-%d}"
        else:
            raise CurvaNonValida("Passo non valido: quarto, ora o giorno")
        gruppi.setdefault(k, []).append(serie.get(t))
    return [(k, None if any(v is None for v in vv) else float(sum(vv, Decimal(0)))) for k, vv in gruppi.items()]


def righe_giornaliere(serie: Serie) -> list[list]:
    """Una riga per giorno con 96 colonne (ora locale), come il CSV di e-distribuzione: le due ore 02 di ottobre
    sommate, celle vuote dove la misura manca."""
    giorni: dict[date, list[Decimal | None]] = {}
    for t, v in sorted(serie.items()):
        locale = t.astimezone(ROMA)
        riga = giorni.setdefault(locale.date(), [None] * 96)
        slot = locale.hour * 4 + locale.minute // PASSO
        riga[slot] = (riga[slot] or Decimal(0)) + v
    return [[g, *riga] for g, riga in giorni.items()]


def intestazione_giornaliera() -> list[str]:
    def ora(i: int) -> str:
        return f"{i * PASSO // 60 % 24:02d}:{i * PASSO % 60:02d}"

    return ["Giorno", *[f"{ora(i)}-{ora(i + 1)}" for i in range(96)]]


def esporta_csv(serie: Serie, formato: str) -> bytes:
    if formato == "giornaliero":
        if mesi_orari(serie):
            raise CurvaNonValida("Nel periodo ci sono misure orarie: il formato a 96 colonne non va bene, scegli l'altro CSV o Excel")
        righe = [";".join(intestazione_giornaliera())]
        righe += [";".join([f"{r[0]:%d/%m/%Y}", *["" if v is None else _fmt(v) for v in r[1:]]]) for r in righe_giornaliere(serie)]
        return ("\ufeff" + "\n".join(righe) + "\n").encode()
    return codifica(serie)


def esporta_xlsx(serie: Serie, titolo: str, unita: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    libro = Workbook()
    f = libro.active
    f.title = "Orario" if passo_di(serie) == ORARIO else "Quartorario"
    f.append(["Giorno", "Inizio", "Ora", unita])
    mesi: dict[str, list] = {}
    for t, v in sorted(serie.items()):
        locale = t.astimezone(ROMA)
        f.append([locale.date(), locale.time().replace(tzinfo=None), "legale" if locale.dst() else "solare", float(v)])
        mesi.setdefault(f"{locale:%Y-%m}", []).append((locale.replace(tzinfo=None), v))
    r = libro.create_sheet("Riepilogo")
    r.append([titolo])
    r.append(["Mese", "Intervalli attesi", "Intervalli presenti", f"Totale ({unita})", "F1", "F2", "F3"])
    orari = mesi_orari(serie)
    for m, valori in mesi.items():
        fasce = {"F1": Decimal(0), "F2": Decimal(0), "F3": Decimal(0)}
        for momento, v in valori:
            fasce[fascia(momento)] += v
        r.append([m, attesi_mese(m, ORARIO if m in orari else PASSO), len(valori), *[float(x) for x in (sum(fasce.values(), Decimal(0)), *fasce.values())]])
    for foglio, riga in ((f, 1), (r, 2)):
        for c in foglio[riga]:
            c.font = Font(bold=True)
        for col in "ABCDEFG":
            foglio.column_dimensions[col].width = 18
    f.freeze_panes = "A2"
    uscita = io.BytesIO()
    libro.save(uscita)
    return uscita.getvalue()


def pod_dal_nome(nome: str) -> str | None:
    """POD scritto nel nome del file (es. `curva_<POD>_2026-05.csv`); None se non c'è."""
    m = re.search(r"IT\d{3}E\d{8}", (nome or "").upper())
    return m.group(0) if m else None
