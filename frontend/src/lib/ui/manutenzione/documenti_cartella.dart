import 'package:flutter/material.dart';

import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comune_manutenzione.dart';
import 'con_schede.dart' show ConSchede;

/// Sotto-scheda «Documenti» di una funzione (23/12/2026): PDF e planimetrie (DWG) che stanno già nella cartella della
/// materia di ogni ambito (common/manutenzione/archivio.py CARTELLE). Le sedi si riconoscono dal codice scritto
/// nei nomi; una sede può avere più cartelle e file sparsi. In fondo le cartelle senza una sede.
/// Sola lettura: per caricare o collegare un file si apre la riga del registro.
class DocumentiCartella extends StatefulWidget {
  const DocumentiCartella({super.key, required this.materia});

  /// Chiave della materia (es. "quadri", "antincendio").
  final String materia;

  @override
  State<DocumentiCartella> createState() => _DocumentiCartellaState();
}

class _DocumentiCartellaState extends State<DocumentiCartella> {
  late Future<Map<String, dynamic>> _sedi = _leggi();
  final _cerca = TextEditingController();
  Map<String, dynamic>? _sede; // sede con più cartelle o file sparsi: prima l'elenco, poi la cartella
  Map<String, dynamic>? _aperta; // riga (con ambito_id) della cartella aperta
  String _radice = '', _cartella = '';
  Future<Map<String, dynamic>>? _voci;

  String get _via => '$percorsoManutenzione/archivio/${widget.materia}';

  Future<Map<String, dynamic>> _leggi({bool aggiorna = false}) async =>
      await apiDi(context).get(_via, query: {if (aggiorna) 'aggiorna': '1'}) as Map<String, dynamic>;

  @override
  void dispose() {
    _cerca.dispose();
    super.dispose();
  }

  void _scegli(Map<String, dynamic> r) {
    final cartelle = _lista(r, 'cartelle');
    if (cartelle.length == 1 && _lista(r, 'file').isEmpty) return _vai(r, '${cartelle.first}', dalla: true);
    setState(() {
      _sede = r;
      _cerca.clear();
    });
  }

  void _vai(Map<String, dynamic> riga, String cartella, {bool dalla = false}) => setState(() {
        _aperta = riga;
        if (dalla) _radice = cartella;
        _cartella = cartella;
        _cerca.clear();
        _voci = () async {
          return await apiDi(context).get('$_via/sfoglia', query: {'ambito_id': '${riga['ambito_id']}', 'cartella': cartella}) as Map<String, dynamic>;
        }();
      });

  void _su() {
    if (_aperta != null && _cartella != _radice) return _vai(_aperta!, _cartella.substring(0, _cartella.lastIndexOf('/')));
    setState(() {
      if (_aperta == null) _sede = null;
      _aperta = null;
      _voci = null;
      _cerca.clear();
    });
  }

  static List<dynamic> _lista(Map<String, dynamic> r, String k) => (r[k] as List?) ?? const [];

  bool _trova(String testo) => _cerca.text.trim().toLowerCase().split(RegExp(r'\s+')).every(testo.toLowerCase().contains);

  static String _testoSede(Map<String, dynamic> r) =>
      '${r['codice'] ?? ''} ${r['denominazione'] ?? ''} ${r['ambito']} ${r['cartella'] ?? ''} ${_lista(r, 'cartelle').join(' ')}';

