/// AURA – Contratti → Nuovi affidamenti (modulo RUP): etichette, elenchi e funzioni condivise dalla
/// pagina, dalla scheda dei contratti e da «CIG e CUP». Le regole vere (campi per natura, sicurezza,
/// controlli) arrivano dall'API (`GET /contratti/proposte/riferimenti`, common/contratti/proposte.py).
library;

const etichetteProcedure = {
  'affidamento_diretto': 'Affidamento diretto',
  'negoziata': 'Procedura negoziata',
  'aperta': 'Procedura aperta',
  'adesione_convenzione': 'Adesione a convenzione',
  'adesione_accordo_quadro': 'Adesione ad accordo quadro',
  'contratto_applicativo': 'Contratto applicativo (di un accordo quadro)',
  'incarico_occasionale': 'Incarico occasionale',
  'altro': 'Altro',
};

const etichetteFinanziamenti = {'stato': 'Stato', 'regione': 'Regione', 'aziendale': 'Azienda'};

const etichetteNature = {
  'lavori': 'Lavori',
  'servizi': 'Servizi',
  'servizi_intellettuali': 'Servizi di natura intellettuale (incarichi a professionisti)',
  'fornitura': 'Fornitura (mera)',
  'fornitura_posa': 'Fornitura con posa',
};

const etichetteStatiProposta = {
  'bozza': 'Bozza',
  'inviata': 'Inviato',
  'presa_in_carico': 'Preso in carico',
  'respinta': 'Respinto',
  'creata': 'Contratto creato',
};

/// Il messaggio per chi non è nella tabella dei RUP (se l'API non lo manda).
const messaggioNonRup = 'Il tuo utente non è registrato come RUP: chiedi all\'ufficio amministrativo di aggiungerti';

/// Stati in cui il RUP può ancora modificare il modulo.
const statiModificabili = {'bozza', 'respinta'};

/// Nomi dei campi in linguaggio semplice: etichette e schermata «Da completare».
const etichetteCampiProposta = {
  'categoria': 'Categoria',
  'natura': 'Natura della prestazione',
  'dec_nome': 'DEC / DL',
  'dec_email': 'E-mail del DEC / DL',
  'dec_esterno': 'DEC / DL dipendente o esterno',
  'cse_nome': 'CSE',
  'cse_email': 'E-mail del CSE',
  'cse_esterno': 'CSE dipendente o esterno',
  'soa_categorie': 'Categorie OG/OS',
  'tipo_intervento': 'Tipo di intervento',
  'oggetto_rup': 'Oggetto completo',
  'cup': 'CUP',
  'motivazione': 'Motivazione',
  'finanziamento': 'Finanziamento',
  'opzione': 'Opzioni previste',
  'data_completamento': 'Data per eseguire le prestazioni',
  'data_opzione': 'Scadenza con le opzioni (durata totale)',
  'importo_opzioni': 'Importo delle opzioni',
  'sicurezza': 'Sicurezza',
  'importo_base': 'Importo a base d\'asta',
  'oneri_sicurezza': 'Oneri della sicurezza',
  'sconto': 'Sconto proposto',
  'manodopera': 'Costo della manodopera',
  'iva_percentuale': 'IVA',
  'valore_complessivo': 'Valore complessivo (soglia)',
  'piu_preventivi': 'Più preventivi',
  'numero_preventivi': 'Numero dei preventivi',
  'struttura_id': 'Unità operativa',
  'operatore_nome': 'Operatore economico',
  'operatore_piva': 'Partita IVA',
  'operatore_cf': 'Codice fiscale',
  'dichiara_esperienze': 'Dichiarazione sulle esperienze',
  'dichiara_congruita': 'Dichiarazione di congruità',
  'allegati': 'Preventivo allegato',
  'oggetto_esteso': 'Oggetto completo (titolo)',
  'cpv': 'CPV',
  'cpv_rup': 'CPV proposto',
  'oggetto_compatto': 'Oggetto compatto (cartella)',
  'ccnl': 'CCNL',
};

/// Gli errori di una risposta 422 (campo → messaggio).
Map<String, String> erroriDa(Object? corpo) {
  if (corpo is Map && corpo['errori'] is Map) {
    return {for (final e in (corpo['errori'] as Map).entries) '${e.key}': '${e.value}'};
  }
  return const {};
}

/// Euro all'italiana: «12.345,67 €»; «—» se vuoto.
String euro(Object? v) {
  final n = v is num ? v : num.tryParse('${v ?? ''}');
  if (n == null) return '—';
  final parti = n.toStringAsFixed(2).split('.');
  final intero = parti[0].replaceAllMapped(RegExp(r'\B(?=(\d{3})+(?!\d))'), (_) => '.');
  return '$intero,${parti[1]} €';
}

