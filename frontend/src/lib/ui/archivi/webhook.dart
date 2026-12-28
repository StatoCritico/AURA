import 'dart:async';

import 'package:flutter/material.dart';

import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';

/// Archivi → Webhook (AURA, 08/12/2026, progettazione/aura_bitrix.md): webhook in uscita; per ora
/// Bitrix24. L'anagrafica dei RUP autorevole è in AURA: AURA scrive il RUP dei contratti in
/// Bitrix24, mai il contrario, con le stesse regole delle copie notturne. Una sottoscheda per
/// webhook: indirizzo (salvato cifrato, mostrato mascherato), prova della connessione, mappatura
/// dei campi, anteprima e applica, registro dei giri. API: /api/v1/archivi/webhook.
class WebhookPanel extends StatefulWidget {
  const WebhookPanel({super.key});

  @override
  State<WebhookPanel> createState() => _WebhookPanelState();
}

class _WebhookPanelState extends State<WebhookPanel> {
  static const _base = '/api/v1/archivi/webhook';
  late Future<Map<String, dynamic>> _stato;
  Map<String, dynamic>? _dati;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<Map<String, dynamic>> _leggi() async => (await apiDi(context).get(_base) as Map).cast<String, dynamic>();

  void _carica() => setState(() {
    _dati = null;
    _stato = _leggi();
  });

  Future<void> _aggiorna() async {
    final nuovi = await _leggi();
    if (mounted) setState(() => _dati = nuovi);
  }

  Future<void> _aggiungi() async {
    final nome = TextEditingController(text: 'Bitrix24');
    final url = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Nuovo webhook Bitrix24'),
        content: SizedBox(
          width: 480,
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            TextField(controller: nome, decoration: const InputDecoration(labelText: 'Nome')),
            TextField(
              controller: url,
              obscureText: true,
              decoration: const InputDecoration(
                labelText: 'Indirizzo del webhook in ingresso',
                hintText: 'https://<portale>/rest/<utente>/<codice>/',
                helperText: 'Contiene un codice segreto: si salva cifrato e non si rilegge',
              ),
            ),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Aggiungi')),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    try {
      await apiDi(context).post(_base, {
        'nome': nome.text.trim(),
        'tipo': 'BITRIX24',
        if (url.text.trim().isNotEmpty) 'url': url.text.trim(),
      });
      await _aggiorna();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
    future: _stato,
    riprova: _carica,
    builder: (context, dati) => _schede(_dati ?? dati),
  );

  Widget _schede(Map<String, dynamic> dati) {
    final webhook = (dati['webhook'] as List? ?? const []).cast<Map<String, dynamic>>();
    final avviso = dati['avviso'] as String? ?? '';
    final aggiungi = Align(
      alignment: Alignment.centerRight,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
        child: AzioneModifica(child: TextButton.icon(
          onPressed: _aggiungi,
          icon: const Icon(Icons.add),
          label: const Text('Aggiungi webhook'),
        )),
      ),
    );
    if (webhook.isEmpty) {
      return ListView(padding: const EdgeInsets.all(16), children: [
        _Avviso(avviso),
        const Text('Nessun webhook configurato. Aggiungi il webhook in ingresso del portale Bitrix24.'),
        aggiungi,
      ]);
    }
    return DefaultTabController(
      key: ValueKey(webhook.map((w) => w['id']).join(',')),
      length: webhook.length,
      child: Column(children: [
        BarraSchede(
          schede: [
            for (final w in webhook)
              Scheda(const Icon(Icons.webhook_outlined), w['nome'] as String, suggerimento: 'Webhook Bitrix24'),
          ],
          guida: const Guida('Webhook', [
            'L\'elenco dei RUP autorevole è quello di AURA: AURA alimenta Bitrix24 (campo RUP dei contratti), '
                'mai il contrario. Ogni notte lo fanno già le copie notturne con le stesse regole; qui si fa '
                'l\'invio immediato dopo un cambio e la verifica a mano.',
            'Per collegare Bitrix24: crea nel portale un webhook in ingresso con i permessi crm e user, incolla qui '
                'il suo indirizzo (salvato cifrato), «Prova connessione», controlla la mappatura, fai l\'anteprima '
                'e applica solo dopo averla controllata.',
            'Esterno: le e-mail dei RUP, cercate fra gli utenti di Bitrix24, escono dall\'ente e passano dal '
                'controllo delle uscite (Amministrazione → Riservatezza): prima dell\'invio si chiede conferma.',
          ]),
        ),
        aggiungi,
        Expanded(
          child: TabBarView(children: [
            for (final w in webhook)
              _SchedaWebhook(key: ValueKey(w['id']), webhook: w, avviso: avviso, aggiornato: _aggiorna),
          ]),
        ),
      ]),
    );
  }
}

