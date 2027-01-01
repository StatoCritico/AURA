import 'package:flutter/material.dart';

import '../comuni.dart';
import 'comuni_bim.dart';
import 'stato_bim.dart';

/// Finestre per cominciare una correzione dei dati IFC: quali elementi e quali colonne (api/src/routers/bim_correzioni.py).

const attributiIfc = <String, String>{
  'Name': 'Nome',
  'Description': 'Descrizione',
  'ObjectType': 'Tipo oggetto',
  'Tag': 'Codice (Tag)',
  'LongName': 'Nome esteso (locali)',
};

const tipiDatoIfc = <String, String>{
  'testo': 'Testo',
  'testo_lungo': 'Testo lungo',
  'numero': 'Numero',
  'intero': 'Numero intero',
  'si_no': 'Sì/no',
  'data': 'Data',
};

const _spazio = SizedBox(height: 12);

/// La correzione creata, null se si annulla. Con [ricerca] (dal visualizzatore: versioni, filtri, modo, totale) gli elementi sono quelli.
Future<Riga?> chiediCorrezione(BuildContext context, List<ModelloAperto> modelli, {Riga? ricerca}) async {
  final api = apiDi(context);
  var scelto = modelli.first;
  final attributi = <String>{'Name'};
  final proprieta = <(String, String)>{};
  final nuove = <Riga>[];
  final classi = <String>{};
  final pset = TextEditingController(), nome = TextEditingController(), cerca = TextEditingController();
  var tipo = 'testo';
  String? avviso;
  Future<Riga> leggiCampi() async => oggettoDi(await api.get('$percorsoBim/versioni/${scelto.versione}/campi'));
  var campi = leggiCampi();
  Riga? fatta;

  final ok = await apriModulo(
    context,
    titolo: 'Correggi i dati in Excel',
    etichettaSalva: 'Prepara l\'Excel',
    larghezza: 680,
    contenuto: (context, aggiorna) {
      final tema = Theme.of(context);
      void aggiungi() {
        final (g, n) = (pset.text.trim(), nome.text.trim());
        aggiorna(() {
          avviso = g.isEmpty || n.isEmpty ? 'Scrivi il gruppo e il nome della proprietà.' : null;
          if (avviso != null) return;
          nuove.add({'pset': g, 'nome': n, 'tipo': tipo});
          nome.clear();
        });
      }

      return LiberaAllaFine([pset, nome, cerca],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('AURA prepara un Excel con i valori di adesso; tu lo correggi e lo ricarichi. Il modello di partenza non cambia: nasce una versione nuova.'),
            _spazio,
            if (modelli.length > 1) ...[
              SceltaBim(
                etichetta: 'Modello',
                valore: scelto.versione,
                voci: {for (final m in modelli) m.versione: m.etichetta},
                onCambia: (v) => aggiorna(() {
                  scelto = modelli.firstWhere((m) => m.versione == v);
                  proprieta.clear();
                  classi.clear();
                  campi = leggiCampi();
                }),
              ),
              _spazio,
            ] else
              Text(scelto.etichetta, style: tema.textTheme.titleSmall),
            FutureBuilder<Riga>(
              future: campi,
              builder: (context, r) {
                if (r.connectionState != ConnectionState.done) return const Padding(padding: EdgeInsets.all(16), child: LinearProgressIndicator());
                if (r.hasError) {
                  return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text('${r.error}', style: TextStyle(color: tema.colorScheme.error)),
                    TextButton(onPressed: () => aggiorna(() => campi = leggiCampi()), child: const Text('Riprova')),
                  ]);
                }
                final gruppi = {for (final g in oggettoDi(r.data!['pset']).entries) g.key: [for (final x in vociDi(g.value)) '$x']};
                final conteggi = oggettoDi(r.data!['classi']);
                final q = cerca.text.trim().toLowerCase();
                bool trovato(String g, String n) => q.isEmpty || '$g.$n'.toLowerCase().contains(q);
                return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  const SizedBox(height: 8),
                  Text('Quali elementi', style: tema.textTheme.titleSmall),
                  const SizedBox(height: 4),
                  if (ricerca != null)
                    Text(modelli.length > 1
                        ? 'Quelli trovati con la ricerca, in questo modello (in tutto ${ricerca['totale']} nei modelli aperti).'
                        : 'I ${ricerca['totale']} trovati con la ricerca.')
                  else ...[
                    Text(classi.isEmpty ? 'Tutti. Scegli le classi per restringere; per una ricerca più precisa parti da Esplora.' : 'Solo le classi scelte.'),
                    const SizedBox(height: 4),
                    Wrap(spacing: 6, runSpacing: 6, children: [
                      for (final k in conteggi.entries)
                        FilterChip(
                          key: ValueKey('correzione-classe-${k.key}'),
                          label: Text('${k.key} (${k.value})'),
                          selected: classi.contains(k.key),
                          onSelected: (v) => aggiorna(() => v ? classi.add(k.key) : classi.remove(k.key)),
                        ),
                    ]),
                  ],
                  _spazio,
                  Text('Quali dati', style: tema.textTheme.titleSmall),
                  const SizedBox(height: 4),
                  Wrap(spacing: 6, runSpacing: 6, children: [
                    for (final a in attributiIfc.entries)
                      FilterChip(
                        key: ValueKey('correzione-attributo-${a.key}'),
                        label: Text(a.value),
                        selected: attributi.contains(a.key),
                        onSelected: (v) => aggiorna(() => v ? attributi.add(a.key) : attributi.remove(a.key)),
                      ),
                  ]),
                  const SizedBox(height: 8),
                  if (gruppi.isNotEmpty)
                    TextField(
                      key: const ValueKey('correzione-cerca'),
                      controller: cerca,
                      onChanged: (_) => aggiorna(() {}),
                      decoration: const InputDecoration(labelText: 'Cerca fra le proprietà del modello', isDense: true, prefixIcon: Icon(Icons.search, size: 20)),
                    ),
                  for (final g in gruppi.entries)
                    if (g.value.where((n) => trovato(g.key, n)).toList() case final visibili when visibili.isNotEmpty)
                      ExpansionTile(
                        key: ValueKey('correzione-pset-${g.key}-${q.isNotEmpty}'),
                        tilePadding: EdgeInsets.zero,
                        shape: const Border(),
                        initiallyExpanded: q.isNotEmpty && visibili.length < 12,
                        title: Text(g.key),
                        subtitle: Text(switch (proprieta.where((p) => p.$1 == g.key).length) { 0 => '${g.value.length} proprietà', final n => '$n scelte su ${g.value.length}' }),
                        children: [
                          for (final n in visibili)
                            CheckboxListTile(
                              dense: true,
                              title: Text(n),
                              value: proprieta.contains((g.key, n)),
                              onChanged: (v) => aggiorna(() => v == true ? proprieta.add((g.key, n)) : proprieta.remove((g.key, n))),
                            ),
                        ],
                      ),
                ]);
              },
            ),
            _spazio,
            Text('Proprietà nuove', style: tema.textTheme.titleSmall),
            for (final n in nuove)
              Align(
                alignment: Alignment.centerLeft,
                child: InputChip(
                  label: Text('${n['pset']}.${n['nome']} (${tipiDatoIfc[n['tipo']]!.toLowerCase()})'),
                  deleteButtonTooltipMessage: 'Togli',
                  onDeleted: () => aggiorna(() => nuove.remove(n)),
                ),
              ),
            const SizedBox(height: 8),
            Wrap(spacing: 8, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
              SizedBox(
                width: 180,
                child: TextField(
                    key: const ValueKey('correzione-gruppo'), controller: pset, decoration: const InputDecoration(labelText: 'Gruppo (Pset)', isDense: true)),
              ),
              SizedBox(
                width: 180,
                child: TextField(key: const ValueKey('correzione-proprieta'), controller: nome, decoration: const InputDecoration(labelText: 'Nome', isDense: true)),
              ),
              SceltaBim(etichetta: 'Tipo', larghezza: 150, valore: tipo, voci: tipiDatoIfc, onCambia: (v) => aggiorna(() => tipo = v ?? 'testo')),
              TextButton.icon(key: const ValueKey('correzione-aggiungi'), onPressed: aggiungi, icon: const Icon(Icons.add), label: const Text('Aggiungi')),
            ]),
            if (avviso != null) Text(avviso!, style: TextStyle(color: tema.colorScheme.error)),
          ]));
    },
    salva: () async {
      if (pset.text.trim().isNotEmpty && nome.text.trim().isNotEmpty) throw 'La proprietà nuova «${pset.text.trim()}.${nome.text.trim()}» non è nell\'elenco: premi «Aggiungi» o svuotala.';
      final colonne = <Riga>[
        for (final a in attributiIfc.keys) if (attributi.contains(a)) {'attributo': a},
        for (final (g, n) in proprieta) {'pset': g, 'nome': n},
        ...nuove,
      ];
      if (colonne.isEmpty) throw 'Scegli almeno un dato da correggere.';
      fatta = oggettoDi(await api.post('$percorsoBim/correzioni', {
        'versione_id': scelto.versione,
        'colonne': colonne,
        if (ricerca != null) ...{'filtri': vociDi(ricerca['filtri']), 'modo': ricerca['modo'] ?? 'tutti'},
        if (ricerca == null && classi.isNotEmpty) ...{
          'filtri': [for (final k in classi) {'campo': 'classe', 'op': '=', 'valore': k}],
          'modo': 'uno',
        },
      }));
    },
  );
  return ok ? fatta : null;
}

