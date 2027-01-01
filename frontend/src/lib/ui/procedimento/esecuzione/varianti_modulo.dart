import 'package:flutter/material.dart';

import '../../../api/api_client.dart';
import '../../comuni.dart';
import '../../scarica_tabella.dart';
import '../procedimento_api.dart';

/// Il modulo di una modifica del contratto (nuova, o quella con [modificaId]). Restituisce true se ha salvato.
class ModuloVariante extends StatefulWidget {
  const ModuloVariante({super.key, required this.api, required this.base, required this.registro, this.modificaId});

  final ApiClient api;
  final String base;
  final Map<String, dynamic> registro;
  final String? modificaId;

  @override
  State<ModuloVariante> createState() => _ModuloVarianteState();
}

class _ModuloVarianteState extends State<ModuloVariante> {
  final _titolo = TextEditingController(), _motivo = TextEditingController(), _piu = TextEditingController(), _meno = TextEditingController();
  final _ribasso = TextEditingController(), _giorni = TextEditingController(), _note = TextEditingController();
  late Future<void> _pronto = _leggi();
  late Map<String, dynamic> _opzioni;
  String? _tipo, _prima, _dopo, _quadro; // i computi: «file:id» o «bozza:id»
  String _stato = 'istruttoria';
  bool? _inGara;
  bool _errore = false, _inCorso = false, _calcolo = false;
  int? _versione;
  final _date = <String, String?>{};
  List<Map<String, dynamic>> _atti = [];
  final _prezzi = <int, String>{};
  Map<String, dynamic>? _raffronto;
  String? _messaggio;

  static const _campiData = [
    ('data_proposta', 'Proposta il'), ('data_approvazione', 'Approvata il'), ('data_sottoscrizione', 'Sottoscritta il'), ('data_pubblicazione', 'Avviso pubblicato il'),
    ('data_anac', 'Comunicata ad ANAC il'), ('data_anac_documenti', 'Documenti inviati ad ANAC il'),
  ];

  @override
  void dispose() {
    for (final c in [_titolo, _motivo, _piu, _meno, _ribasso, _giorni, _note]) {
      c.dispose();
    }
    super.dispose();
  }

  static String _it(Object? v) => v == null ? '' : '$v'.replaceAll('.', ',');

  Future<void> _leggi() async {
    final o = await widget.api.get('${widget.base}/opzioni') as Map<String, dynamic>;
    final m = widget.modificaId == null ? null : await widget.api.get('${widget.base}/modifiche/${widget.modificaId}') as Map<String, dynamic>;
    _opzioni = o;
    if (m == null) {
      _ribasso.text = _it(o['ribasso']);
      return;
    }
    _titolo.text = '${m['titolo']}';
    _motivo.text = '${m['motivo'] ?? ''}';
    _note.text = '${m['note'] ?? ''}';
    _piu.text = _it(m['in_piu']);
    _meno.text = _it(m['in_meno']);
    _ribasso.text = _it(m['ribasso']);
    _giorni.text = '${m['giorni'] ?? ''}';
    _tipo = m['tipo'] as String?;
    _stato = '${m['stato']}';
    _inGara = m['prevista_in_gara'] as bool?;
    _errore = m['errore_progetto'] == true;
    _versione = m['versione'] as int?;
    _quadro = m['quadro_id'] as String?;
    _prima = m['prima_id'] == null ? null : '${m['prima_tipo']}:${m['prima_id']}';
    _dopo = m['dopo_id'] == null ? null : '${m['dopo_tipo']}:${m['dopo_id']}';
    for (final (campo, _) in _campiData) {
      _date[campo] = m[campo] as String?;
    }
    _atti = (m['atti'] as List).cast<Map<String, dynamic>>();
    for (final p in m['nuovi_prezzi'] as List? ?? const []) {
      _prezzi[(p as Map)['voce_id'] as int] = '${p['codice']}';
    }
  }

  List<String> _pezzi(String? v) => v == null ? const ['', ''] : [v.substring(0, v.indexOf(':')), v.substring(v.indexOf(':') + 1)];

  Future<void> _calcola() async {
    setState(() {
      _calcolo = true;
      _messaggio = null;
    });
    try {
      final a = _pezzi(_prima), b = _pezzi(_dopo);
      final r = await widget.api.get('${widget.base}/raffronto', query: {'prima_tipo': a[0], 'prima_id': a[1], 'dopo_tipo': b[0], 'dopo_id': b[1], 'ribasso': _ribasso.text.trim()}) as Map<String, dynamic>;
      if (mounted) setState(() => _raffronto = r);
    } catch (e) {
      if (mounted) setState(() => _messaggio = '$e');
    } finally {
      if (mounted) setState(() => _calcolo = false);
    }
  }

