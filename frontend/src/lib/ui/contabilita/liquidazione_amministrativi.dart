import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/cartella_locale.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../trasparenza/browser.dart' show scaricaBytes;
import 'comune.dart';
import 'liquidazione_comuni.dart';

/// «Da liquidare»: le fatture trasmesse dai RUP, per gli Amministrativi e l'Admin.
class DaLiquidare extends StatelessWidget {
  const DaLiquidare({super.key, required this.situazione, required this.apri});

  final Riga situazione;
  final Future<bool> Function(String id) apri;

  /// Documenti firmati delle fatture scelte, o di tutte quelle da liquidare: in una cartella del computer (Chrome, Edge) o in uno zip.
  static Future<void> _scarica(BuildContext context, List<Riga> scelte) async {
    final api = context.read<ApiClient>();
    if (cartellaLocaleDisponibile) {
      final cartella = await scegliCartellaLocale();
      if (cartella == null || !context.mounted) return;
      var fatti = 0;
      await prova(context, () async {
        final fatture = scelte.isNotEmpty
            ? scelte
            : [
                for (var p = 1, n = 1; p <= n; p++)
                  ...await api.get('$baseLiquidazione/fatture', query: {'stato': 'trasmessa', 'per_pagina': '500', 'pagina': '$p'}).then((r) {
                    n = ((r as Riga)['trovate'] as int) ~/ 500 + 1;
                    return righe(r['fatture']);
                  }),
              ];
        for (final f in fatture) {
          final nome = (f['firma'] as Map?)?['firmato'];
          if (nome == null) continue;
          await cartella.scrivi('$nome', await api.getBytes('$baseLiquidazione/fatture/${f['id']}/firmato'));
          fatti++;
        }
      });
      if (context.mounted) mostraMessaggio(context, 'Documenti firmati salvati in «${cartella.nome}»: $fatti');
      return;
    }
    final b = await prova(context, () => api.postBytes('$baseLiquidazione/fatture/firmati/zip', {'fatture': [for (final x in scelte) x['id']]}));
    if (b != null) scaricaBytes(b, 'da_liquidare_${isoData(DateTime.now())}.zip');
  }

  @override
  Widget build(BuildContext context) => ElencoLiquidazione(
        stati: const ['trasmessa'],
        rup: righe(situazione['rup']),
        apri: apri,
        vuoto: 'Nessuna fattura da liquidare.',
        testata: Row(children: [
          const Expanded(child: Text('Fatture firmate e trasmesse dai RUP. Scarica i documenti, liquidale nel gestionale contabile e poi segnale qui.')),
          AzioneModifica(
              child: FilledButton.tonalIcon(
                  key: const ValueKey('scarica-tutte'),
                  onPressed: () => _scarica(context, const []),
                  icon: const Icon(Icons.download_outlined),
                  label: const Text('Scarica tutte'))),
          if (situazione['admin'] == true)
            IconButton(
                tooltip: 'Impostazioni della liquidazione',
                icon: const Icon(Icons.settings_outlined),
                onPressed: () => showDialog<void>(context: context, builder: (_) => FinestraImpostazioniLiquidazione(api: context.read<ApiClient>(), situazione: situazione))),
        ]),
        azioni: (scelte, ricarica) => [
          AzioneModifica(
              child: OutlinedButton.icon(
                  key: const ValueKey('scarica-scelte'),
                  onPressed: () => _scarica(context, scelte),
                  icon: const Icon(Icons.download_outlined),
                  label: const Text('Scarica le scelte'))),
          AzioneModifica(
            child: FilledButton.icon(
                key: const ValueKey('liquida'),
                onPressed: () async {
                  final r = await showDialog<Riga>(context: context, builder: (_) => FinestraLiquida(api: context.read<ApiClient>(), fatture: scelte));
                  if (r == null) return;
                  await ricarica();
                  if (context.mounted) await mostraEscluse(context, righe(r['escluse']));
                },
                icon: const Icon(Icons.payments_outlined),
                label: const Text('Segna liquidate')),
          ),
          AzioneModifica(
            child: OutlinedButton.icon(
                onPressed: () async {
                  final motivo = await chiediTesto(context,
                      titolo: 'Rimanda ${quante(scelte.length)} al RUP', etichetta: 'Motivo', aiuto: 'Il RUP riceve un\'e-mail con il motivo.', bottone: 'Rimanda');
                  if (motivo == null || !context.mounted) return;
                  final r = await prova(context, () async => await context.read<ApiClient>().post(
                      '$baseLiquidazione/fatture/rimanda', {'fatture': [for (final x in scelte) x['id']], 'motivo': motivo}) as Riga);
                  if (r == null) return;
                  await ricarica();
                  if (!context.mounted) return;
                  if (r['email'] == 0) mostraMessaggio(context, 'Rimandate, ma nessuna e-mail è partita: avvisa il RUP');
                  await mostraEscluse(context, righe(r['escluse']));
                },
                icon: const Icon(Icons.undo),
                label: const Text('Rimanda al RUP')),
          ),
        ],
      );
}

