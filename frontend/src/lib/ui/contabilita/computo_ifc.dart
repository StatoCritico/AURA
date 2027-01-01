import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../bim/codici_cerca.dart' show apriNelBim;
import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart' hide numero;
import 'comune.dart';
import 'computo_confronto.dart';
import 'computo_regola.dart';
import 'lavori_comune.dart';
import 'prezzari_comune.dart';

/// L'utente può leggere i modelli: serve per misurare e per aprire gli elementi.
bool vedeModelli(BuildContext context) => vedeScheda(context, 'bim', 'Esplora') || vedeScheda(context, 'bim', 'Visualizzatore');

/// Apre nel visualizzatore gli elementi [guid] di una versione, chiudendo le finestre aperte sopra la pagina.
Future<void> vediNelModello(BuildContext context, ApiClient api, String versione, Iterable<String> guid) async {
  try {
    final r = await api.post('$baseComputiIfc/elementi', {'versione': versione, 'guid': [...guid]}) as Dati;
    if (!context.mounted) return;
    Navigator.of(context, rootNavigator: true).popUntil((r) => r.isFirst);
    apriNelBim(r['sede'] as Dati, elencoDi(r['modelli']), elencoDi(r['elementi']));
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
  }
}

/// Quantità dal modello IFC: modello, regole, anteprima, applicazione; con una versione nuova, che cosa cambia. Restituisce il computo
/// aggiornato, o null se non è cambiato.
class FinestraComputoIfc extends StatefulWidget {
  const FinestraComputoIfc({super.key, required this.api, required this.bozza, this.soloLettura = false});

  final ApiClient api;
  final Dati bozza;
  final bool soloLettura;

  @override
  State<FinestraComputoIfc> createState() => _FinestraComputoIfcState();
}

class _FinestraComputoIfcState extends State<FinestraComputoIfc> {
  List<Dati>? _modelli;
  Dati _liste = const {};
  Dati? _campi, _anteprima;
  String? _modello, _versione;
  final Set<String> _scelte = {};
  Object? _errore;
  bool _lavoro = false;

  List<Dati> get _regole => elencoDi(_liste['regole']);
  Dati? get _m => _modelli?.where((m) => m['id'] == _modello).firstOrNull;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _fai(Future<void> Function() cosa) async {
    setState(() => _lavoro = true);
    try {
      await cosa();
      _errore = null;
    } catch (e) {
      _errore = e;
    }
    if (mounted) setState(() => _lavoro = false);
  }

  Future<void> _carica() => _fai(() async {
        final m = await widget.api.get('$baseComputiIfc/modelli', query: {'bozza_id': '${widget.bozza['id']}'}) as Dati;
        _liste = await widget.api.get('$baseComputiIfc/regole') as Dati;
        _modelli = elencoDi(m['modelli']);
        final primo = _modelli!.where((x) => (x['righe'] as num) > 0 || x['del_contratto'] == true).firstOrNull;
        if (primo != null) await _scegli('${primo['id']}');
      });

  Future<void> _scegli(String modello, [String? versione]) async {
    _modello = modello;
    _versione = versione ?? '${elencoDi(_m!['versioni']).first['id']}';
    _campi = _anteprima = null;
    _campi = await widget.api.get('$baseComputiIfc/campi', query: {'versione': _versione!}) as Dati;
  }

  Dati _corpo({Iterable<String>? regole, Dati? altro}) => {'bozza_id': widget.bozza['id'], 'versione': _versione, 'regole': [...?regole], ...?altro};

  Future<Dati> _chiediAnteprima([String coda = '']) async =>
      await widget.api.post('$baseComputiIfc/anteprima$coda', _corpo(regole: _scelte)) as Dati;

  Future<void> _apriRegola([Dati? r]) async {
    final x = await showDialog<Dati>(
      context: context,
      builder: (_) => FinestraRegola(api: widget.api, prezzarioId: r == null ? '${widget.bozza['prezzario_id']}' : null, campi: _campi ?? const {}, liste: _liste, regola: r),
    );
    if (x == null || !mounted) return;
    await _fai(() async {
      _liste = await widget.api.get('$baseComputiIfc/regole') as Dati;
      _anteprima = null;
      _scelte.add('${x['id']}');
    });
  }

