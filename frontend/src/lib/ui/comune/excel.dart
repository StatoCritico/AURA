import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:intl/intl.dart';

import '../comuni.dart';
import '../permessi.dart';
import 'filtro_excel.dart';

/// I comandi delle tabelle, come in Excel (28/12/2026): seleziona, copia, taglia, incolla, riempi, cancella il contenuto,
/// annulla, ordina e filtra. Gli stessi nella barra sopra la tabella ([BarraExcel]), nel menu del tasto destro
/// ([menuExcel]) e da tastiera ([tastoExcel]). Le tabelle (griglia.dart, tabella_scheda.dart, tabella_lettura.dart) danno
/// un [FoglioExcel]; niente comandi di formato o di aspetto.

/// Un rettangolo di celle, estremi compresi; righe e colonne come a video.
@immutable
class Zona {
  Zona((int, int) a, (int, int) b)
      : r0 = math.min(a.$1, b.$1),
        r1 = math.max(a.$1, b.$1),
        c0 = math.min(a.$2, b.$2),
        c1 = math.max(a.$2, b.$2);

  final int r0, c0, r1, c1;

  int get righe => r1 - r0 + 1;
  int get colonne => c1 - c0 + 1;
  int get celle => righe * colonne;
  bool contiene(int r, int c) => r >= r0 && r <= r1 && c >= c0 && c <= c1;

  @override
  bool operator ==(Object other) => other is Zona && r0 == other.r0 && c0 == other.c0 && r1 == other.r1 && c1 == other.c1;

  @override
  int get hashCode => Object.hash(r0, c0, r1, c1);
}

/// Una tabella vista dai comandi. Righe filtrate e ordinate come a video.
abstract class FoglioExcel {
  int get righe;
  int get colonne;

  /// La zona selezionata (una cella sola se non si è trascinato); null: niente.
  Zona? get zona;

  /// [attiva]: la cella da cui parte la selezione (predefinita l'angolo in alto a sinistra).
  void seleziona(Zona zona, {(int, int)? attiva});

  String titolo(int c);
  TipoFiltro tipo(int c);
  String testo(int r, int c);

  /// Il testo a video, su cui lavora il filtro, se quello che si copia è diverso (gli importi).
  String testoVideo(int r, int c) => testo(r, c);

  /// Falso in tutta la tabella con «Mostra» e nelle tabelle di sola lettura.
  bool get modificabile;
  bool scrivibile(int r, int c);

  /// Scrive i testi nelle celle, come se li si battesse: un solo passo di «Annulla».
  Future<void> scrivi(Map<(int, int), String> celle);

  VoidCallback? get annulla;
  VoidCallback? get ripristina;

  /// Le righe si aprono in una scheda.
  bool get conSchede;

  /// «Vai a scheda» per la riga attiva; null se non c'è una riga attiva o una scheda.
  VoidCallback? get vaiAScheda;
  String get nomeVaiAScheda => 'Vai a scheda';

  /// Id della riga attiva, per il suo collegamento; null se non ne ha.
  int? get idScheda => null;
  VoidCallback? get inserisciRiga => null;
  VoidCallback? get eliminaRighe => null;

  void ordina(int c, {required bool crescente});
  FiltriExcel get filtri;
  String campo(int c);

  /// Con «Mostra» e per gli elenchi di persone vale la regola di «Scarica»: si copia una cella, non la tabella.
  bool get soloUnaCella;
}

// --- testo per gli appunti: righe separate da a capo, celle da tabulazioni, come fa Excel -------------------------

