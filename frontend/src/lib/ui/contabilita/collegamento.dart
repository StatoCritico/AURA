import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'collegamento_fornitore.dart';
import 'collegamento_mappatura.dart';
import 'collegamento_sincronizza.dart';
import 'comune.dart';

const percorsoCollegamento = '$baseContabilita/collegamento';

/// Contabilità → Gestionale contabile: da dove arrivano le fatture (cartella di file o web service SOAP), configurazione, WSDL,
/// abbinamento delle operazioni, prova, sincronizzazione con anteprima, registro. Finché il fornitore non dà i riferimenti
/// la pagina lo dice e il web service resta fermo. API: /api/v1/contabilita/collegamento.
class CollegamentoContabilePagina extends StatefulWidget {
  const CollegamentoContabilePagina({super.key});

  @override
  State<CollegamentoContabilePagina> createState() => _CollegamentoContabilePaginaState();
}

class _CollegamentoContabilePaginaState extends State<CollegamentoContabilePagina> {
  late Future<Map<String, dynamic>> _dati;

  @override
  void initState() {
    super.initState();
    _dati = _carica();
  }

  Future<Map<String, dynamic>> _carica() async =>
      await context.read<ApiClient>().get(percorsoCollegamento) as Map<String, dynamic>;

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: () => setState(() => _dati = _carica()),
        builder: (_, dati) => _Collegamento(iniziale: dati),
      );
}

const nomiAccessi = {
  'nessuna': 'Nessuno',
  'basic': 'Utente e password (Basic)',
  'chiave': 'Chiave in un\'intestazione HTTP',
  'wsse_testo': 'WS-Security, password in chiaro',
  'wsse_digest': 'WS-Security, password cifrata (digest)',
  'sessione': 'Sessione (un\'operazione di accesso)',
};

class _Collegamento extends StatefulWidget {
  const _Collegamento({required this.iniziale});

  final Map<String, dynamic> iniziale;

  @override
  State<_Collegamento> createState() => _CollegamentoState();
}

class _CollegamentoState extends State<_Collegamento> with AutomaticKeepAliveClientMixin {
  late Map<String, dynamic> _c;
  late final Map<String, TextEditingController> _campi;
  late String _tipo;
  late String _accesso;
  bool _occupato = false;
  int _giro = 0; // dopo una sincronizzazione il registro si rilegge

  static const _testi = ['nome', 'cartella', 'url_wsdl', 'endpoint', 'utente', 'intestazione', 'intervallo_ore', 'ora', 'note'];

  @override
  void initState() {
    super.initState();
    _c = widget.iniziale;
    _campi = {for (final k in _testi) k: TextEditingController(text: '${_c[k] ?? ''}'), 'segreto': TextEditingController()};
    _tipo = '${_c['tipo']}';
    _accesso = '${_c['autenticazione'] ?? 'nessuna'}';
  }

  @override
  bool get wantKeepAlive => true;

  @override
  void dispose() {
    for (final t in _campi.values) {
      t.dispose();
    }
    super.dispose();
  }

  bool get _modificabile => _c['modificabile'] == true && !soloConsultazione(context);
  bool get _soap => _tipo == 'soap';
  int get _operazioni => _c['operazioni'] as int? ?? 0;
  String get _nome => (_c['nome'] as String?)?.isNotEmpty == true ? '${_c['nome']}' : 'gestionale contabile';

