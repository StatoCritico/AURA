import 'dart:math' as math;

/// Fotovoltaico disegnato sulla mappa: posa, aree e potenza indicativa. Stesse formule di common/energia/geometria.py
/// (il server le rifà quando si salva) e di web/mappa3d/aura_fv.js; prove comuni in test/dati/fv_posa.json.

const moduloM = 2.3;
const distaccoFileM = 0.5;
const declinazione = 23.44;
const fileInclinazione = 30.0;
const fileAzimut = 180.0;

/// kWp per m² di moduli e, per le file, per m² in pianta (comprende le distanze).
const densitaModuli = 0.2;
const densitaFile = 0.1;

const _gradi = math.pi / 180;

typedef _Punto = (double, double);

double? numero(Object? v) => v is num ? v.toDouble() : double.tryParse('${v ?? ''}'.trim().replaceAll(',', '.'));

/// Anello di [lon, lat] in metri dal primo vertice (x est, y nord).
List<_Punto> _inMetri(List<dynamic> anello) {
  final p = [for (final v in anello) (numero((v as List)[0])!, numero(v[1])!)];
  final f = p[0].$2 * _gradi;
  final kx = 111412.84 * math.cos(f) - 93.5 * math.cos(3 * f) + 0.118 * math.cos(5 * f);
  final ky = 111132.92 - 559.82 * math.cos(2 * f) + 1.175 * math.cos(4 * f) - 0.0023 * math.cos(6 * f);
  return [for (final v in p) ((v.$1 - p[0].$1) * kx, (v.$2 - p[0].$2) * ky)];
}

double _area(List<_Punto> p) {
  var s = 0.0;
  for (var i = 0; i < p.length; i++) {
    final a = p[i], b = p[(i + 1) % p.length];
    s += a.$1 * b.$2 - b.$1 * a.$2;
  }
  return s.abs() / 2;
}

/// Area in pianta (m²) di un anello di [lon, lat].
double areaInPianta(List<dynamic> anello) => anello.length < 3 ? 0 : _area(_inMetri(anello));

/// Posa di una superficie: `piano`, `aderente` o `file`; se il disegno non la indica (vecchi) si ricava.
String posaDi(Map<String, dynamic> s, String? tipologia) {
  if (tipologia == 'terra') return 'file';
  if (tipologia == 'pensilina') return 'piano';
  final inclinata = (numero(s['inclinazione']) ?? 0) > 0;
  return switch (s['posa']) {
    'piano' => inclinata ? 'file' : 'piano',
    'aderente' => 'aderente',
    'file' => 'file',
    _ => inclinata ? 'aderente' : 'piano',
  };
}

/// Profondità in pianta di una fila e passo fra le file (m): nessuna ombra fra le file a mezzogiorno del solstizio
/// d'inverno.
(double, double) passoFile(double inclinazione, double azimut, double lat) {
  final b = inclinazione * _gradi, sole = math.max(5.0, 90 - lat.abs() - declinazione) * _gradi;
  final profonda = moduloM * math.cos(b);
  final ombra = moduloM * math.sin(b) / math.tan(sole) * math.cos((azimut - fileAzimut) * _gradi);
  return (profonda, profonda + math.max(distaccoFileM, ombra >= 0 ? ombra : -ombra - profonda));
}

List<_Punto> _taglia(List<_Punto> p, _Punto d, double da, double a) {
  for (final (limite, segno) in [(da, 1), (a, -1)]) {
    final fuori = <_Punto>[];
    for (var i = 0; i < p.length; i++) {
      final v = p[i], w = p[(i + 1) % p.length];
      final x = (v.$1 * d.$1 + v.$2 * d.$2 - limite) * segno, y = (w.$1 * d.$1 + w.$2 * d.$2 - limite) * segno;
      if (x >= 0) fuori.add(v);
      if ((x > 0 && y < 0) || (x < 0 && y > 0)) {
        final t = x / (x - y);
        fuori.add((v.$1 + (w.$1 - v.$1) * t, v.$2 + (w.$2 - v.$2) * t));
      }
    }
    if (fuori.length < 3) return const [];
    p = fuori;
  }
  return p;
}

/// Superficie vera dei moduli (m²): ÷ cos(inclinazione) sul piano inclinato, somma delle strisce per le file.
double areaModuli(Map<String, dynamic> s, String? tipologia) {
  final anello = s['anello'] as List;
  if (anello.length < 3) return 0;
  final posa = posaDi(s, tipologia), p = _inMetri(anello);
  final b = numero(s['inclinazione']) ?? (posa == 'file' ? fileInclinazione : 0);
  if (posa != 'file') return _area(p) / math.cos(b * _gradi);
  final az = numero(s['azimut']) ?? fileAzimut;
  final d = (math.sin(az * _gradi), math.cos(az * _gradi));
  final q = [for (final v in p) v.$1 * d.$1 + v.$2 * d.$2];
  final alto = q.reduce(math.max), basso = q.reduce(math.min);
  final (profonda, passo) = passoFile(b, az, numero((anello[0] as List)[1])!);
  final n = math.max(1, ((alto - basso - profonda) / passo + 1e-6).floor() + 1);
  var t = 0.0;
  for (var k = 0; k < n; k++) {
    t += _area(_taglia(p, d, alto - k * passo - profonda, alto - k * passo));
  }
  return t / math.cos(b * _gradi);
}

/// Potenza indicativa (kWp): moduli × 0,2; per le file area in pianta × 0,1. Un decimale, come il server.
double stimaKw(Iterable<Map<String, dynamic>> superfici, String? tipologia) {
  final kw = superfici.fold(
      0.0,
      (t, s) => t + (posaDi(s, tipologia) == 'file' ? areaInPianta(s['anello'] as List) * densitaFile : areaModuli(s, tipologia) * densitaModuli));
  return (kw * 10).round() / 10;
}

/// Verso della pensilina: perpendicolare al lato più lungo, dalla parte più vicina al sud.
double azimutLatoLungo(List<dynamic> anello) {
  final p = _inMetri(anello);
  var lungo = -1.0, az = fileAzimut;
  for (var i = 0; i < p.length; i++) {
    final a = p[i], b = p[(i + 1) % p.length], dx = b.$1 - a.$1, dy = b.$2 - a.$2, l = math.sqrt(dx * dx + dy * dy);
    if (l > lungo + 0.01) {
      lungo = l;
      az = (math.atan2(dx, dy) / _gradi + 90 + 720) % 180;
    }
  }
  return ((az < 90 ? az + 180 : az).round() % 360).toDouble();
}

/// Metri fra due punti (lon, lat) vicini.
double distanzaM(double lonA, double latA, double lonB, double latB) {
  final p = _inMetri([[lonA, latA], [lonB, latB]])[1];
  return math.sqrt(p.$1 * p.$1 + p.$2 * p.$2);
}
