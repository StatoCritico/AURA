"""Procedimento → Esecuzione → Sicurezza di cantiere: regole del titolo IV del D.Lgs. 81/2008. Modulo puro.

Soglie controllate il 31/12/2026 (progettazione/aura_esecuzione_materiali_sicurezza.md dice che cosa si è letto e che cosa no). Se manca un dato
l'esito è NON_VERIFICABILE, mai una supposizione. Solo imprese e loro documenti: nessun dato dei singoli lavoratori."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any

from common.esecuzione import documentazione as DOC

SI, NO, NON_VERIFICABILE = "si", "no", "non_verificabile"
ESITI = {SI: "Sì", NO: "No", NON_VERIFICABILE: "Non verificabile: manca un dato"}

UOMINI_GIORNO_NOTIFICA = 200  # art. 99 c. 1 lett. c): cantiere con una sola impresa
CREDITI_MINIMI = 15  # art. 27 c. 10: sotto non si opera in cantiere
GIORNI_DURC = 120  # D.M. 30 gennaio 2015, art. 7: validità del DURC on line dalla data della richiesta

AFFIDATARIA, ESECUTRICE, SUBAPPALTATRICE, AUTONOMO = "affidataria", "esecutrice", "subappaltatrice", "autonomo"
RUOLI = {AFFIDATARIA: "Impresa affidataria", ESECUTRICE: "Impresa esecutrice (consorziata o mandante)", SUBAPPALTATRICE: "Impresa subappaltatrice",
         AUTONOMO: "Lavoratore autonomo"}  # fmt: skip

DOCUMENTI_IMPRESA = {"pos": "POS", "itp": "Idoneità tecnico-professionale", "durc": "DURC", "patente": "Patente a crediti", "soa": "Attestazione SOA", "altro": "Altro documento"}
DOCUMENTI_CANTIERE = {"psc": "PSC", "psc_aggiornamento": "Aggiornamento del PSC", "verbale_cse": "Verbale di coordinamento del CSE", "notifica": "Notifica preliminare inviata",
                      "altro_cantiere": "Altro documento"}  # fmt: skip
ESITI_POS = {"idoneo": "Idoneo", "da_integrare": "Da integrare"}
STATI_PATENTE = {"attiva": "Attiva", "sospesa": "Sospesa", "revocata": "Revocata"}
ESENZIONI = {
    "soa_iii": "Attestazione SOA in classifica pari o superiore alla III (art. 27 c. 15)",
    "fornitura": "Mera fornitura, senza lavoro in cantiere (art. 27 c. 1)",
    "intellettuale": "Prestazione di natura intellettuale (art. 27 c. 1)",
    "estero": "Documento equivalente di un altro Stato, riconosciuto (art. 27)",
}


@dataclass(frozen=True)
class Esito:
    chiave: str
    domanda: str
    esito: str
    motivo: str
    riferimento: str

    def come_dict(self) -> dict[str, Any]:
        return asdict(self) | {"esito_nome": ESITI[self.esito]}


def numero_imprese(previste: int | None, registrate: int) -> int | None:
    """Imprese esecutrici da contare: le previste o, se sono di più, quelle registrate. Una sola impresa registrata senza una previsione
    non dice che sarà l'unica: None."""
    if previste is None:
        return registrate if registrate > 1 else None
    return max(previste, registrate)


