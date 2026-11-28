/// AURA: formati dei documenti d'ufficio accettati in caricamento e scaricamento.
///
/// Costante comune (COORDINAMENTO_AGENTI.md): ovunque si caricano documenti si accettano i
/// formati Office (docx, xlsx, pptx) oltre a quelli OpenDocument (odt, ods, odp). Le stesse
/// liste sono in `common/formati.py` (API e worker) e in `converter/src/ufficio.py`: se
/// cambiano qui vanno cambiate anche lì. Estensioni minuscole, senza il punto (come le vuole
/// FilePicker).
library;

/// Testi: l'ODT è il formato di lavoro dei modelli e degli atti; il DOCX si converte.
const formatiTesto = ['odt', 'docx'];

/// Fogli di calcolo.
const formatiFoglio = ['ods', 'xlsx'];

/// Presentazioni.
const formatiPresentazione = ['odp', 'pptx'];

/// Tutti i documenti d'ufficio modificabili, OpenDocument e Office.
const formatiUfficio = [...formatiTesto, ...formatiFoglio, ...formatiPresentazione];

/// Vecchi formati binari di Office: si leggono ma non si producono.
const formatiLegacy = ['doc', 'xls', 'ppt'];

/// Formati di uscita dei documenti prodotti (atti, verbali): testo modificabile e PDF.
/// Valore inviato all'API (`formato`) ed etichetta del menu.
const formatiScaricaTesto = [
  ('odt', 'ODT (OpenDocument)'),
  ('docx', 'DOCX (Word)'),
  ('pdf', 'PDF'),
  ('pdfa', 'PDF/A'),
];

/// Estensione del file scaricato per un formato di uscita (pdfa -> pdf).
String estensioneDi(String formato) => formato.startsWith('pdf') ? 'pdf' : formato;

/// "ODT, DOCX, ..." per i testi d'aiuto.
String elencoFormati(Iterable<String> estensioni) => estensioni.map((e) => e.toUpperCase()).join(', ');
