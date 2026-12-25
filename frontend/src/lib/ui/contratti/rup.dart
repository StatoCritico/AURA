import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../stato/auth_state.dart';
import '../../util/scelta_file.dart';
import '../comune/tabella_scheda.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'contratti_api.dart';
import 'rup_guida.dart';

/// Colonne dell'anagrafica dei RUP (tabella `rup` dell'archivio più `rup_anagrafica` di AURA).
/// Codice fiscale e data di nascita: modificabili e in chiaro solo con «Usa» sulla scheda RUP,
/// altrimenti mascherati. «Nome e cognome» (tabella RUP) ed e-mail li cambia solo
/// l'amministratore: l'e-mail nuova vale anche per i contratti del RUP.
List<ColonnaTabella> colonneRup({required bool modificabili, required bool riservati, bool amministratore = false}) {
  final m = modificabili;
  final a = m && amministratore;
  String mascherato(Map<String, dynamic> r, String campo, String presente) => riservati
      ? (r[campo] == null ? '' : (campo == 'data_nascita' ? formatData(r[campo]) : '${r[campo]}'))
      : (r[presente] == true ? '•••••• (riservato)' : '');
  return [
    ColonnaTabella('nome_rup', 'Nome e cognome', larghezza: 220, modificabile: a),
    ColonnaTabella('titolo', 'Titolo', larghezza: 90, modificabile: m),
    ColonnaTabella('email', 'E-mail', larghezza: 260, modificabile: a),
    ColonnaTabella('attivo', 'Attivo', tipo: TipoColonna.booleano, larghezza: 80, modificabile: m),
    // contratti correnti con l'e-mail del RUP, di tutti i tipi (calcolata dal server)
    const ColonnaTabella('contratti', 'Contratti', tipo: TipoColonna.intero, larghezza: 90),
    ColonnaTabella('nome', 'Nome', larghezza: 140, modificabile: m),
    ColonnaTabella('cognome', 'Cognome', larghezza: 140, modificabile: m),
    ColonnaTabella(
      'forma',
      'Forma del testo',
      tipo: TipoColonna.scelta,
      larghezza: 130,
      modificabile: m,
      scelte: const [('maschile', 'maschile'), ('femminile', 'femminile')],
    ),
    ColonnaTabella('luogo_nascita', 'Luogo di nascita', larghezza: 160, modificabile: m),
    ColonnaTabella(
      'data_nascita',
      'Data di nascita',
      tipo: TipoColonna.data,
      larghezza: 130,
      modificabile: m && riservati,
      testo: (r) => mascherato(r, 'data_nascita', 'data_nascita_presente'),
    ),
    ColonnaTabella(
      'codice_fiscale',
      'Codice fiscale',
      larghezza: 180,
      modificabile: m && riservati,
      testo: (r) => mascherato(r, 'codice_fiscale', 'codice_fiscale_presente'),
    ),
    ColonnaTabella('unita_operativa', 'Unità operativa', larghezza: 300, modificabile: m),
    ColonnaTabella('unita_operative', 'Unità dirette ad interim', larghezza: 300, testo: (r) => [
          for (final u in (r['unita_operative'] as List? ?? const [])) if (u['interim'] == true) '${u['nome']}',
        ].join('; ')), // fmt: skip
    ColonnaTabella('qualifica', 'Qualifica', larghezza: 180, modificabile: m),
    const ColonnaTabella('nome_firma', 'Nome per i documenti', larghezza: 200),
    const ColonnaTabella(
      'dichiarazione',
      'Testo «Il sottoscritto…»',
      tipo: TipoColonna.testoLungo,
      larghezza: 360,
      nellElenco: false,
    ),
    const ColonnaTabella(
      'servizio',
      'Testo «in servizio presso…»',
      tipo: TipoColonna.testoLungo,
      larghezza: 360,
      nellElenco: false,
    ),
    const ColonnaTabella('fonte_import', 'Importato da', larghezza: 180),
    const ColonnaTabella('importato_il', 'Importato il', larghezza: 140),
    const ColonnaTabella('id', 'ID', tipo: TipoColonna.intero, larghezza: 60),
  ];
}

/// Scheda «RUP» di Amministrazione → Organizzazione: l'anagrafica dei RUP per gli atti, con «Importa o aggiorna RUP».
/// Un RUP si disattiva togliendo «Attivo»; solo l'amministratore unisce i doppioni ed elimina un
/// RUP (dopo averne riversato i contratti su un altro).
class RupPage extends StatefulWidget {
  const RupPage({super.key, this.solaLettura = false});

  final bool solaLettura;

  @override
  State<RupPage> createState() => _RupPageState();
}

class _RupPageState extends State<RupPage> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  late Future<Map<String, dynamic>> _dati = _api.rup();
  Map<String, dynamic>? _datiRighe;
  List<Map<String, dynamic>> _righe = const [];
  Map<String, dynamic>? _selezionato;

  /// In Amministrazione il permesso della scheda arriva da [PermessoScheda].
  bool get _solaLettura => widget.solaLettura || soloConsultazione(context);

  bool get _amministratore {
    try {
      return context.read<AuthState>().utente?.isAdmin ?? false;
    } on ProviderNotFoundException {
      return false;
    }
  }

  /// «Unisci RUP» (amministratore): la riga selezionata resta, si sceglie il doppione.
  Future<void> _unisci() async {
    final sel = _selezionato;
    if (sel == null) return;
    final fatto = await showDialog<bool>(
      context: context,
      builder: (_) => UnisciRupDialog(api: _api, tieni: sel, tutti: _righe),
    );
    if (fatto == true) _ricarica();
  }

  /// «Elimina RUP» (amministratore): la riga selezionata; i suoi contratti vanno riversati su un altro.
  Future<void> _elimina() async {
    final sel = _selezionato;
    if (sel == null) return;
    final fatto = await showDialog<bool>(
      context: context,
      builder: (_) => EliminaRupDialog(api: _api, rup: sel, tutti: _righe),
    );
    if (fatto == true) {
      setState(() => _selezionato = null);
      _ricarica();
    }
  }

  void _ricarica() => setState(() => _dati = _api.rup());

  /// «Unità operative» (23/12/2026): la principale e quelle dirette ad interim, scelte fra le strutture dell'ente.
  Future<void> _unita() async {
    final sel = _selezionato;
    if (sel == null) return;
    final fatto = await showDialog<bool>(context: context, builder: (_) => UnitaRupDialog(api: _api, rup: sel));
    if (fatto == true) _ricarica();
  }

  List<Map<String, dynamic>> _righeDi(Map<String, dynamic>? dati) {
    if (!identical(dati, _datiRighe)) {
      _datiRighe = dati;
      _righe = (dati?['rup'] as List? ?? const []).cast<Map<String, dynamic>>();
    }
    return _righe;
  }

  Future<void> _importa() async {
    final fatto = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (_) => ImportaRupDialog(api: _api),
    );
    if (fatto == true) _ricarica();
  }

  @override
  Widget build(BuildContext context) {
    final azioni = <Widget>[
      TestoGuida(
        titolo: 'Importa o aggiorna RUP',
        testo:
            'Carica l\'elenco dei RUP in Word, Excel, LibreOffice o CSV (il formato si riconosce da solo). '
            'Importazione: aggiunge i nuovi e propone le modifiche dei presenti. Aggiornamento: solo i RUP già '
            'presenti, riconosciuti da nome e cognome, con tutti gli altri dati del file. Prima c\'è sempre '
            'un\'anteprima; nessun RUP assente dal file viene disattivato.',
        child: AzioneModifica(
          consultazione: _solaLettura,
          child: FilledButton.tonalIcon(
            onPressed: _importa,
            icon: const Icon(Icons.upload_file),
            label: const Text('Importa o aggiorna RUP'),
          ),
        ),
      ),
      TestoGuida(
        titolo: 'Unità operative',
        testo: 'Per il RUP selezionato: l\'unità operativa principale e quelle che dirige ad interim. Chi ne ha più d\'una '
            'sceglie, in Nuovi affidamenti, per quale fa l\'affidamento: la carta intestata è di quella unità.',
        child: AzioneModifica(
          consultazione: _solaLettura,
          child: OutlinedButton.icon(
            key: const Key('unita-rup'),
            onPressed: _selezionato == null ? null : _unita,
            icon: const Icon(Icons.account_tree_outlined),
            label: const Text('Unità operative…'),
          ),
        ),
      ),
      if (_amministratore && !_solaLettura)
        TestoGuida(
          titolo: 'Unisci RUP',
          testo:
              'Per la stessa persona inserita due volte (per esempio con più nomi): seleziona la riga che deve '
              'restare, poi scegli l\'altra e, campo per campo, quale valore tenere. I contratti dell\'altra passano '
              'a quella che resta; l\'altra si elimina (casella «Elimina il doppione dopo l\'unione») o resta non '
              'attiva. Solo l\'amministratore.',
          child: OutlinedButton.icon(
            onPressed: _selezionato == null ? null : _unisci,
            icon: const Icon(Icons.merge_type),
            label: const Text('Unisci RUP…'),
          ),
        ),
      if (_amministratore && !_solaLettura)
        TestoGuida(
          titolo: 'Elimina RUP',
          testo:
              'Elimina il RUP selezionato (per esempio un doppione rimasto dopo un\'unione). Se ha dei contratti, '
              'prima si sceglie a quale altro RUP riversarli. Non si può annullare. Solo l\'amministratore.',
          child: OutlinedButton.icon(
            onPressed: _selezionato == null ? null : _elimina,
            icon: const Icon(Icons.delete_outline),
            label: const Text('Elimina RUP…'),
          ),
        ),
    ];
    return FutureBuilder<Map<String, dynamic>>(
      future: _dati,
      builder: (context, snap) {
        final riservati = snap.data?['riservati_visibili'] == true;
        return TabellaScheda(
          titolo: 'RUP',
          solaConsultazione: widget.solaLettura ? true : null,
          azioni: azioni,
          caricamento: snap.connectionState != ConnectionState.done,
          errore: snap.error,
          riprova: _ricarica,
          colonne: colonneRup(modificabili: !_solaLettura, riservati: riservati, amministratore: _amministratore),
          onSelezione: (r) => setState(() => _selezionato = r),
          righe: _righeDi(snap.data),
          vuota: 'Nessun RUP: importali da Word',
          titoloScheda: (r) => '${r['nome_rup'] ?? ''}',
          onSalvaCampo: _solaLettura
              ? null
              : (riga, campo, valore) => _api.modificaRup(riga['id'] as Object, {campo: valore}),
        );
      },
    );
  }
}

