import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../scarica_tabella.dart';
import '../trasparenza/browser.dart' show scaricaBytes;
import 'procedimento_api.dart';

/// Rotte di api/src/routers/fascicolo_opera.py.
const baseFascicolo = '/api/v1/fascicolo';

/// «1,2 MB».
String dimensione(num byte) => byte < 1024 * 1024 ? '${(byte / 1024).ceil()} kB' : '${(byte / 1024 / 1024).toStringAsFixed(1).replaceAll('.', ',')} MB';

/// Sceglie uno o più file della cartella del contratto: prima quelli della fase del documento.
class ScegliFile extends StatefulWidget {
  const ScegliFile({super.key, required this.titolo, required this.file, required this.fase, required this.gia});

  final String titolo;
  final List<Map<String, dynamic>> file;
  final String fase;
  final Set<String> gia;

  @override
  State<ScegliFile> createState() => _ScegliFileState();
}

class _ScegliFileState extends State<ScegliFile> {
  late final Set<String> _scelti = {...widget.gia};
  String _testo = '';

  @override
  Widget build(BuildContext context) {
    final parole = _testo.toLowerCase().split(RegExp(r'\s+')).where((p) => p.isNotEmpty);
    final trovati = [for (final f in widget.file) if (parole.every('${f['percorso']}'.toLowerCase().contains)) f];
    final ordinati = [...trovati.where((f) => '${f['percorso']}'.startsWith(widget.fase)), ...trovati.where((f) => !'${f['percorso']}'.startsWith(widget.fase))];
    return AlertDialog(
      title: Text(widget.titolo),
      content: SizedBox(
        width: 620,
        height: 460,
        child: widget.file.isEmpty
            ? const Text('Nella cartella del contratto non ci sono file.')
            : Column(children: [
                TextField(decoration: const InputDecoration(labelText: 'Cerca nel nome', prefixIcon: Icon(Icons.search)), onChanged: (v) => setState(() => _testo = v)),
                Expanded(
                  child: ListView.builder(
                    itemCount: ordinati.length,
                    itemBuilder: (context, i) {
                      final p = '${ordinati[i]['percorso']}';
                      return CheckboxListTile(
                        contentPadding: EdgeInsets.zero,
                        controlAffinity: ListTileControlAffinity.leading,
                        value: _scelti.contains(p),
                        title: Text(p.split('/').last),
                        subtitle: Text('${p.contains('/') ? p.substring(0, p.lastIndexOf('/')) : ''} · ${formatData(ordinati[i]['data'])}'),
                        onChanged: (v) => setState(() => v == true ? _scelti.add(p) : _scelti.remove(p)),
                      );
                    },
                  ),
                ),
              ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(onPressed: _scelti.isEmpty ? null : () => Navigator.pop(context, [for (final f in widget.file) if (_scelti.contains(f['percorso'])) '${f['percorso']}']), child: const Text('Abbina')),
      ],
    );
  }
}

class ChiediMotivo extends StatefulWidget {
  const ChiediMotivo({super.key, required this.documento});

  final String documento;

  @override
  State<ChiediMotivo> createState() => _ChiediMotivoState();
}

class _ChiediMotivoState extends State<ChiediMotivo> {
  final _motivo = TextEditingController();

  @override
  void dispose() {
    _motivo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Non è necessario'),
        content: SizedBox(
          width: 480,
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(widget.documento),
            TextField(
              controller: _motivo,
              autofocus: true,
              minLines: 2,
              maxLines: 5,
              maxLength: 1000,
              decoration: const InputDecoration(labelText: 'Perché non serve'),
              onChanged: (_) => setState(() {}),
            ),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: _motivo.text.trim().isEmpty ? null : () => Navigator.pop(context, _motivo.text.trim()), child: const Text('Salva')),
        ],
      );
}

/// Destinatario, fasi e file del pacchetto; prepara lo zip e lo scarica.
class PreparaPacchetto extends StatefulWidget {
  const PreparaPacchetto({super.key, required this.api, required this.contrattoId, required this.fascicolo});

  final ApiClient api;
  final String contrattoId;
  final Map<String, dynamic> fascicolo;