  Future<void> _eliminaRegola(Dati r) async {
    if (!await conferma(context, 'Elimina la regola', '«${r['nome']}» non si potrà più usare nei computi nuovi. Le misure già inserite restano.')) return;
    await _fai(() async {
      await widget.api.delete('$baseComputiIfc/regole/${r['id']}');
      _liste = await widget.api.get('$baseComputiIfc/regole') as Dati;
      _scelte.remove('${r['id']}');
      _anteprima = null;
    });
  }

  Future<void> _applica() async {
    setState(() => _lavoro = true);
    try {
      final r = await widget.api.post('$baseComputiIfc/applica', _corpo(regole: _scelte, altro: {'versione_bozza': widget.bozza['versione']})) as Dati;
      if (mounted) Navigator.pop(context, r);
    } catch (e) {
      if (mounted) {
        setState(() => _lavoro = false);
        mostraErrore(context, e);
      }
    }
  }

  Future<void> _aggiorna() async {
    Dati? c;
    await _fai(() async => c = await widget.api.post('$baseComputiIfc/confronto', _corpo()) as Dati);
    if (c == null || !mounted) return;
    final r = await showDialog<Dati>(
      context: context,
      builder: (_) => FinestraConfrontoOrigini(
        titolo: 'Aggiorna con ${_m!['titolo']}, versione ${c!['numero']}',
        confronto: c!,
        soloLettura: widget.soloLettura,
        tutte: () async => await widget.api.post('$baseComputiIfc/confronto?righe=tutte', _corpo()) as Dati,
        applica: () async => await widget.api.post('$baseComputiIfc/aggiorna', _corpo(altro: {'versione_bozza': c!['versione_bozza'], 'firma': c!['firma']})) as Dati,
      ),
    );
    if (r != null && mounted) Navigator.pop(context, r);
  }

