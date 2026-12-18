import 'package:atti_pa/ui/atti/filtro_rup.dart';
import 'package:atti_pa/ui/atti/gruppi_fasi.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

// AURA - Atti: gruppi di primo livello delle fasi e filtro per RUP di "I miei atti".

Map<String, dynamic> fase(String codice, String nome, {String? gruppo}) => {
  'id': 'f$codice',
  'codice': codice,
  'nome': nome,
  'gruppo': ?gruppo,
};

Widget pagina(Widget figlio) => MaterialApp(
  home: Scaffold(
    body: Padding(padding: const EdgeInsets.all(8), child: figlio),
  ),
);

const paolo = {'email': 'paolo.bianco@auslromagna.it', 'nome': 'Paolo Bianco'};
const luca = {'email': 'luca.soprani@auslromagna.it', 'nome': 'Luca Soprani'};

void main() {
  group('gruppi delle fasi', () {
    test('intervallo leggibile', () {
      expect(gruppiFasi.first.intervallo, '00-29');
      expect(gruppiFasi.last.intervallo, '99');
    });

    test('intervalli contigui da 00 a 99', () {
      var atteso = 0;
      for (final g in gruppiFasi) {
        expect(g.da, atteso, reason: g.codice);
        expect(g.a, greaterThanOrEqualTo(g.da));
        atteso = g.a + 1;
      }
      expect(atteso, 100);
    });

    test('gruppo dal campo dell\'API o, in mancanza, dal codice', () {
      expect(gruppoDellaFase(fase('00', 'Corrisp'))!.codice, 'affidamento');
      expect(gruppoDellaFase(fase('23', 'Aggiudicazione'))!.codice, 'affidamento');
      expect(gruppoDellaFase(fase('29', 'Contratto'))!.codice, 'affidamento');
      expect(gruppoDellaFase(fase('31', 'DOCFAP'))!.codice, 'progettazione');
      expect(gruppoDellaFase(fase('37', 'Pareri'))!.codice, 'progettazione');
      expect(gruppoDellaFase(fase('40', 'Professionisti'))!.codice, 'esecuzione');
      expect(gruppoDellaFase(fase('95', 'Collaudo'))!.codice, 'chiusura');
      expect(gruppoDellaFase(fase('98', 'Revoca'))!.codice, 'chiusura');
      expect(gruppoDellaFase(fase('99', 'Archivio'))!.codice, 'archivio');
      // vale la chiave mandata dal server
      expect(gruppoDellaFase(fase('23', 'Aggiudicazione', gruppo: 'esecuzione'))!.codice, 'esecuzione');
      expect(gruppoDellaFase(fase('xx', 'Strana')), isNull);
    });

    test('gestione della fase (chi elimina gli atti)', () {
      expect(testoGestione({...fase('23', 'Aggiudicazione'), 'gestione': 'Amministrativi'}), contains('Amministrativi'));
      expect(testoGestione({...fase('48', 'Esecuzione'), 'gestione': 'RUP'}), contains('RUP del contratto'));
      expect(testoGestione({...fase('41', 'Modifiche'), 'gestione': 'Mista'}), contains('sia gli Amministrativi sia il RUP'));
      expect(testoGestione(fase('41', 'Modifiche')), isNull); // API precedente
    });

    test('fasi divise per gruppo, senza gruppi vuoti', () {
      final divise = fasiPerGruppo([
        fase('01', 'Istruttoria'),
        fase('48', 'Esecuzione'),
        fase('23', 'Aggiudicazione'),
        fase('99', 'Archivio'),
        fase('xx', 'Strana'),
      ]);
      expect([for (final (g, _) in divise) g?.codice], ['affidamento', 'esecuzione', 'archivio', null]);
      expect([for (final f in divise.first.$2) f['codice']], ['01', '23']);
    });

    testWidgets('intestazione espandibile con le fasi sotto', (tester) async {
      final elenco = [fase('01', 'Istruttoria'), fase('23', 'Aggiudicazione')];
      await tester.pumpWidget(
        pagina(
          ListView(
            children: [
              GruppoFasiEspandibile(
                gruppo: gruppiFasi.first,
                fasi: elenco,
                voce: (f) => ListTile(title: Text('${f['codice']} ${f['nome']}')),
              ),
            ],
          ),
        ),
      );
      expect(find.text('Affidamento'), findsOneWidget);
      expect(find.text('Fasi 00-29 · 2 fasi'), findsOneWidget);
      expect(find.text('23 Aggiudicazione'), findsOneWidget);
      await tester.tap(find.text('Affidamento'));
      await tester.pumpAndSettle();
      expect(find.text('23 Aggiudicazione'), findsNothing); // chiuso
      await tester.tap(find.text('Affidamento'));
      await tester.pumpAndSettle();
      expect(find.text('23 Aggiudicazione'), findsOneWidget);
    });

    testWidgets('menu delle fasi: intestazioni di gruppo non selezionabili', (tester) async {
      late List<DropdownMenuItem<String>> voci;
      await tester.pumpWidget(
        pagina(
          Builder(
            builder: (context) {
              voci = vociFasiRaggruppate(context, [
                fase('01', 'Istruttoria'),
                fase('33', 'PFTE'),
                fase('34', 'Esecutivo'),
              ]);
              return const SizedBox();
            },
          ),
        ),
      );
      expect(voci.map((v) => v.enabled).toList(), [false, true, false, true, true]);
      expect(voci.where((v) => v.enabled).map((v) => v.value), ['f01', 'f33', 'f34']);
    });
  });

  group('filtro per RUP', () {
    testWidgets('Admin e Amministrativi: modificabile, "Tutti" predefinito', (tester) async {
      final config = {
        'modalita': 'tutti',
        'bloccato': false,
        'rup': null,
        'elenco': [paolo, luca],
      };
      String? scelto = FiltroRup.valoreIniziale(config);
      expect(scelto, isNull);
      await tester.pumpWidget(
        pagina(
          StatefulBuilder(
            builder: (context, setState) =>
                FiltroRup(configurazione: config, valore: scelto, onChanged: (v) => setState(() => scelto = v)),
          ),
        ),
      );
      expect(find.text('Tutti'), findsOneWidget);
      expect(find.byIcon(Icons.lock_outline), findsNothing);
      await tester.tap(find.text('Tutti'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Luca Soprani').last);
      await tester.pumpAndSettle();
      expect(scelto, 'luca.soprani@auslromagna.it');
      expect(find.text('Luca Soprani'), findsOneWidget);
    });

    testWidgets('RUP: preimpostato su di lui e bloccato', (tester) async {
      final config = {
        'modalita': 'rup',
        'bloccato': true,
        'rup': paolo,
        'elenco': [paolo],
      };
      final scelto = FiltroRup.valoreIniziale(config);
      expect(scelto, 'paolo.bianco@auslromagna.it');
      var cambiato = false;
      await tester.pumpWidget(
        pagina(FiltroRup(configurazione: config, valore: scelto, onChanged: (_) => cambiato = true)),
      );
      expect(find.text('Paolo Bianco'), findsOneWidget);
      expect(find.text('Tutti'), findsNothing);
      expect(find.byIcon(Icons.lock_outline), findsOneWidget);
      final campo = tester.widget<DropdownButton<String?>>(find.byType(DropdownButton<String?>));
      expect(campo.onChanged, isNull); // disabilitato
      await tester.tap(find.text('Paolo Bianco'));
      await tester.pumpAndSettle();
      expect(find.text('Luca Soprani'), findsNothing);
      expect(cambiato, isFalse);
    });

    testWidgets('gruppo RUP senza corrispondenza nella tabella: bloccato sui propri atti', (tester) async {
      final config = {
        'modalita': 'rup',
        'bloccato': true,
        'rup': null,
        'elenco': <Map<String, dynamic>>[],
        'messaggio': 'Sei nel gruppo RUP ma la tua e-mail non è nella tabella dei RUP',
      };
      await tester.pumpWidget(pagina(FiltroRup(configurazione: config, valore: null, onChanged: (_) {})));
      expect(find.text('Solo i miei atti'), findsOneWidget);
      expect(find.textContaining('tabella dei RUP'), findsOneWidget);
    });

    testWidgets('altri gruppi: modificabile sui propri atti', (tester) async {
      final config = {
        'modalita': 'propri',
        'bloccato': false,
        'rup': null,
        'elenco': [paolo, luca],
      };
      await tester.pumpWidget(pagina(FiltroRup(configurazione: config, valore: null, onChanged: (_) {})));
      expect(find.text('Tutti (i miei atti)'), findsOneWidget);
      final campo = tester.widget<DropdownButton<String?>>(find.byType(DropdownButton<String?>));
      expect(campo.onChanged, isNotNull);
    });
  });
}
