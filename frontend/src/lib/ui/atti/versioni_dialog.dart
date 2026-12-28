import 'package:flutter/material.dart';

import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'versioni_api.dart';

/// R2 (MikeOSS): finestra «Versioni» di un documento di un atto (bozza, atto caricato, verbale).
///
/// Elenco delle versioni registrate da AURA (numero, data, autore, origine, impronta SHA-256
/// abbreviata, dimensione) con le azioni Scarica, Verifica, Confronta con la precedente e
/// Ripristina (con conferma). Una versione nasce solo quando il contenuto cambia: gli
/// scaricamenti dello stesso testo, anche in formati diversi, ne allungano l'elenco dei formati.
/// Le versioni cancellate e quelle con la copia eliminata per scadenza restano nell'elenco.
/// [ripristino]: false per i documenti che non si ripristinano (verbali).
Future<void> mostraVersioni(
  BuildContext context, {
  required String oggetto,
  required String oggettoId,
  String titolo = 'Versioni del documento',
  bool ripristino = true,
  VoidCallback? dopoRipristino,
}) {
  final consultazione = soloConsultazione(context);
  return showDialog<void>(
    context: context,
    builder: (_) => _FinestraVersioni(
      api: VersioniApi(apiDi(context), oggetto, oggettoId),
      titolo: titolo,
      ripristino: ripristino,
      consultazione: consultazione,
      dopoRipristino: dopoRipristino,
    ),
  );
}

const _origini = {
  'utente': 'Utente',
  'ia': 'IA',
  'importazione': 'Importazione',
  'sistema': 'Sistema',
};

String _dataOra(Object? valore) {
  final testo = valore?.toString() ?? '';
  final ora = testo.length >= 16 ? ' ${testo.substring(11, 16)}' : '';
  return '${formatData(valore)}$ora';
}

String _dimensione(Object? byte) {
  if (byte is! num) return '—';
  if (byte < 1024) return '$byte B';
  if (byte < 1024 * 1024) return '${(byte / 1024).toStringAsFixed(1)} KB';
  return '${(byte / (1024 * 1024)).toStringAsFixed(1)} MB';
}

class _FinestraVersioni extends StatefulWidget {
  const _FinestraVersioni({
    required this.api,
    required this.titolo,
    required this.ripristino,
    required this.consultazione,
    this.dopoRipristino,
  });

  final VersioniApi api;
  final String titolo;
  final bool ripristino;
  final bool consultazione;
  final VoidCallback? dopoRipristino;

  @override
  State<_FinestraVersioni> createState() => _FinestraVersioniState();
}

class _FinestraVersioniState extends State<_FinestraVersioni> {
  late Future<List<Map<String, dynamic>>> _versioni = widget.api.elenco();
  final Map<int, Map<String, dynamic>> _verifiche = {};
  int? _inCorso;

  void _ricarica() => setState(() => _versioni = widget.api.elenco());

