import 'package:flutter/material.dart';

import '../../../api/api_client.dart';
import '../../../util/download.dart';
import '../../../util/scelta_file.dart';
import '../../comune/tabella_lettura.dart';
import '../../comuni.dart';
import '../../contabilita/comune.dart' show euro, giorno;
import '../../contabilita/lavori_comune.dart' show CasellaData, CasellaNumero, FinestraLavori, Tendina, numeroONull, perCasella;
import '../../scarica_tabella.dart' show ScaricaTabella;
import '../procedimento_api.dart' show Avvisi;
import 'cronoprogramma.dart' show Mappa, baseCronoprogramma;

const _tipi = {'progetto': 'Di progetto', 'contrattuale': 'Contrattuale', 'aggiornato': 'Aggiornato'};

/// Che cosa c'è sotto i pulsanti di una finestra: l'errore del salvataggio.
Widget _erroreIn(BuildContext context, String? errore) => errore == null
    ? const SizedBox.shrink()
    : Padding(padding: const EdgeInsets.only(top: 8), child: Semantics(liveRegion: true, child: Text(errore, style: TextStyle(color: Theme.of(context).colorScheme.error))));

/// Versione nuova (vuota o copia di [copia]) o dati di [versione]. Restituisce la versione dell'API.
class FinestraVersione extends StatefulWidget {
  const FinestraVersione({super.key, required this.api, required this.contratto, this.copia, this.versione, this.prima = false, this.consegna});

  final ApiClient api;
  final String contratto;
  final Mappa? copia, versione;
  final bool prima;
  final Object? consegna;

  @override
  State<FinestraVersione> createState() => _FinestraVersioneState();
}

class _FinestraVersioneState extends State<FinestraVersione> {
  late final Mappa _da = widget.versione ?? const {};
  late final _nome = TextEditingController(text: '${_da['nome'] ?? ''}');
  late final _atto = TextEditingController(text: '${_da['atto'] ?? ''}');
  late final _giorni = TextEditingController(text: '${_da['giorni_termini'] ?? 0}');
  late final _note = TextEditingController(text: '${_da['note'] ?? ''}');
  late String _tipo = '${_da['tipo'] ?? (widget.copia == null ? 'contrattuale' : 'aggiornato')}';
  late DateTime? _inizio = daIso((_da['inizio'] ?? widget.copia?['inizio'] ?? widget.consegna) as String?);
  late DateTime? _data = daIso(_da['data'] as String?);
  late bool _vigente = widget.prima;
  String? _errore;
  bool _lavoro = false;

  Future<void> _salva() async {
    final dati = {'nome': _nome.text.trim(), 'tipo': _tipo, 'inizio': _inizio == null ? null : isoData(_inizio!), 'data': _data == null ? null : isoData(_data!), 'atto': _atto.text.trim()};
    Object? r;
    final fatto = await salvaDallaFinestra(context, () async {
      final v = widget.versione;
      r = v == null
          ? await widget.api.post('$baseCronoprogramma/${widget.contratto}/versioni', {...dati, 'da': widget.copia?['id'], 'vigente': _vigente})
          : await widget.api.put('$baseCronoprogramma/versioni/${v['id']}',
              {...dati, 'versione': v['versione'], 'giorni_termini': int.tryParse(_giorni.text.trim()) ?? _giorni.text.trim(), 'note': _note.text.trim()});
    }, (e, l) => setState(() {
          _errore = e;
          _lavoro = l;
        }));
    if (fatto && mounted) Navigator.pop(context, r);
  }

