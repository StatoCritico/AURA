import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comune/tabella_lettura.dart' show TabellaLettura;
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comuni_bim.dart';
import 'esito_ids.dart' show apriVerificaBim;
import 'sedi.dart';
import 'stato_bim.dart';

/// BIM → Verifica progetto → Qualità (31/12/2026, common/bim/qualita.py): per ogni modello della sede che cosa dicono i controlli già fatti.
/// «Mai controllato» non è zero problemi, e non c'è un voto unico. Ogni numero apre la verifica da cui viene.
class QualitaBim extends StatefulWidget {
  const QualitaBim({super.key});

  @override
  State<QualitaBim> createState() => _QualitaBimState();
}

class _QualitaBimState extends State<QualitaBim> {
  String? _sede;
  Riga? _d;
  Object? _errore;
  Timer? _timer;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final sede = context.watch<StatoBim>().sedeId;
    if (sede != _sede) {
      _sede = sede;
      _d = null;
      _carica();
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  List<Riga> get _modelli => elencoDi(_d?['modelli']);
  Map<String, String> _voci(String nome) => {for (final e in oggettoDi(_d?[nome]).entries) e.key: '${e.value}'};
  static Riga _controllo(Map m, String tipo) => oggettoDi(oggettoDi(m['controlli'])[tipo]);

  Future<void> _carica() async {
    _timer?.cancel();
    final sede = _sede;
    if (sede == null) return;
    try {
      final d = oggettoDi(await apiDi(context).get('$percorsoBim/qualita', query: {'sede_id': sede}));
      if (!mounted || sede != _sede) return;
      setState(() {
        _d = d;
        _errore = null;
      });
      // finché il worker lavora i numeri cambiano
      if (_modelli.any((m) => _voci('nomi').keys.any((t) => _controllo(m, t)['stato'] == 'in_corso'))) _timer = Timer(const Duration(seconds: 6), _carica);
    } catch (e) {
      if (mounted && sede == _sede) setState(() => _errore = e);
    }
  }

  Future<void> _controlla() async {
    final api = apiDi(context);
    var p = <String, dynamic>{};
    if (!await tentaLettura(context, () async => p = oggettoDi(await api.get('$percorsoBim/qualita/possibili', query: {'sede_id': _sede!}))) || !mounted) return;
    final nomi = _voci('nomi'), impedimenti = oggettoDi(p['impedimenti']);
    final scelti = {for (final t in const ['ontologia', 'codici']) if (impedimenti[t] == null) t};
    final ids = <String>{}, matrici = <String>{};
    var rifai = false;
    Riga? esito;
    final ok = await apriModulo(
      context,
      titolo: 'Fai i controlli che mancano',
      etichettaSalva: 'Metti in coda',
      contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Text('Si controlla l\'ultima versione di ogni modello della sede. Ciò che è già fatto o in coda non si ripete.'),
        const SizedBox(height: 8),
        for (final t in const ['ontologia', 'codici'])
          CheckboxListTile(
            key: ValueKey('controlla-$t'),
            contentPadding: EdgeInsets.zero,
            title: Text(nomi[t] ?? t),
            subtitle: impedimenti[t] == null ? null : Text(testoDi(impedimenti[t])),
            value: scelti.contains(t),
            onChanged: impedimenti[t] != null ? null : (v) => aggiorna(() => v == true ? scelti.add(t) : scelti.remove(t)),
          ),
        for (final (tipo, titolo, elenco, presi) in [('ids', 'IDS', elencoDi(p['ids']), ids), ('interferenze', 'Matrici di interferenze', elencoDi(p['matrici']), matrici)]) ...[
          Padding(padding: const EdgeInsets.only(top: 8), child: Text(titolo, style: Theme.of(context).textTheme.titleSmall)),
          if (impedimenti[tipo] != null) Text(testoDi(impedimenti[tipo])),
          for (final x in elenco)
            CheckboxListTile(
              key: ValueKey('controlla-$tipo-${x['id']}'),
              contentPadding: EdgeInsets.zero,
              dense: true,
              title: Text(testoDi(x['titolo'])),
              value: presi.contains('${x['id']}'),
              onChanged: (v) => aggiorna(() => v == true ? presi.add('${x['id']}') : presi.remove('${x['id']}')),
            ),
        ],
        const Divider(),
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: const Text('Ripeti anche quelli già fatti'),
          subtitle: const Text('Utile se hai cambiato l\'ontologia o i formati dei codici'),
          value: rifai,
          onChanged: (v) => aggiorna(() => rifai = v),
        ),
      ]),
      salva: () async {
        final controlli = [...scelti, if (ids.isNotEmpty) 'ids', if (matrici.isNotEmpty) 'interferenze'];
        if (controlli.isEmpty) throw 'Scegli almeno un controllo.';
        esito = oggettoDi(await api.post('$percorsoBim/qualita/controlla', {
          'sede_id': int.tryParse(_sede!) ?? _sede, 'controlli': controlli, 'ids': [...ids], 'matrici': [...matrici], 'rifai': rifai, //
        }));
      },
    );
    if (!ok || !mounted) return;
    final n = vociDi(esito?['verifiche']).length, saltati = elencoDi(esito?['saltati']);
    mostraMessaggio(
        context,
        n == 0
            ? 'Niente da fare: ${saltati.isEmpty ? 'nessun modello da controllare' : saltati.map((x) => testoDi(x['motivo'])).toSet().join('; ')}.'
            : '${conta(n, 'controllo', 'controlli')} in coda: i numeri si aggiornano da soli.');
    _carica();
  }

  /// Da un numero alla verifica; se il numero ne riunisce più d'una, prima si sceglie.
  Future<void> _apri(Riga modello, String tipo) async {
    final c = _controllo(modello, tipo);
    final verifiche = elencoDi(c['verifiche']);
    if (verifiche.length == 1) {
      await apriVerificaBim(context, '${verifiche.first['id']}');
    } else {
      final stato = context.read<StatoBim>();
      await apriModulo(
        context,
        titolo: '${_voci('nomi')[tipo]}: ${testoDi(modello['titolo'])}',
        contenuto: (_, _) => ChangeNotifierProvider.value(value: stato, child: _Dettaglio(controllo: c, stati: _voci('stati'))),
      );
    }
    if (mounted) _carica(); // gli esiti accettati o risolti cambiano il conto
  }

  @override
  Widget build(BuildContext context) {
    if (context.watch<StatoBim>().sede == null) return const ServeLaSede(perche: 'La qualità si guarda per i modelli di una sede.');
    final d = _d;
    if (d == null) {
      return Center(
        child: _errore == null
            ? const CircularProgressIndicator(semanticsLabel: 'Caricamento in corso')
            : Column(mainAxisSize: MainAxisSize.min, children: [Text('$_errore', textAlign: TextAlign.center), TextButton(onPressed: _carica, child: const Text('Riprova'))]),
      );
    }
    final nomi = _voci('nomi'), stati = _voci('stati');
    final modelli = _modelli;
    final senza = d['segnalazioni_senza_modello'] as num? ?? 0;
    return ListView(padding: const EdgeInsets.fromLTRB(12, 8, 12, 24), children: [
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        AzioneModifica(
          child: FilledButton.icon(
              key: const ValueKey('qualita-controlla'), onPressed: modelli.isEmpty ? null : _controlla, icon: const Icon(Icons.playlist_add_check), label: const Text('Fai i controlli che mancano')),
        ),
        IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh), onPressed: _carica),
        ScaricaTabella.mappe(titolo: 'Qualità dei modelli', elenco: [
          for (final m in modelli) for (final t in nomi.keys) {'modello': m, 'tipo': t, ..._controllo(m, t)},
        ], colonne: {
          'Modello': (r) => (r['modello'] as Map)['titolo'],
          'Ultima versione': (r) => oggettoDi((r['modello'] as Map)['ultima_versione'])['numero'],
          'Controllo': (r) => nomi[r['tipo']],
          'Stato': (r) => stati[r['stato']],
          'Problemi': 'valore',
          'Sulla versione': 'numero',
          'Fatto il': 'data',
          'Andamento': (r) => _serie(elencoDi(r['andamento'])),
          'Note': (r) => vociDi(r['note']).join('; '),
          'Segnalazioni aperte del modello': (r) => (r['modello'] as Map)['segnalazioni'],
        }),
      ]),
      const SizedBox(height: 4),
      const Text('Ogni numero apre la verifica da cui viene. «Mai controllato» non vuol dire che va tutto bene. I numeri non si sommano: AURA non dà un voto al modello.'),
      if (modelli.isEmpty) const Padding(padding: EdgeInsets.all(24), child: Text('Nessun modello per questa sede: caricane uno in «Modelli».', textAlign: TextAlign.center)),
      if (modelli.isNotEmpty)
        LayoutBuilder(builder: (context, spazio) => spazio.maxWidth < 900 ? _schede(modelli, nomi, stati) : _tabella(modelli, nomi, stati)),
      if (senza > 0)
        TextButton.icon(
            onPressed: () => context.read<StatoBim>().vaiA?.call('Cantiere e BCF'),
            icon: const Icon(Icons.flag_outlined),
            label: Text('${conta(senza, 'segnalazione aperta', 'segnalazioni aperte')} della sede senza un modello')),
      if (d['andamento_parziale'] == true) const Text('Ci sono molte verifiche: l\'andamento delle versioni più vecchie non è calcolato.'),
    ]);
  }

  static String _serie(List<Riga> andamento) => [for (final a in andamento.reversed) 'v${a['numero']}: ${a['valore'] ?? '–'}${a['almeno'] == true ? '+' : ''}'].join(' → ');

  Widget _valore(Riga m, String tipo, Map<String, String> stati) => _Valore(controllo: _controllo(m, tipo), stati: stati, apri: () => _apri(m, tipo));

  Widget _segnalazioni(Riga m) => m['segnalazioni'] == 0
      ? const Text('0')
      : TextButton(onPressed: () => context.read<StatoBim>().vaiA?.call('Cantiere e BCF'), child: Text('${m['segnalazioni']}'));

  String _versione(Riga m) {
    final u = oggettoDi(m['ultima_versione']), p = oggettoDi(m['ultima_pronta']);
    if (u.isEmpty) return 'Nessuna versione';
    final attesa = p['id'] == u['id'] ? '' : u['stato'] == 'errore' ? ', conversione non riuscita' : ', in conversione';
    return 'v${u['numero']} del ${formatData(u['creato_il'])}$attesa';
  }

  Widget _tabella(List<Riga> modelli, Map<String, String> nomi, Map<String, String> stati) => SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: TabellaLettura(DataTable(
          dataRowMinHeight: 56,
          dataRowMaxHeight: 104,
          columns: [
            const DataColumn(label: Text('Modello')),
            for (final n in nomi.values) DataColumn(label: Text(n)),
            const DataColumn(label: Text('Segnalazioni aperte')),
          ],
          rows: [
            for (final m in modelli)
              DataRow(key: ValueKey('qualita-${m['id']}'), cells: [
                DataCell(ConstrainedBox(constraints: const BoxConstraints(maxWidth: 240), child: Text('${testoDi(m['titolo'])}\n${_versione(m)}'))),
                for (final t in nomi.keys) DataCell(_valore(m, t, stati)),
                DataCell(_segnalazioni(m)),
              ]),
          ],
        )),
      );

  Widget _schede(List<Riga> modelli, Map<String, String> nomi, Map<String, String> stati) => Column(children: [
        for (final m in modelli)
          Card(
            key: ValueKey('qualita-${m['id']}'),
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Text(testoDi(m['titolo']), style: Theme.of(context).textTheme.titleSmall),
                Text(_versione(m)),
                for (final t in nomi.entries)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [Expanded(child: Text(t.value)), Expanded(child: _valore(m, t.key, stati))]),
                  ),
                Row(children: [const Expanded(child: Text('Segnalazioni aperte')), Expanded(child: Align(alignment: Alignment.centerLeft, child: _segnalazioni(m)))]),
              ]),
            ),
          ),
      ]);
}