  Future<void> _esegui(int numero, Future<void> Function() azione) async {
    setState(() => _inCorso = numero);
    try {
      await azione();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _inCorso = null);
    }
  }

  Future<void> _verifica(int numero) => _esegui(numero, () async {
        final esito = await widget.api.verifica(numero);
        if (!mounted) return;
        setState(() => _verifiche[numero] = esito);
        mostraMessaggio(context, 'Versione $numero: ${esito['esito']}. ${esito['messaggio'] ?? ''}');
      });

  Future<void> _confronta(int numero) async {
    Map<String, dynamic>? dati;
    await _esegui(numero, () async => dati = await widget.api.confronta(numero));
    final d = dati;
    if (d == null || !mounted) return;
    await showDialog<void>(context: context, builder: (_) => _FinestraConfronto(dati: d));
  }

  Future<void> _ripristina(Map<String, dynamic> v) async {
    final numero = v['numero'] as int;
    final ok = await conferma(
      context,
      'Ripristinare la versione $numero?',
      v['percorso'] != null
          ? 'Il file nella cartella dell\'atto torna com\'era nella versione $numero. '
              'Se nel frattempo era stato cambiato fuori da AURA, il contenuto trovato resta '
              'nella cronologia come nuova versione. Il ripristino diventa a sua volta una versione.'
          : 'La versione $numero (uno scaricamento) viene salvata come file nuovo nella cartella '
              'dell\'atto, senza sovrascrivere i file presenti. Il ripristino diventa una versione.',
    );
    if (!ok || !mounted) return;
    await _esegui(numero, () async {
      final nuova = await widget.api.ripristina(numero);
      if (!mounted) return;
      mostraMessaggio(
          context,
          nuova['nuova'] == false
              ? 'Ripristinata la versione $numero: il contenuto è uguale all\'ultima versione (${nuova['numero']})'
              : 'Ripristinata la versione $numero: ora è la versione ${nuova['numero']}');
      widget.dopoRipristino?.call();
      _ricarica();
    });
  }

  Widget _impronta(Map<String, dynamic> v) {
    final sha = v['sha256'] as String?;
    if (sha == null) {
      return const Tooltip(message: 'Versione senza impronta: non verificabile', child: Text('non verificabile'));
    }
    return Tooltip(
      message: 'SHA-256: $sha',
      child: SelectableText(sha.substring(0, 12), style: const TextStyle(fontFamily: 'monospace')),
    );
  }

  Widget? _esitoVerifica(int numero) {
    final esito = _verifiche[numero]?['esito'] as String?;
    if (esito == null) return null;
    final schema = Theme.of(context).colorScheme;
    final colore = esito == 'identico' ? Colors.green.shade700 : schema.error;
    return Text(esito, style: Theme.of(context).textTheme.bodySmall?.copyWith(color: colore, fontWeight: FontWeight.w600));
  }

  Widget _azioni(Map<String, dynamic> v, int? precedente) {
    final numero = v['numero'] as int;
    final cancellata = v['cancellata'] == true;
    if (_inCorso == numero) {
      return const SizedBox(width: 24, height: 24, child: CircularProgressIndicator(strokeWidth: 2));
    }
    return Row(mainAxisSize: MainAxisSize.min, children: [
      IconButton(
        tooltip: 'Scarica',
        icon: const Icon(Icons.download),
        onPressed: cancellata || v['ripristinabile'] != true
            ? null
            : () => _esegui(numero, () => widget.api.scarica(v)),
      ),
      IconButton(
        tooltip: 'Verifica l\'impronta',
        icon: const Icon(Icons.verified_outlined),
        onPressed: v['verificabile'] == true ? () => _verifica(numero) : null,
      ),
      IconButton(
        tooltip: 'Confronta con la precedente',
        icon: const Icon(Icons.compare_arrows),
        onPressed: precedente == null || v['ripristinabile'] != true ? null : () => _confronta(numero),
      ),
      if (widget.ripristino)
        AzioneModifica(
          consultazione: widget.consultazione,
          child: IconButton(
            tooltip: 'Ripristina questa versione',
            icon: const Icon(Icons.restore),
            onPressed: v['ripristinabile'] == true && !widget.consultazione ? () => _ripristina(v) : null,
          ),
        ),
    ]);
  }

  Widget _tabella(List<Map<String, dynamic>> versioni) {
    final tema = Theme.of(context);
    final grigio = TextStyle(color: tema.disabledColor);
    // la precedente utilizzabile per il confronto (non cancellata, con la copia)
    int? precedenteDi(int i) {
      for (var j = i + 1; j < versioni.length; j++) {
        if (versioni[j]['cancellata'] != true && versioni[j]['ripristinabile'] == true) {
          return versioni[j]['numero'] as int;
        }
      }
      return null;
    }

    return Column(crossAxisAlignment: CrossAxisAlignment.end, mainAxisSize: MainAxisSize.min, children: [
      ScaricaTabella(
        titolo: 'Versioni del documento',
        consultazione: widget.consultazione ? true : null,
        intestazioni: const ['N.', 'Data', 'File', 'Autore', 'Origine', 'Impronta SHA-256', 'Dimensione (byte)', 'Formati', 'Nota', 'Cancellata il'],
        righe: () => [
          for (final v in versioni)
            [v['numero'], v['created_at'], v['nome_file'], v['autore'], _origini[v['origine']] ?? v['origine'], v['sha256'], v['dimensione'],
              (v['formati'] as List? ?? const []).join(', '), v['nota'], v['cancellata_il']],
        ],
      ),
      SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: TabellaLettura(DataTable(
        columnSpacing: 16,
        horizontalMargin: 8,
        columns: const [
          DataColumn(label: Text('N.'), numeric: true),
          DataColumn(label: Text('Data')),
          DataColumn(label: Text('Autore e origine')),
          DataColumn(label: Text('Impronta')),
          DataColumn(label: Text('Dimensione e formati'), numeric: true),
          DataColumn(label: Text('Azioni')),
        ],
        rows: [
          for (final (i, v) in versioni.indexed)
            DataRow(cells: [
              DataCell(Text('${v['numero']}', style: v['cancellata'] == true ? grigio : null)),
              DataCell(Tooltip(
                message: [
                  '${v['nome_file']}',
                  if (v['percorso'] != null) 'Nella cartella: ${v['percorso']}' else 'Non salvato nella cartella',
                  if (v['nota'] != null) '${v['nota']}',
                  if ((v['formati'] as List?)?.isNotEmpty ?? false) 'Formati prodotti: ${(v['formati'] as List).join(', ')}',
                  if (v['cancellata'] == true) 'Cancellata il ${_dataOra(v['cancellata_il'])}',
                  if (v['copia_eliminata'] == true) 'Copia eliminata per scadenza il ${_dataOra(v['copia_eliminata_il'])}',
                ].join('\n'),
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(_dataOra(v['created_at']), style: v['cancellata'] == true ? grigio : null),
                    if (v['cancellata'] == true)
                      Text('cancellata', style: tema.textTheme.bodySmall?.copyWith(color: tema.colorScheme.error))
                    else if (v['copia_eliminata'] == true)
                      Text('copia eliminata per scadenza', style: tema.textTheme.bodySmall?.copyWith(color: tema.disabledColor))
                    else if (v['nota'] != null)
                      SizedBox(
                        width: 200,
                        child: Text('${v['nota']}', style: tema.textTheme.bodySmall, overflow: TextOverflow.ellipsis),
                      ),
                  ],
                ),
              )),
              DataCell(Column(
                mainAxisAlignment: MainAxisAlignment.center,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('${v['autore'] ?? '—'}'),
                  Text(_origini[v['origine']] ?? '${v['origine']}', style: tema.textTheme.bodySmall),
                ],
              )),
              DataCell(Column(
                mainAxisAlignment: MainAxisAlignment.center,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [_impronta(v), ?_esitoVerifica(v['numero'] as int)],
              )),
              DataCell(Column(
                mainAxisAlignment: MainAxisAlignment.center,
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Text(_dimensione(v['dimensione'])),
                  Text(((v['formati'] as List?) ?? [v['formato'] ?? '']).join(' · ').toUpperCase(),
                      style: tema.textTheme.bodySmall),
                ],
              )),
              DataCell(_azioni(v, precedenteDi(i))),
            ]),
        ],
      )),
      ),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text(widget.titolo),
      content: SizedBox(
        width: 1040,
        height: 480,
        child: Caricamento<List<Map<String, dynamic>>>(
          future: _versioni,
          riprova: _ricarica,
          builder: (context, versioni) => versioni.isEmpty
              ? const Center(
                  child: Text('Nessuna versione: si registra quando AURA salva o scarica il documento e il suo contenuto è cambiato.'),
                )
              : SingleChildScrollView(child: _tabella(versioni)),
        ),
      ),
      actions: [
        TextButton.icon(onPressed: _ricarica, icon: const Icon(Icons.refresh), label: const Text('Aggiorna')),
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi')),
      ],
    );
  }
}

