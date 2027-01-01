import 'package:flutter/material.dart';

import '../../../util/download.dart';
import '../../comuni.dart';
import '../../permessi.dart';
import '../../scarica_tabella.dart';
import '../procedimento_api.dart' show Avvisi, euro;
import 'documenti_comune.dart';

const baseSicurezza = '/api/v1/esecuzione/sicurezza';

/// Procedimento → Esecuzione → Sicurezza di cantiere: che cosa serve per legge, notifica preliminare, imprese e loro documenti, PSC e verbali.
/// Solo imprese: nessun dato dei singoli lavoratori.
class SicurezzaEsecuzione extends StatefulWidget {
  const SicurezzaEsecuzione({super.key, required this.contrattoId});

  final String contrattoId;

  @override
  State<SicurezzaEsecuzione> createState() => _SicurezzaEsecuzioneState();
}

class _SicurezzaEsecuzioneState extends State<SicurezzaEsecuzione> {
  late Future<Riga> _dati = _leggi();

  String get _base => '$baseSicurezza/${widget.contrattoId}';

  Future<Riga> _leggi() async => await apiDi(context).get(_base) as Riga;

  void _ricarica() {
    if (!mounted) return;
    setState(() {
      _dati = _leggi();
    });
  }

  Future<void> _finestra(Widget w) async {
    final fatto = await showDialog<bool>(context: context, builder: (_) => w);
    if (fatto == true) _ricarica();
  }

