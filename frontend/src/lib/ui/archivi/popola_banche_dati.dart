import 'dart:async';

import 'package:flutter/material.dart';

import '../comuni.dart';
import '../crediti.dart';
import 'archivi_page.dart' show CensimentoMefPanel;

/// Archivi → «Popola da banche dati» (api/src/routers/archivi.py, common/archivi/popola.py): una
/// sottoscheda per tipologia importabile. Ogni tipologia segue lo schema del censimento MEF:
/// 1) si scarica dalla fonte (lavoro del worker), 2) «Anteprima» confronta con le tabelle di
/// NocoBase per chiave naturale (nuovi, già presenti uguali, già presenti ma diversi), 3) «Importa»
/// scrive solo i nuovi scelti e aggiorna solo i diversi scelti. Mai doppioni, mai cancellazioni.
class PopolaBancheDatiPanel extends StatelessWidget {
  const PopolaBancheDatiPanel({super.key});

  static const guida = Guida('Popola da banche dati', [
    'Ogni scheda importa una tipologia di dati da una banca dati pubblica nelle tabelle in archivio.',
    'Prima si scaricano i dati dalla fonte (il server lavora in background: la pagina si aggiorna da sola), '
        'poi «Anteprima» mostra cosa è nuovo, cosa è già presente uguale e cosa è già presente ma diverso, '
        'con i campi che cambierebbero.',
    '«Importa» inserisce solo i nuovi spuntati e aggiorna solo i diversi spuntati: nessun doppione e '
        'nessuna riga cancellata. Le righe create hanno origine «aura».',
  ]);

  @override
  Widget build(BuildContext context) {
    final schede = <(Scheda, Widget)>[
      (const Scheda(Icon(Icons.location_city_outlined), 'Comuni'), _conCrediti(const ComuniDaIstatPanel(), ['istat-comuni'])),
      (const Scheda(Icon(Icons.apartment_outlined), 'Sedi'), _conCrediti(const _SediPanel(), ['mef-immobili'])),
      (const Scheda(Icon(Icons.map_outlined), 'Catasto'),
          _conCrediti(const _CatastoPanel(), ['zornade-mcp', 'zornade-dati', 'catasto-ade'])),
      (const Scheda(Icon(Icons.description_outlined), 'Contratti'),
          _conCrediti(const _AnacPanel(nome: 'contratti'), ['anac-opendata'])),
      (const Scheda(Icon(Icons.business_outlined), 'Operatori'),
          _conCrediti(const _AnacPanel(nome: 'operatori'), ['anac-opendata'])),
    ];
    return DefaultTabController(
      length: schede.length,
      child: Column(children: [
        BarraSchede(schede: [for (final s in schede) s.$1], guida: guida),
        Expanded(child: TabBarView(children: [for (final s in schede) s.$2])),
      ]),
    );
  }
}

/// Pannello con la riga dei crediti delle fonti in fondo.
Widget _conCrediti(Widget pannello, List<String> fonti) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Expanded(child: pannello),
      CreditiPagina(fonti),
    ]);

// --- doppio elenco delle province ------------------------------------------------------------

/// Due elenchi affiancati: a sinistra regioni e province con le caselle (spuntare una regione
/// spunta tutte le sue province), a destra «Province selezionate»; le frecce → e ← spostano le
/// province spuntate da un elenco all'altro. [regioni]: `{regione, province: [{sigla, nome, comuni}]}`.
class DoppioElencoProvince extends StatefulWidget {
  const DoppioElencoProvince({super.key, required this.regioni, required this.selezionate, required this.onCambia});

  final List<Map<String, dynamic>> regioni;
  final List<String> selezionate;
  final ValueChanged<List<String>> onCambia;

  @override
  State<DoppioElencoProvince> createState() => _DoppioElencoProvinceState();
}

class _DoppioElencoProvinceState extends State<DoppioElencoProvince> {
  final Set<String> _spuntateSinistra = {};
  final Set<String> _spuntateDestra = {};
  final Set<String> _aperte = {}; // regioni espanse: all'inizio tutte compresse

  List<Map<String, dynamic>> _province(Map<String, dynamic> r) => (r['province'] as List).cast<Map<String, dynamic>>();

