import 'dart:async';

import 'package:flutter/material.dart';

import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comune/tabella_scheda.dart';
import '../comuni.dart';
import 'contratti_api.dart';

/// Colonne degli operatori economici (tutte, come nell'esportazione CSV).
List<ColonnaTabella> colonneOperatori({bool modificabili = true}) {
  final m = modificabili;
  return [
    ColonnaTabella('ragione_sociale', 'Ragione sociale', larghezza: 300, modificabile: m),
    ColonnaTabella('partita_iva', 'Partita IVA', larghezza: 130, modificabile: m),
    ColonnaTabella('codice_fiscale', 'Codice fiscale', larghezza: 170, modificabile: m),
    ColonnaTabella('forma_giuridica', 'Forma giuridica', larghezza: 150, modificabile: m),
    ColonnaTabella('indirizzo', 'Indirizzo', larghezza: 260, modificabile: m),
    ColonnaTabella('cap', 'CAP', larghezza: 80, modificabile: m),
    ColonnaTabella('comune', 'Comune', larghezza: 160, modificabile: m),
    ColonnaTabella('provincia', 'Prov.', larghezza: 70, modificabile: m),
    ColonnaTabella('pec', 'PEC', larghezza: 240, modificabile: m),
    ColonnaTabella('email', 'E-mail', larghezza: 220, modificabile: m),
    ColonnaTabella('telefono', 'Telefono', larghezza: 140, modificabile: m),
    ColonnaTabella('referente', 'Referente', larghezza: 180, modificabile: m),
    ColonnaTabella('note', 'Note', tipo: TipoColonna.testoLungo, larghezza: 300, modificabile: m),
  ];
}

/// Voce "Operatori": elenco con ricerca libera, vista doppia Elenco/Scheda, nuovo operatore,
/// importazione da CSV ed esportazione in CSV (dati presenti o modello vuoto).
class OperatoriPage extends StatefulWidget {
  const OperatoriPage({super.key, this.solaLettura = false});

  final bool solaLettura;

  @override
  State<OperatoriPage> createState() => _OperatoriPageState();
}

