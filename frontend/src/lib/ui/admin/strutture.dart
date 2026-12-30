import 'package:flutter/material.dart';

import '../../util/codici.dart';
import '../../util/scelta_file.dart';
import '../anteprima_importazione.dart';
import '../comuni.dart';
import '../scarica_tabella.dart';
import 'tre_colonne.dart';

/// Strutture in ordine di albero (ogni struttura seguita dalle sottostanti) con la
/// profondità: per l'elenco e per le scelte nei menu a tendina.
List<(Map<String, dynamic>, int)> alberoStrutture(List<Map<String, dynamic>> strutture) {
  final ids = {for (final s in strutture) s['id']};
  final figli = <Object?, List<Map<String, dynamic>>>{};
  for (final s in strutture) {
    // una struttura con il padre mancante si mostra al primo livello
    final padre = ids.contains(s['padre_id']) ? s['padre_id'] : null;
    figli.putIfAbsent(padre, () => []).add(s);
  }
  final risultato = <(Map<String, dynamic>, int)>[];
  final visti = <Object?>{};
  void visita(Object? padre, int livello) {
    for (final s in figli[padre] ?? const <Map<String, dynamic>>[]) {
      if (!visti.add(s['id'])) continue;
      risultato.add((s, livello));
      visita(s['id'], livello + 1);
    }
  }

  visita(null, 0);
  return risultato;
}

/// Etichetta di una struttura: codice e descrizione.
String etichettaStruttura(Map<String, dynamic> s) => '${s['codice']} - ${s['descrizione']}';

/// Menu a tendina delle strutture attive (con quella già scelta, anche se disattivata).
class SceltaStruttura extends StatelessWidget {
  const SceltaStruttura({
    super.key,
    required this.strutture,
    required this.valore,
    required this.onChanged,
    this.etichetta = 'Struttura',
    this.vuota = 'Nessuna',
    this.escluse = const {},
  });

  final List<Map<String, dynamic>> strutture;
  final String? valore;
  final ValueChanged<String?> onChanged;
  final String etichetta;
  final String vuota;
  final Set<Object?> escluse; // es. la struttura stessa e le sue sottostanti, scegliendo il padre

  @override
  Widget build(BuildContext context) {
    final voci = alberoStrutture(strutture)
        .where((e) => !escluse.contains(e.$1['id']) && (e.$1['attiva'] == true || e.$1['id'] == valore));
    return DropdownButtonFormField<String?>(
      initialValue: valore,
      isExpanded: true,
      decoration: InputDecoration(labelText: etichetta),
      items: [
        DropdownMenuItem(value: null, child: Text(vuota)),
        for (final (s, livello) in voci)
          DropdownMenuItem(
            value: s['id'] as String,
            child: Padding(
              padding: EdgeInsets.only(left: 16.0 * livello),
              child: Text(etichettaStruttura(s), overflow: TextOverflow.ellipsis),
            ),
          ),
      ],
      onChanged: onChanged,
    );
  }
}

/// Strutture organizzative dell'ente (staff, settori, U.O.), comuni a tutti i moduli. AURA: tre
/// fasce come la pagina Utenti: a sinistra gli utenti senza struttura, al centro l'albero delle
/// strutture (nuova, modifica, sottostante, eliminazione, importazione ed esportazione CSV), a
/// destra la struttura selezionata con i suoi utenti; le frecce assegnano e tolgono l'utente.
class StrutturePage extends StatefulWidget {
  const StrutturePage({super.key});

  @override
  State<StrutturePage> createState() => _StrutturePageState();
}

class _StrutturePageState extends State<StrutturePage> {
  late Future<void> _caricamento;
  List<Map<String, dynamic>> _tutte = const [];
  List<Map<String, dynamic>> _utenti = const [];
  String? _libero; // utente senza struttura selezionato (sinistra)
  String? _struttura; // struttura selezionata (centro)
  String? _membro; // utente della struttura selezionato (destra)
  bool _invio = false;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  void _carica() => setState(() {
        final api = apiDi(context);
        _caricamento = Future.wait([
          api.get('/api/v1/ente/strutture'),
          api.get('/api/v1/amministrazione/utenti'),
        ]).then((v) {
          _tutte = (v[0] as List).cast<Map<String, dynamic>>();
          _utenti = (v[1] as List).cast<Map<String, dynamic>>();
          final idUtenti = {for (final u in _utenti) u['id']};
          if (!idUtenti.contains(_libero)) _libero = null;
          if (!idUtenti.contains(_membro)) _membro = null;
          if (!_tutte.any((s) => s['id'] == _struttura)) _struttura = null;
        });
      });

