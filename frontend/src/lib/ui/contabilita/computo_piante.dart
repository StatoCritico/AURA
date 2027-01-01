import 'dart:convert';

import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../scarica_tabella.dart' hide numero;
import 'comune.dart';
import 'computo_confronto.dart';
import 'lavori_comune.dart';
import 'prezzari_comune.dart';

/// Le piante DXF conservate con il computo. Con una pianta nuova si vede che cosa cambia e si aggiorna dopo la conferma. Restituisce il
/// computo aggiornato, o null.
class FinestraPiante extends StatefulWidget {
  const FinestraPiante({super.key, required this.api, required this.bozza, this.soloLettura = false, this.scegli = scegliFile});

  final ApiClient api;
  final Dati bozza;
  final bool soloLettura;
  final Future<FileScelto?> Function(List<String> estensioni) scegli;

  @override
  State<FinestraPiante> createState() => _FinestraPianteState();
}

class _FinestraPianteState extends State<FinestraPiante> {
  List<Dati>? _piante;
  Object? _errore;
  bool _lavoro = false;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final r = await widget.api.get('$baseComputiPiante/bozze/${widget.bozza['id']}') as Dati;
      if (mounted) setState(() => _piante = elencoDi(r['piante']));
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _nuova(Dati p) async {
    final f = await widget.scegli(['dxf']);
    if (f == null || !mounted) return;
    final ruoli = <String, String>{};
    String? unita;
    Future<Dati> manda(String cosa, [Dati altro = const {}, String coda = '']) async => await widget.api.postMultipart(
          '$baseComputiPiante/${p['id']}/$cosa$coda',
          campi: {'scelte': jsonEncode({'ruoli': ruoli, 'unita': unita, ...altro}), 'bozza_id': '${widget.bozza['id']}'},
          campoFile: 'file',
          bytes: f.bytes,
          nomeFile: f.name,
        ) as Dati;
    var ancora = true;
    while (ancora && mounted) {
      ancora = false;
      Dati? c;
      setState(() => _lavoro = true);
      try {
        c = await manda('confronto');
      } catch (e) {
        if (mounted) mostraErrore(context, e);
      }
      if (!mounted) return;
      setState(() => _lavoro = false);
      if (c == null) return;
      final confronto = c;
      final r = await showDialog<Object>(
        context: context,
        builder: (x) => FinestraConfrontoOrigini(
          titolo: 'Pianta ${f.name}',
          confronto: confronto,
          tutte: () => manda('confronto', const {}, '?righe=tutte'),
          applica: () => manda('aggiorna', {'versione_bozza': confronto['versione_bozza'], 'firma': confronto['firma']}),
          sopra: [
            _Lettura(confronto, ruoli: ruoli, rileggi: (u) {
              unita = u;
              Navigator.pop(x, 'rileggi');
            }),
          ],
        ),
      );
      if (r is Dati && mounted) return Navigator.pop(context, r);
      ancora = r == 'rileggi';
    }
  }

  Future<void> _elimina(Dati p) async {
    if (!await conferma(context, 'Non seguire più la pianta', 'Le misure restano nel computo, ma con una pianta nuova non si aggiorneranno più.')) return;
    try {
      await widget.api.delete('$baseComputiPiante/${p['id']}');
      await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final piante = _piante ?? const [];
    return FinestraLavori(
      titolo: 'Piante del computo',
      corpo: ListView(padding: const EdgeInsets.all(16), children: [
        const Text('Quando la pianta cambia, carica la DXF nuova: AURA riconosce gli stessi locali e mostra che cosa cambia nelle misure, prima di aggiornarle.'),
        if (_lavoro || (_piante == null && _errore == null)) const Padding(padding: EdgeInsets.only(top: 8), child: LinearProgressIndicator()),
        if (_errore != null) Text('$_errore'),
        if (_piante?.isEmpty ?? false)
          const Padding(
            padding: EdgeInsets.only(top: 16),
            child: Text('Nessuna pianta conservata. Usa «Da una pianta DXF» e attiva «Conserva la pianta con il computo» prima di misurare.'),
          ),
        if (piante.isNotEmpty) ...[
          const SizedBox(height: 12),
          Align(
            alignment: Alignment.centerLeft,
            child: ScaricaTabella.mappe(titolo: 'Piante del computo', elenco: piante, colonne: {
              'File': 'nome_file', 'Versione': 'numero', 'Righe nel computo': 'righe', 'Lavori': (p) => (p['lavori'] as List).join(', '), 'Locali': 'locali', 'Caricata il': 'caricata_il', 'Da': 'caricata_da',
            }),
          ),
          for (final p in piante.reversed)
            Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('${p['nome_file']} · versione ${p['numero']}', style: Theme.of(context).textTheme.titleSmall),
                  Text('${(p['righe'] as num) == 0 ? 'Nessuna riga nel computo' : '${p['righe']} righe nel computo'} · ${p['locali']} locali · ${(p['lavori'] as List).join(', ')} · caricata il ${giorno(p['caricata_il'])}',
                      style: Theme.of(context).textTheme.bodySmall),
                  if (!widget.soloLettura)
                    Wrap(spacing: 8, children: [
                      if (p['ultima'] == true && (p['righe'] as num) > 0)
                        FilledButton.tonalIcon(key: ValueKey('pianta-nuova-${p['id']}'), onPressed: _lavoro ? null : () => _nuova(p), icon: const Icon(Icons.sync, size: 18), label: const Text('Carica la pianta nuova')),
                      TextButton(onPressed: () => salvaFile(widget.api, '$baseComputiPiante/${p['id']}/file', '${p['nome_file']}'), child: const Text('Scarica la DXF')),
                      if (p['ultima'] == true) TextButton(onPressed: () => _elimina(p), child: const Text('Non seguire più')),
                    ]),
                ]),
              ),
            ),
        ],
      ]),
      azioni: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi'))],
    );
  }
}

