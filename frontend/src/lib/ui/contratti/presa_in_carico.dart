import 'package:flutter/material.dart';

import '../comuni.dart';
import '../../api/api_client.dart';
import '../permessi.dart';
import 'contratti_api.dart';
import 'proposte.dart';

/// L'unico campo che l'ufficio amministrativo modifica nella presa in carico (decisione dell'11/12):
/// l'oggetto esteso; il compatto lo genera AURA.
const campiAmministrativo = {'oggetto_esteso'};

/// Messaggio di «Crea contratto» su una proposta non presa in carico né assegnata (lo stesso dell'API).
const messaggioPrimaPrendi = 'Prima prendi in carico la proposta o assegnala a un collega';

/// Messaggio di «Crea contratto» con l'oggetto esteso non confermato (lo stesso dell'API).
const messaggioConfermaOggetto = 'Conferma o scrivi l\'oggetto esteso';

/// Etichetta di un assegnatario: nome e sigla (o «senza sigla»).
String etichettaAssegnatario(Map<String, dynamic> a) {
  final nome = a['nome_completo'] ?? a['nome'] ?? a['email'] ?? a['username'] ?? a['id'];
  final sigla = a['sigla_contratti'] ?? a['sigla'];
  return sigla == null || '$sigla'.isEmpty ? '$nome (senza sigla)' : '$nome · $sigla';
}

/// La sigla dell'assegnatario (va nel codice e nella cartella del contratto); null se non l'ha.
String? siglaAssegnatario(Map<String, dynamic> a) {
  final sigla = a['sigla_contratti'] ?? a['sigla'];
  return sigla == null || '$sigla'.isEmpty ? null : '$sigla';
}

/// Popup con un messaggio che blocca un'azione (per esempio «Crea contratto» non ancora possibile).
Future<void> mostraBlocco(BuildContext context, String titolo, String messaggio) => showDialog<void>(
  context: context,
  builder: (c) => AlertDialog(
    icon: Icon(Icons.block, color: Theme.of(c).colorScheme.error),
    title: Text(titolo),
    content: SizedBox(width: 480, child: Text(messaggio)),
    actions: [FilledButton(onPressed: () => Navigator.pop(c), child: const Text('Ho capito'))],
  ),
);

/// Scheda «Presa in carico» di Contratti, per l'ufficio amministrativo: si apre sulle proposte da
/// prendere in carico (inviate); con il filtro anche le prese in carico, create e respinte. La
/// proposta scelta si evidenzia e mostra sempre tre pulsanti: «Prendi in carico» (a te), «Assegna a
/// collega» (un amministrativo con la sigla) e «Crea contratto» (popup se la proposta non è presa in
/// carico né assegnata, o se l'oggetto esteso non è confermato). Dei dati, tutti in sola lettura,
/// si modifica solo l'oggetto esteso («Conferma oggetto»); l'oggetto compatto lo genera AURA, con
/// l'anteprima. «Respingi» rimanda la proposta al RUP con il motivo.
class PresaInCaricoPage extends StatefulWidget {
  const PresaInCaricoPage({super.key, this.solaLettura = false});

  final bool solaLettura;

  static const stati = ['inviata', 'presa_in_carico', 'creata', 'respinta'];

  @override
  State<PresaInCaricoPage> createState() => _PresaInCaricoPageState();
}

