import 'dart:async';

import 'package:flutter/material.dart';

import '../../stato/percorso.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';

/// Monitoraggio normativo nella scheda Archivi → Aggiornamenti (progettazione/aura_monitoraggio.md):
/// sottoschede «Fonti» (il pannello esistente), «Temi sorvegliati» e «I miei avvisi normativi».
/// API: /api/v1/monitoraggio (api/src/routers/monitoraggio.py).
class AggiornamentiSchede extends StatelessWidget {
  const AggiornamentiSchede({super.key, required this.fonti});

  /// Il pannello delle fonti aggiornate (AggiornamentiPanel di archivi_page.dart).
  final Widget fonti;

  @override
  Widget build(BuildContext context) => DefaultTabController(
        length: 3,
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const BarraNelPercorso(
            nomi: ['Fonti', 'Temi sorvegliati', 'I miei avvisi normativi'],
            child: TabBar(isScrollable: true, tabAlignment: TabAlignment.start, tabs: [
              Tab(icon: Icon(Icons.sync, size: 18), text: 'Fonti'),
              Tab(icon: Icon(Icons.topic_outlined, size: 18), text: 'Temi sorvegliati'),
              Tab(icon: Icon(Icons.notifications_outlined, size: 18), text: 'I miei avvisi normativi'),
            ]),
          ),
          Expanded(child: TabBarView(children: [fonti, const TemiSorvegliatiPanel(), const AvvisiNormativiPanel()])),
        ]),
      );
}

const _base = '/api/v1/monitoraggio';

/// Esito di una classificazione: testo e colore.
(String, Color) _classificazione(BuildContext context, Map<String, dynamic> n) => switch (n['materiale']) {
      true => ('materiale', Colors.orange.shade800),
      false => ('non materiale', Colors.green.shade700),
      _ => ('da valutare', Theme.of(context).colorScheme.outline),
    };

// --- Temi sorvegliati -------------------------------------------------------------------------

/// Temi sorvegliati: articoli e atti collegati (URN) e parole chiave per cercare atti nuovi su
/// Normattiva. Il giro periodico (di predefinito ogni 7 giorni) raccoglie le novità, il modello
/// linguistico interno le classifica «materiale» o «non materiale» e gli iscritti ricevono il
/// riepilogo. La classificazione si corregge qui.
class TemiSorvegliatiPanel extends StatefulWidget {
  const TemiSorvegliatiPanel({super.key});

  @override
  State<TemiSorvegliatiPanel> createState() => _TemiSorvegliatiPanelState();
}

class _TemiSorvegliatiPanelState extends State<TemiSorvegliatiPanel> {
  late Future<Map<String, dynamic>> _dati;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  void _carica() {
    setState(() {
      _dati = apiDi(context).get('$_base/temi').then((v) {
        final dati = v as Map<String, dynamic>;
        final temi = (dati['temi'] as List).cast<Map<String, dynamic>>();
        // temi in attesa del giro («Controlla ora»): si ricarica fra 15 secondi
        _timer?.cancel();
        if (temi.any((t) => t['da_controllare'] == true && t['attivo'] == true)) {
          _timer = Timer(const Duration(seconds: 15), () {
            if (mounted) _carica();
          });
        }
        return dati;
      });
    });
  }

