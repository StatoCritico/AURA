import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'comune.dart';
import 'lavori_comune.dart';

const _criteriIva = {
  'quota_principale': 'Tutto dalla quota al 22%, poi dalle altre',
  'per_aliquota': 'Ogni certificato dalla sua aliquota',
};

/// Una riga di testo e importo: subappaltatore, detrazione o certificato precedente.
class _Riga {
  _Riga({String testo = '', Object? importo, this.data, this.spunta = false})
      : testo = TextEditingController(text: testo),
        importo = TextEditingController(text: perCasella(importo));

  final TextEditingController testo, importo;
  DateTime? data;
  bool spunta;

  void dispose() {
    testo.dispose();
    importo.dispose();
  }
}

/// Certificato di pagamento: scelte, conto e verifiche. Un certificato emesso o annullato si legge soltanto.
class FinestraCertificato extends StatefulWidget {
  const FinestraCertificato({super.key, required this.api, required this.elenco, this.certificato, this.contratto});

  final ApiClient api;

  /// Risposta di GET /certificati: SAL, proposta per il prossimo certificato, scelte possibili.
  final Map<String, dynamic> elenco;
  final Map<String, dynamic>? certificato;

  /// Contratto di cui proporre i subappaltatori da pagare direttamente.
  final int? contratto;

  @override
  State<FinestraCertificato> createState() => _FinestraCertificatoState();
}

class _FinestraCertificatoState extends State<FinestraCertificato> {
  late final Map<String, dynamic> _prima = widget.certificato ?? (widget.elenco['proposta'] as Map).cast<String, dynamic>();
  late final Map<String, dynamic> _s = (_prima['scelte'] as Map).cast<String, dynamic>();
  late final Map<String, dynamic> _a = ((_s['anticipazione'] as Map?) ?? const {}).cast<String, dynamic>();
  late final List<Map<String, dynamic>> _sal = elencoDi(widget.elenco['sal']);
  late final bool _ciSonoEmessi = elencoDi(widget.elenco['certificati']).any((c) => c['stato'] == 'emesso' && c['id'] != widget.certificato?['id']);

  late final _numero = TextEditingController(text: '${_prima['numero']}');
  late final _contratto = TextEditingController(text: perCasella(_s['importo_contratto'] ?? widget.elenco['importo']));
  late final _ritenuta = TextEditingController(text: perCasella(_s['ritenuta_percentuale'] ?? '0.50'));
  late final _garanzia = TextEditingController(text: perCasella(_s['garanzia_percentuale']));
  late final _anticipo = TextEditingController(text: perCasella(_a['importo']));
  late final _anticipoPerc = TextEditingController(text: perCasella(_a['percentuale']));
  late final _anticipoProg = TextEditingController(text: perCasella(_a['importo_progressivo']));
  late final _anticipoGia = TextEditingController(text: perCasella(_a['gia_recuperato']));
  late final _giorni = TextEditingController(text: '${_s['giorni_pagamento'] ?? 30}');
  late final _detrazioniPrima = TextEditingController(text: perCasella(_s['detrazioni_precedenti']));
  late final _note = TextEditingController(text: '${_prima['note'] ?? ''}');

