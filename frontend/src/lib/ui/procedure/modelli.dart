/// AURA – procedure guidate e macro: gli oggetti dell'API `/api/v1/macro` (progettazione/aura_macro.md).
library;

const apiMacro = '/api/v1/macro';

int? _intero(Object? v) => v is num ? v.toInt() : int.tryParse('${v ?? ''}');
List<String> _testi(Object? v) => [for (final x in v is List ? v : const []) '$x'];
List<Map<String, dynamic>> _oggetti(Object? v) => [for (final x in v is List ? v : const []) if (x is Map) Map<String, dynamic>.from(x)];

class ProceduraGuidata {
  ProceduraGuidata.daJson(Map<String, dynamic> j)
      : codice = '${j['codice']}',
        titolo = '${j['titolo'] ?? j['codice']}',
        descrizione = '${j['descrizione'] ?? ''}',
        pagine = _testi(j['pagine']),
        permesso = '${j['permesso'] ?? 'usa'}',
        durata = _intero(j['durata']),
        origine = '${j['origine'] ?? 'predefinita'}',
        eseguibile = j['eseguibile'] != false,
        motivo = j['motivo'] as String?,
        conferme = _conta(j['conferme']),
        aMano = _conta(j['a_mano']),
        sorgente = j['sorgente'] as String?,
        passi = [
          for (final p in j['passi'] is List ? j['passi'] as List : const [])
            p is Map ? (testo: '${p['testo']}', livello: _intero(p['livello']) ?? 0) : (testo: '$p', livello: 0),
        ];

  final String codice;
  final String titolo;
  final String descrizione;
  final List<String> pagine;
  final String permesso;

  /// Minuti.
  final int? durata;

  /// predefinita, mia, condivisa
  final String origine;
  final bool eseguibile;

  /// Perché non si può eseguire.
  final String? motivo;

  /// Quante volte chiede conferma prima di un'operazione delicata, e quanti passi si fanno a mano nella pagina.
  final int conferme;
  final int aMano;
  final String? sorgente;

  /// Che cosa fa, una frase per passo; [livello]: rientro dentro i blocchi.
  final List<({String testo, int livello})> passi;

  bool get predefinita => origine == 'predefinita';

  static int _conta(Object? v) => v == true ? 1 : (v is List ? v.length : (_intero(v) ?? 0));

  bool contiene(String cercato) {
    final testo = senzaAccenti('$titolo $descrizione $codice');
    return senzaAccenti(cercato).split(RegExp(r'\s+')).every(testo.contains);
  }
}

/// Una procedura proposta dalla Chat AI, con i valori già riconosciuti nella domanda.
class ProceduraProposta {
  ProceduraProposta(this.codice, {String? titolo, this.descrizione = '', this.valori = const {}}) : titolo = titolo ?? codice;

  ProceduraProposta.daJson(Map j)
      : codice = '${j['codice']}',
        titolo = '${j['titolo'] ?? j['codice']}',
        descrizione = '${j['descrizione'] ?? ''}',
        valori = j['valori'] is Map ? Map<String, dynamic>.from(j['valori'] as Map) : const {};

  final String codice;
  final String titolo;
  final String descrizione;
  final Map<String, dynamic> valori;
}

class EventoMacro {
  EventoMacro(this.n, this.dati);

  final int n;
  final Map<String, dynamic> dati;

  String get tipo => '${dati['tipo']}';
  String get testo => '${dati['testo'] ?? ''}';

  /// Ha cambiato qualcosa in AURA.
  bool get scrittura => tipo == 'operazione' && dati['esito'] != 'errore' && !const {'GET', 'HEAD', ''}.contains('${dati['metodo'] ?? ''}'.toUpperCase());

  List<Map<String, dynamic>> get righe => _oggetti(dati['righe']);

  /// Titolo → campo.
  Map<String, String> get colonne => {for (final c in _oggetti(dati['colonne'])) '${c['titolo'] ?? c['campo']}': '${c['campo']}'};
}

class RichiestaMacro {
  RichiestaMacro(this.dati);

  final Map<String, dynamic> dati;

  Object? get id => dati['id'];
  String get tipo => '${dati['tipo']}';
  String get etichetta => '${dati['etichetta'] ?? ''}';
  String get testo => '${dati['testo'] ?? ''}';
  String? get aiuto => (dati['aiuto'] as String?)?.trim();
  bool get obbligatorio => dati['obbligatorio'] == true;
  Object? get predefinito => dati['predefinito'];
  num? get minimo => _numero(dati['minimo']);
  num? get massimo => _numero(dati['massimo']);
  String? get formato => dati['formato'] as String?;
  bool get multiplo => dati['multiplo'] == true;
  bool get pericolo => dati['pericolo'] == true;
  List<String> get dettagli => _testi(dati['dettagli']);

  /// Estensioni ammesse, minuscole e senza punto.
  List<String> get tipi {
    final t = dati['tipi'];
    return [
      for (final x in t is List ? t : '${t ?? ''}'.split(','))
        if ('$x'.trim().replaceFirst(RegExp(r'^\*?\.'), '').toLowerCase() case final e when e.isNotEmpty) e,
    ];
  }

  List<({Object? valore, String etichetta})> get opzioni => [
        for (final (i, o) in (dati['opzioni'] is List ? dati['opzioni'] as List : const []).indexed)
          o is Map ? (valore: o['valore'] ?? i, etichetta: '${o['etichetta'] ?? o['valore']}') : (valore: i, etichetta: '$o'),
      ];

  static num? _numero(Object? v) => v is num ? v : num.tryParse('${v ?? ''}');
}

