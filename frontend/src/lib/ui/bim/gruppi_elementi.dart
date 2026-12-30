import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_bim.dart';
import 'classi_it.dart';
import 'comuni_bim.dart';
import 'stato_bim.dart';

/// Gruppi di elementi salvati (api/src/routers/bim_coordinamento.py): i modelli, non le versioni, e gli stessi filtri di Esplora.
const _operatori = <String, String>{
  '=': 'è',
  '!=': 'non è',
  'contiene': 'contiene',
  '>': 'maggiore di',
  '>=': 'almeno',
  '<': 'minore di',
  '<=': 'al massimo',
  'esiste': 'c\'è',
  'manca': 'manca',
};
const _campi = <String, String>{
  'classe': 'Classe IFC',
  'nome': 'Nome',
  'tipo': 'Tipo',
  'codice': 'Codice',
  'piano': 'Piano',
  'materiale': 'Materiale',
  'pset': 'Proprietà',
  'quantita': 'Quantità',
};

bool _senzaValore(Object? op) => op == 'esiste' || op == 'manca';

String _nomeCampo(String campo) => campo.startsWith('pset.')
    ? campo.substring(5)
    : campo.startsWith('quantita.')
        ? campo.substring(9)
        : _campi[campo] ?? campo;

/// I filtri di un gruppo in parole.
String descriviFiltri(Riga g) {
  final f = elencoDi(g['filtri']);
  if (f.isEmpty) return 'tutti gli elementi';
  return [
    for (final x in f)
      '${_nomeCampo('${x['campo']}')} ${_operatori[x['op']] ?? x['op']}${_senzaValore(x['op']) ? '' : ' ${testoDi(x['valore'])}'}',
  ].join(g['modo'] == 'uno' ? ' oppure ' : ' e ');
}

class ElencoGruppi extends StatelessWidget {
  const ElencoGruppi({super.key, required this.gruppi, required this.cambiati});

  final List<Riga> gruppi;
  final VoidCallback cambiati;

  Future<void> _elimina(BuildContext context, Riga g) async {
    if (!await conferma(context, 'Eliminare il gruppo «${g['titolo']}»?', 'I controlli già fatti restano.')) return;
    if (!context.mounted) return;
    try {
      await apiDi(context).delete('$percorsoBim/gruppi/${g['id']}');
      cambiati();
    } catch (e) {
      if (context.mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
          child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
            AzioneModifica(
              child: FilledButton.icon(
                key: const ValueKey('gruppo-nuovo'),
                onPressed: () async {
                  if (await apriModuloGruppo(context)) cambiati();
                },
                icon: const Icon(Icons.add),
                label: const Text('Nuovo gruppo'),
              ),
            ),
            ScaricaTabella.mappe(titolo: 'Gruppi di elementi', compatto: true, elenco: gruppi, colonne: {
              'Gruppo': 'titolo',
              'Modelli': (g) => vociDi(g['titoli_modelli']).map((x) => x ?? 'modello eliminato').join(', '),
              'Elementi': (g) => descriviFiltri(oggettoDi(g)),
              'Condiviso': (g) => g['condivisa'] == true ? 'sì' : 'no',
              'Creato da': 'creato_da',
            }),
          ]),
        ),
        Expanded(
          child: gruppi.isEmpty
              ? const RiquadroAvviso(
                  icona: Icons.category_outlined,
                  titolo: 'Nessun gruppo di elementi',
                  righe: ['Un gruppo dice quali elementi di quali modelli si controllano, per esempio «Pareti REI 120» o «Tubi del '
                      'piano terra». Vale anche per le versioni che verranno.'],
                )
              : ListView(children: [
                  for (final g in gruppi)
                    ListTile(
                      key: ValueKey('gruppo-salvato-${g['id']}'),
                      leading: Icon(g['condivisa'] == true ? Icons.group_outlined : Icons.person_outline,
                          semanticLabel: g['condivisa'] == true ? 'Condiviso' : 'Personale'),
                      title: Text(testoDi(g['titolo'])),
                      subtitle: Text(
                          '${vociDi(g['titoli_modelli']).map((x) => x ?? 'modello eliminato').join(', ')} · ${descriviFiltri(g)}'),
                      trailing: g['modificabile'] != true
                          ? null
                          : AzioneModifica(
                              child: IconButton(
                                tooltip: 'Elimina il gruppo',
                                icon: const IconaElimina(size: 20),
                                onPressed: () => _elimina(context, g),
                              ),
                            ),
                      onTap: () async {
                        if (await apriModuloGruppo(context, g)) cambiati();
                      },
                    ),
                ]),
        ),
      ]);
}

