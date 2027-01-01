"""Scadenze in un file di calendario (.ics) da aprire con Outlook, Google Calendar o il telefono (31/12/2026, progettazione/aura_esecuzione.md).

Formato iCalendar (RFC 5545) scritto qui, senza dipendenze: righe chiuse da CRLF e piegate a 75 ottetti, eventi di un giorno intero
(VALUE=DATE), promemoria VALARM a scelta. Solo un file da scaricare: nessun indirizzo pubblico da sottoscrivere.

Lo stesso evento ha sempre lo stesso UID: aprendo un file nuovo il calendario aggiorna la data invece di aggiungere un doppione. Chi
raccoglie le scadenze ([contratti], [verbali], [affitti], [antincendio], [manutenzione]) riusa i calcoli delle pagine e delle e-mail del
lunedì; i permessi li controlla chi chiama (api/src/routers/calendario.py)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Set
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from common.collegamenti import pagina

MAX_OTTETTI = 75
ORA_PROMEMORIA = 9  # il promemoria suona alle 9 del mattino

CATEGORIE: dict[str, tuple[str, str]] = {
    "contratti": ("Contratti", "Fine del contratto e termine per le opzioni"),
    "verbali": ("Lavori in corso", "Scadenza dei lavori, sospensioni ancora aperte"),
    "affitti": ("Affitti", "Contratti, disdette, ISTAT, imposte, rate, condomini e aste"),
    "antincendio": ("Prevenzione incendi", "Rinnovi periodici e scadenze di legge dell'adeguamento"),
    "manutenzione": ("Manutenzione", "Verifiche, controlli e rinnovi dei registri"),
    "fatture": ("Fatture da pagare", "Scadenza del pagamento delle fatture aperte"),
    "garanzie": ("Garanzie e polizze", "Polizze e fideiussioni in scadenza e adempimenti collegati"),
    "subappalti": ("Subappalti", "Termini delle autorizzazioni e documenti dei subappaltatori"),
    "finanziamenti": ("Finanziamenti", "Rendicontazioni e termini dei finanziamenti"),
}


@dataclass(frozen=True)
class Evento:
    uid: str  # stabile, senza il dominio
    data: date
    titolo: str
    categoria: str  # chiave di CATEGORIE
    dettaglio: str = ""
    url: str | None = None
    dove: str = ""  # nome della pagina, quando l'ente non ha un indirizzo


# --------------------------------------------------------------------------- formato

def testo(v: str) -> str:
    """Un valore TEXT: caratteri speciali con la barra, a capo come \\n, niente caratteri di controllo (RFC 5545, 3.3.11)."""
    v = v.replace("\r\n", "\n").replace("\r", "\n")
    v = "".join(c for c in v if c in "\n\t" or unicodedata.category(c) != "Cc")
    return v.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def piega(riga: str) -> str:
    """Al massimo 75 ottetti per riga; le continuazioni cominciano con uno spazio, senza spezzare un carattere UTF-8 (RFC 5545, 3.1)."""
    righe, corrente, lunghezza = [], "", 0
    for c in riga:
        n = len(c.encode())
        if lunghezza + n > MAX_OTTETTI:
            righe.append(corrente)
            corrente, lunghezza = " ", 1
        corrente += c
        lunghezza += n
    return "\r\n".join([*righe, corrente])


def _allarme(giorni: int, titolo: str) -> list[str]:
    """[giorni] prima, alle 9. L'evento comincia a mezzanotte: un giorno prima alle 9 sono 15 ore prima."""
    ore = giorni * 24 - ORA_PROMEMORIA
    durata = f"PT{ORA_PROMEMORIA}H" if giorni == 0 else "-P" + (f"{ore // 24}D" if ore >= 24 else "") + (f"T{ore % 24}H" if ore % 24 else "")
    return ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{testo(titolo)}", f"TRIGGER:{durata}", "END:VALARM"]


