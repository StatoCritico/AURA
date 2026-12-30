import 'dart:async';

import 'package:flutter/material.dart';

import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../lavori_in_corso.dart';
import '../permessi.dart';
import '../ricerche/ricerche_page.dart';
import '../scarica_tabella.dart';
import 'macro_page.dart';

const apiStrumenti = '/api/v1/strumenti';

/// Strumenti di uso quotidiano per tutti gli utenti, non legati a un modulo
/// (progettazione/strumenti.md): da PDF a documento modificabile; AURA: anche Ricerche e
/// feedback (prima voce del menu), per chi la vedeva.
class StrumentiPage extends StatelessWidget {
  const StrumentiPage({super.key, this.scegli = scegliFile, this.ricerche = false, this.ricercheAttive = true, this.scheda});

  /// Scelta del file dal computer (sostituibile nei test).
  final Future<FileScelto?> Function(List<String> estensioni) scegli;

  /// Scheda "Ricerche e feedback" (modulo anticorruzione o trasparenza e ruolo di analisi);
  /// [ricercheAttive] false: visibile ma disattivata (in attesa di verifica, solo amministratori).
  final bool ricerche;
  final bool ricercheAttive;

  /// Scheda da aprire per nome (es. 'Ricerche e feedback'); altrimenti la prima.
  final String? scheda;

  @override
  Widget build(BuildContext context) {
    // AURA (Gruppi): le schede «Inattivo» per il gruppo dell'utente non ci sono
    final schede = schedeVisibili(context, 'strumenti', [
      (Icons.picture_as_pdf_outlined, 'Da PDF a documento modificabile', ConvertiPdf(scegli: scegli)),
      if (ricerche)
        (
          Icons.manage_search,
          'Ricerche e feedback',
          ricercheAttive
              ? const RicerchePage()
              : const SchedaDisattivata(titolo: 'Ricerche e feedback', motivo: motivoInAttesaDiVerifica),
        ),
      (Icons.playlist_play, 'Macro', const MacroPage()), // 26/12/2026: procedure guidate e macro proprie
    ], (s) => s.$2);
    if (schede.isEmpty) return const Center(child: Text('Nessuno strumento per il tuo gruppo.'));
    final iniziale = schede.indexWhere((s) => s.$2 == scheda);
    return DefaultTabController(
      length: schede.length,
      initialIndex: iniziale < 0 ? 0 : iniziale,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Semantics(
              header: true,
              headingLevel: 1,
              child: Text('Strumenti', style: Theme.of(context).textTheme.titleLarge),
            ),
            const SizedBox(height: 4),
            const Text('Funzioni di uso quotidiano per gli uffici. I documenti restano nei sistemi dell\'ente: '
                'non serve caricarli su servizi esterni.'),
          ]),
        ),
        BarraSchede(schede: [for (final s in schede) Scheda(Icon(s.$1), s.$2)]),
        // senza trascinamento tra le schede: dentro ci sono tabelle e altre schede
        Expanded(
          child: TabBarView(physics: const NeverScrollableScrollPhysics(), children: [
            for (final s in schede) PermessoScheda.di(context, 'strumenti', s.$2, child: s.$3),
          ]),
        ),
      ]),
    );
  }
}

const _etichetteStato = {
  'in_coda': 'In coda',
  'in_corso': 'Conversione in corso',
  'completata': 'Pronto',
  'errore': 'Non riuscita',
};

const _etichetteFormato = {'docx': 'Word (.docx)', 'odt': 'OpenDocument (.odt)'};

/// Da PDF a documento modificabile: si carica il PDF, il worker lo fa convertire e la pagina
/// segue lo stato delle conversioni (in coda o in corso: si ricontrolla ogni pochi secondi).
class ConvertiPdf extends StatefulWidget {
  const ConvertiPdf({super.key, this.scegli = scegliFile});

  final Future<FileScelto?> Function(List<String> estensioni) scegli;

  @override
  State<ConvertiPdf> createState() => _ConvertiPdfState();
}

class _ConvertiPdfState extends State<ConvertiPdf> {
  String _formato = 'docx';
  List<Map<String, dynamic>> _conversioni = [];
  int? _maxMb;
  bool _caricato = false, _invio = false;
  String? _errore;
  Timer? _attesa;

  String get _base => '$apiStrumenti/conversioni';

  @override
  void initState() {
    super.initState();
    _aggiorna();
  }

  @override
  void dispose() {
    _attesa?.cancel();
    super.dispose();
  }

  bool get _inAttesa => _conversioni.any((c) => c['stato'] == 'in_coda' || c['stato'] == 'in_corso');

