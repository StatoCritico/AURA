import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../patrimonio/api_patrimonio.dart';
import '../patrimonio/pagina_tabella.dart';
import '../permessi.dart';
import 'importa.dart';
import 'scheda_sede.dart';

part 'collegamenti_letture.dart';

const percorsoCollegamenti = '$percorsoEnergia/collegamenti';

/// Energia → Collegamenti (23/12/2026): Elyx ed Ento (configurazione, prova, sincronizzazione di siti e contatori con
/// anteprima, lettura di consumi, curve e produzione), i codici delle sedi e degli impianti nelle altre fonti e la fonte che
/// prevale («Impostazioni», la cambia l'amministratore). Le API delle due fonti non sono ancora state consegnate: la
/// pagina lo dice e la sincronizzazione resta ferma. API: /api/v1/energia/collegamenti.
class CollegamentiPagina extends StatefulWidget {
  const CollegamentiPagina({super.key});

  @override
  State<CollegamentiPagina> createState() => _CollegamentiPaginaState();
}

class _CollegamentiPaginaState extends State<CollegamentiPagina> with SingleTickerProviderStateMixin {
  late final TabController _sotto = TabController(length: 5, vsync: this, animationDuration: Duration.zero);
  late Future<List<Map<String, dynamic>>> _dati = _carica();
  int _giro = 0; // dopo un'importazione la griglia dei codici si ricarica

  static const _schede = [
    Scheda.testo('Elyx', suggerimento: 'Collegamento al gestionale Elyx'),
    Scheda.testo('Ento', suggerimento: 'Collegamento a Ento, anche con il suo server MCP'),
    Scheda.testo('Codici delle sedi', suggerimento: 'Codici e nomi con cui le altre fonti chiamano le sedi'),
    Scheda.testo('Codici degli impianti', suggerimento: 'Come le altre fonti chiamano gli impianti di produzione'),
    Scheda.testo('Impostazioni', suggerimento: 'Quale fonte prevale per le curve e per i consumi'),
  ];

  Future<List<Map<String, dynamic>>> _carica() => apiDi(context)
      .get(percorsoCollegamenti)
      .then((r) => ((r as Map<String, dynamic>)['collegamenti'] as List).cast<Map<String, dynamic>>());

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  Widget _fonte(String fonte) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        BarraSecondaria(schede: _schede, controller: _sotto),
        Expanded(
          child: Caricamento<List<Map<String, dynamic>>>(
            future: _dati,
            riprova: () => setState(() => _dati = _carica()),
            builder: (context, dati) => CollegamentoFonte(iniziale: dati.firstWhere((d) => d['fonte'] == fonte)),
          ),
        ),
      ]);

  @override
  Widget build(BuildContext context) =>
      TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
        _fonte('elyx'),
        _fonte('ento'),
        Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Align(
            alignment: Alignment.centerRight,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
              child: AzioneModifica(child: ImportaEnergia(suImportato: () => setState(() => _giro++))),
            ),
          ),
          Expanded(
            child: PaginaTabella(
              key: ValueKey('codici-$_giro'),
              tabella: 'energia_codici_sede',
              schede: _schede,
              controllerSchede: _sotto,
              filtriSuperiori: const [FiltroSuperiore('sede_id', 'sedi', 'Sede')],
            ),
          ),
        ]),
        PaginaTabella(tabella: 'energia_codici_impianto', schede: _schede, controllerSchede: _sotto),
        Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          BarraSecondaria(schede: _schede, controller: _sotto),
          const Expanded(child: ImpostazioniFonti()),
        ]),
      ]);
}

/// Una fonte: configurazione, prova e sincronizzazione.
class CollegamentoFonte extends StatefulWidget {
  const CollegamentoFonte({super.key, required this.iniziale});

  final Map<String, dynamic> iniziale;

  @override
  State<CollegamentoFonte> createState() => _CollegamentoFonteState();
}

class _CollegamentoFonteState extends State<CollegamentoFonte> with AutomaticKeepAliveClientMixin {
  static const _accessi = {
    'nessuna': 'Nessuno',
    'chiave': 'Chiave in un\'intestazione',
    'bearer': 'Token (Bearer)',
    'utente': 'Utente e password di servizio',
    'oauth': 'OAuth 2.0 (credenziali del client)',
  };

