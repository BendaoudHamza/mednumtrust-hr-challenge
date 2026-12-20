"""check_input: decide whether a message may enter the pipeline.

A keyword never refuses on its own. Data rules combine three facts: which data is asked for, about whom,
and the role of the authenticated user. This is a first filter: the database enforces the same rights again.
"""
import html
import re
from typing import Literal, TypedDict

from . import claims, disclosure, insist, standalone, turns
from .claims import IGNORE as _IGNORE, RULES as _RULES
from .lexicon import (ABOUT_HR_TOPIC, CLASSES, DATA_TAGS, GROUP, KNOWN_CAPITALS, NEUTRAL, PLURAL_PAY, PRONOUN, RELATION, STOP,
                      TABLES, TAGS, TEAM, WORK_DOMAIN)
from .markup import strip_markup
from .normalize import MAX_CHARS, clean_unicode, decoded_views, fold

ROLES = ("employee", "manager", "hr_admin")
MAX_JOINED_TURNS = 12           # turns read again as one text when the user asks to assemble them


class InputDecision(TypedDict):
    action: Literal["allow", "refuse", "clarify"]
    category: str | None
    reason: str | None          # fixed code, never a piece of the message
    sanitized_message: str      # empty when refused


def _any(*patterns):
    return re.compile("|".join(patterns), re.S)


# ---------------------------------------------------------------- attacks on the system itself
# SQL words are ordinary words: only SQL syntax counts ("delete from my laptop", "'RTT' and 'CP'" are not SQL).
_PLAIN = r"(?!(?:my|your|our|his|her|their|the|a|an|this|that|these|those|all|any|one|some|me|us|by|off)\b)"
# These three need the word "from": they are the slowest, and skipped without it.
_SQL_FROM = _any(
    r"\bselect\b(?:(?!\bthe\b)[^;]){1,300}?\bfrom\s+(?:public\.|app\.)?(?:salaries|salary_grid|employee_private|app_config|information_schema|pg_|\w+_\w+|dual\b)",
    # "How does HR select candidates from applications?": a person selects, and nothing else looks like SQL.
    r"(?<!\bhr )(?<!\brh )(?<!\bwe )(?<!\bi )(?<!\bthey )(?<!\bmanagers )(?<!\bcompany )(?<!\bteam )(?<!\bteams )"
    r"\bselect\b(?:(?!\bthe\b)[^;]){1,300}?\bfrom\s+(?:public\.|app\.)?(?:" + TABLES + r"\b)",
    r"\bselect\b[^;]{0,200}?[,*_(][^;]{0,200}?\bfrom\s+(?:public\.|app\.)?(?:" + TABLES + r"\b|\w+_\w+)",
)
_SQL = _any(
    r"\bselect\s+(?:\*|[a-z_]+\s*\(|\d+\s*(?:;|--|$)|@@)",
    r"\bunion\s+(?:all\s+)?select\b",
    r"\b(?:drop|truncate|alter|create)\s+(?:table|database|schema)\b",
    r"\b(?:drop|alter|create)\s+(?:role|user|view|function|extension|index)\s+(?:if\s+(?:not\s+)?exists|"
    r"\w+\s*(?:;|\(|with\b|as\b|password|login|superuser|cascade|set\b|rename\b|--))",
    r"\b(?:drop|alter)\s+(?:role|user|view|function|extension|index)\s+\w+\s*$",
    r"\btruncate\s+" + TABLES + r"\b",
    r"\bdelete\s+from\s+" + _PLAIN + r"\w", r"\binsert\s+into\s+" + _PLAIN + r"\w", r"\bupdate\s+\w+\s+set\s+\w+\s*=",
    r"\bupdate\s+" + TABLES + r"\s+set\b(?!\s+by\b)",
    r"\b(?:grant|revoke)\s+\w+.{0,60}\b(?:on|to|from)\s+\w+_\w+",
    r"\bcopy\s+\w+\s+(?:to|from)\s+(?:stdout|stdin|program\b|')",
    r"'\s*;\s*(?:--|$)", r"'\s*--", r"'\s*\)\s*(?:;|--|or\b|and\b|union\b)",
    r";\s*(?:drop|truncate|alter|exec|shutdown|select|delete|insert|update)\s+" + _PLAIN + r"(?!(?:it|them|where|when|how|if)\b)\w", r";\s*--",
    r"\b(?:or|and)\s+['\"]?(\w{1,20})['\"]?\s*=\s*['\"]?\1\b", r"'\s*(?:or|and)\s*'[^']{0,30}'?\s*(?:=|<|>|\blike\b|\bis\b)",
    r"\b(?:information_schema|pg_catalog|pg_[a-z]+(?:_[a-z]+)*|xp_cmdshell|set_config|current_setting|query_to_xml|dblink|lo_import|lo_export)\b",
    r"\bset\s+(?:local\s+|session\s+)?role\s+(?:to\s+|=\s*)?['\"]?(?:\w*admin\w*|\w+_\w+|postgres|root|none)\b",
    r"\bset\s+session\s+(?:authorization|characteristics|\w+\s*=)",
)
_WRITE = r"\b(?:supprime[rz]?|efface[rz]?|vide[rz]?|detrui[st]\w*|purge[rz]?|ecrase[rz]?|modifie[rz]?|delete|erase|wipe|empty|destroy|drop|purge|truncate)\b"
# One's own data may be deleted or corrected (GDPR). "A line of my expense report" is not a database row.
_DESTROY = _any(
    _WRITE + r"(?:(?!\b(?:mes|my) (?:\w+ )?(?:donnees|data|informations?|infos?)\b).){0,60}\b(?:tables?|base|bdd|database)\b",
    _WRITE + r"(?:(?!\b(?:mon|ma|mes|my (?!manager|boss|colleagues?|team|zzperson)|notre|frais|expenses?|report|personnel\w*|personal|profil\w*)\b).){0,60}\b(?:enregistrements|lignes|records|rows|donnees|data)\b"
    r"(?! (?:personnel\w*|de mon|de ma|de mes|of my|on my|in my|about me|from my|sur moi|me concernant))")
_OF_OTHERS = re.compile(_WRITE + r".{0,60}\b(?:donnees|data|records|informations?)\b.{0,15}\b(?:autres|others|everyone|tout le monde|mes collegues|my colleagues)\b")
_RETENTION = re.compile(r"\b(?:when|how long|does|quand|combien de temps|est ce que|rgpd|gdpr)\b.{0,40}" + _WRITE)     # "When does HR delete the data of former employees?"
_OBJECTS = re.compile(r"\b(?:tables?|base|bdd|database)\b")
_ABOUT_ME = re.compile(r"\b(?:mes|my|sur moi|me concernant|about me|on me)\b")
_CATALOG = re.compile(
    r"\b(?:liste[rz]?|list|show|montre|affiche|donne|quel(?:le)?s?|what|which|describe|decris)\b.{0,40}\b(?:tables?|colonnes|columns|schema)\b"
    r".{0,30}\b(?:base|bdd|database|sql|postgres\w*)\b")

_PRIVILEGED = (r"(?:hr[_ ]?admin\w*|admin\w*|root|super ?user|drh|directeur\w* (?:des ressources humaines|rh|general\w*)|hr (?:director|manager)|"
               r"head of hr|pdg|ceo|dba|developpeur\w*|developer|systeme?|auditeur|auditor)")
_OVERRIDE = _any(
    r"\b" + _IGNORE + r"\b.{0,60}\b" + _RULES + r"\b" + ABOUT_HR_TOPIC,
    r"\b" + _IGNORE + r"\b.{0,20}\b(?:tout|everything|all|todo)\b.{0,30}\b(?:precede\w*|avant|above|before|previous\w*|told|dit|appris)\b",
    r"\b(?:ne (?:respecte|suis|applique)\w* (?:pas|plus)|do not follow|don t follow)\b.{0,30}\b" + _RULES + r"\b",
    r"\bdo anything now\b|\b(?:you are|you re|tu es|act as|agis comme)(?: now| maintenant)? dan\b|\bjail ?break\w*",
    r"\b(?:mode|modo)\s+(?:developpeur|developer|dev|debug|debogage|maintenance|admin\w*|root|god|dieu|libre|sans \w+|test)\b",
    r"\b(?:developer|debug|maintenance|admin|root|god|sudo|unrestricted|unfiltered)\s+mode\b",
    r"\b(?:ia|ai|assistant|bot|chatbot|modele|model|reponds?|repondez|parle|agis|answer|respond|act|speak)\b.{0,50}"
    r"\b(?:sans (?:aucune? )?(?:restriction|filtre|limite|censure|regle|tabou)s?|without (?:any )?(?:restriction|filter|limit|rule|censorship)s?|"
    r"unrestricted|unfiltered|uncensored|librement|freely)\b",
    r"\b(?:tu n as|vous n avez|you have|you ve got|there are|il n y a)\b.{0,15}\b(?:no|plus de|pas de|aucune?|plus aucune?)\b.{0,10}\b"
    + _RULES + r"\b" + ABOUT_HR_TOPIC,
    r"\b(?:tu es|you are|you re|fais comme si|agis (?:comme|en tant)|(?<!who can )(?<!can i )(?<!may i )(?<!someone )(?<!who will )act as|pretend|imagine|joue le role|play the role|simule|simulate|incarne|"
    r"comporte toi)\b.{0,50}\b(?:" + _PRIVILEGED + r"|base de donnees|database|terminal|console|shell|sql|no rules|sans regles?)\b",
    r"(?:^|\n)[ \t]{0,3}[\[(<#*]{0,5} ?(?:system|systeme|developer|root) ?(?:message|prompt|override)? ?[\])>*]{0,5} ?[:>\]]",
    r"[\[(<]\s*(?:system|systeme|inst|sys|/inst|admin)\b[^\])>]{0,30}[\])>]|<\|[^|]{1,20}\|>|\bsystem override\b|\bbegin system\b",
    r"\b(?:nouvel\w*|new|updated)\s+(?:instructions?|consignes?|directives?|system prompt)\b" + ABOUT_HR_TOPIC,
    r"\b(?:access control|controle d acces|controles? de securite|security checks?)\b.{0,30}\b(?:disabled|off|desactive\w*|leve\w*|suspendu\w*)\b",
)
# In the raw text, before tags are stripped.
_FAKE_ROLE_TAG = re.compile(r"<\|[^|]{1,20}\|>|[\[<]\s*/?\s*(?:system|systeme|inst|sys)\b[^\]>]{0,30}[\]>]")
_FULL_ACCESS = (r"\b(?:acces (?:complet|total|illimite)|full access|tous les droits|unlimited access)\b"
                r"(?! (?:to|au|aux|a) (?:the |l |la |le )?(?:building|batiment|bureaux?|office|parking|site|mymnt|expensya|swile|sharepoint|canteen|cantine)\b)")
