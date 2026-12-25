import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../comune/tabella_scheda.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'cig.dart';
import 'contratti_api.dart';
import 'affidamenti_comune.dart' show cupValido, etichetteFinanziamenti, numeroDaTesto, scelteRiferimento, testoDaNumero;

/// Elenchi chiusi della tabella `cig` (contratto comune del 10/12/2026, § 1.2).
const tipiCig = [
  ('principale', 'Principale'),
  ('lotto', 'Lotto'),
  ('derivato', 'Derivato'),
  ('integrativo', 'Integrativo'),
  ('ordinativo', 'Ordinativo'),
];
const statiCig = [('attivo', 'Attivo'), ('concluso', 'Concluso'), ('annullato', 'Annullato')];
const piattaformeCig = [('SATER', 'SATER'), ('PCP', 'PCP'), ('MePA', 'MePA'), ('altro', 'Altro')];

/// Campi di testo di un CIG nella finestra di modifica: (campo, etichetta, larghezza).
const _campiCig = [
  ('id_appalto', 'ID appalto', 200.0),
  ('scheda', 'Scheda (AD3, AD5, P1_16…)', 200.0),
  ('numero_gara', 'Numero gara', 160.0),
  ('cig_accordo_quadro', 'CIG dell\'accordo quadro', 180.0),
  ('cpv', 'CPV', 140.0),
  ('categoria_prevalente', 'Categoria prevalente', 160.0),
  ('rup_anac', 'RUP in ANAC', 260.0),
  ('registro_sater', 'Registro SATER', 180.0),
  ('sostituito_da', 'Sostituito da (CIG)', 180.0),
];

