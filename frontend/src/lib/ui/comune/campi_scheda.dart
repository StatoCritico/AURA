import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../comuni.dart';
import '../permessi.dart';
import 'suggerimenti.dart';
import 'tabella_scheda.dart';

/// Campi delle **schede singole** di AURA (patrimonio, contratti e ogni [TabellaScheda]):
/// a sinistra l'etichetta, senza riquadro e allineata a destra; a destra il valore in una
/// casella con bordo sottile. Le caselle modificabili si modificano direttamente con un clic
/// (niente matita): Invio o l'uscita dal campo salvano quel solo campo, Esc annulla; l'errore
/// del server compare sotto la casella e il valore torna com'era. Liste e sì/no si cambiano
/// con il loro menu e si salvano alla scelta. Le caselle in sola lettura (permesso «Mostra»,
/// campi calcolati o di sistema) hanno il bordo più tenue e il fondo grigio.

/// Larghezza della colonna delle etichette.
const larghezzaEtichettaScheda = 170.0;

/// Bordo e aspetto delle caselle della scheda: 1 px del colore dei bordi del tema; in sola
/// lettura bordo più tenue e fondo leggermente diverso.
InputDecoration decorazioneCasella(
  BuildContext context, {
  bool modificabile = true,
  String? errore,
  Widget? suffisso,
}) {
  final schema = Theme.of(context).colorScheme;
  OutlineInputBorder bordo(Color colore, [double spessore = 1]) => OutlineInputBorder(
        borderRadius: BorderRadius.circular(4),
        borderSide: BorderSide(color: colore, width: spessore),
      );
  return InputDecoration(
    isDense: true,
    contentPadding: const EdgeInsets.symmetric(horizontal: 10, vertical: 10),
    border: bordo(schema.outline),
    enabledBorder: bordo(modificabile ? schema.outline : schema.outlineVariant),
    // il fuoco resta ben visibile (accessibilità): bordo più spesso del colore primario
    focusedBorder: bordo(modificabile ? schema.primary : schema.outline, modificabile ? 2 : 1),
    errorBorder: bordo(schema.error),
    focusedErrorBorder: bordo(schema.error, 2),
    filled: !modificabile,
    fillColor: schema.surfaceContainerHighest.withValues(alpha: 0.6),
    errorText: errore,
    errorMaxLines: 4,
    suffixIcon: suffisso,
  );
}

/// Una riga della scheda: etichetta (a capo se lunga, [aiuto] come suggerimento) e casella.
class RigaCampoScheda extends StatelessWidget {
  const RigaCampoScheda({
    super.key,
    required this.etichetta,
    required this.child,
    this.aiuto,
    this.larghezzaEtichetta = larghezzaEtichettaScheda,
  });

  final String etichetta;
  final Widget child;
  final String? aiuto;
  final double larghezzaEtichetta;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    Widget testo = Text(
      etichetta,
      textAlign: TextAlign.right,
      style: tema.textTheme.labelLarge?.copyWith(color: tema.colorScheme.onSurfaceVariant),
    );
    if (aiuto != null && aiuto!.isNotEmpty) testo = Tooltip(message: aiuto, child: testo);
    return Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
      SizedBox(
        width: larghezzaEtichetta,
        // allineata alla prima riga di testo della casella; letta con la casella (Semantics del campo)
        child: Padding(padding: const EdgeInsets.only(top: 10), child: ExcludeSemantics(child: testo)),
      ),
      const SizedBox(width: 12),
      Expanded(child: child),
    ]);
  }
}

/// Messaggio dell'errore per l'utente (FormatException: solo il testo).
String testoErroreCampo(Object e) => e is FormatException ? e.message : '$e';

/// Casella di testo della scheda. [onSalva] null: sola lettura. [onSalva] riceve il testo e
/// salva: se lancia un'eccezione il messaggio va sotto la casella e il testo torna com'era.
class CasellaScheda extends StatefulWidget {
  const CasellaScheda({
    super.key,
    required this.etichetta,
    required this.testo,
    this.onSalva,
    this.multiriga = false,
    this.destra = false,
    this.suggerimento,
    this.scegli,
    this.iconaScegli = Icons.calendar_today_outlined,
    this.suggerimenti,
    this.elenco,
    this.tendina = false,
    this.soloVoci = false,
    this.mostra,
  });

  /// Nome del campo per le tecnologie assistive.
  final String etichetta;

  /// Valore attuale come testo.
  final String testo;
  final Future<void> Function(String testo)? onSalva;

  /// Testo lungo: più righe; Invio va a capo, Ctrl+Invio o l'uscita dal campo salvano.
  final bool multiriga;

  /// Numeri e importi: testo allineato a destra.
  final bool destra;

