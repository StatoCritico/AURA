import 'package:flutter/material.dart';

import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../scarica_tabella.dart' hide numero;
import 'comune.dart';
import 'lavori_comune.dart';
import 'prezzari_comune.dart';

const baseComputiIfc = '$baseContabilita/computi-ifc', baseComputiPiante = '$baseContabilita/computi-piante';

/// Che cosa cambia nel computo con una versione nuova del modello o della pianta, prima di confermare. La stessa finestra per le due
/// origini: le righe corrette a mano restano com'erano e si vedono. Restituisce il computo aggiornato.
class FinestraConfrontoOrigini extends StatefulWidget {
  const FinestraConfrontoOrigini({super.key, required this.titolo, required this.confronto, required this.applica, this.tutte, this.sopra = const [], this.soloLettura = false});

  final String titolo;
  final Dati confronto;

  /// Conferma: manda all'API la firma di ciò che si è visto.
  final Future<Dati> Function() applica;

  /// Il confronto con tutte le righe, per scaricarlo, quando a video ce n'è solo una parte.
  final Future<Dati> Function()? tutte;

  /// Notizie proprie dell'origine (locali nuovi, layer...).
  final List<Widget> sopra;
  final bool soloLettura;

  @override
  State<FinestraConfrontoOrigini> createState() => _FinestraConfrontoOriginiState();
}

class _FinestraConfrontoOriginiState extends State<FinestraConfrontoOrigini> {
  bool _lavoro = false;

  Map get _stati => (widget.confronto['stati'] as Map?) ?? const {};

  Future<void> _conferma() async {
    setState(() => _lavoro = true);
    try {
      final r = await widget.applica();
      if (mounted) Navigator.pop(context, r);
    } catch (e) {
      if (mounted) {
        setState(() => _lavoro = false);
        mostraErrore(context, e);
      }
    }
  }

  static final _colonneVoci = <String, Object>{
    'Voce': 'voce', 'Codice': 'codice', 'Descrizione': 'descrizione', 'U.M.': 'um', 'Quantità prima': _numeroDi('quantita_prima'), 'Quantità dopo': _numeroDi('quantita_dopo'), //
    'Differenza': _numeroDi('differenza_quantita'), 'Importo prima €': _numeroDi('importo_prima'), 'Importo dopo €': _numeroDi('importo_dopo'), 'Differenza €': _numeroDi('differenza_importo'), //
  };

  Iterable<Dati> _righe(Dati c) => [
        for (final v in elencoDi(c['voci'])) for (final r in elencoDi(v['righe'])) {...r, 'codice': v['codice'], 'voce': v['voce'], 'esito': _stati[r['stato']] ?? r['stato']},
      ];