/// Il valore di un controllo: numero, da quale versione, andamento. Senza un controllo niente numero.
class _Valore extends StatelessWidget {
  const _Valore({required this.controllo, required this.stati, required this.apri});

  final Riga controllo;
  final Map<String, String> stati;
  final VoidCallback apri;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final stato = controllo['stato'], valore = controllo['valore'] as num?;
    final note = [if (controllo['errore'] != null) testoDi(controllo['errore']), for (final n in vociDi(controllo['note'])) testoDi(n)];
    final andamento = elencoDi(controllo['andamento']);
    final sotto = [
      if (stato != 'fatto' && valore != null) stati[stato] ?? '',
      if (controllo['numero'] != null) 'v${controllo['numero']}, ${formatData(controllo['data'])}',
    ].join(' · ');
    final corpo = Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
      if (valore == null)
        Text(stati[stato] ?? testoDi(stato), style: TextStyle(color: stato == 'errore' ? tema.colorScheme.error : tema.colorScheme.onSurfaceVariant, fontStyle: FontStyle.italic))
      else
        TextButton(
          style: TextButton.styleFrom(padding: const EdgeInsets.symmetric(horizontal: 4), minimumSize: const Size(40, 32), foregroundColor: valore == 0 ? Colors.green.shade800 : null),
          onPressed: apri,
          child: Text('${controllo['almeno'] == true ? 'almeno ' : ''}$valore', style: const TextStyle(fontWeight: FontWeight.w700)),
        ),
      if (sotto.isNotEmpty) Text(sotto, style: tema.textTheme.bodySmall),
      if (andamento.length > 1) Text(_QualitaBimState._serie(andamento), style: tema.textTheme.bodySmall, maxLines: 1, overflow: TextOverflow.ellipsis),
    ]);
    if (note.isEmpty) return corpo;
    return Row(mainAxisSize: MainAxisSize.min, children: [
      Flexible(child: corpo),
      const SizedBox(width: 4),
      Tooltip(message: note.join('\n'), triggerMode: TooltipTriggerMode.tap, child: Icon(Icons.info_outline, size: 18, color: tema.colorScheme.onSurfaceVariant, semanticLabel: note.join('. '))),
    ]);
  }
}

