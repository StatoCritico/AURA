import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../util/download.dart';
import '../comune/tabella_scheda.dart';
import '../comuni.dart';

/// Amministrazione → Registro IA (S2, progettazione/mikeoss_registro.md): le attività svolte con l'IA
/// nell'ente, solo per l'amministratore. Riepilogo del periodo in alto, filtri in una riga, 50 righe
/// per pagina, «Esporta CSV» con gli stessi filtri e i giorni di conservazione (predefiniti 184 = sei mesi, 0 = mai).
/// Solo metadati: mai il contenuto dei testi. API: /api/v1/registro-ia.
class RegistroIaPage extends StatefulWidget {
  const RegistroIaPage({super.key});

  @override
  State<RegistroIaPage> createState() => _RegistroIaPageState();
}

const _destinazioni = {'interno': 'Modello interno', 'esterno': 'Modello esterno'};
const _periodi = {1: 'Oggi', 7: '7 giorni', 30: '30 giorni', 90: '90 giorni', 365: 'Un anno'};

class _RegistroIaPageState extends State<RegistroIaPage> {
  late Future<Map<String, dynamic>> _elenco;
  late Future<Map<String, dynamic>> _riepilogo;
  late Future<Map<String, dynamic>> _conservazione;
  final _oggettoId = TextEditingController();
  String? _utente;
  String? _funzione;
  String? _destinazione;
  String? _esito;
  int _giorni = 30;
  int _pagina = 1;
  Map<String, dynamic> _funzioni = const {};
  Map<String, dynamic> _esiti = const {};
  List<String> _utenti = const [];

  @override
  void initState() {
    super.initState();
    _carica();
    _caricaConservazione();
  }

  @override
  void dispose() {
    _oggettoId.dispose();
    super.dispose();
  }

  /// Filtri della query (gli stessi per elenco, riepilogo ed esportazione).
  Map<String, String> _filtri({bool conPagina = true}) {
    final dal = DateTime.now().subtract(Duration(days: _giorni - 1));
    return {
      'dal': isoData(dal),
      'utente': ?_utente,
      'funzione': ?_funzione,
      'destinazione': ?_destinazione,
      'esito': ?_esito,
      if (_oggettoId.text.trim().isNotEmpty) 'oggetto_id': _oggettoId.text.trim(),
      if (conPagina) 'pagina': '$_pagina',
    };
  }

  String _query(Map<String, String> q) =>
      q.entries.map((e) => '${e.key}=${Uri.encodeQueryComponent(e.value)}').join('&');

  void _carica({bool primaPagina = false}) {
    if (primaPagina) _pagina = 1;
    final api = apiDi(context);
    setState(() {
      _elenco = api.get('/api/v1/registro-ia?${_query(_filtri())}').then((v) {
        final dati = v as Map<String, dynamic>;
        _funzioni = (dati['funzioni'] as Map?)?.cast<String, dynamic>() ?? const {};
        _esiti = (dati['esiti'] as Map?)?.cast<String, dynamic>() ?? const {};
        return dati;
      });
      _riepilogo = api.get('/api/v1/registro-ia/riepilogo?${_query(_filtri(conPagina: false))}').then((v) {
        final dati = v as Map<String, dynamic>;
        final utenti = [
          for (final u in (dati['per_utente'] as List? ?? const []).cast<Map<String, dynamic>>())
            if (u['chiave'] != '(automatico)') '${u['chiave']}',
        ];
        if (_utente != null && !utenti.contains(_utente)) utenti.add(_utente!);
        if (mounted) setState(() => _utenti = utenti..sort());
        return dati;
      });
      // l'errore lo mostra l'elenco: il riepilogo non deve lasciarlo senza gestione
      _riepilogo.ignore();
    });
  }

  void _caricaConservazione() {
    setState(() {
      _conservazione = apiDi(context).get('/api/v1/registro-ia/conservazione').then((v) => v as Map<String, dynamic>);
    });
  }

  void _cambia(VoidCallback modifica) {
    modifica();
    _carica(primaPagina: true);
  }

  Future<void> _esporta() async {
    final api = apiDi(context);
    await salvaFile(api, '/api/v1/registro-ia/esporta', 'registro-ia.csv', query: _filtri(conPagina: false));
  }