  Future<void> _elimina(Riga i) async {
    if (!await conferma(context, 'Togliere l\'impresa?', '«${i['nome']}» esce dal cantiere. Se ha solo finito i lavori, scrivi invece la data di fine: resta nello storico.') || !mounted) {
      return;
    }
    try {
      await apiDi(context).delete('$_base/imprese/${i['id']}');
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => Caricamento<Riga>(
        future: _dati,
        riprova: _ricarica,
        builder: (context, d) {
          final modificabile = d['modificabile'] == true;
          return ListView(padding: const EdgeInsets.all(12), children: [
            if ((d['avvisi'] as List).isNotEmpty) Padding(padding: const EdgeInsets.only(bottom: 12), child: Avvisi(d['avvisi'] as List)),
            _regole(d, modificabile),
            _imprese(d, modificabile),
            _documenti(d, modificabile),
            _notifica(d),
          ]);
        },
      );

  static const _esiti = {'si': ('Sì', Icons.priority_high), 'no': ('No', Icons.remove_circle_outline), 'non_verificabile': ('Non verificabile: manca un dato', Icons.help_outline)};

  Widget _regole(Riga d, bool modificabile) {
    final tema = Theme.of(context);
    final k = d['cantiere'] as Map;
    return Sezione(
      titolo: 'Che cosa serve',
      azioni: [
        ScaricaTabella.mappe(titolo: 'Obblighi di sicurezza', elenco: righeDi(d['regole']), compatto: true, colonne: {
          'Domanda': 'domanda', 'Esito': (Map r) => _esiti[r['esito']]?.$1, 'Motivo': 'motivo', 'Riferimento': 'riferimento',
        }),
        if (modificabile)
          AzioneModifica(
            child: FilledButton.tonal(onPressed: () => _finestra(FinestraCantiere(indirizzo: '$_base/cantiere', dati: d)), child: const Text('Dati del cantiere')),
          ),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text([
          'Imprese previste: ${k['imprese_previste'] ?? 'da scrivere'}',
          'lavoratori autonomi: ${k['autonomi_previsti'] ?? 'da scrivere'}',
          'uomini-giorno: ${k['uomini_giorno'] ?? 'da scrivere'}',
        ].join(' · ')),
        for (final r in righeDi(d['regole']))
          Padding(
            key: Key('regola-${r['chiave']}'),
            padding: const EdgeInsets.only(top: 8),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, spacing: 8, children: [
              Icon(_esiti[r['esito']]?.$2,
                  size: 20, color: switch (r['esito']) { 'si' => tema.colorScheme.primary, 'no' => tema.colorScheme.outline, _ => tema.colorScheme.tertiary }),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('${r['domanda']} ${_esiti[r['esito']]?.$1}', style: tema.textTheme.titleSmall),
                  Text('${r['motivo']}. ${r['riferimento']}', style: tema.textTheme.bodySmall),
                ]),
              ),
            ]),
          ),
      ]),
    );
  }

  Widget _imprese(Riga d, bool modificabile) {
    final imprese = righeDi(d['imprese']), candidati = righeDi(d['candidati']);
    final daSistemare = (d['riepilogo'] as Map)['da_sistemare'];
    return Sezione(
      titolo: 'Imprese nel cantiere${imprese.isEmpty ? '' : ' (${imprese.length})'}',
      azioni: [
        ScaricaTabella.mappe(titolo: 'Imprese del cantiere', elenco: imprese, compatto: true, colonne: {
          'Impresa': 'nome',
          'Partita IVA': 'codice',
          'Ruolo': 'ruolo_nome',
          'Lavorazioni': 'lavorazioni',
          'Dal': 'inizio',
          'Al': 'fine',
          'Patente': (Map i) => ((i['controllo'] as Map)['patente'] as Map)['testo'],
          'Scadenza del DURC': (Map i) => _durc(i),
          'Problemi': (Map i) => ((i['controllo'] as Map)['problemi'] as List).join('; '),
          'Avvisi': (Map i) => ((i['controllo'] as Map)['avvisi'] as List).join('; '),
        }),
        if (modificabile)
          AzioneModifica(child: FilledButton.tonalIcon(onPressed: () => _finestra(FinestraImpresa(base: _base, dati: d)), icon: const Icon(Icons.add), label: const Text('Aggiungi impresa'))),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (imprese.isEmpty) const Text('Nessuna impresa registrata. Aggiungi l\'affidataria e poi subappaltatrici e lavoratori autonomi: AURA controlla POS, idoneità, DURC e patente a crediti.'),
        if (imprese.isNotEmpty) Text(daSistemare == 0 ? 'Tutte le imprese presenti hanno i documenti richiesti.' : 'Da sistemare: $daSistemare'),
        if (modificabile)
          for (final c in candidati)
            Align(
              alignment: Alignment.centerLeft,
              child: AzioneModifica(
                child: TextButton.icon(
                  onPressed: () => _finestra(FinestraImpresa(base: _base, dati: d, proposta: c)),
                  icon: const Icon(Icons.add_business_outlined),
                  label: Text('Aggiungi ${c['nome']}, dal contratto'),
                ),
              ),
            ),
        for (final i in imprese) _impresa(d, i, modificabile),
      ]),
    );
  }

  static Object? _durc(Map i) => [for (final x in righeDi((i['controllo'] as Map)['documenti'])) if (x['tipo'] == 'durc') x['scadenza']].firstOrNull;

  Widget _impresa(Riga d, Riga i, bool modificabile) {
    final tema = Theme.of(context);
    final c = i['controllo'] as Map, patente = c['patente'] as Map;
    final tipi = vociDi(d['tipi_impresa']);
    return Card(
      key: Key('impresa-${i['id']}'),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(child: Text('${i['nome']}', style: tema.textTheme.titleSmall)),
            if (modificabile)
              AzioneModifica(
                child: PopupMenuButton<String>(
                  tooltip: 'Azioni su ${i['nome']}',
                  onSelected: (v) => switch (v) {
                    'modifica' => _finestra(FinestraImpresa(base: _base, dati: d, impresa: i)),
                    'documento' => _finestra(FinestraDocumento(
                        tipi: tipi,
                        indirizzo: '$_base/imprese/${i['id']}/documenti',
                        avviso: '${d['avviso_persone']}',
                        aiutoScadenza: 'DURC: se la lasci vuota si contano ${d['giorni_durc']} giorni dalla data')),
                    _ => _elimina(i),
                  },
                  itemBuilder: (_) => const [
                    PopupMenuItem(value: 'documento', child: Text('Aggiungi un documento')),
                    PopupMenuItem(value: 'modifica', child: Text('Modifica dati e patente a crediti')),
                    PopupMenuItem(value: 'elimina', child: Text('Togli dal cantiere')),
                  ],
                ),
              ),
          ]),
          Text([
            '${i['ruolo_nome']}',
            if (i['in_cantiere'] != true) 'non lavora in cantiere',
            if (i['lavorazioni'] != null) '${i['lavorazioni']}',
            if (i['inizio'] != null) 'dal ${formatData(i['inizio'])}',
            if (i['fine'] != null) 'al ${formatData(i['fine'])}',
          ].join(' · '), style: tema.textTheme.bodySmall),
          if (c['presente'] != true) const Text('Ha finito: i documenti non si controllano più.'),
          if (patente['stato'] == 'ok' || patente['stato'] == 'non_serve') Text('${patente['testo']}'),
          Problemi(c['problemi'] as List, c['avvisi'] as List),
          ElencoDocumenti(
            titolo: 'Documenti di ${i['nome']}',
            documenti: righeDi(i['documenti']),
            tipi: tipi,
            base: '$_base/documenti',
            modificabile: modificabile,
            ricarica: _ricarica,
            esitiPos: vociDi(d['esiti_pos']),
            scadenze: c['presente'] == true,
          ),
        ]),
      ),
    );
  }

  Widget _documenti(Riga d, bool modificabile) {
    final documenti = righeDi(d['documenti']);
    return Sezione(
      titolo: 'PSC e verbali di coordinamento',
      azioni: [
        if (modificabile)
          AzioneModifica(
            child: FilledButton.tonalIcon(
              onPressed: () => _finestra(FinestraDocumento(tipi: vociDi(d['tipi_cantiere']), indirizzo: '$_base/documenti', avviso: '${d['avviso_persone']}', conTesto: true)),
              icon: const Icon(Icons.add),
              label: const Text('Aggiungi'),
            ),
          ),
      ],
      child: documenti.isEmpty
          ? const Text('Nessun documento. Carica qui il PSC, i suoi aggiornamenti e i verbali del coordinatore, oppure scrivi il verbale in AURA.')
          : ElencoDocumenti(
              titolo: 'Documenti del cantiere',
              documenti: documenti,
              tipi: vociDi(d['tipi_cantiere']),
              base: '$_base/documenti',
              modificabile: modificabile,
              ricarica: _ricarica,
              conStampa: true),
    );
  }

  static String _valore(Object? v, int numero) => v == null
      ? ''
      : numero == 13
          ? euro(num.tryParse('$v') ?? v)
          : numero == 8
              ? formatData(v)
              : '$v';

  Widget _notifica(Riga d) {
    final tema = Theme.of(context);
    final n = d['notifica'] as Map, inviata = (d['cantiere'] as Map)['notifica_inviata_il'];
    final campi = righeDi(n['campi']);
    return Sezione(
      titolo: 'Notifica preliminare',
      azioni: [
        for (final (formato, nome) in const [('xlsx', 'Excel da completare'), ('pdf', 'PDF')])
          AzioneModifica(
            child: TextButton.icon(
              onPressed: () => salvaFile(apiDi(context), '$_base/notifica', 'Notifica preliminare.$formato', query: {'formato': formato}),
              icon: const Icon(Icons.download),
              label: Text(nome),
            ),
          ),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(inviata == null
            ? 'Non risulta inviata. AURA prepara il documento; l\'invio si fa fuori da AURA, poi si scrive la data in «Dati del cantiere».'
            : 'Inviata il ${formatData(inviata)}.'),
        for (final c in campi)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text.rich(TextSpan(children: [
              TextSpan(text: '${c['numero']}. ${c['nome']}: ', style: tema.textTheme.bodySmall),
              TextSpan(
                  text: c['manca'] == true ? 'manca' : c['numero'] == 1 ? 'quella dell\'invio' : _valore(c['valore'], c['numero'] as int),
                  style: c['manca'] == true ? TextStyle(color: tema.colorScheme.error) : null),
            ])),
          ),
        ScaricaTabella.mappe(titolo: 'Notifica preliminare', elenco: campi, compatto: true, colonne: {
          'N.': 'numero', 'Contenuto': 'nome', 'Dato': (Map c) => _valore(c['valore'], c['numero'] as int), 'Manca': (Map c) => c['manca'] == true ? 'Sì' : 'No',
        }),
      ]),
    );
  }
}

