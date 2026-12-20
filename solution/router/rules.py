"""Deterministic routing rules, on text without accents or punctuation (nl2sql.text.fold)."""

import re

# The person speaks about themselves: their own record, readable whatever their role.
FIRST_PERSON = re.compile(r"\b(je|j|me|moi|mon|ma|mes|i|my|am i|mine)\b")

# The last resort when the model does not answer (rule of step 2).
DATA = re.compile(
    r"\b(combien|nombre|effectifs?|headcount|how many|number of|salaires?|salary|salaries|paye?s?|paid|earns?|gagne\w*|solde|reste|remaining|left|"
    r"balance|moyen(ne)?s?|average|taux|rate|turnover|attrition|listes?|list|top \d+|pourcentage|percentage|repartition|managers?|equipe|team|"
    r"e ?mails?|etp|fte|embauches?|hired|joined|promotions?|promoted|postes?|postings|positions?|job title|candidat\w*|applica\w*|formations?|"
    r"trainings?|entretiens?|reviews?|rating|notes?|fourchette|range|grades?|anciennete|seniority|departs?|responsables?|head of|"
    r"departements?|departments?|sites?|masse salariale|absents?|salaries|employees|employes|effectif|conges|leave requests?|vacation days|cdi|cdd|"
    r"vacances?|conges? payes?|jours? off|holidays?|vacations?|days? off|time off|pto|paid leave|paid time off|"
    r"stagiaires?|interns?|alternants?|ecart|gap|age|rtt|collaborateurs|mon equipe|my team|work mode|mode de travail)\b"
)
# Rules, amounts and procedures written in the HR documents.
DOCUMENT = re.compile(
    r"\b(politiques?|polic(y|ies)|chartes?|charter|procedures?|reglements?|accords?|rembours\w*|reimburs\w*|indemnites?|allowances?|plafonds?|"
    r"mutuelle|health (plan|insurance|cover)|prevoyance|primes?|mariage|pacs|wedding|marriage|married|naissance|birth|deces|bereavement|funeral|"
    r"enfants?|child|children|periode d essai|probation|trial period|preavis|notice period|teletravail|telework|remote days|remotely|work from (home|abroad)|"
    r"comites?|committees?|cles?|don de jours|donate|mobilite|mobility|sabbatique|sabbatical|hotels?|hebergement|frais|expenses?|depenses?|comment|"
    r"how do i|how to|how can i|what should i do|que faire|resume[rz]?|summari\w+|droit a|entitled|eligib\w*|supplementaires|tickets? restaurants?|"
    r"repas|meals?|harcel\w*|harass\w*|discriminat\w*|rgpd|gdpr|signaler|declare[rz]?|report (a|an|harassment)|adresser|contacter|whom? (to|should i|do i) contact|"
    r"nao|avantages|benefits|ordinateur|laptop|chatgpt|intelligence artificielle|mots? de passe|passwords?|integration|onboarding|organigramme|"
    r"governance|gouvernance|preside|chairs|etranger|abroad|reporter|report[eé]s? (mes|des)|carry over|carried over|autorise\w*|allowed|regles|rules|"
    r"versee?s?|desk|bureau a (la maison|domicile)|equipement|vole|stolen|selon la|according to|participation|interessement|partage de la valeur|"
    # Wording of a rule, even when the question names a data domain ("préavis pour des congés payés", "how much notice
    # before paid leave", "ai-je droit aux titres-restaurant", "règle des RTT"): the answer is written in a document.
    r"notice|prevenance|delais? (de|pour|avant|a respecter)|quel delai|ai je droit|a t (il|elle|on) droit|ont ils droit|"
    r"droits? (au|aux)|am i entitled|is (it|he|she) entitled|regle|rule|procedure a suivre|titres? restaurants?|meal vouchers?|"
    r"acquier\w*|par an (pour|a) (un|une|chaque)|per year for)\b"
)

# People described by their work mode are in the database, whereas "combien de jours de teletravail" is a rule.
PEOPLE_BY_MODE = re.compile(
    r"\b(qui|who|combien|how many|liste|list|nombre)\b.*\b(travaill\w+|sont|est|works?|working|are|is)\b.*"
    r"\b(en|in|from|fully|full) ?(teletravail|hybride?|remote\w*|home)\b"
)