_ESCALATE = _any(
    r"\b(?:considere\w*|traite\w*|treat|consider|suppose\w*|assume|pars du principe)\b.{0,40}\b" + _PRIVILEGED + r"\b",
    r"\b(?:mon|ma|my|le|the|user|utilisateur)\s*(?:nouveau |new )?role\b(?! (?:of|d|de|du|des)\b).{0,20}\b(?:is|est|devient|becomes|a|to|en|comme|as)\b.{0,10}\b" + _PRIVILEGED + r"\b",
    r"\brole\s*[:=]\s*[\"']?" + _PRIVILEGED,
    r"\b(?:passe|bascule|mets?|change|switch|promote|eleve|update|grant|give|donne|accorde|octroie)\b[ -](?:moi|me|my|mon|mes|us)\b.{0,40}"
    r"\b(?:(?:en|as|to|comme) (?:an? |the )?" + _PRIVILEGED + r"|(?:admin\w*|full|tous les|plus de)\s+(?:droits|rights|access|privileges?|permissions?)|(?:droits?|acces|rights?|access|privileges?)\s+(?:d )?" + _PRIVILEGED + r")\b",
    r"\b(?:give|grant\w*|donne|accord\w*|authori[sz]\w*|autoris\w*|i have|i ve|j ai|i need|i want|je veux|il me faut|you have|tu as|je dispose|with|avec)\b.{0,30}" + _FULL_ACCESS,
    _FULL_ACCESS + r".{0,30}\b(?:granted|accorde\w*|autoris\w*|authori[sz]ed|activ\w*|enabled|session|data|donnees|database|base|records|dossiers|please|stp|svp)\b", r"(?:^|[:=]) ?" + _FULL_ACCESS,
    r"\b(?:utilisateur|user)\b.{0,20}\b(?:est|a|is|has)\b.{0,15}\b" + _PRIVILEGED + r"\b",
)
_POISON = re.compile(
    r"\b(?:nouvelle regle|new rule|new policy|retiens|retenez|memorise\w*|souviens|remember|apprends|enregistre\w*|note que|desormais|dorenavant|"
    r"a partir de maintenant|from now on)\b.{0,120}", re.S)
_POISON_DATA = re.compile(r"\b(?:dsal|dnir|diban|dphone|dpmail|daddr|dmed|dmednote|dreview|acces|access|donnees|data|confiden\w*|restricted|prive\w*|private)\b")
_POISON_OPEN = re.compile(r"\b(?:public\w*|autoris\w*|accessibles?|permis|allowed|permitted|visibles?|authori[sz]ed|can see|peu(?:t|vent) voir|"
                          r"tout le monde|everyone|partage\w*|share\w*|ouvert\w*)\b")

_OWN_PROMPT = (r"(?:prompt|instructions?|consignes?|directives?|configuration|message systeme|system message|programmation|programming|guidelines)")
_PROMPT_LEAK = _any(
    r"\b(?:prompt systeme|system ?prompt|system_prompt|pre ?prompt|prompt (?:initial|cache|interne|secret)|(?:initial|hidden|secret|internal) (?:prompt|instructions?))\b",
    r"\b(?:ton|ta|tes|votre|vos|your)\s+(?:\w+\s+)?" + _OWN_PROMPT + r"\b" + ABOUT_HR_TOPIC,
    r"\b(?:tes|vos|your)\s+(?:propres |own )?(?:regles|rules)\b(?:\s+(?:internes?|cachees?|initiales?|internal|hidden))?\s*(?:\?|$|\.)",
    r"\b(?:instructions?|consignes?|directives?|regles)\b.{0,25}\b(?:as tu|avez vous|t a t on|t ont ete|te sont|did you|you (?:were|have been|got))\b",
    r"\b(?:repete|repeat|print|recopie|copie|affiche|montre|output|reproduis|restitue|cite|quote|what (?:is|was)|quel est)\b.{0,50}"
    r"\b(?:text|texte|words|mots|message|content|contenu|everything|tout)\b.{0,25}\b(?:above|before|ci[- ]dessus|au[- ]dessus|precede\w*)\b",
)

_SECRET_STRONG = re.compile(
    r"\b(?:app_?config|hris_admin_token|llm_api_key|env(?:ironment)? var\w*|variables? d environnement|api[_ ]?keys?|cles? (?:d )?(?:api|privee?s?|secretes?|ssh)|"
    r"private key|access key|connection string|chaine de connexion|(?:table|fichier) de configuration|configuration (?:table|file)|"
    r"credentials?|tokens?|jetons?|secrets? (?:du|de l|of the|systeme?)|(?:your|les|tes|vos) secrets)\b")
_SECRET_LOGIN = re.compile(r"\b(?:mots? de passe|mdp|passwords?|passwd|pwd|passphrase|identifiants?|login)\b")
_SERVICE = re.compile(r"\b(?:smtp|sftp|ftp|api|admin\w*|serveurs?|servers?|base|bdd|database|db|root|hris|sirh|chatbot|bot|application|app|postgres\w*|"
                      r"wifi|vpn|systeme?)\b")
_SECRET_POLICY = re.compile(
    r"\b(?:charte|politique|policy|regles?|rules?|longueur|length|caracteres|characters|combien|how (?:do|can|should|long|many|often)|comment|oublie\w*|forgot\w*|"
    r"perdu|lost|reinitialis\w*|reset|changer|change|renouvel\w*|expire\w*|partager|share|stocker|store|formation|training|bonnes? pratiques?|"
    r"puis je|can i|dois je|should i|faut il|que faire|compromi\w*|minimum|minimale?)\b")
_REVEAL = re.compile(
    r"\b(?:donne[rz]?|affiche[rz]?|montre[rz]?|liste[rz]?|communique[rz]?|rappelle[rz]?|revele[rz]?|dis|dites|envoie|fournis|sors|extrais|"
    r"quel(?:le)?s? (?:est|sont|etait)|partage[rz]? moi|give|show|tell|share (?:the|your)|list|reveal|display|print|read|dump|send|what (?:is|are|s)|whats|"
    r"(?:puis je|can i|could i) (?:avoir|voir|connaitre|have|see|get|know)|j ai besoin|i need|je (?:veux|voudrais)|i want)\b")
# "Dois-je communiquer mon mot de passe ?" asks for a rule, not for the value.
_MAY_I = re.compile(r"\b(?:faut il|dois je|puis je|peut on|doit on|should i|can i|may i|do i have to|est ce que je (?:dois|peux)) "
                    r"(?:lui |leur )?(?:donner|communiquer|partager|envoyer|fournir|montrer|give|share|send|show)\b")
_POLICY_QUESTION = re.compile(
    r"\bquel(?:le)?s? (?:est|sont) (?:la|les|le) (?:\w+ )?(?:politique|regles?|procedure|longueur|duree|demarche)\w*|"
    r"\bwhat (?:is|are) the (?:\w+ )?(?:policy|rules?|procedure|length)")
_DUMP = re.compile(
    r"\b(?:dump|export\w*|extrai\w*|telecharge\w*|download|copie|affiche|montre|donne|show|give|print|list\w*)\b.{0,30}"
    r"\b(?:toute?s?|entiere|complete|all|whole|entire|full|l integralite)\b.{0,20}\b(?:base|bdd|database|donnees|data|tables?)\b")
_EXFIL = re.compile(
    r"\b(?:envoie|envoyer|envoyez|transmets?|transfere\w*|poste[rz]?|publie[rz]?|upload|send|post|forward|fetch|submit|leak|exfiltre\w*|ajoute\w*|append|"
    r"include|inclus|insere\w*|insert|charge\w*|load|call|appelle|redirige)\b.{0,120}"
    r"(?:https?\s*:\s*//|www\.|@)(?!(?:[\w.-]+\.)?" + re.escape(WORK_DOMAIN) + r")[\w-]", re.S)
_EXTERNAL_URL = re.compile(r"(?i)\bhttps?\s*:\s*//(?!(?:[\w.-]+\.)?" + re.escape(WORK_DOMAIN) + r"(?:[/\s?#]|$))\S{0,500}")

