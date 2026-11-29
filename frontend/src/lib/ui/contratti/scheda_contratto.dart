import 'package:flutter/material.dart';

import '../comune/tabella_scheda.dart';
import '../comuni.dart';
import 'contratti_api.dart';
import 'contratti_elenco.dart';

/// Scheda singola di un contratto: i dati (tutte le colonne) e le schede annidate secondo la
/// famiglia (campo `schede` dell'API): accordo quadro → Contratti applicativi; affidamento e
/// contratto applicativo → Ordini di lavoro; tutti → Ruoli; incarico professionale → Ruoli
/// mappati (i ruoli che l'incarico copre sui contratti).
class SchedaContratto extends StatelessWidget {
  const SchedaContratto({
    super.key,
    required this.contratto,
    required this.riferimenti,
    required this.onAggiornato,
    this.solaLettura = false,
  });

  final Map<String, dynamic> contratto;
  final Map<String, dynamic> riferimenti;
  final void Function(Map<String, dynamic>) onAggiornato;
  final bool solaLettura;

  @override
  Widget build(BuildContext context) {
    final api = ContrattiApi(apiDi(context));
    final id = contratto['id'] as String;
    final annidate = (contratto['schede'] as List? ?? const []).cast<String>();
    final schede = <(String, IconData, Widget)>[
      (
        'Dati',
        Icons.article_outlined,
        SingleChildScrollView(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Wrap(spacing: 8, children: [
              PulsanteCreaAtto(contratto: contratto),
              if (contratto['ccnn'] != null) Chip(label: Text('Codice ${contratto['ccnn']}: ${contratto['codice'] ?? ''}')),
            ]),
            const SizedBox(height: 12),
            SchedaCampi(
              colonne: colonneContratti(riferimenti, modificabili: !solaLettura),
              riga: contratto,
              onSalvaCampo: solaLettura
                  ? null
                  : (riga, campo, valore) async {
                      try {
                        final nuovo = await api.modificaContratto(id, {campo: valore});
                        onAggiornato(nuovo);
                        return nuovo;
                      } catch (e) {
                        if (context.mounted) mostraErrore(context, e);
                        return null;
                      }
                    },
            ),
          ]),
        ),
      ),
      for (final s in annidate)
        switch (s) {
          'applicativi' => ('Contratti applicativi', Icons.account_tree_outlined,
              _Applicativi(contrattoId: id, riferimenti: riferimenti)),
          'ordini_lavoro' => ('Ordini di lavoro', Icons.assignment_outlined,
              _OrdiniLavoro(contrattoId: id, solaLettura: solaLettura)),
          'ruoli_mappati' => ('Ruoli', Icons.badge_outlined,
              _Ruoli(contrattoId: id, riferimenti: riferimenti, solaLettura: solaLettura, mappati: true)),
          _ => ('Ruoli', Icons.badge_outlined,
              _Ruoli(contrattoId: id, riferimenti: riferimenti, solaLettura: solaLettura)),
        },
    ];
    return DefaultTabController(
      length: schede.length,
      child: Column(children: [
        BarraSchede(schede: [for (final s in schede) Scheda(Icon(s.$2), s.$1)]),
        Expanded(
          child: TabBarView(physics: const NeverScrollableScrollPhysics(), children: [for (final s in schede) s.$3]),
        ),
      ]),
    );
  }
}

/// Contratti applicativi di un accordo quadro.
class _Applicativi extends StatefulWidget {
  const _Applicativi({required this.contrattoId, required this.riferimenti});

  final String contrattoId;
  final Map<String, dynamic> riferimenti;

  @override
  State<_Applicativi> createState() => _ApplicativiState();
}

class _ApplicativiState extends State<_Applicativi> {
  late final Future<List<Map<String, dynamic>>> _figli = ContrattiApi(apiDi(context)).applicativi(widget.contrattoId);
  Map<String, dynamic>? _selezionato;

  @override
  Widget build(BuildContext context) => Caricamento<List<Map<String, dynamic>>>(
        future: _figli,
        builder: (context, figli) => TabellaScheda(
          colonne: colonneContratti(widget.riferimenti, modificabili: false),
          righe: figli,
          vuota: 'Nessun contratto applicativo',
          titoloScheda: (r) => [r['cig'], r['oggetto']].whereType<String>().join(' – '),
          onSelezione: (r) => setState(() => _selezionato = r),
          azioni: [PulsanteCreaAtto(contratto: _selezionato)],
        ),
      );
}

/// Ordini di lavoro di un affidamento o di un contratto applicativo: progetto, avvio,
/// importo e capitolo contabile; ruoli e contabilità restano del contratto.
class _OrdiniLavoro extends StatefulWidget {
  const _OrdiniLavoro({required this.contrattoId, required this.solaLettura});

  final String contrattoId;
  final bool solaLettura;

  @override
  State<_OrdiniLavoro> createState() => _OrdiniLavoroState();
}

