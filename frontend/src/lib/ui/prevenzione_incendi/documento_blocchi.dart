import 'package:flutter/material.dart';

/// I blocchi del documento di strategia (common/prevenzione_incendi/documento.py) impaginati come nel file Word.
class BlocchiDocumento extends StatelessWidget {
  const BlocchiDocumento({super.key, required this.intestazione, required this.blocchi});

  final Map<String, dynamic> intestazione;
  final List<Map<String, dynamic>> blocchi;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final dati = [
      if (intestazione['codice'] != null) '${intestazione['codice']}',
      if (intestazione['revisione'] != null) 'Rev. ${intestazione['revisione']}',
      if (intestazione['data_revisione'] != null) 'del ${intestazione['data_revisione']}',
    ].join(' ');
    return ListView.builder(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
      itemCount: blocchi.length + 1,
      itemBuilder: (context, i) => Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 860),
          child: SizedBox(
            width: double.infinity,
            child: i > 0
                ? _blocco(context, blocchi[i - 1])
                : Column(children: [
                    if (dati.isNotEmpty) Text(dati, style: tema.textTheme.bodySmall),
                    const SizedBox(height: 8),
                    Text('${intestazione['titolo']}', style: tema.textTheme.headlineSmall, textAlign: TextAlign.center),
                    Text('Anno ${intestazione['anno']}', style: tema.textTheme.titleMedium),
                    const SizedBox(height: 12),
                  ]),
          ),
        ),
      ),
    );
  }

  Widget _blocco(BuildContext context, Map<String, dynamic> b) {
    final testi = Theme.of(context).textTheme;
    switch (b['tipo']) {
      case 'titolo':
        final livello = b['livello'] as int;
        return Padding(
          padding: EdgeInsets.only(top: livello == 1 ? 24 : 16, bottom: 6),
          child: Semantics(
            header: true,
            child: TestoDocumento('${b['testo']}',
                allinea: livello == 1 ? TextAlign.center : TextAlign.start,
                stile: (switch (livello) { 1 => testi.titleLarge, 2 => testi.titleMedium, _ => testi.titleSmall })
                    ?.copyWith(fontWeight: FontWeight.bold)),
          ),
        );
      case 'elenco':
        return Padding(
          padding: const EdgeInsets.only(left: 12, bottom: 6),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            for (final v in (b['voci'] as List).cast<Map<String, dynamic>>())
              Padding(
                padding: const EdgeInsets.only(bottom: 2),
                child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  SizedBox(width: 24, child: Text('${v['marca']}')),
                  Expanded(child: TestoDocumento('${v['testo']}')),
                ]),
              ),
          ]),
        );
      case 'tabella':
        return _tabella(context, b);
      case 'firma':
        return Padding(
          padding: const EdgeInsets.symmetric(vertical: 32),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (b['data'] != null) Text('Data: ${b['data']}'),
            Text('${b['ruolo']}\n${b['nome']}', textAlign: TextAlign.right),
          ]),
        );
      default:
        return Padding(padding: const EdgeInsets.only(bottom: 8), child: TestoDocumento('${b['testo']}'));
    }
  }

  Widget _tabella(BuildContext context, Map<String, dynamic> b) {
    final tema = Theme.of(context);
    final colonne = (b['colonne'] as List).cast<Map<String, dynamic>>();
    final bordo = BorderSide(color: tema.colorScheme.outlineVariant);
    final piccolo = tema.textTheme.bodySmall;

    Widget riga(List<String> celle, {String? stile, bool testa = false}) {
      final forte = testa || stile != null;
      return DecoratedBox(
        decoration: BoxDecoration(
          color: forte ? tema.colorScheme.surfaceContainerHighest : null,
          border: Border(bottom: bordo, left: bordo, right: bordo, top: testa ? bordo : BorderSide.none),
        ),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          for (final (i, c) in celle.indexed)
            Expanded(
              flex: stile == 'gruppo' ? 1 : colonne[i]['peso'] as int,
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 4),
                child: TestoDocumento(
                  c,
                  stile: forte ? piccolo?.copyWith(fontWeight: FontWeight.bold) : piccolo,
                  allinea: testa || stile == 'gruppo'
                      ? TextAlign.center
                      : switch (colonne[i]['allinea']) {
                          'centro' => TextAlign.center,
                          'destra' => TextAlign.right,
                          _ => TextAlign.left,
                        },
                ),
              ),
            ),
        ]),
      );
    }

    return Padding(
      padding: const EdgeInsets.only(top: 4, bottom: 12),
      child: LayoutBuilder(builder: (context, spazio) {
        // sul telefono la tabella resta leggibile e scorre di lato
        final minima = colonne.length > 2 ? 640.0 : 320.0;
        final tabella = SizedBox(
          width: spazio.maxWidth < minima ? minima : spazio.maxWidth,
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            riga([for (final c in colonne) '${c['titolo']}'], testa: true),
            for (final r in (b['righe'] as List).cast<Map<String, dynamic>>())
              riga((r['celle'] as List).map((x) => '${x ?? ''}').toList(), stile: r['stile'] as String?),
            if (b['nota'] != null)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text('${b['nota']}', style: piccolo?.copyWith(fontStyle: FontStyle.italic)),
              ),
          ]),
        );
        return spazio.maxWidth < minima
            ? SingleChildScrollView(scrollDirection: Axis.horizontal, child: tabella)
            : tabella;
      }),
    );
  }
}

/// Testo con **grassetto**; evidenzia ciò che resta da sistemare (segnaposto ignoti, parti da completare, puntini).
class TestoDocumento extends StatelessWidget {
  const TestoDocumento(this.testo, {super.key, this.stile, this.allinea = TextAlign.start});

  final String testo;
  final TextStyle? stile;
  final TextAlign allinea;

  static final _pezzi = RegExp(r'\*\*.+?\*\*|\{\{.*?\}\}|\[\[.*?\]\]|\[da completare[^\]]*\]|……', caseSensitive: false);

  @override
  Widget build(BuildContext context) {
    final schema = Theme.of(context).colorScheme;
    final parti = <TextSpan>[];
    var da = 0;
    for (final m in _pezzi.allMatches(testo)) {
      if (m.start > da) parti.add(TextSpan(text: testo.substring(da, m.start)));
      final p = m[0]!;
      parti.add(p.startsWith('**')
          ? TextSpan(text: p.substring(2, p.length - 2), style: const TextStyle(fontWeight: FontWeight.bold))
          : TextSpan(text: p, style: TextStyle(backgroundColor: schema.errorContainer, color: schema.onErrorContainer)));
      da = m.end;
    }
    if (da < testo.length) parti.add(TextSpan(text: testo.substring(da)));
    return Text.rich(TextSpan(children: parti), style: stile, textAlign: allinea);
  }
}
