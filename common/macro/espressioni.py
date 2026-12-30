"""Espressioni del linguaggio macro: analisi (Lettore) e valutazione. L'interprete è questo, non `eval`: si possono usare solo i nodi e
le funzioni scritti qui, senza file, rete, moduli o attributi di Python.

Nodi (tuple): ("lit", v) ("nome", n, pos) ("campo", e, nome, pos) ("ind", e, i, pos) ("un", op, e, pos) ("bin", op, a, b, pos)
("fn", nome, args, pos) ("lista", [e…]) ("ogg", [(chiave, e)…]) ("mod", [str | e…]); pos = (riga, colonna)."""

from __future__ import annotations

import calendar
import json
import math
import re
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from typing import Any

from common.macro.errori import ErroreEsecuzione, ErroreFatale, ErroreSintassi, forse
from common.macro.lessico import A_CAPO, FINE, NOME, NUMERO, SIMBOLO, TESTO, Simbolo, simboli
from common.macro.limiti import MAX_NUMERO, MAX_PROFONDITA, MAX_TESTO, misura

RISERVATE = ("vero", "falso", "nullo", "e", "o", "non", "in")


# --------------------------------------------------------------------------- analisi


class Lettore:
    """Legge le espressioni da un elenco di simboli; `sintassi.Analizzatore` ci aggiunge le istruzioni."""

    def __init__(self, elenco: list[Simbolo], livello: int = 0):
        self.t = elenco
        self.i = 0
        self.livello = livello

    @property
    def ora(self) -> Simbolo:
        return self.t[self.i]

    def avanti(self) -> Simbolo:
        s = self.t[self.i]
        if s.tipo != FINE:
            self.i += 1
        return s

    def simbolo(self, *valori: str) -> bool:
        return self.ora.tipo == SIMBOLO and self.ora.valore in valori

    def errore(self, messaggio: str, s: Simbolo | None = None) -> ErroreSintassi:
        s = s or self.ora
        return ErroreSintassi(messaggio, s.riga, s.colonna)

    def pretendi(self, simbolo: str, dopo: str = "") -> Simbolo:
        if not self.simbolo(simbolo):
            raise self.errore(f"Qui serve «{simbolo}»{dopo}, non {self.ora.descrivi()}")
        return self.avanti()

    def _dentro(self) -> None:
        self.livello += 1
        if self.livello > MAX_PROFONDITA:
            raise self.errore(f"Troppe parentesi una dentro l'altra (al massimo {MAX_PROFONDITA})")

    def espressione(self) -> tuple:
        self._dentro()
        try:
            return self._o()
        finally:
            self.livello -= 1

    def _catena(self, sotto: Callable[[], tuple], quale: Callable[[], str | None]) -> tuple:
        a = sotto()
        n = 0
        while (op := quale()) is not None:
            s = self.avanti()
            n += 1
            if n > 200:
                raise self.errore("Espressione troppo lunga: dividila con `imposta`")
            a = ("bin", op, a, sotto(), (s.riga, s.colonna))
        return a

    def _o(self) -> tuple:
        return self._catena(self._e, lambda: "o" if self.ora.e("o") else None)

    def _e(self) -> tuple:
        return self._catena(self._non, lambda: "e" if self.ora.e("e") else None)

    def _non(self) -> tuple:
        if self.ora.e("non"):
            s = self.avanti()
            self._dentro()
            try:
                return ("un", "non", self._non(), (s.riga, s.colonna))
            finally:
                self.livello -= 1
        return self._confronto()

    def _confronto(self) -> tuple:
        a = self._somma()
        s = self.ora
        if self.simbolo("=", "!=", "<", "<=", ">", ">="):
            self.avanti()
            a = ("bin", s.valore, a, self._somma(), (s.riga, s.colonna))
        elif s.e("in"):
            self.avanti()
            a = ("bin", "in", a, self._somma(), (s.riga, s.colonna))
        elif s.e("non") and self.t[self.i + 1].e("in"):
            self.avanti()
            self.avanti()
            a = ("un", "non", ("bin", "in", a, self._somma(), (s.riga, s.colonna)), (s.riga, s.colonna))
        if self.simbolo("=", "!=", "<", "<=", ">", ">="):
            raise self.errore("Due confronti di seguito: usa «e», per esempio a < b e b < c")
        return a

    def _somma(self) -> tuple:
        return self._catena(self._prodotto, lambda: self.ora.valore if self.simbolo("+", "-") else None)

    def _prodotto(self) -> tuple:
        return self._catena(self._meno, lambda: self.ora.valore if self.simbolo("*", "/") else None)

    def _meno(self) -> tuple:
        if self.simbolo("-"):
            s = self.avanti()
            self._dentro()
            try:
                return ("un", "-", self._meno(), (s.riga, s.colonna))
            finally:
                self.livello -= 1
        return self._coda()

    def _coda(self) -> tuple:
        a = self._base()
        n = 0
        while self.simbolo(".", "["):
            s = self.avanti()
            n += 1
            if n > MAX_PROFONDITA:
                raise self.errore("Troppi campi uno dentro l'altro")
            if s.valore == ".":
                if self.ora.tipo != NOME:
                    raise self.errore(f"Dopo il punto serve il nome di un campo, non {self.ora.descrivi()}")
                a = ("campo", a, self.avanti().valore, (s.riga, s.colonna))
            else:
                indice = self.espressione()
                self.pretendi("]")
                a = ("ind", a, indice, (s.riga, s.colonna))
        return a

    def testo_modello(self, s: Simbolo) -> tuple:
        """Un testo fra virgolette, con le sue {{espressioni}}."""
        pezzi: list[Any] = []
        for p in s.valore:
            if isinstance(p, str):
                pezzi.append(p)
                continue
            sorgente, riga, colonna = p
            interno = Lettore([x for x in simboli(sorgente, riga, colonna) if x.tipo != A_CAPO], self.livello + 1)
            if interno.ora.tipo == FINE:
                raise ErroreSintassi("Fra {{ e }} manca l'espressione", riga, colonna)
            e = interno.espressione()
            if interno.ora.tipo != FINE:
                raise interno.errore(f"Dentro {{{{…}}}} non capisco {interno.ora.descrivi()}")
            pezzi.append(e)
        if all(isinstance(p, str) for p in pezzi):
            return ("lit", "".join(pezzi))
        return ("mod", pezzi)

    def _base(self) -> tuple:
        s = self.ora
        pos = (s.riga, s.colonna)
        if s.tipo == TESTO:
            self.avanti()
            return self.testo_modello(s)
        if s.tipo == NUMERO:
            self.avanti()
            return ("lit", s.valore)
        if self.simbolo("("):
            self.avanti()
            e = self.espressione()
            self.pretendi(")")
            return e
        if self.simbolo("["):
            self.avanti()
            voci = []
            while not self.simbolo("]"):
                voci.append(self.espressione())
                if not self.simbolo(","):
                    break
                self.avanti()
            self.pretendi("]", " o una virgola")
            return ("lista", voci)
        if self.simbolo("{"):
            return self.oggetto()
        if s.tipo == NOME:
            parola = s.valore.lower()
            if parola in ("vero", "falso", "nullo"):
                self.avanti()
                return ("lit", {"vero": True, "falso": False, "nullo": None}[parola])
            if parola in RISERVATE:
                raise self.errore(f"Qui serve un valore, non «{s.valore}»")
            self.avanti()
            if self.simbolo("("):
                return self._funzione(s)
            return ("nome", s.valore, pos)
        raise self.errore(f"Qui serve un valore, non {s.descrivi()}")

    def _funzione(self, s: Simbolo) -> tuple:
        nome = s.valore.lower()
        if nome not in FUNZIONI:
            raise self.errore(f"La funzione «{s.valore}» non esiste.{forse(nome, FUNZIONI)}", s)
        self.avanti()
        argomenti = []
        while not self.simbolo(")"):
            argomenti.append(self.espressione())
            if not self.simbolo(","):
                break
            self.avanti()
        self.pretendi(")", " o una virgola")
        _, minimo, massimo = FUNZIONI[nome]
        if not minimo <= len(argomenti) <= massimo:
            quanti = str(minimo) if minimo == massimo else f"da {minimo} a {massimo}"
            raise self.errore(f"«{nome}» vuole {quanti} valori fra parentesi, non {len(argomenti)}", s)
        return ("fn", nome, argomenti, (s.riga, s.colonna))

    def oggetto(self) -> tuple:
        """{chiave: valore, …}. La chiave è un nome (anche con i punti: f.ambito_id) o un testo."""
        self._dentro()
        self.pretendi("{")
        voci: list[tuple[tuple, tuple]] = []
        note: set[str] = set()
        while not self.simbolo("}"):
            s = self.ora
            if s.tipo == NOME:
                nome = self.avanti().valore
                while self.simbolo(".") and self.t[self.i + 1].tipo == NOME:
                    self.avanti()
                    nome += "." + self.avanti().valore
                chiave: tuple = ("lit", nome)
            elif s.tipo == TESTO:
                chiave = self.testo_modello(self.avanti())
            else:
                raise self.errore(f"In un oggetto serve «chiave: valore», non {s.descrivi()}")
            if chiave[0] == "lit":
                if chiave[1] in note:
                    raise self.errore(f"La chiave «{chiave[1]}» è scritta due volte", s)
                note.add(chiave[1])
            self.pretendi(":", f" dopo la chiave {s.descrivi()}")
            voci.append((chiave, self.espressione()))
            if not self.simbolo(","):
                break
            self.avanti()
        self.pretendi("}", " o una virgola")
        self.livello -= 1
        return ("ogg", voci)