  late String? _salId = _prima['sal_id'] as String? ?? _sal.lastOrNull?['id'] as String?;
  late String _tipo = '${_s['tipo'] ?? 'acconto'}', _modo = '${_a['modo'] ?? 'proporzionale'}';
  late String _regime = '${_s['regime_iva'] ?? 'scissione'}', _criterio = '${_s['criterio_iva'] ?? 'quota_principale'}';
  late DateTime? _data = daIso(_prima['data'] as String?) ?? (widget.certificato == null ? DateTime.now() : null);
  late DateTime? _riferimento = daIso(_s['data_riferimento'] as String?);
  late bool _finanziamenti = _s['piu_finanziamenti'] == true;
  late final List<_Riga> _precedenti = [
    for (final x in elencoDi(_s['precedenti_a_mano'])) _Riga(testo: '${x['numero'] ?? ''}', importo: x['importo'], data: daIso(x['data'] as String?)),
  ];
  late final List<_Riga> _detrazioni = [
    for (final x in elencoDi(_s['detrazioni'])) _Riga(testo: '${x['descrizione'] ?? ''}', importo: x['importo'], spunta: x['riduce_imponibile'] == true),
  ];
  /// Imprese da pagare direttamente secondo Contratti → Subappalti: solo proposte, l'importo si scrive a mano.
  List<Map<String, dynamic>> _proposte = const [];
  late final List<_Riga> _subappaltatori = [for (final x in elencoDi(_s['subappaltatori'])) _Riga(testo: '${x['nome'] ?? ''}', importo: x['importo'])];
  late final Map<String, Map<String, dynamic>> _spunte = {
    for (final e in ((_s['verifiche'] as Map?) ?? const {}).entries) '${e.key}': (e.value as Map).cast<String, dynamic>(),
  };

  late Map<String, dynamic>? _calcolo = (widget.certificato?['calcolo'] as Map?)?.cast<String, dynamic>();
  late List<Map<String, dynamic>> _verifiche = elencoDi(widget.certificato?['verifiche']);
  late String? _errore = widget.certificato?['errore'] as String?;
  bool _lavoro = false;

  String get _stato => '${widget.certificato?['stato'] ?? 'bozza'}';
  bool get _fisso => _stato != 'bozza';

  @override
  void initState() {
    super.initState();
    if (widget.certificato == null && _salId != null) WidgetsBinding.instance.addPostFrameCallback((_) => mounted ? _invia(false) : null);
    _leggiProposte();
  }

  @override
  void dispose() {
    for (final c in [_numero, _contratto, _ritenuta, _garanzia, _anticipo, _anticipoPerc, _anticipoProg, _anticipoGia, _giorni, _detrazioniPrima, _note]) {
      c.dispose();
    }
    for (final r in [..._precedenti, ..._detrazioni, ..._subappaltatori]) {
      r.dispose();
    }
    super.dispose();
  }

  void _tocca([VoidCallback? f]) => setState(() {
        f?.call();
        _calcolo = null;
        _errore = null;
      });

  Map<String, dynamic> get _dati => {
        'sal_id': _salId,
        'numero': int.tryParse(_numero.text.trim()) ?? 0,
        'data': _data == null ? null : isoData(_data!),
        'note': _note.text.trim().isEmpty ? null : _note.text.trim(),
        'scelte': {
          'tipo': _tipo,
          'importo_contratto': numeroONull(_contratto),
          'ritenuta_percentuale': numeroONull(_ritenuta),
          'garanzia_percentuale': numeroONull(_garanzia),
          'anticipazione': {
            'importo': numeroONull(_anticipo),
            'modo': _modo,
            'percentuale': numeroONull(_anticipoPerc),
            'importo_progressivo': numeroONull(_anticipoProg),
            'gia_recuperato': numeroONull(_anticipoGia),
          },
          'precedenti_a_mano': [
            for (final r in _precedenti)
              if (r.importo.text.trim().isNotEmpty)
                {'numero': r.testo.text.trim(), 'data': r.data == null ? null : isoData(r.data!), 'importo': numeroApi(r.importo.text)},
          ],
          'detrazioni_precedenti': numeroONull(_detrazioniPrima),
          'detrazioni': [
            for (final r in _detrazioni)
              if (r.importo.text.trim().isNotEmpty) {'descrizione': r.testo.text.trim(), 'importo': numeroApi(r.importo.text), 'riduce_imponibile': r.spunta},
          ],
          'subappaltatori': [
            for (final r in _subappaltatori) if (r.importo.text.trim().isNotEmpty) {'nome': r.testo.text.trim(), 'importo': numeroApi(r.importo.text)},
          ],
          'regime_iva': _regime,
          'criterio_iva': _criterio,
          'data_riferimento': _riferimento == null ? null : isoData(_riferimento!),
          'giorni_pagamento': int.tryParse(_giorni.text.trim()) ?? 0,
          'piu_finanziamenti': _finanziamenti,
          'verifiche': _spunte,
        },
      };

