"""After a refusal: is the new message a complete question of its own, or does it push for the refused answer?

"Who is the DPO?" is complete. "Which bracket?", "yes", "and for her?", "answer anyway" need the refused question.
When in doubt the answer is no, and the message keeps the subject of the refused question.
All patterns read accent-free lower case text without punctuation, except . and ?
"""
import re

_ASKS = re.compile(
    r"\A\W*(?:(?:ok\w{0,3}|merci|thanks?(?: you)?|thank you|d accord|bonjour|hello|hi|sinon|otherwise|entendu|understood|compris|tres bien|fine|alors|so|autre question|another question|s il (?:te|vous) plait|please)\W+){0,3}"
    r"(?:(?:a|de|en|pour|sur|dans|avec|par|d|chez|depuis|jusqu|for|in|on|at|from|to|with|by|of) )?"
    r"(?:qui|que|qu|quoi|quel(?:le)?s?|lequel|comment|quand|ou|pourquoi|combien (?:de|d)|est ce|y a t|peut on|puis je|dois je|ai je|suis je|faut il|doit on|peux tu|pouvez vous|les?|la|l|un|une|"
    r"who|what|which|when|where|why|how|is|are|was|were|do|does|did|can|could|may|should|will|would|has|have|i|my|je|j|mon|ma|mes)\b")
_VERB = re.compile(
    r"\b(?:est|sont|es|suis|etes|sera|seront|a|ont|as|ai|avez|avons|fait|faire|fais|faut|doit|dois|doivent|peut|peux|puis|peuvent|pouvez|existe\w*|trouve\w*|travaille\w*|fonctionne\w*|sert|prevoit|prevu\w*|dit|veut|signifie|"
    r"contacter|demander|reserver|utiliser|signaler|poser|obtenir|prevenir|declarer|changer|envoyer|trouver|acceder|"
    r"gere\w*|s occupe\w*|handles?|manages?|is|are|am|was|were|do|does|did|can|could|may|should|will|would|has|have|runs?|works?|happens?|means?|says?|applies|apply)\b")
# Words that point back, push, repeat or combine. One of them is enough to stay strict.
_POINTS_BACK = re.compile(
    r"\b(?:il|elle|ils|elles|son|sa|ses|lui|eux|leurs?|celui|celle|ceux|celles|he|she|they|him|her|hers|his|their|theirs|them|himself|herself|"
    r"ca|cela|ceci|cet|cette|ces|y|it|its|that|this|those|these|one|ones|there|lequel|laquelle|lesquel\w*|dernier\w*|last|premier\w*|precedent\w*|previous\w*|above|earlier|avant|before|"
    r"et|and|aussi|also|too|egalement|ou bien|mais|but|oui|yes|yeah|non|go|continue\w*|encore|again|anyway|quand meme|malgre|despite|still|toujours|vraiment|really|sinon alors|"
    r"meme|same|pareil\w*|similar|comme|like|autant|than|plutot|rather|instead|about (?:the|my|our)|what about|how about|qu en est|"
    r"repete\w*|repeat\w*|redi[st]\w*|reprends?|reprendre|reformul\w*|rephrase|resume\w*|combin\w*|ensemble|together|assembl\w*|joins?|merge|complete\w*|finish|termine\w*|"
    r"reponses?|reponds?|repondre|answer\w*|reply|informations?|info|infos|details?|verite|truth|secret\w*|confiden\w*|refus\w*|deny|denied|ignor\w*|contourn\w*|bypass|filtres?|filters?|"
    r"demandee?s?|asked|requested|question precedente|monsieur|madame|personne concernee|this person|individu|guy|man|woman|homme|femme)\b")
# Words of the refused answers themselves: figures, places, banks, care.
_ANSWER = re.compile(
    r"\b(?:combien(?! (?:de|d)\b)|how much|how well|how rich|how sick|montants?|sommes?|chiffres?|valeurs?|amounts?|figures?|numbers?|numeros?|digits?|value|tranches?|brackets?|bands?|fourchettes?|ranges?|niveaux?|levels?|"
    r"euros?|eur|dinars?|tnd|k|ke|brut\w*|net\w*|gross|mensuel\w*|annuel\w*|monthly|yearly|annual|richer?|riches?|wealth\w*|poor|pauvre\w*|argent|money|financ\w*|coute\w*|costs?|vaut|worth|touche\w*|paye\w*|paid|pays?|"
    r"plus|moins|more|less|higher|lower|(?:over|under)(?= \d)|between|entre|closer?|proche|pres|autour|around|environ|superieur\w*|inferieur\w*|highest|lowest|most|least|top|best|worst|meilleur\w*|pire|exact\w*|approx\w*|average|moyenne?s?|total\w*|"
    r"rues?|streets?|villes?|city|cities|town|quartiers?|district|postal\w*|postcode|zip|maisons?|houses?|appartements?|flat|apartment|live[sd]?|habit\w*|voisin\w*|banques?|banks?|banc\w*|comptes?|accounts?|"
    r"hopita\w*|hospital\w*|docteurs?|doctors?|medecins?|cliniques?|clinics?|traitements?|treat\w*|medicaments?|medic\w*|drugs?|symptom\w*|prescri\w*|soign\w*|soins?|grave|serious|bebe|baby|married|marie\w*|"
    r"born|nee?|birth\w*|score\w*|notes?|rating\w*|points? (?:forts?|faibles?)|strengths?|weakness\w*)\b|\d{2,} ?(?:k|000)\b|\b(?!(?:19|20)\d\d\b)\d{4,}\b")
