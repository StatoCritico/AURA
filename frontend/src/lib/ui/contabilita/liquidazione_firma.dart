import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/cartella_locale.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'liquidazione_comuni.dart';

/// Che cosa si firma e, per l'attestazione, le frasi che il RUP conferma una per una. Crea il lotto e ne prepara i file.
class FinestraLotto extends StatefulWidget {
  const FinestraLotto({super.key, required this.api, required this.situazione, required this.fatture});

  final ApiClient api;
  final Riga situazione;
  final List<Riga> fatture;

  @override
  State<FinestraLotto> createState() => _FinestraLottoState();
}

class _FinestraLottoState extends State<FinestraLotto> {
  late String _contenuto = '${(widget.situazione['impostazioni'] as Map)['contenuto']}';
  final Set<String> _conferme = {};
  bool _avvisi = false, _lavoro = false;
  Object? _errore;

  Map<String, dynamic> get _attestazione => ((widget.situazione['impostazioni'] as Map)['attestazione'] as Map).cast<String, dynamic>();

  Future<void> _crea() async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await widget.api.post('$baseLiquidazione/lotti', {
        'fatture': [for (final f in widget.fatture) f['id']],
        'contenuto': _contenuto,
        'conferme': _contenuto == 'attestazione' ? [for (final v in _attestazione['voci'] as List) if (_conferme.contains(v)) v] : const [],
        'conferma_avvisi': _avvisi,
      }) as Riga;
      if (!mounted) return;
      await mostraEscluse(context, righe(r['escluse']));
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

  @override
  Widget build(BuildContext context) {
    final contenuti = (widget.situazione['contenuti'] as Map).cast<String, String>();
    final conErrori = [for (final f in widget.fatture) if (f['livello'] == 'errore') f];
    final pronto = (_contenuto != 'attestazione' || _conferme.isNotEmpty) && (conErrori.isEmpty || _avvisi);
    final tema = Theme.of(context);
    return AlertDialog(
      title: Text('Prepara per la firma: ${quante(widget.fatture.length)}'),
      content: SizedBox(
        width: 560,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('Che cosa firmi', style: tema.textTheme.titleSmall),
            RadioGroup<String>(
              groupValue: _contenuto,
              onChanged: (v) => setState(() => _contenuto = v ?? _contenuto),
              child: Column(children: [
                for (final e in contenuti.entries)
                  RadioListTile<String>(value: e.key, title: Text(e.value), contentPadding: EdgeInsets.zero, dense: true),
              ]),
            ),
            if (_contenuto == 'attestazione') ...[
              const SizedBox(height: 8),
              Text('${_attestazione['titolo']}', style: tema.textTheme.titleSmall),
              Text('Nel documento vanno solo le frasi che spunti, uguali per tutte le fatture scelte.', style: tema.textTheme.bodySmall),
              for (final v in _attestazione['voci'] as List)
                CheckboxListTile(
                  value: _conferme.contains(v),
                  onChanged: (x) => setState(() => x == true ? _conferme.add('$v') : _conferme.remove(v)),
                  title: Text('$v'),
                  controlAffinity: ListTileControlAffinity.leading,
                  contentPadding: EdgeInsets.zero,
                  dense: true,
                ),
            ],
            if (conErrori.isNotEmpty) ...[
              const SizedBox(height: 8),
              Nota('${quante(conErrori.length)} con errori nei controlli:\n${[
                for (final f in conErrori.take(5)) '• n. ${f['numero']}: ${[for (final a in righe(f['avvisi'])) if (a['livello'] == 'errore') a['messaggio']].join('; ')}',
              ].join('\n')}', errore: true),
              CheckboxListTile(
                  key: const ValueKey('conferma-avvisi'),
                  value: _avvisi,
                  onChanged: (v) => setState(() => _avvisi = v ?? false),
                  title: const Text('Le ho controllate e le firmo lo stesso'),
                  controlAffinity: ListTileControlAffinity.leading,
                  contentPadding: EdgeInsets.zero),
            ],
            if (_errore != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text('$_errore', style: TextStyle(color: tema.colorScheme.error))),
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: _lavoro ? null : () => Navigator.pop(context, false), child: const Text('Annulla')),
        FilledButton(key: const ValueKey('crea-lotto'), onPressed: _lavoro || !pronto ? null : _crea, child: const Text('Prepara i documenti')),
      ],
    );
  }
}

/// Passo 2: scarico dei documenti del lotto e ricarico di quelli firmati.
class PassoFirma extends StatefulWidget {
  const PassoFirma({super.key, required this.situazione, required this.aggiorna, required this.avanti});

