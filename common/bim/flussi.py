"""BIM: cronologia delle versioni, storia di un elemento, revisione e approvazione (progettazione/aura_bim_2.md).

**Approvazione.** Vale per una versione di un modello, per una serie di tavole o per una versione del piano di gestione informativa. Gli stati seguono quelli di un ACDat (UNI EN ISO
19650-1): in lavorazione; condivisa e in verifica = condiviso; approvata = pubblicato; superata = archiviato. Una versione respinta
torna in lavorazione. Il collegamento con gli ACDat (common/acdat) non ha stati di pubblicazione: la BCF API e la Documents API non li
dicono, quindi non c'è niente da tradurre. **Non è una firma digitale**: è un registro interno di chi ha verificato e approvato.

Chi verifica (facoltativo) e chi approva si scelgono quando si manda in verifica. Se chi verifica è indicato, prima di approvare serve
il suo esito positivo. Se la regola dell'ente è accesa (`chi_carica_approva` = no) chi ha caricato non verifica e non approva."""

from __future__ import annotations

import importlib
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from common.bim import esplora as E
from common.bim.avvisi import accoda
from common.bim.modelli import BimModello, BimVersione, adesso, impostazioni_ente
from common.bim.modelli_flussi import BimApprovazione, BimApprovazionePasso, BimSegnalazioneDocumento, BimSegnalazioneStorico
from common.bim.modelli_informativa import BimInformativa, BimPiano
from common.models import Base, User

# --- approvazione: regole --------------------------------------------------------------------------------------

IN_LAVORAZIONE, CONDIVISA, IN_VERIFICA, APPROVATA, RESPINTA, SUPERATA = ("in_lavorazione", "condivisa", "in_verifica", "approvata", "respinta",
                                                                         "superata")  # fmt: skip
NOMI = {IN_LAVORAZIONE: "In lavorazione", CONDIVISA: "Condivisa", IN_VERIFICA: "In verifica", APPROVATA: "Approvata", RESPINTA: "Respinta",
        SUPERATA: "Superata"}  # fmt: skip
STATI = tuple(NOMI)
TIPI = ("versione", "serie", "piano")
SCHEDE = {"versione": "modelli", "serie": "tavole", "piano": "informativa"}  # il permesso «Usa» di chi agisce

# azione -> (da quali stati, a quale)
AZIONI = {
    "condividi": ((IN_LAVORAZIONE, RESPINTA), CONDIVISA),
    "riprendi": ((CONDIVISA, RESPINTA, IN_VERIFICA), IN_LAVORAZIONE),
    "manda": ((IN_LAVORAZIONE, CONDIVISA, RESPINTA), IN_VERIFICA),
    "verificata": ((IN_VERIFICA,), IN_VERIFICA),
    "approva": ((IN_VERIFICA,), APPROVATA),
    "respingi": ((IN_VERIFICA,), RESPINTA),
    "riapri": ((APPROVATA,), IN_LAVORAZIONE),
}
SUPERA = "supera"  # non si chiede: avviene quando si approva una versione successiva
NOMI_SCHEDE = {"versione": "Modelli", "serie": "Tavole", "piano": "Gestione informativa"}
CAMBIATA = "cambiata"  # non si chiede: il contenuto di una serie condivisa, in verifica o approvata è cambiato
NOTA_OBBLIGATORIA = ("respingi", "riapri")


class PassaggioNonAmmesso(ValueError):
    pass


@dataclass
class Oggetto:
    tipo: str
    id: str
    titolo: str
    gruppo: str
    ordine: int
    autore: str | None  # nome utente di chi l'ha caricato o creato
    sede_id: int | None
    pronto: bool = True


def nome(u: User) -> str:
    return (u.nome_completo or u.username).strip()


