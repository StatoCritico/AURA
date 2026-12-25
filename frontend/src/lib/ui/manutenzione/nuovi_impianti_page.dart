import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../comuni.dart';
import '../patrimonio/api_patrimonio.dart';
import '../patrimonio/pagina_tabella.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comune_manutenzione.dart';

/// Manutenzione → Nuovi impianti (23/12/2026): a fine lavori si indica l'impianto installato, sostituito o dismesso e AURA
/// elenca gli adempimenti (che cosa, termine, norma) da regole fisse; ognuno si chiude con «fatto» o «non dovuto» (con il
/// motivo) e da ognuno si può creare la riga nel suo registro già precompilata.
class NuoviImpiantiPage extends StatefulWidget {
  const NuoviImpiantiPage({super.key});

  @override
  State<NuoviImpiantiPage> createState() => _NuoviImpiantiPageState();
}

class _NuoviImpiantiPageState extends State<NuoviImpiantiPage> with SingleTickerProviderStateMixin {
  late final _sotto = TabController(length: 2, vsync: this, animationDuration: Duration.zero);

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    const schede = [
      Scheda.testo('Interventi'),
      Scheda.testo('Tutti gli adempimenti', suggerimento: 'Tabella di tutti gli adempimenti, da filtrare, esportare e correggere'),
    ];
    return TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
      Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        BarraSecondaria(schede: schede, controller: _sotto),
        const Expanded(child: NuoviImpiantiElenco()),
      ]),
      PaginaTabella(
        tabella: 'mt_adempimenti',
        schede: schede,
        controllerSchede: _sotto,
        filtriSuperiori: const [FiltroSuperiore('sede_id', 'sedi', 'Sede')],
      ),
    ]);
  }
}

/// Elenco degli interventi con i loro adempimenti: tutti, o quelli di un contratto (scheda del contratto).
class NuoviImpiantiElenco extends StatefulWidget {
  const NuoviImpiantiElenco({super.key, this.contratto});

  /// Contratto fisso: {id, codice, titolo}. null: tutti gli interventi.
  final Map<String, dynamic>? contratto;

  @override
  State<NuoviImpiantiElenco> createState() => _NuoviImpiantiElencoState();
}

class _NuoviImpiantiElencoState extends State<NuoviImpiantiElenco> {
  late final _api = apiDi(context);
  late bool _soloAperti = widget.contratto == null;
  late Future<Map<String, dynamic>> _dati = _leggi();

  Future<Map<String, dynamic>> _leggi({bool tutte = false}) async => await _api.get('$percorsoManutenzione/nuovi-impianti', query: {
        if (widget.contratto != null) 'contratto_id': '${widget.contratto!['id']}',
        if (_soloAperti) 'aperti': '1',
        if (tutte) 'righe': 'tutte',
      }) as Map<String, dynamic>;

  /// Una riga per adempimento.
  static List<List<Object?>> _foglio(List<Map<String, dynamic>> impianti) => [
        for (final i in impianti)
          for (final a in (i['adempimenti'] as List).isEmpty ? const [<String, dynamic>{}] : (i['adempimenti'] as List).cast<Map>())
            [i['etichetta'], i['sede'], (i['contratto'] as Map?)?['codice'], i['data_esercizio'], a['che_cosa'], a['etichetta_materia'], a['norma'],
              a['titolo_registro'], a['stato'], a['termine'], a['fatto_il'], a['motivo']],
      ];

  void _ricarica() => setState(() {
        _dati = _leggi();
      });

