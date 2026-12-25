import 'package:flutter/material.dart';

import '../permessi.dart';
import '../comune/ricerca_documenti.dart'; // A2: Cerca nei documenti
import '../comune/tabella_scheda.dart';
import '../comuni.dart';
import '../manutenzione/nuovi_impianti_page.dart';
import 'cig_contratto.dart';
import 'contratti_api.dart';
import 'contratti_elenco.dart';
import 'cronologia.dart';
import 'tabelle_riferimento.dart';

/// Scheda singola di un contratto: i dati (tutte le colonne, con i tre oggetti: del RUP, esteso e
/// compatto), «CIG e CUP» (cig_contratto.dart) e le schede annidate
/// secondo la famiglia (campo `schede` dell'API): accordo quadro → Contratti applicativi;
/// tutte le altre famiglie → Ordini di lavoro (dal 19/12/2026 unico oggetto al posto degli
/// Interventi, decisione dell'utente: «gli interventi sono superati, diventano OdL per tutti»);
/// tutti → Ruoli; servizio professionale → i ruoli che il professionista copre sui contratti
/// serviti; sempre la Cronologia (eventi con fonte, D2: cronologia.dart), i Documenti
/// (A2: ricerca nel testo dei file della cartella, comune/ricerca_documenti.dart), i Nuovi impianti con i loro
/// adempimenti (23/12/2026, per chi vede Manutenzione → Nuovi impianti) e lo Storico
/// delle modifiche (trigger del database). I ruoli erano specchi di Bitrix24: dal 18/12/2026 si
/// scrivono in AURA (decisione dell'utente: AURA autonoma da Bitrix24).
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
    final nuoviImpianti = vedeScheda(context, 'manutenzione', 'Nuovi impianti');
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
              if (nuoviImpianti)
                Builder(
                  builder: (c) => AdempimentiDelContratto(
                    key: ValueKey('adempimenti-$id'),
                    contrattoId: id,
                    // Nuovi impianti è la penultima scheda (dopo c'è lo Storico)
                    onApri: () => DefaultTabController.of(c).animateTo(DefaultTabController.of(c).length - 2),
                  ),
                ),
            ]),
            const SizedBox(height: 12),
            SchedaCampi(
              colonne: colonneContratti(riferimenti, modificabili: !solaLettura),
              riga: contratto,
              onSalvaCampo: solaLettura
                  ? null
                  // un errore resta alla casella, che lo mostra sotto di sé e torna al valore di prima
                  : (riga, campo, valore) async {
                      final nuovo = await api.modificaContratto(id, {campoApiContratto(campo): valore});
                      onAggiornato(nuovo);
                      return nuovo;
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
              _OrdiniLavoro(contrattoId: id, riferimenti: riferimenti, solaLettura: solaLettura)),
          'ruoli_mappati' => ('Ruoli coperti', Icons.badge_outlined,
              _Ruoli(contrattoId: id, riferimenti: riferimenti, mappati: true, solaLettura: solaLettura)),
          _ => ('Ruoli', Icons.badge_outlined, _Ruoli(contrattoId: id, riferimenti: riferimenti, solaLettura: solaLettura)),
        },
      ('Cronologia', Icons.timeline, CronologiaContratto(contrattoId: id, solaLettura: solaLettura)),
      ('Documenti', Icons.manage_search, CercaNeiDocumenti(contrattoId: id)), // A2: ricerca nel testo dei file
      if (nuoviImpianti)
        (
          'Nuovi impianti',
          Icons.add_task_outlined,
          PermessoScheda.di(context, 'manutenzione', 'Nuovi impianti',
              child: NuoviImpiantiElenco(key: ValueKey('nuovi-impianti-$id'), contratto: {'id': id, 'codice': contratto['codice'], 'titolo': contratto['titolo']})),
        ),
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
          titolo: 'Contratti applicativi',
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

/// Ordini di lavoro del contratto (19/12/2026: al posto degli interventi, in tutte le famiglie tranne
/// gli accordi quadro). Nome «AQ03CA04 OdL 02»; ogni OdL ha importo, inizio e fine dei lavori. Fuori dai
/// contratti applicativi (`contabilita_per_odl`) ogni OdL ha la sua contabilità: sottocartella
/// «OdL NN» in 49_Contab, atti contabili collegati, contabilizzato, liquidato e residuo; nei contratti
/// applicativi SAL e certificati di pagamento seguono il contratto.
class _OrdiniLavoro extends StatefulWidget {
  const _OrdiniLavoro({required this.contrattoId, required this.riferimenti, required this.solaLettura});

