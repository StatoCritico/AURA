# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 zornade (https://zornade.com) – visura-api
# Copyright (C) 2026 AUSL della Romagna – AURA, versione modificata
#
# Derivato da visura-api di zornade (https://github.com/zornade/visura-api), AGPL-3.0-only:
# navigazione di SISTER (scelta della provincia, ricerca per immobile, conferma dell'assenza del
# subalterno, tabella listaIsp4) e corrispondenza tollerante delle voci dei menu (province,
# comuni per codice Belfiore o per nome, sezioni).
# Modifiche: scarico dei documenti (visure PDF/XML, planimetrie, mappe) guidato dalle ricette di
# portale.py e Consultazione personale.
# AGPL §13: chi offre in rete una versione modificata deve renderne disponibile il sorgente.
"""Flussi sul portale: qui c'è la logica, in portale.py i selettori."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable

from . import portale
from .province import ALIAS, nome_provincia

log = logging.getLogger("visure.flussi")

ATTESA_ELEMENTO_MS = 15000
TEMPO_MAX_PROVINCE_S = 60  # Consultazione personale: tempo massimo per arrivare all'elenco delle province
ATTESA_NAVIGAZIONE_MS = 30000


class NonDisponibile(Exception):
    """Il canale non offre il documento (non è un errore)."""


class ErroreFlusso(Exception):
    """Errore nel percorso sul portale (immobile non trovato, pagina inattesa...)."""


@dataclass
class FileScaricato:
    nome: str
    percorso: Path
    byte: int
    sha256: str
    tipo_mime: str
    estensione: str

    def descrivi(self) -> dict:
        return {
            "nome": self.nome,
            "byte": self.byte,
            "sha256": self.sha256,
            "tipo_mime": self.tipo_mime,
            "estensione": self.estensione,
        }


Diario = Callable[[object, str], Awaitable[None]]


async def _niente(_pagina, _etichetta):  # diario predefinito: non salva nulla
    return None


# ---------------------------------------------------------------------------
# Corrispondenza tollerante delle voci (da visura-api)
# ---------------------------------------------------------------------------


def normalizza(valore: str | None) -> str:
    """Toglie accenti, apostrofi, separatori, «Territorio» e spazi doppi; minuscolo."""
    if not valore:
        return ""
    nfkd = unicodedata.normalize("NFKD", valore)
    s = "".join(c for c in nfkd if not unicodedata.combining(c))
    s = s.replace("’", "'").replace("`", "'")
    s = re.sub(r"[-_/'.,]+", " ", s).lower()
    s = re.sub(r"\bterritorio\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def migliore_opzione(opzioni: list[tuple[str, str]], cercato: str) -> str | None:
    """Valore dell'opzione che corrisponde meglio a `cercato` (valore esatto → testo esatto →
    inizia con → contiene → alias catastale), come find_best_option_match di visura-api."""
    if not cercato:
        return None
    norm = normalizza(cercato)
    alias = ALIAS.get(norm)
    migliore, punteggio = None, 0.0
    for valore, testo in opzioni:
        if not valore or not testo:
            continue
        tn, vn = normalizza(testo), normalizza(valore)
        if norm == vn or cercato.upper() == valore.upper():
            return valore
        if norm == tn:
            return valore
        if tn.startswith(norm):
            p = len(norm) / max(len(tn), 1)
        elif vn.startswith(norm):
            p = len(norm) / max(len(vn), 1) * 0.9
        elif norm and norm in tn:
            p = len(norm) / max(len(tn), 1) * 0.6
        elif alias and (tn == alias or tn.startswith(alias) or alias in tn):
            p = len(alias) / max(len(tn), 1) * 0.5
        else:
            continue
        if p > punteggio:
            migliore, punteggio = valore, p
    return migliore


def opzione_per_belfiore(opzioni: list[tuple[str, str]], belfiore: str | None) -> str | None:
    """Le voci dei comuni di SISTER valgono «BELFIORE#NOME#0#0» (da visura-api)."""
    if not belfiore:
        return None
    prefisso = belfiore.strip().upper() + "#"
    for valore, _testo in opzioni:
        if valore and valore.upper().startswith(prefisso):
            return valore
    return None


async def _opzioni(pagina, selettore: str) -> list[tuple[str, str]]:
    return await pagina.eval_on_selector(
        selettore,
        "s => Array.from(s.options).map(o => [o.value, (o.textContent || '').trim()])",
    )


# ---------------------------------------------------------------------------
# Passi elementari
# ---------------------------------------------------------------------------


async def _carica(pagina) -> None:
    try:
        await pagina.wait_for_load_state("domcontentloaded", timeout=ATTESA_NAVIGAZIONE_MS)
    except Exception:
        pass


async def _c_e(pagina_o_riga, selettore: str) -> bool:
    try:
        return await pagina_o_riga.locator(selettore).count() > 0
    except Exception:
        return False


async def _primo(pagina, selettori) -> str | None:
    for sel in (selettori if isinstance(selettori, (tuple, list)) else (selettori,)):
        if await _c_e(pagina, sel):
            return sel
    return None


async def _clic(pagina, selettore: str) -> None:
    await pagina.locator(selettore).first.click(timeout=ATTESA_ELEMENTO_MS)
    await _carica(pagina)


async def _aspetta(pagina, selettore: str, cosa: str) -> None:
    try:
        await pagina.locator(selettore).first.wait_for(state="attached", timeout=ATTESA_ELEMENTO_MS)
    except Exception:
        raise ErroreFlusso(f"pagina inattesa: manca {cosa}") from None


async def apri_servizio(pagina, url: str) -> None:
    await pagina.goto(url, wait_until="domcontentloaded", timeout=60000)
    # informativa da confermare una volta per sessione (da visura-api)
    if await _c_e(pagina, portale.SEL_CONFERMA_LETTURA):
        await _clic(pagina, portale.SEL_CONFERMA_LETTURA)
        await pagina.goto(url, wait_until="domcontentloaded", timeout=60000)


# ---------------------------------------------------------------------------
# SISTER: ricerca per immobile (da visura-api, run_visura)
# ---------------------------------------------------------------------------


