import 'dart:async';

import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'computi_controlli.dart';
import 'comune.dart';
import 'lavori_comune.dart';

/// Un file XPWE: riepiloghi, controlli e voci con le misure; esportazione delle voci filtrate.
class FinestraFile extends StatefulWidget {
  const FinestraFile({super.key, required this.api, required this.fileId});

  final ApiClient api;
  final String fileId;

  @override
  State<FinestraFile> createState() => _FinestraFileState();
}

class _FinestraFileState extends State<FinestraFile> with SingleTickerProviderStateMixin {
  late final TabController _schede;
  late final Future<Map<String, dynamic>> _file;
  final _cerca = TextEditingController();
  Timer? _attesa;
  String _categoria = '', _capitolo = '';
  DateTime? _dal, _al;
  bool _sicurezza = false, _cambiato = false;
  int _pagina = 1;
  Map<String, dynamic>? _voci;
  String? _errore;

  String get _base => '$baseContabilita/file/${widget.fileId}';

  @override
  void initState() {
    super.initState();
    _schede = TabController(length: 3, vsync: this);
    _file = widget.api.get(_base).then((r) => r as Map<String, dynamic>);
    _leggi();
  }

  @override
  void dispose() {
    _attesa?.cancel();
    _schede.dispose();
    _cerca.dispose();
    super.dispose();
  }

  Map<String, String> get _filtri => {
        if (_cerca.text.trim().isNotEmpty) 'q': _cerca.text.trim(),
        if (_categoria.isNotEmpty) 'categoria': _categoria,
        if (_capitolo.isNotEmpty) 'capitolo': _capitolo,
        if (_dal != null) 'dal': isoData(_dal!),
        if (_al != null) 'al': isoData(_al!),
        if (_sicurezza) 'sicurezza': '1',
      };

