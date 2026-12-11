import '../../api/api_client.dart';
import '../../util/download.dart';

/// R2 (MikeOSS): chiamate all'API della cronologia delle versioni (`/api/v1/versioni`,
/// api/src/routers/versioni.py). [oggetto]: `bozza` (I miei atti), `atto` (Controllo atti),
/// `verbale` (verbale del controllo, per verifica).
class VersioniApi {
  VersioniApi(this.api, this.oggetto, this.oggettoId);

  final ApiClient api;
  final String oggetto;
  final String oggettoId;

  String get _base => '/api/v1/versioni/$oggetto/$oggettoId';

  /// Versioni dalla più recente, comprese le cancellate.
  Future<List<Map<String, dynamic>>> elenco() async {
    final r = await api.get(_base) as Map<String, dynamic>;
    return (r['versioni'] as List).cast<Map<String, dynamic>>();
  }

  /// Scarica la copia conservata da AURA (il browser gestisce il file).
  Future<void> scarica(Map<String, dynamic> v) =>
      salvaFile(api, '$_base/${v['numero']}/file', '${v['nome_file']}');

  /// esito: «identico», «modificato fuori da AURA», «file mancante», «non verificabile».
  Future<Map<String, dynamic>> verifica(int numero) async =>
      await api.get('$_base/$numero/verifica') as Map<String, dynamic>;

  /// Confronto testuale con la versione [con] (null: la precedente).
  Future<Map<String, dynamic>> confronta(int numero, {int? con}) async =>
      await api.get('$_base/$numero/confronto', query: {if (con != null) 'con': '$con'}) as Map<String, dynamic>;

  /// Ripristino: restituisce la nuova versione.
  Future<Map<String, dynamic>> ripristina(int numero) async =>
      await api.post('$_base/$numero/ripristina') as Map<String, dynamic>;

  Future<void> cancella(int numero) => api.delete('$_base/$numero');
}
