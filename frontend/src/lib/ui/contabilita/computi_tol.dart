import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart' hide numero;
import 'computi_classifica.dart';
import 'computi_controlli.dart';
import 'comune.dart';
import 'lavori_comune.dart';
import 'prezzari_comune.dart';
import 'revisione.dart';

/// TOL di un computo: importo e peso di ogni tipologia, voci da confermare, pesi per la revisione dei prezzi.
class FinestraTol extends StatefulWidget {
  const FinestraTol({super.key, required this.api, required this.computo});

  final ApiClient api;
  final ComputoScelto computo;

  @override
  State<FinestraTol> createState() => _FinestraTolState();
}

class _FinestraTolState extends State<FinestraTol> {
  Dati? _dati;
  Object? _errore;
  bool _semplifica = false;

  Map<String, String> get _query => {if (_semplifica) 'semplifica': '1'};

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final r = await widget.api.get(widget.computo.tol, query: _query) as Dati;
      if (mounted) setState(() => _dati = r);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _usa() async {
    final fatto = await showDialog<bool>(context: context, builder: (_) => FinestraUsaTol(api: widget.api, computo: widget.computo, dati: _dati!));
    if (fatto == true && mounted) mostraMessaggio(context, 'Salvata in Contabilità → Revisione prezzi → Revisione');
  }

  @override
  Widget build(BuildContext context) {
    final d = _dati;
    return FinestraLavori(
      titolo: 'TOL – ${widget.computo.titolo}',
      larghezza: 1200,
      corpo: d == null
          ? Center(child: _errore == null ? const CircularProgressIndicator() : Padding(padding: const EdgeInsets.all(16), child: Text('$_errore')))
          : ElencoClassificazione(
              api: widget.api,
              percorso: widget.computo.tol,
              modello: '${widget.computo.tol}/modello',
              dati: d,
              nome: 'TOL',
              aggiorna: (r) {
                setState(() => _dati = r);
                if (_semplifica) _carica();
              },
              testa: _testa(d['scomposizione'] as Dati),
            ),
    );
  }

  List<Widget> _testa(Dati s) {
    final righe = elencoDi(s['righe']), testi = Theme.of(context).textTheme, contratto = widget.computo.contratto;
    return [
      Text('Dividi l\'importo dei lavori fra le tipologie omogenee (TOL): i pesi servono all\'indice sintetico della revisione dei prezzi. Una proposta conta solo dopo la conferma.',
          style: testi.bodySmall),
      const SizedBox(height: 12),
      Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('Somma dei pesi: ${euro(s['somma_pesi'])}%',
            key: const ValueKey('somma-pesi'), style: testi.titleMedium?.copyWith(color: s['completa'] == true ? Colors.green.shade700 : Theme.of(context).colorScheme.error)),
        FilterChip(
          key: const ValueKey('semplifica'),
          label: const Text('Escludi le TOL sotto il 4%'),
          tooltip: 'Si può solo con la tabella B dell\'allegato II.2-bis',
          selected: _semplifica,
          onSelected: (v) {
            setState(() => _semplifica = v);
            _carica();
          },
        ),
        MenuStampa(api: widget.api, percorso: '${widget.computo.tol}/documento', nome: 'scomposizione_tol', testo: 'Scomposizione', query: _query),
        if (contratto != null)
          AzioneModifica(
            child: FilledButton.tonalIcon(
              key: const ValueKey('usa-in-revisione'),
              onPressed: righe.isEmpty ? null : _usa,
              icon: const Icon(Icons.trending_up),
              label: const Text('Usa in Revisione prezzi'),
            ),
          ),
        ScaricaTabella.mappe(titolo: 'Scomposizione per TOL', elenco: righe, colonne: {
          'TOL': 'tol', 'Tipologia': 'nome', 'Importo €': (x) => num.tryParse('${x['importo']}'), 'Peso %': (x) => num.tryParse('${x['peso']}'), //
        }),
      ]),
      const SizedBox(height: 8),
      if (righe.isEmpty) const Text('Nessuna voce confermata: guarda le proposte qui sotto e confermale.'),
      if (righe.isNotEmpty)
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: TabellaLettura(DataTable(
            columns: const [DataColumn(label: Text('Tipologia')), DataColumn(label: Text('Importo €'), numeric: true), DataColumn(label: Text('Peso %'), numeric: true)],
            rows: [
              for (final x in righe)
                DataRow(cells: [
                  DataCell(Text('${x['nome']}${x['esclusa'] == true ? ' (esclusa)' : ''}')),
                  DataCell(Text(euro(x['importo']))),
                  DataCell(Text(euro(x['peso']))),
                ]),
              DataRow(cells: [const DataCell(Text('Totale dei lavori')), DataCell(Text(euro(s['totale']))), DataCell(Text(euro(s['somma_pesi'])))]),
            ],
          )),
        ),
      Avvisi((s['avvisi'] as List?) ?? const []),
    ];
  }
}

/// Dai pesi del computo a una revisione già compilata: mesi degli indici e, per la tabella C, il SAL.
class FinestraUsaTol extends StatefulWidget {
  const FinestraUsaTol({super.key, required this.api, required this.computo, required this.dati});

  final ApiClient api;
  final ComputoScelto computo;
  final Dati dati;

  @override
  State<FinestraUsaTol> createState() => _FinestraUsaTolState();
}

class _FinestraUsaTolState extends State<FinestraUsaTol> {
  String? _sal, _base, _dal, _al;
  bool _semplifica = false, _lavoro = false;
  Dati? _esito;
  Object? _errore;
  int _giro = 0;

  @override
  void initState() {
    super.initState();
    _calcola();
  }

