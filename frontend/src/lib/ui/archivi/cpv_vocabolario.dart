import 'dart:async';

import 'package:flutter/material.dart';

import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../contratti/cpv_api.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';

/// Archivi → Aggiornamenti → Fonti: riquadro del vocabolario CPV (common/cpv/aggiornamento.py).
/// Versione, data della fonte, numero di codici, ultimo aggiornamento e storico; «Carica il file di TED»
/// (TED non si scarica in automatico) e «Controlla ora» (il worker legge la versione del vocabolario
/// pubblicata nel repository di AURA e la importa se è più nuova; lo fa anche da solo ogni mese).
class VocabolarioCpvPanel extends StatefulWidget {
  const VocabolarioCpvPanel({super.key});

  @override
  State<VocabolarioCpvPanel> createState() => _VocabolarioCpvPanelState();
}

class _VocabolarioCpvPanelState extends State<VocabolarioCpvPanel> {
  late Future<Map<String, dynamic>> _stato;
  Timer? _timer;
  bool _inCorso = false;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  void _carica() {
    setState(() {
      _stato = CpvApi(apiDi(context)).stato().then((s) {
        _timer?.cancel();
        if (s['in_corso'] != null) {
          _timer = Timer(const Duration(seconds: 10), () {
            if (mounted) _carica();
          });
        }
        return s;
      });
    });
  }

  Future<void> _esegui(Future<void> Function() azione, String fatto) async {
    setState(() => _inCorso = true);
    try {
      await azione();
      if (mounted) mostraMessaggio(context, fatto);
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _inCorso = false);
    }
  }

  Future<void> _caricaFile() async {
    final file = await scegliFile(const ['xml', 'zip', 'xlsx', 'xls', 'csv', 'tsv']);
    if (file == null || !mounted) return;
    final api = CpvApi(apiDi(context));
    await _esegui(() => api.importa(file.name, file.bytes), 'Vocabolario CPV importato da ${file.name}');
  }

  Future<void> _controlla() async {
    final api = CpvApi(apiDi(context));
    await _esegui(api.aggiorna, 'Controllo del repository di AURA in coda: lo esegue il worker');
  }

  static String _fonte(String? f) => switch (f) {
        'seme' => 'seme incluso in AURA',
        'file' => 'file di TED',
        'repository' => 'repository di AURA',
        _ => f ?? '—',
      };

  @override
  Widget build(BuildContext context) {
    return Caricamento<Map<String, dynamic>>(
      future: _stato,
      riprova: _carica,
      builder: (context, s) {
        final ultimo = s['ultimo'] as Map<String, dynamic>?;
        final inCorso = s['in_corso'] as Map<String, dynamic>?;
        final storico = (s['storico'] as List? ?? const []).cast<Map<String, dynamic>>();
        final tema = Theme.of(context);
        return Sezione(
          titolo: 'Vocabolario CPV',
          azioni: [
            AzioneModifica(child: FilledButton.icon(
              onPressed: _inCorso ? null : _caricaFile,
              icon: const Icon(Icons.upload_file),
              label: const Text('Carica il file di TED'),
            )),
            AzioneModifica(child: OutlinedButton.icon(
              onPressed: _inCorso || inCorso != null ? null : _controlla,
              icon: const Icon(Icons.sync),
              label: const Text('Controlla ora'),
            )),
            IconButton(tooltip: 'Ricarica', onPressed: _carica, icon: const Icon(Icons.refresh)),
          ],
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('Codici del vocabolario comune per gli appalti (CPV 2008) usati per i contratti. Ogni mese AURA '
                'controlla se nel repository di AURA è pubblicata una versione più nuova e la importa; «Controlla ora» '
                'lo fa subito. Per le altre lingue si può caricare qui il file XML (o Excel) scaricato da TED, '
                'ted.europa.eu/it/simap/cpv.'),
            const SizedBox(height: 8),
            Text('Versione: ${s['versione'] ?? '—'}${s['data_fonte'] != null ? ' del ${formatData(s['data_fonte'])}' : ''} · '
                '${s['validi']} codici validi su ${s['codici']}, ${s['proponibili']} selezionabili'),
            if (inCorso != null)
              Row(children: [
                const SizedBox(
                    width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2, semanticsLabel: 'In corso')),
                const SizedBox(width: 8),
                Expanded(child: Text('Aggiornamento dal ${_fonte(inCorso['fonte'] as String?)} '
                    '${inCorso['stato'] == 'in_corso' ? 'in corso' : 'in coda'}')),
              ]),
            if (ultimo != null && ultimo['stato'] != 'in_coda' && ultimo['stato'] != 'in_corso')
              Text(
                'Ultimo: ${formatData(ultimo['concluso_il'] ?? ultimo['creato_il'])} · ${_fonte(ultimo['fonte'] as String?)}'
                '${ultimo['file_nome'] != null ? ' (${ultimo['file_nome']})' : ''} · '
                '${ultimo['stato'] == 'fatto' ? '${ultimo['aggiunti']} aggiunti, ${ultimo['modificati']} modificati, '
                    '${ultimo['ritirati']} ritirati' : 'errore'}',
                style: TextStyle(color: ultimo['stato'] == 'errore' ? tema.colorScheme.error : null),
              ),
            if (ultimo?['messaggio'] case final String m when m.isNotEmpty)
              Text(m, maxLines: 4, overflow: TextOverflow.ellipsis, style: tema.textTheme.bodySmall),
            if (storico.length > 1)
              ExpansionTile(
                tilePadding: EdgeInsets.zero,
                title: const Text('Storico'),
                children: [
                  Align(
                    alignment: Alignment.centerRight,
                    child: ScaricaTabella.mappe(titolo: 'Aggiornamenti del vocabolario CPV', elenco: storico, colonne: {
                      'Data': 'creato_il', 'Fonte': (r) => _fonte(r['fonte'] as String?), 'Stato': 'stato', 'Versione': 'versione', 'Codici': 'codici',
                      'Aggiunti': 'aggiunti', 'Modificati': 'modificati', 'Ritirati': 'ritirati', 'Richiesto da': 'richiesto_da', 'Messaggio': 'messaggio',
                    }),
                  ),
                  for (final r in storico)
                    ListTile(
                      dense: true,
                      title: Text('${formatData(r['creato_il'])} · ${_fonte(r['fonte'] as String?)} · ${r['stato']}'),
                      subtitle: Text([
                        if (r['versione'] != null) 'versione ${r['versione']}',
                        if (r['codici'] != null) '${r['codici']} codici',
                        if (r['richiesto_da'] != null) 'da ${r['richiesto_da']}',
                        if (r['messaggio'] != null) '${r['messaggio']}',
                      ].join(' · ')),
                    ),
                ],
              ),
          ]),
        );
      },
    );
  }
}
