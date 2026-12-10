import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import 'contratti_api.dart';
import 'proposte.dart';

/// Campi che l'ufficio amministrativo valida o corregge nella presa in carico.
const campiAmministrativo = {'oggetto_esteso', 'oggetto_compatto', 'note_amministrativo'};

/// Etichetta di un assegnatario nel menu «Assegna a»: nome e sigla (o «senza sigla»).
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

/// Scheda «Presa in carico» di Contratti, per l'ufficio amministrativo: le proposte dei RUP per
/// stato (inviate, prese in carico, create, respinte). Della proposta scelta si vedono tutti i
/// dati in sola lettura, salvo oggetto esteso, oggetto compatto e note dell'ufficio; con «Prendi
/// in carico», «Respingi» (con il motivo, che il RUP riceve per e-mail) e «Crea contratto»
/// (contratto con il codice dell'archivio, cartella sul server, moduli RUP e DEC da validare).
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

  /// Gli utenti del gruppo Amministrativi con la loro sigla («Assegna a»), letti alla prima apertura.
  Future<List<Map<String, dynamic>>>? _assegnatari;

  /// L'assegnatario scelto (predefinito: chi è collegato).
  Object? _assegnatario;

  void _ricaricaElenco() => setState(() {
    _elenco = _api.presaInCarico(stato: _stato)..ignore();
  });

  String get _statoProposta => '${_proposta?['stato'] ?? ''}';

  /// Oggetti e note si validano finché il contratto non è creato.
  bool get _oggettiModificabili =>
      !widget.solaLettura && (_statoProposta == 'inviata' || _statoProposta == 'presa_in_carico');

  void _mostra(Map<String, dynamic> p) {
    _proposta = p;
    _errori = const {};
    _assegnatario = p['assegnatario_id'] ?? utenteDi(context)?.id;
  }

  Future<void> _apri(String id) => _esegui(() async {
    final p = await _api.proposta(id);
    if (mounted) setState(() => _mostra(p));
  });

  Future<void> _esegui(Future<void> Function() azione) async {
    setState(() => _lavoro = true);
    try {
      await azione();
    } catch (e) {
      if (!mounted) return;
      final errori = erroriProposta(e);
      if (errori.isEmpty) {
        mostraErrore(context, e);
      } else {
        setState(() {
          _errori = errori;
          _lavoro = false; // niente attesa animata sotto il popup
        });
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

  /// Salva oggetto esteso, oggetto compatto e note dell'ufficio.
  Future<void> _salvaOggetti({bool messaggio = true}) async {
    final editor = _editor.currentState;
    if (editor == null || !_oggettiModificabili) return;
    final nuovo = await _api.oggettiProposta('${_proposta!['id']}', editor.valori(campiAmministrativo));
    _aggiorna(nuovo);
    if (messaggio && mounted) mostraMessaggio(context, 'Oggetto e note salvati');
  }

  Future<void> _prendi() => _esegui(() async {
    await _salvaOggetti(messaggio: false);
    _aggiorna(await _api.prendiProposta('${_proposta!['id']}'));
    if (mounted) mostraMessaggio(context, 'Proposta presa in carico');
  });

  Future<void> _respingi() async {
    final motivo = await showDialog<String>(context: context, builder: (_) => const _DialogoRespingi());
    if (motivo == null) return;
    await _esegui(() async {
      _aggiorna(await _api.respingiProposta('${_proposta!['id']}', motivo));
      if (mounted) mostraMessaggio(context, 'Proposta respinta: il RUP riceve il motivo per e-mail');
    });
  }

  Future<void> _creaContratto(List<Map<String, dynamic>> assegnatari) async {
    final scelto = assegnatari.where((a) => a['id'] == _assegnatario).firstOrNull;
    if (scelto == null) {
      mostraErrore(context, 'Scegli a chi assegnare il contratto');
      return;
    }
    final sigla = siglaAssegnatario(scelto);
    if (sigla == null) {
      mostraErrore(
        context,
        '${etichettaAssegnatario(scelto)}: manca la sigla per i contratti (la imposta l\'amministratore)',
      );
      return;
    }
    final p = _proposta!;
    final ok = await conferma(
      context,
      'Creare il contratto?',
      'Si crea il contratto «${p['oggetto_compatto'] ?? p['oggetto_esteso'] ?? ''}» assegnato a '
          '${etichettaAssegnatario(scelto)}: la sigla $sigla va nel codice e nella cartella (fissa dalla nascita), il '
          'codice lo assegna l\'archivio. Si crea anche la cartella sul server con i moduli RUP e DEC (testi da '
          'validare); il RUP e l\'assegnatario ricevono un avviso per e-mail.',
    );
    if (!ok) return;
    await _esegui(() async {
      await _salvaOggetti(messaggio: false);
      final esito = await _api.creaContrattoDaProposta('${p['id']}', scelto['id'] as Object);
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
    await mostraEsitoCreazione(context, esito, titolo: 'Cartella e moduli');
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
                'inviata' => 'Inviate',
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

  Widget _elencoProposte() => Column(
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
                        title: Text(
                          '${p['oggetto_esteso'] ?? p['oggetto_rup'] ?? 'Senza oggetto'}',
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                        ),
                        subtitle: Text(
                          [
                            '${p['rup_nome'] ?? p['rup_email'] ?? ''}',
                            if (p['inviata_il'] != null) 'inviata il ${formatData(p['inviata_il'])}',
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

  /// Menu «Assegna a»: gli Amministrativi con la sigla accanto al nome (predefinito: me).
  Widget _assegnaA() {
    _assegnatari ??= _api.assegnatari()..ignore();
    return TestoGuida(
      titolo: 'Assegna a',
      testo:
          'Chi segue il contratto (predefinito: tu). La sua sigla entra nel codice e nella cartella e non cambia '
          'più; diventa il referente amministrativo e riceve un avviso per e-mail. La sigla la imposta '
          'l\'amministratore nel profilo dell\'utente.',
      child: FutureBuilder<List<Map<String, dynamic>>>(
        future: _assegnatari,
        builder: (context, snap) {
          final voci = snap.data ?? const <Map<String, dynamic>>[];
          // predefinito: chi è collegato (`io` nella risposta dell'API)
          if (!voci.any((a) => a['id'] == _assegnatario)) {
            _assegnatario = voci.where((a) => a['io'] == true).firstOrNull?['id'] ?? _assegnatario;
          }
          final presente = voci.any((a) => a['id'] == _assegnatario);
          return SizedBox(
            width: 300,
            child: DropdownButtonFormField<Object?>(
              key: ValueKey('assegna-a-${voci.length}'),
              initialValue: presente ? _assegnatario : null,
              isExpanded: true,
              decoration: InputDecoration(
                labelText: 'Assegna a',
                isDense: true,
                errorText: snap.hasError ? 'Elenco non letto: ${snap.error}' : null,
              ),
              items: [
                for (final a in voci)
                  DropdownMenuItem<Object?>(
                    value: a['id'],
                    child: Text(etichettaAssegnatario(a), overflow: TextOverflow.ellipsis),
                  ),
              ],
              onChanged: widget.solaLettura ? null : (v) => setState(() => _assegnatario = v),
            ),
          );
        },
      ),
    );
  }

  Widget _intestazione(ThemeData tema, Map<String, dynamic> p) {
    final stato = _statoProposta;
    final ro = widget.solaLettura;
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
              if (p['presa_il'] != null) Text('presa in carico il ${formatData(p['presa_il'])}'),
            ],
          ),
          const SizedBox(height: 8),
          if (_oggettiModificabili)
            Wrap(
              spacing: 12,
              runSpacing: 8,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                TestoGuida(
                  titolo: 'Salva oggetto e note',
                  testo:
                      'Salva l\'oggetto esteso, l\'oggetto compatto e le note dell\'ufficio senza cambiare lo stato.',
                  child: AzioneModifica(
                    consultazione: ro,
                    child: OutlinedButton.icon(
                      onPressed: _lavoro ? null : () => _esegui(_salvaOggetti),
                      icon: const Icon(Icons.save_outlined),
                      label: const Text('Salva oggetto e note'),
                    ),
                  ),
                ),
                if (stato == 'inviata')
                  TestoGuida(
                    titolo: 'Prendi in carico',
                    testo: 'La proposta passa a te: il RUP vede che è in lavorazione.',
                    child: AzioneModifica(
                      consultazione: ro,
                      child: FilledButton.tonalIcon(
                        onPressed: _lavoro ? null : _prendi,
                        icon: const Icon(Icons.assignment_ind_outlined),
                        label: const Text('Prendi in carico'),
                      ),
                    ),
                  ),
                TestoGuida(
                  titolo: 'Respingi',
                  testo:
                      'Rimanda il modulo al RUP con il motivo (obbligatorio), che riceve per e-mail: il RUP lo corregge '
                      'e lo invia di nuovo.',
                  child: AzioneModifica(
                    consultazione: ro,
                    child: OutlinedButton.icon(
                      onPressed: _lavoro ? null : _respingi,
                      icon: Icon(Icons.undo, color: tema.colorScheme.error),
                      label: Text('Respingi', style: TextStyle(color: tema.colorScheme.error)),
                    ),
                  ),
                ),
                if (stato == 'presa_in_carico') ...[
                  _assegnaA(),
                  TestoGuida(
                    titolo: 'Crea contratto',
                    testo:
                        'Crea il contratto (codice assegnato dall\'archivio, fase istruttoria), la cartella sul server '
                        'con 01_Istruttoria e 03_Invito e i moduli RUP e DEC da validare. Poi mostra codice, cartella, '
                        'documenti e avvisi.',
                    child: AzioneModifica(
                      consultazione: ro,
                      child: FilledButton.icon(
                        onPressed: _lavoro ? null : () async => _creaContratto(await _assegnatari ?? const []),
                        icon: const Icon(Icons.create_new_folder_outlined),
                        label: const Text('Crea contratto'),
                      ),
                    ),
                  ),
                ],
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
                titolo: 'Riprova cartella e moduli',
                testo:
                    'Se la prima volta la cartella o i moduli non sono stati creati (archivio non raggiungibile), '
                    'li crea adesso. Non sovrascrive niente.',
                child: AzioneModifica(
                  consultazione: ro,
                  child: OutlinedButton.icon(
                    onPressed: _lavoro ? null : _riprovaCartella,
                    icon: const Icon(Icons.refresh),
                    label: const Text('Riprova cartella e moduli'),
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
      elenco: _elencoProposte(),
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
                        modificabili: _oggettiModificabili ? campiAmministrativo : const {},
                        errori: _errori,
                        noteAmministrativo: true,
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

/// Riepilogo dopo «Crea contratto» (o «Riprova cartella e moduli»): codice, cartella, documenti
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
