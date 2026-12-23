import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../patrimonio/api_patrimonio.dart';
import '../permessi.dart';
import '../trasparenza/browser.dart' show scaricaBytes;

/// Modulo Excel di adesione a una convenzione: si scelgono i contatori, si carica il modulo della centrale di
/// committenza (vuoto o dell'anno prima), si controllano le colonne che AURA ha riconosciuto e i dati che mancano, si
/// scarica il file compilato. Il file resta nel browser: il server non lo conserva.
class ModuliAdesione extends StatefulWidget {
  const ModuliAdesione({super.key, this.scegli, this.scarica = scaricaBytes});

  /// Per le prove: file al posto della finestra di scelta e destinazione del modulo compilato.
  final Future<FileScelto?> Function()? scegli;
  final void Function(Uint8List bytes, String nome) scarica;

  @override
  State<ModuliAdesione> createState() => _ModuliAdesioneState();
}

class _ModuliAdesioneState extends State<ModuliAdesione> {
  static const _percorso = '/api/v1/energia/forniture';

  late final ApiClient _api = context.read<ApiClient>();
  List<Voce> _convenzioni = const [];
  int? _convenzione;
  List<Map<String, dynamic>> _contatori = const [];
  Set<int> _scelti = {};
  Set<int> _salvati = {};
  String _cerca = '';
  String? _classe; // classe di tensione del lotto (BT, MT, AT): si vedono solo i contatori di quella classe
  bool _soloClasse = true;

  FileScelto? _file;
  Map<String, dynamic>? _analisi;
  final Map<String, Object?> _valori = {};
  final Map<String, String> _campi = {};
  final Map<String, String> _ente = {};
  String _consumi = 'annuo';
  bool _tutte = false;
  Map<String, dynamic>? _controllo;
  bool _lavoro = false;

  @override
  void initState() {
    super.initState();
    ApiPatrimonio(_api).voci('energia_convenzioni').then((v) {
      if (mounted) setState(() => _convenzioni = v);
    }, onError: (Object e) {
      if (mounted) mostraErrore(context, e);
    });
  }

