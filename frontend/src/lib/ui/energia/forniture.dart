
import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comune/avviso_costruzione.dart';
import '../comuni.dart';
import '../patrimonio/pagina_tabella.dart';
import '../permessi.dart';
import 'importa.dart';
import 'moduli_adesione.dart';

const percorsoForniture = '/api/v1/energia/forniture';

/// Archivio dei contatori (energia elettrica, gas, acqua, teleriscaldamento) e dei loro consumi: griglia di
/// Patrimonio, importazione dai fogli dell'ufficio, elenco delle agevolazioni IVA e accise.
class ContatoriPagina extends StatefulWidget {
  const ContatoriPagina({super.key, this.scegli});

  /// Per le prove: file al posto della finestra di scelta.
  final Future<FileScelto?> Function()? scegli;

  @override
  State<ContatoriPagina> createState() => _ContatoriPaginaState();
}

class _ContatoriPaginaState extends State<ContatoriPagina> with SingleTickerProviderStateMixin {
  late final TabController _sotto = TabController(length: 2, vsync: this, animationDuration: Duration.zero);
  int _versione = 0; // dopo un'importazione le griglie si ricaricano

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  void _ricarica() => setState(() => _versione++);

  /// Il file va a fornitori e dogane: le sedi in costruzione non ci sono, e si dice qui.
  Future<void> _agevolazioni() async {
    final api = context.read<ApiClient>();
    await salvaFile(api, '$percorsoForniture/agevolazioni', 'agevolazioni.xlsx');
    Object? r;
    try {
      r = await api.get(percorsoInCostruzione);
    } catch (_) {
      return; // il file c'è già
    }
    final codici = r is Map ? (r['codici'] as List? ?? const []) : const [];
    if (mounted && codici.isNotEmpty) mostraMessaggio(context, 'L\'elenco non comprende sedi e padiglioni in costruzione: ${codici.join(', ')}');
  }

  Future<void> _importaConsumi() async {
    final file = await (widget.scegli?.call() ?? scegliFile(const ['xlsx', 'xls', 'xlsm', 'csv']));
    if (file == null || !mounted) return;
    final api = context.read<ApiClient>();
    final fatto = await showDialog<bool>(
      context: context,
      builder: (_) => PointerInterceptor(child: FinestraConsumi(api: api, file: file)),
    );
    if (fatto == true && mounted) _ricarica();
  }

  @override
  Widget build(BuildContext context) {
    const schede = [
      Scheda.testo('Contatori'),
      Scheda.testo('Consumi', suggerimento: 'Consumi per mese o per anno (mese 0), in sola lettura: si importano'),
    ];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
        child: Wrap(spacing: 8, runSpacing: 8, children: [
          AzioneModifica(child: ImportaEnergia(suImportato: _ricarica, scegli: widget.scegli)),
          AzioneModifica(
            child: OutlinedButton.icon(
              key: const ValueKey('importa-consumi'),
              icon: const Icon(Icons.stacked_line_chart),
              label: const Text('Importa i consumi'),
              onPressed: _importaConsumi,
            ),
          ),
          AzioneModifica(
            child: OutlinedButton.icon(
              key: const ValueKey('agevolazioni'),
              icon: const Icon(Icons.download_outlined),
              label: const Text('Elenco delle agevolazioni'),
              onPressed: _agevolazioni,
            ),
          ),
        ]),
      ),
      Expanded(
        child: TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
          PaginaTabella(
            key: ValueKey('contatori-$_versione'),
            tabella: 'energia_contatori',
            schede: schede,
            controllerSchede: _sotto,
            filtriSuperiori: const [FiltroSuperiore('sede_id', 'sedi', 'Sede')],
          ),
          PaginaTabella(
            key: ValueKey('consumi-$_versione'),
            tabella: 'energia_consumi',
            schede: schede,
            controllerSchede: _sotto,
            filtriSuperiori: const [FiltroSuperiore('contatore_id', 'energia_contatori', 'Contatore')],
          ),
        ]),
      ),
    ]);
  }
}

/// Anteprima e conferma dell'importazione dei consumi.
class FinestraConsumi extends StatefulWidget {
  const FinestraConsumi({super.key, required this.api, required this.file});

  final ApiClient api;
  final FileScelto file;

