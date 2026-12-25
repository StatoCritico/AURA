import 'package:flutter/material.dart';

import '../atti/filtro_rup.dart';
import '../comuni.dart';
import '../scarica_tabella.dart';
import 'bozza_editor_page.dart';
import 'nuovo_atto.dart';
import '../permessi.dart';

/// Testo breve dell'avanzamento di una bozza (0 = domande iniziali, 1-4 = fasi, 5 = verifica).
/// Avanzamento dai dati inseriti: fasi senza dati mancanti (null = domande da completare).
String avanzamentoBozza(Map<String, dynamic> b) {
  final complete = b['fasi_complete'] as int?;
  final totali = (b['fasi_totali'] as int?) ?? 0;
  if (complete == null) return 'domande iniziali da completare';
  if (complete >= totali) return 'dati completi';
  return '$complete fasi su $totali complete';
}

/// "I miei atti" (AURA; era "Le mie bozze"): gli atti dell'utente, filtrabili per RUP e per
/// contratto (o solo quelli liberi), con "Nuovo atto" per un contratto o libero. [contrattoId]
/// preimposta il filtro e il contratto del nuovo atto (ingresso da Contratti).
///
/// Il filtro per RUP (FiltroRup) lo configura il server: Admin e Amministrativi vedono gli atti
/// di tutti e scelgono il RUP ("Tutti" predefinito); un RUP ha il filtro bloccato su di sé;
/// gli altri gruppi vedono solo i propri atti.
class BozzePage extends StatefulWidget {
  const BozzePage({super.key, this.contrattoId});

  final String? contrattoId;

  @override
  State<BozzePage> createState() => _BozzePageState();
}

/// Nome con cui il resto dell'app può riferirsi alla pagina.
typedef MieiAttiPage = BozzePage;

class _BozzePageState extends State<BozzePage> {
  late Future<List<dynamic>> _bozze;
  final _cerca = TextEditingController();
  // filtro: null = tutti, 'libero' = senza contratto, altrimenti id del contratto
  late String? _filtroContratto = widget.contrattoId;
  List<Map<String, dynamic>> _contratti = [];
  // filtro per RUP: configurazione del server (null finché non arriva) ed e-mail scelta (null = tutti)
  Map<String, dynamic>? _configRup;
  String? _filtroRup;

  @override
  void initState() {
    super.initState();
    _carica();
    _caricaContratti();
    _caricaFiltroRup();
  }