/// Dati del cantiere per le regole e per la notifica. Un campo vuoto prende il dato del contratto.
class FinestraCantiere extends StatefulWidget {
  const FinestraCantiere({super.key, required this.indirizzo, required this.dati});

  final String indirizzo;
  final Riga dati;

  @override
  State<FinestraCantiere> createState() => _FinestraCantiereState();
}

class _FinestraCantiereState extends State<FinestraCantiere> {
  static const _soggetti = {'committente': 'Committente', 'responsabile': 'Responsabile dei lavori', 'csp': 'Coordinatore per la progettazione (CSP)', 'cse': 'Coordinatore per l\'esecuzione (CSE)'};
  static const _numeri = ['imprese_previste', 'autonomi_previsti', 'uomini_giorno', 'lavoratori_max', 'durata_giorni'];

  late final Map _k = widget.dati['cantiere'] as Map;
  late final Map _valori = (widget.dati['notifica'] as Map)['valori'] as Map;
  late final Set<Object?> _presi = {...((widget.dati['notifica'] as Map)['da_contratto'] as List)};
  late final Map<String, TextEditingController> _c = {
    for (final n in [..._numeri, 'indirizzo', 'natura_opera']) n: TextEditingController(text: '${_k[n] ?? ''}'),
    for (final s in _soggetti.keys)
      for (final x in const ['nome', 'indirizzo']) '$s.$x': TextEditingController(text: '${((_k['soggetti'] as Map?)?[s] as Map?)?[x] ?? ''}'),
  };
  late String? _inizio = _k['inizio'] as String?, _inviata = _k['notifica_inviata_il'] as String?;

