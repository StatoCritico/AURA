# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AURA
"""e-distribuzione, pagina «curve di carico»: il percorso descritto nella skill load-curve dell'ufficio, con i soli
pulsanti della pagina. Ogni file si controlla: vale il mese scritto nei dati, non quello atteso né il nome del file."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from playwright.async_api import Error as ErrorePlaywright

from . import portale as P
from . import voci as V
from .config import Config


class Interrotto(Exception):
    """Serve l'utente: CAPTCHA («captcha») o nuovo accesso («accesso»)."""

    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


class NonDisponibile(Exception):
    """Il portale non ha la curva (non è un errore)."""


class PeriodoRifiutato(Exception):
    """Il periodo chiesto è troppo lungo o in parte senza dati: si prova un mese alla volta."""


class ErroreFlusso(Exception):
    """La pagina non si comporta come previsto; messaggio per l'utente."""


class VoceMancante(ErroreFlusso):
    """La pagina non offre la grandezza chiesta: riprovare non serve."""


SuMese = Callable[[str, str, str, bytes | None], None]  # mese, esito, messaggio, contenuto


def mese_del_csv(dati: bytes) -> str | None:
    """AAAA-MM della prima riga di dati (il nome del file non ha l'anno e a volte è sbagliato)."""
    testo = dati.decode("utf-8-sig", errors="replace")
    m = re.search(r'^"?(\d{2})/(\d{2})/(\d{4})"?;', testo, re.M)
    return f"{m[3]}-{m[2]}" if m else None


def intestazione_del_csv(dati: bytes) -> str:
    """Righe del CSV prima delle misure: a volte dicono la grandezza."""
    testo = dati[:20000].decode("utf-8-sig", errors="replace")
    m = re.search(r'^"?\d{2}/\d{2}/\d{4}"?;', testo, re.M)
    return testo[:m.start()] if m else ""


def blocchi(mesi: list[str], massimo: int = P.ED_MESI_BLOCCO) -> list[list[str]]:
    """Mesi consecutivi a gruppi di `massimo` (anche a cavallo dell'anno)."""
    uscita: list[list[str]] = []
    for m in sorted(set(mesi)):
        n = int(m[:4]) * 12 + int(m[5:])
        if uscita and len(uscita[-1]) < massimo:
            u = uscita[-1][-1]
            if int(u[:4]) * 12 + int(u[5:]) + 1 == n:
                uscita[-1].append(m)
                continue
        uscita.append([m])
    return uscita


