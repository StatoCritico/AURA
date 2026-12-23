import 'package:flutter/material.dart';

import '../comuni.dart';
import 'procedimento_api.dart';

/// Procedimento → Protocollo: stato del collegamento, ricerca di un numero e gli strumenti del server MCP «protocollo».
class ProtocolloProcedimento extends StatefulWidget {
  const ProtocolloProcedimento({super.key, this.contrattoId});

  final String? contrattoId;

  @override
  State<ProtocolloProcedimento> createState() => _ProtocolloProcedimentoState();
}

class _ProtocolloProcedimentoState extends State<ProtocolloProcedimento> {
  late Future<Map<String, dynamic>> _stato = _leggi();
  final _numero = TextEditingController();
  final _anno = TextEditingController(text: '${DateTime.now().year}');
  Map<String, dynamic>? _esito;
  bool _occupato = false;

  Future<Map<String, dynamic>> _leggi() async => await apiDi(context).get('${ProcedimentoApi.protocollo}/stato') as Map<String, dynamic>;

  @override
  void dispose() {
    _numero.dispose();
    _anno.dispose();
    super.dispose();
  }

  Future<void> _cerca() async {
    setState(() {
      _occupato = true;
      _esito = null;
    });
    try {
      final e = await apiDi(context).get('${ProcedimentoApi.protocollo}/cerca', query: {'anno': _anno.text.trim(), 'numero': _numero.text.trim()});
      if (mounted) setState(() => _esito = e as Map<String, dynamic>);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _stato,
        riprova: () => setState(() {
              _stato = _leggi();
            }),
        builder: (context, s) {
          final tema = Theme.of(context);
          final attivo = s['attivo'] == true;
          final reg = _esito?['registrazione'] as Map<String, dynamic>?;
          final lettere = (_esito?['corrispondenza'] as List? ?? const []).cast<Map<String, dynamic>>();
          return ListView(padding: const EdgeInsets.all(12), children: [
            Sezione(
              titolo: 'Collegamento',
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Row(children: [
                  Icon(attivo ? Icons.check_circle : Icons.link_off, color: attivo ? tema.colorScheme.primary : tema.colorScheme.outline),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(attivo
                        ? 'Collegato al protocollo, in sola lettura'
                        : 'Non collegato. Lo attiva l\'amministratore in Archivi → Server MCP → Protocollo; intanto la corrispondenza si ricostruisce dalle cartelle.'),
                  ),
                ]),
                if (s['ultimo_giro'] != null) Text('Ultimo aggiornamento: ${dataOra(s['ultimo_giro'])}'),
                if (s['messaggio'] != null) Text('${s['messaggio']}', style: s['errore'] == true ? TextStyle(color: tema.colorScheme.error) : null),
                if (s['scambi'] != null)
                  Text('Scambi ricostruiti: ${s['scambi']}. Trovati nel protocollo: ${s['trovati_nel_protocollo']}; '
                      'non trovati: ${s['non_trovati']}; con dati diversi: ${s['non_concordanti']}.'),
              ]),
            ),
            Sezione(
              titolo: 'Cerca un protocollo',
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                const Text('Cerca in tutto il protocollo e fra le lettere dei tuoi contratti. Ogni ricerca resta registrata.'),
                const SizedBox(height: 8),
                Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.end, children: [
                  SizedBox(
                      width: 160,
                      child: TextField(
                          controller: _numero,
                          keyboardType: TextInputType.number,
                          decoration: const InputDecoration(labelText: 'Numero'),
                          onSubmitted: (_) => _cerca())),
                  SizedBox(
                      width: 100,
                      child: TextField(
                          controller: _anno,
                          keyboardType: TextInputType.number,
                          decoration: const InputDecoration(labelText: 'Anno'),
                          onSubmitted: (_) => _cerca())),
                  FilledButton.icon(onPressed: _occupato ? null : _cerca, icon: const Icon(Icons.search), label: const Text('Cerca')),
                ]),
                if (_esito != null) ...[
                  const SizedBox(height: 8),
                  if (_esito!['avviso'] != null) Text('${_esito!['avviso']}'),
                  if (reg != null)
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      leading: Icon(versoDi(reg['verso']).$2, semanticLabel: versoDi(reg['verso']).$1),
                      title: Text(reg['riservato'] == true ? 'Registrazione riservata' : '${reg['oggetto'] ?? 'Senza oggetto'}'),
                      subtitle: Text([
                        'prot. ${reg['protocollo']} del ${formatData(reg['data'])}',
                        ...(reg['corrispondenti'] as List).map((c) => '$c'),
                        if (lettere.isEmpty) 'non è collegata a un contratto',
                      ].join(' · ')),
                    ),
                  for (final l in lettere)
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      leading: const Icon(Icons.folder_open),
                      title: Text('${l['contratto']}'),
                      subtitle: Text('${l['oggetto'] ?? 'Senza oggetto'} · ${l['data_testo'] ?? 'senza data'}'),
                      onTap: () => apriLettera(context, l),
                    ),
                ],
              ]),
            ),
            Sezione(
              titolo: 'Che cosa sa fare l\'assistente con il protocollo',
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                const Text('Strumenti del server MCP «Protocollo», tutti in sola lettura. Si usano dalla chat dell\'assistente.'),
                for (final x in (s['strumenti'] as List).cast<Map<String, dynamic>>())
                  ListTile(
                    dense: true,
                    contentPadding: EdgeInsets.zero,
                    leading: const Icon(Icons.build_circle_outlined),
                    title: Text('${x['titolo']}'),
                    subtitle: Text('${x['descrizione']}'),
                  ),
              ]),
            ),
          ]);
        },
      );
}
