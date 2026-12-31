# Manutenzione: autorizzazioni, registri degli impianti, documenti (23/12/2026)

## Confine (utente, 24/12/2026)
- **Impianti censiti** (ascensori, terra, ATEX, elettrici, fulmini, PED, F-gas, UTA): AURA tiene mappatura e documentazione (dichiarazione di conformità,
  libretto…). Le verifiche periodiche e le manutenzioni stanno nel gestionale tecnico dell'ente: niente termini.
- **Non in AURA** (utente, 25/12/2026): sanificazioni dell'acqua, svuotamento delle fosse, verifiche delle cabine, elenco dei locali medici.
- **Locali medici**: una riga per planimetria o verbale (`locali_medici.py`); i gruppi sono nei DWG, le verifiche le fanno ditte esterne.
- **F-gas**: oggetti e dichiarazioni annuali, senza termine proposto (quella all'ISPRA è superata dalla Banca dati del D.P.R. 146/2018).
- **DICO o DIRI** per tutti gli impianti: `documenti.VALE_ANCHE`.
- **Pratiche degli edifici** (AUA, scarichi, INAIL, CRITER; acque a uso umano): stanno in AURA, con le scadenze, per sede o padiglione.

## Gruppi della pagina
Sedi (Sedi, Padiglioni) · Fascicolo · Nuovi impianti · Autorizzazioni (AUA, scarichi: un solo permesso) ·
Impianti elettrici (Ascensori, Impianti di terra, ATEX, illuminazione, IRAI, quadri, fulmini, UPS e gruppi) · Impianti meccanici (INAIL, PED, Apparecchi di sollevamento, CRITER, F-gas, UTA) · Sanità (Locali medici,
Acque a uso umano, Registro eventi, Accreditamento) · Referenti. `ManutenzionePage.gruppi`; una prova controlla che coincidano con `voci_menu.dart`.

## Un solo motore
`common/manutenzione/base.py`: ogni registro è un modulo con `TABELLE` (lista di `Tabella`), raccolti da `registri.py`. La griglia di
Patrimonio li legge, scrive, importa ed esporta senza altro codice; il permesso è quello della scheda del menu. Le date calcolate
sono di sola lettura e si rifanno sempre da capo dallo storico valido: correzioni ed eliminazioni tornano giuste.
`tecnici.py` ha gli impianti censiti, `fgas.py` le apparecchiature con F-gas, `inail.py` le pratiche. `Tabella.attesi` elenca i documenti che ogni
impianto dovrebbe avere: `documenti.aggiorna_documenti` riscrive «presenti» e «mancanti» a ogni caricamento, rimozione o cambio di tipo.
Un registro nuovo: modulo, riga in `registri.py`, voce in `common/gruppi.py` e `voci_menu.dart`, pagina, migrazione
(`deploy/manutenzione/ddl_registri.py` scrive la base), guida del sito.

## Cartelle dell'archivio
Ogni ambito ha il suo percorso (`ambiti.percorso_manutenzione`) e replica le stesse cartelle: `archivio.CARTELLE` (materia → cartella).
Dentro ci sono le cartelle delle sedi; più sotto le suddivisioni sono libere. Dall'inventario di un ambito (70.774 file):
- il codice della sede non è sempre all'inizio: «1ABC città», «d_1ABC città via» o «d1ABC città via» (d distretto, t territorio: la categoria della sede),
  «1ABC - Ospedale», «Ospedale città UPS/1ABC-UPS0001»; `indice` lo cerca nei nomi di cartelle e file fino a quattro livelli;
- alcune materie sono divise per attività o per anno (legionella, locali medici, AUA): lì una sede ha più cartelle e file sparsi, e resta un
  gruppo di «altre cartelle» che si aprono a mano;
- cartella nuova (`cartella_sede`): il nome che la sede ha già nelle altre cartelle dell'ambito; altrimenti codice e comune per gli ospedali,
  prefisso, codice e denominazione per distretti e territorio.
- **Impianti di terra** (24/12/2026): cartella distinta `ImpiantiTerra`, che AURA crea al primo documento. Le pratiche INAIL vanno nella cartella
  dell'impianto che riguardano (terra, fulmini), le altre e le attrezzature a pressione in `INAIL`.
- Un file caricato va nella cartella della sede o in un'altra sua cartella scelta da chi carica.
- Togliendo un documento il file resta; si cancella solo se l'utente lo chiede e nessun'altra riga lo usa.
- Ogni ambito può avere la sua condivisione (`AURA_ARCHIVI_RETE`), anche con la lettera del disco degli uffici.
- Una materia senza cartella non si archivia: messaggio chiaro, nessuna cartella inventata.
- Il percorso resta scritto nella riga di `mt_documenti`: cambiare regola vale solo per i file nuovi.
- La sotto-scheda «Documenti» (`archivio.PAGINE`) mostra il contenuto delle cartelle in sola lettura, compresa `VVF` in Prev. incendi.

## Stato per sede
Rosso, giallo, verde, grigio (`stato.py`). Verde solo se tutte le date sono lontane e nessuna riga è senza data o incompleta.

## Scadenze e fascicolo
`stato.elenco` riunisce le scadenze di tutti i registri; la rotta `/manutenzione/scadenze` aggiunge i rinnovi di Prev. incendi. Il fascicolo di un
padiglione comprende anche le righe senza padiglione, che valgono per tutta la sede.

## Scaricamento delle tabelle
Regola generale di AURA: ogni finestra con una tabella si scarica in Excel, OpenDocument e CSV con «Usa» (vedi CONTRIBUTING.md).

Se l'elenco è tagliato, «Scarica» chiede righe visibili o tutte.

## Legionella (25/12/2026)
- Regole: DGR Emilia-Romagna 828/2017 (`acqua.py`). Campionamento ogni 6 mesi; 3 a rischio molto elevato e per i riuniti odontoiatrici, 2 le torri. Il team locale legionella può
  solo stringere (`tll_mesi`, periodo e motivo). Le azioni sono indicazioni: decide il team.
- `rapporti_acqua.py` legge i PDF della cartella `Legionella` cercando le etichette, senza IA; OCR se il PDF è un'immagine. Niente si salva senza la conferma
  dell'operatore. Serve la prova su rapporti veri: ogni laboratorio impagina a modo suo.
- `registro_eventi.py`: eventi e azioni; il foglio Excel ha le stesse colonne in lettura e in scrittura. Mai dati di pazienti.

## Referenti e sottoscrizioni (25/12/2026)
Il worker, dalle 7, manda le richieste con la data raggiunta; al più due solleciti ogni 15 giorni. Senza data o senza posta dell'ente non parte niente. Alla firma, con
protocollo, risultano sottoscritte solo le planimetrie non cambiate dopo l'invio. Si allegano i PDF che il worker vede, fino a 10 MB.

## Generatori e registri collegati
`criter.collega_pressione`: vapore → riga in PED; acqua calda, oltre 35 kW complessivi → denuncia INAIL «da presentare», senza termine e una volta sola.

## Pratiche INAIL e impianti (0235, 31/12/2026)
Decisione dell'utente: una sede ha n pratiche; una pratica ha n impianti **della stessa tipologia**; un impianto può stare in più pratiche (la vecchia scaduta e la nuova,
rinnovata con un generatore di calore in più). Il legame è `mt_inail_impianti` (`common/manutenzione/inail_impianti.py`): pratica, registro, riga; togliere chiude la riga.
- «Riguarda» decide il registro: riscaldamento → impianti termici di CRITER (con i loro generatori), pressione → PED, sollevamento, terra, fulmini, ATEX; «altro» nessuno.
- Stessa sede e stessa tipologia; con collegamenti non si cambiano la sede (né della pratica né dell'impianto) e «Riguarda». Stato «scaduta»: chiusa, non conta come valida.
- `GET` e `PUT /manutenzione/inail/legami` dai due lati, sezione nella scheda singola (`pratiche_inail.dart`); serve anche il permesso su INAIL.
- La denuncia che AURA prepara da CRITER è già collegata al suo impianto. `n_impianti` lo scrive AURA. La 0235 sposta `pratica_inail_id` (0234) nella tabella e lo toglie.

Il controllo «Impianti senza una pratica INAIL» guarda gli impianti uno per uno e raggruppa per sede.

## Da non fare
Nessuna password dei portali (INAIL, catasto termico, F-gas, dogane), nessun accesso automatico: l'invio lo fa la persona.
