import 'package:atti_pa/ui/comuni.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

/// Un errore dato da una finestra aperta sta sopra la finestra e il suo velo, non sotto; dalla pagina resta lo SnackBar.
void main() {
  testWidgets('messaggi della pagina e della finestra', (tester) async {
    late BuildContext pagina, finestra;
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: Builder(builder: (c) {
      pagina = c;
      return const SizedBox();
    }))));
    mostraErrore(pagina, 'errore della pagina');
    await tester.pump();
    expect(find.widgetWithText(SnackBar, 'errore della pagina'), findsOneWidget);

    showDialog<void>(context: pagina, builder: (c) {
      finestra = c;
      return const AlertDialog(title: Text('Finestra'));
    });
    await tester.pumpAndSettle();
    mostraErrore(finestra, 'manca il titolo');
    await tester.pump();
    expect(find.widgetWithText(SnackBar, 'manca il titolo'), findsNothing);
    expect(find.text('manca il titolo').hitTestable(), findsOneWidget); // niente sopra
    mostraErrore(finestra, 'secondo errore'); // uno alla volta
    await tester.pump();
    expect(find.text('manca il titolo'), findsNothing);
    await tester.pump(const Duration(seconds: 9));
    expect(find.text('secondo errore'), findsNothing);
    mostraMessaggio(finestra, 'fatto'); // la finestra si chiude: il messaggio resta leggibile e poi va via
    Navigator.of(finestra).pop();
    await tester.pumpAndSettle();
    expect(find.text('fatto'), findsOneWidget);
    await tester.pump(const Duration(seconds: 5));
    expect(find.text('fatto'), findsNothing);
  });
}