  final Object contrattoId;
  final Map<String, dynamic> riferimenti;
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

  List<(Object?, String)> get _classificazioni => [
        for (final c in (widget.riferimenti['classificazioni'] as List? ?? const []).cast<Map<String, dynamic>>())
          (c['id'] as Object?, '${c['sigla']} – ${c['denominazione']}'),
      ];

  @override
  Widget build(BuildContext context) {
    final m = !widget.solaLettura;
    return Caricamento<Map<String, dynamic>>(
      future: _ordini,
      riprova: _ricarica,
      builder: (context, dati) {
        final contabilita = dati['contabilita_per_odl'] == true;
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          _RiepilogoOrdini(dati: dati),
          Expanded(
              child: TabellaScheda(
                nuovo: AzioneModifica(
                consultazione: !m,
                child: FilledButton.tonalIcon(
                  onPressed: () => _esegui(() => _api.nuovoOrdine(widget.contrattoId, {})),
                  icon: const Icon(Icons.add),
                  label: const Text('Nuovo ordine di lavoro'),
                ),
              ),
            titolo: 'Ordini di lavoro',
            solaConsultazione: widget.solaLettura ? true : null,
            colonne: [
              const ColonnaTabella('nome', 'OdL', larghezza: 170),
              ColonnaTabella('stato', 'Stato', tipo: TipoColonna.scelta, larghezza: 120, modificabile: m,
                  scelte: [for (final st in (dati['stati'] as List? ?? const [])) (st, '$st')]),
              ColonnaTabella('oggetto', 'Oggetto', tipo: TipoColonna.testoLungo, larghezza: 340, modificabile: m),
              ColonnaTabella('importo', 'Importo', tipo: TipoColonna.importo, larghezza: 140, modificabile: m),
              ColonnaTabella('data_avvio', 'Inizio lavori', tipo: TipoColonna.data, larghezza: 120, modificabile: m),
              ColonnaTabella('data_fine', 'Fine lavori', tipo: TipoColonna.data, larghezza: 120, modificabile: m),
              if (contabilita) ...const [
                ColonnaTabella('contabilizzato', 'Contabilizzato', tipo: TipoColonna.importo, larghezza: 140),
                ColonnaTabella('liquidato', 'Liquidato', tipo: TipoColonna.importo, larghezza: 140),
                ColonnaTabella('residuo_contabile', 'Residuo', tipo: TipoColonna.importo, larghezza: 140),
                ColonnaTabella('atti_contabili', 'Atti contabili', tipo: TipoColonna.intero, larghezza: 110),
                ColonnaTabella('cartella_contabile', 'Cartella', larghezza: 160),
              ],
              ColonnaTabella('sede_id', 'Sede', tipo: TipoColonna.scelta, larghezza: 240, modificabile: m,
                  scelte: [for (final x in (dati['sedi'] as List? ?? const []).cast<Map<String, dynamic>>()) (x['id'], '${x['etichetta']}')]),
              ColonnaTabella('categoria', 'Categoria', tipo: TipoColonna.scelta, larghezza: 120, modificabile: m,
                  scelte: [for (final c in (dati['categorie'] as List? ?? const [])) (c, '$c')]),
              ColonnaTabella('classificazione_id', 'Classificazione', tipo: TipoColonna.scelta, larghezza: 200, modificabile: m,
                  scelte: _classificazioni),
              ColonnaTabella('progetto', 'Progetto', larghezza: 220, modificabile: m),
              ColonnaTabella('cup', 'CUP', larghezza: 140, modificabile: m),
              ColonnaTabella('data_emissione', 'Emesso il', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
              ColonnaTabella('capitolo', 'Capitolo contabile', larghezza: 160, modificabile: m),
              ColonnaTabella('rup_nome', 'RUP', larghezza: 160, modificabile: m),
              ColonnaTabella('note', 'Note', tipo: TipoColonna.testoLungo, larghezza: 260, modificabile: m),
              const ColonnaTabella('codice_precedente', 'Già intervento', larghezza: 120),
            ],
            righe: (dati['ordini'] as List).cast<Map<String, dynamic>>(),
            vuota: 'Nessun ordine di lavoro',
            titoloScheda: (r) => [r['nome'] ?? 'OdL ${r['numero']}', r['oggetto']].whereType<String>().join(' – '),
            onSelezione: (r) => setState(() => _selezionato = r),
            onSalvaCampo: widget.solaLettura ? null : (riga, campo, valore) => _api.modificaOrdine(riga['id'] as String, {campo: valore}),
            azioni: [
              // AURA: con «Mostra» (sola consultazione) visibili ma disattivati
              AzioneModifica(
                consultazione: !m,
                child: IconButton(
                  tooltip: 'Elimina l\'ordine selezionato',
                  onPressed: _selezionato == null
                      ? null
                      : () async {
                          final o = _selezionato!;
                          if (await conferma(context, 'Eliminare l\'ordine di lavoro?',
                              '${o['nome'] ?? 'OdL ${o['numero']}'} sarà eliminato (con atti collegati si può solo annullare).')) {
                            await _esegui(() => _api.eliminaOrdine(o['id'] as String));
                          }
                        },
                  icon: IconaElimina(attiva: _selezionato != null),
                ),
              ),
            ],
          )),
        ]);
      },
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
        voce('Contabilità', dati['contabilita_per_odl'] == true ? 'per OdL' : 'del contratto',
            sotto: dati['contabilita_per_odl'] == true
                ? 'ogni OdL: cartella «OdL NN» in 49_Contab, SAL e certificati propri'
                : 'contratto applicativo: SAL e certificati seguono il contratto'),
      ]),
    );
  }
}

