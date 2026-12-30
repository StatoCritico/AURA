// BIM (24/12/2026): Sedi, Modelli, Visualizzatore, Esplora, Verifica progetto, Cantiere e BCF, ACDat, Configurazione.
// Il modello 3D è disegnato in SVG (assonometria di parallelepipedi): edificio, impianti e dati sono inventati.
'use strict';

const ModelloBim = (() => {
  const COS = Math.cos(Math.PI / 6), SIN = 0.5;
  const COLORI = { solaio: '#c9ccd3', muro: '#e4ddcf', pilastro: '#9aa4b1', trave: '#aeb6c2', aria: '#4f9bd9', tubo: '#43a968', canalina: '#e39a2d', vetro: '#a9d3ea', porta: '#a9825b', terreno: '#e7eae3' };
  function tinta(hex, k) {
    const n = parseInt(hex.slice(1), 16);
    return '#' + [16, 8, 0].map(s => Math.max(0, Math.min(255, Math.round(((n >> s) & 255) * k))).toString(16).padStart(2, '0')).join('');
  }
  /** Gli elementi: {k: tipo, x, y, z, dx, dy, dz, id}. Un corpo di tre piani, 8 × 4 campate. */
  function elementi(o) {
    const e = [], P = 3, H = 3.4, LX = 24, LY = 12;
    const metti = (k, x, y, z, dx, dy, dz, id) => { if (!(o.senza || []).includes(k)) e.push({ k, x, y, z, dx, dy, dz, id }); };
    metti('terreno', -3, -3, -0.3, LX + 6, LY + 6, 0.2);
    for (let p = 0; p < P; p++) {
      const z = p * H;
      metti('solaio', 0, 0, z, LX, LY, 0.3);
      for (let i = 0; i <= 6; i++) for (let j = 0; j <= 3; j++) metti('pilastro', Math.min(i * 4, LX - 0.4), Math.min(j * 4, LY - 0.4), z + 0.3, 0.4, 0.4, H - 0.8, `p${p}${i}${j}`);
      for (let j = 0; j <= 3; j++) metti('trave', 0, Math.min(j * 4, LY - 0.4), z + H - 0.5, LX, 0.4, 0.5, `t${p}${j}`);
      // muri di fondo (i due lati nascosti) e un divisorio: l'interno resta visibile
      for (let i = 0; i < 6; i++) metti('muro', i * 4 + 0.4, 0.05, z + 0.3, 3.6, 0.25, H - 0.8);
      for (let j = 0; j < 3; j++) metti('muro', 0.05, j * 4 + 0.4, z + 0.3, 0.25, 3.6, H - 0.8);
      metti('muro', 8.4, 6, z + 0.3, 3.2, 0.2, H - 0.8);
      metti('porta', 14, 5.9, z + 0.3, 1.2, 0.15, 2.1);
      metti('aria', 1, 5, z + 2.05, 22, 0.9, 0.5, `a${p}`);
      for (let i = 1; i < 6; i++) metti('aria', i * 4 - 0.6, 5.9, z + (o.urto ? 2.75 : 2.1), 0.5, 4.6, 0.35, `r${p}${i}`);
      metti('tubo', 1, 9.3, z + 2.35, 22, 0.22, 0.22, `u${p}`);
      metti('tubo', 1, 9.8, z + 2.35, 22, 0.22, 0.22);
      metti('canalina', 1, 2.4, z + 2.3, 22, 0.5, 0.15, `c${p}`);
    }
    if (!o.taglio) metti('solaio', 0, 0, P * H, LX, LY, 0.3);
    return o.taglio ? e.filter(x => x.z < o.taglio) : e;
  }
  function svg(o = {}) {
    const s = o.scala || 19, W = 1000, HH = 640, cx = o.cx ?? 420, cy = o.cy ?? 262;
    const pt = (x, y, z) => [cx + (x - y) * COS * s, cy + (x + y) * SIN * s - z * s];
    const poli = (p, f, extra = '') => `<polygon points="${p.map(q => q.map(v => v.toFixed(1)).join(',')).join(' ')}" fill="${f}" ${extra}/>`;
    // prima ciò che sta sotto e dietro
    const el = elementi(o).sort((a, b) => (Math.floor((a.z + 0.01) / 3.4) - Math.floor((b.z + 0.01) / 3.4)) ||
      ((a.k === 'solaio' || a.k === 'terreno' ? -1e3 : 0) - (b.k === 'solaio' || b.k === 'terreno' ? -1e3 : 0)) ||
      ((a.x + a.dx / 2 + a.y + a.dy / 2 + a.z) - (b.x + b.dx / 2 + b.y + b.dy / 2 + b.z)) || 0);
    const segno = {};
    const corpo = el.map(e => {
      const { x, y, z, dx, dy, dz } = e, X = x + dx, Y = y + dy, Z = z + dz;
      const colpito = (o.evidenzia || {})[e.id];
      const col = colpito || (o.colori || {})[e.k] || COLORI[e.k];
      const opaco = colpito || !o.fantasma ? (e.k === 'vetro' ? .5 : 1) : (e.k === 'terreno' ? .5 : .16);
      if (colpito) segno[e.id] = pt(X, y + dy / 2, Z);
      const bordo = `stroke="${tinta(col, .62)}" stroke-width=".5" stroke-linejoin="round" opacity="${opaco}"`;
      return poli([pt(x, y, Z), pt(X, y, Z), pt(X, Y, Z), pt(x, Y, Z)], tinta(col, 1.04), bordo) +
        poli([pt(x, Y, z), pt(X, Y, z), pt(X, Y, Z), pt(x, Y, Z)], tinta(col, .86), bordo) +
        poli([pt(X, y, z), pt(X, Y, z), pt(X, Y, Z), pt(X, y, Z)], tinta(col, .74), bordo);
    }).join('');
    let sopra = '';
    if (o.punto) {
      const [px, py] = pt(...o.punto);
      sopra += `<circle cx="${px}" cy="${py}" r="26" fill="none" stroke="#ba1a1a" stroke-width="3"/><circle cx="${px}" cy="${py}" r="4" fill="#ba1a1a"/>`;
    }
    if (o.quota) {
      const [a, b] = o.quota.map(q => pt(...q)), m = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      sopra += `<line x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" stroke="#35618e" stroke-width="2.5"/>` + [a, b].map(q => `<circle cx="${q[0]}" cy="${q[1]}" r="4.5" fill="#fff" stroke="#35618e" stroke-width="2.5"/>`).join('') +
        `<g transform="translate(${m[0]},${m[1] - 16})"><rect x="-34" y="-13" width="68" height="24" rx="12" fill="#35618e"/><text text-anchor="middle" y="4" font-size="13" fill="#fff" font-family="Roboto">${esc(o.misura)}</text></g>`;
    }
    return `<svg viewBox="${o.vista || `0 0 ${W} ${HH}`}" preserveAspectRatio="xMidYMid slice" style="width:100%;height:100%;display:block;background:#f3f4f9">${corpo}${sopra}</svg>`;
  }
  return { svg, COLORI };
})();

