"""Tutte le tabelle dei registri della manutenzione, raccolte dai moduli del pacchetto (nome -> Tabella)."""

from __future__ import annotations

from common.manutenzione import (
    acqua,
    autorizzazioni,
    cabine_depositi,
    criter,
    documenti,
    emissioni,
    fgas,
    inail,
    locali_medici,
    nuovi_impianti,
    referenti,
    registro_eventi,
    scarichi,
    tecnici,
)
from common.manutenzione.base import Tabella

_MODULI = (autorizzazioni, inail, criter, fgas, emissioni, scarichi, cabine_depositi, locali_medici,
           acqua, registro_eventi, referenti, tecnici, nuovi_impianti, documenti)  # fmt: skip
REGISTRI: dict[str, Tabella] = {t.nome: t for m in _MODULI for t in m.TABELLE}
