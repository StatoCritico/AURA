"""Configurazione del collegamento al gestionale contabile: lettura, modifica, WSDL, prova.

I segreti si scrivono e non si rileggono. Se cambia il sito a cui il segreto si manda (WSDL o servizio) e non lo si
riscrive, il segreto si toglie: chi cambia l'indirizzo non può farsi spedire una password che non conosce. L'indirizzo scritto
dentro il WSDL si usa da solo unicamente se è sullo stesso sito del WSDL; altrimenti va scritto a mano.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select

from common import percorsi
from common.cifratura import cifra, decifra
from common.contabilita.gestionale import adattatore as A
from common.contabilita.gestionale import mappatura as MA
from common.contabilita.gestionale import soap as S
from common.contabilita.gestionale import wsdl as W
from common.contabilita.gestionale.modelli import CARTELLA, SOAP, TIPI, CollegamentoContabile

CARTELLA_PREDEFINITA = "FATTURE"
_CAMPI = ("nome", "tipo", "cartella", "url_wsdl", "endpoint", "autenticazione", "utente", "intestazione", "intervallo_ore", "ora", "automatico", "note", "attivo")  # fmt: skip


class ConfigurazioneNonValida(ValueError):
    pass


async def dell_ente(s, ente_id: str) -> CollegamentoContabile:
    """La configurazione dell'ente; se non c'è, una nuova non ancora aggiunta alla sessione."""
    c = await s.scalar(select(CollegamentoContabile).where(CollegamentoContabile.ente_id == ente_id))
    return c or CollegamentoContabile(ente_id=ente_id, tipo=CARTELLA, cartella=CARTELLA_PREDEFINITA, autenticazione="nessuna", attivo=False,
                                      automatico=False)  # fmt: skip


def mappa(c: CollegamentoContabile) -> MA.Mappatura:
    return MA.leggi(c.mappatura)


def _sito(url: str | None) -> tuple:
    p = urlsplit(url or "")
    return p.scheme, (p.hostname or "").lower(), p.port


def indirizzo(c: CollegamentoContabile, operazione: dict[str, Any] | None = None) -> str | None:
    """Indirizzo a cui si mandano le chiamate, None se va scritto a mano."""
    if c.endpoint:
        return c.endpoint
    op = operazione or next(iter((c.struttura or {}).get("operazioni", [])), None)
    dal_wsdl = (op or {}).get("endpoint")
    return dal_wsdl if dal_wsdl and c.url_wsdl and _sito(dal_wsdl) == _sito(c.url_wsdl) else None


def pronto(c: CollegamentoContabile) -> bool:
    """Riferimenti presenti: per il web service almeno una funzione abbinata e completa; per la cartella basta il nome."""
    if c.tipo == CARTELLA:
        return bool(c.cartella)
    m = mappa(c)
    problemi = MA.problemi(m, c.struttura, c.autenticazione == "sessione") if c.struttura else {}
    return bool(c.struttura and indirizzo(c) and "sessione" not in problemi
                and any(f not in problemi for f in m.funzioni))  # fmt: skip


def mancanze(c: CollegamentoContabile) -> list[str]:
    """Che cosa manca, in parole, nell'ordine in cui si fa."""
    if c.tipo == CARTELLA:
        if not c.cartella:
            return ["Indica la sottocartella dell'archivio in cui arrivano i file"]
        return [] if A.cartella(c.cartella).is_dir() else [f"La cartella «{c.cartella}» non c'è ancora nell'archivio: va creata"]
    m, uscita = mappa(c), []
    if not c.struttura:
        uscita.append("WSDL: riferimenti non ancora disponibili")
    elif not indirizzo(c):
        dichiarato = c.struttura["operazioni"][0]["endpoint"]
        uscita.append(f"Indirizzo del servizio: il WSDL indica {dichiarato or 'nessun indirizzo'}; scrivilo per confermarlo")
    if c.autenticazione != "nessuna" and not c.segreto_cifrato:
        uscita.append("Credenziali del servizio")
    p = MA.problemi(m, c.struttura, c.autenticazione == "sessione") if c.struttura else {}
    if "sessione" in p:
        uscita.append(f"Accesso a sessione: {'; '.join(p['sessione'])}")
    if not m.funzioni:
        uscita.append("Abbinamento delle operazioni: nessuna funzione abbinata")
    return uscita


