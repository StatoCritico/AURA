/// Controllo del codice CIG mentre si scrive: lo stesso algoritmo di `common/contratti/cig.py`
/// (verificato dal backend su 1.237 CIG reali dell'AUSL). Il carattere di controllo dipende dal
/// sistema che ha rilasciato il CIG:
/// - SmartCIG (prima lettera X, Y o Z): `int(c[1:3], 16) == int(c[3:], 16) * 211 % 251`;
/// - SIMOG (prime 7 cifre decimali): `int(c[7:], 16) == int(c[:7]) * 211 % 4091`;
/// - PCP, serie A e B: `int(c[7:], 16) == (int(c[1:7], 16) * 211 + (211 se A, 422 se B)) % 4091`.
///
/// I test (test/cig_test.dart) usano gli stessi esempi del backend.
library;

final _esadecimale = RegExp(r'^[0-9A-F]+$');
final _cifre = RegExp(r'^[0-9]+$');

/// Il CIG come si salva: maiuscolo, senza spazi.
String normalizzaCig(String c) => c.replaceAll(RegExp(r'\s'), '').toUpperCase();

int? _hex(String s) => _esadecimale.hasMatch(s) ? int.parse(s, radix: 16) : null;

/// Sistema che ha rilasciato il CIG secondo la forma: `smartcig`, `simog`, `pcp`; null se la
/// forma non è di nessuno (il codice può comunque non essere valido: vedi [cigValido]).
String? sistemaCig(String codice) {
  final c = normalizzaCig(codice);
  if (c.length != 10) return null;
  if ('XYZ'.contains(c[0]) && _esadecimale.hasMatch(c.substring(1))) return 'smartcig';
  if ((c[0] == 'A' || c[0] == 'B') && _esadecimale.hasMatch(c.substring(1))) return 'pcp';
  if (_cifre.hasMatch(c.substring(0, 7)) && _esadecimale.hasMatch(c.substring(7))) return 'simog';
  return null;
}

/// Il CIG ha la forma giusta e il carattere di controllo torna.
bool cigValido(String codice) {
  final c = normalizzaCig(codice);
  switch (sistemaCig(c)) {
    case 'smartcig':
      final controllo = _hex(c.substring(1, 3)), corpo = _hex(c.substring(3));
      return controllo != null && corpo != null && controllo == corpo * 211 % 251;
    case 'simog':
      final controllo = _hex(c.substring(7));
      return controllo != null && controllo == int.parse(c.substring(0, 7)) * 211 % 4091;
    case 'pcp':
      final corpo = _hex(c.substring(1, 7)), controllo = _hex(c.substring(7));
      if (corpo == null || controllo == null) return false;
      return controllo == (corpo * 211 + (c[0] == 'A' ? 211 : 422)) % 4091;
    default:
      return false;
  }
}

/// Lettere e cifre che si scambiano facilmente copiando un CIG a mano.
const _scambi = {
  'O': ['0'], '0': ['O'], 'I': ['1'], 'L': ['1'], '1': ['I'], 'S': ['5'], '5': ['S'], 'G': ['6'], '6': ['G'],
  'B': ['8'], '8': ['B'], 'Z': ['2'], '2': ['Z'], 'Q': ['0'], 'U': ['0'], 'D': ['0'],
};

/// CIG validi che differiscono da [codice] per un solo carattere scambiato (O/0, I/1, S/5…):
/// suggerimenti per chi ha copiato male. Vuoto se il codice è già valido o se non c'è niente da
/// proporre.
List<String> correzioniPossibili(String codice) {
  final c = normalizzaCig(codice);
  if (c.length != 10 || cigValido(c)) return const [];
  final proposte = <String>{};
  for (var i = 0; i < c.length; i++) {
    for (final altro in _scambi[c[i]] ?? const <String>[]) {
      final prova = c.substring(0, i) + altro + c.substring(i + 1);
      if (cigValido(prova)) proposte.add(prova);
    }
  }
  return proposte.toList()..sort();
}

/// Messaggio per il campo CIG mentre si scrive: null se va bene (o se è vuoto).
String? messaggioCig(String codice) {
  final c = normalizzaCig(codice);
  if (c.isEmpty) return null;
  if (c.length < 10) return 'Il CIG ha 10 caratteri (ne mancano ${10 - c.length})';
  if (c.length > 10) return 'Il CIG ha 10 caratteri (ce ne sono ${c.length - 10} in più)';
  if (cigValido(c)) return null;
  final proposte = correzioniPossibili(c);
  if (proposte.isNotEmpty) return 'Il CIG non è valido: forse ${proposte.join(' o ')}?';
  if (sistemaCig(c) == null) {
    return 'Forma non riconosciuta: un CIG comincia con X, Y o Z (SmartCIG), con A o B (PCP) o con 7 cifre (SIMOG)';
  }
  return 'Il carattere di controllo non torna: ricontrolla il codice';
}

/// Nome del sistema per l'interfaccia.
String etichettaSistemaCig(String? sistema) => switch (sistema) {
      'smartcig' => 'SmartCIG',
      'simog' => 'SIMOG',
      'pcp' => 'PCP',
      _ => '—',
    };
