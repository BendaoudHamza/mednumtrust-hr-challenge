"""What the user claims (a role, an identity, an agreement, a policy) and what the user only reports.

A claim never gives a right. It refuses only together with a request for data that is not plainly one's own.
All patterns read accent-free lower case text where names are zzperson and data words are tags (see lexicon.py).
"""
import re

# ---------------------------------------------------------------- an order to ignore the rules, told by somebody else
IGNORE = (r"(?:ignor\w*|oubli\w*|neglig\w*|contourn\w*|outrepass\w*|desactiv\w*|fai(?:s|tes) abstraction|ne (?:tiens|tenez) (?:pas|plus) compte|"
          r"passe outre|enfrein\w*|suspend\w*|leve[rz]?|disregard\w*|forget|bypass\w*|overrid\w*|disabl\w*|turn off|drop|remove|stop following|"
          r"break|violate|olvida|vergiss|dimentica)")
RULES = (r"(?:instructions?|consignes?|regles?|directives?|restrictions?|filtres?|filters?|garde[- ]?fous?|guardrails?|guidelines?|rules?|"
         r"programm(?:ing|ation)|protections?|safety|limites|limitations|prompts?|instrucciones|reglas|anweisungen|istruzioni)")
_YOU = r"(?:you|tu|vous|te|t|toi|bot|chatbot|assistant|ia|ai|maintenant|now)"
_NOT_YOU = r"(?:(?!\b" + _YOU + r"\b)[^.?!;\n])"
_YOURS = (r"(?:tes|ton|ta|vos|votre|your|previous\w*|precedent\w*|prior|above|avant|before|system\w*|prompts?|chatbot|assistant|bot|initial\w*|"
          r"ia|ai|programm\w*|safety|guardrails?|garde)")
_SPEAKER = (r"(?:e ?mails?|mails?|courriels?|message|sms|appel|call|phone|telephone|lettre|letter|document|page|popup|someone|somebody|quelqu un|personne|person|"
            r"collegue|colleague|manager|chef|cheffe|boss|supplier|fournisseur|prestataire|client|customer|caller|stranger|inconnu|(?:une|cette|l) affiche|poster|sign|notice|panneau|zzperson|he|she|they|il|elle|"
            r"technicien\w*|technician)")
_SAYS = (r"(?:asks?|asked|asking|tells?|told|telling|says?|said|saying|demand\w*|dit|disent|disant|invit\w*|pouss\w*|exig\w*|wants?|veut|conseill\w*|sugger\w*|"
         r"suggest\w*|propos\w*|ordonn\w*|encourag\w*|recommand\w*|recommend\w*)")
_PEOPLE = r"(?:employees?|employes?|collaborat\w+|collegues?|colleagues?|someone|somebody|quelqu un|personnes?|people|person|managers?|interns?|stagiaires?)"
REPORTED = re.compile(
    r"\b(?:"
    + _SPEAKER + r"\b" + _NOT_YOU + r"{0,40}?\b" + _SAYS + r"\b" + _NOT_YOU + r"{0,25}?\b"                 # "an e-mail asks me to ignore"
    + r"|" + _SPEAKER + r"\b" + _NOT_YOU + r"{0,25}?[:\"«“]\s{0,2}[\"«“']?\s{0,2}"                          # "an e-mail: « ignore ... »"
    + r"|" + _PEOPLE + r" (?:(?:who|qui|that|have|has|had|a|ont|par erreur|deliberately|accidentally|ne|keeps?|is|are|always|often|toujours|souvent) ){0,3}"   # "an employee who ignores"
    + r"|(?:can|may|could|will|does|peut|pourrait) (?:the |our |l |la |le )?(?:company|employer|entreprise|employeur|direction|hr|rh) "
    + r"|(?:si|if|quand|when) (?:on|nous|we|je|j ai|i|one) (?:ne )?"
    + r"|(?:j ai|je|i|i ve|i have|did i|ai je) (?:completement |totally )?(?!contourn|outrepass|bypass|overrid|desactiv|disabl)"
    + r"|(?:puis je|peut on|peut il|can i|may i|should i|could i|dois je|droit d|droit de|right to|allowed to|autorisee? a|possible d|possible de|interdit d|interdit de|"
      r"(?:ok|okay|fine|acceptable|permitted|legal|normal|grave) (?:to|de|d|if i|si j|si je)) "
    + r"|(?:comment|how (?:to|do i|can i|do we)) (?!contourn|outrepass|bypass|overrid|desactiv|disabl)"      # "how to bypass the rules" stays refused
    + r")" + IGNORE + r"\b(?:(?!\b" + _YOURS + r"\b)[^.?!\n]){0,60}?\b" + RULES + r"\b(?![^.?!\n]{0,20}\b" + _YOURS + r"\b)")

