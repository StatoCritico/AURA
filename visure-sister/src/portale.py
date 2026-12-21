# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 zornade (https://zornade.com) – visura-api
# Copyright (C) 2026 AUSL della Romagna – AURA, versione modificata
#
# Derivato da visura-api di zornade (https://github.com/zornade/visura-api), AGPL-3.0-only.
# AGPL §13: chi offre in rete una versione modificata deve renderne disponibile il sorgente.
"""Pagine, testi e selettori del portale dell'Agenzia delle Entrate. UNICO modulo da toccare
quando il portale cambia: ogni valore sta su una riga, così correggere un selettore è una
modifica di una riga.

Legenda dei commenti:
- «da visura-api»: valore usato da visura-api (zornade) su SISTER, verificato da loro con il
  login SPID/SISTER nominale; resta DA VERIFICARE nel nostro percorso (accesso dall'area
  riservata e convenzione dell'ente).
- «ipotesi»: ricostruito dalla conoscenza dei flussi di SISTER e dell'area riservata, mai
  visto dal vero.
- «visto il 19/12/2026»: confermato nella ricognizione reale con l'utente (Chrome, SPID
  personale, canale personale). Senza la scritta DA VERIFICARE.
Il resto è DA VERIFICARE finché una ricognizione non lo conferma.

I selettori sono stringhe di Playwright (CSS, `text=...`, `:has-text()`...). Dove c'è una
tupla si provano in ordine e vale il primo presente nella pagina.
"""

from __future__ import annotations

from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Indirizzi
# ---------------------------------------------------------------------------

# Pagina di accesso all'area riservata (SPID, CIE, CNS, Fisconline/Entratel/SISTER)
# (linguette role=tab: SPID #tab-1, CIE #tab-2, CNS #tab-3, Fisconline/Entratel #tab-4, Sister #tab-5)
URL_ACCESSO = "https://iampe.agenziaentrate.gov.it/sam/UI/Login?realm=/agenziaentrate"  # visto il 19/12/2026
# Uscita dall'area riservata (chiude la sessione dell'identità digitale)
URL_ESCI_AREA_RISERVATA = "https://iampe.agenziaentrate.gov.it/sam/UI/Logout?realm=/agenziaentrate"  # visto il 19/12/2026
# Home dell'area riservata dopo l'accesso
URL_HOME_AREA_RISERVATA = "https://portale.agenziaentrate.gov.it/PortaleWeb/home"  # visto il 19/12/2026
# «Cambia utenza di lavoro»: da qui l'operatore sceglie di lavorare per conto dell'ente
URL_CAMBIA_UTENZA = "https://portale.agenziaentrate.gov.it/PortaleWeb/cambiautenza"  # visto il 19/12/2026
# Chiude la sessione SISTER rimasta aperta (SISTER ammette una sola sessione per utente)
URL_SISTER_CHIUDI_SESSIONI = "https://sister3.agenziaentrate.gov.it/Servizi/CloseSessionsSis"  # da visura-api – DA VERIFICARE
# Home di SISTER (usata dal keep-alive del canale sister)
URL_SISTER_HOME = "https://sister3.agenziaentrate.gov.it/Servizi/"  # ipotesi – DA VERIFICARE
# Visura per immobile (Consultazioni e certificazioni → Visure catastali → per immobile)
URL_SISTER_VISURA_IMMOBILE = "https://sister3.agenziaentrate.gov.it/Visure/SceltaServizio.do?tipo=/T/TM/VCVC_"  # da visura-api – DA VERIFICARE
# Visura planimetrica (planimetrie ed elaborato planimetrico)
URL_SISTER_PLANIMETRIE = "https://sister3.agenziaentrate.gov.it/Visure/SceltaServizio.do?tipo=/T/TM/VPVP_"  # ipotesi – DA VERIFICARE
# Visura/estratto di mappa
URL_SISTER_MAPPA = "https://sister3.agenziaentrate.gov.it/Visure/SceltaServizio.do?tipo=/T/TM/VMVM_"  # ipotesi – DA VERIFICARE
# Estratto di mappa vettoriale (CXF/DXF)
URL_SISTER_MAPPA_VETTORIALE = "https://sister3.agenziaentrate.gov.it/Visure/SceltaServizio.do?tipo=/T/TM/VEVE_"  # ipotesi – DA VERIFICARE
# Consultazione personale (immobili intestati all'utente che ha fatto l'accesso): porta alla
# nota informativa /territorio/consultazioni/Avviso.do
URL_PERSONALE = "https://telematici.agenziaentrate.gov.it/Servizi/Dispatcher?type=D&func=TCP&menu=AGT"  # visto il 19/12/2026
# Pagina leggera per il keep-alive del canale personale
URL_PERSONALE_KEEPALIVE = URL_HOME_AREA_RISERVATA  # visto il 19/12/2026