def variabili(e: Any) -> Iterator[tuple[str, tuple[int, int]]]:
    """(nome, posizione) di ogni variabile usata dall'espressione."""
    if isinstance(e, tuple) and e and e[0] == "nome":
        yield e[1], e[2]
    elif isinstance(e, tuple | list):
        for x in e:
            if isinstance(x, tuple | list):
                yield from variabili(x)


# --------------------------------------------------------------------------- valori


def tipo_di(v: Any) -> str:
    if v is None:
        return "nullo"
    if isinstance(v, bool):
        return "vero o falso"
    if isinstance(v, int | float):
        return "un numero"
    if isinstance(v, str):
        return "un testo"
    return "un elenco" if isinstance(v, list) else "un oggetto"


def _e_numero(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def _numero_ok(n: float) -> float:
    if isinstance(n, float):
        if math.isnan(n) or math.isinf(n):
            raise ErroreEsecuzione("Il risultato non è un numero")
        n = round(n, 10)
    if abs(n) > MAX_NUMERO:
        raise ErroreEsecuzione("Numero troppo grande")
    return n


def in_testo(v: Any) -> str:
    """Il valore come si legge: numeri interi senza decimali, sì/no, elenchi separati da virgola."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "sì" if v else "no"
    if isinstance(v, str):
        return v
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() and abs(v) < 1e15 else repr(v)
    if isinstance(v, list):
        misura(v, MAX_TESTO)
        return ", ".join(in_testo(x) for x in v)
    misura(v, MAX_TESTO)
    return json.dumps(v, ensure_ascii=False, default=str)


def e_vero(v: Any) -> bool:
    return bool(v)


def uguali(a: Any, b: Any) -> bool:
    """Come =, ma il numero 3 e il testo «3» sono uguali (gli id arrivano ora in un modo ora nell'altro)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if _e_numero(a) and isinstance(b, str):
        return in_testo(a) == b.strip()
    if _e_numero(b) and isinstance(a, str):
        return in_testo(b) == a.strip()
    if isinstance(a, list | dict) and isinstance(b, list | dict):
        misura([a, b])  # un valore condiviso molte volte: il confronto non finirebbe più
    return a == b


def in_numero(v: Any) -> float:
    if _e_numero(v):
        return v
    if isinstance(v, str):
        t = re.sub(r"[€\s\u00a0']", "", v[:60])
        if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?|-?\d+,\d+", t, re.ASCII):
            t = t.replace(".", "").replace(",", ".")
        if re.fullmatch(r"[+-]?\d{1,18}(\.\d{1,18})?", t, re.ASCII):
            return _numero_ok(float(t) if "." in t else int(t))
    raise ErroreEsecuzione(f"«{in_testo(v)[:60]}» non è un numero")


def in_data(v: Any) -> date:
    if isinstance(v, str):
        t = v.strip()
        for formato, pezzo in (("%Y-%m-%d", t[:10]), ("%d/%m/%Y", t[:10])):
            try:
                return datetime.strptime(pezzo, formato).date()
            except ValueError:
                continue
    raise ErroreEsecuzione(f"«{in_testo(v)[:60]}» non è una data (AAAA-MM-GG o gg/mm/aaaa)")


def _elenco(v: Any, funzione: str) -> list:
    if v is None:
        return []
    if not isinstance(v, list):
        dentro = [k for k, x in v.items() if isinstance(x, list)] if isinstance(v, dict) else []
        aiuto = f": forse volevi il campo «{dentro[0]}»" if dentro else ""
        raise ErroreEsecuzione(f"«{funzione}» vuole un elenco, non {tipo_di(v)}{aiuto}")
    return v


def campo(v: Any, percorso: str) -> Any:
    """Il campo «a.b» di un oggetto; nullo se manca."""
    for nome in str(percorso).split("."):
        if not isinstance(v, dict):
            return None
        v = v.get(nome)
    return v


def _chiave_ordine(v: Any) -> tuple:
    if v is None or v == "":
        return (2, 0, "")
    if isinstance(v, bool) or _e_numero(v):
        return (0, v, "")
    return (1, 0, in_testo(v).casefold())


def _f_ordina(c, lista, nome=None, decrescente=False):
    lista = _elenco(lista, "ordina")
    valore = (lambda x: x) if nome is None else (lambda x: campo(x, nome))
    pieni = [x for x in lista if valore(x) not in (None, "")]
    vuoti = [x for x in lista if valore(x) in (None, "")]
    return sorted(pieni, key=lambda x: _chiave_ordine(valore(x)), reverse=e_vero(decrescente)) + vuoti  # i vuoti sempre in fondo


def _f_unici(c, lista):
    viste: set[str] = set()
    uscita = []
    for x in _elenco(lista, "unici"):
        k = json.dumps(x, sort_keys=True, default=str)
        if k not in viste:
            viste.add(k)
            uscita.append(x)
    return uscita


def _numeri(argomenti: tuple, funzione: str) -> list[float]:
    """I numeri di una lista, di un suo campo o degli argomenti; i vuoti si saltano."""
    if argomenti and (argomenti[0] is None or isinstance(argomenti[0], list)):
        lista = _elenco(argomenti[0], funzione)
        if len(argomenti) > 1:
            lista = [campo(x, argomenti[1]) for x in lista]
    else:
        lista = list(argomenti)
    return [x for x in lista if x is not None and x != ""]


def _f_estremo(funzione, scegli):
    def f(c, *a):
        v = _numeri(a, funzione)
        if not v:
            return None
        if all(isinstance(x, str) for x in v) and not all(re.fullmatch(r"-?\d+([.,]\d+)?", x) for x in v):
            return scegli(v)  # date in AAAA-MM-GG e codici: ordine alfabetico
        return scegli(in_numero(x) for x in v)
    return f


def _f_dividi(c, t, sep=","):
    sep = in_testo(sep)
    if not sep:
        raise ErroreEsecuzione("«dividi» vuole un separatore, per esempio \",\"")
    return [x.strip() for x in in_testo(t).split(sep)] if t not in (None, "") else []


def _f_contiene(c, dove, che):
    if isinstance(dove, list):
        return any(uguali(x, che) for x in dove)
    return in_testo(che).casefold() in in_testo(dove).casefold()


def _f_arrotonda(c, n, cifre=0):
    n, cifre = in_numero(n), int(in_numero(cifre))
    if not 0 <= cifre <= 10:
        raise ErroreEsecuzione("«arrotonda»: le cifre decimali vanno da 0 a 10")
    from decimal import ROUND_HALF_UP, Decimal
    r = Decimal(str(n)).quantize(Decimal(1).scaleb(-cifre), rounding=ROUND_HALF_UP)  # 2,5 → 3, come in ufficio
    return int(r) if cifre == 0 else float(r)


def _sposta(d: str, giorno: date) -> str:
    return giorno.isoformat() + (d[10:] if isinstance(d, str) and re.match(r"\d{4}-\d{2}-\d{2}[T ]", d) else "")


def _f_giorni(c, d, n):
    try:
        return _sposta(d, in_data(d) + timedelta(days=int(in_numero(n))))
    except OverflowError:
        raise ErroreEsecuzione("Data fuori dal calendario") from None


def _f_mesi(c, d, n):
    g = in_data(d)
    mesi = g.year * 12 + g.month - 1 + int(in_numero(n))
    anno, mese = divmod(mesi, 12)
    if not 1 <= anno <= 9999:
        raise ErroreEsecuzione("Data fuori dal calendario")
    return _sposta(d, date(anno, mese + 1, min(g.day, calendar.monthrange(anno, mese + 1)[1])))


def _f_data_it(c, d):
    if d in (None, ""):
        return ""
    ora = f" {d[11:16]}" if isinstance(d, str) and re.match(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", d) else ""
    return in_data(d).strftime("%d/%m/%Y") + ora


def _f_euro(c, n):
    if n in (None, ""):
        return ""
    return f"{_f_arrotonda(c, n, 2):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def _f_unisci(c, lista, sep=", "):
    lista = _elenco(lista, "unisci")
    misura(lista, MAX_TESTO)
    sep = in_testo(sep)
    if len(sep) * len(lista) > MAX_TESTO:
        raise ErroreFatale("Testo troppo lungo")
    return sep.join(in_testo(x) for x in lista)


def _f_con(c, o, aggiunte):
    if not isinstance(o or {}, dict) or not isinstance(aggiunte or {}, dict):
        raise ErroreEsecuzione("«con» vuole due oggetti, per esempio con(riga, {stato: \"nuovo\"})")
    return {**(o or {}), **(aggiunte or {})}


def _f_lunghezza(c, v):
    return 0 if v is None else len(v) if isinstance(v, str | list | dict) else len(in_testo(v))


def _f_chiavi(c, o):
    if not isinstance(o or {}, dict):
        raise ErroreEsecuzione(f"«chiavi» vuole un oggetto, non {tipo_di(o)}")
    return list(o or {})


def _f_filtra(c, l, k, v):
    return [x for x in _elenco(l, "filtra") if uguali(campo(x, k), v)]


# nome -> (funzione(contesto, *argomenti), minimo, massimo argomenti)
FUNZIONI: dict[str, tuple[Callable, int, int]] = {
    "lunghezza": (_f_lunghezza, 1, 1),
    "vuoto": (lambda c, v: v is None or v == [] or v == {} or (isinstance(v, str) and not v.strip()), 1, 1),
    "primo": (lambda c, l: (_elenco(l, "primo") or [None])[0], 1, 1),
    "ultimo": (lambda c, l: (_elenco(l, "ultimo") or [None])[-1], 1, 1),
    "filtra": (_f_filtra, 3, 3),
    "trova": (lambda c, l, k, v: next((x for x in _elenco(l, "trova") if uguali(campo(x, k), v)), None), 3, 3),
    "estrai": (lambda c, l, k: [campo(x, k) for x in _elenco(l, "estrai")], 2, 2),
    "ordina": (_f_ordina, 1, 3),
    "unici": (_f_unici, 1, 1),
    "somma": (lambda c, l, k=None: _numero_ok(sum(in_numero(x) for x in _numeri((_elenco(l, "somma"), *([k] if k else [])), "somma"))), 1, 2),
    "massimo": (_f_estremo("massimo", max), 1, 10),
    "minimo": (_f_estremo("minimo", min), 1, 10),
    "unisci": (_f_unisci, 1, 2),
    "dividi": (_f_dividi, 1, 2),
    "contiene": (_f_contiene, 2, 2),
    "maiuscolo": (lambda c, t: in_testo(t).upper(), 1, 1),
    "minuscolo": (lambda c, t: in_testo(t).lower(), 1, 1),
    "spazi": (lambda c, t: " ".join(in_testo(t).split()), 1, 1),
    "testo": (lambda c, v: in_testo(v), 1, 1),
    "numero": (lambda c, v: None if v in (None, "") else in_numero(v), 1, 1),
    "intero": (lambda c, v: None if v in (None, "") else int(in_numero(v)), 1, 1),
    "arrotonda": (_f_arrotonda, 1, 2),
    "assoluto": (lambda c, n: abs(in_numero(n)), 1, 1),
    "oggi": (lambda c: c.adesso().date().isoformat(), 0, 0),
    "adesso": (lambda c: c.adesso().replace(tzinfo=None, microsecond=0).isoformat(), 0, 0),
    "anno": (lambda c, d: in_data(d).year, 1, 1),
    "aggiungi_giorni": (_f_giorni, 2, 2),
    "aggiungi_mesi": (_f_mesi, 2, 2),
    "giorni_fra": (lambda c, a, b: (in_data(b) - in_data(a)).days, 2, 2),
    "data_it": (_f_data_it, 1, 1),
    "euro": (_f_euro, 1, 1),
    "chiavi": (_f_chiavi, 1, 1),
    "con": (_f_con, 2, 2),
    "se_vuoto": (lambda c, a, b: b if a is None or a == "" or a == [] or a == {} else a, 2, 2),
}


# --------------------------------------------------------------------------- valutazione


class Valutatore:
    """Valuta le espressioni con le variabili date. [adesso]: data e ora dell'ente."""

    def __init__(self, var: dict[str, Any], adesso: Callable[[], datetime] = datetime.now):
        self.var = var
        self.adesso = adesso

    def valuta(self, e: tuple) -> Any:
        return getattr(self, "_" + e[0])(e)

    def testo(self, e: tuple) -> str:
        return in_testo(self.valuta(e))

    def _lit(self, e):
        return e[1]

    def _nome(self, e):
        if e[1] not in self.var:
            raise ErroreEsecuzione(f"La variabile «{e[1]}» non ha ancora un valore (riga {e[2][0]})")
        return self.var[e[1]]

    def _campo(self, e):
        v = self.valuta(e[1])
        if v is None:
            return None
        if not isinstance(v, dict):
            aiuto = f"; per un campo di tutte le voci usa estrai(…, \"{e[2]}\"), per la prima [0]" if isinstance(v, list) else ""
            raise ErroreEsecuzione(f"«.{e[2]}» (riga {e[3][0]}): il valore è {tipo_di(v)}, non un oggetto{aiuto}")
        return v.get(e[2])

    def _ind(self, e):
        v, i = self.valuta(e[1]), self.valuta(e[2])
        if v is None:
            return None
        if isinstance(v, dict):
            return v.get(in_testo(i))
        if isinstance(v, list | str):
            if isinstance(i, bool) or not _e_numero(i) or i != int(i):
                raise ErroreEsecuzione(f"L'indice fra parentesi quadre deve essere un numero intero (riga {e[3][0]})")
            return v[int(i)] if -len(v) <= i < len(v) else None
        raise ErroreEsecuzione(f"Non si può usare [ ] su {tipo_di(v)} (riga {e[3][0]})")

    def _un(self, e):
        v = self.valuta(e[2])
        if e[1] == "non":
            return not e_vero(v)
        if not _e_numero(v):
            raise ErroreEsecuzione(f"Il segno meno vuole un numero, non {tipo_di(v)} (riga {e[3][0]})")
        return -v

    def _bin(self, e):
        _, op, ea, eb, pos = e
        a = self.valuta(ea)
        if op == "e":
            return e_vero(a) and e_vero(self.valuta(eb))
        if op == "o":
            return e_vero(a) or e_vero(self.valuta(eb))
        b = self.valuta(eb)
        if op == "=":
            return uguali(a, b)
        if op == "!=":
            return not uguali(a, b)
        if op == "in":
            if b is None:
                return False
            if isinstance(b, dict):
                return in_testo(a) in b
            if isinstance(b, list):
                return any(uguali(x, a) for x in b)
            if isinstance(b, str):
                return in_testo(a) in b
            raise ErroreEsecuzione(f"«in» vuole un elenco o un testo, non {tipo_di(b)} (riga {pos[0]})")
        if op in ("<", "<=", ">", ">="):
            if a is None or b is None:
                return False
            if not (_e_numero(a) and _e_numero(b) or isinstance(a, str) and isinstance(b, str)):
                raise ErroreEsecuzione(f"Non si può confrontare {tipo_di(a)} con {tipo_di(b)} (riga {pos[0]}): usa numero(…) o testo(…)")
            return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
        if op == "+":
            if isinstance(a, str) or isinstance(b, str):
                sa, sb = in_testo(a), in_testo(b)
                if len(sa) + len(sb) > MAX_TESTO:
                    raise ErroreFatale(f"Testo troppo lungo (al massimo {MAX_TESTO} caratteri)")
                return sa + sb
            if isinstance(a, list) and isinstance(b, list):
                if len(a) + len(b) > MAX_TESTO // 10:
                    raise ErroreFatale("Elenco troppo lungo")
                return a + b
        if not (_e_numero(a) and _e_numero(b)):
            raise ErroreEsecuzione(f"«{op}» vuole due numeri, non {tipo_di(a)} e {tipo_di(b)} (riga {pos[0]})")
        if op == "/":
            if b == 0:
                raise ErroreEsecuzione(f"Divisione per zero (riga {pos[0]})")
            r = a / b
            return _numero_ok(int(r) if float(r).is_integer() else r)
        return _numero_ok(a + b if op == "+" else a - b if op == "-" else a * b)

    def _fn(self, e):
        _, nome, argomenti, pos = e
        valori = [self.valuta(x) for x in argomenti]
        try:
            r = FUNZIONI[nome][0](self, *valori)
        except ErroreFatale:
            raise
        except ErroreEsecuzione as x:
            raise ErroreEsecuzione(f"{x.messaggio} (riga {pos[0]})", x.stato) from None
        except (ValueError, TypeError, OverflowError, RecursionError):
            raise ErroreEsecuzione(f"«{nome}»: i valori non vanno bene (riga {pos[0]})") from None
        return _numero_ok(r) if _e_numero(r) else r

    def _lista(self, e):
        return [self.valuta(x) for x in e[1]]

    def _ogg(self, e):
        return {in_testo(self.valuta(k)): self.valuta(v) for k, v in e[1]}

    def _mod(self, e):
        pezzi = []
        totale = 0
        for p in e[1]:
            t = p if isinstance(p, str) else self.testo(p)
            totale += len(t)
            if totale > MAX_TESTO:
                raise ErroreFatale(f"Testo troppo lungo (al massimo {MAX_TESTO} caratteri)")
            pezzi.append(t)
        return "".join(pezzi)
