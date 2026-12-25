import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comune.dart';
import 'prezzari_comune.dart';
import 'prezzari_importa.dart';

/// I prezzari dell'ente: importazione, dati, esportazione per PriMus.
class ElencoPrezzari extends StatelessWidget {
  const ElencoPrezzari({super.key, required this.stato, required this.apri});

  final StatoPrezzari stato;
  final ValueChanged<String> apri;

  Future<void> _importa(BuildContext context, [Dati? in_]) async {
    final contratto = context.read<ContrattoScelto>();
    final f = await stato.scegli(formatiPrezzario);
    if (f == null || !context.mounted) return;
    final fatto = await showDialog<bool>(
        context: context, barrierDismissible: false, builder: (_) => ImportaPrezzario(stato: stato, file: f, destinazione: in_, contratto: contratto));
    if (fatto == true) await stato.carica();
  }

  Future<void> _daComputi(BuildContext context) async {
    final contratto = context.read<ContrattoScelto>();
    final fatto = await showDialog<bool>(context: context, builder: (_) => ElencoDaComputi(stato: stato, contratto: contratto));
    if (fatto == true) await stato.carica();
  }

  Future<void> _capitolo(BuildContext context, Dati p) async {
    final c = await showDialog<String>(context: context, builder: (_) => ScegliCapitolo(stato: stato, prezzario: p));
    if (c != null && context.mounted) await esportaPrezzario(context, stato, p, 'xpwe', capitolo: c);
  }

  Future<void> _azione(BuildContext context, Dati p, String a) async {
    switch (a) {
      case 'capitolo':
        await _capitolo(context, p);
      case 'aggiorna':
        await _importa(context, p);
      case 'dati':
        final contratto = context.read<ContrattoScelto>();
        final fatto = await showDialog<bool>(context: context, builder: (_) => FinestraDati(stato: stato, prezzario: p, contratto: contratto));
        if (fatto == true) await stato.carica();
      case 'originale':
        await salvaFile(stato.api, '$basePrezzari/${p['id']}/file', '${p['nome_file']}');
      case 'elimina':
        if (!await conferma(context, 'Togli il prezzario', 'Togliere «${p['nome']}» con le sue ${p['numero_voci']} voci dagli elenchi?')) return;
        try {
          await stato.api.delete('$basePrezzari/${p['id']}');
          await stato.carica();
        } catch (e) {
          if (context.mounted) mostraErrore(context, e);
        }
      default:
        await esportaPrezzario(context, stato, p, a);
    }
  }

