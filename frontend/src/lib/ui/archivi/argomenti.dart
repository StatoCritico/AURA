import 'dart:async';

import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../comune/tabella_scheda.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';

/// Archivi → Argomenti (AURA, 10/12/2026, progettazione/aura_specialistica.md): gli elenchi delle
/// norme e dei documenti (sentenze, pareri, regole tecniche) di ogni argomento dell'assistente
/// specialistico, gestiti come i pacchetti di modelli. Due sottoschede:
/// - «Fonti per argomento»: argomenti con i conteggi e, per quello scelto, la tabella delle fonti
///   con filtri, aggiunta manuale, modifica, conferma delle novità del giro notturno, eliminazione;
/// - «Aggiornamento e distribuzione»: ultimo giro notturno con «Aggiorna ora» e il server di
///   distribuzione degli elenchi (indirizzo, controllo, applicazione della versione nuova).
/// Normativa regionale (11/12/2026): ambito (nazionale, UE, regionale) e regione delle fonti, campi
/// dei bandi (scadenza, stato, destinatari, programma, dotazione) e «Regione dell'ente»
/// (`GET/PUT /specialistica/impostazioni`, regioni da `GET /specialistica/regioni`).
/// API: /api/v1/specialistica.
const _base = '/api/v1/specialistica';

const guidaArgomenti = Guida('Argomenti dell\'assistente', [
  'Ogni argomento dell\'assistente specialistico (Ambiente, Edilizia, Lavori pubblici, Prevenzione incendi, '
      'Energia, Sicurezza, Impianti, Sanità) ha il suo elenco di norme e di documenti: sono le sole fonti normative che l\'assistente '
      'usa quando si sceglie l\'argomento.',
  'Fonti per argomento: a sinistra gli argomenti con i conteggi (norme vigenti e abrogate, documenti, novità da '
      'verificare); a destra la tabella delle fonti dell\'argomento scelto, con i filtri per tipo, stato e testo. '
      '«Vai a scheda» apre la scheda singola della riga scelta.',
  'Origine: «pacchetto» = dall\'elenco distribuito con AURA; «notturno» = novità trovata dal giro notturno sui siti '
      'ufficiali (Corte dei conti, MIT, GSE, Cassazione); «manuale» = aggiunta qui. Le novità del notturno restano '
      '«da verificare» e l\'assistente non le usa finché non si confermano con «Conferma».',
  'Ambito: ogni fonte è nazionale, UE o regionale. Le norme regionali (leggi, regolamenti, delibere di Giunta e '
      'dell\'Assemblea legislativa, determinazioni, circolari, linee guida e piani regionali) stanno negli elenchi '
      'della loro regione; l\'assistente usa quelle della regione scelta nella conversazione. I filtri «Ambito» e '
      '«Regione» restringono la tabella.',
  'Bandi: documenti di tipo «Bando» con scadenza, stato (aperto, in arrivo, chiuso), destinatari, programma e '
      'dotazione; il collegamento alla pagina ufficiale è obbligatorio. L\'assistente usa solo i bandi aperti o in '
      'arrivo rivolti agli enti pubblici e non scaduti; ogni notte quelli scaduti diventano «chiuso».',
  'Le norme abrogate restano nell\'elenco per riconoscere le citazioni vecchie e rimandare alla norma che le '
      'sostituisce, ma l\'assistente non le usa come fonte.',
  'Aggiornamento e distribuzione: ogni notte AURA riscarica i testi vigenti da Normattiva, aggiorna lo stato '
      'vigente/abrogato, cerca le novità (anche gli atti citati nelle pagine dei portali, già confermati), copia gli '
      'atti nella cartella «Normativa» di Amministrazione → Configurazione → Percorsi e controlla il server di distribuzione. '
      '«Aggiorna ora» avvia subito il giro.',
  'Server di distribuzione: se ha una versione degli elenchi più recente di quella installata, AURA la propone; '
      'si applica solo con «Applica aggiornamento», mai da sola.',
  'Regione dell\'ente (in Aggiornamento e distribuzione): la regione in cui opera l\'ente, predefinita '
      'Emilia-Romagna. È la regione con cui parte l\'assistente; nella conversazione se ne può scegliere un\'altra.',
]);

const _tipiNorme = {
  'legge': 'Legge',
  'decreto_legge': 'Decreto-legge',
  'decreto_legislativo': 'Decreto legislativo',
  'dpr': 'D.P.R.',
  'dpcm': 'D.P.C.M.',
  'dm': 'Decreto ministeriale',
  'di': 'Decreto interministeriale',
  'regolamento_ue': 'Regolamento UE',
  'direttiva_ue': 'Direttiva UE',
  'decisione_ue': 'Decisione UE',
  'legge_regionale': 'Legge regionale',
  'regolamento_regionale': 'Regolamento regionale',
  'dgr': 'Delibera di Giunta regionale',
  'delibera_assemblea_legislativa': 'Delibera dell\'Assemblea legislativa',
  'determinazione_regionale': 'Determinazione regionale',
  'piano_regionale': 'Piano regionale',
  'circolare': 'Circolare',
  'linee_guida': 'Linee guida',
  'norma_tecnica': 'Norma tecnica (UNI, CEI, EN)',
};

const _tipiDocumenti = {
  'sentenza_corte_conti': 'Sentenza della Corte dei conti',
  'parere_mit': 'Parere del MIT',
  'regola_tecnica_gse': 'Regola tecnica del GSE',
  'sentenza_cassazione': 'Sentenza della Cassazione',
  'sentenza_consiglio_stato': 'Sentenza del Consiglio di Stato',
  'parere_anac': 'Parere dell\'ANAC',
  'circolare_vvf': 'Circolare dei Vigili del fuoco',
  'prassi': 'Prassi',
  'bando': 'Bando',
};

/// Tipi che sono norme regionali: nel modulo l'ambito diventa «regionale».
const _tipiRegionali = {
  'legge_regionale',
  'regolamento_regionale',
  'dgr',
  'delibera_assemblea_legislativa',
  'determinazione_regionale',
  'piano_regionale',
};

const _tipiUe = {'regolamento_ue', 'direttiva_ue', 'decisione_ue'};

const _ambiti = {'nazionale': 'Nazionale', 'ue': 'UE', 'regionale': 'Regionale'};

const _statiBando = {'aperto': 'Aperto', 'in_arrivo': 'In arrivo', 'chiuso': 'Chiuso'};

/// Destinatari dei bandi proposti nel modulo (altri valori dell'elenco restano).
const _destinatari = {'enti_pubblici': 'Enti pubblici', 'imprese': 'Imprese'};

String _nomeDestinatario(Object? d) => _destinatari[d] ?? '$d'.replaceAll('_', ' ');

