import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'comune.dart';

const _percorso = '$baseContabilita/collegamento';

/// Copia modificabile di un pezzo di JSON.
Map<String, dynamic> _copia(Object? v) => jsonDecode(jsonEncode(v ?? <String, dynamic>{})) as Map<String, dynamic>;

/// Abbinamento fra le funzioni di AURA e le operazioni del web service: AURA propone per somiglianza dei nomi,
/// l'amministratore sceglie, prova e salva. Si esporta e si importa in JSON (senza credenziali).
class MappaturaSezione extends StatefulWidget {
  const MappaturaSezione({super.key, required this.collegamento, required this.modificabile, required this.suCambiato});

  final Map<String, dynamic> collegamento;
  final bool modificabile;
  final ValueChanged<Map<String, dynamic>> suCambiato;

  @override
  State<MappaturaSezione> createState() => _MappaturaSezioneState();
}

class _MappaturaSezioneState extends State<MappaturaSezione> {
  late Map<String, dynamic> _m;
  late Future<List<Map<String, dynamic>>> _operazioni;
  bool _occupato = false;
  bool _daSalvare = false;
  int _giro = 0; // dopo un'importazione i campi di testo si ricreano

  @override
  void initState() {
    super.initState();
    _m = _copia(widget.collegamento['mappatura']);
    _operazioni = _carica();
  }

  Future<List<Map<String, dynamic>>> _carica() async =>
      (((await context.read<ApiClient>().get('$_percorso/operazioni')) as Map)['operazioni'] as List).cast<Map<String, dynamic>>();

  Map<String, dynamic> get _funzioni => _m['funzioni'] as Map<String, dynamic>;
  bool get _modificabile => widget.modificabile && !_occupato;

  void _cambia(VoidCallback f) => setState(() {
        f();
        _daSalvare = true;
      });

  Future<void> _manda(Map<String, dynamic> mappatura, String fatto) async {
    setState(() => _occupato = true);
    try {
      final r = await context.read<ApiClient>().put('$_percorso/mappatura', {'mappatura': mappatura}) as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _m = _copia(r['mappatura']);
        _daSalvare = false;
        _giro++;
      });
      widget.suCambiato(r);
      mostraMessaggio(context, r['avviso'] as String? ?? fatto);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _importa() async {
    final f = await scegliFile(['json']);
    if (f == null || !mounted) return;
    Object? dati;
    try {
      dati = jsonDecode(utf8.decode(f.bytes));
    } on FormatException {
      dati = null;
    }
    if (!mounted) return;
    if (dati is! Map<String, dynamic>) {
      mostraErrore(context, '${f.name} non è una mappatura in JSON');
      return;
    }
    if (_funzioni.isNotEmpty && !await conferma(context, 'Sostituire l\'abbinamento attuale?', 'Quello importato prende il posto di tutto ciò che c\'è.')) return;
    await _manda(dati, 'Abbinamento importato: controllalo e provalo');
  }

  Future<void> _preset(Map<String, dynamic> p) async {
    final base = _copia(p['mappatura']);
    if (!await conferma(context, '${p['titolo']}', '${base['avvertenza']}\n\nLe funzioni già abbinate restano.')) return;
    await _manda({..._m, 'sessione': base['sessione'], 'avvertenza': base['avvertenza'], 'data': _m['data'] ?? base['data'], 'verificata': false},
        'Parte di sessione inserita: completala con i dati del WSDL');
  }

  Widget _scelta(String etichetta, String? valore, List<String> voci, ValueChanged<String?> cambia) => SizedBox(
        width: 260,
        child: DropdownButtonFormField<String?>(
          initialValue: valore,
          isExpanded: true,
          decoration: InputDecoration(labelText: etichetta, isDense: true),
          items: [const DropdownMenuItem(value: null, child: Text('Riconosciuto da AURA')), for (final v in voci) DropdownMenuItem(value: v, child: Text(v))],
          onChanged: _modificabile ? cambia : null,
        ),
      );

