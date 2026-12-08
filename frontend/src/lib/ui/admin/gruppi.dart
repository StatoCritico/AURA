import 'package:flutter/material.dart';

import '../../stato/configurazione_voci.dart';
import '../../stato/voci_menu.dart';
import '../colori_voci.dart';
import '../comuni.dart';
import 'ente_accesso.dart' show etichettaRuolo;

/// Permesso di una voce del menu: icona, nome, colore e spiegazione (legenda). I colori sono
/// quelli dei pulsanti dei menu (colori_voci.dart, 8/12/2026): Usa blu, Mostra verde, Inattivo
/// grigio; l'arancio è riservato alle funzioni non configurate.
const permessiGruppi = {
  'usa': (Icons.check_circle, 'Usa', ColoriVoci.usa, 'la funzione si vede e si usa per intero'),
  'mostra': (Icons.visibility_outlined, 'Mostra', ColoriVoci.mostra,
      'si vede in consultazione (filtri, ricerche e viste), senza modifiche né esportazioni'),
  'inattivo': (Icons.block, 'Inattivo', ColoriVoci.inattivo, 'la voce non compare'),
};

/// Una voce principale con schede di permessi diversi (viola: non è uno dei colori dei pulsanti).
const _misto = (Icons.tonality, 'Misto', Color(0xFF6A3D9A), 'le schede della voce hanno permessi diversi');

/// Segno arancio accanto al nome di una voce non configurata (colori_voci.dart), con il
/// suggerimento che rimanda al «?» della voce.
Widget _segnoNonConfigurata(String chiave) => Padding(
      padding: const EdgeInsets.only(left: 4),
      child: Tooltip(
        message: 'Funzione non ancora configurata: il «?» della voce dice che cosa configurare e dove',
        child: Icon(Icons.build_circle_outlined, key: Key('non-configurata-$chiave'), size: 16,
            color: ColoriVoci.nonConfigurata, semanticLabel: 'non configurata'),
      ),
    );

/// AURA – Amministrazione → Gruppi: tabella con i gruppi in colonna e le voci del menu in riga.
/// Ogni voce del menu verticale (riga principale) si espande nelle schede della sua barra
/// orizzontale (righe secondarie; il pulsante «Guida» non è una funzione e non c'è). Ogni cella
/// vale Usa, Mostra o Inattivo e si cambia dal menu a tendina della cella, con salvataggio
/// immediato; cambiando la riga principale il valore va a tutte le sue schede per quel gruppo, e
/// se le schede hanno valori diversi la cella principale mostra «Misto». Le voci vengono
/// dall'API (common/gruppi.py), uguali a [vociMenu].
///
/// Gruppi: se ne aggiungono e se ne eliminano (colonne). Admin ha sempre tutto «Usa» e non si
/// elimina; Visitatori (il gruppo dei nuovi utenti) non si elimina; un gruppo con utenti si
/// elimina dicendo dove spostarli (proposto Visitatori). Ogni gruppo ha anche i ruoli interni di
/// atti-pa che ne derivano (redattore, controllore...), modificabili tranne che per Admin e
/// Visitatori.
class GruppiPage extends StatefulWidget {
  const GruppiPage({super.key});

  @override
  State<GruppiPage> createState() => _GruppiPageState();
}

class _GruppiPageState extends State<GruppiPage> {
  late Future<Map<String, dynamic>> _dati;
  final Set<String> _inInvio = {}; // "gruppo:voce" in salvataggio
  final Set<String> _aperte = {}; // voci principali espanse

  static const _larghezzaVoce = 260.0;
  static const _larghezzaGruppo = 140.0;

  @override
  void initState() {
    super.initState();
    _carica();
    ConfigurazioneVoci.istanza.addListener(_suConfigurazione);
  }