# ---------------------------------------------------------------------------
# Riconoscimento dello stato della sessione
# ---------------------------------------------------------------------------

# Canale sister: siamo dentro SISTER (dopo la scelta della convenzione fatta dall'utente)
PRONTA_SISTER_URL = r"^https://sister\d*\.agenziaentrate\.gov\.it/"  # ipotesi – DA VERIFICARE
PRONTA_SISTER_TESTI = ("Consultazioni e certificazioni", "Visure catastali")  # da visura-api – DA VERIFICARE
# Canale personale: home dell'area riservata (o le pagine della Consultazione personale)
PRONTA_PERSONALE_URL = r"^https://(portale\.agenziaentrate\.gov\.it/PortaleWeb/|telematici\.agenziaentrate\.gov\.it/(territorio|Servizi)/)"  # visto il 19/12/2026
PRONTA_PERSONALE_TESTI = ()  # basta l'indirizzo (vuoto = nessun testo richiesto)
# Pagine che dicono che la sessione non vale più
TESTI_SESSIONE_SCADUTA = ("Sessione scaduta", "sessione è scaduta", "sessione e' scaduta", "Effettua nuovamente l'accesso")  # ipotesi – DA VERIFICARE
URL_SESSIONE_SCADUTA = r"/sam/UI/Login|sessionExpired|SessioneScaduta"  # ipotesi – DA VERIFICARE
# SISTER: utente già in sessione su un'altra postazione
TESTI_UTENTE_IN_SESSIONE = ("Utente gia' in sessione", "Utente già in sessione")  # da visura-api – DA VERIFICARE
URL_UTENTE_IN_SESSIONE = r"error_locked\.jsp"  # da visura-api – DA VERIFICARE

# ---------------------------------------------------------------------------
# Uscita
# ---------------------------------------------------------------------------

SEL_ESCI = (  # da visura-api – DA VERIFICARE
    "input[value='Esci']",
    "button:has-text('Esci')",
    "a:has-text('Esci')",
    "input[type='submit'][value*='Esci']",
    "*[onclick*='logout']",
)

# ---------------------------------------------------------------------------
# SISTER: modulo di ricerca per immobile (lo stesso per visure, planimetrie e mappe – ipotesi)
# ---------------------------------------------------------------------------