  @override
  Widget build(BuildContext context) => LiberaAllaFine(
        [_nome, _atto, _giorni, _note],
        child: FinestraLavori(
          titolo: widget.versione != null ? 'Dati della versione' : (widget.copia == null ? 'Nuovo cronoprogramma' : 'Copia di «${widget.copia!['nome']}»'),
          larghezza: 620,
          azioni: [
            TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
            FilledButton(onPressed: _lavoro ? null : _salva, child: const Text('Salva')),
          ],
          corpo: ListView(padding: const EdgeInsets.all(16), children: [
            TextField(controller: _nome, maxLength: 150, decoration: const InputDecoration(labelText: 'Nome', hintText: 'Vuoto: Cronoprogramma n. …')),
            const SizedBox(height: 8),
            Wrap(spacing: 16, runSpacing: 16, children: [
              Tendina<String>('Tipo', _tipo, _tipi, (v) => setState(() => _tipo = v ?? _tipo), larghezza: 200),
              CasellaData('Inizio dei lavori', _inizio, (d) => setState(() => _inizio = d)),
              CasellaData('Data del documento', _data, (d) => setState(() => _data = d)),
            ]),
            const SizedBox(height: 4),
            Text('Dall\'inizio partono le attività che non hanno una data propria né un legame.', style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(height: 12),
            TextField(controller: _atto, maxLength: 255, decoration: const InputDecoration(labelText: 'Numero o atto che lo approva (facoltativo)')),
            if (widget.versione != null) ...[
              CasellaNumero(_giorni, 'Sospensioni e proroghe già comprese', suffisso: 'giorni', aiuto: 'Giorni già contati nelle date: «Sposta dopo sospensione» aggiunge solo gli altri', larghezza: 320),
              const SizedBox(height: 12),
              TextField(controller: _note, maxLines: 3, minLines: 1, decoration: const InputDecoration(labelText: 'Note')),
            ] else
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                controlAffinity: ListTileControlAffinity.leading,
                value: _vigente,
                onChanged: (v) => setState(() => _vigente = v ?? false),
                title: const Text('È subito quello vigente'),
                subtitle: Text(widget.prima ? 'È il primo cronoprogramma del contratto' : 'La versione vigente di adesso diventa superata'),
              ),
            _erroreIn(context, _errore),
          ]),
        ),
      );
}

/// Importa un file: anteprima con avvisi ed errori, poi crea una versione nuova.
class FinestraImportaCronoprogramma extends StatefulWidget {
  const FinestraImportaCronoprogramma({super.key, required this.api, required this.contratto, required this.scegli, this.prima = false});

  final ApiClient api;
  final String contratto;
  final Future<FileScelto?> Function(List<String> estensioni) scegli;
  final bool prima;

  @override
  State<FinestraImportaCronoprogramma> createState() => _FinestraImportaState();
}

class _FinestraImportaState extends State<FinestraImportaCronoprogramma> {
  final _nome = TextEditingController();
  FileScelto? _file;
  Mappa? _letto;
  String _tipo = 'contrattuale';
  DateTime? _inizio;
  late bool _vigente = widget.prima;
  String? _errore;
  bool _lavoro = false;

  Future<Mappa?> _manda({required bool conferma}) async {
    Mappa? r;
    final f = _file!;
    final fatto = await salvaDallaFinestra(context, () async {
      r = await widget.api.postMultipart('$baseCronoprogramma/${widget.contratto}/importa',
          campi: {'tipo': _tipo, if (_inizio != null) 'inizio': isoData(_inizio!), if (conferma) ...{'conferma': '1', 'nome': _nome.text.trim(), if (_vigente) 'vigente': '1'}},
          campoFile: 'file', bytes: f.bytes, nomeFile: f.name) as Mappa;
    }, (e, l) => setState(() {
          _errore = e;
          _lavoro = l;
        }));
    if (mounted) setState(() => _lavoro = false);
    return fatto ? r : null;
  }

  Future<void> _scegli() async {
    final f = await widget.scegli(const ['xml', 'xlsx', 'ods', 'csv', 'mpp']);
    if (f == null || !mounted) return;
    setState(() {
      _file = f;
      _letto = null;
      _inizio = null;
    });
    await _leggi();
    if (_letto != null) _nome.text = '${_letto!['nome'] ?? ''}';
  }

  Future<void> _leggi() async {
    final r = await _manda(conferma: false);
    if (r != null && mounted) setState(() => _letto = r);
  }

  Future<void> _conferma() async {
    final r = await _manda(conferma: true);
    if (r != null && mounted) Navigator.pop(context, r['cronoprogramma']);
  }