  @override
  Widget build(BuildContext context) {
    final c = widget.collegamento, tema = Theme.of(context);
    final formati = c['formati'] as Map, problemi = c['problemi'] as Map;
    return Sezione(
      titolo: 'Abbinamento delle operazioni',
      azioni: [
        AzioneModifica(
          child: IconButton(
            tooltip: 'Esporta in JSON (senza credenziali)',
            icon: const Icon(Icons.file_download_outlined),
            onPressed: () => salvaFile(context.read<ApiClient>(), '$_percorso/mappatura/esporta', 'mappatura_gestionale.json'),
          ),
        ),
        AzioneModifica(
          consultazione: !widget.modificabile,
          child: IconButton(tooltip: 'Importa da JSON', icon: const Icon(Icons.file_upload_outlined), onPressed: _occupato ? null : _importa),
        ),
        AzioneModifica(
          consultazione: !widget.modificabile,
          child: FilledButton.tonalIcon(
            key: const ValueKey('salva-mappatura'),
            onPressed: _occupato || !_daSalvare ? null : () => _manda(_m, 'Abbinamento salvato'),
            icon: const Icon(Icons.save_outlined),
            label: const Text('Salva'),
          ),
        ),
      ],
      child: Caricamento<List<Map<String, dynamic>>>(
        future: _operazioni,
        riprova: () => setState(() => _operazioni = _carica()),
        builder: (context, operazioni) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Per ogni funzione scegli l\'operazione del gestionale: AURA propone i campi dai nomi, tu li controlli e provi. '
              'Una funzione incompleta resta ferma.'),
          if ('${_m['avvertenza'] ?? ''}'.isNotEmpty)
            Padding(padding: const EdgeInsets.only(top: 8), child: Text('${_m['avvertenza']}', style: TextStyle(color: tema.colorScheme.error))),
          const SizedBox(height: 12),
          Wrap(spacing: 12, runSpacing: 8, children: [
            _scelta('Date', _m['data'] as String?, (formati['data'] as List).cast(), (v) => _cambia(() => _m['data'] = v)),
            _scelta('Importi', _m['numero'] as String?, (formati['numero'] as List).cast(), (v) => _cambia(() => _m['numero'] = v)),
          ]),
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading,
            title: const Text('Abbinamento verificato sul gestionale vero'),
            value: _m['verificata'] == true,
            onChanged: _modificabile ? (v) => _cambia(() => _m['verificata'] = v == true) : null,
          ),
          for (final p in (c['preset'] as List).cast<Map<String, dynamic>>())
            AzioneModifica(
              consultazione: !widget.modificabile,
              child: TextButton.icon(
                onPressed: _occupato ? null : () => _preset(p),
                icon: const Icon(Icons.auto_fix_high_outlined),
                label: Text('Parti da «${p['titolo']}»'),
              ),
            ),
          if (c['autenticazione'] == 'sessione')
            _SessioneMappa(
              key: ValueKey('sessione-$_giro'),
              sessione: (_m['sessione'] as Map<String, dynamic>?) ?? const {},
              operazioni: operazioni,
              problemi: ((problemi['sessione'] ?? const []) as List).cast(),
              modificabile: _modificabile,
              suCambiato: (s) => _cambia(() => _m['sessione'] = s),
            ),
          for (final f in (c['funzioni'] as List).cast<Map<String, dynamic>>())
            _FunzioneMappa(
              key: ValueKey('funzione-${f['nome']}-$_giro'),
              funzione: f,
              mappa: _funzioni[f['nome']] as Map<String, dynamic>?,
              operazioni: operazioni,
              formati: formati,
              problemi: _daSalvare ? const [] : ((problemi[f['nome']] ?? const []) as List).cast(),
              modificabile: _modificabile,
              suCambiato: (m) => _cambia(() => m == null ? _funzioni.remove(f['nome']) : _funzioni[f['nome'] as String] = m),
            ),
        ]),
      ),
    );
  }
}

