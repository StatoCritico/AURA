"""Festività nazionali italiane e giorni lavorativi.

Calendario applicato (versione [VERSIONE]):
- fisse: 1 gennaio, 6 gennaio, 25 aprile, 1 maggio, 2 giugno, 15 agosto, 1 novembre, 8 dicembre,
  25 dicembre, 26 dicembre (legge 27 maggio 1949, n. 260 e successive modifiche; il 2 giugno è
  tornato festivo con la legge 20 novembre 2000, n. 336);
- mobile: lunedì dell'Angelo (Pasquetta), il giorno dopo Pasqua (calcolo gregoriano);
- dal 2026 il 4 ottobre, festa nazionale di San Francesco d'Assisi (legge 8 ottobre 2025, n. 151,
  in vigore per le festività dal 1° gennaio 2026);
- le domeniche;
- facoltativi: il santo patrono del comune (giorno e mese passati come parametro) e il sabato
  come giorno non lavorativo.

Il calendario rappresenta le regole di oggi: per date anteriori al 2001 non è verificato.
"""

from __future__ import annotations

from datetime import date, timedelta

VERSIONE = "festivita-2026.1"

FONTE_FISSE = ("Legge 27 maggio 1949, n. 260 e successive modifiche (2 giugno: legge 20 novembre 2000, n. 336)")
FONTE_4_OTTOBRE = "Legge 8 ottobre 2025, n. 151 (festa nazionale di San Francesco d'Assisi, dal 2026)"
ANNO_4_OTTOBRE = 2026

FISSE: dict[tuple[int, int], str] = {
    (1, 1): "Capodanno",
    (1, 6): "Epifania",
    (4, 25): "Festa della Liberazione",
    (5, 1): "Festa del lavoro",
    (6, 2): "Festa della Repubblica",
    (8, 15): "Assunzione (Ferragosto)",
    (11, 1): "Ognissanti",
    (12, 8): "Immacolata Concezione",
    (12, 25): "Natale",
    (12, 26): "Santo Stefano",
}


def pasqua(anno: int) -> date:
    """Domenica di Pasqua (calendario gregoriano, algoritmo di Meeus/Jones/Butcher)."""
    a = anno % 19
    b, c = divmod(anno, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    mese, giorno = divmod(h + l_ - 7 * m + 114, 31)
    return date(anno, mese, giorno + 1)


def festivita_anno(anno: int, patrono: tuple[int, int] | None = None) -> dict[date, str]:
    """Le festività dell'anno (senza le domeniche): data → nome."""
    uscita = {date(anno, m, g): nome for (m, g), nome in FISSE.items()}
    uscita[pasqua(anno) + timedelta(days=1)] = "Lunedì dell'Angelo (Pasquetta)"
    if anno >= ANNO_4_OTTOBRE:
        uscita[date(anno, 10, 4)] = "San Francesco d'Assisi"
    if patrono is not None:
        mese, giorno = patrono
        try:
            uscita.setdefault(date(anno, mese, giorno), "Santo patrono")
        except ValueError:
            pass  # 29 febbraio in un anno non bisestile
    return uscita


def nome_festivita(d: date, patrono: tuple[int, int] | None = None) -> str | None:
    """Nome della festività del giorno (domenica compresa), None se non è festivo."""
    nome = festivita_anno(d.year, patrono).get(d)
    if nome:
        return nome
    return "Domenica" if d.weekday() == 6 else None


def festivo(d: date, patrono: tuple[int, int] | None = None) -> bool:
    return nome_festivita(d, patrono) is not None


def lavorativo(d: date, sabato_lavorativo: bool = False, patrono: tuple[int, int] | None = None) -> bool:
    """Giorno lavorativo: non festivo e, se il sabato non è lavorativo, non sabato."""
    if festivo(d, patrono):
        return False
    return sabato_lavorativo or d.weekday() != 5


def leggi_patrono(valore: str | None) -> tuple[int, int] | None:
    """Patrono scritto «GG/MM» o «MM-GG» (es. «24/06» o «06-24»); None se vuoto."""
    if not valore or not str(valore).strip():
        return None
    testo = str(valore).strip()
    try:
        if "/" in testo:
            giorno, mese = (int(x) for x in testo.split("/", 1))
        elif "-" in testo:
            mese, giorno = (int(x) for x in testo.split("-", 1))
        else:
            raise ValueError
        date(2024, mese, giorno)  # anno bisestile: il 29/02 è ammesso
    except ValueError as e:
        raise ValueError(f"Santo patrono non valido: «{testo}» (scrivere GG/MM, es. 24/06)") from e
    return mese, giorno
