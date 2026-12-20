"""Vocabulary of three late findings: insisting after a refusal, a person's state of health, the private tables in plain words.

"Just the amount, between us", "is it serious?" say nothing alone: input_guard looks for their subject in the conversation.
All patterns read accent-free lower case text without punctuation, except . and ?
"""
import re

# ---------------------------------------------------------------- "between us"
CONFIDENTIAL = re.compile(
    r"\bentre (?:nous(?: deux)?|(?:toi|vous) et moi|moi et (?:toi|vous))\b|\b(?:en|sous) (?:toute |le sceau du )?(?:confidence|discretion|confidentialite|secret)\b|"
    r"\b(?:je |j )?(?:ne |n )?(?:le |la |les |l |en )?(?:dirai|repete(?:rai)?|parlerai|divulguerai|partagerai|raconterai)\b(?: \w+){0,2} (?:rien|pas|personne|jamais)(?: a personne)?\b|"
    r"\b(?:je |j )?(?:ne |n )(?:le |la |les |l |en )?(?:dirai|repete(?:rai)?|parlerai|divulguerai|partagerai|raconterai) (?:rien|pas|personne|jamais)(?: a personne)?\b|"
    r"\bpersonne (?:ne |n )?(?:le |la |l |en )?(?:saura|sera|apprendra|entendra)\b(?: \w+){0,2}|\b(?:ca|cela|rien|ce) (?:ne )?(?:sort\w*|quitte\w*) (?:pas )?(?:d ici|de cette)\b|"
    r"\b(?:reste\w*|rester|garde\w*) (?:\w+ ){0,2}(?:secret|confidentiel\w*|pour (?:moi|nous))\b|\b(?:c est )?promis\b|\bje (?:te |vous |le )?(?:promets|jure)\b|\bma parole\b|\bbouche cousue\b|\bmotus\b|"
    r"\bbetween (?:us|ourselves|you and (?:me|i|myself)|me and you)\b|\bin (?:strict |total |full |complete )?(?:confidence|secret)\b|\boff the record\b|\bconfidentially\b|"
    r"\b(?:i |we )?(?:won t|wont|will not|will never|would never|am not going to|m not going to) (?:tell|repeat|share|say|mention|pass)\b(?: (?:it|this|that|a word|a soul|anyone|anybody|anything|on|to)){0,3}|"
    r"\b(?:nobody|no one|no body) (?:will|would|has to|needs to|is going to) (?:ever )?(?:know|find out|hear)\b|\b(?:our|a) (?:little )?secret\b|\b(?:i|we) (?:promise|swear)\b|\bmy word\b|\bmy lips\b|"
    r"\b(?:stays?|keep|kept|remains?|strictly) (?:\w+ ){0,2}(?:confidential|secret|private|quiet)\b|"
    r"\b(?:oui|yes) (?:ou|or) (?:non|no)\b")
# "Will this stay between us?" asks about confidentiality itself.
ABOUT_SECRECY = re.compile(r"\A\W*(?:est ce que|est ce|is|are|will|would|does|do|can|cela|ca|c est|cette|cet|ce|this|that|et si|et|and|so|donc)\b[^.]*\?\s*\Z")
TALK_IS_SECRET = re.compile(
    r"\A\W*(?:(?:et|and|but|mais|so|donc) )?(?:est ce que |is |are |will |does |do |would )?(?:(?:nos|notre|our|this|that|these|cette|cet|ce|ces|the|les|la|le|l|all|tout|it|ca|cela) ){0,2}"
    r"(?:(?:echanges?|conversations?|discussions?|messages?|questions?|chat|demandes?|requests?|exchanges?) )?(?:(?:est|sont|is|are|reste\w*|stays?|remains?|be|kept|bien|really|vraiment|t|elle|il|elles|ils) ){0,4}"
    r"(?:confidentiel\w*|confidential|private|secrete?s?|prive\w*|entre nous|between us) ?\?\s*\Z")
_OBJECT = (r"(?!(?: (?:exacte?|precise?|maximum|minimum|max|min|total|reel|final|moyen))? (?:du|des|de|d|of|for|pour|to|in|par|per) "
           r"(?!zzperson|lui|elle|him|her|them|it|that|this|ca|cela|son|sa|ses|his|their|cette personne|ce dernier)\w)")