  Future<void> _leggi() async {
    final filtri = _filtri, pagina = _pagina;
    try {
      final r = await widget.api.get('$_base/voci', query: {...filtri, 'pagina': '$pagina'}) as Map<String, dynamic>;
      if (mounted && pagina == _pagina && filtri.toString() == _filtri.toString()) {
        setState(() {
          _voci = r;
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    }
  }

  void _filtra(VoidCallback f) {
    setState(() {
      f();
      _pagina = 1;
    });
    _leggi();
  }

  Future<void> _esporta(String formato) async {
    try {
      await salvaFile(widget.api, '$_base/esporta', 'voci.$formato', query: {..._filtri, 'formato': formato});
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _modifica(Map<String, dynamic> f) async {
    final titolo = TextEditingController(text: '${f['titolo'] ?? ''}'), note = TextEditingController(text: '${f['note'] ?? ''}');
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => LiberaAllaFine(
        [titolo, note],
        child: AlertDialog(
          title: const Text('Titolo e note'),
          content: Column(mainAxisSize: MainAxisSize.min, children: [
            TextField(controller: titolo, decoration: const InputDecoration(labelText: 'Titolo')),
            TextField(controller: note, decoration: const InputDecoration(labelText: 'Note'), maxLines: 3),
          ]),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
            FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Salva')),
          ],
        ),
      ),
    );
    if (ok != true || !mounted) return;
    final t = titolo.text.trim(), n = note.text.trim();
    try {
      final r = await widget.api.put(_base, {'titolo': t.isEmpty ? null : t, 'note': n.isEmpty ? null : n}) as Map<String, dynamic>;
      if (mounted) {
        setState(() {
          f.addAll(r);
          _cambiato = true;
        });
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => PopScope<bool>(
        canPop: !_cambiato,
        onPopInvokedWithResult: (fatto, _) {
          if (!fatto) {
            _cambiato = false;
            Navigator.pop(context, true);
          }
        },
        child: FutureBuilder<Map<String, dynamic>>(
          future: _file,
          builder: (context, snap) {
            final f = snap.data;
            return FinestraLavori(
              titolo: f == null ? 'File XPWE' : '${f['titolo'] ?? f['nome_file']}',
              larghezza: 1100,
              corpo: snap.hasError
                  ? Center(child: Text('${snap.error}'))
                  : f == null
                      ? const Center(child: CircularProgressIndicator())
                      : Column(children: [
                          TabBar(controller: _schede, tabs: const [Tab(text: 'Riepilogo'), Tab(text: 'Voci'), Tab(text: 'Controlli')]),
                          Expanded(child: TabBarView(controller: _schede, children: [_riepilogo(f), _elencoVoci(f), _controlli(f)])),
                        ]),
            );
          },
        ),
      );

  Widget _controlli(Map<String, dynamic> f) => ListView(padding: const EdgeInsets.all(16), children: [ElencoAvvisi(elencoDi(f['avvisi']), visibili: 40)]);

  Widget _riepilogo(Map<String, dynamic> f) {
    final r = (f['riepilogo'] as Map).cast<String, dynamic>();
    final testi = Theme.of(context).textTheme;
    Widget gruppi(String titolo, List<Map<String, dynamic>> g, ValueChanged<String> apri) => g.length < 2 && (g.isEmpty || g.first['nome'] == '')
        ? const SizedBox.shrink()
        : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Padding(padding: const EdgeInsets.only(top: 20), child: Text(titolo, style: testi.titleMedium)),
            for (final x in g)
              ListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                title: Text(x['nome'] == '' ? 'Senza gruppo' : '${x['nome']}'),
                subtitle: Text('${x['voci']} voci${x['percentuale'] == null ? '' : ' · ${euro(x['percentuale'])}%'}'),
                trailing: Text('${euro(x['importo'])} €'),
                onTap: x['nome'] == '' ? null : () => apri('${x['nome']}'),
              ),
          ]);
    return ListView(padding: const EdgeInsets.all(16), children: [
      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(child: Text('${euro(r['totale'])} €', style: testi.headlineSmall)),
        AzioneModifica(child: IconButton(icon: const Icon(Icons.edit_outlined), tooltip: 'Titolo e note', onPressed: () => _modifica(f))),
      ]),
      Text('Totale lordo delle ${r['numero_voci']} voci'),
      Align(
        alignment: Alignment.centerLeft,
        child: MenuControlli(
          api: widget.api,
          computo: (oggetto: 'file', id: widget.fileId, titolo: '${f['titolo'] ?? f['nome_file']}', contratto: f['contratto_id'] as int?),
          cambiato: () => setState(() => _cambiato = true),
        ),
      ),
      if ('${f['note'] ?? ''}'.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8), child: Text('${f['note']}')),
      const SizedBox(height: 12),
      RigheImporti([
        (
          nome: 'Manodopera',
          come: r['manodopera'] == null
              ? 'Il file non ha le incidenze'
              : '${euro(r['manodopera_media'])}% del totale${(r['senza_manodopera'] ?? 0) > 0 ? ', ${r['senza_manodopera']} articoli senza incidenza' : ''}',
          valore: euro(r['manodopera']),
          forte: false,
        ),
        (nome: 'Sicurezza', come: 'Voci segnate nel file e incidenze nei prezzi, da confermare nel SAL', valore: euro(r['sicurezza']), forte: false),
      ]),
      gruppi('Per categoria', elencoDi(r['categorie']), (n) {
        _filtra(() => _categoria = n);
        _schede.animateTo(1);
      }),
      gruppi('Per capitolo', elencoDi(r['capitoli']), (n) {
        _filtra(() => _capitolo = n);
        _schede.animateTo(1);
      }),
      Padding(padding: const EdgeInsets.only(top: 20), child: Text('Voci più pesanti', style: testi.titleMedium)),
      for (final v in elencoDi(r['pesanti']))
        ListTile(
          dense: true,
          contentPadding: EdgeInsets.zero,
          title: Text('${v['codice']} – ${v['descrizione']}', maxLines: 2, overflow: TextOverflow.ellipsis),
          subtitle: Text('${euro(v['quantita'])} ${v['um']}${v['percentuale'] == null ? '' : ' · ${euro(v['percentuale'])}%'}'),
          trailing: Text('${euro(v['importo'])} €'),
        ),
    ]);
  }

