"""Energia – collegamenti ai gestionali dell'energia (Elyx, Ento): configurazione, prova e sincronizzazione.

`energia_collegamenti`: una riga per fonte, con i segreti cifrati (common/cifratura.py). La tabella NON sta in
TABELLE: la griglia generica non deve leggerla né cambiarla, perché cambiando l'indirizzo il segreto salvato
andrebbe a un altro sito (vedi [cambia]). La usa solo routers/energia_collegamenti.py.

Sincronizzazione (sola lettura dalla fonte): [prepara_piano] confronta siti e punti con `energia_codici_sede` e
`energia_contatori` (area forniture, importata in modo pigro) e propone le differenze; [applica] rilegge il piano e
salva solo le righe scelte e rimaste uguali all'anteprima. Elyx ed Ento conservano il codice della sede di AURA: i siti
che lo portano si abbinano da soli, senza conferma riga per riga. I campi di un contatore già sincronizzato da una fonte che
prevale (common/energia/fonti.py) non si sovrascrivono: la differenza si segnala. Un valore assente nella fonte non cancella quello di
AURA; un punto sparito dalla fonte si segnala e basta.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import Boolean, DateTime, String, Text, UniqueConstraint, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Mapped, mapped_column

from common import mcp_client
from common.cifratura import cifra, decifra
from common.energia import cliente as C
from common.energia import fonti as FO
from common.energia import letture
from common.energia.codici import CodiceSede, Sedi
from common.energia.registro import RegolaViolata, Sezione, Tabella, testo
from common.nocobase.modelli import BaseNocobase, Sede, _i, _id, _Sistema

NOMI = {"elyx": "Elyx", "ento": "Ento"}
AUTENTICAZIONI = ("nessuna", "chiave", "bearer", "utente", "oauth")
TABELLA_CONTATORI = "energia_contatori"

TABELLE: dict[str, Tabella] = letture.TABELLE


class Collegamento(_Sistema, BaseNocobase):
    """Configurazione del collegamento a una fonte."""

    __tablename__ = "energia_collegamenti"
    __table_args__ = (UniqueConstraint("fonte", name="uq_energia_collegamenti_fonte"),)

    id: Mapped[int] = _id()
    fonte: Mapped[str] = mapped_column(String(10), info=_i("Fonte", tipo="scelta", opzioni=list(NOMI)))
    url: Mapped[str | None] = mapped_column(String(500), info=_i("Indirizzo delle API"))
    autenticazione: Mapped[str] = mapped_column(String(12), default="nessuna", info=_i(
        "Accesso", tipo="scelta", opzioni=list(AUTENTICAZIONI)))
    intestazione: Mapped[str | None] = mapped_column(String(60), info=_i("Intestazione della chiave"))
    utente: Mapped[str | None] = mapped_column(String(200), info=_i("Utente o client ID"))
    url_token: Mapped[str | None] = mapped_column(String(500), info=_i("Indirizzo del token OAuth"))
    segreto_cifrato: Mapped[str | None] = mapped_column(Text, info=_i("Segreto", nascosta=True))
    url_mcp: Mapped[str | None] = mapped_column(String(500), info=_i("Indirizzo del server MCP della fonte"))
    segreto_mcp_cifrato: Mapped[str | None] = mapped_column(Text, info=_i("Chiave del server MCP", nascosta=True))
    attivo: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Attivo"))
    ultimo_controllo: Mapped[datetime | None] = mapped_column(DateTime, info=_i("Ultimo controllo"))
    ultimo_esito: Mapped[str | None] = mapped_column(String(20), info=_i("Esito"))  # OK, PARZIALE, ERRORE
    ultimo_messaggio: Mapped[str | None] = mapped_column(Text, info=_i("Messaggio"))
    ultima_sincronizzazione: Mapped[datetime | None] = mapped_column(DateTime, info=_i("Ultima sincronizzazione"))


def vista(c: Collegamento) -> dict[str, Any]:
    """Configurazione per l'app: dei segreti solo «impostato»."""
    ora = lambda d: d.isoformat(timespec="seconds") if d else None  # noqa: E731
    return {
        "fonte": c.fonte, "nome": NOMI[c.fonte], "url": c.url, "autenticazione": c.autenticazione or "nessuna",
        "intestazione": c.intestazione, "utente": c.utente, "url_token": c.url_token,
        "segreto_impostato": bool(c.segreto_cifrato), "ha_mcp": c.fonte == "ento", "url_mcp": c.url_mcp,
        "segreto_mcp_impostato": bool(c.segreto_mcp_cifrato), "attivo": bool(c.attivo), "note": c.note,
        "documentato": C.CLIENTI[c.fonte].DOCUMENTATO, "ultimo_controllo": ora(c.ultimo_controllo),
        "ultimo_esito": c.ultimo_esito, "ultimo_messaggio": c.ultimo_messaggio,
        "ultima_sincronizzazione": ora(c.ultima_sincronizzazione),
    }  # fmt: skip


