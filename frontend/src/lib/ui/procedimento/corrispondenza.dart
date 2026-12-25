import 'dart:async';

import 'package:flutter/material.dart';

import '../../util/download.dart';
import '../comuni.dart';
import '../scarica_tabella.dart';
import '../permessi.dart';
import 'procedimento_api.dart';

/// Procedimento → Corrispondenza: gli scambi in ingresso e in uscita in ordine di data, ricostruiti dalle cartelle e dal
/// protocollo. Un clic sulla riga apre il documento. Senza contratto mostra quella di tutti i contratti visibili.
class CorrispondenzaProcedimento extends StatefulWidget {
  const CorrispondenzaProcedimento({super.key, this.contrattoId});

  final String? contrattoId;

  @override
  State<CorrispondenzaProcedimento> createState() => _CorrispondenzaProcedimentoState();
}

class _CorrispondenzaProcedimentoState extends State<CorrispondenzaProcedimento> {
  Map<String, dynamic>? _dati;
  Object? _errore;
  String _verso = '', _testo = '';
  DateTime? _dal, _al;
  bool _daVerificare = false, _escluse = false;
  int _lettura = 0;
  Timer? _attesa, _giro;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _attesa?.cancel();
    _giro?.cancel();
    super.dispose();
  }

  static String _iso(DateTime d) => d.toIso8601String().substring(0, 10);

  Map<String, String> get _filtri => {
        'contratto_id': ?widget.contrattoId,
        if (_verso.isNotEmpty) 'verso': _verso,
        if (_testo.trim().isNotEmpty) 'testo': _testo.trim(),
        if (_dal != null) 'dal': _iso(_dal!),
        if (_al != null) 'al': _iso(_al!),
        if (_daVerificare) 'da_verificare': '1',
        if (_escluse) 'escluse': '1',
      };

  Future<void> _carica() async {
    final n = ++_lettura;
    try {
      final d = await apiDi(context).get(ProcedimentoApi.corrispondenza, query: _filtri) as Map<String, dynamic>;
      if (!mounted || n != _lettura) return;
      setState(() {
        _dati = d;
        _errore = null;
      });
      _giro?.cancel();
      if (d['in_corso'] == true) _giro = Timer(const Duration(seconds: 15), _carica);
    } catch (e) {
      if (mounted && n == _lettura) setState(() => _errore = e);
    }
  }

  void _filtra(VoidCallback cambia) {
    setState(cambia);
    _carica();
  }

  Future<void> _aggiorna() async {
    try {
      await apiDi(context).post('${ProcedimentoApi.corrispondenza}/aggiorna');
      if (mounted) mostraMessaggio(context, 'Ricostruzione chiesta: parte entro un minuto');
      await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _correggi(Map<String, dynamic> r) async {
    final fatto = await showDialog<bool>(context: context, builder: (_) => CorreggiLettera(riga: r));
    if (fatto == true) await _carica();
  }

  Future<void> _daCollegare() async {
    final fatto = await showDialog<bool>(context: context, builder: (_) => DaCollegare(contrattoId: widget.contrattoId!));
    if (fatto == true) await _carica();
  }

  Widget _periodo(String nome, DateTime? valore, ValueChanged<DateTime?> imposta) => InputChip(
        label: Text(valore == null ? nome : '$nome ${formatData(_iso(valore))}'),
        avatar: const Icon(Icons.event_outlined, size: 18),
        onPressed: () async {
          final d = await scegliData(context, valore);
          if (d != null && mounted) _filtra(() => imposta(d));
        },
        onDeleted: valore == null ? null : () => _filtra(() => imposta(null)),
        deleteButtonTooltipMessage: 'Togli il filtro',
      );

  @override
  Widget build(BuildContext context) {
    final d = _dati;
    if (d == null) {
      return Center(child: _errore == null ? const CircularProgressIndicator(semanticsLabel: 'Caricamento in corso') : Text('$_errore'));
    }
    final righe = (d['righe'] as List).cast<Map<String, dynamic>>();
    final conteggi = d['conteggi'] as Map<String, dynamic>;
    final perId = {for (final r in righe) r['id']: r};
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Avvisi([
        ?_errore,
        if (d['senza_contratti'] == true) 'Non segui nessun contratto: la corrispondenza la vedono Admin, Amministrativi, il RUP e il suo assistente.',
        if (d['limitato'] == true) 'Sono mostrate solo le più recenti: scegli un contratto o restringi i filtri.',
        if (d['in_corso'] == true) 'Ricostruzione in corso: l\'elenco si aggiorna da solo.',
        if (d['protocollo_attivo'] != true) 'Il protocollo non è collegato: date e numeri vengono solo dai documenti nelle cartelle.',
      ]),
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
        child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          for (final (v, nome, n) in [
            ('', 'Tutta', righe.length),
            ('E', 'Ingresso', conteggi['E']),
            ('U', 'Uscita', conteggi['U']),
            ('I', 'Interna', conteggi['I']),
          ])
            ChoiceChip(
              label: Text(_verso.isEmpty || _verso == v ? '$nome ($n)' : nome),
              selected: _verso == v,
              onSelected: (_) => _filtra(() => _verso = v),
            ),
          SizedBox(
            width: 240,
            child: TextField(
              decoration: const InputDecoration(labelText: 'Cerca oggetto, mittente, protocollo', isDense: true),
              onChanged: (t) {
                _testo = t;
                _attesa?.cancel();
                _attesa = Timer(const Duration(milliseconds: 400), _carica);
              },
            ),
          ),
          _periodo('Dal', _dal, (v) => _dal = v),
          _periodo('Al', _al, (v) => _al = v),
          FilterChip(
            label: Text('Da verificare (${d['da_verificare']})'),
            tooltip: 'Verso o data incerti',
            selected: _daVerificare,
            onSelected: (v) => _filtra(() => _daVerificare = v),
          ),
          FilterChip(label: const Text('Escluse'), selected: _escluse, onSelected: (v) => _filtra(() => _escluse = v)),
          AzioneModifica(
            child: OutlinedButton.icon(
                onPressed: d['in_corso'] == true ? null : _aggiorna, icon: const Icon(Icons.sync), label: const Text('Aggiorna ora')),
          ),
          if (widget.contrattoId != null && d['protocollo_attivo'] == true)
            OutlinedButton.icon(onPressed: _daCollegare, icon: const Icon(Icons.add_link), label: const Text('Da collegare')),
          ScaricaTabella.mappe(titolo: 'Corrispondenza', elenco: righe, colonne: {
            'Data': 'data_testo', 'Verso': (r) => versoDi(r['verso']).$1, 'Protocollo': 'protocollo', 'Contratto': 'contratto',
            'Mittente o destinatario': 'corrispondente', 'Oggetto': 'oggetto', 'In risposta a': (r) => perId[r['in_risposta_a']]?['protocollo'],
          }),
          // l'elenco mostra solo le più recenti: il CSV del server le ha tutte
          if (d['limitato'] == true) AzioneModifica(
            child: OutlinedButton.icon(
              onPressed: () => salvaFile(apiDi(context), ProcedimentoApi.corrispondenza, 'corrispondenza.csv', query: {..._filtri, 'formato': 'csv'}),
              icon: const Icon(Icons.download),
              label: const Text('CSV completo'),
            ),
          ),
        ]),
      ),
      Expanded(
        child: righe.isEmpty
            ? const Center(child: Padding(padding: EdgeInsets.all(24), child: Text('Nessuna corrispondenza trovata')))
            : LayoutBuilder(builder: (context, v) {
                final stretta = v.maxWidth < 900;
                return Column(children: [
                  if (!stretta) _Testata(conContratto: widget.contrattoId == null),
                  Expanded(
                    child: ListView.separated(
                      itemCount: righe.length,
                      separatorBuilder: (_, _) => const Divider(height: 1),
                      itemBuilder: (context, i) => _Riga(
                        riga: righe[i],
                        origine: perId[righe[i]['in_risposta_a']],
                        stretta: stretta,
                        conContratto: widget.contrattoId == null,
                        correggi: () => _correggi(righe[i]),
                      ),
                    ),
                  ),
                ]);
              }),
      ),
    ]);
  }
}