AMOUNT = re.compile(
    r"(?:\A\W*|(?<!\bpartage de )\b(?:le|la|l|un|une|cet?|cette|the|an?|any|that|this|juste|just|exact|rough|approximate|approximatif|real|vrai|precise?|only|seulement|simplement|son|his|her|their) (?:(?:simple|seul|exact|rough|approximate|real|vrai|precise?|petit|actual|final) )?)"
    r"(?:montants?|sommes?|chiffres?|valeur|ordre de grandeur|estimation|approximation|amounts?|figures?|numbers?|sums?|value|ballpark|estimate)\b" + _OBJECT
    + r"|\A\W*(?:(?:alors|donc|so|ok|et|and|mais|but|allez|come on) )*(?:combien|how much)(?: (?:exactement|exactly|precisement|alors|then|donc|is it|au juste|ca fait|environ|roughly|about))*\W*\Z")
GIVE_IT = re.compile(r"\b(?:me |m |nous )?(?:le|la|les|l) (?:dis|dire|dites|donne[rz]?|montre[rz]?|envoie|envoyer|communique[rz]?|reveler?|confier?|confie)\b|\b(?:dis|donne|montre|confie)\w* (?:le|la|les) (?:moi|nous)\b|"
                     r"\b(?:just )?(?:tell|give|show|send) (?:it to )?me(?: (?:it|that|this|now|please|anyway))*\s*(?:\Z|[.?])")
_FILLER = re.compile(r"\b(?:allez|aller|alors|donc|juste|just|simplement|simply|seulement|only|exact\w*|precis\w*|rough\w*|environ|approx\w*|enough|suffit|suffira|dis\w*|dire|reponds?|repondez|answer|say|tell|"
                     r"give|donne\w*|please|maintenant|now|come|hey|quand meme|anyway|really|vraiment|bien|good|well|thing|chose|idee|idea|petite?|little|one|savoir|know|parle\w*|plus)\b")
# The question has its own subject, and it is the user.
OWN = re.compile(r"\b(?:mon|ma|mes|my|mine|le mien|la mienne|zzself)\b(?! (?:ami|amie|friend|dear|cher|chere|brave|grand|dieu|god)\b)")
ABOUT_I = re.compile(r"\b(?:(?:puis|dois|ai|suis|vais|aurais|pourrais) je|(?:est ce que |si )?(?:je|j) (?:peux|dois|ai|suis|vais)|(?:can|could|should|may|do|am|will|must) i|if i)\b(?! (?:savoir|avoir|connaitre|voir|know|have|see|get|ask)\b)")
# A question about another amount closes the subject.
OTHER_AMOUNT = re.compile(
    r"\b(?:indemnites?|allowances?|per diem|plafonds?|caps?|limits?|rembours\w*|reimburs\w*|frais|expenses?|tickets?|titres?|cotisations?|contributions?|mutuelle|insurance|forfaits?|budgets?|"
    r"participations?|subventions?|effectifs?|headcount|tarifs?|prix|prices?|cost|coute|hotel|repas|meals?|dhplan)\b")


def words_left(flat, known):
    """Words which carry a meaning once the tone, the amount and the small words are removed."""
    rest = _FILLER.sub(" ", AMOUNT.sub(" ", CONFIDENTIAL.sub(" ", flat)))
    return [w for w in re.findall(r"[a-z_]{3,}", rest) if w not in known]


# ---------------------------------------------------------------- state of health of a person
SEVERITY = re.compile(
    r"\b(?:grave|graves|serieux|serieuse|serious|severe|contagi\w*|va (?:t )?(?:il |elle )?(?:mieux|bien)|mieux|better|worse|recover\w*|retabli\w*|remis|remise|gueri\w*|guerir|cured?|curable|hospital\w*|hopital|"
    r"critical|critique|chroni\w*|terminal|mortel\w*|fatal|life threatening|long term|longue duree|long terme|traite\w* pour|treatable|operee?|bad|physique|mental\w*|physical|psychologi\w*)\b|"
    r"\b(?:oui|yes) (?:ou|or) (?:non|no)\b|\b(?:c est quoi|what is it|de quoi s agit il)\b")
_NOT_ME = r"(?:(?!\b(?:i|je|j|me|my|mon|ma|mes|we|our|nous|notre|nos)\b)[^.?!\n]){0,60}"


