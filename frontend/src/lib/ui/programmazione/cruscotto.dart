import 'package:flutter/material.dart';

import '../../stato/percorso.dart';
import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../energia/sottoschede.dart' show numeroItaliano;
import '../permessi.dart';
import '../scarica_tabella.dart';
import '../trasparenza/browser.dart' show scaricaBytes;

const percorsoCruscotto = '/api/v1/cruscotto';

const _livelli = ['rosso', 'giallo', 'non_valutabile', 'verde'];
const _nomi = {'rosso': 'Rosso', 'giallo': 'Giallo', 'non_valutabile': 'Non valutabile', 'verde': 'Verde'};
const _aree = {'tempi': 'Tempi', 'costi': 'Costi', 'documenti': 'Documenti'};
const _filtri = {'ambito': 'Ambito', 'sede': 'Sede', 'rup': 'RUP', 'finanziamento': 'Finanziamento', 'categoria': 'Categoria', 'stato': 'Fase'};

/// Colore e icona di un semaforo: l'icona cambia con il livello, il colore da solo non basta.
(Color, IconData) _segno(BuildContext context, String livello) => switch (livello) {
      'rosso' => (Theme.of(context).colorScheme.error, Icons.error),
      'giallo' => (Colors.orange.shade800, Icons.warning_amber),
      'verde' => (Colors.green.shade700, Icons.check_circle),
      _ => (Theme.of(context).colorScheme.outline, Icons.help_outline),
    };

/// Programmazione → Cruscotto (31/12/2026, progettazione/aura_cruscotto.md): importi, semafori di tempi, costi e documenti e l'elenco dei contratti,
/// i peggiori per primi. Le cifre sono quelle di Contabilità → Riepilogo.
class CruscottoPagina extends StatefulWidget {
  const CruscottoPagina({super.key});

  @override
  State<CruscottoPagina> createState() => _CruscottoPaginaState();
}

class _CruscottoPaginaState extends State<CruscottoPagina> {
  final Map<String, String> _scelte = {};
  final _cerca = TextEditingController();
  bool _chiusi = false, _preparo = false;
  int _pagina = 1;
  late Future<Map<String, dynamic>> _dati = _leggi();

  @override
  void dispose() {
    _cerca.dispose();
    super.dispose();
  }

  Map<String, String> _query() => {..._scelte, if (_chiusi) 'chiusi': '1', if (_cerca.text.trim().isNotEmpty) 'q': _cerca.text.trim()};

  Future<Map<String, dynamic>> _leggi({bool aggiorna = false}) => apiDi(context)
      .get(percorsoCruscotto, query: {..._query(), 'pagina': '$_pagina', if (aggiorna) 'aggiorna': '1'}).then((r) => r as Map<String, dynamic>);

  void _ricarica({bool aggiorna = false}) => setState(() {
        _dati = _leggi(aggiorna: aggiorna);
      });

  void _cambia(VoidCallback cosa) {
    cosa();
    _pagina = 1;
    _ricarica();
  }

  void _scegli(String filtro, String? valore) => _cambia(() => valore == null ? _scelte.remove(filtro) : _scelte[filtro] = valore);

