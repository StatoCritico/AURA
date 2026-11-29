import 'package:flutter/material.dart';

import '../comune/tabella_scheda.dart';
import '../comuni.dart';
import '../navigazione.dart';
import 'contratti_api.dart';
import 'operatori.dart';
import 'scheda_contratto.dart';

List<(Object?, String)> _scelte(Map<String, dynamic> rif, String chiave) => [
      for (final v in (rif[chiave] as List).cast<Map<String, dynamic>>())
        (v['id'], (v['nome'] ?? v['ccnn']) as String),
    ];

/// Tutte le colonne di un contratto; categoria, classificazione, tipo e codice si scelgono
/// tra le voci di riferimento.
List<ColonnaTabella> colonneContratti(Map<String, dynamic> rif, {bool modificabili = true, String? macro}) {
  final m = modificabili;
  final tipi = [
    for (final t in (rif['tipi'] as List).cast<Map<String, dynamic>>())
      if (macro == null || t['macro'] == macro) (t['id'] as Object?, t['nome'] as String),
  ];
  return [
    ColonnaTabella('anno', 'Anno', tipo: TipoColonna.intero, larghezza: 70, modificabile: m),
    ColonnaTabella('numero', 'Numero', larghezza: 100, modificabile: m),
    ColonnaTabella('tipo_id', 'Tipo', tipo: TipoColonna.scelta, larghezza: 190, modificabile: m, scelte: tipi,
        testo: (r) => '${r['tipo'] ?? ''}'),
    ColonnaTabella('cig', 'CIG', larghezza: 120, modificabile: m),
    ColonnaTabella('cup', 'CUP', larghezza: 140, modificabile: m),
    ColonnaTabella('oggetto', 'Oggetto', tipo: TipoColonna.testoLungo, larghezza: 420, modificabile: m),
    ColonnaTabella('operatore_id', 'Operatore', larghezza: 240, testo: (r) => '${r['operatore'] ?? ''}'),
    ColonnaTabella('categoria_id', 'Categoria', tipo: TipoColonna.scelta, larghezza: 170, modificabile: m,
        scelte: _scelte(rif, 'categorie'), testo: (r) => '${r['categoria'] ?? ''}'),
    ColonnaTabella('classificazione_id', 'Classificazione', tipo: TipoColonna.scelta, larghezza: 200, modificabile: m,
        scelte: _scelte(rif, 'classificazioni'), testo: (r) => '${r['classificazione'] ?? ''}'),
    ColonnaTabella('codice_id', 'Codice (CCNN)', tipo: TipoColonna.scelta, larghezza: 120, modificabile: m,
        scelte: [
          for (final c in (rif['codici'] as List).cast<Map<String, dynamic>>())
            (c['id'] as Object?, '${c['ccnn']} – ${c['denominazione']}'),
        ],
        testo: (r) => '${r['ccnn'] ?? ''}'),
    ColonnaTabella('importo_base', 'Importo base', tipo: TipoColonna.importo, larghezza: 140, modificabile: m),
    ColonnaTabella('importo_aggiudicato', 'Aggiudicato', tipo: TipoColonna.importo, larghezza: 140, modificabile: m),
    ColonnaTabella('oneri_sicurezza', 'Oneri sicurezza', tipo: TipoColonna.importo, larghezza: 140, modificabile: m),
    ColonnaTabella('importo_contrattuale', 'Importo contrattuale', tipo: TipoColonna.importo, larghezza: 160, modificabile: m),
    ColonnaTabella('data_nascita', 'Nascita (avvio)', tipo: TipoColonna.data, larghezza: 120, modificabile: m),
    ColonnaTabella('data_stipula', 'Stipula', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
    ColonnaTabella('data_inizio', 'Inizio', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
    ColonnaTabella('data_fine', 'Fine', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
    ColonnaTabella('stato', 'Stato', larghezza: 120, modificabile: m),
    ColonnaTabella('note', 'Note', tipo: TipoColonna.testoLungo, larghezza: 300, modificabile: m),
  ];
}

/// Pulsante "Crea atto": Atti → Crea atto preimpostato con il contratto (NavigazioneAura).
class PulsanteCreaAtto extends StatelessWidget {
  const PulsanteCreaAtto({super.key, required this.contratto});

  final Map<String, dynamic>? contratto;

  @override
  Widget build(BuildContext context) => FilledButton.icon(
        onPressed: contratto == null
            ? null
            : () {
                if (!NavigazioneAura.istanza.collegata) {
                  mostraMessaggio(context, 'Il collegamento con Atti → Crea atto non è ancora attivo');
                  return;
                }
                NavigazioneAura.apriCreaAtto(contratto!['id'] as String, ccnn: contratto!['ccnn'] as String?);
              },
        icon: const Icon(Icons.note_add_outlined),
        label: const Text('Crea atto'),
      );
}

/// Elenco dei contratti di una famiglia (sottovoce di "Contratti"), con i filtri per anno,
/// classificazione, categoria, operatore (ricerca libera con autocompletamento) e, secondo la
/// sottovoce, il filtro rapido per categoria (Affidamenti: lavori, servizi, forniture...) o per
/// tipo (Incarichi: Energy, Occasionali...). Vista doppia Elenco/Scheda.
class ElencoContratti extends StatefulWidget {
  const ElencoContratti({
    super.key,
    required this.riferimenti,
    this.macro,
    this.filtroRapido,
    this.solaLettura = false,
  });

  final Map<String, dynamic> riferimenti;

  /// Famiglia (affidamento, accordo_quadro, contratto_applicativo, incarico_professionale);
  /// null: tutti i contratti.
  final String? macro;

  /// 'categoria' o 'tipo': filtro rapido a pulsanti.
  final String? filtroRapido;
  final bool solaLettura;

  @override
  State<ElencoContratti> createState() => _ElencoContrattiState();
}

class _ElencoContrattiState extends State<ElencoContratti> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  late Future<List<Map<String, dynamic>>> _contratti;
  late Future<List<int>> _anni;
  int? _anno, _classificazione, _categoria, _tipo;
  String? _operatore;
  Map<String, dynamic>? _selezionato;

  @override
  void initState() {
    super.initState();
    _anni = _api.anni();
    _carica();
  }

  void _carica() {
    _contratti = _api.contratti({
      if (widget.macro != null) 'macro': widget.macro!,
      if (_anno != null) 'anno': '$_anno',
      if (_classificazione != null) 'classificazione_id': '$_classificazione',
      if (_categoria != null) 'categoria_id': '$_categoria',
      if (_tipo != null) 'tipo_id': '$_tipo',
      if (_operatore != null) 'operatore_id': _operatore!,
    });
  }

  void _filtra(VoidCallback cambia) => setState(() {
        cambia();
        _selezionato = null;
        _carica();
      });

  void _rapido(int? id) => _filtra(() {
        if (widget.filtroRapido == 'tipo') {
          _tipo = id;
        } else {
          _categoria = id;
        }
      });

  List<Map<String, dynamic>> _voci(String chiave) => (widget.riferimenti[chiave] as List).cast<Map<String, dynamic>>();

  Widget _tendina(String etichetta, int? valore, List<(int, String)> voci, ValueChanged<int?> cambia, {double larghezza = 220}) =>
      SizedBox(
        width: larghezza,
        child: DropdownButtonFormField<int?>(
          initialValue: valore,
          isExpanded: true,
          decoration: InputDecoration(labelText: etichetta, isDense: true),
          items: [
            const DropdownMenuItem<int?>(value: null, child: Text('Tutti')),
            for (final (v, testo) in voci) DropdownMenuItem<int?>(value: v, child: Text(testo, overflow: TextOverflow.ellipsis)),
          ],
          onChanged: cambia,
        ),
      );

  Widget _filtri(List<int> anni) {
    final rapido = switch (widget.filtroRapido) {
      'categoria' => [for (final c in _voci('categorie')) if (c['attivo'] != false) (c['id'] as int, c['nome'] as String)],
      'tipo' => [
          for (final t in _voci('tipi'))
            if (t['macro'] == widget.macro && t['attivo'] != false) (t['id'] as int, t['nome'] as String),
        ],
      _ => const <(int, String)>[],
    };
    final selezionatoRapido = widget.filtroRapido == 'tipo' ? _tipo : _categoria;
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (rapido.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Wrap(spacing: 6, runSpacing: 4, children: [
              ChoiceChip(
                label: const Text('Tutti'),
                selected: selezionatoRapido == null,
                onSelected: (_) => _rapido(null),
              ),
              for (final (id, nome) in rapido)
                ChoiceChip(
                  label: Text(nome),
                  selected: selezionatoRapido == id,
                  onSelected: (_) => _rapido(id),
                ),
            ]),
          ),
        Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          _tendina('Anno', _anno, [for (final a in anni) (a, '$a')], (v) => _filtra(() => _anno = v), larghezza: 120),
          _tendina('Classificazione', _classificazione,
              [for (final c in _voci('classificazioni')) (c['id'] as int, c['nome'] as String)],
              (v) => _filtra(() => _classificazione = v)),
          if (widget.filtroRapido != 'categoria')
            _tendina('Categoria', _categoria, [for (final c in _voci('categorie')) (c['id'] as int, c['nome'] as String)],
                (v) => _filtra(() => _categoria = v)),
          CampoOperatore(onScelto: (o) => _filtra(() => _operatore = o?['id'] as String?)),
        ]),
      ]),
    );
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        FutureBuilder<List<int>>(
          future: _anni,
          builder: (context, snap) => _filtri(snap.data ?? const []),
        ),
        Expanded(
          child: Caricamento<List<Map<String, dynamic>>>(
            future: _contratti,
            riprova: () => setState(_carica),
            builder: (context, contratti) => TabellaScheda(
              colonne: colonneContratti(widget.riferimenti, modificabili: !widget.solaLettura, macro: widget.macro),
              righe: contratti,
              vuota: 'Nessun contratto con questi filtri',
              titoloScheda: (r) => [r['cig'], r['oggetto']].whereType<String>().join(' – '),
              onSelezione: (r) => setState(() => _selezionato = r),
              onSalvaCampo: widget.solaLettura
                  ? null
                  : (riga, campo, valore) => _api.modificaContratto(riga['id'] as String, {campo: valore}),
              schedaBuilder: (context, riga, aggiorna) => SchedaContratto(
                contratto: riga,
                riferimenti: widget.riferimenti,
                solaLettura: widget.solaLettura,
                onAggiornato: aggiorna,
              ),
              azioni: [
                PulsanteCreaAtto(contratto: _selezionato),
                const Tooltip(
                  message: 'Per ora i contratti arrivano dall\'importazione da NocoBase',
                  child: OutlinedButton(onPressed: null, child: Text('Aggiungi contratto')),
                ),
              ],
            ),
          ),
        ),
      ]);
}
