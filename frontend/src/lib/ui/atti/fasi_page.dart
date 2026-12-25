import 'package:flutter/material.dart';

import '../../stato/auth_state.dart';
import '../comuni.dart';
import '../scarica_tabella.dart';
import 'gruppi_fasi.dart';

/// Scheda "Fasi" della voce Atti (AURA): le fasi del contratto 00-99 (v06), che corrispondono alle
/// sottocartelle della cartella di ogni contratto nell'archivio (es. "01 Programmazione").
/// L'amministratore le aggiunge, modifica, disattiva ed elimina; gli altri le consultano.
/// Le fasi sono divise in gruppi di primo livello espandibili per intervallo di codice
/// (gruppi_fasi.dart: solo presentazione, le cartelle non cambiano).
class FasiPage extends StatefulWidget {
  const FasiPage({super.key, required this.utente});

  final Utente utente;

  @override
  State<FasiPage> createState() => _FasiPageState();
}

class _FasiPageState extends State<FasiPage> {
  late Future<List<Map<String, dynamic>>> _fasi;

  bool get _admin => widget.utente.isAdmin;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  void _carica() {
    setState(() {
      _fasi = apiDi(context)
          .get('/api/v1/fasi', query: {'tutte': _admin.toString()})
          .then((v) => (v as List).cast<Map<String, dynamic>>());
    });
  }

  Future<void> _modifica([Map<String, dynamic>? fase]) async {
    final fatto = await showDialog<bool>(context: context, builder: (_) => _FinestraFase(fase: fase));
    if (fatto == true) _carica();
  }