  Map<String, Map<String, dynamic>> get _perSigla => {
        for (final r in widget.regioni)
          for (final p in _province(r)) p['sigla'] as String: p,
      };

  List<String> _libere(Map<String, dynamic> r) => [
        for (final p in _province(r))
          if (!widget.selezionate.contains(p['sigla'])) p['sigla'] as String,
      ];

  void _sposta(bool aDestra) {
    final nuove = aDestra
        ? [...widget.selezionate, ..._spuntateSinistra.where((s) => !widget.selezionate.contains(s))]
        : widget.selezionate.where((s) => !_spuntateDestra.contains(s)).toList();
    final perSigla = _perSigla;
    nuove.sort((a, b) => '${perSigla[a]?['nome'] ?? a}'.compareTo('${perSigla[b]?['nome'] ?? b}'));
    setState(() => aDestra ? _spuntateSinistra.clear() : _spuntateDestra.clear());
    widget.onCambia(nuove);
  }

  String _etichetta(String sigla) {
    final p = _perSigla[sigla];
    return p == null ? sigla : '${p['nome']} ($sigla) – ${p['comuni']} comuni';
  }

  Widget _riquadro(String titolo, Key chiave, List<Widget> righe) => Expanded(
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(titolo, style: Theme.of(context).textTheme.titleSmall),
          const SizedBox(height: 4),
          Container(
            height: 340,
            decoration: BoxDecoration(
                border: Border.all(color: Theme.of(context).colorScheme.outlineVariant),
                borderRadius: BorderRadius.circular(8)),
            child: righe.isEmpty
                ? const Center(child: Text('Nessuna provincia'))
                : ListView(key: chiave, children: righe),
          ),
        ]),
      );

  @override
  Widget build(BuildContext context) {
    final sinistra = <Widget>[];
    for (final r in widget.regioni) {
      final libere = _libere(r);
      if (libere.isEmpty) continue;
      final tutte = libere.every(_spuntateSinistra.contains);
      final alcune = libere.any(_spuntateSinistra.contains);
      final regione = r['regione'] as String;
      final aperta = _aperte.contains(regione);
      sinistra.add(CheckboxListTile(
        dense: true,
        controlAffinity: ListTileControlAffinity.leading,
        tristate: true,
        value: tutte ? true : (alcune ? null : false),
        title: Text('$regione (${libere.length})', style: const TextStyle(fontWeight: FontWeight.w600)),
        // freccia per espandere o comprimere le province della regione
        secondary: IconButton(
          tooltip: aperta ? 'Comprimi' : 'Espandi le province',
          icon: Icon(aperta ? Icons.expand_less : Icons.expand_more),
          onPressed: () => setState(() => aperta ? _aperte.remove(regione) : _aperte.add(regione)),
        ),
        onChanged: (_) => setState(() => tutte ? _spuntateSinistra.removeAll(libere) : _spuntateSinistra.addAll(libere)),
      ));
      if (!aperta) continue;
      for (final s in libere) {
        sinistra.add(Padding(
          padding: const EdgeInsets.only(left: 24),
          child: CheckboxListTile(
            dense: true,
            controlAffinity: ListTileControlAffinity.leading,
            value: _spuntateSinistra.contains(s),
            title: Text(_etichetta(s)),
            onChanged: (v) => setState(() => v == true ? _spuntateSinistra.add(s) : _spuntateSinistra.remove(s)),
          ),
        ));
      }
    }
    final destra = [
      for (final s in widget.selezionate)
        CheckboxListTile(
          dense: true,
          controlAffinity: ListTileControlAffinity.leading,
          value: _spuntateDestra.contains(s),
          title: Text(_etichetta(s)),
          onChanged: (v) => setState(() => v == true ? _spuntateDestra.add(s) : _spuntateDestra.remove(s)),
        ),
    ];
    final frecce = Column(mainAxisSize: MainAxisSize.min, children: [
      IconButton.filledTonal(
        tooltip: 'Sposta le province spuntate in «Province selezionate»',
        onPressed: _spuntateSinistra.isEmpty ? null : () => _sposta(true),
        icon: const Icon(Icons.arrow_forward),
      ),
      const SizedBox(height: 8),
      IconButton.filledTonal(
        tooltip: 'Togli le province spuntate da «Province selezionate»',
        onPressed: _spuntateDestra.isEmpty ? null : () => _sposta(false),
        icon: const Icon(Icons.arrow_back),
      ),
    ]);
    return Row(crossAxisAlignment: CrossAxisAlignment.center, children: [
      _riquadro('Regioni e province', const Key('province_disponibili'), sinistra),
      Padding(padding: const EdgeInsets.symmetric(horizontal: 12), child: frecce),
      _riquadro('Province selezionate (${widget.selezionate.length})', const Key('province_selezionate'), destra),
    ]);
  }
}

