import 'package:flutter/material.dart';

import '../permessi.dart';
import '../comune/tabella_scheda.dart';
import '../comuni.dart';
import 'cig_contratto.dart';
import 'contratti_api.dart';
import 'contratti_elenco.dart';
import 'cronologia.dart';

/// Scheda singola di un contratto di NocoBase: i dati (tutte le colonne, con i tre oggetti: del
/// RUP, esteso e compatto), «CIG e CUP» (cig_contratto.dart) e le schede annidate
/// secondo la famiglia (campo `schede` dell'API): accordo quadro → Contratti applicativi;
/// affidamento e contratto applicativo → Ordini di lavoro (AURA) e Interventi (Bitrix24); tutti →
/// Ruoli (Bitrix24, sola lettura); servizio professionale → i ruoli che il professionista copre
/// sui contratti serviti; sempre la Cronologia (eventi con fonte, D2: cronologia.dart) e lo Storico
/// delle modifiche (trigger di NocoBase).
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
    final id = contratto['id'] as Object;
    final annidate = (contratto['schede'] as List? ?? const []).cast<String>();
    final schede = <(String, IconData, Widget)>[
      (
        'Dati',
        Icons.article_outlined,
        SingleChildScrollView(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Wrap(spacing: 8, children: [
              PulsanteCreaAtto(contratto: contratto, solaLettura: solaLettura),
              if (contratto['ccnn'] != null) Text('${contratto['ccnn']}: ${contratto['codice_appalti'] ?? ''}'),
              Text('${contratto['famiglia'] ?? ''} · fase ${contratto['stato'] ?? '—'}'),
            ]),
            const SizedBox(height: 12),
            SchedaCampi(
              colonne: colonneContratti(riferimenti, modificabili: !solaLettura),
              riga: contratto,
              onSalvaCampo: solaLettura
                  ? null
                  : (riga, campo, valore) async {
                      try {
                        final nuovo = await api.modificaContratto(id, {campoApiContratto(campo): valore});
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
      // CIG e CUP del contratto (0..n ciascuno, uno principale: contratto comune del 10/12)
      (
        'CIG e CUP',
        Icons.qr_code_2_outlined,
        CigContratto(contratto: contratto, riferimenti: riferimenti, solaLettura: solaLettura, onAggiornato: onAggiornato),
      ),
      for (final s in annidate)
        switch (s) {
          'applicativi' => ('Contratti applicativi', Icons.account_tree_outlined,
              _Applicativi(contrattoId: id, riferimenti: riferimenti)),
          'ordini_lavoro' => ('Ordini di lavoro', Icons.assignment_outlined,
              _OrdiniLavoro(contrattoId: id, solaLettura: solaLettura)),
          'interventi' => ('Interventi', Icons.construction_outlined, _Interventi(contrattoId: id)),
          'ruoli_mappati' => ('Ruoli coperti', Icons.badge_outlined, _Ruoli(contrattoId: id, mappati: true)),
          _ => ('Ruoli', Icons.badge_outlined, _Ruoli(contrattoId: id)),
        },
      ('Cronologia', Icons.timeline, CronologiaContratto(contrattoId: id, solaLettura: solaLettura)),
      ('Storico', Icons.history, _Storico(contrattoId: id)),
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

  final Object contrattoId;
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
          colonne: [
            ...colonneContratti(widget.riferimenti, modificabili: false).take(3),
            const ColonnaTabella('odl', 'OdL', tipo: TipoColonna.intero, larghezza: 70),
            const ColonnaTabella('odl_ordinato', 'Ordinato', tipo: TipoColonna.importo, larghezza: 140),
            const ColonnaTabella('odl_residuo', 'Residuo', tipo: TipoColonna.importo, larghezza: 140),
            ...colonneContratti(widget.riferimenti, modificabili: false).skip(3),
          ],
          righe: figli,
          vuota: 'Nessun contratto applicativo',
          titoloScheda: (r) => [r['codice'], r['titolo']].whereType<String>().join(' – '),
          onSelezione: (r) => setState(() => _selezionato = r),
          azioni: [PulsanteCreaAtto(contratto: _selezionato)],
        ),
      );
}

/// Ordini di lavoro di un affidamento o di un contratto applicativo: progetto, avvio,
/// importo e capitolo contabile; ruoli e contabilità restano del contratto.
class _OrdiniLavoro extends StatefulWidget {
  const _OrdiniLavoro({required this.contrattoId, required this.solaLettura});

  final Object contrattoId;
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
      builder: (context, dati) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        _RiepilogoOrdini(dati: dati),
        Expanded(child: TabellaScheda(
        colonne: [
          const ColonnaTabella('codice', 'OdL', larghezza: 150),
          ColonnaTabella('stato', 'Stato', tipo: TipoColonna.scelta, larghezza: 120, modificabile: m,
              scelte: [for (final st in (dati['stati'] as List? ?? const [])) (st, '$st')]),
          ColonnaTabella('oggetto', 'Oggetto', tipo: TipoColonna.testoLungo, larghezza: 340, modificabile: m),
          ColonnaTabella('sede_id', 'Sede', tipo: TipoColonna.scelta, larghezza: 240, modificabile: m,
              scelte: [for (final x in (dati['sedi'] as List? ?? const []).cast<Map<String, dynamic>>()) (x['id'], '${x['etichetta']}')]),
          ColonnaTabella('progetto', 'Progetto', larghezza: 220, modificabile: m),
          ColonnaTabella('cup', 'CUP', larghezza: 140, modificabile: m),
          ColonnaTabella('data_emissione', 'Emesso il', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
          ColonnaTabella('data_avvio', 'Avvio', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
          ColonnaTabella('data_fine', 'Fine', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
          ColonnaTabella('importo', 'Importo', tipo: TipoColonna.importo, larghezza: 140, modificabile: m),
          ColonnaTabella('capitolo', 'Capitolo contabile', larghezza: 160, modificabile: m),
          ColonnaTabella('note', 'Note', tipo: TipoColonna.testoLungo, larghezza: 260, modificabile: m),
        ],
        righe: (dati['ordini'] as List).cast<Map<String, dynamic>>(),
        vuota: 'Nessun ordine di lavoro',
        titoloScheda: (r) => '${r['codice'] ?? 'OdL n. ${r['numero']}'} ${r['progetto'] ?? ''}',
        onSelezione: (r) => setState(() => _selezionato = r),
        onSalvaCampo: widget.solaLettura ? null : (riga, campo, valore) => _api.modificaOrdine(riga['id'] as String, {campo: valore}),
        azioni: [
          // AURA: con «Mostra» (sola consultazione) visibili ma disattivati
          AzioneModifica(
            consultazione: !m,
            child: FilledButton.tonalIcon(
              onPressed: () => _esegui(() => _api.nuovoOrdine(widget.contrattoId, {})),
              icon: const Icon(Icons.add),
              label: const Text('Nuovo ordine di lavoro'),
            ),
          ),
          AzioneModifica(
            consultazione: !m,
            child: IconButton(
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
          ),
        ],
      )),
      ]),
    );
  }
}

/// Riepilogo degli ordini di lavoro: validi (gli annullati non contano), ordinato, importo del
/// contratto e residuo (rosso se negativo).
class _RiepilogoOrdini extends StatelessWidget {
  const _RiepilogoOrdini({required this.dati});
  final Map<String, dynamic> dati;

  @override
  Widget build(BuildContext context) {
    String euro(Object? v) => testoCella(const ColonnaTabella('v', '', tipo: TipoColonna.importo), {'v': v});
    final residuo = dati['residuo'] as num?;
    final tema = Theme.of(context);
    Widget voce(String titolo, String valore, {String? sotto, Color? colore}) => Card(
          margin: EdgeInsets.zero,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
              Text(titolo, style: tema.textTheme.labelMedium),
              Text(valore, style: tema.textTheme.titleLarge?.copyWith(color: colore ?? tema.colorScheme.primary)),
              if (sotto != null) Text(sotto, style: tema.textTheme.bodySmall),
            ]),
          ),
        );
    final annullati = (dati['annullati'] as num?)?.toInt() ?? 0;
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
      child: Wrap(spacing: 8, runSpacing: 8, children: [
        voce('Ordini validi', '${dati['ordini_validi'] ?? 0}', sotto: annullati > 0 ? '$annullati annullati' : null),
        voce('Ordinato', euro(dati['ordinato'])),
        voce('Importo del contratto', dati['importo_contratto'] == null ? '—' : euro(dati['importo_contratto'])),
        voce('Residuo', residuo == null ? '—' : euro(residuo),
            colore: residuo != null && residuo < 0 ? tema.colorScheme.error : null),
      ]),
    );
  }
}

