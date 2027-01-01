import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart' hide numero;
import 'comune.dart';
import 'computo_pdf_voce.dart';
import 'lavori_comune.dart';
import 'prezzari_comune.dart';

const basePdf = '$baseContabilita/computi-pdf';

const _statiPdf = {'in_coda': 'in attesa di lettura', 'in_corso': 'lettura in corso', 'pronto': 'letto', 'errore': 'non letto'};

/// I PDF caricati per il contratto e il pulsante per caricarne uno.
class FinestraPdf extends StatefulWidget {
  const FinestraPdf({super.key, required this.api, required this.ambito, this.scegli = scegliFile, this.attesa = const Duration(seconds: 3)});

  final ApiClient api;
  final Map<String, String> ambito;
  final Future<FileScelto?> Function(List<String> estensioni) scegli;

  /// Ogni quanto si guarda se il worker ha finito.
  final Duration attesa;

  @override
  State<FinestraPdf> createState() => _FinestraPdfState();
}

class _FinestraPdfState extends State<FinestraPdf> {
  List<Dati>? _pdf;
  Object? _errore;
  bool _carico = false;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _leggi() async {
    _timer?.cancel();
    try {
      final r = await widget.api.get(basePdf, query: widget.ambito) as Dati;
      if (!mounted) return;
      setState(() {
        _pdf = elencoDi(r['pdf']);
        _errore = null;
      });
      if (_pdf!.any((p) => p['stato'] == 'in_coda' || p['stato'] == 'in_corso')) _timer = Timer(widget.attesa, _leggi);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _nuovo() async {
    final f = await widget.scegli(['pdf']);
    if (f == null || !mounted) return;
    setState(() => _carico = true);
    try {
      final r = await widget.api.postMultipart(basePdf, campi: widget.ambito, campoFile: 'file', bytes: f.bytes, nomeFile: f.name) as Dati;
      if (!mounted) return;
      setState(() => _carico = false);
      if (r['stato'] == 'pronto') {
        await _apri(r);
      } else if (r['stato'] == 'errore') {
        mostraMessaggio(context, '${r['messaggio']}');
      } else {
        mostraMessaggio(context, 'Il PDF è lungo o è una scansione: AURA lo legge in sottofondo, puoi chiudere questa finestra');
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
    if (!mounted) return;
    setState(() => _carico = false);
    await _leggi();
  }

  Future<void> _apri(Dati p) => showDialog<void>(context: context, builder: (_) => FinestraPdfLetto(api: widget.api, letto: p));

  Future<void> _tocca(Dati p) async {
    if (p['stato'] != 'pronto') return mostraMessaggio(context, '${p['messaggio'] ?? 'La lettura non è finita: ${p['lette']} pagine su ${p['pagine']}'}');
    try {
      final intero = await widget.api.get('$basePdf/${p['id']}') as Dati;
      if (mounted) await _apri(intero);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
    if (mounted) await _leggi();
  }

  Future<void> _elimina(Dati p) async {
    if (!await conferma(context, 'Togli il PDF', 'Togliere «${p['nome_file']}» da AURA? I computi già creati restano.') || !mounted) return;
    try {
      await widget.api.delete('$basePdf/${p['id']}');
      if (mounted) await _leggi();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final pdf = _pdf ?? const <Dati>[];
    return FinestraLavori(
      titolo: 'Computo da PDF',
      corpo: ListView(padding: const EdgeInsets.all(16), children: [
        const Text('AURA legge un computo o un elenco prezzi in PDF, rifà tutti i conti e segna ciò che non torna. Tu controlli accanto alla pagina e confermi. '
            'Se hai il file XPWE o l\'Excel usa quello: è più sicuro.'),
        const SizedBox(height: 12),
        Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          AzioneModifica(
            child: FilledButton.icon(
                key: const ValueKey('pdf-carica'), onPressed: _carico ? null : _nuovo, icon: const Icon(Icons.upload_file_outlined), label: const Text('Carica un PDF')),
          ),
          ScaricaTabella.mappe(titolo: 'Computi letti da PDF', elenco: pdf, colonne: {
            'File': 'nome_file', 'Stato': (p) => _statiPdf[p['stato']], 'Pagine': 'pagine', 'Voci': 'numero_voci', 'Totale nel PDF €': (p) => num.tryParse('${p['totale_pdf']}'),
            'Caricato il': 'caricato_il', 'Caricato da': 'creato_da',
          }),
        ]),
        if (_carico) const Padding(padding: EdgeInsets.only(top: 12), child: LinearProgressIndicator()),
        if (_errore != null) Padding(padding: const EdgeInsets.only(top: 12), child: Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error))),
        if (_pdf == null && _errore == null) const Padding(padding: EdgeInsets.only(top: 12), child: LinearProgressIndicator()),
        const SizedBox(height: 12),
        if (_pdf?.isEmpty ?? false) const Text('Nessun PDF caricato. Premi «Carica un PDF» e scegli il computo.'),
        for (final p in pdf)
          Card(
            child: ListTile(
              leading: Icon(p['stato'] == 'errore' ? Icons.error_outline : Icons.picture_as_pdf_outlined),
              title: Text('${p['nome_file']}'),
              subtitle: Text([
                p['stato'] == 'in_corso' ? 'lettura in corso: ${p['lette']} pagine su ${p['pagine']}' : '${_statiPdf[p['stato']]}',
                if (p['stato'] == 'pronto') '${p['numero_voci']} voci',
                if (p['totale_pdf'] != null) '${euro(p['totale_pdf'])} € nel PDF',
                if (p['stato'] == 'errore') '${p['messaggio']}',
                if (p['esito_tipo'] == 'bozza') 'diventato un computo in preparazione',
                if (p['esito_tipo'] == 'file') 'archiviato fra i file',
              ].join(' · ')),
              onTap: () => _tocca(p),
              trailing: AzioneModifica(
                child: PopupMenuButton<String>(
                  tooltip: 'Altre azioni',
                  onSelected: (v) => v == 'elimina' ? _elimina(p) : salvaFile(widget.api, '$basePdf/${p['id']}/originale', '${p['nome_file']}'),
                  itemBuilder: (_) => const [PopupMenuItem(value: 'originale', child: Text('Scarica il PDF')), PopupMenuItem(value: 'elimina', child: Text('Togli'))],
                ),
              ),
            ),
          ),
      ]),
    );
  }
}

/// Il computo letto accanto alle pagine del PDF: le voci dubbie in evidenza, da correggere; alla fine si conferma.
class FinestraPdfLetto extends StatefulWidget {
  const FinestraPdfLetto({super.key, required this.api, required this.letto});

  final ApiClient api;
  final Dati letto;

  @override
  State<FinestraPdfLetto> createState() => _FinestraPdfLettoState();
}

class _FinestraPdfLettoState extends State<FinestraPdfLetto> {
  late Dati _letto = widget.letto;
  late List<Dati> _voci = _copia(_letto);
  late final _totale = TextEditingController(text: perCasella(_letto['totale_pdf']));
  late bool _soloDubbie = _dubbie.isNotEmpty;
  bool _modificato = false, _lavoro = false, _paginaAperta = false;
  String? _scelta;
  int _pagina = 1;
  final _immagini = <int, Future<Uint8List>>{};

  String get _base => '$basePdf/${_letto['id']}';
  Dati get _verifica => (_letto['verifica'] as Map).cast<String, dynamic>();
  Set<String> get _dubbie => {for (final x in (_verifica['dubbie'] as List)) '$x'};
  bool get _elenco => _letto['tipo'] == 'elenco';

  static List<Dati> _copia(Dati l) => [for (final v in elencoDi(l['voci'])) {...v, 'misure': [for (final m in elencoDi(v['misure'])) {...m}]}];

  @override
  void initState() {
    super.initState();
    final prima = _voci.where((v) => _dubbie.contains(v['id'])).firstOrNull ?? _voci.firstOrNull;
    if (prima != null) _mostra(prima);
  }

  @override
  void dispose() {
    _totale.dispose();
    super.dispose();
  }

  void _mostra(Dati v) {
    _scelta = '${v['id']}';
    _pagina = v['pagina'] as int? ?? 1;
  }

  List<Dati> _segnalazioni(String? voce) => [for (final s in elencoDi(_verifica['segnalazioni'])) if (s['voce_id'] == voce) s];

  Future<bool> _salva() async {
    setState(() => _lavoro = true);
    try {
      final r = await widget.api.put(_base, {'versione': _letto['versione'], 'voci': _voci, 'totale_pdf': numeroApiONull(_totale.text)}) as Dati;
      if (!mounted) return false;
      setState(() {
        _letto = r;
        _voci = _copia(r);
        _modificato = false;
        if (_dubbie.isEmpty) _soloDubbie = false;
      });
      return true;
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return false;
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _modifica(Dati v) async {
    final sola = soloConsultazione(context);
    setState(() => _mostra(v));
    final r = await showDialog<Dati>(context: context, builder: (_) => FinestraVocePdf(voce: v, segnalazioni: _segnalazioni('${v['id']}'), elenco: _elenco, soloLettura: sola));
    if (r == null || !mounted) return;
    setState(() {
      if (r['togli'] == true) {
        _voci.remove(v);
      } else {
        v.addAll(r);
      }
      _modificato = true;
    });
  }

  Future<void> _aggiungi() async {
    final dopo = _voci.indexWhere((v) => v['id'] == _scelta);
    final nuova = <String, dynamic>{
      'id': 'n${DateTime.now().microsecondsSinceEpoch}', 'pagina': _pagina, 'pagina_fine': _pagina, 'misure': <Dati>[], 'categoria': dopo < 0 ? '' : _voci[dopo]['categoria'], //
    };
    final r = await showDialog<Dati>(context: context, builder: (_) => FinestraVocePdf(voce: nuova, segnalazioni: const [], elenco: _elenco));
    if (r == null || r['togli'] == true || !mounted) return;
    setState(() {
      _voci.insert(dopo < 0 ? _voci.length : dopo + 1, {...nuova, ...r});
      _modificato = true;
    });
  }

  Future<void> _conferma() async {
    if (_modificato && !await _salva()) return;
    if (!mounted) return;
    final r = await showDialog<Dati>(context: context, builder: (_) => FinestraConfermaPdf(api: widget.api, base: _base, letto: _letto));
    if (r == null || !mounted) return;
    await showDialog<void>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(r['bozza'] != null ? 'Computo creato' : 'File archiviato'),
        content: SingleChildScrollView(
          child: Text([
            '${r['nota']}',
            if (r['voci'] != null)
              'Voci legate al prezzario: ${(r['voci'] as Map)['legate']}. Con un prezzo o un\'unità diversi dal prezzario: ${(r['voci'] as Map)['prezzo_diverso']}. '
                  'Fuori dal prezzario: ${(r['voci'] as Map)['fuori_prezzario']}.',
            'Lo trovi in Computi e SAL.',
          ].join('\n\n')),
        ),
        actions: [FilledButton(onPressed: () => Navigator.pop(c), child: const Text('Ho letto'))],
      ),
    );
    if (mounted) Navigator.pop(context);
  }

  Future<void> _chiudi() async {
    if (_modificato && !await conferma(context, 'Correzioni non salvate', 'Chiudere senza salvare le correzioni?')) return;
    if (mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final sola = soloConsultazione(context);
    return PopScope(
      canPop: !_modificato,
      onPopInvokedWithResult: (fatto, _) => fatto ? null : _chiudi(),
      child: FinestraLavori(
        titolo: '${_letto['nome_file']}',
        larghezza: 1500,
        corpo: LayoutBuilder(builder: (context, spazio) {
          if (spazio.maxWidth >= 1000) {
            return Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Expanded(flex: 5, child: _foglio()),
              const VerticalDivider(width: 1),
              Expanded(flex: 6, child: _elencoVoci(sola, stretto: false)),
            ]);
          }
          return _paginaAperta ? _foglio() : _elencoVoci(sola, stretto: true);
        }),
        azioni: [
          if (MediaQuery.sizeOf(context).width < 1060)
            OutlinedButton.icon(
              key: const ValueKey('pdf-pagina'),
              onPressed: () => setState(() => _paginaAperta = !_paginaAperta),
              icon: Icon(_paginaAperta ? Icons.list : Icons.picture_as_pdf_outlined),
              label: Text(_paginaAperta ? 'Voci' : 'Pagina $_pagina'),
            ),
          if (!sola) ...[
            OutlinedButton(key: const ValueKey('pdf-salva'), onPressed: _modificato && !_lavoro ? _salva : null, child: const Text('Salva e ricalcola')),
            FilledButton(key: const ValueKey('pdf-conferma'), onPressed: _lavoro || _voci.isEmpty ? null : _conferma, child: const Text('Conferma')),
          ],
        ],
      ),
    );
  }

  Widget _foglio() {
    final v = _voci.where((x) => x['id'] == _scelta && x['pagina'] == _pagina).firstOrNull;
    final pagine = _letto['pagine'] as int? ?? 1;
    return Column(children: [
      Row(mainAxisAlignment: MainAxisAlignment.center, children: [
        IconButton(tooltip: 'Pagina precedente', onPressed: _pagina > 1 ? () => setState(() => _pagina--) : null, icon: const Icon(Icons.chevron_left)),
        Text('Pagina $_pagina di $pagine'),
        IconButton(tooltip: 'Pagina successiva', onPressed: _pagina < pagine ? () => setState(() => _pagina++) : null, icon: const Icon(Icons.chevron_right)),
      ]),
      Expanded(
        child: FutureBuilder<Uint8List>(
          future: _immagini.putIfAbsent(_pagina, () => widget.api.getBytes('$_base/pagina/$_pagina')),
          builder: (context, snap) {
            if (snap.hasError) return Center(child: Text('Pagina non disponibile: ${snap.error}'));
            if (!snap.hasData) return const Center(child: CircularProgressIndicator());
            return InteractiveViewer(
              maxScale: 5,
              child: SingleChildScrollView(
                child: CustomPaint(
                  foregroundPainter: v == null ? null : _Fascia((v['y0'] as num?)?.toDouble() ?? 0, (v['y1'] as num?)?.toDouble() ?? 0, Theme.of(context).colorScheme.primary),
                  child: Image.memory(snap.data!, width: double.infinity, fit: BoxFit.fitWidth, gaplessPlayback: true, semanticLabel: 'Pagina $_pagina del PDF',
                      errorBuilder: (_, _, _) => const Padding(padding: EdgeInsets.all(24), child: Text('Pagina non disponibile'))),
                ),
              ),
            );
          },
        ),
      ),
    ]);
  }

  Widget _elencoVoci(bool sola, {required bool stretto}) {
    final colori = Theme.of(context).colorScheme;
    final conti = {for (final c in elencoDi(_verifica['voci'])) '${c['id']}': c};
    final mostrate = [for (final v in _voci) if (!_soloDubbie || _dubbie.contains(v['id'])) v];
    final generali = _segnalazioni(null);
    final uguale = _verifica['uguale'];
    return ListView(padding: const EdgeInsets.all(16), children: [
      if (_lavoro) const LinearProgressIndicator(),
      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Icon(uguale == true || _elenco ? Icons.check_circle_outlined : Icons.error_outline, color: uguale == true || _elenco ? Colors.green.shade700 : colori.error),
        const SizedBox(width: 8),
        Expanded(child: Text(_modificato ? 'Correzioni da salvare: premi «Salva e ricalcola».' : '${_verifica['messaggio']}', key: const ValueKey('pdf-messaggio'))),
      ]),
      const SizedBox(height: 12),
      Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        if (!_elenco)
          SizedBox(
            width: 210,
            child: TextField(
              controller: _totale,
              readOnly: sola,
              textAlign: TextAlign.right,
              decoration: const InputDecoration(labelText: 'Totale scritto nel PDF', suffixText: '€', isDense: true),
              onChanged: (_) => setState(() => _modificato = true),
            ),
          ),
        FilterChip(
          key: const ValueKey('pdf-dubbie'),
          label: Text('Da controllare (${_dubbie.length})'),
          selected: _soloDubbie,
          onSelected: (v) => setState(() => _soloDubbie = v),
        ),
        if (!sola) TextButton.icon(onPressed: _aggiungi, icon: const Icon(Icons.add), label: const Text('Aggiungi una voce')),
        ScaricaTabella.server(titolo: 'Voci lette dal PDF', percorso: '$_base/esporta', compatto: stretto),
        AzioneModifica(
          child: TextButton.icon(
              onPressed: () => salvaFile(widget.api, '$_base/esporta', 'voci.xpwe', query: const {'formato': 'xpwe'}), icon: const Icon(Icons.download_outlined), label: const Text('XPWE')),
        ),
      ]),
      const SizedBox(height: 8),
      for (final a in (_letto['avvisi'] as List? ?? const [])) Padding(padding: const EdgeInsets.only(bottom: 4), child: Text('$a', style: Theme.of(context).textTheme.bodySmall)),
      if (generali.isNotEmpty && !_modificato) ElencoAvvisi([for (final s in generali) {...s, 'messaggio': 'Pagina ${s['pagina'] ?? '–'}: ${s['messaggio']}'}], visibili: 4),
      const SizedBox(height: 8),
      if (mostrate.isEmpty) Text(_voci.isEmpty ? 'Nessuna voce.' : 'Nessuna voce da controllare: i conti tornano.'),
      for (final v in mostrate) _voce(v, conti['${v['id']}'], colori),
    ]);
  }

  Widget _voce(Dati v, Dati? conto, ColorScheme colori) {
    final segnalazioni = _modificato ? const <Dati>[] : _segnalazioni('${v['id']}');
    final dubbia = _dubbie.contains(v['id']);
    final qta = conto?['quantita'] ?? v['quantita'];
    return Card(
      key: ValueKey('voce-${v['id']}'),
      color: v['id'] == _scelta ? colori.secondaryContainer : null,
      shape: dubbia ? RoundedRectangleBorder(side: BorderSide(color: colori.error), borderRadius: BorderRadius.circular(12)) : null,
      child: ListTile(
        title: Text([v['numero'], v['codice']].where((x) => '${x ?? ''}'.isNotEmpty).join(' · ')),
        subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${v['descrizione'] ?? ''}', maxLines: 2, overflow: TextOverflow.ellipsis),
          Text([
            if (!_elenco) '${numero(qta)} ${v['um'] ?? ''} × ${prezzo(v['prezzo'])} € = ${euro(conto?['importo'] ?? v['importo'])} €' else '${prezzo(v['prezzo'])} €/${v['um'] ?? '–'}',
            if ('${v['categoria'] ?? ''}'.isNotEmpty) '${v['categoria']}',
            'pagina ${v['pagina']}',
            if (v['controllata'] == true) 'controllata',
          ].join(' · ')),
          for (final s in segnalazioni)
            Text('${s['messaggio']}', style: TextStyle(color: s['gravita'] == 'nota' || s['controllata'] == true ? colori.outline : colori.error)),
        ]),
        onTap: () => _modifica(v),
        trailing: IconButton(
          tooltip: 'Guarda nella pagina',
          icon: const Icon(Icons.find_in_page_outlined),
          onPressed: () => setState(() {
            _mostra(v);
            _paginaAperta = true;
          }),
        ),
      ),
    );
  }
}

/// Fascia sulla riga della voce nella pagina: [y0] e [y1] sono frazioni dell'altezza.
class _Fascia extends CustomPainter {
  const _Fascia(this.y0, this.y1, this.colore);

  final double y0, y1;
  final Color colore;

  @override
  void paint(Canvas canvas, Size size) {
    final r = Rect.fromLTRB(0, y0 * size.height - 2, size.width, y1 * size.height + 2);
    canvas
      ..drawRect(r, Paint()..color = colore.withValues(alpha: 0.12))
      ..drawRect(Rect.fromLTWH(0, r.top, 4, r.height), Paint()..color = colore);
  }

  @override
  bool shouldRepaint(_Fascia v) => v.y0 != y0 || v.y1 != y1 || v.colore != colore;
}
