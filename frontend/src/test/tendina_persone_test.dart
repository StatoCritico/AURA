import 'package:atti_pa/ui/comune/campi_scheda.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

/// Utente di un ruolo nella scheda (richiesta dell'utente, 30/12/2026): casella a discesa, si cerca dal cognome.
void main() {
  testWidgets('la tendina si apre dalla freccia; il cognome e Invio salvano il nome utente', (tester) async {
    const nomi = {'m.bianchi': 'Bianchi Maria (m.bianchi)', 'm.rossi': 'Rossi Mario (m.rossi)'};
    final salvati = <String>[];
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: CasellaScheda(
          etichetta: 'Utente di AURA',
          testo: '',
          tendina: true,
          soloVoci: true,
          mostra: (v) => nomi[v] ?? v,
          suggerimenti: (q) async => [for (final e in nomi.entries) if (e.value.toLowerCase().startsWith(q.toLowerCase())) e.key],
          onSalva: (t) async => salvati.add(t),
        ),
      ),
    ));
    expect(find.text('Rossi Mario (m.rossi)'), findsNothing);
    await tester.tap(find.byTooltip('Apri l\'elenco'));
    await tester.pumpAndSettle();
    expect(find.text('Bianchi Maria (m.bianchi)'), findsOneWidget);
    expect(find.text('Rossi Mario (m.rossi)'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'ros');
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pumpAndSettle();
    expect(find.text('Bianchi Maria (m.bianchi)'), findsNothing);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(salvati, ['m.rossi']);
  });
}
