import 'dart:convert';

import 'package:atti_pa/ui/scarica_tabella.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/bim/acdat.dart';
import 'package:atti_pa/ui/comuni.dart';
import 'package:atti_pa/ui/permessi.dart';

/// BIM → ACDat: collegamenti e matrice delle capacità, progetti, documenti, conflitti, anteprima e conferma, registro; computer
/// e telefono (360 px).
const _computer = Size(1400, 900);
const _telefono = Size(360, 760);

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json; charset=utf-8'});

class _Server {
  final richieste = <String>[];
  final corpi = <String, Object?>{};
  bool admin = true, vuoto = false;
  String controllo = 'consenti', operazione = 'pronta';
  int statoConferma = 200;
  bool puoInviare = false;

  Riga get collegamento => {
        'id': 'c1', 'nome': 'ACDat della Regione', 'url_base': 'https://acdat.example.org', 'tipo_accesso': 'oauth2', 'attivo': true,
        'stato': 'parziale', 'esito': null, 'verificato_il': '2026-12-24T08:00:00', 'riuscito_il': '2026-12-24T08:00:00',
        'client_id': admin ? 'aura' : null, 'segreto_impostato': true, 'host_ammessi': ['deposito.example.net'], 'massimo_mb': 500,
        'mio_accesso': {'account': 'tecnico@example.org', 'valido': true}, 'accesso_servizio': null,
        'api': [
          {'api': 'documents', 'versione': '1.0', 'usabile': true, 'motivo': null, 'in_uso': true},
          {'api': 'bcf', 'versione': '4.0', 'usabile': false, 'motivo': 'versione più recente di quelle che AURA conosce', 'in_uso': false},
        ],
        'capacita': [
          {'chiave': 'accesso.account', 'nome': 'Account collegato', 'esito': 'si', 'usabile': true, 'motivo': 'tecnico@example.org'},
          {'chiave': 'documenti.selezione', 'nome': 'Scegliere documenti nell\'ACDat', 'esito': 'non_verificabile', 'usabile': true,
            'motivo': 'Dichiarata, non provata'},
          {'chiave': 'documenti.invio', 'nome': 'Inviare documenti', 'esito': puoInviare ? 'si' : 'no', 'usabile': puoInviare,
            'motivo': puoInviare ? null : 'L\'account collegato non ha il permesso (403)'},
          {'chiave': 'bcf.progetti', 'nome': 'Elenco dei progetti', 'esito': 'si', 'usabile': true, 'motivo': null},
        ],
      }; // fmt: skip

  static const progetto = {
    'id': 'p1', 'collegamento_id': 'c1', 'collegamento': 'ACDat della Regione', 'esterno_id': 'P1', 'nome': 'Ospedale di prova', 'sede_id': 7,
    'sede': '1ABC – Edificio di prova', 'contratto': null, 'ogni_minuti': 60, 'allineato_il': '2026-12-24T07:00:00', 'esito': null,
    'segnalazioni': {'conflitto': 1, 'allineata': 3}, 'disciplina': 'altro', 'fase': 'progetto',
  }; // fmt: skip

