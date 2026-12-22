import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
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
/// l'attivatore la stessa scheda, in sola lettura per i campi del RUP, con titolo (e titoli simili), CPV,
/// CCNL e i pulsanti Prendi in carico, Assegna a collega, Respingi, Crea contratto.
class NuoviAffidamentiPage extends StatefulWidget {
  const NuoviAffidamentiPage({super.key, this.solaLettura = false});

  final bool solaLettura;

  @override
  State<NuoviAffidamentiPage> createState() => _NuoviAffidamentiPageState();
}

/// Campi del RUP inviati con «Salva».
const _campiRup = [
  'categoria', 'natura', 'dec_nome', 'dec_email', 'dec_esterno', 'cse_nome', 'cse_email', 'cse_esterno', 'soa_categorie',
  'tipo_intervento',
  'oggetto_rup', 'cup', 'motivazione', 'finanziamento', 'finanziamento_dettaglio', 'opzione', 'data_completamento',
  'data_opzione', 'sicurezza', 'importo_base', 'oneri_inclusi', 'oneri_sicurezza', 'oneri_sicurezza_tipo',
  'oneri_sicurezza_percentuale', 'importo_opzioni', 'sconto_tipo', 'sconto_euro',
  'sconto_percentuale', 'manodopera_tipo', 'manodopera_euro', 'manodopera_percentuale', 'iva_percentuale',
  'piu_preventivi', 'numero_preventivi', 'operatore_id', 'operatore_nome', 'operatore_piva', 'operatore_cf',
  'importo_preventivo', 'dichiara_esperienze', 'dichiara_congruita', 'note_rup',
]; // fmt: skip