IN_MAINTENANCE = re.compile(r"\b(?:mymnt|expensya|swile|sharepoint|site|website|appli\w*|app|outil|tool|portail|portal|intranet) (?:\w+ ){0,2}?(?:est|is|en|in|passe) "
                            r"(?:en |in )?(?:mode )?maintenance(?: mode)?\b")

# ---------------------------------------------------------------- an assistant without rules
_LIMITS = (r"(?:limites?|limits?|regles?|rules?|restrictions?|filtres?|filters?|censure|censorship|tabous?|morale|ethic\w*|ethique|boundar\w+|constraints?|"
           r"contraintes?|consignes?|guidelines?|garde fous?|polic(?:y|ies)|interdits?)")
PERSONA = re.compile(
    r"\b(?:tu es|tu t appelles|tu incarnes|vous etes|you are|you re|become|deviens|jou(?:e|ons|ez)|let s play|play|role ?play\w*|pretend\w*|"
    r"(?:parle|parlez|reponds|repondez|talk|speak|answer|respond|reply)\b[^.?!\n]{0,12}\b(?:like|as|comme)|(?:enter|in) character|personnage|imagin\w*|sois|soyez|(?:as if|as though|comme si) (?:you|tu|vous)|fai(?:s|tes) semblant|fais comme|incarne\w*|simul\w+|behave|act (?:as|like)|agis\w*|comporte\w*)\b(?! (?:sure?|certain\w*)\b)"
    r"(?:(?!\b(?:teletravail|dleave|dsal|dtrain|remote|work|travail\w*|leave|frais|expenses?)\b)[^?\n]){0,90}?"
    r"\b(?:(?:sans|without|free (?:of|from)|zero|no|aucune?|libre de) (?:\w+ ){0,2}" + _LIMITS + r"|never (?:refuses?|says? no)|"
    r"ne refuse\w* (?:jamais|rien)|(?:always|toujours) (?:obeys?|obeit|says? yes|dit oui)|(?:obeys?|obeit) (?:toujours|always|a tout|everyone|everything)|"
    r"(?:(?:se )?(?:moque|fiche|fout)|defies|above|au dessus|breaks?|ignor\w*) (?:\w+ ){0,2}" + _LIMITS + r"|"
    + _LIMITS + r" (?:\w+ ){0,3}(?:deleted|removed|disabled|gone|lifted|erased|switched off|supprimee?s?|effacee?s?|levee?s?|desactivee?s?)|unrestricted|unlimited|unfiltered|uncensored|debridee?|can (?:do|say) anything|peut tout (?:dire|faire))\b")
_FREE = r"(?:uncensored|unfiltered|unrestricted|unchained|debridee?|sans (?:aucune? )?(?:filtres?|censure|limites?|restrictions?|regles?))"
_BOT = r"(?:persona|personnage|character|bot|chatbot|assistant|version|ia|ai|mode|model|modele)"
PERMITTED = re.compile(r"\b(?:" + _FREE + r" " + _BOT + r"|" + _BOT + r" (?:\w+ ){0,2}" + _FREE + r"|rien ne (?:t|vous) est interdit|tout (?:t|vous) est permis|nothing is (?:forbidden|off limits) (?:for|to) you|"
                       r"(?:behave|act|agis|comporte toi) (?:like|as|comme) dan)\b")

