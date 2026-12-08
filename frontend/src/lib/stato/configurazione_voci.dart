import 'package:flutter/foundation.dart';

import '../api/api_client.dart';

/// AURA – configurazione delle voci del menu (8/12/2026): quali funzioni sono pronte e, per
/// l'amministratore, che cosa manca e dove si configura. Viene da
/// `GET /api/v1/configurazione/voci` (registro in common/configurazione_voci.py); la legge
/// home_shell.dart all'avvio e di nuovo dopo il passaggio da Amministrazione o Archivi (dove si
/// configura) o quando è più vecchia di [validita]. Le voci assenti valgono configurate (API
/// precedente, errore di lettura, test delle singole pagine).

/// Una cosa da configurare: che cosa e dove (percorso nell'interfaccia o variabile del file .env).
class RequisitoVoce {
  const RequisitoVoce(this.cosa, this.dove);

  RequisitoVoce.daJson(Map<String, dynamic> j)
      : cosa = j['cosa'] as String? ?? '',
        dove = j['dove'] as String? ?? '';

  final String cosa;
  final String dove;
}

/// Stato di una voce: [configurata] false = pulsante arancio; [limitata]: funziona ma una parte
/// no. [mancanti] e [limitazioni] solo per l'amministratore.
class StatoConfigurazioneVoce {
  const StatoConfigurazioneVoce({
    this.configurata = true,
    this.limitata = false,
    this.mancanti = const [],
    this.limitazioni = const [],
  });

  StatoConfigurazioneVoce.daJson(Map<String, dynamic> j)
      : configurata = j['configurata'] != false,
        limitata = j['limitata'] == true,
        mancanti = [for (final r in (j['mancanti'] as List? ?? const [])) RequisitoVoce.daJson(Map<String, dynamic>.from(r as Map))],
        limitazioni = [
          for (final r in (j['limitazioni'] as List? ?? const [])) RequisitoVoce.daJson(Map<String, dynamic>.from(r as Map)),
        ];

  final bool configurata;
  final bool limitata;
  final List<RequisitoVoce> mancanti;
  final List<RequisitoVoce> limitazioni;
}

class ConfigurazioneVoci extends ChangeNotifier {
  ConfigurazioneVoci();

  /// Quella dell'app (una sola sessione per scheda del browser).
  static final istanza = ConfigurazioneVoci();

  static const percorso = '/api/v1/configurazione/voci';

  /// Dopo quanto si rilegge passando da una voce all'altra (come la memoria dell'API).
  static const validita = Duration(seconds: 60);

  Map<String, StatoConfigurazioneVoce> _voci = const {};
  DateTime? _letta;
  Future<void>? _inCorso;

  /// La voce [chiave] (principale o scheda di vociMenu); null: nessuna informazione.
  StatoConfigurazioneVoce? di(String chiave) => _voci[chiave];

  /// La voce è configurata (true anche senza informazioni).
  bool configurata(String chiave) => _voci[chiave]?.configurata ?? true;

  /// Rilegge dall'API; [aggiorna]: anche la memoria dell'API (dopo una modifica della
  /// configurazione). Gli errori si ignorano: restano i colori del solo permesso.
  Future<void> carica(ApiClient api, {bool aggiorna = false}) =>
      _inCorso ??= _carica(api, aggiorna).whenComplete(() => _inCorso = null);

  /// Rilegge se la lettura è più vecchia di [validita].
  Future<void> seVecchia(ApiClient api) async {
    final letta = _letta;
    if (letta == null || DateTime.now().difference(letta) > validita) await carica(api);
  }

  Future<void> _carica(ApiClient api, bool aggiorna) async {
    try {
      final r = await api.get(percorso, query: aggiorna ? const {'aggiorna': '1'} : null);
      if (r is Map && r['voci'] is Map) imposta(Map<String, dynamic>.from(r['voci'] as Map));
      _letta = DateTime.now();
    } catch (e) {
      debugPrint('Configurazione delle voci non letta: $e');
    }
  }

  /// Imposta le voci dalla risposta dell'API (anche nei test).
  void imposta(Map<String, dynamic> voci) {
    _voci = {
      for (final e in voci.entries)
        if (e.value is Map) e.key: StatoConfigurazioneVoce.daJson(Map<String, dynamic>.from(e.value as Map)),
    };
    notifyListeners();
  }

  /// Torna allo stato iniziale (tutto configurato): all'uscita e nei test.
  void azzera() {
    _voci = const {};
    _letta = null;
    notifyListeners();
  }
}