class FinestraLiquida extends StatefulWidget {
  const FinestraLiquida({super.key, required this.api, required this.fatture});

  final ApiClient api;
  final List<Riga> fatture;

  @override
  State<FinestraLiquida> createState() => _FinestraLiquidaState();
}

class _FinestraLiquidaState extends State<FinestraLiquida> {
  final _atto = TextEditingController(), _mandato = TextEditingController();
  late final Map<String, TextEditingController> _importi = {
    for (final f in widget.fatture) '${f['id']}': TextEditingController(text: _iniziale(f)),
  };
  DateTime _data = DateTime.now();
  bool _lavoro = false;
  Object? _errore;

  static String _iniziale(Riga f) {
    final v = f['netto_a_pagare'] ?? f['totale'];
    return v == null ? '' : euro(v);
  }

  @override
  void dispose() {
    _atto.dispose();
    _mandato.dispose();
    for (final c in _importi.values) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _salva() async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await widget.api.post('$baseLiquidazione/fatture/liquida', {
        'voci': [for (final e in _importi.entries) {'fattura_id': e.key, 'importo': numeroApi(e.value.text)}],
        'data': isoData(_data),
        'atto': _atto.text.trim(),
        'mandato': _mandato.text.trim(),
      }) as Riga;
      if (mounted) Navigator.pop(context, r);
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = e;
          _lavoro = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text('Segna liquidate: ${quante(widget.fatture.length)}'),
        content: SizedBox(
          width: 560,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, spacing: 10, children: [
              TextField(
                  key: const ValueKey('atto'),
                  controller: _atto,
                  decoration: const InputDecoration(labelText: 'Numero dell\'atto di liquidazione (facoltativo)')),
              OutlinedButton.icon(
                  onPressed: () async {
                    final d = await scegliData(context, _data);
                    if (d != null && mounted) setState(() => _data = d);
                  },
                  icon: const Icon(Icons.event_outlined),
                  label: Text('Data: ${giorno(isoData(_data))}')),
              TextField(
                  controller: _mandato,
                  decoration: const InputDecoration(labelText: 'Numero del mandato (facoltativo)', helperText: 'Se c\'è, AURA registra anche il pagamento', helperMaxLines: 2)),
              Text('Importo liquidato, proposto uguale al netto da pagare', style: Theme.of(context).textTheme.bodySmall),
              for (final f in widget.fatture)
                Row(children: [
                  Expanded(child: Text('${f['fornitore'] ?? ''} n. ${f['numero']}')),
                  const SizedBox(width: 8),
                  SizedBox(width: 130, child: TextField(controller: _importi['${f['id']}'], textAlign: TextAlign.end, decoration: const InputDecoration(isDense: true, suffixText: '€'))),
                ]),
              if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: _lavoro ? null : () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(key: const ValueKey('salva-liquidate'), onPressed: _lavoro ? null : _salva, child: const Text('Segna liquidate')),
        ],
      );
}

/// Scelte dell'ente (Admin): che cosa si firma, testo dell'attestazione, dimensione delle e-mail.
class FinestraImpostazioniLiquidazione extends StatefulWidget {
  const FinestraImpostazioniLiquidazione({super.key, required this.api, required this.situazione});

