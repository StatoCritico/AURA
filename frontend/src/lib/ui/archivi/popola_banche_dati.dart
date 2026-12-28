import 'dart:async';

import 'package:flutter/material.dart';

import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../crediti.dart';
import '../scarica_tabella.dart';
import 'archivi_page.dart' show CensimentoMefPanel;
import '../permessi.dart';

/// Archivi → «Popola da banche dati» (api/src/routers/archivi.py, common/archivi/popola.py): una
/// sottoscheda per tipologia importabile. Ogni tipologia segue lo schema del censimento MEF:
/// 1) si scarica dalla fonte (lavoro del worker), 2) «Anteprima» confronta con le tabelle
/// dell'ente per chiave naturale (nuovi, già presenti uguali, già presenti ma diversi), 3) «Importa»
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
    '«Posizioni (ANNCSU)» non aggiunge sedi: dall\'indirizzo delle sedi già presenti ricava latitudine e '
        'longitudine (numeri civici dell\'Archivio nazionale ANNCSU) per mostrarle sulla mappa del patrimonio.',
  ]);

  @override
  Widget build(BuildContext context) {
    final schede = <(Scheda, Widget)>[
      (const Scheda(Icon(Icons.location_city_outlined), 'Comuni'), _conCrediti(const ComuniDaIstatPanel(), ['istat-comuni'])),
      (const Scheda(Icon(Icons.apartment_outlined), 'Sedi'), _conCrediti(const _SediPanel(), ['mef-immobili'])),
      (const Scheda(Icon(Icons.place_outlined), 'Posizioni (ANNCSU)'),
          _conCrediti(const PosizioniAnncsuPanel(), ['anncsu'])),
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
  bool get haCopia => false; // contratti e operatori: copia locale di ANAC, niente da scaricare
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
          // dalla copia di ANAC i nuovi sono i CIG di tutto l'ente: si scelgono uno per uno
          ..addAll([if (a['da_copia'] != true) for (final v in (a['nuovi'] as List)) v['chiave'] as String]);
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
            AzioneModifica(child: OutlinedButton.icon(
              onPressed: occupato || (righeScaricate == 0 && !haCopia) || !pronto ? null : mostraAnteprima,
              icon: const Icon(Icons.compare_arrows),
              label: const Text('Anteprima'),
            )),
            AzioneModifica(child: FilledButton.icon(
              onPressed: occupato || anteprima == null || (sceltiNuovi.isEmpty && sceltiDiversi.isEmpty) ? null : importa,
              icon: const Icon(Icons.download_done),
              label: Text('Importa (${sceltiNuovi.length + sceltiDiversi.length})'),
            )),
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
      String Function(Map<String, dynamic>) sottotitolo, {bool tuttiInsieme = true}) {
    final tutte = voci.isNotEmpty && voci.every((v) => scelti.contains(v['chiave']));
    return ExpansionTile(
      initiallyExpanded: voci.isNotEmpty && voci.length <= 50,
      tilePadding: EdgeInsets.zero,
      title: Text('$titolo (${voci.length}, scelti ${voci.where((v) => scelti.contains(v['chiave'])).length})'),
      trailing: voci.isEmpty || !tuttiInsieme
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
        if (voci.length > 500)
          Text('… e altre ${voci.length - 500}: ${tuttiInsieme ? 'usare «Tutti»' : 'compaiono quando si importano le prime'}'),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final nuovi = (anteprima['nuovi'] as List).cast<Map<String, dynamic>>();
    final diversi = (anteprima['diversi'] as List).cast<Map<String, dynamic>>();
    final mancanti = (anteprima['mancanti'] as List?)?.cast<Map<String, dynamic>>();
    String differenze(Map<String, dynamic> v) => [
          'in archivio: ${v['presente']}',
          for (final e in (v['differenze'] as Map).entries)
            '${e.key}: ${_valore((e.value as List).first)} → ${_valore((e.value as List).last)}',
          for (final n in (v['note'] as List? ?? const [])) 'nota: $n',
        ].join('\n');
    final uguali = (anteprima['uguali'] as List).cast<Map<String, dynamic>>();
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Semantics(liveRegion: true, child: Text(anteprima['messaggio'] as String? ?? '')),
      ScaricaTabella(
        titolo: 'Confronto con la banca dati',
        intestazioni: const ['Esito', 'Voce', 'In archivio', 'Differenze'],
        righe: () => [
          for (final (esito, voci) in [('nuovo', nuovi), ('dati mancanti', mancanti ?? const []), ('diverso', diversi), ('uguale', uguali)])
            for (final v in voci)
              [
                esito, v['descrizione'] ?? v['chiave'], v['presente'],
                [
                  for (final e in (v['differenze'] as Map? ?? const {}).entries)
                    '${e.key}: ${_valore((e.value as List).first)} → ${_valore((e.value as List).last)}',
                ].join('; '),
              ],
        ],
      ),
      if (mancanti != null)
        _gruppo(context, 'Dati che mancano in archivio (si aggiungono, nulla si sovrascrive)', mancanti, sceltiDiversi,
            differenze),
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
        mancanti != null
            ? 'Valori diversi: spuntando, il valore di ANAC sostituisce quello in archivio'
            : 'Già presenti ma diversi (da aggiornare solo se spuntati)',
        diversi,
        sceltiDiversi,
        differenze,
        tuttiInsieme: mancanti == null,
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
          AzioneModifica(child: FilledButton.icon(
            onPressed: occupato || _inCorso(ultimo) ? null : () => scarica({'url': _url.text.trim()}),
            icon: const Icon(Icons.cloud_download_outlined),
            label: const Text('Scarica elenco ISTAT'),
          )),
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

// --- Posizioni delle sedi (ANNCSU) -----------------------------------------------------------

/// Posizioni (latitudine e longitudine) delle sedi già presenti, dai numeri civici dell'indirizzario
/// ANNCSU (Agenzia delle Entrate e ISTAT): il server scarica il file della regione e abbina l'indirizzo
/// di ogni sede al civico dello stesso comune (civico esatto, civico più vicino, solo via, non trovata).
/// All'inizio sono spuntate solo le sedi senza posizione con il civico esatto; le sedi che hanno già una
/// posizione si propongono solo a richiesta, con la distanza. «Importa» scrive solo le coordinate.
class PosizioniAnncsuPanel extends StatefulWidget {
  const PosizioniAnncsuPanel({super.key});

  @override
  State<PosizioniAnncsuPanel> createState() => _PosizioniAnncsuPanelState();
}

const _etichetteTipo = {
  'ESATTO': 'Civico esatto',
  'VICINO': 'Civico vicino',
  'VIA': 'Solo via',
  'NON_TROVATA': 'Non trovata',
};

class _PosizioniAnncsuPanelState extends State<PosizioniAnncsuPanel> with _StatoPopola<PosizioniAnncsuPanel> {
  @override
  String get tipologia => 'POSIZIONI';
  @override
  String get nome => 'posizioni';

  final _url = TextEditingController();
  String? _regione;
  List<String> _provinceDisponibili = [];
  final Set<String> _province = {};
  bool _ancheConPosizione = false;
  String? _filtro; // null = tutte
  final Set<String> _scelte = {};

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

  Map<String, dynamic> get _predefiniti => Map<String, dynamic>.from(stato?['predefiniti'] as Map? ?? const {});

  Future<void> _carica() async {
    await caricaStato();
    if (!mounted) return;
    final p = _predefiniti;
    setState(() {
      if (_url.text.isEmpty) _url.text = p['url_anncsu'] as String? ?? '';
      final regione = p['regione_anncsu'] as String?;
      _regione ??= regione == null || regione.isEmpty ? null : regione;
    });
    var disponibili = <String>[];
    try {
      final r = await apiDi(context).get('/api/v1/archivi/popola/riferimenti') as Map<String, dynamic>;
      disponibili = {
        for (final c in (r['comuni'] as List? ?? const []))
          if ((c as Map)['provincia'] case final String sigla when sigla.isNotEmpty) sigla.toUpperCase(),
      }.toList()
        ..sort();
    } catch (_) {
      // senza riferimenti restano le province predefinite
    }
    if (!mounted) return;
    final predefinite = [for (final x in (p['province_anncsu'] as List? ?? const [])) '$x'];
    setState(() {
      _provinceDisponibili = disponibili.isEmpty ? predefinite : disponibili;
      _province
        ..clear()
        ..addAll(predefinite.where(_provinceDisponibili.contains));
    });
  }

  List<Map<String, dynamic>> get _voci => (anteprima?['voci'] as List? ?? const []).cast<Map<String, dynamic>>();

  bool _sceglibile(Map<String, dynamic> v) => v['lat'] != null && v['lon'] != null;

  @override
  Map<String, dynamic> parametriAnteprima() => {'anche_con_posizione': _ancheConPosizione};

  @override
  Future<void> mostraAnteprima() async {
    setState(() => occupato = true);
    try {
      final a = await apiDi(context).post('/api/v1/archivi/popola/posizioni', parametriAnteprima()) as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        anteprima = a;
        _scelte
          ..clear()
          ..addAll([for (final v in _voci) if (v['preselezionata'] == true) v['chiave'] as String]);
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => occupato = false);
    }
  }

  @override
  Future<void> importa() async {
    final conPosizione = _voci.where((v) => _scelte.contains(v['chiave']) && v['ha_posizione'] == true).length;
    if (!await conferma(
        context,
        'Scrivi le posizioni',
        'Si scrivono latitudine e longitudine di ${_scelte.length} sedi'
            '${conPosizione > 0 ? ' ($conPosizione hanno già una posizione, che viene sostituita)' : ''}. '
            'Gli altri dati delle sedi non cambiano e nessuna riga viene cancellata.')) {
      return;
    }
    if (!mounted) return;
    setState(() => occupato = true);
    try {
      final r = await apiDi(context).post('/api/v1/archivi/popola/posizioni', {
        ...parametriAnteprima(),
        'conferma': true,
        'aggiorna': _scelte.toList(),
      }) as Map<String, dynamic>;
      if (!mounted) return;
      mostraMessaggio(context, r['messaggio'] as String);
      setState(() {
        anteprima = r;
        _scelte.clear();
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => occupato = false);
    }
  }

  static String _coordinate(Object? lat, Object? lon) =>
      lat is num && lon is num ? '${lat.toStringAsFixed(6)}, ${lon.toStringAsFixed(6)}' : '—';

  static String _distanza(Object? m) {
    if (m is! num) return '—';
    return m < 1000 ? '${m.round()} m' : '${(m / 1000).toStringAsFixed(1).replaceAll('.', ',')} km';
  }

  String _abbinamento(Map<String, dynamic> v) {
    final parti = <String>[
      _etichetteTipo[v['tipo']] ?? '${v['tipo']}',
      if (v['tipo'] == 'VICINO' && v['differenza'] is num && v['differenza'] != 0)
        'differenza ${(v['differenza'] as num) > 0 ? '+' : ''}${v['differenza']}',
      if (v['via'] == 'parziale') 'via per parole',
      if (v['via'] == 'simile') 'via simile',
    ];
    return parti.join(' · ');
  }

  Widget _sezioneScarica() {
    final regioni = (_predefiniti['regioni_anncsu'] as List? ?? const []).cast<Map>();
    return Sezione(
      titolo: '1. Indirizzario ANNCSU',
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('Numeri civici con le coordinate dell\'Archivio nazionale dei numeri civici delle strade urbane '
            '(Agenzia delle Entrate e ISTAT, aggiornato ogni mese). Il server scarica il file della regione, legge '
            'solo i civici dei comuni delle sedi e abbina l\'indirizzo di ogni sede. L\'elenco delle sedi non cambia: '
            'si aggiornano solo le posizioni.'),
        const SizedBox(height: 8),
        Wrap(spacing: 16, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.end, children: [
          SizedBox(
            width: 260,
            child: DropdownButtonFormField<String>(
              initialValue: _regione,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Regione (file ANNCSU)'),
              items: [
                for (final r in regioni)
                  DropdownMenuItem(value: r['codice'] as String, child: Text('${r['nome']} (${r['codice']})')),
              ],
              onChanged: (v) => setState(() => _regione = v),
            ),
          ),
          SizedBox(
            width: 560,
            child: TextField(
              controller: _url,
              decoration: const InputDecoration(
                  labelText: 'Indirizzo del file', helperText: '{regione} si sostituisce con il codice della regione'),
            ),
          ),
        ]),
        const SizedBox(height: 8),
        Text('Province delle sedi', style: Theme.of(context).textTheme.titleSmall),
        Wrap(spacing: 8, runSpacing: 4, children: [
          for (final p in _provinceDisponibili)
            FilterChip(
              label: Text(p),
              selected: _province.contains(p),
              onSelected: (v) => setState(() => v ? _province.add(p) : _province.remove(p)),
            ),
        ]),
        const SizedBox(height: 8),
        AzioneModifica(child: FilledButton.icon(
          onPressed: occupato || _inCorso(ultimo) || _province.isEmpty
              ? null
              : () => scarica({
                    'url': _url.text.trim().isEmpty ? null : _url.text.trim(),
                    'regione': _regione,
                    'province': _province.toList()..sort(),
                  }),
          icon: const Icon(Icons.cloud_download_outlined),
          label: const Text('Scarica e abbina'),
        )),
        const SizedBox(height: 8),
        statoScaricamento(),
        Text('${(stato!['attribuzioni'] as Map?)?['POSIZIONI'] ?? ''}'
            '${_predefiniti['sistema_anncsu'] != null ? '. Coordinate: ${_predefiniti['sistema_anncsu']}' : ''}',
            style: Theme.of(context).textTheme.bodySmall),
      ]),
    );
  }

  Widget _tabella(List<Map<String, dynamic>> voci) {
    final visibili = voci.where(_sceglibile).map((v) => v['chiave'] as String).toList();
    final tutte = visibili.isNotEmpty && visibili.every(_scelte.contains);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Wrap(spacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('${voci.length} sedi mostrate, ${_scelte.length} spuntate'),
        ScaricaTabella(
          titolo: 'Posizioni delle sedi da ANNCSU',
          intestazioni: const [
            'Codice', 'Sede', 'Indirizzo', 'Comune', 'Indirizzo ANNCSU', 'Abbinamento', 'Latitudine proposta', 'Longitudine proposta',
            'Latitudine attuale', 'Longitudine attuale', 'Distanza (m)', 'Avviso', 'Nota',
          ],
          righe: () => [
            for (final v in voci)
              [v['codice'], v['denominazione'], v['indirizzo'], v['comune'], v['anncsu'], _abbinamento(v), v['lat'], v['lon'],
                v['lat_attuale'], v['lon_attuale'], v['distanza_m'], v['avviso'], v['nota']],
          ],
        ),
        TextButton(
          onPressed: visibili.isEmpty
              ? null
              : () => setState(() => tutte ? _scelte.removeAll(visibili) : _scelte.addAll(visibili)),
          child: Text(tutte ? 'Togli le spunte mostrate' : 'Spunta tutte quelle mostrate'),
        ),
      ]),
      SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: TabellaLettura(DataTable(
          key: const Key('tabella_posizioni'),
          columnSpacing: 16,
          dataRowMaxHeight: 64,
          columns: const [
            DataColumn(label: Text('')),
            DataColumn(label: Text('Sede')),
            DataColumn(label: Text('Indirizzo della sede')),
            DataColumn(label: Text('Indirizzo ANNCSU')),
            DataColumn(label: Text('Abbinamento')),
            DataColumn(label: Text('Coordinate proposte')),
            DataColumn(label: Text('Coordinate attuali')),
            DataColumn(label: Text('Distanza'), numeric: true),
          ],
          rows: [
            for (final v in voci)
              DataRow(cells: [
                DataCell(Checkbox(
                  value: _scelte.contains(v['chiave']),
                  semanticLabel: 'Scrivi la posizione di ${v['codice']}',
                  onChanged: _sceglibile(v)
                      ? (s) => setState(() => s == true ? _scelte.add(v['chiave'] as String) : _scelte.remove(v['chiave']))
                      : null,
                )),
                DataCell(Text('${v['codice']}\n${v['denominazione'] ?? ''}')),
                DataCell(Text('${v['indirizzo'] ?? ''}\n${v['comune'] ?? ''}')),
                DataCell(Tooltip(
                  message: [v['nota'], v['avviso']].whereType<String>().join('\n'),
                  child: Text(v['anncsu'] as String? ?? (v['nota'] as String? ?? '—')),
                )),
                DataCell(Row(mainAxisSize: MainAxisSize.min, children: [
                  if (v['avviso'] != null)
                    Padding(
                      padding: const EdgeInsets.only(right: 4),
                      child: Tooltip(
                          message: v['avviso'] as String,
                          child: Icon(Icons.warning_amber, size: 18, color: Theme.of(context).colorScheme.error)),
                    ),
                  Text(_abbinamento(v)),
                ])),
                DataCell(Text(_coordinate(v['lat'], v['lon']))),
                DataCell(Text(_coordinate(v['lat_attuale'], v['lon_attuale']))),
                DataCell(Text(_distanza(v['distanza_m']))),
              ]),
          ],
        )),
      ),
    ]);
  }

  Widget _sezioneAnteprima() {
    final conteggi = Map<String, dynamic>.from(anteprima?['conteggi'] as Map? ?? const {});
    final voci = [for (final v in _voci) if (_filtro == null || v['tipo'] == _filtro) v];
    return Sezione(
      titolo: '2. Anteprima e importazione',
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('All\'inizio sono spuntate solo le sedi senza posizione con il civico esatto. Le altre si possono '
            'spuntare dopo averle controllate. «Importa» scrive solo latitudine e longitudine delle sedi spuntate: '
            'poi la mappa del patrimonio le mostra.'),
        CheckboxListTile(
          contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading,
          value: _ancheConPosizione,
          title: const Text('Proponi anche per le sedi che hanno già una posizione'),
          subtitle: const Text('Si vede la distanza fra la posizione attuale e quella dell\'ANNCSU'),
          onChanged: (v) {
            setState(() => _ancheConPosizione = v ?? false);
            if (anteprima != null) mostraAnteprima();
          },
        ),
        Wrap(spacing: 8, runSpacing: 8, children: [
          AzioneModifica(child: OutlinedButton.icon(
            onPressed: occupato || righeScaricate == 0 ? null : mostraAnteprima,
            icon: const Icon(Icons.compare_arrows),
            label: const Text('Anteprima'),
          )),
          AzioneModifica(child: FilledButton.icon(
            onPressed: occupato || anteprima == null || _scelte.isEmpty ? null : importa,
            icon: const Icon(Icons.download_done),
            label: Text('Importa (${_scelte.length})'),
          )),
        ]),
        if (anteprima != null) ...[
          const SizedBox(height: 12),
          Semantics(liveRegion: true, child: Text(anteprima!['messaggio'] as String? ?? '')),
          const SizedBox(height: 8),
          Wrap(spacing: 8, runSpacing: 4, children: [
            ChoiceChip(
              label: Text('Tutte (${_voci.length})'),
              selected: _filtro == null,
              onSelected: (_) => setState(() => _filtro = null),
            ),
            for (final e in _etichetteTipo.entries)
              ChoiceChip(
                label: Text('${e.value} (${conteggi[e.key] ?? 0})'),
                selected: _filtro == e.key,
                onSelected: (_) => setState(() => _filtro = e.key),
              ),
          ]),
          const SizedBox(height: 8),
          _tabella(voci),
        ],
      ]),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (stato == null) return attesa();
    return ListView(padding: const EdgeInsets.all(16), children: [_sezioneScarica(), _sezioneAnteprima()]);
  }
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
          AzioneModifica(child: FilledButton.icon(
            onPressed: occupato || _inCorso(ultimo) || _comune == null || z['chiave'] != true
                ? null
                : () => scarica({
                      'comune_id': _comune,
                      'foglio': _foglio.text.trim(),
                      if (_particella.text.trim().isNotEmpty) 'particella': _particella.text.trim(),
                    }),
            icon: const Icon(Icons.cloud_download_outlined),
            label: const Text('Cerca su Zornade'),
          )),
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
  final _testo = TextEditingController();
  bool _ancheNuovi = false;

  Map<String, dynamic>? get _copia => stato?['copia_anac'] as Map<String, dynamic>?;
  @override
  bool get haCopia => _copia != null;
  @override
  Map<String, dynamic> parametriAnteprima() => haCopia && widget.nome == 'contratti' && _ancheNuovi
      ? {'anno': int.tryParse(_anno.text.trim()), 'testo': _testo.text.trim()}
      : {};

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
    _testo.dispose();
    super.dispose();
  }

  /// Con la copia locale (Server MCP → Contratti pubblici) il confronto è immediato e su tutti gli anni.
  Widget _daCopia(bool contratti) => ListView(padding: const EdgeInsets.all(16), children: [
        Sezione(
          titolo: contratti ? 'Contratti di AURA e ANAC' : 'Operatori dei contratti di AURA',
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('Dalla copia dei dati ANAC (${_copia!['cig']} CIG dell\'ente, aggiornata il '
                '${formatData(_copia!['aggiornata_il'])}${_copia!['in_corso'] == true ? ', aggiornamento in corso' : ''}).'),
            const SizedBox(height: 4),
            Text(contratti
                ? 'Confronto per CIG di tutti gli anni. Importi, date e operatore si confrontano solo se il contratto ha un '
                    'solo CIG. ANAC può contenere errori di comunicazione: controllare prima di sostituire un valore.'
                : 'Aggiudicatari ANAC dei CIG presenti in AURA, confrontati per codice fiscale o partita IVA. Importare prima '
                    'gli operatori e poi i contratti, così l\'operatore si può collegare.'),
            if (contratti)
              AzioneModifica(
                  child: CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                controlAffinity: ListTileControlAffinity.leading,
                value: _ancheNuovi,
                title: const Text('Cerca anche i CIG che AURA non ha'),
                subtitle: const Text('Sono i CIG di tutto l\'ente, non solo dell\'ufficio: restringere con l\'oggetto'),
                onChanged: (v) => setState(() {
                  _ancheNuovi = v == true;
                  anteprima = null;
                }),
              )),
            if (contratti && _ancheNuovi)
              Wrap(spacing: 16, runSpacing: 8, children: [
                SizedBox(
                    width: 120,
                    child: TextField(
                        controller: _anno,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(labelText: 'Anno'))),
                SizedBox(
                    width: 360,
                    child: TextField(controller: _testo, decoration: const InputDecoration(labelText: 'Parole dell\'oggetto'))),
              ]),
            const SizedBox(height: 8),
            pulsantiAnteprima(),
            const SizedBox(height: 8),
            Text((stato!['attribuzioni'] as Map?)?[tipologia] as String? ?? '', style: Theme.of(context).textTheme.bodySmall),
          ]),
        ),
      ]);

  @override
  Widget build(BuildContext context) {
    if (stato == null) return attesa();
    final contratti = widget.nome == 'contratti';
    if (haCopia) return _daCopia(contratti);
    return ListView(padding: const EdgeInsets.all(16), children: [
      Sezione(
        titolo: '1. Dati ANAC dell\'ente',
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('CIG pubblicati nell\'anno dalla stazione appaltante (codice fiscale) e loro aggiudicatari, dagli open '
              'data della Banca Dati Nazionale dei Contratti Pubblici. I file di ANAC sono grandi (un file al mese e '
              'l\'archivio degli aggiudicatari): lo scaricamento può durare parecchi minuti. '
              '${contratti ? 'Gli operatori' : 'I contratti'} usano lo stesso scaricamento. Meglio la copia completa: Server '
              'MCP → Contratti pubblici (ANAC) → «Aggiorna ora» tiene tutti gli anni, gli SmartCIG, i CUP e le date.'),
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
          AzioneModifica(child: FilledButton.icon(
            onPressed: occupato || _inCorso(ultimo)
                ? null
                : () => scarica({'anno': int.tryParse(_anno.text.trim()), 'codice_fiscale': _cf.text.trim()}),
            icon: const Icon(Icons.cloud_download_outlined),
            label: const Text('Scarica da ANAC'),
          )),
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

/// Il solo pannello dei contratti ANAC, per i test.
@visibleForTesting
class PannelloAnacProva extends StatelessWidget {
  const PannelloAnacProva({super.key});

  @override
  Widget build(BuildContext context) => const _AnacPanel(nome: 'contratti');
}
