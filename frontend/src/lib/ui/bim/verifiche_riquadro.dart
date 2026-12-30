import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_bim.dart';
import 'classi_it.dart';
import 'comuni_bim.dart';
import 'esito_ids.dart';
import 'gruppi_esiti.dart';
import 'modulo_verifiche.dart';
import 'ricontrolla.dart';
import 'stato_bim.dart';
import 'vista_bim.dart';

const tipiVerifica = <String, String>{
  'clash': 'Interferenze',
  'ids': 'IDS',
  'confronto': 'Confronto fra versioni',
  'dati': 'Controllo dei dati',
};

const statiEsito = <String, String>{
  'nuovo': 'Nuovo',
  'accettato': 'Accettato',
  'risolto': 'Risolto',
  'ignorato': 'Ignorato',
};

IconData _icona(Object? tipo) => switch (tipo) {
      'clash' => Icons.join_inner,
      'ids' => Icons.fact_check_outlined,
      'confronto' => Icons.compare_outlined,
      _ => Icons.account_tree_outlined,
    };

/// Il riquadro delle verifiche: l'elenco della sede e, scelta una verifica, i suoi esiti.
class RiquadroVerifiche extends StatefulWidget {
  const RiquadroVerifiche({super.key, required this.controllo, this.suMostra, this.verifica, this.indietro});

  /// Solo gli esiti di questa verifica (aperta da una matrice), con [indietro] per tornarci.
  final String? verifica;
  final VoidCallback? indietro;

  final ControlloVistaBim controllo;

  /// Un elemento è stato evidenziato nel modello.
  final VoidCallback? suMostra;

  @override
  State<RiquadroVerifiche> createState() => RiquadroVerificheState();
}

class RiquadroVerificheState extends State<RiquadroVerifiche> {
  String? _sede;
  List<Riga>? _verifiche;
  Object? _errore;
  String? _tipo;
  String? _aperta;

  /// La verifica appena avviata: quando è finita i suoi esiti si aprono da soli.
  String? _seguita;
  Set<String>? _note; // le verifiche che c'erano prima di avviarne una
  Timer? _timer;
  Timer? _attesaNuova;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final sede = context.watch<StatoBim>().sedeId;
    if (sede != _sede) {
      _sede = sede;
      _verifiche = null;
      _aperta = null;
      ricarica();
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    _attesaNuova?.cancel();
    super.dispose();
  }

  /// Dopo un IDS eseguito nel modello: chi lo ha fatto può salvarlo da lì. Si guarda ogni 5 secondi, per due minuti.
  void aspettaNuova() {
    _attesaNuova?.cancel();
    final prima = _verifiche?.length ?? 0;
    _attesaNuova = Timer.periodic(const Duration(seconds: 5), (t) {
      if (t.tick > 24 || (_verifiche?.length ?? 0) > prima) return t.cancel();
      ricarica();
    });
  }

  void segui(String id) {
    _seguita = id;
    ricarica();
  }

  void _apriSeFinita(List<Riga> verifiche) {
    final note = _note;
    if (note != null) {
      final nuova = verifiche.where((v) => !note.contains('${v['id']}') && const {'clash', 'confronto'}.contains(v['tipo'])).firstOrNull;
      if (nuova != null) {
        _seguita = '${nuova['id']}';
        _note = null;
      }
    }
    final v = verifiche.where((v) => '${v['id']}' == _seguita).firstOrNull;
    if (v == null || inLavorazioneVerifica(v)) return;
    if (v['stato'] == 'pronto' && _aperta == null) _aperta = _seguita;
    _seguita = null;
  }

  Future<void> ricarica() async {
    _timer?.cancel();
    final sede = _sede;
    if (sede == null || widget.verifica != null) return;
    try {
      final r = elencoDi(await apiDi(context).get('$percorsoBim/verifiche', query: {'sede_id': sede}), 'verifiche');
      if (!mounted || sede != _sede) return;
      setState(() {
        _verifiche = r;
        _errore = null;
        _apriSeFinita(r);
      });
      // solo se il worker sta lavorando
      if (r.any(inLavorazioneVerifica)) _timer = Timer(const Duration(seconds: 4), ricarica);
    } catch (e) {
      if (mounted && sede == _sede) setState(() => _errore = e);
    }
  }

