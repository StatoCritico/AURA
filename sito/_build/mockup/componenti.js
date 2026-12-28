// Componenti Material 3 del mockup (stessi nomi e stesse misure dei widget di Flutter usati da AURA).
'use strict';
const esc = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const attr = o => Object.entries(o || {}).filter(([, v]) => v !== undefined && v !== null && v !== false)
  .map(([k, v]) => v === true ? ` ${k}` : ` ${k}="${esc(v)}"`).join('');

/** Icona Material (nome di Flutter: map_outlined, help_outline, send…). */
function ic(nome, cls = '', stile = '') {
  const d = (window.ICONE || {})[nome];
  if (!d) console.warn('icona mancante', nome);
  return `<svg class="ic ${cls}" viewBox="0 0 24 24" aria-hidden="true"${stile ? ` style="${stile}"` : ''}>${d || ''}</svg>`;
}

/** Pulsante: tipo filled | tonal | outlined | text. */
function btn(tipo, testo, o = {}) {
  const cls = ['btn', tipo, o.icona ? 'con-icona' : '', o.compatto ? 'compatto' : '', o.dis ? 'dis' : '', o.cls || ''].join(' ');
  return `<button class="${cls}"${attr({ 'data-ui': o.ui, 'data-tip': o.tip, 'data-vai': o.vai, 'data-apri': o.apri, style: o.stile })}>` +
    `${o.icona ? ic(o.icona) : ''}<span>${esc(testo)}</span>${o.dopo ? ic(o.dopo) : ''}</button>`;
}
function iconBtn(icona, tip, o = {}) {
  return `<button class="icon-btn ${o.filled ? 'filled' : ''} ${o.cls || ''}"${attr({ 'data-tip': tip, 'aria-label': tip, 'data-ui': o.ui, disabled: o.dis, 'data-apri': o.apri, style: o.stile })}>${ic(icona, o.piccola ? 's18' : '')}</button>`;
}

/** Campo con bordo (OutlineInputBorder) e etichetta che galleggia; tendina con la freccia. */
function campo(etichetta, valore, o = {}) {
  const cls = ['campo', o.blocco ? 'blocco' : '', o.denso ? 'denso' : '', o.compatto ? 'compatto' : '', o.fuoco ? 'fuoco' : '',
    o.multi ? 'multi' : '', o.su ? `su-${o.su}` : '', (!valore && !o.hint && etichetta) ? 'vuoto' : ''].join(' ');
  const lab = etichetta ? `<span class="lab${!valore && !o.hint ? ' dentro' : ''}">${esc(etichetta)}</span>` : '';
  const val = valore ? `<span class="val">${o.html ? valore : esc(valore)}</span>` : (o.hint ? `<span class="val hint">${esc(o.hint)}</span>` : '<span class="val"></span>');
  const inner = (!valore && !o.hint && etichetta) ? `<span class="val var" style="font-size:${o.compatto ? 13 : 16}px">${esc(etichetta)}</span>` : `${lab}${val}`;
  const el = `<div class="${cls}"${attr({ 'data-ui': o.ui, style: (o.larghezza ? `width:${o.larghezza}px;` : '') + (o.stile || ''), 'data-apri': o.apri, 'data-tip': o.tip })}>` +
    `${o.prefisso ? ic(o.prefisso) : ''}${inner}${o.tendina ? ic('arrow_drop_down') : ''}${o.suffisso ? ic(o.suffisso) : ''}` +
    `${o.helper ? `<span class="helper">${esc(o.helper)}</span>` : ''}</div>`;
  return o.helper ? `<div class="campo-wrap con-helper"${o.blocco ? ' style="display:block"' : ''}>${el}</div>` : el;
}
const tendina = (etichetta, valore, o = {}) => campo(etichetta, valore, { ...o, tendina: true });

