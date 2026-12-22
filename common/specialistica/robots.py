"""robots.txt dei siti da cui l'assistente specialistico scarica (22/12/2026).

Vale per i testi presi da un indirizzo (indicizza.py), per gli originali dell'archivio e per i raccoglitori: se
il sito esclude i programmi automatici da una pagina, AURA non la scarica e lascia solo il collegamento. Si
rispettano anche la pausa tra le richieste (`Crawl-delay`) e l'orario (`Visit-time`, in UTC). Normattiva ed
EUR-Lex/CELLAR non passano di qui: si usano i loro servizi per programmi. Un robots.txt assente o illeggibile
non vieta nulla."""

from __future__ import annotations

import asyncio
import re
import time
import urllib.robotparser
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

AGENTE = "AURA-assistente-specialistico"
PAUSA_MASSIMA = 60.0  # secondi: oltre, si considera comunque un minuto
DURATA = 12 * 3600  # si rilegge dopo mezza giornata
_ORARIO = re.compile(r"^\s*visit-time\s*:\s*(\d{4})\s*-\s*(\d{4})", re.IGNORECASE | re.MULTILINE)


class VietatoDaRobots(ValueError):
    """Il sito esclude i programmi automatici da questa pagina."""


@dataclass
class _Sito:
    regole: urllib.robotparser.RobotFileParser
    pausa: float
    orario: tuple[int, int] | None
    letto: float
    ultima: float = 0.0


class Robots:
    def __init__(self, scarica: Callable[[str], Awaitable[tuple[int, str, str]]]):
        """`scarica(url)` restituisce (stato, tipo del contenuto, testo)."""
        self._scarica = scarica
        self._siti: dict[str, _Sito] = {}

    async def _sito(self, base: str) -> _Sito:
        s = self._siti.get(base)
        if s is not None and time.monotonic() - s.letto < DURATA:
            return s
        testo = ""
        try:
            stato, tipo, corpo = await self._scarica(f"{base}/robots.txt")
            if stato == 200 and "html" not in tipo and "<html" not in corpo[:500].lower():
                testo = corpo
        except Exception:  # noqa: BLE001 - robots.txt non raggiungibile: nessun divieto dichiarato
            testo = ""
        regole = urllib.robotparser.RobotFileParser()
        regole.parse(testo.splitlines())
        m = _ORARIO.search(testo)
        s = _Sito(regole, min(float(regole.crawl_delay(AGENTE) or 0), PAUSA_MASSIMA),
                  (int(m[1]), int(m[2])) if m else None, time.monotonic())  # fmt: skip
        self._siti[base] = s
        return s

    async def attendi(self, url: str, adesso: datetime | None = None) -> None:
        """Solleva VietatoDaRobots o aspetta la pausa chiesta dal sito prima della richiesta."""
        p = urlsplit(url)
        s = await self._sito(f"{p.scheme}://{p.netloc}")
        if not s.regole.can_fetch(AGENTE, url):
            raise VietatoDaRobots(f"{p.hostname} esclude i programmi automatici da questa pagina (robots.txt): "
                                  "il testo si apre solo dal collegamento")  # fmt: skip
        if s.orario:
            ora = adesso or datetime.now(UTC)
            inizio, fine = s.orario
            corrente = ora.hour * 100 + ora.minute
            if not (inizio <= corrente <= fine if inizio <= fine else corrente >= inizio or corrente <= fine):
                raise VietatoDaRobots(f"{p.hostname} ammette i programmi automatici solo dalle {inizio:04d} alle "
                                      f"{fine:04d} UTC (robots.txt)")  # fmt: skip
        if s.pausa and s.ultima:
            await asyncio.sleep(max(0.0, s.ultima + s.pausa - time.monotonic()))
        s.ultima = time.monotonic()