  void _suConfigurazione() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    ConfigurazioneVoci.istanza.removeListener(_suConfigurazione);
    super.dispose();
  }

  void _carica() => setState(() {
        _dati = apiDi(context).get('/api/v1/amministrazione/gruppi').then((v) => v as Map<String, dynamic>);
      });

  /// Voci dall'API; con un'API precedente (senza `principale`) quelle di [vociMenu].
  static List<VocePermessi> _voci(Map<String, dynamic> d) {
    final elenco = (d['voci'] as List? ?? const []).cast<Map<String, dynamic>>();
    if (elenco.isEmpty || !elenco.first.containsKey('principale')) return vociMenu;
    return [
      for (final v in elenco) VocePermessi(v['chiave'] as String, v['etichetta'] as String, v['principale'] as String?),
    ];
  }

  /// Permesso della voce per il gruppo: per una principale con schede quello comune alle schede,
  /// o 'misto'.
  static String _permesso(Map<String, dynamic> g, VocePermessi voce, List<VocePermessi> schede) {
    final voci = g['voci'] as Map;
    if (schede.isEmpty) return voci[voce.chiave] as String? ?? 'mostra';
    final valori = {for (final s in schede) voci[s.chiave] as String? ?? 'mostra'};
    return valori.length == 1 ? valori.single : 'misto';
  }

  Future<void> _imposta(Map<String, dynamic> g, VocePermessi voce, List<VocePermessi> schede, String valore) async {
    final voci = g['voci'] as Map;
    final toccate = schede.isEmpty ? [voce.chiave] : [for (final s in schede) s.chiave];
    final prima = {for (final k in toccate) k: voci[k]};
    final chiave = '${g['id']}:${voce.chiave}';
    setState(() {
      for (final k in toccate) {
        voci[k] = valore; // subito a video; se il server rifiuta si torna indietro
      }
      _inInvio.add(chiave);
    });
    try {
      final r = await apiDi(context).put('/api/v1/amministrazione/gruppi/${g['id']}', {
        'voci': {voce.chiave: valore},
      });
      if (mounted && r is Map && r['voci'] is Map) setState(() => voci.addAll(r['voci'] as Map));
    } catch (e) {
      if (mounted) {
        setState(() => voci.addAll(prima));
        mostraErrore(context, e);
      }
    } finally {
      if (mounted) setState(() => _inInvio.remove(chiave));
    }
  }

  Future<void> _ruoli(Map<String, dynamic> g, List<String> tutti) async {
    final scelti = <String>{...List<String>.from(g['ruoli'] as List)};
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => StatefulBuilder(
        builder: (c, aggiorna) => AlertDialog(
          title: Text('Ruoli interni di ${g['nome']}'),
          content: SizedBox(
            width: 440,
            child: SingleChildScrollView(
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                const Text('Funzioni di atti-pa che gli utenti del gruppo possono svolgere (redazione e '
                    'controllo degli atti, trasparenza, anticorruzione, performance). Si applicano subito '
                    'a tutti gli utenti del gruppo.'),
                for (final r in tutti)
                  if (r != 'ADMIN')
                    CheckboxListTile(
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      title: Text(etichettaRuolo(r)),
                      value: scelti.contains(r),
                      onChanged: (v) => aggiorna(() => v == true ? scelti.add(r) : scelti.remove(r)),
                    ),
              ]),
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
            FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Salva')),
          ],
        ),
      ),
    );
    if (ok != true || !mounted) return;
    try {
      await apiDi(context).put('/api/v1/amministrazione/gruppi/${g['id']}', {'ruoli': scelti.toList()});
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _nome({Map<String, dynamic>? g}) async {
    final nome = TextEditingController(text: g?['nome'] as String? ?? '');
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(g == null ? 'Nuovo gruppo' : 'Rinomina ${g['nome']}'),
        content: SizedBox(
          width: 380,
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            TextField(
              controller: nome,
              autofocus: true,
              decoration: const InputDecoration(labelText: 'Nome del gruppo'),
              onSubmitted: (_) => Navigator.pop(c, true),
            ),
            if (g == null)
              const Padding(
                padding: EdgeInsets.only(top: 12),
                child: Text('Il gruppo nasce con Strumenti a «Usa», Archivi e Amministrazione a «Inattivo», '
                    'il resto a «Mostra» e senza ruoli interni: poi si personalizza nella tabella.'),
              ),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Salva')),
        ],
      ),
    );
    final testo = nome.text.trim();
    nome.dispose();
    if (ok != true || testo.isEmpty || !mounted) return;
    try {
      if (g == null) {
        await apiDi(context).post('/api/v1/amministrazione/gruppi', {'nome': testo});
      } else {
        await apiDi(context).put('/api/v1/amministrazione/gruppi/${g['id']}', {'nome': testo});
      }
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// Eliminazione: senza utenti basta la conferma; con utenti si sceglie dove spostarli
  /// (proposto Visitatori; non Admin: gli amministratori si nominano uno per uno in Utenti).
  Future<void> _elimina(Map<String, dynamic> g, List<Map<String, dynamic>> gruppi) async {
    final utenti = g['utenti'] as int? ?? 0;
    String? destinazione;
    if (utenti == 0) {
      if (!await conferma(context, 'Eliminare il gruppo ${g['nome']}?', 'Il gruppo non ha utenti.')) return;
    } else {
      final possibili = [for (final x in gruppi) if (x['id'] != g['id'] && x['codice'] != 'ADMIN') x];
      destinazione = (possibili.where((x) => x['codice'] == 'VISITATORI').firstOrNull ?? possibili.firstOrNull)?['id']
          as String?;
      final ok = await showDialog<bool>(
        context: context,
        builder: (c) => StatefulBuilder(
          builder: (c, aggiorna) => AlertDialog(
            title: Text('Eliminare il gruppo ${g['nome']}?'),
            content: SizedBox(
              width: 420,
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(utenti == 1
                    ? 'Il gruppo ha un utente: scegli in quale gruppo spostarlo. Ne prenderà permessi e ruoli interni.'
                    : 'Il gruppo ha $utenti utenti: scegli in quale gruppo spostarli. Ne prenderanno permessi e ruoli '
                        'interni.'),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  initialValue: destinazione,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Sposta gli utenti in'),
                  items: [
                    for (final x in possibili)
                      DropdownMenuItem(value: x['id'] as String, child: Text(x['nome'] as String)),
                  ],
                  onChanged: (v) => aggiorna(() => destinazione = v),
                ),
              ]),
            ),
            actions: [
              TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
              FilledButton(
                onPressed: destinazione == null ? null : () => Navigator.pop(c, true),
                child: const Text('Sposta ed elimina'),
              ),
            ],
          ),
        ),
      );
      if (ok != true) return;
    }
    if (!mounted) return;
    try {
      final query = destinazione == null ? '' : '?sposta_in=${Uri.encodeQueryComponent(destinazione!)}';
      await apiDi(context).delete('/api/v1/amministrazione/gruppi/${g['id']}$query');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// Controllo compatto della cella: icona e nome del permesso; un clic apre il menu a tendina
  /// con i tre valori.
  Widget _cella(Map<String, dynamic> g, VocePermessi voce, List<VocePermessi> schede) {
    final permesso = _permesso(g, voce, schede);
    final (icona, testo, colore, _) = permessiGruppi[permesso] ?? _misto;
    final bloccato = g['bloccato'] == true;
    final inInvio = _inInvio.contains('${g['id']}:${voce.chiave}');
    final principale = voce.isPrincipale;
    final aspetto = Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        // fondo appena tinto: il testo resta sopra 4,5:1 anche sulle righe principali (8/12/2026)
        color: colore.withValues(alpha: bloccato ? 0.03 : 0.06),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: colore.withValues(alpha: 0.5)),
      ),
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        Icon(icona, size: 16, color: colore),
        const SizedBox(width: 4),
        Text(testo, style: TextStyle(fontSize: 12, color: colore, fontWeight: principale ? FontWeight.w600 : null)),
        if (bloccato)
          Icon(Icons.lock_outline, size: 12, color: colore)
        else if (inInvio)
          const SizedBox(width: 12, height: 12, child: CircularProgressIndicator(strokeWidth: 1.5))
        else
          Icon(Icons.arrow_drop_down, size: 16, color: colore),
      ]),
    );
    final compatto = FittedBox(fit: BoxFit.scaleDown, child: aspetto);
    final descrizione = '${g['nome']}, ${voce.etichetta}: $testo';
    if (bloccato) {
      return Tooltip(
        message: '$testo (fisso per ${g['nome']})',
        child: Semantics(label: descrizione, child: compatto),
      );
    }
    return PopupMenuButton<String>(
      key: Key('cella-${g['codice']}-${voce.chiave}'),
      tooltip: principale && schede.isNotEmpty
          ? '$descrizione – la scelta vale per tutte le schede di ${voce.etichetta}'
          : '$descrizione – clic per cambiare',
      enabled: !inInvio,
      initialValue: permesso == 'misto' ? null : permesso,
      onSelected: (v) => _imposta(g, voce, schede, v),
      itemBuilder: (_) => [
        for (final e in permessiGruppi.entries)
          PopupMenuItem(
            value: e.key,
            child: Row(children: [
              Icon(e.value.$1, size: 18, color: e.value.$3),
              const SizedBox(width: 8),
              Text(e.value.$2),
            ]),
          ),
      ],
      child: Semantics(button: true, label: descrizione, excludeSemantics: true, child: compatto),
    );
  }

  Widget _intestazioneGruppo(Map<String, dynamic> g, List<Map<String, dynamic>> gruppi, List<String> ruoli) {
    final tema = Theme.of(context);
    final ruoliFissi = g['ruoli_fissi'] == true || (g['ruoli_fissi'] == null && g['bloccato'] == true);
    final eliminabile = g['eliminabile'] as bool? ?? (g['predefinito'] != true && g['bloccato'] != true);
    final ruoliGruppo = List<String>.from(g['ruoli'] as List? ?? const []);
    return Column(mainAxisSize: MainAxisSize.min, children: [
      Row(mainAxisSize: MainAxisSize.min, children: [
        Flexible(
          child: Text(g['nome'] as String,
              key: Key('gruppo-${g['codice']}'),
              textAlign: TextAlign.center,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontWeight: FontWeight.bold)),
        ),
        PopupMenuButton<String>(
          key: Key('azioni-${g['codice']}'),
          tooltip: 'Azioni sul gruppo ${g['nome']}',
          child: const Padding(padding: EdgeInsets.all(4), child: Icon(Icons.more_vert, size: 18)),
          onSelected: (v) => switch (v) {
            'rinomina' => _nome(g: g),
            'ruoli' => _ruoli(g, ruoli),
            _ => _elimina(g, gruppi),
          },
          itemBuilder: (_) => [
            PopupMenuItem(value: 'rinomina', enabled: !ruoliFissi, child: const Text('Rinomina')),
            PopupMenuItem(value: 'ruoli', enabled: !ruoliFissi, child: const Text('Ruoli interni…')),
            PopupMenuItem(
              value: 'elimina',
              enabled: eliminabile,
              child: Text(eliminabile ? 'Elimina il gruppo…' : 'Elimina (non si può: gruppo di sistema)'),
            ),
          ],
        ),
      ]),
      Text('${g['utenti']} utenti', style: tema.textTheme.bodySmall),
      Tooltip(
        message: g['codice'] == 'ADMIN'
            ? 'Ruoli interni: tutti (amministratore dell\'ente)'
            : ruoliGruppo.isEmpty
                ? 'Ruoli interni: nessuno'
                : 'Ruoli interni: ${ruoliGruppo.map(etichettaRuolo).join(', ')}',
        child: Text(
          g['codice'] == 'ADMIN' ? 'tutti i ruoli' : '${ruoliGruppo.length} ruoli',
          style: tema.textTheme.bodySmall?.copyWith(color: tema.colorScheme.onSurfaceVariant),
        ),
      ),
    ]);
  }

  Widget _riga(Widget voce, List<Widget> celle, {Color? sfondo, Key? key, double altezza = 44}) => Container(
        key: key,
        color: sfondo,
        child: Row(children: [
          SizedBox(width: _larghezzaVoce, child: voce),
          for (final c in celle)
            SizedBox(
              width: _larghezzaGruppo,
              height: altezza,
              child: Center(child: Padding(padding: const EdgeInsets.symmetric(horizontal: 4), child: c)),
            ),
        ]),
      );

  @override
  Widget build(BuildContext context) {
    return Caricamento<Map<String, dynamic>>(
      future: _dati,
      riprova: _carica,
      builder: (context, d) {
        final tema = Theme.of(context);
        final voci = _voci(d);
        final principali = [for (final v in voci) if (v.isPrincipale) v];
        List<VocePermessi> schede(VocePermessi p) => [for (final v in voci) if (v.principale == p.chiave) v];
        final conSchede = [for (final p in principali) if (schede(p).isNotEmpty) p.chiave];
        final gruppi = (d['gruppi'] as List).cast<Map<String, dynamic>>();
        final ruoli = List<String>.from(d['ruoli'] as List? ?? const []);
        final righe = <Widget>[
          _riga(
            Padding(
              padding: const EdgeInsets.all(8),
              child: Text('Voce del menu', style: tema.textTheme.titleSmall),
            ),
            [for (final g in gruppi) _intestazioneGruppo(g, gruppi, ruoli)],
            altezza: 100,
          ),
          const Divider(height: 1),
          for (final p in principali) ...[
            _riga(
              key: Key('riga-${p.chiave}'),
              sfondo: tema.colorScheme.surfaceContainerLow,
              InkWell(
                onTap: schede(p).isEmpty
                    ? null
                    : () => setState(() => _aperte.contains(p.chiave) ? _aperte.remove(p.chiave) : _aperte.add(p.chiave)),
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 10),
                  child: Row(children: [
                    if (schede(p).isEmpty)
                      const SizedBox(width: 24)
                    else
                      Icon(_aperte.contains(p.chiave) ? Icons.expand_more : Icons.chevron_right, size: 20,
                          semanticLabel: _aperte.contains(p.chiave) ? 'Comprimi' : 'Espandi'),
                    const SizedBox(width: 4),
                    Flexible(
                      child: Text(
                        schede(p).isEmpty ? p.etichetta : '${p.etichetta} (${schede(p).length})',
                        style: const TextStyle(fontWeight: FontWeight.w600),
                      ),
                    ),
                    // la voce o, finché le schede sono chiuse, una delle sue schede
                    if (!ConfigurazioneVoci.istanza.configurata(p.chiave) ||
                        schede(p).any((s) => !ConfigurazioneVoci.istanza.configurata(s.chiave)))
                      _segnoNonConfigurata(p.chiave),
                  ]),
                ),
              ),
              [for (final g in gruppi) _cella(g, p, schede(p))],
            ),
            if (_aperte.contains(p.chiave))
              for (final s in schede(p))
                _riga(
                  key: Key('riga-${s.chiave}'),
                  Padding(
                    padding: const EdgeInsets.only(left: 36, right: 8),
                    child: Row(children: [
                      Flexible(child: Text(s.etichetta, overflow: TextOverflow.ellipsis)),
                      if (!ConfigurazioneVoci.istanza.configurata(s.chiave)) _segnoNonConfigurata(s.chiave),
                    ]),
                  ),
                  [for (final g in gruppi) _cella(g, s, const [])],
                ),
            const Divider(height: 1),
          ],
        ];
        return ListView(padding: const EdgeInsets.all(16), children: [
          Sezione(
            titolo: 'Gruppi e permessi sulle voci del menu',
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Text('Ogni utente fa parte di un solo gruppo (Amministrazione → Utenti). Nelle colonne i '
                  'gruppi, nelle righe le voci del menu verticale: aprile per vedere le schede della loro '
                  'barra. Il valore scelto su una voce vale per tutte le sue schede; «Misto» vuol dire che '
                  'le schede hanno valori diversi. Le modifiche si salvano subito e valgono dal prossimo '
                  'accesso (o ricaricamento della pagina) degli utenti del gruppo. Admin ha sempre tutto.'),
              const SizedBox(height: 8),
              Wrap(spacing: 16, runSpacing: 4, children: [
                for (final (icona, nome, colore, spiegazione) in [
                  ...permessiGruppi.values,
                  _misto,
                  (Icons.build_circle_outlined, 'Arancio', ColoriVoci.nonConfigurata,
                      'accanto al nome: funzione non ancora configurata (vedi il «?» della voce)'),
                ])
                  Row(mainAxisSize: MainAxisSize.min, children: [
                    Icon(icona, size: 16, color: colore),
                    const SizedBox(width: 4),
                    Text('$nome: $spiegazione'),
                  ]),
              ]),
              const SizedBox(height: 8),
              Wrap(spacing: 8, runSpacing: 8, children: [
                FilledButton.icon(
                  onPressed: () => _nome(),
                  icon: const Icon(Icons.group_add_outlined),
                  label: const Text('Nuovo gruppo'),
                ),
                OutlinedButton.icon(
                  onPressed: () => setState(() => _aperte.addAll(conSchede)),
                  icon: const Icon(Icons.unfold_more),
                  label: const Text('Espandi tutto'),
                ),
                OutlinedButton.icon(
                  onPressed: () => setState(_aperte.clear),
                  icon: const Icon(Icons.unfold_less),
                  label: const Text('Comprimi tutto'),
                ),
              ]),
            ]),
          ),
          Card(
            child: SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.all(8),
              child: SizedBox(
                width: _larghezzaVoce + _larghezzaGruppo * gruppi.length,
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: righe),
              ),
            ),
          ),
        ]);
      },
    );
  }
}
