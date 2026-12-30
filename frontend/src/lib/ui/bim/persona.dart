import 'dart:async';

import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../comuni.dart';
import 'comuni_bim.dart';

/// Una persona scelta: un utente di AURA ([id]) o, dove si può, solo un nome.
@immutable
class PersonaScelta {
  const PersonaScelta({this.id, this.nome = ''});

  final String? id;
  final String nome;
}

/// Campo con completamento automatico fra gli utenti attivi dell'ente (`GET /utenti`). [libero]: si può anche scrivere il nome di
/// qualcuno che non è in AURA. [per]: `segnalazioni`, o `versione`/`serie` per chi può verificare e approvare.
class CampoPersona extends StatefulWidget {
  const CampoPersona({super.key, required this.etichetta, required this.valore, required this.onCambia, this.libero = false, this.per = 'segnalazioni'});

  final String etichetta;
  final PersonaScelta valore;
  final ValueChanged<PersonaScelta> onCambia;
  final bool libero;
  final String per;

  @override
  State<CampoPersona> createState() => _CampoPersonaState();
}

class _CampoPersonaState extends State<CampoPersona> {
  late final _testo = TextEditingController(text: widget.valore.nome);
  final _fuoco = FocusNode();
  late PersonaScelta _scelta = widget.valore;
  String? _errore;
  int _giro = 0;

  @override
  void dispose() {
    _testo.dispose();
    _fuoco.dispose();
    super.dispose();
  }

  void _cambia(PersonaScelta p) {
    setState(() => _scelta = p);
    widget.onCambia(p);
  }

  Future<List<Riga>> _cerca(String q) async {
    final giro = ++_giro;
    if (_scelta.id != null && q == _scelta.nome) return const [];
    final api = apiDi(context);
    await Future<void>.delayed(const Duration(milliseconds: 250)); // si aspetta che finisca di scrivere
    if (giro != _giro || !mounted) return const [];
    try {
      final voci = elencoDi(await api.get('$percorsoBim/utenti', query: {'q': q.trim(), 'per': widget.per}));
      if (mounted && _errore != null) setState(() => _errore = null);
      return giro == _giro ? voci : const [];
    } catch (e) {
      if (mounted) setState(() => _errore = 'Elenco degli utenti non disponibile: $e');
      return const [];
    }
  }

  @override
  Widget build(BuildContext context) => LayoutBuilder(
        builder: (context, spazio) => RawAutocomplete<Riga>(
          textEditingController: _testo,
          focusNode: _fuoco,
          displayStringForOption: (u) => testoDi(u['nome']),
          optionsBuilder: (v) => _cerca(v.text),
          onSelected: (u) => _cambia(PersonaScelta(id: '${u['id']}', nome: testoDi(u['nome']))),
          fieldViewBuilder: (context, testo, fuoco, invia) => TextField(
            controller: testo,
            focusNode: fuoco,
            onSubmitted: (_) => invia(),
            onChanged: (v) {
              if (v.trim() != _scelta.nome) _cambia(PersonaScelta(nome: v.trim()));
            },
            decoration: InputDecoration(
              labelText: widget.etichetta,
              isDense: true,
              errorText: _errore,
              errorMaxLines: 3,
              helperMaxLines: 3,
              helperText: _scelta.id != null
                  ? 'Utente di AURA: riceve gli avvisi'
                  : _scelta.nome.isEmpty
                      ? (widget.libero ? 'Scrivi per cercare fra gli utenti, o il nome di un esterno' : 'Scrivi per cercare fra gli utenti')
                      : (widget.libero ? 'Nome esterno: non riceve avvisi da AURA' : 'Scegli una persona dall\'elenco'),
              suffixIcon: _scelta.nome.isEmpty
                  ? const Icon(Icons.person_search_outlined, size: 18)
                  : IconButton(
                      tooltip: 'Togli: ${widget.etichetta}',
                      icon: const Icon(Icons.clear, size: 18),
                      onPressed: () {
                        testo.clear();
                        _cambia(const PersonaScelta());
                      },
                    ),
            ),
          ),
          optionsViewBuilder: (context, scegli, voci) => Align(
            alignment: Alignment.topLeft,
            child: PointerInterceptor(
              child: Material(
                elevation: 4,
                borderRadius: BorderRadius.circular(8),
                child: ConstrainedBox(
                  constraints: BoxConstraints(maxHeight: 260, maxWidth: spazio.maxWidth),
                  child: ListView(padding: EdgeInsets.zero, shrinkWrap: true, children: [
                    for (final u in voci)
                      ListTile(
                        key: ValueKey('persona-${u['id']}'),
                        dense: true,
                        title: Text(testoDi(u['nome'])),
                        subtitle: Text([
                          testoDi(u['ufficio']).isEmpty ? testoDi(u['utente']) : testoDi(u['ufficio']),
                          if (u['accesso'] == false) 'non vede questa scheda di BIM',
                        ].join(' · ')),
                        onTap: () => scegli(u),
                      ),
                  ]),
                ),
              ),
            ),
          ),
        ),
      );
}