function chip(testo, o = {}) {
  const cls = ['chip', o.sel ? 'sel' : '', o.icona ? 'con-icona' : '', o.compatto ? 'compatto' : '', o.tipo || ''].join(' ');
  return `<span class="${cls}"${attr({ 'data-ui': o.ui, 'data-tip': o.tip })}>${o.icona ? ic(o.icona) : ''}${o.sel && o.spunta ? ic('check', 's18') : ''}${esc(testo)}${o.chiudi ? ic('close', 's18') : ''}</span>`;
}
function segmenti(voci, scelto, o = {}) {
  return `<div class="segmenti"${attr({ 'data-ui': o.ui })}>` + voci.map((v, i) => {
    const [testo, icona] = Array.isArray(v) ? v : [v, null];
    const sel = Array.isArray(scelto) ? scelto.includes(i) : i === scelto;
    return `<span class="segmento ${sel ? 'sel' : ''}">${sel && !o.senzaSpunta && !icona ? ic('check') : ''}${icona ? ic(icona) : ''}${esc(testo)}</span>`;
  }).join('') + '</div>';
}
const check = (on, dis) => `<span class="check ${on ? 'on' : ''} ${dis ? 'dis' : ''}">${on ? ic('check') : ''}</span>`;
const interruttore = on => `<span class="interruttore ${on ? 'on' : ''}"></span>`;
const radio = on => `<span class="radio ${on ? 'on' : ''}"></span>`;

function card(contenuto, o = {}) {
  return `<div class="card ${o.pad === false ? '' : 'pad'} ${o.cls || ''}"${attr({ 'data-ui': o.ui, style: o.stile })}>${contenuto}</div>`;
}
/** Sezione (Card con titolo e azioni a destra), come Sezione in comuni.dart. */
function sezione(titolo, contenuto, azioni = '', o = {}) {
  return `<section class="card sezione ${o.cls || ''}"${attr({ 'data-ui': o.ui, style: o.stile })}><div class="tit"><h2>${esc(titolo)}</h2>${azioni}</div>${contenuto}</section>`;
}
function lt(o) {
  const cls = ['lt', o.denso ? 'denso' : '', o.tre ? 'tre' : '', o.sel ? 'sel' : ''].join(' ');
  return `<div class="${cls}"${attr({ 'data-ui': o.ui, style: o.stile })}>${o.lead ? `<div class="lead">${o.lead}</div>` : ''}` +
    `<div class="corpo"><div class="tt"${o.stileTitolo ? ` style="${o.stileTitolo}"` : ''}>${o.titoloHtml || esc(o.titolo)}</div>${o.sotto ? `<div class="st">${o.sottoHtml ? o.sotto : esc(o.sotto)}</div>` : ''}</div>` +
    `${o.trail ? `<div class="trail">${o.trail}</div>` : ''}</div>`;
}

/**
 * Barra delle schede (BarraSchede): [{chiave, icona, testo, stato: 'mostra'|'nc'}], chiave aperta.
 * o.base: hash a cui si aggiunge la chiave della scheda; o.guida: pulsante «Guida» (barra di primo livello).
 */
function barraSchede(schede, aperta, o = {}) {
  const soloTesto = schede.every(s => !s.icona);
  const cls = ['barra-schede', soloTesto ? 'testo' : '', o.icone ? 'icone' : '', o.equa ? 'equa' : ''].join(' ');
  const voci = schede.map(s => {
    const sel = s.chiave === aperta;
    const href = o.href ? o.href(s.chiave) : o.base !== undefined ? `#${o.base}${s.chiave}` : null;
    return `<a class="scheda ${sel ? 'sel' : ''} ${s.stato || ''}"${attr({ href, 'data-ui': `scheda-${s.chiave}`, 'data-tip': s.tip || suggerimento(s.testo), role: 'tab', 'aria-selected': sel ? 'true' : 'false' })}>` +
      `${s.icona ? ic(s.icona) : ''}<span class="txt">${esc(s.testo)}</span>${sel ? '<span class="ind"></span>' : ''}</a>`;
  }).join('');
  const guida = o.guida === false ? '' : `<div class="guida-btn ${o.guidaAttiva ? 'attivo' : ''}" data-ui="pulsante-guida" data-tip="Guida: poi fai clic su una voce o su un controllo">` +
    `${soloTesto ? '' : ic('help_outline')}<span>Guida</span></div>`;
  return `<div class="${cls}"${attr({ 'data-ui': o.ui || 'barra-schede' })}><div class="schede" role="tablist">${voci}</div>${guida}${o.destra || ''}${o.guida === false ? '' : pulsanteChatAi(soloTesto)}</div>`;
}

