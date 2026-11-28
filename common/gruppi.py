"""Gruppi di utenti di AURA e permessi sulle voci del menu principale.

Ogni utente fa parte di un solo gruppo. Il gruppo decide:
- quali voci del menu principale l'utente vede e con che permesso (`mostra`: vede la
  pagina in consultazione; `usa`: la usa per intero; `inattivo`: la voce non compare);
- i ruoli interni di atti-pa (REDATTORE, CONTROLLORE, ADMIN...), così il codice ereditato
  continua a funzionare senza modifiche: i ruoli dell'utente si ricopiano dal gruppo.

I sette gruppi predefiniti si creano da soli per ogni ente (`assicura_gruppi`), come le righe
della matrice mancanti (voci nuove aggiunte in seguito). Admin ha sempre tutto con `usa` e
tutti i ruoli; Visitatori ha sempre solo `mostra` e nessun ruolo: chi accede la prima volta
(Active Directory o Keycloak) e non è ancora assegnato finisce in Visitatori.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.models import Gruppo, GruppoVoce, Ruolo, User

MOSTRA = "mostra"
USA = "usa"
INATTIVO = "inattivo"
PERMESSI = (USA, MOSTRA, INATTIVO)
_LIVELLO = {INATTIVO: 0, MOSTRA: 1, USA: 2}

# Chiavi canoniche delle voci del menu principale (COORDINAMENTO_AGENTI.md), nell'ordine
# del menu, con l'etichetta mostrata nella matrice dei permessi
VOCI: dict[str, str] = {
    "home": "Home",
    "patrimonio": "Patrimonio",
    "contratti": "Contratti",
    "atti": "Atti",
    "assistente": "Assistente",
    "manutenzione": "Manutenzione",
    "energia": "Energia",
    "archivi": "Archivi",
    "trasparenza": "Trasparenza",
    "anticorruzione": "Anticorruzione",
    "performance": "Performance",
    "feedback": "Ricerche e feedback",
    "strumenti": "Strumenti",
    "amministrazione": "Amministrazione",
}

ADMIN = "ADMIN"
VISITATORI = "VISITATORI"

# codice -> (nome, ruoli interni predefiniti). Admin e Visitatori sono bloccati; i ruoli
# degli altri sono un punto di partenza modificabile in Amministrazione -> Gruppi.
PREDEFINITI: dict[str, tuple[str, tuple[str, ...]]] = {
    ADMIN: ("Admin", Ruolo.TUTTI),
    "AMMINISTRATIVI": ("Amministrativi", (Ruolo.REDATTORE, Ruolo.TRASPARENZA, Ruolo.ANTICORRUZIONE_REFERENTE,
                                          Ruolo.PERFORMANCE_RESPONSABILE)),
    "RUP": ("RUP", (Ruolo.REDATTORE, Ruolo.CONTROLLORE, Ruolo.ANTICORRUZIONE_REFERENTE)),
    "TECNICI": ("Tecnici", (Ruolo.REDATTORE,)),
    "ENERGIA": ("Energia", (Ruolo.REDATTORE,)),
    "PROVVEDITORE": ("Provveditore", (Ruolo.REDATTORE, Ruolo.CONTROLLORE, Ruolo.GESTORE_MODELLI)),
    VISITATORI: ("Visitatori", ()),
}  # fmt: skip
BLOCCATI = (ADMIN, VISITATORI)


def permesso_bloccato(codice: str) -> str | None:
    """Permesso fisso di tutte le voci per i gruppi bloccati (None: modificabile)."""
    return {ADMIN: USA, VISITATORI: MOSTRA}.get(codice)


def ruoli_bloccati(codice: str) -> list[str] | None:
    if codice == ADMIN:
        return list(Ruolo.TUTTI)
    if codice == VISITATORI:
        return []
    return None


def permesso_iniziale(codice: str) -> str:
    """Permesso con cui nasce una voce: Admin usa, gli altri mostra (poi si personalizza)."""
    return permesso_bloccato(codice) or MOSTRA


def basta(permesso: str | None, livello: str) -> bool:
    """Il permesso posseduto basta per il livello richiesto (usa > mostra > inattivo)."""
    posseduto = _LIVELLO.get(permesso or INATTIVO, 0)
    return posseduto > 0 and posseduto >= _LIVELLO.get(livello, _LIVELLO[USA])


async def assicura_gruppi(sessione: AsyncSession, ente_id: str) -> dict[str, Gruppo]:
    """Crea i gruppi predefiniti e le righe della matrice che mancano; codice -> gruppo.
    Non fa commit: lo fa chi chiama (le modifiche restano nella sessione)."""
    gruppi = {g.codice: g for g in (await sessione.scalars(select(Gruppo).where(Gruppo.ente_id == ente_id))).all()}
    nuovi = False
    for ordine, (codice, (nome, ruoli)) in enumerate(PREDEFINITI.items(), start=1):
        if codice not in gruppi:
            g = Gruppo(ente_id=ente_id, codice=codice, nome=nome, ordine=ordine, ruoli=list(ruoli), predefinito=True)
            sessione.add(g)
            gruppi[codice] = g
            nuovi = True
    if nuovi:
        await sessione.flush()
    ids = {g.id: g for g in gruppi.values()}
    presenti = {
        (v.gruppo_id, v.voce)
        for v in (await sessione.scalars(select(GruppoVoce).where(GruppoVoce.gruppo_id.in_(list(ids))))).all()
    }
    mancanti = [
        GruppoVoce(gruppo_id=g.id, voce=voce, permesso=permesso_iniziale(g.codice))
        for g in gruppi.values()
        for voce in VOCI
        if (g.id, voce) not in presenti
    ]
    if mancanti:
        sessione.add_all(mancanti)
        await sessione.flush()
    return gruppi


async def voci_gruppo(sessione: AsyncSession, gruppo: Gruppo) -> dict[str, str]:
    """Permesso di ogni voce canonica per il gruppo (i bloccati hanno quello fisso)."""
    fisso = permesso_bloccato(gruppo.codice)
    if fisso:
        return {voce: fisso for voce in VOCI}
    righe = {v.voce: v.permesso for v in (await sessione.scalars(
        select(GruppoVoce).where(GruppoVoce.gruppo_id == gruppo.id))).all()}  # fmt: skip
    return {voce: righe.get(voce, MOSTRA) for voce in VOCI}


async def gruppo_effettivo(sessione: AsyncSession, user: User) -> Gruppo:
    """Gruppo dell'utente; senza gruppo (utenti precedenti ad AURA o creati da riga di comando)
    vale Admin per chi ha il ruolo ADMIN, altrimenti Visitatori."""
    gruppi = await assicura_gruppi(sessione, user.ente_id)
    if user.gruppo_id:
        for g in gruppi.values():
            if g.id == user.gruppo_id:
                return g
        g = await sessione.get(Gruppo, user.gruppo_id)
        if g is not None:
            return g
    return gruppi[ADMIN] if Ruolo.ADMIN in (user.ruoli or []) else gruppi[VISITATORI]


async def voci_utente(sessione: AsyncSession, user: User) -> tuple[Gruppo, dict[str, str]]:
    g = await gruppo_effettivo(sessione, user)
    return g, await voci_gruppo(sessione, g)


async def permesso_utente(sessione: AsyncSession, user: User, voce: str) -> str:
    if Ruolo.ADMIN in (user.ruoli or []):
        return USA
    _, voci = await voci_utente(sessione, user)
    return voci.get(voce, INATTIVO)


def assegna(user: User, gruppo: Gruppo) -> None:
    """Mette l'utente nel gruppo e ne ricopia i ruoli interni."""
    user.gruppo_id = gruppo.id
    fissi = ruoli_bloccati(gruppo.codice)
    user.ruoli = fissi if fissi is not None else [r for r in Ruolo.TUTTI if r in (gruppo.ruoli or [])]


async def nuovo_utente_esterno(sessione: AsyncSession, user: User) -> None:
    """Primo accesso con Active Directory o Keycloak: l'utente va in Visitatori."""
    gruppi = await assicura_gruppi(sessione, user.ente_id)
    assegna(user, gruppi[VISITATORI])


async def allinea_ruoli(sessione: AsyncSession, user: User) -> None:
    """A ogni accesso: i ruoli dell'utente assegnato a un gruppo si riallineano al gruppo
    (se l'amministratore ha cambiato i ruoli del gruppo nel frattempo). Gli utenti senza
    gruppo restano come sono (vedi gruppo_effettivo)."""
    if not user.gruppo_id:
        return
    g = await sessione.get(Gruppo, user.gruppo_id)
    if g is not None:
        assegna(user, g)
