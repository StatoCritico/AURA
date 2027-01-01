"""Chat AI sui dati di AURA (25/12/2026): catalogo delle tabelle e interrogazioni di sola lettura.

Il modello non scrive SQL: sceglie una tabella del catalogo, i filtri e, se serve, un conteggio o una somma
([interroga]); la query la compone AURA con SQLAlchemy. Regole:

- ogni tabella ha le schede del menu che la mostrano (chiavi di common/gruppi.py): chi non ne vede nessuna non la
  trova nel catalogo e non la può interrogare, nemmeno come filtro di un'altra tabella («sede.comune»);
- mai credenziali, impronte, percorsi dei file, codici fiscali e contatti delle persone ([_NASCOSTE]);
- le tabelle con visibilità riga per riga (atti, corrispondenza, moduli dei RUP) non ci sono: hanno strumenti
  propri con le loro regole (api/src/strumenti_chat.py);
- i riferimenti si leggono e si filtrano per nome: `sede` = «1ABC – Ospedale», non l'id.

Ogni risposta porta il totale vero delle righe trovate, anche quando ne mostra solo una parte.
"""

from __future__ import annotations

import importlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, Numeric, String, and_, cast, extract, false, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.bim import modelli as bm
from common.bim import modelli_codici as bc
from common.bim import modelli_simulazione as bsi
from common.contabilita import modelli as cm
from common.contabilita import modelli_documenti as cd
from common.contabilita import modelli_origini as cor
from common.contratti.modelli import OrdineLavoro
from common.dati_ente import modelli as nb
from common.dati_ente.db import colonne_tabella
from common.esecuzione import modelli_cronoprogramma as ec
from common.esecuzione import modelli_materiali as em
from common.esecuzione import modelli_sicurezza as es
from common.esecuzione import modelli_verbali as ev
from common.esecuzione.varianti_modelli import Variante
from common.patrimonio import modelli as pm
from common.patrimonio import tabelle
from common.procedimento import fascicolo_modelli as fom
from common.procedimento import modelli as prm
from common.trasparenza_sito import modelli as tm

MAX_RIGHE = 50
RIGHE = 20
MAX_GRUPPI = 100
MAX_CELLA = 300
MAX_CARATTERI = 12_000
OPERATORI = ("=", "!=", ">", ">=", "<", "<=", "contiene", "vuoto", "non_vuoto")
FUNZIONI = ("conta", "somma", "media", "minimo", "massimo")


class RichiestaNonValida(ValueError):
    """La richiesta del modello non si può eseguire: il messaggio gli dice come correggerla."""


@dataclass(frozen=True)
class Voce:
    """Una tabella del catalogo. [voci]: basta il permesso su una; la prima è quella che l'app apre."""

    modello: type
    titolo: str
    voci: tuple[str, ...]
    nota: str = ""
    nascoste: tuple[str, ...] = ()
    padre: tuple[str, str] | None = None  # (colonna, tabella): ente ed eliminazione si leggono dalla tabella padre
    solo: tuple[str, ...] = ()  # se c'è, si espongono solo queste colonne


_BASE = ("prevenzione_incendi", "manutenzione", "energia", "affitti")
_CONTRATTI = ("contratti.contratti",)
_ESECUZIONE = ("procedimento.esecuzione",)
_RIEPILOGO = ("contabilita.riepilogo", "procedimento.riepilogo")