class _Filtro {
  _Filtro([Riga f = const {}])
      : campo = '${f['campo'] ?? 'classe'}'.split('.').first,
        nome = '${f['campo'] ?? ''}'.contains('.') ? '${f['campo']}'.substring('${f['campo']}'.indexOf('.') + 1) : '',
        op = '${f['op'] ?? '='}',
        valore = testoDi(f['valore']);

  String campo, nome, op, valore;

  bool get conNome => campo == 'pset' || campo == 'quantita';
  Map<String, Object?> get json =>
      {'campo': conNome ? '$campo.${nome.trim()}' : campo, 'op': op, 'valore': _senzaValore(op) ? null : valore.trim()};
}

/// Un gruppo nuovo o da modificare, con quanti elementi prende adesso. true se salvato.
Future<bool> apriModuloGruppo(BuildContext context, [Riga dati = const {}]) async {
  final api = apiDi(context);
  final stato = context.read<StatoBim>();
  final List<Riga> modelli;
  try {
    modelli = await ApiBim(api).modelli(stato.sedeId!);
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
    return false;
  }
  if (!context.mounted) return false;
  if (modelli.isEmpty) {
    mostraMessaggio(context, 'Nessun modello per questa sede: caricane uno dalla scheda Modelli.');
    return false;
  }
  final titolo = TextEditingController(text: testoDi(dati['titolo']));
  final scelti = {for (final m in vociDi(dati['modelli'])) '$m'};
  if (scelti.isEmpty && modelli.length == 1) scelti.add('${modelli.first['id']}');
  final filtri = [for (final f in elencoDi(dati['filtri'])) _Filtro(f)];
  if (dati.isEmpty) filtri.add(_Filtro());
  var modo = '${dati['modo'] ?? 'tutti'}';
  var condivisa = dati['condivisa'] == true;
  final campi = <String, Riga>{}; // per modello: che cosa c'è nella sua ultima versione pronta
  Riga? anteprima;
  Object? erroreAnteprima;
  var contando = false;
  final modificabile = dati.isEmpty || dati['modificabile'] == true;

  Map<String, Object?> definizione() => {
        'modelli': scelti.toList(),
        'filtri': [for (final f in filtri) f.json],
        'modo': modo,
      };
  void controlla() {
    if (scelti.isEmpty) throw 'Scegli almeno un modello.';
    for (final f in filtri) {
      if (f.conNome && f.nome.trim().isEmpty) throw 'Scegli quale ${f.campo == 'pset' ? 'proprietà' : 'quantità'} guardare.';
      if (!_senzaValore(f.op) && f.valore.trim().isEmpty) throw 'Scrivi il valore da confrontare con ${_nomeCampo('${f.json['campo']}')}.';
    }
  }

  Future<void> leggiCampi(StateSetter aggiorna) async {
    for (final m in modelli) {
      final id = '${m['id']}';
      final pronta = versioniDi(m).where((v) => v['stato'] == 'pronto').firstOrNull;
      if (!scelti.contains(id) || campi.containsKey(id) || pronta == null) continue;
      campi[id] = const {};
      try {
        final c = oggettoDi(await api.get('$percorsoBim/versioni/${pronta['id']}/campi'));
        if (!context.mounted) return;
        aggiorna(() => campi[id] = c);
      } catch (_) {
        // senza suggerimenti si scrive a mano
      }
    }
  }

  List<String> suggeriti(_Filtro f, {bool nomi = false}) {
    final fuori = <String>{};
    for (final id in scelti) {
      final c = campi[id];
      if (c == null) continue;
      if (nomi) {
        if (f.campo == 'quantita') fuori.addAll([for (final q in vociDi(c['quantita'])) '$q']);
        if (f.campo == 'pset') {
          for (final p in oggettoDi(c['pset']).entries) {
            fuori.addAll([for (final x in vociDi(p.value)) '${p.key}.$x']);
          }
        }
      } else {
        final chiave = switch (f.campo) { 'classe' => 'classi', 'piano' => 'piani', 'materiale' => 'materiali', _ => null };
        if (chiave != null) fuori.addAll(oggettoDi(c[chiave]).keys);
      }
    }
    return fuori.toList()..sort();
  }

  var primo = true;
  return apriModulo(
    context,
    titolo: dati.isEmpty ? 'Nuovo gruppo di elementi' : 'Gruppo di elementi',
    larghezza: 680,
    contenuto: (context, aggiorna) {
      if (primo) {
        primo = false;
        WidgetsBinding.instance.addPostFrameCallback((_) => leggiCampi(aggiorna));
      }
      Future<void> conta() async {
        aggiorna(() => contando = true);
        try {
          controlla();
          anteprima = oggettoDi(await api.post('$percorsoBim/gruppi/anteprima', definizione()));
          erroreAnteprima = null;
        } catch (e) {
          anteprima = null;
          erroreAnteprima = e;
        }
        if (context.mounted) aggiorna(() => contando = false);
      }

      final tema = Theme.of(context);
      return LiberaAllaFine([titolo],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(
              key: const ValueKey('gruppo-titolo'),
              controller: titolo,
              decoration: const InputDecoration(labelText: 'Nome del gruppo', isDense: true),
            ),
            const SizedBox(height: 12),
            Text('Modelli', style: tema.textTheme.titleSmall),
            const SizedBox(height: 4),
            Wrap(spacing: 6, runSpacing: 4, children: [
              for (final m in modelli)
                FilterChip(
                  key: ValueKey('gruppo-modello-${m['id']}'),
                  avatar: Icon(iconaDisciplina(m['disciplina']), size: 16),
                  label: Text(testoDi(m['titolo'])),
                  selected: scelti.contains('${m['id']}'),
                  onSelected: (v) {
                    aggiorna(() {
                      v ? scelti.add('${m['id']}') : scelti.remove('${m['id']}');
                      anteprima = null;
                    });
                    leggiCampi(aggiorna);
                  },
                ),
            ]),
            Text('Si usa sempre l\'ultima versione pronta di ogni modello.', style: tema.textTheme.bodySmall),
            const SizedBox(height: 12),
            Text(filtri.isEmpty ? 'Tutti gli elementi' : 'Solo gli elementi con', style: tema.textTheme.titleSmall),
            if (filtri.length > 1)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: SceltaBim(
                  etichetta: 'Condizioni',
                  valore: modo,
                  voci: const {'tutti': 'Tutte insieme', 'uno': 'Ne basta una'},
                  onCambia: (v) => aggiorna(() {
                    modo = v ?? modo;
                    anteprima = null;
                  }),
                ),
              ),
            for (final (i, f) in filtri.indexed)
              Padding(
                key: ObjectKey(f),
                padding: const EdgeInsets.only(top: 8),
                child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  SceltaBim(
                    etichetta: 'Che cosa',
                    larghezza: 140,
                    valore: f.campo,
                    voci: _campi,
                    onCambia: (v) => aggiorna(() {
                      f
                        ..campo = v ?? f.campo
                        ..nome = ''
                        ..valore = '';
                      anteprima = null;
                    }),
                  ),
                  if (f.conNome)
                    _Suggerito(
                      key: ValueKey('filtro-nome-$i-${f.campo}'),
                      etichetta: f.campo == 'pset' ? 'Pset.Proprietà' : 'Quantità',
                      valore: f.nome,
                      voci: () => suggeriti(f, nomi: true),
                      larghezza: 260,
                      su: (v) => f.nome = v,
                    ),
                  SceltaBim(
                    etichetta: 'Confronto',
                    larghezza: 130,
                    valore: f.op,
                    voci: _operatori,
                    onCambia: (v) => aggiorna(() {
                      f.op = v ?? f.op;
                      anteprima = null;
                    }),
                  ),
                  if (!_senzaValore(f.op))
                    _Suggerito(
                      key: ValueKey('filtro-valore-$i-${f.campo}'),
                      etichetta: 'Valore',
                      valore: f.valore,
                      voci: () => suggeriti(f),
                      larghezza: 200,
                      su: (v) => f.valore = v,
                    ),
                  IconButton(
                    tooltip: 'Togli la condizione',
                    icon: const Icon(Icons.close, size: 20),
                    onPressed: () => aggiorna(() {
                      filtri.removeAt(i);
                      anteprima = null;
                    }),
                  ),
                ]),
              ),
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                key: const ValueKey('filtro-aggiungi'),
                onPressed: () => aggiorna(() => filtri.add(_Filtro())),
                icon: const Icon(Icons.add, size: 18),
                label: const Text('Aggiungi una condizione'),
              ),
            ),
            const SizedBox(height: 4),
            Align(
              alignment: Alignment.centerLeft,
              child: OutlinedButton.icon(
                key: const ValueKey('gruppo-conta'),
                onPressed: contando ? null : conta,
                icon: const Icon(Icons.functions, size: 18),
                label: Text(contando ? 'Conto…' : 'Quanti elementi prende'),
              ),
            ),
            if (erroreAnteprima != null) Text('$erroreAnteprima', style: TextStyle(color: tema.colorScheme.error)),
            if (anteprima case final a?) _Anteprima(a),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Condiviso con gli altri utenti'),
              value: condivisa,
              onChanged: (v) => aggiorna(() => condivisa = v),
            ),
            if (!modificabile) Text('Creato da ${testoDi(dati['creato_da'])}: lo può modificare solo chi l\'ha creato.', style: tema.textTheme.bodySmall),
          ]));
    },
    salva: !modificabile || soloConsultazione(context)
        ? null
        : () async {
            if (titolo.text.trim().isEmpty) throw 'Scrivi il nome del gruppo.';
            controlla();
            final corpo = {'titolo': titolo.text.trim(), 'condivisa': condivisa, 'sede_id': dati['sede_id'] ?? stato.sede?['id'], ...definizione()};
            if (dati.isEmpty) {
              await api.post('$percorsoBim/gruppi', corpo);
            } else {
              await api.patch('$percorsoBim/gruppi/${dati['id']}', corpo);
            }
          },
  );
}