/** Walkie-talkie (IconeAura del frontend, frontend/icone/genera.py). */
const ICONA_CHAT_AI = '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M7.9 1.6h1l.5.5v5.5h4V6.1l.5-.5h1.8l.5.5v1.5h1l.8.8v13.2l-.8.8H6.8l-.8-.8V8.4l.8-.8h.6V2.1zM7.8 9.4v11.2h8.4V9.4zM9.5 10.8h5l.3.3v2.2l-.3.3h-5l-.3-.3v-2.2zM9.2 15h5.6v1.1H9.2zm0 1.9h5.6V18H9.2zm0 1.9h5.6v1.1H9.2z" fill-rule="evenodd"/></svg>';

/** Pulsante «Chat AI», all'estrema destra della barra di primo livello, oltre il «Guida». */
function pulsanteChatAi(soloTesto) {
  return `<div class="guida-btn chat-btn" data-ui="pulsante-chat-ai" data-tip="Chat AI: fai una domanda sui dati di AURA">${soloTesto ? '' : ICONA_CHAT_AI}<span>Chat AI</span></div>`;
}

/** Riga unica delle tabelle (BarraSecondaria): sottovoci a sinistra, filtri al centro, Elenco/Scheda singola a destra. */
function barraSecondaria(schede, aperta, centro, o = {}) {
  const sinistra = schede.length ? `<div class="sinistra">${schede.map(s => {
    const sel = s.chiave === aperta;
    return `<a class="scheda ${sel ? 'sel' : ''}"${attr({ href: o.base !== undefined ? `#${o.base}${s.chiave}` : null, 'data-ui': `sottoscheda-${s.chiave}`, 'data-tip': suggerimento(s.testo) })}>` +
      `${ic(s.icona)}<span>${esc(s.testo)}</span>${sel ? '<span class="ind"></span>' : ''}</a>`;
  }).join('')}</div>` : '';
  const vista = o.vista ?? 0;
  const viste = o.viste === false ? '' : `<div class="destra" data-ui="viste">` +
    `<div class="vista ${vista === 0 ? 'sel' : ''}" data-ui="vista-elenco" data-tip="Vista tabellare con tutte le colonne, modificabile cella per cella">${ic('table_rows_outlined')}<span>Elenco</span></div>` +
    `<div class="vista ${vista === 1 ? 'sel' : ''} ${o.schedaAttiva === false ? 'dis' : ''}" data-ui="vista-scheda" data-tip="Tutti i dati di una riga, con precedente e successiva">${ic('article_outlined')}<span>Scheda singola</span></div></div>`;
  return `<div class="barra-sec" data-ui="barra-secondaria">${sinistra}<div class="centro">${centro}</div>${viste}</div>`;
}

/**
 * Griglia di TabellaScheda: colonne [{t, w, num}], righe [[valori]] (stringhe o {html}), o.sel indice della riga selezionata.
 */
function tabella(colonne, righe, o = {}) {
  const totale = colonne.reduce((a, c) => a + (c.w || 120), 0);
  const testa = colonne.map((c, i) => `<th style="width:${c.w || 120}px">${esc(c.t)}${o.ordina === i ? ' ' + ic('arrow_upward') : ''}${c.filtro ? `<span class="freccia-filtro">${ic('arrow_drop_down')}</span>` : ''}</th>`).join('');
  const corpo = righe.map((r, i) => `<tr class="${i === o.sel ? 'sel' : ''}"${attr({ 'data-ui': `riga-${i}` })}>` + r.map((v, j) => {
    const c = colonne[j] || {};
    const html = v && typeof v === 'object' ? v.html : esc(v);
    return `<td class="${c.num ? 'num' : ''}">${html}</td>`;
  }).join('') + '</tr>').join('');
  return `<div class="tab-wrap"${attr({ 'data-ui': o.ui || 'tabella' })}><div class="tab-corpo"><table class="tabella" style="width:${Math.max(totale, o.min || 0)}px">` +
    `<thead><tr>${testa}</tr></thead><tbody>${corpo}</tbody></table>${o.dopo || ''}</div></div>`;
}