  Future<void> _nuova(String tipo) async {
    final apri = switch (tipo) {
      'clash' => apriNuovoClash,
      'confronto' => apriNuovoConfronto,
      _ => apriControlloDati,
    };
    final prima = {for (final v in _verifiche ?? const <Riga>[]) '${v['id']}'};
    final fatto = await apri(context);
    if (fatto && mounted) {
      if (tipo != 'dati') _note = prima;
      mostraMessaggio(context, tipo == 'dati' ? 'Controllo salvato fra le verifiche' : 'Verifica avviata');
      ricarica();
    }
  }

  Future<void> _ripeti(Riga v, {bool soloCambiati = false}) async {
    try {
      final fatta = await ripetiVerifica(context, v, soloCambiati: soloCambiati);
      if (fatta && mounted) {
        mostraMessaggio(context, 'Verifica avviata');
        setState(() => _aperta = null);
        ricarica();
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _elimina(Riga v) async {
    if (!await conferma(context, 'Eliminare «${v['titolo']}»?', 'Si perdono gli esiti; le segnalazioni già create restano.')) {
      return;
    }
    if (!mounted) return;
    try {
      await apiDi(context).delete('$percorsoBim/verifiche/${v['id']}');
      ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (widget.verifica case final id?) {
      return EsitiVerifica(key: ValueKey('esiti-$id'), id: id, controllo: widget.controllo, suMostra: widget.suMostra,
          indietro: widget.indietro ?? () {}); // fmt: skip
    }
    if (_aperta != null) {
      return EsitiVerifica(
        key: ValueKey('esiti-$_aperta'),
        id: _aperta!,
        controllo: widget.controllo,
        suMostra: widget.suMostra,
        indietro: () => setState(() => _aperta = null),
        suSoloCambiati: (v) => _ripeti(v, soloCambiati: true),
      );
    }
    final tema = Theme.of(context);
    final v = _verifiche;
    final visibili = [for (final x in v ?? const <Riga>[]) if (_tipo == null || x['tipo'] == _tipo) x];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 8, 8, 4),
        child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          AzioneModifica(
            child: MenuBim(
              key: const ValueKey('verifica-nuova'),
              testo: 'Nuova verifica',
              icona: Icons.add,
              voci: const {
                'clash': 'Interferenze fra elementi',
                'confronto': 'Confronto fra due versioni',
                'dati': 'Controllo dell\'ontologia',
              },
              onScelta: _nuova,
            ),
          ),
          MenuBim(
            key: const ValueKey('verifica-tipo'),
            testo: _tipo == null ? 'Tutti i tipi' : tipiVerifica[_tipo]!,
            icona: Icons.filter_list,
            voci: const {'': 'Tutti i tipi', ...tipiVerifica},
            onScelta: (t) => setState(() => _tipo = t.isEmpty ? null : t),
          ),
          IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh, size: 20), onPressed: ricarica),
          ScaricaTabella.mappe(titolo: 'Verifiche dei modelli', compatto: true, elenco: visibili, colonne: {
            'Verifica': 'titolo',
            'Tipo': (x) => tipiVerifica[x['tipo']] ?? x['tipo'],
            'Stato': (x) => testoDi(x['stato']).replaceAll('_', ' '),
            'Esito': (x) => x['stato'] == 'errore' ? x['errore'] : riepilogoVerifica(oggettoDi(x)),
            'Data': (x) => dataOra(x['creato_il']),
          }),
        ]),
      ),
      Expanded(
        child: _errore != null && v == null
            ? Center(
                child: Column(mainAxisSize: MainAxisSize.min, children: [
                  Padding(padding: const EdgeInsets.all(12), child: Text('$_errore', textAlign: TextAlign.center)),
                  TextButton.icon(onPressed: ricarica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
                ]),
              )
            : v == null
                ? const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'))
                : ListView(children: [
                    if (visibili.isEmpty)
                      Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(children: [
                          const Text('Nessuna verifica eseguita su questa sede.', textAlign: TextAlign.center),
                          const SizedBox(height: 12),
                          AzioneModifica(
                            child: FilledButton.icon(
                              key: const ValueKey('verifica-cerca-interferenze'),
                              onPressed: () => _nuova('clash'),
                              icon: const Icon(Icons.join_inner),
                              label: const Text('Cerca le interferenze'),
                            ),
                          ),
                          const SizedBox(height: 12),
                          const Text('Gli IDS si eseguono dalla scheda «IDS» o nel modello: «Verifica», poi «IDS».', textAlign: TextAlign.center),
                        ]),
                      ),
                    for (final x in visibili) _riga(tema, x),
                  ]),
      ),
    ]);
  }

  Widget _riga(ThemeData tema, Riga v) {
    final inCorso = inLavorazioneVerifica(v);
    final errore = v['stato'] == 'errore';
    return ListTile(
      key: ValueKey('verifica-${v['id']}'),
      leading: inCorso
          ? const SizedBox(width: 24, height: 24, child: CircularProgressIndicator(strokeWidth: 2, semanticsLabel: 'In corso'))
          : Icon(errore ? Icons.error_outline : _icona(v['tipo']), color: errore ? tema.colorScheme.error : null),
      title: Text(testoDi(v['titolo'])),
      subtitle: Text([
        tipiVerifica[v['tipo']] ?? testoDi(v['tipo']),
        if (inCorso) v['stato'] == 'in_coda' ? 'in coda' : 'in corso' else if (errore) testoDi(v['errore']) else riepilogoVerifica(v),
        dataOra(v['creato_il']),
      ].where((x) => x.isNotEmpty).join(' · ')),
      trailing: AzioneModifica(
        child: Row(mainAxisSize: MainAxisSize.min, children: [
          if (v['stato'] == 'pronto' && v['tipo'] == 'clash')
            IconButton(
              tooltip: 'Ripeti sulle ultime versioni, tenendo gli stati già dati',
              icon: const Icon(Icons.replay, size: 20),
              onPressed: () => _ripeti(v),
            ),
          IconButton(tooltip: 'Elimina la verifica', icon: const IconaElimina(size: 20), onPressed: () => _elimina(v)),
        ]),
      ),
      onTap: inCorso || errore ? null : () => setState(() => _aperta = '${v['id']}'),
    );
  }
}