  Future<void> _nuovo() async {
    final fatto = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (c) => PointerInterceptor(child: FinestraNuovoImpianto(contratto: widget.contratto)),
    );
    if (fatto == true && mounted) _ricarica();
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _ricarica,
        builder: (context, r) {
          final impianti = (r['impianti'] as List).cast<Map<String, dynamic>>();
          final (aperti, scaduti) = ((r['aperti'] as num).toInt(), (r['scaduti'] as num).toInt());
          final altri = (r['totale'] as num).toInt() - impianti.length;
          return ListView(padding: const EdgeInsets.all(16), children: [
            Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              AzioneModifica(
                child: FilledButton.icon(
                    key: const ValueKey('nuovo-intervento'), onPressed: _nuovo, icon: const Icon(Icons.add), label: const Text('Nuovo intervento')),
              ),
              FilterChip(
                label: const Text('Solo con adempimenti aperti'),
                selected: _soloAperti,
                onSelected: (v) {
                  _soloAperti = v;
                  _ricarica();
                },
              ),
              Text(
                aperti == 0 ? 'Nessun adempimento aperto' : 'Adempimenti aperti: $aperti${scaduti > 0 ? ', di cui $scaduti oltre il termine' : ''}',
                key: const ValueKey('adempimenti-aperti'),
                style: scaduti > 0 ? TextStyle(color: Theme.of(context).colorScheme.error) : null,
              ),
              ScaricaTabella(
                titolo: 'Adempimenti dei nuovi impianti',
                attivo: impianti.isNotEmpty,
                intestazioni: const ['Intervento', 'Sede', 'Contratto', 'In esercizio dal', 'Adempimento', 'Materia', 'Norma', 'Registro', 'Stato',
                    'Termine', 'Fatto il', 'Motivo'], // fmt: skip
                righe: () => _foglio(impianti),
                visibili: altri > 0 ? impianti.length : null,
                tutte: () async => _foglio(((await _leggi(tutte: true))['impianti'] as List).cast<Map<String, dynamic>>()),
              ),
            ]),
            const SizedBox(height: 12),
            if (impianti.isEmpty)
              Text(widget.contratto == null
                  ? 'Nessun intervento${_soloAperti ? ' con adempimenti aperti' : ''}.'
                  : 'Nessun impianto indicato per questo contratto. A fine lavori aggiungi ciò che è stato installato, sostituito o dismesso: '
                      'AURA elenca che cosa denunciare, comunicare o registrare.'),
            for (final i in impianti) _SchedaImpianto(key: ValueKey('impianto-${i['id']}'), dati: i, onCambiato: _ricarica),
            if (altri > 0) Text('Altri $altri interventi più vecchi non mostrati.'),
          ]);
        },
      );
}

/// Nella scheda «Dati» del contratto: quanti adempimenti dei nuovi impianti restano aperti (niente se non ce ne sono).
class AdempimentiDelContratto extends StatefulWidget {
  const AdempimentiDelContratto({super.key, required this.contrattoId, required this.onApri});

  final Object contrattoId;
  final VoidCallback onApri;

  @override
  State<AdempimentiDelContratto> createState() => _AdempimentiDelContrattoState();
}

class _AdempimentiDelContrattoState extends State<AdempimentiDelContratto> {
  int _aperti = 0;
  int _scaduti = 0;

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  Future<void> _leggi() async {
    try {
      final r = await apiDi(context).get('$percorsoManutenzione/nuovi-impianti', query: {'contratto_id': '${widget.contrattoId}'});
      if (!mounted || r is! Map<String, dynamic>) return;
      setState(() {
        _aperti = (r['aperti'] as num?)?.toInt() ?? 0;
        _scaduti = (r['scaduti'] as num?)?.toInt() ?? 0;
      });
    } catch (_) {
      // il contratto si apre lo stesso: il conteggio è solo un promemoria
    }
  }

  @override
  Widget build(BuildContext context) => _aperti == 0
      ? const SizedBox.shrink()
      : ActionChip(
          key: const ValueKey('adempimenti-del-contratto'),
          avatar: Icon(_scaduti > 0 ? Icons.error : Icons.add_task_outlined, size: 18, color: _scaduti > 0 ? Theme.of(context).colorScheme.error : null),
          label: Text('Adempimenti dei nuovi impianti da fare: $_aperti${_scaduti > 0 ? ' ($_scaduti oltre il termine)' : ''}'),
          onPressed: widget.onApri,
        );
}

class _SchedaImpianto extends StatefulWidget {
  const _SchedaImpianto({super.key, required this.dati, required this.onCambiato});

  final Map<String, dynamic> dati;
  final VoidCallback onCambiato;

  @override
  State<_SchedaImpianto> createState() => _SchedaImpiantoState();
}

class _SchedaImpiantoState extends State<_SchedaImpianto> {
  late final _ap = ApiPatrimonio(apiDi(context));
  bool _lavoro = false;

