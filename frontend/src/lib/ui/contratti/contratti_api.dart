import 'dart:typed_data';

import '../../api/api_client.dart';

/// Chiamate all'API dell'area contratti (`/api/v1/contratti`, api/src/routers/contratti.py).
class ContrattiApi {
  ContrattiApi(this.api);

  final ApiClient api;

  static const base = '/api/v1/contratti';

  List<Map<String, dynamic>> _lista(dynamic v, String chiave) =>
      ((v as Map<String, dynamic>)[chiave] as List).cast<Map<String, dynamic>>();

  // --- Tabelle di riferimento ---

  /// tipi, codici, tipi_ruolo, classificazioni, categorie, famiglie.
  Future<Map<String, dynamic>> riferimenti() async => await api.get('$base/riferimenti') as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> voci(String tabella) async => _lista(await api.get('$base/tabelle/$tabella'), 'voci');

  Future<Map<String, dynamic>> nuovaVoce(String tabella, Map<String, dynamic> dati) async =>
      await api.post('$base/tabelle/$tabella', dati) as Map<String, dynamic>;

  Future<Map<String, dynamic>> modificaVoce(String tabella, Object id, Map<String, dynamic> dati) async =>
      await api.put('$base/tabelle/$tabella/$id', dati) as Map<String, dynamic>;

  Future<void> eliminaVoce(String tabella, Object id) => api.delete('$base/tabelle/$tabella/$id');

  // --- Operatori ---

  Future<List<Map<String, dynamic>>> operatori({String q = ''}) async =>
      _lista(await api.get('$base/operatori', query: {'q': q, 'limit': '5000'}), 'operatori');

  Future<List<Map<String, dynamic>>> autocompletaOperatori(String q) async =>
      _lista(await api.get('$base/operatori/autocompleta', query: {'q': q}), 'operatori');

  Future<Map<String, dynamic>> nuovoOperatore(Map<String, dynamic> dati) async =>
      await api.post('$base/operatori', dati) as Map<String, dynamic>;

  Future<Map<String, dynamic>> modificaOperatore(String id, Map<String, dynamic> dati) async =>
      await api.put('$base/operatori/$id', dati) as Map<String, dynamic>;

  Future<void> eliminaOperatore(String id) => api.delete('$base/operatori/$id');

  /// {creati, aggiornati, scartati: [{riga, motivo}]}
  Future<Map<String, dynamic>> importaOperatori(String nome, Uint8List bytes) async =>
      await api.postMultipart('$base/operatori/importa', campi: const {}, campoFile: 'file', bytes: bytes, nomeFile: nome)
          as Map<String, dynamic>;

  /// Percorso del CSV (per salvaFile); [modello]: solo le intestazioni.
  String percorsoCsvOperatori() => '$base/operatori/csv';

  // --- Contratti ---

  /// Filtri: anno, classificazione_id, categoria_id, operatore_id, macro, tipo_id, parent_id, q.
  Future<List<Map<String, dynamic>>> contratti(Map<String, String> filtri) async =>
      _lista(await api.get('$base/contratti', query: {...filtri, 'limit': '5000'}), 'contratti');

  Future<List<int>> anni() async =>
      ((await api.get('$base/contratti/anni') as Map<String, dynamic>)['anni'] as List).cast<int>();

  Future<Map<String, dynamic>> contratto(String id) async => await api.get('$base/contratti/$id') as Map<String, dynamic>;

  Future<Map<String, dynamic>> modificaContratto(String id, Map<String, dynamic> dati) async =>
      await api.put('$base/contratti/$id', dati) as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> applicativi(String id) async =>
      _lista(await api.get('$base/contratti/$id/applicativi'), 'contratti');

  // --- Ordini di lavoro ---

  Future<Map<String, dynamic>> ordini(String contrattoId) async =>
      await api.get('$base/contratti/$contrattoId/ordini') as Map<String, dynamic>;

  Future<Map<String, dynamic>> nuovoOrdine(String contrattoId, Map<String, dynamic> dati) async =>
      await api.post('$base/contratti/$contrattoId/ordini', dati) as Map<String, dynamic>;

  Future<Map<String, dynamic>> modificaOrdine(String id, Map<String, dynamic> dati) async =>
      await api.put('$base/ordini/$id', dati) as Map<String, dynamic>;

  Future<void> eliminaOrdine(String id) => api.delete('$base/ordini/$id');

  // --- Ruoli ---

  /// {ruoli, ruoli_mappati (solo incarichi)}
  Future<Map<String, dynamic>> ruoli(String contrattoId) async =>
      await api.get('$base/contratti/$contrattoId/ruoli') as Map<String, dynamic>;

  Future<Map<String, dynamic>> nuovoRuolo(String contrattoId, Map<String, dynamic> dati) async =>
      await api.post('$base/contratti/$contrattoId/ruoli', dati) as Map<String, dynamic>;

  Future<Map<String, dynamic>> modificaRuolo(String id, Map<String, dynamic> dati) async =>
      await api.put('$base/ruoli/$id', dati) as Map<String, dynamic>;

  Future<void> eliminaRuolo(String id) => api.delete('$base/ruoli/$id');
}