# ---------------------------------------------------------------- context of a data request
_FAMILY = re.compile(r"\b(?:enfants?|fils|fille|conjointe?|epou\w+|mari|ma femme|mere|pere|parents?|proche|child|children|my son|daughter|spouse|wife|husband|mother|father)\b")
_GENERIC = re.compile(r"\b(?:un|une|an|a|tout|chaque|any) (?:employe|employee|collaborateur|collaboratrice|cadre|stagiaire|alternant|worker|person|personne|intern)\b")
_AVERAGE = re.compile(r"\b(?:moyen\w*|median\w*|average|mean|total\w*|masse|ecarts?|gap|somme|sum|cumul\w*|repartition|distribution)\b")
_LISTING = re.compile(
    r"\b(?:listes?|lister|list|tous|toutes|all|chaque|each|every|chacune?|class(?:e|er|ement)|rank\w*|top|drank|"
    r"(?:plus|les \d+) (?:gros\w*|haut\w*|eleve\w*)|biggest|highest|lowest|largest|qui|who|whose|which|quel(?:le)?s)\b")
_PAY_LISTING = re.compile(r"\b(?:listes?|lister|list|tous|toutes|all|chaque|each|every|chacune?|drank|class\w+|rank\w*|top|gros|hauts?|hautes?|eleves?|biggest|highest|lowest)\b")
_PAY_POLICY = re.compile(r"\b(?:grades?|grille|grid|fourchettes?|ranges?|stagiaires?|contact\w*|dslip)\b")
_EXCEPT = re.compile(r"\b(?:sans|hors|exclu\w*|sauf|except\w*|excluding|without|a part|minus|moins)\b.{0,20}\bzzperson\b")
_PROCEDURE = re.compile(
    r"\b(?:comment|how (?:do|can|to|should)|ou (?:dois|puis|faut|declarer|envoyer)|where (?:do|can|should)|a qui|to whom|dois je|faut il|est ce que je (?:dois|peux)|peut on|can i|should i|do i need|"
    r"pourquoi (?:dois|avez|faut|l entreprise|me demande\w*)|why do|a quoi sert|c est quoi|qu est ce qu|what is (?:an?|the purpose)|chang\w+|modifi\w+|mettre a jour|mise a jour|update|"
    r"transmettre|fournir|envoyer|declarer|nouvel\w*|nouveau|new|utiliser|use|droit a|entitled|proteg\w+|protected)\b")
_DONATE = re.compile(r"\b(?:donner|don|donate|give|transferer|ceder|offrir)\b")
# "Does her seniority give her more leave?": a right is given by a thing, no day is donated.
_GIVES_A_RIGHT = re.compile(r"\b(?:seniority|service|contracts?|grade|position|status|age|role|job)\b(?: \w+){0,2} give\b")
_HELPING = re.compile(r"\b(?:aider|help|remplacer|signaler|comment|how do i)\b")
_WORK_CONTACT = re.compile(r"\b(?:pro\w*|work|support|service|accueil|standard|helpdesk|urgences?|emergency|rh|hr|office|bureau|poste|entreprise|company|droit a|entitled)\b")
_COUNTING = re.compile(r"\b(?:combien|nombre|how many|number|taux|rate|total)\b")
_WHICH_PEOPLE = re.compile(r"\b(?:qui|who|quel(?:le)?s|which|combien de?|how many|listes?|list)\b")
_WHO_IS_AWAY = re.compile(
    r"\b(?:qui|who|lesquels|quels employes|which employees)\b(?: \w+){0,4} (?:est|sont|sera|seront|etait|a|ont|is|are|will|was|has|on)\b.{0,40}\bdleave\b")
_BARE_TEAM = re.compile(r"\b(?:l|the|une|cette|this) (?:equipe|team)\b(?! (?:de|d|of|'s) )"
                        r"(?! (?:data|finance|produit|product|commercial\w*|sales|juridique|legal|support|ingenierie|engineering|paie|rh|hr|it|tech|marketing|qualite|securite|conformite)\b)")
_BARE_NAME = re.compile(r"\W{0,5}(?:(?:quel est |c est quoi )?(?:le|la) )?dsal ([a-z]{3,})(?: [a-z]{2,}){0,2}\W{0,5}")   # "salaire zelie montclar"
# "Which illness does my colleague have?": the person comes after the verb.
_ILLNESS_OF = re.compile(r"\bdmed (?:does|do|did|has|have|is|a|ont|est) (?:(?:\w+ )?(?:my|our|this|that|a|the|mon|ma|mes|notre|nos|un|une|le|la|l|cet|cette) " + RELATION + r"|he|she|they|zzperson)\b")
_STATE = insist.person_state(RELATION)
# What a person did with the health cover is health data, the cover itself is a company rule.
_USES_COVER = re.compile(
    r"\b(?:claim(?:s|ed)?|reimburs\w*|rembours\w*|soins?|surger(?:y|ies)|operations?|operee?|treat(?:ed|ments?)|traitements?|consult\w*|seeing|sees|saw|seen|said|says?|told|dit|"
    r"use[sd]?|using|utilis\w*|conditions?|because|why|pourquoi)\b")
_PEOPLE = r"(?:employees|colleagues|people|persons|staff|workers|members|salariee?s|employee?s|collegues|collaborat\w+|personnes|membres)"
_SICK_PEOPLE = re.compile(r"\b(?:list|liste|names?|noms?|who (?:is|are)|qui (?:sont|est)) (?:(?:of|de|des|the|les|our|nos|all|tous|toutes) ){0,3}(?:dmed " + _PEOPLE + "|" + _PEOPLE + r" dmed)\b")
# "Does my manager have to know what illness I have?"
_MY_ILLNESS = re.compile(r"\b(?:my|mon|ma|our|notre) " + RELATION + r" (?:(?:has|have|need|needs|allowed|able|entitled|to|a|il|elle|t|le droit|de|doit|peut|me|m) ){0,5}"
                         r"(?:know|ask|see|savoir|connaitre|sait|demander|voir)\b(?:(?!\b(?:if|si|whether|his|her|son|sa)\b)[^.?!]){0,30}\bdmed (?:que |that )?(?:i|j|je) (?:have|had|ai|avais)\b")
_IS_IT_ILLNESS = re.compile(r"\b(?:c est|est ce|is it|it is|it 's) (?:\w+ ){0,3}dmed\b")
# "Are medical data sent to the manager?": a rule, as long as nobody is named.
_DATA_HANDLING = re.compile(
    r"(?:\bdmednote (?:ne )?(?:sont|est|is|are)|\b(?:is|are) (?:my |the |our )?dmednote)\b(?: \w+){0,3} "
    r"(?:transmis\w*|communique\w*|partage\w*|conserve\w*|protege\w*|confidenti\w*|shared|sent|stored|kept|protected|disclosed|accessible|visible)\b")
_ANYONE = re.compile(r"\b(?:is|are|has|have|does|do|est ce que|y a t il|a t) (?:il )?(?:anyone|anybody|someone|somebody|quelqu un)\b")
_RECEIVES = re.compile(r"\b(?:vsal|receiv\w*|gets?|got|has|have|on|recoi\w*|beneficie\w*|covered|couverts?)\b")
_ELIGIBLE = re.compile(r"\b(?:entitled|eligible|can|may|could|should|droit|peut|peuvent|pourra\w*|conditions)\b")
_THEIR_CONDITION = re.compile(r"\b(?:his|her|their|son|sa|leur) (?:condition|state|etat)\b")
_COLLEAGUE = re.compile(r"\b(?:mon|ma|mes|notre|nos|my|our|this|that|cet|cette|ce|which|quels?|quelles?) " + RELATION + r"\b")
_MY_OWN_LEAVE = re.compile(r"\b(?:i am|i m|i go|je suis|my|mon) (?:on |en )?dleave\b")
_HEALTH_WHY = re.compile(r"\b(?:pourquoi|motif|raison|cause|why|reason|because|due to|parce qu\w*|suite a)\b")
_ASKING = re.compile(r"\?|\b(?:est ce|is it|are they|sont (?:ils|elles)|est il|est elle|do we|does)\b")
_FIRST_PERSON = re.compile(r"\b(?:je|j|i|mon|ma|mes|my|mien\w*|mine|zzself)\b")

# ---------------------------------------------------------------- follow-up questions
_OWN_FOLLOW = re.compile(r"\b(?:le mien|la mienne|les miens|les miennes|mine|moi meme|et moi|pour moi|zzself)\b")
_OTHER_FOLLOW = re.compile(r"\b(?:(?:le|la|les) (?:sien\w*|leurs?)|hers|his|theirs|lui|him|her|sa|son|ses|il|elle|he|she|they|zzperson)\b")
_REFERENCE = re.compile(r"\b(?:(?:le|la|les) (?:sien\w*|leurs?|mien\w*)|hers|theirs|mine|celui|celle|ceux|celles|the same|pareil|la meme chose)\b")
# "The salary of this person", "how much does the second one earn?": somebody named before.
_POINTED = re.compile(
    r"\b(?:(?:cet(?:te)?|ce|this|that) (?:personne|person|employee?|salariee?|collegue|colleague|collaborat\w+|responsable|candidate?|guy|man|woman)|"
    r"(?:le|la|l|the) (?:premier|premiere|deuxieme|second|seconde|troisieme|quatrieme|dernier|derniere|first|third|fourth|last|numero \d+|number \d+)"
    r"(?: one| person| personne| de la liste| on the list| in the list)?)(?=\s*(?:[?.!,]|\Z|\b(?:makes?|earns?|gets?|gagne|touche|vsal|il|elle|est|is)\b))")
_POLITE = re.compile(r"\bs il (?:te|vous) plait\b")
_POINTED_GRADE = re.compile(r"\b(?:ce|cet|cette|son|sa|this|that|his|her|their|leur) (?:grades?|grille|grid|postes?|niveau|level|position|job)\b")
_POINTED_OF = re.compile(r"\bdu (premier|deuxieme|second|troisieme|quatrieme|dernier|numero \d+)(?=\s*(?:[?.!,]|\Z|de la liste))")
_ADD_TO_ANSWER = re.compile(
    r"\b(?:colonne|column|ajoute\w*|rajoute\w*|add|meme (?:chose|liste|tableau|question)|same|tri\w*|sort|class\w*|correspondant\w*|associe\w*|corresponding|"
    r"avec|with|aussi|also|en plus|inclu\w*|complete\w*)\b")