const BIM_SEDE = '2OSP – Ospedale Centrale';
/** Gli otto gruppi della barra del visualizzatore, con le voci che stanno nelle linguette del pannello. */
const GRUPPI_VISTA = [['Elementi', 'bim_classi', [['classi', 'Classi'], ['struttura', 'Struttura'], ['esplora', 'Esplora'], ['modelli', 'Modelli']]],
  ['Viste e sezioni', 'layers_outlined', [['viste', 'Viste'], ['sezioni', 'Sezioni'], ['dintorni', 'Contesto']]], ['Colori', 'palette_outlined', [['lenti', 'Lenti'], ['colora', 'Colora']]],
  ['Misure', 'bim_misure', [['misure', 'Misure']]], ['Disegni', 'bim_tavole', [['tavole', 'Piante e DXF'], ['carta', 'Spazio carta']]],
  ['Rilievi', 'bim_nuvole', [['nuvole', 'Rilievi']]], ['Verifica', 'verified_user_outlined', [['verifica', 'Verifica']]], ['Guide', 'help_outline', [['guide', 'Guide']]]];
const gruppoVista = (voce) => GRUPPI_VISTA.find(([, , v]) => v.some(([k]) => k === voce));
/** Le linguette in cima al pannello di un gruppo con più voci. */
const linguetteVista = (voce) => { const g = gruppoVista(voce); return !g || g[2].length < 2 ? '' : `<div class="riga" style="padding:0 8px;gap:0;border-bottom:1px solid var(--outline-variant)">` +
  g[2].map(([k, t]) => `<span data-ui="vista-${k}" style="padding:8px 10px;font-size:13px;font-weight:500;white-space:nowrap;border-bottom:2px solid ${k === voce ? 'var(--primary)' : 'transparent'};color:${k === voce ? 'var(--primary)' : 'var(--on-surface-variant)'}">${t}</span>`).join('') + '</div>'; };

/** [stretta]: solo i nomi, più fitti. */
function barraVista(attiva, stretta) {
  return `<div class="riga" style="height:46px;padding:0 6px;gap:0;background:var(--sc);border-bottom:1px solid var(--outline-variant);overflow:hidden" data-ui="barra-vista">` +
    GRUPPI_VISTA.map(([t, icona, v]) => { const su = v.some(([k]) => k === attiva); return `<span class="riga" data-ui="${v.length < 2 ? 'vista-' + v[0][0] : 'gruppo-' + v[0][0]}" title="${t}" style="height:36px;gap:7px;padding:0 ${stretta ? 9 : 12}px;border-radius:18px;white-space:nowrap;font-size:${stretta ? 12.5 : 13.5}px;font-weight:500;${su ? 'background:var(--primary-container);color:var(--on-primary-container)' : 'color:var(--on-surface-variant)'}">${stretta ? '' : ic(icona, 's18')}${t}</span>`; }).join('') +
    `<span style="flex:1"></span>${iconBtn('open_in_new', 'Apri a pieno schermo in una finestra a parte', { piccola: stretta })}${iconBtn('center_focus_strong', 'Inquadra tutto (F)', { piccola: stretta })}${iconBtn('directions_walk', 'Cammina nel modello (W A S D)', { piccola: stretta })}${stretta ? '' : iconBtn('help_outline', 'Aiuto e scorciatoie')}</div>`;
}
/** Il primo piano di una coppia di elementi: due colori, il resto in trasparenza. */
const legendaCoppia = (a, b) => `<div class="riga" style="position:absolute;left:50%;top:12px;transform:translateX(-50%);height:44px;padding:0 4px 0 16px;gap:8px;border-radius:22px;background:var(--surface);box-shadow:0 2px 8px rgba(0,0,0,.28);white-space:nowrap" data-ui="legenda-coppia">` +
  [[a, '#d9453b'], [b, '#2f7fd0']].map(([t, c]) => `<span style="width:14px;height:14px;border-radius:4px;background:${c}"></span><span style="margin-right:8px">${esc(t)}</span>`).join('') + `${btn('tonal', 'Torna alla vista normale', { compatto: true })}</div>`;
const pannelloVista = (titolo, corpo, larghezza = 330, voce = { Classi: 'classi', Sezioni: 'sezioni', Esplora: 'esplora', Lenti: 'lenti' }[titolo]) => `<div class="col" style="width:${larghezza}px;flex:none;min-height:0;border-right:1px solid var(--outline-variant)" data-ui="pannello-vista">` +
  `<div class="riga" style="padding:8px 6px 2px 16px"><div class="t-tm" style="flex:1;font-size:16px">${gruppoVista(voce)?.[0] ?? titolo}</div>${iconBtn('close', `Chiudi ${titolo}`)}</div>${linguetteVista(voce)}<div class="scorre" style="padding:${linguetteVista(voce) ? 12 : 6}px 16px 16px">${corpo}</div></div>`;

