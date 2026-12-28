"""Avvisi a chi usa la norma (progettazione/aura_monitoraggio.md, parte 1).

Quando normattiva-sync salva un nuovo testo di un articolo ne registra il testo precedente e quello
nuovo in `norme_modifiche` (normattiva-sync/src/repository.py, stessa transazione). A fine giro
`avvisa_modifiche`:

1. prende le modifiche non ancora avvisate (anche quelle di un giro precedente non concluso);
2. cerca gli atti che citano quegli articoli: le bozze (atti in lavorazione) con l'articolo tra i
   riferimenti dichiarati (`bozze.riferimenti_json`) o tra quelli trovati nel testo dall'ultima
   verifica (`verifiche.esito_riferimenti`); le bozze di contratti chiusi o revocati nelle tabelle dei dati
   non contano più;
3. avvisa l'autore della bozza, il RUP del contratto (contratti.rup_email) e, dal
   19/12/2026, l'assistente al RUP del contratto (contratti.assistente_rup_email, migrazione 0116;
   decisione dell'utente: «vanno anche all'assistente al RUP»; solo se è un RUP attivo dell'elenco,
   come per i suoi poteri): UN avviso per persona per giro, con tutti gli articoli e gli atti che la riguardano, il confronto tra
   vecchio e nuovo testo e il collegamento a Normattiva; email con la coda esistente
   (notifiche_email, common/posta.py) e voce nella Home (tabella avvisi_normativi);
4. segna le modifiche come avvisate.

Chi ha tolto la preferenza «ricevi avvisi normativi» (monitoraggio_preferenze) non riceve nulla.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from common import collegamenti
from common import posta
from common.archivi.monitor import differenze as _differenze_righe
from common.models import Bozza, Ente, User, Verifica
from common.monitoraggio.modelli import AvvisoNormativo, NormaModifica, PreferenzaMonitoraggio
from common.normattiva.citazioni import citazione_riferimento
from common.normattiva.urn import Urn, articolo_canonico, articolo_urn

log = logging.getLogger("monitoraggio.avvisi")

ORIGINE = "avvisi_normativi"
NORMATTIVA_URN = "https://www.normattiva.it/uri-res/N2Ls?"
MAX_RIGHE_DIFFERENZE = 30
MAX_CARATTERI_RIGA = 700
# fasi del contratto (contratti.stato) dopo le quali gli atti non contano più
FASI_CONCLUSE = {"chiusura", "revoca"}

RUOLO_AUTORE, RUOLO_RUP = "autore", "RUP del contratto"
RUOLO_ASSISTENTE = "assistente al RUP del contratto"


@dataclass(frozen=True)
class InfoContratto:
    codice: str | None
    titolo: str | None
    rup_email: str | None
    attivo: bool
    # assistente al RUP con i poteri (RUP attivo dell'elenco); None se manca o non ha poteri
    assistente_email: str | None = None


# id dei contratti (stringa, come Bozza.contratto_id) -> dati; None: tabella non leggibile
LettoreContratti = Callable[[set[str]], Awaitable[dict[str, InfoContratto] | None]]


# --- testi ---------------------------------------------------------------------------------------


def testo_struttura(struttura: dict | None) -> str:
    """Testo normalizzato di un articolo salvato (come common.normattiva.parser.Articolo.testo)."""
    commi = (struttura or {}).get("commi") or []
    return "\n".join(f"{c.get('numero', '')}. {c.get('testo', '')}" for c in commi)


def differenze(prima: str | None, dopo: str | None, massimo: int = MAX_RIGHE_DIFFERENZE) -> str:
    """Commi tolti (-) e aggiunti (+) tra vecchio e nuovo testo (common/archivi/monitor.py),
    con le righe molto lunghe accorciate."""
    righe = [f"{r[0]} {r[1:]}" if r[:1] in "+-" else r
             for r in _differenze_righe(prima or "", dopo or "", massimo).splitlines()]  # fmt: skip
    corte = [r if len(r) <= MAX_CARATTERI_RIGA else r[:MAX_CARATTERI_RIGA] + " […]" for r in righe]
    return "\n".join(corte) or "(nessuna differenza nel testo dei commi: cambiate solo le note o la forma)"


def link_normattiva(urn_atto: str, articolo: str | None = None) -> str:
    try:
        u = Urn.parse(urn_atto)
        return NORMATTIVA_URN + str(u.con_articolo(articolo) if articolo else u)
    except ValueError:
        return NORMATTIVA_URN + urn_atto + (f"~art{articolo_urn(articolo)}" if articolo else "")


def citazione(urn_atto: str, articolo: str) -> str:
    try:
        return citazione_riferimento(urn_atto, articolo)
    except ValueError:
        return f"art. {articolo}, {urn_atto}"


def _data(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else "data non indicata da Normattiva"


# --- chi cita cosa -------------------------------------------------------------------------------

Chiave = tuple[str, str]  # (URN dell'atto, articolo in forma canonica)


def chiave(urn_atto: str | None, articolo: str | None) -> Chiave | None:
    if not urn_atto or not articolo:
        return None
    try:
        urn = Urn.parse(str(urn_atto)).atto
    except ValueError:
        urn = str(urn_atto)
    return urn, articolo_canonico(str(articolo))


@dataclass
class AttoCitante:
    id: str
    ente_id: str
    owner_id: str | None
    contratto_id: str | None
    oggetto: str
    citati: set[Chiave] = field(default_factory=set)


async def atti_citanti(sessione: AsyncSession, chiavi: set[Chiave]) -> list[AttoCitante]:
    """Bozze che citano almeno uno degli articoli: riferimenti dichiarati e riferimenti trovati
    nel testo dall'ultima verifica della bozza."""
    if not chiavi:
        return []
    ultime: dict[str, dict] = {}
    q = (select(Verifica.bozza_id, Verifica.esito_riferimenti)
         .where(Verifica.bozza_id.is_not(None), Verifica.esito_riferimenti.is_not(None))
         .order_by(Verifica.created_at))  # fmt: skip
    for bozza_id, esito in (await sessione.execute(q)).all():
        ultime[bozza_id] = esito or {}
    risultato = []
    q = select(Bozza.id, Bozza.ente_id, Bozza.owner_id, Bozza.contratto_id, Bozza.oggetto, Bozza.riferimenti_json)
    for bid, ente_id, owner_id, contratto_id, oggetto, riferimenti in (await sessione.execute(q)).all():
        trovati: set[Chiave] = set()
        voci = list(riferimenti or []) + list((ultime.get(bid) or {}).get("riferimenti") or [])
        for r in voci:
            if isinstance(r, dict) and (k := chiave(r.get("urn_atto"), r.get("articolo"))) in chiavi:
                trovati.add(k)
        if trovati:
            risultato.append(AttoCitante(bid, ente_id, owner_id, contratto_id, (oggetto or "").strip() or "(atto senza oggetto)",
                                         trovati))  # fmt: skip
    return risultato