  Future<void> _modificaConservazione(Map<String, dynamic> attuale) async {
    final scelta = await showDialog<(bool, int?)>(
      context: context,
      builder: (_) => _FinestraConservazione(attuale: attuale),
    );
    if (scelta == null || !mounted) return;
    final giorni = scelta.$2;
    if (giorni == 0 &&
        !await conferma(context, 'Non cancellare mai il registro?',
            'Con 0 giorni le righe restano per sempre e il registro cresce senza limite. Va motivato '
            '(es. richiesta del DPO) e ricontrollato.')) {
      return;
    }
    if (!mounted) return;
    try {
      await apiDi(context).put('/api/v1/registro-ia/conservazione', {'giorni': giorni});
      if (mounted) mostraMessaggio(context, 'Conservazione salvata');
      _caricaConservazione();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  static String _dataOra(Object? v) {
    final t = '${v ?? ''}';
    return t.length >= 16 ? '${formatData(t)} ${t.substring(11, 16)}' : formatData(v);
  }

  List<ColonnaTabella> get _colonne => [
        ColonnaTabella('data', 'Data e ora', larghezza: 140, testo: (r) => _dataOra(r['data'])),
        ColonnaTabella('utente', 'Utente', larghezza: 140, testo: (r) => '${r['utente'] ?? 'automatico'}'),
        const ColonnaTabella('funzione_etichetta', 'Funzione', larghezza: 220),
        const ColonnaTabella('compito', 'Compito', larghezza: 200),
        ColonnaTabella('oggetto', 'Oggetto', larghezza: 200,
            testo: (r) => [r['oggetto'], r['oggetto_id']].where((x) => x != null).join(' ')),
        const ColonnaTabella('modello', 'Modello', larghezza: 160),
        ColonnaTabella('destinazione', 'Destinazione', larghezza: 140,
            testo: (r) => _destinazioni[r['destinazione']] ?? '${r['destinazione'] ?? ''}'),
        const ColonnaTabella('livello', 'Livello', larghezza: 100),
        const ColonnaTabella('pseudonimizzato', 'Pseudonimi', tipo: TipoColonna.booleano, larghezza: 100),
        const ColonnaTabella('caratteri_inviati', 'Car. inviati', tipo: TipoColonna.intero, larghezza: 100),
        const ColonnaTabella('caratteri_ricevuti', 'Car. ricevuti', tipo: TipoColonna.intero, larghezza: 100),
        const ColonnaTabella('durata_ms', 'Durata (ms)', tipo: TipoColonna.intero, larghezza: 100),
        ColonnaTabella('esito', 'Esito', larghezza: 160, testo: (r) => '${_esiti[r['esito']] ?? r['esito'] ?? ''}'),
        ColonnaTabella('uscita', 'Controllo delle uscite', larghezza: 260, testo: (r) {
          final u = r['uscita'] as Map?;
          if (u == null) return '';
          return [u['esito'], u['motivo']].where((x) => x != null && '$x'.isNotEmpty).join(' – ');
        }),
        ColonnaTabella('segnalazioni', 'Segnalazioni', larghezza: 260, testo: (r) {
          final s = (r['segnalazioni'] as Map?) ?? const {};
          return s.entries.map((e) => '${e.key}: ${e.value}').join('; ');
        }),
      ];

  Widget _scelta<T>(String etichetta, T? valore, Map<T, String> voci, ValueChanged<T?> onChanged,
      {String tutti = 'Tutti', double larghezza = 160}) {
    return SizedBox(
      width: larghezza,
      child: DropdownButtonFormField<T?>(
        isExpanded: true,
        initialValue: valore,
        decoration: InputDecoration(labelText: etichetta),
        items: [
          DropdownMenuItem<T?>(value: null, child: Text(tutti)),
          for (final e in voci.entries) DropdownMenuItem<T?>(value: e.key, child: Text(e.value, overflow: TextOverflow.ellipsis)),
        ],
        onChanged: onChanged,
      ),
    );
  }

  List<Widget> get _barraFiltri => [
        _scelta<String>('Utente', _utente, {for (final u in _utenti) u: u}, (v) => _cambia(() => _utente = v)),
        _scelta<String>('Funzione', _funzione, {for (final e in _funzioni.entries) e.key: '${e.value}'},
            (v) => _cambia(() => _funzione = v), tutti: 'Tutte', larghezza: 200),
        _scelta<String>('Destinazione', _destinazione, _destinazioni, (v) => _cambia(() => _destinazione = v),
            tutti: 'Tutte'),
        _scelta<String>('Esito', _esito, {for (final e in _esiti.entries) e.key: '${e.value}'},
            (v) => _cambia(() => _esito = v)),
        SizedBox(
          width: 130,
          child: DropdownButtonFormField<int>(
            isExpanded: true,
            initialValue: _giorni,
            decoration: const InputDecoration(labelText: 'Periodo'),
            items: [for (final e in _periodi.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
            onChanged: (v) => _cambia(() => _giorni = v ?? 30),
          ),
        ),
        SizedBox(
          width: 150,
          child: TextField(
            controller: _oggettoId,
            decoration: const InputDecoration(labelText: 'Id oggetto'),
            onSubmitted: (_) => _carica(primaPagina: true),
          ),
        ),
      ];

  Widget _riquadroRiepilogo(Map<String, dynamic> r, Map<String, dynamic>? conservazione) {
    final tema = Theme.of(context);
    Widget riga(String titolo, String chiave) {
      final voci = (r[chiave] as List? ?? const []).cast<Map<String, dynamic>>();
      return Padding(
        padding: const EdgeInsets.only(top: 4),
        child: Wrap(spacing: 6, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          SizedBox(width: 110, child: Text(titolo, style: tema.textTheme.labelMedium)),
          if (voci.isEmpty) const Text('—'),
          for (final v in voci) Chip(visualDensity: VisualDensity.compact, label: Text('${v['etichetta']}: ${v['conteggio']}')),
        ]),
      );
    }

    final avviso = conservazione?['avviso'] as String?;
    return Padding(
      padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Wrap(spacing: 16, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text('Dal ${formatData(r['dal'])} al ${formatData(r['al'])}: ${r['totale']} attività con l\'IA',
              style: tema.textTheme.titleSmall),
          Text('${r['caratteri_inviati']} caratteri inviati, ${r['caratteri_ricevuti']} ricevuti',
              style: tema.textTheme.bodySmall),
          if (conservazione != null)
            TextButton.icon(
              onPressed: () => _modificaConservazione(conservazione),
              icon: const Icon(Icons.auto_delete_outlined),
              label: Text(conservazione['giorni'] == 0
                  ? 'Conservazione: non si cancella mai'
                  : 'Conservazione: ${conservazione['giorni']} giorni'),
            ),
        ]),
        if (avviso != null) Text(avviso, style: TextStyle(color: tema.colorScheme.error)),
        riga('Per funzione', 'per_funzione'),
        riga('Per utente', 'per_utente'),
        riga('Per destinazione', 'per_destinazione'),
        riga('Per esito', 'per_esito'),
        const SizedBox(height: 4),
        Text('Solo metadati: mai il contenuto dei testi inviati o ricevuti né dati personali dei documenti.',
            style: tema.textTheme.bodySmall),
      ]),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      FutureBuilder<Map<String, dynamic>>(
        future: _conservazione,
        builder: (context, cons) => FutureBuilder<Map<String, dynamic>>(
          future: _riepilogo,
          builder: (context, snap) =>
              snap.hasData ? _riquadroRiepilogo(snap.data!, cons.data) : const SizedBox(height: 8),
        ),
      ),
      const Divider(height: 1),
      Expanded(
        child: FutureBuilder<Map<String, dynamic>>(
          future: _elenco,
          builder: (context, snap) {
            final dati = snap.data;
            final pagine = (dati?['pagine'] as int?) ?? 1;
            return TabellaScheda(
              filtri: _barraFiltri,
              caricamento: snap.connectionState != ConnectionState.done,
              errore: snap.error,
              riprova: _carica,
              colonne: _colonne,
              righe: (dati?['righe'] as List? ?? const []).cast<Map<String, dynamic>>(),
              vuota: 'Nessuna attività con l\'IA nel periodo',
              titoloScheda: (r) => '${_dataOra(r['data'])} – ${r['funzione_etichetta'] ?? r['funzione']}',
              azioni: [
                IconButton(
                  tooltip: 'Pagina precedente',
                  onPressed: _pagina > 1 ? () => setState(() {
                        _pagina--;
                        _carica();
                      }) : null,
                  icon: const Icon(Icons.chevron_left),
                ),
                Text('Pagina $_pagina di $pagine (${dati?['totale'] ?? 0})'),
                IconButton(
                  tooltip: 'Pagina successiva',
                  onPressed: _pagina < pagine ? () => setState(() {
                        _pagina++;
                        _carica();
                      }) : null,
                  icon: const Icon(Icons.chevron_right),
                ),
                IconButton(tooltip: 'Aggiorna', onPressed: _carica, icon: const Icon(Icons.refresh)),
                FilledButton.tonalIcon(
                  onPressed: _esporta,
                  icon: const Icon(Icons.download),
                  label: const Text('Esporta CSV'),
                ),
              ],
            );
          },
        ),
      ),
    ]);
  }
}