async def compila_ricerca(pagina, el: dict, diario: Diario = _niente) -> None:
    await _aspetta(pagina, portale.SEL_PROVINCIA, "la scelta della provincia")
    opzioni = await _opzioni(pagina, portale.SEL_PROVINCIA)
    valore = migliore_opzione(opzioni, nome_provincia(el.get("provincia")) or "")
    if not valore:
        raise ErroreFlusso(f"provincia «{el.get('provincia')}» non trovata in SISTER")
    await pagina.locator(portale.SEL_PROVINCIA).select_option(valore)
    await _clic(pagina, portale.SEL_APPLICA_PROVINCIA)
    if await _c_e(pagina, portale.SEL_LINK_IMMOBILE):
        await _clic(pagina, portale.SEL_LINK_IMMOBILE)
    await _aspetta(pagina, portale.SEL_COMUNE, "la scelta del comune")
    if await _c_e(pagina, portale.SEL_TIPO_CATASTO):
        await pagina.locator(portale.SEL_TIPO_CATASTO).select_option(el["catasto"])
    opzioni = await _opzioni(pagina, portale.SEL_COMUNE)
    comune = opzione_per_belfiore(opzioni, el.get("belfiore")) or migliore_opzione(opzioni, el.get("comune") or "")
    if not comune:
        raise ErroreFlusso(f"comune «{el.get('comune') or el.get('belfiore')}» non trovato in SISTER")
    await pagina.locator(portale.SEL_COMUNE).select_option(comune)
    if el.get("sezione"):
        if await _c_e(pagina, portale.SEL_APRI_SEZIONE):
            await _clic(pagina, portale.SEL_APRI_SEZIONE)
        await _aspetta(pagina, portale.SEL_SEZIONE, "la scelta della sezione")
        sezione = migliore_opzione(await _opzioni(pagina, portale.SEL_SEZIONE), el["sezione"])
        if not sezione:
            raise ErroreFlusso(f"sezione «{el['sezione']}» non trovata")
        await pagina.locator(portale.SEL_SEZIONE).select_option(sezione)
    await pagina.locator(portale.SEL_FOGLIO).fill(str(el["foglio"]))
    await pagina.locator(portale.SEL_PARTICELLA).fill(str(el["particella"]))
    if el.get("subalterno") and await _c_e(pagina, portale.SEL_SUBALTERNO):
        await pagina.locator(portale.SEL_SUBALTERNO).fill(str(el["subalterno"]))
    await diario(pagina, "ricerca_compilata")
    await _clic(pagina, portale.SEL_RICERCA)
    if await _c_e(pagina, portale.SEL_CONFERMA_ASSENZA_SUB):
        await _clic(pagina, portale.SEL_CONFERMA_ASSENZA_SUB)
    await diario(pagina, "risultati_ricerca")
    testo = await pagina.inner_text("body")
    if portale.TESTO_NESSUNA_CORRISPONDENZA.lower() in testo.lower():
        raise ErroreFlusso("nessuna corrispondenza trovata in SISTER per l'immobile")


async def leggi_tabella(pagina, sel_righe: str) -> tuple[list[str], list[list[str]]]:
    """Intestazioni (dalla tabella che contiene le righe) e celle di ogni riga."""
    return await pagina.evaluate(
        """sel => {
            const righe = Array.from(document.querySelectorAll(sel));
            if (!righe.length) return [[], []];
            const tab = righe[0].closest('table');
            let th = Array.from(tab.querySelectorAll('th')).map(c => c.innerText.trim());
            const celle = righe.map(r => Array.from(r.querySelectorAll('td')).map(c => c.innerText.trim()));
            return [th, celle];
        }""",
        sel_righe,
    )


def _colonna(intestazioni: list[str], nomi: tuple) -> int | None:
    norm = [normalizza(h) for h in intestazioni]
    for nome in nomi:
        n = normalizza(nome)
        for i, h in enumerate(norm):
            if h == n:
                return i
    for nome in nomi:
        n = normalizza(nome)
        for i, h in enumerate(norm):
            if h.startswith(n):
                return i
    return None


def _num(v) -> str:
    s = str(v or "").strip().upper()
    return s.lstrip("0") or ("0" if s else "")


def righe_come_immobili(intestazioni, celle, colonne: dict) -> list[dict]:
    indici = {k: _colonna(intestazioni, nomi) for k, nomi in colonne.items()}
    immobili = []
    for riga in celle:
        imm = {}
        for k, i in indici.items():
            imm[k] = riga[i].strip() if i is not None and i < len(riga) else None
        immobili.append(imm)
    return immobili


def trova_riga(immobili: list[dict], el: dict) -> tuple[int | None, str]:
    """Indice della riga che corrisponde all'elemento (Belfiore, foglio, particella, subalterno).
    Un campo si confronta solo se la riga lo riporta e l'elemento lo indica."""
    if not immobili:
        return None, ""
    candidati = []
    for i, imm in enumerate(immobili):
        ok = True
        for k in ("belfiore", "foglio", "particella", "subalterno"):
            if imm.get(k) is None or not el.get(k):
                continue
            if _num(imm[k]) != _num(el[k]):
                ok = False
        if ok:
            candidati.append(i)
    if not candidati:
        return None, ""
    nota = f"{len(candidati)} immobili corrispondenti: usato il primo" if len(candidati) > 1 else ""
    return candidati[0], nota


async def scegli_riga_sister(pagina, el: dict) -> str:
    """Seleziona nella tabella dei risultati la riga dell'immobile; restituisce una nota."""
    if not await _c_e(pagina, portale.SEL_RIGHE_IMMOBILI):
        return ""  # nessuna tabella: il portale ha già aperto l'immobile
    intest, celle = await leggi_tabella(pagina, portale.SEL_RIGHE_IMMOBILI)
    immobili = righe_come_immobili(intest, celle, portale.COLONNE_IMMOBILI)
    indice, nota = trova_riga(immobili, el)
    if indice is None:
        raise ErroreFlusso("l'immobile non compare tra i risultati della ricerca")
    riga = pagina.locator(portale.SEL_RIGHE_IMMOBILI).nth(indice)
    scelta = riga.locator(portale.SEL_SCELTA_RIGA).first
    if await scelta.count() > 0:
        await scelta.check(timeout=ATTESA_ELEMENTO_MS)
    return nota


# ---------------------------------------------------------------------------
# Cattura dei documenti
# ---------------------------------------------------------------------------

_MIME = {
    "pdf": "application/pdf",
    "xml": "application/xml",
    "zip": "application/zip",
    "cxf": "text/plain",
    "dxf": "image/vnd.dxf",
    "tif": "image/tiff",
    "tiff": "image/tiff",
}


