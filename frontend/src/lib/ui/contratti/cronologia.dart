import 'package:flutter/material.dart';

import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../navigazione.dart';
import '../scarica_tabella.dart';
import 'contratti_api.dart';

/// Icona per tipo di evento della cronologia (chiavi di TIPI_EVENTO in
/// common/contratti/cronologia.py; le etichette arrivano dall'API).
const iconeEventi = <String, IconData>{
  'avvio_procedura': Icons.flag_outlined,
  'invito': Icons.forward_to_inbox_outlined,
  'offerta': Icons.request_quote_outlined,
  'controlli': Icons.fact_check_outlined,
  'affidamento': Icons.gavel_outlined,
  'atto': Icons.description_outlined,
  'stipula': Icons.handshake_outlined,
  'inizio': Icons.play_circle_outline,
  'ordine': Icons.assignment_outlined,
  'sospensione': Icons.pause_circle_outline,
  'ripresa': Icons.replay_circle_filled_outlined,
  'proroga': Icons.more_time_outlined,
  'variante': Icons.alt_route_outlined,
  'modifica': Icons.edit_note_outlined,
  'sal': Icons.stacked_bar_chart_outlined,
  'pagamento': Icons.euro_outlined,
  'subappalto': Icons.group_work_outlined,
  'ultimazione': Icons.sports_score_outlined,
  'cre': Icons.verified_outlined,
  'collaudo': Icons.task_alt_outlined,
  'fine': Icons.event_busy_outlined,
  'cambio_fase': Icons.swap_horiz_outlined,
  'intervento': Icons.construction_outlined,
  'ruolo': Icons.badge_outlined,
  'applicativo': Icons.account_tree_outlined,
  'accesso_atti': Icons.lock_open_outlined,
  'revoca': Icons.block_outlined,
  'documento': Icons.insert_drive_file_outlined,
  'scadenza': Icons.alarm_outlined,
};

/// Righe della cronologia in ordine: intestazione dell'anno, lacuna (prima dell'evento che la
/// chiude o in fondo se arriva fino a oggi) ed evento. Con [tipi] non vuoto solo quei tipi; le
/// lacune si mostrano solo senza filtro (con un filtro i vuoti non vogliono dire nulla).
List<(String, Map<String, dynamic>)> righeCronologia(Map<String, dynamic> dati, {Set<String> tipi = const {}}) {
  final eventi = (dati['eventi'] as List? ?? const []).cast<Map<String, dynamic>>();
  final lacune = (dati['lacune'] as List? ?? const []).cast<Map<String, dynamic>>();
  final filtro = tipi.isNotEmpty;
  final prima = {for (final l in lacune) if (l['prima_di'] != null) l['prima_di'] as String: l};
  final righe = <(String, Map<String, dynamic>)>[];
  Object? anno;
  for (final e in eventi) {
    if (filtro && !tipi.contains(e['tipo'])) continue;
    final lacuna = prima[e['id']];
    if (!filtro && lacuna != null) righe.add(('lacuna', lacuna));
    if (e['anno'] != anno) {
      anno = e['anno'];
      righe.add(('anno', {'anno': anno}));
    }
    righe.add(('evento', e));
  }
  if (!filtro) {
    for (final l in lacune) {
      if (l['fino_a_oggi'] == true) righe.add(('lacuna', l));
    }
  }
  return righe;
}

/// Le [righe] a video (con il filtro dei tipi) per il foglio di calcolo, con le stesse colonne del DOCX.
List<List<Object?>> foglioCronologia(List<(String, Map<String, dynamic>)> righe) => [
      for (final (tipo, r) in righe)
        if (tipo == 'lacuna')
          [null, null, 'LACUNA', 'Nessun evento documentato dal ${_giorno(r['dal'])} '
              '${r['fino_a_oggi'] == true ? 'a oggi' : 'al ${_giorno(r['al'])}'} (${r['giorni']} giorni)', null, null, null, null]
        else if (tipo == 'evento')
          [
            r['data_testo'], r['precisione'], r['tipo_etichetta'], r['descrizione'],
            [for (final f in r['fonti'] as List? ?? const []) (f as Map)['etichetta']].join('; '),
            r['affidabilita'],
            [for (final v in r['conflitto'] as List? ?? const []) (v as Map)['data_testo']].join(' / '),
            r['indicativa'] == true ? 'indicativa: verificare' : null,
          ],
    ];

/// gg/mm/aaaa da una data ISO completa (le date delle lacune sono sempre al giorno).
String _giorno(Object? iso) {
  final d = DateTime.tryParse('$iso');
  if (d == null) return '$iso';
  String due(int n) => n.toString().padLeft(2, '0');
  return '${due(d.day)}/${due(d.month)}/${d.year}';
}