  @override
  Widget build(BuildContext context) {
    final testi = Theme.of(context).textTheme, m = _m, a = _anteprima;
    final bloccate = elencoDi(a?['regole']).where((r) => r['blocco'] != null || r['gia_nel_computo'] == true || (r['elementi'] as num) == 0).isNotEmpty;
    return FinestraLavori(
      titolo: 'Quantità dal modello IFC',
      larghezza: 1100,
      corpo: ListView(padding: const EdgeInsets.all(16), children: [
        const Text('Scegli il modello e le regole: AURA legge le quantità scritte nel modello e mostra che cosa entra nel computo, prima di salvarlo.'),
        if (_lavoro) const Padding(padding: EdgeInsets.only(top: 8), child: LinearProgressIndicator()),
        if (_errore != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error))),
        const SizedBox(height: 16),
        if (_modelli?.isEmpty ?? false)
          const Text('Non ci sono modelli BIM pronti: si caricano in BIM → Modelli.')
        else if (_modelli != null)
          Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
            Tendina<String?>('Modello', _modello, {
              for (final x in _modelli!) '${x['id']}': [if (x['sede'] != null) x['sede'], x['titolo'], if ((x['righe'] as num) > 0) '(già usato)' else if (x['del_contratto'] == true) '(del contratto)'].join(' '),
            }, (v) => _fai(() => _scegli(v!)), larghezza: 420),
            if (m != null)
              Tendina<String?>('Versione', _versione, {
                for (final v in elencoDi(m['versioni'])) '${v['id']}': 'Versione ${v['numero']} · ${numero(v['elementi'])} elementi',
              }, (v) => _fai(() => _scegli('${m['id']}', v)), larghezza: 260),
          ]),
        if (m != null && (m['righe'] as num) > 0) ...[
          const SizedBox(height: 12),
          Card(
            child: ListTile(
              leading: const Icon(Icons.sync),
              title: Text('Il computo ha ${m['righe']} righe di questo modello (versione ${(m['versioni_usate'] as List).join(', ')})'),
              subtitle: const Text('Con la versione scelta qui sopra si vede che cosa cambia. Le righe corrette a mano non si toccano.'),
              trailing: FilledButton.tonal(key: const ValueKey('ifc-aggiorna'), onPressed: _lavoro || _versione == null ? null : _aggiorna, child: const Text('Aggiorna')),
            ),
          ),
        ],
        if (m != null) ...[
          const SizedBox(height: 16),
          Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            Text('Regole', style: testi.titleMedium),
            ScaricaTabella.mappe(titolo: 'Regole dei computi dal modello', elenco: _regole, colonne: {
              'Nome': 'nome', 'Voce': 'voce_codice', 'U.M.': 'voce_um', 'Categoria': 'categoria', 'Condizioni': _condizioni, 'Quantità': _misura, 'Righe': 'raggruppa',
            }),
            if (!widget.soloLettura)
              OutlinedButton.icon(key: const ValueKey('nuova-regola'), onPressed: _lavoro || _campi == null ? null : _apriRegola, icon: const Icon(Icons.add), label: const Text('Nuova regola')),
          ]),
          if (_regole.isEmpty) const Padding(padding: EdgeInsets.only(top: 8), child: Text('Nessuna regola: la prima si scrive in un minuto. Per esempio: classe IFCWALL, quantità NetSideArea, la voce della parete.')),
          for (final r in _regole)
            CheckboxListTile(
              key: ValueKey('regola-${r['id']}'),
              controlAffinity: ListTileControlAffinity.leading,
              value: _scelte.contains(r['id']),
              onChanged: (v) => setState(() {
                v == true ? _scelte.add('${r['id']}') : _scelte.remove(r['id']);
                _anteprima = null;
              }),
              title: Text('${r['nome']}'),
              subtitle: Text('${_condizioni(r)} · ${_misura(r)} → ${r['voce_codice']} (${r['voce_um'] ?? '–'})'),
              secondary: widget.soloLettura
                  ? null
                  : PopupMenuButton<String>(
                      tooltip: 'Altre azioni',
                      onSelected: (x) => x == 'modifica' ? _apriRegola(r) : _eliminaRegola(r),
                      itemBuilder: (_) => const [PopupMenuItem(value: 'modifica', child: Text('Modifica')), PopupMenuItem(value: 'elimina', child: Text('Elimina'))],
                    ),
            ),
        ],
        if (a != null) ..._esito(a),
      ]),
      azioni: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi')),
        OutlinedButton(
          key: const ValueKey('ifc-anteprima'),
          onPressed: _lavoro || _versione == null || _scelte.isEmpty ? null : () => _fai(() async => _anteprima = await _chiediAnteprima()),
          child: const Text('Anteprima'),
        ),
        if (!widget.soloLettura) FilledButton(key: const ValueKey('ifc-applica'), onPressed: a == null || bloccate || _lavoro ? null : _applica, child: const Text('Metti nel computo')),
      ],
    );
  }

  static String _condizioni(Map r) => [
        for (final f in elencoDi(r['filtri'])) '${'${f['campo']}'.replaceFirst('pset.', '').replaceFirst('quantita.', '')} ${f['op']} ${f['valore'] ?? ''}'.trim(),
      ].join(r['modo'] == 'uno' ? ' oppure ' : ', ');

  static String _misura(Map r) {
    final m = (r['misura'] as Map?) ?? const {};
    return [
      m['tipo'] == 'conteggio' ? 'numero di elementi' : '${m['campo']}',
      if (m['fattore'] != null) '× ${m['fattore']} ${m['fattore_um'] ?? ''}'.trim(),
      if (m['percentuale'] != null) 'al ${m['percentuale']}%',
      if (m['detrazione'] == true) 'in detrazione',
    ].join(' ');
  }

  List<Widget> _esito(Dati a) {
    final testi = Theme.of(context).textTheme, regole = elencoDi(a['regole']), copertura = elencoDi(a['copertura']);
    // delle regole si mostrano i primi elementi: chi scarica li ha tutti
    Iterable<Dati> senza(Dati x) => [for (final r in elencoDi(x['regole'])) for (final e in elencoDi(r['senza_quantita'])) {...e, 'regola': r['nome']}];
    Iterable<Dati> misure(Dati x) => [for (final r in elencoDi(x['regole'])) for (final e in elencoDi(r['misure'])) {...e, 'regola': r['nome'], 'voce': (r['voce'] as Map?)?['codice']}];
    final prive = senza(a).toList(), righe = misure(a).toList();
    final nPrive = regole.fold<num>(0, (t, r) => t + (r['n_senza_quantita'] as num)), nRighe = regole.fold<num>(0, (t, r) => t + (r['righe'] as num));
    Future<Dati> intera() => _chiediAnteprima('?righe=tutte');
    return [
      const Divider(height: 32),
      Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('Anteprima: ${euro(a['totale'])} €', key: const ValueKey('ifc-totale'), style: testi.titleMedium),
        ScaricaTabella.mappe(
          titolo: 'Misure dal modello',
          elenco: righe,
          colonne: const {'Regola': 'regola', 'Voce': 'voce', 'Riga': 'descrizione', 'Misura': 'formula', 'Elementi': 'quanti', 'GUID': 'guid'},
          totale: nRighe.toInt(),
          tutte: () async => misure(await intera()),
        ),
      ]),
      for (final r in regole)
        Card(
          child: ExpansionTile(
            key: ValueKey('esito-${r['id']}'),
            leading: Icon(r['blocco'] != null || r['gia_nel_computo'] == true ? Icons.block : Icons.check, color: r['blocco'] != null || r['gia_nel_computo'] == true ? Theme.of(context).colorScheme.error : null),
            title: Text('${r['nome']}: ${numero(r['elementi'])} elementi'),
            subtitle: Text(r['blocco'] != null
                ? '${r['blocco']}'
                : r['gia_nel_computo'] == true
                    ? 'È già nel computo per questo modello: usa «Aggiorna» qui sopra'
                    : '${euro(r['quantita'])} ${(r['voce'] as Map)['um']} in ${r['righe']} righe · ${euro(r['importo'])} €'),
            childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
            expandedCrossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (elencoDi([for (final x in (r['avvisi'] as List)) {'gravita': 'avviso', 'messaggio': x}]).isNotEmpty)
                ElencoAvvisi([for (final x in (r['avvisi'] as List)) {'gravita': 'avviso', 'messaggio': x}]),
              if ((r['n_sospetti'] as num) > 0) ...[
                Text('${r['n_sospetti']} quantità da controllare', style: testi.titleSmall),
                for (final e in elencoDi(r['sospetti']).take(20)) Text('${e['nome']}: ${e['motivo']}', style: testi.bodySmall),
              ],
              for (final e in elencoDi(r['misure']).take(50)) Text('${e['descrizione']}: ${e['formula']}', style: testi.bodySmall),
              if ((r['righe'] as num) > 50) Text('… e altre ${(r['righe'] as num) - 50} righe: si vedono scaricando la tabella.', style: testi.bodySmall),
            ],
          ),
        ),
      if (nPrive > 0) ...[
        const SizedBox(height: 16),
        Wrap(spacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text('$nPrive elementi senza quantità: non sono nel conto', key: const ValueKey('ifc-senza'), style: testi.titleSmall?.copyWith(color: Theme.of(context).colorScheme.error)),
          ScaricaTabella.mappe(
            titolo: 'Elementi senza quantità',
            elenco: prive,
            colonne: const {'Regola': 'regola', 'Classe': 'classe', 'Elemento': 'nome', 'Tipo': 'tipo', 'Piano': 'piano', 'Motivo': 'motivo', 'GUID': 'guid'},
            totale: nPrive.toInt(),
            tutte: () async => senza(await intera()),
          ),
          if (vedeScheda(context, 'bim', 'Visualizzatore'))
            TextButton.icon(onPressed: () => vediNelModello(context, widget.api, _versione!, [for (final e in prive) if (e['guid'] != null) '${e['guid']}']), icon: const Icon(Icons.threed_rotation, size: 18), label: const Text('Vedi nel modello')),
        ]),
        for (final e in prive.take(20)) Text('${e['classe']} · ${e['nome']}${'${e['piano']}'.isEmpty ? '' : ', ${e['piano']}'}: ${e['motivo']}', style: testi.bodySmall),
        if (prive.length > 20) Text('… e altri ${nPrive - 20}.', style: testi.bodySmall),
      ],
      if ((a['n_doppi'] as num) > 0) ...[
        const SizedBox(height: 16),
        Wrap(spacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text('${a['n_doppi']} elementi presi da due regole con la stessa voce: controlla che non siano contati due volte', style: testi.titleSmall?.copyWith(color: Theme.of(context).colorScheme.error)),
          ScaricaTabella.mappe(
            titolo: 'Elementi presi due volte',
            elenco: elencoDi(a['doppi']),
            colonne: {'Elemento': 'nome', 'Voce': 'voce', 'Regole': (r) => (r['regole'] as List).join(', '), 'GUID': 'guid'},
            totale: (a['n_doppi'] as num).toInt(),
            tutte: () async => elencoDi((await intera())['doppi']),
          ),
        ]),
        for (final d in elencoDi(a['doppi']).take(20)) Text('${d['nome']} · ${d['voce']} · ${(d['regole'] as List).join(' e ')}', style: testi.bodySmall),
      ],
      const SizedBox(height: 16),
      Wrap(spacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('${numero(a['liberi'])} elementi su ${numero(a['elementi'])} non presi da nessuna regola scelta', style: testi.titleSmall),
        ScaricaTabella.mappe(titolo: 'Copertura per classe', elenco: copertura, colonne: const {'Classe': 'classe', 'Nome': 'nome', 'Elementi': 'totale', 'Presi': 'presi', 'Non presi': 'liberi'}),
      ]),
      SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: TabellaLettura(DataTable(columns: const [
          DataColumn(label: Text('Classe')), DataColumn(label: Text('Elementi'), numeric: true), DataColumn(label: Text('Presi'), numeric: true), DataColumn(label: Text('Non presi'), numeric: true), //
        ], rows: [
          for (final c in copertura)
            DataRow(cells: [DataCell(Text('${c['nome']}')), DataCell(Text('${c['totale']}')), DataCell(Text('${c['presi']}')), DataCell(Text('${c['liberi']}'))]),
        ])),
      ),
    ];
  }
}

