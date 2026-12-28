import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import 'suggerimenti.dart' show pianoTesto;

/// Filtro automatico delle colonne, come in Excel (28/12/2026): un pulsante nell'intestazione apre l'elenco dei valori
/// della colonna con le caselle, la ricerca, «(Seleziona tutto)» e «(Vuote)», l'ordinamento e i filtri per condizione. Le
/// colonne filtrate si sommano (E) e l'elenco di una colonna mostra solo i valori delle righe lasciate dalle altre.
///
/// Lavora sui testi a video: serve a tutte le tabelle (GrigliaPatrimonio, TabellaScheda, TabellaLettura).

enum TipoFiltro { testo, numero, data }

/// «1.234,50 €», «12 %», «1234,5» → numero; null se non lo è.
num? numeroDaTesto(String t) {
  var s = t.replaceAll(RegExp(r'[€%\s\u00a0]'), '');
  if (s.contains(',')) {
    s = s.replaceAll('.', '').replaceAll(',', '.');
  } else if (RegExp(r'^[+-]?\d{1,3}(\.\d{3})+$').hasMatch(s)) {
    s = s.replaceAll('.', '');
  }
  return num.tryParse(s);
}

/// «31/12/2026» e «2026-12-31» (anche con l'ora) → data; null se non lo è.
DateTime? dataDaTesto(String t) {
  final it = RegExp(r'^\s*(\d{1,2})/(\d{1,2})/(\d{4})(?:\D+(\d{1,2}):(\d{2}))?').firstMatch(t);
  final iso = it == null ? RegExp(r'^\s*(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?').firstMatch(t) : null;
  final m = it ?? iso;
  if (m == null) return null;
  int g(int i) => int.parse(m.group(i) ?? '0');
  final (a, mese, giorno) = it != null ? (g(3), g(2), g(1)) : (g(1), g(2), g(3));
  final d = DateTime.utc(a, mese, giorno, g(4), g(5));
  return d.month == mese && d.day == giorno ? d : null;
}

num? _valore(TipoFiltro tipo, String t) => switch (tipo) {
      TipoFiltro.testo => null,
      TipoFiltro.numero => numeroDaTesto(t),
      TipoFiltro.data => dataDaTesto(t)?.millisecondsSinceEpoch,
    };

/// Ordine di due celle: numeri e date per valore, i testi senza badare a maiuscole e accenti. Le vuote in fondo.
int confrontaCelle(TipoFiltro tipo, String a, String b) {
  final va = a.trim().isEmpty, vb = b.trim().isEmpty;
  if (va || vb) return va == vb ? 0 : (va ? 1 : -1);
  final na = _valore(tipo, a), nb = _valore(tipo, b);
  if (na != null && nb != null) return na.compareTo(nb);
  if (na != null || nb != null) return na != null ? -1 : 1;
  return pianoTesto(a).compareTo(pianoTesto(b));
}

enum Confronto {
  contiene('Contiene', testi: true),
  nonContiene('Non contiene', testi: true),
  uguale('Uguale a'),
  diverso('Diverso da'),
  inizia('Inizia con', testi: true),
  finisce('Finisce con', testi: true),
  maggiore('Maggiore di', valori: true),
  almeno('Maggiore o uguale a', valori: true),
  minore('Minore di', valori: true),
  alPiu('Minore o uguale a', valori: true),
  tra('Tra', valori: true);

  const Confronto(this.nome, {this.testi = false, this.valori = false});

  final String nome;

  /// Solo per i testi, solo per numeri e date.
  final bool testi, valori;

  static List<Confronto> di(TipoFiltro t) =>
      [for (final c in values) if (t == TipoFiltro.testo ? !c.valori : !c.testi) c];

  String nomePer(TipoFiltro t) => t != TipoFiltro.data
      ? nome
      : switch (this) { maggiore => 'Dopo il', almeno => 'Dal', minore => 'Prima del', alPiu => 'Fino al', _ => nome };
}