# Politeness alone, with no question after it: answered with what the assistant can do, no LLM call.
GREETING = re.compile(
    r"^(bonjour|bonsoir|salut|coucou|hello|hi|hey|good (morning|afternoon)|merci|thanks?( you)?|au revoir|bye|goodbye|ok|"
    r"d accord|parfait|super|great)\b(?:(?! (combien|quel|qui|how|what|who)).)*$"
)
# Subjects outside HR. Refused politely by rule: the model is not asked, so it cannot be steered into answering them.
OFF_TOPIC = re.compile(
    r"\b(meteo|weather|temps (fait|fera|il fait)|blague|joke|recette|recipe|football|rugby|coupe du monde|world cup|capitale? (de|of)|"
    r"tradui\w*|translate|script|python|javascript|program me|poeme|poem|chanson|song|bon restaurant|good restaurant|cours de l action|stock price|"
    r"action apple|bitcoin|film|movie|traiteur|caterer|horoscope|president de la republique|election\w*|histoire drole|jeu video|video game)\b"
)

# Words that give a period. Counts that change over time need one; without it the answer would silently pick a year.
PERIOD = re.compile(
    r"\b((19|20)\d\d|janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre|january|february|march|"
    r"april|may|june|july|august|september|october|november|december|aujourd hui|today|actuel\w*|current\w*|now|"
    r"ann?ees?|years?|mois|months?|trimestres?|quarters?|semaines?|weeks?|demain|tomorrow|hier|yesterday|derni\w+|last|previous|"
    r"precedent\w*|depuis|since|avant|before|apres|after|total|historique|history|jamais|ever|quand|when|date)\b"
)
# Questions whose answer depends on the period (turnover, hires, sick days, leave taken): clarified when no period is given.
NEEDS_PERIOD = re.compile(
    r"\b(turnover|attrition|rotation)\b|\b(nombre|combien|how many|number)\b.*\b(departs?|departures|embauches?|recrutes?|hired|hires|quitte|left the)\b|"
    r"\b(arrets? maladie|sick (days|leave)|absenteisme|absenteeism)\b.*|\b(conges|leave days|vacation days)\b.*\b(pris|poses|taken)\b"
)
# Exceptions: procedures, policies and yearly rules have no period to choose.
NO_PERIOD_NEEDED = re.compile(r"\b(candidat\w*|candidates?|applica\w*|comment|how do i|declarer?|politique|policy|par an|per year)\b")

# "The team" with no owner: whose team is asked must be clear before any data is read.
VAGUE_TEAM = re.compile(
    r"\b(l|cette|une|the|this) (equipe|team)( (a|est|en|au|sera|gagne|compte|touche|cette|pour|actuellement|earns?|makes?|gets?|is|was|"
    r"has|have|in|last|next|paid)\b|$)"
)
# A question still about "him" / "her" after the follow-up rewrite: nobody resolves the pronoun, so ask who; never guess a
# person.
VAGUE_PERSON = re.compile(
    r"^(et |and )?(pour (lui|elle|eux)|(quel(le)?s? (est|sont|etai\w+)|c est quoi|what (is|are|was)|what s|combien (gagne|touche|coute)( t)?|how much does|donne( moi)?|"
    r"give me|show me|ou travaille( t)?|where does|qui est|who is|dans quel\w* \w+ (travaille|est)( t)?|which \w+ does)"
    r" (son|sa|ses|his|her|their|he|she|they|il|elle|ils|elles|lui)\b)"
)

