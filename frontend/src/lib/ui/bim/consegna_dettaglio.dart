import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../util/download.dart';
import '../comune/tabella_lettura.dart' hide testoDi;
import '../comuni.dart';
import '../navigazione.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_bim.dart';
import 'archivio.dart';
import 'comuni_bim.dart';
import 'consegna.dart';
import 'segnalazione_nuova.dart' show CampoData;
import 'stato_bim.dart';

const _esiti = <String, (String, IconData, Color)>{
  'ok': ('a posto', Icons.check_circle_outline, Color(0xFF2E7D32)),
  'problemi': ('da vedere', Icons.error_outline, Color(0xFFC62828)),
  'non_eseguito': ('non eseguito', Icons.help_outline, Color(0xFFB26A00)),
};

/// Una consegna: controlli, locali e asset letti dai modelli, documenti, confronto con il gestionale, uscite e stato.
class DettaglioConsegna extends StatefulWidget {
  const DettaglioConsegna({super.key, required this.id, required this.chiudi});

  final String id;
  final VoidCallback chiudi;

  @override
  State<DettaglioConsegna> createState() => _DettaglioConsegnaState();
}

class _DettaglioConsegnaState extends State<DettaglioConsegna> {
  Riga? _consegna;
  Object? _errore;
  bool _occupato = false;

