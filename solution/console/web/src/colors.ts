// Carbon data visualization, categorical palette (light), in Carbon's order: the same list as the Streamlit dashboard
// (dashboard/pages.py). One series, one color, on every page: the color comes from the series or category name, never
// from its position in a chart.
export const PALETTE = [
  '#6929c4',
  '#1192e8',
  '#005d5d',
  '#9f1853',
  '#fa4d56',
  '#570408',
  '#198038',
  '#002d9c',
  '#ee538b',
  '#b28600',
  '#009d9a',
  '#012749',
  '#8a3800',
  '#a56eff',
];

const NAMED = [
  'Requests',
  'p50',
  'p95',
  'sql',
  'doc',
  'hybrid',
  'clarify',
  'refuse',
  'policy',
  'yassir',
  'fallback',
  'employee',
  'manager',
  'hr_admin',
];
const FIXED: Record<string, string> = Object.fromEntries(NAMED.map((name, i) => [name, PALETTE[i]]));
// The French series of the jury pages take the color of the code they stand for, so a category looks the same in the
// plain view and under "Détails techniques".
const SAME_AS: Record<string, string> = {
  Questions: 'Requests',
  'Temps de réponse p95 (s)': 'p95',
  'Données RH': 'sql',
  Documents: 'doc',
  'Précision demandée': 'clarify',
  'Refus sécurité': 'refuse',
  "Accueil, règles d'accès, préférences": 'policy',
  Salariés: 'employee',
  Managers: 'manager',
  RH: 'hr_admin',
};
for (const [name, code] of Object.entries(SAME_AS)) FIXED[name] = FIXED[code];
FIXED['Je ne trouve pas'] = PALETTE[10];

// CRC-32, as zlib.crc32 in the dashboard: the same name gets the same color in both.
const TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

function crc32(text: string): number {
  const bytes = new TextEncoder().encode(text);
  let crc = 0xffffffff;
  for (const b of bytes) crc = TABLE[(crc ^ b) & 0xff] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

export function color(name: string): string {
  return FIXED[name] ?? PALETTE[crc32(name) % PALETTE.length];
}

export function scale(names: string[]): Record<string, string> {
  return Object.fromEntries(names.map((n) => [n, color(n)]));
}