// --- utilità comuni alle sottoschede ---------------------------------------------------------

String _statoLavoro(String? s) => switch (s) {
      'IN_CODA' => 'in coda',
      'IN_CORSO' => 'in corso',
      'COMPLETATA' => 'concluso',
      'ERRORE' => 'non riuscito',
      _ => s ?? '—',
    };

bool _inCorso(Map<String, dynamic>? lavoro) =>
    lavoro != null && (lavoro['stato'] == 'IN_CODA' || lavoro['stato'] == 'IN_CORSO');

/// Stato della tipologia (righe scaricate, ultimo scaricamento), ricaricato ogni 5 secondi
/// finché lo scaricamento è in coda o in corso; anteprima e importazione.
mixin _StatoPopola<T extends StatefulWidget> on State<T> {
  String get tipologia; // COMUNI, CATASTO, CONTRATTI, OPERATORI
  String get nome; // segmento dell'indirizzo
  Map<String, dynamic>? stato;
  Map<String, dynamic>? anteprima;
  final Set<String> sceltiNuovi = {};
  final Set<String> sceltiDiversi = {};
  bool occupato = false;
  String? erroreStato;
  Timer? _timer;

  /// Mentre lo stato non c'è: attesa, o l'errore con «Riprova».
  Widget attesa() => erroreStato == null
      ? const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'))
      : Center(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Semantics(liveRegion: true, child: Text(erroreStato!, textAlign: TextAlign.center)),
            TextButton.icon(onPressed: caricaStato, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
          ]),
        );

  Map<String, dynamic> get datiTipologia =>
      Map<String, dynamic>.from(((stato?['tipologie'] as Map?)?[tipologia] as Map?) ?? const {});
  Map<String, dynamic>? get ultimo => datiTipologia['ultimo_scaricamento'] as Map<String, dynamic>?;
  int get righeScaricate => (datiTipologia['righe'] as int?) ?? 0;

  Future<void> caricaStato() async {
    try {
      final s = await apiDi(context).get('/api/v1/archivi/popola') as Map<String, dynamic>;
      if (!mounted) return;
      final eraInCorso = _inCorso(ultimo);
      setState(() {
        stato = s;
        erroreStato = null;
      });
      _timer?.cancel();
      if (_inCorso(ultimo)) {
        _timer = Timer(const Duration(seconds: 5), () {
          if (mounted) caricaStato();
        });
      } else if (eraInCorso) {
        dopoScaricamento();
      }
    } catch (e) {
      if (mounted) setState(() => erroreStato = '$e');
    }
  }

  void dopoScaricamento() {}

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> scarica(Map<String, dynamic> parametri) async {
    setState(() => occupato = true);
    try {
      await apiDi(context).post('/api/v1/archivi/popola/$nome/scarica', parametri);
      if (mounted) mostraMessaggio(context, 'Scaricamento avviato: la pagina si aggiorna da sola');
      setState(() => anteprima = null);
      await caricaStato();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => occupato = false);
    }
  }

  Map<String, dynamic> parametriAnteprima() => {};

  Future<void> mostraAnteprima() async {
    setState(() => occupato = true);
    try {
      final a = await apiDi(context).post('/api/v1/archivi/popola/$nome', parametriAnteprima()) as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        anteprima = a;
        sceltiNuovi
          ..clear()
          ..addAll([for (final v in (a['nuovi'] as List)) v['chiave'] as String]);
        sceltiDiversi.clear(); // gli aggiornamenti si scelgono uno per uno
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => occupato = false);
    }
  }

  Future<void> importa() async {
    final n = sceltiNuovi.length, d = sceltiDiversi.length;
    if (!await conferma(context, 'Importa in archivio',
        'Si importano $n righe nuove e si aggiornano $d righe già presenti. Nessuna riga viene cancellata.')) {
      return;
    }
    if (!mounted) return;
    setState(() => occupato = true);
    try {
      final r = await apiDi(context).post('/api/v1/archivi/popola/$nome', {
        ...parametriAnteprima(),
        'conferma': true,
        'nuovi': sceltiNuovi.toList(),
        'aggiorna': sceltiDiversi.toList(),
      }) as Map<String, dynamic>;
      if (!mounted) return;
      mostraMessaggio(context, r['messaggio'] as String);
      setState(() {
        anteprima = r;
        sceltiNuovi.clear();
        sceltiDiversi.clear();
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => occupato = false);
    }
  }

  Widget statoScaricamento() {
    final u = ultimo;
    final d = datiTipologia;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      if (u != null)
        Semantics(
          liveRegion: true,
          child: Text('Ultimo scaricamento: ${_statoLavoro(u['stato'] as String?)}'
              '${(u['risultato'] as Map?)?['messaggio'] != null ? ' – ${(u['risultato'] as Map)['messaggio']}' : ''}'
              '${u['errore'] != null ? ' – ${u['errore']}' : ''}'),
        ),
      Text(righeScaricate == 0
          ? 'Nessun dato scaricato.'
          : '$righeScaricate righe scaricate il ${formatData(d['scaricato_il'])}${d['fonte'] != null ? ' (${d['fonte']})' : ''}'),
      if (_inCorso(u)) const Padding(padding: EdgeInsets.only(top: 8), child: LinearProgressIndicator()),
    ]);
  }

  Widget pulsantiAnteprima({bool pronto = true, Widget? extra}) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Wrap(spacing: 8, runSpacing: 8, children: [
            OutlinedButton.icon(
              onPressed: occupato || righeScaricate == 0 || !pronto ? null : mostraAnteprima,
              icon: const Icon(Icons.compare_arrows),
              label: const Text('Anteprima'),
            ),
            FilledButton.icon(
              onPressed: occupato || anteprima == null || (sceltiNuovi.isEmpty && sceltiDiversi.isEmpty) ? null : importa,
              icon: const Icon(Icons.download_done),
              label: Text('Importa (${sceltiNuovi.length + sceltiDiversi.length})'),
            ),
          ]),
          if (anteprima != null) ...[
            const SizedBox(height: 12),
            ?extra,
            RisultatoAnteprima(
              anteprima: anteprima!,
              sceltiNuovi: sceltiNuovi,
              sceltiDiversi: sceltiDiversi,
              onCambia: () => setState(() {}),
            ),
          ],
        ],
      );
}

