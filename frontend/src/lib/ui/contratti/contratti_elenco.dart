import 'package:flutter/material.dart';

import '../comune/tabella_scheda.dart';
import '../comuni.dart';
import '../navigazione.dart';
import 'contratti_api.dart';
import 'operatori.dart';
import 'scheda_contratto.dart';

List<Map<String, dynamic>> _lista(Map<String, dynamic> rif, String chiave) =>
    (rif[chiave] as List? ?? const []).cast<Map<String, dynamic>>();

/// Lettere delle categorie del codice AAXNN di una famiglia (filtro rapido): I ed E sono i
/// Servizi professionali, le altre gli affidamenti e i contratti.
List<(String, String)> categorieDellaFamiglia(Map<String, dynamic> rif, String? macro) => [
      for (final c in _lista(rif, 'categorie'))
        if (macro != 'servizio_professionale' || c['codice'] == 'I' || c['codice'] == 'E')
          if (macro != 'affidamento' || (c['codice'] != 'I' && c['codice'] != 'E')) (c['codice'] as String, c['nome'] as String),
    ];

/// Tutte le colonne di un contratto della tabella di NocoBase. Codice, anno, categoria,
/// progressivo e sigla sono fissi dalla creazione (il codice lo assegna il database); fase e
/// classificazione le decide Bitrix24: in sola lettura. Il RUP si sceglie dalla tabella rup, il
/// codice degli appalti (CCNN) tra quelli di AURA.
List<ColonnaTabella> colonneContratti(Map<String, dynamic> rif, {bool modificabili = true, String? macro}) {
  final m = modificabili;
  final tipi = [for (final t in _lista(rif, 'tipi')) (t['id'] as Object?, '${t['sigla']} – ${t['denominazione']}')];
  final categorie = [for (final c in _lista(rif, 'categorie')) (c['codice'] as Object?, '${c['codice']} – ${c['nome']}')];
  final rup = [for (final r in _lista(rif, 'rup')) (r['email'] as Object?, '${r['nome'] ?? r['email']}')];
  return [
    const ColonnaTabella('codice', 'Codice', larghezza: 80),
    const ColonnaTabella('anno', 'Anno', tipo: TipoColonna.intero, larghezza: 70),
    ColonnaTabella('categoria', 'Categoria', tipo: TipoColonna.scelta, larghezza: 170, scelte: categorie),
    const ColonnaTabella('sigla_operatore', 'Sigla', larghezza: 70),
    ColonnaTabella('titolo', 'Titolo (oggetto)', tipo: TipoColonna.testoLungo, larghezza: 420, modificabile: m),
    ColonnaTabella('oggetto_breve', 'Oggetto breve (cartella)', larghezza: 190, modificabile: m),
    ColonnaTabella('tipo_contratto_id', 'Tipo', tipo: TipoColonna.scelta, larghezza: 200, modificabile: m, scelte: tipi,
        testo: (r) => '${r['tipo'] ?? ''}'),
    ColonnaTabella('stato', 'Fase (Bitrix24)', larghezza: 130, testo: (r) => '${r['stato'] ?? ''}'),
    ColonnaTabella('classificazione_id', 'Classificazione (Bitrix24)', larghezza: 200,
        testo: (r) => '${r['classificazione'] ?? ''}'),
    ColonnaTabella('operatore_id', 'Operatore', larghezza: 240, testo: (r) => '${r['operatore'] ?? ''}'),
    ColonnaTabella('rup_email', 'RUP', tipo: TipoColonna.scelta, larghezza: 190, modificabile: m, scelte: rup,
        testo: (r) => '${r['rup'] ?? r['rup_email'] ?? ''}'),
    ColonnaTabella('cig', 'CIG', larghezza: 120, modificabile: m),
    ColonnaTabella('cup', 'CUP', larghezza: 150, modificabile: m),
    ColonnaTabella('importo', 'Importo contrattuale', tipo: TipoColonna.importo, larghezza: 160, modificabile: m),
    ColonnaTabella('determina_numero', 'Determina n.', larghezza: 110, modificabile: m),
    ColonnaTabella('determina_data', 'Determina del', tipo: TipoColonna.data, larghezza: 120, modificabile: m),
    ColonnaTabella('data_inizio', 'Inizio', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
    ColonnaTabella('data_fine', 'Fine', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
    ColonnaTabella('codice_appalti_aura_id', 'Codice appalti (CCNN)', tipo: TipoColonna.scelta, larghezza: 140,
        modificabile: m,
        scelte: [for (final c in _lista(rif, 'codici')) (c['id'] as Object?, '${c['ccnn']} – ${c['denominazione']}')],
        testo: (r) => '${r['ccnn'] ?? ''}'),
    ColonnaTabella('data_nascita', 'Nascita (avvio)', tipo: TipoColonna.data, larghezza: 120, modificabile: m),
    ColonnaTabella('padre_id', 'Accordo quadro', larghezza: 110, testo: (r) => '${r['padre']?['codice'] ?? r['padre_id'] ?? ''}'),
    ColonnaTabella('percorso_cartella', 'Cartella', larghezza: 320, modificabile: m),
    ColonnaTabella('note', 'Note', tipo: TipoColonna.testoLungo, larghezza: 300, modificabile: m),
    const ColonnaTabella('progressivo', 'Progressivo', tipo: TipoColonna.intero, larghezza: 90),
    const ColonnaTabella('origine', 'Origine', larghezza: 90),
    const ColonnaTabella('modificato_da', 'Modificato da', larghezza: 130),
    const ColonnaTabella('modificato_il', 'Modificato il', larghezza: 150),
    const ColonnaTabella('bitrix_id', 'ID Bitrix24', tipo: TipoColonna.intero, larghezza: 100),
    const ColonnaTabella('uuid', 'UUID', larghezza: 280),
  ];
}

/// Nome del campo da inviare all'API per una colonna della griglia.
String campoApiContratto(String campo) => campo == 'codice_appalti_aura_id' ? 'codice_appalti_id' : campo;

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
                NavigazioneAura.apriCreaAtto('${contratto!['id']}', ccnn: contratto!['ccnn'] as String?);
              },
        icon: const Icon(Icons.note_add_outlined),
        label: const Text('Crea atto'),
      );
}