CATALOGO: dict[str, Voce] = {
    "sedi": Voce(nb.Sede, "Sedi", ("patrimonio.sedi", *_BASE), "edifici, terreni e raggruppamenti; superfici, posti letto, possesso; "
                 "in_costruzione = in uso in AURA ma fuori dalle rendicontazioni ufficiali: dirlo se si contano le sedi"),
    "padiglioni": Voce(nb.Padiglione, "Padiglioni", ("patrimonio.padiglioni", *_BASE), "corpi delle sedi divise in più edifici; "
                       "in_costruzione = come per le sedi, ma solo per il padiglione"),
    "ambiti": Voce(nb.Ambito, "Ambiti", ("patrimonio.ambiti", *_BASE), "ambiti territoriali; il numero con cui comincia il codice della sede (tolti gli ultimi 3 caratteri)"),
    "comuni": Voce(nb.Comune, "Comuni", ("patrimonio.comuni", *_BASE)),
    "catasto": Voce(nb.Catasto, "Catasto", ("patrimonio.catasto",), "unità catastali delle sedi, rendite"),
    "contratti": Voce(nb.Contratto, "Contratti", _CONTRATTI, "importo, fase (campo stato), RUP, date, CIG, CUP; accordo quadro = padre"),
    "ordini_lavoro": Voce(OrdineLavoro, "Ordini di lavoro", _CONTRATTI, "OdL dei contratti, con importo e stato"),
    "cig": Voce(nb.Cig, "CIG", _CONTRATTI),
    "tipi_contratto": Voce(nb.TipoContratto, "Tipi di contratto", ("contratti.tipi", *_CONTRATTI)),
    "classificazioni": Voce(nb.Classificazione, "Classificazioni dei contratti", ("contratti.classificazioni", *_CONTRATTI)),
    "operatori": Voce(nb.Operatore, "Operatori economici", ("contratti.operatori",), "imprese, professionisti, enti",
                      nascoste=("indirizzo", "localita")),
    "fatture": Voce(cm.Fattura, "Fatture", ("contabilita.fatture",), "importi, scadenze, stato",
                    nascoste=("percorso", "chiave", "identificativo_sdi", "riferimento_esterno", "nome_file", "origine")),
    "fatture_quote": Voce(cm.QuotaFattura, "Quote delle fatture per contratto", ("contabilita.fatture",), padre=("fattura_id", "fatture")),
    "contab_sal": Voce(cm.Sal, "Stati di avanzamento (SAL)", ("contabilita.computi",)),
    "contab_bozze": Voce(cm.BozzaComputo, "Computi in preparazione", ("contabilita.computi",), "titolo, oggetto, totale; le voci no", nascoste=("dati", "versione")),
    "contab_classificazioni": Voce(cm.ClassificazioneVoce, "TOL e categorie SOA delle voci dei computi", ("contabilita.computi",),
                                   "tipo tol o soa; oggetto_id = contab_file o contab_bozze; valore vuoto = tolta; senza importi",
                                   nascoste=("chiave", "chiave_prezzario", "versione")),
    "contab_computi_regole": Voce(cor.RegolaComputo, "Regole per il computo dai modelli IFC", ("contabilita.computi",), "quali elementi, con quale voce di prezzario",
                                  solo=("nome", "voce_codice", "voce_descrizione", "voce_um", "categoria", "raggruppa")),
    "contab_computi_pdf": Voce(cd.ComputoPdf, "Computi letti da un PDF", ("contabilita.computi",), "le voci no",
                               solo=("contratto_id", "nome_file", "stato", "pagine", "messaggio", "esito_tipo", "created_at")),
    "contab_disc_paragrafi": Voce(cd.ParagrafoDisciplinare, "Testi del disciplinare tecnico", ("contabilita.computi",), "titolo, stato, approvazione",
                                  solo=("titolo", "stato", "approvato_da", "approvato_il", "origine", "created_at")),
    "contab_disciplinari": Voce(cd.Disciplinare, "Disciplinari tecnici", ("contabilita.computi",), solo=("contratto_id", "titolo", "oggetto", "created_at")),
    "contab_offerte": Voce(cd.Offerta, "Offerte confrontate con il progetto", ("contabilita.computi",), "titolo e operatore, senza conti",
                           solo=("contratto_id", "titolo", "operatore", "created_at")),
    "contab_certificati": Voce(cm.Certificato, "Certificati di pagamento", ("contabilita.certificati",)),
    "quadri_economici": Voce(cm.QuadroEconomico, "Quadri economici", ("procedimento.quadro", *_RIEPILOGO)),
    "quadri_voci": Voce(cm.VoceQuadro, "Voci dei quadri economici", ("procedimento.quadro", *_RIEPILOGO),
                        padre=("quadro_id", "quadri_economici")),
    "procedimento_voci": Voce(prm.ProcedimentoVoce, "Varianti, opzioni, SAL e pagamenti del procedimento", _RIEPILOGO),
    "esec_verbali": Voce(ev.Verbale, "Verbali e ordini di servizio", ("procedimento.esecuzione",), "contano solo quelli con stato «registrato»; "
                         "la scadenza dei lavori la calcola la pagina, non la tabella",
                         solo=("contratto_id", "ordine_id", "tipo", "modalita", "numero", "data", "oggetto", "motivo", "riferimento", "giorni", "nuovo_termine", "stato",
                               "motivo_annullamento")),
    "esec_cronoprogrammi": Voce(ec.Cronoprogramma, "Cronoprogrammi dei lavori", ("procedimento.esecuzione",), "versioni per contratto; stato: vigente, superato, preparazione",
                                solo=("contratto_id", "numero", "nome", "tipo", "stato", "inizio", "data", "atto", "note")),
    "esec_attivita": Voce(ec.AttivitaCronoprogramma, "Attività dei cronoprogrammi", ("procedimento.esecuzione",),
                          "date calcolate; critica = senza margine; un gruppo ha già la somma delle sue attività: per i totali solo le righe con padre_id vuoto",
                          padre=("cronoprogramma_id", "esec_cronoprogrammi"),
                          solo=("cronoprogramma_id", "padre_id", "codice", "nome", "inizio", "fine", "durata", "importo", "avanzamento", "margine", "critica", "cardine")),
    "esec_varianti": Voce(Variante, "Modifiche e varianti dei contratti", ("procedimento.esecuzione",), "importi netti in_piu e in_meno; "
                          "gli importi del contratto sono in contratti, non sommarli",
                          nascoste=("prima_tipo", "prima_id", "dopo_tipo", "dopo_id", "quadro_id", "atti", "nuovi_prezzi", "versione")),
    "fascicolo_pacchetti": Voce(fom.PacchettoFascicolo, "Pacchetti del fascicolo dell'opera", ("procedimento.fascicolo",), "chi, quando e per chi; i file no",
                                nascoste=("contenuto", "nome_file")),
    "esec_materiali": Voce(em.Materiale, "Materiali del cantiere", _ESECUZIONE, "accettazione e posa", nascoste=("versione", "voce_fonte")),
    "esec_cam_verifiche": Voce(em.CamVerifica, "Verifica dei CAM", _ESECUZIONE, "un criterio ambientale per riga; applicabile vuoto = da decidere", nascoste=("versione",)),
    "esec_imprese": Voce(es.Impresa, "Imprese del cantiere", _ESECUZIONE, "ruolo, periodo, patente a crediti; operatore_id = operatori", nascoste=("versione",)),
    "esec_documentazione": Voce(em.Documento, "Documenti di materiali, imprese e cantiere", _ESECUZIONE, "tipo (durc, pos, itp, dop...), scadenza; oggetto_id = materiale o impresa",
                                nascoste=("versione", "percorso", "sha256", "testo")),
    "tr_obblighi": Voce(tm.Obbligo, "Obblighi di trasparenza", ("trasparenza.obblighi",)),
    # BIM: gli elementi non sono righe del database, li leggono gli strumenti bim_ (api/src/strumenti_chat_bim.py)
    "bim_modelli": Voce(bm.BimModello, "Modelli BIM", ("bim.modelli",), "titolo, sede, disciplina, fase"),
    "bim_versioni": Voce(bm.BimVersione, "Versioni dei modelli BIM", ("bim.modelli",), padre=("modello_id", "bim_modelli"),
                         solo=("modello_id", "numero", "nome_file", "stato", "errore", "schema_ifc", "dimensione", "convertito_il")),
    "bim_segnalazioni": Voce(bm.BimSegnalazione, "Segnalazioni sui modelli BIM", ("bim.cantiere",), nascoste=("viste", "assegnato_a", "guid")),
    "bim_verifiche": Voce(bm.BimVerifica, "Verifiche dei modelli BIM", ("bim.verifica",),
                          solo=("tipo", "titolo", "sede_id", "stato", "errore", "finita_il")),
    "bim_giornale": Voce(bm.BimGiornale, "Giornale dei lavori", ("bim.cantiere",), "una riga per pagina",
                         solo=("contratto_id", "sede_id", "data", "progressivo", "stato", "meteo", "chiuso_il", "dl_verificato_il")),
    "bim_simulazioni": Voce(bsi.BimSimulazione, "Simulazioni dei lavori sul modello", ("bim.visualizzatore",), "una per contratto", solo=("contratto_id", "creato_da", "creato_il", "aggiornato_il")),
    "bim_simulazioni_attivita": Voce(bsi.BimSimulazioneAttivita, "Attività collegate al modello", ("bim.visualizzatore",), "tipo: costruzione, demolizione, provvisorio, solo_tempo",
                                     padre=("simulazione_id", "bim_simulazioni"), solo=("simulazione_id", "codice", "nome", "tipo")),  # fmt: skip
    "bim_codici_elenchi": Voce(bc.BimCodiciElenco, "Elenchi di locali e asset importati dal gestionale", ("bim.verifica",), "solo quando e quante righe",
                               solo=("tipo", "nome_file", "estratto_il", "numero_righe")),
}  # fmt: skip

