import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comune/avviso_costruzione.dart';
import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../patrimonio/navigazione.dart';
import '../scarica_tabella.dart';
import 'curve_grafico.dart' show numeroIt;
import 'scheda_sede.dart';
import 'tabella_energia.dart';

/// Energia → Interventi (23/12/2026): efficientamento già realizzato o programmato. L'elenco si importa dal foglio
/// dell'ufficio; il riepilogo somma i risparmi stimati per anno di esercizio e per sede.
class InterventiPagina extends StatefulWidget {
  const InterventiPagina({super.key});

  @override
  State<InterventiPagina> createState() => _InterventiPaginaState();
}

class _InterventiPaginaState extends State<InterventiPagina> with SingleTickerProviderStateMixin {
  static const _schede = [
    Scheda.testo('Interventi'),
    Scheda.testo('Riepilogo', suggerimento: 'Risparmi stimati per anno e per sede'),
  ];
  late final TabController _sotto = TabController(length: 2, vsync: this, animationDuration: Duration.zero)
    ..addListener(() {
      if (!_sotto.indexIsChanging && _sotto.index == 1) setState(() => _lettura++); // sempre aggiornato
    });
  int _lettura = 0;

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  void _apriSede(int id) {
    navigatoreDi(context).vai('energia_interventi', filtri: {'sede_id': '$id'});
    _sotto.animateTo(0);
  }

  @override
  Widget build(BuildContext context) =>
      TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
        TabellaEnergia(
          tabella: 'energia_interventi',
          schede: _schede,
          controllerSchede: _sotto,
          importa: true,
          percorso: 'documento',
          spiegazione: 'Risparmi annui stimati. Un valore negativo è un consumo in più, per esempio il gas di un cogeneratore.',
        ),
        Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          BarraSecondaria(schede: _schede, controller: _sotto),
          Expanded(child: RiepilogoInterventi(key: ValueKey(_lettura), suApri: _apriSede)),
        ]),
      ]);
}

class RiepilogoInterventi extends StatefulWidget {
  const RiepilogoInterventi({super.key, this.suApri});

  final void Function(int sedeId)? suApri;

  @override
  State<RiepilogoInterventi> createState() => _RiepilogoInterventiState();
}

class _RiepilogoInterventiState extends State<RiepilogoInterventi> {
  late Future<Map<String, dynamic>> _dati = _carica();

  Future<Map<String, dynamic>> _carica() =>
      context.read<ApiClient>().get('$percorsoEnergia/edifici/interventi').then((r) => r as Map<String, dynamic>);

  static String _n(Object? v) => numeroIt((v as num?)?.round());

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: () => setState(() => _dati = _carica()),
        builder: (context, d) {
          final tema = Theme.of(context);
          final t = d['totale'] as Map<String, dynamic>;
          final f = d['fattori'] as Map<String, dynamic>;
          if (t['numero'] == 0) {
            return Center(
              child: Column(mainAxisSize: MainAxisSize.min, children: [
                const Text('Nessun intervento realizzato in archivio. Importa il foglio dell\'ufficio dalla scheda Interventi.'),
                AvvisoCostruzione(d['in_costruzione']),
              ]),
            );
          }
          final daFare = d['da_realizzare'] as int;
          return ListView(padding: const EdgeInsets.all(16), children: [
            Text(
              '${t['numero']} interventi realizzati: ${_n(t['termico_kwh'])} kWh termici, ${_n(t['elettrico_kwh'])} kWh elettrici, '
              '${_n(t['euro'])} € all\'anno, pari a ${_n(t['tep'])} tep'
              '${(t['idrico_mc'] as num) > 0 ? ', e ${_n(t['idrico_mc'])} m³ di acqua' : ''}.',
              style: tema.textTheme.titleMedium,
            ),
            const SizedBox(height: 4),
            Text(
              'Risparmi stimati, a regime. In tep: ${'${f['termico']}'.replaceAll('.', ',')} per MWh termico e '
              '${'${f['elettrico']}'.replaceAll('.', ',')} per MWh elettrico.'
              '${daFare > 0 ? ' Fuori dal conto $daFare ${daFare == 1 ? 'intervento' : 'interventi'} in corso o programmati.' : ''}',
              style: tema.textTheme.bodySmall,
            ),
            AvvisoCostruzione(d['in_costruzione']),
            const SizedBox(height: 20),
            Text('Per anno di esercizio', style: tema.textTheme.titleSmall),
            _tabella('Anno', [
              for (final a in (d['anni'] as List).cast<Map<String, dynamic>>()) ('${a['anno'] ?? 'Non indicato'}', a, null),
            ]),
            const SizedBox(height: 20),
            Text('Per sede', style: tema.textTheme.titleSmall),
            _tabella('Sede', [
              for (final s in (d['sedi'] as List).cast<Map<String, dynamic>>()) ('${s['sede']}', s, s['sede_id'] as int?),
            ]),
          ]);
        },
      );

  Widget _tabella(String prima, List<(String, Map<String, dynamic>, int?)> righe) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        ScaricaTabella(
          titolo: 'Interventi per ${prima.toLowerCase()}',
          intestazioni: [prima, 'Interventi', 'Termico kWh', 'Elettrico kWh', 'tep', '€ all\'anno'],
          righe: () => [
            for (final (nome, v, _) in righe) [nome, for (final k in ['numero', 'termico_kwh', 'elettrico_kwh', 'tep', 'euro']) v[k]],
          ],
        ),
        SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: TabellaLettura(DataTable(
          headingRowHeight: 36,
          dataRowMinHeight: 28,
          dataRowMaxHeight: 36,
          showCheckboxColumn: false,
          columns: [
            DataColumn(label: Text(prima)),
            for (final c in ['Interventi', 'Termico kWh', 'Elettrico kWh', 'tep', '€ all\'anno'])
              DataColumn(label: Text(c), numeric: true),
          ],
          rows: [
            for (final (nome, v, sede) in righe)
              DataRow(
                onSelectChanged: sede == null || widget.suApri == null ? null : (_) => widget.suApri!(sede),
                cells: [
                  DataCell(Text(nome)),
                  for (final k in ['numero', 'termico_kwh', 'elettrico_kwh', 'tep', 'euro']) DataCell(Text(_n(v[k]))),
                ],
              ),
          ],
        )),
        ),
      ]);
}
