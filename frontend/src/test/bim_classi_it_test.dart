import 'dart:io';

import 'package:atti_pa/ui/bim/classi_it.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('stessi nomi italiani nell\'app e nel visualizzatore', () {
    final ts = File('../../bim/src/web/dati/classi_it.ts').readAsStringSync();
    final suoi = {for (final m in RegExp(r'^  (Ifc\w+): "([^"]+)"', multiLine: true).allMatches(ts)) m[1]!: m[2]!};
    expect(suoi, isNotEmpty);
    expect(nomiClassi, suoi);
  }, skip: !File('../../bim/src/web/dati/classi_it.ts').existsSync() ? 'fuori dal repository (immagine del frontend)' : false);

  test('nome breve ed esteso', () {
    expect((nomeClasse('IfcWall'), classeEstesa('IfcWall')), ('Muro', 'Muro (IfcWall)'));
    expect((nomeClasse('IfcXyz'), classeEstesa('IfcXyz'), nomeClasse(null)), ('IfcXyz', 'IfcXyz', ''));
  });
}
