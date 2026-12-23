import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/configurazione_voci.dart';
import 'package:atti_pa/ui/admin/destinatari_email.dart';
import 'package:atti_pa/ui/colori_voci.dart';
import 'package:atti_pa/ui/contratti/rup.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/admin/admin_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Amministrazione: Organizzazione e Configurazione raccolgono le schede, ognuna con il suo permesso e il suo colore.
http.Response _json(Object? o) => http.Response.bytes(utf8.encode(jsonEncode(o)), 200, headers: {'content-type': 'application/json'});

class _Stato extends ChangeNotifier implements AuthState {
  _Stato(this.utente);

  @override
  final Utente? utente;

  @override
  dynamic noSuchMethod(Invocation i) => super.noSuchMethod(i);
}

Utente _utente({List<String> ruoli = const ['ADMIN'], Map<String, String> voci = const {}, List<String> moduli = const ['redazione']}) =>
    Utente.daJson({
      'id': 'u', 'username': 'u', 'ruoli': ruoli, 'origine': 'LOCALE', 'voci': voci,
      'ente': {'codice': 'e', 'nome': 'Ente', 'moduli': moduli},
    }); // fmt: skip

Future<void> _apri(WidgetTester tester, Utente utente, {Map<String, dynamic> configurazione = const {}}) async {
  tester.view.physicalSize = const Size(2600, 1000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final api = ApiClient('', client: MockClient((r) async => switch (r.url.path) {
        '/api/v1/configurazione/voci' => _json({'voci': configurazione}),
        '/api/v1/amministrazione/email-destinatari' => _json({'tipi': [
          for (final (c, n) in [('attivatori', 'Attivatori'), ('scadenze', 'Scadenze')])
            {'codice': c, 'nome': n, 'descrizione': 'Descrizione di $n', 'utenti': <String>[], 'effettivi': <Object>[]},
        ], 'sigle': {'u1': 'MR'}}),
        '/api/v1/amministrazione/utenti' => _json([{'id': 'u1', 'nome_completo': 'Mario Rossi', 'attivo': true}]),
        '/api/v1/ente/profilo' => _json({'nome': 'Ente'}),
        _ => _json(<String, Object>{}),
      })); // fmt: skip
  await ConfigurazioneVoci.istanza.carica(api, aggiorna: true);
  await tester.pumpWidget(MultiProvider(
    providers: [Provider<ApiClient>.value(value: api), ChangeNotifierProvider<AuthState>.value(value: _Stato(utente))],
    child: const MaterialApp(home: Scaffold(body: VoceAttiva(chiave: 'amministrazione', child: AdminPage()))),
  ));
  await tester.pump(const Duration(milliseconds: 300));
}

void main() {
  testWidgets('ordine delle schede, sottovoci, destinatari con una scheda per tipo, arancio', (tester) async {
    await _apri(tester, _utente(), configurazione: {
      'amministrazione.dati_atti': {'configurata': false},
    });
    double x(String t) => tester.getTopLeft(find.text(t).first).dx;
    expect([x('Accesso'), x('Organizzazione'), x('Configurazione'), x('Riservatezza'), x('Pacchetti')],
        [x('Accesso'), x('Organizzazione'), x('Configurazione'), x('Riservatezza'), x('Pacchetti')]..sort());
    expect(find.text('Percorsi'), findsNothing);
    final puntini = tester.widgetList<Badge>(find.byType(Badge)).map((b) => b.isLabelVisible).toList();
    expect(puntini, [true, false]);
    await tester.tap(find.text('Organizzazione'));
    await tester.pump(const Duration(seconds: 1));
    await tester.pump(const Duration(seconds: 1));
    final nomi = ['Profilo dell\'ente', 'Strutture organizzative', 'Dati strutture', 'Gruppi', 'Utenti', 'RUP', 'Destinatari delle e-mail', 'Dati per gli atti'];
    expect([for (final n in nomi) x(n)], [for (final n in nomi) x(n)]..sort());
    expect(tester.widget<Text>(find.text('Dati per gli atti')).style?.color, ColoriVoci.nonConfigurata);
    await tester.tap(find.text('Destinatari delle e-mail'));
    await tester.pumpAndSettle();
    expect(find.byType(DestinatariEmailPage), findsOneWidget);
    expect(find.text('Sigla: MR'), findsOneWidget);
    await tester.tap(find.byKey(const Key('tipo-email-scadenze')));
    await tester.pumpAndSettle();
    expect(find.text('Descrizione di Scadenze'), findsOneWidget);
  });

  testWidgets('chi non è amministratore trova solo RUP, se il suo gruppo la usa', (tester) async {
    await _apri(tester, _utente(ruoli: const [], voci: {
      for (final v in ['accesso', 'profilo', 'strutture', 'gruppi', 'percorsi', 'rag', 'posta', 'stato_servizi', 'pacchetti', 'registro_ia'])
        'amministrazione.$v': 'inattivo',
      'amministrazione.utenti': 'mostra', 'amministrazione.dati_atti': 'usa', 'amministrazione.riservatezza': 'usa', 'amministrazione.rup': 'usa',
    })); // fmt: skip
    expect(find.text('Organizzazione'), findsOneWidget);
    expect(find.text('RUP'), findsOneWidget);
    expect(find.byType(RupPage), findsOneWidget);
    for (final t in ['Configurazione', 'Utenti', 'Destinatari delle e-mail', 'Dati per gli atti', 'Riservatezza', 'Accesso']) {
      expect(find.text(t), findsNothing);
    }
  });

  testWidgets('senza redazione niente dati per gli atti; RUP fra Utenti e Destinatari', (tester) async {
    await _apri(tester, _utente(moduli: const []));
    await tester.tap(find.text('Organizzazione'));
    await tester.pump(const Duration(seconds: 1));
    await tester.pump(const Duration(seconds: 1));
    double x(String t) => tester.getTopLeft(find.text(t).first).dx;
    expect(x('Utenti') < x('RUP') && x('RUP') < x('Destinatari delle e-mail'), isTrue);
    expect(find.text('Dati per gli atti'), findsNothing);
  });
}
