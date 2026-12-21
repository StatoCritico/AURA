# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AUSL della Romagna – AURA
"""Caselle a discesa (<select>) usabili dalla pagina remota (21/12/2026).

Il browser senza finestra disegna l'elenco di un <select> in una finestrella a parte, che lo screencast della
pagina non mostra: dall'app si vedeva la casella ma l'elenco non si apriva (es. «Cambia utenza di lavoro → Scegli»
dell'Agenzia delle Entrate). Questo script, aggiunto a ogni documento del contesto (anche nei riquadri), apre al suo
posto un elenco disegnato dentro la pagina (in uno shadow DOM, senza toccare gli stili del sito): un clic su una voce
imposta la scelta e manda gli eventi `input` e `change` come una scelta vera; Esc o un clic fuori lo chiude. Le
caselle a scelta multipla o con più righe visibili restano come sono (non hanno la finestrella).
"""

SCRIPT = r"""
(() => {
  // una volta per documento (document.open/write sostituisce il documento ma non la finestra)
  if (document.__auraTendine) return;
  document.__auraTendine = true;
  let aperto = null;
  const chiudi = () => { if (aperto) { aperto.host.remove(); aperto = null; } };
  const sceglibile = (s) => s && !s.multiple && !(s.size > 1) && !s.disabled;
  function apri(sel) {
    chiudi();
    const r = sel.getBoundingClientRect();
    const host = document.createElement('div');
    host.setAttribute('data-aura-tendina', '');
    const radice = host.attachShadow({ mode: 'open' });
    const sotto = window.innerHeight - r.bottom - 8, sopra = r.top - 8;
    const giu = sotto >= 160 || sotto >= sopra;
    const alt = Math.max(120, Math.min(giu ? sotto : sopra, Math.round(window.innerHeight * 0.6)));
    host.style.cssText = 'position:fixed;z-index:2147483647;left:' + Math.max(4, r.left) + 'px;' +
      (giu ? 'top:' + (r.bottom + 2) + 'px;' : 'bottom:' + (window.innerHeight - r.top + 2) + 'px;') +
      'min-width:' + Math.max(160, r.width) + 'px;max-width:' + Math.max(200, window.innerWidth - Math.max(4, r.left) - 8) + 'px;';
    radice.innerHTML = '<style>' +
      '.e{background:#fff;color:#111;border:1px solid #666;box-shadow:0 4px 14px rgba(0,0,0,.25);overflow-y:auto;' +
      'font:14px/1.35 Arial,Helvetica,sans-serif;max-height:' + alt + 'px}' +
      '.v{padding:6px 10px;cursor:pointer;white-space:nowrap}.v:hover{background:#dbe7f7}' +
      '.s{background:#1a5fb4;color:#fff}.d{color:#999;cursor:default}.d:hover{background:#fff}' +
      '.g{padding:6px 8px 2px;font-weight:bold;color:#333}.g~.v{padding-left:18px}</style><div class="e" role="listbox"></div>';
    const elenco = radice.querySelector('.e');
    let scelta = null;
    Array.from(sel.children).forEach((figlio) => {
      const voci = figlio.tagName === 'OPTGROUP' ? Array.from(figlio.children) : [figlio];
      if (figlio.tagName === 'OPTGROUP') {
        const g = document.createElement('div'); g.className = 'g'; g.textContent = figlio.label; elenco.appendChild(g);
      }
      voci.forEach((o) => {
        if (o.tagName !== 'OPTION' || o.hidden) return;
        const v = document.createElement('div');
        v.className = 'v' + (o.selected ? ' s' : '') + (o.disabled || (figlio.disabled) ? ' d' : '');
        v.setAttribute('role', 'option');
        v.textContent = o.label || o.text || '\u00a0';
        if (o.selected) scelta = v;
        if (!(o.disabled || figlio.disabled)) {
          v.addEventListener('mousedown', (e) => { e.preventDefault(); e.stopPropagation(); });
          v.addEventListener('click', (e) => {
            e.preventDefault(); e.stopPropagation();
            chiudi();
            if (sel.selectedIndex !== o.index) {
              sel.selectedIndex = o.index;
              sel.dispatchEvent(new Event('input', { bubbles: true }));
              sel.dispatchEvent(new Event('change', { bubbles: true }));
            }
            sel.focus();
          });
        }
        elenco.appendChild(v);
      });
    });
    (document.body || document.documentElement).appendChild(host);
    if (scelta) elenco.scrollTop = Math.max(0, scelta.offsetTop - elenco.clientHeight / 2);
    aperto = { host, sel };
  }
  document.addEventListener('mousedown', (e) => {
    if (aperto && (e.composedPath ? e.composedPath() : []).includes(aperto.host)) return;  // clic nell'elenco
    const sel = e.target && e.target.closest ? e.target.closest('select') : null;
    if (aperto && (!sel || sel !== aperto.sel)) chiudi();
    else if (aperto && sel === aperto.sel) { e.preventDefault(); chiudi(); return; }
    if (!sceglibile(sel) || e.button !== 0) return;
    e.preventDefault();
    sel.focus();
    apri(sel);
  }, true);
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') chiudi(); }, true);
  window.addEventListener('resize', chiudi);
  // la pagina che scorre chiude l'elenco; lo scorrimento dentro l'elenco no
  document.addEventListener('scroll', (e) => {
    if (aperto && !(e.composedPath ? e.composedPath() : []).includes(aperto.host)) chiudi();
  }, true);
})();
"""