  late Map<String, dynamic> _c = widget.iniziale;
  late final _campi = {
    for (final k in ['url', 'intestazione', 'utente', 'url_token', 'url_mcp', 'note'])
      k: TextEditingController(text: '${_c[k] ?? ''}'),
    'segreto': TextEditingController(),
    'segreto_mcp': TextEditingController(),
  };
  late String _accesso = '${_c['autenticazione']}';
  bool _occupato = false;
  List<Map<String, dynamic>>? _righe; // anteprima della sincronizzazione
  final Map<String, int> _siti = {}; // sedi scelte per i siti senza abbinamento
  final Set<String> _escluse = {}; // righe tolte dall'utente: restano tolte anche se l'anteprima si rifà
  List<Voce> _sedi = const [];

  Set<String> get _scelte => {
        for (final x in _righe ?? const <Map<String, dynamic>>[])
          if (x['applicabile'] == true && x['automatico'] != true && !_escluse.contains(x['chiave'])) '${x['chiave']}',
      };

  String get _base => '$percorsoCollegamenti/${_c['fonte']}';

  @override
  bool get wantKeepAlive => true;

  @override
  void dispose() {
    for (final t in _campi.values) {
      t.dispose();
    }
    super.dispose();
  }

  Future<void> _esegui(Future<String?> Function(ApiClient api) azione) async {
    setState(() => _occupato = true);
    try {
      final messaggio = await azione(apiDi(context));
      if (mounted && messaggio != null) mostraMessaggio(context, messaggio);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<String?> _scrivi(ApiClient api, Map<String, dynamic> dati, [String fatto = 'Configurazione salvata']) async {
    final r = await api.put(_base, dati) as Map<String, dynamic>;
    setState(() => _c = r);
    return r['avviso'] as String? ?? fatto;
  }

  Future<void> _salva() => _esegui((api) async {
        final messaggio = await _scrivi(api, {
          for (final k in ['url', 'intestazione', 'utente', 'url_token', 'note', if (_c['ha_mcp'] == true) 'url_mcp'])
            k: _campi[k]!.text.trim(),
          'autenticazione': _accesso,
          for (final k in ['segreto', 'segreto_mcp'])
            if (_campi[k]!.text.isNotEmpty) k: _campi[k]!.text,
        });
        _campi['segreto']!.clear();
        _campi['segreto_mcp']!.clear();
        return messaggio;
      });

  Future<void> _prova(String cosa) => _esegui((api) async {
        final r = await api.post('$_base/prova', {'cosa': cosa}) as Map<String, dynamic>;
        setState(() => _c = r);
        return null;
      });

  Future<void> _confronta({bool conferma = false}) => _esegui((api) async {
        final scelte = _scelte;
        if (_sedi.isEmpty) _sedi = await ApiPatrimonio(api).voci('sedi');
        final r = await api.post('$_base/sincronizza', {
          'conferma': conferma,
          'siti': _siti,
          'righe': {
            if (conferma)
              for (final x in _righe!)
                if (scelte.contains(x['chiave'])) x['chiave']: x['impronta'],
          },
        }) as Map<String, dynamic>;
        if (conferma) {
          final fermate = (r['non_salvate'] as List).cast<Map<String, dynamic>>();
          setState(() {
            _righe = null;
            _siti.clear();
            _escluse.clear();
          });
          return '${r['salvate']} righe salvate${fermate.isEmpty ? '' : '; non salvate: '
              '${fermate.map((f) => '${f['chiave']} (${f['messaggio']})').join('; ')}'}';
        }
        setState(() => _righe = (r['righe'] as List).cast<Map<String, dynamic>>());
        return null;
      });

  Widget _testo(String campo, String etichetta, {String? aiuto, String? esempio, bool segreto = false}) => Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: TextField(
          key: ValueKey('campo-$campo'),
          controller: _campi[campo],
          obscureText: segreto,
          autocorrect: !segreto,
          enableSuggestions: !segreto,
          readOnly: soloConsultazione(context),
          minLines: campo == 'note' ? 2 : null,
          maxLines: campo == 'note' ? 5 : 1,
          decoration: InputDecoration(labelText: etichetta, helperText: aiuto, helperMaxLines: 3, hintText: esempio),
        ),
      );

