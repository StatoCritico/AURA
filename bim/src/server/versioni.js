// Versioni del servizio e dei componenti, da package.json (dove sono esatte, comprese quelle del solo visualizzatore).
import fs from 'node:fs';

const pacchetto = JSON.parse(fs.readFileSync(new URL('../../package.json', import.meta.url), 'utf8'));
const tutte = { ...pacchetto.dependencies, ...pacchetto.devDependencies };

export const versioneServizio = () => pacchetto.version;
export const versioniComponenti = () => Object.fromEntries(Object.keys(tutte).sort().map((k) => [k, tutte[k]]));
