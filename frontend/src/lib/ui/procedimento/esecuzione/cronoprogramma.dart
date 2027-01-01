import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../api/api_client.dart';
import '../../../util/download.dart';
import '../../../util/scelta_file.dart';
import '../../comune/tabella_scheda.dart';
import '../../comuni.dart';
import '../../contabilita/comune.dart' show euro, giorno;
import '../../permessi.dart';
import '../procedimento_api.dart' show Avvisi;
import 'cronoprogramma_finestre.dart';
import 'cronoprogramma_gantt.dart';
import 'cronoprogramma_importi.dart';

const baseCronoprogramma = '/api/v1/esecuzione/cronoprogramma';

typedef Mappa = Map<String, dynamic>;

/// Procedimento → Esecuzione → Cronoprogramma (31/12/2026, progettazione/aura_esecuzione_cronoprogramma.md): versioni, attività in tabella con il
/// diagramma di Gantt accanto (sotto, su uno schermo stretto), importi previsti contro i SAL e pagamenti.
class CronoprogrammaEsecuzione extends StatefulWidget {
  const CronoprogrammaEsecuzione({super.key, required this.contrattoId, this.scegli = scegliFile, this.oggi});

  final String contrattoId;
  final Future<FileScelto?> Function(List<String> estensioni) scegli;
  final DateTime? oggi;

  @override
  State<CronoprogrammaEsecuzione> createState() => _CronoprogrammaEsecuzioneState();
}

class _CronoprogrammaEsecuzioneState extends State<CronoprogrammaEsecuzione> {
  Mappa? _elenco, _v;
  List<Mappa> _righe = const [];
  Object? _errore;
  Mappa? _scelta;
  bool _importi = false, _lavoro = false;
  int _giro = 0;

  ApiClient get _api => context.read<ApiClient>();
  List<Mappa> get _versioni => (_elenco?['versioni'] as List? ?? const []).cast<Mappa>();
  bool get _modificabile => _v?['modificabile'] == true;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void didUpdateWidget(CronoprogrammaEsecuzione vecchio) {
    super.didUpdateWidget(vecchio);
    if (vecchio.contrattoId != widget.contrattoId) {
      _elenco = _v = null;
      _carica();
    }
  }

  /// Le versioni e quella [id]; senza id la vigente, o la più recente.
  Future<void> _carica({String? id}) async {
    final giro = ++_giro;
    setState(() => _errore = null);
    try {
      final e = await _api.get('$baseCronoprogramma/${widget.contrattoId}') as Mappa;
      final versioni = (e['versioni'] as List).cast<Mappa>();
      final quale = versioni.any((v) => v['id'] == id) ? id : (e['vigente'] ?? versioni.firstOrNull?['id']) as String?;
      final v = quale == null || !mounted ? null : await _api.get('$baseCronoprogramma/versioni/$quale') as Mappa;
      if (!mounted || giro != _giro) return;
      setState(() => _elenco = e);
      _metti(v);
    } catch (e) {
      if (mounted && giro == _giro) setState(() => _errore = e);
    }
  }

  /// La versione appena letta o salvata prende il posto di quella a video.
  void _metti(Mappa? v) {
    setState(() {
      _v = v;
      _righe = [
        for (final a in (v?['attivita'] as List? ?? const []).cast<Mappa>())
          {...a, 'avanzamento': _intero(a['avanzamento'])},
      ];
      _scelta = _righe.where((r) => r['id'] == _scelta?['id']).firstOrNull;
    });
    for (final m in (v?['messaggi'] as List? ?? const [])) {
      mostraMessaggio(context, '$m');
    }
  }

  static num _intero(Object? v) {
    final n = num.tryParse('$v') ?? 0;
    return n == n.roundToDouble() ? n.round() : n;
  }

  /// Una scrittura che restituisce la versione intera. Se nel frattempo un collega ha salvato, si ricarica.
  Future<Mappa?> _scrivi(Future<dynamic> Function() fa) async {
    try {
      final r = await fa() as Mappa;
      if (mounted) _metti(r);
      return r;
    } on ApiException catch (e) {
      if (e.status == 409 && mounted) await _carica(id: _v?['id'] as String?);
      rethrow;
    }
  }