function pannelloClassi() {
  const solo = '<span style="padding:2px 9px;border-radius:12px;background:var(--sc-high);color:var(--primary);font-size:12px;font-weight:500">Solo</span>';
  const riga = (liv, nome, ifc, n, on, aperto) => `<div class="riga" style="height:33px;gap:7px;padding-left:${[0, 14, 40][liv]}px;${liv === 0 ? 'font-weight:600' : ''}">` +
    `${liv < 2 ? ic(aperto ? 'expand_more' : 'chevron_right', 's18') : ''}${check(on)}<span style="flex:1;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;${on ? '' : 'opacity:.55'}">${nome} <span class="t-bs" style="font-weight:400;margin-left:3px">${ifc}</span></span>${solo}<span style="width:26px;text-align:right;font-weight:400">${n}</span></div>`;
  return campo('Cerca una classe o un tipo', '', { blocco: true, compatto: true }) +
    `<div class="riga" style="gap:6px;margin:10px 0">${btn('tonal', 'Solo questa', { compatto: true })}${btn('outlined', 'Tutte', { compatto: true })}${btn('outlined', 'Nessuna', { compatto: true })}</div>` +
    [[0, 'Architettonico', 'Architettonico', 412, 1, 1], [1, 'Finestra', 'IfcWindow', 72, 0], [1, 'Muro', 'IfcWall', 186, 1], [1, 'Porta', 'IfcDoor', 94, 1], [1, 'Rivestimento', 'IfcCovering', 60, 0],
      [0, 'Strutture', 'Strutturale', 268, 1, 1], [1, 'Pilastro', 'IfcColumn', 160, 1], [1, 'Solaio', 'IfcSlab', 12, 1], [1, 'Trave', 'IfcBeam', 96, 1],
      [0, 'Impianti meccanici', 'Meccanico', 431, 1, 1], [1, 'Canalina', 'IfcCableCarrierSegment', 57, 1], [1, 'Tratto di canale', 'IfcDuctSegment', 148, 1, 1], [2, 'Mandata', '', 88, 1], [2, 'Ripresa', '', 60, 1], [1, 'Tratto di tubazione', 'IfcPipeSegment', 226, 1]].map(x => riga(...x)).join('') +
    '<div class="t-bs" style="margin-top:12px">979 elementi visibili su 1111</div>';
}
const barraElemento = nome => `<div class="riga" style="position:absolute;left:50%;bottom:14px;transform:translateX(-50%);height:44px;padding:0 6px 0 16px;gap:2px;border-radius:22px;background:var(--surface);box-shadow:0 2px 8px rgba(0,0,0,.28);white-space:nowrap" data-ui="barra-elemento"><b style="font-weight:500;margin-right:6px">${nome}</b>${iconBtn('center_focus_strong', 'Isola')}${iconBtn('visibility_off_outlined', 'Nascondi')}${iconBtn('close', 'Togli la selezione')}</div>`;
function pannelloProprieta() {
  const g = (t, righe) => `<div style="border-top:1px solid var(--outline-variant);padding:8px 0 4px"><div style="font-weight:500;margin-bottom:4px">${t}</div>${righe.map(([a, b]) => `<div class="riga" style="align-items:flex-start;gap:8px;padding:3px 0;font-size:13px"><span style="width:42%;color:var(--on-surface-variant)">${a}</span><span style="flex:1">${b}</span></div>`).join('')}</div>`;
  return `<div class="col" style="width:310px;flex:none;border-left:1px solid var(--outline-variant)" data-ui="proprieta-elemento"><div class="riga" style="padding:8px 6px 6px 16px"><div class="t-tm" style="flex:1;font-size:16px">Proprietà</div>${iconBtn('close', 'Chiudi')}</div>` +
    `<div class="scorre" style="padding:0 16px 16px">${g('Identità', [['Classe', 'Tratto di canale'], ['Nome', 'Canale mandata UTA 02'], ['Codice', 'CA-02-014'], ['Piano', 'Piano secondo'], ['Modello', 'Impianti meccanici, versione 3']])}` +
    g('Pset_DuctSegmentTypeCommon', [['Status', 'NEW'], ['Shape', 'RECTANGULAR'], ['WorkingPressure', '450 Pa']]) + g('Quantità', [['Length', '22,00 m'], ['OuterSurfaceArea', '61,60 m²']]) + g('Materiali', [['1', 'Acciaio zincato']]) + '</div></div>';
}
const tela = (o, extra = '') => `<div style="flex:1;min-width:0;position:relative" data-ui="modello-3d"><div style="position:absolute;inset:0">${ModelloBim.svg(o)}</div>${extra}</div>`;
const barraSede = () => `<div class="riga" style="padding:2px 8px 2px 16px;background:var(--sc-low);gap:8px" data-ui="barra-sede"><span style="color:var(--primary);display:flex">${ic('location_on_outlined')}</span><span style="flex:1;font-weight:500">${BIM_SEDE}</span>${btn('text', 'Cambia')}</div>`;
const barraModelli = (segnala = true) => `<div class="riga wrap" style="padding:6px 12px;gap:8px" data-ui="barra-modelli">${btn('outlined', 'Modelli', { icona: 'layers_outlined', compatto: true })}${['Architettonico', 'Strutture', 'Impianti meccanici'].map(t => chip(t, { chiudi: true, compatto: true })).join('')}<span style="flex:1"></span>${segnala ? btn('tonal', 'Segnala', { icona: 'add_comment_outlined', compatto: true, ui: 'segnala' }) : ''}</div><div class="hdiv"></div>`;
const vistaIntera = (attiva, pannello, o, destra = '', extra = '') => barraModelli() + `<div class="col" style="flex:1;min-height:0">${barraVista(attiva)}<div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:0">${pannello}${tela(o, extra)}${destra}</div></div>`;

