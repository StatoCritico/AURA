"""Motore delle relazioni guidate (31/12/2026, progettazione/aura_redazione.md).

Una relazione passa per: domande → raccolta dei dati → scrittura, una sezione per volta → revisione → archivio. Avanza **a passi** (`avanza`):
ogni chiamata raccoglie i dati o scrive una sezione e salva. La chiama il browser (o una macro) finché serve: niente coda, chi chiude la pagina
riprende dal passo in cui era, e ogni passo lavora con i permessi di chi l'ha chiesto. I tipi di documento sono in base.MODULI.

Prima di chiamare il modello o Normattiva la transazione si chiude; il testo si salva solo se nel frattempo nessuno ha cambiato quella sezione.
"""

from __future__ import annotations

import json
import logging
import re
from contextlib import nullcontext
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from importlib import import_module
from typing import Any

from sqlalchemy import select

from common.llm import LlmError, testo_prompt
from common.redazione import controlli as K
from common.redazione import modelli as M
from common.relazioni import Tabella
from common.redazione.base import MODULI, Contesto, Domanda, Raccolta, Sezione, Tipo

log = logging.getLogger("common.redazione")

DA_VERIFICARE = "Da verificare: "
MASSIMO_DATI, MASSIMO_PRECEDENTI = 14_000, 9_000  # caratteri: il modello interno è piccolo
RIGHE_TABELLA = (40, 20, 10, 5)
DA_SCRIVERE, SCRITTA = "da_scrivere", "scritta"
AURA, MODELLO, UTENTE = "aura", "modello", "utente"
OPZIONI_SI_NO = {"si": True, "sì": True, "vero": True, "true": True, "1": True, "no": False, "falso": False, "false": False, "0": False}


class ErroreRelazione(Exception):
    def __init__(self, messaggio: str, stato: int = 422):
        super().__init__(messaggio)
        self.stato = stato


# --------------------------------------------------------------------------- tipi

def tipi() -> dict[str, Tipo]:
    """I tipi che ci sono: un modulo che manca o non si carica non ferma gli altri."""
    out = {}
    for codice, modulo in MODULI.items():
        try:
            out[codice] = import_module(modulo).TIPO
        except ModuleNotFoundError as e:
            if e.name != modulo:
                log.warning("Tipo di relazione %s non caricato: %s", codice, e)
        except Exception:  # noqa: BLE001
            log.exception("Tipo di relazione %s non caricato", codice)
    return out


def tipo(codice: str) -> Tipo:
    if (t := tipi().get(codice)) is None:
        raise ErroreRelazione("Tipo di relazione non disponibile", 404)
    return t


# --------------------------------------------------------------------------- valori

def italiano(v: Any) -> Any:
    """Decimal, date e veri/falsi come si scrivono in un documento, a qualunque profondità."""
    if isinstance(v, bool):
        return "sì" if v else "no"
    if isinstance(v, Decimal | float):
        d = Decimal(str(v))
        cifre = max(0, -d.normalize().as_tuple().exponent) if d.is_finite() else 0
        return f"{d:,.{0 if cifre == 0 and isinstance(v, float) else min(max(cifre, 2), 5)}f}".translate(str.maketrans(",.", ".,"))
    if isinstance(v, datetime):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, date):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, dict):
        return {str(k): italiano(x) for k, x in v.items()}
    if isinstance(v, list | tuple | set | frozenset):
        return [italiano(x) for x in v]
    return v


_MIGLIAIA = re.compile(r"-?[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?")
_DECIMALE = re.compile(r"-?\d+(?:[.,]\d+)?")
_AMBIGUO = re.compile(r"-?(?:[1-9]\d{0,2},\d{3}|0\.\d{3})")  # «1,500»: uno e mezzo o millecinquecento?


def leggi_numero(testo: str) -> tuple[Decimal, bool]:
    """(numero, ambiguo) scritto all'italiana: punti seguiti da gruppi di tre cifre = migliaia, virgola = decimali; «12.5» vale 12,5."""
    t = testo.strip().replace("€", "").replace("%", "").replace(" ", "").replace("\u00a0", "").replace("+", "")
    if _MIGLIAIA.fullmatch(t):
        return Decimal(t.replace(".", "").replace(",", ".")), False
    if not _DECIMALE.fullmatch(t):
        raise InvalidOperation
    return Decimal(t.replace(",", ".")), bool(_AMBIGUO.fullmatch(t))