bool inLavorazioneVerifica(Riga v) => const {'in_coda', 'in_corso'}.contains(v['stato']);

/// Gli esiti di una verifica in una frase, coi numeri che dà il server.
String riepilogoVerifica(Riga v) {
  final r = oggettoDi(v['riepilogo']);
  num? n(String k) => r[k] is num ? r[k] as num : null;
  final parti = switch (v['tipo']) {
    'clash' => [
        if (n('trovati') != null) '${conta(n('trovati'), 'interferenza', 'interferenze')}${r['parziale'] == true ? ' fra gli elementi cambiati' : ''}',
        if (n('elementi_cambiati') != null) conta(n('elementi_cambiati'), 'elemento cambiato', 'elementi cambiati'),
        if ((n('riportate') ?? 0) > 0) '${n('riportate')} riportate dal controllo di prima, fra elementi rimasti uguali',
        if (n('coppie_provate') != null) conta(n('coppie_provate'), 'coppia provata', 'coppie provate'),
        if (r['troncato'] == true) 'elenco troncato: restringi le classi',
        if (n('nuovi') != null) '${conta(n('nuovi'), 'nuova', 'nuove')} rispetto a prima',
        if (n('spariti') != null) '${n('spariti')} non ci sono più',
      ],
    'ids' => [
        if (n('superate') != null) conta(n('superate'), 'specifica superata', 'specifiche superate'),
        if (n('non_superate') != null) conta(n('non_superate'), 'non superata', 'non superate'),
        if ((n('non_eseguite') ?? 0) > 0) conta(n('non_eseguite'), 'non eseguita', 'non eseguite'),
        if (n('elementi_falliti') != null) conta(n('elementi_falliti'), 'elemento da correggere', 'elementi da correggere'),
      ],
    'confronto' => [
        for (final (k, uno) in const [('aggiunti', 'aggiunto'), ('tolti', 'tolto'), ('modificati', 'modificato')]) if (n(k) != null) conta(n(k), uno, k),
      ],
    // controllo dei codici di locali e asset (codici.dart)
    _ when r['controllo'] == 'codici' => [
        conta(n('elementi'), 'elemento da codificare', 'elementi da codificare'),
        '${n('da_correggere') ?? 0} da correggere',
        for (final e in oggettoDi(r['per_tipo']).entries) '${e.key}: ${e.value}',
        if (n('nuovi') != null) '${n('nuovi')} nuovi rispetto a prima',
      ],
    _ => [
        if (n('elementi') != null) conta(n('elementi'), 'elemento', 'elementi'),
        if (n('non_coperti') != null) '${n('non_coperti')} non descritti',
        if (n('mancanze') != null) '${n('mancanze')} proprietà da correggere',
      ],
  };
  return parti.join(', ');
}

