"""Bandi del PR FESR dell'Emilia-Romagna aperti agli enti pubblici, best effort.

Il sito https://fesr.regione.emilia-romagna.it è un Plone 6 (Volto): la pagina «Bandi 2021-2027»
(https://fesr.regione.emilia-romagna.it/opportunita/opportunita-di-finanziamento/bandi-21-27) è un
elenco del tipo di contenuto «Bando» (design.plone.contenttypes) e i dati stanno nell'API REST:

    GET https://fesr.regione.emilia-romagna.it/++api++/@search?portal_type=Bando&metadata_fields=_all
        &sort_on=scadenza_bando&sort_order=descending&b_size=200       (Accept: application/json)

Ogni elemento ha `title`, `description`, `getURL`, `apertura_bando`, `scadenza_bando` (ISO),
`destinatari_bando` (es. «Enti pubblici», «Piccole imprese»...), `bando_state`
(`open` Attivo, `scheduled` Programmato, `inProgress` In corso = domande chiuse e istruttoria in
corso, `closed` Chiuso) e `Subject` (es. «Pr Fesr 2021-2027», «energia»). Esame dell'11/12/2026: 142
bandi, 28 con «Enti pubblici» tra i destinatari, nessuno aperto in quel momento.

Si tengono solo i bandi con gli enti pubblici tra i destinatari; quelli aperti o programmati con
la scadenza non passata sono novità **già confermate** (origine notturno: dati della pagina
ufficiale, che scadono), quelli già noti tornano comunque per aggiornarne stato e scadenza.
Le parole chiave degli elenchi si cercano in titolo, descrizione e argomenti (Subject).
"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from common.specialistica.raccoglitori import Contesto, Novita, scarica_json

SITO = "https://fesr.regione.emilia-romagna.it"
API = (f"{SITO}/++api++/@search?portal_type=Bando&metadata_fields=_all&sort_on=scadenza_bando"
       "&sort_order=descending&b_size=200")
PAGINA = f"{SITO}/opportunita/opportunita-di-finanziamento/bandi-21-27"
REGIONE = "emilia_romagna"
ROMA = ZoneInfo("Europe/Rome")

STATI = {"open": "aperto", "scheduled": "in_arrivo", "inProgress": "chiuso", "closed": "chiuso"}
DESTINATARI = {
    "enti pubblici": "enti_pubblici", "micro imprese": "imprese", "piccole imprese": "imprese",
    "medie imprese": "imprese", "grandi imprese": "imprese", "confidi": "imprese",
    "università": "universita_ricerca", "enti, organismi e laboratori di ricerca": "universita_ricerca",
    "scuole": "scuole", "enti di formazione": "altri", "soggetti accreditati": "altri",
    "enti del terzo settore": "terzo_settore", "liberi professionisti": "professionisti",
}  # fmt: skip


def giorno(valore: str | None) -> str | None:
    """Data (aaaa-mm-gg, ora di Roma) da un valore ISO dell'API ('2027-02-16T12:00:00+00:00')."""
    if not valore or valore == "None":
        return None
    try:
        d = datetime.fromisoformat(str(valore).replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is not None:
        d = d.astimezone(ROMA)
    return d.date().isoformat()


def destinatari(valori: list[str] | None) -> list[str]:
    uscita: list[str] = []
    for v in valori or []:
        codice = DESTINATARI.get(str(v).strip().lower(), "altri")
        if codice not in uscita:
            uscita.append(codice)
    return uscita


def stato_bando(elemento: dict, oggi: date) -> str:
    stato = elemento.get("bando_state") or []
    stato = STATI.get(stato[0] if isinstance(stato, list) and stato else str(stato), None)
    scadenza = giorno(elemento.get("scadenza_bando"))
    if scadenza and scadenza < oggi.isoformat():
        return "chiuso"
    if stato is None:  # stato non indicato: dalle date
        apertura = giorno(elemento.get("apertura_bando"))
        stato = "in_arrivo" if apertura and apertura > oggi.isoformat() else "aperto"
    return stato


def programma(soggetti: list[str] | None) -> str | None:
    for s in soggetti or []:
        t = str(s).strip()
        if t.lower().startswith(("pr fesr", "por fesr")):
            return t.replace("Pr Fesr", "PR FESR").replace("Por Fesr", "POR FESR")
    return None


def novita_da(elementi: list[dict], ctx: Contesto, oggi: date) -> list[Novita]:
    uscita: list[Novita] = []
    for x in elementi:
        url = str(x.get("getURL") or x.get("@id") or "").strip()
        titolo = " ".join(str(x.get("title") or x.get("Title") or "").split())
        dest = destinatari(x.get("destinatari_bando"))
        if not url.startswith("http") or not titolo or "enti_pubblici" not in dest:
            continue
        stato = stato_bando(x, oggi)
        noto = url in ctx.url_noti
        if not noto and stato not in ("aperto", "in_arrivo"):
            continue
        descrizione = " ".join(str(x.get("description") or "").split())
        soggetti = [str(s) for s in x.get("Subject") or []]
        parole = ctx.corrisponde(titolo, descrizione, " ".join(soggetti))
        if ctx.parole_chiave and not parole and not noto:
            continue
        prog = programma(soggetti)
        uscita.append(Novita(
            "fesr_er_bandi", "bando", f"Regione Emilia-Romagna – {prog or 'FESR'} – bando «{titolo}»"[:480], url,
            descrizione or titolo, giorno(x.get("effective") or x.get("EffectiveDate")), parole,
            categoria="documento", regione=REGIONE, fonte="fesr_er", confermata=True,
            scadenza=giorno(x.get("scadenza_bando")), apertura=giorno(x.get("apertura_bando")), destinatari=dest,
            stato_bando=stato, programma=prog))  # fmt: skip
    return uscita


async def raccogli(ctx: Contesto) -> list[Novita]:
    """Bandi dall'API (le `pagine` degli elenchi, la pagina dei bandi e il calendario degli inviti,
    restano come riferimento per l'amministratore: i dati sono quelli dell'API)."""
    dati = await scarica_json(ctx, API)
    elementi = dati.get("items") if isinstance(dati, dict) else None
    if elementi is None:
        raise ValueError("API dei bandi FESR: risposta senza «items»")
    novita = novita_da(elementi, ctx, date.today())
    ctx.stato["ultimo"] = date.today().isoformat()
    ctx.stato["bandi_letti"] = len(elementi)
    return novita[: ctx.max_novita]