/// Scheda «Cronologia» del singolo contratto (D2, progettazione/aura_cronologia.md): eventi dai
/// dati di NocoBase e di AURA e dai documenti delle cartelle di fase, raggruppati per anno, con
/// icona per tipo, fonte cliccabile (apre il documento o gli atti del contratto), evidenza di
/// conflitti tra le fonti e lacune, filtro per tipo, «Scarica» (Excel, LibreOffice, CSV) ed esportazione DOCX. Nessuna azione
/// modifica dati; con «Mostra» (sola consultazione) si consulta tutto, ma esportazioni e apertura
/// dei documenti (scaricamenti) restano visibili e disattivate, come nel resto dell'app.
class CronologiaContratto extends StatefulWidget {
  const CronologiaContratto({super.key, required this.contrattoId, this.solaLettura = false});

  final Object contrattoId;

  /// Sola consultazione decisa dalla scheda del contratto (altrimenti quella della scheda corrente).
  final bool solaLettura;

  @override
  State<CronologiaContratto> createState() => _CronologiaContrattoState();
}

class _CronologiaContrattoState extends State<CronologiaContratto> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  late Future<Map<String, dynamic>> _dati = _api.cronologia(widget.contrattoId, sogliaLacune: _soglia);
  final Set<String> _tipi = {};
  int _soglia = 90;

  void _ricarica() => setState(() => _dati = _api.cronologia(widget.contrattoId, sogliaLacune: _soglia));

  Future<void> _esporta(String formato) => salvaFile(
        _api.api,
        _api.percorsoCronologia(widget.contrattoId),
        'cronologia.$formato',
        query: {'formato': formato, 'soglia_lacune': '$_soglia'},
      );

  /// Apre la fonte: il documento della cartella del contratto, oppure gli atti del contratto.
  Future<void> _apriFonte(Map<String, dynamic> f) async {
    if (f['tipo'] == 'file' && f['percorso'] != null) {
      await salvaFile(_api.api, _api.percorsoFileCronologia(widget.contrattoId), '${f['percorso']}'.split('/').last,
          query: {'percorso': '${f['percorso']}'});
    } else if (f['tipo'] == 'atto') {
      if (!NavigazioneAura.istanza.collegata) {
        mostraMessaggio(context, 'Il collegamento con Atti non è attivo');
        return;
      }
      NavigazioneAura.istanza.vai('atti', scheda: 'I miei atti', parametri: {'contratto_id': '${widget.contrattoId}'});
    }
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _ricarica,
        builder: (context, dati) {
          final tema = Theme.of(context);
          final riepilogo = dati['riepilogo'] as Map<String, dynamic>? ?? const {};
          final tipi = (dati['tipi'] as List? ?? const []).cast<Map<String, dynamic>>();
          final avvisi = (dati['avvisi'] as List? ?? const []).cast<String>();
          final righe = righeCronologia(dati, tipi: _tipi);
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
              child: Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                Text('${riepilogo['eventi'] ?? 0} eventi', style: tema.textTheme.titleSmall),
                _Contatore(Icons.warning_amber_outlined, '${riepilogo['conflitti'] ?? 0} conflitti',
                    attivo: (riepilogo['conflitti'] ?? 0) > 0, colore: tema.colorScheme.error),
                _Contatore(Icons.hourglass_empty, '${riepilogo['lacune'] ?? 0} lacune', attivo: (riepilogo['lacune'] ?? 0) > 0),
                _Contatore(Icons.alarm_outlined, '${riepilogo['scadenze'] ?? 0} scadenze indicative',
                    attivo: (riepilogo['scadenze'] ?? 0) > 0),
                DropdownButton<int>(
                  value: _soglia,
                  underline: const SizedBox.shrink(),
                  items: [
                    for (final g in const [30, 60, 90, 180, 365])
                      DropdownMenuItem(value: g, child: Text('Lacune oltre $g giorni')),
                  ],
                  onChanged: (g) {
                    if (g == null) return;
                    _soglia = g;
                    _ricarica();
                  },
                ),
                ScaricaTabella(
                  titolo: 'Cronologia del contratto ${(dati['contratto'] as Map?)?['codice'] ?? ''}'.trim(),
                  consultazione: widget.solaLettura ? true : null,
                  intestazioni: const ['Data', 'Precisione', 'Tipo', 'Descrizione', 'Fonte', 'Affidabilità', 'Conflitto', 'Note'],
                  righe: () => foglioCronologia(righe),
                ),
                AzioneModifica(
                  consultazione: widget.solaLettura ? true : null,
                  child: OutlinedButton.icon(
                    onPressed: () => _esporta('docx'),
                    icon: const Icon(Icons.description_outlined),
                    label: const Text('Esporta DOCX'),
                  ),
                ),
                IconButton(tooltip: 'Aggiorna', onPressed: _ricarica, icon: const Icon(Icons.refresh)),
              ]),
            ),
            if (tipi.isNotEmpty)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
                child: Wrap(spacing: 6, runSpacing: 6, children: [
                  for (final t in tipi)
                    FilterChip(
                      avatar: Icon(iconeEventi[t['tipo']] ?? Icons.circle_outlined, size: 18),
                      label: Text('${t['etichetta']} (${t['conteggio']})'),
                      selected: _tipi.contains(t['tipo']),
                      onSelected: (si) => setState(() => si ? _tipi.add(t['tipo'] as String) : _tipi.remove(t['tipo'])),
                    ),
                  if (_tipi.isNotEmpty)
                    TextButton(onPressed: () => setState(_tipi.clear), child: const Text('Tutti i tipi')),
                ]),
              ),
            for (final a in avvisi)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 2),
                child: Text.rich(TextSpan(children: [
                  const WidgetSpan(child: Icon(Icons.info_outline, size: 16)),
                  TextSpan(text: ' $a'),
                ]), style: tema.textTheme.bodySmall),
              ),
            Expanded(
              child: righe.isEmpty
                  ? const Center(child: Text('Nessun evento con una fonte: mancano date nei dati e documenti nella cartella'))
                  : ListView.builder(
                      padding: const EdgeInsets.fromLTRB(16, 4, 16, 16),
                      itemCount: righe.length + 1,
                      itemBuilder: (context, i) {
                        if (i == righe.length) {
                          return Padding(
                            padding: const EdgeInsets.only(top: 12),
                            child: Text('${dati['avvertenza'] ?? ''}', style: tema.textTheme.bodySmall),
                          );
                        }
                        final (tipo, r) = righe[i];
                        return switch (tipo) {
                          'anno' => Padding(
                              padding: const EdgeInsets.fromLTRB(0, 16, 0, 4),
                              child: Semantics(header: true, child: Text('${r['anno']}', style: tema.textTheme.titleLarge)),
                            ),
                          'lacuna' => _Lacuna(lacuna: r),
                          _ => _Evento(evento: r, onFonte: _apriFonte, solaLettura: widget.solaLettura),
                        };
                      },
                    ),
            ),
          ]);
        },
      );
}