  Future<void> _fai(Future<void> Function() azione) async {
    setState(() => _lavoro = true);
    try {
      await azione();
      if (mounted) widget.onCambiato();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _segna(Map<String, dynamic> a, String stato) async {
    final campi = <String, dynamic>{'stato': stato};
    if (stato != 'da fare') {
      final r = await showDialog<Map<String, String>>(
        context: context,
        builder: (c) => PointerInterceptor(child: _Chiusura(stato: stato, cheCosa: '${a['che_cosa']}')),
      );
      if (r == null) return;
      campi.addAll(r);
    }
    await _fai(() => _ap.modifica('mt_adempimenti', a['id'] as int, campi));
  }

  Future<void> _creaRiga(Map<String, dynamic> a) async {
    final fatto = await showDialog<bool>(
      context: context,
      builder: (c) => PointerInterceptor(child: FinestraRigaRegistro(adempimento: a)),
    );
    if (fatto == true && mounted) widget.onCambiato();
  }

  Future<void> _apri(String tabella, int id, String titolo, String? scheda) async {
    await apriRigaRegistro(context, tabella: tabella, id: id, titolo: titolo, scheda: scheda);
    if (mounted) widget.onCambiato();
  }

  Future<void> _elimina() async {
    if (!await conferma(context, 'Eliminare l\'intervento?', 'Si chiudono anche i suoi adempimenti. Le righe già create nei registri restano.')) return;
    await _fai(() => _ap.elimina('mt_nuovi_impianti', widget.dati['id'] as int));
  }

  Widget _adempimento(Map<String, dynamic> a) {
    final tema = Theme.of(context);
    final stato = '${a['stato']}';
    final aperto = stato == 'da fare';
    final rosso = TextStyle(color: tema.colorScheme.error);
    final azioni = Wrap(spacing: 4, children: [
      if (a['registro'] != null && a['riga_id'] != null)
        TextButton.icon(
          onPressed: () => _apri('${a['registro']}', a['riga_id'] as int, '${a['titolo_registro']}', a['scheda_registro'] as String?),
          icon: const Icon(Icons.open_in_new, size: 18),
          label: const Text('Apri la riga'),
        )
      else if (aperto && a['registro'] != null)
        AzioneModifica(
          child: TextButton.icon(
            onPressed: _lavoro ? null : () => _creaRiga(a),
            icon: const Icon(Icons.playlist_add, size: 18),
            label: Text('Registra in «${a['titolo_registro']}»'),
          ),
        ),
      if (aperto) ...[
        AzioneModifica(
          child: TextButton.icon(
              onPressed: _lavoro ? null : () => _segna(a, 'fatto'), icon: const Icon(Icons.check, size: 18), label: const Text('Fatto')),
        ),
        AzioneModifica(child: TextButton(onPressed: _lavoro ? null : () => _segna(a, 'non dovuto'), child: const Text('Non dovuto'))),
      ] else
        AzioneModifica(child: TextButton(onPressed: _lavoro ? null : () => _segna(a, 'da fare'), child: const Text('Riapri'))),
    ]);
    return ListTile(
      key: ValueKey('adempimento-${a['id']}'),
      contentPadding: EdgeInsets.zero,
      leading: Icon(
        aperto ? (a['scaduto'] == true ? Icons.error : Icons.radio_button_unchecked) : (stato == 'fatto' ? Icons.check_circle : Icons.block),
        color: a['scaduto'] == true ? tema.colorScheme.error : (stato == 'fatto' ? const Color(0xFF2E7D32) : null),
        semanticLabel: a['scaduto'] == true ? 'Oltre il termine' : stato,
      ),
      title: Text('${a['che_cosa']}'),
      subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text.rich(TextSpan(children: [
          TextSpan(text: [
            '${a['etichetta_materia']}',
            if (a['quando'] != null) '${a['quando']}',
            if (a['norma'] != null) '${a['norma']}',
          ].join(' · ')),
          if (aperto && a['termine'] != null)
            TextSpan(text: '\n${a['scaduto'] == true ? 'OLTRE IL TERMINE del' : 'Entro il'} ${formatData(a['termine'])}', style: a['scaduto'] == true ? rosso : null),
          if (stato == 'fatto') TextSpan(text: '\nFatto il ${formatData(a['fatto_il'])}'),
          if (stato == 'non dovuto') TextSpan(text: '\nNon dovuto: ${a['motivo'] ?? ''}'),
          if (aperto && a['note'] != null) TextSpan(text: '\n${a['note']}', style: const TextStyle(fontStyle: FontStyle.italic)),
        ])),
        azioni,
      ]),
    );
  }