  /// Che cosa vale se il campo resta vuoto.
  String? _aiuto(String campo) {
    if (!_presi.contains(campo)) return null;
    final v = _valori[campo];
    return 'Se vuoto, dal contratto: ${v is Map ? v['nome'] : campo == 'inizio' ? formatData(v) : v}';
  }

  Future<void> _salva() async {
    int? numero(String campo) {
      final t = _c[campo]!.text.trim();
      if (t.isEmpty) return null;
      final n = int.tryParse(t);
      if (n == null) throw 'Scrivi un numero intero, senza punti: «$t»';
      return n;
    }

    await apiDi(context).put(widget.indirizzo, {
      'versione': _k['versione'],
      for (final n in _numeri) n: numero(n),
      'indirizzo': testoO(_c['indirizzo']!),
      'natura_opera': testoO(_c['natura_opera']!),
      'inizio': _inizio,
      'soggetti': {for (final s in _soggetti.keys) s: {'nome': testoO(_c['$s.nome']!), 'indirizzo': testoO(_c['$s.indirizzo']!)}},
      'notifica_inviata_il': _inviata,
    });
  }

  @override
  Widget build(BuildContext context) => LiberaAllaFine(
        [..._c.values],
        child: FinestraModulo(titolo: 'Dati del cantiere', salva: _salva, campi: [
          CampoTesto('Imprese esecutrici previste', _c['imprese_previste']!, numero: true, aiuto: 'Anche non presenti insieme. Senza i lavoratori autonomi'),
          CampoTesto('Lavoratori autonomi previsti', _c['autonomi_previsti']!, numero: true),
          CampoTesto('Uomini-giorno presunti', _c['uomini_giorno']!, numero: true, aiuto: 'Somma delle giornate di lavoro di tutti'),
          CampoTesto('Massimo di lavoratori insieme in cantiere', _c['lavoratori_max']!, numero: true),
          CampoTesto('Indirizzo del cantiere', _c['indirizzo']!, massimo: 300),
          CampoTesto('Natura dell\'opera', _c['natura_opera']!, massimo: 500, righe: 2, aiuto: _aiuto('natura_opera')),
          CampoData('Inizio presunto', _inizio, (v) => setState(() => _inizio = v), aiuto: _aiuto('inizio')),
          CampoTesto('Durata presunta in giorni', _c['durata_giorni']!, numero: true, aiuto: _aiuto('durata_giorni')),
          for (final s in _soggetti.entries) ...[
            CampoTesto(s.value, _c['${s.key}.nome']!, massimo: 200, aiuto: _aiuto(s.key)),
            CampoTesto('Indirizzo: ${s.value}', _c['${s.key}.indirizzo']!, massimo: 300),
          ],
          Text('I codici fiscali delle persone non si conservano in AURA: si scrivono nel documento.', style: Theme.of(context).textTheme.bodySmall),
          CampoData('Notifica inviata il', _inviata, (v) => setState(() => _inviata = v), aiuto: 'L\'ultima inviata, aggiornamenti compresi'),
        ]),
      );
}