  Future<void> _esegui(Future<String?> Function(ApiClient api) azione) async {
    setState(() => _occupato = true);
    try {
      final messaggio = await azione(context.read<ApiClient>());
      if (mounted && messaggio != null) mostraMessaggio(context, messaggio);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  void _aggiorna(Map<String, dynamic> c) {
    if (mounted) setState(() => _c = c);
  }

  Future<String?> _scrivi(ApiClient api, Map<String, dynamic> dati, String fatto) async {
    final r = await api.put(percorsoCollegamento, dati) as Map<String, dynamic>;
    _aggiorna(r);
    return r['avviso'] as String? ?? fatto;
  }

  Map<String, dynamic>? _daSalvare() {
    int? intero(String k) => int.tryParse(_campi[k]!.text.trim());
    for (final (k, nome) in [('intervallo_ore', 'Ogni quante ore'), ('ora', 'Non prima delle ore')]) {
      if (_campi[k]!.text.trim().isNotEmpty && intero(k) == null) {
        mostraErrore(context, '$nome: scrivi un numero intero');
        return null;
      }
    }
    return {
      'tipo': _tipo,
      for (final k in ['nome', 'cartella', 'url_wsdl', 'endpoint', 'utente', 'intestazione', 'note']) k: _campi[k]!.text.trim(),
      'autenticazione': _accesso,
      'intervallo_ore': intero('intervallo_ore'),
      'ora': intero('ora'),
      if (_campi['segreto']!.text.isNotEmpty) 'segreto': _campi['segreto']!.text,
    };
  }

  Future<void> _salva() async {
    final dati = _daSalvare();
    if (dati == null) return;
    await _esegui((api) async {
      final m = await _scrivi(api, dati, 'Configurazione salvata');
      _campi['segreto']!.clear();
      return m;
    });
  }

  Future<void> _prova() => _esegui((api) async {
        _aggiorna(await api.post('$percorsoCollegamento/prova', <String, dynamic>{}) as Map<String, dynamic>);
        return null;
      });

  Future<void> _leggiWsdl() async {
    final dati = _daSalvare();
    if (dati == null) return;
    await _esegui((api) async {
      await _scrivi(api, dati, '');
      _campi['segreto']!.clear();
      final r = await api.post('$percorsoCollegamento/wsdl', <String, dynamic>{}) as Map<String, dynamic>;
      _aggiorna(r);
      return r['avviso'] as String? ?? 'WSDL letto: ${r['operazioni']} operazioni';
    });
  }

  Future<void> _caricaWsdl() async {
    final file = await scegliFiles(['wsdl', 'xsd', 'xml', 'zip']);
    if (file.isEmpty || !mounted) return;
    await _esegui((api) async {
      final r = await api.postMultipartFiles('$percorsoCollegamento/wsdl',
          campi: {}, campoFile: 'file', files: [for (final f in file) (f.name, f.bytes)]) as Map<String, dynamic>;
      _aggiorna(r);
      setState(() => _tipo = 'soap');
      return r['avviso'] as String? ?? 'WSDL letto: ${r['operazioni']} operazioni';
    });
  }

  Future<void> _attiva(bool v) => _esegui((api) => _scrivi(api, {'attivo': v}, v ? 'Collegamento attivo' : 'Collegamento disattivato'));

  // ------------------------------------------------------------------------- parti

  Widget _testo(String k, String etichetta, {String? aiuto, String? esempio, bool segreto = false, bool breve = false}) => Padding(
        padding: const EdgeInsets.only(bottom: 10),
        child: SizedBox(
          width: breve ? 220 : null,
          child: TextField(
            key: ValueKey('campo-$k'),
            controller: _campi[k],
            obscureText: segreto,
            autocorrect: !segreto,
            enableSuggestions: !segreto,
            readOnly: !_modificabile,
            keyboardType: breve ? TextInputType.number : null,
            minLines: k == 'note' ? 2 : null,
            maxLines: k == 'note' ? 4 : 1,
            decoration: InputDecoration(labelText: etichetta, helperText: aiuto, helperMaxLines: 4, hintText: esempio),
          ),
        ),
      );

  Widget _pulsante(String testo, IconData icona, VoidCallback? azione, {String? chiave, bool admin = true}) => AzioneModifica(
        consultazione: admin ? !_modificabile : null,
        child: OutlinedButton.icon(
          key: chiave == null ? null : ValueKey(chiave),
          onPressed: _occupato ? null : azione,
          icon: Icon(icona),
          label: Text(testo),
        ),
      );

  Widget _stato(ThemeData tema) {
    final attivo = _c['attivo'] == true;
    final manca = (_c['mancanze'] as List).cast<String>();
    final senzaRiferimenti = _c['tipo'] == 'soap' && _operazioni == 0;
    return Card(
      color: attivo ? tema.colorScheme.secondaryContainer : tema.colorScheme.tertiaryContainer,
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Icon(attivo ? Icons.link : Icons.hourglass_empty),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                attivo
                    ? (_c['tipo'] == 'soap' ? 'Collegato al web service ($_nome)' : 'Le fatture si leggono dalla cartella «${_c['cartella']}»')
                    : senzaRiferimenti
                        ? 'Web service: riferimenti non ancora disponibili'
                        : 'Collegamento non attivo',
                style: tema.textTheme.titleMedium,
              ),
            ),
            AzioneModifica(
              consultazione: !_modificabile,
              child: Switch(key: const ValueKey('attivo'), value: attivo, onChanged: _occupato ? null : _attiva),
            ),
          ]),
          const SizedBox(height: 4),
          Text(senzaRiferimenti
              ? 'Il fornitore non ha ancora dato WSDL, credenziali ed elenco delle operazioni: AURA non sa quali dati il gestionale '
                  'possa dare. Nel frattempo le fatture si possono leggere da una cartella.'
              : 'Dal gestionale AURA legge soltanto: non modifica nulla.'),
          for (final m in manca) Text('• Manca: $m'),
          if (_c['modificabile'] != true) const Text('La configurazione la cambia l\'amministratore.'),
          TextButton.icon(
            key: const ValueKey('richiesta-fornitore'),
            onPressed: () => mostraRichiestaFornitore(context),
            icon: const Icon(Icons.mail_outline),
            label: const Text('Che cosa chiedere al fornitore'),
          ),
        ]),
      ),
    );
  }

  List<Widget> _campiCartella() => [
        _testo('cartella', 'Sottocartella dell\'archivio', esempio: 'FATTURE',
            aiuto: 'Dentro la cartella CONTRATTI. Mettici i file XML, p7m o zip delle fatture, anche in sottocartelle: AURA li legge senza '
                'spostarli né modificarli, e quelli già registrati non si ripetono'),
      ];

  List<Widget> _campiSoap(ThemeData tema) {
    final impostato = _c['segreto_impostato'] == true;
    return [
      _testo('nome', 'Nome del gestionale', esempio: 'NFS'),
      _testo('url_wsdl', 'Indirizzo del WSDL', esempio: 'https://…?wsdl',
          aiuto: _c['host_interni'] == true
              ? 'Quello dato dal fornitore'
              : 'Quello dato dal fornitore. Un server della rete interna va prima aggiunto a CONTABILITA_HOST_INTERNI da chi gestisce '
                  'l\'installazione'),
      Wrap(spacing: 8, runSpacing: 8, children: [
        _pulsante('Leggi il WSDL', Icons.download_outlined, _leggiWsdl, chiave: 'leggi-wsdl'),
        _pulsante('Carica WSDL e XSD', Icons.upload_file_outlined, _caricaWsdl, chiave: 'carica-wsdl'),
      ]),
      Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Text(_operazioni == 0
            ? 'WSDL non ancora letto.'
            : 'Servizio «${_c['servizio']}»: $_operazioni operazioni, lette il ${formatData(_c['wsdl_letto_il'])}.'),
      ),
      for (final a in (_c['avvisi_wsdl'] as List).take(5)) Text('• $a', style: TextStyle(color: tema.colorScheme.error)),
      _testo('endpoint', 'Indirizzo del servizio', esempio: _c['indirizzo_wsdl'] as String?,
          aiuto: _operazioni == 0
              ? 'Facoltativo: vuoto = quello scritto nel WSDL, se è sullo stesso sito'
              : _c['indirizzo_usato'] != null
                  ? 'In uso: ${_c['indirizzo_usato']}'
                  : 'Il WSDL indica ${_c['indirizzo_wsdl'] ?? 'nessun indirizzo'}: scrivi l\'indirizzo per confermarlo'),
      Padding(
        padding: const EdgeInsets.only(bottom: 10),
        child: DropdownButtonFormField<String>(
          key: const ValueKey('campo-autenticazione'),
          initialValue: _accesso,
          isExpanded: true,
          decoration: const InputDecoration(labelText: 'Accesso'),
          items: [for (final e in nomiAccessi.entries) DropdownMenuItem(value: e.key, child: Text(e.value, overflow: TextOverflow.ellipsis))],
          onChanged: _modificabile ? (v) => setState(() => _accesso = v!) : null,
        ),
      ),
      if (_accesso == 'chiave') _testo('intestazione', 'Nome dell\'intestazione', esempio: 'X-Api-Key'),
      if (_accesso != 'nessuna' && _accesso != 'chiave') _testo('utente', 'Utente tecnico'),
      if (_accesso != 'nessuna')
        Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Expanded(
            child: _testo('segreto', _accesso == 'chiave' ? 'Chiave' : 'Password',
                segreto: true,
                aiuto: impostato
                    ? 'Impostata (cifrata, non si rilegge): scrivine una nuova per sostituirla. Se cambi sito va riscritta'
                    : _c['cifratura'] == true
                        ? 'Non impostata'
                        : 'Per salvarla serve CHIAVE_CIFRATURA nell\'installazione'),
          ),
          if (impostato)
            AzioneModifica(
              consultazione: !_modificabile,
              child: IconButton(
                tooltip: 'Togli la password salvata',
                onPressed: _occupato ? null : () => _esegui((api) => _scrivi(api, {'segreto': ''}, 'Tolta')),
                icon: const IconaElimina(),
              ),
            ),
        ]),
      if (_accesso == 'sessione') const Text('L\'operazione di accesso e dove va l\'identificativo si indicano in «Abbinamento delle operazioni».'),
    ];
  }

  Widget _configurazione(ThemeData tema) => Sezione(
        titolo: 'Da dove arrivano le fatture',
        azioni: [
          AzioneModifica(
            consultazione: !_modificabile,
            child: FilledButton.tonalIcon(
              key: const ValueKey('salva-collegamento'),
              onPressed: _occupato ? null : _salva,
              icon: const Icon(Icons.save_outlined),
              label: const Text('Salva'),
            ),
          ),
        ],
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          SegmentedButton<String>(
            segments: const [
              ButtonSegment(value: 'cartella', label: Text('Cartella'), icon: Icon(Icons.folder_outlined)),
              ButtonSegment(value: 'soap', label: Text('Web service'), icon: Icon(Icons.cloud_outlined)),
            ],
            selected: {_tipo},
            showSelectedIcon: false,
            onSelectionChanged: _modificabile ? (v) => setState(() => _tipo = v.first) : null,
          ),
          const SizedBox(height: 12),
          ...(_soap ? _campiSoap(tema) : _campiCartella()),
          const SizedBox(height: 8),
          Text('Giro periodico', style: tema.textTheme.titleSmall),
          const Text('Facoltativo: AURA controlla da sola se ci sono fatture nuove. Senza un intervallo si sincronizza solo a mano.'),
          const SizedBox(height: 8),
          Wrap(spacing: 12, children: [
            _testo('intervallo_ore', 'Ogni quante ore', breve: true, esempio: '24'),
            _testo('ora', 'Non prima delle ore (0-23)', breve: true, esempio: '5'),
          ]),
          SwitchListTile(
            key: const ValueKey('automatico'),
            contentPadding: EdgeInsets.zero,
            title: const Text('Registra da solo le fatture nuove'),
            subtitle: const Text('Solo quelle con il CIG di un contratto. Spento: il giro le conta e tu le confermi in «Sincronizza»'),
            value: _c['automatico'] == true,
            onChanged: _occupato || !_modificabile ? null : (v) => _esegui((api) => _scrivi(api, {'automatico': v}, 'Salvato')),
          ),
          _testo('note', 'Note'),
        ]),
      );

  Widget _provaGenerale(ThemeData tema) => Sezione(
        titolo: 'Prova',
        azioni: [_pulsante('Prova il collegamento', Icons.network_check, _prova, chiave: 'prova', admin: false)],
        child: _c['ultimo_controllo'] == null
            ? const Text('Mai provato.')
            : Text(
                'Ultimo controllo: ${formatData(_c['ultimo_controllo'])} · ${_c['ultimo_messaggio'] ?? ''}',
                style: TextStyle(
                  color: switch (_c['ultimo_esito']) {
                    'OK' => Colors.green.shade800,
                    'PARZIALE' => tema.colorScheme.onSurface,
                    _ => tema.colorScheme.error,
                  },
                ),
              ),
      );

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final tema = Theme.of(context);
    return ListView(padding: const EdgeInsets.all(12), children: [
      _stato(tema),
      _configurazione(tema),
      _provaGenerale(tema),
      if (_c['tipo'] == 'soap' && _operazioni > 0) ...[
        MappaturaSezione(
          key: ValueKey('mappatura-${_c['wsdl_letto_il']}'),
          collegamento: _c,
          modificabile: _modificabile,
          suCambiato: _aggiorna,
        ),
      ],
      SincronizzaSezione(attivo: _c['attivo'] == true, cartella: _c['tipo'] != 'soap', suFatto: () => setState(() => _giro++)),
      RegistroSezione(key: ValueKey('registro-$_giro')),
    ]);
  }
}