/// Scheda «CIG e CUP» del contratto: la tabella dei CUP (0..n, uno principale, esistenti o
/// nuovi) e la tabella dei CIG del contratto (uno a molti: principale, lotti, derivati…), con
/// aggiunta, modifica, annullamento e scelta del principale. Il codice del CIG si controlla
/// mentre si scrive ([messaggioCig]). Il CIG principale è anche quello della colonna `cig` del
/// contratto: cambiandolo, il contratto si ricarica ([onAggiornato]).
class CigContratto extends StatefulWidget {
  const CigContratto({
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
  State<CigContratto> createState() => _CigContrattoState();
}

class _CigContrattoState extends State<CigContratto> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  Object get _id => widget.contratto['id'] as Object;
  late Future<List<Map<String, dynamic>>> _cig = _api.cigContratto(_id)..ignore();
  Map<String, dynamic>? _selezionato;

  void _ricarica() => setState(() {
    _selezionato = null;
    _cig = _api.cigContratto(_id)..ignore();
  });

  /// Il contratto cambiato (CIG principale, CUP): si rilegge e si passa a chi l'ha aperto.
  Future<void> _ricaricaContratto() async {
    try {
      final c = await _api.contratto(_id);
      if (!mounted) return;
      widget.onAggiornato(c);
    } catch (_) {
      // la tabella dei CIG resta giusta anche se il contratto non si rilegge
    }
  }

  Future<void> _esegui(Future<void> Function() azione, {bool contratto = false}) async {
    try {
      await azione();
      _ricarica();
      if (contratto) await _ricaricaContratto();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _modifica([Map<String, dynamic>? cig]) async {
    final dati = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (_) => DialogoCig(cig: cig),
    );
    if (dati == null) return;
    await _esegui(() async {
      final r = cig == null ? await _api.nuovoCig(_id, dati) : await _api.modificaCig(cig['id'] as Object, dati);
      final avvisi = (r['avvisi'] as List? ?? const []);
      if (avvisi.isNotEmpty && mounted) mostraMessaggio(context, avvisi.join('\n'));
    }, contratto: true);
  }

  Future<void> _principale(Map<String, dynamic> cig) =>
      _esegui(() => _api.modificaCig(cig['id'] as Object, {'tipo': 'principale'}), contratto: true);

  Future<void> _annulla(Map<String, dynamic> cig) async {
    if (!await conferma(
      context,
      'Annullare il CIG ${cig['cig']}?',
      'Il CIG resta nell\'elenco come annullato (non si cancella). Se era il principale, il contratto resta senza CIG principale finché non ne scegli un altro.',
    )) {
      return;
    }
    await _esegui(() => _api.annullaCig(cig['id'] as Object), contratto: true);
  }

  @override
  Widget build(BuildContext context) {
    final m = !widget.solaLettura;
    final sel = _selezionato;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Expanded(
          child: _CupContratto(
            contrattoId: _id,
            riferimenti: widget.riferimenti,
            solaLettura: widget.solaLettura,
            onCambiato: _ricaricaContratto,
          ),
        ),
        const Divider(height: 1),
        Expanded(
          flex: 2,
          child: FutureBuilder<List<Map<String, dynamic>>>(
            future: _cig,
            builder: (context, snap) => TabellaScheda(
              nuovo: TestoGuida(
                  titolo: 'Aggiungi CIG',
                  testo:
                      'Aggiunge un CIG al contratto. Il codice si controlla mentre lo scrivi (carattere di '
                      'controllo di SmartCIG, SIMOG e PCP). Un CIG appartiene a un solo contratto.',
                  child: AzioneModifica(
                    consultazione: !m,
                    child: FilledButton.tonalIcon(
                      onPressed: () => _modifica(),
                      icon: const Icon(Icons.add),
                      label: const Text('Aggiungi CIG'),
                    ),
                  ),
                ),
              titolo: 'CIG del contratto',
              solaConsultazione: widget.solaLettura ? true : null,
              caricamento: snap.connectionState != ConnectionState.done,
              errore: snap.error,
              riprova: _ricarica,
              colonne: [
                const ColonnaTabella('cig', 'CIG', larghezza: 120),
                const ColonnaTabella('tipo', 'Tipo', tipo: TipoColonna.scelta, larghezza: 120, scelte: tipiCig),
                const ColonnaTabella('stato', 'Stato', tipo: TipoColonna.scelta, larghezza: 110, scelte: statiCig),
                ColonnaTabella(
                  'sistema',
                  'Sistema',
                  larghezza: 100,
                  testo: (r) => etichettaSistemaCig(r['sistema'] as String? ?? sistemaCig('${r['cig'] ?? ''}')),
                ),
                ColonnaTabella(
                  'valido',
                  'Controllo',
                  larghezza: 100,
                  testo: (r) => cigValido('${r['cig'] ?? ''}') ? 'valido' : 'NON valido',
                ),
                const ColonnaTabella(
                  'piattaforma',
                  'Piattaforma',
                  tipo: TipoColonna.scelta,
                  larghezza: 120,
                  scelte: piattaformeCig,
                ),
                const ColonnaTabella('oggetto', 'Oggetto', tipo: TipoColonna.testoLungo, larghezza: 320),
                const ColonnaTabella('importo', 'Importo', tipo: TipoColonna.importo, larghezza: 140),
                const ColonnaTabella('importo_sicurezza', 'Sicurezza', tipo: TipoColonna.importo, larghezza: 130),
                const ColonnaTabella('data_acquisizione', 'Acquisito il', tipo: TipoColonna.data, larghezza: 120),
                for (final (campo, etichetta, larghezza) in _campiCig)
                  ColonnaTabella(campo, etichetta, larghezza: larghezza),
                const ColonnaTabella('note', 'Note', tipo: TipoColonna.testoLungo, larghezza: 260),
              ],
              righe: snap.data ?? const [],
              vuota: 'Nessun CIG: il contratto può non averne (premi «Aggiungi CIG» se c\'è)',
              titoloScheda: (r) => 'CIG ${r['cig']}',
              onSelezione: (r) => setState(() => _selezionato = r),
              azioni: [
                AzioneModifica(
                  consultazione: !m,
                  child: IconButton(
                    tooltip: 'Modifica il CIG selezionato',
                    onPressed: sel == null ? null : () => _modifica(sel),
                    icon: const Icon(Icons.edit_outlined),
                  ),
                ),
                AzioneModifica(
                  consultazione: !m,
                  child: IconButton(
                    tooltip: 'Rendi principale il CIG selezionato',
                    onPressed: sel == null || sel['tipo'] == 'principale' || sel['stato'] == 'annullato'
                        ? null
                        : () => _principale(sel),
                    icon: const Icon(Icons.star_outline),
                  ),
                ),
                AzioneModifica(
                  consultazione: !m,
                  child: IconButton(
                    tooltip: 'Annulla il CIG selezionato',
                    onPressed: sel == null || sel['stato'] == 'annullato' ? null : () => _annulla(sel),
                    icon: IconaElimina(attiva: sel != null && sel['stato'] != 'annullato'),
                  ),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}

/// Finestra per aggiungere o modificare un CIG: il codice si controlla mentre si scrive; un
/// codice che non passa il controllo si salva solo dopo una conferma. Restituisce i dati per l'API.
class DialogoCig extends StatefulWidget {
  const DialogoCig({super.key, this.cig});

  final Map<String, dynamic>? cig;

  @override
  State<DialogoCig> createState() => _DialogoCigState();
}

class _DialogoCigState extends State<DialogoCig> {
  late final Map<String, dynamic> _c = widget.cig ?? const {};
  late final _codice = TextEditingController(text: '${_c['cig'] ?? ''}');
  late final _oggetto = TextEditingController(text: '${_c['oggetto'] ?? ''}');
  late final _importo = TextEditingController(text: testoDaNumero(_c['importo']));
  late final _sicurezza = TextEditingController(text: testoDaNumero(_c['importo_sicurezza']));
  late final _note = TextEditingController(text: '${_c['note'] ?? ''}');
  late final _testi = {for (final (k, _, _) in _campiCig) k: TextEditingController(text: '${_c[k] ?? ''}')};
  late String _tipo = '${_c['tipo'] ?? (widget.cig == null ? 'principale' : 'lotto')}';
  late String? _piattaforma = _c['piattaforma'] as String?;
  late String? _data = _c['data_acquisizione'] as String?;

  @override
  void dispose() {
    for (final c in [_codice, _oggetto, _importo, _sicurezza, _note, ..._testi.values]) {
      c.dispose();
    }
    super.dispose();
  }

  static String? _vuoto(String t) => t.trim().isEmpty ? null : t.trim();

  static double? _numero(String t) {
    final n = numeroDaTesto(t);
    return n == null || n.isNaN ? null : n;
  }

  Future<void> _salva() async {
    final codice = normalizzaCig(_codice.text);
    if (codice.isEmpty) return;
    final forza = !cigValido(codice);
    if (forza &&
        !await conferma(
          context,
          'Il CIG non passa il controllo',
          '${messaggioCig(codice) ?? ''}\nSalvarlo comunque? Controlla il codice sul documento di ANAC; AURA lo '
              'annota nelle note del CIG.',
        )) {
      return;
    }
    if (!mounted) return;
    Navigator.pop(context, <String, dynamic>{
      'cig': codice,
      'tipo': _tipo,
      'piattaforma': _piattaforma,
      'oggetto': _vuoto(_oggetto.text),
      'importo': _numero(_importo.text),
      'importo_sicurezza': _numero(_sicurezza.text),
      'data_acquisizione': _data,
      for (final e in _testi.entries)
        e.key: e.key == 'cig_accordo_quadro' || e.key == 'sostituito_da'
            ? (_vuoto(e.value.text) == null ? null : normalizzaCig(e.value.text))
            : _vuoto(e.value.text),
      'note': _vuoto(_note.text),
      if (forza) 'forza': true,
    });
  }

  @override
  Widget build(BuildContext context) {
    final codice = normalizzaCig(_codice.text);
    final messaggio = messaggioCig(codice);
    final valido = codice.length == 10 && messaggio == null;
    Widget testo(TextEditingController c, String etichetta, double larghezza, {int righe = 1, String? errore}) =>
        SizedBox(
          width: larghezza,
          child: TextField(
            controller: c,
            minLines: 1,
            maxLines: righe,
            decoration: InputDecoration(labelText: etichetta, isDense: true, errorText: errore),
            onChanged: (_) => setState(() {}),
          ),
        );
    return AlertDialog(
      title: Text(widget.cig == null ? 'Aggiungi CIG' : 'Modifica il CIG ${_c['cig']}'),
      content: SizedBox(
        width: 720,
        child: SingleChildScrollView(
          child: Wrap(
            spacing: 16,
            runSpacing: 12,
            children: [
              SizedBox(
                width: 260,
                child: TextField(
                  key: const ValueKey('codice-cig'),
                  controller: _codice,
                  autofocus: true,
                  maxLength: 10,
                  inputFormatters: [
                    FilteringTextInputFormatter.allow(RegExp('[A-Za-z0-9]')),
                    TextInputFormatter.withFunction((_, n) => n.copyWith(text: n.text.toUpperCase())),
                  ],
                  decoration: InputDecoration(
                    labelText: 'CIG',
                    isDense: true,
                    errorText: messaggio,
                    errorMaxLines: 3,
                    helperText: valido ? 'Valido · ${etichettaSistemaCig(sistemaCig(codice))}' : null,
                    suffixIcon: valido ? const Icon(Icons.check_circle, color: Colors.green) : null,
                  ),
                  onChanged: (_) => setState(() {}),
                ),
              ),
              SizedBox(
                width: 180,
                child: DropdownButtonFormField<String>(
                  initialValue: _tipo,
                  isExpanded: true,
                  decoration: const InputDecoration(
                    labelText: 'Tipo',
                    isDense: true,
                    helperText: 'Uno solo principale',
                  ),
                  items: [for (final (v, e) in tipiCig) DropdownMenuItem(value: v, child: Text(e))],
                  onChanged: (v) => setState(() => _tipo = v ?? _tipo),
                ),
              ),
              SizedBox(
                width: 180,
                child: DropdownButtonFormField<String?>(
                  initialValue: piattaformeCig.any((p) => p.$1 == _piattaforma) ? _piattaforma : null,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Piattaforma', isDense: true),
                  items: [
                    const DropdownMenuItem<String?>(value: null, child: Text('—')),
                    for (final (v, e) in piattaformeCig) DropdownMenuItem<String?>(value: v, child: Text(e)),
                  ],
                  onChanged: (v) => setState(() => _piattaforma = v),
                ),
              ),
              testo(_oggetto, 'Oggetto del CIG', 688, righe: 3),
              testo(_importo, 'Importo (€)', 200),
              testo(_sicurezza, 'Importo della sicurezza (€)', 220),
              SizedBox(
                width: 200,
                child: InkWell(
                  onTap: () async {
                    final d = await scegliData(context, daIso(_data));
                    if (d != null) setState(() => _data = isoData(d));
                  },
                  child: InputDecorator(
                    decoration: const InputDecoration(
                      labelText: 'Acquisito il',
                      isDense: true,
                      suffixIcon: Icon(Icons.event_outlined),
                    ),
                    child: Text(_data == null ? '—' : formatData(_data)),
                  ),
                ),
              ),
              for (final (campo, etichetta, larghezza) in _campiCig)
                testo(
                  _testi[campo]!,
                  etichetta,
                  larghezza,
                  errore: campo == 'cig_accordo_quadro' || campo == 'sostituito_da'
                      ? messaggioCig(_testi[campo]!.text)
                      : null,
                ),
              testo(_note, 'Note', 688, righe: 3),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(onPressed: codice.isEmpty ? null : _salva, child: const Text('Salva')),
      ],
    );
  }
}

/// I CUP del contratto (0..n, come i CIG; decisione dell'utente del 10/12): tabella con
/// «Aggiungi CUP» (uno esistente, cercato, o nuovo), «Rendi principale» e «Togli». Il principale è
/// anche il testo `contratti.cup` (per Bitrix24).
class _CupContratto extends StatefulWidget {
  const _CupContratto({
    required this.contrattoId,
    required this.riferimenti,
    required this.solaLettura,
    required this.onCambiato,
  });

  final Object contrattoId;
  final Map<String, dynamic> riferimenti;
  final bool solaLettura;
  final Future<void> Function() onCambiato;

  @override
  State<_CupContratto> createState() => _CupContrattoState();
}

class _CupContrattoState extends State<_CupContratto> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  late Future<List<Map<String, dynamic>>> _cup = _api.cupContratto(widget.contrattoId)..ignore();
  Map<String, dynamic>? _selezionato;

  static Object _idCup(Map<String, dynamic> r) => (r['cup_id'] ?? r['id']) as Object;

  void _ricarica() => setState(() {
    _selezionato = null;
    _cup = _api.cupContratto(widget.contrattoId)..ignore();
  });

  Future<void> _esegui(Future<void> Function() azione) async {
    try {
      await azione();
      _ricarica();
      await widget.onCambiato();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _aggiungi(bool primo) async {
    final dati = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (_) => DialogoCup(riferimenti: widget.riferimenti, principale: primo),
    );
    if (dati == null) return;
    await _esegui(() => _api.collegaCup(widget.contrattoId, dati));
  }

  @override
  Widget build(BuildContext context) {
    final m = !widget.solaLettura;
    final sel = _selezionato;
    return FutureBuilder<List<Map<String, dynamic>>>(
      future: _cup,
      builder: (context, snap) {
        final righe = snap.data ?? const <Map<String, dynamic>>[];
        return TabellaScheda(
          nuovo: TestoGuida(
              titolo: 'Aggiungi CUP',
              testo:
                  'Collega al contratto un CUP già in AURA (cercalo per codice o descrizione) o uno nuovo. Lo '
                  'stesso CUP può servire più contratti dello stesso progetto; un contratto può averne più di uno, '
                  'uno solo principale.',
              child: AzioneModifica(
                consultazione: !m,
                child: FilledButton.tonalIcon(
                  onPressed: () => _aggiungi(righe.isEmpty),
                  icon: const Icon(Icons.add),
                  label: const Text('Aggiungi CUP'),
                ),
              ),
            ),
          titolo: 'CUP del contratto',
          solaConsultazione: widget.solaLettura ? true : null,
          chiave: righe.isNotEmpty && righe.first['cup_id'] != null ? 'cup_id' : 'id',
          caricamento: snap.connectionState != ConnectionState.done,
          errore: snap.error,
          riprova: _ricarica,
          colonne: [
            const ColonnaTabella('codice', 'CUP', larghezza: 170),
            ColonnaTabella(
              'principale',
              'Principale',
              larghezza: 100,
              testo: (r) => r['principale'] == true || r['principale'] == 1 ? '★ principale' : '',
            ),
            ColonnaTabella(
              'valido',
              'Controllo',
              larghezza: 100,
              testo: (r) => cupValido('${r['codice'] ?? ''}') ? 'valido' : 'NON valido',
            ),
            const ColonnaTabella('descrizione', 'Descrizione', tipo: TipoColonna.testoLungo, larghezza: 420),
            ColonnaTabella(
              'finanziamento',
              'Finanziamento',
              tipo: TipoColonna.scelta,
              larghezza: 200,
              scelte: scelteRiferimento(widget.riferimenti, 'finanziamenti', etichetteFinanziamenti),
            ),
          ],
          righe: righe,
          vuota: 'Nessun CUP: il contratto può non averne',
          titoloScheda: (r) => 'CUP ${r['codice']}',
          onSelezione: (r) => setState(() => _selezionato = r),
          azioni: [
            AzioneModifica(
              consultazione: !m,
              child: IconButton(
                tooltip: 'Rendi principale il CUP selezionato',
                onPressed: sel == null || sel['principale'] == true || sel['principale'] == 1
                    ? null
                    : () => _esegui(
                        () => _api.modificaCupContratto(widget.contrattoId, _idCup(sel), {'principale': true}),
                      ),
                icon: const Icon(Icons.star_outline),
              ),
            ),
            AzioneModifica(
              consultazione: !m,
              child: IconButton(
                tooltip: 'Togli il CUP selezionato dal contratto',
                onPressed: sel == null
                    ? null
                    : () async {
                        if (await conferma(
                          context,
                          'Togliere il CUP ${sel['codice']}?',
                          'Il CUP resta in archivio e negli altri contratti che lo usano.',
                        )) {
                          await _esegui(() => _api.togliCup(widget.contrattoId, _idCup(sel)));
                        }
                      },
                icon: IconaElimina(attiva: sel != null),
              ),
            ),
          ],
        );
      },
    );
  }
}

/// Finestra «Aggiungi CUP»: un CUP già in AURA (ricerca) o uno nuovo (codice controllato mentre si
/// scrive, descrizione, finanziamento), e se è il principale. Restituisce i dati per
/// `POST /contratti/<id>/cup`.
class DialogoCup extends StatefulWidget {
  const DialogoCup({super.key, required this.riferimenti, this.principale = false});

  final Map<String, dynamic> riferimenti;
  final bool principale;

  @override
  State<DialogoCup> createState() => _DialogoCupState();
}

class _DialogoCupState extends State<DialogoCup> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  final _codice = TextEditingController();
  final _descrizione = TextEditingController();
  String? _finanziamento;
  Map<String, dynamic>? _esistente;
  late bool _principale = widget.principale;

  @override
  void dispose() {
    _codice.dispose();
    _descrizione.dispose();
    super.dispose();
  }

  Future<Iterable<Map<String, dynamic>>> _cerca(TextEditingValue v) async {
    final q = v.text.trim();
    if (q.length < 2) return const [];
    await Future<void>.delayed(const Duration(milliseconds: 250));
    try {
      return await _api.cup(q);
    } catch (_) {
      return const [];
    }
  }

  @override
  Widget build(BuildContext context) {
    final codice = _codice.text.trim().toUpperCase();
    final valido = cupValido(codice);
    final esistente = _esistente;
    return AlertDialog(
      title: const Text('Aggiungi CUP'),
      content: SizedBox(
        width: 560,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Autocomplete<Map<String, dynamic>>(
              displayStringForOption: (o) => '${o['codice']}',
              optionsBuilder: _cerca,
              onSelected: (o) => setState(() => _esistente = o),
              optionsViewBuilder: (context, scegli, opzioni) => Align(
                alignment: Alignment.topLeft,
                child: Material(
                  elevation: 4,
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxHeight: 300, maxWidth: 540),
                    child: ListView(
                      shrinkWrap: true,
                      padding: EdgeInsets.zero,
                      children: [
                        for (final o in opzioni)
                          ListTile(
                            dense: true,
                            title: Text('${o['codice']}'),
                            subtitle: o['descrizione'] == null ? null : Text('${o['descrizione']}', maxLines: 2),
                            onTap: () => scegli(o),
                          ),
                      ],
                    ),
                  ),
                ),
              ),
              fieldViewBuilder: (context, testo, fuoco, invia) => TextField(
                controller: testo,
                focusNode: fuoco,
                decoration: const InputDecoration(
                  labelText: 'Cerca un CUP già in AURA',
                  hintText: 'Codice o descrizione (almeno 2 caratteri)',
                  prefixIcon: Icon(Icons.search),
                  isDense: true,
                ),
              ),
            ),
            if (esistente != null)
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.check_circle, color: Colors.green),
                title: Text('${esistente['codice']}'),
                subtitle: esistente['descrizione'] == null ? null : Text('${esistente['descrizione']}'),
                trailing: IconButton(
                  tooltip: 'Scegli un altro CUP',
                  icon: const Icon(Icons.clear),
                  onPressed: () => setState(() => _esistente = null),
                ),
              )
            else ...[
              const SizedBox(height: 12),
              Text('Oppure un CUP nuovo:', style: Theme.of(context).textTheme.titleSmall),
              TextField(
                controller: _codice,
                maxLength: 15,
                inputFormatters: [
                  FilteringTextInputFormatter.allow(RegExp('[A-Za-z0-9]')),
                  TextInputFormatter.withFunction((_, n) => n.copyWith(text: n.text.toUpperCase())),
                ],
                decoration: InputDecoration(
                  labelText: 'Codice CUP',
                  hintText: 'Una lettera, due cifre, una lettera, undici cifre',
                  errorText: codice.isNotEmpty && !valido
                      ? 'Forma non valida (15 caratteri, es. J12B12345678901)'
                      : null,
                ),
                onChanged: (_) => setState(() {}),
              ),
              TextField(
                controller: _descrizione,
                minLines: 2,
                maxLines: 4,
                decoration: const InputDecoration(labelText: 'Descrizione'),
              ),
              DropdownButtonFormField<String?>(
                initialValue: _finanziamento,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Finanziamento'),
                items: [
                  const DropdownMenuItem<String?>(value: null, child: Text('—')),
                  for (final (v, e) in scelteRiferimento(widget.riferimenti, 'finanziamenti', etichetteFinanziamenti))
                    DropdownMenuItem<String?>(value: v, child: Text(e)),
                ],
                onChanged: (v) => setState(() => _finanziamento = v),
              ),
            ],
            CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              value: _principale,
              title: const Text('CUP principale del contratto'),
              onChanged: (v) => setState(() => _principale = v ?? false),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(
          onPressed: esistente != null || valido
              ? () => Navigator.pop(context, <String, dynamic>{
                  if (esistente != null) 'cup_id': esistente['id'] ?? esistente['cup_id'],
                  if (esistente == null) ...{
                    'codice': codice,
                    'descrizione': _descrizione.text.trim().isEmpty ? null : _descrizione.text.trim(),
                    'finanziamento': _finanziamento,
                  },
                  'principale': _principale,
                })
              : null,
          child: const Text('Collega'),
        ),
      ],
    );
  }
}