/// Che cosa AURA ha riconosciuto nella pianta nuova: locali nuovi, tolti e cambiati, e i ruoli dei layer da correggere.
class _Lettura extends StatefulWidget {
  const _Lettura(this.c, {required this.ruoli, required this.rileggi});

  final Dati c;
  final Map<String, String> ruoli;
  final ValueChanged<String?> rileggi;

  @override
  State<_Lettura> createState() => _LetturaState();
}

class _LetturaState extends State<_Lettura> {
  String? _unita;

  @override
  Widget build(BuildContext context) {
    final c = widget.c, e = (c['elementi'] as Dati?) ?? const {}, testi = Theme.of(context).textTheme;
    final nuovi = elencoDi(e['nuovi']), tolti = elencoDi(e['tolti']), cambiati = elencoDi(e['cambiati']);
    String misure(Dati x) => [for (final m in ((x['misure'] as Map?) ?? const {}).entries) if (m.value != null) '${m.key} ${numero(m.value)}'].join(', ');
    String chi(Dati x) => ['${x['tipo']}', if ('${x['nome']}' != '${x['tipo']}') '${x['nome']}', if ('${x['piano'] ?? ''}'.isNotEmpty) '(${x['piano']})'].join(' ');
    final righe = <Dati>[
      for (final x in nuovi) {'che': 'Nuovo', 'elemento': chi(x), 'dettaglio': misure(x)},
      for (final x in tolti) {'che': 'Non c\'è più', 'elemento': chi(x), 'dettaglio': misure(x)},
      for (final x in cambiati)
        {
          'che': 'Cambiato', 'elemento': chi(x), //
          'dettaglio': [
            if (x['nome_prima'] != null) 'prima si chiamava ${x['nome_prima']}',
            for (final m in elencoDi(x['misure'])) '${m['che']} da ${m['prima'] == null ? '–' : numero(m['prima'])} a ${m['dopo'] == null ? '–' : numero(m['dopo'])}',
          ].join(', '),
        },
    ];
    final layer = elencoDi(c['layer']), ruoli = {for (final x in ((c['ruoli'] as Map?) ?? const {}).entries) '${x.key}': '${x.value}'};
    final daVedere = layer.where((l) => l['nuovo'] == true).length;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const SizedBox(height: 12),
      Wrap(spacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('Nella pianta: ${nuovi.length} nuovi, ${tolti.length} tolti, ${cambiati.length} cambiati', style: testi.titleMedium),
        ScaricaTabella.mappe(titolo: 'Differenze della pianta', elenco: righe, colonne: const {'Che cosa': 'che', 'Elemento': 'elemento', 'Dettaglio': 'dettaglio'}),
      ]),
      for (final x in righe.take(40)) Text('${x['che']}: ${x['elemento']}${'${x['dettaglio']}'.isEmpty ? '' : ' · ${x['dettaglio']}'}', style: testi.bodySmall),
      if (righe.length > 40) Text('… e altri ${righe.length - 40}: si vedono scaricando la tabella.', style: testi.bodySmall),
      if (c['unita'] != c['unita_prima'] && c['unita_prima'] != null) Text('Il disegno prima era in ${c['unita_prima']}, ora è in ${c['unita']}.', style: testi.bodySmall),
      ExpansionTile(
        key: const ValueKey('pianta-nuova-layer'),
        title: Text('Layer e unità (${c['unita']})${daVedere > 0 ? ': $daVedere layer nuovi da controllare' : ''}'),
        childrenPadding: const EdgeInsets.all(8),
        children: [
          Wrap(spacing: 12, runSpacing: 12, children: [
            Tendina<String?>('Unità del disegno', _unita ?? c['unita'] as String?, const {'mm': 'millimetri', 'cm': 'centimetri', 'm': 'metri'}, (v) => setState(() => _unita = v), larghezza: 200),
            for (final l in layer)
              Tendina<String?>('${l['nome']}${l['nuovo'] == true ? ' (nuovo)' : ''}', widget.ruoli['${l['nome']}'] ?? '${l['ruolo']}', ruoli, (v) => setState(() => widget.ruoli['${l['nome']}'] = v!), larghezza: 250),
          ]),
          Padding(padding: const EdgeInsets.only(top: 12), child: FilledButton.tonal(onPressed: () => widget.rileggi(_unita), child: const Text('Rileggi il disegno'))),
        ],
      ),
    ]);
  }
}