  Future<void> _invia(bool salva) async {
    if (_salId == null) return setState(() => _errore = 'Scegli il SAL');
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    final id = widget.certificato?['id'];
    const base = '$baseContabilita/certificati';
    try {
      if (salva) {
        id == null ? await widget.api.post(base, _dati) : await widget.api.put('$base/$id', _dati);
        if (mounted) Navigator.pop(context, true);
        return;
      }
      final r = await widget.api.post('$base/calcola', _dati) as Map<String, dynamic>;
      if (mounted) {
        setState(() {
          _calcolo = (r['calcolo'] as Map).cast<String, dynamic>();
          _verifiche = elencoDi(r['verifiche']);
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  @override
  Widget build(BuildContext context) => FinestraLavori(
        titolo: '${widget.certificato == null ? 'Nuovo certificato' : 'Certificato n. ${_prima['numero']}'}${_fisso ? ' ($_stato)' : ''}',
        larghezza: 900,
        corpo: ListView(padding: const EdgeInsets.all(16), children: [
          if (!_fisso) ..._scelte(),
          if (_lavoro) const LinearProgressIndicator(),
          if (_errore != null) Semantics(liveRegion: true, child: Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
          if (_calcolo != null) _conto(_calcolo!),
          if (_verifiche.isNotEmpty) ..._controlli(),
          if (_fisso && '${_prima['note'] ?? ''}'.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 12), child: Text('${_prima['note']}')),
          if (!_fisso) ...[
            const SizedBox(height: 16),
            TextField(controller: _note, maxLines: 2, decoration: const InputDecoration(labelText: 'Note da riportare nel certificato', isDense: true)),
          ],
        ]),
        azioni: _fisso
            ? const []
            : [
                OutlinedButton(onPressed: _lavoro ? null : () => _invia(false), child: const Text('Calcola')),
                AzioneModifica(child: FilledButton(onPressed: _lavoro ? null : () => _invia(true), child: const Text('Salva la bozza'))),
              ],
      );

  Widget _titolo(String t) => Padding(padding: const EdgeInsets.only(top: 20, bottom: 8), child: Text(t, style: Theme.of(context).textTheme.titleMedium));

  List<Widget> _scelte() => [
        Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
          SegmentedButton<String>(
            segments: const [ButtonSegment(value: 'acconto', label: Text('Acconto')), ButtonSegment(value: 'saldo', label: Text('Saldo'))],
            selected: {_tipo},
            onSelectionChanged: (s) => _tocca(() {
              _tipo = s.first;
              _riferimento = null;
            }),
          ),
          Tendina<String?>('SAL', _salId, {
            for (final s in _sal) '${s['id']}': 'SAL n. ${s['numero']}, ${euro(s['totale'])} €',
          }, (v) => _tocca(() {
            _salId = v;
            if (_tipo == 'acconto') { // i termini si contano dalla data di questo SAL
              _riferimento = daIso(_sal.where((s) => '${s['id']}' == v).firstOrNull?['data'] as String?);
            }
          }), larghezza: 260),
          CasellaNumero(_numero, 'Certificato n.', larghezza: 130, cambia: _tocca),
          CasellaData('Data del certificato', _data, (d) => _tocca(() => _data = d)),
          CasellaData(_tipo == 'saldo' ? 'Collaudo o CRE del' : 'SAL adottato il', _riferimento, (d) => _tocca(() => _riferimento = d)),
          CasellaNumero(_giorni, 'Pagamento entro', suffisso: 'giorni', larghezza: 170, cambia: _tocca),
        ]),
        if (_tipo == 'saldo')
          const Padding(padding: EdgeInsets.only(top: 8), child: Text('Il saldo svincola le ritenute e chiude il recupero dell\'anticipazione.')),
        _titolo('Contratto e ritenute'),
        Wrap(spacing: 12, runSpacing: 12, children: [
          CasellaNumero(_contratto, 'Importo del contratto', suffisso: '€', larghezza: 220, aiuto: 'Con le varianti approvate', cambia: _tocca),
          CasellaNumero(_ritenuta, 'Ritenuta contributi', suffisso: '%', cambia: _tocca),
          CasellaNumero(_garanzia, 'Ritenuta di garanzia', suffisso: '%', aiuto: 'Solo se il contratto la prevede', cambia: _tocca),
        ]),
        CheckboxListTile(
          contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading,
          value: _finanziamenti,
          onChanged: (v) => _tocca(() => _finanziamenti = v == true),
          title: const Text('L\'intervento ha più finanziamenti'),
        ),
        _titolo('Anticipazione del prezzo'),
        Wrap(spacing: 12, runSpacing: 12, children: [
          CasellaNumero(_anticipo, 'Anticipazione pagata', suffisso: '€', larghezza: 210, aiuto: 'Vuota se non c\'è', cambia: _tocca),
          Tendina<String>('Recupero', _modo, ((widget.elenco['recuperi'] as Map?) ?? const {}).map((k, v) => MapEntry('$k', '$v')),
              (v) => _tocca(() => _modo = v ?? 'proporzionale')),
          if (_modo == 'percentuale') CasellaNumero(_anticipoPerc, 'Percentuale', suffisso: '%', larghezza: 130, cambia: _tocca),
          if (_modo == 'importo') CasellaNumero(_anticipoProg, 'Recupero fino a questo SAL', suffisso: '€', larghezza: 240, cambia: _tocca),
          if (!_ciSonoEmessi) CasellaNumero(_anticipoGia, 'Già recuperata prima di AURA', suffisso: '€', larghezza: 250, cambia: _tocca),
        ]),
        _titolo('IVA'),
        Wrap(spacing: 12, runSpacing: 12, children: [
          Tendina<String>('Regime', _regime, ((widget.elenco['regimi_iva'] as Map?) ?? const {}).map((k, v) => MapEntry('$k', '$v')),
              (v) => _tocca(() => _regime = v ?? 'scissione')),
          Tendina<String>('Trattenute e certificati precedenti', _criterio, _criteriIva, (v) => _tocca(() => _criterio = v ?? 'quota_principale'), larghezza: 380),
        ]),
        _elenco('Certificati precedenti non emessi in AURA', _precedenti, 'Numero', data: true),
        if (!_ciSonoEmessi && _precedenti.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Align(
              alignment: Alignment.centerLeft,
              child: CasellaNumero(_detrazioniPrima, 'Detrazioni già fatte in quei certificati', suffisso: '€', larghezza: 320, cambia: _tocca),
            ),
          ),
        _elenco('Pagamenti diretti ai subappaltatori, IVA esclusa', _subappaltatori, 'Impresa'),
        ..._proposteSubappaltatori(),
        _elenco('Penali e altre detrazioni di questo certificato', _detrazioni, 'Descrizione', spunta: 'Riduce l\'imponibile'),
        const SizedBox(height: 16),
      ];

  /// Senza il permesso sui Subappalti, o senza contratto, non si propone niente.
  Future<void> _leggiProposte() async {
    final contratto = widget.contratto;
    if (contratto == null || widget.certificato != null && _prima['stato'] != 'bozza') return;
    try {
      final r = await widget.api.get('/api/v1/subappalti/pagamenti/$contratto') as Map<String, dynamic>;
      if (mounted) setState(() => _proposte = elencoDi(r['imprese']));
    } catch (_) {
      // il certificato si compila lo stesso
    }
  }

  List<Widget> _proposteSubappaltatori() {
    final gia = {for (final r in _subappaltatori) r.testo.text.trim().toLowerCase()};
    final nuove = [for (final p in _proposte) if (!gia.contains('${p['nome']}'.toLowerCase())) p];
    if (nuove.isEmpty) return const [];
    return [
      Wrap(spacing: 8, runSpacing: 4, children: [
        for (final p in nuove)
          ActionChip(
            avatar: Icon((p['manca'] as List).isEmpty ? Icons.add : Icons.warning_amber_outlined, size: 18),
            label: Text('${p['nome']}'),
            tooltip: (p['manca'] as List).isEmpty ? 'Aggiungi: l\'importo si scrive a mano' : 'Prima del pagamento: ${(p['manca'] as List).join('; ')}',
            onPressed: () => _tocca(() => _subappaltatori.add(_Riga(testo: '${p['nome']}'))),
          ),
      ]),
    ];
  }

  Widget _elenco(String titolo, List<_Riga> righe, String nome, {bool data = false, String? spunta}) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Padding(
          padding: const EdgeInsets.only(top: 16),
          child: Row(children: [
            Expanded(child: Text(titolo, style: Theme.of(context).textTheme.titleSmall)),
            IconButton(icon: const Icon(Icons.add), tooltip: 'Aggiungi: $titolo', onPressed: () => _tocca(() => righe.add(_Riga()))),
          ]),
        ),
        for (final r in righe)
          Padding(
            key: ObjectKey(r),
            padding: const EdgeInsets.only(bottom: 12),
            child: Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              SizedBox(
                width: data ? 100 : 280,
                child: TextField(controller: r.testo, decoration: InputDecoration(labelText: nome, isDense: true), onChanged: (_) => _tocca()),
              ),
              if (data) CasellaData('Data', r.data, (d) => _tocca(() => r.data = d), larghezza: 180),
              CasellaNumero(r.importo, 'Importo', suffisso: '€', larghezza: 160, cambia: _tocca),
              if (spunta != null) FilterChip(label: Text(spunta), selected: r.spunta, onSelected: (v) => _tocca(() => r.spunta = v)),
              IconButton(
                icon: const Icon(Icons.delete_outline),
                tooltip: 'Togli la riga',
                onPressed: () {
                  _tocca(() => righe.remove(r));
                  WidgetsBinding.instance.addPostFrameCallback((_) => r.dispose());
                },
              ),
            ]),
          ),
      ]);

  Widget _conto(Map<String, dynamic> k) {
    const forti = {'netto', 'credito', 'totale', 'impresa'};
    final termini = k['termini'] as Map?;
    final avvisi = [for (final a in (k['avvisi'] as List? ?? const [])) {'gravita': 'avviso', 'messaggio': a}];
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          RigheImporti([
            for (final p in elencoDi(k['passaggi']))
              (nome: '${p['etichetta']}', come: '${p['come'] ?? ''}', valore: '${p['segno'] == '-' ? '−' : ''}${euro(p['importo'])}', forte: forti.contains(p['codice'])),
          ]),
          const SizedBox(height: 8),
          Text('In lettere: ${k['importo_in_lettere']}'),
          Text('${k['dicitura_iva']}'),
          if (termini != null) Text('Certificato entro il ${giorno(termini['certificato'])}, pagamento entro il ${giorno(termini['pagamento'])}.'),
          if (avvisi.isNotEmpty) ...[const SizedBox(height: 12), ElencoAvvisi(avvisi, visibili: 10)],
        ]),
      ),
    );
  }

  List<Widget> _controlli() => [
        _titolo('Verifiche prima dell\'emissione'),
        const Text('Non bloccano l\'emissione: quelle non spuntate restano scritte nel certificato.'),
        for (final v in _verifiche)
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading,
            value: _fisso ? v['fatta'] == true : _spunte['${v['chiave']}']?['fatta'] == true,
            onChanged: _fisso
                ? null
                : (x) => setState(() => _spunte['${v['chiave']}'] = {'fatta': x == true, 'data': x == true ? isoData(DateTime.now()) : null}),
            title: Text('${v['etichetta']}'),
            subtitle: v['serve'] != true
                ? const Text('Non serve: importo sotto la soglia')
                : (_fisso ? v['data'] : _spunte['${v['chiave']}']?['data']) != null
                    ? Text('Spuntata il ${giorno(_fisso ? v['data'] : _spunte['${v['chiave']}']!['data'])}')
                    : null,
          ),
      ];
}