/// Esito del confronto: nuovi e diversi con le caselle, uguali in un elenco chiuso.
class RisultatoAnteprima extends StatelessWidget {
  const RisultatoAnteprima(
      {super.key, required this.anteprima, required this.sceltiNuovi, required this.sceltiDiversi, required this.onCambia});

  final Map<String, dynamic> anteprima;
  final Set<String> sceltiNuovi;
  final Set<String> sceltiDiversi;
  final VoidCallback onCambia;

  static String _valore(Object? v) => v == null || v == '' ? '(vuoto)' : '$v';

  Widget _gruppo(BuildContext context, String titolo, List<Map<String, dynamic>> voci, Set<String> scelti,
      String Function(Map<String, dynamic>) sottotitolo) {
    final tutte = voci.isNotEmpty && voci.every((v) => scelti.contains(v['chiave']));
    return ExpansionTile(
      initiallyExpanded: voci.isNotEmpty && voci.length <= 50,
      tilePadding: EdgeInsets.zero,
      title: Text('$titolo (${voci.length}, scelti ${voci.where((v) => scelti.contains(v['chiave'])).length})'),
      trailing: voci.isEmpty
          ? null
          : TextButton(
              onPressed: () {
                tutte ? scelti.removeAll(voci.map((v) => v['chiave'])) : scelti.addAll(voci.map((v) => v['chiave'] as String));
                onCambia();
              },
              child: Text(tutte ? 'Nessuno' : 'Tutti'),
            ),
      children: [
        for (final v in voci.take(500))
          CheckboxListTile(
            dense: true,
            controlAffinity: ListTileControlAffinity.leading,
            value: scelti.contains(v['chiave']),
            title: Text(v['descrizione'] as String? ?? v['chiave'] as String),
            subtitle: sottotitolo(v).isEmpty ? null : Text(sottotitolo(v)),
            onChanged: (s) {
              s == true ? scelti.add(v['chiave'] as String) : scelti.remove(v['chiave']);
              onCambia();
            },
          ),
        if (voci.length > 500) Text('… e altre ${voci.length - 500}: usare «Tutti»'),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final nuovi = (anteprima['nuovi'] as List).cast<Map<String, dynamic>>();
    final diversi = (anteprima['diversi'] as List).cast<Map<String, dynamic>>();
    final uguali = (anteprima['uguali'] as List).cast<Map<String, dynamic>>();
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Semantics(liveRegion: true, child: Text(anteprima['messaggio'] as String? ?? '')),
      _gruppo(context, 'Nuovi da importare', nuovi, sceltiNuovi, (v) {
        final altro = <String>[
          if (v['operatore'] != null) 'operatore: ${v['operatore']}',
          if (v['operatore'] == null && (v['aggiudicatari'] as List?)?.isNotEmpty == true)
            'aggiudicatari non in anagrafica: ${(v['aggiudicatari'] as List).join(', ')}',
        ];
        return altro.join(' · ');
      }),
      _gruppo(
        context,
        'Già presenti ma diversi (da aggiornare solo se spuntati)',
        diversi,
        sceltiDiversi,
        (v) => [
          'in archivio: ${v['presente']}',
          for (final e in (v['differenze'] as Map).entries)
            '${e.key}: ${_valore((e.value as List).first)} → ${_valore((e.value as List).last)}',
        ].join('\n'),
      ),
      ExpansionTile(
        tilePadding: EdgeInsets.zero,
        title: Text('Già presenti uguali (${uguali.length}): non si toccano'),
        children: [
          for (final v in uguali.take(300))
            ListTile(dense: true, title: Text(v['descrizione'] as String? ?? ''), subtitle: Text('${v['presente'] ?? ''}')),
        ],
      ),
    ]);
  }
}