class _Contatore extends StatelessWidget {
  const _Contatore(this.icona, this.testo, {required this.attivo, this.colore});

  final IconData icona;
  final String testo;
  final bool attivo;
  final Color? colore;

  @override
  Widget build(BuildContext context) {
    final c = attivo ? (colore ?? Theme.of(context).colorScheme.primary) : Theme.of(context).disabledColor;
    return Row(mainAxisSize: MainAxisSize.min, children: [Icon(icona, size: 18, color: c), const SizedBox(width: 4), Text(testo)]);
  }
}

/// Periodo senza eventi oltre la soglia: una banda grigia tra gli eventi.
class _Lacuna extends StatelessWidget {
  const _Lacuna({required this.lacuna});

  final Map<String, dynamic> lacuna;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final fino = lacuna['fino_a_oggi'] == true ? 'a oggi' : 'al ${_giorno(lacuna['al'])}';
    return Container(
      margin: const EdgeInsets.symmetric(vertical: 4),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      decoration: BoxDecoration(
        color: tema.colorScheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(6),
      ),
      child: Row(children: [
        const Icon(Icons.hourglass_empty, size: 18),
        const SizedBox(width: 8),
        Expanded(
          child: Text('Lacuna: nessun evento documentato dal ${_giorno(lacuna['dal'])} $fino (${lacuna['giorni']} giorni)'),
        ),
      ]),
    );
  }
}

/// Un evento: data (con la sua precisione), icona e tipo, descrizione, fonti cliccabili con
/// l'affidabilità e, se le fonti non concordano, tutte le date del conflitto.
class _Evento extends StatelessWidget {
  const _Evento({required this.evento, required this.onFonte, required this.solaLettura});

  final Map<String, dynamic> evento;
  final Future<void> Function(Map<String, dynamic>) onFonte;
  final bool solaLettura;

