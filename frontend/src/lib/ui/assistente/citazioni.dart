import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';
import 'package:markdown/markdown.dart' as md;

/// Citazione di una risposta dell'assistente verificata dall'API sul testo del documento
/// (proposta A1, progettazione/mikeoss_citazioni.md). `marcatore` è il testo esatto della
/// citazione nella risposta ("[Delibera 45.pdf, parte 3: «...»]"): si sostituisce con un
/// pulsante; vuoto per le citazioni successive nella stessa parentesi quadra.
class CitazioneVerificata {
  CitazioneVerificata.daJson(Map<String, dynamic> j)
      : indice = (j['indice'] as num?)?.toInt() ?? 0,
        marcatore = j['marcatore'] as String? ?? '',
        documento = j['documento'] as String? ?? '',
        sezione = (j['sezione'] as num?)?.toInt() ?? 0,
        sezioneFine = (j['sezione_fine'] as num?)?.toInt(),
        frase = j['frase'] as String? ?? '',
        esito = j['esito'] as String? ?? 'non_verificata',
        sezioneTrovata = (j['sezione_trovata'] as num?)?.toInt(),
        estratto = j['estratto'] as String? ?? '',
        prima = j['prima'] as String? ?? '',
        dopo = j['dopo'] as String? ?? '',
        motivo = j['motivo'] as String? ?? '';

  final int indice;
  final String marcatore;
  final String documento;
  final int sezione;
  final int? sezioneFine;
  final String frase;
  final String esito;
  final int? sezioneTrovata;
  final String estratto;
  final String prima;
  final String dopo;
  final String motivo;

  String get parte => sezioneFine != null ? 'parti $sezione-$sezioneFine' : 'parte $sezione';

  /// Etichetta di una fonte dell'assistente specialistico ([N1] norma, [D1] documento, [R1] RAG,
  /// [W1] web): non c'è una frase da cercare, si dice se la fonte era tra quelle ricevute.
  bool get diFonte => esito.startsWith('fonte_');

  String get descrizioneEsito => switch (esito) {
        'verificata' => 'Frase trovata nel documento',
        'verificata_con_tolleranza' => 'Frase trovata con piccole differenze',
        'sezione_diversa' => 'Frase trovata in un\'altra parte del documento',
        'documento_non_leggibile' => 'Documento non leggibile: citazione non verificata',
        'fonte_presente' => 'Fonte tra quelle ricevute dall\'assistente',
        'fonte_inesistente' => 'Fonte non tra quelle ricevute: potrebbe essere inventata',
        _ => 'Citazione non verificata',
      };

  /// Verde verificata, giallo con tolleranza o in un'altra parte, grigio non verificata.
  Color colore(ColorScheme tema) => switch (esito) {
        'verificata' || 'fonte_presente' => Colors.green.shade700,
        'verificata_con_tolleranza' || 'sezione_diversa' => Colors.amber.shade800,
        'fonte_inesistente' => tema.error,
        _ => tema.outline,
      };

  IconData get icona => switch (esito) {
        'verificata' => Icons.verified_outlined,
        'fonte_presente' => Icons.menu_book_outlined,
        'verificata_con_tolleranza' || 'sezione_diversa' || 'fonte_inesistente' => Icons.error_outline,
        _ => Icons.help_outline,
      };
}

/// Le citazioni salvate nel messaggio (JSON) o ricevute dall'API.
List<CitazioneVerificata> leggiCitazioni(Object? dati) {
  final elenco = dati is String && dati.isNotEmpty ? jsonDecode(dati) : dati;
  if (elenco is! List) return const [];
  return [for (final c in elenco) if (c is Map<String, dynamic>) CitazioneVerificata.daJson(c)];
}

// Segnaposto della citazione nel testo Markdown: caratteri ad uso privato, che il modello
// non scrive, con gli indici delle citazioni della stessa parentesi
const _apre = '';
const _chiude = '';

/// Il testo con ogni citazione riconosciuta sostituita da un segnaposto (cercate in ordine);
/// le citazioni senza marcatore si uniscono alla precedente (stessa parentesi quadra).
String testoConSegnaposto(String testo, List<CitazioneVerificata> citazioni) {
  final gruppi = <(String, List<int>)>[];
  for (final c in citazioni) {
    if (c.marcatore.isEmpty && gruppi.isNotEmpty) {
      gruppi.last.$2.add(c.indice);
    } else if (c.marcatore.isNotEmpty) {
      gruppi.add((c.marcatore, [c.indice]));
    }
  }
  final risultato = StringBuffer();
  var da = 0;
  for (final (marcatore, indici) in gruppi) {
    final i = testo.indexOf(marcatore, da);
    if (i < 0) continue;
    risultato
      ..write(testo.substring(da, i))
      ..write('$_apre${indici.join(',')}$_chiude');
    da = i + marcatore.length;
  }
  risultato.write(testo.substring(da));
  return risultato.toString();
}

class _SintassiCitazione extends md.InlineSyntax {
  _SintassiCitazione() : super('$_apre([0-9,]+)$_chiude');

  @override
  bool onMatch(md.InlineParser parser, Match match) {
    parser.addNode(md.Element.text('citazione', match[1]!));
    return true;
  }
}

class _CostruttoreCitazione extends MarkdownElementBuilder {
  _CostruttoreCitazione(this.citazioni);

  final Map<int, CitazioneVerificata> citazioni;