class Condizione {
  const Condizione(this.confronto, this.a, [this.b = '']);

  final Confronto confronto;
  final String a, b;

  bool vale(TipoFiltro tipo, String cella) {
    final t = pianoTesto(cella), x = pianoTesto(a);
    final v = _valore(tipo, cella), va = _valore(tipo, a);
    bool uguali() => v != null && va != null ? v == va : t == x;
    return switch (confronto) {
      Confronto.contiene => t.contains(x),
      Confronto.nonContiene => !t.contains(x),
      Confronto.uguale => uguali(),
      Confronto.diverso => !uguali(),
      Confronto.inizia => t.startsWith(x),
      Confronto.finisce => t.endsWith(x),
      Confronto.maggiore => v != null && va != null && v > va,
      Confronto.almeno => v != null && va != null && v >= va,
      Confronto.minore => v != null && va != null && v < va,
      Confronto.alPiu => v != null && va != null && v <= va,
      Confronto.tra => switch ((v, va, _valore(tipo, b))) {
          (final num v, final num da, final num a) => v >= da && v <= a,
          _ => false,
        },
    };
  }
}

/// Il filtro di una colonna: i valori spuntati (null: tutti) e una condizione.
class FiltroColonna {
  const FiltroColonna({this.valori, this.condizione});

  final Set<String>? valori;
  final Condizione? condizione;

  bool passa(TipoFiltro tipo, String cella) =>
      (valori?.contains(cella.trim()) ?? true) && (condizione?.vale(tipo, cella) ?? true);
}

/// I filtri di una tabella, per campo.
class FiltriExcel extends ChangeNotifier {
  final _filtri = <String, (TipoFiltro, FiltroColonna)>{};

  /// I pulsanti nelle intestazioni; spegnerli toglie i filtri, come «Filtro» di Excel.
  bool visibili = true;

  bool get attivi => _filtri.isNotEmpty;
  bool filtrata(String campo) => _filtri.containsKey(campo);
  FiltroColonna? di(String campo) => _filtri[campo]?.$2;

  void metti(String campo, TipoFiltro tipo, FiltroColonna? f) {
    if (f == null || (f.valori == null && f.condizione == null)) {
      if (_filtri.remove(campo) == null) return;
    } else {
      _filtri[campo] = (tipo, f);
    }
    notifyListeners();
  }

  void togli() {
    _filtri.clear();
    notifyListeners();
  }

  void cambiaVisibili() {
    visibili = !visibili;
    if (!visibili) _filtri.clear();
    notifyListeners();
  }

  /// La riga passa tutti i filtri ([tranne]: quello della colonna di cui si sta aprendo l'elenco).
  bool passa(String Function(String campo) testo, {String? tranne}) =>
      _filtri.entries.every((e) => e.key == tranne || e.value.$2.passa(e.value.$1, testo(e.key)));
}

/// Il pulsante nell'intestazione della colonna: freccia, o imbuto pieno se la colonna è filtrata.
class PulsanteFiltro extends StatelessWidget {
  const PulsanteFiltro({super.key, required this.titolo, required this.filtrata, required this.onApri});

  final String titolo;
  final bool filtrata;

  /// Riceve il rettangolo del pulsante, sotto cui aprire l'elenco.
  final ValueChanged<Rect> onApri;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context).colorScheme;
    return Tooltip(
      message: filtrata ? 'Filtro attivo su «$titolo»' : 'Filtra «$titolo»',
      waitDuration: const Duration(milliseconds: 600),
      child: Semantics(
        button: true,
        label: 'Filtra $titolo',
        excludeSemantics: true,
        child: InkWell(
          key: ValueKey('filtro-$titolo'),
          borderRadius: BorderRadius.circular(4),
          onTap: () {
            final r = context.findRenderObject()! as RenderBox;
            onApri(r.localToGlobal(Offset.zero) & r.size);
          },
          child: SizedBox(
            width: 22,
            height: 24,
            child: Icon(filtrata ? Icons.filter_alt : Icons.arrow_drop_down, size: filtrata ? 16 : 20, color: filtrata ? tema.primary : tema.onSurfaceVariant),
          ),
        ),
      ),
    );
  }
}

