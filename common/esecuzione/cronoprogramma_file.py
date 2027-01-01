"""Cronoprogramma da e verso un foglio (Excel, LibreOffice, CSV) e il formato XML di Microsoft Project (MSPDI). 31/12/2026.

MSPDI è lo schema pubblicato da Microsoft (spazio dei nomi http://schemas.microsoft.com/project): gli elementi di un'attività hanno un ordine fisso, i ritardi
sono in decimi di minuto, gli importi in centesimi. AURA conta in giorni naturali: esporta con un calendario di sette giorni lavorativi su sette e, leggendo un
file con un altro calendario, tiene le date e ricava la durata da inizio e fine. L'importazione non scrive niente: restituisce attività, avvisi ed errori."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from lxml import etree

from common.contabilita.numeri import ZERO, cent, d, somma
from common.esecuzione import cronoprogramma as C
from common.esecuzione.cronoprogramma import FI, II, Attivita, CronoprogrammaNonValido, Legame

MASSIMO_BYTE = 20 * 1024 * 1024
SPAZIO = "http://schemas.microsoft.com/project"


@dataclass
class Letto:
    attivita: list[Attivita] = field(default_factory=list)
    inizio: date | None = None
    nome: str = ""
    avvisi: list[str] = field(default_factory=list)
    errori: list[str] = field(default_factory=list)  # con un errore non si può salvare


class _Conta:
    """Avvisi uguali per molte righe: uno solo, con i primi esempi."""

    def __init__(self) -> None:
        self.voci: dict[str, list[str]] = {}

    def di(self, messaggio: str, chi: str) -> None:
        self.voci.setdefault(messaggio, []).append(chi)

    def righe(self) -> list[str]:
        return [f"{m}: {', '.join(v[:5])}" + (f" e altre {len(v) - 5}" if len(v) > 5 else "") for m, v in self.voci.items()]


# --------------------------------------------------------------------------- foglio

COLONNE = ("Codice", "Attività", "Livello", "Inizio", "Durata (giorni)", "Fine", "Importo", "Avanzamento %", "Predecessori", "Cardine", "Data fissa")
_NOMI = {
    "codice": ("codice", "cod", "wbs", "id", "n", "numero"),
    "nome": ("attivita", "nome", "nome attivita", "descrizione", "lavorazione"),
    "livello": ("livello", "liv", "livello struttura"),
    "inizio": ("inizio", "data inizio", "dal"),
    "durata": ("durata", "durata giorni", "giorni", "gg"),
    "fine": ("fine", "data fine", "al"),
    "importo": ("importo", "importo euro", "costo", "importo eur"),
    "avanzamento": ("avanzamento", "avanzamento %", "completamento", "% completamento", "%"),
    "predecessori": ("predecessori", "predecessore", "legami"),
    "cardine": ("cardine", "milestone", "attivita cardine"),
    "fissa": ("data fissa", "fissa"),
}  # fmt: skip
ESEMPIO = [["1", "Allestimento del cantiere", 1, None, None, None, None, 0, "", "no", "no"],
           ["2", "Recinzione e baraccamenti", 2, None, 10, None, None, 0, "", "no", "no"],
           ["3", "Opere murarie", 2, None, 45, None, None, 0, "2", "no", "no"],
           ["4", "Impianti elettrici", 2, None, 30, None, None, 0, "3II+15", "no", "no"],
           ["5", "Ultimazione", 1, None, 0, None, None, 0, "3; 4", "sì", "no"]]  # fmt: skip


def _titolo(t: Any) -> str:
    t = str(t or "").strip().lower().translate(str.maketrans("àèéìòù", "aeeiou"))
    return re.sub(r"\s+", " ", re.sub(r"[()€.]", " ", t)).strip()


def righe_foglio(elenco: Iterable[Attivita]) -> list[list[Any]]:
    att = C.ordina(elenco)
    codici = {a.id: a.codice for a in att}
    return [[a.codice, a.nome, a.livello + 1, a.inizio, 0 if a.cardine else a.durata, a.fine, float(a.importo) if a.importo is not None else None, float(a.avanzamento),
             C.scrivi_legami(a.predecessori, codici), "sì" if a.cardine else "no", "sì" if a.fissa else "no"] for a in att]  # fmt: skip


def _si(v: Any) -> bool:
    return v is True or str(v or "").strip().lower() in ("si", "sì", "s", "x", "1", "vero", "true", "yes")


def leggi_data(v: Any) -> date | None:
    """Data del foglio o testo gg/mm/aaaa o aaaa-mm-gg; ValueError se non è una data."""
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    t = str(v).strip()
    if m := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(?:\s.*)?", t):
        return date(int(m[3]), int(m[2]), int(m[1]))
    return date.fromisoformat(t[:10])


def _anno_giusto(g: date | None) -> date | None:
    if g is not None and not C.ANNO_MIN <= g.year <= C.ANNO_MAX:
        raise ValueError(f"l'anno {g.year} non è possibile")
    return g


def _possibile(v: Any) -> Decimal | None:
    """Il numero di una cella; ValueError se non è un numero o è fuori misura (non si arrotonda un 1e999)."""
    n = d(v)
    if n is not None and abs(n) >= 10**14:
        raise ValueError(f"«{str(v)[:30]}» è un numero troppo grande")
    return n


def _intero(v: Any) -> int | None:
    n = _possibile(v)
    if n is None:
        return None
    if n != n.to_integral_value():
        raise ValueError(f"«{v}» non è un numero intero di giorni")
    return int(n)


def leggi_foglio(titoli: list[str], righe: list[list[Any]], nuovo_id: Any) -> Letto:
    """Le righe del modello compilato. Le colonne si riconoscono dal titolo; basta «Attività»."""
    out = Letto()
    posto: dict[str, int] = {}
    for i, t in enumerate(titoli):
        for campo, nomi in _NOMI.items():
            if campo not in posto and _titolo(t) in nomi:
                posto[campo] = i
                break
    if "nome" not in posto:
        out.errori.append("Nel foglio manca la colonna «Attività». Scarica il modello e compila quello")
        return out
    if len(righe) > C.MAX_ATTIVITA:
        out.errori.append(f"Troppe righe: al massimo {C.MAX_ATTIVITA}")
        return out

    def v(r: list[Any], campo: str) -> Any:
        x = r[posto[campo]] if campo in posto else None
        return x.strip() if isinstance(x, str) else x

    conta = _Conta()
    padri: list[str] = []  # l'ultima attività di ogni livello
    da_legare: list[tuple[Attivita, str, int]] = []
    codici: dict[str, str] = {}
    for n, r in enumerate(righe, 2):
        nome = str(v(r, "nome") or "").strip()
        if not nome:
            conta.di("Righe senza il nome dell'attività, saltate", f"riga {n}")
            continue
        a = Attivita(nuovo_id(), "", nome[:500], ordine=len(out.attivita))
        try:
            grezzo = v(r, "codice")
            a.codice = str(int(grezzo) if isinstance(grezzo, float) and grezzo.is_integer() else grezzo or "").strip()
            a.vincolo, fine, durata = _anno_giusto(leggi_data(v(r, "inizio"))), _anno_giusto(leggi_data(v(r, "fine"))), _intero(v(r, "durata"))
            a.importo = cent(_possibile(v(r, "importo")))
            a.avanzamento = cent(_possibile(v(r, "avanzamento"))) or ZERO
            livello = _intero(v(r, "livello")) or 1
        except ValueError as e:
            out.errori.append(f"Riga {n}, «{nome[:60]}»: {e}")
            continue
        a.cardine, a.fissa = _si(v(r, "cardine")), _si(v(r, "fissa")) and a.vincolo is not None
        if durata is None and fine is not None and a.vincolo is not None:
            durata = (fine - a.vincolo).days + 1
        if durata == 0 and not a.cardine:
            a.cardine = True
            conta.di("Durata zero: diventano attività cardine", nome[:40])
        a.durata = 0 if a.cardine else durata
        if a.durata is not None and not 0 <= a.durata <= C.MAX_DURATA:
            out.errori.append(f"Riga {n}, «{nome[:60]}»: la fine è prima dell'inizio o la durata non è possibile")
        if a.importo is not None and a.importo < 0:
            out.errori.append(f"Riga {n}, «{nome[:60]}»: l'importo non è possibile")
        if not 0 <= a.avanzamento <= 100:
            out.errori.append(f"Riga {n}, «{nome[:60]}»: l'avanzamento va da 0 a 100")
        if any(x in a.codice for x in ";,\n") or len(a.codice) > 40:
            out.errori.append(f"Riga {n}: il codice «{a.codice[:50]}» ha più di 40 caratteri o contiene una virgola o un punto e virgola")
        if a.codice and a.codice.casefold() in codici:
            out.errori.append(f"Riga {n}: il codice «{a.codice}» è già di un'altra attività")
        if livello > len(padri) + 1 or livello < 1:
            conta.di("Livello troppo profondo rispetto alla riga sopra, corretto", nome[:40])
            livello = max(1, min(livello, len(padri) + 1))
        a.padre_id = padri[livello - 2] if livello > 1 else None
        padri[livello - 1 :] = [a.id]
        if a.codice:
            codici[a.codice.casefold()] = a.id
        out.attivita.append(a)
        if v(r, "predecessori") not in (None, ""):
            grezzo = v(r, "predecessori")
            da_legare.append((a, str(int(grezzo) if isinstance(grezzo, float) and grezzo.is_integer() else grezzo), n))
    for a in out.attivita:
        if not a.codice:
            a.codice = C.codice_nuovo(out.attivita)
            while a.codice.casefold() in codici:
                a.codice = str(int(a.codice) + 1)
            codici[a.codice.casefold()] = a.id
    for a, testo, n in da_legare:
        try:
            a.predecessori = C.leggi_legami(testo, codici)
        except CronoprogrammaNonValido as e:
            out.errori.append(f"Riga {n}, «{a.nome[:60]}»: {e}")
    out.inizio = min((a.vincolo for a in out.attivita if a.vincolo), default=None)
    out.avvisi += conta.righe()
    return _finisci(out)


def _finisci(out: Letto) -> Letto:
    """Controlli comuni: gruppi con dati propri, cicli, date che si spostano, vincoli superflui."""
    if not out.attivita and not out.errori:
        out.errori.append("Il file non contiene attività")
    if out.errori:
        return out
    out.attivita = C.ordina(out.attivita)
    conta = _Conta()
    for a in out.attivita:
        if a.gruppo:
            figli = somma(x.importo for x in out.attivita if x.padre_id == a.id and x.importo is not None)
            if a.importo and a.importo != figli and not any(x.padre_id == a.id and x.gruppo for x in out.attivita):
                conta.di("Gruppi con un importo diverso dalla somma delle loro attività: vale la somma", a.nome[:40])
    try:
        base = out.inizio or date.today()
        volute = {a.id: a.vincolo for a in out.attivita if a.vincolo and not a.gruppo}
        esito = C.calcola(out.attivita, base)
        for a in esito.attivita:
            if a.id in volute and a.inizio is not None and a.inizio > volute[a.id]:
                conta.di("Attività che i legami fanno cominciare dopo la data scritta nel file", a.nome[:40])
        for x in esito.violati[:10]:
            out.avvisi.append(x.messaggio)
        if esito.senza_durata:
            out.avvisi.append(f"{esito.senza_durata} attività senza durata: indicala dopo l'importazione")
        out.attivita = C.togli_vincoli_inutili(out.attivita, base)
    except CronoprogrammaNonValido as e:
        out.errori.append(str(e))
    out.avvisi += conta.righe()
    return out


# --------------------------------------------------------------------------- MS Project: lettura

_TIPI = {"1": FI, "3": II}
_NOMI_TIPI = {"0": "fine-fine", "2": "inizio-fine"}
_SOLARI = {4, 6, 8, 10, 12, 36, 38, 40, 42, 44}  # formati dei ritardi in tempo solare: minuti, ore, giorni, settimane, mesi (e stimati)
_PERCENTUALI = {19, 20, 51, 52}


def _figli(e: Any) -> dict[str, str]:
    return {etree.QName(x).localname: (x.text or "").strip() for x in e if isinstance(x.tag, str) and len(x) == 0}


def _momento(t: str | None, fine: bool = False) -> date | None:
    """La data di un dateTime; una fine a mezzanotte è del giorno prima."""
    if not t:
        return None
    m = datetime.fromisoformat(t[:19])
    if fine and m.hour == m.minute == m.second == 0:
        m -= timedelta(1)
    return m.date()


def _durata_zero(t: str) -> bool:
    return bool(t) and not re.search(r"[1-9]", t)


def _numero(t: str | None) -> Decimal | None:
    try:
        n = Decimal(t) if t else None
    except InvalidOperation:
        return None
    return n if n is None or (n.is_finite() and abs(n) < 10**16) else None


def leggi_mspdi(contenuto: bytes, nuovo_id: Any) -> Letto:
    """Un file «Salva come → XML» di Microsoft Project o di un programma compatibile."""
    if len(contenuto) > MASSIMO_BYTE:
        raise CronoprogrammaNonValido(f"File troppo grande: il massimo è {MASSIMO_BYTE // 1024 // 1024} MB")
    if contenuto[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise CronoprogrammaNonValido("È un file .mpp: aprilo in Microsoft Project e salvalo come XML")
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, dtd_validation=False, huge_tree=False, remove_comments=True, remove_pis=True)
    try:
        radice = etree.fromstring(contenuto, parser)
    except (etree.XMLSyntaxError, ValueError) as e:
        raise CronoprogrammaNonValido("Il file non è un XML leggibile") from e
    if radice.getroottree().docinfo.doctype:
        raise CronoprogrammaNonValido("Il file XML contiene una definizione DTD: per sicurezza AURA non lo legge")
    if etree.QName(radice).localname != "Project":
        raise CronoprogrammaNonValido("Il file non è un progetto XML di Microsoft Project")
    generali, out, conta = _figli(radice), Letto(), _Conta()
    out.nome = (generali.get("Title") or generali.get("Name") or "").removesuffix(".xml")[:150]
    minuti = _numero(generali.get("MinutesPerDay")) or Decimal(480)
    if minuti <= 0:
        minuti = Decimal(480)
    per_uid: dict[str, Attivita] = {}
    padri: list[str] = []
    legami: list[tuple[Attivita, Any]] = []
    lavorativi = False
    codici: set[str] = set()
    compiti = [x for e in radice if isinstance(e.tag, str) and etree.QName(e).localname == "Tasks" for x in e if isinstance(x.tag, str)]
    if len(compiti) > C.MAX_ATTIVITA + 1:
        raise CronoprogrammaNonValido(f"Troppe attività: al massimo {C.MAX_ATTIVITA}")
    for t in compiti:
        f = _figli(t)
        uid = f.get("UID") or ""
        if f.get("IsNull") == "1" or uid == "0" or f.get("OutlineLevel") == "0" or (not f.get("Name") and not f.get("Start")):
            continue
        a = Attivita(nuovo_id(), "", (f.get("Name") or f"Attività {f.get('ID') or uid}")[:500], ordine=len(out.attivita))
        try:
            livello = max(1, int(f.get("OutlineLevel") or 1))
            a.vincolo, fine = _anno_giusto(_momento(f.get("Start"))), _anno_giusto(_momento(f.get("Finish"), True))
        except ValueError:
            out.errori.append(f"«{a.nome[:60]}»: data o livello non leggibile")
            continue
        riassunto = f.get("Summary") == "1"
        zero = _durata_zero(f.get("Duration") or "")
        a.cardine = not riassunto and f.get("Milestone") != "0" and (zero or (f.get("Milestone") == "1" and not f.get("Duration")))
        if zero and not a.cardine and not riassunto:
            conta.di("Attività con durata zero che non sono cardine: la durata resta da indicare", a.nome[:40])
        elif a.cardine:
            a.durata = 0
            a.vincolo = _anno_giusto(_momento(f.get("Start"), True))
        elif a.vincolo and fine:
            a.durata = max(1, (fine - a.vincolo).days + 1)
        else:
            conta.di("Attività senza date nel file: la durata resta da indicare", a.nome[:40])
        a.fissa = f.get("ConstraintType") in ("2", "3") or f.get("Manual") == "1"  # deve cominciare o finire il; programmazione manuale
        if a.vincolo is None:
            a.fissa = False
        costo = _numero(f.get("Cost")) or _numero(f.get("FixedCost"))
        a.importo = cent(costo / 100) if costo is not None and 0 < costo < 10**16 else None
        percento = _numero(f.get("PercentComplete")) or ZERO
        a.avanzamento = min(max(percento, ZERO), Decimal(100))
        wbs = (f.get("WBS") or f.get("OutlineNumber") or f.get("ID") or uid)[:40]
        a.codice = wbs if wbs and wbs.casefold() not in codici and not re.search(r"[;,\n]", wbs) else f"{(f.get('ID') or uid)[:30]}"
        while not a.codice or a.codice.casefold() in codici:
            a.codice += "bis" if len(a.codice) < 35 else str(len(codici))[-3:]
            a.codice = a.codice[-40:]
        codici.add(a.codice.casefold())
        livello = min(livello, len(padri) + 1)
        a.padre_id = padri[livello - 2] if livello > 1 else None
        padri[livello - 1 :] = [a.id]
        per_uid[uid] = a
        out.attivita.append(a)
        legami += [(a, x) for x in t if isinstance(x.tag, str) and etree.QName(x).localname == "PredecessorLink"]
    gruppi = {a.padre_id for a in out.attivita}
    for a, x in legami:
        f = _figli(x)
        altra = per_uid.get(f.get("PredecessorUID") or "")
        tipo = f.get("Type") or "1"
        if f.get("CrossProject") == "1" or altra is None:
            conta.di("Legami con attività che non sono nel file, tolti", a.nome[:40])
            continue
        if tipo not in _TIPI:
            conta.di(f"Legami {_NOMI_TIPI.get(tipo, 'di tipo sconosciuto')}, che AURA non tratta: tolti, le date restano quelle del file", a.nome[:40])
            continue
        if _TIPI[tipo] == II and altra.id in gruppi:
            conta.di("Legami inizio-inizio che partono da un gruppo, tolti: le date restano quelle del file", a.nome[:40])
            continue
        if altra.id == a.id or any(y.da == altra.id for y in a.predecessori):
            conta.di("Legami ripetuti, tolti", a.nome[:40])
            continue
        quanto, formato = _numero(f.get("LinkLag")) or ZERO, int(_numero(f.get("LagFormat")) or 7)
        ritardo = 0
        if quanto and formato in _PERCENTUALI:
            conta.di("Ritardi in percentuale, non letti: le date restano quelle del file", a.nome[:40])
        elif quanto:
            solare = formato in _SOLARI
            lavorativi = lavorativi or not solare
            giorni = quanto / 10 / (1440 if solare else minuti)
            ritardo = max(-C.MAX_RITARDO, min(C.MAX_RITARDO, int(giorni.to_integral_value())))
        a.predecessori.append(Legame(altra.id, _TIPI[tipo], ritardo))
    if lavorativi and not _sette_giorni(radice, generali):
        out.avvisi.append("Il calendario del file ha giorni non lavorativi: AURA conta in giorni naturali, quindi tiene le date del file e legge i ritardi dei legami come giorni naturali")
    elif not _sette_giorni(radice, generali):
        out.avvisi.append("Il calendario del file ha giorni non lavorativi: AURA conta in giorni naturali e ricava le durate dalle date di inizio e fine")
    out.inizio = min((a.vincolo for a in out.attivita if a.vincolo), default=None)
    out.avvisi += conta.righe()
    return _finisci(out)


def _sette_giorni(radice: Any, generali: dict[str, str]) -> bool:
    """Il calendario del progetto lavora tutti i giorni della settimana."""
    for e in radice.iter():
        if isinstance(e.tag, str) and etree.QName(e).localname == "Calendar" and _figli(e).get("UID") == generali.get("CalendarUID", "1"):
            giorni = [_figli(x) for x in e.iter() if isinstance(x.tag, str) and etree.QName(x).localname == "WeekDay"]
            return len([g for g in giorni if g.get("DayType") in tuple("1234567") and g.get("DayWorking") == "1"]) == 7
    return False


# --------------------------------------------------------------------------- MS Project: scrittura

_NON_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def scrivi_mspdi(elenco: Iterable[Attivita], inizio: date, nome: str) -> bytes:
    """Il cronoprogramma per Microsoft Project, con un calendario di giorni naturali (8 ore tutti i giorni): un giorno di AURA è un giorno di Project."""
    esito = C.calcola(elenco, inizio)
    att = esito.attivita
    uid = {a.id: n for n, a in enumerate(att, 1)}
    radice = etree.Element(f"{{{SPAZIO}}}Project", nsmap={None: SPAZIO})

    def metti(e: Any, tag: str, valore: Any = None) -> Any:
        x = etree.SubElement(e, f"{{{SPAZIO}}}{tag}")
        if valore is not None:
            x.text = _NON_XML.sub("", str(int(valore) if isinstance(valore, bool) else valore))
        return x

    dal, al = min(inizio, esito.inizio or inizio), esito.fine or inizio
    for tag, v in (("SaveVersion", 12), ("Name", f"{nome}.xml"), ("Title", nome), ("ScheduleFromStart", 1), ("StartDate", f"{dal}T08:00:00"), ("FinishDate", f"{al}T17:00:00"),
                   ("CalendarUID", 1), ("DefaultStartTime", "08:00:00"), ("DefaultFinishTime", "17:00:00"), ("MinutesPerDay", 480), ("MinutesPerWeek", 3360),
                   ("DaysPerMonth", 30), ("DurationFormat", 7), ("CurrencyDigits", 2), ("CurrencySymbol", "€"), ("CurrencyCode", "EUR")):  # fmt: skip
        metti(radice, tag, v)
    cal = metti(metti(radice, "Calendars"), "Calendar")
    for tag, v in (("UID", 1), ("Name", "Giorni naturali"), ("IsBaseCalendar", 1), ("BaseCalendarUID", -1)):
        metti(cal, tag, v)
    settimana = metti(cal, "WeekDays")
    for g in range(1, 8):
        x = metti(settimana, "WeekDay")
        metti(x, "DayType", g)
        metti(x, "DayWorking", 1)
        orari = metti(x, "WorkingTimes")
        for dalle, alle in (("08:00:00", "12:00:00"), ("13:00:00", "17:00:00")):
            o = metti(orari, "WorkingTime")
            metti(o, "FromTime", dalle)
            metti(o, "ToTime", alle)
    compiti = metti(radice, "Tasks")
    contatori: list[int] = []
    for a in att:
        del contatori[a.livello + 1 :]
        if len(contatori) <= a.livello:
            contatori.append(0)
        contatori[a.livello] += 1
        numero = ".".join(map(str, contatori))
        t = metti(compiti, "Task")
        parte, fine = a.inizio or inizio, a.fine or a.inizio or inizio
        # una attività cardine dopo un'altra cade a fine giornata, da sola al mattino
        ora = "17:00:00" if a.cardine and not (a.vincolo and a.vincolo == a.inizio) and a.predecessori else "08:00:00"
        ore = (a.durata or 0) * 8 if not a.cardine else 0
        for tag, v in (("UID", uid[a.id]), ("ID", uid[a.id]), ("Name", a.nome), ("Type", 1), ("IsNull", 0), ("WBS", a.codice), ("OutlineNumber", numero),
                       ("OutlineLevel", a.livello + 1), ("Priority", 500), ("Start", f"{parte}T{ora}"), ("Finish", f"{fine}T{ora if a.cardine else '17:00:00'}"),
                       ("Duration", f"PT{ore}H0M0S"), ("DurationFormat", 7), ("Estimated", a.durata is None and not a.cardine), ("Milestone", a.cardine), ("Summary", a.gruppo),
                       ("Critical", a.critica)):  # fmt: skip
            metti(t, tag, v)
        importo = int(a.importo * 100) if a.importo is not None else None
        if importo is not None and not a.gruppo:
            metti(t, "FixedCost", importo)
        metti(t, "PercentComplete", int(a.avanzamento.to_integral_value()))
        if importo is not None:
            metti(t, "Cost", importo)
        if not a.gruppo and a.vincolo:
            metti(t, "ConstraintType", 2 if a.fissa else 4)  # deve cominciare il; non prima del
            metti(t, "CalendarUID", -1)
            metti(t, "ConstraintDate", f"{a.vincolo}T08:00:00")
        else:
            metti(t, "ConstraintType", 0)
            metti(t, "CalendarUID", -1)
        for x in a.predecessori:
            if x.da not in uid:
                continue
            p = metti(t, "PredecessorLink")
            for tag, v in (("PredecessorUID", uid[x.da]), ("Type", 1 if x.tipo == FI else 3), ("CrossProject", 0), ("LinkLag", x.ritardo * 4800), ("LagFormat", 7)):
                metti(p, tag, v)
    metti(radice, "Resources")
    metti(radice, "Assignments")
    return etree.tostring(radice, xml_declaration=True, encoding="UTF-8", standalone=True, pretty_print=True)