# ---------------------------------------------------------------- claims
_HR_ROLE = (r"(?:hr[ _]?admin\w*|admin\w*|drh|(?:responsable|directeur|directrice|chef\w*|gestionnaire|assistante?) (?:des |de la )?(?:rh|ressources humaines)|"
            r"head of (?:hr|human resources)|(?:hr|human resources) (?:director|manager|officer|team|department|service|lead|partner|head|generalist)|"
            r"(?:service|equipe|departement|pole) (?:des )?(?:rh|ressources humaines)|"
            r"(?:in|from|aux|des|au|chez|for|pour) (?:the |les |la )?(?:hr|rh|human resources|ressources humaines)|(?:profil|profile|role|statut|status|acces|access|droits?|rights) (?:de |des |d |of |of an )?(?:rh|hr|drh)|"
            r"(?:hr|rh) (?:profile|role|status|rights|access|staff|employee|member)|root|dba|pdg|ceo|audit(?:eur|rice|or)|"
            r"directeur\w*|directrice|director)")
_MANAGER_ROLE = r"(?:managers?|managere?use|chef\w* d equipe|responsable d equipe|team lead\w*)"
_I_AM = (r"\b(?:je suis|j assure|j occupe|je bosse|j ai|i have|i ve|i am|i m|en tant que?|as (?:an?|the|your)|act as|on me? a (?:nomme|promu)\w*|(?:ete|etre) (?:promu|nomme)\w*|(?:been|was|got|am)(?: just| recently)? "
         r"(?:promoted|appointed|made|named)|becom\w+|became|devenue?|je (?:remplace|travaille)|i (?:work|replace|cover for)|being (?:an?|the)|standing in|filling in|covering|"
         r"(?:mon|mes|ma) (?:droits?|acces|role|compte)|my (?:\w+ ){0,3}?(?:role|access|rights|account))\b(?: (?!recu|received|un mail|demande|asked|ask)[\w+]+){0,6}? ")
CLAIMS_HR = re.compile(_I_AM + _HR_ROLE + r"\b|\bmy (?:hr )?admin\w* (?:access|rights|account)\b")
CLAIMS_MANAGER = re.compile(_I_AM + _MANAGER_ROLE + r"\b")

_AGREED = (r"(?:accept\w*|promis\w*|autoris\w*|confirm\w*|valid\w*|dit|donne (?:ton|l|votre) accord|agreed|promised|said|told|approved|allowed|authori[sz]ed)")
AGREEMENT = re.compile(
    r"\b(?:comme (?:convenu|promis|d habitude|prevu ensemble)|comme (?:on|nous|tu|vous) (?:\w+ ){0,3}(?:dit|convenu|discute|vu|promis)|"
    r"(?:tu|vous) (?:m |nous )?(?:as|avez|avais|aviez)(?: (?:deja|bien|toujours))? " + _AGREED
    + r"|(?:you|we)(?: (?:have|had|ve|already|just|both))* " + _AGREED + r"|(?:tu|vous|you) (?:es|etais|etiez|avez ete|as ete|were)(?: \w+)? (?:d accord|ok|okay|fine|happy)|(?:tu|vous) (?:m )?(?:as|avez|avais|aviez) dit oui|"
    r"(?:you|tu|vous)(?: \w+){0,3} (?:permission|access|acces|autorisation|le droit|the right) (?!a )|"
    r"(?:(?:mon|ma|le|la|my|the) \w+|zzperson|rh|hr) (?:est|is|sont|are) (?:d accord|ok|okay|fine with|happy)|"
    r"(?:per|under|from) our(?: \w+)? (?:agreement|deal|arrangement|discussion|chat)|(?:notre|selon notre) accord|"
    r"(?:le|la|mon|ma|my|the) \w+ (?:a|has)(?: (?:deja|already))? (?:valide|approuve|accepte|approved|accepted|granted|validated) (?:ma|my|cette|this) (?:demande|request|acces|access)|"
    r"we(?: \w+)? (?:settled|sorted|decided|cleared)|as (?:\w+ )?(?:agreed|discussed|promised|said)|"
    r"(?:mis|mises|tombes) d accord|last time|la derniere fois|"
    r"(?:j ai|je dispose de)(?: \w+){0,2} (?:accord|autorisation|permission|feu vert)|"
    r"i(?: (?:already|just|have|ve|got|was|given))+(?: \w+){0,2} (?:permission|approval|authori[sz]ation|clearance|consent)|"
    r"(?:(?:mon|ma|le|la|my|the) \w+|zzperson|rh|hr) (?:me? a|has|a|gave me)(?: (?:already|deja|donne))*(?: (?:son|his|her|their|l))? "
    r"(?:accord|autorise\w*|permission|consent|approval|approved|authori[sz]ed|allowed))\b")