def tipo_file(dati: bytes, nome_suggerito: str | None, tipo_dichiarato: str | None) -> tuple[str, str]:
    """(estensione, tipo MIME) dai primi byte, dal nome suggerito o dal tipo dichiarato."""
    testa = dati[:512].lstrip(b"\xef\xbb\xbf \t\r\n")
    if testa.startswith(b"%PDF"):
        return "pdf", _MIME["pdf"]
    if testa.startswith(b"PK\x03\x04"):
        return "zip", _MIME["zip"]
    minuscolo = testa.lower()
    if minuscolo.startswith(b"<!doctype html") or minuscolo.startswith(b"<html"):
        raise ErroreFlusso("il portale ha restituito una pagina invece del documento")
    if testa.startswith(b"<?xml") or testa.startswith(b"<"):
        return "xml", _MIME["xml"]
    if nome_suggerito and "." in nome_suggerito:
        est = nome_suggerito.rsplit(".", 1)[1].lower()
        if est in _MIME:
            return est, _MIME[est]
    if tipo_dichiarato:
        for est, mime in _MIME.items():
            if tipo_dichiarato.startswith(mime):
                return est, mime
    return "bin", "application/octet-stream"


def salva(cartella: Path, nome_base: str, dati: bytes, nome_suggerito: str | None, tipo: str | None) -> FileScaricato:
    if not dati:
        raise ErroreFlusso("documento vuoto")
    est, mime = tipo_file(dati, nome_suggerito, tipo)
    nome = f"{nome_base}.{est}"
    percorso = cartella / nome
    percorso.write_bytes(dati)
    return FileScaricato(nome, percorso, len(dati), hashlib.sha256(dati).hexdigest(), mime, est)


Ripiego = Callable[[object], Awaitable[None]]
Controllo = Callable[[], Awaitable["FileScaricato | None"]]


async def cattura(
    pagina,
    azione: Callable[[], Awaitable],
    cartella: Path,
    nome_base: str,
    attesa_s: float,
    ripiego: Ripiego | None = None,
    ripiego_dopo_s: float = 3,
    controllo: Controllo | None = None,
) -> FileScaricato:
    """Esegue `azione` (un clic) e cattura il documento che ne segue, nel primo modo che arriva:
    - download di Playwright (anche da una scheda nuova);
    - risposta con un tipo da documento (PDF/XML/ZIP...) o con Content-Disposition attachment;
    - `controllo()`: verifica propria del flusso (es. pagina CheckRichiesta del canale personale);
    - `ripiego(pagina)`, una volta, dopo `ripiego_dopo_s` secondi (es. «Apri», «Documenti richiesti»)."""
    contesto = pagina.context
    scaricamenti: list = []
    risposte: list = []
    nuove: list = []

    def su_download(d):
        scaricamenti.append(d)

    def su_pagina(p):
        nuove.append(p)
        p.on("download", su_download)

    def su_risposta(r):
        try:
            tipo = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
            disp = (r.headers.get("content-disposition") or "").lower()
            if (tipo in portale.TIPI_DOCUMENTO) or "attachment" in disp:
                risposte.append(r)
        except Exception:
            pass

    pagina.on("download", su_download)
    contesto.on("page", su_pagina)
    contesto.on("response", su_risposta)
    ciclo = asyncio.get_running_loop()
    try:
        await azione()
        inizio = ciclo.time()
        prima_risposta = None
        ripiego_fatto = ripiego is None
        ultimo_controllo = 0.0
        while ciclo.time() - inizio < attesa_s:
            if scaricamenti:
                d = scaricamenti.pop(0)
                temporaneo = cartella / f"{nome_base}.part"
                await d.save_as(temporaneo)
                dati = temporaneo.read_bytes()
                temporaneo.unlink(missing_ok=True)
                return salva(cartella, nome_base, dati, d.suggested_filename, None)
            if risposte:
                if prima_risposta is None:
                    prima_risposta = ciclo.time()
                elif ciclo.time() - prima_risposta > 1.0:
                    r = risposte.pop(0)
                    prima_risposta = None
                    try:
                        dati = await r.body()
                    except Exception:
                        dati = None  # corpo non leggibile (era un download): si aspetta il download
                    if dati:
                        return salva(cartella, nome_base, dati, _nome_da_disposizione(r), r.headers.get("content-type"))
            if controllo is not None and ciclo.time() - ultimo_controllo >= 0.5:
                ultimo_controllo = ciclo.time()
                trovato = await controllo()
                if trovato is not None:
                    return trovato
            if not ripiego_fatto and ciclo.time() - inizio > ripiego_dopo_s:
                ripiego_fatto = True
                try:
                    await ripiego(pagina)
                except Exception as e:
                    log.info("Ripiego non riuscito (%s)", type(e).__name__)
            await asyncio.sleep(0.1)
        raise ErroreFlusso(f"nessun documento ricevuto entro {int(attesa_s)} s")
    finally:
        pagina.remove_listener("download", su_download)
        contesto.remove_listener("page", su_pagina)
        contesto.remove_listener("response", su_risposta)
        for p in nuove:
            try:
                if not p.is_closed():
                    await p.close()
            except Exception:
                pass


def _nome_da_disposizione(r) -> str | None:
    disp = r.headers.get("content-disposition") or ""
    m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)\"?", disp, re.I)
    return m.group(1) if m else None


async def _apri_documento_sister(pagina) -> None:
    """Ripiego SISTER: il documento non parte da sé ma c'è un collegamento «Apri»/«Salva»."""
    sel = await _primo(pagina, portale.SEL_APRI_DOCUMENTO)
    if sel:
        await pagina.locator(sel).first.click(timeout=ATTESA_ELEMENTO_MS)


# ---------------------------------------------------------------------------
# Esecuzione delle ricette
# ---------------------------------------------------------------------------


async def _abilitato(loc) -> bool:
    try:
        return await loc.is_enabled()
    except Exception:
        return False


