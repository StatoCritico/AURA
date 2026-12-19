import 'dart:typed_data';

import '../../api/api_client.dart';

/// Chiamate all'API del vocabolario CPV (`/api/v1/cpv`, api/src/routers/cpv.py): albero, ricerca,
/// dettaglio con il percorso, proposte di AURA e, per l'amministratore, stato, aggiornamento e
/// importazione del file di TED.
class CpvApi {
  CpvApi(this.api);

  final ApiClient api;

  static const base = '/api/v1/cpv';

  List<Map<String, dynamic>> _lista(dynamic v, String chiave) =>
      ((v as Map<String, dynamic>)[chiave] as List).cast<Map<String, dynamic>>();

  /// {padre, figli: [{codice, descrizione, livello, livello_nome, proponibile, non_proponibile, figli,
  /// coerente, natura}], versione}; senza [padre] le divisioni.
  Future<Map<String, dynamic>> albero({String? padre, String? natura}) async => await api.get('$base/albero',
      query: {'padre': ?padre, 'natura': ?natura}) as Map<String, dynamic>;

  /// Codici per parole o per codice (anche l'inizio), ciascuno con il percorso.
  Future<List<Map<String, dynamic>>> cerca(String q, {String? natura, int limite = 50}) async => _lista(
      await api.get('$base/cerca', query: {'q': q, 'natura': ?natura, 'limite': '$limite'}),
      'risultati');

  /// Il codice con percorso, livello, `proponibile` e descrizioni in tutte le lingue.
  Future<Map<String, dynamic>> dettaglio(String codice) async =>
      await api.get('$base/${Uri.encodeComponent(codice)}') as Map<String, dynamic>;

  /// {proposte: [{codice, descrizione, percorso, punteggio, motivo, parole, fonte}], modello, avviso}
  Future<Map<String, dynamic>> suggerisci(String testo,
          {String? natura, String? contesto, int limite = 5, bool usaModello = true}) async =>
      await api.post('$base/suggerisci', {
        'testo': testo,
        'natura': ?natura,
        'contesto': ?contesto,
        'limite': limite,
        'usa_modello': usaModello,
      }) as Map<String, dynamic>;

  // --- amministrazione del vocabolario (Archivi → Aggiornamenti) ---

  Future<Map<String, dynamic>> stato() async => await api.get('$base/stato') as Map<String, dynamic>;

  /// Mette in coda il controllo sull'Ufficio delle pubblicazioni UE (lo esegue il worker).
  Future<Map<String, dynamic>> aggiorna() async => await api.post('$base/aggiorna') as Map<String, dynamic>;

  /// Importa il file di TED (XML, XLSX, XLS, CSV o ZIP): restituisce il nuovo stato.
  Future<Map<String, dynamic>> importa(String nome, Uint8List bytes) async =>
      await api.postMultipart('$base/importa', campi: const {}, campoFile: 'file', bytes: bytes, nomeFile: nome)
          as Map<String, dynamic>;
}

/// Nature della prestazione del modulo RUP e loro etichette.
const etichetteNaturaCpv = {
  'lavori': 'Lavori',
  'servizi': 'Servizi',
  'servizi_intellettuali': 'Servizi di natura intellettuale',
  'fornitura': 'Fornitura',
  'fornitura_posa': 'Fornitura con posa',
};

/// Avviso del comunicato ANAC del 9/5/2023 sulla scelta del codice.
const avvisoAnacCpv = 'Verificare che il codice sia coerente con l\'oggetto del contratto, nella descrizione e nei '
    'livelli superiori dell\'albero (comunicato ANAC del 9/5/2023): forniture = divisioni 03-44 e 48, '
    'lavori = 45, servizi = 50-98. Si scelgono solo categorie e sottocategorie (non i codici «-0», '
    'che alcune piattaforme regionali non accettano).';

/// La natura delle divisioni (forniture, lavori, servizi) coerente con la natura del modulo.
bool coerenteCpv(String codice, String? natura) {
  if (natura == null) return true;
  final d = int.tryParse(codice.length >= 2 ? codice.substring(0, 2) : '') ?? 0;
  return switch (natura) {
    'lavori' => d == 45,
    'servizi' || 'servizi_intellettuali' => d >= 50,
    'fornitura' || 'fornitura_posa' => d < 45 || d == 48,
    _ => true,
  };
}