class _Avviso extends StatelessWidget {
  const _Avviso(this.testo);
  final String testo;

  @override
  Widget build(BuildContext context) => testo.isEmpty
      ? const SizedBox.shrink()
      : Card(
          color: Theme.of(context).colorScheme.secondaryContainer,
          margin: const EdgeInsets.only(bottom: 12),
          child: ListTile(leading: const Icon(Icons.info_outline), title: Text(testo)),
        );
}

class _SchedaWebhook extends StatefulWidget {
  const _SchedaWebhook({super.key, required this.webhook, required this.avviso, required this.aggiornato});
  final Map<String, dynamic> webhook;
  final String avviso;
  final Future<void> Function() aggiornato;

  @override
  State<_SchedaWebhook> createState() => _SchedaWebhookState();
}

class _SchedaWebhookState extends State<_SchedaWebhook> {
  final _url = TextEditingController();
  late final _dominio = TextEditingController(text: _mappatura['dominio'] as String? ?? '');
  late int _entita = (_mappatura['entity_type_id'] as num?)?.toInt() ?? 1044;
  late final Map<String, bool> _campi = {
    for (final e in ((_mappatura['campi_rup'] as Map?) ?? const {}).entries) e.key as String: e.value == true,
  };
  List<Map<String, dynamic>>? _campiEntita;
  Map<String, dynamic>? _giro;
  List<Map<String, dynamic>> _registro = const [];
  bool _occupato = false;

  Map<String, dynamic> get w => widget.webhook;
  Map<String, dynamic> get _mappatura => (w['mappatura'] as Map? ?? const {}).cast<String, dynamic>();
  String get _base => '/api/v1/archivi/webhook/${w['id']}';
  bool get _esterno => w['esterno'] != false;

  @override
  void initState() {
    super.initState();
    _campiEntita = ((w['prova'] as Map?)?['campi'] as List?)?.cast<Map<String, dynamic>>();
    WidgetsBinding.instance.addPostFrameCallback((_) => _leggiRegistro());
  }

  Future<void> _leggiRegistro() async {
    try {
      final r = await apiDi(context).get('$_base/giri') as Map;
      if (mounted) setState(() => _registro = (r['giri'] as List).cast<Map<String, dynamic>>());
    } catch (_) {}
  }

  Future<void> _esegui(Future<void> Function() azione, [String? fatto]) async {
    setState(() => _occupato = true);
    try {
      await azione();
      await widget.aggiornato();
      if (mounted && fatto != null) mostraMessaggio(context, fatto);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  // 20/12/2026: con la casella vuota non si invia nulla (l'API toglierebbe l'indirizzo salvato e
  // disattiverebbe il webhook: dopo un salvataggio la casella torna vuota, e un secondo clic lo cancellava).
  // Per togliere il collegamento si elimina il webhook.
  Future<void> _salvaUrl() async {
    if (_url.text.trim().isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text(
          "Scrivi l'indirizzo nuovo del webhook: quello salvato resta com'è. Per togliere il collegamento elimina il webhook.")));
      return;
    }
    await _esegui(() async {
      await apiDi(context).put(_base, {'url': _url.text.trim()});
      _url.clear();
    }, 'Indirizzo salvato (cifrato)');
  }

