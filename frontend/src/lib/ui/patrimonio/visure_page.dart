import 'dart:async';

import 'package:flutter/material.dart';

import '../comuni.dart';
import '../crediti.dart';
import '../permessi.dart';
import 'api_patrimonio.dart';

/// Voce "Visure": tre schede con il loro percorso guidato. "Scarica aggiornate" e "Scarica
/// storiche" chiedono le visure a visura-api per le sedi scelte (filtri per ambito, comune,
/// dismesse) e le archiviano nella cartella del catasto (Archivi → Percorsi); "Allinea dati"
/// legge le visure della cartella (anche i PDF messi a mano) e aggiorna le unità catastali
/// dopo l'anteprima delle differenze.
class VisurePatrimonio extends StatelessWidget {
  const VisurePatrimonio({super.key});

  @override
  Widget build(BuildContext context) => const DefaultTabController(
        length: 3,
        child: Column(children: [
          BarraSchede(scorrevole: false, schede: [
            Scheda(Icon(Icons.cloud_download_outlined), 'Scarica aggiornate'),
            Scheda(Icon(Icons.history), 'Scarica storiche'),
            Scheda(Icon(Icons.sync_alt), 'Allinea dati'),
          ]),
          Expanded(
            child: TabBarView(physics: NeverScrollableScrollPhysics(), children: [
              _Scarica(tipo: 'attuale'),
              _Scarica(tipo: 'storica'),
              _Allinea(),
            ]),
          ),
          CreditiPagina(['visura-api']),
        ]),
      );
}

class _Scarica extends StatefulWidget {
  const _Scarica({required this.tipo});

  final String tipo;

  @override
  State<_Scarica> createState() => _ScaricaState();
}

class _ScaricaState extends State<_Scarica> {
  late final ApiPatrimonio _ap = ApiPatrimonio(apiDi(context));
  int _passo = 0;
  List<Voce> _ambiti = const [];
  List<Voce> _comuni = const [];
  String _ambito = '';
  String _comune = '';
  String _dismesso = '0';
  List<Map<String, dynamic>> _sedi = const [];
  final Set<int> _scelte = {};
  String _catasto = '';
  Map<String, dynamic>? _stato;
  Map<String, dynamic>? _avvio;
  Map<String, dynamic>? _aggiornamento;
  bool _lavoro = false;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _iniziale();
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _iniziale() async {
    try {
      final ambiti = await _ap.voci('ambiti');
      final stato = await _ap.api.get('$percorsoPatrimonio/visure/stato') as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _ambiti = ambiti;
        _stato = stato;
      });
      await _caricaComuni();
      await _cercaSedi();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _caricaComuni() async {
    final comuni = await _ap.voci('comuni', filtri: {'ambito_id': _ambito});
    if (mounted) setState(() => _comuni = comuni);
  }