  /// Esegue [azione] con la barra di attesa; gli errori si mostrano in fondo alla pagina.
  Future<void> _esegui(Future<void> Function() azione) async {
    setState(() => _lavoro = true);
    try {
      await azione();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _apri(int? id) async {
    setState(() {
      _convenzione = id;
      _contatori = const [];
      _scelti = {};
      _salvati = {};
      _file = null;
      _analisi = null;
      _controllo = null;
    });
    if (id != null) await _esegui(_caricaPunti);
  }

  Future<void> _caricaPunti() async {
    final id = _convenzione;
    final r = await _api.get('$_percorso/convenzioni/$id/punti') as Map<String, dynamic>;
    if (!mounted || id != _convenzione) return;
    setState(() {
      _contatori = (r['contatori'] as List).cast<Map<String, dynamic>>();
      _classe = (r['convenzione'] as Map?)?['classe_tensione'] as String?;
      _soloClasse = true;
      _salvati = {for (final c in _contatori) if (c['aderente'] == true) c['id'] as int};
      _scelti = {..._salvati};
    });
  }

  Future<void> _salvaPunti() => _esegui(() async {
        await _api.put('$_percorso/convenzioni/$_convenzione/punti', {'contatori': _scelti.toList()..sort()});
        await _caricaPunti();
        if (mounted) setState(() => _controllo = null);
      });

  Map<String, dynamic> get _corpoFile =>
      {'convenzione_id': _convenzione, 'nome': _file!.name, 'file_base64': base64Encode(_file!.bytes)};

  Map<String, dynamic> get _mappatura => {'valori': _valori, 'campi': _campi, 'ente': _ente, 'consumi': _consumi};

  Future<void> _carica() async {
    final file = await (widget.scegli?.call() ?? scegliFile(const ['xlsx', 'xlsm']));
    if (file == null || !mounted) return;
    _file = file;
    await _esegui(() async {
      final a = await _api.post('$_percorso/moduli/analizza', _corpoFile) as Map<String, dynamic>;
      if (!mounted) return;
      final m = a['mappatura'] as Map<String, dynamic>;
      setState(() {
        _analisi = a;
        _controllo = null;
        _valori
          ..clear()
          // proposti dal modulo caricato, poi quelli scelti l'altra volta
          ..addAll({for (final c in _colonne) if (c['suggerito'] != null) '${c['chiave']}': c['suggerito']})
          ..addAll({
            for (final e in (m['valori'] as Map<String, dynamic>).entries)
              if (_colonne.any((c) => c['chiave'] == e.key)) e.key: e.value,
          });
        _campi
          ..clear()
          ..addAll((m['campi'] as Map).cast<String, String>());
        _ente
          ..clear()
          ..addAll((m['ente'] as Map).cast<String, String>());
        _consumi = '${m['consumi']}';
      });
    });
  }

  List<Map<String, dynamic>> get _colonne => ((_analisi?['colonne'] as List?) ?? const []).cast<Map<String, dynamic>>();

  String? _campoDi(Map<String, dynamic> c) {
    final scelto = _campi['${c['chiave']}'] ?? c['campo'] as String?;
    return scelto == null || scelto.isEmpty ? null : scelto;
  }

  Future<void> _controlla() => _esegui(() async {
        final r = await _api.post('$_percorso/moduli/compila', {..._corpoFile, 'mappatura': _mappatura, 'solo_controllo': true});
        if (mounted) setState(() => _controllo = r as Map<String, dynamic>);
      });

  Future<void> _scarica() => _esegui(() async {
        await _api.put('$_percorso/convenzioni/$_convenzione/mappatura', _mappatura); // per l'anno dopo
        final b = await _api.postBytes('$_percorso/moduli/compila', {..._corpoFile, 'mappatura': _mappatura});
        widget.scarica(b, _file!.name.replaceFirstMapped(RegExp(r'\.(xls[xm])$', caseSensitive: false), (m) => '_compilato.${m[1]}'));
      });

  @override
  Widget build(BuildContext context) {
    return ListView(padding: const EdgeInsets.all(12), children: [
      if (_lavoro) const LinearProgressIndicator(),
      Row(children: [
        SizedBox(
          width: 420,
          child: DropdownButtonFormField<int>(
            key: const ValueKey('convenzione'),
            initialValue: _convenzione,
            isExpanded: true,
            decoration: const InputDecoration(labelText: 'Convenzione', isDense: true, border: OutlineInputBorder()),
            items: [for (final v in _convenzioni) DropdownMenuItem(value: v.id, child: Text(v.etichetta))],
            onChanged: _lavoro ? null : _apri,
          ),
        ),
        const SizedBox(width: 16),
        const Expanded(
          child: Text('I moduli per le agevolazioni di IVA e accise non si compilano qui: cambiano ogni anno con il fornitore. '
              'I loro dati si esportano dalla scheda Contatori.'),
        ),
      ]),
      if (_convenzioni.isEmpty && !_lavoro)
        const Padding(padding: EdgeInsets.all(12), child: Text('Nessuna convenzione: aggiungila nella scheda «Convenzioni».')),
      if (_convenzione != null) ...[_punti(context), _modulo(context)],
      if (_analisi != null) ...[_colonneModulo(context), _datiEnte(context), _azioni(context)],
      if (_controllo != null) _esito(context, _controllo!),
    ]);
  }

  Widget _riquadro(String titolo, List<Widget> figli) => Card(
        margin: const EdgeInsets.only(top: 12),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(titolo, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            ...figli,
          ]),
        ),
      );

  // --------------------------------------------------------------- 1. punti

