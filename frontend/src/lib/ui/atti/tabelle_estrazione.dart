import 'package:flutter/material.dart';

import '../../util/scelta_file.dart';
import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'documentali.dart';
import 'tabelle_estrazione_finestre.dart';

const percorsoTabelle = '/api/v1/tabelle-estrazione';

/// Atti → Tabelle (31/12/2026): le stesse domande a molti documenti. Righe = documenti, colonne = domande; le celle le riempie il worker.
class TabelleEstrazionePagina extends StatefulWidget {
  const TabelleEstrazionePagina({super.key});

  @override
  State<TabelleEstrazionePagina> createState() => _TabelleEstrazionePaginaState();
}

class _TabelleEstrazionePaginaState extends State<TabelleEstrazionePagina> {
  late Future<List<Mappa>> _elenco = _leggi();
  String? _aperta;

  Future<List<Mappa>> _leggi() => apiDi(context).get(percorsoTabelle).then((r) => elencoDi((r as Map)['tabelle']));

  Future<void> _nuova() async {
    final id = await showDialog<String>(context: context, builder: (_) => const NuovaTabella());
    if (id != null && mounted) setState(() => _aperta = id);
  }

  void _chiudi() => setState(() {
        _aperta = null;
        _elenco = _leggi();
      });

  static const _stati = {'bozza': 'Da completare', 'in_coda': 'In lavorazione', 'completata': 'Completata', 'annullata': 'Fermata'};

  @override
  Widget build(BuildContext context) {
    if (_aperta case final id?) return TabellaEstrazione(key: ValueKey(id), id: id, suChiudi: _chiudi);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Expanded(
        child: Caricamento<List<Mappa>>(
          future: _elenco,
          riprova: () => setState(() => _elenco = _leggi()),
          builder: (context, tabelle) => ListView(padding: const EdgeInsets.all(12), children: [
            Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              AzioneModifica(
                child: FilledButton.icon(onPressed: _nuova, icon: const Icon(Icons.add), label: const Text('Nuova tabella')),
              ),
              ScaricaTabella.mappe(titolo: 'Tabelle di estrazione', elenco: tabelle, colonne: {
                'Titolo': 'titolo', 'Stato': (r) => _stati[r['stato']], 'Documenti': 'documenti', 'Domande': 'colonne', 'Celle': 'celle',
                'Da controllare': 'da_controllare', 'Creata il': 'creata_il',
              }), // fmt: skip
            ]),
            const SizedBox(height: 8),
            if (tabelle.isEmpty)
              const Padding(padding: EdgeInsets.all(24), child: Text('Nessuna tabella. Scegli i documenti, scrivi le domande e AURA riempie le celle.'))
            else
              SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: TabellaLettura(DataTable(
                  showCheckboxColumn: false,
                  columns: const [
                    DataColumn(label: Text('')),
                    DataColumn(label: Text('Titolo')),
                    DataColumn(label: Text('Stato')),
                    DataColumn(label: Text('Documenti'), numeric: true),
                    DataColumn(label: Text('Celle'), numeric: true),
                    DataColumn(label: Text('Da controllare'), numeric: true),
                    DataColumn(label: Text('Creata il')),
                  ],
                  rows: [
                    for (final t in tabelle)
                      DataRow(cells: [
                        DataCell(TextButton(onPressed: () => setState(() => _aperta = '${t['id']}'), child: const Text('Apri'))),
                        DataCell(Text('${t['titolo']}')),
                        DataCell(Text(_stati[t['stato']] ?? '${t['stato']}')),
                        DataCell(Text('${t['documenti']}')),
                        DataCell(Text('${t['fatte']} su ${t['celle']}')),
                        DataCell(Text('${t['da_controllare']}')),
                        DataCell(Text(formatData(t['creata_il']))),
                      ]),
                  ],
                )),
              ),
          ]),
        ),
      ),
    ]);
  }
}

/// Una tabella aperta.
class TabellaEstrazione extends StatefulWidget {
  const TabellaEstrazione({super.key, required this.id, required this.suChiudi});

  final String id;
  final VoidCallback suChiudi;

  @override
  State<TabellaEstrazione> createState() => _TabellaEstrazioneState();
}

class _TabellaEstrazioneState extends State<TabellaEstrazione> with RileggeMentreLavora {
  Mappa? _t;
  Object? _errore;
  bool _soloIncerte = false;

  String get _base => '$percorsoTabelle/${widget.id}';