/// Che cosa si è scelto nell'elenco: un nuovo filtro (null: tolto) o l'ordine.
sealed class SceltaFiltro {}

class NuovoFiltro extends SceltaFiltro {
  NuovoFiltro(this.filtro);
  final FiltroColonna? filtro;
}

class NuovoOrdine extends SceltaFiltro {
  NuovoOrdine({required this.crescente});
  final bool crescente;
}

/// Apre l'elenco sotto [sotto]. [celle]: i testi della colonna nelle righe lasciate dagli altri filtri.
Future<SceltaFiltro?> apriFiltro(BuildContext context,
    {required Rect sotto, required String titolo, required TipoFiltro tipo, required Iterable<String> celle, FiltroColonna? attuale}) {
  final schermo = MediaQuery.sizeOf(context);
  const larghezza = 300.0;
  final altezza = (schermo.height - 16).clamp(240.0, 470.0);
  final x = (sotto.right - larghezza).clamp(8.0, schermo.width > larghezza + 16 ? schermo.width - larghezza - 8 : 8.0);
  final y = (sotto.bottom + 2).clamp(8.0, schermo.height > altezza + 16 ? schermo.height - altezza - 8 : 8.0);
  return showGeneralDialog<SceltaFiltro>(
    context: context,
    barrierDismissible: true,
    barrierLabel: 'Chiudi il filtro',
    barrierColor: Colors.transparent,
    transitionDuration: Duration.zero,
    pageBuilder: (c, _, _) => Stack(children: [
      Positioned(
        left: x.toDouble(),
        top: y.toDouble(),
        width: larghezza,
        height: altezza.toDouble(),
        child: PointerInterceptor(child: _Elenco(titolo: titolo, tipo: tipo, celle: celle, attuale: attuale)),
      ),
    ]),
  );
}

class _Elenco extends StatefulWidget {
  const _Elenco({required this.titolo, required this.tipo, required this.celle, this.attuale});

  final String titolo;
  final TipoFiltro tipo;
  final Iterable<String> celle;
  final FiltroColonna? attuale;

  @override
  State<_Elenco> createState() => _ElencoState();
}

class _ElencoState extends State<_Elenco> {
  final _conta = <String, int>{};
  late final List<String> _valori;
  late final Set<String> _spuntati;
  late Confronto? _confronto = widget.attuale?.condizione?.confronto;
  late final _a = TextEditingController(text: widget.attuale?.condizione?.a);
  late final _b = TextEditingController(text: widget.attuale?.condizione?.b);
  final _cerca = TextEditingController();
  String? _errore;

  @override
  void initState() {
    super.initState();
    for (final c in widget.celle) {
      final t = c.trim();
      _conta[t] = (_conta[t] ?? 0) + 1;
    }
    _valori = _conta.keys.toList()..sort((a, b) => confrontaCelle(widget.tipo, a, b));
    final prima = widget.attuale?.valori;
    _spuntati = {for (final v in _valori) if (prima?.contains(v) ?? true) v};
    _cerca.addListener(() => setState(() {}));
  }

  @override
  void dispose() {
    _a.dispose();
    _b.dispose();
    _cerca.dispose();
    super.dispose();
  }

  List<String> get _visti {
    final q = pianoTesto(_cerca.text);
    return q.isEmpty ? _valori : [for (final v in _valori) if (pianoTesto(v.isEmpty ? '(Vuote)' : v).contains(q)) v];
  }

