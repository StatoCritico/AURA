import 'dart:typed_data';

import '../../api/api_client.dart';

/// Gli errori per campo di una risposta dell'API (422 di «Crea»): `errori` nella risposta o nel
/// suo `detail`. Vuoto se l'errore non è per campo.
Map<String, String> erroriProposta(Object errore) {
  if (errore is! ApiException) return const {};
  final corpo = errore.corpo;
  Object? errori = corpo is Map ? corpo['errori'] : null;
  if (errori == null && corpo is Map && corpo['detail'] is Map) errori = (corpo['detail'] as Map)['errori'];
  if (errori is! Map) return const {};
  return {for (final e in errori.entries) '${e.key}': '${e.value}'};
}

/// Chiamate all'API dell'area contratti (`/api/v1/contratti`, api/src/routers/contratti.py): i
/// contratti, gli operatori e i vocabolari sono le tabelle reali di NocoBase (id interi).
class ContrattiApi {
  ContrattiApi(this.api);

  final ApiClient api;

  static const base = '/api/v1/contratti';

  List<Map<String, dynamic>> _lista(dynamic v, String chiave) =>
      ((v as Map<String, dynamic>)[chiave] as List).cast<Map<String, dynamic>>();

  /// Un elenco come lista o dentro la chiave [chiave] della risposta.
  List<Map<String, dynamic>> _elenco(dynamic v, String chiave) =>
      (v is List ? v : (v as Map)[chiave] as List? ?? const []).cast<Map<String, dynamic>>();

  /// Un oggetto com'è o dentro la chiave [chiave] della risposta (con gli `errori` accanto, se ci sono).
  Map<String, dynamic> _oggetto(dynamic v, String chiave) {
    final m = v as Map<String, dynamic>;
    final dentro = m[chiave];
    if (dentro is Map<String, dynamic>) return {...dentro, if (m['errori'] != null) 'errori': m['errori']};
    return m;
  }

  // --- Tabelle di riferimento ---

  /// tipi, classificazioni, categorie, fasi, tipi_ruolo, codici, rup, famiglie.
  Future<Map<String, dynamic>> riferimenti() async => await api.get('$base/riferimenti') as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> voci(String tabella) async =>
      _lista(await api.get('$base/tabelle/$tabella'), 'voci');

  Future<Map<String, dynamic>> nuovaVoce(String tabella, Map<String, dynamic> dati) async =>
      await api.post('$base/tabelle/$tabella', dati) as Map<String, dynamic>;

  Future<Map<String, dynamic>> modificaVoce(String tabella, Object id, Map<String, dynamic> dati) async =>
      await api.put('$base/tabelle/$tabella/$id', dati) as Map<String, dynamic>;

  Future<void> eliminaVoce(String tabella, Object id) => api.delete('$base/tabelle/$tabella/$id');

  // --- Operatori ---

  Future<List<Map<String, dynamic>>> operatori({String q = '', String tipo = ''}) async =>
      _lista(await api.get('$base/operatori', query: {'q': q, 'tipo': tipo, 'limit': '5000'}), 'operatori');

  /// Operatori e quanti per tipo (`per_tipo`: impresa, professionista, ente, "" senza tipo).
  Future<Map<String, dynamic>> operatoriConConteggi({String q = '', String tipo = ''}) async =>
      (await api.get('$base/operatori', query: {'q': q, 'tipo': tipo, 'limit': '5000'})) as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> autocompletaOperatori(String q) async =>
      _lista(await api.get('$base/operatori/autocompleta', query: {'q': q}), 'operatori');

  Future<Map<String, dynamic>> nuovoOperatore(Map<String, dynamic> dati) async =>
      await api.post('$base/operatori', dati) as Map<String, dynamic>;

  Future<Map<String, dynamic>> modificaOperatore(Object id, Map<String, dynamic> dati) async =>
      await api.put('$base/operatori/$id', dati) as Map<String, dynamic>;

  /// L'operatore non si cancella: si chiude la validità (valido_al).
  Future<void> eliminaOperatore(Object id) => api.delete('$base/operatori/$id');

  /// {creati, aggiornati, scartati: [{riga, motivo}]}
  Future<Map<String, dynamic>> importaOperatori(String nome, Uint8List bytes) async =>
      await api.postMultipart(
            '$base/operatori/importa',
            campi: const {},
            campoFile: 'file',
            bytes: bytes,
            nomeFile: nome,
          )
          as Map<String, dynamic>;

