import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart' hide numero;
import 'computi_controlli.dart';
import 'computi_prezzi.dart';
import 'comune.dart';
import 'lavori_comune.dart';
import 'prezzari_comune.dart';

/// Un computo ai prezzi di un altro prezzario: anteprima voce per voce, poi una bozza nuova. L'originale non cambia.
class FinestraCambio extends StatefulWidget {
  const FinestraCambio({super.key, required this.api, required this.computo});

  final ApiClient api;
  final ComputoScelto computo;

  @override
  State<FinestraCambio> createState() => _FinestraCambioState();
}

class _FinestraCambioState extends State<FinestraCambio> {
  Dati? _prezzari, _piano;
  String? _scelto, _filtro;
  int _soglia = 75;  // per cento
  Object? _errore;
  bool _lavoro = true, _daRifare = false;

  /// {chiave dell'articolo: id della voce, 0 = resta il prezzo vecchio}.
  final Map<String, int> _scelte = {};

  @override
  void initState() {
    super.initState();
    widget.api.get('${widget.computo.verifiche}/prezzari').then((r) {
      if (mounted) {
        setState(() {
          _prezzari = r as Dati;
          _lavoro = false;
        });
      }
    }, onError: (Object e) {
      if (mounted) {
        setState(() {
          _errore = e;
          _lavoro = false;
        });
      }
    });
  }

  Dati get _corpo => {'prezzario_id': _scelto, 'scelte': _scelte, 'soglia': _soglia / 100, 'versione': _piano?['versione']};