  @override
  Widget build(BuildContext context) {
    final d = widget.dati;
    final aperti = (d['aperti'] as num).toInt();
    final contratto = d['contratto'] as Map<String, dynamic>?;
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: ExpansionTile(
        initiallyExpanded: aperti > 0,
        title: Text('${d['etichetta']}'),
        subtitle: Text([
          '${d['sede']}',
          if (contratto != null) 'contratto ${contratto['codice'] ?? contratto['id']}',
          if (d['data_esercizio'] != null) 'in esercizio dal ${formatData(d['data_esercizio'])}',
          aperti == 0 ? 'nessun adempimento aperto' : '$aperti da fare',
        ].join(' · ')),
        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
        expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final a in (d['adempimenti'] as List).cast<Map<String, dynamic>>()) _adempimento(a),
          Wrap(spacing: 8, children: [
            TextButton.icon(
              onPressed: () => _apri('mt_nuovi_impianti', d['id'] as int, 'Intervento', 'manutenzione.nuovi_impianti'),
              icon: const Icon(Icons.edit_outlined, size: 18),
              label: const Text('Dati e documenti dell\'intervento'),
            ),
            AzioneModifica(
              child: TextButton.icon(
                  onPressed: _lavoro ? null : _elimina, icon: const IconaElimina(size: 18), label: const Text('Elimina')),
            ),
          ]),
        ],
      ),
    );
  }
}

/// «Fatto» (con la data) o «non dovuto» (con il motivo, obbligatorio).
class _Chiusura extends StatefulWidget {
  const _Chiusura({required this.stato, required this.cheCosa});

  final String stato;
  final String cheCosa;

  @override
  State<_Chiusura> createState() => _ChiusuraState();
}

class _ChiusuraState extends State<_Chiusura> {
  late final _testo = TextEditingController(text: widget.stato == 'fatto' ? formatData(isoData(DateTime.now())) : '');

  @override
  void dispose() {
    _testo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final fatto = widget.stato == 'fatto';
    final valido = fatto ? CampoData.iso(_testo.text) != null : _testo.text.trim().isNotEmpty;
    return AlertDialog(
      title: Text(fatto ? 'Adempimento fatto' : 'Adempimento non dovuto'),
      content: SizedBox(
        width: 460,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(widget.cheCosa),
          const SizedBox(height: 16),
          if (fatto)
            CampoData(etichetta: 'Fatto il', controllo: _testo, onCambia: () => setState(() {}))
          else
            TextField(
              key: const ValueKey('motivo'),
              controller: _testo,
              autofocus: true,
              maxLength: 400,
              maxLines: 3,
              minLines: 1,
              decoration: const InputDecoration(labelText: 'Motivo *', border: OutlineInputBorder()),
              onChanged: (_) => setState(() {}),
            ),
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(
          onPressed: valido ? () => Navigator.pop(context, {fatto ? 'fatto_il' : 'motivo': fatto ? CampoData.iso(_testo.text)! : _testo.text.trim()}) : null,
          child: const Text('Conferma'),
        ),
      ],
    );
  }
}

/// Nuovo intervento in due passi: i dati dell'impianto, poi gli adempimenti proposti da confermare.
class FinestraNuovoImpianto extends StatefulWidget {
  const FinestraNuovoImpianto({super.key, this.contratto});

  final Map<String, dynamic>? contratto;

  @override
  State<FinestraNuovoImpianto> createState() => _FinestraNuovoImpiantoState();
}

class _FinestraNuovoImpiantoState extends State<FinestraNuovoImpianto> {
  late final _api = apiDi(context);
  Map<String, dynamic>? _opzioni;
  List<(int, String)> _sedi = const [];
  List<Voce> _padiglioni = const [];
  int? _sede;
  int? _padiglione;
  String? _tipo;
  String _operazione = 'installato';
  final Map<String, String> _scelte = {}; // caratteristiche da un elenco: contenuto, fluido
  late Map<String, dynamic>? _contratto = widget.contratto;
  final Map<String, TextEditingController> _testi = {};
  List<Map<String, dynamic>>? _proposta; // secondo passo
  final Map<String, Map<String, String>> _risposte = {}; // regola -> {stato, motivo | fatto_il}
  bool _lavoro = true;
  Object? _errore;

  static const _date = [
    ('data_fine_lavori', 'Fine dei lavori'),
    ('data_conformita', 'Dichiarazione di conformità del'),
    ('data_esercizio', 'Messa in esercizio'),
  ];

  TextEditingController _c(String campo) => _testi.putIfAbsent(campo, TextEditingController.new);

  @override
  void initState() {
    super.initState();
    _inizio();
  }