def numeri_ambigui(domande: list[dict[str, Any]], risposte: dict[str, Any]) -> list[str]:
    """I numeri che si possono leggere in due modi, con quello che AURA ha letto."""
    out = []
    for d in domande:
        v = risposte.get(d["codice"])
        if d["tipo"] == "numero" and isinstance(v, str) and v.strip():
            try:
                n, dubbio = leggi_numero(v)
            except InvalidOperation:
                continue  # lo dice converti
            if dubbio:
                out.append(f"«{d['testo']}» {v.strip()} = {italiano(n)}")
    return out


# percentuali e durate fuori scala sono errori di battitura: fermati qui, o i conti con le date non reggono
_MASSIMI = (("(%", 100), ("mesi", 600), ("giorni", 36_500), ("anni", 100), ("anno del", 100))


def converti(d: dict[str, Any], valore: Any, *, ipotesi: bool = False) -> Any:
    """La risposta nel tipo della domanda; ErroreRelazione se non è valida. [ipotesi]: valore scritto dal codice, con il punto decimale."""
    if valore is None or (isinstance(valore, str) and not valore.strip()):
        return None
    tipo_, nome = d["tipo"], d["testo"]
    try:
        if tipo_ == "numero":
            n = leggi_numero(valore)[0] if isinstance(valore, str) and not ipotesi else Decimal(str(valore))
            if not n.is_finite() or abs(n) >= Decimal(10) ** 13:
                raise InvalidOperation
            massimo = next((m for parola, m in _MASSIMI if parola in nome.lower()), None)
            if massimo is not None and abs(n) > massimo:
                raise ErroreRelazione(f"Numero troppo grande a «{nome}»: {str(valore)[:60]} (al massimo {massimo})")
            return n
        if tipo_ == "data":
            t = str(valore).strip()[:10]
            return datetime.strptime(t, "%d/%m/%Y").date() if "/" in t else date.fromisoformat(t)
        if tipo_ == "si_no":
            return valore if isinstance(valore, bool) else OPZIONI_SI_NO[str(valore).strip().lower()]
    except (InvalidOperation, ValueError, KeyError) as e:
        raise ErroreRelazione(f"Risposta non valida a «{nome}»: {str(valore)[:60]}") from e
    testo = str(valore).strip()
    if tipo_ == "scelta" and testo not in {o[0] for o in d["opzioni"]}:
        raise ErroreRelazione(f"Risposta non prevista a «{nome}»: {testo[:60]}")
    if len(testo) > (20_000 if tipo_ == "testo_lungo" else 1_000):
        raise ErroreRelazione(f"Risposta troppo lunga a «{nome}»")
    return testo


def _domanda(d: Domanda) -> dict[str, Any]:
    return {"codice": d.codice, "testo": d.testo, "tipo": d.tipo, "opzioni": [list(o) for o in d.opzioni], "obbligatoria": d.obbligatoria,
            "aiuto": d.aiuto, "ipotesi": None if d.ipotesi is None else str(d.ipotesi)}  # fmt: skip


def _soggetto(r: M.RelazioneGuidata) -> dict[str, Any]:
    out: dict[str, Any] = {"domande": list(r.domande or []), "risposte": {}}
    if r.contratto_id:
        out["contratto_id"] = r.contratto_id
    if r.sede_id:
        out["sede_id"] = r.sede_id
    for d in r.domande or []:
        try:
            out["risposte"][d["codice"]] = converti(d, (r.risposte or {}).get(d["codice"]))
        except ErroreRelazione:  # le opzioni sono cambiate: la domanda torna senza risposta
            out["risposte"][d["codice"]] = None
    return out


def senza_risposta(r: M.RelazioneGuidata) -> list[dict[str, Any]]:
    """Le domande mai presentate a chi scrive: una facoltativa lasciata vuota è una risposta."""
    return [d for d in r.domande or [] if d["codice"] not in (r.risposte or {})]


# --------------------------------------------------------------------------- domande

async def _chiedi(ctx: Contesto, t: Tipo, r: M.RelazioneGuidata) -> None:
    r.domande = [_domanda(d) for d in await t.domande(ctx, _soggetto(r))]
    r.stato = M.DOMANDE if senza_risposta(r) else M.RACCOLTA


