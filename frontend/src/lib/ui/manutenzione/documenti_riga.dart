import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comune_manutenzione.dart';

/// Documenti allegati a una riga di un registro della manutenzione (23/12/2026): elenco, caricamento, collegamento di un
/// file già presente nella cartella dell'ambito, correzione di tipo e date, «togli» (il file resta nella cartella).
/// Si aggancia da sé alla scheda singola di tutte le tabelle `mt_` (scheda_singola.dart): le pagine non devono fare nulla.
class DocumentiRiga extends StatefulWidget {
  const DocumentiRiga({super.key, required this.tabella, required this.rigaId});

  final String tabella;
  final int rigaId;

  @override
  State<DocumentiRiga> createState() => _DocumentiRigaState();
}

class _DocumentiRigaState extends State<DocumentiRiga> {
  Map<String, dynamic>? _dati;
  String? _errore;
  bool _lavoro = false;

  List<Map<String, dynamic>> get _documenti => ((_dati?['documenti'] as List?) ?? const []).cast<Map<String, dynamic>>();
  List<String> get _tipi => ((_dati?['tipi'] as List?) ?? const []).cast<String>();
  List<String> get _sottocartelle => ((_dati?['sottocartelle'] as List?) ?? const []).cast<String>();
  bool get _esiste => _dati?['esiste'] == true;
  Map<String, String> get _riga => {'tabella': widget.tabella, 'riga_id': '${widget.rigaId}'};

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void didUpdateWidget(DocumentiRiga vecchio) {
    super.didUpdateWidget(vecchio);
    if (vecchio.tabella != widget.tabella || vecchio.rigaId != widget.rigaId) {
      _dati = null;
      _carica();
    }
  }

