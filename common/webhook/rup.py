"""RUP dei contratti da AURA verso Bitrix24 (mai il contrario), progettazione/aura_bitrix.md.

L'anagrafica dei RUP autorevole è in AURA (tabella `rup` e `contratti.rup_email` dell'archivio):
AURA alimenta Bitrix24. Ogni notte lo fanno già le copie notturne (fuori da questo repository);
qui c'è l'invio immediato dopo un cambio e l'anteprima/applica manuale, con **le stesse regole**,
così i due scrittori danno sempre lo stesso risultato:

- solo contratti validi (`valido_al` vuoto) con `bitrix_id` (= ID dell'elemento dell'entità dei
  contratti, predefinita 1044) e `rup_email`;
- e-mail confrontata in minuscolo, con il dominio obbligatorio (predefinito quello aziendale);
- il RUP deve essere nella tabella `rup` con `attivo` vero;
- in Bitrix24 un solo utente **attivo** con quell'e-mail (nessuno: «non in Bitrix24»; più d'uno:
  «ambiguo»): altrimenti il contratto non si tocca e si segnala;
- si scrivono i campi scelti (predefiniti `ufCrm13Rup` e `assignedById`) solo se diversi.

Niente creazione di utenti né di elementi; nessuna scrittura su altre entità: gli Interventi
(1046) per ora non si toccano (in seguito, con il pulsante «crea nuovo», anche il loro RUP si
deciderà in AURA: progettazione/aura_bitrix.md, «In seguito»).

Riservatezza: le e-mail dei RUP cercate in Bitrix24 (`user.get`) sono i soli dati personali
inviati (dati «deboli»); elementi e utenti si indicano con ID numerici. La funzione [controlla]
di chi chiama decide (common/riservatezza.consenti_uscita); le e-mail già abbinate in un giro
precedente confermato ([utenti_noti]) non si rimandano nei giri automatici.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select

from common.dati_ente.modelli import Contratto, Rup
from common.webhook import modelli as M
from common.webhook.bitrix24 import ClientBitrix24, ErroreBitrix

# stato di una riga
DA_AGGIORNARE = "da_aggiornare"
AGGIORNATO = "aggiornato"
ALLINEATO = "allineato"
NON_IN_BITRIX = "rup_non_in_bitrix"
AMBIGUO = "rup_ambiguo"
RUP_NON_VALIDO = "rup_non_valido"  # dominio diverso o RUP non attivo in AURA
SENZA_ID = "senza_bitrix_id"
DA_CONFERMARE = "da_confermare"  # e-mail non inviata (controllo delle uscite)
ERRORE = "errore"
STATI = (DA_AGGIORNARE, AGGIORNATO, ALLINEATO, NON_IN_BITRIX, AMBIGUO, RUP_NON_VALIDO, SENZA_ID, DA_CONFERMARE, ERRORE)

MASSIMO_RIGHE = 2000
MASSIMO_ERRORI = 50

Controllo = Callable[[str, Any], Awaitable[Any]]  # (tipo "email"|"id", contenuto) -> Decisione


class UscitaNonConsentita(Exception):
    """Il controllo delle uscite non consente l'invio (motivo leggibile)."""


@dataclass
class ContrattoRup:
    id: int
    codice: str | None
    rup_email: str
    bitrix_id: int | None
    rup_attivo: bool | None  # None: RUP non nella tabella rup


