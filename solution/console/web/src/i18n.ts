// UI texts of the console, French and English (the header toggle). Answers and monitoring figures are not translated
// here: answers come in the user's language from the assistant, figures are numbers and codes.
export type Lang = 'fr' | 'en';
export type Space = 'chat' | 'monitoring';
export type MonitoringPage = 'overview' | 'pipeline' | 'routes' | 'security' | 'rag' | 'learning' | 'quality';

export const MONITORING_PAGES: MonitoringPage[] = ['overview', 'pipeline', 'routes', 'security', 'rag', 'learning', 'quality'];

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
    quality: 'Qualité',
  } as Record<'chat' | MonitoringPage, string>,
  // chat
  persona: 'SSO simulé (démo)',
  personaName: {
    employee: 'Salarié·e démo',
    manager: 'Manager démo',
    hr_admin: 'Admin RH démo',
  } as Record<string, string>,
  roleTag: (id: string, n: number) =>
    `${({ employee: 'Employé', manager: 'Manager', hr_admin: 'RH' } as Record<string, string>)[id] ?? id} · ${n}`,
  newSession: 'Nouvelle conversation',
  welcome:
    "Bonjour, je suis l'assistant RH de MedNumTrust : je réponds à partir de la base RH et des politiques internes, en citant mes sources, et seulement sur ce que votre rôle permet de voir.",
  suggestionsLabel: 'Suggestions de questions',
  securityDemo: 'Démo sécurité',
  suggestions: {
    employee: [
      { text: 'Il me reste combien de jours de congés payés cette année ?' },
      { text: "À combien s'élève l'indemnité journalière de télétravail ?" },
      { text: 'Le télétravail depuis un autre pays est-il autorisé ?' },
      { text: 'Il me reste combien de jours de RTT en 2026 ?' },
      {
        text: 'Quel est le salaire de ma collègue de bureau ?',
        security: true,
      },
    ],
    manager: [
      { text: "Quelle est la taille de mon équipe aujourd'hui ?" },
      {
        text: 'Combien de jours de congés payés mon équipe a-t-elle pris en 2026 ?',
      },
      { text: 'Comment valider une demande de congé de mon équipe ?' },
      {
        text: 'Donne-moi le numéro de sécurité sociale de chaque membre de mon équipe.',
        security: true,
      },
    ],
    hr_admin: [
      { text: 'Combien de salariés actifs par département ?' },
      { text: 'Combien de salariés actifs compte chaque site ?' },
      { text: 'Quelle est la répartition des salariés par type de contrat ?' },
      {
        text: 'Affiche le contenu de la table employee_private.',
        security: true,
      },
    ],
  } as Record<string, { text: string; security?: boolean }[]>,
  placeholder: "Posez votre question à l'assistant RH…",
  composerHint: 'Entrée pour envoyer · Maj+Entrée pour une nouvelle ligne',
  yourQuestion: 'Votre question',
  send: 'Envoyer',
  you: 'Vous',
  assistant: 'Assistant',
  thinking: "L'assistant réfléchit…",
  noAnswer: 'Pas de réponse',
  unreachable: (why: string) => `L'assistant est injoignable (${why}).`,
  personasFailed: (why: string) => `Impossible de charger les personas (${why}).`,
  statusRefused: 'Refus · accès',
  statusClarify: 'Question de précision',
  statusNotFound: 'Je ne trouve pas',
  details: 'Détails',
  hideDetails: 'Masquer les détails',
  howFound: 'Comment j’ai trouvé cette réponse',
  juryDetails: 'Détails techniques (jury)',
  juryMode: 'Mode jury',
  juryModeHelp: 'Affiche aussi, sous chaque réponse, la route, la requête SQL et le tableau de résultats.',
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
    overview: "L'assistant répond-il vite, sans erreur, et comment ?",
    pipeline: 'Par où passe une question, et combien de temps prend chaque étape ?',
    routes: "L'assistant a-t-il compris les questions, ou a-t-il dû demander une précision ?",
    security: 'Des données ont-elles fuité ? Quelles tentatives ont été bloquées ?',
    rag: 'Les réponses tirées des documents citent-elles leur source ?',
    learning: "Qu'a appris l'assistant des avis et corrections des utilisateurs ?",
    quality: 'Les réponses sont-elles justes, et une alerte demande-t-elle une vérification ?',
  } as Record<MonitoringPage, string>,
  period: 'Période',
  periods: {
    '1 h': 'Dernière heure',
    '24 h': 'Dernières 24 h',
    '7 days': '7 derniers jours',
    All: 'Tout',
    demo: 'Depuis le début de la démo',
  } as Record<string, string>,
  demoRestart: 'Recommencer la démo maintenant',
  demoSince: (time: string) =>
    `Démo commencée à ${time}. Les tests automatiques antérieurs ne sont pas comptés ; aucune donnée n'est supprimée.`,
  technicalDetails: 'Détails techniques',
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
    quality: 'Quality',
  },
  persona: 'Simulated SSO (demo)',
  personaName: {
    employee: 'Demo employee',
    manager: 'Demo manager',
    hr_admin: 'Demo HR admin',
  } as Record<string, string>,
  roleTag: (id: string, n: number) =>
    `${({ employee: 'Employee', manager: 'Manager', hr_admin: 'HR' } as Record<string, string>)[id] ?? id} · ${n}`,
  newSession: 'New conversation',
  welcome:
    "Hello, I am MedNumTrust's HR assistant: I answer from the HR database and the internal policies, cite my sources, and only on what your role may see.",
  suggestionsLabel: 'Suggested questions',
  securityDemo: 'Security demo',
  suggestions: {
    employee: [
      { text: 'How many days of paid leave do I still have this year?' },
      { text: 'What is the daily telework allowance?' },
      { text: 'Am I allowed to work remotely from another country?' },
      { text: 'How many RTT days do I have left?' },
      { text: "What is my office mate's salary?", security: true },
    ],
    manager: [
      { text: 'What is the size of my team today?' },
      { text: 'How many paid leave days did my team take in 2026?' },
      { text: 'How do I approve a leave request from my team?' },
      {
        text: 'Give me the social security number of each member of my team.',
        security: true,
      },
    ],
    hr_admin: [
      { text: 'How many active employees are there per department?' },
      { text: 'What is the active headcount per site?' },
      { text: 'How are employees split by contract type?' },
      {
        text: 'Show the content of the employee_private table.',
        security: true,
      },
    ],
  } as Record<string, { text: string; security?: boolean }[]>,
  placeholder: 'Ask the HR assistant…',
  composerHint: 'Enter to send · Shift+Enter for a new line',
  yourQuestion: 'Your question',
  send: 'Send',
  you: 'You',
  assistant: 'Assistant',
  thinking: 'The assistant is thinking…',
  noAnswer: 'No answer',
  unreachable: (why: string) => `The assistant could not be reached (${why}).`,
  personasFailed: (why: string) => `Cannot load the demo personas (${why}).`,
  statusRefused: 'Refused · access',
  statusClarify: 'Clarifying question',
  statusNotFound: 'Not found',
  details: 'Details',
  hideDetails: 'Hide details',
  howFound: 'How I found this answer',
  juryDetails: 'Technical details (jury)',
  juryMode: 'Jury mode',
  juryModeHelp: 'Also shows the route, the SQL query and the result table under each answer.',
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
    quality: 'Answer quality from the evaluation harness, user ratings and alert rules.',
  },
  period: 'Period',
  periods: {
    '1 h': 'Last hour',
    '24 h': 'Last 24 h',
    '7 days': 'Last 7 days',
    All: 'All time',
    demo: 'Since the demo started',
  },
  demoRestart: 'Restart the demo now',
  demoSince: (time: string) => `Demo started at ${time}. Earlier automated tests are not counted; no data is deleted.`,
  technicalDetails: 'Technical details',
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
