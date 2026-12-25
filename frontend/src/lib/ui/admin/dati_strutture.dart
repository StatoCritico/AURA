import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'strutture.dart';

/// Una riga visibile dell'albero: la struttura, i rami da disegnare e se si può espandere.
class RigaAlbero {
  const RigaAlbero(this.struttura, this.continua, {required this.haFigli});

  final Map<String, dynamic> struttura;

  /// Per ogni livello, dal primo: il ramo prosegue sotto questa riga (ha altri fratelli dopo). L'ultimo è della riga.
  final List<bool> continua;
  final bool haFigli;

  int get livello => continua.length - 1;
}

/// Le righe dell'albero da mostrare: senza i rami [chiusi]; con [cerca] solo le strutture che contengono il testo
/// (in un dato qualunque) e quelle sopra di loro, tutte aperte.
List<RigaAlbero> righeAlbero(List<Map<String, dynamic>> strutture, {Set<Object?> chiusi = const {}, String cerca = ''}) {
  final testo = cerca.trim().toLowerCase();
  var tenute = alberoStrutture(strutture);
  if (testo.isNotEmpty) {
    final perId = {for (final s in strutture) s['id']: s};
    final ids = <Object?>{};
    for (final (s, _) in tenute) {
      if (!colonneStrutture.any((c) => c.$3(s).toLowerCase().contains(testo)) && !etichettaStruttura(s).toLowerCase().contains(testo)) {
        continue;
      }
      for (Map<String, dynamic>? x = s; x != null && ids.add(x['id']); x = perId[x['padre_id']]) {}
    }
    tenute = [for (final e in tenute) if (ids.contains(e.$1['id'])) e];
  }
  final righe = <RigaAlbero>[];
  int? sotto; // livello del ramo chiuso che si sta saltando
  for (final (i, (s, livello)) in tenute.indexed) {
    if (sotto != null && livello > sotto) continue;
    sotto = null;
    bool prosegue(int l) {
      for (final (_, altro) in tenute.skip(i + 1)) {
        if (altro < l) return false;
        if (altro == l) return true;
      }
      return false;
    }

    final haFigli = i + 1 < tenute.length && tenute[i + 1].$2 > livello;
    righe.add(RigaAlbero(s, [for (var l = 0; l <= livello; l++) prosegue(l)], haFigli: haFigli));
    if (haFigli && testo.isEmpty && chiusi.contains(s['id'])) sotto = livello;
  }
  return righe;
}

String _orari(Map<String, dynamic> s) => [
      for (final o in (s['orari'] as List? ?? const []).cast<Map<String, dynamic>>())
        '${o['giorni'] ?? ''} ${o['ora_inizio'] ?? ''}-${o['ora_fine'] ?? ''}'.trim(),
    ].join('; ');

/// Colonne della tabella dopo l'albero: titolo, larghezza, testo.
final colonneStrutture = <(String, double, String Function(Map<String, dynamic>))>[
  for (final (campo, titolo, larghezza) in const [
    ('responsabile', 'Responsabile', 200.0),
    ('qualifica', 'Qualifica', 170.0),
    ('telefono', 'Telefono', 130.0),
    ('fax', 'Fax', 130.0),
    ('peo', 'E-mail', 240.0),
    ('pec', 'PEC', 260.0),
    ('sede', 'Sede', 260.0),
  ])
    (titolo, larghezza, (s) => '${s[campo] ?? ''}'),
  ('Orari al pubblico', 220, _orari),
  ('Utenti', 80, (s) => '${s['utenti'] ?? 0}'),
  ('Ordine', 80, (s) => '${s['ordine'] ?? 0}'),
  ('Attiva', 80, (s) => s['attiva'] == true ? 'Sì' : 'No'),
];

/// Amministrazione → Organizzazione → Dati strutture (23/12/2026): tutti i dati delle strutture organizzative in
/// vista. **Tabella**: la prima colonna, ferma, è l'albero con i rami; le altre scorrono. **Scheda**: l'albero intero
/// a sinistra e la struttura scelta a destra. Ha il permesso di Strutture organizzative, dove si assegnano gli utenti.
class DatiStrutturePage extends StatefulWidget {
  const DatiStrutturePage({super.key});

  @override
  State<DatiStrutturePage> createState() => _DatiStrutturePageState();
}

class _DatiStrutturePageState extends State<DatiStrutturePage> {
  static const _altezza = 40.0;

