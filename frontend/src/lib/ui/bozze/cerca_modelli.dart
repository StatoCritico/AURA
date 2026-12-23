/// Ricerca dei modelli per parole libere in «Nuovo atto» (23/12/2026), quando non è scelta una fase.
///
/// Si cercano le parole nel titolo, nella descrizione, nella tipologia, nel codice e nei nomi delle fasi del
/// modello, senza badare ad accenti, maiuscole e desinenze («affidamenti» trova «affidamento»). Prima i modelli
/// che hanno tutte le parole; se nessuno le ha tutte, quelli che ne hanno qualcuna. Senza parole: tutti.
library;

const _accenti = {'à': 'a', 'á': 'a', 'è': 'e', 'é': 'e', 'ì': 'i', 'í': 'i', 'ò': 'o', 'ó': 'o', 'ù': 'u', 'ú': 'u'};

/// Parole troppo comuni per distinguere un modello da un altro.
const _comuni = {
  'di', 'del', 'dello', 'della', 'dei', 'degli', 'delle', 'il', 'lo', 'la', 'gli', 'le', 'un', 'una', 'uno', 'per', //
  'con', 'da', 'dal', 'dalla', 'in', 'nel', 'nella', 'al', 'allo', 'alla', 'ai', 'agli', 'alle', 'ed', 'su', 'sul', 'sulla',
};

List<String> _parole(String testo) => testo
    .toLowerCase()
    .split('')
    .map((c) => _accenti[c] ?? c)
    .join()
    .split(RegExp('[^a-z0-9]+'))
    .where((p) => p.isNotEmpty)
    .toList();

/// Parola senza le vocali finali (singolare/plurale, maschile/femminile); le parole corte restano intere.
String _radice(String parola) => parola.length < 5 ? parola : parola.replaceFirst(RegExp(r'[aeio]{1,2}$'), '');

/// Prima fase della classificazione del modello che c'è fra le [fasi] dell'ente: quella in cui il documento va
/// di norma. Null se il modello non ne indica.
Map<String, dynamic>? fasePredefinita(Map<String, dynamic> modello, List<Map<String, dynamic>> fasi) {
  for (final codice in codiciFasi(modello)) {
    for (final f in fasi) {
      if ('${f['codice']}' == codice) return f;
    }
  }
  return null;
}

/// Codici delle fasi in cui il modello si usa (vuoto = tutte).
List<String> codiciFasi(Map<String, dynamic> modello) =>
    ((modello['classificazione'] as Map<String, dynamic>?)?['fasi'] as List?)?.map((c) => '$c').toList() ?? const [];

/// I [modelli] correlati alle parole di [testo], dal più vicino.
List<Map<String, dynamic>> cercaModelli(
  String testo,
  List<Map<String, dynamic>> modelli,
  List<Map<String, dynamic>> fasi,
) {
  final tutte = _parole(testo);
  final utili = tutte.where((p) => !_comuni.contains(p)).toList();
  // mentre si scrive «de…» la parola può essere ancora solo un articolo: allora si cerca quella
  final cercate = {for (final p in utili.isEmpty ? tutte : utili) _radice(p)}.toList();
  if (cercate.isEmpty) return List.of(modelli);

  final trovati = <({Map<String, dynamic> modello, int parole, int punti, int posto})>[];
  for (final (i, m) in modelli.indexed) {
    final codici = codiciFasi(m);
    final titolo = _parole('${m['titolo'] ?? ''}');
    final altro = _parole([
      m['codice'], m['tipologia_descrizione'], m['descrizione'], //
      for (final f in fasi)
        if (codici.contains('${f['codice']}')) '${f['codice']} ${f['nome']}',
    ].whereType<Object>().join(' '));
    var parole = 0, punti = 0;
    for (final c in cercate) {
      if (titolo.any((p) => p.startsWith(c))) {
        parole++;
        punti += 3;
      } else if (altro.any((p) => p.startsWith(c))) {
        parole++;
        punti++;
      }
    }
    if (parole > 0) trovati.add((modello: m, parole: parole, punti: punti, posto: i));
  }
  final conTutte = trovati.where((t) => t.parole == cercate.length).toList();
  final scelti = conTutte.isNotEmpty ? conTutte : trovati;
  scelti.sort((a, b) {
    if (a.parole != b.parole) return b.parole - a.parole;
    if (a.punti != b.punti) return b.punti - a.punti;
    return a.posto - b.posto; // a parità, l'ordine dell'elenco
  });
  return [for (final t in scelti) t.modello];
}
