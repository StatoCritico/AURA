import 'package:flutter/material.dart';

import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../crediti.dart';
import '../scarica_tabella.dart';

/// Amministrazione → Riservatezza (AURA, progettazione/aura_riservatezza.md): modalità del controllo
/// delle uscite verso l'esterno dell'ente (la cambia solo l'amministratore), stato dei modelli
/// interno ed esterno (sola lettura: si configurano nel file .env), prova del riconoscitore dei dati
/// sensibili e ultime righe del registro delle uscite (mai il contenuto). C4: interruttore della
/// pseudonimizzazione dei testi inviati al modello esterno (solo l'amministratore) e prova «testo →
/// testo pseudonimizzato» (nulla si salva). API: /api/v1/riservatezza.
class RiservatezzaPage extends StatefulWidget {
  const RiservatezzaPage({super.key});

  @override
  State<RiservatezzaPage> createState() => _RiservatezzaPageState();
}

class _RiservatezzaPageState extends State<RiservatezzaPage> {
  late Future<Map<String, dynamic>> _stato;
  late Future<List<Map<String, dynamic>>> _uscite;
  final _testoProva = TextEditingController();
  final _nomiProva = TextEditingController();
  Map<String, dynamic>? _esitoProva;
  Map<String, dynamic>? _esitoPseudonimi;
  String? _esito;
  String? _tipo;
  int _giorni = 30;
  bool _salvataggio = false;

  static const _esiti = {
    'consenti': 'Consentite',
    'chiedi': 'Da confermare',
    'blocca': 'Bloccate',
    'confermato': 'Confermate',
  };
  static const _tipi = {'LLM': 'Modello esterno', 'MCP': 'Server MCP', 'HTTP': 'Altri servizi'};

  @override
  void initState() {
    super.initState();
    _carica();
    _caricaUscite();
  }

  @override
  void dispose() {
    _testoProva.dispose();
    _nomiProva.dispose();
    super.dispose();
  }

  void _carica() {
    setState(() {
      _stato = apiDi(context).get('/api/v1/riservatezza').then((v) => v as Map<String, dynamic>);
    });
  }

  /// Le uscite con i filtri: le ultime 100 a video, fino a 10.000 da scaricare.
  Future<List<Map<String, dynamic>>> _leggiUscite({int limite = 100}) => apiDi(context).get('/api/v1/riservatezza/uscite', query: {
        'giorni': '$_giorni',
        'esito': ?_esito,
        'tipo': ?_tipo,
        'limite': '$limite',
      }).then((v) => ((v as Map)['uscite'] as List).cast<Map<String, dynamic>>());

  static List<List<Object?>> _foglioUscite(List<Map<String, dynamic>> uscite) => [
        for (final u in uscite)
          [u['data'], _esiti[u['esito']] ?? u['esito'], u['destinazione'], u['contesto'], u['utente'] ?? 'lavoro automatico',
            (u['categorie'] as List).join(', '), u['motivo']],
      ];

  void _caricaUscite() {
    setState(() {
      _uscite = _leggiUscite();
      // se lo stato non si carica l'elenco non viene mostrato: il suo errore non resta senza gestione
      _uscite.ignore();
    });
  }

