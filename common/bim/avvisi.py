"""BIM: avvisi per e-mail (progettazione/aura_bim_2.md).

Chi fa un'azione chiama [accoda] nella stessa transazione: se l'azione non si salva, l'avviso non esiste. Il worker
(worker/src/bim_avvisi.py) aspetta che gli avvisi ravvicinati alla stessa persona siano finiti, ne fa una sola e-mail e la passa
alla posta dell'ente (common/posta.py), che la spedisce e riprova.

Un avviso non arriva mai a chi ha fatto l'azione ([autore]) né a chi li ha spenti."""

from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from common.bim.modelli import BimCommento, BimSegnalazione, adesso
from common.bim.modelli_automazioni import BimAutomazioneSeguace
from common.bim.modelli_flussi import IN_CODA, INVIATO, NON_INVIATO, BimAvviso, BimAvvisoPreferenza
from common.collegamenti import pagina
from common.models import Ente, User
from common.posta import accoda as accoda_email
from common.posta import indirizzo_app, indirizzo_valido

log = logging.getLogger("common.bim.avvisi")

ORIGINE = "avvisi_bim"
SCHEDA = "Cantiere e BCF"
DA_VERIFICARE = "Da verificare"
CHIUSE = ("risolta", "chiusa", "resolved", "closed")  # stati che chiudono una segnalazione, anche di un BCF inglese
GIORNI_SCADENZA = 3  # «scadenza imminente»
RACCOLTA = timedelta(minutes=2)  # si aspetta che non ne arrivino altri alla stessa persona
ATTESA_MASSIMA = timedelta(minutes=10)
RIPROVA = timedelta(hours=1)  # posta dell'ente non configurata
TROPPO_VECCHIO = timedelta(days=3)
MASSIMO_EMAIL = 60  # avvisi scritti per intero in una e-mail


async def spenti(db, ids: set[str]) -> set[str]:
    if not ids:
        return set()
    return set((await db.scalars(select(BimAvvisoPreferenza.user_id).where(BimAvvisoPreferenza.user_id.in_(ids), BimAvvisoPreferenza.attivi.is_(False)))).all())


async def accoda(db, *, ente_id: str, destinatari: list[str], tipo: str, titolo: str, testo: str, scheda: str | None = None,
                 oggetto_id: str | None = None, autore: str | None = None, chiave: str | None = None) -> int:  # fmt: skip
    """Mette in coda un avviso per ognuno dei [destinatari] (User.id), senza commit; quanti ne ha accodati. [scheda]: nome della
    scheda della voce BIM da aprire; [autore]: User.id di chi ha fatto l'azione, che non si avvisa; [chiave]: la stessa persona
    riceve l'avviso con questa chiave una volta sola."""
    ids = {d for d in destinatari if d and d != autore}
    if not ids:
        return 0
    attivi = set((await db.scalars(select(User.id).where(User.id.in_(ids), User.ente_id == ente_id, User.attivo.is_(True)))).all())
    n = 0
    for id_ in sorted(attivi - await spenti(db, attivi)):
        k = f"{chiave}:{id_}"[:191] if chiave else None
        if k and await db.scalar(select(BimAvviso.id).where(BimAvviso.chiave == k)) is not None:
            continue
        a = BimAvviso(ente_id=ente_id, user_id=id_, tipo=tipo[:40], titolo=" ".join(titolo.split())[:500], testo=testo[:10_000], scheda=scheda, oggetto_id=oggetto_id,
                      chiave=k, stato=IN_CODA, creato_il=adesso())  # fmt: skip
        try:
            async with db.begin_nested():
                db.add(a)
        except IntegrityError:  # stessa chiave, accodata da un altro worker
            continue
        n += 1
    return n


# --- segnalazioni ---------------------------------------------------------------------------------------------


def chiusa(stato: str | None) -> bool:
    return (stato or "").strip().lower() in CHIUSE


async def interessati(db, s: BimSegnalazione, altri: set[str] = frozenset()) -> list[str]:
    """Chi segue una segnalazione: l'assegnatario, chi l'ha creata (o segue l'automazione da cui è nata) e [altri] nomi utente."""
    nomi = {x for x in (s.creato_da, *altri) if x}
    ids = set((await db.scalars(select(User.id).where(User.ente_id == s.ente_id, User.username.in_(nomi)))).all()) if nomi else set()
    if automazione := (s.extra or {}).get("automazione"):  # nata da un controllo automatico (segnalazioni.py): chi lo segue
        ids |= set((await db.scalars(select(BimAutomazioneSeguace.user_id).where(BimAutomazioneSeguace.automazione_id == str(automazione)))).all())
    return sorted(ids | ({s.assegnato_id} if s.assegnato_id else set()))