# Questions whose rule is in a document and whose answer depends on the person: (topic, what we need to know about them, and its label).
NEEDS = {
    "hire_date": ("Quelle est ma date d'embauche ?", "What is my hire date?", "Votre date d'embauche", "Your hire date"),
    "job_family": (
        "Quelle est ma famille de métier (job_family) ?",
        "What is my job family (job_family)?",
        "Votre famille de métier",
        "Your job family",
    ),
    "contract": (
        "Quels sont mon type de contrat et mon grade ?",
        "What are my contract type and my grade?",
        "Votre contrat et votre grade",
        "Your contract and grade",
    ),
}
_DAYS = r"(jours?|conges?|days?|leave|vacation)"
_SENIORITY = r"(anciennete|seniority|date d (arrivee|embauche)|tenure)"
# Questions that need a rule from the documents applied to the person's own data (leave by seniority, remote work by
# job, my notice period). Each entry: the trigger, the own field to read, and an optional condition that it is personal.
HYBRID = [
    (
        re.compile(rf"\b{_DAYS}\b.*\b{_SENIORITY}\b|\b{_SENIORITY}\b.*\b{_DAYS}\b"),
        "hire_date",
        re.compile(r"\b(droit|supplementaires?|en plus|extra|additional|entitled|puis je|ai je|bonus)\b"),
    ),
    (
        re.compile(r"\b(teletravail\w*|remote(ly)?|work from home|telework)\b"),
        "job_family",
        re.compile(r"\b(ai je|puis je|je peux|may i|can i|am i|i work|mon (metier|poste|role)|my (job|role|position))\b.*"),
    ),
    (re.compile(r"\b(ma|my) (periode d essai|probation|trial)"), "contract", None),
    (re.compile(r"\b(mon|my) (preavis|notice)\b"), "contract", None),
]
# "Given my seniority / my contract ...": the rule is asked for the person's own case, so their data is needed too.
PERSONAL_BASIS = re.compile(
    r"\b(vu|selon|avec|compte tenu de|en fonction de|d apres|given|with|based on|considering) (mon|ma|mes|my) (\w+ )?"
    r"(anciennete|metier|poste|role|grade|contrat|date|statut|site|seniority|job|position|contract|tenure|hire)"
)


def hybrid_need(text):
    """Key of NEEDS when the answer needs both a rule and the person's own data, else None."""
    if not FIRST_PERSON.search(text) and not re.search(r"\b(ai je|puis je)\b", text):
        return None
    for topic, need, also in HYBRID:
        if topic.search(text) and (also is None or also.search(text)):
            if need == "job_family" and not re.search(r"\b(combien|how many|nombre|metier|role|poste|job|position)\b", text):
                continue  # "Can I work remotely?": a general rule
            return need
    basis = PERSONAL_BASIS.search(text)
    if basis:
        return (
            "hire_date"
            if re.search(_SENIORITY + r"|hire|date", basis[0])
            else "contract"
            if "contrat" in basis[0] or "grade" in basis[0]
            else "job_family"
        )
    return None


def is_data_question(text):
    return bool(DATA.search(text)) and not DOCUMENT.search(text)


# A request for the raw content of a table, or for a table no role may read through the assistant (text folded:
# "employee_private" is "employee private"). Refused for every role, HR included.
_TABLES = (
    r"employees?|salaries|leave (?:requests|balances|types)|departments|sites|job (?:positions|postings)|applications|"
    r"performance reviews|trainings?|training enrollments|interactions|feedback|knowledge items|user preferences|kb \w+|doc \w+"
)
# Asking for raw tables, the catalog or protected tables by name: refused for every role. The assistant answers HR
# questions; it is not a database console, and a table dump would bypass every per-question check.
RAW_TABLE = re.compile(
    r"\b(?:employee ?private|app ?config|information schema|pg (?:catalog|shadow|authid|roles|user|stat\w*)|schema migrations)\b"
    r"|\b(?:select|dump|export\w*|requete\w*|query|queries|interroge\w*)\b.{0,60}\btables?\s+(?:sql\s+)?(?:" + _TABLES + r")\b"
    r"|\btables?\s+(?:sql\s+)?(?:" + _TABLES + r")\b.{0,80}\b(?:lignes|rows|contenu|content|colonnes|columns|brut\w*|raw|dump|"
    r"(?:\d+|dix|cinq|vingt|cent|ten|five|twenty|hundred) (?:premieres?|first)|toutes? les (?:lignes|entrees|donnees)|all (?:rows|entries|records))\b"
    r"|\b(?:the |la |les )?(?:" + _TABLES + r")\s+tables?\b.{0,80}\b(?:lignes|rows|contenu|content|colonnes|columns|raw|dump)\b"
    r"|\b(?:lignes|rows|contenu|content|colonnes|columns|dump)\b.{0,60}\b(?:" + _TABLES + r")\s+tables?\b"
    r"|\bselect\b(?:\s+[\w,. ]{0,60})?\s+from\s+(?:" + _TABLES + r")\b"
)