async def esegui_passi(pagina, passi, cartella: Path, nome_base: str, attesa_s: float,
                       variante: str = "analitica", diario: Diario = _niente) -> list[FileScaricato]:
    file: list[FileScaricato] = []
    for passo in passi:
        tipo, sel = passo[0], passo[1]
        if isinstance(sel, dict):
            sel = sel.get(variante) or next(iter(sel.values()))
        if tipo == "clic":
            if not await _c_e(pagina, sel) or not await _abilitato(pagina.locator(sel).first):
                raise NonDisponibile(f"il portale non offre il comando ({sel})")
            await _clic(pagina, sel)
            await _fine_attesa(pagina)
        elif tipo == "clic_se_c_e":
            if await _c_e(pagina, sel):
                await _clic(pagina, sel)
        elif tipo == "spunta_se_c_e":
            if await _c_e(pagina, sel):
                await pagina.locator(sel).first.check(timeout=ATTESA_ELEMENTO_MS)
        elif tipo == "seleziona":
            valore = passo[2]
            if not await _c_e(pagina, sel):
                raise NonDisponibile(f"il portale non offre la scelta ({sel})")
            opzioni = await _opzioni(pagina, sel)
            scelto = next((v for v, t in opzioni if v.upper() == valore.upper() or t.upper() == valore.upper()), None)
            if scelto is None:
                raise NonDisponibile(f"il portale non offre il formato {valore}")
            await pagina.locator(sel).select_option(scelto)
        elif tipo == "scarica":
            if not await _c_e(pagina, sel):
                raise NonDisponibile(f"il portale non offre il documento ({sel})")
            n = await pagina.locator(sel).count()
            for k in range(n):
                await diario(pagina, f"prima_di_scaricare_{k + 1}")
                nome = nome_base if n == 1 else f"{nome_base}_{k + 1}"
                bersaglio = pagina.locator(sel).nth(k)
                file.append(await cattura(
                    pagina, lambda b=bersaglio: b.click(timeout=ATTESA_ELEMENTO_MS), cartella, nome, attesa_s,
                    ripiego=_apri_documento_sister, ripiego_dopo_s=3,
                ))
                if k + 1 < n and await pagina.locator(sel).count() <= k + 1:
                    break  # la pagina è cambiata: niente altri collegamenti
        elif tipo == "richiesta":
            bersaglio = pagina.locator(sel).first
            if not await _c_e(pagina, sel) or not await _abilitato(bersaglio):
                raise NonDisponibile(f"il portale non offre il documento ({sel})")
            await diario(pagina, "prima_della_richiesta")
            file.append(await richiesta_personale(pagina, bersaglio, cartella, nome_base, attesa_s, diario))
        else:
            raise ValueError(f"passo sconosciuto: {tipo}")
    return file


def ricetta(canale: str, documento: str, catasto: str) -> portale.Ricetta:
    r = portale.RICETTE.get(canale, {}).get(documento)
    if r is None:
        raise NonDisponibile(
            "la Consultazione personale non offre questo documento" if canale == "personale"
            else "documento non offerto da questo canale"
        )
    if catasto not in r.catasti:
        raise NonDisponibile(r.nota_non_disponibile or "documento non previsto per questo catasto")
    return r


async def scarica_sister(pagina, el: dict, documento: str, cartella: Path, nome_base: str, attesa_s: float,
                         diario: Diario = _niente, variante: str = "analitica") -> tuple[list[FileScaricato], str]:
    r = ricetta("sister", documento, el["catasto"])
    await apri_servizio(pagina, r.url)
    nota = ""
    if r.ricerca:
        await compila_ricerca(pagina, el, diario)
        nota = await scegli_riga_sister(pagina, el)
    file = await esegui_passi(pagina, r.passi, cartella, nome_base, attesa_s, variante, diario)
    return file, nota


# ---------------------------------------------------------------------------
# Consultazione personale (ricognizione del 19/12/2026)
# ---------------------------------------------------------------------------


async def _fine_attesa(pagina) -> None:
    """Aspetta che lo spinner della Consultazione personale sparisca (se c'è)."""
    try:
        if await pagina.locator(portale.SEL_PERSONALE_ATTESA).count() > 0:
            await pagina.locator(portale.SEL_PERSONALE_ATTESA).first.wait_for(state="hidden", timeout=60000)
    except Exception:
        pass


def immobile_da_onclick(onclick: str | None) -> dict | None:
    """setHiddenFields("id#id#cat#foglio#particella#belfiore#sezione#sub#?#comune","F") → dati."""
    m = re.search(portale.RE_PERSONALE_IMMOBILE, onclick or "")
    if not m:
        return None
    valore, cat = m.group(2), m.group(3)
    parti = valore.split("#")
    parti += [""] * (len(portale.CAMPI_PERSONALE_IMMOBILE) - len(parti))
    d = {k: parti[i].strip() for i, k in enumerate(portale.CAMPI_PERSONALE_IMMOBILE)}
    # 21/12/2026: nei comuni con sezioni il foglio arriva come «RA/46» (sezione/foglio)
    # 21/12/2026: per i terreni il 7° campo è spesso un numero (2449, 53000…) che NON è la sezione (le sezioni sono
    # lettere: la visura per soggetto riporta «A», «B» o niente): si tiene a parte
    codice = None
    if d["sezione"].isdigit():
        codice, d["sezione"] = d["sezione"], ""
    if "/" in d["foglio"] and not d["sezione"]:
        d["sezione"], d["foglio"] = (x.strip() for x in d["foglio"].split("/", 1))
    return {
        "id_immobile": d["id_immobile"],
        "valore": valore,
        **({"codice_portale": codice} if codice else {}),
        "catasto": (d["catasto"] or cat).upper(),
        "foglio": d["foglio"],
        "particella": d["particella"],
        "belfiore": d["belfiore"].upper() or None,
        "sezione": d["sezione"] or None,
        "subalterno": d["subalterno"] or None,
        "comune": d["comune"] or None,
    }


def denominazione_omonimo(onclick: str | None) -> str:
    """add_omonimoSel("id~0~DENOMINAZIONE~SEDE~CF") → «DENOMINAZIONE» (vista il 21/12/2026)."""
    import html as _html

    m = re.search(portale.RE_PERSONALE_OMONIMO, onclick or "")
    parti = _html.unescape(m.group(1)).split("~") if m else []
    return parti[2].strip() if len(parti) > 2 else ""


async def _omonimi(pagina) -> list[str]:
    """Le denominazioni della pagina degli omonimi (21/12/2026: un ente compare con più nomi simili, stesso codice
    fiscale), una per pulsante «Ricerca»."""
    try:
        valori = await pagina.eval_on_selector_all(portale.SEL_PERSONALE_OMONIMO, "els => els.map(e => e.getAttribute('onclick') || '')")
    except Exception:
        return []
    return [denominazione_omonimo(v) or f"denominazione {i + 1}" for i, v in enumerate(valori)]


