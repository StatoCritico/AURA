"""Anagrafica dei RUP: lettura unita di `rup` (tabella dell'archivio) e `rup_anagrafica` (AURA),
anteprima e conferma dell'importazione da Word, segnaposto per gli atti
(progettazione/aura_rup.md).

- La tabella `rup` non si altera: si scrivono solo righe (nome, e-mail, titolo, nome per i
  documenti, attivo) e solo dopo la conferma; l'importazione non disattiva né cancella nessun RUP.
  Solo l'amministratore elimina un RUP (doppioni, 18/12/2026: `elimina`), dopo averne riversato
  i contratti su un altro.
- In `rup_anagrafica` codice fiscale e data di nascita sono cifrati con CHIAVE_CIFRATURA; si
  decifrano solo per chi ha «Usa» sulla scheda RUP e per gli atti.
- Nessun dato di questo flusso va al modello linguistico; nei log e nell'audit solo conteggi.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from common.cifratura import cifra, decifra
from common.contratti import assistenti
from common.contratti import rup_import as ri
from common.contratti.modelli import RupAnagrafica, RupImpostazioni
from common.dati_ente import scrittura
from common.dati_ente.db import colonne_presenti
from common.dati_ente.modelli import Contratto, Intervento, Rup

# campi confrontati fra il documento e i dati presenti: (chiave, etichetta)
CAMPI = (
    ("titolo", "Titolo"),
    ("nome_rup", "Nome e cognome (tabella RUP)"),
    ("nome", "Nome"),
    ("cognome", "Cognome"),
    ("email", "E-mail"),
    ("forma", "Forma del testo"),
    ("luogo_nascita", "Luogo di nascita"),
    ("data_nascita", "Data di nascita"),
    ("codice_fiscale", "Codice fiscale"),
    ("unita_operativa", "Unità operativa"),
)
ETICHETTE = dict(CAMPI)
# si propongono deselezionati: cambiare l'e-mail di un RUP lo scollega dai contratti
NON_PROPOSTI = frozenset({"email"})

NUOVO, AGGIORNA, INVARIATO, DA_SISTEMARE, NON_RICONOSCIUTO, NON_PRESENTE = (
    "nuovo", "aggiorna", "invariato", "da_sistemare", "non_riconosciuto", "non_presente")  # fmt: skip
# Importazione: aggiunge i nuovi e propone le modifiche dei presenti; Aggiornamento: solo i RUP
# presenti, riconosciuti da nome e cognome (che non cambiano), tutti gli altri campi sovrascritti
IMPORTAZIONE, AGGIORNAMENTO = "importazione", "aggiornamento"
MODALITA = (IMPORTAZIONE, AGGIORNAMENTO)

# segnaposto per i modelli di atto: chiave -> descrizione (documentati in aura_rup.md)
SEGNAPOSTO = {
    "rup_dichiarazione": "«Il sottoscritto Ing. Mario Rossi, nato a … il … codice fiscale …,» (al femminile se la RUP lo è)",
    "rup_servizio": "«in servizio presso l’U.O. … individuato quale»",
    "rup_titolo": "titolo (Ing., Arch., Dott.ssa…)",
    "rup_nome": "nome e cognome",
    "rup_nome_completo": "titolo, nome e cognome",
    "rup_nome_proprio": "solo il nome",
    "rup_cognome": "solo il cognome",
    "rup_email": "e-mail",
    "rup_luogo_nascita": "luogo di nascita",
    "rup_data_nascita": "data di nascita, scritta come nel documento importato",
    "rup_codice_fiscale": "codice fiscale",
    "rup_unita_operativa": "unità operativa (senza «l’»)",
    "rup_sottoscritto": "«Il sottoscritto» / «La sottoscritta»",
    "rup_nato": "«nato» / «nata»",
    "rup_individuato": "«individuato» / «individuata»",
}


# --- cifratura ---------------------------------------------------------------------------------


def impronta_cf(cf: str, chiave: str) -> str:
    """HMAC-SHA256 del codice fiscale: riconosce lo stesso codice senza decifrare."""
    return hmac.new(chiave.encode(), ri.pulisci_cf(cf).encode(), hashlib.sha256).hexdigest()


def _cifra(valore: str | None, chiave: str) -> str | None:
    return cifra(valore, chiave) if valore else None


def _decifra(valore: str | None, chiave: str, cosa: str) -> str | None:
    return decifra(valore, chiave, cosa) if valore else None


# --- lettura -----------------------------------------------------------------------------------


def chiave_nome(testo: str | None) -> str:
    """Nome confrontabile: senza accenti, apostrofi, maiuscole e spazi doppi."""
    return " ".join(ri.parte_email(p) for p in (testo or "").split() if ri.parte_email(p))


@dataclass
class Scheda:
    """Un RUP: riga di `rup` più la sua anagrafica (vuota se non ancora importata)."""

    rup: Rup
    anagrafica: RupAnagrafica | None
    colonne_rup: set[str]

    def titolo(self) -> str | None:
        if "titolo" in self.colonne_rup and self.rup.titolo:
            return self.rup.titolo
        return self.anagrafica.titolo if self.anagrafica else None

    def nome_firma(self) -> str | None:
        return self.rup.nome_firma if "nome_firma" in self.colonne_rup else None

    def dati(self, chiave: str | None, riservati: bool) -> dict[str, Any]:
        """Vista per l'API: con [riservati] codice fiscale e data di nascita in chiaro (serve
        la [chiave]), altrimenti solo se sono presenti."""
        a = self.anagrafica
        d: dict[str, Any] = {
            "id": self.rup.id, "rup_id": self.rup.id, "nome_rup": self.rup.nome, "email": self.rup.email,
            "attivo": self.rup.attivo, "titolo": self.titolo(), "nome_firma": self.nome_firma(),
            "nome": a.nome if a else None, "cognome": a.cognome if a else None, "forma": a.forma if a else None,
            "luogo_nascita": a.luogo_nascita if a else None, "unita_operativa": a.unita_operativa if a else None,
            "unita": (a.unita_json or []) if a else [], "qualifica": a.qualifica if a else None,
            "articolo_uo": a.articolo_uo if a else None, "testo_seguente": a.testo_seguente if a else None,
            "data_nascita_formato": a.data_nascita_formato if a else None,
            "fonte_import": a.fonte_import if a else None,
            "importato_il": a.importato_il.isoformat(timespec="minutes") if a and a.importato_il else None,
            "codice_fiscale_presente": bool(a and a.codice_fiscale_cifrato),
            "data_nascita_presente": bool(a and a.data_nascita_cifrata),
            "codice_fiscale": None, "data_nascita": None, "riservati_visibili": riservati,
        }  # fmt: skip
        if riservati and a and chiave:
            d["codice_fiscale"] = _decifra(a.codice_fiscale_cifrato, chiave, "Il codice fiscale")
            d["data_nascita"] = _decifra(a.data_nascita_cifrata, chiave, "La data di nascita")
        return d


async def colonne_rup(dbn: AsyncSession) -> set[str]:
    return set(await colonne_presenti(dbn, Rup))


async def schede(db: AsyncSession, dbn: AsyncSession, ente_id: str, *, rup_id: int | None = None,
                 email: str | None = None) -> list[Scheda]:  # fmt: skip
    """I RUP della tabella `rup` (anche non attivi) con l'anagrafica dell'ente."""
    colonne = await colonne_rup(dbn)
    q = select(Rup).options(load_only(*[getattr(Rup, c) for c in colonne], raiseload=True)).order_by(Rup.nome)
    if rup_id is not None:
        q = q.where(Rup.id == rup_id)
    if email is not None:
        q = q.where(func.lower(Rup.email) == email.strip().lower())
    righe = list((await dbn.scalars(q)).all())
    qa = select(RupAnagrafica).where(RupAnagrafica.ente_id == ente_id)
    if righe and (rup_id is not None or email is not None):
        qa = qa.where(RupAnagrafica.rup_id.in_([r.id for r in righe]))
    anagrafiche = {a.rup_id: a for a in (await db.scalars(qa)).all()}
    return [Scheda(r, anagrafiche.get(r.id), colonne) for r in righe]


# --- impostazioni ------------------------------------------------------------------------------


async def regole(db: AsyncSession, ente_id: str) -> ri.RegoleEmail:
    riga = await db.get(RupImpostazioni, ente_id)
    return ri.RegoleEmail.da_dict(riga.impostazioni_json if riga else None)


async def salva_regole(db: AsyncSession, ente_id: str, r: ri.RegoleEmail) -> None:
    riga = await db.get(RupImpostazioni, ente_id)
    valori = {"modello": r.modello, "nomi": r.nomi, "cognomi": r.cognomi, "separatore": r.separatore,
              "parole_multiple": r.parole_multiple}  # fmt: skip
    if riga is None:
        db.add(RupImpostazioni(ente_id=ente_id, impostazioni_json=valori))
    else:
        riga.impostazioni_json = valori


# --- anteprima ---------------------------------------------------------------------------------


def _valori_attuali(s: Scheda, chiave: str) -> dict[str, Any]:
    d = s.dati(chiave, riservati=True)
    return {"titolo": d["titolo"], "nome_rup": d["nome_rup"], "nome": d["nome"], "cognome": d["cognome"],
            "email": d["email"], "forma": d["forma"], "luogo_nascita": d["luogo_nascita"],
            "data_nascita": d["data_nascita"], "codice_fiscale": d["codice_fiscale"],
            "unita_operativa": d["unita_operativa"]}  # fmt: skip


def _uguali(campo: str, a: Any, b: Any) -> bool:
    if a in (None, "") and b in (None, ""):
        return True
    if campo == "email":
        return (a or "").strip().lower() == (b or "").strip().lower()
    if campo == "codice_fiscale":
        return ri.pulisci_cf(a) == ri.pulisci_cf(b)
    return " ".join(str(a or "").split()) == " ".join(str(b or "").split())


def differenze(attuali: dict[str, Any], nuovi: dict[str, Any]) -> list[dict[str, Any]]:
    """Campo per campo, solo dove il documento ha un valore diverso da quello presente."""
    out = []
    for campo, etichetta in CAMPI:
        nuovo = nuovi.get(campo)
        if nuovo in (None, ""):
            continue  # un dato assente dal documento non cancella quello presente
        if not _uguali(campo, attuali.get(campo), nuovo):
            out.append({"campo": campo, "etichetta": etichetta, "attuale": attuali.get(campo), "nuovo": nuovo,
                        "proposta": campo not in NON_PROPOSTI})  # fmt: skip
    return out


def _trova(c: ri.Candidato, esistenti: list[Scheda], chiave: str | None) -> tuple[Scheda | None, str | None, list[str]]:
    """RUP già presente: stesso codice fiscale, altrimenti stesso nome (in un solo RUP)."""
    avvisi: list[str] = []
    if c.codice_fiscale and chiave and not ri.problema_cf(c.codice_fiscale):
        impronta = impronta_cf(c.codice_fiscale, chiave)
        for s in esistenti:
            if s.anagrafica and s.anagrafica.codice_fiscale_impronta == impronta:
                return s, "codice_fiscale", avvisi
    if c.nome and c.cognome:
        cercati = {chiave_nome(f"{c.nome} {c.cognome}"), chiave_nome(f"{c.cognome} {c.nome}")}
        stessi = [s for s in esistenti if chiave_nome(s.rup.nome) in cercati
                  or (s.anagrafica and chiave_nome(f"{s.anagrafica.nome} {s.anagrafica.cognome}") in cercati)]  # fmt: skip
        if len(stessi) == 1:
            return stessi[0], "nome", avvisi
        if len(stessi) > 1:
            avvisi.append(f"{len(stessi)} RUP con lo stesso nome nella tabella (id {', '.join(str(s.rup.id) for s in stessi)}): "
                          "non ne scelgo uno")
    return None, None, avvisi


def _per_email(email: str | None, esistenti: list[Scheda]) -> Scheda | None:
    if not email:
        return None
    return next((s for s in esistenti if (s.rup.email or "").strip().lower() == email.strip().lower()), None)


def _per_nome(c: ri.Candidato, esistenti: list[Scheda]) -> list[Scheda]:
    """Aggiornamento: RUP con lo stesso nome e cognome, nell'ordine risolto dal lettore (senza
    maiuscole, accenti e spazi doppi)."""
    cercato = chiave_nome(f"{c.nome} {c.cognome}")
    return [s for s in esistenti if chiave_nome(s.rup.nome) == cercato
            or (s.anagrafica and chiave_nome(f"{s.anagrafica.nome} {s.anagrafica.cognome}") == cercato)]  # fmt: skip


def proponi_email(c: ri.Candidato, r: ri.RegoleEmail, ad: list[str] | None, ad_consultato: bool,
                  esistente: Scheda | None) -> dict[str, Any]:  # fmt: skip
    """E-mail proposta e da dove viene: la colonna e-mail del file, altrimenti il modello; Active
    Directory la conferma o la corregge; un RUP già presente tiene la sua (un'e-mail diversa
    diventa una modifica proposta, `alternativa`)."""
    modello = ri.email_da_modello(c.nome, c.cognome, r)
    ad = ad or []
    e: dict[str, Any] = {"modello": modello, "file": c.email, "ad": ad, "ad_consultato": ad_consultato and ad is not None,
                         "proposta": None, "provenienza": None, "stato": "mancante", "avvisi": []}  # fmt: skip
    if esistente is not None and esistente.rup.email:
        attuale = esistente.rup.email.lower()
        e.update(proposta=esistente.rup.email, provenienza="esistente", stato="esistente")
        if c.email and c.email != attuale:
            e["alternativa"] = c.email
            e["avvisi"].append(f"nel file l'e-mail è {c.email}: è proposta come modifica")
        elif len(ad) == 1 and ad[0] != attuale:
            e["alternativa"] = ad[0]
            e["avvisi"].append(f"in Active Directory l'e-mail è {ad[0]}: è proposta come modifica")
        elif ad and attuale in ad:
            e["stato"] = "confermata_ad"
        return e
    if c.email:
        e.update(proposta=c.email, provenienza="file", stato="dal_file")
        if ad and c.email in ad:
            e["stato"] = "confermata_ad"
        elif len(ad) == 1:
            e["avvisi"].append(f"nel file l'e-mail è {c.email}, Active Directory dice {ad[0]}: verificare")
        return e
    if len(ad) == 1:
        stato = "confermata_ad" if modello == ad[0] else ("corretta_ad" if modello else "da_ad")
        e.update(proposta=ad[0], provenienza="ad", stato=stato)
        if stato == "corretta_ad":
            e["avvisi"].append(f"il modello dava {modello}, Active Directory dice {ad[0]}")
        return e
    if len(ad) > 1:
        if modello and modello in ad:
            e.update(proposta=modello, provenienza="ad", stato="confermata_ad")
        else:
            e.update(proposta=modello, provenienza="modello" if modello else None, stato="ad_ambigua")
            e["avvisi"].append(f"Active Directory ha più persone con questo nome ({', '.join(ad)}): scegliere l'e-mail")
        return e
    if modello:
        e.update(proposta=modello, provenienza="modello", stato="non_trovata_ad" if e["ad_consultato"] else "solo_modello")
        if e["ad_consultato"]:
            e["avvisi"].append("persona non trovata in Active Directory: e-mail solo dal modello, da verificare")
        return e
    if not r.modello:
        e["avvisi"].append("nessun modello dell'e-mail: scriverla a mano o impostare il modello")
    return e


def _con_contratti(diff: list[dict[str, Any]], contratti_per_email: dict[str, int]) -> None:
    for d in diff:
        if d["campo"] == "email":
            d["contratti"] = contratti_per_email.get((d["attuale"] or "").lower(), 0)


def anteprima(candidati: list[ri.Candidato], esistenti: list[Scheda], r: ri.RegoleEmail, chiave: str | None,
              ad: list[list[str] | None] | None = None, ad_consultato: bool = False, *,
              modalita: str = IMPORTAZIONE, contratti_per_email: dict[str, int] | None = None) -> list[dict[str, Any]]:  # fmt: skip
    """Le righe dell'anteprima con l'azione proposta. Non scrive nulla.

    Importazione: nuovo, aggiorna (differenze proposte campo per campo; il cambio di e-mail va
    accettato), invariato, da sistemare, non riconosciuto.
    Aggiornamento: la chiave è nome+cognome dei RUP presenti, che non cambiano; tutti gli altri
    campi presenti nel file sovrascrivono (e-mail compresa); le righe senza corrispondenza sono
    «non presenti in AURA» e non si aggiungono; due RUP con lo stesso nome: da sistemare."""
    contratti_per_email = contratti_per_email or {}
    righe = []
    for i, c in enumerate(candidati):
        riga = c.out()
        riga["avvisi"] = [{"livello": a.livello, "testo": a.testo} for a in c.avvisi]
        if c.stato == ri.NON_RICONOSCIUTO:
            righe.append({**riga, "azione": NON_RICONOSCIUTO, "dati": None, "email": None, "rup_id": None,
                          "rup_esistente": None, "corrispondenza": None, "differenze": [], "testi": None,
                          "selezionata": False})  # fmt: skip
            continue
        dati = {
            "titolo": c.titolo, "nome": c.nome, "cognome": c.cognome, "forma": c.forma,
            "luogo_nascita": c.luogo_nascita, "data_nascita": riga["data_nascita"],
            "data_nascita_formato": c.data_nascita_formato, "codice_fiscale": c.codice_fiscale,
            "unita_operativa": c.unita_operativa, "articolo_uo": c.articolo_uo, "testo_seguente": c.testo_seguente,
            "email": None,
        }  # fmt: skip
        errori = [a for a in riga["avvisi"] if a["livello"] == ri.ERRORE]
        diff: list[dict[str, Any]] = []
        if modalita == AGGIORNAMENTO:
            stessi = _per_nome(c, esistenti) if c.nome and c.cognome else []
            esistente = stessi[0] if len(stessi) == 1 else None
            come = "nome" if esistente else None
            if esistente is None:
                if len(stessi) > 1:
                    riga["avvisi"].append({"livello": ri.ERRORE, "testo": f"{len(stessi)} RUP con lo stesso nome "
                                           f"(id {', '.join(str(s.rup.id) for s in stessi)}): non ne scelgo uno"})  # fmt: skip
                    azione = DA_SISTEMARE
                else:
                    azione = NON_PRESENTE
                email = {"proposta": c.email, "provenienza": "file" if c.email else None,
                         "stato": "dal_file" if c.email else "mancante"}  # fmt: skip
                dati["email"] = c.email
            else:
                email = {"proposta": esistente.rup.email, "provenienza": "esistente", "stato": "esistente"}
                dati["email"] = esistente.rup.email
                if chiave:
                    attuali = _valori_attuali(esistente, chiave)
                    nuovi = {**dati, "email": c.email}
                    # nome e cognome non cambiano: si completano solo i campi separati ancora vuoti,
                    # scritti come nella tabella RUP
                    parole = (esistente.rup.nome or "").split()
                    n = len((c.nome or "").split())
                    if chiave_nome(" ".join(parole)) == chiave_nome(f"{c.nome} {c.cognome}") and 0 < n < len(parole):
                        nuovi["nome"], nuovi["cognome"] = " ".join(parole[:n]), " ".join(parole[n:])
                    for k in ("nome", "cognome"):
                        if attuali.get(k):
                            nuovi[k] = None
                    dati["nome"], dati["cognome"] = nuovi["nome"] or attuali.get("nome"), nuovi["cognome"] or attuali.get("cognome")
                    diff = differenze(attuali, nuovi)
                    for d in diff:
                        d["proposta"] = True
                    _con_contratti(diff, contratti_per_email)
                azione = DA_SISTEMARE if errori else (AGGIORNA if diff else INVARIATO)
            riga.update(
                azione=azione, dati=dati, email=email, rup_id=esistente.rup.id if esistente else None,
                rup_esistente={"id": esistente.rup.id, "nome": esistente.rup.nome, "email": esistente.rup.email}
                if esistente else None,
                corrispondenza=come, differenze=diff, testi=ri.testi_atto({**dati, "data_nascita": c.data_nascita}),
                selezionata=azione == AGGIORNA,
            )  # fmt: skip
            righe.append(riga)
            continue

        esistente, come, avvisi_trova = _trova(c, esistenti, chiave)
        risultato_ad = ad[i] if ad is not None and i < len(ad) else None
        email = proponi_email(c, r, risultato_ad, ad_consultato, esistente)
        if esistente is None:
            esistente = _per_email(email["proposta"], esistenti)
            if esistente is not None:
                come = "email"
                email = proponi_email(c, r, risultato_ad, ad_consultato, esistente)
        for a in avvisi_trova:
            riga["avvisi"].append({"livello": ri.ATTENZIONE, "testo": a})
        for a in email.pop("avvisi"):
            riga["avvisi"].append({"livello": ri.ATTENZIONE, "testo": a})
        dati["email"] = email["proposta"]
        if esistente is not None and chiave:
            nuovi = {**dati, "nome_rup": c.nome_completo or None}
            if email["provenienza"] == "esistente":
                nuovi["email"] = email.get("alternativa")
            diff = differenze(_valori_attuali(esistente, chiave), nuovi)
            _con_contratti(diff, contratti_per_email)
        if errori or not ri.email_valida(dati["email"]) or not c.nome or not c.cognome:
            azione = DA_SISTEMARE
            if not ri.email_valida(dati["email"]):
                riga["avvisi"].append({"livello": ri.ERRORE, "testo": "e-mail mancante o non valida"})
        elif esistente is None:
            azione = NUOVO
        else:
            azione = AGGIORNA if diff else INVARIATO
        riga.update(
            azione=azione, dati=dati, email=email, rup_id=esistente.rup.id if esistente else None,
            rup_esistente={"id": esistente.rup.id, "nome": esistente.rup.nome, "email": esistente.rup.email}
            if esistente else None,
            corrispondenza=come, differenze=diff, testi=ri.testi_atto({**dati, "data_nascita": c.data_nascita}),
            selezionata=azione in (NUOVO, AGGIORNA),
        )  # fmt: skip
        righe.append(riga)
    return righe


def _contratto_corrente():
    """Riga di contratto valida (valido_al vuoto o futuro): come negli elenchi dei contratti
    (scrittura.seleziona), dove le righe chiuse si vedono solo con «storico»."""
    return Contratto.valido_al.is_(None) | (Contratto.valido_al > date.today())


async def contratti_per_email(dbn: AsyncSession, *, solo_correnti: bool = False) -> dict[str, int]:
    """Quanti contratti usano ciascuna e-mail di RUP (e-mail in minuscolo), con un'unica query
    raggruppata: tutti i tipi insieme (affidamenti diretti, accordi quadro, contratti applicativi,
    bandi di gara, servizi professionali: ognuno vale 1). Con [solo_correnti] solo le righe valide
    (colonna «Contratti» della tabella RUP), altrimenti anche le chiuse."""
    q = select(func.lower(Contratto.rup_email), func.count(Contratto.id)).where(Contratto.rup_email.is_not(None))
    if solo_correnti:
        q = q.where(_contratto_corrente())
    q = q.group_by(func.lower(Contratto.rup_email))
    return {e: int(n) for e, n in (await dbn.execute(q)).all() if e}


# --- conferma ----------------------------------------------------------------------------------


class ErroreRighe(ValueError):
    """Righe da sistemare prima di scrivere: [(indice, motivo)]."""

    def __init__(self, errori: list[tuple[int, str]]):
        super().__init__("; ".join(f"riga {i}: {m}" for i, m in errori))
        self.errori = errori


_LIMITI = {"titolo": 20, "nome": 100, "cognome": 150, "luogo_nascita": 150, "unita_operativa": 255,
           "email": 255, "testo_seguente": 500}  # fmt: skip


def _pulito(dati: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in ("titolo", "nome", "cognome", "forma", "luogo_nascita", "data_nascita", "data_nascita_formato",
              "codice_fiscale", "unita_operativa", "articolo_uo", "testo_seguente", "email"):  # fmt: skip
        v = dati.get(k)
        if isinstance(v, str):
            v = " ".join(v.split()) if k not in ("articolo_uo",) else v
            v = v or None
        out[k] = v
    if out["email"]:
        out["email"] = out["email"].lower()
    if out["codice_fiscale"]:
        out["codice_fiscale"] = ri.pulisci_cf(out["codice_fiscale"])
    return out


def valida(dati: dict[str, Any], nuovo: bool) -> tuple[dict[str, Any], list[str]]:
    """Controlli prima di scrivere (gli stessi dell'anteprima, sui valori corretti a mano)."""
    d = _pulito(dati)
    motivi = []
    if nuovo and (not d["nome"] or not d["cognome"]):
        motivi.append("mancano nome o cognome")
    if nuovo and not ri.email_valida(d["email"]):
        motivi.append("e-mail mancante o non valida")
    elif d["email"] and not ri.email_valida(d["email"]):
        motivi.append("e-mail non valida")
    if d["codice_fiscale"] and ri.problema_cf(d["codice_fiscale"]):
        motivi.append(ri.problema_cf(d["codice_fiscale"]))  # type: ignore[arg-type]
    if d["forma"] not in (None, ri.MASCHILE, ri.FEMMINILE):
        motivi.append("forma del testo: maschile o femminile")
    if d["data_nascita"]:
        try:
            d["data_nascita"] = date.fromisoformat(str(d["data_nascita"]))
        except ValueError:
            motivi.append("data di nascita non valida")
    if d["data_nascita_formato"] and not ri.formato_valido(d["data_nascita_formato"]):
        d["data_nascita_formato"] = ri.NUMERICO
    if d["articolo_uo"] is not None and len(d["articolo_uo"]) > 10:
        motivi.append("articolo dell'unità operativa troppo lungo")
    for k, n in _LIMITI.items():
        if d.get(k) and len(d[k]) > n:
            motivi.append(f"{ETICHETTE.get(k, k).lower()}: al massimo {n} caratteri")
    return d, motivi


def leggi_data_scritta(testo: str | None) -> tuple[date | None, str | None, list[str]]:
    """Data di nascita scritta a mano nell'anteprima («24/05/1979», «24 maggio 1979»…):
    (data, formato, problemi). Testo vuoto = nessuna data."""
    testo = " ".join((testo or "").split())
    if not testo:
        return None, None, []
    trovata = ri.cerca_data(testo)
    if trovata is None or trovata[0].group(0).strip() != testo.strip(" .,"):
        return None, None, [f"data di nascita non riconosciuta: «{testo}» (scrivila come 24/05/1979 o 24 maggio 1979)"]
    _, giorno, formato, avvisi = trovata
    if giorno is None:
        return None, formato, [f"la data «{testo}» non esiste"]
    if giorno > date.today():  # noqa: DTZ011
        return None, formato, ["la data di nascita è nel futuro"]
    return giorno, formato, [a for a in avvisi if "non esiste" not in a]


def ricontrolla(dati: dict[str, Any], rup_id: int | None, data_scritta: str | None = None) -> dict[str, Any]:
    """Controlli di una riga dell'anteprima corretta a mano (non scrive nulla): gli stessi della
    lettura del documento (dati mancanti, codice fiscale, coerenza fra codice fiscale, nome,
    cognome, data di nascita e forma) e quelli della conferma. `data_scritta`, se c'è, è la data
    di nascita come l'ha scritta l'utente. Restituisce i dati normalizzati (data ISO), gli avvisi
    e i `bloccanti` (i motivi per cui la conferma rifiuterebbe la riga)."""
    nuovo = rup_id in (None, "", 0)
    base = dict(dati or {})
    avvisi: list[dict[str, str]] = []
    bloccanti: list[str] = []
    if data_scritta is not None:
        giorno, formato, problemi = leggi_data_scritta(data_scritta)
        base["data_nascita"] = giorno.isoformat() if giorno else None
        if formato and not ri.formato_valido(base.get("data_nascita_formato")):
            base["data_nascita_formato"] = formato
        for p in problemi:
            (bloccanti if giorno is None else []).append(p)
            avvisi.append({"livello": ri.ERRORE if giorno is None else ri.ATTENZIONE, "testo": p})
    d, motivi = valida(base, nuovo)
    for m in motivi:
        if m not in bloccanti:
            bloccanti.append(m)
            avvisi.append({"livello": ri.ERRORE, "testo": m})
    # completezza dell'anagrafica per gli atti (come nella lettura del documento: da sistemare,
    # ma la conferma la accetta)
    for k, testo in (("luogo_nascita", "manca il luogo di nascita"), ("data_nascita", "manca la data di nascita"),
                     ("codice_fiscale", "manca il codice fiscale"), ("unita_operativa", "manca l'unità operativa"),
                     ("forma", "forma del testo da scegliere (maschile o femminile)")):  # fmt: skip
        gia = k == "data_nascita" and any("data" in a["testo"] for a in avvisi)
        if not d.get(k) and not gia:
            if nuovo:
                avvisi.append({"livello": ri.ERRORE, "testo": testo})
            else:  # un campo vuoto non cancella il dato presente in AURA
                avvisi.append({"livello": ri.INFORMAZIONE, "testo": f"{testo}: resta quello presente in AURA"})
    cf = d.get("codice_fiscale")
    if cf and not ri.problema_cf(cf):
        c = ri.Candidato(indice=0, testo="", nome=d.get("nome"), cognome=d.get("cognome"), forma=d.get("forma"),
                         codice_fiscale=cf,
                         data_nascita=d.get("data_nascita") if isinstance(d.get("data_nascita"), date) else None)  # fmt: skip
        ri._coerenza_cf(c)  # noqa: SLF001
        avvisi.extend({"livello": a.livello, "testo": a.testo} for a in c.avvisi)
        if d.get("nome") and d.get("cognome") and \
                ri.codice_cognome(d["cognome"]) + ri.codice_nome(d["nome"]) != cf[:6]:
            avvisi.append({"livello": ri.ATTENZIONE,
                           "testo": "le lettere di nome e cognome non corrispondono al codice fiscale: verificare"})
    testi = ri.testi_atto(d) if not bloccanti else None
    out = {k: (v.isoformat() if isinstance(v, date) else v) for k, v in d.items()}
    return {"dati": out, "avvisi": avvisi, "bloccanti": bloccanti, "testi": testi,
            "errori": sum(1 for a in avvisi if a["livello"] == ri.ERRORE)}


def _composto(titolo: str | None, nome: str | None) -> str | None:
    return " ".join(x for x in (titolo, nome) if x) or None


def _scrivi_anagrafica(a: RupAnagrafica, d: dict[str, Any], campi: set[str], chiave: str) -> None:
    for k in ("nome", "cognome", "titolo", "forma", "luogo_nascita"):
        if k in campi:
            setattr(a, k, d[k])
    if "data_nascita" in campi:
        a.data_nascita_cifrata = _cifra(d["data_nascita"].isoformat() if d["data_nascita"] else None, chiave)
        a.data_nascita_formato = d["data_nascita_formato"] or (ri.NUMERICO if d["data_nascita"] else None)
    if "codice_fiscale" in campi:
        a.codice_fiscale_cifrato = _cifra(d["codice_fiscale"], chiave)
        a.codice_fiscale_impronta = impronta_cf(d["codice_fiscale"], chiave) if d["codice_fiscale"] else None
    if "unita_operativa" in campi:
        a.unita_operativa = d["unita_operativa"]
        a.articolo_uo = d["articolo_uo"]
        a.testo_seguente = d["testo_seguente"]


async def _contratti_con_email(dbn: AsyncSession, email: str) -> int:
    q = select(func.count(Contratto.id)).where(func.lower(Contratto.rup_email) == email.lower())
    return int(await dbn.scalar(q) or 0)


async def conferma(db: AsyncSession, dbn: AsyncSession, ente_id: str, chiave: str, utente: str,
                   righe: list[dict[str, Any]], fonte: str | None, adesso: datetime | None = None, *,
                   modalita: str = IMPORTAZIONE, puo_modificare_contratti: bool = True) -> dict[str, Any]:  # fmt: skip
    """Scrive le righe confermate: [{indice, rup_id (None = nuovo), dati, campi (per un RUP
    esistente: i soli campi da aggiornare)}]. Tutto o niente: se una riga non va, ErroreRighe e
    nessuna scrittura. Non fa commit (lo fa chi chiama, sulle due sessioni).

    In Aggiornamento non si aggiungono RUP e nome e cognome non cambiano (si completano solo i
    campi separati vuoti). Il cambio di e-mail di un RUP sposta sulla nuova e-mail anche i
    contratti che usavano la vecchia (`contratti.rup_email`), nella stessa transazione: serve
    [puo_modificare_contratti] («Usa» sulla scheda Contratti) se ce ne sono."""
    esistenti = {s.rup.id: s for s in await schede(db, dbn, ente_id)}
    email_presenti = {(s.rup.email or "").lower(): s.rup.id for s in esistenti.values() if s.rup.email}
    impronte = {s.anagrafica.codice_fiscale_impronta: s.rup.id for s in esistenti.values()
                if s.anagrafica and s.anagrafica.codice_fiscale_impronta}  # fmt: skip
    errori: list[tuple[int, str]] = []
    piano: list[tuple[int, int | None, dict[str, Any], set[str]]] = []
    email_nuove: dict[str, int] = {}
    validi = {k for k, _ in CAMPI}
    for n, riga in enumerate(righe, 1):
        indice = int(riga.get("indice") or n)
        rup_id = riga.get("rup_id")
        nuovo = rup_id in (None, "", 0)
        d, motivi = valida(riga.get("dati") or {}, nuovo)
        campi = validi if nuovo else set(riga.get("campi") or []) & validi
        if modalita == AGGIORNAMENTO:
            if nuovo:
                motivi.append("in Aggiornamento non si aggiungono RUP: usa Importazione")
            elif rup_id in esistenti or str(rup_id).isdigit() and int(rup_id) in esistenti:
                a = esistenti[int(rup_id)].anagrafica
                campi.discard("nome_rup")  # nome e cognome dei RUP presenti non cambiano
                for k in ("nome", "cognome"):
                    if a is not None and getattr(a, k):
                        campi.discard(k)
        if not nuovo:
            try:
                rup_id = int(rup_id)
            except (TypeError, ValueError):
                motivi.append("RUP esistente non valido")
                rup_id = None
            if rup_id is not None and rup_id not in esistenti:
                motivi.append("il RUP da aggiornare non c'è più nella tabella")
        if not nuovo and not motivi:
            # un aggiornamento controlla solo i campi scelti
            if "email" in campi and not ri.email_valida(d["email"]):
                motivi.append("e-mail non valida")
            if {"nome_rup", "nome", "cognome"} & campi and not (d["nome"] and d["cognome"]):
                motivi.append("mancano nome o cognome")
        if d["email"] and (nuovo or "email" in campi):
            altro = email_presenti.get(d["email"])
            if altro is not None and altro != rup_id:
                motivi.append(f"l'e-mail è già di un altro RUP (id {altro})")
            if d["email"] in email_nuove:
                motivi.append(f"stessa e-mail della riga {email_nuove[d['email']]}")
            email_nuove[d["email"]] = indice
        if d["codice_fiscale"] and (nuovo or "codice_fiscale" in campi):
            altro = impronte.get(impronta_cf(d["codice_fiscale"], chiave))
            if altro is not None and altro != rup_id:
                motivi.append(f"il codice fiscale è già di un altro RUP (id {altro})")
        if not nuovo and "email" in campi and not motivi and not puo_modificare_contratti:
            vecchia = esistenti[rup_id].rup.email
            if vecchia and vecchia.lower() != (d["email"] or "") and await _contratti_con_email(dbn, vecchia):
                motivi.append("cambiare l'e-mail sposta anche i contratti del RUP: serve «Usa» su Contratti → Contratti")
        if motivi:
            errori.append((indice, "; ".join(motivi)))
        else:
            piano.append((indice, rup_id if not nuovo else None, d, campi))
    if errori:
        raise ErroreRighe(errori)

    adesso = (adesso or datetime.now()).replace(microsecond=0, tzinfo=None)  # noqa: DTZ005 (ora locale del server)
    colonne = await colonne_rup(dbn)
    esito: dict[str, Any] = {"nuovi": 0, "aggiornati": 0, "invariati": 0, "email_cambiate": 0,
                             "contratti_aggiornati": 0, "righe": []}  # fmt: skip
    colonne_contratti = set(await colonne_presenti(dbn, Contratto))
    for indice, rup_id, d, campi in piano:
        nome_rup = " ".join(x for x in (d["nome"], d["cognome"]) if x) or None
        if rup_id is None:
            valori = {"nome": nome_rup, "email": d["email"], "attivo": True, "titolo": d["titolo"],
                      "nome_firma": _composto(d["titolo"], nome_rup), "createdAt": adesso, "updatedAt": adesso}  # fmt: skip
            rup_id = await scrittura.inserisci(dbn, Rup, utente, valori)
            a = RupAnagrafica(ente_id=ente_id, rup_id=rup_id)
            db.add(a)
            _scrivi_anagrafica(a, d, set(validi), chiave)
            a.email, a.fonte_import, a.importato_il = d["email"], fonte, adesso
            esito["nuovi"] += 1
            esito["righe"].append({"indice": indice, "rup_id": rup_id, "azione": NUOVO, "campi": sorted(validi)})
            continue
        s = esistenti[rup_id]
        if not campi:
            esito["invariati"] += 1
            esito["righe"].append({"indice": indice, "rup_id": rup_id, "azione": INVARIATO, "campi": []})
            continue
        aggiorna: dict[str, Any] = {}
        if "nome_rup" in campi and nome_rup:
            aggiorna["nome"] = nome_rup
        if "email" in campi and d["email"]:
            aggiorna["email"] = d["email"]
        if "titolo" in campi:
            aggiorna["titolo"] = d["titolo"]
        if ("nome_rup" in campi or "titolo" in campi) and "nome_firma" in colonne:
            # il nome per i documenti segue titolo e nome, se era vuoto o quello composto di prima
            prima = _composto(s.titolo(), s.rup.nome)
            if not s.nome_firma() or s.nome_firma() == prima:
                aggiorna["nome_firma"] = _composto(aggiorna.get("titolo", s.titolo()), aggiorna.get("nome", s.rup.nome))
        vecchia = (s.rup.email or "").lower()
        cambia_email = "email" in aggiorna and aggiorna["email"] != vecchia
        if aggiorna:
            if "updatedAt" in colonne:
                aggiorna["updatedAt"] = adesso
            await scrittura.aggiorna_campi(dbn, Rup, rup_id, utente, aggiorna)
        if cambia_email and vecchia:
            # i contratti seguono il RUP: dopo la riga di rup (il controllo del database vuole
            # che la nuova e-mail ci sia già), nella stessa transazione
            valori = {"rup_email": aggiorna["email"]}
            if "modificato_da" in colonne_contratti:
                valori["modificato_da"] = scrittura.utente_db(utente)
            t = Contratto.__table__
            r = await dbn.execute(update(t).where(func.lower(t.c.rup_email) == vecchia).values(**valori))
            esito["email_cambiate"] += 1
            esito["contratti_aggiornati"] += int(r.rowcount or 0)
            # anche le associazioni come assistente al RUP seguono la persona (19/12/2026)
            await assistenti.sposta(dbn, vecchia, aggiorna["email"], utente)
            # per l'invio immediato a Bitrix24 (routers/webhook.py): chi chiama lo toglie dalla risposta
            esito.setdefault("_email_nuove", []).append(aggiorna["email"])
        a = s.anagrafica
        if a is None:
            a = RupAnagrafica(ente_id=ente_id, rup_id=rup_id)
            db.add(a)
        _scrivi_anagrafica(a, d, campi, chiave)
        a.email = aggiorna.get("email", s.rup.email)
        a.fonte_import, a.importato_il = fonte, adesso
        esito["aggiornati"] += 1
        esito["righe"].append({"indice": indice, "rup_id": rup_id, "azione": AGGIORNA, "campi": sorted(campi)})
    return esito


# --- modifica di una scheda --------------------------------------------------------------------


async def modifica(db: AsyncSession, dbn: AsyncSession, ente_id: str, chiave: str, utente: str, rup_id: int,
                   dati: dict[str, Any], *, amministratore: bool = False) -> dict[str, Any]:  # fmt: skip
    """Modifica a mano di un RUP (scheda RUP): gli stessi controlli dell'importazione.

    Nome e cognome cambiano anche il nome della tabella RUP (e il nome per i documenti, se era
    quello composto). Solo l'amministratore cambia anche «Nome e cognome» della tabella RUP
    (`nome_rup`, testo libero) e l'e-mail (18/12/2026: errori da correggere a mano): il cambio di
    e-mail sposta i contratti del RUP sulla nuova, nella stessa transazione, come l'importazione.
    Restituisce {email_cambiata, contratti_aggiornati, _email_nuove}."""
    esito: dict[str, Any] = {"email_cambiata": False, "contratti_aggiornati": 0}
    # solo a mano, fuori dall'importazione (migrazione 0151)
    a_mano = {k: dati[k] for k in ("unita", "qualifica") if k in dati}
    ammessi = ({k for k, _ in CAMPI} - {"email", "nome_rup"}) | {"attivo"}
    if amministratore:
        ammessi |= {"email", "nome_rup"}
    elif {"email", "nome_rup"} & set(dati):
        raise ErroreRighe([(1, "e-mail e «Nome e cognome» della tabella RUP li cambia solo l'amministratore")])
    campi = set(dati) & ammessi
    if not campi and not a_mano:
        return esito
    s = (await schede(db, dbn, ente_id, rup_id=rup_id) or [None])[0]
    if s is None:
        raise ErroreRighe([(1, "RUP non trovato")])
    attuali = _valori_attuali(s, chiave)
    base = {**attuali, "data_nascita_formato": s.anagrafica.data_nascita_formato if s.anagrafica else None,
            "articolo_uo": s.anagrafica.articolo_uo if s.anagrafica else None,
            "testo_seguente": s.anagrafica.testo_seguente if s.anagrafica else None}  # fmt: skip
    d, motivi = valida({**base, **{k: v for k, v in dati.items() if k != "nome_rup"}}, nuovo=False)
    if {"nome", "cognome"} & campi and not (d["nome"] and d["cognome"]):
        motivi.append("mancano nome o cognome")
    nome_rup = " ".join(str(dati.get("nome_rup") or "").split()) or None
    if "nome_rup" in campi and not nome_rup:
        motivi.append("«Nome e cognome» non può restare vuoto")
    if "email" in campi:
        if not ri.email_valida(d["email"]):
            motivi.append("e-mail mancante o non valida")
        else:
            altro = next((x.rup.id for x in await schede(db, dbn, ente_id)
                          if x.rup.id != rup_id and (x.rup.email or "").lower() == d["email"]), None)  # fmt: skip
            if altro is not None:
                motivi.append(f"l'e-mail è già di un altro RUP (id {altro}): per unirli usa «Unisci RUP»")
    if d.get("codice_fiscale") and "codice_fiscale" in campi:
        impronta = impronta_cf(d["codice_fiscale"], chiave)
        altro = next((x.rup.id for x in await schede(db, dbn, ente_id) if x.rup.id != rup_id and x.anagrafica
                      and x.anagrafica.codice_fiscale_impronta == impronta), None)  # fmt: skip
        if altro is not None:
            motivi.append(f"il codice fiscale è già di un altro RUP (id {altro}): per unirli usa «Unisci RUP»")
    # le unità operative si scelgono anche se un altro dato, già salvato, non supera i controlli
    if motivi and not (a_mano and campi <= {"unita_operativa"}):
        raise ErroreRighe([(1, "; ".join(motivi))])
    tabella: dict[str, Any] = {}
    if "attivo" in campi:
        tabella["attivo"] = bool(dati["attivo"])
    if "titolo" in campi:
        tabella["titolo"] = d["titolo"]
    nuovo_nome = nome_rup if "nome_rup" in campi else (
        " ".join(x for x in (d["nome"], d["cognome"]) if x) if {"nome", "cognome"} & campi else None)
    if nuovo_nome and nuovo_nome != s.rup.nome:
        tabella["nome"] = nuovo_nome
    if "titolo" in tabella or "nome" in tabella:
        prima = _composto(s.titolo(), s.rup.nome)
        if not s.nome_firma() or s.nome_firma() == prima:
            tabella["nome_firma"] = _composto(tabella.get("titolo", s.titolo()), tabella.get("nome", s.rup.nome))
    vecchia = (s.rup.email or "").lower()
    if "email" in campi and d["email"] != vecchia:
        tabella["email"] = d["email"]
    if tabella:
        await scrittura.aggiorna_campi(dbn, Rup, rup_id, utente, tabella)
    if "email" in tabella and vecchia:
        # i contratti seguono il RUP, nella stessa transazione (come nell'importazione)
        colonne_contratti = set(await colonne_presenti(dbn, Contratto))
        valori: dict[str, Any] = {"rup_email": d["email"]}
        if "modificato_da" in colonne_contratti:
            valori["modificato_da"] = scrittura.utente_db(utente)
        t = Contratto.__table__
        r = await dbn.execute(update(t).where(func.lower(t.c.rup_email) == vecchia).values(**valori))
        esito.update(email_cambiata=True, contratti_aggiornati=int(r.rowcount or 0), _email_nuove=[d["email"]])
        await assistenti.sposta(dbn, vecchia, d["email"], utente)  # assistente al RUP (19/12/2026)
    campi -= {"attivo", "titolo", "email", "nome_rup"}
    a = s.anagrafica
    if campi or a_mano or "email" in tabella:
        if a is None:
            a = RupAnagrafica(ente_id=ente_id, rup_id=rup_id, email=s.rup.email)
            db.add(a)
        _scrivi_anagrafica(a, d, campi, chiave)
        if "unita" in a_mano:
            a.unita_json = a_mano["unita"] or None
        if "qualifica" in a_mano:
            a.qualifica = " ".join((a_mano["qualifica"] or "").split()) or None
        if "email" in tabella:
            a.email = d["email"]
    return esito


CAMPI_UNIONE = ("titolo", "nome_rup", "nome", "cognome", "forma", "luogo_nascita", "data_nascita", "codice_fiscale",
                "unita_operativa")  # fmt: skip


async def contratti_di(dbn: AsyncSession, email: str | None) -> int:
    return await _contratti_con_email(dbn, email) if email else 0


async def _correnti_con_email(dbn: AsyncSession, email: str) -> int:
    q = select(func.count(Contratto.id)).where(func.lower(Contratto.rup_email) == email.lower(), _contratto_corrente())
    return int(await dbn.scalar(q) or 0)


async def _interventi_con_nome(dbn: AsyncSession, nome: str | None) -> int:
    """Interventi che riportano il RUP per nome (interventi.rup_nome, modificabile in AURA dal 18/12/2026)."""
    if not (nome or "").strip():
        return 0
    try:
        q = select(func.count(Intervento.id)).where(func.lower(Intervento.rup_nome) == nome.strip().lower())
        return int(await dbn.scalar(q) or 0)
    except Exception:  # noqa: BLE001 - tabella assente in qualche archivio: è solo un'informazione
        return 0


async def _assistenze(dbn: AsyncSession, email: str | None) -> int:
    """Contratti in cui il RUP è assistente al RUP (colonna della migrazione 0116)."""
    if not (email or "").strip() or not await assistenti.disponibile(dbn):
        return 0
    q = select(func.count(Contratto.id)).where(func.lower(Contratto.assistente_rup_email) == email.strip().lower())
    return int(await dbn.scalar(q) or 0)


async def anteprima_eliminazione(db: AsyncSession, dbn: AsyncSession, ente_id: str, rup_id: int) -> dict[str, Any]:
    """Cosa comporta eliminare un RUP (finestra «Elimina RUP…»): quanti contratti ha (correnti e
    chiusi: anche i chiusi vanno riversati, perché `contratti.rup_email` deve restare un RUP della
    tabella) e gli altri riferimenti. Nessun'altra tabella si riferisce al RUP per id o e-mail oltre
    a `contratti.rup_email` e a `rup_anagrafica` (che si cancella con lui); gli interventi di
    Bitrix24 riportano il RUP solo per nome (`interventi.rup_nome`, copia notturna in sola
    lettura): AURA non li tocca e lo dice. Non scrive nulla."""
    s = (await schede(db, dbn, ente_id, rup_id=rup_id) or [None])[0]
    if s is None:
        raise ErroreRighe([(1, "RUP non trovato")])
    email = (s.rup.email or "").strip()
    tutti = await _contratti_con_email(dbn, email) if email else 0
    correnti = await _correnti_con_email(dbn, email) if email else 0
    interventi = await _interventi_con_nome(dbn, s.rup.nome)
    altri = []
    assistenze = await _assistenze(dbn, email)
    if assistenze:
        altri.append(f"è assistente al RUP in {assistenze} contratti: le associazioni passano al RUP a cui si "
                     "riversano i contratti, altrimenti si tolgono")  # fmt: skip
    if interventi:
        altri.append(f"{interventi} interventi di Bitrix24 riportano il nome «{s.rup.nome}»: sono una copia di "
                     "Bitrix24 (si aggiorna di notte), AURA non li cambia")  # fmt: skip
    return {"id": s.rup.id, "nome_rup": s.rup.nome, "email": s.rup.email, "attivo": s.rup.attivo,
            "contratti": correnti, "contratti_chiusi": tutti - correnti, "da_riversare": tutti,
            "anagrafica": s.anagrafica is not None, "altri_riferimenti": altri}  # fmt: skip


async def elimina(db: AsyncSession, dbn: AsyncSession, ente_id: str, utente: str, rup_id: int,
                  riversa_a: int | None = None) -> dict[str, Any]:  # fmt: skip
    """Elimina davvero un RUP (18/12/2026: doppioni rimasti dopo «Unisci RUP»): eccezione voluta
    alla regola «non si cancella mai una riga», solo per l'amministratore. Se il RUP ha contratti
    (anche chiusi) [riversa_a] è obbligatorio: i contratti passano all'e-mail di quel RUP (diverso
    da lui e con un'e-mail valida), poi si cancellano la riga di `rup` e la sua `rup_anagrafica`.
    Tutto nelle sessioni date, senza commit: se il database rifiuta qualcosa non resta nulla a
    metà. Restituisce {eliminato, riversati_a, contratti_spostati, _email_nuove}."""
    trovate = {x.rup.id: x for x in await schede(db, dbn, ente_id)}
    s = trovate.get(rup_id)
    if s is None:
        raise ErroreRighe([(1, "RUP non trovato")])
    if riversa_a is not None and riversa_a == rup_id:
        raise ErroreRighe([(1, "non si riversano i contratti sullo stesso RUP che si elimina: scegline un altro")])
    email = (s.rup.email or "").strip().lower()
    n = await _contratti_con_email(dbn, email) if email else 0
    esito: dict[str, Any] = {"eliminato": rup_id, "riversati_a": None, "contratti_spostati": 0}
    if n:
        if riversa_a is None:
            raise ErroreRighe([(1, f"il RUP ha {n} contratti: scegli a quale RUP riversarli prima di eliminarlo")])
        dest = trovate.get(riversa_a)
        if dest is None:
            raise ErroreRighe([(1, "il RUP a cui riversare i contratti non esiste")])
        if not ri.email_valida((dest.rup.email or "").strip().lower()):
            raise ErroreRighe([(1, "il RUP scelto non ha un'e-mail valida: correggila prima o scegline un altro")])
        nuova = dest.rup.email.strip()
        esito["riversati_a"] = riversa_a
        if nuova.lower() != email:
            colonne_contratti = set(await colonne_presenti(dbn, Contratto))
            valori: dict[str, Any] = {"rup_email": nuova}
            if "modificato_da" in colonne_contratti:
                valori["modificato_da"] = scrittura.utente_db(utente)
            tc = Contratto.__table__
            r = await dbn.execute(update(tc).where(func.lower(tc.c.rup_email) == email).values(**valori))
            esito["contratti_spostati"] = int(r.rowcount or 0)
            esito["_email_nuove"] = [nuova]
    # associazioni come assistente al RUP (19/12/2026): seguono i contratti se si riversano, altrimenti
    # si tolgono (un assistente che non è più nell'elenco dei RUP non ha poteri)
    dest_email = trovate[riversa_a].rup.email.strip() if esito["riversati_a"] else None
    esito["assistenze"] = await assistenti.sposta(dbn, email, dest_email, utente)
    tr = Rup.__table__
    await dbn.execute(delete(tr).where(tr.c.id == rup_id))
    await db.execute(delete(RupAnagrafica).where(RupAnagrafica.rup_id == rup_id))
    return esito


async def unisci(db: AsyncSession, dbn: AsyncSession, ente_id: str, chiave: str, utente: str, tieni_id: int,
                 doppione_id: int, scelte: dict[str, str] | None = None, *,
                 elimina_doppione: bool = False) -> dict[str, Any]:  # fmt: skip
    """Unisce due righe della tabella RUP che sono la stessa persona (18/12/2026: persone con più
    nomi inserite due volte). Resta [tieni_id] con la sua e-mail; per ogni campo di
    [CAMPI_UNIONE] `scelte[campo]` = «tieni» o «doppione» dice da quale riga prendere il valore
    (predefinito: quello di chi resta, o quello dell'altro se il primo è vuoto). I contratti con
    l'e-mail del doppione passano a quella di chi resta (nella stessa transazione); il doppione
    non si cancella (regola dell'archivio): diventa non attivo, senza codice fiscale e data di
    nascita (che passano a chi resta), con la nota «unito nel RUP id …». Con [elimina_doppione]
    (casella della finestra, 18/12/2026) il doppione, rimasto senza contratti, si cancella
    (vedi [elimina]). Nessun commit."""
    if tieni_id == doppione_id:
        raise ErroreRighe([(1, "scegli due RUP diversi")])
    trovate = {x.rup.id: x for x in await schede(db, dbn, ente_id) if x.rup.id in (tieni_id, doppione_id)}
    if tieni_id not in trovate or doppione_id not in trovate:
        raise ErroreRighe([(1, "RUP non trovato")])
    t, dop = trovate[tieni_id], trovate[doppione_id]
    vt, vd = _valori_attuali(t, chiave), _valori_attuali(dop, chiave)
    scelte = scelte or {}
    finali: dict[str, Any] = {}
    for k in CAMPI_UNIONE:
        da = scelte.get(k)
        if da not in (None, "tieni", "doppione"):
            raise ErroreRighe([(1, f"{k}: scegli «tieni» o «doppione»")])
        if da == "doppione" or (da is None and vt.get(k) in (None, "") and vd.get(k) not in (None, "")):
            finali[k] = vd.get(k)
        else:
            finali[k] = vt.get(k)
    base = {**finali, "email": vt["email"],
            "data_nascita_formato": (dop if scelte.get("data_nascita") == "doppione" else t).anagrafica.data_nascita_formato
            if (dop if scelte.get("data_nascita") == "doppione" else t).anagrafica else None,
            "articolo_uo": (dop if scelte.get("unita_operativa") == "doppione" else t).anagrafica.articolo_uo
            if (dop if scelte.get("unita_operativa") == "doppione" else t).anagrafica else None,
            "testo_seguente": t.anagrafica.testo_seguente if t.anagrafica else None}  # fmt: skip
    d, motivi = valida(base, nuovo=False)
    if not ri.email_valida(vt["email"]):
        motivi.append("il RUP che resta non ha un'e-mail valida: tieni l'altro o correggi prima l'e-mail")
    if motivi:
        raise ErroreRighe([(1, "; ".join(motivi))])
    esito: dict[str, Any] = {"tieni": tieni_id, "doppione": doppione_id, "contratti_spostati": 0}
    # 1. chi resta: nome della tabella, titolo, nome per i documenti, attivo
    nome = " ".join(str(finali.get("nome_rup") or "").split()) or " ".join(
        x for x in (d["nome"], d["cognome"]) if x) or t.rup.nome  # fmt: skip
    tabella: dict[str, Any] = {"nome": nome, "attivo": True, "titolo": d["titolo"]}
    prima = _composto(t.titolo(), t.rup.nome)
    if not t.nome_firma() or t.nome_firma() == prima:
        tabella["nome_firma"] = _composto(d["titolo"], nome)
    await scrittura.aggiorna_campi(dbn, Rup, tieni_id, utente, tabella)
    # 2. i contratti del doppione passano a chi resta
    vecchia = (dop.rup.email or "").lower()
    if vecchia and vecchia != (vt["email"] or "").lower():
        colonne_contratti = set(await colonne_presenti(dbn, Contratto))
        valori: dict[str, Any] = {"rup_email": vt["email"]}
        if "modificato_da" in colonne_contratti:
            valori["modificato_da"] = scrittura.utente_db(utente)
        tc = Contratto.__table__
        r = await dbn.execute(update(tc).where(func.lower(tc.c.rup_email) == vecchia).values(**valori))
        esito["contratti_spostati"] = int(r.rowcount or 0)
        if esito["contratti_spostati"]:
            esito["_email_nuove"] = [vt["email"]]
        await assistenti.sposta(dbn, vecchia, vt["email"], utente)  # assistente al RUP (19/12/2026)
    # 3. il doppione: non attivo, senza i dati riservati, con la nota (o eliminato, sotto)
    if not elimina_doppione:
        await scrittura.aggiorna_campi(dbn, Rup, doppione_id, utente, {"attivo": False})
    a = t.anagrafica
    if a is None:
        a = RupAnagrafica(ente_id=ente_id, rup_id=tieni_id, email=t.rup.email)
        db.add(a)
    _scrivi_anagrafica(a, d, {k for k, _ in CAMPI} - {"email", "nome_rup"}, chiave)
    a.email = t.rup.email
    if elimina_doppione:
        # stessa e-mail dei due (caso limite): i contratti restano a chi resta
        tolto = await elimina(db, dbn, ente_id, utente, doppione_id, riversa_a=tieni_id)
        esito["doppione_eliminato"] = True
        esito["contratti_spostati"] += tolto["contratti_spostati"]
        if tolto.get("_email_nuove"):
            esito["_email_nuove"] = tolto["_email_nuove"]
        return esito
    esito["doppione_eliminato"] = False
    b = dop.anagrafica
    if b is None:
        b = RupAnagrafica(ente_id=ente_id, rup_id=doppione_id, email=dop.rup.email)
        db.add(b)
    b.codice_fiscale_cifrato = b.codice_fiscale_impronta = b.data_nascita_cifrata = None
    b.fonte_import = f"unito nel RUP id {tieni_id}"[:255]
    return esito


# --- atti --------------------------------------------------------------------------------------


def segnaposto(d: dict[str, Any]) -> dict[str, str]:
    """I segnaposto [SEGNAPOSTO] dai dati di una scheda (Scheda.dati con i riservati); i valori
    mancanti sono stringhe vuote."""
    nome = " ".join(x for x in (d.get("nome"), d.get("cognome")) if x) or d.get("nome_rup") or ""
    nascita = date.fromisoformat(d["data_nascita"]) if d.get("data_nascita") else None
    f = ri.forme_testo(d.get("forma"))
    testi = ri.testi_atto({**d, "nome_completo": nome, "data_nascita": nascita})
    return {
        "rup_dichiarazione": testi["dichiarazione"], "rup_servizio": testi["servizio"],
        "rup_titolo": d.get("titolo") or "", "rup_nome": nome, "rup_nome_completo": _composto(d.get("titolo"), nome) or "",
        "rup_nome_proprio": d.get("nome") or "", "rup_cognome": d.get("cognome") or "", "rup_email": d.get("email") or "",
        "rup_luogo_nascita": d.get("luogo_nascita") or "",
        "rup_data_nascita": ri.scrivi_data(nascita, d.get("data_nascita_formato")),
        "rup_codice_fiscale": d.get("codice_fiscale") or "", "rup_unita_operativa": d.get("unita_operativa") or "",
        "rup_sottoscritto": f["sottoscritto"], "rup_nato": f["nato"], "rup_individuato": f["individuato"],
    }  # fmt: skip


async def segnaposto_per_email(db: AsyncSession, dbn: AsyncSession | None, ente_id: str, email: str | None,
                               chiave: str | None) -> dict[str, str] | None:  # fmt: skip
    """I segnaposto del RUP con questa e-mail (None se non c'è); senza chiave di cifratura,
    codice fiscale e data di nascita restano vuoti."""
    if dbn is None or not email:
        return None
    trovate = await schede(db, dbn, ente_id, email=email)
    if not trovate:
        return None
    return segnaposto(trovate[0].dati(chiave, riservati=bool(chiave)))
