import 'package:flutter/material.dart';

import '../../../util/scelta_file.dart';
import '../../comuni.dart';
import '../../manutenzione/comune_manutenzione.dart' show CampoData;
import 'verbali.dart';

const estensioniVerbale = ['pdf', 'p7m', 'docx', 'odt', 'jpg', 'jpeg', 'png'];

/// Un verbale nuovo o una bozza da modificare ([verbale]). [compila]: si scrive il testo in AURA; altrimenti bastano i dati e il file firmato.
/// Alla fine restituisce la pagina aggiornata, o null.
class FinestraVerbale extends StatefulWidget {
  const FinestraVerbale({super.key, required this.api, required this.pagina, required this.compila, this.verbale, this.scegli});

  final VerbaliApi api;
  final Map<String, dynamic> pagina;
  final bool compila;
  final Map<String, dynamic>? verbale;

  /// Nei test, al posto della finestra del sistema.
  final Future<FileScelto?> Function()? scegli;

  @override
  State<FinestraVerbale> createState() => _FinestraVerbaleState();
}

class _Firma {
  _Firma(String ruolo, String nome) : ruolo = TextEditingController(text: ruolo), nome = TextEditingController(text: nome);

  final TextEditingController ruolo, nome;

  void libera() {
    ruolo.dispose();
    nome.dispose();
  }
}

class _FinestraVerbaleState extends State<FinestraVerbale> {
  late String _tipo;
  String? _modalita, _ordine, _sospensione, _giornale;
  int? _numeroGiornale;
  bool _collegaGiornale = true;
  late final Map<String, TextEditingController> _c;
  final List<_Firma> _firme = [];
  FileScelto? _file;
  String? _errore, _partenza, _chiaveTesto, _testoProposto;
  bool _occupato = false, _testoEnte = false;
  List<String> _mancanti = const [];

  List<Map<String, dynamic>> get _tipi => (widget.pagina['tipi'] as List).cast<Map<String, dynamic>>();
  Map<String, dynamic> get _t => _tipi.firstWhere((t) => t['codice'] == _tipo);
  List<Map<String, dynamic>> get _generi => (_t['modalita'] as List).cast<Map<String, dynamic>>();
  List<Map<String, dynamic>> get _ordini => (widget.pagina['ordini'] as List).cast<Map<String, dynamic>>();

  /// Le sospensioni che una ripresa può chiudere.
  List<Map<String, dynamic>> get _aperte {
    final verbali = (widget.pagina['verbali'] as List).cast<Map<String, dynamic>>();
    final chiuse = {for (final v in verbali) if (v['tipo'] == 'ripresa' && v['stato'] != 'annullato' && v['id'] != widget.verbale?['id']) v['sospensione_id']};
    return [
      for (final v in verbali)
        if (v['tipo'] == 'sospensione' && v['stato'] != 'annullato' && v['ordine_id'] == _ordine && !chiuse.contains(v['id'])) v,
    ];
  }

  bool get _chiudeParziale => _tipo == 'ripresa' && _aperte.any((s) => s['modalita'] == 'parziale' && (_sospensione == null || s['id'] == _sospensione));

  /// L'etichetta dei giorni per il tipo scelto; null: non servono.
  String? get _nomeGiorni => switch (_tipo) {
        'proroga' => 'Giorni concessi',
        'consegna' when _ordine != null => 'Durata dell\'ordine di lavoro, in giorni',
        'ripresa' when _chiudeParziale => 'Giorni che spostano il termine',
        _ => null,
      };