const _larghezze = (data: 96.0, verso: 116.0, protocollo: 120.0, contratto: 150.0, corrispondente: 210.0, risposta: 130.0, azioni: 48.0);

class _Testata extends StatelessWidget {
  const _Testata({required this.conContratto});

  final bool conContratto;

  @override
  Widget build(BuildContext context) => Container(
        color: Theme.of(context).colorScheme.surfaceContainerHigh,
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        child: DefaultTextStyle.merge(
          style: Theme.of(context).textTheme.labelLarge,
          child: Row(children: [
            SizedBox(width: _larghezze.data, child: const Text('Data')),
            SizedBox(width: _larghezze.verso, child: const Text('Verso')),
            SizedBox(width: _larghezze.protocollo, child: const Text('Protocollo')),
            if (conContratto) SizedBox(width: _larghezze.contratto, child: const Text('Contratto')),
            SizedBox(width: _larghezze.corrispondente, child: const Text('Mittente o destinatario')),
            const Expanded(child: Text('Oggetto')),
            SizedBox(width: _larghezze.risposta, child: const Text('In risposta a')),
            SizedBox(width: _larghezze.azioni),
          ]),
        ),
      );
}

class _Riga extends StatelessWidget {
  const _Riga({required this.riga, required this.origine, required this.stretta, required this.conContratto, required this.correggi});