/// Ruoli del contratto (specchio dei Ruoli di Bitrix24, D87, sola lettura): chi serve il contratto
/// (DL, CSE, DEC... dal contratto del professionista o da un collega). Con [mappati] (servizio
/// professionale): i ruoli che il professionista copre con questo contratto, ciascuno sul
/// contratto servito.
class _Ruoli extends StatefulWidget {
  const _Ruoli({required this.contrattoId, this.mappati = false});

  final Object contrattoId;
  final bool mappati;

  @override
  State<_Ruoli> createState() => _RuoliState();
}

class _RuoliState extends State<_Ruoli> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  late Future<Map<String, dynamic>> _ruoli = _api.ruoli(widget.contrattoId);

  void _ricarica() {
    setState(() {
      _ruoli = _api.ruoli(widget.contrattoId);
    });
  }

  static String _breve(Object? c) =>
      c is Map ? [c['codice'], c['titolo']].whereType<String>().join(' – ') : '';

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _ruoli,
        riprova: _ricarica,
        builder: (context, dati) {
          final righe = ((widget.mappati ? dati['ruoli_mappati'] : dati['ruoli']) as List? ?? const []).cast<Map<String, dynamic>>();
          return TabellaScheda(
            colonne: [
              const ColonnaTabella('tipo_ruolo', 'Ruolo', larghezza: 260),
              const ColonnaTabella('titolo', 'Titolo', larghezza: 260),
              const ColonnaTabella('collega', 'Collega', larghezza: 180),
              if (widget.mappati)
                ColonnaTabella('contratto_servito_id', 'Contratto servito', larghezza: 360,
                    testo: (r) => _breve(r['contratto_servito']))
              else
                ColonnaTabella('contratto_id', 'Con il contratto del professionista', larghezza: 360,
                    testo: (r) => _breve(r['contratto'])),
              const ColonnaTabella('stato', 'Fase (Bitrix24)', larghezza: 130),
              const ColonnaTabella('data_inizio', 'Dal', tipo: TipoColonna.data, larghezza: 110),
              const ColonnaTabella('data_fine', 'Al', tipo: TipoColonna.data, larghezza: 110),
              const ColonnaTabella('compenso', 'Compenso', tipo: TipoColonna.importo, larghezza: 130),
            ],
            righe: righe,
            vuota: dati['avviso'] as String? ?? 'Nessun ruolo',
            titoloScheda: (r) => '${r['tipo_ruolo'] ?? ''} – ${r['titolo'] ?? ''}',
            azioni: const [
              Text.rich(TextSpan(children: [
                WidgetSpan(child: Icon(Icons.lock_outline, size: 16)),
                TextSpan(text: ' Ruoli di Bitrix24: si modificano in Bitrix24'),
              ])),
            ],
          );
        },
      );
}