  @override
  State<FinestraConsumi> createState() => _FinestraConsumiState();
}

class _FinestraConsumiState extends State<FinestraConsumi> {
  Map<String, dynamic>? _esito;
  String? _errore;
  bool _lavoro = false;

  @override
  void initState() {
    super.initState();
    _invia(false);
  }

  Future<void> _invia(bool conferma) async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await widget.api.postMultipart(
        '$percorsoForniture/consumi/importa',
        campi: {'conferma': conferma ? '1' : '0'},
        campoFile: 'file',
        bytes: widget.file.bytes,
        nomeFile: widget.file.name,
      ) as Map<String, dynamic>;
      if (mounted) setState(() => _esito = r);
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final e = _esito;
    final tema = Theme.of(context);
    final applicata = e?['applicata'] == true;
    final c = (e?['conteggi'] as Map?) ?? const {};
    final mancanti = ((e?['contatori_mancanti'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final anni = <String, List<String>>{};
    for (final a in ((e?['anni'] as List?) ?? const []).cast<Map<String, dynamic>>()) {
      (anni['${a['vettore']}'] ??= []).add('${a['anno']} (${a['righe']})');
    }
    final daSalvare = ((c['nuove'] ?? 0) as num) + ((c['aggiornate'] ?? 0) as num);
    return AlertDialog(
      title: Text(applicata ? 'Consumi importati' : 'Consumi da ${widget.file.name}'),
      content: SizedBox(
        width: 640,
        child: SingleChildScrollView(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
            if (_lavoro) const LinearProgressIndicator(),
            if (_errore != null) Text(_errore!, style: TextStyle(color: tema.colorScheme.error)),
            if (e != null) ...[
              Text('${c['nuove']} nuovi · ${c['aggiornate']} da aggiornare · ${c['invariate']} invariati · '
                  '${c['senza_contatore']} di punti che non sono fra i contatori'),
              for (final a in anni.entries) Text('${a.key}: ${a.value.join(', ')}'),
              if (mancanti.isNotEmpty) ...[
                const SizedBox(height: 12),
                Text('Contatori mancanti (importali prima con «Importa da Excel o CSV»)', style: tema.textTheme.titleSmall),
                Text([for (final m in mancanti.take(60)) '${m['codice']}'].join(', ') +
                    (mancanti.length > 60 ? ' e altri ${mancanti.length - 60}' : '')),
              ],
              if ((e['avvisi'] as List).isNotEmpty) ...[
                const SizedBox(height: 12),
                Text('Avvisi', style: tema.textTheme.titleSmall),
                for (final a in e['avvisi'] as List) Text('$a'),
              ],
            ],
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, applicata), child: Text(applicata ? 'Chiudi' : 'Annulla')),
        if (!applicata)
          FilledButton(
            key: const ValueKey('conferma-consumi'),
            onPressed: _lavoro || e == null || daSalvare == 0 ? null : () => _invia(true),
            child: const Text('Importa'),
          ),
      ],
    );
  }
}

/// Convenzioni di fornitura, punti aderenti e moduli Excel di adesione della centrale di committenza.
class UtenzePagina extends StatefulWidget {
  const UtenzePagina({super.key});

  @override
  State<UtenzePagina> createState() => _UtenzePaginaState();
}

class _UtenzePaginaState extends State<UtenzePagina> with SingleTickerProviderStateMixin {
  late final TabController _sotto = TabController(length: 3, vsync: this, animationDuration: Duration.zero);

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    const schede = [
      Scheda.testo('Convenzioni'),
      Scheda.testo('Punti', suggerimento: 'Contatori serviti da ogni convenzione, con date e volumi'),
      Scheda.testo('Moduli di adesione', suggerimento: 'Scelta dei punti e compilazione del modulo Excel della centrale'),
    ];
    return TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
      PaginaTabella(tabella: 'energia_convenzioni', schede: schede, controllerSchede: _sotto),
      PaginaTabella(
        tabella: 'energia_convenzioni_punti',
        schede: schede,
        controllerSchede: _sotto,
        filtriSuperiori: const [FiltroSuperiore('convenzione_id', 'energia_convenzioni', 'Convenzione')],
      ),
      Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        BarraSecondaria(schede: schede, controller: _sotto),
        const Expanded(child: ModuliAdesione()),
      ]),
    ]);
  }
}