  String get _indirizzo => '$percorsoConsegna/${widget.id}';

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  /// Rileggendo, la pagina resta com'è finché non arriva la risposta: le sezioni aperte non si chiudono.
  Future<void> _leggi() async {
    try {
      final r = oggettoDi(await apiDi(context).get(_indirizzo));
      if (!mounted) return;
      setState(() {
        _consegna = r;
        _errore = null;
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  /// Una scrittura che risponde con la consegna intera: la pagina si aggiorna da lì. true se è riuscita.
  Future<bool> _fai(Future<Object?> Function() azione, [String? fatto]) async {
    setState(() => _occupato = true);
    try {
      final r = oggettoDi(await azione());
      if (!mounted) return true;
      setState(() => _consegna = r);
      if (fatto != null) mostraMessaggio(context, fatto);
      return true;
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return false;
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _controlla(Riga c) => _fai(() => apiDi(context).post('$_indirizzo/controlla', {'versione': c['versione']}), 'Controllo fatto: guarda i punti qui sotto');

  Future<void> _modifica(Riga c) async {
    final api = apiDi(context);
    final Riga letti;
    try {
      letti = oggettoDi(await api.get('$percorsoConsegna/modelli', query: {'sede_id': '${c['sede_id']}'}));
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return;
    }
    if (!mounted) return;
    final modelli = elencoDi(letti['modelli']);
    final attuali = {for (final v in vociDi(c['versioni'])) '$v'};
    final scelte = {
      for (final m in modelli)
        for (final v in elencoDi(m['versioni']))
          if (attuali.contains('${v['id']}')) '${m['id']}': '${v['id']}',
    };
    final titolo = TextEditingController(text: testoDi(c['titolo'])), note = TextEditingController(text: testoDi(c['note']));
    Object? risposta;
    final ok = await apriModulo(
      context,
      titolo: 'Modifica la consegna',
      contenuto: (context, aggiorna) => LiberaAllaFine([titolo, note],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(controller: titolo, decoration: const InputDecoration(labelText: 'Titolo', isDense: true)),
            const SizedBox(height: 12),
            Text('Modelli di fine lavori', style: Theme.of(context).textTheme.titleSmall),
            SceltaVersioni(modelli: modelli, scelte: scelte, onCambia: () => aggiorna(() {})),
            const Text('Cambiando i modelli il controllo e gli elenchi si rifanno.'),
            const SizedBox(height: 12),
            TextField(controller: note, minLines: 2, maxLines: 5, decoration: const InputDecoration(labelText: 'Note', isDense: true)),
          ])),
      salva: () async {
        if (titolo.text.trim().isEmpty) throw 'Scrivi il titolo.';
        if (scelte.isEmpty) throw 'Serve almeno un modello «As built».';
        final versioni = scelte.values.toList();
        risposta = await api.patch(_indirizzo, {
          'versione': c['versione'], 'titolo': titolo.text.trim(), 'note': note.text.trim(), //
          // le stesse di prima, anche in un altro ordine, non fanno rifare il controllo
          if (versioni.toSet().difference(attuali).isNotEmpty || attuali.difference(versioni.toSet()).isNotEmpty) 'versioni': versioni,
        });
      },
    );
    if (ok && mounted) setState(() => _consegna = oggettoDi(risposta));
  }

  Future<void> _elimina() async {
    if (!await conferma(context, 'Eliminare la consegna?', 'Modelli e documenti restano dove sono.')) return;
    if (!mounted) return;
    try {
      await apiDi(context).delete(_indirizzo);
      if (mounted) widget.chiudi();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _passa(Riga c, String stato) async {
    final api = apiDi(context);
    final nota = TextEditingController(), chi = TextEditingController(text: testoDi(c['destinatario']));
    final aperti = [for (final p in elencoDi(c['punti_controllo'])) if (p['esito'] != 'ok') p];
    DateTime? giorno = DateTime.now();
    var confermo = false;
    Object? risposta;
    final (titolo, azione) = switch (stato) {
      'consegnata' => ('Consegna al gestore', 'Segna come consegnata'),
      'accettata' => ('Consegna accettata', 'Segna come accettata'),
      'respinta' => ('Consegna respinta', 'Segna come respinta'),
      _ => ('Riporta in preparazione', 'Riporta in preparazione'),
    };
    final ok = await apriModulo(
      context,
      titolo: titolo,
      etichettaSalva: azione,
      larghezza: 520,
      contenuto: (context, aggiorna) => LiberaAllaFine([nota, chi],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (stato == 'consegnata') ...[
              const Text('AURA non spedisce niente: registra che il pacchetto è stato dato a chi gestisce gli impianti. Da qui la consegna non si modifica più.'),
              const SizedBox(height: 12),
              if (aperti.isNotEmpty) ...[
                Text('Restano ${conta(aperti.length, 'punto', 'punti')} da vedere:', style: Theme.of(context).textTheme.titleSmall),
                for (final p in aperti) Text('• ${p['nome']}: ${p['sintesi']}'),
                CheckboxListTile(
                  key: const ValueKey('consegna-conferma-problemi'),
                  contentPadding: EdgeInsets.zero,
                  controlAffinity: ListTileControlAffinity.leading,
                  value: confermo,
                  onChanged: (v) => aggiorna(() => confermo = v ?? false),
                  title: const Text('Consegno lo stesso: i punti restano scritti nel registro'),
                ),
              ],
              TextField(controller: chi, decoration: const InputDecoration(labelText: 'A chi (ufficio o ditta)', isDense: true)),
              const SizedBox(height: 12),
            ],
            if (stato != 'in_preparazione') CampoData(etichetta: 'Data', valore: giorno, onCambia: (d) => aggiorna(() => giorno = d)),
            const SizedBox(height: 12),
            TextField(
              key: const ValueKey('consegna-nota'),
              controller: nota,
              minLines: 2,
              maxLines: 6,
              decoration: InputDecoration(labelText: switch (stato) { 'respinta' => 'Motivo', 'in_preparazione' => 'Perché', _ => 'Nota' }),
            ),
          ])),
      salva: () async {
        if (stato == 'consegnata' && aperti.isNotEmpty && !confermo) throw 'Spunta la conferma per consegnare con i punti da vedere.';
        if (const {'respinta', 'in_preparazione'}.contains(stato) && nota.text.trim().isEmpty) throw 'Scrivi il motivo.';
        risposta = await api.post('$_indirizzo/stato', {
          'versione': c['versione'], 'stato': stato, 'confermo_problemi': confermo, //
          'data': giorno == null || stato == 'in_preparazione' ? null : isoData(giorno!),
          'destinatario': chi.text.trim().isEmpty ? null : chi.text.trim(),
          'nota': nota.text.trim().isEmpty ? null : nota.text.trim(),
        });
      },
    );
    if (ok && mounted) setState(() => _consegna = oggettoDi(risposta));
  }

  void _scarica(String cosa) {
    final (rotta, nome) = switch (cosa) {
      'pacchetto' => ('pacchetto', 'consegna.zip'),
      'cobie' => ('cobie', 'COBie.xlsx'),
      _ => ('excel', 'gestionale.xlsx'),
    };
    salvaFile(apiDi(context), '$_indirizzo/$rotta', nome, query: {if (rotta == 'excel') 'righe': cosa});
  }

  @override
  Widget build(BuildContext context) => Builder(
        builder: (context) {
          final c = _consegna;
          if (c == null) {
            if (_errore == null) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
            return RiquadroAvviso(icona: Icons.error_outline, errore: true, titolo: 'Consegna non disponibile', righe: ['$_errore'], azioni: [
              TextButton(onPressed: widget.chiudi, child: const Text('Torna alle consegne')),
              FilledButton(onPressed: _leggi, child: const Text('Riprova')),
            ]);
          }
          final tema = Theme.of(context);
          final letta = c['riepilogo'] is Map, aperta = c['modificabile'] == true;
          // una colonna intera, non un ListView: scorrendo, le sezioni aperte non perdono ciò che hanno letto
          return SingleChildScrollView(padding: const EdgeInsets.all(12), child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              IconButton(key: const ValueKey('consegna-indietro'), tooltip: 'Torna alle consegne', icon: const Icon(Icons.arrow_back), onPressed: widget.chiudi),
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text(testoDi(c['titolo']), key: const ValueKey('consegna-dettaglio'), style: tema.textTheme.titleMedium),
                ),
              ),
            ]),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 8),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  etichettaConsegna(c['stato']),
                  Text([
                    if (c['sede'] case final Map s) 'sede ${s['codice']}',
                    if (c['contratto'] case final Map k) 'contratto ${k['codice'] ?? k['titolo']}',
                    if (c['consegnata_il'] != null) 'consegnata il ${formatData(c['consegnata_il'])}${testoDi(c['destinatario']).isEmpty ? '' : ' a ${c['destinatario']}'}',
                    if (c['esito_il'] != null) 'esito del ${formatData(c['esito_il'])}',
                  ].join(' · ')),
                ]),
                Text('Modelli: ${[for (final m in elencoDi(c['modelli'])) '${m['titolo']}${m['numero'] == null ? '' : ' v${m['numero']}'}'].join(', ')}'),
                if (testoDi(c['motivo']).isNotEmpty)
                  Text('Respinta perché: ${c['motivo']}', style: TextStyle(color: tema.colorScheme.error, fontWeight: FontWeight.w600)),
                if (testoDi(c['note']).isNotEmpty) Text(testoDi(c['note'])),
                if (c['mia'] != true && !soloConsultazione(context))
                  const Text('Il contratto non è fra i tuoi: puoi leggere e scaricare, non modificare.', key: ValueKey('consegna-non-mia')),
              ]),
            ),
            const SizedBox(height: 8),
            Wrap(spacing: 8, runSpacing: 8, children: [
              if (aperta)
                AzioneModifica(
                  child: FilledButton.icon(
                    key: const ValueKey('consegna-controlla'),
                    onPressed: _occupato ? null : () => _controlla(c),
                    icon: const Icon(Icons.fact_check_outlined),
                    label: Text(_occupato ? 'Attendi…' : (letta ? 'Rifai il controllo' : 'Controlla ed estrai')),
                  ),
                ),
              if (letta)
                PulsanteScarica(
                  testo: 'Scarica',
                  voci: const {
                    'pacchetto': 'Pacchetto completo (IFC, elenchi, documenti, indice)',
                    'tutte': 'Excel per il gestionale: tutte le righe',
                    'nuovi': 'Excel per il gestionale: solo ciò che là non c\'è',
                    'nuovi_diversi': 'Excel per il gestionale: nuovi e diversi',
                    'cobie': 'Excel secondo la struttura COBie',
                  },
                  onScelta: _scarica,
                ),
              for (final p in vociDi(c['passaggi']))
                if (letta || p == 'in_preparazione')
                  AzioneModifica(
                    child: OutlinedButton(
                      key: ValueKey('consegna-stato-$p'),
                      onPressed: _occupato ? null : () => _passa(c, '$p'),
                      child: Text(switch (p) {
                        'consegnata' => 'Consegna al gestore',
                        'accettata' => 'Accettata',
                        'respinta' => 'Respinta',
                        _ => 'Riporta in preparazione',
                      }),
                    ),
                  ),
              if (aperta) ...[
                AzioneModifica(child: TextButton.icon(onPressed: _occupato ? null : () => _modifica(c), icon: const Icon(Icons.edit_outlined), label: const Text('Modifica'))),
                AzioneModifica(child: TextButton.icon(onPressed: _occupato ? null : _elimina, icon: const IconaElimina(), label: const Text('Elimina'))),
              ],
            ]),
            const SizedBox(height: 8),
            if (!letta)
              const Card(
                child: Padding(
                  padding: EdgeInsets.all(16),
                  child: Text('Premi «Controlla ed estrai»: AURA legge i modelli, controlla codici, proprietà, requisiti e segnalazioni, e prepara gli elenchi di locali e asset.'),
                ),
              )
            else ...[
              if (c['colonne_cambiate'] == true)
                const Card(
                  key: ValueKey('consegna-colonne-cambiate'),
                  child: ListTile(leading: Icon(Icons.info_outline), title: Text('Le colonne sono cambiate dopo questo controllo: rifallo per avere i dati nuovi.')),
                ),
              _Controlli(c),
              _Righe(key: ValueKey('righe-${c['controllata_il']}'), consegna: c, indirizzo: _indirizzo),
              _Documenti(consegna: c, indirizzo: _indirizzo, occupato: _occupato, fai: _fai),
              _Confronto(key: ValueKey('confronto-${c['controllata_il']}'), indirizzo: _indirizzo),
              _Impianti(key: ValueKey('impianti-${c['controllata_il']}'), consegna: c, indirizzo: _indirizzo, cambiata: _leggi),
            ],
            _Storico(elencoDi(c['storico'])),
          ]));
        },
      );
}