/// Pulsanti «Nuovo» ed «Elimina» (chiude: valido_al) delle schede annidate scritte da AURA.
List<Widget> _azioniRiga({
  required bool solaLettura,
  required String nuovo,
  required VoidCallback onNuovo,
  required Map<String, dynamic>? selezionata,
  required VoidCallback onElimina,
}) =>
    [
      // con «Mostra» (sola consultazione) visibili ma disattivati
      AzioneModifica(
        consultazione: solaLettura,
        child: FilledButton.tonalIcon(onPressed: onNuovo, icon: const Icon(Icons.add), label: Text(nuovo)),
      ),
      AzioneModifica(
        consultazione: solaLettura,
        child: IconButton(
          tooltip: 'Elimina la riga selezionata (resta nello storico come chiusa)',
          onPressed: selezionata == null ? null : onElimina,
          icon: IconaElimina(attiva: selezionata != null),
        ),
      ),
    ];

List<String> _tipiRuolo(Map<String, dynamic> rif) => [for (final t in (rif['tipi_ruolo'] as List? ?? const [])) '$t'];

/// Ruoli del contratto (D87): chi serve il contratto (DL, CSE, DEC... dal contratto del
/// professionista o da un collega). Con [mappati] (servizio professionale): i ruoli che il
/// professionista copre con questo contratto, ciascuno sul contratto servito. Dal 18/12/2026 si
/// scrivono in AURA (prima specchio dei Ruoli di Bitrix24).
class _Ruoli extends StatefulWidget {
  const _Ruoli({required this.contrattoId, required this.riferimenti, this.mappati = false, this.solaLettura = false});

  final Object contrattoId;
  final Map<String, dynamic> riferimenti;
  final bool mappati;
  final bool solaLettura;

  @override
  State<_Ruoli> createState() => _RuoliState();
}

