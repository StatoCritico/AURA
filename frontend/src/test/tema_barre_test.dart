import 'package:atti_pa/main.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

/// Tema dell'app: barre di scorrimento sempre visibili, anche sulle tabelle larghe.
void main() {
  testWidgets('barre di scorrimento sempre visibili nel tema', (tester) async {
    late ThemeData tema;
    // la transizione con il logo dell'ente vuole l'utente: qui basta quella predefinita
    final base = temaApp().copyWith(pageTransitionsTheme: const PageTransitionsTheme());
    await tester.pumpWidget(MaterialApp(
      theme: base,
      home: Scaffold(
        body: Builder(builder: (context) {
          tema = Theme.of(context);
          final controllo = ScrollController();
          return Scrollbar(
            controller: controllo,
            child: SingleChildScrollView(
              controller: controllo,
              scrollDirection: Axis.horizontal,
              child: DataTable(
                columns: [for (var i = 0; i < 20; i++) DataColumn(label: Text('Colonna $i'))],
                rows: [
                  DataRow(cells: [for (var i = 0; i < 20; i++) DataCell(Text('valore $i'))]),
                ],
              ),
            ),
          );
        }),
      ),
    ));
    await tester.pumpAndSettle();
    expect(tema.scrollbarTheme.thumbVisibility?.resolve({}), isTrue);
    expect(tema.scrollbarTheme.trackVisibility?.resolve({}), isTrue);
    expect(find.byType(DataTable), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
