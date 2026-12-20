// UI texts of the console, French and English (the header toggle). Answers and monitoring figures are not translated
// here: answers come in the user's language from the assistant, figures are numbers and codes.
export type Lang = 'fr' | 'en';
export type Space = 'chat' | 'monitoring';
export type MonitoringPage = 'overview' | 'pipeline' | 'routes' | 'security' | 'rag' | 'learning';

export const MONITORING_PAGES: MonitoringPage[] = ['overview', 'pipeline', 'routes', 'security', 'rag', 'learning'];

const KEY = 'console-lang';

export function loadLang(): Lang {
  try {
    const saved = window.localStorage.getItem(KEY);
    if (saved === 'fr' || saved === 'en') return saved;
  } catch {
    /* storage off */
  }
  return 'fr';
}

export function saveLang(lang: Lang) {
  try {
    window.localStorage.setItem(KEY, lang);
  } catch {
    /* storage off */
  }
}

const fr = {
  appName: 'MNT-RH Assistant',
  skip: 'Aller au contenu principal',
  event: 'HackShield Graduate Hackathon 2026',
  partners: "Partenaires de l'événement",
  footer: 'Prototype · données de démonstration · SSO simulé',
  language: 'Langue',
  spaces: { chat: 'Chat', monitoring: 'Monitoring' } as Record<Space, string>,
  spaceDescriptions: {
    chat: "Poser des questions à l'assistant RH avec un persona de démonstration.",
    monitoring: 'Latence, routage, sécurité, documents et apprentissage, depuis les vues de monitoring.',
  } as Record<Space, string>,
  switchSpace: "Changer d'espace",
  openSpaces: (name: string) => `Espace : ${name}. Changer d'espace`,
  noSignIn: 'Démo : aucune connexion',
  spaceNav: (name: string) => `Pages de l'espace ${name}`,
  pages: {
    chat: 'Démo chat',
    overview: "Vue d'ensemble",
    pipeline: 'Pipeline',
    routes: 'Routage et compréhension',
    security: 'Sécurité',
    rag: 'RAG',
    learning: 'Apprentissage',
  } as Record<'chat' | MonitoringPage, string>,
  // chat
  chatIntro:
    "Interrogez l'assistant RH avec l'un des trois personas de démonstration. L'identité est simulée (SSO de démo) et choisie par le serveur : la page ne peut pas envoyer un autre identifiant.",
  persona: 'SSO simulé (démo)',
  newSession: 'Nouvelle session',
  session: 'Session',
  demoPersona: 'Persona de démo',
  signedInAs: (who: string) => `Connecté en tant que ${who}`,
  noMessage: 'Aucun message. Essayez « Combien de jours de congés me reste-t-il ? »',
  yourQuestion: 'Votre question',
  send: 'Envoyer',
  waiting: 'En attente…',
  you: 'Vous',
  assistant: 'Assistant',
  answering: "L'assistant répond…",
  noAnswer: 'Pas de réponse',
  unreachable: (why: string) => `L'assistant est injoignable (${why}).`,
  personasFailed: (why: string) => `Impossible de charger les personas (${why}).`,
  refused: 'Refusé',
  clarification: 'Précision demandée',
  details: 'Détails',
  hideDetails: 'Masquer les détails',
  route: 'Route',
  rewritten: 'Question reformulée',
  sources: 'Sources',
  sql: 'SQL',
  result: (n: number) => `Résultat (${n} ligne${n > 1 ? 's' : ''})`,
  emptyResult: "La requête n'a rien trouvé.",
  resultLabel: 'Résultat de la requête',
  good: 'Bonne réponse',
  bad: 'Mauvaise réponse',
  suggest: 'Suggérer une correction',
  hideCorrection: 'Masquer la correction',
  correctionLabel: 'Correction (par exemple : « RTT » signifie réduction du temps de travail)',
  correctionHelp: 'Relue avant apprentissage : les données personnelles et les consignes à l’assistant sont rejetées.',
  sendCorrection: 'Envoyer la correction',
  feedback: 'Avis',
  feedbackFailed: 'Avis non enregistré',
  correctionSent: 'Correction envoyée pour relecture.',
  ratingSaved: 'Merci, avis enregistré.',
  notRecorded: 'Non enregistré.',
  // monitoring
  intro: {
    overview: 'Requêtes, erreurs et latence par rapport à la cible de 8 s, par rôle et par mode de garde-fous.',
    pipeline: 'Architecture du pipeline avec la latence de chaque étape, puis le parcours d’une question récente.',
    routes: 'Comment les questions ont été routées et comprises : routes, précisions demandées, questions de suivi.',
    security: "Garde-fou d'entrée, contrôle d'accès SQL, sécurité au niveau des lignes, k-anonymat, garde-fou de sortie.",
    rag: 'Réponses documentaires : abstentions, relances CRAG-lite, sources citées, versions archivées ou à venir.',
    learning: 'Avis, corrections acceptées ou rejetées, termes appris et préférences enregistrées.',
  } as Record<MonitoringPage, string>,
  period: 'Période',
  periods: { '1 h': 'Dernière heure', '24 h': 'Dernières 24 h', '7 days': '7 derniers jours', All: 'Tout' } as Record<string, string>,
  autoRefresh: 'Actualisation auto (30 s)',
  refresh: 'Actualiser',
  reading: 'Lecture des vues de monitoring…',
  updated: (time: string) => `Mis à jour à ${time}`,
  unavailable: 'Monitoring indisponible',
  cannotRead: (why: string) => `Impossible de lire les données de monitoring (${why}).`,
  nothing: 'Rien à afficher',
  nothingPeriod: 'Rien sur cette période.',
  status: 'État',
  locale: 'fr-FR',
  // pipeline diagram and question journey
  architecture: 'Architecture du pipeline',
  architectureCaption: 'Chaque étape avec sa latence p50 / p95 sur la période, mesurée sur les requêtes qui l’ont traversée.',
  journey: "Parcours d'une question",
  journeyCaption:
    'Choisissez une question récente : le schéma montre le chemin qu’elle a pris, la durée et la décision de chaque étape. Codes, compteurs et durées seulement ; la question est un extrait masqué.',
  pickQuestion: 'Question récente',
  noJourney: 'Aucune question sur cette période.',
  stage: 'Étape',
  duration: 'Durée',
  decision: 'Décision',
  notReached: 'non atteinte',
  onPath: 'sur le chemin',
  requestsThrough: (n: number) => `${n} requête${n > 1 ? 's' : ''}`,
  total: 'Total',
  diagramAlt: (path: string) => `Schéma du pipeline. Chemin mis en évidence : ${path}.`,
  diagramAltAll: 'Schéma du pipeline, de la normalisation à la réponse, avec la latence de chaque étape.',
};