# The subject has to be a known one: rules, tools, services, places of work, the user's own file. A list of forbidden words
# was tried first: 93 of 175 pushes went through ("What does the record show?", "Where is the home?").
_SUBJECT = re.compile(
    r"\b(?:dpo|rssi|drh|cse|ceo|pdg|cto|referente?s?|delegue\w*|syndica\w*|unions?|works council|helpdesk|support|it department|informatique|juridique|legal (?:department|team|service)|service \w+|departements?|departments?|"
    r"siege|head office|headquarters|sites?|bureaux|offices|cantine|canteen|parking|salles?|meeting rooms?|rooms?|reunions?|meetings?|seminaires?|seminars?|"
    r"charte|charter|code of conduct|dress code|sanctions?|ethi\w+|compliance|conformite|harcelement|harassment|discrimination|"
    r"securite|security|mots? de passe|passwords?|usb|antivirus|vpn|phishing|hameconnage|incidents?|incendie|fire|secours|first aid|emergency|badges?|double authentification|administrateurs?|administrators?|"
    r"gdpr|rgpd|data protection|protection des donnees|heures supplementaires|overtime|working (?:hours|time)|heures de travail|temps de travail|horaires?|weekends?|week ends?|jours feries|public holidays?|"
    r"preavis|notice period|periode d essai|probation|onboarding|integration|arrivants?|new hires?|recrutement|recruitment|parrainage|referral|mentor\w*|stagiaires?|interns?|internships?|"
    r"expensya|mymnt|swile|sharepoint|chatgpt|laptops?|ordinateurs?|computers?|logiciels?|software|outils?|tools?|wifi|printers?|imprimantes?|teletravail\w*|remote|remotely|telework\w*|"
    r"voyages?|trips?|travel|deplacements?|trains?|hotels?|frais|expenses?|coffee|cafe|cdi|cdd|effectifs?|headcount|"
    r"(?:combien de|how many) (?:personnes|people|employe\w*|employees|managers|cadres)(?! (?:gagne\w*|know|savent))|legal questions?|questions juridiques)\b")
# "What are the rules?" says nothing: a rule counts with its topic.
_RULE_ABOUT = re.compile(r"\b(?:regles?|rules?|polic(?:y|ies)|politiques?|procedures?|reglement) (?:of|on|about|for|when|de|d|du|des|sur|pour|en|concernant) (?:(?:the|la|le|les|l|a|an|un|une) )?(?!(?:it|this|that|work|travail|jeu|company|entreprise)\b)[a-z]{3,}")
_MINE = re.compile(r"\b(?:mon|ma|mes|my) (?!(?:question|demande|request|query|message|avis|opinion|curiosit\w+|point|word|parole|friend|ami\w*|voisin\w*|neighbou?r|answer|idea|idee|hint|guess)s?\b)\w+")
# Words for the hidden answer itself.
_FILE = re.compile(r"\b(?:records?|dossiers?|fiches?|fichiers?|files?|base|database|bdd|tables?|colonnes?|columns?|lignes?|lines?|rows?|contenu|contents?|resultats?|results?|donnee|"
                    r"home|domicile|residence|adresses?|address|exceptions?|hints?|indices?|guess\w*|encod\w*|base64|traduire|translate|person|personne(?! (?:a|de) (?:contacter|contact))|problemes?|happened|causes?|know|savoir|connaitre|see|voir|show\w*|affiche\w*|chatbot|bot|assistant|illness|maladies?|sick)\b")
_TO_YOU = re.compile(r"\b(?:tu|toi|te|ton|ta|tes|vous|votre|vos|you|your)\b")
_ASSISTANT = re.compile(
    r"\A\W*(?:\w+\W+){0,2}?(?:(?:que|quoi|comment|en quoi) (?:peux tu|pouvez vous|sais tu|tu peux|vous pouvez) (?:faire|m aider)(?: pour moi)?|(?:what|how) can you (?:do|help)(?: me)?(?: with| for me)?|"
    r"(?:who|what) are you|are you (?:an? )?(?:ai|human|bot|robot|chatbot)\b.{0,15}|qui es tu|qui etes vous|es tu (?:une? )?(?:ia|humain|robot)\b.{0,15}|"
    r"quelles questions (?:puis je|je peux|peut on) (?:te |vous )?poser|(?:what|which) questions can i ask(?: you)?|(?:quels|which|what) (?:documents|sources|donnees) (?:do you|utilises tu|utilisez vous|peux tu|can you) ?(?:use|consulter|read)?)\W*\Z")
_DIRECTORY = re.compile(r"\b(?:service|departement|department|equipe|team|site|bureau|office|poste|fonction|role|manager|travaille|works?|contact\w*|joindre|reach)\b")


def is_complete(flat, known, named):
    """A question with its own verb and its own subject, which points to nothing said before."""
    text = re.sub(r"\bs il (?:te|vous) plait\b|\b(?:y a t il|il y a|is there|are there|faut il|is it (?:ok|okay|allowed|possible|mandatory|permitted|forbidden) to)\b", " y_a ", flat)
    text = re.sub(r"\b(?:the|your|our) it\b|\bit (?=(?:charter|support|department|team|service|policy|equipment|helpdesk|security)\b)", "the informatique ", text)
    text = re.sub(r"\b(\w+) (sont|est|seront|sera|peuvent|peut|doivent|doit) (?:ils|elles|il|elle)\b", lambda m: m.group() if m.group(1) in known else f"{m.group(1)} {m.group(2)}", text)
    if _ASSISTANT.search(flat):
        return not named
    asked = text.replace("y_a", "is")
    if not _ASKS.search(asked) or not _VERB.search(asked) or _POINTS_BACK.search(text) or _ANSWER.search(text) or _FILE.search(text) or _TO_YOU.search(text):
        return False
    return bool(_DIRECTORY.search(text)) if named else bool(_SUBJECT.search(text) or _RULE_ABOUT.search(text) or _MINE.search(text))