async def preferenze_avvisi(sessione: AsyncSession, user_ids: set[str]) -> dict[str, bool]:
    """Preferenza «ricevi avvisi normativi» degli utenti (predefinito: sì)."""
    if not user_ids:
        return {}
    righe = await sessione.execute(select(PreferenzaMonitoraggio.user_id, PreferenzaMonitoraggio.avvisi_normativi)
                                   .where(PreferenzaMonitoraggio.user_id.in_(user_ids)))  # fmt: skip
    trovate = {u: bool(v) for u, v in righe.all()}
    return {u: trovate.get(u, True) for u in user_ids}


# --- avvisi --------------------------------------------------------------------------------------


@dataclass
class Articolo:
    urn_atto: str
    articolo: str
    rubrica: str | None
    vigenza_inizio: date | None
    testo_prima: str | None
    testo_dopo: str | None

    @property
    def citazione(self) -> str:
        return citazione(self.urn_atto, self.articolo)


@dataclass
class Destinatario:
    ente_id: str
    email: str | None
    utente: User | None
    # id della bozza -> (atto, ruoli della persona)
    atti: dict[str, tuple[AttoCitante, set[str]]] = field(default_factory=dict)

    def aggiungi(self, atto: AttoCitante, ruolo: str) -> None:
        self.atti.setdefault(atto.id, (atto, set()))[1].add(ruolo)


def _unisci(modifiche: list[NormaModifica]) -> dict[Chiave, Articolo]:
    """Più modifiche dello stesso articolo (giri non avvisati): primo testo e ultimo testo."""
    articoli: dict[Chiave, Articolo] = {}
    for m in sorted(modifiche, key=lambda m: m.id):
        k = chiave(m.urn_atto, m.articolo)
        if k is None:
            continue
        if k in articoli:
            a = articoli[k]
            a.testo_dopo, a.vigenza_inizio, a.rubrica = m.testo_dopo, m.vigenza_inizio, m.rubrica or a.rubrica
        else:
            articoli[k] = Articolo(m.urn_atto, m.articolo, m.rubrica, m.vigenza_inizio, m.testo_prima, m.testo_dopo)
    return articoli