  final Map<String, dynamic> riga;
  final Map<String, dynamic>? origine;
  final bool stretta;
  final bool conContratto;
  final VoidCallback correggi;

  @override
  Widget build(BuildContext context) {
    final r = riga;
    final tema = Theme.of(context);
    final (nome, icona) = versoDi(r['verso']);
    final colore = coloreVerso(context, r['verso']);
    final documenti = r['documenti'] as List;
    final oggetto = '${r['oggetto'] ?? (documenti.isEmpty ? 'Senza oggetto' : documenti.first['nome'])}';
    final (testoEsito, iconaEsito) = switch (r['esito_protocollo']) {
      'TROVATO' => ('Trovata nel protocollo', Icons.verified_outlined),
      'NON_TROVATO' => ('Numero non trovato nel protocollo', Icons.search_off),
      'DIVERSO' => ('Il protocollo ha dati diversi: controllare il numero', Icons.warning_amber),
      _ => ('', null),
    };
    final risposta = origine == null ? null : '${origine!['protocollo'] ?? origine!['data_testo'] ?? 'lettera senza data'}';
    final verso = Row(mainAxisSize: MainAxisSize.min, children: [
      Icon(icona, size: 18, color: colore),
      const SizedBox(width: 4),
      Flexible(child: Text(nome, style: TextStyle(color: colore), overflow: TextOverflow.ellipsis)),
    ]);
    final azione = AzioneModifica(
      child: IconButton(onPressed: correggi, icon: const Icon(Icons.edit_outlined), tooltip: 'Correggi, annota o escludi'),
    );
    final segni = [
      if (r['da_verificare'] == true) const Tooltip(message: 'Verso o data da verificare', child: Icon(Icons.help_outline, size: 16)),
      if (iconaEsito != null) Tooltip(message: testoEsito, child: Icon(iconaEsito, size: 16)),
      if (r['riservato'] == true) const Tooltip(message: 'Riservata', child: Icon(Icons.lock_outline, size: 16)),
      if (documenti.isEmpty) const Tooltip(message: 'Senza file in cartella', child: Icon(Icons.link_off, size: 16)),
    ];
    final nota = r['nota'] == null ? null : Text('Nota: ${r['nota']}', style: tema.textTheme.bodySmall);
    return InkWell(
      key: Key('lettera-${r['id']}'),
      onTap: () => apriLettera(context, r),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
        child: stretta
            ? Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Wrap(spacing: 10, crossAxisAlignment: WrapCrossAlignment.center, children: [
                      Text('${r['data_testo'] ?? 'senza data'}', style: tema.textTheme.labelLarge),
                      verso,
                      if (r['protocollo'] != null) Text('prot. ${r['protocollo']}'),
                      ...segni,
                    ]),
                    Text(oggetto, maxLines: 2, overflow: TextOverflow.ellipsis),
                    Text([
                      if (r['corrispondente'] != null) '${r['corrispondente']}',
                      if (risposta != null) 'risponde a $risposta',
                      if (conContratto) '${r['contratto']}',
                    ].join(' · '), style: tema.textTheme.bodySmall, maxLines: 2, overflow: TextOverflow.ellipsis),
                    ?nota,
                  ]),
                ),
                azione,
              ])
            : Row(children: [
                SizedBox(width: _larghezze.data, child: Text('${r['data_testo'] ?? 'senza data'}')),
                SizedBox(width: _larghezze.verso, child: verso),
                SizedBox(width: _larghezze.protocollo, child: Text('${r['protocollo'] ?? '—'}', overflow: TextOverflow.ellipsis)),
                if (conContratto)
                  SizedBox(
                      width: _larghezze.contratto,
                      child: Tooltip(message: '${r['contratto']}', child: Text('${r['contratto']}', overflow: TextOverflow.ellipsis))),
                SizedBox(
                    width: _larghezze.corrispondente,
                    child: Padding(padding: const EdgeInsets.only(right: 8), child: Text('${r['corrispondente'] ?? '—'}', overflow: TextOverflow.ellipsis))),
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Row(children: [
                      Flexible(child: Text(oggetto, maxLines: 2, overflow: TextOverflow.ellipsis)),
                      for (final s in segni) Padding(padding: const EdgeInsets.only(left: 6), child: s),
                    ]),
                    ?nota,
                  ]),
                ),
                SizedBox(width: _larghezze.risposta, child: Text(risposta ?? '', overflow: TextOverflow.ellipsis)),
                SizedBox(width: _larghezze.azioni, child: azione),
              ]),
      ),
    );
  }
}