class _PresaInCaricoPageState extends State<PresaInCaricoPage> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  late Future<Map<String, dynamic>> _riferimenti = _api.riferimenti()..ignore();
  String _stato = 'inviata';
  late Future<List<Map<String, dynamic>>> _elenco = _api.presaInCarico(stato: _stato)..ignore();
  Map<String, dynamic>? _proposta;
  Map<String, String> _errori = const {};
  bool _lavoro = false;
  final _editor = GlobalKey<EditorPropostaState>();

  void _ricaricaElenco() => setState(() {
    _elenco = _api.presaInCarico(stato: _stato)..ignore();
  });

  String get _statoProposta => '${_proposta?['stato'] ?? ''}';

  /// Le azioni (prendi, assegna, oggetto, respingi, crea) valgono finché il contratto non è creato.
  bool get _gestibile => !widget.solaLettura && (_statoProposta == 'inviata' || _statoProposta == 'presa_in_carico');

  Future<void> _apri(String id) => _esegui(() async {
    final p = await _api.proposta(id);
    if (mounted) {
      setState(() {
        _proposta = p;
        _errori = const {};
      });
    }
  });

  Future<void> _esegui(Future<void> Function() azione) async {
    setState(() => _lavoro = true);
    try {
      await azione();
    } catch (e) {
      if (!mounted) return;
      final errori = erroriProposta(e);
      setState(() {
        _errori = errori;
        _lavoro = false; // niente attesa animata sotto il popup
      });
      if (e is ApiException && e.status == 422 && errori.isEmpty) {
        await mostraBlocco(context, 'Operazione non possibile', e.messaggio);
      } else if (errori.isEmpty) {
        mostraErrore(context, e);
      } else {
        await mostraCampiDaSistemare(context, errori);
      }
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  void _aggiorna(Map<String, dynamic> nuovo) {
    setState(() => _proposta = {...?_proposta, ...nuovo});
    _ricaricaElenco();
  }

  void _avvisi(Map<String, dynamic> risposta, String messaggio) {
    final avvisi = (risposta['avvisi'] as List? ?? const []);
    if (mounted) mostraMessaggio(context, [messaggio, ...avvisi.map((a) => '$a')].join(' · '));
  }

  /// «Conferma oggetto»: salva l'oggetto esteso (il compatto lo genera AURA).
  Future<void> _confermaOggetto() => _esegui(() async {
    final editor = _editor.currentState;
    if (editor == null) return;
    _aggiorna(await _api.oggettiProposta('${_proposta!['id']}', editor.oggettoEsteso));
    if (mounted) mostraMessaggio(context, 'Oggetto esteso confermato: ${_proposta?['oggetto_compatto'] ?? ''}');
  });

  Future<void> _prendi() => _esegui(() async {
    final r = await _api.prendiProposta('${_proposta!['id']}');
    _aggiorna(r);
    _avvisi(r, 'Proposta presa in carico: è assegnata a te');
  });

  Future<void> _assegnaCollega() async {
    final scelto = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (_) => _DialogoColleghi(api: _api),
    );
    if (scelto == null) return;
    await _esegui(() async {
      final r = await _api.assegnaProposta('${_proposta!['id']}', scelto['id'] as Object);
      _aggiorna(r);
      _avvisi(r, 'Proposta assegnata a ${etichettaAssegnatario(scelto)}: riceve un avviso per e-mail');
    });
  }

  Future<void> _respingi() async {
    final motivo = await showDialog<String>(context: context, builder: (_) => const _DialogoRespingi());
    if (motivo == null) return;
    await _esegui(() async {
      _aggiorna(await _api.respingiProposta('${_proposta!['id']}', motivo));
      if (mounted) mostraMessaggio(context, 'Proposta respinta: il RUP riceve il motivo per e-mail');
    });
  }

  Future<void> _creaContratto() async {
    final p = _proposta!;
    // gli stessi controlli dell'API, prima della conferma (l'API li ripete: 422 → popup)
    if (p['stato'] != 'presa_in_carico' || p['assegnatario_id'] == null) {
      await mostraBlocco(context, 'Contratto non creato', messaggioPrimaPrendi);
      return;
    }
    if (_editor.currentState?.oggettoDaConfermare ?? p['oggetto_confermato'] != true) {
      setState(() => _errori = {'oggetto_esteso': messaggioConfermaOggetto});
      await mostraBlocco(
        context,
        'Contratto non creato',
        '$messaggioConfermaOggetto: controlla l\'oggetto esteso e premi «Conferma oggetto».',
      );
      return;
    }
    if (!mounted) return;
    final ok = await conferma(
      context,
      'Creare il contratto?',
      'Si crea il contratto «${p['oggetto_compatto'] ?? ''}» assegnato a ${p['assegnatario_nome'] ?? '—'}: la sua '
          'sigla va nel codice e nella cartella (fissa dalla nascita), il codice lo assegna l\'archivio. Si crea anche '
          'la cartella sul server con le dichiarazioni di assenza di conflitto di interessi del RUP e del DEC o DL '
          '(modelli da sostituire con quelli dell\'ufficio); il RUP e l\'assegnatario ricevono un avviso per e-mail.',
    );
    if (!ok) return;
    await _esegui(() async {
      final esito = await _api.creaContrattoDaProposta('${p['id']}');
      if (!mounted) return;
      final contratto = (esito['contratto'] as Map?)?.cast<String, dynamic>();
      _aggiorna({
        'stato': 'creata',
        'contratto': ?contratto,
        if (contratto?['id'] != null) 'contratto_id': contratto!['id'],
        'cartella': ?esito['cartella'],
        'documenti': ?esito['documenti'],
      });
      setState(() => _lavoro = false);
      await mostraEsitoCreazione(context, esito);
    });
  }

  Future<void> _riprovaCartella() => _esegui(() async {
    final esito = await _api.riprovaCartella('${_proposta!['id']}');
    if (!mounted) return;
    _aggiorna({'cartella': ?esito['cartella'], 'documenti': ?esito['documenti']});
    setState(() => _lavoro = false);
    await mostraEsitoCreazione(context, esito, titolo: 'Cartella e dichiarazioni');
  });

  Widget _filtro() => Padding(
    padding: const EdgeInsets.all(12),
    child: TestoGuida(
      titolo: 'Stato delle proposte',
      testo:
          'Inviate: da prendere in carico. Prese in carico: in lavorazione. Create: il contratto c\'è. '
          'Respinte: tornate al RUP con il motivo.',
      child: Wrap(
        spacing: 6,
        runSpacing: 6,
        children: [
          for (final s in PresaInCaricoPage.stati)
            ChoiceChip(
              label: Text(switch (s) {
                'inviata' => 'Da prendere in carico',
                'presa_in_carico' => 'Prese in carico',
                'creata' => 'Create',
                _ => 'Respinte',
              }),
              selected: _stato == s,
              onSelected: (_) {
                _stato = s;
                _ricaricaElenco();
              },
            ),
        ],
      ),
    ),
  );

  Widget _elencoProposte(ThemeData tema) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      _filtro(),
      const Divider(height: 1),
      Expanded(
        child: Caricamento<List<Map<String, dynamic>>>(
          future: _elenco,
          riprova: _ricaricaElenco,
          builder: (context, proposte) => proposte.isEmpty
              ? const Center(child: Text('Nessuna proposta in questo stato'))
              : ListView(
                  children: [
                    for (final p in proposte)
                      ListTile(
                        key: ValueKey('presa-${p['id']}'),
                        selected: _proposta?['id'] == p['id'],
                        selectedTileColor: tema.colorScheme.primaryContainer.withValues(alpha: 0.5),
                        title: Text(
                          '${p['oggetto_esteso'] ?? p['oggetto_rup'] ?? 'Senza oggetto'}',
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                        ),
                        subtitle: Text(
                          [
                            '${p['rup_nome'] ?? p['rup_email'] ?? ''}',
                            if (p['inviata_il'] != null) 'inviata il ${formatData(p['inviata_il'])}',
                            if (p['assegnatario_nome'] != null) 'a ${p['assegnatario_nome']}',
                            if (codiceContrattoDi(p) != null) 'contratto ${codiceContrattoDi(p)}',
                          ].where((x) => x.isNotEmpty).join(' · '),
                        ),
                        trailing: StatoPropostaChip(p['stato'] as String?),
                        onTap: () => _apri('${p['id']}'),
                      ),
                  ],
                ),
        ),
      ),
    ],
  );

  /// Un pulsante con la sua guida, attivo solo se la proposta si può ancora gestire.
  Widget _pulsante(String titolo, String guida, Widget Function(VoidCallback?) pulsante, VoidCallback azione) =>
      TestoGuida(
        titolo: titolo,
        testo: guida,
        child: AzioneModifica(
          consultazione: widget.solaLettura,
          child: pulsante(_lavoro || !_gestibile ? null : azione),
        ),
      );

  Widget _intestazione(ThemeData tema, Map<String, dynamic> p) {
    final stato = _statoProposta;
    final codice = codiceContrattoDi(p);
    final documenti = (p['documenti'] as List? ?? const []);
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            spacing: 12,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              StatoPropostaChip(stato),
              Text('RUP: ${p['rup_nome'] ?? p['rup_email'] ?? '—'}'),
              if (p['inviata_il'] != null) Text('inviata il ${formatData(p['inviata_il'])}'),
              Text(
                p['assegnatario_nome'] == null ? 'Non ancora assegnata' : 'Assegnata a ${p['assegnatario_nome']}',
                key: const ValueKey('assegnatario'),
              ),
              if (p['presa_il'] != null)
                Text(
                  'da ${p['presa_da_nome'] ?? '—'} il ${formatData(p['presa_il'])}',
                  style: tema.textTheme.bodySmall,
                ),
            ],
          ),
          const SizedBox(height: 8),
          // i tre pulsanti della proposta scelta, sempre visibili (decisione dell'11/12)
          Wrap(
            spacing: 12,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              _pulsante(
                'Prendi in carico',
                'La proposta è assegnata a te: la tua sigla andrà nel codice e nella cartella del contratto.',
                (az) => FilledButton.tonalIcon(
                  onPressed: az,
                  icon: const Icon(Icons.assignment_ind_outlined),
                  label: const Text('Prendi in carico'),
                ),
                _prendi,
              ),
              _pulsante(
                'Assegna a collega',
                'Scegli un collega dell\'ufficio amministrativo (con la sigla per i contratti): la proposta è '
                    'assegnata a lui, che riceve un avviso per e-mail. Si può riassegnare fino alla creazione.',
                (az) => OutlinedButton.icon(
                  onPressed: az,
                  icon: const Icon(Icons.forward_to_inbox_outlined),
                  label: const Text('Assegna a collega'),
                ),
                _assegnaCollega,
              ),
              _pulsante(
                'Crea contratto',
                'Crea il contratto con l\'assegnatario della proposta (codice dell\'archivio, fase istruttoria), la '
                    'cartella sul server con 01_Istruttoria e 03_Invito e le dichiarazioni di conflitto di interessi. '
                    'Prima la proposta va presa in carico o assegnata e l\'oggetto esteso confermato.',
                (az) => FilledButton.icon(
                  onPressed: az,
                  icon: const Icon(Icons.create_new_folder_outlined),
                  label: const Text('Crea contratto'),
                ),
                _creaContratto,
              ),
              _pulsante(
                'Conferma oggetto',
                'Conferma l\'oggetto esteso così com\'è scritto (o corretto): l\'oggetto compatto lo genera AURA.',
                (az) => OutlinedButton.icon(
                  onPressed: az,
                  icon: const Icon(Icons.check),
                  label: const Text('Conferma oggetto'),
                ),
                _confermaOggetto,
              ),
              _pulsante(
                'Respingi',
                'Rimanda il modulo al RUP con il motivo (obbligatorio), che riceve per e-mail: il RUP lo corregge '
                    'e lo invia di nuovo.',
                (az) => OutlinedButton.icon(
                  onPressed: az,
                  icon: Icon(Icons.undo, color: tema.colorScheme.error),
                  label: Text('Respingi', style: TextStyle(color: tema.colorScheme.error)),
                ),
                _respingi,
              ),
            ],
          ),
          if (stato == 'respinta')
            avvisoProposta(
              colore: tema.colorScheme.error,
              icona: Icons.report_outlined,
              testo:
                  'Respinta: ${p['motivo_respinta'] ?? 'motivo non indicato'}. Il RUP la può correggere e inviare di nuovo.',
            ),
          if (stato == 'creata') ...[
            avvisoProposta(
              colore: Colors.green.shade700,
              icona: Icons.task_alt,
              testo: [
                'Contratto creato${codice == null ? '' : ': $codice'}.',
                if (p['cartella'] != null) 'Cartella: ${p['cartella']}',
                if (documenti.isNotEmpty) 'Documenti: ${documenti.join(', ')}',
              ].join('\n'),
            ),
            const SizedBox(height: 8),
            Align(
              alignment: Alignment.centerLeft,
              child: TestoGuida(
                titolo: 'Riprova cartella e dichiarazioni',
                testo:
                    'Se la prima volta la cartella o le dichiarazioni non sono state create (archivio non '
                    'raggiungibile), le crea adesso. Non sovrascrive niente.',
                child: AzioneModifica(
                  consultazione: widget.solaLettura,
                  child: OutlinedButton.icon(
                    onPressed: _lavoro ? null : _riprovaCartella,
                    icon: const Icon(Icons.refresh),
                    label: const Text('Riprova cartella e dichiarazioni'),
                  ),
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final p = _proposta;
    return ElencoEDettaglio(
      elenco: _elencoProposte(tema),
      aperto: p != null,
      chiudi: () => setState(() => _proposta = null),
      dettaglio: p == null
          ? Center(child: _lavoro ? const CircularProgressIndicator() : const Text('Scegli una proposta a sinistra.'))
          : Caricamento<Map<String, dynamic>>(
              future: _riferimenti,
              riprova: () => setState(() {
                _riferimenti = _api.riferimenti()..ignore();
              }),
              builder: (context, rif) => Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  _intestazione(tema, p),
                  if (_lavoro) const LinearProgressIndicator(),
                  Expanded(
                    child: SingleChildScrollView(
                      padding: const EdgeInsets.all(16),
                      child: EditorProposta(
                        key: _editor,
                        api: _api,
                        proposta: p,
                        riferimenti: rif,
                        modificabili: _gestibile ? campiAmministrativo : const {},
                        errori: _errori,
                        amministrativo: true,
                        onCampoCambiato: (c) {
                          if (_errori.containsKey(c)) setState(() => _errori = {..._errori}..remove(c));
                        },
                      ),
                    ),
                  ),
                ],
              ),
            ),
    );
  }
}