def _sito(url: str | None) -> tuple:
    p = urlparse(url or "")
    return p.scheme, (p.hostname or "").lower(), p.port


def cambia(c: Collegamento, dati: dict[str, Any], *, chiave_cifratura: str, host_interni: str = "") -> list[str]:
    """Applica la configurazione scritta dall'utente (solo i campi presenti); restituisce i campi cambiati, senza
    valori. Se cambia il sito a cui il segreto si manda e l'utente non lo riscrive, il segreto si toglie: chi
    cambia l'indirizzo non può farsi spedire una chiave che non conosce. Bloccante (DNS)."""
    for campo, nome in (("url", "Indirizzo delle API"), ("url_token", "Indirizzo del token"), ("url_mcp", "Server MCP")):
        if dati.get(campo) and dati[campo] != getattr(c, campo):
            if motivo := C.motivo_rifiuto(dati[campo], host_interni):
                raise RegolaViolata(f"{nome}: {motivo}")
    if dati.get("autenticazione") not in (None, *AUTENTICAZIONI):
        raise RegolaViolata(f"Tipo di accesso non previsto (ammessi: {', '.join(AUTENTICAZIONI)})")
    cambiati = []
    prima = {k: _sito(getattr(c, k)) for k in ("url", "url_token", "url_mcp")}
    for campo in ("url", "autenticazione", "intestazione", "utente", "url_token", "url_mcp", "attivo", "note"):
        if campo in dati and dati[campo] != getattr(c, campo):
            setattr(c, campo, dati[campo])
            cambiati.append(campo)
    spostato = {k: _sito(getattr(c, k)) != v for k, v in prima.items()}
    for campo, colonna, altro_sito in (("segreto", "segreto_cifrato", spostato["url"] or spostato["url_token"]),
                                       ("segreto_mcp", "segreto_mcp_cifrato", spostato["url_mcp"])):  # fmt: skip
        if campo in dati and dati[campo] is not None:
            setattr(c, colonna, cifra(dati[campo], chiave_cifratura) if dati[campo] else None)
            cambiati.append(campo)
        elif altro_sito and getattr(c, colonna):
            setattr(c, colonna, None)
            cambiati.append(f"{campo} tolto (indirizzo cambiato)")
    if c.attivo and not (c.url or c.url_mcp):
        raise RegolaViolata("Per attivare il collegamento serve l'indirizzo")
    return cambiati


# --------------------------------------------------------------------------- prova del collegamento


async def _token_oauth(c: Collegamento, segreto: str, http: httpx.AsyncClient) -> str:
    """Token con le credenziali del client (OAuth 2.0, RFC 6749 §4.4) all'indirizzo scritto dall'utente."""
    r = await http.post(c.url_token, data={"grant_type": "client_credentials"}, auth=(c.utente or "", segreto))
    try:
        token = r.json().get("access_token") if r.status_code == 200 else None
    except (ValueError, AttributeError):
        token = None
    if not token:
        raise C.ErroreCollegamento(f"Il server del token ha rifiutato le credenziali o ha risposto in altro modo (HTTP {r.status_code})")
    return token