  Future<void> _anteprima() async {
    final id = _scelto;
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await widget.api.post('${widget.computo.verifiche}/cambio', _corpo) as Dati;
      if (mounted && id == _scelto) {
        setState(() {
          _piano = r;
          _daRifare = false;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  void _decidi(Dati r, int? voce) => setState(() {
        voce == null ? _scelte.remove('${r['chiave']}') : _scelte['${r['chiave']}'] = voce;
        _daRifare = true;
      });

  /// Solo le proposte con la stessa unità di misura: le altre si guardano una per una.
  void _accetta(List<Dati> righe) {
    for (final r in righe) {
      final c = elencoDi(r['candidati']).firstOrNull;
      if (r['stato'] == 'da_decidere' && c?['um_uguale'] == true) _scelte.putIfAbsent('${r['chiave']}', () => c!['id'] as int);
    }
    _daRifare = true;
    _anteprima();
  }

  Future<void> _crea() async {
    final titolo = TextEditingController(text: '${widget.computo.titolo} (${(_piano!['prezzario'] as Map)['nome']})');
    final t = await showDialog<String>(
      context: context,
      builder: (c) => LiberaAllaFine(
        [titolo],
        child: AlertDialog(
          title: const Text('Crea il computo nuovo'),
          content: SizedBox(
            width: 420,
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
              TextField(key: const ValueKey('cambio-titolo'), controller: titolo, maxLength: 255, decoration: const InputDecoration(labelText: 'Titolo')),
              const Text('Il computo di partenza resta com\'è. Il nuovo va fra i computi in preparazione, con le voci da controllare segnate.'),
            ]),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c), child: const Text('Annulla')),
            FilledButton(key: const ValueKey('cambio-ok'), onPressed: () => Navigator.pop(c, titolo.text.trim()), child: const Text('Crea')),
          ],
        ),
      ),
    );
    if (t == null || t.isEmpty || !mounted) return;
    setState(() => _lavoro = true);
    try {
      final r = await widget.api.post('${widget.computo.verifiche}/cambio/crea', {..._corpo, 'titolo': t, 'totale_atteso': _piano!['totale_nuovo']}) as Dati;
      if (!mounted) return;
      final n = r['da_verificare'];
      mostraMessaggio(context, '«${r['titolo']}» è fra i computi in preparazione${n == 0 ? '' : ', con $n voci da verificare'}');
      Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        setState(() => _lavoro = false);
        mostraErrore(context, e);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = _piano, testi = Theme.of(context).textTheme;
    final tutte = elencoDi(p?['righe']), righe = [for (final r in tutte) if (_filtro == null || r['stato'] == _filtro) r];
    final stati = (p?['stati'] as Map?)?.cast<String, String>() ?? const {}, conta = (p?['conteggi'] as Map?) ?? const {};
    final accettabili = tutte.where((r) => r['stato'] == 'da_decidere' && elencoDi(r['candidati']).firstOrNull?['um_uguale'] == true && !_scelte.containsKey(r['chiave'])).length;
    final altri = elencoDi(_prezzari?['prezzari']).where((x) => x['id'] != _prezzari?['del_computo']);
    return FinestraLavori(
      titolo: 'Passa a un altro prezzario – ${widget.computo.titolo}',
      larghezza: 1200,
      corpo: CustomScrollView(slivers: [
        SliverPadding(
          padding: const EdgeInsets.all(16),
          sliver: SliverList.list(children: [
            Text('Stesse quantità e misure, prezzi dell\'edizione scelta. Da sole cambiano solo le voci con lo stesso codice, la stessa unità e la stessa lavorazione: il resto lo decidi tu.',
                style: testi.bodySmall),
            const SizedBox(height: 12),
            if (_prezzari != null && altri.isEmpty) const Text('Non c\'è un altro prezzario: importalo in Contabilità → Prezzari.'),
            if (_prezzari != null && altri.isNotEmpty)
              Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
                SceltaDelComputo(
                  elenco: _prezzari!,
                  valore: _scelto,
                  escludi: _prezzari!['del_computo'] as String?,
                  cambia: (v) {
                    if (v == null || v == _scelto) return;
                    _scelto = v;
                    _scelte.clear();
                    _filtro = null;
                    _anteprima();
                  },
                ),
                Tendina<int>('Somiglianza minima delle proposte', _soglia, const {60: '60%', 75: '75%', 90: '90%'}, (v) {
                  _soglia = v ?? _soglia;
                  if (_scelto != null) _anteprima();
                }),
                if (p != null)
                  ScaricaTabella.mappe(titolo: 'Passaggio di prezzario', elenco: righe, colonne: {
                    'Codice': 'codice', 'Descrizione': 'descrizione', 'U.M.': 'um', 'Prezzo vecchio': (r) => num.tryParse('${r['prezzo']}'), 'Esito': (r) => stati[r['stato']], //
                    'Codice nuovo': (r) => (r['nuova'] as Map?)?['codice'], 'Prezzo nuovo': (r) => num.tryParse('${(r['nuova'] as Map?)?['prezzo']}'), //
                    'Importo prima €': (r) => num.tryParse('${r['importo']}'), 'Importo dopo €': (r) => num.tryParse('${r['importo_nuovo']}'), //
                    'Differenza €': (r) => num.tryParse('${r['differenza']}'), 'Motivo': 'motivo',
                  }),
              ]),
            if (_lavoro) const Padding(padding: EdgeInsets.only(top: 12), child: LinearProgressIndicator()),
            if (_errore != null) Padding(padding: const EdgeInsets.only(top: 12), child: Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error))),
            if (p == null && _scelto == null && altri.isNotEmpty) const Padding(padding: EdgeInsets.only(top: 12), child: Text('Scegli il prezzario: vedi prima e dopo, voce per voce.')),
            if (p != null) ...[
              AvvisoValidita(p['prezzario'] as Dati?),
              const SizedBox(height: 12),
              Text('${euro(p['totale'])} €  →  ${euro(p['totale_nuovo'])} €', key: const ValueKey('cambio-totali'), style: testi.headlineSmall),
              Text('Differenza ${euro(p['differenza'])} €${_daRifare ? ' (scelte da ricalcolare)' : ''}'),
              Avvisi((p['avvisi'] as List?) ?? const []),
              if (elencoDi(p['categorie']).length > 1) ...[
                const SizedBox(height: 8),
                SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: TabellaLettura(DataTable(
                    columns: const [
                      DataColumn(label: Text('Categoria')),
                      DataColumn(label: Text('Prima €'), numeric: true),
                      DataColumn(label: Text('Dopo €'), numeric: true),
                      DataColumn(label: Text('Differenza €'), numeric: true),
                    ],
                    rows: [
                      for (final c in elencoDi(p['categorie']))
                        DataRow(cells: [
                          DataCell(Text('${c['nome']}'.isEmpty ? 'Senza categoria' : '${c['nome']}')),
                          for (final k in const ['prima', 'dopo', 'differenza']) DataCell(Text(euro(c[k]))),
                        ]),
                    ],
                  )),
                ),
              ],
              const SizedBox(height: 12),
              Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                ChoiceChip(label: const Text('Tutte'), selected: _filtro == null, onSelected: (_) => setState(() => _filtro = null)),
                for (final s in stati.entries)
                  ChoiceChip(label: Text('${s.value} (${conta[s.key] ?? 0})'), selected: _filtro == s.key, onSelected: (_) => setState(() => _filtro = s.key)),
                if (accettabili > 0)
                  OutlinedButton.icon(
                      key: const ValueKey('accetta-proposte'),
                      onPressed: _lavoro ? null : () => _accetta(tutte),
                      icon: const Icon(Icons.done_all),
                      label: Text('Accetta $accettabili proposte con la stessa unità')),
              ]),
            ],
          ]),
        ),
        SliverPadding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
          sliver: SliverList.builder(itemCount: righe.length, itemBuilder: (_, i) => _riga(righe[i], stati)),
        ),
      ]),
      azioni: [
        if (p != null) ...[
          OutlinedButton(key: const ValueKey('ricalcola'), onPressed: _daRifare && !_lavoro ? _anteprima : null, child: const Text('Ricalcola')),
          AzioneModifica(child: FilledButton(key: const ValueKey('cambio-crea'), onPressed: _daRifare || _lavoro ? null : _crea, child: const Text('Crea il computo nuovo'))),
        ],
      ],
    );
  }

  Widget _riga(Dati r, Map<String, String> stati) {
    final nuova = r['nuova'] as Dati?, applicata = r['stato'] == 'applicata', candidati = elencoDi(r['candidati']);
    final chiave = '${r['chiave']}', scelta = _scelte[chiave];
    return ListTile(
      contentPadding: EdgeInsets.zero,
      leading: Icon(applicata ? Icons.check_circle_outlined : r['stato'] == 'da_decidere' ? Icons.help_outline : Icons.history,
          color: applicata ? Colors.green.shade700 : Theme.of(context).colorScheme.outline, semanticLabel: stati[r['stato']]),
      title: Text('${'${r['codice']}'.isEmpty ? 'senza codice' : r['codice']} – ${r['descrizione']}', maxLines: 2, overflow: TextOverflow.ellipsis),
      subtitle: Text([
        '${prezzo(r['prezzo'])} €/${r['um']}',
        if (nuova != null) '${applicata ? '→' : 'proposta'} ${nuova['codice']} ${prezzo(nuova['prezzo'])} €/${nuova['um'] ?? '–'}',
        '${euro(r['importo'])} € → ${euro(r['importo_nuovo'])} €',
        if ('${r['motivo']}'.isNotEmpty) '${r['motivo']}',
        if (scelta != null) scelta == 0 ? 'hai scelto il prezzo vecchio' : 'hai scelto una voce',
      ].join(' · ')),
      trailing: PopupMenuButton<int>(
        key: ValueKey('scegli-$chiave'),
        tooltip: 'Scegli il prezzo',
        onSelected: (v) => _decidi(r, v < 0 ? null : v),
        itemBuilder: (_) => [
          for (final c in candidati)
            PopupMenuItem(
              value: c['id'] as int,
              child: Text('${c['codice']} – ${c['descrizione']} (${prezzo(c['prezzo'])} €/${c['um'] ?? '–'}, ${c['somiglianza']}%${c['um_uguale'] == true ? '' : ', unità diversa'})',
                  maxLines: 3, overflow: TextOverflow.ellipsis),
            ),
          const PopupMenuItem(value: 0, child: Text('Resta il prezzo vecchio')),
          if (scelta != null) const PopupMenuItem(value: -1, child: Text('Togli la mia scelta')),
        ],
      ),
    );
  }
}