  Future<void> _riunione() async {
    setState(() => _preparo = true);
    try {
      scaricaBytes(await apiDi(context).getBytes('$percorsoCruscotto/riunione', query: {..._query(), 'formato': 'pdf'}), 'cruscotto_contratti.pdf');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _preparo = false);
    }
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _ricarica,
        builder: (context, d) {
          final i = d['indicatori'] as Map<String, dynamic>;
          final righe = (d['contratti'] as List).cast<Map<String, dynamic>>();
          final nonLetti = (d['non_letti'] as List? ?? const []).join(', ');
          return ListView(padding: const EdgeInsets.all(12), children: [
            _comandi(d),
            const SizedBox(height: 12),
            Wrap(spacing: 12, runSpacing: 12, children: [
              _numero('Importo totale', '${numeroItaliano(numero(i['importo']))} €',
                  '${i['contratti']} contratti${(i['senza_importo'] as int? ?? 0) > 0 ? ', ${i['senza_importo']} senza importo' : ''}'),
              _numero('Contabilizzato', '${numeroItaliano(numero(i['contabilizzato']))} €', _parte(i['contabilizzato'], i['importo'])),
              _numero('Pagato', '${numeroItaliano(numero(i['pagato']))} €', _parte(i['pagato'], i['importo'])),
              _numero('In ritardo', '${i['in_ritardo']}', 'fine passata, senza ultimazione', allarme: (i['in_ritardo'] as int) > 0),
            ]),
            const SizedBox(height: 12),
            for (final a in _aree.entries) _barra(a.key, a.value, (i['semafori'] as Map)[a.key] as Map<String, dynamic>),
            if (nonLetti.isNotEmpty) Text('Non letti questa volta: $nonLetti.', style: TextStyle(color: Theme.of(context).colorScheme.error)),
            const SizedBox(height: 8),
            if (righe.isEmpty) const Padding(padding: EdgeInsets.all(24), child: Text('Nessun contratto con questi filtri.', textAlign: TextAlign.center)) else _tabella(righe),
            if ((d['totale'] as int) > (d['per_pagina'] as int)) _pagine(d),
          ]);
        },
      );

  static String _parte(Object? x, Object? tutto) {
    final a = numero(x), b = numero(tutto);
    return a == null || b == null || b == 0 ? 'importi IVA esclusa' : '${(a * 100 / b).round()}% dell\'importo';
  }

  Widget _numero(String titolo, String valore, String nota, {bool allarme = false}) {
    final t = Theme.of(context);
    return SizedBox(
      width: 240,
      child: Card(
        margin: EdgeInsets.zero,
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(titolo, style: t.textTheme.bodySmall),
            FittedBox(child: Text(valore, style: t.textTheme.headlineSmall?.copyWith(color: allarme ? t.colorScheme.error : null))),
            Text(nota, style: t.textTheme.bodySmall),
          ]),
        ),
      ),
    );
  }

  /// Una riga per semaforo: quanti contratti in ogni livello. Un clic su un livello filtra l'elenco.
  Widget _barra(String area, String nome, Map<String, dynamic> conti) => Padding(
        padding: const EdgeInsets.only(bottom: 6),
        child: Wrap(spacing: 6, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          SizedBox(width: 84, child: Text(nome)),
          for (final x in _livelli)
            FilterChip(
              key: ValueKey('$area-$x'),
              showCheckmark: false,
              avatar: Icon(_segno(context, x).$2, size: 18, color: _segno(context, x).$1),
              label: Text('${_nomi[x]} ${conti[x]}'),
              selected: _scelte['semaforo'] == '$area:$x',
              onSelected: (v) => _scegli('semaforo', v ? '$area:$x' : null),
            ),
        ]),
      );

  Widget _comandi(Map<String, dynamic> d) {
    final filtri = d['filtri'] as Map<String, dynamic>;
    return Wrap(spacing: 10, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
      for (final f in _filtri.entries)
        if ((filtri[f.key] as List? ?? const []).isNotEmpty)
          ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 260),
            child: DropdownButton<String?>(
              key: ValueKey('filtro-${f.key}'),
              isExpanded: MediaQuery.sizeOf(context).width < 600,
              value: (filtri[f.key] as List).any((v) => v['valore'] == _scelte[f.key]) ? _scelte[f.key] : null,
              hint: Text(f.value),
              items: [
                DropdownMenuItem(value: null, child: Text('${f.value}: tutti')),
                for (final v in filtri[f.key] as List)
                  DropdownMenuItem(value: v['valore'] as String, child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 210), child: Text('${v['nome']}', overflow: TextOverflow.ellipsis))),
              ],
              onChanged: (v) => _scegli(f.key, v),
            ),
          ),
      SizedBox(
        width: 200,
        child: TextField(
          controller: _cerca,
          decoration: const InputDecoration(isDense: true, hintText: 'Cerca', prefixIcon: Icon(Icons.search, size: 20)),
          onSubmitted: (_) => _cambia(() {}),
        ),
      ),
      FilterChip(label: const Text('Anche i chiusi'), selected: _chiusi, onSelected: (v) => _cambia(() => _chiusi = v)),
      if (_scelte.isNotEmpty || _cerca.text.isNotEmpty)
        TextButton(
          onPressed: () => _cambia(() {
            _scelte.clear();
            _cerca.clear();
          }),
          child: const Text('Togli i filtri'),
        ),
      AzioneModifica(
        child: OutlinedButton.icon(
          key: const ValueKey('pagina-riunione'),
          icon: const Icon(Icons.picture_as_pdf_outlined),
          label: const Text('Pagina per la riunione'),
          onPressed: _preparo ? null : consentito(context, _riunione),
        ),
      ),
      ScaricaTabella.server(titolo: 'Cruscotto contratti', percorso: '$percorsoCruscotto/esporta', query: _query),
      IconButton(tooltip: 'Rileggi adesso', icon: const Icon(Icons.refresh), onPressed: () => _ricarica(aggiorna: true)),
      if (d['amministratore'] == true)
        IconButton(
          key: const ValueKey('soglie'),
          tooltip: 'Soglie dei semafori',
          icon: const Icon(Icons.settings_outlined),
          onPressed: () async {
            if (await showDialog<bool>(context: context, builder: (_) => const _FinestraSoglie()) == true && mounted) _ricarica();
          },
        ),
    ]);
  }

  Widget _semaforo(Map<String, dynamic> s) {
    final (colore, icona) = _segno(context, '${s['livello']}');
    return Row(mainAxisSize: MainAxisSize.min, children: [
      Icon(icona, size: 18, color: colore, semanticLabel: _nomi[s['livello']]),
      const SizedBox(width: 6),
      ConstrainedBox(constraints: const BoxConstraints(maxWidth: 210), child: Text('${s['motivo']}', maxLines: 3, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 12))),
    ]);
  }

  Widget _tabella(List<Map<String, dynamic>> righe) => LayoutBuilder(
        builder: (context, spazio) => SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: ConstrainedBox(
            constraints: BoxConstraints(minWidth: spazio.maxWidth),
            child: TabellaLettura(DataTable(
              headingRowHeight: 40,
              dataRowMinHeight: 40,
              dataRowMaxHeight: double.infinity,
              columnSpacing: 18,
              columns: [
                const DataColumn(label: Text('Contratto')),
                const DataColumn(label: Text('Titolo')),
                for (final a in _aree.values) DataColumn(label: Text(a)),
                const DataColumn(label: Text('Importo'), numeric: true),
                const DataColumn(label: Text('Contabilizzato'), numeric: true),
                const DataColumn(label: Text('Pagato'), numeric: true),
                const DataColumn(label: Text('RUP')),
                const DataColumn(label: Text('Sede')),
                const DataColumn(label: Text('Fine')),
              ],
              rows: [
                for (final r in righe)
                  DataRow(cells: [
                    DataCell(r['percorso'] == null
                        ? Text('${r['codice'] ?? '–'}')
                        : TextButton(
                            key: ValueKey('apri-${r['id']}'),
                            onPressed: () => PercorsoAura.istanza.vai(Arrivo.leggi('${r['percorso']}')!),
                            child: Text('${r['codice'] ?? 'Apri'}'),
                          )),
                    DataCell(ConstrainedBox(constraints: const BoxConstraints(maxWidth: 260), child: Text('${r['titolo'] ?? ''}', maxLines: 2, overflow: TextOverflow.ellipsis))),
                    for (final a in _aree.keys) DataCell(Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: _semaforo((r['semafori'] as Map)[a] as Map<String, dynamic>))),
                    for (final k in const ['aggiornato', 'contabilizzato', 'pagato'])
                      DataCell(Text((r['avanzamento'] as Map)[k] == null ? '–' : numeroItaliano(numero((r['avanzamento'] as Map)[k])))),
                    DataCell(Text('${r['rup'] ?? '–'}')),
                    DataCell(ConstrainedBox(constraints: const BoxConstraints(maxWidth: 200), child: Text((r['sedi'] as List).join(', '), maxLines: 2, overflow: TextOverflow.ellipsis))),
                    DataCell(Text(r['fine'] == null ? '–' : formatData(r['fine']))),
                  ]),
              ],
            )),
          ),
        ),
      );

  Widget _pagine(Map<String, dynamic> d) {
    final ultima = ((d['totale'] as int) / (d['per_pagina'] as int)).ceil();
    void vai(int p) {
      _pagina = p;
      _ricarica();
    }

    return Row(mainAxisAlignment: MainAxisAlignment.center, children: [
      IconButton(tooltip: 'Pagina prima', icon: const Icon(Icons.chevron_left), onPressed: _pagina > 1 ? () => vai(_pagina - 1) : null),
      Text('Pagina $_pagina di $ultima (${d['totale']} contratti)'),
      IconButton(tooltip: 'Pagina dopo', icon: const Icon(Icons.chevron_right), onPressed: _pagina < ultima ? () => vai(_pagina + 1) : null),
    ]);
  }
}

