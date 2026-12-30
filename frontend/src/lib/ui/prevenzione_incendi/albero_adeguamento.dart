import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/preferenza.dart';
import '../comuni.dart';
import '../patrimonio/navigazione.dart';
import '../scarica_tabella.dart';

const _percorso = '/api/v1/prevenzione-incendi/adeguamento/albero';
const _chiaveSanitarie = 'aura.prevenzione.albero_sanitarie';
const _chiaveAltre = 'aura.prevenzione.albero_altre';

/// Stati dell'albero, dal peggiore al migliore (gli stessi di common/prevenzione_incendi/albero.py).
enum StatoAntincendio {
  scaduta('scaduta', 'Scaduta', Icons.error_outline, Color(0xFFB3261E), 'Il rinnovo periodico è passato'),
  nonAllineata('non_allineata', 'Non allineata', Icons.report_problem_outlined, Color(0xFF8E24AA),
      'Struttura che non ha raggiunto lo step richiesto, secondo l\'ufficio'),
  inScadenza('in_scadenza', 'In scadenza', Icons.schedule, Color(0xFFC75B00), 'Il rinnovo periodico scade fra poco'),
  inAdeguamento('in_adeguamento', 'In adeguamento', Icons.construction_outlined, Color(0xFF1565C0),
      'Struttura con lavori in corso, adeguata in parte o prossima all\'allineamento'),
  senzaData('senza_data', 'Senza data', Icons.help_outline, Color(0xFF616161),
      'Mancano la data della SCIA e quella del rinnovo'),
  inProgetto('in_progetto', 'In progetto', Icons.edit_note, Color(0xFF00838F), 'Attività prevista, non ancora in esercizio'),
  inRegola('in_regola', 'In regola', Icons.check_circle_outline, Color(0xFF2E7D32),
      'Permesso valido, o struttura adeguata o allineata'),
  nonSoggetta('non_soggetta', 'Non soggetta', Icons.remove_circle_outline, Color(0xFF90A4AE),
      'Struttura non soggetta alla prevenzione incendi');

  const StatoAntincendio(this.chiave, this.etichetta, this.icona, this.colore, this.spiegazione);

  final String chiave;
  final String etichetta;
  final IconData icona;
  final Color colore;
  final String spiegazione;

  static StatoAntincendio di(Object? chiave) => values.firstWhere((s) => s.chiave == chiave, orElse: () => senzaData);

  static StatoAntincendio? peggiore(Iterable<StatoAntincendio> stati) =>
      stati.isEmpty ? null : stati.reduce((a, b) => a.index <= b.index ? a : b);
}

/// Una foglia dell'albero: struttura del documento (con la sua attività 68, se c'è) o attività soggetta.
class FogliaAlbero {
  FogliaAlbero.struttura(this.dati) : struttura = true;
  FogliaAlbero.attivita(this.dati) : struttura = false;

  final Map<String, dynamic> dati;
  final bool struttura;

  bool get sanitaria => dati['sanitaria'] == true;
  StatoAntincendio get stato => StatoAntincendio.di(dati['stato']);
  Map<String, dynamic>? get attivita68 => dati['attivita'] is Map ? dati['attivita'] as Map<String, dynamic> : null;

  String get titolo => struttura ? '${dati['denominazione']}' : '${dati['codice']} – ${dati['descrizione'] ?? dati['attivita']}';

  /// Scadenza più vicina: rinnovo periodico e, per le strutture, prossimo step di legge.
  String? get scadenza => _prima([
        dati['prossimo_rinnovo'] as String?,
        (dati['prossima_legge'] as Map?)?['scadenza'] as String?,
      ]);

  List<String> get avvisi => [
        if (dati['attivita_68_mancante'] == true) 'Attività 68 non censita',
        for (final a in (dati['avvisi'] as List? ?? const [])) '$a',
      ];