  Future<void> _azione(Future<dynamic> Function() fa) async {
    if (_lavoro) return;
    setState(() => _lavoro = true);
    try {
      await _scrivi(fa);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<Mappa?> _salvaCampo(Mappa riga, String campo, Object? valore) async {
    final r = await _scrivi(() => _api.put('$baseCronoprogramma/attivita/${riga['id']}', {'versione': _v!['versione'], campo: valore}));
    return r == null ? null : _righe.where((x) => x['id'] == riga['id']).firstOrNull;
  }

  Future<void> _aggiungi({bool dentro = false}) => _azione(() async {
        final s = _scelta;
        final r = await _api.post('$baseCronoprogramma/versioni/${_v!['id']}/attivita',
            {'versione': _v!['versione'], if (s != null && dentro) 'padre_id': s['id'], if (s != null && !dentro) 'dopo_id': s['id']}) as Mappa;
        _scelta = {'id': r['nuova']};
        return r;
      });

  Future<void> _sposta(String verso) => _azione(() => _api.post('$baseCronoprogramma/attivita/${_scelta!['id']}/sposta', {'versione': _v!['versione'], 'verso': verso}));

  Future<void> _togli() async {
    final s = _scelta!;
    if (!await conferma(context, 'Eliminare l\'attività?', '«${s['nome']}»${s['gruppo'] == true ? ', con tutte le attività del gruppo' : ''}. Si tolgono anche i legami delle altre con lei.')) return;
    if (!mounted) return;
    // delete non legge la risposta: dopo si ricarica
    try {
      await _api.delete('$baseCronoprogramma/attivita/${s['id']}?versione=${_v!['versione']}');
      if (mounted) await _carica(id: _v!['id'] as String);
    } catch (e) {
      if (!mounted) return;
      mostraErrore(context, e);
      await _carica(id: _v!['id'] as String);
    }
  }

  // --- versioni e finestre -------------------------------------------------------------------

  /// Apre una finestra che restituisce la versione da mostrare.
  Future<void> _finestra(Widget f) async {
    final r = await showDialog<Mappa>(context: context, barrierDismissible: false, builder: (_) => f);
    if (r != null && mounted) {
      for (final m in (r['messaggi'] as List? ?? const [])) {
        mostraMessaggio(context, '$m');
      }
      await _carica(id: r['id'] as String);
    }
  }

  Future<void> _nuova(String come) => switch (come) {
        'importa' => _finestra(FinestraImportaCronoprogramma(api: _api, contratto: widget.contrattoId, scegli: widget.scegli, prima: _versioni.isEmpty)),
        'sposta' => _finestra(FinestraSpostamento(api: _api, versione: _v!)),
        _ => _finestra(FinestraVersione(api: _api, contratto: widget.contrattoId, copia: come == 'copia' ? _v : null, prima: _versioni.isEmpty, consegna: (_elenco?['termini'] as Map?)?['consegna'])),
      };

  Future<void> _altro(String voce) async {
    final v = _v!, url = '$baseCronoprogramma/versioni/${v['id']}';
    switch (voce) {
      case 'dati':
        await _finestra(FinestraVersione(api: _api, contratto: widget.contrattoId, versione: v));
      case 'vigente':
        final c = _versioni.where((x) => x['stato'] == 'vigente').firstOrNull;
        if (await conferma(context, 'Rendere vigente questa versione?',
            c == null ? '«${v['nome']}» diventa il cronoprogramma del contratto.' : '«${v['nome']}» prende il posto di «${c['nome']}», che resta in sola lettura e non torna indietro.')) {
          await _azione(() => _api.post('$url/vigente', {'versione': v['versione']}));
          if (mounted) await _carica(id: v['id'] as String);
        }
      case 'carica':
        final f = await widget.scegli(const ['pdf', 'p7m', 'docx', 'odt', 'xlsx', 'ods', 'xml', 'mpp']);
        if (f == null || !mounted) return;
        await _azione(() => _api.postMultipart('$url/documento', campi: const {}, campoFile: 'file', bytes: f.bytes, nomeFile: f.name));
      case 'documento':
        await salvaFile(_api, '$url/documento', '${v['documento']}');
      case 'elimina':
        if (await conferma(context, 'Eliminare la versione?', 'Si elimina «${v['nome']}» con le sue attività.${v['stato'] == 'vigente' ? ' È quella vigente: nessun\'altra prende il suo posto da sola.' : ''}')) {
          try {
            await _api.delete(url);
            if (mounted) await _carica();
          } catch (e) {
            if (mounted) mostraErrore(context, e);
          }
        }
      default:
        final (formato, foglio) = switch (voce) { 'pdf-a4' => ('pdf', 'a4'), 'pdf-a3' => ('pdf', 'a3'), _ => (voce, 'a3') };
        await salvaFile(_api, '$url/esporta', 'cronoprogramma.$formato', query: {'formato': formato, 'foglio': foglio});
    }
  }

  // --- pagina --------------------------------------------------------------------------------

  @override
  Widget build(BuildContext context) {
    if (_errore != null && _elenco == null) {
      return Center(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Semantics(liveRegion: true, child: Text('$_errore', textAlign: TextAlign.center)),
          TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
        ]),
      );
    }
    final e = _elenco;
    if (e == null) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    final v = _v;
    if (v == null) return _senzaVersioni(context, e);
    return LayoutBuilder(builder: (context, spazio) {
      final largo = spazio.maxWidth >= 1000;
      final avvisi = [...(v['avvisi'] as List)];
      final testa = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [_barra(context, v), _riassunto(context, v), if (avvisi.isNotEmpty) Avvisi(avvisi)]);
      if (_importi) {
        return ListView(children: [
          testa,
          ImportiCronoprogramma(key: ValueKey('importi-${v['id']}-${v['versione']}'), versione: v['id'] as String, contratto: '${(e['contratto'] as Map)['codice'] ?? ''}'),
        ]);
      }
      final gantt = DiagrammaGantt(attivita: _righe, scadenza: (v['termini'] as Map)['scadenza'], oggi: widget.oggi);
      if (_righe.isEmpty) return ListView(children: [testa, _senzaAttivita(context)]);
      // con uno schermo basso o stretto si scorre: prima la tabella, poi il diagramma
      if (!largo || spazio.maxHeight < 560) {
        return ListView(children: [
          testa,
          SizedBox(height: largo ? 460 : 640, child: _tabella(context)), // sul telefono i comandi stanno su più righe
          const Divider(),
          SizedBox(height: (190.0 + _righe.length * 28).clamp(260, 520), child: gantt),
        ]);
      }
      return Column(children: [
        // gli avvisi non tolgono lo spazio alla tabella
        ConstrainedBox(constraints: BoxConstraints(maxHeight: spazio.maxHeight * 0.4), child: SingleChildScrollView(child: testa)),
        Expanded(child: Row(children: [Expanded(flex: 11, child: _tabella(context)), const VerticalDivider(width: 1), Expanded(flex: 10, child: gantt)])),
      ]);
    });
  }

  Widget _barra(BuildContext context, Mappa v) {
    final modificabile = _modificabile && !_lavoro, documento = v['documento'];
    return Padding(
      padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
      child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 330),
          child: DropdownButtonFormField<String>(
            key: ValueKey('versione-${v['id']}-${v['stato']}'),
            initialValue: v['id'] as String,
            isExpanded: true,
            decoration: const InputDecoration(labelText: 'Versione', isDense: true, border: OutlineInputBorder()),
            items: [
              for (final x in _versioni)
                DropdownMenuItem(value: x['id'] as String, child: Text('n. ${x['numero']} – ${x['nome']} (${'${x['stato_nome']}'.toLowerCase()})', overflow: TextOverflow.ellipsis)),
            ],
            onChanged: (id) => _carica(id: id),
          ),
        ),
        SegmentedButton<bool>(
          showSelectedIcon: false,
          segments: const [ButtonSegment(value: false, label: Text('Attività')), ButtonSegment(value: true, label: Text('Importi e pagamenti'))],
          selected: {_importi},
          onSelectionChanged: (s) => setState(() => _importi = s.first),
        ),
        if (_elenco!['modificabile'] == true) AzioneModifica(child: _menu('Nuova versione', Icons.add, _nuova, [
          ('vuota', 'Vuota'),
          ('copia', 'Copia di questa'),
          ('importa', 'Da Excel o MS Project'),
          ('sposta', 'Sposta dopo sospensione o proroga'),
        ])),
        if (_modificabile)
          AzioneModifica(
            child: OutlinedButton.icon(
              onPressed: modificabile ? () => _finestra(FinestraDalComputo(api: _api, contratto: widget.contrattoId, versione: v)) : null,
              icon: const Icon(Icons.playlist_add),
              label: const Text('Attività dal computo'),
            ),
          ),
        AzioneModifica(child: _menu('Esporta', Icons.download_outlined, _altro, const [
          ('pdf-a3', 'Diagramma PDF, foglio A3'),
          ('pdf-a4', 'Diagramma PDF, foglio A4'),
          ('xml', 'MS Project (XML)'),
          ('xlsx', 'Excel, da modificare e ricaricare'),
          ('ods', 'LibreOffice'),
          ('csv', 'CSV'),
        ])),
        if (documento != null)
          TextButton.icon(
            onPressed: soloConsultazione(context) && !'$documento'.toLowerCase().endsWith('.pdf') ? null : () => _altro('documento'),
            icon: const Icon(Icons.description_outlined),
            label: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 220), child: Text('$documento', overflow: TextOverflow.ellipsis)),
          ),
        if (_modificabile)
          AzioneModifica(child: _menu('Altro', Icons.more_horiz, _altro, [
            ('dati', 'Dati della versione'),
            if (v['stato'] != 'vigente') ('vigente', 'Rendi vigente'),
            ('carica', 'Carica il documento firmato'),
            ('elimina', 'Elimina la versione'),
          ])),
      ]),
    );
  }

  Widget _menu(String testo, IconData icona, void Function(String) scelta, List<(String, String)> voci) => PopupMenuButton<String>(
        tooltip: testo,
        enabled: !_lavoro,
        onSelected: scelta,
        itemBuilder: (_) => [for (final (k, t) in voci) PopupMenuItem(value: k, child: Text(t))],
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 10),
          child: Row(mainAxisSize: MainAxisSize.min, children: [Icon(icona, size: 20), const SizedBox(width: 6), Text(testo), const Icon(Icons.arrow_drop_down, size: 20)]),
        ),
      );

  Widget _riassunto(BuildContext context, Mappa v) {
    final t = v['termini'] as Map;
    final parti = [
      '${v['tipo_nome']}${v['atto'] == null ? '' : ', ${v['atto']}'}',
      if (v['dal'] != null) 'dal ${giorno(v['dal'])}${v['al'] == null ? '' : ' al ${giorno(v['al'])}, ${v['durata']} giorni'}',
      if (v['importo'] != null) '${euro(v['importo'])} €',
      if (_righe.isNotEmpty) 'fatto ${_intero(v['avanzamento'])}%',
      t['scadenza'] == null ? 'termine contrattuale non ancora noto: registra il verbale di consegna in Verbali e ordini' : 'termine contrattuale ${giorno(t['scadenza'])}',
    ];
    return Padding(padding: const EdgeInsets.fromLTRB(12, 2, 12, 6), child: Text(parti.join(' · '), style: Theme.of(context).textTheme.bodySmall));
  }

  Widget _tabella(BuildContext context) {
    final s = _scelta, puo = s != null && !_lavoro;
    Widget azione(IconData icona, String testo, VoidCallback? fa) =>
        AzioneModifica(child: IconButton(icon: Icon(icona), tooltip: testo, visualDensity: VisualDensity.compact, onPressed: fa));
    return TabellaScheda(
      key: ValueKey('attivita-${_v!['id']}'),
      titolo: 'Cronoprogramma ${_v!['nome']}',
      vuota: 'Nessuna attività',
      righe: _righe,
      onSelezione: (r) => setState(() => _scelta = r),
      onSalvaCampo: _modificabile && !soloConsultazione(context) ? _salvaCampo : null,
      titoloScheda: (r) => '${r['codice']} ${r['nome']}',
      colonne: [
        const ColonnaTabella('codice', 'Codice', larghezza: 80, modificabile: true),
        ColonnaTabella('nome', 'Attività', larghezza: 260, modificabile: true, testo: (r) => '${'    ' * (r['livello'] as int? ?? 0)}${r['nome']}'),
        const ColonnaTabella('inizio', 'Inizio', tipo: TipoColonna.data, larghezza: 105, modificabile: true),
        const ColonnaTabella('durata', 'Giorni', tipo: TipoColonna.intero, larghezza: 75, modificabile: true),
        const ColonnaTabella('fine', 'Fine', tipo: TipoColonna.data, larghezza: 105, modificabile: true),
        const ColonnaTabella('predecessori', 'Dopo di', larghezza: 120, modificabile: true),
        const ColonnaTabella('importo', 'Importo', tipo: TipoColonna.importo, larghezza: 130, modificabile: true),
        const ColonnaTabella('avanzamento', 'Fatto %', tipo: TipoColonna.intero, larghezza: 80, modificabile: true),
        const ColonnaTabella('margine', 'Margine', tipo: TipoColonna.intero, larghezza: 85),
        ColonnaTabella('critica', 'Critica', larghezza: 80, testo: (r) => r['critica'] == true ? 'Sì' : ''),
        const ColonnaTabella('cardine', 'Cardine', tipo: TipoColonna.booleano, larghezza: 85, modificabile: true),
        const ColonnaTabella('fissa', 'Data fissa', tipo: TipoColonna.booleano, larghezza: 95, modificabile: true),
      ],
      azioni: [
        if (_modificabile) ...[
          azione(Icons.add, s == null ? 'Aggiungi un\'attività in fondo' : 'Aggiungi un\'attività sotto quella scelta', _lavoro ? null : _aggiungi),
          azione(Icons.subdirectory_arrow_right, 'Aggiungi un\'attività dentro quella scelta', puo ? () => _aggiungi(dentro: true) : null),
          azione(Icons.format_indent_increase, 'Metti nel gruppo dell\'attività sopra', puo ? () => _sposta('dentro') : null),
          azione(Icons.format_indent_decrease, 'Porta fuori dal gruppo', puo ? () => _sposta('fuori') : null),
          azione(Icons.arrow_upward, 'Sposta su', puo ? () => _sposta('su') : null),
          azione(Icons.arrow_downward, 'Sposta giù', puo ? () => _sposta('giu') : null),
          azione(Icons.delete_outline, 'Elimina l\'attività', puo ? _togli : null),
        ],
        const Tooltip(
          message: '«Dopo di»: i codici delle attività che devono finire prima, separati da punto e virgola. 3+5 = cinque giorni dopo la 3; 3II+5 = cinque giorni dopo '
              'l\'inizio della 3.\n«Inizio»: non prima di quel giorno; vuoto, lo decidono i legami. «Data fissa»: la data resta anche se un legame non la rispetta.\n'
              '«Margine»: di quanti giorni può slittare senza spostare la fine dei lavori. I giorni sono naturali e consecutivi.',
          triggerMode: TooltipTriggerMode.tap,
          showDuration: Duration(seconds: 12),
          child: Padding(padding: EdgeInsets.all(8), child: Icon(Icons.help_outline, size: 20, semanticLabel: 'Come si compila la tabella')),
        ),
      ],
    );
  }

  Widget _senzaVersioni(BuildContext context, Mappa e) => ListView(padding: const EdgeInsets.all(24), children: [
        Text('Questo contratto non ha ancora un cronoprogramma', style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 8),
        const Text('Puoi scriverlo qui, prendendo le attività dal computo, oppure caricare quello ricevuto dal progettista o dall\'impresa: '
            'un file XML salvato da MS Project o un foglio Excel come il modello.'),
        const SizedBox(height: 16),
        if (e['modificabile'] == true)
          Wrap(spacing: 12, runSpacing: 12, children: [
            AzioneModifica(child: FilledButton.icon(onPressed: () => _nuova('vuota'), icon: const Icon(Icons.add), label: const Text('Nuovo cronoprogramma'))),
            AzioneModifica(child: OutlinedButton.icon(onPressed: () => _nuova('importa'), icon: const Icon(Icons.upload_file_outlined), label: const Text('Importa da Excel o MS Project'))),
          ])
        else
          const Text('Lo può preparare chi segue il contratto.'),
      ]);

  Widget _senzaAttivita(BuildContext context) => Padding(
        padding: const EdgeInsets.all(24),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Questa versione non ha attività. Aggiungi la prima, oppure prendile dal computo: poi scrivi quanti giorni dura ognuna e dopo quale comincia.'),
          const SizedBox(height: 16),
          if (_modificabile) AzioneModifica(child: FilledButton.icon(onPressed: _lavoro ? null : _aggiungi, icon: const Icon(Icons.add), label: const Text('Aggiungi un\'attività'))),
        ]),
      );
}