async def nuova(ctx: Contesto, codice: str, *, contratto_id: int | None = None, sede_id: int | None = None) -> M.RelazioneGuidata:
    t = tipo(codice)
    if t.soggetto == "contratto" and not contratto_id:
        raise ErroreRelazione("Scegli il contratto")
    if t.soggetto == "sede" and not sede_id and not contratto_id:
        raise ErroreRelazione("Scegli la sede")
    await _voci(ctx, t)
    if contratto_id and t.soggetto != "contratto":
        from common.redazione import contratto as C

        if not await ctx.permesso(C.SCHEDA):
            raise ErroreRelazione("Il contratto non è visibile con i tuoi permessi", 403)
        await C.leggi(ctx, contratto_id)  # 404 se non c'è
        if t.soggetto == "sede" and not sede_id:
            sede_id = await C.sede(ctx, contratto_id)
    r = M.RelazioneGuidata(ente_id=ctx.ente_id, tipo=codice, titolo=t.titolo, contratto_id=contratto_id, sede_id=sede_id, riservata=t.riservata,
                           stato=M.DOMANDE, domande=[], risposte={}, sezioni=[], mancanti=[], ipotesi=[], voci=list(t.voci), versione=1, creato_da=ctx.utente.id,
                           autore=ctx.utente.username)  # fmt: skip
    await _chiedi(ctx, t, r)
    ctx.sessione.add(r)
    await ctx.sessione.commit()
    return r


async def _voci(ctx: Contesto, t: Tipo) -> None:
    if fuori := [v for v in t.voci if not await ctx.permesso(v)]:
        from common.gruppi import VOCI_MENU

        nomi = {k: n for k, n, _ in VOCI_MENU}
        raise ErroreRelazione("Per questo documento serve almeno «Mostra» su: " + ", ".join(nomi.get(v, v) for v in fuori), 403)


async def rispondi(ctx: Contesto, r: M.RelazioneGuidata, risposte: dict[str, Any], *, numeri_confermati: bool = False) -> None:
    """Salva le risposte; se ne nascono altre domande la relazione resta in «domande», altrimenti è pronta per la raccolta. Un numero che si
    può leggere in due modi non si salva finché chi scrive non conferma."""
    t = tipo(r.tipo)
    note = {d["codice"]: d for d in r.domande}
    if estranee := set(risposte) - set(note):
        raise ErroreRelazione(f"Domande che non ci sono: {', '.join(sorted(estranee))[:200]}")
    tutte = {**(r.risposte or {}), **risposte}
    for codice, d in note.items():
        if converti(d, tutte.get(codice)) is None and d["obbligatoria"] and d["ipotesi"] is None:
            raise ErroreRelazione(f"Manca la risposta a «{d['testo']}»")
        tutte.setdefault(codice, None)
    if not numeri_confermati and (dubbi := numeri_ambigui(r.domande, risposte)):
        raise ErroreRelazione("Confermi i numeri? Ho letto: " + "; ".join(dubbi), 409)
    if r.sezioni:
        await conserva(ctx, r, "Risposte cambiate")
    r.risposte = json.loads(json.dumps(tutte, default=str))
    await _chiedi(ctx, t, r)
    await ctx.sessione.commit()


# --------------------------------------------------------------------------- raccolta

def _tabella(t: Any) -> dict[str, Any]:
    return {"titolo": t.titolo, "intestazioni": list(t.intestazioni), "righe": [["" if c is None else italiano(c) for c in riga] for riga in t.righe]}