  Future<void> _prova() => _esegui(() async {
    final r = await apiDi(context).post('$_base/prova', {'entity_type_id': _entita}) as Map;
    final campi = ((r['prova'] as Map?)?['campi'] as List?)?.cast<Map<String, dynamic>>();
    if (mounted) setState(() => _campiEntita = campi ?? _campiEntita);
  });

  Future<void> _leggiCampi(int entita) => _esegui(() async {
    final r = await apiDi(context).get('$_base/campi', query: {'entity_type_id': '$entita'}) as Map;
    if (mounted) setState(() => _campiEntita = (r['campi'] as List).cast<Map<String, dynamic>>());
  });

  Future<void> _salvaMappatura() => _esegui(() async {
    final multipli = [
      for (final c in _campiEntita ?? const <Map<String, dynamic>>[])
        if (c['multiplo'] == true && _campi[c['nome']] == true) c['nome'] as String,
    ];
    await apiDi(context).put(_base, {
      'mappatura': {'entity_type_id': _entita, 'campi_rup': _campi, 'multipli': multipli, 'dominio': _dominio.text.trim()},
    });
  }, 'Mappatura salvata');

  /// Anteprima o applica: conferma dell'invio delle e-mail (webhook esterno) e, per applica, delle
  /// modifiche; il giro lo esegue il worker, qui si segue fino alla fine.
  Future<void> _avviaGiro(String modalita) async {
    final applica = modalita == 'applica';
    if (applica &&
        !await conferma(context, 'Applicare le modifiche in Bitrix24?',
            'AURA scriverà il RUP negli elementi dei contratti da aggiornare (solo i campi diversi). '
            'Applica solo dopo aver controllato l\'anteprima.')) {
      return;
    }
    if (!mounted) return;
    var confermaUscita = false;
    if (_esterno) {
      confermaUscita = await conferma(context, 'Invio verso Bitrix24',
          'Per trovare gli utenti di Bitrix24 escono verso ${w['portale'] ?? 'il portale'} le e-mail dei RUP '
          '(dati personali). L\'invio passa dal controllo delle uscite e resta nel registro. Confermi?');
      if (!confermaUscita) return;
    }
    if (!mounted) return;
    await _esegui(() async {
      final api = apiDi(context);
      var g = (await api.post('$_base/giri', {'modalita': modalita, 'conferma_uscita': confermaUscita}) as Map)
          .cast<String, dynamic>();
      for (var i = 0; i < 300 && (g['stato'] == 'IN_CODA' || g['stato'] == 'IN_CORSO'); i++) {
        if (mounted) setState(() => _giro = g);
        await Future<void>.delayed(const Duration(seconds: 2));
        if (!mounted) return;
        g = (await api.get('/api/v1/archivi/webhook/giri/${g['id']}') as Map).cast<String, dynamic>();
      }
      if (mounted) setState(() => _giro = g);
      await _leggiRegistro();
    });
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final prova = (w['prova'] as Map?)?.cast<String, dynamic>();
    final api = apiDi(context);
    final entita = ((prova?['entita'] as List?) ?? const []).cast<Map>();
    final campiUtente = [
      for (final c in _campiEntita ?? const <Map<String, dynamic>>[])
        if (c['tipo'] == 'user' || c['tipo'] == 'employee') c, // employee: campi personalizzati «Dipendente» (20/12/2026)
    ];
    final nomiCampi = {..._campi.keys, for (final c in campiUtente) c['nome'] as String};
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        _Avviso(widget.avviso),
        Sezione(
          titolo: w['nome'] as String,
          azioni: [
            Tooltip(
              message: _esterno
                  ? 'Esterno: i dati inviati escono dall\'ente e passano dal controllo delle uscite'
                  : 'Interno: portale nella rete dell\'ente, nessun controllo delle uscite',
              child: AzioneModifica(child: SegmentedButton<bool>(
                segments: const [
                  ButtonSegment(value: false, label: Text('Interno'), icon: Icon(Icons.lan_outlined)),
                  ButtonSegment(value: true, label: Text('Esterno'), icon: Icon(Icons.public)),
                ],
                selected: {_esterno},
                showSelectedIcon: false,
                onSelectionChanged: _occupato ? null : (v) => _esegui(() async => api.put(_base, {'esterno': v.first})),
              )),
            ),
            const SizedBox(width: 8),
            Tooltip(
              message: w['attivo'] == true ? 'Attivo: AURA scrive in Bitrix24' : 'Disattivato: solo anteprima',
              child: AzioneModifica(child: Switch(
                value: w['attivo'] == true,
                onChanged: _occupato ? null : (v) => _esegui(() async => api.put(_base, {'attivo': v})),
              )),
            ),
            AzioneModifica(child: IconButton(
              tooltip: 'Elimina il webhook',
              onPressed: _occupato
                  ? null
                  : () async {
                      if (await conferma(context, 'Eliminare il webhook?', 'Si cancellano anche il registro dei giri.')) {
                        await _esegui(() async => api.delete(_base));
                      }
                    },
              icon: const IconaElimina(),
            )),
          ],
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('Indirizzo: ${w['url_mascherato'] ?? 'non impostato'}'),
            if (w['mappatura_problema'] case final String p) Text(p, style: TextStyle(color: tema.colorScheme.error)),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Invio immediato dopo un cambio dei RUP'),
              subtitle: const Text('Dopo un\'importazione o un aggiornamento dei RUP che cambia e-mail, o un cambio del '
                  'RUP di un contratto: solo i contratti toccati. Nessun giro notturno: lo fanno le copie notturne.'),
              value: w['automatica'] == true,
              onChanged: _occupato ? null : (v) => _esegui(() async => api.put(_base, {'automatica': v})),
            ),
          ]),
        ),
        Sezione(
          titolo: 'Collegamento',
          azioni: [
            AzioneModifica(child: FilledButton.tonalIcon(
              onPressed: _occupato ? null : _salvaUrl,
              icon: const Icon(Icons.save_outlined),
              label: const Text('Salva indirizzo'),
            )),
            const SizedBox(width: 8),
            AzioneModifica(child: OutlinedButton.icon(
              onPressed: _occupato || w['url_impostato'] != true ? null : _prova,
              icon: const Icon(Icons.network_check),
              label: const Text('Prova connessione'),
            )),
          ],
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            TextField(
              controller: _url,
              obscureText: true,
              decoration: InputDecoration(
                labelText: 'Indirizzo del webhook in ingresso',
                hintText: 'https://<portale>/rest/<utente>/<codice>/',
                helperText: w['url_impostato'] == true
                    ? 'Indirizzo salvato (cifrato): scrivine uno nuovo per sostituirlo'
                    : 'Nessun indirizzo salvato',
              ),
            ),
            const SizedBox(height: 8),
            if (w['ultima_prova'] == null)
              const Text('Mai provato.')
            else
              Text(
                'Ultima prova: ${formatData(w['ultima_prova'])} · ${w['ultimo_messaggio'] ?? ''}',
                style: TextStyle(color: w['ultimo_esito'] == 'ERRORE' ? tema.colorScheme.error : Colors.green.shade700),
              ),
            if (prova != null) ...[
              Text('Portale: ${prova['portale'] ?? '—'} · utente del webhook: ${prova['utente'] ?? '—'}'
                  '${prova['amministratore'] == true ? ' (amministratore)' : ''}'),
              Text('Permessi: ${(prova['permessi'] as List?)?.join(', ') ?? 'non letti'} · '
                  'utenti attivi: ${prova['utenti_attivi'] ?? '—'}'),
              for (final a in (prova['avvisi'] as List? ?? const []))
                Text('⚠ $a', style: TextStyle(color: tema.colorScheme.error)),
            ],
          ]),
        ),
        Sezione(
          titolo: 'Mappatura dei campi',
          azioni: [
            AzioneModifica(child: FilledButton.tonalIcon(
              onPressed: _occupato || _campi.values.every((v) => !v) ? null : _salvaMappatura,
              icon: const Icon(Icons.save_outlined),
              label: const Text('Salva mappatura'),
            )),
          ],
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(
                child: entita.isEmpty
                    ? Text('Entità dei contratti: $_entita (fai la prova per scegliere fra quelle del portale)')
                    : DropdownButtonFormField<int>(
                        initialValue: entita.any((e) => e['entity_type_id'] == _entita) ? _entita : null,
                        decoration: const InputDecoration(labelText: 'Entità dei contratti'),
                        items: [
                          for (final e in entita)
                            DropdownMenuItem(
                              value: (e['entity_type_id'] as num).toInt(),
                              child: Text('${e['titolo']} (${e['entity_type_id']})'),
                            ),
                        ],
                        onChanged: _occupato
                            ? null
                            : (v) {
                                if (v == null) return;
                                setState(() => _entita = v);
                                _leggiCampi(v);
                              },
                      ),
              ),
              const SizedBox(width: 16),
              SizedBox(
                width: 260,
                child: TextField(
                  controller: _dominio,
                  decoration: const InputDecoration(
                    labelText: 'Dominio obbligatorio delle e-mail',
                    helperText: 'Lo stesso delle copie notturne',
                  ),
                ),
              ),
            ]),
            const SizedBox(height: 8),
            const Text('Contratto ↔ elemento: contratti.bitrix_id è l\'ID dell\'elemento in Bitrix24 (lo scrivono le copie '
                'notturne). Campi in cui scrivere il RUP (tipo utente):'),
            for (final nome in nomiCampi)
              CheckboxListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                value: _campi[nome] ?? false,
                title: Text(_titoloCampo(nome)),
                subtitle: Text(nome, style: const TextStyle(fontFamily: 'monospace')),
                onChanged: _occupato ? null : (v) => setState(() => _campi[nome] = v ?? false),
              ),
          ]),
        ),
        Sezione(
          titolo: 'Sincronizzazione dei RUP (AURA → Bitrix24)',
          azioni: [
            AzioneModifica(child: OutlinedButton.icon(
              onPressed: _occupato || w['url_impostato'] != true || w['mappatura_problema'] != null
                  ? null
                  : () => _avviaGiro('anteprima'),
              icon: const Icon(Icons.preview_outlined),
              label: const Text('Anteprima'),
            )),
            const SizedBox(width: 8),
            AzioneModifica(child: FilledButton.icon(
              onPressed: _occupato || w['attivo'] != true ? null : () => _avviaGiro('applica'),
              icon: const Icon(Icons.publish_outlined),
              label: const Text('Applica'),
            )),
          ],
          child: _giro == null ? const Text('Fai l\'anteprima: nessuna modifica in Bitrix24.') : _EsitoGiro(_giro!),
        ),
        Sezione(
          titolo: 'Registro',
          azioni: [
            ScaricaTabella.mappe(titolo: 'Registro dei webhook', elenco: _registro, colonne: {
              'Data': 'created_at', 'Modalità': (g) => _modalita(g['modalita']), 'Origine': 'origine',
              'Utente': (g) => g['utente'] ?? 'automatico', 'Stato': 'stato', 'Messaggio': 'messaggio',
            }, limite: 50, tutte: () async => ((await apiDi(context).get('$_base/giri', query: {'righe': 'tutte'}) as Map)['giri'] as List).cast<Map>()),
          ],
          child: _registro.isEmpty
              ? const Text('Nessun giro.')
              : Column(children: [
                  for (final g in _registro)
                    ListTile(
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      leading: Icon(g['stato'] == 'ERRORE' ? Icons.error_outline : Icons.history,
                          color: g['stato'] == 'ERRORE' ? tema.colorScheme.error : null),
                      title: Text('${formatData(g['created_at'])} · ${_modalita(g['modalita'])} · ${g['origine']} · '
                          '${g['utente'] ?? 'automatico'}'),
                      subtitle: Text('${g['stato']} · ${g['messaggio'] ?? ''}'),
                      onTap: () async {
                        final d = await api.get('/api/v1/archivi/webhook/giri/${g['id']}') as Map;
                        if (mounted) setState(() => _giro = d.cast<String, dynamic>());
                      },
                    ),
                ]),
        ),
      ],
    );
  }

  String _titoloCampo(String nome) {
    for (final c in _campiEntita ?? const <Map<String, dynamic>>[]) {
      if (c['nome'] == nome) return '${c['titolo']}${c['multiplo'] == true ? ' (multiplo)' : ''}';
    }
    return switch (nome) {
      'ufCrm13Rup' => 'RUP',
      'assignedById' => 'Responsabile',
      _ => nome,
    };
  }
}