  /// Testo d'aiuto dentro la casella vuota (es. «gg/mm/aaaa»).
  final String? suggerimento;

  /// Pulsante a destra nella casella (es. il calendario): restituisce il nuovo testo, che si
  /// salva subito, o null.
  final Future<String?> Function(BuildContext context)? scegli;
  final IconData iconaScegli;

  /// Voci proposte mentre si scrive; il testo libero resta valido.
  final CercaVoci? suggerimenti;

  /// [suggerimenti] come casella a discesa: si apre subito, con tutte le voci.
  final bool tendina;

  /// Con [tendina]: scrivendo, Invio prende la prima voce (il server rifiuta gli altri testi).
  final bool soloVoci;

  /// Il testo di una voce nell'elenco, se non è la voce stessa.
  final String Function(String voce)? mostra;

  /// Elenco chiuso: si scrive per cercare e vale solo una delle voci (o il vuoto).
  final List<String>? elenco;

  @override
  State<CasellaScheda> createState() => _CasellaSchedaState();
}

class _CasellaSchedaState extends State<CasellaScheda> {
  late final TextEditingController _testo = TextEditingController(text: widget.testo);
  final _fuoco = FocusNode();
  late String _iniziale;
  String? _errore;
  bool _salvo = false;

  @override
  void initState() {
    super.initState();
    _iniziale = widget.testo;
    _fuoco.addListener(() {
      if (!_fuoco.hasFocus) _salva();
    });
    CasellaAttiva.attiva(this, widget.etichetta, _fuoco);
  }

  @override
  void didUpdateWidget(CasellaScheda vecchio) {
    super.didUpdateWidget(vecchio);
    // nuovo valore dal server (dopo un salvataggio o cambiando riga): si aggiorna se non si sta
    // scrivendo qualcosa di diverso
    if (widget.testo != vecchio.testo && (!_fuoco.hasFocus || _testo.text == _iniziale)) {
      _iniziale = widget.testo;
      _testo.text = widget.testo;
    }
  }

  @override
  void dispose() {
    _testo.dispose();
    _fuoco.dispose();
    super.dispose();
  }

  Future<void> _salva() async {
    final salva = widget.onSalva;
    if (salva == null || _salvo || _testo.text == _iniziale) return;
    var nuovo = _testo.text;
    final elenco = widget.elenco;
    if (elenco != null && nuovo.trim().isNotEmpty) {
      final voce = voceIndicata(elenco, nuovo.trim());
      if (voce == null) {
        setState(() => _errore = '«$nuovo» non è fra le voci dell\'elenco');
        _testo.text = _iniziale;
        return;
      }
      _testo.text = nuovo = voce;
      if (nuovo == _iniziale) return;
    }
    setState(() {
      _salvo = true;
      _errore = null;
    });
    try {
      await salva(nuovo);
      _iniziale = nuovo;
    } catch (e) {
      if (!mounted) return;
      _errore = testoErroreCampo(e);
      _testo.text = _iniziale;
    } finally {
      if (mounted) setState(() => _salvo = false);
    }
  }

  void _annulla() {
    _testo.text = _iniziale;
    setState(() => _errore = null);
    _fuoco.unfocus();
  }

  Future<void> _scegli() async {
    final t = await widget.scegli!(context);
    if (t == null || !mounted) return;
    _testo.text = t;
    await _salva();
  }

