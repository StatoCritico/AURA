import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_patrimonio.dart';
import 'visure_elenco_ente.dart';
import 'visure_sessione.dart';

/// Visure → Scarica (progettazione/aura_visure_sister.md, sezione 5): si scelgono le sedi (filtri per
/// ambito, comune, in uso o dismesse), i documenti e il catasto, e con la sessione `pronta` si avvia lo
/// scarico nel servizio. L'avanzamento si interroga ogni 3 s ([SessioneVisure]): l'API intanto archivia i
/// file nella cartella `visure`, per ambito e sede. Con la Consultazione personale c'è anche «Scarica tutti
/// i miei immobili» (cartella `_prove`).
class ScaricaVisure extends StatefulWidget {
  const ScaricaVisure({super.key});

  @override
  State<ScaricaVisure> createState() => _ScaricaVisureState();
}

class _ScaricaVisureState extends State<ScaricaVisure> with AutomaticKeepAliveClientMixin {
  late final SessioneVisure _sessione = context.read<SessioneVisure>();
  late final ApiPatrimonio _ap = _sessione.ap;
  List<Voce> _ambiti = const [];
  List<Voce> _comuni = const [];
  String _ambito = '';
  String _comune = '';
  String _dismesso = '0';
  List<Map<String, dynamic>> _sedi = const [];
  final Set<int> _scelte = {};
  final Set<String> _documenti = {...documentiVisure.keys};
  String _catasto = '';
  bool _avvio = false;

  @override
  bool get wantKeepAlive => true;

  @override
  void initState() {
    super.initState();
    _iniziale();
  }