  Future<void> _esegui(Future<void> Function() azione, {String? fatto}) async {
    try {
      await azione();
      if (mounted && fatto != null) mostraMessaggio(context, fatto);
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _modulo([Map<String, dynamic>? t]) async {
    final nome = TextEditingController(text: t?['nome'] as String? ?? '');
    final descrizione = TextEditingController(text: t?['descrizione'] as String? ?? '');
    final parole = TextEditingController(text: t?['parole_chiave'] as String? ?? '');
    final frequenza = TextEditingController(text: '${t?['frequenza_giorni'] ?? 7}');
    final norme = TextEditingController(text: [
      for (final n in (t?['norme'] as List? ?? const []).cast<Map<String, dynamic>>())
        n['articolo'] == null ? n['urn'] as String : '${n['urn']}~art${n['articolo']}',
    ].join('\n'));
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(t == null ? 'Nuovo tema sorvegliato' : 'Modifica tema'),
        content: SizedBox(
          width: 600,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              TextField(
                  controller: nome,
                  decoration: const InputDecoration(labelText: 'Nome', helperText: 'es. Revisione prezzi')),
              TextField(
                controller: descrizione,
                minLines: 1,
                maxLines: 3,
                decoration: const InputDecoration(
                    labelText: 'Descrizione',
                    helperText: 'cosa interessa all\'ufficio: aiuta a decidere se una novità è materiale',
                    helperMaxLines: 2),
              ),
              TextField(
                controller: norme,
                minLines: 2,
                maxLines: 6,
                decoration: const InputDecoration(
                  labelText: 'Articoli e atti collegati (URN, uno per riga)',
                  helperText: 'es. urn:nir:stato:decreto.legislativo:2023-03-31;36~art60 per un articolo, senza ~art… '
                      'per l\'atto intero. Collega solo atti verificati (Atti → Libreria normativa).',
                  helperMaxLines: 3,
                ),
              ),
              TextField(
                controller: parole,
                minLines: 1,
                maxLines: 4,
                decoration: const InputDecoration(
                    labelText: 'Parole chiave (una ricerca per riga)',
                    helperText: 'cercate su Normattiva tra gli atti pubblicati dopo l\'ultimo giro',
                    helperMaxLines: 2),
              ),
              TextField(
                controller: frequenza,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(labelText: 'Ogni quanti giorni', helperText: 'da 1 a 90 (settimanale: 7)'),
              ),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: Text(t == null ? 'Crea' : 'Salva')),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    String? vuoto(TextEditingController c) => c.text.trim().isEmpty ? null : c.text.trim();
    final corpo = {
      'nome': nome.text.trim(),
      'descrizione': vuoto(descrizione),
      'parole_chiave': vuoto(parole),
      'frequenza_giorni': int.tryParse(frequenza.text.trim()) ?? 7,
      'norme': [
        for (final riga in norme.text.split('\n'))
          if (riga.trim().isNotEmpty) {'urn': riga.trim()},
      ],
    };
    final api = apiDi(context);
    await _esegui(() async {
      if (t == null) {
        await api.post('$_base/temi', corpo);
      } else {
        await api.put('$_base/temi/${t['id']}', corpo);
      }
    }, fatto: t == null ? 'Tema creato: lo segui tu; il primo giro è al prossimo orario previsto' : 'Tema salvato');
  }

  Future<void> _elimina(Map<String, dynamic> t) async {
    if (!await conferma(context, 'Eliminare il tema «${t['nome']}»?', 'Si perdono le iscrizioni e lo storico delle novità.')) {
      return;
    }
    if (!mounted) return;
    final api = apiDi(context);
    await _esegui(() async => api.delete('$_base/temi/${t['id']}'));
  }

  Future<void> _correggi(Map<String, dynamic> n, bool materiale) async {
    final api = apiDi(context);
    await _esegui(() async => api.put('$_base/novita/${n['id']}', {'materiale': materiale}),
        fatto: 'Classificazione corretta: ${materiale ? 'materiale' : 'non materiale'}');
  }

  Future<void> _tutteLeNovita(Map<String, dynamic> t) async {
    await showDialog<void>(
      context: context,
      builder: (c) => _NovitaDialog(tema: t, correggi: _correggi),
    );
    if (mounted) _carica();
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _carica,
        builder: (context, dati) {
          final temi = (dati['temi'] as List).cast<Map<String, dynamic>>();
          return ListView(padding: const EdgeInsets.all(16), children: [
            Sezione(
              titolo: 'Temi sorvegliati',
              azioni: [
                IconButton(tooltip: 'Ricarica', onPressed: _carica, icon: const Icon(Icons.refresh)),
                AzioneModifica(child: FilledButton.tonalIcon(
                    onPressed: () => _modulo(), icon: const Icon(Icons.add), label: const Text('Nuovo tema'))),
                ScaricaTabella.mappe(titolo: 'Temi sorvegliati', elenco: temi, colonne: {
                  'Tema': 'nome', 'Descrizione': 'descrizione', 'Attivo': 'attivo', 'Frequenza (giorni)': 'frequenza_giorni',
                  'Parole chiave': 'parole_chiave', 'Norme collegate': (t) => [for (final n in t['norme'] as List) n['citazione']].join('; '),
                  'Ultimo giro': 'ultimo_giro', 'Esito': 'ultimo_esito', 'Iscritti': 'iscritti',
                }),
              ],
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('Per ogni tema AURA controlla, con la frequenza scelta (dalle ${dati['ora_giro'] ?? '05:00'}), '
                    'i nuovi testi degli articoli collegati, gli atti collegati aggiornati su Normattiva e gli atti '
                    'nuovi trovati con le parole chiave. Il modello linguistico interno classifica ogni novità come '
                    '«materiale» o «non materiale»: gli iscritti ricevono un riepilogo con le novità materiali e '
                    'un elenco compatto delle altre. Se Normattiva non risponde il riepilogo lo dice e il periodo '
                    'viene ricontrollato al giro successivo.'),
                if (dati['avviso_classificazione'] case final String avviso) ...[
                  const SizedBox(height: 8),
                  Text(avviso, style: TextStyle(color: Theme.of(context).colorScheme.error)),
                ],
              ]),
            ),
            if (temi.isEmpty)
              const Padding(
                padding: EdgeInsets.all(24),
                child: Center(
                  child: Text('Nessun tema. Esempi per l\'ufficio tecnico: codice dei contratti e allegati, revisione '
                      'prezzi, prestazione energetica degli edifici, prevenzione incendi, sicurezza nei cantieri. '
                      'Collega gli articoli e gli atti già verificati.', textAlign: TextAlign.center),
                ),
              ),
            for (final t in temi) _tema(context, t),
          ]);
        },
      );