class EsecuzioneMacro {
  EsecuzioneMacro.daJson(Map<String, dynamic> j) : id = '${j['id']}' {
    unisci(j);
  }

  final String id;
  String? codice;
  String titolo = 'Procedura';
  String stato = 'pronta';
  int istruzione = 0;
  int istruzioni = 0;
  final eventi = <EventoMacro>[];
  RichiestaMacro? richiesta;
  String? errore;

  /// Fra quanti secondi richiamare `avanza` mentre si aspetta un lavoro del worker; null: subito.
  num? attesa;
  String? creataIl;
  String? aggiornataIl;

  static const _finali = {'conclusa', 'errore', 'annullata'};

  /// Si va avanti senza l'utente.
  bool get inCorso => stato == 'pronta' || stato == 'in_corso';
  bool get finita => _finali.contains(stato);
  bool get sospesa => !finita;

  int get ultimo => eventi.isEmpty ? 0 : eventi.last.n;

  String get etichettaStato => etichettaDi(stato);

  static String etichettaDi(String stato) => switch (stato) {
        'pronta' => 'Pronta',
        'in_corso' => 'In corso',
        'in_attesa' => 'Aspetta una risposta',
        'da_verificare' => 'Da verificare',
        'conclusa' => 'Conclusa',
        'errore' => 'Non riuscita',
        'annullata' => 'Annullata',
        _ => stato,
      };

  /// Aggiorna con una risposta dell'API (con tutti gli eventi o solo i nuovi); restituisce gli eventi nuovi.
  List<EventoMacro> unisci(Map<String, dynamic> j) {
    codice = j['codice'] as String? ?? codice;
    titolo = j['titolo'] as String? ?? titolo;
    stato = j['stato'] as String? ?? stato;
    istruzione = _intero(j['istruzione']) ?? istruzione;
    istruzioni = _intero(j['istruzioni']) ?? istruzioni;
    attesa = j['attesa'] as num?;
    creataIl = j['creata_il'] as String? ?? creataIl;
    aggiornataIl = j['aggiornata_il'] as String? ?? aggiornataIl;
    richiesta = j['richiesta'] is Map ? RichiestaMacro(Map<String, dynamic>.from(j['richiesta'] as Map)) : null;
    errore = switch (j['errore']) {
      null => null,
      final Map m => '${m['messaggio'] ?? m}',
      final e => '$e',
    };
    final nuovi = <EventoMacro>[];
    for (final e in _oggetti(j['eventi'])) {
      final n = _intero(e['n']) ?? ultimo + 1;
      if (eventi.any((v) => v.n == n)) continue;
      final evento = EventoMacro(n, e);
      eventi.add(evento);
      nuovi.add(evento);
    }
    eventi.sort((a, b) => a.n.compareTo(b.n));
    return nuovi;
  }
}

/// Minuscolo e senza accenti, per le ricerche.
String senzaAccenti(String s) {
  const da = 'àáâäèéêëìíîïòóôöùúûü', a = 'aaaaeeeeiiiioooouuuu';
  final b = StringBuffer();
  for (final c in s.toLowerCase().split('')) {
    final i = da.indexOf(c);
    b.write(i < 0 ? c : a[i]);
  }
  return b.toString();
}

/// Un numero scritto all'italiana: «1.234,5», «12,5», «1200», ma anche «12.5»; null se non è un numero. Il punto da solo con tre
/// cifre dopo («1.200») è il separatore delle migliaia.
num? numeroScritto(String testo) {
  var t = testo.replaceAll(RegExp(r'[\s\u00a0€]'), '');
  if (t.contains(',')) {
    if (!RegExp(r'^[+-]?(\d{1,3}(\.\d{3})+|\d+),\d+$').hasMatch(t)) return null;
    t = t.replaceAll('.', '').replaceAll(',', '.');
  } else if (RegExp(r'^[+-]?[1-9]\d{0,2}(\.\d{3})+$').hasMatch(t)) {
    t = t.replaceAll('.', '');
  }
  if (!RegExp(r'^[+-]?\d+(\.\d+)?$').hasMatch(t)) return null;
  final n = num.parse(t);
  return n is double && n == n.truncateToDouble() && n.abs() < 1e15 ? n.toInt() : n;
}

/// «1234.5» → «1234,5».
String numeroItaliano(num n) => '$n'.replaceAll('.', ',');

/// «26/12/2026» (anche con - o ., o con l'anno di due cifre) o «2026-12-26» → «2026-12-26»; null se non è una data.
String? dataScritta(String testo) {
  final t = testo.trim();
  final iso = RegExp(r'^(\d{4})-(\d{1,2})-(\d{1,2})').firstMatch(t);
  final ita = RegExp(r'^(\d{1,2})[/.\- ](\d{1,2})[/.\- ](\d{4}|\d{2})$').firstMatch(t);
  final (int a, int m, int g) p;
  if (iso != null) {
    p = (int.parse(iso[1]!), int.parse(iso[2]!), int.parse(iso[3]!));
  } else if (ita != null) {
    final anno = int.parse(ita[3]!);
    p = (anno < 100 ? 2000 + anno : anno, int.parse(ita[2]!), int.parse(ita[1]!));
  } else {
    return null;
  }
  final d = DateTime(p.$1, p.$2, p.$3);
  if (d.year != p.$1 || d.month != p.$2 || d.day != p.$3) return null;
  String due(int n) => n.toString().padLeft(2, '0');
  return '${p.$1.toString().padLeft(4, '0')}-${due(p.$2)}-${due(p.$3)}';
}