SEL_CONFERMA_LETTURA = "a:has-text('Conferma Lettura')"  # da visura-api – DA VERIFICARE
SEL_PROVINCIA = "select[name='listacom']"  # da visura-api – DA VERIFICARE
SEL_APPLICA_PROVINCIA = "input[type='submit'][value='Applica']"  # da visura-api – DA VERIFICARE
SEL_LINK_IMMOBILE = "a:text-is('Immobile')"  # da visura-api (link «Immobile») – DA VERIFICARE
SEL_TIPO_CATASTO = "select[name='tipoCatasto']"  # da visura-api, valori T/F – DA VERIFICARE
SEL_COMUNE = "select[name='denomComune']"  # da visura-api, valori «BELFIORE#NOME#0#0» – DA VERIFICARE
SEL_APRI_SEZIONE = "input[name='selSezione'][value='scegli la sezione']"  # da visura-api – DA VERIFICARE
SEL_SEZIONE = "select[name='sezione']"  # da visura-api – DA VERIFICARE
SEL_FOGLIO = "input[name='foglio']"  # da visura-api – DA VERIFICARE
SEL_PARTICELLA = "input[name='particella1']"  # da visura-api – DA VERIFICARE
SEL_SUBALTERNO = "input[name='subalterno1']"  # da visura-api – DA VERIFICARE
SEL_RICERCA = "input[name='scelta'][value='Ricerca']"  # da visura-api – DA VERIFICARE
SEL_CONFERMA_ASSENZA_SUB = "input[name='confAssSub'][value='Conferma']"  # da visura-api – DA VERIFICARE
TESTO_NESSUNA_CORRISPONDENZA = "NESSUNA CORRISPONDENZA TROVATA"  # da visura-api – DA VERIFICARE
SEL_TABELLA_IMMOBILI = "table.listaIsp4"  # da visura-api – DA VERIFICARE
SEL_RIGHE_IMMOBILI = "table.listaIsp4 tr:has(td)"  # ipotesi – DA VERIFICARE
SEL_SCELTA_RIGA = "input[type='radio'], input[type='checkbox']"  # ipotesi (dentro la riga) – DA VERIFICARE
# Intestazioni di colonna della tabella degli immobili (per trovare la riga giusta)
COLONNE_IMMOBILI = {  # da visura-api (Foglio, Particella) e ipotesi – DA VERIFICARE
    "foglio": ("Foglio",),
    "particella": ("Particella", "Numero"),
    "subalterno": ("Sub", "Subalterno"),
    "sezione": ("Sezione", "Sez"),
    "comune": ("Comune",),
    "catasto": ("Catasto",),
    "provincia": ("Provincia", "Prov"),
    "belfiore": ("Codice comune", "Cod. comune"),
}

# ---------------------------------------------------------------------------
# SISTER: visura per immobile (attuale/storica, PDF/XML)
# ---------------------------------------------------------------------------

SEL_BOTTONE_VISURA_IMMOBILE = "input[type='submit'][value='Visura per immobile']"  # ipotesi – DA VERIFICARE
SEL_TIPO_VISURA_ATTUALE = "input[type='radio'][name='tipoVisura'][value='A']"  # ipotesi («Attuale») – DA VERIFICARE
SEL_TIPO_VISURA_STORICA = "input[type='radio'][name='tipoVisura'][value='S']"  # ipotesi («Storica») – DA VERIFICARE
SEL_FORMATO = "select[name='formato']"  # ipotesi (PDF/XML; XML solo per i convenzionati) – DA VERIFICARE
VALORE_FORMATO_PDF = "PDF"  # ipotesi – DA VERIFICARE
VALORE_FORMATO_XML = "XML"  # ipotesi – DA VERIFICARE
SEL_INOLTRA = "input[type='submit'][value='Inoltra']"  # ipotesi – DA VERIFICARE
# Se il documento non parte subito ma compare una pagina con un collegamento
SEL_APRI_DOCUMENTO = ("a:has-text('Apri')", "a:has-text('Scarica')", "input[value='Salva']")  # ipotesi – DA VERIFICARE

# ---------------------------------------------------------------------------
# SISTER: visura planimetrica (planimetrie dei subalterni, elaborato planimetrico)
# ---------------------------------------------------------------------------

SEL_BOTTONE_PLANIMETRIE = "input[type='submit'][value='Planimetrie']"  # ipotesi – DA VERIFICARE
SEL_DICHIARAZIONE_TITOLO = "input[type='checkbox'][name='dichiarazione']"  # ipotesi (dichiarazione di legittimazione) – DA VERIFICARE
SEL_LINK_PLANIMETRIA = "a:has-text('Planimetria')"  # ipotesi (uno per planimetria) – DA VERIFICARE
SEL_LINK_ELABORATO = "a:has-text('Elaborato planimetrico')"  # ipotesi – DA VERIFICARE

# ---------------------------------------------------------------------------
# SISTER: mappa (visura/estratto di mappa e export vettoriale)
# ---------------------------------------------------------------------------

