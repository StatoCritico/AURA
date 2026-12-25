import 'dart:async';

import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';

/// Monitor convenzioni (Archivi, AURA 29/11/2026): pagine web da sorvegliare (listini, convenzioni,
/// indici mensili). Ogni notte AURA ne confronta il testo con quello del controllo precedente e, se
/// è cambiato, manda un'email ai destinatari con le righe cambiate. «Controlla ora» la verifica
/// entro un minuto. API: /api/v1/archivi/monitor (api/src/routers/archivi.py).
class MonitorConvenzioniPanel extends StatefulWidget {
  const MonitorConvenzioniPanel({super.key});

  @override
  State<MonitorConvenzioniPanel> createState() => _MonitorConvenzioniPanelState();
}

class _MonitorConvenzioniPanelState extends State<MonitorConvenzioniPanel> {
  static const _base = '/api/v1/archivi/monitor';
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
      _dati = apiDi(context).get(_base).then((v) {
        final dati = v as Map<String, dynamic>;
        final pagine = (dati['pagine'] as List).cast<Map<String, dynamic>>();
        // pagine in attesa di controllo: si ricarica fra 10 secondi
        _timer?.cancel();
        if (pagine.any((p) => p['da_controllare'] == true && p['attiva'] == true)) {
          _timer = Timer(const Duration(seconds: 10), () {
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

  Future<void> _modulo([Map<String, dynamic>? p]) async {
    final titolo = TextEditingController(text: p?['titolo'] as String? ?? '');
    final url = TextEditingController(text: p?['url'] as String? ?? '');
    final filtro = TextEditingController(text: p?['filtro'] as String? ?? '');
    final destinatari = TextEditingController(text: p?['destinatari'] as String? ?? '');
    final note = TextEditingController(text: p?['note'] as String? ?? '');
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(p == null ? 'Nuova pagina da sorvegliare' : 'Modifica pagina'),
        content: SizedBox(
          width: 520,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              TextField(
                  controller: titolo,
                  decoration: const InputDecoration(labelText: 'Titolo', helperText: 'es. Listino DEI – indici mensili')),
              TextField(
                  controller: url,
                  decoration: const InputDecoration(labelText: 'Indirizzo della pagina', hintText: 'https://...')),
              TextField(
                controller: filtro,
                decoration: const InputDecoration(
                    labelText: 'Confronta da (facoltativo)',
                    helperText: 'testo della pagina da cui iniziare il confronto, per ignorare date e banner',
                    helperMaxLines: 2),
              ),
              TextField(
                controller: destinatari,
                decoration: const InputDecoration(
                    labelText: 'Avvisa (email)', helperText: 'indirizzi separati da virgola'),
              ),
              TextField(controller: note, minLines: 1, maxLines: 3, decoration: const InputDecoration(labelText: 'Note')),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: Text(p == null ? 'Aggiungi' : 'Salva')),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    String? vuoto(TextEditingController t) => t.text.trim().isEmpty ? null : t.text.trim();
    final corpo = {
      'titolo': titolo.text.trim(),
      'url': url.text.trim(),
      'filtro': vuoto(filtro),
      'destinatari': vuoto(destinatari),
      'note': vuoto(note),
    };
    final api = apiDi(context);
    await _esegui(() async {
      if (p == null) {
        await api.post(_base, corpo);
      } else {
        await api.put('$_base/${p['id']}', corpo);
      }
    }, fatto: p == null ? 'Pagina aggiunta: il primo controllo registra il contenuto attuale' : null);
  }

  Future<void> _elimina(Map<String, dynamic> p) async {
    if (!await conferma(context, 'Smettere di sorvegliare «${p['titolo']}»?', 'La pagina e il suo storico saranno eliminati.')) {
      return;
    }
    if (!mounted) return;
    final api = apiDi(context);
    await _esegui(() async => api.delete('$_base/${p['id']}'));
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _carica,
        builder: (context, dati) {
          final pagine = (dati['pagine'] as List).cast<Map<String, dynamic>>();
          return ListView(padding: const EdgeInsets.all(16), children: [
            Sezione(
              titolo: 'Pagine sorvegliate',
              azioni: [
                IconButton(tooltip: 'Ricarica', onPressed: _carica, icon: const Icon(Icons.refresh)),
                ScaricaTabella.mappe(titolo: 'Pagine sorvegliate', elenco: pagine, colonne: const {
                  'Titolo': 'titolo', 'Indirizzo': 'url', 'Confronto da': 'filtro', 'Avvisa': 'destinatari', 'Attiva': 'attiva',
                  'Ultimo controllo': 'ultimo_controllo', 'Esito': 'ultimo_esito', 'Ultima modifica': 'ultima_modifica', 'Modifiche': 'modifiche',
                  'Errore': 'ultimo_errore', 'Note': 'note',
                }),
                AzioneModifica(child: FilledButton.tonalIcon(
                    onPressed: () => _modulo(), icon: const Icon(Icons.add), label: const Text('Aggiungi pagina'))),
              ],
              child: Text('Ogni notte (dalle ${dati['ora_notturna'] ?? '02:00'}) AURA rilegge le pagine attive e, '
                  'se il testo è cambiato rispetto al controllo precedente (es. un listino che pubblica i nuovi '
                  'indici mensili), manda un\'email ai destinatari con le righe cambiate.'),
            ),
            if (pagine.isEmpty)
              const Padding(
                padding: EdgeInsets.all(24),
                child: Center(child: Text('Nessuna pagina: aggiungi i listini e le convenzioni da tenere d\'occhio.')),
              ),
            for (final p in pagine) _pagina(context, p),
          ]);
        },
      );

  Widget _pagina(BuildContext context, Map<String, dynamic> p) {
    final tema = Theme.of(context);
    final attiva = p['attiva'] == true;
    final esito = p['ultimo_esito'] as String?;
    final (testoEsito, colore) = switch (esito) {
      'CAMBIATA' => ('cambiata', Colors.orange.shade800),
      'INVARIATA' => ('invariata', Colors.green.shade700),
      'PRIMA' => ('contenuto registrato', tema.colorScheme.primary),
      'ERRORE' => ('non raggiungibile', tema.colorScheme.error),
      _ => ('mai controllata', tema.colorScheme.outline),
    };
    final api = apiDi(context);
    return Sezione(
      titolo: p['titolo'] as String,
      azioni: [
        AzioneModifica(child: OutlinedButton.icon(
          onPressed: !attiva || p['da_controllare'] == true
              ? null
              : () => _esegui(() async => api.post('$_base/${p['id']}/controlla'),
                  fatto: 'Controllo in coda: esito entro un minuto'),
          icon: const Icon(Icons.manage_search),
          label: Text(p['da_controllare'] == true && attiva ? 'In coda…' : 'Controlla ora'),
        )),
        AzioneModifica(child: IconButton(tooltip: 'Modifica', onPressed: () => _modulo(p), icon: const Icon(Icons.edit_outlined))),
        Tooltip(
          message: attiva ? 'Attiva: controllata ogni notte' : 'Sospesa',
          child: AzioneModifica(child: Switch(
              value: attiva, onChanged: (v) => _esegui(() async => api.put('$_base/${p['id']}', {'attiva': v})))),
        ),
        AzioneModifica(child: IconButton(tooltip: 'Elimina', onPressed: () => _elimina(p), icon: const IconaElimina())),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        SelectableText(p['url'] as String),
        if (p['filtro'] case final String f when f.isNotEmpty) Text('Confronto da: «$f»'),
        Text('Avvisa: ${p['destinatari'] ?? '— nessuno (solo registro)'}'),
        const SizedBox(height: 6),
        Wrap(spacing: 16, runSpacing: 4, children: [
          Text('Ultimo controllo: ${p['ultimo_controllo'] == null ? '—' : formatData(p['ultimo_controllo'])} · $testoEsito',
              style: TextStyle(color: colore)),
          if (p['ultima_modifica'] != null)
            Text('Ultima modifica: ${formatData(p['ultima_modifica'])} (${p['modifiche']} in tutto)'),
        ]),
        if (esito == 'ERRORE' && p['ultimo_errore'] != null)
          Text(p['ultimo_errore'] as String, style: tema.textTheme.bodySmall?.copyWith(color: tema.colorScheme.error)),
        if (p['differenze'] case final String d when d.isNotEmpty)
          ExpansionTile(
            tilePadding: EdgeInsets.zero,
            title: const Text('Righe cambiate nell\'ultima modifica'),
            children: [
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(8),
                color: tema.colorScheme.surfaceContainerHighest,
                child: SelectableText(d, style: const TextStyle(fontFamily: 'monospace', fontSize: 12)),
              ),
            ],
          ),
      ]),
    );
  }
}
