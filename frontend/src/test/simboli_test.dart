import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';

/// I codici che un carattere TrueType sa disegnare (tabella cmap, formati 4 e 12).
Set<int> codiciDi(String file) {
  final b = ByteData.sublistView(File(file).readAsBytesSync());
  int u16(int i) => b.getUint16(i);
  int u32(int i) => b.getUint32(i);
  final codici = <int>{};
  for (var t = 0; t < u16(4); t++) {
    final riga = 12 + 16 * t;
    if (String.fromCharCodes([for (var i = 0; i < 4; i++) b.getUint8(riga + i)]) != 'cmap') continue;
    final cmap = u32(riga + 8);
    for (var s = 0; s < u16(cmap + 2); s++) {
      final d = cmap + u32(cmap + 4 + 8 * s + 4);
      if (u16(d) == 4) {
        final n = u16(d + 6) ~/ 2, inizi = d + 16 + 2 * n;
        for (var k = 0; k < n; k++) {
          final scarto = u16(inizi + 4 * n + 2 * k), delta = u16(inizi + 2 * n + 2 * k);
          for (var c = u16(inizi + 2 * k); c <= u16(d + 14 + 2 * k) && c < 0xFFFF; c++) {
            final g = scarto == 0 ? c + delta : u16(inizi + 4 * n + 2 * k + scarto + 2 * (c - u16(inizi + 2 * k)));
            if (g & 0xFFFF != 0) codici.add(c);
          }
        }
      } else if (u16(d) == 12) {
        for (var k = 0; k < u32(d + 12); k++) {
          for (var c = u32(d + 16 + 12 * k); c <= u32(d + 20 + 12 * k); c++) {
            codici.add(c);
          }
        }
      }
    }
  }
  return codici;
}

void main() {
  // un simbolo che manca si vede solo nell'app vera: Flutter lo cerca su un sito esterno, la CSP lo vieta e resta un rettangolo
  test('ogni simbolo scritto nell\'app è in Roboto o in SimboliAura', () {
    final riserva = codiciDi('assets/fonts/SimboliAura.ttf');
    expect(riserva, containsAll('→▾✓✗'.runes));
    final noti = {
      for (final peso in ['Regular', 'Medium', 'Bold', 'Italic']) ...codiciDi('assets/fonts/Roboto-$peso.ttf'),
    };
    final mancano = <String>[];
    for (final f in Directory('lib').listSync(recursive: true).whereType<File>().where((f) => f.path.endsWith('.dart'))) {
      for (final (i, riga) in f.readAsLinesSync().indexed) {
        for (final c in riga.replaceFirst(RegExp(r'(^|\s)//.*'), '').runes) {
          final privato = c >= 0xE000 && c < 0xF900; // icone e segnaposto interni
          if (c > 127 && !privato && !noti.contains(c) && !riserva.contains(c)) mancano.add('${f.path}:${i + 1} ${String.fromCharCode(c)}');
        }
      }
    }
    expect(mancano, isEmpty, reason: 'si aggiungono in frontend/icone/genera.py');
  });
}
