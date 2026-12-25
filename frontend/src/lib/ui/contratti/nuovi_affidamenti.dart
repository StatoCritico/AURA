import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'affidamenti_api.dart';
import 'affidamenti_comune.dart';
import 'ccnl_scelta.dart';
import 'cpv_scelta.dart';

/// AURA – Contratti → Nuovi affidamenti (20/12/2026): il modulo RUP degli affidamenti diretti e la sua
/// attivazione da parte degli amministrativi, in una sola pagina.
///
/// A sinistra l'elenco: il RUP vede i suoi affidamenti (più bozze in parallelo: niente si perde se uno
/// urgente passa avanti) e crea il nuovo; chi ha la presa in carico vede anche, con «Da attivare», quelli
/// inviati da tutti i RUP. A destra la scheda, che mostra solo i campi della natura della prestazione
/// (regole dell'API, common/contratti/proposte.py) e calcola gli importi mentre si scrive. Sotto: «Salva»
/// (sempre) e «Invia» (controlla tutto: campi mancanti in rosso e la schermata «Da completare»). Per
/// l'attivatore la stessa scheda, in sola lettura per i campi del RUP, con oggetto completo (e titoli simili),
/// oggetto compatto della cartella, CPV (quello proposto dal RUP o un altro),
/// CCNL e i pulsanti Prendi in carico, Assegna a collega, Respingi, Crea contratto.
class NuoviAffidamentiPage extends StatefulWidget {
  const NuoviAffidamentiPage({super.key, this.solaLettura = false, this.apriOperatori});

  /// Apre Contratti → Operatori con l'operatore da aggiungere; null se l'utente non può modificarli.
  final void Function(Map<String, dynamic> operatore)? apriOperatori;
  final bool solaLettura;

  @override
  State<NuoviAffidamentiPage> createState() => _NuoviAffidamentiPageState();
}

/// Campi del RUP inviati con «Salva».
const _campiRup = [
  'struttura_id', 'categoria', 'natura', 'dec_nome', 'dec_email', 'dec_esterno', 'cse_nome', 'cse_email', 'cse_esterno', 'soa_categorie',
  'tipo_intervento',
  'oggetto_rup', 'cpv_rup', 'cup', 'motivazione', 'finanziamento', 'finanziamento_dettaglio', 'opzione', 'data_completamento',
  'data_opzione', 'sicurezza', 'importo_base', 'oneri_inclusi', 'oneri_sicurezza', 'oneri_sicurezza_tipo',
  'oneri_sicurezza_percentuale', 'importo_opzioni', 'sconto_tipo', 'sconto_euro',
  'sconto_percentuale', 'importo_offerto', 'manodopera_tipo', 'manodopera_euro', 'manodopera_percentuale', 'iva_percentuale',
  'piu_preventivi', 'numero_preventivi', 'operatore_id', 'operatore_nome', 'operatore_piva', 'operatore_cf',
  'dichiara_esperienze', 'dichiara_congruita', 'note_rup',
]; // fmt: skip

/// Euro o percentuale per [prefisso] (sconto, manodopera, oneri_sicurezza): la scelta fatta; senza, percentuale
/// (22/12/2026), a meno che ci sia già solo l'importo in euro (moduli di prima).
String tipoValore(Map<String, dynamic> d, String prefisso) {
  final scelto = d['${prefisso}_tipo'];
  if (scelto is String) return scelto;
  final inEuro = d[prefisso == 'oneri_sicurezza' ? prefisso : '${prefisso}_euro'];
  return inEuro != null && d['${prefisso}_percentuale'] == null ? 'euro' : 'percentuale';
}

/// I campi degli importi che AURA compila dal preventivo (common/contratti/proposte.compila_importi).
const _campiImporti = ['importo_base', 'oneri_inclusi', 'oneri_sicurezza_tipo', 'oneri_sicurezza',
  'oneri_sicurezza_percentuale', 'sconto_tipo', 'sconto_euro', 'sconto_percentuale', 'manodopera_tipo',
  'manodopera_euro', 'manodopera_percentuale', 'iva_percentuale']; // fmt: skip

/// Valori calcolati come common/contratti/proposte.calcola: valore complessivo, sconto, importo
/// contrattuale, manodopera (sull'importo al lordo dello sconto, oneri compresi, opzione esclusa). Gli oneri in
/// percentuale sono riferiti all'importo ribassabile: in aggiunta con «oneri esclusi», a scorporo con «oneri
/// inclusi» (5% → ribassabile = importo × 100/105).
Map<String, double?> calcolaImporti(Map<String, dynamic> d, {required bool oneri, required bool manodopera}) {
  double? n(Object? v) => v is num ? v.toDouble() : num.tryParse('${v ?? ''}')?.toDouble();
  final scritto = n(d['importo_base']);
  final opzione = d['opzione'] == true ? (n(d['importo_opzioni']) ?? 0) : 0.0;
  final out = <String, double?>{'valore_complessivo': null, 'sconto_euro': null, 'sconto_percentuale': null,
      'importo_contrattuale': null, 'manodopera_euro': null, 'manodopera_percentuale': null,
      'base_ribassabile': null, 'oneri_euro': null, 'oneri_percentuale': null}; // fmt: skip
  if (scritto == null) return out;
  double r2(double x) => (x * 100).roundToDouble() / 100;
  final inclusi = oneri && d['oneri_inclusi'] == true;
  if (oneri) {
    if (tipoValore(d, 'oneri_sicurezza') == 'percentuale') {
      out['oneri_percentuale'] = n(d['oneri_sicurezza_percentuale']);
      final p = out['oneri_percentuale'];
      if (p != null && p > -100) out['oneri_euro'] = r2(inclusi ? scritto - r2(scritto * 100 / (100 + p)) : scritto * p / 100);
    } else {
      out['oneri_euro'] = n(d['oneri_sicurezza']);
      final ribassabile = scritto - (inclusi ? out['oneri_euro'] ?? 0 : 0);
      if (out['oneri_euro'] != null && ribassabile > 0) out['oneri_percentuale'] = out['oneri_euro']! * 100 / ribassabile;
    }
  }
  final o = out['oneri_euro'] ?? 0;
  final base = inclusi ? scritto - o : scritto;
  out['base_ribassabile'] = r2(base);
  out['valore_complessivo'] = r2(base + o + opzione);
  final offerto = n(d['importo_offerto']);
  if (tipoValore(d, 'sconto') == 'offerta_pu') {
    // offerta a prezzi unitari: dall'importo totale offerto lo sconto all'indietro; il totale comprende gli
    // oneri se li comprende la base d'asta
    if (offerto != null) {
      out['sconto_euro'] = r2(r2(base) + (inclusi ? o : 0) - offerto);
      out['sconto_percentuale'] = base == 0 ? null : out['sconto_euro']! * 100 / base;
    }
  } else if (tipoValore(d, 'sconto') == 'percentuale' && n(d['sconto_percentuale']) != null) {
    out['sconto_percentuale'] = n(d['sconto_percentuale']);
    out['sconto_euro'] = r2(base * out['sconto_percentuale']! / 100);
  } else if (n(d['sconto_euro']) != null) {
    out['sconto_euro'] = n(d['sconto_euro']);
    out['sconto_percentuale'] = base == 0 ? null : out['sconto_euro']! * 100 / base;
  }
  if (out['sconto_euro'] != null) out['importo_contrattuale'] = r2(base - out['sconto_euro']! + o);
  if (manodopera) {
    final lordo = base + o;
    if (tipoValore(d, 'manodopera') == 'percentuale' && n(d['manodopera_percentuale']) != null) {
      out['manodopera_percentuale'] = n(d['manodopera_percentuale']);
      out['manodopera_euro'] = r2(lordo * out['manodopera_percentuale']! / 100);
    } else if (n(d['manodopera_euro']) != null) {
      out['manodopera_euro'] = n(d['manodopera_euro']);
      out['manodopera_percentuale'] = lordo == 0 ? null : out['manodopera_euro']! * 100 / lordo;
    }
  }
  return out;
}

/// La schermata «Da completare»: l'elenco di quello che manca e dei controlli non superati.
Future<void> mostraDaCompletare(BuildContext context, String titolo, Map<String, String> errori,
    {List<String> avvisi = const []}) => showDialog<void>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(titolo),
        content: SizedBox(
          width: 560,
          child: ListView(shrinkWrap: true, children: [
            for (final e in errori.entries)
              ListTile(
                dense: true,
                leading: Icon(Icons.error_outline, color: Theme.of(c).colorScheme.error),
                title: Text(etichetteCampiProposta[e.key] ?? e.key),
                subtitle: Text(e.value),
              ),
            for (final a in avvisi)
              ListTile(dense: true, leading: const Icon(Icons.info_outline), title: Text(a)),
          ]),
        ),
        actions: [FilledButton(onPressed: () => Navigator.pop(c), child: const Text('Ho capito'))],
      ),
    ); // fmt: skip

class _NuoviAffidamentiPageState extends State<NuoviAffidamentiPage> {
  late final AffidamentiApi _api = AffidamentiApi(apiDi(context));
  Map<String, dynamic>? _rif;
  Object? _erroreCaricamento;
  List<Map<String, dynamic>> _elenco = const [];
  Map<String, dynamic>? _conteggi;
  bool _daAttivare = false; // vista dell'attivatore
  String _statoAttivatore = 'inviata,presa_in_carico';
  String? _selezionato;
  Map<String, dynamic>? _p; // il modulo aperto, come l'API lo restituisce
  Map<String, dynamic> _dati = {}; // i campi in modifica
  Map<String, String> _errori = {};
  bool _modificato = false, _occupato = false;
  bool _legge = false; // AURA sta leggendo il preventivo
  bool _scrive = false; // AURA sta scrivendo la bozza della motivazione
  final _testi = <String, TextEditingController>{};
  Map<String, dynamic>? _simili;
  // ultimo CPV scelto (principale o secondario): il dialogo si riapre posizionato lì
  String? _ultimoCpv;
  // caselle con i suggerimenti: fuochi dei campi
  final _fuochi = <String, FocusNode>{};

