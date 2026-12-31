import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../api/api_client.dart';
import '../../stato/voci_menu.dart';
import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../navigazione.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import '../trasparenza/browser.dart' show apriFinestra, scaricaBytes;
import 'relazione_domande.dart';
import 'relazioni_guidate.dart' show apiRedazione;

/// Una relazione guidata: domande, scrittura a passi, revisione delle sezioni con le fonti, documento e archivio.
class SchedaRelazione extends StatefulWidget {
  const SchedaRelazione({super.key, required this.relazione, required this.indietro});

  final Map<String, dynamic> relazione;
  final VoidCallback indietro;

  @override
  State<SchedaRelazione> createState() => _SchedaRelazioneState();
}

class _SchedaRelazioneState extends State<SchedaRelazione> {
  late Map<String, dynamic> _r = widget.relazione;
  bool _lavoro = false, _domande = false;
  String? _fermo; // il modello non risponde

  String get _base => '$apiRedazione/relazioni/${_r['id']}';
  List<Map<String, dynamic>> get _sezioni => (_r['sezioni'] as List).cast<Map<String, dynamic>>();
  bool get _finita => const {'pronta', 'archiviata'}.contains(_r['stato']);

  /// [azione] restituisce la relazione aggiornata.
  Future<bool> _fai(Future<dynamic> Function(ApiClient api) azione, {String? fatto}) async {
    setState(() => _lavoro = true);
    try {
      final r = await azione(apiDi(context));
      if (!mounted) return false;
      setState(() => _r = r as Map<String, dynamic>);
      if (fatto != null) mostraMessaggio(context, fatto);
      return true;
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return false;
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  /// Avanza a passi: ogni chiamata raccoglie i dati o scrive una sezione e salva, quindi si può chiudere e riprendere.
  Future<void> _avanti({bool senzaModello = false}) async {
    setState(() {
      _lavoro = true;
      _fermo = null;
    });
    try {
      while (mounted && _r['da_fare'] as int > 0) {
        final r = await apiDi(context).post('$_base/avanti', {'senza_modello': senzaModello});
        if (!mounted) return;
        setState(() => _r = r as Map<String, dynamic>);
      }
    } on ApiException catch (e) {
      if (!mounted) return;
      e.status == 502 ? setState(() => _fermo = e.messaggio) : mostraErrore(context, e);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _scarica(String percorso, String nome, {bool apri = false}) async {
    try {
      final b = await apiDi(context).getBytes(percorso);
      apri ? apriFinestra(b, nome) : scaricaBytes(b, nome);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  String get _nomeFile => '${_r['titolo']}'.toLowerCase().replaceAll(RegExp(r'[^a-z0-9]+'), '-');

  Future<void> _archivia() async {
    final fasi = await apiDi(context).get('/api/v1/fasi').then((v) => (v as List).cast<Map<String, dynamic>>(), onError: (_) => <Map<String, dynamic>>[]);
    if (!mounted) return;
    final scelta = await showDialog<({String formato, String fase})>(context: context, builder: (_) => _Archivia(fasi: fasi, fase: '${_r['fase'] ?? '01'}'));
    if (scelta == null || !mounted) return;
    if (await _fai((api) => api.post('$_base/archivia', {'formato': scelta.formato, 'fase': scelta.fase})) && mounted) mostraMessaggio(context, 'Salvata in ${_r['file']}');
  }

  Future<void> _atto() async {
    final List<Map<String, dynamic>> modelli;
    try {
      modelli = (await apiDi(context).get('/api/v1/modelli') as List).cast<Map<String, dynamic>>();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return;
    }
    if (!mounted) return;
    final id = await showDialog<String>(
      context: context,
      builder: (context) => SimpleDialog(title: const Text('Da quale modello?'), children: [
        for (final m in modelli) SimpleDialogOption(onPressed: () => Navigator.pop(context, '${m['id']}'), child: Text('${m['titolo']}')),
      ]),
    );
    if (id != null && mounted) await _fai((api) => api.post('$_base/atto', {'modello_id': id}), fatto: 'Bozza dell\'atto creata in «I miei atti»');
  }

  Future<void> _versioni() async {
    final List<Map<String, dynamic>> v;
    try {
      v = (await apiDi(context).get('$_base/versioni') as List).cast<Map<String, dynamic>>();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return;
    }
    if (!mounted) return;
    final n = await showDialog<int>(
      context: context,
      builder: (context) => SimpleDialog(title: const Text('Versioni precedenti'), children: [
        if (v.isEmpty) const Padding(padding: EdgeInsets.all(24), child: Text('Nessuna versione precedente.')),
        for (final x in v)
          SimpleDialogOption(
            onPressed: () => Navigator.pop(context, x['versione'] as int),
            child: Text('Versione ${x['versione']}, ${formatData(x['created_at'])}, ${x['utente'] ?? ''}: prima di «${x['motivo'] ?? ''}»'),
          ),
      ]),
    );
    if (n == null || !mounted || soloConsultazione(context)) return;
    if (await conferma(context, 'Tornare alla versione $n?', 'La versione di adesso resta fra le precedenti.') && mounted) {
      await _fai((api) => api.post('$_base/versioni/$n/ripristina'), fatto: 'Ripristinata la versione $n');
    }
  }

  Future<void> _elimina() async {
    if (!await conferma(context, 'Eliminare la relazione?', 'I file già archiviati restano nella cartella del contratto.') || !mounted) return;
    try {
      await apiDi(context).delete(_base);
      if (mounted) widget.indietro();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  void _apriFonte(Map<String, dynamic> f) {
    final documento = '${f['documento'] ?? ''}';
    if (documento.startsWith('http')) {
      launchUrl(Uri.parse(documento), webOnlyWindowName: '_blank');
    } else if (documento.isNotEmpty && _r['contratto_id'] != null) {
      _scarica('/api/v1/contratti/contratti/${_r['contratto_id']}/cronologia/file?percorso=${Uri.encodeQueryComponent(documento)}', documento.split('/').last, apri: true);
    } else {
      final voce = '${f['voce']}'.split('.');
      NavigazioneAura.istanza.vai(voce.first, scheda: vociMenu.where((v) => v.chiave == f['voce']).firstOrNull?.etichetta);
    }
  }

  static bool _cliccabile(Map<String, dynamic> f, bool contratto) =>
      '${f['voce'] ?? ''}'.isNotEmpty || '${f['documento'] ?? ''}'.startsWith('http') || (contratto && f['documento'] != null);

  Widget _avviso(String testo, {List<Widget> azioni = const []}) => Card(
        color: Colors.amber.shade50,
        margin: const EdgeInsets.only(bottom: 12),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(testo, style: const TextStyle(color: Colors.black87)),
            if (azioni.isNotEmpty) Wrap(spacing: 8, children: azioni),
          ]),
        ),
      );

  Widget _puntato(String titolo, Iterable<String> voci) => Sezione(
        titolo: titolo,
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [for (final v in voci) Padding(padding: const EdgeInsets.only(bottom: 4), child: Text('• $v'))]),
      );

  Widget _barra() => Wrap(spacing: 8, runSpacing: 8, children: [
        AzioneModifica(child: FilledButton.icon(icon: const Icon(Icons.download), label: const Text('Word'), onPressed: () => _scarica('$_base/documento?formato=docx', '$_nomeFile.docx'))),
        AzioneModifica(child: OutlinedButton.icon(icon: const Icon(Icons.download), label: const Text('OpenDocument'), onPressed: () => _scarica('$_base/documento?formato=odt', '$_nomeFile.odt'))),
        if (_r['foglio'] == true)
          AzioneModifica(child: OutlinedButton.icon(icon: const Icon(Icons.calculate_outlined), label: const Text('Foglio di calcolo'), onPressed: () => _scarica('$_base/foglio', '$_nomeFile-calcoli.xlsx'))),
        if (_r['contratto_id'] != null) ...[
          AzioneModifica(child: OutlinedButton.icon(icon: const Icon(Icons.drive_file_move_outlined), label: const Text('Archivia'), onPressed: _lavoro ? null : _archivia)),
          AzioneModifica(child: OutlinedButton.icon(icon: const Icon(Icons.post_add), label: const Text('Crea atto'), onPressed: _lavoro ? null : _atto)),
        ],
        AzioneModifica(
          child: OutlinedButton.icon(
            icon: const Icon(Icons.refresh),
            label: const Text('Rileggi i dati'),
            onPressed: _lavoro
                ? null
                : () async {
                    if (await _fai((api) => api.post('$_base/aggiorna')) && mounted) await _avanti();
                  },
          ),
        ),
        AzioneModifica(child: TextButton(onPressed: _lavoro ? null : () => setState(() => _domande = !_domande), child: Text(_domande ? 'Nascondi le risposte' : 'Cambia le risposte'))),
      ]);

  @override
  Widget build(BuildContext context) {
    final sezioni = _sezioni;
    final totale = sezioni.isEmpty ? null : (_r['fatte'] as int) / sezioni.length;
    final mancanti = (_r['mancanti'] as List).cast<String>(), rilievi = (_r['rilievi'] as List? ?? const []).cast<String>();
    final ipotesi = (_r['ipotesi'] as List? ?? const []).cast<Map>();
    return ListView(padding: const EdgeInsets.all(16), children: [
      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        IconButton(tooltip: 'Torna all\'elenco', icon: const Icon(Icons.arrow_back), onPressed: widget.indietro),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('${_r['titolo']}', style: Theme.of(context).textTheme.titleLarge),
            Text([_r['sottotitolo'], _r['stato_nome'], if (_r['riservata'] == true) 'Riservata', if (_r['file'] != null) 'Archiviata in ${_r['file']}'].where((x) => x != null).join(' · ')),
          ]),
        ),
        IconButton(tooltip: 'Versioni precedenti', icon: const Icon(Icons.history), onPressed: _versioni),
        AzioneModifica(child: IconButton(tooltip: 'Elimina', icon: const Icon(Icons.delete_outline), onPressed: _elimina)),
      ]),
      const SizedBox(height: 12),
      if (_r['stato'] == 'domande' || _domande)
        IgnorePointer(
          ignoring: soloConsultazione(context),
          child: DomandeRelazione(
            relazione: _r,
            salvata: (r) {
              setState(() {
                _r = r;
                _domande = false;
              });
              if (r['stato'] != 'domande') _avanti();
            },
          ),
        )
      else ...[
        if (_fermo != null)
          _avviso(_fermo!, azioni: [
            TextButton(onPressed: _avanti, child: const Text('Riprova')),
            TextButton(onPressed: () => _avanti(senzaModello: true), child: const Text('Vai avanti con i soli dati')),
          ])
        else if (_r['da_fare'] as int > 0)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: _lavoro
                ? Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(_r['prossima'] == null ? 'Raccolgo i dati' : 'Scrivo: ${_r['prossima']}'),
                    const SizedBox(height: 4),
                    LinearProgressIndicator(value: totale, semanticsLabel: 'Avanzamento'),
                  ])
                : Align(alignment: Alignment.centerLeft, child: AzioneModifica(child: FilledButton.icon(icon: const Icon(Icons.play_arrow), label: const Text('Continua'), onPressed: _avanti))),
          ),
        if (_finita) ...[_barra(), const SizedBox(height: 12)],
      ],
      if (rilievi.isNotEmpty) _puntato('Controlli sul documento', rilievi),
      for (final s in sezioni)
        SezioneRelazione(
          key: ValueKey('${s['id']}|${s['testo']}'),
          sezione: s,
          attiva: !_lavoro,
          fonteCliccabile: (f) => _cliccabile(f, _r['contratto_id'] != null),
          apriFonte: _apriFonte,
          salva: (corpo) => _fai((api) => api.put('$_base/sezioni/${s['id']}', corpo)),
          riscrivi: (indicazioni) => _fai((api) => api.post('$_base/sezioni/${s['id']}/riscrivi', {'indicazioni': indicazioni})),
        ),
      if (ipotesi.isNotEmpty) _puntato('Ipotesi usate', [for (final x in ipotesi) '${x['domanda']} ${x['valore']}']),
      if (mancanti.isNotEmpty) _puntato('Dati mancanti', mancanti),
    ]);
  }
}