  Future<void> _iniziale() async {
    try {
      final ambiti = await _ap.voci('ambiti');
      if (!mounted) return;
      setState(() => _ambiti = ambiti);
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
      final sedi = await _ap.visureSedi({'ambito_id': _ambito, 'comune_id': _comune, 'dismessa': _dismesso});
      if (!mounted) return;
      setState(() {
        _sedi = sedi;
        _scelte.retainAll(_sedi.map((s) => s['id'] as int));
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _avvia({required bool personale}) async {
    setState(() => _avvio = true);
    try {
      final documenti = [for (final d in documentiVisure.keys) if (_documenti.contains(d)) d];
      final r = personale
          ? await _ap.avviaLavoroPersonale(documenti)
          : await _ap.avviaLavoroVisure(sedeIds: _scelte.toList(), documenti: documenti, catasto: _catasto);
      await _sessione.segui(r);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _avvio = false);
    }
  }

  Future<void> _ferma() async {
    try {
      await _sessione.ferma();
    } catch (e) {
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

  /// Descrizione di una sede: comune, ambito, righe del catasto, particelle, ultimi documenti.
  String _descriviSede(Map<String, dynamic> s) {
    final particelle = (s['particelle'] as List?) ?? const [];
    final righe = s['righe_catasto'] ?? s['righe'];
    final ultimi = s['ultimi_documenti'];
    return [
      s['comune'] ?? 'comune mancante',
      if (s['ambito'] != null) 'ambito ${s['ambito']}',
      if (righe != null) '$righe righe catasto',
      particelle.isEmpty ? 'senza foglio/particella' : 'particelle ${particelle.join(', ')}',
      if (ultimi is Map && ultimi.isNotEmpty)
        'ultimi: ${ultimi.entries.map((e) => '${documentiVisure[e.key] ?? e.key} ${formatData(e.value)}').join(', ')}'
      else if (s['ultima_visura'] != null)
        'ultima visura ${formatData(s['ultima_visura'])}',
      if (s['dismessa'] == true) 'dismessa',
    ].join(' · ');
  }

  /// L'elenco delle sedi: alto 300 in una colonna sola, a tutta altezza nella colonna di destra ([espandi]).
  Widget _elencoSedi({bool espandi = false}) {
    final lista = ListView(children: [
      for (final s in _sedi)
        CheckboxListTile(
          dense: true,
          value: _scelte.contains(s['id']),
          title: Text(s['etichetta'].toString()),
          subtitle: Text(_descriviSede(s)),
          onChanged: (v) => setState(() => v == true ? _scelte.add(s['id'] as int) : _scelte.remove(s['id'])),
        ),
    ]);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: espandi ? MainAxisSize.max : MainAxisSize.min, children: [
        Row(children: [
          Expanded(child: Text('${_scelte.length} di ${_sedi.length} sedi scelte')),
          ScaricaTabella.mappe(titolo: 'Sedi e visure', compatto: true, elenco: _sedi, colonne: {
            'Sede': 'etichetta', 'Comune': 'comune', 'Ambito': 'ambito', 'Righe del catasto': (s) => s['righe_catasto'] ?? s['righe'],
            'Particelle': (s) => (s['particelle'] as List? ?? const []).join(', '), 'Ultima visura': 'ultima_visura',
            for (final d in documentiVisure.entries) 'Ultimo: ${d.value}': (s) => s['ultimi_documenti'] is Map ? s['ultimi_documenti'][d.key] : null,
            'Dismessa': 'dismessa',
          }),
          TextButton(
            key: const ValueKey('tutte-sedi'),
            onPressed: () => setState(() => _scelte.length == _sedi.length
                ? _scelte.clear()
                : _scelte.addAll(_sedi.map((s) => s['id'] as int))),
            child: Text(_scelte.length == _sedi.length && _sedi.isNotEmpty ? 'Nessuna' : 'Tutte'),
          ),
        ]),
        if (espandi) Expanded(child: lista) else SizedBox(height: 300, child: lista),
      ]);
  }

  Widget _sceltaDocumenti() => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Wrap(spacing: 8, runSpacing: 4, children: [
          for (final d in documentiVisure.entries)
            FilterChip(
              key: ValueKey('documento-${d.key}'),
              label: Text(d.value),
              selected: _documenti.contains(d.key),
              onSelected: (v) => setState(() => v ? _documenti.add(d.key) : _documenti.remove(d.key)),
            ),
        ]),
        const SizedBox(height: 12),
        SegmentedButton<String>(
          segments: const [
            ButtonSegment(value: '', label: Text('Fabbricati e terreni')),
            ButtonSegment(value: 'F', label: Text('Fabbricati')),
            ButtonSegment(value: 'T', label: Text('Terreni')),
          ],
          selected: {_catasto},
          onSelectionChanged: (s) => setState(() => _catasto = s.first),
        ),
        const SizedBox(height: 4),
        Text('Dove il canale non offre un documento (XML o storica nella Consultazione personale, planimetria di un '
            'terreno) l\'esito è «non disponibile», non un errore.',
            style: Theme.of(context).textTheme.bodySmall),
      ]);

  /// Perché «Scarica» è spento (null se si può avviare).
  String? _motivo() {
    if (!_sessione.puoUsare) return null; // ci pensa AzioneModifica
    if (_sessione.lavoroInCorso) return 'C\'è già uno scarico in corso.';
    if (!_sessione.pronta) return 'Prima entra nell\'area riservata dell\'Agenzia dalla scheda Accedi.';
    if (_documenti.isEmpty) return 'Scegli almeno un documento.';
    return null;
  }

  Widget _avvii() {
    final motivo = _motivo();
    final puo = motivo == null && !_avvio;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Wrap(spacing: 12, runSpacing: 8, children: [
        AzioneModifica(
          child: FilledButton.icon(
            key: const ValueKey('avvia-scarico'),
            onPressed: puo && _scelte.isNotEmpty ? () => _avvia(personale: false) : null,
            icon: const Icon(Icons.cloud_download_outlined),
            label: Text('Scarica (${_scelte.length} sedi)'),
          ),
        ),
        // 21/12/2026: entrato per conto dell'ente, l'elenco dei suoi immobili si legge con «Leggi l'elenco» (in alto):
        // lo scarico di tutti i documenti di tutti gli immobili non si offre (centinaia di immobili, ore di lavoro)
        if (_sessione.personale && !_sessione.perContoDellEnte)
          AzioneModifica(
            child: OutlinedButton.icon(
              key: const ValueKey('avvia-personale'),
              onPressed: puo ? () => _avvia(personale: true) : null,
              icon: const Icon(Icons.person_outline),
              label: const Text('Scarica tutti i miei immobili'),
            ),
          ),
      ]),
      if (motivo != null) ...[
        const SizedBox(height: 6),
        Text(motivo, style: Theme.of(context).textTheme.bodySmall),
      ],
      if (_sessione.personale && !_sessione.perContoDellEnte)
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Text('Consultazione personale: i documenti vanno nella cartella _prove con il tuo nome.',
              style: Theme.of(context).textTheme.bodySmall),
        ),
    ]);
  }

  Widget _avanzamento(ThemeData tema) {
    final l = _sessione.lavoro;
    if (l == null) return const SizedBox.shrink();
    final risultati = [for (final r in (l['risultati'] as List? ?? const [])) r as Map<String, dynamic>];
    int conta(String chiave, String esito) => (l[chiave] as int?) ?? risultati.where((r) => r['esito'] == esito).length;
    final totale = (l['totale'] as int?) ?? 0;
    final fatti = (l['fatti'] as int?) ?? risultati.length;
    final ok = conta('ok', 'ok');
    final nonDisponibili = conta('non_disponibili', 'non_disponibile');
    final errori = conta('errori', 'errore');
    // immobili distinti: la chiave del lavoro (una per immobile) o, in mancanza, i dati catastali
    final immobili = {
      for (final r in risultati)
        if (r['chiave'] != null)
          'k${r['chiave']}'
        else if (r['immobile'] is Map)
          [for (final k in const ['belfiore', 'comune', 'catasto', 'sezione', 'foglio', 'particella', 'subalterno'])
            '${(r['immobile'] as Map)[k] ?? ''}'].join('|'),
    }.length;
    final stato = '${l['stato'] ?? ''}';
    const etichette = {
      'in_coda': 'in coda',
      'in_corso': 'in corso',
      'completato': 'completato',
      'fermato': 'fermato',
      'errore': 'in errore',
    };
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [
        Expanded(
          // 20/12/2026: il contatore è dei documenti (un immobile ne ha più d'uno): lo si dice, con gli immobili
          child: Text(l['solo_elenco'] == true
              ? 'Lettura dell\'elenco degli immobili ${etichette[stato] ?? stato}'
              : 'Scarico ${etichette[stato] ?? stato}: $fatti di $totale documenti'
                  '${immobili > 0 ? ' · $immobili ${immobili == 1 ? 'immobile' : 'immobili'}' : ''}',
              style: tema.textTheme.titleSmall),
        ),
        if (_sessione.lavoroInCorso)
          AzioneModifica(
            child: OutlinedButton.icon(onPressed: _ferma, icon: const Icon(Icons.stop), label: const Text('Ferma')),
          )
        else
          TextButton(onPressed: _sessione.chiudiLavoro, child: const Text('Nuovo scarico')),
      ]),
      const SizedBox(height: 6),
      LinearProgressIndicator(value: totale > 0 ? (fatti / totale).clamp(0.0, 1.0) : (_sessione.lavoroInCorso ? null : 0)),
      const SizedBox(height: 6),
      Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('ok $ok · non disponibili $nonDisponibili · errori $errori', key: const ValueKey('conteggi-scarico')),
        ScaricaTabella.mappe(titolo: 'Esiti dello scarico', compatto: true, elenco: risultati, colonne: {
          'Documento': (r) => documentiVisure[r['documento']] ?? r['documento'],
          for (final k in const ['comune', 'catasto', 'sezione', 'foglio', 'particella', 'subalterno'])
            '${k[0].toUpperCase()}${k.substring(1)}': (r) => (r['immobile'] as Map?)?[k],
          'Esito': 'esito', 'Messaggio': 'messaggio', 'File': (r) => (r['file'] as Map?)?['nome'],
        }),
      ]),
      if (l['messaggio'] != null) Text('${l['messaggio']}'),
      if (l['errore_interrogazione'] != null)
        Text('${l['errore_interrogazione']}', style: TextStyle(color: tema.colorScheme.error)),
      const SizedBox(height: 6),
      ConstrainedBox(
        constraints: const BoxConstraints(maxHeight: 320),
        child: ListView(shrinkWrap: true, children: [
          for (final r in risultati.reversed) _esito(tema, r),
        ]),
      ),
    ]);
  }

  Widget _esito(ThemeData tema, Map<String, dynamic> r) {
    final esito = '${r['esito']}';
    final (icona, colore) = switch (esito) {
      'ok' => (Icons.check_circle_outline, Colors.green.shade700),
      'non_disponibile' => (Icons.remove_circle_outline, tema.colorScheme.onSurfaceVariant),
      _ => (Icons.error_outline, tema.colorScheme.error),
    };
    final i = (r['immobile'] as Map<String, dynamic>?) ?? const {};
    final immobile = [
      if (i['comune'] != null || i['belfiore'] != null) '${i['comune'] ?? i['belfiore']}',
      if (i['catasto'] != null) '${i['catasto']}',
      if ((i['sezione'] ?? '').toString().isNotEmpty) 'sez ${i['sezione']}',
      if (i['foglio'] != null) 'fg ${i['foglio']}',
      if (i['particella'] != null) 'part ${i['particella']}',
      if ((i['subalterno'] ?? '').toString().isNotEmpty) 'sub ${i['subalterno']}',
    ].join(' ');
    final file = r['file'] as Map<String, dynamic>?;
    return ListTile(
      dense: true,
      leading: Icon(icona, color: colore),
      title: Text('${documentiVisure[r['documento']] ?? r['documento']}${immobile.isEmpty ? '' : ' — $immobile'}'),
      subtitle: Text([
        if (r['messaggio'] != null && '${r['messaggio']}'.isNotEmpty) '${r['messaggio']}',
        if (file != null) '${file['nome']}${file['byte'] != null ? ' (${dimensioneFile(file['byte'])})' : ''}',
      ].join(' · ')),
    );
  }

  /// Larghezza da cui la scheda si divide in due colonne.
  static const larghezzaDueColonne = 1100.0;

  @override
  Widget build(BuildContext context) {
    super.build(context);
    context.watch<SessioneVisure>();
    final tema = Theme.of(context);
    // 21/12/2026: con l'elenco dell'ente in cima la pagina era troppo lunga (su e giù per seguire lo scarico): da
    // [larghezzaDueColonne] a sinistra l'elenco dell'ente, lo scarico e gli esiti, a destra sedi e documenti
    final elencoEnte = [
      if (_sessione.personale) ...[
        const ElencoEnteVisure(),
        const Divider(height: 32),
      ],
    ];
    final scarico = [
      Text('3. Scarico', style: tema.textTheme.titleMedium),
      const SizedBox(height: 8),
      _avvii(),
      const SizedBox(height: 16),
      _avanzamento(tema),
    ];
    final documenti = [
      Text('2. Documenti', style: tema.textTheme.titleMedium),
      const SizedBox(height: 8),
      _sceltaDocumenti(),
    ];
    return LayoutBuilder(builder: (context, vincoli) {
      if (vincoli.maxWidth < larghezzaDueColonne) {
        return ListView(padding: const EdgeInsets.all(16), children: [
          ...elencoEnte,
          Text('1. Sedi', style: tema.textTheme.titleMedium),
          const SizedBox(height: 8),
          _filtri(),
          const SizedBox(height: 8),
          _elencoSedi(),
          const Divider(height: 32),
          ...documenti,
          const Divider(height: 32),
          ...scarico,
        ]);
      }
      return Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(
          key: const ValueKey('colonna-scarico'),
          child: ListView(padding: const EdgeInsets.all(16), children: [...elencoEnte, ...scarico]),
        ),
        const VerticalDivider(width: 1),
        Expanded(
          key: const ValueKey('colonna-sedi'),
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('1. Sedi', style: tema.textTheme.titleMedium),
              const SizedBox(height: 8),
              _filtri(),
              const SizedBox(height: 8),
              Expanded(child: _elencoSedi(espandi: true)),
              const Divider(height: 32),
              ...documenti,
            ]),
          ),
        ),
      ]);
    });
  }
}

/// 1536 → "1,5 kB"; 2500000 → "2,4 MB".
String dimensioneFile(Object? byte) {
  final n = byte is num ? byte.toDouble() : double.tryParse('$byte');
  if (n == null) return '—';
  String una(double v) => v.toStringAsFixed(v < 10 ? 1 : 0).replaceAll('.', ',');
  if (n < 1024) return '${n.toInt()} byte';
  if (n < 1024 * 1024) return '${una(n / 1024)} kB';
  return '${una(n / 1024 / 1024)} MB';
}
