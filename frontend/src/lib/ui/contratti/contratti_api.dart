import 'dart:typed_data';

import '../../api/api_client.dart';

/// Chiamate all'API dell'area contratti (`/api/v1/contratti`, api/src/routers/contratti.py): i
/// contratti, gli operatori e i vocabolari sono le tabelle reali di NocoBase (id interi).
class ContrattiApi {
  ContrattiApi(this.api);

  final ApiClient api;

  static const base = '/api/v1/contratti';

  List<Map<String, dynamic>> _lista(dynamic v, String chiave) =>
      ((v as Map<String, dynamic>)[chiave] as List).cast<Map<String, dynamic>>();

  // --- Tabelle di riferimento ---

  /// tipi, classificazioni, categorie, fasi, tipi_ruolo, codici, rup, famiglie.
  Future<Map<String, dynamic>> riferimenti() async => await api.get('$base/riferimenti') as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> voci(String tabella) async => _lista(await api.get('$base/tabelle/$tabella'), 'voci');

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
      await api.postMultipart('$base/operatori/importa', campi: const {}, campoFile: 'file', bytes: bytes, nomeFile: nome)
          as Map<String, dynamic>;

  /// Percorso del CSV (per salvaFile); [modello]: solo le intestazioni.
  String percorsoCsvOperatori() => '$base/operatori/csv';

  // --- Contratti ---

  /// Filtri: anno, classificazione_id, categoria (lettere, anche "I|E"), operatore_id, macro,
  /// tipo_contratto_id, padre_id, stato, rup_email, q.
  Future<List<Map<String, dynamic>>> contratti(Map<String, String> filtri) async =>
      _lista(await api.get('$base/contratti', query: {...filtri, 'limit': '5000'}), 'contratti');

  Future<List<int>> anni() async =>
      ((await api.get('$base/contratti/anni') as Map<String, dynamic>)['anni'] as List).cast<int>();

  Future<Map<String, dynamic>> contratto(Object id) async => await api.get('$base/contratti/$id') as Map<String, dynamic>;

  Future<Map<String, dynamic>> modificaContratto(Object id, Map<String, dynamic> dati) async =>
      await api.put('$base/contratti/$id', dati) as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> applicativi(Object id) async =>
      _lista(await api.get('$base/contratti/$id/applicativi'), 'contratti');

  /// Interventi di Bitrix24 collegati al contratto (sola lettura).
  Future<List<Map<String, dynamic>>> interventi(Object id) async =>
      _lista(await api.get('$base/contratti/$id/interventi'), 'interventi');

  /// Storico delle modifiche (trigger di NocoBase).
  Future<List<Map<String, dynamic>>> storico(Object id) async => _lista(await api.get('$base/contratti/$id/storico'), 'storico');

  // --- Cronologia (calcolata al volo) ---

  /// {eventi, lacune, tipi, riepilogo, soglia_lacune, cartella, avvisi, avvertenza}
  Future<Map<String, dynamic>> cronologia(Object id, {int sogliaLacune = 90}) async =>
      await api.get('$base/contratti/$id/cronologia', query: {'soglia_lacune': '$sogliaLacune'}) as Map<String, dynamic>;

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

  // --- Ruoli (specchio di Bitrix24, sola lettura) ---

  /// {ruoli (chi serve il contratto, dalla v8), ruoli_mappati (servizi professionali), v8, avviso}
  Future<Map<String, dynamic>> ruoli(Object contrattoId) async =>
      await api.get('$base/contratti/$contrattoId/ruoli') as Map<String, dynamic>;
}
