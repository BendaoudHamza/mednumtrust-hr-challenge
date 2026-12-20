// "How I found this answer": one plain sentence per answer, built only from the response fields (the SQL text, the
// cited sources). No SQL, no table, no route reaches a normal user; the jury mode shows those separately.
import type { ChatAnswer } from './api';
import type { Lang } from './i18n';

// Words a file name writes without accents or in lower case, as a reader expects them.
const ACCENTS: Record<string, string> = {
  teletravail: 'télétravail',
  conges: 'congés',
  remuneration: 'rémunération',
  prevoyance: 'prévoyance',
  securite: 'sécurité',
  ethique: 'éthique',
  regles: 'règles',
  reglement: 'règlement',
  interieur: 'intérieur',
  deplacements: 'déplacements',
  faq: 'FAQ',
  rh: 'RH',
  ia: 'IA',
};

/** "RH-Politiques/Politique_Teletravail_v3_2026.pdf" -> "Politique télétravail v3 2026": a title a person reads. */
export function documentTitle(sourceId: string): string {
  const name = (sourceId.split('/').pop() ?? sourceId).replace(/\.[^.]+$/, '').replace('_SCAN', '');
  const words = name
    .split(/[_\-\s]+/)
    .filter(Boolean)
    .map((w, i) => ACCENTS[w.toLowerCase()] ?? (i > 0 && /^[A-Z][a-z]+$/.test(w) ? w.toLowerCase() : w));
  const text = words.join(' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The distinct readable titles of the documents an answer cites, in citation order. */
export function documentTitles(a: ChatAnswer): string[] {
  return [...new Set(a.sources.map((s) => documentTitle(s.source_id)))];
}

// What a query read, from the most specific table to the most general. Each subject: French and English noun
// phrase, and whether the French noun is plural / feminine (for "votre / vos" and "le / la / les").
interface Subject {
  fr: string;
  en: string;
  plural?: boolean;
  feminine?: boolean;
}
const LEAVE_TYPES: Record<string, { fr: string; en: string }> = {
  CP: { fr: 'congés payés', en: 'paid leave' },
  RTT: { fr: 'RTT', en: 'RTT' },
  MAL: { fr: 'arrêts maladie', en: 'sick leave' },
  MAT: { fr: 'congé maternité', en: 'maternity leave' },
  PAT: { fr: 'congé paternité', en: 'paternity leave' },
  SS: { fr: 'congé sans solde', en: 'unpaid leave' },
  FAM: { fr: 'congés pour événement familial', en: 'family leave' },
};
const TABLES: [RegExp, Subject][] = [
  [/\bsalary_grid\b/, { fr: 'grille des salaires', en: 'salary grid', feminine: true }],
  [/\bsalaries\b/, { fr: 'rémunération', en: 'pay', feminine: true }],
  [/\btraining(s|_enrollments)\b/, { fr: 'formations', en: 'training', plural: true }],
  [/\bperformance_reviews\b/, { fr: 'entretiens annuels', en: 'performance reviews', plural: true }],
  [/\bapplications\b/, { fr: 'candidatures', en: 'applications', plural: true }],
  [/\bjob_postings\b/, { fr: 'offres d’emploi', en: 'job postings', plural: true }],
  [/\b(employees|departments|sites|job_positions)\b/, { fr: 'effectifs', en: 'headcount', plural: true }],
];

function leaveSubject(sql: string): Subject | null {
  const balances = /\bleave_balances\b/.test(sql);
  if (!balances && !/\bleave_requests\b/.test(sql)) return null;
  const code = Object.keys(LEAVE_TYPES).find((c) => new RegExp(`'${c}'`).test(sql));
  const kind = code ? LEAVE_TYPES[code] : { fr: 'congés', en: 'leave' };
  // The first selected expression says which figure was computed: days taken, or what is left.
  const first = sql.replace(/\s+/g, ' ').match(/select (.*?)(,| from )/i)?.[1] ?? '';
  const taken = /taken_days/.test(first) && !/accrued|carried|-/.test(first);
  if (!balances) return { fr: `demandes de ${kind.fr}`, en: `${kind.en} requests`, plural: true, feminine: true };
  if (taken) return { fr: `jours de ${kind.fr} pris`, en: `${kind.en} days taken`, plural: true };
  return { fr: `solde de ${kind.fr}`, en: `${kind.en} balance` };
}

/** Whose data the query read: the persona's own record, their team, or the company. */
function scope(sql: string, employeeId: number | null): 'own' | 'team' | 'all' {
  if (employeeId !== null && new RegExp(`\\b(employee_id|id)\\s*=\\s*${employeeId}\\b`).test(sql)) return 'own';
  if (/\bmanager_id\b/.test(sql)) return 'team';
  return 'all';
}

function period(sql: string, lang: Lang): string {
  const years = [...new Set(sql.match(/\b20\d\d\b/g) ?? [])].sort();
  if (!years.length) return '';
  const word = lang === 'fr' ? 'pour' : 'for';
  if (years.length === 1) return ` ${word} ${years[0]}`;
  return lang === 'fr' ? ` de ${years[0]} à ${years[years.length - 1]}` : ` from ${years[0]} to ${years[years.length - 1]}`;
}

function article(s: Subject, own: boolean): string {
  if (own) return s.plural ? 'vos ' : 'votre ';
  if (s.plural) return 'les ';
  if (/^[aeéèiouh]/i.test(s.fr)) return 'l’';
  return s.feminine ? 'la ' : 'le ';
}

/** "J'ai consulté vos données RH (votre solde de RTT pour 2026)." from the SQL of a data answer. */
export function dataSentence(sql: string, role: string, employeeId: number | null, lang: Lang): string {
  const subject = leaveSubject(sql) ?? TABLES.find(([re]) => re.test(sql))?.[1] ?? null;
  // An employee only ever reads their own record (row-level security), whatever the query says.
  const whose = role === 'employee' ? 'own' : scope(sql, employeeId);
  const when = period(sql, lang);
  if (lang === 'en') {
    const intro = whose === 'own' ? 'I looked up your HR data' : 'I looked up the HR data';
    if (!subject) return `${intro}${when ? ` (${when.trim()})` : ''}.`;
    const owner = whose === 'own' ? 'your ' : whose === 'team' ? 'your team’s ' : 'the ';
    return `${intro} (${owner}${subject.en}${when}).`;
  }
  const intro = whose === 'own' ? 'J’ai consulté vos données RH' : 'J’ai consulté les données RH';
  if (!subject) return `${intro}${when ? ` (${when.trim()})` : ''}.`;
  const team = whose === 'team' ? ' de votre équipe' : '';
  return `${intro} (${article(subject, whose === 'own')}${subject.fr}${team}${when}).`;
}

/** The plain explanation of one answer: sentences for a normal user, or none (refusal, clarification, not found). */
export function explanation(a: ChatAnswer, role: string, employeeId: number | null, lang: Lang, silent: boolean): string[] {
  if (silent) return [];
  if (a.sql) return [dataSentence(a.sql, role, employeeId, lang)];
  const prefix = lang === 'fr' ? 'Source : ' : 'Source: ';
  return documentTitles(a).map((title) => `${prefix}${title}`);
}