/// Finestra «Assegna a collega»: gli utenti del gruppo Amministrativi (tranne te) con la sigla;
/// chi non ha la sigla non si può scegliere (la assegna l'amministratore).
class _DialogoColleghi extends StatefulWidget {
  const _DialogoColleghi({required this.api});

  final ContrattiApi api;

  @override
  State<_DialogoColleghi> createState() => _DialogoColleghiState();
}

class _DialogoColleghiState extends State<_DialogoColleghi> {
  late final Future<List<Map<String, dynamic>>> _colleghi = widget.api.assegnatari();

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Assegna a un collega'),
    content: SizedBox(
      width: 480,
      height: 360,
      child: FutureBuilder<List<Map<String, dynamic>>>(
        future: _colleghi,
        builder: (context, snap) {
          if (snap.hasError) return Center(child: Text('Elenco non letto: ${snap.error}'));
          if (snap.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
          final colleghi = snap.data!.where((a) => a['io'] != true).toList();
          if (colleghi.isEmpty) return const Center(child: Text('Nessun collega nel gruppo Amministrativi'));
          return ListView(
            children: [
              for (final a in colleghi)
                ListTile(
                  key: ValueKey('collega-${a['id']}'),
                  leading: const Icon(Icons.person_outline),
                  title: Text(etichettaAssegnatario(a)),
                  subtitle: siglaAssegnatario(a) == null
                      ? const Text('Senza sigla per i contratti: la assegna l\'amministratore')
                      : Text('${a['email'] ?? ''}'),
                  enabled: siglaAssegnatario(a) != null,
                  onTap: () => Navigator.pop(context, a),
                ),
            ],
          );
        },
      ),
    ),
    actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla'))],
  );
}

