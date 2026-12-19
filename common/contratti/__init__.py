"""Area contratti di AURA (progettazione/aura_contratti.md e aura_nocobase.md).

I contratti, gli operatori, i tipi di contratto, le classificazioni e i ruoli sono le tabelle
REALI di NocoBase (common/nocobase/modelli.py). Nel database di AURA restano solo i codici degli
appalti (CCNN), i dati di AURA per contratto (codice degli appalti assegnato alla nascita) e gli
ordini di lavoro (common/contratti/modelli.py, migrazione 0050_aura_contratti_extra.sql).

Famiglie dei contratti, ricavate da tipo di contratto e categoria (in quest'ordine: vale la prima):
  Accordi quadro          tipo AQ;
  Contratti applicativi   tipo CA, oppure con l'accordo quadro (padre_id);
  Gare                    tipo BG (bando di gara), oppure codice AAGNN (es. 27G01, migrazione 0109);
  Global                  tipo global service (sigla GS, creato dalla migrazione 0109), oppure
                          codice GSNN (es. GS04);
  Servizi professionali   categorie I ed E (D87: la parola «incarichi» non si usa più);
  Affidamenti             tutti gli altri (affidamenti diretti, altri tipi, senza tipo).

Sottovoci di Contratti nel menu (18/12/2026), nell'ordine: Diretti (= Affidamenti + Servizi
professionali, `macro=diretto`), Accordi quadro, Contratti applicativi, Gare, Global. I nomi
`affidamento` e `servizio_professionale` restano validi nei filtri e nelle classificazioni dei modelli.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import and_, false, func, not_, or_

MACRO_AFFIDAMENTO = "affidamento"
MACRO_ACCORDO_QUADRO = "accordo_quadro"
MACRO_APPLICATIVO = "contratto_applicativo"
MACRO_SERVIZIO = "servizio_professionale"
MACRO_GARA = "gara"
MACRO_GLOBAL = "global"
# famiglia del menu che unisce affidamenti e servizi professionali (sottovoce «Diretti»)
MACRO_DIRETTO = "diretto"
FAMIGLIE_DIRETTE = (MACRO_AFFIDAMENTO, MACRO_SERVIZIO)
# famiglie di un singolo contratto (risultato di `famiglia`)
MACRO_TIPI = (MACRO_AFFIDAMENTO, MACRO_ACCORDO_QUADRO, MACRO_APPLICATIVO, MACRO_SERVIZIO, MACRO_GARA, MACRO_GLOBAL)
# valori ammessi nel filtro `macro` (anche più d'uno, in OR) e sottovoci del menu, nell'ordine
MACRO_FILTRI = (MACRO_DIRETTO, *MACRO_TIPI)
SOTTOVOCI_CONTRATTI = (MACRO_DIRETTO, MACRO_ACCORDO_QUADRO, MACRO_APPLICATIVO, MACRO_GARA, MACRO_GLOBAL)
ETICHETTE_MACRO = {
    MACRO_AFFIDAMENTO: "Affidamenti", MACRO_ACCORDO_QUADRO: "Accordi quadro",
    MACRO_APPLICATIVO: "Contratti applicativi", MACRO_SERVIZIO: "Servizi professionali",
    MACRO_GARA: "Gare", MACRO_GLOBAL: "Global", MACRO_DIRETTO: "Diretti",
}  # fmt: skip
SIGLA_ACCORDO_QUADRO = "AQ"
SIGLA_APPLICATIVO = "CA"
SIGLA_GARA = "BG"
# global service: tipo GS «Global service» creato dalla migrazione 0109 (18/12/2026, decisione
# dell'utente: AURA unica interfaccia dell'archivio). Si riconosce dalla sigla, maiuscole o minuscole,
# o dal codice GSNN. GL non è più un sinonimo (decisione dell'utente del 18/12, 12:35).
SIGLE_GLOBAL = ("GS",)


def macro_tipo(sigla: str | None) -> str | None:
    """Famiglia decisa dal solo tipo di contratto (AQ, CA, gara, global), o None."""
    s = (sigla or "").strip().upper()
    if s == SIGLA_ACCORDO_QUADRO:
        return MACRO_ACCORDO_QUADRO
    if s == SIGLA_APPLICATIVO:
        return MACRO_APPLICATIVO
    if s == SIGLA_GARA:
        return MACRO_GARA
    if s in SIGLE_GLOBAL:
        return MACRO_GLOBAL
    return None


# schede annidate della scheda singola, per famiglia. Dal 19/12/2026 (decisione dell'utente: «gli OdL ci
# sono dappertutto [...] gli interventi sono superati, diventano OdL per tutti») gli ordini di lavoro
# sono in tutte le famiglie tranne gli accordi quadro (che li danno nei contratti applicativi) e i
# servizi professionali («i servizi professionali non hanno gli OdL, hanno i ruoli», decisione
# dell'utente del 19/12/2026, 00:45), e la scheda Interventi non c'è più. Gare e global service si
# eseguono come gli affidamenti; se sono di servizi professionali (categorie I ed E) hanno solo i ruoli
# mappati come quelli: vedi `schede_annidate` e `ha_ordini`.
SCHEDE_ANNIDATE = {
    MACRO_AFFIDAMENTO: ("ordini_lavoro", "ruoli"),
    MACRO_ACCORDO_QUADRO: ("applicativi", "ruoli"),
    MACRO_APPLICATIVO: ("ordini_lavoro", "ruoli"),
    MACRO_SERVIZIO: ("ruoli_mappati",),
    MACRO_GARA: ("ordini_lavoro", "ruoli"),
    MACRO_GLOBAL: ("ordini_lavoro", "ruoli"),
}
# famiglie con gli ordini di lavoro (tutte tranne accordi quadro e servizi professionali; per gare e
# global service conta anche la categoria: vedi `ha_ordini`)
MACRO_CON_ORDINI = (MACRO_AFFIDAMENTO, MACRO_APPLICATIVO, MACRO_GARA, MACRO_GLOBAL)


def servizio_professionale(macro: str, categoria: str | None) -> bool:
    """Contratto di servizi professionali (ruoli mappati): la famiglia, o una gara o un global
    service di categoria I o E."""
    from common.nocobase.modelli import CATEGORIE_SERVIZI_PROFESSIONALI

    return macro == MACRO_SERVIZIO or (macro in (MACRO_GARA, MACRO_GLOBAL) and categoria in CATEGORIE_SERVIZI_PROFESSIONALI)


def ha_ordini(macro: str, categoria: str | None) -> bool:
    """Il contratto può avere ordini di lavoro: non accordo quadro, non servizi professionali."""
    return macro in MACRO_CON_ORDINI and not servizio_professionale(macro, categoria)


def schede_annidate(macro: str, categoria: str | None) -> tuple[str, ...]:
    """Schede annidate della scheda singola di un contratto."""
    if servizio_professionale(macro, categoria):
        return SCHEDE_ANNIDATE[MACRO_SERVIZIO]
    return SCHEDE_ANNIDATE.get(macro, ())


def macro_codice(codice: str | None) -> str | None:
    """Famiglia decisa dal solo codice: gara (AAGNN) o global (GSNN), altrimenti None."""
    from common.nocobase.modelli import SIGLA_BG, SIGLA_GS, tipo_da_codice

    return {SIGLA_BG: MACRO_GARA, SIGLA_GS: MACRO_GLOBAL}.get(tipo_da_codice(codice) or "")


def famiglia(categoria: str | None, sigla_tipo: str | None, padre_id: int | None, codice: str | None = None) -> str:
    """Famiglia di un contratto (una di MACRO_TIPI; mai «diretto», che le unisce). Gare e global
    anche dal codice (AAGNN, GSNN)."""
    dal_tipo = macro_tipo(sigla_tipo)
    if dal_tipo == MACRO_ACCORDO_QUADRO:
        return MACRO_ACCORDO_QUADRO
    if dal_tipo == MACRO_APPLICATIVO or padre_id is not None:
        return MACRO_APPLICATIVO
    if dal_tipo is not None:
        return dal_tipo
    if (dal_codice := macro_codice(codice)) is not None:
        return dal_codice
    from common.nocobase.modelli import CATEGORIE_SERVIZI_PROFESSIONALI

    if categoria in CATEGORIE_SERVIZI_PROFESSIONALI:
        return MACRO_SERVIZIO
    return MACRO_AFFIDAMENTO


def famiglie_del_filtro(macro: str) -> set[str]:
    """Famiglie di un contratto comprese nel valore [macro] del filtro («diretto» = affidamenti e
    servizi professionali)."""
    return set(FAMIGLIE_DIRETTE) if macro == MACRO_DIRETTO else {macro}


def ids_tipi_per_famiglia(tipi) -> dict[str, list[int]]:
    """Identificativi dei tipi di contratto (oggetti con id e sigla) di AQ, CA, gara e global."""
    ids: dict[str, list[int]] = {MACRO_ACCORDO_QUADRO: [], MACRO_APPLICATIVO: [], MACRO_GARA: [], MACRO_GLOBAL: []}
    for t in tipi:
        m = macro_tipo(t.sigla)
        if m is not None:
            ids[m].append(t.id)
    return ids


def condizione_famiglia(macro: str, ids: dict[str, list[int]]):
    """Condizione SQL sui contratti di NocoBase per la famiglia [macro] (anche «diretto»), con
    gli identificativi dei tipi di `ids_tipi_per_famiglia`: stesse regole di `famiglia`."""
    from common.nocobase.modelli import CATEGORIE_SERVIZI_PROFESSIONALI, Contratto

    # tipo vuoto: in SQL "NULL IN (...)" è sconosciuto, quindi si confronta con un valore che non c'è
    tipo_noto = func.coalesce(Contratto.tipo_contratto_id, 0)

    def del_tipo(m: str):
        return tipo_noto.in_(ids[m]) if ids.get(m) else false()

    e_aq = del_tipo(MACRO_ACCORDO_QUADRO)
    e_ca = and_(not_(e_aq), or_(del_tipo(MACRO_APPLICATIVO), Contratto.padre_id.is_not(None)))
    # dal codice (0109): gara AAGNN (la G in terza posizione c'è solo nei codici delle gare), global GSNN
    codice = func.coalesce(Contratto.codice, "")
    codice_gara = func.substr(codice, 3, 1) == "G"
    codice_global = codice.like("GS%")
    gara = or_(del_tipo(MACRO_GARA), and_(codice_gara, not_(del_tipo(MACRO_GLOBAL))))
    glob = or_(del_tipo(MACRO_GLOBAL), and_(codice_global, not_(del_tipo(MACRO_GARA))))
    e_gara = and_(not_(e_aq), not_(e_ca), gara)
    e_global = and_(not_(e_aq), not_(e_ca), not_(gara), glob)
    # diretti: tutto il resto (anche senza tipo o con un tipo diverso)
    diretto = and_(not_(e_aq), not_(e_ca), not_(gara), not_(glob))
    # categoria vuota: come il tipo, per non escludere il contratto da tutte e due le famiglie
    servizio = func.coalesce(Contratto.categoria, "").in_(CATEGORIE_SERVIZI_PROFESSIONALI)
    return {
        MACRO_ACCORDO_QUADRO: e_aq, MACRO_APPLICATIVO: e_ca, MACRO_GARA: e_gara, MACRO_GLOBAL: e_global,
        MACRO_DIRETTO: diretto, MACRO_SERVIZIO: and_(diretto, servizio), MACRO_AFFIDAMENTO: and_(diretto, not_(servizio)),
    }[macro]  # fmt: skip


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