async def prova_api(c: Collegamento, *, chiave_cifratura: str, http: httpx.AsyncClient) -> tuple[str, str]:
    """(esito, messaggio). Senza la documentazione si può dire solo se il sito risponde: le credenziali non si
    mandano a un indirizzo che non si sa se le usa. Fa eccezione OAuth, dove la richiesta del token è standard."""
    if not c.url:
        return "ERRORE", "Manca l'indirizzo delle API"
    try:
        r = await http.send(http.build_request("GET", c.url), stream=True)
        await r.aclose()
        if r.status_code >= 500:
            return "ERRORE", f"Il sito risponde con un errore (HTTP {r.status_code})"
        parti = [f"Il sito risponde (HTTP {r.status_code})"]
        if c.autenticazione == "oauth" and c.url_token:
            if not c.segreto_cifrato:
                return "ERRORE", f"{parti[0]}; manca il segreto del client"
            await _token_oauth(c, decifra(c.segreto_cifrato, chiave_cifratura, "Il segreto del collegamento"), http)
            parti.append("token OAuth ottenuto")
        elif c.autenticazione != "nessuna":
            parti.append("credenziali non verificate")
    except httpx.HTTPError as e:
        return "ERRORE", f"Sito non raggiungibile: {e or type(e).__name__}"
    except C.ErroreCollegamento as e:
        return "ERRORE", str(e)
    if not C.CLIENTI[c.fonte].DOCUMENTATO:
        parti.append(f"le API di {NOMI[c.fonte]} non sono ancora documentate: nessun dato letto")
        return "PARZIALE", "; ".join(parti)
    return "OK", "; ".join(parti)


async def prova_mcp(c: Collegamento, *, chiave_cifratura: str, http: httpx.AsyncClient) -> tuple[str, str]:
    """Stretta di mano MCP standard con il server della fonte ed elenco degli strumenti."""
    if not c.url_mcp:
        return "ERRORE", "Manca l'indirizzo del server MCP"
    try:
        esito = await mcp_client.prova(c.url_mcp, mcp_client.intestazioni("Authorization", c.segreto_mcp_cifrato, chiave_cifratura),
                                       http=http)  # fmt: skip
    except mcp_client.ErroreMcp as e:
        return "ERRORE", f"Server MCP: {str(e)[:500]}"
    nomi = ", ".join(str(s["nome"]) for s in esito.strumenti[:30])
    return "OK", f"Server MCP: {len(esito.strumenti)} strumenti{f' ({nomi})' if nomi else ''}"


def segna_controllo(c: Collegamento, esito: str, messaggio: str) -> None:
    c.ultimo_controllo = datetime.now().replace(microsecond=0)
    c.ultimo_esito, c.ultimo_messaggio = esito, messaggio[:2000]


# --------------------------------------------------------------------------- sincronizzazione