/// Un'impresa del cantiere: ruolo, periodo e patente a crediti. Nuova: si cerca nell'archivio degli operatori.
class FinestraImpresa extends StatefulWidget {
  const FinestraImpresa({super.key, required this.base, required this.dati, this.impresa, this.proposta});

  final String base;
  final Riga dati;
  final Riga? impresa, proposta;

  @override
  State<FinestraImpresa> createState() => _FinestraImpresaState();
}

class _FinestraImpresaState extends State<FinestraImpresa> {
  late final Riga _i = widget.impresa ?? const {};
  late int? _operatore = widget.proposta?['operatore_id'] as int?;
  late String? _nomeOperatore = widget.proposta?['nome'] as String?;
  late String _ruolo = '${_i['ruolo'] ?? widget.proposta?['ruolo'] ?? 'subappaltatrice'}';
  late bool _inCantiere = _i['in_cantiere'] != false;
  late String? _inizio = _i['inizio'] as String?, _fine = _i['fine'] as String?, _controllo = _i['patente_controllo_il'] as String?;
  late String? _stato = _i['patente_stato'] as String?, _esenzione = _i['patente_esenzione'] as String?;
  late final _lavorazioni = _c('lavorazioni'), _numero = _c('patente_numero'), _punti = _c('patente_punteggio'), _note = _c('note'), _cerca = TextEditingController();
  List<Riga>? _trovati;

  TextEditingController _c(String campo) => TextEditingController(text: '${_i[campo] ?? ''}');