  Widget _elencoVoci(Map<String, dynamic> f) {
    final r = (f['riepilogo'] as Map).cast<String, dynamic>();
    final categorie = {'': 'Tutte', for (final c in elencoDi(r['categorie'])) if (c['nome'] != '') '${c['nome']}': '${c['nome']}'};
    final capitoli = {'': 'Tutti', for (final c in elencoDi(r['capitoli'])) if (c['nome'] != '') '${c['nome']}': '${c['nome']}'};
    final voci = elencoDi(_voci?['voci']);
    final totale = (_voci?['totale_voci'] ?? 0) as int, perPagina = (_voci?['per_pagina'] ?? 100) as int;
    final pagine = (totale / perPagina).ceil();
    return ListView(padding: const EdgeInsets.all(16), children: [
      Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        SizedBox(
          width: 260,
          child: TextField(
            controller: _cerca,
            decoration: const InputDecoration(labelText: 'Cerca', hintText: 'Codice o descrizione', prefixIcon: Icon(Icons.search), isDense: true),
            onChanged: (_) {
              _attesa?.cancel();
              _attesa = Timer(const Duration(milliseconds: 350), () => mounted ? _filtra(() {}) : null);
            },
          ),
        ),
        if (categorie.length > 1) Tendina<String>('Categoria', _categoria, categorie, (v) => _filtra(() => _categoria = v ?? '')),
        if (capitoli.length > 1) Tendina<String>('Capitolo', _capitolo, capitoli, (v) => _filtra(() => _capitolo = v ?? '')),
        CasellaData('Dal', _dal, (d) => _filtra(() => _dal = d), larghezza: 170),
        CasellaData('Al', _al, (d) => _filtra(() => _al = d), larghezza: 170),
        FilterChip(label: const Text('Solo sicurezza'), selected: _sicurezza, onSelected: (v) => _filtra(() => _sicurezza = v)),
        AzioneModifica(
          child: PopupMenuButton<String>(
            tooltip: 'Esporta le voci filtrate',
            onSelected: _esporta,
            itemBuilder: (_) => const [
              PopupMenuItem(value: 'xpwe', child: Text('XPWE per PriMus')),
              PopupMenuItem(value: 'xlsx', child: Text('Excel')),
              PopupMenuItem(value: 'csv', child: Text('CSV')),
            ],
            child: const Padding(
              padding: EdgeInsets.all(8),
              child: Row(mainAxisSize: MainAxisSize.min, children: [Icon(Icons.download_outlined), SizedBox(width: 8), Text('Esporta')]),
            ),
          ),
        ),
        ScaricaTabella.mappe(
          titolo: 'Voci del file',
          elenco: voci,
          totale: totale,
          tutte: () => ScaricaTabella.tutteLePagine(totale, massimo: 50000, (lette) async =>
              (await widget.api.get('$_base/voci', query: {..._filtri, 'pagina': '${lette ~/ perPagina + 1}'}) as Map)['voci'] as List),
          colonne: {
            'N.': 'numero', 'Codice': 'codice', 'Descrizione': 'descrizione', 'Categoria': 'categoria', 'Data': 'data', 'U.M.': 'um',
            'Quantità': (v) => numero(v['quantita']), 'Prezzo €': (v) => numero(v['prezzo']), 'Importo €': (v) => numero(v['importo']),
          },
        ),
      ]),
      const SizedBox(height: 12),
      if (_errore != null) Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
      if (_voci != null) Text('$totale voci, ${euro(_voci!['importo'])} € lordi', style: const TextStyle(fontWeight: FontWeight.w600)),
      for (final v in voci) _Voce(key: ValueKey(v['numero']), api: widget.api, base: _base, voce: v),
      if (pagine > 1)
        Row(mainAxisAlignment: MainAxisAlignment.center, children: [
          IconButton(icon: const Icon(Icons.chevron_left), tooltip: 'Pagina precedente', onPressed: _pagina > 1 ? () => _vai(_pagina - 1) : null),
          Text('Pagina $_pagina di $pagine'),
          IconButton(icon: const Icon(Icons.chevron_right), tooltip: 'Pagina seguente', onPressed: _pagina < pagine ? () => _vai(_pagina + 1) : null),
        ]),
    ]);
  }

  void _vai(int pagina) {
    setState(() => _pagina = pagina);
    _leggi();
  }
}

/// Una voce; aprendola si leggono le misure.
class _Voce extends StatefulWidget {
  const _Voce({super.key, required this.api, required this.base, required this.voce});

  final ApiClient api;
  final String base;
  final Map<String, dynamic> voce;

  @override
  State<_Voce> createState() => _VoceState();
}