  String get dettagli {
    final p = dati;
    final step = p['prossima_legge'] as Map?, passata = p['scaduta_legge'] as Map?;
    return [
      if (struttura) ...[
        '${p['tipologia']}',
        'stato dichiarato: ${p['stato_dichiarato']}',
        if (p['step'] != null) 'step ${p['step']}',
        if (p['percentuale'] != null) '${_numero(p['percentuale'])}% adeguata',
        if (passata != null) 'step ${passata['step']} scaduto il ${_data(passata['scadenza'])}',
        if (step != null) 'step ${step['step']} entro il ${_data(step['scadenza'])}',
      ] else ...[
        if (p['tipo_permesso'] != null || p['data_scia'] != null)
          [p['tipo_permesso'] ?? 'Permesso', if (p['data_scia'] != null) 'del ${_data(p['data_scia'])}'].join(' '),
        if (p['data_rinnovo'] != null) 'rinnovata il ${_data(p['data_rinnovo'])}',
        if (p['data_scia'] == null && p['data_rinnovo'] == null) 'senza date',
      ],
      if (p['padiglione'] != null) 'padiglione ${p['padiglione']}',
    ].join(' · ');
  }
}

class SedeAlbero {
  const SedeAlbero(this.dati, this.foglie);

  final Map<String, dynamic> dati;
  final List<FogliaAlbero> foglie;

  int get id => dati['id'] as int;
  String get nome => '${dati['codice']} – ${dati['denominazione']}';
  StatoAntincendio? get stato => StatoAntincendio.peggiore(foglie.map((f) => f.stato));
  String? get scadenza => _prima(foglie.map((f) => f.scadenza));
  int get avvisi => foglie.where((f) => f.avvisi.isNotEmpty).length;
}

class AmbitoAlbero {
  const AmbitoAlbero(this.dati, this.sedi);

  final Map<String, dynamic> dati;
  final List<SedeAlbero> sedi;

  int get id => dati['id'] as int;
  String get nome => 'Ambito ${dati['numero']} – ${dati['nome']}';
  Iterable<FogliaAlbero> get foglie => sedi.expand((s) => s.foglie);
  StatoAntincendio? get stato => StatoAntincendio.peggiore(foglie.map((f) => f.stato));
}

String _data(Object? iso) {
  final s = '${iso ?? ''}';
  return s.length >= 10 ? '${s.substring(8, 10)}/${s.substring(5, 7)}/${s.substring(0, 4)}' : '–';
}

String _numero(Object? v) => '$v'.replaceFirst(RegExp(r'\.0$'), '').replaceAll('.', ',');

String? _prima(Iterable<String?> date) {
  final d = date.nonNulls.toList()..sort();
  return d.firstOrNull;
}

String _conta(int n, String uno, String molti) => '$n ${n == 1 ? uno : molti}';

Map<StatoAntincendio, int> contaStati(Iterable<FogliaAlbero> foglie) {
  final n = <StatoAntincendio, int>{};
  for (final f in foglie) {
    n[f.stato] = (n[f.stato] ?? 0) + 1;
  }
  return n;
}

/// L'albero con ciò che i filtri lasciano vedere. Una sede senza foglie visibili sparisce; quelle che non ne hanno
/// proprio (chieste con «Sedi senza attività») restano se non si filtra per stato.
List<AmbitoAlbero> alberoVisibile(
  Map<String, dynamic> dati, {
  required bool sanitarie,
  required bool altre,
  int? ambito,
  Set<StatoAntincendio> stati = const {},
  String cerca = '',
}) {
  if (!sanitarie && !altre) return const [];
  final testo = cerca.trim().toLowerCase();
  final uscita = <AmbitoAlbero>[];
  for (final a in (dati['ambiti'] as List).cast<Map<String, dynamic>>()) {
    if (ambito != null && a['id'] != ambito) continue;
    final sedi = <SedeAlbero>[];
    for (final s in (a['sedi'] as List).cast<Map<String, dynamic>>()) {
      if (testo.isNotEmpty && !'${s['codice']} ${s['denominazione']}'.toLowerCase().contains(testo)) continue;
      final tutte = [
        for (final x in s['strutture'] as List) FogliaAlbero.struttura(x as Map<String, dynamic>),
        for (final x in s['attivita'] as List) FogliaAlbero.attivita(x as Map<String, dynamic>),
      ];
      final foglie = [
        for (final f in tutte)
          if ((f.sanitaria ? sanitarie : altre) && (stati.isEmpty || stati.contains(f.stato))) f,
      ];
      if (foglie.isNotEmpty || (tutte.isEmpty && stati.isEmpty)) sedi.add(SedeAlbero(s, foglie));
    }
    if (sedi.isNotEmpty) uscita.add(AmbitoAlbero(a, sedi));
  }
  return uscita;
}