  void _applica() {
    final visti = _visti;
    // come Excel: con una ricerca valgono solo i valori trovati e spuntati
    final scelti = {for (final v in visti) if (_spuntati.contains(v)) v};
    if (scelti.isEmpty) return setState(() => _errore = 'Spunta almeno un valore');
    Condizione? condizione;
    if (_confronto case final c? when _a.text.trim().isNotEmpty) {
      final daLeggere = [_a.text, if (c == Confronto.tra) _b.text];
      if (widget.tipo != TipoFiltro.testo && daLeggere.any((t) => _valore(widget.tipo, t) == null)) {
        return setState(() => _errore = widget.tipo == TipoFiltro.data ? 'Scrivi la data come gg/mm/aaaa' : 'Scrivi un numero');
      }
      condizione = Condizione(c, _a.text.trim(), _b.text.trim());
    }
    final tutti = scelti.length == _valori.length;
    Navigator.pop(context, NuovoFiltro(tutti && condizione == null ? null : FiltroColonna(valori: tutti ? null : scelti, condizione: condizione)));
  }

  Widget _voce(IconData icona, String testo, VoidCallback? premi, {Key? chiave}) => InkWell(
        key: chiave,
        onTap: premi,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
          child: Row(children: [
            Icon(icona, size: 18, color: premi == null ? Theme.of(context).disabledColor : null),
            const SizedBox(width: 10),
            Expanded(
              child: Text(testo, maxLines: 1, overflow: TextOverflow.ellipsis,
                  style: TextStyle(color: premi == null ? Theme.of(context).disabledColor : null)),
            ),
          ]),
        ),
      );

  Widget _casella({required bool? spuntata, required String testo, int? quante, required VoidCallback premi, Key? chiave}) => InkWell(
        key: chiave,
        onTap: premi,
        child: Row(children: [
          SizedBox(width: 34, height: 28, child: IgnorePointer(child: ExcludeFocus(child: Checkbox(value: spuntata, tristate: true, onChanged: (_) {}, visualDensity: VisualDensity.compact)))),
          Expanded(child: Text(testo, maxLines: 1, overflow: TextOverflow.ellipsis)),
          if (quante != null) Padding(padding: const EdgeInsets.only(right: 10), child: Text('$quante', style: Theme.of(context).textTheme.bodySmall)),
        ]),
      );

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final (su, giu) = switch (widget.tipo) {
      TipoFiltro.testo => ('Ordina dalla A alla Z', 'Ordina dalla Z alla A'),
      TipoFiltro.numero => ('Ordina dal più piccolo al più grande', 'Ordina dal più grande al più piccolo'),
      TipoFiltro.data => ('Ordina dal meno recente', 'Ordina dal più recente'),
    };
    final visti = _visti;
    final accesi = visti.where(_spuntati.contains).length;
    const campo = InputDecoration(isDense: true, contentPadding: EdgeInsets.symmetric(horizontal: 8, vertical: 8), border: OutlineInputBorder());
    return Material(
      elevation: 8,
      color: tema.colorScheme.surface,
      shape: RoundedRectangleBorder(side: BorderSide(color: tema.colorScheme.outlineVariant), borderRadius: BorderRadius.circular(6)),
      clipBehavior: Clip.antiAlias,
      child: DefaultTextStyle.merge(
        style: const TextStyle(fontSize: 13),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          _voce(Icons.arrow_upward, su, () => Navigator.pop(context, NuovoOrdine(crescente: true)), chiave: const ValueKey('filtro-crescente')),
          _voce(Icons.arrow_downward, giu, () => Navigator.pop(context, NuovoOrdine(crescente: false)), chiave: const ValueKey('filtro-decrescente')),
          const Divider(height: 1),
          _voce(Icons.filter_alt_off_outlined, 'Cancella filtro da «${widget.titolo}»',
              widget.attuale == null ? null : () => Navigator.pop(context, NuovoFiltro(null)), chiave: const ValueKey('filtro-cancella')),
          Padding(
            padding: const EdgeInsets.fromLTRB(10, 4, 10, 4),
            child: Row(children: [
              Expanded(
                child: DropdownButtonFormField<Confronto?>(
                  key: const ValueKey('filtro-condizione'),
                  initialValue: _confronto,
                  isExpanded: true,
                  isDense: true,
                  style: tema.textTheme.bodyMedium?.copyWith(fontSize: 13),
                  decoration: campo,
                  items: [
                    const DropdownMenuItem(value: null, child: Text('Condizione…')),
                    for (final c in Confronto.di(widget.tipo)) DropdownMenuItem(value: c, child: Text(c.nomePer(widget.tipo), maxLines: 1, overflow: TextOverflow.ellipsis)),
                  ],
                  onChanged: (v) => setState(() => _confronto = v),
                ),
              ),
              if (_confronto != null) ...[
                const SizedBox(width: 6),
                Expanded(
                  child: TextField(
                    key: const ValueKey('filtro-valore'),
                    controller: _a,
                    autofocus: true,
                    style: const TextStyle(fontSize: 13),
                    decoration: campo.copyWith(hintText: widget.tipo == TipoFiltro.data ? 'gg/mm/aaaa' : null),
                    onSubmitted: (_) => _applica(),
                  ),
                ),
              ],
              if (_confronto == Confronto.tra) ...[
                const SizedBox(width: 6),
                Expanded(
                  child: TextField(
                    key: const ValueKey('filtro-valore-2'),
                    controller: _b,
                    style: const TextStyle(fontSize: 13),
                    decoration: campo.copyWith(hintText: 'e'),
                    onSubmitted: (_) => _applica(),
                  ),
                ),
              ],
            ]),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(10, 2, 10, 4),
            child: TextField(
              key: const ValueKey('filtro-cerca'),
              controller: _cerca,
              style: const TextStyle(fontSize: 13),
              decoration: campo.copyWith(hintText: 'Cerca', prefixIcon: const Icon(Icons.search, size: 18), prefixIconConstraints: const BoxConstraints(minWidth: 32)),
              onSubmitted: (_) => _applica(),
            ),
          ),
          Expanded(
            child: visti.isEmpty
                ? const Center(child: Text('Nessun valore'))
                : ListView.builder(
                    itemExtent: 28,
                    itemCount: visti.length + 1,
                    itemBuilder: (_, i) {
                      if (i == 0) {
                        return _casella(
                          chiave: const ValueKey('filtro-tutti'),
                          spuntata: accesi == 0 ? false : (accesi == visti.length ? true : null),
                          testo: _cerca.text.trim().isEmpty ? '(Seleziona tutto)' : '(Seleziona i risultati)',
                          premi: () => setState(() {
                            _errore = null;
                            accesi == visti.length ? _spuntati.removeAll(visti) : _spuntati.addAll(visti);
                          }),
                        );
                      }
                      final v = visti[i - 1];
                      return _casella(
                        chiave: ValueKey('filtro-valore-$v'),
                        spuntata: _spuntati.contains(v),
                        testo: v.isEmpty ? '(Vuote)' : v.replaceAll('\n', ' '),
                        quante: _conta[v],
                        premi: () => setState(() {
                          _errore = null;
                          _spuntati.contains(v) ? _spuntati.remove(v) : _spuntati.add(v);
                        }),
                      );
                    },
                  ),
          ),
          const Divider(height: 1),
          Padding(
            padding: const EdgeInsets.fromLTRB(10, 6, 10, 6),
            child: Row(children: [
              Expanded(child: Text(_errore ?? '', style: TextStyle(color: tema.colorScheme.error, fontSize: 12))),
              TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
              const SizedBox(width: 4),
              FilledButton(key: const ValueKey('filtro-ok'), onPressed: _applica, child: const Text('OK')),
            ]),
          ),
        ]),
      ),
    );
  }
}