@dataclass
class Riga:
    """Differenza proposta. `esito`: nuovo | aggiorna | invariato | senza_sede | segnalato | errore. Si applicano solo
    le prime due. `impronta`: contenuto della proposta, per non salvare cose diverse da quelle viste in anteprima."""

    oggetto: str  # sito | punto
    riferimento: str
    descrizione: str
    esito: str
    messaggio: str | None = None
    campi: list[dict[str, str]] = field(default_factory=list)  # etichetta, prima, dopo
    proposte: list[dict[str, Any]] = field(default_factory=list)
    valori: dict[str, Any] = field(default_factory=dict)
    attuale: Any = None
    automatico: bool = False  # sito abbinato dal codice della sede: si salva senza conferma della riga
    tiene_fonte: bool = False  # contatore di una fonte che prevale: si completa soltanto

    @property
    def chiave(self) -> str:
        return f"{self.oggetto}:{self.riferimento}"

    @property
    def impronta(self) -> str:
        corpo = [self.chiave, self.esito, self.campi, {k: str(v) for k, v in self.valori.items()}]
        return hashlib.sha256(json.dumps(corpo, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]

    def come_dict(self) -> dict[str, Any]:
        return {"chiave": self.chiave, "impronta": self.impronta, "oggetto": self.oggetto, "riferimento": self.riferimento,
                "descrizione": self.descrizione, "esito": self.esito, "messaggio": self.messaggio, "campi": self.campi,
                "proposte": self.proposte, "automatico": self.automatico, "applicabile": self.esito in ("nuovo", "aggiorna")}  # fmt: skip


def modello_contatori():
    """Modello di `energia_contatori` (area forniture), None se non c'è in questa versione."""
    from common.patrimonio.modelli import MODELLI

    return MODELLI.get(TABELLA_CONTATORI)


def _doppi(riferimenti: list[str]) -> set[str]:
    visti: set[str] = set()
    return {r for r in riferimenti if r in visti or visti.add(r)}


async def prepara_piano(s, fonte: str, siti: list[C.Sito], punti: list[C.Punto], scelti: dict[str, int] | None = None) -> list[Riga]:
    """Confronto della fonte con AURA, senza scrivere. `scelti`: sedi indicate dall'utente per i siti {riferimento: id}."""
    sedi_valide = {x.id: x for x in (await s.scalars(select(Sede).where(Sede.valido_al.is_(None)))).all()}
    abbinati = {r.riferimento: r for r in (await s.scalars(select(CodiceSede).where(CodiceSede.fonte == fonte))).all()}
    sedi = Sedi(list(sedi_valide.values()), {})
    scelti = {k: v for k, v in (scelti or {}).items() if v in sedi_valide}
    righe: list[Riga] = []
    sede_del_sito: dict[str, int] = {}
    doppi = _doppi([x.riferimento for x in siti])
    nome = lambda i: f"{sedi_valide[i].codice} – {sedi_valide[i].denominazione}" if i in sedi_valide else "sede non più valida"  # noqa: E731
    for x in siti:
        r = Riga("sito", x.riferimento, x.descrizione(), "senza_sede")
        righe.append(r)
        if x.riferimento in doppi:
            r.esito, r.messaggio = "errore", "Riferimento ripetuto nella fonte"
            continue
        a = abbinati.get(x.riferimento)
        attuale = a.sede_id if a is not None and a.valido_al is None and a.sede_id in sedi_valide else None
        dal_codice = sedi.id_da_codice(x.codice_ente, x.nome)
        sede_id = scelti.get(x.riferimento) or attuale or dal_codice
        if sede_id is None:
            r.proposte = sedi.proposte(x.codice_ente) or sedi.proposte(" ".join(v for v in (x.nome, x.indirizzo, x.comune) if v))
            r.messaggio = "Sede da scegliere"
            continue
        sede_del_sito[x.riferimento] = sede_id
        if attuale == sede_id:
            r.esito, r.messaggio = "invariato", nome(sede_id)
            if x.codice_ente and dal_codice not in (None, sede_id):
                r.esito, r.messaggio = "segnalato", (f"La fonte riporta il codice di {nome(dal_codice)}, ma il sito è abbinato a "
                                                     f"{nome(sede_id)}: se è sbagliato correggilo in «Codici delle sedi»")  # fmt: skip
        else:
            r.automatico = sede_id == dal_codice and (a is None or a.valido_al is None)  # un abbinamento tolto a mano si riconferma
            r.esito, r.attuale, r.valori = "nuovo" if attuale is None else "aggiorna", a, {"sede_id": sede_id}
            r.campi = [{"etichetta": "Sede", "prima": nome(attuale) if attuale else "–", "dopo": nome(sede_id)}]
    return righe + await _punti(s, fonte, punti, sede_del_sito, nome)


async def _punti(s, fonte: str, punti: list[C.Punto], sede_del_sito: dict[str, int], nome) -> list[Riga]:
    from common.patrimonio import tabelle as T

    M = modello_contatori()
    if M is None:
        return [Riga("punto", p.riferimento, f"{p.vettore} {p.codice}", "errore", "Archivio dei contatori non ancora disponibile") for p in punti]
    id_fonte = f"id_{fonte}"
    colonne = {c["campo"]: c["etichetta"] for c in T.descrivi(TABELLA_CONTATORI) if not c["sola_lettura"]}
    riservate = {"id", "sede_id", "vettore", "codice", "note", "id_elyx", "id_ento", "fonte_sincronizzazione", "ultimo_aggiornamento"}
    esistenti = list((await s.scalars(select(M))).all())
    per_id = {getattr(c, id_fonte): c for c in esistenti if getattr(c, id_fonte)}
    fonti = await FO.ordine(s, FO.CONSUMI)
    per_codice = {(c.vettore, str(c.codice or "").upper()): c for c in esistenti}
    doppi = _doppi([p.riferimento for p in punti])
    righe, visti = [], set()
    for p in punti:
        r = Riga("punto", p.riferimento, f"{p.vettore} {p.codice}", "errore")
        righe.append(r)
        if p.riferimento in doppi:
            r.messaggio = "Riferimento ripetuto nella fonte"
            continue
        try:
            vettore = T.converti(TABELLA_CONTATORI, "vettore", p.vettore)
            codice = T.converti(TABELLA_CONTATORI, "codice", p.codice)
            valori = {k: T.converti(TABELLA_CONTATORI, k, v) for k, v in p.dati.items() if k in colonne and k not in riservate}
        except T.ValoreNonValido as e:
            r.messaggio = str(e)
            continue
        if not vettore or not codice:
            r.messaggio = "Vettore o codice del punto mancante"
            continue
        valori = {k: v for k, v in valori.items() if v is not None}  # la fonte non cancella i dati di AURA
        if p.sito in sede_del_sito:
            valori["sede_id"] = sede_del_sito[p.sito]
        a, omonimo = per_id.get(p.riferimento), per_codice.get((vettore, codice.upper()))
        if a is not None and omonimo is not None and a is not omonimo:
            visti |= {a.id, omonimo.id}
            r.messaggio = "Il riferimento e il codice corrispondono a due contatori diversi di AURA: da controllare a mano"
            continue
        a = a or omonimo
        if a is not None:
            if a.id in visti:
                r.messaggio = "Un altro punto della fonte corrisponde allo stesso contatore"
                continue
            visti.add(a.id)
            if a.valido_al is not None:
                r.esito, r.messaggio = "segnalato", "Contatore eliminato in AURA: non si riapre da solo"
                continue
            if getattr(a, id_fonte) not in (None, "", p.riferimento):
                r.messaggio = f"Il contatore è già collegato a un altro punto di {NOMI[fonte]}"
                continue
        if a is None and "sede_id" not in valori:
            r.esito, r.messaggio = "senza_sede", "Prima abbina il sito a una sede"
            continue
        valori |= {"vettore": vettore, "codice": codice, id_fonte: p.riferimento}
        diversi = {k: v for k, v in valori.items() if a is None or T.serializza(getattr(a, k)) != T.serializza(v)}
        tenuti = {}
        if a is not None and a.fonte_sincronizzazione != fonte and FO.posto(fonti, a.fonte_sincronizzazione) < FO.posto(fonti, fonte):
            r.tiene_fonte = True
            tenuti = {k: v for k, v in diversi.items() if k != id_fonte and getattr(a, k) not in (None, "")}
            diversi = {k: v for k, v in diversi.items() if k not in tenuti}
        mostra = lambda k, v: nome(v) if k == "sede_id" and v else testo(v)  # noqa: E731
        if tenuti:
            r.messaggio = f"Prevale {FO.NOMI[a.fonte_sincronizzazione]}, non si cambia: " + "; ".join(
                f"{colonne.get(k, k)} {mostra(k, getattr(a, k))} ({NOMI[fonte]}: {mostra(k, v)})" for k, v in tenuti.items())  # fmt: skip
        if not diversi:
            r.esito = "segnalato" if tenuti else "invariato"
            continue
        r.esito, r.attuale, r.valori = "nuovo" if a is None else "aggiorna", a, diversi
        r.campi = [{"etichetta": colonne.get(k, k), "prima": mostra(k, getattr(a, k)) if a is not None else "–", "dopo": mostra(k, v)}
                   for k, v in diversi.items()]  # fmt: skip
    if punti:  # un elenco vuoto è più probabilmente un guasto della fonte che la chiusura di tutti i contatori
        righe += [Riga("punto", str(rif), f"{c.vettore} {c.codice}", "segnalato", f"Non è più in {NOMI[fonte]}: in AURA resta com'è")
                  for rif, c in per_id.items() if c.id not in visti and c.valido_al is None and rif not in doppi]  # fmt: skip
    return righe


async def applica(s, fonte: str, righe: list[Riga], confermate: dict[str, str], utente: str) -> dict[str, Any]:
    """Salva le righe confermate {chiave: impronta dell'anteprima} e i siti abbinati dal codice della sede, che non hanno
    bisogno di conferma. Una riga cambiata nel frattempo non si salva; un errore ferma solo la sua riga. Il commit lo fa il chiamante."""
    from common.energia import registro
    from common.nocobase import scrittura

    per_chiave = {r.chiave: r for r in righe if r.esito in ("nuovo", "aggiorna")}
    esito: dict[str, Any] = {"salvate": 0, "non_salvate": []}
    confermate = {**{r.chiave: r.impronta for r in per_chiave.values() if r.automatico}, **confermate}
    adesso = datetime.now().replace(microsecond=0)
    # prima i siti, poi i punti che ne dipendono
    for chiave, impronta in sorted(confermate.items(), key=lambda x: not x[0].startswith("sito:")):
        r = per_chiave.get(chiave)
        if r is None or r.impronta != impronta:
            esito["non_salvate"].append({"chiave": chiave, "messaggio": "Cambiata dopo l'anteprima: ripeti il confronto"})
            continue
        try:
            async with s.begin_nested():
                if r.oggetto == "sito":
                    if r.attuale is None:
                        await scrittura.inserisci(s, CodiceSede, utente, {"fonte": fonte, "riferimento": r.riferimento, **r.valori})
                    else:
                        r.attuale.sede_id, r.attuale.valido_al = r.valori["sede_id"], None
                        scrittura.segna_modifica(r.attuale, utente)
                        await s.flush()
                else:
                    M = modello_contatori()
                    valori = {**r.valori, "fonte_sincronizzazione": r.attuale.fonte_sincronizzazione if r.tiene_fonte else fonte,
                              "ultimo_aggiornamento": _adesso_per(M, adesso)}
                    valori = await registro.prepara(s, TABELLA_CONTATORI, valori, r.attuale)
                    if r.attuale is None:
                        oggetto = await s.get(M, await scrittura.inserisci(s, M, utente, valori))
                    else:
                        oggetto = r.attuale
                        for k, v in valori.items():
                            setattr(oggetto, k, v)
                        scrittura.segna_modifica(oggetto, utente)
                    await s.flush()
                    await registro.dopo(s, TABELLA_CONTATORI, oggetto)
            esito["salvate"] += 1
        except RegolaViolata as e:
            esito["non_salvate"].append({"chiave": chiave, "messaggio": str(e)})
        except DBAPIError as e:
            esito["non_salvate"].append({"chiave": chiave, "messaggio": f"Il database ha rifiutato la riga: {type(e.orig).__name__}"})
    return esito


def _adesso_per(modello, adesso: datetime) -> datetime | date:
    """ultimo_aggiornamento è una data o una data e ora secondo il modello dei contatori."""
    return adesso if isinstance(modello.__table__.columns["ultimo_aggiornamento"].type, DateTime) else adesso.date()


# --------------------------------------------------------------------------- scheda della sede


async def scheda_sede(s, sede) -> list[Sezione]:
    righe = (await s.scalars(select(CodiceSede).where(CodiceSede.sede_id == sede.id, CodiceSede.valido_al.is_(None),
                                                      CodiceSede.fonte.in_(list(NOMI))).order_by(CodiceSede.fonte))).all()  # fmt: skip
    if not righe:
        return []
    return [Sezione("Collegamenti", "collegamenti", colonne=["Fonte", "Riferimento"], righe=[[NOMI[r.fonte], r.riferimento] for r in righe])]
