import 'dart:async';

import 'package:flutter/material.dart';

import '../../util/scelta_file.dart';
import '../admin/pacchetti.dart';
import '../admin/percorsi.dart';
import '../comune/avviso_costruzione.dart';
import '../comuni.dart';
import '../crediti.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'argomenti.dart';
import 'ccnl_fonte.dart';
import 'cpv_vocabolario.dart';
import 'monitor_convenzioni.dart';
import 'popola_banche_dati.dart';
import 'ricerca_web.dart';
import 'server_mcp.dart';
import 'temi_sorvegliati.dart';
import 'webhook.dart';

/// Archivi (voce di menu `archivi`, progettazione/aura_pacchetti.md): pacchetti di modelli e
/// checklist (la stessa pagina di Amministrazione → Pacchetti), censimento MEF da confrontare con
/// le sedi e il catasto, aggiornamenti delle fonti esterne (di predefinito Normattiva) con
/// "Aggiorna ora" e monitoraggio normativo (temi sorvegliati, avvisi a chi usa la norma), percorsi
/// delle cartelle dell'archivio; per l'assistente specialistico gli elenchi delle fonti per
/// argomento (argomenti.dart) e il motore di ricerca su internet (ricerca_web.dart).
class ArchiviPage extends StatelessWidget {
  const ArchiviPage({super.key, this.scheda});

  /// Scheda da aprire (NavigazioneAura, es. «Server MCP» da BIM → Configurazione).
  final String? scheda;

  @override
  Widget build(BuildContext context) {
    final schede = <(Scheda, Widget)>[
      (const Scheda(Icon(Icons.inventory_2_outlined), 'Pacchetti'), const PacchettiPage()),
      (const Scheda(Icon(Icons.domain_add_outlined), 'Censimento MEF'), const CensimentoMefPanel()),
      (const Scheda(Icon(Icons.cloud_sync_outlined), 'Popola da banche dati'), const PopolaBancheDatiPanel()),
      // sottoschede Fonti, Temi sorvegliati e I miei avvisi normativi (temi_sorvegliati.dart)
      (const Scheda(Icon(Icons.sync), 'Aggiornamenti'),
          const Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Expanded(child: AggiornamentiSchede(fonti: AggiornamentiPanel())),
            CreditiPagina(['normattiva']),
          ])),
      (const Scheda(Icon(Icons.travel_explore), 'Monitor convenzioni'), const MonitorConvenzioniPanel()),
      (const Scheda(Icon(Icons.hub_outlined), 'Server MCP'), const ServerMcpPanel()),
      // AURA – assistente specialistico (10/12/2026): elenchi per argomento e motore di ricerca web
      (const Scheda(Icon(Icons.topic_outlined), 'Argomenti'), const ArgomentiPanel()),
      (const Scheda(Icon(Icons.manage_search), 'Ricerca web'), const RicercaWebPanel()),
      (const Scheda(Icon(Icons.webhook_outlined), 'Webhook'), const WebhookPanel()),
      (
        const Scheda(Icon(Icons.folder_open_outlined), 'Percorsi'),
        ListView(padding: const EdgeInsets.all(16), children: const [PercorsiPanel()]),
      ),
    ];
    // AURA (Gruppi): le schede «Inattivo» per il gruppo dell'utente non ci sono
    final visibili = schedeVisibili(context, 'archivi', schede, (s) => s.$1.testo);
    if (visibili.isEmpty) return const Center(child: Text('Nessuna scheda di Archivi per il tuo gruppo.'));
    final iniziale = visibili.indexWhere((s) => s.$1.testo == scheda);
    return DefaultTabController(
      length: visibili.length,
      initialIndex: iniziale < 0 ? 0 : iniziale,
      child: Column(children: [
        BarraSchede(schede: [for (final s in visibili) s.$1]),
        Expanded(child: TabBarView(children: [
          for (final s in visibili) PermessoScheda.di(context, 'archivi', s.$1.testo, child: s.$2),
        ])),
      ]),
    );
  }
}


// --- utilità ---------------------------------------------------------------------------

String _esito(String? e) => switch (e) {
      'OK' => 'riuscito',
      'PARZIALE' => 'completato con errori',
      'ERRORE' => 'non riuscito',
      final String altro => altro,
      null => '—',
    };

