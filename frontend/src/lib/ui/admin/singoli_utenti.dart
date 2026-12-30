import 'package:flutter/material.dart';

import '../../stato/voci_menu.dart';
import '../../stato/percorso.dart';
import '../comuni.dart';
import '../scarica_tabella.dart';
import 'gruppi.dart' show SegnoMacro, permessiGruppi;
import 'tre_colonne.dart';

/// AURA – Amministrazione → Organizzazione → Gruppi → «Singoli utenti» (21/12/2026): permessi personali voce per voce. Per ogni
/// utente e ogni scheda del menu c'è «Da gruppo» (predefinito: vale il permesso del suo gruppo) oppure Usa, Mostra,
/// Inattivo, che sovrascrivono il gruppo solo per quella voce e quell'utente. Nel gruppo Admin tutto è «Usa» e non
/// ci sono permessi personali. Le modifiche si salvano subito e valgono dal prossimo accesso (o ricaricamento) dell'utente.
class SingoliUtentiPage extends StatefulWidget {
  const SingoliUtentiPage({super.key});

  @override
  State<SingoliUtentiPage> createState() => _SingoliUtentiPageState();
}

const daGruppo = 'gruppo';

class _SingoliUtentiPageState extends State<SingoliUtentiPage> {
  late Future<List<Map<String, dynamic>>> _utenti;
  final _cerca = TextEditingController();
  String? _scelto;
  Future<Map<String, dynamic>>? _voci;
  final Set<String> _inInvio = {};

  @override
  void initState() {
    super.initState();
    _utenti = apiDi(context).get('/api/v1/amministrazione/utenti').then((v) => (v as List).cast<Map<String, dynamic>>());
  }

  @override
  void dispose() {
    _cerca.dispose();
    super.dispose();
  }

  void _scegli(String id) => setState(() {
        _scelto = id;
        _voci = apiDi(context).get('/api/v1/amministrazione/utenti/$id/voci').then((v) => v as Map<String, dynamic>);
      });

  Future<void> _imposta(Map<String, dynamic> dati, List<String> chiavi, String valore) async {
    final voci = dati['voci'] as Map;
    setState(() => _inInvio.addAll(chiavi));
    try {
      final r = await apiDi(context).put('/api/v1/amministrazione/utenti/$_scelto/voci', {
        'voci': {for (final k in chiavi) k: valore},
      });
      if (mounted && r is Map<String, dynamic>) {
        setState(() {
          voci.addAll(r['voci'] as Map);
          (dati['effettivi'] as Map).addAll(r['effettivi'] as Map);
        });
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _inInvio.removeAll(chiavi));
    }
  }

