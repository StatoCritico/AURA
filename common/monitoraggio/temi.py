"""Temi sorvegliati (progettazione/aura_monitoraggio.md, parte 2; ispirato al profilo
«monitoraggio-normativo» di BetterCallClaude Italia).

Un tema raccoglie articoli e atti collegati (URN) e parole chiave. Il giro periodico del worker
(`giro`, chiamato ogni minuto dalla manutenzione; per ogni tema di predefinito ogni 7 giorni, dopo
le MONITORAGGIO_ORA, oppure subito con «Controlla ora»):

1. raccoglie le novità del periodo non ancora controllato (`verificato_al` → adesso):
   - nuovi testi degli articoli collegati, registrati dall'aggiornamento notturno (norme_modifiche);
   - atti collegati che Normattiva segnala come aggiornati nel periodo (ricerca/aggiornati);
   - atti pubblicati nel periodo trovati con le parole chiave (ricerca semplice, i più recenti);
2. fa classificare ogni novità al modello linguistico INTERNO («materiale» o «non materiale», con
   una motivazione breve; prompt monitoraggio_*.md, dove il testo della norma è materiale da
   analizzare e non istruzioni). Con un provider esterno o senza modello la novità resta «da
   valutare»; l'utente può sempre correggere la classificazione;
3. manda a ogni iscritto UN riepilogo per giro (email con la coda notifiche_email e avviso nella
   Home): le novità materiali (e quelle da valutare) per esteso, le altre in un elenco compatto.
   Se Normattiva non risponde il riepilogo lo dice («fonte non raggiunta: nessuna verifica
   fatta») e il periodo resta da controllare al giro successivo.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common import collegamenti
from common import posta
from common.models import Ente, User
from common.monitoraggio.avvisi import citazione, differenze, link_normattiva
from common.monitoraggio.modelli import (
    AvvisoNormativo,
    EsitoGiro,
    NormaModifica,
    NovitaTema,
    TemaIscritto,
    TemaNorma,
    TemaSorvegliato,
    TipoNovita,
)
from common.normattiva import NormattivaError, Urn
from common.normattiva.citazioni import citazione_atto
from common.normattiva.urn import articolo_canonico

log = logging.getLogger("monitoraggio.temi")

# ora dopo la quale parte il giro periodico (dopo l'aggiornamento notturno delle 03:30)
ORA_GIRO = time(int(os.environ.get("MONITORAGGIO_ORA", "5")), 0)
FREQUENZA_PREDEFINITA = 7  # giorni
RISULTATI_RICERCA = int(os.environ.get("MONITORAGGIO_RISULTATI_RICERCA", "20"))  # per parola chiave
MAX_CLASSIFICAZIONI = int(os.environ.get("MONITORAGGIO_MAX_CLASSIFICAZIONI", "40"))  # per tema e giro
FINESTRA_GIORNI = 7  # ampiezza di ogni interrogazione degli atti aggiornati
ORIGINE = "temi_sorvegliati"
MAX_TESTO_LLM = 6000

TIPI = {
    TipoNovita.ARTICOLO_MODIFICATO: "Articolo modificato",
    TipoNovita.ATTO_AGGIORNATO: "Atto aggiornato",
    TipoNovita.ATTO_NUOVO: "Atto nuovo",
}

SCHEMA_CLASSIFICAZIONE = {
    "type": "object",
    "properties": {
        "materiale": {"type": "boolean"},
        "motivazione": {"type": "string"},
    },
    "required": ["materiale", "motivazione"],
    "additionalProperties": False,
}


def parole(tema: TemaSorvegliato) -> list[str]:
    """Le ricerche del tema: una per riga (anche separate da punto e virgola), senza doppioni."""
    visti, risultato = set(), []
    for p in re.split(r"[\n;]+", tema.parole_chiave or ""):
        p = " ".join(p.split())
        if p and p.lower() not in visti:
            visti.add(p.lower())
            risultato.append(p)
    return risultato


def dovuto(t: TemaSorvegliato, adesso: datetime) -> bool:
    """«Controlla ora», oppure passata l'ora del giro e trascorsi i giorni della frequenza."""
    if not t.attivo:
        return False
    if t.da_controllare:
        return True
    if adesso.time() < ORA_GIRO:
        return False
    if t.ultimo_giro is None:
        return True
    return (adesso.date() - t.ultimo_giro.date()).days >= max(1, t.frequenza_giorni or FREQUENZA_PREDEFINITA)


