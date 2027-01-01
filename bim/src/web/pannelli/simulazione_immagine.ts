const ALTA = 26;

/** L'immagine del modello con sotto data, contratto e legenda. colore null: gli elementi hanno il colore del modello. */
export async function immagineAllaData(png: string, titolo: string, contratto: string, legenda: { nome: string; colore: string | null }[], nota: string): Promise<Blob> {
  const i = new Image();
  i.src = png;
  await i.decode();
  const t = document.createElement("canvas");
  const c = t.getContext("2d")!;
  const larga = Math.max(i.width, 640);
  const carattere = (n: number, peso = "") => `${peso} ${n}px Roboto, "Segoe UI", Arial, sans-serif`;
  // la legenda va a capo quando finisce la larghezza
  c.font = carattere(15);
  const posti: { x: number; y: number }[] = [];
  let x = 16;
  let righe = 0;
  for (const v of legenda) {
    const l = c.measureText(v.nome).width + 40;
    if (x + l > larga - 16 && x > 16) { x = 16; righe++; }
    posti.push({ x, y: righe });
    x += l;
  }
  const piede = 64 + (legenda.length ? (righe + 1) * ALTA : 0) + (nota ? ALTA : 0);
  t.width = larga;
  t.height = i.height + piede;
  c.fillStyle = "#ffffff";
  c.fillRect(0, 0, t.width, t.height);
  c.drawImage(i, (larga - i.width) / 2, 0);
  const taglia = (s: string, max: number) => {
    if (c.measureText(s).width <= max) return s;
    let k = s.length;
    while (k > 1 && c.measureText(`${s.slice(0, k)}…`).width > max) k--;
    return `${s.slice(0, k)}…`;
  };
  const y = i.height;
  c.fillStyle = "#191c20";
  c.textBaseline = "middle";
  c.font = carattere(20, "600");
  c.fillText(titolo, 16, y + 20);
  c.font = carattere(15);
  c.fillText(taglia(contratto, larga - 32), 16, y + 46);
  legenda.forEach((v, k) => {
    const p = posti[k];
    const yy = y + 64 + p.y * ALTA + ALTA / 2;
    if (v.colore) {
      c.fillStyle = v.colore;
      c.fillRect(p.x, yy - 7, 14, 14);
    }
    c.strokeStyle = "#73777f";
    c.strokeRect(p.x + 0.5, yy - 6.5, 13, 13);
    c.fillStyle = "#191c20";
    c.fillText(v.nome, p.x + 20, yy);
  });
  if (nota) {
    c.fillStyle = "#42474e";
    c.font = carattere(13);
    c.fillText(taglia(nota, larga - 32), 16, t.height - ALTA / 2);
  }
  return new Promise((si, no) => t.toBlob((b) => (b ? si(b) : no(new Error("il browser non ha prodotto l'immagine"))), "image/png"));
}