  @override
  Widget build(BuildContext context) {
    return Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      SizedBox(
        width: 320,
        child: Column(children: [
          Padding(
            padding: const EdgeInsets.all(12),
            child: TextField(
              controller: _cerca,
              decoration: const InputDecoration(prefixIcon: Icon(Icons.search), hintText: 'Cerca utente', isDense: true),
              onChanged: (_) => setState(() {}),
            ),
          ),
          Expanded(
            child: FutureBuilder<List<Map<String, dynamic>>>(
              future: _utenti,
              builder: (context, s) {
                if (s.hasError) return Center(child: Text('Utenti non disponibili: ${s.error}'));
                if (!s.hasData) return const Center(child: CircularProgressIndicator());
                final q = _cerca.text.trim().toLowerCase();
                final utenti = [
                  for (final u in s.data!)
                    if (q.isEmpty || '${u['nome_completo'] ?? ''} ${u['username']}'.toLowerCase().contains(q)) u,
                ];
                return ListView(children: [
                  Align(alignment: Alignment.centerRight, child: scaricaUtenti('Utenti', utenti)),
                  for (final u in utenti)
                    ListTile(
                      key: Key('utente-${u['username']}'),
                      dense: true,
                      selected: u['id'] == _scelto,
                      title: Text((u['nome_completo'] as String?)?.isNotEmpty == true ? u['nome_completo'] : u['username']),
                      subtitle: Text('${u['username']}${u['attivo'] == false ? ' · non attivo' : ''}'),
                      onTap: () => _scegli(u['id'] as String),
                    ),
                ]);
              },
            ),
          ),
        ]),
      ),
      const VerticalDivider(width: 1),
      Expanded(
        child: _voci == null
            ? const Center(child: Text('Scegli un utente: per ogni voce «Da gruppo» o un permesso solo suo'))
            : FutureBuilder<Map<String, dynamic>>(
                future: _voci,
                builder: (context, s) {
                  if (s.hasError) return Center(child: Text('Permessi non disponibili: ${s.error}'));
                  if (!s.hasData) return const Center(child: CircularProgressIndicator());
                  return _tabella(s.data!);
                },
              ),
      ),
    ]);
  }

  Widget _tabella(Map<String, dynamic> dati) {
    final tema = Theme.of(context);
    final voci = dati['voci'] as Map;
    final delGruppo = dati['del_gruppo'] as Map;
    final bloccato = dati['bloccato'] == true;
    final gruppo = (dati['gruppo'] as Map)['nome'];
    final principali = [for (final v in vociMenu) if (v.principale == null && !vociSempre.contains(v.chiave)) v];
    List<VocePermessi> schedeDi(VocePermessi p) => [for (final v in vociMenu) if (v.principale == p.chiave) v];

    Widget scelta(List<String> chiavi) {
      // la riga «Macro» segue la scelta sulla voce ma non la fa diventare «Misto»
      final contano = chiavi.length == 1 ? chiavi : [for (final k in chiavi) if (!vociSoloMacro.contains(k)) k];
      final valori = {for (final k in contano) voci[k] as String? ?? daGruppo};
      final valore = valori.length == 1 ? valori.single : null;
      final inInvio = chiavi.any(_inInvio.contains);
      String nome(String p) => permessiGruppi[p]?.$2 ?? p;
      final delG = {for (final k in contano) delGruppo[k] as String? ?? 'mostra'};
      return SizedBox(
        width: 260,
        child: DropdownButton<String>(
          key: Key('personale-${chiavi.length == 1 ? chiavi.single : chiavi.first.split('.').first}'),
          isExpanded: true,
          value: valore,
          hint: const Text('Misto'),
          onChanged: bloccato || inInvio ? null : (v) => v == null ? null : _imposta(dati, chiavi, v),
          items: [
            DropdownMenuItem(
              value: daGruppo,
              child: Text('Da gruppo (${delG.length == 1 ? nome(delG.single) : 'misto'})',
                  style: TextStyle(color: tema.colorScheme.onSurfaceVariant)),
            ),
            for (final e in permessiGruppi.entries)
              DropdownMenuItem(
                value: e.key,
                child: Row(children: [
                  Icon(e.value.$1, size: 16, color: e.value.$3),
                  const SizedBox(width: 6),
                  Text(e.value.$2),
                ]),
              ),
          ],
        ),
      );
    }

    return ListView(padding: const EdgeInsets.all(16), children: [
      Row(children: [
        Expanded(
          child: Text('${(dati['utente'] as Map)['nome_completo'] ?? (dati['utente'] as Map)['username']} – gruppo $gruppo',
              style: tema.textTheme.titleMedium),
        ),
        ScaricaTabella(
          titolo: 'Permessi di ${(dati['utente'] as Map)['username']}',
          compatto: true,
          intestazioni: const ['Voce', 'Scheda', 'Permesso personale', 'Permesso del gruppo'],
          righe: () {
            String nome(Object? p) => p == null || p == daGruppo ? 'Da gruppo' : permessiGruppi[p]?.$2 ?? '$p';
            return [
              for (final p in principali)
                for (final v in schedeDi(p).isEmpty ? [p] : schedeDi(p))
                  [p.etichetta, v == p ? null : v.etichetta, nome(voci[v.chiave]), nome(delGruppo[v.chiave] ?? 'mostra')],
            ];
          },
        ),
      ]),
      const SizedBox(height: 4),
      Text(
        bloccato
            ? 'Nel gruppo Admin tutte le voci sono «Usa»: non ci sono permessi personali.'
            : '«Da gruppo» (predefinito) segue il gruppo; Usa, Mostra o Inattivo valgono solo per questo utente e prevalgono '
                'sul gruppo. La scelta sulla voce principale vale per tutte le sue schede. Valgono dal prossimo accesso.',
      ),
      const SizedBox(height: 12),
      for (final p in principali) ...[
        Builder(builder: (context) {
          final schede = schedeDi(p);
          final chiavi = schede.isEmpty ? [p.chiave] : [for (final s in schede) s.chiave];
          return Row(children: [
            Expanded(child: Text(p.etichetta, style: const TextStyle(fontWeight: FontWeight.w600))),
            scelta(chiavi),
          ]);
        }),
        for (final s in schedeDi(p))
          Padding(
            padding: const EdgeInsets.only(left: 24),
            child: Row(children: [
              Expanded(
                child: Row(children: [
                  Flexible(child: Text(s.etichetta)),
                  if (s.rigaMacro || s.chiave == 'strumenti.macro') ...[const SizedBox(width: 4), const SegnoMacro()],
                ]),
              ),
              scelta([s.chiave]),
            ]),
          ),
        const Divider(height: 12),
      ],
    ]);
  }
}

/// Amministrazione → Organizzazione → Gruppi con le due sottoschede: la matrice dei gruppi e i permessi dei singoli utenti.
class GruppiEUtentiPage extends StatelessWidget {
  const GruppiEUtentiPage({super.key, required this.gruppi});

  final Widget gruppi;

  @override
  Widget build(BuildContext context) {
    return DefaultTabController(
      length: 2,
      child: Column(children: [
        const BarraNelPercorso(
          nomi: ['Gruppi', 'Singoli utenti'],
          child: TabBar(isScrollable: true, tabAlignment: TabAlignment.start, tabs: [
            Tab(text: 'Gruppi'),
            Tab(key: Key('sottoscheda-singoli-utenti'), text: 'Singoli utenti'),
          ]),
        ),
        Expanded(
          child: TabBarView(physics: const NeverScrollableScrollPhysics(), children: [gruppi, const SingoliUtentiPage()]),
        ),
      ]),
    );
  }
}