/// Giorni di conservazione: numero, «Predefiniti» o annulla. Restituisce (true, giorni) o null.
class _FinestraConservazione extends StatefulWidget {
  const _FinestraConservazione({required this.attuale});

  final Map<String, dynamic> attuale;

  @override
  State<_FinestraConservazione> createState() => _FinestraConservazioneState();
}

class _FinestraConservazioneState extends State<_FinestraConservazione> {
  late final _campo = TextEditingController(text: '${widget.attuale['giorni']}');

  @override
  void dispose() {
    _campo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final a = widget.attuale;
    return AlertDialog(
      title: const Text('Conservazione del registro IA'),
      content: SizedBox(
        width: 420,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('Le righe più vecchie si cancellano ogni giorno. Predefiniti: ${a['predefiniti']} giorni; '
              '0 = non cancellare mai.'),
          const SizedBox(height: 12),
          TextField(
            controller: _campo,
            autofocus: true,
            keyboardType: TextInputType.number,
            inputFormatters: [FilteringTextInputFormatter.digitsOnly],
            decoration: InputDecoration(labelText: 'Giorni (0 – ${a['massimo']})'),
          ),
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        TextButton(
          onPressed: () => Navigator.pop(context, (true, null)),
          child: Text('Predefiniti (${a['predefiniti']})'),
        ),
        FilledButton(
          onPressed: () => Navigator.pop(context, (true, int.tryParse(_campo.text.trim()))),
          child: const Text('Salva'),
        ),
      ],
    );
  }
}