def ics(eventi: Iterable[Evento], dominio: str, promemoria: Iterable[int] = (), adesso: datetime | None = None, nome: str = "Scadenze di AURA") -> bytes:
    """Il file. [promemoria]: giorni prima. [dominio]: la parte dopo la @ degli UID, diversa per ogni ente."""
    adesso = (adesso or datetime.now(UTC)).astimezone(UTC)
    # SEQUENCE cresce con il tempo: i calendari che la guardano accettano la data nuova di un evento già presente
    sequenza = int(adesso.timestamp()) // 60
    promemoria = sorted(set(promemoria), reverse=True)
    righe = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//AURA//Scadenze//IT", "CALSCALE:GREGORIAN", "METHOD:PUBLISH", f"X-WR-CALNAME:{testo(nome)}"]
    visti: dict[str, int] = {}
    for e in sorted(eventi, key=lambda e: (e.data, e.uid)):
        visti[e.uid] = volte = visti.get(e.uid, 0) + 1
        uid = e.uid if volte == 1 else f"{e.uid}-{volte}"
        descrizione = "\n".join(x for x in (e.dettaglio, f"In AURA: {e.url or e.dove}" if e.url or e.dove else "") if x)
        righe += ["BEGIN:VEVENT", f"UID:{uid}@{dominio}", f"DTSTAMP:{adesso:%Y%m%dT%H%M%SZ}", f"SEQUENCE:{sequenza}", f"DTSTART;VALUE=DATE:{e.data:%Y%m%d}",
                  f"DTEND;VALUE=DATE:{e.data + timedelta(days=1):%Y%m%d}", f"SUMMARY:{testo(e.titolo)}", f"CATEGORIES:{testo(CATEGORIE[e.categoria][0])}",
                  "TRANSP:TRANSPARENT"]  # fmt: skip
        if descrizione:
            righe.append(f"DESCRIPTION:{testo(descrizione)}")
        if e.url:
            righe.append(f"URL:{e.url}")
        for g in promemoria:
            righe += _allarme(g, e.titolo)
        righe.append("END:VEVENT")
    righe.append("END:VCALENDAR")
    return ("\r\n".join(piega(r) for r in righe) + "\r\n").encode()


def nel_periodo(eventi: Iterable[Evento], dal: date, al: date) -> list[Evento]:
    return [e for e in eventi if dal <= e.data <= al]