String testoDaCelle(List<List<String>> righe) => [
      for (final r in righe)
        [for (final c in r) RegExp('[\t\n\r]|^"').hasMatch(c) ? '"${c.replaceAll('"', '""')}"' : c].join('\t'),
    ].join('\n');

List<List<String>> celleDaTesto(String testo) {
  final t = testo.replaceAll('\r\n', '\n').replaceAll('\r', '\n');
  final righe = <List<String>>[[]];
  final b = StringBuffer();
  var dentro = false, inizio = true;
  for (var i = 0; i < t.length; i++) {
    final c = t[i];
    if (dentro) {
      if (c != '"') {
        b.write(c);
      } else if (i + 1 < t.length && t[i + 1] == '"') {
        b.write('"');
        i++;
      } else {
        dentro = false;
      }
    } else if (inizio && c == '"' && _chiusa(t, i)) {
      dentro = true;
      inizio = false;
    } else if (c == '\t' || c == '\n') {
      righe.last.add(b.toString());
      b.clear();
      inizio = true;
      if (c == '\n') righe.add([]);
    } else {
      b.write(c);
      inizio = false;
    }
  }
  righe.last.add(b.toString());
  // Excel finisce con un a capo: non è una riga in più
  if (righe.length > 1 && righe.last.length == 1 && righe.last.single.isEmpty) righe.removeLast();
  return righe;
}

/// Le virgolette in [i] aprono una cella tra virgolette solo se si chiudono prima di una tabulazione, un a capo o la fine:
/// «"Bufalini" ospedale» scritto a mano resta com'è.
bool _chiusa(String t, int i) {
  for (var j = i + 1; j < t.length; j++) {
    if (t[j] != '"') continue;
    if (j + 1 < t.length && t[j + 1] == '"') {
      j++;
      continue;
    }
    return j + 1 == t.length || t[j + 1] == '\t' || t[j + 1] == '\n';
  }
  return false;
}

// --- trascinamento ------------------------------------------------------------------------------------------------

/// I [quanti] valori che continuano [valori] trascinando il quadratino. Come Excel: due o più numeri o date a passo
/// costante continuano la serie; tutto il resto (anche un numero solo) si ripete. [indietro]: verso l'alto o a sinistra,
/// dal più vicino al più lontano.
List<String> continua(List<String> valori, int quanti, {bool indietro = false}) {
  final base = indietro ? valori.reversed.toList() : valori;
  final n = base.length;
  if (n >= 2) {
    final date = [for (final v in base) dataDaTesto(v)];
    final nude = base.every((v) => RegExp(r'^\s*(\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2})\s*$').hasMatch(v));
    if (nude && date.every((d) => d != null)) {
      final giorni = [for (var i = 1; i < n; i++) date[i]!.difference(date[i - 1]!).inDays];
      final mesi = [for (var i = 1; i < n; i++) (date[i]!.year - date[i - 1]!.year) * 12 + date[i]!.month - date[i - 1]!.month];
      final perMesi = date.every((d) => d!.day == date.first!.day) && mesi.toSet().length == 1 && mesi.first != 0;
      if (perMesi || giorni.toSet().length == 1) {
        final iso = base.first.trim().contains('-');
        return [
          for (var k = 1; k <= quanti; k++)
            _data(perMesi ? _piuMesi(date.last!, mesi.first * k) : date.last!.add(Duration(days: giorni.first * k)), iso),
        ];
      }
    }
    // solo numeri scritti come numeri: «0012» o «1.234.5» sono codici e si ripetono
    final numeri = [for (final v in base) RegExp(r'^\s*[+-]?(0|[1-9]\d*)(,\d+)?\s*$').hasMatch(v) ? numeroDaTesto(v) : null];
    if (numeri.every((x) => x != null)) {
      final decimali = [for (final v in base) v.contains(',') ? v.trim().split(',').last.length : 0].reduce(math.max);
      final f = math.pow(10, decimali);
      final interi = [for (final x in numeri) (x! * f).round()];
      final passi = {for (var i = 1; i < n; i++) interi[i] - interi[i - 1]};
      if (passi.length == 1) {
        return [for (var k = 1; k <= quanti; k++) ((interi.last + passi.single * k) / f).toStringAsFixed(decimali).replaceAll('.', ',')];
      }
    }
  }
  return [for (var k = 0; k < quanti; k++) base[k % n]];
}

DateTime _piuMesi(DateTime d, int mesi) {
  final m = DateTime.utc(d.year, d.month + mesi);
  return DateTime.utc(m.year, m.month, math.min(d.day, DateTime.utc(m.year, m.month + 1, 0).day));
}

String _data(DateTime d, bool iso) => DateFormat(iso ? 'yyyy-MM-dd' : 'dd/MM/yyyy').format(d);

/// Le celle da scrivere per portare la selezione [origine] fino a [arrivo] (che la contiene, più lunga in un solo verso).
Map<(int, int), String> riempimento(FoglioExcel f, Zona origine, Zona arrivo) {
  final fuori = <(int, int), String>{};
  void linea(List<(int, int)> da, List<(int, int)> a, bool indietro) {
    if (a.isEmpty) return;
    final nuovi = continua([for (final (r, c) in da) f.testo(r, c)], a.length, indietro: indietro);
    for (final (i, p) in a.indexed) {
      fuori[p] = nuovi[i];
    }
  }

  if (arrivo.r1 > origine.r1 || arrivo.r0 < origine.r0) {
    for (var c = origine.c0; c <= origine.c1; c++) {
      final da = [for (var r = origine.r0; r <= origine.r1; r++) (r, c)];
      linea(da, [for (var r = origine.r1 + 1; r <= arrivo.r1; r++) (r, c)], false);
      linea(da, [for (var r = origine.r0 - 1; r >= arrivo.r0; r--) (r, c)], true);
    }
  } else {
    for (var r = origine.r0; r <= origine.r1; r++) {
      final da = [for (var c = origine.c0; c <= origine.c1; c++) (r, c)];
      linea(da, [for (var c = origine.c1 + 1; c <= arrivo.c1; c++) (r, c)], false);
      linea(da, [for (var c = origine.c0 - 1; c >= arrivo.c0; c--) (r, c)], true);
    }
  }
  return fuori;
}

/// Dove arriva il trascinamento del quadratino: solo in verticale o solo in orizzontale, dove si è andati più lontano.
Zona zonaTrascinata(Zona origine, (int, int) punto) {
  final (r, c) = punto;
  final dr = r > origine.r1 ? r - origine.r1 : (r < origine.r0 ? r - origine.r0 : 0);
  final dc = c > origine.c1 ? c - origine.c1 : (c < origine.c0 ? c - origine.c0 : 0);
  if (dr == 0 && dc == 0) return origine;
  return dr.abs() >= dc.abs()
      ? Zona((math.min(origine.r0, r), origine.c0), (math.max(origine.r1, r), origine.c1))
      : Zona((origine.r0, math.min(origine.c0, c)), (origine.r1, math.max(origine.c1, c)));
}

// --- comandi --------------------------------------------------------------------------------------------------------

/// Oltre queste celle in un colpo solo si chiede conferma.
const celleSenzaConferma = 200;

class ComandiExcel {
  ComandiExcel(this.context, this.foglio);

  final BuildContext context;
  final FoglioExcel foglio;

  /// Ultima copia fatta in AURA: serve se il browser non lascia leggere gli appunti.
  static String? _copiato;

  bool get puoScrivere => foglio.modificabile && foglio.zona != null;

  Future<bool> copia({bool intestazioni = false}) async {
    final z = foglio.zona;
    if (z == null) return false;
    if (foglio.soloUnaCella && (z.celle > 1 || intestazioni)) {
      mostraMessaggio(context, 'Qui si copia una cella alla volta: come per «Scarica», servono i permessi per portare fuori la tabella.');
      return false;
    }
    final testo = testoDaCelle([
      if (intestazioni) [for (var c = z.c0; c <= z.c1; c++) foglio.titolo(c)],
      for (var r = z.r0; r <= z.r1; r++) [for (var c = z.c0; c <= z.c1; c++) foglio.testo(r, c)],
    ]);
    _copiato = testo;
    try {
      await Clipboard.setData(ClipboardData(text: testo));
    } catch (_) {
      if (context.mounted) mostraMessaggio(context, 'Il browser non permette di scrivere negli appunti: la copia vale solo dentro AURA.');
    }
    return true;
  }

  Future<void> taglia() async {
    if (puoScrivere && await copia()) await svuota();
  }

  Future<void> svuota() async {
    final z = foglio.zona;
    if (z == null) return;
    await _scrivi({for (var r = z.r0; r <= z.r1; r++) for (var c = z.c0; c <= z.c1; c++) if (foglio.testo(r, c).isNotEmpty) (r, c): ''});
  }

  Future<void> incolla() async {
    if (!puoScrivere) return;
    String? testo;
    try {
      testo = (await Clipboard.getData(Clipboard.kTextPlain))?.text;
    } catch (_) {
      testo = _copiato;
      if (testo == null && context.mounted) {
        mostraMessaggio(context, 'Il browser non lascia leggere gli appunti: consenti «Appunti» per questo sito, dal lucchetto accanto all\'indirizzo.');
      }
    }
    final z = foglio.zona;
    if (testo == null || testo.isEmpty || z == null || !context.mounted) return;
    final blocco = celleDaTesto(testo);
    final alte = blocco.length, larghe = blocco.map((r) => r.length).reduce(math.max);
    // un blocco che sta un numero intero di volte nella selezione si ripete; altrimenti si incolla una volta dall'angolo
    final ripeti = z.righe % alte == 0 && z.colonne % larghe == 0;
    final fino = ripeti ? (z.r1, z.c1) : (z.r0 + alte - 1, z.c0 + larghe - 1);
    final celle = <(int, int), String>{};
    var tagliate = 0;
    for (var r = z.r0; r <= fino.$1; r++) {
      for (var c = z.c0; c <= fino.$2; c++) {
        final riga = blocco[(r - z.r0) % alte], i = (c - z.c0) % larghe;
        if (i >= riga.length) continue;
        r < foglio.righe && c < foglio.colonne ? celle[(r, c)] = riga[i] : tagliate++;
      }
    }
    if (tagliate > 0) mostraMessaggio(context, '$tagliate celle copiate escono dalla tabella e non si incollano: per righe in più usa «Nuovo».');
    final a = (math.min(fino.$1, foglio.righe - 1), math.min(fino.$2, foglio.colonne - 1));
    if (await _scrivi(celle)) foglio.seleziona(Zona((z.r0, z.c0), a));
  }

  /// La prima riga (o colonna) della selezione nelle altre; con una riga sola, da quella sopra: come Ctrl+D e Ctrl+R.
  Future<void> riempi({required bool inBasso}) async {
    final z = foglio.zona;
    if (z == null) return;
    final celle = <(int, int), String>{};
    if (inBasso) {
      final da = z.righe > 1 ? z.r0 : z.r0 - 1;
      if (da < 0) return;
      for (var c = z.c0; c <= z.c1; c++) {
        for (var r = da + 1; r <= z.r1; r++) {
          celle[(r, c)] = foglio.testo(da, c);
        }
      }
    } else {
      final da = z.colonne > 1 ? z.c0 : z.c0 - 1;
      if (da < 0) return;
      for (var r = z.r0; r <= z.r1; r++) {
        for (var c = da + 1; c <= z.c1; c++) {
          celle[(r, c)] = foglio.testo(r, da);
        }
      }
    }
    await _scrivi(celle);
  }

  Future<void> trascina(Zona origine, Zona arrivo) async {
    if (arrivo == origine || !foglio.modificabile) return;
    if (await _scrivi(riempimento(foglio, origine, arrivo))) foglio.seleziona(arrivo);
  }

  Future<bool> _scrivi(Map<(int, int), String> celle) async {
    if (!foglio.modificabile || celle.isEmpty) return false;
    final buone = {for (final e in celle.entries) if (foglio.scrivibile(e.key.$1, e.key.$2) && foglio.testo(e.key.$1, e.key.$2) != e.value) e.key: e.value};
    final ferme = celle.keys.where((k) => !foglio.scrivibile(k.$1, k.$2)).length;
    if (buone.isEmpty) {
      if (ferme > 0) mostraMessaggio(context, ferme == 1 ? 'Questa cella non si modifica.' : 'Queste celle non si modificano.');
      return false;
    }
    if (buone.length > celleSenzaConferma &&
        !await conferma(context, 'Modificare ${buone.length} celle?', 'Si salvano subito nell\'archivio. «Annulla» le riporta com\'erano.')) {
      return false;
    }
    await foglio.scrivi(buone);
    if (ferme > 0 && context.mounted) mostraMessaggio(context, ferme == 1 ? '1 cella non si modifica ed è rimasta com\'era.' : '$ferme celle non si modificano e sono rimaste com\'erano.');
    return true;
  }

  void selezionaTutto() {
    if (foglio.righe > 0) foglio.seleziona(Zona((0, 0), (foglio.righe - 1, foglio.colonne - 1)));
  }

  void selezionaRiga() {
    if (foglio.zona case final z?) foglio.seleziona(Zona((z.r0, 0), (z.r1, foglio.colonne - 1)));
  }

  void selezionaColonna() {
    if (foglio.zona case final z?) foglio.seleziona(Zona((0, z.c0), (foglio.righe - 1, z.c1)));
  }

  void filtraPerCella() {
    if (foglio.zona case final z?) {
      foglio.filtri.metti(foglio.campo(z.c0), foglio.tipo(z.c0), FiltroColonna(valori: {foglio.testoVideo(z.r0, z.c0).trim()}));
    }
  }
}

/// I tasti di Excel su una cella non in modifica. Vero se il tasto era un comando.
bool tastoExcel(KeyEvent e, ComandiExcel k) {
  if (e is KeyUpEvent) return false;
  final t = HardwareKeyboard.instance, f = k.foglio, tasto = e.logicalKey;
  final ctrl = t.isControlPressed || t.isMetaPressed;
  if (t.isAltPressed) return false;
  if (!ctrl) {
    if (tasto == LogicalKeyboardKey.delete || tasto == LogicalKeyboardKey.backspace) {
      if (f.modificabile) k.svuota();
      return true;
    }
    if (tasto == LogicalKeyboardKey.space && t.isShiftPressed) {
      k.selezionaRiga();
      return true;
    }
    return false;
  }
  final VoidCallback? azione = switch (tasto) {
    LogicalKeyboardKey.keyC => k.copia,
    LogicalKeyboardKey.keyX => k.taglia,
    LogicalKeyboardKey.keyV => k.incolla,
    LogicalKeyboardKey.keyA => k.selezionaTutto,
    LogicalKeyboardKey.keyD => () => k.riempi(inBasso: true),
    LogicalKeyboardKey.keyR => () => k.riempi(inBasso: false),
    LogicalKeyboardKey.keyZ => t.isShiftPressed ? f.ripristina : f.annulla,
    LogicalKeyboardKey.keyY => f.ripristina,
    LogicalKeyboardKey.space => k.selezionaColonna,
    _ => null,
  };
  if (azione == null) return tasto == LogicalKeyboardKey.keyZ || tasto == LogicalKeyboardKey.keyY; // «Annulla» senza niente da annullare non passa al browser
  azione();
  return true;
}

// --- barra e menu -----------------------------------------------------------------------------------------------------

/// I comandi sopra la tabella. Si ridisegna con [ascolta] (selezione, filtri).
class BarraExcel extends StatelessWidget {
  const BarraExcel({super.key, required this.foglio, required this.ascolta, this.conScheda = true, this.inizio = const [], this.fine = const []});

  final FoglioExcel Function() foglio;
  final Listenable ascolta;

  /// Il pulsante «Vai a scheda» (falso dove la pagina ne ha già uno).
  final bool conScheda;

  /// Altri comandi della tabella, prima e dopo.
  final List<Widget> inizio, fine;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: ascolta,
        builder: (context, _) {
          final f = foglio(), k = ComandiExcel(context, f), z = f.zona, scrive = k.puoScrivere;
          Widget tasto(String chiave, IconData icona, String nome, VoidCallback? premi, {bool acceso = false}) => IconButton(
                key: ValueKey('excel-$chiave'),
                tooltip: nome,
                iconSize: 18,
                visualDensity: VisualDensity.compact,
                constraints: const BoxConstraints(minWidth: 30, minHeight: 30),
                padding: EdgeInsets.zero,
                isSelected: acceso,
                icon: Icon(icona),
                onPressed: premi,
              );
          const stacco = SizedBox(height: 20, child: VerticalDivider(width: 9));
          Widget gruppo(List<Widget> w) => Row(mainAxisSize: MainAxisSize.min, children: [...w, stacco]);
          return Wrap(spacing: 2, runSpacing: 2, crossAxisAlignment: WrapCrossAlignment.center, children: [
            ...inizio,
            if (f.modificabile)
              gruppo([
                tasto('annulla', Icons.undo, 'Annulla (Ctrl+Z)', f.annulla),
                tasto('ripristina', Icons.redo, 'Ripristina (Ctrl+Y)', f.ripristina),
              ]),
            gruppo([
              if (f.modificabile) tasto('taglia', Icons.content_cut, 'Taglia (Ctrl+X)', scrive ? k.taglia : null),
              tasto('copia', Icons.content_copy, 'Copia (Ctrl+C)', z == null ? null : k.copia),
              if (f.modificabile) tasto('incolla', Icons.content_paste, 'Incolla (Ctrl+V)', scrive ? k.incolla : null),
            ]),
            if (f.modificabile)
              gruppo([
                tasto('giu', Icons.vertical_align_bottom, 'Riempi in basso (Ctrl+D)', scrive ? () => k.riempi(inBasso: true) : null),
                tasto('destra', Icons.keyboard_tab, 'Riempi a destra (Ctrl+R)', scrive ? () => k.riempi(inBasso: false) : null),
                tasto('svuota', Icons.backspace_outlined, 'Cancella il contenuto (Canc)', scrive ? k.svuota : null),
              ]),
            gruppo([
              tasto('tutto', Icons.select_all, 'Seleziona tutto (Ctrl+A)', f.righe == 0 ? null : k.selezionaTutto),
              tasto('filtro', Icons.filter_alt_outlined, f.filtri.visibili ? 'Togli i filtri dalle intestazioni' : 'Filtro nelle intestazioni', f.filtri.cambiaVisibili,
                  acceso: f.filtri.visibili),
              if (f.filtri.attivi) tasto('togli-filtri', Icons.filter_alt_off_outlined, 'Cancella i filtri', f.filtri.togli),
            ]),
            if (conScheda && f.conSchede)
              TextButton.icon(
                key: const ValueKey('excel-scheda'),
                onPressed: z == null ? null : f.vaiAScheda,
                icon: const Icon(Icons.open_in_new, size: 18),
                label: Text(f.nomeVaiAScheda),
              ),
            ...fine,
            if (z != null && z.celle > 1) _Conti(foglio: f, zona: z),
          ]);
        },
      );
}

