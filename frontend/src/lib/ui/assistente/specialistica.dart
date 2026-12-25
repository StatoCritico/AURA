import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../comuni.dart';
import '../scarica_tabella.dart';

/// AURA – Assistente specialistico per argomento (10/12/2026, progettazione/aura_specialistica.md):
/// gli argomenti (Ambiente, Edilizia, Lavori pubblici, Prevenzione incendi, Energia, Sicurezza, Impianti, Sanità)
/// con i conteggi delle loro fonti, le scelte delle fonti della risposta e l'elenco delle fonti
/// usate sotto ogni risposta. API: `GET /api/v1/assistente` (argomenti, ricerca_web_disponibile),
/// `GET /api/v1/specialistica/argomenti` (conteggi).
/// Normativa regionale (11/12/2026): la regione in cui si opera (`regioni`, `regione_ente` delle
/// informazioni), i conteggi delle norme regionali e dei bandi aperti (`?regione=`), l'ambito e la
/// regione delle fonti usate e la scadenza dei bandi.

/// Una regione (o provincia autonoma) dell'assistente: `elenchi` false = nessun elenco regionale,
/// si usano solo le norme nazionali.
class RegioneAssistente {
  const RegioneAssistente({required this.codice, required this.nome, this.elenchi = false});

  final String codice;
  final String nome;
  final bool elenchi;

  static List<RegioneAssistente> elenco(Object? v) => [
    if (v is List)
      for (final r in v)
        if (r is Map && r['codice'] is String && (r['codice'] as String).isNotEmpty)
          RegioneAssistente(
            codice: r['codice'] as String,
            nome: r['nome'] as String? ?? r['codice'] as String,
            elenchi: r['elenchi'] == true,
          ),
  ];

  /// Il nome della regione [codice] in [regioni]; il codice se non c'è.
  static String? nomeDi(List<RegioneAssistente> regioni, String? codice) {
    if (codice == null) return null;
    for (final r in regioni) {
      if (r.codice == codice) return r.nome;
    }
    return codice;
  }
}

/// Parte di un argomento (22/12/2026), es. Sicurezza → Cantieri: si cercano prima le sue fonti.
typedef SottoargomentoAssistente = ({String codice, String nome});

/// Un argomento dell'assistente specialistico.
class ArgomentoAssistente {
  const ArgomentoAssistente({required this.codice, required this.nome, this.descrizione, this.conteggi, this.sottoargomenti = const []});

  final String codice;
  final String nome;
  final String? descrizione;

  /// Vuoto: elenchi (o API) senza sottoargomenti, il menu non c'è.
  final List<SottoargomentoAssistente> sottoargomenti;

  /// Il nome del sottoargomento [codice]; null se non c'è.
  String? nomeSottoargomento(String? codice) {
    for (final s in sottoargomenti) {
      if (s.codice == codice) return s.nome;
    }
    return null;
  }

  /// {norme, vigenti, abrogate, documenti, da_verificare, passaggi, regionali, bandi_aperti}; null se non letti.
  final Map<String, int>? conteggi;

  static ArgomentoAssistente? daJson(Object? v) {
    if (v is! Map) return null;
    final codice = v['codice'];
    if (codice is! String || codice.isEmpty) return null;
    final c = v['conteggi'];
    return ArgomentoAssistente(
      codice: codice,
      nome: v['nome'] as String? ?? codice,
      descrizione: v['descrizione'] as String?,
      conteggi: c is Map ? {for (final e in c.entries) '${e.key}': (e.value as num?)?.toInt() ?? 0} : null,
      sottoargomenti: [
        if (v['sottoargomenti'] case final List<dynamic> l)
          for (final s in l)
            if (s is Map && s['codice'] is String)
              (codice: s['codice'] as String, nome: s['nome'] as String? ?? s['codice'] as String),
      ],
    );
  }

  /// Elenco dalla risposta dell'API, nell'ordine di `ordine`; tollera risposte non valide.
  static List<ArgomentoAssistente> elenco(Object? v) {
    if (v is! List) return const [];
    final grezzi = [
      for (final x in v)
        if (x is Map) x,
    ]..sort((a, b) => ((a['ordine'] as num?) ?? 0).compareTo((b['ordine'] as num?) ?? 0));
    return [for (final x in grezzi) ?ArgomentoAssistente.daJson(x)];
  }

  ArgomentoAssistente conConteggi(Map<String, int>? nuovi) =>
      ArgomentoAssistente(
        codice: codice,
        nome: nome,
        descrizione: descrizione,
        conteggi: nuovi ?? conteggi,
        sottoargomenti: sottoargomenti,
      );