  List<Map<String, dynamic>> _utentiDi(Object? strutturaId) => [
        for (final u in _utenti)
          if (u['struttura_id'] == strutturaId) u,
      ];

  Future<void> _sposta(String utenteId, String? strutturaId) async {
    setState(() => _invio = true);
    try {
      await apiDi(context).put('/api/v1/amministrazione/utenti/$utenteId/struttura', {'struttura_id': strutturaId});
      if (!mounted) return;
      setState(() {
        if (strutturaId == null) {
          _membro = null;
          _libero = utenteId;
        } else {
          _libero = null;
          _membro = utenteId;
        }
      });
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _invio = false);
    }
  }

  Future<void> _modifica(List<Map<String, dynamic>> tutte, {Map<String, dynamic>? s, String? padre}) async {
    if (await modificaStruttura(context, tutte, s: s, padre: padre) && mounted) _carica();
  }

  /// Eliminazione: con utenti assegnati serve una seconda conferma, e gli utenti tornano
  /// tra quelli senza struttura.
  Future<void> _elimina(Map<String, dynamic> s) async {
    final utenti = _utentiDi(s['id']).length;
    if (!await conferma(context, 'Eliminare ${s['codice']}?',
        'Si può eliminare solo una struttura senza strutture sottostanti.'
        '${utenti > 0 ? ' Ha $utenti utenti assegnati.' : ''}')) {
      return;
    }
    if (!mounted) return;
    if (utenti > 0 &&
        !await conferma(context, 'Confermi di nuovo?',
            'La struttura ${s['codice']} ha $utenti utenti: eliminandola tornano nell\'elenco degli utenti '
            'senza struttura. L\'operazione non si annulla.')) {
      return;
    }
    if (!mounted) return;
    try {
      await apiDi(context).delete('/api/v1/ente/strutture/${s['id']}${utenti > 0 ? '?forza=1' : ''}');
      if (_struttura == s['id']) _struttura = null;
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// Le strutture con le colonne dell'importazione, dal server.
  Widget _scarica({bool? compatto}) =>
      ScaricaTabella.server(titolo: 'Strutture', percorso: '/api/v1/ente/strutture/esporta', compatto: compatto);

  Future<void> _importa() async {
    final file = await scegliFile(['xlsx', 'ods', 'csv']);
    if (file == null || !mounted) return;
    final api = apiDi(context);
    Future<Map<String, dynamic>> manda({bool conferma = false}) async => await api.postMultipart(
          '/api/v1/ente/strutture/importa',
          campi: {if (conferma) 'conferma': '1'},
          campoFile: 'file',
          bytes: file.bytes,
          nomeFile: file.name,
        ) as Map<String, dynamic>;
    List<Map<String, dynamic>> elenco(Object? v) => (v as List).cast<Map<String, dynamic>>();
    try {
      final a = await manda();
      if (!mounted) return;
      const nomi = {'padre': 'struttura superiore', 'peo': 'e-mail', 'pec': 'PEC'};
      if (!await confermaImportazione(
        context,
        titolo: 'Importa le strutture',
        invariate: a['invariate'] as int,
        avvisi: (a['avvisi'] as List).cast<String>(),
        righe: [
          for (final d in elenco(a['differenze']))
            (
              nome: '${d['codice']} – ${d['descrizione']}',
              nuova: d['nuova'] == true,
              cambi: [for (final c in elenco(d['cambi'])) if (d['nuova'] != true || c['campo'] != 'descrizione') (nomi[c['campo']] ?? '${c['campo']}', c['prima'], c['dopo'])],
            ),
        ],
      )) {
        return;
      }
      final r = await manda(conferma: true);
      if (mounted) mostraMessaggio(context, 'Strutture create: ${r['create']}, aggiornate: ${(r['aggiornate'] as int) - (r['invariate'] as int)}');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final colori = Theme.of(context).colorScheme;
    return FutureBuilder<void>(
      future: _caricamento,
      builder: (context, snap) {
        if (snap.connectionState != ConnectionState.done) {
          return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
        }
        if (snap.hasError) {
          return Center(
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              Semantics(liveRegion: true, child: Text('${snap.error}')),
              TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
            ]),
          );
        }
        final tutte = _tutte;
        final scelta = tutte.where((s) => s['id'] == _struttura).firstOrNull;
        final idStrutture = {for (final s in tutte) s['id']};
        // senza struttura: anche chi aveva una struttura che non esiste più
        final liberi = [
          for (final u in _utenti)
            if (u['struttura_id'] == null || !idStrutture.contains(u['struttura_id'])) u,
        ];
        final membri = scelta == null ? const <Map<String, dynamic>>[] : _utentiDi(scelta['id']);
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 12, 12, 0),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Wrap(spacing: 8, runSpacing: 8, children: [
                FilledButton.icon(
                  onPressed: () => _modifica(tutte),
                  icon: const Icon(Icons.add),
                  label: const Text('Nuova struttura'),
                ),
                OutlinedButton.icon(
                  onPressed: _importa,
                  icon: const Icon(Icons.upload_file),
                  label: const Text('Importa da un file'),
                ),
                _scarica(),
              ]),
              const SizedBox(height: 4),
              Text('Il file ha le colonne codice, descrizione, padre (codice della struttura superiore) e i recapiti '
                  '(telefono, fax, peo, pec, sede, responsabile, qualifica). «Scarica» dà il modello con le strutture '
                  'presenti. Senza la colonna padre la gerarchia non cambia. Prima di scrivere '
                  'si vedono le differenze; gli utenti non si spostano.',
                  style: TextStyle(color: colori.onSurfaceVariant)),
            ]),
          ),
          Expanded(
            child: Padding(
              padding: const EdgeInsets.all(8),
              child: TreColonne(
                sinistra: ElencoSelezionabile(
                  titolo: 'Utenti senza struttura',
                  scarica: scaricaUtenti('Utenti senza struttura', liberi),
                  voci: [for (final u in liberi) voceUtente(u)],
                  selezionato: _libero,
                  onSeleziona: (id) => setState(() => _libero = id),
                  vuoto: 'Tutti gli utenti hanno una struttura.',
                ),
                centro: ElencoSelezionabile(
                  titolo: 'Strutture',
                  scarica: _scarica(compatto: true),
                  intestazione: FrecceSpostamento(
                    aggiungi: (_invio || _libero == null || scelta == null)
                        ? null
                        : () => _sposta(_libero!, scelta['id'] as String),
                    togli: (_invio || _membro == null) ? null : () => _sposta(_membro!, null),
                    aiutoAggiungi: 'Assegna l\'utente selezionato alla struttura selezionata',
                    aiutoTogli: 'Togli l\'utente selezionato dalla struttura',
                  ),
                  voci: [
                    for (final (s, livello) in alberoStrutture(tutte))
                      VoceElenco(
                        id: s['id'] as String,
                        titolo: etichettaStruttura(s) + (s['attiva'] == true ? '' : ' (disattivata)'),
                        sottotitolo: '${_utentiDi(s['id']).length} utenti',
                        icona: livello == 0 ? Icons.account_tree_outlined : Icons.subdirectory_arrow_right,
                        livello: livello,
                        disattivata: s['attiva'] != true,
                        azioni: [
                          IconButton(
                            tooltip: 'Modifica',
                            icon: const Icon(Icons.edit_outlined, size: 18),
                            onPressed: () => _modifica(tutte, s: s),
                          ),
                          IconButton(
                            tooltip: 'Aggiungi una struttura sottostante',
                            icon: const Icon(Icons.add, size: 18),
                            onPressed: () => _modifica(tutte, padre: s['id'] as String),
                          ),
                          IconButton(
                            tooltip: 'Elimina',
                            icon: const IconaElimina(size: 18),
                            onPressed: () => _elimina(s),
                          ),
                        ],
                      ),
                  ],
                  selezionato: _struttura,
                  onSeleziona: (id) => setState(() {
                    _struttura = id;
                    _membro = null;
                  }),
                  vuoto: 'Nessuna struttura: creala o importala da un file.',
                ),
                destra: ElencoSelezionabile(
                  titolo: scelta == null ? 'Struttura' : 'Utenti di ${scelta['codice']}',
                  scarica: scaricaUtenti('Utenti di ${scelta?['codice'] ?? 'nessuna struttura'}', membri),
                  intestazione: scelta == null ? null : _IntestazioneStruttura(struttura: scelta),
                  voci: [for (final u in membri) voceUtente(u)],
                  selezionato: _membro,
                  onSeleziona: (id) => setState(() => _membro = id),
                  vuoto: scelta == null ? 'Seleziona una struttura al centro.' : 'Nessun utente nella struttura.',
                ),
              ),
            ),
          ),
        ]);
      },
    );
  }
}