/// Un menu compatto sopra il modello: le voci stanno in un PointerInterceptor, altrimenti l'iframe prenderebbe i clic.
/// Il contenuto prende il clic su tutta la riga: dove non c'è testo lo riceverebbe l'intercettore e la voce non risponderebbe.
class MenuBim extends StatelessWidget {
  const MenuBim({super.key, required this.testo, required this.icona, required this.voci, required this.onScelta});

  final String testo;
  final IconData icona;
  final Map<String, String> voci;
  final ValueChanged<String> onScelta;

  @override
  Widget build(BuildContext context) => PopupMenuButton<String>(
        tooltip: testo,
        onSelected: onScelta,
        itemBuilder: (_) => [
          for (final v in voci.entries)
            voceMenu(v.key, v.value),
        ],
        child: IgnorePointer(
          child: OutlinedButton.icon(onPressed: () {}, icon: Icon(icona, size: 18), label: Text(testo)),
        ),
      );
}

/// La misura di un'interferenza in parole (le stesse di common/bim/verifiche.py): negativa = quanto si compenetrano.
String misuraClash(Riga e) {
  if (e['tipo'] == 'duplicati') return 'sono uno sull\'altro';
  final d = e['distanza_mm'];
  if (d is! num) return '';
  final n = '${e['approssimata'] == true ? 'circa ' : ''}'
      '${d.abs().toStringAsFixed(1).replaceAll('.', ',').replaceFirst(RegExp(r',0$'), '')}';
  if (n == '0' || n == 'circa 0') return 'si toccano';
  return d < 0 ? 'si compenetrano di $n mm' : 'a $n mm';
}

/// Un esito in parole: titolo, dettaglio ed elementi da evidenziare nel modello.
typedef EsitoLeggibile = ({String titolo, String dettaglio, List<Map<String, Object?>> elementi});