def regole(previste: int | None, registrate: int, uomini_giorno: int | None) -> list[Esito]:
    """Notifica preliminare, coordinatori e PSC. [registrate]: imprese esecutrici già scritte, senza i lavoratori autonomi."""
    n = numero_imprese(previste, registrate)
    oltre = previste is not None and registrate > previste
    conteggio = f"{n} imprese esecutrici" + (f": ne erano previste {previste}, ne risultano {registrate}" if oltre else "")
    manca = "Scrivi quante imprese esecutrici si prevedono" + (f" (ne risulta {registrate})" if registrate else "")
    if n is None:
        coord = (NON_VERIFICABILE, manca)
    elif n > 1:
        coord = (SI, f"{conteggio}, anche se non presenti insieme")
    else:
        coord = (NO, "Una sola impresa esecutrice. Se se ne aggiunge un'altra, il coordinatore per l'esecuzione diventa obbligatorio")
    csp = coord
    if previste == 1 and registrate > 1:
        csp = (NO, "In progettazione era prevista una sola impresa: il PSC lo prepara il coordinatore per l'esecuzione")
    if n is not None and n > 1:
        notifica = (SI, f"{conteggio}: lettera {'b' if oltre and previste == 1 else 'a'})")
    elif uomini_giorno is not None and uomini_giorno >= UOMINI_GIORNO_NOTIFICA:
        notifica = (SI, f"{uomini_giorno} uomini-giorno, non meno di {UOMINI_GIORNO_NOTIFICA}: serve anche con una sola impresa, lettera c)")
    elif n is None:
        notifica = (NON_VERIFICABILE, manca)
    elif uomini_giorno is None:
        notifica = (NON_VERIFICABILE, "Una sola impresa: scrivi gli uomini-giorno presunti")
    else:
        notifica = (NO, f"Una sola impresa e {uomini_giorno} uomini-giorno, meno di {UOMINI_GIORNO_NOTIFICA}")
    psc = coord if coord[0] != NO else (NO, "Senza coordinatori il PSC non è dovuto: l'impresa prepara il POS")
    return [Esito("notifica", "Serve la notifica preliminare?", *notifica, "D.Lgs. 81/2008, art. 99 c. 1"),
            Esito("csp", "Serve il coordinatore per la progettazione (CSP)?", *csp, "D.Lgs. 81/2008, art. 90 c. 3 e art. 92 c. 2"),
            Esito("cse", "Serve il coordinatore per l'esecuzione (CSE)?", *coord, "D.Lgs. 81/2008, art. 90 c. 4 e 5"),
            Esito("psc", "Serve il PSC?", *psc, "D.Lgs. 81/2008, artt. 91 e 100")]  # fmt: skip


def scadenza_durc(data: date | None) -> date | None:
    return data + timedelta(days=GIORNI_DURC) if data else None


def patente(i: Any, oggi: date) -> tuple[str, str]:
    """(stato, testo) della patente a crediti: ok, errore, manca, non_serve."""
    if not i.in_cantiere:
        return "non_serve", "Non lavora in cantiere: la patente non serve"
    if i.patente_esenzione:
        testo = f"Esente: {ESENZIONI.get(i.patente_esenzione, i.patente_esenzione)}"
        return ("ok", testo) if i.patente_controllo_il else ("manca", f"{testo}. Scrivi quando l'hai controllato")
    if i.patente_stato in ("sospesa", "revocata"):
        return "errore", f"Patente {STATI_PATENTE[i.patente_stato].lower()}: l'impresa non può lavorare in cantiere"
    if i.patente_punteggio is not None and i.patente_punteggio < CREDITI_MINIMI:
        return "errore", f"Patente con {i.patente_punteggio} crediti, meno di {CREDITI_MINIMI}: si possono solo finire i lavori già in corso, nei casi dell'art. 27 c. 10"
    if not i.patente_numero:
        return "manca", "Patente a crediti: manca il numero, oppure il motivo per cui non serve"
    if i.patente_punteggio is None:
        return "manca", "Patente a crediti: scrivi il punteggio"
    if i.patente_controllo_il is None:
        return "manca", "Patente a crediti: scrivi la data del controllo"
    return "ok", f"Patente con {i.patente_punteggio} crediti, controllata il {i.patente_controllo_il:%d/%m/%Y}"


def richiesti(i: Any) -> list[str]:
    """Documenti dovuti. Il POS è di chi ha lavoratori e lavora in cantiere: non dell'autonomo né dell'affidataria che affida tutto ad altri."""
    return [*(["pos"] if i.in_cantiere and i.ruolo != AUTONOMO else []), "itp", "durc"]


def presente(i: Any, oggi: date) -> bool:
    """Le imprese che hanno finito restano in elenco, ma i loro documenti non si inseguono più."""
    return i.fine is None or i.fine >= oggi