  Future<void> _carica() async {
    final riga = widget.rigaId;
    try {
      final r = await apiDi(context).get('$percorsoManutenzione/documenti', query: _riga) as Map<String, dynamic>;
      if (mounted && riga == widget.rigaId) {
        setState(() {
          _dati = r;
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted && riga == widget.rigaId) setState(() => _errore = '$e');
    }
  }

  /// Esegue [azione], che restituisce la risposta con l'elenco aggiornato (o niente: si rilegge).
  Future<void> _fai(Future<Object?> Function() azione) async {
    setState(() => _lavoro = true);
    try {
      final r = await azione();
      if (!mounted) return;
      if (r is Map<String, dynamic> && r['documenti'] is List) {
        setState(() => _dati = {...?_dati, 'documenti': r['documenti']});
      } else {
        await _carica();
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _aggiungi() async {
    final estensioni = ((_dati?['estensioni'] as List?) ?? const []).cast<String>();
    final file = await scegliFiles(estensioni);
    if (file.isEmpty || !mounted) return;
    final d = await _finestraDati('Carica ${file.length == 1 ? '«${file.first.name}»' : '${file.length} file'}', 'Carica', cartelle: _sottocartelle);
    if (d == null || !mounted) return;
    final api = apiDi(context);
    await _fai(() => api.postMultipartFiles('$percorsoManutenzione/documenti',
        campi: {..._riga, ...d}, campoFile: 'file', files: [for (final f in file) (f.name, f.bytes)]));
  }

  Future<void> _collega() async {
    final percorso = await showDialog<String>(
      context: context,
      builder: (c) => PointerInterceptor(child: _SfogliaArchivio(riga: _riga, inizio: _esiste ? '${_dati?['cartella']}' : '')),
    );
    if (percorso == null || !mounted) return;
    final d = await _finestraDati('Collega «${percorso.split('/').last}»', 'Collega');
    if (d == null || !mounted) return;
    final api = apiDi(context);
    await _fai(() => api.post('$percorsoManutenzione/documenti/collega', {..._riga, ...d, 'percorso': percorso}));
  }

  Future<void> _correggi(Map<String, dynamic> doc) async {
    final d = await _finestraDati('${doc['nome']}', 'Salva', doc: doc);
    if (d == null || !mounted) return;
    final api = apiDi(context);
    await _fai(() => api.put('$percorsoManutenzione/documenti/${doc['id']}', d));
  }

  Future<void> _togli(Map<String, dynamic> doc) async {
    final file = await showDialog<bool>(
      context: context,
      builder: (c) => PointerInterceptor(child: _TogliDocumento(nome: '${doc['nome']}', percorso: '${doc['percorso']}', presente: doc['presente'] == true)),
    );
    if (file == null) return;
    if (!mounted) return;
    final api = apiDi(context);
    await _fai(() async {
      await api.delete('$percorsoManutenzione/documenti/${doc['id']}${file ? '?file=1' : ''}');
      return null;
    });
  }

  Future<Map<String, String>?> _finestraDati(String titolo, String pulsante,
          {Map<String, dynamic>? doc, List<String> cartelle = const []}) => showDialog<Map<String, String>>(
        context: context,
        builder: (c) => PointerInterceptor(child: _DatiDocumento(titolo: titolo, pulsante: pulsante, tipi: _tipi, doc: doc, cartelle: cartelle,
            predefinita: '${'${_dati?['cartella'] ?? 'Cartella della sede'}'.replaceAll('/', ' › ')}${_esiste ? '' : ' (nuova)'}')),
      );

  Widget _voce(Map<String, dynamic> d) {
    final tema = Theme.of(context);
    final presente = d['presente'] == true;
    final dettagli = [
      '${d['tipo']}',
      if (d['data'] != null) 'del ${formatData(d['data'])}',
      if (d['scadenza'] != null) '${d['scaduto'] == true ? 'SCADUTO il' : 'scade il'} ${formatData(d['scadenza'])}',
      dimensione(d['byte']),
      if (d['collegato'] == true) 'file già in archivio',
    ].join(' · ');
    return ListTile(
      key: ValueKey('documento-${d['id']}'),
      dense: true,
      contentPadding: EdgeInsets.zero,
      leading: Icon(presente ? Icons.description_outlined : Icons.report_problem_outlined, color: presente ? null : tema.colorScheme.error),
      title: Text('${d['nome']}'),
      subtitle: Text.rich(TextSpan(children: [
        TextSpan(text: dettagli, style: d['scaduto'] == true ? TextStyle(color: tema.colorScheme.error) : null),
        if (!presente) TextSpan(text: '\n${d['motivo']}', style: TextStyle(color: tema.colorScheme.error)),
      ])),
      trailing: Wrap(children: [
        AzioneModifica(
          child: IconButton(
            tooltip: 'Apri o scarica: ${d['percorso']}',
            icon: const Icon(Icons.download_outlined),
            onPressed: !presente || _lavoro
                ? null
                : () => salvaFile(apiDi(context), '$percorsoManutenzione/documenti/${d['id']}/file', '${d['nome']}', query: const {'in_linea': '1'}),
          ),
        ),
        AzioneModifica(
          child: IconButton(
              tooltip: 'Tipo e date', icon: const Icon(Icons.edit_outlined), onPressed: _lavoro ? null : () => _correggi(d)),
        ),
        AzioneModifica(
          child: IconButton(
              tooltip: 'Togli dalla riga', icon: const Icon(Icons.link_off), onPressed: _lavoro ? null : () => _togli(d)),
        ),
      ]),
    );
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final avviso = _dati?['avviso'] as String?;
    final pronto = _dati != null && avviso == null && !_lavoro;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [
        Expanded(
          child: Semantics(
              header: true,
              child: Text('Documenti${_dati == null ? '' : ' (${_documenti.length})'}', style: tema.textTheme.titleSmall)),
        ),
        if (_documenti.isNotEmpty)
          ScaricaTabella.mappe(titolo: 'Documenti della riga', compatto: true, elenco: _documenti, colonne: const {
            'Documento': 'nome', 'Tipo': 'tipo', 'Data': 'data', 'Scadenza': 'scadenza', 'Byte': 'byte', 'Percorso': 'percorso', 'Presente': 'presente',
          }),
      ]),
      const SizedBox(height: 6),
      if (_errore != null)
        Row(children: [
          Expanded(child: Text(_errore!, style: TextStyle(color: tema.colorScheme.error))),
          TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
        ])
      else if (_dati == null)
        const LinearProgressIndicator(semanticsLabel: 'Caricamento dei documenti')
      else ...[
        if (_lavoro) const LinearProgressIndicator(semanticsLabel: 'Operazione in corso'),
        if (_documenti.isEmpty) const Text('Nessun documento allegato.'),
        for (final d in _documenti) _voce(d),
        if (avviso != null)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 6),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Icon(Icons.folder_off_outlined, size: 20, color: tema.colorScheme.error),
              const SizedBox(width: 8),
              Expanded(child: Text(avviso, key: const ValueKey('documenti-avviso'))),
            ]),
          ),
        const SizedBox(height: 8),
        Wrap(spacing: 8, runSpacing: 8, children: [
          AzioneModifica(
            child: OutlinedButton.icon(
                onPressed: pronto ? _aggiungi : null, icon: const Icon(Icons.upload_file), label: const Text('Carica documenti…')),
          ),
          AzioneModifica(
            child: OutlinedButton.icon(
                onPressed: pronto ? _collega : null, icon: const Icon(Icons.link), label: const Text('Collega un file già in archivio…')),
          ),
        ]),
      ],
    ]);
  }
}

