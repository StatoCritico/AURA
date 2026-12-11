import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../comuni.dart';
import '../permessi.dart';
import 'contratti_api.dart';

/// Proposte di contratto dei RUP (contratto comune del 10/12/2026, SPEC_proposte_contratti.md):
/// il RUP compila un **modulo RUP** (uno per ogni contratto da avviare), lo salva quando vuole e
/// con «Crea» lo invia all'ufficio amministrativo, che lo prende in carico
/// ([PresaInCaricoPage], presa_in_carico.dart) e ne fa il contratto, con la cartella e le
/// dichiarazioni di conflitto di interessi di RUP e DEC/DL. Decisioni dell'11/12: il modulo lo scrive
/// solo chi è già RUP, per sé stesso; il RUP scrive l'oggetto con parole sue (`oggetto_rup`), l'ufficio
/// amministrativo conferma o corregge solo l'oggetto esteso e l'oggetto compatto lo genera AURA; niente
/// sedi. Qui: gli elenchi chiusi, le etichette dei campi, l'[EditorProposta] (usato anche dalla presa in
/// carico) e la scheda «Proposte RUP» ([ProposteRupPage]).

// --- Elenchi chiusi (stesse etichette di common/contratti/proposte.py; se GET /riferimenti li manda, valgono quelli) ---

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

const etichetteFinanziamenti = {
  'aziendale': 'Bilancio aziendale',
  'pnrr': 'PNRR',
  'pnc': 'PNC (Piano nazionale complementare)',
  'stato_regione': 'Stato o Regione',
  'por_fesr': 'POR FESR',
  'art20': 'Art. 20 L. 67/1988 (edilizia sanitaria)',
  'donazione': 'Donazione',
  'mutuo': 'Mutuo',
  'misto': 'Misto',
  'altro': 'Altro',
};

/// Categorie ammesse per accordi quadro e contratti applicativi (decisione dell'utente del 10/12).
const categorieAccordoQuadro = {'L', 'S'};

/// Finanziamenti che vogliono il CUP.
const finanziamentiConCup = {'pnrr', 'pnc', 'stato_regione', 'por_fesr', 'art20', 'misto'};

const etichetteAmbiti = {
  'RA': 'RA – Ravenna',
  'FC': 'FC – Forlì-Cesena',
  'RN': 'RN – Rimini',
  'RA FC RN': 'Più ambiti (Ravenna, Forlì-Cesena, Rimini)',
  'SSD': 'SSD – Servizi sanitari di supporto e direzione',
};

const etichetteStatiProposta = {
  'bozza': 'Bozza',
  'inviata': 'Inviata',
  'presa_in_carico': 'Presa in carico',
  'respinta': 'Respinta',
  'creata': 'Contratto creato',
};

/// Il messaggio per chi non è nella tabella dei RUP (se l'API non lo manda).
const messaggioNonRup = 'Il tuo utente non è registrato come RUP: chiedi all\'ufficio amministrativo di aggiungerti';

/// Stati in cui il RUP può ancora modificare il modulo.
const statiModificabili = {'bozza', 'respinta'};

/// Nomi dei campi in linguaggio semplice: per le etichette e per il popup «Mancano alcuni dati».
const etichetteCampiProposta = {
  'oggetto_rup': 'Descrizione del contratto (scritta dal RUP)',
  'oggetto_esteso': 'Oggetto esteso (lo conferma l\'ufficio amministrativo)',
  'oggetto_compatto': 'Oggetto compatto (nome della cartella, generato da AURA)',
  'motivazione': 'Esigenza: perché serve il contratto',
  'categoria': 'Categoria',
  'tipo_contratto_id': 'Tipo di contratto',
  'padre_id': 'Accordo quadro di riferimento',
  'procedura': 'Procedura di scelta del contraente',
  'importo_stimato': 'Importo stimato (€)',
  'importo_opzioni': 'Importo delle opzioni (€)',
  'finanziamento': 'Finanziamento',
  'finanziamento_dettaglio': 'Dettaglio del finanziamento',
  'cup': 'CUP',
  'cui': 'CUI (programmazione)',
  'ambito': 'Ambito territoriale',
  'dec_nome': 'DEC o DL: nome e cognome',
  'dec_email': 'DEC o DL: e-mail',
  'durata_giorni': 'Durata (giorni)',
  'data_avvio_prevista': 'Avvio previsto',
  'operatore_proposto': 'Operatore economico proposto',
  'note_rup': 'Note del RUP',
};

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

/// Codice del contratto nato dal modulo, comunque l'API lo mandi.
String? codiceContrattoDi(Map<String, dynamic> p) {
  final c = p['contratto'];
  final codice = c is Map ? c['codice'] : (p['contratto_codice'] ?? p['codice_contratto']);
  return codice == null || '$codice'.isEmpty ? null : '$codice';
}

/// Etichetta colorata dello stato di un modulo.
class StatoPropostaChip extends StatelessWidget {
  const StatoPropostaChip(this.stato, {super.key});

  final String? stato;

  @override
  Widget build(BuildContext context) {
    final colore = switch (stato) {
      'bozza' => Colors.blueGrey,
      'inviata' => Colors.blue.shade700,
      'presa_in_carico' => Colors.indigo,
      'respinta' => Theme.of(context).colorScheme.error,
      'creata' => Colors.green.shade700,
      _ => Colors.grey,
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: BoxDecoration(
        color: colore.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: colore.withValues(alpha: 0.6)),
      ),
      child: Text(
        etichetteStatiProposta[stato] ?? stato ?? '—',
        style: TextStyle(color: colore, fontSize: 12, fontWeight: FontWeight.w600),
      ),
    );
  }
}

