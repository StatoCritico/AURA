import 'dart:typed_data';

import '../../api/api_client.dart';

/// Client delle API del modulo RUP e dell'attivazione (`/api/v1/contratti/proposte`, api/src/routers/proposte.py).
class AffidamentiApi {
  AffidamentiApi(this.api);

  final ApiClient api;
  static const base = '/api/v1/contratti/proposte';

  Map<String, dynamic> _m(Object? r) => (r as Map).cast<String, dynamic>();

  /// Regole del modulo, chi è l'utente (`sono_rup`, `amministrativo`) e le assistenze installate.
  Future<Map<String, dynamic>> riferimenti() async => _m(await api.get('$base/riferimenti'));

  /// I moduli del RUP collegato o, con [amministrativi], quelli inviati di tutti (con `conteggi`).
  Future<Map<String, dynamic>> elenco({bool amministrativi = false, String stato = ''}) async => _m(await api.get(base,
      query: {if (amministrativi) 'vista': 'amministrativi', if (stato.isNotEmpty) 'stato': stato}));

  Future<Map<String, dynamic>> nuova([Map<String, dynamic> dati = const {}]) async => _m(await api.post(base, dati));

  Future<Map<String, dynamic>> leggi(String id) async => _m(await api.get('$base/$id'));

  /// «Salva»: anche incompleto; il modulo torna con `errori` e `avvisi`.
  Future<Map<String, dynamic>> salva(String id, Map<String, dynamic> dati) async => _m(await api.put('$base/$id', dati));

  /// «Invia»: 422 con `errori` se mancano dati o un controllo non è superato.
  Future<Map<String, dynamic>> invia(String id) async => _m(await api.post('$base/$id/invia'));

  Future<void> elimina(String id) => api.delete('$base/$id');

  /// Allega uno o più file (PDF o immagini) al modulo: {allegati, proposta}.
  Future<Map<String, dynamic>> allega(String id, List<(String, Uint8List)> file, {String tipo = 'preventivo'}) async =>
      _m(await api.postMultipartFiles('$base/$id/allegati', campi: {'tipo': tipo}, campoFile: 'file', files: file));

  Future<void> togliAllegato(String id, String allegatoId) => api.delete('$base/$id/allegati/$allegatoId');

  /// Percorso del file (per salvaFile): con `in_linea=1` si mostra nel browser, altrimenti si scarica.
  String percorsoAllegato(String id, String allegatoId) => '$base/$id/allegati/$allegatoId';

  /// Controllo assistito degli importi modulo ↔ preventivo (solo avvisi).
  Future<Map<String, dynamic>> controlloImporti(String id) async => _m(await api.post('$base/$id/controllo-importi'));

  /// AURA legge il preventivo e compila gli importi vuoti (con [sostituisci] tutti): {compilati, messaggio, proposta}.
  Future<Map<String, dynamic>> compilaImporti(String id, {bool sostituisci = false}) async =>
      _m(await api.post('$base/$id/compila-importi', {'sostituisci': sostituisci}));

  /// Bozza della motivazione dal preventivo, dai dati salvati e dagli [appunti] del RUP: {testo, da_completare,
  /// file}. Non salva nulla.
  Future<Map<String, dynamic>> proponiMotivazione(String id, String appunti) async =>
      _m(await api.post('$base/$id/motivazione/suggerisci', {'appunti': appunti}));

  /// Operatori dell'anagrafica per nome, partita IVA, codice fiscale o PEC: prima chi ha contratti nella
  /// [categoria] dell'affidamento (senza [q] solo quelli). [esatto]: solo il codice o la PEC uguale.
  Future<List<Map<String, dynamic>>> operatori(String q, {String? categoria, bool esatto = false}) async {
    final r = _m(await api.get('$base/operatori',
        query: {'q': q, 'categoria': ?categoria, if (esatto) 'esatto': '1'}));
    return (r['operatori'] as List? ?? const []).cast<Map<String, dynamic>>();
  }

  /// Suggerimenti per DL (`dl`), CSE (`cse`) e DEC (`dec`): chi ha il ruolo in un incarico in corso, gli altri
  /// professionisti, i RUP ({nome, email, esterno, contratti, ruoli, fonte}); la casella resta libera. Con
  /// [email] solo chi ha quell'indirizzo.
  Future<List<Map<String, dynamic>>> persone(String ruolo, {String q = '', String? email}) async {
    final r = _m(await api.get('$base/persone', query: {'ruolo': ruolo, if (q.isNotEmpty) 'q': q, 'email': ?email}));
    return (r['persone'] as List? ?? const []).cast<Map<String, dynamic>>();
  }

  Future<List<Map<String, dynamic>>> _suggerimenti(String id, String cosa, String? testo,
      {String? natura, bool rapido = false}) async {
    final r = _m(await api.post('$base/$id/$cosa/suggerisci',
        {if (testo != null && testo.isNotEmpty) 'testo': testo, 'natura': ?natura, if (rapido) 'rapido': true}));
    return (r['suggerimenti'] as List? ?? const []).cast<Map<String, dynamic>>();
  }

  /// Le proposte di CPV di AURA per l'affidamento (common.cpv); [rapido]: subito, senza il modello linguistico.
  Future<List<Map<String, dynamic>>> suggerisciCpv(String id, {String? testo, String? natura, bool rapido = false}) =>
      _suggerimenti(id, 'cpv', testo, natura: natura, rapido: rapido);

  /// Le proposte di CCNL di AURA per l'affidamento (common.ccnl).
  Future<List<Map<String, dynamic>>> suggerisciCcnl(String id, {String? testo}) => _suggerimenti(id, 'ccnl', testo);

  /// Titoli simili a [titolo] fra contratti e affidamenti: {titolo, soglia, simili}.
  Future<Map<String, dynamic>> titoliSimili(String id, String titolo) async =>
      _m(await api.get('$base/$id/titoli-simili', query: {'titolo': titolo}));

  Future<Map<String, dynamic>> prendi(String id) async => _m(await api.post('$base/$id/prendi'));

  Future<Map<String, dynamic>> assegna(String id, String assegnatarioId) async =>
      _m(await api.post('$base/$id/assegna', {'assegnatario_id': assegnatarioId}));

  /// Titolo (con `conferma_titolo`), CPV, CCNL e note dell'attivatore; risponde anche con i `simili`.
  Future<Map<String, dynamic>> amministrativo(String id, Map<String, dynamic> dati) async =>
      _m(await api.put('$base/$id/amministrativo', dati));

  Future<Map<String, dynamic>> respingi(String id, String motivo) async =>
      _m(await api.post('$base/$id/respingi', {'motivo': motivo}));

  Future<List<Map<String, dynamic>>> assegnatari() async {
    final r = _m(await api.get('$base/assegnatari'));
    return (r['assegnatari'] as List? ?? const []).cast<Map<String, dynamic>>();
  }

  /// Crea il contratto: {contratto, cartella, documenti, avvisi}; 422 con `errori` se manca qualcosa.
  Future<Map<String, dynamic>> creaContratto(String id) async => _m(await api.post('$base/$id/crea-contratto'));

  /// Collega all'affidamento e al suo contratto l'operatore aggiunto in Contratti → Operatori.
  Future<Map<String, dynamic>> collegaOperatore(String id, Object operatore) async =>
      _m(await api.post('$base/$id/operatore', {'operatore_id': operatore}));

  Future<Map<String, dynamic>> riprovaCartella(String id) async => _m(await api.post('$base/$id/cartella'));
}