def testo_avviso(d: Destinatario, articoli: dict[Chiave, Articolo], contratti: dict[str, InfoContratto],
                 ente: Ente, link_app: str | None) -> tuple[str, str, dict]:  # fmt: skip
    """Oggetto, testo dell'email e dati strutturati dell'avviso di una persona."""
    per_articolo: dict[Chiave, list[tuple[AttoCitante, set[str]]]] = {}
    for atto, ruoli in d.atti.values():
        for k in sorted(atto.citati):
            if k in articoli:
                per_articolo.setdefault(k, []).append((atto, ruoli))
    n = len(per_articolo)
    oggetto = (f"[AURA] Norma cambiata: {articoli[next(iter(per_articolo))].citazione}" if n == 1
               else f"[AURA] {n} norme cambiate citate nei tuoi atti")[:255]  # fmt: skip
    righe = [
        "Normattiva ha pubblicato un nuovo testo di articoli citati negli atti che segui in AURA.",
        "Controlla se gli atti vanno aggiornati.",
        "",
    ]
    dati = []
    for i, (k, atti) in enumerate(sorted(per_articolo.items(), key=lambda e: articoli[e[0]].citazione), 1):
        a = articoli[k]
        link = link_normattiva(a.urn_atto, a.articolo)
        titolo = a.citazione + (f" – {a.rubrica}" if a.rubrica else "")
        righe += [f"{i}) {titolo}", f"   Nuovo testo in vigore dal {_data(a.vigenza_inizio)}", f"   Testo su Normattiva: {link}",
                  "   Atti che lo citano:"]  # fmt: skip
        voci_atti = []
        for atto, ruoli in sorted(atti, key=lambda x: x[0].oggetto.lower()):
            c = contratti.get(atto.contratto_id or "")
            dove = f"contratto {c.codice or atto.contratto_id} – {c.titolo or ''}".rstrip(" –") if c else (
                f"contratto {atto.contratto_id}" if atto.contratto_id else "atto libero")
            righe.append(f"   - «{atto.oggetto[:200]}» ({dove}; tu sei: {', '.join(sorted(ruoli))})")
            voci_atti.append({"id": atto.id, "oggetto": atto.oggetto, "contratto_id": atto.contratto_id,
                              "contratto": c.codice if c else None, "ruoli": sorted(ruoli)})  # fmt: skip
        righe += ["   Differenze (- testo precedente, + nuovo testo):", "",
                  *("      " + r for r in differenze(a.testo_prima, a.testo_dopo).splitlines()), ""]  # fmt: skip
        dati.append({"urn_atto": a.urn_atto, "articolo": a.articolo, "citazione": a.citazione, "rubrica": a.rubrica,
                     "vigenza_inizio": a.vigenza_inizio.isoformat() if a.vigenza_inizio else None, "link": link,
                     "differenze": differenze(a.testo_prima, a.testo_dopo), "atti": voci_atti})  # fmt: skip
    righe += [
        f"Gli atti si aprono in AURA, Atti > I miei atti{': ' + collegamenti.pagina(link_app, 'atti', 'I miei atti') if link_app else '.'}",
        "Per non ricevere più questi avvisi: Archivi > Aggiornamenti > «I miei avvisi normativi».",
        "--",
        f"Email inviata automaticamente da AURA per {ente.nome}. "
        "Fonte dei testi: Normattiva (IPZS, licenza CC BY 4.0).",
    ]
    return oggetto, "\n".join(righe), {"articoli": dati}