def impedimento(azione: str, a: BimApprovazione | None, o: Oggetto, u: User, admin: bool, chi_carica_approva: bool) -> str | None:
    """Perché [u] non può fare [azione] adesso; None se può."""
    stato = a.stato if a else IN_LAVORAZIONE
    if stato not in AZIONI[azione][0]:
        return f"Da «{NOMI[stato]}» non si può fare questo passaggio"
    if azione in ("condividi", "riprendi"):
        return None
    if azione == "manda":
        return None if o.pronto else "Il modello non è ancora convertito: prima la conversione deve riuscire"
    if azione == "riapri":
        return None if admin or a.approva_id == u.id else "La può riaprire solo chi l'ha approvata o un amministratore"
    if not chi_carica_approva and o.autore and o.autore == u.username:
        return "Chi ha caricato non può verificare né approvare (regola dell'ente)"
    if azione == "verificata":
        if a.verifica_id != u.id:
            return "La verifica spetta alla persona scelta"
        return "La verifica è già registrata" if a.verificata_il else None
    if azione == "respingi":
        return None if u.id in (a.verifica_id, a.approva_id) else "La può respingere solo chi la verifica o chi l'approva"
    if a.approva_id != u.id:
        return "L'approvazione spetta alla persona scelta"
    if a.verifica_id and not a.verificata_il:
        return "Prima serve l'esito di chi verifica"
    return None if o.pronto else "Il modello non è convertito: non si può approvare senza averlo visto"


# --- approvazione: dati ----------------------------------------------------------------------------------------


def _classe_serie():
    """La tabella delle serie è del lavoro sulle tavole (common/bim/modelli_tavole.py): se non è installata non ci sono serie."""
    try:
        modulo = importlib.import_module("common.bim.modelli_tavole")
    except ModuleNotFoundError as e:
        if e.name != "common.bim.modelli_tavole":
            raise
        return None
    for c in vars(modulo).values():
        if isinstance(c, type) and issubclass(c, Base) and getattr(c, "__tablename__", "").endswith("serie"):
            return c
    return None


async def oggetti(db, ente_id: str, tipo: str, ids: Iterable[str]) -> dict[str, Oggetto]:
    """Gli oggetti dell'ente non eliminati, fra quelli chiesti."""
    ids = set(ids)
    if not ids:
        return {}
    if tipo == "versione":
        righe = (await db.execute(select(BimVersione, BimModello).join(BimModello, BimModello.id == BimVersione.modello_id).where(
            BimVersione.id.in_(ids), BimVersione.ente_id == ente_id, BimModello.eliminato_il.is_(None)))).all()  # fmt: skip
        return {v.id: Oggetto("versione", v.id, f"{m.titolo} (v{v.numero})", m.id, v.numero, v.creato_da, m.sede_id, v.convertito_il is not None) for v, m in righe}
    if tipo == "piano":
        righe = (await db.execute(select(BimPiano, BimInformativa).join(BimInformativa, BimInformativa.id == BimPiano.informativa_id).where(
            BimPiano.id.in_(ids), BimPiano.ente_id == ente_id, BimPiano.eliminato_il.is_(None), BimInformativa.eliminato_il.is_(None)))).all()  # fmt: skip
        # l'autore è l'affidatario, che non è in AURA: chi ha caricato il file per lui lo può approvare
        return {p.id: Oggetto("piano", p.id, f"Piano di gestione informativa v{p.numero}: {i.oggetto}"[:300], i.id, p.numero, None, None) for p, i in righe}
    classe = _classe_serie()
    if classe is None:
        return {}
    q = select(classe).where(classe.id.in_(ids), classe.ente_id == ente_id)
    if hasattr(classe, "eliminato_il"):
        q = q.where(classe.eliminato_il.is_(None))
    return {s.id: Oggetto("serie", s.id, getattr(s, "titolo", None) or getattr(s, "nome", None) or "Serie di tavole", s.id, 0,
                          getattr(s, "creato_da", None), getattr(s, "sede_id", None)) for s in (await db.scalars(q)).all()}  # fmt: skip


async def stati(db, ente_id: str, tipo: str, ids: Iterable[str]) -> dict[str, str]:
    """Stato di approvazione di ogni oggetto; chi non ha una riga è in lavorazione."""
    ids = list(set(ids))
    trovati = dict((await db.execute(select(BimApprovazione.oggetto_id, BimApprovazione.stato).where(
        BimApprovazione.ente_id == ente_id, BimApprovazione.oggetto_tipo == tipo, BimApprovazione.oggetto_id.in_(ids)))).all()) if ids else {}  # fmt: skip
    return {i: trovati.get(i, IN_LAVORAZIONE) for i in ids}