/// Il popup «Mancano alcuni dati» con l'elenco dei campi da sistemare.
Future<void> mostraCampiDaSistemare(BuildContext context, Map<String, String> errori) => showDialog<void>(
  context: context,
  builder: (c) => AlertDialog(
    icon: Icon(Icons.error_outline, color: Theme.of(c).colorScheme.error),
    title: const Text('Mancano alcuni dati'),
    content: SizedBox(
      width: 520,
      child: SingleChildScrollView(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            const Text('Per inviare il modulo sistema questi campi (nel modulo sono segnati in rosso):'),
            const SizedBox(height: 8),
            for (final e in errori.entries)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text('• ${etichetteCampiProposta[e.key] ?? e.key}: ${e.value}'),
              ),
          ],
        ),
      ),
    ),
    actions: [FilledButton(onPressed: () => Navigator.pop(c), child: const Text('Ho capito'))],
  ),
);

// --- Editor del modulo ---

/// Il modulo RUP diviso in sezioni: Oggetto, Esigenza, Classificazione, Importi, Finanziamento,
/// Luogo (ambito), DEC, Tempi, Note. Si modificano solo i campi in [modificabili]; [errori] (campo →
/// messaggio) fa i campi rossi con il messaggio sotto. I valori si leggono con
/// [EditorPropostaState.valori] (tramite una GlobalKey). Con [amministrativo] (presa in carico) la
/// sezione Oggetto ha anche l'oggetto esteso, precompilato con quello del RUP, e l'anteprima
/// dell'oggetto compatto generato mentre si scrive.
class EditorProposta extends StatefulWidget {
  const EditorProposta({
    super.key,
    required this.api,
    required this.proposta,
    required this.riferimenti,
    this.modificabili = const {},
    this.errori = const {},
    this.onCampoCambiato,
    this.amministrativo = false,
  });

  final ContrattiApi api;
  final Map<String, dynamic> proposta;
  final Map<String, dynamic> riferimenti;
  final Set<String> modificabili;
  final Map<String, String> errori;

  /// Un campo è cambiato (chi chiama toglie il suo errore).
  final ValueChanged<String>? onCampoCambiato;

  /// Presa in carico: oggetto esteso (precompilato con l'oggetto del RUP) e anteprima del compatto.
  final bool amministrativo;

  /// Campi di testo (anche numeri) del modulo.
  static const campiTesto = [
    'oggetto_rup',
    'oggetto_esteso',
    'motivazione',
    'importo_stimato',
    'importo_opzioni',
    'finanziamento_dettaglio',
    'cui',
    'dec_nome',
    'dec_email',
    'durata_giorni',
    'operatore_proposto',
    'note_rup',
  ];

  static const campiScelta = ['categoria', 'tipo_contratto_id', 'padre_id', 'procedura', 'finanziamento', 'ambito'];

  /// Tutti i campi che il RUP compila (non gli oggetti esteso e compatto, decisione dell'11/12).
  static const campiRup = {
    'oggetto_rup',
    'motivazione',
    'categoria',
    'tipo_contratto_id',
    'padre_id',
    'procedura',
    'importo_stimato',
    'importo_opzioni',
    'finanziamento',
    'finanziamento_dettaglio',
    'cup',
    'cui',
    'ambito',
    'dec_nome',
    'dec_email',
    'durata_giorni',
    'data_avvio_prevista',
    'operatore_proposto',
    'note_rup',
  };

  @override
  State<EditorProposta> createState() => EditorPropostaState();
}

class EditorPropostaState extends State<EditorProposta> {
  final _testi = <String, TextEditingController>{};
  final _scelte = <String, Object?>{};
  String? _dataAvvio;

  /// I CUP del modulo (0..n, decisione dell'utente del 10/12): il primo è il principale.
  List<String> _cup = const [];
  final _nuovoCup = TextEditingController();
  Future<List<Map<String, dynamic>>>? _accordi;

  static const _numerici = {'importo_stimato', 'importo_opzioni'};

  @override
  void initState() {
    super.initState();
    _leggi(widget.proposta);
  }

  void _leggi(Map<String, dynamic> p) {
    for (final c in EditorProposta.campiTesto) {
      final v = p[c];
      final testo = _numerici.contains(c) ? testoDaNumero(v) : (v == null ? '' : '$v');
      (_testi[c] ??= TextEditingController()).text = testo;
    }
    // l'oggetto esteso parte da quello del RUP finché l'ufficio non l'ha confermato
    _testi['oggetto_esteso']!.text = '${p['oggetto_esteso'] ?? p['oggetto_esteso_proposto'] ?? p['oggetto_rup'] ?? ''}';
    for (final c in EditorProposta.campiScelta) {
      _scelte[c] = p[c];
    }
    _dataAvvio = p['data_avvio_prevista'] as String?;
    final cup = p['cup'];
    _cup = [
      if (cup is List)
        for (final c in cup)
          if ('$c'.trim().isNotEmpty) '$c'.trim().toUpperCase(),
      if (cup is String && cup.trim().isNotEmpty) cup.trim().toUpperCase(),
    ];
  }