def _sigla(v: str) -> str:
    """Un pezzo di UID: solo lettere, cifre e trattini."""
    v = "".join(c for c in unicodedata.normalize("NFD", v.lower()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", v).strip("-")


def _giorno(v: Any) -> date:
    return v if isinstance(v, date) else date.fromisoformat(v)


# --------------------------------------------------------------------------- scadenze delle aree

_FAMIGLIE = {"accordo_quadro": "Accordi quadro", "contratto_applicativo": "Contratti applicativi", "gara": "Gare", "global": "Global"}


async def _aperti(dbn: Any, solo: Set[str] | None) -> list[Any]:
    """I contratti non chiusi né revocati; [solo]: gli id dei contratti dell'utente, None per tutti."""
    from common.contratti.cronologia import FASI_CHIUSE
    from common.dati_ente import scrittura
    from common.dati_ente.modelli import Contratto

    righe = await dbn.scalars((await scrittura.seleziona(dbn, Contratto)).where(Contratto.stato.not_in(FASI_CHIUSE)).order_by(Contratto.id))
    return [c for c in righe if solo is None or str(c.id) in solo]


async def contratti(dbn: Any, indirizzo: str | None, solo: Set[str] | None = None) -> list[Evento]:
    from common.contratti import famiglia
    from common.dati_ente.db import ha_colonna
    from common.dati_ente.modelli import Contratto, TipoContratto
    from sqlalchemy import select

    sigle = {i: s for i, s in (await dbn.execute(select(TipoContratto.id, TipoContratto.sigla))).all()}
    opzioni = await ha_colonna(dbn, Contratto, "data_opzione")
    eventi = []
    for c in await _aperti(dbn, solo):
        f = _FAMIGLIE.get(famiglia(c.categoria, sigle.get(c.tipo_contratto_id), c.padre_id, c.codice), "Diretti")
        comuni = {"categoria": "contratti", "dettaglio": c.titolo, "url": pagina(indirizzo, "contratti", "Contratti", f, id=c.id), "dove": f"Contratti → {f}"}
        nome = c.codice or f"Contratto {c.id}"
        if c.data_fine:
            eventi.append(Evento(f"contratto-{c.id}-fine", c.data_fine, f"Fine del contratto {nome}", **comuni))
        if opzioni and c.data_opzione:
            eventi.append(Evento(f"contratto-{c.id}-opzione", c.data_opzione, f"Ultimo giorno per l'opzione del contratto {nome}", **comuni))
    return eventi


async def verbali(db: Any, dbn: Any, ente_id: str, indirizzo: str | None, solo: Set[str] | None = None) -> list[Evento]:
    """La scadenza aggiornata dei lavori non ancora ultimati e il giorno in cui una sospensione aperta supera il limite, per i contratti con almeno un
    verbale registrato."""
    from sqlalchemy import select

    from common.esecuzione import termini as T
    from common.esecuzione import verbali as V
    from common.esecuzione.modelli_verbali import REGISTRATO, Verbale

    q = select(Verbale.contratto_id).where(Verbale.ente_id == ente_id, Verbale.stato == REGISTRATO, Verbale.eliminato_il.is_(None), Verbale.ordine_id.is_(None))
    con_verbali = set(await db.scalars(q.distinct()))
    eventi = []
    for c in await _aperti(dbn, solo) if con_verbali else []:
        if c.id not in con_verbali:
            continue
        t = await T.termini(dbn, ente_id, str(c.id))
        if t.ultimazione is not None:
            continue
        nome = c.codice or f"Contratto {c.id}"
        comuni = {"categoria": "verbali", "url": pagina(indirizzo, "procedimento", "Esecuzione", "Verbali e ordini", id=c.id), "dove": "Procedimento → Esecuzione → Verbali e ordini"}
        if t.scadenza:
            nota = f"\nSospesi dal {t.sospeso_dal:%d/%m/%Y}: la data si sposterà alla ripresa" if t.sospeso_dal else ""
            eventi.append(Evento(f"lavori-{c.id}-scadenza", t.scadenza, f"Scadenza dei lavori {nome}", dettaglio=f"{c.titolo}{nota}", **comuni))
        if t.sospeso_dal:
            limite, perche = V.limite_sospensione(t.durata_giorni)
            restano = limite - T.giorni_sospesi([p for p in t.sospensioni if p[1]], t.consegna)
            quando = max(t.sospeso_dal, t.sospeso_dal + timedelta(days=max(restano, 0)))
            eventi.append(Evento(f"lavori-{c.id}-sospensione-{t.sospeso_dal:%Y%m%d}", quando, f"Sospensione dei lavori {nome}: raggiunge {perche}",
                                 dettaglio=f"{c.titolo}\n{V.NORMA_SOSPENSIONE}", **comuni))  # fmt: skip
    return eventi


DALLO_SCADENZARIO = {"garanzie": "contratti.garanzie", "subappalti": "contratti.subappalti", "finanziamenti": "programmazione.finanziamenti"}  # categoria -> scheda


async def dallo_scadenzario(db: Any, dbn: Any, ente_id: str, categoria: str, entro: int, indirizzo: str | None, solo: Set[str] | None = None) -> list[Evento]:
    """Le scadenze dei moduli che parlano già con lo scadenzario (common/scadenzario/base.FONTI). L'accesso agli atti no: ha i nomi dei richiedenti."""
    from importlib import import_module

    from common.scadenzario.base import FONTI

    righe = await import_module(FONTI[categoria]).scadenze(db, dbn, ente_id, entro)
    voce = DALLO_SCADENZARIO[categoria].split(".", 1)[0]
    return [Evento(f"{r.fonte}-{r.chiave}", r.data, ": ".join(x for x in (r.titolo, r.oggetto) if x), categoria, r.dettaglio,
                   pagina(indirizzo, voce, *r.percorso, id=r.id), CATEGORIE[categoria][0])
            for r in righe if r.voce == DALLO_SCADENZARIO[categoria] and (solo is None or str(r.contratto_id) in solo)]  # fmt: skip


_SCHEDE_AFFITTI = {"attive": ("Locazioni attive", "Contratti"), "passive": ("Locazioni passive", "Contratti"), "condomini": ("Spese condominiali",), "aste": ("Aste",)}
_OGNI_ANNO = ("Aggiornamento ISTAT", "Imposta di registro")  # la ricorrenza torna: l'anno è nell'UID


def _dettaglio_affitto(r: dict[str, Any]) -> str:
    """Il dettaglio, tranne dove è il nome dell'aggiudicatario di un'asta."""
    return "" if r["tipo"] == "Stipula del contratto" else r["dettaglio"] or ""


def affitti(righe: Iterable[dict[str, Any]], indirizzo: str | None) -> list[Evento]:
    """[righe]: common/affitti/analisi.scadenze, già filtrate con le schede che l'utente può scaricare. Il file esce da AURA:
    conduttori, locatori e aggiudicatari NON ci sono, si aprono dal collegamento."""
    eventi = []
    for r in righe:
        uid = f"affitti-{r['tabella'].removeprefix('affitti_')}-{r['id']}-{_sigla(r['tipo'])}" + (f"-{r['data'].year}" if r["tipo"] in _OGNI_ANNO else "")
        eventi.append(Evento(uid, r["data"], f"{r['tipo']}: {r['sede'] or 'contratto n. ' + str(r['id'])}", "affitti", _dettaglio_affitto(r),
                             pagina(indirizzo, "affitti", *_SCHEDE_AFFITTI.get(r["scheda"], ("Scadenze",))), "Affitti"))  # fmt: skip
    return eventi


def antincendio(attivita: Iterable[dict[str, Any]], strutture: Iterable[dict[str, Any]], legge: Iterable[dict[str, Any]], indirizzo: str | None) -> list[Evento]:
    """Gli stessi tre elenchi dell'e-mail del lunedì."""
    url = pagina(indirizzo, "prevenzione_incendi", "Attività soggette", "Scadenze")
    eventi = [Evento(f"antincendio-attivita-{r['id']}", _giorno(r["prossimo_rinnovo"]), f"Rinnovo antincendio: {r['sede']}, attività {r['codice']}", "antincendio",
                     r.get("descrizione") or r.get("attivita") or "", url, "Prev. incendi → Attività soggette → Scadenze") for r in attivita]  # fmt: skip
    url = pagina(indirizzo, "prevenzione_incendi", "Adeguamento")
    eventi += [Evento(f"antincendio-struttura-{r['id']}", _giorno(r["scadenza"]), f"Rinnovo SCIA o CPI: {r['struttura']}", "antincendio", "", url,
                      "Prev. incendi → Adeguamento") for r in strutture]  # fmt: skip
    url = pagina(indirizzo, "prevenzione_incendi", "Riferimenti")
    eventi += [Evento(f"antincendio-legge-{r['id']}", _giorno(r["scadenza"]), f"Adeguamento antincendio: {r['tipologia']}, step {r['step']}", "antincendio",
                      "\n".join(x for x in (r["requisito"], r["norma"], "Da verificare" if r["da_verificare"] else "") if x), url, "Prev. incendi → Riferimenti") for r in legge]  # fmt: skip
    return eventi


def manutenzione(righe: Iterable[dict[str, Any]], indirizzo: str | None) -> list[Evento]:
    """[righe]: common/manutenzione/stato.elenco, dei soli registri che l'utente può scaricare."""
    url = pagina(indirizzo, "manutenzione", "Fascicolo")
    return [Evento(f"manutenzione-{r['tabella']}-{r['id']}", _giorno(r["scadenza"]), f"{r['registro']}: {r['etichetta']}", "manutenzione",
                   "\n".join(x for x in (r["sede"], r["padiglione"], r["che_cosa"]) if x), url, f"Manutenzione → {r['registro']}") for r in righe]  # fmt: skip


def fatture(righe: Iterable[dict[str, Any]], indirizzo: str | None) -> list[Evento]:
    """[righe]: lo scadenzario di Contabilità → Fatture (fattura, contratti, quanto resta da pagare)."""
    from common.contabilita.numeri import euro

    url = pagina(indirizzo, "contabilita", "Fatture")
    eventi = []
    for r in righe:
        f = r["f"]
        if f.data_scadenza is None:
            continue
        codici = ", ".join(c["codice"] for c in r["contratti"])
        dettaglio = [f"Da pagare: {euro(r['resta'])} euro" if r["resta"] is not None else "Importo da pagare non indicato", f"Contratto: {codici}" if codici else ""]
        eventi.append(Evento(f"fattura-{f.id}", f.data_scadenza, f"Pagare la fattura {f.numero or 'senza numero'} di {f.fornitore or 'fornitore non indicato'}", "fatture",
                             "\n".join(x for x in dettaglio if x), url, "Contabilità → Fatture"))  # fmt: skip
    return eventi