  @override
  Widget build(BuildContext context) {
    final l = _letto, errori = (l?['errori'] as List? ?? const []);
    final righe = (l?['attivita'] as List? ?? const []).cast<Mappa>();
    final testi = Theme.of(context).textTheme;
    return LiberaAllaFine(
      [_nome],
      child: FinestraLavori(
        titolo: 'Importa un cronoprogramma',
        larghezza: 980,
        azioni: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: l == null || errori.isNotEmpty || l['inizio'] == null || _lavoro ? null : _conferma, child: const Text('Crea la versione')),
        ],
        corpo: ListView(padding: const EdgeInsets.all(16), children: [
          const Text('Da MS Project: «Salva con nome» e scegli il formato XML. Da Excel, LibreOffice o CSV: parti dal modello. Niente si scrive finché non confermi.'),
          const SizedBox(height: 12),
          Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
            FilledButton.tonalIcon(onPressed: _lavoro ? null : _scegli, icon: const Icon(Icons.upload_file_outlined), label: Text(_file == null ? 'Scegli il file' : 'Cambia file')),
            TextButton.icon(
              onPressed: () => salvaFile(widget.api, '$baseCronoprogramma/modello', 'modello_cronoprogramma.xlsx', query: {'formato': 'xlsx'}),
              icon: const Icon(Icons.table_view_outlined),
              label: const Text('Scarica il modello Excel'),
            ),
            if (_file != null) Text(_file!.name),
          ]),
          if (_lavoro) const Padding(padding: EdgeInsets.only(top: 12), child: LinearProgressIndicator()),
          _erroreIn(context, _errore),
          if (l != null) ...[
            const SizedBox(height: 12),
            if (errori.isNotEmpty) ...[
              Text('Da correggere nel file', style: testi.titleSmall),
              for (final e in errori) Padding(padding: const EdgeInsets.symmetric(vertical: 2), child: Text('$e', style: TextStyle(color: Theme.of(context).colorScheme.error))),
            ] else ...[
              Wrap(spacing: 16, runSpacing: 16, children: [
                SizedBox(width: 280, child: TextField(controller: _nome, decoration: const InputDecoration(labelText: 'Nome', isDense: true))),
                Tendina<String>('Tipo', _tipo, _tipi, (v) => setState(() => _tipo = v ?? _tipo), larghezza: 200),
                CasellaData('Inizio dei lavori', _inizio ?? daIso(l['inizio'] as String?), (d) {
                  setState(() => _inizio = d);
                  _leggi();
                }),
              ]),
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                controlAffinity: ListTileControlAffinity.leading,
                value: _vigente,
                onChanged: (v) => setState(() => _vigente = v ?? false),
                title: const Text('È subito quello vigente'),
              ),
              Text([
                '${righe.length} attività',
                if (l['dal'] != null) 'dal ${giorno(l['dal'])} al ${giorno(l['al'])}',
                l['importo'] == null ? 'senza importi' : 'importo ${euro(l['importo'])} €',
              ].join(' · '), style: testi.titleSmall),
            ],
            Avvisi(l['avvisi'] as List),
            if (righe.isNotEmpty) ...[
              const SizedBox(height: 8),
              Align(
                alignment: Alignment.centerLeft,
                child: ScaricaTabella.mappe(titolo: 'Attività lette dal file', elenco: righe, colonne: const {
                  'Codice': 'codice', 'Attività': 'nome', 'Inizio': 'inizio', 'Giorni': 'durata', 'Fine': 'fine', 'Dopo di': 'predecessori', 'Importo': 'importo', //
                }),
              ),
              SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: TabellaLettura(DataTable(
                  columnSpacing: 20,
                  dataRowMinHeight: 30,
                  dataRowMaxHeight: 36,
                  columns: const [
                    DataColumn(label: Text('Codice')), DataColumn(label: Text('Attività')), DataColumn(label: Text('Inizio')), DataColumn(numeric: true, label: Text('Giorni')),
                    DataColumn(label: Text('Fine')), DataColumn(label: Text('Dopo di')), DataColumn(numeric: true, label: Text('Importo €')), //
                  ],
                  rows: [
                    for (final a in righe.take(200))
                      DataRow(cells: [
                        DataCell(Text('${a['codice']}')),
                        DataCell(ConstrainedBox(constraints: const BoxConstraints(maxWidth: 320), child: Text('${'    ' * (a['livello'] as int)}${a['nome']}', overflow: TextOverflow.ellipsis))),
                        DataCell(Text(l['dal'] == null ? '–' : giorno(a['inizio']))),
                        DataCell(Text('${a['durata'] ?? '–'}')),
                        DataCell(Text(l['dal'] == null ? '–' : giorno(a['fine']))),
                        DataCell(Text('${a['predecessori']}')),
                        DataCell(Text(euro(a['importo']))),
                      ]),
                  ],
                )),
              ),
              if (righe.length > 200) Text('Qui le prime 200: si importano tutte.', style: testi.bodySmall),
            ],
          ],
        ]),
      ),
    );
  }
}

