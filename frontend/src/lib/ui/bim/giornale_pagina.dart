import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'comuni_bim.dart';
import 'collegamento.dart';
import 'giornale.dart' show giornoIntero;
import 'giornale_segnala.dart';
import 'immagine_dati.dart';
import 'segnalazione_nuova.dart' show CampoData;
import 'stato_bim.dart';

/// Chi tiene il giornale (allegato II.14, art. 12, comma 1): gli stessi codici di common/bim/giornale.py.
const ruoliCompilatore = <String, String>{
  'direttore_lavori': 'Direttore dei lavori',
  'direttore_operativo': 'Direttore operativo',
  'ispettore_cantiere': 'Ispettore di cantiere',
};

/// Le annotazioni facoltative della norma, nell'ordine di common/bim/giornale.py.
const annotazioniGiornale = <String, String>{
  'circostanze': 'Circostanze che possono influire sui lavori',
  'idrometria': 'Osservazioni idrometriche',
  'terreni': 'Natura dei terreni e particolarità utili',
  'infortuni': 'Eventi infortunistici',
  'andamento': 'Altro sull\'andamento tecnico ed economico',
  'relazioni_rup': 'Relazioni indirizzate al RUP',
  'verbali': 'Processi verbali di accertamento o di prova',
  'contestazioni': 'Contestazioni, sospensioni e riprese',
  'varianti': 'Varianti disposte, modifiche o aggiunte ai prezzi',
};

const _tempo = ['Sereno', 'Nuvoloso', 'Pioggia', 'Temporale', 'Neve', 'Nebbia', 'Vento forte', 'Gelo'];

/// Righe ripetute di un elenco (operai, mezzi, lavorazioni): un campo di testo per colonna.
class _Righe {
  _Righe(this.campi, Object? iniziali) {
    for (final r in elencoDi(iniziali)) {
      aggiungi(r);
    }
  }

  final List<String> campi;
  final List<(Riga, Map<String, TextEditingController>)> righe = [];
  final List<TextEditingController> _tolti = [];

  void aggiungi([Riga r = const {}]) => righe.add((r, {for (final c in campi) c: TextEditingController(text: testoDi(r[c]))}));

  /// Il campo tolto si libera alla fine: la riga che sparisce lo sta ancora usando.
  void togli(int i) => _tolti.addAll(righe.removeAt(i).$2.values);

  /// Le righe con qualcosa di scritto, con gli altri dati che avevano (es. gli elementi del modello).
  List<Riga> get json => [
        for (final (r, c) in righe)
          if (c.entries.any((e) => e.key != 'numero' && e.value.text.trim().isNotEmpty))
            {
              ...r,
              for (final e in c.entries)
                e.key: e.value.text.trim().isEmpty
                    ? null
                    : (e.key == 'numero' ? _numero(e.value.text.trim()) : e.value.text.trim()),
            },
      ];

  static int _numero(String t) {
    final n = int.tryParse(t);
    if (n == null || n < 1) throw 'Il numero «$t» non è valido.';
    return n;
  }

  void dispose() {
    for (final c in [..._tolti, for (final (_, m) in righe) ...m.values]) {
      c.dispose();
    }
  }
}

/// Una pagina del giornale: nuova ([giorno]) o esistente ([id]). Chiusa non si cambia: si rettifica.
class PaginaGiornale extends StatefulWidget {
  const PaginaGiornale({
    super.key,
    this.id,
    this.giorno,
    required this.contrattoId,
    required this.chiudi,
    required this.apri,
  });

  final String? id;
  final DateTime? giorno;
  final Object contrattoId;
  final VoidCallback chiudi;
  final ValueChanged<String> apri;

  @override
  State<PaginaGiornale> createState() => _PaginaGiornaleState();
}

class _PaginaGiornaleState extends State<PaginaGiornale> {
  String? _id;
  Riga _dati = const {};
  bool _carico = true;
  Object? _errore;
  bool _salvo = false;
  bool _modificata = false;

  late DateTime _data;
  String? _ruolo;
  final _testi = <String, TextEditingController>{
    for (final c in ['meteo', 'temperatura_min', 'temperatura_max', 'forniture', 'disposizioni', 'osservazioni', 'compilato_da',
      ...annotazioniGiornale.keys]) c: TextEditingController(),
  };
  _Righe _operai = _Righe(_campiOperai, null);
  _Righe _mezzi = _Righe(_campiMezzi, null);
  _Righe _lavorazioni = _Righe(_campiLavorazioni, null);
  List<Riga> _allegati = const [];