  bool get _sonoRup => _rif?['sono_rup'] == true;
  bool get _attivatore => _rif?['amministrativo'] == true;
  bool get _modificabile => !widget.solaLettura && _p?['modificabile'] == true && !_daAttivare;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    for (final t in _testi.values) {
      t.dispose();
    }
    for (final f in _fuochi.values) {
      f.dispose();
    }
    super.dispose();
  }

  Future<void> _carica() async {
    try {
      final rif = await _api.riferimenti();
      if (!mounted) return;
      setState(() {
        _rif = rif;
        _daAttivare = rif['sono_rup'] != true && rif['amministrativo'] == true;
      });
      await _ricaricaElenco();
    } catch (e) {
      if (mounted) setState(() => _erroreCaricamento = e);
    }
  }

  Future<void> _ricaricaElenco({String? apri}) async {
    try {
      final r = await _api.elenco(amministrativi: _daAttivare, stato: _daAttivare ? _statoAttivatore : '');
      if (!mounted) return;
      setState(() {
        _elenco = (r['proposte'] as List? ?? const []).cast<Map<String, dynamic>>();
        _conteggi = r['conteggi'] as Map<String, dynamic>?;
      });
      final id = apri ?? _selezionato;
      if (id != null && _elenco.any((x) => x['id'] == id)) {
        await _apri(id);
      } else if (id != null && apri == null) {
        setState(() => _chiudi());
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  void _chiudi() {
    _selezionato = null;
    _p = null;
    _dati = {};
    _errori = {};
    _simili = null;
    _ultimoCpv = null;
    _modificato = false;
    for (final t in _testi.values) {
      t.dispose();
    }
    _testi.clear();
  }

  Future<bool> _lasciaModifiche() async {
    if (!_modificato) return true;
    return conferma(context, 'Modifiche non salvate', 'Il modulo aperto ha modifiche non salvate: le perdi?');
  }

  Future<void> _apri(String id) async {
    try {
      final p = await _api.leggi(id);
      if (!mounted) return;
      setState(() {
        _chiudi();
        _imposta(p);
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  void _imposta(Map<String, dynamic> p) {
    _selezionato = p['id'] as String?;
    _p = p;
    _dati = {for (final k in _campiRup) k: p[k]};
    _dati['oggetto_esteso'] = p['oggetto_esteso'] ?? p['oggetto_esteso_proposto'];
    _dati['iva_percentuale'] ??= _rif?['iva_predefinita'] ?? 22;
    _dati['oggetto_compatto'] = p['oggetto_compatto'] ?? p['oggetto_compatto_proposto'];
    _dati['cpv'] = p['cpv'];
    _dati['cpv_secondari'] = [...(p['cpv_secondari'] as List? ?? const []).map((x) => '$x')];
    _dati['ccnl'] = p['ccnl'];
    final secondari = _dati['cpv_secondari'] as List;
    _ultimoCpv = secondari.isNotEmpty ? '${secondari.last}' : (p['cpv'] ?? p['cpv_rup']) as String?;
    _errori = (p['errori'] as Map? ?? const {}).map((k, v) => MapEntry('$k', '$v'));
    _modificato = false;
    for (final e in _testi.entries) {
      e.value.text = _testoDi(e.key);
    }
  }

  String _testoDi(String campo) {
    final v = _dati[campo];
    if (v == null) return '';
    if (v is List) return v.join(', ');
    if (v is num) return testoDaNumero(v);
    return '$v';
  }

  // --- azioni del RUP --------------------------------------------------------------------------

  Map<String, dynamic> _corpo() => {for (final k in _campiRup) k: _dati[k]};

  Future<void> _nuovo() async {
    if (!await _lasciaModifiche()) return;
    try {
      final p = await _api.nuova();
      await _ricaricaElenco(apri: p['id'] as String);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _salva({bool silenzioso = false}) async {
    final id = _selezionato;
    if (id == null) return;
    setState(() => _occupato = true);
    try {
      final p = await _api.salva(id, _corpo());
      if (!mounted) return;
      setState(() => _imposta(p));
      if (!silenzioso) mostraMessaggio(context, 'Salvato');
      await _ricaricaElenco();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _invia() async {
    final id = _selezionato;
    if (id == null) return;
    await _salva(silenzioso: true);
    if (!mounted) return;
    setState(() => _occupato = true);
    try {
      final p = await _api.invia(id);
      if (!mounted) return;
      setState(() => _imposta(p));
      final avvisi = (p['avvisi'] as List? ?? const []).map((x) => '$x').toList();
      mostraMessaggio(context, 'Inviato all\'ufficio amministrativo${avvisi.isEmpty ? '' : ' – ${avvisi.join(' · ')}'}');
      await _ricaricaElenco();
      await _chiediOperatore(p['operatore_da_censire']);
    } on ApiException catch (e) {
      if (!mounted) return;
      final errori = erroriDa(e.corpo);
      if (e.status == 422 && errori.isNotEmpty) {
        setState(() => _errori = errori);
        await mostraDaCompletare(context, 'Da completare prima dell\'invio', errori);
      } else {
        mostraErrore(context, e);
      }
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _elimina() async {
    final id = _selezionato;
    if (id == null || !await conferma(context, 'Elimina la bozza', 'La bozza e i suoi allegati si eliminano.')) return;
    try {
      await _api.elimina(id);
      if (!mounted) return;
      setState(_chiudi);
      await _ricaricaElenco();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _allega(String tipo) async {
    final id = _selezionato;
    if (id == null) return;
    final file = await scegliFiles(['pdf', 'jpg', 'jpeg', 'png', 'tif', 'tiff']);
    if (file.isEmpty) return;
    if (_modificato) await _salva(silenzioso: true);
    try {
      final r = await _api.allega(id, [for (final f in file) (f.name, f.bytes)], tipo: tipo);
      if (!mounted) return;
      setState(() => _imposta(r['proposta'] as Map<String, dynamic>));
      if (tipo == 'preventivo') await _compilaImporti();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// AURA legge il preventivo e compila gli importi (vuoti o, con [sostituisci], tutti). Intanto il RUP può
  /// continuare: si riportano solo i campi compilati, senza toccare quello che ha scritto nel frattempo.
  Future<void> _compilaImporti({bool sostituisci = false}) async {
    final id = _selezionato;
    if (id == null || _legge) return;
    if (_modificato) await _salva(silenzioso: true);
    if (!mounted || id != _selezionato) return;
    final prima = {for (final k in _campiImporti) k: _dati[k]};
    setState(() => _legge = true);
    try {
      final r = await _api.compilaImporti(id, sostituisci: sostituisci);
      if (!mounted || id != _selezionato) return;
      final nuovo = r['proposta'] as Map<String, dynamic>;
      final aperteModifiche = _modificato;
      setState(() {
        for (final k in _campiImporti) {
          if (_dati[k] == prima[k] && nuovo[k] != prima[k]) _compila(k, nuovo[k]);
        }
        _p = {...?_p, for (final k in ['controllo_importi', 'avvisi', 'allegati']) k: nuovo[k]};
        final errori = (nuovo['errori'] as Map? ?? const {});
        for (final k in ['importo_base', 'oneri_sicurezza', 'sconto', 'manodopera', 'iva_percentuale', 'valore_complessivo']) {
          errori[k] == null ? _errori.remove(k) : _errori[k] = '${errori[k]}';
        }
        _modificato = aperteModifiche; // i campi compilati sono già salvati
      });
      mostraMessaggio(context, '${r['messaggio'] ?? ''}');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _legge = false);
    }
  }

  /// Bozza della motivazione dal preventivo: AURA la propone in una finestra, il RUP la corregge e la accetta.
  /// Quello che il RUP ha già scritto nella casella vale come appunti.
  Future<void> _proponiMotivazione() async {
    final id = _selezionato;
    if (id == null || _scrive) return;
    if (_modificato) await _salva(silenzioso: true);
    if (!mounted || id != _selezionato || _modificato) return; // non salvato: l'errore è già a schermo
    setState(() => _scrive = true);
    try {
      final r = await _api.proponiMotivazione(id, '${_dati['motivazione'] ?? ''}');
      if (!mounted || id != _selezionato) return;
      setState(() => _scrive = false);
      final testo = await showDialog<String>(
        context: context,
        builder: (_) => MotivazioneProposta(
          testo: '${r['testo'] ?? ''}',
          daCompletare: (r['da_completare'] as List? ?? const []).map((x) => '$x').toList(),
          file: (r['file'] as List? ?? const []).map((x) => '$x').toList(),
          massimo: (_rif?['max_motivazione'] as int?) ?? 1000,
          sostituisce: '${_dati['motivazione'] ?? ''}'.trim().isNotEmpty,
        ),
      );
      if (testo == null || !mounted || id != _selezionato) return;
      _controller('motivazione').text = testo;
      _cambia('motivazione', testo.trim().isEmpty ? null : testo);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted && _scrive) setState(() => _scrive = false);
    }
  }

  Future<void> _togliAllegato(Map<String, dynamic> a) async {
    final id = _selezionato;
    if (id == null || !await conferma(context, 'Togli l\'allegato', '${a['nome_file']}')) return;
    try {
      await _api.togliAllegato(id, '${a['id']}');
      await _apri(id);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// Il file nel browser o, con [scarica], scaricato: lo apre il programma associato (Acrobat o altro).
  Future<void> _apriAllegato(Map<String, dynamic> a, {bool scarica = false}) async {
    final id = _selezionato;
    if (id == null) return;
    await salvaFile(_api.api, _api.percorsoAllegato(id, '${a['id']}'), '${a['nome_file']}', query: scarica ? null : {'in_linea': '1'});
  }

  Future<void> _controlloImporti() async {
    final id = _selezionato;
    if (id == null) return;
    if (_modificato && _modificabile) await _salva(silenzioso: true);
    setState(() => _occupato = true);
    try {
      final c = await _api.controlloImporti(id);
      await _apri(id);
      if (mounted) mostraMessaggio(context, 'Controllo eseguito: importi ${_esito(c)}');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  // --- azioni dell'attivatore ------------------------------------------------------------------

  Future<void> _esegui(Future<Map<String, dynamic>> Function(String id) azione, {String? messaggio}) async {
    final id = _selezionato;
    if (id == null) return;
    setState(() => _occupato = true);
    try {
      final r = await azione(id);
      if (!mounted) return;
      final avvisi = (r['avvisi'] as List? ?? const []).map((x) => '$x').toList();
      if (r['stato'] != null) setState(() => _imposta(r));
      if (r['simili'] != null) setState(() => _simili = {'simili': r['simili']});
      if (messaggio != null || avvisi.isNotEmpty) {
        mostraMessaggio(context, [?messaggio, ...avvisi].join(' – '));
      }
      await _ricaricaElenco();
    } on ApiException catch (e) {
      if (!mounted) return;
      final errori = erroriDa(e.corpo);
      if (e.status == 422 && errori.isNotEmpty) {
        setState(() => _errori = {..._errori, ...errori});
        await mostraDaCompletare(context, e.messaggio, errori);
      } else {
        mostraErrore(context, e);
      }
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _salvaAttivatore({bool confermaTitolo = false}) => _esegui(
      (id) => _api.amministrativo(id, {
            'oggetto_esteso': _dati['oggetto_esteso'],
            if (confermaTitolo) 'conferma_titolo': true,
            'oggetto_compatto': _dati['oggetto_compatto'],
            'cpv': _dati['cpv'],
            'cpv_secondari': _dati['cpv_secondari'] ?? const [],
            'ccnl': _dati['ccnl'],
          }),
      messaggio: confermaTitolo ? 'Oggetto confermato' : 'Salvato');

  Future<void> _verificaTitolo() async {
    final id = _selezionato;
    if (id == null) return;
    try {
      final r = await _api.titoliSimili(id, '${_dati['oggetto_esteso'] ?? ''}');
      if (mounted) setState(() => _simili = r);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _assegna() async {
    final List<Map<String, dynamic>> colleghi;
    try {
      colleghi = await _api.assegnatari();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return;
    }
    if (!mounted) return;
    final scelto = await showDialog<String>(
      context: context,
      builder: (c) => SimpleDialog(title: const Text('Assegna a collega'), children: [
        for (final x in colleghi)
          SimpleDialogOption(
            onPressed: x['sigla'] == null ? null : () => Navigator.pop(c, '${x['id']}'),
            child: Text('${x['nome']}${x['sigla'] == null ? ' (senza sigla: la assegna l\'amministratore)' : ' – ${x['sigla']}'}'),
          ),
      ]),
    );
    if (scelto != null) await _esegui((id) => _api.assegna(id, scelto), messaggio: 'Assegnato');
  }

  Future<void> _respingi() async {
    final motivo = await showDialog<String>(context: context, builder: (_) => const _DialogoRespingi());
    if (motivo != null) await _esegui((id) => _api.respingi(id, motivo), messaggio: 'Respinto al RUP');
  }

  Future<void> _creaContratto() async {
    if (_modificato) await _salvaAttivatore();
    if (!mounted) return;
    Object? daCensire;
    await _esegui((id) async {
      final r = await _api.creaContratto(id);
      daCensire = r['operatore_da_censire'];
      final k = r['contratto'] as Map? ?? const {};
      return {...(r['proposta'] as Map<String, dynamic>? ?? const {}), 'avvisi': ['Contratto ${k['codice']} creato', ...?(r['avvisi'] as List?)]};
    });
    if (_selezionato != null) await _apri(_selezionato!);
    await _chiediOperatore(daCensire);
  }

  /// L'operatore scritto a mano non è in anagrafica (23/12/2026): si propone di aprire Contratti → Operatori per
  /// aggiungerlo o collegarlo. Chi non può modificare gli operatori vede solo l'avviso.
  Future<void> _chiediOperatore(Object? operatore) async {
    final apri = widget.apriOperatori;
    if (!mounted || apri == null || operatore is! Map) return;
    final si = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Operatore non censito'),
        content: SizedBox(width: 440, child: Text('«${operatore['denominazione']}» non è nell\'anagrafica degli operatori. '
            'Vuoi aprirla ora per aggiungerlo, o per collegare quello già presente con un altro nome?')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Più tardi')),
          FilledButton(key: const Key('apri-operatori'), onPressed: () => Navigator.pop(c, true), child: const Text('Apri l\'anagrafica')),
        ],
      ),
    );
    if (si == true && mounted) apri(Map<String, dynamic>.from(operatore));
  }

  /// Unità operativa dell'affidamento: si sceglie solo se il RUP ne ha più d'una (incarichi ad interim). Decide la carta
  /// intestata dei documenti.
  List<Widget> _unitaOperativa() {
    final unita = _lista('unita_operative');
    if (_modificabile && unita.length > 1) {
      return [_scelta('struttura_id', 'Unità operativa dell\'affidamento', [
        for (final u in unita) ('${u['id']}', '${u['nome']}${u['interim'] == true ? ' (ad interim)' : ''}'),
      ], larghezza: 740)]; // fmt: skip
    }
    final nome = _p?['struttura_nome'];
    return [if (nome != null) SizedBox(width: 740, child: _valore('Unità operativa', '$nome'))];
  }

  // --- costruzione della scheda --------------------------------------------------------------

  List<Map<String, dynamic>> _lista(String chiave) => (_rif?[chiave] as List? ?? const []).cast<Map<String, dynamic>>();

  Set<String> get _visibili {
    final natura = _dati['natura'];
    final n = _lista('nature').where((x) => x['codice'] == natura).firstOrNull;
    if (n != null) return {...(n['campi'] as List).cast<String>()};
    return {...(_lista('nature').isEmpty ? const <String>[] : const <String>[]), ..._comuni};
  }

  static const _comuni = {'categoria', 'natura', 'dec_nome', 'dec_email', 'dec_esterno', 'oggetto_rup', 'cup', 'motivazione',
      'finanziamento', 'opzione', 'data_completamento', 'data_opzione'}; // fmt: skip

  List<int> get _aliquote => (_rif?['iva_ammesse'] as List? ?? const [4, 5, 10, 22]).map((x) => (x as num).toInt()).toList();
  int? get _iva => (_dati['iva_percentuale'] as num?)?.toInt();

  Future<List<Map>> Function()? _proposteCpv(String Function() testo, {bool rapido = false}) {
    final id = _selezionato;
    if (id == null || _rif?['cpv_disponibile'] != true) return null;
    return () => _api.suggerisciCpv(id, testo: testo(), natura: _dati['natura'] as String?, rapido: rapido);
  }

  void _cambia(String campo, Object? valore) => setState(() {
        _dati[campo] = valore;
        _modificato = true;
        _errori.remove(campo);
      });

  TextEditingController _controller(String campo) =>
      _testi.putIfAbsent(campo, () => TextEditingController(text: _testoDi(campo)));

  Widget _testo(String campo, String etichetta,
      {bool numero = false, bool percento = false, int righe = 1, int righeMinime = 1, int? massimo, String? aiuto,
       String? errore, double larghezza = 360, bool abilitato = true, ValueChanged<String>? alCambio}) { // fmt: skip
    final e = errore == null ? _errori[campo] : errore.isEmpty ? null : errore; // '': l'errore è già accanto
    return SizedBox(
      width: larghezza,
      child: TextField(
        key: Key('campo-$campo'),
        controller: _controller(campo),
        enabled: _modificabile && abilitato,
        style: _modificabile ? null : TextStyle(color: Theme.of(context).colorScheme.onSurfaceVariant),
        maxLines: righe,
        minLines: righeMinime,
        maxLength: massimo,
        keyboardType: numero || percento ? const TextInputType.numberWithOptions(decimal: true) : null,
        decoration: InputDecoration(labelText: etichetta, helperText: aiuto, helperMaxLines: 2, errorText: e,
            border: const OutlineInputBorder(), isDense: true, alignLabelWithHint: righeMinime > 1,
            suffixText: numero ? '€' : percento ? '%' : null), // fmt: skip
        onChanged: (v) {
          if (numero || percento) {
            final n = numeroDaTesto(v);
            _cambia(campo, n == null || n.isNaN ? null : n);
          } else if (campo == 'cup') {
            _cambia(campo, [for (final x in v.split(RegExp(r'[,;\s]+'))) if (x.trim().isNotEmpty) x.trim().toUpperCase()]);
          } else {
            _cambia(campo, v.trim().isEmpty ? null : v);
          }
          alCambio?.call(v.trim());
        },
      ),
    );
  }

  /// Casella libera con i suggerimenti del server ([cerca], richiesti mentre si scrive e all'apertura):
  /// scegliendone uno [scegli] compila anche gli altri campi.
  Widget _suggerita(String campo, String etichetta, {
    required Future<List<Map<String, dynamic>>> Function(String testo) cerca,
    required String Function(Map<String, dynamic>) testoDi,
    required String Function(Map<String, dynamic>) sottotitolo,
    required ValueChanged<Map<String, dynamic>> scegli,
    ValueChanged<String>? alCambio,
    String? aiuto,
    String? errore,
    double larghezza = 360,
  }) {
    if (!_modificabile) return _testo(campo, etichetta, larghezza: larghezza);
    final fuoco = _fuochi.putIfAbsent(campo, FocusNode.new);
    return SizedBox(
      width: larghezza,
      child: RawAutocomplete<Map<String, dynamic>>(
        key: ValueKey('suggerimenti-$campo-${_dati['categoria']}-$_selezionato'), // con un'altra categoria si ricomincia
        textEditingController: _controller(campo),
        focusNode: fuoco,
        displayStringForOption: testoDi,
        optionsBuilder: (v) async {
          await Future<void>.delayed(const Duration(milliseconds: 250)); // non a ogni lettera
          if (!mounted || _testi[campo]?.text != v.text) return const [];
          try {
            final l = await cerca(v.text.trim());
            return l.where((x) => testoDi(x) != v.text);
          } catch (_) {
            return const []; // è solo un aiuto: la casella resta libera
          }
        },
        onSelected: scegli,
        fieldViewBuilder: (context, controller, focusNode, invia) => TextField(
          key: Key('campo-$campo'),
          controller: controller,
          focusNode: focusNode,
          decoration: InputDecoration(labelText: etichetta, errorText: errore ?? _errori[campo], border: const OutlineInputBorder(),
              isDense: true, suffixIcon: const Icon(Icons.arrow_drop_down), helperText: aiuto), // fmt: skip
          onChanged: (v) {
            _cambia(campo, v.trim().isEmpty ? null : v);
            alCambio?.call(v.trim());
          },
          onSubmitted: (_) => invia(),
        ),
        optionsViewBuilder: (context, scegliVoce, opzioni) => Align(
          alignment: Alignment.topLeft,
          child: Material(
            elevation: 4,
            child: ConstrainedBox(
              constraints: BoxConstraints(maxHeight: 300, maxWidth: larghezza < 360 ? 360 : larghezza),
              child: ListView(padding: EdgeInsets.zero, shrinkWrap: true, children: [
                for (final p in opzioni)
                  ListTile(
                    key: Key('suggerito-$campo-${testoDi(p)}'),
                    dense: true,
                    title: Text(testoDi(p)),
                    subtitle: Text(sottotitolo(p)),
                    onTap: () => scegliVoce(p),
                  ),
              ]),
            ),
          ),
        ),
      ),
    );
  }

  /// Scrive [valore] nel campo e nella sua casella.
  void _compila(String campo, Object? valore) {
    _cambia(campo, valore);
    final t = _testi[campo];
    final testo = _testoDi(campo);
    if (t != null && t.text != testo) t.text = testo;
  }

  bool _vuoto(String campo) => '${_dati[campo] ?? ''}'.trim().isEmpty;

  /// DL, DEC e CSE: suggerimenti da Operatori (prima chi ha l'incarico in corso) e dai RUP; il nome porta
  /// l'e-mail e «dipendente o esterno», l'e-mail porta il nome.
  void _scegliPersona(String p, Map<String, dynamic> x) {
    _compila('${p}_nome', x['nome']);
    _compila('${p}_email', x['email']); // vuota se non è nota: quella di prima era di un altro
    _cambia('${p}_esterno', x['esterno']);
  }

  /// DEC e DL sono obbligatori: in rosso finché mancano, anche se si svuota la casella.
  Widget _persona(String p, String etichetta, String ruolo, {String? obbligatorio}) => _suggerita('${p}_nome', etichetta,
        errore: obbligatorio != null && _vuoto('${p}_nome') ? obbligatorio : null,
        cerca: (t) => _api.persone(ruolo, q: t),
        testoDi: (x) => '${x['nome']}',
        sottotitolo: _sottotitoloPersona,
        scegli: (x) => _scegliPersona(p, x),
        aiuto: 'Scrivi o scegli dall\'anagrafica',
      );

  String _sottotitoloPersona(Map<String, dynamic> x) => [
        ...(x['ruoli'] as List? ?? const []),
        if ((x['contratti'] as List? ?? const []).isNotEmpty) 'incarico ${(x['contratti'] as List).join(', ')}',
        if (x['fonte'] == 'dipendente') 'Dipendente' else if ((x['ruoli'] as List? ?? const []).isEmpty)
          x['fonte'] == 'professionista' ? 'Professionista' : 'Operatore economico',
        if (x['email'] != null) '${x['email']}',
      ].join(' · '); // fmt: skip

  Widget _emailPersona(String p, String etichetta, String ruolo) => _testo('${p}_email', etichetta, alCambio: (v) async {
        if (!RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]{2,}$').hasMatch(v) || !_vuoto('${p}_nome')) return;
        await _recupera('${p}_email', v, () => _api.persone(ruolo, email: v), (x) {
          _compila('${p}_nome', x['nome']);
          _cambia('${p}_esterno', x['esterno']);
        });
      });

  void _scegliOperatore(Map<String, dynamic> x) {
    _compila('operatore_nome', x['denominazione']);
    _compila('operatore_piva', x['partita_iva']);
    _compila('operatore_cf', x['codice_fiscale']);
    _cambia('operatore_id', x['id']);
  }

  Widget _operatore() => _suggerita('operatore_nome', 'Operatore economico (ragione sociale)',
        cerca: (t) => _api.operatori(t, categoria: _dati['categoria'] as String?),
        testoDi: (x) => '${x['denominazione']}',
        sottotitolo: (x) => [
          if (x['partita_iva'] != null) 'P.IVA ${x['partita_iva']}',
          if (x['localita'] != null) '${x['localita']}',
          if ((x['contratti_categoria'] as num? ?? 0) > 0) 'contratti ${_dati['categoria']}: ${x['contratti_categoria']}',
        ].join(' · '), // fmt: skip
        scegli: _scegliOperatore,
        alCambio: (_) => _cambia('operatore_id', null), // scritto a mano: non è più quello scelto
        aiuto: _dati['categoria'] == null ? 'Scrivi o scegli dall\'anagrafica' : 'Prima chi ha già contratti della categoria ${_dati['categoria']}',
      );

  /// Partita IVA e codice fiscale: completi, portano gli altri dati dell'operatore.
  Widget _codiceOperatore(String campo, String etichetta, double larghezza) => _testo(campo, etichetta, larghezza: larghezza,
      alCambio: (v) async {
        _cambia('operatore_id', null);
        final codice = v.replaceAll(RegExp(r'\s'), '').toUpperCase();
        if (!RegExp(r'^((IT)?\d{11}|[A-Z0-9]{16})$').hasMatch(codice)) return;
        await _recupera(campo, v, () => _api.operatori(codice, esatto: true), _scegliOperatore);
      });

  /// Cerca un solo risultato e lo usa, se intanto il campo non è cambiato.
  Future<void> _recupera(String campo, String valore, Future<List<Map<String, dynamic>>> Function() cerca,
      ValueChanged<Map<String, dynamic>> usa) async {
    final aperto = _selezionato;
    try {
      final l = await cerca();
      if (!mounted || aperto != _selezionato || l.length != 1 || _testi[campo]?.text.trim() != valore) return;
      usa(l.single);
    } catch (_) {} // è solo un aiuto
  }

  /// Pulsante che conferma un dato (23/12/2026): finché non si preme è solo contornato e senza spunta, perché azzurro
  /// e con la spunta sembrava già confermato; dopo diventa pieno, con la spunta e il testo [fatto].
  Widget _pulsanteConferma(String chiave, {required bool confermato, required String daFare, required String fatto,
      required VoidCallback? onPressed}) => confermato // fmt: skip
      ? FilledButton.tonalIcon(key: Key(chiave), onPressed: onPressed == null ? null : () {},
          icon: const Icon(Icons.check), label: Text(fatto)) // fmt: skip
      : OutlinedButton(key: Key(chiave), onPressed: onPressed, child: Text(daFare));

  Widget _siNo(String campo, String etichetta) => _riga(etichetta, campo, SegmentedButton<bool>(
        key: Key('scelta-$campo'),
        emptySelectionAllowed: true,
        segments: const [ButtonSegment(value: true, label: Text('Sì')), ButtonSegment(value: false, label: Text('No'))],
        selected: {if (_dati[campo] is bool) _dati[campo] as bool},
        onSelectionChanged: _modificabile ? (s) => _cambia(campo, s.isEmpty ? null : s.first) : null,
      ));

  /// Dipendente o professionista esterno: cambia la dichiarazione di conflitto di interessi (21/12/2026).
  Widget _dipendenteOEsterno(String campo, String etichetta) => _riga(etichetta, campo, SegmentedButton<bool>(
        key: Key('scelta-$campo'),
        emptySelectionAllowed: true,
        segments: const [ButtonSegment(value: false, label: Text('Dipendente')),
            ButtonSegment(value: true, label: Text('Professionista esterno'))], // fmt: skip
        selected: {if (_dati[campo] is bool) _dati[campo] as bool},
        onSelectionChanged: _modificabile ? (s) => _cambia(campo, s.isEmpty ? null : s.first) : null,
      ));

  Widget _riga(String etichetta, String campo, Widget controllo, {double larghezza = 220}) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: Wrap(crossAxisAlignment: WrapCrossAlignment.center, spacing: 12, runSpacing: 4, children: [
          SizedBox(width: larghezza, child: Text(etichetta)),
          controllo,
          if (_errori[campo] != null)
            Text(_errori[campo]!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        ]),
      );

  Widget _scelta(String campo, String etichetta, List<(String, String)> voci, {ValueChanged<String?>? onChanged,
      double larghezza = 360}) => SizedBox( // fmt: skip
        width: larghezza,
        child: DropdownButtonFormField<String>(
          key: Key('scelta-$campo'),
          initialValue: voci.any((v) => v.$1 == _dati[campo]) ? _dati[campo] as String : null,
          isExpanded: true,
          decoration: InputDecoration(labelText: etichetta, errorText: _errori[campo], border: const OutlineInputBorder(), isDense: true),
          items: [for (final (v, e) in voci) DropdownMenuItem(value: v, child: Text(e, overflow: TextOverflow.ellipsis))],
          onChanged: _modificabile ? (onChanged ?? (v) => _cambia(campo, v)) : null,
        ),
      );

  /// Giorno, mese e anno da tre caselle a discesa (22/12/2026).
  Widget _data(String campo, String etichetta) => _riga(etichetta, campo, DataATendine(
        key: ValueKey('data-$campo-$_selezionato'),
        nome: campo,
        valore: DateTime.tryParse('${_dati[campo] ?? ''}'),
        onChanged: _modificabile ? (d) => _cambia(campo, d == null ? null : isoData(d)) : null,
      ), larghezza: 330);

  void _cambiaCategoria(String? cat) {
    final nature = (_lista('categorie').where((c) => c['codice'] == cat).firstOrNull?['nature'] as List? ?? const []).cast<String>();
    _cambia('categoria', cat);
    if (!nature.contains(_dati['natura']) || nature.length == 1) _cambia('natura', nature.length == 1 ? nature.first : null);
  }

  Future<void> _scegliSoa() async {
    final scelte = {...(_dati['soa_categorie'] as List? ?? const []).map((x) => '$x')};
    final frequenti = (_rif?['soa_frequenti'] as List? ?? const []).cast<String>();
    final tutte = _lista('soa');
    String nome(String c) => '${tutte.where((x) => x['codice'] == c).firstOrNull?['nome'] ?? ''}';
    final esito = await showDialog<Set<String>>(
      context: context,
      builder: (c) => StatefulBuilder(builder: (c, aggiorna) {
        Widget voce(String codice) => CheckboxListTile(
              dense: true,
              value: scelte.contains(codice),
              title: Text('$codice – ${nome(codice)}'),
              onChanged: (v) => aggiorna(() => v == true ? scelte.add(codice) : scelte.remove(codice)),
            );
        return AlertDialog(
          title: const Text('Categorie OG/OS (una o più)'),
          content: SizedBox(
            width: 600,
            height: 480,
            child: ListView(children: [
              const Padding(padding: EdgeInsets.all(8), child: Text('Le più frequenti')),
              for (final f in frequenti) voce(f),
              const Divider(),
              const Padding(padding: EdgeInsets.all(8), child: Text('Elenco completo')),
              for (final x in tutte) voce('${x['codice']}'),
            ]),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c), child: const Text('Annulla')),
            FilledButton(onPressed: () => Navigator.pop(c, scelte), child: const Text('Conferma')),
          ],
        );
      }),
    );
    if (esito != null) _cambia('soa_categorie', esito.toList());
  }

  Widget _valore(String etichetta, String valore, {bool errore = false}) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: Row(children: [
          SizedBox(width: 220, child: Text(etichetta)),
          Text(valore, style: TextStyle(fontWeight: FontWeight.w600, color: errore ? Theme.of(context).colorScheme.error : null)),
        ]),
      );

  Widget _euroOPercentuale(String prefisso, String etichetta) {
    final tipo = tipoValore(_dati, prefisso);
    final campoEuro = prefisso == 'oneri_sicurezza' ? prefisso : '${prefisso}_euro';
    // scrivendo il valore si fissa anche il tipo mostrato
    void fissa(String _) {
      if (_dati['${prefisso}_tipo'] != tipo) _cambia('${prefisso}_tipo', tipo);
      if (_errori.containsKey(prefisso)) setState(() => _errori.remove(prefisso));
    }

    return _riga(etichetta, prefisso, Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
      SegmentedButton<String>(
        key: Key('tipo-$prefisso'),
        segments: [
          const ButtonSegment(value: 'euro', label: Text('€')),
          const ButtonSegment(value: 'percentuale', label: Text('%')),
          if (prefisso == 'sconto') const ButtonSegment(value: 'offerta_pu', label: Text('Offerta a PU')),
        ],
        selected: {tipo},
        onSelectionChanged: _modificabile ? (s) => _cambia('${prefisso}_tipo', s.first) : null,
      ),
      if (tipo == 'offerta_pu')
        _testo('importo_offerto', 'Importo totale offerto', numero: true, larghezza: 260, alCambio: fissa, errore: '',
            aiuto: !_visibili.contains('oneri_sicurezza')
                ? 'IVA esclusa'
                : _dati['oneri_inclusi'] == true
                    ? 'Oneri inclusi, come la base d\'asta; IVA esclusa'
                    : 'Oneri esclusi, come la base d\'asta; IVA esclusa')
      else if (tipo == 'euro')
        _testo(campoEuro, 'Euro', numero: true, larghezza: 180, alCambio: fissa, errore: '')
      else
        _testo('${prefisso}_percentuale', 'Percentuale', percento: true, larghezza: 180, alCambio: fissa),
    ]));
  }

  Widget _schedaRup() {
    final vis = _visibili;
    final natura = _dati['natura'] as String?;
    final lavori = natura == 'lavori';
    final cat = _dati['categoria'] as String?;
    final natureCat = (_lista('categorie').where((c) => c['codice'] == cat).firstOrNull?['nature'] as List? ?? const []).cast<String>();
    final calcolati = calcolaImporti(_dati, oneri: vis.contains('oneri_sicurezza'), manodopera: vis.contains('manodopera_euro'));
    final soglia = (_rif?['soglia'] as num? ?? 150000).toDouble();
    final sopraSoglia = (calcolati['valore_complessivo'] ?? 0) >= soglia;
    final sicurezza = [for (final o in _lista('sicurezza')) if (natura == null || (o['nature'] as List).contains(natura)) o];
    final avvisoSicurezza = sicurezza.where((o) => o['codice'] == _dati['sicurezza']).firstOrNull?['avviso'];
    final allegati = (_p?['allegati'] as List? ?? const []).cast<Map<String, dynamic>>();
    final controllo = _p?['controllo_importi'] as Map<String, dynamic>?;
    final nomeOe = '${_dati['operatore_nome'] ?? '…'}';
    final spazio = const SizedBox(height: 8, width: 8);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Sezione(titolo: 'Prestazione e persone', child: Wrap(spacing: 12, runSpacing: 12, children: [
        ..._unitaOperativa(),
        _scelta('categoria', 'Categoria', [for (final c in _lista('categorie')) ('${c['codice']}', '${c['codice']} – ${c['nome']}')],
            onChanged: _cambiaCategoria),
        if (cat == 'F')
          _riga('Fornitura con posa?', 'natura', SegmentedButton<String>(
            key: const Key('scelta-posa'),
            emptySelectionAllowed: true,
            segments: const [ButtonSegment(value: 'fornitura_posa', label: Text('Sì, con posa')),
                ButtonSegment(value: 'fornitura', label: Text('No, mera fornitura'))], // fmt: skip
            selected: {?natura},
            onSelectionChanged: _modificabile ? (s) => _cambia('natura', s.isEmpty ? null : s.first) : null,
          ))
        else if (natureCat.length > 1)
          _scelta('natura', 'Natura della prestazione', [for (final n in natureCat) (n, etichetteNature[n] ?? n)])
        else if (natura != null)
          _valore('Natura', etichetteNature[natura] ?? natura),
        if (lavori)
          _persona('dec', 'DL – direttore dei lavori (obbligatorio)', 'dl', obbligatorio: 'Indica il DL: è obbligatorio')
        else
          _persona('dec', 'DEC – direttore dell\'esecuzione (obbligatorio)', 'dec', obbligatorio: 'Indica il DEC: è obbligatorio'),
        _emailPersona('dec', lavori ? 'E-mail del DL' : 'E-mail del DEC', lavori ? 'dl' : 'dec'),
        _dipendenteOEsterno('dec_esterno', lavori ? 'Il DL è' : 'Il DEC è'),
      ])),
      Sezione(
        titolo: 'Preventivi',
        azioni: [
          if (_modificabile) ...[
            TextButton.icon(key: const Key('allega-preventivo'), onPressed: _legge ? null : () => _allega('preventivo'), icon: const Icon(Icons.attach_file), label: const Text('Allega il preventivo')),
            TextButton.icon(onPressed: () => _allega('altro_preventivo'), icon: const Icon(Icons.post_add), label: const Text('Altri preventivi')),
          ],
        ],
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          _siNo('piu_preventivi', 'Sono stati richiesti più preventivi?'),
          if (_dati['piu_preventivi'] == true) _testo('numero_preventivi', 'Quanti', larghezza: 120),
          if (_errori['allegati'] != null) Text(_errori['allegati']!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          for (final a in allegati)
            ListTile(
              dense: true,
              leading: Icon(a['mime'] == 'application/pdf' ? Icons.picture_as_pdf_outlined : Icons.image_outlined),
              title: Text('${a['nome_file']}'),
              subtitle: Text('${a['tipo_nome'] ?? a['tipo']}${a['spostato_in'] != null ? ' – nella cartella del contratto' : ''}'
                  '${a['testo_estratto'] == true ? '' : ' – testo non leggibile (scansione): controllare a mano'}'),
              onTap: () => _apriAllegato(a),
              trailing: Row(mainAxisSize: MainAxisSize.min, children: [
                IconButton(key: Key('apri-allegato-${a['id']}'), icon: const Icon(Icons.open_in_new), tooltip: 'Apri in una nuova scheda',
                    onPressed: () => _apriAllegato(a)),
                IconButton(key: Key('scarica-allegato-${a['id']}'), icon: const Icon(Icons.download),
                    tooltip: 'Scarica per aprirlo con il programma del computer (es. Acrobat)',
                    onPressed: () => _apriAllegato(a, scarica: true)),
                if (_modificabile)
                  IconButton(icon: const Icon(Icons.delete_outline), tooltip: 'Togli', onPressed: () => _togliAllegato(a)),
              ]), // fmt: skip
            ),
          if (_legge)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 8),
              child: Row(children: [
                SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)),
                SizedBox(width: 10),
                Flexible(child: Text('AURA sta leggendo il preventivo e compila gli importi: intanto puoi continuare')),
              ]),
            ),
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(child: _esitoControllo(allegati.isEmpty ? null : controllo)),
            if (_modificabile)
              TextButton.icon(
                key: const Key('compila-importi'),
                onPressed: _occupato || _legge || allegati.isEmpty
                    ? null
                    : () async {
                        if (await conferma(context, 'Compila gli importi dal preventivo',
                            'AURA rilegge il preventivo e sostituisce gli importi già scritti con quelli che trova.')) {
                          await _compilaImporti(sostituisci: true);
                        }
                      },
                icon: const Icon(Icons.auto_awesome),
                label: const Text('Compila gli importi dal preventivo'),
              ),
            TextButton.icon(
              key: const Key('controllo-importi'),
              onPressed: _occupato || _legge || allegati.isEmpty ? null : _controlloImporti,
              icon: const Icon(Icons.fact_check_outlined),
              label: const Text('Controlla gli importi con AURA'),
            ),
          ]),
        ]),
      ),
      if (lavori)
        Sezione(titolo: 'Dati dei lavori', child: Wrap(spacing: 12, runSpacing: 12, children: [
        if (vis.contains('cse_nome')) ...[
          _persona('cse', 'CSE – coordinatore per la sicurezza', 'cse'),
          _emailPersona('cse', 'E-mail del CSE', 'cse'),
          _dipendenteOEsterno('cse_esterno', 'Il CSE è'),
        ],
        if (vis.contains('soa_categorie'))
          _riga('Categorie OG/OS', 'soa_categorie', OutlinedButton.icon(
            key: const Key('scelta-soa'),
            onPressed: _modificabile ? _scegliSoa : null,
            icon: const Icon(Icons.checklist),
            label: Text((_dati['soa_categorie'] as List? ?? const []).isEmpty ? 'Scegli' : (_dati['soa_categorie'] as List).join(', ')),
          )),
        if (vis.contains('tipo_intervento'))
          _scelta('tipo_intervento', 'Tipo di intervento', [for (final t in _lista('tipi_intervento')) ('${t['codice']}', '${t['nome']}')]),
      ])),
      Sezione(titolo: 'Oggetto e motivazione', child: Wrap(spacing: 12, runSpacing: 12, children: [
        _testo('oggetto_rup', 'Oggetto completo', righeMinime: 4, righe: 12, larghezza: 740,
            massimo: (_rif?['max_oggetto_rup'] as int?) ?? 2000,
            aiuto: 'Scrivi l\'oggetto intero, come deve comparire negli atti: l\'ufficio amministrativo lo rivede e ne ricava '
                'quello compatto della cartella'),
        SizedBox(width: 740, child: CampoCpv(
          key: const Key('cpv-rup'),
          valore: _dati['cpv_rup'] as String?,
          natura: natura,
          abilitato: _modificabile,
          etichetta: 'CPV proposto dal RUP (obbligatorio)',
          aiuto: 'L\'ufficio amministrativo lo conferma o lo cambia',
          errore: _errori['cpv_rup'] ?? (_modificabile && _vuoto('cpv_rup') ? 'Scegli il codice CPV: è obbligatorio' : null),
          onChanged: (v) => _cambia('cpv_rup', v),
          suggerimenti: _proposteCpv(() => '${_dati['oggetto_rup'] ?? ''}\n${_dati['motivazione'] ?? ''}'.trim()),
          rapidi: _proposteCpv(() => '${_dati['oggetto_rup'] ?? ''}\n${_dati['motivazione'] ?? ''}'.trim(), rapido: true),
        )),
        _testo('cup', 'CUP (se c\'è; più d\'uno separati da virgole)', larghezza: 740),
        _testo('motivazione', 'Motivazione', righeMinime: 4, righe: 8,
            aiuto: 'Perché è necessario affidare (e il criterio di scelta del preventivo, se non è solo il prezzo)', massimo: (_rif?['max_motivazione'] as int?) ?? 1000, larghezza: 740), // fmt: skip
        if (_modificabile)
          SizedBox(width: 740, child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            TextButton.icon(
              key: const Key('proponi-motivazione'),
              onPressed: _occupato || _scrive || _legge || allegati.isEmpty ? null : _proponiMotivazione,
              icon: _scrive
                  ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.auto_awesome),
              label: Text(_scrive ? 'AURA sta scrivendo la bozza' : 'Proponi la motivazione dal preventivo'),
            ),
            const SizedBox(width: 8),
            Expanded(child: Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(allegati.isEmpty
                  ? 'Allega prima il preventivo'
                  : 'Se scrivi due appunti sul perché serve, AURA parte da quelli', style: Theme.of(context).textTheme.bodySmall),
            )),
          ])),
        _riga('Finanziamento', 'finanziamento', SegmentedButton<String>(
          key: const Key('scelta-finanziamento'),
          segments: [for (final f in _lista('finanziamenti')) ButtonSegment(value: '${f['codice']}', label: Text('${f['nome']}'))],
          selected: {'${_dati['finanziamento'] ?? _rif?['finanziamento_predefinito'] ?? 'aziendale'}'},
          onSelectionChanged: _modificabile ? (s) => _cambia('finanziamento', s.first) : null,
        )),
      ])),
      Sezione(titolo: 'Opzioni e date', child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        _siNo('opzione', 'Sono previste opzioni?'),
        const Text('Le opzioni sono parti dell\'affidamento attivate in seguito su richiesta: un importo che si può usare '
            'dopo, entro le soglie.', style: TextStyle(fontSize: 12)), // fmt: skip
        _data('data_completamento', 'Data entro cui eseguire le prestazioni${_dati['opzione'] == true ? ' (opzioni escluse)' : ''}'),
        if (_dati['opzione'] == true) ...[
          _data('data_opzione', 'Scadenza con le opzioni (durata totale)'),
          const Text('È successiva alla data per eseguire le prestazioni e corrisponde alla durata totale. Se le opzioni si '
              'attivano troppo tardi si fa una proroga.', style: TextStyle(fontSize: 12)), // fmt: skip
        ],
      ])),
      if (natura != null)
        Sezione(titolo: 'Sicurezza', child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          _scelta('sicurezza', 'Documento sulla sicurezza', [for (final o in sicurezza) ('${o['codice']}', '${o['nome']}')],
              larghezza: 740),
          if (avvisoSicurezza != null)
            Padding(padding: const EdgeInsets.only(top: 6), child: Row(children: [
              const Icon(Icons.info_outline, size: 18), spazio, Expanded(child: Text('$avvisoSicurezza')),
            ])), // fmt: skip
        ])),
      if (natura != null)
        Sezione(titolo: 'Importi', child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Wrap(spacing: 12, runSpacing: 12, children: [
            _testo('importo_base', 'Importo a base d\'asta', numero: true,
                aiuto: natura == 'servizi_intellettuali' ? 'Coincide con la parcella lorda da DM' : 'Al lordo dello sconto'),
            if (vis.contains('oneri_sicurezza'))
              SegmentedButton<bool>(
                key: const Key('scelta-oneri_inclusi'),
                segments: const [ButtonSegment(value: false, label: Text('Oneri esclusi')),
                    ButtonSegment(value: true, label: Text('Oneri inclusi'))], // fmt: skip
                selected: {_dati['oneri_inclusi'] == true},
                onSelectionChanged: _modificabile ? (s) => _cambia('oneri_inclusi', s.first) : null,
              ),
            if (_dati['opzione'] == true) _testo('importo_opzioni', 'Importo delle opzioni', numero: true),
          ]),
          if (vis.contains('oneri_sicurezza')) ...[
            _euroOPercentuale('oneri_sicurezza', 'Oneri della sicurezza (non ribassabili)'),
            _valore('Oneri della sicurezza', '${euro(calcolati['oneri_euro'])} '
                '(${(calcolati['oneri_percentuale'] ?? 0).toStringAsFixed(2)}% dell\'importo ribassabile, '
                '${_dati['oneri_inclusi'] == true ? 'a scorporo' : 'in aggiunta'})'),
            if (_dati['oneri_inclusi'] == true)
              _valore('Importo ribassabile (senza oneri)', euro(calcolati['base_ribassabile'])),
          ],
          _valore('Valore complessivo stimato', '${euro(calcolati['valore_complessivo'])}'
              '${sopraSoglia ? ' – oltre la soglia di ${euro(soglia)}' : ''}', errore: sopraSoglia || _errori['valore_complessivo'] != null),
          _euroOPercentuale('sconto', 'Sconto proposto (da riconfermare o migliorare dall\'operatore sulla piattaforma)'),
          _valore('Sconto', '${euro(calcolati['sconto_euro'])} (${(calcolati['sconto_percentuale'] ?? 0).toStringAsFixed(2)}%)'),
          _valore('Importo contrattuale (scontato, oneri compresi, senza opzioni)', euro(calcolati['importo_contrattuale'])),
          if (vis.contains('manodopera_euro')) ...[
            _euroOPercentuale('manodopera', 'Costo della manodopera'),
            _valore('Manodopera', '${euro(calcolati['manodopera_euro'])} '
                '(${(calcolati['manodopera_percentuale'] ?? 0).toStringAsFixed(2)}% di base + oneri)'),
          ],
          Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: SizedBox(width: 180, child: DropdownButtonFormField<int>(
            key: ValueKey('iva-${_dati['iva_percentuale']}'),
            initialValue: _aliquote.contains(_iva) ? _iva : null,
            decoration: InputDecoration(labelText: 'IVA', errorText: _errori['iva_percentuale'],
                border: const OutlineInputBorder(), isDense: true),
            items: [for (final a in _aliquote) DropdownMenuItem(value: a, child: Text('$a%'))],
            onChanged: _modificabile ? (v) => _cambia('iva_percentuale', v) : null,
          ))), // fmt: skip
          const Text('Gli importi devono essere coerenti con il preventivo: se non lo sono la procedura segue gli importi del '
              'modulo e il preventivo va a protocollo così com\'è.', style: TextStyle(fontSize: 12)), // fmt: skip
        ])),
      Sezione(titolo: 'Operatore economico e dichiarazioni', child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Wrap(spacing: 12, runSpacing: 12, children: [
          _operatore(),
          _codiceOperatore('operatore_piva', 'Partita IVA (facoltativa)', 200),
          _codiceOperatore('operatore_cf', 'Codice fiscale (facoltativo)', 220),
        ]),
        CheckboxListTile(
          key: const Key('dichiara_esperienze'),
          value: _dati['dichiara_esperienze'] == true,
          onChanged: _modificabile ? (v) => _cambia('dichiara_esperienze', v == true ? true : null) : null,
          title: Text('L\'operatore economico $nomeOe è in possesso di documentate esperienze pregresse idonee '
              'all\'esecuzione delle prestazioni contrattuali.'),
          subtitle: _errori['dichiara_esperienze'] == null ? null : Text(_errori['dichiara_esperienze']!,
              style: TextStyle(color: Theme.of(context).colorScheme.error)), // fmt: skip
        ),
        CheckboxListTile(
          key: const Key('dichiara_congruita'),
          value: _dati['dichiara_congruita'] == true,
          onChanged: _modificabile ? (v) => _cambia('dichiara_congruita', v == true ? true : null) : null,
          title: Text('Il preventivo dell\'operatore economico $nomeOe per l\'importo di ${euro(calcolati['importo_contrattuale'])} '
              '(al netto dello sconto, oneri della sicurezza compresi, opzioni escluse) '
              'è stato valutato e ritenuto congruo in relazione alle prestazioni da eseguire e al valore di mercato '
              'desunto da attività similari.'), // fmt: skip
          subtitle: _errori['dichiara_congruita'] == null ? null : Text(_errori['dichiara_congruita']!,
              style: TextStyle(color: Theme.of(context).colorScheme.error)), // fmt: skip
        ),
        _testo('note_rup', 'Note per l\'ufficio (facoltative)', righe: 3, larghezza: 740),
      ])),
    ]);
  }

  String _esito(Map<String, dynamic> c) => c['coerente'] == true ? 'coerenti con il preventivo'
      : c['coerente'] == false ? 'da verificare' : 'non verificabili'; // fmt: skip

  /// L'esito del controllo degli importi: giudizio, che cosa non torna o manca, importi individuati nel preventivo.
  Widget _esitoControllo(Map<String, dynamic>? c) {
    if (c == null) return const Text('Controllo degli importi: allega il preventivo');
    final colori = Theme.of(context).colorScheme;
    final messaggi = (c['messaggi'] as List? ?? const []);
    final individuati = (c['individuati'] as List? ?? const []).cast<Map<String, dynamic>>();
    final il = DateTime.tryParse('${c['eseguito_il'] ?? ''}');
    String due(int n) => '$n'.padLeft(2, '0');
    return Column(key: const Key('esito-controllo'), crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [
        Icon(c['coerente'] == true ? Icons.check_circle_outline : c['coerente'] == false ? Icons.error_outline : Icons.help_outline,
            size: 18, color: c['coerente'] == false ? colori.error : null), // fmt: skip
        const SizedBox(width: 6),
        Flexible(child: Text('Importi ${_esito(c)}${il == null ? '' : ' (controllo del ${due(il.day)}/${due(il.month)}, '
            'ore ${due(il.hour)}:${due(il.minute)})'}', style: const TextStyle(fontWeight: FontWeight.w600))), // fmt: skip
      ]),
      for (final m in messaggi) Padding(padding: const EdgeInsets.only(left: 24, top: 2), child: Text('$m')),
      if (individuati.isNotEmpty)
        Padding(
          padding: const EdgeInsets.only(left: 24, top: 4),
          child: Text('Importi individuati nel preventivo${c['metodo'] == 'modello' ? ' (letti da AURA)' : ''}: '
              '${[for (final x in individuati) '${x['etichetta'] == null ? '' : '${x['etichetta']} '}${euro(x['valore'])}'].join(' · ')}'),
        ), // fmt: skip
    ]);
  }

  Widget _schedaAttivatore() {
    final stato = _p?['stato'];
    final gestibile = stato == 'inviata' || stato == 'presa_in_carico';
    final id = _selezionato!;
    final simili = (_simili?['simili'] as List? ?? const []).cast<Map<String, dynamic>>();
    final abilitato = gestibile && !widget.solaLettura;
    final titolo = _testi.putIfAbsent('oggetto_esteso', () => TextEditingController(text: '${_dati['oggetto_esteso'] ?? ''}'));
    final compatto = _testi.putIfAbsent('oggetto_compatto', () => TextEditingController(text: '${_dati['oggetto_compatto'] ?? ''}'));
    final suggerisci = _proposteCpv(() => titolo.text), rapidi = _proposteCpv(() => titolo.text, rapido: true);
    final cpvRup = _dati['cpv_rup'] as String?;
    // cambiando l'oggetto la conferma non vale più (come sul server)
    final oggettoConfermato = _p?['oggetto_confermato'] == true && _dati['oggetto_esteso'] == _p?['oggetto_esteso'];
    return Sezione(
      titolo: 'Attivazione (ufficio amministrativo)',
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(stato == 'presa_in_carico' ? 'Assegnato a ${_p?['assegnatario_nome'] ?? '—'} (preso da ${_p?['presa_da_nome'] ?? '—'})'
            : 'Inviato da ${_p?['rup_nome'] ?? _p?['rup_email'] ?? '—'}'), // fmt: skip
        const SizedBox(height: 8),
        TextField(
          key: const Key('campo-oggetto_esteso'),
          controller: titolo,
          enabled: abilitato,
          maxLines: 8,
          minLines: 2,
          decoration: InputDecoration(
            labelText: 'Oggetto completo${oggettoConfermato ? ' – confermato' : ' (scritto dal RUP: rivedilo e confermalo)'}',
            errorText: _errori['oggetto_esteso'],
            border: const OutlineInputBorder(),
          ),
          onChanged: (v) {
            // il compatto proposto da AURA segue l'oggetto finché non lo si scrive a mano
            final segue = compatto.text.isEmpty || compatto.text == proponiCompatto('${_dati['oggetto_esteso'] ?? ''}');
            _cambia('oggetto_esteso', v);
            if (segue) _compila('oggetto_compatto', proponiCompatto(v));
          },
        ),
        const SizedBox(height: 12),
        Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          SizedBox(
            width: 420,
            child: TextField(
              key: const Key('campo-oggetto_compatto'),
              controller: compatto,
              enabled: abilitato,
              maxLength: (_rif?['max_oggetto_compatto'] as int?) ?? 25,
              decoration: InputDecoration(
                labelText: 'Oggetto compatto (nome della cartella)',
                helperText: 'Proposto da AURA: lettere, cifre e «_», senza spazi né accenti',
                errorText: compatto.text.isNotEmpty && !RegExp(r'^(?=.*[A-Za-z0-9])[A-Za-z0-9_]+$').hasMatch(compatto.text)
                    ? 'Solo lettere, cifre e «_», senza spazi né accenti' : _errori['oggetto_compatto'],
                border: const OutlineInputBorder(),
              ), // fmt: skip
              onChanged: (v) => _cambia('oggetto_compatto', v.trim()),
            ),
          ),
          TextButton.icon(
            onPressed: abilitato ? () => _compila('oggetto_compatto', proponiCompatto(titolo.text)) : null,
            icon: const Icon(Icons.auto_awesome, size: 18),
            label: const Text('Proposta di AURA'),
          ),
        ]),
        Wrap(spacing: 8, children: [
          TextButton.icon(onPressed: _verificaTitolo, icon: const Icon(Icons.compare_arrows), label: const Text('Titoli simili')),
          _pulsanteConferma(
            'conferma-titolo',
            confermato: oggettoConfermato,
            daFare: 'Conferma l\'oggetto',
            fatto: 'Oggetto confermato',
            onPressed: abilitato ? () => _salvaAttivatore(confermaTitolo: true) : null,
          ),
        ]),
        if (_simili != null)
          simili.isEmpty
              ? const Padding(padding: EdgeInsets.all(4), child: Text('Nessun titolo simile fra contratti e affidamenti'))
              : Card(
                  color: Theme.of(context).colorScheme.errorContainer,
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    const Padding(padding: EdgeInsets.all(8), child: Text('Titoli simili: rendilo più preciso')),
                    for (final s in simili)
                      ListTile(
                        dense: true,
                        leading: Text('${((s['punteggio'] as num) * 100).round()}%'),
                        title: Text('${s['titolo']}'),
                        subtitle: Text(s['tipo'] == 'contratto' ? 'Contratto ${s['codice'] ?? ''}' : 'Affidamento in corso'),
                      ),
                  ]),
                ),
        const SizedBox(height: 12),
        if (cpvRup != null)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              Text('CPV proposto dal RUP: $cpvRup'),
              _pulsanteConferma(
                'conferma-cpv-rup',
                confermato: _dati['cpv'] == cpvRup,
                daFare: 'Usa questo codice',
                fatto: 'Codice confermato',
                onPressed: abilitato
                    ? () {
                        _ultimoCpv = cpvRup;
                        _cambia('cpv', cpvRup);
                      }
                    : null,
              ),
            ]),
          ),
        if (_errori['cpv'] != null) Text(_errori['cpv']!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        CampoCpv(
          valore: _dati['cpv'] as String?,
          natura: _dati['natura'] as String?,
          posizione: _ultimoCpv,
          onChanged: (v) {
            if (v != null) _ultimoCpv = v;
            _cambia('cpv', v);
          },
          abilitato: abilitato,
          suggerimenti: suggerisci,
          rapidi: rapidi,
        ),
        _secondari(abilitato, suggerisci, rapidi),
        const SizedBox(height: 12),
        CampoCcnl(
          valore: _dati['ccnl'] as String?,
          natura: _dati['natura'] as String?,
          errore: _errori['ccnl'],
          cpv: [if (_dati['cpv'] != null) '${_dati['cpv']}', ...?(_dati['cpv_secondari'] as List?)?.map((x) => '$x')],
          onChanged: abilitato ? (v) => _cambia('ccnl', v) : null,
          suggerimenti: _rif?['ccnl_disponibile'] == true ? () => _api.suggerisciCcnl(id, testo: titolo.text) : null,
        ),
      ]),
    );
  }

  /// CPV secondari: si aggiungono uno alla volta con lo stesso dialogo, che si riapre posizionato
  /// sull'ultimo codice scelto.
  Widget _secondari(bool abilitato, Future<List<Map>> Function()? suggerisci, Future<List<Map>> Function()? rapidi) {
    final secondari = [...(_dati['cpv_secondari'] as List? ?? const []).map((x) => '$x')];
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('CPV secondari:', style: Theme.of(context).textTheme.bodyMedium),
        if (secondari.isEmpty) Text('nessuno', style: TextStyle(color: Theme.of(context).hintColor)),
        for (final c in secondari)
          InputChip(
            key: Key('cpv-secondario-$c'),
            label: Text(c),
            onDeleted: abilitato ? () => _cambia('cpv_secondari', [...secondari]..remove(c)) : null,
          ),
        if (_errori['cpv_secondari'] != null)
          Text(_errori['cpv_secondari']!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        TextButton.icon(
          key: const Key('aggiungi-cpv-secondario'),
          onPressed: !abilitato
              ? null
              : () async {
                  final c = await mostraSceltaCpv(context,
                      natura: _dati['natura'] as String?, suggerimenti: suggerisci, rapidi: rapidi, posizione: _ultimoCpv);
                  if (c == null || !mounted) return;
                  _ultimoCpv = c;
                  if (c == _dati['cpv'] || secondari.contains(c)) return;
                  _cambia('cpv_secondari', [...secondari, c]);
                },
          icon: const Icon(Icons.add),
          label: const Text('Aggiungi CPV secondario'),
        ),
      ]),
    );
  }

  Widget _pulsanti() {
    final stato = _p?['stato'];
    if (_daAttivare) {
      final gestibile = (stato == 'inviata' || stato == 'presa_in_carico') && !widget.solaLettura;
      return Wrap(spacing: 8, runSpacing: 8, children: [
        OutlinedButton(onPressed: gestibile && !_occupato ? () => _salvaAttivatore() : null, child: const Text('Salva')),
        OutlinedButton.icon(onPressed: gestibile && !_occupato ? () => _esegui(_api.prendi, messaggio: 'Preso in carico') : null,
            icon: const Icon(Icons.pan_tool_outlined), label: const Text('Prendi in carico')), // fmt: skip
        OutlinedButton.icon(onPressed: gestibile && !_occupato ? _assegna : null, icon: const Icon(Icons.forward_to_inbox),
            label: const Text('Assegna a collega')), // fmt: skip
        OutlinedButton.icon(onPressed: gestibile && !_occupato ? _respingi : null, icon: const Icon(Icons.undo),
            label: const Text('Respingi')), // fmt: skip
        FilledButton.icon(key: const Key('crea-contratto'), onPressed: gestibile && !_occupato ? _creaContratto : null,
            icon: const Icon(Icons.create_new_folder_outlined), label: const Text('Crea contratto')), // fmt: skip
        if (stato == 'creata' && !widget.solaLettura)
          TextButton(onPressed: () => _esegui(_api.riprovaCartella), child: const Text('Riprova cartella')),
      ]);
    }
    return Wrap(spacing: 8, runSpacing: 8, children: [
      OutlinedButton.icon(key: const Key('salva'), onPressed: _modificabile && !_occupato ? () => _salva() : null,
          icon: const Icon(Icons.save_outlined), label: const Text('Salva')), // fmt: skip
      FilledButton.icon(key: const Key('invia'), onPressed: _modificabile && !_occupato ? _invia : null,
          icon: const Icon(Icons.send), label: const Text('Invia all\'ufficio')), // fmt: skip
      if (stato == 'bozza' && _modificabile)
        TextButton.icon(onPressed: _elimina, icon: const Icon(Icons.delete_outline), label: const Text('Elimina la bozza')),
    ]);
  }

  /// I campi in sola lettura con un grigio più scuro di quello dei campi disattivati (22/12/2026: si leggevano male).
  Widget _leggibile(Widget scheda) {
    final tema = Theme.of(context);
    final grigio = tema.colorScheme.onSurfaceVariant;
    final bordo = BorderSide(color: tema.colorScheme.outline);
    ButtonStyle pulsante(ButtonStyle? base) => (base ?? const ButtonStyle()).copyWith(
          foregroundColor: WidgetStatePropertyAll(grigio),
          iconColor: WidgetStatePropertyAll(grigio),
          side: WidgetStatePropertyAll(bordo),
        );
    return Theme(
      data: tema.copyWith(
        disabledColor: grigio,
        inputDecorationTheme: InputDecorationThemeData(
          labelStyle: TextStyle(color: grigio),
          floatingLabelStyle: TextStyle(color: grigio),
          helperStyle: TextStyle(color: grigio),
          suffixStyle: TextStyle(color: grigio),
          filled: true,
          fillColor: tema.colorScheme.surfaceContainerHighest.withValues(alpha: 0.4),
          disabledBorder: OutlineInputBorder(borderSide: bordo),
        ),
        outlinedButtonTheme: OutlinedButtonThemeData(style: pulsante(tema.outlinedButtonTheme.style)),
        segmentedButtonTheme: SegmentedButtonThemeData(style: pulsante(tema.segmentedButtonTheme.style).copyWith(
          backgroundColor: WidgetStateProperty.resolveWith(
              (s) => s.contains(WidgetState.selected) ? tema.colorScheme.secondaryContainer : null),
        )), // fmt: skip
        checkboxTheme: tema.checkboxTheme.copyWith(
          fillColor: WidgetStateProperty.resolveWith((s) => s.contains(WidgetState.selected) ? grigio : null),
          side: BorderSide(color: grigio, width: 2),
        ),
      ),
      child: scheda,
    );
  }

  Widget _elencoSinistra() {
    final vista = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (_sonoRup && _attivatore)
        Padding(
          padding: const EdgeInsets.all(8),
          child: SegmentedButton<bool>(
            key: const Key('vista'),
            segments: const [
              ButtonSegment(value: false, label: Text('I miei')),
              ButtonSegment(value: true, label: Text('Da attivare')),
            ],
            selected: {_daAttivare},
            onSelectionChanged: (s) async {
              if (!await _lasciaModifiche()) return;
              setState(() {
                _daAttivare = s.first;
                _chiudi();
              });
              await _ricaricaElenco();
            },
          ),
        ),
      if (_daAttivare)
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 8),
          child: DropdownButton<String>(
            key: const Key('filtro-stato'),
            isExpanded: true,
            value: _statoAttivatore,
            items: [
              DropdownMenuItem(value: 'inviata,presa_in_carico',
                  child: Text('Da attivare (${(_conteggi?['inviata'] ?? 0) + (_conteggi?['presa_in_carico'] ?? 0)})')),
              DropdownMenuItem(value: 'creata', child: Text('Contratti creati (${_conteggi?['creata'] ?? 0})')),
              DropdownMenuItem(value: 'respinta', child: Text('Respinti (${_conteggi?['respinta'] ?? 0})')),
            ], // fmt: skip
            onChanged: (v) async {
              setState(() {
                _statoAttivatore = v!;
                _chiudi();
              });
              await _ricaricaElenco();
            },
          ),
        )
      else if (_sonoRup)
        Padding(
          padding: const EdgeInsets.all(8),
          child: AzioneModifica(
            child: FilledButton.icon(
              key: const Key('nuovo'),
              onPressed: widget.solaLettura ? null : _nuovo,
              icon: const Icon(Icons.add),
              label: const Text('Nuovo affidamento'),
            ),
          ),
        )
      else
        Padding(padding: const EdgeInsets.all(8), child: Text('${_rif?['messaggio'] ?? messaggioNonRup}')),
      if (_elenco.isNotEmpty)
        Align(
          alignment: Alignment.centerRight,
          child: ScaricaTabella(
            titolo: 'Nuovi affidamenti',
            consultazione: widget.solaLettura ? true : null,
            intestazioni: const ['Oggetto', 'Stato', 'RUP', 'Contratto', 'Importo contrattuale', 'Motivo del rinvio'],
            righe: () => [
              for (final p in _elenco)
                [
                  p['oggetto_esteso'] ?? p['oggetto_rup'], etichetteStatiProposta[p['stato']] ?? p['stato'],
                  p['rup_nome'] ?? p['rup_email'], p['contratto_codice'], numero(p['importo_contrattuale']), p['motivo_respinta'],
                ],
            ],
          ),
        ),
      const Divider(height: 1),
      Expanded(
        child: _elenco.isEmpty
            ? const Center(child: Padding(padding: EdgeInsets.all(16), child: Text('Nessun affidamento')))
            : ListView(children: [
                for (final p in _elenco)
                  ListTile(
                    key: Key('voce-${p['id']}'),
                    selected: p['id'] == _selezionato,
                    leading: p['stato'] == 'respinta' ? Icon(Icons.undo, color: Theme.of(context).colorScheme.error) : null,
                    title: Text('${p['oggetto_esteso'] ?? p['oggetto_rup'] ?? '(senza oggetto)'}', maxLines: 2,
                        overflow: TextOverflow.ellipsis), // fmt: skip
                    subtitle: Text.rich(TextSpan(children: [
                      TextSpan(text: etichetteStatiProposta[p['stato']] ?? '${p['stato']}',
                          style: p['stato'] == 'respinta'
                              ? TextStyle(color: Theme.of(context).colorScheme.error, fontWeight: FontWeight.w700) : null), // fmt: skip
                      TextSpan(text: [
                      '',
                      if (p['stato'] == 'respinta' && !_daAttivare) 'da correggere: ${p['motivo_respinta'] ?? ''}',
                      if (p['contratto_codice'] != null) '${p['contratto_codice']}',
                      if (_daAttivare) '${p['rup_nome'] ?? p['rup_email'] ?? ''}',
                      if (p['importo_contrattuale'] != null) euro(p['importo_contrattuale']),
                      ].join(' · ')),
                    ]), maxLines: 3, overflow: TextOverflow.ellipsis),
                    onTap: () async {
                      if (p['id'] == _selezionato || !await _lasciaModifiche()) return;
                      await _apri('${p['id']}');
                    },
                  ),
              ]),
      ),
    ]);
    return SizedBox(width: 320, child: Card(margin: const EdgeInsets.all(8), child: vista));
  }

  @override
  Widget build(BuildContext context) {
    if (_erroreCaricamento != null) return Center(child: Text('$_erroreCaricamento'));
    if (_rif == null) return const Center(child: CircularProgressIndicator());
    final p = _p;
    return Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      _elencoSinistra(),
      Expanded(
        child: p == null
            ? const Center(child: Text('Scegli un affidamento a sinistra o creane uno nuovo'))
            : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(8, 8, 8, 0),
                  child: Wrap(spacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
                    Chip(label: Text(etichetteStatiProposta[p['stato']] ?? '${p['stato']}')),
                    if (p['contratto_codice'] != null) Text('Contratto ${p['contratto_codice']} – ${p['cartella'] ?? ''}'),
                    if (p['motivo_respinta'] != null && p['stato'] == 'respinta')
                      Text('Respinto: ${p['motivo_respinta']}', style: TextStyle(color: Theme.of(context).colorScheme.error)),
                    if (_modificato) const Text('Modifiche non salvate'),
                  ]),
                ),
                Expanded(
                  child: ListView(padding: const EdgeInsets.all(8), children: [
                    for (final a in (p['avvisi'] as List? ?? const []))
                      ListTile(dense: true, leading: const Icon(Icons.info_outline), title: Text('$a')),
                    if (_daAttivare) _schedaAttivatore(),
                    if (_modificabile) _schedaRup() else _leggibile(_schedaRup()),
                  ]),
                ),
                const Divider(height: 1),
                Padding(padding: const EdgeInsets.all(8), child: _pulsanti()),
              ]),
      ),
    ]);
  }
}

