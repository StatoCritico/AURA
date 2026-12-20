"""Indicizzazione delle fonti dell'assistente specialistico: testo vigente e passaggi (spec_passaggi).

- **Norme con URN** (Normattiva): il testo vigente si legge articolo per articolo con la libreria
  normativa (common/libreria.py: norme_atti, norme_articoli_versioni), che normattiva-sync tiene
  aggiornata ogni notte. Le API di Normattiva danno un articolo alla volta: alla prima
  indicizzazione (e poi ogni RIENUMERA_GIORNI) si scorrono gli articoli 1, 2, 3... con i -bis,
  -ter... finché ne mancano MANCANTI_STOP di fila (al massimo `max_articoli`); le notti successive
  si rileggono gli articoli già noti dalla libreria (nessuna chiamata se ci sono già). Se nessun
  articolo è vigente oggi l'atto risulta abrogato (stato `abrogato`, segnalato nei dettagli).
- **Norme UE** (CELEX): metadati da EUR-Lex (CELLAR, common/fonti_esterne/eurlex.py: in vigore o
  no) e testo dalla pagina HTML di EUR-Lex, best effort.
- **Altre fonti con indirizzo** (BURERT, VVF, MASE, GSE, pareri, sentenze): scaricamento con la
  protezione SSRF di common/rete.py e conversione di HTML e PDF in testo, best effort.

Ogni fonte ha sempre un passaggio «scheda» (estremi, titolo, breve, etichette): le norme tecniche
UNI/CEI, di cui non c'è il testo, si trovano e si citano lo stesso. Se l'impronta dei passaggi non
cambia, l'indice resta com'è; se cambia si sostituisce (con i vettori, se c'è il modello di
embedding). Gli errori restano nella fonte (`errore`) e il giro prosegue.
"""

from __future__ import annotations

import asyncio
import logging
from array import array
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from common import rete
from common.fonti_esterne import eurlex
from common.fonti_esterne.rete import FonteNonRaggiunta
from common.libreria import salva_versione, scarica_testo, versione_alla_data
from common.normattiva import AttoNonTrovato, NormattivaError, RisultatoAmbiguo, Urn
from common.ricerca import radici, unitario
from common.specialistica import modelli as M
from common.specialistica import testo as T

log = logging.getLogger("common.specialistica")

SUFFISSI = ("bis", "ter", "quater", "quinquies", "sexies", "septies", "octies", "novies", "decies")
MANCANTI_STOP = 4  # articoli mancanti di fila dopo cui l'enumerazione si ferma
RIENUMERA_GIORNI = 30  # ogni quanto si riscorrono tutti gli articoli (articoli inseriti)
MAX_ARTICOLI = 600
TIMEOUT = 30
MAX_BYTE = 15 * 1024 * 1024
UTENTE_AGENTE = "AURA-assistente-specialistico/1.0 (+ufficio tecnico)"


def url_eurlex_testo(celex: str) -> str:
    return f"https://eur-lex.europa.eu/legal-content/IT/TXT/HTML/?uri=CELEX:{celex}"


def scheda(f: M.SpecFonte) -> T.Passaggio:
    parti = [f.estremi]
    if f.titolo:
        parti.append(f.titolo)
    if f.breve and f.breve not in (f.titolo or ""):
        parti.append(f.breve)
    if f.etichette:
        parti.append("Etichette: " + ", ".join(str(e).replace("_", " ") for e in f.etichette))
    if f.stato == M.ABROGATO:
        parti.append(f"Abrogata{' e sostituita da ' + f.sostituito_da if f.sostituito_da else ''}.")
    if f.bando:
        bando = [f"Bando {(f.stato_bando or '').replace('_', ' ')}".strip()]
        if f.programma:
            bando.append(f"programma {f.programma}")
        if f.apertura:
            bando.append(f"apertura {f.apertura.strftime('%d/%m/%Y')}")
        bando.append(f"scadenza {f.scadenza.strftime('%d/%m/%Y')}" if f.scadenza else "scadenza non indicata")
        if f.destinatari:
            bando.append("destinatari: " + ", ".join(str(d).replace("_", " ") for d in f.destinatari))
        if f.dotazione:
            bando.append(f"dotazione {f.dotazione}")
        parti.append("; ".join(bando) + ".")
    return T.Passaggio("scheda", "\n".join(parti))


def vettore_in_byte(v: list[float]) -> bytes:
    return array("f", unitario(v)).tobytes()


def byte_in_vettore(b: bytes) -> list[float]:
    a = array("f")
    a.frombytes(b)
    return a.tolist()


@dataclass
class Esito:
    stato: str  # aggiornata, invariata, errore
    passaggi: int = 0
    messaggio: str | None = None
    chiamate: int = 0