EsitoLeggibile leggiEsito(Riga e, List<Object?> versioni) {
  String nome(Riga x) => [nomeClasse(x['classe']), testoDi(x['nome'])].where((s) => s.isNotEmpty).join(' ');
  Map<String, Object?>? elemento(Riga x) {
    final guid = testoDi(x['guid'] ?? x['ifc_guid']);
    if (guid.isEmpty) return null;
    final m = x['versione'] ?? x['versione_id'] ?? x['modello'];
    // il servizio numera i modelli nell'ordine delle versioni della verifica
    final versione = m is num && m.toInt() < versioni.length ? versioni[m.toInt()] : (m ?? versioni.lastOrNull);
    return {'versione': '$versione', 'guid': guid};
  }

  if (e['a'] is Map || e['b'] is Map) {
    final a = oggettoDi(e['a']), b = oggettoDi(e['b']);
    return (
      titolo: '${nome(a)} – ${nome(b)}',
      dettaglio: misuraClash(e),
      elementi: [?elemento(a), ?elemento(b)],
    );
  }
  final motivi = testoDi(e['motivo']).isNotEmpty ? testoDi(e['motivo']) : vociDi(e['motivi']).join('; ');
  final cambi = vociDi(e['campi']);
  final campi = {
    for (final c in cambi.take(4))
      if (c is Map)
        // posizione e forma sono numeri che da soli non dicono niente: si vedono nel modello
        c['campo'] == 'box' || '${c['campo']}'.startsWith('geometria')
            ? 'posizione o forma'
            : '${'${c['campo']}'.replaceFirst('pset.', '').replaceFirst('quantita.', '')}: ${c['prima'] ?? '–'} → ${c['dopo'] ?? '–'}',
    if (cambi.length > 4) 'altri ${cambi.length - 4} campi',
  }.join('; ');
  return (
    titolo: nome(e).isEmpty ? testoDi(e['titolo'] ?? e['chiave']) : nome(e),
    dettaglio: [
      testoDi(e['tipo']).replaceAll('_', ' '),
      testoDi(e['specifica']),
      [testoDi(e['pset']), testoDi(e['proprieta'])].where((x) => x.isNotEmpty).join('.'),
      motivi,
      campi,
    ].where((x) => x.isNotEmpty).join(' · '),
    elementi: [?elemento(e)],
  );
}

/// Gli esiti di una verifica: filtri, vai al modello, accetta/ignora/risolto con nota, segnalazioni BCF.
class EsitiVerifica extends StatefulWidget {
  const EsitiVerifica({super.key, required this.id, required this.controllo, required this.indietro, this.suMostra, this.suSoloCambiati});

  /// Riprova solo gli elementi cambiati con le ultime versioni dei modelli (null: lo fa la matrice).
  final ValueChanged<Riga>? suSoloCambiati;

  final String id;
  final ControlloVistaBim controllo;
  final VoidCallback indietro;
  final VoidCallback? suMostra;

  @override
  State<EsitiVerifica> createState() => _EsitiVerificaState();
}

class _EsitiVerificaState extends State<EsitiVerifica> {
  Riga? _verifica;
  List<Riga> _esiti = const [];
  Object? _errore;
  String? _stato = 'nuovo';
  final _q = TextEditingController();
  final Set<String> _scelti = {};
  String? _inVista;
  String? _criterio; // null: senza gruppi
  bool _inCorso = false;