def nome_segnalazione(s: BimSegnalazione) -> str:
    return f"segnalazione n. {s.numero} «{s.titolo}»"


def _chi(u: User) -> str:
    return (u.nome_completo or u.username).strip()


async def segnalazione_cambiata(db, s: BimSegnalazione, autore: User, *, assegnato_prima: str | None, stato_prima: str) -> int:
    """Dopo una creazione o una modifica: assegnazione alla persona nuova, cambio di stato a chi segue la segnalazione."""
    comuni = {"ente_id": s.ente_id, "scheda": SCHEDA, "oggetto_id": s.id, "autore": autore.id}
    scadenza = f" Scadenza {s.scadenza:%d/%m/%Y}." if s.scadenza else ""
    n, nuovo = 0, s.assegnato_id if s.assegnato_id != assegnato_prima else None
    if nuovo:
        n += await accoda(db, destinatari=[nuovo], tipo="assegnazione", titolo=f"Ti è stata assegnata la {nome_segnalazione(s)}",
                          testo=f"Da {_chi(autore)}, stato «{s.stato}».{scadenza}", **comuni)  # fmt: skip
    if s.stato != stato_prima:
        verifica = s.stato == DA_VERIFICARE
        n += await accoda(db, destinatari=[i for i in await interessati(db, s) if i != nuovo], tipo="da_verificare" if verifica else "stato",
                          titolo=f"Da verificare la {nome_segnalazione(s)}" if verifica else f"«{s.stato}» la {nome_segnalazione(s)}",
                          testo=f"{_chi(autore)} ha cambiato lo stato da «{stato_prima}» a «{s.stato}».{scadenza}", **comuni)  # fmt: skip
    return n


async def commentata(db, s: BimSegnalazione, c: BimCommento, autore: User) -> int:
    """A chi segue la segnalazione e a chi l'ha già commentata."""
    altri = set((await db.scalars(select(BimCommento.autore).where(BimCommento.segnalazione_id == s.id))).all())
    return await accoda(db, ente_id=s.ente_id, destinatari=await interessati(db, s, altri), tipo="commento", titolo=f"Commento alla {nome_segnalazione(s)}",
                        testo=f"{_chi(autore)}: {c.testo}", scheda=SCHEDA, oggetto_id=s.id, autore=autore.id)  # fmt: skip


def email_commento(s: BimSegnalazione, c: BimCommento, autore: User, indirizzo: str | None) -> tuple[str, str]:
    """Il commento come e-mail scritta da una persona, non un avviso: oggetto e testo, con il collegamento alla segnalazione."""
    corpo = [f"{_chi(autore)} ti scrive a proposito della {nome_segnalazione(s)}.", "", c.testo.strip(), "",
             f"Stato: {s.stato}" + (f". Scadenza: {s.scadenza:%d/%m/%Y}" if s.scadenza else "") + (f". Assegnata a {s.assegnato_a}" if s.assegnato_a else "") + "."]  # fmt: skip
    if link := pagina(indirizzo, "bim", SCHEDA, oggetto=s.id):
        corpo += [f"Apri la segnalazione: {link}"]
    corpo += ["", "--", f"Inviata da AURA su richiesta di {_chi(autore)}. Per rispondere scrivi un commento nella segnalazione."]
    return f"AURA – BIM: {' '.join(nome_segnalazione(s).split())}"[:255], "\n".join(corpo)


async def scadenze(db) -> int:
    """Le segnalazioni aperte che scadono entro [GIORNI_SCADENZA] giorni: un avviso solo per scadenza e per persona."""
    oggi, n = adesso().date(), 0
    righe = (await db.scalars(select(BimSegnalazione).where(BimSegnalazione.scadenza >= oggi, BimSegnalazione.eliminato_il.is_(None),
                                                            BimSegnalazione.scadenza <= oggi + timedelta(days=GIORNI_SCADENZA)))).all()  # fmt: skip
    for s in righe:
        if chiusa(s.stato):
            continue
        giorni = (s.scadenza - oggi).days
        quando = "oggi" if giorni == 0 else "domani" if giorni == 1 else f"fra {giorni} giorni"
        n += await accoda(db, ente_id=s.ente_id, destinatari=[s.assegnato_id] if s.assegnato_id else await interessati(db, s), tipo="scadenza",
                          titolo=f"Scade {quando} la {nome_segnalazione(s)}", testo=f"Scadenza {s.scadenza:%d/%m/%Y}, stato «{s.stato}».",
                          scheda=SCHEDA, oggetto_id=s.id, chiave=f"scadenza:{s.id}:{s.scadenza}")  # fmt: skip
    return n


# --- e-mail ---------------------------------------------------------------------------------------------------