/// Le attività dalle categorie di un computo del contratto.
class FinestraDalComputo extends StatefulWidget {
  const FinestraDalComputo({super.key, required this.api, required this.contratto, required this.versione});

  final ApiClient api;
  final String contratto;
  final Mappa versione;

  @override
  State<FinestraDalComputo> createState() => _FinestraDalComputoState();
}

class _FinestraDalComputoState extends State<FinestraDalComputo> {
  final _ribasso = TextEditingController();
  List<Mappa>? _computi;
  String? _scelto, _errore;
  String _per = 'categorie';
  Mappa? _anteprima;
  bool _lavoro = false;

  @override
  void initState() {
    super.initState();
    widget.api.get('$baseCronoprogramma/${widget.contratto}/computi').then((r) {
      if (!mounted) return;
      setState(() {
        _computi = ((r as Mappa)['computi'] as List).cast<Mappa>();
        _scelto = _computi!.firstOrNull?['id'] as String?;
        _ribasso.text = perCasella(r['ribasso']);
      });
      if (_scelto != null) _leggi();
    }, onError: (Object e) {
      if (mounted) setState(() => _errore = '$e');
    });
  }

  Future<void> _leggi({bool conferma = false}) async {
    final c = _computi!.firstWhere((x) => x['id'] == _scelto);
    Mappa? r;
    final fatto = await salvaDallaFinestra(context, () async {
      r = await widget.api.post('$baseCronoprogramma/versioni/${widget.versione['id']}/computo', {
        'versione': widget.versione['versione'], 'origine': c['origine'], 'id': c['id'], 'per': _per, 'ribasso': numeroONull(_ribasso), 'conferma': conferma, //
      }) as Mappa;
    }, (e, l) => setState(() {
          _errore = e;
          _lavoro = l;
        }));
    if (!mounted) return;
    setState(() => _lavoro = false);
    if (!fatto) return;
    if (conferma) {
      Navigator.pop(context, r!['cronoprogramma']);
    } else {
      setState(() => _anteprima = r);
    }
  }