/** Scheda singola: intestazione con freccia indietro, titolo, precedente/successiva. */
function intestazioneScheda(titolo, i, n) {
  return `<div class="scheda-titolo" data-ui="intestazione-scheda">${iconBtn('arrow_back', 'Torna all\'elenco')}<div class="t-tm">${esc(titolo)}</div>` +
    `${iconBtn('chevron_left', 'Precedente')}<span>${i} / ${n}</span>${iconBtn('chevron_right', 'Successiva')}</div>`;
}
/** Campi della scheda in due colonne: [etichetta, valore, {ro, multi, destra, scelta, data}]. */
function campiScheda(campi, o = {}) {
  return `<div class="campi ${o.una ? 'una' : ''}" data-ui="${o.ui || 'campi-scheda'}">` + campi.map(([et, val, f = {}]) =>
    `<div class="rigacampo"${f.ui ? ` data-ui="${f.ui}"` : ''}><div class="et">${esc(et)}</div><div class="casella ${f.ro ? 'ro' : ''} ${f.multi ? 'multi' : ''} ${f.destra ? 'destra' : ''}">` +
    `<span>${f.html ? val : esc(val)}</span>${f.scelta ? `<span class="freccia">${ic('arrow_drop_down')}</span>` : ''}${f.data ? `<span class="freccia">${ic('calendar_today_outlined', 's18')}</span>` : ''}</div></div>`).join('') + '</div>';
}

function dialogo(titolo, contenuto, azioni, o = {}) {
  return `<div class="velo" data-ui="velo"><div class="dialogo" role="dialog"${attr({ 'data-ui': o.ui || 'dialogo', style: `width:${o.larghezza || 560}px;${o.stile || ''}` })}>` +
    `${titolo ? `<h2>${esc(titolo)}</h2>` : ''}<div class="dcorpo">${contenuto}</div>${azioni ? `<div class="dazioni">${azioni}</div>` : ''}</div></div>`;
}
/** Menu a comparsa: voci [testo | {testo, icona, sel, dis, sep, info, colore}], posizione {x, y} o {destra, basso}. */
function menu(voci, pos, o = {}) {
  const st = Object.entries(pos).map(([k, v]) => `${{ x: 'left', y: 'top', destra: 'right', basso: 'bottom' }[k] || k}:${v}px`).join(';');
  return `<div class="menu"${attr({ 'data-ui': o.ui || 'menu', style: st + (o.larghezza ? `;width:${o.larghezza}px` : '') })}>` + voci.map(v => {
    if (v === '-') return '<div class="msep"></div>';
    const x = typeof v === 'string' ? { testo: v } : v;
    return `<div class="mv ${x.sel ? 'sel' : ''} ${x.dis ? 'dis' : ''} ${x.info ? 'info' : ''} ${o.denso ? 'denso' : ''}"${attr({ 'data-ui': x.ui })}>` +
      `${x.icona ? ic(x.icona, 's18', x.colore ? `color:${x.colore}` : '') : ''}<span>${esc(x.testo)}</span></div>`;
  }).join('') + '</div>';
}
const snack = testo => `<div class="snack" data-ui="messaggio">${esc(testo)}</div>`;
const crediti = voci => `<div class="crediti">Componenti esterni: ${voci.map(([n, a, l]) => `<a>${esc(n)}</a> (${esc(a)}, ${esc(l)})`).join(' · ')}</div>`;

/** Formati italiani. */
const euro = n => n == null || n === '' ? '' : Number(n).toLocaleString('it-IT', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' €';
const data = s => s ? s.split('-').reverse().join('/') : '';
