import 'package:flutter/material.dart';

import '../../stato/configurazione_voci.dart';
import '../../util/download.dart';
import '../../util/formati.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';

/// Amministrazione → Organizzazione → Dati per gli atti. Arancio nella barra finché manca un dato chiesto dai modelli
/// attivi (common/configurazione_voci.py).
///
/// Dati dell'ente usati da tutti i modelli e carta intestata. Modelli, specificità e
/// checklist si gestiscono in "Modelli e checklist".
class DatiAttiPage extends StatefulWidget {
  const DatiAttiPage({super.key});

  @override
  State<DatiAttiPage> createState() => _DatiAttiPageState();
}

class _DatiAttiPageState extends State<DatiAttiPage> {
  late Future<Map<String, dynamic>> _ente;
  final Map<String, TextEditingController> _valori = {};
  final _piva = TextEditingController();
  bool _salvataggio = false;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _piva.dispose();
    for (final c in _valori.values) {
      c.dispose();
    }
    super.dispose();
  }

  void _carica() {
    final api = apiDi(context);
    setState(() {
      _ente = api.get('/api/v1/ente').then((v) {
        final dati = v as Map<String, dynamic>;
        final valori = Map<String, dynamic>.from(dati['valori'] as Map);
        _piva.text = '${dati['partita_iva'] ?? ''}';
        for (final c in List<Map<String, dynamic>>.from(dati['campi'] as List)) {
          _valori.putIfAbsent(c['nome'] as String, TextEditingController.new).text =
              valori[c['nome']]?.toString() ?? '';
        }
        return dati;
      });
    });
  }

  Future<void> _salvaDati() async {
    setState(() => _salvataggio = true);
    try {
      await apiDi(context).put('/api/v1/ente', {
        'valori': {for (final e in _valori.entries) e.key: e.value.text.trim()},
        'partita_iva': _piva.text.trim(),
      });
      if (!mounted) return;
      mostraMessaggio(context, 'Dati dell\'ente salvati');
      ConfigurazioneVoci.istanza.carica(apiDi(context), aggiorna: true); // l'arancio della scheda
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _salvataggio = false);
    }
  }

  Future<void> _salvaFormato(String formato) async {
    try {
      await apiDi(context).put('/api/v1/ente', {'formato_documenti': formato});
      if (!mounted) return;
      mostraMessaggio(context, 'Formato dei documenti: .$formato');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _caricaCarta() async {
    final file = await scegliFile(formatiTesto); // il DOCX lo converte in ODT l'API
    if (file == null || !mounted) return;
    try {
      await apiDi(context).postMultipart(
        '/api/v1/ente/carta-intestata',
        campi: {},
        campoFile: 'file',
        bytes: file.bytes,
        nomeFile: file.name,
      );
      if (!mounted) return;
      mostraMessaggio(context, 'Carta intestata caricata');
      _carica();
      ConfigurazioneVoci.istanza.carica(apiDi(context), aggiorna: true);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _eliminaCarta() async {
    if (!await conferma(context, 'Togliere la carta intestata?',
        'I documenti useranno l\'impaginazione semplice predefinita.')) {
      return;
    }
    if (!mounted) return;
    try {
      await apiDi(context).delete('/api/v1/ente/carta-intestata');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListView(padding: const EdgeInsets.all(16), children: [
      Caricamento<Map<String, dynamic>>(
        future: _ente,
        riprova: _carica,
        builder: (context, ente) {
          final campi = List<Map<String, dynamic>>.from(ente['campi'] as List);
          final segnaposto = List<String>.from(ente['segnaposto_carta'] as List)
              .map((s) => '{{$s}}')
              .join(', ');
          final unita = [for (final s in (ente['segnaposto_unita'] as List? ?? const [])) '{{$s}}'].join(', ');
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Sezione(
              titolo: 'Formato dei documenti',
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                const Text('Per i documenti che AURA scrive da sola nella cartella del contratto (dichiarazioni di conflitto di '
                    'interessi, modulo RUP). Negli atti il formato si sceglie ogni volta.'),
                const SizedBox(height: 12),
                SegmentedButton<String>(
                  key: const Key('formato-documenti'),
                  segments: [
                    for (final f in (ente['formati_documenti'] as List? ?? const ['docx', 'odt', 'pdf']))
                      ButtonSegment(value: '$f', label: Text(switch ('$f') { 'docx' => 'Word (.docx)', 'pdf' => 'PDF', _ => 'LibreOffice (.odt)' })),
                  ],
                  selected: {'${ente['formato_documenti'] ?? 'docx'}'},
                  onSelectionChanged: (v) => _salvaFormato(v.first),
                ),
              ]),
            ),
            Sezione(
              titolo: 'Dati dell\'ente',
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                const Text('Dati che si ripetono in tutti gli atti (delibere di programmazione, '
                    'luogo, sezione del TAR...). Negli atti sono proposti in automatico e '
                    'l\'utente può comunque modificarli. Vanno aggiornati a ogni nuovo esercizio.'),
                const SizedBox(height: 12),
                if (campi.isEmpty) const Text('Nessun modello attivo richiede dati dell\'ente.'),
                Wrap(spacing: 16, runSpacing: 12, children: [
                  SizedBox(
                    width: 360,
                    child: TextField(
                      key: const Key('partita-iva-ente'),
                      controller: _piva,
                      decoration: const InputDecoration(
                        labelText: 'Partita IVA dell\'ente',
                        helperText: 'Riconosce le fatture intestate ad altri (Contabilità → Fatture) e compila i moduli di Energia',
                        helperMaxLines: 3,
                      ),
                    ),
                  ),
                  for (final c in campi)
                    if (c['nome'] != 'partita_iva')
                    SizedBox(
                      width: 360,
                      child: TextField(
                        controller: _valori.putIfAbsent(c['nome'] as String, TextEditingController.new),
                        decoration: InputDecoration(
                          labelText: c['etichetta'] as String,
                          helperText: c['aiuto'] as String?,
                          helperMaxLines: 3,
                        ),
                      ),
                    ),
                ]),
                const SizedBox(height: 12),
                Align(
                  alignment: Alignment.centerLeft,
                  child: FilledButton.icon(
                    onPressed: _salvataggio ? null : _salvaDati,
                    icon: const Icon(Icons.save),
                    label: const Text('Salva i dati dell\'ente'),
                  ),
                ),
              ]),
            ),
            Sezione(
              titolo: 'Carta intestata',
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Text('Documento ODT o DOCX (convertito in ODT al caricamento) con logo e impaginazione dell\'ente, con i segnaposto '
                    '$segnaposto nei punti in cui inserire le quattro parti dell\'atto: se non ci sono, AURA li mette in fondo. '
                    'Una carta sola vale per tutte le unità operative: i segnaposto $unita prendono i dati di quella '
                    'dell\'affidamento (Strutture organizzative), anche a piè di pagina. '
                    'Senza carta intestata i documenti sono su un foglio senza intestazione.'),
                const SizedBox(height: 8),
                Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  Text(ente['carta_intestata'] == null
                      ? 'Nessuna carta intestata caricata.'
                      : 'In uso: ${ente['carta_intestata']}'),
                  OutlinedButton.icon(
                    onPressed: _caricaCarta,
                    icon: const Icon(Icons.upload_file),
                    label: const Text('Carica .odt o .docx'),
                  ),
                  if (ente['carta_intestata'] != null) ...[
                    OutlinedButton.icon(
                      onPressed: () => salvaFile(apiDi(context), '/api/v1/ente/carta-intestata',
                          ente['carta_intestata'] as String),
                      icon: const Icon(Icons.download),
                      label: const Text('Scarica'),
                    ),
                    TextButton(onPressed: _eliminaCarta, child: const Text('Togli')),
                  ],
                ]),
              ]),
            ),
          ]);
        },
      ),
    ]);
  }
}