/// Interventi di Bitrix24 collegati al contratto (specchio in NocoBase, sola lettura).
class _Interventi extends StatelessWidget {
  const _Interventi({required this.contrattoId});

  final Object contrattoId;

  @override
  Widget build(BuildContext context) => Caricamento<List<Map<String, dynamic>>>(
        future: ContrattiApi(apiDi(context)).interventi(contrattoId),
        builder: (context, righe) => TabellaScheda(
          colonne: const [
            ColonnaTabella('codice', 'Codice', larghezza: 100),
            ColonnaTabella('titolo', 'Titolo', tipo: TipoColonna.testoLungo, larghezza: 360),
            ColonnaTabella('categoria', 'Categoria', larghezza: 100),
            ColonnaTabella('stato', 'Fase (Bitrix24)', larghezza: 140),
            ColonnaTabella('ordine_di_lavoro', 'Ordine di lavoro', larghezza: 130),
            ColonnaTabella('importo', 'Importo', tipo: TipoColonna.importo, larghezza: 130),
            ColonnaTabella('data_inizio', 'Inizio', tipo: TipoColonna.data, larghezza: 110),
            ColonnaTabella('data_fine', 'Fine', tipo: TipoColonna.data, larghezza: 110),
            ColonnaTabella('rup_nome', 'RUP', larghezza: 160),
          ],
          righe: righe,
          vuota: 'Nessun intervento collegato',
          titoloScheda: (r) => '${r['codice'] ?? ''} ${r['titolo'] ?? ''}',
        ),
      );
}

/// Storico delle modifiche del contratto (scritto dal trigger di NocoBase, anche per le modifiche
/// fatte da AURA e dalle copie notturne).
class _Storico extends StatelessWidget {
  const _Storico({required this.contrattoId});

  final Object contrattoId;

  @override
  Widget build(BuildContext context) => Caricamento<List<Map<String, dynamic>>>(
        future: ContrattiApi(apiDi(context)).storico(contrattoId),
        builder: (context, righe) => TabellaScheda(
          colonne: const [
            ColonnaTabella('il', 'Quando', larghezza: 160),
            ColonnaTabella('campo', 'Colonna', larghezza: 160),
            ColonnaTabella('prima', 'Prima', tipo: TipoColonna.testoLungo, larghezza: 280),
            ColonnaTabella('dopo', 'Dopo', tipo: TipoColonna.testoLungo, larghezza: 280),
            ColonnaTabella('utente', 'Utente', larghezza: 160),
          ],
          righe: righe,
          vuota: 'Nessuna modifica registrata',
          titoloScheda: (r) => '${r['campo']} – ${r['il']}',
        ),
      );
}