String _modalita(Object? m) => m == 'APPLICA' ? 'Applica' : 'Anteprima';

const _etichette = {
  'da_aggiornare': 'Da aggiornare',
  'aggiornato': 'Aggiornati',
  'allineato': 'Già allineati',
  'rup_non_in_bitrix': 'RUP non in Bitrix24',
  'rup_ambiguo': 'Ambigui',
  'rup_non_valido': 'RUP non validi',
  'senza_bitrix_id': 'Senza bitrix_id',
  'da_confermare': 'Da confermare',
  'errore': 'Errori',
};

class _EsitoGiro extends StatelessWidget {
  const _EsitoGiro(this.giro);
  final Map<String, dynamic> giro;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final conteggi = (giro['conteggi'] as Map? ?? const {}).cast<String, dynamic>();
    final righe = (giro['righe'] as List? ?? const []).cast<Map>();
    final inCorso = giro['stato'] == 'IN_CODA' || giro['stato'] == 'IN_CORSO';
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [
        if (inCorso) const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)),
        if (inCorso) const SizedBox(width: 8),
        Expanded(
          child: Text('${_modalita(giro['modalita'])}: ${inCorso ? 'in corso…' : giro['messaggio'] ?? giro['stato']}',
              style: TextStyle(color: giro['stato'] == 'ERRORE' ? tema.colorScheme.error : null)),
        ),
      ]),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 4, children: [
        for (final e in _etichette.entries)
          if ((conteggi[e.key] as num? ?? 0) > 0) Chip(label: Text('${e.value}: ${conteggi[e.key]}')),
      ]),
      if (righe.isNotEmpty) ...[
        ScaricaTabella(
          titolo: 'Allineamento con Bitrix24',
          intestazioni: const ['Contratto', 'Elemento Bitrix24', 'Titolo in Bitrix24', 'RUP (AURA)', 'Utente Bitrix24', 'Esito', 'Campi', 'Note'],
          righe: () => [
            for (final r in righe)
              [r['codice'] ?? r['contratto_id'], r['elemento_id'], r['titolo_bitrix'], r['rup_email'], r['utente_nome'],
                _etichette[r['stato']] ?? r['stato'], (r['campi'] as List? ?? const []).join(', '), r['messaggio']],
          ],
        ),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: TabellaLettura(DataTable(
            columns: const [
              DataColumn(label: Text('Contratto')),
              DataColumn(label: Text('Elemento Bitrix24')),
              DataColumn(label: Text('RUP (AURA)')),
              DataColumn(label: Text('Esito')),
              DataColumn(label: Text('Note')),
            ],
            rows: [
              for (final r in righe.take(500))
                DataRow(cells: [
                  DataCell(Text('${r['codice'] ?? r['contratto_id']}')),
                  DataCell(Text([r['elemento_id'], r['titolo_bitrix']].where((x) => x != null).join(' · '))),
                  DataCell(Text('${r['rup_email'] ?? ''}${r['utente_nome'] != null ? ' → ${r['utente_nome']}' : ''}')),
                  DataCell(Text(_etichette[r['stato']] ?? '${r['stato']}')),
                  DataCell(Text(r['messaggio'] as String? ??
                      ((r['campi'] as List?)?.isNotEmpty == true ? 'campi: ${(r['campi'] as List).join(', ')}' : ''))),
                ]),
            ],
          )),
        ),
      ],
    ]);
  }
}
