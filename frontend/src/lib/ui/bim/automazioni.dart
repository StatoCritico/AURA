import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_bim.dart';
import 'comuni_bim.dart';
import 'esito_ids.dart';
import 'stato_bim.dart';

const _statiEsecuzione = {'in_coda': 'In coda', 'in_corso': 'In corso', 'finita': 'Finita', 'errore': 'Con errori'};
const _statiPasso = {'in_corso': 'in corso', 'fatto': 'fatto', 'errore': 'non riuscito', 'saltato': 'non eseguito'};
const _segui = {'': 'Non seguo', 'problemi': 'Avvisami solo con problemi nuovi', 'tutte': 'Avvisami a ogni esecuzione'};

/// BIM → Verifica progetto → Automazioni: che cosa controllare quando arriva una versione nuova di un modello, chi vuole
/// saperlo e il registro delle esecuzioni.
class AutomazioniBim extends StatefulWidget {
  const AutomazioniBim({super.key});

  @override
  State<AutomazioniBim> createState() => _AutomazioniBimState();
}

class _AutomazioniBimState extends State<AutomazioniBim> {
  String? _sede;
  bool _letta = false;
  List<Riga>? _automazioni;
  List<Riga> _registro = const [];
  Object? _errore;
  Timer? _timer;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final sede = context.watch<StatoBim>().sedeId;
    if (sede != _sede || !_letta) {
      _sede = sede;
      _letta = true;
      _automazioni = null;
      _registro = const [];
      _carica();
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _carica() async {
    _timer?.cancel();
    final sede = _sede;
    final api = apiDi(context);
    final query = {'sede_id': ?sede};
    try {
      final a = elencoDi(await api.get('$percorsoBim/automazioni', query: query), 'automazioni');
      final e = elencoDi(await api.get('$percorsoBim/esecuzioni', query: query), 'esecuzioni');
      if (!mounted || sede != _sede) return;
      setState(() {
        _automazioni = a;
        _registro = e;
        _errore = null;
      });
      // solo finché il server sta lavorando
      if (e.any((x) => const {'in_coda', 'in_corso'}.contains(x['stato']))) _timer = Timer(const Duration(seconds: 5), _carica);
    } catch (e) {
      if (mounted && sede == _sede) setState(() => _errore = e);
    }
  }

  Future<void> _fai(Future<void> Function() azione, [String? messaggio]) async {
    try {
      await azione();
      if (!mounted) return;
      if (messaggio != null) mostraMessaggio(context, messaggio);
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _elimina(Riga a) async {
    if (!await conferma(context, 'Eliminare «${a['titolo']}»?', 'I controlli già fatti restano nel registro e fra le verifiche.') || !mounted) return;
    await _fai(() => apiDi(context).delete('$percorsoBim/automazioni/${a['id']}'));
  }

  Future<void> _modulo([Riga? a]) async {
    if (await apriModuloAutomazione(context, a: a) && mounted) _carica();
  }

  static String _suChe(Riga a) => testoDi(a['modello']).isNotEmpty
      ? 'Modello «${a['modello']}»'
      : testoDi(a['sede']).isNotEmpty
          ? 'Tutti i modelli di ${a['sede']}'
          : 'Tutti i modelli dell\'ente';

  static List<String> _passi(Riga a) {
    final p = oggettoDi(a['passi']);
    final nomi = oggettoDi(a['nomi']);
    String titolo(Riga x, String eliminato) => x['titolo'] == null ? eliminato : '«${x['titolo']}»';
    return [
      if (p['confronto'] == true) 'Confronto con la versione precedente',
      for (final m in elencoDi(nomi['matrici']))
        'Interferenze: matrice ${titolo(m, 'eliminata')}${p['solo_cambiati'] == true ? ', solo ciò che è cambiato' : ''}',
      for (final i in elencoDi(nomi['ids'])) 'IDS ${titolo(i, 'eliminato')}',
      if (p['ontologia'] == true) 'Controllo dell\'ontologia',
      if (p['codici'] == true) 'Codici di locali e asset',
      if (a['segnalazioni'] == true) 'Crea una segnalazione per ogni gruppo di interferenze nuove',
    ];
  }

  @override
  Widget build(BuildContext context) {
    final a = _automazioni;
    final tema = Theme.of(context);
    if (a == null) {
      return _errore == null
          ? const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'))
          : RiquadroAvviso(
              icona: Icons.error_outline,
              errore: true,
              titolo: 'Automazioni non lette',
              righe: ['$_errore'],
              azioni: [FilledButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova'))],
            );
    }
    return ListView(padding: const EdgeInsets.fromLTRB(12, 8, 12, 24), children: [
      Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
        AzioneModifica(
          child: FilledButton.icon(
            key: const ValueKey('automazione-nuova'),
            onPressed: _modulo,
            icon: const Icon(Icons.add),
            label: const Text('Nuova automazione'),
          ),
        ),
        IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh), onPressed: _carica),
        ScaricaTabella.mappe(titolo: 'Automazioni BIM', elenco: a, colonne: {
          'Automazione': 'titolo',
          'Vale per': (x) => _suChe(oggettoDi(x)),
          'Controlli': (x) => _passi(oggettoDi(x)).join('; '),
          'Accesa': (x) => x['attiva'] == true ? 'sì' : 'no',
          'Creata da': 'creato_da',
          'Ultima esecuzione': (x) => oggettoDi(x['ultima'])['creato_il'],
        }),
      ]),
      const Padding(
        padding: EdgeInsets.symmetric(vertical: 8),
        child: Text('Quando un modello ha una versione nuova pronta, AURA esegue da sola i controlli scelti qui e li scrive nel registro.'),
      ),
      if (a.isEmpty)
        const Padding(padding: EdgeInsets.all(16), child: Text('Nessuna automazione.', textAlign: TextAlign.center)),
      for (final x in a) _scheda(tema, x),
      const SizedBox(height: 12),
      Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('Registro delle esecuzioni', style: tema.textTheme.titleMedium),
        ScaricaTabella.mappe(titolo: 'Registro delle automazioni BIM', compatto: true, elenco: _registro, limite: 200, colonne: {
          'Quando': 'creato_il',
          'Automazione': 'automazione',
          'Modello': 'modello',
          'Versione': 'versione',
          'Avviata da': (e) => e['origine'] == 'utente' ? e['creato_da'] : 'versione nuova',
          'Stato': (e) => _statiEsecuzione[e['stato']] ?? e['stato'],
          'Problemi': 'problemi',
          'Nuovi': 'nuovi',
          'Controlli': (e) => [for (final p in elencoDi(e['passi'])) '${p['titolo']}: ${p['esito'] ?? _statiPasso[p['stato']]}'].join('; '),
          'Segnalazioni create': (e) => [for (final s in elencoDi(e['segnalazioni'])) s['numero']].join(', '),
        }),
      ]),
      if (_registro.isEmpty) const Padding(padding: EdgeInsets.all(16), child: Text('Ancora nessuna esecuzione.', textAlign: TextAlign.center)),
      for (final e in _registro) _esecuzione(tema, e),
    ]);
  }

  Widget _scheda(ThemeData tema, Riga a) {
    final id = '${a['id']}';
    final api = apiDi(context);
    final ultima = oggettoDi(a['ultima']);
    return Card(
      key: ValueKey('automazione-$id'),
      margin: const EdgeInsets.only(bottom: 8),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 8, 8),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Expanded(child: Text(testoDi(a['titolo']), style: tema.textTheme.titleSmall)),
            AzioneModifica(
              child: Switch(
                key: ValueKey('automazione-accesa-$id'),
                value: a['attiva'] == true,
                onChanged: (v) => _fai(() => api.patch('$percorsoBim/automazioni/$id', {'attiva': v}), v ? 'Automazione accesa' : 'Automazione spenta'),
              ),
            ),
          ]),
          Text('${_suChe(a)}${a['attiva'] == true ? '' : ' · spenta'}'),
          for (final p in _passi(a)) Text('•  $p'),
          if (ultima.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Text('Ultima: ${dataOra(ultima['creato_il'])}, ${_riassunto(ultima)}', style: tema.textTheme.bodySmall),
            ),
          Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
            AzioneModifica(
              child: TextButton.icon(
                key: ValueKey('automazione-esegui-$id'),
                onPressed: () => _fai(() => api.post('$percorsoBim/automazioni/$id/esegui', <String, Object?>{}), 'Controlli avviati'),
                icon: const Icon(Icons.play_arrow),
                label: const Text('Esegui adesso'),
              ),
            ),
            // seguire vale per sé: basta «Mostra»
            PopupMenuButton<String>(
              key: ValueKey('automazione-segui-$id'),
              tooltip: 'Avvisi per e-mail',
              initialValue: testoDi(a['segui']),
              onSelected: (v) => _fai(() => api.put('$percorsoBim/automazioni/$id/segui', {'quando': v.isEmpty ? null : v})),
              itemBuilder: (_) => [for (final v in _segui.entries) voceMenu(v.key, v.value)],
              child: IgnorePointer(
                child: TextButton.icon(
                  onPressed: () {},
                  icon: Icon(testoDi(a['segui']).isEmpty ? Icons.notifications_none : Icons.notifications_active),
                  label: Text(switch (a['segui']) { 'tutte' => 'Segui: sempre', 'problemi' => 'Segui: problemi nuovi', _ => 'Segui' }),
                ),
              ),
            ),
            AzioneModifica(
              child: IconButton(
                  key: ValueKey('automazione-modifica-$id'), tooltip: 'Modifica', icon: const Icon(Icons.edit_outlined), onPressed: () => _modulo(a)),
            ),
            AzioneModifica(
              child: IconButton(key: ValueKey('automazione-elimina-$id'), tooltip: 'Elimina', icon: const IconaElimina(), onPressed: () => _elimina(a)),
            ),
          ]),
        ]),
      ),
    );
  }

  static String _riassunto(Riga e) {
    if (const {'in_coda', 'in_corso'}.contains(e['stato'])) return _statiEsecuzione[e['stato']]!.toLowerCase();
    final n = (e['nuovi'] as num?) ?? 0, p = (e['problemi'] as num?) ?? 0;
    return [
      if (e['stato'] == 'errore') 'con controlli non riusciti',
      p == 0 ? 'nessun problema' : '$p ${p == 1 ? 'problema' : 'problemi'}, $n ${n == 1 ? 'nuovo' : 'nuovi'}',
    ].join(', ');
  }

  Widget _esecuzione(ThemeData tema, Riga e) {
    final nuovi = (e['nuovi'] as num?) ?? 0;
    final inCorso = const {'in_coda', 'in_corso'}.contains(e['stato']);
    return ExpansionTile(
      key: ValueKey('esecuzione-${e['id']}'),
      tilePadding: const EdgeInsets.symmetric(horizontal: 4),
      childrenPadding: const EdgeInsets.only(left: 8, bottom: 8),
      expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
      shape: const Border(),
      leading: inCorso
          ? const SizedBox(width: 24, height: 24, child: CircularProgressIndicator(strokeWidth: 2, semanticsLabel: 'In corso'))
          : Icon(
              e['stato'] == 'errore' ? Icons.error_outline : nuovi > 0 ? Icons.warning_amber_outlined : Icons.check_circle_outline,
              color: e['stato'] == 'errore' ? tema.colorScheme.error : nuovi > 0 ? Colors.orange.shade900 : Colors.green.shade800,
            ),
      title: Text('${testoDi(e['modello']).isEmpty ? 'Modello eliminato' : e['modello']} (v${e['versione'] ?? '?'}) · ${testoDi(e['automazione'])}'),
      subtitle: Text([
        dataOra(e['creato_il']),
        e['origine'] == 'utente' ? 'avviata da ${e['creato_da']}' : 'versione nuova',
        _riassunto(e),
      ].join(' · ')),
      children: [
        if (testoDi(e['errore']).isNotEmpty) Text(testoDi(e['errore']), style: TextStyle(color: tema.colorScheme.error)),
        for (final p in elencoDi(e['passi']))
          ListTile(
            dense: true,
            contentPadding: EdgeInsets.zero,
            title: Text(testoDi(p['titolo'])),
            subtitle: Text([_statiPasso[p['stato']] ?? testoDi(p['stato']), testoDi(p['esito'])].where((x) => x.isNotEmpty).join(' · ')),
            trailing: p['stato'] == 'in_corso' || vociDi(p['verifiche']).isEmpty
                ? null
                : Wrap(children: [
                    for (final (i, v) in vociDi(p['verifiche']).indexed.take(3))
                      TextButton(
                        key: ValueKey('passo-$v'),
                        onPressed: () => apriVerificaBim(context, '$v'),
                        child: Text(vociDi(p['verifiche']).length == 1 ? 'Esiti' : 'Esiti ${i + 1}'),
                      ),
                  ]),
          ),
        if (elencoDi(e['segnalazioni']) case final s when s.isNotEmpty)
          Text('Segnalazioni create (in Cantiere e BCF): ${[for (final x in s) 'n. ${x['numero']}'].join(', ')}'),
      ],
    );
  }
}