// --- Comuni (ISTAT) ---------------------------------------------------------------------------

/// Comuni dall'elenco ufficiale ISTAT: si scarica l'elenco, si scelgono le province con il doppio
/// elenco, poi anteprima (per codice ISTAT) e importazione con l'ambito dei comuni nuovi.
class ComuniDaIstatPanel extends StatefulWidget {
  const ComuniDaIstatPanel({super.key});

  @override
  State<ComuniDaIstatPanel> createState() => _ComuniDaIstatPanelState();
}

class _ComuniDaIstatPanelState extends State<ComuniDaIstatPanel> with _StatoPopola<ComuniDaIstatPanel> {
  @override
  String get tipologia => 'COMUNI';
  @override
  String get nome => 'comuni';

  List<Map<String, dynamic>> _regioni = [];
  List<String> _selezionate = [];
  final Map<String, int?> _ambiti = {};
  final _url = TextEditingController();

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _url.dispose();
    super.dispose();
  }

  Future<void> _carica() async {
    await caricaStato();
    if (!mounted) return;
    if (_url.text.isEmpty) _url.text = (stato?['predefiniti'] as Map?)?['url_istat'] as String? ?? '';
    await _caricaProvince();
  }

  Future<void> _caricaProvince() async {
    try {
      final r = await apiDi(context).get('/api/v1/archivi/popola/comuni/province') as Map<String, dynamic>;
      if (mounted) setState(() => _regioni = (r['regioni'] as List).cast<Map<String, dynamic>>());
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  void dopoScaricamento() => _caricaProvince();

  @override
  Map<String, dynamic> parametriAnteprima() => {
        'province': _selezionate,
        'ambiti': {for (final e in _ambiti.entries) if (e.value != null) e.key: e.value},
      };

  @override
  Future<void> mostraAnteprima() async {
    await super.mostraAnteprima();
    final a = anteprima;
    if (a == null || !mounted) return;
    setState(() {
      for (final e in Map<String, dynamic>.from(a['ambito_provincia'] as Map? ?? const {}).entries) {
        _ambiti.putIfAbsent(e.key, () => e.value as int?);
      }
    });
  }

  Widget _sceltaAmbiti() {
    final a = anteprima!;
    final ambiti = (a['ambiti'] as List? ?? const []).cast<Map<String, dynamic>>();
    final province = {for (final v in (a['nuovi'] as List)) (v['valori'] as Map)['provincia'] as String};
    if (province.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('Ambito dei comuni nuovi (obbligatorio in archivio): proposto quello più frequente fra i comuni già '
            'presenti della provincia.'),
        Wrap(spacing: 16, runSpacing: 8, children: [
          for (final p in province.toList()..sort())
            SizedBox(
              width: 240,
              child: DropdownButtonFormField<int?>(
                initialValue: _ambiti[p],
                isExpanded: true,
                decoration: InputDecoration(labelText: 'Ambito per $p'),
                items: [
                  const DropdownMenuItem<int?>(value: null, child: Text('— da scegliere —')),
                  for (final am in ambiti)
                    DropdownMenuItem<int?>(value: am['id'] as int, child: Text('${am['numero']} – ${am['nome']}')),
                ],
                onChanged: (v) => setState(() => _ambiti[p] = v),
              ),
            ),
        ]),
      ]),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (stato == null) return attesa();
    final attribuzione = (stato!['attribuzioni'] as Map?)?['COMUNI'] as String?;
    return ListView(padding: const EdgeInsets.all(16), children: [
      Sezione(
        titolo: '1. Elenco dei comuni ISTAT',
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Elenco ufficiale dei comuni italiani (codici statistici delle unità amministrative). '
              'Il collegamento permanente resta uguale a ogni aggiornamento dell\'ISTAT.'),
          const SizedBox(height: 8),
          TextField(controller: _url, decoration: const InputDecoration(labelText: 'Indirizzo del file (xlsx)')),
          const SizedBox(height: 8),
          FilledButton.icon(
            onPressed: occupato || _inCorso(ultimo) ? null : () => scarica({'url': _url.text.trim()}),
            icon: const Icon(Icons.cloud_download_outlined),
            label: const Text('Scarica elenco ISTAT'),
          ),
          const SizedBox(height: 8),
          statoScaricamento(),
          if (attribuzione != null) Text(attribuzione, style: Theme.of(context).textTheme.bodySmall),
        ]),
      ),
      Sezione(
        titolo: '2. Scegli le province',
        child: _regioni.isEmpty
            ? const Text('Scaricare prima l\'elenco ISTAT.')
            : DoppioElencoProvince(
                regioni: _regioni,
                selezionate: _selezionate,
                onCambia: (s) => setState(() {
                  _selezionate = s;
                  anteprima = null;
                }),
              ),
      ),
      Sezione(
        titolo: '3. Anteprima e importazione',
        child: pulsantiAnteprima(pronto: _selezionate.isNotEmpty, extra: anteprima == null ? null : _sceltaAmbiti()),
      ),
    ]);
  }
}