  /// Percorso del CSV (per salvaFile); [modello]: solo le intestazioni.
  String percorsoCsvOperatori() => '$base/operatori/csv';

  // --- RUP (anagrafica e importazione da Word) ---

  /// {rup: [...], riservati_visibili, segnaposto}; codice fiscale e data di nascita solo con «Usa».
  Future<Map<String, dynamic>> rup() async => await api.get('$base/rup') as Map<String, dynamic>;

  /// Modifica a mano di un RUP (non l'e-mail, che usano i contratti): restituisce la riga aggiornata.
  Future<Map<String, dynamic>> modificaRup(Object id, Map<String, dynamic> dati) async =>
      await api.put('$base/rup/$id', dati) as Map<String, dynamic>;

  /// {modello, nomi, cognomi, separatore, parole_multiple, segnaposto, ad_configurato}
  Future<Map<String, dynamic>> impostazioniImportRup() async =>
      await api.get('$base/rup/import/impostazioni') as Map<String, dynamic>;

  Future<Map<String, dynamic>> salvaImpostazioniImportRup(Map<String, dynamic> dati) async =>
      await api.put('$base/rup/import/impostazioni', dati) as Map<String, dynamic>;

  /// Primo tempo: l'elenco in Word, Excel, LibreOffice o CSV (non si salva), la `modalita` e, se ci sono, le credenziali di Active Directory (non
  /// si salvano). {file, righe, conteggi, ad, regole, campi}
  Future<Map<String, dynamic>> anteprimaImportRup(String nome, Uint8List bytes, Map<String, String> campi) async =>
      await api.postMultipart(
            '$base/rup/import/anteprima',
            campi: campi,
            campoFile: 'file',
            bytes: bytes,
            nomeFile: nome,
          )
          as Map<String, dynamic>;

  /// Secondo tempo: scrive le righe confermate. {nuovi, aggiornati, invariati, righe}
  /// [modalita]: «importazione» o «aggiornamento». {nuovi, aggiornati, invariati, email_cambiate,
  /// contratti_aggiornati, righe}
  Future<Map<String, dynamic>> confermaImportRup(
    String file,
    List<Map<String, dynamic>> righe, {
    String modalita = 'importazione',
  }) async =>
      await api.post('$base/rup/import/conferma', {'file': file, 'righe': righe, 'modalita': modalita})
          as Map<String, dynamic>;

  // --- Contratti ---

  /// Filtri: anno, classificazione_id, categoria (lettere, anche "I|E"), operatore_id, macro,
  /// tipo_contratto_id, padre_id, stato, rup_email, q.
  Future<List<Map<String, dynamic>>> contratti(Map<String, String> filtri) async =>
      _lista(await api.get('$base/contratti', query: {...filtri, 'limit': '5000'}), 'contratti');

  Future<List<int>> anni() async =>
      ((await api.get('$base/contratti/anni') as Map<String, dynamic>)['anni'] as List).cast<int>();

  Future<Map<String, dynamic>> contratto(Object id) async =>
      await api.get('$base/contratti/$id') as Map<String, dynamic>;

  Future<Map<String, dynamic>> modificaContratto(Object id, Map<String, dynamic> dati) async =>
      await api.put('$base/contratti/$id', dati) as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> applicativi(Object id) async =>
      _lista(await api.get('$base/contratti/$id/applicativi'), 'contratti');

  /// Interventi di Bitrix24 collegati al contratto (sola lettura).
  Future<List<Map<String, dynamic>>> interventi(Object id) async =>
      _lista(await api.get('$base/contratti/$id/interventi'), 'interventi');

  /// Storico delle modifiche (trigger di NocoBase).
  Future<List<Map<String, dynamic>>> storico(Object id) async =>
      _lista(await api.get('$base/contratti/$id/storico'), 'storico');

  // --- Cronologia (calcolata al volo) ---

  /// {eventi, lacune, tipi, riepilogo, soglia_lacune, cartella, avvisi, avvertenza}
  Future<Map<String, dynamic>> cronologia(Object id, {int sogliaLacune = 90}) async =>
      await api.get('$base/contratti/$id/cronologia', query: {'soglia_lacune': '$sogliaLacune'})
          as Map<String, dynamic>;

  /// Percorso dell'esportazione (per salvaFile, con `formato` = csv o docx).
  String percorsoCronologia(Object id) => '$base/contratti/$id/cronologia';

  /// Percorso del documento di una fonte (per salvaFile, con `percorso` relativo alla cartella).
  String percorsoFileCronologia(Object id) => '$base/contratti/$id/cronologia/file';