/// In fondo alla barra i conti della selezione, come nella riga di stato di Excel.
class _Conti extends StatelessWidget {
  const _Conti({required this.foglio, required this.zona});

  final FoglioExcel foglio;
  final Zona zona;

  @override
  Widget build(BuildContext context) {
    var piene = 0;
    final numeri = <num>[];
    if (zona.celle <= 100000) {
      for (var c = zona.c0; c <= zona.c1; c++) {
        final conta = foglio.tipo(c) == TipoFiltro.numero;
        for (var r = zona.r0; r <= zona.r1; r++) {
          final t = foglio.testo(r, c);
          if (t.trim().isEmpty) continue;
          piene++;
          if (conta) if (numeroDaTesto(t) case final n?) numeri.add(n);
        }
      }
    }
    final f = NumberFormat('#,##0.##', 'it_IT');
    final somma = numeri.fold<num>(0, (a, b) => a + b);
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 6),
      child: Text(
        ['${zona.righe} × ${zona.colonne}', 'Conteggio: $piene', if (numeri.length > 1) ...['Media: ${f.format(somma / numeri.length)}', 'Somma: ${f.format(somma)}']].join('  ·  '),
        key: const ValueKey('excel-conti'),
        style: Theme.of(context).textTheme.bodySmall,
      ),
    );
  }
}

