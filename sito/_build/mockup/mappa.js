// Mappa disegnata in locale (nessuna tessera esterna): ortofoto stilizzata, strade, particelle catastali,
// sagome degli edifici, sedi; vista 2D dall'alto e vista 3D in prospettiva con gli edifici estrusi.
'use strict';
const Mappa = (() => {
  function rng(seme) { let s = seme >>> 0; return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; }
  const pt = p => p.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ');

  // ---- scena della sede (mondo 1200 × 800) --------------------------------------------------------
  function scenaSede(seme = 7) {
    const r = rng(seme);
    const campi = [];
    const toniCampi = ['#8f9d63', '#a3a56e', '#b4a774', '#7f9156', '#9caf6c', '#c2b483', '#8a8f5a', '#a99b6b', '#6f8a4e', '#b9ae7c'];
    // campi a ovest e a nord-est, ruotati di qualche grado
    for (let gx = -2; gx < 8; gx++) for (let gy = -2; gy < 7; gy++) {
      const w = 150 + r() * 40, h = 120 + r() * 50, x = gx * 165 + (gy % 2) * 30, y = gy * 140;
      const a = -0.12, ca = Math.cos(a), sa = Math.sin(a);
      const q = [[0, 0], [w, 0], [w, h], [0, h]].map(([u, v]) => [x + u * ca - v * sa + r() * 8, y + u * sa + v * ca + r() * 8]);
      campi.push({ p: q, c: toniCampi[Math.floor(r() * toniCampi.length)] });
    }
    // area urbana (centro-sud): isolati con edifici
    const isolati = [], edifici = [], alberi = [];
    for (let i = 0; i < 6; i++) for (let j = 0; j < 4; j++) {
      const x0 = 640 + i * 95, y0 = 430 + j * 92;
      if (x0 > 1180) continue;
      isolati.push([[x0, y0], [x0 + 82, y0], [x0 + 82, y0 + 80], [x0, y0 + 80]]);
      const n = 2 + Math.floor(r() * 3);
      for (let k = 0; k < n; k++) {
        const w = 22 + r() * 26, h = 18 + r() * 24, ex = x0 + 4 + r() * (78 - w), ey = y0 + 4 + r() * (76 - h);
        edifici.push({ p: [[ex, ey], [ex + w, ey], [ex + w, ey + h], [ex, ey + h]], h: 8 + r() * 14, c: r() < .55 ? '#b36d52' : (r() < .5 ? '#a39f98' : '#c9c1b0'), tetto: r() < .5 });
      }
    }
    // complesso ospedaliero (sede): monoblocco a L, padiglioni, centrale
    const ospedale = [
      { p: [[330, 250], [560, 250], [560, 330], [420, 330], [420, 470], [330, 470]], h: 36, c: '#d7d2c8', nome: 'Monoblocco' },
      { p: [[590, 260], [690, 260], [690, 360], [590, 360]], h: 22, c: '#c7c0b2', nome: 'Padiglione B' },
      { p: [[460, 370], [560, 370], [560, 440], [460, 440]], h: 16, c: '#b9ad9a', nome: 'Padiglione C' },
      { p: [[600, 395], [660, 395], [660, 440], [600, 440]], h: 10, c: '#9e9a93', nome: 'Centrale tecnologica' },
      { p: [[250, 300], [310, 300], [310, 400], [250, 400]], h: 12, c: '#c3b59f', nome: 'Padiglione Servizi' },
    ];
    for (const e of ospedale) edifici.push({ ...e, sede: true });
    // parcheggi e alberature attorno all'ospedale
    const parcheggi = [[[230, 420], [320, 420], [320, 500], [230, 500]], [[440, 480], [620, 480], [620, 520], [440, 520]]];
    for (let k = 0; k < 70; k++) alberi.push([180 + r() * 560, 200 + r() * 340, 5 + r() * 6]);
    for (let k = 0; k < 120; k++) alberi.push([r() * 1200, r() * 800, 4 + r() * 7]);
    // strade
    const strade = [
      { p: [[-20, 215], [400, 210], [760, 225], [1220, 260]], w: 12, nome: 'Via dei Tigli' },
      { p: [[210, -20], [215, 300], [205, 560], [190, 820]], w: 10, nome: 'Via Fonte Nuova' },
      { p: [[720, -20], [725, 230], [715, 420], [720, 820]], w: 11, nome: 'Viale Europa' },
      { p: [[200, 545], [640, 540], [1220, 548]], w: 9, nome: 'Via del Mercato' },
      { p: [[635, 420], [1220, 410]], w: 7 }, { p: [[635, 512], [1220, 505]], w: 7 }, { p: [[830, 410], [830, 820]], w: 7 },
      { p: [[925, 410], [925, 820]], w: 6 }, { p: [[1020, 410], [1020, 820]], w: 6 },
      { p: [[330, 470], [330, 545]], w: 6 }, { p: [[560, 300], [590, 300]], w: 5 },
    ];
    const fiume = [[-20, 640], [180, 660], [380, 690], [560, 760], [700, 820]];
    // particelle catastali (foglio 251)
    const particelle = [
      { n: '118', p: [[300, 238], [575, 238], [575, 480], [300, 480]], stato: 'sede' },
      { n: '119', p: [[575, 238], [705, 245], [705, 455], [575, 455]], stato: 'sede' },
      { n: '342', p: [[230, 285], [300, 285], [300, 505], [225, 505]], stato: 'aggiungi' },
      { n: '343', p: [[300, 480], [630, 480], [630, 530], [300, 530]], stato: 'aggiungi' },
      { n: '121', p: [[705, 245], [712, 245], [712, 455], [705, 455]], stato: '' },
      { n: '96', p: [[225, 140], [705, 140], [705, 205], [225, 205]], stato: '' },
      { n: '97', p: [[705, 140], [900, 150], [900, 210], [705, 205]], stato: 'altra' },
      { n: '355', p: [[60, 230], [200, 230], [200, 420], [60, 420]], stato: 'togli' },
      { n: '356', p: [[60, 420], [200, 420], [195, 560], [55, 560]], stato: '' },
      { n: '410', p: [[640, 430], [722, 430], [722, 510], [640, 510]], stato: '' },
      { n: '411', p: [[735, 430], [820, 430], [820, 510], [735, 510]], stato: '' },
      { n: '512', p: [[60, 40], [205, 40], [205, 200], [60, 200]], stato: '' },
      { n: '88', p: [[225, 30], [700, 30], [700, 135], [225, 135]], stato: '' },
      { n: '415', p: [[735, 520], [820, 520], [820, 600], [735, 600]], stato: '' },
      { n: '640', p: [[220, 560], [620, 560], [620, 640], [220, 630]], stato: '' },
    ];
    return { campi, isolati, edifici, alberi, strade, fiume, particelle, parcheggi };
  }

  const coloriId = { sede: '#1E88E5', aggiungi: '#2E9D4F', togli: '#E53935', altra: '#F08A00' };

  // ---- 2D ---------------------------------------------------------------------------------------
  function svgSede(o = {}) {
    const s = scenaSede(o.seme || 7);
    const W = 1200, H = 800;
    const filtro = `<defs>
      <filter id="grana" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves="2" seed="3" result="n"/>
        <feColorMatrix in="n" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 .22 0" result="g"/><feComposite in="g" in2="SourceGraphic" operator="in" result="gg"/>
        <feBlend in="SourceGraphic" in2="gg" mode="multiply"/></filter>
      <filter id="macchie"><feTurbulence type="fractalNoise" baseFrequency=".012" numOctaves="3" seed="9"/><feColorMatrix type="matrix" values="0 0 0 0 .25  0 0 0 0 .3  0 0 0 0 .15  0 0 0 .35 0"/></filter>
      <filter id="ombra"><feGaussianBlur stdDeviation="1.6"/></filter>
      <pattern id="retino" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="8" height="8" fill="rgba(30,136,229,.30)"/><line x1="0" y1="0" x2="0" y2="8" stroke="rgba(30,136,229,.55)" stroke-width="2"/></pattern>
    </defs>`;
    let g = `<g filter="url(#grana)"><rect x="-50" y="-50" width="${W + 100}" height="${H + 100}" fill="#9aa56c"/>`;
    g += s.campi.map(c => `<polygon points="${pt(c.p)}" fill="${c.c}" stroke="rgba(70,70,40,.25)" stroke-width="1.5"/>`).join('');
    g += `<rect x="-50" y="-50" width="${W + 100}" height="${H + 100}" filter="url(#macchie)"/>`;
    // area urbanizzata
    g += `<polygon points="610,400 1230,395 1230,830 600,830" fill="#a8a294"/><polygon points="220,225 720,225 715,535 215,540" fill="#b5ae9b"/>`;
    g += s.isolati.map(p => `<polygon points="${pt(p)}" fill="#bdb6a4"/>`).join('');
    g += s.parcheggi.map(p => `<polygon points="${pt(p)}" fill="#8e8c88"/>` +
      Array.from({ length: 9 }, (_, i) => `<line x1="${p[0][0] + 6 + i * 10}" y1="${p[0][1] + 4}" x2="${p[0][0] + 6 + i * 10}" y2="${p[0][1] + 22}" stroke="#d9d9d4" stroke-width=".8"/>`).join('')).join('');
    g += `<polyline points="${pt(s.fiume)}" fill="none" stroke="#4f6f66" stroke-width="18" stroke-linecap="round"/><polyline points="${pt(s.fiume)}" fill="none" stroke="#5e8178" stroke-width="12"/>`;
    g += s.strade.map(t => `<polyline points="${pt(t.p)}" fill="none" stroke="#7d7a73" stroke-width="${t.w + 3}" stroke-linecap="round" stroke-linejoin="round"/>` +
      `<polyline points="${pt(t.p)}" fill="none" stroke="#b9b6ae" stroke-width="${t.w}" stroke-linecap="round" stroke-linejoin="round"/>`).join('');
    g += s.alberi.map(([x, y, rr]) => `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${rr.toFixed(1)}" fill="#3f5a2c" opacity=".85"/>`).join('');
    // edifici con ombra
    g += s.edifici.map(e => `<polygon points="${pt(e.p.map(([x, y]) => [x + e.h * .25, y + e.h * .2]))}" fill="rgba(0,0,0,.35)" filter="url(#ombra)"/>`).join('');
    g += s.edifici.map(e => `<polygon points="${pt(e.p)}" fill="${e.c}" stroke="rgba(60,50,40,.45)" stroke-width=".8"/>` +
      (e.tetto ? `<line x1="${e.p[0][0]}" y1="${(e.p[0][1] + e.p[2][1]) / 2}" x2="${e.p[1][0]}" y2="${(e.p[0][1] + e.p[2][1]) / 2}" stroke="rgba(0,0,0,.25)" stroke-width="1"/>` : '')).join('');
    // ospedale: dettagli del tetto (impianti)
    g += `<rect x="350" y="268" width="26" height="14" fill="#8f8f8f"/><rect x="390" y="268" width="26" height="14" fill="#8f8f8f"/><rect x="480" y="280" width="40" height="18" fill="#a6a6a6"/><circle cx="640" cy="300" r="14" fill="#bfbfbf" stroke="#999"/>`;
    g += '</g>';
    // livelli vettoriali
    let v = '';
    if (o.contorni !== false && !o.identifica) {
      v += `<polygon points="300,238 705,245 705,455 575,455 575,480 300,480" fill="url(#retino)" stroke="#1E88E5" stroke-width="2.5"/>`;
    }
    if (o.particelle !== false) {
      v += s.particelle.map(p => {
        const c = o.identifica ? coloriId[p.stato] : null;
        const cx = p.p.reduce((a, q) => a + q[0], 0) / p.p.length, cy = p.p.reduce((a, q) => a + q[1], 0) / p.p.length;
        return `<polygon points="${pt(p.p)}" fill="${c ? c + '33' : 'none'}" stroke="${c || '#FFE082'}" stroke-width="${c ? 2.5 : 1.2}"/>` +
          `<text x="${cx}" y="${cy + 4}" text-anchor="middle" font-size="${c ? 13 : 11}" font-weight="${c ? 700 : 500}" fill="${c ? '#fff' : '#FFF59D'}" stroke="rgba(0,0,0,.65)" stroke-width="3" paint-order="stroke">${p.n}</text>`;
      }).join('');
    }
    if (o.edificiContorni) v += s.edifici.filter(e => e.sede).map(e => `<polygon points="${pt(e.p)}" fill="none" stroke="#fff" stroke-width="1.5" stroke-dasharray="4 3"/>`).join('');
    // nomi delle strade
    v += `<text x="470" y="204" font-size="12" fill="#333" stroke="rgba(255,255,255,.85)" stroke-width="3" paint-order="stroke" transform="rotate(1.5 470 204)">${o.via || 'Via dei Tigli'}</text>`;
    v += `<text x="742" y="160" font-size="12" fill="#333" stroke="rgba(255,255,255,.85)" stroke-width="3" paint-order="stroke" transform="rotate(88 742 160)">Viale Europa</text>`;
    v += `<text x="880" y="537" font-size="12" fill="#333" stroke="rgba(255,255,255,.85)" stroke-width="3" paint-order="stroke">Via del Mercato</text>`;
    // simbolo della sede (anello) e nome
    if (!o.identifica) {
      v += `<circle cx="470" cy="350" r="15" fill="none" stroke="#1A1A1A" stroke-width="9"/><circle cx="470" cy="350" r="15" fill="none" stroke="#6AB0F0" stroke-width="6"/>` +
        `<text x="470" y="384" text-anchor="middle" font-size="14" font-weight="700" fill="#0D2A4A" stroke="#fff" stroke-width="4" paint-order="stroke">${o.nome || 'Ospedale Centrale'}</text>` +
        `<text x="470" y="400" text-anchor="middle" font-size="12" font-weight="500" fill="#0D2A4A" stroke="#fff" stroke-width="3" paint-order="stroke">${o.codice || '2OSP'}</text>`;
      if (!o.codice || o.codice === '2OSP') v += simbolo(905, 470, 'cerchio', '#1E88E5', 9) + `<text x="905" y="492" text-anchor="middle" font-size="12" font-weight="500" fill="#0D2A4A" stroke="#fff" stroke-width="3" paint-order="stroke">2POL</text>`;
    } else {
      v += `<g transform="translate(470 352)"><path d="M0 0 C-10 -14 -14 -20 -14 -27 A14 14 0 1 1 14 -27 C14 -20 10 -14 0 0Z" fill="#E53935" stroke="#7a1010" stroke-width="1.5"/><circle cx="0" cy="-27" r="5" fill="#fff"/></g>`;
    }
    return `<svg class="terreno" viewBox="${o.vb || '20 50 960 640'}" preserveAspectRatio="xMidYMid slice">${filtro}${g}${v}</svg>`;
  }

  function simbolo(x, y, forma, colore, r) {
    const b = 'stroke="#1A1A1A" stroke-width="1.8"';
    if (forma === 'rombo') return `<polygon points="${x},${y - r} ${x + r},${y} ${x},${y + r} ${x - r},${y}" fill="${colore}" ${b}/>`;
    if (forma === 'triangolo') return `<polygon points="${x},${y - r} ${x + r},${y + r * .8} ${x - r},${y + r * .8}" fill="${colore}" ${b}/>`;
    return `<circle cx="${x}" cy="${y}" r="${r}" fill="${colore}" ${b}/>`;
  }
  const tono = (hex, f) => {
    const n = parseInt(hex.slice(1), 16); const c = [n >> 16, (n >> 8) & 255, n & 255].map(v => Math.round(f >= 0 ? v + (255 - v) * f : v * (1 + f)));
    return '#' + c.map(v => v.toString(16).padStart(2, '0')).join('');
  };

  // ---- territorio (vista d'insieme delle sedi) ---------------------------------------------------
  function svgTerritorio(o = {}) {
    const r = rng(21);
    const W = 1000, H = 700;
    let g = `<defs><filter id="grana2"><feTurbulence type="fractalNoise" baseFrequency=".035" numOctaves="4" seed="5"/>
      <feColorMatrix type="matrix" values="0 0 0 0 .32  0 0 0 0 .38  0 0 0 0 .22  0 0 0 .55 0"/></filter>
      <filter id="grana3"><feTurbulence type="fractalNoise" baseFrequency=".6" numOctaves="2" seed="2"/><feColorMatrix type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 .18 0"/></filter></defs>`;
    g += `<rect width="${W}" height="${H}" fill="#93a06a"/>`;
    // mosaico dei campi: blocchi ruotati con appezzamenti di colori diversi
    const toni = ['#9aa66a', '#aeb07a', '#c0b585', '#8b9a5c', '#a7a06c', '#b8ad7c', '#7f8f52', '#c9bf92', '#96a46b', '#a9b582'];
    let campi = '';
    for (let by = -1; by < 9; by++) for (let bx = -1; bx < 12; bx++) {
      const a = (r() - .5) * .5, ox = bx * 95 + r() * 20, oy = by * 85 + r() * 20;
      const ca = Math.cos(a), sa = Math.sin(a);
      for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) {
        if (r() < .12) continue;
        const w = 20 + r() * 8, h = 18 + r() * 8, u = i * 24, v = j * 22;
        const q = [[u, v], [u + w, v], [u + w, v + h], [u, v + h]].map(([x, y]) => [ox + x * ca - y * sa, oy + x * sa + y * ca]);
        campi += `<polygon points="${pt(q)}" fill="${toni[Math.floor(r() * toni.length)]}"/>`;
      }
    }
    g += `<g opacity=".9">${campi}</g>`;
    g += `<rect width="${W}" height="${H}" filter="url(#grana2)" opacity=".7"/>`;
    // rilievi boscosi (a est e a nord) e centri abitati
    g += `<filter id="sfuma"><feGaussianBlur stdDeviation="14"/></filter><g filter="url(#sfuma)">`;
    for (let k = 0; k < 26; k++) { const x = 560 + r() * 460, y = r() * 360; g += `<ellipse cx="${x}" cy="${y}" rx="${40 + r() * 70}" ry="${25 + r() * 45}" fill="#55683a" opacity=".55"/>`; }
    for (let k = 0; k < 10; k++) { const x = r() * 300, y = 520 + r() * 180; g += `<ellipse cx="${x}" cy="${y}" rx="${40 + r() * 60}" ry="${25 + r() * 35}" fill="#5d6f40" opacity=".5"/>`; }
    g += '</g>';
    const citta = [[410, 325, 34], [742, 400, 26], [782, 620, 30], [250, 110, 20], [620, 85, 18], [838, 520, 20], [440, 540, 14], [180, 620, 16], [610, 268, 14], [300, 380, 12], [168, 490, 10], [575, 650, 12]];
    g += citta.map(([x, y, rr]) => { let c = `<g opacity=".85">`; for (let k = 0; k < 18; k++) c += `<rect x="${x + (r() - .5) * rr * 1.6}" y="${y + (r() - .5) * rr * 1.3}" width="${3 + r() * 6}" height="${3 + r() * 5}" fill="${r() < .5 ? '#a69f94' : '#b8705a'}"/>`; return c + `<ellipse cx="${x}" cy="${y}" rx="${rr}" ry="${rr * .75}" fill="#a8a399" opacity=".55"/></g>`; }).join('');
    g += `<rect width="${W}" height="${H}" filter="url(#grana3)"/>`;
    // lago a ovest
    g += `<path d="M92 338 C 100 300, 140 286, 168 296 C 190 274, 232 280, 246 306 C 262 330, 268 352, 252 372 C 246 398, 226 424, 196 420 C 170 432, 132 428, 116 404 C 96 392, 80 366, 92 338Z" fill="#46697a"/><path d="M150 330 C 160 322, 172 326, 170 336 C 166 344, 152 342, 150 330Z" fill="#7d8f58"/>`;
    // fiume
    g += `<path d="M380 -10 C 400 120, 470 200, 455 320 S 520 520, 600 710" fill="none" stroke="#4f7078" stroke-width="5"/>`;
    // strade principali
    g += `<path d="M-10 420 C 200 400, 380 380, 470 330 S 760 250, 1010 230" fill="none" stroke="#e8d9a0" stroke-width="3"/>` +
      `<path d="M470 -10 C 470 200, 520 330, 560 450 S 640 650, 700 710" fill="none" stroke="#e8d9a0" stroke-width="3"/>` +
      `<path d="M560 450 C 650 470, 800 520, 1010 560" fill="none" stroke="#e8d9a0" stroke-width="2.5"/>`;
    // confini dei comuni
    const confini = ['M0 250 L 220 230 L 330 140 L 420 0', 'M220 230 L 300 400 L 260 560 L 300 700', 'M330 140 L 520 180 L 640 90 L 700 0', 'M300 400 L 520 380 L 640 300 L 780 330 L 1000 300',
      'M520 180 L 520 380', 'M640 300 L 600 520 L 450 700', 'M600 520 L 820 560 L 900 700', 'M780 330 L 820 560', 'M640 90 L 820 160 L 1000 120'];
    g += confini.map(d => `<path d="${d}" fill="none" stroke="rgba(255,255,255,.55)" stroke-width="1.3" stroke-dasharray="5 3"/>`).join('');
    g += `<path d="M10 10 L 990 10 L 990 690 L 10 690Z" fill="none" stroke="rgba(180,80,180,.7)" stroke-width="2.5" stroke-dasharray="10 4"/>`;
    // nomi dei comuni
    const nomi = [['Città di Castello', 230, 90], ['Gubbio', 600, 70], ['Perugia', 400, 300], ['Assisi', 600, 250], ['Magione', 150, 470], ['Corciano', 280, 360],
      ['Foligno', 720, 380], ['Spoleto', 820, 500], ['Todi', 420, 520], ['Orvieto', 160, 640], ['Terni', 760, 640], ['Narni', 560, 660]];
    g += nomi.map(([n, x, y]) => `<text x="${x}" y="${y}" text-anchor="middle" font-size="13" fill="#222" stroke="rgba(255,255,255,.8)" stroke-width="3" paint-order="stroke">${n}</text>`).join('');
    // sedi
    const pos = { '2OSP': [430, 322], '2CDC': [452, 300], '2POL': [410, 338], '2ASS': [610, 272], '1OCC': [250, 112], '1GUB': [622, 92], '3FOL': [742, 400], '3SPO': [838, 522],
      '3MAG': [760, 412], '4TOD': [440, 542], '4ORV': [178, 618], '5MAG': [168, 492], '5COR': [300, 382], '6TER': [782, 618], '6NAR': [580, 640], '6EXS': [610, 610],
      '2T01': [372, 352], '4T02': [200, 600], '3T03': [705, 425], '1EXO': [270, 128] };
    const colore = { edificio: '#1E88E5', terreno: '#2E9D4F' };
    const sedi = window.D.sedi.filter(s => !o.ambito || s.ambito === o.ambito);
    let simb = '', etich = '';
    for (const s of sedi) {
      const [x, y] = pos[s.codice] || [500, 350];
      const liv = s.categoria === 'ospedale' ? 1 : s.categoria === 'distretto' ? 2 : 3;
      const sc = liv === 1 ? 1.25 : liv === 2 ? 1 : .75, luce = liv === 1 ? .38 : liv === 2 ? 0 : -.32;
      const c = s.dismessa ? '#9A9A9A' : tono(colore[s.tipo], luce);
      simb += simbolo(x, y, s.tipo === 'terreno' ? 'rombo' : 'cerchio', c, 7 * sc);
      if (liv === 1 && !s.dismessa) etich += `<text x="${x + 12}" y="${y + 4}" font-size="12.5" font-weight="700" fill="#0D2A4A" stroke="#fff" stroke-width="3.5" paint-order="stroke">${s.denominazione}</text>`;
      else if (liv <= 2 && !s.dismessa) etich += `<text x="${x + 10}" y="${y + 4}" font-size="11" font-weight="500" fill="#0D2A4A" stroke="#fff" stroke-width="3" paint-order="stroke">${s.codice}</text>`;
    }
    let popup = '';
    return `<svg class="terreno" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid slice">${g}${simb}${etich}${popup}</svg>`;
  }

  // ---- 3D ---------------------------------------------------------------------------------------
  function svgTreD(o = {}) {
    const s = scenaSede(o.seme || 7);
    const W = 1000, H = 640, oriz = 120, xc = 470, ycam = 980, hcam = 260, k = 1500, ruota = o.ruota ?? -0.18;
    const cr = Math.cos(ruota), sr = Math.sin(ruota);
    const proj = ([x, y], h = 0) => {
      const dx = x - xc, dy = y - 380; const rx = dx * cr - dy * sr, ry = dx * sr + dy * cr;
      const z = ycam - (ry + 380) + 0.0001; const zz = Math.max(z, 40);
      return [W / 2 + k * rx / zz * .55, oriz + k * (hcam - h) / zz * .55 - 120];
    };
    const P = (poly, h) => pt(poly.map(q => proj(q, h)));
    let g = `<defs><linearGradient id="cielo" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#9DB8D6"/><stop offset="1" stop-color="#E4ECF2"/></linearGradient>
      <filter id="grana4"><feTurbulence type="fractalNoise" baseFrequency=".8" numOctaves="2" seed="4"/><feColorMatrix type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 .2 0"/></filter>
      <linearGradient id="nebbia" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#E4ECF2" stop-opacity=".95"/><stop offset="1" stop-color="#E4ECF2" stop-opacity="0"/></linearGradient></defs>`;
    g += `<rect width="${W}" height="${H}" fill="#9aa56c"/>`;
    const terreno = [];
    terreno.push(...s.campi.map(c => `<polygon points="${P(c.p, 0)}" fill="${c.c}" stroke="rgba(70,70,40,.25)"/>`));
    terreno.push(`<polygon points="${P([[610, 400], [1230, 395], [1230, 830], [600, 830]], 0)}" fill="#a8a294"/>`, `<polygon points="${P([[220, 225], [720, 225], [715, 535], [215, 540]], 0)}" fill="#b5ae9b"/>`);
    terreno.push(...s.isolati.map(p => `<polygon points="${P(p, 0)}" fill="#bdb6a4"/>`));
    terreno.push(...s.strade.map(t => `<polyline points="${P(t.p, 0)}" fill="none" stroke="#a5a29a" stroke-width="${t.w * .9}" stroke-linejoin="round"/>`));
    terreno.push(`<polyline points="${P(s.fiume, 0)}" fill="none" stroke="#5e8178" stroke-width="10"/>`);
    terreno.push(`<polygon points="${P([[300, 238], [705, 245], [705, 455], [575, 455], [575, 480], [300, 480]], 0)}" fill="rgba(30,136,229,.28)" stroke="#1E88E5" stroke-width="2"/>`);
    terreno.push(...s.alberi.map(([x, y, rr]) => { const [a, b] = proj([x, y], 0); const [, b2] = proj([x, y], rr * 2.2); const sz = Math.max(1, (b - b2) * .32); return `<ellipse cx="${a.toFixed(1)}" cy="${(b - sz * .6).toFixed(1)}" rx="${sz.toFixed(1)}" ry="${(sz * .9).toFixed(1)}" fill="#3f5a2c" opacity=".9"/>`; }));
    g += `<g>${terreno.join('')}</g><rect width="${W}" height="${H}" filter="url(#grana4)"/>`;
    // edifici: pareti ordinate dalla più lontana
    const pareti = [];
    for (const e of s.edifici) {
      const n = e.p.length;
      for (let i = 0; i < n; i++) {
        const a = e.p[i], b = e.p[(i + 1) % n];
        const mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
        const [, my] = proj(mid, 0);
        const nx = b[1] - a[1], ny = -(b[0] - a[0]);
        const luce = Math.max(0, (nx * .4 + ny * .9) / Math.hypot(nx, ny));
        let fin = '';
        if (o.modello) {
          const H = e.h * 2.4, piani = Math.max(1, Math.floor(e.h / 3.4)), lung = Math.hypot(b[0] - a[0], b[1] - a[1]), n = Math.max(1, Math.floor(lung / 9));
          const L = (u, v) => { const p0 = proj([a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u], H * v); return p0; };
          for (let f = 0; f < piani; f++) for (let w = 0; w < n; w++) {
            const u0 = (w + .3) / n, u1 = (w + .7) / n, v0 = (f + .35) / piani, v1 = (f + .75) / piani;
            fin += `<polygon points="${pt([L(u0, v0), L(u1, v0), L(u1, v1), L(u0, v1)])}" fill="rgba(40,55,75,.55)"/>`;
          }
        }
        pareti.push({ d: my, svg: `<polygon points="${pt([proj(a, 0), proj(b, 0), proj(b, e.h * 2.4), proj(a, e.h * 2.4)])}" fill="${tono(e.c, -0.35 + luce * .3)}" stroke="rgba(0,0,0,.25)" stroke-width=".6"/>` + fin });
      }
      const [, ty] = proj(e.p.reduce((m, q) => q[1] > m[1] ? q : m, e.p[0]), 0);
      pareti.push({ d: ty + .5, svg: `<polygon points="${P(e.p, e.h * 2.4)}" fill="${tono(e.c, .12)}" stroke="rgba(0,0,0,.3)" stroke-width=".6"/>` +
        (e.sede && o.finestre ? '' : '') });
    }
    pareti.sort((a, b) => a.d - b.d);
    g += pareti.map(p => p.svg).join('');
    // cielo e nebbia all'orizzonte
    const [, yo] = proj([470, -900], 0);
    g += `<rect x="0" y="0" width="${W}" height="${Math.max(0, yo + 4)}" fill="url(#cielo)"/><rect x="0" y="${yo}" width="${W}" height="60" fill="url(#nebbia)"/>`;
    const [lx, ly] = proj([470, 350], 80);
    g += `<text x="${lx}" y="${ly}" text-anchor="middle" font-size="15" font-weight="700" fill="#0D2A4A" stroke="#fff" stroke-width="4" paint-order="stroke">${o.nome || 'Ospedale Centrale'}</text>`;
    return `<svg class="terreno" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid slice">${g}</svg>`;
  }

  /** Riquadro completo della mappa: terreno, controlli di MapLibre, scala, attribuzione e (o.popup) il riquadro di una sede. */
  function riquadro(o = {}) {
    const svg = o.vista === '3d' || o.vista === 'modello' ? svgTreD({ ...o, modello: o.vista === 'modello' }) : o.vista === 'territorio' ? svgTerritorio(o) : svgSede(o);
    const ctrl = `<div class="ml-ctrl"><span>+</span><span>−</span><span style="font-size:14px">${o.vista === '3d' || o.vista === 'modello' ? '⦿' : '➤'}</span></div>`;
    const scala = `<div class="ml-scala">${o.vista === 'territorio' ? '10 km' : '50 m'}</div>`;
    const attr = `<div class="ml-attr">MapLibre | Ortofoto AGEA · © contributori OpenStreetMap · Catasto AdE CC BY 4.0 · ISTAT</div>`;
    return `<div class="mappa"${o.ui ? ` data-ui="${o.ui}"` : ''}${o.stile ? ` style="${o.stile}"` : ''}>${svg}${ctrl}${scala}${attr}${o.popup || ''}</div>`;
  }
  return { riquadro, svgSede, svgTerritorio, svgTreD, simbolo, tono, coloriId };
})();