  Future<void> _aggiorna() async {
    try {
      final r = await apiDi(context).get(_base) as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _conversioni = (r['conversioni'] as List).cast<Map<String, dynamic>>();
        _maxMb = r['max_mb'] as int?;
        _caricato = true;
        _errore = null;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _caricato = true;
        _errore = '$e';
      });
    }
    // si ricontrolla finché c'è qualcosa in coda o in corso
    _attesa?.cancel();
    if (mounted && _inAttesa) _attesa = Timer(const Duration(seconds: 3), _aggiorna);
  }

  Future<void> _carica() async {
    final file = await widget.scegli(['pdf', 'p7m']);
    if (file == null || !mounted) return;
    setState(() => _invio = true);
    try {
      await apiDi(context).postMultipart(_base,
          campi: {'formato': _formato}, campoFile: 'file', bytes: file.bytes, nomeFile: file.name);
      if (mounted) mostraMessaggio(context, '${file.name}: conversione avviata');
      await _aggiorna();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _invio = false);
    }
  }

  Future<void> _elimina(Map<String, dynamic> c) async {
    if (!await conferma(context, 'Eliminare la conversione?',
        'Il PDF caricato e il documento prodotto (${c['nome_file']}) saranno eliminati.')) {
      return;
    }
    if (!mounted) return;
    try {
      await apiDi(context).delete('$_base/${c['id']}');
      await _aggiorna();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _scarica(Map<String, dynamic> c) async {
    final risultato = (c['risultato'] as Map?) ?? const {};
    try {
      await salvaFile(apiDi(context), '$_base/${c['id']}/file', '${risultato['nome'] ?? 'documento.${c['formato']}'}');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => ListView(padding: const EdgeInsets.all(16), children: [
        Sezione(
          titolo: 'Converti un PDF',
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('Il PDF diventa un documento da modificare con Word o LibreOffice: testo, titoli, elenchi, '
                'tabelle e immagini; le parti che si ripetono in cima e in fondo alle pagine diventano intestazione '
                'e piè di pagina, con il numero di pagina. Le pagine scansionate si leggono con il riconoscimento '
                'del testo (OCR): se ne ricava il testo, non le immagini.'),
            const SizedBox(height: 4),
            Text(
              'L\'impaginazione non è identica all\'originale e il documento va ricontrollato. '
              'Va bene anche un PDF firmato (.p7m)${_maxMb == null ? '' : ', fino a $_maxMb MB'}. '
              'Le conversioni restano disponibili per un giorno.',
              style: Theme.of(context).textTheme.bodySmall,
            ),
            const SizedBox(height: 12),
            Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              Semantics(
                label: 'Formato del documento',
                child: SegmentedButton<String>(
                  segments: [
                    for (final f in _etichetteFormato.entries) ButtonSegment(value: f.key, label: Text(f.value)),
                  ],
                  selected: {_formato},
                  onSelectionChanged: (s) => setState(() => _formato = s.first),
                ),
              ),
              AzioneModifica(child: FilledButton.icon(
                onPressed: _invio ? null : _carica,
                icon: _invio
                    ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                    : const Icon(Icons.upload_file),
                label: const Text('Scegli il PDF e converti'),
              )),
            ]),
          ]),
        ),
        Sezione(
          titolo: 'Le tue conversioni',
          azioni: [
            IconButton(tooltip: 'Aggiorna', onPressed: _aggiorna, icon: const Icon(Icons.refresh)),
            ScaricaTabella.mappe(titolo: 'Conversioni', elenco: _conversioni, colonne: {
              'File': 'nome_file', 'Formato': (c) => _etichetteFormato[c['formato']] ?? c['formato'], 'Stato': (c) => _etichetteStato[c['stato']] ?? c['stato'],
              'Pagine': (c) => (c['risultato'] as Map?)?['pagine'], 'Lette con OCR': (c) => (c['risultato'] as Map?)?['pagine_ocr'],
              'Immagini': (c) => (c['risultato'] as Map?)?['immagini'], 'Errore': 'errore', 'Avviso': 'avviso',
            }),
          ],
          child: !_caricato
              ? const Center(child: Padding(
                  padding: EdgeInsets.all(16),
                  child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'),
                ))
              : _errore != null
                  ? Semantics(liveRegion: true, child: Text(_errore!))
                  : _conversioni.isEmpty
                      ? const Text('Nessuna conversione nell\'ultimo giorno.')
                      : Column(children: [for (final c in _conversioni) _riga(c)]),
        ),
      ]);

  Widget _riga(Map<String, dynamic> c) {
    final stato = c['stato'] as String? ?? 'in_coda';
    final risultato = (c['risultato'] as Map?)?.cast<String, dynamic>();
    final colori = Theme.of(context).colorScheme;
    final dettagli = <String>[
      _etichetteFormato[c['formato']] ?? '${c['formato']}',
      if (risultato != null) ..._statistiche(risultato),
    ];
    return ListTile(
      contentPadding: EdgeInsets.zero,
      leading: switch (stato) {
        'completata' => Icon(Icons.description_outlined, color: colori.primary),
        'errore' => Icon(Icons.error_outline, color: colori.error),
        _ => const SizedBox(width: 24, height: 24, child: CircularProgressIndicator(strokeWidth: 2)),
      },
      title: Text('${c['nome_file']}'),
      subtitle: Semantics(
        liveRegion: true,
        child: Text([
          _etichetteStato[stato] ?? stato,
          ...dettagli,
          if (c['errore'] != null) '${c['errore']}',
          if (c['avviso'] != null) '${c['avviso']}',
        ].join(' · ')),
      ),
      trailing: Wrap(spacing: 4, children: [
        if (stato == 'completata')
          AzioneModifica(child: IconButton(
            tooltip: 'Scarica ${risultato?['nome'] ?? 'il documento'}',
            onPressed: () => _scarica(c),
            icon: const Icon(Icons.download),
          )),
        AzioneModifica(child: IconButton(
          tooltip: 'Elimina la conversione di ${c['nome_file']}',
          onPressed: () => _elimina(c),
          icon: const IconaElimina(),
        )),
      ]),
    );
  }

  List<String> _statistiche(Map<String, dynamic> r) {
    final pagine = r['pagine'] as int? ?? 0, ocr = r['pagine_ocr'] as int? ?? 0, immagini = r['immagini'] as int? ?? 0;
    return [
      if (pagine > 0) pagine == 1 ? '1 pagina' : '$pagine pagine',
      if (ocr > 0) ocr == 1 ? '1 letta con OCR' : '$ocr lette con OCR',
      if (immagini > 0) immagini == 1 ? '1 immagine' : '$immagini immagini',
    ];
  }
}