  Future<http.Response> call(http.Request r) async {
    final p = r.url.path.replaceFirst('/api/v1/bim/acdat', '');
    final chiave = '${r.method} $p';
    richieste.add('$chiave${r.url.hasQuery ? '?${Uri.decodeQueryComponent(r.url.query)}' : ''}');
    if (r.body.isNotEmpty) corpi[chiave] = jsonDecode(r.body);
    switch (chiave) {
      case 'GET /collegamenti':
        return _json({'collegamenti': vuoto ? <Object>[] : [collegamento], 'ritorno': 'https://aura.example.it/api/v1/bim/acdat/ritorno',
          'amministratore': admin, 'cifratura': true}); // fmt: skip
      case 'GET /progetti':
        return _json([progetto]);
      case 'POST /progetti/p1/allinea':
        return _json({'segnalazioni': {'create': 2, 'aggiornate': 1, 'conflitti': 1, 'avvisi': <Object>[]}, 'documenti': null, 'errori': <Object>[]});
      case 'GET /documenti':
        return _json([
          {'id': 'd1', 'titolo': 'Strutture', 'versione_esterna': 'v2', 'nome_file': 'strutture.ifc', 'dimensione': 2048, 'stato': 'proposto', 'segue': true,
            'ifc': true, 'versione_id': null, 'scaricabile': false, 'pagina': 'https://acdat.example.org/ui/1'},
          {'id': 'd2', 'titolo': 'Relazione', 'versione_esterna': 'v1', 'nome_file': 'relazione.pdf', 'dimensione': 100, 'stato': 'importato', 'segue': true,
            'ifc': false, 'versione_id': null, 'scaricabile': true, 'pagina': null},
        ]); // fmt: skip
      case 'GET /invii':
        return _json(<Object>[]);
      case 'GET /invii/versioni':
        return _json([{'id': 'v9', 'titolo': 'Impianti', 'numero': 1, 'nome_file': 'impianti.ifc', 'dimensione': 1024}]);
      case 'POST /selezioni' || 'POST /collegamenti/c1/accesso':
        return _json({'operazione': 'o1', 'url': 'https://acdat.example.org/ui/scegli', 'scade_il': '2026-12-24T12:00:00'});
      case 'GET /operazioni/o1':
        return _json({'id': 'o1', 'stato': operazione, 'errore': operazione == 'annullata' ? 'Annullata nell\'ACDat' : null, 'documenti': [
          {'documento_id': 'x1', 'versione': 'v1', 'titolo': 'Architettonico', 'nome_file': 'arch.ifc', 'dimensione': 10, 'ifc': true, 'gia_preso': false,
            'rifiuto': null, 'modello_id': null},
          {'documento_id': 'x2', 'versione': 'v1', 'titolo': 'Programma', 'nome_file': 'x.exe', 'dimensione': 10, 'ifc': false, 'gia_preso': false,
            'rifiuto': 'Formato .exe non ammesso', 'modello_id': null},
        ]}); // fmt: skip
      case 'POST /operazioni/o1/importa':
        return _json({'in_coda': 1});
      case 'GET /segnalazioni':
        return _json({'progetto': progetto, 'segnalazioni': [
          {'id': 'a1', 'segnalazione_id': 's1', 'guid': 'g1', 'numero': 4, 'id_server': 'ISSUE-1', 'stato': 'conflitto', 'titolo': 'Tubo contro trave',
            'stato_bcf': 'Aperta', 'impronta': 'imp', 'confronto': [{'campo': 'stato', 'nome': 'Stato', 'aura': 'Aperta', 'acdat': 'Chiusa'}]},
          {'id': null, 'segnalazione_id': 's2', 'guid': 'g2', 'numero': 5, 'id_server': null, 'stato': 'solo_qui', 'titolo': 'Foro mancante', 'stato_bcf': 'Aperta'},
        ]}); // fmt: skip
      case 'POST /segnalazioni/a1/risolvi':
        return _json({'id': 'a1', 'stato': 'modificata_qui'});
      case 'POST /invii/segnalazioni/anteprima' || 'POST /invii/documenti/anteprima':
        final documenti = p.contains('documenti');
        return _json({'id': 'i1', 'impronta': 'f' * 64, 'destinazione': {'nome': 'ACDat della Regione', 'host': 'acdat.example.org', 'account': 'tecnico@example.org'},
          'partono': 1, 'controllo': {'esito': controllo, 'motivo': controllo == 'consenti' ? null : 'Dati da confermare (email)'},
          'confermabile': controllo != 'blocca', 'voci': [
            documenti
                ? {'versione_id': 'v9', 'titolo': 'Impianti', 'numero': 1, 'nome_file': 'impianti.ifc', 'dimensione': 1024, 'sha256': 'a' * 64, 'aggiorna': null}
                : {'segnalazione_id': 's2', 'numero': 5, 'titolo': 'Foro mancante', 'azione': 'crea', 'campi': [{'nome': 'Stato', 'prima': null, 'dopo': 'Aperta'}],
                    'commenti': [{'testo': 'Vista', 'autore': 'tecnico', 'data': '2026-12-24'}], 'viste': [{'guid': 'w', 'immagine_kb': 12}],
                    'avvisi': ['Stato: «Aperta» non è tra i valori del progetto']},
          ]}, 201); // fmt: skip
      case 'POST /invii/i1/conferma':
        if (statoConferma != 200) return _json({'detail': 'Dopo l\'anteprima qualcosa è cambiato: rifai l\'anteprima'}, statoConferma);
        return corpi.containsKey('POST /invii/documenti/anteprima')
            ? _json({'operazione': 'o1', 'url': 'https://acdat.example.org/ui/invia'})
            : _json({'id': 'i1', 'stato': 'fatta', 'esito': {'riuscite': 1, 'segnalazioni': [{'numero': 5, 'errore': null}]}});
      case 'GET /registro':
        return _json([
          {'id': 2, 'azione': 'segnalazione_inviata', 'direzione': 'uscita', 'utente': 'tecnico', 'collegamento': 'ACDat della Regione', 'destinazione': 'acdat.example.org',
            'oggetto': 'n. 5 – Foro mancante', 'esito': 'ok', 'creato_il': '2026-12-24T09:00:00', 'dettaglio': {'campi': ['Stato']}},
          {'id': 1, 'azione': 'capacita_cambiate', 'direzione': null, 'utente': null, 'collegamento': 'ACDat della Regione', 'destinazione': 'acdat.example.org',
            'oggetto': null, 'esito': 'parziale', 'creato_il': '2026-12-24T08:00:00', 'dettaglio': {'comparse': <Object>[], 'sparite': ['Inviare documenti: 403']}},
        ]); // fmt: skip
    }
    return _json(<String, Object?>{});
  }
}

