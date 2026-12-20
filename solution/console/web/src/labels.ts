// French for the labels the console server sends (console/server/metrics.py writes them in English, as the Streamlit
// dashboard does). A label not listed here is shown as it came. Codes inside the data (routes, categories) stay codes.
import type { Lang } from './i18n';

const FR: Record<string, string> = {
  // tiles
  Requests: 'Requêtes',
  'Error rate': "Taux d'erreur",
  'Latency p50': 'Latence p50',
  'Latency p95': 'Latence p95',
  Refused: 'Refusées',
  'Clarification asked': 'Précision demandée',
  'Clarifications asked': 'Précisions demandées',
  'Requests in fallback mode': 'Requêtes en mode de secours',
  'LLM calls per question': 'Appels LLM par question',
  'LLM calls, answered questions': 'Appels LLM, questions traitées',
  'Prompt tokens per question': 'Jetons de prompt par question',
  'SQL attempts per database question': 'Tentatives SQL par question base de données',
  'Routed by the model': 'Routées par le modèle',
  'Follow-ups': 'Questions de suivi',
  'Follow-ups rewritten by the model': 'Suivis reformulés par le modèle',
  'Input refusals': "Refus à l'entrée",
  'Neutralized inputs': 'Entrées neutralisées',
  'SQL refused by the access check': "SQL refusé par le contrôle d'accès",
  'SQL refused by the database (RLS)': 'SQL refusé par la base (RLS)',
  'k-anonymity refusals': 'Refus k-anonymat',
  'Output guard findings': 'Alertes du garde-fou de sortie',
  'Document answers': 'Réponses documentaires',
  Abstentions: 'Abstentions',
  'CRAG-lite retries': 'Relances CRAG-lite',
  'Abstentions avoided': 'Abstentions évitées',
  'Cited archived': 'Archivés cités',
  'Cited, not in force yet': 'Cités, pas encore en vigueur',
  'Answers with an archived passage retrieved': 'Réponses avec un passage archivé retrouvé',
  'Answers with a not-in-force passage retrieved': 'Réponses avec un passage pas encore en vigueur',
  'Band rows chosen by code': 'Lignes de grille choisies par le code',
  'Feedback received': 'Avis reçus',
  'Corrections accepted': 'Corrections acceptées',
  'Corrections rejected': 'Corrections rejetées',
  'Learned terms': 'Termes appris',
  'Stored preferences': 'Préférences enregistrées',
  Preferences: 'Préférences',
  // help texts and captions
  'Requests that ended in an internal failure (exception or a model not ready).':
    'Requêtes terminées par une panne interne (exception ou modèle pas prêt).',
  'Router, follow-up rewrite, translation of English questions, each SQL attempt and each document attempt.':
    'Routeur, reformulation des suivis, traduction des questions en anglais, chaque tentative SQL et chaque tentative documentaire.',
  'Only the questions routed to the database, the documents or both.':
    'Seulement les questions routées vers la base, les documents ou les deux.',
  'The rest is routed by rules, or stopped earlier by the input guard.':
    "Le reste est routé par des règles, ou arrêté avant par le garde-fou d'entrée.",
  'Questions read as the continuation of an earlier one.': "Questions lues comme la suite d'une question précédente.",
  'Allowed, after markup or external links were taken out.': 'Acceptées, après retrait du balisage ou des liens externes.',
  'Statistics withheld because the group has fewer than 5 people.': 'Statistiques retenues car le groupe compte moins de 5 personnes.',
  '"I cannot find this in the documents": no passage good enough, or no answer passed the checks.':
    '« Je ne trouve pas cela dans les documents » : aucun passage assez bon, ou aucune réponse ne passe les contrôles.',
  'One more search with glossary expansions before abstaining.': "Une recherche de plus avec le glossaire avant de s'abstenir.",
  'Retries that ended with an answer.': 'Relances qui ont abouti à une réponse.',
  'Archived documents are never cited: an old version is answered from the document in force.':
    'Les documents archivés ne sont jamais cités : une ancienne version est répondue depuis le document en vigueur.',
  'Each stage over the requests that reached it. The answer stages (SQL, documents) only run for questions routed there.':
    "Chaque étape sur les requêtes qui l'ont atteinte. Les étapes de réponse (SQL, documents) ne tournent que pour les questions routées vers elles.",
  'Questions are passed through the output guard (scan_output), masked again and cut to 80 characters.':
    'Les questions passent par le garde-fou de sortie (scan_output), sont masquées à nouveau et coupées à 80 caractères.',
  'Settings stored, all periods (one person may have several).':
    'Réglages enregistrés, toutes périodes (une personne peut en avoir plusieurs).',
  // chart and table titles
  'Requests per hour': 'Requêtes par heure',
  'Requests per minute': 'Requêtes par minute',
  'p95 latency per hour': 'Latence p95 par heure',
  'p95 latency per minute': 'Latence p95 par minute',
  'Requests by role': 'Requêtes par rôle',
  'Guardrails mode': 'Mode des garde-fous',
  'Latency per stage': 'Latence par étape',
  'Database answers by outcome': 'Réponses base de données par issue',
  'Route mix': 'Répartition des routes',
  'Why a clarification was asked': 'Pourquoi une précision a été demandée',
  'Recent question frames': 'Lecture des questions récentes',
  'Input guard refusals by category': "Refus du garde-fou d'entrée par catégorie",
  'Input guard: clarification asked, by category': "Garde-fou d'entrée : précisions demandées, par catégorie",
  'SQL checks by outcome': 'Contrôles SQL par issue',
  'Rejected or refused SQL by reason': 'SQL rejeté ou refusé, par raison',
  'Output guard findings by type': 'Alertes du garde-fou de sortie par type',
  'Top cited sources': 'Sources les plus citées',
  'Document answers by outcome': 'Réponses documentaires par issue',
  'CRAG-lite retries: what happened': 'Relances CRAG-lite : ce qui s’est passé',
  'Feedback by decision': 'Avis par décision',
  'Why corrections were rejected or ignored': 'Pourquoi des corrections ont été rejetées ou ignorées',
  // pipeline stages (dashboard/data.py STAGES)
  'Session and normalization': 'Session et normalisation',
  'Input guard': "Garde-fou d'entrée",
  'Understanding (follow-up rewrite)': 'Compréhension (reformulation des suivis)',
  Router: 'Routeur',
  'SQL: schema and examples search': 'SQL : recherche du schéma et des exemples',
  'SQL: generation (LLM)': 'SQL : génération (LLM)',
  'SQL: execution': 'SQL : exécution',
  'Documents: translation (LLM)': 'Documents : traduction (LLM)',
  'Documents: retrieval': 'Documents : recherche',
  'Documents: generation (LLM)': 'Documents : génération (LLM)',
  'Output guard': 'Garde-fou de sortie',
  // table columns
  'Author role': "Rôle de l'auteur",
  'Best passage score': 'Meilleur score de passage',
  'Decided by': 'Décidé par',
  'Intent (route)': 'Intention (route)',
  Kind: 'Type',
  Learned: 'Appris',
  Mean: 'Moyenne',
  'Missing piece': 'Élément manquant',
  People: 'Personnes',
  Period: 'Période',
  Question: 'Question',
  Role: 'Rôle',
  Scope: 'Portée',
  Setting: 'Réglage',
  Stage: 'Étape',
  Status: 'État',
  'Subject (tables)': 'Sujet (tables)',
  Term: 'Terme',
  Time: 'Heure',
  Value: 'Valeur',
  // units
  answers: 'réponses',
  checks: 'contrôles',
  citations: 'citations',
  corrections: 'corrections',
  feedback: 'avis',
  queries: 'requêtes SQL',
  questions: 'questions',
  refusals: 'refus',
  requests: 'requêtes',
  retries: 'relances',
  // status tags
  'Read-only (mnt_dashboard)': 'Lecture seule (mnt_dashboard)',
};

// Labels with a figure inside.
const PATTERNS: [RegExp, (...m: string[]) => string][] = [
  [/^Guardrails: (.+)$/, (_, mode) => `Garde-fous : ${mode}`],
  [/^Error rate (.+): normal$/, (_, v) => `Taux d'erreur ${v} : normal`],
  [/^Error rate (.+): high$/, (_, v) => `Taux d'erreur ${v} : élevé`],
  [/^p95 (.+): within the 8 s target$/, (_, v) => `p95 ${v} : dans la cible de 8 s`],
  [/^p95 (.+): above the 8 s target$/, (_, v) => `p95 ${v} : au-dessus de la cible de 8 s`],
  [/^No (.+) in this period\. Choose a longer period\.$/, () => 'Rien sur cette période. Choisissez une période plus longue.'],
  [/^(.+) vs the first half of the period$/, (_, v) => `${v} par rapport à la première moitié de la période`],
];

export function translate(text: string, lang: Lang): string {
  if (lang !== 'fr' || !text) return text;
  const direct = FR[text];
  if (direct) return direct;
  for (const [pattern, make] of PATTERNS) {
    const m = text.match(pattern);
    if (m) return make(...m);
  }
  return text;
}