  /// «Si basa su 42 norme vigenti, 12 norme regionali (Emilia-Romagna) e 7 documenti (sentenze,
  /// pareri, regole tecniche) · 2 bandi aperti · 1.234 passaggi indicizzati». Con [regione] (nome)
  /// le norme regionali si contano sempre; [senzaElenchi] = la regione non ha elenchi.
  String? descrizioneBase({String? regione, bool senzaElenchi = false}) {
    final c = conteggi;
    if (c == null) return null;
    final vigenti = c['vigenti'] ?? c['norme'] ?? 0;
    final documenti = c['documenti'] ?? 0;
    final passaggi = c['passaggi'] ?? 0;
    final abrogate = c['abrogate'] ?? 0;
    final daVerificare = c['da_verificare'] ?? 0;
    final regionali = c['regionali'];
    final bandi = c['bandi_aperti'] ?? 0;
    final conRegionali = regione != null && !senzaElenchi && regionali != null;
    return [
      'Si basa su ${_conta(vigenti, 'norma vigente', 'norme vigenti')}'
          '${conRegionali ? ', ${_conta(regionali, 'norma regionale', 'norme regionali')} ($regione)' : ''} e '
          '${_conta(documenti, 'documento', 'documenti')} (sentenze, pareri, regole tecniche)',
      if (regione != null && senzaElenchi) '$regione: nessun elenco regionale, solo norme nazionali',
      if (bandi > 0) _conta(bandi, 'bando aperto agli enti pubblici', 'bandi aperti agli enti pubblici'),
      if (passaggi > 0) '${_migliaia(passaggi)} passaggi indicizzati',
      if (abrogate > 0) _conta(abrogate, 'norma abrogata esclusa', 'norme abrogate escluse'),
      if (daVerificare > 0) '${_conta(daVerificare, 'novità da verificare', 'novità da verificare')} non ancora usate',
    ].join(' · ');
  }
}

String _migliaia(int n) => n.toString().replaceAllMapped(RegExp(r'\B(?=(\d{3})+$)'), (_) => '.');

String _conta(int n, String uno, String molti) => n == 1 ? '1 $uno' : '${_migliaia(n)} $molti';

/// Le fonti scelte per una domanda: `fonti` della richiesta all'API.
Map<String, bool> fontiRichiesta({required String? argomento, required bool rag, required bool internet}) => {
  'ufficiali': argomento != null,
  'rag': rag,
  'internet': internet,
};

/// Una fonte usata in una risposta (`fonti_usate` dell'API).
class FonteUsata {
  const FonteUsata({
    required this.tipo,
    this.estremi,
    this.titolo,
    this.riferimento,
    this.url,
    this.ambito,
    this.regione,
    this.scadenza,
  });

  final String tipo; // norma | documento | rag | web
  final String? estremi;
  final String? titolo;
  final String? riferimento;
  final String? url;

  /// nazionale | ue | regionale (normativa regionale, 11/12/2026); null per RAG e internet.
  final String? ambito;

  /// Codice della regione delle fonti regionali.
  final String? regione;

  /// Scadenza di un bando ("AAAA-MM-GG").
  final String? scadenza;

  bool get regionale => ambito == 'regionale';

  static List<FonteUsata> elenco(Object? v) => [
    if (v is List)
      for (final f in v)
        if (f is Map)
          FonteUsata(
            tipo: f['tipo'] as String? ?? 'documento',
            estremi: _testo(f['estremi']),
            titolo: _testo(f['titolo']),
            riferimento: _testo(f['riferimento']),
            url: _testo(f['url']),
            ambito: _testo(f['ambito']),
            regione: _testo(f['regione']),
            scadenza: _testo(f['scadenza']),
          ),
  ];

  static String? _testo(Object? v) => v is String && v.trim().isNotEmpty ? v.trim() : null;

  Map<String, String?> toJson() => {
    'tipo': tipo,
    'estremi': estremi,
    'titolo': titolo,
    'riferimento': riferimento,
    'url': url,
    'ambito': ?ambito,
    'regione': ?regione,
    'scadenza': ?scadenza,
  };

  /// Codifica per i messaggi della conversazione (Map di stringhe).
  static String codifica(List<FonteUsata> fonti) => jsonEncode([for (final f in fonti) f.toJson()]);