/// Il menu del tasto destro, nel punto [dove]. La cella sotto il puntatore è già attiva.
Future<void> menuExcel(BuildContext context, Offset dove, FoglioExcel f) async {
  final k = ComandiExcel(context, f), z = f.zona, m = f.modificabile, scrive = k.puoScrivere;
  if (z == null) return;
  final voci = <(String, IconData, String, String, VoidCallback?)?>[
    if (f.vaiAScheda != null) ('scheda', Icons.open_in_new, f.nomeVaiAScheda, '', f.vaiAScheda),
    if (f.idScheda case final id?) ('collegamento', Icons.link, 'Copia il collegamento alla scheda', '', () => copiaCollegamento(context, id: id)),
    if (f.vaiAScheda != null || f.idScheda != null) null,
    if (m) ('taglia', Icons.content_cut, 'Taglia', 'Ctrl+X', scrive ? k.taglia : null),
    ('copia', Icons.content_copy, 'Copia', 'Ctrl+C', k.copia),
    if (!f.soloUnaCella) ('copia-titoli', Icons.table_chart_outlined, 'Copia con le intestazioni', '', () => k.copia(intestazioni: true)),
    if (m) ('incolla', Icons.content_paste, 'Incolla', 'Ctrl+V', scrive ? k.incolla : null),
    if (m) ...[
      null,
      ('giu', Icons.vertical_align_bottom, 'Riempi in basso', 'Ctrl+D', () => k.riempi(inBasso: true)),
      ('destra', Icons.keyboard_tab, 'Riempi a destra', 'Ctrl+R', () => k.riempi(inBasso: false)),
      ('svuota', Icons.backspace_outlined, 'Cancella il contenuto', 'Canc', k.svuota),
      if (f.inserisciRiga != null) ('inserisci', Icons.add, 'Inserisci una riga', '', f.inserisciRiga),
      if (f.eliminaRighe != null) ('elimina', Icons.delete_outline, z.righe == 1 ? 'Elimina la riga' : 'Elimina ${z.righe} righe', '', f.eliminaRighe),
      null,
      ('annulla', Icons.undo, 'Annulla', 'Ctrl+Z', f.annulla),
      ('ripristina', Icons.redo, 'Ripristina', 'Ctrl+Y', f.ripristina),
    ],
    null,
    ('riga', Icons.table_rows_outlined, 'Seleziona la riga', 'Maiusc+Spazio', k.selezionaRiga),
    ('colonna', Icons.view_column_outlined, 'Seleziona la colonna', 'Ctrl+Spazio', k.selezionaColonna),
    ('tutto', Icons.select_all, 'Seleziona tutto', 'Ctrl+A', k.selezionaTutto),
    null,
    ('crescente', Icons.arrow_upward, 'Ordina in modo crescente', '', () => f.ordina(z.c0, crescente: true)),
    ('decrescente', Icons.arrow_downward, 'Ordina in modo decrescente', '', () => f.ordina(z.c0, crescente: false)),
    ('filtra', Icons.filter_alt_outlined, 'Filtra per il valore della cella', '', k.filtraPerCella),
    if (f.filtri.attivi) ('togli-filtri', Icons.filter_alt_off_outlined, 'Cancella i filtri', '', f.filtri.togli),
  ];
  final tema = Theme.of(context);
  final piano = Overlay.of(context, rootOverlay: true).context.findRenderObject()! as RenderBox;
  final punto = piano.globalToLocal(dove);
  final scelta = await SenzaMenuBrowser.durante(() => showMenu<String>(
    context: context,
    useRootNavigator: true,
    position: RelativeRect.fromRect(punto & Size.zero, Offset.zero & piano.size),
    constraints: const BoxConstraints(minWidth: 280, maxWidth: 360),
    items: [
      for (final v in voci)
        if (v == null)
          const PopupMenuDivider(height: 7)
        else
          PopupMenuItem<String>(
            key: ValueKey('menu-${v.$1}'),
            value: v.$1,
            enabled: v.$5 != null,
            height: 30,
            padding: EdgeInsets.zero,
            child: VoceSopraIframe(
              child: Container(
                height: 30,
                padding: const EdgeInsets.symmetric(horizontal: 12),
                child: Row(children: [
                  Icon(v.$2, size: 17, color: v.$5 == null ? tema.disabledColor : tema.colorScheme.onSurfaceVariant),
                  const SizedBox(width: 10),
                  Expanded(child: Text(v.$3, style: TextStyle(fontSize: 13, color: v.$5 == null ? tema.disabledColor : null))),
                  Text(v.$4, style: TextStyle(fontSize: 11, color: tema.colorScheme.outline)),
                ]),
              ),
            ),
          ),
    ],
  ));
  if (scelta != null && context.mounted) voci.nonNulls.firstWhere((v) => v.$1 == scelta).$5?.call();
}