  static const _affidabilita = {'alta': 'dato strutturato', 'media': 'data nel documento', 'bassa': 'poco affidabile'};

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final e = evento;
    final fonti = (e['fonti'] as List? ?? const []).cast<Map<String, dynamic>>();
    final conflitto = (e['conflitto'] as List? ?? const []).cast<Map<String, dynamic>>();
    final indicativa = e['indicativa'] == true;
    final debole = e['affidabilita'] == 'bassa' && !indicativa;
    final errore = tema.colorScheme.error;
    return Card(
      margin: const EdgeInsets.symmetric(vertical: 3),
      shape: conflitto.isEmpty
          ? null
          : RoundedRectangleBorder(side: BorderSide(color: errore, width: 1.5), borderRadius: BorderRadius.circular(12)),
      child: Padding(
        padding: const EdgeInsets.all(10),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          SizedBox(
            width: 110,
            child: Text('${e['data_testo']}',
                style: tema.textTheme.titleSmall?.copyWith(
                    fontStyle: e['precisione'] == 'giorno' ? null : FontStyle.italic,
                    color: debole ? tema.disabledColor : null)),
          ),
          Tooltip(
            message: '${e['tipo_etichetta']}',
            child: Icon(iconeEventi[e['tipo']] ?? Icons.circle_outlined,
                color: indicativa ? tema.colorScheme.tertiary : tema.colorScheme.primary),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text.rich(TextSpan(children: [
                TextSpan(text: '${e['tipo_etichetta']}', style: tema.textTheme.labelLarge),
                if (e['fase'] != null) TextSpan(text: ' · fase ${e['fase']}', style: tema.textTheme.labelSmall),
                if (e['futura'] == true && !indicativa) TextSpan(text: ' · prevista', style: tema.textTheme.labelSmall),
                if (indicativa)
                  TextSpan(text: ' · indicativa: verificare', style: tema.textTheme.labelSmall?.copyWith(color: tema.colorScheme.tertiary)),
              ])),
              Text('${e['descrizione']}'),
              if (conflitto.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text.rich(TextSpan(children: [
                    WidgetSpan(child: Icon(Icons.warning_amber_outlined, size: 16, color: errore)),
                    TextSpan(
                      text: ' Le fonti indicano date diverse: '
                          '${conflitto.map((v) => '${v['data_testo']} (${(v['fonti'] as List).map((i) => fonti[i as int]['etichetta']).join('; ')})').join(' · ')}',
                      style: TextStyle(color: errore),
                    ),
                  ])),
                ),
              const SizedBox(height: 4),
              Wrap(spacing: 6, runSpacing: 4, children: [
                for (final f in fonti)
                  if (f['tipo'] == 'file')
                    // aprire il documento è uno scaricamento: con «Mostra» disattivato
                    AzioneModifica(consultazione: solaLettura ? true : null, child: _Fonte(fonte: f, onTap: () => onFonte(f)))
                  else
                    _Fonte(fonte: f, onTap: f['tipo'] == 'atto' ? () => onFonte(f) : null),
              ]),
              if (debole)
                Text('Data ricavata dalla data di modifica del file: ${_affidabilita['bassa']}',
                    style: tema.textTheme.bodySmall?.copyWith(color: tema.disabledColor)),
            ]),
          ),
        ]),
      ),
    );
  }
}

class _Fonte extends StatelessWidget {
  const _Fonte({required this.fonte, this.onTap});

  final Map<String, dynamic> fonte;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final f = fonte;
    final icona = switch (f['tipo']) {
      'file' => Icons.attach_file,
      'atto' => Icons.description_outlined,
      'calcolo' => Icons.calculate_outlined,
      'testo' => Icons.format_quote_outlined,
      _ => Icons.table_chart_outlined,
    };
    final dettagli = [
      'Affidabilità: ${f['affidabilita']} (${_Evento._affidabilita[f['affidabilita']] ?? ''})',
      if (f['data_testo'] != null) 'Data della fonte: ${f['data_testo']}',
      if (f['nota'] != null) '${f['nota']}',
      if (f['frase'] != null) '«${f['frase']}»',
    ].join('\n');
    return Tooltip(
      message: dettagli,
      child: onTap == null
          ? Chip(
              avatar: Icon(icona, size: 16),
              label: Text('${f['etichetta']}', overflow: TextOverflow.ellipsis),
              visualDensity: VisualDensity.compact,
            )
          : ActionChip(
              avatar: Icon(icona, size: 16),
              label: Text('${f['etichetta']}', overflow: TextOverflow.ellipsis),
              tooltip: f['tipo'] == 'file' ? 'Apri il documento' : 'Apri gli atti del contratto',
              onPressed: onTap,
              visualDensity: VisualDensity.compact,
            ),
    );
  }
}
