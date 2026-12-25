"""Referenti delle sedi e richieste di sottoscrizione (indicazione dell'utente, 25/12/2026).

`mt_referenti`: chi firma o decide per una sede o un padiglione, con il suo indirizzo. Per chi classifica i locali medici si può
programmare la richiesta: alla data indicata il worker manda un'e-mail con il modulo da firmare (PDF) e l'elenco delle planimetrie,
allegate se sono in PDF, poi la ripete ogni N mesi, con al più due solleciti. Senza la data non parte niente.

`mt_sottoscrizioni`: ogni richiesta, con invio, solleciti e firma. Quando si scrive «Sottoscritta il» con il protocollo, le
planimetrie che da allora non sono cambiate risultano sottoscritte."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, SmallInteger, String, select
from sqlalchemy.orm import Mapped, mapped_column

from common import posta
from common.manutenzione.base import InSede, RegolaViolata, Tabella, aggiungi_mesi, data, unito
from common.manutenzione.eventi import controlla_padre, mesi_positivi, non_futura, valida
from common.manutenzione.locali_medici import PLANIMETRIA, DocumentoLocali
from common.nocobase.modelli import BaseNocobase, Padiglione, Sede, _fk, _i, _id, _Sistema

SCHEDA = "manutenzione.referenti"
LOCALI = "classificazione dei locali medici"
RUOLI = (LOCALI, "responsabile della struttura", "team locale legionella (TLL)", "altro")
DA_INVIARE, INVIATA, SOTTOSCRITTA, ERRORE, ANNULLATA = "da inviare", "inviata", "sottoscritta", "non inviata", "annullata"
STATI = (DA_INVIARE, INVIATA, SOTTOSCRITTA, ERRORE, ANNULLATA)
MAX_SOLLECITI, SOLLECITO_GIORNI = 2, 15


class Referente(_Sistema, InSede, BaseNocobase):
    __tablename__ = "mt_referenti"

    id: Mapped[int] = _id()
    ruolo: Mapped[str] = mapped_column(String(50), default=LOCALI, info=_i("Ruolo", tipo="scelta", opzioni=list(RUOLI)))
    nome: Mapped[str] = mapped_column(String(100), info=_i("Nome e cognome"))
    qualifica: Mapped[str | None] = mapped_column(String(100), info=_i("Qualifica", aiuto="Es. direttore medico di presidio"))
    reparto: Mapped[str | None] = mapped_column(String(100), info=_i("Reparto", aiuto="Solo se firma per un reparto: come scritto nelle planimetrie"))
    email: Mapped[str | None] = mapped_column(String(150), info=_i("E-mail"))
    telefono: Mapped[str | None] = mapped_column(String(40), info=_i("Telefono"))
    attivo: Mapped[bool] = mapped_column(Boolean, default=True, info=_i("Attivo"))
    prossima_richiesta: Mapped[date | None] = mapped_column(Date, info=_i(
        "Prossima richiesta il", aiuto="Solo per i locali medici: alla data AURA manda l'e-mail con le planimetrie da sottoscrivere. Vuota: nessun invio"))
    ogni_mesi: Mapped[int | None] = mapped_column(SmallInteger, default=12, info=_i("Ripeti ogni (mesi)", aiuto="Dopo l'invio la data avanza da sola; vuoto: una volta sola"))
    ultima_richiesta: Mapped[date | None] = mapped_column(Date, info=_i("Ultima richiesta", sola_lettura=True))


class Sottoscrizione(_Sistema, InSede, BaseNocobase):
    __tablename__ = "mt_sottoscrizioni"

    id: Mapped[int] = _id()
    referente_id: Mapped[int] = _fk("mt_referenti", "Referente", nullable=False)
    programmata_il: Mapped[date] = mapped_column(Date, info=_i("Da inviare il", aiuto="Per mandarla subito: oggi"))
    stato: Mapped[str] = mapped_column(String(20), default=DA_INVIARE, info=_i("Stato", tipo="scelta", opzioni=list(STATI)))
    inviata_il: Mapped[datetime | None] = mapped_column(DateTime, info=_i("Inviata il", sola_lettura=True))
    destinatario: Mapped[str | None] = mapped_column(String(150), info=_i("Inviata a", sola_lettura=True))
    n_planimetrie: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Planimetrie", sola_lettura=True))
    solleciti: Mapped[int] = mapped_column(SmallInteger, default=0, info=_i("Solleciti", sola_lettura=True))
    sollecito_il: Mapped[date | None] = mapped_column(Date, info=_i("Prossimo sollecito", sola_lettura=True, aiuto=f"Ogni {SOLLECITO_GIORNI} giorni, al più {MAX_SOLLECITI}"))
    sottoscritta_il: Mapped[date | None] = mapped_column(Date, info=_i("Sottoscritta il"))
    protocollo: Mapped[str | None] = mapped_column(String(100), info=_i("Protocollo", aiuto="Del documento firmato: va scritto con la data"))
    confermati: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Planimetrie sottoscritte", sola_lettura=True))
    errore: Mapped[str | None] = mapped_column(String(255), info=_i("Motivo", sola_lettura=True))


# ------------------------------------------------------------------ regole

async def _padiglione_della_sede(sessione, u: dict[str, Any]) -> None:
    if u["padiglione_id"]:
        p = await sessione.get(Padiglione, int(u["padiglione_id"]))
        if p is None or p.sede_id != u["sede_id"]:
            raise RegolaViolata("Il padiglione è di un'altra sede")


async def prepara_referente(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    if valori.get("email"):
        valori["email"] = valori["email"].strip()
        if not posta.indirizzo_valido(valori["email"]):
            raise RegolaViolata("L'e-mail non è valida")
    mesi_positivi(valori, "ogni_mesi")
    u = unito(valori, attuale, "sede_id", "padiglione_id", "ruolo", "email", "prossima_richiesta")
    await _padiglione_della_sede(sessione, u)
    if u["prossima_richiesta"]:
        if (u["ruolo"] or LOCALI) != LOCALI:
            raise RegolaViolata("La richiesta programmata vale solo per la classificazione dei locali medici")
        if not u["email"]:
            raise RegolaViolata("Per programmare la richiesta serve l'e-mail del referente")
    return valori


async def prepara_sottoscrizione(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    r = await controlla_padre(sessione, valori, attuale, "referente_id", Referente, "Referente")
    if r is not None:
        if r.ruolo != LOCALI:
            raise RegolaViolata("Il referente non classifica i locali medici")
        valori.update(sede_id=r.sede_id, padiglione_id=r.padiglione_id)
    non_futura(valori, "sottoscritta_il", "Sottoscritta il")
    u = unito(valori, attuale, "stato", "sottoscritta_il", "protocollo", "inviata_il")
    if valori.get("sottoscritta_il"):
        if not u["protocollo"]:
            raise RegolaViolata("Scrivi anche il protocollo del documento firmato")
        if u["inviata_il"] and data(valori["sottoscritta_il"]) < data(u["inviata_il"]):
            raise RegolaViolata("La firma è prima dell'invio")
        valori.update(stato=SOTTOSCRITTA, sollecito_il=None)
    elif valori.get("stato") == SOTTOSCRITTA and not u["sottoscritta_il"]:
        raise RegolaViolata("Scrivi quando è stata sottoscritta, con il protocollo")
    elif valori.get("stato") == DA_INVIARE:
        valori["errore"] = None
    elif valori.get("stato") == INVIATA and (attuale is None or attuale.inviata_il is None):
        raise RegolaViolata("«Inviata» lo scrive AURA dopo l'invio")
    return valori


def planimetrie(r: Referente):
    """Le planimetrie in vigore che il referente sottoscrive: sede, padiglione e reparto."""
    m = DocumentoLocali
    q = select(m).where(m.sede_id == r.sede_id, valida(m), m.tipo == PLANIMETRIA, m.superato.is_(False))
    if r.padiglione_id:
        q = q.where(m.padiglione_id == r.padiglione_id)
    if r.reparto:
        q = q.where(m.reparto == r.reparto)
    return q.order_by(m.reparto, m.riferimento, m.id)


async def dopo_sottoscrizione(sessione, o: Sottoscrizione) -> None:
    """Alla firma: sottoscritte le planimetrie che dopo l'invio non sono cambiate."""
    if o.stato != SOTTOSCRITTA or o.confermati is not None or o.inviata_il is None:
        return
    r = await sessione.get(Referente, o.referente_id)
    n = 0
    for x in (await sessione.scalars(planimetrie(r))).all():
        if (x.modificato_il or x.creato_il) <= o.inviata_il:
            x.sottoscritto_da, x.sottoscritto_il, x.protocollo = r.nome[:100], o.sottoscritta_il, o.protocollo[:100]
            x.modificato_da = o.modificato_da
            n += 1
    o.confermati = n
    await sessione.flush()


