import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../contabilita/comune.dart';
import '../contabilita/prezzari_comune.dart';
import '../contabilita/revisione.dart';
import 'adeguamento.dart';
import 'file_lavori.dart';
import 'indici_tol.dart';

/// Revisione prezzi, la stessa scheda in Procedimento e in Contabilità: adeguamento straordinario (L. 199/2025), revisione (art. 60 D.Lgs. 36/2023), indici TOL e la
/// guida su quale dei due si applica.
class PrezziPagina extends StatefulWidget {
  const PrezziPagina({super.key});

  @override
  State<PrezziPagina> createState() => _PrezziPaginaState();
}

class _PrezziPaginaState extends State<PrezziPagina> with SingleTickerProviderStateMixin {
  static const _schede = [
    Scheda(Icon(Icons.trending_up), 'Adeguamento', suggerimento: 'Lavori con offerte entro il 30/6/2023: le lavorazioni dal 2026 ai prezzi del prezzario regionale'),
    Scheda(Icon(Icons.show_chart), 'Revisione', suggerimento: 'Contratti con il D.Lgs. 36/2023: il SAL revisionale dagli indici ISTAT'),
    Scheda(Icon(Icons.table_chart_outlined), 'Indici TOL', suggerimento: 'Gli indici ISTAT delle lavorazioni, mese per mese'),
    Scheda(Icon(Icons.rule_outlined), 'Quale si applica', suggerimento: 'Dalle date della gara, la regola valida nel 2026'),
  ];
  late final _controllo = TabController(length: _schede.length, vsync: this, animationDuration: Duration.zero);

  @override
  void dispose() {
    _controllo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Column(children: [
        BarraSchede(controller: _controllo, schede: _schede),
        Expanded(
          child: TabBarView(controller: _controllo, physics: const NeverScrollableScrollPhysics(), children: const [
            AdeguamentoPagina(),
            RevisionePagina(),
            IndiciTol(),
            QualeRegola(),
          ]),
        ),
      ]);
}

/// Quale istituto si applica, dalle date.
class QualeRegola extends StatefulWidget {
  const QualeRegola({super.key});

  @override
  State<QualeRegola> createState() => _QualeRegolaState();
}

class _QualeRegolaState extends State<QualeRegola> {
  DateTime? _offerte, _avvio;
  bool _lavori = true;
  Dati? _esito;
  Object? _errore;

  Future<void> _chiedi() async {
    try {
      final r = await context.read<ApiClient>().get('$basePrezzi/regole',
          query: {'lavori': _lavori ? '1' : '0', if (_offerte != null) 'offerte': isoData(_offerte!), if (_avvio != null) 'avvio': isoData(_avvio!)}) as Dati;
      if (mounted) {
        setState(() {
          _esito = r;
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Widget _data(String etichetta, DateTime? valore, void Function(DateTime) cambia) => OutlinedButton.icon(
        icon: const Icon(Icons.event_outlined),
        label: Text('$etichetta: ${valore == null ? 'scegli' : giorno(isoData(valore))}'),
        onPressed: () async {
          final d = await scegliData(context, valore);
          if (d == null || !mounted) return;
          setState(() => cambia(d));
          await _chiedi();
        },
      );

  @override
  Widget build(BuildContext context) {
    final testi = Theme.of(context).textTheme;
    final a = _esito?['adeguamento'] as Dati?, r = _esito?['revisione'] as Dati?;
    Widget riquadro(String titolo, String testo) => Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Text(titolo, style: testi.titleMedium), const SizedBox(height: 6), Text(testo)]),
          ),
        );
    return ListView(padding: const EdgeInsets.all(16), children: [
      Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        SegmentedButton<bool>(
          segments: const [ButtonSegment(value: true, label: Text('Lavori')), ButtonSegment(value: false, label: Text('Servizi e forniture'))],
          selected: {_lavori},
          onSelectionChanged: (v) {
            setState(() => _lavori = v.first);
            _chiedi();
          },
        ),
        _data('Termine delle offerte', _offerte, (d) => _offerte = d),
        _data('Avvio della procedura', _avvio, (d) => _avvio = d),
      ]),
      const SizedBox(height: 12),
      if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
      if (a != null) riquadro(a['si_applica'] == true ? 'Adeguamento: si applica' : 'Adeguamento: non si applica', '${a['testo']}'),
      if (r != null) riquadro('Revisione', '${r['testo']}'),
      riquadro(
          'Adeguamento straordinario',
          'Legge 199/2025, art. 1, commi 490-494, e circolare MIT 22107 del 4/11/2026.\n'
              '• Lavori e accordi quadro aggiudicati con le regole precedenti al D.Lgs. 36/2023, con offerte entro il 30/6/2023; lavorazioni dal 1/1/2026 alla fine dei lavori.\n'
              '• Si confrontano le stesse lavorazioni ai prezzi di contratto e al prezzario regionale vigente, al netto del ribasso. Negli accordi quadro contano i prezzi del contratto applicativo.\n'
              '• Si riconosce il 90% del saldo positivo per offerte entro il 31/12/2021, l\'80% dal 1/1/2022 al 30/6/2023.\n'
              '• Le voci in calo entrano nel saldo, ma un saldo negativo vale zero: il corrispettivo di contratto non si riduce.\n'
              '• Si applica d\'ufficio, senza istanza dell\'impresa. Risorse: imprevisti fino al 70%, altre somme a disposizione, ribassi d\'asta; reintegro quando ne è impegnato l\'80%.'),
      riquadro(
          'Revisione dei prezzi',
          'D.Lgs. 36/2023, art. 60 e allegato II.2-bis.\n'
              '• Lavori: oltre il 3% di variazione dell\'indice sintetico si riconosce il 90% della parte eccedente, in aumento o in diminuzione. Servizi e forniture di durata: oltre il 5%, l\'80% della parte eccedente.\n'
              '• L\'indice sintetico è la media delle TOL del progetto, ognuna pari a 100 nel mese di aggiudicazione.\n'
              '• La tabella B vale se i documenti di gara non dicono altro. La tabella C usa i pesi delle TOL di ogni SAL e va prevista e motivata nella gara.\n'
              '• Gli indici TOL sono obbligatori per le procedure avviate dal 27/4/2026; prima si usano solo per accordo, nei limiti del quadro economico.\n'
              '• La clausola del contratto prevale sui valori proposti da AURA.'),
      Text('Regole lette il 23/12/2026. I contratti RFI e ANAS e le lavorazioni prima del 2026 seguono regole diverse, che AURA non calcola.', style: testi.bodySmall),
    ]);
  }
}