async def leggi_contratti(dbn, *, contratti_id: list[int] | None = None,
                          email: list[str] | None = None) -> list[ContrattoRup]:  # fmt: skip
    """Contratti validi con un RUP (tutti, o solo quelli indicati per ID o per e-mail del RUP)."""
    q = select(Contratto.id, Contratto.codice, Contratto.rup_email, Contratto.bitrix_id).where(
        Contratto.valido_al.is_(None), Contratto.rup_email.is_not(None), Contratto.rup_email != "")
    if contratti_id is not None:
        q = q.where(Contratto.id.in_([int(x) for x in contratti_id] or [-1]))
    if email is not None:
        q = q.where(func.lower(Contratto.rup_email).in_([e.lower() for e in email] or [""]))
    righe = (await dbn.execute(q.order_by(Contratto.id))).all()
    attivi: dict[str, bool] = {}
    for e, a in (await dbn.execute(select(Rup.email, Rup.attivo).where(Rup.email.is_not(None)))).all():
        chiave = (e or "").strip().lower()
        attivi[chiave] = attivi.get(chiave, False) or bool(a)
    return [ContrattoRup(id=r.id, codice=r.codice, rup_email=r.rup_email.strip(), bitrix_id=r.bitrix_id,
                         rup_attivo=attivi.get(r.rup_email.strip().lower())) for r in righe]  # fmt: skip


def _valore(v: Any) -> Any:
    """Valore di un campo utente confrontabile: int, lista ordinata di int, o None."""
    if v in (None, "", 0, "0", [], False):
        return None
    if isinstance(v, (list, tuple)):
        valori = sorted(int(x) for x in v if str(x).strip().lstrip("-").isdigit() and int(x) > 0)
        return valori or None
    try:
        return int(v)
    except (TypeError, ValueError):
        return str(v)


def _desiderato(utente_id: int, multiplo: bool) -> Any:
    return [utente_id] if multiplo else utente_id


async def _consenti(controlla: Controllo | None, tipo: str, contenuto: Any) -> tuple[bool, str | None]:
    if controlla is None:
        return True, None
    d = await controlla(tipo, contenuto)
    return bool(getattr(d, "consentita", False)), getattr(d, "motivo", None)


async def cerca_utenti(client: ClientBitrix24, email: list[str]) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    """user.get per e-mail (a lotti con batch): {email: {"stato", "id", "nome"}}, errori."""
    comandi = {f"u{i}": ("user.get", {"FILTER": {"EMAIL": e}}) for i, e in enumerate(email)}
    risultati, errori = await client.batch(comandi)
    trovati: dict[str, dict[str, Any]] = {}
    errori_email: dict[str, str] = {}
    for i, e in enumerate(email):
        nome = f"u{i}"
        if nome in errori:
            errori_email[e] = errori[nome]
            continue
        utenti = [u for u in (risultati.get(nome) or []) if isinstance(u, dict)
                  and str(u.get("EMAIL") or "").strip().lower() == e]  # fmt: skip
        attivi = [u for u in utenti if u.get("ACTIVE") in (True, "Y", "true", 1, "1")]
        if len(attivi) == 1:
            u = attivi[0]
            trovati[e] = {"stato": "ok", "id": int(u["ID"]),
                          "nome": " ".join(str(x) for x in (u.get("NAME"), u.get("LAST_NAME")) if x)}  # fmt: skip
        elif len(attivi) > 1:
            trovati[e] = {"stato": AMBIGUO, "n": len(attivi)}
        else:
            trovati[e] = {"stato": NON_IN_BITRIX, "disattivati": len(utenti)}
    return trovati, errori_email