const intestazioniAlbero = [
  'Ambito', 'Codice sede', 'Sede', 'Tipo', 'Struttura o attività', 'Stato', 'Stato dichiarato', 'Step', 'Superficie adeguata %', //
  'Permesso', 'Data SCIA', 'Prossimo rinnovo', 'Prossima scadenza di legge', 'Padiglione', 'Da controllare',
];

/// L'albero visibile da scaricare ([intestazioniAlbero]): una riga per foglia, anche nei rami chiusi.
List<List<Object?>> righeAlbero(List<AmbitoAlbero> ambiti) => [
      for (final a in ambiti)
        for (final s in a.sedi) ...[
          if (s.foglie.isEmpty) [a.nome, s.dati['codice'], s.dati['denominazione'], 'Nessuna attività'],
          for (final f in s.foglie)
            [
              a.nome, s.dati['codice'], s.dati['denominazione'],
              f.struttura ? 'Struttura' : (f.sanitaria ? 'Attività sanitaria' : 'Altra attività'),
              f.struttura && f.attivita68 != null ? '${f.titolo} (attività ${f.attivita68!['codice']})' : f.titolo,
              f.stato.etichetta, f.dati['stato_dichiarato'], f.dati['step'], f.dati['percentuale'],
              (f.attivita68 ?? f.dati)['tipo_permesso'], (f.attivita68 ?? f.dati)['data_scia'], f.dati['prossimo_rinnovo'],
              (f.dati['prossima_legge'] as Map?)?['scadenza'], f.dati['padiglione'], f.avvisi.join(' | '),
            ],
        ],
    ];

/// Filtri e rami aperti: restano quando si passa a un'altra scheda e si torna qui.
class _StatoPagina {
  int? ambito;
  Set<StatoAntincendio> stati = {};
  String cerca = '';
  bool tutte = false;
  final Set<int> ambitiChiusi = {};
  final Set<int> sediAperte = {};
}

/// Albero dell'adeguamento: ambiti → sedi → strutture del documento e attività soggette, con lo stato. Due
/// interruttori mostrano o nascondono le attività sanitarie (n. 68 e strutture) e le altre; stati e numeri dei rami
/// si ricalcolano su ciò che si vede.
class AlberoAdeguamento extends StatefulWidget {
  const AlberoAdeguamento({super.key});

  @override
  State<AlberoAdeguamento> createState() => _AlberoAdeguamentoState();
}

class _AlberoAdeguamentoState extends State<AlberoAdeguamento> {
  static const _identita = 'albero_adeguamento';

  late final _StatoPagina _p;
  late final TextEditingController _cerca;
  late Future<Map<String, dynamic>> _dati;
  late bool _sanitarie;
  late bool _altre;

  @override
  void initState() {
    super.initState();
    final memoria = PageStorage.maybeOf(context);
    final salvato = memoria?.readState(context, identifier: _identita);
    _p = salvato is _StatoPagina ? salvato : _StatoPagina();
    memoria?.writeState(context, _p, identifier: _identita);
    _cerca = TextEditingController(text: _p.cerca);
    _sanitarie = leggiPreferenza(_chiaveSanitarie) != '0';
    _altre = leggiPreferenza(_chiaveAltre) != '0';
    _dati = _carica();
  }

  @override
  void dispose() {
    _cerca.dispose();
    super.dispose();
  }

  Future<Map<String, dynamic>> _carica() => context
      .read<ApiClient>()
      .get(_percorso, query: {if (_p.tutte) 'tutte': '1'})
      .then((r) => r as Map<String, dynamic>);

  void _interruttore({bool? sanitarie, bool? altre}) => setState(() {
        if (sanitarie != null) scriviPreferenza(_chiaveSanitarie, (_sanitarie = sanitarie) ? '1' : '0');
        if (altre != null) scriviPreferenza(_chiaveAltre, (_altre = altre) ? '1' : '0');
      });

  void _vai(String tabella, {int? id, int? sede}) => navigatoreDi(context)
      .vai(tabella, id: id, filtri: {if (sede != null) 'sede_id': '$sede'});

