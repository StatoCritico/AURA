import 'package:flutter/material.dart';

import '../../util/download.dart';
import '../comuni.dart';
import '../patrimonio/api_patrimonio.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comune_manutenzione.dart';
import 'elenco_scadenze.dart';
import 'stato_sedi.dart';

/// Manutenzione → Fascicolo: senza una sede, il riepilogo di tutte le scadenze ([ElencoScadenze], 24/12/2026); con una sede (o
/// un suo padiglione, anche da «Vai al fascicolo» in Sedi e Padiglioni) le sue scadenze e, per un controllo, tutto ciò che i registri sanno (titoli, impianti,
/// ultime verifiche, scadenze, documenti e righe senza documento) e un archivio ZIP con l'indice in Excel, il riepilogo
/// da stampare e i file per materia.
class FascicoloPage extends StatefulWidget {
  const FascicoloPage({super.key, this.richiesta});

  /// (sede, padiglione) da aprire, scritti dalle altre schede.
  final ValueNotifier<(int, int?)?>? richiesta;

  @override
  State<FascicoloPage> createState() => _FascicoloPageState();
}

class _FascicoloPageState extends State<FascicoloPage> {
  late final _api = apiDi(context);
  List<(int, String)> _sedi = const [];
  List<Map<String, dynamic>> _materie = const [];
  List<Map<String, dynamic>> _enti = const [];
  int? _sede;
  int? _padiglione;
  List<(int, String)> _padiglioni = const [];
  String? _ente;
  final Set<String> _scelte = {}; // vuoto = tutte
  Map<String, dynamic>? _riepilogo;
  bool _carico = false;
  bool _soloMancanti = false;
  Object? _errore;

  @override
  void initState() {
    super.initState();
    widget.richiesta?.addListener(_richiesto);
    final r = widget.richiesta?.value;
    if (r != null) {
      _sede = r.$1;
      _padiglione = r.$2;
      _leggiPadiglioni();
      _leggi();
    }
    _inizio();
  }

  @override
  void dispose() {
    widget.richiesta?.removeListener(_richiesto);
    super.dispose();
  }

  void _richiesto() {
    final r = widget.richiesta?.value;
    if (r != null && mounted) _scegliSede(r.$1, padiglione: r.$2);
  }

  /// null: di nuovo tutte le scadenze.
  void _scegliSede(int? sede, {int? padiglione}) {
    setState(() {
      if (sede != _sede) _padiglioni = const [];
      _sede = sede;
      _padiglione = padiglione;
      _riepilogo = null;
      _errore = null;
    });
    if (sede == null) {
      widget.richiesta?.value = null;
      return;
    }
    _leggiPadiglioni();
    _leggi();
  }

  Future<void> _leggiPadiglioni() async {
    final sede = _sede;
    try {
      final r = await ApiPatrimonio(_api).tutte('padiglioni', {'sede_id': '$sede'});
      if (!mounted || sede != _sede) return;
      setState(() => _padiglioni = [
            for (final p in r.righe) (p['id'] as int, [p['codice'], p['nome']].where((x) => x != null && '$x'.isNotEmpty).join(' – ')),
          ]);
    } catch (_) {
      // senza l'elenco dei padiglioni resta il fascicolo di tutta la sede
    }
  }