  Future<void> _cercaOperatori() async {
    try {
      final r = await apiDi(context).get('${widget.base}/operatori', query: {'q': _cerca.text.trim()}) as Riga;
      if (mounted) setState(() => _trovati = righeDi(r['operatori']));
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _salva() async {
    final punti = _punti.text.trim();
    if (_esenzione == null && punti.isNotEmpty && int.tryParse(punti) == null) throw 'I crediti sono un numero intero';
    final corpo = {
      'ruolo': _ruolo,
      'in_cantiere': _ruolo != 'affidataria' || _inCantiere,
      'lavorazioni': testoO(_lavorazioni),
      'inizio': _inizio,
      'fine': _fine,
      'patente_numero': _esenzione == null ? testoO(_numero) : null,
      'patente_punteggio': _esenzione == null ? int.tryParse(punti) : null,
      'patente_stato': _esenzione == null ? _stato : null,
      'patente_controllo_il': _controllo,
      'patente_esenzione': _esenzione,
      'note': testoO(_note),
    };
    final api = apiDi(context);
    widget.impresa == null
        ? await api.post('${widget.base}/imprese', {...corpo, 'operatore_id': _operatore})
        : await api.put('${widget.base}/imprese/${_i['id']}', {...corpo, 'versione': _i['versione']});
  }

  DropdownButtonFormField<String?> _scelta(String etichetta, String? valore, String vuoto, Map<String, String> voci, ValueChanged<String?> cambia) =>
      DropdownButtonFormField<String?>(
        initialValue: valore,
        isExpanded: true,
        decoration: InputDecoration(labelText: etichetta),
        items: [
          DropdownMenuItem(value: null, child: Text(vuoto, overflow: TextOverflow.ellipsis)),
          for (final v in voci.entries) DropdownMenuItem(value: v.key, child: Text(v.value, overflow: TextOverflow.ellipsis)),
        ],
        onChanged: cambia,
      );

  @override
  Widget build(BuildContext context) {
    final nuova = widget.impresa == null;
    return LiberaAllaFine(
      [_lavorazioni, _numero, _punti, _note, _cerca],
      child: FinestraModulo(
        titolo: nuova ? 'Aggiungi un\'impresa' : '${_i['nome']}',
        pronto: !nuova || _operatore != null,
        salva: _salva,
        campi: [
          if (nuova && _operatore == null) ...[
            TextField(
              controller: _cerca,
              onSubmitted: (_) => _cercaOperatori(),
              decoration: InputDecoration(
                  labelText: 'Nome o partita IVA', suffixIcon: IconButton(tooltip: 'Cerca', icon: const Icon(Icons.search), onPressed: _cercaOperatori)),
            ),
            if (_trovati?.isEmpty ?? false) const Text('Nessuna impresa trovata: aggiungila prima in Contratti → Operatori economici.'),
            for (final o in _trovati ?? const <Riga>[])
              Align(
                alignment: Alignment.centerLeft,
                child: TextButton(
                  onPressed: () => setState(() {
                    _operatore = o['id'] as int;
                    _nomeOperatore = '${o['nome']}';
                  }),
                  child: Text([o['nome'], o['codice'], o['localita']].nonNulls.join(', ')),
                ),
              ),
          ],
          if (nuova && _operatore != null)
            Wrap(crossAxisAlignment: WrapCrossAlignment.center, spacing: 8, children: [
              Text('$_nomeOperatore', style: Theme.of(context).textTheme.titleSmall),
              TextButton(onPressed: () => setState(() => _operatore = null), child: const Text('Cambia')),
            ]),
          DropdownButtonFormField<String>(
            initialValue: _ruolo,
            isExpanded: true,
            decoration: const InputDecoration(labelText: 'Ruolo'),
            items: [for (final r in vociDi(widget.dati['ruoli']).entries) DropdownMenuItem(value: r.key, child: Text(r.value, overflow: TextOverflow.ellipsis))],
            onChanged: (v) => setState(() => _ruolo = v ?? _ruolo),
          ),
          if (_ruolo == 'affidataria')
            CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              value: _inCantiere,
              onChanged: (v) => setState(() => _inCantiere = v ?? true),
              title: const Text('Lavora anche in cantiere'),
              subtitle: const Text('Togli il segno se affida tutto ad altri'),
            ),
          CampoTesto('Che cosa fa', _lavorazioni, massimo: 500),
          CampoData('In cantiere dal', _inizio, (v) => setState(() => _inizio = v)),
          CampoData('Ha finito il', _fine, (v) => setState(() => _fine = v), aiuto: 'Dopo questa data i suoi documenti non si controllano più'),
          _scelta('Patente a crediti', _esenzione, 'Ha la patente, o si deve controllare', vociDi(widget.dati['esenzioni']), (v) => setState(() => _esenzione = v)),
          if (_esenzione == null) ...[
            CampoTesto('Numero della patente', _numero, massimo: 60),
            CampoTesto('Crediti', _punti, numero: true, aiuto: 'Con meno di ${widget.dati['crediti_minimi']} crediti non si lavora in cantiere'),
            _scelta('Stato della patente', _stato, 'Non indicato', vociDi(widget.dati['stati_patente']), (v) => setState(() => _stato = v)),
          ],
          CampoData('Controllata il', _controllo, (v) => setState(() => _controllo = v), aiuto: 'AURA non si collega al portale dell\'Ispettorato: il controllo lo fai tu'),
          CampoTesto('Note', _note, righe: 3, massimo: 5000),
        ],
      ),
    );
  }
}