Color _coloreEsito(BuildContext context, String? e) => switch (e) {
      'OK' => Colors.green.shade700,
      'PARZIALE' => Colors.orange.shade800,
      'ERRORE' => Theme.of(context).colorScheme.error,
      _ => Theme.of(context).colorScheme.outline,
    };

String _statoLavoro(String? s) => switch (s) {
      'IN_CODA' => 'in coda',
      'IN_CORSO' => 'in corso',
      'COMPLETATA' => 'concluso',
      'ERRORE' => 'non riuscito',
      _ => s ?? '—',
    };

const _tipiLavoro = {
  'AGGIORNAMENTO': 'Aggiornamento',
  'MEF_SCARICA': 'Scaricamento dal MEF',
  'MEF_CARICA': 'File del MEF caricato',
  'MEF_SEDI': 'Sedi popolate',
  'MEF_CATASTO': 'Catasto popolato',
};

/// Ricarica ogni 5 secondi finché c'è un lavoro in coda o in corso.
mixin _AggiornaFinoAConclusione<T extends StatefulWidget> on State<T> {
  Timer? _timer;

  void controllaLavori(bool inCorso, VoidCallback ricarica) {
    _timer?.cancel();
    if (inCorso) {
      _timer = Timer(const Duration(seconds: 5), () {
        if (mounted) ricarica();
      });
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }
}

// --- Aggiornamenti -----------------------------------------------------------------------

/// Fonti esterne aggiornate da AURA (di predefinito Normattiva, ogni notte): stato dell'ultimo
/// aggiornamento e "Aggiorna ora", che lo mette subito in coda per il worker.
class AggiornamentiPanel extends StatefulWidget {
  const AggiornamentiPanel({super.key});

  @override
  State<AggiornamentiPanel> createState() => _AggiornamentiPanelState();
}

class _AggiornamentiPanelState extends State<AggiornamentiPanel>
    with _AggiornaFinoAConclusione<AggiornamentiPanel> {
  late Future<Map<String, dynamic>> _dati;
  final Set<String> _avvio = {};

  @override
  void initState() {
    super.initState();
    _carica();
  }

  void _carica() {
    setState(() {
      _dati = apiDi(context).get('/api/v1/archivi/fonti').then((v) {
        final dati = v as Map<String, dynamic>;
        final fonti = (dati['fonti'] as List).cast<Map<String, dynamic>>();
        controllaLavori(fonti.any((f) => f['lavoro_in_corso'] != null), _carica);
        return dati;
      });
    });
  }

  Future<void> _aggiornaOra(Map<String, dynamic> fonte) async {
    final id = fonte['id'] as String;
    setState(() => _avvio.add(id));
    try {
      await apiDi(context).post('/api/v1/archivi/fonti/$id/aggiorna');
      if (mounted) mostraMessaggio(context, 'Aggiornamento di ${fonte['nome']} avviato');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _avvio.remove(id));
    }
  }

  Future<void> _attiva(Map<String, dynamic> fonte, bool attiva) async {
    try {
      await apiDi(context).put('/api/v1/archivi/fonti/${fonte['id']}', {'attiva': attiva});
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _elimina(Map<String, dynamic> fonte) async {
    if (!await conferma(context, 'Eliminare la fonte ${fonte['nome']}?', 'Lo storico dei lavori resta.')) return;
    if (!mounted) return;
    try {
      await apiDi(context).delete('/api/v1/archivi/fonti/${fonte['id']}');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _aggiungi(Map<String, dynamic> tipi) async {
    final codice = TextEditingController();
    final nome = TextEditingController();
    final url = TextEditingController();
    final pianificazione = TextEditingController();
    var tipo = 'ALTRO';
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => StatefulBuilder(
        builder: (c, aggiorna) => AlertDialog(
          title: const Text('Nuova fonte'),
          content: SizedBox(
            width: 480,
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              TextField(controller: nome, decoration: const InputDecoration(labelText: 'Nome')),
              TextField(
                controller: codice,
                decoration: const InputDecoration(
                    labelText: 'Codice', helperText: 'lettere minuscole, cifre, - e _ (es. gazzetta)'),
              ),
              TextField(controller: url, decoration: const InputDecoration(labelText: 'Indirizzo del sito')),
              TextField(
                  controller: pianificazione,
                  decoration: const InputDecoration(labelText: 'Quando si aggiorna (facoltativo)')),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: tipo,
                decoration: const InputDecoration(labelText: 'Tipo'),
                items: [
                  for (final e in tipi.entries)
                    DropdownMenuItem(value: e.key, child: Text(e.value as String)),
                ],
                onChanged: (v) => aggiorna(() => tipo = v ?? 'ALTRO'),
              ),
            ]),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
            FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Aggiungi')),
          ],
        ),
      ),
    );
    if (ok != true || !mounted) return;
    try {
      await apiDi(context).post('/api/v1/archivi/fonti', {
        'codice': codice.text.trim(),
        'nome': nome.text.trim(),
        'tipo': tipo,
        if (url.text.trim().isNotEmpty) 'url': url.text.trim(),
        if (pianificazione.text.trim().isNotEmpty) 'pianificazione': pianificazione.text.trim(),
      });
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Caricamento<Map<String, dynamic>>(
      future: _dati,
      riprova: _carica,
      builder: (context, dati) {
        final fonti = (dati['fonti'] as List).cast<Map<String, dynamic>>();
        final tipi = Map<String, dynamic>.from(dati['tipi'] as Map? ?? const {});
        return ListView(padding: const EdgeInsets.all(16), children: [
          Sezione(
            titolo: 'Fonti aggiornate',
            azioni: [
              ScaricaTabella.mappe(titolo: 'Fonti aggiornate', elenco: fonti, colonne: {
                'Nome': 'nome',
                'Tipo': (f) => tipi[f['tipo']] ?? f['tipo'],
                'Indirizzo': 'url',
                'Pianificazione': 'pianificazione',
                'Attiva': 'attiva',
                'Ultima esecuzione': (f) => f['ultima_esecuzione']?['eseguito_il'] ?? f['ultimo_avvio'],
                'Esito': (f) => _esito((f['ultima_esecuzione']?['esito'] ?? f['ultimo_esito']) as String?),
                'Atti modificati': (f) => f['ultima_esecuzione']?['atti_modificati'],
                'Articoli aggiornati': (f) => f['ultima_esecuzione']?['articoli_aggiornati'],
              }),
              IconButton(tooltip: 'Ricarica', onPressed: _carica, icon: const Icon(Icons.refresh)),
              AzioneModifica(child: TextButton.icon(
                  onPressed: () => _aggiungi(tipi), icon: const Icon(Icons.add), label: const Text('Aggiungi'))),
            ],
            child: const Text('Le fonti si aggiornano da sole secondo la loro pianificazione (Normattiva ogni '
                'notte). Con «Aggiorna ora» l\'aggiornamento parte subito, senza aspettare la notte.'),
          ),
          for (final f in fonti) _fonte(context, f),
          const RiquadroCcnl(), // CCNL dell'Archivio del CNEL (20/12/2026)
          const VocabolarioCpvPanel(), // vocabolario CPV (cpv_vocabolario.dart)
        ]);
      },
    );
  }

  Widget _fonte(BuildContext context, Map<String, dynamic> f) {
    final lavoro = f['lavoro_in_corso'] as Map<String, dynamic>?;
    final ultima = f['ultima_esecuzione'] as Map<String, dynamic>?;
    final attiva = f['attiva'] == true;
    final esito = (ultima?['esito'] ?? f['ultimo_esito']) as String?;
    return Sezione(
      titolo: '${f['nome']}${f['predefinita'] == true ? ' (predefinita)' : ''}',
      azioni: [
        if (f['aggiornabile'] == true)
          AzioneModifica(child: FilledButton.icon(
            onPressed: !attiva || lavoro != null || _avvio.contains(f['id']) ? null : () => _aggiornaOra(f),
            icon: const Icon(Icons.play_arrow),
            label: const Text('Aggiorna ora'),
          )),
        Tooltip(
          message: attiva ? 'Attiva: si aggiorna' : 'Disattivata',
          child: AzioneModifica(child: Switch(value: attiva, onChanged: (v) => _attiva(f, v))),
        ),
        if (f['predefinita'] != true)
          AzioneModifica(child: IconButton(tooltip: 'Elimina', onPressed: () => _elimina(f), icon: const IconaElimina())),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (f['descrizione'] != null) Text(f['descrizione'] as String),
        if (f['url'] != null) SelectableText(f['url'] as String),
        Text('Pianificazione: ${f['pianificazione'] ?? 'manuale'}'),
        const SizedBox(height: 8),
        if (lavoro != null)
          Row(children: [
            const SizedBox(
                width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2, semanticsLabel: 'In corso')),
            const SizedBox(width: 8),
            Expanded(child: Text('Aggiornamento ${_statoLavoro(lavoro['stato'] as String?)} '
                '(richiesto il ${formatData(lavoro['created_at'])})')),
          ]),
        if (ultima != null)
          Text(
            'Ultima esecuzione: ${formatData(ultima['eseguito_il'])} · ${_esito(esito)} · '
            '${ultima['atti_modificati']} atti modificati, ${ultima['articoli_aggiornati']} articoli aggiornati',
            style: TextStyle(color: _coloreEsito(context, esito)),
          )
        else if (f['ultimo_avvio'] != null)
          Text('Ultimo avvio: ${formatData(f['ultimo_avvio'])} · ${_esito(f['ultimo_esito'] as String?)}',
              style: TextStyle(color: _coloreEsito(context, f['ultimo_esito'] as String?)))
        else
          const Text('Mai aggiornata.'),
        if ((ultima?['dettaglio'] ?? f['ultimo_messaggio']) case final String dettaglio when dettaglio.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(dettaglio, maxLines: 6, overflow: TextOverflow.ellipsis,
                style: Theme.of(context).textTheme.bodySmall),
          ),
      ]),
    );
  }
}

