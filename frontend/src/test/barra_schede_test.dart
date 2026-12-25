import 'dart:io';

import 'package:atti_pa/ui/comune/tabella_scheda.dart';
import 'package:atti_pa/ui/comuni.dart';
import 'package:atti_pa/ui/guida.dart' show chiudiGuida;
import 'package:flutter/gestures.dart';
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
    // il pulsante «Guida» avvia la modalità guida: il clic su una voce apre la sua guida, che si chiude
    await tester.tap(find.byTooltip(PulsanteGuida.suggerimento));
    await tester.pumpAndSettle();
    expect(ModalitaGuida.attiva.value, isTrue);
    await tester.tap(find.byType(Tab).at(1), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(ModalitaGuida.attiva.value, isFalse);
    expect(find.byTooltip('Chiudi la guida'), findsOneWidget);
    expect(find.text('${suggerimentoDi('Accesso')}.'), findsOneWidget);
    await tester.tap(find.byTooltip('Chiudi la guida'));
    await tester.pumpAndSettle();
    expect(find.byTooltip('Chiudi la guida'), findsNothing);
    // la voce non è cambiata: il clic era per la guida
    expect(find.text('Contenuto di Profilo dell\'ente'), findsOneWidget);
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

  testWidgets('sottomenu: su due righe se non sta in una, mai la casella a discesa; sul telefono l\'elenco', (tester) async {
    Future<void> annidata(double larghezza) async {
      tester.view.physicalSize = Size(larghezza, 800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(MaterialApp(
        theme: ThemeData(fontFamily: 'Roboto'),
        home: Scaffold(
          body: DefaultTabController(
            length: nomi.length,
            child: Column(children: [
              BarraSchede(aiuto: false, schede: [for (final n in nomi) Scheda(const Icon(Icons.circle_outlined), n)]),
              Expanded(child: TabBarView(children: [for (final n in nomi) Center(child: Text('Contenuto di $n'))])),
            ]),
          ),
        ),
      ));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    }

    await apri(tester, 1600); // carica il carattere vero
    await annidata(1000);
    expect(find.byTooltip('Scegli la scheda'), findsNothing);
    final altezze = {for (final n in nomi) tester.getTopLeft(find.text(n)).dy};
    expect(altezze.length, 2);
    await tester.tap(find.text('Posta in uscita'));
    await tester.pumpAndSettle();
    expect(find.text('Contenuto di Posta in uscita'), findsOneWidget);
    await annidata(390);
    expect(find.byTooltip('Scegli la scheda'), findsOneWidget);
  });

  /// Una pagina con la barra di primo livello, una barra annidata e una tabella con la riga unica.
  Future<void> pagina(WidgetTester tester, {int righe = 60}) async {
    tester.view.physicalSize = const Size(1600, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    addTearDown(ModalitaGuida.annulla);
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: DefaultTabController(
          length: 2,
          child: Column(children: [
            const BarraSchede(schede: [Scheda(Icon(Icons.map_outlined), 'Mappa'), Scheda(Icon(Icons.hub_outlined), 'Ambiti')]),
            Expanded(
              child: TabBarView(children: [
                DefaultTabController(
                  length: 2,
                  child: TabellaScheda(
                    schede: const [Scheda(Icon(Icons.apartment_outlined), 'Immobili'), Scheda(Icon(Icons.grass_outlined), 'Terreni')],
                    filtri: [
                      TestoGuida(
                        titolo: 'Anno',
                        testo: 'Filtro per anno di prova',
                        child: OutlinedButton(onPressed: () {}, child: const Text('Anno')),
                      ),
                    ],
                    colonne: [for (var c = 0; c < 12; c++) ColonnaTabella('c$c', 'Colonna $c', larghezza: 200)],
                    righe: [
                      for (var r = 0; r < righe; r++) {'id': r, for (var c = 0; c < 12; c++) 'c$c': 'r$r c$c'},
                    ],
                  ),
                ),
                const Center(child: Text('Ambiti')),
              ]),
            ),
          ]),
        ),
      ),
    ));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
  }

  testWidgets('un solo pulsante «Guida» per pagina, subito dopo l\'ultima voce del primo livello', (tester) async {
    await pagina(tester);
    expect(find.byTooltip(PulsanteGuida.suggerimento), findsOneWidget);
    final guida = tester.getRect(find.byType(PulsanteGuida));
    final ultima = tester.getRect(find.widgetWithText(Tab, 'Ambiti'));
    // tra le due scritte solo i margini delle voci (16 + 16) come tra due voci qualsiasi
    expect(guida.left - ultima.right, inInclusiveRange(0, 20), reason: 'subito a destra di «Ambiti»');
    // stessa altezza delle voci (icona sopra, scritta sotto)
    expect(guida.height, ultima.height);
    expect(find.descendant(of: find.byType(PulsanteGuida), matching: find.text('Guida')), findsOneWidget);
    // la barra annidata (riga unica) ha le sue voci ma non il pulsante
    expect(find.byType(BarraSecondaria), findsOneWidget);
    expect(find.widgetWithText(Tab, 'Immobili'), findsOneWidget);
  });

  testWidgets('modalità guida: puntatore con il punto interrogativo, controllo, sezione, Esc', (tester) async {
    await pagina(tester);
    await tester.tap(find.byType(PulsanteGuida));
    await tester.pump();
    expect(ModalitaGuida.attiva.value, isTrue);
    expect(
        find.byWidgetPredicate((w) => w is MouseRegion && w.cursor == SystemMouseCursors.help && w.child is Listener),
        findsOneWidget);
    // controllo con il suo testo
    await tester.tap(find.widgetWithText(OutlinedButton, 'Anno'), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(find.text('Filtro per anno di prova'), findsOneWidget);
    chiudiGuida();
    await tester.pumpAndSettle();

    // un punto della tabella senza testo proprio: la guida della sezione (la barra sopra)
    await tester.tap(find.byType(PulsanteGuida));
    await tester.pump();
    await tester.tapAt(tester.getCenter(find.text('r3 c1')), kind: PointerDeviceKind.mouse);
    await tester.pumpAndSettle();
    expect(find.byTooltip('Chiudi la guida'), findsOneWidget);
    expect(find.text('Sedi'), findsOneWidget); // guida di «Immobili…»
    chiudiGuida();
    await tester.pumpAndSettle();

    // voce del menu annidato
    await tester.tap(find.byType(PulsanteGuida));
    await tester.pump();
    await tester.tap(find.widgetWithText(Tab, 'Terreni'), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(find.text('${suggerimentoDi('Terreni')}.'), findsOneWidget);
    chiudiGuida();
    await tester.pumpAndSettle();

    // Esc annulla
    await tester.tap(find.byType(PulsanteGuida));
    await tester.pump();
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pump();
    expect(ModalitaGuida.attiva.value, isFalse);
    expect(find.byTooltip('Chiudi la guida'), findsNothing);
    // e il clic sulla voce torna a cambiare la scheda
    await tester.tap(find.widgetWithText(Tab, 'Ambiti'));
    await tester.pumpAndSettle();
    expect(find.text('Ambiti'), findsNWidgets(2));
  });

  testWidgets('tabella: barre di scorrimento sempre visibili e riga unica con Elenco / Scheda singola', (tester) async {
    await pagina(tester);
    final barre = tester.widgetList<Scrollbar>(find.byType(Scrollbar)).toList();
    expect(barre.length, 2);
    for (final b in barre) {
      expect(b.thumbVisibility, isTrue);
      expect(b.trackVisibility, isTrue);
    }
    // la verticale sta sul bordo destro dello spazio visibile, non in fondo alle colonne
    expect(tester.getRect(find.byType(Scrollbar).first).right, 1600);
    // la tabella arriva fino in fondo alla finestra
    expect(tester.getRect(find.byType(ListView)).bottom, 900);
    // Scheda singola si attiva con una riga selezionata
    await tester.tap(find.text('Scheda singola'));
    await tester.pumpAndSettle();
    expect(find.byTooltip('Torna all\'elenco'), findsNothing);
    await tester.tap(find.text('r2 c0'));
    await tester.pump(const Duration(milliseconds: 400)); // il clic singolo attende il doppio clic
    await tester.tap(find.text('Scheda singola'));
    await tester.pumpAndSettle();
    expect(find.byTooltip('Torna all\'elenco'), findsOneWidget);
  });
}

void chiudiGuidaPerTest() => chiudiGuida();