/// Regioni da `GET /specialistica/regioni` (codice → nome), nell'ordine dell'API; vuoto se l'API
/// non risponde o non ha la normativa regionale.
Future<Map<String, String>> _leggiRegioni(BuildContext context) async {
  try {
    final v = await apiDi(context).get('$_base/regioni');
    return {
      if (v is List)
        for (final r in v)
          if (r is Map && r['codice'] is String) r['codice'] as String: r['nome'] as String? ?? r['codice'] as String,
    };
  } catch (_) {
    return const {};
  }
}

const _tipi = {..._tipiNorme, ..._tipiDocumenti};

const _stati = {'vigente': 'Vigente', 'abrogato': 'Abrogato', 'da_verificare': 'Da verificare'};

const _origini = {'pacchetto': 'Pacchetto', 'notturno': 'Notturno', 'manuale': 'Manuale'};

const _fontiTesto = {
  'normattiva': 'Normattiva',
  'eurlex': 'EUR-Lex',
  'regione_er': 'Regione Emilia-Romagna',
  'burert': 'BURERT',
  'demetra': 'Demetra',
  'arpae': 'Arpae',
  'fesr_er': 'FESR Emilia-Romagna',
  'gu': 'Gazzetta Ufficiale',
  'vvf': 'Vigili del fuoco',
  'mase': 'MASE',
  'mit': 'MIT',
  'gse': 'GSE',
  'uni': 'UNI',
  'cei': 'CEI',
  'altra': 'Altra',
};

/// "2026-12-10T02:15:00" → "10/12/2026 02:15" (ora locale); solo la data se manca l'ora.
String dataOra(Object? valore) {
  if (valore == null) return '—';
  final testo = valore.toString();
  final d = DateTime.tryParse(testo);
  if (d == null || testo.length <= 10) return formatData(valore);
  final l = d.toLocal();
  String due(int n) => n.toString().padLeft(2, '0');
  return '${due(l.day)}/${due(l.month)}/${l.year} ${due(l.hour)}:${due(l.minute)}';
}

/// Esito di un giro o di un controllo: «riuscito», «completato con errori», «non riuscito».
String _esito(Object? e) => switch ('${e ?? ''}'.toUpperCase()) {
  'OK' || 'RIUSCITO' || 'COMPLETATO' => 'riuscito',
  'PARZIALE' => 'completato con errori',
  'ERRORE' || 'FALLITO' => 'non riuscito',
  'IN_CORSO' || 'IN_CODA' => 'in corso',
  '' => '—',
  _ => '$e',
};

Color _coloreEsito(BuildContext context, Object? e) => switch ('${e ?? ''}'.toUpperCase()) {
  'OK' || 'RIUSCITO' || 'COMPLETATO' => Colors.green.shade700,
  'PARZIALE' => Colors.orange.shade800,
  'ERRORE' || 'FALLITO' => Theme.of(context).colorScheme.error,
  _ => Theme.of(context).colorScheme.onSurfaceVariant,
};

class ArgomentiPanel extends StatelessWidget {
  const ArgomentiPanel({super.key});

  @override
  Widget build(BuildContext context) => const DefaultTabController(
    length: 2,
    child: Column(
      children: [
        BarraSchede(
          schede: [
            Scheda(Icon(Icons.list_alt_outlined), 'Fonti per argomento'),
            Scheda(Icon(Icons.update), 'Aggiornamento e distribuzione'),
          ],
          guida: guidaArgomenti,
        ),
        Expanded(
          child: TabBarView(
            physics: NeverScrollableScrollPhysics(),
            children: [FontiArgomentiPanel(), StatoSpecialisticaPanel()],
          ),
        ),
      ],
    ),
  );
}

// --- Fonti per argomento --------------------------------------------------------------------

class FontiArgomentiPanel extends StatefulWidget {
  const FontiArgomentiPanel({super.key});

  @override
  State<FontiArgomentiPanel> createState() => _FontiArgomentiPanelState();
}

class _FontiArgomentiPanelState extends State<FontiArgomentiPanel> {
  late Future<List<Map<String, dynamic>>> _argomenti;
  Future<List<Map<String, dynamic>>>? _fonti;
  String? _scelto;
  String? _tipo;
  String? _stato;
  String? _ambito;
  String? _regione;

  /// Regioni (codice → nome) e regione dell'ente, per i filtri e il modulo.
  Map<String, String> _regioni = const {};
  String? _regioneEnte;
  final _testo = TextEditingController();
  Timer? _attesaTesto;
  Map<String, dynamic>? _selezionata;

  @override
  void initState() {
    super.initState();
    _caricaArgomenti();
    _caricaRegioni();
  }

  Future<void> _caricaRegioni() async {
    final regioni = await _leggiRegioni(context);
    String? ente;
    try {
      if (!mounted) return;
      final v = await apiDi(context).get('$_base/impostazioni');
      if (v is Map && v['regione'] is String) ente = v['regione'] as String;
    } catch (_) {
      // impostazioni non disponibili
    }
    if (mounted) {
      setState(() {
        _regioni = regioni;
        _regioneEnte = ente;
      });
    }
  }

  @override
  void dispose() {
    _attesaTesto?.cancel();
    _testo.dispose();
    super.dispose();
  }

  void _caricaArgomenti() {
    setState(() {
      _argomenti = apiDi(context).get('$_base/argomenti').then((v) {
        final elenco = [for (final a in v as List) Map<String, dynamic>.from(a as Map)]
          ..sort((a, b) => ((a['ordine'] as num?) ?? 0).compareTo((b['ordine'] as num?) ?? 0));
        if (elenco.isNotEmpty && !elenco.any((a) => a['codice'] == _scelto)) {
          _scelto = elenco.first['codice'] as String;
          // dopo il frame: setState dentro la lettura
          WidgetsBinding.instance.addPostFrameCallback((_) {
            if (mounted) _caricaFonti();
          });
        }
        return elenco;
      });
    });
  }

  void _caricaFonti() {
    final codice = _scelto;
    if (codice == null) return;
    final q = _testo.text.trim();
    setState(() {
      _selezionata = null;
      _fonti = apiDi(context)
          .get(
            '$_base/argomenti/$codice/fonti',
            query: {
              'tipo': ?_tipo,
              'stato': ?_stato,
              'ambito': ?_ambito,
              'regione': ?_regione,
              if (q.isNotEmpty) 'q': q,
            },
          )
          .then((v) => [for (final f in v as List) Map<String, dynamic>.from(f as Map)]);
    });
  }

  /// Dopo una modifica: le fonti e i conteggi degli argomenti.
  void _ricarica() {
    _caricaArgomenti();
    _caricaFonti();
  }

  void _scegli(String codice) {
    if (codice == _scelto) return;
    _scelto = codice;
    _caricaFonti();
  }

  void _cercaTesto(String _) {
    _attesaTesto?.cancel();
    _attesaTesto = Timer(const Duration(milliseconds: 400), () {
      if (mounted) _caricaFonti();
    });
  }

