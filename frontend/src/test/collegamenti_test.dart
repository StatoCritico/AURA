import 'dart:convert';
import 'dart:io';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/stato/percorso.dart';
import 'package:atti_pa/ui/home_shell.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Ogni voce, sottomenu e scheda si raggiunge con un solo indirizzo (28/12/2026). La prova percorre tutto il menu
/// dell'amministratore seguendo le barre delle schede, poi riapre ogni indirizzo da zero e controlla di arrivarci. L'elenco è in
/// progettazione/aura_collegamenti.md: si riscrive con `AURA_SCRIVI_COLLEGAMENTI=1 flutter test test/collegamenti_test.dart`.
void main() {
  final elenco = File('../../progettazione/aura_collegamenti.md');

  Object rispondi(Uri u) {
    final p = u.path;
    if (p.endsWith('/patrimonio/tabelle')) {
      return {
        'sedi': {
          'colonne': [
            {'campo': 'id', 'etichetta': 'ID', 'tipo': 'intero', 'sola_lettura': true, 'obbligatoria': false},
            {'campo': 'denominazione', 'etichetta': 'Nome', 'tipo': 'testo', 'sola_lettura': false, 'obbligatoria': false},
          ],
        },
      };
    }
    if (RegExp(r'/patrimonio/sedi/12$').hasMatch(p)) {
      return {'riga': {'id': 12, 'denominazione': 'Sede dodici'}, 'etichetta': 'Sede dodici', 'etichette': {}, 'collegati': {}};
    }
    if (p.endsWith('/patrimonio/sedi')) {
      return {'righe': [{'id': 12, 'denominazione': 'Sede dodici'}], 'totale': 1, 'etichette': {}};
    }
    if (p.endsWith('/archivi/lavori')) return <Object>[];
    if (p.contains('/procedimento/contratti')) return <Object>[];
    if (p.endsWith('/voci')) return {'voci': <Object>[]};
    if (p.endsWith('/archivi/mcp')) {
      return {'server': [for (final (i, n) in ['Normattiva', 'Contratti pubblici (ANAC)'].indexed) {'id': i, 'codice': 'x$i', 'nome': n, 'descrizione': ''}]};
    }
    if (p.endsWith('/email-destinatari')) {
      return {'tipi': [for (final n in ['Scadenze antincendio', 'Affitti']) {'codice': n, 'nome': n, 'descrizione': '', 'utenti': <Object>[], 'gruppi': <Object>[]}], 'sigle': {}};
    }
    if (p.endsWith('/metodologia')) return {'scala': ['Basso', 'Alto'], 'livelli': ['Basso', 'Alto'], 'indicatori_probabilita': [], 'indicatori_impatto': [], 'matrice': {}};
    if (p.endsWith('/monitoraggio/anni') || p.contains('/anticorruzione/monitoraggio')) return <Object>[];
    if (p.endsWith('/performance/contesto')) return {'amministratore': true, 'approvatore': true, 'misure': true, 'da_decidere': 0, 'anni': [2026], 'anno': 2026};
    if (['/aree', '/strutture', '/obblighi', '/amministrazione/utenti', '/obiettivi', '/proposte', '/processi', '/radici', '/piao', '/campagne'].any(p.endsWith)) return <Object>[];
    if (p.endsWith('/contratti/riferimenti')) {
      return {for (final k in ['tipi', 'classificazioni', 'categorie', 'fasi', 'tipi_ruolo', 'codici', 'rup']) k: <Object>[]};
    }
    if (p.endsWith('/contratti/contratti/anni')) return {'anni': <Object>[]};
    if (p.endsWith('/contratti/contratti')) return <Object>[];
    return <String, Object>{};
  }

  Map<String, Object?> json({List<String> ruoli = const ['ADMIN'], Map<String, String>? voci}) => {
        'id': 'u1',
        'username': 'prova',
        'nome_completo': 'Utente di prova',
        'ruoli': ruoli,
        'voci': voci,
        'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': ['redazione', 'assistente', 'trasparenza', 'anticorruzione', 'performance']},
      };

  Future<void> apri(WidgetTester tester, {Map<String, Object?>? utente}) async {
    tester.view.physicalSize = const Size(2600, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final api = ApiClient('http://api.test',
        client: MockClient((r) async => http.Response.bytes(utf8.encode(jsonEncode(rispondi(r.url))), 200, headers: {'content-type': 'application/json'})));
    final u = Utente.daJson(Map<String, dynamic>.from(utente ?? json()));
    final auth = AuthState(api)
      ..utente = u
      ..stato = StatoAuth.autenticato;
    await tester.pumpWidget(MultiProvider(
      providers: [Provider<ApiClient>.value(value: api), ChangeNotifierProvider<AuthState>.value(value: auth)],
      child: MaterialApp(home: HomeShell(utente: u)),
    ));
    await tester.pump(const Duration(milliseconds: 300));
  }

  /// Le pagine con dati finti così poveri possono mostrare un errore: qui contano solo le barre delle schede.
  Future<void> assesta(WidgetTester tester) async {
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 250));
      while (tester.takeException() != null) {}
    }
  }

  Future<void> vai(WidgetTester tester, String percorso) async {
    PercorsoAura.istanza.vai(Arrivo.leggi(percorso)!);
    await assesta(tester);
  }

  test('pezzi e indirizzi', () {
    expect(pezzoPercorso('Attività soggette'), 'attivita-soggette');
    expect(pezzoPercorso('Modelli di atto (12)'), 'modelli-di-atto');
    expect(pezzoPercorso('Rivelazione incendi (IRAI)'), 'rivelazione-incendi-irai');
    final a = Arrivo.leggi('https://aura.example.it/vai/patrimonio/sedi/terreni?id=12')!;
    expect('${a.voce} ${a.pezzi} ${a.id}', 'patrimonio [sedi, terreni] 12');
    expect(Arrivo.leggi('https://aura.example.it/#/contratti')!.voce, 'contratti'); // e-mail già spedite
    expect(Arrivo.leggi('https://aura.example.it/#prevenzione_incendi')!.voce, 'prevenzione-incendi');
    for (final forma in ['#bim/Cantiere%20e%20BCF?oggetto=m1%3Av2', 'vai/bim/cantiere-e-bcf?oggetto=m1%3Av2']) {
      final b = Arrivo.leggi('https://aura.example.it/$forma')!;
      expect((b.voce, b.pezzi.single, b.id, b.oggetto), ('bim', 'cantiere-e-bcf', null, 'm1:v2'));
    }
    expect(Arrivo.leggi('https://aura.example.it/#https://altro.example.it/x'), isNull);
    expect(Arrivo.leggi('https://aura.example.it/#bim/%zz')?.voce, 'bim'); // codificato male: nessun errore
    expect(Arrivo.leggi('https://aura.example.it/'), isNull);
    expect(Arrivo.leggi('https://aura.example.it/#/'), isNull);
  });

  testWidgets('tutte le pagine del menu hanno un indirizzo e ci si arriva', (tester) async {
    await apri(tester);
    final percorsi = <String>{};
    // dalle voci si scende: ogni barra trovata dà le sue schede
    final da = <String>[for (final v in vociMenu) if (v.isPrincipale && v.chiave != 'home') '/vai/${pezzoPercorso(v.chiave)}'];
    while (da.isNotEmpty) {
      final p = da.removeAt(0);
      await vai(tester, p);
      final qui = PercorsoAura.istanza.percorso;
      expect('$qui/', startsWith('$p/'), reason: 'chiesto $p, aperto $qui');
      percorsi.add(p);
      final livello = p.split('/').length - 3; // '', 'vai', voce
      for (final s in PercorsoAura.istanza.sorelle(livello)) {
        final figlio = '$p/$s';
        if (!percorsi.contains(figlio) && !da.contains(figlio)) da.add(figlio);
      }
    }
    // AURA-Home: la prima scheda è la radice «/», le altre hanno il loro indirizzo (31/12/2026)
    await vai(tester, '/vai/home/scadenzario');
    expect(PercorsoAura.istanza.percorso, '/vai/home/scadenzario');
    percorsi.add('/vai/home/scadenzario');
    for (final v in vociMenu) {
      // «Presa in carico» è solo un permesso
      if (v.isPrincipale || v.chiave == 'home' || vociSoloPermesso.contains(v.chiave)) continue;
      expect(percorsi.any((p) => p.startsWith('/vai/${pezzoPercorso(v.principale!)}/') && p.split('/').contains(pezzoPercorso(v.etichetta))), isTrue,
          reason: 'senza indirizzo: ${v.chiave} «${v.etichetta}»');
    }
    final testo = StringBuffer()
      ..writeln('# Indirizzi delle pagine di AURA\n')
      ..writeln('Ogni voce del menu, sottomenu e scheda si apre con un solo collegamento, da mettere nelle e-mail: '
          '`https://<indirizzo di AURA>` seguito da uno di questi percorsi. Con `?id=12` in fondo si apre la scheda della riga 12, dove '
          'la pagina ha una tabella con le schede. Chi non ha fatto l\'accesso lo fa e arriva alla pagina.\n')
      ..writeln('Nel codice: `common/collegamenti.py` (`pagina(indirizzo, "patrimonio", "Sedi", "Terreni")`) e '
          '`frontend/src/lib/stato/percorso.dart`. Nell\'app il pulsante con la catena, in alto a destra, copia l\'indirizzo della pagina '
          'a video. Le schede che dipendono dai dati (server MCP, tipi di e-mail) seguono la stessa regola; così le schede dentro la scheda di una riga, per '
          'esempio `/vai/patrimonio/sedi/immobili/superfici?id=12` e `/vai/contratti/contratti/diretti/cig-e-cup?id=12`.\n')
      ..writeln('Elenco scritto da `test/collegamenti_test.dart`: ${percorsi.length} pagine.\n');
    String? voce;
    for (final p in percorsi.toList()..sort()) {
      if (p.split('/')[2] != voce) {
        voce = p.split('/')[2];
        testo.writeln('\n## ${vociMenu.firstWhere((v) => v.isPrincipale && pezzoPercorso(v.chiave) == voce).etichetta}\n');
      }
      testo.writeln('- `$p`');
    }
    if (Platform.environment['AURA_SCRIVI_COLLEGAMENTI'] == '1') elenco.writeAsStringSync('$testo');
    // nell'immagine del frontend c'è solo frontend/src: le pagine si provano lo stesso, l'elenco si confronta nel repository
    if (elenco.existsSync()) expect(elenco.readAsStringSync(), '$testo', reason: 'riscrivi l\'elenco con AURA_SCRIVI_COLLEGAMENTI=1');
    await tester.pumpWidget(const SizedBox());
    await assesta(tester);
  }, timeout: const Timeout(Duration(minutes: 10)));

  testWidgets('la scheda di una riga; schede raccolte in un gruppo; pagina non permessa o inesistente', (tester) async {
    await apri(tester);
    await vai(tester, '/vai/patrimonio/sedi?id=12');
    expect(find.text('Sede dodici'), findsWidgets);
    expect(PercorsoAura.istanza.percorso, startsWith('/vai/patrimonio/sedi/immobili'));
    expect(PercorsoAura.istanza.percorso, endsWith('?id=12'));
    await vai(tester, '/vai/patrimonio/sedi/immobili/superfici?id=12'); // la scheda dentro la scheda
    expect(PercorsoAura.istanza.percorso, '/vai/patrimonio/sedi/immobili/superfici?id=12');
    await vai(tester, '/vai/manutenzione/ascensori'); // senza «impianti-elettrici»
    expect(PercorsoAura.istanza.percorso, startsWith('/vai/manutenzione/impianti-elettrici/ascensori'));
    await vai(tester, '/vai/prevenzione-incendi/scadenze'); // senza «attivita-soggette»
    expect(PercorsoAura.istanza.percorso, '/vai/prevenzione-incendi/attivita-soggette/scadenze');
    await vai(tester, '/vai/amministrazione/utenti'); // senza «organizzazione»
    expect(PercorsoAura.istanza.percorso, startsWith('/vai/amministrazione/organizzazione/utenti'));

    await tester.pumpWidget(const SizedBox());
    await assesta(tester);
    await apri(tester, utente: json(ruoli: ['REDATTORE'], voci: {'patrimonio.sedi': 'mostra', 'patrimonio.catasto': 'inattivo'}));
    await vai(tester, '/vai/patrimonio/catasto');
    expect(find.textContaining('non vede «Catasto»'), findsOneWidget);
    await vai(tester, '/vai/patrimonio/sedi/inventata');
    await tester.pump(const Duration(seconds: 21));
    await assesta(tester);
    expect(find.textContaining('non arriva in fondo'), findsWidgets);
    await tester.pumpWidget(const SizedBox());
    await assesta(tester);
  });

  test('i file dell\'app si cercano dalla radice, anche da /vai/...', () {
    final relativi = [
      for (final f in Directory('lib').listSync(recursive: true).whereType<File>())
        if (f.path.endsWith('.dart') && RegExp(r"Uri\.base\.resolve\('[^/]").hasMatch(f.readAsStringSync())) f.path,
    ];
    expect(relativi, isEmpty);
  });
}
