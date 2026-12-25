import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';

/// Archivi → Server MCP → «Dati ospedalieri SISEPS» (AURA, 19/12/2026, progettazione/aura_siseps.md):
/// stato della copia locale dei dati di SISEPS (ReportER, Regione Emilia-Romagna), azienda dell'ente,
/// «Aggiorna ora» e abbinamento degli stabilimenti alle sedi di AURA (caselle di ricerca). I dati li scarica
/// il worker ogni notte se variati (e almeno ogni settimana), li serve il server MCP mcp-siseps.
/// API: /api/v1/siseps.
class SisepsPanel extends StatefulWidget {
  const SisepsPanel({super.key});

  @override
  State<SisepsPanel> createState() => _SisepsPanelState();
}

class _SisepsPanelState extends State<SisepsPanel> {
  Map<String, dynamic>? _stato;
  List<Map<String, dynamic>> _strutture = const [];
  List<Map<String, dynamic>> _sedi = const [];
  Object? _errore;
  bool _occupato = false;
  final _azienda = TextEditingController();
  int _anni = 5;

  static const _fonti = {
    'posti_letto': 'Posti letto (Anagrafe strutture)',
    'degenze': 'Giornate e dimessi (SDO)',
    'ospedali': 'Anagrafe Ospedali',
  };

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    final api = apiDi(context);
    try {
      final risposte = await Future.wait([
        api.get('/api/v1/siseps/stato'),
        api.get('/api/v1/siseps/strutture'),
        api.get('/api/v1/siseps/sedi'),
      ]);
      if (!mounted) return;
      setState(() {
        _stato = (risposte[0] as Map).cast<String, dynamic>();
        _strutture = ((risposte[1] as Map)['strutture'] as List).cast<Map<String, dynamic>>();
        _sedi = ((risposte[2] as Map)['sedi'] as List).cast<Map<String, dynamic>>();
        _azienda.text = (_stato!['azienda_impostata'] ?? _stato!['azienda'] ?? '') as String;
        _anni = (_stato!['anni_da_tenere'] as int?) ?? 5;
        _errore = null;
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _esegui(Future<void> Function() azione, [String? fatto]) async {
    setState(() => _occupato = true);
    try {
      await azione();
      if (mounted && fatto != null) mostraMessaggio(context, fatto);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  void _aggiornaStrutture(Object? risposta) {
    if (risposta is Map && risposta['strutture'] is List) {
      setState(() => _strutture = (risposta['strutture'] as List).cast<Map<String, dynamic>>());
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_errore != null) {
      return Column(mainAxisSize: MainAxisSize.min, children: [
        Text('Dati SISEPS non disponibili: $_errore'),
        TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
      ]);
    }
    if (_stato == null) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [_copia(context), _abbinamenti(context)]);
  }

  Widget _copia(BuildContext context) {
    final s = _stato!;
    final api = apiDi(context);
    final fonti = (s['fonti'] as Map? ?? const {}).cast<String, dynamic>();
    final tema = Theme.of(context);
    return Sezione(
      titolo: 'Copia dei dati SISEPS',
      azioni: [
        ScaricaTabella(
          titolo: 'Copia dei dati SISEPS',
          intestazioni: const ['Fonte', 'Esito', 'Aggiornata il', 'Scaricata il', 'Anni', 'Righe', 'Messaggio'],
          righe: () => [
            for (final e in _fonti.entries)
              if (fonti[e.key] case final Map? f)
                [e.value, f?['esito'], f?['data_aggiornamento'], f?['scaricato_il'], f?['anni'], f?['righe'], f?['messaggio']],
          ],
        ),
        Tooltip(
          message: s['attivo'] == true ? 'Controllo notturno attivo' : 'Disattivato',
          child: AzioneModifica(child: Switch(
            value: s['attivo'] == true,
            onChanged: _occupato
                ? null
                : (v) => _esegui(() async {
                      final r = await api.put('/api/v1/siseps/impostazioni', {'attivo': v});
                      setState(() => _stato = (r as Map).cast<String, dynamic>());
                    }),
          )),
        ),
        AzioneModifica(child: OutlinedButton.icon(
          onPressed: _occupato || s['attivo'] != true
              ? null
              : () => _esegui(() async {
                    final r = await api.post('/api/v1/siseps/aggiorna');
                    setState(() => _stato = (r as Map).cast<String, dynamic>());
                  }, 'Aggiornamento chiesto: il worker scarica i dati entro qualche minuto'),
          icon: const Icon(Icons.sync),
          label: const Text('Aggiorna ora'),
        )),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('Azienda in ReportER: ${s['azienda'] ?? 'non ancora riconosciuta'}'
            '${s['azienda_codice'] != null ? ' (${s['azienda_codice']})' : ''}'),
        Text('Ultimo controllo: ${formatData(s['ultima_verifica'])} · ultima variazione: '
            '${formatData(s['ultima_variazione'])} · ultimo scaricamento: ${formatData(s['ultimo_scaricamento'])}'),
        if (s['richiesto_il'] != null) const Text('Aggiornamento chiesto: parte al prossimo giro del worker.'),
        if (s['in_corso_dal'] != null) Text('Giro in corso dal ${formatData(s['in_corso_dal'])}.'),
        if (s['esito'] == 'ERRORE' && s['messaggio'] != null)
          Text('${s['messaggio']}', style: TextStyle(color: tema.colorScheme.error)),
        const SizedBox(height: 8),
        for (final e in _fonti.entries)
          ListTile(
            dense: true,
            contentPadding: EdgeInsets.zero,
            leading: EsitoChip((fonti[e.key] as Map?)?['esito'] as String?),
            title: Text(e.value),
            subtitle: Text(_descriviFonte((fonti[e.key] as Map?)?.cast<String, dynamic>() ?? const {})),
          ),
        const SizedBox(height: 8),
        Wrap(spacing: 16, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          SizedBox(
            width: 260,
            child: TextField(
              controller: _azienda,
              decoration: const InputDecoration(
                labelText: 'Azienda in ReportER',
                hintText: 'es. PARMA, o il codice dell\'anagrafe',
                helperText: 'Vuoto: ricavata dal nome dell\'ente',
              ),
            ),
          ),
          DropdownMenu<int>(
            initialSelection: _anni,
            label: const Text('Anni da tenere'),
            dropdownMenuEntries: [for (var i = 1; i <= 10; i++) DropdownMenuEntry(value: i, label: '$i')],
            onSelected: (v) => setState(() => _anni = v ?? _anni),
          ),
          AzioneModifica(child: FilledButton.tonalIcon(
            onPressed: _occupato
                ? null
                : () => _esegui(() async {
                      final r = await api.put('/api/v1/siseps/impostazioni',
                          {'azienda': _azienda.text.trim(), 'anni': _anni});
                      setState(() => _stato = (r as Map).cast<String, dynamic>());
                    }, 'Impostazioni salvate'),
            icon: const Icon(Icons.save_outlined),
            label: const Text('Salva'),
          )),
        ]),
      ]),
    );
  }

  String _descriviFonte(Map<String, dynamic> f) {
    final parti = <String>[
      if (f['data_aggiornamento'] != null) 'aggiornata da ReportER il ${f['data_aggiornamento']}',
      if (f['scaricato_il'] != null) 'scaricata il ${formatData(f['scaricato_il'])}',
      if (f['anni'] is List && (f['anni'] as List).isNotEmpty) 'anni ${(f['anni'] as List).join(', ')}',
      if (f['righe'] != null) '${f['righe']} righe',
      if (f['messaggio'] != null) '${f['messaggio']}',
    ];
    return parti.isEmpty ? 'Non ancora scaricata' : parti.join(' · ');
  }

  Widget _abbinamenti(BuildContext context) {
    final api = apiDi(context);
    final presidi = <String, List<Map<String, dynamic>>>{};
    final datiPresidio = <String, Map<String, dynamic>>{};
    for (final s in _strutture) {
      if (s['livello'] == 'presidio') {
        datiPresidio[s['nome'] as String] = s;
        presidi.putIfAbsent(s['nome'] as String, () => []);
      } else {
        presidi.putIfAbsent((s['presidio'] ?? '(presidio non noto)') as String, () => []).add(s);
      }
    }
    return Sezione(
      titolo: 'Stabilimenti e sedi di AURA',
      azioni: [
        ScaricaTabella(
          titolo: 'Stabilimenti SISEPS e sedi',
          attivo: _strutture.isNotEmpty,
          intestazioni: const ['Livello', 'Nome', 'Presidio', 'Comune', 'Distretto', 'Pubblica', 'Presente', 'Codice sede', 'Sede', 'Confermato'],
          righe: () => [
            for (final s in _strutture)
              for (final a in (s['sedi'] as List? ?? const []).isEmpty ? const [<String, dynamic>{}] : (s['sedi'] as List).cast<Map>())
                [s['livello'], s['nome'], s['presidio'], s['comune'], s['distretto'], s['pubblica'], s['attiva'], a['codice'],
                  a['denominazione'], a['confermato']],
          ],
        ),
        AzioneModifica(child: TextButton.icon(
          onPressed: _occupato
              ? null
              : () async {
                  Object? proposte;
                  await _esegui(() async {
                    final r = await api.post('/api/v1/siseps/proponi');
                    _aggiornaStrutture(r);
                    proposte = (r as Map)['proposte'];
                  });
                  if (!mounted || proposte == null) return;
                  mostraMessaggio(this.context, '$proposte abbinamenti proposti');
                },
          icon: const Icon(Icons.auto_fix_high_outlined),
          label: const Text('Proponi abbinamenti'),
        )),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('SISEPS dà i dati per stabilimento (l\'ospedale fisico) e disciplina, non per sede: abbina a '
            'ogni stabilimento le sedi di AURA che occupa. Uno stabilimento su più sedi dà un dato unico per tutte '
            '(nessuna ripartizione). Le proposte di AURA vanno confermate.'),
        if (_strutture.isEmpty)
          const Padding(
            padding: EdgeInsets.only(top: 8),
            child: Text('Nessuna struttura: i dati arrivano col primo giro del worker (o «Aggiorna ora»).'),
          ),
        for (final p in presidi.entries) ...[
          const Divider(),
          _riga(context, datiPresidio[p.key] ?? {'nome': p.key, 'livello': 'presidio', 'sedi': const []}, presidio: true),
          for (final st in p.value) Padding(padding: const EdgeInsets.only(left: 24), child: _riga(context, st)),
        ],
      ]),
    );
  }

  Widget _riga(BuildContext context, Map<String, dynamic> s, {bool presidio = false}) {
    final api = apiDi(context);
    final sedi = (s['sedi'] as List? ?? const []).cast<Map<String, dynamic>>();
    final abbinate = {for (final x in sedi) x['sede_id']};
    final dettagli = [
      if (s['comune'] != null) s['comune'],
      if (s['distretto'] != null) s['distretto'],
      if (s['pubblica'] == false) 'privato accreditato',
      if (s['attiva'] == false) 'non più presente',
    ].join(' · ');
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
        SizedBox(
          width: 320,
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('${s['nome']}', style: presidio ? const TextStyle(fontWeight: FontWeight.bold) : null),
            if (dettagli.isNotEmpty) Text(dettagli, style: Theme.of(context).textTheme.bodySmall),
          ]),
        ),
        for (final a in sedi)
          InputChip(
            avatar: Icon(a['confermato'] == true ? Icons.check_circle_outline : Icons.help_outline, size: 18),
            label: Text('${a['codice']} ${a['denominazione'] ?? ''}'),
            tooltip: a['confermato'] == true
                ? 'Abbinamento confermato'
                : 'Proposta di AURA (${a['motivo'] ?? ''}): tocca per confermare',
            onPressed: a['confermato'] == true || _occupato || soloConsultazione(context)
                ? null
                : () => _esegui(() async => _aggiornaStrutture(
                    await api.put('/api/v1/siseps/abbinamenti/${a['id']}', {'confermato': true})), 'Confermato'),
            onDeleted: _occupato || soloConsultazione(context) || s['id'] == null
                ? null
                : () => _esegui(() async {
                      await api.delete('/api/v1/siseps/abbinamenti/${a['id']}');
                      _aggiornaStrutture(await api.get('/api/v1/siseps/strutture'));
                    }, 'Abbinamento tolto'),
          ),
        if (s['id'] != null && !soloConsultazione(context))
          DropdownMenu<int>(
            key: ValueKey('sede-${s['id']}-${sedi.length}'),
            width: 280,
            hintText: 'Aggiungi una sede…',
            enableFilter: true,
            requestFocusOnTap: true,
            dropdownMenuEntries: [
              for (final d in _sedi)
                if (!abbinate.contains(d['id']) && d['dismessa'] != true)
                  DropdownMenuEntry(value: d['id'] as int, label: '${d['codice']} ${d['denominazione'] ?? ''}'
                      '${d['comune'] != null ? ' – ${d['comune']}' : ''}'),
            ],
            onSelected: (v) {
              if (v == null || _occupato) return;
              _esegui(() async => _aggiornaStrutture(
                  await api.post('/api/v1/siseps/strutture/${s['id']}/sedi', {'sede_id': v})), 'Sede abbinata');
            },
          ),
      ]),
    );
  }
}
