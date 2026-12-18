import 'package:flutter/material.dart';

/// Gruppo di primo livello delle fasi (AURA), SOLO per la presentazione: le cartelle restano
/// `<NN_Fase>`. Intervallo di codici con gli estremi compresi.
class GruppoFasi {
  const GruppoFasi(this.da, this.a, this.codice, this.nome, this.icona);

  final int da;
  final int a;
  final String codice;
  final String nome;
  final IconData icona;

  bool contiene(int numero) => numero >= da && numero <= a;

  /// "00-29": intervallo leggibile ("99" se il gruppo ha un solo codice).
  String get intervallo =>
      da == a ? da.toString().padLeft(2, '0') : '${da.toString().padLeft(2, '0')}-${a.toString().padLeft(2, '0')}';
}

/// Stessa tabella di GRUPPI_FASI in common/atti_aura.py (un test Python le confronta); l'API la
/// restituisce in /api/v1/fasi/gruppi e ogni fase ha la chiave del suo gruppo in `gruppo`.
/// Fasi v06 (18/12/2026): Affidamento 00-29 (era «Amministrazione» 00-20), Progettazione 30-39,
/// Esecuzione 40-60, Chiusura 91-98, Archivio 99.
const gruppiFasi = <GruppoFasi>[
  GruppoFasi(0, 29, 'affidamento', 'Affidamento', Icons.gavel_outlined),
  GruppoFasi(30, 39, 'progettazione', 'Progettazione', Icons.architecture_outlined),
  GruppoFasi(40, 60, 'esecuzione', 'Esecuzione', Icons.engineering_outlined),
  GruppoFasi(61, 90, 'altre', 'Altre fasi', Icons.more_horiz),
  GruppoFasi(91, 98, 'chiusura', 'Chiusura', Icons.verified_outlined),
  GruppoFasi(99, 99, 'archivio', 'Archivio', Icons.inventory_2_outlined),
];

/// Gruppo della fase: quello indicato dall'API (`gruppo`) o, con un'API precedente, quello
/// dell'intervallo del codice.
GruppoFasi? gruppoDellaFase(Map<String, dynamic> fase) {
  final chiave = fase['gruppo'] as String?;
  if (chiave != null) {
    for (final g in gruppiFasi) {
      if (g.codice == chiave) return g;
    }
  }
  final numero = int.tryParse('${fase['codice']}');
  if (numero == null) return null;
  for (final g in gruppiFasi) {
    if (g.contiene(numero)) return g;
  }
  return null;
}

/// Chi gestisce ed elimina gli atti della fase (campo `gestione` dell'API, colonna «Gestione» del
/// file delle fasi v06): testo per la pagina Fasi, null se l'API non lo indica. L'amministratore
/// elimina sempre tutto.
String? testoGestione(Map<String, dynamic> fase) => switch (fase['gestione']) {
  'Amministrativi' => 'Gestione: Amministrativi (eliminano gli atti)',
  'RUP' => 'Gestione: RUP del contratto (elimina gli atti)',
  'Mista' => 'Gestione: mista (eliminano gli atti sia gli Amministrativi sia il RUP del contratto)',
  _ => null,
};

/// Le fasi divise per gruppo, nell'ordine dei gruppi e, dentro, in quello ricevuto; i gruppi
/// senza fasi non compaiono. Le fasi senza gruppo (codice non numerico) vanno in fondo.
List<(GruppoFasi?, List<Map<String, dynamic>>)> fasiPerGruppo(List<Map<String, dynamic>> fasi) {
  final per = <GruppoFasi?, List<Map<String, dynamic>>>{};
  for (final f in fasi) {
    (per[gruppoDellaFase(f)] ??= []).add(f);
  }
  return [
    for (final g in gruppiFasi)
      if (per[g] != null) (g, per[g]!),
    if (per[null] != null) (null, per[null]!),
  ];
}

/// Voci di un menu a tendina delle fasi raggruppate: un'intestazione non selezionabile per
/// gruppo e sotto le sue fasi, rientrate (es. "Fase" in Nuovo atto).
List<DropdownMenuItem<String>> vociFasiRaggruppate(BuildContext context, List<Map<String, dynamic>> fasi) {
  final tema = Theme.of(context);
  return [
    for (final (g, elenco) in fasiPerGruppo(fasi)) ...[
      DropdownMenuItem<String>(
        enabled: false,
        value: '__gruppo_${g?.codice ?? 'altro'}',
        child: Text(
          g == null ? 'Senza gruppo' : '${g.nome} (${g.intervallo})',
          style: tema.textTheme.labelLarge?.copyWith(color: tema.colorScheme.primary),
        ),
      ),
      for (final f in elenco)
        DropdownMenuItem<String>(
          value: f['id'] as String,
          child: Padding(
            padding: const EdgeInsets.only(left: 16),
            child: Text('${f['codice']} ${f['nome']}', overflow: TextOverflow.ellipsis),
          ),
        ),
    ],
  ];
}

/// Intestazione espandibile di un gruppo con le fasi sotto (pagina Fasi).
class GruppoFasiEspandibile extends StatelessWidget {
  const GruppoFasiEspandibile({
    super.key,
    required this.gruppo,
    required this.fasi,
    required this.voce,
    this.aperto = true,
  });

  final GruppoFasi? gruppo;
  final List<Map<String, dynamic>> fasi;
  final Widget Function(Map<String, dynamic> fase) voce;
  final bool aperto;

  @override
  Widget build(BuildContext context) {
    final g = gruppo;
    return Card(
      clipBehavior: Clip.antiAlias,
      child: ExpansionTile(
        key: PageStorageKey('gruppo-fasi-${g?.codice ?? 'altro'}'),
        initiallyExpanded: aperto,
        leading: Icon(g?.icona ?? Icons.folder_outlined),
        title: Text(g?.nome ?? 'Senza gruppo'),
        subtitle: Text(
          [if (g != null) 'Fasi ${g.intervallo}', fasi.length == 1 ? '1 fase' : '${fasi.length} fasi'].join(' · '),
        ),
        childrenPadding: const EdgeInsets.fromLTRB(8, 0, 8, 8),
        children: [for (final f in fasi) voce(f)],
      ),
    );
  }
}