# Titoli delle tabelle di Prev. incendi, Energia e Affitti (quelli di Manutenzione stanno nel suo registro)
_TITOLI: dict[str, tuple[str, str]] = {
    "sedi_attivita_pi": ("Attività antincendio delle sedi", "attività soggette del DPR 151, SCIA, prossimo rinnovo"),
    "pi_pratiche": ("Pratiche dei Vigili del fuoco", ""),
    "pi_attivita": ("Elenco del DPR 151/2011", "le attività dell'Allegato I, non quelle delle sedi"),
    "pi_fasi_2015": ("Fasi del D.M. 19/3/2015", ""),
    "pi_strutture": ("Adeguamento antincendio: strutture", "stato, step raggiunto, percentuale"),
    "pi_lotti": ("Adeguamento antincendio: lotti", ""),
    "pi_interventi": ("Adeguamento antincendio: interventi e costi", ""),
    "pi_incarichi": ("Adeguamento antincendio: incarichi", ""),
    "pi_finanziamenti": ("Finanziamenti antincendio", ""),
    "pi_stime": ("Stime antincendio comunicate", ""),
    "pi_spese_sgsa": ("Spese SGSA", ""),
    "pi_sgsa": ("SGSA: squadre per struttura", ""),
    "pi_addetti": ("Addetti antincendio designati", "solo il totale"),
    "pi_formazione": ("Formazione antincendio", ""),
    "pi_piani_emergenza": ("Piani di emergenza", ""),
    "pi_eventi": ("Incendi e principi di incendio", ""),
    "pi_scadenze_legge": ("Scadenze di legge antincendio", ""),
    "pi_edizioni": ("Edizioni del documento di strategia", ""),
    "energia_ape": ("Attestati di prestazione energetica (APE)", "classe e scadenza"),
    "energia_diagnosi": ("Diagnosi energetiche", ""),
    "energia_clienti_nascosti": ("Clienti nascosti", "utenze di terzi dentro le sedi"),
    "energia_interventi": ("Interventi di efficientamento", "risparmi e costi"),
    "energia_officine": ("Officine elettriche", "licenze delle Dogane"),
    "energia_impianti": ("Impianti di autoproduzione", "fotovoltaico, cogenerazione; potenza"),
    "energia_contatori": ("Contatori e punti di fornitura", "POD, PDR, acqua; potenza, fornitore"),
    "energia_consumi": ("Consumi dei contatori", "per anno e mese; mese vuoto = anno intero: non sommare i due tipi di righe"),
    "energia_convenzioni": ("Convenzioni di fornitura", ""),
    "energia_convenzioni_punti": ("Contatori serviti dalle convenzioni", ""),
    "energia_curve": ("Curve di carico, totali mensili", ""),
    "energia_cer": ("Comunità energetiche (CER)", ""),
    "energia_cer_cabine": ("Cabine primarie delle CER", ""),
    "energia_cer_ruoli": ("Ruoli dell'ente nelle CER", ""),
    "energia_cer_pod": ("POD nelle CER", ""),
    "energia_gse_convenzioni": ("Convenzioni con il GSE", ""),
    "energia_gse_conto_termico": ("Domande del Conto termico", ""),
    "energia_gse_car": ("Pratiche CAR", ""),
    "energia_arera_anagrafica": ("Anagrafica ARERA", ""),
    "energia_arera_adempimenti": ("Adempimenti ARERA", ""),
    "energia_arera_produzioni": ("Produzioni per ARERA", ""),
    "energia_rendicontazioni": ("Rendicontazioni dell'energia", ""),
    "subappalti": ("Subappalti e subaffidamenti", "impresa, importo, categoria, stato; i giorni rimasti per rispondere si leggono in Contratti → Subappalti"),
    "subappalti_documenti": ("Documenti ricevuti dei subappalti", ""),
    "affitti_attive": ("Locazioni attive", "immobili dati in locazione: canone, scadenza"),
    "affitti_incassi": ("Incassi delle locazioni attive", "arretrato = importo meno pagato"),
    "affitti_passive": ("Locazioni passive", "immobili presi in locazione: canone, scadenza"),
    "affitti_pagamenti": ("Pagamenti delle locazioni passive", ""),
    "affitti_condomini": ("Condomini", ""),
    "affitti_spese": ("Spese condominiali", ""),
    "affitti_stime": ("Stime degli immobili da reddito", ""),
    "affitti_costi": ("Costi degli immobili da reddito", ""),
    "affitti_aste": ("Aste", ""),
    "affitti_offerte": ("Offerte delle aste", ""),
    "affitti_indici": ("Indici FOI", ""),
    "affitti_tassi": ("Tassi legali", ""),
    # Finanziamenti e Incentivi (31/12/2026). Fuori, e non vanno aggiunte, le tabelle con le persone: common.incentivi.modelli.CON_PERSONE
    "finanziamenti": ("Finanziamenti", "importo assegnato, atto, stato; impegnato e liquidato sono nella pagina Programmazione → Finanziamenti"),
    "finanziamenti_riparto": ("Quote dei finanziamenti sui contratti", ""),
    "finanziamenti_scadenze": ("Scadenze dei finanziamenti", "fatto_il vuoto = ancora aperta"),
    "finanziamenti_documenti": ("Documenti richiesti per rendicontare i finanziamenti", "disponibile_il vuoto = manca"),
    "incentivi_fondi": ("Incentivi tecnici: fondi dei contratti", "le quote delle persone non sono disponibili in chat"),
    # garanzie (31/12/2026)
    "garanzie": ("Garanzie e polizze dei contratti", "importo dovuto vuoto = lo calcola AURA in Contratti → Garanzie e polizze → Calcoli"),
}
# persone fuori dal catalogo: referenti e gruppo di lavoro (nomi, e-mail, telefoni); testi lunghi del documento annuale
_FUORI = {"mt_referenti", "mt_sottoscrizioni", "pi_gruppo", "pi_testi", "pi_riferimenti", "energia_codici_sede", "energia_codici_impianto",
          "energia_portali_lavori"}  # fmt: skip