  /// L'oggetto esteso scritto nel campo (presa in carico).
  String get oggettoEsteso => _testi['oggetto_esteso']!.text.trim();

  /// L'oggetto esteso nel campo è diverso da quello confermato (o non è mai stato confermato).
  bool get oggettoDaConfermare =>
      widget.proposta['oggetto_confermato'] != true ||
      oggettoEsteso != '${widget.proposta['oggetto_esteso'] ?? ''}'.trim();

  @override
  void didUpdateWidget(EditorProposta oldWidget) {
    super.didUpdateWidget(oldWidget);
    // un altro modulo (o lo stesso cambiato di stato): si rileggono i valori
    if (oldWidget.proposta['id'] != widget.proposta['id'] ||
        oldWidget.proposta['stato'] != widget.proposta['stato'] ||
        oldWidget.proposta['oggetto_confermato_il'] != widget.proposta['oggetto_confermato_il']) {
      _leggi(widget.proposta);
    }
  }

  @override
  void dispose() {
    for (final c in _testi.values) {
      c.dispose();
    }
    _nuovoCup.dispose();
    super.dispose();
  }

  bool _m(String campo) => widget.modificabili.contains(campo);

  void _cambiato(String campo) => widget.onCampoCambiato?.call(campo);

  /// Errori di tipo trovati prima di salvare (importi e durata non numerici).
  Map<String, String> controllaTipi() {
    final errori = <String, String>{};
    for (final c in _numerici) {
      if (_m(c) && (numeroDaTesto(_testi[c]!.text)?.isNaN ?? false)) {
        errori[c] = 'Scrivi un numero, per esempio 12.500,00';
      }
    }
    final durata = _testi['durata_giorni']!.text.trim();
    if (_m('durata_giorni') && durata.isNotEmpty && int.tryParse(durata) == null) {
      errori['durata_giorni'] = 'Scrivi un numero intero di giorni';
    }
    return errori;
  }

  /// I valori dei campi modificabili (o dei soli [campi]) come li vuole l'API.
  Map<String, dynamic> valori([Iterable<String>? campi]) {
    final scelti = (campi ?? widget.modificabili).toSet();
    final v = <String, dynamic>{};
    for (final c in EditorProposta.campiTesto) {
      if (!scelti.contains(c)) continue;
      final t = _testi[c]!.text.trim();
      if (_numerici.contains(c)) {
        final n = numeroDaTesto(t);
        v[c] = n == null || n.isNaN ? null : n;
      } else if (c == 'durata_giorni') {
        v[c] = int.tryParse(t);
      } else if (c == 'cui') {
        v[c] = t.isEmpty ? null : t.toUpperCase();
      } else {
        v[c] = t.isEmpty ? null : t;
      }
    }
    for (final c in EditorProposta.campiScelta) {
      if (scelti.contains(c)) v[c] = _scelte[c];
    }
    if (scelti.contains('data_avvio_prevista')) v['data_avvio_prevista'] = _dataAvvio;
    if (scelti.contains('cup')) v['cup'] = _cup;
    return v;
  }

  InputDecoration _decorazione(String campo, {String? aiuto, String? suggerimento, Widget? suffisso}) =>
      InputDecoration(
        labelText: etichetteCampiProposta[campo] ?? campo,
        helperText: aiuto,
        helperMaxLines: 3,
        hintText: suggerimento,
        errorText: widget.errori[campo],
        errorMaxLines: 3,
        isDense: true,
        suffixIcon: suffisso,
      );

  Widget _testo(
    String campo, {
    double larghezza = 320,
    int righe = 1,
    String? aiuto,
    String? suggerimento,
    TextInputType? tastiera,
    List<TextInputFormatter>? formati,
    int? massimo,
    Widget? suffisso,
  }) => SizedBox(
    width: larghezza,
    child: TextField(
      key: ValueKey('campo-$campo'),
      controller: _testi[campo],
      readOnly: !_m(campo),
      minLines: righe > 1 ? 2 : 1,
      maxLines: righe,
      maxLength: massimo,
      keyboardType: tastiera,
      inputFormatters: formati,
      decoration: _decorazione(campo, aiuto: aiuto, suggerimento: suggerimento, suffisso: suffisso),
      onChanged: (_) {
        _cambiato(campo);
        if (campo == 'oggetto_esteso') setState(() {}); // anteprima del compatto
      },
    ),
  );

  Widget _scelta(String campo, List<(Object?, String)> voci, {double larghezza = 320, String? aiuto}) {
    final valore = _scelte[campo];
    final presente = valore == null || voci.any((v) => v.$1 == valore);
    return SizedBox(
      width: larghezza,
      child: DropdownButtonFormField<Object?>(
        key: ValueKey('campo-$campo-${widget.proposta['id']}-${widget.proposta['stato']}-${_m(campo)}'),
        initialValue: presente ? valore : null,
        isExpanded: true,
        decoration: _decorazione(campo, aiuto: presente ? aiuto : 'Valore attuale: $valore'),
        items: [
          const DropdownMenuItem<Object?>(value: null, child: Text('—')),
          for (final (v, e) in voci)
            DropdownMenuItem<Object?>(
              value: v,
              child: Text(e, overflow: TextOverflow.ellipsis),
            ),
        ],
        onChanged: _m(campo)
            ? (v) {
                setState(() => _scelte[campo] = v);
                _cambiato(campo);
                if (campo == 'finanziamento') _cambiato('cup');
                if (campo == 'procedura') _cambiato('padre_id');
                if (campo == 'procedura' || campo == 'tipo_contratto_id') _cambiato('categoria');
              }
            : null,
      ),
    );
  }