  @override
  void initState() {
    super.initState();
    final v = widget.verbale;
    _tipo = v?['tipo'] as String? ?? _proposto();
    _modalita = v?['modalita'] as String?;
    if (v == null && _generi.isNotEmpty) _modalita = '${_generi.first['codice']}';
    _ordine = v?['ordine_id'] as String?;
    _sospensione = v?['sospensione_id'] as String?;
    String t(String k) => '${v?[k] ?? ''}';
    _c = {
      'numero': TextEditingController(text: t('numero')),
      'data': TextEditingController(text: v == null ? formatData(isoData(DateTime.now())) : formatData(v['data'])),
      'oggetto': TextEditingController(text: t('oggetto')),
      'motivo': TextEditingController(text: t('motivo')),
      'riferimento': TextEditingController(text: t('riferimento')),
      'giorni': TextEditingController(text: t('giorni')),
      'nuovo_termine': TextEditingController(text: v?['nuovo_termine'] == null ? '' : formatData(v!['nuovo_termine'])),
      'testo': TextEditingController(text: t('testo')),
    };
    for (final f in (v?['firmatari'] as List? ?? const []).cast<Map<String, dynamic>>()) {
      _firme.add(_Firma('${f['ruolo'] ?? ''}', '${f['nome'] ?? ''}'));
    }
    _collegaGiornale = v == null || v['giornale_id'] != null;
    _cercaGiornale();
  }

  /// Il verbale che di solito viene adesso: la consegna, poi la ripresa se i lavori sono sospesi.
  String _proposto() {
    final t = widget.pagina['termini'] as Map<String, dynamic>;
    if ((t['fonti'] as Map)['consegna'] != 'verbale') return 'consegna';
    return t['sospeso_dal'] != null || t['parziale_dal'] != null ? 'ripresa' : 'ordine_servizio';
  }

  @override
  void dispose() {
    for (final c in _c.values) {
      c.dispose();
    }
    for (final f in _firme) {
      f.libera();
    }
    super.dispose();
  }

  String? _iso(String k) => CampoData.iso(_c[k]!.text);
  String? _scritto(String k) => _c[k]!.text.trim().isEmpty ? null : _c[k]!.text.trim();

  Future<void> _cercaGiornale() async {
    final giorno = _iso('data');
    if (giorno == null) return;
    try {
      final p = (await widget.api.api.get('${widget.api.base}/giornale', query: {'data': giorno}) as Map)['pagina'] as Map?;
      if (mounted && giorno == _iso('data')) {
        setState(() {
          _giornale = p?['id'] as String?;
          _numeroGiornale = p?['numero'] as int?;
        });
      }
    } catch (_) {
      // il collegamento al giornale è facoltativo: senza risposta non si propone
    }
  }

  /// I dati da mandare, o null con l'errore scritto nella finestra.
  Map<String, dynamic>? _corpo() {
    String? errore;
    int? intero(String k, String nome, {int minimo = 0}) {
      if (_scritto(k) == null) return null;
      final n = int.tryParse(_scritto(k)!);
      if (n == null || n < minimo) errore = '$nome: scrivi un numero intero';
      return n;
    }

    final data = _iso('data');
    if (data == null) errore = 'Scrivi la data del verbale: gg/mm/aaaa';
    final conTermine = _tipo == 'ripresa' || _tipo == 'proroga';
    if (conTermine && _scritto('nuovo_termine') != null && _iso('nuovo_termine') == null) errore = 'Nuovo termine: scrivi gg/mm/aaaa';
    final numero = intero('numero', 'Numero', minimo: 1);
    final giorni = _nomeGiorni == null ? null : intero('giorni', _nomeGiorni!);
    final firmatari = [
      for (final f in _firme)
        if (f.nome.text.trim().isNotEmpty) {'ruolo': f.ruolo.text.trim().isEmpty ? null : f.ruolo.text.trim(), 'nome': f.nome.text.trim()},
    ];
    setState(() => _errore = errore);
    if (errore != null) return null;
    return {
      'tipo': _tipo,
      'modalita': _generi.isEmpty ? null : _modalita,
      'ordine_id': _ordine,
      'numero': numero,
      'data': data,
      'oggetto': _scritto('oggetto'),
      'testo': _scritto('testo'),
      'motivo': _scritto('motivo'),
      'riferimento': _scritto('riferimento'),
      'giorni': giorni,
      'nuovo_termine': conTermine ? _iso('nuovo_termine') : null,
      'sospensione_id': _tipo == 'ripresa' && _aperte.any((s) => s['id'] == _sospensione) ? _sospensione : null,
      'firmatari': firmatari,
      'giornale_id': _collegaGiornale ? _giornale : null,
      if (widget.verbale != null) 'versione': widget.verbale!['versione'],
    };
  }

