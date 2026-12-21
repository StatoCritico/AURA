# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 zornade (https://zornade.com) – visura-api
# Copyright (C) 2026 AUSL della Romagna – AURA, versione modificata
#
# Derivato da visura-api di zornade (https://github.com/zornade/visura-api), AGPL-3.0-only:
# avvio di Chromium, keep-alive, chiusura delle sessioni SISTER rimaste aperte e logout.
# Modifiche: una sessione (contesto del browser) per utente con ACCESSO ASSISTITO al posto
# del login automatico con credenziali; schermate e comandi inoltrati dall'interfaccia.
# AGPL §13: chi offre in rete una versione modificata deve renderne disponibile il sorgente.
"""Browser, sessioni per utente, schermo, input e stati.

Regola: i comandi di /input (che possono contenere codice fiscale, password, OTP) non finiscono
MAI nei log, né direttamente né dentro i messaggi delle eccezioni registrate.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import portale, tendine
from .config import Config

log = logging.getLogger("visure.sessioni")

LARGHEZZA, ALTEZZA = 1280, 800

STATI_ATTIVI = ("accesso", "pronta", "occupata")
STATI_FINALI = ("scaduta", "chiusa", "errore")

TASTI_AMMESSI = frozenset({
    "Enter", "Tab", "Shift+Tab", "Backspace", "Delete", "Escape", "Space",
    "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown",
})
TESTO_MASSIMO = 500


class ErroreSessione(Exception):
    """Errore da riportare al chiamante con un codice HTTP."""

    def __init__(self, codice: int, messaggio: str):
        super().__init__(messaggio)
        self.codice = codice
        self.messaggio = messaggio


def _adesso() -> float:
    return time.time()


def _iso(t: float | None) -> str | None:
    if t is None:
        return None
    return datetime.fromtimestamp(t, tz=timezone.utc).isoformat(timespec="seconds")


@dataclass
class Comando:
    """Comando di input già validato. __repr__ non mostra mai il testo."""

    tipo: str
    x: float = 0
    y: float = 0
    dy: float = 0
    testo: str = field(default="", repr=False)
    tasto: str = ""

    def __repr__(self) -> str:  # pragma: no cover - difesa in profondità
        return f"Comando(tipo={self.tipo!r})"


def valida_comando(corpo) -> Comando:
    """Valida il corpo di /input. I messaggi di errore non riportano MAI i valori ricevuti."""
    if not isinstance(corpo, dict):
        raise ErroreSessione(422, "corpo non valido: atteso un oggetto JSON")
    tipo = corpo.get("tipo")
    if tipo in ("clic", "doppio_clic", "rotella"):
        try:
            x = float(corpo.get("x"))
            y = float(corpo.get("y"))
        except (TypeError, ValueError):
            raise ErroreSessione(422, "x e y devono essere numeri") from None
        if not (0 <= x < LARGHEZZA and 0 <= y < ALTEZZA):
            raise ErroreSessione(422, f"x e y fuori dalla pagina {LARGHEZZA}×{ALTEZZA}")
        dy = 0.0
        if tipo == "rotella":
            try:
                dy = float(corpo.get("dy", 0))
            except (TypeError, ValueError):
                raise ErroreSessione(422, "dy deve essere un numero") from None
            dy = max(-5000.0, min(5000.0, dy))
        return Comando(tipo=tipo, x=x, y=y, dy=dy)
    if tipo == "testo":
        testo = corpo.get("testo")
        if not isinstance(testo, str) or not testo:
            raise ErroreSessione(422, "testo mancante")
        if len(testo) > TESTO_MASSIMO:
            raise ErroreSessione(422, f"testo troppo lungo (massimo {TESTO_MASSIMO} caratteri)")
        return Comando(tipo="testo", testo=testo)
    if tipo == "tasto":
        tasto = corpo.get("tasto")
        if not isinstance(tasto, str) or tasto not in TASTI_AMMESSI:
            raise ErroreSessione(422, "tasto non ammesso; ammessi: " + ", ".join(sorted(TASTI_AMMESSI)))
        return Comando(tipo="tasto", tasto=tasto)
    if tipo in ("indietro", "ricarica"):
        return Comando(tipo=tipo)
    raise ErroreSessione(422, "tipo non valido: clic, doppio_clic, testo, tasto, rotella, indietro, ricarica")


_CF = r"(\d{11}|[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z])"
_PER_CONTO_DI = (
    re.compile(r"operando per conto di\s+(.{3,150}?)\s+" + _CF + r"\b", re.S),
    re.compile(r"Utenza di lavoro:\s*(.{3,150}?)\s+" + _CF + r"\b", re.S),
)


def per_conto_di(testo: str) -> dict | None:
    """Ente (o persona) per cui l'utente opera nell'area riservata: «Stai operando per conto di NOME CF» o «Utenza di
    lavoro: NOME CF - …» (visti il 21/12/2026 per un incaricato di un ente). None se la pagina non lo dice."""
    for r in _PER_CONTO_DI:
        m = r.search(testo or "")
        if m:
            return {"nome": re.sub(r"\s+", " ", m.group(1)).strip()[:150], "codice_fiscale": m.group(2)}
    return None


def stato_pagina(url: str, testo: str, canale: str) -> str:
    """Classifica la pagina: 'pronta', 'in_sessione' (SISTER già aperto altrove),
    'scaduta' (la pagina dice che la sessione non vale più) o 'altro'. Funzione pura."""
    t = (testo or "").lower()
    if canale == "sister" and (
        re.search(portale.URL_UTENTE_IN_SESSIONE, url or "")
        or any(s.lower() in t for s in portale.TESTI_UTENTE_IN_SESSIONE)
    ):
        return "in_sessione"
    if any(s.lower() in t for s in portale.TESTI_SESSIONE_SCADUTA):
        return "scaduta"
    if canale == "sister":
        regola, testi = portale.PRONTA_SISTER_URL, portale.PRONTA_SISTER_TESTI
    else:
        regola, testi = portale.PRONTA_PERSONALE_URL, portale.PRONTA_PERSONALE_TESTI
    if re.search(regola, url or "") and (not testi or any(s.lower() in t for s in testi)):
        return "pronta"
    if re.search(portale.URL_SESSIONE_SCADUTA, url or ""):
        return "uscita"
    return "altro"


@dataclass
class Sessione:
    id: str
    utente: str
    canale: str
    stato: str = "accesso"
    messaggio: str = "Entra con il tuo SPID o la tua CIE come faresti sul sito dell'Agenzia."
    aperta_il: float = field(default_factory=_adesso)
    ultima_attivita: float = field(default_factory=_adesso)
    chiusa_il: float | None = None
    pagina_descritta: str = ""
    # oggetti del browser
    contesto: object = None
    pagina: object = None
    cdp: object = None
    # schermo
    schermata: bytes | None = None
    impronta_schermata: str = ""
    n_schermo: int = 0
    condizione: asyncio.Condition = field(default_factory=asyncio.Condition)
    # lavori
    coda: asyncio.Queue = field(default_factory=asyncio.Queue)
    esecutore: asyncio.Task | None = None
    lavoro_corrente: str | None = None
    # interni
    blocco: asyncio.Lock = field(default_factory=asyncio.Lock)
    chiusure_sister: int = 0
    ultimo_keepalive: float = field(default_factory=_adesso)
    ultima_verifica: float = field(default_factory=_adesso)
    era_pronta: bool = False
    # 21/12/2026: utenza di lavoro dell'area riservata («Stai operando per conto di …»): l'ente per cui l'utente opera
    # come incaricato (nome e codice fiscale); None finché la pagina non la mostra
    per_conto_di: dict | None = None

    @property
    def attiva(self) -> bool:
        return self.stato in STATI_ATTIVI

    def tocca(self) -> None:
        self.ultima_attivita = _adesso()

    def descrivi(self, inattivita_minuti: float) -> dict:
        scade = self.ultima_attivita + inattivita_minuti * 60 if self.attiva else None
        return {
            "sessione_id": self.id,
            "utente": self.utente,
            "canale": self.canale,
            "stato": self.stato,
            "pagina": self.pagina_descritta,
            "messaggio": self.messaggio,
            "aperta_il": _iso(self.aperta_il),
            "ultima_attivita": _iso(self.ultima_attivita),
            "scade_il": _iso(scade),
            "lavoro_corrente": self.lavoro_corrente,
            "per_conto_di": self.per_conto_di,
        }


class GestoreSessioni:
    def __init__(self, config: Config):
        self.config = config
        self.sessioni: dict[str, Sessione] = {}
        self._playwright = None
        self.browser = None
        self.agente_utente: str | None = None
        self._sorvegliante: asyncio.Task | None = None
        self._apertura = asyncio.Lock()
        # richiamo impostato da lavori.py per chiudere i lavori di una sessione che finisce
        self.alla_chiusura = None

    # ----------------------------------------------------------------- browser
    async def avvia(self) -> None:
        from playwright.async_api import async_playwright

        self._playwright = await async_playwright().start()
        argomenti = [
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--no-first-run",
            "--disable-extensions",
            *self.config.argomenti_browser,
        ]
        opzioni = dict(headless=True, handle_sigint=False, handle_sigterm=False, args=argomenti)
        if self.config.chromium:
            opzioni["executable_path"] = self.config.chromium
        self.browser = await self._playwright.chromium.launch(**opzioni)
        # Agente utente di un Chrome normale: alcuni gestori SPID rifiutano «HeadlessChrome»
        versione = self.browser.version
        self.agente_utente = (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
            f"Chrome/{versione} Safari/537.36"
        )
        self._sorvegliante = asyncio.create_task(self._sorveglia(), name="sorvegliante-sessioni")
        log.info("Browser avviato (Chromium %s)", versione)

    def browser_attivo(self) -> bool:
        return bool(self.browser and self.browser.is_connected())

    async def ferma(self) -> None:
        """Spegnimento: logout di tutte le sessioni aperte, poi chiusura del browser."""
        if self._sorvegliante:
            self._sorvegliante.cancel()
            try:
                await self._sorvegliante
            except (asyncio.CancelledError, Exception):
                pass
        attive = [s for s in self.sessioni.values() if s.attiva]
        if attive:
            log.info("Spegnimento: logout di %d sessioni", len(attive))
            await asyncio.gather(
                *(self.chiudi(s, "chiusa", "Servizio spento") for s in attive), return_exceptions=True
            )
        if self.browser:
            try:
                await self.browser.close()
            except Exception as e:
                log.warning("Chiusura del browser: %s", type(e).__name__)
        if self._playwright:
            try:
                await self._playwright.stop()
            except Exception:
                pass
        self.browser = None
        self._playwright = None

    # ---------------------------------------------------------------- sessioni
    def attive(self) -> list[Sessione]:
        return [s for s in self.sessioni.values() if s.attiva]

    def trova(self, sessione_id: str) -> Sessione:
        s = self.sessioni.get(sessione_id)
        if not s:
            raise ErroreSessione(404, "sessione non trovata")
        return s

    def per_utente(self, utente: str) -> Sessione | None:
        """La sessione attiva dell'utente o, se non c'è, la più recente (anche finita)."""
        sue = [s for s in self.sessioni.values() if s.utente == utente]
        if not sue:
            return None
        attive = [s for s in sue if s.attiva]
        return (attive or sorted(sue, key=lambda s: s.aperta_il))[-1]

    async def apri(self, utente: str, canale: str) -> tuple[Sessione, bool]:
        if canale not in ("sister", "personale"):
            raise ErroreSessione(422, "canale non valido: sister o personale")
        if not utente or len(utente) > 100:
            raise ErroreSessione(422, "utente non valido")
        if not self.browser_attivo():
            raise ErroreSessione(503, "browser non disponibile")
        async with self._apertura:
            esistente = next((s for s in self.attive() if s.utente == utente), None)
            if esistente:
                return esistente, False
            if len(self.attive()) >= self.config.sessioni_massime:
                raise ErroreSessione(
                    429, f"troppe sessioni aperte (massimo {self.config.sessioni_massime}): riprova più tardi"
                )
            sess = Sessione(id=secrets.token_urlsafe(16), utente=utente, canale=canale)
            self.sessioni[sess.id] = sess
        try:
            sess.contesto = await self.browser.new_context(
                viewport={"width": LARGHEZZA, "height": ALTEZZA},
                accept_downloads=True,
                locale="it-IT",
                timezone_id="Europe/Rome",
                user_agent=self.agente_utente,
                ignore_https_errors=self.config.ignora_errori_https,
            )
            # caselle a discesa: elenco disegnato dentro la pagina, che lo screencast mostra (tendine.py)
            await sess.contesto.add_init_script(script=tendine.SCRIPT)
            pagina = await sess.contesto.new_page()
            pagina.on("close", lambda _p: asyncio.ensure_future(self._pagina_chiusa(sess, pagina)))
            await self._collega_schermo(sess, pagina)
            sess.contesto.on("page", lambda p: asyncio.ensure_future(self._nuova_pagina(sess, p)))
            try:
                await pagina.goto(portale.URL_ACCESSO, wait_until="domcontentloaded", timeout=45000)
            except Exception as e:
                # la pagina resta aperta: l'utente può usare «Ricarica»
                sess.messaggio = "La pagina di accesso non si è aperta: usa Ricarica"
                log.warning("Sessione %s: apertura della pagina di accesso non riuscita (%s)", sess.id, type(e).__name__)
            await self._descrivi_pagina(sess)
        except Exception as e:
            sess.stato = "errore"
            sess.messaggio = "Apertura del browser non riuscita"
            sess.chiusa_il = _adesso()
            log.error("Sessione %s: apertura non riuscita (%s)", sess.id, type(e).__name__)
            await self._chiudi_contesto(sess)
            raise ErroreSessione(503, "apertura del browser non riuscita") from None
        log.info("Sessione %s aperta (utente %s, canale %s)", sess.id, utente, canale)
        return sess, True

    async def _nuova_pagina(self, sess: Sessione, pagina) -> None:
        # Le finestre che il portale apre (es. il gestore SPID) diventano la pagina mostrata,
        # tranne durante un lavoro: lì i documenti aperti in schede nuove li gestisce flussi.py.
        if not sess.attiva or sess.stato == "occupata":
            return
        pagina.on("close", lambda _p: asyncio.ensure_future(self._pagina_chiusa(sess, pagina)))
        await self._collega_schermo(sess, pagina)

    async def _pagina_chiusa(self, sess: Sessione, pagina) -> None:
        if sess.pagina is not pagina or not sess.attiva or not sess.contesto:
            return
        aperte = [p for p in sess.contesto.pages if not p.is_closed()]
        if aperte:
            await self._collega_schermo(sess, aperte[-1])

    # ------------------------------------------------------------------ schermo
    async def _collega_schermo(self, sess: Sessione, pagina) -> None:
        """Mostra `pagina`: screencast CDP (fotogrammi JPEG) con ripiego su page.screenshot."""
        vecchio = sess.cdp
        sess.pagina = pagina
        sess.cdp = None
        if vecchio is not None:
            try:
                await vecchio.send("Page.stopScreencast")
                await vecchio.detach()
            except Exception:
                pass
        try:
            cdp = await sess.contesto.new_cdp_session(pagina)

            def fotogramma(parametri, cdp=cdp):
                asyncio.ensure_future(self._fotogramma(sess, cdp, parametri))

            cdp.on("Page.screencastFrame", fotogramma)
            await cdp.send(
                "Page.startScreencast",
                {"format": "jpeg", "quality": 70, "maxWidth": LARGHEZZA, "maxHeight": ALTEZZA, "everyNthFrame": 1},
            )
            sess.cdp = cdp
        except Exception as e:
            log.info("Sessione %s: screencast non disponibile, uso le schermate (%s)", sess.id, type(e).__name__)

    async def _fotogramma(self, sess: Sessione, cdp, parametri: dict) -> None:
        try:
            await cdp.send("Page.screencastFrameAck", {"sessionId": parametri.get("sessionId")})
        except Exception:
            pass
        if sess.cdp is not cdp:
            return
        try:
            await self._nuova_schermata(sess, base64.b64decode(parametri.get("data", "")))
        except Exception:
            pass

    async def _nuova_schermata(self, sess: Sessione, dati: bytes) -> None:
        if not dati:
            return
        impronta = hashlib.sha1(dati).hexdigest()
        if impronta == sess.impronta_schermata:
            return
        async with sess.condizione:
            sess.schermata = dati
            sess.impronta_schermata = impronta
            sess.n_schermo += 1
            sess.condizione.notify_all()

    async def _scatta(self, sess: Sessione) -> None:
        pagina = sess.pagina
        if pagina is None or pagina.is_closed():
            return
        try:
            dati = await pagina.screenshot(type="jpeg", quality=70, timeout=5000)
        except Exception:
            return
        await self._nuova_schermata(sess, dati)

    async def schermo(self, sess: Sessione, dopo: int | None) -> tuple[int, bytes] | None:
        """Ultima schermata; con `dopo` aspetta fino a 10 s una più nuova (None = nessuna)."""
        if sess.contesto is None or not sess.attiva:
            if sess.schermata is not None and (dopo is None or sess.n_schermo > dopo):
                return sess.n_schermo, sess.schermata
            return None
        if sess.schermata is None or sess.cdp is None:
            await self._scatta(sess)
        if dopo is None or sess.n_schermo > dopo:
            return (sess.n_schermo, sess.schermata) if sess.schermata is not None else None
        scadenza = asyncio.get_running_loop().time() + 10
        while True:
            resto = scadenza - asyncio.get_running_loop().time()
            if resto <= 0:
                return None
            # con lo screencast aspettiamo i fotogrammi; senza, scattiamo ogni mezzo secondo
            attesa = resto if sess.cdp is not None else min(resto, 0.5)
            try:
                async with sess.condizione:
                    await asyncio.wait_for(sess.condizione.wait_for(lambda: sess.n_schermo > dopo), attesa)
            except asyncio.TimeoutError:
                pass
            if sess.n_schermo > dopo:
                return sess.n_schermo, sess.schermata
            if sess.cdp is None:
                await self._scatta(sess)
            if not sess.attiva:
                return None

    # -------------------------------------------------------------------- input
    async def input(self, sess: Sessione, comando: Comando) -> None:
        """Inoltra un comando alla pagina. Non registra MAI il contenuto del comando."""
        if sess.stato not in ("accesso", "pronta"):
            raise ErroreSessione(409, f"comandi non ammessi nello stato «{sess.stato}»")
        pagina = sess.pagina
        if pagina is None or pagina.is_closed():
            raise ErroreSessione(409, "nessuna pagina aperta")
        sess.tocca()
        try:
            if comando.tipo == "clic":
                await pagina.mouse.click(comando.x, comando.y)
            elif comando.tipo == "doppio_clic":
                await pagina.mouse.dblclick(comando.x, comando.y)
            elif comando.tipo == "rotella":
                await pagina.mouse.move(comando.x, comando.y)
                await pagina.mouse.wheel(0, comando.dy)
            elif comando.tipo == "testo":
                await pagina.keyboard.type(comando.testo)
            elif comando.tipo == "tasto":
                await pagina.keyboard.press(comando.tasto)
            elif comando.tipo == "indietro":
                await pagina.go_back(wait_until="domcontentloaded", timeout=30000)
            elif comando.tipo == "ricarica":
                await pagina.reload(wait_until="domcontentloaded", timeout=30000)
        except Exception as e:
            # solo il tipo del comando e dell'eccezione: il messaggio potrebbe contenere il testo
            log.warning("Sessione %s: comando %s non riuscito (%s)", sess.id, comando.tipo, type(e).__name__)
            raise ErroreSessione(502, f"comando {comando.tipo} non riuscito") from None
        # dopo un comando la pagina cambia: chiediamo subito una schermata se non c'è screencast
        if sess.cdp is None:
            await self._scatta(sess)

    # ------------------------------------------------------------- riconoscimento
    async def _leggi_pagina(self, pagina) -> tuple[str, str, str]:
        url = pagina.url
        testo = await pagina.evaluate("() => document.body ? document.body.innerText.slice(0, 30000) : ''")
        titolo = await pagina.title()
        return url, titolo, testo

    async def _descrivi_pagina(self, sess: Sessione) -> None:
        pagina = sess.pagina
        if pagina is None or pagina.is_closed():
            return
        try:
            titolo = await pagina.title()
        except Exception:
            titolo = ""
        dominio = re.sub(r"^[a-z]+://([^/]+).*$", r"\1", pagina.url or "")
        sess.pagina_descritta = f"{dominio} – {titolo}".strip(" –")

    async def _controlla(self, sess: Sessione) -> None:
        """Un giro di controllo della sessione (dal sorvegliante)."""
        if not sess.attiva:
            return
        adesso = _adesso()
        if sess.stato != "occupata" and adesso - sess.ultima_attivita > self.config.inattivita_minuti * 60:
            await self.chiudi(sess, "scaduta", "Sessione chiusa per inattività: rientra con SPID o CIE")
            return
        pagina = sess.pagina
        if pagina is None or pagina.is_closed():
            aperte = [p for p in sess.contesto.pages if not p.is_closed()] if sess.contesto else []
            if aperte:
                await self._collega_schermo(sess, aperte[-1])
            else:
                await self.chiudi(sess, "errore", "La finestra del browser si è chiusa")
            return
        if sess.stato == "occupata":
            return
        try:
            url, _titolo, testo = await self._leggi_pagina(pagina)
        except Exception:
            return  # la pagina sta navigando: si riprova al giro dopo
        await self._descrivi_pagina(sess)
        if (incarico := per_conto_di(testo)) is not None:
            sess.per_conto_di = incarico
        esito = stato_pagina(url, testo, sess.canale)
        if sess.stato == "accesso":
            if esito == "pronta":
                sess.stato = "pronta"
                sess.era_pronta = True
                sess.messaggio = (
                    "Accesso completato: SISTER pronto" if sess.canale == "sister"
                    else "Accesso completato: Consultazione personale pronta"
                )
                sess.tocca()
                log.info("Sessione %s pronta (%s)", sess.id, sess.canale)
            elif esito == "in_sessione":
                await self._libera_sister(sess)
            return
        # stato pronta
        if esito in ("scaduta", "uscita"):
            await self.chiudi(sess, "scaduta", "Il portale ha chiuso la sessione: rientra con SPID o CIE", logout=False)
            return
        if esito == "in_sessione":
            await self._libera_sister(sess)
            return
        await self._keepalive(sess, adesso)

    async def _libera_sister(self, sess: Sessione) -> None:
        """SISTER ammette una sola sessione per utente: chiude quella rimasta aperta (come visura-api)."""
        if sess.chiusure_sister >= 3:
            sess.messaggio = "SISTER risulta già aperto su un'altra postazione: chiudilo e riprova"
            return
        sess.chiusure_sister += 1
        sess.messaggio = "Chiusa una sessione SISTER rimasta aperta: rientra in SISTER"
        log.info("Sessione %s: chiusura di una sessione SISTER rimasta aperta (%d)", sess.id, sess.chiusure_sister)
        try:
            await sess.pagina.goto(portale.URL_SISTER_CHIUDI_SESSIONI, wait_until="domcontentloaded", timeout=30000)
        except Exception as e:
            log.warning("Sessione %s: CloseSessionsSis non riuscito (%s)", sess.id, type(e).__name__)
        if sess.stato == "pronta":
            sess.stato = "accesso"

    async def _keepalive(self, sess: Sessione, adesso: float) -> None:
        """Keep-alive leggero (movimento del mouse, come visura-api) e, ogni tanto, una
        richiesta al portale dalla pagina stessa (stessi cookie) senza cambiare la schermata."""
        if adesso - sess.ultimo_keepalive >= self.config.keepalive_secondi:
            sess.ultimo_keepalive = adesso
            try:
                await sess.pagina.mouse.move(5, 5)
                await sess.pagina.mouse.move(10, 10)
            except Exception:
                pass
        if adesso - sess.ultima_verifica >= self.config.verifica_sessione_secondi:
            sess.ultima_verifica = adesso
            url = portale.URL_SISTER_HOME if sess.canale == "sister" else portale.URL_PERSONALE_KEEPALIVE
            try:
                await sess.pagina.evaluate(
                    "u => fetch(u, {credentials: 'include', mode: 'no-cors', cache: 'no-store'}).then(() => true, () => false)",
                    url,
                )
            except Exception:
                pass

    async def _sorveglia(self) -> None:
        while True:
            try:
                await asyncio.sleep(self.config.controllo_secondi)
                for sess in list(self.sessioni.values()):
                    if not sess.attiva:
                        continue
                    if sess.blocco.locked():
                        continue
                    async with sess.blocco:
                        try:
                            await self._controlla(sess)
                        except Exception as e:
                            log.warning("Sessione %s: controllo non riuscito (%s)", sess.id, type(e).__name__)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # il sorvegliante non deve mai fermarsi
                log.error("Sorvegliante: %s", type(e).__name__)

    # ------------------------------------------------------------------- uscita
    async def esci(self, sess: Sessione) -> None:
        if not sess.attiva:
            return
        async with sess.blocco:
            await self.chiudi(sess, "chiusa", "Uscita eseguita")

    async def chiudi(self, sess: Sessione, stato: str, messaggio: str, logout: bool = True) -> None:
        """Logout dal portale (se serve), chiusura del contesto e stato finale."""
        if not sess.attiva:
            return
        sess.stato = stato
        sess.messaggio = messaggio
        sess.chiusa_il = _adesso()
        if self.alla_chiusura:
            try:
                self.alla_chiusura(sess)
            except Exception:
                pass
        if logout:
            await self._logout(sess)
        await self._ultima_schermata(sess)
        await self._chiudi_contesto(sess)
        log.info("Sessione %s %s", sess.id, stato)

    async def _ultima_schermata(self, sess: Sessione) -> None:
        if sess.cdp is not None:
            try:
                await sess.cdp.send("Page.stopScreencast")
            except Exception:
                pass
            sess.cdp = None
        await self._scatta(sess)

    async def _logout(self, sess: Sessione) -> None:
        """Logout pulito (da visura-api): pulsante Esci, chiusura delle sessioni SISTER e uscita
        dall'area riservata. Tempi brevi: lo spegnimento non deve bloccarsi."""
        pagina = sess.pagina
        if pagina is None or pagina.is_closed():
            return
        for sel in portale.SEL_ESCI:
            try:
                bottone = pagina.locator(sel).first
                if await bottone.count() > 0:
                    await bottone.click(timeout=5000)
                    try:
                        await pagina.wait_for_load_state("domcontentloaded", timeout=8000)
                    except Exception:
                        pass
                    break
            except Exception:
                continue
        indirizzi = []
        if sess.canale == "sister" and sess.era_pronta:
            indirizzi.append(portale.URL_SISTER_CHIUDI_SESSIONI)
        indirizzi.append(portale.URL_ESCI_AREA_RISERVATA)
        for indirizzo in indirizzi:
            try:
                await pagina.goto(indirizzo, wait_until="domcontentloaded", timeout=15000)
            except Exception as e:
                log.warning("Sessione %s: logout, pagina non raggiunta (%s)", sess.id, type(e).__name__)

    async def _chiudi_contesto(self, sess: Sessione) -> None:
        contesto, sess.contesto = sess.contesto, None
        sess.cdp = None
        if contesto is not None:
            try:
                await contesto.close()
            except Exception:
                pass
        async with sess.condizione:
            sess.condizione.notify_all()

    def dimentica_vecchie(self, ore: float) -> int:
        """Toglie dalla memoria le sessioni finite da più di `ore` ore."""
        limite = _adesso() - ore * 3600
        vecchie = [k for k, s in self.sessioni.items() if not s.attiva and (s.chiusa_il or 0) < limite]
        for k in vecchie:
            del self.sessioni[k]
        return len(vecchie)
