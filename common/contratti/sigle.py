"""Sigla per i contratti compilata da sola (23/12/2026): iniziale del nome e del cognome degli Amministrativi e degli
Attivatori che non ne hanno una.

Se due persone senza sigla hanno le stesse iniziali, o le iniziali sono già di un altro utente, la sigla resta vuota e la
scrive l'amministratore (Amministrazione → Organizzazione → Destinatari delle e-mail, o l'avviso al suo accesso). Una sigla
già scritta non cambia mai: sta nei codici e nelle cartelle dei contratti.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from common.models import User

_TITOLI = {"ing", "arch", "geom", "dott", "dottssa", "dr", "drssa", "avv", "rag", "pi", "prof", "profssa", "sig", "sigra"}
_PARTICELLE = {"de", "di", "da", "del", "della", "dello", "dei", "degli", "delle", "dal", "dalla", "la", "lo", "li", "le", "san", "van", "von"}
RISERVATA = "XX"  # contratti senza operatore


def _parole(testo: str | None) -> list[str]:
    piano = "".join(c for c in unicodedata.normalize("NFKD", testo or "") if not unicodedata.combining(c))
    parole = [re.sub(r"[^A-Za-z]", "", p) for p in re.split(r"[\s,_\-]+", piano)]
    return [p for p in parole if p and p.lower() not in _TITOLI]


def iniziali(nome_completo: str | None, email: str | None = None) -> str | None:
    """Due lettere, nome e cognome. L'ordine («Rossi Mario» o «Mario Rossi») lo dice l'e-mail nome.cognome@ se concorda
    con il nome, poi il cognome scritto in maiuscolo; altrimenti il nome viene per primo."""
    parole = _parole(nome_completo)
    locale = [p for p in re.split(r"[._\-\d]+", (email or "").split("@")[0].lower()) if p]
    if len(locale) >= 2 and len(locale[-1]) > 1:
        nome, cognome = locale[0], locale[-1]
        unito = "".join(parole).lower()
        if not parole or (cognome in unito and (nome in unito if len(nome) > 1 else any(p.lower().startswith(nome) for p in parole))):
            return _due(nome, cognome)
    if len(parole) < 2:
        return None
    maiuscole = [p.isupper() and len(p) > 1 for p in parole]
    if any(maiuscole) and not all(maiuscole):
        return _due(parole[maiuscole.index(False)], parole[maiuscole.index(True)])
    particella = next((p for p in parole[1:-1] if p.lower() in _PARTICELLE), None)
    return _due(parole[0], particella or parole[-1])


def _due(nome: str, cognome: str) -> str | None:
    s = (nome[:1] + cognome[:1]).upper()
    return s if re.fullmatch("[A-Z]{2}", s) and s != RISERVATA else None


async def compila(sessione: AsyncSession, utenti: list[User]) -> dict[str, str]:
    """Scrive la sigla di chi non ce l'ha: {id: sigla} di quelle nuove. Il commit lo fa il chiamante. Senza la colonna
    (migrazione 0121) non fa nulla."""
    if not utenti:
        return {}
    try:
        righe = {i: s for i, s in (await sessione.execute(select(User.id, User.sigla_contratti))).all()}
    except DBAPIError:
        await sessione.rollback()
        return {}
    usate = {s for s in righe.values() if s}
    proposte = {u.id: s for u in utenti if not righe.get(u.id) and (s := iniziali(u.nome_completo, u.email))}
    quante = Counter(proposte.values())
    nuove: dict[str, str] = {}
    for u in utenti:
        s = proposte.get(u.id)
        if s is None or quante[s] > 1 or s in usate:
            continue
        try:
            async with sessione.begin_nested():
                u.sigla_contratti = s
                await sessione.flush()
            nuove[u.id] = s
        except DBAPIError:  # presa nello stesso momento da un altro
            continue
    return nuove
