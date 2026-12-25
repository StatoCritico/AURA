import 'dart:async';

import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';

/// Archivi → Server MCP → «Contratti pubblici (ANAC)» (AURA, 22/12/2026, progettazione/aura_anac.md): stato della copia
/// locale dei contratti dell'ente dagli open data di ANAC, codice fiscale, primo anno e «Aggiorna ora». I dati li
/// scarica il worker; li usano il server MCP mcp-anac e Popola da banche dati → Contratti. API: /api/v1/anac.
class AnacPanel extends StatefulWidget {
  const AnacPanel({super.key});

  @override
  State<AnacPanel> createState() => _AnacPanelState();
}

class _AnacPanelState extends State<AnacPanel> {
  Map<String, dynamic>? _stato;
  Object? _errore;
  bool _occupato = false;
  Timer? _timer;
  final _cf = TextEditingController();
  final _anno = TextEditingController();

  @override
  void initState() {
    super.initState();
    _carica(campi: true);
  }

  @override
  void dispose() {
    _timer?.cancel();
    _cf.dispose();
    _anno.dispose();
    super.dispose();
  }

  bool get _inCorso => _stato?['in_corso'] != null || _stato?['richiesto_il'] != null;

  void _mostra(Object? risposta, {bool campi = false}) {
    if (!mounted) return;
    setState(() {
      _stato = (risposta as Map).cast<String, dynamic>();
      _errore = null;
      if (campi) {
        _cf.text = (_stato!['codice_fiscale'] ?? '') as String;
        _anno.text = '${_stato!['dal_anno'] ?? 2019}';
      }
    });
    _timer?.cancel();
    if (_inCorso) _timer = Timer(const Duration(seconds: 10), _carica);
  }

  Future<void> _carica({bool campi = false}) async {
    try {
      _mostra(await apiDi(context).get('/api/v1/anac/stato'), campi: campi);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _esegui(Future<Object?> Function() azione, [String? fatto]) async {
    setState(() => _occupato = true);
    try {
      _mostra(await azione(), campi: true);
      if (mounted && fatto != null) mostraMessaggio(context, fatto);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<Object?> _salva([Map<String, dynamic>? dati]) => apiDi(context).put('/api/v1/anac/impostazioni',
      dati ?? {'codice_fiscale': _cf.text.trim(), 'dal_anno': int.tryParse(_anno.text.trim())});

  Future<void> _aggiorna() async {
    final primo = _stato?['scaricata'] != true;
    if (primo &&
        !await conferma(context, 'Primo scaricamento da ANAC',
            'Il primo scaricamento legge circa 6,5 GB, un file alla volta, e può durare alcune ore. AURA si può usare '
            'nel frattempo; se si interrompe riprende da dove era arrivato.')) {
      return;
    }
    if (!mounted) return;
    final api = apiDi(context);
    await _esegui(() async {
      await _salva();
      return api.post('/api/v1/anac/aggiorna');
    }, 'Aggiornamento chiesto: il worker parte entro un minuto');
  }

  @override
  Widget build(BuildContext context) {
    if (_errore != null) {
      return Column(mainAxisSize: MainAxisSize.min, children: [
        Text('Copia dei dati ANAC non disponibile: $_errore'),
        TextButton.icon(onPressed: () => _carica(campi: true), icon: const Icon(Icons.refresh), label: const Text('Riprova')),
      ]);
    }
    final s = _stato;
    if (s == null) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    final tema = Theme.of(context);
    final anni = (s['cig_per_anno'] as Map? ?? const {}).cast<String, dynamic>();
    final schede = (s['schede'] as Map? ?? const {}).cast<String, dynamic>();
    final totale = anni.values.fold<int>(0, (t, n) => t + (n as int));
    return Sezione(
      titolo: 'Copia dei contratti dell\'ente',
      azioni: [
        if (s['scaricata'] == true)
          ScaricaTabella(
            titolo: 'Copia ANAC, conteggi',
            intestazioni: const ['Dato', 'Voce', 'Numero'],
            righe: () => [
              for (final e in anni.entries) ['CIG per anno', e.key, e.value],
              for (final e in schede.entries) ['Schede', e.key, e.value],
            ],
          ),
        Tooltip(
          message: s['attivo'] == true ? 'Aggiornamento automatico attivo' : 'Disattivato',
          child: AzioneModifica(
              child: Switch(
            value: s['attivo'] == true,
            onChanged: _occupato ? null : (v) => _esegui(() => _salva({'attivo': v})),
          )),
        ),
        AzioneModifica(
            child: OutlinedButton.icon(
          onPressed: _occupato || _inCorso || s['attivo'] != true ? null : _aggiorna,
          icon: const Icon(Icons.sync),
          label: const Text('Aggiorna ora'),
        )),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('CIG e SmartCIG dell\'ente dagli open data di ANAC, con aggiudicazione, operatori, CUP, avvio, SAL e fine. '
            'Dopo il primo scaricamento AURA controlla ogni tre notti se ci sono file nuovi (ANAC pubblica una volta al mese). '
            'Il confronto con i contratti è in Popola da banche dati → Contratti.'),
        const SizedBox(height: 8),
        Wrap(spacing: 16, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.end, children: [
          SizedBox(
              width: 220,
              child: TextField(controller: _cf, decoration: const InputDecoration(labelText: 'Codice fiscale dell\'ente'))),
          SizedBox(
              width: 140,
              child: TextField(
                  controller: _anno,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(labelText: 'Dall\'anno'))),
          AzioneModifica(
              child: TextButton(
                  onPressed: _occupato || _inCorso ? null : () => _esegui(_salva, 'Impostazioni salvate'),
                  child: const Text('Salva'))),
        ]),
        const SizedBox(height: 8),
        if (_inCorso) ...[
          Semantics(
              liveRegion: true,
              child: Text('${s['in_corso'] ?? 'Aggiornamento chiesto: parte entro un minuto'}')),
          const Padding(padding: EdgeInsets.symmetric(vertical: 8), child: LinearProgressIndicator()),
        ],
        if (s['scaricata'] != true)
          const Text('Nessun dato scaricato: «Aggiorna ora» avvia il primo scaricamento.')
        else ...[
          Text('$totale CIG · ultimo controllo: ${formatData(s['ultima_verifica'])} · '
              'ultimo scaricamento: ${formatData(s['ultimo_scaricamento'])}'),
          Text('Per anno: ${anni.entries.map((e) => '${e.key}: ${e.value}').join(' · ')}'),
          Text('Schede: ${schede.entries.map((e) => '${e.key} ${e.value}').join(' · ')}', style: tema.textTheme.bodySmall),
        ],
        if (s['messaggio'] != null)
          Text('${s['messaggio']}',
              style: s['esito'] == 'COMPLETATO' ? null : TextStyle(color: tema.colorScheme.error)),
        const SizedBox(height: 8),
        Text('${s['avviso'] ?? ''}', style: tema.textTheme.bodySmall),
      ]),
    );
  }
}
