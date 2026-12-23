# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 zornade (https://zornade.com) – visura-api
# Copyright (C) 2026 AURA, versione modificata
#
# Derivato da visura-api di zornade (https://github.com/zornade/visura-api), AGPL-3.0-only.
# AGPL §13: chi offre in rete una versione modificata deve renderne disponibile il sorgente.
"""Configurazione del servizio, letta dalle variabili d'ambiente.

Il servizio NON legge credenziali dei portali: l'accesso lo fa l'utente (accesso assistito).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


class ConfigurazioneNonValida(RuntimeError):
    pass


def _intero(nome: str, predefinito: int, minimo: int = 0) -> int:
    grezzo = os.getenv(nome, "").strip()
    if not grezzo:
        return predefinito
    try:
        valore = int(grezzo)
    except ValueError as e:
        raise ConfigurazioneNonValida(f"{nome} deve essere un numero intero") from e
    if valore < minimo:
        raise ConfigurazioneNonValida(f"{nome} deve essere almeno {minimo}")
    return valore


def _decimale(nome: str, predefinito: float) -> float:
    grezzo = os.getenv(nome, "").strip()
    if not grezzo:
        return predefinito
    try:
        return max(0.0, float(grezzo.replace(",", ".")))
    except ValueError as e:
        raise ConfigurazioneNonValida(f"{nome} deve essere un numero") from e


@dataclass
class Config:
    api_key: str
    sessioni_massime: int = 3
    inattivita_minuti: float = 30
    conserva_ore: float = 24
    log_level: str = "INFO"
    dati: Path = Path("/dati")
    # Percorso di un Chromium/Chrome diverso da quello di Playwright (facoltativo)
    chromium: str | None = None
    # Intervalli interni (secondi): i test li accorciano
    controllo_secondi: float = 2.0
    keepalive_secondi: float = 60.0
    pulizia_secondi: float = 600.0
    # Attese della pagina delle curve di e-distribuzione, misurate in produzione (skill load-curve): con attese più
    # brevi si scarica il mese precedente o nulla
    attesa_pagina: float = 3.0
    attesa_periodo: float = 14.0
    attesa_scarico: float = 4.5
    attesa_successivo: float = 7.5
    tempo_elemento: float = 20.0  # comparsa di un campo o di un collegamento
    tempo_file: float = 30.0  # arrivo del file dopo il clic
    # Solo per i test (non lette dall'ambiente)
    argomenti_browser: list[str] = field(default_factory=list)
    ignora_errori_https: bool = False

    @property
    def cartella_lavori(self) -> Path:
        return self.dati / "lavori"

    @property
    def cartella_raccolte(self) -> Path:
        return self.dati / "raccolte"

    @classmethod
    def da_ambiente(cls) -> "Config":
        chiave = os.getenv("API_KEY", "").strip()
        if not chiave:
            raise ConfigurazioneNonValida("API_KEY mancante: il servizio non parte senza chiave")
        if len(chiave) < 16:
            raise ConfigurazioneNonValida("API_KEY troppo corta (almeno 16 caratteri)")
        return cls(
            api_key=chiave,
            sessioni_massime=_intero("SESSIONI_MASSIME", 3, minimo=1),
            inattivita_minuti=_decimale("INATTIVITA_MINUTI", 30) or 30,
            conserva_ore=_decimale("CONSERVA_ORE", 24) or 24,
            log_level=(os.getenv("LOG_LEVEL", "INFO").strip() or "INFO").upper(),
            dati=Path(os.getenv("DATI_DIR", "/dati")),
            chromium=os.getenv("CHROMIUM_PATH", "").strip() or None,
        )