# Tabelle BIM degli altri lavori del 25/12/2026 (progettazione/aura_bim_2.md): modulo, titolo, schede, colonne da mostrare. Si leggono
# per nome della tabella e solo le colonne indicate che esistono; un modulo o una tabella che non ci sono si saltano. Fuori lenti, gruppi e
# matrici: possono essere personali (`condivisa`), e il catalogo non conosce chi li ha fatti.
_BIM_ALTRE: dict[str, tuple[str, str, tuple[str, ...], tuple[str, ...]]] = {
    "bim_automazioni": ("common.bim.modelli_automazioni", "Controlli automatici dei modelli BIM", ("bim.verifica",),
                        ("titolo", "sede_id", "modello_id", "attiva", "attiva_dal")),
    "bim_automazioni_esecuzioni": ("common.bim.modelli_automazioni", "Esecuzioni dei controlli automatici BIM", ("bim.verifica",),
                                   ("automazione_id", "stato", "problemi", "nuovi", "errore", "finita_il")),
    "bim_ids": ("common.bim.modelli_automazioni", "Archivio degli IDS", ("bim.verifica",), ("titolo", "note")),
    "bim_tavole_serie": ("common.bim.modelli_tavole", "Serie di tavole BIM", ("bim.tavole",),
                         ("sede_id", "contratto_id", "codice", "titolo", "disciplina", "note")),
    "bim_tavole": ("common.bim.modelli_tavole", "Tavole BIM", ("bim.tavole",), ("serie_id", "numero", "titolo", "formato")),
    "bim_tavole_revisioni": ("common.bim.modelli_tavole", "Revisioni emesse delle tavole BIM", ("bim.tavole",),
                             ("tavola_id", "indice", "descrizione", "data", "emessa_il")),
    "bim_giornale_segnalazioni": ("common.bim.giornale_segnalazioni", "Segnalazioni nate dal giornale dei lavori", ("bim.cantiere",),
                                  ("giornale_id", "segnalazione_id", "parte", "testo", "creato_il")),
    "bim_consegne": ("common.bim.modelli_consegna", "Consegne as built al gestionale tecnico", ("bim.consegna",),
                     ("sede_id", "contratto_id", "titolo", "stato", "destinatario", "consegnata_il", "esito_il", "motivo", "creato_il")),
    "bim_nuvole": ("common.bim.modelli_nuvole", "Rilievi: nuvole di punti", ("bim.modelli",),
                   ("sede_id", "padiglione_id", "titolo", "data_rilievo", "formato", "punti", "stato", "note")),
    "bim_piante": ("common.bim.modelli_piante", "Piante DXF da vedere sotto i modelli BIM", ("bim.modelli",),
                   ("sede_id", "padiglione_id", "titolo", "piano", "quota", "nome_file", "unita", "stato", "note")),
    "bim_correzioni": ("common.bim.modelli_correzioni", "Correzioni dei dati dei modelli BIM fatte in Excel", ("bim.modelli",),
                       ("modello_id", "titolo", "origine", "elementi", "fase", "stato", "errore", "nota", "confermato_il")),
    # gestione informativa (31/12/2026): le offerte dei concorrenti e le note dei commissari no, durante la gara sono riservate
    "bim_informative": ("common.bim.modelli_informativa", "Gestione informativa BIM degli interventi", ("bim.informativa",),
                        ("contratto_id", "oggetto", "cup", "tipo_intervento", "importo_lavori", "data_avvio")),
    "bim_inf_consegne": ("common.bim.modelli_informativa", "Consegne di modelli BIM previste", ("bim.informativa",),
                         ("informativa_id", "titolo", "scadenza", "modello_id")),
}  # fmt: skip


def _aggiungi_bim(altre: dict[str, tuple[str, str, tuple[str, ...], tuple[str, ...]]]) -> None:
    for tabella, (modulo, titolo, voci, solo) in altre.items():
        try:
            m = importlib.import_module(modulo)
        except ModuleNotFoundError as e:
            if e.name != modulo:
                raise
            continue
        classe = next((c for c in vars(m).values() if isinstance(c, type) and getattr(c, "__tablename__", None) == tabella), None)
        if classe is not None:
            CATALOGO[tabella] = Voce(classe, titolo, voci, solo=solo)


def _aggiungi_registri() -> None:
    for nome, t in tabelle.REGISTRI_MT.items():
        if nome not in _FUORI:
            CATALOGO[nome] = Voce(t.modello, t.titolo, (t.scheda,))
    schede = {"sedi_attivita_pi": "attivita", "pi_pratiche": "attivita", "pi_attivita": "elenco", "pi_fasi_2015": "elenco",
              **{n: t.scheda for n, t in pm.STRATEGIA.items()}}  # fmt: skip
    voci = {**{n: f"prevenzione_incendi.{s}" for n, s in schede.items()}, **{n: f"energia.{t.scheda}" for n, t in pm.ENERGIA.items()},
            **{n: f"affitti.{t.scheda}" for n, t in pm.AFFITTI.items()},
            **{n: t.scheda for n, t in pm.GESTIONE.items()}}  # fmt: skip
    for nome, (titolo, nota) in _TITOLI.items():
        CATALOGO[nome] = Voce(pm.MODELLI[nome], titolo, (voci[nome],), nota)


