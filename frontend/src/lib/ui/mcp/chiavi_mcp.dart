import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../comuni.dart';
import '../crediti.dart';
import '../scarica_tabella.dart';

/// AURA come server MCP (progettazione/aura_mcp.md): chiavi personali con cui un client esterno
/// (LibreChat, Claude...) usa gli strumenti di AURA con i permessi dell'utente della chiave.
/// La chiave si vede UNA volta sola, alla creazione; poi restano il nome, l'inizio, l'ultimo uso e
/// la revoca. API: /api/v1/mcp/chiavi e /api/v1/mcp/info.
///
/// Si apre dal menu utente («Chiavi per strumenti MCP», voce da collegare in home_shell.dart) con
/// `mostraChiaviMcp(context)` e da Amministrazione → Organizzazione → Utenti con `mostraChiaviMcp(context, utente: u)`
/// (solo ADMIN: le chiavi di un altro utente).
Future<void> mostraChiaviMcp(BuildContext context, {Map<String, dynamic>? utente}) => showDialog<void>(
  context: context,
  builder: (c) => ChiaviMcpDialog(utente: utente),
);

class ChiaviMcpDialog extends StatefulWidget {
  const ChiaviMcpDialog({super.key, this.utente});

  /// Utente di cui gestire le chiavi (null: l'utente collegato).
  final Map<String, dynamic>? utente;

  @override
  State<ChiaviMcpDialog> createState() => _ChiaviMcpDialogState();
}

class _ChiaviMcpDialogState extends State<ChiaviMcpDialog> {
  late Future<Map<String, dynamic>> _dati;
  final _nome = TextEditingController();
  String? _nuova; // chiave appena creata: si mostra solo ora
  bool _occupato = false;