def vista(c: CollegamentoContabile) -> dict[str, Any]:
    """Configurazione per l'app: del segreto solo «impostato»."""
    ora = lambda d: d.isoformat(timespec="seconds") if d else None  # noqa: E731
    m = mappa(c)
    problemi = MA.problemi(m, c.struttura, c.autenticazione == "sessione") if c.struttura else {k: ["WSDL non ancora letto"] for k in m.funzioni}
    return {
        **{k: getattr(c, k) for k in _CAMPI}, "tipi": TIPI, "accessi": list(S.ACCESSI), "segreto_impostato": bool(c.segreto_cifrato),
        "wsdl_letto_il": ora(c.wsdl_letto_il), "servizio": (c.struttura or {}).get("titolo"), "operazioni": len((c.struttura or {}).get("operazioni", [])),
        "avvisi_wsdl": (c.struttura or {}).get("avvisi", []), "indirizzo_usato": indirizzo(c) if c.tipo == SOAP else None,
        "indirizzo_wsdl": ((c.struttura or {}).get("operazioni") or [{}])[0].get("endpoint"), "mappatura": m.model_dump(),
        "problemi": problemi, "pronto": pronto(c), "mancanze": mancanze(c), "ultimo_controllo": ora(c.ultimo_controllo), "ultimo_esito": c.ultimo_esito,
        "ultimo_messaggio": c.ultimo_messaggio, "ultimo_giro": ora(c.ultimo_giro),
        "funzioni": [{"nome": f.nome, "titolo": f.titolo, "a_cosa_serve": f.a_cosa_serve, "elenco": f.elenco,
                      **{k: [{"nome": d.nome, "etichetta": d.etichetta, "tipo": d.tipo, "necessario": d.necessario} for d in getattr(f, k)]
                         for k in ("parametri", "campi")}} for f in MA.FUNZIONI.values()],
        "formati": {"data": list(MA.FORMATI_DATA), "numero": list(MA.FORMATI_NUMERO), "file": list(MA.FORMATI_FILE)},
        "preset": [{"codice": k, "titolo": v["titolo"], "mappatura": v["mappatura"]} for k, v in MA.PRESET.items()],
    }  # fmt: skip


def cambia(c: CollegamentoContabile, dati: dict[str, Any], *, chiave_cifratura: str, host_interni: str = "") -> list[str]:
    """Applica i campi presenti in `dati`; restituisce quelli cambiati, senza valori. Bloccante (DNS)."""
    for campo, nome in (("url_wsdl", "Indirizzo del WSDL"), ("endpoint", "Indirizzo del servizio")):
        if dati.get(campo) and dati[campo] != getattr(c, campo) and (motivo := S.motivo_rifiuto(dati[campo], host_interni)):
            raise ConfigurazioneNonValida(f"{nome}: {motivo}")
    if dati.get("tipo") not in (None, *TIPI):
        raise ConfigurazioneNonValida("Tipo di collegamento non previsto")
    if dati.get("autenticazione") not in (None, *S.ACCESSI):
        raise ConfigurazioneNonValida(f"Tipo di accesso non previsto (ammessi: {', '.join(S.ACCESSI)})")
    if dati.get("cartella"):
        try:
            A.cartella(dati["cartella"])
            dati["cartella"] = percorsi.normalizza(dati["cartella"])
        except percorsi.PercorsoNonValido as e:
            raise ConfigurazioneNonValida(f"Cartella: {e}") from e
    prima = _sito(c.url_wsdl), _sito(indirizzo(c))
    cambiati = []
    for campo in _CAMPI:
        if campo in dati and dati[campo] != getattr(c, campo):
            setattr(c, campo, dati[campo])
            cambiati.append(campo)
    if "url_wsdl" in cambiati and _sito(c.url_wsdl) != prima[0] and c.struttura:
        c.struttura, c.wsdl_letto_il = None, None  # descriveva un altro servizio
        cambiati.append("wsdl tolto (indirizzo cambiato)")
    if dati.get("segreto") is not None:
        c.segreto_cifrato = cifra(dati["segreto"], chiave_cifratura) if dati["segreto"] else None
        cambiati.append("segreto")
    elif c.segreto_cifrato and ((_sito(c.url_wsdl), _sito(indirizzo(c))) != prima):
        c.segreto_cifrato = None
        cambiati.append("segreto tolto (indirizzo cambiato)")
    if c.attivo and not pronto(c):
        raise ConfigurazioneNonValida("Per attivare il collegamento manca: " + "; ".join(mancanze(c) or ["l'abbinamento delle operazioni"]))
    return cambiati


def imposta_mappatura(c: CollegamentoContabile, dati: Any) -> MA.Mappatura:
    """Salva la mappatura (anche incompleta: i problemi si vedono e la funzione resta ferma)."""
    try:
        m = MA.aggancia(MA.leggi(dati), c.struttura)
    except ValueError as e:
        raise ConfigurazioneNonValida(str(e)) from e
    c.mappatura = m.model_dump(exclude_defaults=True) | {"versione": 1}
    if c.attivo and not pronto(c):
        c.attivo = False
    return m