_aggiungi_registri()
_aggiungi_bim(_BIM_ALTRE)

# --- colonne -----------------------------------------------------------------------------------------------

_NASCOSTE = re.compile(r"cifrat|segret|password|token|sha256|impronta|bitrix|codice_fiscale|_cf$|^contatti$|_uuid$|^uuid$|^(id|ente_id|valido_dal|valido_al|"
                       r"origine|creato_(da|il)|modificato_(da|il)|created_at|updated_at|eliminato_il|geometria|mappatura|proposta_id|"
                       r"id_elyx|id_ento|dati_agenzia|percorso_pdf|creata_da|utente|sede_proposta_id)$")  # fmt: skip
# riferimenti senza chiave esterna nel modello
_RIF = {"contratto_id": "contratti", "sede_id": "sedi", "ordine_id": "ordini_lavoro", "operatore_id": "operatori",
        "impianto_id": "energia_impianti", "contatore_id": "energia_contatori", "classificazione_id": "classificazioni"}  # fmt: skip
# colonne con cui si riconosce un oggetto scritto per nome, oltre a quelle comuni
_NOMI = ("codice", "numero", "cig", "denominazione", "nome", "titolo", "oggetto", "oggetto_breve", "descrizione", "sigla", "riferimento",
         "matricola", "pod")  # fmt: skip


def _info(c) -> dict[str, Any]:
    return c.info or {}


def _rif(c) -> str | None:
    if _info(c).get("tipo") == "rif":
        return _info(c)["rif"]
    for fk in c.foreign_keys:
        return fk.column.table.name
    return _RIF.get(c.name)


@dataclass(frozen=True)
class Colonna:
    nome: str  # nome per il modello: `sede` per sede_id
    col: Any
    rif: str | None

    @property
    def tipo(self) -> str:
        if self.rif:
            return "riferimento"
        t = self.col.type
        if isinstance(t, Boolean):
            return "si_no"
        if isinstance(t, Integer | Numeric):
            return "numero"
        if isinstance(t, Date | DateTime):
            return "data"
        return "testo"


@dataclass
class Contesto:
    """Chi chiede: sessioni della richiesta e permessi. [dbn] None: l'ente non ha i dati dell'ufficio tecnico."""

    db: AsyncSession
    dbn: AsyncSession | None
    ente_id: str
    vede: Callable[[str], bool]  # chiave di una voce o scheda -> almeno «Mostra»

    def sessione(self, nome: str) -> AsyncSession | None:
        return self.dbn if issubclass(CATALOGO[nome].modello, nb.BaseDati) else self.db

    def permessa(self, nome: str) -> bool:
        if nome not in CATALOGO or self.sessione(nome) is None:
            return False
        # le tabelle di AURA che parlano di contratti e sedi hanno senso solo per l'ente di quei dati
        return self.dbn is not None and any(self.vede(v) for v in CATALOGO[nome].voci)

    def tabelle(self) -> list[str]:
        return [n for n in CATALOGO if self.permessa(n)]

    async def libera(self) -> None:
        """Chiude le transazioni prima di aspettare il modello: una lettura lasciata aperta blocca le migrazioni."""
        for s in {self.db, self.dbn} - {None}:
            await s.commit()


def descrivi_catalogo(c: Contesto) -> str:
    return "\n".join(f"- {n}: {CATALOGO[n].titolo}" + (f" ({CATALOGO[n].nota})" if CATALOGO[n].nota else "") for n in c.tabelle())


async def colonne(c: Contesto, nome: str) -> dict[str, Colonna]:
    """Le colonne della tabella che il modello può leggere e filtrare."""
    voce = CATALOGO[nome]
    reali = await colonne_tabella(c.sessione(nome), voce.modello.__tablename__)
    if reali is None:
        raise RichiestaNonValida(f"La tabella {nome} non è ancora installata in questa AURA")
    uscita: dict[str, Colonna] = {}
    for col in voce.modello.__table__.columns:
        info = _info(col)
        if (col.name not in reali or _NASCOSTE.search(col.name) or info.get("sistema") or info.get("nascosta") or info.get("elenco")
                or col.name in voce.nascoste or (voce.solo and col.name not in voce.solo) or isinstance(col.type, JSON)):  # fmt: skip
            continue
        rif = _rif(col)
        if rif is not None and rif not in CATALOGO and rif not in _SOLO_NOME:
            continue
        if rif is None and col.name.endswith("_id"):
            continue  # riferimento a qualcosa che il catalogo non ha: un id non dice nulla
        pubblico = col.name.removesuffix("_id") if rif else col.name
        uscita[pubblico] = Colonna(pubblico, col, rif)
    return uscita


# tabelle solo per dare un nome ai riferimenti
_SOLO_NOME: dict[str, type] = {"codici_appalti": nb.CodiceAppalti, "macro_categorie_asset": nb.MacroCategoriaAsset}


async def struttura(c: Contesto, nome: str) -> dict[str, Any]:
    nome = _tabella(c, nome)
    campi = []
    for x in (await colonne(c, nome)).values():
        info = _info(x.col)
        d: dict[str, Any] = {"campo": x.nome, "tipo": x.tipo}
        if (e := info.get("etichetta")) and e.lower() != x.nome.replace("_", " "):
            d["significato"] = e
        if info.get("aiuto"):
            d["nota"] = str(info["aiuto"])[:160]
        if info.get("opzioni"):
            d["valori"] = info["opzioni"]
        if x.rif:
            d["tabella"] = x.rif
        campi.append(d)
    return {"tabella": nome, "titolo": CATALOGO[nome].titolo, "nota": CATALOGO[nome].nota or None, "campi": campi}


def _tabella(c: Contesto, nome: Any) -> str:
    n = str(nome or "").strip().lower()
    if not c.permessa(n):
        # stessa risposta per una tabella inesistente e per una non permessa
        raise RichiestaNonValida(f"Tabella «{nome}» non disponibile per questo utente. Usa solo le tabelle dell'elenco")
    return n


# --- righe valide ------------------------------------------------------------------------------------------