  Future<void> _salva() async {
    final piu = _piu.text.trim(), meno = _meno.text.trim(), giorni = _giorni.text.trim(), ribasso = _ribasso.text.trim();
    final nPiu = piu.isEmpty ? null : leggiImporto(piu), nMeno = meno.isEmpty ? null : leggiImporto(meno);
    String? manca;
    if (_tipo == null) manca = 'Scegli il tipo di modifica';
    if (_titolo.text.trim().isEmpty) manca = 'Scrivi un titolo';
    if ((piu.isNotEmpty && nPiu == null) || (meno.isNotEmpty && nMeno == null)) manca = 'Importo non valido: per esempio 12.500,00';
    if ((nPiu ?? 0) < 0 || (nMeno ?? 0) < 0) manca = 'Gli importi si scrivono senza segno: quelli in meno hanno la loro casella';
    if (giorni.isNotEmpty && int.tryParse(giorni) == null) manca = 'I giorni sono un numero intero';
    if (ribasso.isNotEmpty && double.tryParse(ribasso.replaceAll(',', '.')) == null) manca = 'Ribasso non valido: per esempio 12,5';
    if (manca != null) return setState(() => _messaggio = manca);
    final a = _pezzi(_prima), b = _pezzi(_dopo);
    final corpo = {
      'tipo': _tipo, 'titolo': _titolo.text.trim(), 'motivo': _motivo.text.trim(), 'stato': _stato, 'in_piu': nPiu?.toStringAsFixed(2), 'in_meno': nMeno?.toStringAsFixed(2),
      'ribasso': ribasso.isEmpty ? null : ribasso.replaceAll(',', '.'), 'giorni': int.tryParse(giorni), 'prevista_in_gara': _inGara, 'errore_progetto': _errore, ..._date,
      'prima_tipo': _prima == null ? null : a[0], 'prima_id': _prima == null ? null : a[1], 'dopo_tipo': _dopo == null ? null : b[0], 'dopo_id': _dopo == null ? null : b[1],
      'quadro_id': _quadro, 'nuovi_prezzi': [..._prezzi.keys], 'note': _note.text.trim(),
      'atti': [for (final x in _atti) x['tipo'] == 'atto' ? {'tipo': 'atto', 'id': x['id']} : {'tipo': 'file', 'percorso': x['percorso']}],
      if (widget.modificaId != null) 'versione': _versione,
    };
    final fatto = await salvaDallaFinestra(
        context,
        () => widget.modificaId == null ? widget.api.post(widget.base, corpo) : widget.api.put('${widget.base}/modifiche/${widget.modificaId}', corpo),
        (e, inCorso) => setState(() {
              _messaggio = e;
              _inCorso = inCorso;
            }));
    if (fatto && mounted) Navigator.pop(context, true);
  }

  Future<void> _scegliAtti() async {
    final voci = [
      for (final a in (_opzioni['atti'] as List).cast<Map>()) ('atto:${a['id']}', '${a['nome']}', 'Atto scritto in AURA', <String, dynamic>{'tipo': 'atto', 'id': a['id'], 'nome': a['nome']}),
      for (final f in (_opzioni['file'] as List).cast<Map>()) ('file:${f['percorso']}', '${f['nome']}', '${f['percorso']}', <String, dynamic>{'tipo': 'file', 'percorso': f['percorso'], 'nome': f['nome']}),
    ];
    final note = {for (final v in voci) v.$1};
    final scelte = await _spunta('Atti e file da collegare', [for (final v in voci) (v.$1, v.$2, v.$3)], {for (final a in _atti) '${a['tipo']}:${a['id'] ?? a['percorso']}'},
        'Non ci sono atti di AURA né file nelle cartelle Modifiche, Opzioni, Varianti e Proroghe del contratto.');
    if (scelte == null || !mounted) return;
    setState(() => _atti = [
          for (final a in _atti)
            if (!note.contains('${a['tipo']}:${a['id'] ?? a['percorso']}')) a, // non più fra le scelte: non si perde
          for (final v in voci)
            if (scelte.contains(v.$1)) v.$4,
        ]);
  }

  Future<void> _scegliPrezzi() async {
    final voci = (_opzioni['nuovi_prezzi'] as List).cast<Map>();
    final scelte = await _spunta('Nuovi prezzi', [for (final p in voci) ('${p['voce_id']}', '${p['codice']}${p['prezzo'] == null ? '' : ' – ${euro(numero(p['prezzo']))}'}', '${p['descrizione']}')],
        {for (final k in _prezzi.keys) '$k'}, 'Non ci sono nuovi prezzi con l\'analisi: si preparano in Contabilità → Prezzari.');
    if (scelte == null || !mounted) return;
    setState(() {
      for (final p in voci) {
        final id = p['voce_id'] as int;
        scelte.contains('$id') ? _prezzi[id] = '${p['codice']}' : _prezzi.remove(id);
      }
    });
  }