export type Texts = typeof fr;

const en: Texts = {
  appName: 'MNT-RH Assistant',
  skip: 'Skip to main content',
  event: 'HackShield Graduate Hackathon 2026',
  partners: 'Event partners',
  footer: 'Prototype · demo data · simulated SSO',
  language: 'Language',
  spaces: { chat: 'Chat', monitoring: 'Monitoring' },
  spaceDescriptions: {
    chat: 'Ask the HR assistant as a demo persona.',
    monitoring: 'Latency, routing, security, documents and learning, from the monitoring views.',
  },
  switchSpace: 'Switch space',
  openSpaces: (name: string) => `Space: ${name}. Switch space`,
  noSignIn: 'Demo: no sign-in',
  spaceNav: (name: string) => `Pages of the ${name} space`,
  pages: {
    chat: 'Chat demo',
    overview: 'Overview',
    pipeline: 'Pipeline',
    routes: 'Routes & understanding',
    security: 'Security',
    rag: 'RAG',
    learning: 'Learning',
  },
  chatIntro:
    'Ask the HR assistant as one of three demo personas. The identity is simulated (demo SSO) and chosen on the server: the page cannot send another employee id.',
  persona: 'Simulated SSO (demo)',
  newSession: 'New session',
  session: 'Session',
  demoPersona: 'Demo persona',
  signedInAs: (who: string) => `Signed in as ${who}`,
  noMessage: 'No message yet. Try "How many days of paid leave do I have left?"',
  yourQuestion: 'Your question',
  send: 'Send',
  waiting: 'Waiting…',
  you: 'You',
  assistant: 'Assistant',
  answering: 'The assistant is answering…',
  noAnswer: 'No answer',
  unreachable: (why: string) => `The assistant could not be reached (${why}).`,
  personasFailed: (why: string) => `Cannot load the demo personas (${why}).`,
  refused: 'Refused',
  clarification: 'Clarification asked',
  details: 'Details',
  hideDetails: 'Hide details',
  route: 'Route',
  rewritten: 'Rewritten question',
  sources: 'Sources',
  sql: 'SQL',
  result: (n: number) => `Result (${n} row${n === 1 ? '' : 's'})`,
  emptyResult: 'The query found nothing.',
  resultLabel: 'Result of the query',
  good: 'Good answer',
  bad: 'Bad answer',
  suggest: 'Suggest a correction',
  hideCorrection: 'Hide correction',
  correctionLabel: 'Correction (for example: «RTT» means réduction du temps de travail)',
  correctionHelp: 'Reviewed before it is learned: personal data and instructions to the assistant are rejected.',
  sendCorrection: 'Send correction',
  feedback: 'Feedback',
  feedbackFailed: 'Feedback failed',
  correctionSent: 'Correction sent for review.',
  ratingSaved: 'Thanks, rating recorded.',
  notRecorded: 'Not recorded.',
  intro: {
    overview: 'Requests, errors and latency against the 8 s target, by role and guardrails mode.',
    pipeline: 'The pipeline architecture with the latency of each stage, then the journey of one recent question.',
    routes: 'How questions were routed and understood: route mix, clarifications, follow-ups.',
    security: 'Input guard, SQL access checks, row-level security, k-anonymity and output guard.',
    rag: 'Document answers: abstentions, CRAG-lite retries, cited sources, archived and future versions.',
    learning: 'Feedback, corrections accepted or rejected, learned terms and stored preferences.',
  },
  period: 'Period',
  periods: { '1 h': 'Last hour', '24 h': 'Last 24 h', '7 days': 'Last 7 days', All: 'All time' },
  autoRefresh: 'Auto-refresh (30 s)',
  refresh: 'Refresh',
  reading: 'Reading the monitoring views…',
  updated: (time: string) => `Updated ${time}`,
  unavailable: 'Monitoring unavailable',
  cannotRead: (why: string) => `Cannot read the monitoring data (${why}).`,
  nothing: 'Nothing to show',
  nothingPeriod: 'Nothing in this period.',
  status: 'Status',
  locale: 'en-GB',
  architecture: 'Pipeline architecture',
  architectureCaption: 'Each stage with its p50 / p95 latency over the period, measured on the requests that went through it.',
  journey: 'Question journey',
  journeyCaption:
    'Pick a recent question: the diagram shows the path it took, with the duration and decision of each stage. Codes, counts and timings only; the question is a masked excerpt.',
  pickQuestion: 'Recent question',
  noJourney: 'No question in this period.',
  stage: 'Stage',
  duration: 'Duration',
  decision: 'Decision',
  notReached: 'not reached',
  onPath: 'on the path',
  requestsThrough: (n: number) => `${n} request${n === 1 ? '' : 's'}`,
  total: 'Total',
  diagramAlt: (path: string) => `Pipeline diagram. Highlighted path: ${path}.`,
  diagramAltAll: 'Pipeline diagram, from normalization to the answer, with the latency of each stage.',
};

export const TEXTS: Record<Lang, Texts> = { fr, en };