def _valide(c: Contesto, nome: str) -> list:
    """Solo le righe in vigore, dell'ente e non eliminate."""
    voce = CATALOGO.get(nome)
    m = voce.modello if voce else _SOLO_NOME[nome]
    t = m.__table__.c
    condizioni = []
    if "valido_al" in t and issubclass(m, nb.BaseDati):
        condizioni.append(or_(t.valido_al.is_(None), t.valido_al > date.today()))
    if "ente_id" in t:
        condizioni.append(t.ente_id == c.ente_id)
    if "eliminato_il" in t:
        condizioni.append(t.eliminato_il.is_(None))
    if voce and voce.padre:
        colonna, padre = voce.padre
        p = CATALOGO[padre].modello.__table__.c
        condizioni.append(t[colonna].in_(select(p.id).where(*_valide(c, padre))))
    return condizioni


def _modello(nome: str) -> type:
    return CATALOGO[nome].modello if nome in CATALOGO else _SOLO_NOME[nome]


# --- filtri ------------------------------------------------------------------------------------------------


def _bool(v: str) -> bool:
    t = v.strip().lower()
    if t in ("si", "sì", "true", "vero", "1"):
        return True
    if t in ("no", "false", "falso", "0"):
        return False
    raise RichiestaNonValida(f"«{v}» non è sì o no")


def _data(v: str) -> date:
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(v.strip()[:10], formato).date()
        except ValueError:
            continue
    raise RichiestaNonValida(f"«{v}» non è una data (AAAA-MM-GG)")


def _numero(v: str) -> Decimal:
    t = v.strip()
    try:
        return Decimal(t)  # il modello scrive i numeri con il punto
    except ArithmeticError:
        pass
    try:
        return Decimal(str(tabelle.numero_italiano(t)))
    except ValueError as e:
        raise RichiestaNonValida(f"«{v}» non è un numero") from e


def _modelli_like(v: str) -> str:
    return "%" + v.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _contiene(col, v: str):
    return func.lower(cast(col, String)).like(_modelli_like(v), escape="\\")


async def _ids_per_nome(c: Contesto, nome: str, valore: str) -> list:
    """Gli id degli oggetti di [nome] indicati per nome o codice: prima l'uguaglianza, poi «contiene»."""
    m = _modello(nome)
    sessione = c.sessione(nome) if nome in CATALOGO else c.dbn
    reali = await colonne_tabella(sessione, m.__tablename__) or frozenset()
    chiavi = [m.__table__.c[n] for n in _NOMI if n in m.__table__.c and n in reali]
    # «1ABC – Ospedale»: l'etichetta che AURA ha mostrato torna come filtro
    pezzi = [valore.strip(), *([valore.split(" – ")[0].strip()] if " – " in valore else [])]
    for prova in pezzi:
        for condizione in (or_(*[func.lower(cast(k, String)) == prova.lower() for k in chiavi]), or_(*[_contiene(k, prova) for k in chiavi])):
            ids = list((await sessione.scalars(select(m.__table__.c.id).where(condizione, *_valide(c, nome)).limit(5000))).all())
            if ids:
                return ids
    raise RichiestaNonValida(f"Nessun elemento di {nome} corrisponde a «{valore}»")


def _cerca(cols: dict[str, Colonna], campo: str, nome: str) -> Colonna:
    k = str(campo or "").strip()
    x = cols.get(k) or cols.get(k.removesuffix("_id"))
    if x is None:
        raise RichiestaNonValida(f"«{campo}» non è un campo di {nome}. Campi: {', '.join(cols)}")
    return x


def _in(col, ids: list):
    if not ids:
        return false()
    return col.in_([str(i) for i in ids] if isinstance(col.type, String) else ids)


async def _condizione(c: Contesto, nome: str, campo: str, op: str, valore: Any):
    cols = await colonne(c, nome)
    primo, _, resto = str(campo or "").partition(".")
    x = _cerca(cols, primo, nome)
    if resto:
        if not x.rif:
            raise RichiestaNonValida(f"«{primo}» non è un riferimento: non ha «{resto}»")
        altra = _tabella(c, x.rif)
        t = _modello(altra).__table__.c
        ids = (await c.sessione(altra).scalars(select(t.id).where(await _condizione(c, altra, resto, op, valore), *_valide(c, altra)))).all()
        return _in(x.col, list(ids))
    if op == "vuoto":
        return x.col.is_(None) if x.tipo != "testo" else or_(x.col.is_(None), x.col == "")
    if op == "non_vuoto":
        return x.col.is_not(None) if x.tipo != "testo" else and_(x.col.is_not(None), x.col != "")
    if valore is None or str(valore).strip() == "":
        raise RichiestaNonValida(f"Manca il valore del filtro su «{campo}»")
    if op in ("=", "!=") and "|" in str(valore):  # alternative: «ospedale|distretto»
        parti = [p for p in str(valore).split("|") if p.strip()]
        uguali = or_(*[await _condizione(c, nome, campo, "=", p) for p in parti])
        return uguali if op == "=" else ~func.coalesce(uguali, false())
    v = str(valore)
    if x.rif:
        if op not in ("=", "!=", "contiene"):
            raise RichiestaNonValida(f"Su «{campo}» si può usare solo =, !=, contiene, vuoto, non_vuoto")
        ids = _in(x.col, await _ids_per_nome(c, x.rif, v))
        return ids if op != "!=" else or_(x.col.is_(None), ~ids)
    if op == "contiene":
        return _contiene(x.col, v)
    if x.tipo == "si_no":
        b = _bool(v)
        uguale = x.col.is_(True) if b else or_(x.col.is_(False), x.col.is_(None))
        return uguale if op == "=" else ~uguale
    if x.tipo == "testo":
        if op not in ("=", "!="):
            raise RichiestaNonValida(f"«{campo}» è un testo: usa =, !=, contiene, vuoto, non_vuoto")
        col, v2 = func.lower(x.col), v.strip().lower()
    else:
        col, v2 = x.col, _numero(v) if x.tipo == "numero" else _data(v)
        if isinstance(x.col.type, DateTime):
            col = func.date(x.col)
            v2 = v2.isoformat()
    if op == "=":
        return col == v2
    if op == "!=":
        return or_(x.col.is_(None), col != v2)
    return {">": col > v2, ">=": col >= v2, "<": col < v2, "<=": col <= v2}[op]