async def esegui(client: ClientBitrix24, mappatura: dict[str, Any] | None, contratti: list[ContrattoRup], *,
                 applica: bool, controlla: Controllo | None = None, utenti_noti: dict[str, int] | None = None,
                 usa_noti: bool = False) -> dict[str, Any]:  # fmt: skip
    """Anteprima (applica=False: sola lettura) o applicazione. Un errore su un elemento non ferma
    gli altri. [usa_noti]: le e-mail già abbinate non si cercano di nuovo (giri automatici)."""
    m = M.mappatura(mappatura)
    problema = M.problema_mappatura(m)
    if problema:
        raise ValueError(problema)
    entita = int(m["entity_type_id"])
    campi = M.campi_attivi(m)
    multipli = set(m.get("multipli") or [])
    dominio = (m.get("dominio") or "").strip().lower().lstrip("@")
    righe: list[dict[str, Any]] = []
    errori: list[str] = []

    def riga(c: ContrattoRup, stato: str, messaggio: str | None = None, **altro) -> dict[str, Any]:
        r = {"contratto_id": c.id, "codice": c.codice, "elemento_id": c.bitrix_id, "rup_email": c.rup_email,
             "stato": stato, "messaggio": messaggio, **altro}  # fmt: skip
        righe.append(r)
        if stato == ERRORE and len(errori) < MASSIMO_ERRORI:
            errori.append(f"{c.codice or c.id}: {messaggio}")
        return r

    # 1. regole sul contratto e sul RUP (come le copie notturne)
    validi: list[ContrattoRup] = []
    for c in contratti:
        email = c.rup_email.lower()
        if not c.bitrix_id:
            riga(c, SENZA_ID, "Contratto senza bitrix_id: lo crea in Bitrix24 la copia notturna")
        elif dominio and not email.endswith("@" + dominio):
            riga(c, RUP_NON_VALIDO, f"E-mail del RUP non del dominio @{dominio}")
        elif c.rup_attivo is None:
            riga(c, RUP_NON_VALIDO, "RUP non presente nella tabella dei RUP")
        elif not c.rup_attivo:
            riga(c, RUP_NON_VALIDO, "RUP non attivo")
        else:
            validi.append(c)

    # 2. utenti Bitrix24 per e-mail (cache per giro; le note nei giri automatici)
    noti = {k.lower(): int(v) for k, v in (utenti_noti or {}).items()} if usa_noti else {}
    utenti: dict[str, dict[str, Any]] = {e: {"stato": "ok", "id": i, "nome": None} for e, i in noti.items()}
    da_cercare = sorted({c.rup_email.lower() for c in validi} - set(noti))
    bloccate: dict[str, str] = {}
    if da_cercare:
        ok, motivo = await _consenti(controlla, "email", da_cercare)
        if not ok:
            if not usa_noti:
                raise UscitaNonConsentita(motivo or "Invio delle e-mail dei RUP a Bitrix24 non consentito")
            bloccate = {e: motivo or "invio non consentito" for e in da_cercare}
        else:
            trovati, errori_email = await cerca_utenti(client, da_cercare)
            utenti.update(trovati)
            for e, msg in errori_email.items():
                utenti[e] = {"stato": ERRORE, "messaggio": msg}

    pronti: list[tuple[ContrattoRup, dict[str, Any]]] = []
    for c in validi:
        e = c.rup_email.lower()
        if e in bloccate:
            riga(c, DA_CONFERMARE, f"E-mail non inviata a Bitrix24: {bloccate[e]}. Esegui l'anteprima dalla pagina")
            continue
        u = utenti.get(e) or {"stato": ERRORE, "messaggio": "utente non cercato"}
        if u["stato"] == "ok":
            pronti.append((c, u))
        elif u["stato"] == AMBIGUO:
            riga(c, AMBIGUO, f"{u['n']} utenti attivi di Bitrix24 con questa e-mail")
        elif u["stato"] == NON_IN_BITRIX:
            riga(c, NON_IN_BITRIX, "Nessun utente attivo di Bitrix24 con questa e-mail"
                 + (" (c'è un utente disattivato)" if u.get("disattivati") else ""))  # fmt: skip
        else:
            riga(c, ERRORE, f"Ricerca dell'utente: {u.get('messaggio')}")

    # 3. elementi dell'entità dei contratti (solo ID numerici escono)
    trovati_noti = {e: u["id"] for e, u in utenti.items() if u.get("stato") == "ok"}
    if pronti:
        ok, motivo = await _consenti(controlla, "id", {"elementi": [c.bitrix_id for c, _ in pronti],
                                                        "entita": entita, "campi": campi})
        if not ok:
            raise UscitaNonConsentita(motivo or "Invio a Bitrix24 non consentito")
        comandi = {f"c{c.id}": ("crm.item.get", {"entityTypeId": entita, "id": c.bitrix_id}) for c, _ in pronti}
        letti, errori_lettura = await client.batch(comandi)
        aggiornamenti: list[tuple[ContrattoRup, dict[str, Any], dict[str, Any], dict[str, Any]]] = []
        for c, u in pronti:
            nome = f"c{c.id}"
            if nome in errori_lettura:
                riga(c, ERRORE, f"Elemento {c.bitrix_id} non leggibile: {errori_lettura[nome]}")
                continue
            item = (letti.get(nome) or {}).get("item") if isinstance(letti.get(nome), dict) else None
            if not isinstance(item, dict):
                riga(c, ERRORE, f"Elemento {c.bitrix_id} non trovato nell'entità {entita}")
                continue
            attuali = {k: _valore(item.get(k)) for k in campi}
            nuovi = {k: _desiderato(u["id"], k in multipli or isinstance(item.get(k), list)) for k in campi}
            diversi = {k: v for k, v in nuovi.items() if attuali[k] != _valore(v)}
            extra = {"titolo_bitrix": item.get("title"), "utente_id": u["id"], "utente_nome": u.get("nome"),
                     "attuali": attuali, "campi": sorted(diversi)}  # fmt: skip
            if not diversi:
                riga(c, ALLINEATO, None, **extra)
            elif not applica:
                riga(c, DA_AGGIORNARE, None, **extra)
            else:
                aggiornamenti.append((c, u, diversi, extra))
        # 4. scrittura dei soli campi diversi
        if aggiornamenti:
            comandi = {f"a{c.id}": ("crm.item.update", {"entityTypeId": entita, "id": c.bitrix_id, "fields": diversi})
                       for c, _, diversi, _ in aggiornamenti}  # fmt: skip
            _, errori_scrittura = await client.batch(comandi)
            for c, _, _, extra in aggiornamenti:
                nome = f"a{c.id}"
                if nome in errori_scrittura:
                    riga(c, ERRORE, f"Aggiornamento dell'elemento {c.bitrix_id}: {errori_scrittura[nome]}", **extra)
                else:
                    riga(c, AGGIORNATO, None, **extra)

    conteggi = {s: 0 for s in STATI}
    for r in righe:
        conteggi[r["stato"]] += 1
    conteggi["contratti"] = len(contratti)
    conteggi["chiamate"] = client.chiamate
    righe.sort(key=lambda r: (STATI.index(r["stato"]), str(r["codice"] or "")))
    return {"righe": righe[:MASSIMO_RIGHE], "conteggi": conteggi, "errori": errori, "trovati": trovati_noti,
            "messaggio": riepilogo(conteggi, applica)}  # fmt: skip


def riepilogo(c: dict[str, int], applica: bool) -> str:
    parti = [f"{c.get(AGGIORNATO, 0)} aggiornati" if applica else f"{c.get(DA_AGGIORNARE, 0)} da aggiornare",
             f"{c.get(ALLINEATO, 0)} già allineati", f"{c.get(NON_IN_BITRIX, 0)} RUP non in Bitrix24",
             f"{c.get(AMBIGUO, 0)} ambigui", f"{c.get(RUP_NON_VALIDO, 0)} RUP non validi",
             f"{c.get(SENZA_ID, 0)} senza bitrix_id", f"{c.get(ERRORE, 0)} errori"]  # fmt: skip
    if c.get(DA_CONFERMARE):
        parti.append(f"{c[DA_CONFERMARE]} da confermare")
    return ", ".join(parti) + f" su {c.get('contratti', 0)} contratti"


__all__ = ["ContrattoRup", "ErroreBitrix", "UscitaNonConsentita", "esegui", "leggi_contratti", "cerca_utenti", "riepilogo"]