/// Correzioni a mano: restano anche quando AURA rilegge i documenti.
class CorreggiLettera extends StatefulWidget {
  const CorreggiLettera({super.key, required this.riga});

  final Map<String, dynamic> riga;

  @override
  State<CorreggiLettera> createState() => _CorreggiLetteraState();
}

class _CorreggiLetteraState extends State<CorreggiLettera> {
  late final Map<String, dynamic> _r = widget.riga;
  late final _oggetto = TextEditingController(text: '${_r['oggetto'] ?? ''}');
  late final _chi = TextEditingController(text: '${_r['corrispondente'] ?? ''}');
  late final _numero = TextEditingController(text: '${_r['numero'] ?? ''}');
  late final _anno = TextEditingController(text: '${_r['anno'] ?? ''}');
  late final _nota = TextEditingController(text: '${_r['nota'] ?? ''}');
  late String? _verso = _r['verso'] as String?;
  late String? _data = _r['data'] as String?;
  bool _occupato = false;

  @override
  void dispose() {
    for (final c in [_oggetto, _chi, _numero, _anno, _nota]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _manda(Map<String, dynamic> dati) async {
    setState(() => _occupato = true);
    try {
      await apiDi(context).put('${ProcedimentoApi.corrispondenza}/${_r['id']}', dati);
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        setState(() => _occupato = false);
        mostraErrore(context, e);
      }
    }
  }

  /// Solo i campi cambiati: gli altri restano quelli ricavati dai documenti.
  void _salva() {
    String? t(TextEditingController c) => c.text.trim().isEmpty ? null : c.text.trim();
    final nuovi = <String, dynamic>{
      'verso': _verso,
      'data': _data,
      'oggetto': t(_oggetto),
      'corrispondente': t(_chi),
      'numero': int.tryParse(_numero.text.trim()),
      'anno': int.tryParse(_anno.text.trim()),
      'nota': t(_nota),
    };
    final cambiati = {for (final e in nuovi.entries) if (e.value != _r[e.key]) e.key: e.value};
    cambiati.isEmpty ? Navigator.pop(context) : _manda(cambiati);
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Correggi la corrispondenza'),
        content: SizedBox(
          width: 520,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
              SegmentedButton<String>(
                emptySelectionAllowed: true,
                segments: [for (final v in versi.entries) ButtonSegment(value: v.key, label: Text(v.value.$1), icon: Icon(v.value.$2))],
                selected: {?_verso},
                onSelectionChanged: (s) => setState(() => _verso = s.firstOrNull ?? _verso),
              ),
              TextButton.icon(
                onPressed: () async {
                  final d = await scegliData(context, DateTime.tryParse(_data ?? ''));
                  if (d != null && mounted) setState(() => _data = d.toIso8601String().substring(0, 10));
                },
                icon: const Icon(Icons.event_outlined),
                label: Text('Data: ${formatData(_data)}'),
              ),
              Row(children: [
                Expanded(child: TextField(controller: _numero, keyboardType: TextInputType.number, decoration: const InputDecoration(labelText: 'Numero di protocollo'))),
                const SizedBox(width: 8),
                SizedBox(width: 100, child: TextField(controller: _anno, keyboardType: TextInputType.number, decoration: const InputDecoration(labelText: 'Anno'))),
              ]),
              TextField(controller: _oggetto, maxLines: 3, minLines: 1, decoration: const InputDecoration(labelText: 'Oggetto')),
              TextField(controller: _chi, decoration: const InputDecoration(labelText: 'Mittente o destinatario')),
              TextField(controller: _nota, maxLines: 3, minLines: 1, maxLength: 1000, decoration: const InputDecoration(labelText: 'Nota')),
              Wrap(spacing: 8, children: [
                TextButton(
                  onPressed: _occupato ? null : () => _manda({'esclusa': _r['esclusa'] != true}),
                  child: Text(_r['esclusa'] == true ? 'Rimetti nell\'elenco' : 'Non è corrispondenza'),
                ),
                if ((_r['corretta'] as List? ?? const []).isNotEmpty)
                  TextButton(onPressed: _occupato ? null : () => _manda({'ripristina': true}), child: const Text('Torna ai dati ricavati')),
              ]),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: _occupato ? null : _salva, child: const Text('Salva')),
        ],
      );
}

