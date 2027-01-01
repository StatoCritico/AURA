import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'bozza.dart';
import 'computi_carica.dart';
import 'computi_confronto.dart';
import 'computi_file.dart';
import 'computi_sal.dart';
import 'comune.dart';
import 'documenti_computo.dart';
import 'lavori_comune.dart';

/// Contabilità → Computi e SAL: file XPWE del contratto (o OdL), stati di avanzamento ricavati dai file, documenti e
/// confronti. Il file resta com'è: AURA lo legge.
class ComputiPagina extends StatelessWidget {
  const ComputiPagina({super.key, this.scegli});

  /// Scelta dei file, sostituibile nei test.
  final Future<List<FileScelto>> Function()? scegli;

  @override
  Widget build(BuildContext context) => ConOrdine(
        senza: (_, scelta) => _Lavori(key: const ValueKey('senza'), scelta: scelta, scegli: scegli),
        builder: (_, contratto, ordine, scelta) =>
            _Lavori(key: ValueKey('$contratto-$ordine'), contratto: contratto, ordine: ordine, scelta: scelta, scegli: scegli),
      );
}

class _Lavori extends StatefulWidget {
  const _Lavori({super.key, this.contratto, this.ordine, required this.scelta, this.scegli});

  final int? contratto;
  final String? ordine;
  final Widget scelta;
  final Future<List<FileScelto>> Function()? scegli;

  @override
  State<_Lavori> createState() => _LavoriState();
}

class _LavoriState extends State<_Lavori> {
  Map<String, dynamic>? _dati;
  List<Map<String, dynamic>> _bozze = const [];
  Object? _errore;