  bool get _inLavoro => _t?['stato'] == 'in_coda';

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  Future<void> _leggi() async {
    try {
      _mostra(await apiDi(context).get(_base));
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  void _mostra(Object? r) {
    if (!mounted || r is! Map) return;
    setState(() {
      _t = r.cast<String, dynamic>();
      _errore = null;
    });
    rileggiSe(_inLavoro, _leggi);
  }

  Future<void> _fai(Future<Object?> Function() azione) async {
    try {
      _mostra(await azione());
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _carica() async {
    final file = await scegliFiles(formatiDocumento);
    if (file.isEmpty || !mounted) return;
    await _fai(() => apiDi(context).postMultipartFiles('$_base/file', campi: const {}, campoFile: 'file', files: [for (final f in file) (f.name, f.bytes)]));
  }

  Future<void> _daContratto() async {
    final scelti = await showDialog<List<String>>(context: context, builder: (_) => const ScegliDocumenti());
    if (scelti == null || scelti.isEmpty || !mounted) return;
    await _fai(() => apiDi(context).post('$_base/documenti', {'documenti': scelti}));
  }

  Future<void> _colonne() async {
    final nuove = await showDialog<List<Mappa>>(context: context, builder: (_) => EditorColonne(colonne: elencoDi(_t!['colonne'])));
    if (nuove == null || !mounted) return;
    await _fai(() => apiDi(context).put(_base, {'colonne': nuove}));
  }

  Future<void> _elimina() async {
    if (!await conferma(context, 'Eliminare la tabella?', 'Si perdono le risposte e i file caricati. I documenti dei contratti non si toccano.')) return;
    if (!mounted) return;
    try {
      await apiDi(context).delete(_base);
      widget.suChiudi();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _togli(Mappa riga) async {
    if (!await conferma(context, 'Togliere «${riga['nome']}»?', 'Si perdono anche le sue risposte.') || !mounted) return;
    await _fai(() async {
      final api = apiDi(context);
      await api.delete('$_base/righe/${riga['id']}');
      return api.get(_base);
    });
  }

  Future<void> _rifaiColonna(Mappa c) async {
    if (!await conferma(context, 'Rifare «${c['titolo']}»?', 'AURA ripete la domanda su tutti i documenti. Le correzioni a mano restano.') || !mounted) return;
    await _fai(() => apiDi(context).post('$_base/rifai', {'colonna_id': c['id']}));
  }

  Future<void> _apriCella(Mappa cella) async {
    await showDialog<void>(context: context, builder: (_) => FinestraCella(tabella: widget.id, cella: cella, bloccata: _inLavoro));
    if (mounted) await _leggi();
  }

  static bool incerta(Mappa? x) =>
      x != null && (x['stato'] == 'errore' || x['esito'] == 'da_controllare') && x['corretta'] != true && x['controllata'] != true;

  DataCell _cella(Mappa colonna, Mappa? x) {
    if (x == null) return const DataCell(Text('—'));
    final colori = Theme.of(context).colorScheme;
    final corretta = x['corretta'] == true;
    final testo = switch (x['stato']) {
      'in_coda' || 'in_corso' => '…',
      'errore' when !corretta => 'Non riuscita',
      'fatta' || 'errore' => testoValore('${colonna['tipo']}', corretta ? x['valore_corretto'] : x['valore']),
      _ => corretta ? testoValore('${colonna['tipo']}', x['valore_corretto']) : '',
    };
    return DataCell(
      Tooltip(
        message: '${x['motivo'] ?? ''}',
        child: Container(
          constraints: const BoxConstraints(maxWidth: 260),
          padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
          color: incerta(x) ? colori.tertiaryContainer : null,
          child: Row(mainAxisSize: MainAxisSize.min, children: [
            if (incerta(x)) Icon(Icons.help_outline, size: 14, color: colori.onTertiaryContainer, semanticLabel: 'Da controllare'),
            if (corretta) Icon(Icons.edit, size: 14, color: colori.primary, semanticLabel: 'Corretta a mano'),
            if (x['controllata'] == true && !corretta) Icon(Icons.check, size: 14, color: colori.primary, semanticLabel: 'Confermata'),
            Flexible(child: Text(testo, overflow: TextOverflow.ellipsis, style: incerta(x) ? TextStyle(color: colori.onTertiaryContainer) : null)),
          ]),
        ),
      ),
      onTap: () => _apriCella(x),
    );
  }

  @override
  Widget build(BuildContext context) {
    final t = _t;
    if (t == null) {
      return Center(child: _errore == null ? const CircularProgressIndicator() : TextButton(onPressed: widget.suChiudi, child: Text('$_errore')));
    }
    final colonne = elencoDi(t['colonne']);
    final tutte = elencoDi(t['righe']);
    final righe = _soloIncerte ? [for (final r in tutte) if ((r['celle'] as Map).values.any((x) => incerta((x as Map).cast()))) r] : tutte;
    final n = (t['conteggi'] as Map).cast<String, dynamic>();
    final daFare = (n['da_fare'] as int) + (n['errori'] as int);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(4, 8, 12, 4),
        child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          IconButton(tooltip: 'Torna alle tabelle', onPressed: widget.suChiudi, icon: const Icon(Icons.arrow_back)),
          Text('${t['titolo']}', style: Theme.of(context).textTheme.titleMedium),
          if (_inLavoro)
            AzioneModifica(
              child: FilledButton.tonalIcon(
                  onPressed: () => _fai(() => apiDi(context).post('$_base/annulla')), icon: const Icon(Icons.stop), label: const Text('Ferma')),
            )
          else ...[
            AzioneModifica(
              child: FilledButton.icon(
                onPressed: daFare == 0 || tutte.isEmpty ? null : () => _fai(() => apiDi(context).post('$_base/avvia')),
                icon: const Icon(Icons.play_arrow),
                label: Text(daFare == 0 ? 'Riempi' : 'Riempi $daFare celle'),
              ),
            ),
            AzioneModifica(child: OutlinedButton.icon(onPressed: _carica, icon: const Icon(Icons.upload_file), label: const Text('Carica file'))),
            AzioneModifica(child: OutlinedButton.icon(onPressed: _daContratto, icon: const Icon(Icons.folder_open), label: const Text('Da un contratto'))),
            AzioneModifica(child: OutlinedButton.icon(onPressed: _colonne, icon: const Icon(Icons.view_column_outlined), label: const Text('Domande'))),
          ],
          ScaricaTabella.server(titolo: '${t['titolo']}', percorso: '$_base/esporta', attivo: tutte.isNotEmpty),
          for (final r in elencoDi(t['registri']))
            AzioneModifica(
              child: Tooltip(
                message: 'Un Excel da importare in «${r['titolo']}». Le celle da controllare restano vuote',
                child: OutlinedButton.icon(
                  onPressed: () => scaricaFile(context, '$_base/registro/${r['codice']}', '${r['codice']}_da_importare.xlsx'),
                  icon: const Icon(Icons.drive_file_move_outline),
                  label: Text('Per ${r['titolo']}'),
                ),
              ),
            ),
          AzioneModifica(child: IconButton(tooltip: 'Elimina la tabella', onPressed: _elimina, icon: const Icon(Icons.delete_outline))),
        ]),
      ),
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12),
        child: Wrap(spacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text('${tutte.length} documenti, ${n['fatte']} celle su ${n['totale']}'),
          FilterChip(
            label: Text('${n['da_controllare']} da controllare'),
            selected: _soloIncerte,
            onSelected: (v) => setState(() => _soloIncerte = v),
          ),
          if ((n['errori'] as int) > 0) Text('${n['errori']} non riuscite', style: TextStyle(color: Theme.of(context).colorScheme.error)),
        ]),
      ),
      if (_inLavoro) LinearProgressIndicator(value: (n['totale'] as int) == 0 ? null : (n['fatte'] as int) / (n['totale'] as int)),
      Expanded(
        child: tutte.isEmpty
            ? const Center(child: Text('Aggiungi i documenti: caricali o sceglili da un contratto.'))
            : SingleChildScrollView(
                child: SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  padding: const EdgeInsets.all(12),
                  child: TabellaLettura(DataTable(
                    columns: [
                      const DataColumn(label: Text('Documento')),
                      for (final c in colonne)
                        DataColumn(label: Tooltip(message: '${c['domanda']}', child: Text('${c['titolo']}'))),
                    ],
                    rows: [
                      for (final r in righe)
                        DataRow(cells: [
                          DataCell(
                            Tooltip(
                              message: '${r['errore'] ?? r['nome']}',
                              child: Row(mainAxisSize: MainAxisSize.min, children: [
                                if (r['stato'] == 'non_letto') Icon(Icons.error_outline, size: 16, color: Theme.of(context).colorScheme.error, semanticLabel: 'Non letto'),
                                ConstrainedBox(constraints: const BoxConstraints(maxWidth: 260), child: Text('${r['nome']}', overflow: TextOverflow.ellipsis)),
                              ]),
                            ),
                            onLongPress: _inLavoro || soloConsultazione(context) ? null : () => _togli(r),
                          ),
                          for (final c in colonne) _cella(c, ((r['celle'] as Map)[c['id']] as Map?)?.cast<String, dynamic>()),
                        ]),
                    ],
                  )),
                ),
              ),
      ),
      if (!_inLavoro && tutte.isNotEmpty && !soloConsultazione(context))
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 0, 12, 8),
          child: Wrap(spacing: 8, children: [
            PopupMenuButton<Mappa>(
              tooltip: 'Rifai una colonna',
              onSelected: _rifaiColonna,
              itemBuilder: (_) => [for (final c in colonne) PopupMenuItem(value: c, child: Text('${c['titolo']}'))],
              child: const Padding(padding: EdgeInsets.all(8), child: Text('Rifai una colonna ▾')),
            ),
            PopupMenuButton<Mappa>(
              tooltip: 'Togli un documento',
              onSelected: _togli,
              itemBuilder: (_) => [for (final r in tutte) PopupMenuItem(value: r, child: Text('${r['nome']}'))],
              child: const Padding(padding: EdgeInsets.all(8), child: Text('Togli un documento ▾')),
            ),
          ]),
        ),
    ]);
  }
}