  @override
  void initState() {
    super.initState();
    _carica(primo: true);
  }

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  Future<void> _carica({bool primo = false}) async {
    try {
      final v = oggettoDi(await apiDi(context).get('$percorsoBim/verifiche/${widget.id}'));
      if (!mounted) return;
      setState(() {
        _verifica = v;
        // gli IDS mandano anche gli elementi a posto: qui servono quelli da guardare
        _esiti = [for (final e in elencoDi(v['esiti'], 'esiti')) if (e['superato'] != true) e];
        _errore = null;
        // se sono già stati guardati tutti, l'elenco non nasce vuoto
        if (primo && !_esiti.any((e) => _statoDi(e) == 'nuovo')) _stato = null;
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  static String _statoDi(Riga e) => '${e['stato'] ?? 'nuovo'}';

  Future<void> _segna(List<Riga> esiti, String stato) async {
    final nota = TextEditingController(text: esiti.length == 1 ? testoDi(esiti.first['nota']) : '');
    final api = apiDi(context);
    final ok = await apriModulo(
      context,
      titolo: esiti.length == 1 ? 'Segna come ${statiEsito[stato]!.toLowerCase()}' : '${esiti.length} esiti: ${statiEsito[stato]!.toLowerCase()}',
      larghezza: 460,
      contenuto: (context, _) => LiberaAllaFine([nota],
          child: TextField(
            key: const ValueKey('esito-nota'),
            controller: nota,
            minLines: 2,
            maxLines: 5,
            decoration: const InputDecoration(labelText: 'Nota (facoltativa)'),
          )),
      salva: () async {
        final testo = nota.text.trim();
        final esiti1 = '$percorsoBim/verifiche/${widget.id}/esiti';
        if (esiti.length == 1) {
          await api.put('$esiti1/${Uri.encodeComponent('${esiti.first['chiave']}')}', {'stato': stato, 'nota': testo.isEmpty ? null : testo});
        } else {
          // una nota vuota non toglie quelle già scritte
          await api.put(esiti1, {'chiavi': [for (final e in esiti) '${e['chiave']}'], 'stato': stato, if (testo.isNotEmpty) 'nota': testo});
        }
      },
    );
    if (ok && mounted) {
      _scelti.clear();
      _carica();
    }
  }

  Future<void> _segnala(List<Riga> esiti) async {
    setState(() => _inCorso = true);
    try {
      await apiDi(context).post('$percorsoBim/verifiche/${widget.id}/segnalazioni', {
        'chiavi': [for (final e in esiti) '${e['chiave']}'],
      });
      if (!mounted) return;
      mostraMessaggio(context, esiti.length == 1 ? 'Segnalazione creata: è in Cantiere e BCF' : '${esiti.length} segnalazioni create');
      _scelti.clear();
      await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _inCorso = false);
    }
  }

  Future<void> _ricontrolla(List<Riga> esiti) async {
    if (await apriRicontrollo(context, verifica: widget.id, chiavi: [for (final e in esiti) '${e['chiave']}']) && mounted) {
      _scelti.clear();
      _carica();
    }
  }

  void _mostra(Riga e, List<Object?> versioni) {
    setState(() => _inVista = '${e['chiave']}');
    _evidenzia(leggiEsito(e, versioni).elementi);
  }

  void _evidenzia(List<Map<String, Object?>> elementi, [List<List<Map<String, Object?>>>? insiemi]) {
    if (elementi.isEmpty) return;
    final aperti = {for (final m in context.read<StatoBim>().aperti) m.versione};
    final messaggio = {'tipo': 'evidenzia', 'elementi': elementi, 'gruppi': ?insiemi, 'zoom': true};
    if (!elementi.any((x) => aperti.contains(x['versione']))) {
      _apriEMostra(messaggio);
      return;
    }
    widget.controllo.invia(messaggio);
    widget.suMostra?.call();
  }

  /// I modelli della verifica non sono aperti: si aprono da soli, e l'elemento si evidenzia quando sono caricati.
  Future<void> _apriEMostra(Map<String, Object?> messaggio) async {
    final stato = context.read<StatoBim>();
    try {
      final modelli = await ApiBim(apiDi(context)).conVersioni(stato.sedeId!, vociDi(_verifica?['versioni']));
      if (!mounted) return;
      if (modelli.isEmpty) return mostraMessaggio(context, 'I modelli di questa verifica non ci sono più: gli elementi non si possono mostrare.');
      stato.mostraNelModello([messaggio], modelli: modelli, scheda: 'Verifica progetto');
      widget.suMostra?.call();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final v = _verifica;
    final intestazione = Row(children: [
      IconButton(tooltip: 'Torna alle verifiche', icon: const Icon(Icons.arrow_back), onPressed: widget.indietro),
      Expanded(child: Text(testoDi(v?['titolo']), style: tema.textTheme.titleSmall, maxLines: 2, overflow: TextOverflow.ellipsis)),
      if (widget.suSoloCambiati case final su? when v?['tipo'] == 'clash')
        AzioneModifica(
          child: IconButton(
            key: const ValueKey('esiti-cambiati'),
            tooltip: 'Riprova solo gli elementi cambiati con le ultime versioni; il resto si riporta da qui',
            icon: const Icon(Icons.difference_outlined, size: 20),
            onPressed: () => su(v!),
          ),
        ),
    ]);
    if (v == null) {
      return Column(children: [
        intestazione,
        Expanded(
          child: Center(
            child: _errore == null
                ? const CircularProgressIndicator(semanticsLabel: 'Caricamento in corso')
                : Column(mainAxisSize: MainAxisSize.min, children: [
                    Text('$_errore', textAlign: TextAlign.center),
                    TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
                  ]),
          ),
        ),
      ]);
    }
    final versioni = vociDi(v['versioni']);
    final cerca = _q.text.trim().toLowerCase();
    final visibili = [
      for (final e in _esiti)
        if (_stato == null || _statoDi(e) == _stato)
          if (cerca.isEmpty || '${leggiEsito(e, versioni).titolo} ${leggiEsito(e, versioni).dettaglio}'.toLowerCase().contains(cerca)) e,
    ];
    final scelti = [for (final e in visibili) if (_scelti.contains('${e['chiave']}')) e];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      intestazione,
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 0, 12, 4),
        child: Text(riepilogoVerifica(v), style: tema.textTheme.bodySmall),
      ),
      if (v['tipo'] == 'ids') SpecificheIds(oggettoDi(v['riepilogo'])),
      for (final a in vociDi(oggettoDi(v['riepilogo'])['avvisi']).take(3))
        if (!testoDi(a).contains('esaminate per campioni')) // detto qui sotto
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 0, 12, 4),
            child: Text(testoDi(a), style: tema.textTheme.bodySmall?.copyWith(color: Colors.orange.shade900)),
          ),
      if (oggettoDi(v['riepilogo'])['incerte'] case final num n when n > 0)
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 0, 12, 4),
          child: Text(
            n == 1
                ? '1 contatto complesso esaminato a campione: controllalo a mano'
                : '$n contatti complessi esaminati a campione: controllali a mano',
            key: const ValueKey('esiti-incerte'),
            style: tema.textTheme.bodySmall?.copyWith(color: Colors.orange.shade900),
          ),
        ),
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 0, 12, 4),
        child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          if (v['tipo'] == 'clash' && _esiti.length > 1)
            MenuBim(
              key: const ValueKey('esiti-raggruppa'),
              testo: _criterio == null ? 'Senza gruppi' : criteriGruppi[_criterio]!,
              icona: Icons.workspaces_outline,
              voci: const {'': 'Senza gruppi', ...criteriGruppi},
              onScelta: (c) => setState(() {
                _criterio = c.isEmpty ? null : c;
                _scelti.clear();
              }),
            ),
          if (_criterio == null) SizedBox(
            width: 170,
            child: TextField(
              controller: _q,
              onChanged: (_) => setState(() {}),
              decoration: const InputDecoration(labelText: 'Filtra', isDense: true, prefixIcon: Icon(Icons.search, size: 18)),
            ),
          ),
          MenuBim(
            key: const ValueKey('esiti-stato'),
            testo: _stato == null ? 'Tutti gli stati' : 'Stato: ${statiEsito[_stato]!}',
            icona: Icons.filter_list,
            voci: const {'': 'Tutti gli stati', ...statiEsito},
            onScelta: (s) => setState(() {
              _stato = s.isEmpty ? null : s;
              _scelti.clear();
            }),
          ),
          if (_criterio == null) Text('${visibili.length} di ${_esiti.length}', style: tema.textTheme.bodySmall),
          if (_criterio == null) ScaricaTabella.mappe(titolo: 'Esiti ${testoDi(v['titolo'])}', compatto: true, elenco: visibili, colonne: {
            'Esito': (e) => leggiEsito(oggettoDi(e), versioni).titolo,
            'Dettaglio': (e) => leggiEsito(oggettoDi(e), versioni).dettaglio,
            'Elementi': (e) => [for (final x in leggiEsito(oggettoDi(e), versioni).elementi) x['guid']],
            'Stato': (e) => statiEsito[_statoDi(oggettoDi(e))] ?? _statoDi(oggettoDi(e)),
            'Nota': 'nota',
            'Segnalazione': (e) => testoDi(e['segnalazione_id']).isEmpty ? '' : 'creata',
          }),
        ]),
      ),
      if (_criterio case final criterio?) Expanded(
        child: GruppiEsiti(
          verifica: widget.id,
          criterio: criterio,
          stato: _stato,
          esiti: _esiti,
          versioni: versioni,
          riga: (e) => _riga(tema, e, versioni, conScelta: false),
          suMostra: _evidenzia,
          suSegna: _segna,
          suRicontrolla: _ricontrolla,
          cambiati: _carica,
        ),
      ) else Expanded(
        child: visibili.isEmpty
            ? Center(
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Text(_esiti.isEmpty ? 'Nessun problema trovato da questa verifica.' : 'Nessun esito con questi filtri.',
                      textAlign: TextAlign.center),
                ),
              )
            : ListView.builder(
                itemCount: visibili.length,
                itemBuilder: (context, i) => _riga(tema, visibili[i], versioni),
              ),
      ),
      // sotto l'elenco, come in «Modelli»: sopra, alla prima scelta le righe scenderebbero sotto il puntatore
      if (scelti.isNotEmpty)
        Material(
          color: tema.colorScheme.primaryContainer,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8),
            child: Wrap(crossAxisAlignment: WrapCrossAlignment.center, children: [
              Text('${scelti.length} scelti'),
              for (final (s, t) in const [('accettato', 'Accetta'), ('ignorato', 'Ignora'), ('risolto', 'Risolto')])
                AzioneModifica(child: TextButton(onPressed: _inCorso ? null : () => _segna(scelti, s), child: Text(t))),
              if (v['tipo'] == 'clash')
                AzioneModifica(
                  child: TextButton(
                    key: const ValueKey('esiti-ricontrolla'),
                    onPressed: _inCorso ? null : () => _ricontrolla(scelti),
                    child: const Text('Ricontrolla'),
                  ),
                ),
              AzioneModifica(
                child: TextButton.icon(
                  key: const ValueKey('esiti-segnala'),
                  onPressed: _inCorso ? null : () => _segnala(scelti),
                  icon: const Icon(Icons.add_comment_outlined, size: 18),
                  label: const Text('Crea segnalazione BCF'),
                ),
              ),
            ]),
          ),
        ),
    ]);
  }

  Widget _riga(ThemeData tema, Riga e, List<Object?> versioni, {bool conScelta = true}) {
    final chiave = '${e['chiave']}';
    final l = leggiEsito(e, versioni);
    final stato = _statoDi(e);
    return ListTile(
      key: ValueKey('esito-$chiave'),
      dense: true,
      selected: _inVista == chiave,
      selectedTileColor: tema.colorScheme.primaryContainer.withValues(alpha: 0.5),
      leading: !conScelta ? null : Checkbox(
        semanticLabel: 'Scegli ${l.titolo}',
        value: _scelti.contains(chiave),
        onChanged: (v) => setState(() => v == true ? _scelti.add(chiave) : _scelti.remove(chiave)),
      ),
      title: Text(l.titolo),
      subtitle: Text([
        l.dettaglio,
        if (stato != 'nuovo') statiEsito[stato] ?? stato,
        testoDi(e['nota']),
        if (e['riportata'] == true) 'non riprovata: elementi rimasti uguali',
        if (testoDi(e['segnalazione_id']).isNotEmpty) 'segnalazione creata',
      ].where((x) => x.isNotEmpty).join(' · ')),
      trailing: AzioneModifica(
        child: PopupMenuButton<String>(
          tooltip: 'Azioni sull\'esito',
          onSelected: (v) => switch (v) {
            'bcf' => _segnala([e]),
            'ricontrolla' => _ricontrolla([e]),
            _ => _segna([e], v),
          },
          itemBuilder: (_) => [
            for (final (valore, testo) in const [
              ('accettato', 'Accetta'),
              ('ignorato', 'Ignora'),
              ('risolto', 'Risolto'),
              ('nuovo', 'Riporta a nuovo'),
              ('bcf', 'Crea segnalazione BCF'),
              ('ricontrolla', 'Ricontrolla sulle ultime versioni'),
            ])
              if (valore != stato && (valore != 'ricontrolla' || _verifica?['tipo'] == 'clash'))
                voceMenu(valore, testo),
          ],
        ),
      ),
      onTap: () => _mostra(e, versioni),
    );
  }
}