  void _apriSede(SedeAlbero s) =>
      _vai((s.dati['strutture'] as List).isNotEmpty ? 'pi_strutture' : 'sedi_attivita_pi', sede: s.id);

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: () => setState(() => _dati = _carica()),
        builder: (context, d) => LayoutBuilder(builder: (context, spazio) {
          final largo = spazio.maxWidth >= 760;
          List<AmbitoAlbero> vista(Set<StatoAntincendio> stati) => alberoVisibile(d,
              sanitarie: _sanitarie, altre: _altre, ambito: _p.ambito, stati: stati, cerca: _p.cerca);
          final senzaStati = vista(const {});
          final ambiti = _p.stati.isEmpty ? senzaStati : vista(_p.stati);
          final testata = _testata(d, senzaStati, ambiti, largo);
          final righe = _righe(ambiti, largo);
          final vuoto = righe.isEmpty ? _vuoto(d) : null;
          // sul telefono la testata scorre con l'elenco, per lasciargli lo schermo
          final prima = [if (!largo) testata, ?vuoto];
          final elenco = ListView.builder(
            padding: const EdgeInsets.only(bottom: 24),
            itemCount: prima.length + righe.length,
            itemBuilder: (context, i) => i < prima.length ? prima[i] : righe[i - prima.length](),
          );
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (largo) ...[testata, const Divider(height: 1)],
            Expanded(child: elenco),
          ]);
        }),
      );

  Widget _vuoto(Map<String, dynamic> d) {
    final testo = !_sanitarie && !_altre
        ? 'Accendi «Attività sanitarie» o «Altre attività» per vedere l\'albero.'
        : (d['ambiti'] as List).isEmpty
            ? 'Nessuna attività soggetta e nessuna struttura in archivio. Si aggiungono in «Attività soggette» e in '
                '«Piano delle strutture».'
            : 'Nessuna sede con questi filtri.';
    return Padding(padding: const EdgeInsets.all(32), child: Text(testo, textAlign: TextAlign.center));
  }

  // --- testata: interruttori, filtri, riepilogo (che è anche la legenda) ------------------------------------------

  Widget _testata(Map<String, dynamic> d, List<AmbitoAlbero> senzaStati, List<AmbitoAlbero> ambiti, bool largo) {
    final tema = Theme.of(context);
    final foglie = [for (final a in senzaStati) ...a.foglie];
    final viste = [for (final a in ambiti) ...a.foglie];
    final conteggi = contaStati(foglie);
    final sanitarie = viste.where((f) => f.sanitaria).length;
    final avvisi = viste.where((f) => f.avvisi.isNotEmpty).length;
    return Theme(
      data: BarraSecondaria.temaCompatto(tema),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            FilterChip(
              key: const Key('albero-sanitarie'),
              label: const Text('Attività sanitarie'),
              tooltip: 'Attività 68 e strutture del documento di strategia',
              selected: _sanitarie,
              onSelected: (v) => _interruttore(sanitarie: v),
            ),
            FilterChip(
              key: const Key('albero-altre'),
              label: const Text('Altre attività'),
              tooltip: 'Centrali termiche, gruppi elettrogeni, archivi, autorimesse…',
              selected: _altre,
              onSelected: (v) => _interruttore(altre: v),
            ),
            DropdownMenu<int>(
              key: const Key('albero-ambito'),
              width: 190,
              label: const Text('Ambito'),
              initialSelection: _p.ambito ?? 0,
              requestFocusOnTap: false,
              textStyle: const TextStyle(fontSize: 13),
              inputDecorationTheme: const InputDecorationTheme(
                isDense: true,
                border: OutlineInputBorder(),
                contentPadding: EdgeInsets.symmetric(horizontal: 10, vertical: 8),
                constraints: BoxConstraints(maxHeight: 40),
              ),
              dropdownMenuEntries: [
                const DropdownMenuEntry(value: 0, label: 'Tutti'),
                for (final a in (d['ambiti'] as List).cast<Map<String, dynamic>>())
                  DropdownMenuEntry(value: a['id'] as int, label: '${a['numero']} – ${a['nome']}'),
              ],
              onSelected: (v) => setState(() => _p.ambito = (v ?? 0) == 0 ? null : v),
            ),
            SizedBox(
              width: 210,
              child: TextField(
                key: const Key('albero-cerca'),
                controller: _cerca,
                decoration: InputDecoration(
                  prefixIcon: const Icon(Icons.search, size: 18),
                  hintText: 'Cerca una sede',
                  suffixIcon: _p.cerca.isEmpty
                      ? null
                      : IconButton(
                          tooltip: 'Cancella',
                          icon: const Icon(Icons.close, size: 16),
                          onPressed: () => setState(() {
                            _cerca.clear();
                            _p.cerca = '';
                          }),
                        ),
                ),
                onChanged: (v) => setState(() => _p.cerca = v),
              ),
            ),
            FilterChip(
              label: const Text('Sedi senza attività'),
              tooltip: 'Mostra anche gli edifici in uso senza attività soggette',
              selected: _p.tutte,
              onSelected: (v) => setState(() {
                _p.tutte = v;
                _dati = _carica();
              }),
            ),
            TextButton.icon(
              onPressed: () => setState(() {
                _p.ambitiChiusi.clear();
                _p.sediAperte.addAll([for (final a in ambiti) for (final s in a.sedi) s.id]);
              }),
              icon: const Icon(Icons.unfold_more, size: 18),
              label: const Text('Espandi tutto'),
            ),
            TextButton.icon(
              onPressed: () => setState(_p.sediAperte.clear),
              icon: const Icon(Icons.unfold_less, size: 18),
              label: const Text('Comprimi'),
            ),
            ScaricaTabella(
              titolo: 'Adeguamento antincendio',
              attivo: ambiti.isNotEmpty,
              intestazioni: intestazioniAlbero,
              righe: () => righeAlbero(ambiti),
            ),
            IconButton(
              tooltip: 'Aggiorna',
              icon: const Icon(Icons.refresh, size: 20),
              onPressed: () => setState(() => _dati = _carica()),
            ),
          ]),
          const SizedBox(height: 10),
          Text(
            '${_conta(ambiti.fold(0, (n, a) => n + a.sedi.length), 'sede', 'sedi')}, '
            '${_conta(viste.length, 'attività', 'attività')}: $sanitarie sanitarie, ${viste.length - sanitarie} altre'
            '${avvisi > 0 ? '. $avvisi da controllare' : ''}',
            key: const Key('albero-riepilogo'),
            style: tema.textTheme.titleSmall,
          ),
          const SizedBox(height: 6),
          // riepilogo per stato: fa da legenda e da filtro
          Wrap(spacing: 6, runSpacing: 6, children: [
            for (final s in StatoAntincendio.values)
              FilterChip(
                key: Key('albero-stato-${s.chiave}'),
                showCheckmark: false,
                avatar: Icon(s.icona, size: 16, color: s.colore),
                label: Text('${s.etichetta} ${conteggi[s] ?? 0}'),
                tooltip: '${s == StatoAntincendio.inScadenza ? 'Il rinnovo periodico scade entro ${d['giorni']} giorni' : s.spiegazione}. '
                    'Clic: mostra solo queste',
                selected: _p.stati.contains(s),
                onSelected: (v) => setState(() => v ? _p.stati.add(s) : _p.stati.remove(s)),
              ),
          ]),
        ]),
      ),
    );
  }

  // --- righe ------------------------------------------------------------------------------------------------------

  /// Le righe aperte, costruite solo quando entrano nello schermo.
  List<Widget Function()> _righe(List<AmbitoAlbero> ambiti, bool largo) => [
        for (final a in ambiti) ...[
          () => _rigaAmbito(a, largo),
          if (!_p.ambitiChiusi.contains(a.id))
            for (final s in a.sedi) ...[
              () => _rigaSede(s, largo),
              if (_p.sediAperte.contains(s.id))
                for (final f in s.foglie) () => _rigaFoglia(f, largo),
            ],
        ],
      ];

  Widget _rigaAmbito(AmbitoAlbero a, bool largo) {
    final tema = Theme.of(context);
    final aperto = !_p.ambitiChiusi.contains(a.id);
    final conteggi = contaStati(a.foglie);
    final n = a.foglie.length;
    final numeri = [
      for (final s in StatoAntincendio.values)
        if (conteggi[s] != null) '${s.etichetta} ${conteggi[s]}',
    ].join(' · ');
    final barra = Tooltip(
      message: numeri,
      child: ClipRRect(
        borderRadius: BorderRadius.circular(4),
        child: SizedBox(
          height: 10,
          child: Row(children: [
            for (final s in StatoAntincendio.values)
              if (conteggi[s] != null)
                Expanded(
                  flex: conteggi[s]!,
                  child: Container(margin: const EdgeInsets.only(right: 1), color: s.colore),
                ),
          ]),
        ),
      ),
    );
    return Material(
      color: tema.colorScheme.surfaceContainerHighest,
      child: InkWell(
        key: Key('ambito-${a.id}'),
        onTap: () => setState(() => aperto ? _p.ambitiChiusi.add(a.id) : _p.ambitiChiusi.remove(a.id)),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(8, 8, 12, 8),
          child: Row(children: [
            Icon(aperto ? Icons.expand_more : Icons.chevron_right),
            const SizedBox(width: 6),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(a.nome, style: tema.textTheme.titleSmall),
                Text('${_conta(a.sedi.length, 'sede', 'sedi')}, $n attività${n > 0 ? '. $numeri' : ''}',
                    style: tema.textTheme.bodySmall),
                if (!largo && n > 0) Padding(padding: const EdgeInsets.only(top: 6), child: barra),
                if (!largo) _EtichettaStato(a.stato),
              ]),
            ),
            if (largo) ...[
              const SizedBox(width: 12),
              SizedBox(width: 220, child: n > 0 ? barra : null),
              const SizedBox(width: 12),
              SizedBox(width: _larghezzaStato, child: _EtichettaStato(a.stato)),
              const SizedBox(width: _larghezzaScadenza),
            ],
          ]),
        ),
      ),
    );
  }

  Widget _rigaSede(SedeAlbero s, bool largo) {
    final aperta = _p.sediAperte.contains(s.id);
    final avvisi = s.avvisi;
    return _Riga(
      key: Key('sede-${s.id}'),
      rientro: 12,
      largo: largo,
      freccia: s.foglie.isEmpty
          ? const SizedBox(width: 36)
          : IconButton(
              key: Key('apri-sede-${s.id}'),
              tooltip: aperta ? 'Chiudi' : 'Mostra le attività',
              visualDensity: VisualDensity.compact,
              icon: Icon(aperta ? Icons.expand_more : Icons.chevron_right, size: 20),
              onPressed: () => setState(() => aperta ? _p.sediAperte.remove(s.id) : _p.sediAperte.add(s.id)),
            ),
      titolo: s.nome,
      forte: true,
      dettagli: [
        s.foglie.isEmpty ? 'nessuna attività censita' : '${s.foglie.length} attività',
        if (s.dati['dismessa'] == true) 'sede dismessa',
        if (s.dati['in_costruzione'] == true) 'in costruzione',
        if (avvisi > 0) '$avvisi da controllare',
      ].join(' · '),
      stato: s.stato,
      scadenza: s.scadenza,
      suggerimento: (s.dati['strutture'] as List).isNotEmpty
          ? 'Apri la sede nel Piano delle strutture'
          : 'Apri le attività soggette della sede',
      suClic: () => _apriSede(s),
    );
  }

  Widget _rigaFoglia(FogliaAlbero f, bool largo) {
    final tema = Theme.of(context);
    final a68 = f.attivita68;
    final id = f.dati['id'] as int;
    return _Riga(
      key: Key('${f.struttura ? 'struttura' : 'attivita'}-$id'),
      rientro: 52,
      largo: largo,
      freccia: SizedBox(
        width: 30,
        child: Icon(
          f.struttura ? Icons.local_hospital_outlined : (f.sanitaria ? Icons.medical_services_outlined : Icons.local_fire_department_outlined),
          size: 18,
          color: tema.colorScheme.onSurfaceVariant,
          semanticLabel: f.struttura ? 'Struttura' : (f.sanitaria ? 'Attività sanitaria' : 'Altra attività'),
        ),
      ),
      titolo: f.titolo,
      dettagli: f.dettagli,
      stato: f.stato,
      scadenza: f.scadenza,
      suggerimento: f.struttura ? 'Apri nel Piano delle strutture' : 'Apri in Attività soggette',
      suClic: () => _vai(f.struttura ? 'pi_strutture' : 'sedi_attivita_pi', id: id),
      sotto: [
        if (a68 != null)
          InkWell(
            key: Key('attivita-${a68['id']}'),
            onTap: () => _vai('sedi_attivita_pi', id: a68['id'] as int),
            child: Text(
              'Attività ${a68['codice']}: ${FogliaAlbero.attivita(a68).dettagli}'
              '${a68['prossimo_rinnovo'] == null ? '' : ' · rinnovo entro il ${_data(a68['prossimo_rinnovo'])}'}',
              style: tema.textTheme.bodySmall?.copyWith(color: tema.colorScheme.primary),
            ),
          ),
        for (final a in f.avvisi)
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Icon(Icons.warning_amber_outlined, size: 14, color: StatoAntincendio.inScadenza.colore),
            const SizedBox(width: 4),
            Expanded(child: Text(a, style: tema.textTheme.bodySmall)),
          ]),
      ],
    );
  }
}