def _sezione(s: Sezione, prima: dict[str, Any] | None = None) -> dict[str, Any]:
    fonti = [{"etichetta": f.etichetta, "voce": f.voce, "id": None if f.id is None else str(f.id), "documento": f.documento, "pagina": f.pagina} for f in s.fonti]
    x = {"id": s.id, "titolo": s.titolo, "dati": json.loads(json.dumps(italiano(s.dati), ensure_ascii=False, default=str)), "tabelle": [_tabella(t) for t in s.tabelle],
         "fonti": [f for i, f in enumerate(fonti) if f not in fonti[:i]], "istruzioni": s.istruzioni, "ripiego": s.testo, "dopo": list(s.dopo),
         "da_verificare": list(dict.fromkeys(_senza_prefisso(v) for v in s.da_verificare)), "testo": "", "avvisi": [], "tolte": [], "confermati": [], "origine": "", "stato": DA_SCRIVERE}  # fmt: skip
    if not s.istruzioni:
        x |= {"testo": s.testo, "origine": AURA, "stato": SCRITTA}
    elif prima and prima["stato"] == SCRITTA and all(prima[k] == x[k] for k in ("dati", "tabelle", "istruzioni")):
        x |= {k: prima[k] for k in ("testo", "avvisi", "tolte", "confermati", "origine", "stato")}  # dati uguali: il testo rivisto resta
    return x


def con_ipotesi(r: M.RelazioneGuidata) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """(risposte convertite, con le ipotesi al posto di quelle che mancano; ipotesi usate: domanda e valore)."""
    risposte, codici, usate = _soggetto(r)["risposte"], [], []
    for d in r.domande or []:
        if risposte.get(d["codice"]) is None and d["ipotesi"] is not None:
            risposte[d["codice"]] = v = converti(d, d["ipotesi"], ipotesi=True)
            codici.append(d["codice"])
            testo = dict(d["opzioni"]).get(d["ipotesi"]) or (format(v, "f").replace(".", ",") if isinstance(v, Decimal) else str(italiano(v)))
            usate.append({"domanda": d["testo"], "valore": testo})
    return {**risposte, "_ipotesi": codici}, usate


def _senza_prefisso(testo: str) -> str:
    return re.sub(r"^\s*da verificare:\s*", "", testo, flags=re.I)


def _e_ipotesi(testo: str, domande: list[str]) -> bool:
    return "ipotesi usata:" in testo.lower() and any(d in testo for d in domande)


async def raccogli(ctx: Contesto, r: M.RelazioneGuidata) -> None:
    t = tipo(r.tipo)
    await _voci(ctx, t)
    soggetto = _soggetto(r)
    risposte, usate = con_ipotesi(r)
    try:
        x: Raccolta = await t.raccogli(ctx, soggetto, risposte)
    except LookupError as e:
        raise ErroreRelazione(str(e.args[0]) if e.args else "Mancano dati per questo documento", 409) from e
    # un'ipotesi si dice una volta sola, nell'elenco «Ipotesi usate»
    gia = [u["domanda"] for u in usate]
    x.mancanti = [m for m in x.mancanti if not _e_ipotesi(m, gia)]
    for s in x.sezioni:
        s.da_verificare = [m for m in s.da_verificare if not _e_ipotesi(m, gia)]
    if len({s.id for s in x.sezioni}) != len(x.sezioni):
        raise ErroreRelazione("Il tipo di documento ha due sezioni con lo stesso nome", 500)
    prima = {s["id"]: s for s in r.sezioni or []}
    r.titolo, r.sottotitolo = x.titolo[:300], (x.sottotitolo or "")[:500] or None
    r.contratto_id, r.sede_id, r.fase = x.contratto_id or r.contratto_id, x.sede_id or r.sede_id, x.fase or r.fase
    r.sezioni = [_sezione(s, prima.get(s.id)) for s in x.sezioni]
    r.mancanti = list(dict.fromkeys(_senza_prefisso(m) for m in x.mancanti))
    r.ipotesi = usate
    r.voci = sorted({*r.voci, *t.voci, *getattr(ctx, "voci_lette", ())})
    r.stato = M.SCRITTURA if prossima(r) else M.PRONTA
    await ctx.sessione.commit()


def prossima(r: M.RelazioneGuidata) -> str | None:
    """La sezione da scrivere adesso: prima quelle che non aspettano il testo di un'altra."""
    da_fare = [s for s in r.sezioni or [] if s["stato"] == DA_SCRIVERE]
    mancano = {s["id"] for s in da_fare}
    return next((s["id"] for s in da_fare if not mancano & set(s["dopo"])), da_fare[0]["id"] if da_fare else None)


async def avanza(ctx: Contesto, r: M.RelazioneGuidata) -> None:
    """Un passo: la raccolta dei dati o il testo di una sezione."""
    if r.stato == M.DOMANDE:
        raise ErroreRelazione("Prima completa le domande", 409)
    if r.stato == M.RACCOLTA:
        await raccogli(ctx, r)
    elif (id_ := prossima(r)) is not None:
        await scrivi(ctx, r, id_)
    elif r.stato == M.SCRITTURA:
        r.stato = M.PRONTA
        await ctx.sessione.commit()