/// Le verifiche che insieme danno un numero (più IDS, più coppie di una matrice).
class _Dettaglio extends StatelessWidget {
  const _Dettaglio({required this.controllo, required this.stati});

  final Riga controllo;
  final Map<String, String> stati;

  @override
  Widget build(BuildContext context) {
    final verifiche = elencoDi(controllo['verifiche']);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('Il numero riunisce ${conta(verifiche.length, 'verifica', 'verifiche')}. Toccane una per aprirla.'),
      Align(
        alignment: Alignment.centerRight,
        child: ScaricaTabella.mappe(titolo: 'Verifiche', elenco: verifiche, colonne: const {'Verifica': 'titolo', 'Problemi': 'valore', 'Fatta il': 'data'}),
      ),
      for (final v in verifiche)
        ListTile(
          contentPadding: EdgeInsets.zero,
          title: Text(testoDi(v['titolo'])),
          subtitle: Text([dataOra(v['data']), if (v['modelli'] != 1) 'su ${v['modelli']} modelli insieme'].join(' · ')),
          trailing: Text('${v['valore']}', style: const TextStyle(fontWeight: FontWeight.w700)),
          onTap: () => apriVerificaBim(context, '${v['id']}'),
        ),
    ]);
  }
}

/// Legge e mostra l'errore; vero se è riuscito.
Future<bool> tentaLettura(BuildContext context, Future<void> Function() lavoro) async {
  try {
    await lavoro();
    return true;
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
    return false;
  }
}