TABELLE = [
    Tabella("mt_referenti", Referente, SCHEDA, "locali_medici", "Referenti", lambda o: f"{o.nome} – {o.ruolo}"[:120], ordine="sede_id", prepara=prepara_referente),
    Tabella("mt_sottoscrizioni", Sottoscrizione, SCHEDA, "locali_medici", "Richieste di sottoscrizione", lambda o: f"richiesta del {data(o.programmata_il):%d/%m/%Y} – {o.stato}",
            ordine="programmata_il", decrescente=True, prepara=prepara_sottoscrizione, dopo=dopo_sottoscrizione),
]  # fmt: skip


# ------------------------------------------------------------------ invio (worker)

async def programma(sessione, oggi: date) -> int:
    """Apre le richieste dei referenti la cui data è arrivata e sposta la data avanti."""
    n = 0
    q = select(Referente).where(valida(Referente), Referente.attivo.is_(True), Referente.ruolo == LOCALI, Referente.prossima_richiesta <= oggi)
    for r in (await sessione.scalars(q)).all():
        aperta = await sessione.scalar(select(Sottoscrizione.id).where(
            Sottoscrizione.referente_id == r.id, valida(Sottoscrizione), Sottoscrizione.stato.in_((DA_INVIARE, INVIATA))).limit(1))  # fmt: skip
        if aperta is None:  # con una richiesta ancora senza risposta bastano i solleciti
            sessione.add(Sottoscrizione(referente_id=r.id, sede_id=r.sede_id, padiglione_id=r.padiglione_id, programmata_il=oggi, origine="aura"))
            n += 1
        prossima = r.prossima_richiesta
        while prossima is not None and prossima <= oggi:
            prossima = aggiungi_mesi(prossima, r.ogni_mesi) if r.ogni_mesi else None
        r.prossima_richiesta = prossima
    await sessione.flush()
    return n