  @override
  void dispose() {
    for (final c in _testi.values) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _inizio() => _fai(() async {
        final o = await _api.get('$percorsoManutenzione/nuovi-impianti/opzioni') as Map<String, dynamic>;
        final sedi = await ApiPatrimonio(_api).voci('sedi');
        _opzioni = o;
        _sedi = [for (final s in sedi) (s.id, s.etichetta)];
      });

  Future<void> _fai(Future<void> Function() azione) async {
    if (mounted) {
      setState(() {
        _lavoro = true;
        _errore = null;
      });
    }
    try {
      await azione();
    } catch (e) {
      _errore = e;
    }
    if (mounted) setState(() => _lavoro = false);
  }

  Future<void> _scegliSede(int? id) => _fai(() async {
        _sede = id;
        _padiglione = null;
        _padiglioni = id == null ? const [] : await ApiPatrimonio(_api).voci('padiglioni', filtri: {'sede_id': '$id'});
      });

  List<String> get _campi => _tipo == null
      ? const []
      : ((_opzioni!['tipi'] as List).cast<Map<String, dynamic>>().firstWhere((t) => t['chiave'] == _tipo)['campi'] as List).cast<String>();

  /// Le voci fra cui scegliere una caratteristica (vuoto: si scrive).
  List<String> _opzioniDi(String campo) => ((((_opzioni?['campi'] as Map?)?[campo] as Map?)?['opzioni'] as List?) ?? const []).cast<String>();

  Map<String, dynamic> get _valori => {
        'sede_id': _sede,
        if (_padiglione != null) 'padiglione_id': _padiglione,
        if (_contratto != null) 'contratto_id': _contratto!['id'],
        'tipo': _tipo,
        'operazione': _operazione,
        for (final k in ['descrizione', 'ubicazione', 'codice_impianto', for (final d in _date) d.$1])
          if (_c(k).text.trim().isNotEmpty) k: _c(k).text.trim(),
        for (final k in _campi)
          if (_opzioniDi(k).isNotEmpty) ...{if (_scelte[k] != null) k: _scelte[k]} else if (_c(k).text.trim().isNotEmpty) k: _c(k).text.trim(),
      };

  Future<void> _proponi() => _fai(() async {
        final r = await _api.post('$percorsoManutenzione/nuovi-impianti/proposta', _valori) as Map<String, dynamic>;
        _proposta = (r['adempimenti'] as List).cast<Map<String, dynamic>>();
        _risposte.removeWhere((k, _) => !_proposta!.any((a) => a['regola'] == k));
      });

  Future<void> _salva() async {
    await _fai(() => _api.post('$percorsoManutenzione/nuovi-impianti', {
          ..._valori,
          'adempimenti': [for (final e in _risposte.entries) {'regola': e.key, ...e.value}],
        }));
    if (_errore == null && mounted) Navigator.pop(context, true);
  }

  Future<void> _scegliContratto() async {
    final c = await showDialog<Map<String, dynamic>>(context: context, builder: (c) => PointerInterceptor(child: const _SceltaContratto()));
    if (c != null && mounted) setState(() => _contratto = c);
  }

  Widget _testo(String campo, String etichetta, {String? aiuto, double larghezza = 312, bool numero = false}) => SizedBox(
        width: larghezza,
        child: TextField(
          key: ValueKey('campo-$campo'),
          controller: _c(campo),
          keyboardType: numero ? const TextInputType.numberWithOptions(decimal: true) : null,
          decoration: InputDecoration(labelText: etichetta, helperText: aiuto, helperMaxLines: 4, border: const OutlineInputBorder(), isDense: true),
        ),
      );

  Widget _dati() {
    final tipi = (_opzioni!['tipi'] as List).cast<Map<String, dynamic>>();
    final campi = _opzioni!['campi'] as Map<String, dynamic>;
    InputDecoration deco(String t) => InputDecoration(labelText: t, border: const OutlineInputBorder(), isDense: true);
    return Wrap(spacing: 12, runSpacing: 14, children: [
      const SizedBox(width: double.infinity, height: 2),
      SceltaSede(sedi: _sedi, scelta: _sede, onScelta: _scegliSede, larghezza: 636, attiva: !_lavoro),
      if (_padiglioni.isNotEmpty)
        SizedBox(
          width: 636,
          child: DropdownButtonFormField<int?>(
            key: ValueKey('padiglione-$_sede'),
            initialValue: _padiglione,
            isExpanded: true,
            decoration: deco('Padiglione (facoltativo)'),
            items: [
              const DropdownMenuItem<int?>(value: null, child: Text('—')),
              for (final p in _padiglioni) DropdownMenuItem<int?>(value: p.id, child: Text(p.etichetta)),
            ],
            onChanged: (v) => setState(() => _padiglione = v),
          ),
        ),
      SizedBox(
        width: 412,
        child: DropdownButtonFormField<String>(
          key: const ValueKey('campo-tipo'),
          initialValue: _tipo,
          isExpanded: true,
          decoration: deco('Tipo di impianto *'),
          items: [for (final t in tipi) DropdownMenuItem(value: '${t['chiave']}', child: Text('${t['etichetta']}'))],
          onChanged: (v) => setState(() => _tipo = v),
        ),
      ),
      SizedBox(
        width: 212,
        child: DropdownButtonFormField<String>(
          initialValue: _operazione,
          isExpanded: true,
          decoration: deco('Intervento'),
          items: [for (final o in (_opzioni!['operazioni'] as List)) DropdownMenuItem(value: '$o', child: Text('$o'))],
          onChanged: (v) => setState(() => _operazione = v ?? _operazione),
        ),
      ),
      _testo('descrizione', 'Descrizione', aiuto: 'Marca, modello, matricola'),
      _testo('ubicazione', 'Ubicazione', aiuto: 'Piano, locale tecnico'),
      for (final (k, e) in _date)
        CampoData(etichetta: k == 'data_esercizio' && _operazione == 'dismesso' ? 'Cessazione dell\'esercizio' : e, controllo: _c(k), larghezza: 204),
      for (final k in _campi)
        if (_opzioniDi(k).isNotEmpty)
          SizedBox(
            width: 312,
            child: DropdownButtonFormField<String>(
              key: ValueKey('campo-$k'),
              initialValue: _scelte[k],
              isExpanded: true,
              decoration: deco('${(campi[k] as Map)['etichetta']}'),
              items: [for (final o in _opzioniDi(k)) DropdownMenuItem(value: o, child: Text(o, overflow: TextOverflow.ellipsis))],
              onChanged: (v) => setState(() => v == null ? _scelte.remove(k) : _scelte[k] = v),
            ),
          )
        else
          _testo(k, '${(campi[k] as Map)['etichetta']}', aiuto: (campi[k] as Map)['aiuto'] as String?, numero: true),
      _testo('codice_impianto', 'Codice impianto', aiuto: 'Nel gestionale tecnico dell\'ente'),
      SizedBox(
        width: 636,
        child: Row(children: [
          Expanded(child: Text(_contratto == null ? 'Contratto: non indicato' : 'Contratto: ${_contratto!['codice'] ?? _contratto!['id']} – ${_contratto!['titolo'] ?? ''}')),
          if (widget.contratto == null) TextButton(onPressed: _scegliContratto, child: const Text('Scegli…')),
          if (widget.contratto == null && _contratto != null)
            IconButton(tooltip: 'Togli il contratto', onPressed: () => setState(() => _contratto = null), icon: const Icon(Icons.close, size: 18)),
        ]),
      ),
    ]);
  }

  Widget _conferma() {
    final tema = Theme.of(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text(_proposta!.isEmpty
          ? 'Nessun adempimento previsto dalle regole per questo impianto. L\'intervento si può salvare lo stesso.'
          : 'Adempimenti previsti. Restano «da fare» finché non li segni; per «non dovuto» serve il motivo.'),
      for (final a in _proposta!)
        Padding(
          key: ValueKey('proposta-${a['regola']}'),
          padding: const EdgeInsets.only(top: 12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('${a['che_cosa']}', style: tema.textTheme.bodyLarge),
            Text(
              ['${a['etichetta_materia']}', '${a['quando']}', if (a['termine'] != null) 'entro il ${formatData(a['termine'])}', '${a['norma']}'].join(' · '),
              style: tema.textTheme.bodySmall,
            ),
            if (a['valutare'] != null) Text('Da valutare: ${a['valutare']}', style: tema.textTheme.bodySmall?.copyWith(fontStyle: FontStyle.italic)),
            const SizedBox(height: 4),
            Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              SegmentedButton<String>(
                showSelectedIcon: false,
                segments: const [
                  ButtonSegment(value: 'da fare', label: Text('Da fare')),
                  ButtonSegment(value: 'fatto', label: Text('Fatto')),
                  ButtonSegment(value: 'non dovuto', label: Text('Non dovuto')),
                ],
                selected: {_risposte['${a['regola']}']?['stato'] ?? 'da fare'},
                onSelectionChanged: (s) => setState(() {
                  final k = '${a['regola']}';
                  s.first == 'da fare' ? _risposte.remove(k) : _risposte[k] = {'stato': s.first};
                }),
              ),
              if (_risposte['${a['regola']}']?['stato'] == 'non dovuto')
                SizedBox(
                  width: 300,
                  child: TextField(
                    key: ValueKey('motivo-${a['regola']}'),
                    decoration: const InputDecoration(labelText: 'Motivo *', isDense: true, border: OutlineInputBorder()),
                    onChanged: (v) => setState(() => _risposte['${a['regola']}']!['motivo'] = v.trim()),
                  ),
                ),
            ]),
          ]),
        ),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final secondo = _proposta != null;
    final senzaMotivo = _risposte.values.any((r) => r['stato'] == 'non dovuto' && (r['motivo'] ?? '').isEmpty);
    return AlertDialog(
      title: Text(secondo ? 'Adempimenti da aprire' : 'Nuovo intervento'),
      content: SizedBox(
        width: 660,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (_lavoro) const LinearProgressIndicator(semanticsLabel: 'Operazione in corso'),
            if (_errore != null)
              Semantics(liveRegion: true, child: Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error))),
            if (_opzioni != null) secondo ? _conferma() : _dati(),
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Annulla')),
        if (secondo) TextButton(onPressed: _lavoro ? null : () => setState(() => _proposta = null), child: const Text('Indietro')),
        FilledButton(
          onPressed: _lavoro || _sede == null || _tipo == null || (secondo && senzaMotivo) ? null : (secondo ? _salva : _proponi),
          child: Text(secondo ? 'Salva' : 'Prepara gli adempimenti'),
        ),
      ],
    );
  }
}