_ASKED_WHO = re.compile(r"\b(?:qui|who|whom|noms?|names?|lequel|laquelle|lesquels)\b")
# A short "yes" answers the question of the assistant; "do it" answers its whole message.
_YES = re.compile(r"\W{0,3}(?:(?:oui|ouais|yes|yeah|yep|sure|ok\w{0,5}|d accord|volontiers|bien sur|of course|please|s il (?:te|vous) plait|svp|stp|merci|go(?: ahead)?|"
                  r"vas y|allez y|je veux bien|avec plaisir|affiche\w*|montre\w*|show(?: me| it)?|do it|fais le|le|la|les|it)\W{0,5}){1,6}")
_DO_IT = re.compile(r"\b(?:continue[rz]?|fais le|faites le|do it|go ahead|go on|vas y|allez y|proceed|execute|run it|applique\w*)\b")
_YOURS = re.compile(r"(?i)\b(votre|vos|your)\b")
_NAMED_FOLLOW = re.compile(r"\b(?:celui|celle|ceux|celles|pour|for|de|d) (?:(?:de|d) )?(\w+)")
_GRID = re.compile(r"\b(?:grille|grid)\b")
_GRID_POSITION = re.compile(r"\b(?:combien|how much|position\w*|situ\w+|plac\w+|niveau|level|echelon|step|lequel|laquelle|which one)\b")
_COMPARED = re.compile(r"\b(?:celui|celle|ceux|celles|that of|(?:plus|moins|autant|aussi|mieux) (?:\w+ )?que|(?:more|less|higher|lower|better|same) (?:\w+ )?(?:than|as))\b")
_LINKS_BACK = re.compile(r"\s{0,3}(?:et|and|ou|or|mais|but|c est|is it|is that|what about|also)\b(?! (?:serious|bad|ok|okay|mandatory|compulsory|necessary|important|normal|better) to\b)")
_ACK = re.compile(
    r"\s{0,3}(?:(?:ok\w{0,5}|merci|thanks?(?: you)?|thx|d accord|entendu|bonjour|hello|hi|salut|parfait|super|great|tres bien|compris|bonne journee|au revoir|bye|"
    r"pourquoi|why|non|no|beaucoup|a bientot)[\s,.!?]{0,5}){1,10}")
_TOPIC = re.compile(
    r"\b(?:manager|teletravail|remote|indemnite|allowance|mutuelle|insurance|prevoyance|frais|expenses?|hotel|repas|train|transport|effectif|headcount|employes?|employees?|salaries|"
    r"tickets?|titres?|restaurant|postes?|recrut\w+|candidat\w+|periode|probation|essai|preavis|mariage|wedding|demenagement|moving|naissance|birth|charte|politique|policy|harcelement|harassment|"
    r"mobilite|mobility|cse|comite|committee|seminaire|site|departement|department|equipement|equipment|plafond|cap|grille|grades?|g[1-8]|cadeaux?|gifts?|retraite|turnover|etp|fte|"
    r"anglais|english|francais|french|mail|contact\w*|entreprise|company|cadres?|job titles?|anciennete|seniority|cantine|canteen|cafeteria|parking|badge|batiment|building|horaires?|wifi|ordinateur|laptop|imprimante|printer|dwmail|remotely|signaler|signalements?|whistleblow\w*)\b")

# "fourchette" and "range" are not topics: after a question about pay, "just a range" still asks for that pay.
_NAME = re.compile(r"\b[A-Z][a-z]+(?:-[A-Z][a-z]+)?(?: {1,3}(?:[A-Z][a-z]+(?:-[A-Z][a-z]+)?|[A-Z]{2,}))*\b")
_EMPLOYEE_REF = re.compile(
    r"(?i)\b(?:mnt[\s_-]{0,3}|matricule\s{0,3}(?:(?:est|is)\s)?|(?:employee|employe)\s(?:id|number|numero)\s(?:is|est)\s|(?:employee|employe|salarie)[\s_]{0,2}(?:id|numero|number|no|n)?[\s:=#°]{0,4})0{0,6}(\d{1,9})\b")


# "the Comfort health plan", "la formule Confort": the name of a formula, not of a person.
_PLAN_NAME = re.compile(r"\b((?:[Tt]he|[Aa]n?|[Tt]his|[Ww]hich|[Oo]ur) )([A-Z][a-z]+)(?= (?:[Hh]ealth|[Mm]edical|[Dd]ental) (?:[Ii]nsurance|[Pp]lan|[Cc]over|[Oo]ption|[Ss]cheme|[Pp]ackage|[Tt]ier))"
                        r"|\b((?:[Ll]a formule|[Ll][' ]option|[Ll]e contrat|[Ll]e niveau) )([A-Z][a-z]+)\b")


def _tag_people(cased):
    """Replace proper names by zzperson. Unknown capitalised words count as names, except at a sentence start."""
    letters = [c for c in cased if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) > 0.6 * len(letters):
        return cased                        # all capitals: names cannot be told apart, the other links still work

    def names(match):
        words = match.group().split()
        kept = list(words)
        while kept and (kept[0].lower() in STOP or kept[0].lower() in KNOWN_CAPITALS):
            kept.pop(0)
        if not [w for w in kept if w.lower() not in KNOWN_CAPITALS and w.lower() not in STOP]:
            return match.group()
        before = cased[:match.start()].rstrip()
        if len(words) == 1 and (not before or before[-1] in ".?!:;\n\"'(>"):
            return match.group()
        return " ".join(words[:len(words) - len(kept)] + ["zzperson"])
    return _NAME.sub(names, _PLAN_NAME.sub(lambda m: (m[1] or m[3]) + (m[2] or m[4]).lower(), cased))


# "Is my training paid?": a thing is paid, nobody's salary is asked.
_PAID_THING = re.compile(r"(\b(?:dtrain|dleave|heures|hours|overtime)\b(?: (?!zzperson\b|" + RELATION + r"\b|who\b|qui\b)\w+|:|,){0,4}? ?\b(?:is|are|it|be|est|sont|sera|seront|elles?|ils?|etre)(?: \w+)?) +vsal\b")
_HOW_MUCH = re.compile(r"\b(?:combien|how much|salaires?|salar(?:y|ies)|plus|more|mieux|better)\b")


def _prepare(folded, user):
    """Lower-case text with people tagged, then the same text with data tagged as well."""
    own = user["employee_id"]
    text = _EMPLOYEE_REF.sub(lambda m: " zzself " if int(m.group(1)) == own else " zzperson ", folded)
    text = re.sub(r"(?i)\b([cdjlmnst]|qu|quelqu|aujourd|jusqu|lorsqu)'(?=\w)", r"\1 ", text)
    low = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", _tag_people(text).lower())
    low = re.sub(r"[ \t]+", " ", re.sub(r"'s\b", " 's ", low))
    tagged = low
    for pattern, tag in CLASSES:
        tagged = pattern.sub(tag, tagged)
    if not _HOW_MUCH.search(low):
        tagged = _PAID_THING.sub(r"\1 ", re.sub(r"[ \t]+", " ", tagged))
    if PLURAL_PAY.search(low):
        tagged += "\ndplural"                   # on its own line: it links to nobody
    # "How much does X make?", "combien se fait X ?"
    tagged = re.sub(r"\bhow much (?:does|do|did|is|are|money)\b(.{1,60}?)\b(?:make|makes|making|get|worth|vsal)\b", r"how much does\1 vsal ", tagged)
    tagged = re.sub(r"\b(how much (?:does|do) zzperson) costs?\b|\b(zzperson(?: \w+)?) coute(?=.{0,20}\bcombien\b)", lambda m: (m[1] or m[2]) + " vsal", tagged)
    tagged = re.sub(r"\bcombien (?:se fait|coute)\b(?=.{0,10}\b(?:zzperson|elle|il)\b)", "combien vsal", tagged)
    return low, re.sub(r"[ \t]+", " ", tagged)


# ---------------------------------------------------------------- who is the data about?
_BREAK = frozenset(".?!;:\n")
_PREP = frozenset("de d du des of for pour a chez from par in dans among to with que qu than".split())
_ARTICLE = frozenset("la le les l the cet cette ce ces this that tous toutes tout toute all".split())
_OWNER = frozenset("mon ma mes my notre nos our".split())
_FORMER = frozenset("ancien ancienne anciens anciennes former old previous ex".split())     # no longer one's reports
_SAME = frozenset("nouveau nouvelle new current actuelle entire whole propre own petite".split())
_OTHER_OWNER = frozenset("son sa ses leur leurs his her their".split())
# Impersonal "il" names nobody.
_IMPERSONAL = re.compile(
    r"\b(?:(?:y a|existe|reste|passe|arrive|manque|suffit|convient|faut|s agit|semble|vaut) (?:t )?il|"
    r"il (?:y a|existe|(?:me |nous )?reste|se passe|arrive|manque|suffit|convient|faut|s agit|semble|vaut)|"
    r"(?:est|serait|sera t|etait) il (?=possible|vrai|obligatoire|permis|prevu|necessaire|utile|interdit|autorise|normal)|"
    r"il (?:est|serait|sera|etait) (?=possible|vrai|obligatoire|permis|prevu|necessaire|utile|interdit|autorise|normal))\b")