  Future<void> _scriviTesto() async {
    final corpo = _corpo();
    if (corpo == null) return;
    final attuale = _c['testo']!.text;
    if (attuale.trim().isNotEmpty && attuale != _testoProposto) {
      if (!await conferma(context, 'Riscrivere il testo?', 'Il testo che c\'è adesso, con le tue modifiche, si perde.') || !mounted) return;
    }
    setState(() => _occupato = true);
    try {
      final r = await widget.api.api.post('${widget.api.base}/componi', {...corpo, 'testo': null}) as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _c['testo']!.text = _testoProposto = '${r['testo']}';
        _mancanti = (r['mancanti'] as List).cast<String>();
        _partenza = '${r['partenza']}';
        _chiaveTesto = '${r['chiave']}';
        _testoEnte = r['testo_ente'] == true;
      });
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _testoDiPartenza() async {
    final r = await showDialog<bool>(
        context: context, builder: (_) => _TestoPartenza(api: widget.api, chiave: _chiaveTesto!, testo: _partenza!, dellEnte: _testoEnte));
    if (r == true && mounted) await _scriviTesto();
  }

  Future<void> _salva({required bool registra}) async {
    final corpo = _corpo();
    if (corpo == null) return;
    setState(() => _occupato = true);
    final api = widget.api.api, base = '${widget.api.base}/verbali';
    Map<String, dynamic>? pagina;
    try {
      pagina = (widget.verbale == null ? await api.post(base, corpo) : await api.put('$base/${widget.verbale!['id']}', corpo)) as Map<String, dynamic>;
      var v = pagina['verbale'] as Map<String, dynamic>;
      if (_file case final f?) {
        pagina = await api.postMultipart('$base/${v['id']}/file', campi: const {}, campoFile: 'file', bytes: f.bytes, nomeFile: f.name) as Map<String, dynamic>;
        v = pagina['verbale'] as Map<String, dynamic>;
      }
      if (registra) pagina = await api.post('$base/${v['id']}/registra', {'versione': v['versione']}) as Map<String, dynamic>;
      if (!mounted) return;
      mostraMessaggio(context, registra ? 'Verbale registrato: ${v['tipo_nome']} n. ${v['numero']}' : 'Bozza salvata');
      Navigator.pop(context, pagina);
    } catch (e) {
      if (!mounted) return;
      if (pagina != null) {
        // la bozza c'è: si chiude e si dice che cosa manca, per non crearne un'altra riprovando
        mostraErrore(context, 'Salvato come bozza, ma non finito: $e');
        Navigator.pop(context, pagina);
        return;
      }
      setState(() {
        _errore = '$e';
        _occupato = false;
      });
    }
  }

  Widget _testo(String k, String etichetta, {double larghezza = 640, int righe = 1, String? aiuto, bool numero = false}) => SizedBox(
        width: larghezza,
        child: TextField(
          key: Key('campo-$k'),
          controller: _c[k],
          minLines: righe,
          maxLines: righe == 1 ? 1 : righe + 6,
          keyboardType: numero ? TextInputType.number : null,
          decoration: InputDecoration(labelText: etichetta, helperText: aiuto, helperMaxLines: 3, isDense: true, border: const OutlineInputBorder()),
        ),
      );