  Future<void> _caricaFiltroRup() async {
    try {
      final r = await apiDi(context).get('/api/v1/atti/filtro-rup') as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _configRup = r;
        _filtroRup = FiltroRup.valoreIniziale(r);
      });
    } catch (_) {
      // API precedente: niente filtro per RUP, l'elenco resta quello di sempre
    }
  }

  /// Contratti del filtro: con un RUP scelto, solo i suoi.
  List<Map<String, dynamic>> get _contrattiFiltrati {
    final rup = _filtroRup?.toLowerCase();
    if (rup == null) return _contratti;
    return _contratti.where((c) => (c['rup_email'] as String?)?.toLowerCase() == rup).toList();
  }

  @override
  void dispose() {
    _cerca.dispose();
    super.dispose();
  }

  Future<void> _caricaContratti() async {
    try {
      final r = await apiDi(context).get('/api/v1/atti/contratti') as Map<String, dynamic>;
      if (mounted) setState(() => _contratti = (r['contratti'] as List).cast<Map<String, dynamic>>());
    } catch (_) {
      // senza contratti resta il filtro "tutti / liberi"
    }
  }

  void _carica() {
    setState(() {
      _bozze = apiDi(context).get('/api/v1/bozze', query: {
        'q': _cerca.text.trim(),
        'contratto_id': ?_filtroContratto,
        'rup': ?_filtroRup,
      }).then((v) => v as List<dynamic>);
    });
  }

  Future<void> _apri(String id) async {
    await Navigator.of(context).push(MaterialPageRoute(builder: (_) => BozzaEditorPage(bozzaId: id)));
    _carica();
  }

  /// "Nuovo atto": contratto (o libero), fase, modello, codice e cartella; poi l'editor.
  Future<void> _nuova() async {
    final contratto = _filtroContratto == 'libero' ? null : (_filtroContratto ?? widget.contrattoId);
    final b = await creaNuovoAtto(context, contrattoId: contratto);
    if (b == null || !mounted) return;
    final n = b['precompilati'] as int? ?? 0;
    if (n > 0) {
      mostraMessaggio(context, n == 1 ? 'Un dato è già compilato: controllalo' : '$n dati e risposte già compilati: controllali');
    }
    await _apri(b['id'] as String);
  }

  Future<void> _elimina(Map<String, dynamic> b) async {
    if (!await conferma(context, 'Eliminare l\'atto?',
        '${b['oggetto']}\n\nI documenti già salvati nella cartella restano.')) {
      return;
    }
    if (!mounted) return;
    try {
      await apiDi(context).delete('/api/v1/bozze/${b['id']}');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Widget _filtro() {
    final valori = <(String?, String)>[
      (null, 'Tutti gli atti'),
      ('libero', 'Atti liberi (senza contratto)'),
      for (final c in _contrattiFiltrati) (c['id'] as String, c['etichetta'] as String),
    ];
    // contratto preimpostato non (ancora) in elenco
    if (_filtroContratto != null && !valori.any((v) => v.$1 == _filtroContratto)) {
      valori.add((_filtroContratto, 'Contratto $_filtroContratto'));
    }
    return DropdownButtonFormField<String?>(
      key: ValueKey('filtro-$_filtroContratto-${_contratti.length}-$_filtroRup'),
      initialValue: _filtroContratto,
      isExpanded: true,
      decoration: const InputDecoration(prefixIcon: Icon(Icons.handshake_outlined), labelText: 'Contratto'),
      items: [
        for (final v in valori)
          DropdownMenuItem<String?>(value: v.$1, child: Text(v.$2, overflow: TextOverflow.ellipsis)),
      ],
      onChanged: (v) {
        _filtroContratto = v;
        _carica();
      },
    );
  }

  Widget _filtroPerRup() {
    final config = _configRup;
    if (config == null) return const SizedBox.shrink();
    return FiltroRup(
      configurazione: config,
      valore: _filtroRup,
      onChanged: (v) {
        _filtroRup = v;
        // il contratto scelto non è di questo RUP: si torna a tutti i contratti
        if (_filtroContratto != null &&
            _filtroContratto != 'libero' &&
            _contratti.isNotEmpty &&
            !_contrattiFiltrati.any((c) => c['id'] == _filtroContratto)) {
          _filtroContratto = null;
        }
        _carica();
      },
    );
  }

  /// Si può eliminare: lo dice il server (`eliminabile`, secondo la gestione della fase:
  /// Amministrativi, RUP o mista); con un'API precedente, i propri atti o tutti per l'amministratore.
  bool _eliminabile(Map<String, dynamic> b) =>
      (b['eliminabile'] as bool?) ?? (b['proprio'] != false || _configRup?['elimina_altrui'] == true);

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      floatingActionButton: AzioneModifica(child: FloatingActionButton.extended(
        onPressed: _nuova,
        icon: const Icon(Icons.add),
        label: const Text('Nuovo atto'),
      )),
      body: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(children: [
          LayoutBuilder(builder: (context, vincoli) {
            final cerca = TextField(
              controller: _cerca,
              decoration: const InputDecoration(prefixIcon: Icon(Icons.search), hintText: 'Cerca per oggetto'),
              onSubmitted: (_) => _carica(),
            );
            final aggiorna = Row(mainAxisSize: MainAxisSize.min, children: [
              IconButton(tooltip: 'Aggiorna', onPressed: _carica, icon: const Icon(Icons.refresh)),
              ScaricaTabella(
                titolo: 'Atti',
                compatto: true,
                intestazioni: const ['Oggetto', 'Contratto', 'Fase', 'Codice', 'Modello', 'Avanzamento', 'Autore', 'Adozione prevista', 'Modificato il'],
                righe: () async => [
                  for (final b in (await _bozze).cast<Map<String, dynamic>>())
                    [
                      b['oggetto'], b['contratto'] ?? (b['contratto_id'] != null ? 'contratto ${b['contratto_id']}' : 'atto libero'),
                      if (b['fase'] case final Map f) '${f['codice']} ${f['nome']}' else null,
                      b['codice'], b['modello'], avanzamentoBozza(b), b['autore'], b['data_adozione_prevista'], b['updated_at'],
                    ],
                ],
              ),
            ]);
            final conRup = _configRup != null;
            if (vincoli.maxWidth < 900) {
              return Column(children: [
                Row(children: [Expanded(child: cerca), aggiorna]),
                if (conRup) ...[const SizedBox(height: 8), _filtroPerRup()],
                const SizedBox(height: 8),
                _filtro(),
              ]);
            }
            return Row(children: [
              Expanded(flex: 3, child: cerca),
              if (conRup) ...[const SizedBox(width: 12), Expanded(flex: 2, child: _filtroPerRup())],
              const SizedBox(width: 12),
              Expanded(flex: 2, child: _filtro()),
              aggiorna,
            ]);
          }),
          const SizedBox(height: 12),
          Expanded(
            child: Caricamento<List<dynamic>>(
              future: _bozze,
              riprova: _carica,
              builder: (context, bozze) => bozze.isEmpty
                  ? const Center(child: Text('Nessun atto. Crea il primo con "Nuovo atto".'))
                  : ListView.separated(
                      padding: const EdgeInsets.only(bottom: 80),
                      itemCount: bozze.length,
                      separatorBuilder: (_, _) => const Divider(height: 1),
                      itemBuilder: (context, i) {
                        final b = bozze[i] as Map<String, dynamic>;
                        final fase = b['fase'] as Map<String, dynamic>?;
                        return ListTile(
                          leading: Icon(b['contratto_id'] != null
                              ? Icons.description_outlined
                              : Icons.insert_drive_file_outlined),
                          title: Text(b['oggetto'].toString(), maxLines: 2, overflow: TextOverflow.ellipsis),
                          subtitle: Text([
                            [
                              b['contratto'] ?? (b['contratto_id'] != null ? 'contratto ${b['contratto_id']}' : 'atto libero'),
                              if (fase != null) 'fase ${fase['codice']} ${fase['nome']}',
                              if (b['codice'] != null) b['codice'],
                              if (b['proprio'] == false && b['autore'] != null) 'di ${b['autore']}',
                            ].join(' · '),
                            [
                              b['modello'],
                              avanzamentoBozza(b),
                              if (b['data_adozione_prevista'] != null)
                                'adozione ${formatData(b['data_adozione_prevista'])}',
                              'modificata ${formatData(b['updated_at'])}',
                            ].join(' · '),
                          ].join('\n')),
                          isThreeLine: true,
                          trailing: _eliminabile(b)
                              ? AzioneModifica(child: IconButton(
                                  tooltip: 'Elimina',
                                  icon: const IconaElimina(),
                                  onPressed: () => _elimina(b),
                                ))
                              : null,
                          onTap: () => _apri(b['id'] as String),
                        );
                      },
                    ),
            ),
          ),
        ]),
      ),
    );
  }
}
