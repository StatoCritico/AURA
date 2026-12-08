import '../guida.dart';

/// Intestazioni consigliate per i file Excel, LibreOffice Calc e CSV dei RUP, nell'ordine. Un test
/// Python (common/tests/test_rup_formati.py) controlla che il lettore le riconosca tutte
/// (common/contratti/rup_formati.py, SINONIMI): se cambiano qui, cambiano anche lì.
const intestazioniRup = [
  'Titolo',
  'Nome',
  'Cognome',
  'Sesso',
  'Luogo di nascita',
  'Data di nascita',
  'Codice fiscale',
  'Unità operativa',
  'E-mail',
];

/// Titoli delle parti della guida (li cerca il test della pagina).
const titoliGuidaRup = [
  'Formati accettati',
  'Word o LibreOffice Writer: il testo «Il sottoscritto…»',
  'Excel, LibreOffice Calc o CSV: una riga per RUP',
  'Importazione o Aggiornamento',
  'Righe e blocchi non riconosciuti',
];

/// Guida «Come preparare il file» della finestra «Importa o aggiorna RUP» (pulsante «?» accanto alla
/// scelta del file e modalità guida). Unica fonte del testo: le istruzioni dell'aggiornamento
/// (deploy/datitec/aggiornamenti/2026-12-08_rup.md, parte C) vi rimandano. Dati degli esempi inventati.
final guidaFileRup = Guida('Come preparare il file dei RUP', [
  '■ ${titoliGuidaRup[0]}',
  'Word (.docx e il vecchio .doc), LibreOffice Writer (.odt), Excel (.xlsx, .xlsm e il vecchio .xls), LibreOffice '
      'Calc (.ods) e CSV. Non serve dire che formato è: AURA lo riconosce dal contenuto del file e lo scrive '
      'nell\'anteprima. I vecchi .doc e .xls si convertono con LibreOffice; se la conversione non riesce, salvali come '
      '.docx o .xlsx. Le macro non vengono mai eseguite. Il file si legge solo per l\'anteprima e non si salva.',
  '■ ${titoliGuidaRup[1]}',
  'Per ogni RUP le stesse righe che oggi si copiano negli atti, una persona dopo l\'altra. Esempio con dati inventati:',
  'Il sottoscritto Ing. Mario Rossi,\nnato a Forlì il 01/03/1970 codice fiscale RSSMRA70C01D704F,\n'
      'in servizio presso l’U.O. Attività tecniche individuato quale',
  'Al femminile «La sottoscritta … nata a … individuata quale»: la forma si prende dal testo, non dal nome. Il '
      'titolo davanti al nome (Ing., Arch., Geom., Dott., Dott.ssa, Per. Ind. …) è facoltativo. La data può essere '
      '01/03/1970, 1.3.1970 o «1 marzo 1970» / «1° marzo 1970». Apostrofi tipografici, spazi doppi e a capo non '
      'contano. Il testo prima del primo «Il sottoscritto» (un titolo, un\'intestazione) compare come non riconosciuto.',
  '■ ${titoliGuidaRup[2]}',
  'Nella prima riga le intestazioni (anche più in basso: AURA cerca la riga da sola), sotto una riga per RUP. '
      'Intestazioni consigliate: ${intestazioniRup.join(' · ')}.',
  'Si accettano anche: «Nome e cognome», «Cognome e nome» o «Nominativo» al posto di Nome e Cognome (in una '
      'colonna sola); «Genere» o «Forma» per Sesso (M/F, maschile/femminile); «C.F.» o «CF»; «U.O.», «Servizio» o '
      '«Struttura»; «Mail», «Posta» o «Posta elettronica»; «Nato a», «Nato il». Maiuscole, accenti e punti non '
      'contano. Le colonne in più (per esempio «Telefono») si ignorano e l\'anteprima le segna «non riconosciuta».',
  'Esempio di riga (dati inventati): Ing. · Mario · Rossi · M · Forlì · 01/03/1970 · RSSMRA70C01D704F · '
      'U.O. Attività tecniche · mario.rossi@esempio.it',
  'Date: una cella data di Excel o Calc, oppure gg/mm/aaaa, oppure «1 marzo 1970». CSV: separatore punto e '
      'virgola, virgola o tabulazione, codifica UTF-8 o quella di Excel (Windows): AURA li riconosce da sola. Una '
      'cella può contenere anche il testo intero «Il sottoscritto … individuato quale»: si legge come nel Word.',
  '■ ${titoliGuidaRup[3]}',
  'Importazione: aggiunge i RUP nuovi; per quelli già presenti (stesso codice fiscale, stesso nome o stessa e-mail) '
      'propone le modifiche campo per campo, da spuntare («Accetta tutte le modifiche» le spunta tutte).',
  'Aggiornamento: tocca solo i RUP già in AURA, riconosciuti da nome e cognome (maiuscole, accenti e spazi doppi non '
      'contano); nome e cognome non cambiano mai, tutti gli altri dati presenti nel file sostituiscono quelli di AURA, '
      'con una sola conferma. Le righe con persone che non sono in AURA compaiono come «Non presente in AURA» e non si '
      'aggiungono. Basta un file con Nome, Cognome e le sole colonne da cambiare.',
  'In entrambe: una cella vuota non cancella il dato presente in AURA, e nessun RUP assente dal file viene '
      'disattivato o cancellato. Se cambia l\'e-mail di un RUP, i suoi contratti passano alla nuova e-mail (l\'anteprima '
      'dice quanti): in Importazione è una modifica da accettare, in Aggiornamento si applica come le altre.',
  '■ ${titoliGuidaRup[4]}',
  'Nulla si scarta in silenzio: un blocco o una riga che AURA non sa leggere compare come «Non riconosciuto» con il '
      'testo originale; un dato sbagliato (codice fiscale, data, forma) rende la riga «Da sistemare», con il motivo. '
      'Si corregge nell\'anteprima o nel file, poi si rifà l\'anteprima. Non si scrive nulla finché non confermi.',
]);