  Future<void> _inizio() async {
    try {
      final o = await _api.get('$percorsoManutenzione/fascicolo/opzioni') as Map<String, dynamic>;
      final sedi = await ApiPatrimonio(_api).voci('sedi');
      if (!mounted) return;
      setState(() {
        _materie = (o['materie'] as List).cast<Map<String, dynamic>>();
        _enti = (o['enti'] as List).cast<Map<String, dynamic>>();
        _sedi = [for (final s in sedi) (s.id, s.etichetta)];
        _errore = null;
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Map<String, String> get _query => {'sede_id': '$_sede', if (_padiglione != null) 'padiglione_id': '$_padiglione', if (_scelte.isNotEmpty) 'materie': _scelte.join(',')};

  Future<void> _leggi() async {
    if (_sede == null) return;
    final chiesto = '$_query';
    setState(() {
      _carico = true;
      _errore = null;
    });
    try {
      final r = await _api.get('$percorsoManutenzione/fascicolo', query: _query) as Map<String, dynamic>;
      if (mounted && chiesto == '$_query') setState(() => _riepilogo = r);
    } catch (e) {
      if (mounted && chiesto == '$_query') setState(() => _errore = e);
    } finally {
      if (mounted && chiesto == '$_query') setState(() => _carico = false);
    }
  }

  void _scegliEnte(String? chiave) {
    setState(() {
      _ente = chiave;
      _scelte.clear();
      final e = _enti.where((x) => x['chiave'] == chiave).firstOrNull;
      if (e != null) _scelte.addAll((e['materie'] as List).cast<String>());
    });
    _leggi();
  }

  Widget _scelta() => Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        SceltaSede(
          sedi: _sedi,
          scelta: _sede,
          onScelta: (v) => _scegliSede(v),
        ),
        if (_sede != null && _padiglioni.length > 1)
          DropdownMenu<int?>(
            key: ValueKey('padiglione-$_sede-$_padiglione-${_padiglioni.length}'),
            width: 280,
            initialSelection: _padiglioni.any((p) => p.$1 == _padiglione) ? _padiglione : null,
            label: const Text('Padiglione'),
            dropdownMenuEntries: [
              const DropdownMenuEntry(value: null, label: 'Tutta la sede'),
              for (final (id, nome) in _padiglioni) DropdownMenuEntry(value: id, label: nome),
            ],
            onSelected: (v) => _scegliSede(_sede, padiglione: v),
          ),
        if (_sede != null)
          OutlinedButton.icon(
              onPressed: () => _scegliSede(null), icon: const Icon(Icons.event_note_outlined), label: const Text('Tutte le scadenze')),
        if (_sede != null) LayoutBuilder(
          builder: (context, vincoli) => DropdownMenu<String?>(
            key: ValueKey('ente-$_ente-${_enti.length}'),
            width: vincoli.maxWidth < 420 ? vincoli.maxWidth : 420,
            initialSelection: _ente,
            label: const Text('Ente che controlla'),
            helperText: 'Propone le materie: si possono cambiare qui sotto',
            dropdownMenuEntries: [
              const DropdownMenuEntry(value: null, label: 'Tutti (tutte le materie)'),
              for (final e in _enti) DropdownMenuEntry(value: '${e['chiave']}', label: '${e['etichetta']}'),
            ],
            onSelected: _scegliEnte,
          ),
        ),
      ]);

  Widget _voce(Map<String, dynamic> v) {
    final tema = Theme.of(context);
    final documenti = (v['documenti'] as List).cast<Map<String, dynamic>>();
    final mancanti = documenti.where((d) => d['presente'] != true).length;
    final ultima = v['ultima'] as Map<String, dynamic>?;
    final righe = [
      [
        '${v['registro']}',
        if (v['di'] != null) '${v['di']}',
        if (v['padiglione'] != null) '${v['padiglione']}',
        if (v['stato'] != null) '${v['stato']}',
        if (v['data'] != null) formatData(v['data']),
        switch (v['esito']) {
          'scaduta' => 'SCADUTA il ${formatData(v['scadenza'])}',
          'in_scadenza' || 'ok' => 'scade il ${formatData(v['scadenza'])}',
          'senza_data' => 'senza scadenza scritta',
          _ => '',
        },
      ].where((x) => x.isNotEmpty).join(' · '),
      if (ultima != null) 'Ultima verifica: ${formatData(ultima['data'])}, ${ultima['etichetta']}',
      if (documenti.isNotEmpty) 'Documenti: ${documenti.map((d) => '${d['nome']}').join('; ')}',
    ];
    return ListTile(
      dense: true,
      contentPadding: EdgeInsets.only(left: v['figlia'] == true ? 28 : 8, right: 8),
      leading: v['senza_documento'] == true
          ? Icon(Icons.note_add_outlined, color: tema.colorScheme.error, semanticLabel: 'Senza documento')
          : mancanti > 0
              ? Icon(Icons.report_problem_outlined, color: tema.colorScheme.error, semanticLabel: 'File mancante sul disco')
              : Icon(documenti.isEmpty ? Icons.remove : Icons.description_outlined, semanticLabel: documenti.isEmpty ? '' : 'Con documento'),
      title: Text('${v['etichetta']}'),
      subtitle: Text.rich(TextSpan(children: [
        TextSpan(text: righe.join('\n')),
        if (v['senza_documento'] == true) TextSpan(text: v['mancano'] == null ? '\nSenza documento' : '\nMancano: ${v['mancano']}', style: TextStyle(color: tema.colorScheme.error)),
        if (mancanti > 0)
          TextSpan(text: '\nFile mancanti sul disco: $mancanti', style: TextStyle(color: tema.colorScheme.error)),
      ])),
      trailing: const Icon(Icons.open_in_new, size: 18, semanticLabel: 'Apri la scheda'),
      onTap: () async {
        await apriRigaRegistro(context,
            tabella: '${v['tabella']}', id: v['id'] as int, titolo: '${v['registro']}', scheda: v['scheda'] as String?);
        if (mounted) await _leggi();
      },
    );
  }

  Widget _risultato(Map<String, dynamic> r) {
    final tema = Theme.of(context);
    final troppo = r['troppo_grande'] == true;
    final nascosti = (r['nascosti'] as List? ?? const []).cast<String>();
    final materie = (r['materie'] as List).cast<Map<String, dynamic>>();
    bool daMostrare(Map<String, dynamic> v) =>
        !_soloMancanti || v['senza_documento'] == true || (v['documenti'] as List).any((d) => (d as Map)['presente'] != true);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Sezione(
        titolo: '${(r['sede'] as Map)['codice']} – ${(r['sede'] as Map)['denominazione']}'
            '${r['padiglione'] == null ? '' : ' · padiglione ${(r['padiglione'] as Map)['codice']} ${(r['padiglione'] as Map)['nome'] ?? ''}'}',
        azioni: [
          AzioneModifica(
            child: FilledButton.icon(
              key: const ValueKey('fascicolo-zip'),
              onPressed: troppo || (r['righe'] as num) == 0
                  ? null
                  : () => salvaFile(_api, '$percorsoManutenzione/fascicolo/zip', 'fascicolo.zip', query: _query),
              icon: const Icon(Icons.folder_zip_outlined),
              label: const Text('Scarica il fascicolo'),
            ),
          ),
          ScaricaTabella(
            titolo: 'Fascicolo ${(r['sede'] as Map)['codice']}',
            attivo: materie.isNotEmpty,
            intestazioni: const ['Materia', 'Registro', 'Voce', 'Di', 'Padiglione', 'Stato', 'Data', 'Scadenza', 'Esito', 'Ultima verifica', 'Documenti',
                'Senza documento', 'Mancano'], // fmt: skip
            righe: () => [
              for (final m in materie)
                for (final v in (m['voci'] as List).cast<Map<String, dynamic>>())
                  if (daMostrare(v))
                    [m['etichetta'], v['registro'], v['etichetta'], v['di'], v['padiglione'], v['stato'], v['data'], v['scadenza'], v['esito'],
                      (v['ultima'] as Map?)?['data'], [for (final d in v['documenti'] as List) (d as Map)['nome']].join('; '), v['senza_documento'], v['mancano']],
            ],
          ),
        ],
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            IconaStato(StatoSede.daJson(r)),
            const SizedBox(width: 8),
            Expanded(child: Text('Scadenze: ${r['testo']}')),
          ]),
          const SizedBox(height: 4),
          Text('Righe: ${r['righe']} · documenti: ${r['documenti']} (${dimensione(r['byte'])}) · righe senza documento: '
              '${r['senza_documento']} · file mancanti sul disco: ${r['mancanti']}'),
          if (troppo)
            Text('I file superano il massimo di ${dimensione(r['max_byte'])}: scegli meno materie.',
                style: TextStyle(color: tema.colorScheme.error)),
          if (nascosti.isNotEmpty) Text('Registri che non puoi vedere, non compresi: ${nascosti.join(', ')}.', style: tema.textTheme.bodySmall),
          FilterChip(
            label: const Text('Solo ciò che manca'),
            selected: _soloMancanti,
            onSelected: (v) => setState(() => _soloMancanti = v),
          ),
        ]),
      ),
      if (materie.isEmpty) const Padding(padding: EdgeInsets.all(16), child: Text('Nessuna riga nei registri per questa sede e queste materie.')),
      for (final m in materie)
        if ((m['voci'] as List).cast<Map<String, dynamic>>().any(daMostrare))
          Sezione(
            titolo: '${m['etichetta']}',
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Text('${m['testo']} · righe senza documento: ${m['senza_documento']}', style: tema.textTheme.bodySmall),
              for (final v in (m['voci'] as List).cast<Map<String, dynamic>>())
                if (daMostrare(v)) _voce(v),
            ]),
          ),
    ]);
  }

  @override
  Widget build(BuildContext context) => ListView(padding: const EdgeInsets.all(16), children: [
        _scelta(),
        if (_sede != null) ...[
        const SizedBox(height: 12),
        Wrap(spacing: 8, runSpacing: 6, children: [
          for (final m in _materie)
            FilterChip(
              key: ValueKey('materia-${m['chiave']}'),
              label: Text('${m['etichetta']}'),
              selected: _scelte.contains(m['chiave']),
              onSelected: (v) {
                setState(() => v ? _scelte.add('${m['chiave']}') : _scelte.remove(m['chiave']));
                _leggi();
              },
            ),
        ]),
        if (_materie.isNotEmpty && _scelte.isEmpty) Text('Nessuna materia scelta: tutte.', style: Theme.of(context).textTheme.bodySmall),
        ],
        const SizedBox(height: 12),
        if (_errore != null)
          Row(children: [
            Expanded(child: Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error))),
            TextButton.icon(
                onPressed: _materie.isEmpty ? _inizio : _leggi, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
          ]),
        if (_carico) const LinearProgressIndicator(semanticsLabel: 'Preparazione del riepilogo'),
        if (_sede == null)
          Sezione(titolo: 'Tutte le scadenze', child: ElencoScadenze(onSede: _scegliSede))
        else
          Sezione(titolo: 'Scadenze della sede', child: ElencoScadenze(sede: _sede, padiglione: _padiglione)),
        if (_riepilogo != null) _risultato(_riepilogo!),
      ]);
}
