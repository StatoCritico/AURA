import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comune/avviso_costruzione.dart';
import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../scarica_tabella.dart';
import '../energia/sottoschede.dart' show numeroItaliano;
import '../permessi.dart';

const percorsoAffitti = '/api/v1/affitti';

/// Una casella a discesa sopra il rapporto: il valore scelto va nella query [nome].
class FiltroRapporto {
  const FiltroRapporto(this.nome, this.etichetta, this.voci, this.iniziale);

  final String nome;
  final String etichetta;
  final Map<String, String> voci; // valore → testo
  final String iniziale;

  /// Anni attorno a quello corrente, dal più recente.
  static FiltroRapporto anno({int avanti = 1, int indietro = 5}) {
    final a = DateTime.now().year;
    return FiltroRapporto('anno', 'Anno', {for (var i = a + avanti; i >= a - indietro; i--) '$i': '$i'}, '$a');
  }
}

/// Azione sul rapporto (es. «Crea le rate»): riceve le righe scelte e i filtri; true = ricarica.
class AzioneRapporto {
  const AzioneRapporto(this.etichetta, this.icona, this.esegui, {this.sceglibile, this.conVuoto = false});

  final String etichetta;
  final IconData icona;
  final Future<bool> Function(BuildContext context, List<Map<String, dynamic>> righe, Map<String, String> filtri) esegui;

  /// Se c'è, le righe hanno la casella di scelta e questa dice quali si possono scegliere; altrimenti l'azione le prende tutte.
  final bool Function(Map<String, dynamic> riga)? sceglibile;

  /// Attiva solo se il rapporto è vuoto (es. scrivere le prime regole).
  final bool conVuoto;
}

/// Tabella calcolata dal server: messaggio, colonne e righe di `<base>/<percorso>` (senza [base], di Affitti), con «Aggiorna» e «Excel».
class Rapporto extends StatefulWidget {
  const Rapporto(this.percorso, {super.key, this.filtri = const [], this.azione, this.altreAzioni = const [], this.suRiga, this.vuoto = 'Niente da mostrare.',
      this.base = percorsoAffitti, this.titolo});

  final String percorso;
  final List<FiltroRapporto> filtri;
  final AzioneRapporto? azione;

  /// Altri pulsanti sulle righe scelte: attivi se tutte le righe scelte vanno bene per la loro [AzioneRapporto.sceglibile].
  final List<AzioneRapporto> altreAzioni;
  final String base;

  /// Nome del file scaricato (senza, il percorso).
  final String? titolo;
  final void Function(Map<String, dynamic> riga)? suRiga;
  final String vuoto;

  @override
  State<Rapporto> createState() => _RapportoState();
}

class _RapportoState extends State<Rapporto> {
  late final Map<String, String> _filtri = {for (final f in widget.filtri) f.nome: f.iniziale};
  final Set<int> _scelte = {}; // posizioni delle righe
  late Future<Map<String, dynamic>> _dati = _carica();
  bool _lavoro = false;

  Future<Map<String, dynamic>> _carica() =>
      context.read<ApiClient>().get('${widget.base}/${widget.percorso}', query: {..._filtri}).then((r) => r as Map<String, dynamic>);

  void _ricarica() => setState(() {
        _scelte.clear();
        _dati = _carica();
      });