  Future<List<List<Object?>>> _righe() async {
    if (_aperta != null) {
      return [
        for (final f in ((await _voci!)['file'] as List).cast<Map<String, dynamic>>())
          if (_trova('${f['nome']}')) [_aperta!['ambito'], f['percorso'], f['nome'], f['data'], f['byte']],
      ];
    }
    final sedi = _sede != null ? [_sede!] : ((await _sedi)['righe'] as List).cast<Map<String, dynamic>>();
    return [
      for (final r in sedi)
        if (_sede != null || _trova(_testoSede(r))) ...[
          for (final c in _lista(r, 'cartelle')) [r['ambito'], r['codice'], r['denominazione'], 'cartella', c],
          for (final f in _lista(r, 'file')) [r['ambito'], r['codice'], r['denominazione'], 'file', (f as Map)['percorso']],
        ],
    ];
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
          child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
            if (_aperta != null || _sede != null)
              IconButton(key: const ValueKey('cartella-su'), tooltip: 'Torna indietro', onPressed: _su, icon: const Icon(Icons.arrow_upward)),
            SizedBox(
              width: 260,
              child: TextField(
                controller: _cerca,
                decoration: InputDecoration(
                    prefixIcon: const Icon(Icons.search, size: 20),
                    hintText: _aperta == null && _sede == null ? 'Cerca una sede' : 'Cerca una cartella o un file',
                    isDense: true),
                onChanged: (_) => setState(() {}),
              ),
            ),
            IconButton(
              tooltip: 'Rileggi le cartelle',
              onPressed: () => _aperta != null
                  ? _vai(_aperta!, _cartella)
                  : setState(() {
                      _sede = null;
                      _sedi = _leggi(aggiorna: true);
                    }),
              icon: const Icon(Icons.refresh),
            ),
            // le cartelle delle sedi, o i file della cartella aperta (con il filtro della ricerca)
            ScaricaTabella(
              titolo: 'Documenti ${widget.materia}',
              intestazioni: _aperta == null
                  ? const ['Ambito', 'Codice sede', 'Sede', 'Che cosa', 'Percorso']
                  : const ['Ambito', 'Percorso', 'Nome', 'Data', 'Byte'],
              righe: _righe,
            ),
            if (_aperta != null)
              Text('${_aperta!['ambito']} › ${_cartella.replaceAll('/', ' › ')}')
            else if (_sede != null)
              Text('${_sede!['codice']} – ${_sede!['denominazione']}'),
          ]),
        ),
        Expanded(child: _aperta != null ? _contenuto() : _sede != null ? _dellaSede(_sede!) : _elencoSedi()),
      ]);

  static String _quanti(int n, String uno, String tanti) => n == 1 ? '1 $uno' : '$n $tanti';

  Widget _elencoSedi() => Caricamento<Map<String, dynamic>>(
        future: _sedi,
        riprova: () => setState(() => _sedi = _leggi()),
        builder: (context, d) {
          final tema = Theme.of(context);
          List<Map<String, dynamic>> elenco(String k) => [
                for (final r in _lista(d, k).cast<Map<String, dynamic>>())
                  if (_trova(_testoSede(r))) r,
              ];
          final (sedi, altre, avvisi) = (elenco('righe'), elenco('altre'), _lista(d, 'avvisi').cast<String>());
          final voci = <Widget Function()>[
            if (sedi.isEmpty) () => ListTile(dense: true, title: Text('Nessuna sede riconosciuta in «${d['cartella']}»')),
            for (final r in sedi)
              () {
                final (cartelle, file) = (_lista(r, 'cartelle'), _lista(r, 'file'));
                return ListTile(
                  key: ValueKey('sede-${r['ambito_id']}-${r['codice']}'),
                  dense: true,
                  leading: const Icon(Icons.apartment_outlined),
                  title: Text('${r['codice']} – ${r['denominazione']}'),
                  subtitle: Text([
                    '${r['ambito']}',
                    if (cartelle.length == 1) '${cartelle.first}' else if (cartelle.isNotEmpty) _quanti(cartelle.length, 'cartella', 'cartelle'),
                    if (file.isNotEmpty) _quanti(file.length, 'file sparso', 'file sparsi'),
                  ].join(' · ')),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => _scegli(r),
                );
              },
            if (altre.isNotEmpty) () => ListTile(dense: true, title: Text('Altre cartelle, senza una sede', style: tema.textTheme.titleSmall)),
            for (final r in altre)
              () => ListTile(
                    key: ValueKey('altra-${r['ambito_id']}-${r['cartella']}'),
                    dense: true,
                    leading: const Icon(Icons.folder_outlined),
                    title: Text('${r['cartella']}'),
                    subtitle: Text('${r['ambito']}'),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => _vai(r, '${r['cartella']}', dalla: true),
                  ),
            for (final a in avvisi)
              () => ListTile(dense: true, leading: Icon(Icons.folder_off_outlined, color: tema.colorScheme.error), title: Text(a)),
          ];
          return ListView.builder(itemCount: voci.length, itemBuilder: (_, i) => voci[i]());
        },
      );

  /// Una sede con più cartelle, o con file fuori dalle sue cartelle.
  Widget _dellaSede(Map<String, dynamic> r) => ListView(children: [
        for (final c in _lista(r, 'cartelle'))
          if (_trova('$c'))
            ListTile(
              dense: true,
              leading: const Icon(Icons.folder_outlined),
              title: Text('$c'.replaceAll('/', ' › ')),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => _vai(r, '$c', dalla: true),
            ),
        for (final f in _lista(r, 'file').cast<Map<String, dynamic>>())
          if (_trova('${f['percorso']}')) _file(f, r, dove: '${f['percorso']}'.split('/').reversed.skip(1).toList().reversed.join(' › ')),
      ]);

  Widget _contenuto() => Caricamento<Map<String, dynamic>>(
        future: _voci!,
        riprova: () => _vai(_aperta!, _cartella),
        builder: (context, d) {
          List<Map<String, dynamic>> elenco(String k) => [
                for (final v in (d[k] as List).cast<Map<String, dynamic>>())
                  if (_trova('${v['nome']}')) v,
              ];
          final (cartelle, file) = (elenco('cartelle'), elenco('file'));
          final altri = (d['altri'] as num?)?.toInt() ?? 0;
          if (cartelle.isEmpty && file.isEmpty) return const Center(child: Text('Niente da mostrare in questa cartella'));
          return ListView(children: [
            for (final c in cartelle)
              ListTile(
                dense: true,
                leading: const Icon(Icons.folder_outlined),
                title: Text('${c['nome']}'),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => _vai(_aperta!, '${c['percorso']}'),
              ),
            for (final f in file) _file(f, _aperta!),
            if (altri > 0) ListTile(dense: true, title: Text('Altre $altri voci non mostrate')),
          ]);
        },
      );

  Widget _file(Map<String, dynamic> f, Map<String, dynamic> riga, {String? dove}) {
    final nome = '${f['nome']}';
    final est = nome.contains('.') ? nome.split('.').last.toLowerCase() : '';
    final siApre = const {'pdf', 'png', 'jpg', 'jpeg'}.contains(est);
    void apri() => salvaFile(apiDi(context), '$_via/file', nome,
        query: {'ambito_id': '${riga['ambito_id']}', 'percorso': '${f['percorso']}', if (siApre) 'in_linea': '1'});
    return ListTile(
      key: ValueKey('file-$nome'),
      dense: true,
      leading: Icon(switch (est) { 'pdf' => Icons.picture_as_pdf_outlined, 'dwg' || 'dxf' => Icons.architecture, _ => Icons.description_outlined }),
      title: Text(nome),
      subtitle: Text([?dove, formatData(f['data']), dimensione(f['byte'])].join(' · ')),
      trailing: AzioneModifica(
        child: IconButton(
            tooltip: siApre ? 'Apri' : 'Scarica', onPressed: apri, icon: Icon(siApre ? Icons.open_in_new : Icons.download_outlined)),
      ),
    );
  }
}

/// La voce «Documenti» da aggiungere alle sotto-schede di una funzione.
(Scheda, Widget Function(List<Scheda>, TabController)) schedaDocumenti(String materia) => (
      const Scheda.testo('Documenti', suggerimento: 'PDF e planimetrie nella cartella dell\'ambito, sede per sede'),
      (schede, c) => ConSchede(schede: schede, controller: c, child: DocumentiCartella(materia: materia)),
    );