# --- raccolta delle novità -----------------------------------------------------------------------


@dataclass
class Novita:
    tipo: str
    chiave: str
    titolo: str
    urn: str | None = None
    data: date | None = None
    dettaglio: str | None = None


def _data_ricerca(a: dict) -> date | None:
    """Data di pubblicazione (Gazzetta) di un elemento `listaAtti`, o del provvedimento."""
    for campo in ("dataGU", "dataPubblicazione", "dataGu"):
        v = str(a.get(campo) or "").strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", v):
            return date.fromisoformat(v[:10])
        if re.fullmatch(r"\d{8}", v):
            return date(int(v[:4]), int(v[4:6]), int(v[6:]))
    try:
        return date(int(a["annoProvvedimento"]), int(a["meseProvvedimento"]), int(a["giornoProvvedimento"]))
    except (KeyError, TypeError, ValueError):
        return None


def _titolo_ricerca(a: dict, urn: Urn | None) -> str:
    """Titolo leggibile di un elemento `listaAtti` (i nomi dei campi delle API di ricerca non sono
    tutti descritti nella specifica: si prova il primo presente)."""
    descrizione = next((" ".join(str(a[c]).split()) for c in ("titoloAtto", "descrizioneAtto", "titolo", "descrizione")
                        if a.get(c)), "")  # fmt: skip
    estremi = citazione_atto(urn) if urn else " ".join(
        str(a.get(c) or "") for c in ("denominazioneAtto", "numeroProvvedimento")).strip()  # fmt: skip
    return (f"{estremi} – {descrizione}" if estremi and descrizione else estremi or descrizione or "Atto senza titolo")[:500]


async def _atti_aggiornati(client, da: datetime, a: datetime) -> set[str]:
    urn_atti: set[str] = set()
    inizio = da
    while inizio < a:
        fine = min(inizio + timedelta(days=FINESTRA_GIORNI), a)
        for atto in await client.atti_aggiornati(inizio, fine):
            if (u := Urn.da_metadati(atto)) is not None:
                urn_atti.add(u.atto)
        inizio = fine
    return urn_atti


class Raccolta:
    """Novità di un giro: le interrogazioni a Normattiva comuni a più temi si fanno una volta."""

    def __init__(self, sessione: AsyncSession, client, adesso: datetime):
        self.sessione, self.client, self.adesso = sessione, client, adesso
        self._aggiornati: dict[datetime, set[str]] = {}
        self._ricerche: dict[str, list[dict]] = {}

    async def aggiornati(self, da: datetime) -> set[str]:
        if da not in self._aggiornati:
            self._aggiornati[da] = await _atti_aggiornati(self.client, da, self.adesso)
        return self._aggiornati[da]

    async def ricerca(self, parola: str) -> list[dict]:
        if parola not in self._ricerche:
            risposta = await self.client.ricerca(parola, per_pagina=RISULTATI_RICERCA, recenti=True)
            self._ricerche[parola] = list((risposta or {}).get("listaAtti") or [])
        return self._ricerche[parola]

    async def novita(self, tema: TemaSorvegliato, norme: Sequence[TemaNorma], da: datetime) -> list[Novita]:
        """Novità del tema dal momento `da` (NormattivaError se Normattiva non risponde)."""
        trovate: list[Novita] = []
        articoli = {(Urn.parse(n.urn_atto).atto, articolo_canonico(n.articolo)) for n in norme if n.articolo}
        if articoli:
            q = (select(NormaModifica).where(NormaModifica.rilevata_il > da, NormaModifica.rilevata_il <= self.adesso)
                 .order_by(NormaModifica.id))  # fmt: skip
            for m in await self.sessione.scalars(q):
                if (Urn.parse(m.urn_atto).atto, articolo_canonico(m.articolo)) not in articoli:
                    continue
                trovate.append(Novita(
                    TipoNovita.ARTICOLO_MODIFICATO, f"ART:{m.id}",
                    citazione(m.urn_atto, m.articolo) + (f" – {m.rubrica}" if m.rubrica else ""),
                    urn=link_normattiva(m.urn_atto, m.articolo), data=m.vigenza_inizio,
                    dettaglio=differenze(m.testo_prima, m.testo_dopo),
                ))  # fmt: skip
        atti = {Urn.parse(n.urn_atto).atto for n in norme if not n.articolo}
        if atti:
            aggiornati = await self.aggiornati(da)
            for urn in sorted(atti & aggiornati):
                trovate.append(Novita(
                    TipoNovita.ATTO_AGGIORNATO, f"AGG:{urn}:{self.adesso:%Y-%m-%d}",
                    f"{citazione_atto(urn)}: aggiornato su Normattiva", urn=link_normattiva(urn),
                    data=self.adesso.date(),
                    dettaglio=(f"Normattiva segnala un aggiornamento dell'atto tra il {da:%d/%m/%Y} e il "
                               f"{self.adesso:%d/%m/%Y}. Gli articoli collegati al tema che cambiano compaiono a parte."),
                ))  # fmt: skip
        visti = {n.chiave for n in trovate}
        for parola in parole(tema):
            for a in await self.ricerca(parola):
                pubblicato = _data_ricerca(a)
                if pubblicato is None or pubblicato < da.date():
                    continue
                u = Urn.da_metadati(a)
                codice = a.get("codiceRedazionale") or (u.atto if u else None) or _titolo_ricerca(a, u)
                chiave = f"NUOVO:{codice}"[:255]
                if chiave in visti:
                    continue
                visti.add(chiave)
                trovate.append(Novita(
                    TipoNovita.ATTO_NUOVO, chiave, _titolo_ricerca(a, u),
                    urn=link_normattiva(u.atto) if u else None, data=pubblicato,
                    dettaglio=f"Trovato su Normattiva con le parole chiave «{parola}».",
                ))  # fmt: skip
        return trovate