  Future<void> _cambiaModalita(String modalita, String attuale) async {
    if (modalita == attuale) return;
    final piuAperta = const ['rigida', 'bilanciata', 'aperta'].indexOf(modalita) >
        const ['rigida', 'bilanciata', 'aperta'].indexOf(attuale);
    if (!await conferma(
      context,
      'Modalità $modalita',
      piuAperta
          ? 'Con una modalità meno rigida escono verso l\'esterno più contenuti. La modifica è registrata. Continuare?'
          : 'La modifica è registrata. Continuare?',
    )) {
      return;
    }
    if (!mounted) return;
    setState(() => _salvataggio = true);
    try {
      await apiDi(context).put('/api/v1/riservatezza/modalita', {'modalita': modalita});
      if (!mounted) return;
      mostraMessaggio(context, 'Modalità salvata');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _salvataggio = false);
    }
  }

  Future<void> _prova() async {
    if (_testoProva.text.trim().isEmpty) return;
    try {
      final r = await apiDi(context).post('/api/v1/riservatezza/prova', {'testo': _testoProva.text})
          as Map<String, dynamic>;
      if (mounted) setState(() => _esitoProva = r);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// [attiva] null: torna alla scelta predefinita dell'installazione.
  Future<void> _cambiaPseudonimi(bool? attiva) async {
    if (attiva == false &&
        !await conferma(
          context,
          'Disattivare la pseudonimizzazione',
          'I testi che il controllo delle uscite consente andranno al modello esterno con i dati personali in '
              'chiaro. La modifica è registrata. Continuare?',
        )) {
      return;
    }
    if (!mounted) return;
    setState(() => _salvataggio = true);
    try {
      await apiDi(context).put('/api/v1/riservatezza/pseudonimi', {'attiva': attiva});
      if (!mounted) return;
      mostraMessaggio(context, 'Pseudonimizzazione salvata');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _salvataggio = false);
    }
  }

  Future<void> _provaPseudonimi() async {
    if (_testoProva.text.trim().isEmpty) return;
    final nomi = _nomiProva.text.split(',').map((n) => n.trim()).where((n) => n.isNotEmpty).toList();
    try {
      final r = await apiDi(context).post(
          '/api/v1/riservatezza/prova-pseudonimi', {'testo': _testoProva.text, 'nomi': nomi}) as Map<String, dynamic>;
      if (mounted) setState(() => _esitoPseudonimi = r);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Caricamento<Map<String, dynamic>>(
      future: _stato,
      riprova: _carica,
      builder: (context, stato) => ListView(padding: const EdgeInsets.all(16), children: [
        _modalita(stato),
        _modelli(stato['modelli'] as Map<String, dynamic>),
        if (stato['pseudonimi'] case final Map<String, dynamic> p) _pseudonimi(p, stato['puo_modificare'] == true),
        _sezioneProva(),
        _registro(stato),
        const CreditiPagina(['bettercallclaude-italia']),
      ]),
    );
  }

  Widget _modalita(Map<String, dynamic> stato) {
    final attuale = stato['modalita'] as String;
    final puoModificare = stato['puo_modificare'] == true;
    final possibili = (stato['modalita_possibili'] as List).cast<Map<String, dynamic>>();
    final tema = Theme.of(context);
    return Sezione(
      titolo: 'Modalità del controllo delle uscite',
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('Prima di mandare un testo fuori dall\'ente (modello esterno, server MCP esterni, altri '
            'servizi) AURA cerca i dati sensibili: codici fiscali, IBAN, marcature «riservato», email, '
            'telefoni, POD e PDR, partite IVA, dati sanitari vicino a un nome. La modalità decide cosa fare. '
            'Le destinazioni interne (modello interno, servizi della rete dell\'ente) non sono controllate.'),
        const SizedBox(height: 12),
        SegmentedButton<String>(
          segments: [
            for (final m in possibili)
              ButtonSegment(
                value: m['codice'] as String,
                label: Text('${m['codice']}'[0].toUpperCase() + '${m['codice']}'.substring(1)),
                tooltip: m['descrizione'] as String,
              ),
          ],
          selected: {attuale},
          onSelectionChanged:
              puoModificare && !_salvataggio ? (s) => _cambiaModalita(s.first, attuale) : null,
        ),
        const SizedBox(height: 8),
        for (final m in possibili)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Icon(m['codice'] == attuale ? Icons.radio_button_checked : Icons.radio_button_unchecked, size: 18),
              const SizedBox(width: 8),
              Expanded(child: Text(m['descrizione'] as String)),
            ]),
          ),
        const SizedBox(height: 8),
        Text(
          [
            if (stato['scelta_dall_ente'] == true)
              'Scelta da ${stato['modificata_da'] ?? '—'} il ${formatData(stato['modificata_il'])}.'
            else
              'Modalità predefinita dell\'installazione (${stato['predefinita']}).',
            if (!puoModificare) 'Solo l\'amministratore può cambiarla.',
            'Nei lavori automatici (verifiche, analisi, azioni dell\'assistente) i dati «da confermare» bloccano '
                'l\'invio, perché nessuno può confermare.',
          ].join(' '),
          style: tema.textTheme.bodySmall,
        ),
      ]),
    );
  }

  Widget _modelli(Map<String, dynamic> modelli) {
    Widget riga(String titolo, Map<String, dynamic> m, IconData icona) => ListTile(
          contentPadding: EdgeInsets.zero,
          leading: Icon(icona),
          title: Text(titolo),
          subtitle: Text(m['configurato'] == true
              ? '${m['provider']} · ${m['modello'] ?? '—'}${m['host'] != null ? ' · ${m['host']}' : ''} (${m['variabili']})'
              : 'Non configurato'),
        );
    return Sezione(
      titolo: 'Modelli linguistici',
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        riga('Modello interno', modelli['interno'] as Map<String, dynamic>, Icons.dns_outlined),
        riga('Modello esterno', modelli['esterno'] as Map<String, dynamic>, Icons.cloud_outlined),
        if (modelli['nota'] case final String nota) Text(nota),
        const SizedBox(height: 4),
        Text(
          'I contenuti riservati (dati forti) vanno solo al modello interno; quelli interni al modello esterno solo '
          'se la modalità lo consente. I modelli si configurano nel file .env dell\'installazione (LLM_* e LLM_ESTERNO_*).',
          style: Theme.of(context).textTheme.bodySmall,
        ),
      ]),
    );
  }

  Widget _pseudonimi(Map<String, dynamic> p, bool puoModificare) {
    final attiva = p['attiva'] == true;
    final piccolo = Theme.of(context).textTheme.bodySmall;
    return Sezione(
      titolo: 'Pseudonimizzazione verso il modello esterno',
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('Quando un testo può andare al modello esterno, AURA sostituisce i dati personali con segnaposto '
            'coerenti ([PERSONA_01], [CODICE_FISCALE_01], [EMAIL_01]…) e rimette i valori veri nella risposta '
            'prima di mostrarla. La tabella dei segnaposto resta in memoria per la sola richiesta: non si salva e '
            'non si invia. I contenuti riservati continuano ad andare solo al modello interno.'),
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: const Text('Pseudonimizza i testi inviati al modello esterno'),
          subtitle: Text(p['scelta_dall_ente'] == true
              ? 'Scelta dell\'ente.'
              : 'Impostazione predefinita dell\'installazione (${p['predefinita'] == true ? 'attiva' : 'non attiva'}).'),
          value: attiva,
          onChanged: puoModificare && !_salvataggio ? (v) => _cambiaPseudonimi(v) : null,
        ),
        if (puoModificare && p['scelta_dall_ente'] == true)
          TextButton(
            onPressed: _salvataggio ? null : () => _cambiaPseudonimi(null),
            child: const Text('Torna all\'impostazione predefinita'),
          ),
        Text(
          [
            if (p['con_effetto'] != true) 'Nessun modello esterno configurato: oggi nessun testo esce e l\'interruttore non ha effetto.',
            p['con_modello'] == true
                ? 'I nomi di persona si cercano anche con il modello interno, quando risponde.'
                : 'I nomi di persona si riconoscono solo se preceduti da un titolo (sig., dott.ssa, ing.…) o seguiti '
                    'da «nato/a a»: gli altri restano in chiaro (RISERVATEZZA_PSEUDONIMI_MODELLO per cercarli con il '
                    'modello interno).',
            'I dati pseudonimizzati restano dati personali (GDPR): la misura riduce il rischio, non cambia la base '
                'giuridica del trattamento.',
            if (!puoModificare) 'Solo l\'amministratore può cambiarla.',
          ].join(' '),
          style: piccolo,
        ),
      ]),
    );
  }

  Widget _sezioneProva() {
    final r = _esitoProva;
    final ps = _esitoPseudonimi;
    final segnaposto = (ps?['segnaposto'] as List? ?? const []).cast<Map<String, dynamic>>();
    final rilevamenti = (r?['rilevamenti'] as List? ?? const []).cast<Map<String, dynamic>>();
    final decisioni = (r?['decisioni'] as Map? ?? const {}).cast<String, dynamic>();
    return Sezione(
      titolo: 'Prova il riconoscitore',
      azioni: [
        FilledButton.tonalIcon(onPressed: _prova, icon: const Icon(Icons.search), label: const Text('Prova')),
        FilledButton.tonalIcon(
          onPressed: _provaPseudonimi,
          icon: const Icon(Icons.masks_outlined),
          label: const Text('Pseudonimizza'),
        ),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        TextField(
          controller: _testoProva,
          minLines: 2,
          maxLines: 6,
          decoration: const InputDecoration(
            labelText: 'Testo di prova (non viene salvato)',
            helperText: 'Le espressioni regolari non trovano tutto: il riconoscitore riduce il rischio, '
                'non sostituisce la valutazione di chi tratta i dati.',
          ),
        ),
        const SizedBox(height: 8),
        TextField(
          controller: _nomiProva,
          decoration: const InputDecoration(
            labelText: 'Nomi di persona noti, separati da virgole (facoltativo, solo per «Pseudonimizza»)',
          ),
        ),
        if (r != null) ...[
          const SizedBox(height: 12),
          Text('Livello: ${r['livello']}', style: Theme.of(context).textTheme.titleSmall),
          if (rilevamenti.isEmpty) const Text('Nessun dato rilevato.'),
          for (final x in rilevamenti) Text('• ${x['categoria']} (${x['forza']}): ${x['testo']}'),
          const SizedBox(height: 8),
          SelectableText('Testo oscurato: ${r['oscurato']}'),
          const SizedBox(height: 8),
          for (final e in decisioni.entries)
            Text('Modalità ${e.key}: ${(e.value as Map)['esito']}'
                '${(e.value as Map)['motivo'] != null ? ' – ${(e.value as Map)['motivo']}' : ''}'),
        ],
        if (ps != null) ...[
          const SizedBox(height: 12),
          Text('Come lo riceverebbe il modello esterno', style: Theme.of(context).textTheme.titleSmall),
          SelectableText('${ps['pseudonimizzato']}'),
          const SizedBox(height: 8),
          if (segnaposto.isEmpty) const Text('Nessun dato sostituito.'),
          for (final x in segnaposto) Text('• ${x['segnaposto']} = ${x['valore']}'),
        ],
      ]),
    );
  }

  Widget _registro(Map<String, dynamic> stato) {
    return Sezione(
      titolo: 'Registro delle uscite',
      azioni: [
        IconButton(tooltip: 'Aggiorna', onPressed: _caricaUscite, icon: const Icon(Icons.refresh)),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(
          'Ogni invio a una destinazione esterna, ogni blocco e ogni conferma, senza il contenuto: solo le '
          'categorie dei dati rilevati. Le righe si cancellano dopo ${stato['conservazione_mesi']} mesi.',
          style: Theme.of(context).textTheme.bodySmall,
        ),
        const SizedBox(height: 8),
        Wrap(spacing: 12, runSpacing: 8, children: [
          SizedBox(
            width: 240,
            child: DropdownButtonFormField<String?>(
              isExpanded: true,
              initialValue: _esito,
              decoration: const InputDecoration(labelText: 'Esito'),
              items: [
                const DropdownMenuItem(value: null, child: Text('Tutti')),
                for (final e in _esiti.entries) DropdownMenuItem(value: e.key, child: Text(e.value)),
              ],
              onChanged: (v) {
                _esito = v;
                _caricaUscite();
              },
            ),
          ),
          SizedBox(
            width: 240,
            child: DropdownButtonFormField<String?>(
              isExpanded: true,
              initialValue: _tipo,
              decoration: const InputDecoration(labelText: 'Destinazione'),
              items: [
                const DropdownMenuItem(value: null, child: Text('Tutte')),
                for (final e in _tipi.entries) DropdownMenuItem(value: e.key, child: Text(e.value)),
              ],
              onChanged: (v) {
                _tipo = v;
                _caricaUscite();
              },
            ),
          ),
          SizedBox(
            width: 200,
            child: DropdownButtonFormField<int>(
              isExpanded: true,
              initialValue: _giorni,
              decoration: const InputDecoration(labelText: 'Periodo'),
              items: const [
                DropdownMenuItem(value: 1, child: Text('Oggi')),
                DropdownMenuItem(value: 7, child: Text('7 giorni')),
                DropdownMenuItem(value: 30, child: Text('30 giorni')),
                DropdownMenuItem(value: 365, child: Text('Un anno')),
              ],
              onChanged: (v) {
                _giorni = v ?? 30;
                _caricaUscite();
              },
            ),
          ),
        ]),
        const SizedBox(height: 8),
        Caricamento<List<Map<String, dynamic>>>(
          future: _uscite,
          riprova: _caricaUscite,
          builder: (context, righe) => righe.isEmpty
              ? const Padding(padding: EdgeInsets.all(8), child: Text('Nessuna uscita nel periodo.'))
              : Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
                  ScaricaTabella(
                    titolo: 'Uscite verso l\'esterno',
                    intestazioni: const ['Data', 'Esito', 'Destinazione', 'Contesto', 'Utente', 'Dati rilevati', 'Motivo'],
                    righe: () => _foglioUscite(righe),
                    visibili: righe.length >= 100 ? righe.length : null,
                    tutte: () async => _foglioUscite(await _leggiUscite(limite: 10000)),
                  ),
                  SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: TabellaLettura(DataTable(
                    columns: const [
                      DataColumn(label: Text('Data')),
                      DataColumn(label: Text('Esito')),
                      DataColumn(label: Text('Destinazione')),
                      DataColumn(label: Text('Contesto')),
                      DataColumn(label: Text('Utente')),
                      DataColumn(label: Text('Dati rilevati')),
                      DataColumn(label: Text('Motivo')),
                    ],
                    rows: [
                      for (final u in righe)
                        DataRow(cells: [
                          DataCell(Text(formatData(u['data']))),
                          DataCell(_esitoChip(u['esito'] as String)),
                          DataCell(Text('${u['destinazione']}')),
                          DataCell(Text('${u['contesto'] ?? '—'}')),
                          DataCell(Text('${u['utente'] ?? 'lavoro automatico'}')),
                          DataCell(Text((u['categorie'] as List).join(', '))),
                          DataCell(ConstrainedBox(
                            constraints: const BoxConstraints(maxWidth: 360),
                            child: Text('${u['motivo'] ?? ''}', maxLines: 2, overflow: TextOverflow.ellipsis),
                          )),
                        ]),
                    ],
                  )),
                  ),
                ]),
        ),
      ]),
    );
  }

  Widget _esitoChip(String esito) {
    final colori = Theme.of(context).colorScheme;
    final colore = switch (esito) {
      'blocca' => colori.error,
      'chiedi' => Colors.orange.shade800,
      _ => Colors.green.shade700,
    };
    return Text(_esiti[esito] ?? esito, style: TextStyle(color: colore, fontWeight: FontWeight.w600));
  }
}