class _VoceState extends State<_Voce> {
  Map<String, dynamic>? _misure;
  String? _errore;

  Future<void> _leggi() async {
    if (_misure != null) return;
    try {
      final r = await widget.api.get('${widget.base}/voci/${widget.voce['numero']}') as Map<String, dynamic>;
      if (mounted) setState(() => _misure = r);
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final v = widget.voce, m = _misure;
    final avvisi = (v['avvisi'] as List?) ?? const [];
    final piccolo = Theme.of(context).textTheme.bodySmall;
    return ExpansionTile(
      tilePadding: EdgeInsets.zero,
      childrenPadding: const EdgeInsets.fromLTRB(8, 0, 8, 12),
      expandedCrossAxisAlignment: CrossAxisAlignment.start,
      onExpansionChanged: (aperta) => aperta ? _leggi() : null,
      leading: avvisi.isEmpty
          ? SizedBox(width: 36, child: Text('${v['numero']}'))
          : SizedBox(width: 36, child: Icon(Icons.warning_amber_outlined, color: Colors.orange.shade800, semanticLabel: 'Con segnalazioni')),
      title: Text('${v['codice'] ?? '–'} – ${v['descrizione']}', maxLines: 2, overflow: TextOverflow.ellipsis),
      subtitle: Text([
        if (avvisi.isNotEmpty) 'n. ${v['numero']}',
        '${euro(v['quantita'])} ${v['um'] ?? ''} × ${euro(v['prezzo'])}',
        '${euro(v['importo'])} €',
        if (v['data'] != null) giorno(v['data']),
        if (v['sicurezza'] == true) 'sicurezza',
      ].join(' · ')),
      children: [
        Text('${v['descrizione']}'),
        if ('${v['categoria'] ?? ''}'.isNotEmpty) Text('Categoria: ${v['categoria']}', style: piccolo),
        for (final a in avvisi) Text('$a', style: TextStyle(color: Theme.of(context).colorScheme.error)),
        const SizedBox(height: 8),
        if (_errore != null) Text(_errore!),
        if (m == null && _errore == null) const LinearProgressIndicator(),
        if (m != null) ...[
          if ('${m['capitolo']}'.isNotEmpty) Text('Capitolo: ${m['capitolo']}', style: piccolo),
          if (m['manodopera'] != null) Text('Manodopera ${euro(m['manodopera'])}% del prezzo', style: piccolo),
          ScaricaTabella.mappe(titolo: 'Misure della voce ${v['numero']}', elenco: elencoDi(m['misure']), colonne: {
            'Misura': 'descrizione', 'Parti': (r) => numero(r['parti']), 'Lunghezza': (r) => numero(r['lunghezza']), 'Larghezza': (r) => numero(r['larghezza']),
            'Altezza o peso': (r) => numero(r['altezza']), 'Quantità': (r) => numero(r['quantita']),
          }),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: TabellaLettura(DataTable(
              columnSpacing: 16,
              headingRowHeight: 32,
              dataRowMinHeight: 28,
              dataRowMaxHeight: 56,
              columns: const [
                DataColumn(label: Text('Misura')),
                DataColumn(label: Text('Parti')),
                DataColumn(label: Text('Lungh.')),
                DataColumn(label: Text('Largh.')),
                DataColumn(label: Text('Alt./peso')),
                DataColumn(label: Text('Quantità'), numeric: true),
              ],
              rows: [
                for (final r in elencoDi(m['misure']))
                  DataRow(cells: [
                    DataCell(ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 260),
                      child: Text([
                        '${r['descrizione']}',
                        if (r['vedi_voce'] != null) '(vedi voce ${r['vedi_voce']})',
                        if (r['parziale'] == true) '(parziale, non si somma)',
                      ].join(' '), maxLines: 2, overflow: TextOverflow.ellipsis),
                    )),
                    for (final k in ['parti', 'lunghezza', 'larghezza', 'altezza']) DataCell(Text(perCasella(r[k]))),
                    DataCell(Text(r['quantita'] == null ? '' : euro(r['quantita']))),
                  ]),
              ],
            )),
          ),
          Text('Somma delle misure: ${euro(m['somma_misure'])} ${v['um'] ?? ''}'),
        ],
      ],
    );
  }
}