/// Ricerca del contratto che ha eseguito l'intervento.
class _SceltaContratto extends StatefulWidget {
  const _SceltaContratto();

  @override
  State<_SceltaContratto> createState() => _SceltaContrattoState();
}

class _SceltaContrattoState extends State<_SceltaContratto> {
  late Future<List<Map<String, dynamic>>> _voci = _cerca('');

  Future<List<Map<String, dynamic>>> _cerca(String q) async {
    final r = await apiDi(context).get('$percorsoManutenzione/nuovi-impianti/contratti', query: {'q': q}) as Map<String, dynamic>;
    return (r['contratti'] as List).cast<Map<String, dynamic>>();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Contratto'),
        content: SizedBox(
          width: 560,
          height: 420,
          child: Column(children: [
            TextField(
              autofocus: true,
              decoration: const InputDecoration(prefixIcon: Icon(Icons.search), hintText: 'Codice o parole del titolo, poi Invio'),
              onSubmitted: (v) => setState(() {
                _voci = _cerca(v.trim());
              }),
            ),
            Expanded(
              child: Caricamento<List<Map<String, dynamic>>>(
                future: _voci,
                builder: (context, voci) => voci.isEmpty
                    ? const Center(child: Text('Nessun contratto'))
                    : ListView(children: [
                        for (final c in voci)
                          ListTile(
                            dense: true,
                            title: Text('${c['codice'] ?? c['id']}'),
                            subtitle: Text('${c['titolo'] ?? ''}'),
                            onTap: () => Navigator.pop(context, c),
                          ),
                      ]),
              ),
            ),
          ]),
        ),
        actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla'))],
      );
}