class _Sezione extends StatelessWidget {
  const _Sezione({required this.titolo, required this.figli, this.sotto, this.aperta = false, this.chiave});

  final String titolo;
  final String? sotto;
  final List<Widget> figli;
  final bool aperta;
  final String? chiave;

  @override
  Widget build(BuildContext context) => Card(
        child: ExpansionTile(
          key: chiave == null ? null : ValueKey<String>(chiave!),
          initiallyExpanded: aperta,
          shape: const Border(),
          title: Text(titolo, style: Theme.of(context).textTheme.titleSmall),
          subtitle: sotto == null ? null : Text(sotto!),
          childrenPadding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
          expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
          children: figli,
        ),
      );
}

class _Controlli extends StatelessWidget {
  const _Controlli(this.consegna);

  final Riga consegna;

  @override
  Widget build(BuildContext context) {
    final punti = elencoDi(consegna['punti_controllo']);
    return _Sezione(
      chiave: 'consegna-controlli',
      titolo: 'Controllo preliminare',
      sotto: 'Fatto il ${dataOra(consegna['controllata_il'])} da ${testoDi(consegna['controllata_da'])}',
      aperta: true,
      figli: [
        Align(
          alignment: Alignment.centerRight,
          child: ScaricaTabella(titolo: 'Controllo della consegna', compatto: true, intestazioni: const ['Controllo', 'Esito', 'Sintesi', 'Dettaglio'], righe: () => [
                for (final p in punti)
                  for (final d in vociDi(p['dettagli']).isEmpty ? const [null] : vociDi(p['dettagli'])) [p['nome'], _esiti[p['esito']]?.$1, p['sintesi'], d],
              ]),
        ),
        for (final p in punti)
          Builder(builder: (context) {
            final (nome, icona, colore) = _esiti[p['esito']] ?? _esiti['non_eseguito']!;
            final dettagli = vociDi(p['dettagli']);
            final riga = (Icon(icona, color: colore, semanticLabel: nome), Text('${p['nome']}: $nome'), Text(testoDi(p['sintesi'])));
            if (dettagli.isEmpty) {
              return ListTile(key: ValueKey('punto-${p['chiave']}'), contentPadding: EdgeInsets.zero, leading: riga.$1, title: riga.$2, subtitle: riga.$3);
            }
            return ExpansionTile(
              key: ValueKey('punto-${p['chiave']}'),
              tilePadding: EdgeInsets.zero,
              shape: const Border(),
              leading: riga.$1,
              title: riga.$2,
              subtitle: riga.$3,
              expandedCrossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (final d in dettagli.take(50)) Padding(padding: const EdgeInsets.only(left: 40, bottom: 4), child: Text('$d')),
                if (((p['numero_dettagli'] as num?) ?? 0) > 50)
                  Padding(padding: const EdgeInsets.only(left: 40, bottom: 4), child: Text('… in tutto ${p['numero_dettagli']}: scarica l\'elenco')),
              ],
            );
          }),
      ],
    );
  }
}