async def _filtri(c: Contesto, nome: str, filtri: list[dict[str, Any]], testo: str | None) -> list:
    condizioni = _valide(c, nome)
    for f in filtri:
        op = str(f.get("operatore") or "=")
        if op not in OPERATORI:
            raise RichiestaNonValida(f"Operatore «{op}» non ammesso: {', '.join(OPERATORI)}")
        condizioni.append(await _condizione(c, nome, f.get("campo"), op, f.get("valore")))
    if testo:
        testuali = [x.col for x in (await colonne(c, nome)).values() if x.tipo == "testo"]
        for parola in str(testo).split()[:8]:
            condizioni.append(or_(*[_contiene(k, parola) for k in testuali]))
    return condizioni


# --- nomi dei riferimenti ----------------------------------------------------------------------------------


def _etichetta(nome: str, r: dict[str, Any]) -> str:
    """Nome breve di una riga, dalle colonne che ha."""
    def v(*campi: str) -> str:
        return next((str(r[k]) for k in campi if r.get(k) not in (None, "")), "")

    if nome == "ordini_lavoro":
        return f"OdL {int(r['numero']):02d}" + (f" – {r['oggetto'][:80]}" if r.get("oggetto") else "")
    if nome == "comuni":
        return f"{r['denominazione']} ({r['provincia']})" if r.get("provincia") else r["denominazione"]
    if nome == "ambiti":
        return f"{r['numero']} – {r['nome']}"
    if nome == "contratti":
        return f"{v('codice') or 'senza codice'} – {v('titolo', 'oggetto_breve')}"[:120]
    a, b = v("codice", "numero", "sigla", "pod"), v("denominazione", "nome", "titolo", "riferimento", "oggetto", "descrizione")
    return (f"{a} – {b}" if a and b else a or b or f"n. {r['id']}")[:120]


async def _nomi(c: Contesto, nome: str, ids: set) -> dict[str, str]:
    """id (testo) → nome, anche per le righe non più valide: un riferimento resta leggibile."""
    ids = ids - {None}
    if not ids:
        return {}
    m = _modello(nome)
    sessione = c.sessione(nome) if nome in CATALOGO else c.dbn
    reali = await colonne_tabella(sessione, m.__tablename__) or frozenset()
    t = m.__table__.c
    scelte = [t.id, *[t[n] for n in (*_NOMI, "provincia") if n in t and n in reali]]
    q = select(*scelte).where(t.id.in_(ids if isinstance(t.id.type, String) else {int(i) for i in ids}))
    if "ente_id" in t:
        q = q.where(t.ente_id == c.ente_id)
    return {str(r["id"]): _etichetta(nome, dict(r)) for r in (await sessione.execute(q)).mappings()}


async def _valori_percorso(c: Contesto, x: Colonna, resto: str, ids: set) -> dict[str, Any]:
    """Per «sede.comune»: id della sede (testo) → comune, seguendo i riferimenti uno alla volta."""
    ids = ids - {None}
    if not resto:
        return dict(await _nomi(c, x.rif, ids)) if x.rif else {str(i): i for i in ids}
    if not x.rif:
        raise RichiestaNonValida(f"«{x.nome}» non è un riferimento: non ha «{resto}»")
    altra = _tabella(c, x.rif)
    primo, _, poi = resto.partition(".")
    y = _cerca(await colonne(c, altra), primo, altra)
    t = _modello(altra).__table__.c
    if not ids:
        return {}
    chiavi = ids if isinstance(t.id.type, String) else {int(i) for i in ids}
    q = select(t.id, y.col).where(t.id.in_(chiavi))
    if "ente_id" in t:
        q = q.where(t.ente_id == c.ente_id)
    righe = (await c.sessione(altra).execute(q)).all()
    if not y.rif and not poi:
        return {str(i): _cella(v) for i, v in righe}
    dopo = await _valori_percorso(c, y, poi, {v for _, v in righe})
    return {str(i): dopo.get(str(v)) for i, v in righe}


def _cella(v: Any) -> Any:
    v = tabelle.serializza(v)
    return v[:MAX_CELLA] + "…" if isinstance(v, str) and len(v) > MAX_CELLA else v


# --- interrogazione ----------------------------------------------------------------------------------------


async def _suggerimento(c: Contesto, nome: str, filtri: list[dict[str, Any]]) -> dict[str, list]:
    """Nessuna riga: i valori presenti nelle colonne di testo filtrate, perché il modello possa correggersi."""
    uscita: dict[str, list] = {}
    cols = await colonne(c, nome)
    for f in filtri:
        x = cols.get(str(f.get("campo")))
        if x is None or x.tipo != "testo" or f.get("operatore", "=") not in ("=", "contiene"):
            continue
        valori = (await c.sessione(nome).scalars(select(x.col).where(*_valide(c, nome), x.col.is_not(None)).distinct().limit(21))).all()
        if 0 < len(valori) <= 20:  # un elenco di valori, non un campo libero
            uscita[x.nome] = [_cella(v) for v in valori]
    return uscita


async def interroga(c: Contesto, a: dict[str, Any]) -> dict[str, Any]:
    nome = _tabella(c, a.get("tabella"))
    filtri = [f for f in a.get("filtri") or [] if isinstance(f, dict)]
    condizioni = await _filtri(c, nome, filtri, a.get("testo"))
    t = _modello(nome).__table__
    s = c.sessione(nome)
    totale = await s.scalar(select(func.count()).select_from(t).where(*condizioni)) or 0
    base: dict[str, Any] = {"tabella": nome, "titolo": CATALOGO[nome].titolo, "righe_trovate": totale}
    if totale == 0:
        if valori := await _suggerimento(c, nome, filtri):
            base["valori_presenti"] = valori
        return base
    if a.get("raggruppa_per") or (a.get("funzione") or "conta") != "conta":
        return base | await _calcola(c, nome, condizioni, a)
    if a.get("funzione") == "conta":
        return base
    return base | await _righe(c, nome, condizioni, a, totale)


