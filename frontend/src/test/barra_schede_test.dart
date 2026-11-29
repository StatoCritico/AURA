import 'dart:io';

import 'package:atti_pa/ui/comuni.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

/// Barra delle schede: tutte visibili (con il nome o con le sole icone) o il selettore con
/// l'elenco di tutte; mai una barra che ne nasconde alcune oltre il bordo.
void main() {
  // le schede di Amministrazione, le più numerose
  const nomi = [
    'Profilo dell\'ente', 'Accesso', 'Strutture organizzative', 'Utenti', 'Collegamento al RAG',
    'Posta in uscita', 'Dati per gli atti', 'Pacchetti', 'Aggiornamenti Normattiva',
  ];

  Future<void> apri(WidgetTester tester, double larghezza) async {
    // il font vero dell'app: le misure dei nomi decidono il modo
    await tester.runAsync(() async {
      final roboto = FontLoader('Roboto');
      for (final f in ['Regular', 'Medium', 'Bold']) {
        roboto.addFont(File('assets/fonts/Roboto-$f.ttf').readAsBytes().then(ByteData.sublistView));
      }
      await roboto.load();
    });
    tester.view.physicalSize = Size(larghezza, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(MaterialApp(
      theme: ThemeData(fontFamily: 'Roboto'),
      home: Scaffold(
        body: DefaultTabController(
          length: nomi.length,
          child: Column(children: [
            BarraSchede(schede: [for (final n in nomi) Scheda(const Icon(Icons.circle_outlined), n)]),
            Expanded(child: TabBarView(children: [for (final n in nomi) Center(child: Text('Contenuto di $n'))])),
          ]),
        ),
      ),
    ));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
  }

  test('il modo segue lo spazio', () {
    final testi = [80.0, 60.0, 100.0];
    // con il nome: (80+32) + (60+32) + (100+32) = 336
    expect(BarraSchede.modo(336, testi, conIcone: true, scorrevole: true), ModoSchede.intera);
    expect(BarraSchede.modo(335, testi, conIcone: true, scorrevole: true), ModoSchede.icone);
    // sole icone: 3 x 56 = 168
    expect(BarraSchede.modo(167, testi, conIcone: true, scorrevole: true), ModoSchede.selettore);
    // larghezze uguali: la più larga (132) per tre
    expect(BarraSchede.modo(395, testi, conIcone: true, scorrevole: false), ModoSchede.icone);
    // senza icone non c'è il modo con le sole icone
    expect(BarraSchede.modo(335, testi, conIcone: false, scorrevole: true), ModoSchede.selettore);
  });

  testWidgets('desktop: tutte le schede con il nome', (tester) async {
    await apri(tester, 1600);
    expect(find.byTooltip('Scegli la scheda'), findsNothing);
    for (final n in nomi) {
      expect(find.widgetWithText(Tab, n), findsOneWidget, reason: n);
    }
    // l'ultima è dentro lo schermo: la barra non scorre oltre il bordo
    expect(tester.getRect(find.widgetWithText(Tab, nomi.last)).right, lessThanOrEqualTo(1600));
  });

  testWidgets('tablet: tutte le schede con le sole icone, il nome al passaggio del mouse', (tester) async {
    await apri(tester, 800);
    expect(find.byTooltip('Scegli la scheda'), findsNothing);
    expect(find.byType(Tab), findsNWidgets(nomi.length));
    // con le sole icone il suggerimento comincia con il nome della scheda e compare dopo 0,2 s
    for (final n in nomi) {
      final t = find.byWidgetPredicate((w) => w is Tooltip && (w.message ?? '').startsWith('$n: '));
      expect(t, findsOneWidget, reason: n);
      expect(tester.widget<Tooltip>(t).waitDuration, const Duration(milliseconds: 200));
    }
    // il pulsante «?» apre la guida della sezione, che si chiude
    await tester.tap(find.byTooltip('Guida di questa sezione'));
    await tester.pumpAndSettle();
    expect(find.byTooltip('Chiudi la guida'), findsOneWidget);
    await tester.tap(find.byTooltip('Chiudi la guida'));
    await tester.pumpAndSettle();
    expect(find.byTooltip('Chiudi la guida'), findsNothing);
    expect(tester.getRect(find.byType(Tab).last).right, lessThanOrEqualTo(800));
  });

  testWidgets('telefono: il selettore con la scheda aperta e l\'elenco di tutte', (tester) async {
    await apri(tester, 390);
    expect(find.byType(Tab), findsNothing);
    final selettore = find.byTooltip('Scegli la scheda');
    expect(find.descendant(of: selettore, matching: find.text('Profilo dell\'ente')), findsOneWidget);

    await tester.tap(selettore);
    await tester.pumpAndSettle();
    for (final n in nomi) {
      expect(find.descendant(of: find.byType(PopupMenuItem<int>), matching: find.text(n)), findsOneWidget, reason: n);
    }
    await tester.tap(find.descendant(of: find.byType(PopupMenuItem<int>), matching: find.text('Posta in uscita')));
    await tester.pumpAndSettle();
    expect(find.text('Contenuto di Posta in uscita'), findsOneWidget);
    expect(find.descendant(of: selettore, matching: find.text('Posta in uscita')), findsOneWidget);
  });
}