  @override
  Widget build(BuildContext context) {
    final modificabile = widget.onSalva != null;
    Widget? suffisso;
    if (_salvo) {
      suffisso = const Padding(
        padding: EdgeInsets.all(12),
        child: SizedBox.square(dimension: 16, child: CircularProgressIndicator(strokeWidth: 2)),
      );
    } else if (modificabile && widget.scegli != null) {
      suffisso = IconButton(
        tooltip: 'Scegli ${widget.etichetta.toLowerCase()}',
        visualDensity: VisualDensity.compact,
        iconSize: 18,
        icon: Icon(widget.iconaScegli),
        onPressed: _scegli,
      );
    } else if (modificabile && widget.tendina) {
      suffisso = IconButton(
        tooltip: 'Apri l\'elenco',
        visualDensity: VisualDensity.compact,
        iconSize: 20,
        icon: const Icon(Icons.arrow_drop_down),
        onPressed: _fuoco.requestFocus, // l'elenco si apre con la casella attiva
      );
    }
    Widget campo = TextField(
      controller: _testo,
      focusNode: _fuoco,
      readOnly: !modificabile,
      enabled: true,
      minLines: 1,
      maxLines: widget.multiriga ? 6 : 1,
      keyboardType: widget.multiriga ? TextInputType.multiline : TextInputType.text,
      textInputAction: widget.multiriga ? TextInputAction.newline : TextInputAction.done,
      textAlign: widget.destra ? TextAlign.right : TextAlign.start,
      decoration: decorazioneCasella(context, modificabile: modificabile, errore: _errore, suffisso: suffisso)
          .copyWith(hintText: modificabile ? widget.suggerimento : (widget.testo.isEmpty ? '—' : null)),
      onSubmitted: widget.multiriga ? null : (_) => _salva(),
    );
    final elenco = widget.elenco, cerca = widget.suggerimenti;
    if (modificabile && (elenco != null || cerca != null)) {
      campo = ConSuggerimenti(
        controller: _testo,
        fuoco: _fuoco,
        chiuso: elenco != null,
        subito: widget.tendina,
        evidenzia: widget.soloVoci,
        mostra: widget.mostra,
        cerca: elenco != null ? (q) => filtraVoci(elenco, q) : cerca!,
        onScelta: (_) => _salva(),
        child: campo,
      );
    }
    return Semantics(
      // un nodo per casella: le etichette non si mescolano tra caselle vicine
      container: true,
      label: widget.etichetta,
      readOnly: !modificabile,
      child: modificabile
          ? CallbackShortcuts(
              bindings: {
                const SingleActivator(LogicalKeyboardKey.escape): _annulla,
                if (widget.multiriga) const SingleActivator(LogicalKeyboardKey.enter, control: true): _salva,
              },
              child: campo,
            )
          : campo,
    );
  }
}

/// Scelta da un elenco (e sì/no) nella scheda: si salva appena scelta; con un errore il
/// messaggio va sotto la casella e torna il valore di prima. [onSalva] null: sola lettura.
class SceltaScheda extends StatefulWidget {
  const SceltaScheda({
    super.key,
    required this.etichetta,
    required this.valore,
    required this.scelte,
    this.onSalva,
  });

  final String etichetta;
  final Object? valore;

  /// (valore, etichetta)
  final List<(Object?, String)> scelte;
  final Future<void> Function(Object? valore)? onSalva;

  @override
  State<SceltaScheda> createState() => _SceltaSchedaState();
}

class _SceltaSchedaState extends State<SceltaScheda> {
  late Object? _valore = widget.valore;
  int _versione = 0; // ricrea il menu quando il valore cambia da fuori o torna indietro
  String? _errore;
  bool _salvo = false;

  @override
  void didUpdateWidget(SceltaScheda vecchio) {
    super.didUpdateWidget(vecchio);
    if (widget.valore != vecchio.valore && widget.valore != _valore) {
      _valore = widget.valore;
      _versione++;
    }
  }