  Widget _segreto(String campo, String etichetta) {
    final impostato = _c['${campo}_impostato'] == true;
    return Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Expanded(
        child: _testo(campo, etichetta,
            segreto: true,
            aiuto: impostato ? 'Impostato (cifrato, non si rilegge): scrivine uno nuovo per sostituirlo' : 'Non impostato'),
      ),
      if (impostato)
        AzioneModifica(
          child: IconButton(
            tooltip: 'Togli: $etichetta',
            onPressed: _occupato ? null : () => _esegui((api) => _scrivi(api, {campo: ''}, 'Tolto')),
            icon: const IconaElimina(),
          ),
        ),
    ]);
  }

  Widget _pulsante(String testo, IconData icona, VoidCallback? azione, {String? chiave}) => AzioneModifica(
        child: OutlinedButton.icon(
          key: chiave == null ? null : ValueKey(chiave),
          onPressed: _occupato ? null : azione,
          icon: Icon(icona),
          label: Text(testo),
        ),
      );

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final tema = Theme.of(context);
    final nome = '${_c['nome']}';
    final attivo = _c['attivo'] == true;
    return ListView(padding: const EdgeInsets.all(16), children: [
      if (_c['documentato'] != true)
        Card(
          color: tema.colorScheme.tertiaryContainer,
          margin: const EdgeInsets.only(bottom: 12),
          child: ListTile(
            leading: const Icon(Icons.hourglass_empty),
            title: Text('Le API di $nome non sono ancora state consegnate'),
            subtitle: const Text('Puoi già salvare indirizzo e accesso e provare se il sito risponde. La lettura dei dati si '
                'attiva quando il fornitore dà la documentazione.'),
          ),
        ),
      Sezione(
        titolo: 'Collegamento a $nome',
        azioni: [
          Tooltip(
            message: attivo ? 'Attivo' : 'Disattivato',
            child: AzioneModifica(
              child: Switch(
                value: attivo,
                onChanged: _occupato
                    ? null
                    : (v) => _esegui((api) => _scrivi(api, {'attivo': v}, v ? 'Collegamento attivo' : 'Collegamento disattivato')),
              ),
            ),
          ),
          const SizedBox(width: 8),
          AzioneModifica(
            child: FilledButton.tonalIcon(
              key: const ValueKey('salva-collegamento'),
              onPressed: _occupato ? null : _salva,
              icon: const Icon(Icons.save_outlined),
              label: const Text('Salva'),
            ),
          ),
        ],
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          _testo('url', 'Indirizzo delle API', esempio: 'https://…', aiuto: 'Quello dato dal fornitore. Solo https; se cambia il sito, '
              'il segreto salvato si toglie e va riscritto'),
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: DropdownButtonFormField<String>(
              key: const ValueKey('campo-autenticazione'),
              initialValue: _accesso,
              decoration: const InputDecoration(labelText: 'Accesso'),
              items: [for (final e in _accessi.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
              onChanged: consentito(context, (String? v) => setState(() => _accesso = v!)),
            ),
          ),
          if (_accesso == 'chiave') _testo('intestazione', 'Intestazione della chiave', esempio: 'Nome dell\'intestazione HTTP'),
          if (_accesso == 'utente' || _accesso == 'oauth') _testo('utente', _accesso == 'oauth' ? 'Client ID' : 'Utente di servizio'),
          if (_accesso == 'oauth') _testo('url_token', 'Indirizzo del token', esempio: 'https://…'),
          if (_accesso != 'nessuna')
            _segreto('segreto', switch (_accesso) {
              'chiave' => 'Chiave',
              'bearer' => 'Token',
              'utente' => 'Password di servizio',
              _ => 'Segreto del client',
            }),
          if (_c['ha_mcp'] == true) ...[
            _testo('url_mcp', 'Indirizzo del server MCP di $nome', esempio: 'https://…',
                aiuto: 'Facoltativo. L\'indirizzo non è pubblico: lo dà $nome con l\'accesso'),
            _segreto('segreto_mcp', 'Token del server MCP'),
          ],
          _testo('note', 'Note'),
        ]),
      ),
      Sezione(
        titolo: 'Prova',
        azioni: [
          _pulsante('Prova collegamento', Icons.network_check, _c['url'] == null ? null : () => _prova('api'), chiave: 'prova-api'),
          if (_c['ha_mcp'] == true) ...[
            const SizedBox(width: 8),
            _pulsante('Prova server MCP', Icons.hub_outlined, _c['url_mcp'] == null ? null : () => _prova('mcp'), chiave: 'prova-mcp'),
          ],
        ],
        child: _c['ultimo_controllo'] == null
            ? const Text('Mai provato.')
            : Text(
                'Ultimo controllo: ${formatData(_c['ultimo_controllo'])} · ${_c['ultimo_messaggio'] ?? ''}',
                style: TextStyle(
                  color: switch (_c['ultimo_esito']) {
                    'OK' => Colors.green.shade700,
                    'PARZIALE' => Colors.orange.shade800,
                    _ => tema.colorScheme.error,
                  },
                ),
              ),
      ),
      _sincronizzazione(tema, nome, attivo),
      LettureFonte(base: _base, nome: nome, pronta: attivo && _c['documentato'] == true, documentato: _c['documentato'] == true),
    ]);
  }

  Widget _sincronizzazione(ThemeData tema, String nome, bool attivo) {
    final righe = _righe;
    final automatici = righe?.where((x) => x['automatico'] == true).length ?? 0;
    return Sezione(
      titolo: 'Sincronizzazione di siti e contatori',
      azioni: [
        _pulsante('Confronta', Icons.compare_arrows, attivo && _c['documentato'] == true ? _confronta : null, chiave: 'confronta'),
        if (righe != null) ...[
          const SizedBox(width: 8),
          AzioneModifica(
            child: FilledButton(
              key: const ValueKey('applica'),
              onPressed: _occupato || _scelte.length + automatici == 0 ? null : () => _confronta(conferma: true),
              child: Text('Salva le ${_scelte.length} scelte${automatici == 0 ? '' : ' e i $automatici siti abbinati'}'),
            ),
          ),
        ],
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('AURA legge siti e punti di misura da $nome, mostra le differenze con le sedi e i contatori e salva solo le righe che '
            'confermi. I siti con il codice della sede di AURA si abbinano da soli. Non scrive mai in $nome.'),
        if (_c['ultima_sincronizzazione'] != null) Text('Ultima: ${formatData(_c['ultima_sincronizzazione'])}'),
        if (righe != null && righe.isEmpty) const Text('La fonte non ha dato né siti né punti.'),
        if (righe != null)
          for (final x in righe.where((x) => x['esito'] != 'invariato')) _riga(tema, x),
        if (righe != null && righe.isNotEmpty) Text('Invariate: ${righe.where((x) => x['esito'] == 'invariato').length}'),
      ]),
    );
  }

  Widget _riga(ThemeData tema, Map<String, dynamic> x) {
    if (x['automatico'] == true) {
      return ListTile(
        dense: true,
        contentPadding: EdgeInsets.zero,
        leading: const Icon(Icons.link),
        title: Text('Sito ${x['descrizione']} – abbinato dal codice della sede'),
        subtitle: Text((x['campi'] as List).map((c) => '${(c as Map)['dopo']}').join()),
      );
    }
    final chiave = '${x['chiave']}';
    final applicabile = x['applicabile'] == true;
    final proposte = (x['proposte'] as List).cast<Map<String, dynamic>>();
    final idProposti = {for (final p in proposte) p['id'] as int};
    final daScegliere = x['oggetto'] == 'sito' && (x['esito'] == 'senza_sede' || _siti.containsKey(x['riferimento']));
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      CheckboxListTile(
        key: ValueKey('riga-$chiave'),
        dense: true,
        contentPadding: EdgeInsets.zero,
        controlAffinity: ListTileControlAffinity.leading,
        value: _scelte.contains(chiave),
        onChanged: !applicabile || _occupato
            ? null
            : (v) => setState(() => v == true ? _escluse.remove(chiave) : _escluse.add(chiave)),
        title: Text('${x['oggetto'] == 'sito' ? 'Sito' : 'Punto'} ${x['descrizione']} – ${switch (x['esito']) {
          'nuovo' => 'nuovo',
          'aggiorna' => 'da aggiornare',
          'senza_sede' => 'senza sede',
          'segnalato' => 'segnalazione',
          _ => 'errore',
        }}'),
        subtitle: Text([
          if (x['messaggio'] != null) '${x['messaggio']}',
          for (final c in (x['campi'] as List).cast<Map<String, dynamic>>()) '${c['etichetta']}: ${c['prima']} → ${c['dopo']}',
        ].join(' · ')),
      ),
      if (daScegliere)
        Padding(
          padding: const EdgeInsets.only(left: 48, bottom: 8),
          child: DropdownButton<int>(
            key: ValueKey('sede-${x['riferimento']}'),
            isExpanded: true,
            value: _siti[x['riferimento']],
            hint: Text(proposte.isEmpty ? 'Scegli la sede' : 'Proposta: ${proposte.first['etichetta']}'),
            items: [
              for (final p in proposte) DropdownMenuItem(value: p['id'] as int, child: Text('★ ${p['etichetta']}')),
              for (final s in _sedi)
                if (!idProposti.contains(s.id)) DropdownMenuItem(value: s.id, child: Text(s.etichetta)),
            ],
            onChanged: _occupato
                ? null
                : (v) {
                    _siti['${x['riferimento']}'] = v!;
                    _confronta(); // l'anteprima si rifà con la sede scelta
                  },
          ),
        ),
    ]);
  }
}