  static List<FonteUsata> decodifica(String? testo) {
    if (testo == null || testo.isEmpty) return const [];
    try {
      return elenco(jsonDecode(testo));
    } catch (_) {
      return const [];
    }
  }

  IconData get icona => switch (tipo) {
    'norma' => Icons.gavel_outlined,
    'documento' => Icons.description_outlined,
    'rag' => Icons.inventory_2_outlined,
    'web' => Icons.public,
    _ => Icons.article_outlined,
  };

  String get nomeTipo => switch (tipo) {
    'norma' => 'Norma',
    'documento' => 'Documento',
    'rag' => 'Archivio dell\'ente (RAG)',
    'web' => 'Internet',
    _ => tipo,
  };
}

/// Guida «?» dell'assistente (modalità guida).
const guidaAssistente = Guida('Assistente', [
  'Scrive e rivede testi, riassume, confronta ed estrae dati dai documenti che carichi e risponde alle domande. '
      'Verifica sempre ciò che propone.',
  'Argomento: «Generale» è l\'assistente di sempre. Scegliendo Ambiente, Edilizia, Lavori pubblici, '
      'Prevenzione incendi, Energia, Sicurezza, Impianti o Sanità l\'assistente diventa specialistico: risponde sulle norme ufficiali vigenti '
      'dell\'elenco dell\'argomento (testi di Normattiva e delle altre fonti ufficiali, aggiornati ogni notte) e sui '
      'documenti dell\'argomento (sentenze, pareri, regole tecniche), e cita sempre gli estremi (atto, articolo, comma).',
  '«Solo fonti normative ufficiali vigenti»: sempre attiva con un argomento; le norme abrogate e le novità non ancora '
      'confermate dall\'amministratore non si usano.',
  '«Integra con il RAG»: aggiunge i passaggi dell\'archivio documentale dell\'ente, dei documenti caricati nella '
      'conversazione e dei documenti che l\'ufficio ha messo nella cartella dell\'argomento dentro NORMATIVA '
      '(Amministrazione → Configurazione → Percorsi), che non sono fonti ufficiali.',
  '«Integra con ricerche su internet»: aggiunge i risultati del motore di ricerca configurato in Archivi → Ricerca web. '
      'La domanda viene pseudonimizzata prima di uscire dall\'ente e resta nel registro delle uscite.',
  'Regione: con un argomento il menu «Regione» indica dove opera l\'ente (all\'inizio la regione dell\'ente, '
      'impostata in Archivi → Argomenti). Alle norme nazionali e UE dell\'argomento si aggiungono le norme della regione '
      'scelta (leggi, regolamenti, delibere, piani regionali) e i bandi aperti agli enti pubblici non scaduti. Le regioni '
      'indicate «solo norme nazionali» non hanno ancora un elenco: l\'assistente lo dice nella risposta. La scelta vale '
      'per la conversazione e torna alla regione dell\'ente con «Nuova conversazione».',
  'L\'argomento e le caselle valgono anche per Riassumi, Confronta ed Estrai e restano scelti finché non esci da AURA.',
  'Sotto ogni risposta «Fonti usate» elenca le fonti con il tipo (norma, documento, RAG, internet), gli estremi e il '
      'collegamento per aprirle; le norme regionali sono indicate «regionale» e per i bandi c\'è la scadenza.',
  'Gli elenchi delle norme e dei documenti di ogni argomento si gestiscono in Archivi → Argomenti.',
]);

/// Riga dell'argomento (pulsanti di opzione, uno alla volta) e caselle delle fonti, con il testo
/// su quante norme e documenti si basa l'argomento scelto.
class OpzioniAssistente extends StatelessWidget {
  const OpzioniAssistente({
    super.key,
    required this.argomenti,
    required this.argomento,
    required this.rag,
    required this.internet,
    required this.ragDisponibile,
    required this.internetDisponibile,
    required this.onArgomento,
    required this.onRag,
    required this.onInternet,
    this.attivo = true,
    this.regioni = const [],
    this.regione,
    this.onRegione,
    this.sottoargomento,
    this.onSottoargomento,
  });

  final List<ArgomentoAssistente> argomenti;
  final String? argomento;
  final bool rag;
  final bool internet;
  final bool ragDisponibile;
  final bool internetDisponibile;
  final ValueChanged<String?> onArgomento;
  final ValueChanged<bool> onRag;
  final ValueChanged<bool> onInternet;

  /// false durante una risposta: le scelte non si cambiano.
  final bool attivo;

