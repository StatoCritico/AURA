import 'dart:async';

import 'package:flutter/material.dart';

import '../permessi.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../anteprima_importazione.dart';
import '../comune/tabella_scheda.dart';
import '../comuni.dart';
import 'affidamenti_api.dart';
import '../scarica_tabella.dart';
import 'contratti_api.dart';

/// Colonne della tabella operatori (tutte; gli id di Bitrix24 sono tecnici, come bitrix_id: si vedono,
/// non si scrivono a mano).
List<ColonnaTabella> colonneOperatori({bool modificabili = true}) {
  final m = modificabili;
  return [
    ColonnaTabella('denominazione', 'Denominazione', larghezza: 300, modificabile: m),
    ColonnaTabella('tipo', 'Tipo', tipo: TipoColonna.scelta, larghezza: 140, modificabile: m,
        scelte: const [('impresa', 'impresa'), ('professionista', 'professionista'), ('ente', 'ente')]),
    ColonnaTabella('partita_iva', 'Partita IVA', larghezza: 130, modificabile: m),
    ColonnaTabella('codice_fiscale', 'Codice fiscale', larghezza: 170, modificabile: m),
    ColonnaTabella('pec', 'PEC', larghezza: 240, modificabile: m),
    ColonnaTabella('indirizzo', 'Indirizzo', larghezza: 260, modificabile: m),
    ColonnaTabella('localita', 'Località', larghezza: 160, modificabile: m),
    ColonnaTabella('ordine_professionale', 'Ordine professionale', larghezza: 200, modificabile: m),
    ColonnaTabella('numero_iscrizione', 'N. iscrizione', larghezza: 120, modificabile: m),
    ColonnaTabella('note', 'Note', tipo: TipoColonna.testoLungo, larghezza: 300, modificabile: m),
    const ColonnaTabella('bitrix_company_id', 'Azienda Bitrix24', tipo: TipoColonna.intero, larghezza: 130),
    const ColonnaTabella('bitrix_contact_id', 'Contatto Bitrix24', tipo: TipoColonna.intero, larghezza: 130),
    const ColonnaTabella('origine', 'Origine', larghezza: 90),
    const ColonnaTabella('uuid', 'UUID', larghezza: 280),
  ];
}

/// Voce "Operatori" (tabella operatori): elenco con ricerca libera, vista doppia
/// Elenco/Scheda, nuovo operatore, importazione da CSV ed esportazione in CSV (dati presenti o
/// modello vuoto). Un operatore non si cancella: si chiude (valido_al).
class OperatoriPage extends StatefulWidget {
  const OperatoriPage({super.key, this.solaLettura = false, this.daCensire});

  /// Operatore di un affidamento appena creato da aggiungere o collegare: {proposta_id, denominazione, partita_iva,
  /// codice_fiscale, tipo}.
  final ValueNotifier<Map<String, dynamic>?>? daCensire;

  final bool solaLettura;

  @override
  State<OperatoriPage> createState() => _OperatoriPageState();
}