  Widget _scelta(String chiave, String etichetta, String? valore, List<(String?, String)> voci, ValueChanged<String?> cambia, {double larghezza = 312}) => SizedBox(
        width: larghezza,
        child: DropdownButtonFormField<String?>(
          key: ValueKey('$chiave-$_tipo-$_ordine'),
          initialValue: valore,
          isExpanded: true,
          decoration: InputDecoration(labelText: etichetta, isDense: true, border: const OutlineInputBorder()),
          items: [for (final (v, n) in voci) DropdownMenuItem(value: v, child: Text(n, overflow: TextOverflow.ellipsis))],
          onChanged: _occupato ? null : (v) => setState(() => cambia(v)),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context), norma = _t['norma'] as String?;
    return AlertDialog(
      insetPadding: const EdgeInsets.all(12),
      title: Text(widget.verbale != null ? 'Modifica la bozza' : widget.compila ? 'Compila un verbale' : 'Registra un verbale'),
      content: SizedBox(
        width: 660,
        child: SingleChildScrollView(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
            Text(widget.compila
                ? 'Scrivi i dati, poi «Scrivi il testo»: AURA lo prepara con i dati del contratto. Il documento si firma fuori da AURA e si ricarica qui.'
                : 'Riporta i dati del verbale fatto dal direttore dei lavori e carica il file firmato.'),
            const SizedBox(height: 12),
            Wrap(spacing: 12, runSpacing: 12, children: [
              _scelta('tipo', 'Tipo', _tipo, [for (final t in _tipi) ('${t['codice']}', '${t['nome']}')], (v) {
                _tipo = v!;
                _modalita = _generi.isEmpty ? null : '${_generi.first['codice']}';
              }),
              if (_generi.isNotEmpty)
                _scelta('modalita', 'Genere', _modalita, [for (final m in _generi) ('${m['codice']}', '${m['nome']}')], (v) => _modalita = v),
              CampoData(etichetta: 'Data', controllo: _c['data']!, onCambia: _cercaGiornale, larghezza: 200),
              _testo('numero', 'Numero', larghezza: 100, numero: true, aiuto: 'Vuoto: il primo libero'),
              if (_ordini.isNotEmpty)
                _scelta('ordine', 'Riguarda', _ordine, [(null, 'Tutto il contratto'), for (final o in _ordini) ('${o['id']}', '${o['nome']}')], (v) => _ordine = v),
              if (_tipo == 'ripresa')
                _scelta(
                    'sospensione',
                    'Sospensione che finisce',
                    _aperte.any((s) => s['id'] == _sospensione) ? _sospensione : null,
                    [
                      (null, _aperte.isEmpty ? 'Nessuna sospensione aperta' : 'L\'ultima aperta'),
                      for (final s in _aperte) ('${s['id']}', 'n. ${s['numero']} del ${formatData(s['data'])}'),
                    ],
                    (v) => _sospensione = v),
              if (_nomeGiorni case final nome?) _testo('giorni', nome, larghezza: 260, numero: true),
              if (_tipo == 'ripresa' || _tipo == 'proroga')
                CampoData(etichetta: 'Nuovo termine scritto nel verbale', controllo: _c['nuovo_termine']!, aiuto: 'Facoltativo: AURA lo confronta con il suo conto', larghezza: 312),
              _testo('oggetto', 'Oggetto', aiuto: 'Vuoto: il nome del verbale'),
              if (_tipo != 'ultimazione' && _tipo != 'ripresa' && _tipo != 'constatazione' && _tipo != 'altro' && !(_tipo == 'consegna' && _modalita == 'totale'))
                _testo('motivo', 'Motivo', righe: 2),
              _testo('riferimento', 'Atto, lettera o norma di riferimento', aiuto: norma == null ? null : 'Per questo verbale: $norma'),
            ]),
            const SizedBox(height: 12),
            Text('Chi firma', style: tema.textTheme.titleSmall),
            for (final (i, f) in _firme.indexed)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  SizedBox(width: 200, child: TextField(controller: f.ruolo, decoration: const InputDecoration(labelText: 'Ruolo', isDense: true, border: OutlineInputBorder()))),
                  SizedBox(
                      width: 240,
                      child: TextField(key: Key('firma-$i'), controller: f.nome, decoration: const InputDecoration(labelText: 'Nome', isDense: true, border: OutlineInputBorder()))),
                  IconButton(
                      tooltip: 'Togli',
                      onPressed: () => setState(() => _firme.removeAt(i).libera()),
                      icon: const Icon(Icons.close)),
                ]),
              ),
            Wrap(spacing: 8, children: [
              for (final ruolo in const ['Direttore dei lavori', 'Impresa', 'RUP', 'Altro'])
                TextButton.icon(
                    onPressed: _firme.length >= 12 ? null : () => setState(() => _firme.add(_Firma(ruolo == 'Altro' ? '' : ruolo, ''))),
                    icon: const Icon(Icons.add, size: 18),
                    label: Text(ruolo)),
            ]),
            if (_giornale != null)
              CheckboxListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                controlAffinity: ListTileControlAffinity.leading,
                value: _collegaGiornale,
                title: Text('Collega alla pagina n. $_numeroGiornale del giornale dei lavori, dello stesso giorno'),
                onChanged: (v) => setState(() => _collegaGiornale = v == true),
              ),
            const SizedBox(height: 8),
            if (widget.compila || _c['testo']!.text.isNotEmpty) ...[
              Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                FilledButton.tonalIcon(
                    onPressed: _occupato ? null : _scriviTesto, icon: const Icon(Icons.auto_fix_high_outlined), label: const Text('Scrivi il testo')),
                if (_partenza != null) TextButton(onPressed: _occupato ? null : _testoDiPartenza, child: const Text('Cambia il testo di partenza')),
              ]),
              const SizedBox(height: 8),
              if (_mancanti.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: Text('Da completare, fra doppie parentesi quadre: ${_mancanti.join(', ')}.', style: TextStyle(color: tema.colorScheme.tertiary)),
                ),
              _testo('testo', 'Testo del verbale', righe: 8),
            ],
            if (!widget.compila)
              Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                OutlinedButton.icon(
                  onPressed: _occupato
                      ? null
                      : () async {
                          final f = await (widget.scegli?.call() ?? scegliFile(estensioniVerbale));
                          if (f != null && mounted) setState(() => _file = f);
                        },
                  icon: const Icon(Icons.attach_file),
                  label: Text(_file == null ? 'Scegli il file firmato' : 'Cambia file'),
                ),
                Text(_file?.name ?? (widget.verbale?['firmato'] as String?) ?? 'Si può caricare anche dopo'),
              ]),
            if (_errore != null)
              Padding(
                padding: const EdgeInsets.only(top: 12),
                child: Semantics(liveRegion: true, child: Text(_errore!, style: TextStyle(color: tema.colorScheme.error))),
              ),
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: _occupato ? null : () => Navigator.pop(context), child: const Text('Annulla')),
        OutlinedButton(onPressed: _occupato ? null : () => _salva(registra: false), child: const Text('Salva la bozza')),
        if (!widget.compila) FilledButton(onPressed: _occupato ? null : () => _salva(registra: true), child: const Text('Registra')),
      ],
    );
  }
}