  @override
  Widget build(BuildContext context) {
    final c = widget.confronto, piccolo = Theme.of(context).textTheme.bodySmall;
    final voci = elencoDi(c['voci']), avvisi = (c['avvisi'] as List?) ?? const [];
    final conteggi = {for (final e in ((c['conteggi'] as Map?) ?? const {}).entries) if (e.key != 'uguale' && (e.value as num) > 0) '${_stati[e.key] ?? e.key}': e.value};
    final cambia = c['cambia'] == true, tagliate = voci.any((v) => (v['non_mostrate'] as num? ?? 0) > 0);
    final righe = _righe(c).toList();
    return FinestraLavori(
      titolo: widget.titolo,
      larghezza: 1100,
      corpo: ListView(padding: const EdgeInsets.all(16), children: [
        Text(cambia ? 'Controlla che cosa cambia: niente è ancora salvato.' : 'Nessuna differenza: il computo corrisponde già.'),
        if (_lavoro) const Padding(padding: EdgeInsets.only(top: 8), child: LinearProgressIndicator()),
        const SizedBox(height: 12),
        if (avvisi.isNotEmpty) ElencoAvvisi([for (final a in avvisi) {'gravita': 'avviso', 'messaggio': a}]),
        ...widget.sopra,
        if (voci.isNotEmpty) ...[
          const SizedBox(height: 12),
          Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            Text('Totale: ${euro(c['totale_prima'])} € → ${euro(c['totale_dopo'])} € (${_segno(c['differenza'])} €)',
                key: const ValueKey('confronto-totale'), style: Theme.of(context).textTheme.titleMedium),
            ScaricaTabella.mappe(titolo: 'Differenze per voce', elenco: voci, colonne: _colonneVoci),
          ]),
          const SizedBox(height: 8),
          Wrap(spacing: 8, runSpacing: 4, children: [for (final e in conteggi.entries) Chip(label: Text('${e.key}: ${e.value}'), visualDensity: VisualDensity.compact)]),
          const SizedBox(height: 8),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: TabellaLettura(DataTable(columns: [
              for (final t in const ['Voce', 'Quantità prima', 'Quantità dopo', 'Differenza', 'Importo prima €', 'Importo dopo €', 'Differenza €']) DataColumn(label: Text(t), numeric: t != 'Voce'),
            ], rows: [
              for (final v in voci)
                DataRow(cells: [
                  DataCell(Text('${v['voce']}. ${v['codice']} (${v['um']})${v['senza_misure'] == true ? ', senza più misure' : ''}')),
                  DataCell(Text(euro(v['quantita_prima']))), DataCell(Text(euro(v['quantita_dopo']))), DataCell(Text(_segno(v['differenza_quantita']))), //
                  DataCell(Text(euro(v['importo_prima']))), DataCell(Text(euro(v['importo_dopo']))), DataCell(Text(_segno(v['differenza_importo']))), //
                ]),
            ])),
          ),
          const SizedBox(height: 12),
          Wrap(spacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
            Text('Righe di misura', style: Theme.of(context).textTheme.titleMedium),
            ScaricaTabella.mappe(
              titolo: 'Differenze per riga',
              elenco: righe,
              colonne: const {'Voce': 'voce', 'Codice': 'codice', 'Che cosa succede': 'esito', 'Riga': 'descrizione', 'Prima': 'prima', 'Dopo': 'dopo'},
              totale: tagliate ? righe.length + 1 : null,
              tutte: !tagliate || widget.tutte == null ? null : () async => _righe(await widget.tutte!()),
            ),
          ]),
          for (final v in voci)
            ExpansionTile(
              key: ValueKey('righe-${v['voce']}'),
              title: Text('${v['voce']}. ${v['codice']} · ${elencoDi(v['righe']).length + (v['non_mostrate'] as num? ?? 0)} righe'),
              subtitle: Text('${v['descrizione']}', maxLines: 1, overflow: TextOverflow.ellipsis),
              childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
              expandedCrossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (final r in elencoDi(v['righe'])) _riga(context, r),
                if ((v['non_mostrate'] as num? ?? 0) > 0) Text('Altre ${v['non_mostrate']} righe: si vedono scaricando la tabella.', style: piccolo),
              ],
            ),
        ],
      ]),
      azioni: [
        TextButton(onPressed: () => Navigator.pop(context), child: Text(cambia && !widget.soloLettura ? 'Annulla' : 'Chiudi')),
        if (!widget.soloLettura) FilledButton(key: const ValueKey('confronto-applica'), onPressed: cambia && !_lavoro ? _conferma : null, child: const Text('Aggiorna il computo')),
      ],
    );
  }

  Widget _riga(BuildContext context, Dati r) {
    final protetta = const ['corretta', 'corretta_senza_origine', 'ferma', 'tolta_a_mano'].contains(r['stato']);
    final e = (r['elementi'] as Map?) ?? const {};
    int n(String k) => (e[k] as List?)?.length ?? 0;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Icon(protetta ? Icons.lock_outline : r['stato'] == 'aggiunta' ? Icons.add : r['stato'] == 'tolta' ? Icons.remove : Icons.change_history, size: 18),
        const SizedBox(width: 8),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('${r['descrizione']}'),
            Text([
              '${_stati[r['stato']] ?? r['stato']}',
              if (r['prima'] != null) 'ora ${r['prima']}',
              if (r['dopo'] != null) '${protetta ? 'la fonte dice' : 'diventa'} ${r['dopo']}',
              if (e.isNotEmpty) 'elementi: ${n('aggiunti')} nuovi, ${n('tolti')} tolti, ${n('cambiati')} cambiati',
            ].join(' · '), style: Theme.of(context).textTheme.bodySmall),
          ]),
        ),
      ]),
    );
  }
}

String _segno(Object? v) => '${(num.tryParse('${v ?? ''}') ?? 0) > 0 ? '+' : ''}${euro(v)}';

num? Function(Map) _numeroDi(String k) => (r) => num.tryParse('${r[k] ?? ''}');