  Future<void> _esegui(Future<void> Function() azione, String fatto) async {
    try {
      await azione();
      if (mounted) mostraMessaggio(context, fatto);
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _aggiungi() async {
    final codice = _scelto;
    if (codice == null) return;
    final dati = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (_) => _FinestraFonte(regioni: _regioni, regionePredefinita: _regione ?? _regioneEnte),
    );
    if (dati == null || !mounted) return;
    final api = apiDi(context);
    await _esegui(() => api.post('$_base/argomenti/$codice/fonti', dati), 'Fonte aggiunta');
  }

  Future<void> _modifica(Map<String, dynamic> fonte) async {
    final dati = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (_) => _FinestraFonte(fonte: fonte, regioni: _regioni, regionePredefinita: _regione ?? _regioneEnte),
    );
    if (dati == null || !mounted) return;
    final api = apiDi(context);
    await _esegui(() => api.put('$_base/fonti/${fonte['id']}', dati), 'Fonte modificata');
  }

  Future<void> _conferma(Map<String, dynamic> fonte) async {
    if (!await conferma(
      context,
      'Confermare la fonte?',
      '«${fonte['estremi'] ?? fonte['titolo']}» è stata trovata dal giro notturno. Confermata, l\'assistente la usa '
          'come fonte dell\'argomento. Controlla prima estremi e collegamento.',
    )) {
      return;
    }
    if (!mounted) return;
    final api = apiDi(context);
    await _esegui(
      () => api.put('$_base/fonti/${fonte['id']}', {
        'confermata': true,
        if (fonte['stato'] == 'da_verificare') 'stato': 'vigente',
      }),
      'Fonte confermata',
    );
  }

  Future<void> _elimina(Map<String, dynamic> fonte) async {
    if (!await conferma(
      context,
      'Eliminare la fonte?',
      '«${fonte['estremi'] ?? fonte['titolo']}» non sarà più usata dall\'assistente. Una fonte del pacchetto può '
          'tornare con il prossimo aggiornamento degli elenchi.',
    )) {
      return;
    }
    if (!mounted) return;
    final api = apiDi(context);
    await _esegui(() => api.delete('$_base/fonti/${fonte['id']}'), 'Fonte eliminata');
  }

  static String _conteggi(Map<String, dynamic> a) {
    final c = a['conteggi'] is Map ? Map<String, dynamic>.from(a['conteggi'] as Map) : const <String, dynamic>{};
    int n(String k) => (c[k] as num?)?.toInt() ?? 0;
    return [
      '${n('vigenti')} vigenti',
      if (n('abrogate') > 0) '${n('abrogate')} abrogate',
      '${n('documenti')} documenti',
      if (n('regionali') > 0) '${n('regionali')} regionali',
      if (n('bandi_aperti') > 0) '${n('bandi_aperti')} bandi aperti',
      if (n('passaggi') > 0) '${n('passaggi')} passaggi',
    ].join(' · ');
  }

  Widget _elencoArgomenti(List<Map<String, dynamic>> argomenti) {
    final tema = Theme.of(context);
    return ListView(
      children: [
        Align(
          alignment: Alignment.centerRight,
          child: ScaricaTabella.mappe(titolo: 'Argomenti', elenco: argomenti, colonne: {
            'Codice': 'codice',
            'Argomento': 'nome',
            for (final (k, t) in const [
              ('vigenti', 'Vigenti'), ('abrogate', 'Abrogate'), ('documenti', 'Documenti'), ('regionali', 'Regionali'),
              ('bandi_aperti', 'Bandi aperti'), ('passaggi', 'Passaggi'), ('da_verificare', 'Da verificare'),
            ])
              t: (a) => (a['conteggi'] as Map?)?[k] ?? 0,
          }),
        ),
        for (final a in argomenti)
          ListTile(
            dense: true,
            selected: a['codice'] == _scelto,
            title: Text(a['nome'] as String? ?? '${a['codice']}'),
            subtitle: Text(_conteggi(a)),
            trailing: switch (((a['conteggi'] as Map?)?['da_verificare'] as num?)?.toInt() ?? 0) {
              0 => null,
              final n => Tooltip(
                message: '$n novità del giro notturno da verificare',
                child: Badge(label: Text('$n'), backgroundColor: tema.colorScheme.tertiary),
              ),
            },
            onTap: () => _scegli(a['codice'] as String),
          ),
      ],
    );
  }

  /// La colonna della regione mostra il nome: dipende dalle regioni lette.
  List<ColonnaTabella> get _colonne => [
    ..._colonnePrima,
    ColonnaTabella(
      'regione',
      'Regione',
      larghezza: 150,
      testo: (r) => _regioni[r['regione']] ?? '${r['regione'] ?? ''}',
    ),
    ..._colonneDopo,
  ];

  static const _colonnePrima = [
    ColonnaTabella('estremi', 'Estremi', larghezza: 240),
    ColonnaTabella('titolo', 'Titolo', larghezza: 340, tipo: TipoColonna.testoLungo),
    ColonnaTabella('tipo', 'Tipo', larghezza: 190, testo: _testoTipo),
    ColonnaTabella('stato', 'Stato', larghezza: 120, testo: _testoStato),
    ColonnaTabella('ambito', 'Ambito', larghezza: 110, testo: _testoAmbito),
  ];

  static const _colonneDopo = [
    ColonnaTabella('scadenza', 'Scadenza', larghezza: 110, testo: _testoScadenza),
    ColonnaTabella('stato_bando', 'Stato del bando', larghezza: 130, testo: _testoStatoBando),
    ColonnaTabella('destinatari', 'Destinatari', larghezza: 180, testo: _testoDestinatari),
    ColonnaTabella('origine', 'Origine', larghezza: 110, testo: _testoOrigine),
    ColonnaTabella('testo_aggiornato_il', 'Aggiornato', larghezza: 140, testo: _testoAggiornato),
    ColonnaTabella('errore', 'Errore', larghezza: 220),
    ColonnaTabella('url', 'Collegamento', larghezza: 260),
    ColonnaTabella('breve', 'Breve', nellElenco: false),
    ColonnaTabella('fonte', 'Fonte del testo', nellElenco: false, testo: _testoFonte),
    ColonnaTabella('sostituito_da', 'Sostituito da', nellElenco: false),
    ColonnaTabella('etichette', 'Etichette', nellElenco: false, testo: _testoEtichette),
    ColonnaTabella('programma', 'Programma', nellElenco: false),
    ColonnaTabella('dotazione', 'Dotazione', nellElenco: false),
    ColonnaTabella('apertura', 'Apertura', nellElenco: false, testo: _testoApertura),
    ColonnaTabella('chiave', 'Chiave', nellElenco: false),
  ];