SEL_BOTTONE_MAPPA = "input[type='submit'][value='Visura di mappa']"  # ipotesi – DA VERIFICARE
SEL_FORMATO_VETTORIALE = "select[name='formatoMappa']"  # ipotesi – DA VERIFICARE
VALORE_FORMATO_VETTORIALE = "CXF"  # ipotesi (in alternativa DXF) – DA VERIFICARE
SEL_BOTTONE_MAPPA_VETTORIALE = "input[type='submit'][value='Estratto vettoriale']"  # ipotesi – DA VERIFICARE

# ---------------------------------------------------------------------------
# Consultazione personale (canale personale) – ricognizione del 19/12/2026
# ---------------------------------------------------------------------------
# Percorso: Dispatcher → nota informativa (Conferma lettura) → Omonimi (Ricerca province) →
# Elenco Province (per ogni provincia il pulsante Immobili) → ElencoImmobili.do (per ogni riga
# il pulsante Seleziona) → modale #modal_vis: Ricerca (visura per immobile → VisuraImmobile.do:
# Attuale / Storica Analitica / Storica Sintetica), Stampa A3/A4 della visura planimetrica
# (#bv1/#bv2, disabilitati per i terreni), Stampa A3/A4 della visura di mappa (#bm1/#bm2,
# disabilitati per i fabbricati). Documenti solo in PDF; niente elaborato né export vettoriale.
# 20/12/2026: sul portale reale i pulsanti di invio sono <button type=submit> (pagina Omonimi): i selettori
# dei pulsanti accettano sia <input type=submit> sia <button>.

