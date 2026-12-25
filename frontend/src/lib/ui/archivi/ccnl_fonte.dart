import 'dart:async';

import 'package:flutter/material.dart';

import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../contratti/ccnl_api.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';

/// Riquadro «Contratti collettivi (CNEL)» di Archivi → Aggiornamenti → Fonti (20/12/2026): elenco dei
/// CCNL dell'Archivio nazionale del CNEL usato dalle proposte di AURA per gli affidamenti. Il worker lo
/// scarica da solo ogni settimana (CCNL_AGGIORNA_GIORNI) e con «Aggiorna ora»; se il server non raggiunge
/// il sito del CNEL l'amministratore carica i file Excel scaricati a mano (uno, due o tre).
class RiquadroCcnl extends StatefulWidget {
  const RiquadroCcnl({super.key});

  @override
  State<RiquadroCcnl> createState() => _RiquadroCcnlState();
}

class _RiquadroCcnlState extends State<RiquadroCcnl> {
  late Future<Map<String, dynamic>> _stato;
  Timer? _controllo;
  bool _occupato = false;

  CcnlApi get _api => CcnlApi(apiDi(context));

  @override
  void initState() {
    super.initState();
    _stato = _leggi();
  }

  @override
  void dispose() {
    _controllo?.cancel();
    super.dispose();
  }

  Future<Map<String, dynamic>> _leggi() async {
    final stato = await _api.stato();
    _controllo?.cancel();
    if (stato['in_corso'] != null && mounted) {
      _controllo = Timer(const Duration(seconds: 10), () {
        if (mounted) {
          setState(() {
            _stato = _leggi();
          });
        }
      });
    }
    return stato;
  }

  void _ricarica() => setState(() {
        _stato = _leggi();
      });

  Future<void> _aggiornaOra() async {
    setState(() => _occupato = true);
    try {
      final r = await _api.aggiorna();
      if (mounted) mostraMessaggio(context, (r['messaggio'] as String?) ?? 'Aggiornamento in coda');
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _carica() async {
    final files = await scegliFiles(['xlsx']);
    if (files.isEmpty || !mounted) return;
    setState(() => _occupato = true);
    try {
      final stato = await _api.importa([for (final f in files.take(3)) (f.name, f.bytes)]);
      if (!mounted) return;
      final u = stato['ultimo'] as Map<String, dynamic>?;
      mostraMessaggio(context,
          'CCNL caricati: ${u?['contratti'] ?? stato['validi']} validi, ${u?['aggiunti'] ?? 0} aggiunti, '
          '${u?['modificati'] ?? 0} modificati, ${u?['ritirati'] ?? 0} ritirati');
      setState(() {
        _stato = Future.value(stato);
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  String _riga(Map<String, dynamic> r) {
    final esito = switch (r['stato']) {
      'fatto' => 'riuscito',
      'errore' => 'errore',
      'in_coda' => 'in coda',
      'in_corso' => 'in corso',
      final s => '$s',
    };
    final origine = r['fonte'] == 'file' ? 'file caricati${r['file_nome'] != null ? ' (${r['file_nome']})' : ''}' : 'sito del CNEL';
    final conteggi = r['stato'] == 'fatto'
        ? ' · ${r['contratti']} CCNL validi, ${r['aggiunti']} aggiunti, ${r['modificati']} modificati, ${r['ritirati']} ritirati'
        : '';
    return '${formatData(r['concluso_il'] ?? r['creato_il'])} · $origine · $esito$conteggi'
        '${r['versione'] != null ? ' · ${r['versione']}' : ''}';
  }

  @override
  Widget build(BuildContext context) {
    return Sezione(
      titolo: 'Contratti collettivi (CNEL)',
      azioni: [
        IconButton(tooltip: 'Ricarica', onPressed: _ricarica, icon: const Icon(Icons.refresh)),
        AzioneModifica(
          child: TextButton.icon(
            onPressed: _occupato ? null : _carica,
            icon: const Icon(Icons.upload_file),
            label: const Text('Carica file del CNEL'),
          ),
        ),
        AzioneModifica(
          child: FilledButton.icon(
            onPressed: _occupato ? null : _aggiornaOra,
            icon: const Icon(Icons.play_arrow),
            label: const Text('Aggiorna ora'),
          ),
        ),
      ],
      child: Caricamento<Map<String, dynamic>>(
        future: _stato,
        riprova: _ricarica,
        builder: (context, s) {
          final storico = (s['storico'] as List? ?? const []).cast<Map<String, dynamic>>();
          final giorni = (s['giorni'] as num?) ?? 0;
          return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('Elenco dei contratti collettivi nazionali dell\'Archivio del CNEL (codice alfanumerico unico, '
                'firmatari, scadenze, attività ATECO per le stazioni appaltanti), usato per proporre il CCNL degli '
                'affidamenti. Se il server non raggiunge il sito del CNEL, scaricare i file Excel dalla pagina qui '
                'sotto e caricarli con «Carica file del CNEL».'),
            const SizedBox(height: 8),
            Text('Versione: ${s['versione'] ?? '—'} · ${s['validi']} CCNL validi, ${s['di_settore']} di settore, '
                '${s['collegamenti']} collegamenti ATECO'),
            Text(giorni > 0
                ? 'Aggiornamento automatico: ogni ${giorni.round()} giorni'
                : 'Aggiornamento automatico spento (CCNL_AGGIORNA_GIORNI = 0)'),
            if (s['in_corso'] case final Map<String, dynamic> r)
              Row(children: [
                const SizedBox(
                    width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2, semanticsLabel: 'In corso')),
                const SizedBox(width: 8),
                Expanded(child: Text('Aggiornamento ${r['stato'] == 'in_coda' ? 'in coda' : 'in corso'}')),
              ]),
            if (s['pagina_cnel'] case final String pagina) SelectableText(pagina),
            if (storico.isNotEmpty) ...[
              const SizedBox(height: 8),
              Row(children: [
                Flexible(child: Text('Ultimi aggiornamenti', style: Theme.of(context).textTheme.titleSmall)),
                ScaricaTabella.mappe(titolo: 'Aggiornamenti dei CCNL', elenco: storico, colonne: const {
                  'Data': 'creato_il', 'Conclusa il': 'concluso_il', 'Fonte': 'fonte', 'File': 'file_nome', 'Stato': 'stato', 'Versione': 'versione',
                  'CCNL validi': 'contratti', 'Aggiunti': 'aggiunti', 'Modificati': 'modificati', 'Ritirati': 'ritirati', 'Messaggio': 'messaggio',
                }),
              ]),
              for (final r in storico.take(5)) ...[
                Text(_riga(r), style: TextStyle(color: r['stato'] == 'errore' ? Theme.of(context).colorScheme.error : null)),
                if ((r['messaggio'] as String?)?.isNotEmpty ?? false)
                  Text(r['messaggio'] as String, style: Theme.of(context).textTheme.bodySmall),
              ],
            ],
            if (s['attribuzione'] case final String a)
              Padding(padding: const EdgeInsets.only(top: 8), child: Text(a, style: Theme.of(context).textTheme.bodySmall)),
          ]);
        },
      ),
    );
  }
}
