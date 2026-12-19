import 'dart:typed_data';

import '../../api/api_client.dart';

/// Chiamate all'API dei CCNL (`/api/v1/ccnl`, api/src/routers/ccnl.py): Archivio nazionale dei contratti
/// collettivi del CNEL e proposte di AURA per gli affidamenti (20/12/2026). Il valore del campo CCNL di un
/// affidamento è il codice alfanumerico unico del CNEL (es. «F012») o «NA» (non applicabile).
class CcnlApi {
  CcnlApi(this.api);

  final ApiClient api;

  static const base = '/api/v1/ccnl';

  /// Valore del campo quando il CCNL non si applica (prestazione professionale senza dipendenti).
  static const nonApplicabile = 'NA';

  List<Map<String, dynamic>> _lista(dynamic v, String chiave) =>
      ((v as Map<String, dynamic>)[chiave] as List).cast<Map<String, dynamic>>();

  /// {settori: [{lettera, nome, vigenti, tutti}], versione, fonte, attribuzione}
  Future<Map<String, dynamic>> settori() async => await api.get('$base/settori') as Map<String, dynamic>;

  /// CCNL di un macrosettore (lettera); [tutti]: anche confluiti, cessati, dirigenti.
  Future<List<Map<String, dynamic>>> elenco(String settore, {bool tutti = false}) async =>
      _lista(await api.get('$base/elenco', query: {'settore': settore, 'tutti': '$tutti'}), 'contratti');

  Future<List<Map<String, dynamic>>> cerca(String q, {String? natura, bool tutti = false, int limite = 40}) async =>
      _lista(
          await api.get('$base/cerca',
              query: {'q': q, 'natura': ?natura, 'tutti': '$tutti', 'limite': '$limite'}),
          'contratti');

  /// Dettaglio con firmatari, confederazioni e attività ATECO; per «NA» {non_applicabile: true}.
  Future<Map<String, dynamic>> dettaglio(String codice) async =>
      await api.get('$base/${Uri.encodeComponent(codice)}') as Map<String, dynamic>;

  /// Proposte di AURA dal testo (oggetto, motivazione), dalla natura, dai CPV e dal testo dei preventivi.
  Future<List<Map<String, dynamic>>> suggerisci({
    required String testo,
    String? natura,
    List<String>? cpv,
    String? contesto,
    int limite = 5,
    bool modello = false,
  }) async =>
      _lista(
          await api.post('$base/suggerisci', {
            'testo': testo,
            'natura': ?natura,
            'cpv': ?cpv,
            'contesto': ?contesto,
            'limite': limite,
            'modello': modello,
          }),
          'proposte');

  // --- Amministrazione (Archivi → Aggiornamenti) ---

  Future<Map<String, dynamic>> stato() async => await api.get('$base/stato') as Map<String, dynamic>;

  /// «Aggiorna ora»: lo scaricamento dal CNEL lo esegue il worker entro un minuto.
  Future<Map<String, dynamic>> aggiorna() async => await api.post('$base/aggiorna') as Map<String, dynamic>;

  /// Uno, due o tre file Excel del CNEL; restituisce lo stato aggiornato.
  Future<Map<String, dynamic>> importa(List<(String, Uint8List)> files) async =>
      await api.postMultipartFiles('$base/importa', campi: const {}, campoFile: 'file', files: files)
          as Map<String, dynamic>;
}