  Widget _sezione(String titolo, List<Widget> campi, {String? nota}) => Sezione(
    titolo: titolo,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (nota != null) ...[Text(nota, style: Theme.of(context).textTheme.bodySmall), const SizedBox(height: 8)],
        Wrap(spacing: 16, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.start, children: campi),
      ],
    ),
  );

  /// Le categorie ammesse per accordi quadro e applicativi (da GET /riferimenti, altrimenti L e S).
  Set<Object?> get _categorieAq {
    final r = widget.riferimenti['categorie_accordo_quadro'];
    return r is List && r.isNotEmpty ? r.toSet() : categorieAccordoQuadro;
  }

  /// Il finanziamento vuole il CUP (`cup_obbligatorio` di GET /riferimenti, altrimenti [finanziamentiConCup]).
  bool _cupObbligatorio(String finanziamento) {
    for (final f in (widget.riferimenti['finanziamenti'] as List? ?? const [])) {
      if (f is Map && (f['codice'] ?? f['valore']) == finanziamento && f['cup_obbligatorio'] != null) {
        return f['cup_obbligatorio'] == true;
      }
    }
    return finanziamentiConCup.contains(finanziamento);
  }

  /// Accordo quadro o contratto applicativo (dalla procedura o dal tipo): categoria solo L o S.
  bool get _famigliaAccordo {
    if (_scelte['procedura'] == 'contratto_applicativo' || _scelte['procedura'] == 'accordo_quadro') return true;
    for (final t in (widget.riferimenti['tipi'] as List? ?? const []).cast<Map<String, dynamic>>()) {
      if (t['id'] == _scelte['tipo_contratto_id']) {
        return t['macro'] == 'accordo_quadro' || t['macro'] == 'contratto_applicativo';
      }
    }
    return false;
  }

  List<(Object?, String)> get _categorie => [
    for (final c in (widget.riferimenti['categorie'] as List? ?? const []).cast<Map<String, dynamic>>())
      if (!_famigliaAccordo || _categorieAq.contains(c['codice']))
        (c['codice'] as Object?, '${c['codice']} – ${c['nome']}'),
  ];

  List<(Object?, String)> get _tipi => [
    for (final t in (widget.riferimenti['tipi'] as List? ?? const []).cast<Map<String, dynamic>>())
      (t['id'] as Object?, '${t['sigla']} – ${t['denominazione']}'),
  ];

  Widget _accordoQuadro() {
    _accordi ??= widget.api.contratti({'macro': 'accordo_quadro'})..ignore();
    return FutureBuilder<List<Map<String, dynamic>>>(
      future: _accordi,
      builder: (context, snap) => _scelta(
        'padre_id',
        [
          for (final a in snap.data ?? const <Map<String, dynamic>>[])
            (a['id'] as Object?, [a['codice'], a['titolo']].whereType<String>().join(' – ')),
        ],
        larghezza: 480,
        aiuto: snap.hasError
            ? 'Accordi quadro non letti: ${snap.error}'
            : 'Il contratto applicativo nasce da questo accordo quadro',
      ),
    );
  }

  void _aggiungiCup() {
    final c = _nuovoCup.text.trim().toUpperCase();
    if (!cupValido(c) || _cup.contains(c)) return;
    setState(() {
      _cup = [..._cup, c];
      _nuovoCup.clear();
    });
    _cambiato('cup');
  }

  /// CUP a più valori (chip): il primo è il principale; un clic su un altro lo fa principale.
  Widget _campoCup(bool obbligatorio) {
    final nuovo = _nuovoCup.text.trim().toUpperCase();
    return SizedBox(
      width: 660,
      child: InputDecorator(
        decoration: InputDecoration(
          labelText: 'CUP (il primo è il principale)',
          helperText: obbligatorio ? 'Almeno uno: obbligatorio con questo finanziamento' : 'Se c\'è',
          errorText: widget.errori['cup'],
          errorMaxLines: 3,
          isDense: true,
          border: const OutlineInputBorder(),
        ),
        child: Wrap(
          spacing: 6,
          runSpacing: 4,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            if (_cup.isEmpty && !_m('cup')) const Text('Nessun CUP'),
            for (final (i, c) in _cup.indexed)
              InputChip(
                key: ValueKey('cup-$c'),
                avatar: Icon(i == 0 ? Icons.star : Icons.star_outline, size: 18),
                label: Text(c),
                tooltip: i == 0 ? 'CUP principale' : (_m('cup') ? 'Clic: diventa il principale' : null),
                onPressed: _m('cup') && i > 0
                    ? () {
                        setState(() => _cup = [c, ..._cup.where((x) => x != c)]);
                        _cambiato('cup');
                      }
                    : null,
                onDeleted: _m('cup')
                    ? () {
                        setState(() => _cup = [..._cup]..remove(c));
                        _cambiato('cup');
                      }
                    : null,
              ),
            if (_m('cup'))
              SizedBox(
                width: 230,
                child: TextField(
                  key: const ValueKey('campo-cup'),
                  controller: _nuovoCup,
                  maxLength: 15,
                  inputFormatters: [
                    FilteringTextInputFormatter.allow(RegExp('[A-Za-z0-9]')),
                    TextInputFormatter.withFunction((_, n) => n.copyWith(text: n.text.toUpperCase())),
                  ],
                  decoration: InputDecoration(
                    hintText: 'Aggiungi un CUP',
                    isDense: true,
                    counterText: '',
                    errorText: nuovo.isNotEmpty && nuovo.length == 15 && !cupValido(nuovo) ? 'Forma non valida' : null,
                    suffixIcon: IconButton(
                      tooltip: 'Aggiungi il CUP',
                      icon: const Icon(Icons.add),
                      onPressed: cupValido(nuovo) ? _aggiungiCup : null,
                    ),
                  ),
                  onChanged: (_) => setState(() {}),
                  onSubmitted: (_) => _aggiungiCup(),
                ),
              ),
          ],
        ),
      ),
    );
  }

  /// Un valore in sola lettura con l'etichetta del campo.
  Widget _sola(String campo, String valore) => SizedBox(
    width: 660,
    child: InputDecorator(
      decoration: InputDecoration(labelText: etichetteCampiProposta[campo] ?? campo, isDense: true),
      child: SelectableText(valore.isEmpty ? '—' : valore),
    ),
  );

  /// Anteprima dell'oggetto compatto generato dall'oggetto esteso (nome della cartella), aggiornata
  /// mentre si scrive; non si modifica.
  Widget _anteprimaCompatto(String compatto) => SizedBox(
    width: 660,
    child: InputDecorator(
      decoration: InputDecoration(
        labelText: etichetteCampiProposta['oggetto_compatto'],
        helperText: 'Al massimo 25 caratteri: parole dell\'oggetto esteso attaccate con l\'iniziale maiuscola.',
        isDense: true,
      ),
      child: Text(
        compatto.isEmpty ? '—' : compatto,
        key: const ValueKey('anteprima-compatto'),
        style: const TextStyle(fontFamily: 'monospace', fontWeight: FontWeight.w600),
      ),
    ),
  );

  Widget _campoData() => SizedBox(
    width: 220,
    child: InkWell(
      onTap: _m('data_avvio_prevista')
          ? () async {
              final d = await scegliData(context, daIso(_dataAvvio));
              if (d == null) return;
              setState(() => _dataAvvio = isoData(d));
              _cambiato('data_avvio_prevista');
            }
          : null,
      child: InputDecorator(
        decoration: _decorazione(
          'data_avvio_prevista',
          suffisso: _m('data_avvio_prevista') && _dataAvvio != null
              ? IconButton(
                  tooltip: 'Togli la data',
                  icon: const Icon(Icons.clear, size: 18),
                  onPressed: () {
                    setState(() => _dataAvvio = null);
                    _cambiato('data_avvio_prevista');
                  },
                )
              : const Icon(Icons.event_outlined),
        ),
        child: Text(_dataAvvio == null ? '—' : formatData(_dataAvvio)),
      ),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final rif = widget.riferimenti;
    final finanziamento = '${_scelte['finanziamento'] ?? ''}';
    final applicativo = _scelte['procedura'] == 'contratto_applicativo';
    final esteso = '${widget.proposta['oggetto_esteso'] ?? ''}';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _sezione('Oggetto', [
          _testo(
            'oggetto_rup',
            larghezza: 660,
            righe: 4,
            aiuto: 'Con parole tue: che cosa serve, dove, per quanto. Almeno 20 caratteri.',
          ),
          if (widget.amministrativo) ...[
            _testo(
              'oggetto_esteso',
              larghezza: 660,
              righe: 3,
              aiuto: widget.proposta['oggetto_confermato'] == true
                  ? 'Confermato il ${formatData(widget.proposta['oggetto_confermato_il'])}. Se lo cambi, confermalo di nuovo.'
                  : 'Parte dall\'oggetto del RUP: correggilo se serve e premi «Conferma oggetto» (obbligatorio prima di '
                        'creare il contratto).',
            ),
            _anteprimaCompatto(proponiCompatto(_testi['oggetto_esteso']!.text)),
          ] else if (esteso.isNotEmpty) ...[
            _sola('oggetto_esteso', esteso),
            _sola('oggetto_compatto', '${widget.proposta['oggetto_compatto'] ?? proponiCompatto(esteso)}'),
          ],
        ]),
        _sezione('Esigenza', [
          _testo(
            'motivazione',
            larghezza: 660,
            righe: 4,
            aiuto: 'Perché serve il contratto e che cosa succede se non si fa.',
          ),
        ]),
        _sezione('Classificazione', [
          _scelta(
            'categoria',
            _categorie,
            larghezza: 260,
            aiuto: _famigliaAccordo ? 'Accordi quadro e contratti applicativi: solo L (lavori) o S (servizi)' : null,
          ),
          _scelta('tipo_contratto_id', _tipi, larghezza: 300),
          _scelta('procedura', scelteRiferimento(rif, 'procedure', etichetteProcedure), larghezza: 340),
          if (applicativo || _scelte['padre_id'] != null) _accordoQuadro(),
          if (widget.proposta['anno'] != null)
            Padding(padding: const EdgeInsets.only(top: 12), child: Text('Anno: ${widget.proposta['anno']}')),
        ]),
        _sezione('Importi', [
          _testo(
            'importo_stimato',
            larghezza: 220,
            tastiera: const TextInputType.numberWithOptions(decimal: true),
            aiuto: 'IVA esclusa, per esempio 12.500,00',
          ),
          _testo(
            'importo_opzioni',
            larghezza: 220,
            tastiera: const TextInputType.numberWithOptions(decimal: true),
            aiuto: 'Rinnovi, proroghe, quinto d\'obbligo',
          ),
        ]),
        _sezione('Finanziamento', [
          _scelta('finanziamento', scelteRiferimento(rif, 'finanziamenti', etichetteFinanziamenti), larghezza: 260),
          _testo('finanziamento_dettaglio', larghezza: 380, aiuto: 'Per esempio la misura del PNRR o il conto'),
          _campoCup(_cupObbligatorio(finanziamento)),
          _testo('cui', larghezza: 260, aiuto: 'Codice della programmazione, se c\'è'),
        ]),
        _sezione('Luogo', [_scelta('ambito', scelteRiferimento(rif, 'ambiti', etichetteAmbiti), larghezza: 260)]),
        _sezione('DEC o direttore dei lavori', [
          _testo('dec_nome', larghezza: 320),
          _testo('dec_email', larghezza: 320, tastiera: TextInputType.emailAddress),
        ]),
        _sezione('Tempi', [
          _testo(
            'durata_giorni',
            larghezza: 180,
            tastiera: TextInputType.number,
            formati: [FilteringTextInputFormatter.digitsOnly],
          ),
          _campoData(),
        ]),
        _sezione('Note', [
          _testo(
            'operatore_proposto',
            larghezza: 420,
            aiuto: 'Se c\'è già un operatore economico da invitare o a cui affidare',
          ),
          _testo('note_rup', larghezza: 660, righe: 4),
        ]),
      ],
    );
  }
}

