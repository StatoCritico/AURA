import 'dart:async';

import 'package:atti_pa/ui/comune/excel.dart';
import 'package:atti_pa/ui/comune/filtro_excel.dart';
import 'package:atti_pa/ui/comune/tabella_lettura.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

/// Le parti comuni dei comandi delle tabelle (28/12/2026): appunti, trascinamento, filtro, tabelle di sola lettura.
void main() {
  test('appunti: celle con a capo, tabulazioni e virgolette, avanti e indietro come Excel', () {
    final celle = [['a', 'due\nrighe', 'x\ty'], ['"citato" e poi', '', 'fine']];
    expect(celleDaTesto(testoDaCelle(celle)), celle);
    expect(celleDaTesto('1\t2\r\n3\t4\r\n'), [['1', '2'], ['3', '4']]); // Excel chiude con un a capo
    expect(celleDaTesto('"a ""b"""\tc'), [['a "b"', 'c']]);
    expect(celleDaTesto('"Bufalini" ospedale'), [['"Bufalini" ospedale']]); // scritto a mano
    expect(celleDaTesto('uno'), [['uno']]);
  });

  test('trascinando: serie di numeri e date, il resto si ripete', () {
    expect(continua(['1', '2'], 3), ['3', '4', '5']);
    expect(continua(['0,5', '1'], 2), ['1,5', '2,0']);
    expect(continua(['10', '8'], 2, indietro: true), ['12', '14']);
    expect(continua(['7'], 2), ['7', '7']); // uno solo si copia
    expect(continua(['01/01/2026', '01/02/2026'], 2), ['01/03/2026', '01/04/2026']);
    expect(continua(['2026-12-30', '2026-12-31'], 2), ['2027-01-01', '2027-01-02']);
    expect(continua(['31/12/2026'], 1), ['31/12/2026']);
    expect(continua(['001', '002'], 2), ['001', '002']); // codici, non numeri
    expect(continua(['sì', 'no'], 3), ['sì', 'no', 'sì']);
    expect(zonaTrascinata(Zona((2, 2), (3, 2)), (6, 3)), Zona((2, 2), (6, 2))); // un verso solo
  });

  test('ordine e condizioni: numeri e date per valore, vuote in fondo', () {
    int n(String a, String b) => confrontaCelle(TipoFiltro.numero, a, b).sign;
    expect([n('9', '10'), n('1.234,50 €', '900'), n('', '1'), n('1', '')], [-1, 1, 1, -1]);
    expect(confrontaCelle(TipoFiltro.data, '31/12/2025', '01/01/2026').sign, -1);
    expect(confrontaCelle(TipoFiltro.testo, 'Àncora', 'barca').sign, -1);
    const tra = Condizione(Confronto.tra, '10', '20');
    expect([for (final v in ['9', '10', '20,00', '21', '']) tra.vale(TipoFiltro.numero, v)], [false, true, true, false, false]);
    expect(const Condizione(Confronto.contiene, 'citta').vale(TipoFiltro.testo, 'Città di Castello'), isTrue);
    expect(const Condizione(Confronto.maggiore, '01/06/2026').vale(TipoFiltro.data, '2026-12-28'), isTrue);
  });

  test('il menu del browser resta fermo finché quello di AURA è aperto (su Windows si aprirebbe al rilascio del tasto)', () async {
    final menu = Completer<String?>();
    final scelta = SenzaMenuBrowser.durante(() => menu.future);
    expect(SenzaMenuBrowser.fermo, isTrue);
    menu.complete('copia');
    expect(await scelta, 'copia');
    expect(SenzaMenuBrowser.fermo, isFalse);
  });

  testWidgets('tabella di lettura: ordina, filtra, trascina e copia; il totale resta in fondo', (tester) async {
    tester.view.physicalSize = const Size(1200, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    String? appunti;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (c) async {
      if (c.method == 'Clipboard.setData') appunti = (c.arguments as Map)['text'] as String;
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
    final aperte = <String>[];
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: TabellaLettura(DataTable(
          showCheckboxColumn: false,
          columns: const [DataColumn(label: Text('Sede')), DataColumn(label: Text('kWh'), numeric: true)],
          rows: [
            for (final (s, k) in const [('Uno', '900'), ('Due', '1.200'), ('Tre', '80'), ('Totale', '2.180')])
              DataRow(onSelectChanged: s == 'Totale' ? null : (_) => aperte.add(s), cells: [DataCell(Text(s)), DataCell(Text(k))]),
          ],
        )),
      ),
    ));
    List<String> sedi() {
      final y = {for (final s in ['Uno', 'Due', 'Tre', 'Totale']) if (find.text(s).evaluate().isNotEmpty) s: tester.getCenter(find.text(s)).dy};
      return y.keys.toList()..sort((a, b) => y[a]!.compareTo(y[b]!));
    }

    await tester.tap(find.text('kWh'));
    await tester.pumpAndSettle();
    expect(sedi(), ['Tre', 'Uno', 'Due', 'Totale']);
    final g = await tester.startGesture(tester.getCenter(find.text('Tre')), kind: PointerDeviceKind.mouse);
    await g.moveTo(tester.getCenter(find.text('900')));
    await tester.pump();
    await g.up();
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyC);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle();
    expect(appunti, 'Tre\t80\nUno\t900');
    await tester.tapAt(tester.getCenter(find.text('Due')), kind: PointerDeviceKind.mouse, buttons: kSecondaryButton);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('menu-scheda')));
    await tester.pumpAndSettle();
    expect(aperte, contains('Due'));
    await tester.tap(find.byKey(const ValueKey('filtro-kWh')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('filtro-condizione')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Maggiore di').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('filtro-valore')), '100');
    await tester.tap(find.byKey(const ValueKey('filtro-ok')));
    await tester.pumpAndSettle();
    expect(sedi(), ['Uno', 'Due', 'Totale']);
  });
}