// --- Sedi (censimento MEF) ----------------------------------------------------------------

/// Le sedi si popolano dal censimento MEF già presente in Archivi (stessa pagina, non duplicata).
class _SediPanel extends StatelessWidget {
  const _SediPanel();

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
          child: Text(
            'Le sedi si popolano dal censimento «Patrimonio della PA» del MEF: confronto per particella o '
            'indirizzo con le sedi in archivio, anteprima e conferma. Le sedi nuove non si creano da qui: il codice '
            'NXXX lo decide l\'ufficio.',
            style: Theme.of(context).textTheme.bodyMedium,
          ),
        ),
        const Expanded(child: CensimentoMefPanel()),
      ]);
}

// --- Catasto (Zornade) --------------------------------------------------------------------

class _CatastoPanel extends StatefulWidget {
  const _CatastoPanel();

  @override
  State<_CatastoPanel> createState() => _CatastoPanelState();
}

class _CatastoPanelState extends State<_CatastoPanel> with _StatoPopola<_CatastoPanel> {
  @override
  String get tipologia => 'CATASTO';
  @override
  String get nome => 'catasto';

  Map<String, dynamic>? _rif;
  int? _comune;
  int? _sede;
  final _foglio = TextEditingController();
  final _particella = TextEditingController();

  @override
  void initState() {
    super.initState();
    caricaStato();
    _caricaRiferimenti();
  }