  @override
  Widget build(BuildContext context) {
    final elenco = stato.prezzari ?? const <Dati>[];
    final testi = Theme.of(context).textTheme;
    return ListView(padding: const EdgeInsets.all(16), children: [
      Wrap(spacing: 8, runSpacing: 8, children: [
        AzioneModifica(
          child: FilledButton.icon(
              key: const ValueKey('importa-prezzario'), onPressed: () => _importa(context), icon: const Icon(Icons.upload_file_outlined), label: const Text('Importa un prezzario')),
        ),
        AzioneModifica(
          child: OutlinedButton.icon(onPressed: () => _daComputi(context), icon: const Icon(Icons.calculate_outlined), label: const Text('Da un file di Computi e SAL')),
        ),
        ScaricaTabella.mappe(titolo: 'Prezzari', elenco: elenco, colonne: {
          'Nome': 'nome', 'Tipo': (p) => stato.tipi[p['tipo']] ?? p['tipo'], 'Anno': 'anno', 'Territorio': 'territorio', 'Contratto': 'contratto', 'Voci': 'numero_voci', 'Fonte': 'fonte',
        }),
      ]),
      const SizedBox(height: 8),
      Text(
          'Formati: XPWE di PriMus, Excel, CSV e XML dei prezzari regionali. Quando la Regione pubblica anche l\'XML, è il più completo. '
          'Ogni prezzario si scarica in XPWE e si apre in PriMus come listino. Le edizioni superate restano: servono ai lavori precedenti.',
          style: testi.bodySmall),
      const SizedBox(height: 12),
      if (stato.prezzari != null && elenco.isEmpty) const Text('Nessun prezzario: importane uno per cercare le voci, confrontare le edizioni e verificare i computi.'),
      for (final p in elenco)
        Card(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 8, 12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text('${p['nome']}', style: testi.titleMedium),
                    const SizedBox(height: 2),
                    Text(
                        [
                          stato.tipi[p['tipo']] ?? '${p['tipo']}',
                          if (p['anno'] != null) '${p['anno']}',
                          if (p['territorio'] != null) '${p['territorio']}',
                          if (p['contratto'] != null) 'contratto ${p['contratto']}',
                          '${euro(p['numero_voci'], decimali: 0)} voci',
                        ].join(' · '),
                        style: testi.bodyMedium),
                    if (p['fonte'] != null) Text('Fonte: ${p['fonte']}', style: testi.bodySmall),
                    AvvisoValidita(p),
                    if (statoEdizione(p) != null) Text('${statoEdizione(p)![0].toUpperCase()}${statoEdizione(p)!.substring(1)}', style: testi.bodySmall),
                  ]),
                ),
                PopupMenuButton<String>(
                  key: ValueKey('azioni-${p['id']}'),
                  tooltip: 'Altre azioni',
                  onSelected: (a) => _azione(context, p, a),
                  itemBuilder: (_) {
                    final si = !soloConsultazione(context);
                    return [
                      PopupMenuItem(value: 'capitolo', enabled: si, child: const Text('XPWE di un capitolo…')),
                      for (final f in formatiUscita.entries.skip(1)) PopupMenuItem(value: f.key, enabled: si, child: Text(f.value)),
                      if (p['nome_file'] != null) PopupMenuItem(value: 'originale', enabled: si, child: const Text('File importato')),
                      const PopupMenuDivider(),
                      PopupMenuItem(value: 'aggiorna', enabled: si, child: const Text('Aggiorna o sostituisci da file…')),
                      PopupMenuItem(value: 'dati', enabled: si, child: const Text('Modifica i dati…')),
                      PopupMenuItem(value: 'elimina', enabled: si, child: const Text('Togli')),
                    ];
                  },
                ),
              ]),
              const SizedBox(height: 8),
              Wrap(spacing: 8, runSpacing: 4, children: [
                FilledButton.tonalIcon(onPressed: () => apri('${p['id']}'), icon: const Icon(Icons.search), label: const Text('Cerca voci')),
                AzioneModifica(
                  child: OutlinedButton.icon(
                      key: ValueKey('xpwe-${p['id']}'),
                      onPressed: p['numero_voci'] == 0 ? null : () => esportaPrezzario(context, stato, p, 'xpwe'),
                      icon: const Icon(Icons.download_outlined),
                      label: const Text('XPWE per PriMus')),
                ),
              ]),
            ]),
          ),
        ),
    ]);
  }
}

/// Capitoli del prezzario con il numero di voci; restituisce il percorso scelto.
class ScegliCapitolo extends StatefulWidget {
  const ScegliCapitolo({super.key, required this.stato, required this.prezzario});

  final StatoPrezzari stato;
  final Dati prezzario;

  @override
  State<ScegliCapitolo> createState() => _ScegliCapitoloState();
}