  Widget _tema(BuildContext context, Map<String, dynamic> t) {
    final tema = Theme.of(context);
    final attivo = t['attivo'] == true;
    final iscritto = t['iscritto'] == true;
    final (testoEsito, colore) = switch (t['ultimo_esito'] as String?) {
      'OK' => ('controllato', Colors.green.shade700),
      'FONTE_NON_RAGGIUNTA' => ('fonte non raggiunta: nessuna verifica fatta', tema.colorScheme.error),
      'ERRORE' => ('non riuscito', tema.colorScheme.error),
      _ => ('mai controllato', tema.colorScheme.outline),
    };
    final api = apiDi(context);
    final norme = (t['norme'] as List).cast<Map<String, dynamic>>();
    final novita = (t['ultime_novita'] as List).cast<Map<String, dynamic>>();
    return Sezione(
      titolo: '${t['nome']}${attivo ? '' : ' (sospeso)'}',
      azioni: [
        // iscriversi è personale: basta poter vedere la scheda
        TextButton.icon(
          onPressed: () => _esegui(
              () async => iscritto
                  ? api.delete('$_base/temi/${t['id']}/iscrizione')
                  : api.post('$_base/temi/${t['id']}/iscrizione'),
              fatto: iscritto ? 'Non segui più il tema' : 'Riceverai il riepilogo del tema'),
          icon: Icon(iscritto ? Icons.notifications_active : Icons.notifications_none),
          label: Text(iscritto ? 'Segui' : 'Iscriviti'),
        ),
        AzioneModifica(child: OutlinedButton.icon(
          onPressed: !attivo || t['da_controllare'] == true
              ? null
              : () => _esegui(() async => api.post('$_base/temi/${t['id']}/controlla'),
                  fatto: 'Giro del tema in coda: esito entro qualche minuto'),
          icon: const Icon(Icons.manage_search),
          label: Text(t['da_controllare'] == true && attivo ? 'In coda…' : 'Controlla ora'),
        )),
        AzioneModifica(child: IconButton(tooltip: 'Modifica', onPressed: () => _modulo(t), icon: const Icon(Icons.edit_outlined))),
        Tooltip(
          message: attivo ? 'Attivo' : 'Sospeso',
          child: AzioneModifica(child: Switch(
              value: attivo, onChanged: (v) => _esegui(() async => api.put('$_base/temi/${t['id']}', {'attivo': v})))),
        ),
        AzioneModifica(child: IconButton(tooltip: 'Elimina', onPressed: () => _elimina(t), icon: const IconaElimina())),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (t['descrizione'] case final String d when d.isNotEmpty) Text(d),
        if (norme.isNotEmpty) ...[
          const SizedBox(height: 4),
          Text('Collegati:', style: tema.textTheme.labelLarge),
          for (final n in norme) SelectableText('· ${n['citazione']}  –  ${n['link']}', style: tema.textTheme.bodySmall),
        ],
        if (t['parole_chiave'] case final String p when p.trim().isNotEmpty)
          Text('Parole chiave: ${p.split('\n').where((x) => x.trim().isNotEmpty).join('; ')}'),
        const SizedBox(height: 6),
        Wrap(spacing: 16, runSpacing: 4, children: [
          Text('Ogni ${t['frequenza_giorni']} giorni'),
          Text('Ultimo giro: ${t['ultimo_giro'] == null ? '—' : formatData(t['ultimo_giro'])} · $testoEsito',
              style: TextStyle(color: colore)),
          Text('${t['iscritti']} iscritti${iscritto ? ' (anche tu)' : ''}'),
        ]),
        if (t['ultimo_messaggio'] case final String m when m.isNotEmpty)
          Text(m, style: tema.textTheme.bodySmall),
        if (novita.isNotEmpty) ...[
          const Divider(),
          Row(children: [
            Expanded(child: Text('Ultime novità', style: tema.textTheme.labelLarge)),
            TextButton(onPressed: () => _tutteLeNovita(t), child: const Text('Tutte le novità')),
          ]),
          for (final n in novita) _RigaNovita(novita: n, correggi: _correggi),
        ],
      ]),
    );
  }
}

