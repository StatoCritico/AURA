import 'dart:async';

import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../comuni.dart';
import '../scarica_tabella.dart';
import 'acdat_collegamenti.dart';
import 'acdat_documenti.dart';
import 'acdat_progetti.dart';
import 'acdat_segnalazioni.dart';
import 'comuni_bim.dart';

/// BIM → ACDat (24/12/2026, progettazione/aura_acdat.md): collegamenti con gli ambienti di condivisione dei dati di altri enti
/// secondo OpenCDE. Ogni ACDat offre parti diverse dello standard: si mostra e si usa solo ciò che AURA ha verificato.
const percorsoAcdat = '$percorsoBim/acdat';

const statiCollegamento = <String, (String, IconData)>{
  'mai': ('Mai verificato', Icons.help_outline),
  'ok': ('Funziona', Icons.check_circle_outline),
  'parziale': ('Funziona in parte', Icons.rule_outlined),
  'da_collegare': ('Serve un account', Icons.link_off),
  'non_raggiungibile': ('Non raggiungibile', Icons.cloud_off_outlined),
  'non_valido': ('Non utilizzabile', Icons.error_outline),
};

Color coloreEsito(BuildContext context, Object? stato) => switch (stato) {
      'ok' || 'si' || 'importato' || 'inviato' || 'allineata' => Colors.green.shade800,
      'non_raggiungibile' || 'non_valido' || 'errore' || 'conflitto' => Theme.of(context).colorScheme.error,
      'parziale' || 'da_collegare' || 'proposto' || 'modificata_qui' => Colors.orange.shade900,
      _ => Theme.of(context).colorScheme.onSurfaceVariant,
    };

Future<List<Riga>> leggiCollegamenti(BuildContext context) async =>
    elencoDi(await apiDi(context).get('$percorsoAcdat/collegamenti'), 'collegamenti');

/// La capacità [chiave] si può usare; [motivoMancante] dice perché no.
bool puo(Riga collegamento, String chiave) => collegamento['attivo'] == true && _capacita(collegamento, chiave)['usabile'] == true;

String motivoMancante(Riga collegamento, String chiave) => collegamento['attivo'] != true
    ? 'Il collegamento è spento'
    : testoDi(_capacita(collegamento, chiave)['motivo']).isEmpty
        ? 'Non ancora verificato'
        : testoDi(_capacita(collegamento, chiave)['motivo']);

Riga _capacita(Riga collegamento, String chiave) =>
    elencoDi(collegamento['capacita']).where((c) => c['chiave'] == chiave).firstOrNull ?? const {};

class AcdatScheda extends StatefulWidget {
  const AcdatScheda({super.key});

  static const schede = [
    Scheda.testo('Collegamenti', suggerimento: 'Gli ACDat dell\'ente e che cosa offrono davvero'),
    Scheda.testo('Progetti', suggerimento: 'I progetti dell\'ACDat associati a sedi e contratti'),
    Scheda.testo('Documenti', suggerimento: 'Documenti e modelli da prendere e da inviare'),
    Scheda.testo('Segnalazioni', suggerimento: 'Segnalazioni BCF scambiate, conflitti, invio'),
    Scheda.testo('Registro', suggerimento: 'Chi ha scambiato che cosa, con chi e con che esito'),
  ];

  @override
  State<AcdatScheda> createState() => _AcdatSchedaState();
}

class _AcdatSchedaState extends State<AcdatScheda> with SingleTickerProviderStateMixin {
  late final TabController _sotto;

  @override
  void initState() {
    super.initState();
    _sotto = TabController(length: AcdatScheda.schede.length, vsync: this, animationDuration: Duration.zero);
  }

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Column(children: [
        BarraSchede(controller: _sotto, aiuto: false, schede: AcdatScheda.schede),
        Expanded(
          child: TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: const [
            CollegamentiAcdat(),
            ProgettiAcdat(),
            DocumentiAcdat(),
            SegnalazioniAcdat(),
            _RegistroAcdat(),
          ]),
        ),
      ]);
}

/// Quando non c'è nessun collegamento: che cos'è e chi lo crea.
class NessunCollegamento extends StatelessWidget {
  const NessunCollegamento({super.key, this.azioni = const []});

  final List<Widget> azioni;

  @override
  Widget build(BuildContext context) => RiquadroAvviso(
        icona: Icons.hub_outlined,
        titolo: 'Nessun ACDat collegato',
        righe: const [
          'L\'ACDat (in inglese CDE) è l\'ambiente dove enti e progettisti si scambiano i documenti di un\'opera. AURA si collega a '
              'quelli che parlano lo standard aperto OpenCDE.',
          'I collegamenti li crea un amministratore. AURA funziona anche senza.',
        ],
        azioni: azioni,
      );
}