  static const _campiOperai = ['impresa', 'qualifica', 'numero'];
  static const _campiMezzi = ['descrizione', 'impresa', 'numero'];
  static const _campiLavorazioni = ['testo', 'luogo'];

  bool get _chiusa => _dati['stato'] == 'chiuso';
  bool get _bloccata => _chiusa || soloConsultazione(context);

  @override
  void initState() {
    super.initState();
    _id = widget.id;
    _data = widget.giorno ?? DateTime.now();
    if (_id == null) {
      _carico = false;
      final u = utenteDi(context);
      if (u != null) _testi['compilato_da']!.text = u.nomeCompleto;
    } else {
      _leggi();
    }
  }

  @override
  void dispose() {
    for (final c in _testi.values) {
      c.dispose();
    }
    _operai.dispose();
    _mezzi.dispose();
    _lavorazioni.dispose();
    super.dispose();
  }

  String get _indirizzo => '$percorsoBim/giornale/$_id';

  Future<void> _leggi() async {
    try {
      final r = oggettoDi(await apiDi(context).get(_indirizzo));
      if (!mounted) return;
      final vecchie = [_operai, _mezzi, _lavorazioni];
      setState(() {
        _dati = r;
        _data = daIso(r['data'] as String?) ?? _data;
        _ruolo = r['ruolo_compilatore'] as String?;
        final note = oggettoDi(r['annotazioni']);
        for (final e in _testi.entries) {
          final v = annotazioniGiornale.containsKey(e.key) ? note[e.key] : r[e.key];
          e.value.text = e.key.startsWith('temperatura') ? testoDi(v).replaceAll('.', ',') : testoDi(v);
        }
        _operai = _Righe(_campiOperai, r['operai']);
        _mezzi = _Righe(_campiMezzi, r['mezzi']);
        _lavorazioni = _Righe(_campiLavorazioni, r['lavorazioni']);
        _allegati = elencoDi(r['allegati']);
        _carico = false;
        _errore = null;
        _modificata = false;
      });
      WidgetsBinding.instance.addPostFrameCallback((_) {
        for (final v in vecchie) {
          v.dispose();
        }
      });
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = e;
          _carico = false;
        });
      }
    }
  }

  /// Messaggio sopra i pulsanti in fondo: non li copre mentre si lavora dal telefono.
  void _avvisa(String testo, {bool errore = false}) {
    ScaffoldMessenger.of(context)
      ..clearSnackBars()
      ..showSnackBar(SnackBar(
        content: Text(testo),
        backgroundColor: errore ? Theme.of(context).colorScheme.error : null,
        behavior: SnackBarBehavior.floating,
        margin: const EdgeInsets.fromLTRB(12, 0, 12, 76),
      ));
  }

  void _toccata() {
    if (!_modificata) setState(() => _modificata = true);
  }

  Riga get _corpo {
    String? t(String c) => _testi[c]!.text.trim().isEmpty ? null : _testi[c]!.text.trim();
    num? gradi(String c) {
      final v = t(c);
      if (v == null) return null;
      final n = num.tryParse(v.replaceAll(',', '.'));
      if (n == null || n < -60 || n > 60) throw 'La temperatura «$v» non è un numero di gradi.';
      return n;
    }

    final operai = _operai.json, mezzi = _mezzi.json, lavorazioni = _lavorazioni.json;
    if (operai.any((r) => r['qualifica'] == null || r['numero'] == null)) throw 'Per ogni riga degli operai servono la qualifica e il numero.';
    if (mezzi.any((r) => r['descrizione'] == null)) throw 'Per ogni riga dei mezzi serve il mezzo o l\'attrezzatura.';
    if (lavorazioni.any((r) => r['testo'] == null)) throw 'Per ogni lavorazione scrivi che cosa si è fatto.';
    return {
      'data': isoData(_data),
      for (final c in ['meteo', 'forniture', 'disposizioni', 'osservazioni', 'compilato_da']) c: t(c),
      'temperatura_min': gradi('temperatura_min'),
      'temperatura_max': gradi('temperatura_max'),
      'ruolo_compilatore': _ruolo,
      'operai': operai,
      // senza numero vale 1 (lo mette il server)
      'mezzi': [for (final m in mezzi) m['numero'] == null ? ({...m}..remove('numero')) : m],
      'lavorazioni': lavorazioni,
      'annotazioni': {for (final k in annotazioniGiornale.keys) k: ?t(k)},
    };
  }

  /// Salva la bozza (la crea se è nuova). true se è riuscito.
  Future<bool> _salva({bool messaggio = true}) async {
    setState(() => _salvo = true);
    try {
      final api = apiDi(context);
      final sede = context.read<StatoBim>().sede?['id'];
      final corpo = _corpo;
      final r = oggettoDi(_id == null
          ? await api.post('$percorsoBim/giornale', {'contratto_id': widget.contrattoId, 'sede_id': sede, ...corpo})
          : await api.patch(_indirizzo, corpo));
      if (!mounted) return false;
      setState(() {
        _id ??= '${r['id']}';
        _dati = {..._dati, ...r};
        _modificata = false;
      });
      if (messaggio) _avvisa('Pagina salvata');
      return true;
    } catch (e) {
      if (mounted) _avvisa('$e', errore: true);
      return false;
    } finally {
      if (mounted) setState(() => _salvo = false);
    }
  }

  Future<void> _copia() async {
    try {
      final p = oggettoDi(await apiDi(context).get('$percorsoBim/giornale/proposta',
          query: {'contratto_id': '${widget.contrattoId}', 'data': isoData(_data)}));
      if (!mounted) return;
      if (p['da_pagina'] == null) return _avvisa('Non c\'è una pagina precedente da cui copiare.');
      setState(() {
        for (final r in elencoDi(p['operai'])) {
          _operai.aggiungi(r);
        }
        for (final r in elencoDi(p['mezzi'])) {
          _mezzi.aggiungi(r);
        }
        if (_testi['compilato_da']!.text.isEmpty) _testi['compilato_da']!.text = testoDi(p['compilato_da']);
        _ruolo ??= p['ruolo_compilatore'] as String?;
        _modificata = true;
      });
      _avvisa('Copiati operai e mezzi della pagina ${p['da_pagina']} del ${formatData(p['da_data'])}: controllali.');
    } catch (e) {
      if (mounted) _avvisa('$e', errore: true);
    }
  }

  Future<void> _foto() async {
    // la pagina deve esistere per avere allegati
    if (_id == null && !await _salva(messaggio: false)) return;
    final scelti = await scegliFiles(const ['jpg', 'jpeg', 'png', 'webp', 'heic', 'pdf']);
    if (scelti.isEmpty || !mounted) return;
    setState(() => _salvo = true);
    try {
      for (final f in scelti) {
        await apiDi(context).postMultipart('$_indirizzo/allegati', campi: const {}, campoFile: 'file', bytes: f.bytes, nomeFile: f.name);
        if (!mounted) return;
      }
    } catch (e) {
      if (mounted) _avvisa('$e', errore: true);
    }
    // si rileggono solo gli allegati: quello che si sta scrivendo resta
    try {
      if (!mounted) return;
      final r = oggettoDi(await apiDi(context).get(_indirizzo));
      if (mounted) setState(() => _allegati = elencoDi(r['allegati']));
    } catch (_) {
      // gli allegati si vedranno riaprendo la pagina
    } finally {
      if (mounted) setState(() => _salvo = false);
    }
  }

  Future<void> _togliAllegato(Riga a) async {
    if (!await conferma(context, 'Togliere «${a['nome']}»?', 'Il file non farà più parte della pagina.')) return;
    if (!mounted) return;
    try {
      await apiDi(context).delete('$_indirizzo/allegati/${a['id']}');
      if (mounted) setState(() => _allegati = [for (final x in _allegati) if (x['id'] != a['id']) x]);
    } catch (e) {
      if (mounted) _avvisa('$e', errore: true);
    }
  }

  /// Una segnalazione già compilata da una riga o da una foto. In una bozza prima si salva: la segnalazione prende il testo salvato.
  Future<void> _segnala(String parte, {int? riga, String? allegato}) async {
    if (!_bloccata && (_id == null || _modificata) && !await _salva(messaggio: false)) return;
    if (!mounted) return;
    // le righe lasciate vuote non si salvano: la posizione è fra quelle scritte
    final posto = riga == null
        ? null
        : _lavorazioni.righe.take(riga).where((r) => r.$2['testo']!.text.trim().isNotEmpty).length;
    if (!await segnalaDalGiornale(context, _indirizzo, parte: parte, riga: posto, allegato: allegato) || !mounted) return;
    _avvisa('Segnalazione creata: è qui sotto e fra le segnalazioni della sede');
    try {
      final r = oggettoDi(await apiDi(context).get(_indirizzo));
      if (mounted) setState(() => _dati = {..._dati, 'segnalazioni': r['segnalazioni']});
    } catch (_) {
      // si vedrà riaprendo la pagina
    }
  }

  Future<void> _apriSegnalazione(String id) async {
    if (_modificata && !_bloccata) {
      if (!await conferma(context, 'Uscire senza salvare?', 'Le modifiche a questa pagina andranno perse.')) return;
      if (!mounted) return;
    }
    await apriCollegamento(context, context.read<StatoBim>(), 'Cantiere e BCF', id);
  }

  Widget _bandierina(String parte, String cosa, {int? riga}) => AzioneModifica(
        child: IconButton(
          key: ValueKey('segnala-$parte${riga == null ? '' : '-$riga'}'),
          tooltip: 'Apri una segnalazione da $cosa',
          icon: const Icon(Icons.flag_outlined, size: 20),
          onPressed: _salvo ? null : () => _segnala(parte, riga: riga),
        ),
      );

  Future<void> _chiudiPagina() async {
    if ((_id == null || _modificata) && !await _salva(messaggio: false)) return;
    if (!mounted) return;
    final mancano = vociDi(_dati['da_completare']);
    if (mancano.isNotEmpty) return _avvisa('Per chiudere mancano: ${mancano.join('; ')}.', errore: true);
    final si = await conferma(context, 'Chiudere la pagina del ${formatData(isoData(_data))}?',
        'Dopo la chiusura la pagina non si può più cambiare: per correggerla si aggiunge una rettifica con il motivo. '
        'La chiusura in AURA non è una firma digitale.');
    if (!si || !mounted) return;
    setState(() => _salvo = true);
    try {
      await apiDi(context).post('$_indirizzo/chiudi');
      if (!mounted) return;
      _avvisa('Pagina chiusa');
      await _leggi();
    } catch (e) {
      if (mounted) _avvisa('$e', errore: true);
    } finally {
      if (mounted) setState(() => _salvo = false);
    }
  }

  Future<void> _rettifica() async {
    final motivo = TextEditingController();
    final api = apiDi(context);
    String? nuova;
    final ok = await apriModulo(
      context,
      titolo: 'Rettifica della pagina ${_dati['progressivo'] ?? ''}',
      etichettaSalva: 'Crea la rettifica',
      larghezza: 460,
      contenuto: (context, _) => LiberaAllaFine([motivo],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('La pagina chiusa resta com\'è. Si apre una pagina nuova che la richiama, da correggere e chiudere.'),
            const SizedBox(height: 12),
            TextField(
              key: const ValueKey('rettifica-motivo'),
              controller: motivo,
              minLines: 2,
              maxLines: 5,
              decoration: const InputDecoration(labelText: 'Motivo della rettifica'),
            ),
          ])),
      salva: () async {
        if (motivo.text.trim().isEmpty) throw 'Scrivi il motivo della rettifica.';
        nuova = '${oggettoDi(await api.post('$_indirizzo/rettifica', {'motivo': motivo.text.trim()}))['id']}';
      },
    );
    if (ok && nuova != null && mounted) widget.apri(nuova!);
  }

  /// Verifica del direttore dei lavori su una pagina tenuta da un delegato (art. 12, comma 4).
  Future<void> _verificaDl() async {
    final nome = TextEditingController(text: utenteDi(context)?.nomeCompleto ?? '');
    final osservazioni = TextEditingController();
    final api = apiDi(context);
    final ok = await apriModulo(
      context,
      titolo: 'Verifica del direttore dei lavori',
      etichettaSalva: 'Registra la verifica',
      larghezza: 460,
      contenuto: (context, _) => LiberaAllaFine([nome, osservazioni],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(controller: nome, decoration: const InputDecoration(labelText: 'Direttore dei lavori', isDense: true)),
            const SizedBox(height: 12),
            TextField(
              controller: osservazioni,
              minLines: 3,
              maxLines: 6,
              decoration: const InputDecoration(labelText: 'Osservazioni, prescrizioni e avvertenze'),
            ),
          ])),
      salva: () async {
        if (nome.text.trim().isEmpty) throw 'Scrivi il nome del direttore dei lavori.';
        await api.post('$_indirizzo/verifica-dl', {
          'nome': nome.text.trim(),
          'osservazioni': osservazioni.text.trim().isEmpty ? null : osservazioni.text.trim(),
        });
      },
    );
    if (ok && mounted) _leggi();
  }

  Future<void> _indietro() async {
    if (_modificata && !_bloccata) {
      if (!await conferma(context, 'Uscire senza salvare?', 'Le modifiche a questa pagina andranno perse.')) return;
    }
    widget.chiudi();
  }

  @override
  Widget build(BuildContext context) {
    if (_carico) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    if (_errore != null) {
      return RiquadroAvviso(icona: Icons.error_outline, errore: true, titolo: 'Pagina non disponibile', righe: ['$_errore'], azioni: [
        TextButton(onPressed: widget.chiudi, child: const Text('Torna al giornale')),
        FilledButton(
          onPressed: () {
            setState(() => _carico = true);
            _leggi();
          },
          child: const Text('Riprova'),
        ),
      ]);
    }
    final tema = Theme.of(context);
    final bloccata = _bloccata;
    final daVerificare = _dati['da_verificare_dl'] == true;
    final mancano = vociDi(_dati['da_completare']);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Material(
        color: tema.colorScheme.surfaceContainerLow,
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 4),
          child: Row(children: [
            IconButton(
              key: const ValueKey('pagina-indietro'),
              tooltip: 'Torna al giornale',
              icon: const Icon(Icons.arrow_back),
              onPressed: _indietro,
            ),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(giornoIntero(_data), style: tema.textTheme.titleSmall),
                Text([
                  if (_dati['progressivo'] != null) 'pagina ${_dati['progressivo']}' else 'pagina nuova',
                  if (testoDi(_dati['rettifica_di']).isNotEmpty) 'rettifica',
                  if (_chiusa) 'chiusa' else if (_modificata) 'da salvare' else 'bozza',
                ].join(' · '), key: const ValueKey('pagina-stato'), style: tema.textTheme.bodySmall),
              ]),
            ),
            if (_chiusa) const Padding(padding: EdgeInsets.all(12), child: Icon(Icons.lock_outline, semanticLabel: 'Pagina chiusa')),
          ]),
        ),
      ),
      Expanded(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(12),
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 760),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                if (testoDi(_dati['motivo_rettifica']).isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: Text('Rettifica: ${_dati['motivo_rettifica']}'),
                  ),
                if (_chiusa)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: Text('Chiusa da ${testoDi(_dati['chiuso_da'])} il ${dataOra(_dati['chiuso_il'])}.'
                        '${testoDi(_dati['dl_verificato_il']).isEmpty ? '' : ' Verificata dal direttore dei lavori '
                            '${testoDi(_dati['dl_nome'] ?? _dati['dl_verificato_da'])} il ${dataOra(_dati['dl_verificato_il'])}'
                            '${testoDi(_dati['dl_osservazioni']).isEmpty ? '.' : ': ${_dati['dl_osservazioni']}'}'}'),
                  ),
                if (_chiusa && _dati['integra'] == false)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: Text('Attenzione: il contenuto non corrisponde più all\'impronta registrata alla chiusura.',
                        style: TextStyle(color: tema.colorScheme.error, fontWeight: FontWeight.w600)),
                  ),
                for (final r in elencoDi(_dati['rettifiche']))
                  Align(
                    alignment: Alignment.centerLeft,
                    child: TextButton.icon(
                      onPressed: () => widget.apri('${r['id']}'),
                      icon: const Icon(Icons.edit_note),
                      label: Text('Rettificata dalla pagina ${r['progressivo']}${r['stato'] == 'chiuso' ? '' : ' (bozza)'}'),
                    ),
                  ),
                if (!bloccata && !_modificata && _id != null && mancano.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: Text('Per chiudere mancano: ${mancano.join('; ')}.', key: const ValueKey('pagina-mancano')),
                  ),
                // osservazioni che non impediscono di salvare né di chiudere
                if (!bloccata && !_modificata)
                  for (final a in vociDi(_dati['avvisi']))
                    Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: Text('$a.', style: tema.textTheme.bodySmall?.copyWith(color: Colors.orange.shade900)),
                    ),
                if (!bloccata && _id == null)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: OutlinedButton.icon(
                      key: const ValueKey('pagina-copia'),
                      onPressed: _salvo ? null : _copia,
                      icon: const Icon(Icons.copy_all_outlined),
                      label: const Text('Copia dal giorno prima'),
                    ),
                  ),
                _sezione('Tempo', [
                  if (!bloccata)
                    Wrap(spacing: 6, runSpacing: 4, children: [
                      for (final t in _tempo)
                        ActionChip(
                          label: Text(t),
                          onPressed: () {
                            final c = _testi['meteo']!;
                            c.text = c.text.trim().isEmpty ? t : '${c.text.trim()}, ${t.toLowerCase()}';
                            _toccata();
                          },
                        ),
                    ]),
                  _testo('meteo', 'Condizioni meteorologiche', bloccata),
                  Row(children: [
                    Expanded(child: _testo('temperatura_min', 'Minima °C', bloccata, numero: true)),
                    const SizedBox(width: 12),
                    Expanded(child: _testo('temperatura_max', 'Massima °C', bloccata, numero: true)),
                  ]),
                ]),
                _elenco('Imprese e operai', _operai, 'operaio', bloccata, const {
                  'impresa': 'Impresa', 'qualifica': 'Qualifica', 'numero': 'N.',
                }),
                _elenco('Mezzi e attrezzature', _mezzi, 'mezzo', bloccata, const {
                  'descrizione': 'Mezzo o attrezzatura', 'impresa': 'Impresa', 'numero': 'N.',
                }),
                _elenco('Lavorazioni', _lavorazioni, 'lavorazione', bloccata, const {
                  'testo': 'Che cosa si è fatto', 'luogo': 'Dove (piano, locale)',
                }),
                _sezione('Forniture e disposizioni', [
                  _testo('forniture', 'Forniture arrivate, con le fatture', bloccata, righe: 2),
                  _testo('disposizioni', 'Disposizioni e ordini di servizio', bloccata, righe: 2),
                  _testo('osservazioni', 'Osservazioni', bloccata, righe: 3),
                ]),
                _allegatiSezione(bloccata),
                if (elencoDi(_dati['segnalazioni']) case final nate when nate.isNotEmpty)
                  SegnalazioniDellaPagina(nate, apri: _apriSegnalazione, giorno: isoData(_data)),
                ExpansionTile(
                  key: const ValueKey('pagina-annotazioni'),
                  title: const Text('Altre annotazioni'),
                  subtitle: const Text('Circostanze, infortuni, verbali, sospensioni, varianti'),
                  shape: const Border(),
                  maintainState: true,
                  initiallyExpanded: annotazioniGiornale.keys.any((k) => _testi[k]!.text.isNotEmpty),
                  childrenPadding: const EdgeInsets.only(bottom: 12),
                  children: [
                    for (final e in annotazioniGiornale.entries)
                      Padding(padding: const EdgeInsets.only(top: 12), child: _testo(e.key, e.value, bloccata, righe: 1)),
                  ],
                ),
                _sezione('Chi tiene il giornale', [
                  _testo('compilato_da', 'Nome e cognome', bloccata),
                  SceltaBim(
                    etichetta: 'Ruolo',
                    tutti: 'Da indicare',
                    valore: _ruolo,
                    voci: ruoliCompilatore,
                    onCambia: bloccata
                        ? null
                        : (v) {
                            _ruolo = v;
                            _toccata();
                            setState(() {});
                          },
                  ),
                  if (_id == null)
                    CampoData(
                      etichetta: 'Giorno',
                      valore: _data,
                      onCambia: (d) {
                        if (d != null) setState(() => _data = d);
                      },
                    ),
                ]),
              ]),
            ),
          ),
        ),
      ),
      // sempre in vista, a portata di pollice
      Material(
        elevation: 4,
        color: tema.colorScheme.surface,
        child: SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            child: _chiusa
                ? Wrap(spacing: 8, runSpacing: 8, alignment: WrapAlignment.end, children: [
                    if (daVerificare)
                      AzioneModifica(
                        child: OutlinedButton.icon(
                          key: const ValueKey('pagina-verifica'),
                          onPressed: _verificaDl,
                          icon: const Icon(Icons.verified_outlined),
                          label: const Text('Verifica del DL'),
                        ),
                      ),
                    AzioneModifica(
                      child: FilledButton.icon(
                        key: const ValueKey('pagina-rettifica'),
                        onPressed: _rettifica,
                        icon: const Icon(Icons.edit_note),
                        label: const Text('Rettifica'),
                      ),
                    ),
                  ])
                : Row(children: [
                    Expanded(
                      child: AzioneModifica(
                        child: OutlinedButton.icon(
                          key: const ValueKey('pagina-chiudi'),
                          onPressed: _salvo ? null : _chiudiPagina,
                          icon: const Icon(Icons.lock_outline),
                          label: const Text('Chiudi pagina', maxLines: 1, overflow: TextOverflow.ellipsis),
                        ),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: AzioneModifica(
                        child: FilledButton.icon(
                          key: const ValueKey('pagina-salva'),
                          onPressed: _salvo ? null : _salva,
                          icon: const Icon(Icons.save_outlined),
                          label: Text(_salvo ? 'Attendi…' : 'Salva'),
                        ),
                      ),
                    ),
                  ]),
          ),
        ),
      ),
    ]);
  }

  Widget _sezione(String titolo, List<Widget> figli, {Widget? azione}) => Card(
        margin: const EdgeInsets.only(bottom: 12),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Row(children: [
              Expanded(child: Text(titolo, style: Theme.of(context).textTheme.titleSmall)),
              ?azione,
            ]),
            for (final f in figli) Padding(padding: const EdgeInsets.only(top: 10), child: f),
          ]),
        ),
      );

  Widget _testo(String campo, String etichetta, bool bloccata, {int righe = 1, bool numero = false}) => TextField(
        key: ValueKey('pagina-$campo'),
        controller: _testi[campo],
        readOnly: bloccata,
        minLines: righe,
        maxLines: numero ? 1 : righe + 4,
        keyboardType: numero ? const TextInputType.numberWithOptions(decimal: true, signed: true) : null,
        onChanged: (_) {
          _toccata();
          if (_segnalabili.containsKey(campo)) setState(() {}); // la bandierina compare con il testo
        },
        decoration: InputDecoration(
          labelText: etichetta,
          isDense: true,
          suffixIcon: !_segnalabili.containsKey(campo) || _testi[campo]!.text.trim().isEmpty
              ? null
              : _bandierina(_segnalabili[campo]!, '«$etichetta»'),
        ),
      );

  /// I testi da cui si apre una segnalazione: campo → parte della pagina (common/bim/giornale_segnalazioni.py).
  static final _segnalabili = {
    'disposizioni': 'disposizioni', 'osservazioni': 'osservazioni', for (final k in annotazioniGiornale.keys) k: 'annotazioni.$k',
  };

  Widget _elenco(String titolo, _Righe righe, String voce, bool bloccata, Map<String, String> campi) {
    Widget campo(int i, String c, {bool numero = false}) => TextField(
          key: ValueKey('$voce-$i-$c'),
          controller: righe.righe[i].$2[c],
          readOnly: bloccata,
          minLines: 1,
          maxLines: numero ? 1 : 4,
          keyboardType: numero ? TextInputType.number : null,
          onChanged: (_) => _toccata(),
          decoration: InputDecoration(labelText: campi[c], isDense: true),
        );
    final conNumero = campi.containsKey('numero');
    return _sezione(titolo, [
      if (righe.righe.isEmpty) const Text('Niente annotato.'),
      for (var i = 0; i < righe.righe.length; i++)
        LayoutBuilder(
          key: ObjectKey(righe.righe[i].$2),
          builder: (context, spazio) {
            final testi = [for (final c in campi.keys) if (c != 'numero') c];
            final togli = IconButton(
              tooltip: 'Togli la riga',
              icon: const Icon(Icons.close, size: 20),
              onPressed: () {
                righe.togli(i);
                _modificata = true;
                setState(() {});
              },
            );
            final segnala = voce == 'lavorazione' ? _bandierina('lavorazioni', 'questa lavorazione', riga: i) : null;
            final elementi = vociDi(righe.righe[i].$1['elementi']).length;
            final nota = elementi == 0 ? null : Text('$elementi elementi del modello collegati', style: Theme.of(context).textTheme.bodySmall);
            if (spazio.maxWidth >= 520) {
              return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Row(children: [
                  for (final c in testi) ...[Expanded(child: campo(i, c)), const SizedBox(width: 8)],
                  if (conNumero) SizedBox(width: 72, child: campo(i, 'numero', numero: true)),
                  ?segnala,
                  if (!bloccata) togli,
                ]),
                ?nota,
              ]);
            }
            // telefono: un campo per riga, il numero accanto al secondo
            return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Row(children: [Expanded(child: campo(i, testi[0])), ?segnala, if (!bloccata) togli]),
              const SizedBox(height: 8),
              Row(children: [
                Expanded(child: campo(i, testi[1])),
                if (conNumero) ...[const SizedBox(width: 8), SizedBox(width: 72, child: campo(i, 'numero', numero: true))],
              ]),
              ?nota,
              const SizedBox(height: 4),
            ]);
          },
        ),
      if (!bloccata)
        Align(
          alignment: Alignment.centerLeft,
          child: TextButton.icon(
            key: ValueKey('$voce-aggiungi'),
            onPressed: () {
              righe.aggiungi();
              _modificata = true;
              setState(() {});
            },
            icon: const Icon(Icons.add),
            label: const Text('Aggiungi riga'),
          ),
        ),
    ]);
  }

  Widget _allegatiSezione(bool bloccata) => _sezione(
        'Foto e allegati',
        [
          if (_allegati.isEmpty) const Text('Nessun allegato.'),
          if (_allegati.isNotEmpty)
            Wrap(spacing: 8, runSpacing: 8, children: [
              for (final a in _allegati)
                _Allegato(
                  key: ValueKey('allegato-${a['id']}'),
                  dati: a,
                  indirizzo: '$_indirizzo/allegati/${a['id']}',
                  togli: bloccata ? null : () => _togliAllegato(a),
                  segnala: _salvo ? null : () => _segnala('allegato', allegato: '${a['id']}'),
                ),
            ]),
        ],
        azione: bloccata
            ? null
            : TextButton.icon(
                key: const ValueKey('pagina-foto'),
                onPressed: _salvo ? null : _foto,
                icon: const Icon(Icons.add_a_photo_outlined),
                label: const Text('Aggiungi'),
              ),
      );
}