/// Una novità con la classificazione, la motivazione e la correzione («Usa»).
class _RigaNovita extends StatelessWidget {
  const _RigaNovita({required this.novita, required this.correggi});

  final Map<String, dynamic> novita;
  final Future<void> Function(Map<String, dynamic>, bool) correggi;

  @override
  Widget build(BuildContext context) {
    final n = novita;
    final (testo, colore) = _classificazione(context, n);
    final chi = n['classificata_da'] == 'UTENTE' ? ' (corretta)' : '';
    return ExpansionTile(
      tilePadding: EdgeInsets.zero,
      dense: true,
      leading: Tooltip(message: testo, child: Icon(Icons.circle, size: 12, color: colore)),
      title: Text('${n['tipo_testo']}: ${n['titolo']}'),
      subtitle: Text([
        if (n['data'] != null) formatData(n['data']),
        '$testo$chi',
        if (n['motivazione'] case final String m when m.isNotEmpty) m,
      ].join(' · ')),
      trailing: AzioneModifica(child: PopupMenuButton<bool>(
        tooltip: 'Correggi la classificazione',
        icon: const Icon(Icons.rule),
        onSelected: (v) => correggi(n, v),
        itemBuilder: (c) => const [
          PopupMenuItem(value: true, child: Text('È materiale')),
          PopupMenuItem(value: false, child: Text('Non è materiale')),
        ],
      )),
      childrenPadding: const EdgeInsets.only(left: 16, bottom: 8),
      expandedCrossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (n['urn'] case final String u) SelectableText(u, style: Theme.of(context).textTheme.bodySmall),
        if (n['dettaglio'] case final String d when d.isNotEmpty)
          SelectableText(d, style: const TextStyle(fontFamily: 'monospace', fontSize: 12)),
      ],
    );
  }
}

/// Tutte le novità di un tema (le ultime 100), con la correzione.
class _NovitaDialog extends StatefulWidget {
  const _NovitaDialog({required this.tema, required this.correggi});

  final Map<String, dynamic> tema;
  final Future<void> Function(Map<String, dynamic>, bool) correggi;

  @override
  State<_NovitaDialog> createState() => _NovitaDialogState();
}

class _NovitaDialogState extends State<_NovitaDialog> {
  late Future<Map<String, dynamic>> _dati;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  void _carica() {
    setState(() {
      _dati = apiDi(context).get('$_base/temi/${widget.tema['id']}/novita').then((v) => v as Map<String, dynamic>);
    });
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text('Novità del tema «${widget.tema['nome']}»'),
        content: SizedBox(
          width: 760,
          height: 520,
          child: Caricamento<Map<String, dynamic>>(
            future: _dati,
            riprova: _carica,
            builder: (context, dati) {
              final novita = (dati['novita'] as List).cast<Map<String, dynamic>>();
              if (novita.isEmpty) return const Center(child: Text('Nessuna novità registrata.'));
              return ListView(children: [
                Align(
                  alignment: Alignment.centerRight,
                  child: ScaricaTabella.mappe(titolo: 'Novità ${widget.tema['nome']}', elenco: novita, colonne: {
                    'Tipo': 'tipo_testo', 'Titolo': 'titolo', 'Data': 'data', 'Classificazione': (n) => _classificazione(context, n.cast()).$1,
                    'Classificata da': 'classificata_da', 'Motivazione': 'motivazione', 'URN': 'urn', 'Dettaglio': 'dettaglio',
                  }),
                ),
                for (final n in novita)
                  _RigaNovita(
                    novita: n,
                    correggi: (x, v) async {
                      await widget.correggi(x, v);
                      if (mounted) _carica();
                    },
                  ),
              ]);
            },
          ),
        ),
        actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi'))],
      );
}

// --- I miei avvisi normativi ------------------------------------------------------------------

