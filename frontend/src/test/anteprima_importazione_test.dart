import 'package:atti_pa/ui/anteprima_importazione.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

/// Anteprima delle importazioni di strutture e operatori (30/12/2026).
void main() {
  Future<bool?> apri(WidgetTester tester, List<RigaImportata> righe, String premi) async {
    tester.view.physicalSize = const Size(360, 760);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    bool? esito;
    await tester.pumpWidget(MaterialApp(
      home: Builder(
        builder: (context) => TextButton(
          onPressed: () async => esito = await confermaImportazione(context,
              titolo: 'Importa', righe: righe, invariate: 3, avvisi: const ['Senza la colonna «padre»'], scartate: const ['Riga 4: tipo non valido']),
          child: const Text('via'),
        ),
      ),
    ));
    await tester.tap(find.text('via'));
    await tester.pumpAndSettle();
    if (righe.isNotEmpty) {
      expect(find.textContaining('Nuove: 1 · da aggiornare: 1 · uguali: 3 · scartate: 1'), findsOneWidget);
      expect(find.text('responsabile: da «Anna» a vuoto'), findsOneWidget);
      expect(find.text('Riga 4: tipo non valido'), findsOneWidget);
    }
    expect(find.text('Senza la colonna «padre»'), findsOneWidget);
    await tester.tap(find.text(premi).last);
    await tester.pumpAndSettle();
    return esito;
  }

  const righe = <RigaImportata>[
    (nome: 'UT – Ufficio', nuova: false, cambi: [('responsabile', 'Anna', '')]),
    (nome: 'NUOVA – Nuova', nuova: true, cambi: [('telefono', '', '1')]),
  ];
  testWidgets('differenze, avvisi e scarti; Importa', (tester) async => expect(await apri(tester, righe, 'Importa'), isTrue));
  testWidgets('Annulla non importa', (tester) async => expect(await apri(tester, righe, 'Annulla'), isFalse));
  testWidgets('niente da scrivere: solo Chiudi', (tester) async {
    expect(await apri(tester, const [], 'Chiudi'), isFalse);
  });
}