async def _righe(c: Contesto, nome: str, condizioni: list, a: dict[str, Any], totale: int) -> dict[str, Any]:
    cols = await colonne(c, nome)
    t = _modello(nome).__table__
    chiesti = [str(k).strip() for k in a.get("campi") or [] if str(k).strip()] or list(cols)
    percorsi: list[tuple[str, Colonna, str]] = []
    for k in chiesti:
        primo, _, resto = k.partition(".")
        percorsi.append((k, _cerca(cols, primo, nome), resto))
    usate = {x.col.name: x.col for _, x, _ in percorsi}
    q = select(t.c.id, *[col for n, col in usate.items() if n != "id"]).where(*condizioni)
    if a.get("ordina_per"):
        o = _cerca(cols, str(a["ordina_per"]), nome).col
        # i valori mancanti in fondo, in tutti e due i versi
        q = q.order_by(o.is_(None), o.desc() if a.get("decrescente") else o.asc())
    limite = max(1, min(int(a.get("limite") or RIGHE), MAX_RIGHE))
    trovate = [dict(r) for r in (await c.sessione(nome).execute(q.order_by(t.c.id).limit(limite))).mappings()]
    mappe = {k: await _valori_percorso(c, x, resto, {r[x.col.name] for r in trovate}) for k, x, resto in percorsi if x.rif or resto}
    righe = []
    for r in trovate:
        riga = {k: mappe[k].get(str(r[x.col.name])) if k in mappe else _cella(r[x.col.name]) for k, x, _ in percorsi}
        righe.append({k: v for k, v in riga.items() if v not in (None, "")} if not a.get("campi") else riga)
    mostrate = _entro(righe)
    uscita: dict[str, Any] = {"righe_mostrate": len(mostrate), "righe": mostrate}
    if len(mostrate) < totale:
        uscita["avviso"] = f"Elenco parziale: {len(mostrate)} righe su {totale}. Per totali e conteggi usa «funzione», non sommare queste righe"
    return uscita


def _entro(righe: list) -> list:
    """Le prime righe che stanno in MAX_CARATTERI (almeno una)."""
    usati, uscita = 0, []
    for r in righe:
        usati += len(json.dumps(r, ensure_ascii=False, default=str))
        if uscita and usati > MAX_CARATTERI:
            break
        uscita.append(r)
    return uscita


async def _calcola(c: Contesto, nome: str, condizioni: list, a: dict[str, Any]) -> dict[str, Any]:
    funzione = a.get("funzione") or "conta"
    if funzione not in FUNZIONI:
        raise RichiestaNonValida(f"Funzione «{funzione}» non ammessa: {', '.join(FUNZIONI)}")
    cols = await colonne(c, nome)
    t = _modello(nome).__table__
    s = c.sessione(nome)
    misure = [func.count().label("n")]
    x = None
    if funzione != "conta":
        x = _cerca(cols, str(a.get("campo_calcolo") or ""), nome)
        if x.tipo != "numero" and not (x.tipo == "data" and funzione in ("minimo", "massimo")):
            raise RichiestaNonValida(f"«{x.nome}» non è un numero: la funzione {funzione} non si può usare")
        misure += [func.count(x.col).label("k"), func.min(x.col).label("minimo"), func.max(x.col).label("massimo")]
        if x.tipo == "numero":
            misure.append(func.sum(x.col).label("somma"))
    richiesto = str(a.get("raggruppa_per") or "").strip()
    if not richiesto:
        r = dict((await s.execute(select(*misure).select_from(t).where(*condizioni))).mappings().one())
        return {"funzione": funzione, "campo": x.nome if x else None, "risultato": _valore(funzione, r), "righe_senza_valore": r["n"] - r.get("k", r["n"])}
    campo, _, parte = richiesto.partition(":")
    primo, _, resto = campo.partition(".")
    g = _cerca(cols, primo, nome)
    chiave = g.col
    if parte:
        if parte != "anno" or g.tipo != "data" or resto:
            raise RichiestaNonValida("«:anno» si può usare solo su un campo data della tabella (es. data_fine:anno)")
        chiave = extract("year", g.col)
    righe = [dict(r) for r in (await s.execute(select(chiave.label("g"), *misure).select_from(t).where(*condizioni).group_by(chiave))).mappings()]
    if g.rif or resto:
        nomi = await _valori_percorso(c, g, resto, {r["g"] for r in righe})
        for r in righe:
            r["g"] = nomi.get(str(r["g"])) if r["g"] is not None else None
    # più riferimenti con lo stesso nome (le sedi dello stesso comune) diventano un gruppo solo
    gruppi: dict[Any, dict[str, Any]] = {}
    for r in righe:
        k = _cella(r["g"]) if r["g"] not in (None, "") else "(non indicato)"
        if k not in gruppi:
            gruppi[k] = r
            continue
        z = gruppi[k]
        for m in ("n", "k", "somma"):
            if m in r:
                z[m] = (z[m] or 0) + (r[m] or 0) if z[m] is not None or r[m] is not None else None
        for m, f in (("minimo", min), ("massimo", max)):
            if m in r:
                z[m] = f([v for v in (z[m], r[m]) if v is not None], default=None)
    elenco = [{"gruppo": k, "risultato": _valore(funzione, r), "righe": r["n"]} for k, r in gruppi.items()]
    if parte:
        elenco.sort(key=lambda e: str(e["gruppo"]))
    else:
        elenco.sort(key=lambda e: (e["risultato"] is None, -e["risultato"] if isinstance(e["risultato"], int | float) else 0, str(e["gruppo"])))
    mostrati = _entro(elenco[:MAX_GRUPPI])
    uscita: dict[str, Any] = {"funzione": funzione, "campo": x.nome if x else None, "raggruppa_per": richiesto, "gruppi_trovati": len(elenco),
                              "gruppi": mostrati}  # fmt: skip
    if len(mostrati) < len(elenco):
        uscita["avviso"] = f"Elenco parziale: {len(mostrati)} gruppi su {len(elenco)}"
    return uscita


def _valore(funzione: str, r: dict[str, Any]) -> Any:
    if funzione == "conta":
        return r["n"]
    if funzione == "media":
        return round(float(r["somma"]) / r["k"], 2) if r.get("k") else None
    v = r.get(funzione)
    return round(float(v), 2) if isinstance(v, Decimal | float) else tabelle.serializza(v)
