# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 zornade (https://zornade.com) – visura-api
# Copyright (C) 2026 AUSL della Romagna – AURA, versione modificata
#
# Derivato da visura-api di zornade (https://github.com/zornade/visura-api), AGPL-3.0-only.
# AGPL §13: chi offre in rete una versione modificata deve renderne disponibile il sorgente.
"""Configurazione del servizio, letta dalle variabili d'ambiente.

Il servizio NON legge credenziali dell'Agenzia (niente ADE_USERNAME, SPID_PASSWORD...):
l'accesso lo fa l'utente con il proprio SPID o la propria CIE (accesso assistito).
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
    sessioni_massime: int = 4
    inattivita_minuti: float = 30
    conserva_ore: float = 24
    pausa_secondi: float = 3
    log_level: str = "INFO"
    log_pages: bool = False
    # Consultazione personale: visura storica «analitica» (predefinita) o «sintetica»
    storica_personale: str = "analitica"
    dati: Path = Path("/dati")
    # Percorso di un Chromium/Chrome diverso da quello di Playwright (facoltativo)
    chromium: str | None = None
    # Intervalli interni (secondi): i test li accorciano
    controllo_secondi: float = 2.0
    keepalive_secondi: float = 60.0
    verifica_sessione_secondi: float = 300.0
    pulizia_secondi: float = 600.0
    attesa_documento_secondi: float = 60.0
    # Solo per i test (non lette dall'ambiente): argomenti in più per Chromium
    # (es. --host-resolver-rules verso il portale finto) e certificati non validi.
    argomenti_browser: list[str] = field(default_factory=list)
    ignora_errori_https: bool = False

    @property
    def cartella_lavori(self) -> Path:
        return self.dati / "lavori"

    @property
    def cartella_pagine(self) -> Path:
        return self.dati / "log" / "pages"

    @classmethod
    def da_ambiente(cls) -> "Config":
        chiave = os.getenv("API_KEY", "").strip()
        if not chiave:
            raise ConfigurazioneNonValida("API_KEY mancante: il servizio non parte senza chiave")
        if len(chiave) < 16:
            raise ConfigurazioneNonValida("API_KEY troppo corta (almeno 16 caratteri)")
        return cls(
            api_key=chiave,
            sessioni_massime=_intero("SESSIONI_MASSIME", 4, minimo=1),
            inattivita_minuti=_decimale("INATTIVITA_MINUTI", 30) or 30,
            conserva_ore=_decimale("CONSERVA_ORE", 24) or 24,
            pausa_secondi=_decimale("PAUSA_SECONDI", 3),
            log_level=(os.getenv("LOG_LEVEL", "INFO").strip() or "INFO").upper(),
            log_pages=os.getenv("LOG_PAGES", "0").strip() == "1",
            dati=Path(os.getenv("DATI_DIR", "/dati")),
            chromium=os.getenv("CHROMIUM_PATH", "").strip() or None,
            storica_personale=_variante_storica(),
        )


def _variante_storica() -> str:
    v = os.getenv("STORICA_PERSONALE", "analitica").strip().lower() or "analitica"
    if v not in ("analitica", "sintetica"):
        raise ConfigurazioneNonValida("STORICA_PERSONALE deve essere analitica o sintetica")
    return v