  Future<void> _elimina(Map<String, dynamic> f) async {
    if (!await conferma(context, 'Eliminare la fase ${f['codice']}?',
        'La cartella nell\'archivio non viene toccata. Se la fase è usata da qualche atto, disattivala.')) {
      return;
    }
    if (!mounted) return;
    try {
      await apiDi(context).delete('/api/v1/fasi/${f['id']}');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _confermaTutte() async {
    if (!await conferma(context, 'Confermare l\'elenco delle fasi?',
        'Le fasi provvisorie diventano definitive così come sono.')) {
      return;
    }
    if (!mounted) return;
    try {
      await apiDi(context).post('/api/v1/fasi/conferma');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Widget _voce(Map<String, dynamic> f) => ListTile(
        leading: CircleAvatar(child: Text(f['codice'] as String)),
        title: Text(f['nome'] as String,
            style: f['attiva'] == true ? null : const TextStyle(decoration: TextDecoration.lineThrough)),
        subtitle: Text([
          'Sottocartella: ${f['nome_sottocartella']}',
          if ((f['descrizione'] as String?)?.isNotEmpty ?? false) f['descrizione'],
          if ((f['bitrix_lavori'] ?? f['bitrix_servizi']) != null)
            'Bitrix24: ${[if (f['bitrix_lavori'] != null) 'Lavori «${f['bitrix_lavori']}»', if (f['bitrix_servizi'] != null) 'Servizi «${f['bitrix_servizi']}»'].join(', ')}',
          ?testoGestione(f),
          if (f['attiva'] != true) 'non attiva',
          if (f['provvisoria'] == true) 'provvisoria',
        ].join('\n')),
        isThreeLine: (f['descrizione'] as String?)?.isNotEmpty ?? false,
        trailing: _admin
            ? Row(mainAxisSize: MainAxisSize.min, children: [
                IconButton(tooltip: 'Modifica', icon: const Icon(Icons.edit), onPressed: () => _modifica(f)),
                IconButton(tooltip: 'Elimina', icon: const IconaElimina(), onPressed: () => _elimina(f)),
              ])
            : null,
      );

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      floatingActionButton: _admin
          ? FloatingActionButton.extended(
              onPressed: () => _modifica(), icon: const Icon(Icons.add), label: const Text('Nuova fase'))
          : null,
      body: Caricamento<List<Map<String, dynamic>>>(
        future: _fasi,
        riprova: _carica,
        builder: (context, fasi) {
          final provvisorie = fasi.any((f) => f['provvisoria'] == true);
          return ListView(padding: const EdgeInsets.fromLTRB(16, 16, 16, 88), children: [
            Text(
              'Ogni contratto ha nell\'archivio una cartella con una sottocartella per fase: gli atti '
              'creati per un contratto si salvano nella sottocartella della fase scelta. I gruppi '
              'servono solo a orientarsi: le cartelle restano quelle delle fasi. Chi elimina gli atti '
              'lo dice la gestione di ogni fase (Amministrativi, RUP del contratto o mista).',
              style: Theme.of(context).textTheme.bodyMedium,
            ),
            if (provvisorie)
              Card(
                color: Theme.of(context).colorScheme.tertiaryContainer,
                child: ListTile(
                  leading: const Icon(Icons.info_outline),
                  title: const Text('Elenco provvisorio'),
                  subtitle: const Text('Le fasi segnate come provvisorie sono una proposta sul ciclo di un '
                      'appalto (D.Lgs. 36/2023): vanno sostituite con l\'elenco reale delle sottocartelle.'),
                  trailing: _admin
                      ? TextButton(onPressed: _confermaTutte, child: const Text('Conferma tutte'))
                      : null,
                ),
              ),
            Align(
              alignment: Alignment.centerRight,
              child: ScaricaTabella(
                titolo: 'Fasi',
                intestazioni: const ['Codice', 'Nome', 'Gruppo', 'Sottocartella', 'Descrizione', 'Bitrix24 Lavori', 'Bitrix24 Servizi', 'Gestione',
                    'Attiva', 'Provvisoria'], // fmt: skip
                righe: () => [
                  for (final (gruppo, elenco) in fasiPerGruppo(fasi))
                    for (final f in elenco)
                      [f['codice'], f['nome'], gruppo?.nome, f['nome_sottocartella'], f['descrizione'], f['bitrix_lavori'], f['bitrix_servizi'],
                        testoGestione(f), f['attiva'], f['provvisoria']],
                ],
              ),
            ),
            for (final (gruppo, elenco) in fasiPerGruppo(fasi))
              GruppoFasiEspandibile(gruppo: gruppo, fasi: elenco, voce: _voce),
          ]);
        },
      ),
    );
  }
}

class _FinestraFase extends StatefulWidget {
  const _FinestraFase({this.fase});

  final Map<String, dynamic>? fase;

  @override
  State<_FinestraFase> createState() => _FinestraFaseState();
}

class _FinestraFaseState extends State<_FinestraFase> {
  late final _codice = TextEditingController(text: widget.fase?['codice'] as String? ?? '');
  late final _nome = TextEditingController(text: widget.fase?['nome'] as String? ?? '');
  late final _sottocartella = TextEditingController(text: widget.fase?['nome_sottocartella'] as String? ?? '');
  late final _descrizione = TextEditingController(text: widget.fase?['descrizione'] as String? ?? '');
  late final _ordine = TextEditingController(text: widget.fase?['ordine']?.toString() ?? '');
  late bool _attiva = widget.fase?['attiva'] as bool? ?? true;
  String? _errore;
  bool _inCorso = false;

  Future<void> _salva() async {
    final ordine = int.tryParse(_ordine.text.trim());
    final corpo = {
      'codice': _codice.text.trim(),
      'nome': _nome.text.trim(),
      'nome_sottocartella': _sottocartella.text.trim().isEmpty ? null : _sottocartella.text.trim(),
      'descrizione': _descrizione.text.trim().isEmpty ? null : _descrizione.text.trim(),
      'ordine': ordine,
      'attiva': _attiva,
    };
    final api = apiDi(context);
    final ok = await salvaDallaFinestra(context, () async {
      if (widget.fase == null) {
        await api.post('/api/v1/fasi', corpo);
      } else {
        await api.put('/api/v1/fasi/${widget.fase!['id']}', corpo);
      }
    }, (errore, inCorso) => setState(() {
          _errore = errore;
          _inCorso = inCorso;
        }));
    if (ok && mounted) Navigator.pop(context, true);
  }

  @override
  Widget build(BuildContext context) {
    return LiberaAllaFine(
      [_codice, _nome, _sottocartella, _descrizione, _ordine],
      child: AlertDialog(
        title: Text(widget.fase == null ? 'Nuova fase' : 'Fase ${widget.fase!['codice']}'),
        content: SizedBox(
          width: 480,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              TextField(
                controller: _codice,
                maxLength: 2,
                decoration: const InputDecoration(labelText: 'Codice (00-99)'),
                keyboardType: TextInputType.number,
              ),
              TextField(controller: _nome, decoration: const InputDecoration(labelText: 'Nome')),
              TextField(
                controller: _sottocartella,
                decoration: const InputDecoration(
                  labelText: 'Nome della sottocartella',
                  helperText: 'Vuoto: codice e nome (es. "01 Programmazione")',
                ),
              ),
              TextField(
                controller: _descrizione,
                decoration: const InputDecoration(labelText: 'Descrizione'),
                maxLines: 3,
                minLines: 1,
              ),
              TextField(
                controller: _ordine,
                decoration: const InputDecoration(labelText: 'Ordine', helperText: 'Vuoto: codice × 10'),
                keyboardType: TextInputType.number,
              ),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Attiva'),
                value: _attiva,
                onChanged: (v) => setState(() => _attiva = v),
              ),
              if (_errore != null)
                Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: _inCorso ? null : () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: _inCorso ? null : _salva, child: const Text('Salva')),
        ],
      ),
    );
  }
}