  @override
  State<PreparaPacchetto> createState() => _PreparaPacchettoState();
}

class _PreparaPacchettoState extends State<PreparaPacchetto> {
  final _descrizione = TextEditingController();
  late final List<Map<String, dynamic>> _sezioni = (widget.fascicolo['sezioni'] as List).cast<Map<String, dynamic>>();
  late final List<Map<String, dynamic>> _destinatari = (widget.fascicolo['destinatari'] as List).cast<Map<String, dynamic>>();
  late String _destinatario = '${_destinatari.first['codice']}';

  /// codice della fase -> (cartella, file con il loro contratto), solo dove ci sono file.
  late final Map<String, (String, List<(String, Map<String, dynamic>)>)> _fasi = _raccogli();
  final _scelte = <String>{};
  final _esclusi = <(String, String)>{};
  bool _inCorso = false;
  String? _messaggio;

  Map<String, (String, List<(String, Map<String, dynamic>)>)> _raccogli() {
    final out = <String, (String, List<(String, Map<String, dynamic>)>)>{};
    for (final s in _sezioni) {
      for (final f in (s['fasi'] as List).cast<Map<String, dynamic>>()) {
        for (final x in (f['file'] as List).cast<Map<String, dynamic>>()) {
          (out['${f['codice']}'] ??= ('${f['cartella']}', [])).$2.add(('${s['contratto_id']}', x));
        }
      }
    }
    return Map.fromEntries(out.entries.toList()..sort((a, b) => a.key.compareTo(b.key)));
  }

  @override
  void initState() {
    super.initState();
    _proponi();
  }

  @override
  void dispose() {
    _descrizione.dispose();
    super.dispose();
  }

  void _proponi() {
    final fasi = [for (final f in _destinatari.firstWhere((d) => d['codice'] == _destinatario)['fasi'] as List) '$f'];
    _scelte
      ..clear()
      ..addAll(_fasi.keys.where((c) => fasi.isEmpty || fasi.contains(c)));
  }

  /// Le fasi scelte e quelle del destinatario che non hanno nemmeno un file: l'indice deve dire che cosa manca anche lì.
  List<String> get _daMandare {
    final sue = [for (final f in _destinatari.firstWhere((d) => d['codice'] == _destinatario)['fasi'] as List) '$f'];
    return {
      ..._scelte,
      for (final f in (_sezioni.first['fasi'] as List).cast<Map<String, dynamic>>())
        if (!_fasi.containsKey('${f['codice']}') && (sue.isEmpty || sue.contains('${f['codice']}'))) '${f['codice']}',
    }.toList()
      ..sort();
  }

  List<Map<String, dynamic>> get _file => [
        for (final c in _scelte)
          for (final (contratto, f) in _fasi[c]!.$2)
            if (!_esclusi.contains((contratto, '${f['percorso']}'))) f,
      ];

  Future<void> _prepara() async {
    final fatto = await salvaDallaFinestra(context, () async {
      final byte = await widget.api.postBytes('$baseFascicolo/${widget.contrattoId}/pacchetti', {
        'destinatario': _destinatario,
        'descrizione': _descrizione.text.trim(),
        'fasi': _daMandare,
        'esclusi': [for (final (c, p) in _esclusi) {'contratto_id': c, 'percorso': p}],
        'incarichi': [for (final s in _sezioni.skip(1)) '${s['contratto_id']}'],
      });
      scaricaBytes(byte, 'fascicolo_$_destinatario.zip');
    }, (e, inCorso) => setState(() {
          _messaggio = e;
          _inCorso = inCorso;
        }));
    if (fatto && mounted) Navigator.pop(context, true);
  }