/// Un allegato: l'immagine piccola (un tocco la apre) o il nome del file da scaricare.
class _Allegato extends StatefulWidget {
  const _Allegato({super.key, required this.dati, required this.indirizzo, this.togli, this.segnala});

  final Riga dati;
  final String indirizzo;
  final VoidCallback? togli, segnala;

  @override
  State<_Allegato> createState() => _AllegatoState();
}

class _AllegatoState extends State<_Allegato> {
  Future<Uint8List>? _byte;

  bool get _immagine => const {'image/jpeg', 'image/png', 'image/webp'}.contains(widget.dati['tipo']);

  @override
  void initState() {
    super.initState();
    if (_immagine) _byte = apiDi(context).getBytes(widget.indirizzo);
  }

  @override
  Widget build(BuildContext context) {
    final nome = testoDi(widget.dati['nome']);
    return SizedBox(
      width: 140,
      child: Column(children: [
        if (_immagine)
          FutureBuilder<Uint8List>(
            future: _byte,
            builder: (context, s) => s.connectionState != ConnectionState.done
                ? const SizedBox(height: 90, child: Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento della foto')))
                : ImmagineByte(s.data, altezza: 90, descrizione: nome),
          )
        else
          IconButton(
            tooltip: 'Apri $nome',
            icon: const Icon(Icons.description_outlined, size: 40),
            onPressed: () => salvaFile(apiDi(context), widget.indirizzo, nome),
          ),
        Row(children: [
          Expanded(child: Text(nome, maxLines: 1, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.bodySmall)),
          AzioneModifica(
            child: IconButton(
              tooltip: 'Apri una segnalazione da $nome',
              visualDensity: VisualDensity.compact,
              icon: const Icon(Icons.flag_outlined, size: 16),
              onPressed: widget.segnala,
            ),
          ),
          if (widget.togli != null)
            IconButton(tooltip: 'Togli $nome', icon: const Icon(Icons.close, size: 16), onPressed: widget.togli),
        ]),
      ]),
    );
  }
}