  // --- Ordini di lavoro ---

  Future<Map<String, dynamic>> ordini(Object contrattoId) async =>
      await api.get('$base/contratti/$contrattoId/ordini') as Map<String, dynamic>;

  Future<Map<String, dynamic>> nuovoOrdine(Object contrattoId, Map<String, dynamic> dati) async =>
      await api.post('$base/contratti/$contrattoId/ordini', dati) as Map<String, dynamic>;

  Future<Map<String, dynamic>> modificaOrdine(String id, Map<String, dynamic> dati) async =>
      await api.put('$base/ordini/$id', dati) as Map<String, dynamic>;

  Future<void> eliminaOrdine(String id) => api.delete('$base/ordini/$id');

  // --- CIG del contratto (tabella cig: uno a molti) e CUP (tabella cup) ---

  /// I CIG del contratto (anche annullati), il principale per primo.
  Future<List<Map<String, dynamic>>> cigContratto(Object contrattoId) async =>
      _elenco(await api.get('$base/contratti/$contrattoId/cig'), 'cig');

  /// Aggiunge un CIG al contratto (409 se è già di un altro contratto; 422 se il controllo del codice
  /// non torna, salvo `forza: true`).
  Future<Map<String, dynamic>> nuovoCig(Object contrattoId, Map<String, dynamic> dati) async =>
      _oggetto(await api.post('$base/contratti/$contrattoId/cig', dati), 'cig');

  /// Modifica un CIG; `tipo: principale` lo fa diventare il principale del contratto.
  Future<Map<String, dynamic>> modificaCig(Object id, Map<String, dynamic> dati) async =>
      _oggetto(await api.put('$base/cig/$id', dati), 'cig');

  /// Annulla il CIG (non si cancella: stato annullato e fine validità).
  Future<void> annullaCig(Object id) => api.delete('$base/cig/$id');

  /// A quale contratto appartiene un CIG (404 se di nessuno).
  Future<Map<String, dynamic>> cercaCig(String cig) async =>
      await api.get('$base/cig/codice/$cig') as Map<String, dynamic>;

  /// I CUP del contratto (0..n, tabella contratti_cup): {cup_id, codice, descrizione, finanziamento, principale}.
  Future<List<Map<String, dynamic>>> cupContratto(Object contrattoId) async =>
      _elenco(await api.get('$base/contratti/$contrattoId/cup'), 'cup');

  /// Collega al contratto un CUP esistente (`cup_id`) o nuovo (`codice`, `descrizione`, `finanziamento`),
  /// con `principale`.
  Future<Map<String, dynamic>> collegaCup(Object contrattoId, Map<String, dynamic> dati) async =>
      _oggetto(await api.post('$base/contratti/$contrattoId/cup', dati), 'cup');

  /// Cambia il collegamento (per esempio `principale: true`).
  Future<Map<String, dynamic>> modificaCupContratto(
    Object contrattoId,
    Object cupId,
    Map<String, dynamic> dati,
  ) async => _oggetto(await api.put('$base/contratti/$contrattoId/cup/$cupId', dati), 'cup');

  /// Toglie il CUP dal contratto (il CUP resta in anagrafica).
  Future<void> togliCup(Object contrattoId, Object cupId) => api.delete('$base/contratti/$contrattoId/cup/$cupId');

  /// CUP dell'anagrafica che contengono [q] nel codice o nella descrizione.
  Future<List<Map<String, dynamic>>> cup(String q) async => _elenco(await api.get('$base/cup', query: {'q': q}), 'cup');

  Future<Map<String, dynamic>> nuovoCup(Map<String, dynamic> dati) async =>
      _oggetto(await api.post('$base/cup', dati), 'cup');

  Future<Map<String, dynamic>> modificaCup(Object id, Map<String, dynamic> dati) async =>
      _oggetto(await api.put('$base/cup/$id', dati), 'cup');

  // --- Proposte di contratto dei RUP (modulo RUP) e presa in carico ---

  /// I moduli del RUP collegato; [tutte] (amministrativi e Admin): di tutti i RUP.
  Future<List<Map<String, dynamic>>> proposte({String stato = '', bool tutte = false}) async =>
      _elenco(await elencoProposte(stato: stato, tutte: tutte), 'proposte');