/// Sopra una tabella il tasto destro apre il menu di AURA e non quello del browser, che altrove resta.
class SenzaMenuBrowser extends StatefulWidget {
  const SenzaMenuBrowser({super.key, required this.child});

  final Widget child;

  static int _motivi = 0;

  /// Il menu del browser è fermo: il mouse è su una tabella o il menu di AURA è aperto.
  @visibleForTesting
  static bool get fermo => _motivi > 0;

  static void _conta(int quanti) {
    _motivi += quanti;
    if (!kIsWeb) return;
    _motivi > 0 ? BrowserContextMenu.disableContextMenu() : BrowserContextMenu.enableContextMenu();
  }

  /// Tiene fermo il menu del browser finché [menu] è aperto. Su Windows il browser apre il suo quando si rilascia il tasto: a quel
  /// punto il menu di AURA copre già la tabella e per lei il mouse è uscito. Lo stesso chiudendo il menu con il tasto destro, quindi
  /// si aspetta anche un momento dopo la chiusura.
  static Future<T?> durante<T>(Future<T?> Function() menu) async {
    _conta(1);
    try {
      return await menu();
    } finally {
      kIsWeb ? Timer(const Duration(milliseconds: 600), () => _conta(-1)) : _conta(-1);
    }
  }

  @override
  State<SenzaMenuBrowser> createState() => _SenzaMenuBrowserState();
}