# --------------------------------------------------------------------------- scrittura

def trova(r: M.RelazioneGuidata, id_: str) -> dict[str, Any]:
    if (s := next((x for x in r.sezioni or [] if x["id"] == id_), None)) is None:
        raise ErroreRelazione("Sezione non trovata", 404)
    return s


def fatti(s: dict[str, Any], righe: int = RIGHE_TABELLA[0]) -> dict[str, Any]:
    out = dict(s["dati"])
    for t in s["tabelle"]:
        out[f"tabella «{t['titolo']}»"] = [dict(zip(t["intestazioni"], x, strict=False)) for x in t["righe"][:righe]]
        if len(t["righe"]) > righe:
            out[f"tabella «{t['titolo']}», righe non riportate qui"] = len(t["righe"]) - righe
    return out


def _dati_prompt(s: dict[str, Any]) -> str:
    for n in RIGHE_TABELLA:
        testo = json.dumps(fatti(s, n), ensure_ascii=False, indent=1)
        if len(testo) <= MASSIMO_DATI:
            return testo
    return testo[:MASSIMO_DATI] + "\n[... dati tagliati ...]"


_SIGLE = {"cig", "cup", "rup", "iva", "bim", "sal", "dl", "dec", "cse", "cam", "ape", "dip", "docfap"}


def _nome_dato(k: str) -> str:
    """«importo_iva» → «Importo IVA»."""
    parole = [p.upper() if p.lower() in _SIGLE else p for p in k.split("_") if p]
    nome = " ".join(parole)
    return nome[:1].upper() + nome[1:]


def _semplice(s: dict[str, Any]) -> str:
    """Testo senza modello: quello pronto o i dati uno per riga."""
    if s["ripiego"]:
        return s["ripiego"]
    righe = []
    for k, v in s["dati"].items():
        nome = _nome_dato(str(k))
        if isinstance(v, list) and v:
            righe += [f"{nome}:", *(f"- {_riga(x)}" for x in v)]
        elif v not in (None, "", [], {}):
            righe.append(f"{nome}: {_riga(v)}")
    return "\n".join(righe)


def _riga(v: Any) -> str:
    if isinstance(v, dict):
        return "; ".join(f"{str(k).replace('_', ' ')}: {_riga(x)}" for k, x in v.items() if x not in (None, "", [], {}))
    return ", ".join(_riga(x) for x in v) if isinstance(v, list) else str(v)


def _ripulisci(testo: str, titolo: str) -> str:
    righe = [r.rstrip().lstrip("#").strip() if r.lstrip().startswith("#") else r.rstrip() for r in testo.replace("**", "").strip().splitlines()]
    if righe and righe[0].strip(" :.").lower() == titolo.strip().lower():
        righe = righe[1:]
    return "\n".join("- " + r.lstrip()[2:] if r.lstrip().startswith(("* ", "• ")) else r for r in righe).strip()


async def controlla(ctx: Contesto, t: Tipo, r: M.RelazioneGuidata, s: dict[str, Any], testo: str, indicazioni: str = "", *,
                    togli: bool = False) -> tuple[str, list[dict[str, Any]], list[str]]:  # fmt: skip
    """(testo, avvisi, frasi tolte). [togli]: solo sul testo del modello, mai su quello scritto da una persona."""
    noti = [fatti(s, 100_000), s["istruzioni"], [trova(r, x)["testo"] for x in s["dopo"]], indicazioni, r.titolo, r.sottotitolo, list((r.risposte or {}).values())]
    giorno = next((d for d in [converti({"tipo": "data", "testo": ""}, (r.risposte or {}).get("data_riferimento"))] if d), None) or date.today()
    avvisi = await K.norme(ctx, testo, noti, giorno) + K.sentenze(testo, noti)
    tolte: list[str] = []
    if togli and t.togli_non_trovate:
        testo, tolte = K.senza(testo, avvisi)
        testo, altre = K.senza_percentuali(testo)
        tolte += altre
        avvisi = [a for a in avvisi if a["testo"] in testo]
    avvisi += [{"tipo": K.NUMERO, "testo": n, "motivo": "Non è nei dati raccolti", "grave": False} for n in K.numeri(testo, noti)]
    return testo, [a for a in avvisi if a["testo"] not in s["confermati"]], tolte