/// Il passaggio nelle pagine dell'ACDat: un pulsante apre la scheda del browser (così non la blocca), intanto AURA chiede ogni
/// tre secondi se la persona ha finito. Restituisce l'operazione finita, o null se si rinuncia.
Future<Riga?> passaDallAcdat(BuildContext context, Riga apertura, {required String titolo, required String spiegazione}) =>
    showDialog<Riga>(
      context: context,
      barrierDismissible: false,
      builder: (_) => _Passaggio(apertura: apertura, titolo: titolo, spiegazione: spiegazione),
    );

class _Passaggio extends StatefulWidget {
  const _Passaggio({required this.apertura, required this.titolo, required this.spiegazione});

  final Riga apertura;
  final String titolo;
  final String spiegazione;

  @override
  State<_Passaggio> createState() => _PassaggioState();
}

class _PassaggioState extends State<_Passaggio> {
  Timer? _timer;
  bool _aperto = false;
  bool _chiedo = false;
  String? _errore;

  String get _percorso => '$percorsoAcdat/operazioni/${widget.apertura['operazione']}';

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _apri() async {
    final url = Uri.tryParse(testoDi(widget.apertura['url']));
    if (url == null || !(url.isScheme('https') || url.isScheme('http'))) return setState(() => _errore = 'Indirizzo non valido');
    await launchUrl(url, webOnlyWindowName: '_blank');
    if (!mounted) return;
    setState(() => _aperto = true);
    _timer ??= Timer.periodic(const Duration(seconds: 3), (_) => _controlla());
  }

  Future<void> _controlla() async {
    if (_chiedo) return;
    _chiedo = true;
    try {
      final o = oggettoDi(await apiDi(context).get(_percorso));
      if (!mounted) return;
      switch (o['stato']) {
        case 'pronta' || 'in_corso' || 'fatta':
          Navigator.pop(context, o);
        case 'errore' || 'annullata':
          _timer?.cancel();
          _timer = null;
          setState(() {
            _aperto = false;
            _errore = testoDi(o['errore']).isEmpty ? 'Operazione annullata' : testoDi(o['errore']);
          });
      }
    } catch (_) {
      // rete caduta per un momento: si richiede al prossimo giro
    } finally {
      _chiedo = false;
    }
  }

  Future<void> _rinuncia() async {
    _timer?.cancel();
    final api = apiDi(context);
    Navigator.pop(context);
    try {
      await api.delete(_percorso);
    } catch (_) {
      // già finita o scaduta: non c'è niente da annullare
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(widget.titolo),
        insetPadding: const EdgeInsets.all(16),
        content: SizedBox(
          width: 480,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Text(widget.spiegazione),
              if (_aperto) ...[
                const SizedBox(height: 16),
                const LinearProgressIndicator(semanticsLabel: 'In attesa dell\'ACDat'),
                const SizedBox(height: 8),
                const Text('Finisci nella scheda che si è aperta: AURA se ne accorge da sola.'),
              ],
              if (_errore != null) ...[
                const SizedBox(height: 12),
                Semantics(liveRegion: true, child: Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
              ],
            ]),
          ),
        ),
        actions: [
          TextButton(key: const ValueKey('acdat-rinuncia'), onPressed: _rinuncia, child: Text(_errore == null ? 'Annulla' : 'Chiudi')),
          if (_errore == null)
            FilledButton.icon(
              key: const ValueKey('acdat-apri'),
              onPressed: _apri,
              icon: const Icon(Icons.open_in_new),
              label: Text(_aperto ? 'Apri di nuovo' : 'Apri l\'ACDat'),
            ),
        ],
      );
}

class _RegistroAcdat extends StatefulWidget {
  const _RegistroAcdat();

  @override
  State<_RegistroAcdat> createState() => _RegistroAcdatState();
}

