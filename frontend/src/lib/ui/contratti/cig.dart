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

/// Sistema che ha rilasciato il CIG dal primo carattere (null se non si riconosce): `smartcig`,
/// `simog` o `pcp`. Non controlla il carattere di controllo (vedi [cigValido]).
String? sistemaCig(String codice) {
  final c = normalizzaCig(codice);
  if (c.length != 10) return null;
  if ('XYZ'.contains(c[0])) return 'smartcig';
  if (_cifre.hasMatch(c.substring(0, 7))) return 'simog';
  if (c[0] == 'A' || c[0] == 'B') return 'pcp';
  return null;
}

/// Il CIG ha 10 caratteri e il controllo interno torna.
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

const _esadecimali = '0123456789ABCDEF';
const _prime = '0123456789ABXYZ'; // primo carattere: cifra (SIMOG), A/B (PCP), X/Y/Z (SmartCIG)

/// CIG validi che differiscono da [codice] per due caratteri vicini scambiati o per un solo
/// carattere sbagliato (al massimo [massimo], in quest'ordine), come `correzioni_possibili` del
/// backend: solo suggerimenti. Vuoto se il codice è già valido o non ha 10 caratteri.
List<String> correzioniPossibili(String codice, {int massimo = 10}) {
  final c = normalizzaCig(codice);
  if (c.length != 10 || cigValido(c)) return const [];
  final trovati = <String>[];
  void prova(String x) {
    if (x != c && !trovati.contains(x) && cigValido(x)) trovati.add(x);
  }

  for (var i = 0; i < 9; i++) {
    prova(c.substring(0, i) + c[i + 1] + c[i] + c.substring(i + 2));
  }
  for (var i = 0; i < 10; i++) {
    for (final lettera in (i == 0 ? _prime : _esadecimali).split('')) {
      prova(c.substring(0, i) + lettera + c.substring(i + 1));
    }
  }
  return trovati.take(massimo).toList();
}

/// Messaggio per il campo CIG mentre si scrive: null se va bene (o se è ancora vuoto).
String? messaggioCig(String codice) {
  final c = normalizzaCig(codice);
  if (c.isEmpty) return null;
  if (c.length != 10) return 'Il CIG ha 10 caratteri (qui ${c.length})';
  if (sistemaCig(c) == null) {
    return 'CIG non riconosciuto: inizia con una cifra (SIMOG), con A o B (PCP) o con X, Y, Z (SmartCIG)';
  }
  if (cigValido(c)) return null;
  final proposte = correzioniPossibili(c, massimo: 3);
  const testo = 'Il codice di controllo del CIG non torna: controlla di averlo copiato bene';
  return proposte.isEmpty ? testo : '$testo (forse ${proposte.join(', ')}?)';
}

/// Nome del sistema per l'interfaccia.
String etichettaSistemaCig(String? sistema) => switch (sistema) {
      'smartcig' => 'SmartCIG',
      'simog' => 'SIMOG',
      'pcp' => 'PCP',
      _ => '—',
    };
