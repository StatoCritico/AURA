import 'package:atti_pa/ui/contratti/cig.dart';
import 'package:flutter_test/flutter_test.dart';

/// Controllo del CIG in Dart (stesso algoritmo di common/contratti/cig.py). Codici inventati,
/// costruiti con le regole del contratto comune: nessun CIG reale.
void main() {
  const validi = {
    'ZC81A2B3C4': 'smartcig',
    'X650F00BA1': 'smartcig',
    'YA4ABCDEF0': 'smartcig',
    '1234567CE7': 'simog',
    '9876543D1B': 'simog',
    'A01B2C37A8': 'pcp',
    'B00ABCD7E9': 'pcp',
  };

  test('CIG validi e sistema', () {
    for (final e in validi.entries) {
      expect(cigValido(e.key), isTrue, reason: e.key);
      expect(sistemaCig(e.key), e.value, reason: e.key);
      expect(messaggioCig(e.key), isNull, reason: e.key);
    }
    // minuscole e spazi non contano
    expect(cigValido(' zc81a2b3c4 '), isTrue);
    expect(normalizzaCig(' zc81 a2b3c4'), 'ZC81A2B3C4');
  });

  test('CIG non validi', () {
    for (final c in [
      'ZC81A2B3C5', // controllo SmartCIG sbagliato
      'Z001A2B3C4',
      '1234567CE8', // controllo SIMOG sbagliato
      'A01B2C37A9', // controllo PCP sbagliato
      'B01B2C37A8', // serie B con il controllo della serie A
      'K123456789', // forma sconosciuta
      'ZC81A2B3C', // corto
      'ZC81A2B3C44', // lungo
      'ZG81A2B3C4', // G non è esadecimale
      '',
    ]) {
      expect(cigValido(c), isFalse, reason: c);
    }
    expect(sistemaCig('K123456789'), isNull);
    expect(messaggioCig(''), isNull);
    expect(messaggioCig('ZC81'), contains('ne mancano 6'));
    expect(messaggioCig('K123456789'), contains('Forma non riconosciuta'));
    expect(messaggioCig('ZC81A2B3C5'), contains('controllo non torna'));
  });

  test('correzioni dei caratteri scambiati', () {
    // la lettera O al posto dello zero
    expect(correzioniPossibili('X65OF00BA1'), contains('X650F00BA1'));
    expect(messaggioCig('X65OF00BA1'), contains('forse X650F00BA1'));
    expect(correzioniPossibili('X650F00BA1'), isEmpty);
  });
}