@dataclass
class CurveEDistribuzione:
    pagina: object
    config: Config
    fermo: Callable[[], bool]  # l'utente ha chiesto di fermare
    su_pagina: Callable[[list[str]], None] | None = None  # voci mostrate dalla pagina delle curve
    grandezza: str = "attiva_prelevata"

    async def _controlla(self) -> str:
        """Testo della pagina; solleva [Interrotto] se serve l'utente."""
        for _ in range(3):  # durante una navigazione la lettura fallisce: si riprova
            try:
                testo = await P.testo_pagina(self.pagina)
                esito = P.classifica("e_distribuzione", self.pagina.url, testo, await P.testi_riquadri(self.pagina))
                break
            except ErrorePlaywright:
                await asyncio.sleep(0.5)
        else:
            raise ErroreFlusso("la pagina del portale non si legge")
        if esito in ("captcha", "accesso"):
            raise Interrotto(esito)
        return testo

    async def _aspetta(self, selettore: str, cosa: str):
        """Aspetta un elemento visibile guardando intanto se il portale chiede l'utente."""
        fine = asyncio.get_running_loop().time() + self.config.tempo_elemento
        elemento = self.pagina.locator(selettore).first
        while True:
            testo = await self._controlla()
            try:
                if await elemento.is_visible():
                    return elemento
            except ErrorePlaywright:
                pass
            if asyncio.get_running_loop().time() > fine:
                if selettore == P.ED_LINK_CURVE and re.search(P.ED_TESTO_NON_ORARIO, testo):
                    raise NonDisponibile("contatore non orario: il portale non ha la curva di carico")
                raise ErroreFlusso(f"{cosa}: non trovato nella pagina del portale")
            await asyncio.sleep(0.5)

    async def apri_punto(self, pod: str) -> None:
        """Home → campo POD → «Ricerca e gestisci forniture» → collegamento alle curve di carico."""
        c = self.config
        try:
            await self.pagina.goto(P.ED_URL_HOME, wait_until="domcontentloaded", timeout=45000)
        except ErrorePlaywright as e:
            await self._controlla()
            raise ErroreFlusso("la pagina iniziale del portale non si apre") from e
        campo = await self._aspetta(P.ED_CAMPO_POD, "campo del POD")
        await campo.fill(pod)
        await campo.blur()
        await (await self._aspetta(P.ED_CERCA, "pulsante di ricerca della fornitura")).click()
        await (await self._aspetta(P.ED_LINK_CURVE, "collegamento alle curve di carico")).click()
        await self._aspetta(P.ED_MODIFICA_PERIODO, "pagina delle curve di carico")
        await asyncio.sleep(c.attesa_pagina)
        await self._verifica_punto(pod)

    async def _scegli_grandezza(self, *, prova: bool = False) -> bool:
        """Porta la pagina sulla grandezza del lavoro e dice se ha dovuto cambiarla. Se non ci riesce si ferma (con `prova`
        no: i comandi possono comparire dopo): meglio nessuna curva che una curva archiviata con il nome sbagliato."""
        tempo = 0 if prova or self.grandezza == "attiva_prelevata" else min(self.config.tempo_elemento, 8)
        try:
            viste, premuto = await V.scegli(self.pagina, self.grandezza, self.config.attesa_periodo, tempo, self._controlla)
        except V.VoceNonTrovata as e:
            if self.su_pagina:
                self.su_pagina(e.viste)
            if prova:
                return False
            raise VoceMancante(str(e)) from None
        if self.su_pagina:
            self.su_pagina(viste)
        return premuto

    async def _tendine_periodo(self) -> list:
        """Le quattro tendine del periodo (mese e anno, da e a): si riconoscono dai valori, perché la pagina può averne
        altre prima, come quella della grandezza."""
        tutte = await self.pagina.locator("select").all()
        periodo = []
        for t in tutte:
            valori = await t.evaluate("(s) => [...s.options].map((o) => o.value).filter((v) => v.trim())")
            if valori and (all(re.fullmatch(r"0?[1-9]|1[0-2]", v) for v in valori) or all(re.fullmatch(r"20\d{2}", v) for v in valori)):
                periodo.append(t)
        return periodo if len(periodo) == 4 else tutte

    async def _verifica_punto(self, pod: str) -> None:
        m = P.RE_POD.search(await self._controlla())
        if not m or m.group(0) != pod:
            raise ErroreFlusso("la pagina mostra un altro POD: scarico fermato per non scambiare le curve")

    async def blocco(self, pod: str, mesi: list[str], su_mese: SuMese) -> None:
        """Scarica i mesi consecutivi `mesi` della fornitura già aperta."""
        await self._verifica_punto(pod)
        # la grandezza si sceglie prima del periodo e si ricontrolla dopo: su certe pagine vale solo con «Modifica periodo»
        await self._scegli_grandezza(prova=True)
        for _ in range(3):
            testo = await self._periodo(mesi)
            try:
                if not await self._scegli_grandezza():
                    break
            except VoceMancante:  # senza misure la pagina può non mostrare i comandi: il motivo è quello
                if P.ED_TESTO_NON_DISPONIBILI.lower() not in testo.lower():
                    raise
                break
        else:
            raise ErroreFlusso("dopo «Modifica periodo» la pagina torna a un'altra grandezza: importa il CSV a mano")
        if not await self.pagina.locator(P.ED_SCARICA).first.is_visible():
            if len(mesi) > 1:
                raise PeriodoRifiutato
            if P.ED_TESTO_NON_DISPONIBILI.lower() in testo.lower():
                raise NonDisponibile("il portale dice che le misure non sono al momento disponibili")
            raise NonDisponibile("il portale non mostra la curva di questo mese")
        for i, mese in enumerate(mesi):
            if self.fermo():
                return
            if i and await self._scegli_grandezza():
                raise ErroreFlusso("la pagina è passata a un'altra grandezza durante lo scarico")
            try:
                su_mese(mese, "ok", "", await self._scarica(mese))
            except ErroreFlusso as e:
                su_mese(mese, "errore", str(e), None)
            if i < len(mesi) - 1:
                await self._successivo()

    async def _periodo(self, mesi: list[str]) -> str:
        """Imposta il periodo e preme «Modifica periodo»; dà il testo della pagina aggiornata."""
        tendine = await self._tendine_periodo()
        for i, v in enumerate((int(mesi[0][5:]), mesi[0][:4], int(mesi[-1][5:]), mesi[-1][:4])):
            try:
                await tendine[i].select_option(value=str(v), timeout=5000)
            except (ErrorePlaywright, IndexError) as e:
                await self._controlla()
                raise ErroreFlusso(f"il periodo {mesi[0]} – {mesi[-1]} non si può scegliere nella pagina") from e
        await (await self._aspetta(P.ED_MODIFICA_PERIODO, "pulsante «Modifica periodo»")).click()
        await asyncio.sleep(self.config.attesa_periodo)
        testo = await self._controlla()
        if P.ED_TESTO_RIDURRE.lower() in testo.lower():
            raise PeriodoRifiutato
        return testo

    async def _successivo(self) -> None:
        pulsante = await self._aspetta(P.ED_SUCCESSIVO, "pulsante «Successivo»")
        for _ in range(20):
            if await pulsante.is_enabled():
                break
            await asyncio.sleep(0.5)
        else:
            raise ErroreFlusso("il pulsante «Successivo» è disattivo: mesi successivi non scaricati")
        await pulsante.click()
        await asyncio.sleep(self.config.attesa_successivo)

    async def _scarica(self, mese: str) -> bytes:
        """Il file del mese mostrato. Se arriva un altro mese la pagina non si era aggiornata: si aspetta e si riprova;
        se il file non arriva (capita circa una volta su trenta) si riprova."""
        trovato = None
        for _ in range(3):
            await self._controlla()
            pulsante = await self._aspetta(P.ED_SCARICA, "pulsante dello scarico")
            try:
                async with self.pagina.expect_download(timeout=self.config.tempo_file * 1000) as attesa:
                    await pulsante.click()
                scarico = await attesa.value
                dati = Path(await scarico.path()).read_bytes()
                await scarico.delete()
            except (ErrorePlaywright, OSError):
                continue
            await asyncio.sleep(self.config.attesa_scarico)
            trovato = mese_del_csv(dati)
            if trovato == mese:
                if V.grandezza_contraria(intestazione_del_csv(dati), V.SIGNIFICATO[self.grandezza]):
                    raise ErroreFlusso("l'intestazione del file dice un'altra grandezza: non archiviato")
                return dati
            await asyncio.sleep(self.config.attesa_successivo)
        await self._controlla()
        if trovato:
            raise ErroreFlusso(f"il portale continua a dare il mese {trovato} al posto di {mese}")
        raise ErroreFlusso("il file non è arrivato o non contiene misure")