# --- classificazione -----------------------------------------------------------------------------


def _pulisci(testo: str | None) -> str:
    """I delimitatori della novità non possono comparire nel testo inserito nel prompt."""
    return (testo or "").replace("<<<NOVITA", "«NOVITA").replace("NOVITA>>>", "NOVITA»")


async def classifica(llm, tema: TemaSorvegliato, n: Novita) -> tuple[bool | None, str | None]:
    """(materiale, motivazione) dal modello linguistico interno; (None, motivo) se non riesce."""
    if llm is None:
        return None, None
    from common.llm import LlmError, testo_prompt

    testo = testo_prompt(
        "monitoraggio_utente",
        tema=_pulisci(tema.nome), descrizione=_pulisci(tema.descrizione) or "(nessuna)",
        parole_chiave=_pulisci(", ".join(parole(tema))) or "(nessuna)", tipo=TIPI.get(n.tipo, n.tipo),
        titolo=_pulisci(n.titolo), data=n.data.strftime("%d/%m/%Y") if n.data else "non indicata",
        testo=_pulisci((n.dettaglio or "")[:MAX_TESTO_LLM]),
    )  # fmt: skip
    from common import registro_ia  # S2: il giro non ha un ente nel contesto: quello del tema

    try:
        with registro_ia.contesto_ia(ente_id=tema.ente_id, oggetto="tema", oggetto_id=tema.id):
            dati = await llm.dati_json(testo_prompt("monitoraggio_sistema"), testo, SCHEMA_CLASSIFICAZIONE)
    except LlmError as e:
        log.warning("Classificazione della novità %s non riuscita: %s", n.chiave, e)
        return None, None
    except Exception:  # noqa: BLE001 - un modello che non risponde non ferma il giro
        log.exception("Classificazione della novità %s non riuscita", n.chiave)
        return None, None
    materiale = dati.get("materiale")
    if not isinstance(materiale, bool):
        return None, None
    return materiale, " ".join(str(dati.get("motivazione") or "").split())[:1000] or None


def llm_interno(llm, settings) -> object | None:
    """Il modello solo se è interno all'ente (mai un provider esterno, common/llm.PROVIDER_ESTERNI)."""
    from common.llm import PROVIDER_ESTERNI

    if llm is None or settings is None or settings.llm_provider in PROVIDER_ESTERNI:
        return None
    return llm


# --- giro ----------------------------------------------------------------------------------------


@dataclass
class EsitoTema:
    tema: TemaSorvegliato
    esito: str
    messaggio: str | None
    novita: list[NovitaTema]