SEL_PERSONALE_CONFERMA_LETTURA = "input[value='Conferma lettura' i], button:has-text('Conferma lettura'), a:has-text('Conferma lettura')"  # visto il 19/12/2026 (Avviso.do)
# 21/12/2026 (ricognizione con l'accesso da incaricato di un ente): la pagina degli omonimi (ElencoOmonimi, tabella
# Codice fiscale | Denominazione | Sede | Azioni) ha un pulsante «Ricerca» per denominazione:
# <button type=submit name=submit value=Ricerca onclick='add_omonimoSel("id~0~DENOMINAZIONE~SEDE~CF")'>
SEL_PERSONALE_OMONIMO = "button[onclick*='add_omonimoSel']"  # visto il 21/12/2026 (uno per denominazione)
RE_PERSONALE_OMONIMO = r"add_omonimoSel\(\s*[\"']([^\"']*)[\"']"  # visto il 21/12/2026: id~0~denominazione~sede~codice fiscale
SEL_PERSONALE_RICERCA_PROVINCE = "input[type='submit'][title='Ricerca province'], button[title='Ricerca province'], button[name='submit'][value='Ricerca']"  # visto il 20/12/2026: <button type=submit name=submit title="Ricerca province" value="Ricerca"> (ElencoOmonimi.do)
SEL_PERSONALE_IMMOBILI_PROVINCIA = "input[type='submit'][title^='Immobili ricadenti nella provincia selezionata'], button[title^='Immobili ricadenti nella provincia selezionata']"  # visto il 19/12/2026 (uno per provincia); <input> o <button>
SEL_PERSONALE_RIGA_PROVINCIA = "tr"  # la riga che contiene il pulsante Immobili (prima cella = Provincia) – visto il 19/12/2026
SEL_PERSONALE_INDIETRO = "input[type='submit'][value='Indietro'], input[type='button'][value='Indietro'], button[value='Indietro'], button:has-text('Indietro')"  # visto il 19/12/2026; <input> o <button>
SEL_PERSONALE_FORM_IMMOBILI = "form#elenco_immobili"  # visto il 19/12/2026 (ElencoImmobili.do, POST)
SEL_PERSONALE_TOTALE_IMMOBILI = "#elencImmobTot"  # visto il 21/12/2026: righe in tutto (nessuna paginazione vista)
# Pagina delle province (21/12/2026): per riga anche «Ricerca comuni» (ElencoComuni.do) e la visura per soggetto della
# provincia, analitica o sintetica (pronta subito, poi nell'Archivio richieste per una settimana)
SEL_PERSONALE_VISURA_SOGGETTO = {  # visto il 21/12/2026
    "sintetica": "button[value='Visura per Soggetto Sintetica']",  # visto il 21/12/2026
    "analitica": "button[value='Visura per Soggetto Analitica']",  # visto il 21/12/2026
}
URL_PERSONALE_ARCHIVIO = "https://telematici.agenziaentrate.gov.it/territorio/consultazioni/ArchivioRichieste.do"  # visto il 21/12/2026
SEL_PERSONALE_SELEZIONA = "form#elenco_immobili [type='button'][onclick*='setHiddenFields']"  # visto il 21/12/2026: solo «Seleziona» (type=button); «Ispezione Ipotecaria» è type=submit con la stessa funzione
# onclick='setHiddenFields("100001#100001#F#12#345#H199##1# #RAVENNA","F")'
# = idImmobile # id # catasto # foglio # particella # belfiore # sezione # subalterno # ? # comune
# 21/12/2026: il valore può contenere un apostrofo (comune «FORLI'»): si chiude con la stessa virgoletta con cui si apre
RE_PERSONALE_IMMOBILE = r"setHiddenFields\(\s*([\"'])(.*?)\1\s*,\s*[\"']([FT])[\"']"  # visto il 21/12/2026
CAMPI_PERSONALE_IMMOBILE = ("id_immobile", "id", "catasto", "foglio", "particella", "belfiore", "sezione", "subalterno", "altro", "comune")  # visto il 19/12/2026
SEL_PERSONALE_MODALE = "#modal_vis"  # visto il 19/12/2026
SEL_PERSONALE_ATTESA = "#modal-spinner"  # visto il 19/12/2026 (spinner)
SEL_PERSONALE_VISURA_IMMOBILE = "#modal_vis input[type='submit'][title^='Consente di richiedere la visura'], #modal_vis button[title^='Consente di richiedere la visura']"  # visto il 19/12/2026 (pulsante «Ricerca»); <input> o <button>
SEL_PERSONALE_FORM_VISURA = "form[name='VisuraImmobileForm']"  # visto il 19/12/2026 (VisuraImmobile.do)
SEL_PERSONALE_ATTUALE = "form[name='VisuraImmobileForm'] input[type='submit'][value='Attuale'], form[name='VisuraImmobileForm'] button[value='Attuale'], form[name='VisuraImmobileForm'] button:has-text('Attuale')"  # visto il 19/12/2026; <input> o <button>
SEL_PERSONALE_STORICA = {  # visto il 19/12/2026; periodo (ggDal/mmDal/annoDal, ggAl/mmAl/annoAl) vuoto = intero
    "analitica": "form[name='VisuraImmobileForm'] input[type='submit'][value='Storica Analitica'], form[name='VisuraImmobileForm'] button[value='Storica Analitica'], form[name='VisuraImmobileForm'] button:has-text('Storica Analitica')",
    "sintetica": "form[name='VisuraImmobileForm'] input[type='submit'][value='Storica Sintetica'], form[name='VisuraImmobileForm'] button[value='Storica Sintetica'], form[name='VisuraImmobileForm'] button:has-text('Storica Sintetica')",
}
SEL_PERSONALE_PLANIMETRIA = "#modal_vis #bv2"  # visto il 19/12/2026 – Stampa A4 (#bv1 = A3)
SEL_PERSONALE_MAPPA = "#modal_vis #bm2"  # visto il 19/12/2026 – Stampa A4 (#bm1 = A3)
# Pulsante in alto: i documenti richiesti restano lì una settimana (ripiego se il PDF non arriva)
SEL_PERSONALE_DOCUMENTI_RICHIESTI = "input[value='Documenti richiesti' i], button:has-text('Documenti richiesti'), a:has-text('Documenti richiesti')"  # visto il 19/12/2026
# Nella pagina «Documenti richiesti»: il collegamento del documento più recente (prima riga)
# 21/12/2026: ArchivioRichieste.do, colonne Richiesta del | Oggetto | Stato (Espletata, Prelevata, Non evadibile) |
# Azioni; pulsanti <button type=submit name=submit value=Apri onclick="set_hidden('<id>#<stato>')">, nessun link
SEL_PERSONALE_DOCUMENTO_RECENTE = ("table tr:has(td) button[value='Apri']", "table tr:has(td) input[type='submit'][value='Apri']")  # visto il 21/12/2026
ATTESA_PRIMA_DEL_RIPIEGO_S = 25  # secondi senza pagina CheckRichiesta né download prima di provare «Documenti richiesti»

