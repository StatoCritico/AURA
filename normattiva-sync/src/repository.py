"""Accesso al database per il job di aggiornamento normative.

SQL portabile (MySQL 8 in produzione, SQLite nei test di normattiva-sync/tests). Ogni nuovo testo
di un articolo già in libreria si registra anche in `norme_modifiche` (testo precedente e nuovo),
nella stessa transazione: a fine giro common/monitoraggio/avvisi.py avvisa chi cita l'articolo
(progettazione/aura_monitoraggio.md).
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from common.monitoraggio.avvisi import testo_struttura
from common.normattiva import TestoArticolo

log = logging.getLogger("normattiva_sync")


@dataclass(frozen=True)
class ArticoloMonitorato:
    urn_atto: str
    articolo: str


@dataclass(frozen=True)
class VersioneSalvata:
    vigenza_inizio: date | None
    hash_testo: str
    testo: str | None = None  # testo normalizzato dei commi (differenze negli avvisi)


class Repository(Protocol):
    async def ultima_sincronizzazione_ok(self) -> datetime | None: ...

    async def articoli_monitorati(self) -> list[ArticoloMonitorato]: ...

    async def articoli_senza_versione(self) -> list[ArticoloMonitorato]: ...

    async def versione_corrente(self, art: ArticoloMonitorato) -> VersioneSalvata | None: ...

    async def salva_versione(
        self, art: ArticoloMonitorato, testo: TestoArticolo, precedente: VersioneSalvata | None = None
    ) -> None: ...

    async def registra_esecuzione(
        self,
        da: datetime,
        a: datetime,
        atti_modificati: int,
        articoli_aggiornati: int,
        esito: str,
        dettaglio: str | None,
    ) -> None: ...


def _come_data(valore: Any) -> date | None:
    """DATE letta con SQL testuale: SQLite la restituisce come stringa."""
    if valore is None or isinstance(valore, date):
        return valore
    return date.fromisoformat(str(valore)[:10])


def _come_istante(valore: Any) -> datetime | None:
    if valore is None or isinstance(valore, datetime):
        return valore
    return datetime.fromisoformat(str(valore))


def _testo_salvato(struttura: Any) -> str | None:
    if struttura is None:
        return None
    if isinstance(struttura, str | bytes):
        struttura = json.loads(struttura)
    return testo_struttura(struttura)


# Articoli da tenere aggiornati: quelli già scaricati e quelli citati nella libreria riferimenti
# (più gli articoli collegati ai temi sorvegliati, _SQL_TEMI).
# Le norme inserite manualmente (URN "urn:nir:locale:...") non sono su Normattiva
_SQL_MONITORATI = """
SELECT DISTINCT urn_atto, articolo FROM norme_articoli_versioni
WHERE urn_atto NOT LIKE 'urn:nir:locale:%'
UNION
SELECT DISTINCT urn_atto, articolo FROM riferimenti
WHERE urn_atto NOT LIKE 'urn:nir:locale:%'
"""

_SQL_SENZA_VERSIONE = """
SELECT DISTINCT r.urn_atto, r.articolo
FROM riferimenti r
LEFT JOIN norme_articoli_versioni v ON v.urn_atto = r.urn_atto AND v.articolo = r.articolo
WHERE v.id IS NULL AND r.urn_atto NOT LIKE 'urn:nir:locale:%'
"""

# Articoli collegati ai temi sorvegliati (0090): si leggono a parte, così un database senza la
# tabella (migrazione non ancora applicata) non ferma l'aggiornamento. Quelli mai scaricati si
# scaricano al primo giro (e da lì si confrontano), come i riferimenti della libreria.
_SQL_TEMI = """
SELECT DISTINCT urn_atto, articolo FROM temi_norme
WHERE articolo IS NOT NULL AND urn_atto NOT LIKE 'urn:nir:locale:%'
"""

_SQL_TEMI_SENZA_VERSIONE = """
SELECT DISTINCT t.urn_atto, t.articolo
FROM temi_norme t
LEFT JOIN norme_articoli_versioni v ON v.urn_atto = t.urn_atto AND v.articolo = t.articolo
WHERE t.articolo IS NOT NULL AND v.id IS NULL AND t.urn_atto NOT LIKE 'urn:nir:locale:%'
"""


class MySqlRepository:
    def __init__(self, engine: AsyncEngine):
        self._engine = engine

    async def ultima_sincronizzazione_ok(self) -> datetime | None:
        async with self._engine.connect() as conn:
            r = await conn.execute(
                text("SELECT MAX(intervallo_a) FROM normattiva_sync WHERE esito = 'OK'")
            )
            return _come_istante(r.scalar())

    async def _articoli(self, sql: str, sql_temi: str) -> list[ArticoloMonitorato]:
        async with self._engine.connect() as conn:
            r = await conn.execute(text(sql))
            articoli = {ArticoloMonitorato(u, a) for u, a in r.all()}
        try:
            async with self._engine.connect() as conn:
                r = await conn.execute(text(sql_temi))
                articoli |= {ArticoloMonitorato(u, a) for u, a in r.all()}
        except DBAPIError:
            log.warning("Articoli dei temi sorvegliati non leggibili (migrazione 0090 non applicata?)")
        return sorted(articoli, key=lambda x: (x.urn_atto, x.articolo))

    async def articoli_monitorati(self) -> list[ArticoloMonitorato]:
        return await self._articoli(_SQL_MONITORATI, _SQL_TEMI)

    async def articoli_senza_versione(self) -> list[ArticoloMonitorato]:
        return await self._articoli(_SQL_SENZA_VERSIONE, _SQL_TEMI_SENZA_VERSIONE)

    async def versione_corrente(self, art: ArticoloMonitorato) -> VersioneSalvata | None:
        async with self._engine.connect() as conn:
            r = await conn.execute(
                text(
                    "SELECT vigenza_inizio, hash_testo, struttura_json FROM norme_articoli_versioni "
                    "WHERE urn_atto = :u AND articolo = :a AND vigenza_fine IS NULL "
                    "ORDER BY vigenza_inizio DESC LIMIT 1"
                ),
                {"u": art.urn_atto, "a": art.articolo},
            )
            riga = r.first()
            if not riga:
                return None
            return VersioneSalvata(_come_data(riga[0]), riga[1], _testo_salvato(riga[2]))

    async def salva_versione(
        self, art: ArticoloMonitorato, testo: TestoArticolo, precedente: VersioneSalvata | None = None
    ) -> None:
        """Salva la versione (nuova, o con la stessa data di vigenza e il testo corretto) e, se
        c'era un testo precedente, registra la modifica per gli avvisi."""
        a = testo.articolo
        parametri = {
            "u": art.urn_atto,
            "a": art.articolo,
            "rubrica": a.rubrica,
            "inizio": testo.vigenza_inizio,
            "fine": testo.vigenza_fine,
            "struttura": json.dumps(a.to_dict(), ensure_ascii=False),
            "html": testo.html,
            "hash": a.hash(),
            "rinvii": json.dumps(a.rinvii),
        }
        async with self._engine.begin() as conn:
            # chiude la versione precedente ancora aperta
            if testo.vigenza_inizio:
                await conn.execute(
                    text(
                        "UPDATE norme_articoli_versioni SET vigenza_fine = :fine_prec "
                        "WHERE urn_atto = :u AND articolo = :a AND vigenza_fine IS NULL "
                        "AND (vigenza_inizio IS NULL OR vigenza_inizio < :inizio)"
                    ),
                    {
                        "u": art.urn_atto,
                        "a": art.articolo,
                        "inizio": testo.vigenza_inizio,
                        "fine_prec": testo.vigenza_inizio - timedelta(days=1),
                    },
                )
            # stessa data di vigenza: si aggiorna la riga (chiave uq_articolo_versione), come faceva
            # ON DUPLICATE KEY UPDATE; con la data vuota MySQL non vede doppioni e si inserisce
            esistente = None
            if testo.vigenza_inizio:
                esistente = (
                    await conn.execute(
                        text(
                            "SELECT id FROM norme_articoli_versioni "
                            "WHERE urn_atto = :u AND articolo = :a AND vigenza_inizio = :inizio"
                        ),
                        {"u": art.urn_atto, "a": art.articolo, "inizio": testo.vigenza_inizio},
                    )
                ).scalar()
            if esistente is not None:
                await conn.execute(
                    text(
                        "UPDATE norme_articoli_versioni SET rubrica = :rubrica, vigenza_fine = :fine, "
                        " struttura_json = :struttura, testo_html = :html, hash_testo = :hash, "
                        " rinvii_json = :rinvii, scaricato_il = CURRENT_TIMESTAMP WHERE id = :id"
                    ),
                    parametri | {"id": esistente},
                )
            else:
                await conn.execute(
                    text(
                        "INSERT INTO norme_articoli_versioni "
                        "(urn_atto, articolo, rubrica, vigenza_inizio, vigenza_fine, "
                        " struttura_json, testo_html, hash_testo, rinvii_json) "
                        "VALUES (:u, :a, :rubrica, :inizio, :fine, :struttura, :html, :hash, :rinvii)"
                    ),
                    parametri,
                )
            if precedente is not None:
                await conn.execute(
                    text(
                        "INSERT INTO norme_modifiche "
                        "(urn_atto, articolo, rubrica, vigenza_inizio, vigenza_precedente, "
                        " testo_prima, testo_dopo) "
                        "VALUES (:u, :a, :rubrica, :inizio, :prec, :prima, :dopo)"
                    ),
                    {
                        "u": art.urn_atto,
                        "a": art.articolo,
                        "rubrica": a.rubrica,
                        "inizio": testo.vigenza_inizio,
                        "prec": precedente.vigenza_inizio,
                        "prima": precedente.testo,
                        "dopo": a.testo(),
                    },
                )

    async def registra_esecuzione(
        self,
        da: datetime,
        a: datetime,
        atti_modificati: int,
        articoli_aggiornati: int,
        esito: str,
        dettaglio: str | None,
    ) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO normattiva_sync "
                    "(intervallo_da, intervallo_a, atti_modificati, articoli_aggiornati, "
                    " esito, dettaglio) VALUES (:da, :a, :m, :ag, :esito, :det)"
                ),
                {
                    "da": da,
                    "a": a,
                    "m": atti_modificati,
                    "ag": articoli_aggiornati,
                    "esito": esito,
                    "det": dettaglio,
                },
            )
