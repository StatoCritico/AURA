import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comune.dart';
import 'lavori_comune.dart';

/// Quadro di raffronto fra due file o due SAL.
class FinestraConfronto extends StatefulWidget {
  const FinestraConfronto({super.key, required this.api, required this.file, required this.sal});

  final ApiClient api;
  final List<Map<String, dynamic>> file, sal;

  @override
  State<FinestraConfronto> createState() => _FinestraConfrontoState();
}

class _FinestraConfrontoState extends State<FinestraConfronto> {
  late final Map<String, String> _scelte = {
    for (final f in widget.file) 'file|${f['id']}': '${nomiTipoFile[f['tipo']]}: ${f['titolo'] ?? f['nome_file']}',
    for (final s in widget.sal) if (s['file_id'] != null) 'sal|${s['id']}': 'SAL n. ${s['numero']}',
  };
  late String _a, _b;
  bool _differenze = true, _categoria = false;
  Map<String, dynamic>? _r;
  String? _errore;

  @override
  void initState() {
    super.initState();
    // di solito: il computo più recente contro la contabilità più recente
    final computo = widget.file.where((f) => f['tipo'] == 'computo').firstOrNull ?? widget.file.last;
    final altro = widget.file.where((f) => f['id'] != computo['id']).first;
    _a = 'file|${computo['id']}';
    _b = 'file|${altro['id']}';
    _leggi();
  }

  Map<String, String> get _query {
    MapEntry<String, String> lato(String nome, String v) {
      final p = v.split('|');
      return MapEntry(p[0] == 'sal' ? 'sal_$nome' : nome, p[1]);
    }

    return Map.fromEntries([lato('a', _a), lato('b', _b)])
      ..addAll({if (_differenze) 'solo_differenze': '1', if (_categoria) 'per_categoria': '1'});
  }

  Future<void> _leggi() async {
    final q = _query;
    try {
      final r = await widget.api.get('$baseContabilita/raffronto', query: q) as Map<String, dynamic>;
      if (mounted && q.toString() == _query.toString()) {
        setState(() {
          _r = r;
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    }
  }

  void _cambia(VoidCallback f) {
    setState(f);
    _leggi();
  }

  Future<void> _scarica(String formato) async {
    try {
      await salvaFile(widget.api, '$baseContabilita/raffronto/documento', 'raffronto.$formato', query: {..._query, 'formato': formato});
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = (_r?['totali'] as Map?)?.cast<String, dynamic>();
    final stati = (_r?['stati'] as Map?) ?? const {};
    return FinestraLavori(
      titolo: 'Quadro di raffronto',
      larghezza: 1000,
      corpo: ListView(padding: const EdgeInsets.all(16), children: [
        Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Tendina<String>('A (prima)', _a, _scelte, (v) => _cambia(() => _a = v ?? _a), larghezza: 340),
          Tendina<String>('B (dopo)', _b, _scelte, (v) => _cambia(() => _b = v ?? _b), larghezza: 340),
          FilterChip(label: const Text('Solo le differenze'), selected: _differenze, onSelected: (v) => _cambia(() => _differenze = v)),
          FilterChip(label: const Text('Distingui le categorie'), selected: _categoria, onSelected: (v) => _cambia(() => _categoria = v)),
        ]),
        const SizedBox(height: 12),
        if (_errore != null) Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        if (_r == null && _errore == null) const LinearProgressIndicator(),
        if (t != null) ...[
          RigheImporti([
            (nome: 'A', come: '${_r!['a']}', valore: '${euro(t['prima'])} €', forte: false),
            (nome: 'B', come: '${_r!['b']}', valore: '${euro(t['dopo'])} €', forte: false),
            (nome: 'In più', come: null, valore: '${euro(t['in_piu'])} €', forte: false),
            (nome: 'In meno', come: null, valore: '${euro(t['in_meno'])} €', forte: false),
            (
              nome: 'Differenza',
              come: t['scostamento'] == null ? null : '${euro(t['scostamento'])}% su A',
              valore: '${euro(t['differenza'])} €',
              forte: true,
            ),
          ]),
          const Divider(height: 24),
          if (elencoDi(_r!['righe']).isEmpty) const Text('Nessuna differenza.'),
          for (final r in elencoDi(_r!['righe']))
            ListTile(
              contentPadding: EdgeInsets.zero,
              title: Text('${r['codice']} – ${r['descrizione']}', maxLines: 2, overflow: TextOverflow.ellipsis),
              subtitle: Text([
                '${stati[r['stato']] ?? r['stato']}',
                if ('${r['categoria']}'.isNotEmpty) '${r['categoria']}',
                'quantità ${euro(r['quantita_a'])} → ${euro(r['quantita_b'])} ${r['um']}',
                if (r['prezzo_a'] != null && r['prezzo_b'] != null && r['prezzo_a'] != r['prezzo_b']) 'prezzo ${euro(r['prezzo_a'])} → ${euro(r['prezzo_b'])}',
                if (r['scostamento'] != null) '${euro(r['scostamento'])}%',
              ].join(' · ')),
              trailing: Text('${euro(r['differenza'])} €'),
            ),
        ],
      ]),
      azioni: [
        ScaricaTabella.mappe(titolo: 'Quadro di raffronto', elenco: elencoDi(_r?['righe']), colonne: {
          'Codice': 'codice', 'Descrizione': 'descrizione', 'Categoria': 'categoria', 'U.M.': 'um', 'Esito': (r) => stati[r['stato']] ?? r['stato'],
          'Quantità A': (r) => numero(r['quantita_a']), 'Quantità B': (r) => numero(r['quantita_b']), 'Prezzo A': (r) => numero(r['prezzo_a']),
          'Prezzo B': (r) => numero(r['prezzo_b']), 'Differenza €': (r) => numero(r['differenza']),
        }),
        for (final (f, n) in const [('pdf', 'PDF'), ('xlsx', 'Excel'), ('ods', 'LibreOffice')])
          AzioneModifica(child: OutlinedButton(onPressed: _r == null ? null : () => _scarica(f), child: Text(n))),
      ],
    );
  }
}