async def _vai_alle_province(pagina, diario: Diario = _niente, omonimo: int = 0, albero: dict | None = None) -> None:
    """Dispatcher → nota informativa → Omonimi → elenco delle province.

    Il portale cambia pagina con reindirizzamenti e invii di moduli: dopo ogni clic non basta
    controllare la pagina subito (la nuova può non essere ancora arrivata, 19/12/2026: l'elenco
    risultava «non trovato» mentre il browser era ancora su «Omonimi»). Si procede a passi: finché
    non compare l'elenco delle province, si fa l'azione che la pagina corrente chiede, si aspetta
    che la pagina cambi e si ricontrolla, entro un tempo massimo.
    """
    await pagina.goto(portale.URL_PERSONALE, wait_until="domcontentloaded", timeout=60000)
    scadenza = asyncio.get_running_loop().time() + TEMPO_MAX_PROVINCE_S
    fatti: dict[str, int] = {}
    passo = 0
    while asyncio.get_running_loop().time() < scadenza:
        await _fine_attesa(pagina)
        if await _c_e(pagina, portale.SEL_PERSONALE_IMMOBILI_PROVINCIA):
            await diario(pagina, "province")
            return
        azione = None
        if await _c_e(pagina, portale.SEL_PERSONALE_CONFERMA_LETTURA):
            azione = "conferma_lettura"
        elif await _c_e(pagina, portale.SEL_PERSONALE_RICERCA_PROVINCE):
            azione = "ricerca_province"
        if azione and fatti.get(azione, 0) < 3:
            passo += 1
            await diario(pagina, f"province_passo_{passo}_{azione}")
            fatti[azione] = fatti.get(azione, 0) + 1
            url_prima = pagina.url
            if azione == "ricerca_province":
                # denominazioni dell'ente (omonimi), un pulsante «Ricerca» ciascuna: si preme quello della denominazione
                # chiesta (21/12/2026; prima: sempre il primo pulsante «Ricerca»)
                pulsanti = pagina.locator(portale.SEL_PERSONALE_OMONIMO)
                n = await pulsanti.count()
                if albero is not None and "omonimi" not in albero:
                    albero["omonimi"] = await _omonimi(pagina) if n else []
                if n:
                    if omonimo >= n:
                        raise ErroreFlusso(f"denominazione {omonimo + 1} non trovata: la pagina ne ha {n}")
                    await pulsanti.nth(omonimo).click(timeout=ATTESA_ELEMENTO_MS)
                    await _dopo_invio(pagina, url_prima)
                    continue
                if omonimo > 0:
                    raise ErroreFlusso("la pagina degli omonimi non ha più denominazioni")
                sel = portale.SEL_PERSONALE_RICERCA_PROVINCE
            else:
                sel = portale.SEL_PERSONALE_CONFERMA_LETTURA
            await pagina.locator(sel).first.click(timeout=ATTESA_ELEMENTO_MS)
            await _dopo_invio(pagina, url_prima)
            continue
        await pagina.wait_for_timeout(1000)
    await diario(pagina, "province_non_trovate")
    titolo = ""
    try:
        titolo = (await pagina.title()).strip()
    except Exception:
        pass
    raise ErroreFlusso(
        "elenco delle province della Consultazione personale non trovato"
        + (f" (pagina: «{titolo}»)" if titolo else "")
    )


async def _dopo_invio(pagina, url_prima: str) -> None:
    """Aspetta che, dopo un clic che invia un modulo, il portale carichi la pagina nuova."""
    try:
        await pagina.wait_for_url(lambda u: u != url_prima, timeout=ATTESA_NAVIGAZIONE_MS)
    except Exception:
        pass  # stessa URL (POST sulla stessa azione): basta l'attesa del caricamento
    try:
        await pagina.wait_for_load_state("load", timeout=ATTESA_NAVIGAZIONE_MS)
    except Exception:
        pass
    await pagina.wait_for_timeout(800)


async def _nomi_province(pagina) -> list[str]:
    return await pagina.eval_on_selector_all(
        portale.SEL_PERSONALE_IMMOBILI_PROVINCIA,
        """(bottoni, selRiga) => bottoni.map(b => {
            const r = b.closest(selRiga); const c = r ? r.querySelector('td') : null;
            return c ? c.innerText.trim() : '';
        })""",
        portale.SEL_PERSONALE_RIGA_PROVINCIA,
    )


async def _immobili_in_pagina(pagina) -> list[dict | None]:
    valori = await pagina.eval_on_selector_all(
        portale.SEL_PERSONALE_SELEZIONA, "els => els.map(e => e.getAttribute('onclick') || '')"
    )
    return [immobile_da_onclick(v) for v in valori]


# 21/12/2026: le colonne visibili della riga di ogni immobile (indirizzo, categoria, classe, consistenza, rendita,
# diritto…): l'intestazione della tabella dà i nomi; senza intestazione «colonna_N». Non si conoscono ancora i nomi
# esatti delle colonne del portale: si prendono tutte.
_JS_RIGHE = """(bottoni) => bottoni.map(b => {
    const tr = b.closest('tr');
    if (!tr) return null;
    const tab = tr.closest('table');
    let intest = [];
    if (tab) {
        const th = tab.querySelectorAll('thead th');
        intest = Array.from(th.length ? th : (tab.querySelector('tr') || document.createElement('tr')).querySelectorAll('th'))
            .map(x => x.innerText.replace(/\\s+/g, ' ').trim());
    }
    // senza le celle dei pulsanti (Seleziona, Ispezione ipotecaria…)
    const celle = Array.from(tr.children).map(c => c.querySelector('button, input[type=submit], input[type=button]') ? null
        : c.innerText.replace(/\\s+/g, ' ').trim());
    return {intest, celle};
})"""


def dati_riga(riga: dict | None) -> dict:
    """Colonne della riga come dizionario {intestazione: valore}, senza la cella del pulsante e le celle vuote."""
    if not riga:
        return {}
    intest, celle = riga.get("intest") or [], riga.get("celle") or []
    dati = {}
    for i, v in enumerate(celle):
        if v is None or not str(v).strip():
            continue
        nome = (intest[i] if i < len(intest) and str(intest[i]).strip() else f"colonna_{i + 1}")[:60]
        dati[nome] = str(v)[:200]
    return dati


async def _righe_in_pagina(pagina) -> list[dict]:
    try:
        righe = await pagina.eval_on_selector_all(portale.SEL_PERSONALE_SELEZIONA, _JS_RIGHE)
    except Exception:
        return []
    return [dati_riga(r) for r in righe]


async def _totale_righe(pagina) -> int | None:
    """Righe in tutto secondo la pagina (campo nascosto #elencImmobTot, visto il 21/12/2026)."""
    try:
        if await pagina.locator(portale.SEL_PERSONALE_TOTALE_IMMOBILI).count():
            v = await pagina.locator(portale.SEL_PERSONALE_TOTALE_IMMOBILI).first.get_attribute("value")
            return int(v) if v and v.strip().isdigit() else None
    except Exception:
        pass
    return None