/// Elenco dei contratti di una famiglia (sottovoce di "Contratti"), con i filtri per anno,
/// classificazione, fase, operatore (ricerca libera con autocompletamento) e il filtro rapido per
/// categoria (Affidamenti: lavori, servizi, forniture...; Servizi professionali: I ed E).
/// Vista doppia Elenco/Scheda.
class ElencoContratti extends StatefulWidget {
  const ElencoContratti({
    super.key,
    required this.riferimenti,
    this.macro,
    this.filtroRapido,
    this.solaLettura = false,
  });

  final Map<String, dynamic> riferimenti;

  /// Famiglia (affidamento, accordo_quadro, contratto_applicativo, servizio_professionale);
  /// null: tutti i contratti.
  final String? macro;

  /// 'categoria': filtro rapido a pulsanti.
  final String? filtroRapido;
  final bool solaLettura;

  @override
  State<ElencoContratti> createState() => _ElencoContrattiState();
}

class _ElencoContrattiState extends State<ElencoContratti> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  late Future<List<Map<String, dynamic>>> _contratti;
  late Future<List<int>> _anni;
  int? _anno, _classificazione;
  String? _categoria, _fase;
  Object? _operatore;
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
      'categoria': ?_categoria,
      'stato': ?_fase,
      if (_operatore != null) 'operatore_id': '$_operatore',
    });
  }

  void _filtra(VoidCallback cambia) => setState(() {
        cambia();
        _selezionato = null;
        _carica();
      });

  List<Map<String, dynamic>> _voci(String chiave) => (widget.riferimenti[chiave] as List? ?? const []).cast<Map<String, dynamic>>();

  Widget _tendina<T>(String etichetta, T? valore, List<(T, String)> voci, ValueChanged<T?> cambia, {double larghezza = 220}) =>
      SizedBox(
        width: larghezza,
        child: DropdownButtonFormField<T?>(
          initialValue: valore,
          isExpanded: true,
          decoration: InputDecoration(labelText: etichetta, isDense: true),
          items: [
            DropdownMenuItem<T?>(value: null, child: const Text('Tutti')),
            for (final (v, testo) in voci) DropdownMenuItem<T?>(value: v, child: Text(testo, overflow: TextOverflow.ellipsis)),
          ],
          onChanged: cambia,
        ),
      );

  Widget _filtri(List<int> anni) {
    final rapido = widget.filtroRapido == 'categoria' ? categorieDellaFamiglia(widget.riferimenti, widget.macro) : const <(String, String)>[];
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (rapido.length > 1)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Wrap(spacing: 6, runSpacing: 4, children: [
              ChoiceChip(
                label: const Text('Tutte'),
                selected: _categoria == null,
                onSelected: (_) => _filtra(() => _categoria = null),
              ),
              for (final (lettera, nome) in rapido)
                ChoiceChip(
                  label: Text('$lettera · $nome'),
                  selected: _categoria == lettera,
                  onSelected: (_) => _filtra(() => _categoria = lettera),
                ),
            ]),
          ),
        Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          _tendina<int>('Anno', _anno, [for (final a in anni) (a, '$a')], (v) => _filtra(() => _anno = v), larghezza: 120),
          _tendina<int>('Classificazione', _classificazione,
              [for (final c in _voci('classificazioni')) (c['id'] as int, '${c['sigla']} – ${c['denominazione']}')],
              (v) => _filtra(() => _classificazione = v)),
          if (widget.filtroRapido != 'categoria')
            _tendina<String>('Categoria', _categoria,
                [for (final c in _voci('categorie')) (c['codice'] as String, '${c['codice']} – ${c['nome']}')],
                (v) => _filtra(() => _categoria = v)),
          _tendina<String>('Fase', _fase, [for (final f in (widget.riferimenti['fasi'] as List? ?? const [])) ('$f', '$f')],
              (v) => _filtra(() => _fase = v), larghezza: 170),
          CampoOperatore(onScelto: (o) => _filtra(() => _operatore = o?['id'])),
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
              titoloScheda: (r) => [r['codice'], r['titolo']].whereType<String>().join(' – '),
              onSelezione: (r) => setState(() => _selezionato = r),
              onSalvaCampo: widget.solaLettura
                  ? null
                  : (riga, campo, valore) => _api.modificaContratto(riga['id'] as Object, {campoApiContratto(campo): valore}),
              schedaBuilder: (context, riga, aggiorna) => SchedaContratto(
                contratto: riga,
                riferimenti: widget.riferimenti,
                solaLettura: widget.solaLettura,
                onAggiornato: aggiorna,
              ),
              azioni: [
                PulsanteCreaAtto(contratto: _selezionato),
                const Tooltip(
                  message: 'I contratti nascono in NocoBase (il database assegna il codice AAXNN)',
                  child: OutlinedButton(onPressed: null, child: Text('Aggiungi contratto')),
                ),
              ],
            ),
          ),
        ),
      ]);
}