  Future<void> _cercaSedi() async {
    try {
      final r = await _ap.api.get('$percorsoPatrimonio/visure/sedi',
          query: ApiPatrimonio.query({'ambito_id': _ambito, 'comune_id': _comune, 'dismessa': _dismesso})) as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _sedi = (r['sedi'] as List).cast<Map<String, dynamic>>();
        _scelte.retainAll(_sedi.map((s) => s['id'] as int));
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _avvia() async {
    setState(() => _lavoro = true);
    try {
      final r = await _ap.api.post('$percorsoPatrimonio/visure/scarica', {
        'tipo': widget.tipo,
        'sede_ids': _scelte.toList(),
        'catasto': _catasto.isEmpty ? null : _catasto,
      }) as Map<String, dynamic>;
      if (!mounted) return;
      setState(() => _avvio = r);
      _timer?.cancel();
      _timer = Timer.periodic(const Duration(seconds: 15), (_) => _aggiorna());
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _aggiorna() async {
    try {
      final r = await _ap.api.post('$percorsoPatrimonio/visure/aggiorna', {}) as Map<String, dynamic>;
      if (!mounted) return;
      setState(() => _aggiornamento = r);
      if ((r['in_coda'] as int? ?? 0) == 0) _timer?.cancel();
    } catch (e) {
      _timer?.cancel();
      if (mounted) mostraErrore(context, e);
    }
  }

  Widget _filtri() => Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        DropdownMenu<String>(
          key: ValueKey('a$_ambito${_ambiti.length}'),
          width: 220,
          initialSelection: _ambito,
          label: const Text('Ambito'),
          dropdownMenuEntries: [
            const DropdownMenuEntry(value: '', label: 'Tutti'),
            for (final a in _ambiti) DropdownMenuEntry(value: '${a.id}', label: a.etichetta),
          ],
          onSelected: (v) async {
            setState(() {
              _ambito = v ?? '';
              _comune = '';
            });
            await _caricaComuni();
            await _cercaSedi();
          },
        ),
        DropdownMenu<String>(
          key: ValueKey('c$_ambito$_comune${_comuni.length}'),
          width: 240,
          initialSelection: _comune,
          label: const Text('Comune'),
          enableFilter: true,
          requestFocusOnTap: true,
          dropdownMenuEntries: [
            const DropdownMenuEntry(value: '', label: 'Tutti'),
            for (final c in _comuni) DropdownMenuEntry(value: '${c.id}', label: c.etichetta),
          ],
          onSelected: (v) {
            setState(() => _comune = v ?? '');
            _cercaSedi();
          },
        ),
        SegmentedButton<String>(
          segments: const [
            ButtonSegment(value: '0', label: Text('In uso')),
            ButtonSegment(value: '1', label: Text('Dismesse')),
            ButtonSegment(value: '', label: Text('Tutte')),
          ],
          selected: {_dismesso},
          onSelectionChanged: (s) {
            setState(() => _dismesso = s.first);
            _cercaSedi();
          },
        ),
      ]);

  Widget _elencoSedi() => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text('${_scelte.length} di ${_sedi.length} sedi scelte')),
          TextButton(
            onPressed: () => setState(() => _scelte.length == _sedi.length
                ? _scelte.clear()
                : _scelte.addAll(_sedi.map((s) => s['id'] as int))),
            child: Text(_scelte.length == _sedi.length && _sedi.isNotEmpty ? 'Nessuna' : 'Tutte'),
          ),
        ]),
        SizedBox(
          height: 340,
          child: ListView(children: [
            for (final s in _sedi)
              CheckboxListTile(
                dense: true,
                value: _scelte.contains(s['id']),
                title: Text(s['etichetta'].toString()),
                subtitle: Text([
                  s['comune'] ?? 'comune mancante',
                  (s['particelle'] as List).isEmpty ? 'senza foglio/particella' : 'particelle ${(s['particelle'] as List).join(', ')}',
                  if (s['ultima_visura'] != null) 'ultima visura ${formatData(s['ultima_visura'])}',
                  if (s['dismessa'] == true) 'dismessa',
                ].join(' · ')),
                onChanged: (v) => setState(() => v == true ? _scelte.add(s['id'] as int) : _scelte.remove(s['id'])),
              ),
          ]),
        ),
      ]);

  Widget _statoServizio() {
    final v = (_stato?['visura_api'] as Map<String, dynamic>?) ?? const {};
    final String testo;
    if (v['configurato'] != true) {
      testo = 'visura-api non configurato (VISURA_API_URL): chiedi all\'amministratore di sistema.';
    } else if (v['raggiungibile'] != true) {
      testo = 'visura-api non risponde: ${v['errore'] ?? ''}';
    } else {
      testo = 'visura-api raggiungibile, ${v['autenticato'] == true ? 'autenticato su SISTER' : 'NON autenticato (approva lo SPID)'}'
          ', ${v['coda'] ?? 0} richieste in coda.';
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(testo),
      if (_stato?['cartella'] != null) Text('Le visure si archiviano in: ${_stato!['cartella']}'),
      if (_stato?['errore_cartella'] != null)
        Text('${_stato!['errore_cartella']}', style: TextStyle(color: Theme.of(context).colorScheme.error)),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final storica = widget.tipo == 'storica';
    return Stepper(
      currentStep: _passo,
      onStepTapped: (i) => setState(() => _passo = i),
      onStepContinue: _passo < 2 && (_passo != 0 || _scelte.isNotEmpty) ? () => setState(() => _passo++) : null,
      onStepCancel: _passo > 0 ? () => setState(() => _passo--) : null,
      controlsBuilder: (c, d) => _passo == 2
          ? const SizedBox()
          : Padding(
              padding: const EdgeInsets.only(top: 12),
              child: Row(children: [
                FilledButton(onPressed: d.onStepContinue, child: const Text('Avanti')),
                if (d.onStepCancel != null) TextButton(onPressed: d.onStepCancel, child: const Text('Indietro')),
              ]),
            ),
      steps: [
        Step(
          title: const Text('Scegli le sedi'),
          isActive: _passo >= 0,
          content: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            _filtri(),
            const SizedBox(height: 8),
            _elencoSedi(),
          ]),
        ),
        Step(
          title: const Text('Opzioni e servizio'),
          isActive: _passo >= 1,
          content: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            SegmentedButton<String>(
              segments: const [
                ButtonSegment(value: '', label: Text('Fabbricati e terreni')),
                ButtonSegment(value: 'F', label: Text('Fabbricati')),
                ButtonSegment(value: 'T', label: Text('Terreni')),
              ],
              selected: {_catasto},
              onSelectionChanged: (s) => setState(() => _catasto = s.first),
            ),
            const SizedBox(height: 12),
            _statoServizio(),
            if (storica)
              const Padding(
                padding: EdgeInsets.only(top: 8),
                child: Text('Le visure storiche servono a ricostruire le variazioni (frazionamenti, '
                    'soppressioni). visura-api oggi non le offre: se il servizio non le supporta, scaricale da SISTER '
                    'in PDF nella cartella del catasto e usa «Allinea dati».'),
              ),
          ]),
        ),
        Step(
          title: const Text('Avvio e esiti'),
          isActive: _passo >= 2,
          content: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            // Wrap: sul telefono i due pulsanti vanno a capo invece di uscire dallo schermo
            Wrap(spacing: 12, runSpacing: 8, children: [
              AzioneModifica(
                child: FilledButton.icon(
                  onPressed: _lavoro || _scelte.isEmpty ? null : _avvia,
                  icon: const Icon(Icons.play_arrow),
                  label: Text('Avvia ${_scelte.length} visure ${storica ? 'storiche' : 'aggiornate'}'),
                ),
              ),
              // registra gli esiti arrivati: anche questo è una modifica
              AzioneModifica(
                child: OutlinedButton.icon(
                    onPressed: _aggiorna, icon: const Icon(Icons.refresh), label: const Text('Controlla gli esiti')),
              ),
            ]),
            if (_avvio != null) ...[
              const SizedBox(height: 8),
              Text('${(_avvio!['richieste'] as List).length} richieste accodate a visura-api.'),
              for (final e in (_avvio!['errori'] as List)) Text('• $e', style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ],
            if (_aggiornamento != null)
              Text('Archiviate ${_aggiornamento!['completate']}, errori ${_aggiornamento!['errori']}, '
                  'ancora in coda ${_aggiornamento!['in_coda']}. Poi: scheda «Allinea dati».'),
          ]),
        ),
      ],
    );
  }
}