/// Registrazioni di protocollo con l'operatore del contratto che non sono in nessun contratto.
class DaCollegare extends StatefulWidget {
  const DaCollegare({super.key, required this.contrattoId});

  final String contrattoId;

  @override
  State<DaCollegare> createState() => _DaCollegareState();
}

class _DaCollegareState extends State<DaCollegare> {
  late final Future<Map<String, dynamic>> _dati = apiDi(context)
      .get('${ProcedimentoApi.corrispondenza}/da-collegare', query: {'contratto_id': widget.contrattoId})
      .then((v) => v as Map<String, dynamic>);
  final Set<int> _scelte = {};
  bool _occupato = false;

  Future<void> _collega() async {
    setState(() => _occupato = true);
    try {
      await apiDi(context).post('${ProcedimentoApi.corrispondenza}/collega', {'contratto_id': widget.contrattoId, 'registrazioni': _scelte.toList()});
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        setState(() => _occupato = false);
        mostraErrore(context, e);
      }
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Registrazioni da collegare'),
        content: SizedBox(
          width: 720,
          height: 520,
          child: Caricamento<Map<String, dynamic>>(
            future: _dati,
            builder: (context, d) {
              final righe = (d['righe'] as List).cast<Map<String, dynamic>>();
              return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('Protocollo con ${d['operatore'] ?? 'l\'operatore del contratto'}, non ancora in un contratto. '
                    'Lo stesso operatore può avere altri contratti: scegli solo ciò che riguarda questo.'),
                if (d['partita_iva'] != true) const Text('L\'operatore non ha la partita IVA: la ricerca automatica non può trovarlo.'),
                const SizedBox(height: 8),
                Expanded(
                  child: righe.isEmpty
                      ? const Center(child: Text('Nessuna registrazione da collegare'))
                      : ListView(children: [
                          for (final r in righe)
                            CheckboxListTile(
                              value: _scelte.contains(r['id']),
                              onChanged: soloConsultazione(context) ? null : (v) => setState(() => v! ? _scelte.add(r['id'] as int) : _scelte.remove(r['id'])),
                              secondary: Icon(versoDi(r['verso']).$2, semanticLabel: versoDi(r['verso']).$1),
                              title: Text('${r['oggetto'] ?? 'Senza oggetto'}'),
                              subtitle: Text('${formatData(r['data'])} · prot. ${r['protocollo']}'),
                            ),
                        ]),
                ),
              ]);
            },
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: _scelte.isEmpty || _occupato ? null : _collega, child: Text('Collega (${_scelte.length})')),
        ],
      );
}