  /// La risposta intera dell'elenco: {proposte, stati, sono_rup, messaggio}. `sono_rup` è falso se
  /// l'utente non è nella tabella dei RUP (allora non può scrivere proposte: `messaggio` dice perché).
  Future<Map<String, dynamic>> elencoProposte({String stato = '', bool tutte = false}) async {
    final r = await api.get('$base/proposte', query: {'stato': stato, if (tutte) 'tutte': '1'});
    return r is List ? {'proposte': r} : r as Map<String, dynamic>;
  }

  /// Nuovo modulo in bozza.
  Future<Map<String, dynamic>> nuovaProposta([Map<String, dynamic> dati = const {}]) async =>
      _oggetto(await api.post('$base/proposte', dati), 'proposta');

  /// Il modulo con `errori` (campo → messaggio; vuoto se pronto per «Crea»).
  Future<Map<String, dynamic>> proposta(String id) async => _oggetto(await api.get('$base/proposte/$id'), 'proposta');

  /// «Salva»: accetta anche un modulo incompleto; restituisce il modulo con `errori`.
  Future<Map<String, dynamic>> salvaProposta(String id, Map<String, dynamic> dati) async =>
      _oggetto(await api.put('$base/proposte/$id', dati), 'proposta');

  /// «Crea»: invia il modulo all'ufficio amministrativo. Se mancano dati: [ApiException] 422 con
  /// gli `errori` per campo ([erroriProposta]).
  Future<Map<String, dynamic>> inviaProposta(String id) async =>
      _oggetto(await api.post('$base/proposte/$id/invia'), 'proposta');

  /// Elimina un modulo in bozza.
  Future<void> eliminaProposta(String id) => api.delete('$base/proposte/$id');

  /// Proposte per gli amministrativi: [stato] inviata (predefinito: da prendere in carico),
  /// presa_in_carico, creata, respinta.
  Future<List<Map<String, dynamic>>> presaInCarico({String stato = ''}) async =>
      _elenco(await api.get('$base/presa-in-carico', query: {'stato': stato}), 'proposte');

  /// «Prendi in carico»: l'assegnatario è chi è collegato.
  Future<Map<String, dynamic>> prendiProposta(String id) async =>
      _oggetto(await api.post('$base/proposte/$id/prendi'), 'proposta');

  /// «Assegna a collega»: la proposta passa presa in carico al collega [assegnatarioId] (e-mail al collega).
  Future<Map<String, dynamic>> assegnaProposta(String id, Object assegnatarioId) async =>
      _oggetto(await api.post('$base/proposte/$id/assegna', {'assegnatario_id': assegnatarioId}), 'proposta');

  /// L'amministrativo conferma o corregge l'oggetto esteso (solo quello: il compatto lo genera AURA).
  Future<Map<String, dynamic>> oggettiProposta(String id, String oggettoEsteso) async =>
      _oggetto(await api.put('$base/proposte/$id/oggetti', {'oggetto_esteso': oggettoEsteso}), 'proposta');

  Future<Map<String, dynamic>> respingiProposta(String id, String motivo) async =>
      _oggetto(await api.post('$base/proposte/$id/respingi', {'motivo': motivo}), 'proposta');

  /// Gli utenti attivi del gruppo Amministrativi con la loro sigla (`sigla_contratti`), per «Assegna a».
  Future<List<Map<String, dynamic>>> assegnatari() async =>
      _elenco(await api.get('$base/contratti/assegnatari'), 'assegnatari');

  /// Crea il contratto con l'assegnatario registrato nella proposta (la sua sigla va nel codice e nella
  /// cartella), la cartella e le dichiarazioni di conflitto di interessi: {contratto, cartella, documenti,
  /// avvisi}. 422 se la proposta non è presa in carico né assegnata o l'oggetto esteso non è confermato.
  Future<Map<String, dynamic>> creaContrattoDaProposta(String id) async =>
      await api.post('$base/proposte/$id/crea-contratto') as Map<String, dynamic>;

  /// Riprova cartella e dichiarazioni se la prima volta non è riuscita: {cartella, documenti, avvisi}.
  Future<Map<String, dynamic>> riprovaCartella(String id) async =>
      await api.post('$base/proposte/$id/cartella') as Map<String, dynamic>;

  // --- Ruoli (specchio di Bitrix24, sola lettura) ---

  /// {ruoli (chi serve il contratto, dalla v8), ruoli_mappati (servizi professionali), v8, avviso}
  Future<Map<String, dynamic>> ruoli(Object contrattoId) async =>
      await api.get('$base/contratti/$contrattoId/ruoli') as Map<String, dynamic>;
}