/// Quanti elementi prende un gruppo, per modello e per classe.
class _Anteprima extends StatelessWidget {
  const _Anteprima(this.dati);

  final Riga dati;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final n = dati['totale'], forma = dati['con_geometria'];
    final classi = elencoDi(dati['classi']);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(n == 1 ? '1 elemento' : '$n elementi', key: const ValueKey('gruppo-quanti'), style: tema.textTheme.titleMedium),
        if (n is num && forma is num && forma < n) Text('${n - forma} senza geometria: non entrano nei controlli.'),
        for (final m in elencoDi(dati['modelli']))
          Text(m['versione'] == null
              ? '${testoDi(m['titolo'])}: nessuna versione pronta'
              : '${testoDi(m['titolo'])} (v${m['numero']}): ${m['elementi']}'),
        if (classi.isNotEmpty)
          Text([for (final c in classi.take(8)) '${nomeClasse(c['classe'])} ${c['conteggio']}', if (classi.length > 8) '…'].join(', '),
              style: tema.textTheme.bodySmall),
        if (n == 0) const Text('Locali, aperture ed elementi virtuali entrano solo se una condizione sulla classe li nomina.'),
      ]),
    );
  }
}

/// Un testo con i valori presenti nei modelli come suggerimenti.
class _Suggerito extends StatelessWidget {
  const _Suggerito({super.key, required this.etichetta, required this.valore, required this.voci, required this.larghezza, required this.su});