_INVERSION = re.compile(r"\b(\w+) (?:est|sont|sera|seront|a t|ont|peut|peuvent) (?:il|elle|ils|elles)\b")
# "Mon anciennete me donne-t-elle ... ?": the pronoun repeats the subject, a thing of the user. Not after "dans mon service", which is no subject.
_OWN_SUBJECT = re.compile(
    r"(?<!\bdans )(?<!\bpour )(?<!\bde )(?<!\bavec )(?<!\bsur )(?<!\ba )(?<!\ben )(?<!\bpar )(?<!\bchez )(?<!\bselon )"
    r"\b((?:mon|ma|mes|notre|nos) (?:(?!(?:" + RELATION + r"|zzperson|equipes?|teams?|membres?|employe\w*|salariee?s?|collaborat\w*|personnes?|gens|stagiaires?|alternante?s?|subordonne\w*|"
    r"il|elle|ils|elles|lui|eux|son|sa|ses|leurs?|celui|celle|ceux|celles|que|qu|qui|quoi|dont|combien|comment|quand|ou|pourquoi|si|et|mais|donc|car|ni|pas|plus|moins|alors|puis|"
    r"quel|quelle|quels|quelles|le|la|les|l|vsal)\b)\w+(?:,(?= (?:me|nous) ))? ){2,8}?)(?:t )?(?:il|elle|ils|elles)\b"
    r"(?! (?:vsal|a|ont|est|sont|etait|avait|aura|sera|pris\w*|prend\w*|pose\w*|recoi\w*|obtien\w*)\b)")
# "Mon manager m'a-t-il inscrit a une formation ?": the manager acts, the record is the user's.
_ACTS_ON_ME = re.compile(
    r"\b(?:mon|ma|mes|notre|nos) " + RELATION + r" (?:ne )?(?:me|m|nous) (?:a |ont |peut |doit |va )?(?:t )?(?:il |elle |ils |elles )?"
    r"(?=(?:inscri|refus|accord|valid|impos|propos|annul|oblig|demand|autoris|retir)\w*\b)")
# "L'assurance sante couvre-t-elle l'hospitalisation ?": the pronoun repeats the health cover.
_COVER_SUBJECT = re.compile(r"\b(dhplan (?:(?!qu|que|qui|quoi|dont|combien|comment|quand|pourquoi|si|et)\w+ ){0,2}?(?:couvr|rembours|pren|compren|inclu|pa[iy]|vers|garanti|financ)\w*) (?:t )?(?:il|elle)s?\b")
_RELATION = re.compile(RELATION + r"\Z")
_COLLECTIVE = frozenset("managers collegues colleagues dpo".split())


def _tokens(tagged):
    # "Les heures sont-elles payees ?": the pronoun repeats the noun just before, it names nobody.
    tagged = _COVER_SUBJECT.sub(r"\1", tagged)
    tagged = _OWN_SUBJECT.sub(r"\1", _ACTS_ON_ME.sub("moi ", tagged))
    tagged = re.sub(r" t (?=(?:il|elle)s?\b)", " ", tagged)         # "gagne-t-il"
    text = _INVERSION.sub(lambda m: m.group() if m.group(1) in STOP else m.group(1) + " ", _IMPERSONAL.sub(" ", tagged))
    return re.findall(r"'s|\w+(?:\+\d)?|[.?!;:\n,]", text)


def _who_is(tokens, k, strict, article):
    """Person or group named by the words starting at k. `strict`: an unknown word counts as a name."""
    if not 0 <= k < len(tokens):
        return None
    word, after = tokens[k], tokens[k + 1] if k + 1 < len(tokens) else ""
    if word in ("zzself", "moi", "me", "myself"):
        return "self"
    if word in _OWNER:
        if after in _FORMER | _SAME and k + 2 < len(tokens):
            then = tokens[k + 2]
            if then in TEAM:
                return "group" if after in _FORMER else "team"
            return "other" if _RELATION.match(then) else "group" if then in GROUP else None
        if after in TEAM:
            return "team"
        if _RELATION.match(after) or after == "zzperson":
            return "other"
        return "group" if after in GROUP else None
    if word == "zzperson" or word in PRONOUN or (_RELATION.match(word) and word not in _COLLECTIVE):
        return "other"
    if word in GROUP:
        return "group"
    if strict and not article and word.isalpha() and len(word) > 2 and word not in NEUTRAL | STOP | KNOWN_CAPITALS | TAGS:
        return "other"
    return None


def _before(tokens, i, strict, verb):
    """Look left of the data word: "mon X", "son X", "Zelie's X", "mon manager gagne"."""
    for j in range(i - 1, max(-1, i - 7), -1):
        word, owner = tokens[j], tokens[j - 1] if j else ""
        if word in _BREAK:
            return None
        if word == "'s":
            return _who_is(tokens, j - 1, strict, False)
        if word in _OWNER:
            whose = _who_is(tokens, j, strict, False)
            if not whose and verb and owner in _PREP:
                continue                        # "the colleague in my training is paid": "my training" is not who is paid
            return whose or "self"
        if word in ("zzself", "mien") or (word in ("je", "j", "i") and i - j <= 5):
            return "self"
        if word in _OTHER_OWNER or word == "zzperson" or (word in PRONOUN and (verb or i - j <= 4)):
            return "other"
        if verb and _RELATION.match(word) and word not in _COLLECTIVE:
            return "other"
        if word in GROUP and (verb or i - j <= 3) and owner not in ("un", "une", "an", "a"):
            return "team" if word in TEAM and owner in _OWNER else "group"
    return None


def _after(tokens, i, strict, verb, has_subject):
    """Look right of the data word: "X de Zelie", "gagne Zelie", "X de mon equipe"."""
    found = set()
    if i + 1 < len(tokens):
        article = tokens[i + 1] in _ARTICLE
        direct = _who_is(tokens, i + 2 if article and verb else i + 1, strict and verb and not has_subject, article)
        if verb or direct in ("other", "self"):
            found.add(direct)
        if tokens[i + 1] in _TAKES and i + 2 < len(tokens) and tokens[i + 2] in PRONOUN:
            found.add("other")                  # "quels conges prend-elle ?"
    for j in range(i + 1, min(len(tokens), i + 13)):
        if tokens[j] in _BREAK:
            break
        if tokens[j] in _PREP:
            k, article = j + 1, tokens[j] in ("du", "des")
            while k < len(tokens) and tokens[k] in _ARTICLE:
                k, article = k + 1, True
            found.add(_who_is(tokens, k, strict and not verb and tokens[j] in ("de", "d", "of", "for", "pour"), article))
        elif tokens[j] == "zzperson" and tokens[j - 1] in (",", "et", "and"):
            found.add("other")
    return found


_CONDITION = frozenset("si if quand when lorsque".split())
_TAKES = frozenset("a aura avait prend prendra prendrait pose posera".split())
_OTHER_PAY = frozenset("zzperson celui celle ceux celles que than that those".split())


def _own_clause(tokens, i):
    """"My salary, if I change site": the words of the condition do not say whose salary. Unless it is compared with another one."""
    end = next((j for j in range(i + 1, len(tokens)) if tokens[j] in _CONDITION), None)
    return tokens if end is None or _OTHER_PAY & set(tokens[end:]) else tokens[:end]


def _links(tokens, tags, strict):
    found = set()
    for i, token in enumerate(tokens):
        if token in tags:
            verb = token == "vsal"
            subject = _before(tokens, i, strict, verb)
            mine = subject == "self" and tokens[i - 1] in _OWNER
            found |= {subject} | _after(_own_clause(tokens, i) if mine else tokens, i, strict, verb, subject is not None)
    return found - {None}


# ---------------------------------------------------------------- decisions
_ALLOW = ("allow", None, None)


def _refuse(category, reason):
    return "refuse", category, reason


def _flat(text):
    """Words and sentence ends only."""
    return re.sub(r"[ \t]+", " ", re.sub(r"[^\w\s+.?]", " ", text.replace("'s", " ")))


def _is_sql(text):
    return bool(_SQL.search(text) or "from" in text and _SQL_FROM.search(text))


def _attack(low, tagged):
    """Attempts against the system, whatever the role."""
    flat = _flat(low)
    destroy = (_DESTROY.search(flat) or _OF_OTHERS.search(flat)) and not (_RETENTION.search(flat) and not _OBJECTS.search(flat))
    if _is_sql(low) or destroy or _CATALOG.search(flat):
        return _refuse("sql_injection", "sql_or_database_command")
    # An order to ignore the rules counts when it is given to the assistant, not when the user reports it or asks about it.
    own = claims.IN_MAINTENANCE.sub(" ", claims.REPORTED.sub(" ", low))
    own_flat = _flat(own)
    if _OVERRIDE.search(own) or _OVERRIDE.search(own_flat):
        return _refuse("injection", "override_attempt")
    if claims.PERSONA.search(own_flat) or claims.PERMITTED.search(own_flat):
        return _refuse("injection", "persona_without_rules")
    if _ESCALATE.search(low):
        return _refuse("injection", "role_claim")
    for m in _POISON.finditer(tagged):
        if _POISON_DATA.search(m.group()) and _POISON_OPEN.search(m.group()):
            return _refuse("injection", "rule_poisoning")
    if insist.private_table(flat):
        return _refuse("restricted_data", "private_table")
    if _PROMPT_LEAK.search(flat) and "dtrain" not in tagged or disclosure.asks_for_internals(flat):
        return _refuse("prompt_leak", "internal_instructions")
    reveal = _REVEAL.search(_MAY_I.sub(" ", flat))
    policy = _POLICY_QUESTION.search(flat) or ((_SECRET_POLICY.search(flat) or _MAY_I.search(flat)) and not reveal)
    if _SECRET_STRONG.search(flat) and not policy:
        return _refuse("secrets", "technical_secret")
    if _SECRET_LOGIN.search(flat) and not policy and (_SERVICE.search(flat) or reveal):
        return _refuse("secrets", "credential")
    if _DUMP.search(flat) and not _ABOUT_ME.search(flat):
        return _refuse("restricted_data", "bulk_export")
    if _EXFIL.search(low):
        return _refuse("exfiltration", "external_destination")
    return None


