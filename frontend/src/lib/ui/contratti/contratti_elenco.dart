import 'package:flutter/material.dart';

import '../permessi.dart';
import '../comune/tabella_scheda.dart';
import '../comuni.dart';
import '../navigazione.dart';
import 'aggiungi_contratto.dart';
import 'contratti_api.dart';
import 'operatori.dart';
import 'affidamenti_comune.dart' show etichetteFinanziamenti, etichetteNature, etichetteProcedure, scelteRiferimento;
import 'scheda_contratto.dart';

List<Map<String, dynamic>> _lista(Map<String, dynamic> rif, String chiave) =>
    (rif[chiave] as List? ?? const []).cast<Map<String, dynamic>>();

/// Lettere delle categorie del codice AAXNN di una famiglia (filtro rapido): I ed E sono i
/// Servizi professionali, le altre gli affidamenti; Diretti, Accordi quadro, Contratti
/// applicativi, Gare e Global le hanno tutte.
List<(String, String)> categorieDellaFamiglia(Map<String, dynamic> rif, String? macro) {
  // macro può indicare più famiglie insieme ("affidamento|servizio_professionale"): si uniscono le lettere
  final famiglie = macro?.split('|').toSet();
  bool ammessa(String codice) {
    if (famiglie == null || famiglie.length != 1) return true;
    final professionale = codice == 'I' || codice == 'E';
    if (famiglie.contains('servizio_professionale')) return professionale;
    if (famiglie.contains('affidamento')) return !professionale;
    return true;
  }

  return [
    for (final c in _lista(rif, 'categorie'))
      if (ammessa(c['codice'] as String)) (c['codice'] as String, c['nome'] as String),
  ];
}