// --- Censimento MEF ------------------------------------------------------------------------

/// Censimento «Patrimonio della PA» del MEF: si carica il file (o lo si scarica dal sito del MEF)
/// e lo si confronta con le sedi e il catasto REALI: anteprima delle proposte (dati
/// mancanti delle sedi abbinate, unità catastali nuove) e conferma delle voci scelte. Il
/// censimento non crea sedi: quelle non abbinate restano da valutare (il codice NXXX lo decide l'ufficio).
class CensimentoMefPanel extends StatefulWidget {
  const CensimentoMefPanel({super.key});

  @override
  State<CensimentoMefPanel> createState() => _CensimentoMefPanelState();
}

class _CensimentoMefPanelState extends State<CensimentoMefPanel>
    with _AggiornaFinoAConclusione<CensimentoMefPanel> {
  late Future<Map<String, dynamic>> _stato;
  late Future<List<dynamic>> _lavori;
  final _cf = TextEditingController();
  final _anno = TextEditingController();
  bool _inCorso = false;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _cf.dispose();
    _anno.dispose();
    super.dispose();
  }

  void _carica() {
    final api = apiDi(context);
    setState(() {
      _stato = api.get('/api/v1/archivi/mef').then((v) {
        final s = v as Map<String, dynamic>;
        final p = s['predefiniti'] as Map<String, dynamic>;
        if (_cf.text.isEmpty) _cf.text = p['codice_fiscale'] as String;
        if (_anno.text.isEmpty) _anno.text = '${p['anno']}';
        final ultimo = s['ultimo_scaricamento'] as Map<String, dynamic>?;
        controllaLavori(ultimo != null && (ultimo['stato'] == 'IN_CODA' || ultimo['stato'] == 'IN_CORSO'), _carica);
        return s;
      });
      _lavori = api.get('/api/v1/archivi/lavori').then((v) =>
          (v as List).where((l) => (l['tipo'] as String).startsWith('MEF_')).toList());
    });
  }

  int get _annoScelto => int.tryParse(_anno.text.trim()) ?? 2023;

  Future<void> _esegui(Future<dynamic> Function() azione, String Function(dynamic) messaggio) async {
    setState(() => _inCorso = true);
    try {
      final r = await azione();
      if (mounted) mostraMessaggio(context, messaggio(r));
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _inCorso = false);
    }
  }

  Future<void> _caricaFile() async {
    final file = await scegliFile(['zip', 'csv']);
    if (file == null || !mounted) return;
    final api = apiDi(context);
    await _esegui(
      () => api.postMultipart('/api/v1/archivi/mef/carica',
          campi: {'anno': '$_annoScelto', 'codice_fiscale': _cf.text.trim()},
          campoFile: 'file',
          bytes: file.bytes,
          nomeFile: file.name),
      (r) => (r['risultato'] as Map)['messaggio'] as String,
    );
  }

  Future<void> _scarica() async {
    final api = apiDi(context);
    await _esegui(
      () => api.post('/api/v1/archivi/mef/scarica', {'anno': _annoScelto, 'codice_fiscale': _cf.text.trim()}),
      (_) => 'Scaricamento dal sito del MEF avviato',
    );
  }

  Future<void> _popola(String cosa, String titolo) async {
    final api = apiDi(context);
    setState(() => _inCorso = true);
    Map<String, dynamic> anteprima;
    try {
      anteprima = await api.post('/api/v1/archivi/mef/$cosa', {'anno': _annoScelto}) as Map<String, dynamic>;
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return;
    } finally {
      if (mounted) setState(() => _inCorso = false);
    }
    if (!mounted) return;
    final scelte = await showDialog<Set<String>>(
      context: context,
      builder: (c) => _AnteprimaMef(titolo: titolo, cosa: cosa, anteprima: anteprima),
    );
    if (scelte == null || scelte.isEmpty || !mounted) return;
    await _esegui(
      () => api.post('/api/v1/archivi/mef/$cosa', {'anno': _annoScelto, 'conferma': true, 'scelte': scelte.toList()}),
      (r) => r['messaggio'] as String,
    );
  }

  @override
  Widget build(BuildContext context) {
    return Caricamento<Map<String, dynamic>>(
      future: _stato,
      riprova: _carica,
      builder: (context, s) {
        final anni = (s['anni'] as List).cast<Map<String, dynamic>>();
        final tabelle = Map<String, dynamic>.from(s['tabelle'] as Map);
        final p = s['predefiniti'] as Map<String, dynamic>;
        final ultimo = s['ultimo_scaricamento'] as Map<String, dynamic>?;
        final scaricando = ultimo != null && (ultimo['stato'] == 'IN_CODA' || ultimo['stato'] == 'IN_CORSO');
        return ListView(padding: const EdgeInsets.all(16), children: [
          Sezione(
            titolo: '1. Dati del censimento',
            azioni: [
              if (anni.isNotEmpty)
                ScaricaTabella.mappe(titolo: 'Anni del censimento MEF', elenco: anni, colonne: const {
                  'Anno': 'anno', 'Righe': 'righe', 'Fabbricati': 'fabbricati', 'Terreni': 'terreni', 'Amministrazione': 'amministrazione',
                  'Importato il': 'importato_il',
                }),
            ],
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('Immobili dichiarati dalle Pubbliche Amministrazioni al MEF (dati al 31/12/${p['anno']}). '
                  'Per le aziende sanitarie il file è ${p['file']}; si tengono solo le righe dell\'ente.'),
              const SizedBox(height: 8),
              Wrap(spacing: 16, runSpacing: 8, children: [
                SizedBox(
                  width: 220,
                  child: TextField(
                      controller: _cf,
                      decoration: const InputDecoration(labelText: 'Codice fiscale dell\'ente')),
                ),
                SizedBox(
                  width: 120,
                  child: TextField(
                      controller: _anno,
                      keyboardType: TextInputType.number,
                      decoration: const InputDecoration(labelText: 'Anno dei dati')),
                ),
              ]),
              const SizedBox(height: 12),
              Wrap(spacing: 8, runSpacing: 8, children: [
                AzioneModifica(child: FilledButton.icon(
                  onPressed: _inCorso || scaricando ? null : _scarica,
                  icon: const Icon(Icons.cloud_download_outlined),
                  label: const Text('Scarica dal sito del MEF'),
                )),
                AzioneModifica(child: OutlinedButton.icon(
                  onPressed: _inCorso ? null : _caricaFile,
                  icon: const Icon(Icons.upload_file),
                  label: const Text('Carica ZIP o CSV'),
                )),
              ]),
              if (ultimo != null) ...[
                const SizedBox(height: 8),
                Text('Ultimo scaricamento: ${_statoLavoro(ultimo['stato'] as String?)}'
                    '${(ultimo['risultato'] as Map?)?['messaggio'] != null ? ' – ${(ultimo['risultato'] as Map)['messaggio']}' : ''}'
                    '${ultimo['errore'] != null ? ' – ${ultimo['errore']}' : ''}'),
              ],
              const SizedBox(height: 8),
              if (anni.isEmpty)
                const Text('Nessun dato del censimento caricato.')
              else
                for (final a in anni)
                  Text('Anno ${a['anno']}: ${a['righe']} righe (${a['fabbricati']} fabbricati, '
                      '${a['terreni']} terreni) di ${a['amministrazione'] ?? '—'}, importate il '
                      '${formatData(a['importato_il'])}'),
              const SizedBox(height: 4),
              Text(s['attribuzione'] as String, style: Theme.of(context).textTheme.bodySmall),
            ]),
          ),
          Sezione(
            titolo: '2. Confronta con le sedi e il catasto (in archivio)',
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Text('Ogni sede del censimento (compendio o indirizzo) si abbina a una sede in archivio per particella '
                  'catastale o per indirizzo: delle abbinate si propongono solo i dati che mancano (coordinate, '
                  'superficie, comune); le altre restano da valutare, perché le sedi nuove le crea l\'ufficio con il '
                  'loro codice. Le unità catastali delle sedi abbinate che il catasto non ha si propongono come nuove. '
                  'Prima si vede l\'anteprima, poi si confermano le voci scelte.'),
              const SizedBox(height: 12),
              Wrap(spacing: 8, runSpacing: 8, children: [
                AzioneModifica(child: FilledButton.icon(
                  onPressed: _inCorso || anni.isEmpty || tabelle['sedi']?['esiste'] != true
                      ? null
                      : () => _popola('sedi', 'Sedi: proposte dal censimento'),
                  icon: const Icon(Icons.location_city),
                  label: const Text('Confronta sedi'),
                )),
                AzioneModifica(child: FilledButton.icon(
                  onPressed: _inCorso || anni.isEmpty || tabelle['catasto']?['esiste'] != true
                      ? null
                      : () => _popola('catasto', 'Catasto: unità nuove dal censimento'),
                  icon: const Icon(Icons.map_outlined),
                  label: const Text('Confronta catasto'),
                )),
              ]),
              const SizedBox(height: 12),
              for (final e in tabelle.entries) _tabella(context, e.key, Map<String, dynamic>.from(e.value as Map)),
            ]),
          ),
          Sezione(
            titolo: 'Ultime operazioni',
            azioni: [
              ScaricaTabella(
                titolo: 'Operazioni sul censimento MEF',
                intestazioni: const ['Operazione', 'Stato', 'Data', 'Messaggio', 'Errore'],
                righe: () async => [
                  // tutte le operazioni, non solo le ultime 10 a video
                  for (final l in (await apiDi(context).get('/api/v1/archivi/lavori', query: {'righe': 'tutte'}) as List).cast<Map<String, dynamic>>())
                    if ('${l['tipo']}'.startsWith('MEF_'))
                      [_tipiLavoro[l['tipo']] ?? l['tipo'], _statoLavoro(l['stato'] as String?), l['created_at'],
                        (l['risultato'] as Map?)?['messaggio'], l['errore']],
                ],
              ),
            ],
            child: FutureBuilder<List<dynamic>>(
              future: _lavori,
              builder: (context, snap) {
                final lavori = (snap.data ?? const []).cast<Map<String, dynamic>>();
                if (lavori.isEmpty) return const Text('Nessuna operazione.');
                return Column(children: [
                  for (final l in lavori.take(10))
                    ListTile(
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      title: Text('${_tipiLavoro[l['tipo']] ?? l['tipo']} · ${_statoLavoro(l['stato'] as String?)}'),
                      subtitle: Text('${formatData(l['created_at'])}'
                          '${(l['risultato'] as Map?)?['messaggio'] != null ? ' – ${(l['risultato'] as Map)['messaggio']}' : ''}'
                          '${l['errore'] != null ? ' – ${l['errore']}' : ''}'),
                    ),
                ]);
              },
            ),
          ),
        ]);
      },
    );
  }

  Widget _tabella(BuildContext context, String nome, Map<String, dynamic> t) {
    final usate = Map<String, dynamic>.from(t['colonne_usate'] as Map? ?? const {});
    final mancanti = List<String>.from(t['colonne_mancanti'] as List? ?? const []);
    return ExpansionTile(
      tilePadding: EdgeInsets.zero,
      title: Text(t['esiste'] == true
          ? 'Tabella «$nome»: ${usate.length} colonne riconosciute, ${mancanti.length} non presenti'
          : 'Tabella «$nome» in archivio non raggiungibile'),
      children: [
        for (final c in (t['attese'] as List).cast<Map<String, dynamic>>())
          ListTile(
            dense: true,
            leading: Icon(usate.containsKey(c['nome']) ? Icons.check : Icons.remove,
                color: usate.containsKey(c['nome']) ? Colors.green.shade700 : null),
            title: Text('${c['nome']}${usate[c['nome']] != null && usate[c['nome']] != c['nome'] ? ' → ${usate[c['nome']]}' : ''}'),
            subtitle: Text(c['descrizione'] as String),
          ),
      ],
    );
  }
}