/// Unità operative di un RUP: una principale e, se ne dirige altre, quelle ad interim.
class UnitaRupDialog extends StatefulWidget {
  const UnitaRupDialog({super.key, required this.api, required this.rup});

  final ContrattiApi api;
  final Map<String, dynamic> rup;

  @override
  State<UnitaRupDialog> createState() => _UnitaRupDialogState();
}

class _UnitaRupDialogState extends State<UnitaRupDialog> {
  late final Future<List<Map<String, dynamic>>> _strutture = widget.api.strutture();
  late final Map<String, bool> _scelte = {
    for (final u in (widget.rup['unita_operative'] as List? ?? const [])) '${u['id']}': u['interim'] == true,
  };
  String? _errore;
  bool _salvataggio = false;

  void _scegli(String id, String? ruolo) => setState(() {
        _errore = null;
        if (ruolo == null) {
          _scelte.remove(id);
        } else {
          if (ruolo == 'principale') _scelte.removeWhere((_, interim) => !interim);
          _scelte[id] = ruolo == 'interim';
        }
      });

  Future<void> _salva() async {
    setState(() => _salvataggio = true);
    try {
      await widget.api.modificaRup(widget.rup['id'] as Object, {
        'unita': [for (final e in _scelte.entries) {'struttura_id': e.key, 'interim': e.value}],
      });
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _errore = '$e';
        _salvataggio = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text('Unità operative di ${widget.rup['nome_rup'] ?? ''}'),
        content: SizedBox(
          width: 640,
          child: Caricamento<List<Map<String, dynamic>>>(
            future: _strutture,
            builder: (context, tutte) => SingleChildScrollView(
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(tutte.isEmpty
                    ? 'Nessuna struttura: aggiungile in Amministrazione → Organizzazione → Strutture organizzative.'
                    : 'Una sola è la principale; le altre sono ad interim.'),
                const SizedBox(height: 8),
                for (final s in tutte)
                  if (s['attiva'] != false || _scelte.containsKey(s['id']))
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 4),
                      child: Row(children: [
                        Expanded(child: Text('${s['descrizione']}')),
                        const SizedBox(width: 12),
                        SegmentedButton<String>(
                          key: Key('unita-${s['id']}'),
                          showSelectedIcon: false,
                          emptySelectionAllowed: true,
                          style: const ButtonStyle(visualDensity: VisualDensity.compact),
                          segments: const [
                            ButtonSegment(value: 'principale', label: Text('Principale')),
                            ButtonSegment(value: 'interim', label: Text('Ad interim')),
                          ],
                          selected: {if (_scelte.containsKey(s['id'])) _scelte[s['id']]! ? 'interim' : 'principale'},
                          onSelectionChanged: (v) => _scegli('${s['id']}', v.firstOrNull),
                        ),
                      ]),
                    ),
              ]),
            ),
          ),
        ),
        actions: [
          if (_errore != null) Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Annulla')),
          FilledButton(key: const Key('salva-unita'), onPressed: _salvataggio ? null : _salva, child: const Text('Salva')),
        ],
      );
}

const _etichetteAzione = {
  'nuovo': 'Nuovo',
  'aggiorna': 'Da aggiornare',
  'invariato': 'Invariato',
  'da_sistemare': 'Da sistemare',
  'non_riconosciuto': 'Non riconosciuto',
  'non_presente': 'Non presente in AURA',
};

const _statiEmail = {
  'confermata_ad': 'confermata da Active Directory',
  'corretta_ad': 'corretta da Active Directory',
  'da_ad': 'da Active Directory',
  'ad_ambigua': 'più persone in Active Directory',
  'non_trovata_ad': 'solo dal modello (non trovata in Active Directory)',
  'solo_modello': 'solo dal modello',
  'esistente': 'quella del RUP già presente',
  'dal_file': 'dal file',
  'mancante': 'non trovata',
};

/// Una riga dell'anteprima con i valori correggibili. Ogni correzione si ricontrolla sul server
/// (data di nascita, codice fiscale e sua coerenza con nome, cognome, data e forma; dati mancanti):
/// avvisi, azione e testi dell'atto si aggiornano; i [bloccanti] impediscono l'importazione.
class _Riga {
  _Riga(this.dati) {
    _creaCampi();
    inclusa = dati['selezionata'] == true;
    for (final diff in (dati['differenze'] as List? ?? const []).cast<Map<String, dynamic>>()) {
      if (diff['proposta'] == true) scelti.add('${diff['campo']}');
    }
  }

  static const campiTesto = ['titolo', 'nome', 'cognome', 'email', 'unita_operativa', 'luogo_nascita', 'codice_fiscale'];

  void _creaCampi() {
    final d = (dati['dati'] as Map?)?.cast<String, dynamic>() ?? const {};
    for (final k in campiTesto) {
      campi[k] ??= TextEditingController(text: '${d[k] ?? ''}');
    }
    dataNascita.text = d['data_nascita'] == null ? '' : formatData(d['data_nascita']);
    forma = d['forma'] as String?;
  }

  final Map<String, dynamic> dati;
  final campi = <String, TextEditingController>{};
  final dataNascita = TextEditingController();
  final focusUo = FocusNode();
  String? forma;
  bool inclusa = false;
  final scelti = <String>{};

  /// Corretta a mano: resta visibile anche se cambia stato sotto un filtro.
  bool toccata = false;