@dataclass
class Indicizzatore:
    normattiva: object | None  # common.normattiva.NormattivaClient (o finto nei test)
    http: httpx.AsyncClient | None = None  # senza proxy (common/rete.py)
    embedding: object | None = None  # common.embedding.ClientEmbedding
    oggi: date = field(default_factory=date.today)
    max_articoli: int = MAX_ARTICOLI
    pausa: float = 0.0
    forza_enumerazione: bool = False

    # --- Normattiva ---------------------------------------------------------------------------

    async def _articolo(self, db: AsyncSession, urn: Urn, articolo: str, esito: Esito):
        """Versione dell'articolo vigente oggi: (versione, vigente) o (None, None) se non esiste."""
        versione = await versione_alla_data(db, urn.atto, articolo, self.oggi)
        if versione is not None:
            return versione, True
        try:
            esito.chiamate += 1
            testo = await scarica_testo(self.normattiva, urn.con_articolo(articolo), self.oggi)
        except AttoNonTrovato:
            return None, None
        except RisultatoAmbiguo:
            return None, None
        finally:
            if self.pausa:
                await asyncio.sleep(self.pausa)
        versione = await salva_versione(db, urn.atto, articolo, testo)
        return versione, testo.in_vigore_al(self.oggi)

    async def _articoli_noti(self, db: AsyncSession, urn: Urn, f: M.SpecFonte) -> list[str] | None:
        d = f.dettagli or {}
        quando = d.get("enumerati_il")
        if self.forza_enumerazione or not d.get("articoli") or not quando:
            return None
        try:
            if datetime.fromisoformat(quando).date() < self.oggi - timedelta(days=RIENUMERA_GIORNI):
                return None
        except ValueError:
            return None
        return list(d["articoli"])

    async def _enumera(self, db: AsyncSession, urn: Urn, esito: Esito) -> tuple[list[tuple[str, dict]], int]:
        """Articoli vigenti (numero, struttura) e quanti non vigenti, scorrendo 1, 2, 3... e i -bis."""
        vigenti: list[tuple[str, dict]] = []
        non_vigenti = mancanti = 0
        n = 0
        while mancanti < MANCANTI_STOP and len(vigenti) + non_vigenti < self.max_articoli:
            n += 1
            versione, vigente = await self._articolo(db, urn, str(n), esito)
            if versione is None:
                mancanti += 1
                continue
            mancanti = 0
            if vigente:
                vigenti.append((str(n), versione.struttura_json))
            else:
                non_vigenti += 1
            for s in SUFFISSI:  # articoli inseriti: 3-bis, 3-ter...
                numero = f"{n}-{s}"
                v, vig = await self._articolo(db, urn, numero, esito)
                if v is None:
                    break
                if vig:
                    vigenti.append((numero, v.struttura_json))
                else:
                    non_vigenti += 1
        return vigenti, non_vigenti

    async def _norma_normattiva(self, db: AsyncSession, f: M.SpecFonte, esito: Esito) -> list[T.Passaggio]:
        urn = Urn.parse(f.urn)
        f.urn_atto = urn.atto
        dettagli = dict(f.dettagli or {})
        if urn.articolo:  # la fonte è un solo articolo
            v, vig = await self._articolo(db, urn, urn.articolo, esito)
            if v is None:
                raise AttoNonTrovato(f"{urn} non trovato su Normattiva")
            articoli = [(urn.articolo, v.struttura_json)] if vig else []
            non_vigenti = 0 if vig else 1
        else:
            noti = await self._articoli_noti(db, urn, f)
            if noti is not None:
                articoli, non_vigenti = [], 0
                for numero in noti:
                    v, vig = await self._articolo(db, urn, numero, esito)
                    if v is not None and vig:
                        articoli.append((numero, v.struttura_json))
                    elif v is not None:
                        non_vigenti += 1
            else:
                articoli, non_vigenti = await self._enumera(db, urn, esito)
                dettagli["enumerati_il"] = self.oggi.isoformat()
            if not articoli and not non_vigenti:
                raise AttoNonTrovato(f"{urn.atto}: nessun articolo trovato su Normattiva")
        dettagli["articoli"] = [a for a, _ in articoli] if articoli else dettagli.get("articoli", [])
        dettagli["articoli_non_vigenti"] = non_vigenti
        if not articoli and non_vigenti:
            dettagli["normattiva"] = "abrogato"
            if f.stato == M.VIGENTE:
                f.stato = M.ABROGATO
                log.info("%s: nessun articolo vigente su Normattiva, segnata come abrogata", f.estremi)
        else:
            dettagli["normattiva"] = "vigente"
        f.dettagli = dettagli
        passaggi: list[T.Passaggio] = []
        for numero, struttura in articoli:
            passaggi += T.passaggi_articolo(numero, struttura or {}, urn.allegato)
        return passaggi

    # --- EUR-Lex e indirizzi --------------------------------------------------------------------

    async def _scarica_testo(self, url: str) -> str:
        if self.http is None:
            raise ValueError("scaricamento non disponibile")
        r = await rete.scarica(self.http, url, timeout=TIMEOUT, max_byte=MAX_BYTE,
                               intestazioni={"User-Agent": UTENTE_AGENTE})  # fmt: skip
        if r.stato >= 400:
            raise ValueError(f"il sito ha risposto con l'errore HTTP {r.stato}")
        return T.da_contenuto(r.contenuto, r.tipo, r.codifica)

    async def _norma_eurlex(self, f: M.SpecFonte, esito: Esito) -> list[T.Passaggio]:
        dettagli = dict(f.dettagli or {})
        if self.http is not None:
            try:
                esito.chiamate += 1
                info = await eurlex.atto(self.http, f.celex)
                atto = info.get("atto") or {}
                dettagli["eurlex"] = {"in_vigore": atto.get("in_vigore"), "fine_validita": atto.get("fine_validita")}
                if atto.get("in_vigore") is False and f.stato == M.VIGENTE:
                    f.stato = M.ABROGATO
            except (FonteNonRaggiunta, ValueError) as e:
                dettagli["eurlex_errore"] = str(e)[:300]
        f.dettagli = dettagli
        testo = await self._scarica_testo(f.url or url_eurlex_testo(f.celex))
        return T.passaggi_testo(testo)

    async def _da_indirizzo(self, f: M.SpecFonte) -> list[T.Passaggio]:
        testo = await self._scarica_testo(f.url)
        if not testo.strip():
            raise ValueError("testo non estraibile (documento scansionato o formato non letto)")
        return T.passaggi_testo(testo)

    # --- fonte ----------------------------------------------------------------------------------

    async def passaggi(self, db: AsyncSession, f: M.SpecFonte, esito: Esito) -> list[T.Passaggio]:
        if f.categoria == M.NORMA and f.urn and self.normattiva is not None:
            try:
                return await self._norma_normattiva(db, f, esito)
            except AttoNonTrovato:
                # es. decreto ministeriale senza numero, non pubblicato su Normattiva: l'indirizzo, se c'è
                if not f.url or f.tipo == "norma_tecnica":
                    raise
                f.dettagli = {**(f.dettagli or {}), "normattiva": "non trovato"}
                return await self._da_indirizzo(f)
        if f.categoria == M.NORMA and f.celex:
            return await self._norma_eurlex(f, esito)
        if f.url and f.tipo != "norma_tecnica":
            return await self._da_indirizzo(f)
        return []

    async def indicizza(self, db: AsyncSession, f: M.SpecFonte) -> Esito:
        """Aggiorna testo e passaggi della fonte (senza commit). Un errore resta nella fonte."""
        esito = Esito("invariata")
        f.ultimo_controllo = M.adesso()
        try:
            passaggi = await self.passaggi(db, f, esito)
            f.errore = None
        except (NormattivaError, FonteNonRaggiunta, rete.UrlNonConsentito, httpx.HTTPError, ValueError) as e:
            messaggio = str(e) or type(e).__name__
            f.errore = messaggio[:2000]
            esito.stato, esito.messaggio = "errore", messaggio
            if f.impronta_testo:  # si tiene l'indice della volta precedente
                return esito
            passaggi = []
        tutti = [scheda(f), *passaggi]
        esito.passaggi = len(tutti)
        nuova = T.impronta(tutti)
        if nuova == f.impronta_testo:
            return esito
        await self.salva(db, f, tutti)
        f.impronta_testo = nuova
        f.testo_aggiornato_il = M.adesso()
        if esito.stato != "errore":
            esito.stato = "aggiornata"
        return esito

    async def salva(self, db: AsyncSession, f: M.SpecFonte, passaggi: list[T.Passaggio]) -> None:
        await db.execute(delete(M.SpecPassaggio).where(M.SpecPassaggio.fonte_id == f.id))
        vettori: list[list[float] | None] = [None] * len(passaggi)
        modello = None
        if self.embedding is not None and passaggi:
            try:
                testi = [f"{f.estremi}, {p.riferimento}\n{p.testo}"[:4000] for p in passaggi]
                vettori = await self.embedding.vettori(testi)
                modello = getattr(self.embedding, "modello", None)
            except Exception as e:  # noqa: BLE001 - senza vettori resta la ricerca per parole
                log.warning("Vettori dei passaggi di %s non calcolati: %s", f.estremi, e)
                vettori = [None] * len(passaggi)
        for i, p in enumerate(passaggi):
            db.add(M.SpecPassaggio(
                fonte_id=f.id, argomento_id=f.argomento_id, ordine=i, riferimento=p.riferimento[:200], testo=p.testo,
                termini=" ".join(radici(f"{p.riferimento} {p.testo}")), impronta=p.impronta,
                vettore=vettore_in_byte(vettori[i]) if vettori[i] else None,
                modello_vettore=modello if vettori[i] else None,
            ))  # fmt: skip
        await db.flush()


async def fonti_da_indicizzare(db: AsyncSession, ente_id: str, argomento_id: str | None = None) -> list[M.SpecFonte]:
    """Fonti valide (anche quelle notturne da verificare, che si indicizzano per poterle valutare); i
    documenti della cartella NORMATIVA no: si leggono dai file (cartella.py)."""
    q = select(M.SpecFonte).where(M.SpecFonte.ente_id == ente_id, M.SpecFonte.valido_al.is_(None),
                                  M.SpecFonte.origine != M.CARTELLA)  # fmt: skip
    if argomento_id:
        q = q.where(M.SpecFonte.argomento_id == argomento_id)
    return list((await db.scalars(q.order_by(M.SpecFonte.argomento_id, M.SpecFonte.chiave))).all())