class _ScegliCapitoloState extends State<ScegliCapitolo> {
  List<Dati>? _capitoli;
  Object? _errore;
  String _filtro = '';

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final r = await widget.stato.api.get('$basePrezzari/${widget.prezzario['id']}/capitoli') as Dati;
      if (mounted) setState(() => _capitoli = (r['capitoli'] as List).cast<Dati>());
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final visibili = [for (final c in _capitoli ?? const <Dati>[]) if ('${c['percorso']}'.toLowerCase().contains(_filtro.toLowerCase())) c];
    return AlertDialog(
      title: const Text('Scegli il capitolo'),
      content: SizedBox(
        width: 560,
        height: 480,
        child: Column(children: [
          TextField(decoration: const InputDecoration(prefixIcon: Icon(Icons.search), hintText: 'Filtra', isDense: true), onChanged: (t) => setState(() => _filtro = t)),
          if (_errore != null) Text('$_errore') else if (_capitoli == null) const LinearProgressIndicator(),
          if (_capitoli?.isEmpty ?? false) const Padding(padding: EdgeInsets.all(12), child: Text('Questo prezzario non ha capitoli.')),
          Expanded(
            child: ListView.builder(
              itemCount: visibili.length,
              itemBuilder: (_, i) => ListTile(
                dense: true,
                contentPadding: EdgeInsets.only(left: 8.0 + 16 * (visibili[i]['livello'] as int), right: 8),
                title: Text('${visibili[i]['nome']}'),
                trailing: Text('${visibili[i]['voci']}'),
                onTap: () => Navigator.pop(context, '${visibili[i]['percorso']}'),
              ),
            ),
          ),
        ]),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla'))],
    );
  }
}

/// Elenco prezzi di un contratto da un XPWE già in Computi e SAL.
class ElencoDaComputi extends StatefulWidget {
  const ElencoDaComputi({super.key, required this.stato, required this.contratto});

  final StatoPrezzari stato;
  final ContrattoScelto contratto;

  @override
  State<ElencoDaComputi> createState() => _ElencoDaComputiState();
}

class _ElencoDaComputiState extends State<ElencoDaComputi> {
  int? _contratto;
  List<Dati>? _file;
  String? _scelto, _errore;
  bool _usate = true, _lavoro = false;

  @override
  void initState() {
    super.initState();
    widget.contratto.addListener(_carica);
    _carica();
  }

  @override
  void dispose() {
    widget.contratto.removeListener(_carica);
    super.dispose();
  }

  Future<void> _carica() async {
    final id = _contratto = widget.contratto.id;
    setState(() {
      _file = null;
      _scelto = null;
    });
    if (id == null) return;
    try {
      final r = await widget.stato.api.get('$basePrezzari/file-computi', query: {'contratto_id': '$id'}) as Dati;
      if (mounted && id == _contratto) setState(() => _file = (r['file'] as List).cast<Dati>());
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    }
  }

  Future<void> _crea() async {
    if (await salvaDallaFinestra(context, () => widget.stato.api.post('$basePrezzari/da-file', {'file_id': _scelto, 'solo_usate': _usate}),
            (e, l) => setState(() {
              _errore = e;
              _lavoro = l;
            })) &&
        mounted) {
      Navigator.pop(context, true);
    }
  }

  @override
  Widget build(BuildContext context) => FinestraLarga(
        titolo: 'Elenco prezzi del contratto',
        larghezza: 600,
        azioni: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: _scelto == null || _lavoro ? null : _crea, child: const Text('Crea l\'elenco')),
        ],
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          ChangeNotifierProvider.value(value: widget.contratto, child: const SceltaContratto()),
          const SizedBox(height: 12),
          if (widget.contratto.id == null) const Text('Scegli il contratto per vedere i file XPWE caricati in Computi e SAL.'),
          if (_file?.isEmpty ?? false) const Text('Nessun XPWE in Computi e SAL per questo contratto.'),
          RadioGroup<String>(
            groupValue: _scelto,
            onChanged: (v) => setState(() => _scelto = v),
            child: Column(children: [
              for (final f in _file ?? const <Dati>[])
                RadioListTile<String>(
                  value: '${f['id']}',
                  contentPadding: EdgeInsets.zero,
                  title: Text('${f['titolo'] ?? f['nome_file']}'),
                  subtitle: Text('${f['tipo']} · ${f['totale'] == null ? 'totale non disponibile' : '${euro(f['totale'])} €'}'),
                ),
            ]),
          ),
          if (_file?.isNotEmpty ?? false)
            CheckboxListTile(
              value: _usate,
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              title: const Text('Solo le voci usate nel file'),
              onChanged: (v) => setState(() => _usate = v ?? true),
            ),
          if (_errore != null) Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        ]),
      );
}