  /// Correzioni non ancora ricontrollate.
  bool daRicontrollare = false;
  bool dataCambiata = false;
  Timer? attesa;

  /// Motivi per cui la conferma rifiuterebbe la riga (dall'ultimo ricontrollo).
  List<String> bloccanti = const [];

  String get azione => '${dati['azione']}';
  bool get importabile => azione != 'non_riconosciuto' && azione != 'non_presente';

  List<Map<String, dynamic>> get differenze => (dati['differenze'] as List? ?? const []).cast<Map<String, dynamic>>();

  /// «Accetta tutte le modifiche» della riga.
  void accettaTutte() => scelti.addAll([for (final d in differenze) '${d['campo']}']);
  bool get esistente => dati['rup_id'] != null;

  /// Un blocco non riconosciuto si può compilare a mano: diventa un RUP nuovo da sistemare.
  void compilaAMano() {
    dati['dati'] = <String, dynamic>{'email': null};
    dati['azione'] = 'da_sistemare';
    _creaCampi();
    toccata = true;
  }

  Map<String, dynamic> _datiCorretti() {
    final d = Map<String, dynamic>.of((dati['dati'] as Map? ?? const {}).cast<String, dynamic>());
    for (final e in campi.entries) {
      final t = e.value.text.trim();
      d[e.key] = t.isEmpty ? null : t;
    }
    d['forma'] = forma;
    return d;
  }

  /// Corpo per il ricontrollo (la data come l'ha scritta l'utente, se l'ha cambiata).
  Map<String, dynamic> perRicontrollo() => {
    'indice': dati['indice'],
    'rup_id': dati['rup_id'],
    'dati': _datiCorretti(),
    if (dataCambiata) 'data_scritta': dataNascita.text,
  };

  /// Esito del ricontrollo: dati normalizzati (data ISO, codice fiscale pulito), avvisi, azione.
  void applica(Map<String, dynamic> esito) {
    final normalizzati = (esito['dati'] as Map).cast<String, dynamic>();
    final d = (dati['dati'] as Map? ?? <String, dynamic>{}).cast<String, dynamic>();
    dati['dati'] = {...d, ...normalizzati};
    dati['avvisi'] = esito['avvisi'];
    if (esito['testi'] != null) dati['testi'] = esito['testi'];
    bloccanti = ((esito['bloccanti'] as List?) ?? const []).cast<String>();
    final errori = (esito['errori'] as int?) ?? 0;
    final prima = azione;
    dati['azione'] = errori > 0
        ? 'da_sistemare'
        : !esistente
        ? 'nuovo'
        : (scelti.isEmpty && differenze.isEmpty ? 'invariato' : 'aggiorna');
    if (prima == 'da_sistemare' && errori == 0) inclusa = true; // sistemata: si propone di importarla
    if (bloccanti.isNotEmpty) inclusa = false;
    if (normalizzati['codice_fiscale'] != null && campi['codice_fiscale']!.text != normalizzati['codice_fiscale']) {
      campi['codice_fiscale']!.text = '${normalizzati['codice_fiscale']}';
    }
    daRicontrollare = false;
  }

  /// Corpo per la conferma: i dati letti con le correzioni dell'utente.
  Map<String, dynamic> perConferma() {
    final d = _datiCorretti();
    return {'indice': dati['indice'], 'rup_id': dati['rup_id'], 'dati': d, 'campi': scelti.toList()};
  }

  void dispose() {
    attesa?.cancel();
    for (final c in campi.values) {
      c.dispose();
    }
    dataNascita.dispose();
    focusUo.dispose();
  }
}

/// Articolo davanti all'unità operativa scelta dall'elenco delle strutture, se il documento non
/// ne aveva uno: «l’» davanti a vocale, «il »/«la » per i nomi più comuni; altrimenti nessuno.
String? articoloPerStruttura(String uo) {
  final t = uo.trim();
  if (t.isEmpty) return null;
  if ('AEIOUaeiouÈÉèé'.contains(t[0])) return 'l’';
  final prima = t.split(RegExp(r'[\s.]')).first.toLowerCase();
  const femminili = {'direzione', 'struttura', 'segreteria', 'funzione', 'piattaforma', 'sezione', 'divisione'};
  const maschili = {'servizio', 'settore', 'dipartimento', 'programma', 'presidio', 'distretto', 'staff'};
  if (femminili.contains(prima)) return 'la ';
  if (maschili.contains(prima)) return 'il ';
  return null;
}

/// Finestra «Importa o aggiorna RUP»: scelta del file, modello dell'e-mail (ricordato per l'ente),
/// credenziali facoltative di Active Directory (non si salvano), anteprima con caselle per
/// includere o escludere, campi correggibili, avvisi e testo non riconosciuto, conferma e riepilogo.
class ImportaRupDialog extends StatefulWidget {
  const ImportaRupDialog({super.key, required this.api, this.file});

  final ContrattiApi api;

  /// File già scelto (altrimenti «Scegli file»).
  final FileScelto? file;

  @override
  State<ImportaRupDialog> createState() => _ImportaRupDialogState();
}

class _ImportaRupDialogState extends State<ImportaRupDialog> {
  ContrattiApi get _api => widget.api;
  final _modello = TextEditingController();
  final _adUtente = TextEditingController();
  final _adPassword = TextEditingController();
  String _nomi = 'tutti', _cognomi = 'tutti', _separatore = '', _paroleMultiple = 'nome_doppio';
  bool _adConfigurato = false;
  bool _caricamento = true;

  /// «importazione» (aggiunge e propone le modifiche) o «aggiornamento» (solo i RUP presenti).
  String _modalita = 'importazione';
  bool get _aggiornamento => _modalita == 'aggiornamento';
  bool _lavoro = false;
  late FileScelto? _file = widget.file;
  Map<String, dynamic>? _anteprima;
  List<_Riga> _righe = const [];
  String _filtro = '';

  /// Descrizioni delle strutture attive (Amministrazione → Organizzazione → Strutture), per l'unità operativa.
  List<String> _strutture = const [];

  @override
  void initState() {
    super.initState();
    _caricaImpostazioni();
  }

  Future<void> _caricaStrutture() async {
    try {
      final elenco = await _api.strutture();
      if (!mounted) return;
      setState(() {
        _strutture = [
          for (final x in elenco)
            if (x['attiva'] != false && '${x['descrizione'] ?? ''}'.trim().isNotEmpty) '${x['descrizione']}'.trim(),
        ];
      });
    } catch (_) {
      // senza l'elenco l'unità operativa resta un campo di testo libero
    }
  }

  /// Una correzione: il campo entra fra quelli da aggiornare (RUP esistente) e la riga si
  /// ricontrolla dopo una breve pausa di scrittura.
  void _corretto(_Riga r, String campo) {
    setState(() {
      r.toccata = true;
      r.daRicontrollare = true;
      if (campo == 'data_nascita') r.dataCambiata = true;
      if (r.esistente) {
        if (campo == 'nome' || campo == 'cognome') {
          r.scelti.addAll(const ['nome', 'cognome', 'nome_rup']);
        } else {
          r.scelti.add(campo);
        }
      }
    });
    r.attesa?.cancel();
    r.attesa = Timer(const Duration(milliseconds: 700), () => _ricontrolla([r]));
  }

  Future<void> _ricontrolla(List<_Riga> righe) async {
    if (righe.isEmpty) return;
    for (final r in righe) {
      r.attesa?.cancel();
    }
    try {
      final esiti = await _api.ricontrollaImportRup([for (final r in righe) r.perRicontrollo()]);
      if (!mounted) return;
      final perIndice = {for (final e in esiti) '${e['indice']}': e};
      setState(() {
        for (final r in righe) {
          final e = perIndice['${r.dati['indice']}'];
          if (e != null) r.applica(e);
        }
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        for (final r in righe) {
          r.daRicontrollare = false; // si riprova alla prossima correzione o all'importazione
        }
      });
      mostraErrore(context, e);
    }
  }