async def _blocca(db, ente_id: str, o: Oggetto) -> dict[str, BimApprovazione]:
    """Le righe del gruppo bloccate fino al commit (due approvazioni insieme si mettono in fila): id dell'oggetto -> riga."""
    # prima la riga del modello o della serie, che c'è sempre: due primi passaggi insieme non finiscono in deadlock
    classe = {"versione": BimModello, "piano": BimInformativa}.get(o.tipo) or _classe_serie()
    await db.execute(select(classe.id).where(classe.id == o.gruppo).with_for_update())
    q = select(BimApprovazione).where(BimApprovazione.ente_id == ente_id, BimApprovazione.oggetto_tipo == o.tipo, BimApprovazione.gruppo == o.gruppo).with_for_update()
    return {a.oggetto_id: a for a in (await db.scalars(q.execution_options(populate_existing=True))).all()}


async def passa(db, ente_id: str, o: Oggetto, azione: str, u: User, *, admin: bool = False, nota: str | None = None, verifica: User | None = None,
                approva: User | None = None) -> BimApprovazione:  # fmt: skip
    """Esegue il passaggio, lo scrive nel registro e accoda gli avvisi. Senza commit."""
    if azione not in AZIONI:
        raise PassaggioNonAmmesso(f"azione: {', '.join(AZIONI)}")
    regola = (await impostazioni_ente(db, ente_id))["chi_carica_approva"]
    nota = (nota or "").strip() or None
    if azione in NOTA_OBBLIGATORIA and not nota:
        raise PassaggioNonAmmesso("Scrivere il motivo: resta nel registro")
    righe = await _blocca(db, ente_id, o)
    a = righe.get(o.id)
    if motivo := impedimento(azione, a, o, u, admin, regola):
        raise PassaggioNonAmmesso(motivo)
    if azione == "manda":
        if approva is None:
            raise PassaggioNonAmmesso("Scegliere chi approva")
        if not regola and o.autore and o.autore in (approva.username, verifica.username if verifica else None):
            raise PassaggioNonAmmesso("Chi ha caricato non può verificare né approvare (regola dell'ente)")
    if azione == "approva" and any(x.stato == APPROVATA and x.ordine > o.ordine for x in righe.values()):
        raise PassaggioNonAmmesso("È già approvata una versione successiva")
    if a is None:
        a = BimApprovazione(ente_id=ente_id, oggetto_tipo=o.tipo, oggetto_id=o.id, gruppo=o.gruppo, ordine=o.ordine, stato=IN_LAVORAZIONE)
        db.add(a)
        try:
            await db.flush()
        except IntegrityError as e:
            raise PassaggioNonAmmesso("Qualcun altro sta cambiando lo stato in questo momento: ricaricare") from e
    persone = None
    if azione == "manda":
        a.verifica_id, a.approva_id, a.verificata_il = verifica.id if verifica else None, approva.id, None
        persone = "; ".join(x for x in (f"Verifica: {nome(verifica)}" if verifica else None, f"Approva: {nome(approva)}") if x)[:600]
    elif azione == "verificata":
        a.verificata_il = adesso()
    _segna(db, a, azione, AZIONI[azione][1], u, nota, persone)
    if azione == "approva":
        for altra in righe.values():
            if altra.id != a.id and altra.stato == APPROVATA:
                _segna(db, altra, SUPERA, SUPERATA, u, f"Approvata una versione successiva: {o.titolo}", None)
    await db.flush()
    await _avvisa(db, ente_id, o, a, azione, u, nota)
    return a


async def contenuto_cambiato(db, ente_id: str, tipo: str, id_: str, u: User, cosa: str) -> bool:
    """Da chiamare quando cambia ciò che una persona ha verificato o approvato (le tavole di una serie): lo stato torna «in lavorazione», il
    registro dice chi e perché, e chi doveva o aveva approvato è avvisato. Senza, si potrebbe far passare per approvato un disegno
    che nessuno ha visto. Senza commit; vero se lo stato è cambiato."""
    if (await stati(db, ente_id, tipo, [id_]))[id_] not in (CONDIVISA, IN_VERIFICA, APPROVATA):
        return False
    if (o := (await oggetti(db, ente_id, tipo, [id_])).get(id_)) is None:
        return False
    a = (await _blocca(db, ente_id, o)).get(id_)
    if a is None or a.stato not in (CONDIVISA, IN_VERIFICA, APPROVATA):
        return False
    era, persone = a.stato, [x for x in (a.verifica_id, a.approva_id) if x] if a.stato != CONDIVISA else []
    a.verificata_il = None
    _segna(db, a, CAMBIATA, IN_LAVORAZIONE, u, cosa, None)
    await db.flush()
    await accoda(db, ente_id=ente_id, destinatari=persone, tipo="approvazione", titolo=f"{o.titolo}: cambiata, non è più «{NOMI[era]}»",
                 testo=f"{nome(u)}: {cosa}. Va rimandata in verifica.", scheda=NOMI_SCHEDE[tipo],
                 oggetto_id=f"{tipo}:{id_}", autore=u.id)  # fmt: skip
    return True


