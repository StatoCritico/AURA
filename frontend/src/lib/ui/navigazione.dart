import 'package:flutter/foundation.dart';

/// Una richiesta di passare a un'altra voce del menu principale, con la scheda da aprire e i
/// parametri per la pagina di destinazione.
@immutable
class RichiestaNavigazione {
  const RichiestaNavigazione(this.voce, {this.scheda, this.parametri = const {}});

  /// Chiave canonica della voce (COORDINAMENTO_AGENTI.md): 'atti', 'contratti', 'patrimonio'...
  final String voce;

  /// Nome della scheda della pagina da aprire (es. 'Crea atto'), come `AttiPage.scheda`.
  final String? scheda;

  /// Dati per la pagina di destinazione (es. {'contratto_id': ..., 'ccnn': 'CC06'}).
  final Map<String, Object?> parametri;

  @override
  String toString() => 'RichiestaNavigazione($voce, scheda: $scheda, parametri: $parametri)';
}

/// Navigazione tra le voci del menu di AURA senza che le pagine si conoscano.
///
/// Chi vuole spostare l'utente chiama [vai] (o una scorciatoia come [apriCreaAtto]); il menu
/// (`home_shell.dart`, dell'agente generale) ascolta [NavigazioneAura.istanza], apre la voce
/// [RichiestaNavigazione.voce] con la scheda indicata; la pagina di destinazione, quando si
/// costruisce, prende i parametri con [prendiParametri] (che li consuma: un secondo accesso
/// alla voce dal menu parte pulito).
///
/// Le vecchie voci diventate schede (30/11/2026: `assistente` in Atti, `feedback` in Strumenti,
/// `anticorruzione` e `performance` nella voce `trasparenza`, la cui vecchia pagina è la scheda
/// "Verifiche ANAC") si chiedono ancora con la loro chiave: il menu apre la voce che le contiene
/// sulla scheda giusta, e la [RichiestaNavigazione.scheda] diventa la sotto-scheda
/// (`vociSpostate` in `home_shell.dart`). Es. `vai('performance', scheda: 'Proposte')`.
///
/// Collegamento nel menu (per il coordinatore), in `_HomeShellState`:
/// ```dart
/// @override
/// void initState() {
///   super.initState();
///   NavigazioneAura.istanza.addListener(_suNavigazione);
/// }
/// @override
/// void dispose() {
///   NavigazioneAura.istanza.removeListener(_suNavigazione);
///   super.dispose();
/// }
/// void _suNavigazione() {
///   final r = NavigazioneAura.istanza.richiesta;
///   if (r == null) return;
///   final i = /* indice della voce con chiave r.voce */;
///   if (i >= 0) _seleziona(i, scheda: r.scheda);
/// }
/// ```
/// Nella pagina Atti, scheda "Crea atto" (agente atti):
/// ```dart
/// final p = NavigazioneAura.istanza.prendiParametri('atti');
/// final contrattoId = p?['contratto_id'] as String?;   // poi GET /api/v1/contratti/contratti/<id>/dati-atto
/// ```
class NavigazioneAura extends ChangeNotifier {
  NavigazioneAura._();

  static final NavigazioneAura istanza = NavigazioneAura._();

  RichiestaNavigazione? _richiesta;
  final Map<String, Map<String, Object?>> _parametri = {};

  /// L'ultima richiesta (per chi ascolta).
  RichiestaNavigazione? get richiesta => _richiesta;

  /// true se qualcuno (il menu) ascolta le richieste: altrimenti la navigazione non avviene e
  /// chi la chiede può avvisare l'utente.
  bool get collegata => hasListeners;

  /// Chiede di aprire la voce [voce], con la [scheda] e i [parametri] indicati.
  void vai(String voce, {String? scheda, Map<String, Object?> parametri = const {}}) {
    _richiesta = RichiestaNavigazione(voce, scheda: scheda, parametri: parametri);
    _parametri[voce] = parametri;
    notifyListeners();
  }

  RichiestaNavigazione? _dallIndirizzo;

  /// Il collegamento con cui si è aperta l'app: `#voce`, `#/voce`, `#voce/Scheda` o `#voce/Scheda?nome=valore` (le e-mail di AURA). Si
  /// legge prima di avviare Flutter, che riscrive l'indirizzo; il menu lo segue dopo l'accesso ([seguiIndirizzo]).
  void daIndirizzo(String frammento) {
    final testo = frammento.replaceFirst(RegExp('^/+'), '');
    final u = testo.isEmpty ? null : Uri.tryParse(testo);
    if (u == null || u.hasScheme || u.hasAuthority || u.pathSegments.isEmpty || !RegExp(r'^[a-z_]+$').hasMatch(u.pathSegments.first)) return;
    final scheda = u.pathSegments.skip(1).join('/');
    try {
      _dallIndirizzo =
          RichiestaNavigazione(u.pathSegments.first, scheda: scheda.isEmpty ? null : scheda, parametri: {...u.queryParameters});
    } on FormatException {
      return; // caratteri codificati male: si apre la Home
    }
  }

  /// Apre la voce del collegamento, una volta sola.
  void seguiIndirizzo() {
    final r = _dallIndirizzo;
    _dallIndirizzo = null;
    if (r != null) vai(r.voce, scheda: r.scheda, parametri: r.parametri);
  }

  /// I parametri lasciati per la voce [voce] dall'ultima richiesta; li consuma.
  Map<String, Object?>? prendiParametri(String voce) => _parametri.remove(voce);

  /// I parametri lasciati per la voce [voce], senza consumarli.
  Map<String, Object?>? parametri(String voce) => _parametri[voce];

  // --- Scorciatoie ---------------------------------------------------------------------------

  /// Atti → Crea atto preimpostato con il contratto: la pagina legge `contratto_id` (e `ccnn`,
  /// il codice degli appalti vigente alla nascita del contratto, che sceglie i modelli) e
  /// chiede i dati a `GET /api/v1/contratti/contratti/<contratto_id>/dati-atto`.
  static void apriCreaAtto(String contrattoId, {String? ccnn}) => istanza.vai(
        'atti',
        scheda: 'I miei atti', // scheda dell'area Atti che crea l'atto del contratto
        parametri: {'contratto_id': contrattoId, 'ccnn': ?ccnn},
      );
}
