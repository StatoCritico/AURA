"""AURA – destinatari delle e-mail per tipo (Amministrazione → Organizzazione → «Destinatari delle e-mail»,
20/12/2026, migrazione 0122).

Alcuni avvisi che AURA manda per e-mail non vanno a un gruppo intero ma a utenti scelti
dall'amministratore, tipo per tipo (tabella `email_destinatari`: ente, tipo, utente). Il primo tipo è
**«Attivatori»**: chi riceve l'avviso che un affidamento del modulo RUP è pronto e lo attiva come contratto
(Contratti → Nuovi affidamenti). Per aggiungere un tipo basta una voce in [TIPI_EMAIL].

Finché per un tipo non è scelto nessuno, vale il [ripiego] del tipo (per gli Attivatori: gli utenti attivi del
gruppo Amministrativi), così un'installazione nuova non perde gli avvisi.

Un tipo può limitare la scelta a un gruppo (`solo_gruppo`, 20/12/2026: gli Attivatori si scelgono solo fra gli
Amministrativi): l'elenco della scheda mostra solo quel gruppo, il salvataggio rifiuta gli altri e chi ha cambiato
gruppo dopo la scelta non riceve più (se non resta nessuno, vale il ripiego).
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Column, DateTime, String, Table, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.models import Base, Gruppo, User, nuovo_id


@dataclass(frozen=True)
class TipoEmail:
    codice: str
    nome: str
    descrizione: str
    ripiego_gruppo: str | None = None  # codice del gruppo che riceve se non è scelto nessuno
    solo_gruppo: str | None = None  # codice del gruppo fra i cui utenti si sceglie (None: tutti gli utenti)


ATTIVATORI = "attivatori"
TIPI_EMAIL: dict[str, TipoEmail] = {
    ATTIVATORI: TipoEmail(
        ATTIVATORI, "Attivatori",
        "Ricevono l'avviso che un affidamento preparato da un RUP (Contratti → Nuovi affidamenti) è completo e lo "
        "attivano come contratto: titolo, CPV, CCNL, creazione.",
        ripiego_gruppo="AMMINISTRATIVI", solo_gruppo="AMMINISTRATIVI"),
    # 21/12/2026: Prev. incendi, rinnovi periodici di conformità antincendio in scadenza (worker, ogni lunedì)
    "scadenze_antincendio": TipoEmail(
        "scadenze_antincendio", "Scadenze antincendio",
        "Ricevono ogni lunedì l'elenco dei rinnovi periodici di conformità antincendio (D.P.R. 151/2011, art. 5) "
        "scaduti o in scadenza nei prossimi 180 giorni (Prev. incendi → Scadenze).",
        ripiego_gruppo="TECNICI"),
    # 23/12/2026: Affitti, scadenze di contratti, garanzie, imposte, rate da pagare, condomini e aste (worker, ogni lunedì)
    "scadenze_affitti": TipoEmail(
        "scadenze_affitti", "Scadenze degli affitti",
        "Ricevono ogni lunedì le scadenze di locazioni, spese condominiali e aste passate o entro 90 giorni (Affitti → "
        "Scadenze). L'e-mail contiene i nomi dei conduttori: finché non si sceglie nessuno va al gruppo Patrimonio.",
        ripiego_gruppo="PATRIMONIO"),
    # 22/12/2026: Trasparenza → Obblighi e Contratti pubblicati (worker, ogni lunedì)
    "scadenze_trasparenza": TipoEmail(
        "scadenze_trasparenza", "Scadenze della trasparenza",
        "Ricevono ogni lunedì gli obblighi di pubblicazione scaduti, in scadenza o con la pagina vuota o non "
        "raggiungibile, e il numero dei contratti di AURA che non risultano pubblicati (Trasparenza → Obblighi).",
        ripiego_gruppo="AMMINISTRATIVI"),
    # 31/12/2026: scadenzario unico (worker/src/scadenzario.py), solo se l'e-mail unica è accesa
    "scadenze_da_assegnare": TipoEmail(
        "scadenze_da_assegnare", "Scadenze senza responsabile",
        "Con l'e-mail unica del lunedì accesa (AURA-Home → Scadenzario → Impostazioni) ricevono anche le scadenze passate o entro 30 giorni che "
        "non hanno ancora un responsabile, fra quelle che possono vedere.",
        ripiego_gruppo="ADMIN"),
    # 22/12/2026: controllo periodico del modello di IA interno (worker/src/modello_ia.py)
    "modello_fermo": TipoEmail(
        "modello_fermo", "Modello di IA fermo",
        "Ricevono un avviso quando il modello di IA interno non risponde da più di 60 minuti, una volta al giorno finché "
        "il guasto dura, e quando torna a rispondere.",
        ripiego_gruppo="ADMIN"),
    # 24/12/2026: versioni nuove della libreria di That Open (worker/src/bim_aggiornamenti.py, ogni lunedì)
    "aggiornamenti_bim": TipoEmail(
        "aggiornamenti_bim", "Aggiornamenti della libreria BIM",
        "Ricevono il lunedì un avviso, solo se per la libreria della voce BIM c'è una versione più nuova di quella "
        "installata (BIM → Configurazione → Aggiornamenti). L'aggiornamento non è automatico.",
        ripiego_gruppo="ADMIN"),
    # 23/12/2026: Contabilità → Liquidazione, invio delle fatture firmate dal RUP
    "liquidazioni": TipoEmail(
        "liquidazioni", "Liquidazioni",
        "Gli Amministrativi che liquidano: ricevono dal RUP le fatture firmate e solo loro hanno la pagina Contabilità → "
        "Liquidazione → Da liquidare, dove le scaricano e le segnano liquidate.",
        ripiego_gruppo="AMMINISTRATIVI", solo_gruppo="AMMINISTRATIVI"),
    # 23/12/2026: Contabilità → Prezzari → Aggiornamenti (worker/src/prezzari_fonti.py)
    "prezzari": TipoEmail(
        "prezzari", "Prezzari regionali",
        "Ricevono l'avviso quando esce o viene corretto un prezzario regionale fra quelli controllati, e quando un sito non si "
        "legge da una settimana (Contabilità → Prezzari → Aggiornamenti).",
        ripiego_gruppo="TECNICI"),
}  # fmt: skip


# tabella senza modello ORM proprio (Core): poche righe, si legge e si riscrive per tipo
_TABELLA = Table(
    "email_destinatari", Base.metadata,
    Column("id", String(36), primary_key=True),
    Column("ente_id", String(36), nullable=False),
    Column("tipo", String(40), nullable=False),
    Column("user_id", String(36), nullable=False),
    Column("created_at", DateTime, server_default=func.now()),
)  # fmt: skip


async def scelti(sessione: AsyncSession, ente_id: str, tipo: str) -> list[str]:
    """Gli id degli utenti scelti per il tipo (vuoto se nessuno: vale il ripiego)."""
    q = select(_TABELLA.c.user_id).where(_TABELLA.c.ente_id == ente_id, _TABELLA.c.tipo == tipo)
    return list(await sessione.scalars(q))


async def imposta(sessione: AsyncSession, ente_id: str, tipo: str, utenti: list[str]) -> None:
    """Sostituisce gli utenti scelti per il tipo."""
    if tipo not in TIPI_EMAIL:
        raise ValueError(f"Tipo di e-mail sconosciuto: {tipo}")
    await sessione.execute(delete(_TABELLA).where(_TABELLA.c.ente_id == ente_id, _TABELLA.c.tipo == tipo))
    for u in dict.fromkeys(utenti):
        await sessione.execute(_TABELLA.insert().values(id=nuovo_id(), ente_id=ente_id, tipo=tipo, user_id=u))


async def _gruppo_id(sessione: AsyncSession, ente_id: str, codice: str | None) -> str | None:
    if codice is None:
        return None
    return await sessione.scalar(select(Gruppo.id).where(Gruppo.ente_id == ente_id, Gruppo.codice == codice))


async def nome_gruppo(sessione: AsyncSession, ente_id: str, codice: str | None) -> str | None:
    """Nome del gruppo `codice` dell'ente (il codice se il gruppo non c'è)."""
    if codice is None:
        return None
    nome = await sessione.scalar(select(Gruppo.nome).where(Gruppo.ente_id == ente_id, Gruppo.codice == codice))
    return nome or codice


async def candidati(sessione: AsyncSession, ente_id: str, tipo: str) -> list[User] | None:
    """Gli utenti attivi fra cui si scelgono i destinatari del tipo; None se il tipo non limita la scelta
    (tutti gli utenti dell'ente). Vuoto se il gruppo del tipo non c'è."""
    t = TIPI_EMAIL.get(tipo)
    if t is None or t.solo_gruppo is None:
        return None
    gid = await _gruppo_id(sessione, ente_id, t.solo_gruppo)
    if gid is None:
        return []
    q = select(User).where(User.ente_id == ente_id, User.attivo.is_(True), User.gruppo_id == gid)
    return list(await sessione.scalars(q.order_by(User.nome_completo, User.username)))


async def destinatari(sessione: AsyncSession, ente_id: str, tipo: str) -> list[User]:
    """Gli utenti attivi che ricevono le e-mail del tipo: quelli scelti (del gruppo del tipo, se lo limita) o,
    se non ce ne sono, quelli del gruppo di ripiego."""
    t = TIPI_EMAIL.get(tipo)
    ids = await scelti(sessione, ente_id, tipo)
    base = select(User).where(User.ente_id == ente_id, User.attivo.is_(True))
    if ids:
        q = base.where(User.id.in_(ids))
        if t is not None and t.solo_gruppo is not None:
            gid = await _gruppo_id(sessione, ente_id, t.solo_gruppo)
            q = q.where(User.gruppo_id == gid) if gid is not None else None
        if q is not None:
            trovati = list(await sessione.scalars(q.order_by(User.nome_completo, User.username)))
            if trovati:
                return trovati
    if t is None or t.ripiego_gruppo is None:
        return []
    gid = await _gruppo_id(sessione, ente_id, t.ripiego_gruppo)
    if gid is None:
        return []
    q = base.where(User.gruppo_id == gid)
    return list(await sessione.scalars(q.order_by(User.nome_completo, User.username)))