def valuta(i: Any, documenti: Iterable[Any], oggi: date, coordinamento: str) -> dict[str, Any]:
    """Documenti, problemi e avvisi di un'impresa. [coordinamento]: esito della regola «serve il CSE»."""
    documenti = list(documenti)
    righe = DOC.controlla(richiesti(i), documenti, DOCUMENTI_IMPRESA, oggi, uno_per_tipo=True)
    stato_patente, testo_patente = patente(i, oggi)
    problemi = [f"{r['nome']}: manca" for r in righe if r["stato"] == DOC.MANCA]
    problemi += [f"{r['nome']}: scaduto il {r['scadenza']:%d/%m/%Y}" for r in righe if r["stato"] == DOC.SCADUTO]
    avvisi = [f"{r['nome']}: scade il {r['scadenza']:%d/%m/%Y}" for r in righe if r["stato"] == DOC.IN_SCADENZA]
    avvisi += [f"{r['nome']}: registrato senza file" for r in righe if r["stato"] == DOC.SENZA_FILE]
    pos = DOC.migliore([d for d in documenti if d.tipo == "pos"], oggi)
    if pos is not None and "pos" in richiesti(i):
        if pos.esito == "da_integrare":
            problemi.append("POS: il CSE ha chiesto di integrarlo")
        elif pos.esito is None and coordinamento == SI:
            problemi.append("POS: manca la verifica del CSE")
        elif pos.esito is None and coordinamento == NON_VERIFICABILE:
            avvisi.append("POS: verifica del CSE non controllata, manca il numero di imprese")
    if stato_patente in ("errore", "manca"):
        problemi.append(testo_patente)
    if not presente(i, oggi):
        problemi, avvisi = [], []
    return {"documenti": righe, "problemi": problemi, "avvisi": avvisi, "in_regola": not problemi, "presente": presente(i, oggi),
            "patente": {"stato": stato_patente, "testo": testo_patente}}  # fmt: skip


# --------------------------------------------------------------------------- notifica preliminare (allegato XII)

DA_SCRIVERE = "da scrivere"


def _soggetto(s: Mapping[str, Any] | None) -> str | None:
    s = s or {}
    return ", ".join(x for x in ((s.get("nome") or "").strip(), (s.get("indirizzo") or "").strip()) if x) or None


def notifica(dati: Mapping[str, Any]) -> list[dict[str, Any]]:
    """I 13 contenuti dell'allegato XII, nell'ordine: {numero, nome, valore, manca}. `valore` None se AURA non lo conosce."""
    persone = " (codice fiscale: da scrivere nel documento, AURA non lo conserva)"
    elenco: list[tuple[str, Any]] = [
        ("Data della comunicazione", None),
        ("Indirizzo del cantiere", dati.get("indirizzo")),
        ("Committente", _soggetto(dati.get("committente"))),
        ("Natura dell'opera", dati.get("natura_opera")),
        ("Responsabile dei lavori" + persone, _soggetto(dati.get("responsabile"))),
        ("Coordinatore per la progettazione" + persone, _soggetto(dati.get("csp")) or ("Non dovuto" if dati.get("csp_dovuto") == NO else None)),
        ("Coordinatore per l'esecuzione" + persone, _soggetto(dati.get("cse")) or ("Non dovuto" if dati.get("cse_dovuto") == NO else None)),
        ("Data presunta d'inizio dei lavori in cantiere", dati.get("inizio")),
        ("Durata presunta dei lavori in cantiere", f"{dati['durata_giorni']} giorni" if dati.get("durata_giorni") else None),
        ("Numero massimo presunto dei lavoratori in cantiere", dati.get("lavoratori_max")),
        ("Numero previsto di imprese e di lavoratori autonomi", None if dati.get("imprese_previste") is None or dati.get("autonomi_previsti") is None
         else f"{dati['imprese_previste']} imprese, {dati['autonomi_previsti']} lavoratori autonomi"),
        ("Imprese già selezionate, con codice fiscale o partita IVA; in subappalto se indicato", "\n".join(dati.get("imprese") or []) or None),
        ("Ammontare complessivo presunto dei lavori", dati.get("importo")),
    ]  # fmt: skip
    return [{"numero": n, "nome": nome, "valore": v, "manca": v is None and n != 1} for n, (nome, v) in enumerate(elenco, 1)]


def riga_impresa(nome: str, codice: str | None, ruolo: str) -> str:
    return f"{nome}, {codice or 'codice fiscale o partita IVA: ' + DA_SCRIVERE}" + (" (in subappalto)" if ruolo == SUBAPPALTATRICE else "")


def notifica_da_aggiornare(inviata: Iterable[int] | None, attuali: Iterable[int]) -> bool:
    """Dopo l'invio sono entrate imprese che nella notifica non c'erano."""
    return inviata is not None and bool(set(attuali) - set(inviata))