typedef Riga = Map<String, dynamic>;

Future<_Server> _apri(WidgetTester tester, {int scheda = 0, Size misura = _computer, _Server? server, String permesso = 'usa'}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  addTearDown(PermessoScheda.azzera);
  final s = server ?? _Server();
  final api = ApiClient('http://prova', client: MockClient(s.call));
  // nessun browser nelle prove: l'apertura di una pagina riesce sempre
  tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(const MethodChannel('plugins.flutter.io/url_launcher'), (_) async => true);
  await tester.pumpWidget(MultiProvider(
    key: UniqueKey(),
    providers: [
      Provider<ApiClient>.value(value: api),
      ChangeNotifierProvider<AuthState>(
          create: (_) => AuthState(api)
            ..utente = Utente.daJson({
              'id': 'u1', 'username': 'tecnico', 'nome_completo': 'Tecnico', 'ruoli': <String>[], 'voci': {for (final v in schedeDi('bim')) v.chiave: permesso},
              'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': <String>[]},
            })), // fmt: skip
    ],
    child: MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: permesso == 'mostra', child: const AcdatScheda()))),
  ));
  await tester.pumpAndSettle();
  if (scheda > 0) {
    tester.widget<BarraSchede>(find.byType(BarraSchede)).controller!.animateTo(scheda);
    await tester.pumpAndSettle();
  }
  return s;
}

Finder _k(String chiave) => find.byKey(ValueKey(chiave));