/// Gli avvisi dell'utente: articoli cambiati citati nei suoi atti (come autore o RUP del contratto)
/// e riepiloghi dei temi che segue; preferenza «ricevi avvisi normativi». Dati personali: niente
/// [AzioneModifica], li gestisce anche chi ha solo «Mostra».
class AvvisiNormativiPanel extends StatefulWidget {
  const AvvisiNormativiPanel({super.key});

  @override
  State<AvvisiNormativiPanel> createState() => _AvvisiNormativiPanelState();
}

class _AvvisiNormativiPanelState extends State<AvvisiNormativiPanel> {
  late Future<Map<String, dynamic>> _dati;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  void _carica() {
    setState(() {
      _dati = apiDi(context).get('$_base/avvisi').then((v) => v as Map<String, dynamic>);
    });
  }

  Future<void> _esegui(Future<void> Function() azione, {String? fatto}) async {
    try {
      await azione();
      if (mounted && fatto != null) mostraMessaggio(context, fatto);
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _carica,
        builder: (context, dati) {
          final avvisi = (dati['avvisi'] as List).cast<Map<String, dynamic>>();
          final preferenze = Map<String, dynamic>.from(dati['preferenze'] as Map? ?? const {});
          final api = apiDi(context);
          return ListView(padding: const EdgeInsets.all(16), children: [
            Sezione(
              titolo: 'I miei avvisi normativi',
              azioni: [
                // finestra del menu dell'utente: vale il permesso sulla Home
                ScaricaTabella.mappe(titolo: 'I miei avvisi normativi', voce: 'home', elenco: avvisi, colonne: const {
                  'Data': 'created_at', 'Oggetto': 'oggetto', 'Tipo': 'tipo', 'Letto il': 'letto_il', 'Testo': 'testo',
                }, limite: 50, tutte: () async => ((await api.get('$_base/avvisi', query: {'righe': 'tutte'}) as Map)['avvisi'] as List).cast<Map>()),
                IconButton(tooltip: 'Ricarica', onPressed: _carica, icon: const Icon(Icons.refresh)),
                TextButton.icon(
                  onPressed: (dati['da_leggere'] as int? ?? 0) == 0
                      ? null
                      : () => _esegui(() async => api.post('$_base/avvisi/letti'), fatto: 'Avvisi segnati come letti'),
                  icon: const Icon(Icons.done_all),
                  label: const Text('Segna tutti come letti'),
                ),
              ],
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                const Text('Quando l\'aggiornamento notturno trova un nuovo testo di un articolo citato nei tuoi atti '
                    '(di cui sei autore o RUP del contratto) ricevi un avviso, uno per giro, con le differenze tra '
                    'vecchio e nuovo testo. Qui trovi anche i riepiloghi dei temi sorvegliati che segui.'),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Ricevi avvisi normativi'),
                  subtitle: const Text('Email e avviso nella Home quando cambia una norma citata nei tuoi atti'),
                  value: preferenze['avvisi_normativi'] != false,
                  onChanged: (v) => _esegui(() async => api.put('$_base/preferenze', {'avvisi_normativi': v}),
                      fatto: v ? 'Riceverai gli avvisi normativi' : 'Non riceverai più gli avvisi normativi'),
                ),
              ]),
            ),
            if (avvisi.isEmpty)
              const Padding(padding: EdgeInsets.all(24), child: Center(child: Text('Nessun avviso.'))),
            for (final a in avvisi)
              Card(
                margin: const EdgeInsets.only(bottom: 8),
                child: ExpansionTile(
                  leading: Icon(a['tipo'] == 'TEMI' ? Icons.topic_outlined : Icons.gavel,
                      color: a['letto_il'] == null ? Theme.of(context).colorScheme.primary : null),
                  title: Text(a['oggetto'] as String,
                      style: TextStyle(fontWeight: a['letto_il'] == null ? FontWeight.bold : FontWeight.normal)),
                  subtitle: Text('${formatData(a['created_at'])}${a['letto_il'] == null ? ' · da leggere' : ''}'),
                  onExpansionChanged: (aperto) {
                    // segnato come letto senza ricaricare (la scheda resta aperta)
                    if (aperto && a['letto_il'] == null) {
                      api.post('$_base/avvisi/${a['id']}/letto').then((_) {
                        if (mounted) setState(() => a['letto_il'] = DateTime.now().toIso8601String());
                      }, onError: (Object e) {
                        if (mounted) mostraErrore(this.context, e);
                      });
                    }
                  },
                  childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                  expandedCrossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    SelectableText(a['testo'] as String, style: const TextStyle(fontFamily: 'monospace', fontSize: 12)),
                  ],
                ),
              ),
          ]);
        },
      );
}