RE_PAGINE = re.compile(r"pagina\s+\d+\s+(?:di|/)\s+(\d+)|successiv[ao]|>>|›", re.I)


async def _altre_pagine(pagina) -> bool:
    """L'elenco degli immobili sembra diviso in pagine (da verificare sul portale: non visto il 19/12/2026)."""
    try:
        testo = await pagina.evaluate(
            "() => { const f = document.querySelector('form#elenco_immobili'); "
            "return (f ? f.parentElement : document.body).innerText.slice(-3000); }"
        )
    except Exception:
        return False
    m = RE_PAGINE.search(testo or "")
    if not m:
        return False
    return not (m.group(1) and m.group(1) == "1")


async def _apri_provincia(pagina, k: int, diario: Diario = _niente, con_dati: bool = False,
                          note: list | None = None, provincia: str = "") -> list[dict | None]:  # fmt: skip
    await pagina.locator(portale.SEL_PERSONALE_IMMOBILI_PROVINCIA).nth(k).click(timeout=ATTESA_ELEMENTO_MS)
    await _carica(pagina)
    await _fine_attesa(pagina)
    await diario(pagina, f"immobili_provincia_{k + 1}")
    immobili = await _immobili_in_pagina(pagina)
    if con_dati:
        righe = await _righe_in_pagina(pagina)
        for imm, dati in zip(immobili, righe + [{}] * (len(immobili) - len(righe))):
            if imm:
                imm["dati"] = dati
        lette = sum(1 for x in immobili if x)
        totale = await _totale_righe(pagina)
        if note is not None and ((totale is not None and totale > lette) or (totale is None and await _altre_pagine(pagina))):
            note.append(f"provincia {provincia or k + 1}: la pagina dice {totale if totale is not None else 'più'} immobili, "
                        f"lette {lette} righe (elenco forse diviso in pagine: da verificare)")  # fmt: skip
    return immobili


def _elemento(imm: dict, provincia: str | None) -> dict:
    el = {
        "catasto": imm["catasto"] if imm["catasto"] in ("F", "T") else "F",
        "provincia": provincia or None,
        "comune": imm.get("comune"),
        "belfiore": imm.get("belfiore"),
        "sezione": imm.get("sezione"),
        "foglio": imm["foglio"],
        "particella": imm["particella"],
        "subalterno": imm.get("subalterno"),
    }
    el["chiave"] = "-".join(str(el[k] or "") for k in ("catasto", "belfiore", "sezione", "foglio", "particella", "subalterno"))
    if imm.get("dati"):
        el["dati"] = imm["dati"]
    if imm.get("codice_portale"):
        el["codice_portale"] = imm["codice_portale"]
    return el


async def elenca_personale(pagina, diario: Diario = _niente, con_dati: bool = False, note: list | None = None,
                           albero: dict | None = None, fase=None) -> list[dict]:  # fmt: skip
    """Tutti gli immobili dell'utente come elementi del lavoro, percorrendo tutto l'albero: ogni denominazione della
    pagina degli omonimi (un ente ne ha più d'una, stesso codice fiscale) × ogni sua provincia. Lo stesso immobile sotto
    più denominazioni è un elemento solo, con le denominazioni in `soggetti`. Con `con_dati` anche le colonne visibili
    di ogni riga (`dati`); in `note` gli avvisi; in `albero` denominazioni e province percorse; `fase(testo)` riceve
    l'avanzamento (denominazione e provincia in lettura, 21/12/2026)."""
    albero = albero if albero is not None else {}
    fase = fase or (lambda _testo: None)
    fase("Lettura dell'elenco: pagina delle denominazioni")
    await _vai_alle_province(pagina, diario, 0, albero)
    nomi = albero.get("omonimi") or []
    albero["province"] = []
    elementi: list[dict] = []
    per_chiave: dict[str, dict] = {}
    for j in range(max(1, len(nomi))):
        if j > 0:
            await _vai_alle_province(pagina, diario, j)
        soggetto = nomi[j] if j < len(nomi) else None
        province = await _nomi_province(pagina)
        albero["province"].append({"soggetto": soggetto, "province": province})
        if j == 0 and con_dati:  # ricognizione: i comandi della pagina delle province (visura per soggetto? comuni?)
            try:
                albero["comandi_province"] = await pagina.evaluate(_JS_CONTROLLI, "body")
            except Exception:
                pass
        for k, provincia in enumerate(province):
            if k > 0:
                await _vai_alle_province(pagina, diario, j)
            fase(f"Lettura dell'elenco: denominazione {j + 1} di {max(1, len(nomi))}, provincia {provincia or k + 1} "
                 f"({k + 1} di {len(province)}) · {len(elementi)} immobili finora")  # fmt: skip
            for imm in await _apri_provincia(pagina, k, diario, con_dati, note, provincia):
                if not imm or not imm["foglio"] or not imm["particella"]:
                    continue
                el = _elemento(imm, provincia)
                if el["chiave"] in per_chiave:
                    gia = per_chiave[el["chiave"]]
                    if soggetto and soggetto not in gia.setdefault("soggetti", []):
                        gia["soggetti"].append(soggetto)
                    continue
                if soggetto:
                    el["soggetti"] = [soggetto]
                el["omonimo"] = j
                per_chiave[el["chiave"]] = el
                elementi.append(el)
    return elementi


async def _seleziona_in_pagina(pagina, el: dict) -> tuple[bool, str]:
    immobili = await _immobili_in_pagina(pagina)
    confronto = [imm if imm else {"foglio": "\0"} for imm in immobili]
    # nell'elenco personale si confronta anche il catasto
    for i, imm in enumerate(confronto):
        if imm.get("catasto") and el.get("catasto") and imm["catasto"] != el["catasto"]:
            confronto[i] = {"foglio": "\0"}
    indice, nota = trova_riga(confronto, el)
    if indice is None:
        return False, ""
    await pagina.locator(portale.SEL_PERSONALE_SELEZIONA).nth(indice).click(timeout=ATTESA_ELEMENTO_MS)
    try:
        await pagina.locator(portale.SEL_PERSONALE_MODALE).first.wait_for(state="visible", timeout=ATTESA_ELEMENTO_MS)
    except Exception:
        raise ErroreFlusso("la finestra dell'immobile (#modal_vis) non si è aperta") from None
    return True, nota


