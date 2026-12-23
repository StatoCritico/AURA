# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AURA
"""Pagine, testi e selettori dei portali: UNICO modulo da toccare quando un portale cambia.

Legenda: «visto in produzione» = comportamento descritto nella skill load-curve dell'ufficio, usata sul portale vero
(browser dell'utente, autunno 2026); «DA VERIFICARE» = ipotesi mai vista dal vero. Il servizio usa solo i pulsanti delle
pagine: mai le API interne dei portali.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Canale:
    nome: str
    url_accesso: str
    uscita: tuple[str, ...]  # pulsanti di uscita, in ordine
    lavori: bool  # scarico automatico realizzato


CANALI: dict[str, Canale] = {
    "e_distribuzione": Canale(
        "e-distribuzione – Portale Clienti",
        "https://private.e-distribuzione.it/PortaleClienti/s/login/",  # visto in produzione
        ("button:has-text('Esci')", "a:has-text('Esci')", "button:has-text('Logout')", "a:has-text('Logout')"),  # DA VERIFICARE
        True,
    ),
    "acquirente_unico": Canale(
        "Acquirente Unico – Portale Consumi",
        "https://www.consumienergia.it/portaleConsumi/",  # indirizzo pubblico del portale; accesso con SPID o CIE
        ("a:has-text('Esci')", "button:has-text('Esci')", "a:has-text('Logout')"),  # DA VERIFICARE
        False,  # pagine interne mai viste: l'utente scarica da sé e il servizio raccoglie i file
    ),
}

# ------------------------------------------------------------------ riconoscimento della pagina

TESTI_CAPTCHA = ("Additional security check is required",)  # controllo Imperva, visto in produzione
# il controllo può stare in un riquadro della pagina
URL_RIQUADRO_CAPTCHA = r"_Incapsula_Resource|hcaptcha\.com|recaptcha/api2/bframe|geo\.captcha-delivery"  # DA VERIFICARE

ED_URL_LOGIN = r"/PortaleClienti/s/login"  # visto in produzione
ED_URL_AREA = r"^https://private\.e-distribuzione\.it/PortaleClienti/s/"  # visto in produzione
ED_TESTI_PRONTA = ("benvenuto nella tua area riservata", "Ricerca e selezione fornitura")  # visto in produzione
ED_URL_CURVE = r"/PortaleClienti/s/curvedicarico"  # visto in produzione
AU_URL_AREA = r"^https://www\.consumienergia\.it/portaleConsumi/"  # indirizzo pubblico
AU_TESTI_PRONTA = ("Esci", "Logout")  # DA VERIFICARE: come si riconosce l'area privata

# ------------------------------------------------------------------ e-distribuzione, curve di carico

ED_URL_HOME = "https://private.e-distribuzione.it/PortaleClienti/s/"  # visto in produzione
ED_CAMPO_POD = "input[maxlength='15']"  # nello shadow DOM della home, visto in produzione
ED_CERCA = "button:has-text('Ricerca e gestisci')"  # visto in produzione
ED_LINK_CURVE = "a:has-text('visualizzare le curve di carico')"  # visto in produzione
ED_MODIFICA_PERIODO = "button:has-text('Modifica periodo')"  # visto in produzione
ED_SUCCESSIVO = "button:has-text('Successivo')"  # visto in produzione
ED_SCARICA = "button:has-text('quarto orario')"  # «Scarica il dettaglio del quarto orario», visto in produzione
ED_TESTO_RIDURRE = "ridurre il periodo di riferimento"  # visto in produzione
ED_TESTO_NON_DISPONIBILI = "le misure non sono al momento disponibili"  # visto in produzione
ED_TESTO_NON_ORARIO = r"\bNon orario\b"  # scheda della fornitura di un contatore 1G, visto in produzione
ED_MESI_BLOCCO = 3  # sei mesi a volte vengono rifiutati, visto in produzione
ED_MESI_INDIETRO = 18  # massimo del portale, visto in produzione
RE_POD = re.compile(r"IT\d{3}E\d{8}")

# Grandezze scaricabili. L'attiva prelevata è quella che la pagina mostra da sola (vista in produzione); che le altre si
# possano scegliere lo conferma l'ufficio (23/12/2026), ma i comandi non sono mai stati visti da AURA: DA VERIFICARE. Si
# riconoscono dalle parole (voci.py) e il lavoro riporta le voci lette («ricognizione»).
ED_GRANDEZZE = ("attiva_prelevata", "attiva_immessa", "reattiva_prelevata", "reattiva_induttiva_prelevata",
                "reattiva_capacitiva_prelevata", "reattiva_immessa")  # fmt: skip

# ------------------------------------------------------------------ lettura della pagina

# testo visibile anche nei componenti (shadow DOM aperti), che innerText del documento non comprende
_JS_TESTO = """() => {
  const uscita = [document.body ? document.body.innerText : ''];
  const scendi = (r) => { for (const e of r.querySelectorAll('*')) if (e.shadowRoot && !e.hasAttribute('data-aura-tendina')) {
    for (const f of e.shadowRoot.children) if (!['STYLE', 'SCRIPT'].includes(f.tagName)) uscita.push(f.innerText || '');
    scendi(e.shadowRoot); } };
  scendi(document);
  return uscita.join('\\n').slice(0, 60000);
}"""


async def testo_pagina(pagina) -> str:
    return await pagina.evaluate(_JS_TESTO)


async def testi_riquadri(pagina) -> list[tuple[str, str]]:
    """Indirizzo e testo dei riquadri visibili (il controllo anti-robot può stare in uno di questi)."""
    uscita = []
    for f in pagina.frames:
        if f == pagina.main_frame:
            continue
        try:
            elemento = await f.frame_element()
            if not await elemento.is_visible():
                continue
            box = await elemento.bounding_box()
            if not box or box["width"] < 50 or box["height"] < 50:
                continue
            uscita.append((f.url, (await f.evaluate("() => document.body ? document.body.innerText.slice(0, 5000) : ''")) or ""))
        except Exception:
            continue
    return uscita


def _ha(testo: str, frasi) -> bool:
    t = testo.lower()
    return any(f.lower() in t for f in frasi)


def classifica(canale: str, url: str, testo: str, riquadri: list[tuple[str, str]] = ()) -> str:
    """captcha | accesso | pronta | altro. Funzione pura."""
    if _ha(testo, TESTI_CAPTCHA) or any(re.search(URL_RIQUADRO_CAPTCHA, u) or _ha(t, TESTI_CAPTCHA) for u, t in riquadri):
        return "captcha"
    if canale == "e_distribuzione":
        if re.search(ED_URL_LOGIN, url or ""):
            return "accesso"
        if re.search(ED_URL_AREA, url or "") and (re.search(ED_URL_CURVE, url) or _ha(testo, ED_TESTI_PRONTA)):
            return "pronta"
        return "altro"
    if re.search(AU_URL_AREA, url or "") and _ha(testo, AU_TESTI_PRONTA):
        return "pronta"
    return "altro"