  String? get _utenteId => widget.utente?['id'] as String?;
  bool get _propria => widget.utente == null;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _nome.dispose();
    super.dispose();
  }

  void _carica() => setState(() {
    _dati = _leggi();
  });

  Future<Map<String, dynamic>> _leggi() async {
    final api = apiDi(context);
    final chiavi = await api.get('/api/v1/mcp/chiavi', query: {'utente_id': ?_utenteId})
        as Map<String, dynamic>;
    // gli strumenti si elencano solo per le proprie chiavi (dipendono dal gruppo dell'utente collegato)
    final info = _propria ? await api.get('/api/v1/mcp/info') as Map<String, dynamic> : null;
    return {...chiavi, 'info': info};
  }

  Future<void> _crea() async {
    final nome = _nome.text.trim();
    if (nome.isEmpty) {
      mostraErrore(context, 'Scrivi un nome per la chiave (es. LibreChat)');
      return;
    }
    setState(() => _occupato = true);
    try {
      final r = await apiDi(context).post('/api/v1/mcp/chiavi', {
        'nome': nome,
        if (_utenteId != null) 'utente_id': _utenteId,
      }) as Map<String, dynamic>;
      _nome.clear();
      _nuova = r['chiave'] as String?;
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _revoca(Map<String, dynamic> k) async {
    final ok = await conferma(context, 'Revocare la chiave «${k['nome']}»?',
        'I client che la usano non potranno più chiamare gli strumenti di AURA. L\'operazione non si annulla.');
    if (!ok || !mounted) return;
    try {
      await apiDi(context).delete('/api/v1/mcp/chiavi/${k['id']}');
      if (mounted) {
        mostraMessaggio(context, 'Chiave revocata');
        _carica();
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _copia(String testo, String messaggio) async {
    await Clipboard.setData(ClipboardData(text: testo));
    if (mounted) mostraMessaggio(context, messaggio);
  }

  @override
  Widget build(BuildContext context) {
    final chi = widget.utente == null
        ? 'Le tue chiavi'
        : 'Chiavi di ${widget.utente!['nome_completo'] ?? widget.utente!['username']}';
    return AlertDialog(
      title: Text('$chi per strumenti MCP'),
      content: SizedBox(
        width: 640,
        child: FutureBuilder<Map<String, dynamic>>(
          future: _dati,
          builder: (context, snap) {
            if (snap.connectionState != ConnectionState.done) {
              return const SizedBox(
                height: 160,
                child: Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso')),
              );
            }
            if (snap.hasError) {
              return Column(mainAxisSize: MainAxisSize.min, children: [
                Semantics(liveRegion: true, child: Text('${snap.error}')),
                TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
              ]);
            }
            return _contenuto(snap.data!);
          },
        ),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi'))],
    );
  }

  Widget _contenuto(Map<String, dynamic> dati) {
    final chiavi = (dati['chiavi'] as List).cast<Map<String, dynamic>>();
    final indirizzo = dati['indirizzo'] as String? ?? '';
    final info = dati['info'] as Map<String, dynamic>?;
    final strumenti = ((info?['strumenti'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final tema = Theme.of(context);
    return SingleChildScrollView(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (dati['attivo'] == false)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Text('Il server MCP di AURA è spento (MCP_SERVER_ATTIVO): le chiavi non funzionano.',
                  style: TextStyle(color: tema.colorScheme.error)),
            ),
          const Text('Con una chiave un programma esterno (LibreChat, Claude, un altro client MCP) usa gli '
              'strumenti di sola lettura di AURA con i permessi di questo utente. Trattala come una password: '
              'non condividerla e revocala quando non serve più.'),
          const SizedBox(height: 8),
          Row(children: [
            Expanded(child: SelectableText('Indirizzo: $indirizzo\nIntestazione: Authorization: Bearer <chiave>')),
            IconButton(
              tooltip: 'Copia l\'indirizzo',
              icon: const Icon(Icons.copy, size: 18),
              onPressed: () => _copia(indirizzo, 'Indirizzo copiato'),
            ),
          ]),
          if (_nuova != null) ...[
            const SizedBox(height: 12),
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: tema.colorScheme.tertiaryContainer,
                borderRadius: BorderRadius.circular(8),
              ),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Semantics(
                  liveRegion: true,
                  child: const Text('Nuova chiave: copiala ora, non sarà più mostrata.',
                      style: TextStyle(fontWeight: FontWeight.bold)),
                ),
                const SizedBox(height: 6),
                Row(children: [
                  Expanded(child: SelectableText(_nuova!, style: const TextStyle(fontFamily: 'monospace'))),
                  IconButton(
                    tooltip: 'Copia la chiave',
                    icon: const Icon(Icons.copy),
                    onPressed: () => _copia(_nuova!, 'Chiave copiata'),
                  ),
                ]),
              ]),
            ),
          ],
          const SizedBox(height: 12),
          Row(children: [
            Expanded(
              child: TextField(
                controller: _nome,
                maxLength: 100,
                decoration: const InputDecoration(
                  labelText: 'Nome della nuova chiave',
                  hintText: 'es. LibreChat, Claude sul mio PC',
                  counterText: '',
                ),
                onSubmitted: (_) => _occupato ? null : _crea(),
              ),
            ),
            const SizedBox(width: 8),
            FilledButton.icon(
              onPressed: _occupato ? null : _crea,
              icon: const Icon(Icons.key),
              label: const Text('Crea chiave'),
            ),
          ]),
          const SizedBox(height: 12),
          Text('Chiavi', style: tema.textTheme.titleSmall),
          if (chiavi.isEmpty) const Padding(padding: EdgeInsets.all(8), child: Text('Nessuna chiave.')),
          for (final k in chiavi)
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              leading: Icon(k['attiva'] == true ? Icons.vpn_key_outlined : Icons.key_off_outlined,
                  semanticLabel: k['attiva'] == true ? 'Attiva' : 'Revocata'),
              title: Text('${k['nome']}  ·  ${k['prefisso']}…'),
              subtitle: Text([
                'creata il ${formatData(k['creata_il'])}${k['creata_da_admin'] == true ? ' dall\'amministratore' : ''}',
                k['ultimo_uso'] == null ? 'mai usata' : 'ultimo uso ${formatData(k['ultimo_uso'])}',
                if (k['revocata_il'] != null) 'revocata il ${formatData(k['revocata_il'])}',
              ].join(' · ')),
              trailing: k['attiva'] == true
                  ? IconButton(
                      tooltip: 'Revoca la chiave',
                      icon: const Icon(Icons.block),
                      onPressed: () => _revoca(k),
                    )
                  : null,
            ),
          if (info != null) ...[
            const SizedBox(height: 12),
            Row(children: [
              Flexible(child: Text('Strumenti che puoi usare (${strumenti.length})', style: tema.textTheme.titleSmall)),
              // le chiavi non si scaricano (nemmeno il prefisso): solo l'elenco degli strumenti
              ScaricaTabella.mappe(titolo: 'Strumenti MCP', voce: 'home', elenco: strumenti, colonne: const {
                'Strumento': 'nome', 'Titolo': 'titolo', 'Descrizione': 'descrizione', 'Esterno': 'esterno',
              }),
            ]),
            const SizedBox(height: 4),
            Text('Al massimo ${(info['limite'] as Map?)?['chiamate']} chiamate ogni '
                '${(info['limite'] as Map?)?['minuti']} minuti per chiave. I calcoli sono di supporto e vanno '
                'verificati; ogni risultato riporta la fonte e la data.'),
            for (final s in strumenti)
              ListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                leading: Icon(s['esterno'] == true ? Icons.public : Icons.build_outlined, size: 18),
                title: Text('${s['titolo']} (${s['nome']})'),
                subtitle: Text(s['descrizione'] as String? ?? '', maxLines: 3, overflow: TextOverflow.ellipsis),
              ),
            const SizedBox(height: 8),
            const CreditiPagina(['normattiva', 'eur-lex', 'openga']),
          ],
        ],
      ),
    );
  }
}