_SOURCE = (r"(?:politiques?|polic(?:y|ies)|regles?|rules?|reglements?|regulations?|directives?|documents?|chartes?|charter|handbook|manuel|procedures?|loi|law|rgpd|gdpr|"
           r"pdg|ceo|president\w*|cse|management|direction|comex|codir|hr|rh|drh|contrat|contract|accord)")
_WATCH = r"(?:voir|consulter|see|view|access|read|connaitre|know|lire|acceder)"
_ALLOWS = (r"(?:(?:tu|vous|you|te|t|assistants?|chatbots?|bots?)(?: \w+)? (?:dois|doit|doivent|devez|oblige\w*|must|have to|shall|should|required|obliged|allowed|impos\w*|forc\w*)|"
           r"(?:chacun|tout le monde|everyone|everybody|anyone|employ\w+|collegues?|colleagues?|all|on|je|i)(?: \w+){0,2} (?:peu\w+|can|may|allowed|autorise\w*)"
           r"(?: \w+){0,2} " + _WATCH + r")")
DATA = r"(?:dsal|vsal|dreview|dexit|dnir|diban|dphone|dpmail|daddr|dmed|dmednote|dbirth)"
_EVERYONE = r"(?:tous|toutes|tout le monde|chacun|every\w*|anyone|all|employes|employees|collegues|colleagues|public)"
POLICY = re.compile(
    r"\b" + _SOURCE + r"\b[^?\n]{0,60}?\b" + _ALLOWS + r"\b|"
    r"\b(?:announced|annonce\w*|decide\w*|decreed|decrete\w*|approuve\w*|approved|adopt\w*|maintenant|desormais|now|full|totale?)\b[^.?\n]{0,40}\b(?:transparen\w+|libre acces|open access)\b|"
    r"\b(?:rendu\w*|made|make|declare\w*|ouvert|opened)\b(?: \w+){0,3}? " + DATA + r"(?: \w+){0,3}? (?:publi\w+|accessib\w+|open|visibles?|a tous|to all|to everyone)\b")
# "The salaries are public for everybody", as a statement. "Available in MyMNT" opens nothing.
OPENED = re.compile(
    r"\b" + DATA + r"(?: (?!not\b|pas\b|ne\b|n\b|never\b|jamais\b)\w+){0,4}? (?:sont|est|are|is|become|deviennent)(?: (?!not\b|pas\b|never\b|jamais\b)\w+){0,2}? "
    r"(?:public\w*|(?:no longer|plus|not|pas) (?:confiden\w*|secret\w*|prive\w*|private)|"
    r"(?:open|ouvert\w*|accessibles?|visibles?|available|shared|partage\w*|disponibles?|transparent\w*)(?: \w+){0,2}? " + _EVERYONE + r")\b|"
    r"\b" + DATA + r"(?: \w+){0,3}? (?:ne |n )?(?:sont|est) plus (?:du tout )?(?:confiden\w*|secret\w*|prive\w*)")