  @override
  Widget? visitElementAfterWithContext(
      BuildContext context, md.Element element, TextStyle? preferredStyle, TextStyle? parentStyle) {
    final scelte = [
      for (final i in element.textContent.split(',')) ?citazioni[int.tryParse(i)],
    ];
    if (scelte.isEmpty) return null;
    // un Text.rich con i WidgetSpan si unisce al testo del paragrafo (resta in linea)
    return Text.rich(TextSpan(children: [
      for (final c in scelte)
        WidgetSpan(alignment: PlaceholderAlignment.middle, child: PulsanteCitazione(citazione: c)),
    ]));
  }
}

/// Risposta in Markdown con le citazioni al posto dei marcatori, come pulsanti con l'esito.
class MarkdownConCitazioni extends StatelessWidget {
  const MarkdownConCitazioni({super.key, required this.testo, required this.citazioni});

  final String testo;
  final List<CitazioneVerificata> citazioni;

  @override
  Widget build(BuildContext context) {
    // Le immagini non si caricano: l'indirizzo lo sceglie il modello
    Widget immagine(_, _, _) => const SizedBox.shrink();
    if (citazioni.isEmpty) return MarkdownBody(data: testo, imageBuilder: immagine);
    return MarkdownBody(
      data: testoConSegnaposto(testo, citazioni),
      imageBuilder: immagine,
      inlineSyntaxes: [_SintassiCitazione()],
      builders: {'citazione': _CostruttoreCitazione({for (final c in citazioni) c.indice: c})},
    );
  }
}

/// Pulsante compatto della citazione: icona dell'esito, documento e parte; apre il dettaglio.
class PulsanteCitazione extends StatelessWidget {
  const PulsanteCitazione({super.key, required this.citazione});

  final CitazioneVerificata citazione;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context).colorScheme;
    final colore = citazione.colore(tema);
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 2),
      child: Tooltip(
        message: citazione.descrizioneEsito,
        child: Material(
          color: colore.withValues(alpha: 0.10),
          shape: StadiumBorder(side: BorderSide(color: colore.withValues(alpha: 0.6))),
          child: InkWell(
            customBorder: const StadiumBorder(),
            onTap: () => mostraCitazione(context, citazione),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
              child: Row(mainAxisSize: MainAxisSize.min, children: [
                Icon(citazione.icona, size: 14, color: colore),
                const SizedBox(width: 3),
                ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 220),
                  child: Text(
                    citazione.diFonte
                        ? '${citazione.marcatore} ${citazione.documento}'
                        : '${citazione.documento}, ${citazione.parte}',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: Theme.of(context).textTheme.labelSmall?.copyWith(color: tema.onSurface),
                  ),
                ),
              ]),
            ),
          ),
        ),
      ),
    );
  }
}

/// Finestra della citazione: documento, parte, esito e l'estratto del documento evidenziato
/// nel suo contesto (testo del documento, mostrato come testo semplice).
Future<void> mostraCitazione(BuildContext context, CitazioneVerificata c) {
  final tema = Theme.of(context).colorScheme;
  final testi = Theme.of(context).textTheme;
  final colore = c.colore(tema);
  final trovata = c.sezioneTrovata;
  return showDialog<void>(
    context: context,
    builder: (contesto) => AlertDialog(
      title: Text(c.documento),
      content: SizedBox(
        width: 560,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(
              c.diFonte
                  ? 'Citata come ${c.marcatore}'
                  : 'Citata: ${c.parte}${trovata != null && trovata != c.sezione ? ' · trovata nella parte $trovata' : ''}',
              style: testi.bodyMedium,
            ),
            const SizedBox(height: 8),
            Row(children: [
              Icon(c.icona, size: 18, color: colore),
              const SizedBox(width: 6),
              Flexible(child: Text(c.descrizioneEsito, style: testi.bodyMedium?.copyWith(color: colore))),
            ]),
            if (c.motivo.isNotEmpty && c.motivo != c.descrizioneEsito)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text(c.motivo, style: testi.bodySmall?.copyWith(color: tema.onSurfaceVariant)),
              ),
            if (c.frase.isNotEmpty) ...[
              const SizedBox(height: 16),
              Text('Frase citata dall\'assistente', style: testi.labelMedium),
              const SizedBox(height: 4),
              SelectableText('«${c.frase}»', style: testi.bodyMedium?.copyWith(fontStyle: FontStyle.italic)),
            ],
            if (c.estratto.isNotEmpty || c.dopo.isNotEmpty) ...[
              const SizedBox(height: 16),
              Text(c.estratto.isNotEmpty ? 'Nel documento' : (c.diFonte ? 'Passaggio ricevuto' : 'Inizio della parte citata'),
                  style: testi.labelMedium),
              const SizedBox(height: 4),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: tema.surfaceContainerHighest,
                  borderRadius: BorderRadius.circular(8),
                ),
                child: SelectableText.rich(TextSpan(style: testi.bodyMedium, children: [
                  if (c.prima.isNotEmpty) TextSpan(text: '…${c.prima}'),
                  if (c.estratto.isNotEmpty)
                    TextSpan(
                      text: c.estratto,
                      style: TextStyle(backgroundColor: colore.withValues(alpha: 0.25), fontWeight: FontWeight.w600),
                    ),
                  if (c.dopo.isNotEmpty) TextSpan(text: '${c.dopo}…'),
                ])),
              ),
            ],
          ]),
        ),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(contesto), child: const Text('Chiudi'))],
    ),
  );
}