/// Una sezione: testo da correggere, punti da verificare, tabelle e fonti.
class SezioneRelazione extends StatefulWidget {
  const SezioneRelazione({
    super.key,
    required this.sezione,
    required this.attiva,
    required this.fonteCliccabile,
    required this.apriFonte,
    required this.salva,
    required this.riscrivi,
  });

  final Map<String, dynamic> sezione;
  final bool attiva;
  final bool Function(Map<String, dynamic>) fonteCliccabile;
  final ValueChanged<Map<String, dynamic>> apriFonte;
  final Future<bool> Function(Map<String, dynamic> corpo) salva;
  final Future<bool> Function(String indicazioni) riscrivi;

  @override
  State<SezioneRelazione> createState() => _SezioneRelazioneState();
}

class _SezioneRelazioneState extends State<SezioneRelazione> {
  late final _testo = TextEditingController(text: '${s['testo']}');

  Map<String, dynamic> get s => widget.sezione;
  List<Map<String, dynamic>> _lista(String campo) => (s[campo] as List? ?? const []).cast<Map<String, dynamic>>();
  List<String> _voci(String campo) => (s[campo] as List? ?? const []).cast<String>();

  @override
  void dispose() {
    _testo.dispose();
    super.dispose();
  }

  Future<void> _riscrivi() async {
    final c = TextEditingController();
    final v = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Riscrivi la sezione'),
        content: SizedBox(width: 480, child: TextField(controller: c, minLines: 2, maxLines: 6, decoration: const InputDecoration(labelText: 'Indicazioni (facoltative)', helperText: 'Per esempio: più breve. Il testo di adesso resta nelle versioni'))),
        actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')), FilledButton(onPressed: () => Navigator.pop(context, c.text), child: const Text('Riscrivi'))],
      ),
    );
    WidgetsBinding.instance.addPostFrameCallback((_) => c.dispose());
    if (v != null && mounted) await widget.riscrivi(v);
  }

  Widget _punto(String testo, String? motivo, VoidCallback controllato) => Padding(
        padding: const EdgeInsets.only(top: 6),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Expanded(
            child: Text.rich(TextSpan(children: [
              TextSpan(text: testo, style: const TextStyle(backgroundColor: Color(0xFFFFF176), color: Colors.black87)),
              if (motivo != null) TextSpan(text: '  $motivo'),
            ])),
          ),
          AzioneModifica(child: TextButton(onPressed: widget.attiva ? controllato : null, child: const Text('Controllato'))),
        ]),
      );

  Widget _tabella(Map<String, dynamic> t) {
    final intestazioni = (t['intestazioni'] as List).map((x) => '$x').toList(), righe = (t['righe'] as List).cast<List>();
    return Padding(
      padding: const EdgeInsets.only(top: 12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Flexible(child: Text('${t['titolo']}', style: const TextStyle(fontWeight: FontWeight.w600))),
          ScaricaTabella(titolo: '${t['titolo']}', intestazioni: intestazioni, righe: () => righe, compatto: true),
        ]),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: TabellaLettura(DataTable(
            headingRowHeight: 36,
            dataRowMinHeight: 30,
            dataRowMaxHeight: 72,
            columns: [for (final c in intestazioni) DataColumn(label: Text(c))],
            rows: [
              for (final r in righe)
                DataRow(cells: [for (final c in r) DataCell(ConstrainedBox(constraints: const BoxConstraints(maxWidth: 320), child: Text('${c ?? ''}')))]),
            ],
          )),
        ),
      ]),
    );
  }

  @override
  Widget build(BuildContext context) {
    final daVerificare = _voci('da_verificare'), confermati = _voci('confermati'), tolte = _voci('tolte');
    final scritta = s['stato'] == 'scritta';
    return Sezione(
      titolo: '${s['titolo']}',
      azioni: [
        if (scritta) Text(switch (s['origine']) { 'modello' => 'Scritta dal modello', 'utente' => 'Corretta a mano', _ => 'Dai dati di AURA' }, style: Theme.of(context).textTheme.bodySmall),
        if (s['riscrivibile'] == true && scritta)
          AzioneModifica(child: TextButton.icon(icon: const Icon(Icons.auto_awesome_outlined, size: 18), label: const Text('Riscrivi'), onPressed: widget.attiva ? _riscrivi : null)),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (!scritta)
          const Text('Da scrivere')
        else ...[
          TextField(key: ValueKey('testo-${s['id']}'), controller: _testo, minLines: 2, maxLines: 24, readOnly: soloConsultazione(context)),
          ListenableBuilder(
            listenable: _testo,
            builder: (context, _) => _testo.text == s['testo']
                ? const SizedBox()
                : Align(
                    alignment: Alignment.centerLeft,
                    child: Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: AzioneModifica(
                        child: FilledButton(onPressed: widget.attiva ? () => widget.salva({'testo': _testo.text, 'prima': s['testo']}) : null, child: const Text('Salva la sezione')),
                      ),
                    ),
                  ),
          ),
          for (final a in _lista('avvisi')) _punto('${a['testo']}', '${a['motivo']}', () => widget.salva({'confermati': [...confermati, '${a['testo']}']})),
          for (final v in daVerificare) _punto('Da verificare: $v', null, () => widget.salva({'da_verificare': [for (final x in daVerificare) if (x != v) x]})),
          if (tolte.isNotEmpty)
            ExpansionTile(
              title: Text('Frasi tolte: ${tolte.length}'),
              subtitle: const Text('Citavano norme o sentenze non trovate'),
              tilePadding: EdgeInsets.zero,
              children: [for (final t in tolte) Align(alignment: Alignment.centerLeft, child: Text('• $t'))],
            ),
        ],
        for (final t in _lista('tabelle')) _tabella(t),
        if (_lista('fonti').isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 12),
            child: Wrap(spacing: 6, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
              const Text('Fonti:'),
              for (final f in _lista('fonti'))
                ActionChip(
                  label: Text('${f['etichetta']}${f['pagina'] == null ? '' : ', p. ${f['pagina']}'}', overflow: TextOverflow.ellipsis),
                  onPressed: widget.fonteCliccabile(f) ? () => widget.apriFonte(f) : null,
                ),
            ]),
          ),
      ]),
    );
  }
}

