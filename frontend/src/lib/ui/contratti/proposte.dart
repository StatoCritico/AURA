import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../comuni.dart';
import '../patrimonio/api_patrimonio.dart';
import '../permessi.dart';
import 'contratti_api.dart';

/// Proposte di contratto dei RUP (contratto comune del 10/12/2026, SPEC_proposte_contratti.md):
/// il RUP compila un **modulo RUP** (uno per ogni contratto da avviare), lo salva quando vuole e
/// con «Crea» lo invia all'ufficio amministrativo, che lo prende in carico
/// ([PresaInCaricoPage], presa_in_carico.dart) e ne fa il contratto, con la cartella e i moduli
/// RUP e DEC. Qui: gli elenchi chiusi, le etichette dei campi, l'[EditorProposta] (usato anche
/// dalla presa in carico) e la scheda «Proposte RUP» ([ProposteRupPage]).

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

/// Stati in cui il RUP può ancora modificare il modulo.
const statiModificabili = {'bozza', 'respinta'};

/// Nomi dei campi in linguaggio semplice: per le etichette e per il popup «Mancano alcuni dati».
const etichetteCampiProposta = {
  'oggetto_rup': 'Descrizione del contratto (scritta dal RUP)',
  'oggetto_esteso': 'Oggetto completo',
  'oggetto_compatto': 'Oggetto compatto (nome della cartella)',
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
  'sedi': 'Sedi interessate',
  'dec_nome': 'DEC o DL: nome e cognome',
  'dec_email': 'DEC o DL: e-mail',
  'durata_giorni': 'Durata (giorni)',
  'data_avvio_prevista': 'Avvio previsto',
  'operatore_proposto': 'Operatore economico proposto',
  'note_rup': 'Note del RUP',
  'note_amministrativo': 'Note dell\'ufficio amministrativo',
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

const _paroleVuote = {
  'a',
  'ad',
  'al',
  'alla',
  'alle',
  'agli',
  'ai',
  'con',
  'da',
  'dal',
  'dalla',
  'dei',
  'del',
  'della',
  'delle',
  'degli',
  'di',
  'e',
  'ed',
  'gli',
  'i',
  'il',
  'in',
  'la',
  'le',
  'lo',
  'l',
  'nel',
  'nella',
  'nelle',
  'nei',
  'per',
  'su',
  'sul',
  'sulla',
  'un',
  'una',
  'uno',
  'o',
  'tra',
  'fra',
  'presso',
};

const _senzaAccenti = {'à': 'a', 'è': 'e', 'é': 'e', 'ì': 'i', 'ò': 'o', 'ù': 'u'};

/// Oggetto compatto proposto da un testo: parole significative attaccate con l'iniziale
/// maiuscola (CamelCase), solo lettere e cifre, al massimo 25 caratteri.
String proponiCompatto(String testo) {
  final pulito = testo.toLowerCase().split('').map((c) => _senzaAccenti[c] ?? c).join();
  final parole = [
    for (final p in pulito.split(RegExp(r'[^a-z0-9]+')))
      if (p.isNotEmpty && !_paroleVuote.contains(p)) p,
  ];
  final b = StringBuffer();
  for (final p in parole) {
    final parola = p[0].toUpperCase() + p.substring(1);
    if (b.length + parola.length > 25) break;
    b.write(parola);
  }
  if (b.isEmpty && parole.isNotEmpty) {
    final p = parole.first;
    return (p[0].toUpperCase() + p.substring(1)).substring(0, p.length.clamp(0, 25));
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
/// Luogo, DEC, Tempi, Note. Si modificano solo i campi in [modificabili]; [errori] (campo →
/// messaggio) fa i campi rossi con il messaggio sotto. I valori si leggono con
/// [EditorPropostaState.valori] (tramite una GlobalKey).
class EditorProposta extends StatefulWidget {
  const EditorProposta({
    super.key,
    required this.api,
    required this.proposta,
    required this.riferimenti,
    this.modificabili = const {},
    this.errori = const {},
    this.onCampoCambiato,
    this.noteAmministrativo = false,
  });

  final ContrattiApi api;
  final Map<String, dynamic> proposta;
  final Map<String, dynamic> riferimenti;
  final Set<String> modificabili;
  final Map<String, String> errori;

  /// Un campo è cambiato (chi chiama toglie il suo errore).
  final ValueChanged<String>? onCampoCambiato;

  /// Mostra le note dell'ufficio amministrativo (presa in carico, o se ci sono).
  final bool noteAmministrativo;

  /// Campi di testo (anche numeri) del modulo.
  static const campiTesto = [
    'oggetto_rup',
    'oggetto_esteso',
    'oggetto_compatto',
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
    'note_amministrativo',
  ];

  static const campiScelta = ['categoria', 'tipo_contratto_id', 'padre_id', 'procedura', 'finanziamento', 'ambito'];

  /// Tutti i campi che il RUP compila.
  static const campiRup = {
    'oggetto_rup',
    'oggetto_esteso',
    'oggetto_compatto',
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
    'sedi',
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
  List<Object?> _sedi = const [];

  /// I CUP del modulo (0..n, decisione dell'utente del 10/12): il primo è il principale.
  List<String> _cup = const [];
  final _nuovoCup = TextEditingController();
  final _etichetteSedi = <Object?, String>{};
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
    _sedi = [...(p['sedi'] as List? ?? const [])];
    for (final s in (p['sedi_etichette'] as List? ?? const [])) {
      if (s is Map) _etichetteSedi[s['id']] = '${s['etichetta'] ?? s['nome'] ?? s['id']}';
    }
  }

  @override
  void didUpdateWidget(EditorProposta oldWidget) {
    super.didUpdateWidget(oldWidget);
    // un altro modulo (o lo stesso cambiato di stato): si rileggono i valori
    if (oldWidget.proposta['id'] != widget.proposta['id'] || oldWidget.proposta['stato'] != widget.proposta['stato']) {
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
    if (scelti.contains('sedi')) v['sedi'] = _sedi;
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
        if (campo == 'oggetto_compatto') setState(() {});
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

  Future<void> _scegliSedi() async {
    final scelte = await showDialog<Map<Object?, String>>(
      context: context,
      builder: (_) => _SceltaSedi(scelte: {for (final s in _sedi) s: _etichetteSedi[s] ?? '$s'}),
    );
    if (scelte == null) return;
    setState(() {
      _sedi = scelte.keys.toList();
      _etichetteSedi.addAll(scelte);
    });
    _cambiato('sedi');
  }

  Widget _campoSedi() {
    final errore = widget.errori['sedi'];
    return SizedBox(
      width: 660,
      child: InputDecorator(
        decoration: InputDecoration(
          labelText: etichetteCampiProposta['sedi'],
          errorText: errore,
          isDense: true,
          border: const OutlineInputBorder(),
        ),
        child: Wrap(
          spacing: 6,
          runSpacing: 4,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            if (_sedi.isEmpty) const Text('Nessuna sede scelta'),
            for (final s in _sedi)
              InputChip(
                label: Text(_etichetteSedi[s] ?? 'Sede $s'),
                onDeleted: _m('sedi')
                    ? () {
                        setState(() => _sedi = [..._sedi]..remove(s));
                        _cambiato('sedi');
                      }
                    : null,
              ),
            if (_m('sedi'))
              TextButton.icon(
                onPressed: _scegliSedi,
                icon: const Icon(Icons.add_location_alt_outlined),
                label: const Text('Scegli le sedi'),
              ),
          ],
        ),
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
    final compatto = _testi['oggetto_compatto']!;
    final applicativo = _scelte['procedura'] == 'contratto_applicativo';
    final noteAmm = widget.noteAmministrativo || '${widget.proposta['note_amministrativo'] ?? ''}'.isNotEmpty;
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
          _testo(
            'oggetto_esteso',
            larghezza: 660,
            righe: 3,
            aiuto: 'L\'oggetto come comparirà negli atti; l\'ufficio amministrativo lo valida o lo corregge.',
          ),
          _testo(
            'oggetto_compatto',
            larghezza: 360,
            massimo: 25,
            suggerimento: '${widget.proposta['oggetto_compatto_proposto'] ?? ''}'.isEmpty
                ? 'Es. CaldaiaRiccione'
                : 'Proposto: ${widget.proposta['oggetto_compatto_proposto']}',
            aiuto:
                'Nome della cartella: parole attaccate con l\'iniziale maiuscola, solo lettere e cifre. Se resta '
                'vuoto lo propone AURA.',
            formati: [FilteringTextInputFormatter.allow(RegExp('[A-Za-z0-9]'))],
            suffisso: _m('oggetto_compatto')
                ? IconButton(
                    tooltip: 'Proponi dall\'oggetto',
                    icon: const Icon(Icons.auto_fix_high_outlined),
                    onPressed: () {
                      final fonte = _testi['oggetto_esteso']!.text.trim().isNotEmpty
                          ? _testi['oggetto_esteso']!.text
                          : _testi['oggetto_rup']!.text;
                      setState(() => compatto.text = proponiCompatto(fonte));
                      _cambiato('oggetto_compatto');
                    },
                  )
                : null,
          ),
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
        _sezione('Luogo', [
          _scelta('ambito', scelteRiferimento(rif, 'ambiti', etichetteAmbiti), larghezza: 260),
          _campoSedi(),
        ]),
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
          if (noteAmm) _testo('note_amministrativo', larghezza: 660, righe: 3),
        ]),
      ],
    );
  }
}

/// Finestra per scegliere le sedi (dal Patrimonio), con ricerca.
class _SceltaSedi extends StatefulWidget {
  const _SceltaSedi({required this.scelte});

  final Map<Object?, String> scelte;

  @override
  State<_SceltaSedi> createState() => _SceltaSediState();
}

class _SceltaSediState extends State<_SceltaSedi> {
  late final _scelte = Map<Object?, String>.of(widget.scelte);
  final _cerca = TextEditingController();
  Future<List<Voce>>? _voci;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  void _carica() {
    _voci = ApiPatrimonio(apiDi(context)).voci('sedi', q: _cerca.text.trim(), limite: 100);
  }

  @override
  void dispose() {
    _cerca.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Sedi interessate'),
    content: SizedBox(
      width: 560,
      height: 480,
      child: Column(
        children: [
          TextField(
            controller: _cerca,
            autofocus: true,
            decoration: const InputDecoration(
              labelText: 'Cerca la sede (nome, comune, codice)',
              prefixIcon: Icon(Icons.search),
            ),
            onSubmitted: (_) => setState(_carica),
            onChanged: (t) {
              if (t.trim().length >= 2 || t.isEmpty) setState(_carica);
            },
          ),
          const SizedBox(height: 8),
          Expanded(
            child: FutureBuilder<List<Voce>>(
              future: _voci,
              builder: (context, snap) {
                if (snap.hasError) return Center(child: Text('Sedi non lette: ${snap.error}'));
                if (snap.connectionState != ConnectionState.done) {
                  return const Center(child: CircularProgressIndicator());
                }
                final voci = snap.data!;
                if (voci.isEmpty) return const Center(child: Text('Nessuna sede trovata'));
                return ListView(
                  children: [
                    for (final v in voci)
                      CheckboxListTile(
                        dense: true,
                        value: _scelte.containsKey(v.id),
                        title: Text(v.etichetta),
                        onChanged: (s) =>
                            setState(() => s == true ? _scelte[v.id] = v.etichetta : _scelte.remove(v.id)),
                      ),
                  ],
                );
              },
            ),
          ),
          Align(alignment: Alignment.centerLeft, child: Text('Sedi scelte: ${_scelte.length}')),
        ],
      ),
    ),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
      FilledButton(onPressed: () => Navigator.pop(context, _scelte), child: const Text('Conferma')),
    ],
  );
}

// --- Scheda «Proposte RUP» ---

/// Scheda «Proposte RUP» di Contratti: i moduli del RUP collegato (stato, oggetto, data) e
/// «Nuovo modulo»; a destra il modulo scelto. In bozza e respinta si modifica: «Salva» sempre,
/// «Crea» controlla i campi e invia all'ufficio amministrativo (popup con i campi da sistemare,
/// segnati in rosso). Inviata, presa in carico e creata: sola lettura, con il codice del
/// contratto e la cartella quando ci sono.
class ProposteRupPage extends StatefulWidget {
  const ProposteRupPage({super.key, this.solaLettura = false});

  final bool solaLettura;

  @override
  State<ProposteRupPage> createState() => _ProposteRupPageState();
}

class _ProposteRupPageState extends State<ProposteRupPage> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  late Future<Map<String, dynamic>> _riferimenti = _api.riferimenti()..ignore();
  late Future<List<Map<String, dynamic>>> _elenco = _api.proposte()..ignore();
  Map<String, dynamic>? _proposta;
  Map<String, String> _errori = const {};
  bool _lavoro = false;
  final _editor = GlobalKey<EditorPropostaState>();

  void _ricaricaElenco() => setState(() {
    _elenco = _api.proposte()..ignore();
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
            TestoGuida(
              titolo: 'Nuovo modulo',
              testo:
                  'Apre un modulo RUP vuoto, in bozza: lo compili quando vuoi, lo salvi e con «Crea» lo invii '
                  'all\'ufficio amministrativo. Un modulo per ogni contratto da avviare.',
              child: AzioneModifica(
                consultazione: widget.solaLettura,
                child: FilledButton.tonalIcon(
                  onPressed: _lavoro ? null : _nuovo,
                  icon: const Icon(Icons.add),
                  label: const Text('Nuovo modulo'),
                ),
              ),
            ),
          ],
        ),
      ),
      const Divider(height: 1),
      Expanded(
        child: Caricamento<List<Map<String, dynamic>>>(
          future: _elenco,
          riprova: _ricaricaElenco,
          builder: (context, moduli) => moduli.isEmpty
              ? const Center(
                  child: Padding(
                    padding: EdgeInsets.all(16),
                    child: Text('Nessun modulo: premi «Nuovo modulo»', textAlign: TextAlign.center),
                  ),
                )
              : ListView(
                  children: [
                    for (final m in moduli)
                      ListTile(
                        key: ValueKey('proposta-${m['id']}'),
                        selected: _proposta?['id'] == m['id'],
                        title: Text(
                          '${m['oggetto_compatto'] ?? ''}'.isNotEmpty
                              ? '${m['oggetto_compatto']}'
                              : ('${m['oggetto_rup'] ?? ''}'.isNotEmpty
                                    ? '${m['oggetto_rup']}'
                                    : 'Modulo senza oggetto'),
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
                ),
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
  const _Avviso({required this.colore, required this.icona, required this.testo});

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
