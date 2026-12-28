"""Controllo periodico del modello di IA interno (22/12/2026).

Se il modello si ferma, AURA continua a lavorare senza IA e nessuno se ne accorge. Ogni 5 minuti il worker chiede al
modello interno una risposta di una parola; se non risponde da più di MODELLO_AVVISO_MINUTI (60; 0 = spento) manda
un'e-mail ai destinatari «Modello di IA fermo» (senza scelte: gruppo Admin), la ripete ogni 24 ore finché il guasto dura
e ne manda una quando il modello torna.

Solo il modello INTERNO (LLM_PROVIDER ollama o openai_compatibile) e solo se è configurato (LLM_BASE_URL o LLM_MODEL): i
modelli esterni non si chiamano mai. La prova non passa dal registro dell'IA: non contiene dati e non è un'attività.
Lo stato sta in un file dell'archivio, così un riavvio del worker non azzera il tempo e non ripete l'e-mail.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from common import collegamenti
from common import destinatari_email as DE
from common import posta
from common.llm import PROVIDER_ESTERNI, LlmClient
from common.models import Ente

log = logging.getLogger("atti_worker.modello_ia")
TIPO = ORIGINE = "modello_fermo"
OGNI = timedelta(minutes=5)
RIPETI = timedelta(hours=24)
# senza controlli da più di così (worker spento) il tempo del guasto riparte: nel frattempo il modello poteva andare
INTERRUZIONE = timedelta(minutes=30)
FILE_STATO = ".modello_ia.json"
_CREDENZIALI = re.compile(r"://[^/@\s]+@")
_SEGRETI = re.compile(r"((?:key|token|password|secret)=)[^&\s]+", re.IGNORECASE)


def client_interno(llm: LlmClient | None, settings) -> LlmClient | None:
    """Il client del modello interno, None se non c'è o non è configurato."""
    if not (getattr(settings, "llm_base_url", None) or getattr(settings, "llm_model", None)):
        return None
    client = getattr(llm, "interno", llm)  # ClientInstradato (interno + esterno) oppure un client solo
    return client if client is not None and client.provider not in PROVIDER_ESTERNI else None


def _minuti() -> int:
    try:
        return max(0, int(os.environ.get("MODELLO_AVVISO_MINUTI", "") or 60))
    except ValueError:
        return 60


