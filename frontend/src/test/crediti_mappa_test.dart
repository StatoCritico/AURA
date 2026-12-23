import 'package:atti_pa/ui/crediti.dart';
import 'package:atti_pa/util/nota_mappa.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

/// Nota sotto le mappe (23/12/2026): ridotta a icona nella mappa, sparisce anche la riga dei componenti esterni;
/// le altre pagine la mostrano sempre.
void main() {
  testWidgets('la riga sotto la mappa segue la scelta, le altre no', (tester) async {
    addTearDown(() => notaMappaChiusa.value = false);
    await tester.pumpWidget(const MaterialApp(home: Scaffold(body: Column(children: [
          CreditiPagina.mappa(['maplibre']),
          CreditiPagina(['searxng']),
        ])))); // fmt: skip
    expect(find.text('Componenti esterni: '), findsNWidgets(2));
    notaMappaChiusa.value = true;
    await tester.pump();
    expect(find.text('MapLibre GL JS'), findsNothing);
    expect(find.text('Componenti esterni: '), findsOneWidget);
    notaMappaChiusa.value = false;
    await tester.pump();
    expect(find.text('MapLibre GL JS'), findsOneWidget);
  });
}