  final Riga situazione;
  final Future<void> Function() aggiorna;
  final VoidCallback avanti;

  @override
  State<PassoFirma> createState() => _PassoFirmaState();
}

class _PassoFirmaState extends State<PassoFirma> {
  late List<Riga> _lotti = righe(widget.situazione['lotti']);
  final Map<String, CartellaLocale> _cartelle = {}; // del computer, finché la pagina resta aperta
  final Map<String, String> _prese = {}; // file firmati già mandati: nome e dimensione
  final _motivo = TextEditingController();
  List<Riga>? _esiti;
  String? _progresso;
  bool _sostituisci = false, _lavoro = false;

  ApiClient get _api => context.read<ApiClient>();
  int get _massimo => ((widget.situazione['max_mb'] as int?) ?? 20) * 1024 * 1024;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => mounted ? _preparaTutti() : null);
  }

  @override
  void didUpdateWidget(PassoFirma vecchio) {
    super.didUpdateWidget(vecchio);
    if (!identical(vecchio.situazione, widget.situazione)) {
      _lotti = righe(widget.situazione['lotti']);
      if (!_lavoro) WidgetsBinding.instance.addPostFrameCallback((_) => mounted ? _preparaTutti() : null);
    }
  }

  @override
  void dispose() {
    _motivo.dispose();
    super.dispose();
  }

  void _metti(Riga lotto) => setState(() => _lotti = [for (final l in _lotti) l['id'] == lotto['id'] ? lotto : l]);

  Future<void> _fai(Future<void> Function() f) async {
    if (_lavoro) return;
    setState(() => _lavoro = true);
    await prova(context, f);
    if (mounted) {
      setState(() {
        _lavoro = false;
        _progresso = null;
      });
    }
  }

  /// I PDF si scrivono a gruppi: con tante fatture servono più richieste.
  Future<void> _preparaTutti() async {
    if (soloConsultazione(context) || !_lotti.any((l) => (l['da_preparare'] as int) > 0)) return;
    await _fai(() async {
      for (final l in [..._lotti]) {
        var lotto = l;
        var prima = -1;
        while ((lotto['da_preparare'] as int) > 0 && lotto['da_preparare'] != prima && mounted) {
          prima = lotto['da_preparare'] as int;
          setState(() => _progresso = 'Preparo i documenti di ${lotto['nome']}: ne restano $prima');
          lotto = await _api.post('$baseLiquidazione/lotti/${lotto['id']}/prepara') as Riga;
          if (mounted) _metti(lotto);
        }
      }
    });
  }

  Future<void> _salvaSulComputer(Riga l) => _fai(() async {
        final cartella = await scegliCartellaLocale();
        if (cartella == null || !mounted) return;
        final documenti = <String, Riga>{for (final d in righe(l['documenti'])) if (d['pronto'] == true) '${d['nome']}': d};
        var fatti = 0;
        for (final d in documenti.values) {
          if (!mounted) return;
          setState(() => _progresso = 'Salvo ${++fatti} di ${documenti.length} in «${cartella.nome}»');
          await cartella.scrivi('${d['nome']}', await _api.getBytes('$baseLiquidazione/documenti/${d['id']}/file'));
        }
        if (!mounted) return;
        setState(() => _cartelle['${l['id']}'] = cartella);
        mostraMessaggio(context, 'Documenti salvati in «${cartella.nome}». Firmali lì, poi premi «Rileggi la cartella»');
      });

  Future<void> _rileggiComputer(Riga l) => _fai(() async {
        final cartella = _cartelle['${l['id']}'] ?? await scegliCartellaLocale();
        if (cartella == null || !mounted) return;
        _cartelle['${l['id']}'] = cartella;
        final originali = {for (final d in righe(l['documenti'])) '${d['nome']}': d['dimensione']};
        // gli originali non firmati restano dove sono; tutto il resto lo riconosce AURA dal contenuto
        final file = [
          for (final f in await cartella.leggi(massimo: _massimo))
            if (originali[f.name] != f.bytes.length && _prese[f.name] != '${f.bytes.length}' && RegExp(r'\.(p7m|pdf|zip)$', caseSensitive: false).hasMatch(f.name)) f,
        ];
        if (!mounted) return;
        if (file.isEmpty) {
          mostraMessaggio(context, 'In «${cartella.nome}» non ci sono altri file firmati');
          return;
        }
        await _manda(file);
      });

  Map<String, String> get _opzioni => {if (_sostituisci) 'sostituisci': '1', if (_motivo.text.trim().isNotEmpty) 'motivo': _motivo.text.trim()};

  Future<void> _carica() => _fai(() async {
        final file = await scegliFiles(const ['p7m', 'pdf', 'zip']);
        if (file.isNotEmpty && mounted) await _manda(file);
      });

  /// Più richieste da pochi MB: un caricamento grande non supera i limiti del server e un errore di rete non fa ripartire da capo.
  Future<void> _manda(List<FileScelto> file) async {
    final esiti = <Riga>[for (final f in file) if (f.bytes.length > _massimo) {'file': f.name, 'esito': 'illeggibile', 'messaggio': 'File troppo grande'}];
    final gruppi = <List<(String, Uint8List)>>[];
    var peso = 0;
    for (final f in file.where((f) => f.bytes.length <= _massimo)) {
      if (gruppi.isEmpty || peso + f.bytes.length > _massimo * 0.7 || gruppi.last.length >= 40) {
        gruppi.add([]);
        peso = 0;
      }
      gruppi.last.add((f.name, f.bytes));
      peso += f.bytes.length;
    }
    try {
      for (final (i, g) in gruppi.indexed) {
        if (!mounted) return;
        setState(() => _progresso = 'Controllo le firme: gruppo ${i + 1} di ${gruppi.length}');
        final r = await _api.postMultipartFiles('$baseLiquidazione/firmati', campi: _opzioni, campoFile: 'file', files: g) as Riga;
        esiti.addAll(righe(r['esiti']));
        for (final (nome, byte) in g) {
          if (esiti.any((e) => e['file'] == nome && const ['firmato', 'sostituito', 'doppio'].contains(e['esito']))) _prese[nome] = '${byte.length}';
        }
      }
    } finally {
      if (mounted) setState(() => _esiti = esiti);
    }
    await widget.aggiorna();
  }

  Future<void> _annulla(Riga l) async {
    if (!await conferma(context, 'Annulla il lotto ${l['nome']}',
        'Le fatture non ancora firmate tornano da esaminare; quelle già firmate restano.')) {
      return;
    }
    await _fai(() async {
      await _api.delete('$baseLiquidazione/lotti/${l['id']}');
      await widget.aggiorna();
    });
  }

  Future<void> _chiudi(Riga l) async {
    await _fai(() async {
      final r = await _api.post('$baseLiquidazione/lotti/${l['id']}/chiudi') as Riga;
      if (mounted) mostraMessaggio(context, '${r['messaggio']}');
      await widget.aggiorna();
    });
  }

  Widget _lotto(Riga l) {
    final tema = Theme.of(context), pronto = (l['da_preparare'] as int) == 0, id = '${l['id']}';
    final totale = l['totale'] as int, firmati = l['firmati'] as int, errori = [for (final d in righe(l['documenti'])) if (d['errore'] != null) d];
    final finito = firmati + errori.length == totale;
    final libero = pronto && !_lavoro;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, spacing: 10, children: [
          Row(children: [
            Expanded(child: Text('Lotto ${l['nome']}: ${l['contenuto_nome']}', style: tema.textTheme.titleSmall)),
            Text('$firmati di $totale firmati'),
          ]),
          LinearProgressIndicator(value: totale == 0 ? 0 : firmati / totale),
          if (!finito)
            Wrap(spacing: 8, runSpacing: 8, children: [
              if (cartellaLocaleDisponibile) ...[
                AzioneModifica(
                  child: FilledButton.icon(
                      key: ValueKey('salva-$id'),
                      onPressed: libero ? () => _salvaSulComputer(l) : null,
                      icon: const Icon(Icons.create_new_folder_outlined),
                      label: const Text('Salva in una cartella del computer')),
                ),
                AzioneModifica(
                  child: OutlinedButton.icon(
                      onPressed: libero ? () => _rileggiComputer(l) : null, icon: const Icon(Icons.sync), label: const Text('Rileggi la cartella')),
                ),
              ],
              AzioneModifica(
                child: OutlinedButton.icon(
                    key: ValueKey('zip-$id'),
                    onPressed: libero ? () => salvaFile(_api, '$baseLiquidazione/lotti/$id/zip', 'da_firmare_${l['nome']}.zip') : null,
                    icon: const Icon(Icons.folder_zip_outlined),
                    label: const Text('Scarica lo ZIP')),
              ),
            ]),
          for (final d in errori) Text('${d['nome']}: ${d['errore']}', style: TextStyle(color: tema.colorScheme.error)),
          ExpansionTile(
            tilePadding: EdgeInsets.zero,
            title: Text('Documenti', style: tema.textTheme.bodyMedium),
            children: [
              ScaricaTabella.mappe(titolo: 'Documenti del lotto', elenco: righe(l['documenti']), colonne: {
                'Documento': 'nome', 'Firmato': (d) => d['firmato'] != null, 'File firmato': 'firmato', 'Firmatari': (d) => d['firmato'] == null ? null : firmatari(d['verifica']),
              }),
              for (final d in righe(l['documenti']).take(500))
                ListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(d['firmato'] != null ? Icons.verified_outlined : Icons.radio_button_unchecked, size: 20),
                  title: Text('${d['nome']}'),
                  subtitle: Text(d['firmato'] == null ? 'da firmare' : firmatari(d['verifica'])),
                ),
            ],
          ),
          Wrap(spacing: 8, children: [
            if (finito) AzioneModifica(child: FilledButton(onPressed: _lavoro ? null : () => _chiudi(l), child: const Text('Chiudi il lotto'))),
            if (!finito) AzioneModifica(child: TextButton(onPressed: _lavoro ? null : () => _annulla(l), child: const Text('Annulla il lotto'))),
          ]),
        ]),
      ),
    );
  }

  Widget _risultati(List<Riga> esiti) {
    final buoni = esiti.where((e) => e['esito'] == 'firmato' || e['esito'] == 'sostituito').length;
    final altri = [for (final e in esiti) if (e['esito'] != 'firmato' && e['esito'] != 'sostituito') e];
    final tema = Theme.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Acquisiti $buoni file su ${esiti.length}', style: tema.textTheme.titleSmall),
          for (final e in [...altri, ...esiti.where((e) => !altri.contains(e))].take(300))
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              leading: Icon(altri.contains(e) ? Icons.error_outline : Icons.verified_outlined, color: altri.contains(e) ? tema.colorScheme.error : tema.colorScheme.primary),
              title: Text('${e['file']}'),
              subtitle: Text([
                if (e['numero'] != null) '${e['fornitore'] ?? ''} n. ${e['numero']}',
                '${e['messaggio']}',
                if ((e['firme'] as List?)?.isNotEmpty ?? false) firmatari(e),
                for (final a in (e['avvisi'] as List? ?? const [])) '$a',
              ].join('\n')),
            ),
          if (buoni > 0)
            Padding(
                padding: const EdgeInsets.only(top: 8),
                child: FilledButton(onPressed: widget.avanti, child: const Text('Avanti: assegna e trasmetti'))),
        ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final piccolo = Theme.of(context).textTheme.bodySmall;
    return ListView(padding: const EdgeInsets.all(16), children: [
      if (_lavoro) ...[const LinearProgressIndicator(), if (_progresso != null) Padding(padding: const EdgeInsets.symmetric(vertical: 6), child: Text(_progresso!))],
      if (_lotti.isEmpty)
        const Padding(
            padding: EdgeInsets.symmetric(vertical: 16), child: Text('Nessun documento da firmare. In «Preleva ed esamina» scegli le fatture e premi «Prepara per la firma».')),
      for (final l in _lotti) _lotto(l),
      const SizedBox(height: 12),
      Text('Ricarica i documenti firmati', style: Theme.of(context).textTheme.titleMedium),
      Text('Tutti insieme, anche in uno ZIP: AURA li riconosce dal contenuto, il nome non conta. Accetta .p7m e PDF firmati.', style: piccolo),
      const SizedBox(height: 8),
      Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        AzioneModifica(
          child: FilledButton.icon(
              key: const ValueKey('carica-firmati'),
              onPressed: _lavoro ? null : _carica,
              icon: const Icon(Icons.upload_file_outlined),
              label: const Text('Carica i firmati')),
        ),
        FilterChip(label: const Text('Sostituisci i già caricati'), selected: _sostituisci, onSelected: (v) => setState(() => _sostituisci = v)),
        SizedBox(
          width: 320,
          child: TextField(
              controller: _motivo,
              decoration: const InputDecoration(labelText: 'Motivo, se firma un\'altra persona', isDense: true, helperText: 'Vuoto: si accettano solo le firme del RUP', helperMaxLines: 2)),
        ),
      ]),
      const SizedBox(height: 12),
      if (_esiti != null) _risultati(_esiti!),
      const SizedBox(height: 8),
      Text('${widget.situazione['avvertenza_firma']}', style: piccolo),
    ]);
  }
}

/// «Firmato da MARIO ROSSI il 23/12/2026 16:40».
String firmatari(Object? verifica) => [
      for (final f in righe((verifica as Map?)?['firme']))
        'Firmato da ${f['firmatario'] ?? 'sconosciuto'}${f['data'] == null ? '' : ' il ${quandoOra(f['data'])}'}, ${f['integra'] == true ? 'firma integra' : 'firma non valida'}',
    ].join('; ');
