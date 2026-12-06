"""Riservatezza dei contenuti di AURA (progettazione/aura_riservatezza.md).

API stabile, usata anche da altri moduli (registro delle ricerche, pseudonimizzazione C4):

- C2, riconoscitore deterministico: `rileva(testo) -> list[Rilevamento]` (categoria, forza
  'forte'|'debole', testo, inizio, fine) e `oscura(testo) -> str` (`[CATEGORIA]` al posto dei dati);
- C3, livelli PUBBLICO / INTERNO / RISERVATO: `livello(testo, dichiarato=None)`; la scelta del
  modello è in `instradamento.py` (usata da `common.llm.crea_llm`), `con_livello(...)` dichiara
  il livello del contenuto inviato al modello;
- C1, controllo delle uscite: `consenti_uscita(destinazione, contenuto, *, ente, contesto) ->
  Decisione(esito, motivo, rilevamenti)` con le modalità rigida / bilanciata / aperta;
- C8, registro delle uscite (tabella riservatezza_uscite, mai il contenuto) e `pulisci`;
- C4, pseudonimizzazione reversibile: `pseudonimizza(testo, rilevamenti_extra=...) -> (testo,
  Tabella)`, `ripristina(testo, tabella)`, `segnaposto_sconosciuti(testo, tabella)`; usata da
  `ClientInstradato` per gli invii al modello esterno (`pseudonimi_ente`, `con_nomi_noti`).
"""

from common.riservatezza.rilevatore import (
    CATEGORIE,
    CODICE_FISCALE,
    DEBOLE,
    EMAIL,
    FORTE,
    IBAN,
    MARCATURA_RISERVATO,
    PARTITA_IVA,
    PDR,
    POD,
    SALUTE,
    TELEFONO,
    Rilevamento,
    categorie,
    cf_valido,
    iban_valido,
    oscura,
    piva_valida,
    rileva,
)
from common.riservatezza.pseudonimi import (
    PERSONA,
    Tabella,
    con_nomi_noti,
    pseudonimizza,
    raccogli_avvisi,
    ripristina,
    ripristina_risposta,
    ripristina_valori,
    segnaposto_sconosciuti,
)
from common.riservatezza.uscite import (
    APERTA,
    BILANCIATA,
    BLOCCA,
    CHIEDI,
    CONFERMATO,
    CONSENTI,
    DESCRIZIONE_MODALITA,
    ESITI,
    HTTP,
    INTERNO,
    LIVELLI,
    LLM,
    MCP,
    MODALITA,
    PUBBLICO,
    RIGIDA,
    RISERVATO,
    ContestoUscita,
    Decisione,
    Destinazione,
    UscitaNegata,
    configura,
    consenti_uscita,
    contesto_corrente,
    destinazione_interna,
    imposta_contesto,
    livello,
    livello_da_rilevamenti,
    modalita_ente,
    piu_rigida,
    pseudonimi_ente,
    pulisci,
    richiedi_uscita,
    usa_contesto,
    valuta,
)

__all__ = [
    "APERTA", "BILANCIATA", "BLOCCA", "CATEGORIE", "CHIEDI", "CODICE_FISCALE", "CONFERMATO", "CONSENTI", "DEBOLE",
    "DESCRIZIONE_MODALITA", "EMAIL", "ESITI", "FORTE", "HTTP", "IBAN", "INTERNO", "LIVELLI", "LLM", "MARCATURA_RISERVATO",
    "MCP", "MODALITA", "PARTITA_IVA", "PDR", "POD", "PUBBLICO", "RIGIDA", "RISERVATO", "SALUTE", "TELEFONO",
    "ContestoUscita", "Decisione", "Destinazione", "Rilevamento", "UscitaNegata", "categorie", "cf_valido", "configura",
    "consenti_uscita", "contesto_corrente", "destinazione_interna", "iban_valido", "imposta_contesto", "livello",
    "livello_da_rilevamenti", "modalita_ente", "oscura", "piu_rigida", "piva_valida", "pulisci", "richiedi_uscita",
    "rileva", "usa_contesto", "valuta",
    "PERSONA", "Tabella", "con_nomi_noti", "pseudonimi_ente", "pseudonimizza", "raccogli_avvisi", "ripristina",
    "ripristina_risposta", "ripristina_valori", "segnaposto_sconosciuti",
]  # fmt: skip