def _segna(db, a: BimApprovazione, azione: str, nuovo: str, u: User, nota: str | None, persone: str | None) -> None:
    db.add(BimApprovazionePasso(approvazione_id=a.id, azione=azione, da=a.stato, a=nuovo, user_id=u.id, utente=nome(u)[:255], nota=nota, persone=persone,
                                quando=adesso()))  # fmt: skip
    a.stato, a.aggiornato_il = nuovo, adesso()


async def _avvisa(db, ente_id: str, o: Oggetto, a: BimApprovazione, azione: str, u: User, nota: str | None) -> None:
    if azione == "manda":
        chi, titolo = [a.verifica_id or a.approva_id], f"{o.titolo}: da {'verificare' if a.verifica_id else 'approvare'}"
    elif azione == "verificata":
        chi, titolo = [a.approva_id], f"{o.titolo}: verificata, da approvare"
    elif azione in ("approva", "respingi"):
        mandata = await db.scalar(select(BimApprovazionePasso.user_id).where(BimApprovazionePasso.approvazione_id == a.id, BimApprovazionePasso.azione == "manda")
                                  .order_by(BimApprovazionePasso.id.desc()).limit(1))  # fmt: skip
        autore = await db.scalar(select(User.id).where(User.ente_id == ente_id, User.username == o.autore)) if o.autore else None
        chi, titolo = [mandata, autore], f"{o.titolo}: {'approvata' if azione == 'approva' else 'respinta'}"
    else:
        return
    await accoda(db, ente_id=ente_id, destinatari=[c for c in chi if c], tipo="approvazione", titolo=titolo, testo=f"{nome(u)}{f': {nota}' if nota else ''}",
                 scheda=NOMI_SCHEDE[o.tipo], oggetto_id=f"{o.tipo}:{o.id}", autore=u.id)  # fmt: skip


# --- persone, documenti e storico delle segnalazioni --------------------------------------------------------------


async def utente_attivo(db, ente_id: str, id_: str | None) -> User | None:
    return await db.scalar(select(User).where(User.id == id_, User.ente_id == ente_id, User.attivo.is_(True))) if id_ else None


def documento_out(d: BimSegnalazioneDocumento) -> dict[str, Any]:
    return {k: getattr(d, k) for k in ("id", "origine", "nome", "tipo", "dimensione", "creato_da")} | {
        "percorso": d.percorso if d.origine == "archivio" else None, "creato_il": d.creato_il.isoformat()}  # fmt: skip


async def corredo(db, segnalazione_id: str) -> dict[str, Any]:
    """Documenti collegati e storico dei cambiamenti di una segnalazione."""
    documenti = (await db.scalars(select(BimSegnalazioneDocumento).where(
        BimSegnalazioneDocumento.segnalazione_id == segnalazione_id, BimSegnalazioneDocumento.eliminato_il.is_(None))
        .order_by(BimSegnalazioneDocumento.creato_il, BimSegnalazioneDocumento.nome))).all()  # fmt: skip
    passi = (await db.scalars(select(BimSegnalazioneStorico).where(BimSegnalazioneStorico.segnalazione_id == segnalazione_id)
                              .order_by(BimSegnalazioneStorico.id.desc()).limit(500))).all()  # fmt: skip
    return {"documenti": [documento_out(d) for d in documenti],
            "storico": [{k: getattr(x, k) for k in ("campo", "prima", "dopo", "utente")} | {"quando": x.quando.isoformat()} for x in passi]}  # fmt: skip


# --- cronologia ------------------------------------------------------------------------------------------------


def precedenti(versioni: list[BimVersione]) -> dict[str, BimVersione]:
    """Per ogni versione quella con cui si confronta: la più vicina prima, saltando quelle non convertite."""
    fuori: dict[str, BimVersione] = {}
    ultima: dict[str, BimVersione] = {}
    for v in sorted(versioni, key=lambda v: v.numero):
        if v.modello_id in ultima:
            fuori[v.id] = ultima[v.modello_id]
        if v.convertito_il is not None:
            ultima[v.modello_id] = v
    return fuori