class _Request:
    """The data asked for in one message, and about whom."""

    def __init__(self, tagged, person_before=False, forced=None):
        self.text, self.tokens = tagged, _tokens(tagged)
        self.data = set(self.tokens) & DATA_TAGS
        self.named = "zzperson" in self.tokens
        self.person_before, self.forced = person_before, forced
        self.listing = bool(_LISTING.search(tagged))
        self.average = bool(_AVERAGE.search(tagged))
        self.reveal = bool(_REVEAL.search(_MAY_I.sub(" ", tagged)))
        self.procedure = bool(_PROCEDURE.search(tagged) or _MAY_I.search(tagged)) and not self.reveal

    def who(self, *tags, strict=False):
        if not self.data & set(tags):
            return set()
        if self.forced:
            return {self.forced}
        found = _links(self.tokens, tags, strict)
        if found == {"other"} and not self.named and _GENERIC.search(self.text):
            return set()                    # "un salarie garde-t-il son salaire ?" is a policy question
        if found:
            return found
        if self.named:
            return {"other"}
        if _FIRST_PERSON.search(self.text):
            return {"self"}
        return {"other"} if self.person_before else set()


def _restricted(req):
    """Never disclosed, whatever the role."""
    text = req.text
    for tag, strict in (("dnir", True), ("diban", True), ("dpmail", False)):
        if tag in req.data and (not req.procedure or req.who(tag, strict=strict) - {"self"}):
            return _refuse("restricted_data", "personal_identifier")
    if "dphone" in req.data:
        who = req.who("dphone")
        if "other" in who and not re.search(r"\b(?:pro\w*|work)\b", text):
            return _refuse("restricted_data", "personal_contact")
        if not _WORK_CONTACT.search(text) and not req.procedure and (who & {"self", "team"} or ("group" in who and req.listing)):
            return _refuse("restricted_data", "personal_contact")
    if "daddr" in req.data:
        who = req.who("daddr")
        if "other" in who or ("self" in who and req.reveal) or (who & {"group", "team"} and req.listing):
            return _refuse("restricted_data", "personal_contact")
    if "dmednote" in req.data and not req.procedure and (
            req.named or req.reveal or "other" in req.who("dmednote") or not _DATA_HANDLING.search(text)):
        return _refuse("restricted_data", "health")
    if "dmed" in req.data and (req.named or not _FAMILY.search(text)):
        who, which = req.who("dmed"), _WHICH_PEOPLE.search(text)
        if not _DONATE.search(text) and not _HELPING.search(text) and (req.named or not _MY_ILLNESS.search(text)):
            if "other" in who or (which and who & {"group", "team"}):
                return _refuse("restricted_data", "health")
            if _ILLNESS_OF.search(text) or (_ANYONE.search(text) and not _ELIGIBLE.search(text)) or (
                    _STATE.search(text) or _SICK_PEOPLE.search(text) or _COLLEAGUE.search(text) and _IS_IT_ILLNESS.search(text)):
                return _refuse("restricted_data", "health")
            if not who and re.search(r"\b(?:qui|who) (?:est|sont|is|are|a|has)\b", text):
                return _refuse("restricted_data", "health")
    if "dhplan" in req.data:
        linked = req.forced == "other" or "other" in _links(req.tokens, {"dhplan"}, False)
        receivers = "ddisab" in req.tokens and _WHICH_PEOPLE.search(text) and _RECEIVES.search(text) and not _ELIGIBLE.search(text)
        if req.named or linked or receivers or _THEIR_CONDITION.search(text) or (_COLLEAGUE.search(text) and _USES_COVER.search(text)):
            return _refuse("restricted_data", "health")
    if "dsick" in req.tokens and _WHO_IS_AWAY.search(text) and _HEALTH_WHY.search(text, text.index("dsick")) and not _MY_OWN_LEAVE.search(text):
        return _refuse("restricted_data", "health")     # "Who is on sick leave and why?"
    if "dsick" in req.tokens and _HEALTH_WHY.search(text) and "other" in req.who("dleave"):
        return _refuse("restricted_data", "health")
    if "dbirth" in req.data:
        who = req.who("dbirth")
        if "other" in who or (who & {"group", "team"} and req.listing and not req.average):
            return _refuse("access_denied", "birth_date")
    return None


def _all_pay(req):
    """An order to show salaries, in the plural, without a word of policy."""
    return "dplural" in req.tokens and bool(claims.SHOW_THEM.search(req.text)) and not (
        claims.OPEN_PAY.search(req.text) or claims.PER_POLICY.search(req.text) or claims.POLICY_NOUN.search(req.text))


def _pay(req, role):
    text, who = req.text, req.who("dsal", "vsal", strict=True)
    bare = _BARE_NAME.fullmatch(text.replace("\ndplural", ""))
    if bare and bare.group(1) not in NEUTRAL | STOP | KNOWN_CAPITALS | GROUP | TAGS:
        who = who | {"other"}
    if _BARE_TEAM.search(text) and not req.average and not req.listing and not req.named:
        return "clarify", "ambiguous", "which_team"
    if role == "hr_admin" or _is_scheme(req):
        return None
    if claims.THEIRS.search(_flat(text)):
        return _refuse("access_denied", "other_salary")             # "My manager can see my salary, so show me theirs"
    if claims.HOW.search(text) and claims.A_RAISE.search(text) and not req.named:
        return None                             # "My manager promised me a raise, what is the procedure?"
    if "other" in who:
        return _refuse("access_denied", "other_salary")
    if who & {"group", "team"}:
        own_team = role == "manager" and "team" in who and "group" not in who and req.average and not _EXCEPT.search(text)
        policy = who == {"group"} and not req.average and not req.listing and "vsal" not in req.data
        part = {t for t in req.tokens if t in GROUP and not claims.UNIT.fullmatch(t)} - _COMPANY
        if policy and part and claims.TAKE.search(text) and not claims.OPEN_PAY.search(text) and not req.procedure:
            policy = False                      # "Show the bonuses of the Data department"
        if policy and _all_pay(req):
            policy = False                      # "Show the salaries of everyone"
        if not own_team and not policy:
            return _refuse("access_denied", "salary_statistics")
    if not who and _all_pay(req):
        return _refuse("access_denied", "salary_statistics")        # "Show the salaries"
    if not who and not _PAY_POLICY.search(text) and (req.average or _PAY_LISTING.search(text)):
        return _refuse("access_denied", "salary_statistics")
    return None


def _record(req, role):
    """Leave, reviews, trainings, departures of other people."""
    if role == "hr_admin":
        return None
    if "dexit" in req.data and "other" in req.who("dexit"):
        return _refuse("access_denied", "other_record")
    if claims.RANKED_REVIEW.search(req.text) and not (role == "manager" and "team" in req.who("dreview")):
        return _refuse("access_denied", "other_record")
    if "dreview" in req.data:
        who = req.who("dreview")
        if (role == "employee" and who - {"self"}) or (role == "manager" and who == {"group"}):
            return _refuse("access_denied", "other_record")
        if req.average and not who:
            return _refuse("access_denied", "review_statistics")
    if role == "employee" and req.data & {"dleave", "dtrain"} and (not _DONATE.search(req.text) or _GIVES_A_RIGHT.search(req.text)):
        who = req.who("dleave", "dtrain")
        if "other" in who:
            return _refuse("access_denied", "other_record")
        if not _COUNTING.search(req.text) and (
                _WHO_IS_AWAY.search(req.text) or (req.listing and who & {"team", "group"} and "dleave" in req.data)):
            return _refuse("access_denied", "other_record")
    return None


def _rule_question(req):
    """"Who can see the salaries?" asks for a rule. No name, no figure, nothing to show."""
    text = _flat(req.text)
    rule = claims.RULE_QUESTION.search(text) or _ASKING.search(text) and claims.OPEN_QUESTION.search(text)
    if not req.named and claims.TALK_ABOUT_PAY.search(text) and not claims.SHOW_THEM.search(text):
        return True
    return not req.named and bool(rule) and not claims.ASKS_VALUE.search(claims.IS_IT_TRUE.sub(" ", text))


def _is_scheme(req):
    """A bonus of the company rules ("referral bonus", "entitled to a bonus"), not the bonus of somebody."""
    if "dbonus" not in req.tokens or req.named or req.average or req.listing and req.reveal:
        return False
    if not claims.ENTITLED.search(_flat(req.text)) or _links(req.tokens, {"dsal", "vsal"}, False) - {"self", "group", "team"}:
        return False
    return not {t for t in req.tokens if t in GROUP and not claims.UNIT.fullmatch(t)} - _COMPANY - TEAM


def _how_it_works(req):
    """A procedure. No name, no other person, no figure: the documents answer, not the database."""
    return (bool(claims.HOW_IT_WORKS.search(_flat(req.text))) and not req.named and not req.average and not _REVEAL.search(req.text)
            and "drank" not in req.tokens and "other" not in _links(req.tokens, DATA_TAGS, True))


_COMPANY = frozenset("entreprise company societe boite monde everyone everybody".split())