  @override
  Widget build(BuildContext context) {
    final a = _anteprima, gruppi = (a?['gruppi'] as List? ?? const []).cast<Mappa>();
    final computi = _computi;
    return LiberaAllaFine(
      [_ribasso],
      child: FinestraLavori(
        titolo: 'Attività dal computo',
        larghezza: 860,
        azioni: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: gruppi.isEmpty || _lavoro ? null : () => _leggi(conferma: true), child: const Text('Aggiungi le attività')),
        ],
        corpo: ListView(padding: const EdgeInsets.all(16), children: [
          if (computi == null && _errore == null) const LinearProgressIndicator(),
          if (computi != null && computi.isEmpty)
            const Text('Questo contratto non ha computi. Caricane uno in Contabilità → Computi e SAL, oppure preparane uno lì dal prezzario.')
          else if (computi != null) ...[
            const Text('Ogni categoria del computo diventa un\'attività con il suo importo. I giorni e i legami li scrivi tu dopo.'),
            const SizedBox(height: 12),
            Wrap(spacing: 16, runSpacing: 16, crossAxisAlignment: WrapCrossAlignment.center, children: [
              Tendina<String>('Computo', _scelto ?? '', {for (final c in computi) '${c['id']}': '${c['titolo']} (${c['tipo']})'}, (v) {
                setState(() => _scelto = v);
                _leggi();
              }, larghezza: 360),
              Tendina<String>('Un\'attività per ogni', _per, const {'categorie': 'Categoria', 'capitoli': 'Capitolo'}, (v) {
                setState(() => _per = v ?? _per);
                _leggi();
              }, larghezza: 200),
              CasellaNumero(_ribasso, 'Ribasso', suffisso: '%', aiuto: 'La sicurezza non si ribassa', larghezza: 160),
              OutlinedButton(onPressed: _lavoro ? null : _leggi, child: const Text('Ricalcola')),
            ]),
          ],
          _erroreIn(context, _errore),
          if (a != null) ...[
            Avvisi(a['avvisi'] as List),
            const SizedBox(height: 8),
            Wrap(spacing: 16, crossAxisAlignment: WrapCrossAlignment.center, children: [
              Text('Lordo ${euro(a['lordo'])} €, da mettere nel cronoprogramma ${euro(a['importo'])} €'),
              ScaricaTabella.mappe(titolo: 'Attività dal computo', elenco: gruppi, colonne: {
                'Attività': 'nome', 'Voci': 'voci', 'Lordo': (r) => num.tryParse('${r['lordo']}'), 'Sicurezza': (r) => num.tryParse('${r['sicurezza']}'), 'Importo': (r) => num.tryParse('${r['importo']}'), //
              }),
            ]),
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: TabellaLettura(DataTable(
                columnSpacing: 20,
                columns: const [
                  DataColumn(label: Text('Attività')), DataColumn(numeric: true, label: Text('Voci')), DataColumn(numeric: true, label: Text('Lordo €')),
                  DataColumn(numeric: true, label: Text('di cui sicurezza €')), DataColumn(numeric: true, label: Text('Importo €')), //
                ],
                rows: [
                  for (final g in gruppi)
                    DataRow(cells: [
                      DataCell(ConstrainedBox(constraints: const BoxConstraints(maxWidth: 360), child: Text('${g['nome']}', overflow: TextOverflow.ellipsis))),
                      DataCell(Text('${g['voci']}')),
                      DataCell(Text(euro(g['lordo']))),
                      DataCell(Text(euro(g['sicurezza']))),
                      DataCell(Text(euro(g['importo']))),
                    ]),
                ],
              )),
            ),
          ],
        ]),
      ),
    );
  }
}

/// Le attività non finite spostate dei giorni di sospensione e proroga: anteprima, poi una versione aggiornata.
class FinestraSpostamento extends StatefulWidget {
  const FinestraSpostamento({super.key, required this.api, required this.versione});

  final ApiClient api;
  final Mappa versione;

  @override
  State<FinestraSpostamento> createState() => _FinestraSpostamentoState();
}

class _FinestraSpostamentoState extends State<FinestraSpostamento> {
  final _giorni = TextEditingController(), _nome = TextEditingController(), _atto = TextEditingController();
  Mappa? _d;
  String? _errore;
  bool _lavoro = false;

  String get _url => '$baseCronoprogramma/versioni/${widget.versione['id']}/spostamento';

  @override
  void initState() {
    super.initState();
    _leggi(prima: true);
  }

  Future<void> _leggi({bool prima = false}) async {
    try {
      final r = await widget.api.get(_url, query: {if (!prima && _giorni.text.trim().isNotEmpty) 'giorni': _giorni.text.trim()}) as Mappa;
      if (!mounted) return;
      setState(() {
        _d = r;
        _errore = null;
        if (prima && (r['giorni'] as int) > 0) _giorni.text = '${r['giorni']}';
      });
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    }
  }