class _SenzaMenuBrowserState extends State<SenzaMenuBrowser> {
  bool _qui = false;

  void _cambia(bool dentro) {
    if (dentro == _qui) return;
    _qui = dentro;
    SenzaMenuBrowser._conta(dentro ? 1 : -1);
  }

  @override
  void dispose() {
    _cambia(false);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) =>
      MouseRegion(opaque: false, onEnter: (_) => _cambia(true), onExit: (_) => _cambia(false), child: widget.child);
}

/// Il quadratino in basso a destra della selezione: si trascina per riempire le celle vicine.
class QuadratinoRiempi extends StatelessWidget {
  const QuadratinoRiempi({super.key, required this.onTrascina, required this.onFine});

  static const lato = 9.0;

  /// Punto del puntatore, in coordinate dello schermo.
  final ValueChanged<Offset> onTrascina;
  final VoidCallback onFine;

  @override
  Widget build(BuildContext context) => Tooltip(
        message: 'Trascina per riempire le celle vicine',
        waitDuration: const Duration(milliseconds: 800),
        child: MouseRegion(
          cursor: SystemMouseCursors.precise,
          child: Listener(
            key: const ValueKey('excel-quadratino'),
            behavior: HitTestBehavior.opaque,
            onPointerMove: (e) => onTrascina(e.position),
            onPointerUp: (_) => onFine(),
            onPointerCancel: (_) => onFine(),
            child: Container(
              width: lato,
              height: lato,
              decoration: BoxDecoration(color: Theme.of(context).colorScheme.primary, border: Border.all(color: Theme.of(context).colorScheme.surface)),
            ),
          ),
        ),
      );
}

/// La regola di «Scarica» per la copia: con «Mostra» e negli elenchi di persone si copia una cella alla volta.
bool copiaRidotta(BuildContext context, {bool? consultazione, bool persone = false}) =>
    (consultazione ?? soloConsultazione(context)) || (persone && !(utenteDi(context)?.isAdmin ?? true));