async def da_spedire(sessione, oggi: date) -> list[Sottoscrizione]:
    """Prime richieste e solleciti dovuti oggi."""
    s = Sottoscrizione
    q = select(s).where(valida(s), ((s.stato == DA_INVIARE) & (s.programmata_il <= oggi))
                        | ((s.stato == INVIATA) & (s.sollecito_il <= oggi) & (s.solleciti < MAX_SOLLECITI)))  # fmt: skip
    return list((await sessione.scalars(q.order_by(s.id))).all())


def messaggio(r: Referente, sede: str, n: int, allegate: int, sollecito: bool) -> tuple[str, str]:
    oggetto = f"{'Sollecito: ' if sollecito else ''}classificazione dei locali medici da sottoscrivere – {sede}"
    corpo = [f"Gentile {r.nome},", "",
             f"l'ufficio tecnico chiede la sua sottoscrizione per la classificazione dei locali a uso medico di {sede}"
             + (f", reparto {r.reparto}" if r.reparto else "") + ".",
             "Il gruppo di ogni locale (norma CEI 64-8, sezione 710) lo stabilisce il personale medico: da qui dipendono la sicurezza "
             "elettrica del locale e le verifiche dell'impianto.", "",
             "I gruppi sono indicati nelle planimetrie: " + ("una" if n == 1 else str(n)) + ", elencate nel modulo allegato."
             + (" Le trova allegate a questa e-mail." if allegate == n else
                f" {'Una è allegata' if allegate == 1 else f'{allegate} sono allegate'} a questa e-mail; per vedere le altre risponda a questa e-mail." if allegate else
                " Per vederle risponda a questa e-mail."),
             "Se la classificazione è giusta firmi il modulo e lo rimandi rispondendo a questa e-mail; altrimenti scriva le correzioni."]  # fmt: skip
    if sollecito:
        corpo[2:2] = ["non abbiamo ancora ricevuto il modulo firmato che le avevamo mandato: lo alleghiamo di nuovo.", ""]
    return oggetto[:200], "\n".join([*corpo, "", "Messaggio inviato da AURA per conto dell'ufficio tecnico."])


