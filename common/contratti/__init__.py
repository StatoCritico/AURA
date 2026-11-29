"""Area contratti di AURA (progettazione/aura_contratti.md e aura_nocobase.md).

I contratti, gli operatori, i tipi di contratto, le classificazioni e i ruoli sono le tabelle
REALI di NocoBase (common/nocobase/modelli.py). Nel database di AURA restano solo i codici degli
appalti (CCNN), i dati di AURA per contratto (codice degli appalti assegnato alla nascita) e gli
ordini di lavoro (common/contratti/modelli.py, migrazione 0050_aura_contratti_extra.sql).

Sottovoci di «Contratti» (famiglie), ricavate da tipo di contratto e categoria:
  Accordi quadro          tipo AQ;
  Contratti applicativi   tipo CA, oppure con l'accordo quadro (padre_id);
  Servizi professionali   categorie I ed E (D87: la parola «incarichi» non si usa più);
  Affidamenti             tutti gli altri (affidamenti diretti, bandi di gara, senza tipo).
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import and_, false, func, not_, or_

MACRO_AFFIDAMENTO = "affidamento"
MACRO_ACCORDO_QUADRO = "accordo_quadro"
MACRO_APPLICATIVO = "contratto_applicativo"
MACRO_SERVIZIO = "servizio_professionale"
MACRO_TIPI = (MACRO_AFFIDAMENTO, MACRO_ACCORDO_QUADRO, MACRO_APPLICATIVO, MACRO_SERVIZIO)
ETICHETTE_MACRO = {
    MACRO_AFFIDAMENTO: "Affidamenti", MACRO_ACCORDO_QUADRO: "Accordi quadro",
    MACRO_APPLICATIVO: "Contratti applicativi", MACRO_SERVIZIO: "Servizi professionali",
}  # fmt: skip
SIGLA_ACCORDO_QUADRO = "AQ"
SIGLA_APPLICATIVO = "CA"

# schede annidate della scheda singola, per famiglia
SCHEDE_ANNIDATE = {
    MACRO_AFFIDAMENTO: ("ordini_lavoro", "interventi", "ruoli"),
    MACRO_ACCORDO_QUADRO: ("applicativi", "ruoli"),
    MACRO_APPLICATIVO: ("ordini_lavoro", "interventi", "ruoli"),
    MACRO_SERVIZIO: ("ruoli_mappati",),
}


def famiglia(categoria: str | None, sigla_tipo: str | None, padre_id: int | None) -> str:
    """Famiglia (sottovoce) di un contratto."""
    if sigla_tipo == SIGLA_ACCORDO_QUADRO:
        return MACRO_ACCORDO_QUADRO
    if sigla_tipo == SIGLA_APPLICATIVO or padre_id is not None:
        return MACRO_APPLICATIVO
    from common.nocobase.modelli import CATEGORIE_SERVIZI_PROFESSIONALI

    if categoria in CATEGORIE_SERVIZI_PROFESSIONALI:
        return MACRO_SERVIZIO
    return MACRO_AFFIDAMENTO


def condizione_famiglia(macro: str, id_aq: list[int], id_ca: list[int]):
    """Condizione SQL sui contratti di NocoBase per la famiglia (stesse regole di `famiglia`)."""
    from common.nocobase.modelli import CATEGORIE_SERVIZI_PROFESSIONALI, Contratto

    tipo = Contratto.tipo_contratto_id
    # tipo vuoto: in SQL "NULL IN (...)" è sconosciuto, quindi si confronta con un valore che non c'è
    tipo_noto = func.coalesce(tipo, 0)
    e_aq = tipo_noto.in_(id_aq) if id_aq else false()
    e_ca = or_(tipo_noto.in_(id_ca) if id_ca else false(), Contratto.padre_id.is_not(None))
    servizio = Contratto.categoria.in_(CATEGORIE_SERVIZI_PROFESSIONALI)
    if macro == MACRO_ACCORDO_QUADRO:
        return e_aq
    if macro == MACRO_APPLICATIVO:
        return and_(not_(e_aq), e_ca)
    if macro == MACRO_SERVIZIO:
        return and_(servizio, not_(e_aq), not_(e_ca))
    return and_(not_(servizio), not_(e_aq), not_(e_ca))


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