  late Future<void> _caricamento = _leggi();
  List<Map<String, dynamic>> _tutte = const [];
  Map<Object?, List<String>> _utenti = const {};
  final _chiusi = <Object?>{};
  final _cerca = TextEditingController();
  Object? _scelta;
  bool _scheda = false;

  // l'intestazione segue lo scorrimento orizzontale delle righe
  final _orizzontale = ScrollController();
  final _intestazione = ScrollController();

  @override
  void initState() {
    super.initState();
    _orizzontale.addListener(() {
      if (_intestazione.hasClients) _intestazione.jumpTo(_orizzontale.offset);
    });
  }

  @override
  void dispose() {
    _cerca.dispose();
    _orizzontale.dispose();
    _intestazione.dispose();
    super.dispose();
  }

  Future<void> _leggi() async {
    final api = apiDi(context);
    final v = await Future.wait([api.get('/api/v1/ente/strutture'), api.get('/api/v1/amministrazione/utenti')]);
    final utenti = <Object?, List<String>>{};
    for (final u in (v[1] as List).cast<Map<String, dynamic>>()) {
      if (u['struttura_id'] != null) (utenti[u['struttura_id']] ??= []).add('${u['nome_completo'] ?? u['username']}');
    }
    _utenti = utenti;
    _tutte = [for (final s in (v[0] as List).cast<Map<String, dynamic>>()) {...s, 'utenti': utenti[s['id']]?.length ?? 0}];
    if (!_tutte.any((s) => s['id'] == _scelta)) _scelta = null;
  }

  Future<void> _modifica({Map<String, dynamic>? s, String? padre}) async {
    if (await modificaStruttura(context, _tutte, s: s, padre: padre) && mounted) setState(() => _caricamento = _leggi());
  }

  void _apri(Object? id) => setState(() {
        _scelta = id;
        if (!_scheda) _chiusi.clear(); // nella scheda l'albero si vede intero
        _scheda = true;
      });

  /// La cella dell'albero: rami, freccia per aprire e chiudere, codice e descrizione.
  Widget _cellaAlbero(RigaAlbero r) {
    final tema = Theme.of(context);
    final s = r.struttura;
    final chiusa = _cerca.text.trim().isEmpty && _chiusi.contains(s['id']);
    return SizedBox(
      height: _altezza,
      child: Row(children: [
        CustomPaint(
          size: Size(12.0 + 20 * r.livello, _altezza),
          painter: _Rami(r.continua, tema.colorScheme.outline),
        ),
        SizedBox(
          width: 28,
          child: r.haFigli
              ? IconButton(
                  padding: EdgeInsets.zero,
                  iconSize: 20,
                  tooltip: chiusa ? 'Apri il ramo' : 'Chiudi il ramo',
                  icon: Icon(chiusa ? Icons.chevron_right : Icons.expand_more),
                  onPressed: () => setState(() => chiusa ? _chiusi.remove(s['id']) : _chiusi.add(s['id'])),
                )
              : null,
        ),
        Expanded(
          child: Tooltip(
            message: etichettaStruttura(s),
            waitDuration: const Duration(milliseconds: 600),
            child: Text(
              etichettaStruttura(s),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: tema.textTheme.bodyMedium?.copyWith(
                fontWeight: r.livello == 0 ? FontWeight.w600 : null,
                color: s['attiva'] == true ? null : tema.disabledColor,
              ),
            ),
          ),
        ),
      ]),
    );
  }

  /// Sfondo e clic di una riga: un clic la sceglie, due aprono la scheda.
  Widget _riga(RigaAlbero r, Widget figlio, {bool apre = false}) {
    final colori = Theme.of(context).colorScheme;
    final id = r.struttura['id'];
    return Material(
      color: id == _scelta ? colori.secondaryContainer : Colors.transparent,
      child: InkWell(
        onTap: () => apre || _scelta == id ? _apri(id) : setState(() => _scelta = id),
        child: DecoratedBox(
          decoration: BoxDecoration(border: Border(bottom: BorderSide(color: colori.outlineVariant))),
          child: figlio,
        ),
      ),
    );
  }