/// Tipo, data e scadenza (facoltativa) del documento.
class _DatiDocumento extends StatefulWidget {
  const _DatiDocumento({required this.titolo, required this.pulsante, required this.tipi, this.doc, this.cartelle = const [], this.predefinita = 'Cartella della sede'});

  final String titolo;
  final String pulsante;
  final List<String> tipi;
  final Map<String, dynamic>? doc;

  /// Sottocartelle della cartella della sede fra cui scegliere (solo per caricare).
  final List<String> cartelle;
  final String predefinita;

  @override
  State<_DatiDocumento> createState() => _DatiDocumentoState();
}

class _DatiDocumentoState extends State<_DatiDocumento> {
  late String? _tipo = widget.doc?['tipo'] as String?;
  String _sotto = '';
  late final _data = TextEditingController(text: _testo('data'));
  late final _scadenza = TextEditingController(text: _testo('scadenza'));

  String _testo(String campo) => widget.doc?[campo] == null ? '' : formatData(widget.doc![campo]);

  @override
  void dispose() {
    _data.dispose();
    _scadenza.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(widget.titolo),
        content: SizedBox(
          width: 460,
          child: SingleChildScrollView(
            child: Wrap(spacing: 12, runSpacing: 12, children: [
              const SizedBox(width: double.infinity, height: 4),
              DropdownButtonFormField<String>(
                key: const ValueKey('documento-tipo'),
                initialValue: _tipo,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Tipo di documento', border: OutlineInputBorder(), isDense: true),
                items: [for (final t in widget.tipi) DropdownMenuItem(value: t, child: Text(t))],
                onChanged: (v) => setState(() => _tipo = v),
              ),
              if (widget.cartelle.isNotEmpty)
                DropdownButtonFormField<String>(
                  key: const ValueKey('documento-sottocartella'),
                  initialValue: _sotto,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Dove', border: OutlineInputBorder(), isDense: true),
                  items: [
                    DropdownMenuItem(value: '', child: Text(widget.predefinita, overflow: TextOverflow.ellipsis)),
                    for (final c in widget.cartelle) DropdownMenuItem(value: c, child: Text(c.replaceAll('/', ' › '), overflow: TextOverflow.ellipsis)),
                  ],
                  onChanged: (v) => _sotto = v ?? '',
                ),
              CampoData(etichetta: 'Data del documento', controllo: _data, aiuto: 'Va anche nel nome del file', larghezza: 218),
              CampoData(etichetta: 'Scadenza', controllo: _scadenza, aiuto: 'Facoltativa: solo se il documento scade', larghezza: 218),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(
            onPressed: _tipo == null
                ? null
                : () => Navigator.pop(context, {'tipo': _tipo!, 'data': _data.text.trim(), 'scadenza': _scadenza.text.trim(), if (_sotto.isNotEmpty) 'sottocartella': _sotto}),
            child: Text(widget.pulsante),
          ),
        ],
      );
}

/// Cartelle e file della cartella dell'ambito: si sceglie un file da collegare. Restituisce il percorso relativo.
class _SfogliaArchivio extends StatefulWidget {
  const _SfogliaArchivio({required this.riga, this.inizio = ''});

  final Map<String, String> riga;
  final String inizio; // cartella della sede, se c'è già

  @override
  State<_SfogliaArchivio> createState() => _SfogliaArchivioState();
}

class _SfogliaArchivioState extends State<_SfogliaArchivio> {
  late String _cartella = widget.inizio;
  String _filtro = '';
  late Future<Map<String, dynamic>> _voci = _leggi();

  Future<Map<String, dynamic>> _leggi() async => await apiDi(context)
      .get('$percorsoManutenzione/documenti/sfoglia', query: {...widget.riga, 'cartella': _cartella}) as Map<String, dynamic>;

  void _vai(String cartella) => setState(() {
        _cartella = cartella;
        _filtro = '';
        _voci = _leggi();
      });

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('File già in archivio'),
        content: SizedBox(
          width: 640,
          height: 460,
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Row(children: [
              IconButton(
                tooltip: 'Cartella superiore',
                onPressed: _cartella.isEmpty ? null : () => _vai(_cartella.contains('/') ? _cartella.substring(0, _cartella.lastIndexOf('/')) : ''),
                icon: const Icon(Icons.arrow_upward),
              ),
              Expanded(child: Text(_cartella.isEmpty ? 'Cartella dell\'ambito' : _cartella)),
            ]),
            TextField(
              key: ValueKey('filtro-$_cartella'),
              decoration: const InputDecoration(prefixIcon: Icon(Icons.search), hintText: 'Filtra i nomi', isDense: true),
              onChanged: (v) => setState(() => _filtro = v.trim().toLowerCase()),
            ),
            const SizedBox(height: 4),
            Expanded(
              child: Caricamento<Map<String, dynamic>>(
                future: _voci,
                riprova: () => _vai(_cartella),
                builder: (context, r) {
                  List<Map<String, dynamic>> elenco(String k) => [
                        for (final v in (r[k] as List).cast<Map<String, dynamic>>())
                          if (_filtro.isEmpty || '${v['nome']}'.toLowerCase().contains(_filtro)) v,
                      ];
                  final cartelle = elenco('cartelle');
                  final file = elenco('file');
                  final altri = (r['altri'] as num?)?.toInt() ?? 0;
                  if (cartelle.isEmpty && file.isEmpty) return const Center(child: Text('Nessun file qui'));
                  return ListView.builder(
                    itemCount: cartelle.length + file.length + (altri > 0 ? 1 : 0),
                    itemBuilder: (context, i) {
                      if (i < cartelle.length) {
                        return ListTile(
                          dense: true,
                          leading: const Icon(Icons.folder_outlined),
                          title: Text('${cartelle[i]['nome']}'),
                          onTap: () => _vai('${cartelle[i]['percorso']}'),
                        );
                      }
                      i -= cartelle.length;
                      if (i == file.length) return ListTile(dense: true, title: Text('Altre $altri voci non mostrate: entra in una sottocartella'));
                      return ListTile(
                        dense: true,
                        leading: const Icon(Icons.description_outlined),
                        title: Text('${file[i]['nome']}'),
                        subtitle: Text('${formatData(file[i]['data'])} · ${dimensione(file[i]['byte'])}'),
                        onTap: () => Navigator.pop(context, '${file[i]['percorso']}'),
                      );
                    },
                  );
                },
              ),
            ),
          ]),
        ),
        actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla'))],
      );
}

