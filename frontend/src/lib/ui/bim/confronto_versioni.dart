import 'package:flutter/material.dart';

import '../comuni.dart';
import '../scarica_tabella.dart';
import 'classi_it.dart';
import 'comuni_bim.dart';
import 'stato_bim.dart';
import 'storia_elemento.dart';

const _tipi = {'aggiunto': 'Aggiunto', 'modificato': 'Modificato', 'tolto': 'Tolto'};

/// Gli elementi cambiati fra due versioni (una verifica «confronto» già eseguita): tipo, che cosa è cambiato, nel modello, storia.
/// [riga]: la versione nuova, dalla cronologia.
Future<void> apriConfronto(BuildContext context, {required StatoBim stato, required Riga riga}) => apriModulo(
      context,
      titolo: '${testoDi(riga['modello'])}: versione ${oggettoDi(riga['precedente'])['numero']} → ${riga['numero']}',
      larghezza: 760,
      contenuto: (context, _) => _Confronto(stato: stato, riga: riga),
    );

class _Confronto extends StatefulWidget {
  const _Confronto({required this.stato, required this.riga});

  final StatoBim stato;
  final Riga riga;

  @override
  State<_Confronto> createState() => _ConfrontoState();
}

class _ConfrontoState extends State<_Confronto> {
  static const _perPagina = 200;

  String? _tipo;
  final _elementi = <Riga>[];
  Riga _dati = const {};
  Object? _errore;
  bool _carico = true;

  late final _confronto = oggettoDi(widget.riga['confronto']);

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  Future<Riga> _pagina(int n, int per) async => oggettoDi(await apiDi(context).get('$percorsoBim/cronologia/confronti/${_confronto['id']}',
      query: {'pagina': '$n', 'per_pagina': '$per', 'tipo': ?_tipo}));

  Future<void> _leggi() async {
    final tipo = _tipo;
    try {
      final r = await _pagina(_elementi.length ~/ _perPagina + 1, _perPagina);
      if (!mounted || tipo != _tipo) return;
      setState(() {
        _dati = r;
        _elementi.addAll(elencoDi(r['elementi']));
        _errore = null;
        _carico = false;
      });
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = e;
          _carico = false;
        });
      }
    }
  }

  void _filtra(String? tipo) {
    setState(() {
      _tipo = tipo;
      _elementi.clear();
      _carico = true;
    });
    _leggi();
  }

  void _nelModello(Riga e) {
    final r = widget.riga;
    // un elemento tolto c'è solo nella versione di prima
    final prima = e['tipo'] == 'tolto';
    final p = oggettoDi(r['precedente']);
    Navigator.pop(context);
    widget.stato.mostraNelModello([
      {'tipo': 'evidenzia', 'elementi': [{'versione': '${e['versione']}', 'guid': e['guid']}], 'zoom': true}, //
    ], modelli: [
      ModelloAperto(
        versione: prima ? '${p['id']}' : '${r['id']}',
        modello: '${r['modello_id']}',
        titolo: testoDi(r['modello']),
        disciplina: r['disciplina'] as String?,
        numero: ((prima ? p['numero'] : r['numero']) as num?)?.toInt(),
      ),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final totale = (_dati['totale'] as num?)?.toInt() ?? 0;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Wrap(spacing: 6, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
        for (final (tipo, nome, conto) in [
          (null, 'Tutti', null),
          ('aggiunto', 'Aggiunti', _confronto['aggiunti']),
          ('modificato', 'Modificati', _confronto['modificati']),
          ('tolto', 'Tolti', _confronto['tolti']),
        ])
          ChoiceChip(
            key: ValueKey('confronto-${tipo ?? 'tutti'}'),
            label: Text(conto == null ? nome : '$nome ($conto)'),
            selected: _tipo == tipo,
            onSelected: (_) => _filtra(tipo),
          ),
        ScaricaTabella.mappe(
          titolo: 'Elementi cambiati',
          elenco: _elementi,
          totale: totale,
          tutte: () => ScaricaTabella.tutteLePagine(totale, (lette) async => elencoDi((await _pagina(lette ~/ 1000 + 1, 1000))['elementi']), massimo: 100000),
          colonne: {
            'Cambiamento': (r) => _tipi[r['tipo']] ?? r['tipo'],
            'Classe': 'classe',
            'Nome': 'nome',
            'Piano': 'piano',
            'GUID': 'guid',
            'Modifiche': (r) => elencoDi(r['campi']).map(modificaInParole).join('; '),
          },
        ),
      ]),
      for (final a in vociDi(_dati['avvisi'])) Padding(padding: const EdgeInsets.only(top: 6), child: Text('$a', style: tema.textTheme.bodySmall)),
      const SizedBox(height: 8),
      if (!_carico && _errore == null && _elementi.isEmpty) const Text('Nessun elemento.'),
      for (final e in _elementi)
        ExpansionTile(
          key: ValueKey('confronto-elemento-${e['chiave']}'),
          shape: const Border(),
          tilePadding: EdgeInsets.zero,
          title: Text([nomeClasse(e['classe']), testoDi(e['nome'])].where((x) => x.isNotEmpty).join(' – ')),
          subtitle: Text([_tipi[e['tipo']] ?? '', testoDi(e['piano'])].where((x) => x.isNotEmpty).join(' · ')),
          expandedAlignment: Alignment.centerLeft,
          expandedCrossAxisAlignment: CrossAxisAlignment.start,
          children: [
            for (final c in elencoDi(e['campi'])) Padding(padding: const EdgeInsets.only(left: 12, bottom: 2), child: Text(modificaInParole(c))),
            Wrap(children: [
              TextButton.icon(
                onPressed: () => _nelModello(e),
                icon: const Icon(Icons.threed_rotation, size: 18),
                label: const Text('Nel modello'),
              ),
              TextButton.icon(
                onPressed: () => apriStoriaElemento(context,
                    guid: testoDi(e['guid']), modello: '${widget.riga['modello_id']}', nome: testoDi(e['nome'] ?? e['classe'])),
                icon: const Icon(Icons.history, size: 18),
                label: const Text('Storia'),
              ),
            ]),
          ],
        ),
      if (_errore != null) Text('$_errore', style: TextStyle(color: tema.colorScheme.error)),
      if (_carico)
        const Padding(padding: EdgeInsets.all(12), child: Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso')))
      else if (_errore != null || _elementi.length < totale)
        TextButton(
          onPressed: () {
            setState(() => _carico = true);
            _leggi();
          },
          child: Text(_errore != null ? 'Riprova' : 'Altri (${totale - _elementi.length})'),
        ),
    ]);
  }
}