/// Euro o percentuale per [prefisso] (sconto, manodopera, oneri_sicurezza): la scelta fatta; senza, percentuale
/// (22/12/2026), a meno che ci sia già solo l'importo in euro (moduli di prima).
String tipoValore(Map<String, dynamic> d, String prefisso) {
  final scelto = d['${prefisso}_tipo'];
  if (scelto is String) return scelto;
  final inEuro = d[prefisso == 'oneri_sicurezza' ? prefisso : '${prefisso}_euro'];
  return inEuro != null && d['${prefisso}_percentuale'] == null ? 'euro' : 'percentuale';
}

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
  if (tipoValore(d, 'sconto') == 'percentuale' && n(d['sconto_percentuale']) != null) {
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
    _dati['cpv'] = p['cpv'];
    _dati['cpv_secondari'] = [...(p['cpv_secondari'] as List? ?? const []).map((x) => '$x')];
    _dati['ccnl'] = p['ccnl'];
    final secondari = _dati['cpv_secondari'] as List;
    _ultimoCpv = secondari.isNotEmpty ? '${secondari.last}' : p['cpv'] as String?;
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
    } catch (e) {
      if (mounted) mostraErrore(context, e);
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
            'cpv': _dati['cpv'],
            'cpv_secondari': _dati['cpv_secondari'] ?? const [],
            'ccnl': _dati['ccnl'],
          }),
      messaggio: confermaTitolo ? 'Titolo confermato' : 'Salvato');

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
    final motivo = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Respingi al RUP'),
        content: TextField(controller: motivo, maxLines: 4, decoration: const InputDecoration(labelText: 'Motivo')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Respingi')),
        ],
      ),
    );
    final testo = motivo.text.trim();
    motivo.dispose();
    if (ok == true && testo.length >= 3) await _esegui((id) => _api.respingi(id, testo), messaggio: 'Respinto al RUP');
  }

  Future<void> _creaContratto() async {
    if (_modificato) await _salvaAttivatore();
    if (!mounted) return;
    await _esegui((id) async {
      final r = await _api.creaContratto(id);
      final k = r['contratto'] as Map? ?? const {};
      return {...(r['proposta'] as Map<String, dynamic>? ?? const {}), 'avvisi': ['Contratto ${k['codice']} creato', ...?(r['avvisi'] as List?)]};
    });
    if (_selezionato != null) await _apri(_selezionato!);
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
          decoration: InputDecoration(labelText: etichetta, errorText: _errori[campo], border: const OutlineInputBorder(),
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

  Widget _persona(String p, String etichetta, String ruolo) => _suggerita('${p}_nome', etichetta,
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

  Widget _riga(String etichetta, String campo, Widget controllo) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: Wrap(crossAxisAlignment: WrapCrossAlignment.center, spacing: 12, runSpacing: 4, children: [
          SizedBox(width: 220, child: Text(etichetta)),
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

  Widget _data(String campo, String etichetta) => _riga(etichetta, campo, OutlinedButton.icon(
        key: Key('data-$campo'),
        onPressed: !_modificabile ? null : () async {
          final d = await scegliData(context, DateTime.tryParse('${_dati[campo] ?? ''}'));
          if (d != null) _cambia(campo, isoData(d));
        },
        icon: const Icon(Icons.event),
        label: Text(_dati[campo] == null ? 'Scegli la data' : formatData(_dati[campo])),
      ));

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
        segments: const [ButtonSegment(value: 'euro', label: Text('€')), ButtonSegment(value: 'percentuale', label: Text('%'))],
        selected: {tipo},
        onSelectionChanged: _modificabile ? (s) => _cambia('${prefisso}_tipo', s.first) : null,
      ),
      if (tipo == 'euro')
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
          _persona('dec', 'DL – direttore dei lavori', 'dl')
        else
          _persona('dec', 'DEC – direttore dell\'esecuzione', 'dec'),
        _emailPersona('dec', lavori ? 'E-mail del DL' : 'E-mail del DEC', lavori ? 'dl' : 'dec'),
        _dipendenteOEsterno('dec_esterno', lavori ? 'Il DL è' : 'Il DEC è'),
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
        _testo('oggetto_rup', 'Oggetto', righe: 3, larghezza: 740),
        _testo('cup', 'CUP (uno o più, separati da virgole)', larghezza: 740),
        _testo('motivazione', 'Motivazione', righeMinime: 4, righe: 8,
            aiuto: 'Perché è necessario affidare (e il criterio di scelta del preventivo, se non è solo il prezzo)', massimo: (_rif?['max_motivazione'] as int?) ?? 1000, larghezza: 740), // fmt: skip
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
        _data('data_completamento', 'Fine dell\'affidamento diretto'),
        if (_dati['opzione'] == true) _data('data_opzione', 'Entro cui attivare le opzioni (data successiva)'),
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
          _valore('Importo contrattuale (senza opzioni)', euro(calcolati['importo_contrattuale'])),
          if (vis.contains('manodopera_euro')) ...[
            _euroOPercentuale('manodopera', 'Costo della manodopera'),
            _valore('Manodopera', '${euro(calcolati['manodopera_euro'])} '
                '(${(calcolati['manodopera_percentuale'] ?? 0).toStringAsFixed(2)}% di base + oneri)'),
          ],
          if (vis.contains('iva_percentuale')) _testo('iva_percentuale', 'IVA applicata', percento: true, larghezza: 180),
          const Text('Gli importi devono essere coerenti con il preventivo: se non lo sono la procedura segue gli importi del '
              'modulo e il preventivo va a protocollo così com\'è.', style: TextStyle(fontSize: 12)), // fmt: skip
        ])),
      Sezione(
        titolo: 'Preventivi',
        azioni: [
          if (_modificabile) ...[
            TextButton.icon(onPressed: () => _allega('preventivo'), icon: const Icon(Icons.attach_file), label: const Text('Allega il preventivo')),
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
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(child: _esitoControllo(allegati.isEmpty ? null : controllo)),
            TextButton.icon(
              key: const Key('controllo-importi'),
              onPressed: _occupato || allegati.isEmpty ? null : _controlloImporti,
              icon: const Icon(Icons.fact_check_outlined),
              label: const Text('Controlla gli importi con AURA'),
            ),
          ]),
        ]),
      ),
      Sezione(titolo: 'Operatore economico e dichiarazioni', child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Wrap(spacing: 12, runSpacing: 12, children: [
          _operatore(),
          _codiceOperatore('operatore_piva', 'Partita IVA (facoltativa)', 200),
          _codiceOperatore('operatore_cf', 'Codice fiscale (facoltativo)', 220),
          _testo('importo_preventivo', 'Importo del preventivo', numero: true, larghezza: 220),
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
          title: Text('Il preventivo dell\'operatore economico $nomeOe per l\'importo di ${euro(_dati['importo_preventivo'])} '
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
    final Future<List<Map>> Function()? suggerisci =
        _rif?['cpv_disponibile'] == true ? () => _api.suggerisciCpv(id, testo: titolo.text) : null;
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
          maxLines: 3,
          minLines: 1,
          decoration: InputDecoration(
            labelText: 'Titolo (oggetto esteso)${_p?['oggetto_confermato'] == true ? ' – confermato' : ''}',
            helperText: 'Cartella: ${proponiCompatto(titolo.text)}',
            errorText: _errori['oggetto_esteso'],
            border: const OutlineInputBorder(),
          ),
          onChanged: (v) => _cambia('oggetto_esteso', v),
        ),
        Wrap(spacing: 8, children: [
          TextButton.icon(onPressed: _verificaTitolo, icon: const Icon(Icons.compare_arrows), label: const Text('Titoli simili')),
          FilledButton.tonalIcon(
            key: const Key('conferma-titolo'),
            onPressed: abilitato ? () => _salvaAttivatore(confermaTitolo: true) : null,
            icon: const Icon(Icons.check),
            label: const Text('Conferma il titolo'),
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
        if (_errori['cpv'] != null) Text(_errori['cpv']!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        CampoCpv(
          valore: _dati['cpv'] as String?,
          natura: _dati['natura'] as String?,
          posizione: _ultimoCpv,
          onChanged: (v) {
            if (v != null) _ultimoCpv = v;
            _cambia('cpv', v);
          },
          suggerimenti: suggerisci,
        ),
        _secondari(abilitato, suggerisci),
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
  Widget _secondari(bool abilitato, Future<List<Map>> Function()? suggerisci) {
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
                      natura: _dati['natura'] as String?, suggerimenti: suggerisci, posizione: _ultimoCpv);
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
            icon: const Icon(Icons.task_alt), label: const Text('Crea contratto')), // fmt: skip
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
      const Divider(height: 1),
      Expanded(
        child: _elenco.isEmpty
            ? const Center(child: Padding(padding: EdgeInsets.all(16), child: Text('Nessun affidamento')))
            : ListView(children: [
                for (final p in _elenco)
                  ListTile(
                    key: Key('voce-${p['id']}'),
                    selected: p['id'] == _selezionato,
                    title: Text('${p['oggetto_esteso'] ?? p['oggetto_rup'] ?? '(senza oggetto)'}', maxLines: 2,
                        overflow: TextOverflow.ellipsis), // fmt: skip
                    subtitle: Text([
                      etichetteStatiProposta[p['stato']] ?? '${p['stato']}',
                      if (p['contratto_codice'] != null) '${p['contratto_codice']}',
                      if (_daAttivare) '${p['rup_nome'] ?? p['rup_email'] ?? ''}',
                      if (p['importo_contrattuale'] != null) euro(p['importo_contrattuale']),
                    ].join(' · ')),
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
                    _schedaRup(),
                  ]),
                ),
                const Divider(height: 1),
                Padding(padding: const EdgeInsets.all(8), child: _pulsanti()),
              ]),
      ),
    ]);
  }
}
