"""Completamento delle colonne di testo delle griglie (25/12/2026): i nomi che AURA conosce già.

Per ogni colonna l'elenco da cui proporre (utenti di AURA, persone, operatori economici, comuni, province, strutture); per
tutte, anche i valori già scritti nella stessa colonna. Sono proposte: il testo libero resta valido. Si danno solo a chi può
modificare la tabella (api/src/routers/patrimonio.py)."""

from __future__ import annotations

from collections.abc import Iterable

UTENTI, PERSONE, OPERATORI, COMUNI, PROVINCE, STRUTTURE = "utenti", "persone", "operatori", "comuni", "province", "strutture"

# vale il nome della colonna; (tabella, colonna) quando lo stesso nome dice un'altra cosa
_COLONNE = {
    "utente": UTENTI,
    **dict.fromkeys(("referente", "responsabile", "rup", "sottoscritto_da", "redatta_da"), PERSONE),
    **dict.fromkeys(("ditta", "impresa", "laboratorio", "professionista", "fornitore", "terzo_responsabile", "controparte", "offerente",
                     "aggiudicatario", "proprietario", "costruttore", "distributore", "amministratore", "autore"), OPERATORI),
    "comune": COMUNI,
    "localita": COMUNI,
    "provincia": PROVINCE,
    **dict.fromkeys(("unita", "struttura"), STRUTTURE),
}  # fmt: skip
_PRECISE = {("pi_gruppo", "nome"): PERSONE, ("mt_referenti", "nome"): PERSONE, ("comuni", "denominazione"): None, ("comuni", "provincia"): PROVINCE}

MASSIMO = 30
LUNGHEZZA_MASSIMA = 200  # oltre questa lunghezza un valore è un testo, non un nome da riproporre


def elenco_di(tabella: str, campo: str) -> str | None:
    return _PRECISE.get((tabella, campo), _COLONNE.get(campo))


def unisci(testo: str, *gruppi: Iterable[str | None]) -> list[str]:
    """Le voci senza doppioni (maiuscole a parte), prima quelle che iniziano con [testo]; al massimo MASSIMO."""
    viste: dict[str, str] = {}
    for g in gruppi:
        for v in g:
            v = (v or "").strip()
            if v and len(v) <= LUNGHEZZA_MASSIMA:
                viste.setdefault(v.casefold(), v)
    t = testo.strip().casefold()
    return [v for k, v in sorted(viste.items(), key=lambda x: (not x[0].startswith(t), x[0]))][:MASSIMO]