async def controlla_tema(sessione: AsyncSession, raccolta: Raccolta, tema: TemaSorvegliato, llm,
                         adesso: datetime) -> EsitoTema:  # fmt: skip
    """Raccoglie, registra e classifica le novità di un tema; aggiorna lo stato del tema."""
    norme = list(await sessione.scalars(select(TemaNorma).where(TemaNorma.tema_id == tema.id)))
    da = tema.verificato_al or adesso - timedelta(days=max(1, tema.frequenza_giorni or FREQUENZA_PREDEFINITA))
    tema.ultimo_giro, tema.da_controllare = adesso, False
    try:
        trovate = await raccolta.novita(tema, norme, da)
    except NormattivaError as e:
        tema.ultimo_esito = EsitoGiro.FONTE_NON_RAGGIUNTA
        tema.ultimo_messaggio = f"Fonte non raggiunta: nessuna verifica fatta ({e})"[:2000]
        log.warning("Tema «%s»: Normattiva non raggiunta (%s)", tema.nome, e)
        return EsitoTema(tema, tema.ultimo_esito, tema.ultimo_messaggio, [])
    gia = set(await sessione.scalars(select(NovitaTema.chiave).where(NovitaTema.tema_id == tema.id)))
    nuove: list[NovitaTema] = []
    for i, n in enumerate(x for x in trovate if x.chiave not in gia):
        materiale, motivazione = (None, None)
        if i < MAX_CLASSIFICAZIONI:
            materiale, motivazione = await classifica(llm, tema, n)
        riga = NovitaTema(
            tema_id=tema.id, tipo=n.tipo, chiave=n.chiave, urn=n.urn, titolo=n.titolo[:500], data=n.data,
            dettaglio=n.dettaglio, materiale=materiale, motivazione=motivazione,
            classificata_da="LLM" if materiale is not None else None,
            modello_llm=getattr(llm, "modello", None) if materiale is not None else None, giro_il=adesso,
        )  # fmt: skip
        sessione.add(riga)
        nuove.append(riga)
    tema.verificato_al = adesso
    tema.ultimo_esito = EsitoGiro.OK
    materiali = sum(1 for n in nuove if n.materiale)
    tema.ultimo_messaggio = (f"{len(nuove)} novità ({materiali} materiali)" if nuove else "Nessuna novità")
    return EsitoTema(tema, tema.ultimo_esito, tema.ultimo_messaggio, nuove)


def _riga_novita(n: NovitaTema, estesa: bool) -> list[str]:
    data = f" ({n.data:%d/%m/%Y})" if n.data else ""
    if not estesa:
        return [f"   · {n.titolo}{data}"]
    stato = "da valutare: non classificata" if n.materiale is None else (n.motivazione or "materiale")
    righe = [f" - [{TIPI.get(n.tipo, n.tipo)}] {n.titolo}{data}", f"   {stato}"]
    if n.urn:
        righe.append(f"   {n.urn}")
    if n.tipo == TipoNovita.ARTICOLO_MODIFICATO and n.dettaglio:
        righe += ["   Differenze (- testo precedente, + nuovo testo):",
                  *("      " + r for r in n.dettaglio.splitlines()[:20])]  # fmt: skip
    return righe


def testo_riepilogo(esiti: Sequence[EsitoTema], ente: Ente, adesso: datetime, link_app: str | None) -> tuple[str, str]:
    """Oggetto e testo del riepilogo di un iscritto (i soli temi a cui è iscritto)."""
    materiali = sum(1 for e in esiti for n in e.novita if n.materiale is not False)
    non_raggiunti = [e for e in esiti if e.esito != EsitoGiro.OK]
    if non_raggiunti:
        oggetto = f"[AURA] Temi sorvegliati: fonte non raggiunta per {len(non_raggiunti)} temi"
    elif materiali:
        oggetto = f"[AURA] Temi sorvegliati: {materiali} novità da vedere"
    else:
        oggetto = "[AURA] Temi sorvegliati: nessuna novità materiale"
    righe = [f"Monitoraggio normativo per temi – giro del {adesso:%d/%m/%Y}.", ""]
    for e in sorted(esiti, key=lambda x: x.tema.nome.lower()):
        righe.append(f"Tema «{e.tema.nome}»")
        if e.esito != EsitoGiro.OK:
            righe += ["   Fonte non raggiunta: nessuna verifica fatta. Il periodo sarà ricontrollato al prossimo giro.",
                      f"   ({e.messaggio})" if e.messaggio else "", ""]  # fmt: skip
            continue
        principali = [n for n in e.novita if n.materiale is not False]
        altre = [n for n in e.novita if n.materiale is False]
        if not e.novita:
            righe += ["   Nessuna novità.", ""]
            continue
        if principali:
            righe.append(f"   Novità materiali o da valutare ({len(principali)}):")
            for n in principali:
                righe += _riga_novita(n, True)
        else:
            righe.append("   Nessuna novità materiale.")
        if altre:
            righe.append(f"   Altre novità, non materiali ({len(altre)}):")
            for n in altre:
                righe += _riga_novita(n, False)
        righe.append("")
    righe += [
        "La classificazione «materiale» è proposta dal modello linguistico interno di AURA: va controllata e si "
        "può correggere in Archivi > Aggiornamenti > Temi sorvegliati"
        + (f" ({collegamenti.pagina(link_app, 'archivi', 'Aggiornamenti', 'Temi sorvegliati')})." if link_app else "."),
        "--",
        f"Email inviata automaticamente da AURA per {ente.nome}. Fonte: Normattiva (IPZS, licenza CC BY 4.0).",
    ]
    return oggetto[:255], "\n".join(r for r in righe if r is not None)


