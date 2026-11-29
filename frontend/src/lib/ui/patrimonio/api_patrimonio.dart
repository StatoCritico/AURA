import 'dart:typed_data';

import '../../api/api_client.dart';

const percorsoPatrimonio = '/api/v1/patrimonio';

/// Titoli delle tabelle (singolare e plurale) per i pulsanti e "Vai a scheda…".
const titoliTabelle = <String, (String, String)>{
  'ambiti': ('Ambito', 'Ambiti'),
  'comuni': ('Comune', 'Comuni'),
  'sedi': ('Sede', 'Sedi'),
  'padiglioni': ('Padiglione', 'Padiglioni'),
  'catasto': ('Unità catastale', 'Catasto'),
  'visure': ('Visura', 'Visure'),
};

/// Una colonna di una tabella (da GET /patrimonio/tabelle).
class ColonnaPatrimonio {
  ColonnaPatrimonio.daJson(Map<String, dynamic> j)
      : campo = j['campo'] as String,
        etichetta = j['etichetta'] as String,
        tipo = j['tipo'] as String,
        solaLettura = j['sola_lettura'] == true,
        obbligatoria = j['obbligatoria'] == true,
        sistema = j['sistema'] == true,
        aiuto = j['aiuto'] as String?,
        opzioni = [for (final o in (j['opzioni'] as List? ?? const [])) o.toString()],
        rif = j['rif'] as String?;

  final String campo;
  final String etichetta;

  /// testo, testo_lungo, intero, numero, booleano, data, dataora, scelta, rif, json
  final String tipo;
  final bool solaLettura;
  final bool obbligatoria;

  /// Colonna di sistema di NocoBase (uuid, valido_dal, creato_il, bitrix_id...): sola lettura.
  final bool sistema;

  /// Commento della colonna nel database (es. «NXXX. Il primo carattere è il numero dell'ambito»).
  final String? aiuto;
  final List<String> opzioni;
  final String? rif;
}

class Voce {
  const Voce(this.id, this.etichetta);

  final int id;
  final String etichetta;
}

/// Chiamate all'API del Patrimonio, con la descrizione delle tabelle tenuta in memoria.
class ApiPatrimonio {
  ApiPatrimonio(this.api);

  final ApiClient api;
  static Map<String, List<ColonnaPatrimonio>>? _colonne;

  Future<List<ColonnaPatrimonio>> colonne(String tabella) async {
    _colonne ??= {
      for (final e in ((await api.get('$percorsoPatrimonio/tabelle')) as Map<String, dynamic>).entries)
        e.key: [
          for (final c in ((e.value as Map<String, dynamic>)['colonne'] as List)) ColonnaPatrimonio.daJson(c as Map<String, dynamic>)
        ],
    };
    return _colonne![tabella] ?? const [];
  }

  static Map<String, String> query(Map<String, String> filtri, {String? q}) => {
        for (final e in filtri.entries)
          if (e.value.isNotEmpty) 'f.${e.key}': e.value,
        if (q != null && q.isNotEmpty) 'q': q,
      };

  /// Tutte le righe (a pagine da 1000), con i nomi dei riferimenti.
  Future<({List<Map<String, dynamic>> righe, Map<String, Map<String, String>> etichette})> tutte(
      String tabella, Map<String, String> filtri, {String? q}) async {
    final righe = <Map<String, dynamic>>[];
    final etichette = <String, Map<String, String>>{};
    var pagina = 1;
    while (true) {
      final r = await api.get('$percorsoPatrimonio/$tabella',
          query: {...query(filtri, q: q), 'pagina': '$pagina', 'per_pagina': '1000'}) as Map<String, dynamic>;
      righe.addAll([for (final x in r['righe'] as List) x as Map<String, dynamic>]);
      for (final e in (r['etichette'] as Map<String, dynamic>).entries) {
        etichette.putIfAbsent(e.key, () => {}).addAll({
          for (final x in (e.value as Map<String, dynamic>).entries) x.key: x.value.toString(),
        });
      }
      if (righe.length >= (r['totale'] as int) || pagina >= 50) break;
      pagina++;
    }
    return (righe: righe, etichette: etichette);
  }

  Future<List<Voce>> voci(String tabella, {Map<String, String> filtri = const {}, String? q, int limite = 500}) async {
    final r = await api.get('$percorsoPatrimonio/$tabella/voci',
        query: {...query(filtri, q: q), 'limite': '$limite'}) as Map<String, dynamic>;
    return [
      for (final v in r['voci'] as List) Voce((v as Map<String, dynamic>)['id'] as int, v['etichetta'].toString()),
    ];
  }

  Future<Map<String, dynamic>> scheda(String tabella, int id) async =>
      await api.get('$percorsoPatrimonio/$tabella/$id') as Map<String, dynamic>;

  Future<Map<String, dynamic>> crea(String tabella, Map<String, dynamic> campi) async =>
      await api.post('$percorsoPatrimonio/$tabella', campi) as Map<String, dynamic>;

  Future<Map<String, dynamic>> modifica(String tabella, int id, Map<String, dynamic> campi) async {
    // PUT con i soli campi cambiati: l'API lo tratta come PATCH
    final r = await api.put('$percorsoPatrimonio/$tabella/$id', campi);
    return r as Map<String, dynamic>;
  }

  Future<void> elimina(String tabella, int id) => api.delete('$percorsoPatrimonio/$tabella/$id');

  /// Modifiche della griglia, tutte o nessuna.
  Future<Map<String, dynamic>> blocco(String tabella,
          {List<Map<String, dynamic>> modifiche = const [],
          List<Map<String, dynamic>> nuove = const [],
          List<int> elimina = const []}) async =>
      await api.post('$percorsoPatrimonio/$tabella/blocco', {'modifiche': modifiche, 'nuove': nuove, 'elimina': elimina})
          as Map<String, dynamic>;

  Future<Map<String, dynamic>> importa(String tabella, String nome, Uint8List bytes, {required bool conferma}) async =>
      await api.postMultipart('$percorsoPatrimonio/$tabella/importa',
          campi: {'conferma': conferma ? '1' : '0'}, campoFile: 'file', bytes: bytes, nomeFile: nome) as Map<String, dynamic>;
}
