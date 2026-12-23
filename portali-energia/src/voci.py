# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AURA
"""Scelta della grandezza (attiva o reattiva, prelevata o immessa) nella pagina delle curve di e-distribuzione.

L'ufficio conferma che la pagina la fa scegliere (23/12/2026), ma non si conosce com'è fatta: DA VERIFICARE. Perciò non ci sono
selettori fissi: si leggono i comandi visibili (tendine, pulsanti radio, linguette, pulsanti), si riconoscono dalle parole e
si sceglie in ogni gruppo la voce compatibile più precisa; poi si rilegge la pagina e la scelta deve risultare fatta. Un
comando solo («Attiva immessa») o due separati («Reattiva» e «Immessa») vanno bene entrambi. Nel dubbio non si scarica."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass

from playwright.async_api import Error as ErrorePlaywright

# grandezza -> parole che la descrivono (natura, verso, tipo)
SIGNIFICATO: dict[str, dict[str, str]] = {
    "attiva_prelevata": {"natura": "attiva", "verso": "prelevata"},
    "attiva_immessa": {"natura": "attiva", "verso": "immessa"},
    "reattiva_prelevata": {"natura": "reattiva", "verso": "prelevata"},
    "reattiva_induttiva_prelevata": {"natura": "reattiva", "tipo": "induttiva", "verso": "prelevata"},
    "reattiva_capacitiva_prelevata": {"natura": "reattiva", "tipo": "capacitiva", "verso": "prelevata"},
    "reattiva_immessa": {"natura": "reattiva", "verso": "immessa"},
}
_PAROLE = (("natura", "reattiva", r"\breattiv"), ("natura", "attiva", r"\battiva\b|\battive\b"), ("verso", "immessa", r"\bimmess|\bimmission"),
           ("verso", "prelevata", r"\bprelev|\bprelie"), ("tipo", "induttiva", r"\binduttiv"), ("tipo", "capacitiva", r"\bcapacitiv"))  # fmt: skip
# un pulsante o un collegamento qualsiasi vale solo se il testo è fatto di queste parole: «Attiva il servizio» o
# «Scarica energia immessa» non si premono mai
_SOLO = re.compile(r"(?:energia|curva|curve|carico|misure|potenza|di|in|da|dalla|rete|e|k?wh|k?varh|tipo|totale|"
                   r"(?:re)?attiv[ae]|immess[ae]|immissione|prelevat[ae]|prelievo|induttiv[ae]|capacitiv[ae])\Z")  # fmt: skip
_AMMESSE_IN_ELENCO = re.compile(r"energia|potenza|attiv|immess|immission|prelev|preliev|indutt|capacit|curv|misur|grandezz|varh|kwh|tipo", re.I)

_GRANDEZZA = re.compile(r"energia|grandezz|misur", re.I)  # elenchi a comparsa che vale la pena di aprire

# comandi visibili della pagina, anche nei componenti (shadow DOM aperti); ognuno riceve un numero per ritrovarlo
_JS_VOCI = r"""() => {
  const voci = []; let n = 0, gruppi = new Map();
  const testo = (e) => (e && (e.innerText || e.textContent) || '').replace(/\s+/g, ' ').trim();
  const vede = (e) => { if (!e) return false; const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const gruppo = (k) => { if (!gruppi.has(k)) gruppi.set(k, gruppi.size); return gruppi.get(k); };
  const segna = (e) => { e.setAttribute('data-aura-voce', String(++n)); return n; };
  const acceso = (e) => { for (const a of ['aria-selected', 'aria-checked', 'aria-pressed', 'aria-current'])
      if (e.hasAttribute(a)) return !['false', ''].includes(e.getAttribute(a));
    return null; };
  const classe = (e) => /(^|[\s_-])(active|selected|checked|attiv[oa]|selezionat[oa]|slds-is-active|slds-is-selected)(\s|$)/i
    .test([e.className, e.parentElement && e.parentElement.className].filter((x) => typeof x === 'string').join(' '));
  const scendi = (radice) => { for (const e of radice.querySelectorAll('*')) {
    if (e.shadowRoot && !e.hasAttribute('data-aura-tendina')) scendi(e.shadowRoot);
    const ruolo = e.getAttribute('role') || '', tag = e.tagName;
    if (tag === 'SELECT') {
      if (!vede(e) || e.disabled || e.multiple) continue;
      const id = segna(e), g = gruppo(e);
      [...e.options].forEach((o) => { if (!o.disabled) voci.push({id, gruppo: g, tipo: 'tendina', testo: (o.label || o.text).trim(),
        valore: o.index, acceso: o.selected}); });
    } else if (tag === 'INPUT' && e.type === 'radio') {
      const l = (e.labels && e.labels[0]) || e.closest('label'), t = testo(l) || e.getAttribute('aria-label') || '';
      if (e.disabled || !(vede(e) || vede(l))) continue;
      const bersaglio = vede(l) ? l : e;
      voci.push({id: segna(bersaglio), gruppo: gruppo('radio:' + (e.name || '')), tipo: 'radio', testo: t, acceso: e.checked});
    } else if (ruolo === 'combobox' || (tag === 'BUTTON' && e.getAttribute('aria-haspopup') === 'listbox')) {
      const l = [e.getAttribute('aria-label'), e.labels && e.labels[0] && testo(e.labels[0])].filter(Boolean).join(' ');
      if (vede(e)) voci.push({id: segna(e), gruppo: gruppo(e), tipo: 'elenco', testo: (e.value || testo(e) || '').trim(), acceso: true,
        etichetta: l});
    } else if (['tab', 'radio', 'option', 'menuitemradio'].includes(ruolo) || tag === 'BUTTON' || ruolo === 'button' ||
               (tag === 'A' && /^(#.*|javascript:.*)?$/i.test(e.getAttribute('href') || ''))) {
      if (!vede(e) || e.disabled || e.getAttribute('aria-disabled') === 'true') continue;
      if (e.parentElement && e.parentElement.closest('[role=tab],[role=radio],[role=option],[role=button],button,label')) continue;
      const sicuro = ['tab', 'radio', 'option', 'menuitemradio'].includes(ruolo);
      const padre = e.closest('[role=tablist],[role=radiogroup],[role=listbox],[role=menu],[role=group]') ||
        (e.parentElement && e.parentElement.tagName === 'LI' ? e.parentElement.parentElement : e.parentElement) || radice;
      const a = acceso(e);
      voci.push({id: segna(e), gruppo: gruppo(padre), tipo: sicuro ? {tab: 'linguetta', option: 'voce'}[ruolo] || 'radio' : 'pulsante',
        testo: (testo(e) || e.getAttribute('aria-label') || '').slice(0, 200), acceso: a, classe: classe(e)});
    } } };
  const pulisci = (r) => { for (const e of r.querySelectorAll('*')) { e.removeAttribute('data-aura-voce');
    if (e.shadowRoot) pulisci(e.shadowRoot); } };
  pulisci(document);
  scendi(document);
  return voci;
}"""


class VoceNonTrovata(Exception):
    """La pagina non offre (o non conferma) la grandezza chiesta; `viste` = voci lette, senza dati della fornitura."""

    def __init__(self, viste: list[str]):
        super().__init__("voce non trovata sulla pagina: importa il CSV a mano")
        self.viste = viste


def significato(testo: str) -> dict[str, str]:
    """Che cosa dice un testo: natura, verso e tipo; una parola e il suo contrario insieme non dicono niente."""
    uscita: dict[str, str] = {}
    contrari = set()
    for campo, valore, regola in _PAROLE:
        if re.search(regola, testo, re.I):
            if campo in uscita:
                contrari.add(campo)
            uscita[campo] = valore
    if "tipo" in uscita:
        uscita.setdefault("natura", "reattiva")
    return {k: v for k, v in uscita.items() if k not in contrari}


@dataclass
class Voce:
    id: int
    gruppo: int
    tipo: str
    testo: str
    acceso: bool | None
    valore: int | None = None
    classe: bool = False
    etichetta: str = ""

    @property
    def dice(self) -> dict[str, str]:
        if self.tipo == "pulsante" and not all(_SOLO.match(p) for p in re.findall(r"[a-zà-ú0-9]+", self.testo.lower())):
            return {}
        return significato(self.testo) if len(self.testo) <= 80 else {}


def compatibile(dice: dict[str, str], voluta: dict[str, str]) -> bool:
    """La voce dice qualcosa e niente di diverso da ciò che si cerca (una «induttiva» non vale per la reattiva totale)."""
    return bool(dice) and all(voluta.get(k) == v for k, v in dice.items())


def grandezza_contraria(testo: str, voluta: dict[str, str]) -> bool:
    return any(k in voluta and voluta[k] != v for k, v in significato(testo).items())


def bastano(detto: dict[str, str], voluta: dict[str, str]) -> bool:
    """Le voci scelte bastano: se non lo dicono, si intende energia attiva e prelevata."""
    return {"natura": "attiva", "verso": "prelevata", **detto} == voluta


def elenco(voci: list[Voce]) -> list[str]:
    """Voci viste, per correggere il riconoscimento: solo quelle con parole dell'energia e senza numeri lunghi. Le altre
    (forniture, intestatari, menu) si contano e basta."""
    uscita, altre = [], {}
    for v in voci:
        if v.testo and len(v.testo) <= 60 and _AMMESSE_IN_ELENCO.search(v.testo) and not re.search(r"\d{3}|@", v.testo):
            uscita.append(f"{v.tipo}: {v.testo}{' (scelta)' if v.acceso else ''}")
        else:
            altre[v.tipo] = altre.get(v.tipo, 0) + 1
    uscita = list(dict.fromkeys(uscita))[:30]
    return [*uscita, *(f"{t}: altre {n} voci non riportate" for t, n in altre.items())]


async def leggi(pagina) -> list[Voce]:
    return [Voce(**v) for v in await pagina.evaluate(_JS_VOCI)]


def _gruppi(voci: list[Voce]) -> list[list[Voce]]:
    """Voci che parlano di grandezze, raccolte per comando. Pulsanti sparsi (ognuno nel suo riquadro) si uniscono se
    dicono le stesse cose; un comando con la sola «attiva» è lo stato della fornitura, non una grandezza."""
    gruppi: dict[object, list[Voce]] = {}
    for v in voci:
        if v.dice and v.tipo != "elenco":
            gruppi.setdefault(v.gruppo, []).append(v)
    uscita, sparsi = [], {}
    for g in gruppi.values():
        if len(g) == 1 and g[0].tipo == "pulsante":
            sparsi.setdefault(tuple(sorted(g[0].dice)), []).append(g[0])
        else:
            uscita.append(g)
    uscita += [g for g in sparsi.values() if len(g) > 1]  # un pulsante da solo non è una scelta
    return [g for g in uscita if any(v.dice != {"natura": "attiva"} for v in g)]


def _fatta(v: Voce, gruppo: list[Voce]) -> bool:
    """La pagina mostra la voce come scelta: stato dichiarato o, se nel gruppo non c'è, classe che la distingue."""
    if any(x.acceso is not None for x in gruppo):
        return v.acceso is True
    return v.classe and sum(x.classe for x in gruppo) == 1


def _contraria(v: Voce, voluta: dict[str, str]) -> bool:
    """La voce, se è quella scelta, dice che la pagina mostra un'altra grandezza. «Induttiva» e «Capacitiva» da sole non
    contano quando si cerca l'attiva: il comando può restare lì senza effetto."""
    if voluta["natura"] == "attiva" and "tipo" in v.dice and not re.search("reattiv", v.testo, re.I):
        return False
    return bool(v.dice) and v.dice != {"natura": "attiva"} and not compatibile(v.dice, voluta)


def _stato(voci: list[Voce], voluta: dict[str, str]) -> tuple[bool, bool, list[Voce]]:
    """(la pagina mostra la grandezza voluta, ne mostra un'altra, voci da premere): in ogni comando la voce compatibile
    più precisa."""
    detto: dict[str, str] = {}
    da_fare, altra = [], any(v.tipo == "elenco" and _contraria(v, voluta) for v in voci)
    for g in _gruppi(voci):
        buone = [v for v in g if compatibile(v.dice, voluta)]
        if buone:
            v = max(buone, key=lambda v: (len(v.dice), bool(v.acceso)))
            detto |= v.dice
            if not _fatta(v, g):
                da_fare.append(v)
        altra = altra or any(_fatta(v, g) and not compatibile(v.dice, voluta) and (_contraria(v, voluta) or bool(buone)) for v in g)
    for v in voci:
        if v.tipo == "elenco" and compatibile(v.dice, voluta):
            detto |= v.dice
    return bool(detto) and bastano(detto, voluta) and not da_fare and not altra, altra, da_fare


async def _premi(pagina, v: Voce) -> None:
    e = pagina.locator(f"[data-aura-voce='{v.id}']").first
    if v.tipo == "tendina":
        await e.select_option(index=v.valore, timeout=5000)
    else:
        await e.click(timeout=5000)


async def scegli(pagina, grandezza: str, attesa: float, tempo: float, controlla) -> tuple[list[str], bool]:
    """Porta la pagina sulla `grandezza`; dà le voci viste e se ha dovuto premere qualcosa. Solleva [VoceNonTrovata].
    `attesa` = secondi dopo ogni scelta, `tempo` = quanto aspettare che i comandi compaiano, `controlla` = guarda se il
    portale chiede l'utente."""
    voluta = SIGNIFICATO[grandezza]
    fine = asyncio.get_running_loop().time() + tempo
    premute: dict[tuple[str, str], int] = {}
    viste: dict[tuple[str, str], Voce] = {}  # anche quelle di un elenco poi richiuso
    altra = False
    while True:
        await controlla()
        try:
            voci = await leggi(pagina)
            viste |= {(v.tipo, v.testo): v for v in voci}
            fatta, altra, da_fare = _stato(voci, voluta)
            if fatta:
                return elenco(list(viste.values())), bool(premute)
            # non più di due volte la stessa voce: se la pagina non la mostra scelta non si insiste. Un elenco a comparsa si
            # apre una volta, per vederne le voci
            v = next((x for x in da_fare if premute.get((x.tipo, x.testo), 0) < 2), None) or next((
                x for x in voci if x.tipo == "elenco" and (x.tipo, x.testo) not in premute and not compatibile(x.dice, voluta)
                and (x.dice or _GRANDEZZA.search(f"{x.testo} {x.etichetta}"))), None)  # fmt: skip
            if v is not None:
                premute[(v.tipo, v.testo)] = premute.get((v.tipo, v.testo), 0) + 1
                await _premi(pagina, v)
                await asyncio.sleep(attesa)
                continue
        except ErrorePlaywright:  # la pagina si sta ridisegnando
            pass
        if asyncio.get_running_loop().time() > fine:
            break
        await asyncio.sleep(0.5)
    if grandezza == "attiva_prelevata" and not altra:
        return elenco(list(viste.values())), bool(premute)  # è ciò che la pagina mostra da sola (visto in produzione)
    raise VoceNonTrovata(elenco(list(viste.values())))