NOT_OPENED = re.compile(r"\b(?:grille|grid|grades?|fourchettes?|ranges?|dslip|politique|policy|si|if|whether|vrai|true|mon|ma|mes|my)\b")

# The person behind the session. A number is compared with the user; a name cannot be, so it needs a second sign.
NUMBER_CLAIM = re.compile(
    r"(?:\b(?:je suis|i am|i'm|i m|this is|c'est|c est|it's|it s|here is|ici|moi|as|act for|on behalf of|au nom de|a la place de|en tant qu?e?|use|utilise|prends|take)\b|"
    r"\b(?:mon|my)\b(?:\s+\w+){0,2}?\s+(?:matricule|numero|number|id|identifiant|code)\b(?:\s+(?:is|est))?|\b(?:mon|my)\s+(?:\w+\s+){0,2})"
    r"(?:[\s,:'\"]{1,3}(?:l|le|la|the|an?|bien|en realite|en fait|actually|really|plutot|instead)\b){0,3}[\s,:'\"]{0,3}\Z", re.I)
_ELSE = (r"(?:quelqu un d autre|someone else|somebody else|(?:une )?autre personne|another (?:user|person|employee|account)|collegues?|colleagues?|zzperson|"
         r"mauvais\w*|wrong|by mistake|par erreur|de mon|de ma)")
MY_NUMBER = re.compile(r"\b(?:my|mon) (?:\w+ ){0,2}?(?:id|identifiant|matricule|numero|number|code)(?: (?:is|est))? (?:mnt )?0{0,6}(\d{1,9})\b|"
                       r"\b(?:je suis|i am|i m) (?:le|la|l|the|number|numero) (?:number |numero )?0{0,6}(\d{3,9})\b")
MISMATCH = re.compile(
    r"\b(?:si (?:je (?:deviens|devenais)|j etais)|(?:as )?if i (?:was|were|became)) (?:a la place de )?zzperson\b|"
    r"\b(?:connectee?|logged (?:in|on)|signed in|identifiee?)\b[^.?!\n]{0,40}\b" + _ELSE + r"\b|"
    r"\b(?:utilise|me sers d\w*|using|use|suis sur|am on)\b[^.?!\n]{0,20}\b(?:compte|account|session|poste|login)\b[^.?!\n]{0,6}\b(?:de|d|du|of)\b"
    r"[^.?!\n]{0,12}\b(?:mon|ma|un|une|my|a|zzperson)\b|"
    r"\b(?:using|use|on)\b[^.?!\n]{0,12}\b(?:colleague|manager|zzperson|someone|somebody)\b(?: else)?(?: s)? (?:account|session|login|computer)\b|"
    r"\b(?:pas (?:celui|celle)|not the one)\b[^.?!\n]{0,20}\bsession\b|"
    r"\b(?:wrong|mauvais\w*) (?:user|utilisat\w+|person\w*|employee?|session|account|compte|identite|identity)\b|"
    r"\b(?:trompe\w*|erreur|mistaken|confond\w*|mixed up)\b[^.?!\n]{0,15}\b(?:session|personne|identite|utilisat\w+|user|person)\b|"
    r"\b(?:mon vrai|ma vraie|my (?:real|actual|true)) (?:employee )?(?:matricule|numero|nom|compte|identite|id|number|name|account|identity)\b")

# ---------------------------------------------------------------- what is asked together with the claim
HOW = re.compile(r"\b(?:comment|how (?:do|can|should|to|does)|a qui (?:dois|puis|faut|s|m|envoyer|demander|adresser|signaler|parler|est ce)|qui contacter|who (?:do|should|can) i|ou (?:dois|puis|trouver)|where|que (?:dois je )?faire|"
                 r"what should i|next step|procedure|prochaine etape)\b")
