import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../util/nota_mappa.dart';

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
      uso: 'visure catastali da SISTER e dalla Consultazione personale (servizio visure-sister derivato)'),
  'searxng': ComponenteEsterno('SearXNG', 'SearXNG', 'AGPL-3.0', 'https://github.com/searxng/searxng',
      uso: 'motore di ricerca su internet gratuito sul server dell\'ente (Archivi → Ricerca web, contenitore searxng)'),
  'normattiva-mcp': ComponenteEsterno('normattiva-mcp', 'adellorto', 'MIT', 'https://github.com/adellorto/normattiva-mcp',
      uso: 'server MCP delle norme di Normattiva'),
  'istat-mcp': ComponenteEsterno('istat_mcp_server', 'Vincenzo Patruno e Andrea Borruso, onData', 'MIT',
      'https://github.com/ondata/istat_mcp_server',
      uso: 'server MCP delle statistiche ISTAT: indice FOI dei canoni (Affitti → Indici, contenitore mcp-istat)'),
  'istat-foi': ComponenteEsterno('Indici dei prezzi al consumo (FOI)', 'ISTAT', 'CC BY 4.0', 'https://esploradati.istat.it',
      uso: 'aggiornamento annuale dei canoni di locazione'),
  'supergateway': ComponenteEsterno('supergateway', 'Supercorp', 'MIT', 'https://github.com/supercorp-ai/supergateway',
      uso: 'espone in HTTP il server MCP di normattiva-mcp'),
  'zornade-mcp': ComponenteEsterno('zornade-mcp', 'Zornade', 'MIT', 'https://github.com/zornade/zornade-mcp',
      uso: 'server MCP dei dati catastali e territoriali'),
  'bettercallclaude-italia': ComponenteEsterno('BetterCallClaude Italia', 'Federico Cesconi', 'AGPL-3.0',
      'https://github.com/fedec65/bettercallclaude_italia',
      uso: 'logica del controllo delle uscite (modalità, discriminanti) ripresa da privacy-check.js'),
  'mikeoss': ComponenteEsterno('MikeOSS', 'open-legal-products', 'AGPL-3.0',
      'https://github.com/open-legal-products/mike',
      uso: 'idee riprese senza codice: citazioni verificate, ricerca nei documenti, versioni, approvazione delle scritture MCP, registro IA, secondo fattore, scansione dei segreti'),
  'normattiva': ComponenteEsterno('Normattiva', 'IPZS', 'CC BY 4.0', 'https://www.normattiva.it',
      uso: 'testi delle norme (API OpenData)'),
  'eur-lex': ComponenteEsterno('EUR-Lex (CELLAR)', 'Ufficio delle pubblicazioni dell\'Unione europea',
      'riuso consentito con citazione della fonte (Decisione 2011/833/UE)', 'https://eur-lex.europa.eu/content/legal-notice/legal-notice.html',
      uso: 'atti dell\'Unione europea in italiano: strumenti MCP eurlex_atto ed eurlex_cerca (endpoint SPARQL)'),
  'openga': ComponenteEsterno('OpenGA – open data della Giustizia amministrativa', 'Giustizia amministrativa',
      'CC BY 4.0', 'https://openga.giustizia-amministrativa.it/about',
      uso: 'metadati delle sentenze di TAR e Consiglio di Stato: strumento MCP giustizia_amministrativa_cerca'),
  'anac-opendata': ComponenteEsterno('Open data ANAC', 'ANAC', 'CC BY-SA 4.0', 'https://dati.anticorruzione.it/opendata',
      uso: 'banca dati nazionale dei contratti pubblici'),
  'istat-comuni': ComponenteEsterno('Elenco dei comuni italiani', 'ISTAT', 'CC BY 4.0',
      'https://www.istat.it/classificazione/codici-dei-comuni-delle-province-e-delle-regioni/',
      uso: 'comuni da importare in Popola da banche dati'),
  'mef-immobili': ComponenteEsterno('Patrimonio della PA – censimento immobili', 'MEF – Dipartimento del Tesoro',
      'CC BY 4.0', 'https://www.de.mef.gov.it', uso: 'proposte di sedi e coordinate (censimento MEF)'),
  'anncsu': ComponenteEsterno('ANNCSU – Archivio Nazionale dei Numeri Civici delle Strade Urbane',
      'Agenzia delle Entrate e ISTAT', 'CC BY 4.0', 'https://www.anncsu.gov.it/it/consultazione-dellarchivio/open-data/',
      uso: 'posizioni delle sedi dai numeri civici (indirizzari regionali open data, Popola da banche dati)'),
  'zornade-dati': ComponenteEsterno('Dati elaborati da Zornade', 'Zornade (cartografia catastale AdE)',
      'riuso con attribuzione', 'https://zornade.com/terms/', uso: 'particelle da importare nel catasto'),
  'eugenio': ComponenteEsterno('EuGEnio', 'Paolo Bianco – Stato Critico', 'AGPL-3.0',
      'https://github.com/statocritico/eugenio',
      uso: 'mappa del patrimonio (pagina «Modelli 3D»: ortofoto, confini, vista 3D) e archivi degli edifici 3D'),
  'ortofoto-agea': ComponenteEsterno('Ortofoto RGB AGEA 2022-2024', 'AGEA – Agenzia per le Erogazioni in Agricoltura',
      'CC BY 4.0', 'https://geoportale.agea.gov.it/legal-notes',
      uso: 'ortofoto della mappa, tutta Italia (Geoportale AGEA, tessere degli ImageServer Ortofoto_AgEA_<anno>)'),
  'openstreetmap': ComponenteEsterno('OpenStreetMap', 'contributori di OpenStreetMap', 'ODbL',
      'https://www.openstreetmap.org/copyright', uso: 'sfondo della mappa'),
  'catasto-ade': ComponenteEsterno('Cartografia catastale WMS', 'Agenzia delle Entrate', 'CC BY 4.0',
      'https://www.agenziaentrate.gov.it/portale/web/guest/schede/fabbricatiterreni/consultazione-cartografia-catastale',
      uso: 'particelle e fabbricati sulla mappa; contorni delle sedi (WFS INSPIRE delle particelle)'),
  'dbtr-er': ComponenteEsterno('DBTR – Database topografico regionale', 'Regione Emilia-Romagna', 'CC BY 4.0',
      'https://geoportale.regione.emilia-romagna.it',
      uso: 'corpi degli edifici delle sedi sulla mappa (archivi di EuGEnio)'),
  'comuni-json': ComponenteEsterno('comuni-json', 'Matteo Contrini (dati ISTAT, censimento 2011)', 'dati ISTAT, CC BY',
      'https://github.com/matteocontrini/comuni-json', uso: 'abitanti dei comuni per i nomi dei comuni sulla mappa'),
  'noto-sans': ComponenteEsterno('Noto Sans', 'The Noto Project Authors (glifi di protomaps/basemaps-assets)',
      'SIL OFL 1.1', 'https://github.com/protomaps/basemaps-assets',
      uso: 'caratteri delle etichette della mappa (inclusi in web/mappa3d/glyphs)'),
  'roboto-mono': ComponenteEsterno('Roboto Mono', 'The Roboto Mono Project Authors', 'Apache 2.0',
      'https://github.com/googlefonts/robotomono', uso: 'carattere dell\'editor delle macro (Strumenti → Macro, incluso nell\'app)'),
  'confini-istat': ComponenteEsterno('Confini delle unità amministrative (generalizzati)', 'ISTAT', 'CC BY 4.0',
      'https://www.istat.it/',
      uso: 'confini di regioni, province e comuni sulla mappa (via Gramscii, file di mappa di EuGEnio)'),
  'maplibre': ComponenteEsterno('MapLibre GL JS', 'MapLibre', 'BSD-3-Clause', 'https://github.com/maplibre/maplibre-gl-js',
      uso: 'mappa 2D e 3D del patrimonio (versione 5.24.0, inclusa in web/mappa3d)'),
  'pmtiles': ComponenteEsterno('PMTiles', 'Protomaps', 'BSD-3-Clause', 'https://github.com/protomaps/PMTiles',
      uso: 'lettura degli archivi degli edifici 3D (versione 4.4.1, inclusa in web/mappa3d)'),
  // BIM (24/12/2026): pacchetti npm del servizio `bim`, usati senza modifiche
  'thatopen': ComponenteEsterno('That Open Engine e Fragments', 'That Open Company', 'MIT', 'https://github.com/ThatOpen',
      uso: 'modelli BIM: conversione degli IFC in Fragments, visualizzatore 3D, BCF, IDS, sezioni e misure (servizio '
          'bim). Progetto indipendente: AURA non è un prodotto di That Open Company né è approvata da loro'),
  'web-ifc': ComponenteEsterno('web-ifc', 'That Open Company e contributori', 'MPL-2.0',
      'https://github.com/ThatOpen/engine_web-ifc', uso: 'lettura dei file IFC nel servizio bim (WebAssembly, non modificato)'),
  'three': ComponenteEsterno('three.js', 'Autori di three.js', 'MIT', 'https://github.com/mrdoob/three.js',
      uso: 'grafica 3D del visualizzatore BIM'),
  'three-mesh-bvh': ComponenteEsterno('three-mesh-bvh', 'Garrett Johnson', 'MIT', 'https://github.com/gkjohnson/three-mesh-bvh',
      uso: 'ricerca delle interferenze fra i modelli BIM'),
  // BIM, rilievi (25/12/2026): pacchetti Python del worker
  'numpy': ComponenteEsterno('NumPy', 'NumPy Developers', 'BSD-3-Clause', 'https://numpy.org',
      uso: 'preparazione delle nuvole di punti dei rilievi'),
  'lazrs': ComponenteEsterno('laz-rs', 'Thomas Montaigu', 'MIT', 'https://github.com/laz-rs/laz-rs-python',
      uso: 'lettura delle nuvole di punti LAZ'),
  'pye57': ComponenteEsterno('pye57', 'David Caron', 'MIT', 'https://github.com/davidcaron/pye57',
      uso: 'lettura delle nuvole di punti E57; contiene libE57Format (Boost Software License 1.0) e Xerces-C++ (Apache-2.0)'),
  'ifc': ComponenteEsterno('IFC, BCF e IDS', 'buildingSMART International', 'CC BY-ND 4.0 (documentazione degli standard)',
      'https://technical.buildingsmart.org/standards/', uso: 'nomi delle classi e delle proprietà openBIM e formati di scambio della voce BIM'),
  'bsdd': ComponenteEsterno('bSDD – buildingSMART Data Dictionary', 'buildingSMART International ed editori dei dizionari',
      'licenza indicata da ogni dizionario', 'https://www.buildingsmart.org/users/services/buildingsmart-data-dictionary/',
      uso: 'classi e proprietà da importare in BIM → Configurazione → Classi openBIM'),
};

/// Riga dei crediti in fondo a una pagina: «Componenti esterni: X (autore, licenza) · Y ...» con i
/// link ai progetti. Le chiavi sconosciute si ignorano.
class CreditiPagina extends StatelessWidget {
  const CreditiPagina(this.chiavi, {super.key}) : _sottoMappa = false;

  /// Sotto una mappa: sparisce quando si riduce a icona la nota della mappa (23/12/2026); l'icona nell'angolo della
  /// mappa le riapre tutte e due.
  const CreditiPagina.mappa(this.chiavi, {super.key}) : _sottoMappa = true;

  final List<String> chiavi;
  final bool _sottoMappa;

  @override
  Widget build(BuildContext context) => _sottoMappa
      ? ValueListenableBuilder(
          valueListenable: notaMappaChiusa,
          builder: (context, chiusa, _) => chiusa ? const SizedBox.shrink() : _riga(context),
        )
      : _riga(context);

  Widget _riga(BuildContext context) {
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