/// Dal visualizzatore BIM ai computi: le righe di misura che vengono dall'elemento scelto.
class ElementoNelComputo extends StatelessWidget {
  const ElementoNelComputo({super.key, required this.api, required this.guid});

  final ApiClient api;
  final String guid;

  static bool disponibile(BuildContext context) => vedeScheda(context, 'contabilita', 'Computi e SAL');

  @override
  Widget build(BuildContext context) => FinestraLavori(
        titolo: 'Dove è misurato l\'elemento',
        corpo: Caricamento<Dati>(
          future: api.get('$baseComputiIfc/dove', query: {'guid': guid}).then((r) => r as Dati),
          builder: (_, r) {
            final righe = elencoDi(r['righe']);
            if (righe.isEmpty) {
              return const Padding(padding: EdgeInsets.all(16), child: Text('Nessun computo in preparazione ha misure di questo elemento. Si inseriscono da Contabilità → Computi e SAL, con «Dal modello IFC».'));
            }
            return ListView(padding: const EdgeInsets.all(16), children: [
              Align(
                alignment: Alignment.centerLeft,
                child: ScaricaTabella.mappe(titolo: 'Computi dell\'elemento', voce: 'contabilita.computi', elenco: righe, colonne: const {
                  'Computo': 'computo', 'Voce': 'voce', 'Codice': 'codice', 'Descrizione': 'descrizione', 'Riga': 'misura', 'Misura': 'formula', 'U.M.': 'um',
                }),
              ),
              for (final x in righe)
                ListTile(
                  title: Text('${x['computo']}: voce ${x['voce']}, ${x['codice']}'),
                  subtitle: Text('${x['misura'] ?? ''}: ${x['formula']} ${x['um'] ?? ''}${x['a_mano'] == true ? ' · corretta a mano' : ''}\n${x['descrizione']}', maxLines: 4, overflow: TextOverflow.ellipsis),
                ),
            ]);
          },
        ),
        azioni: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi'))],
      );
}
