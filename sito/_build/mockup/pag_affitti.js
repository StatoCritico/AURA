// Affitti (24/12/2026): solo il Quadro, con importi inventati; le altre schede mostrano la stessa pagina.
'use strict';
PAGINE.affitti = st => {
  const k = SCHEDE.affitti.some(([c]) => c === st.scheda) ? st.scheda : 'quadro';
  const C = [['Canoni attivi dell\'anno', '184.200,00 €'], ['Canoni passivi dell\'anno', '96.750,00 €'], ['Arretrati', '3.480,00 €'], ['ISTAT da applicare', '4 contratti'], ['Quote condominiali da recuperare', '2.115,00 €'], ['Immobili sfitti', '3'], ['Aste aperte', '1']];
  return `${barraSchede(schedeDi('affitti'), k, { base: 'affitti/' })}<div class="scorre pad"><div class="riga wrap" style="gap:12px">${C.map(([t, v]) => card(`<div class="t-bs">${esc(t)}</div><div style="font-size:22px;font-weight:500;margin-top:4px">${v}</div>`, { stile: 'width:250px;margin:0' })).join('')}</div></div>`;
};