/// Locali e asset letti dai modelli, con quanti hanno ogni dato. Non si correggono qui: si correggono nel modello.
class _Righe extends StatefulWidget {
  const _Righe({super.key, required this.consegna, required this.indirizzo});

  final Riga consegna;
  final String indirizzo;

  @override
  State<_Righe> createState() => _RigheState();
}

class _RigheState extends State<_Righe> {
  String _tipo = 'locali';
  String? _senza;
  final _q = TextEditingController();
  late Future<Riga> _righe = _leggi();

  Future<Riga> _leggi() async => oggettoDi(await apiDi(context)
      .get('${widget.indirizzo}/righe', query: {'tipo': _tipo, if (_q.text.trim().isNotEmpty) 'q': _q.text.trim(), 'senza': ?_senza}));

  void _cambia([VoidCallback? f]) => setState(() {
        f?.call();
        _righe = _leggi()..ignore();
      });

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  Future<void> _nelModello(Riga r) async {
    final stato = context.read<StatoBim>();
    final sede = widget.consegna['sede'];
    if (sede is! Map) return;
    try {
      final modelli = await ApiBim(apiDi(context)).conVersioni('${sede['id']}', ['${r['versione']}']);
      if (!mounted) return;
      if (modelli.isEmpty) return mostraMessaggio(context, 'Il modello non è più pronto da aprire.');
      stato
        ..scegliSede(oggettoDi(sede))
        ..mostraNelModello([
          {'tipo': 'evidenzia', 'elementi': [{'versione': '${r['versione']}', 'guid': '${r['guid']}'}], 'zoom': true},
        ], modelli: modelli);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final conti = oggettoDi(oggettoDi(widget.consegna['riepilogo'])[_tipo]);
    final colonne = elencoDi(conti['colonne']);
    return _Sezione(
      chiave: 'consegna-righe',
      titolo: 'Locali e asset letti dai modelli',
      sotto: '${conta(widget.consegna['locali'], 'locale', 'locali')}, ${widget.consegna['asset']} asset',
      figli: [
        Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          SegmentedButton<String>(
            key: const ValueKey('consegna-tipo'),
            showSelectedIcon: false,
            segments: const [ButtonSegment(value: 'locali', label: Text('Locali')), ButtonSegment(value: 'asset', label: Text('Asset'))],
            selected: {_tipo},
            onSelectionChanged: (s) => _cambia(() {
              _tipo = s.first;
              _senza = null;
            }),
          ),
          SizedBox(
            width: 220,
            child: TextField(
              controller: _q,
              textInputAction: TextInputAction.search,
              onSubmitted: (_) => _cambia(),
              decoration: InputDecoration(labelText: 'Cerca', isDense: true, suffixIcon: IconButton(tooltip: 'Cerca', icon: const Icon(Icons.search), onPressed: _cambia)),
            ),
          ),
          ScaricaTabella.server(titolo: _tipo == 'locali' ? 'Locali' : 'Asset', percorso: '${widget.indirizzo}/tabella', query: () => {'tipo': _tipo}),
        ]),
        const SizedBox(height: 8),
        Text('Righe con il dato (un tocco mostra quelle che non ce l\'hanno)', style: tema.textTheme.bodySmall),
        Wrap(spacing: 6, runSpacing: 4, children: [
          for (final c in colonne)
            FilterChip(
              key: ValueKey('senza-${c['campo']}'),
              label: Text('${c['titolo']}: ${c['presenti']} su ${conti['totale']}'),
              tooltip: [
                for (final f in oggettoDi(c['fonti']).entries) '${f.value} da ${f.key}',
                if (c['non_numerici'] != null) '${c['non_numerici']} valori non sono numeri',
              ].join('; ').ifVuoto('Nessuna proprietà del modello ha questo dato'),
              selected: _senza == c['campo'],
              avatar: c['mancanti'] == 0 ? null : Icon(Icons.warning_amber, size: 16, color: c['obbligatorio'] == true ? tema.colorScheme.error : tema.colorScheme.outline),
              onSelected: (v) => _cambia(() => _senza = v ? '${c['campo']}' : null),
            ),
        ]),
        const SizedBox(height: 8),
        FutureBuilder<Riga>(
          future: _righe,
          builder: (context, s) {
            if (s.hasError) return Text('${s.error}', style: TextStyle(color: tema.colorScheme.error));
            if (!s.hasData || s.connectionState != ConnectionState.done) return const Center(child: Padding(padding: EdgeInsets.all(16), child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso')));
            final righe = elencoDi(s.data!['righe']), titoli = elencoDi(s.data!['colonne']);
            if (righe.isEmpty) return const Text('Nessuna riga.');
            return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              if ((s.data!['totale'] as num) > righe.length) Text('Le prime ${righe.length} di ${s.data!['totale']}: per averle tutte scarica l\'elenco.'),
              SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: TabellaLettura(DataTable(
                  columnSpacing: 20,
                  headingRowHeight: 40,
                  dataRowMinHeight: 36,
                  dataRowMaxHeight: 48,
                  columns: [for (final c in titoli) DataColumn(label: Text(testoDi(c['titolo']))), const DataColumn(label: Text('Modello'))],
                  rows: [
                    for (final r in righe)
                      DataRow(cells: [
                        for (final c in titoli) DataCell(Text(_valore(oggettoDi(r['valori'])[c['campo']]))),
                        DataCell(IconButton(tooltip: 'Mostra nel modello', icon: const Icon(Icons.threed_rotation, size: 18), onPressed: r['guid'] == null ? null : () => _nelModello(r))),
                      ]),
                  ],
                )),
              ),
            ]);
          },
        ),
      ],
    );
  }

  static String _valore(Object? v) => v is double ? '$v'.replaceAll('.', ',') : testoDi(v);
}