  static String _testoAmbito(Map<String, dynamic> r) => _ambiti[r['ambito']] ?? '${r['ambito'] ?? ''}';
  static String _testoScadenza(Map<String, dynamic> r) => switch (r['scadenza']) {
    null when r['tipo'] == 'bando' => 'a sportello',
    null => '',
    final v => formatData(v),
  };
  static String _testoApertura(Map<String, dynamic> r) => r['apertura'] == null ? '' : formatData(r['apertura']);
  static String _testoStatoBando(Map<String, dynamic> r) =>
      _statiBando[r['stato_bando']] ?? '${r['stato_bando'] ?? ''}';
  static String _testoDestinatari(Map<String, dynamic> r) =>
      r['destinatari'] is List ? (r['destinatari'] as List).map(_nomeDestinatario).join(', ') : '';

  static String _testoTipo(Map<String, dynamic> r) => _tipi[r['tipo']] ?? '${r['tipo'] ?? ''}';
  static String _testoStato(Map<String, dynamic> r) {
    final s = _stati[r['stato']] ?? '${r['stato'] ?? ''}';
    return r['origine'] == 'notturno' && r['confermata'] != true && r['stato'] != 'da_verificare'
        ? '$s (non confermata)'
        : s;
  }

  static String _testoOrigine(Map<String, dynamic> r) => _origini[r['origine']] ?? '${r['origine'] ?? ''}';
  static String _testoAggiornato(Map<String, dynamic> r) =>
      r['testo_aggiornato_il'] == null ? '' : dataOra(r['testo_aggiornato_il']);
  static String _testoFonte(Map<String, dynamic> r) => _fontiTesto[r['fonte']] ?? '${r['fonte'] ?? ''}';
  static String _testoEtichette(Map<String, dynamic> r) =>
      r['etichette'] is List ? (r['etichette'] as List).join(', ') : '${r['etichette'] ?? ''}';

  static bool _daConfermare(Map<String, dynamic> r) =>
      r['stato'] == 'da_verificare' || (r['origine'] == 'notturno' && r['confermata'] != true);

  Widget _filtroScelta(
    String etichetta,
    String? valore,
    Map<String, String> voci,
    ValueChanged<String?> cambia, {
    double larghezza = 180,
  }) => SizedBox(
    width: larghezza,
    child: DropdownButtonFormField<String?>(
      initialValue: valore,
      isExpanded: true,
      isDense: true,
      decoration: InputDecoration(labelText: etichetta, isDense: true, border: const OutlineInputBorder()),
      items: [
        const DropdownMenuItem<String?>(value: null, child: Text('Tutti')),
        for (final e in voci.entries) DropdownMenuItem<String?>(value: e.key, child: Text(e.value)),
      ],
      onChanged: cambia,
    ),
  );