// --- Scheda «Proposte RUP» ---

/// Scheda «Proposte RUP» di Contratti: i moduli del RUP collegato (stato, oggetto, data) e
/// «Nuovo modulo»; a destra il modulo scelto. In bozza e respinta si modifica: «Salva» sempre,
/// «Crea» controlla i campi e invia all'ufficio amministrativo (popup con i campi da sistemare,
/// segnati in rosso). Inviata, presa in carico e creata: sola lettura, con il codice del
/// contratto e la cartella quando ci sono. Chi non è nella tabella dei RUP vede il messaggio
/// dell'API al posto di «Nuovo modulo» (decisione dell'11/12).
class ProposteRupPage extends StatefulWidget {
  const ProposteRupPage({super.key, this.solaLettura = false});

  final bool solaLettura;

  @override
  State<ProposteRupPage> createState() => _ProposteRupPageState();
}

class _ProposteRupPageState extends State<ProposteRupPage> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  late Future<Map<String, dynamic>> _riferimenti = _api.riferimenti()..ignore();
  late Future<Map<String, dynamic>> _elenco = _api.elencoProposte()..ignore();
  Map<String, dynamic>? _proposta;
  Map<String, String> _errori = const {};
  bool _lavoro = false;
  final _editor = GlobalKey<EditorPropostaState>();

  void _ricaricaElenco() => setState(() {
    _elenco = _api.elencoProposte()..ignore();
  });

  bool get _modificabile => !widget.solaLettura && _proposta != null && statiModificabili.contains(_proposta!['stato']);

  Future<void> _apri(String id) async {
    setState(() => _lavoro = true);
    try {
      final p = await _api.proposta(id);
      if (mounted) {
        setState(() {
          _proposta = p;
          _errori = const {};
        });
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _nuovo() async {
    setState(() => _lavoro = true);
    try {
      final p = await _api.nuovaProposta();
      if (!mounted) return;
      setState(() {
        _proposta = p;
        _errori = const {};
      });
      _ricaricaElenco();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  /// Salva il modulo; false se i tipi non vanno o l'API rifiuta.
  Future<bool> _salvaModulo() async {
    final editor = _editor.currentState;
    final p = _proposta;
    if (editor == null || p == null) return false;
    final tipi = editor.controllaTipi();
    if (tipi.isNotEmpty) {
      setState(() {
        _errori = tipi;
        _lavoro = false; // niente attesa animata sotto il popup
      });
      await mostraCampiDaSistemare(context, tipi);
      return false;
    }
    final nuovo = await _api.salvaProposta('${p['id']}', editor.valori());
    if (mounted) setState(() => _proposta = {...p, ...nuovo});
    return true;
  }

  Future<void> _salva() async {
    setState(() => _lavoro = true);
    try {
      if (await _salvaModulo() && mounted) {
        final mancano = (_proposta?['errori'] as Map? ?? const {}).length;
        mostraMessaggio(
          context,
          mancano == 0
              ? 'Modulo salvato: è pronto per «Crea»'
              : 'Modulo salvato (per inviarlo mancano ancora $mancano dati)',
        );
        _ricaricaElenco();
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _crea() async {
    setState(() => _lavoro = true);
    try {
      if (!await _salvaModulo()) return;
      final inviata = await _api.inviaProposta('${_proposta!['id']}');
      if (!mounted) return;
      setState(() {
        _proposta = {..._proposta!, ...inviata};
        _errori = const {};
        _lavoro = false;
      });
      _ricaricaElenco();
      await showDialog<void>(
        context: context,
        builder: (c) => AlertDialog(
          icon: const Icon(Icons.check_circle_outline, color: Colors.green),
          title: const Text('Proposta inviata all\'ufficio amministrativo'),
          content: const Text(
            'L\'ufficio amministrativo riceve un avviso per e-mail e prende in carico il modulo. Da ora il modulo è '
            'in sola lettura; se l\'ufficio lo respinge, torna modificabile con il motivo.',
          ),
          actions: [FilledButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
        ),
      );
    } catch (e) {
      if (!mounted) return;
      final errori = erroriProposta(e);
      if (errori.isEmpty) {
        mostraErrore(context, e);
      } else {
        setState(() {
          _errori = errori;
          _lavoro = false;
        });
        await mostraCampiDaSistemare(context, errori);
      }
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _elimina() async {
    final p = _proposta;
    if (p == null) return;
    if (!await conferma(context, 'Eliminare il modulo?', 'Il modulo in bozza sarà eliminato.')) return;
    try {
      await _api.eliminaProposta('${p['id']}');
      if (!mounted) return;
      setState(() => _proposta = null);
      _ricaricaElenco();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Widget _elencoModuli(ThemeData tema) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Padding(
        padding: const EdgeInsets.all(12),
        child: Row(
          children: [
            Expanded(child: Text('I miei moduli RUP', style: tema.textTheme.titleMedium)),
            FutureBuilder<Map<String, dynamic>>(
              future: _elenco,
              builder: (context, snap) => snap.data?['sono_rup'] == false
                  ? const SizedBox.shrink()
                  : TestoGuida(
                      titolo: 'Nuovo modulo',
                      testo:
                          'Apre un modulo RUP vuoto, in bozza: lo compili quando vuoi, lo salvi e con «Crea» lo '
                          'invii all\'ufficio amministrativo. Un modulo per ogni contratto da avviare.',
                      child: AzioneModifica(
                        consultazione: widget.solaLettura,
                        child: FilledButton.tonalIcon(
                          onPressed: _lavoro ? null : _nuovo,
                          icon: const Icon(Icons.add),
                          label: const Text('Nuovo modulo'),
                        ),
                      ),
                    ),
            ),
          ],
        ),
      ),
      FutureBuilder<Map<String, dynamic>>(
        future: _elenco,
        builder: (context, snap) => snap.data?['sono_rup'] == false
            ? Padding(
                padding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
                child: _Avviso(
                  key: const ValueKey('non-rup'),
                  colore: tema.colorScheme.error,
                  icona: Icons.person_off_outlined,
                  testo: '${snap.data?['messaggio'] ?? messaggioNonRup}',
                ),
              )
            : const SizedBox.shrink(),
      ),
      const Divider(height: 1),
      Expanded(
        child: Caricamento<Map<String, dynamic>>(
          future: _elenco,
          riprova: _ricaricaElenco,
          builder: (context, risposta) {
            final moduli = (risposta['proposte'] as List? ?? const []).cast<Map<String, dynamic>>();
            return moduli.isEmpty
                ? Center(
                    child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: Text(
                        risposta['sono_rup'] == false ? 'Nessun modulo' : 'Nessun modulo: premi «Nuovo modulo»',
                        textAlign: TextAlign.center,
                      ),
                    ),
                  )
                : ListView(
                    children: [
                      for (final m in moduli)
                        ListTile(
                          key: ValueKey('proposta-${m['id']}'),
                          selected: _proposta?['id'] == m['id'],
                          title: Text(
                            '${m['oggetto_rup'] ?? ''}'.isNotEmpty ? '${m['oggetto_rup']}' : 'Modulo senza oggetto',
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                          ),
                          subtitle: Text(
                            [
                              if (codiceContrattoDi(m) != null) 'Contratto ${codiceContrattoDi(m)}',
                              'aggiornato il ${formatData(m['updated_at'] ?? m['created_at'])}',
                            ].join(' · '),
                          ),
                          trailing: StatoPropostaChip(m['stato'] as String?),
                          onTap: () => _apri('${m['id']}'),
                        ),
                    ],
                  );
          },
        ),
      ),
    ],
  );

  Widget _intestazione(ThemeData tema, Map<String, dynamic> p) {
    final stato = p['stato'] as String?;
    final codice = codiceContrattoDi(p);
    final mancano = (p['errori'] as Map? ?? const {}).length;
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            spacing: 12,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              StatoPropostaChip(stato),
              if (p['inviata_il'] != null) Text('Inviata il ${formatData(p['inviata_il'])}'),
              if (_modificabile && mancano > 0)
                Text('Per inviarlo mancano $mancano dati', style: tema.textTheme.bodySmall),
              if (_modificabile) ...[
                TestoGuida(
                  titolo: 'Salva',
                  testo: 'Salva il modulo così com\'è, anche incompleto: lo riprendi quando vuoi.',
                  child: AzioneModifica(
                    consultazione: widget.solaLettura,
                    child: OutlinedButton.icon(
                      onPressed: _lavoro ? null : _salva,
                      icon: const Icon(Icons.save_outlined),
                      label: const Text('Salva'),
                    ),
                  ),
                ),
                TestoGuida(
                  titolo: 'Crea',
                  testo:
                      'Salva e controlla il modulo: se manca qualcosa i campi da sistemare diventano rossi e un '
                      'messaggio li elenca; se è tutto a posto il modulo passa all\'ufficio amministrativo, che riceve '
                      'un avviso per e-mail.',
                  child: AzioneModifica(
                    consultazione: widget.solaLettura,
                    child: FilledButton.icon(
                      onPressed: _lavoro ? null : _crea,
                      icon: const Icon(Icons.send_outlined),
                      label: const Text('Crea'),
                    ),
                  ),
                ),
                if (stato == 'bozza')
                  AzioneModifica(
                    consultazione: widget.solaLettura,
                    child: IconButton(
                      tooltip: 'Elimina il modulo',
                      onPressed: _lavoro ? null : _elimina,
                      icon: const IconaElimina(attiva: true),
                    ),
                  ),
              ],
            ],
          ),
          if (stato == 'respinta')
            _Avviso(
              colore: tema.colorScheme.error,
              icona: Icons.report_outlined,
              testo:
                  'Respinta dall\'ufficio amministrativo: ${p['motivo_respinta'] ?? 'motivo non indicato'}.\n'
                  'Correggi il modulo e premi di nuovo «Crea».',
            ),
          if (stato == 'inviata' || stato == 'presa_in_carico')
            _Avviso(
              colore: tema.colorScheme.primary,
              icona: Icons.hourglass_top_outlined,
              testo: stato == 'inviata'
                  ? 'Inviata all\'ufficio amministrativo: in attesa della presa in carico. Il modulo è in sola lettura.'
                  : 'L\'ufficio amministrativo l\'ha presa in carico e sta preparando il contratto.',
            ),
          if (stato == 'creata')
            _Avviso(
              colore: Colors.green.shade700,
              icona: Icons.task_alt,
              testo: [
                'Contratto creato${codice == null ? '' : ': $codice'}.',
                if (p['cartella'] != null) 'Cartella: ${p['cartella']}',
              ].join('\n'),
            ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final p = _proposta;
    return ElencoEDettaglio(
      elenco: _elencoModuli(tema),
      aperto: p != null,
      chiudi: () => setState(() => _proposta = null),
      dettaglio: p == null
          ? Center(
              child: _lavoro
                  ? const CircularProgressIndicator()
                  : const Text('Scegli un modulo a sinistra o premi «Nuovo modulo».', textAlign: TextAlign.center),
            )
          : Caricamento<Map<String, dynamic>>(
              future: _riferimenti,
              riprova: () => setState(() {
                _riferimenti = _api.riferimenti()..ignore();
              }),
              builder: (context, rif) => Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  _intestazione(tema, p),
                  if (_lavoro) const LinearProgressIndicator(),
                  Expanded(
                    child: SingleChildScrollView(
                      padding: const EdgeInsets.all(16),
                      child: EditorProposta(
                        key: _editor,
                        api: _api,
                        proposta: p,
                        riferimenti: rif,
                        modificabili: _modificabile ? EditorProposta.campiRup : const {},
                        errori: _errori,
                        onCampoCambiato: (c) {
                          if (_errori.containsKey(c)) setState(() => _errori = {..._errori}..remove(c));
                        },
                      ),
                    ),
                  ),
                ],
              ),
            ),
    );
  }
}

/// Elenco a sinistra e dettaglio a destra; su uno schermo stretto (telefono) uno alla volta:
/// l'elenco, poi il dettaglio con «Torna all'elenco».
class ElencoEDettaglio extends StatelessWidget {
  const ElencoEDettaglio({
    super.key,
    required this.elenco,
    required this.dettaglio,
    required this.aperto,
    required this.chiudi,
    this.larghezzaElenco = 350,
  });

  final Widget elenco;
  final Widget dettaglio;

  /// C'è un elemento aperto (sullo schermo stretto si vede il dettaglio).
  final bool aperto;
  final VoidCallback chiudi;
  final double larghezzaElenco;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, vincoli) {
      if (vincoli.maxWidth >= larghezzaElenco * 2.4) {
        return Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            SizedBox(width: larghezzaElenco, child: elenco),
            const VerticalDivider(width: 1),
            Expanded(child: dettaglio),
          ],
        );
      }
      if (!aperto) return elenco;
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
              onPressed: chiudi,
              icon: const Icon(Icons.arrow_back),
              label: const Text('Torna all\'elenco'),
            ),
          ),
          Expanded(child: dettaglio),
        ],
      );
    },
  );
}

/// Riquadro colorato con un messaggio in evidenza.
class _Avviso extends StatelessWidget {
  const _Avviso({super.key, required this.colore, required this.icona, required this.testo});

  final Color colore;
  final IconData icona;
  final String testo;

  @override
  Widget build(BuildContext context) => Container(
    margin: const EdgeInsets.only(top: 8),
    padding: const EdgeInsets.all(12),
    decoration: BoxDecoration(
      color: colore.withValues(alpha: 0.08),
      border: Border.all(color: colore.withValues(alpha: 0.6)),
      borderRadius: BorderRadius.circular(8),
    ),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(icona, color: colore),
        const SizedBox(width: 8),
        Expanded(child: SelectableText(testo)),
      ],
    ),
  );
}

/// Riquadro in evidenza (anche per la presa in carico).
Widget avvisoProposta({required Color colore, required IconData icona, required String testo}) =>
    _Avviso(colore: colore, icona: icona, testo: testo);