class _Archivia extends StatefulWidget {
  const _Archivia({required this.fasi, required this.fase});

  final List<Map<String, dynamic>> fasi;
  final String fase;

  @override
  State<_Archivia> createState() => _ArchiviaState();
}

class _ArchiviaState extends State<_Archivia> {
  late String _fase = widget.fase;
  String _formato = 'docx';

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Archivia nel contratto'),
        content: Column(mainAxisSize: MainAxisSize.min, children: [
          DropdownButtonFormField<String>(
            initialValue: widget.fasi.any((f) => f['codice'] == _fase) || widget.fasi.isEmpty ? _fase : null,
            isExpanded: true,
            decoration: const InputDecoration(labelText: 'Fase'),
            items: [
              if (widget.fasi.isEmpty) DropdownMenuItem(value: _fase, child: Text(_fase)),
              for (final f in widget.fasi) DropdownMenuItem(value: '${f['codice']}', child: Text('${f['codice']} ${f['nome']}')),
            ],
            onChanged: (v) => setState(() => _fase = v ?? _fase),
          ),
          const SizedBox(height: 12),
          DropdownButtonFormField<String>(
            initialValue: _formato,
            decoration: const InputDecoration(labelText: 'Formato'),
            items: const [DropdownMenuItem(value: 'docx', child: Text('Word')), DropdownMenuItem(value: 'odt', child: Text('OpenDocument'))],
            onChanged: (v) => setState(() => _formato = v ?? _formato),
          ),
        ]),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: () => Navigator.pop(context, (formato: _formato, fase: _fase)), child: const Text('Archivia')),
        ],
      );
}