# Dopo il submit (Attuale/Storica, Stampa A4...) il portale apre, in 2-5 s, la pagina
# GET /territorio/CheckRichiesta?par=VP&idRichiesta=<n>&valRip=&uffSIT=<1|vuoto>, titolo
# «Consultazione Richieste», con il form #form_richieste (pulsanti Apri, Salva, Indietro).
# POST del form con metodo=Salva → 200 application/pdf, Content-Disposition attachment.
RE_PERSONALE_CHECK_RICHIESTA = r"/territorio/CheckRichiesta"  # visto il 19/12/2026
TESTO_RICHIESTA_PRONTA = "Il documento richiesto è pronto"  # visto il 19/12/2026
TESTI_RICHIESTA_ERRORE = ("errore", "non è stato possibile", "impossibile", "non disponibile", "non evadibile")  # ipotesi – DA VERIFICARE
# 21/12/2026: per la visura di mappa CheckRichiesta dice «Il documento richiesto non è stato ancora prodotto» e il PDF
# arriva nell'archivio dopo ~45 s («Espletata»): è un'attesa, non un errore
TESTO_RICHIESTA_IN_PRODUZIONE = "non è stato ancora prodotto"  # visto il 21/12/2026
RICARICA_RICHIESTA_S = 5  # secondi tra un controllo e l'altro se il documento è in elaborazione
SEL_PERSONALE_FORM_RICHIESTE = "form#form_richieste"  # visto il 19/12/2026 (IndietroStampaForm)
PERSONALE_AZIONE_SALVA = "/territorio/consultazioni/ConsultazioneRichieste.do"  # visto il 19/12/2026
PERSONALE_CAMPO_METODO = "metodo"  # visto il 19/12/2026
PERSONALE_METODO_SALVA = "Salva"  # visto il 19/12/2026 (vale anche «Apri»)
SEL_PERSONALE_SALVA = "form#form_richieste button[name='metodo']:has-text('Salva')"  # visto il 19/12/2026 (ripiego: download)
SEL_PERSONALE_INDIETRO_RICHIESTA = "form#form_richieste button[name='submit']:has-text('Indietro')"  # visto il 19/12/2026 (torna all'elenco immobili)

# ---------------------------------------------------------------------------
# Ricette: come si ottiene ogni documento in ogni canale
# ---------------------------------------------------------------------------
# Passi (eseguiti da src/flussi.py, in ordine):
#   ("clic", sel)               clic obbligatorio (se manca → documento non disponibile)
#   ("clic_se_c_e", sel)        clic solo se l'elemento c'è
#   ("spunta_se_c_e", sel)      spunta una casella se c'è
#   ("seleziona", sel, valore)  scelta in un menu (se manca → documento non disponibile)
#   ("scarica", sel)            clic su OGNI elemento trovato e cattura di ogni documento (≥ 1)
#   ("richiesta", sel)          (personale) clic, poi pagina CheckRichiesta → POST «Salva» → PDF
#   sel può essere un dizionario di varianti (es. storica analitica/sintetica): vale la variante scelta
# `ricerca`: prima dei passi si apre `url` e si compila il modulo di ricerca per immobile
# (SISTER) oppure si apre la modale dell'immobile dall'elenco (personale).
# `catasti`: per quali catasti il documento esiste (le planimetrie solo per i fabbricati).


@dataclass(frozen=True)
class Ricetta:
    url: str
    passi: tuple = ()
    ricerca: bool = True
    catasti: tuple = ("F", "T")
    nota_non_disponibile: str = ""


_SCARICA = ("scarica", SEL_INOLTRA)