/// «Respingi»: il motivo è obbligatorio (va nell'e-mail al RUP); senza, il pulsante resta spento e lo dice.
class _DialogoRespingi extends StatefulWidget {
  const _DialogoRespingi();

  @override
  State<_DialogoRespingi> createState() => _DialogoRespingiState();
}

class _DialogoRespingiState extends State<_DialogoRespingi> {
  final _motivo = TextEditingController();

  @override
  void dispose() {
    _motivo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final testo = _motivo.text.trim();
    return AlertDialog(
      title: const Text('Respingi al RUP'),
      content: SizedBox(
        width: 480,
        child: TextField(
          key: const Key('motivo-respinta'),
          controller: _motivo,
          autofocus: true,
          minLines: 3,
          maxLines: 6,
          onChanged: (_) => setState(() {}),
          decoration: const InputDecoration(
            labelText: 'Motivo (obbligatorio)',
            helperText: 'Il RUP lo riceve per e-mail e lo trova nel modulo respinto',
            border: OutlineInputBorder(),
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(
          key: const Key('conferma-respinta'),
          onPressed: testo.length < 3 ? null : () => Navigator.pop(context, testo),
          child: const Text('Respingi'),
        ),
      ],
    );
  }
}

/// Una data da tre caselle a discesa: giorno, mese, anno. [onChanged] riceve la data quando è completa (null finché
/// manca un pezzo); un giorno che il mese non ha diventa l'ultimo del mese.
class DataATendine extends StatefulWidget {
  const DataATendine({super.key, required this.nome, required this.valore, required this.onChanged});

  final String nome;
  final DateTime? valore;
  final ValueChanged<DateTime?>? onChanged;

  @override
  State<DataATendine> createState() => _DataATendineState();
}

class _DataATendineState extends State<DataATendine> {
  static const _mesi = ['gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto', 'settembre',
      'ottobre', 'novembre', 'dicembre']; // fmt: skip
  int? _giorno, _mese, _anno;

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  @override
  void didUpdateWidget(DataATendine vecchio) {
    super.didUpdateWidget(vecchio);
    if (widget.valore != vecchio.valore && widget.valore != null) _leggi();
  }

  void _leggi() {
    _giorno = widget.valore?.day;
    _mese = widget.valore?.month;
    _anno = widget.valore?.year;
  }

  int get _ultimo => _mese == null ? 31 : DateTime(_anno ?? 2028, _mese! + 1, 0).day; // senza anno: febbraio fino al 29

  void _scegli(VoidCallback cambia) {
    setState(() {
      cambia();
      if (_giorno != null && _giorno! > _ultimo) _giorno = _ultimo;
    });
    final completa = _giorno != null && _mese != null && _anno != null;
    widget.onChanged!(completa ? DateTime(_anno!, _mese!, _giorno!) : null);
  }

  Widget _tendina(String pezzo, double larghezza, int? valore, List<(int, String)> voci, ValueChanged<int?> scegli) => SizedBox(
        width: larghezza,
        child: DropdownButtonFormField<int>(
          key: ValueKey('data-${widget.nome}-$pezzo-$valore'),
          initialValue: valore,
          isExpanded: true,
          menuMaxHeight: 360,
          decoration: InputDecoration(labelText: pezzo, border: const OutlineInputBorder(), isDense: true),
          items: [for (final (v, t) in voci) DropdownMenuItem(value: v, child: Text(t))],
          onChanged: widget.onChanged == null ? null : scegli,
        ),
      );

  @override
  Widget build(BuildContext context) {
    final oggi = DateTime.now().year;
    final anni = {for (var a = oggi; a <= oggi + 15; a++) a, ?_anno}.toList()..sort();
    return Wrap(spacing: 8, runSpacing: 8, children: [
      _tendina('Giorno', 115, _giorno, [for (var g = 1; g <= _ultimo; g++) (g, '$g')], (v) => _scegli(() => _giorno = v)),
      _tendina('Mese', 150, _mese, [for (var m = 1; m <= 12; m++) (m, _mesi[m - 1])], (v) => _scegli(() => _mese = v)),
      _tendina('Anno', 110, _anno, [for (final a in anni) (a, '$a')], (v) => _scegli(() => _anno = v)),
    ]);
  }
}

/// La bozza della motivazione proposta da AURA, da correggere prima di metterla nel modulo. «Usa questo testo»
/// restituisce il testo; con «Annulla» il modulo non cambia.
class MotivazioneProposta extends StatefulWidget {
  const MotivazioneProposta({super.key, required this.testo, required this.daCompletare, required this.file,
      required this.massimo, required this.sostituisce}); // fmt: skip

  final String testo;
  final List<String> daCompletare, file;
  final int massimo;
  final bool sostituisce;

  @override
  State<MotivazioneProposta> createState() => _MotivazionePropostaState();
}

class _MotivazionePropostaState extends State<MotivazioneProposta> {
  late final _testo = TextEditingController(text: widget.testo);

  @override
  void dispose() {
    _testo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return AlertDialog(
      title: const Text('Motivazione proposta da AURA'),
      content: SizedBox(
        width: 680,
        child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('È una bozza scritta dal modello di intelligenza artificiale'
              '${widget.file.isEmpty ? '' : ' leggendo ${widget.file.join(', ')}'}: controllala e correggila, la motivazione è tua.'),
          if (widget.daCompletare.isNotEmpty) ...[
            const SizedBox(height: 12),
            Text('Il preventivo non dice:', style: TextStyle(color: tema.colorScheme.error, fontWeight: FontWeight.w600)),
            for (final x in widget.daCompletare) Text('• $x', style: TextStyle(color: tema.colorScheme.error)),
          ],
          const SizedBox(height: 16),
          TextField(
            key: const Key('motivazione-proposta'),
            controller: _testo,
            minLines: 6,
            maxLines: 14,
            maxLength: widget.massimo,
            decoration: const InputDecoration(labelText: 'Motivazione', border: OutlineInputBorder(), alignLabelWithHint: true),
          ),
          if (widget.sostituisce) const Text('Sostituisce il testo che avevi scritto nella casella.'),
        ])),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(key: const Key('usa-motivazione'), onPressed: () => Navigator.pop(context, _testo.text),
            child: const Text('Usa questo testo')),
      ],
    );
  }
}
