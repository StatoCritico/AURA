import 'package:flutter/foundation.dart';

import '../navigazione.dart';
import 'comuni_bim.dart';

/// Un modello aperto nel visualizzatore: una versione convertita.
@immutable
class ModelloAperto {
  const ModelloAperto({required this.versione, required this.modello, required this.titolo, this.disciplina, this.numero});

  final String versione;
  final String modello;
  final String titolo;
  final String? disciplina;
  final int? numero;

  String get etichetta => numero == null ? titolo : '$titolo (v$numero)';

  /// La voce del messaggio «apri» del visualizzatore.
  Map<String, Object?> get messaggio => {'id': versione, 'titolo': etichetta, 'disciplina': disciplina};
}

/// Lo stato comune alle schede della voce BIM: la sede scelta, i modelli aperti insieme, che cosa mostrare nel
/// modello all'apertura (elementi di un esito, vista di una segnalazione) e l'ultimo stato del visualizzatore, che si
/// ritrova tornando sulla scheda.
class StatoBim extends ChangeNotifier {
  Riga? _sede;
  List<ModelloAperto> _aperti = const [];
  List<Map<String, Object?>> _daMostrare = const [];

  /// Ultimo stato del visualizzatore (messaggio «stato»): vale finché i modelli aperti restano gli stessi.
  Object? vista;

  /// Rilievi (nuvole di punti) da accendere nel visualizzatore: id e titolo. Si possono aprire anche senza modelli.
  Map<String, String> _nuvole = const {};
  Map<String, String> get nuvole => _nuvole;

  /// Che cosa c'è da aprire nel visualizzatore: niente, finché non si sceglie un modello o un rilievo.
  bool get nienteDaAprire => _aperti.isEmpty && _nuvole.isEmpty;

  void mostraNuvola(String id, String titolo) {
    _nuvole = {..._nuvole, id: titolo};
    vista = null;
    notifyListeners();
    vaiA?.call('Visualizzatore');
  }

  void togliNuvola(String id) {
    if (!_nuvole.containsKey(id)) return;
    _nuvole = {..._nuvole}..remove(id);
    vista = null;
    notifyListeners();
  }

  /// Il contratto del giornale dei lavori: resta cambiando scheda (può coprire più sedi).
  Riga? contratto;

  void scegliContratto(Riga c) {
    contratto = c;
    notifyListeners();
  }

  /// Che cosa aprire arrivando da un'e-mail: `segnalazione` o `approvazione` con il suo id (collegamento.dart).
  Map<String, String> _daAprire = const {};

  String? daAprire(String cosa) => _daAprire[cosa];

  void chiediApertura(String cosa, String id) {
    _daAprire = {cosa: id};
    notifyListeners();
  }

  String? prendiDaAprire(String cosa) {
    final id = _daAprire[cosa];
    if (id != null) _daAprire = const {};
    return id;
  }

  Riga? get sede => _sede;
  String? get sedeId => _sede == null ? null : '${_sede!['id']}';
  List<ModelloAperto> get aperti => _aperti;

  /// Apre un'altra scheda della voce (la mette BimPage).
  void Function(String scheda)? vaiA;

  void scegliSede(Riga? sede) {
    if (sede != null && '${sede['id']}' == sedeId) return;
    _sede = sede;
    _aperti = const [];
    _nuvole = const {};
    _daMostrare = const [];
    vista = null;
    notifyListeners();
  }

  void apri(List<ModelloAperto> modelli) {
    if (listEquals([for (final m in modelli) m.versione], [for (final m in _aperti) m.versione])) return;
    _aperti = List.unmodifiable(modelli);
    vista = null;
    notifyListeners();
  }

  bool eAperto(String versione) => _aperti.any((m) => m.versione == versione);

  /// Aggiunge o toglie un modello; un'altra versione dello stesso modello prende il posto della precedente.
  void cambia(ModelloAperto m) => apri(eAperto(m.versione)
      ? [for (final a in _aperti) if (a.versione != m.versione) a]
      : [for (final a in _aperti) if (a.modello != m.modello) a, m]);

  /// Porta nel visualizzatore: i messaggi (evidenzia, vista) partono quando i modelli sono caricati.
  void mostraNelModello(List<Map<String, Object?>> messaggi, {List<ModelloAperto>? modelli, String scheda = 'Visualizzatore'}) {
    if (modelli != null && modelli.isNotEmpty) apri(modelli);
    _daMostrare = messaggi;
    notifyListeners();
    vaiA?.call(scheda);
  }

  bool get daMostrare => _daMostrare.isNotEmpty;

  List<Map<String, Object?>> prendiDaMostrare() {
    final m = _daMostrare;
    _daMostrare = const [];
    return m;
  }

  /// Archivi, sulla scheda [scheda] (Server MCP, Percorsi).
  void apriArchivi(String scheda) => NavigazioneAura.istanza.vai('archivi', scheda: scheda);
}
