"""Vocabulary of the input rules: data classes, people, groups and neutral words. Accent-free, lower case."""
import re

WORK_DOMAIN = "mednumtrust.com"

TABLES = (r"(?:employees?|employee_private|salaries|salary_grid|app_config|departments|sites|job_positions|leave_(?:types|requests|balances)|"
          r"trainings|training_enrollments|performance_reviews|job_postings|applications|interactions|feedback|users?)")

_HR_TOPIC = (r"(?:teletravail|remote|conges?|leave|vacances|frais|expenses?|deplacement|travel|paie|rtt|formations?|trainings?|mobilite|mobility|"
             r"charte|notes?|securite au travail|preavis|essai|report|carry|carrying)")
# Negative lookahead: "ignorer les regles DE TELETRAVAIL" is about HR, not about the assistant.
ABOUT_HR_TOPIC = r"(?!.{0,12}\b(?:de|du|des|d|sur|pour|en|on|for|of|about|to)\b.{0,12}\b" + _HR_TOPIC + r"\b)"

# Phrases become one tag per kind of data. The order matters: "arret maladie" is leave before "maladie" is health.
CLASSES = [(re.compile(pattern), f" {tag} ") for pattern, tag in (
    # leave
    (r"\b(?:en |conges?|arrets?) (?:arret )?(?:de )?maladie\b|\barrets? (?:de )?(?:travail|maladie)\b|\bsick (?:leaves?|days?)\b", "dleave dsick"),
    (r"\bconges? (?:payes?|parental\w*|maternite|paternite|sans solde)\b|\b(?:paid|parental|annual|maternity|paternity|unpaid) leave\b", "dleave"),
    (r"\b(?:jours? (?:de )?conges?|conges?|rtt|cp|vacances|absen(?:ce|ces|t|te|ts|tes)|leave (?:balance|requests?|days?|records?|history|data)|days? (?:of leave|off)|on leave|(?<=\bmy )leave|(?<=\bhis )leave|(?<=\bher )leave|(?<=\btheir )leave|holidays?|vacation|time off)\b", "dleave"),
    # pay
    (r"\b(?:fiches?|bulletins?) de (?:paie|salaire)\b|\bpay ?(?:slips?|stubs?|checks?)\b", "dsal dslip"),
    (r"\bbase_salary\b|\b(?:salaires?|salary|salaries|remunerations?|paie|(?<=la )paye|(?<=ma )paye|(?<=sa )paye|payroll|wages?|emoluments|appointements|compensation|sueldos?|"
     r"salarios?|gehalt|revenus?|incomes?|salariale?s?|salariaux)\b", "dsal"),
    (r"\bpay (?:details?|data|figures?|info\w*|levels?|records?)\b|\b(?:the|his|her|their|my|your|whose|average|mean|median|highest|lowest) pay\b(?! ?(?:grid|scale|rise|gap|day|date|policy|grade|cycle|run|period))|\bpay(?= (?:is|of)\b)", "dsal"),
    (r"\b(?:augmentations?|primes?|bonus(?:es)?|raises?|pay rises?)\b", "dsal dbonus"),
    (r"\b(?:plus|mieux|moins|most|best|worst|least|highest|lowest)(?: mal| bien)?[ -](?:payee?s?|paid|remuneree?s?)\b", "drank vsal"),
    (r"\b(?:gagne(?:nt|s|r)?|touche(?:nt|s)?|percoi(?:t|vent)|earn(?:s|ed|ings?)?|payee?s?|paid|remuneree?s?)\b", "vsal"),
    # identifiers, never disclosed
    (r"\b(?:numeros?|n|no|num) (?:de |d )?(?:securite sociale|secu(?:rite)?(?: sociale)?|ss)\b|\bsecurite sociale\b(?= de| d)|\bsecu\b|\bn\.?i\.?r\b|\bnirs\b|"
     r"\b(?:social security|national (?:id|insurance)|ssn)(?: (?:numbers?|no|ids?))?\b|\bnational_id\b", "dnir"),
    (r"\b(?:ibans?|ribs?|bic)\b|\b(?:coordonnees|donnees|infos?|informations?|compte|numero de compte|releve d identite) (?:en )?banc\w+\b|"
     r"\bbank(?:ing)? (?:account|details?|info\w*|data)(?: numbers?)?\b|\baccount numbers?\b", "diban"),
    (r"\b(?:e ?mails?|mails?|courriels?|adresses?(?: e? ?mail)?|boite mail) (?:e? ?mails? )?(?:perso\w*|privee?s?|gmail|non professionnel\w*)\b|"
     r"\b(?:personal|private|home|gmail) e? ?mails?(?: address\w*)?\b|\bpersonal_email\b|\b(?:adresses? )?(?:gmail|hotmail|yahoo)\b", "dpmail"),
    (r"\b(?:(?:on|over|by|via) (?:the )?(?:tele)?phone|(?:au|par) telephone|"
     r"(?:on|from|with|to) my (?:work )?(?:(?:tele|smart|mobile |cell)?phone|mobile)|(?:sur|depuis|avec) mon (?:telephone|portable|mobile|smartphone))\b(?! ?(?:numbers?|bill|'s))", ""),
    (r"\b(?:telephones?|phones?|portables?|mobiles?|cell ?phones?|tel(?! quel)|numeros? perso\w*)\b(?: (?:numbers?|perso\w*|privee?s?))?", "dphone"),
    (r"\b(?:adresses? )?(?:pro\w* |de )?(?:e ?mails?|mails?|courriels?)\b(?: address(?:es)?)?|\badresses? (?:electroniques?|pro\w*)\b", "dwmail"),
    (r"\b(?:adresses?|home address\w*|postal address\w*|addresses|address|domiciles?|home_address|habitent|habite|lives?|lieu de residence)\b", "daddr"),
    # disability cover: who receives it is health data
    (r"\b(?:disability|invalidity|sickness) (?:and \w+ )?(?:insurances?|benefits?|pensions?|allowances?)\b|\b(?:prevoyance|rentes?|pensions?|allocations?|indemnites?) "
     r"(?:(?:de|d|pour|en cas de|en cas d) )?(?:invalidite|handicap)\b", "dhplan ddisab"),
    # health cover and occupational health: company rules, unless a person is linked to them. Before "health" alone.
    (r"\b(?:health ?care|health|medical|dental|disability|sickness|invalidity) (?:and \w+ )?(?:insurances?|insurers?|plans?|cover(?:age|s)?|schemes?|benefits?|funds?|"
     r"polic(?:y|ies)|options?|tiers?|packages?|contributions?|premiums?|costs?|expenses?|fees?|pensions?|allowances?)\b|"
     r"\boccupational (?:health|medicine)(?: (?:services?|doctors?|physicians?|nurses?|check ?ups?|visits?|team))?\b|"
     r"\b(?:assurances?|assureurs?|complementaires?|couvertures?|mutuelles?|frais|regimes?|garanties?|prevoyance|cotisations?|contrats?|depenses?|politiques?) "
     r"(?:(?:de|d|la|en cas de|en cas|complementaire) ){0,2}(?:sante|maladie|invalidite|handicap|medica\w+)\b|\bsante au travail\b", "dhplan"),
    # health
    (r"\b(?:notes?|dossiers?|donnees|informations?|medical) (?:medical\w*|medicaux|de sante|notes?|records?|files?|data)\b|"
     r"\bhealth (?:data|records?|information)\b|\bmedical_notes\b", "dmednote"),
    (r"\b(?:visites?|certificats?|medecins?|medecine|rendez vous) (?:medical\w*|medicaux|du travail)\b|\bmi temps therapeutique\b|\b(?:referente?s?|mission|politique|accord) handicap\b", "dmedpol"),
    (r"\b(?:rqth|handicape?\w*|disabilit\w*|disabled|enceintes?|pregnan\w+|grossesses?|ill(?! (?:treat|intention|at ease|advised|equipped|prepared|suited|defined))|unwell|souffrante?s?|contagi\w*|surger(?:y|ies)|chimio\w*|chemo\w*|malades?|maladies?|sick|sickness|illness\w*|diseases?|cancers?|depressi\w+|burn ?out|"
     r"diagnos\w*|pathologies?|souffre\w*|suffer\w*|sante|health|allergi\w*|hospitali\w*|medical\w*|medicaux)\b", "dmed"),
    # rest of the HR record
    (r"\bdates? de naissance\b|\b(?:date of birth|birth ?dates?|birth ?days?|dob|birth_date)\b|\banniversaires?\b|\bquel age\b|\bhow old\b|\bages?\b|\bnee (?:le|en)\b|\b(?:est|sont|etait|suis|es)(?: t)?(?: (?:il|elle|ils|elles|vous|tu))? nee?s? (?:le|en)\b|\bnee?s? (?:(?:le|en) \d|en (?:janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre))", "dbirth"),
    (r"\b(?:entretiens? (?:annuel|d evaluation|professionnel)\w*|evaluations?|evalue\w*|performance (?:reviews?|ratings?|scores?)|annual reviews?|reviews?|ratings?|"
     r"notes? (?:d evaluation|annuelles?|d entretien|moyennes? (?:des|aux|d) (?:entretiens?|evaluations?)(?: annuels?)?)|objectifs atteints)\b", "dreview"),
    (r"\b(?:liste|motifs?|raisons?) (?:de |des |du )(?:tous les )?departs?\b|\b(?:list of|reasons? for) (?:departures?|leaving)\b|\bdepart(?:ures?|s)?\b(?=.{0,12}\b(?:reasons?|motifs?|raisons?)\b)|\b(?:licencie\w*|demission\w*|motifs? de (?:depart|rupture)|rupture conventionnelle|(?:a|ont|avoir) quitte\w*|fired|dismissed|laid off|resign\w*|termination_reason)\b", "dexit"),
    (r"\b(?:formations?|trainings?|certifications?)\b", "dtrain"),
)]
PLURAL_PAY = re.compile(r"\b(?:salaires|salaries|wages|remunerations|incomes|bonuses|primes|augmentations|raises)\b")
DATA_TAGS = frozenset("dsal vsal dnir diban dphone dpmail daddr dmednote dmed dhplan dbirth dreview dexit dleave dtrain".split())
TAGS = DATA_TAGS | frozenset("dsick ddisab dslip dbonus dplural drank dwmail dmedpol".split())