  @override
  Widget build(BuildContext context) {
    final file = _file, byte = file.fold<int>(0, (n, f) => n + (f['byte'] as int)), massimo = widget.fascicolo['max_byte'] as int;
    final tema = Theme.of(context);
    return AlertDialog(
      title: const Text('Prepara un pacchetto'),
      insetPadding: const EdgeInsets.all(16),
      content: SizedBox(
        width: 620,
        child: SingleChildScrollView(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
            const Text('Uno zip con i file scelti e l\'indice (Excel e pagina da stampare). Si scarica e resta scritto nel registro: AURA non lo invia a nessuno.'),
            const SizedBox(height: 12),
            DropdownButtonFormField<String>(
              initialValue: _destinatario,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Per chi è'),
              items: [for (final d in _destinatari) DropdownMenuItem(value: '${d['codice']}', child: Text('${d['nome']}'))],
              onChanged: (v) => setState(() {
                _destinatario = v ?? _destinatario;
                _proponi();
              }),
            ),
            const SizedBox(height: 12),
            TextField(controller: _descrizione, maxLength: 255, decoration: const InputDecoration(labelText: 'Descrizione (facoltativa)')),
            Text('Fasi e file', style: tema.textTheme.titleSmall),
            for (final MapEntry(key: codice, value: (cartella, elenco)) in _fasi.entries)
              ExpansionTile(
                key: Key('pacchetto-$codice'),
                tilePadding: EdgeInsets.zero,
                leading: Checkbox(
                  semanticLabel: cartella,
                  value: _scelte.contains(codice),
                  onChanged: (v) => setState(() => v == true ? _scelte.add(codice) : _scelte.remove(codice)),
                ),
                title: Text(cartella),
                subtitle: Text('${elenco.length} file'),
                children: [
                  for (final (contratto, f) in elenco)
                    CheckboxListTile(
                      dense: true,
                      enabled: _scelte.contains(codice),
                      controlAffinity: ListTileControlAffinity.leading,
                      value: _scelte.contains(codice) && !_esclusi.contains((contratto, '${f['percorso']}')),
                      title: Text('${f['nome']}'),
                      subtitle: Text(dimensione(f['byte'] as int)),
                      onChanged: (v) => setState(() => v == true ? _esclusi.remove((contratto, '${f['percorso']}')) : _esclusi.add((contratto, '${f['percorso']}'))),
                    ),
                ],
              ),
            const SizedBox(height: 8),
            Text('${file.length} file, ${dimensione(byte)}${byte > massimo ? '. Troppo grande: il massimo è ${dimensione(massimo)}, togli qualche fase.' : ''}',
                style: byte > massimo ? TextStyle(color: tema.colorScheme.error) : null),
            const Text('Prima di consegnarlo controlla che non ci siano dati personali che il destinatario non deve vedere.'),
          ]),
        ),
      ),
      actions: [
        if (_messaggio != null) Semantics(liveRegion: true, child: Text(_messaggio!, style: TextStyle(color: tema.colorScheme.error))),
        TextButton(onPressed: _inCorso ? null : () => Navigator.pop(context, false), child: const Text('Annulla')),
        FilledButton(
            onPressed: _inCorso || file.isEmpty || byte > massimo ? null : _prepara,
            child: Text(_inCorso ? 'Preparo…' : 'Prepara e scarica')),
      ],
    );
  }
}

/// I pacchetti già preparati: chi, quando, per chi, impronta.
class RegistroPacchetti extends StatefulWidget {
  const RegistroPacchetti({super.key, required this.api, required this.contrattoId});

  final ApiClient api;
  final String contrattoId;

  @override
  State<RegistroPacchetti> createState() => _RegistroPacchettiState();
}

class _RegistroPacchettiState extends State<RegistroPacchetti> {
  late final Future<Map<String, dynamic>> _dati = _leggi();

  Future<Map<String, dynamic>> _leggi() async => await widget.api.get('$baseFascicolo/${widget.contrattoId}/pacchetti') as Map<String, dynamic>;

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Pacchetti fatti'),
        insetPadding: const EdgeInsets.all(16),
        content: SizedBox(
          width: 680,
          height: 460,
          child: Caricamento<Map<String, dynamic>>(
            future: _dati,
            builder: (context, d) {
              final elenco = (d['pacchetti'] as List).cast<Map<String, dynamic>>();
              if (elenco.isEmpty) return const Text('Nessun pacchetto preparato per questo contratto.');
              return ListView(children: [
                Align(
                  alignment: Alignment.centerRight,
                  child: ScaricaTabella.mappe(titolo: 'Pacchetti del fascicolo', voce: 'procedimento.fascicolo', elenco: elenco, colonne: const {
                    'Data': 'creato_il', 'Preparato da': 'creato_da', 'Per': 'destinatario_nome', 'Descrizione': 'descrizione', 'File': 'documenti',
                    'Documenti mancanti': 'mancanti', 'Byte': 'dimensione', 'Nome': 'nome_file', 'SHA-256': 'sha256',
                  }),
                ),
                const Text('Con l\'impronta SHA-256 si controlla che uno zip sia proprio quello preparato qui. AURA non conserva il file.'),
                for (final p in elenco)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text('${dataOra(p['creato_il'])} – ${p['destinatario_nome']}'),
                    subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Text('${p['creato_da']} · ${p['documenti']} file, ${dimensione(p['dimensione'] as int)}${p['mancanti'] == 0 ? '' : ' · mancavano ${p['mancanti']} documenti'}'),
                      if (p['descrizione'] != null) Text('${p['descrizione']}'),
                      SelectableText('SHA-256 ${p['sha256']}', style: Theme.of(context).textTheme.bodySmall),
                    ]),
                  ),
              ]);
            },
          ),
        ),
        actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi'))],
      );
}