/// La struttura e tutte le sue sottostanti (non possono diventarne il padre).
Set<Object?> _discendenti(List<Map<String, dynamic>> tutte, Object? id) {
  final risultato = <Object?>{id};
  var cresciuto = true;
  while (cresciuto) {
    cresciuto = false;
    for (final s in tutte) {
      if (risultato.contains(s['padre_id']) && risultato.add(s['id'])) cresciuto = true;
    }
  }
  return risultato;
}

/// Finestra per creare o modificare una struttura (Strutture organizzative e Dati strutture): true se ha salvato.
Future<bool> modificaStruttura(BuildContext context, List<Map<String, dynamic>> tutte, {Map<String, dynamic>? s, String? padre}) async {
  final nuova = s == null;
  // nuova: il codice successivo della serie STR.n, che si può cambiare
  final codice = TextEditingController(text: s?['codice'] as String? ?? prossimoCodice('STR.', tutte.map((x) => x['codice'])));
  final descrizione = TextEditingController(text: s?['descrizione'] as String? ?? '');
  final ordine = TextEditingController(text: '${s?['ordine'] ?? 0}');
  var padreId = nuova ? padre : s['padre_id'] as String?;
  var attiva = s?['attiva'] != false;
  // recapiti istituzionali (procedimenti, art. 35)
  final recapiti = {
    for (final k in const ['telefono', 'fax', 'peo', 'pec', 'sede', 'responsabile', 'qualifica'])
      k: TextEditingController(text: s?[k] as String? ?? ''),
  };
  final orari = [
    for (final o in (s?['orari'] as List? ?? const []).cast<Map<String, dynamic>>())
      [for (final k in const ['giorni', 'ora_inizio', 'ora_fine']) TextEditingController(text: '${o[k] ?? ''}')],
  ];
  Widget campo(String k, String etichetta, {String? aiuto}) =>
      TextField(controller: recapiti[k], decoration: InputDecoration(labelText: etichetta, hintText: aiuto));
  String? errore;
  var salvataggio = false;
  final api = apiDi(context);

  /// Controlla i campi obbligatori e salva restando nella finestra: si chiude solo se il
  /// salvataggio riesce, altrimenti l'errore si legge qui e i dati restano.
  Future<void> salva(BuildContext c, void Function(VoidCallback) aggiorna) async {
    final mancanti = [if (codice.text.trim().isEmpty) 'codice', if (descrizione.text.trim().isEmpty) 'descrizione'];
    if (mancanti.isNotEmpty) return aggiorna(() => errore = 'Compila: ${mancanti.join(' e ')}');
    final corpo = {
      'codice': codice.text.trim(),
      'descrizione': descrizione.text.trim(),
      'padre_id': padreId,
      'ordine': int.tryParse(ordine.text.trim()) ?? 0,
      'attiva': attiva,
      for (final e in recapiti.entries) e.key: e.value.text.trim().isEmpty ? null : e.value.text.trim(),
      'orari': [
        for (final o in orari)
          if (o.any((c) => c.text.trim().isNotEmpty))
            {'giorni': o[0].text.trim(), 'ora_inizio': o[1].text.trim(), 'ora_fine': o[2].text.trim()},
      ],
    };
    aggiorna(() => (errore, salvataggio) = (null, true));
    try {
      if (nuova) {
        await api.post('/api/v1/ente/strutture', corpo);
      } else {
        await api.put('/api/v1/ente/strutture/${s['id']}', corpo);
      }
      if (c.mounted) Navigator.pop(c, true);
    } catch (e) {
      if (c.mounted) aggiorna(() => (errore, salvataggio) = ('$e', false));
    }
  }

  final ok = await showDialog<bool>(
    context: context,
    builder: (c) => LiberaAllaFine([codice, descrizione, ordine, ...recapiti.values, for (final o in orari) ...o], child: StatefulBuilder(
      builder: (c, aggiorna) => AlertDialog(
        title: Text(nuova ? 'Nuova struttura' : 'Struttura ${s['codice']}'),
        content: SizedBox(
          width: 480,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              TextField(
                controller: codice,
                decoration: InputDecoration(
                  labelText: 'Codice *',
                  hintText: 'es. SETTORE 2, U.O. 2.1',
                  helperText: nuova ? 'Proposto il successivo della serie STR.n: si può cambiare (es. con quello dell\'organigramma)' : null,
                ),
              ),
              TextField(controller: descrizione, decoration: const InputDecoration(labelText: 'Descrizione *')),
              const SizedBox(height: 8),
              SceltaStruttura(
                strutture: tutte,
                valore: padreId,
                etichetta: 'Struttura superiore',
                vuota: 'Nessuna (primo livello)',
                escluse: nuova ? const {} : _discendenti(tutte, s['id']),
                onChanged: (v) => aggiorna(() => padreId = v),
              ),
              TextField(
                controller: ordine,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(labelText: 'Ordine', helperText: 'Posizione tra le strutture dello stesso livello'),
              ),
              if (!nuova)
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Attiva'),
                  subtitle: const Text('Una struttura soppressa si disattiva: resta nello storico ma non si può più scegliere'),
                  value: attiva,
                  onChanged: (v) => aggiorna(() => attiva = v),
                ),
              const SizedBox(height: 16),
              Align(
                alignment: Alignment.centerLeft,
                child: Text('Recapiti istituzionali', style: Theme.of(c).textTheme.titleSmall),
              ),
              const Text('Usati per i procedimenti (art. 35 d.lgs. 33/2013): ufficio responsabile, ufficio del '
                  'provvedimento finale, ufficio per le istanze, potere sostitutivo; e nella carta intestata dei documenti.'),
              campo('telefono', 'Telefono'),
              campo('fax', 'Fax'),
              campo('peo', 'PEO (posta elettronica ordinaria)'),
              campo('pec', 'PEC'),
              campo('sede', 'Sede (indirizzo)'),
              campo('responsabile', 'Responsabile (nome e cognome)'),
              campo('qualifica', 'Qualifica del responsabile', aiuto: 'es. Dirigente, Segretario generale'),
              const SizedBox(height: 12),
              Align(alignment: Alignment.centerLeft, child: Text('Orari di apertura al pubblico', style: Theme.of(c).textTheme.titleSmall)),
              for (final (i, o) in orari.indexed)
                Row(children: [
                  Expanded(flex: 3, child: TextField(controller: o[0], decoration: const InputDecoration(labelText: 'Giorni'))),
                  const SizedBox(width: 8),
                  Expanded(child: TextField(controller: o[1], decoration: const InputDecoration(labelText: 'Dalle', hintText: '09:00'))),
                  const SizedBox(width: 8),
                  Expanded(child: TextField(controller: o[2], decoration: const InputDecoration(labelText: 'Alle', hintText: '12:30'))),
                  IconButton(
                    tooltip: 'Togli la fascia oraria',
                    icon: const IconaElimina(size: 18),
                    onPressed: () => aggiorna(() => orari.removeAt(i)),
                  ),
                ]),
              Align(
                alignment: Alignment.centerLeft,
                child: TextButton.icon(
                  icon: const Icon(Icons.add, size: 18),
                  label: const Text('Fascia oraria'),
                  onPressed: () => aggiorna(() => orari.add([TextEditingController(), TextEditingController(), TextEditingController()])),
                ),
              ),
            ]),
          ),
        ),
        actions: [
          if (errore != null)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Text(errore!, style: TextStyle(color: Theme.of(c).colorScheme.error)),
            ),
          TextButton(onPressed: salvataggio ? null : () => Navigator.pop(c, false), child: const Text('Annulla')),
          FilledButton(onPressed: salvataggio ? null : () => salva(c, aggiorna), child: const Text('Salva')),
        ],
      ),
    )),
  );
  return ok == true;
}

/// Dati della struttura selezionata (descrizione e recapiti), in alto a destra.
class _IntestazioneStruttura extends StatelessWidget {
  const _IntestazioneStruttura({required this.struttura});

  final Map<String, dynamic> struttura;

  @override
  Widget build(BuildContext context) {
    final s = struttura;
    final recapiti = [
      if (s['responsabile'] != null) 'Responsabile: ${s['responsabile']}${s['qualifica'] != null ? ' (${s['qualifica']})' : ''}',
      if (s['telefono'] != null) 'Tel. ${s['telefono']}',
      if (s['peo'] != null) '${s['peo']}',
      if (s['pec'] != null) 'PEC ${s['pec']}',
      if (s['sede'] != null) '${s['sede']}',
    ];
    return Padding(
      padding: const EdgeInsets.fromLTRB(12, 8, 12, 8),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(etichettaStruttura(s), style: Theme.of(context).textTheme.titleMedium),
        if (recapiti.isNotEmpty) Text(recapiti.join(' · ')),
        const Divider(),
      ]),
    );
  }
}