/// Riepilogo dopo «Crea contratto» (o «Riprova cartella e dichiarazioni»): codice, cartella, documenti
/// creati e avvisi.
Future<void> mostraEsitoCreazione(
  BuildContext context,
  Map<String, dynamic> esito, {
  String titolo = 'Contratto creato',
}) {
  final contratto = (esito['contratto'] as Map?)?.cast<String, dynamic>();
  final documenti = (esito['documenti'] as List? ?? const []);
  final avvisi = (esito['avvisi'] as List? ?? const []);
  return showDialog<void>(
    context: context,
    builder: (c) => AlertDialog(
      icon: const Icon(Icons.task_alt, color: Colors.green),
      title: Text(titolo),
      content: SizedBox(
        width: 560,
        child: SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              if (contratto != null) SelectableText('Codice del contratto: ${contratto['codice'] ?? '—'}'),
              SelectableText('Cartella: ${esito['cartella'] ?? 'non creata'}'),
              const SizedBox(height: 8),
              Text(documenti.isEmpty ? 'Nessun documento creato.' : 'Documenti creati:'),
              for (final d in documenti) SelectableText('• ${d is Map ? (d['nome'] ?? d['percorso']) : d}'),
              if (avvisi.isNotEmpty) ...[
                const SizedBox(height: 8),
                Text(
                  'Avvisi:',
                  style: TextStyle(color: Colors.orange.shade800, fontWeight: FontWeight.w600),
                ),
                for (final a in avvisi) SelectableText('• ${a is Map ? (a['testo'] ?? a['messaggio'] ?? a) : a}'),
              ],
            ],
          ),
        ),
      ),
      actions: [FilledButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
    ),
  );
}

/// Finestra «Respingi»: il motivo è obbligatorio (lo riceve il RUP).
class _DialogoRespingi extends StatefulWidget {
  const _DialogoRespingi();

  @override
  State<_DialogoRespingi> createState() => _DialogoRespingiState();
}

class _DialogoRespingiState extends State<_DialogoRespingi> {
  final _motivo = TextEditingController();
  String? _errore;

  @override
  void dispose() {
    _motivo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Respingere la proposta?'),
    content: SizedBox(
      width: 520,
      child: TextField(
        controller: _motivo,
        autofocus: true,
        minLines: 3,
        maxLines: 6,
        decoration: InputDecoration(
          labelText: 'Motivo (obbligatorio)',
          helperText: 'Il RUP lo riceve per e-mail e lo vede in evidenza nel modulo',
          errorText: _errore,
        ),
        onChanged: (_) {
          if (_errore != null) setState(() => _errore = null);
        },
      ),
    ),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
      FilledButton(
        onPressed: () {
          final m = _motivo.text.trim();
          if (m.isEmpty) {
            setState(() => _errore = 'Scrivi il motivo');
            return;
          }
          Navigator.pop(context, m);
        },
        child: const Text('Respingi'),
      ),
    ],
  );
}
