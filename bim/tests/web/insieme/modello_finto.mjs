// Modello di IA simulato (API compatibile OpenAI) per la Chat AI: chiede uno strumento BIM e poi ripete il risultato in due righe.
// Non prova la bravura di un modello: prova il giro intero, dagli strumenti ai collegamenti sotto la risposta.
import http from 'node:http';

http.createServer(async (req, res) => {
  let testo = '';
  for await (const pezzo of req) testo += pezzo;
  const dati = JSON.parse(testo || '{}');
  const messaggi = dati.messages ?? [];
  const ultimo = messaggi.at(-1);
  const domanda = messaggi.filter((m) => m.role === 'user').at(-1)?.content ?? '';
  const nomi = (dati.tools ?? []).map((t) => t.function.name);
  let messaggio;
  if (ultimo?.role === 'tool') messaggio = { role: 'assistant', content: `Dai modelli della sede risulta:\n\n${String(ultimo.content).slice(0, 700)}` };
  else if (nomi.includes('bim_elementi') && dati.tool_choice !== 'none') {
    const sede = /\b1[A-Z]{3}\b/.exec(domanda)?.[0];
    messaggio = { role: 'assistant', content: null, tool_calls: [{ id: 'c1', type: 'function',
      function: { name: 'bim_elementi', arguments: JSON.stringify({ classe: 'IfcDoor', ...(sede ? { sede } : {}) }) } }] };
  } else messaggio = { role: 'assistant', content: 'Modello simulato: nessuno strumento BIM disponibile per questa domanda.' };
  console.log(new Date().toISOString(), nomi.length, 'strumenti;', messaggio.tool_calls ? messaggio.tool_calls[0].function.name : 'testo');
  res.writeHead(200, { 'Content-Type': 'application/json' });
  res.end(JSON.stringify({ choices: [{ index: 0, message: messaggio, finish_reason: 'stop' }] }));
}).listen(Number(process.env.PORTA ?? 8503), '127.0.0.1');
