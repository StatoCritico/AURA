"""Scadenza di un termine a giorni naturali o lavorativi (calcolo di supporto, senza LLM).

Regole applicate (versione [VERSIONE]):
1. il giorno iniziale non si conta (art. 2963, secondo comma, c.c.; art. 155, primo comma, c.p.c.):
   il primo giorno contato è quello dopo `data_inizio`;
2. giorni «naturali»: si contano tutti i giorni del calendario; giorni «lavorativi»: si contano solo
   i giorni lavorativi (niente domeniche, festività nazionali, patrono se indicato e, se il sabato
   non è lavorativo, i sabati);
3. con `regola_scadenza_festiva` un termine a giorni naturali che scade in un giorno non lavorativo
   è prorogato al primo giorno lavorativo seguente (art. 2963, terzo comma, c.c.; per il sabato,
   quando non è lavorativo, come l'art. 155, quinto comma, c.p.c.). Un termine a giorni lavorativi
   scade sempre in un giorno lavorativo;
4. sospensione feriale (1-31 agosto, legge 7 ottobre 1969, n. 742) SOLO se chiesta con il parametro:
   i giorni di agosto non si contano. Nessun'altra regola dei termini processuali.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Literal

from common.calcoli import ErroreCalcolo, parametro, risultato
from common.calcoli import festivita as F

VERSIONE = f"termini-1.0 ({F.VERSIONE})"
MAX_GIORNI = 3650
MAX_FESTIVITA_ELENCATE = 60

FONTE_GIORNO_INIZIALE = "Art. 2963, secondo comma, c.c.; art. 155, primo comma, c.p.c."
FONTE_PROROGA = "Art. 2963, terzo comma, c.c.; art. 155, quarto e quinto comma, c.p.c."
FONTE_SOSPENSIONE = "Legge 7 ottobre 1969, n. 742 (solo se chiesta con il parametro)"


def _sospeso(d: date, sospensione_feriale: bool) -> bool:
    return sospensione_feriale and d.month == 8


def calcola_termine(
    data_inizio: date,
    giorni: int,
    tipo: Literal["naturali", "lavorativi"] = "naturali",
    regola_scadenza_festiva: bool = True,
    sabato_lavorativo: bool = False,
    patrono: str | None = None,
    sospensione_feriale: bool = False,
) -> dict:
    if tipo not in ("naturali", "lavorativi"):
        raise ErroreCalcolo("Il tipo di termine è «naturali» o «lavorativi»")
    if not isinstance(giorni, int) or isinstance(giorni, bool) or not 1 <= giorni <= MAX_GIORNI:
        raise ErroreCalcolo(f"I giorni vanno da 1 a {MAX_GIORNI} (i termini a ritroso non sono gestiti)")
    try:
        festa_patrono = F.leggi_patrono(patrono)
    except ValueError as e:
        raise ErroreCalcolo(str(e)) from e

    def lav(d: date) -> bool:
        return F.lavorativo(d, sabato_lavorativo, festa_patrono)

    contati, sospesi, giorno = 0, 0, data_inizio
    incontrate: list[dict] = []
    while contati < giorni:
        giorno += timedelta(days=1)
        if nome := F.nome_festivita(giorno, festa_patrono):
            if nome != "Domenica" and len(incontrate) < MAX_FESTIVITA_ELENCATE:
                incontrate.append({"data": giorno.isoformat(), "nome": nome})
        if _sospeso(giorno, sospensione_feriale):
            sospesi += 1
            continue
        if tipo == "lavorativi" and not lav(giorno):
            continue
        contati += 1
    teorica = giorno
    rinvio: list[dict] = []
    if tipo == "naturali" and regola_scadenza_festiva:
        while not lav(giorno):
            rinvio.append({"data": giorno.isoformat(),
                           "motivo": F.nome_festivita(giorno, festa_patrono) or "Sabato non lavorativo"})
            giorno += timedelta(days=1)

    if tipo == "naturali":
        formula = (f"scadenza = data_inizio + {giorni} giorni di calendario (giorno iniziale escluso)"
                   + (", senza i giorni dal 1 al 31 agosto" if sospensione_feriale else "")
                   + ("; se cade in un giorno non lavorativo, primo giorno lavorativo seguente"
                      if regola_scadenza_festiva else "; nessuna proroga"))
    else:
        formula = (f"scadenza = {giorni}° giorno lavorativo dopo data_inizio (giorno iniziale escluso)"
                   + (", senza i giorni dal 1 al 31 agosto" if sospensione_feriale else ""))
    parametri = [
        parametro("data_inizio", data_inizio.isoformat(), "indicata da chi chiede il calcolo"),
        parametro("giorni", giorni, "indicato da chi chiede il calcolo"),
        parametro("tipo", tipo, "indicato da chi chiede il calcolo"),
        parametro("giorno_iniziale_escluso", True, FONTE_GIORNO_INIZIALE),
        parametro("regola_scadenza_festiva", regola_scadenza_festiva, FONTE_PROROGA),
        parametro("sabato_lavorativo", sabato_lavorativo, "parametro (predefinito: il sabato non è lavorativo)"),
        parametro("festivita_nazionali", f"{F.VERSIONE}: 1/1, 6/1, Pasquetta, 25/4, 1/5, 2/6, 15/8, 1/11, 8/12, "
                                         "25/12, 26/12, domeniche; dal 2026 il 4/10",
                  f"{F.FONTE_FISSE}; {F.FONTE_4_OTTOBRE}"),
        parametro("santo_patrono", f"{festa_patrono[1]:02d}/{festa_patrono[0]:02d}" if festa_patrono else None,
                  "parametro facoltativo (festività locale)"),
        parametro("sospensione_feriale", sospensione_feriale, FONTE_SOSPENSIONE),
    ]
    altre = []
    if data_inizio.year < 2001:
        altre.append("Data anteriore al 2001: il calendario delle festività applicato è quello di oggi.")
    return risultato(
        giorno.isoformat(), formula, parametri, VERSIONE,
        dettagli={
            "data_scadenza": giorno.isoformat(),
            "giorno_settimana": ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato",
                                 "domenica")[giorno.weekday()],
            "scadenza_senza_proroga": teorica.isoformat(),
            "proroga_applicata": bool(rinvio),
            "giorni_saltati_per_proroga": rinvio,
            "giorni_sospesi_agosto": sospesi,
            "festivita_nel_periodo": incontrate,
        },
        avvertenze=altre or None,
    )