  Future<void> _calcola() async {
    final giro = ++_giro;
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await widget.api.get('${widget.computo.tol}/pesi',
          query: {'sal_id': ?_sal, 'base': ?_base, 'dal': ?_dal, 'al': ?_al, if (_semplifica && _sal == null) 'semplifica': '1'}) as Dati;
      if (mounted && giro == _giro) setState(() => _esito = r);
    } catch (e) {
      if (mounted && giro == _giro) {
        setState(() {
          _errore = e;
          _esito = null;
        });
      }
    } finally {
      if (mounted && giro == _giro) setState(() => _lavoro = false);
    }
  }

  void _cambia(VoidCallback f) {
    f();
    _calcola();
  }

  Future<void> _apri() async {
    final r = _esito!, sal = r['sal'] as Dati?;
    final fatto = await showDialog<bool>(
      context: context,
      builder: (_) => FinestraRevisione(api: widget.api, contrattoId: widget.computo.contratto!, revisione: {
        'titolo': sal == null ? 'Revisione dei prezzi' : 'Revisione dei prezzi, SAL n. ${sal['numero']}', //
        'sal_numero': sal?['numero'] ?? '',
        'dati': {'metodo': r['metodo'], 'importo_periodo': sal?['importo_periodo'], 'indici': r['indici']}, //
      }),
    );
    if (fatto == true && mounted) Navigator.pop(context, true);
  }

  static String _it(String m) => '${m.substring(5)}/${m.substring(0, 4)}';

  Widget _mese(String nome, String? valore, ValueChanged<String?> cambia) => Tendina<String?>(
      nome, valore, {for (final m in (widget.dati['mesi'] as List).cast<String>()) m: _it(m)}, (v) => _cambia(() => cambia(v)), larghezza: 190);

  @override
  Widget build(BuildContext context) {
    final r = _esito, sal = r?['sal'] as Dati?, testi = Theme.of(context).textTheme;
    final indici = elencoDi(r?['indici']), sintetico = elencoDi(r?['sintetico']);
    return FinestraLavori(
      titolo: 'Usa in Revisione prezzi',
      corpo: ListView(padding: const EdgeInsets.all(16), children: [
        const Text('Scegli il mese di aggiudicazione, i mesi del periodo e, se il contratto usa la tabella C, il SAL: AURA prepara gli indici con i loro pesi e tu completi la revisione.'),
        const SizedBox(height: 12),
        Wrap(spacing: 12, runSpacing: 12, children: [
          Tendina<String?>(
              'Pesi',
              _sal,
              {null: 'Solo del progetto (tabella B)', for (final s in elencoDi(widget.dati['sal'])) '${s['id']}': 'Progetto e SAL n. ${s['numero']} (tabella C)'},
              (v) => _cambia(() => _sal = v),
              larghezza: 340),
          _mese('Mese di aggiudicazione', _base, (v) => _base = v),
          _mese('Periodo dal', _dal, (v) => _dal = v),
          _mese('Periodo al', _al, (v) => _al = v),
          if (_sal == null)
            FilterChip(label: const Text('Escludi le TOL sotto il 4%'), selected: _semplifica, onSelected: (v) => _cambia(() => _semplifica = v)),
        ]),
        if (_lavoro) const Padding(padding: EdgeInsets.only(top: 12), child: LinearProgressIndicator()),
        if (_errore != null) Padding(padding: const EdgeInsets.only(top: 12), child: Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error))),
        const SizedBox(height: 12),
        if (r != null) Avvisi((r['problemi'] as List?) ?? const []),
        if (sal != null)
          Text('SAL n. ${sal['numero']}${sal['precedente'] == null ? '' : ', tolto il n. ${sal['precedente']}'}: ${euro(sal['totale'])} € lordi di lavorazioni; '
              'importo del periodo ${euro(sal['importo_periodo'])} €'),
        if (indici.isNotEmpty) ...[
          const SizedBox(height: 12),
          ScaricaTabella.mappe(titolo: 'Indici e pesi per la revisione', elenco: indici, colonne: {
            'Tipologia': 'nome', 'Peso %': (x) => num.tryParse('${x['peso']}'), 'Peso nel SAL %': (x) => num.tryParse('${x['peso_sal']}'), 'Base': (x) => num.tryParse('${x['base']}'),
            'Periodo': (x) => (x['periodo'] as List).join('; '), //
          }),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: TabellaLettura(DataTable(
              columns: [
                const DataColumn(label: Text('Tipologia')),
                const DataColumn(label: Text('Peso %'), numeric: true),
                if (sal != null) const DataColumn(label: Text('Nel SAL %'), numeric: true),
                const DataColumn(label: Text('Base'), numeric: true),
                const DataColumn(label: Text('Periodo')),
              ],
              rows: [
                for (final x in indici)
                  DataRow(cells: [
                    DataCell(Text('${x['nome']}')),
                    DataCell(Text(euro(x['peso']))),
                    if (sal != null) DataCell(Text(euro(x['peso_sal']))),
                    DataCell(Text(numero(x['base']))),
                    DataCell(Text([for (final p in x['periodo'] as List) p == null ? 'manca' : numero(p)].join('; '))),
                  ]),
              ],
            )),
          ),
        ],
        if (sintetico.isNotEmpty) ...[
          const SizedBox(height: 16),
          Text('Indice sintetico del progetto, ${_it('${sintetico.first['mese']}')} = 100', style: testi.titleSmall),
          Text([for (final m in sintetico) '${_it('${m['mese']}')}: ${euro(m['indice'], decimali: 3)}'].join('  ·  '), key: const ValueKey('sintetico')),
        ],
      ]),
      azioni: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(key: const ValueKey('apri-revisione'), onPressed: r?['pronti'] == true && !_lavoro ? _apri : null, child: const Text('Apri la revisione')),
      ],
    );
  }
}