class _OperatoriPageState extends State<OperatoriPage> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  final _ricerca = TextEditingController();
  Timer? _attesa;
  late Future<Map<String, dynamic>> _operatori;
  Map<String, dynamic>? _selezionato;

  /// Filtro per tipo (AURA, 29/11/2026): '' tutti, impresa, professionista, ente.
  String _tipo = '';
  Map<String, int> _perTipo = const {};
  static const _tipi = [('', 'Tutti'), ('impresa', 'Imprese'), ('professionista', 'Professionisti'), ('ente', 'Enti')];

  @override
  void initState() {
    super.initState();
    _operatori = _carica();
    widget.daCensire?.addListener(_censisci);
    WidgetsBinding.instance.addPostFrameCallback((_) => _censisci());
  }

  void _censisci() {
    final o = widget.daCensire?.value;
    if (o == null || !mounted) return;
    widget.daCensire!.value = null;
    _nuovo(o);
  }

  Future<Map<String, dynamic>> _carica() async {
    final d = await _api.operatoriConConteggi(q: _ricerca.text.trim(), tipo: _tipo);
    final conti = {for (final e in (d['per_tipo'] as Map? ?? const {}).entries) '${e.key}': (e.value as num).toInt()};
    if (mounted) setState(() => _perTipo = conti);
    return d;
  }

  @override
  void dispose() {
    widget.daCensire?.removeListener(_censisci);
    _attesa?.cancel();
    _ricerca.dispose();
    super.dispose();
  }

  void _ricarica() {
    setState(() {
      _selezionato = null;
      _operatori = _carica();
    });
  }

  void _suRicerca(String _) {
    _attesa?.cancel();
    _attesa = Timer(const Duration(milliseconds: 350), _ricarica);
  }

  Future<void> _importa() async {
    final file = await scegliFile(const ['csv', 'txt', 'xlsx', 'ods']);
    if (file == null) return;
    try {
      final a = await _api.importaOperatori(file.name, file.bytes);
      if (!mounted) return;
      List<Map<String, dynamic>> elenco(Object? v) => (v as List).cast<Map<String, dynamic>>();
      const nomi = {'partita_iva': 'partita IVA', 'codice_fiscale': 'codice fiscale', 'pec': 'PEC', 'localita': 'località',
        'ordine_professionale': 'ordine professionale', 'numero_iscrizione': 'numero di iscrizione'}; // fmt: skip
      if (!await confermaImportazione(
        context,
        titolo: 'Importa gli operatori',
        invariate: a['invariati'] as int,
        scartate: [for (final s in elenco(a['scartati'])) 'Riga ${s['riga']}: ${s['motivo']}'],
        righe: [
          for (final d in elenco(a['differenze']))
            (
              nome: '${d['nome']}',
              nuova: d['nuovo'] == true,
              cambi: [for (final c in elenco(d['cambi'])) (nomi[c['campo']] ?? '${c['campo']}', c['prima'], c['dopo'])],
            ),
        ],
      )) {
        return;
      }
      final esito = await _api.importaOperatori(file.name, file.bytes, conferma: true);
      if (!mounted) return;
      mostraMessaggio(context, 'Operatori nuovi: ${esito['creati']}, aggiornati: ${esito['aggiornati']}, scartati: ${(esito['scartati'] as List).length}');
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// Nuovo operatore; con [da] (operatore di un affidamento) i campi sono già compilati, si può scegliere invece uno già
  /// presente e alla fine si collega all'affidamento e al suo contratto.
  Future<void> _nuovo([Map<String, dynamic>? da]) async {
    final nome = TextEditingController(text: '${da?['denominazione'] ?? ''}'), piva = TextEditingController(text: '${da?['partita_iva'] ?? ''}'),
        cf = TextEditingController(text: '${da?['codice_fiscale'] ?? ''}');
    Map<String, dynamic>? presente;
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => LiberaAllaFine(
        [nome, piva, cf],
        child: StatefulBuilder(builder: (c, aggiorna) => AlertDialog(
          title: Text(da == null ? 'Nuovo operatore' : 'Operatore dell\'affidamento'),
          content: SizedBox(
            width: 440,
            child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
              if (da != null) ...[
                const Text('È già in anagrafica con un altro nome? Cercalo e collegalo:'),
                const SizedBox(height: 8),
                CampoOperatore(larghezza: 440, etichetta: 'Operatore già presente', onScelto: (o) => aggiorna(() => presente = o)),
                const Divider(height: 32),
                const Text('Altrimenti aggiungilo:'),
              ],
              TextField(controller: nome, enabled: presente == null, autofocus: da == null, decoration: const InputDecoration(labelText: 'Denominazione *')),
              TextField(controller: piva, enabled: presente == null, decoration: const InputDecoration(labelText: 'Partita IVA')),
              TextField(controller: cf, enabled: presente == null, decoration: const InputDecoration(labelText: 'Codice fiscale')),
              const SizedBox(height: 8),
              const Text('Gli altri dati si completano nella scheda.'),
            ])),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
            FilledButton(key: const Key('crea-operatore'), onPressed: () => Navigator.pop(c, true),
                child: Text(da == null ? 'Crea' : presente == null ? 'Crea e collega' : 'Collega')), // fmt: skip
          ],
        )),
      ),
    );
    if (ok != true) return;
    try {
      final id = presente?['id'] ??
          (await _api.nuovoOperatore({
            'denominazione': nome.text.trim(),
            if (piva.text.trim().isNotEmpty) 'partita_iva': piva.text.trim(),
            if (cf.text.trim().isNotEmpty) 'codice_fiscale': cf.text.trim(),
            if (da?['tipo'] != null) 'tipo': da!['tipo'],
          }))['id'];
      if (da != null && id != null) {
        final r = await AffidamentiApi(_api.api).collegaOperatore('${da['proposta_id']}', id as Object);
        if (mounted) {
          mostraMessaggio(context, '«${r['denominazione']}» collegato '
              '${r['contratto_codice'] == null ? 'all\'affidamento' : 'al contratto ${r['contratto_codice']}'}'); // fmt: skip
          _ricerca.text = '${r['denominazione']}';
        }
      }
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _elimina(Map<String, dynamic> o) async {
    if (!await conferma(context, 'Chiudere l\'operatore?', '«${o['denominazione']}» non comparirà più negli elenchi: nel '
        'database dell\'archivio le righe non si cancellano, si chiude la loro validità. Un operatore con contratti non si chiude.')) {
      return;
    }
    try {
      await _api.eliminaOperatore(o['id'] as Object);
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  // la stessa lista finché i dati non cambiano: la tabella tiene le modifiche e la selezione
  Map<String, dynamic>? _datiRighe;
  List<Map<String, dynamic>> _righe = const [];

  List<Map<String, dynamic>> _righeDi(Map<String, dynamic>? dati) {
    if (!identical(dati, _datiRighe)) {
      _datiRighe = dati;
      _righe = (dati?['operatori'] as List? ?? const []).cast<Map<String, dynamic>>();
    }
    return _righe;
  }

  @override
  Widget build(BuildContext context) {
    final filtri = <Widget>[
      TestoGuida(
        titolo: 'Cerca',
        testo: 'Ricerca libera su denominazione, partita IVA, codice fiscale e località.',
        child: SizedBox(
          width: 260,
          child: TextField(
            controller: _ricerca,
            decoration: const InputDecoration(
              prefixIcon: Icon(Icons.search, size: 20),
              labelText: 'Cerca',
              hintText: 'Denominazione, P. IVA, C.F., località',
              isDense: true,
            ),
            onChanged: _suRicerca,
          ),
        ),
      ),
      TestoGuida(
        titolo: 'Tipo di operatore',
        testo: 'Mostra tutti gli operatori o solo imprese, professionisti o enti; tra parentesi quanti sono.',
        child: SegmentedButton<String>(
          style: const ButtonStyle(visualDensity: VisualDensity.compact, tapTargetSize: MaterialTapTargetSize.shrinkWrap),
          segments: [
            for (final (t, nome) in _tipi)
              ButtonSegment(
                value: t,
                label: Text(t.isEmpty ? '$nome (${_perTipo.values.fold(0, (a, b) => a + b)})' : '$nome (${_perTipo[t] ?? 0})'),
                tooltip: t.isEmpty ? 'Tutti gli operatori' : 'Solo ${nome.toLowerCase()}',
              ),
          ],
          selected: {_tipo},
          showSelectedIcon: false,
          onSelectionChanged: (v) {
            _tipo = v.first;
            _ricarica();
          },
        ),
      ),
    ];
    final azioni = <Widget>[
      // AURA: con «Mostra» (sola consultazione) importazione, scaricamento, nuovo e chiusura
      // restano visibili ma disattivati
      TestoGuida(
        titolo: 'Importa operatori',
        testo: 'Carica un file CSV, Excel o LibreOffice di operatori: i nuovi si aggiungono, gli esistenti (stessa partita IVA o '
            'codice fiscale) si aggiornano; alla fine il riepilogo con gli scartati.',
        child: AzioneModifica(
          consultazione: widget.solaLettura,
          child: OutlinedButton.icon(onPressed: _importa, icon: const Icon(Icons.upload_file), label: const Text('Importa operatori')),
        ),
      ),
      AzioneModifica(
        consultazione: widget.solaLettura,
        child: IconButton(
          tooltip: 'Chiudi l\'operatore selezionato',
          onPressed: _selezionato == null ? null : () => _elimina(_selezionato!),
          icon: IconaElimina(attiva: _selezionato != null),
        ),
      ),
    ];
    return FutureBuilder<Map<String, dynamic>>(
      future: _operatori,
      builder: (context, snap) => TabellaScheda(
        nuovo: AzioneModifica(
        consultazione: widget.solaLettura,
        child: FilledButton.tonalIcon(onPressed: _nuovo, icon: const Icon(Icons.add), label: const Text('Nuovo operatore')),
      ),
        // dal server: le colonne sono quelle dell'importazione, il file si corregge e si reimporta
        scarica: TestoGuida(
          titolo: 'Scarica',
          testo: 'Scarica gli operatori trovati in Excel, LibreOffice o CSV, o il modello vuoto da compilare: il file si '
              'corregge e si reimporta con «Importa operatori».',
          child: Row(mainAxisSize: MainAxisSize.min, children: [
            ScaricaTabella.server(
              titolo: 'Operatori',
              percorso: _api.percorsoCsvOperatori(),
              query: () => {'q': _ricerca.text.trim(), 'tipo': _tipo},
              consultazione: widget.solaLettura ? true : null,
              altreVoci: const [('modello', 'Modello vuoto da compilare (.csv)')],
              suAltra: (_) => salvaFile(_api.api, _api.percorsoCsvOperatori(), 'modello_operatori.csv', query: {'modello': '1'}),
            ),
          ]),
        ),
        filtri: filtri,
        azioni: azioni,
        caricamento: snap.connectionState != ConnectionState.done,
        errore: snap.error,
        riprova: _ricarica,
        colonne: colonneOperatori(modificabili: !widget.solaLettura),
        righe: _righeDi(snap.data),
        vuota: _ricerca.text.isEmpty && _tipo.isEmpty ? 'Nessun operatore: importali da CSV' : 'Nessun operatore trovato',
        titoloScheda: (r) => '${r['denominazione']}',
        onSelezione: (r) => setState(() => _selezionato = r),
        onSalvaCampo: widget.solaLettura
            ? null
            : (riga, campo, valore) => _api.modificaOperatore(riga['id'] as Object, {campo: valore}),
      ),
    );
  }
}

/// Campo di ricerca libera degli operatori con autocompletamento (GET /operatori/autocompleta):
/// [onScelto] riceve l'operatore scelto, o null quando il campo si svuota.
class CampoOperatore extends StatefulWidget {
  const CampoOperatore({super.key, required this.onScelto, this.etichetta = 'Operatore', this.iniziale, this.larghezza = 320});

  final ValueChanged<Map<String, dynamic>?> onScelto;
  final String etichetta;
  final String? iniziale;
  final double larghezza;

  @override
  State<CampoOperatore> createState() => _CampoOperatoreState();
}

class _CampoOperatoreState extends State<CampoOperatore> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  String _ultimaRicerca = '';
  List<Map<String, dynamic>> _ultimi = const [];

  Future<Iterable<Map<String, dynamic>>> _suggerimenti(TextEditingValue v) async {
    final q = v.text.trim();
    if (q.length < 2) return const [];
    if (q == _ultimaRicerca) return _ultimi;
    // una pausa breve: non una richiesta per ogni tasto
    await Future<void>.delayed(const Duration(milliseconds: 250));
    try {
      final risultato = await _api.autocompletaOperatori(q);
      _ultimaRicerca = q;
      _ultimi = risultato;
      return risultato;
    } catch (_) {
      return const [];
    }
  }

  static String _etichetta(Map<String, dynamic> o) =>
      [o['denominazione'] ?? o['ragione_sociale'], o['partita_iva'] ?? o['codice_fiscale']].whereType<String>().join(' · ');

  @override
  Widget build(BuildContext context) => SizedBox(
        width: widget.larghezza,
        child: Autocomplete<Map<String, dynamic>>(
          initialValue: TextEditingValue(text: widget.iniziale ?? ''),
          displayStringForOption: (o) => '${o['denominazione'] ?? o['ragione_sociale']}',
          optionsBuilder: _suggerimenti,
          onSelected: widget.onScelto,
          optionsViewBuilder: (context, scegli, opzioni) => Align(
            alignment: Alignment.topLeft,
            child: Material(
              elevation: 4,
              child: ConstrainedBox(
                constraints: BoxConstraints(maxHeight: 320, maxWidth: widget.larghezza + 120),
                child: ListView(shrinkWrap: true, padding: EdgeInsets.zero, children: [
                  for (final o in opzioni)
                    ListTile(
                      dense: true,
                      title: Text(_etichetta(o)),
                      subtitle: o['comune'] == null ? null : Text('${o['comune']}'),
                      onTap: () => scegli(o),
                    ),
                ]),
              ),
            ),
          ),
          fieldViewBuilder: (context, testo, fuoco, invia) => TextField(
            controller: testo,
            focusNode: fuoco,
            decoration: InputDecoration(
              labelText: widget.etichetta,
              hintText: 'Scrivi almeno 2 lettere',
              prefixIcon: const Icon(Icons.business),
              isDense: true,
              suffixIcon: ListenableBuilder(
                listenable: testo,
                builder: (context, _) => testo.text.isEmpty
                    ? const SizedBox.shrink()
                    : IconButton(
                        tooltip: 'Togli il filtro',
                        icon: const Icon(Icons.clear),
                        onPressed: () {
                          testo.clear();
                          widget.onScelto(null);
                        },
                      ),
              ),
            ),
            onChanged: (t) {
              if (t.isEmpty) widget.onScelto(null);
            },
            onSubmitted: (_) => invia(),
          ),
        ),
      );
}