/// Anteprima delle proposte del censimento MEF: si spuntano le voci da applicare.
class _AnteprimaMef extends StatefulWidget {
  const _AnteprimaMef({required this.titolo, required this.cosa, required this.anteprima});

  final String titolo;
  final String cosa;
  final Map<String, dynamic> anteprima;

  @override
  State<_AnteprimaMef> createState() => _AnteprimaMefState();
}

class _AnteprimaMefState extends State<_AnteprimaMef> {
  late final List<Map<String, dynamic>> _voci = widget.cosa == 'sedi'
      ? [
          for (final a in (widget.anteprima['abbinate'] as List).cast<Map<String, dynamic>>())
            if ((a['differenze'] as Map).isNotEmpty) a,
        ]
      : (widget.anteprima['nuove'] as List).cast<Map<String, dynamic>>();
  late final Set<String> _scelte = {for (final v in _voci) v['chiave'] as String};

  String _descrizione(Map<String, dynamic> v) {
    if (widget.cosa == 'sedi') {
      final diff = (v['differenze'] as Map).entries.map((e) => '${e.key}: ${(e.value as List).last}').join(', ');
      return '${v['sede']} ← ${v['nome']} (per ${v['criterio']}): $diff';
    }
    final sub = v['subalterno'] != null ? ' sub ${v['subalterno']}' : '';
    return '${v['sede']} ← ${v['comune']} fg ${v['foglio']} part ${v['particella']}$sub (${v['catasto']})';
  }