  Widget _tabella(List<RigaAlbero> righe, double larghezza) {
    final tema = Theme.of(context);
    final albero = larghezza < 700 ? 220.0 : 380.0;
    Widget cella(String testo, double w, {bool titolo = false}) => SizedBox(
          width: w,
          height: _altezza,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8),
            child: Align(
              alignment: Alignment.centerLeft,
              child: Tooltip(
                message: titolo ? '' : testo,
                waitDuration: const Duration(milliseconds: 600),
                child: Text(testo, maxLines: 1, overflow: TextOverflow.ellipsis, style: titolo ? tema.textTheme.titleSmall : tema.textTheme.bodyMedium),
              ),
            ),
          ),
        );
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      ColoredBox(
        color: tema.colorScheme.surfaceContainerHigh,
        child: Row(children: [
          cella('Struttura', albero, titolo: true),
          const SizedBox(height: _altezza, child: VerticalDivider(width: 1)),
          Expanded(
            child: SingleChildScrollView(
              controller: _intestazione,
              scrollDirection: Axis.horizontal,
              physics: const NeverScrollableScrollPhysics(),
              child: Row(children: [for (final (titolo, w, _) in colonneStrutture) cella(titolo, w, titolo: true)]),
            ),
          ),
        ]),
      ),
      Expanded(
        // la barra orizzontale resta in fondo alla pagina, non in fondo alle righe
        child: Scrollbar(
          controller: _orizzontale,
          thumbVisibility: true,
          notificationPredicate: (n) => n.metrics.axis == Axis.horizontal,
          child: SingleChildScrollView(
            padding: const EdgeInsets.only(bottom: 14),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              SizedBox(width: albero, child: Column(children: [for (final r in righe) _riga(r, _cellaAlbero(r))])),
              SizedBox(height: (_altezza + 1) * righe.length, child: const VerticalDivider(width: 1)),
              Expanded(
                child: SingleChildScrollView(
                  controller: _orizzontale,
                  scrollDirection: Axis.horizontal,
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    for (final r in righe)
                      _riga(r, Row(children: [for (final (_, w, testo) in colonneStrutture) cella(testo(r.struttura), w)])),
                  ]),
                ),
              ),
            ]),
          ),
        ),
      ),
    ]);
  }

  Widget _vistaScheda(List<RigaAlbero> righe, double larghezza) {
    final albero = SingleChildScrollView(child: Column(children: [for (final r in righe) _riga(r, _cellaAlbero(r), apre: true)]));
    final scelta = _tutte.where((s) => s['id'] == _scelta).firstOrNull;
    final scheda = scelta == null
        ? const Center(child: Text('Scegli una struttura nell\'albero.'))
        : SingleChildScrollView(padding: const EdgeInsets.all(16), child: _dati(scelta));
    return larghezza < 700
        ? Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Expanded(flex: 2, child: albero),
            const Divider(height: 1),
            Expanded(flex: 3, child: scheda),
          ])
        : Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            SizedBox(width: 400, child: albero),
            const VerticalDivider(width: 1),
            Expanded(child: scheda),
          ]);
  }

  Widget _dati(Map<String, dynamic> s) {
    final tema = Theme.of(context);
    final padre = _tutte.where((x) => x['id'] == s['padre_id']).firstOrNull;
    final sotto = [for (final x in _tutte) if (x['padre_id'] == s['id']) x];
    Widget voce(String etichetta, Widget valore) => Padding(
          padding: const EdgeInsets.symmetric(vertical: 6),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            SizedBox(width: 160, child: Text(etichetta, style: tema.textTheme.bodyMedium?.copyWith(color: tema.colorScheme.onSurfaceVariant))),
            Expanded(child: valore),
          ]),
        );
    Widget testo(String t) => t.isEmpty
        ? Text('non indicato', style: TextStyle(color: tema.colorScheme.outline, fontStyle: FontStyle.italic))
        : SelectableText(t);
    Widget collegamento(Map<String, dynamic> x) => InkWell(
          onTap: () => _apri(x['id']),
          child: Text(etichettaStruttura(x), style: TextStyle(color: tema.colorScheme.primary)),
        );
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(etichettaStruttura(s), style: tema.textTheme.titleLarge),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 8, children: [
        AzioneModifica(
          child: FilledButton.icon(onPressed: () => _modifica(s: s), icon: const Icon(Icons.edit_outlined), label: const Text('Modifica')),
        ),
        AzioneModifica(
          child: OutlinedButton.icon(
            onPressed: () => _modifica(padre: s['id'] as String),
            icon: const Icon(Icons.add),
            label: const Text('Struttura sottostante'),
          ),
        ),
      ]),
      const Divider(height: 24),
      voce('Struttura superiore', padre == null ? testo('Nessuna (primo livello)') : collegamento(padre)),
      for (final (titolo, _, valore) in colonneStrutture)
        if (titolo != 'Utenti') voce(titolo, testo(valore(s))),
      voce('Strutture sottostanti', sotto.isEmpty
          ? const Text('Nessuna')
          : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [for (final x in sotto) collegamento(x)])),
      voce('Utenti', Text(_utenti[s['id']]?.join(', ') ?? 'Nessuno')),
    ]);
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<void>(
        future: _caricamento,
        builder: (context, snap) {
          if (snap.connectionState != ConnectionState.done) {
            return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
          }
          if (snap.hasError) {
            return Center(
              child: Column(mainAxisSize: MainAxisSize.min, children: [
                Text('${snap.error}'),
                TextButton.icon(
                  onPressed: () => setState(() => _caricamento = _leggi()),
                  icon: const Icon(Icons.refresh),
                  label: const Text('Riprova'),
                ),
              ]),
            );
          }
          final conFigli = {for (final s in _tutte) s['padre_id']}..remove(null);
          final righe = righeAlbero(_tutte, chiusi: _chiusi, cerca: _cerca.text);
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Padding(
              padding: const EdgeInsets.all(12),
              child: Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                SegmentedButton<bool>(
                  segments: const [
                    ButtonSegment(value: false, icon: Icon(Icons.table_rows_outlined), label: Text('Tabella')),
                    ButtonSegment(value: true, icon: Icon(Icons.article_outlined), label: Text('Scheda')),
                  ],
                  selected: {_scheda},
                  onSelectionChanged: (v) => setState(() {
                    _scheda = v.first;
                    if (_scheda) _chiusi.clear();
                  }),
                ),
                SizedBox(
                  width: 280,
                  child: TextField(
                    controller: _cerca,
                    decoration: const InputDecoration(
                        isDense: true, prefixIcon: Icon(Icons.search), hintText: 'Cerca in tutti i dati', border: OutlineInputBorder()),
                    onChanged: (_) => setState(() {}),
                  ),
                ),
                TextButton.icon(
                  onPressed: () => setState(_chiusi.clear),
                  icon: const Icon(Icons.unfold_more),
                  label: const Text('Espandi tutto'),
                ),
                TextButton.icon(
                  onPressed: () => setState(() => _chiusi.addAll(conFigli)),
                  icon: const Icon(Icons.unfold_less),
                  label: const Text('Comprimi tutto'),
                ),
                AzioneModifica(
                  child: OutlinedButton.icon(onPressed: _modifica, icon: const Icon(Icons.add), label: const Text('Nuova struttura')),
                ),
                ScaricaTabella.mappe(titolo: 'Dati strutture', elenco: [for (final r in righe) r.struttura], colonne: {
                  'Struttura': (Map s) => etichettaStruttura(s.cast<String, dynamic>()),
                  for (final (titolo, _, valore) in colonneStrutture) titolo: (Map s) => valore(s.cast<String, dynamic>()),
                }),
                Text(righe.length == _tutte.length ? '${_tutte.length} strutture' : '${righe.length} di ${_tutte.length} strutture'),
              ]),
            ),
            const Divider(height: 1),
            Expanded(
              child: _tutte.isEmpty
                  ? const Center(child: Text('Nessuna struttura: creala qui o importala da Strutture organizzative.'))
                  : LayoutBuilder(
                      builder: (context, v) => _scheda ? _vistaScheda(righe, v.maxWidth) : _tabella(righe, v.maxWidth),
                    ),
            ),
          ]);
        },
      );
}

/// I rami dell'albero dentro la cella: una linea verticale per ogni livello che prosegue e il gomito della riga.
class _Rami extends CustomPainter {
  const _Rami(this.continua, this.colore);

  final List<bool> continua;
  final Color colore;

  @override
  void paint(Canvas canvas, Size size) {
    final penna = Paint()
      ..color = colore
      ..strokeWidth = 1;
    final livello = continua.length - 1;
    // il primo livello non ha rami: si parte dal secondo
    for (var l = 1; l <= livello; l++) {
      final x = 6.0 + 20 * l;
      final propria = l == livello;
      if (continua[l] || propria) {
        canvas.drawLine(Offset(x, 0), Offset(x, continua[l] ? size.height + 1 : size.height / 2), penna);
      }
      if (propria) canvas.drawLine(Offset(x, size.height / 2), Offset(size.width + 6, size.height / 2), penna);
    }
  }

  @override
  bool shouldRepaint(_Rami vecchio) => vecchio.continua != continua || vecchio.colore != colore;
}