  Future<void> _caricaImpostazioni() async {
    unawaited(_caricaStrutture());
    try {
      final i = await _api.impostazioniImportRup();
      if (!mounted) return;
      setState(() {
        _modello.text = '${i['modello'] ?? ''}';
        _nomi = '${i['nomi'] ?? 'tutti'}';
        _cognomi = '${i['cognomi'] ?? 'tutti'}';
        _separatore = '${i['separatore'] ?? ''}';
        _paroleMultiple = '${i['parole_multiple'] ?? 'nome_doppio'}';
        _adConfigurato = i['ad_configurato'] == true;
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _caricamento = false);
    }
  }

  @override
  void dispose() {
    for (final r in _righe) {
      r.dispose();
    }
    _modello.dispose();
    _adUtente.dispose();
    _adPassword.dispose();
    super.dispose();
  }

  Map<String, dynamic> get _regole => {
    'modello': _modello.text.trim(),
    'nomi': _nomi,
    'cognomi': _cognomi,
    'separatore': _separatore,
    'parole_multiple': _paroleMultiple,
  };

  Future<void> _scegli() async {
    final f = await scegliFile(const ['docx', 'odt', 'xlsx', 'xlsm', 'ods', 'csv', 'txt', 'doc', 'xls']);
    if (f != null) setState(() => _file = f);
  }

  Future<void> _analizza() async {
    final file = _file;
    if (file == null) return;
    setState(() => _lavoro = true);
    try {
      await _api.salvaImpostazioniImportRup(_regole); // il modello si ricorda per l'ente
      final campi = <String, String>{
        for (final e in _regole.entries) e.key: '${e.value}',
        'modalita': _modalita,
        if (!_aggiornamento && _adConfigurato && _adUtente.text.trim().isNotEmpty) 'ad_utente': _adUtente.text.trim(),
        if (!_aggiornamento && _adConfigurato && _adPassword.text.isNotEmpty) 'ad_password': _adPassword.text,
      };
      final a = await _api.anteprimaImportRup(file.name, file.bytes, campi);
      if (!mounted) return;
      for (final r in _righe) {
        r.dispose();
      }
      setState(() {
        _anteprima = a;
        _righe = [for (final r in (a['righe'] as List).cast<Map<String, dynamic>>()) _Riga(r)];
        _filtro = '';
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      _adPassword.clear(); // la password serve una volta sola
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _importa() async {
    // prima di scrivere: le correzioni ancora da ricontrollare, poi i motivi che bloccano
    await _ricontrolla([
      for (final r in _righe)
        if (r.daRicontrollare) r,
    ]);
    if (!mounted) return;
    final bloccate = [
      for (final r in _righe)
        if (r.inclusa && r.importabile && r.bloccanti.isNotEmpty) r,
    ];
    if (bloccate.isNotEmpty) {
      await showDialog<void>(
        context: context,
        builder: (c) => AlertDialog(
          title: const Text('Ci sono righe da correggere'),
          content: SingleChildScrollView(
            child: Text([
              for (final r in bloccate)
                '${r.dati['origine'] ?? 'Blocco ${r.dati['indice']}'} – ${r.dati['nome_completo'] ?? ''}: ${r.bloccanti.join('; ')}',
            ].join('\n')),
          ),
          actions: [FilledButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
        ),
      );
      return;
    }
    if (_aggiornamento) {
      for (final r in _righe) {
        r.accettaTutte(); // in Aggiornamento il file sovrascrive tutti i campi (non nome e cognome)
      }
    }
    final scelte = [
      for (final r in _righe)
        if (r.inclusa && r.importabile) r.perConferma(),
    ];
    if (scelte.isEmpty) return;
    setState(() => _lavoro = true);
    try {
      final esito = await _api.confermaImportRup(
        '${_anteprima?['file'] ?? _file?.name ?? ''}',
        scelte,
        modalita: _modalita,
      );
      if (!mounted) return;
      setState(() => _lavoro = false);
      await showDialog<void>(
        context: context,
        builder: (c) => AlertDialog(
          title: const Text('Importazione dei RUP completata'),
          content: Text(
            'Nuovi: ${esito['nuovi']} · aggiornati: ${esito['aggiornati']} · invariati: ${esito['invariati']}.\n'
            '${(esito['email_cambiate'] ?? 0) > 0 ? 'E-mail cambiate: ${esito['email_cambiate']}; contratti passati alla '
                      'nuova e-mail: ${esito['contratti_aggiornati']}.\n' : ''}'
            'Nessun RUP assente dal file è stato disattivato o cancellato.',
          ),
          actions: [FilledButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
        ),
      );
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        setState(() => _lavoro = false);
        await showDialog<void>(
          context: context,
          builder: (c) => AlertDialog(
            title: const Text('Importazione non eseguita'),
            content: SingleChildScrollView(child: SelectableText(e.toString())),
            actions: [FilledButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Widget _impostazioni() {
    DropdownButtonFormField<String> scelta(
      String etichetta,
      String valore,
      List<(String, String)> voci,
      ValueChanged<String> cambia, {
      double larghezza = 230,
    }) => DropdownButtonFormField<String>(
      initialValue: valore,
      isExpanded: true,
      decoration: InputDecoration(labelText: etichetta, isDense: true),
      items: [
        for (final (v, e) in voci)
          DropdownMenuItem(
            value: v,
            child: Text(e, overflow: TextOverflow.ellipsis),
          ),
      ],
      onChanged: (v) => setState(() => cambia(v ?? voci.first.$1)),
    );
    return Wrap(
      spacing: 16,
      runSpacing: 12,
      crossAxisAlignment: WrapCrossAlignment.end,
      children: [
        SizedBox(
          width: 420,
          child: TextField(
            controller: _modello,
            decoration: const InputDecoration(
              labelText: 'Modello dell\'e-mail',
              hintText: '{nome}.{cognome}@dominio',
              helperText:
                  'Segnaposto: {nome} {cognome} {iniziale_nome} {iniziale_cognome}. Minuscolo, senza accenti, '
                  'apostrofi e spazi. Vuoto: nessuna proposta.',
              helperMaxLines: 2,
              isDense: true,
            ),
          ),
        ),
        SizedBox(
          width: 230,
          child: scelta('Nomi doppi', _nomi, const [
            ('tutti', 'tutti (mariagrazia)'),
            ('primo', 'solo il primo (maria)'),
          ], (v) => _nomi = v),
        ),
        SizedBox(
          width: 230,
          child: scelta('Cognomi doppi', _cognomi, const [
            ('tutti', 'tutti (delucarossi)'),
            ('primo', 'solo il primo (deluca)'),
          ], (v) => _cognomi = v),
        ),
        SizedBox(
          width: 200,
          child: scelta('Fra le parti', _separatore, const [
            ('', 'nulla (mariagrazia)'),
            ('.', 'punto (maria.grazia)'),
            ('-', 'trattino'),
            ('_', 'trattino basso'),
          ], (v) => _separatore = v),
        ),
        SizedBox(
          width: 320,
          child: scelta('Tre o più parole senza codice fiscale utile', _paroleMultiple, const [
            ('nome_doppio', 'l\'ultima è il cognome'),
            ('cognome_doppio', 'la prima è il nome'),
          ], (v) => _paroleMultiple = v),
        ),
        if (_adConfigurato && !_aggiornamento) ...[
          SizedBox(
            width: 200,
            child: TextField(
              controller: _adUtente,
              decoration: const InputDecoration(labelText: 'Utente di Active Directory', isDense: true),
            ),
          ),
          SizedBox(
            width: 200,
            child: TextField(
              controller: _adPassword,
              obscureText: true,
              decoration: const InputDecoration(
                labelText: 'Password',
                isDense: true,
                helperText: 'Solo per questa ricerca: non si salva',
              ),
            ),
          ),
        ],
      ],
    );
  }

  Widget _riepilogo(ThemeData tema) {
    final a = _anteprima!;
    final conteggi = <String, int>{};
    for (final r in _righe) {
      conteggi[r.azione] = (conteggi[r.azione] ?? 0) + 1; // aggiornati dalle correzioni
    }
    final ad = (a['ad'] as Map? ?? const {}).cast<String, dynamic>();
    final lettura = (a['lettura'] as Map? ?? const {}).cast<String, dynamic>();
    final colonne = (lettura['colonne'] as List? ?? const []).cast<Map<String, dynamic>>();
    final conModifiche = _righe.where((r) => r.importabile && r.differenze.isNotEmpty).toList();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          [
            'Formato riconosciuto: ${lettura['nome_formato'] ?? '—'}',
            if (lettura['riga_intestazione'] != null) 'intestazione alla riga ${lettura['riga_intestazione']}',
            ...((lettura['dettagli'] as List? ?? const []).map((x) => '$x')),
          ].join(' · '),
          style: tema.textTheme.bodySmall,
        ),
        if (colonne.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Wrap(
              spacing: 6,
              runSpacing: 4,
              children: [
                for (final c in colonne)
                  Chip(
                    visualDensity: VisualDensity.compact,
                    label: Text('${c['intestazione']} → ${c['etichetta'] ?? 'non riconosciuta'}'),
                    labelStyle: TextStyle(color: c['campo'] == null ? tema.colorScheme.error : null),
                  ),
              ],
            ),
          ),
        Text('${a['nota'] ?? ''}', style: tema.textTheme.bodySmall),
        const SizedBox(height: 4),
        Wrap(
          spacing: 8,
          runSpacing: 4,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            ChoiceChip(
              label: Text('Tutti (${_righe.length})'),
              selected: _filtro.isEmpty,
              onSelected: (_) => setState(() => _filtro = ''),
            ),
            for (final e in _etichetteAzione.entries)
              if ((conteggi[e.key] ?? 0) > 0)
                ChoiceChip(
                  label: Text('${e.value} (${conteggi[e.key]})'),
                  selected: _filtro == e.key,
                  onSelected: (_) => setState(() => _filtro = e.key),
                ),
            if (!_aggiornamento && conModifiche.isNotEmpty)
              OutlinedButton.icon(
                onPressed: () => setState(() {
                  for (final r in conModifiche) {
                    r.accettaTutte();
                    r.inclusa = true;
                  }
                }),
                icon: const Icon(Icons.done_all),
                label: const Text('Accetta tutte le modifiche'),
              ),
            const SizedBox(width: 12),
            Text('${ad['messaggio'] ?? ''}', style: tema.textTheme.bodySmall),
          ],
        ),
      ],
    );
  }

  Widget _modalitaScelta(ThemeData tema) => Row(
    children: [
      SegmentedButton<String>(
        segments: const [
          ButtonSegment(value: 'importazione', icon: Icon(Icons.playlist_add), label: Text('Importazione')),
          ButtonSegment(value: 'aggiornamento', icon: Icon(Icons.sync), label: Text('Aggiornamento')),
        ],
        selected: {_modalita},
        onSelectionChanged: _lavoro
            ? null
            : (v) => setState(() {
                _modalita = v.first;
                _anteprima = null; // l'anteprima va rifatta con la nuova modalità
                _righe = const [];
              }),
      ),
      const SizedBox(width: 12),
      Expanded(
        child: Text(
          _aggiornamento
              ? 'Solo i RUP già presenti, riconosciuti da nome e cognome (che non cambiano): tutti gli altri dati del '
                    'file sostituiscono quelli di AURA, e-mail compresa. Le righe che non corrispondono non si aggiungono.'
              : 'Aggiunge i RUP nuovi; per quelli già presenti propone le modifiche campo per campo, da accettare.',
          style: tema.textTheme.bodySmall,
        ),
      ),
    ],
  );

  Color _coloreAzione(ThemeData tema, String azione) => switch (azione) {
    'nuovo' => Colors.green.shade700,
    'aggiorna' => tema.colorScheme.primary,
    'da_sistemare' => Colors.orange.shade800,
    'non_riconosciuto' => tema.colorScheme.error,
    _ => tema.colorScheme.outline,
  };

  Widget _avvisi(ThemeData tema, List avvisi) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      for (final a in avvisi.cast<Map<String, dynamic>>())
        Padding(
          padding: const EdgeInsets.only(top: 2),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(
                switch (a['livello']) {
                  'errore' => Icons.error_outline,
                  'attenzione' => Icons.warning_amber_outlined,
                  _ => Icons.info_outline,
                },
                size: 16,
                color: switch (a['livello']) {
                  'errore' => tema.colorScheme.error,
                  'attenzione' => Colors.orange.shade800,
                  _ => tema.colorScheme.outline,
                },
              ),
              const SizedBox(width: 6),
              Expanded(child: Text('${a['testo']}', style: tema.textTheme.bodySmall)),
            ],
          ),
        ),
    ],
  );

  /// Unità operativa: si scrive o si sceglie dall'elenco delle strutture dell'ente; se manca o
  /// non è fra le strutture, l'elenco si apre al clic (o scrivendo) già filtrato.
  Widget _campoUnita(_Riga r, bool scrivibile, void Function(String) cambiato) {
    final controller = r.campi['unita_operativa']!;
    final testo = controller.text.trim();
    final conosciuta = _strutture.any((x) => x.toLowerCase() == testo.toLowerCase());
    final aiuto = _strutture.isEmpty
        ? null
        : testo.isEmpty
        ? 'scegli dall\'elenco delle strutture'
        : (conosciuta ? null : 'non è fra le strutture: sceglila dall\'elenco o lasciala così');
    return SizedBox(
      width: 360,
      child: RawAutocomplete<String>(
        textEditingController: controller,
        focusNode: r.focusUo,
        optionsBuilder: (v) {
          if (!scrivibile || _strutture.isEmpty) return const [];
          final q = v.text.trim().toLowerCase();
          final trovate = [
            for (final x in _strutture)
              if (q.isEmpty || x.toLowerCase().contains(q)) x,
          ];
          // testo che non corrisponde a nessuna struttura: si propongono tutte
          return trovate.isEmpty ? _strutture : trovate;
        },
        onSelected: (scelta) {
          final d = (r.dati['dati'] as Map?)?.cast<String, dynamic>();
          if (d != null && (d['articolo_uo'] == null || '${d['articolo_uo']}'.isEmpty)) {
            d['articolo_uo'] = articoloPerStruttura(scelta);
          }
          cambiato('unita_operativa');
        },
        fieldViewBuilder: (context, c, focus, invia) => TextField(
          controller: c,
          focusNode: focus,
          readOnly: !scrivibile,
          decoration: InputDecoration(
            labelText: 'Unità operativa',
            isDense: true,
            helperText: aiuto,
            helperMaxLines: 2,
            helperStyle: aiuto == null ? null : TextStyle(color: Colors.orange.shade800),
            suffixIcon: _strutture.isEmpty || !scrivibile
                ? null
                : IconButton(
                    tooltip: 'Elenco delle strutture',
                    icon: const Icon(Icons.arrow_drop_down),
                    onPressed: () {
                      focus.requestFocus();
                      // riapre l'elenco anche con il testo già scritto
                      final t = c.text;
                      c.value = TextEditingValue(text: '$t ', selection: TextSelection.collapsed(offset: t.length + 1));
                      c.value = TextEditingValue(text: t, selection: TextSelection.collapsed(offset: t.length));
                    },
                  ),
          ),
          onChanged: (_) => cambiato('unita_operativa'),
          onSubmitted: (_) => invia(),
        ),
        optionsViewBuilder: (context, scegli, opzioni) => Align(
          alignment: Alignment.topLeft,
          child: Material(
            elevation: 4,
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxHeight: 280, maxWidth: 480),
              child: ListView(
                padding: EdgeInsets.zero,
                shrinkWrap: true,
                children: [
                  for (final o in opzioni)
                    ListTile(dense: true, title: Text(o), onTap: () => scegli(o)),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _scheda(ThemeData tema, _Riga r) {
    final d = r.dati;
    final dati = (d['dati'] as Map?)?.cast<String, dynamic>();
    final email = (d['email'] as Map?)?.cast<String, dynamic>();
    final diff = (d['differenze'] as List? ?? const []).cast<Map<String, dynamic>>();
    final testi = (d['testi'] as Map?)?.cast<String, dynamic>();
    final colore = _coloreAzione(tema, r.azione);
    final modificabile = !_aggiornamento;
    // in Aggiornamento nome e cognome sono la chiave e non cambiano; il resto si corregge
    bool scrivibile(String k) => modificabile || (k != 'nome' && k != 'cognome');
    void cambiato(String campo) => _corretto(r, campo);
    String? erroreDi(List<String> parole) {
      final m = r.bloccanti.where((b) => parole.any((p) => b.contains(p))).toList();
      return m.isEmpty ? null : m.join('; ');
    }

    Widget campo(String k, String etichetta, double larghezza, {String? errore, String? aiuto}) => SizedBox(
      width: larghezza,
      child: TextField(
        controller: r.campi[k],
        readOnly: !scrivibile(k),
        decoration: InputDecoration(
          labelText: etichetta,
          isDense: true,
          errorText: errore,
          errorMaxLines: 2,
          helperText: aiuto,
          helperMaxLines: 2,
        ),
        onChanged: (_) => cambiato(k),
      ),
    );
    return Card(
      key: ValueKey('rup-${d['indice']}'),
      shape: RoundedRectangleBorder(
        side: BorderSide(color: colore.withValues(alpha: 0.5)),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Checkbox(
                  value: r.inclusa && r.importabile,
                  onChanged: r.importabile && modificabile ? (v) => setState(() => r.inclusa = v ?? false) : null,
                ),
                Chip(
                  label: Text(_etichetteAzione[r.azione] ?? r.azione),
                  labelStyle: TextStyle(color: colore),
                  side: BorderSide(color: colore),
                  visualDensity: VisualDensity.compact,
                ),
                const SizedBox(width: 8),
                Text(
                  d['origine'] != null
                      ? 'Riga ${'${d['origine']}'.replaceFirst('riga ', '')}'
                      : 'Blocco ${d['indice']}',
                  style: tema.textTheme.bodySmall,
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(
                    [d['titolo'], d['nome_completo']].where((x) => x != null && '$x'.isNotEmpty).join(' '),
                    style: tema.textTheme.titleSmall,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                if (d['rup_esistente'] != null)
                  Text(
                    'RUP presente: id ${(d['rup_esistente'] as Map)['id']} (per ${d['corrispondenza']})',
                    style: tema.textTheme.bodySmall,
                  ),
              ],
            ),
            if (dati != null) ...[
              const SizedBox(height: 8),
              Wrap(
                spacing: 12,
                runSpacing: 8,
                crossAxisAlignment: WrapCrossAlignment.end,
                children: [
                  campo('titolo', 'Titolo', 110),
                  campo('nome', 'Nome', 160),
                  campo('cognome', 'Cognome', 180),
                  SizedBox(
                    width: 190,
                    child: DropdownButtonFormField<String?>(
                      initialValue: r.forma,
                      isDense: true,
                      isExpanded: true,
                      decoration: const InputDecoration(labelText: 'Forma del testo', isDense: true),
                      items: const [
                        DropdownMenuItem(value: null, child: Text('da scegliere')),
                        DropdownMenuItem(value: 'maschile', child: Text('maschile')),
                        DropdownMenuItem(value: 'femminile', child: Text('femminile')),
                      ],
                      onChanged: modificabile
                          ? (v) {
                              setState(() => r.forma = v);
                              cambiato('forma');
                            }
                          : null,
                    ),
                  ),
                  SizedBox(
                    width: 300,
                    child: TextField(
                      controller: r.campi['email'],
                      readOnly: !modificabile,
                      decoration: InputDecoration(
                        labelText: 'E-mail',
                        isDense: true,
                        helperText: email == null ? null : (_statiEmail['${email['stato']}'] ?? '${email['stato']}'),
                      ),
                      onChanged: (_) => cambiato('email'),
                    ),
                  ),
                  _campoUnita(r, scrivibile('unita_operativa'), cambiato),
                  campo('luogo_nascita', 'Luogo di nascita', 180),
                  SizedBox(
                    width: 170,
                    child: TextField(
                      controller: r.dataNascita,
                      readOnly: !scrivibile('data_nascita'),
                      decoration: InputDecoration(
                        labelText: 'Data di nascita',
                        hintText: 'gg/mm/aaaa',
                        isDense: true,
                        errorText: erroreDi(const ['data']),
                        errorMaxLines: 3,
                      ),
                      onChanged: (_) => cambiato('data_nascita'),
                    ),
                  ),
                  campo('codice_fiscale', 'Codice fiscale', 220, errore: erroreDi(const ['codice fiscale'])),
                  if (r.daRicontrollare)
                    const Padding(
                      padding: EdgeInsets.only(bottom: 6),
                      child: SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)),
                    ),
                ],
              ),
            ],
            if (dati == null && r.azione == 'non_riconosciuto' && modificabile)
              Align(
                alignment: Alignment.centerLeft,
                child: TextButton.icon(
                  onPressed: () => setState(r.compilaAMano),
                  icon: const Icon(Icons.edit_note),
                  label: const Text('Compila a mano come nuovo RUP'),
                ),
              ),
            if (diff.isNotEmpty) ...[
              const SizedBox(height: 6),
              Text(
                _aggiornamento
                    ? 'Modifiche che l\'aggiornamento applica (nome e cognome restano quelli di AURA):'
                    : 'Differenze con il RUP presente (si aggiornano solo i campi spuntati):',
                style: tema.textTheme.bodySmall,
              ),
              Wrap(
                spacing: 8,
                runSpacing: 4,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  for (final x in diff)
                    FilterChip(
                      label: Text(
                        '${x['etichetta']}: ${x['attuale'] ?? '—'} → ${x['nuovo']}'
                        '${x['campo'] == 'email' && (x['contratti'] ?? 0) > 0 ? ' (${x['contratti']} contratti passeranno alla nuova e-mail)' : ''}',
                      ),
                      selected: _aggiornamento || r.scelti.contains(x['campo']),
                      onSelected: modificabile
                          ? (v) => setState(() => v ? r.scelti.add('${x['campo']}') : r.scelti.remove(x['campo']))
                          : null,
                    ),
                  if (modificabile && diff.length > 1)
                    TextButton.icon(
                      onPressed: () => setState(() {
                        r.accettaTutte();
                        r.inclusa = true;
                      }),
                      icon: const Icon(Icons.done_all, size: 18),
                      label: const Text('Accetta tutte le modifiche'),
                    ),
                ],
              ),
            ],
            if ((d['avvisi'] as List? ?? const []).isNotEmpty) _avvisi(tema, d['avvisi'] as List),
            if (testi != null)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(
                  '${testi['dichiarazione']}\n${testi['servizio']}',
                  style: tema.textTheme.bodySmall?.copyWith(fontStyle: FontStyle.italic),
                ),
              ),
            ExpansionTile(
              tilePadding: EdgeInsets.zero,
              dense: true,
              initiallyExpanded: !r.importabile,
              title: Text(
                r.importabile ? 'Testo originale' : 'Testo non riconosciuto',
                style: tema.textTheme.bodySmall,
              ),
              children: [
                Align(
                  alignment: Alignment.centerLeft,
                  child: SelectableText('${d['testo']}', style: tema.textTheme.bodySmall),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final visibili = [
      for (final r in _righe)
        if (_filtro.isEmpty || r.azione == _filtro || r.toccata) r,
    ];
    final selezionate = _righe.where((r) => r.inclusa && r.importabile).length;
    return Dialog(
      insetPadding: const EdgeInsets.all(24),
      child: SizedBox(
        width: 1200,
        height: 860,
        child: Padding(
          padding: const EdgeInsets.all(20),
          child: _caricamento
              ? const Center(child: CircularProgressIndicator())
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('Importa o aggiorna RUP', style: tema.textTheme.titleLarge),
                    const SizedBox(height: 4),
                    Text(
                      'Il documento si legge solo per l\'anteprima (non si salva) e nessun dato va al modello linguistico. '
                      'Non si scrive nulla finché non premi «Importa le righe selezionate».',
                      style: tema.textTheme.bodySmall,
                    ),
                    const SizedBox(height: 12),
                    _modalitaScelta(tema),
                    const SizedBox(height: 12),
                    // zona della scelta del file: il «?» (e un clic in modalità guida) apre «Come preparare il file»
                    MarcaGuida(
                      guida: () => guidaFileRup,
                      child: Row(
                        children: [
                          OutlinedButton.icon(
                            onPressed: _lavoro ? null : _scegli,
                            icon: const Icon(Icons.attach_file),
                            label: const Text('Scegli file'),
                          ),
                          IconButton(
                            tooltip: 'Come preparare il file',
                            icon: const Icon(Icons.help_outline),
                            onPressed: () => apriGuida(context, guidaFileRup),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Text(
                              _file?.name ?? 'Nessun file scelto (Word, Excel, LibreOffice o CSV)',
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                          FilledButton.icon(
                            onPressed: _file == null || _lavoro ? null : _analizza,
                            icon: const Icon(Icons.preview_outlined),
                            label: Text(_anteprima == null ? 'Mostra l\'anteprima' : 'Rifai l\'anteprima'),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 12),
                    // dopo l'anteprima le impostazioni si chiudono, per lasciare spazio all'elenco
                    if (_anteprima == null)
                      _impostazioni()
                    else
                      ExpansionTile(
                        tilePadding: EdgeInsets.zero,
                        dense: true,
                        title: Text('Modello dell\'e-mail e altre impostazioni', style: tema.textTheme.bodyMedium),
                        children: [_impostazioni()],
                      ),
                    const Divider(height: 24),
                    if (_lavoro) const LinearProgressIndicator(),
                    if (_anteprima != null) ...[
                      _riepilogo(tema),
                      const SizedBox(height: 8),
                      Expanded(
                        child: visibili.isEmpty
                            ? const Center(child: Text('Nessun blocco in questa vista'))
                            : ListView(children: [for (final r in visibili) _scheda(tema, r)]),
                      ),
                    ] else
                      const Expanded(child: Center(child: Text('Scegli il file e premi «Mostra l\'anteprima».'))),
                    const SizedBox(height: 12),
                    Row(
                      children: [
                        Text(
                          _anteprima == null ? '' : 'Righe selezionate: $selezionate',
                          style: tema.textTheme.bodyMedium,
                        ),
                        const Spacer(),
                        TextButton(
                          onPressed: _lavoro ? null : () => Navigator.pop(context, false),
                          child: const Text('Chiudi'),
                        ),
                        const SizedBox(width: 8),
                        FilledButton.icon(
                          onPressed: selezionate == 0 || _lavoro ? null : _importa,
                          icon: const Icon(Icons.check),
                          label: Text(_aggiornamento ? 'Aggiorna i RUP' : 'Importa le righe selezionate'),
                        ),
                      ],
                    ),
                  ],
                ),
        ),
      ),
    );
  }
}

/// Gli altri RUP di [tutti] (escluso [rif]), prima quelli con lo stesso cognome, poi per nome.
List<Map<String, dynamic>> altriRupPerCognome(Map<String, dynamic> rif, List<Map<String, dynamic>> tutti) {
  String cognome(Map<String, dynamic> r) =>
      '${r['cognome'] ?? '${r['nome_rup'] ?? ''}'.split(' ').last}'.toLowerCase();
  final mio = cognome(rif);
  final altri = [
    for (final r in tutti)
      if (r['id'] != rif['id']) r,
  ];
  altri.sort((a, b) {
    final pa = cognome(a) == mio ? 0 : 1, pb = cognome(b) == mio ? 0 : 1;
    return pa != pb ? pa - pb : '${a['nome_rup']}'.compareTo('${b['nome_rup']}');
  });
  return altri;
}

String _etichettaRup(Map<String, dynamic> r) =>
    '${r['nome_rup'] ?? ''} – ${r['email'] ?? 'senza e-mail'} (id ${r['id']})${r['attivo'] == false ? ' · non attivo' : ''}';

/// Finestra «Unisci RUP»: [tieni] resta (con la sua e-mail), si sceglie il doppione fra gli altri
/// RUP (proposti prima quelli con lo stesso cognome), poi campo per campo quale valore tenere.
class UnisciRupDialog extends StatefulWidget {
  const UnisciRupDialog({super.key, required this.api, required this.tieni, required this.tutti});

  final ContrattiApi api;
  final Map<String, dynamic> tieni;
  final List<Map<String, dynamic>> tutti;

  @override
  State<UnisciRupDialog> createState() => _UnisciRupDialogState();
}

class _UnisciRupDialogState extends State<UnisciRupDialog> {
  late Map<String, dynamic> _tieni = widget.tieni;
  Map<String, dynamic>? _doppione;
  Map<String, dynamic>? _anteprima;
  final _scelte = <String, String>{};
  bool _lavoro = false;

  bool _eliminaDoppione = true;

  String _etichetta(Map<String, dynamic> r) => _etichettaRup(r);

  List<Map<String, dynamic>> get _candidati => altriRupPerCognome(_tieni, widget.tutti);

  Future<void> _carica() async {
    final d = _doppione;
    if (d == null) return;
    setState(() => _lavoro = true);
    try {
      final a = await widget.api.anteprimaUnioneRup(_tieni['id'] as Object, d['id'] as Object);
      if (!mounted) return;
      final t = (a['tieni'] as Map).cast<String, dynamic>(), x = (a['doppione'] as Map).cast<String, dynamic>();
      setState(() {
        _anteprima = a;
        _scelte.clear();
        for (final c in (a['campi'] as List).cast<Map<String, dynamic>>()) {
          final k = '${c['campo']}';
          final vuoto = t[k] == null || '${t[k]}'.isEmpty;
          _scelte[k] = vuoto && x[k] != null && '${x[k]}'.isNotEmpty ? 'doppione' : 'tieni';
        }
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _conferma() async {
    final d = _doppione;
    if (d == null) return;
    setState(() => _lavoro = true);
    try {
      final esito = await widget.api
          .unisciRup(_tieni['id'] as Object, d['id'] as Object, _scelte, eliminaDoppione: _eliminaDoppione);
      if (!mounted) return;
      final tolto = esito['doppione_eliminato'] == true ? ' L\'id ${d['id']} è stato eliminato.' : '';
      ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(
        content: Text('RUP uniti: resta l\'id ${_tieni['id']}; contratti spostati: ${esito['contratti_spostati']}.$tolto'),
      ));
      Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        setState(() => _lavoro = false);
        mostraErrore(context, e);
      }
    }
  }

  String _valore(Map<String, dynamic> r, String k) {
    final v = r[k];
    if (v == null || '$v'.isEmpty) return '—';
    return k == 'data_nascita' ? formatData(v) : '$v';
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final a = _anteprima;
    final t = (a?['tieni'] as Map?)?.cast<String, dynamic>();
    final x = (a?['doppione'] as Map?)?.cast<String, dynamic>();
    return AlertDialog(
      title: const Text('Unisci RUP'),
      content: SizedBox(
        width: 820,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Resta: ${_etichetta(_tieni)}', style: tema.textTheme.titleSmall),
              const SizedBox(height: 8),
              DropdownButtonFormField<Object>(
                key: const Key('unisci-doppione'),
                initialValue: _doppione?['id'] as Object?,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Doppione da unire (stessa persona)', isDense: true),
                items: [
                  for (final r in _candidati)
                    DropdownMenuItem(value: r['id'] as Object, child: Text(_etichetta(r), overflow: TextOverflow.ellipsis)),
                ],
                onChanged: _lavoro
                    ? null
                    : (id) {
                        setState(() => _doppione = _candidati.firstWhere((r) => r['id'] == id));
                        _carica();
                      },
              ),
              if (_lavoro) const Padding(padding: EdgeInsets.only(top: 8), child: LinearProgressIndicator()),
              if (t != null && x != null) ...[
                const SizedBox(height: 12),
                Row(children: [
                  Expanded(
                    child: Text(
                      'Contratti: id ${t['id']} → ${t['contratti']}, id ${x['id']} → ${x['contratti']}. Dopo l\'unione i '
                      '${x['contratti']} contratti dell\'id ${x['id']} passano all\'e-mail ${t['email']}; l\'id ${x['id']} '
                      '${_eliminaDoppione ? 'si elimina' : 'resta nella tabella, non attivo'}. Per tenere l\'e-mail '
                      'dell\'altro, scambia chi resta.',
                      style: tema.textTheme.bodySmall,
                    ),
                  ),
                  TextButton.icon(
                    onPressed: _lavoro
                        ? null
                        : () {
                            setState(() {
                              final vecchio = _tieni;
                              _tieni = _doppione!;
                              _doppione = vecchio;
                            });
                            _carica();
                          },
                    icon: const Icon(Icons.swap_horiz),
                    label: const Text('Scambia chi resta'),
                  ),
                ]),
                const SizedBox(height: 8),
                Table(
                  columnWidths: const {0: FixedColumnWidth(190)},
                  defaultVerticalAlignment: TableCellVerticalAlignment.middle,
                  children: [
                    TableRow(children: [
                      const SizedBox(),
                      Text('Resta (id ${t['id']})', style: tema.textTheme.labelLarge),
                      Text('Doppione (id ${x['id']})', style: tema.textTheme.labelLarge),
                    ]),
                    for (final c in (a!['campi'] as List).cast<Map<String, dynamic>>())
                      TableRow(children: [
                        Text('${c['etichetta']}'),
                        for (final (lato, r) in [('tieni', t), ('doppione', x)])
                          RadioListTile<String>(
                            key: Key('unisci-${c['campo']}-$lato'),
                            dense: true,
                            contentPadding: EdgeInsets.zero,
                            value: lato,
                            groupValue: _scelte['${c['campo']}'],
                            onChanged: (v) => setState(() => _scelte['${c['campo']}'] = v!),
                            title: Text(_valore(r, '${c['campo']}')),
                          ),
                      ]),
                    TableRow(children: [
                      const Text('E-mail'),
                      Text('${t['email'] ?? '—'} (resta)'),
                      Text('${x['email'] ?? '—'}', style: TextStyle(color: tema.colorScheme.outline)),
                    ]),
                  ],
                ),
                CheckboxListTile(
                  key: const Key('unisci-elimina-doppione'),
                  contentPadding: EdgeInsets.zero,
                  controlAffinity: ListTileControlAffinity.leading,
                  value: _eliminaDoppione,
                  onChanged: _lavoro ? null : (v) => setState(() => _eliminaDoppione = v ?? false),
                  title: const Text('Elimina il doppione dopo l\'unione'),
                  subtitle: const Text('Senza spunta il doppione resta nella tabella, non attivo.'),
                ),
              ],
            ],
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: _lavoro ? null : () => Navigator.pop(context, false), child: const Text('Annulla')),
        FilledButton.icon(
          onPressed: _lavoro || t == null ? null : _conferma,
          icon: const Icon(Icons.merge_type),
          label: const Text('Unisci'),
        ),
      ],
    );
  }
}

/// Finestra «Elimina RUP» (amministratore): quanti contratti ha [rup]; se ne ha (anche chiusi)
/// si sceglie a quale altro RUP attivo con e-mail riversarli (prima quelli con lo stesso
/// cognome) e senza scelta non si conferma; senza contratti basta la conferma.
class EliminaRupDialog extends StatefulWidget {
  const EliminaRupDialog({super.key, required this.api, required this.rup, required this.tutti});

  final ContrattiApi api;
  final Map<String, dynamic> rup;
  final List<Map<String, dynamic>> tutti;

  @override
  State<EliminaRupDialog> createState() => _EliminaRupDialogState();
}

class _EliminaRupDialogState extends State<EliminaRupDialog> {
  Map<String, dynamic>? _anteprima;
  Object? _errore;
  Object? _destinazione;
  bool _lavoro = true;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final a = await widget.api.anteprimaEliminazioneRup(widget.rup['id'] as Object);
      if (mounted) setState(() => _anteprima = a);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  List<Map<String, dynamic>> get _candidati => [
        for (final r in altriRupPerCognome(widget.rup, widget.tutti))
          if (r['attivo'] != false && '${r['email'] ?? ''}'.contains('@')) r,
      ];

  int get _daRiversare => (_anteprima?['da_riversare'] as num?)?.toInt() ?? 0;

  Future<void> _conferma() async {
    setState(() => _lavoro = true);
    try {
      await widget.api.eliminaRup(widget.rup['id'] as Object, riversaA: _daRiversare > 0 ? _destinazione : null);
      if (!mounted) return;
      ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(
        content: Text('RUP id ${widget.rup['id']} eliminato'
            '${_daRiversare > 0 ? '; $_daRiversare contratti riversati sull\'id $_destinazione' : ''}.'),
      ));
      Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        setState(() => _lavoro = false);
        mostraErrore(context, e);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final a = _anteprima;
    final n = _daRiversare;
    final chiusi = (a?['contratti_chiusi'] as num?)?.toInt() ?? 0;
    final altri = (a?['altri_riferimenti'] as List? ?? const []).cast<Object>();
    final pronto = a != null && !_lavoro && (n == 0 || _destinazione != null);
    return AlertDialog(
      title: const Text('Elimina RUP'),
      content: SizedBox(
        width: 640,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(_etichettaRup(widget.rup), style: tema.textTheme.titleSmall),
              const SizedBox(height: 8),
              if (_errore != null) Text('$_errore', style: TextStyle(color: tema.colorScheme.error)),
              if (a == null && _errore == null) const LinearProgressIndicator(),
              if (a != null) ...[
                Text(
                  n == 0
                      ? 'Non ha contratti: si può eliminare. La riga e la sua anagrafica si cancellano e non si '
                          'possono recuperare.'
                      : 'Ha ${a['contratti']} contratti${chiusi > 0 ? ' (più $chiusi chiusi)' : ''}: prima di '
                          'eliminarlo scegli a quale RUP riversarli. Poi la riga e la sua anagrafica si cancellano e '
                          'non si possono recuperare.',
                  key: const Key('elimina-conteggio'),
                ),
                for (final r in altri)
                  Padding(
                    padding: const EdgeInsets.only(top: 4),
                    child: Text('$r', style: tema.textTheme.bodySmall),
                  ),
                if (n > 0) ...[
                  const SizedBox(height: 12),
                  DropdownButtonFormField<Object>(
                    key: const Key('elimina-riversa'),
                    initialValue: _destinazione,
                    isExpanded: true,
                    decoration: const InputDecoration(labelText: 'Riversa i contratti su', isDense: true),
                    items: [
                      for (final r in _candidati)
                        DropdownMenuItem(
                          value: r['id'] as Object,
                          child: Text(_etichettaRup(r), overflow: TextOverflow.ellipsis),
                        ),
                    ],
                    onChanged: _lavoro ? null : (id) => setState(() => _destinazione = id),
                  ),
                ],
              ],
              if (_lavoro && a != null)
                const Padding(padding: EdgeInsets.only(top: 8), child: LinearProgressIndicator()),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: _lavoro && a != null ? null : () => Navigator.pop(context, false), child: const Text('Annulla')),
        FilledButton.icon(
          key: const Key('elimina-conferma'),
          style: FilledButton.styleFrom(backgroundColor: tema.colorScheme.error),
          onPressed: pronto ? _conferma : null,
          icon: const Icon(Icons.delete_outline),
          label: Text(n > 0 ? 'Riversa ed elimina' : 'Elimina'),
        ),
      ],
    );
  }
}