async def manda_riepiloghi(sessione: AsyncSession, ente: Ente, esiti: Sequence[EsitoTema], adesso: datetime) -> int:
    """Un riepilogo per iscritto attivo con i temi del giro a cui è iscritto; restituisce quanti."""
    per_tema = {e.tema.id: e for e in esiti}
    righe = await sessione.execute(select(TemaIscritto.tema_id, TemaIscritto.user_id)
                                   .where(TemaIscritto.tema_id.in_(per_tema)))  # fmt: skip
    per_utente: dict[str, list[EsitoTema]] = {}
    for tema_id, user_id in righe.all():
        per_utente.setdefault(user_id, []).append(per_tema[tema_id])
    if not per_utente:
        return 0
    utenti = {u.id: u for u in await sessione.scalars(select(User).where(User.id.in_(per_utente), User.attivo.is_(True)))}
    link_app = await posta.indirizzo_app(sessione, ente)
    mandati = 0
    for user_id, suoi in per_utente.items():
        u = utenti.get(user_id)
        if u is None or u.ente_id != ente.id:
            continue
        oggetto, testo = testo_riepilogo(suoi, ente, adesso, link_app)
        sessione.add(AvvisoNormativo(ente_id=ente.id, user_id=u.id, email=u.email, tipo="TEMI", oggetto=oggetto,
                                     testo=testo, dati_json={"temi": [e.tema.id for e in suoi],
                                                             "novita": [n.id for e in suoi for n in e.novita]}))  # fmt: skip
        if u.email:
            posta.accoda(sessione, ente, [u.email], oggetto, testo, origine=ORIGINE)
        mandati += 1
    return mandati


async def giro(sessionmaker: async_sessionmaker[AsyncSession], client, llm=None, adesso: datetime | None = None) -> dict[str, int]:
    """Giro del worker: i temi dovuti di tutti gli enti, un riepilogo per iscritto per ente.

    `llm`: solo il modello interno (vedi `llm_interno`); None = novità da valutare a mano."""
    adesso = adesso or datetime.now().replace(microsecond=0)
    conteggi = {"temi": 0, "novita": 0, "riepiloghi": 0, "fonte_non_raggiunta": 0}
    async with sessionmaker() as s:
        temi = [t for t in await s.scalars(select(TemaSorvegliato).where(TemaSorvegliato.attivo.is_(True)))
                if dovuto(t, adesso)]  # fmt: skip
        if not temi:
            return conteggi
        raccolta = Raccolta(s, client, adesso)
        per_ente: dict[str, list[EsitoTema]] = {}
        for t in sorted(temi, key=lambda x: (x.ente_id, x.nome)):
            esito = await controlla_tema(s, raccolta, t, llm, adesso)
            per_ente.setdefault(t.ente_id, []).append(esito)
            conteggi["temi"] += 1
            conteggi["novita"] += len(esito.novita)
            conteggi["fonte_non_raggiunta"] += esito.esito != EsitoGiro.OK
        await s.flush()
        for ente_id, esiti in per_ente.items():
            ente = await s.get(Ente, ente_id)
            if ente is not None:
                conteggi["riepiloghi"] += await manda_riepiloghi(s, ente, esiti, adesso)
        await s.commit()
    log.info("Temi sorvegliati: %d temi, %d novità, %d riepiloghi, %d con la fonte non raggiunta", conteggi["temi"],
             conteggi["novita"], conteggi["riepiloghi"], conteggi["fonte_non_raggiunta"])  # fmt: skip
    return conteggi