async def scrivi(ctx: Contesto, r: M.RelazioneGuidata, id_: str, indicazioni: str = "") -> None:
    """Il testo di una sezione, scritto dal modello sui soli suoi dati; senza modello quello pronto o l'elenco dei dati."""
    t, s = tipo(r.tipo), dict(trova(r, id_))
    if not s["istruzioni"]:
        raise ErroreRelazione("Il testo di questa sezione lo prepara AURA dai dati: si può modificare a mano")
    precedente = s["testo"]
    titolo, precedenti = r.titolo, "\n\n".join(f"{x['titolo']}\n{x['testo']}" for x in (trova(r, d) for d in s["dopo"]) if x["testo"])
    await ctx.sessione.commit()  # niente transazioni aperte durante la chiamata al modello
    if ctx.llm is None:
        testo, origine = _semplice(s), AURA
    else:
        from common.riservatezza.instradamento import con_livello
        from common.riservatezza.uscite import RISERVATO

        prompt = testo_prompt("guidata_sezione", documento=titolo, sezione=s["titolo"], istruzioni=s["istruzioni"], dati=_dati_prompt(s),
                              precedenti=precedenti[:MASSIMO_PRECEDENTI] or "(nessuna)", indicazioni=indicazioni.strip() or "(nessuna)")  # fmt: skip
        try:
            with con_livello(RISERVATO) if r.riservata else nullcontext():
                testo = _ripulisci(await ctx.llm.scrivi(testo_prompt("guidata_sistema"), prompt), s["titolo"])
        except LlmError as e:
            raise ErroreRelazione(f"Il modello non ha risposto: {e}", 502) from e
        if not testo:
            raise ErroreRelazione("Il modello non ha scritto niente: riprova", 502)
        origine = MODELLO
    s["confermati"] = []
    testo, avvisi, tolte = await controlla(ctx, t, r, s, testo, indicazioni, togli=origine == MODELLO)
    if not testo and s["ripiego"]:
        testo, origine = s["ripiego"], AURA
    await _salva(ctx, r, id_, precedente, {"testo": testo, "avvisi": avvisi, "tolte": tolte, "confermati": [], "origine": origine, "stato": SCRITTA},
                 "Sezione riscritta: " + s["titolo"])  # fmt: skip


async def modifica(ctx: Contesto, r: M.RelazioneGuidata, id_: str, *, testo: str | None = None, confermati: list[str] | None = None,
                   da_verificare: list[str] | None = None, prima: str | None = None) -> None:  # fmt: skip
    """La correzione di chi rivede. [confermati]: avvisi controllati, che non tornano; [prima]: il testo che aveva davanti."""
    s = dict(trova(r, id_))
    if prima is not None and prima != s["testo"]:
        raise ErroreRelazione("Un altro ha cambiato questa sezione: ricarica la pagina", 409)
    precedente, nuovo = s["testo"], s["testo"] if testo is None else testo.replace("\r\n", "\n").strip()
    if confermati is not None:
        s["confermati"] = list(dict.fromkeys(x.strip() for x in confermati if x.strip()))
    _, avvisi, _ = await controlla(ctx, tipo(r.tipo), r, s, nuovo)
    cambi = {"testo": nuovo, "avvisi": avvisi, "confermati": s["confermati"], "stato": SCRITTA}
    if nuovo != precedente:
        cambi["origine"] = UTENTE
    if da_verificare is not None:
        cambi["da_verificare"] = [x for x in s["da_verificare"] if x in da_verificare]
    await _salva(ctx, r, id_, precedente, cambi, "Sezione modificata: " + s["titolo"])


async def _salva(ctx: Contesto, r: M.RelazioneGuidata, id_: str, precedente: str, cambi: dict[str, Any], motivo: str) -> None:
    await ctx.sessione.refresh(r, with_for_update=True)
    ora = trova(r, id_)
    if ora["testo"] != precedente:
        await ctx.sessione.rollback()
        raise ErroreRelazione("Un altro ha cambiato questa sezione nel frattempo: ricarica la pagina", 409)
    if precedente and cambi["testo"] != precedente:
        await conserva(ctx, r, motivo)
    r.sezioni = [{**x, **cambi} if x["id"] == id_ else x for x in r.sezioni]
    r.stato = M.SCRITTURA if prossima(r) else M.PRONTA
    r.updated_at = M.adesso()
    await ctx.sessione.commit()