async def avvisa_modifiche(sessione: AsyncSession, contratti: LettoreContratti | None = None, *,
                           ente_dei_dati: str | None = None, adesso: datetime | None = None) -> dict[str, int]:  # fmt: skip
    """Manda gli avvisi delle modifiche non ancora avvisate e le segna (vedi docstring del modulo).

    `contratti`: lettore dei contratti (None: nessun RUP e nessun filtro sui contratti
    chiusi); `ente_dei_dati`: codice dell'ente che vede i dati (vuoto: tutti)."""
    adesso = adesso or datetime.now().replace(microsecond=0)
    modifiche = list(await sessione.scalars(select(NormaModifica).where(NormaModifica.avvisata_il.is_(None))))
    esito = {"modifiche": len(modifiche), "atti": 0, "avvisi": 0, "email": 0}
    if not modifiche:
        return esito
    articoli = _unisci(modifiche)
    atti = await atti_citanti(sessione, set(articoli))

    enti = {e.id: e for e in await sessione.scalars(select(Ente))}
    con_dati = {i for i, e in enti.items() if not ente_dei_dati or e.codice == ente_dei_dati}
    ids_contratti = {a.contratto_id for a in atti if a.contratto_id and a.ente_id in con_dati}
    info: dict[str, InfoContratto] = {}
    if contratti is not None and ids_contratti:
        try:
            info = await contratti(ids_contratti) or {}
        except Exception:  # noqa: BLE001 - senza le tabelle dei dati si avvisano solo gli autori
            log.exception("Contratti non leggibili: avvisi solo agli autori degli atti")
            info = {}

    utenti = {u.id: u for u in await sessione.scalars(select(User).where(User.attivo.is_(True)))}
    per_email = {(u.ente_id, u.email.strip().lower()): u for u in utenti.values() if u.email}
    destinatari: dict[tuple[str, str], Destinatario] = {}

    def destinatario(ente_id: str, utente: User | None, email: str | None) -> Destinatario:
        k = (ente_id, f"u:{utente.id}" if utente else f"e:{(email or '').strip().lower()}")
        if k not in destinatari:
            destinatari[k] = Destinatario(ente_id, (utente.email if utente else email), utente)
        return destinatari[k]

    for atto in atti:
        c = info.get(atto.contratto_id or "")
        if c is not None and not c.attivo:
            continue  # contratto chiuso o revocato: l'atto non è più in uso
        esito["atti"] += 1
        if atto.owner_id in utenti:
            destinatario(atto.ente_id, utenti[atto.owner_id], None).aggiungi(atto, RUOLO_AUTORE)
        if c is not None and c.rup_email:
            rup = per_email.get((atto.ente_id, c.rup_email.strip().lower()))
            destinatario(atto.ente_id, rup, c.rup_email).aggiungi(atto, RUOLO_RUP)
        if c is not None and c.assistente_email:
            ass = per_email.get((atto.ente_id, c.assistente_email.strip().lower()))
            destinatario(atto.ente_id, ass, c.assistente_email).aggiungi(atto, RUOLO_ASSISTENTE)

    preferenze = await preferenze_avvisi(sessione, {d.utente.id for d in destinatari.values() if d.utente})
    link_app: dict[str, str | None] = {}
    for d in destinatari.values():
        if d.utente is not None and not preferenze.get(d.utente.id, True):
            continue
        ente = enti.get(d.ente_id)
        if ente is None:
            continue
        if d.ente_id not in link_app:
            link_app[d.ente_id] = await posta.indirizzo_app(sessione, ente)
        oggetto, testo, dati = testo_avviso(d, articoli, info, ente, link_app[d.ente_id])
        sessione.add(AvvisoNormativo(ente_id=d.ente_id, user_id=d.utente.id if d.utente else None, email=d.email,
                                     tipo="NORMA", oggetto=oggetto, testo=testo, dati_json=dati))  # fmt: skip
        esito["avvisi"] += 1
        if d.email:
            esito["email"] += posta.accoda(sessione, ente, [d.email], oggetto, testo, origine=ORIGINE)
    for m in modifiche:
        m.avvisata_il = adesso
    await sessione.commit()
    log.info("Avvisi normativi: %d articoli cambiati, %d atti che li citano, %d avvisi, %d email in coda",
             len(articoli), esito["atti"], esito["avvisi"], esito["email"])  # fmt: skip
    return esito


# --- contratti -----------------------------------------------------------------------


def lettore_contratti(sessionmaker) -> LettoreContratti:
    """Lettore dei contratti dalla tabella `contratti` (common/dati_ente), anche chiusi
    (valido_al passato = non attivo)."""

    async def leggi(ids: set[str]) -> dict[str, InfoContratto] | None:
        from common.contratti import assistenti
        from common.dati_ente import scrittura
        from common.dati_ente.db import colonne_tabella
        from common.dati_ente.modelli import Contratto

        numeri = {int(i) for i in ids if str(i).isdigit()}
        if not numeri:
            return {}
        async with sessionmaker() as s:
            if await colonne_tabella(s, "contratti") is None:
                return None
            q = (await scrittura.seleziona(s, Contratto, anche_chiusi=True)).where(Contratto.id.in_(numeri))
            oggi = date.today()
            righe = (await s.scalars(q)).all()
            # assistenti al RUP (0116): solo quelli con i poteri, cioè RUP attivi dell'elenco
            con_assistente = await assistenti.disponibile(s)
            attivi = await assistenti.rup_attivi(s) if con_assistente else {}

            def assistente(c) -> str | None:
                e = getattr(c, assistenti.COLONNA, None) if con_assistente else None
                return e if e and assistenti.norm(e) in attivi else None

            return {
                str(c.id): InfoContratto(
                    c.codice, c.titolo, c.rup_email,
                    attivo=(c.valido_al is None or c.valido_al > oggi) and (c.stato or "") not in FASI_CONCLUSE,
                    assistente_email=assistente(c),
                )
                for c in righe
            }  # fmt: skip

    return leggi


async def da_leggere(sessione: AsyncSession, user_id: str, giorni: int = 30) -> int:
    """Avvisi non letti dell'utente degli ultimi `giorni` giorni (per la Home)."""
    from datetime import timedelta

    limite = datetime.now() - timedelta(days=giorni)
    return (await sessione.scalar(
        select(func.count()).select_from(AvvisoNormativo).where(
            AvvisoNormativo.user_id == user_id, AvvisoNormativo.letto_il.is_(None),
            AvvisoNormativo.created_at >= limite)
    )) or 0  # fmt: skip