/// Le voci di un elenco chiuso: quelle di GET /riferimenti se ci sono (stringhe o
/// {valore|codice|id, etichetta|nome}), altrimenti [predefinite].
List<(String, String)> scelteRiferimento(Map<String, dynamic> rif, String chiave, Map<String, String> predefinite) {
  final dati = rif[chiave];
  if (dati is List && dati.isNotEmpty) {
    return [
      for (final v in dati)
        if (v is Map)
          (
            '${v['valore'] ?? v['codice'] ?? v['id']}',
            '${v['etichetta'] ?? v['nome'] ?? predefinite['${v['valore'] ?? v['codice'] ?? v['id']}'] ?? v['valore'] ?? v['codice']}',
          )
        else
          ('$v', predefinite['$v'] ?? '$v'),
    ];
  }
  if (dati is Map && dati.isNotEmpty) return [for (final e in dati.entries) ('${e.key}', '${e.value}')];
  return [for (final e in predefinite.entries) (e.key, e.value)];
}

final _formatoCup = RegExp(r'^[A-Z][0-9]{2}[A-Z][0-9]{11}$');

/// Il CUP ha la forma giusta (una lettera, due cifre, una lettera, undici cifre).
bool cupValido(String cup) => _formatoCup.hasMatch(cup.trim().toUpperCase());

/// Parole che non entrano nell'oggetto compatto (le stesse di common/contratti/proposte.py).
const _paroleVuote = {
  ...['a', 'ad', 'al', 'allo', 'alla', 'ai', 'agli', 'alle', 'all', 'c', 'con', 'col', 'coi', 'd', 'da', 'dal'],
  ...['dallo', 'dalla', 'dai', 'dagli', 'dalle', 'dall', 'de', 'dei', 'del', 'dello', 'della', 'degli', 'delle'],
  ...['dell', 'di', 'e', 'ed', 'fra', 'gli', 'i', 'il', 'in', 'l', 'la', 'le', 'lo', 'nel', 'nello', 'nella'],
  ...['nei', 'negli', 'nelle', 'nell', 'o', 'od', 'per', 'presso', 'su', 'sul', 'sullo', 'sulla', 'sui', 'sugli'],
  ...['sulle', 'sull', 'tra', 'un', 'una', 'uno', 'ovvero', 'relativo', 'relativa', 'relativi', 'relative'],
};

const _senzaAccenti = {
  'à': 'a',
  'á': 'a',
  'â': 'a',
  'ä': 'a',
  'è': 'e',
  'é': 'e',
  'ê': 'e',
  'ë': 'e',
  'ì': 'i',
  'í': 'i',
  'î': 'i',
  'ï': 'i',
  'ò': 'o',
  'ó': 'o',
  'ô': 'o',
  'ö': 'o',
  'ù': 'u',
  'ú': 'u',
  'û': 'u',
  'ü': 'u',
  'ç': 'c',
  'ñ': 'n',
  'À': 'A',
  'È': 'E',
  'É': 'E',
  'Ì': 'I',
  'Ò': 'O',
  'Ù': 'U',
};

/// Oggetto compatto generato dall'oggetto esteso, come fa AURA (proponi_oggetto_compatto di
/// common/contratti/proposte.py): parole significative senza accenti, attaccate con l'iniziale
/// maiuscola (CamelCase), sigle fino a 4 lettere maiuscole intere, al massimo 25 caratteri.
String proponiCompatto(String testo) {
  final pulito = testo.split('').map((c) => _senzaAccenti[c] ?? c).join();
  final b = StringBuffer();
  for (final p in RegExp(r'[A-Za-z0-9]+').allMatches(pulito).map((m) => m[0]!)) {
    if (_paroleVuote.contains(p.toLowerCase())) continue;
    final sigla = p == p.toUpperCase() && p.length <= 4;
    final pezzo = sigla ? p : p[0].toUpperCase() + p.substring(1).toLowerCase();
    if (b.length + pezzo.length > 25) {
      if (b.isEmpty) return pezzo.substring(0, 25);
      break;
    }
    b.write(pezzo);
  }
  return b.toString();
}

/// Numero scritto all'italiana («12.500,50») o con il punto decimale («12500.50»); null se vuoto,
/// [double.nan] se non è un numero.
double? numeroDaTesto(String testo) {
  var t = testo.replaceAll(RegExp(r'[\s€]'), '');
  if (t.isEmpty) return null;
  if (t.contains(',')) t = t.replaceAll('.', '').replaceAll(',', '.');
  if (RegExp(r'^\d{1,3}(\.\d{3})+$').hasMatch(t)) t = t.replaceAll('.', ''); // «100.000»
  return double.tryParse(t) ?? double.nan;
}

/// Un numero dell'API come si scrive nel campo («12500,5» → «12500,50»).
String testoDaNumero(Object? v) {
  if (v == null || v == '') return '';
  final n = v is num ? v : num.tryParse('$v');
  if (n == null) return '$v';
  if (n == n.roundToDouble()) return n.toInt().toString();
  return n.toStringAsFixed(2).replaceAll('.', ',');
}