class _OrdiniLavoroState extends State<_OrdiniLavoro> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  late Future<Map<String, dynamic>> _ordini = _api.ordini(widget.contrattoId);
  Map<String, dynamic>? _selezionato;

  void _ricarica() => setState(() {
        _selezionato = null;
        _ordini = _api.ordini(widget.contrattoId);
      });

  Future<void> _esegui(Future<void> Function() azione) async {
    try {
      await azione();
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final m = !widget.solaLettura;
    return Caricamento<Map<String, dynamic>>(
      future: _ordini,
      riprova: _ricarica,
      builder: (context, dati) => TabellaScheda(
        colonne: [
          const ColonnaTabella('numero', 'N.', tipo: TipoColonna.intero, larghezza: 60),
          ColonnaTabella('oggetto', 'Oggetto', tipo: TipoColonna.testoLungo, larghezza: 340, modificabile: m),
          ColonnaTabella('progetto', 'Progetto', larghezza: 220, modificabile: m),
          ColonnaTabella('cup', 'CUP', larghezza: 140, modificabile: m),
          ColonnaTabella('data_avvio', 'Avvio', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
          ColonnaTabella('data_fine', 'Fine', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
          ColonnaTabella('importo', 'Importo', tipo: TipoColonna.importo, larghezza: 140, modificabile: m),
          ColonnaTabella('capitolo', 'Capitolo contabile', larghezza: 160, modificabile: m),
          ColonnaTabella('note', 'Note', tipo: TipoColonna.testoLungo, larghezza: 260, modificabile: m),
        ],
        righe: (dati['ordini'] as List).cast<Map<String, dynamic>>(),
        vuota: 'Nessun ordine di lavoro',
        titoloScheda: (r) => 'OdL n. ${r['numero']} ${r['progetto'] ?? ''}',
        onSelezione: (r) => setState(() => _selezionato = r),
        onSalvaCampo: widget.solaLettura ? null : (riga, campo, valore) => _api.modificaOrdine(riga['id'] as String, {campo: valore}),
        azioni: [
          Text('Totale: ${testoCella(const ColonnaTabella('t', '', tipo: TipoColonna.importo), {'t': dati['totale_importo']})}'),
          if (m) ...[
            FilledButton.tonalIcon(
              onPressed: () => _esegui(() => _api.nuovoOrdine(widget.contrattoId, {})),
              icon: const Icon(Icons.add),
              label: const Text('Nuovo ordine di lavoro'),
            ),
            IconButton(
              tooltip: 'Elimina l\'ordine selezionato',
              onPressed: _selezionato == null
                  ? null
                  : () async {
                      final o = _selezionato!;
                      if (await conferma(context, 'Eliminare l\'ordine di lavoro?', 'OdL n. ${o['numero']} sarà eliminato.')) {
                        await _esegui(() => _api.eliminaOrdine(o['id'] as String));
                      }
                    },
              icon: IconaElimina(attiva: _selezionato != null),
            ),
          ],
        ],
      ),
    );
  }
}

/// Ruoli del contratto (RUP, DL, CSE...). Con [mappati] (incarico professionale): i ruoli che
/// l'incarico copre, ciascuno sul contratto servito.
class _Ruoli extends StatefulWidget {
  const _Ruoli({required this.contrattoId, required this.riferimenti, required this.solaLettura, this.mappati = false});

  final String contrattoId;
  final Map<String, dynamic> riferimenti;
  final bool solaLettura;
  final bool mappati;

  @override
  State<_Ruoli> createState() => _RuoliState();
}

class _RuoliState extends State<_Ruoli> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  late Future<Map<String, dynamic>> _ruoli = _api.ruoli(widget.contrattoId);
  Map<String, dynamic>? _selezionato;

  List<(Object?, String)> get _tipiRuolo => [
        for (final t in (widget.riferimenti['tipi_ruolo'] as List).cast<Map<String, dynamic>>())
          if (t['attivo'] != false) (t['id'], '${t['codice'] ?? ''} ${t['nome']}'.trim()),
      ];

  void _ricarica() => setState(() {
        _selezionato = null;
        _ruoli = _api.ruoli(widget.contrattoId);
      });

  Future<void> _nuovo() async {
    Object? tipo;
    Map<String, dynamic>? servito;
    final persona = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => LiberaAllaFine(
        [persona],
        child: StatefulBuilder(
          builder: (c, aggiorna) => AlertDialog(
            title: Text(widget.mappati ? 'Mappa un ruolo dell\'incarico' : 'Nuovo ruolo'),
            content: SizedBox(
              width: 480,
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                DropdownButtonFormField<Object?>(
                  initialValue: tipo,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Ruolo *'),
                  items: [for (final (v, t) in _tipiRuolo) DropdownMenuItem(value: v, child: Text(t))],
                  onChanged: (v) => aggiorna(() => tipo = v),
                ),
                TextField(controller: persona, decoration: const InputDecoration(labelText: 'Persona')),
                if (widget.mappati) ...[
                  const SizedBox(height: 12),
                  _SceltaContratto(onScelto: (x) => aggiorna(() => servito = x)),
                  if (servito != null) Text('Contratto: ${servito!['cig'] ?? ''} ${servito!['oggetto']}'),
                ],
              ]),
            ),
            actions: [
              TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
              FilledButton(onPressed: tipo == null ? null : () => Navigator.pop(c, true), child: const Text('Aggiungi')),
            ],
          ),
        ),
      ),
    );
    if (ok != true) return;
    try {
      await _api.nuovoRuolo(widget.contrattoId, {
        'tipo_ruolo_id': tipo,
        if (persona.text.trim().isNotEmpty) 'persona': persona.text.trim(),
        if (servito != null) 'contratto_id': servito!['id'],
      });
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final m = !widget.solaLettura;
    return Caricamento<Map<String, dynamic>>(
      future: _ruoli,
      riprova: _ricarica,
      builder: (context, dati) {
        final righe = ((widget.mappati ? dati['ruoli_mappati'] : dati['ruoli']) as List? ?? const []).cast<Map<String, dynamic>>();
        return TabellaScheda(
          colonne: [
            ColonnaTabella('tipo_ruolo_id', 'Ruolo', tipo: TipoColonna.scelta, larghezza: 260, modificabile: m,
                scelte: _tipiRuolo, testo: (r) => '${r['ruolo'] ?? ''} ${r['nome_ruolo'] ?? ''}'.trim()),
            ColonnaTabella('persona', 'Persona', larghezza: 220, modificabile: m),
            ColonnaTabella('operatore_id', 'Professionista', larghezza: 220, testo: (r) => '${r['operatore'] ?? ''}'),
            if (widget.mappati)
              ColonnaTabella('contratto_id', 'Contratto servito', larghezza: 360,
                  testo: (r) => [r['contratto']?['cig'], r['contratto']?['oggetto']].whereType<String>().join(' – '))
            else
              ColonnaTabella('incarico_id', 'Affidato con l\'incarico', larghezza: 300,
                  testo: (r) => [r['incarico']?['cig'], r['incarico']?['oggetto']].whereType<String>().join(' – ')),
            ColonnaTabella('data_inizio', 'Dal', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
            ColonnaTabella('data_fine', 'Al', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
            ColonnaTabella('note', 'Note', tipo: TipoColonna.testoLungo, larghezza: 260, modificabile: m),
          ],
          righe: righe,
          vuota: widget.mappati ? 'Nessun ruolo mappato: aggiungi i ruoli che l\'incarico copre' : 'Nessun ruolo',
          titoloScheda: (r) => '${r['nome_ruolo'] ?? ''} – ${r['persona'] ?? ''}',
          onSelezione: (r) => setState(() => _selezionato = r),
          onSalvaCampo: widget.solaLettura ? null : (riga, campo, valore) => _api.modificaRuolo(riga['id'] as String, {campo: valore}),
          azioni: [
            if (m) ...[
              FilledButton.tonalIcon(
                onPressed: _nuovo,
                icon: const Icon(Icons.add),
                label: Text(widget.mappati ? 'Mappa un ruolo' : 'Nuovo ruolo'),
              ),
              IconButton(
                tooltip: 'Elimina il ruolo selezionato',
                onPressed: _selezionato == null
                    ? null
                    : () async {
                        final r = _selezionato!;
                        if (!await conferma(context, 'Eliminare il ruolo?', '${r['nome_ruolo']} – ${r['persona'] ?? ''}')) return;
                        try {
                          await _api.eliminaRuolo(r['id'] as String);
                          _ricarica();
                        } catch (e) {
                          if (context.mounted) mostraErrore(context, e);
                        }
                      },
                icon: IconaElimina(attiva: _selezionato != null),
              ),
            ],
          ],
        );
      },
    );
  }
}

/// Ricerca di un contratto per CIG, CUP, numero o oggetto (mappatura dei ruoli di un incarico).
class _SceltaContratto extends StatelessWidget {
  const _SceltaContratto({required this.onScelto});

  final ValueChanged<Map<String, dynamic>> onScelto;

  @override
  Widget build(BuildContext context) {
    final api = ContrattiApi(apiDi(context));
    return Autocomplete<Map<String, dynamic>>(
      displayStringForOption: (c) => [c['cig'], c['oggetto']].whereType<String>().join(' – '),
      optionsBuilder: (v) async {
        final q = v.text.trim();
        if (q.length < 2) return const [];
        try {
          return (await api.contratti({'q': q})).take(20);
        } catch (_) {
          return const [];
        }
      },
      onSelected: onScelto,
      fieldViewBuilder: (context, testo, fuoco, invia) => TextField(
        controller: testo,
        focusNode: fuoco,
        decoration: const InputDecoration(labelText: 'Contratto servito *', hintText: 'CIG, CUP, numero o oggetto'),
        onSubmitted: (_) => invia(),
      ),
    );
  }
}