class _RuoliState extends State<_Ruoli> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  late Future<Map<String, dynamic>> _ruoli = _api.ruoli(widget.contrattoId);
  Map<String, dynamic>? _selezionato;

  void _ricarica() {
    setState(() {
      _selezionato = null;
      _ruoli = _api.ruoli(widget.contrattoId);
    });
  }

  static String _breve(Object? c) =>
      c is Map ? [c['codice'], c['titolo']].whereType<String>().join(' – ') : '';

  Future<void> _nuovo() async {
    final dati = await chiediNuovaRiga(context, widget.mappati ? 'Nuovo ruolo coperto' : 'Nuovo ruolo', [
      campoNuovo('tipo_ruolo', 'Ruolo', scelte: [for (final t in _tipiRuolo(widget.riferimenti)) (t, t)]),
      campoNuovo('titolo', 'Titolo', obbligatorio: true),
      if (widget.mappati)
        campoNuovo('contratto_servito_id', 'Contratto servito (id)', obbligatorio: true, aiuto: 'id del contratto servito')
      else
        campoNuovo('collega', 'Collega', aiuto: 'nome del collega interno, se il ruolo non è di un professionista'),
    ]);
    if (dati == null) return;
    if (dati['contratto_servito_id'] is String) {
      dati['contratto_servito_id'] = int.tryParse(dati['contratto_servito_id'] as String) ?? dati['contratto_servito_id'];
    }
    try {
      await _api.nuovoRuolo(widget.contrattoId, dati, mappato: widget.mappati);
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _elimina() async {
    final r = _selezionato!;
    if (!await conferma(context, 'Eliminare il ruolo?', '«${r['titolo'] ?? ''}» sarà chiuso (non si cancella).')) return;
    try {
      await _api.eliminaRuolo(r['id'] as Object);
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
          titolo: widget.mappati ? 'Ruoli nei contratti serviti' : 'Ruoli',
          solaConsultazione: widget.solaLettura ? true : null,
          colonne: [
            ColonnaTabella('tipo_ruolo', 'Ruolo', tipo: TipoColonna.scelta, larghezza: 260, modificabile: m,
                scelte: [for (final t in _tipiRuolo(widget.riferimenti)) (t, t)]),
            ColonnaTabella('titolo', 'Titolo', larghezza: 260, modificabile: m),
            ColonnaTabella('collega', 'Collega', larghezza: 180, modificabile: m),
            if (widget.mappati)
              ColonnaTabella('contratto_servito_id', 'Contratto servito', larghezza: 360,
                  testo: (r) => _breve(r['contratto_servito']))
            else
              ColonnaTabella('contratto_id', 'Con il contratto del professionista', larghezza: 360,
                  testo: (r) => _breve(r['contratto'])),
            ColonnaTabella('stato', 'Fase', tipo: TipoColonna.scelta, larghezza: 130, modificabile: m,
                scelte: _fasi(widget.riferimenti)),
            ColonnaTabella('data_inizio', 'Dal', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
            ColonnaTabella('data_fine', 'Al', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
            ColonnaTabella('compenso', 'Compenso', tipo: TipoColonna.importo, larghezza: 130, modificabile: m),
            ColonnaTabella('note', 'Note', tipo: TipoColonna.testoLungo, larghezza: 260, modificabile: m),
            const ColonnaTabella('bitrix_id', 'ID Bitrix24', tipo: TipoColonna.intero, larghezza: 100),
          ],
          righe: righe,
          vuota: dati['avviso'] as String? ?? 'Nessun ruolo',
          titoloScheda: (r) => '${r['tipo_ruolo'] ?? ''} – ${r['titolo'] ?? ''}',
          onSelezione: (r) => setState(() => _selezionato = r),
          onSalvaCampo: widget.solaLettura ? null : (riga, campo, valore) => _api.modificaRuolo(riga['id'] as Object, {campo: valore}),
          azioni: _azioniRiga(
            solaLettura: widget.solaLettura,
            nuovo: 'Nuovo ruolo',
            onNuovo: _nuovo,
            selezionata: _selezionato,
            onElimina: _elimina,
          ),
        );
      },
    );
  }
}

/// Storico delle modifiche del contratto (scritto dal trigger del database, anche per le modifiche
/// fatte da AURA e dalle copie notturne).
class _Storico extends StatelessWidget {
  const _Storico({required this.contrattoId});

  final Object contrattoId;

  @override
  Widget build(BuildContext context) => Caricamento<List<Map<String, dynamic>>>(
        future: ContrattiApi(apiDi(context)).storico(contrattoId),
        builder: (context, righe) => TabellaScheda(
          titolo: 'Storico del contratto',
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

/// Fasi dei ruoli: lo stesso elenco dei contratti (riferimenti['fasi']).
List<(Object?, String)> _fasi(Map<String, dynamic> riferimenti) =>
    [for (final f in (riferimenti['fasi'] as List? ?? const [])) (f as Object?, '$f')];
