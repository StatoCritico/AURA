import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

/// Componenti e fonti di dati esterni usati da AURA (decisione dell'utente del 30/11/2026: ognuno
/// va citato nei crediti — README, menu utente → Informazioni — e in fondo alla pagina che lo usa).
/// Per aggiungerne uno: una voce qui, poi `CreditiPagina(['chiave'])` in fondo alla pagina.
class ComponenteEsterno {
  const ComponenteEsterno(this.nome, this.autore, this.licenza, this.url, {this.uso});
  final String nome;
  final String autore;
  final String licenza;
  final String url;
  final String? uso; // a cosa serve in AURA (per l'elenco completo)
}

const componentiEsterni = <String, ComponenteEsterno>{
  'atti-pa': ComponenteEsterno('atti-pa', 'Francesco Bertozzi', 'AGPL-3.0', 'https://github.com/francesco74/atti-pa',
      uso: 'progetto originale: interfaccia, database e funzioni'),
  'pa-common': ComponenteEsterno('pa-common', 'Francesco Bertozzi', 'AGPL-3.0', 'https://github.com/francesco74/pa-common',
      uso: 'conversione dei documenti, OCR, funzioni comuni'),
  'visura-api': ComponenteEsterno('visura-api', 'Zornade', 'AGPL-3.0', 'https://github.com/zornade/visura-api',
      uso: 'visure catastali da SISTER'),
  'normattiva-mcp': ComponenteEsterno('normattiva-mcp', 'adellorto', 'MIT', 'https://github.com/adellorto/normattiva-mcp',
      uso: 'server MCP delle norme di Normattiva'),
  'supergateway': ComponenteEsterno('supergateway', 'Supercorp', 'MIT', 'https://github.com/supercorp-ai/supergateway',
      uso: 'espone in HTTP il server MCP di normattiva-mcp'),
  'zornade-mcp': ComponenteEsterno('zornade-mcp', 'Zornade', 'MIT', 'https://github.com/zornade/zornade-mcp',
      uso: 'server MCP dei dati catastali e territoriali'),
  'anac-mcp': ComponenteEsterno('anac-mcp', 'SimonBerg255', 'licenza non dichiarata',
      'https://github.com/SimonBerg255/anac-mcp',
      uso: 'server MCP dei contratti pubblici (non incluso, solo configurabile)'),
  'normattiva': ComponenteEsterno('Normattiva', 'IPZS', 'CC BY 4.0', 'https://www.normattiva.it',
      uso: 'testi delle norme (API OpenData)'),
  'anac-opendata': ComponenteEsterno('Open data ANAC', 'ANAC', 'CC BY-SA 4.0', 'https://dati.anticorruzione.it/opendata',
      uso: 'banca dati nazionale dei contratti pubblici'),
  'istat-comuni': ComponenteEsterno('Elenco dei comuni italiani', 'ISTAT', 'CC BY 4.0',
      'https://www.istat.it/classificazione/codici-dei-comuni-delle-province-e-delle-regioni/',
      uso: 'comuni da importare in Popola da banche dati'),
  'mef-immobili': ComponenteEsterno('Patrimonio della PA – censimento immobili', 'MEF – Dipartimento del Tesoro',
      'CC BY 4.0', 'https://www.de.mef.gov.it', uso: 'proposte di sedi e coordinate (censimento MEF)'),
  'zornade-dati': ComponenteEsterno('Dati elaborati da Zornade', 'Zornade (cartografia catastale AdE)',
      'riuso con attribuzione', 'https://zornade.com/terms/', uso: 'particelle da importare nel catasto'),
  'openstreetmap': ComponenteEsterno('OpenStreetMap', 'contributori di OpenStreetMap', 'ODbL',
      'https://www.openstreetmap.org/copyright', uso: 'sfondo della mappa'),
  'ortofoto-rer': ComponenteEsterno('Ortofoto RER 2023-24', 'Regione Emilia-Romagna', 'CC BY 4.0',
      'https://geoportale.regione.emilia-romagna.it', uso: 'ortofoto della mappa (WMS rer2023_24_rgb)'),
  'catasto-ade': ComponenteEsterno('Cartografia catastale WMS', 'Agenzia delle Entrate', 'CC BY 4.0',
      'https://www.agenziaentrate.gov.it/portale/web/guest/schede/fabbricatiterreni/consultazione-cartografia-catastale',
      uso: 'particelle e fabbricati sulla mappa'),
  'latlong2': ComponenteEsterno('latlong2', 'jifalops', 'Apache-2.0', 'https://pub.dev/packages/latlong2',
      uso: 'coordinate della mappa'),
  'flutter_map': ComponenteEsterno('flutter_map', 'fleaflet', 'BSD-3-Clause', 'https://github.com/fleaflet/flutter_map',
      uso: 'mappa del patrimonio'),
};

/// Riga dei crediti in fondo a una pagina: «Componenti esterni: X (autore, licenza) · Y ...» con i
/// link ai progetti. Le chiavi sconosciute si ignorano.
class CreditiPagina extends StatelessWidget {
  const CreditiPagina(this.chiavi, {super.key});
  final List<String> chiavi;

  @override
  Widget build(BuildContext context) {
    final voci = [
      for (final k in chiavi)
        if (componentiEsterni[k] case final c?) c,
    ];
    if (voci.isEmpty) return const SizedBox.shrink();
    final tema = Theme.of(context);
    final stile = tema.textTheme.bodySmall?.copyWith(color: tema.colorScheme.onSurfaceVariant);
    final link = stile?.copyWith(color: tema.colorScheme.primary, decoration: TextDecoration.underline);
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
      child: Wrap(
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          Text('Componenti esterni: ', style: stile),
          for (final (i, c) in voci.indexed) ...[
            if (i > 0) Text(' · ', style: stile),
            Tooltip(
              message: c.url,
              child: InkWell(
                onTap: () => launchUrl(Uri.parse(c.url), webOnlyWindowName: '_blank'),
                child: Text(c.nome, style: link),
              ),
            ),
            Text(' (${c.autore}, ${c.licenza})', style: stile),
          ],
        ],
      ),
    );
  }
}

/// Elenco completo dei componenti esterni (finestra Informazioni).
class ElencoComponentiEsterni extends StatelessWidget {
  const ElencoComponentiEsterni({super.key});

  @override
  Widget build(BuildContext context) {
    final stile = Theme.of(context).textTheme.bodySmall;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
      Text('Componenti e dati esterni', style: Theme.of(context).textTheme.titleSmall),
      const SizedBox(height: 4),
      for (final c in componentiEsterni.values)
        InkWell(
          onTap: () => launchUrl(Uri.parse(c.url), webOnlyWindowName: '_blank'),
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 2),
            child: Text('${c.nome} – ${c.autore}, ${c.licenza}${c.uso == null ? '' : ': ${c.uso}'}', style: stile),
          ),
        ),
    ]);
  }
}