/// Riga del registro precompilata con i dati dell'impianto: si completano i campi obbligatori e si crea, oppure si collega
/// una riga che c'è già nella stessa sede.
class FinestraRigaRegistro extends StatefulWidget {
  const FinestraRigaRegistro({super.key, required this.adempimento});

  final Map<String, dynamic> adempimento;

  @override
  State<FinestraRigaRegistro> createState() => _FinestraRigaRegistroState();
}

class _FinestraRigaRegistroState extends State<FinestraRigaRegistro> {
  late final _api = apiDi(context);
  late final String _via = '$percorsoManutenzione/nuovi-impianti/adempimenti/${widget.adempimento['id']}/riga';
  Map<String, dynamic>? _dati;
  final Map<String, TextEditingController> _testi = {};
  final Map<String, Object?> _scelte = {};
  int? _esistente;
  bool _lavoro = false;
  Object? _errore;

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  @override
  void dispose() {
    for (final c in _testi.values) {
      c.dispose();
    }
    super.dispose();
  }

  List<Map<String, dynamic>> get _colonne => ((_dati?['colonne'] as List?) ?? const []).cast<Map<String, dynamic>>();

  Future<void> _leggi() async {
    try {
      final r = await _api.get(_via) as Map<String, dynamic>;
      if (!mounted) return;
      final valori = r['valori'] as Map<String, dynamic>;
      setState(() {
        _dati = r;
        for (final c in _colonne) {
          final v = valori[c['campo']];
          if (c['tipo'] == 'scelta' || c['tipo'] == 'booleano') {
            _scelte['${c['campo']}'] = v;
          } else if (c['tipo'] != 'rif') {
            _testi['${c['campo']}'] = TextEditingController(
                text: v == null ? '' : c['tipo'] == 'data' ? formatData(v) : v is double ? '$v'.replaceAll('.', ',') : '$v');
          }
        }
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _salva() async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      await _api.post(
          _via,
          _esistente != null
              ? {'riga_id': _esistente}
              : {'campi': {for (final e in _testi.entries) e.key: e.value.text.trim(), ..._scelte}});
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = e;
          _lavoro = false;
        });
      }
    }
  }

  Widget _campo(Map<String, dynamic> c) {
    final k = '${c['campo']}';
    final etichetta = '${c['etichetta']}${c['obbligatoria'] == true ? ' *' : ''}';
    final deco = InputDecoration(
        labelText: etichetta, helperText: c['aiuto'] as String?, helperMaxLines: 4, border: const OutlineInputBorder(), isDense: true);
    switch (c['tipo']) {
      case 'rif': // sede e padiglione vengono dall'intervento
        final nome = (_dati!['riferimenti'] as Map<String, dynamic>)[k];
        return SizedBox(width: 612, child: Text(nome == null ? '$etichetta: da indicare nella scheda del registro' : '${c['etichetta']}: $nome'));
      case 'data':
        return CampoData(etichetta: etichetta, controllo: _testi[k]!, larghezza: 300);
      case 'scelta' || 'booleano':
        final voci = c['tipo'] == 'booleano'
            ? const <(Object, String)>[(true, 'sì'), (false, 'no')]
            : [for (final o in (c['opzioni'] as List)) (o as Object, '$o')];
        return SizedBox(
          width: 300,
          child: DropdownButtonFormField<Object>(
            key: ValueKey('riga-$k'),
            initialValue: _scelte[k],
            isExpanded: true,
            decoration: deco,
            items: [for (final (v, t) in voci) DropdownMenuItem(value: v, child: Text(t, overflow: TextOverflow.ellipsis))],
            onChanged: (v) => setState(() => _scelte[k] = v),
          ),
        );
      default:
        return SizedBox(width: 300, child: TextField(key: ValueKey('riga-$k'), controller: _testi[k], decoration: deco));
    }
  }

  @override
  Widget build(BuildContext context) {
    final esistenti = ((_dati?['esistenti'] as List?) ?? const []).cast<Map<String, dynamic>>();
    return AlertDialog(
      title: Text('Registra${_dati == null ? '' : ' in «${_dati!['registro']}»'}'),
      content: SizedBox(
        width: 640,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
            if ((_dati == null && _errore == null) || _lavoro) const LinearProgressIndicator(semanticsLabel: 'Operazione in corso'),
            if (_dati != null) ...[
              if (esistenti.isNotEmpty) ...[
                const Text('Nella sede ci sono già righe in questo registro: se l\'impianto è fra queste, collegalo invece di crearlo.'),
                const SizedBox(height: 10),
                DropdownButtonFormField<int?>(
                  key: const ValueKey('riga-esistente'),
                  initialValue: _esistente,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Riga del registro', border: OutlineInputBorder(), isDense: true),
                  items: [
                    const DropdownMenuItem<int?>(value: null, child: Text('Crea una riga nuova')),
                    for (final e in esistenti) DropdownMenuItem<int?>(value: e['id'] as int, child: Text('${e['etichetta']}', overflow: TextOverflow.ellipsis)),
                  ],
                  onChanged: (v) => setState(() => _esistente = v),
                ),
                const SizedBox(height: 14),
              ],
              if (_esistente == null) Wrap(spacing: 12, runSpacing: 14, children: [for (final c in _colonne) _campo(c)]),
              const SizedBox(height: 10),
              Text('L\'adempimento resta «da fare»: segnalo «fatto» quando la denuncia o la verifica è fatta.', style: Theme.of(context).textTheme.bodySmall),
            ],
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Annulla')),
        FilledButton(onPressed: _dati == null || _lavoro ? null : _salva, child: Text(_esistente == null ? 'Crea la riga' : 'Collega la riga')),
      ],
    );
  }
}