def pagina(sede: str, r: Referente, righe: list[DocumentoLocali], ente: str, oggi: date) -> str:
    """Il modulo da firmare, in HTML (il convertitore ne fa un PDF)."""
    from common.relazioni import html_relazione

    tabella = [[x.riferimento or f"n. {x.id}", x.reparto or "", f"{x.data:%d/%m/%Y}", x.ditta or ""] for x in righe]
    return html_relazione(f"Classificazione dei locali a uso medico – {sede}", f"{ente} – {oggi:%d/%m/%Y}", [
        {"titolo": "Planimetrie", "testo": "I gruppi indicati nelle planimetrie seguono la norma CEI 64-8, sezione 710: 0, nessuna parte applicata; 1, parti "
         "applicate esterne o invasive fuori dai casi del gruppo 2; 2, interventi, zona cardiaca, trattamenti vitali.",
         "tabelle": [{"titolo": "", "intestazioni": ["Tavola", "Reparto o piano", "Data", "Redatta da"], "righe": tabella}]},
        {"titolo": "Sottoscrizione", "testo": "Confermo i gruppi dei locali indicati nelle planimetrie elencate.\n\n"
         f"{r.nome}{', ' + r.qualifica if r.qualifica else ''}\n\nData ____________________    Firma ________________________________"},
    ])  # fmt: skip


async def file_pdf(sessione, righe: list[DocumentoLocali], massimo: int = 10_000_000) -> dict[int, tuple[str, Any]]:
    """{riga: (nome, percorso)} delle planimetrie con un PDF che il server vede, finché stanno in un'e-mail. I DWG non si mandano."""
    from common.manutenzione import archivio, documenti

    trovati: dict[int, tuple[str, Any]] = {}
    collegati = await documenti.delle_righe(sessione, {"mt_locali_medici": [x.id for x in righe]})
    for x in righe:
        d = next((d for d in collegati.get(("mt_locali_medici", x.id), []) if d.nome.lower().endswith(".pdf") and d.byte <= massimo), None)
        if d is None:
            continue
        try:
            file = archivio.file_salvato(d.percorso)
            if not file.is_file():
                continue
        except (ValueError, OSError):
            continue
        trovati[x.id] = (d.nome, file)
        massimo -= d.byte
    return trovati


async def nome_sede(sessione, r: Referente) -> str:
    s = await sessione.get(Sede, r.sede_id)
    p = await sessione.get(Padiglione, r.padiglione_id) if r.padiglione_id else None
    return f"{s.codice} – {s.denominazione}" + (f", padiglione {p.codice} {p.nome or ''}".rstrip() if p else "")


def spedita(o: Sottoscrizione, r: Referente, adesso: datetime, n: int) -> None:
    if o.stato == INVIATA:
        o.solleciti = (o.solleciti or 0) + 1
    o.stato, o.inviata_il, o.destinatario, o.n_planimetrie, o.errore = INVIATA, adesso, r.email, n, None
    o.sollecito_il = adesso.date() + timedelta(days=SOLLECITO_GIORNI) if o.solleciti < MAX_SOLLECITI else None
    r.ultima_richiesta = adesso.date()