  Widget _tabella(List<Map<String, dynamic>> argomenti, {required bool conSceltaArgomento}) {
    final sel = _selezionata;
    final url = sel?['url'] as String?;
    return FutureBuilder<List<Map<String, dynamic>>>(
      future: _fonti,
      builder: (context, snap) => TabellaScheda(
        nuovo: AzioneModifica(
            child: FilledButton.tonalIcon(
              onPressed: _scelto == null ? null : _aggiungi,
              icon: const Icon(Icons.add),
              label: const Text('Aggiungi'),
            ),
          ),
        titolo: 'Fonti per argomento',
        // una tabella per argomento: selezione e ordinamento ripartono
        key: ValueKey(_scelto),
        caricamento: _fonti == null || snap.connectionState != ConnectionState.done,
        errore: snap.error,
        riprova: _caricaFonti,
        guida: guidaArgomenti,
        colonne: _colonne,
        righe: snap.data ?? const [],
        vuota: 'Nessuna fonte con questi filtri',
        titoloScheda: (r) => '${r['estremi'] ?? r['titolo'] ?? ''}',
        onSelezione: (r) => setState(() => _selezionata = r),
        filtri: [
          if (conSceltaArgomento)
            _filtroScelta(
              'Argomento',
              _scelto,
              {for (final a in argomenti) a['codice'] as String: a['nome'] as String? ?? '${a['codice']}'},
              (v) {
                if (v != null) _scegli(v);
              },
            ),
          _filtroScelta('Tipo', _tipo, _tipi, (v) {
            _tipo = v;
            _caricaFonti();
          }, larghezza: 220),
          _filtroScelta('Stato', _stato, _stati, (v) {
            _stato = v;
            _caricaFonti();
          }, larghezza: 150),
          _filtroScelta('Ambito', _ambito, _ambiti, (v) {
            _ambito = v;
            _caricaFonti();
          }, larghezza: 140),
          if (_regioni.isNotEmpty)
            _filtroScelta('Regione', _regione, _regioni, (v) {
              _regione = v;
              _caricaFonti();
            }, larghezza: 200),
          SizedBox(
            width: 220,
            child: TextField(
              controller: _testo,
              onChanged: _cercaTesto,
              decoration: const InputDecoration(
                labelText: 'Cerca',
                hintText: 'estremi, titolo, etichette',
                isDense: true,
                prefixIcon: Icon(Icons.search, size: 18),
                border: OutlineInputBorder(),
              ),
            ),
          ),
        ],
        azioni: [
          IconButton(tooltip: 'Ricarica', onPressed: _ricarica, icon: const Icon(Icons.refresh)),
          AzioneModifica(
            child: IconButton(
              tooltip: 'Modifica la fonte selezionata',
              onPressed: sel == null ? null : () => _modifica(sel),
              icon: const Icon(Icons.edit_outlined),
            ),
          ),
          AzioneModifica(
            child: TextButton.icon(
              onPressed: sel == null || !_daConfermare(sel) ? null : () => _conferma(sel),
              icon: const Icon(Icons.verified_outlined),
              label: const Text('Conferma'),
            ),
          ),
          IconButton(
            tooltip: url == null ? 'Nessun collegamento' : 'Apri il collegamento: $url',
            onPressed: url == null || url.isEmpty ? null : () => launchUrl(Uri.parse(url), webOnlyWindowName: '_blank'),
            icon: const Icon(Icons.open_in_new),
          ),
          AzioneModifica(
            child: IconButton(
              tooltip: 'Elimina la fonte selezionata',
              onPressed: sel == null ? null : () => _elimina(sel),
              icon: IconaElimina(attiva: sel != null),
            ),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) => Caricamento<List<Map<String, dynamic>>>(
    future: _argomenti,
    riprova: _caricaArgomenti,
    builder: (context, argomenti) {
      if (argomenti.isEmpty) {
        return const Center(
          child: Padding(
            padding: EdgeInsets.all(24),
            child: Text(
              'Nessun argomento: installa il pacchetto degli elenchi (Pacchetti) o applica '
              'l\'aggiornamento dal server di distribuzione.',
            ),
          ),
        );
      }
      return LayoutBuilder(
        builder: (context, vincoli) {
          if (vincoli.maxWidth < 900) return _tabella(argomenti, conSceltaArgomento: true);
          return Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              SizedBox(width: 260, child: _elencoArgomenti(argomenti)),
              const VerticalDivider(width: 1),
              Expanded(child: _tabella(argomenti, conSceltaArgomento: false)),
            ],
          );
        },
      );
    },
  );
}

/// Aggiunta o modifica di una fonte: restituisce i campi da inviare all'API.
class _FinestraFonte extends StatefulWidget {
  const _FinestraFonte({this.fonte, this.regioni = const {}, this.regionePredefinita});

  final Map<String, dynamic>? fonte;

  /// Regioni (codice → nome) e quella proposta per una nuova fonte regionale.
  final Map<String, String> regioni;
  final String? regionePredefinita;

  @override
  State<_FinestraFonte> createState() => _FinestraFonteState();
}

class _FinestraFonteState extends State<_FinestraFonte> {
  late final Map<String, dynamic> _f = widget.fonte ?? const {};
  late final _campi = {
    for (final k in [
      'chiave', 'estremi', 'titolo', 'breve', 'urn', 'celex', 'url', 'sostituito_da', //
      'scadenza', 'apertura', 'programma', 'dotazione',
    ])
      k: TextEditingController(text: _f[k] == null ? '' : '${_f[k]}'),
  };
  late final _etichette = TextEditingController(
    text: _f['etichette'] is List ? (_f['etichette'] as List).join(', ') : '${_f['etichette'] ?? ''}',
  );
  late String _tipo = _tipi.containsKey(_f['tipo']) ? _f['tipo'] as String : 'decreto_legislativo';
  late String _stato = _stati.containsKey(_f['stato']) ? _f['stato'] as String : 'vigente';
  late String? _fonte = _fontiTesto.containsKey(_f['fonte']) ? _f['fonte'] as String : null;
  late String _ambito = _ambiti.containsKey(_f['ambito']) ? _f['ambito'] as String : _ambitoDelTipo(_tipo);
  late String? _regione = _f['regione'] is String
      ? _f['regione'] as String
      : (_ambito == 'regionale' ? widget.regionePredefinita : null);
  late String _statoBando = _statiBando.containsKey(_f['stato_bando']) ? _f['stato_bando'] as String : 'aperto';
  late final Set<String> _destinatariScelti = _f['destinatari'] is List
      ? {for (final d in _f['destinatari'] as List) '$d'}
      : {'enti_pubblici'};
  String? _errore;

  bool get _nuova => widget.fonte == null;
  bool get _documento => _tipiDocumenti.containsKey(_tipo);
  bool get _bando => _tipo == 'bando';

  static String _ambitoDelTipo(String tipo) =>
      _tipiRegionali.contains(tipo) ? 'regionale' : (_tipiUe.contains(tipo) ? 'ue' : 'nazionale');

  /// Cambiando tipo l'ambito segue le norme regionali e UE.
  void _cambiaTipo(String tipo) {
    setState(() {
      final prima = _ambitoDelTipo(_tipo);
      _tipo = tipo;
      final dopo = _ambitoDelTipo(tipo);
      if (dopo != prima || _ambito == prima) _cambiaAmbito(dopo);
    });
  }

  void _cambiaAmbito(String ambito) {
    _ambito = ambito;
    if (ambito == 'regionale') {
      _regione ??= widget.regionePredefinita;
    } else {
      _regione = null;
    }
  }

  /// Le regioni del menu, con quella della fonte anche se non è nell'elenco.
  Map<String, String> get _vociRegione => {
    ...widget.regioni,
    if (_regione case final r? when !widget.regioni.containsKey(r)) r: r,
  };

  static final _data = RegExp(r'^\d{4}-\d{2}-\d{2}$');

  @override
  void dispose() {
    for (final c in _campi.values) {
      c.dispose();
    }
    _etichette.dispose();
    super.dispose();
  }

  void _salva() {
    String t(String k) => _campi[k]!.text.trim();
    if (t('estremi').isEmpty) {
      setState(() => _errore = 'Gli estremi sono obbligatori');
      return;
    }
    final url = t('url');
    if (url.isNotEmpty && !(Uri.tryParse(url)?.isAbsolute ?? false)) {
      setState(() => _errore = 'Il collegamento deve essere un indirizzo completo (https://…)');
      return;
    }
    if (_documento && url.isEmpty) {
      setState(() => _errore = 'Per sentenze, pareri, regole tecniche e bandi il collegamento è obbligatorio');
      return;
    }
    if (_ambito == 'regionale' && _regione == null) {
      setState(() => _errore = 'Per una fonte regionale scegli la regione');
      return;
    }
    if (_bando) {
      for (final (k, nome) in [('scadenza', 'La scadenza'), ('apertura', 'L\'apertura')]) {
        if (t(k).isNotEmpty && (!_data.hasMatch(t(k)) || DateTime.tryParse(t(k)) == null)) {
          setState(() => _errore = '$nome va scritta come AAAA-MM-GG (es. 2027-03-31)');
          return;
        }
      }
    }
    String? o(String k) => t(k).isEmpty ? null : t(k);
    Navigator.pop(context, <String, dynamic>{
      if (_nuova && t('chiave').isNotEmpty) 'chiave': t('chiave'),
      'tipo': _tipo,
      'estremi': t('estremi'),
      'titolo': o('titolo'),
      'breve': o('breve'),
      'urn': o('urn'),
      'celex': o('celex'),
      'url': o('url'),
      'fonte': _fonte,
      'stato': _stato,
      'sostituito_da': _stato == 'abrogato' ? o('sostituito_da') : null,
      'ambito': _ambito,
      'regione': _ambito == 'regionale' ? _regione : null,
      if (_bando) ...{
        'scadenza': o('scadenza'),
        'apertura': o('apertura'),
        'destinatari': [
          for (final d in _destinatari.keys)
            if (_destinatariScelti.contains(d)) d,
          for (final d in _destinatariScelti)
            if (!_destinatari.containsKey(d)) d,
        ],
        'stato_bando': _statoBando,
        'programma': o('programma'),
        'dotazione': o('dotazione'),
      },
      'etichette': [
        for (final e in _etichette.text.split(','))
          if (e.trim().isNotEmpty) e.trim(),
      ],
    });
  }

  Widget _campo(String k, String etichetta, {String? aiuto, String? esempio, int righe = 1}) => TextField(
    controller: _campi[k],
    minLines: 1,
    maxLines: righe,
    decoration: InputDecoration(labelText: etichetta, helperText: aiuto, hintText: esempio),
  );

  /// Scadenza, apertura, stato, destinatari, programma e dotazione di un bando.
  List<Widget> _campiBando() => [
    Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Expanded(
          child: _campo('scadenza', 'Scadenza', esempio: 'AAAA-MM-GG', aiuto: 'Vuota: a sportello senza data'),
        ),
        const SizedBox(width: 12),
        Expanded(child: _campo('apertura', 'Apertura', esempio: 'AAAA-MM-GG')),
        const SizedBox(width: 12),
        Expanded(
          child: DropdownButtonFormField<String>(
            initialValue: _statoBando,
            decoration: const InputDecoration(labelText: 'Stato del bando'),
            items: [for (final e in _statiBando.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
            onChanged: (v) => setState(() => _statoBando = v ?? _statoBando),
          ),
        ),
      ],
    ),
    Padding(
      padding: const EdgeInsets.only(top: 12),
      child: Wrap(
        spacing: 8,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          const Text('Destinatari:'),
          for (final d in {..._destinatari.keys, ..._destinatariScelti})
            FilterChip(
              label: Text(_nomeDestinatario(d)),
              selected: _destinatariScelti.contains(d),
              onSelected: (v) => setState(() => v ? _destinatariScelti.add(d) : _destinatariScelti.remove(d)),
            ),
        ],
      ),
    ),
    _campo('programma', 'Programma', esempio: 'PR FESR 2021-2027'),
    _campo('dotazione', 'Dotazione', aiuto: 'Testo libero, come nel bando'),
  ];

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text(_nuova ? 'Nuova fonte' : 'Modifica fonte'),
      content: SizedBox(
        width: 620,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              DropdownButtonFormField<String>(
                initialValue: _tipo,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Tipo'),
                items: [
                  for (final e in _tipiNorme.entries) DropdownMenuItem(value: e.key, child: Text('Norma – ${e.value}')),
                  for (final e in _tipiDocumenti.entries)
                    DropdownMenuItem(value: e.key, child: Text('Documento – ${e.value}')),
                ],
                onChanged: (v) {
                  if (v != null) _cambiaTipo(v);
                },
              ),
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: DropdownButtonFormField<String>(
                      key: ValueKey('ambito-$_ambito'),
                      initialValue: _ambito,
                      isExpanded: true,
                      decoration: const InputDecoration(labelText: 'Ambito'),
                      items: [for (final e in _ambiti.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
                      onChanged: (v) => setState(() => _cambiaAmbito(v ?? _ambito)),
                    ),
                  ),
                  if (_ambito == 'regionale') ...[
                    const SizedBox(width: 12),
                    Expanded(
                      child: DropdownButtonFormField<String?>(
                        key: ValueKey('regione-$_regione'),
                        initialValue: _regione,
                        isExpanded: true,
                        decoration: const InputDecoration(labelText: 'Regione'),
                        items: [
                          for (final e in _vociRegione.entries)
                            DropdownMenuItem<String?>(value: e.key, child: Text(e.value)),
                        ],
                        onChanged: (v) => setState(() => _regione = v),
                      ),
                    ),
                  ],
                ],
              ),
              _campo(
                'estremi',
                'Estremi',
                esempio: _documento ? 'Corte dei conti, Sez. … n. …/2026' : 'D.Lgs. 19 agosto 2005, n. 192',
              ),
              _campo('titolo', 'Titolo', righe: 3),
              _campo('breve', 'Descrizione breve'),
              if (_nuova)
                _campo(
                  'chiave',
                  'Chiave (facoltativa)',
                  aiuto: 'Minuscole e trattini, unica nell\'argomento (es. dlgs-2005-192); vuota: la crea AURA',
                ),
              if (!_documento) ...[
                _campo('urn', 'URN di Normattiva', esempio: 'urn:nir:stato:decreto.legislativo:2005-08-19;192'),
                _campo('celex', 'Numero CELEX (atti UE)', esempio: '32010L0031'),
              ],
              _campo(
                'url',
                'Collegamento',
                aiuto: _documento
                    ? 'Obbligatorio: la pagina ufficiale della sentenza, del parere, della regola o del bando'
                    : 'Per gli atti fuori da Normattiva ed EUR-Lex',
              ),
              if (_bando) ..._campiBando(),
              DropdownButtonFormField<String?>(
                initialValue: _fonte,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Fonte del testo'),
                items: [
                  const DropdownMenuItem<String?>(value: null, child: Text('—')),
                  for (final e in _fontiTesto.entries) DropdownMenuItem<String?>(value: e.key, child: Text(e.value)),
                ],
                onChanged: (v) => setState(() => _fonte = v),
              ),
              DropdownButtonFormField<String>(
                initialValue: _stato,
                decoration: const InputDecoration(labelText: 'Stato'),
                items: [for (final e in _stati.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
                onChanged: (v) => setState(() => _stato = v ?? _stato),
              ),
              if (_stato == 'abrogato')
                _campo('sostituito_da', 'Sostituito da', aiuto: 'Estremi o chiave della norma che la sostituisce'),
              TextField(
                controller: _etichette,
                decoration: const InputDecoration(labelText: 'Etichette', helperText: 'Separate da virgole'),
              ),
              if (_errore != null)
                Padding(
                  padding: const EdgeInsets.only(top: 12),
                  child: Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
                ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(onPressed: _salva, child: Text(_nuova ? 'Aggiungi' : 'Salva')),
      ],
    );
  }
}

// --- Aggiornamento e distribuzione -----------------------------------------------------------

class StatoSpecialisticaPanel extends StatefulWidget {
  const StatoSpecialisticaPanel({super.key});