/// Crea o modifica un'automazione. Le voci di un modulo che AURA non offre (matrici) si dicono, non si nascondono.
Future<bool> apriModuloAutomazione(BuildContext context, {Riga? a}) async {
  final api = apiDi(context);
  final stato = context.read<StatoBim>();
  final p = oggettoDi(a?['passi']);
  final Object? sede = a != null ? a['sede_id'] : (stato.sede ?? const {})['id'];
  Future<List<Riga>> prova(Future<List<Riga>> Function() f) async {
    try {
      return await f();
    } catch (_) {
      return const [];
    }
  }

  final modelli = sede == null ? const <Riga>[] : await prova(() => ApiBim(api).modelli('$sede'));
  final matrici = await prova(() async => elencoDi(await api.get('$percorsoBim/matrici', query: {if (sede != null) 'sede_id': '$sede'}), 'matrici'));
  final ids = await prova(() async => elencoDi(await api.get('$percorsoBim/ids'), 'ids'));
  if (!context.mounted) return false;
  final nomi = oggettoDi(a?['nomi']);
  // ciò che l'automazione usa già resta nell'elenco anche se è stato eliminato: così si può togliere
  Map<String, String> voci(List<Riga> tutte, String k) => {
        for (final x in tutte) '${x['id']}': testoDi(x['titolo']),
        for (final x in elencoDi(nomi[k])) if (!tutte.any((t) => '${t['id']}' == '${x['id']}')) '${x['id']}': x['titolo'] == null ? 'Eliminato' : '${x['titolo']}',
      };
  final vociMatrici = voci(matrici, 'matrici'), vociIds = voci(ids, 'ids');
  final titolo = TextEditingController(text: testoDi(a?['titolo']));
  var modello = a?['modello_id'] as String?;
  var dove = a == null ? (sede == null ? 'ente' : 'sede') : modello != null ? 'modello' : sede == null ? 'ente' : 'sede';
  var confronto = a == null || p['confronto'] == true;
  var ontologia = p['ontologia'] == true, codici = p['codici'] == true, soloCambiati = p['solo_cambiati'] == true, segnala = a?['segnalazioni'] == true;
  final sceltiMatrici = {for (final x in vociDi(p['matrici'])) '$x'}, sceltiIds = {for (final x in vociDi(p['ids'])) '$x'};

  return apriModulo(
    context,
    titolo: a == null ? 'Nuova automazione' : 'Modifica l\'automazione',
    contenuto: (context, aggiorna) {
      final tema = Theme.of(context);
      Widget scelta(String t, bool v, ValueChanged<bool> su, {String? sotto, Key? chiave}) => CheckboxListTile(
            key: chiave,
            dense: true,
            contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading,
            title: Text(t),
            subtitle: sotto == null ? null : Text(sotto),
            value: v,
            onChanged: (x) => aggiorna(() => su(x == true)),
          );
      return LiberaAllaFine([titolo],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(key: const ValueKey('automazione-titolo'), controller: titolo, decoration: const InputDecoration(labelText: 'Titolo', isDense: true)),
            const SizedBox(height: 12),
            SceltaBim(
              etichetta: 'Vale per',
              valore: dove,
              voci: {
                if (sede != null) 'modello': 'Un modello della sede',
                if (sede != null) 'sede': 'Tutti i modelli della sede',
                'ente': 'Tutti i modelli dell\'ente',
              },
              onCambia: (v) => aggiorna(() => dove = v ?? dove),
            ),
            if (dove == 'modello') ...[
              const SizedBox(height: 12),
              SceltaBim(
                etichetta: 'Modello',
                valore: modello,
                voci: {for (final m in modelli) '${m['id']}': testoDi(m['titolo'])},
                onCambia: (v) => aggiorna(() => modello = v),
              ),
            ],
            const SizedBox(height: 16),
            Text('Che cosa fare a ogni versione nuova', style: tema.textTheme.titleSmall),
            scelta('Confronto con la versione precedente', confronto, (v) => confronto = v, chiave: const ValueKey('passo-confronto')),
            scelta('Controllo dell\'ontologia', ontologia, (v) => ontologia = v, chiave: const ValueKey('passo-ontologia')),
            scelta('Codici di locali e asset', codici, (v) => codici = v,
                sotto: 'Con i formati scritti nella scheda «Codici»', chiave: const ValueKey('passo-codici')),
            const SizedBox(height: 8),
            Text('Matrici di interferenze', style: tema.textTheme.titleSmall),
            if (vociMatrici.isEmpty) const Text('Nessuna matrice: si preparano in «Gruppi e matrici».'),
            for (final m in vociMatrici.entries)
              scelta(m.value, sceltiMatrici.contains(m.key), (v) => v ? sceltiMatrici.add(m.key) : sceltiMatrici.remove(m.key), chiave: ValueKey('matrice-${m.key}')),
            if (sceltiMatrici.isNotEmpty) ...[
              scelta('Solo ciò che è cambiato', soloCambiati, (v) => soloCambiati = v,
                  sotto: 'Prova gli elementi aggiunti o modificati dalla versione precedente: più veloce', chiave: const ValueKey('solo-cambiati')),
              scelta('Crea una segnalazione per ogni gruppo di interferenze nuove', segnala, (v) => segnala = v,
                  sotto: 'Al massimo 50 per volta. Spento: si creano a mano dagli esiti', chiave: const ValueKey('automazione-segnala')),
            ],
            const SizedBox(height: 8),
            Text('IDS', style: tema.textTheme.titleSmall),
            if (vociIds.isEmpty) const Text('Nessun IDS: si caricano nella scheda «IDS».'),
            for (final i in vociIds.entries)
              scelta(i.value, sceltiIds.contains(i.key), (v) => v ? sceltiIds.add(i.key) : sceltiIds.remove(i.key), chiave: ValueKey('passo-ids-${i.key}')),
          ]));
    },
    salva: () async {
      if (titolo.text.trim().isEmpty) throw 'Serve un titolo.';
      if (dove == 'modello' && modello == null) throw 'Scegli il modello.';
      if (!confronto && !ontologia && !codici && sceltiMatrici.isEmpty && sceltiIds.isEmpty) throw 'Scegli almeno un controllo.';
      final dati = {
        'titolo': titolo.text.trim(),
        'sede_id': dove == 'ente' ? null : sede,
        'modello_id': dove == 'modello' ? modello : null,
        'passi': {
          'confronto': confronto,
          'ontologia': ontologia,
          'codici': codici,
          'matrici': [...sceltiMatrici],
          'solo_cambiati': sceltiMatrici.isNotEmpty && soloCambiati,
          'ids': [...sceltiIds],
        },
        'segnalazioni': sceltiMatrici.isNotEmpty && segnala,
      };
      await (a == null ? api.post('$percorsoBim/automazioni', dati) : api.patch('$percorsoBim/automazioni/${a['id']}', dati));
    },
  );
}
