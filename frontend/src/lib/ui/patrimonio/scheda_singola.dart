import 'package:flutter/material.dart';

import '../bim/codici_cerca.dart';
import '../comune/campi_scheda.dart';
import '../comune/suggerimenti.dart';
import '../comuni.dart';
import '../manutenzione/documenti_riga.dart';
import '../manutenzione/pratiche_inail.dart';
import '../permessi.dart';
import 'api_patrimonio.dart';
import 'navigazione.dart';
import 'scheda_sintetica.dart';
import 'scheda_superfici.dart';

/// Vista "Scheda singola": tutti i campi di una riga, ciascuno nella sua casella e modificabile
/// con un clic (si salva da solo: Invio o uscita dal campo; Esc annulla), e gli elementi collegati
/// (comuni e sedi di un ambito, padiglioni, unità catastali e visure di una sede...). In alto
/// si sceglie la riga ([onScegli]); [azioni] aggiunge pulsanti propri della pagina (per la sede:
/// "Apri catasto").
class SchedaSingola extends StatefulWidget {
  const SchedaSingola({
    super.key,
    required this.tabella,
    required this.id,
    required this.onScegli,
    this.filtri = const {},
    this.azioni,
    this.colonna,
  });

  final String tabella;
  final int? id;
  final ValueChanged<int?> onScegli;

  /// Titolo della colonna attiva nell'elenco: la sua casella si apre attiva.
  final String? colonna;

  /// Filtri dell'elenco delle righe tra cui scegliere (categoria superiore, sottopagina).
  final Map<String, String> filtri;
  final List<Widget> Function(BuildContext context, Map<String, dynamic> riga)? azioni;

  @override
  State<SchedaSingola> createState() => _SchedaSingolaState();
}

class _SchedaSingolaState extends State<SchedaSingola> with SingleTickerProviderStateMixin {
  /// Le sedi hanno due schede (28/12/2026): Generale, con tutti i campi, e Superfici. Resta aperta passando a un'altra sede.
  TabController? _schede;
  late final ApiPatrimonio _ap = ApiPatrimonio(apiDi(context));
  List<ColonnaPatrimonio> _colonne = const [];
  List<Voce> _scelta = const [];
  final Map<String, List<Voce>> _vociRif = {};
  final Map<String, String> _erroriRif = {};
  Map<String, dynamic>? _dati;
  bool _carico = true;
  String? _errore;

  @override
  void initState() {
    super.initState();
    if (widget.tabella == 'sedi') _schede = TabController(length: 2, vsync: this, animationDuration: Duration.zero);
    _carica();
  }

  @override
  void dispose() {
    _schede?.dispose();
    super.dispose();
  }

  /// Rilegge la riga senza ricostruire la scheda (le superfici si modificano anche nella loro).
  Future<void> _rileggi() async {
    final dati = await _ap.scheda(widget.tabella, widget.id!);
    if (mounted) setState(() => _dati = dati);
  }

  @override
  void didUpdateWidget(SchedaSingola vecchio) {
    super.didUpdateWidget(vecchio);
    if (vecchio.id != widget.id || vecchio.tabella != widget.tabella || '${vecchio.filtri}' != '${widget.filtri}') {
      _carica();
    }
  }