/// L'elenco dei documenti attesi dell'ente. Lo cambia solo l'amministratore. Restituisce true se è cambiato.
class DocumentiAttesi extends StatefulWidget {
  const DocumentiAttesi({super.key, required this.api});

  final ApiClient api;

  @override
  State<DocumentiAttesi> createState() => _DocumentiAttesiState();
}

class _DocumentiAttesiState extends State<DocumentiAttesi> {
  static const _percorso = '$baseFascicolo/attesi';
  Map<String, dynamic>? _d;
  Object? _errore;
  bool _cambiato = false;

  @override
  void initState() {
    super.initState();
    _aggiorna(() => widget.api.get(_percorso), scrive: false);
  }

  Future<void> _aggiorna(Future<dynamic> Function() cosa, {bool scrive = true}) async {
    try {
      final d = await cosa() as Map<String, dynamic>;
      if (mounted) {
        setState(() {
          _d = d;
          _errore = null;
          _cambiato = _cambiato || scrive;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _scrivi([Map<String, dynamic>? a]) async {
    final corpo = await showDialog<Map<String, Object?>>(context: context, builder: (_) => _ModuloAtteso(d: _d!, a: a));
    if (corpo == null) return;
    await _aggiorna(() => a == null ? widget.api.post(_percorso, corpo) : widget.api.put('$_percorso/${a['codice']}', corpo));
  }

  Future<void> _ripristina(Map<String, dynamic> a) async {
    final mio = a['origine'] == 'ente';
    if (!await conferma(context, mio ? 'Togli il documento' : 'Torna alla riga di AURA',
        mio ? '«${a['nome']}» non si chiede più, in nessun contratto. Si può riattivare.' : 'Si perdono le modifiche dell\'ente a «${a['nome']}».')) {
      return;
    }
    await _aggiorna(() async {
      await widget.api.delete('$_percorso/${a['codice']}');
      return widget.api.get(_percorso);
    });
  }

  @override
  Widget build(BuildContext context) {
    final d = _d;
    final elenco = (d?['attesi'] as List?)?.cast<Map<String, dynamic>>() ?? const <Map<String, dynamic>>[];
    final fasi = {for (final f in (d?['fasi'] as List? ?? const []).cast<Map>()) f['codice']: '${f['nome']}'};
    final modificabile = d?['modificabile'] == true;
    return AlertDialog(
      title: const Text('Documenti attesi'),
      insetPadding: const EdgeInsets.all(16),
      content: SizedBox(
        width: 720,
        height: 520,
        child: d == null
            ? Center(child: _errore == null ? const CircularProgressIndicator(semanticsLabel: 'Caricamento in corso') : Text('$_errore'))
            : ListView(children: [
                Text('Valgono per tutti i contratti dell\'ente.${modificabile ? '' : ' Li cambia solo l\'amministratore.'}'),
                if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
                Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  if (modificabile) FilledButton.icon(onPressed: _scrivi, icon: const Icon(Icons.add), label: const Text('Aggiungi')),
                  ScaricaTabella.mappe(titolo: 'Documenti attesi', voce: 'procedimento.fascicolo', elenco: elenco, colonne: {
                    'Fase': (Map r) => fasi[r['fase']] ?? r['fase'], 'Documento': 'nome', 'Quando serve': 'obbligo_nome', 'Contratti': 'natura_nome', 'Parole nel nome del file': 'parole',
                    'Attivo': (Map r) => r['attivo'] == true ? 'Sì' : 'No',
                  }),
                ]),
                for (final a in elenco)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    enabled: a['attivo'] == true,
                    title: Text('${a['nome']}${a['attivo'] == true ? '' : ' (spento)'}'),
                    subtitle: Text('${fasi[a['fase']] ?? a['fase']} · ${a['obbligo_nome']} · ${a['natura_nome']}${a['origine'] == 'aura' ? '' : a['origine'] == 'ente' ? ' · aggiunto dall\'ente' : ' · cambiato dall\'ente'}'),
                    trailing: !modificabile
                        ? null
                        : PopupMenuButton<String>(
                            tooltip: 'Che cosa fare',
                            onSelected: (v) => v == 'cambia' ? _scrivi(a) : _ripristina(a),
                            itemBuilder: (_) => [
                              const PopupMenuItem(value: 'cambia', child: Text('Cambia')),
                              if (a['origine'] == 'modificato') const PopupMenuItem(value: 'ripristina', child: Text('Torna alla riga di AURA')),
                              if (a['origine'] == 'ente' && a['attivo'] == true) const PopupMenuItem(value: 'togli', child: Text('Togli')),
                            ],
                          ),
                  ),
              ]),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context, _cambiato), child: const Text('Chiudi'))],
    );
  }
}