  ApiClient get _api => context.read<ApiClient>();
  Map<String, String> get _ambito =>
      {if (widget.contratto != null) 'contratto_id': '${widget.contratto}', if (widget.ordine != null) 'ordine_id': widget.ordine!};

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final r = await _api.get('$baseContabilita/lavori', query: _ambito) as Map<String, dynamic>;
      final b = await _api.get(baseBozze, query: _ambito) as Map<String, dynamic>;
      if (mounted) {
        setState(() {
          _bozze = elencoDi(b['bozze']);
          _dati = r;
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _nuovi() async {
    final file = await (widget.scegli ?? () => scegliFiles(['xpwe', 'zip', 'xml']))();
    if (!mounted) return;
    var salvati = false;
    for (final (i, f) in file.indexed) {
      final fatto = await showDialog<bool>(
        context: context,
        builder: (_) => FinestraCarica(api: _api, file: f, ambito: _ambito, contatore: file.length > 1 ? '${i + 1} di ${file.length}' : null),
      );
      if (!mounted) return;
      salvati = salvati || fatto == true;
    }
    if (salvati) await _carica();
  }

  Future<void> _finestra(Widget f) async {
    final cambiato = await showDialog<bool>(context: context, builder: (_) => f);
    if (cambiato == true && mounted) await _carica();
  }

  Future<void> _apriBozza(Map<String, dynamic> b) async {
    try {
      final intera = await _api.get('$baseBozze/${b['id']}') as Map<String, dynamic>;
      if (mounted) await _finestra(FinestraBozza(api: _api, bozza: intera));
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _nuovaBozza() async {
    final b = await showDialog<Map<String, dynamic>>(context: context, builder: (_) => FinestraNuovaBozza(api: _api, ambito: _ambito));
    if (b == null || !mounted) return;
    await showDialog<bool>(context: context, builder: (_) => FinestraBozza(api: _api, bozza: b));
    if (mounted) await _carica();
  }

  Future<void> _copiaBozza(Map<String, dynamic> b) async {
    try {
      await _api.post(baseBozze, {
        'titolo': '${b['titolo']} (copia)', 'da': b['id'], 'contratto_id': widget.contratto, 'ordine_id': widget.ordine, //
      });
      if (mounted) await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _elimina(String titolo, String testo, String percorso) async {
    if (!await conferma(context, titolo, testo) || !mounted) return;
    try {
      await _api.delete('$baseContabilita/$percorso');
      if (mounted) await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final testi = Theme.of(context).textTheme;
    final file = elencoDi(_dati?['file']), sal = elencoDi(_dati?['sal']);
    return ListView(padding: const EdgeInsets.all(16), children: [
      widget.scelta,
      const SizedBox(height: 12),
      Text(
          'Carica i file XPWE salvati da PriMus. Il formato non contiene i SAL: li registri qui scegliendo fino a quale voce arrivano, '
          'e AURA ne ricava importi e documenti.',
          style: testi.bodySmall),
      if (_errore != null) Padding(padding: const EdgeInsets.only(top: 12), child: Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error))),
      if (_dati == null && _errore == null) const Padding(padding: EdgeInsets.only(top: 12), child: LinearProgressIndicator()),
      if (_dati != null) ...[
        _titolo('Computi in preparazione', [
          AzioneModifica(
            child: FilledButton.icon(key: const ValueKey('nuova-bozza'), onPressed: _nuovaBozza, icon: const Icon(Icons.add), label: const Text('Nuovo computo')),
          ),
          ScaricaTabella.mappe(titolo: 'Computi in preparazione', elenco: _bozze, colonne: {
            'Titolo': 'titolo', 'Oggetto': 'oggetto', 'Prezzario': 'prezzario', 'Voci': 'numero_voci', 'Totale €': (b) => numero(b['totale']),
          }),
          StrumentiComputo(api: _api, ambito: _ambito, alCambio: _carica),
        ]),
        if (_bozze.isEmpty) const Text('Nessuno. Un computo nuovo prende le voci da un prezzario; finito, si archivia fra i file.'),
        for (final b in _bozze) _schedaBozza(b),
        _titolo('File', [
          AzioneModifica(child: FilledButton.icon(onPressed: _nuovi, icon: const Icon(Icons.upload_file_outlined), label: const Text('Carica XPWE'))),
          if (file.length > 1)
            OutlinedButton.icon(
              onPressed: () => showDialog<void>(context: context, builder: (_) => FinestraConfronto(api: _api, file: file, sal: sal)),
              icon: const Icon(Icons.compare_arrows_outlined),
              label: const Text('Confronta'),
            ),
          ScaricaTabella.mappe(titolo: 'File di contabilità', elenco: file, colonne: {
            'Titolo': (f) => f['titolo'] ?? f['nome_file'], 'Tipo': (f) => nomiTipoFile[f['tipo']] ?? f['tipo'], 'Data': 'data_documento', 'Voci': 'numero_voci',
            'Totale lordo €': (f) => numero(f['totale']), 'File': 'nome_file',
          }),
        ]),
        if (file.isEmpty)
          Text(widget.contratto == null ? 'Scegli un contratto, o carica un file senza contratto.' : 'Nessun file: carica il computo e la contabilità del contratto.'),
        for (final f in file) _schedaFile(f),
        if (widget.contratto != null) ...[
          _titolo('Stati di avanzamento', [
            AzioneModifica(
              child: FilledButton.icon(
                key: const ValueKey('nuovo-sal'),
                onPressed: () => _finestra(FinestraSal(api: _api, contratto: widget.contratto!, ordine: widget.ordine, lavori: _dati!)),
                icon: const Icon(Icons.add),
                label: const Text('Nuovo SAL'),
              ),
            ),
            ScaricaTabella.mappe(titolo: 'Stati di avanzamento', elenco: sal, colonne: {
              'SAL n.': 'numero', 'A tutto il': 'data', 'Totale €': (s) => numero(s['totale']), 'Criterio': 'descrizione_criterio',
              'Certificato n.': (s) => (s['certificato'] as Map?)?['numero'],
            }),
          ]),
          if (sal.isEmpty) const Text('Nessun SAL registrato. Se il file manca puoi scrivere gli importi a mano.'),
          for (final s in sal) _schedaSal(s),
        ],
      ],
    ]);
  }

  Widget _titolo(String t, List<Widget> azioni) => Padding(
        padding: const EdgeInsets.only(top: 20, bottom: 8),
        child: Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text(t, style: Theme.of(context).textTheme.titleMedium),
          ...azioni,
        ]),
      );

  Widget _schedaBozza(Map<String, dynamic> b) => Card(
        child: ListTile(
          leading: const Icon(Icons.edit_note_outlined),
          title: Text('${b['titolo']}'),
          subtitle: Text(['${b['prezzario'] ?? 'prezzario tolto'}', '${b['numero_voci']} voci', '${euro(b['totale'])} € lordi'].join(' · ')),
          onTap: () => _apriBozza(b),
          trailing: AzioneModifica(
            child: PopupMenuButton<String>(
              tooltip: 'Altre azioni',
              onSelected: (v) => v == 'copia' ? _copiaBozza(b) : _elimina('Elimina il computo', 'Togliere «${b['titolo']}» da AURA?', 'bozze/${b['id']}'),
              itemBuilder: (_) => const [PopupMenuItem(value: 'copia', child: Text('Duplica')), PopupMenuItem(value: 'elimina', child: Text('Elimina'))],
            ),
          ),
        ),
      );

  Widget _schedaFile(Map<String, dynamic> f) {
    final c = (f['conteggi'] as Map?) ?? const {};
    final problemi = [
      if ((c['errore'] ?? 0) > 0) c['errore'] == 1 ? '1 errore' : '${c['errore']} errori',
      if ((c['avviso'] ?? 0) > 0) c['avviso'] == 1 ? '1 avviso' : '${c['avviso']} avvisi',
    ];
    return Card(
      child: ListTile(
        leading: Icon(f['tipo'] == 'computo' ? Icons.calculate_outlined : f['tipo'] == 'variante' ? Icons.alt_route_outlined : Icons.menu_book_outlined),
        title: Text('${f['titolo'] ?? f['nome_file']}'),
        subtitle: Text([
          nomiTipoFile[f['tipo']] ?? '${f['tipo']}',
          if (f['data_documento'] != null) giorno(f['data_documento']),
          '${f['numero_voci'] ?? 0} voci',
          '${euro(f['totale'])} € lordi',
          if (problemi.isNotEmpty) problemi.join(' e '),
        ].join(' · ')),
        onTap: () => _finestra(FinestraFile(api: _api, fileId: '${f['id']}')),
        trailing: Row(mainAxisSize: MainAxisSize.min, children: [
          MenuDocumenti(documenti: documentiFile, percorso: (d) => '$baseContabilita/file/${f['id']}/documenti/$d'),
          AzioneModifica(
            child: PopupMenuButton<String>(
              tooltip: 'Altre azioni',
              onSelected: (v) => v == 'elimina'
                  ? _elimina('Elimina il file', 'Togliere «${f['titolo'] ?? f['nome_file']}» da AURA?', 'file/${f['id']}')
                  : salvaFile(_api, '$baseContabilita/file/${f['id']}/originale', '${f['nome_file']}'),
              itemBuilder: (_) => const [
                PopupMenuItem(value: 'originale', child: Text('Scarica il file originale')),
                PopupMenuItem(value: 'elimina', child: Text('Elimina')),
              ],
            ),
          ),
        ]),
      ),
    );
  }

  Widget _schedaSal(Map<String, dynamic> s) {
    final c = s['certificato'] as Map?;
    return Card(
      child: ListTile(
        leading: CircleAvatar(child: Text('${s['numero']}')),
        title: Text('${euro(s['totale'])} €'),
        subtitle: Text([
          'SAL n. ${s['numero']}${s['data'] == null ? '' : ' a tutto il ${giorno(s['data'])}'}',
          '${s['descrizione_criterio']}',
          c == null ? 'senza certificato' : 'certificato n. ${c['numero']} (${c['stato']})',
        ].join(' · ')),
        onTap: () => _finestra(FinestraSal(api: _api, contratto: widget.contratto!, ordine: widget.ordine, lavori: _dati!, sal: s)),
        trailing: Row(mainAxisSize: MainAxisSize.min, children: [
          MenuDocumenti(
            documenti: s['file_id'] == null ? [for (final d in documentiSal) if (d.$1 == 'sal' || d.$1 == 'situazione') d] : documentiSal,
            percorso: (d) => '$baseContabilita/sal/${s['id']}/documenti/$d',
            archivia: true,
            firmati: ('sal', '${s['id']}'),
          ),
          AzioneModifica(
            child: PopupMenuButton<String>(
              tooltip: 'Altre azioni',
              onSelected: (v) => v == 'elimina'
                  ? _elimina('Elimina il SAL', 'Togliere il SAL n. ${s['numero']}?', 'sal/${s['id']}')
                  : salvaFile(_api, '$baseContabilita/sal/${s['id']}/fascicolo', 'fascicolo.zip', query: {'formato': v}),
              itemBuilder: (_) => const [
                PopupMenuItem(value: 'pdf', child: Text('Fascicolo del SAL (zip con i PDF)')),
                PopupMenuItem(value: 'xlsx', child: Text('Fascicolo del SAL (zip con gli Excel)')),
                PopupMenuItem(value: 'elimina', child: Text('Elimina')),
              ],
            ),
          ),
        ]),
      ),
    );
  }
}