  final String etichetta;
  final String valore;
  final List<String> Function() voci;
  final double larghezza;
  final ValueChanged<String> su;

  @override
  Widget build(BuildContext context) => SizedBox(
        width: larghezza,
        child: Autocomplete<String>(
          initialValue: TextEditingValue(text: valore),
          optionsBuilder: (t) {
            final q = t.text.trim().toLowerCase();
            return voci().where((v) => q.isEmpty || classeEstesa(v).toLowerCase().contains(q)).take(100);
          },
          onSelected: su,
          optionsViewBuilder: (context, scegli, voci) => Align(
            alignment: Alignment.topLeft,
            child: Material(
              elevation: 4,
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxHeight: 220, maxWidth: 320),
                child: ListView(padding: EdgeInsets.zero, shrinkWrap: true, children: [
                  // «Muro (IfcWall)»: nel campo resta il nome IFC, che è quello che si cerca nel modello
                  for (final v in voci) ListTile(dense: true, title: Text(classeEstesa(v)), onTap: () => scegli(v)),
                ]),
              ),
            ),
          ),
          fieldViewBuilder: (_, c, fuoco, invia) => TextField(
            controller: c,
            focusNode: fuoco,
            onChanged: su,
            onSubmitted: (_) => invia(),
            decoration: InputDecoration(labelText: etichetta, isDense: true),
          ),
        ),
      );
}
