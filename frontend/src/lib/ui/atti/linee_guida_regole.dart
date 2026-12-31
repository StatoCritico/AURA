import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'documentali.dart';
import 'linee_guida.dart' show percorsoLinee, LineeGuidaPagina;

/// Una linea guida: le regole da correggere e approvare, le versioni approvate.
class LineaGuidaAperta extends StatefulWidget {
  const LineaGuidaAperta({super.key, required this.id, required this.suChiudi});

  final String id;
  final VoidCallback suChiudi;

  @override
  State<LineaGuidaAperta> createState() => _LineaGuidaApertaState();
}

class _LineaGuidaApertaState extends State<LineaGuidaAperta> with RileggeMentreLavora {
  Mappa? _x;
  List<Mappa> _regole = [];
  bool _cambiate = false;
  Object? _errore;

  String get _base => '$percorsoLinee/${widget.id}';

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  Future<void> _leggi() async {
    try {
      _mostra(await apiDi(context).get(_base));
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  void _mostra(Object? r) {
    if (!mounted) return;
    setState(() {
      _x = (r as Map).cast<String, dynamic>();
      _regole = elencoDi(_x!['regole']);
      _cambiate = false;
    });
    rileggiSe(_x!['stato'] == 'in_lettura', _leggi);
  }

  Future<void> _fai(Future<Object?> Function() azione) async {
    try {
      _mostra(await azione());
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _salva() => _fai(() => apiDi(context).put(_base, {'regole': _regole}));

  Future<void> _approva() async {
    if (!await conferma(context, 'Approvare ${_regole.length} regole?', 'Da questo momento l\'ufficio può usarle. Se poi le cambi, vanno approvate di nuovo.')) return;
    if (mounted) await _fai(() => apiDi(context).post('$_base/approva'));
  }

  Future<void> _riprendi(Object numero) async {
    if (!await conferma(context, 'Riprendere la versione $numero?', 'Le regole di adesso vengono sostituite; la linea guida torna in bozza.')) return;
    if (mounted) await _fai(() => apiDi(context).post('$_base/versioni/$numero/riprendi'));
  }

  Future<void> _elimina() async {
    if (!await conferma(context, 'Eliminare la linea guida?', 'Si perdono le regole e le loro versioni. I documenti già controllati restano.') || !mounted) return;
    try {
      await apiDi(context).delete(_base);
      widget.suChiudi();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _modifica(int? i) async {
    final r = i == null ? <String, dynamic>{} : _regole[i];
    final campi = {for (final k in _etichette.keys) k: TextEditingController(text: '${r[k] ?? ''}')};
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => LiberaAllaFine([...campi.values], child: FinestraAtti(
        titolo: i == null ? 'Nuova regola' : 'Regola',
        azioni: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('OK')),
        ],
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          for (final MapEntry(:key, :value) in _etichette.entries)
            TextField(controller: campi[key], maxLines: key == 'tema' ? 1 : null, decoration: InputDecoration(labelText: value)),
        ]),
      )),
    );
    if (ok != true || !mounted) return;
    final nuova = {...r, for (final MapEntry(:key, :value) in campi.entries) key: value.text.trim()};
    setState(() {
      i == null ? _regole.add(nuova) : _regole[i] = nuova;
      _cambiate = true;
    });
  }

  static const _etichette = {
    'tema': 'Tema', 'posizione': 'Si vuole', 'accettabile': 'Si può accettare', 'inaccettabile': 'Non si accetta', 'perche': 'Perché',
  }; // fmt: skip

  Widget _regola(int i) {
    final r = _regole[i];
    final tema = Theme.of(context);
    Widget voce(String k) => '${r[k] ?? ''}'.isEmpty
        ? const SizedBox.shrink()
        : Text.rich(TextSpan(children: [TextSpan(text: '${_etichette[k]}: ', style: const TextStyle(fontWeight: FontWeight.bold)), TextSpan(text: '${r[k]}')]));
    final fonte = r['frase'] == null
        ? 'Scritta a mano'
        : r['trovata'] == true
            ? '${r['pagina'] == null ? '' : 'Pag. ${r['pagina']}: '}«${r['frase']}»'
            : 'Riferimento da controllare: la frase «${r['frase']}» non è nel documento';
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('${i + 1}. ${r['tema']}', style: tema.textTheme.titleSmall),
              for (final k in _etichette.keys.skip(1)) voce(k),
              Text(fonte, style: tema.textTheme.bodySmall?.copyWith(color: r['frase'] != null && r['trovata'] != true ? tema.colorScheme.error : null)),
            ]),
          ),
          AzioneModifica(child: IconButton(tooltip: 'Modifica la regola', onPressed: () => _modifica(i), icon: const Icon(Icons.edit_outlined))),
          AzioneModifica(
            child: IconButton(
              tooltip: 'Togli la regola',
              onPressed: () => setState(() {
                _regole.removeAt(i);
                _cambiate = true;
              }),
              icon: const Icon(Icons.delete_outline),
            ),
          ),
        ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final x = _x;
    if (x == null) return Center(child: _errore == null ? const CircularProgressIndicator() : TextButton(onPressed: widget.suChiudi, child: Text('$_errore')));
    final inLettura = x['stato'] == 'in_lettura';
    final avanzamento = x['avanzamento'] as List?;
    final versioni = elencoDi(x['versioni']);
    return ListView(padding: const EdgeInsets.all(12), children: [
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        IconButton(tooltip: 'Torna alle linee guida', onPressed: widget.suChiudi, icon: const Icon(Icons.arrow_back)),
        Text('${x['titolo']}', style: Theme.of(context).textTheme.titleMedium),
        Chip(label: Text(LineeGuidaPagina.stati[x['stato']] ?? '${x['stato']}')),
        if (!inLettura) ...[
          AzioneModifica(child: OutlinedButton.icon(onPressed: () => _modifica(null), icon: const Icon(Icons.add), label: const Text('Aggiungi una regola'))),
          if (_cambiate)
            AzioneModifica(child: FilledButton.icon(onPressed: _salva, icon: const Icon(Icons.save_outlined), label: const Text('Salva')))
          else if (x['stato'] != 'approvata' && _regole.isNotEmpty)
            AzioneModifica(child: FilledButton.icon(onPressed: _approva, icon: const Icon(Icons.verified_outlined), label: const Text('Approva'))),
          ScaricaTabella.server(titolo: '${x['titolo']}', percorso: '$_base/esporta', attivo: _regole.isNotEmpty),
        ],
        AzioneModifica(child: IconButton(tooltip: 'Elimina la linea guida', onPressed: _elimina, icon: const Icon(Icons.delete_outline))),
      ]),
      if (inLettura) ...[
        LinearProgressIndicator(value: avanzamento == null || avanzamento[1] == 0 ? null : (avanzamento[0] as num) / (avanzamento[1] as num)),
        const Padding(padding: EdgeInsets.all(8), child: Text('AURA legge il documento e propone le regole. Puoi chiudere la pagina.')),
      ],
      if (x['errore'] != null) Padding(padding: const EdgeInsets.all(8), child: Text('${x['errore']}', style: TextStyle(color: Theme.of(context).colorScheme.error))),
      if (!inLettura && x['stato'] == 'bozza' && _regole.isNotEmpty)
        const Padding(padding: EdgeInsets.all(8), child: Text('Rileggi le regole, correggile e approvale: solo allora si possono usare.')),
      for (var i = 0; i < _regole.length; i++) _regola(i),
      if (versioni.isNotEmpty) ...[
        const SizedBox(height: 16),
        Text('Versioni approvate', style: Theme.of(context).textTheme.titleSmall),
        for (final v in versioni)
          ListTile(
            dense: true,
            title: Text('Versione ${v['numero']}, ${v['regole']} regole'),
            subtitle: Text('${formatData(v['approvata_il'])}, ${v['approvata_da'] ?? ''}'),
            trailing: AzioneModifica(child: TextButton(onPressed: inLettura ? null : () => _riprendi(v['numero'] as Object), child: const Text('Riprendi'))),
          ),
      ],
    ]);
  }
}