  final ApiClient api;
  final Riga situazione;

  @override
  State<FinestraImpostazioniLiquidazione> createState() => _FinestraImpostazioniLiquidazioneState();
}

class _FinestraImpostazioniLiquidazioneState extends State<FinestraImpostazioniLiquidazione> {
  late final Riga _i = (widget.situazione['impostazioni'] as Map).cast<String, dynamic>();
  late final Riga _a = (_i['attestazione'] as Map).cast<String, dynamic>();
  late String _contenuto = '${_i['contenuto']}', _oltre = '${_i['oltre']}';
  late bool _salva = _i['salva_nel_contratto'] == true;
  late final _mb = TextEditingController(text: '${_i['max_mb']}'), _titolo = TextEditingController(text: '${_a['titolo']}');
  late final _premessa = TextEditingController(text: '${_a['premessa'] ?? ''}'), _voci = TextEditingController(text: (_a['voci'] as List).join('\n'));
  Object? _errore;

  @override
  void dispose() {
    for (final c in [_mb, _titolo, _premessa, _voci]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _registra() async {
    try {
      final r = await widget.api.put('$baseLiquidazione/impostazioni', {
        'contenuto': _contenuto,
        'oltre': _oltre,
        'max_mb': int.tryParse(_mb.text.trim()) ?? 0,
        'salva_nel_contratto': _salva,
        'attestazione': {'titolo': _titolo.text.trim(), 'premessa': _premessa.text.trim(), 'voci': _voci.text.split('\n')},
      });
      widget.situazione['impostazioni'] = r;
      if (mounted) Navigator.pop(context);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Impostazioni della liquidazione'),
        content: SizedBox(
          width: 560,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, spacing: 12, children: [
              DropdownButtonFormField<String>(
                  initialValue: _contenuto,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Che cosa si firma, se non si sceglie altro'),
                  items: [for (final e in (widget.situazione['contenuti'] as Map).entries) DropdownMenuItem(value: '${e.key}', child: Text('${e.value}', overflow: TextOverflow.ellipsis))],
                  onChanged: (v) => _contenuto = v!),
              TextField(controller: _titolo, decoration: const InputDecoration(labelText: 'Titolo dell\'attestazione')),
              TextField(controller: _premessa, minLines: 1, maxLines: 4, decoration: const InputDecoration(labelText: 'Premessa')),
              TextField(
                  controller: _voci,
                  minLines: 3,
                  maxLines: 10,
                  decoration: const InputDecoration(labelText: 'Frasi, una per riga', helperText: 'Il RUP spunta ogni volta quelle che conferma: nel documento vanno solo quelle', helperMaxLines: 2)),
              TextField(controller: _mb, keyboardType: TextInputType.number, decoration: const InputDecoration(labelText: 'Dimensione massima di una e-mail (MB)')),
              DropdownButtonFormField<String>(
                  initialValue: _oltre,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Se gli allegati superano il limite'),
                  items: const [
                    DropdownMenuItem(value: 'dividi', child: Text('Dividi in più e-mail')),
                    DropdownMenuItem(value: 'collegamento', child: Text('Una e-mail senza allegati, da scaricare in AURA', overflow: TextOverflow.ellipsis)),
                  ],
                  onChanged: (v) => _oltre = v!),
              SwitchListTile(
                  value: _salva,
                  onChanged: (v) => setState(() => _salva = v),
                  title: const Text('Proponi la copia dei firmati nella cartella del contratto'),
                  contentPadding: EdgeInsets.zero),
              const Text('Gli Amministrativi che liquidano si scelgono in Amministrazione → Destinatari delle e-mail → Liquidazioni; le cartelle in Archivi → Percorsi.'),
              if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: _registra, child: const Text('Salva')),
        ],
      );
}