DropdownMenuItem<String> _voceOperazione(Map<String, dynamic> o, {bool probabile = false}) => DropdownMenuItem(
      value: '${o['chiave']}',
      child: Text('${probabile ? '★ ' : ''}${o['nome']} (${o['porta']})', overflow: TextOverflow.ellipsis),
    );

/// Campo di testo con i percorsi del WSDL come suggerimenti; si può scrivere anche a mano (XML dentro una stringa).
class _Percorso extends StatelessWidget {
  const _Percorso({super.key, required this.etichetta, required this.valore, required this.voci, required this.attivo, required this.suCambiato});

  final String etichetta;
  final String valore;
  final List<String> voci;
  final bool attivo;
  final ValueChanged<String> suCambiato;

  @override
  Widget build(BuildContext context) => Autocomplete<String>(
        initialValue: TextEditingValue(text: valore),
        optionsBuilder: (v) => voci.where((x) => x.toLowerCase().contains(v.text == valore ? '' : v.text.toLowerCase())),
        onSelected: suCambiato,
        fieldViewBuilder: (_, testo, fuoco, _) => TextField(
          controller: testo,
          focusNode: fuoco,
          readOnly: !attivo,
          onChanged: suCambiato,
          decoration: InputDecoration(labelText: etichetta, isDense: true),
        ),
      );
}

/// Percorsi di ingresso e uscita di un'operazione, letti una volta.
Future<(List<Map<String, dynamic>>, List<Map<String, dynamic>>)> _campiDi(ApiClient api, String chiave) async {
  final r = await api.get('$_percorso/operazioni', query: {'chiave': chiave}) as Map<String, dynamic>;
  return ((r['ingresso'] as List).cast<Map<String, dynamic>>(), (r['uscita'] as List).cast<Map<String, dynamic>>());
}

class _SessioneMappa extends StatefulWidget {
  const _SessioneMappa({super.key, required this.sessione, required this.operazioni, required this.problemi, required this.modificabile, required this.suCambiato});

  final Map<String, dynamic> sessione;
  final List<Map<String, dynamic>> operazioni;
  final List<String> problemi;
  final bool modificabile;
  final ValueChanged<Map<String, dynamic>> suCambiato;

  @override
  State<_SessioneMappa> createState() => _SessioneMappaState();
}

class _SessioneMappaState extends State<_SessioneMappa> {
  late Map<String, dynamic> _s;
  List<String> _ingresso = const [], _uscita = const [];

  @override
  void initState() {
    super.initState();
    _s = _copia(widget.sessione);
    _leggi();
  }