/// Amministratore: le soglie dei semafori, con il loro perché.
class _FinestraSoglie extends StatefulWidget {
  const _FinestraSoglie();

  @override
  State<_FinestraSoglie> createState() => _FinestraSoglieState();
}

class _FinestraSoglieState extends State<_FinestraSoglie> {
  final _campi = <String, TextEditingController>{};
  late final _dati = apiDi(context).get('$percorsoCruscotto/soglie').then((r) => ((r as Map)['soglie'] as List).cast<Map<String, dynamic>>());
  String? _errore;
  bool _inCorso = false;

  Future<void> _salva() async {
    final valori = {for (final c in _campi.entries) c.key: int.tryParse(c.value.text.trim())};
    if (valori.isEmpty || valori.values.contains(null)) throw 'Scrivi un numero intero in ogni casella';
    await apiDi(context).put('$percorsoCruscotto/soglie', valori);
  }

  @override
  void dispose() {
    for (final c in _campi.values) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FutureBuilder(
        future: _dati,
        builder: (context, s) => AlertDialog(
          title: const Text('Soglie dei semafori'),
          content: SizedBox(
            width: 520,
            child: SingleChildScrollView(
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, spacing: 12, children: [
                if (s.hasError) Text('${s.error}'),
                if (!s.hasData && !s.hasError) const LinearProgressIndicator(),
                for (final x in s.data ?? const <Map<String, dynamic>>[])
                  TextField(
                    key: ValueKey('soglia-${x['codice']}'),
                    controller: _campi.putIfAbsent('${x['codice']}', () => TextEditingController(text: '${x['valore']}')),
                    keyboardType: TextInputType.number,
                    decoration: InputDecoration(labelText: '${x['nome']}', helperText: '${x['nota']}. Predefinito: ${x['predefinito']}', helperMaxLines: 3),
                  ),
                if (_errore != null) Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
              ]),
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
            FilledButton(
              onPressed: _inCorso
                  ? null
                  : () async {
                      if (await salvaDallaFinestra(context, _salva, (e, c) => setState(() {
                                _errore = e;
                                _inCorso = c;
                              })) &&
                          context.mounted) {
                        Navigator.pop(context, true);
                      }
                    },
              child: const Text('Salva'),
            ),
          ],
        ),
      );
}