/// I problemi dei codici da correggere in Excel (BIM → Verifica progetto → Codici).
Future<Riga?> chiediCorrezioneCodici(BuildContext context, String versione) async {
  final api = apiDi(context);
  const problemi = {
    'mancante': 'Codice mancante',
    'formato': 'Formato errato',
    'doppio': 'Codice doppio',
    'sede': 'Sede diversa',
    'piano': 'Piano diverso',
    'categoria': 'Categoria diversa dalla classe',
  };
  final scelti = <String>{'mancante', 'formato'};
  Riga? fatta;
  final ok = await apriModulo(
    context,
    titolo: 'Correggi i codici in Excel',
    etichettaSalva: 'Prepara l\'Excel',
    contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Text('AURA prepara un Excel con i soli elementi da correggere, il problema trovato e la colonna dove il modello tiene il codice. '
          'Confermando nasce una versione nuova del modello.'),
      const SizedBox(height: 8),
      for (final p in problemi.entries)
        CheckboxListTile(
          contentPadding: EdgeInsets.zero,
          dense: true,
          title: Text(p.value),
          value: scelti.contains(p.key),
          onChanged: (v) => aggiorna(() => v == true ? scelti.add(p.key) : scelti.remove(p.key)),
        ),
    ]),
    salva: () async {
      if (scelti.isEmpty) throw 'Scegli almeno un problema.';
      fatta = oggettoDi(await api.post('$percorsoBim/correzioni/da-codici', {'versione_id': versione, 'controlli': scelti.toList()}));
    },
  );
  return ok ? fatta : null;
}