const _larghezzaStato = 140.0;
const _larghezzaScadenza = 96.0;

/// Icona e nome dello stato: il colore non è mai da solo.
class _EtichettaStato extends StatelessWidget {
  const _EtichettaStato(this.stato);

  final StatoAntincendio? stato;

  @override
  Widget build(BuildContext context) {
    final s = stato;
    if (s == null) return const SizedBox.shrink();
    return Row(mainAxisSize: MainAxisSize.min, children: [
      Icon(s.icona, size: 16, color: s.colore),
      const SizedBox(width: 4),
      Flexible(child: Text(s.etichetta, style: Theme.of(context).textTheme.bodySmall)),
    ]);
  }
}

class _Riga extends StatelessWidget {
  const _Riga({
    super.key,
    required this.rientro,
    required this.largo,
    required this.freccia,
    required this.titolo,
    required this.dettagli,
    required this.stato,
    required this.scadenza,
    required this.suggerimento,
    required this.suClic,
    this.forte = false,
    this.sotto = const [],
  });

  final double rientro;
  final bool largo;
  final bool forte;
  final Widget freccia;
  final String titolo;
  final String dettagli;
  final StatoAntincendio? stato;
  final String? scadenza;
  final String suggerimento;
  final VoidCallback suClic;
  final List<Widget> sotto;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final piccolo = tema.textTheme.bodySmall;
    return DecoratedBox(
      decoration: BoxDecoration(border: Border(bottom: BorderSide(color: tema.dividerColor.withValues(alpha: 0.4)))),
      child: InkWell(
        onTap: suClic,
        child: Padding(
          padding: EdgeInsets.fromLTRB(largo ? rientro : rientro / 2, 5, 12, 5),
          child: Row(crossAxisAlignment: sotto.isEmpty ? CrossAxisAlignment.center : CrossAxisAlignment.start, children: [
            freccia,
            const SizedBox(width: 4),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Tooltip(
                  message: suggerimento,
                  child: Text(titolo,
                      maxLines: 2, // il testo dell'Allegato I può essere lungo
                      overflow: TextOverflow.ellipsis,
                      style: forte ? const TextStyle(fontWeight: FontWeight.w500) : null),
                ),
                if (dettagli.isNotEmpty) Text(dettagli, style: piccolo?.copyWith(color: tema.colorScheme.onSurfaceVariant)),
                ...sotto,
                if (!largo)
                  Wrap(spacing: 10, children: [
                    _EtichettaStato(stato),
                    if (scadenza != null) Text('scadenza ${_data(scadenza)}', style: piccolo),
                  ]),
              ]),
            ),
            if (largo) ...[
              const SizedBox(width: 12),
              SizedBox(width: _larghezzaStato, child: _EtichettaStato(stato)),
              SizedBox(
                width: _larghezzaScadenza,
                child: scadenza == null
                    ? null
                    : Tooltip(
                        message: 'Scadenza più vicina: rinnovo periodico o step di legge',
                        child: Text(_data(scadenza), style: piccolo, textAlign: TextAlign.right),
                      ),
              ),
            ],
          ]),
        ),
      ),
    );
  }
}