def _durata(d: timedelta) -> str:
    minuti = int(d.total_seconds() // 60)
    giorni, ore, minuti = minuti // 1440, minuti % 1440 // 60, minuti % 60
    parti = [(giorni, "giorno", "giorni"), (ore, "ora", "ore"), (minuti, "minuto", "minuti")]
    return " e ".join(f"{n} {uno if n == 1 else piu}" for n, uno, piu in parti if n) or "meno di un minuto"


def testo_fermo(modello: str, dal: datetime, adesso: datetime, errore: str, indirizzo: str | None) -> tuple[str, str]:
    dove = collegamenti.pagina(indirizzo, 'amministrazione', 'Configurazione', 'Stato dei servizi') or "AURA"
    return "AURA – il modello di IA interno non risponde", "\n".join([
        f"Il modello di IA interno ({modello}) non risponde da {_durata(adesso - dal)}, dalle {dal:%H:%M del %d/%m/%Y}.",
        "",
        "AURA funziona, ma senza IA: assistente, verifiche degli atti, analisi e proposte non rispondono o sono ridotte.",
        "",
        f"Ultimo errore: {errore}",
        "",
        "Che cosa controllare: che il server del modello sia acceso, che la scheda grafica sia riconosciuta e che i "
        "servizi del modello e del gateway siano avviati.",
        f"Stato dei servizi: {dove} (Amministrazione → Configurazione → Stato dei servizi).",
        "",
        "L'avviso si ripete ogni 24 ore finché il modello non risponde; quando torna arriva un'altra e-mail.",
    ])  # fmt: skip


def testo_tornato(modello: str, dal: datetime, adesso: datetime) -> tuple[str, str]:
    return "AURA – il modello di IA interno risponde di nuovo", (
        f"Il modello di IA interno ({modello}) risponde di nuovo dalle {adesso:%H:%M del %d/%m/%Y}.\n"
        f"Era fermo da {_durata(adesso - dal)}, dalle {dal:%H:%M del %d/%m/%Y}.")  # fmt: skip


class ControlloModello:
    def __init__(self, sessionmaker, llm: LlmClient | None, settings):
        self.sessionmaker = sessionmaker
        self.minuti = _minuti()
        self.client = client_interno(llm, settings) if self.minuti else None
        cartella = getattr(settings, "archivio_dir", None)
        self._file = Path(cartella) / FILE_STATO if cartella else None
        self._stato = self._leggi()
        self._prossimo = datetime.min
        self._task: asyncio.Task | None = None
        self._visto: bool | None = None  # ultimo esito scritto nel log
        if self.client is None:
            log.info("Controllo del modello di IA interno: spento (%s)",
                     "modello interno non configurato" if self.minuti else "MODELLO_AVVISO_MINUTI=0")  # fmt: skip
        else:
            log.info("Controllo del modello di IA interno (%s): e-mail se non risponde da più di %d minuti",
                     self.client.modello, self.minuti)  # fmt: skip

    # --- stato: {"dal", "visto", "avvisato"} in ISO; vuoto quando il modello risponde ---------------

    def _leggi(self) -> dict[str, datetime]:
        try:
            return {k: datetime.fromisoformat(v) for k, v in json.loads(self._file.read_text("utf-8")).items()}
        except (AttributeError, OSError, ValueError, TypeError):
            return {}

    def _scrivi(self, stato: dict[str, datetime]) -> None:
        self._stato = stato
        try:
            if self._file is not None and stato:
                self._file.write_text(json.dumps({k: v.isoformat() for k, v in stato.items()}), "utf-8")
            elif self._file is not None:
                self._file.unlink(missing_ok=True)
        except OSError as e:
            log.warning("Stato del controllo del modello non salvato: %s", e)

    # --- giro ---------------------------------------------------------------------------------------

    def manutenzione(self, adesso: datetime | None = None) -> None:
        """Ogni minuto dal worker: avvia la prova quando è l'ora, senza aspettarla."""
        adesso = adesso or datetime.now()
        if self.client is None or adesso < self._prossimo or (self._task is not None and not self._task.done()):
            return
        self._prossimo = adesso + OGNI
        self._task = asyncio.create_task(self._giro())

    async def _giro(self) -> None:
        try:
            await self.controlla()
        except Exception:
            log.exception("Errore nel controllo del modello di IA interno")

    async def ferma(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def prova(self) -> str | None:
        """None se il modello risponde, altrimenti l'errore (senza credenziali)."""
        try:
            await self.client._completa("Rispondi soltanto con la parola OK.",
                                        [{"role": "user", "content": "Prova di funzionamento: rispondi OK."}],
                                        formato=None, redazione=True)  # fmt: skip
        except Exception as e:  # noqa: BLE001 - qualunque errore vuol dire che non risponde
            testo = _SEGRETI.sub(r"\1***", _CREDENZIALI.sub("://***@", str(e) or type(e).__name__))
            return " ".join(testo.split())[:300]
        return None

    async def controlla(self, adesso: datetime | None = None) -> int:
        """Una prova; restituisce le e-mail accodate."""
        errore = await self.prova()
        adesso = adesso or datetime.now()
        if self._visto is not (errore is None):
            self._visto = errore is None
            if errore is None:
                log.info("Modello di IA interno (%s): risponde", self.client.modello)
            else:
                log.warning("Modello di IA interno (%s): non risponde: %s", self.client.modello, errore)
        s = self._stato
        if errore is None:
            inviate = 0
            if s.get("avvisato"):
                inviate = await self._invia(lambda _: testo_tornato(self.client.modello, s["dal"], adesso))
            if s:
                self._scrivi({})
            return inviate
        if not s.get("dal") or (not s.get("avvisato") and adesso - s.get("visto", s["dal"]) > INTERRUZIONE):
            s = {"dal": adesso}
        s = {**s, "visto": adesso}
        inviate = 0
        if adesso - s["dal"] > timedelta(minutes=self.minuti) and (
                not s.get("avvisato") or adesso - s["avvisato"] >= RIPETI):  # fmt: skip
            inviate = await self._invia(lambda i: testo_fermo(self.client.modello, s["dal"], adesso, errore, i))
            if inviate:
                s["avvisato"] = adesso
            else:  # si riprova al prossimo controllo
                log.error("Modello di IA interno fermo dalle %s, ma nessuna e-mail: controlla la posta in uscita e i "
                          "destinatari «Modello di IA fermo»", s["dal"].strftime("%H:%M del %d/%m/%Y"))  # fmt: skip
        self._scrivi(s)
        return inviate

    async def _invia(self, testo) -> int:
        inviate = 0
        async with self.sessionmaker() as db:
            for ente in (await db.scalars(select(Ente).where(Ente.attivo.is_(True)))).all():
                a = [u.email for u in await DE.destinatari(db, ente.id, TIPO)]
                inviate += posta.accoda(db, ente, a, *testo(await posta.indirizzo_app(db, ente)), origine=ORIGINE)
            await db.commit()
        return inviate