async def leggi_wsdl(c: CollegamentoContabile, http: httpx.AsyncClient, file: list[tuple[str, bytes]] | None = None, *, chiave_cifratura: str = "",
                     host_interni: str = "") -> dict[str, Any]:  # fmt: skip
    """Legge il WSDL dall'indirizzo o dai file caricati e riaggancia la mappatura. Al sito del WSDL, che è scritto nella
    configurazione, si mandano le credenziali solo se l'accesso è Basic."""
    if file:
        struttura = await W.leggi(file=W.file_caricati(file))
    else:
        if not c.url_wsdl:
            raise S.ErroreSoap("Manca l'indirizzo del WSDL")
        if motivo := await asyncio.to_thread(S.motivo_rifiuto, c.url_wsdl, host_interni):
            raise S.ErroreSoap(f"Indirizzo del WSDL: {motivo}")
        kw: dict[str, Any] = {}
        if c.autenticazione == "basic" and c.segreto_cifrato:
            kw["auth"] = httpx.BasicAuth(c.utente or "", decifra(c.segreto_cifrato, chiave_cifratura, "La password del gestionale"))

        async def scarica(url: str) -> bytes:
            stato, _, dati = await S.scarica(http, "GET", url, W.MAX_BYTE, **kw)
            if stato != 200:
                raise S.ErroreSoap(f"WSDL: {S._http(stato)}")
            return dati

        struttura = await W.leggi(c.url_wsdl, scarica)
    prima = indirizzo(c)
    c.struttura, c.wsdl_letto_il = struttura, datetime.now().replace(microsecond=0)
    if c.segreto_cifrato and prima and _sito(indirizzo(c)) != _sito(prima):  # il WSDL nuovo porta altrove
        c.segreto_cifrato = None
    if c.mappatura:
        imposta_mappatura(c, c.mappatura)
    return struttura


def crea_adattatore(c: CollegamentoContabile, impostazioni, http: httpx.AsyncClient | None) -> A.Adattatore:
    """Adattatore della configurazione. Il client HTTP lo chiude chi lo crea."""
    if c.tipo == CARTELLA:
        return A.AdattatoreCartella(A.cartella(c.cartella or CARTELLA_PREDEFINITA), impostazioni.upload_max_mb * 1024 * 1024)
    m, dove = mappa(c), indirizzo(c)
    if not (c.struttura and dove and http):
        return A.AdattatoreSoap(m, None, None)
    return A.AdattatoreSoap(m, c.struttura, cliente(c, m, dove, impostazioni.chiave_cifratura, http))


@asynccontextmanager
async def apri(s, ente_id: str, impostazioni, http: httpx.AsyncClient | None = None) -> AsyncIterator[A.Adattatore]:
    """La fonte attiva dell'ente, pronta all'uso: `async with apri(db(), ente_id(), impostazioni()) as fonte: await fonte.elenca()`.
    NonConfigurato se il collegamento non è attivo o mancano i riferimenti. [http]: solo nei test."""
    c = await dell_ente(s, ente_id)
    if not c.attivo or not pronto(c):
        raise A.NonConfigurato("Il collegamento non è attivo: si attiva in Contabilità → Gestionale contabile" if pronto(c) else A.MANCANO)
    proprio = http is None and c.tipo == SOAP
    http = S.crea_http_da(impostazioni) if proprio else http
    try:
        yield crea_adattatore(c, impostazioni, http)
    finally:
        if proprio:
            await http.aclose()


def cliente(c: CollegamentoContabile, m: MA.Mappatura, dove: str, chiave_cifratura: str, http: httpx.AsyncClient) -> S.ClienteSoap:
    segreto = decifra(c.segreto_cifrato, chiave_cifratura, "La password del gestionale") if c.segreto_cifrato else ""
    if c.autenticazione != "nessuna" and not segreto:
        raise S.ErroreSoap("Mancano le credenziali del servizio")
    sessione = MA.sessione(m, c.struttura, c.utente or "", segreto) if c.autenticazione == "sessione" else None
    return S.ClienteSoap(http, dove, S.Accesso(c.autenticazione, c.utente or "", segreto, c.intestazione or ""), sessione)


def segna_controllo(c: CollegamentoContabile, esito: str, messaggio: str) -> None:
    c.ultimo_controllo = datetime.now().replace(microsecond=0)
    c.ultimo_esito, c.ultimo_messaggio = esito, messaggio[:2000]


async def prova_generale(c: CollegamentoContabile, impostazioni, http: httpx.AsyncClient | None) -> tuple[str, str]:
    """(esito, messaggio) senza chiamare funzioni: cartella leggibile, sessione ottenuta, funzioni pronte."""
    try:
        ad = crea_adattatore(c, impostazioni, http)
        if isinstance(ad, A.AdattatoreCartella):
            r = await ad.esegui("elenco_fatture")
            return "OK" if not r.avvisi else "PARZIALE", "; ".join([f"Cartella leggibile: {len(r.righe)} file di fatture", *r.avvisi])
        if ad.cliente is None:
            return "ERRORE", "Riferimenti non ancora disponibili: " + "; ".join(mancanze(c))
        parti = []
        if ad.cliente.sessione:
            await ad.cliente.accedi(nuovo=True)
            parti.append("accesso riuscito, sessione ottenuta")
        pronte = [MA.FUNZIONI[f].titolo for f in MA.FUNZIONI if f in ad.capacita()]
        parti.append(f"funzioni pronte da provare: {', '.join(pronte)}" if pronte else "nessuna funzione abbinata")
        testo = "; ".join(parti)
        return ("OK" if ad.cliente.sessione and pronte else "PARZIALE"), testo[:1].upper() + testo[1:]
    except S.ErroreSoap as e:
        return "ERRORE", str(e)
