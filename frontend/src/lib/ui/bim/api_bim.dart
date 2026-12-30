import '../../api/api_client.dart';
import 'comuni_bim.dart';
import 'stato_bim.dart';

/// Le chiamate della voce BIM usate da più schede (`/api/v1/bim`, api/src/routers/bim.py).
class ApiBim {
  const ApiBim(this.api);

  final ApiClient api;

  Future<List<Riga>> sedi({String q = '', String ambito = '', String comune = '', Set<String>? livelli, bool conModelli = false}) async =>
      elencoDi(
          await api.get('$percorsoBim/sedi', query: {
            'q': q,
            'ambito': ambito,
            if (comune.isNotEmpty) 'comune': comune,
            // tutti spenti = nessuna sede, come negli altri elenchi
            if (livelli != null) 'livelli': livelli.isEmpty ? 'nessuno' : livelli.join(','),
            if (conModelli) 'con_modelli': '1',
          }),
          'sedi');

  Future<List<Riga>> modelli(String sedeId) async =>
      elencoDi(await api.get('$percorsoBim/modelli', query: {'sede_id': sedeId}), 'modelli');

  /// I modelli della sede da aprire con queste versioni, se sono pronte.
  Future<List<ModelloAperto>> conVersioni(String sedeId, Iterable<Object?> versioni) async {
    final volute = {for (final v in versioni) '$v'};
    return [
      for (final m in await modelli(sedeId))
        for (final v in versioniDi(m))
          if (volute.contains('${v['id']}') && v['stato'] == 'pronto') aperto(m, v),
    ];
  }

  /// Contratti per codice, oggetto o CIG (Contratti → Contratti): vuoto se il gruppo non li vede.
  Future<List<Riga>> contratti(String q) async => elencoDi(
      await api.get('/api/v1/contratti/contratti', query: {'q': q, 'limit': '50'}), 'contratti');

  /// Padiglioni di una sede (id, etichetta).
  Future<List<Riga>> padiglioni(String sedeId) async => elencoDi(
      await api.get('/api/v1/patrimonio/padiglioni/voci', query: {'f.sede_id': sedeId, 'limite': '500'}), 'voci');
}

(String, String) testoContratto(Riga c) =>
    (testoDi(c['codice']), testoDi(c['titolo'] ?? c['oggetto'] ?? c['oggetto_breve']));

String nomeSede(Riga s) => [testoDi(s['codice']), testoDi(s['nome'] ?? s['denominazione'])].where((x) => x.isNotEmpty).join(' – ');

/// Le versioni di un modello, dalla più recente.
List<Riga> versioniDi(Riga modello) {
  final v = elencoDi(modello['versioni']);
  if (v.isEmpty && modello['ultima_versione'] is Map) v.add(oggettoDi(modello['ultima_versione']));
  v.sort((a, b) => ((b['numero'] as num?) ?? 0).compareTo((a['numero'] as num?) ?? 0));
  return v;
}

bool inLavorazione(Riga versione) => const {'in_coda', 'in_corso'}.contains(versione['stato']);

ModelloAperto aperto(Riga modello, Riga versione) => ModelloAperto(
      versione: '${versione['id']}',
      modello: '${modello['id']}',
      titolo: testoDi(modello['titolo']),
      disciplina: modello['disciplina'] as String?,
      numero: (versione['numero'] as num?)?.toInt(),
    );