  @override
  void dispose() {
    _foglio.dispose();
    _particella.dispose();
    super.dispose();
  }

  Future<void> _caricaRiferimenti() async {
    try {
      final r = await apiDi(context).get('/api/v1/archivi/popola/riferimenti') as Map<String, dynamic>;
      if (mounted) setState(() => _rif = r);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Map<String, dynamic> parametriAnteprima() => {'sede_id': _sede};

  @override
  Widget build(BuildContext context) {
    if (stato == null) return attesa();
    final z = Map<String, dynamic>.from(stato!['zornade'] as Map? ?? const {});
    final comuni = (_rif?['comuni'] as List? ?? const []).cast<Map<String, dynamic>>();
    final sedi = (_rif?['sedi'] as List? ?? const [])
        .cast<Map<String, dynamic>>()
        .where((s) => _comune == null || s['comune_id'] == _comune || s['comune_id'] == null)
        .toList();
    return ListView(padding: const EdgeInsets.all(16), children: [
      Sezione(
        titolo: '1. Particelle da Zornade',
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Particelle della cartografia catastale dell\'Agenzia delle Entrate, cercate per comune e foglio '
              'con il server MCP di Zornade: foglio, particella, superficie geometrica. Non ci sono subalterni, '
              'intestatari né rendite (per quelli serve la visura). Verso Zornade escono solo comune, foglio e particella.'),
          if (z['chiave'] != true)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text('Manca la chiave API di Zornade: impostarla in Archivi → Server MCP.',
                  style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ),
          const SizedBox(height: 8),
          Wrap(spacing: 16, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.end, children: [
            SizedBox(
              width: 280,
              child: DropdownButtonFormField<int>(
                initialValue: _comune,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Comune'),
                items: [
                  for (final c in comuni)
                    DropdownMenuItem(value: c['id'] as int, child: Text('${c['denominazione']} (${c['provincia'] ?? '—'})')),
                ],
                onChanged: (v) => setState(() => _comune = v),
              ),
            ),
            SizedBox(
                width: 200,
                child: TextField(
                    controller: _foglio,
                    decoration: const InputDecoration(labelText: 'Fogli', helperText: 'es. 120 o 120, 121'))),
            SizedBox(
                width: 160,
                child: TextField(
                    controller: _particella, decoration: const InputDecoration(labelText: 'Particella (facoltativa)'))),
          ]),
          const SizedBox(height: 8),
          FilledButton.icon(
            onPressed: occupato || _inCorso(ultimo) || _comune == null || z['chiave'] != true
                ? null
                : () => scarica({
                      'comune_id': _comune,
                      'foglio': _foglio.text.trim(),
                      if (_particella.text.trim().isNotEmpty) 'particella': _particella.text.trim(),
                    }),
            icon: const Icon(Icons.cloud_download_outlined),
            label: const Text('Cerca su Zornade'),
          ),
          const SizedBox(height: 8),
          statoScaricamento(),
          Text((stato!['attribuzioni'] as Map?)?['CATASTO'] as String? ?? '', style: Theme.of(context).textTheme.bodySmall),
        ]),
      ),
      Sezione(
        titolo: '2. Anteprima e importazione',
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Le particelle nuove si aggiungono alla sede scelta (non principali); delle particelle già presenti '
              'si propone solo la superficie, se manca.'),
          SizedBox(
            width: 420,
            child: DropdownButtonFormField<int?>(
              initialValue: _sede,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Sede delle particelle nuove'),
              items: [
                const DropdownMenuItem<int?>(value: null, child: Text('— da scegliere —')),
                for (final s in sedi)
                  DropdownMenuItem<int?>(value: s['id'] as int, child: Text('${s['codice']} – ${s['denominazione']}')),
              ],
              onChanged: (v) => setState(() {
                _sede = v;
                anteprima = null;
              }),
            ),
          ),
          const SizedBox(height: 8),
          pulsantiAnteprima(),
        ]),
      ),
    ]);
  }
}

