import 'package:flutter/material.dart';

import '../../util/download.dart';
import '../comune/tabella_lettura.dart' show TabellaLettura;
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comuni_bim.dart';
import 'informativa_stato.dart';

const statiCapitolato = {'bozza': 'Bozza', 'approvato': 'Approvato', 'superato': 'Superato'};

/// BIM → Gestione informativa → Capitolato: versioni, sezioni da modificare, tabella dei livelli, IDS allegato, Word.
class CapitolatoInformativa extends StatefulWidget {
  const CapitolatoInformativa({super.key, required this.stato});

  final StatoInformativa stato;

  @override
  State<CapitolatoInformativa> createState() => _CapitolatoInformativaState();
}

class _CapitolatoInformativaState extends State<CapitolatoInformativa> with AutomaticKeepAliveClientMixin {
  static const _righeAlla = 100;

  Riga? _c;
  Object? _errore;
  bool _occupato = false;
  int _mostrate = _righeAlla;
  final _cerca = TextEditingController();

  @override
  bool get wantKeepAlive => true;

  StatoInformativa get _stato => widget.stato;
  List<Riga> get _versioni => elencoDi(_stato.aperto?['capitolati']);
  bool get _bozza => _c?['stato'] == 'bozza';
  String get _indirizzo => '$percorsoInformativa/capitolati/${_c!['id']}';

  @override
  void initState() {
    super.initState();
    if (_versioni.isNotEmpty) _leggi('${_versioni.first['id']}');
  }

  @override
  void dispose() {
    _cerca.dispose();
    super.dispose();
  }