# --------------------------------------------------------------------------- versioni

CAMPI_VERSIONE = ("titolo", "sottotitolo", "domande", "risposte", "sezioni", "mancanti", "ipotesi")


async def conserva(ctx: Contesto, r: M.RelazioneGuidata, motivo: str) -> None:
    """Mette da parte com'è ora la relazione, prima di cambiarla."""
    ctx.sessione.add(M.VersioneRelazione(relazione_id=r.id, versione=r.versione, motivo=motivo[:200], utente=ctx.utente.username,
                                         dati={k: getattr(r, k) for k in CAMPI_VERSIONE}))  # fmt: skip
    r.versione += 1


async def versioni(ctx: Contesto, r: M.RelazioneGuidata) -> list[M.VersioneRelazione]:
    V = M.VersioneRelazione
    return list(await ctx.sessione.scalars(select(V).where(V.relazione_id == r.id).order_by(V.versione.desc())))


async def ripristina(ctx: Contesto, r: M.RelazioneGuidata, numero: int) -> None:
    V = M.VersioneRelazione
    v = await ctx.sessione.scalar(select(V).where(V.relazione_id == r.id, V.versione == numero))
    if v is None:
        raise ErroreRelazione("Versione non trovata", 404)
    await conserva(ctx, r, f"Tornata alla versione {numero}")
    for k in CAMPI_VERSIONE:
        setattr(r, k, v.dati.get(k))
    r.stato = M.SCRITTURA if prossima(r) else M.PRONTA
    await ctx.sessione.commit()


def da_rivedere(r: M.RelazioneGuidata) -> int:
    return sum(len(s["avvisi"]) + len(s["da_verificare"]) + s["testo"].count(DA_VERIFICARE.strip()) for s in r.sezioni or []) + len(r.mancanti or [])


# --------------------------------------------------------------------------- funzioni in più di un tipo, se il suo modulo le ha

def _del_modulo(codice: str, nome: str) -> Any:
    return getattr(import_module(MODULI[codice]), nome, None) if codice in tipi() else None


def ha_foglio(codice: str) -> bool:
    return _del_modulo(codice, "foglio_calcolo") is not None


def foglio(r: M.RelazioneGuidata) -> tuple[str, bytes]:
    """(nome, contenuto) del foglio di calcolo del tipo, con le risposte e le ipotesi di adesso."""
    f = _del_modulo(r.tipo, "foglio_calcolo")
    if f is None:
        raise ErroreRelazione("Questo documento non ha un foglio di calcolo", 404)
    if r.stato == M.DOMANDE:
        raise ErroreRelazione("Prima completa le domande", 409)
    try:
        return f(_soggetto(r), con_ipotesi(r)[0])
    except LookupError as e:
        raise ErroreRelazione(str(e.args[0]) if e.args else "Mancano dati per il foglio di calcolo", 409) from e


def rilievi(r: M.RelazioneGuidata) -> list[str]:
    """I controlli di qualità del tipo sui testi di adesso: si rifanno a ogni lettura, quindi dopo ogni correzione o riscrittura."""
    if not r.sezioni or prossima(r) or (f := _del_modulo(r.tipo, "verifica")) is None:
        return []
    sezioni = [Sezione(s["id"], s["titolo"], s["dati"], [Tabella(**t) for t in s["tabelle"]], testo=s["testo"], da_verificare=s["da_verificare"]) for s in r.sezioni]
    try:
        return list(f(Raccolta(r.titolo, r.sottotitolo or "", sezioni, r.mancanti, r.contratto_id, r.sede_id, r.fase), {s["id"]: s["testo"] for s in r.sezioni}))
    except Exception:  # noqa: BLE001 - un controllo che non riesce non impedisce di aprire la bozza
        log.exception("Controlli del tipo %s non riusciti", r.tipo)
        return ["Controlli di qualità non riusciti: rileggere il documento per intero"]