/// Conferma per togliere un documento dalla riga: chiede anche del file, che di solito resta (utente, 23/12/2026).
/// Restituisce true se va cancellato anche il file, null se si annulla.
class _TogliDocumento extends StatefulWidget {
  const _TogliDocumento({required this.nome, required this.percorso, required this.presente});

  final String nome, percorso;
  final bool presente;

  @override
  State<_TogliDocumento> createState() => _TogliDocumentoState();
}

class _TogliDocumentoState extends State<_TogliDocumento> {
  bool _file = false;

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Togliere il documento?'),
        content: SizedBox(
          width: 460,
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('«${widget.nome}» non sarà più collegato a questa riga.'),
            if (widget.presente)
              CheckboxListTile(
                key: const ValueKey('cancella-file'),
                contentPadding: EdgeInsets.zero,
                controlAffinity: ListTileControlAffinity.leading,
                value: _file,
                title: const Text('Cancella anche il file dalla cartella'),
                subtitle: Text(_file ? 'Il file si cancella per sempre: ${widget.percorso}' : 'Il file resta: ${widget.percorso}'),
                onChanged: (v) => setState(() => _file = v ?? false),
              ),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: () => Navigator.pop(context, _file), child: Text(_file ? 'Togli e cancella il file' : 'Togli')),
        ],
      );
}