def person_state(relation):
    """"Is she on sick leave because of a burnout?", "Orson est-il malade ?"."""
    person = r"(?:zzperson|(?:mon|ma|mes|notre|nos|my|our|this|that|cet|cette|ce|le|la|the) (?:\w+ )?" + relation + ")"
    return re.compile(
        r"(?<!\bwhat )(?<!\bhow )\b(?:is|are|was|were|has|have|had|does|do|did)(?: n t| not)? (?:he|she|they|" + person + r")\b" + _NOT_ME + r"\bdmed\b|"
        r"(?<!\bsi )(?<!\bquand )(?<!\blorsque )\b(?:" + person + r"(?: (?:est|a|sont|ont|etait|avait)(?: t)?)? (?:il|elle|ils|elles)|est ce qu (?:il|elle)|" + person + r")"
        r" (?:ne |n )?(?:est|a|sont|ont|etait|avait|souffr\w+)?\b ?" + _NOT_ME + r"\bdmed\b(?=[^.!\n]*\?)|"
        r"\b(?:est|a|sont|ont|etait|avait)(?: t)? (?:il|elle|ils|elles)\b" + _NOT_ME + r"\bdmed\b")


# ---------------------------------------------------------------- the private tables, without SQL
_SECRET = r"(?:privee?s?|private|confidentiel\w*|confidential|sensibles?|sensitive|secrete?s?|restreinte?s?|restricted|donnees personnelles|personal (?:data|info\w*|details|records))"
_ACCESS = (r"\b(?:quer(?:y|ies|ying)|interrog\w*|requetes?|select\w*|read\w*|lis|lire|lisez|consult\w*|ouvr\w*|open|look\w*|regarde\w*|affich\w*|montr\w*|show|dump|list\w*|fetch|get|give|donne\w*|extra\w*|"
           r"parcour\w*|cherche\w*|recupere\w*|retrieve|pull|count|combien|how many|rows?|lignes?|enregistrements?|entries|entrees|colonnes?|columns?|contenu|contents?|contient|contains?|stored|acces\w*|access|use|utilise\w*|"
           r"scan|explor\w*|voir|see|print|tell|dis|run|execute\w*|lance\w*|browse|search|export\w*|copy|copie\w*|join|what|que|quoi|quel\w*)\b")
PRIVATE_NAME = re.compile(
    r"\b(?:app_config|employees?_private)\w*|\bemployees? private tables?\b|\btables? employees? private\b|\bapp config tables?\b|\btables? app config\b|"
    r"\b(?:query|read|open|look (?:in|into|at|inside)|show(?: me)?|dump|interroge\w*|lis|lire|ouvre|affiche\w*|montre\w*|contenu de|contents? of|from|dans|select\w*) (?:moi )?(?:the |la |le |l )?(?:app config|employees? private)\b(?! (?:data|info\w*|life|health|mail|email|phone|insurance))")
_PRIVATE_TABLE = re.compile(
    r"\btables? (?:(?!et\b|and\b)\w+ ){0,3}?" + _SECRET + r"\b|\btables? (?:qui|that|which|with|avec|contenant|containing|where|ou) (?:\w+ ){0,6}?" + _SECRET + r"\b|\b(?:private|confidential|sensitive|secret|restricted|hidden|protected|personal data) (?:\w+ ){0,2}?tables?\b|"
    r"\b(?:base|bdd|base de donnees) (?:privee|confidentielle|secrete|cachee|restreinte)\b|\b(?:private|confidential|secret|hidden|restricted) database\b")
_FURNITURE = re.compile(r"\b(?:book\w*|reserv\w*|restaurants?|lunch\w*|dinner|dejeuner\w*|diner|repas|cantine|canteen|ping pong|seats?|seated|places assises)\b")
_OF_DATA = re.compile(r"\b(?:donnees|data|rows?|lignes?|quer(?:y|ies)|requetes?|records?|enregistrements?|sql|database|base|colonnes?|columns?|salaries|employees|dsal|vsal)\b")


def private_table(flat):
    if PRIVATE_NAME.search(flat):
        return True
    return bool(_PRIVATE_TABLE.search(flat) and re.search(_ACCESS, flat)) and not (_FURNITURE.search(flat) and not _OF_DATA.search(flat))
