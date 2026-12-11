import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/secondo_fattore.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

const _json = {'content-type': 'application/json'};

Map<String, dynamic> _utente() => {
      'id': 'u1',
      'username': 'admin',
      'nome_completo': 'Amministratore',
      'ruoli': ['ADMIN'],
      'origine': 'LOCALE',
      'ente': {'codice': 'ausl', 'nome': 'AUSL della Romagna', 'moduli': <String>[]},
    };

// QR finto: PNG 1x1 valido
const _png =
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';

/// AURA S1: un amministratore dopo la password attiva il secondo fattore (QR, chiave, primo
/// codice, codici di recupero da salvare) o inserisce il codice; un codice sbagliato si
/// reinserisce, l'accesso scaduto riporta alla pagina di accesso.
void main() {
  Future<(AuthState, List<http.Request>)> prepara(
      WidgetTester tester, bool attivazione, Future<http.Response> Function(http.Request r) risposte) async {
    final richieste = <http.Request>[];
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      richieste.add(r);
      if (r.url.path == '/api/v1/auth/login') {
        return http.Response(
            jsonEncode({
              'secondo_fattore': {'richiesto': true, 'attivazione': attivazione, 'username': 'admin'}
            }),
            200,
            headers: _json);
      }
      return risposte(r);
    }));
    final auth = AuthState(api);
    await auth.login('admin', 'Password-admin-lunga-1');
    expect(auth.stato, StatoAuth.secondoFattore);
    expect(auth.utente, isNull);
    await tester.pumpWidget(ChangeNotifierProvider<AuthState>.value(
      value: auth,
      child: const MaterialApp(home: SecondoFattorePage()),
    ));
    await tester.pumpAndSettle();
    return (auth, richieste);
  }

  testWidgets('verifica: codice sbagliato, poi giusto (incollato con lo spazio)', (tester) async {
    var tentativi = 0;
    final (auth, richieste) = await prepara(tester, false, (r) async {
      if (r.url.path == '/api/v1/auth/secondo-fattore/verifica') {
        tentativi++;
        if (tentativi == 1) {
          return http.Response(jsonEncode({'detail': 'Codice non valido'}), 422, headers: _json);
        }
        return http.Response(jsonEncode({'token': 't', 'utente': _utente()}), 200, headers: _json);
      }
      return http.Response('{}', 404, headers: _json);
    });
    expect(find.text('Secondo fattore'), findsOneWidget);
    await tester.enterText(find.byType(TextField), '111111'); // alla sesta cifra si invia
    await tester.pumpAndSettle();
    expect(find.text('Codice non valido'), findsOneWidget);
    expect(auth.stato, StatoAuth.secondoFattore);
    await tester.enterText(find.byType(TextField), '123 45'); // solo cifre: non ancora 6
    await tester.pump();
    expect(tentativi, 1);
    await tester.enterText(find.byType(TextField), '123 456');
    await tester.pumpAndSettle();
    expect(jsonDecode(richieste.last.body), {'codice': '123456'});
    expect(auth.stato, StatoAuth.autenticato);
    expect(auth.utente!.username, 'admin');
  });

  testWidgets('codice di recupero e accesso scaduto', (tester) async {
    final (auth, richieste) = await prepara(tester, false, (r) async {
      if (r.url.path == '/api/v1/auth/secondo-fattore/annulla') return http.Response('', 204);
      return http.Response(
          jsonEncode({'detail': 'Accesso scaduto: inserisci di nuovo nome utente e password'}), 401,
          headers: _json);
    });
    await tester.tap(find.text('Usa un codice di recupero'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'abcd-efgh-jkmn-pqrs');
    await tester.tap(find.text('Verifica'));
    await tester.pumpAndSettle();
    expect(jsonDecode(richieste.last.body), {'codice': 'abcd-efgh-jkmn-pqrs'});
    expect(find.textContaining('Accesso scaduto'), findsOneWidget);
    await tester.tap(find.text('Torna all\'accesso'));
    await tester.pumpAndSettle();
    expect(auth.stato, StatoAuth.anonimo);
    expect(richieste.last.url.path, '/api/v1/auth/secondo-fattore/annulla');
  });

  testWidgets('attivazione obbligatoria con i codici di recupero', (tester) async {
    tester.view.physicalSize = const Size(1200, 1600);
    addTearDown(tester.view.resetPhysicalSize);
    final codici = [for (var i = 0; i < 10; i++) 'AAAA-BBBB-CCCC-DD${i}D'];
    final (auth, _) = await prepara(tester, true, (r) async {
      if (r.url.path == '/api/v1/auth/secondo-fattore/attivazione') {
        return http.Response(
            jsonEncode({
              'emittente': 'AURA – AUSL della Romagna',
              'account': 'admin',
              'segreto': 'ABCD EFGH IJKL MNOP',
              'uri': 'otpauth://totp/x',
              'qr_png': _png,
            }),
            200,
            headers: _json);
      }
      if (r.url.path == '/api/v1/auth/secondo-fattore/attivazione/conferma') {
        return http.Response(
            jsonEncode({'token': 't', 'utente': _utente(), 'codici_recupero': codici, 'testo_codici': codici.join('\n')}),
            200,
            headers: _json);
      }
      return http.Response('{}', 404, headers: _json);
    });
    expect(find.text('Attiva il secondo fattore'), findsOneWidget);
    expect(find.text('ABCD EFGH IJKL MNOP'), findsOneWidget);
    expect(find.byType(Image), findsOneWidget);
    await tester.enterText(find.byType(TextField), '654321');
    // la rotellina del pulsante gira finché la finestra è aperta: niente pumpAndSettle
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    // i codici di recupero: si entra solo dopo aver confermato di averli salvati
    expect(find.text('Codici di recupero'), findsOneWidget);
    expect(find.text(codici[9]), findsOneWidget);
    expect(find.text('Scarica .txt'), findsOneWidget);
    expect(auth.stato, StatoAuth.secondoFattore);
    final entra = find.widgetWithText(FilledButton, 'Entra in AURA');
    expect(tester.widget<FilledButton>(entra).onPressed, isNull);
    await tester.ensureVisible(find.byType(Checkbox));
    await tester.tap(find.byType(Checkbox));
    await tester.pump();
    expect(tester.widget<FilledButton>(entra).onPressed, isNotNull);
    await tester.tap(entra);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    expect(auth.stato, StatoAuth.autenticato);
  });

  test('all\'avvio (ritorno da Keycloak) l\'accesso a metà si riprende', () async {
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      if (r.url.path == '/api/v1/auth/me') return http.Response('{"detail": "no"}', 401, headers: _json);
      return http.Response(jsonEncode({'richiesto': true, 'attivazione': true, 'username': 'lbianchi'}), 200,
          headers: _json);
    }));
    final auth = AuthState(api);
    await auth.avvia();
    expect(auth.stato, StatoAuth.secondoFattore);
    expect(auth.secondoFattore!['username'], 'lbianchi');
  });
}