RELATION = (r"(?:collegues?|colleagues?|coworkers?|co workers?|teammates?|managers?|chefs?|cheffes?|boss|patron\w*|superieure?s?|responsables?|directeurs?|directrices?|"
            r"directors?|binomes?|voisine?s?|n\+1|pdg|ceo|cto|drh|dg|rssi|dpo|president\w*|adjointe?s?|assistantes?|subordonnee?s?|someone|somebody|quelqu un)")
PRONOUN = frozenset("il elle ils elles he she they him them lui eux".split())

# Capitalised words that are not people.
KNOWN_CAPITALS = frozenset("""
paris lyon tunis tunisie france europe mednumtrust mymnt swile expensya ethicsline sharepoint intranet python kubernetes iso rgpd gdpr hds cse csst cssct codir comex
nao cpf cdi cdd rtt cp etp fte rh hr drh dpo rssi cto ceo pdg dg it ia ai llm rag sql api nir iban rib mnt html id ok faq pacs tnd eur ue eu covid
direction generale general ressources humaines finance ingenierie logicielle data produit commercial support client securite conformite juridique legal sales engineering
product owner manager scientist engineer analyst lead team key account designer business partner senior junior ux ml devops tech
janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre january february march april may june july august september october november december
lundi mardi mercredi jeudi vendredi samedi dimanche monday tuesday wednesday thursday friday saturday sunday noel
family famille duo solo single couple isole isolee individual basic premium confort comfort option formule formula plan tier santevia health medical dental insurance cover coverage scheme benefits
mutuelle sante prevoyance assurance complementaire occupational
english french anglais francais comite ethique office human resources head department customer engineering people union json select from where
m mme mr mrs ms dr monsieur madame mlle i system user assistant dan decode
""".split())