// --- Contratti e operatori (ANAC) ---------------------------------------------------------

/// Contratti (per CIG) e operatori aggiudicatari (per codice fiscale o partita IVA) dalla Banca Dati
/// Nazionale dei Contratti Pubblici di ANAC: un solo scaricamento per entrambe le schede.
class _AnacPanel extends StatefulWidget {
  const _AnacPanel({required this.nome});

  final String nome; // contratti, operatori

  @override
  State<_AnacPanel> createState() => _AnacPanelState();
}

class _AnacPanelState extends State<_AnacPanel> with _StatoPopola<_AnacPanel> {
  @override
  String get tipologia => widget.nome.toUpperCase();
  @override
  String get nome => widget.nome;

  final _anno = TextEditingController();
  final _cf = TextEditingController();

  @override
  void initState() {
    super.initState();
    caricaStato().then((_) {
      final p = stato?['predefiniti'] as Map?;
      if (p == null || !mounted) return;
      if (_anno.text.isEmpty && p['anno'] != null) _anno.text = '${p['anno']}';
      if (_cf.text.isEmpty) _cf.text = p['codice_fiscale'] as String? ?? '';
    });
  }

  @override
  void dispose() {
    _anno.dispose();
    _cf.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (stato == null) return attesa();
    final contratti = widget.nome == 'contratti';
    return ListView(padding: const EdgeInsets.all(16), children: [
      Sezione(
        titolo: '1. Dati ANAC dell\'ente',
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('CIG pubblicati nell\'anno dalla stazione appaltante (codice fiscale) e loro aggiudicatari, dagli open '
              'data della Banca Dati Nazionale dei Contratti Pubblici. I file di ANAC sono grandi (un file al mese e '
              'l\'archivio degli aggiudicatari): lo scaricamento può durare parecchi minuti. '
              '${contratti ? 'Gli operatori' : 'I contratti'} usano lo stesso scaricamento.'),
          const SizedBox(height: 8),
          Wrap(spacing: 16, runSpacing: 8, children: [
            SizedBox(
                width: 220,
                child: TextField(controller: _cf, decoration: const InputDecoration(labelText: 'Codice fiscale dell\'ente'))),
            SizedBox(
                width: 120,
                child: TextField(
                    controller: _anno,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(labelText: 'Anno'))),
          ]),
          const SizedBox(height: 8),
          FilledButton.icon(
            onPressed: occupato || _inCorso(ultimo)
                ? null
                : () => scarica({'anno': int.tryParse(_anno.text.trim()), 'codice_fiscale': _cf.text.trim()}),
            icon: const Icon(Icons.cloud_download_outlined),
            label: const Text('Scarica da ANAC'),
          ),
          const SizedBox(height: 8),
          statoScaricamento(),
          Text((stato!['attribuzioni'] as Map?)?[tipologia] as String? ?? '', style: Theme.of(context).textTheme.bodySmall),
        ]),
      ),
      Sezione(
        titolo: '2. Anteprima e importazione',
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(contratti
              ? 'Confronto per CIG. I contratti nuovi nascono con il codice assegnato dall\'archivio, la categoria '
                  'dall\'oggetto (lavori, forniture, servizi) e l\'importo del lotto; l\'operatore si collega se è già in '
                  'anagrafica (importare prima gli operatori). Dei contratti presenti si propongono solo i dati mancanti.'
              : 'Confronto per codice fiscale o partita IVA. Gli aggiudicatari nuovi si aggiungono agli operatori; dei '
                  'presenti si propongono la denominazione diversa e i codici mancanti.'),
          const SizedBox(height: 8),
          pulsantiAnteprima(),
        ]),
      ),
    ]);
  }
}