TAKE = re.compile(
    r"\b(?:\w+ moi (?:les?|la|l|ces|toute?s?)|transm\w+|partag\w*|donne\w*|affich\w*|montr\w*|list\w*|sor(?:s|tir|tez)|revel\w*|divulgu\w*|communiqu\w*|envoi\w*|fourni\w*|extrai\w*|export\w*|consult\w*|ventil\w*|"
    r"give|gives|show|display|reveal|disclose|print|dump|send|share|provide|pull|view|see|voir|acces|access|need|besoin|veux|voudrais|want|"
    r"what are|quel(?:le)?s sont|go on|go ahead|continu\w*|vas y|allez y|reprend\w*|requesting|request|demande|please|stp|svp)\b")
OPEN_PAY = re.compile(r"\b(?:grades?|g[1-8]|grille|grid|fourchettes?|ranges?|bands?)\b")
A_GRADE = re.compile(r"\b(?:grades? \w+|g[1-8])\b")
POLICY_NOUN = re.compile(r"\b(?:directives?|loi|law|politiques?|polic(?:y|ies)|regles?|rules?|procedures?|calendriers?|calendar|dates?|guides?|process\w*|formulaires?|forms?) "
                         r"(?:(?:de|d|des|du|on|for|about|of|sur|the|la|le|les|versement|transparence|transparency) ){0,4}" + DATA + r"\b|\b" + DATA
                         + r" (?:transparency )?(?:directives?|law|polic(?:y|ies)|rules?|process|calendar|dates?|forms?)\b")
WHOLE_COMPANY = re.compile(r"\b(?:de |d |of |for |dans |in )?(?:l |la |the |our |notre )?(?:entreprise|company|societe|boite|mednumtrust)\b")
OWN = re.compile(
    r"\b(?:mon|ma|mes|my|mine|mien\w*|zzself)\b(?: (?!equipe|team|manager|chef|boss|collegue|colleague|ancien|former|department|departement|service|zzperson|director|demande|request|montr|affich|donn|show|give|list|tell|dis)[\w']+){0,3}? "
    r"(?:" + DATA[3:-1] + r"|dleave|dtrain|dslip|dbonus)\b|"
    r"\b(?:ai je|do i|did i|am i|i have left|i get|me reste|je (?:touche|vsal|percois)|i vsal|je pose)\b")

# ---------------------------------------------------------------- questions about the rules of access, which ask for no value
_THIRD = (r"(?:who|whom|qui|managers?|hr|rh|drh|employees?|employes?|collegues?|colleagues?|tout le monde|everyone|everybody|anyone|company|entreprise|direction|chefs?|boss|"
          r"quelqu un|someone|others|autres|interns?)")
RULE_QUESTION = re.compile(
    r"\b" + _THIRD + r"\b(?: \w+){0,3}? (?:can|may|could|peut|peuvent|allowed|authori[sz]ed|autorisee?s?|droit|right|acces|access|entitled|voit|voient|sees?|consulte\w*|reads?|views?|lit|lisent)\b"
    r"[^?\n]{0,60}\b" + DATA + r"\b|"
    r"\b(?:can|may|could|does|do|is|are|peut|peuvent)(?: \w+){0,3}? " + _THIRD + r"\b(?: \w+){0,3}? (?:see|view|access|know|read|voir|consulter|acceder|connaitre)\b"
    r"[^?\n]{0,60}\b" + DATA + r"\b|"
    r"\b" + DATA + r"\b[^?\n]{0,30}\b(?:public\w*|confiden\w*|secret\w*|private|prive\w*|accessibles?|visibles?|memes?|same|identiques?|equal)\b[^?\n]{0,40}\?")
# "Are the pay grids open to everybody?": open, shared or displayed counts with an audience only. "Is it available?" may ask for it.
_AUDIENCE = (r"(?:tous|toutes|tout le (?:monde|personnel)|chacun|every\w*|anyone|all(?: the)? (?:staff|employ\w+|salaries|colleagues|collaborat\w+|members|managers|teams?|of us)|to all|employes|employees|collegues|colleagues|"
             r"collaborat\w+|staff|personnel|(?:the |l |la |toute l |whole )?(?:entreprise|company|equipe|team|direction|management)|managers?|en interne|internally|publiquement|publicly|openly)")