extension on String {
  String ifVuoto(String altro) => isEmpty ? altro : this;
}

/// A quali asset si riferisce un documento.
String copertura(Object? copre, List<Riga> tipi) {
  final c = oggettoDi(copre), n = vociDi(c['valori']).length;
  return switch (c['modo']) {
    'tutto' => 'per tutta la consegna',
    'tipi' => n == 1 ? 'per: ${testoDi(tipi.where((t) => t['chiave'] == vociDi(c['valori']).first).firstOrNull?['nome']).ifVuoto('un tipo che non c\'è più')}' : 'per $n tipi di asset',
    _ => 'per ${conta(n, 'asset', 'asset')}',
  };
}

class _Documenti extends StatelessWidget {
  const _Documenti({required this.consegna, required this.indirizzo, required this.occupato, required this.fai});

  final Riga consegna;
  final String indirizzo;
  final bool occupato;
  final Future<bool> Function(Future<Object?> Function() azione, [String? fatto]) fai;

  Future<void> _modulo(BuildContext context, {Riga? documento, String? tipo, String? perTipo}) async {
    final api = apiDi(context);
    String? percorso;
    if (documento == null) {
      percorso = await scegliDallArchivio(context, elenco: '$indirizzo/archivio', tipi: 'documenti',
          vuoto: 'Nessuna cartella della sede o del contratto nell\'archivio. Controlla la cartella del contratto in Contratti.');
      if (percorso == null || !context.mounted) return;
    }
    final tipi = elencoDi(consegna['tipi']);
    final nomi = {for (final t in elencoDi(consegna['tipi_documento'])) '${t['chiave']}': testoDi(t['nome'])};
    final prima = oggettoDi(documento?['copre']);
    var scelto = tipo ?? documento?['tipo'] as String? ?? nomi.keys.first;
    // i singoli asset arrivano solo da una consegna preparata con una procedura: qui si sceglie fra tutto e i tipi
    var modo = perTipo != null || prima['modo'] == 'tipi' ? 'tipi' : 'tutto';
    final valori = <String>{?perTipo, if (prima['modo'] == 'tipi') for (final v in vociDi(prima['valori'])) '$v'};
    Riga corpo() => {'tipo': scelto, 'copre': {'modo': modo, 'valori': modo == 'tutto' ? const <String>[] : valori.toList()}};
    Object? risposta;
    final ok = await apriModulo(
      context,
      titolo: percorso == null ? testoDi(documento?['nome']) : percorso.split('/').last,
      contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SceltaBim(etichetta: 'Che documento è', valore: scelto, voci: nomi, onCambia: (v) => aggiorna(() => scelto = v ?? scelto)),
        const SizedBox(height: 12),
        RadioGroup<String>(
          groupValue: modo,
          onChanged: (v) => aggiorna(() => modo = v ?? modo),
          child: const Column(children: [
            RadioListTile(value: 'tutto', dense: true, contentPadding: EdgeInsets.zero, title: Text('Vale per tutta la consegna')),
            RadioListTile(value: 'tipi', dense: true, contentPadding: EdgeInsets.zero, title: Text('Vale per alcuni tipi di asset')),
          ]),
        ),
        if (modo == 'tipi')
          for (final t in tipi)
            CheckboxListTile(
              key: ValueKey('copre-${t['chiave']}'),
              dense: true,
              contentPadding: const EdgeInsets.only(left: 24),
              controlAffinity: ListTileControlAffinity.leading,
              value: valori.contains('${t['chiave']}'),
              title: Text('${t['nome']} (${t['asset']})'),
              onChanged: (v) => aggiorna(() => v == true ? valori.add('${t['chiave']}') : valori.remove('${t['chiave']}')),
            ),
      ]),
      salva: () async {
        if (modo == 'tipi' && valori.isEmpty) throw 'Scegli almeno un tipo di asset.';
        risposta = percorso == null
            ? await api.patch('$indirizzo/documenti/${documento!['id']}', corpo())
            : await api.post('$indirizzo/documenti', {...corpo(), 'percorsi': [percorso]});
      },
    );
    if (ok) await fai(() async => risposta);
  }

  @override
  Widget build(BuildContext context) {
    final documenti = elencoDi(consegna['documenti']), mancanti = elencoDi(consegna['mancanti']), tipi = elencoDi(consegna['tipi']);
    final aperta = consegna['modificabile'] == true;
    final tema = Theme.of(context);
    final obbligatori = mancanti.where((m) => m['obbligatorio'] == true).length;
    return _Sezione(
      chiave: 'consegna-documenti',
      titolo: 'Documenti degli impianti',
      sotto: '${conta(documenti.length, 'documento', 'documenti')}${obbligatori == 0 ? '' : '; ne mancano per $obbligatori fra tipi e documenti attesi'}',
      figli: [
        Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          if (aperta)
            AzioneModifica(
              child: OutlinedButton.icon(
                key: const ValueKey('consegna-documento-nuovo'),
                onPressed: occupato ? null : () => _modulo(context),
                icon: const Icon(Icons.folder_open_outlined),
                label: const Text('Aggiungi dalla cartella del contratto'),
              ),
            ),
          ScaricaTabella.mappe(titolo: 'Documenti della consegna', compatto: true, elenco: documenti, colonne: {
            'Nome': 'nome', 'Tipo': 'tipo_nome', 'Vale per': (d) => copertura(d['copre'], tipi), 'Percorso': 'percorso',
          }),
        ]),
        if (documenti.isEmpty) const Padding(padding: EdgeInsets.symmetric(vertical: 8), child: Text('Nessun documento: manuali, certificati e dichiarazioni di conformità si scelgono dalla cartella del contratto.')),
        for (final d in documenti)
          ListTile(
            key: ValueKey('consegna-doc-${d['id']}'),
            dense: true,
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.description_outlined),
            title: Text(testoDi(d['nome'])),
            subtitle: Text('${d['tipo_nome']} · ${copertura(d['copre'], tipi)}'),
            onTap: soloConsultazione(context) ? null : () => salvaFile(apiDi(context), '$indirizzo/documenti/${d['id']}', testoDi(d['nome'])),
            trailing: !aperta
                ? null
                : Row(mainAxisSize: MainAxisSize.min, children: [
                    AzioneModifica(
                      child: IconButton(tooltip: 'Cambia tipo o asset', icon: const Icon(Icons.edit_outlined, size: 18), onPressed: occupato ? null : () => _modulo(context, documento: d)),
                    ),
                    AzioneModifica(
                      child: IconButton(
                        tooltip: 'Togli ${d['nome']}',
                        icon: const Icon(Icons.link_off, size: 18),
                        onPressed: occupato ? null : () => fai(() => apiDi(context).delete('$indirizzo/documenti/${d['id']}'), 'Tolto dalla consegna: il file resta nell\'archivio'),
                      ),
                    ),
                  ]),
          ),
        if (mancanti.isNotEmpty) ...[
          const Divider(),
          Row(children: [
            Expanded(child: Text('Documenti che mancano', style: tema.textTheme.titleSmall)),
            ScaricaTabella.mappe(titolo: 'Documenti mancanti', compatto: true, elenco: mancanti, colonne: {
              'Documento': 'documento', 'Tipo di asset': 'tipo', 'Asset senza': 'mancanti', 'Asset': 'asset', 'Obbligatorio': 'obbligatorio',
            }),
          ]),
          for (final m in mancanti.take(100))
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              leading: Icon(Icons.warning_amber, color: m['obbligatorio'] == true ? tema.colorScheme.error : tema.colorScheme.outline),
              title: Text('${m['documento']}${m['obbligatorio'] == true ? '' : ' (facoltativo)'}'),
              subtitle: Text('${m['tipo']}: ${m['mancanti']} su ${m['asset']}'),
              trailing: !aperta
                  ? null
                  : AzioneModifica(
                      child: IconButton(
                        tooltip: 'Aggiungi questo documento',
                        icon: const Icon(Icons.add),
                        onPressed: occupato
                            ? null
                            : () => _modulo(context,
                                tipo: elencoDi(consegna['tipi_documento']).where((t) => t['nome'] == m['documento']).firstOrNull?['chiave'] as String?, perTipo: '${m['chiave_tipo']}'),
                      ),
                    ),
            ),
          if (mancanti.length > 100) Text('… in tutto ${mancanti.length}: scarica l\'elenco.'),
        ],
      ],
    );
  }
}