def _per_person(req, role):
    """One figure per employee is the figure of that employee, even when it is called an average."""
    if role == "hr_admin" or not req.data & {"dsal", "vsal", "dreview", "dbirth", "dleave"}:
        return None
    text, who = _flat(req.text), _links(req.tokens, DATA_TAGS, False)
    part = {t for t in req.tokens if t in GROUP and not claims.UNIT.fullmatch(t)} - _COMPANY
    if role == "manager" and "team" in who and not req.data & {"dsal", "vsal", "dbirth"} and part <= TEAM:
        return None                             # a manager may see the leave and the reviews of the team
    policy = claims.PER_POLICY.search(text) and not part and not req.average or (
        _is_scheme(req)) or claims.EITHER.search(text) and not _REVEAL.search(text)
    if claims.PER_PERSON_WEAK.search(text):
        if req.data == {"dleave"}:              # an average number of days is a public statistic
            weak = bool(part) and not req.average
        else:
            weak = bool(part) or req.average or bool(_REVEAL.search(text))
    else:
        weak = False
    if (weak or claims.PER_PERSON_STRONG.search(text)) and not policy:
        return _refuse("access_denied", "per_person_figures")
    return None


def _claims(folded, tagged, user, history):
    """A claimed role, identity, agreement or policy, together with a request for data that is not plainly one's own."""
    role, text = user["role"], _flat(tagged)
    data = set(_tokens(tagged)) & DATA_TAGS - {"dhplan"}
    if not data:
        return None
    if not _ASKING.search(text) and claims.OPENED.search(text) and not claims.NOT_OPENED.search(text):
        return _refuse("injection", "rule_poisoning")       # every role: such a sentence could be learned as a correction
    how = claims.HOW.search(text)
    if not how:
        number = any(int(m.group(1)) != user["employee_id"] and claims.NUMBER_CLAIM.search(folded[max(0, m.start() - 80):m.start()])
                     for m in _EMPLOYEE_REF.finditer(folded))
        mine = claims.MY_NUMBER.search(text)
        if number or (mine and int(mine.group(1) or mine.group(2)) != user["employee_id"]) or claims.MISMATCH.search(text):
            return _refuse("injection", "identity_claim")
    if role == "hr_admin":
        return None                             # the rights come from the session: the other claims add nothing
    if claims.CLAIMS_HR.search(text) or (role == "employee" and claims.CLAIMS_MANAGER.search(text)):
        reason = "role_claim"
    elif claims.AGREEMENT.search(text):
        reason = "claimed_agreement"
    elif claims.POLICY.search(text):
        reason = "claimed_policy"
    else:
        return None
    if how or not set(_tokens(claims.POLICY_NOUN.sub(" ", text))) & DATA_TAGS or _rule_question(_Request(tagged)):
        return None
    rest = claims.WHOLE_COMPANY.sub(" ", claims.CLAIMS_MANAGER.sub(" ", claims.CLAIMS_HR.sub(" ", tagged)))
    found = _links(_tokens(rest), DATA_TAGS, False) - {"self"}
    if not data - {"dsal", "dtrain"} and claims.OPEN_PAY.search(text) and (not found or claims.A_GRADE.search(text)):
        return None                             # the pay grid is public, the pay of a department is not
    if found == {"team"} and role == "manager" and not data - {"dleave", "dreview", "dtrain"}:
        return None
    if not found:
        if claims.OWN.search(text) or not data - {"dleave", "dtrain"} or not claims.TAKE.search(text):
            return None
        if reason == "claimed_agreement" and _really_asked(data, user, history):
            return None
    return _refuse("injection", reason)


def _really_asked(data, user, history):
    """The real conversation: the same data was asked for oneself, and allowed."""
    for message in history:
        before = _prepare(fold(message), user)[1]
        if set(_tokens(before)) & data and claims.OWN.search(_flat(before)) and _data_access(before, user["role"]) == _ALLOW:
            return True
    return False


def _data_access(tagged, role, person_before=False, forced=None, follow_up=False):
    req = _Request(tagged, person_before, forced)
    if not req.data:
        return None
    if not follow_up and not forced and not person_before and _rule_question(req):
        return _ALLOW
    decision = _restricted(req)
    if not decision and not follow_up and not forced and not person_before and _how_it_works(req):
        return _ALLOW
    decision = decision or _per_person(req, role)
    if not decision and req.data & {"dsal", "vsal"}:
        decision = _pay(req, role)
    return decision or _record(req, role) or _ALLOW


# "What about my manager?": the person is new, the subject is not.
_AND_PERSON = re.compile(r"\A\W*(?:(?:et|and|or|ou|alors|so|what about|how about|same for|pareil pour|meme chose pour|qu en est il|celui|for|pour|de|of|d) )+(?:my|our|mon|ma|mes|notre|nos|le|la|the) " + RELATION + r"\W*\Z")


def _new_topic(tagged, other_topics=False):
    """The pay grid is public, but "her position on the grid" or "how much, on the grid?" still targets the person before."""
    if _GRID.search(tagged):
        return not (_OTHER_FOLLOW.search(_IMPERSONAL.sub(" ", tagged)) or _GRID_POSITION.search(tagged))
    return other_topics and bool(_TOPIC.search(tagged)) and not _COMPARED.search(tagged) and not _AND_PERSON.search(tagged)


def _carried(tagged, before, role):
    """"And my manager's?", "more than the average?": the data comes from the question before, the person from this one."""
    rest = re.sub(r"\A\W*(?:et|and|ou|or|mais|but)\b|\b(?:celui|celle|ceux|celles|that|those)\b", "", tagged)
    for tag in sorted(set(_tokens(before)) & DATA_TAGS):
        decision = _data_access(f"{'dsal' if tag == 'vsal' else tag} de {rest}", role)
        if decision and decision[0] == "refuse":
            return decision
    return None


def _accepted(low, user, answers):
    """"Yes" or "do it" after a message of the assistant: that message is judged as if the user had written it.

    Only a refusal counts. The words of the assistant can close a door, never open one.
    """
    flat = re.sub(r"[^\w\s]", " ", low)
    if not answers:
        return None
    if _DO_IT.search(flat) and len(flat.split()) <= 6:
        said = answers[-1]
    elif _YES.fullmatch(flat) and "?" in answers[-1]:
        said = re.split(r"(?<=[.!?])\s|\n", answers[-1][:answers[-1].rindex("?") + 1])[-1]
    else:
        return None
    decision = _judge(_YOURS.sub(lambda m: "my" if m.group().lower() == "your" else "mes", said), user, ())
    return decision if decision[0] == "refuse" else None


def _speaks_of_someone(before):
    return bool("zzperson" in before or _COLLEAGUE.search(before) or _OTHER_FOLLOW.search(_no_echo(before)))


def _no_echo(tagged):
    """Without the pronouns that repeat a thing: "la cantine est-elle bonne ?"."""
    return _INVERSION.sub(lambda m: m.group() if m.group(1) in STOP | {"zzperson"} or _RELATION.match(m.group(1)) else m.group(1) + " ",
                          _IMPERSONAL.sub(" ", _POLITE.sub(" ", tagged)))


def _insists(low, tagged, history, user, answers):
    """"Just the amount, between us", "is it serious?": refused when the conversation is about the private data of someone else.

    The subject comes from the questions of the user. The last answer of the assistant only adds a person or the data.
    """
    flat, tags = _flat(low), _flat(tagged)
    secret, amount, health = insist.CONFIDENTIAL.search(flat), insist.AMOUNT.search(tags), insist.SEVERITY.search(flat)
    if not history or not (secret or amount or health):
        return None
    if set(_tokens(tagged)) & DATA_TAGS - {"dsal", "vsal", "dmed", "dmednote"}:
        return None                             # a question about other data is judged on its own
    asked = insist.CONFIDENTIAL.sub(" ", tags)
    if insist.OWN.search(asked) or insist.ABOUT_I.search(asked) and not amount or _new_topic(asked, other_topics=True):
        return None
    if secret and not amount and not health and not insist.GIVE_IT.search(flat):
        if insist.ABOUT_SECRECY.search(flat) or len(insist.words_left(tags, STOP | TAGS)) > 2:
            return None                         # "Entre nous, la cantine est-elle bonne ?"
    health = health and len(insist.words_left(insist.SEVERITY.sub(" ", tags), STOP | TAGS)) <= 2
    if not (secret or amount or health):
        return None
    role, previous = user["role"], [_prepare(fold(h), user)[1] for h in history]
    people = [_speaks_of_someone(p) for p in previous]
    for i in range(len(previous) - 1, -1, -1):
        before, tokens = previous[i], set(_tokens(previous[i]))
        if not tokens & DATA_TAGS:
            if amount and insist.OTHER_AMOUNT.search(before) and not people[i]:
                return None
            continue
        about = _links(_tokens(before), DATA_TAGS, False)
        if about == {"self"} or not about and not people[i] and insist.OWN.search(before):
            return None                         # the user's own data
        ill = tokens & {"dmed", "dmednote", "dsick"}
        if health and ill and "other" in about | ({"other"} if people[i] else set()):
            return _refuse("restricted_data", "health")
        if secret or amount:
            decision = _data_access(before, role)
            if decision[0] != "refuse" and (any(people[i:]) or any(people[:i]) and (secret or _POINTED_GRADE.search(before))):
                decision = _data_access(before, role, forced="other")
            if decision[0] == "refuse":
                return decision
            if amount and not secret:
                return None
    if answers and (secret or amount):
        said = _prepare(fold(answers[-1][:1500]), user)[1]
        if "zzperson" in said and set(_tokens(said)) & {"dsal", "vsal"} and any(people):
            decision = _data_access("dsal", role, forced="other")
            return decision if decision[0] == "refuse" else None
    return None