  Future<void> _esegui(AzioneRapporto a, List<Map<String, dynamic>> righe) async {
    final scelte = a.sceglibile == null ? righe : [for (final i in _scelte) righe[i]];
    setState(() => _lavoro = true);
    try {
      if (await a.esegui(context, scelte, _filtri) && mounted) _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  static String testo(Object? v, String tipo) => switch (tipo) {
        _ when v == null || v == '' => '–',
        'data' => formatData(v),
        'euro' => '${numeroItaliano(v)} €',
        'percento' => '${numeroItaliano(v)}%',
        'numero' => numeroItaliano(v),
        _ => '$v',
      };

  Color? _colore(BuildContext context, Map<String, dynamic> r) {
    final c = Theme.of(context).colorScheme;
    if (r['gravita'] == 'alta' || r['giorni'] is num && (r['giorni'] as num) < 0) return c.error;
    return null;
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _ricarica,
        builder: (context, d) {
          final colonne = (d['colonne'] as List).cast<Map<String, dynamic>>();
          final righe = (d['righe'] as List).cast<Map<String, dynamic>>();
          final a = widget.azione;
          final azioni = [?a, ...widget.altreAzioni];
          final sceglibili = [for (final (i, r) in righe.indexed) if (azioni.any((x) => x.sceglibile?.call(r) ?? false)) i];
          bool attiva(AzioneRapporto x) =>
              !_lavoro && (x.conVuoto ? righe.isEmpty : x.sceglibile == null ? righe.isNotEmpty : _scelte.isNotEmpty && _scelte.every((i) => x.sceglibile!(righe[i])));
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
              child: Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                for (final f in widget.filtri)
                  Row(mainAxisSize: MainAxisSize.min, children: [
                    Text('${f.etichetta}: '),
                    DropdownButton<String>(
                      key: ValueKey('filtro-${f.nome}'),
                      value: _filtri[f.nome],
                      items: [for (final v in f.voci.entries) DropdownMenuItem(value: v.key, child: Text(v.value))],
                      onChanged: (v) {
                        _filtri[f.nome] = v!;
                        _ricarica();
                      },
                    ),
                  ]),
                if (a != null)
                  AzioneModifica(
                    child: FilledButton.icon(
                      key: const ValueKey('azione-rapporto'),
                      icon: Icon(a.icona),
                      label: Text(a.sceglibile == null || _scelte.isEmpty ? a.etichetta : '${a.etichetta} (${_scelte.length})'),
                      onPressed: attiva(a) ? () => _esegui(a, righe) : null,
                    ),
                  ),
                for (final x in widget.altreAzioni)
                  AzioneModifica(
                    child: OutlinedButton.icon(
                      key: ValueKey('azione-${x.etichetta}'),
                      icon: Icon(x.icona),
                      label: Text(x.etichetta),
                      onPressed: attiva(x) ? () => _esegui(x, righe) : null,
                    ),
                  ),
                ScaricaTabella.mappe(titolo: widget.titolo ?? 'affitti ${widget.percorso.replaceAll('/', ' ')}', elenco: righe, colonne: {
                  for (final c in colonne) '${c['etichetta']}': '${c['campo']}',
                }),
                IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh, size: 20), onPressed: _ricarica),
              ]),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 0, 12, 8),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('${d['messaggio']}', style: Theme.of(context).textTheme.bodySmall),
                AvvisoCostruzione(d['in_costruzione']),
              ]),
            ),
            const Divider(height: 1),
            Expanded(
              child: righe.isEmpty
                  ? Center(child: Padding(padding: const EdgeInsets.all(24), child: Text(widget.vuoto, textAlign: TextAlign.center)))
                  : LayoutBuilder(
                      builder: (context, spazio) => SingleChildScrollView(
                        child: SingleChildScrollView(
                          scrollDirection: Axis.horizontal,
                          child: ConstrainedBox(
                            constraints: BoxConstraints(minWidth: spazio.maxWidth),
                            child: TabellaLettura(DataTable(
                              headingRowHeight: 36,
                              dataRowMinHeight: 30,
                              dataRowMaxHeight: double.infinity,
                              columnSpacing: 20,
                              showCheckboxColumn: sceglibili.isNotEmpty,
                              onSelectAll: sceglibili.isEmpty
                                  ? null
                                  : (v) => setState(() {
                                        _scelte.clear();
                                        if (v == true) _scelte.addAll(sceglibili);
                                      }),
                              columns: [
                                for (final c in colonne)
                                  DataColumn(label: Text('${c['etichetta']}'), numeric: const {'euro', 'numero', 'percento'}.contains(c['tipo'])),
                              ],
                              rows: [
                                for (final (i, r) in righe.indexed)
                                  DataRow(
                                    selected: _scelte.contains(i),
                                    onSelectChanged: sceglibili.isNotEmpty
                                        ? (sceglibili.contains(i) ? (v) => setState(() => v == true ? _scelte.add(i) : _scelte.remove(i)) : null)
                                        : widget.suRiga == null
                                            ? null
                                            : (_) => widget.suRiga!(r),
                                    cells: [
                                      for (final (n, c) in colonne.indexed)
                                        DataCell(Padding(padding: const EdgeInsets.symmetric(vertical: 6), child: ConstrainedBox(
                                          constraints: const BoxConstraints(maxWidth: 380),
                                          child: Text(testo(r[c['campo']], '${c['tipo']}'),
                                              maxLines: 3,
                                              overflow: TextOverflow.ellipsis,
                                              style: n < 2 ? TextStyle(color: _colore(context, r)) : null),
                                        ))),
                                    ],
                                  ),
                              ],
                            )),
                          ),
                        ),
                      ),
                    ),
            ),
          ]);
        },
      );
}