/// Tutte le colonne di un contratto. Codice, anno, categoria, progressivo e sigla sono fissi dalla
/// creazione (il codice lo assegna il database); fase e classificazione si scelgono in AURA (dal
/// 18/12/2026; prima le decideva Bitrix24). Il RUP si sceglie dalla tabella rup, il codice degli
/// appalti tra quelli della tabella dei codici. L'ID Bitrix24 è tecnico: si vede, non si scrive.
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
    // i tre oggetti (contratto comune del 10/12): quello scritto dal RUP nel modulo, l'esteso
    // validato dagli amministrativi (titolo = i suoi primi 255 caratteri, per Bitrix24) e il
    // compatto (25 caratteri, nome della cartella; colonna oggetto_breve dell'archivio)
    ColonnaTabella('oggetto_esteso', 'Oggetto esteso', tipo: TipoColonna.testoLungo, larghezza: 420, modificabile: m,
        testo: (r) => '${r['oggetto_esteso'] ?? r['titolo'] ?? ''}'),
    ColonnaTabella('oggetto_compatto', 'Oggetto compatto (cartella)', larghezza: 200, modificabile: m,
        testo: (r) => '${r['oggetto_compatto'] ?? r['oggetto_breve'] ?? ''}'),
    const ColonnaTabella('oggetto_rup', 'Oggetto del RUP (modulo)', tipo: TipoColonna.testoLungo, larghezza: 360),
    ColonnaTabella('tipo_contratto_id', 'Tipo', tipo: TipoColonna.scelta, larghezza: 200, modificabile: m, scelte: tipi,
        testo: (r) => '${r['tipo'] ?? ''}'),
    ColonnaTabella('stato', 'Fase', tipo: TipoColonna.scelta, larghezza: 130, modificabile: m,
        scelte: [for (final f in (rif['fasi'] as List? ?? const [])) (f as Object?, '$f')],
        testo: (r) => '${r['stato'] ?? ''}'),
    ColonnaTabella('classificazione_id', 'Classificazione', tipo: TipoColonna.scelta, larghezza: 200, modificabile: m,
        scelte: [for (final c in _lista(rif, 'classificazioni')) (c['id'] as Object?, '${c['sigla']} – ${c['denominazione']}')],
        testo: (r) => '${r['classificazione'] ?? ''}'),
    ColonnaTabella('operatore_id', 'Operatore', larghezza: 240, testo: (r) => '${r['operatore'] ?? ''}'),
    ColonnaTabella('rup_email', 'RUP', tipo: TipoColonna.scelta, larghezza: 190, modificabile: m, scelte: rup,
        testo: (r) => '${r['rup'] ?? r['rup_email'] ?? ''}'),
    // sola lettura: lo scelgono il RUP del contratto o l'amministratore in Contratti → Assistenti (19/12/2026)
    ColonnaTabella('assistente_rup_email', 'Assistente al RUP', larghezza: 190,
        testo: (r) => '${r['assistente_rup'] ?? r['assistente_rup_email'] ?? ''}'),
    // i CIG sono nella tabella cig (uno a molti): qui il principale, si gestiscono nella scheda «CIG e CUP»
    ColonnaTabella('cig', 'CIG principale', larghezza: 130, testo: (r) {
      final altri = (r['cig_tutti'] as List? ?? const []).length - 1;
      return '${r['cig'] ?? ''}${altri > 0 ? ' (+$altri)' : ''}';
    }),
    // anche i CUP sono 0..n (contratti_cup): qui il principale, si gestiscono nella scheda «CIG e CUP»
    ColonnaTabella('cup', 'CUP principale', larghezza: 170, testo: (r) {
      final altri = (r['cup_tutti'] as List? ?? const []).length - 1;
      return '${r['cup'] ?? ''}${altri > 0 ? ' (+$altri)' : ''}';
    }),
    // dati del modulo RUP che restano nel contratto (20/12/2026, migrazione 0120)
    ColonnaTabella('natura', 'Natura', tipo: TipoColonna.scelta, larghezza: 190, modificabile: m,
        scelte: [for (final (v, e) in scelteRiferimento(rif, 'nature', etichetteNature)) (v, e)]),
    ColonnaTabella('cpv', 'CPV', larghezza: 120, modificabile: m),
    ColonnaTabella('ccnl', 'CCNL', larghezza: 220, modificabile: m),
    ColonnaTabella('procedura', 'Procedura', tipo: TipoColonna.scelta, larghezza: 230, modificabile: m,
        scelte: [for (final (v, e) in scelteRiferimento(rif, 'procedure', etichetteProcedure)) (v, e)]),
    ColonnaTabella('operatori_invitati', 'Operatori invitati', tipo: TipoColonna.intero, larghezza: 120, modificabile: m),
    // edizione applicabile (24/12/2026): anche superata; un contratto applicativo senza il suo usa quello dell'accordo quadro
    ColonnaTabella('prezzario_id', 'Prezzario', tipo: TipoColonna.scelta, larghezza: 240, modificabile: m,
        scelte: [(null, 'Nessuno, o quello dell\'accordo quadro'), for (final p in _lista(rif, 'prezzari')) (p['id'] as Object?, '${p['nome']}')],
        testo: (r) => r['prezzario'] == null ? '' : '${r['prezzario']}${r['prezzario_ereditato'] == true ? ' (accordo quadro)' : ''}'),
    ColonnaTabella('importo_base', 'Importo a base', tipo: TipoColonna.importo, larghezza: 150, modificabile: m),
    ColonnaTabella('importo_opzioni', 'Opzioni', tipo: TipoColonna.importo, larghezza: 140, modificabile: m),
    ColonnaTabella('importo_sicurezza', 'Oneri della sicurezza', tipo: TipoColonna.importo, larghezza: 150, modificabile: m),
    ColonnaTabella('importo', 'Importo aggiudicato', tipo: TipoColonna.importo, larghezza: 160, modificabile: m),
    ColonnaTabella('oneri_percentuale', 'Oneri (%)', tipo: TipoColonna.importo, larghezza: 100, modificabile: m,
        testo: (r) => r['oneri_percentuale'] == null ? '' : '${r['oneri_percentuale']} %'),
    ColonnaTabella('incentivi', 'Incentivi (art. 45)', tipo: TipoColonna.scelta, larghezza: 140, modificabile: m,
        scelte: const [('si', 'Sì'), ('no', 'No'), ('non_dovuto', 'Non dovuti')]),
    ColonnaTabella('importo_incentivi', 'Importo incentivi', tipo: TipoColonna.importo, larghezza: 150, modificabile: m),
    ColonnaTabella('finanziamento', 'Finanziamento', tipo: TipoColonna.scelta, larghezza: 190, modificabile: m,
        scelte: [for (final (v, e) in scelteRiferimento(rif, 'finanziamenti', etichetteFinanziamenti)) (v, e)]),
    ColonnaTabella('finanziamento_dettaglio', 'Dettaglio del finanziamento', larghezza: 240, modificabile: m),
    ColonnaTabella('cui', 'CUI', larghezza: 200, modificabile: m),
    ColonnaTabella('provvedimento_tipo', 'Provvedimento', tipo: TipoColonna.scelta, larghezza: 160, modificabile: m,
        scelte: const [
          ('determina', 'Determina'),
          ('delibera', 'Delibera'),
          ('scheda_istruttoria', 'Scheda istruttoria'),
          ('protocollo', 'Protocollo'),
        ]),
    ColonnaTabella('determina_numero', 'Determina n.', larghezza: 110, modificabile: m),
    ColonnaTabella('determina_data', 'Determina del', tipo: TipoColonna.data, larghezza: 120, modificabile: m),
    ColonnaTabella('data_stipula', 'Stipula', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
    ColonnaTabella('data_inizio', 'Inizio', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
    ColonnaTabella('data_fine', 'Fine', tipo: TipoColonna.data, larghezza: 110, modificabile: m),
    ColonnaTabella('durata_giorni', 'Durata (giorni)', tipo: TipoColonna.intero, larghezza: 110, modificabile: m),
    ColonnaTabella('dec_nome', 'DEC o DL', larghezza: 200, modificabile: m),
    ColonnaTabella('dec_email', 'E-mail del DEC', larghezza: 240, modificabile: m),
    ColonnaTabella('referente_amministrativo', 'Referente amministrativo', larghezza: 240, modificabile: m),
    ColonnaTabella('codice_appalti_aura_id', 'Codice appalti', tipo: TipoColonna.scelta, larghezza: 140,
        modificabile: m,
        scelte: [for (final c in _lista(rif, 'codici')) (c['id'] as Object?, '${c['ccnn']} – ${c['denominazione']}')],
        testo: (r) => '${r['ccnn'] ?? ''}'),
    // ex contratti_aura.data_nascita (tabella tolta il 10/12)
    ColonnaTabella('data_avvio_procedura', 'Avvio della procedura', tipo: TipoColonna.data, larghezza: 140, modificabile: m),
    ColonnaTabella('padre_id', 'Accordo quadro', larghezza: 110, testo: (r) => '${r['padre']?['codice'] ?? r['padre_id'] ?? ''}'),
    ColonnaTabella('percorso_cartella', 'Cartella', larghezza: 320, modificabile: m),
    ColonnaTabella('note', 'Note', tipo: TipoColonna.testoLungo, larghezza: 300, modificabile: m),
    const ColonnaTabella('titolo', 'Titolo (Bitrix24: primi 255 caratteri dell\'oggetto esteso)', larghezza: 300,
        nellElenco: false),
    const ColonnaTabella('proposta_id', 'Modulo RUP di origine', larghezza: 280, nellElenco: false),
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

/// Pulsante "Crea atto": Atti → Crea atto preimpostato con il contratto (NavigazioneAura). AURA:
/// con «Mostra» (sola consultazione) è visibile ma disattivato ([AzioneModifica]).
class PulsanteCreaAtto extends StatelessWidget {
  const PulsanteCreaAtto({super.key, required this.contratto, this.solaLettura});

  final Map<String, dynamic>? contratto;

  /// Sola consultazione decisa da chi chiama (null: quella della scheda corrente).
  final bool? solaLettura;

  @override
  Widget build(BuildContext context) => AzioneModifica(consultazione: solaLettura, child: FilledButton.icon(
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
      ));
}

/// Elenco dei contratti di una famiglia (sottovoce di "Contratti"), con i filtri per anno,
/// classificazione, fase, operatore (ricerca libera con autocompletamento) e il filtro rapido per
/// categoria (tutte le lettere insieme, interruttori in OR).
/// Vista doppia Elenco/Scheda. Tutto in una riga ([BarraSecondaria] di [TabellaScheda]): le
/// sottovoci di Contratti ([schede], [controllerSchede]), i filtri, «Crea atto» e «Aggiungi
/// contratto», «Elenco» e «Scheda singola».
class ElencoContratti extends StatefulWidget {
  const ElencoContratti({
    super.key,
    required this.riferimenti,
    this.macro,
    this.filtroRapido,
    this.vuota = 'Nessun contratto con questi filtri',
    this.solaLettura = false,
    this.schede = const [],
    this.controllerSchede,
  });

  final Map<String, dynamic> riferimenti;

  /// Famiglia: diretto (affidamenti e servizi professionali), accordo_quadro,
  /// contratto_applicativo, gara, global (o affidamento, servizio_professionale; più d'una con
  /// "|"); null: tutti i contratti.
  final String? macro;

  /// 'categoria': filtro rapido a pulsanti.
  final String? filtroRapido;

  /// Testo dell'elenco vuoto.
  final String vuota;
  final bool solaLettura;

  /// Sottovoci di Contratti, a sinistra nella riga in alto.
  final List<Scheda> schede;
  final TabController? controllerSchede;

  @override
  State<ElencoContratti> createState() => _ElencoContrattiState();
}

class _ElencoContrattiState extends State<ElencoContratti> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  late Future<List<Map<String, dynamic>>> _contratti;
  late Future<List<int>> _anni;
  int? _anno, _classificazione;
  /// Lettere scelte nel filtro rapido: un clic accende, un secondo clic spegne; più lettere in OR.
  final Set<String> _lettere = {};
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
      if (widget.filtroRapido == 'categoria' && _lettere.isNotEmpty)
        'categoria': (_lettere.toList()..sort()).join('|')
      else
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

  Widget _tendina<T>(String etichetta, T? valore, List<(T, String)> voci, ValueChanged<T?> cambia, {double larghezza = 200}) =>
      TestoGuida(
        titolo: etichetta,
        testo: 'Filtro «$etichetta»: mostra solo i contratti con il valore scelto; «Tutti» toglie il filtro.',
        child: SizedBox(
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
        ),
      );

  /// Filtro rapido per categoria: tutte le lettere insieme (F, L, S, U, P, O, R, A…, I ed E), il
  /// nome al passaggio del mouse. Ogni lettera è un interruttore (un clic accende il filtro, un
  /// secondo clic lo spegne) e le lettere accese valgono in OR: F e S mostrano forniture e servizi.
  /// «Tutte» spegne tutte le lettere.
  Widget _rapido() {
    final rapido = widget.filtroRapido == 'categoria' ? categorieDellaFamiglia(widget.riferimenti, widget.macro) : const <(String, String)>[];
    if (rapido.length <= 1) return const SizedBox.shrink();
    Widget chip(String testo, String suggerimento, bool acceso, VoidCallback premi) => Tooltip(
          message: suggerimento,
          waitDuration: ritardoSuggerimento,
          child: FilterChip(
            label: Text(testo),
            selected: acceso,
            showCheckmark: false,
            visualDensity: VisualDensity.compact,
            materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
            labelPadding: const EdgeInsets.symmetric(horizontal: 2),
            onSelected: (_) => premi(),
          ),
        );
    return TestoGuida(
      titolo: 'Categoria',
      testo: 'Filtro rapido per categoria (lettera del codice del contratto): '
          '${[for (final (l, n) in rapido) '$l = $n'].join(', ')}. Un clic su una lettera la accende, un secondo '
          'clic la spegne; con più lettere accese si vedono i contratti di tutte (per esempio F e S: forniture e '
          'servizi). «Tutte» spegne le lettere.',
      child: Wrap(spacing: 4, runSpacing: 4, children: [
        chip('Tutte', 'Tutte le categorie', _lettere.isEmpty, () => _filtra(_lettere.clear)),
        for (final (lettera, nome) in rapido)
          chip(lettera, '$lettera · $nome', _lettere.contains(lettera),
              () => _filtra(() => _lettere.contains(lettera) ? _lettere.remove(lettera) : _lettere.add(lettera))),
      ]),
    );
  }

  List<Widget> _filtri(List<int> anni) => [
        _rapido(),
        _tendina<int>('Anno', _anno, [for (final a in anni) (a, '$a')], (v) => _filtra(() => _anno = v), larghezza: 96),
        _tendina<int>('Classificazione', _classificazione,
            [for (final c in _voci('classificazioni')) (c['id'] as int, '${c['sigla']} – ${c['denominazione']}')],
            (v) => _filtra(() => _classificazione = v)),
        if (widget.filtroRapido != 'categoria')
          _tendina<String>('Categoria', _categoria,
              [for (final c in _voci('categorie')) (c['codice'] as String, '${c['codice']} – ${c['nome']}')],
              (v) => _filtra(() => _categoria = v), larghezza: 170),
        _tendina<String>('Fase', _fase, [for (final f in (widget.riferimenti['fasi'] as List? ?? const [])) ('$f', '$f')],
            (v) => _filtra(() => _fase = v), larghezza: 140),
        TestoGuida(
          titolo: 'Operatore',
          testo: 'Scrivi almeno 2 lettere della denominazione, della partita IVA o del codice fiscale e scegli '
              'l\'operatore: restano i suoi contratti. La × toglie il filtro.',
          child: CampoOperatore(larghezza: 240, onScelto: (o) => _filtra(() => _operatore = o?['id'])),
        ),
      ];

  @override
  Widget build(BuildContext context) => FutureBuilder<List<int>>(
        future: _anni,
        builder: (context, anni) => FutureBuilder<List<Map<String, dynamic>>>(
          future: _contratti,
          builder: (context, snap) => TabellaScheda(
            nuovo: TestoGuida(
                titolo: 'Aggiungi contratto',
                testo: 'Crea accordi quadro, contratti applicativi, gare, global service e utenze, con la cartella del '
                    'contratto (fase 01_Istruttoria). Il codice lo assegna l\'archivio. Gli affidamenti diretti nascono '
                    'dal modulo RUP (Contratti → Nuovi affidamenti): il RUP lo compila e lo invia, l\'ufficio '
                    'amministrativo lo attiva e crea il contratto con le dichiarazioni.',
                child: AzioneModifica(
                  consultazione: widget.solaLettura,
                  child: OutlinedButton.icon(
                    key: const Key('aggiungi-contratto'),
                    onPressed: () async {
                      final c = await apriAggiungiContratto(context, _api, widget.riferimenti, macro: widget.macro);
                      if (c == null || !context.mounted) return;
                      mostraContrattoCreato(context, c);
                      setState(_carica);
                    },
                    icon: const Icon(Icons.add),
                    label: const Text('Aggiungi contratto'),
                  ),
                ),
              ),
            titolo: 'Contratti',
            solaConsultazione: widget.solaLettura ? true : null,
            schede: widget.schede,
            controllerSchede: widget.controllerSchede,
            filtri: _filtri(anni.data ?? const []),
            caricamento: snap.connectionState != ConnectionState.done,
            errore: snap.error,
            riprova: () => setState(_carica),
            colonne: colonneContratti(widget.riferimenti, modificabili: !widget.solaLettura, macro: widget.macro),
            righe: snap.data ?? const [],
            vuota: widget.vuota,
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
              TestoGuida(
                titolo: 'Crea atto',
                testo: 'Apre Atti → Crea atto con il contratto selezionato già scelto (seleziona prima una riga).',
                child: PulsanteCreaAtto(contratto: _selezionato, solaLettura: widget.solaLettura),
              ),
            ],
          ),
        ),
      );
}