  Future<Set<String>?> _spunta(String titolo, List<(String, String, String)> voci, Set<String> gia, String vuoto) {
    final scelte = {...gia};
    return showDialog<Set<String>>(
      context: context,
      builder: (c) => StatefulBuilder(
        builder: (c, aggiorna) => AlertDialog(
          title: Text(titolo),
          content: SizedBox(
            width: 560,
            child: voci.isEmpty
                ? Text(vuoto)
                : ListView(shrinkWrap: true, children: [
                    for (final (chiave, nome, sotto) in voci)
                      CheckboxListTile(
                        contentPadding: EdgeInsets.zero,
                        controlAffinity: ListTileControlAffinity.leading,
                        value: scelte.contains(chiave),
                        title: Text(nome),
                        subtitle: Text(sotto, maxLines: 2, overflow: TextOverflow.ellipsis),
                        onChanged: (v) => aggiorna(() => v == true ? scelte.add(chiave) : scelte.remove(chiave)),
                      ),
                  ]),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c), child: const Text('Annulla')),
            if (voci.isNotEmpty) FilledButton(onPressed: () => Navigator.pop(c, scelte), child: const Text('Va bene')),
          ],
        ),
      ),
    );
  }

  Widget _tendina<T>(String nome, T? valore, List<(T?, String)> voci, ValueChanged<T?> cambia, {String? aiuto}) => Padding(
        padding: const EdgeInsets.only(top: 12),
        child: DropdownButtonFormField<T>(
          key: ValueKey('$nome-$valore'),
          initialValue: valore,
          isExpanded: true,
          decoration: InputDecoration(labelText: nome, helperText: aiuto, helperMaxLines: 4),
          items: [for (final (v, t) in voci) DropdownMenuItem(value: v, child: Text(t, overflow: TextOverflow.ellipsis))],
          onChanged: cambia,
        ),
      );

  Widget _campo(String nome, TextEditingController c, {int righe = 1, String? aiuto}) => Padding(
        padding: const EdgeInsets.only(top: 12),
        child: TextField(controller: c, minLines: righe, maxLines: righe == 1 ? 1 : 8, decoration: InputDecoration(labelText: nome, helperText: aiuto, helperMaxLines: 4)),
      );

  List<(String?, String)> _computi(String? scelto) {
    final voci = (_opzioni['computi'] as List).cast<Map>();
    return [
      (null, 'Nessuno'),
      for (final c in voci) ('${c['tipo']}:${c['id']}', '${c['nome']} (${c['genere']}${c['totale'] == null ? '' : ', ${euro(numero(c['totale']))}'})'),
      if (scelto != null && !voci.any((c) => '${c['tipo']}:${c['id']}' == scelto)) (scelto, 'Computo non più in Contabilità'),
    ];
  }

  Widget _titoletto(String t) => Padding(padding: const EdgeInsets.only(top: 20), child: Text(t, style: Theme.of(context).textTheme.titleSmall));

  Widget _raffrontoVista() {
    final r = _raffronto!, avvisi = r['avvisi'] as List;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text('Lordo: in più ${euro(numero(r['lordo_piu']))}, in meno ${euro(numero(r['lordo_meno']))}. Voci nuove: ${r['voci_nuove']}.'),
      if (r['in_piu'] != null) Text('Al netto del ribasso: in più ${euro(numero(r['in_piu']))}, in meno ${euro(numero(r['in_meno']))}. La sicurezza non si ribassa.'),
      for (final a in avvisi) Text('$a', style: TextStyle(color: Theme.of(context).colorScheme.error)),
      if (r['in_piu'] != null)
        TextButton.icon(
          onPressed: () => setState(() {
            _piu.text = _it(r['in_piu']);
            _meno.text = _it(r['in_meno']);
          }),
          icon: const Icon(Icons.input),
          label: const Text('Usa questi importi'),
        ),
    ]);
  }

  List<Widget> _corpo() {
    final tipi = (widget.registro['tipi'] as List).cast<Map<String, dynamic>>(), stati = (widget.registro['stati'] as List).cast<Map<String, dynamic>>();
    final tipo = tipi.where((t) => t['codice'] == _tipo).firstOrNull;
    final quadri = (_opzioni['quadri'] as List).cast<Map>();
    return [
      _tendina<String>('Tipo di modifica', _tipo, [for (final t in tipi) ('${t['codice']}', '${t['nome']}')], (v) => setState(() => _tipo = v),
          aiuto: tipo == null ? null : '${tipo['aiuto']} ${tipo['riferimento']}'),
      _campo('Titolo', _titolo),
      _campo('Motivo', _motivo, righe: 3),
      _tendina<String>('Stato', _stato, [for (final s in stati) ('${s['codice']}', '${s['nome']}')], (v) => setState(() => _stato = v ?? _stato)),
      if (_tipo == 'opzione' || _tipo == 'quinto')
        _tendina<bool>('Prevista nei documenti di gara', _inGara, const [(null, 'Da controllare'), (true, 'Sì'), (false, 'No')], (v) => setState(() => _inGara = v)),
      CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        controlAffinity: ListTileControlAffinity.leading,
        value: _errore,
        title: const Text('Nasce da un errore o da un\'omissione del progetto'),
        onChanged: (v) => setState(() => _errore = v == true),
      ),
      _titoletto('Importi, al netto del ribasso e senza IVA'),
      _campo('In più, €', _piu),
      _campo('In meno, €', _meno),
      _titoletto('Raffronto fra due computi'),
      _tendina<String>('Computo prima', _prima, _computi(_prima), (v) => setState(() {
            _prima = v;
            _raffronto = null;
          })),
      _tendina<String>('Computo dopo', _dopo, _computi(_dopo), (v) => setState(() {
            _dopo = v;
            _raffronto = null;
          }), aiuto: 'I computi sono quelli di Contabilità → Computi e SAL, anche in preparazione.'),
      _campo('Ribasso, %', _ribasso, aiuto: 'Scrivi 0 se i prezzi dei computi sono già ribassati.'),
      Align(
        alignment: Alignment.centerLeft,
        child: TextButton.icon(onPressed: _prima == null || _dopo == null || _calcolo ? null : _calcola, icon: const Icon(Icons.compare_arrows), label: const Text('Calcola gli importi')),
      ),
      if (_raffronto != null) _raffrontoVista(),
      _titoletto('Tempi'),
      _campo('Giorni in più', _giorni, aiuto: 'Il termine dei lavori cambia solo con il verbale di proroga.'),
      for (final (campo, nome) in _campiData)
        Wrap(crossAxisAlignment: WrapCrossAlignment.center, spacing: 8, children: [
          Text('$nome: ${formatData(_date[campo])}'),
          TextButton(
            onPressed: () async {
              final d = await scegliData(context, DateTime.tryParse(_date[campo] ?? ''));
              if (d != null && mounted) setState(() => _date[campo] = isoData(d));
            },
            child: Text(_date[campo] == null ? 'Scrivi' : 'Cambia'),
          ),
          if (_date[campo] != null) TextButton(onPressed: () => setState(() => _date[campo] = null), child: const Text('Togli')),
        ]),
      _titoletto('Collegamenti'),
      _tendina<String>('Quadro economico di variante', _quadro, [
        (null, 'Nessuno'),
        for (final q in quadri) ('${q['id']}', '${q['nome']}${q['vigente'] == true ? ' (vigente)' : ''}'),
        if (_quadro != null && !quadri.any((q) => q['id'] == _quadro)) (_quadro, 'Versione non più presente'),
      ], (v) => setState(() => _quadro = v), aiuto: 'La versione «variante» si prepara in Procedimento → Quadro economico.'),
      const SizedBox(height: 8),
      OutlinedButton.icon(onPressed: _scegliPrezzi, icon: const Icon(Icons.price_change_outlined), label: Text('Nuovi prezzi: ${_prezzi.isEmpty ? 'nessuno' : _prezzi.values.join(', ')}')),
      const SizedBox(height: 8),
      OutlinedButton.icon(onPressed: _scegliAtti, icon: const Icon(Icons.attach_file), label: Text('Atti e file: ${_atti.isEmpty ? 'nessuno' : _atti.map((a) => a['nome']).join(', ')}')),
      _campo('Note', _note, righe: 2),
    ];
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<void>(
        future: _pronto,
        builder: (context, s) {
          final pronto = s.connectionState == ConnectionState.done && !s.hasError;
          return AlertDialog(
            title: Text(widget.modificaId == null ? 'Nuova modifica del contratto' : 'Modifica del contratto'),
            insetPadding: const EdgeInsets.all(16),
            content: SizedBox(
              width: 620,
              child: s.hasError
                  ? Column(mainAxisSize: MainAxisSize.min, children: [
                      Text('${s.error}'),
                      TextButton(
                          onPressed: () => setState(() {
                                _pronto = _leggi();
                              }),
                          child: const Text('Riprova')),
                    ])
                  : !pronto
                      ? const SizedBox(height: 120, child: Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso')))
                      : SingleChildScrollView(child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: _corpo())),
            ),
            actions: [
              if (_messaggio != null) Semantics(liveRegion: true, child: Text(_messaggio!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
              TextButton(onPressed: _inCorso ? null : () => Navigator.pop(context, false), child: const Text('Annulla')),
              FilledButton(onPressed: pronto && !_inCorso ? _salva : null, child: const Text('Salva')),
            ],
          );
        },
      );
}