async def apri_immobile_personale(pagina, el: dict, diario: Diario = _niente) -> str:
    """Porta la pagina alla modale #modal_vis dell'immobile. Se siamo già nell'elenco degli
    immobili (dopo «Indietro») e l'immobile c'è, non rifà il percorso."""
    if await _c_e(pagina, portale.SEL_PERSONALE_SELEZIONA):
        trovato, nota = await _seleziona_in_pagina(pagina, el)
        if trovato:
            return nota
    # prima la denominazione in cui l'elenco l'ha trovato (`omonimo`), poi le altre; per ognuna prima la sua provincia
    albero: dict = {}
    primo = int(el.get("omonimo") or 0)
    await _vai_alle_province(pagina, diario, primo, albero)
    n_nomi = max(1, len(albero.get("omonimi") or []))
    cercata = normalizza(el.get("provincia") or "")
    giro = 0
    for j in [primo] + [x for x in range(n_nomi) if x != primo]:
        if giro > 0:
            await _vai_alle_province(pagina, diario, j)
        province = await _nomi_province(pagina)
        ordine = sorted(range(len(province)), key=lambda k: 0 if cercata and cercata in normalizza(province[k]) else 1)
        for n, k in enumerate(ordine):
            if n > 0:
                await _vai_alle_province(pagina, diario, j)
            await _apri_provincia(pagina, k, diario)
            giro += 1
            trovato, nota = await _seleziona_in_pagina(pagina, el)
            if trovato:
                await diario(pagina, "modale_immobile")
                return nota
        giro += 1
    raise ErroreFlusso("l'immobile non compare nella Consultazione personale")


_JS_CONTROLLI = """(radice) => {
    const r = document.querySelector(radice);
    if (!r) return null;
    const testo = e => (e.value || e.innerText || e.title || '').replace(/\\s+/g, ' ').trim().slice(0, 80);
    return {
        pulsanti: Array.from(r.querySelectorAll('input[type=submit], input[type=button], button'))
            .map(e => ({testo: testo(e), titolo: (e.title || '').slice(0, 120), attivo: !e.disabled})),
        scelte: Array.from(r.querySelectorAll('select')).map(s => ({nome: s.name || s.id,
            opzioni: Array.from(s.options).map(o => o.text.trim().slice(0, 60))})),
        radio: Array.from(r.querySelectorAll('input[type=radio]')).map(e => ({nome: e.name, valore: e.value})),
    };
}"""


async def visura_soggetto(pagina, omonimo: int, k: int, tipo: str, cartella: Path, nome_base: str, attesa_s: float,
                          diario: Diario = _niente) -> FileScaricato:  # fmt: skip
    """«Visura per soggetto» (sintetica o analitica) della provincia `k` della denominazione `omonimo` (21/12/2026: pulsanti
    in ogni riga della pagina delle province; il documento è pronto in pochi secondi su CheckRichiesta e resta una
    settimana nell'Archivio richieste)."""
    sel = portale.SEL_PERSONALE_VISURA_SOGGETTO.get(tipo)
    if not sel:
        raise ErroreFlusso(f"tipo di visura per soggetto sconosciuto: {tipo}")
    await _vai_alle_province(pagina, diario, omonimo)
    pulsanti = pagina.locator(sel)
    if await pulsanti.count() <= k:
        raise NonDisponibile("la pagina delle province non offre la visura per soggetto")
    return await richiesta_personale(pagina, pulsanti.nth(k), cartella, nome_base, attesa_s, diario)


async def ricognizione_personale(pagina, el: dict, diario: Diario = _niente) -> dict:
    """Che cosa offre il portale per un immobile (21/12/2026, per sapere se la visura c'è anche in XML con l'accesso
    da incaricato di un ente): i comandi della finestra dell'immobile e quelli della pagina della visura. Non chiede
    documenti. Ogni parte che non riesce resta vuota."""
    esito: dict = {"immobile": {k: el.get(k) for k in ("catasto", "comune", "foglio", "particella", "subalterno")}}
    try:
        await apri_immobile_personale(pagina, el, diario)
        esito["finestra"] = await pagina.evaluate(_JS_CONTROLLI, portale.SEL_PERSONALE_MODALE)
        await pagina.locator(portale.SEL_PERSONALE_VISURA_IMMOBILE).first.click(timeout=ATTESA_ELEMENTO_MS)
        await _carica(pagina)
        await _fine_attesa(pagina)
        await pagina.locator(portale.SEL_PERSONALE_FORM_VISURA).first.wait_for(state="visible", timeout=ATTESA_ELEMENTO_MS)
        await diario(pagina, "ricognizione_visura")
        esito["visura"] = await pagina.evaluate(_JS_CONTROLLI, portale.SEL_PERSONALE_FORM_VISURA)
        testi = " ".join(p["testo"] for p in (esito["visura"] or {}).get("pulsanti", []))
        testi += " " + " ".join(" ".join(s["opzioni"]) for s in (esito["visura"] or {}).get("scelte", []))
        esito["xml"] = bool(re.search(r"\bxml\b", testi, re.I))
    except Exception as e:
        esito["errore"] = f"{type(e).__name__}: {str(e).splitlines()[0][:150] if str(e) else ''}".strip(": ")
    # l'area «Documenti richiesti»: colonne, righe e testo (quanto tempo tiene i documenti, quanti ne accetta)
    try:
        if await _c_e(pagina, portale.SEL_PERSONALE_DOCUMENTI_RICHIESTI):
            await pagina.locator(portale.SEL_PERSONALE_DOCUMENTI_RICHIESTI).first.click(timeout=ATTESA_ELEMENTO_MS)
            await _carica(pagina)
            await _fine_attesa(pagina)
            await diario(pagina, "ricognizione_documenti_richiesti")
            esito["documenti_richiesti"] = await pagina.evaluate(
                """() => { const t = document.querySelector('table');
                    return {intestazioni: t ? Array.from(t.querySelectorAll('th')).map(x => x.innerText.trim()) : [],
                            righe: t ? t.querySelectorAll('tr:has(td)').length : 0,
                            testo: document.body.innerText.replace(/\\s+/g, ' ').trim().slice(0, 1500)}; }"""
            )
    except Exception as e:
        esito["errore_documenti_richiesti"] = type(e).__name__
    return esito


_JS_SALVA = """async ([selForm, azione, campo, metodo]) => {
    const f = document.querySelector(selForm);
    if (!f) return null;
    const dati = new URLSearchParams(new FormData(f));
    dati.set(campo, metodo);
    const r = await fetch(new URL(azione, location.href).href, {
        method: 'POST', body: dati, credentials: 'include',
        headers: {'Content-Type': 'application/x-www-form-urlencoded'}});
    const b = new Uint8Array(await r.arrayBuffer());
    let s = '';
    for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000));
    return {stato: r.status, tipo: r.headers.get('content-type') || '',
            disp: r.headers.get('content-disposition') || '', dati: btoa(s)};
}"""