  Widget _punti(BuildContext context) {
    final q = _cerca.toLowerCase();
    // con il filtro i punti già scelti restano in vista, anche se di un'altra classe
    bool diversa(Map<String, dynamic> c) => _classe != null && c['classe_tensione'] != _classe;
    final fuori = _contatori.where((c) => diversa(c) && c['classe_tensione'] != null && _scelti.contains(c['id'])).length;
    final visibili = [
      for (final c in _contatori)
        if (!(_soloClasse && diversa(c) && !_scelti.contains(c['id']) && !_salvati.contains(c['id'])))
          if (q.isEmpty || '${c['codice']} ${c['sede']} ${c['indirizzo']} ${c['comune']}'.toLowerCase().contains(q)) c,
    ];
    final idVisibili = {for (final c in visibili) c['id'] as int};
    final cambiati = _scelti.length != _salvati.length || !_scelti.containsAll(_salvati);
    return _riquadro('1. Punti di fornitura (${_scelti.length} scelti su ${_contatori.length})', [
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        SizedBox(
          width: 280,
          child: TextField(
            key: const ValueKey('cerca-punti'),
            decoration: const InputDecoration(prefixIcon: Icon(Icons.search), hintText: 'Codice, sede, indirizzo', isDense: true),
            onChanged: (t) => setState(() => _cerca = t.trim()),
          ),
        ),
        if (_classe != null)
          FilterChip(
            key: const ValueKey('solo-classe'),
            label: Text('Solo $_classe'),
            tooltip: 'Classe di tensione del lotto. Tolto il filtro si vedono anche gli altri contatori e quelli senza la tensione',
            selected: _soloClasse,
            onSelected: (v) => setState(() => _soloClasse = v),
          ),
        TextButton(onPressed: () => setState(() => _scelti.addAll(idVisibili)), child: const Text('Scegli tutti')),
        TextButton(onPressed: () => setState(() => _scelti.removeAll(idVisibili)), child: const Text('Togli tutti')),
        AzioneModifica(
          child: FilledButton(
            key: const ValueKey('salva-punti'),
            onPressed: cambiati && !_lavoro ? _salvaPunti : null,
            child: const Text('Salva i punti'),
          ),
        ),
      ]),
      if (fuori > 0)
        Text('$fuori punti scelti non sono in $_classe, la classe di tensione del lotto.',
            style: TextStyle(color: Theme.of(context).colorScheme.error)),
      const SizedBox(height: 8),
      SizedBox(
        height: 260,
        child: visibili.isEmpty
            ? Center(
                child: Text(_contatori.isEmpty
                    ? 'Nessun contatore attivo di questo vettore: importali o aggiungili nella scheda Contatori.'
                    : 'Nessun contatore con questi filtri.'))
            : ListView.builder(
                itemCount: visibili.length,
                itemExtent: 44,
                itemBuilder: (context, i) {
                  final c = visibili[i];
                  final id = c['id'] as int;
                  final manuale = c['volume_stimato'];
                  final stimato = c['consumo_annuo'];
                  return CheckboxListTile(
                    key: ValueKey('punto-$id'),
                    dense: true,
                    controlAffinity: ListTileControlAffinity.leading,
                    value: _scelti.contains(id),
                    onChanged: (v) => setState(() => v == true ? _scelti.add(id) : _scelti.remove(id)),
                    title: Text('${c['codice']} · ${c['indirizzo'] ?? ''} ${c['comune'] ?? ''}'
                        '${c['stato'] == 'cessato' ? ' (cessato)' : ''}', overflow: TextOverflow.ellipsis),
                    subtitle: Text([
                      '${c['sede'] ?? 'sede da indicare'}',
                      if (_classe != null || c['tensione_v'] != null)
                        c['tensione_v'] == null ? 'tensione da indicare' : '${c['tensione_v']} V (${c['classe_tensione']})',
                      if (diversa(c) && c['classe_tensione'] != null) 'NON del lotto $_classe',
                      if (manuale != null) 'volume della convenzione ${numeroIt(manuale)}',
                      if (c['ultimo_consumo'] != null) '${c['ultimo_anno']}: ${numeroIt(c['ultimo_consumo'])}',
                      if (stimato != null) 'consumo stimato ${numeroIt(stimato)}',
                      if (manuale == null && stimato == null && c['ultimo_consumo'] == null) 'nessun consumo noto',
                    ].join(' · '), overflow: TextOverflow.ellipsis),
                  );
                },
              ),
      ),
    ]);
  }

  // --------------------------------------------------------------- 2. modulo

  Widget _modulo(BuildContext context) {
    final a = _analisi;
    return _riquadro('2. Modulo della centrale di committenza', [
      Wrap(spacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        AzioneModifica(
          child: OutlinedButton.icon(
            key: const ValueKey('carica-modulo'),
            icon: const Icon(Icons.upload_file_outlined),
            label: Text(_file == null ? 'Carica il modulo Excel' : 'Cambia modulo'),
            onPressed: _lavoro ? null : _carica,
          ),
        ),
        Text(_file?.name ?? 'Il modulo vuoto o quello dell\'anno prima: i punti che contiene si sostituiscono.'),
      ]),
      if (a != null) ...[
        const SizedBox(height: 8),
        Text('Foglio «${a['foglio']}», intestazioni alla riga ${a['riga_intestazioni']}, posto per ${a['capienza']} punti'
            '${(a['punti_presenti'] as int) > 0 ? ', ${a['punti_presenti']} già compilati' : ''}.'),
        for (final x in a['avvisi'] as List) Text('$x', style: TextStyle(color: Colors.orange.shade800)),
      ],
    ]);
  }

  /// Da guardare: obbligatorie senza un dato di AURA né un valore, e quelle con un valore uguale per tutti.
  bool _inVista(Map<String, dynamic> c) =>
      _tutte || (c['formula'] != true && (_campoDi(c) == null && c['obbligatoria'] == true || _valori['${c['chiave']}'] != null));

  Widget _colonneModulo(BuildContext context) {
    final campi = {for (final c in (_analisi!['campi'] as List).cast<Map<String, dynamic>>()) '${c['campo']}': '${c['etichetta']}'};
    final visibili = _colonne.where(_inVista).toList();
    final riconosciute = _colonne.where((c) => _campoDi(c) != null || c['formula'] == true).length;
    return _riquadro('3. Colonne del modulo ($riconosciute su ${_colonne.length} con un dato di AURA o una formula)', [
      const Text('«Valore per tutti» si scrive nei punti che non hanno il dato (es. il mercato di provenienza); AURA propone quelli '
          'uguali in tutte le righe del modulo caricato. Una voce fuori dall\'elenco a discesa del modulo non si scrive e si segnala.'),
      Row(children: [
        Switch(key: const ValueKey('tutte-colonne'), value: _tutte, onChanged: (v) => setState(() => _tutte = v)),
        const Text('Mostra tutte le colonne'),
      ]),
      SizedBox(
        height: visibili.isEmpty ? 40 : (visibili.length * 56.0).clamp(56, 392),
        child: visibili.isEmpty
            ? const Text('Tutte le colonne obbligatorie hanno un dato di AURA.')
            : ListView.builder(
                itemCount: visibili.length,
                itemExtent: 56,
                itemBuilder: (context, i) => _colonna(context, visibili[i], campi),
              ),
      ),
    ]);
  }

  Widget _colonna(BuildContext context, Map<String, dynamic> c, Map<String, String> campi) {
    final chiave = '${c['chiave']}';
    final campo = _campoDi(c);
    final formula = c['formula'] == true;
    final sezione = '${c['sezione'] ?? ''}';
    return Row(key: ValueKey('riga-$chiave-${_file.hashCode}'), children: [
      SizedBox(width: 44, child: Text('${c['colonna']}')),
      Expanded(
        flex: 3,
        child: Tooltip(
          message: '${c['condizione'] ?? (c['obbligatoria'] == true ? 'Obbligatoria' : 'Facoltativa')}',
          child: Text('${c['intestazione']}${c['obbligatoria'] == true ? ' *' : ''}${sezione.isEmpty ? '' : '  ($sezione)'}',
              maxLines: 2, overflow: TextOverflow.ellipsis),
        ),
      ),
      const SizedBox(width: 8),
      Expanded(
        flex: 3,
        child: formula
            ? const Text('formula del modulo')
            : campo != null && campo.startsWith('mese:')
                ? Text('consumo del mese ${campo.substring(5)}')
                : DropdownButton<String>(
                    key: ValueKey('campo-$chiave'),
                    isExpanded: true,
                    value: campo != null && campi.containsKey(campo) ? campo : '',
                    items: [
                      DropdownMenuItem(value: '', child: Text(campo == null || campi.containsKey(campo) ? '–' : 'dato dell\'ente')),
                      for (final e in campi.entries) DropdownMenuItem(value: e.key, child: Text(e.value, overflow: TextOverflow.ellipsis)),
                    ],
                    onChanged: (v) => setState(() {
                      _campi[chiave] = v ?? '';
                      _controllo = null;
                    }),
                  ),
      ),
      const SizedBox(width: 8),
      Expanded(flex: 2, child: formula ? const SizedBox.shrink() : _valore(c, chiave)),
    ]);
  }

  /// Valore uguale per tutti: a scelta dall'elenco a discesa del modulo, se c'è e non è lungo, altrimenti testo.
  Widget _valore(Map<String, dynamic> c, String chiave) {
    final opzioni = (c['opzioni'] as List?)?.map((o) => '$o').toSet().toList() ?? const <String>[];
    final attuale = _valori[chiave];
    void scrivi(String? t) => setState(() {
          final v = t?.trim() ?? '';
          v.isEmpty ? _valori.remove(chiave) : _valori[chiave] = v;
          _controllo = null;
        });
    if (opzioni.isNotEmpty && opzioni.length <= 30 && (attuale == null || opzioni.contains('$attuale'))) {
      return DropdownButton<String>(
        key: ValueKey('valore-$chiave'),
        isExpanded: true,
        value: attuale == null ? '' : '$attuale',
        items: [
          const DropdownMenuItem(value: '', child: Text('–')),
          for (final o in opzioni) DropdownMenuItem(value: o, child: Text(o, overflow: TextOverflow.ellipsis)),
        ],
        onChanged: scrivi,
      );
    }
    return TextFormField(
      key: ValueKey('valore-$chiave'),
      initialValue: attuale == null ? '' : '$attuale',
      decoration: const InputDecoration(isDense: true, hintText: 'Valore per tutti'),
      onChanged: scrivi,
    );
  }

  Widget _datiEnte(BuildContext context) {
    final noti = (_analisi!['dati_ente'] as Map).cast<String, dynamic>();
    return _riquadro('4. Dati dell\'ente', [
      const Text('Dal Profilo dell\'ente, completabili qui (si ricordano). Quelli vuoti restano come nel modulo caricato.'),
      const SizedBox(height: 8),
      Wrap(spacing: 12, runSpacing: 8, children: [
        for (final c in (_analisi!['campi_ente'] as List).cast<Map<String, dynamic>>())
          SizedBox(
            width: 250,
            child: TextFormField(
              key: ValueKey('ente-${c['campo']}-${_file.hashCode}'),
              initialValue: _ente['${c['campo']}'] ?? '${noti[c['campo']] ?? ''}',
              decoration: InputDecoration(labelText: '${c['etichetta']}', isDense: true, border: const OutlineInputBorder()),
              onChanged: (t) => setState(() {
                t.trim().isEmpty ? _ente.remove(c['campo']) : _ente['${c['campo']}'] = t.trim();
                _controllo = null;
              }),
            ),
          ),
      ]),
    ]);
  }

  // --------------------------------------------------------------- 5. controllo e scarico

  Widget _azioni(BuildContext context) {
    final conMesi = _colonne.any((c) => '${c['campo']}'.startsWith('mese:'));
    final daSalvare = _scelti.length != _salvati.length || !_scelti.containsAll(_salvati);
    return _riquadro('5. Compilazione', [
      if (conMesi) ...[
        const Text('Consumi mensili del modulo:'),
        const SizedBox(height: 4),
        SegmentedButton<String>(
          key: const ValueKey('consumi'),
          segments: const [
            ButtonSegment(value: 'annuo', label: Text('Ultimo anno completo diviso per 12')),
            ButtonSegment(value: 'mensili', label: Text('Mese per mese dell\'ultimo anno completo')),
          ],
          selected: {_consumi},
          onSelectionChanged: (s) => setState(() {
            _consumi = s.first;
            _controllo = null;
          }),
        ),
        const SizedBox(height: 4),
        const Text('Il volume scritto a mano nella scheda «Punti» prevale. Senza un anno completo si usa il consumo stimato del '
            'contatore, con un avviso.'),
        const SizedBox(height: 12),
      ],
      if (daSalvare) Text('Prima salva i punti scelti.', style: TextStyle(color: Theme.of(context).colorScheme.error)),
      Wrap(spacing: 8, children: [
        AzioneModifica(
          child: OutlinedButton.icon(
            key: const ValueKey('controlla'),
            icon: const Icon(Icons.fact_check_outlined),
            label: const Text('Controlla i dati'),
            onPressed: _lavoro || daSalvare ? null : _controlla,
          ),
        ),
        AzioneModifica(
          child: FilledButton.icon(
            key: const ValueKey('scarica-modulo'),
            icon: const Icon(Icons.download_outlined),
            label: const Text('Scarica il modulo compilato'),
            // prima l'elenco di quello che manca, poi il file
            onPressed: _lavoro || daSalvare || _controllo == null ? null : _scarica,
          ),
        ),
      ]),
      if (_controllo == null) const Text('«Controlla i dati» elenca quello che manca; poi si può scaricare il modulo.'),
    ]);
  }

  Widget _esito(BuildContext context, Map<String, dynamic> k) {
    final tema = Theme.of(context);
    final mancanti = (k['mancanti'] as List).cast<Map<String, dynamic>>();
    final avvisi = (k['avvisi'] as List).cast<String>();
    return _riquadro('Controllo: ${k['punti']} punti', [
      if (mancanti.isEmpty)
        const Text('Nessun dato obbligatorio mancante.')
      else ...[
        Text('Dati obbligatori mancanti (nel modulo restano vuoti)', style: tema.textTheme.titleSmall),
        for (final m in mancanti)
          Text('${m['colonna']} «${m['intestazione']}»'
              '${(m['punti'] as List).isEmpty ? '' : ': ${m['quanti']} punti (${(m['punti'] as List).join(', ')}'
                  '${(m['quanti'] as int) > (m['punti'] as List).length ? '…' : ''})'}'),
      ],
      if (avvisi.isNotEmpty) ...[
        const SizedBox(height: 8),
        Text('Avvisi', style: tema.textTheme.titleSmall),
        for (final a in avvisi) Text(a),
      ],
    ]);
  }
}

/// 1234567.5 → «1.234.567,5».
String numeroIt(Object? v) {
  final n = num.tryParse('$v');
  if (n == null) return '$v';
  final parti = (n == n.roundToDouble() ? n.toStringAsFixed(0) : '$n').split('.');
  final interi = parti[0].replaceAllMapped(RegExp(r'\B(?=(\d{3})+$)'), (_) => '.');
  return parti.length > 1 ? '$interi,${parti[1]}' : interi;
}