  Future<void> _cambia(Object? nuovo) async {
    if (nuovo == _valore) return;
    final prima = _valore;
    setState(() {
      _valore = nuovo;
      _salvo = true;
      _errore = null;
    });
    try {
      await widget.onSalva!(nuovo);
    } catch (e) {
      if (!mounted) return;
      _valore = prima;
      _versione++;
      _errore = testoErroreCampo(e);
    } finally {
      if (mounted) setState(() => _salvo = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final presente = widget.scelte.any((s) => s.$1 == _valore);
    if (widget.onSalva == null) {
      final testo = presente ? widget.scelte.firstWhere((s) => s.$1 == _valore).$2 : (_valore?.toString() ?? '');
      return CasellaScheda(etichetta: widget.etichetta, testo: testo);
    }
    // elenchi lunghi (RUP, sedi, operatori...): si scrive e AURA completa
    if (widget.scelte.length > 8) {
      return CasellaScheda(
        etichetta: widget.etichetta,
        testo: presente ? widget.scelte.firstWhere((s) => s.$1 == _valore).$2 : '',
        elenco: [for (final (v, e) in widget.scelte) if (v != null) e],
        suggerimento: 'Scrivi per cercare',
        onSalva: (t) async {
          final nuovo = t.trim().isEmpty ? null : widget.scelte.firstWhere((s) => s.$2 == t).$1;
          await widget.onSalva!(nuovo);
          if (mounted) setState(() => _valore = nuovo);
        },
      );
    }
    return Semantics(
      // un nodo per casella: le etichette non si mescolano tra caselle vicine
      container: true,
      label: widget.etichetta,
      child: ConFuoco(
        etichetta: widget.etichetta,
        builder: (context, fuoco) => DropdownButtonFormField<Object?>(
        key: ValueKey(_versione),
        focusNode: fuoco,
        initialValue: presente ? _valore : null,
        isExpanded: true,
        isDense: true,
        decoration: decorazioneCasella(context, errore: _errore),
        items: [
          const DropdownMenuItem<Object?>(value: null, child: Text('—')),
          for (final (v, etichetta) in widget.scelte)
            if (v != null) DropdownMenuItem<Object?>(value: v, child: Text(etichetta, overflow: TextOverflow.ellipsis)),
        ],
        onChanged: _salvo ? null : _cambia,
      )),
    );
  }
}

/// Data scritta come gg/mm/aaaa (o aaaa-mm-gg) → aaaa-mm-gg; vuota → null.
String? isoDaTesto(String testo) {
  final t = testo.trim();
  if (t.isEmpty) return null;
  final iso = RegExp(r'^(\d{4})-(\d{1,2})-(\d{1,2})$').firstMatch(t);
  final it = RegExp(r'^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})$').firstMatch(t);
  final (a, m, g) = iso != null
      ? (int.parse(iso[1]!), int.parse(iso[2]!), int.parse(iso[3]!))
      : it != null
          ? (int.parse(it[3]!), int.parse(it[2]!), int.parse(it[1]!))
          : (0, 0, 0);
  final d = DateTime(a, m, g);
  if (a == 0 || d.year != a || d.month != m || d.day != g) {
    throw FormatException('Data non valida: $t (gg/mm/aaaa)');
  }
  return isoData(d);
}

String _testoModificabile(ColonnaTabella c, Object? v) {
  if (v == null) return '';
  switch (c.tipo) {
    case TipoColonna.importo:
      return v is num ? v.toStringAsFixed(2).replaceAll('.', ',') : '$v';
    case TipoColonna.data:
      return formatData(v);
    default:
      return '$v';
  }
}

/// Scheda predefinita di [TabellaScheda]: tutte le colonne (con [ColonnaTabella.nellaScheda])
/// come etichetta e casella, a due colonne se c'è spazio. Le colonne modificabili si
/// modificano con un clic nella casella (salvataggio del solo campo con [onSalvaCampo]); con
/// [onSalvaCampo] null o con il permesso «Mostra» tutto è in sola lettura.
class SchedaCampi extends StatelessWidget {
  const SchedaCampi({super.key, required this.colonne, required this.riga, this.onSalvaCampo});

  final List<ColonnaTabella> colonne;
  final Map<String, dynamic> riga;
  final SalvaCampo? onSalvaCampo;

  Widget _casella(BuildContext context, ColonnaTabella c, bool modifiche) {
    final salva = modifiche && c.modificabile ? onSalvaCampo : null;
    switch (c.tipo) {
      case TipoColonna.scelta:
      case TipoColonna.booleano:
        if (salva != null) {
          return SceltaScheda(
            etichetta: c.titolo,
            valore: riga[c.campo],
            scelte: c.tipo == TipoColonna.booleano ? const [(true, 'Sì'), (false, 'No')] : (c.scelte ?? const []),
            onSalva: (v) => salva(riga, c.campo, v),
          );
        }
      case TipoColonna.data:
        if (salva != null) {
          return CasellaScheda(
            etichetta: c.titolo,
            testo: _testoModificabile(c, riga[c.campo]),
            suggerimento: 'gg/mm/aaaa',
            onSalva: (t) => salva(riga, c.campo, isoDaTesto(t)),
            scegli: (context) async {
              final d = await scegliData(context, daIso(riga[c.campo] as String?));
              return d == null ? null : formatData(isoData(d));
            },
          );
        }
      default:
        if (salva != null) {
          return CasellaScheda(
            etichetta: c.titolo,
            testo: _testoModificabile(c, riga[c.campo]),
            multiriga: c.tipo == TipoColonna.testoLungo,
            destra: c.tipo == TipoColonna.importo || c.tipo == TipoColonna.intero,
            onSalva: (t) => salva(riga, c.campo, valoreDaTesto(c.tipo, t)),
          );
        }
    }
    return CasellaScheda(
      etichetta: c.titolo,
      testo: testoCella(c, riga),
      multiriga: c.tipo == TipoColonna.testoLungo,
      destra: c.tipo == TipoColonna.importo || c.tipo == TipoColonna.intero,
    );
  }

  @override
  Widget build(BuildContext context) {
    final voci = [for (final c in colonne) if (c.nellaScheda) c];
    final modifiche = onSalvaCampo != null && !soloConsultazione(context);
    return LayoutBuilder(builder: (context, vincoli) {
      final dueColonne = vincoli.maxWidth > 900;
      final larghezza = dueColonne ? (vincoli.maxWidth - 24) / 2 : vincoli.maxWidth;
      return FocusTraversalGroup(
        child: Wrap(spacing: 24, runSpacing: 4, children: [
          for (final c in voci)
            SizedBox(
              width: larghezza,
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 4),
                child: RigaCampoScheda(etichetta: c.titolo, child: _casella(context, c, modifiche)),
              ),
            ),
        ]),
      );
    });
  }
}