  /// Regioni offerte (vuoto: API senza normativa regionale, il menu non c'è) e quella scelta.
  final List<RegioneAssistente> regioni;
  final String? regione;
  final ValueChanged<String>? onRegione;

  /// Sottoargomento scelto; null = tutto l'argomento.
  final String? sottoargomento;
  final ValueChanged<String?>? onSottoargomento;

  /// Menu a tendina «Sottoargomento»: «Tutto l'argomento» o una delle sue parti.
  Widget _menuSottoargomento(BuildContext context, ArgomentoAssistente a) {
    return TestoGuida(
      titolo: 'Sottoargomento',
      testo:
          'Restringe l\'argomento: la risposta usa prima le fonti della parte scelta e le norme di base '
          'dell\'argomento; se non bastano, anche le altre. «Tutto l\'argomento» lascia la ricerca generica.',
      child: Tooltip(
        message: 'Parte dell\'argomento su cui concentrare la risposta',
        waitDuration: ritardoSuggerimento,
        child: Semantics(
          label: 'Sottoargomento',
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.filter_alt_outlined, size: 18),
              const SizedBox(width: 4),
              Flexible(
                child: DropdownButton<String>(
                  key: const ValueKey('sottoargomento-assistente'),
                  // '' = tutto l'argomento (con null il menu mostrerebbe il suggerimento)
                  value: a.nomeSottoargomento(sottoargomento) == null ? '' : sottoargomento,
                  isDense: true,
                  underline: const SizedBox.shrink(),
                  onChanged: attivo && onSottoargomento != null
                      ? (v) => onSottoargomento!(v == null || v.isEmpty ? null : v)
                      : null,
                  items: [
                    const DropdownMenuItem(value: '', child: Text('Tutto l\'argomento')),
                    for (final s in a.sottoargomenti)
                      DropdownMenuItem(value: s.codice, child: Text(s.nome, overflow: TextOverflow.ellipsis)),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  /// Menu a tendina «Regione»: le regioni senza elenchi sono «solo norme nazionali».
  Widget _menuRegione(BuildContext context) {
    final valore = regioni.any((r) => r.codice == regione) ? regione : null;
    return TestoGuida(
      titolo: 'Regione',
      testo:
          'La regione in cui si opera: alle norme nazionali e UE dell\'argomento si aggiungono le norme regionali e '
          'i bandi aperti agli enti pubblici. All\'inizio è la regione dell\'ente (Archivi → Argomenti); vale per '
          'la conversazione.',
      child: Tooltip(
        message: 'Regione in cui si opera: norme regionali e bandi',
        waitDuration: ritardoSuggerimento,
        child: Semantics(
          label: 'Regione',
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.place_outlined, size: 18),
              const SizedBox(width: 4),
              DropdownButton<String>(
                key: const ValueKey('regione-assistente'),
                value: valore,
                hint: const Text('Regione'),
                isDense: true,
                underline: const SizedBox.shrink(),
                onChanged: attivo && onRegione != null
                    ? (v) {
                        if (v != null) onRegione!(v);
                      }
                    : null,
                items: [
                  for (final r in regioni)
                    DropdownMenuItem(
                      value: r.codice,
                      child: Text(r.elenchi ? r.nome : '${r.nome} (solo norme nazionali)'),
                    ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _casella(
    BuildContext context, {
    required String testo,
    required bool valore,
    required ValueChanged<bool>? onChanged,
    required String suggerimento,
    required String guida,
  }) {
    final stile = Theme.of(context).textTheme.bodyMedium;
    return TestoGuida(
      titolo: testo,
      testo: guida,
      child: Tooltip(
        message: suggerimento,
        waitDuration: ritardoSuggerimento,
        child: InkWell(
          onTap: onChanged == null ? null : () => onChanged(!valore),
          borderRadius: BorderRadius.circular(4),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Checkbox(
                value: valore,
                onChanged: onChanged == null ? null : (v) => onChanged(v ?? false),
                visualDensity: VisualDensity.compact,
              ),
              Flexible(
                child: Text(
                  testo,
                  style: onChanged == null ? stile?.copyWith(color: Theme.of(context).disabledColor) : stile,
                ),
              ),
              const SizedBox(width: 8),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    ArgomentoAssistente? scelto;
    for (final a in argomenti) {
      if (a.codice == argomento) scelto = a;
    }
    RegioneAssistente? regioneScelta;
    for (final r in regioni) {
      if (r.codice == regione) regioneScelta = r;
    }
    final base = scelto?.descrizioneBase(
      regione: regioneScelta?.nome,
      senzaElenchi: regioneScelta != null && !regioneScelta.elenchi,
    );
    return MarcaGuida(
      sezione: true,
      guida: () => guidaAssistente,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Semantics(
            label: 'Argomento dell\'assistente',
            container: true,
            child: Wrap(
              spacing: 6,
              runSpacing: 4,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                TestoGuida(
                  titolo: 'Generale',
                  testo:
                      'L\'assistente di sempre, senza argomento: scrive e rivede testi e risponde sui documenti che '
                      'carichi.',
                  child: ChoiceChip(
                    avatar: const Icon(Icons.chat_outlined, size: 18),
                    label: const Text('Generale'),
                    showCheckmark: false,
                    selected: argomento == null,
                    onSelected: attivo ? (_) => onArgomento(null) : null,
                  ),
                ),
                for (final a in argomenti)
                  TestoGuida(
                    titolo: a.nome,
                    testo: [
                      a.descrizione ?? 'Assistente specialistico: ${a.nome}.',
                      if (a.descrizioneBase() case final d?) '$d.',
                    ].join(' '),
                    child: Tooltip(
                      message: a.descrizione ?? a.nome,
                      waitDuration: ritardoSuggerimento,
                      child: ChoiceChip(
                        label: Text(a.nome),
                        showCheckmark: false,
                        selected: argomento == a.codice,
                        onSelected: attivo ? (_) => onArgomento(a.codice) : null,
                      ),
                    ),
                  ),
                if (scelto != null && scelto.sottoargomenti.isNotEmpty)
                  Padding(padding: const EdgeInsets.only(left: 8), child: _menuSottoargomento(context, scelto)),
                if (argomento != null && regioni.isNotEmpty)
                  Padding(padding: const EdgeInsets.only(left: 8), child: _menuRegione(context)),
              ],
            ),
          ),
          Wrap(
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              _casella(
                context,
                testo: 'Solo fonti normative ufficiali vigenti',
                valore: argomento != null,
                onChanged: null, // con un argomento è sempre attiva; con «Generale» non c'è
                suggerimento: argomento != null
                    ? 'Sempre attiva con un argomento: norme vigenti e documenti dell\'elenco dell\'argomento'
                    : 'Scegli un argomento per usare le fonti normative ufficiali',
                guida:
                    'Con un argomento la risposta si basa sui testi vigenti delle norme del suo elenco (Normattiva e '
                    'altre fonti ufficiali, aggiornati ogni notte) e sui documenti dell\'argomento; le abrogate non si '
                    'usano. Non si può togliere; con «Generale» non c\'è.',
              ),
              _casella(
                context,
                testo: 'Integra con il RAG',
                valore: rag && ragDisponibile,
                onChanged: attivo && ragDisponibile ? onRag : null,
                suggerimento: ragDisponibile
                    ? 'Aggiunge i passaggi dell\'archivio documentale dell\'ente e dei documenti caricati'
                    : 'Nessun RAG: l\'ente non è collegato al RAG (Amministrazione → Configurazione → Collegamento al RAG o Archivi → '
                        'Server MCP → «RAG degli archivi») e la cartella NORMATIVA dell\'argomento non ha documenti '
                        'dell\'ente',
                guida:
                    'Aggiunge alla risposta i passaggi del RAG dell\'ente (gli argomenti della chiave e i documenti '
                    'caricati nella conversazione) e dei documenti dell\'ufficio nella cartella dell\'argomento '
                    'dentro NORMATIVA, che non sono fonti ufficiali.',
              ),
              _casella(
                context,
                testo: 'Integra con ricerche su internet',
                valore: internet && internetDisponibile,
                onChanged: attivo && internetDisponibile ? onInternet : null,
                suggerimento: internetDisponibile
                    ? 'Aggiunge i risultati del motore di ricerca; la domanda è pseudonimizzata prima di uscire'
                    : 'Nessun motore di ricerca configurato (Archivi → Ricerca web)',
                guida:
                    'Aggiunge i risultati del motore di ricerca configurato in Archivi → Ricerca web, con i domini '
                    'preferiti. La domanda passa prima dalla pseudonimizzazione e resta nel registro delle uscite.',
              ),
            ],
          ),
          if (scelto != null)
            Padding(
              padding: const EdgeInsets.only(left: 4, bottom: 2),
              child: Text(
                '${scelto.nome}: ${base ?? 'conteggio delle fonti non disponibile'}.',
                style: tema.textTheme.bodySmall?.copyWith(color: tema.colorScheme.onSurfaceVariant),
              ),
            ),
        ],
      ),
    );
  }
}

/// Elenco compatto e comprimibile delle fonti usate in una risposta.
class FontiUsateRisposta extends StatelessWidget {
  const FontiUsateRisposta({super.key, required this.fonti, this.regioni = const []});

  final List<FonteUsata> fonti;

  /// Per il nome della regione delle fonti regionali.
  final List<RegioneAssistente> regioni;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final piccolo = tema.textTheme.bodySmall;
    final conteggi = <String, int>{};
    for (final f in fonti) {
      conteggi[f.tipo] = (conteggi[f.tipo] ?? 0) + 1;
    }
    final riepilogo = [
      for (final MapEntry(key: tipo, value: n) in conteggi.entries)
        '$n ${switch (tipo) {
          'norma' => n == 1 ? 'norma' : 'norme',
          'documento' => n == 1 ? 'documento' : 'documenti',
          'rag' => 'RAG',
          'web' => 'web',
          _ => tipo,
        }}',
    ].join(', ');
    final regionali = fonti.where((f) => f.regionale).length;
    // Material trasparente: la riga sta nel riquadro colorato della risposta
    return Material(
      type: MaterialType.transparency,
      child: Theme(
        // niente linee sopra e sotto l'elenco aperto
        data: tema.copyWith(dividerColor: Colors.transparent),
        child: ExpansionTile(
          dense: true,
          visualDensity: VisualDensity.compact,
          tilePadding: EdgeInsets.zero,
          childrenPadding: const EdgeInsets.only(bottom: 4),
          leading: const Icon(Icons.fact_check_outlined, size: 18),
          title: Text(
            'Fonti usate (${fonti.length}): $riepilogo'
            '${regionali > 0 ? ' (${regionali == 1 ? '1 regionale' : '$regionali regionali'})' : ''}',
            style: piccolo?.copyWith(fontWeight: FontWeight.w600),
          ),
          expandedCrossAxisAlignment: CrossAxisAlignment.start,
          children: [
            ScaricaTabella(
              titolo: 'Fonti usate nella risposta',
              compatto: true,
              intestazioni: const ['Tipo', 'Estremi', 'Riferimento', 'Titolo', 'Regione', 'Collegamento'],
              righe: () => [
                for (final f in fonti)
                  [f.nomeTipo, f.estremi, f.riferimento, f.titolo, f.regionale ? RegioneAssistente.nomeDi(regioni, f.regione) : null, f.url],
              ],
            ),
            for (final f in fonti) _riga(context, f),
          ],
        ),
      ),
    );
  }

  Widget _riga(BuildContext context, FonteUsata f) {
    final tema = Theme.of(context);
    final piccolo = tema.textTheme.bodySmall;
    final intestazione = [f.estremi, f.riferimento].whereType<String>().join(', ');
    final url = f.url;
    final contenuto = Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Tooltip(
          message: f.nomeTipo,
          child: Icon(f.icona, size: 16, color: tema.colorScheme.primary),
        ),
        const SizedBox(width: 6),
        Expanded(
          child: Text.rich(
            TextSpan(
              children: [
                if (intestazione.isNotEmpty)
                  TextSpan(
                    text: intestazione,
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                if (f.titolo != null) TextSpan(text: intestazione.isNotEmpty ? ' – ${f.titolo}' : f.titolo),
                if (intestazione.isEmpty && f.titolo == null) TextSpan(text: url ?? f.nomeTipo),
                if (f.regionale)
                  TextSpan(
                    text:
                        ' · regionale'
                        '${f.regione != null ? ' (${RegioneAssistente.nomeDi(regioni, f.regione)})' : ''}',
                    style: TextStyle(color: tema.colorScheme.tertiary, fontWeight: FontWeight.w600),
                  ),
                if (f.scadenza != null)
                  TextSpan(
                    text: ' · scadenza ${formatData(f.scadenza)}',
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
              ],
            ),
            style: piccolo,
          ),
        ),
        if (url != null)
          Padding(
            padding: const EdgeInsets.only(left: 4),
            child: Icon(Icons.open_in_new, size: 14, color: tema.colorScheme.primary),
          ),
      ],
    );
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: url == null || Uri.tryParse(url) == null
          ? contenuto
          : Tooltip(
              message: url,
              waitDuration: ritardoSuggerimento,
              child: InkWell(
                onTap: () => launchUrl(Uri.parse(url), webOnlyWindowName: '_blank'),
                child: contenuto,
              ),
            ),
    );
  }
}