  Future<void> _leggi(String id) async {
    try {
      final c = oggettoDi(await _stato.api.get('$percorsoInformativa/capitolati/$id'));
      if (mounted) {
        setState(() {
          _c = c;
          _errore = null;
          _mostrate = _righeAlla;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  /// Un salvataggio alla volta: la revisione cresce a ogni risposta.
  Future<bool> _fai(Future<Object?> Function() lavoro, {bool versioni = false}) async {
    if (_occupato) return false;
    setState(() => _occupato = true);
    final ok = await tenta(context, () async {
      final c = oggettoDi(await lavoro());
      if (mounted) setState(() => _c = c);
      if (versioni) await _stato.rileggi();
      _stato.capitolatoCambiato();
    });
    if (mounted) setState(() => _occupato = false);
    return ok;
  }

  /// La modifica fatta in una finestra: l'errore resta lì, con il testo scritto.
  Future<void> _salva(Riga dati) async {
    final c = oggettoDi(await _stato.api.patch(_indirizzo, {'revisione': _c!['revisione'], ...dati}));
    if (mounted) setState(() => _c = c);
    _stato.capitolatoCambiato();
  }

  Future<void> _nuova({bool copia = false}) =>
      _fai(() => _stato.api.post('$percorsoInformativa/${_stato.id}/capitolati', {if (copia) 'da': _c!['id']}), versioni: true);

  Future<void> _approva() async {
    if (!await conferma(context, 'Approvare la versione ${_c!['numero']}?',
        'Dopo non si può più cambiare: per una modifica si crea una versione nuova. È un registro interno, non una firma digitale. La versione approvata prima diventa «superata».')) {
      return;
    }
    await _fai(() => _stato.api.post('$_indirizzo/stato', {'revisione': _c!['revisione'], 'stato': 'approvato'}), versioni: true);
  }

  Future<void> _elimina() async {
    if (!await conferma(context, 'Eliminare la bozza versione ${_c!['numero']}?', 'I testi scritti in questa versione si perdono.') || !mounted) return;
    await tenta(context, () async {
      await _stato.api.delete(_indirizzo);
      await _stato.rileggi();
      _stato.capitolatoCambiato();
      if (!mounted) return;
      setState(() => _c = null);
      if (_versioni.isNotEmpty) await _leggi('${_versioni.first['id']}');
    });
  }

  // --- sezioni ---

  Future<void> _sezione([Riga? s]) async {
    final titolo = TextEditingController(text: testoDi(s?['titolo']));
    final riferimento = TextEditingController(text: testoDi(s?['riferimento']));
    final testo = TextEditingController(text: testoDi(s?['testo']));
    var risposta = s == null || s['risposta'] == true;
    await apriModulo(
      context,
      titolo: s == null ? 'Nuova sezione' : 'Modifica la sezione',
      larghezza: 760,
      contenuto: (context, aggiorna) => LiberaAllaFine([titolo, riferimento, testo],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(key: const ValueKey('sezione-titolo'), controller: titolo, decoration: const InputDecoration(labelText: 'Titolo', isDense: true)),
            const SizedBox(height: 12),
            TextField(controller: riferimento, decoration: const InputDecoration(labelText: 'Riferimento', isDense: true)),
            const SizedBox(height: 12),
            TextField(
              key: const ValueKey('sezione-testo'),
              controller: testo,
              minLines: 10,
              maxLines: 24,
              decoration: const InputDecoration(
                  labelText: 'Testo', alignLabelWithHint: true, helperMaxLines: 3,
                  helperText: 'Una riga che comincia con «- » diventa una voce di elenco. Sostituisci le parti fra [parentesi quadre]: finché ci sono, il capitolato non si approva.'),
            ),
            SwitchListTile(
                contentPadding: EdgeInsets.zero, title: const Text('I concorrenti rispondono a questa sezione nell\'offerta'), value: risposta, onChanged: (v) => aggiorna(() => risposta = v)),
          ])),
      salva: () async {
        final nuova = {'codice': s?['codice'], 'titolo': titolo.text.trim(), 'riferimento': riferimento.text.trim(), 'risposta': risposta, 'testo': testo.text.trim()};
        if (titolo.text.trim().isEmpty) throw 'Scrivi il titolo.';
        final tutte = elencoDi(_c!['sezioni']);
        await _salva({
          'sezioni': s == null ? [...tutte, nuova] : [for (final x in tutte) x['codice'] == s['codice'] ? nuova : x],
        });
      },
    );
  }

  Future<void> _sposta(int da, int a) async {
    final tutte = elencoDi(_c!['sezioni']);
    tutte.insert(a, tutte.removeAt(da));
    await _fai(() => _stato.api.patch(_indirizzo, {'revisione': _c!['revisione'], 'sezioni': tutte}));
  }

  Future<void> _togliSezione(Riga s) async {
    if (!await conferma(context, 'Togliere la sezione «${s['titolo']}»?', 'Il testo si perde.')) return;
    await _fai(() => _stato.api.patch(_indirizzo, {
          'revisione': _c!['revisione'],
          'sezioni': [for (final x in elencoDi(_c!['sezioni'])) if (x['codice'] != s['codice']) x],
        }));
  }

  // --- livelli ---

  Future<void> _riga(Riga r) async {
    final informazioni = TextEditingController(text: testoDi(r['informazioni']));
    final documenti = TextEditingController(text: testoDi(r['documentazione']));
    final fasi = _stato.vocabolario('fasi'), scala = _stato.vocabolario('geometria');
    final nuova = {...r};
    await apriModulo(
      context,
      titolo: '${testoDi(r['classe'])} (${testoDi(r['codice'])})',
      contenuto: (context, aggiorna) => LiberaAllaFine([informazioni, documenti],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('Quanto deve essere definita la geometria'),
            for (final f in fasi.entries)
              Padding(
                padding: const EdgeInsets.only(top: 12),
                child: SceltaBim(etichetta: f.value, valore: '${nuova[f.key]}', voci: scala, onCambia: (v) => aggiorna(() => nuova[f.key] = v)),
              ),
            const SizedBox(height: 16),
            TextField(controller: informazioni, minLines: 2, maxLines: 8, decoration: const InputDecoration(labelText: 'Informazioni obbligatorie', alignLabelWithHint: true)),
            const SizedBox(height: 12),
            SceltaBim(etichetta: 'Informazioni dalla fase', valore: '${nuova['informazioni_da']}', voci: fasi, onCambia: (v) => aggiorna(() => nuova['informazioni_da'] = v)),
            const SizedBox(height: 12),
            TextField(controller: documenti, minLines: 1, maxLines: 5, decoration: const InputDecoration(labelText: 'Documenti collegati', alignLabelWithHint: true)),
          ])),
      azioni: (c) => [
        TextButton(
          onPressed: () async {
            Navigator.pop(c, false);
            await _fai(() => _stato.api.patch(_indirizzo, {
                  'revisione': _c!['revisione'],
                  'livelli': [for (final x in elencoDi(_c!['livelli'])) if (x['codice'] != r['codice']) x],
                }));
          },
          child: const Text('Togli la classe'),
        ),
      ],
      salva: () => _salva({
        'livelli': [
          for (final x in elencoDi(_c!['livelli']))
            x['codice'] == r['codice'] ? {...nuova, 'informazioni': informazioni.text.trim(), 'documentazione': documenti.text.trim()} : x,
        ],
      }),
    );
  }

  List<Riga> get _filtrate {
    final q = _cerca.text.trim().toLowerCase();
    return [
      for (final r in elencoDi(_c?['livelli']))
        if (q.isEmpty || '${r['codice']} ${r['classe']} ${r['classe_ifc']}'.toLowerCase().contains(q)) r,
    ];
  }

  /// Lo stesso livello per tutte le classi trovate.
  Future<void> _inBlocco() async {
    final scelte = {for (final r in _filtrate) r['codice']};
    final fasi = _stato.vocabolario('fasi'), scala = _stato.vocabolario('geometria');
    var fase = fasi.keys.first, livello = scala.keys.first;
    await apriModulo(
      context,
      titolo: 'Cambia ${conta(scelte.length, 'classe', 'classi')}',
      etichettaSalva: 'Cambia',
      larghezza: 420,
      contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(_cerca.text.trim().isEmpty ? 'Vale per tutte le classi della tabella.' : 'Vale per le classi trovate con «${_cerca.text.trim()}».'),
        const SizedBox(height: 12),
        SceltaBim(etichetta: 'Fase', valore: fase, voci: fasi, onCambia: (v) => aggiorna(() => fase = v!)),
        const SizedBox(height: 12),
        SceltaBim(etichetta: 'Geometria', valore: livello, voci: scala, onCambia: (v) => aggiorna(() => livello = v!)),
      ]),
      salva: () => _salva({
        'livelli': [for (final x in elencoDi(_c!['livelli'])) scelte.contains(x['codice']) ? {...x, fase: livello} : x],
      }),
    );
  }

  Future<void> _aggiornaLivelli() async {
    final ok = await _fai(() => _stato.api.post('$_indirizzo/livelli', {'revisione': _c!['revisione']}));
    if (ok && mounted) {
      final vecchie = _c!['non_piu_in_ontologia'] ?? 0;
      mostraMessaggio(context,
          'Classi aggiunte: ${_c!['aggiunte']}.${vecchie == 0 ? '' : ' $vecchie classi della tabella non sono nell\'ontologia: restano finché non le togli.'}');
    }
  }

  // --- IDS ---

  Future<void> _ids() async {
    final archivio = <Riga>[];
    if (!await tenta(context, () async => archivio.addAll(elencoDi(await _stato.api.get('$percorsoBim/ids')))) || !mounted) return;
    if (archivio.isEmpty) {
      mostraMessaggio(context, 'L\'archivio degli IDS è vuoto: aggiungine uno in Verifica progetto → IDS, o scrivi le proprietà obbligatorie nell\'ontologia.');
      return;
    }
    String? scelto = '${archivio.first['id']}';
    await apriModulo(
      context,
      titolo: 'IDS da allegare',
      etichettaSalva: 'Allega',
      larghezza: 480,
      contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SceltaBim(etichetta: 'IDS', valore: scelto, voci: {for (final x in archivio) '${x['id']}': testoDi(x['titolo'])}, onCambia: (v) => aggiorna(() => scelto = v)),
        const SizedBox(height: 12),
        const Text('Il capitolato tiene una copia del file com\'è adesso. Se dopo cambi l\'IDS o l\'ontologia, allegalo di nuovo.'),
      ]),
      salva: () async {
        final c = oggettoDi(await _stato.api.put('$_indirizzo/ids', {'revisione': _c!['revisione'], 'ids': scelto}));
        if (mounted) setState(() => _c = c);
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final tema = Theme.of(context);
    final versioni = _versioni;
    final c = _c;
    if (versioni.isEmpty && c == null) {
      return RiquadroAvviso(
        icona: Icons.article_outlined,
        titolo: 'Ancora nessun capitolato',
        righe: const [
          'AURA prepara una bozza con le sezioni che l\'allegato I.9 del codice dei contratti chiede e una tabella dei livelli con le classi della tua ontologia. Poi cambi i testi come vuoi.',
        ],
        azioni: [
          SoloSeModificabile(_stato,
              child: FilledButton.icon(
                  key: const ValueKey('capitolato-nuovo'), onPressed: _occupato ? null : _nuova, icon: const Icon(Icons.add), label: const Text('Prepara la bozza'))),
        ],
      );
    }
    if (c == null) {
      return Center(
        child: _errore == null
            ? const CircularProgressIndicator(semanticsLabel: 'Caricamento in corso')
            : Column(mainAxisSize: MainAxisSize.min, children: [
                Text('$_errore', textAlign: TextAlign.center),
                TextButton(onPressed: () => _leggi('${versioni.first['id']}'), child: const Text('Riprova')),
              ]),
      );
    }
    final mancano = elencoDi(c['da_completare']);
    return ListView(padding: const EdgeInsets.fromLTRB(12, 10, 12, 24), children: [
      if (_occupato) const LinearProgressIndicator(semanticsLabel: 'Salvataggio in corso'),
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        SceltaBim(
          etichetta: 'Versione',
          larghezza: 200,
          valore: '${c['id']}',
          voci: {for (final v in versioni) '${v['id']}': 'v${v['numero']} – ${statiCapitolato[v['stato']]}'},
          onCambia: (v) => v == null ? null : _leggi(v),
        ),
        AzioneModifica(
          child: OutlinedButton.icon(
            key: const ValueKey('capitolato-word'),
            onPressed: () => salvaFile(_stato.api, '$_indirizzo/word', 'capitolato_informativo.docx'),
            icon: const Icon(Icons.description_outlined),
            label: const Text('Word'),
          ),
        ),
        if (_bozza)
          SoloSeModificabile(_stato,
              child: FilledButton.icon(key: const ValueKey('capitolato-approva'), onPressed: _approva, icon: const Icon(Icons.verified_outlined), label: const Text('Approva'))),
        SoloSeModificabile(_stato,
            child: OutlinedButton.icon(
                key: const ValueKey('capitolato-copia'), onPressed: () => _nuova(copia: true), icon: const Icon(Icons.copy_outlined), label: const Text('Nuova versione da questa'))),
        if (_bozza) SoloSeModificabile(_stato, child: IconButton(tooltip: 'Elimina la bozza', icon: const IconaElimina(), onPressed: _elimina)),
      ]),
      const SizedBox(height: 8),
      Text(switch (c['stato']) {
        'approvato' => 'Approvato da ${testoDi(c['approvato_da'])} il ${dataOra(c['approvato_il'])}. Per cambiarlo crea una nuova versione.',
        'superato' => 'Superato da una versione successiva.',
        _ => mancano.isEmpty ? 'Bozza completa: si può approvare.' : 'Bozza: ${conta(mancano.length, 'parte', 'parti')} da completare prima di approvare.',
      }, key: const ValueKey('capitolato-situazione')),
      if (mancano.isNotEmpty && _bozza)
        ExpansionTile(
          tilePadding: EdgeInsets.zero,
          title: const Text('Che cosa manca'),
          expandedCrossAxisAlignment: CrossAxisAlignment.start,
          children: [for (final m in mancano) Padding(padding: const EdgeInsets.only(bottom: 4), child: Text('${m['titolo']}: ${m['testo']}'))],
        ),
      const Divider(height: 24),
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('Sezioni', style: tema.textTheme.titleMedium),
        if (_bozza) SoloSeModificabile(_stato, child: TextButton.icon(onPressed: () => _sezione(), icon: const Icon(Icons.add), label: const Text('Aggiungi'))),
        ScaricaTabella.mappe(titolo: 'Sezioni del capitolato', elenco: elencoDi(c['sezioni']), colonne: {
          'Titolo': 'titolo',
          'Riferimento': 'riferimento',
          'Testo': 'testo',
          'Risposta nell\'offerta': (r) => r['risposta'] == true ? 'Sì' : 'No',
        }),
      ]),
      for (final (n, s) in elencoDi(c['sezioni']).indexed) _cartaSezione(n, s, elencoDi(c['sezioni']).length),
      const Divider(height: 32),
      ..._livelli(tema),
      const Divider(height: 32),
      ..._allegato(tema),
    ]);
  }

  Widget _cartaSezione(int n, Riga s, int quante) => Card(
        child: ExpansionTile(
          key: ValueKey('sezione-${_c!['id']}-${s['codice']}'),
          title: Text('${n + 1}. ${testoDi(s['titolo'])}'),
          subtitle: testoDi(s['testo']).toLowerCase().contains('[da completare') || testoDi(s['testo']).isEmpty
              ? Text('Da completare', style: TextStyle(color: Colors.orange.shade900))
              : null,
          childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
          expandedCrossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SelectableText(testoDi(s['testo']).isEmpty ? 'Sezione vuota' : testoDi(s['testo'])),
            if (testoDi(s['riferimento']).isNotEmpty)
              Padding(padding: const EdgeInsets.only(top: 8), child: Text(testoDi(s['riferimento']), style: Theme.of(context).textTheme.bodySmall)),
            if (_bozza)
              SoloSeModificabile(_stato,
                  child: Wrap(children: [
                    TextButton.icon(onPressed: () => _sezione(s), icon: const Icon(Icons.edit_outlined, size: 18), label: const Text('Modifica')),
                    IconButton(tooltip: 'Sposta su', icon: const Icon(Icons.arrow_upward), onPressed: n == 0 ? null : () => _sposta(n, n - 1)),
                    IconButton(tooltip: 'Sposta giù', icon: const Icon(Icons.arrow_downward), onPressed: n == quante - 1 ? null : () => _sposta(n, n + 1)),
                    IconButton(tooltip: 'Togli la sezione', icon: const IconaElimina(), onPressed: () => _togliSezione(s)),
                  ])),
          ],
        ),
      );

  List<Widget> _livelli(ThemeData tema) {
    final tutte = elencoDi(_c!['livelli']), filtrate = _filtrate;
    final fasi = _stato.vocabolario('fasi'), scala = _stato.vocabolario('geometria');
    return [
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('Livelli di fabbisogno informativo (${tutte.length})', style: tema.textTheme.titleMedium),
        ScaricaTabella.server(titolo: 'Livelli', percorso: '$_indirizzo/livelli', attivo: tutte.isNotEmpty),
        if (_bozza) ...[
          SoloSeModificabile(_stato,
              child: OutlinedButton.icon(
                  key: const ValueKey('livelli-ontologia'), onPressed: _aggiornaLivelli, icon: const Icon(Icons.account_tree_outlined), label: const Text('Aggiungi le classi dell\'ontologia'))),
          if (filtrate.isNotEmpty) SoloSeModificabile(_stato, child: OutlinedButton(onPressed: _inBlocco, child: const Text('Cambia in blocco'))),
        ],
      ]),
      const SizedBox(height: 4),
      const Text('La proposta è uguale per tutte le classi: abbassa i livelli che non servono agli usi del modello.'),
      if (tutte.isEmpty)
        const Padding(
          padding: EdgeInsets.symmetric(vertical: 12),
          child: Text('Nessuna classe. La tabella parte dalle classi in BIM → Configurazione → Ontologia: aggiungile lì, poi premi «Aggiungi le classi dell\'ontologia».'),
        )
      else ...[
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 8),
          child: TextField(
            controller: _cerca,
            onChanged: (_) => setState(() => _mostrate = _righeAlla),
            decoration: const InputDecoration(labelText: 'Cerca una classe', isDense: true, prefixIcon: Icon(Icons.search)),
          ),
        ),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: TabellaLettura(DataTable(
            dataRowMaxHeight: 72,
            columns: [
              const DataColumn(label: Text('Classe')),
              const DataColumn(label: Text('IFC')),
              for (final f in fasi.values) DataColumn(label: Text(f)),
              const DataColumn(label: Text('Informazioni obbligatorie')),
              if (_bozza) const DataColumn(label: Text('Modifica')),
            ],
            rows: [
              for (final r in filtrate.take(_mostrate))
                DataRow(cells: [
                  DataCell(ConstrainedBox(constraints: const BoxConstraints(maxWidth: 240), child: Text('${testoDi(r['classe'])} (${testoDi(r['codice'])})'))),
                  DataCell(Text(testoDi(r['classe_ifc']))),
                  for (final f in fasi.keys) DataCell(Text(scala[r[f]] ?? testoDi(r[f]))),
                  DataCell(ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 320), child: Text(testoDi(r['informazioni']).isEmpty ? '–' : testoDi(r['informazioni']), maxLines: 3, overflow: TextOverflow.ellipsis))),
                  if (_bozza)
                    DataCell(SoloSeModificabile(_stato, child: IconButton(tooltip: 'Modifica ${testoDi(r['codice'])}', icon: const Icon(Icons.edit_outlined), onPressed: () => _riga(r)))),
                ]),
            ],
          )),
        ),
        if (filtrate.length > _mostrate)
          TextButton(onPressed: () => setState(() => _mostrate += _righeAlla), child: Text('Mostra altre (ne restano ${filtrate.length - _mostrate})')),
        if (filtrate.isEmpty) const Text('Nessuna classe con questo testo.'),
      ],
    ];
  }

  List<Widget> _allegato(ThemeData tema) {
    final ids = _c!['ids'] is Map ? oggettoDi(_c!['ids']) : null;
    return [
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('Requisiti in formato IDS', style: tema.textTheme.titleMedium),
        if (_bozza)
          SoloSeModificabile(_stato,
              child: OutlinedButton.icon(
                  key: const ValueKey('capitolato-ids'), onPressed: _ids, icon: const Icon(Icons.attach_file), label: Text(ids == null ? 'Allega un IDS' : 'Cambia IDS'))),
        if (_bozza && ids != null)
          SoloSeModificabile(_stato,
              child: TextButton(onPressed: () => _fai(() => _stato.api.put('$_indirizzo/ids', {'revisione': _c!['revisione'], 'ids': null})), child: const Text('Togli'))),
      ]),
      const SizedBox(height: 4),
      if (ids == null)
        const Text('Nessun file allegato. L\'IDS dice gli stessi requisiti in una forma che un programma può controllare: si ricava dall\'ontologia o si sceglie dall\'archivio.')
      else ...[
        Text([
          testoDi(ids['titolo']),
          if (ids['versione'] != null) 'versione ${ids['versione']}',
          conta(ids['specifiche'], 'specifica', 'specifiche'),
          'allegato il ${dataOra(ids['allegato_il'])}',
        ].join(' · ')),
        AzioneModifica(
          child: TextButton.icon(
            onPressed: () => salvaFile(_stato.api, '$percorsoInformativa/documenti/${ids['documento_id']}', testoDi(ids['nome_file'])),
            icon: const Icon(Icons.download_outlined, size: 18),
            label: Text(testoDi(ids['nome_file'])),
          ),
        ),
        for (final a in vociDi(ids['avvisi'])) Text('Attenzione: $a', style: tema.textTheme.bodySmall),
      ],
    ];
  }
}
