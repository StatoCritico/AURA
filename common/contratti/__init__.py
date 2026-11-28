"""Area contratti di AURA (progettazione/aura_contratti.md).

Tabelle di riferimento (tipi di contratto, codici degli appalti, tipi di ruolo, classificazione
degli interventi, categorie), operatori economici, contratti con le schede annidate (contratti
applicativi di un accordo quadro, ordini di lavoro, ruoli). I modelli ORM sono in
`common/contratti/modelli.py`, allineati alle migrazioni 0050-0059 di deploy/k8s/sql/;
l'importazione dei CSV (operatori dall'app, tabelle esportate da NocoBase dallo script di
manutenzione) in `common/contratti/importazione.py`.
"""

from __future__ import annotations

from datetime import date

# Famiglia del tipo di contratto: decide in quale sottovoce di "Contratti" compare
# (Affidamenti, Accordi quadro, Contratti applicativi, Incarichi professionali) e quali schede
# annidate ha.
MACRO_AFFIDAMENTO = "affidamento"
MACRO_ACCORDO_QUADRO = "accordo_quadro"
MACRO_APPLICATIVO = "contratto_applicativo"
MACRO_INCARICO = "incarico_professionale"
MACRO_TIPI = (MACRO_AFFIDAMENTO, MACRO_ACCORDO_QUADRO, MACRO_APPLICATIVO, MACRO_INCARICO)

# schede annidate della scheda singola, per famiglia
SCHEDE_ANNIDATE = {
    MACRO_AFFIDAMENTO: ("ordini_lavoro", "ruoli"),
    MACRO_ACCORDO_QUADRO: ("applicativi", "ruoli"),
    MACRO_APPLICATIVO: ("ordini_lavoro", "ruoli"),
    MACRO_INCARICO: ("ruoli_mappati",),
}


def codice_vigente(codici, giorno: date | None):
    """Il codice degli appalti vigente in [giorno] tra [codici] (oggetti con vigenza_inizio,
    vigenza_fine e ccnn): quello con l'inizio più recente non successivo al giorno e non
    ancora finito. None se il giorno precede tutti i codici (o manca)."""
    if giorno is None:
        return None
    candidati = [
        c for c in codici
        if c.vigenza_inizio is not None and c.vigenza_inizio <= giorno
        and (c.vigenza_fine is None or c.vigenza_fine >= giorno)
    ]  # fmt: skip
    if not candidati:
        return None
    return max(candidati, key=lambda c: (c.vigenza_inizio, c.ccnn))
