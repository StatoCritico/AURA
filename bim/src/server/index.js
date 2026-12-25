import { creaServizio, leggiConfigurazione } from './servizio.js';

const config = leggiConfigurazione();
const server = creaServizio(config);
server.listen(config.porta, () => {
  config.registra('info', `servizio BIM in ascolto sulla porta ${server.address().port}`);
  if (!config.chiave) config.registra('errore', 'BIM_API_KEY non impostata: /api risponde 503');
});
for (const segnale of ['SIGTERM', 'SIGINT']) {
  process.on(segnale, () => {
    server.esecutore.ferma();
    server.close(() => process.exit(0));
    server.closeAllConnections();
    setTimeout(() => process.exit(0), 3000).unref();
  });
}
