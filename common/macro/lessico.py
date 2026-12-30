"""Dal testo di un file `.aura` ai simboli (token), con riga e colonna."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from common.macro.errori import ErroreSintassi
from common.macro.limiti import MAX_SORGENTE

TESTO, NUMERO, NOME, SIMBOLO, A_CAPO, FINE = "testo", "numero", "nome", "simbolo", "a_capo", "fine_file"
_APERTE = {"(": ")", "[": "]", "{": "}"}
_DOPPI = ("!=", "<=", ">=")
_SINGOLI = "+-*/=<>()[]{},:."


@dataclass(frozen=True)
class Simbolo:
    tipo: str
    valore: Any  # testo: lista di pezzi (str, oppure (sorgente, riga, colonna) di un'espressione {{…}})
    riga: int
    colonna: int
    grezzo: str = ""  # il testo tra virgolette com'è scritto (per `formato`)

    def e(self, *parole: str) -> bool:
        """È una di queste parole (senza distinzione di maiuscole)."""
        return self.tipo == NOME and self.valore.lower() in parole

    def descrivi(self) -> str:
        if self.tipo == A_CAPO:
            return "la fine della riga"
        if self.tipo == FINE:
            return "la fine del testo"
        return f"«{self.grezzo[:40] if self.tipo == TESTO else self.valore}»"


def _fine_espressione(s: str, i: int) -> int:
    """Posizione delle `}}` che chiudono l'espressione che comincia in [i]; -1 se mancano sulla riga."""
    livello = 0
    while i < len(s) and s[i] != "\n":
        c = s[i]
        if c == '"':
            i += 1
            while i < len(s) and s[i] not in '"\n':
                i += 2 if s[i] == "\\" else 1
        elif c == "{":
            livello += 1
        elif c == "}":
            if livello == 0:
                return i if s[i:i + 2] == "}}" else -1
            livello -= 1
        i += 1
    return -1


def _testo(s: str, i: int, riga: int, inizio_riga: int) -> tuple[Simbolo, int]:
    partenza = i
    col = i - inizio_riga + 1
    i += 1
    pezzi: list[Any] = []
    corrente = ""
    grezzo = ""
    while True:
        if i >= len(s) or s[i] == "\n":
            raise ErroreSintassi("Manca la chiusura delle virgolette", riga, col)
        c = s[i]
        if c == '"':
            break
        if c == "\\" and i + 1 < len(s) and s[i + 1] != "\n":
            seguente = s[i + 1]
            corrente += {'"': '"', "\\": "\\", "n": "\n", "t": "\t"}.get(seguente, c + seguente)
            grezzo += '"' if seguente == '"' else c + seguente
            i += 2
            continue
        if s.startswith("{{", i):
            fine = _fine_espressione(s, i + 2)
            if fine < 0:
                raise ErroreSintassi("Manca la chiusura «}}»", riga, i - inizio_riga + 1)
            if corrente:
                pezzi.append(corrente)
                corrente = ""
            pezzi.append((s[i + 2:fine], riga, i + 2 - inizio_riga + 1))
            grezzo += s[i:fine + 2]
            i = fine + 2
            continue
        corrente += c
        grezzo += c
        i += 1
    if corrente or not pezzi:
        pezzi.append(corrente)
    return Simbolo(TESTO, pezzi, riga, partenza - inizio_riga + 1, grezzo), i + 1


def simboli(s: str, riga: int = 1, colonna: int = 1) -> list[Simbolo]:
    """I simboli di [s]. Dentro le parentesi gli a capo non contano. [riga] e [colonna]: dove comincia [s] nel file (espressioni {{…}})."""
    if len(s) > MAX_SORGENTE:
        raise ErroreSintassi(f"Testo troppo lungo (al massimo {MAX_SORGENTE} caratteri)", 1)
    s = s.replace("\r\n", "\n").replace("\r", "\n").removeprefix("\ufeff")
    uscita: list[Simbolo] = []
    aperte: list[Simbolo] = []
    i, inizio = 0, 1 - colonna
    while i < len(s):
        c = s[i]
        col = i - inizio + 1
        if c == "\n":
            if not aperte and uscita and uscita[-1].tipo != A_CAPO:
                uscita.append(Simbolo(A_CAPO, None, riga, col))
            i += 1
            riga, inizio = riga + 1, i
        elif c in " \t\u00a0":
            i += 1
        elif c == "#":
            while i < len(s) and s[i] != "\n":
                i += 1
        elif c == '"':
            t, i = _testo(s, i, riga, inizio)
            uscita.append(t)
        elif c.isdigit() and c.isascii():
            f = i
            while f < len(s) and s[f].isdigit():
                f += 1
            if f + 1 < len(s) and s[f] == "." and s[f + 1].isdigit():
                f += 1
                while f < len(s) and s[f].isdigit():
                    f += 1
            parola = s[i:f]
            if f < len(s) and (s[f].isalpha() or s[f] == "_"):
                raise ErroreSintassi(f"«{parola}{s[f]}…»: un nome non può cominciare con una cifra", riga, col)
            if not parola.isascii() or len(parola) > 20:
                raise ErroreSintassi(f"Numero non valido: {parola[:30]}", riga, col)
            uscita.append(Simbolo(NUMERO, float(parola) if "." in parola else int(parola), riga, col))
            i = f
        elif c.isalpha() or c == "_":
            f = i
            while f < len(s) and (s[f].isalnum() or s[f] == "_"):
                f += 1
            uscita.append(Simbolo(NOME, s[i:f], riga, col))
            i = f
        elif s[i:i + 2] in _DOPPI:
            uscita.append(Simbolo(SIMBOLO, s[i:i + 2], riga, col))
            i += 2
        elif c in _SINGOLI:
            t = Simbolo(SIMBOLO, c, riga, col)
            if c in _APERTE:
                aperte.append(t)
            elif c in ")]}":
                if not aperte:
                    raise ErroreSintassi(f"«{c}» chiude una parentesi mai aperta", riga, col)
                a = aperte.pop()
                if _APERTE[a.valore] != c:
                    raise ErroreSintassi(f"«{c}» non chiude «{a.valore}» aperta alla riga {a.riga}, colonna {a.colonna}", riga, col)
            uscita.append(t)
            i += 1
        elif c in "“”„«»'‘’":
            raise ErroreSintassi(f"«{c}»: i testi vanno tra virgolette doppie semplici (\")", riga, col)
        else:
            raise ErroreSintassi(f"Carattere non previsto: «{c}»" + (" (uguale si scrive «=»)" if c == "!" else ""), riga, col)
    if aperte:
        a = aperte[-1]
        raise ErroreSintassi(f"La parentesi «{a.valore}» non è mai chiusa", a.riga, a.colonna)
    if uscita and uscita[-1].tipo != A_CAPO:
        uscita.append(Simbolo(A_CAPO, None, riga, i - inizio + 1))
    uscita.append(Simbolo(FINE, None, riga, i - inizio + 1))
    return uscita
