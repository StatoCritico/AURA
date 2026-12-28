"""Contabilità → Liquidazione: trasmissione agli amministrativi, liquidazione e copia nella cartella del contratto (23/12/2026).

Un invio non parte mai due volte per errore: la chiave creata con l'anteprima è unica e le fatture si «prendono» con un solo
UPDATE prima di chiamare il server di posta. Se l'invio fallisce si lasciano; se il programma si ferma a metà la trasmissione
resta «in corso» e un utente dice com'è andata ([risolvi]).

L'invio è per e-mail; la liquidazione nel gestionale contabile la fanno a mano gli Amministrativi.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import html as H
import logging
import zipfile
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError

from common import collegamenti
from common import archivio, posta
from common import destinatari_email as DE
from common.contabilita import fatture as F
from common.contabilita import liquidazione as L
from common.contabilita.contratti_dati import dati_contratti
from common.contabilita.liquidazione_modelli import (
    DA_ESAMINARE,
    FIRMATA,
    IN_CORSO,
    IN_FIRMA,
    INVIATA,
    LIQUIDATA,
    NON_INVIATA,
    ORIGINALE,
    PARZIALE,
    STATI,
    TRASMESSA,
    Documento,
    Lotto,
    Pratica,
    Trasmissione,
)
from common.contabilita.modelli import Fattura, QuotaFattura
from common.contabilita.numeri import cent, euro
from common.contratti.modelli import OrdineLavoro
from common.contratti.odl import cartella_odl, e_applicativo
from common.models import Ente, User, nuovo_id

log = logging.getLogger("common.contabilita.liquidazione")

MAX_ZIP = 200 * 1024 * 1024
MINUTI_INCERTA = 10
SECONDI_GESTIONALE = 40
_MIME = {".pdf": "application/pdf", ".xml": "application/xml", ".p7m": "application/pkcs7-mime"}


@dataclass
class Voce:
    fattura: Fattura
    pratica: Pratica
    quote: list[QuotaFattura]
    doc: Documento
    allegati: list[dict[str, Any]] = field(default_factory=list)  # nome, percorso, dimensione

    @property
    def peso(self) -> int:
        """Byte nell'e-mail: il base64 aggiunge un terzo, più gli a capo e le intestazioni."""
        return sum(a["dimensione"] * 137 // 100 + 500 for a in self.allegati)


@dataclass
class Piano:
    voci: list[Voce] = field(default_factory=list)
    bloccate: list[dict[str, Any]] = field(default_factory=list)
    parti: list[tuple[list[Voce], bool]] = field(default_factory=list)  # (fatture, con gli allegati)
    avvisi: list[str] = field(default_factory=list)
    contratti: dict[int, dict[str, Any]] = field(default_factory=dict)
    ordini: dict[str, int] = field(default_factory=dict)


# --------------------------------------------------------------------------- preparazione


async def prepara(g: L.Giro, ids: list[str], *, nuovo_invio: bool = False) -> Piano:
    """Le fatture che si possono trasmettere e quelle bloccate, con il perché."""
    piano = Piano()
    for f, quote in await g.fatture(ids):
        p = await g.pratica(f)
        stato = L.stato_giro(f, p)
        doc = await g.s.get(Documento, p.documento_id) if p.documento_id else None
        motivo = None
        if not g.ambito.firma(q.contratto_id for q in quote):
            motivo = "La trasmette il RUP del contratto"
        elif p.trasmissione_id and (t := await g.s.get(Trasmissione, p.trasmissione_id)) is not None and t.stato == IN_CORSO:
            motivo = "Un invio è rimasto a metà: indica in «Trasmissioni» se l'e-mail è arrivata" if incerta(t) else "È già in trasmissione"
        elif stato == TRASMESSA and not nuovo_invio:
            motivo = "Già trasmessa: per rimandarla usa «Invia di nuovo»"
        elif stato != FIRMATA and not (nuovo_invio and stato == TRASMESSA):
            motivo = "Prima va firmata" if stato in (DA_ESAMINARE, IN_FIRMA) else f"È {STATI[stato].lower()}"
        elif doc is None or not doc.firmato_percorso:
            motivo = "Manca il documento firmato"
        elif not L.confermata(quote) and not p.senza_cig_motivo:
            motivo = "Il contratto è da confermare" if quote else "Manca il contratto: assegnalo o scrivi il motivo («fattura senza CIG»)"
        if motivo:
            piano.bloccate.append(L._esclusa(f, motivo))
            continue
        v = Voce(f, p, quote, doc)
        v.allegati = await _allegati(g, f, p, doc)
        piano.voci.append(v)
    ids_contratti = {q.contratto_id for v in piano.voci for q in v.quote}
    piano.contratti = await dati_contratti(g.sd, ids_contratti) if ids_contratti else {}
    if ids_ordini := {q.ordine_id for v in piano.voci for q in v.quote if q.ordine_id}:
        piano.ordini = {o.id: o.numero for o in (await g.s.scalars(select(OrdineLavoro).where(OrdineLavoro.id.in_(ids_ordini)))).all()}
    imp = await L.impostazioni(g.s, g.ente_id)
    _dividi(piano, imp["max_mb"] * 1024 * 1024, imp["oltre"])
    return piano


async def _allegati(g: L.Giro, f: Fattura, p: Pratica, doc: Documento) -> list[dict[str, Any]]:
    """Il documento firmato e il file originale (che manca se si è firmato proprio quello)."""
    uscita = [{"nome": doc.firmato_nome, "percorso": doc.firmato_percorso, "dimensione": doc.firmato_dimensione, "sha256": doc.firmato_sha256}]
    lotto = await g.s.get(Lotto, doc.lotto_id)
    if f.percorso and lotto is not None and lotto.contenuto != ORIGINALE and f.origine != "pdf":
        try:
            contenuto = await asyncio.to_thread(archivio.leggi, g.archivio_dir, f.percorso)
        except archivio.FileNonInArchivio:
            return uscita
        uscita.append({"nome": f"{p.codice}_originale_{F.nome_originale(f)}", "percorso": f.percorso, "dimensione": len(contenuto),
                       "sha256": hashlib.sha256(contenuto).hexdigest()})  # fmt: skip
    return uscita


def _dividi(piano: Piano, massimo: int, oltre: str) -> None:
    if not piano.voci:
        return
    grandi = [v for v in piano.voci if v.peso > massimo]
    altre = [v for v in piano.voci if v.peso <= massimo]
    if oltre == "collegamento" and sum(v.peso for v in piano.voci) > massimo:
        piano.parti = [(piano.voci, False)]
        piano.avvisi.append(f"Gli allegati superano {massimo // 1048576} MB: l'e-mail porta l'elenco e i documenti si scaricano da AURA")
        return
    gruppo: list[Voce] = []
    for v in altre:
        if gruppo and sum(x.peso for x in gruppo) + v.peso > massimo:
            piano.parti.append((gruppo, True))
            gruppo = []
        gruppo.append(v)
    if gruppo:
        piano.parti.append((gruppo, True))
    if grandi:
        piano.parti.append((grandi, False))
        piano.avvisi.append(f"{len(grandi)} fatture hanno allegati oltre {massimo // 1048576} MB: partono con un'e-mail senza allegati, da scaricare in AURA")
    if len(piano.parti) > 1:
        piano.avvisi.append(f"L'invio è diviso in {len(piano.parti)} e-mail")


COLONNE = ("Codice", "Fornitore", "Numero", "Data", "CIG", "CUP", "Contratto", "Imponibile", "IVA", "Totale", "Scadenza", "Quota (imponibile)")


def _codici(della_fattura: list[str] | None, del_contratto: list[str] | None, sola: bool) -> list[str]:
    """Quelli scritti nella fattura; con più contratti solo quelli del contratto della riga. Se mancano, il principale del contratto."""
    nella = [x for x in della_fattura or [] if sola or x in (del_contratto or [])]
    return nella or (del_contratto or [])[:1]


def tabella(piano: Piano, voci: list[Voce]) -> list[list[str]]:
    """Una riga per fattura; con più contratti una riga per quota, con i dati della fattura solo nella prima."""
    righe = []
    for v in voci:
        f = v.fattura
        s = -1 if f.segno < 0 else 1
        testata = [v.pratica.codice, f.fornitore or "", f.numero, f"{f.data:%d/%m/%Y}" if f.data else ""]
        importi = [euro(None if x is None else x * s) for x in (f.imponibile, f.iva, f.totale)] + [f"{f.data_scadenza:%d/%m/%Y}" if f.data_scadenza else ""]
        if not v.quote:
            righe.append([*testata, ", ".join(f.cig or []), ", ".join(f.cup or []), f"Senza contratto: {v.pratica.senza_cig_motivo}", *importi, ""])
        for i, q in enumerate(v.quote):
            c = piano.contratti.get(q.contratto_id) or {}
            cig, cup = (_codici(getattr(f, k), c.get(k), len(v.quote) == 1) for k in ("cig", "cup"))
            nome = f"{c.get('codice') or q.contratto_id}" + (f" OdL {piano.ordini[q.ordine_id]:02d}" if q.ordine_id in piano.ordini else "")
            righe.append([*(testata if i == 0 else [testata[0], "", "", ""]), ", ".join(cig), ", ".join(cup), nome,
                          *(importi if i == 0 else ["", "", "", ""]), euro(q.imponibile * s) if len(v.quote) > 1 else ""])  # fmt: skip
    return righe


def componi(piano: Piano, parte: int, ente: str, mittente: str, nota: str | None, indirizzo: str | None, nuovo_invio: bool) -> tuple[str, str, str]:
    """(oggetto, testo, html) di una delle e-mail."""
    voci, con_allegati = piano.parti[parte]
    totale = sum((v.fattura.totale * v.fattura.segno for v in voci if v.fattura.totale is not None), Decimal(0))
    quante = f"{len(voci)} fattur{'a' if len(voci) == 1 else 'e'}"
    di = f" ({parte + 1} di {len(piano.parti)})" if len(piano.parti) > 1 else ""
    oggetto = f"{'Nuovo invio - ' if nuovo_invio else ''}Fatture da liquidare: {quante}, {euro(totale)} euro{di} - {mittente}"
    righe = tabella(piano, voci)
    saluto = f"{mittente} trasmette per la liquidazione {quante}, per un totale di {euro(totale)} euro."
    dove = "In allegato, per ogni fattura, il documento firmato e il file originale." if con_allegati else "Gli allegati sono troppo grandi per l'e-mail."
    pagina = collegamenti.pagina(indirizzo, "contabilita", "Liquidazione")
    link = (f"In AURA: Contabilità → Liquidazione → «Da liquidare»{f' ({pagina})' if pagina else ''}. Lì si scaricano i documenti, si segnano le "
            "fatture liquidate o si rimandano al RUP.")  # fmt: skip
    blocchi = ["\n".join(f"  {n}: {x}" for n, x in zip(COLONNE, r, strict=True) if x) for r in righe]
    testo = "\n\n".join(x for x in (saluto, nota, *blocchi, dove, link, ente) if x)
    stile = "border:1px solid #bbb;padding:4px 6px;text-align:"
    destra = {7, 8, 9, 11}
    corpo = "".join("<tr>" + "".join(f'<td style="{stile}{"right" if i in destra else "left"}">{H.escape(x)}</td>' for i, x in enumerate(r)) + "</tr>" for r in righe)
    p = lambda t: f"<p>{H.escape(t).replace(chr(10), '<br>')}</p>" if t else ""  # noqa: E731
    pagina = (f'<html><body style="font-family:Arial,sans-serif;font-size:13px">{p(saluto)}{p(nota)}<table style="border-collapse:collapse;font-size:12px"><tr>'
              + "".join(f'<th style="{stile}left;background:#e8edf3">{H.escape(c)}</th>' for c in COLONNE) + f"</tr>{corpo}</table>{p(dove)}{p(link)}{p(ente)}</body></html>")  # fmt: skip
    return oggetto[:255], testo, pagina


# --------------------------------------------------------------------------- destinatari


async def destinatari(g: L.Giro) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(predefiniti, altri fra cui scegliere): scelti in Amministrazione → Destinatari delle e-mail, o gli Amministrativi."""

    def vista(u: User) -> dict[str, Any]:
        return {"nome": u.nome_completo or u.username, "email": u.email.strip(), "username": u.username}

    scelti = [u for u in await DE.destinatari(g.s, g.ente_id, L.TIPO_EMAIL) if posta.indirizzo_valido(u.email)]
    predefiniti = {u.email.strip().lower(): vista(u) for u in scelti}
    gid = await DE._gruppo_id(g.s, g.ente_id, "AMMINISTRATIVI")
    q = select(User).where(User.ente_id == g.ente_id, User.attivo.is_(True), or_(User.gruppo_id == gid, User.username == g.username)).order_by(User.nome_completo)
    altri = {u.email.strip().lower(): vista(u) for u in (await g.s.scalars(q)).all() if posta.indirizzo_valido(u.email)}
    return list(predefiniti.values()), [v for k, v in altri.items() if k not in predefiniti]


async def scegli_destinatari(g: L.Giro, chiesti: list[str] | None) -> list[str]:
    predefiniti, altri = await destinatari(g)
    if chiesti is None:
        indirizzi = [x["email"] for x in predefiniti]
    else:
        ammessi = {x["email"].lower(): x["email"] for x in [*predefiniti, *altri]}
        if estranei := [c for c in chiesti if c.strip().lower() not in ammessi]:
            raise L.NonAmmesso(f"Indirizzo non ammesso: {estranei[0]}. I destinatari si scelgono in Amministrazione → Destinatari delle e-mail → Liquidazioni")
        indirizzi = list(dict.fromkeys(ammessi[c.strip().lower()] for c in chiesti))
    if not indirizzi:
        raise L.NonAmmesso("Nessun destinatario: sceglili in Amministrazione → Destinatari delle e-mail → Liquidazioni")
    return indirizzi


# --------------------------------------------------------------------------- canali


@dataclass
class Richiesta:
    """Che cosa serve a un canale per mandare un lotto di fatture."""

    ente: Ente
    piano: Piano
    trasmissione: Trasmissione
    settings: Any
    invio: Callable[..., dict[str, str]] = posta.invia_messaggio


class Canale(ABC):
    codice: str
    nome: str

    @abstractmethod
    async def disponibile(self, g: L.Giro, settings: Any, ente: Ente) -> str | None:
        """None se si può usare, altrimenti perché no."""

    @abstractmethod
    async def manda(self, g: L.Giro, r: Richiesta) -> None:
        """Manda e aggiorna `trasmissione.messaggi`, pratiche e stato. Fa commit dopo ogni messaggio."""


class CanaleEmail(Canale):
    codice, nome = "email", "E-mail agli amministrativi"

    async def disponibile(self, g: L.Giro, settings: Any, ente: Ente) -> str | None:
        return None if posta.config_ente(ente.smtp_json) else "La posta in uscita non è configurata (Amministrazione → Posta)"

    async def manda(self, g: L.Giro, r: Richiesta) -> None:
        t, config = r.trasmissione, posta.config_ente(r.ente.smtp_json)
        ente, indirizzo = r.ente.nome, await posta.indirizzo_app(g.s, r.ente)
        messaggi: list[dict[str, Any]] = []
        for n, (voci, con_allegati) in enumerate(r.piano.parti):
            oggetto, testo, html = componi(r.piano, n, ente, t.mittente or t.utente, t.testo, indirizzo, t.nuovo_invio)
            m: dict[str, Any] = {"parte": n + 1, "oggetto": oggetto, "fatture": [v.fattura.id for v in voci], "con_allegati": con_allegati}
            try:
                allegati, note = await self._allegati(g, voci) if con_allegati else ([], [])
                m["allegati"] = note
                rifiutati = await asyncio.to_thread(r.invio, config, r.settings.chiave_cifratura, t.destinatari, oggetto, testo, r.settings.posta_timeout,
                                                    html=html, allegati=allegati, rispondi_a=t.rispondi_a)  # fmt: skip
            except (posta.ErrorePosta, archivio.FileNonInArchivio) as e:
                dubbio = "" if getattr(e, "definitivo", True) else ". Prima di ripetere chiedi agli amministrativi se è arrivata"
                m |= {"stato": NON_INVIATA, "errore": str(e)[:500] + dubbio}
                log.warning("Trasmissione %s, parte %d non inviata: %s", t.id, n + 1, e)
            else:
                m |= {"stato": INVIATA, "rifiutati": rifiutati or None}
            m["quando"] = datetime.now().isoformat(timespec="seconds")
            messaggi.append(m)
            t.messaggi = list(messaggi)
            for v in voci:
                if m["stato"] == INVIATA:
                    L._segna(v.pratica, TRASMESSA, g.username)
                    await g.evento(v.fattura.id, "trasmessa", f"{'Inviata di nuovo' if t.nuovo_invio else 'Trasmessa'} per e-mail a {', '.join(t.destinatari)}",
                                   {"trasmissione": t.id, "allegati": [a for a in m["allegati"] if v.fattura.id in a["fatture"]]})  # fmt: skip
                else:
                    await _lascia(g, v.pratica, t)
                    await g.evento(v.fattura.id, "non_trasmessa", f"E-mail non partita: {m['errore']}", {"trasmissione": t.id})
            await g.s.commit()
        _chiudi(t)
        await g.s.commit()

    async def _allegati(self, g: L.Giro, voci: list[Voce]) -> tuple[list[posta.Allegato], list[dict[str, Any]]]:
        """I file del messaggio, una volta sola quelli comuni a più fatture; si allega esattamente ciò che si è verificato."""
        file: dict[str, tuple[posta.Allegato, dict[str, Any]]] = {}
        for v in voci:
            for a in v.allegati:
                if a["sha256"] in file:
                    file[a["sha256"]][1]["fatture"].append(v.fattura.id)
                    continue
                contenuto = await asyncio.to_thread(archivio.leggi, g.archivio_dir, a["percorso"])
                if hashlib.sha256(contenuto).hexdigest() != a["sha256"]:
                    raise posta.ErrorePosta(f"Il file {a['nome']} nell'archivio non è più quello verificato: ricarica il documento firmato", definitivo=True)
                file[a["sha256"]] = (posta.Allegato(a["nome"], contenuto, _MIME.get(Path(a["nome"]).suffix.lower(), "application/octet-stream")),
                                     {"nome": a["nome"], "sha256": a["sha256"], "dimensione": len(contenuto), "fatture": [v.fattura.id]})  # fmt: skip
        return [x[0] for x in file.values()], [x[1] for x in file.values()]


class CanalePagina(Canale):
    """Senza e-mail: gli Amministrativi scelti trovano le fatture nella pagina «Da liquidare»."""

    codice, nome = "pagina", "Solo nella pagina «Da liquidare», senza e-mail"

    async def disponibile(self, g: L.Giro, settings: Any, ente: Ente) -> str | None:
        return None

    async def manda(self, g: L.Giro, r: Richiesta) -> None:
        t, voci = r.trasmissione, r.piano.voci
        t.messaggi = [{"parte": 1, "oggetto": t.oggetto, "fatture": [v.fattura.id for v in voci], "con_allegati": False, "allegati": [], "stato": INVIATA,
                       "quando": datetime.now().isoformat(timespec="seconds")}]  # fmt: skip
        for v in voci:
            L._segna(v.pratica, TRASMESSA, g.username)
            await g.evento(v.fattura.id, "trasmessa", "Trasmessa agli Amministrativi nella pagina «Da liquidare»", {"trasmissione": t.id})
        _chiudi(t)
        await g.s.commit()


CANALI: dict[str, Canale] = {c.codice: c for c in (CanaleEmail(), CanalePagina())}


async def canali(g: L.Giro, settings: Any, ente: Ente) -> list[dict[str, Any]]:
    return [{"codice": c.codice, "nome": c.nome, "disponibile": (motivo := await c.disponibile(g, settings, ente)) is None, "motivo": motivo} for c in CANALI.values()]


# --------------------------------------------------------------------------- invio


async def _lascia(g: L.Giro, p: Pratica, t: Trasmissione) -> None:
    """La fattura non è partita: torna libera. Con «Invia di nuovo» resta trasmessa con l'invio precedente."""
    if p.trasmissione_id == t.id:
        p.trasmissione_id = (t.precedenti or {}).get(p.id)


def _chiudi(t: Trasmissione) -> None:
    stati = [m["stato"] for m in t.messaggi or []]
    t.stato = INVIATA if stati and all(s == INVIATA for s in stati) else PARZIALE if any(s in (INVIATA, "incerta") for s in stati) else NON_INVIATA
    t.conclusa_il = datetime.now().replace(microsecond=0)


async def per_chiave(g: L.Giro, chiave: str) -> Trasmissione | None:
    return (await g.s.scalars(select(Trasmissione).where(Trasmissione.ente_id == g.ente_id, Trasmissione.chiave == chiave))).first()


async def trasmetti(g: L.Giro, ente: Ente, settings: Any, ids: list[str], *, chiave: str, canale: str = "email", indirizzi: list[str] | None = None,
                    nota: str | None = None, nuovo_invio: bool = False,
                    invio: Callable[..., dict[str, str]] | None = None) -> tuple[Trasmissione, bool]:  # fmt: skip
    """(trasmissione, già fatta). La stessa [chiave] restituisce l'invio di prima senza ripeterlo. Tutto o niente all'avvio: se una fattura non è
    pronta o la sta mandando un altro, non parte niente."""
    if (t := await per_chiave(g, chiave)) is not None:
        return t, True
    c = CANALI.get(canale)
    if c is None:
        raise L.NonAmmesso("Canale non previsto")
    if motivo := await c.disponibile(g, settings, ente):
        raise L.NonAmmesso(motivo)
    destinatari_ = await scegli_destinatari(g, indirizzi) if canale == "email" else []
    piano = await prepara(g, ids, nuovo_invio=nuovo_invio)
    if piano.bloccate:
        e = piano.bloccate[0]
        raise L.NonAmmesso(f"{e['fornitore'] or 'Fattura'} n. {e['numero']}: {e['motivo']}" + (f" (e altre {len(piano.bloccate) - 1})" if len(piano.bloccate) > 1 else ""))
    if not piano.voci:
        raise L.NonAmmesso("Nessuna fattura da trasmettere")
    precedenti = {v.pratica.id: v.pratica.trasmissione_id for v in piano.voci}
    t = Trasmissione(id=nuovo_id(), ente_id=g.ente_id, chiave=chiave, canale=canale, stato=IN_CORSO, nuovo_invio=nuovo_invio, utente=g.username,
                     mittente=g.ambito.rup_nome or g.nome, rispondi_a=g.email if posta.indirizzo_valido(g.email) else None, destinatari=destinatari_,
                     testo=(nota or "").strip()[:4000] or None, messaggi=[], precedenti=precedenti if nuovo_invio else None,
                     created_at=datetime.now().replace(microsecond=0))  # fmt: skip
    try:
        async with g.s.begin_nested():
            g.s.add(t)
            await g.s.flush()
    except IntegrityError:  # doppio clic: l'altra richiesta è arrivata prima
        return await per_chiave(g, chiave), True
    for v in piano.voci:
        libera = Pratica.trasmissione_id.is_(None) if precedenti[v.pratica.id] is None else Pratica.trasmissione_id == precedenti[v.pratica.id]
        r = await g.s.execute(update(Pratica).where(Pratica.id == v.pratica.id, Pratica.stato == v.pratica.stato, libera).values(trasmissione_id=t.id)
                              .execution_options(synchronize_session=False))  # fmt: skip
        if r.rowcount != 1:
            await g.s.rollback()
            raise L.NonAmmesso("Una delle fatture è in trasmissione da un'altra finestra o da un altro utente: aggiorna l'elenco")
        v.pratica.trasmissione_id = t.id
    t.oggetto = componi(piano, 0, ente.nome, t.mittente or t.utente, None, None, nuovo_invio)[0]
    await g.s.commit()
    richiesta = Richiesta(ente, piano, t, settings)
    if invio is not None:
        richiesta.invio = invio
    await c.manda(g, richiesta)
    return t, False


def incerta(t: Trasmissione) -> bool:
    return t.stato == IN_CORSO and datetime.now() - t.created_at > timedelta(minutes=MINUTI_INCERTA)


async def risolvi(g: L.Giro, t: Trasmissione, arrivata: bool) -> None:
    """Una trasmissione interrotta: l'utente dice se l'e-mail è arrivata."""
    if not incerta(t):
        raise L.NonAmmesso("L'invio è ancora in corso: attendi qualche minuto" if t.stato == IN_CORSO else "L'esito di questa trasmissione è già noto")
    fatte = {i for m in t.messaggi or [] for i in m["fatture"]}
    for p in (await g.s.scalars(select(Pratica).where(Pratica.trasmissione_id == t.id))).all():
        if p.fattura_id in fatte:
            continue
        if arrivata:
            L._segna(p, TRASMESSA, g.username)
        else:
            await _lascia(g, p, t)
        await g.evento(p.fattura_id, "trasmessa" if arrivata else "non_trasmessa", "Invio interrotto: " + (
            "l'utente conferma che l'e-mail è arrivata" if arrivata else "l'utente conferma che l'e-mail non è arrivata"), {"trasmissione": t.id})  # fmt: skip
    t.stato, t.conclusa_il = (INVIATA if arrivata else PARZIALE if fatte else NON_INVIATA), datetime.now().replace(microsecond=0)
    await g.s.flush()


def vista(t: Trasmissione) -> dict[str, Any]:
    return {"id": t.id, "canale": t.canale, "stato": t.stato, "incerta": incerta(t), "nuovo_invio": t.nuovo_invio, "utente": t.utente, "mittente": t.mittente,
            "rispondi_a": t.rispondi_a, "destinatari": t.destinatari or [], "oggetto": t.oggetto, "testo": t.testo, "quando": t.created_at,
            "messaggi": t.messaggi or [], "fatture": sum(len(m["fatture"]) for m in t.messaggi or [])}  # fmt: skip


# --------------------------------------------------------------------------- amministrativi


def _solo_chi_liquida(g: L.Giro) -> None:
    if not g.ambito.liquida:
        raise PermissionError("Lo fanno gli Amministrativi scelti in Amministrazione → Destinatari delle e-mail → Liquidazioni")


async def zip_firmati(g: L.Giro, ids: list[str] | None = None) -> tuple[bytes, int]:
    """(zip dei documenti firmati, quanti) delle fatture da liquidare: tutte, o quelle scelte."""
    _solo_chi_liquida(g)
    q = (select(Documento).join(Pratica, Pratica.documento_id == Documento.id).join(Fattura, Fattura.id == Pratica.fattura_id)
         .where(Pratica.ente_id == g.ente_id, Pratica.stato == TRASMESSA, Documento.firmato_percorso.is_not(None), Fattura.eliminato_il.is_(None),
                Fattura.stato.not_in(("liquidata", "pagata", "contestata", "rifiutata"))).order_by(Fattura.data_scadenza, Documento.firmato_nome))  # fmt: skip
    documenti = {d.firmato_sha256: d for d in (await g.s.scalars(q.where(Fattura.id.in_(ids)) if ids else q)).all()}
    if not documenti:
        raise L.NonAmmesso("Nessun documento firmato da scaricare")
    if sum(d.firmato_dimensione or 0 for d in documenti.values()) > MAX_ZIP:
        raise L.NonAmmesso(f"I documenti superano {MAX_ZIP // 1048576} MB: scegli meno fatture")

    def scrivi() -> bytes:
        b, usati = io.BytesIO(), set()
        with zipfile.ZipFile(b, "w", zipfile.ZIP_STORED) as z:  # PDF e firme non si comprimono
            for d in documenti.values():
                nome = d.firmato_nome if d.firmato_nome not in usati else f"{d.id[:8]}_{d.firmato_nome}"
                usati.add(nome)
                z.writestr(nome, archivio.leggi(g.archivio_dir, d.firmato_percorso))
        return b.getvalue()

    return await asyncio.to_thread(scrivi), len(documenti)


async def liquida(g: L.Giro, voci: list[dict[str, Any]], data: date, atto: str | None = None, mandato: str | None = None, data_mandato: date | None = None) -> dict[str, Any]:
    """Segna liquidate le fatture trasmesse, dopo che l'amministrativo lo ha fatto nel gestionale. L'atto è facoltativo; con il numero del
    mandato si registra anche il pagamento."""
    _solo_chi_liquida(g)
    atto = " ".join((atto or "").split()) or None
    if data > date.today():
        raise L.NonAmmesso("La data della liquidazione è nel futuro")
    importi = {v["fattura_id"]: v.get("importo") for v in voci}
    fatte, escluse = [], []
    for f, _quote in await g.fatture(importi):
        p = await g.pratica(f)
        importo = cent(importi[f.id]) if importi[f.id] is not None else (f.netto_a_pagare if f.netto_a_pagare is not None else f.totale)
        if L.stato_giro(f, p) != TRASMESSA:
            escluse.append(L._esclusa(f, f"È {STATI[L.stato_giro(f, p)].lower()}: si liquida dopo la trasmissione del RUP"))
            continue
        if importo is None or importo <= 0 or (f.totale is not None and importo > f.totale):
            escluse.append(L._esclusa(f, "Importo mancante, nullo o superiore al totale della fattura"))
            continue
        if mandato and f.segno > 0:
            await F.aggiorna_pagamenti(g.s, f, [{"data": data_mandato or data, "importo": importo, "riferimento": mandato}], "manuale")
        L._segna(p, LIQUIDATA, g.username)
        p.data_liquidazione, p.atto, p.importo_liquidato = data, atto and atto[:100], importo
        L.stato_fattura(f, "liquidata", g.username)
        await F.rivedi(g.s, g.sd, f)
        await g.evento(f.id, "liquidata", f"Liquidata il {data:%d/%m/%Y}: {euro(importo)} €" + (f", atto {atto}" if atto else "") + (f", mandato {mandato}" if mandato else ""))
        fatte.append(f.id)
    return {"fatte": fatte, "escluse": escluse}


async def rimanda(g: L.Giro, ente: Ente, ids: list[str], motivo: str) -> dict[str, Any]:
    """Rimanda al RUP con un motivo; l'e-mail va in coda con la stessa transazione."""
    _solo_chi_liquida(g)
    motivo = motivo.strip()
    if len(motivo) < 5:
        raise L.NonAmmesso("Scrivi il motivo")
    fatte, escluse, per_rup = [], [], {}
    for f, quote in await g.fatture(ids):
        p = await g.pratica(f)
        if L.stato_giro(f, p) != TRASMESSA:
            escluse.append(L._esclusa(f, "Non è fra quelle da liquidare"))
            continue
        t = await g.s.get(Trasmissione, p.trasmissione_id) if p.trasmissione_id else None
        contratti = await dati_contratti(g.sd, [q.contratto_id for q in quote])
        indirizzi = {c["rup_email"] for c in contratti.values() if posta.indirizzo_valido(c["rup_email"])} | ({t.rispondi_a} if t and t.rispondi_a else set())
        for a in indirizzi:
            per_rup.setdefault(a.strip().lower(), []).append(f"{p.codice}  {f.fornitore or ''} n. {f.numero} del {f.data:%d/%m/%Y}, {euro(f.totale)} euro")
        L._segna(p, DA_ESAMINARE, g.username, motivo, rimandata=True)
        p.trasmissione_id = None
        await g.evento(f.id, "rimandata", f"Rimandata al RUP: {motivo}")
        fatte.append(f.id)
    indirizzo = await posta.indirizzo_app(g.s, ente)
    in_coda = 0
    for a, righe in per_rup.items():
        testo = (f"{g.nome or g.username} rimanda {len(righe)} fattur{'a' if len(righe) == 1 else 'e'} trasmess{'a' if len(righe) == 1 else 'e'} per la liquidazione.\n\n"
                 f"Motivo: {motivo}\n\n" + "\n".join(righe) + "\n\nIn AURA: Contabilità → Liquidazione, stato «Da esaminare»"
                 + (f" ({collegamenti.pagina(indirizzo, 'contabilita', 'Liquidazione')})" if indirizzo else "") + ".\n\n" + ente.nome)  # fmt: skip
        in_coda += posta.accoda(g.s, ente, [a], f"Fatture rimandate dagli Amministrativi: {len(righe)}", testo, origine="liquidazione_rimandata")
    await g.s.flush()
    return {"fatte": fatte, "escluse": escluse, "email": in_coda}


# --------------------------------------------------------------------------- copia nella cartella del contratto


async def salva_nel_contratto(g: L.Giro, ids: list[str]) -> dict[str, Any]:
    """Copia i documenti firmati nella cartella del contratto: 49_Contab per i lavori, 45_Fatture per gli altri, nella sottocartella
    dell'OdL se la quota ne ha uno con contabilità propria. Mai sopra un file esistente; la stessa copia non si ripete."""
    from common import atti_aura as aa
    from common import fasi_contratti as FC

    salvati, avvisi = [], []
    for f, quote in await g.fatture(ids):
        p = await g.pratica(f)
        doc = await g.s.get(Documento, p.documento_id) if p.documento_id else None
        if doc is None or not doc.firmato_percorso:
            avvisi.append(f"{f.fornitore or ''} n. {f.numero}: manca il documento firmato")
            continue
        contenuto = await asyncio.to_thread(archivio.leggi, g.archivio_dir, doc.firmato_percorso)
        for q in quote:
            if q.proposta:
                avvisi.append(f"n. {f.numero}: contratto da confermare, copia non fatta")
                continue
            c = await aa.contratto(g.s, g.ente_id, str(q.contratto_id), dbn=g.sd)
            base = await aa.cartella_contratto(g.s, c, g.ente_id) if c else None
            if base is None or not await asyncio.to_thread(base.is_dir):
                avvisi.append(f"n. {f.numero}: la cartella del contratto {c['codice'] if c else q.contratto_id} non c'è nell'archivio")
                continue
            cartella = base / FC.PER_CODICE["49" if c["categoria"] == "L" else "45"].cartella
            if q.ordine_id and not e_applicativo(c["codice"]) and (o := await g.s.get(OrdineLavoro, q.ordine_id)):
                cartella /= cartella_odl(o.numero)
            try:
                dove = await asyncio.to_thread(_copia, cartella, doc.firmato_nome, contenuto, doc.firmato_sha256)
            except OSError as e:
                avvisi.append(f"n. {f.numero}: copia non riuscita, {e.strerror or e}")
                continue
            if dove is not None:
                salvati.append(str(dove))
                await g.evento(f.id, "salvata", f"Copia del documento firmato in {dove}", {"sha256": doc.firmato_sha256})
    return {"salvati": salvati, "avvisi": avvisi}


def _copia(cartella: Path, nome: str, contenuto: bytes, sha: str) -> Path | None:
    from common.atti_aura import salva_documento

    if cartella.is_dir():
        radice = nome.split("_")[0]
        for x in cartella.glob(f"{radice}*"):
            if x.is_file() and x.stat().st_size == len(contenuto) and hashlib.sha256(x.read_bytes()).hexdigest() == sha:
                return None
    return salva_documento(cartella, nome, contenuto)