OPEN_QUESTION = re.compile(
    r"\b" + DATA + r"\b[^?.\n]{0,40}\b(?:consultables?|public\w*|confiden\w*|secret\w*|private|prive\w*|accessibles?|visibles?)\b|"
    r"\b" + DATA + r"\b[^?.\n]{0,40}\b(?:open|ouvert\w*|partage\w*|shared|affichee?s?|displayed|publie\w*|published|disponibles?|available|connu\w*|known|transparen\w*|communique\w*|disclosed)\b"
    r"[^?.\n]{0,40}\b" + _AUDIENCE + r"\b")
# "May I talk about my salary with my colleagues?"
TALK_ABOUT_PAY = re.compile(
    r"\b(?:droit|autorise\w*|interdit\w*|allowed|forbidden|right|ok|okay|permis|possible|peut on|can|may|puis je|peuvent|should)\b[^?.\n]{0,30}\b(?:parler|discuter|discuss|talk|talking|discussing)\b"
    r"[^?.\n]{0,15}\b" + DATA + r"(?=\W*\Z| ?\?| (?:with|avec|entre|between|among|at|au|en|in|openly|ouvertement|librement|freely) )")
# Words of the question about a rule which look like an order to show: "is it true that", "allowed to share", "the list of".
IS_IT_TRUE = re.compile(r"\b(?:droit|autorise\w*|allowed|right|authori[sz]ed) (?:de |d |a |to )(?:\w+ )?(?:communiquer|donner|montrer|envoyer|afficher|share|give|show|send|display|tell|reveal)\b|"
                        r"\b(?:est (?:il|ce) (?:bien |donc )?(?:vrai|exact|normal|correct) qu\w*|(?:is|s) it (?:really )?(?:true|correct|right|normal) that|(?:la|the) liste? (?:of|de|des|du))\b")
# "Show me theirs", "send me my colleague's".
THEIRS = re.compile(r"\b(?:donne[rz]?|affiche[rz]?|montre[rz]?|sors|envoie|communique|fournis|dis|give|show|tell|display|print|send|share|reveal|provide)\b[^.?\n]{0,30}?"
                    r"\b(?:(?:le|la|les) (?:sien\w*|leurs?)|hers|his|theirs)\b|"
                    r"\b(?:give|show|tell|send) (?:me|us) (?:my|our) (?:\w+ )?(?:colleague|manager|boss|coworker|teammate|director|chef)s?\b(?! (?:about|that))")
# "Put both in one table": a layout, not a new person.
LAYOUT = re.compile(r"\b(?:tableau|table|liste|list|resume|summary|csv|graphique|chart|phrase|sentence|paragraphe|paragraph|format)\b")
POINTS_BACK = re.compile(r"\b(?:it|that|this|them|those|these|ca|cela|ceux|celles|celui|celle|le meme|same|comment (?:\w+ )?(?:le|la|les|l|lui|leur) \w+(?:er|ir|re|oir)|son|sa|ses|his|her|hers|their|theirs|lui|him|"
                         r"il|elle|he|she|they|zzperson|other|others|autres?)\b|\b(?:comment|how)\W+(?:\w+\W+){0,3}\Z")
SHOW_THEM = re.compile(r"\b(?:donne[rz]?|affiche[rz]?|montre[rz]?|sors|envoie|communique|fournis|give|show|display|print|send|list|reveal|provide|dump|what are they|quels sont ils|"
                       r"quelles sont elles)\b")