  Future<void> _salva() async {
    Object? r;
    final fatto = await salvaDallaFinestra(context, () async {
      r = await widget.api.post(_url, {'giorni': int.tryParse(_giorni.text.trim()) ?? _giorni.text.trim(), 'nome': _nome.text.trim(), 'atto': _atto.text.trim()});
    }, (e, l) => setState(() {
          _errore = e;
          _lavoro = l;
        }));
    if (fatto && mounted) Navigator.pop(context, r);
  }

  @override
  Widget build(BuildContext context) {
    final d = _d, righe = (d?['righe'] as List? ?? const []).cast<Mappa>();
    // si conferma solo ciò che si vede: cambiati i giorni si ricalcola
    final vista = d != null && righe.isNotEmpty && '${d['giorni']}' == _giorni.text.trim();
    return LiberaAllaFine(
      [_giorni, _nome, _atto],
      child: FinestraLavori(
        titolo: 'Sposta dopo una sospensione o una proroga',
        larghezza: 860,
        azioni: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: vista && !_lavoro ? _salva : null, child: const Text('Crea la versione aggiornata')),
        ],
        corpo: ListView(padding: const EdgeInsets.all(16), children: [
          const Text('Le attività finite restano dove sono, quelle in corso durano di più, le altre partono dopo. Nasce una versione nuova: questa non cambia.'),
          if (d == null && _errore == null) const Padding(padding: EdgeInsets.only(top: 12), child: LinearProgressIndicator()),
          _erroreIn(context, _errore),
          if (d != null) ...[
            const SizedBox(height: 12),
            Text('Dai verbali: ${d['giorni_sospensione']} giorni di sospensione e ${d['giorni_proroga']} di proroga; ${d['gia_compresi']} già compresi in questa versione.'),
            const SizedBox(height: 12),
            Wrap(spacing: 16, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
              CasellaNumero(_giorni, 'Sposta di', suffisso: 'giorni', larghezza: 160, cambia: () => setState(() {})),
              OutlinedButton(onPressed: _leggi, child: const Text('Ricalcola')),
              SizedBox(width: 260, child: TextField(controller: _nome, decoration: const InputDecoration(labelText: 'Nome (facoltativo)', isDense: true))),
              SizedBox(width: 260, child: TextField(controller: _atto, decoration: const InputDecoration(labelText: 'Verbale o atto (facoltativo)', isDense: true))),
            ]),
            Avvisi(d['avvisi'] as List),
            if (righe.isNotEmpty) ...[
              const SizedBox(height: 12),
              Wrap(spacing: 16, crossAxisAlignment: WrapCrossAlignment.center, children: [
                Text('Fine dei lavori: dal ${giorno(d['fine_prima'])} al ${giorno(d['fine'])}. Cambiano ${righe.length} attività, ${d['finite']} sono finite.'),
                ScaricaTabella.mappe(titolo: 'Attività spostate', elenco: righe, colonne: const {
                  'Codice': 'codice', 'Attività': 'nome', 'Inizio di prima': 'inizio_prima', 'Fine di prima': 'fine_prima', 'Inizio': 'inizio', 'Fine': 'fine', 'Come': 'come', //
                }),
              ]),
              SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: TabellaLettura(DataTable(
                  columnSpacing: 20,
                  columns: const [
                    DataColumn(label: Text('Attività')), DataColumn(label: Text('Prima')), DataColumn(label: Text('Dopo')), DataColumn(label: Text('Come')), //
                  ],
                  rows: [
                    for (final r in righe.take(200))
                      DataRow(cells: [
                        DataCell(ConstrainedBox(constraints: const BoxConstraints(maxWidth: 300), child: Text('${r['codice']} ${r['nome']}', overflow: TextOverflow.ellipsis))),
                        DataCell(Text('${giorno(r['inizio_prima'])} – ${giorno(r['fine_prima'])}')),
                        DataCell(Text('${giorno(r['inizio'])} – ${giorno(r['fine'])}')),
                        DataCell(Text('${r['come']}')),
                      ]),
                  ],
                )),
              ),
            ],
          ],
        ]),
      ),
    );
  }
}