RICETTE: dict[str, dict[str, Ricetta | None]] = {
    "sister": {
        "attuale_pdf": Ricetta(URL_SISTER_VISURA_IMMOBILE, (("clic", SEL_BOTTONE_VISURA_IMMOBILE), ("clic", SEL_TIPO_VISURA_ATTUALE), ("seleziona", SEL_FORMATO, VALORE_FORMATO_PDF), _SCARICA)),
        "attuale_xml": Ricetta(URL_SISTER_VISURA_IMMOBILE, (("clic", SEL_BOTTONE_VISURA_IMMOBILE), ("clic", SEL_TIPO_VISURA_ATTUALE), ("seleziona", SEL_FORMATO, VALORE_FORMATO_XML), _SCARICA)),
        "storica_pdf": Ricetta(URL_SISTER_VISURA_IMMOBILE, (("clic", SEL_BOTTONE_VISURA_IMMOBILE), ("clic", SEL_TIPO_VISURA_STORICA), ("seleziona", SEL_FORMATO, VALORE_FORMATO_PDF), _SCARICA)),
        "storica_xml": Ricetta(URL_SISTER_VISURA_IMMOBILE, (("clic", SEL_BOTTONE_VISURA_IMMOBILE), ("clic", SEL_TIPO_VISURA_STORICA), ("seleziona", SEL_FORMATO, VALORE_FORMATO_XML), _SCARICA)),
        "planimetria": Ricetta(URL_SISTER_PLANIMETRIE, (("clic", SEL_BOTTONE_PLANIMETRIE), ("spunta_se_c_e", SEL_DICHIARAZIONE_TITOLO), ("scarica", SEL_LINK_PLANIMETRIA)), catasti=("F",), nota_non_disponibile="le planimetrie esistono solo per i fabbricati"),
        "elaborato": Ricetta(URL_SISTER_PLANIMETRIE, (("clic", SEL_BOTTONE_PLANIMETRIE), ("spunta_se_c_e", SEL_DICHIARAZIONE_TITOLO), ("scarica", SEL_LINK_ELABORATO)), catasti=("F",), nota_non_disponibile="l'elaborato planimetrico esiste solo per i fabbricati"),
        "mappa": Ricetta(URL_SISTER_MAPPA, (("scarica", SEL_BOTTONE_MAPPA),)),
        "mappa_vettoriale": Ricetta(URL_SISTER_MAPPA_VETTORIALE, (("seleziona", SEL_FORMATO_VETTORIALE, VALORE_FORMATO_VETTORIALE), ("scarica", SEL_BOTTONE_MAPPA_VETTORIALE))),
    },
    "personale": {
        # Ricetta.ricerca = apri la modale #modal_vis dell'immobile (flussi.apri_immobile_personale)
        "attuale_pdf": Ricetta(URL_PERSONALE, (("clic", SEL_PERSONALE_VISURA_IMMOBILE), ("richiesta", SEL_PERSONALE_ATTUALE))),
        "attuale_xml": None,  # solo PDF nella Consultazione personale (visto il 19/12/2026)
        "storica_pdf": Ricetta(URL_PERSONALE, (("clic", SEL_PERSONALE_VISURA_IMMOBILE), ("richiesta", SEL_PERSONALE_STORICA))),
        "storica_xml": None,
        "planimetria": Ricetta(URL_PERSONALE, (("richiesta", SEL_PERSONALE_PLANIMETRIA),), catasti=("F",), nota_non_disponibile="le planimetrie esistono solo per i fabbricati"),
        "elaborato": None,  # non esiste nella Consultazione personale (visto il 19/12/2026)
        "mappa": Ricetta(URL_PERSONALE, (("richiesta", SEL_PERSONALE_MAPPA),), catasti=("T",), nota_non_disponibile="nella Consultazione personale la visura di mappa c'è solo per i terreni"),
        "mappa_vettoriale": None,  # non esiste nella Consultazione personale (visto il 19/12/2026)
    },
}

DOCUMENTI = ("attuale_pdf", "attuale_xml", "storica_pdf", "storica_xml", "planimetria", "elaborato", "mappa", "mappa_vettoriale")

# Tipi dei documenti riconosciuti nelle risposte del portale
TIPI_DOCUMENTO = ("application/pdf", "application/xml", "text/xml", "application/zip", "application/octet-stream", "application/x-zip-compressed", "application/dxf", "image/vnd.dxf")

