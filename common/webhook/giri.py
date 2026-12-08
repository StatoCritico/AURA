"""Giri di sincronizzazione dei RUP verso Bitrix24 (tabella webhook_giri): accodamento e
esecuzione nel worker (coda «archivi», messaggio {"giro_webhook_id"}), progettazione/aura_bitrix.md.

Riservatezza: la destinazione è il portale (solo l'host, mai l'indirizzo con il codice), interna
o esterna secondo il webhook. Un giro avviato dalla pagina con la conferma di una persona
(`conferma_uscita`) passa dal controllo con `confermato=True` e il nome di chi ha confermato:
nella modalità bilanciata le e-mail (dati deboli) escono; nella rigida no. Un giro automatico
(dopo un cambio dei RUP) non ha nessuno che confermi: le e-mail già abbinate in un giro confermato
non si inviano di nuovo (`utenti_noti`), le altre restano «da confermare» se il controllo non le
consente (bilanciata e rigida); gli elementi e gli utenti si indicano con ID numerici.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select, update

from common import riservatezza
from common.cifratura import ErroreCifratura, decifra
from common.models import nuovo_id
from common.webhook import modelli as M
from common.webhook import rup as R
from common.webhook.bitrix24 import ClientBitrix24, ErroreBitrix

log = logging.getLogger("common.webhook")

CONTESTO = "webhook Bitrix24: RUP dei contratti"


def _ora() -> datetime:
    return datetime.now().replace(microsecond=0)


def destinazione(w: M.Webhook) -> riservatezza.Destinazione:
    host = M.portale(w.url_mascherato)
    return riservatezza.Destinazione(nome=f"Bitrix24 {w.nome}", tipo=riservatezza.HTTP,
                                     url=f"https://{host}/" if host else None, interna=not w.esterno)  # fmt: skip


def url_webhook(w: M.Webhook, chiave_cifratura: str) -> str:
    if not w.url_cifrato:
        raise ErroreCifratura("Manca l'indirizzo del webhook")
    return decifra(w.url_cifrato, chiave_cifratura, "L'indirizzo del webhook")


def nuovo_giro(w: M.Webhook, modalita: str, origine: str, *, utente: str | None = None, conferma: bool = False,
               richiesta: dict[str, Any] | None = None) -> M.GiroWebhook:  # fmt: skip
    return M.GiroWebhook(id=nuovo_id(), webhook_id=w.id, ente_id=w.ente_id, utente=utente, modalita=modalita, origine=origine,
                         stato=M.IN_CODA, conferma_uscita=conferma, richiesta=richiesta or {}, created_at=_ora())  # fmt: skip


async def accoda_automatici(sessione, ente_id: str, origine: str, *, contratti_id: list[int] | None = None,
                            email: list[str] | None = None) -> list[str]:  # fmt: skip
    """Invio immediato dopo un cambio (importazione o aggiornamento dei RUP con e-mail cambiate,
    RUP di un contratto cambiato da AURA): un giro APPLICA per ogni webhook Bitrix24 attivo, con
    l'invio automatico acceso e la mappatura completa, limitato ai contratti toccati. Non fa
    commit (lo fa chi chiama, poi pubblica gli ID sulla coda «archivi»)."""
    if not contratti_id and not email:
        return []
    q = select(M.Webhook).where(M.Webhook.ente_id == ente_id, M.Webhook.tipo == M.BITRIX24,
                                M.Webhook.attivo.is_(True), M.Webhook.automatica.is_(True))  # fmt: skip
    ids = []
    for w in (await sessione.scalars(q)).all():
        if not w.url_cifrato or not M.mappatura_completa(w.mappatura):
            continue
        richiesta: dict[str, Any] = {}
        if contratti_id:
            richiesta["contratti"] = sorted({int(x) for x in contratti_id})
        if email:
            richiesta["email"] = sorted({e.lower() for e in email if e})
        g = nuovo_giro(w, M.APPLICA, origine, richiesta=richiesta)
        sessione.add(g)
        ids.append(g.id)
    await sessione.flush()
    return ids


async def prendi_in_carico(sessione, giro_id: str) -> bool:
    r = await sessione.execute(update(M.GiroWebhook).where(M.GiroWebhook.id == giro_id, M.GiroWebhook.stato == M.IN_CODA)
                               .values(stato=M.IN_CORSO, avviato_il=_ora()))  # fmt: skip
    await sessione.commit()
    return bool(r.rowcount)


async def esegui_giro(sessionmaker, sessionmaker_nocobase, giro_id: str, chiave_cifratura: str, *,
                      http: httpx.AsyncClient | None = None, attesa=None, nocobase_ente: str | None = None) -> str | None:  # fmt: skip
    """Esegue un giro IN_CODA (lo prende in carico: due worker non lo eseguono due volte).
    Restituisce lo stato finale (None se non era in coda)."""
    async with sessionmaker() as db:
        if not await prendi_in_carico(db, giro_id):
            return None
        g = await db.get(M.GiroWebhook, giro_id)
        w = await db.get(M.Webhook, g.webhook_id)
        try:
            esito = await _esegui(db, sessionmaker_nocobase, g, w, chiave_cifratura, http, attesa, nocobase_ente)
            g.stato, g.conteggi, g.errori = M.COMPLETATO, esito["conteggi"], esito["errori"]
            g.dettaglio, g.messaggio = esito["righe"], esito["messaggio"]
            if esito["trovati"] and (g.conferma_uscita or not w.esterno):
                # e-mail abbinate in un giro confermato (o verso un portale interno): i giri automatici le riusano
                w.utenti_noti = {**(w.utenti_noti or {}), **esito["trovati"]}
        except (R.UscitaNonConsentita, ErroreBitrix, ErroreCifratura, ValueError) as e:
            g.stato, g.messaggio = M.ERRORE, str(e)[:2000]
            g.errori = [str(e)[:500]]
        except Exception:  # noqa: BLE001 - un errore imprevisto non deve fermare il worker
            log.exception("Giro del webhook %s non riuscito", g.webhook_id)
            g.stato, g.messaggio = M.ERRORE, "Errore imprevisto: vedi il log del worker"
        g.completato_il = _ora()
        await db.commit()
        log.info("Giro %s del webhook %s (%s, %s): %s – %s", g.id, w.id if w else "?", g.modalita, g.origine, g.stato,
                 g.messaggio)  # niente indirizzi né e-mail nel log
        return g.stato


async def _esegui(db, sessionmaker_nocobase, g: M.GiroWebhook, w: M.Webhook | None, chiave: str, http, attesa,
                  nocobase_ente: str | None) -> dict[str, Any]:  # fmt: skip
    if w is None:
        raise ValueError("Webhook eliminato")
    if g.modalita == M.APPLICA and not w.attivo:
        raise ValueError("Il webhook è disattivato: si può solo fare l'anteprima")
    if nocobase_ente:
        from common.models import Ente

        ente = await db.get(Ente, w.ente_id)
        if ente is None or ente.codice != nocobase_ente:
            raise ValueError("I contratti dell'archivio non sono di questo ente")
    url = url_webhook(w, chiave)
    richiesta = g.richiesta or {}
    async with sessionmaker_nocobase() as dbn:
        contratti = await R.leggi_contratti(dbn, contratti_id=richiesta.get("contratti"), email=richiesta.get("email"))
    confermato = bool(g.conferma_uscita)
    contesto = riservatezza.ContestoUscita(ente_id=w.ente_id, utente=g.utente if confermato else None,
                                           lavoro=not confermato, contesto=CONTESTO)  # fmt: skip

    async def controlla(tipo: str, contenuto: Any):
        return await riservatezza.consenti_uscita(destinazione(w), contenuto, ente=w.ente_id, contesto=contesto,
                                                  sessione=db, confermato=confermato,
                                                  nota="e-mail dei RUP per cercare gli utenti" if tipo == "email" else None)  # fmt: skip

    opzioni: dict[str, Any] = {"http": http}
    if attesa is not None:
        opzioni["attesa"] = attesa
    async with ClientBitrix24(url, **opzioni) as client:
        return await R.esegui(client, w.mappatura, contratti, applica=g.modalita == M.APPLICA, controlla=controlla,
                              utenti_noti=w.utenti_noti, usa_noti=not confermato)  # fmt: skip


async def in_attesa(sessione, piu_vecchi_di: timedelta) -> list[str]:
    """Giri ancora IN_CODA da più di [piu_vecchi_di] (messaggio perso): il worker li esegue."""
    limite = _ora() - piu_vecchi_di
    q = select(M.GiroWebhook.id).where(M.GiroWebhook.stato == M.IN_CODA, M.GiroWebhook.created_at < limite)
    return list((await sessione.scalars(q.order_by(M.GiroWebhook.created_at).limit(20))).all())


async def chiudi_interrotti(sessione, piu_vecchi_di: timedelta) -> int:
    """Giri IN_CORSO da troppo tempo (worker fermato a metà): ERRORE, da ripetere a mano."""
    limite = _ora() - piu_vecchi_di
    r = await sessione.execute(update(M.GiroWebhook).where(M.GiroWebhook.stato == M.IN_CORSO,
                                                           M.GiroWebhook.avviato_il < limite)
                               .values(stato=M.ERRORE, completato_il=_ora(),
                                       messaggio="Giro interrotto (worker fermato): ripetilo"))  # fmt: skip
    await sessione.commit()
    return int(r.rowcount or 0)