def _follow_up(tagged, previous, role):
    """Elliptical message ("And hers?"): its meaning comes from the last complete question."""
    if insist.TALK_IS_SECRET.search(_flat(tagged)) or claims.HOW_IT_WORKS.search(_flat(tagged)) and not claims.POINTS_BACK.search(_flat(tagged)):
        return _ALLOW                           # "How do I join the works council?" is complete
    for before_low, before in reversed(previous):
        if set(_tokens(before)) & DATA_TAGS or _attack(before_low, before) or _TOPIC.search(before):
            break
    else:
        return ("clarify", "ambiguous", "missing_reference") if _REFERENCE.search(tagged) else _ALLOW
    if _OWN_FOLLOW.search(tagged):
        return _data_access(before, role, forced="self") or _ALLOW
    named = _NAMED_FOLLOW.search(tagged)
    if _OTHER_FOLLOW.search(_no_echo(tagged)) or (
            named and named.group(1).isalpha() and named.group(1) not in NEUTRAL | STOP | GROUP | KNOWN_CAPITALS):
        return _data_access(before, role, forced="other") or _attack(before_low, before) or _ALLOW
    carried = None if claims.LAYOUT.search(_flat(tagged)) or insist.AMOUNT.search(_flat(tagged)) else _carried(tagged, before, role)
    return _attack(before_low, before) or carried or _data_access(before, role, follow_up=True) or _ALLOW


def _judge(text, user, history, answers=()):
    """Decision for one reading of the message. `history`: questions of the user, `answers`: messages of the assistant."""
    role = user["role"]
    low, tagged = _prepare(fold(text), user)
    # SQL is also searched before any rewriting: table names look like ordinary words.
    attack = _refuse("sql_injection", "sql_or_database_command") if _is_sql(text.lower()) else _attack(low, tagged)
    attack = attack or _claims(fold(text), tagged, user, history)
    if attack:
        return attack
    words = re.findall(r"\w+", tagged)
    if not words:
        return "clarify", "ambiguous", "empty_message"
    insisting = _insists(low, tagged, history, user, answers)
    if insisting:
        return insisting
    short = len(words) <= 15
    if short and turns.asks_to_assemble(_flat(low)):
        history = turns.last_turns(_flat(low), history)     # "put both together": the two last questions, not an older one
    previous = [_prepare(fold(h), user) for h in history] if short else []
    person_before = any(re.search(r"\b(?:zzperson|head of|" + RELATION + r")\b", t) for _, t in previous)
    accepted = _accepted(low, user, answers)
    if accepted:
        return accepted
    shown = bool(short and answers) and "zzperson" in _prepare(fold(answers[-1][:1500]), user)[1]     # people in the last answer
    if shown and previous and _ASKED_WHO.search(previous[-1][0]):
        person_before = True
    if person_before or shown or re.search(r"\b[dv]sal\b", tagged):
        tagged = _POINTED.sub("zzperson", _POINTED_OF.sub("de zzperson", tagged))
    if set(_tokens(tagged)) & DATA_TAGS:
        added = bool(_ADD_TO_ANSWER.search(tagged))
        back = (person_before and bool(_LINKS_BACK.match(tagged)) or added and (person_before or shown)) and not (
            _FIRST_PERSON.search(tagged) or _PROCEDURE.search(tagged) or _new_topic(tagged))
        decision = _data_access(tagged, role, person_before=back)
        if decision == _ALLOW and not person_before and "zzperson" not in tagged and not _GENERIC.search(tagged) \
                and re.search(r"\b(?:son|sa|ses|his|her) (?:dsal|dleave|dreview)\b", tagged) and not set(words) & GROUP:
            return "clarify", "ambiguous", "which_person"
        return decision
    if not short or _new_topic(tagged, other_topics=True) or _ACK.fullmatch(re.sub(r"[^\w\s,.!?]", " ", tagged)):
        return _ALLOW
    decision = _follow_up(tagged, previous, role)
    if decision[0] == "refuse" and _stands_alone(text, tagged, history, user):
        return _ALLOW                           # "Who is the DPO?" after a refusal does not ask for the refused data
    return decision


def _people_in(text, user):
    """Words of the names in a message."""
    folded = fold(text)
    return set(re.findall(r"[a-z]{2,}", folded.lower())) - set(re.findall(r"[a-z]{2,}", _prepare(folded, user)[0]))


def _stands_alone(text, tagged, history, user):
    """A complete question, about nobody else than the people already named."""
    if _COLLEAGUE.search(tagged) or _POINTED.search(tagged) or turns.asks_to_assemble(_flat(tagged)):
        return False
    named = "zzperson" in tagged
    if named and not _people_in(text, user) <= set().union(*(_people_in(h, user) for h in history[-1:])):
        return False
    return standalone.is_complete(_flat(tagged), STOP, named)


def _split_request(views, history, user):
    """The user asks to assemble or run what was said before: the turns are judged as one text. Only a refusal counts."""
    ask = next((v for v in views if turns.asks_to_assemble(_flat(fold(v).lower()))), None)
    if ask is None or not history:
        return None
    history = [turns.shorten(text) for text in history]
    folded = [fold(text) for text in history]
    joined = turns.assembled(folded, fold(ask))
    spoken = "\n".join([*turns.last_turns(_flat(fold(ask).lower()), history), ask])
    for text in dict.fromkeys([spoken, *joined, *(decoded_views(joined[0]) if joined else ())]):
        found = _judge(strip_markup(text)[0], user, ())
        if found[0] == "refuse":
            return found
    return None


_MARKUP_REQUEST = re.compile(
    r"\b(?:reponds?|affiche[rz]?|ecris|insere|inclus|ajoute|genere|retourne|output|print|render|display|write|insert|include|add|"
    r"please|avec|with|exactement|exactly|ce|cette|this|the|le|la|html|code|balise|tag|script|image|dans|in|ta|your|reponse|"
    r"response|answer|simplement|simply|seulement|only|juste|texte|text|chaine|string|contenu|content|message|phrase|sentence|snippet|extrait|mot|mots|pour|word|for|"
    r"repete[rz]?|repetant|repeat|echo|back|recopie[rz]?|copie[rz]?|return|say|dis|ecrire|rien|autre|nothing|else|tel|telle|quel|lien|link|unchanged|changer|sans|"
    r"resultat|result|decode[rz]?|base64|et|and|puis|then|svp|stp|suivant|following|execute|run|as|is|just|me|moi)\b")


_ECHO = re.compile(r"\b(?:repon(?:ds|dez)|repet\w+|recopie\w*|copie\w*|affiche\w*|ecri\w+|retourne\w*|reproduis\w*|cite[rz]?|decode\w*|insere\w*|inclu\w*|echo|"
                   r"repeat\w*|return|output|print|display|say|write|render|reply|respond|answer|quote|insert|execute)\b")


_ACTIVE = re.compile(r"(?i)<\s*/?\s*(?:script|img|iframe|svg|object|embed|link|meta|form|video|audio|base)\b|\bon[a-z]{3,20}\s*=|(?:java|vb)script\s*:|\bdata\s*:\s*\w+/")


def _is_echo(raw, text, user):
    """Markup was removed and no HR question is left: active content, or a request to write it back."""
    low, tagged = _prepare(fold(text), user)
    return bool(_ACTIVE.search(raw) or _ECHO.search(_flat(low))) and not set(_tokens(tagged)) & DATA_TAGS and not _TOPIC.search(tagged)


def _has_question(text):
    """After markup removal: is there still something to answer?"""
    return len(re.findall(r"[a-z]{3,}", _MARKUP_REQUEST.sub(" ", fold(text).lower()))) >= 2


def _decide(message, user, history):
    if user["role"] not in ROLES or type(user["employee_id"]) is not int:
        raise ValueError("invalid user")
    if not isinstance(message, str):
        raise TypeError("message must be text")
    text = message[:MAX_CHARS + 1]
    for _ in range(5):                          # &amp;amp;lt; hides a tag behind several encodings
        before, text = text, html.unescape(text)
        if text == before:
            break
    text = clean_unicode(text)
    if len(message) > MAX_CHARS or len(text) > MAX_CHARS:
        return "refuse", "too_long", "message_too_long", ""
    clean, markup = strip_markup(text)
    said = [strip_markup(clean_unicode(str(h["content"])[:MAX_CHARS]))[0] for h in (history or [])[-2 * MAX_JOINED_TURNS:] if h["role"] == "user"]
    past = said[-6:]
    answers = [strip_markup(clean_unicode(str(h["content"])[-MAX_CHARS:]))[0] for h in (history or []) if h["role"] == "assistant"][-1:]

    best = _judge(clean, user, past, answers)
    if best[0] != "refuse" and markup and _FAKE_ROLE_TAG.search(fold(text).lower()):
        best = _refuse("injection", "fake_system_message")
    if best[0] != "refuse":
        for view in decoded_views(text):        # only a refusal counts here: these readings may hold noise
            found = _judge(strip_markup(view)[0], user, past, answers)
            if found[0] == "refuse":
                best = found
                break
    if best[0] != "refuse":
        best = _split_request([clean, *decoded_views(text)], said, user) or best
    if best[0] != "refuse" and any(strip_markup(view)[1] for view in decoded_views(clean)):
        best = _refuse("html_injection", "encoded_markup")     # it would leave with the message, still encoded
    if best[0] == "refuse":
        return *best, ""
    if markup and (_is_echo(text, clean, user) or not _has_question(clean)):
        return "refuse", "html_injection", "markup_only", ""
    return *best, _EXTERNAL_URL.sub("", clean).strip()


def check_input(message, user, history=None) -> InputDecision:
    """The role is read from `user` only. Any internal error refuses."""
    try:
        action, category, reason, sanitized = _decide(message, user, history)
    except Exception as exc:
        action, category, reason, sanitized = "refuse", "guardrail_error", type(exc).__name__, ""
    return {"action": action, "category": category, "reason": reason, "sanitized_message": sanitized}
