import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/energia_impianti/cabine_depositi_page.dart';
import 'package:atti_pa/ui/manutenzione/criter_page.dart';
import 'package:atti_pa/ui/patrimonio/navigazione.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

const _tabelle = [
  'mt_criter_impianti', 'mt_criter_generatori', 'mt_criter_controlli', 'mt_fgas_apparecchiature', //
  'mt_cabine', 'mt_depositi', 'mt_depositi_serbatoi',
];

Map<String, dynamic> _colonna(String campo, String etichetta, {bool fissa = false}) => {
      'campo': campo, 'etichetta': etichetta, 'tipo': 'testo', 'sola_lettura': fissa, 'obbligatoria': false, 'sistema': false, //
    };

Future<Set<String>> _apri(WidgetTester tester, Widget pagina, Size misura) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final lette = <String>{};
  final server = MockClient((r) async {
    final pezzi = r.url.pathSegments;
    Object corpo = const <String, dynamic>{};
    if (pezzi.last == 'tabelle') {
      corpo = {
        for (final t in _tabelle)
          t: {
            'nocobase': true,
            'sola_lettura': false,
            'colonne': [_colonna('id', 'ID', fissa: true), _colonna('descrizione', 'Descrizione'), _colonna('da_fare', 'Da sistemare', fissa: true)],
          },
      };
    } else if (pezzi.last == 'voci') {
      corpo = {'voci': []};
    } else {
      lette.add(pezzi.last);
      corpo = {
        'righe': [{'id': 1, 'descrizione': 'Riga di ${pezzi.last}', 'da_fare': 'manca la targa'}],
        'totale': 1, 'etichette': <String, dynamic>{}, //
      };
    }
    return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json'});
  });
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: ApiClient('http://prova', client: server)),
      ChangeNotifierProvider(create: (_) => NavigatorePatrimonio()),
    ],
    child: MaterialApp(home: Scaffold(body: pagina)),
  ));
  await tester.pumpAndSettle();
  return lette;
}

void main() {
  const casi = <(String, Widget, List<(String, String)>)>[
    ('CRITER', CriterPage(), [('Impianti', 'mt_criter_impianti'), ('Generatori', 'mt_criter_generatori'), ('Controlli', 'mt_criter_controlli')]),
    ('Cabine e depositi', CabineDepositiPage(), [
      ('Cabine MT', 'mt_cabine'), //
      ('Depositi', 'mt_depositi'), ('Serbatoi', 'mt_depositi_serbatoi'),
    ]),
  ];
  for (final (nome, pagina, schede) in casi) {
    for (final misura in const [Size(1400, 900), Size(400, 800)]) {
      testWidgets('$nome: ogni sotto-scheda apre la sua tabella (${misura.width.toInt()} px)', (tester) async {
        final lette = await _apri(tester, pagina, misura);
        for (final (scheda, tabella) in schede) {
          if (scheda != schede.first.$1) {
            // sul telefono le voci stanno nel selettore a discesa
            final selettore = find.byTooltip('Scegli la scheda');
            if (selettore.evaluate().isNotEmpty) {
              await tester.tap(selettore.first);
              await tester.pumpAndSettle();
            } else {
              expect(misura.width, 1400);
            }
            await tester.tap(find.text(scheda).last);
            await tester.pumpAndSettle();
          }
          expect(lette, contains(tabella));
          expect(find.textContaining('Riga di $tabella'), findsWidgets);
        }
        expect(tester.takeException(), isNull);
      });
    }
  }
}