  Future<void> _carica() async {
    setState(() {
      _carico = true;
      _errore = null;
    });
    try {
      final colonne = await _ap.colonne(widget.tabella);
      final scelta = await _ap.voci(widget.tabella, filtri: widget.filtri);
      for (final c in colonne.where((c) => c.tipo == 'rif' && !c.solaLettura)) {
        _vociRif[c.campo] ??= await _ap.vociRiferimento(c.rif!);
      }
      final dati = widget.id == null ? null : await _ap.scheda(widget.tabella, widget.id!);
      if (!mounted) return;
      setState(() {
        _colonne = colonne;
        _scelta = scelta;
        _dati = dati;
        _erroriRif.clear();
        _carico = false;
      });
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = '$e';
          _carico = false;
        });
      }
    }
  }

  String _testo(ColonnaPatrimonio c, Object? v) {
    if (v == null) return '';
    if (c.tipo == 'numero' && v is num) return v.toString().replaceAll('.', ',');
    if (c.tipo == 'booleano') return v == true ? 'sì' : 'no';
    if (c.tipo == 'data') return formatData(v);
    return v.toString();
  }

  /// Salva un solo campo (la stessa chiamata e gli stessi controlli del server di prima) e
  /// aggiorna la riga senza ricaricare la scheda: posizione e scorrimento restano. Un errore
  /// torna alla casella, che lo mostra sotto di sé.
  Future<void> _salvaCampo(String campo, Object? valore) async {
    final nuova = await _ap.modifica(widget.tabella, widget.id!, {campo: valore});
    if (!mounted || _dati == null) return;
    setState(() => _dati = {
          ..._dati!,
          'riga': {...(_dati!['riga'] as Map<String, dynamic>), ...nuova},
        });
  }

  Widget _campo(ColonnaPatrimonio c, Map<String, dynamic> riga, Map<String, dynamic> etichette) {
    final etichetta = c.obbligatoria ? '${c.etichetta} *' : c.etichetta;
    final Widget casella;
    if (c.solaLettura || soloConsultazione(context)) {
      final nomi = etichette[c.campo] as Map<String, dynamic>?;
      final Object? v = c.tipo == 'rif' ? (nomi?['${riga[c.campo]}'] ?? riga[c.campo]) : riga[c.campo];
      casella = CasellaScheda(etichetta: etichetta, testo: _testo(c, v), multiriga: c.tipo == 'testo_lungo');
    } else {
      switch (c.tipo) {
        case 'booleano':
          casella = SceltaScheda(
            etichetta: etichetta,
            valore: riga[c.campo] as bool?,
            scelte: const [(true, 'sì'), (false, 'no')],
            onSalva: (v) => _salvaCampo(c.campo, v),
          );
        case 'scelta':
          casella = SceltaScheda(
            etichetta: etichetta,
            valore: riga[c.campo],
            scelte: [for (final o in c.opzioni) (o, o)],
            onSalva: (v) => _salvaCampo(c.campo, v),
          );
        case 'rif':
          final voci = _vociRif[c.campo] ?? const <Voce>[];
          final schema = Theme.of(context).colorScheme;
          OutlineInputBorder bordo(Color colore, [double spessore = 1]) => OutlineInputBorder(
                borderRadius: BorderRadius.circular(4),
                borderSide: BorderSide(color: colore, width: spessore),
              );
          casella = Semantics(
            container: true,
            label: etichetta,
            child: ConFuoco(
              etichetta: etichetta,
              builder: (context, fuoco) => DropdownMenu<int?>(
              focusNode: fuoco,
              // ricreato quando il valore cambia (salvato o tornato com'era)
              key: ValueKey('${c.campo}-${riga[c.campo]}-${_erroriRif[c.campo]}'),
              initialSelection: riga[c.campo] as int?,
              expandedInsets: EdgeInsets.zero,
              enableFilter: true,
              requestFocusOnTap: true,
              menuHeight: 320,
              errorText: _erroriRif[c.campo],
              inputDecorationTheme: InputDecorationTheme(
                isDense: true,
                contentPadding: const EdgeInsets.symmetric(horizontal: 10, vertical: 10),
                border: bordo(schema.outline),
                enabledBorder: bordo(schema.outline),
                focusedBorder: bordo(schema.primary, 2),
                errorBorder: bordo(schema.error),
                errorMaxLines: 4,
              ),
              dropdownMenuEntries: [
                const DropdownMenuEntry<int?>(value: null, label: '—'),
                for (final v in voci) DropdownMenuEntry<int?>(value: v.id, label: v.etichetta),
              ],
              onSelected: (v) async {
                if (v == riga[c.campo]) return;
                setState(() => _erroriRif.remove(c.campo));
                try {
                  await _salvaCampo(c.campo, v);
                } catch (e) {
                  if (mounted) setState(() => _erroriRif[c.campo] = testoErroreCampo(e));
                }
              },
            )),
          );
        default:
          casella = CasellaScheda(
            etichetta: etichetta,
            testo: _testo(c, riga[c.campo]),
            multiriga: c.tipo == 'testo_lungo',
            destra: c.tipo == 'intero' || c.tipo == 'numero',
            suggerimento: c.tipo == 'data' ? 'gg/mm/aaaa' : null,
            // il testo va al server come prima: è lui a controllarlo e convertirlo
            onSalva: (t) => _salvaCampo(c.campo, t),
            tendina: c.elenco != null,
            soloVoci: c.elenco == 'utenti',
            mostra: _ap.nomeSuggerito,
            suggerimenti: c.tipo == 'testo' ? (q) => _ap.suggerimenti(widget.tabella, c.campo, q) : null,
            scegli: c.tipo == 'data'
                ? (context) async {
                    final d = await scegliData(context, daIso(riga[c.campo] as String?));
                    return d == null ? null : formatData(isoData(d));
                  }
                : null,
          );
      }
    }
    return RigaCampoScheda(etichetta: etichetta, aiuto: c.aiuto, child: casella);
  }

  void _apriCollegato(String tabella, int id) {
    if (tabella == 'sedi') {
      mostraSchedaSintetica(context, id);
    } else {
      navigatoreDi(context).vai(tabella, id: id);
    }
  }

  String? get _nomeFuoriElenco {
    final riga = _dati?['riga'];
    if (widget.id == null || riga is! Map || riga['id'] != widget.id || _scelta.any((v) => v.id == widget.id)) return null;
    final nomi = [
      for (final campo in const ['codice', 'denominazione', 'nome'])
        if ('${riga[campo] ?? ''}'.trim().isNotEmpty) '${riga[campo]}',
    ];
    return nomi.isEmpty ? null : nomi.take(2).join(' – ');
  }

  @override
  Widget build(BuildContext context) {
    final scelta = Padding(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
      child: Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        DropdownMenu<int>(
          key: ValueKey('scelta-${widget.id}-${_scelta.length}-$_nomeFuoriElenco'),
          width: 420,
          initialSelection: widget.id,
          label: Text('${(titoliTabelle[widget.tabella] ?? titoliEnergia[widget.tabella] ?? titoliPrevenzione[widget.tabella])?.$1 ?? 'Riga'} da aprire'),
          enableFilter: true,
          requestFocusOnTap: true,
          menuHeight: 360,
          dropdownMenuEntries: [
            for (final v in _scelta) DropdownMenuEntry(value: v.id, label: v.etichetta),
            // aperta da un collegamento, la riga può stare in un'altra sottopagina: il suo nome si vede lo stesso
            if (_nomeFuoriElenco != null) DropdownMenuEntry(value: widget.id!, label: _nomeFuoriElenco!),
          ],
          onSelected: widget.onScegli,
        ),
        if (_dati != null && widget.azioni != null) ...widget.azioni!(context, _dati!['riga'] as Map<String, dynamic>),
      ]),
    );
    Widget corpo;
    if (_carico) {
      corpo = const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    } else if (_errore != null) {
      corpo = Center(child: Text(_errore!));
    } else if (_dati == null) {
      corpo = const Center(child: Text('Scegli una riga qui sopra, o nell\'elenco e poi «Vai a scheda».'));
    } else {
      final riga = _dati!['riga'] as Map<String, dynamic>;
      final etichette = _dati!['etichette'] as Map<String, dynamic>;
      final collegati = _dati!['collegati'] as Map<String, dynamic>;
      // tutte le caselle esistono subito: quella della colonna attiva può essere in fondo
      corpo = CasellaAttiva(etichetta: widget.colonna, child: SingleChildScrollView(padding: const EdgeInsets.all(16), child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(_dati!['etichetta'].toString(), style: Theme.of(context).textTheme.titleLarge),
        const SizedBox(height: 12),
        // un campo per riga, a due colonne se c'è spazio; la chiave ricrea le caselle cambiando riga
        LayoutBuilder(
          key: ValueKey(widget.id),
          builder: (context, vincoli) {
            final larghezza = vincoli.maxWidth > 1000 ? (vincoli.maxWidth - 24) / 2 : vincoli.maxWidth;
            return FocusTraversalGroup(
              child: Wrap(spacing: 24, runSpacing: 8, children: [
                for (final c in _colonne.where((c) => c.tipo != 'json'))
                  SizedBox(width: larghezza, child: _campo(c, riga, etichette)),
              ]),
            );
          },
        ),
        for (final e in collegati.entries) ...[
          const SizedBox(height: 20),
          Text('${(titoliTabelle[e.key] ?? titoliEnergia[e.key] ?? titoliPrevenzione[e.key])?.$2 ?? e.key} (${(e.value as List).length})',
              style: Theme.of(context).textTheme.titleSmall),
          const SizedBox(height: 6),
          Wrap(spacing: 8, runSpacing: 8, children: [
            for (final v in (e.value as List).cast<Map<String, dynamic>>())
              ActionChip(
                avatar: Icon(e.key == 'sedi' ? Icons.info_outline : Icons.arrow_forward, size: 18),
                label: Text(v['etichetta'].toString()),
                onPressed: () => _apriCollegato(e.key, v['id'] as int),
              ),
          ]),
        ],
        // registri della manutenzione (23/12/2026): i documenti della riga, per tutte le tabelle mt_
        if (widget.tabella.startsWith('mt_') && widget.id != null) ...[
          const SizedBox(height: 20),
          if (registriInail.containsKey(widget.tabella))
            PraticheInail(tabella: widget.tabella, rigaId: widget.id!, onModificata: _rileggi),
          DocumentiRiga(tabella: widget.tabella, rigaId: widget.id!),
          // impianto con il codice del gestionale: gli elementi dei modelli BIM con lo stesso codice
          if ('${riga['codice_impianto'] ?? ''}'.trim().isNotEmpty) ...[
            const SizedBox(height: 8),
            VediNelModello(tabella: widget.tabella, rigaId: widget.id!),
          ],
        ],
      ])));
    }
    if (_schede case final schede? when _dati != null && !_carico && _errore == null) {
      corpo = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        BarraSchede(controller: schede, aiuto: false, schede: const [
          Scheda(Icon(Icons.article_outlined), 'Generale'),
          Scheda(Icon(Icons.square_foot_outlined), 'Superfici'),
        ]),
        Expanded(
          child: TabBarView(controller: schede, physics: const NeverScrollableScrollPhysics(), children: [
            corpo,
            SchedaSuperfici(key: ValueKey(widget.id), sedeId: widget.id!, onModificata: _rileggi),
          ]),
        ),
      ]);
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [scelta, Expanded(child: corpo)]);
  }
}