const BIM_PAGINE = {
  sedi() {
    const n = { '2OSP': 3, '3FOL': 2, '2CDC': 1, '4ORV': 4, '6TER': 2 };
    const righe = D.sedi.filter(s => s.tipo === 'edificio' && !s.dismessa).slice(0, 12).map(s => lt({ sel: s.codice === '2OSP', lead: ic(s.codice === '2OSP' ? 'check_circle' : 'apartment_outlined'), titolo: `${s.codice} – ${s.denominazione}`,
      sotto: `${s.comune} · ${D.ambiti.find(a => a.id === s.ambito).nome} · ${n[s.codice] ? (n[s.codice] === 1 ? '1 modello' : `${n[s.codice]} modelli`) : 'nessun modello'}`, trail: iconBtn('view_in_ar_outlined', 'Apri i modelli della sede'), stile: s.codice === '2OSP' ? 'background:var(--primary-container)' : '' })).join('');
    return `<div class="riga wrap" style="padding:12px 12px 6px;gap:12px">${campo('Codice, nome o comune', '', { larghezza: 320, compatto: true, prefisso: 'search', suffisso: 'arrow_forward' })}${tendina('Ambito', 'Tutti', { larghezza: 180, compatto: true })}${chip('Solo con modelli', { ui: 'solo-con-modelli' })}</div><div class="scorre" data-ui="elenco-sedi-bim">${righe}</div>`;
  },
  modelli(st) {
    const M = [['Architettonico – stato di fatto', 'Architettonico', 'Stato di fatto', 'apartment_outlined', 2, 'OSP_ARC_v2.ifc', '48,2 MB', 412, 1], ['Strutture', 'Strutturale', 'As built', 'foundation_outlined', 1, 'OSP_STR.ifc', '31,7 MB', 268, 1],
      ['Impianti meccanici – Padiglione B', 'Meccanico', 'Progetto', 'air', 3, 'PADB_MEC_v3.ifc', '64,9 MB', 431, 1], ['Impianti elettrici – Padiglione B', 'Elettrico', 'Progetto', 'bolt_outlined', 1, 'PADB_ELE.ifc', '22,4 MB', 0, 0]];
    const tag = (t, i, c) => `<span class="riga" style="display:inline-flex;gap:4px;padding:2px 8px;border-radius:8px;background:${c || 'var(--sc-high)'};font-size:12px">${i ? ic(i, 's18') : ''}${t}</span>`;
    const carte = M.map(([t, d, f, i, v, file, mb, n, ok]) => card(`<div class="riga" style="align-items:flex-start;gap:12px">${check(ok && v !== 1 || t === 'Strutture', !ok)}<div style="flex:1"><div class="t-tm" style="font-size:16px">${t}</div><div class="riga" style="gap:6px;margin-top:6px">${tag(d, i)}${tag(f)}</div></div>${iconBtn('more_vert', 'Azioni sul modello')}</div>` +
      `<div class="riga wrap" style="gap:8px;margin-top:12px;padding-left:32px"><b>Versione ${v}</b>${ok ? tag('Pronto', 'check', '#d7f2df') : tag('Conversione in corso', 'sync', 'var(--primary-container)')}<span class="t-bs">${file} · ${mb} · IFC4${ok ? ` · ${n} elementi` : ''} · 22/12/2026</span></div>` +
      (ok ? `<div class="riga" style="gap:8px;margin-top:8px;padding-left:32px">${btn('tonal', 'Apri', { icona: 'view_in_ar_outlined', compatto: true })}${btn('text', 'IFC', { icona: 'download_outlined', compatto: true })}${btn('text', 'FRAG', { icona: 'download_outlined', compatto: true })}${btn('text', 'Riconverti', { icona: 'refresh', compatto: true })}</div>` : ''), { stile: 'margin:0 0 10px' })).join('');
    const html = `<div class="riga wrap" style="padding:12px 16px 8px;gap:12px">${btn('filled', 'Nuovo modello', { icona: 'add', ui: 'nuovo-modello' })}${tendina('Disciplina', 'Tutte', { larghezza: 180, compatto: true })}${tendina('Fase', 'Tutte', { larghezza: 160, compatto: true })}${iconBtn('refresh', 'Aggiorna')}</div>` +
      `<div class="riga" style="margin:0 16px 8px;padding:4px 12px;background:var(--secondary-container);border-radius:12px;gap:8px"><span style="flex:1">3 modelli scelti</span>${btn('text', 'Nessuno')}${btn('filled', 'Apri insieme', { icona: 'view_in_ar_outlined', compatto: true, ui: 'apri-insieme' })}</div><div class="scorre" style="padding:4px 16px 16px" data-ui="elenco-modelli">${carte}</div>`;
    if (st.p.stato !== 'nuovo') return html;
    const f = (e, v, o = {}) => `<div style="margin-top:14px">${(o.scelta ? tendina : campo)(e, v, { blocco: true, su: 'dialogo', ...o })}</div>`;
    return { html, sopra: [{ html: dialogo('Nuovo modello', f('Titolo', 'Impianti elettrici – Padiglione B') + `<div class="riga" style="gap:12px"><div style="flex:1">${f('Disciplina', 'Elettrico', { scelta: 1 })}</div><div style="flex:1">${f('Fase', 'Progetto', { scelta: 1 })}</div></div>` +
      f('Padiglione', 'Padiglione B', { scelta: 1 }) + f('Contratto (facoltativo)', '26L03 – Rifacimento delle coperture del Padiglione B', { suffisso: 'search' }) + `<div style="margin-top:18px;font-weight:500">File IFC (.ifc o .ifczip)</div><div class="riga" style="gap:8px;margin-top:8px">${btn('outlined', 'Dal computer', { icona: 'computer' })}${btn('outlined', 'Prendi dall\'archivio', { icona: 'folder_open_outlined' })}</div><div class="t-bs" style="margin-top:8px">PADB_ELE.ifc · 22,4 MB</div>`,
      btn('text', 'Annulla') + btn('filled', 'Crea e carica'), { ui: 'dialogo-modello' }) }] };
  },
  visualizzatore(st) {
    if (st.p.stato === 'sezione') return vistaIntera('sezioni', pannelloVista('Sezioni', `<div class="riga wrap" style="gap:6px">${['Orizzontale', 'Verticale X', 'Verticale Y', 'Su una faccia', 'Scatola'].map(t => btn('outlined', t, { compatto: true })).join('')}</div>` +
      card(`<div class="riga"><b style="flex:1">Taglio orizzontale</b>${iconBtn('swap_vert', 'Inverti il lato tolto')}${iconBtn('close', 'Togli la sezione')}</div><div style="height:4px;border-radius:2px;background:linear-gradient(90deg,var(--primary) 62%,var(--sc-highest) 62%);margin:12px 0 8px"></div><div class="t-bs">Quota 9,20 m</div>`, { stile: 'margin-top:12px' }) + `<div style="margin-top:12px">${btn('text', 'Togli tutte')}</div>`), { taglio: 9, quota: [[0, 12, 6.8], [24, 12, 6.8]], misura: '24,00 m' });
    const mezza = st.p.stato === 'proprieta';
    return vistaIntera('classi', pannelloVista('Classi', pannelloClassi()), { evidenzia: mezza ? { a2: '#f2b705' } : {}, taglio: 9.9 }, mezza ? pannelloProprieta() : '', mezza ? barraElemento('Tratto di canale: Canale mandata UTA 02') : '');
  },
  esplora() {
    const righe = [['Canale mandata UTA 02', 'Tratto di canale', 'Piano secondo', '22,00', '61,60'], ['Diramazione 2.1', 'Tratto di canale', 'Piano secondo', '4,60', '7,82'], ['Diramazione 2.2', 'Tratto di canale', 'Piano secondo', '4,60', '7,82'], ['Diramazione 2.3', 'Tratto di canale', 'Piano secondo', '4,60', '7,82'], ['Diramazione 2.4', 'Tratto di canale', 'Piano secondo', '4,60', '7,82'], ['Diramazione 2.5', 'Tratto di canale', 'Piano secondo', '4,60', '7,82']];
    const filtro = (a, b, c) => `<div class="riga" style="gap:6px;margin-top:8px">${tendina('', a, { compatto: true, stile: 'flex:1.3' })}${tendina('', b, { compatto: true, larghezza: 128 })}${campo('', c, { compatto: true, stile: 'flex:1.2' })}${iconBtn('close', 'Togli il filtro', { piccola: true })}</div>`;
    const p = `<div class="riga" style="gap:8px">${tendina('Ricerche salvate', 'Canali del secondo piano', { compatto: true, stile: 'flex:1' })}${btn('text', 'Salva la ricerca', { compatto: true })}</div>` + filtro('Classe', 'è uguale a', 'IfcDuctSegment') + filtro('Piano', 'è uguale a', 'Piano secondo') +
      `<div class="riga" style="gap:8px;margin:10px 0">${btn('text', 'Aggiungi filtro', { icona: 'add', compatto: true })}${tendina('', 'Raggruppa per tipo', { compatto: true, larghezza: 180 })}${btn('filled', 'Cerca', { compatto: true, ui: 'esplora-cerca' })}</div>` +
      `<div class="riga" style="gap:6px;margin:8px 0"><b style="font-weight:500">6 elementi trovati</b>${btn('tonal', 'Evidenzia', { compatto: true })}${btn('outlined', 'Isola', { compatto: true })}${btn('text', 'Mostra tutto', { compatto: true })}</div>` +
      `<div class="riga" style="gap:6px;margin-bottom:8px" data-ui="esplora-esporta"><span class="t-bs">Esporta</span>${['CSV', 'XLSX', 'JSON'].map(t => btn('outlined', t, { compatto: true })).join('')}</div>` +
      `<div style="border-top:1px solid var(--outline-variant);padding:10px 0 6px;font-weight:500">Gruppi per tipo</div><div style="border:1px solid var(--outline-variant);border-radius:8px;overflow:hidden;font-size:12.5px;margin-bottom:10px">${[['Tipo', 'Elementi', 'Quantità'], ['Mandata', '1', 'Length: 22,00 · OuterSurfaceArea: 61,60'], ['Diramazione', '5', 'Length: 23,00 · OuterSurfaceArea: 39,10']].map((r, i) => `<div class="riga" style="gap:10px;padding:7px 8px;${i ? 'border-top:1px solid var(--outline-variant)' : 'background:var(--sc-high);font-weight:500'}">${r.map((c, j) => `<span style="flex:${[1, .6, 3][j]}">${c}</span>`).join('')}</div>`).join('')}</div>` +
      `<div style="border:1px solid var(--outline-variant);border-radius:8px;overflow:hidden;font-size:12.5px">${[['Nome', 'Classe', 'Piano', 'm', 'm²'], ...righe].map((r, i) => `<div class="riga" style="gap:6px;padding:7px 8px;${i ? 'border-top:1px solid var(--outline-variant)' : 'background:var(--sc-high);font-weight:500'}">${r.map((c, j) => `<span style="flex:${[1.6, 1.8, 1.2, .5, .5][j]};${j > 2 ? 'text-align:right' : ''}">${esc(c)}</span>`).join('')}</div>`).join('')}</div>`;
    return vistaIntera('esplora', pannelloVista('Esplora', p, 500), { fantasma: true, taglio: 9.9, evidenzia: { a2: '#f2b705', r21: '#f2b705', r22: '#f2b705', r23: '#f2b705', r24: '#f2b705', r25: '#f2b705' } });
  },
  verifica() {
    const E = [['Trave T2-2 – Diramazione 2.4', 'si compenetrano di 120 mm', 'Nuovo', 1], ['Trave T1-2 – Diramazione 1.4', 'si compenetrano di 118 mm', 'Accettato'], ['Pilastro P2-31 – Tubazione DN80', 'si compenetrano di 45 mm', 'Nuovo'], ['Muro M1-14 – Canalina 300', 'si compenetrano di 30 mm', 'Risolto'], ['Pilastro P1-31 – Tubazione DN80', 'si compenetrano di 45 mm', 'Ignorato'], ['Trave T0-2 – Diramazione 0.4', 'si compenetrano di 121 mm', 'Nuovo']];
    const col = { Nuovo: 'var(--error)', Accettato: 'var(--primary)', Risolto: '#0b7a35', Ignorato: 'var(--on-surface-variant)' };
    const r = `<div class="col" style="width:400px;flex:none;border-left:1px solid var(--outline-variant)" data-ui="riquadro-verifiche"><div class="riga" style="padding:8px 8px 4px;gap:4px">${iconBtn('arrow_back', 'Torna alle verifiche')}<div style="flex:1"><b>Strutture e impianti meccanici</b><div class="t-bs">Interferenze · 23 interferenze, 8.412 coppie provate</div></div></div>` +
      `<div class="riga" style="padding:4px 12px;gap:8px">${btn('outlined', 'Tutti gli stati', { icona: 'filter_list', compatto: true })}${btn('outlined', 'Senza gruppi', { icona: 'layers_outlined', compatto: true, ui: 'raggruppa' })}<span class="t-bs">6 di 23</span></div><div class="scorre">${E.map(([t, d, s, sel]) => `<div class="riga" style="padding:8px 12px;gap:10px;border-bottom:1px solid var(--outline-variant);${sel ? 'background:var(--primary-container)' : ''}" ${sel ? 'data-ui="esito-scelto"' : ''}>${check(sel)}<div style="flex:1"><div>${esc(t)}</div><div class="t-bs">${d} · <b style="color:${col[s]}">${s}</b></div></div>${iconBtn('more_vert', 'Azioni sull\'esito', { piccola: true })}</div>`).join('')}</div>` +
      `<div class="riga" style="padding:8px 12px;gap:8px;border-top:1px solid var(--outline-variant)"><span style="flex:1">1 scelto</span>${btn('text', 'Ricontrolla', { icona: 'refresh', compatto: true })}${btn('filled', 'Crea segnalazione BCF', { icona: 'add_comment_outlined', compatto: true, ui: 'crea-segnalazione' })}</div></div>`;
    return barraModelli(false) + `<div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:0"><div class="col" style="flex:1;min-width:0">${barraVista('verifica', true)}${tela({ fantasma: true, taglio: 9.95, urto: true, evidenzia: { r24: '#2f7fd0', t22: '#d9453b' }, punto: [15.65, 8.3, 9.9], vista: '270 150 500 300' }, legendaCoppia('Trave T2-2', 'Diramazione 2.4'))}</div>${r}</div>`;
  },
  cantiere(st) {
    const k = st.sotto || 'segnalazioni';
    const barra = barraSchede([{ chiave: 'segnalazioni', testo: 'Segnalazioni' }, { chiave: 'giornale', testo: 'Giornale dei lavori' }], k, { base: 'bim/cantiere/', ui: 'barra-cantiere', guida: false });
    const tag = (t, c, b) => `<span style="padding:2px 8px;border-radius:8px;font-size:12px;background:${b || 'var(--sc-high)'};color:${c || 'inherit'}">${t}</span>`;
    if (k === 'giornale') {
      const giorni = ['Lun', 'Mar', 'Mer', 'Gio', 'Ven', 'Sab', 'Dom'], chiusi = [1, 2, 3, 4, 7, 9, 10, 11, 14, 15, 16, 17, 18, 21, 22];
      const celle = Array.from({ length: 35 }, (_, i) => { const g = i; if (g < 1 || g > 31) return '<div></div>'; const c = chiusi.includes(g), o = g === 23; return `<div class="col" style="height:46px;align-items:center;justify-content:center;border-radius:8px;border:${o ? '2px solid var(--primary)' : '1px solid var(--outline-variant)'};background:${c ? '#e8f5e9' : o ? '#fff3e0' : ''}">${g}${c ? `<span style="color:#2e7d32;height:16px">${ic('lock_outline', 's16', 'width:15px;height:15px')}</span>` : o ? `<span style="color:#e65100;height:16px">${ic('edit_note', '', 'width:16px;height:16px')}</span>` : ''}</div>`; }).join('');
      const sez = (t, c) => `<div style="border-top:1px solid var(--outline-variant);padding:12px 0"><div style="font-weight:500;margin-bottom:8px">${t}</div>${c}</div>`;
      const riga = (...v) => `<div class="riga" style="gap:8px;padding:5px 0">${v.map((x, i) => `<span style="flex:${i ? 1 : 2}">${esc(x)}</span>`).join('')}</div>`;
      return barra + `<div class="riga" style="padding:6px 8px 0 16px"><b style="flex:1">26L03 – Rifacimento delle coperture del Padiglione B dell'Ospedale Centrale</b>${btn('text', 'Cambia')}</div><div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:0">` +
        `<div class="scorre" style="width:520px;flex:none;padding:8px 16px" data-ui="calendario-giornale"><div class="riga" style="gap:8px;margin-bottom:14px">${btn('filled', 'Pagina di oggi', { icona: 'today', ui: 'pagina-oggi' })}${segmenti([['', 'calendar_month_outlined'], ['', 'list']], 0)}${btn('outlined', 'PDF o DOCX', { icona: 'download_outlined', ui: 'giornale-scarica' })}</div>` +
        `<div class="riga">${iconBtn('chevron_left', 'Mese precedente')}<b style="flex:1;text-align:center">dicembre 2026</b>${iconBtn('chevron_right', 'Mese successivo')}</div><div style="display:grid;grid-template-columns:repeat(7,1fr);gap:4px;margin-top:6px">${giorni.map(g => `<div class="t-bs" style="text-align:center">${g}</div>`).join('')}${celle}</div></div><div class="vdiv"></div>` +
        `<div class="scorre" style="flex:1;padding:10px 20px" data-ui="pagina-giornale"><div class="riga"><div class="t-tm" style="flex:1">Pagina 16 · 23/12/2026 ${tag('Bozza', '#e65100', '#fff3e0')}</div>${btn('text', 'Copia dal giorno prima', { icona: 'content_copy', compatto: true })}${btn('filled', 'Chiudi', { icona: 'lock_outline', compatto: true })}</div>` +
        sez('Condizioni meteorologiche', '<span>Nuvoloso · minima 3 °C · massima 9 °C</span>') + sez('Imprese e operai', riga('Costruzioni Aurora S.r.l.', 'Operaio specializzato', '3') + riga('Costruzioni Aurora S.r.l.', 'Operaio comune', '2')) + sez('Mezzi e attrezzature', riga('Autogrù 40 t', '1')) +
        sez('Lavorazioni', '<div>Posa dei pannelli isolanti sulla falda nord e del primo strato impermeabile.</div><div class="t-bs" style="margin-top:4px">Copertura, Padiglione B · 4 elementi del modello collegati</div>') + sez('Osservazioni, prescrizioni e avvertenze', '<div>Completare i parapetti provvisori prima di riprendere sulla falda sud.</div>') + sez('Foto e allegati', `<div class="riga" style="gap:8px">${['falda_nord_01.jpg', 'falda_nord_02.jpg', 'bolla_pannelli.pdf'].map(t => chip(t, { icona: 'attach_file', compatto: true })).join('')}</div>`) + '</div></div>';
    }
    const S = [[7, 'Diramazione 2.4 contro la trave T2-2', 'Aperta', 'alta', 'Ing. Sara Galli', '15/01/2027', 1], [6, 'Porta del locale tecnico senza classe REI', 'In corso', 'alta', 'Ing. Luca Neri', '08/01/2027'], [5, 'Quota del controsoffitto diversa dalla tavola', 'In corso', 'media', 'Ing. Marco Ferretti', ''], [4, 'Manca il codice degli asset sulle UTA', 'Risolta', 'media', 'Impianti Delta S.p.A.', ''], [3, 'Canalina attraversa il muro del filtro', 'Chiusa', 'bassa', '', '']];
    const cs = { Aperta: ['#93000a', '#ffdad6'], 'In corso': ['#001d35', '#d1e4ff'], Risolta: ['#0b5a28', '#d7f2df'], Chiusa: ['', ''] };
    const elenco = S.map(([n, t, s, p, a, d, sel]) => `<div style="padding:10px 16px;border-bottom:1px solid var(--outline-variant);${sel ? 'background:var(--primary-container)' : ''}"><div style="font-size:15px">${n}. ${esc(t)}</div><div class="riga wrap" style="gap:6px;margin-top:6px">${tag(s, ...cs[s])}${tag(`Priorità ${p}`)}<span class="t-bs">${esc(a)}${d ? ` · scade il ${d}` : ''}</span></div></div>`).join('');
    return barra + `<div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:0"><div class="col" style="width:470px;flex:none;min-height:0" data-ui="elenco-segnalazioni"><div class="riga wrap" style="padding:10px 12px 4px;gap:8px">${btn('filled', 'Nuova', { icona: 'add', compatto: true })}${btn('outlined', 'Importa BCF', { icona: 'upload_file', compatto: true, ui: 'importa-bcf' })}${btn('outlined', 'Esporta BCF', { icona: 'download_outlined', compatto: true, ui: 'esporta-bcf' })}${iconBtn('notifications_outlined', 'I miei avvisi per e-mail')}${segmenti([['', 'view_list_outlined'], ['', 'view_kanban_outlined']], 0)}</div>` +
      `<div class="riga" style="gap:6px;padding:4px 12px">${etichettaBim('3 aperte')}${etichettaBim('0 da verificare')}${etichettaBim('0 scadute')}</div>` +
      `<div class="riga" style="padding:6px 12px;gap:8px"><div style="flex:1">${campo('Cerca', '', { blocco: true, compatto: true, prefisso: 'search' })}</div>${btn('text', 'Filtri', { icona: 'filter_list', compatto: true })}</div><div class="scorre">${elenco}</div></div><div class="vdiv"></div>` +
      `<div class="scorre" style="flex:1;padding:14px 20px" data-ui="dettaglio-segnalazione"><div class="riga"><div class="t-tm" style="flex:1;font-size:18px">7. Diramazione 2.4 contro la trave T2-2</div>${btn('tonal', 'Apri nel modello', { icona: 'view_in_ar_outlined', compatto: true, ui: 'apri-nel-modello' })}</div><div class="riga" style="gap:6px;margin:8px 0 12px">${tag('Aperta', ...cs.Aperta)}${tag('Interferenza')}${tag('Priorità alta')}<span class="t-bs">Ing. Sara Galli · scade il 15/01/2027 · 26L03</span></div>` +
      `<div style="height:300px;border-radius:12px;overflow:hidden;border:1px solid var(--outline-variant)">${ModelloBim.svg({ fantasma: true, taglio: 9.95, urto: true, evidenzia: { r24: '#2f7fd0', t22: '#d9453b' }, punto: [15.65, 8.3, 9.9], vista: "300 167 440 230" })}</div>` +
      `<p style="margin:14px 0">La diramazione della mandata attraversa la trave per 120 mm. Proposta: abbassarla a quota 2,35 m dal pavimento, sotto la trave.</p><div style="font-weight:500;margin:12px 0 6px">Commenti (2)</div>` +
      [['Ing. Sara Galli', '22/12/2026 09:14', 'Verificato con il direttore dei lavori: la trave non si può forare.'], ['Impianti Delta S.p.A.', '22/12/2026 16:40', 'Abbassiamo il canale e mandiamo il modello aggiornato entro il 10 gennaio.']].map(([a, d, t]) => `<div style="padding:8px 0;border-top:1px solid var(--outline-variant)"><b>${a}</b> <span class="t-bs">${d}</span><div>${t}</div></div>`).join('') + '</div></div>';
  },
  // progettazione/aura_acdat.md, frontend/src/lib/ui/bim/acdat*.dart
  acdat(st) {
    const k = st.sotto || 'collegamenti';
    const barra = barraSchede([['collegamenti', 'Collegamenti'], ['progetti', 'Progetti'], ['documenti', 'Documenti'], ['segnalazioni', 'Segnalazioni'], ['registro', 'Registro']].map(([c, t]) => ({ chiave: c, testo: t })), k, { base: 'bim/acdat/', ui: 'barra-acdat', guida: false });
    const VERDE = '#2e7d32', ARANCIO = '#e65100', PROGETTO = 'Padiglione B – coperture (ACDat della Regione)';
    const et = (t, i, c) => `<span class="riga" style="display:inline-flex;gap:5px;padding:3px 10px;border-radius:8px;border:1px solid ${c};color:${c};font-size:12.5px;font-weight:500">${ic(i, 's18')}${t}</span>`;
    const pagina = (c, l = 1060) => barra + `<div class="scorre pad" style="max-width:${l}px" data-ui="pagina-acdat">${c}</div>`;
    if (k === 'progetti') return pagina(btn('filled', 'Associa un progetto', { icona: 'add', ui: 'acdat-associa' }) + '<div style="height:12px"></div>' +
      sezione('Padiglione B – coperture', `<div>ACDat: ACDat della Regione</div><div>Sede: ${BIM_SEDE}</div><div>Contratto: 26L03 – Rifacimento delle coperture del Padiglione B</div><div>Aggiornamento: ogni ora; ultimo riuscito 24/12/2026 09:05</div><div style="margin-top:8px">${et('1 conflitto da risolvere', 'warning_amber_outlined', 'var(--error)')}</div>`, btn('text', 'Aggiorna dall\'ACDat', { icona: 'south_west' }) + iconBtn('edit_outlined', 'Modifica l\'associazione') + iconBtn('delete_outline', 'Togli il progetto')));
    if (k === 'documenti') {
      const D3 = [['Coperture – progetto esecutivo', 'rev. C', 'PADB_COP_C.ifc, 18,4 MB', ['Versione nuova da decidere', 'new_releases_outlined', ARANCIO], ['Prendi', 'Ignora', 'Apri nell\'ACDat']], ['Coperture – progetto esecutivo', 'rev. B', 'PADB_COP_B.ifc, 18,1 MB', ['In AURA', 'check_circle_outline', VERDE], ['Non seguire più', 'Vai a Modelli', 'Apri nell\'ACDat']], ['Relazione di calcolo', 'rev. 1', 'relazione_calcolo.pdf, 2,3 MB', ['In AURA', 'check_circle_outline', VERDE], ['Segui le versioni nuove', 'Scarica', 'Apri nell\'ACDat']]];
      const html = pagina(tendina('Progetto', PROGETTO, { blocco: true, compatto: true }) + `<div class="riga" style="gap:8px;margin:14px 0">${btn('filled', 'Scegli nell\'ACDat', { icona: 'south_west', ui: 'acdat-scegli' })}${btn('outlined', 'Invia modelli', { icona: 'north_east', ui: 'acdat-invia-modelli' })}${iconBtn('refresh', 'Rileggi')}</div>` +
        D3.map(([t, v, f, e, a]) => card(`<div style="font-weight:500">${t} (${v})</div><div class="t-bs" style="margin:2px 0 8px">${f}</div>${et(...e)}<div class="riga" style="gap:4px;margin-top:6px">${a.map(x => btn('text', x, { compatto: true })).join('')}</div>`, { stile: 'margin:0 0 10px' })).join(''));
      if (st.p.stato !== 'invio') return html;
      return { html, sopra: [{ html: dialogo('Anteprima dell\'invio', '<div><b>Verso:</b> ACDat della Regione (acdat.regione-esempio.it), con l\'account Giulia Bianchi</div><div style="margin-top:4px">Parte 1 file.</div>' +
        '<div style="margin-top:16px;font-weight:500">Impianti meccanici – Padiglione B, versione 3</div><div>PADB_MEC_v3.ifc (64,9 MB)</div><div>Nuova versione di «Impianti meccanici»</div><div class="t-bs">SHA-256 4f1c9a…e27b</div>' +
        `<div class="riga" style="gap:8px;margin-top:16px;align-items:flex-start">${check(true)}<div><div>Ho controllato: questi dati possono uscire</div><div class="t-bs">Il file va fuori dall'ente: conferma che il destinatario lo può avere.</div></div></div>`,
        btn('text', 'Annulla') + btn('filled', 'Conferma e invia', { icona: 'north_east', ui: 'acdat-conferma' }), { ui: 'dialogo-invio', larghezza: 600 }) }] };
    }
    if (k === 'segnalazioni') {
      const S = [[7, 'Diramazione 2.4 contro la trave T2-2', 'In conflitto', 'warning_amber_outlined', 'var(--error)', 'In corso', 'PB-031'], [6, 'Porta del locale tecnico senza classe REI', 'Cambiata in AURA', 'edit_outlined', ARANCIO, 'In corso', 'PB-030'], [5, 'Quota del controsoffitto diversa dalla tavola', 'Allineata', 'check', VERDE, 'In corso', 'PB-028'], [4, 'Manca il codice degli asset sulle UTA', 'Solo in AURA', 'home_outlined', 'var(--on-surface-variant)', 'Risolta', '']];
      const confronto = `<div style="padding:8px 12px 4px 44px" data-ui="acdat-conflitto"><div>È cambiata da tutte e due le parti: AURA non ha toccato niente. Scegli quali valori tenere.</div><div style="margin-top:8px"><b>Scadenza</b></div><div>AURA: 15/01/2027</div><div>ACDat: 29/01/2027</div><div class="riga" style="gap:8px;margin-top:10px">${btn('outlined', 'Tieni AURA', { compatto: true })}${btn('outlined', 'Prendi l\'ACDat', { compatto: true })}</div></div>`;
      return pagina(`<div class="riga" style="gap:8px;margin-bottom:12px">${tendina('Progetto', PROGETTO, { compatto: true, larghezza: 480 })}${btn('filled', 'Invia (1)', { icona: 'north_east', ui: 'acdat-invia' })}${iconBtn('refresh', 'Rileggi')}</div>` +
        S.map(([n, t, s, i, c, b, id]) => card(`<div class="riga" style="align-items:flex-start;gap:12px">${check(n === 6, n === 7)}<div style="flex:1"><div style="font-weight:500">n. ${n} – ${t}</div><div class="riga" style="gap:10px;margin-top:6px">${et(s, i, c)}<span>${b}</span>${id ? `<span>nell'ACDat: ${id}</span>` : ''}</div></div></div>${n === 7 ? confronto : ''}`, { stile: 'margin:0 0 10px' })).join(''));
    }
    if (k === 'registro') return pagina([['north_east', 'Documento inviato', 'PADB_MEC_v3.ifc', '24/12/2026 09:20 · Giulia Bianchi'], ['south_west', 'Segnalazioni lette', '1 nuove, 2 aggiornate, 1 in conflitto', '24/12/2026 09:05 · automatico'], ['south_west', 'Versione nuova trovata', 'Coperture – progetto esecutivo', '24/12/2026 09:05 · automatico'], ['info_outline', 'Account collegato', '', '23/12/2026 11:40 · Giulia Bianchi']]
      .map(([i, t, d, q]) => lt({ lead: ic(i), titolo: t, sotto: `${d ? `${d}<br>` : ''}${q} · ACDat della Regione (acdat.regione-esempio.it)`, sottoHtml: true })).join(''));
    const riga = (n, e, m = '') => `<div class="riga" style="gap:8px;padding:3px 0;align-items:flex-start">${ic({ si: 'check_circle_outline', no: 'cancel_outlined', prova: 'help_outline' }[e], 's18', `color:${{ si: VERDE, no: 'var(--error)', prova: 'var(--on-surface-variant)' }[e]}`)}<span><b style="font-weight:500">${n}:</b> ${{ si: 'Sì', no: 'No', prova: 'Da provare' }[e]}${m ? `. ${m}` : ''}</span></div>`;
    const gruppo = (t, r) => `<div style="font-weight:500;margin:10px 0 2px">${t}</div>${r.map(x => riga(...x)).join('')}`;
    const azioni = btn('text', 'Verifica', { icona: 'refresh', ui: 'acdat-verifica' }) + iconBtn('edit_outlined', 'Modifica il collegamento') + iconBtn('delete_outline', 'Elimina il collegamento');
    const testa = (e, u, ora) => `<div class="riga" style="gap:10px">${et(...e)}<span>${u}</span></div><div class="t-bs" style="margin-top:6px">Verificato il ${ora}</div>`;
    return pagina(btn('filled', 'Nuovo collegamento', { icona: 'add_link', ui: 'acdat-nuovo' }) + '<div style="height:12px"></div>' +
      sezione('ACDat della Regione', testa(['Funziona', 'check_circle_outline', VERDE], 'https://acdat.regione-esempio.it', '24/12/2026 09:05') +
        `<div style="margin-top:8px">Il tuo account: Giulia Bianchi</div><div>Aggiornamenti automatici con l'account di Giulia Bianchi.</div><div class="riga" style="gap:4px;margin-top:10px;font-weight:500">${ic('chevron_right', 's18')}Che cosa offre: 16 funzioni su 16, 3 da provare</div>`, azioni) +
      sezione('ACDat dello Studio progettista', testa(['Funziona in parte', 'rule_outlined', ARANCIO], 'https://cde.studio-esempio.it', '24/12/2026 09:05') +
        `<div style="margin-top:8px">Il tuo account non è collegato: serve per prendere, scegliere e inviare.</div><div class="riga" style="gap:8px;margin-top:8px">${btn('outlined', 'Collega il mio account', { icona: 'person_add_alt_1_outlined', ui: 'acdat-collega' })}${btn('outlined', 'Usa anche per i lavori automatici', { icona: 'schedule' })}</div>` +
        `<div class="riga" style="gap:4px;margin-top:12px;font-weight:500">${ic('expand_more', 's18')}Che cosa offre: 6 funzioni su 16, 2 da provare</div><div data-ui="acdat-matrice" style="padding-left:22px">` +
        gruppo('Accesso', [['Elenco delle API offerte', 'si'], ['Modo di accesso scelto', 'si']]) + gruppo('Documenti, versione 1.0', [['Scegliere documenti nell\'ACDat', 'prova', 'Dichiarata, non provata: AURA lo saprà la prima volta che una persona la usa'], ['Prendere i file', 'si'], ['Sapere se ci sono versioni nuove', 'si'], ['Inviare documenti', 'prova', 'Dichiarata, non provata: AURA lo saprà la prima volta che una persona la usa']]) +
        gruppo('Segnalazioni (BCF)', [['Leggere le segnalazioni', 'no', 'Il servizio non offre la BCF API']]) + '</div>', azioni));
  },
  configurazione(st) {
    const k = st.sotto || 'installazione';
    const barra = barraSchede([['installazione', 'Installazione'], ['aggiornamenti', 'Aggiornamenti'], ['server_mcp', 'Server MCP'], ['cartelle', 'Cartelle'], ['classi', 'Classi openBIM'], ['ontologia', 'Ontologia']].map(([c, t]) => ({ chiave: c, testo: t })), k, { base: 'bim/configurazione/', ui: 'barra-configurazione-bim', guida: false });
    const ok = (t, s) => lt({ denso: true, lead: `<span class="ok">${ic('check_circle_outline')}</span>`, titolo: t, sotto: s, stile: 'padding-left:0' });
    if (k === 'aggiornamenti') {
      const C = [['@thatopen/components', '3.6.1', '3.6.2', 'correzione', '10/01/2027'], ['@thatopen/components-front', '3.6.2'], ['@thatopen/fragments', '3.6.2'], ['web-ifc', '0.0.81'], ['three', '0.184.0']];
      return barra + `<div class="scorre pad" style="max-width:1000px">${sezione('C\'è 1 versione nuova', `<div>Ultimo controllo: 11/01/2027 07:00</div>` + C.map(([p, i, n, t, d]) => `<div style="padding-top:12px"><div class="riga wrap" style="gap:8px"><b style="font-family:monospace">${p}</b><span>installata ${i}${n ? `, disponibile ${n}` : ''}</span>${n ? `<span style="padding:2px 8px;border-radius:8px;background:#fff3e0;color:#b34700;font-size:12px">nuova (${t})</span><span class="t-bs">del ${d}</span>` : ''}</div>${n ? btn('text', 'Note di rilascio', { icona: 'open_in_new', compatto: true }) : ''}</div>`).join(''), btn('filled', 'Controlla ora', { icona: 'refresh', ui: 'controlla-ora' }), { ui: 'versioni-libreria' })}` +
        sezione('Avviso del lunedì', `<div class="riga" style="gap:16px"><div style="flex:1"><div>E-mail agli amministratori se c'è una versione nuova</div><div class="t-bs">Il lunedì dalle 7, solo se è uscito qualcosa. Chi la riceve si sceglie in Amministrazione → Organizzazione → Destinatari delle e-mail.</div></div>${interruttore(true)}</div>`, '', { ui: 'avviso-lunedi' }) + '</div>';
    }
    if (k === 'ontologia') {
      const A = [['EDIFICIO', 'Edificio', 0], ['IMPIANTI', 'Impianti', 0, 1], ['MECC', 'Impianti meccanici', 1, 1], ['UTA', 'Unità di trattamento aria', 2, 0, 1], ['CANALE', 'Canale d\'aria', 2], ['ELETTR', 'Impianti elettrici', 1], ['ANTINC', 'Antincendio', 0, 1], ['PORTA_REI', 'Porta resistente al fuoco', 1]];
      const P = [['Pset_UnitaryEquipmentTypeCommon', 'Reference', 'testo', '', 'sì'], ['Pset_ManufacturerTypeInformation', 'Manufacturer', 'testo', '', 'sì'], ['Pset_ManufacturerTypeInformation', 'ModelReference', 'testo', '', 'sì'], ['Ente_Asset', 'CodiceAsset', 'testo', '', 'sì'], ['Ente_Asset', 'PortataAria', 'numero', 'm³/h', 'no']];
      return barra + `<div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:0"><div class="col" style="width:380px;flex:none"><div class="riga" style="padding:10px 12px;gap:8px">${btn('filled', 'Nuova classe', { icona: 'add', compatto: true })}${btn('outlined', 'Importa', { icona: 'upload_file', compatto: true })}${btn('outlined', 'Esporta', { icona: 'download_outlined', compatto: true })}</div><div class="scorre">${A.map(([c, n, l, a, s]) => `<div class="riga" style="padding:8px 12px 8px ${12 + l * 22}px;gap:8px;${s ? 'background:var(--primary-container)' : ''}">${ic(a ? 'expand_more' : 'chevron_right', 's18')}<span style="flex:1">${esc(n)}</span><span class="t-bs">${c}</span></div>`).join('')}</div></div><div class="vdiv"></div>` +
        `<div class="scorre pad" style="flex:1" data-ui="scheda-classe"><div class="t-tm">UTA – Unità di trattamento aria</div><div class="t-bs" style="margin:4px 0 12px">Classe IFC: IfcUnitaryEquipment · tipo AIRHANDLER · categoria degli asset UTA</div><b>Proprietà attese</b>${tabella([{ t: 'Insieme (Pset)', w: 280 }, { t: 'Nome', w: 150 }, { t: 'Tipo', w: 90 }, { t: 'Unità', w: 80 }, { t: 'Obbligatoria', w: 110 }], P, { ui: 'proprieta-attese' })}</div></div>`;
    }
    return barra + `<div class="scorre pad" style="max-width:1000px">${sezione('Il servizio BIM è attivo', ok('Indirizzo del servizio impostato') + ok('Servizio raggiungibile') + ok('Cartella dei modelli scrivibile') + '<div style="margin-top:8px"><b>Indirizzo:</b> http://bim:8080</div><div><b>Conversioni:</b> 7 riuscite, 1 in corso, 0 in coda, 0 non riuscite</div>', iconBtn('refresh', 'Controlla di nuovo'), { ui: 'stato-servizio-bim' })}` +
      sezione('Dove sta il servizio', '<div>Il servizio che converte i modelli può stare sullo stesso server di AURA o su un altro: cambia solo BIM_URL. I modelli e i dati restano sempre nell\'archivio e nel database di AURA.</div>') + '</div>';
  },
};

PAGINE.bim = st => {
  const k = BIM_PAGINE[st.scheda] ? st.scheda : 'sedi';
  const r = BIM_PAGINE[k](st), o = typeof r === 'string' ? { html: r } : r;
  return { ...o, html: `${barraSchede(schedeDi('bim'), k, { base: 'bim/' })}${barraSede()}<div class="pagina">${o.html}</div>${crediti([['That Open Engine e Fragments', 'That Open Company', 'MIT'], ['web-ifc', 'That Open Company e contributori', 'MPL-2.0']])}` };
};