  @override
  Widget build(BuildContext context) {
    final a = widget.anteprima;
    final altre = widget.cosa == 'sedi'
        ? [for (final n in (a['non_abbinate'] as List).cast<Map<String, dynamic>>()) '${n['nome']} – ${n['comune'] ?? ''}']
        : [
            for (final n in (a['senza_sede'] as List).cast<Map<String, dynamic>>())
              '${n['comune']} fg ${n['foglio']} part ${n['particella']}',
          ];
    return AlertDialog(
      title: Text(widget.titolo),
      content: SizedBox(
        width: 680,
        height: 460,
        child: ListView(children: [
          Text(a['messaggio'] as String? ?? ''),
          AvvisoCostruzione(a['in_costruzione']),
          const SizedBox(height: 8),
          if (_voci.isEmpty) const Text('Nessuna proposta da applicare.'),
          for (final v in _voci)
            CheckboxListTile(
              dense: true,
              value: _scelte.contains(v['chiave']),
              title: Text(_descrizione(v)),
              onChanged: (s) => setState(() => s == true ? _scelte.add(v['chiave'] as String) : _scelte.remove(v['chiave'])),
            ),
          if (altre.isNotEmpty) ...[
            const Divider(),
            Text(widget.cosa == 'sedi'
                ? 'Da valutare (nessuna sede in archivio abbinata): ${altre.length}'
                : 'Unità di sedi non abbinate: ${altre.length}'),
            for (final t in altre.take(50)) Text('· $t', style: Theme.of(context).textTheme.bodySmall),
          ],
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(
          onPressed: _scelte.isEmpty ? null : () => Navigator.pop(context, _scelte),
          child: Text('Applica (${_scelte.length})'),
        ),
      ],
    );
  }
}