  @override
  State<StatoSpecialisticaPanel> createState() => _StatoSpecialisticaPanelState();
}

class _StatoSpecialisticaPanelState extends State<StatoSpecialisticaPanel> {
  late Future<Map<String, dynamic>> _stato;
  final _url = TextEditingController();
  bool _occupato = false;
  Timer? _timer;
  Map<String, dynamic>? _vivo; // l'ultima lettura fatta in sottofondo durante il giro

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _timer?.cancel();
    _url.dispose();
    super.dispose();
  }

  Future<Map<String, dynamic>> _leggi() async {
    final s = Map<String, dynamic>.from(await apiDi(context).get('$_base/stato') as Map);
    final server = s['server'] is Map ? s['server'] as Map : const {};
    if (_url.text.isEmpty) _url.text = server['url'] as String? ?? '';
    _programma(s);
    return s;
  }

  /// Giro in coda o in corso: si rilegge ogni 5 secondi, senza la rotella e senza perdere la posizione nella pagina.
  void _programma(Map<String, dynamic> s) {
    _timer?.cancel();
    final giro = s['ultimo_giro'] is Map ? s['ultimo_giro'] as Map : null;
    if (!mounted || giro == null || giro['fine'] != null) return;
    _timer = Timer(const Duration(seconds: 5), () async {
      if (!mounted) return;
      try {
        final nuovo = await _leggi();
        if (mounted) setState(() => _vivo = nuovo);
      } catch (_) {
        if (mounted) _programma(s); // rete assente per un momento: si riprova
      }
    });
  }

  void _carica() {
    _timer?.cancel();
    setState(() {
      _vivo = null;
      _stato = _leggi();
    });
  }