class _RegistroAcdatState extends State<_RegistroAcdat> {
  static const _azioni = {
    'collegamento_creato': 'Collegamento creato',
    'collegamento_modificato': 'Collegamento modificato',
    'collegamento_eliminato': 'Collegamento eliminato',
    'account_collegato': 'Account collegato',
    'account_scollegato': 'Account scollegato',
    'capacita_cambiate': 'Funzioni cambiate',
    'stato_cambiato': 'Stato cambiato',
    'progetto_associato': 'Progetto associato',
    'progetto_modificato': 'Progetto modificato',
    'progetto_tolto': 'Progetto tolto',
    'segnalazioni_lette': 'Segnalazioni lette',
    'segnalazione_inviata': 'Segnalazione inviata',
    'conflitto_risolto': 'Conflitto risolto',
    'versione_nuova': 'Versione nuova trovata',
    'documento_preso': 'Documento preso',
    'documento_inviato': 'Documento inviato',
    'invio_confermato': 'Invio confermato',
  };
  final _righe = <Riga>[];
  late Future<void> _caricamento = _altre();
  bool _finito = false;

  Future<List<Riga>> _pagina(List<Riga> lette) async =>
      elencoDi(await apiDi(context).get('$percorsoAcdat/registro', query: {if (lette.isNotEmpty) 'prima_di': '${lette.last['id']}'}));

  Future<List<Riga>> _tutte() async {
    final lette = [..._righe];
    while (mounted) {
      final r = await _pagina(lette);
      lette.addAll(r);
      if (r.length < 100) break;
    }
    return lette;
  }

  Future<void> _altre() async {
    final r = await _pagina(_righe);
    _righe.addAll(r);
    _finito = r.length < 100;
  }

  static List<String> _dettagli(Riga r) {
    final d = oggettoDi(r['dettaglio']);
    return [
      for (final (chiave, nome) in const [('comparse', 'Ora disponibili'), ('sparite', 'Non più disponibili'), ('campi', 'Campi'), ('file', 'File')])
        if (d[chiave] is List && (d[chiave] as List).isNotEmpty) '$nome: ${vociDi(d[chiave]).join(', ')}',
      if (r['azione'] == 'stato_cambiato') testoDi(d['motivo']),
      if (r['azione'] == 'segnalazioni_lette')
        '${d['create'] ?? 0} nuove, ${d['aggiornate'] ?? 0} aggiornate, ${d['conflitti'] ?? 0} in conflitto',
      if (d['tenuti'] != null) 'Tenuti i dati di ${d['tenuti']}',
      testoDi(d['errore']),
    ].where((x) => x.isNotEmpty).toList();
  }

  @override
  Widget build(BuildContext context) => Caricamento<void>(
        future: _caricamento,
        riprova: () => setState(() => _caricamento = _altre()),
        builder: (context, _) => _righe.isEmpty
            ? const Center(child: Text('Niente ancora: qui resta chi ha scambiato che cosa e con chi.'))
            : ListView(padding: const EdgeInsets.all(16), children: [
                Align(
                  alignment: Alignment.centerRight,
                  child: ScaricaTabella.mappe(titolo: 'Registro degli scambi ACDat', elenco: _righe, limite: _finito ? null : 1, tutte: _tutte, colonne: {
                    'Data': (r) => dataOra(r['creato_il']),
                    'Azione': (r) => _azioni[r['azione']] ?? r['azione'],
                    'Direzione': 'direzione',
                    'Esito': 'esito',
                    'Oggetto': 'oggetto',
                    'Dettagli': (r) => _dettagli(oggettoDi(r)),
                    'Utente': (r) => testoDi(r['utente']).isEmpty ? 'automatico' : r['utente'],
                    'ACDat': 'collegamento',
                    'Destinazione': 'destinazione',
                  }),
                ),
                for (final r in _righe)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    leading: Icon(
                      switch (r['direzione']) {
                        'uscita' => Icons.north_east,
                        'entrata' => Icons.south_west,
                        _ => Icons.info_outline,
                      },
                      color: coloreEsito(context, r['esito'] == 'ok' ? null : r['esito']),
                      semanticLabel: switch (r['direzione']) { 'uscita' => 'In uscita', 'entrata' => 'In entrata', _ => null },
                    ),
                    title: Text('${_azioni[r['azione']] ?? r['azione']}${r['esito'] == 'ok' ? '' : r['esito'] == 'parziale' ? ' (in parte)' : ' – non riuscito'}'),
                    subtitle: Text([
                      if (testoDi(r['oggetto']).isNotEmpty) testoDi(r['oggetto']),
                      ..._dettagli(r),
                      '${dataOra(r['creato_il'])} · ${testoDi(r['utente']).isEmpty ? 'automatico' : r['utente']} · ${testoDi(r['collegamento'])} '
                          '(${testoDi(r['destinazione'])})',
                    ].join('\n')),
                  ),
                if (!_finito)
                  Center(child: TextButton(onPressed: () => setState(() => _caricamento = _altre()), child: const Text('Mostra altre righe'))),
              ]),
      );
}