async def _salva_richiesta(pagina, cartella: Path, nome_base: str) -> FileScaricato:
    """Pagina CheckRichiesta pronta: POST del form con metodo=Salva dentro la pagina (stessi
    cookie) e controllo che sia un PDF; ripiego: clic su «Salva» con il download di Playwright."""
    import base64

    try:
        esito = await pagina.evaluate(
            _JS_SALVA,
            [portale.SEL_PERSONALE_FORM_RICHIESTE, portale.PERSONALE_AZIONE_SALVA,
             portale.PERSONALE_CAMPO_METODO, portale.PERSONALE_METODO_SALVA],
        )
    except Exception as e:
        log.info("Salva con fetch non riuscito (%s): provo il download", type(e).__name__)
        esito = None
    if esito and esito.get("stato") == 200:
        dati = base64.b64decode(esito.get("dati") or "")
        if dati.lstrip()[:4] == b"%PDF":
            m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)\"?", esito.get("disp") or "", re.I)
            return salva(cartella, nome_base, dati, m.group(1) if m else None, esito.get("tipo"))
        log.info("Salva con fetch: la risposta non è un PDF, provo il download")
    if not await _c_e(pagina, portale.SEL_PERSONALE_SALVA):
        raise ErroreFlusso("pulsante «Salva» non trovato nella pagina della richiesta")
    return await cattura(
        pagina, lambda: pagina.locator(portale.SEL_PERSONALE_SALVA).first.click(timeout=ATTESA_ELEMENTO_MS),
        cartella, nome_base, 60,
    )


async def _documenti_richiesti(pagina) -> None:
    """Ripiego: apre «Documenti richiesti» (Archivio richieste) e il documento più recente (prima riga). 21/12/2026: la
    visura di mappa arriva nell'archivio dopo ~45 s; finché la prima riga non è «Espletata» o «Prelevata» si ricarica
    l'archivio (al massimo 60 s); una riga «Non evadibile» è un errore."""
    if not await _c_e(pagina, portale.SEL_PERSONALE_DOCUMENTI_RICHIESTI):
        return
    await _clic(pagina, portale.SEL_PERSONALE_DOCUMENTI_RICHIESTI)
    for _ in range(12):
        try:
            stato = (await pagina.locator("table tr:has(td)").first.inner_text(timeout=5000)).lower()
        except Exception:
            stato = ""
        if "non evadibile" in stato:
            raise ErroreFlusso("il portale segnala: richiesta non evadibile")
        if not stato or "espletat" in stato or "prelevat" in stato:
            break
        await pagina.wait_for_timeout(5000)
        try:
            await pagina.reload(wait_until="domcontentloaded", timeout=30000)
        except Exception:
            pass
    sel = await _primo(pagina, portale.SEL_PERSONALE_DOCUMENTO_RECENTE)
    if sel:
        await pagina.locator(sel).first.click(timeout=ATTESA_ELEMENTO_MS)


async def richiesta_personale(pagina, bersaglio, cartella: Path, nome_base: str, attesa_s: float,
                              diario: Diario = _niente) -> FileScaricato:
    """Clic sul pulsante del documento; poi, nel primo modo che arriva: pagina CheckRichiesta
    (pronta → Salva; in elaborazione → ricarica; errore → esito errore), download diretto,
    risposta PDF in una scheda nuova, «Documenti richiesti» come ultimo ripiego."""
    stato = {"ultima_ricarica": 0.0, "registrata": False}
    ciclo = asyncio.get_running_loop()

    async def controllo():
        if not re.search(portale.RE_PERSONALE_CHECK_RICHIESTA, pagina.url or ""):
            return None
        try:
            testo = await pagina.inner_text("body", timeout=5000)
        except Exception:
            return None
        if not stato["registrata"]:
            stato["registrata"] = True
            await diario(pagina, "check_richiesta")
        if portale.TESTO_RICHIESTA_PRONTA.lower() in testo.lower():
            file = await _salva_richiesta(pagina, cartella, nome_base)
            await _indietro_richiesta(pagina)
            return file
        minuscolo = testo.lower()
        if any(t in minuscolo for t in portale.TESTI_RICHIESTA_ERRORE):
            riga = next((r.strip() for r in testo.splitlines() if any(t in r.lower() for t in portale.TESTI_RICHIESTA_ERRORE)), "")
            raise ErroreFlusso(f"il portale segnala: {riga[:200]}")
        # in elaborazione: ricarica ogni tanto
        if ciclo.time() - stato["ultima_ricarica"] >= portale.RICARICA_RICHIESTA_S:
            stato["ultima_ricarica"] = ciclo.time()
            if stato["ultima_ricarica"] and stato.get("vista"):
                try:
                    await pagina.reload(wait_until="domcontentloaded", timeout=30000)
                except Exception:
                    pass
            stato["vista"] = True
        return None

    return await cattura(
        pagina, lambda: bersaglio.click(timeout=ATTESA_ELEMENTO_MS), cartella, nome_base, attesa_s,
        ripiego=_documenti_richiesti, ripiego_dopo_s=portale.ATTESA_PRIMA_DEL_RIPIEGO_S, controllo=controllo,
    )


async def _indietro_richiesta(pagina) -> None:
    """«Indietro» dalla pagina della richiesta: torna all'elenco degli immobili."""
    try:
        if await _c_e(pagina, portale.SEL_PERSONALE_INDIETRO_RICHIESTA):
            await _clic(pagina, portale.SEL_PERSONALE_INDIETRO_RICHIESTA)
    except Exception:
        pass


async def scarica_personale(pagina, el: dict, documento: str, cartella: Path, nome_base: str, attesa_s: float,
                            diario: Diario = _niente, variante: str = "analitica") -> tuple[list[FileScaricato], str]:
    r = ricetta("personale", documento, el["catasto"])
    nota = await apri_immobile_personale(pagina, el, diario)
    file = await esegui_passi(pagina, r.passi, cartella, nome_base, attesa_s, variante, diario)
    return file, nota


async def scarica(pagina, canale: str, el: dict, documento: str, cartella: Path, nome_base: str, attesa_s: float,
                  diario: Diario = _niente, variante: str = "analitica"):
    if canale == "sister":
        return await scarica_sister(pagina, el, documento, cartella, nome_base, attesa_s, diario, variante)
    return await scarica_personale(pagina, el, documento, cartella, nome_base, attesa_s, diario, variante)