Future<void> _tocca(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

/// Un pulsante sempre in vista: ensureVisible farebbe scorrere di lato la TabBarView.
Future<void> _premi(WidgetTester tester, Finder f) async {
  await tester.tap(f);
  await tester.pumpAndSettle();
}

void _leggibile(WidgetTester tester) {
  final schiacciati = <String>[];
  void visita(RenderObject o) {
    if (o is RenderParagraph && o.hasSize && o.text.toPlainText().length >= 40 && o.size.width < _telefono.width * 0.4) {
      schiacciati.add('${o.text.toPlainText()} (${o.size.width.round()} px)');
    }
    o.visitChildren(visita);
  }

  visita(tester.binding.rootElement!.renderObject!);
  expect(schiacciati, isEmpty);
}

void main() {
  for (final (nome, misura) in [('computer', _computer), ('telefono 360 px', _telefono)]) {
    testWidgets('ogni sottoscheda, la matrice e le finestre ($nome)', (tester) async {
      final titoli = <String>{};
      for (var i = 0; i < AcdatScheda.schede.length; i++) {
        await _apri(tester, scheda: i, misura: misura);
        expect(tester.takeException(), isNull, reason: '$i');
        for (final t in tester.widgetList<ScaricaTabella>(find.byType(ScaricaTabella))) {
          expect((await t.righe!()).first.length, t.intestazioni!.length, reason: t.titolo);
          titoli.add(t.titolo);
        }
        if (misura == _telefono) _leggibile(tester);
      }
      expect(titoli, hasLength(5));
      await _apri(tester, misura: misura);
      await _tocca(tester, find.textContaining('Che cosa offre'));
      expect(tester.takeException(), isNull);
      if (misura == _telefono) _leggibile(tester);
      await _tocca(tester, _k('acdat-modifica-c1'));
      expect(tester.takeException(), isNull);
      await _apri(tester, scheda: 1, misura: misura);
      await _tocca(tester, _k('acdat-associa'));
      expect(tester.takeException(), isNull);
      await _apri(tester, scheda: 3, misura: misura);
      await _tocca(tester, find.byType(Checkbox).last);
      await _premi(tester, _k('acdat-invia'));
      expect(find.text('Anteprima dell\'invio'), findsOneWidget);
      expect(tester.takeException(), isNull);
      if (misura == _telefono) _leggibile(tester);
    });
  }

  testWidgets('senza collegamenti si spiega che cos\'è', (tester) async {
    await _apri(tester, server: _Server()..vuoto = true ..admin = false);
    expect(find.text('Nessun ACDat collegato'), findsOneWidget);
    expect(_k('acdat-nuovo'), findsNothing);
  });

  testWidgets('la matrice dice sì, no con il motivo, da provare; le versioni non usate', (tester) async {
    await _apri(tester);
    await _tocca(tester, find.textContaining('Che cosa offre: 3 funzioni su 4, 1 da provare'));
    expect(find.textContaining('Inviare documenti: No. L\'account collegato non ha il permesso (403)', findRichText: true), findsOneWidget);
    expect(find.textContaining('Scegliere documenti nell\'ACDat: Da provare', findRichText: true), findsOneWidget);
    expect(find.textContaining('bcf 4.0: versione più recente'), findsOneWidget);
  });

  testWidgets('il segreto già salvato non si vede e non si rimanda vuoto', (tester) async {
    final s = await _apri(tester);
    await _tocca(tester, _k('acdat-modifica-c1'));
    final campo = tester.widget<TextField>(_k('acdat-campo-segreto'));
    expect((campo.controller!.text, campo.obscureText), ('', true));
    await _tocca(tester, _k('modulo-salva'));
    final corpo = s.corpi['PATCH /collegamenti/c1']! as Map;
    expect(corpo.containsKey('segreto'), isFalse);
    expect(corpo['host_ammessi'], ['deposito.example.net']);
  });

  testWidgets('chi non è amministratore non cambia i collegamenti ma collega il suo account', (tester) async {
    final s = await _apri(tester, server: _Server()..admin = false ..operazione = 'fatta');
    expect(_k('acdat-modifica-c1'), findsNothing);
    expect(_k('acdat-servizio-c1'), findsNothing);
    await _tocca(tester, _k('acdat-collega-c1'));
    await tester.tap(_k('acdat-apri'));
    await tester.pump();
    await tester.pump(const Duration(seconds: 4));
    await tester.pumpAndSettle();
    expect(s.richieste, contains('GET /operazioni/o1'));
    expect(find.text('Account collegato'), findsOneWidget);
  });

  testWidgets('documenti: si scelgono nell\'ACDat, qui si confermano; quelli rifiutati no', (tester) async {
    final s = await _apri(tester, scheda: 2);
    expect(tester.widget<OutlinedButton>(_k('acdat-invia-modelli')).onPressed, isNull); // l'ACDat non lo permette
    expect(find.textContaining('Inviare documenti non è possibile: L\'account collegato non ha il permesso'), findsOneWidget);
    await _tocca(tester, _k('acdat-scegli'));
    await tester.tap(_k('acdat-apri'));
    await tester.pump();
    await tester.pump(const Duration(seconds: 4));
    await tester.pumpAndSettle();
    expect(find.textContaining('Formato .exe non ammesso'), findsOneWidget);
    await _tocca(tester, _k('modulo-salva'));
    expect(s.corpi['POST /operazioni/o1/importa'], {'documenti': [{'documento_id': 'x1', 'versione': 'v1'}]});
    await _tocca(tester, _k('acdat-prendi-d1'));
    expect(s.corpi['POST /documenti/d1'], {'azione': 'prendi'});
  });

  testWidgets('scelta annullata nell\'ACDat: si dice e non si prende niente', (tester) async {
    final s = await _apri(tester, scheda: 2, server: _Server()..operazione = 'annullata');
    await _tocca(tester, _k('acdat-scegli'));
    await tester.tap(_k('acdat-apri'));
    await tester.pump();
    await tester.pump(const Duration(seconds: 4));
    await tester.pumpAndSettle();
    expect(find.text('Annullata nell\'ACDat'), findsOneWidget);
    await _tocca(tester, _k('acdat-rinuncia'));
    expect(s.corpi.keys, isNot(contains('POST /operazioni/o1/importa')));
  });

  testWidgets('conflitto: i due valori, e la scelta con l\'impronta di ciò che si è visto', (tester) async {
    final s = await _apri(tester, scheda: 3);
    expect(find.text('AURA: Aperta'), findsOneWidget);
    expect(find.text('ACDat: Chiusa'), findsOneWidget);
    expect(tester.widget<Checkbox>(find.byType(Checkbox).first).onChanged, isNull); // un conflitto non si invia
    await _tocca(tester, _k('acdat-tieni-aura-a1'));
    expect(s.corpi['POST /segnalazioni/a1/risolvi'], {'tieni': 'aura', 'impronta': 'imp'});
    await _tocca(tester, _k('acdat-tieni-acdat-a1'));
    expect(find.text('Prendi i valori dell\'ACDat'), findsOneWidget); // chiede conferma: in AURA si perde qualcosa
  });

  testWidgets('invio: anteprima, conferma legata a quell\'anteprima, dati da confermare', (tester) async {
    final s = await _apri(tester, scheda: 3, server: _Server()..controllo = 'chiedi');
    await _tocca(tester, find.byType(Checkbox).last);
    await _premi(tester, _k('acdat-invia'));
    expect(s.corpi['POST /invii/segnalazioni/anteprima'], {'progetto_id': 'p1', 'segnalazioni': ['s2']});
    expect(find.textContaining('acdat.example.org', findRichText: true), findsOneWidget);
    expect(find.textContaining('1 vista, 12 kB'), findsOneWidget);
    expect(tester.widget<FilledButton>(_k('acdat-conferma')).onPressed, isNull);
    expect(s.richieste, isNot(contains('POST /invii/i1/conferma')));
    await _tocca(tester, _k('acdat-conferma-dati'));
    await _tocca(tester, _k('acdat-conferma'));
    expect(s.corpi['POST /invii/i1/conferma'], {'impronta': 'f' * 64, 'confermo_dati': true});
    expect(find.text('Inviata 1 segnalazione'), findsOneWidget);
  });

  testWidgets('invio: bloccato dal controllo, o cambiato dopo l\'anteprima', (tester) async {
    await _apri(tester, scheda: 3, server: _Server()..controllo = 'blocca');
    await _tocca(tester, find.byType(Checkbox).last);
    await _premi(tester, _k('acdat-invia'));
    expect(tester.widget<FilledButton>(_k('acdat-conferma')).onPressed, isNull);
    await _apri(tester, scheda: 3, server: _Server()..statoConferma = 409);
    await _tocca(tester, find.byType(Checkbox).last);
    await _premi(tester, _k('acdat-invia'));
    await _tocca(tester, _k('acdat-conferma'));
    expect(find.textContaining('rifai l\'anteprima'), findsOneWidget);
    expect(tester.widget<FilledButton>(_k('acdat-conferma')).onPressed, isNull); // non si riprova la stessa
  });

  testWidgets('invio di un modello: anteprima, conferma, poi le pagine dell\'ACDat', (tester) async {
    final s = await _apri(tester, scheda: 2, server: _Server()..puoInviare = true ..operazione = 'pronta');
    await _tocca(tester, _k('acdat-invia-modelli'));
    expect(s.richieste, contains('GET /invii/versioni?sede_id=7'));
    await _tocca(tester, _k('acdat-versione-v9'));
    await _tocca(tester, _k('modulo-salva'));
    expect(find.text('Documento nuovo nell\'ACDat'), findsOneWidget);
    await _tocca(tester, _k('acdat-conferma'));
    expect(find.text('Indica dove metterli'), findsOneWidget);
    await _tocca(tester, _k('acdat-rinuncia'));
    expect(s.richieste, contains('DELETE /operazioni/o1'));
  });

  testWidgets('con «Mostra» si guarda e basta', (tester) async {
    final s = await _apri(tester, scheda: 3, permesso: 'mostra');
    expect(tester.widgetList<Checkbox>(find.byType(Checkbox)).every((c) => c.onChanged == null), isTrue);
    await tester.tap(_k('acdat-tieni-aura-a1'), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(s.richieste.where((r) => !r.startsWith('GET')), isEmpty);
  });

  testWidgets('registro: chi, che cosa, verso dove', (tester) async {
    await _apri(tester, scheda: 4);
    expect(find.textContaining('tecnico · ACDat della Regione (acdat.example.org)'), findsOneWidget);
    expect(find.textContaining('Non più disponibili: Inviare documenti: 403'), findsOneWidget);
    expect(find.textContaining('automatico'), findsOneWidget);
  });
}