def collegamento(indirizzo: str | None, a: BimAvviso) -> str | None:
    """L'indirizzo che apre AURA sulla scheda e sull'oggetto (common/collegamenti.py)."""
    return pagina(indirizzo, "bim", *([a.scheda] if a.scheda else []), oggetto=a.oggetto_id)


def componi(avvisi: list[BimAvviso], indirizzo: str | None) -> tuple[str, str]:
    """Una sola e-mail con tutti gli avvisi, nell'ordine; quelli dello stesso oggetto stanno insieme."""
    oggetto = f"AURA – BIM: {avvisi[0].titolo}" if len(avvisi) == 1 else f"AURA – BIM: {len(avvisi)} avvisi"
    per: dict[tuple, list[BimAvviso]] = {}
    for a in avvisi[:MASSIMO_EMAIL]:
        per.setdefault((a.scheda, a.oggetto_id) if a.oggetto_id else (a.id,), []).append(a)
    corpo: list[str] = []
    for gruppo in per.values():
        for a in gruppo:
            corpo += [a.titolo[:1].upper() + a.titolo[1:], *a.testo[:600].splitlines()]
        corpo += [c for c in (collegamento(indirizzo, gruppo[-1]),) if c] + [""]
    if len(avvisi) > MASSIMO_EMAIL:
        corpo += [f"… e altri {len(avvisi) - MASSIMO_EMAIL} avvisi: si vedono in AURA, voce BIM.", ""]
    corpo += ["--", "Messaggio automatico di AURA. Gli avvisi si spengono in BIM → Cantiere e BCF → Segnalazioni, con la campana."]
    return oggetto, "\n".join(corpo)


async def invia_in_coda(db) -> dict[str, int]:
    """Passa alla posta gli avvisi pronti; senza commit. L'e-mail e il segno «inviato» stanno nella stessa transazione: un
    riavvio a metà non la ripete."""
    ora, conti = adesso(), {"email": 0, "avvisi": 0, "non_inviati": 0}
    q = select(BimAvviso).where(BimAvviso.stato == IN_CODA, or_(BimAvviso.prossimo_il.is_(None), BimAvviso.prossimo_il <= ora)).order_by(BimAvviso.id).limit(2000)
    if db.bind.dialect.name != "sqlite":
        q = q.with_for_update(skip_locked=True)
    per: dict[tuple[str, str], list[BimAvviso]] = {}
    for a in (await db.scalars(q)).all():
        per.setdefault((a.ente_id, a.user_id), []).append(a)
    if not per:
        return conti
    pronti = {}
    for chi, avvisi in per.items():
        quando = [a.creato_il for a in avvisi]
        if max(quando) > ora - RACCOLTA and min(quando) > ora - ATTESA_MASSIMA:
            continue
        pronti[chi] = avvisi
    ids = {u for _, u in pronti}
    utenti = {u.id: u for u in (await db.scalars(select(User).where(User.id.in_(ids)))).all()} if ids else {}
    no = await spenti(db, ids)
    enti: dict[str, tuple[Ente | None, str | None]] = {}

    def chiudi(avvisi: list[BimAvviso], stato: str, motivo: str | None = None) -> None:
        for a in avvisi:
            a.stato, a.motivo, a.chiuso_il = stato, motivo, ora
        conti["avvisi" if stato == INVIATO else "non_inviati"] += len(avvisi)

    for (ente_id, user_id), avvisi in pronti.items():
        if ente_id not in enti:
            ente = await db.get(Ente, ente_id)
            enti[ente_id] = ente, await indirizzo_app(db, ente) if ente else None
        ente, indirizzo = enti[ente_id]
        u = utenti.get(user_id)
        if u is None or not u.attivo or ente is None:
            chiudi(avvisi, NON_INVIATO, "L'utente non è più attivo")
        elif user_id in no:
            chiudi(avvisi, NON_INVIATO, "La persona ha spento gli avvisi")
        elif not indirizzo_valido(u.email):
            chiudi(avvisi, NON_INVIATO, "L'utente non ha un indirizzo e-mail")
        elif accoda_email(db, ente, [u.email], *componi(avvisi, indirizzo), origine=ORIGINE):
            conti["email"] += 1
            chiudi(avvisi, INVIATO)
        else:  # l'ente non ha la posta in uscita: si aspetta che la configurino, non per sempre
            vecchi = [a for a in avvisi if a.creato_il < ora - TROPPO_VECCHIO]
            chiudi(vecchi, NON_INVIATO, "La posta in uscita dell'ente non è configurata")
            for a in avvisi:
                if a not in vecchi:
                    a.prossimo_il, a.motivo = ora + RIPROVA, "La posta in uscita dell'ente non è configurata"
    return conti
