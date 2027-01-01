import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/finestra_calendario.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:provider/provider.dart';

/// Apre [widget]; restituisce le richieste fatte («GET indirizzo»).
Future<List<String>> apri(WidgetTester tester, Widget Function(ApiClient) widget, Object? Function(http.Request) risposta, {Size misura = const Size(1300, 1400)}) async {
  await initializeDateFormatting('it');
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <String>[];
  final api = ApiClient('http://prova', client: MockClient((r) async {
    richieste.add('${r.method} ${r.url}');
    final corpo = risposta(r);
    return http.Response(jsonEncode(corpo ?? {'detail': 'Errore di prova'}), corpo == null ? 422 : 200, headers: {'content-type': 'application/json; charset=utf-8'});
  }));
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: api,
    child: MaterialApp(
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      supportedLocales: const [Locale('it')],
      home: Scaffold(body: widget(api)),
    ),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

void main() {
  Object? categorie(http.Request r) => {
        'categorie': [
          {'codice': 'contratti', 'nome': 'Contratti', 'descrizione': 'Fine', 'scaricabile': true, 'eventi': 4, 'errore': null},
          {'codice': 'affitti', 'nome': 'Affitti', 'descrizione': 'Rate', 'scaricabile': true, 'eventi': 0, 'errore': null},
          {'codice': 'fatture', 'nome': 'Fatture da pagare', 'descrizione': 'x', 'scaricabile': false, 'eventi': null, 'errore': null},
        ],
        'promemoria': [0, 1, 7],
      };

  for (final misura in const [Size(1300, 1000), Size(360, 740)]) {
    testWidgets('categorie con i conti e il permesso, a ${misura.width.toInt()} px', (tester) async {
      final r = await apri(tester, (_) => const FinestraCalendario(), categorie, misura: misura);
      expect(find.text('Scarica 4 scadenze'), findsOneWidget);
      expect(find.textContaining('serve il permesso «Usa»'), findsOneWidget);
      expect(tester.widget<CheckboxListTile>(find.byKey(const Key('categoria-affitti'))).onChanged, isNull);
      await tester.ensureVisible(find.byKey(const Key('categoria-contratti')));
      await tester.tap(find.byKey(const Key('categoria-contratti')));
      await tester.pumpAndSettle();
      expect(tester.widget<FilledButton>(find.ancestor(of: find.text('Scarica'), matching: find.byWidgetPredicate((w) => w is FilledButton))).onPressed, isNull);
      await tester.ensureVisible(find.textContaining('solo quelli di cui sono RUP'));
      await tester.tap(find.textContaining('solo quelli di cui sono RUP'));
      await tester.pumpAndSettle();
      expect(r.length, 2);
      expect(r.last, contains('miei=1'));
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('nessuna pagina con scadenze, o errore da riprovare', (tester) async {
    var rotto = true;
    await apri(tester, (_) => const FinestraCalendario(), (r) => rotto ? null : {'categorie': <dynamic>[], 'promemoria': [7]});
    expect(find.textContaining('Errore di prova'), findsOneWidget);
    rotto = false;
    await tester.tap(find.text('Riprova'));
    await tester.pumpAndSettle();
    expect(find.textContaining('non vede nessuna pagina con scadenze'), findsOneWidget);
  });
}