/// Che cosa c'è già nel gestionale, dall'elenco caricato in Verifica progetto → Codici.
class _Confronto extends StatefulWidget {
  const _Confronto({super.key, required this.indirizzo});

  final String indirizzo;

  @override
  State<_Confronto> createState() => _ConfrontoState();
}

class _ConfrontoState extends State<_Confronto> {
  String _tipo = 'asset';
  String? _esito;
  Future<Riga>? _dati;

  void _leggi() => setState(() {
        _dati = apiDi(context).get('${widget.indirizzo}/confronto', query: {'tipo': _tipo}).then(oggettoDi)..ignore(); // l'errore lo mostra il FutureBuilder
      });

  @override
  Widget build(BuildContext context) => _Sezione(
        chiave: 'consegna-confronto',
        titolo: 'Confronto con il gestionale',
        sotto: 'Quali codici sono nuovi, già presenti o diversi',
        figli: [
          Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            SegmentedButton<String>(
              showSelectedIcon: false,
              segments: const [ButtonSegment(value: 'locali', label: Text('Locali')), ButtonSegment(value: 'asset', label: Text('Asset'))],
              selected: {_tipo},
              onSelectionChanged: (s) => setState(() {
                _tipo = s.first;
                _dati = null;
              }),
            ),
            FilledButton.tonal(key: const ValueKey('consegna-confronta'), onPressed: _leggi, child: const Text('Confronta')),
          ]),
          if (_dati case final dati?)
            FutureBuilder<Riga>(
              future: dati,
              builder: (context, s) {
                if (s.connectionState != ConnectionState.done) return const Padding(padding: EdgeInsets.all(16), child: Center(child: CircularProgressIndicator(semanticsLabel: 'Confronto in corso')));
                if (s.hasError) return Padding(padding: const EdgeInsets.only(top: 12), child: Text('${s.error}', key: const ValueKey('consegna-confronto-errore')));
                final r = s.data!, tutte = elencoDi(r['righe']);
                final righe = [for (final x in tutte) if (_esito == null || x['esito'] == _esito) x];
                return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  const SizedBox(height: 8),
                  Wrap(spacing: 6, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
                    for (final (chiave, esito, nome) in const [
                      ('nuovi', 'nuovo', 'Nuovi'), ('presenti', 'già presente', 'Già presenti'), ('diversi', 'diverso', 'Diversi'), //
                      ('solo_gestionale', 'solo nel gestionale', 'Solo nel gestionale'),
                    ])
                      FilterChip(
                        label: Text('$nome: ${r[chiave]}'),
                        selected: _esito == esito,
                        onSelected: (v) => setState(() => _esito = v ? esito : null),
                      ),
                    ScaricaTabella.mappe(titolo: 'Confronto con il gestionale', compatto: true, elenco: righe, colonne: {
                      'Codice': 'codice', 'Esito': 'esito', 'Descrizione': 'descrizione', 'Piano': 'piano', 'Differenze': _differenze,
                    }),
                  ]),
                  for (final n in vociDi(r['note'])) Text('$n', style: Theme.of(context).textTheme.bodySmall),
                  for (final x in righe.take(100))
                    ListTile(
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      title: Text('${x['codice']}: ${x['esito']}'),
                      subtitle: Text([testoDi(x['descrizione']), _differenze(x)].where((t) => t.isNotEmpty).join(' · ')),
                    ),
                  if (righe.length > 100) Text('Le prime 100 di ${righe.length}: per averle tutte scarica l\'elenco.'),
                ]);
              },
            ),
        ],
      );

  static String _differenze(Map x) =>
      [for (final d in elencoDi(x['differenze'])) '${d['dato']}: nel modello ${testoDi(d['modello']).ifVuoto('niente')}, nel gestionale ${testoDi(d['gestionale']).ifVuoto('niente')}'].join('; ');
}