class _Allinea extends StatefulWidget {
  const _Allinea();

  @override
  State<_Allinea> createState() => _AllineaState();
}

class _AllineaState extends State<_Allinea> {
  late final ApiPatrimonio _ap = ApiPatrimonio(apiDi(context));
  int _passo = 0;
  bool _lavoro = false;
  Map<String, dynamic>? _anteprima;
  final Map<String, Set<String>> _scelte = {'nuove': {}, 'modificate': {}, 'da_sopprimere': {}};
  Map<String, dynamic>? _esito;

  static const _titoli = {
    'nuove': 'Unità nuove',
    'modificate': 'Unità con dati cambiati',
    'da_sopprimere': 'Unità non più presenti nelle visure (da segnare come soppresse)',
  };

  Future<void> _leggi() async {
    setState(() => _lavoro = true);
    try {
      final a = await _ap.api.post('$percorsoPatrimonio/visure/allinea/anteprima', {}) as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _anteprima = a;
        _esito = null;
        for (final k in _scelte.keys) {
          _scelte[k] = {for (final x in (a[k] as List).cast<Map<String, dynamic>>()) x['chiave'] as String};
        }
        _passo = 1;
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _conferma() async {
    setState(() => _lavoro = true);
    try {
      final r = await _ap.api.post('$percorsoPatrimonio/visure/allinea/conferma',
          {for (final e in _scelte.entries) e.key: e.value.toList()}) as Map<String, dynamic>;
      if (mounted) setState(() => _esito = r);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  String _descrivi(String voce, Map<String, dynamic> x) {
    final k = (x['chiave'] as String).split('|');
    final nome = '${k[0]} ${k[1]}${k[2].isEmpty ? '' : ' sez ${k[2]}'} fg ${k[3]} part ${k[4]}${k[5].isEmpty ? '' : ' sub ${k[5]}'}';
    if (voce == 'modificate') {
      final d = (x['differenze'] as Map<String, dynamic>).entries.map((e) {
        final v = e.value as List;
        return '${e.key}: ${v[0] ?? '—'} → ${v[1] ?? '—'}';
      }).join('; ');
      return '$nome — $d';
    }
    if (voce == 'nuove') {
      final dati = x['dati'] as Map<String, dynamic>;
      return '$nome — ${dati['categoria'] ?? dati['qualita'] ?? ''}${x['sede_id'] == null ? ' (sede da assegnare)' : ''}';
    }
    return nome;
  }

  @override
  Widget build(BuildContext context) {
    final a = _anteprima;
    return Stepper(
      currentStep: _passo,
      onStepTapped: (i) => setState(() => _passo = i <= 1 || a != null ? i : _passo),
      controlsBuilder: (c, d) => const SizedBox(),
      steps: [
        Step(
          title: const Text('Leggi le visure della cartella'),
          isActive: true,
          content: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('Si leggono i PDF delle visure e i risultati di visura-api nella cartella del catasto '
                '(Archivi → Percorsi). Intestatari e codici fiscali non vengono salvati.'),
            const SizedBox(height: 8),
            AzioneModifica(
              child: FilledButton.icon(
                onPressed: _lavoro ? null : _leggi,
                icon: _lavoro ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.search),
                label: const Text('Leggi la cartella'),
              ),
            ),
          ]),
        ),
        Step(
          title: const Text('Controlla le differenze'),
          isActive: _passo >= 1,
          content: a == null
              ? const Text('Prima leggi la cartella.')
              : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('Cartella: ${a['cartella']} — ${(a['files'] as List).length} file, '
                      '${(a['files'] as List).where((f) => (f as Map)['esito'] != 'letta').length} non letti; '
                      '${a['invariate']} unità invariate.'),
                  for (final f in (a['files'] as List).cast<Map<String, dynamic>>().where((f) => f['esito'] != 'letta'))
                    Text('• ${f['file']}: ${f['nota']}', style: Theme.of(context).textTheme.bodySmall),
                  for (final voce in _titoli.keys) ...[
                    const SizedBox(height: 12),
                    Row(children: [
                      Expanded(
                        child: Text('${_titoli[voce]} (${(a['conteggi'] as Map)[voce]})',
                            style: Theme.of(context).textTheme.titleSmall),
                      ),
                      TextButton(
                        onPressed: () => setState(() => _scelte[voce]!.isEmpty
                            ? _scelte[voce]!.addAll((a[voce] as List).map((x) => (x as Map)['chiave'] as String))
                            : _scelte[voce]!.clear()),
                        child: Text(_scelte[voce]!.isEmpty ? 'Tutte' : 'Nessuna'),
                      ),
                    ]),
                    ConstrainedBox(
                      constraints: const BoxConstraints(maxHeight: 240),
                      child: ListView(shrinkWrap: true, children: [
                        for (final x in (a[voce] as List).cast<Map<String, dynamic>>())
                          CheckboxListTile(
                            dense: true,
                            value: _scelte[voce]!.contains(x['chiave']),
                            title: Text(_descrivi(voce, x)),
                            onChanged: (v) => setState(
                                () => v == true ? _scelte[voce]!.add(x['chiave'] as String) : _scelte[voce]!.remove(x['chiave'])),
                          ),
                      ]),
                    ),
                  ],
                  const SizedBox(height: 12),
                  FilledButton(
                    onPressed: () => setState(() => _passo = 2),
                    child: const Text('Avanti'),
                  ),
                ]),
        ),
        Step(
          title: const Text('Conferma'),
          isActive: _passo >= 2,
          content: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('Si applicano ${_scelte['nuove']!.length} unità nuove, ${_scelte['modificate']!.length} modifiche '
                'e ${_scelte['da_sopprimere']!.length} soppressioni.'),
            const SizedBox(height: 8),
            AzioneModifica(
              child: FilledButton.icon(
                onPressed: _lavoro || a == null || _esito != null ? null : _conferma,
                icon: const Icon(Icons.check),
                label: const Text('Aggiorna il catasto'),
              ),
            ),
            if (_esito != null)
              Text('Fatto: ${(_esito!['applicate'] as Map)['nuove']} nuove, ${(_esito!['applicate'] as Map)['modificate']} '
                  'modificate, ${(_esito!['applicate'] as Map)['da_sopprimere']} soppresse; '
                  '${_esito!['visure_registrate']} visure registrate.'),
          ]),
        ),
      ],
    );
  }
}