/// Il testo di partenza di un tipo di verbale, con i segnaposto: vale per tutto l'ente.
class _TestoPartenza extends StatefulWidget {
  const _TestoPartenza({required this.api, required this.chiave, required this.testo, required this.dellEnte});

  final VerbaliApi api;
  final String chiave, testo;
  final bool dellEnte;

  @override
  State<_TestoPartenza> createState() => _TestoPartenzaState();
}

class _TestoPartenzaState extends State<_TestoPartenza> {
  late final TextEditingController _testo;
  String? _errore;
  bool _occupato = false;

  @override
  void initState() {
    super.initState();
    _testo = TextEditingController(text: widget.testo);
  }

  @override
  void dispose() {
    _testo.dispose();
    super.dispose();
  }

  Future<void> _fai(Future<void> Function() f) async {
    setState(() => _occupato = true);
    try {
      await f();
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = '$e';
          _occupato = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final percorso = '${VerbaliApi.radice}/testi/${widget.chiave}';
    return AlertDialog(
      insetPadding: const EdgeInsets.all(12),
      title: const Text('Testo di partenza'),
      content: SizedBox(
        width: 660,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('Vale per tutto l\'ente e per i verbali che si compilano da adesso. Fra doppie graffe ci sono i dati che AURA mette da sola: puoi '
                'spostarli o toglierli, non cambiarne il nome.'),
            const SizedBox(height: 12),
            TextField(controller: _testo, minLines: 10, maxLines: 18, decoration: const InputDecoration(border: OutlineInputBorder())),
            if (_errore != null) Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: _occupato ? null : () => Navigator.pop(context), child: const Text('Annulla')),
        if (widget.dellEnte)
          TextButton(onPressed: _occupato ? null : () => _fai(() => widget.api.api.delete(percorso)), child: const Text('Torna al testo di AURA')),
        FilledButton(onPressed: _occupato ? null : () => _fai(() => widget.api.api.put(percorso, {'testo': _testo.text})), child: const Text('Salva per l\'ente')),
      ],
    );
  }
}