  Future<void> _leggi() async {
    final op = _s['operazione'];
    if (op == null || !widget.operazioni.any((o) => o['chiave'] == op)) return;
    try {
      final (i, u) = await _campiDi(context.read<ApiClient>(), '$op');
      if (mounted) {
        setState(() {
          _ingresso = [for (final x in i) '${x['percorso']}'];
          _uscita = [for (final x in u) '${x['percorso']}'];
        });
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  void _metti(String k, Object? v) {
    setState(() => _s[k] = v);
    widget.suCambiato(_copia(_s));
  }

  Widget _campo(String k, String etichetta, List<String> voci) => Padding(
        padding: const EdgeInsets.only(top: 8),
        child: _Percorso(
          key: ValueKey('sessione-$k'),
          etichetta: etichetta,
          valore: '${_s[k] ?? ''}',
          voci: voci,
          attivo: widget.modificabile,
          suCambiato: (v) => _metti(k, v.trim()),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final nota = widget.operazioni.any((o) => o['chiave'] == _s['operazione']);
    return ExpansionTile(
      tilePadding: EdgeInsets.zero,
      leading: Icon(widget.problemi.isEmpty ? Icons.vpn_key_outlined : Icons.error_outline),
      title: const Text('Accesso a sessione'),
      subtitle: Text(widget.problemi.isEmpty ? 'Un\'operazione dà un identificativo da passare a ogni chiamata' : widget.problemi.join('; ')),
      initiallyExpanded: widget.problemi.isNotEmpty,
      childrenPadding: const EdgeInsets.only(left: 12, bottom: 12),
      children: [
        DropdownButtonFormField<String>(
          initialValue: nota ? '${_s['operazione']}' : null,
          isExpanded: true,
          decoration: InputDecoration(
            labelText: 'Operazione di accesso',
            helperText: nota || '${_s['operazione'] ?? ''}'.isEmpty ? null : '«${_s['operazione']}» non c\'è in questo WSDL: scegline un\'altra',
          ),
          items: [for (final o in widget.operazioni) _voceOperazione(o)],
          onChanged: widget.modificabile
              ? (v) {
                  _metti('operazione', v);
                  _leggi();
                }
              : null,
        ),
        _campo('utente', 'Parametro dell\'utente', _ingresso),
        _campo('password', 'Parametro della password', _ingresso),
        _campo('identificativo', 'Dov\'è l\'identificativo nella risposta', _uscita),
        const SizedBox(height: 8),
        DropdownButtonFormField<String>(
          initialValue: '${_s['posizione'] ?? 'parametro'}',
          isExpanded: true,
          decoration: const InputDecoration(labelText: 'Dove si passa nelle altre chiamate'),
          items: const [
            DropdownMenuItem(value: 'parametro', child: Text('In un parametro')),
            DropdownMenuItem(value: 'intestazione_soap', child: Text('Nell\'intestazione SOAP')),
            DropdownMenuItem(value: 'intestazione_http', child: Text('In un\'intestazione HTTP')),
          ],
          onChanged: widget.modificabile ? (v) => _metti('posizione', v) : null,
        ),
        _campo('nome', 'Nome del parametro o dell\'intestazione', const []),
        const SizedBox(height: 8),
        TextFormField(
          initialValue: '${_s['durata_minuti'] ?? 20}',
          readOnly: !widget.modificabile,
          keyboardType: TextInputType.number,
          decoration: const InputDecoration(labelText: 'Durata della sessione (minuti)', helperText: 'Se scade prima, AURA rientra da sola una volta'),
          onChanged: (v) {
            final n = int.tryParse(v.trim());
            if (n != null) _metti('durata_minuti', n);
          },
        ),
        TextFormField(
          initialValue: ((_s['scaduta'] ?? const ['sessione scaduta', 'sessione non valida']) as List).join('; '),
          readOnly: !widget.modificabile,
          decoration: const InputDecoration(labelText: 'Messaggi di sessione scaduta', helperText: 'Separati da punto e virgola'),
          onChanged: (v) => _metti('scaduta', [for (final x in v.split(';')) if (x.trim().isNotEmpty) x.trim()]),
        ),
      ],
    );
  }
}

class _FunzioneMappa extends StatefulWidget {
  const _FunzioneMappa({
    super.key,
    required this.funzione,
    required this.mappa,
    required this.operazioni,
    required this.formati,
    required this.problemi,
    required this.modificabile,
    required this.suCambiato,
  });

  final Map<String, dynamic> funzione;
  final Map<String, dynamic>? mappa;
  final List<Map<String, dynamic>> operazioni;
  final Map formati;
  final List<String> problemi;
  final bool modificabile;
  final ValueChanged<Map<String, dynamic>?> suCambiato;

  @override
  State<_FunzioneMappa> createState() => _FunzioneMappaState();
}

class _FunzioneMappaState extends State<_FunzioneMappa> {
  Map<String, dynamic>? _f;
  List<Map<String, dynamic>> _ingresso = const [], _uscita = const [];
  List<String> _probabili = const [];
  Map<String, dynamic> _somiglianza = const {};
  bool _occupato = false;
  bool _aperta = false;
  int _giro = 0;
  Map<String, dynamic>? _prova;
  final Map<String, TextEditingController> _valori = {};

  String get _nome => '${widget.funzione['nome']}';
  List<Map<String, dynamic>> _elenco(String k) => (widget.funzione[k] as List).cast<Map<String, dynamic>>();

  @override
  void initState() {
    super.initState();
    _f = widget.mappa == null ? null : _copia(widget.mappa);
  }

  @override
  void dispose() {
    for (final t in _valori.values) {
      t.dispose();
    }
    super.dispose();
  }

  Future<void> _esegui(Future<void> Function(ApiClient api) f) async {
    setState(() => _occupato = true);
    try {
      await f(context.read<ApiClient>());
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _apri() => _esegui((api) async {
        if (widget.modificabile && _probabili.isEmpty) {
          final r = await api.post('$_percorso/proposta', {'funzione': _nome}) as Map<String, dynamic>;
          _probabili = [for (final x in r['probabili'] as List) '${(x as Map)['chiave']}'];
        }
        if (_f != null && widget.operazioni.any((o) => o['chiave'] == _f!['operazione'])) {
          final (i, u) = await _campiDi(api, '${_f!['operazione']}');
          _ingresso = i;
          _uscita = u;
        }
      });

  Future<void> _scegli(String chiave) => _esegui((api) async {
        final r = await api.post('$_percorso/proposta', {'funzione': _nome, 'operazione': chiave}) as Map<String, dynamic>;
        final (i, u) = await _campiDi(api, chiave);
        if (!mounted) return;
        setState(() {
          _f = _copia(r['funzione']);
          _somiglianza = _copia(r['somiglianza']);
          _ingresso = i;
          _uscita = u;
          _prova = null;
          _giro++;
        });
        widget.suCambiato(_copia(_f));
      });

  void _cambia(VoidCallback f) {
    setState(f);
    widget.suCambiato(_copia(_f));
  }

  void _regola(String gruppo, String nome, String percorso) => _cambia(() {
        final g = _f![gruppo] as Map<String, dynamic>;
        percorso.trim().isEmpty ? g.remove(nome) : g[nome] = {...((g[nome] ?? const {}) as Map), 'percorso': percorso.trim()};
      });

  Future<void> _provaFunzione() => _esegui((api) async {
        final r = await api.post('$_percorso/prova', {
          'funzione': _nome,
          if (widget.modificabile) 'mappa': _f,
          'parametri': {for (final e in _valori.entries) if (e.value.text.trim().isNotEmpty) e.key: e.value.text.trim()},
        }) as Map<String, dynamic>;
        if (mounted) setState(() => _prova = r);
      });

  List<String> _percorsiCampi() {
    final base = '${_f?['elenco'] ?? ''}';
    return [
      for (final x in _uscita)
        if (x['foglia'] == true) base.isNotEmpty && '${x['percorso']}'.startsWith('$base/') ? '${x['percorso']}'.substring(base.length + 1) : '/${x['percorso']}',
    ];
  }

  Widget _righe(String gruppo, List<String> voci) {
    final g = _f![gruppo] as Map<String, dynamic>;
    final punti = (_somiglianza[gruppo] ?? const {}) as Map;
    return Wrap(spacing: 12, runSpacing: 8, children: [
      for (final d in _elenco(gruppo))
        SizedBox(
          width: 300,
          child: Row(children: [
            Expanded(
              child: _Percorso(
                key: ValueKey('$_nome-$gruppo-${d['nome']}-$_giro'),
                etichetta: '${d['etichetta']}${d['necessario'] == true ? ' *' : ''}'
                    '${punti[d['nome']] is num && (punti[d['nome']] as num) < 0.95 ? ' (da controllare)' : ''}',
                valore: '${(g[d['nome']] as Map?)?['percorso'] ?? ''}',
                voci: voci,
                attivo: widget.modificabile,
                suCambiato: (v) => _regola(gruppo, '${d['nome']}', v),
              ),
            ),
            if (g[d['nome']] != null)
              IconButton(
                tooltip: 'Formato e codici di «${d['etichetta']}»',
                icon: Icon(Icons.tune, color: _personalizzata(g[d['nome']] as Map) ? Theme.of(context).colorScheme.primary : null),
                onPressed: widget.modificabile ? () => _dettagli(gruppo, d) : null,
              ),
          ]),
        ),
    ]);
  }

  static bool _personalizzata(Map r) => r['formato'] != null || ((r['valori'] ?? const {}) as Map).isNotEmpty;

  /// Formato del campo e traduzione dei codici (es. «L = liquidata»).
  Future<void> _dettagli(String gruppo, Map<String, dynamic> d) async {
    final r = (_f![gruppo] as Map<String, dynamic>)[d['nome']] as Map<String, dynamic>;
    var formato = r['formato'] as String?;
    final codici = TextEditingController(text: ((r['valori'] ?? const {}) as Map).entries.map((e) => '${e.key} = ${e.value}').join('\n'));
    final formati = switch (d['tipo']) {
      'data' => (widget.formati['data'] as List).cast<String>(),
      'importo' => (widget.formati['numero'] as List).cast<String>(),
      'file' => (widget.formati['file'] as List).cast<String>(),
      _ => const <String>[],
    };
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text('${d['etichetta']}'),
        content: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            if (formati.isNotEmpty)
              DropdownButtonFormField<String?>(
                initialValue: formato,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Formato'),
                items: [const DropdownMenuItem(value: null, child: Text('Riconosciuto da AURA')), for (final f in formati) DropdownMenuItem(value: f, child: Text(f))],
                onChanged: (v) => formato = v,
              ),
            if (d['tipo'] == 'testo')
              TextField(
                controller: codici,
                minLines: 3,
                maxLines: 8,
                decoration: InputDecoration(
                  labelText: 'Traduzione dei codici, uno per riga',
                  hintText: 'L = liquidata',
                  helperText: d['nome'] == 'stato' ? 'Stati di AURA: ricevuta, verificata, contestata, rifiutata, liquidata, pagata' : null,
                  helperMaxLines: 3,
                ),
              ),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Va bene')),
        ],
      ),
    );
    final valori = {
      for (final x in codici.text.split('\n'))
        if (x.contains('=') && x.split('=').first.trim().isNotEmpty) x.split('=').first.trim(): x.substring(x.indexOf('=') + 1).trim(),
    };
    if (ok == true && mounted) {
      _cambia(() => (_f![gruppo] as Map<String, dynamic>)[d['nome'] as String] = {'percorso': r['percorso'], 'formato': formato, 'valori': valori});
    }
  }

  Widget _libero(String etichetta, String chiave, List<String> voci, String? valore, ValueChanged<String> cambia) => SizedBox(
        width: 300,
        child: _Percorso(key: ValueKey('$_nome-$chiave-$_giro'), etichetta: etichetta, valore: valore ?? '', voci: voci, attivo: widget.modificabile, suCambiato: cambia),
      );

  Widget _altro() {
    final fissi = _f!['fissi'] as Map? ?? const {}, esito = _f!['esito'] as Map?, pagine = _f!['pagine'] as Map?;
    final uscita = [for (final x in _uscita) if (x['foglia'] == true) '${x['percorso']}'];
    void esito_(String k, Object? v) => _cambia(() {
          final e = {...?(_f!['esito'] as Map<String, dynamic>?), k: v};
          _f!['esito'] = '${e['percorso'] ?? ''}'.isEmpty ? null : e;
        });
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Wrap(spacing: 12, runSpacing: 8, children: [
        _libero('Esito scritto nella risposta', 'esito', uscita, esito?['percorso'] as String?, (v) => esito_('percorso', v.trim())),
        SizedBox(
          width: 300,
          child: TextFormField(
            key: ValueKey('$_nome-buoni-$_giro'),
            initialValue: ((esito?['buoni'] ?? const ['0', 'OK', 'true']) as List).join('; '),
            readOnly: !widget.modificabile || esito == null,
            decoration: const InputDecoration(labelText: 'Valori che vanno bene', isDense: true, helperText: 'Separati da punto e virgola'),
            onChanged: (v) {
              final buoni = [for (final x in v.split(';')) if (x.trim().isNotEmpty) x.trim()];
              if (buoni.isNotEmpty) esito_('buoni', buoni);
            },
          ),
        ),
        _libero('Messaggio dell\'esito', 'messaggio', uscita, esito?['messaggio'] as String?, (v) => esito_('messaggio', v.trim().isEmpty ? null : v.trim())),
      ]),
      TextFormField(
        key: ValueKey('$_nome-fissi-$_giro'),
        initialValue: fissi.entries.map((e) => '${e.key} = ${e.value}').join('\n'),
        readOnly: !widget.modificabile,
        minLines: 1,
        maxLines: 6,
        decoration: const InputDecoration(labelText: 'Valori uguali per ogni chiamata, uno per riga', hintText: 'Percorso = valore'),
        onChanged: (v) => _cambia(() => _f!['fissi'] = {
              for (final x in v.split('\n'))
                if (x.contains('=') && x.split('=').first.trim().isNotEmpty) x.split('=').first.trim(): x.substring(x.indexOf('=') + 1).trim(),
            }),
      ),
      if (widget.funzione['elenco'] == true) ...[
        CheckboxListTile(
          contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading,
          title: const Text('L\'elenco è diviso in pagine'),
          value: pagine != null,
          onChanged: widget.modificabile ? (v) => _cambia(() => _f!['pagine'] = v == true ? {'prima': 1, 'righe': 100} : null) : null,
        ),
        if (pagine != null)
          Wrap(spacing: 12, runSpacing: 8, children: [
            _libero('Numero totale di righe (se c\'è)', 'totale', uscita, pagine['totale'] as String?,
                (v) => _cambia(() => _f!['pagine'] = {...pagine, 'totale': v.trim().isEmpty ? null : v.trim()})),
            _libero('«Ci sono altre pagine» (se c\'è)', 'altre', uscita, pagine['altre'] as String?,
                (v) => _cambia(() => _f!['pagine'] = {...pagine, 'altre': v.trim().isEmpty ? null : v.trim()})),
          ]),
      ],
    ]);
  }

  Widget _esitoProva(ThemeData tema) {
    final p = _prova!, righe = (p['righe'] as List).cast<Map<String, dynamic>>();
    final etichette = {for (final d in _elenco('campi')) d['nome']: d['etichetta']};
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(
        p['esito'] == 'OK' ? 'Risposta letta: ${p['quante']} righe' : '${p['messaggio']}',
        style: TextStyle(color: p['esito'] == 'ERRORE' ? tema.colorScheme.error : null, fontWeight: FontWeight.w600),
      ),
      for (final a in p['avvisi'] as List) Text('• $a'),
      for (final r in righe.take(5))
        Padding(
          padding: const EdgeInsets.only(top: 4),
          child: SelectableText(r.entries.map((e) => '${etichette[e.key] ?? e.key}: ${e.value}').join(' · ')),
        ),
      for (final (nome, chiave) in [('Richiesta inviata', 'richiesta'), ('Risposta ricevuta', 'risposta')])
        if ('${p[chiave] ?? ''}'.isNotEmpty)
          ExpansionTile(
            tilePadding: EdgeInsets.zero,
            dense: true,
            title: Text('$nome (senza credenziali)'),
            children: [
              Container(
                width: double.infinity,
                constraints: const BoxConstraints(maxHeight: 320),
                padding: const EdgeInsets.all(8),
                color: tema.colorScheme.surfaceContainerHighest,
                child: SingleChildScrollView(
                  child: SelectableText('${p[chiave]}', style: tema.textTheme.bodySmall?.copyWith(fontFamily: 'monospace')),
                ),
              ),
            ],
          ),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context), f = _f;
    final nota = f != null && widget.operazioni.any((o) => o['chiave'] == f['operazione']);
    final ordinate = [
      for (final p in _probabili) ...widget.operazioni.where((o) => o['chiave'] == p),
      ...widget.operazioni.where((o) => !_probabili.contains(o['chiave'])),
    ];
    final stato = f == null
        ? 'Non abbinata'
        : widget.problemi.isNotEmpty
            ? widget.problemi.join('; ')
            : 'Abbinata a ${'${f['operazione']}'.split('/').last}';
    return ExpansionTile(
      tilePadding: EdgeInsets.zero,
      leading: Icon(
        f == null ? Icons.radio_button_unchecked : widget.problemi.isEmpty ? Icons.check_circle_outline : Icons.error_outline,
        color: f != null && widget.problemi.isNotEmpty ? tema.colorScheme.error : null,
      ),
      title: Text('${widget.funzione['titolo']}'),
      subtitle: Text('$stato. ${widget.funzione['a_cosa_serve']}'),
      childrenPadding: const EdgeInsets.only(left: 12, bottom: 12),
      expandedCrossAxisAlignment: CrossAxisAlignment.start,
      onExpansionChanged: (v) {
        if (v && !_aperta) {
          _aperta = true;
          _apri();
        }
      },
      children: [
        if (_occupato) const LinearProgressIndicator(),
        Row(children: [
          Expanded(
            child: DropdownButtonFormField<String>(
              key: ValueKey('operazione-$_nome-$_giro-${_probabili.length}'),
              initialValue: nota ? '${f['operazione']}' : null,
              isExpanded: true,
              decoration: InputDecoration(
                labelText: 'Operazione del gestionale',
                helperText: _probabili.isEmpty ? null : '★ = il nome somiglia: è un suggerimento, non una conferma',
                helperMaxLines: 2,
              ),
              items: [
                for (final o in ordinate)
                  if (o['scrive'] != true || o['chiave'] == f?['operazione']) _voceOperazione(o, probabile: _probabili.contains(o['chiave'])),
              ],
              onChanged: widget.modificabile && !_occupato ? (v) => _scegli(v!) : null,
            ),
          ),
          if (f != null)
            AzioneModifica(
              consultazione: !widget.modificabile,
              child: IconButton(
                tooltip: 'Togli l\'abbinamento',
                icon: const IconaElimina(),
                onPressed: () {
                  setState(() {
                    _f = null;
                    _prova = null;
                    _giro++;
                  });
                  widget.suCambiato(null);
                },
              ),
            ),
        ]),
        if (f != null) ...[
          const SizedBox(height: 12),
          Text('Che cosa si manda', style: tema.textTheme.titleSmall),
          const SizedBox(height: 8),
          _righe('parametri', [for (final x in _ingresso) if (x['foglia'] == true) '${x['percorso']}']),
          const SizedBox(height: 12),
          Text('Che cosa si legge', style: tema.textTheme.titleSmall),
          const SizedBox(height: 8),
          if (widget.funzione['elenco'] == true)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: _libero('Elemento che si ripete *', 'elenco', [for (final x in _uscita) if (x['ripetuto'] == true) '${x['percorso']}'], f['elenco'] as String?,
                  (v) => _cambia(() => _f!['elenco'] = v.trim().isEmpty ? null : v.trim())),
            ),
          _righe('campi', _percorsiCampi()),
          ExpansionTile(
            tilePadding: EdgeInsets.zero,
            dense: true,
            title: const Text('Esito, valori fissi e pagine'),
            expandedCrossAxisAlignment: CrossAxisAlignment.start,
            children: [_altro()],
          ),
          Text('Prova', style: tema.textTheme.titleSmall),
          const SizedBox(height: 8),
          Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            for (final d in _elenco('parametri'))
              if ((f['parametri'] as Map).containsKey(d['nome']) && !const ['pagina', 'per_pagina'].contains(d['nome']))
                SizedBox(
                  width: 200,
                  child: TextField(
                    key: ValueKey('prova-$_nome-${d['nome']}'),
                    controller: _valori.putIfAbsent('${d['nome']}', TextEditingController.new),
                    decoration: InputDecoration(labelText: '${d['etichetta']}', isDense: true, hintText: d['tipo'] == 'data' ? 'gg/mm/aaaa' : null),
                  ),
                ),
            AzioneModifica(
              child: OutlinedButton.icon(
                key: ValueKey('prova-$_nome'),
                onPressed: _occupato ? null : _provaFunzione,
                icon: const Icon(Icons.play_arrow_outlined),
                label: const Text('Prova'),
              ),
            ),
          ]),
          if (_prova != null) _esitoProva(tema),
        ],
      ],
    );
  }
}