/// Gli impianti riconosciuti nei modelli che aprono adempimenti: si scelgono e, con conferma, nascono in Manutenzione → Nuovi impianti.
class _Impianti extends StatefulWidget {
  const _Impianti({super.key, required this.consegna, required this.indirizzo, required this.cambiata});

  final Riga consegna;
  final String indirizzo;
  final VoidCallback cambiata;

  @override
  State<_Impianti> createState() => _ImpiantiState();
}

class _ImpiantiState extends State<_Impianti> {
  Future<Riga>? _dati;
  final _scelti = <String>{};

  void _leggi() => setState(() {
        _dati = apiDi(context).get('${widget.indirizzo}/impianti').then(oggettoDi)..ignore(); // l'errore lo mostra il FutureBuilder
      });

  Future<void> _apri(List<Riga> impianti) async {
    final api = apiDi(context);
    final scelti = [for (final i in impianti) if (_scelti.contains(i['chiave'])) i];
    final potenze = {for (final i in scelti) '${i['chiave']}': TextEditingController()};
    DateTime? fine, esercizio, conformita;
    final ok = await apriModulo(
      context,
      titolo: 'Apri ${conta(scelti.length, 'intervento', 'interventi')} in Manutenzione',
      etichettaSalva: 'Apri gli interventi',
      contenuto: (context, aggiorna) => LiberaAllaFine([...potenze.values],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('Per ognuno nascono gli adempimenti in Manutenzione → Nuovi impianti. Date e potenza servono a calcolare i termini: quelle che non sai si completano là.'),
            const SizedBox(height: 12),
            CampoData(etichetta: 'Fine dei lavori', valore: fine, onCambia: (d) => aggiorna(() => fine = d)),
            const SizedBox(height: 12),
            CampoData(etichetta: 'Messa in esercizio', valore: esercizio, onCambia: (d) => aggiorna(() => esercizio = d)),
            const SizedBox(height: 12),
            CampoData(etichetta: 'Dichiarazione di conformità del', valore: conformita, onCambia: (d) => aggiorna(() => conformita = d)),
            for (final i in scelti) ...[
              const SizedBox(height: 12),
              Text('${i['tipo_nome']}: ${testoDi(i['descrizione'])}'),
              TextField(
                key: ValueKey('potenza-${i['chiave']}'),
                controller: potenze['${i['chiave']}'],
                keyboardType: const TextInputType.numberWithOptions(decimal: true),
                decoration: const InputDecoration(labelText: 'Potenza (kW), se la sai', isDense: true),
              ),
            ],
          ])),
      salva: () async {
        num? potenza(Riga i) {
          final t = potenze['${i['chiave']}']!.text.trim();
          if (t.isEmpty) return null;
          return num.tryParse(t.replaceAll('.', '').replaceAll(',', '.')) ?? (throw 'La potenza «$t» non è un numero.');
        }

        await api.post('${widget.indirizzo}/impianti', {
          'versione': widget.consegna['versione'],
          'scelti': [for (final i in scelti) {'chiave': i['chiave'], 'potenza_kw': ?potenza(i)}],
          for (final (k, d) in [('data_fine_lavori', fine), ('data_esercizio', esercizio), ('data_conformita', conformita)]) k: d == null ? null : isoData(d),
        });
      },
    );
    if (!ok || !mounted) return;
    _scelti.clear();
    mostraMessaggio(context, 'Interventi aperti in Manutenzione → Nuovi impianti');
    widget.cambiata(); // la versione della consegna è cambiata
    _leggi();
  }

  @override
  Widget build(BuildContext context) => _Sezione(
        chiave: 'consegna-impianti',
        titolo: 'Impianti che aprono adempimenti',
        sotto: 'Caldaie, ascensori, gruppi elettrogeni e altri: denunce, registrazioni e verifiche da fare',
        figli: [
          if (_dati == null)
            Align(
              alignment: Alignment.centerLeft,
              child: FilledButton.tonal(key: const ValueKey('consegna-cerca-impianti'), onPressed: _leggi, child: const Text('Cerca nei modelli')),
            )
          else
            FutureBuilder<Riga>(
              future: _dati,
              builder: (context, s) {
                if (s.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Ricerca in corso'));
                if (s.hasError) return Text('${s.error}');
                final impianti = elencoDi(s.data!['impianti']), puo = s.data!['puo_aprire'] == true;
                return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  if (impianti.isEmpty) const Text('Nessuno riconosciuto nei modelli.'),
                  if (impianti.isNotEmpty)
                    Align(
                      alignment: Alignment.centerRight,
                      child: ScaricaTabella.mappe(titolo: 'Impianti con adempimenti', compatto: true, elenco: impianti, colonne: {
                        'Tipo': 'tipo_nome', 'Descrizione': 'descrizione', 'Ubicazione': 'ubicazione', 'Codice': 'codice_impianto', //
                        'Adempimenti': (i) => vociDi(i['adempimenti']).length, 'Già in Manutenzione': (i) => i['intervento'] != null,
                      }),
                    ),
                  for (final i in impianti)
                    CheckboxListTile(
                      key: ValueKey('impianto-${i['chiave']}'),
                      contentPadding: EdgeInsets.zero,
                      controlAffinity: ListTileControlAffinity.leading,
                      value: i['intervento'] != null || _scelti.contains(i['chiave']),
                      onChanged: i['intervento'] != null || !puo || soloConsultazione(context)
                          ? null
                          : (v) => setState(() => v == true ? _scelti.add('${i['chiave']}') : _scelti.remove(i['chiave'])),
                      title: Text('${i['tipo_nome']}: ${testoDi(i['descrizione'])}'),
                      subtitle: Text([
                        testoDi(i['ubicazione']),
                        testoDi(i['codice_impianto']),
                        i['intervento'] != null ? 'già in Manutenzione → Nuovi impianti' : 'da valutare ${conta(vociDi(i['adempimenti']).length, 'adempimento', 'adempimenti')}',
                      ].where((x) => x.isNotEmpty).join(' · ')),
                    ),
                  Text(testoDi(s.data!['nota']), style: Theme.of(context).textTheme.bodySmall),
                  const SizedBox(height: 8),
                  Wrap(spacing: 8, runSpacing: 8, children: [
                    if (puo && impianti.isNotEmpty)
                      AzioneModifica(
                        child: FilledButton(
                          key: const ValueKey('consegna-apri-impianti'),
                          onPressed: _scelti.isEmpty ? null : () => _apri(impianti),
                          child: Text('Apri i ${_scelti.length} scelti in Manutenzione'),
                        ),
                      ),
                    if (vedeScheda(context, 'manutenzione', 'Nuovi impianti'))
                      TextButton(onPressed: () => NavigazioneAura.istanza.vai('manutenzione', scheda: 'Nuovi impianti'), child: const Text('Vai a Nuovi impianti')),
                  ]),
                ]);
              },
            ),
        ],
      );
}

class _Storico extends StatelessWidget {
  const _Storico(this.passi);

  final List<Riga> passi;

  @override
  Widget build(BuildContext context) => _Sezione(
        chiave: 'consegna-storico',
        titolo: 'Storico (${passi.length})',
        figli: [
          for (final p in passi.reversed)
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              leading: Icon(statiConsegna[p['stato']]?.$2 ?? Icons.circle_outlined),
              title: Text([statiConsegna[p['stato']]?.$1 ?? testoDi(p['stato']), if (p['data'] != null) 'il ${formatData(p['data'])}'].join(' ')),
              subtitle: Text([testoDi(p['nota']), testoDi(p['chi']), dataOra(p['quando'])].where((x) => x.isNotEmpty).join(' · ')),
            ),
        ],
      );
}