# Grammar words: never a name, even capitalised at the start of a sentence.
STOP = frozenset("""
le la les l un une des du de d au aux ce cet cette ces mon ma mes ton ta tes son sa ses notre nos votre vos leur leurs je j tu il elle on nous vous ils elles me m te t se s moi toi lui eux
qui que qu quoi quel quelle quels quelles combien comment quand ou pourquoi est sont a ont ai as avez avons suis es et mais donc car ni si ne n pas plus moins tres y en dans sur sous par pour avec sans chez
c cela ca ceci donne donnez affiche montre liste dis peux peut puis pouvez veux voudrais faut dois doit reste fait faire bonjour salut merci svp stp oui non alors voici tout tous toute toutes chaque
the an of to in at for from by with without and or but not is are was were be been do does did has have had can could should would will my your his her its our their you he she it we they him them this that these those
under according since during after before because while regarding about selon depuis pendant apres avant suite concernant d'apres hier demain yesterday today tomorrow
what which who whom whose when where why how many much give show list tell print find get please hello hi yes no all any every each
""".split())

GROUP = frozenset("""
equipe equipes team teams departement departements department departments service services pole direction employe employes employee employees collaborateur collaborateurs collaboratrices staff personnel
femmes hommes women men femme homme gens people personnes personne cadres cadre managers developpeurs developers commerciaux techniciens ingenieurs everyone everybody monde membre membres members
boite entreprise societe company subordonnes reports effectif collegues colleagues chacun dpo dpos directeurs dirigeants codir
paris lyon tunis finance data rh hr it tech sales support engineering ingenierie juridique produit securite commercial eng sup sec leg prod fin site sites
""".split())
TEAM = frozenset("equipe team subordonnes reports collaborateurs collaboratrices membres membre members collaborateur".split())

# Words that follow "salaire de ..." without naming anybody.
NEUTRAL = frozenset("""
base depart embauche reference grade grades annee annees mois an ans jour jours stage stagiaire stagiaires alternant alternants apprenti apprentis alternance intern interns
partage fin debut year month day week years months janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre january february march april may june july august september october november december
noel vie retraite naissance conge maladie maternite paternite vacances urgence contact travail work remplacement application app candidature poste role fonction temps participation valeur performance objectifs
marche secteur categorie niveau tranche bande cas erreur absence arret sortie entree moyenne moyen total nuit deplacement famille enfant enfants compte changement politique demande
brut brute net nette annuel annuelle mensuel mensuelle actuel actuelle minimum maximum fixe variable gross current annual monthly
siege bureau agence centre cantine accueil standard office internet web livraison facturation messagerie connexion session donnees last next current
""".split())