  Future<void> _esegui(Future<dynamic> Function() azione, String Function(dynamic) fatto) async {
    setState(() => _occupato = true);
    try {
      final r = await azione();
      if (mounted) mostraMessaggio(context, fatto(r));
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _applica(Map server) async {
    if (!await conferma(
      context,
      'Applicare l\'aggiornamento degli elenchi?',
      'Si scarica la versione ${server['versione_disponibile'] ?? ''} dal server di distribuzione e la si importa '
          'come pacchetto (al posto della ${server['versione_installata'] ?? 'versione installata'}). Le fonti aggiunte '
          'a mano e le novità confermate restano.',
    )) {
      return;
    }
    if (!mounted) return;
    final api = apiDi(context);
    await _esegui(() => api.post('$_base/server/applica'), (_) => 'Aggiornamento degli elenchi applicato');
  }

  static String _durata(int secondi) => secondi < 90
      ? 'meno di 2 minuti'
      : secondi < 5400
          ? 'circa ${(secondi / 60).round()} minuti'
          : 'circa ${(secondi / 3600).toStringAsFixed(1).replaceAll('.', ',')} ore';

  /// Che cosa fa il giro e se avanza (dettagli.avanzamento, scritto dal worker ogni 10 secondi): passo, contatore con
  /// la barra, atto o pagina in lavorazione, esiti finora, tempo che manca al passo, ultimo segno di vita.
  Widget _inCorso(Map<String, dynamic> giro) {
    final tema = Theme.of(context);
    final piccolo = tema.textTheme.bodySmall;
    if (giro['inizio'] == null) {
      return const Row(children: [
        SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2, semanticsLabel: 'In coda')),
        SizedBox(width: 8),
        Expanded(child: Text('Giro in coda: parte entro un minuto, appena il servizio che lo esegue è libero.')),
      ]);
    }
    final dettagli = giro['dettagli'] is Map ? giro['dettagli'] as Map : const {};
    final a = dettagli['avanzamento'] is Map ? dettagli['avanzamento'] as Map : const {};
    final fatti = (a['fatti'] as num?)?.toInt() ?? 0;
    final totale = (a['totale'] as num?)?.toInt() ?? 0;
    final quota = totale > 0 ? (fatti / totale).clamp(0.0, 1.0) : null;
    final conti = a['conti'] is Map ? a['conti'] as Map : const {};
    final battito = DateTime.tryParse('${dettagli['battito'] ?? ''}');
    final inizioPasso = DateTime.tryParse('${a['inizio_passo'] ?? ''}');
    // il tempo si misura fra due ore del server, non con l'orologio del PC
    final trascorsi = battito == null || inizioPasso == null ? 0 : battito.difference(inizioPasso).inSeconds;
    final manca = fatti >= 20 && trascorsi >= 30 && totale > fatti ? (trascorsi / fatti * (totale - fatti)).round() : null;
    const nomi = {'aggiornate': 'aggiornate', 'invariate': 'invariate', 'errori': 'con errori', 'novita': 'novità trovate'};
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text('Giro in corso, iniziato il ${dataOra(giro['inizio'])}'),
      const SizedBox(height: 6),
      Text(
        a['nome'] == null
            ? '${dettagli['fase'] ?? 'Avvio'}'
            : 'Passo ${a['passo']} di ${a['passi']} · ${a['nome']}'
                '${quota == null ? '' : ' · $fatti di $totale (${(quota * 100).floor()}%)'}',
        key: const Key('avanzamento-passo'),
        style: tema.textTheme.titleSmall,
      ),
      const SizedBox(height: 6),
      LinearProgressIndicator(value: quota, minHeight: 8, semanticsLabel: 'Avanzamento del passo'),
      const SizedBox(height: 6),
      if (a['dettaglio'] != null) Text('Ora: ${a['dettaglio']}', style: piccolo, maxLines: 2, overflow: TextOverflow.ellipsis),
      if (conti.isNotEmpty)
        Text([for (final e in conti.entries) '${e.value} ${nomi[e.key] ?? e.key}'].join(' · '), style: piccolo),
      Text(
        [
          if (manca != null) 'Per questo passo mancano ${_durata(manca)}',
          if (battito != null) 'Ultimo segno di vita: ${dataOra(dettagli['battito'])}',
        ].join(' · '),
        style: piccolo,
      ),
    ]);
  }

  /// Dettagli del giro: per argomento o raccoglitore, testo o mappa di valori.
  Widget _dettagli(Object? dettagli) {
    if (dettagli is! Map || dettagli.isEmpty) return const SizedBox.shrink();
    final stile = Theme.of(context).textTheme.bodySmall;
    String testo(Object? v) => switch (v) {
      Map m => [
        for (final e in m.entries) '${e.key}: ${e.value is List ? (e.value as List).join(', ') : e.value}',
      ].join(' · '),
      List l => l.join(', '),
      _ => '$v',
    };
    return ExpansionTile(
      tilePadding: EdgeInsets.zero,
      title: const Text('Dettagli per argomento e raccoglitore'),
      expandedCrossAxisAlignment: CrossAxisAlignment.start,
      children: [
        for (final e in dettagli.entries)
          Padding(
            padding: const EdgeInsets.only(bottom: 4),
            child: Text.rich(
              TextSpan(
                children: [
                  TextSpan(
                    text: '${e.key}: ',
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                  TextSpan(text: testo(e.value)),
                ],
              ),
              style: stile,
            ),
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
    future: _stato,
    riprova: _carica,
    builder: (context, letto) {
      final s = _vivo ?? letto;
      final tema = Theme.of(context);
      final giro = s['ultimo_giro'] is Map ? Map<String, dynamic>.from(s['ultimo_giro'] as Map) : null;
      final server = s['server'] is Map ? Map<String, dynamic>.from(s['server'] as Map) : <String, dynamic>{};
      final web = s['ricerca_web'] is Map ? Map<String, dynamic>.from(s['ricerca_web'] as Map) : null;
      final inCorso = giro != null && giro['fine'] == null; // anche in coda
      final disponibile = server['aggiornamento_disponibile'] == true;
      return ListView(
        padding: const EdgeInsets.all(16),
        children: [
          const RegioneEntePanel(),
          Sezione(
            titolo: 'Aggiornamento notturno',
            azioni: [
              IconButton(tooltip: 'Ricarica', onPressed: _carica, icon: const Icon(Icons.refresh)),
              AzioneModifica(
                child: FilledButton.icon(
                  onPressed: _occupato || inCorso
                      ? null
                      : () => _esegui(() => apiDi(context).post('$_base/aggiorna'), (_) => 'Aggiornamento avviato'),
                  icon: const Icon(Icons.play_arrow),
                  label: const Text('Aggiorna ora'),
                ),
              ),
            ],
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'Ogni notte AURA riscarica da Normattiva i testi vigenti delle norme di tutti gli elenchi, '
                  'aggiorna lo stato vigente/abrogato, cerca le novità sui siti ufficiali (Corte dei conti, pareri '
                  'del MIT, regole tecniche del GSE, Cassazione in materia ambientale) e controlla il server di '
                  'distribuzione. Con «Aggiorna ora» il giro parte subito.',
                ),
                const SizedBox(height: 8),
                if (giro == null)
                  const Text('Nessun giro ancora eseguito.')
                else if (inCorso)
                  _inCorso(giro)
                else
                  Text(
                    'Ultimo giro: ${dataOra(giro['inizio'])} – ${dataOra(giro['fine'])} · ${_esito(giro['esito'])}',
                    style: TextStyle(color: _coloreEsito(context, giro['esito'])),
                  ),
                if (giro != null && !inCorso) _dettagli(giro['dettagli']),
                if (web != null) ...[
                  const SizedBox(height: 8),
                  Text(
                    web['configurata'] == true
                        ? 'Ricerca su internet configurata (${web['provider'] ?? '—'}).'
                        : 'Ricerca su internet non configurata (Archivi → Ricerca web).',
                    style: tema.textTheme.bodySmall,
                  ),
                ],
              ],
            ),
          ),
          Sezione(
            titolo: 'Server di distribuzione degli elenchi',
            azioni: [
              AzioneModifica(
                child: OutlinedButton.icon(
                  onPressed: _occupato || (server['url'] as String? ?? '').isEmpty
                      ? null
                      : () => _esegui(
                          () => apiDi(context).post('$_base/server/controlla'),
                          (_) => 'Controllo del server eseguito',
                        ),
                  icon: const Icon(Icons.network_check),
                  label: const Text('Controlla'),
                ),
              ),
              const SizedBox(width: 8),
              AzioneModifica(
                child: FilledButton.icon(
                  onPressed: _occupato || !disponibile ? null : () => _applica(server),
                  icon: const Icon(Icons.system_update_alt),
                  label: const Text('Applica aggiornamento'),
                ),
              ),
            ],
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'Gli elenchi degli argomenti si distribuiscono come i pacchetti di modelli. Ogni notte AURA '
                  'legge l\'indice del server (indice.json): se c\'è una versione più recente la propone qui e la si '
                  'applica con un clic, mai da sola.',
                ),
                const SizedBox(height: 8),
                Row(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Expanded(
                      child: TextField(
                        controller: _url,
                        decoration: const InputDecoration(
                          labelText: 'Indirizzo del server',
                          hintText: 'https://…/specialistica/',
                          helperText: 'AURA legge <indirizzo>/indice.json; vuoto: nessun controllo',
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    AzioneModifica(
                      child: FilledButton.tonalIcon(
                        onPressed: _occupato
                            ? null
                            : () => _esegui(
                                () => apiDi(context).put('$_base/server', {'url': _url.text.trim()}),
                                (_) => 'Indirizzo salvato',
                              ),
                        icon: const Icon(Icons.save_outlined),
                        label: const Text('Salva'),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                Text('Versione installata: ${server['versione_installata'] ?? '—'}'),
                Text('Versione disponibile: ${server['versione_disponibile'] ?? '—'}'),
                Text('Ultimo controllo: ${dataOra(server['ultimo_controllo'])}'),
                if (disponibile)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Row(
                      children: [
                        Icon(Icons.new_releases_outlined, color: tema.colorScheme.tertiary),
                        const SizedBox(width: 8),
                        const Expanded(
                          child: Text('C\'è una versione più recente degli elenchi: applicala quando vuoi.'),
                        ),
                      ],
                    ),
                  ),
                if (server['errore'] case final String errore when errore.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 4),
                    child: Text('Errore: $errore', style: TextStyle(color: tema.colorScheme.error)),
                  ),
              ],
            ),
          ),
        ],
      );
    },
  );
}

/// «Regione dell'ente»: la regione in cui opera l'ente (`GET/PUT /specialistica/impostazioni`,
/// predefinita Emilia-Romagna), con cui parte l'assistente specialistico.
class RegioneEntePanel extends StatefulWidget {
  const RegioneEntePanel({super.key});

  @override
  State<RegioneEntePanel> createState() => _RegioneEntePanelState();
}

class _RegioneEntePanelState extends State<RegioneEntePanel> {
  late Future<(Map<String, String>, String?)> _dati;
  String? _scelta;
  bool _occupato = false;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  void _carica() {
    setState(() {
      _dati = () async {
        final regioni = await _leggiRegioni(context);
        if (!mounted) return (regioni, null);
        final v = await apiDi(context).get('$_base/impostazioni');
        final regione = v is Map && v['regione'] is String ? v['regione'] as String : null;
        _scelta = regione;
        return (regioni, regione);
      }();
    });
  }

  Future<void> _salva() async {
    final regione = _scelta;
    if (regione == null) return;
    setState(() => _occupato = true);
    try {
      await apiDi(context).put('$_base/impostazioni', {'regione': regione});
      if (mounted) mostraMessaggio(context, 'Regione dell\'ente salvata');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<(Map<String, String>, String?)>(
    future: _dati,
    builder: (context, snap) {
      final (regioni, salvata) = snap.data ?? (const <String, String>{}, null);
      final Widget contenuto;
      if (snap.connectionState != ConnectionState.done) {
        contenuto = const LinearProgressIndicator();
      } else if (snap.hasError || regioni.isEmpty) {
        contenuto = Row(
          children: [
            const Expanded(child: Text('Regioni non disponibili: l\'API non ha ancora la normativa regionale.')),
            IconButton(tooltip: 'Riprova', onPressed: _carica, icon: const Icon(Icons.refresh)),
          ],
        );
      } else {
        contenuto = Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'La regione in cui opera l\'ente: l\'assistente parte da questa e alle norme nazionali e UE '
              'dell\'argomento aggiunge le norme regionali e i bandi aperti agli enti pubblici. Nella conversazione '
              'se ne può scegliere un\'altra.',
            ),
            const SizedBox(height: 8),
            Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                SizedBox(
                  width: 320,
                  child: DropdownButtonFormField<String>(
                    key: ValueKey('regione-ente-$salvata'),
                    initialValue: regioni.containsKey(_scelta) ? _scelta : null,
                    isExpanded: true,
                    decoration: const InputDecoration(labelText: 'Regione dell\'ente'),
                    items: [for (final e in regioni.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
                    onChanged: (v) => setState(() => _scelta = v),
                  ),
                ),
                const SizedBox(width: 8),
                AzioneModifica(
                  child: FilledButton.tonalIcon(
                    onPressed: _occupato || _scelta == null || _scelta == salvata ? null : _salva,
                    icon: const Icon(Icons.save_outlined),
                    label: const Text('Salva la regione'),
                  ),
                ),
              ],
            ),
          ],
        );
      }
      return Sezione(titolo: 'Regione dell\'ente', child: contenuto);
    },
  );
}