class _ModuloAtteso extends StatefulWidget {
  const _ModuloAtteso({required this.d, this.a});

  final Map<String, dynamic> d;
  final Map<String, dynamic>? a;

  @override
  State<_ModuloAtteso> createState() => _ModuloAttesoState();
}

class _ModuloAttesoState extends State<_ModuloAtteso> {
  late final _nome = TextEditingController(text: '${widget.a?['nome'] ?? ''}');
  late final _parole = TextEditingController(text: '${widget.a?['parole'] ?? ''}');
  late String? _fase = widget.a?['fase'] as String?;
  late String _natura = '${widget.a?['natura'] ?? 'tutti'}', _obbligo = '${widget.a?['obbligo'] ?? 'regola'}';
  late bool _attivo = widget.a?['attivo'] != false;

  @override
  void dispose() {
    _nome.dispose();
    _parole.dispose();
    super.dispose();
  }

  Widget _tendina(String nome, String? valore, Map<String, String> voci, ValueChanged<String?> cambia) => Padding(
        padding: const EdgeInsets.only(top: 12),
        child: DropdownButtonFormField<String>(
          initialValue: valore,
          isExpanded: true,
          decoration: InputDecoration(labelText: nome),
          items: [for (final MapEntry(key: k, value: v) in voci.entries) DropdownMenuItem(value: k, child: Text(v, overflow: TextOverflow.ellipsis))],
          onChanged: cambia,
        ),
      );

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(widget.a == null ? 'Nuovo documento atteso' : 'Documento atteso'),
        content: SizedBox(
          width: 520,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              TextField(controller: _nome, maxLength: 200, decoration: const InputDecoration(labelText: 'Nome del documento'), onChanged: (_) => setState(() {})),
              _tendina('Fase', _fase, {for (final f in (widget.d['fasi'] as List).cast<Map>()) '${f['codice']}': '${f['nome']}'}, (v) => setState(() => _fase = v)),
              _tendina('Quando serve', _obbligo, (widget.d['obblighi'] as Map).cast<String, String>(), (v) => setState(() => _obbligo = v ?? _obbligo)),
              _tendina('Per quali contratti', _natura, (widget.d['nature'] as Map).cast<String, String>(), (v) => setState(() => _natura = v ?? _natura)),
              const SizedBox(height: 12),
              TextField(
                controller: _parole,
                maxLength: 500,
                decoration: const InputDecoration(
                    labelText: 'Parole nel nome del file', helperText: 'Separa le alternative con «;». Per esempio: verbale consegna; avvio lavori', helperMaxLines: 3),
              ),
              CheckboxListTile(
                  contentPadding: EdgeInsets.zero, value: _attivo, title: const Text('Attivo'), subtitle: const Text('Spento, non si chiede più'), onChanged: (v) => setState(() => _attivo = v == true)),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(
            onPressed: _fase == null || _nome.text.trim().length < 2
                ? null
                : () => Navigator.pop(context, <String, Object?>{'fase': _fase, 'nome': _nome.text.trim(), 'parole': _parole.text.trim(), 'natura': _natura, 'obbligo': _obbligo, 'attivo': _attivo}),
            child: const Text('Salva'),
          ),
        ],
      );
}