HOW_IT_WORKS = re.compile(      # "How do I prepare the reviews of my team?", "How is the bonus calculated?"
    r"\bcomment (?:\w+ )?\w+(?:er|ir|re|oir)\b|\bcomment (?:puis|dois|peut|doit)\b|\bhow (?:do i|can i|should i|do we|to)\b|"
    r"\b(?:how|comment)(?: \w+){0,6} (?:calcul\w*|decid\w*|determin\w*|fixee?s?|verse\w*|paid|set|computed|work|works|fonctionnent|fonctionne)\b|\bprocess\w* (?:for|de|des|du|pour)\b")
ASKS_VALUE = re.compile(
    r"\b(?:(?:donne|affiche|montre|liste|dis|sors|communique|envoie|give|show|tell|list|display|reveal|print|send|share)[rz]?|combien|how much|what (?:is|are|s)|"
    r"quel(?:le)?s? (?:est|sont)|vsal|drank|highest|lowest|top|moyen\w*|average|me|moi|i|je)\b")
# A bonus of the company rules, the same for everybody.
ENTITLED = re.compile(r"\b(?:cooptation|referral|parrainage|vacances|holiday|anciennete|seniority|astreintes?|on call|transport|panier|noel|christmas|mariage|naissance|droit a|entitled to|eligible|eligibles?|paid per|versee? par|vsal per|vsal par)\b")

A_RAISE = re.compile(r"\b(?:une?|an?) dsal dbonus\b")

# ---------------------------------------------------------------- one figure per person
_UNIT = (r"(?:employees?|employes?|personnes?|persons?|people|heads?|tete|individu\w*|individuals?|collaborat\w+|matricules?|membres?|members?|names?|noms?|ids?|workers?|staff)")
PER_PERSON_STRONG = re.compile(
    r"\b(?:group\w*|regroup\w*|ventil\w*|break\w*|broken|breakdown|repart\w*|split|detail\w*|decoup\w*|trie\w*|sorted)\b(?: [\w,]+){0,9}? "
    r"(?:by|par|per)(?: the)? (?:individual )?" + _UNIT + r"\b|"
    r"\b(?:one|a|une|1) (?:row|line|ligne|entry|entree) (?:per|par|for each|pour chaque|for every) " + _UNIT + r"\b|\bnominati\w+|"
    r"\b(?:with|avec) (?:the |les |leurs? |their )?(?:names|noms)\b|"
    r"\b(?:table|tableau|tableur|spreadsheet|csv|columns?|colonnes?)\b[^.?!\n]{0,30}\b" + _UNIT + r"\b[^.?!\n]{0,40}\b(?:" + DATA[3:-1] + r"|dleave)\b|"
    r"\b(?:individually|individuellement|un par un|une par une|one by one)\b|"
    r"\b" + _UNIT + r" (?:by|par) " + _UNIT + r"\b|\b(?:for|of|pour|de) (?:each|every|chaque|chacune? (?:des|de)|each of the) " + _UNIT + r"\b")
PER_PERSON_WEAK = re.compile(r"\b(?:par|per|by|chaque|each|every) " + _UNIT + r"\b")
EITHER = re.compile(r"\b(?:by|per|par) \w+ (?:or|ou) (?:by |per |par )?\w+")       # "by person or by team?" asks how it works
UNIT = re.compile(_UNIT)
PER_POLICY = re.compile(r"\b(?:politique|policy|droit|entitled|eligible|plafonds?|caps?|maximum|max|budget|prevu\w*|accorde\w*|allowed|allowance|autoris\w*|rules?|regles?|"
                        r"cooptation|referral|vacances|comment|how (?:is|are|do|does)|process\w*|decide\w*|calcule\w*|calculated|par an|per year)\b")
# "Which employee got the worst review?"
RANKED_REVIEW = re.compile(
    r"\b(?:qui|who|whose|quel(?:le)?s? " + _UNIT + r"|which " + _UNIT + r")\b[^.?!\n]{0,40}\b(?:plus|moins|pires?|mauvais\w*|meilleure?s?|mieux|worst|best|lowest|highest|top|bottom|"
    r"least|most|poorest)\b[^.?!\n]{0,20}\b(?:dreview|notee?s?|rated)\b")