class _OperatoriPageState extends State<OperatoriPage> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  final _ricerca = TextEditingController();
  Timer? _attesa;
  late Future<List<Map<String, dynamic>>> _operatori;
  Map<String, dynamic>? _selezionato;

  @override
  void initState() {
    super.initState();
    _operatori = _api.operatori();
  }

  @override
  void dispose() {
    _attesa?.cancel();
    _ricerca.dispose();
    super.dispose();
  }

  void _ricarica() => setState(() {
        _selezionato = null;
        _operatori = _api.operatori(q: _ricerca.text.trim());
      });

  void _suRicerca(String _) {
    _attesa?.cancel();
    _attesa = Timer(const Duration(milliseconds: 350), _ricarica);
  }

  Future<void> _importa() async {
    final file = await scegliFile(const ['csv', 'txt', 'xlsx']);
    if (file == null) return;
    try {
      final esito = await _api.importaOperatori(file.name, file.bytes);
      if (!mounted) return;
      final scartati = (esito['scartati'] as List).cast<Map<String, dynamic>>();
      await showDialog<void>(
        context: context,
        builder: (c) => AlertDialog(
          title: const Text('Importazione degli operatori'),
          content: SizedBox(
            width: 480,
            child: SingleChildScrollView(
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('Nuovi: ${esito['creati']} · aggiornati: ${esito['aggiornati']} · scartati: ${scartati.length}'),
                for (final s in scartati) Text('Riga ${s['riga']}: ${s['motivo']}'),
              ]),
            ),
          ),
          actions: [FilledButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
        ),
      );
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _scarica({required bool modello}) => salvaFile(
        _api.api,
        _api.percorsoCsvOperatori(),
        modello ? 'modello_operatori.csv' : 'operatori.csv',
        query: modello ? {'modello': '1'} : null,
      );

  Future<void> _nuovo() async {
    final nome = TextEditingController(), piva = TextEditingController(), cf = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => LiberaAllaFine(
        [nome, piva, cf],
        child: AlertDialog(
          title: const Text('Nuovo operatore'),
          content: SizedBox(
            width: 440,
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              TextField(controller: nome, autofocus: true, decoration: const InputDecoration(labelText: 'Ragione sociale *')),
              TextField(controller: piva, decoration: const InputDecoration(labelText: 'Partita IVA')),
              TextField(controller: cf, decoration: const InputDecoration(labelText: 'Codice fiscale')),
              const SizedBox(height: 8),
              const Text('Gli altri dati si completano nella scheda.'),
            ]),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
            FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Crea')),
          ],
        ),
      ),
    );
    if (ok != true) return;
    try {
      await _api.nuovoOperatore({
        'ragione_sociale': nome.text.trim(),
        if (piva.text.trim().isNotEmpty) 'partita_iva': piva.text.trim(),
        if (cf.text.trim().isNotEmpty) 'codice_fiscale': cf.text.trim(),
      });
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _elimina(Map<String, dynamic> o) async {
    if (!await conferma(context, 'Eliminare l\'operatore?', '«${o['ragione_sociale']}» sarà eliminato. '
        'Un operatore con contratti non si può eliminare.')) {
      return;
    }
    try {
      await _api.eliminaOperatore(o['id'] as String);
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
          child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            SizedBox(
              width: 360,
              child: TextField(
                controller: _ricerca,
                decoration: const InputDecoration(
                  prefixIcon: Icon(Icons.search),
                  labelText: 'Cerca',
                  hintText: 'Ragione sociale, partita IVA, codice fiscale, comune',
                  isDense: true,
                ),
                onChanged: _suRicerca,
              ),
            ),
            if (!widget.solaLettura)
              OutlinedButton.icon(onPressed: _importa, icon: const Icon(Icons.upload_file), label: const Text('Importa operatori')),
            MenuAnchor(
              builder: (context, menu, _) => OutlinedButton.icon(
                onPressed: () => menu.isOpen ? menu.close() : menu.open(),
                icon: const Icon(Icons.download),
                label: const Text('Scarica CSV'),
              ),
              menuChildren: [
                MenuItemButton(
                  leadingIcon: const Icon(Icons.table_view),
                  onPressed: () => _scarica(modello: false),
                  child: const Text('Operatori presenti'),
                ),
                MenuItemButton(
                  leadingIcon: const Icon(Icons.insert_drive_file_outlined),
                  onPressed: () => _scarica(modello: true),
                  child: const Text('Modello vuoto da compilare'),
                ),
              ],
            ),
          ]),
        ),
        Expanded(
          child: Caricamento<List<Map<String, dynamic>>>(
            future: _operatori,
            riprova: _ricarica,
            builder: (context, operatori) => TabellaScheda(
              colonne: colonneOperatori(modificabili: !widget.solaLettura),
              righe: operatori,
              vuota: _ricerca.text.isEmpty ? 'Nessun operatore: importali da CSV' : 'Nessun operatore trovato',
              titoloScheda: (r) => '${r['ragione_sociale']}',
              onSelezione: (r) => setState(() => _selezionato = r),
              onSalvaCampo: widget.solaLettura
                  ? null
                  : (riga, campo, valore) => _api.modificaOperatore(riga['id'] as String, {campo: valore}),
              azioni: [
                if (!widget.solaLettura) ...[
                  FilledButton.tonalIcon(onPressed: _nuovo, icon: const Icon(Icons.add), label: const Text('Nuovo operatore')),
                  IconButton(
                    tooltip: 'Elimina l\'operatore selezionato',
                    onPressed: _selezionato == null ? null : () => _elimina(_selezionato!),
                    icon: IconaElimina(attiva: _selezionato != null),
                  ),
                ],
              ],
            ),
          ),
        ),
      ]);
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
      [o['ragione_sociale'], o['partita_iva'] ?? o['codice_fiscale']].whereType<String>().join(' · ');

  @override
  Widget build(BuildContext context) => SizedBox(
        width: widget.larghezza,
        child: Autocomplete<Map<String, dynamic>>(
          initialValue: TextEditingValue(text: widget.iniziale ?? ''),
          displayStringForOption: (o) => '${o['ragione_sociale']}',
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
