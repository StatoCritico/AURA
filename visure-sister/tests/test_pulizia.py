# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AUSL della Romagna – AURA
import asyncio
import os
import time

from src.lavori import GestoreLavori, Lavoro
from src.sessioni import GestoreSessioni


def test_pulizia(config):
    config.conserva_ore = 1
    sessioni = GestoreSessioni(config)
    lavori = GestoreLavori(config, sessioni)
    radice = config.cartella_lavori
    radice.mkdir(parents=True)

    def lavoro(nome, stato, eta_ore):
        cartella = radice / nome
        cartella.mkdir()
        (cartella / "0001_attuale_pdf.pdf").write_bytes(b"%PDF")
        lv = Lavoro(id=nome, sessione_id="s", canale="sister", riferimento=None, elementi=[], documenti=[],
                    pausa=0, cartella=cartella, stato=stato)
        lv.creato_il = time.time() - eta_ore * 3600
        lv.concluso_il = lv.creato_il if stato != "in_corso" else None
        lavori.lavori[nome] = lv
        return cartella

    vecchio = lavoro("vecchio", "completato", 2)
    recente = lavoro("recente", "completato", 0.5)
    in_corso = lavoro("in_corso", "in_corso", 5)
    orfana = radice / "orfana"
    orfana.mkdir()
    os.utime(orfana, (time.time() - 7200, time.time() - 7200))
    nuova_orfana = radice / "nuova"
    nuova_orfana.mkdir()

    tolti = asyncio.run(lavori.pulisci())
    assert tolti == 2
    assert not vecchio.exists() and not orfana.exists()
    assert recente.exists() and in_corso.exists() and nuova_orfana.exists()
    assert set(lavori.lavori) == {"recente", "in_corso"}