# --- storia di un elemento -------------------------------------------------------------------------------------

_CAMPI = ("classe", "tipo", "tipo_predefinito", "nome", "nome_lungo", "descrizione", "codice")
SPOSTAMENTO = 1e-3  # un millimetro


def _uguali(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_uguali(v, b[k]) for k, v in a.items())
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_uguali, a, b))
    return a == b


def modifiche(p: dict, d: dict, piani_p: dict, piani_d: dict) -> list[dict[str, Any]]:
    """I campi diversi fra due versioni di un elemento, con le stesse regole del confronto fra versioni
    (bim/src/server/confronto.js: se cambia uno dei due, anche l'altro; test_bim_flussi.py li prova insieme)."""
    fuori: list[dict[str, Any]] = []

    def nota(campo: str, prima: Any, dopo: Any) -> None:
        if not _uguali(prima, dopo):
            fuori.append({"campo": campo, "prima": prima, "dopo": dopo})

    for c in _CAMPI:
        nota(c, p.get(c), d.get(c))
    nota("piano", piani_p.get(p.get("piano")), piani_d.get(d.get("piano")))
    nota("materiali", sorted(p.get("materiali") or []), sorted(d.get("materiali") or []))
    nota("classificazioni", p.get("classificazioni") or [], d.get("classificazioni") or [])
    a, b = p.get("pset") or {}, d.get("pset") or {}
    for s in sorted(a.keys() | b.keys()):
        x, y = a.get(s) or {}, b.get(s) or {}
        for k in sorted(x.keys() | y.keys()):
            nota(f"pset.{s}.{k}", x.get(k), y.get(k))
    a, b = p.get("quantita") or {}, d.get("quantita") or {}
    for k in sorted(a.keys() | b.keys()):
        nota(f"quantita.{k}", a.get(k), b.get(k))
    a, b = p.get("box"), d.get("box")
    if bool(a) != bool(b) or (a and any(abs(x - y) > SPOSTAMENTO for x, y in zip(a, b, strict=False))):
        fuori.append({"campo": "box", "prima": a, "dopo": b})
    for k in ("volume", "area"):
        a, b = (p.get("geometria") or {}).get(k), (d.get("geometria") or {}).get(k)
        if a is not None and b is not None and abs(a - b) > 1e-3 * max(a, b, 1e-3):
            fuori.append({"campo": f"geometria.{k}", "prima": a, "dopo": b})
    return fuori


def cerca_elemento(indici, percorso, guid: str) -> tuple[dict, dict] | None:
    """(elemento, nomi dei piani) nell'indice di una versione ([indici]: archivio.CacheIndici)."""
    trovato = indici.trova(percorso, guid)
    return (trovato[1], E._piani(trovato[0])) if trovato else None


def storia(trovati: Iterable[tuple[dict[str, Any], tuple[dict, dict] | str | None]]) -> list[dict[str, Any]]:
    """[trovati]: dalla versione più vecchia alla più recente, (versione, elemento con i piani | None se non c'è | motivo per cui la
    versione non si è potuta leggere). Una versione non letta non dice niente: il confronto salta alla prima letta prima di lei."""
    fuori: list[dict[str, Any]] = []
    prima: tuple[dict, dict] | None = None
    da: int | None = None  # numero dell'ultima versione letta
    for versione, x in trovati:
        riga: dict[str, Any] = {"versione": versione, "esito": "", "da_versione": da, "campi": [], "elemento": None}
        fuori.append(riga)
        if isinstance(x, str):
            riga.update(esito="non_letta", motivo=x)
            continue
        if x is not None:
            e, piani = x
            riga["elemento"] = {"id": e.get("id"), "classe": e.get("classe"), "nome": e.get("nome"), "piano": piani.get(e.get("piano"))}
        if da is None:
            riga["esito"] = "presente" if x else "assente"
        elif x is None:
            riga["esito"] = "tolto" if prima else "assente"
        elif prima is None:
            riga["esito"] = "aggiunto"
        else:
            riga["campi"] = modifiche(prima[0], x[0], prima[1], x[1])
            riga["esito"] = "modificato" if riga["campi"] else "invariato"
        prima, da = x, versione["numero"]
    return fuori