/// Confronto a righe tra due versioni: righe tolte in rosso, aggiunte in verde, le parti uguali
/// lontane dalle modifiche riassunte con «…».
class _FinestraConfronto extends StatelessWidget {
  const _FinestraConfronto({required this.dati});

  final Map<String, dynamic> dati;

  @override
  Widget build(BuildContext context) {
    final righe = (dati['righe'] as List).cast<Map<String, dynamic>>();
    final mono = Theme.of(context).textTheme.bodySmall?.copyWith(fontFamily: 'monospace');
    return AlertDialog(
      title: Text('Versione ${dati['da']} → versione ${dati['a']}'),
      content: SizedBox(
        width: 900,
        height: 520,
        child: dati['identici'] == true
            ? const Center(child: Text('Il testo delle due versioni è identico.'))
            : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('${dati['aggiunte']} righe aggiunte, ${dati['tolte']} tolte'
                    '${dati['troncato'] == true ? ' (confronto troncato)' : ''}'),
                const SizedBox(height: 8),
                Expanded(
                  child: ListView.builder(
                    itemCount: righe.length,
                    itemBuilder: (context, i) {
                      final r = righe[i];
                      final (segno, colore) = switch (r['tipo']) {
                        'aggiunta' => ('+ ', Colors.green.withValues(alpha: 0.15)),
                        'tolta' => ('- ', Colors.red.withValues(alpha: 0.15)),
                        _ => ('  ', null),
                      };
                      if (r['tipo'] == 'salto') {
                        return Padding(
                          padding: const EdgeInsets.symmetric(vertical: 2),
                          child: Text('…', style: mono, semanticsLabel: 'righe uguali omesse'),
                        );
                      }
                      return Container(
                        color: colore,
                        padding: const EdgeInsets.symmetric(horizontal: 4),
                        child: SelectableText('$segno${r['testo'] ?? ''}', style: mono),
                      );
                    },
                  ),
                ),
              ]),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi'))],
    );
  }
}
