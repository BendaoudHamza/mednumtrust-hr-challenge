"""Requests to disclose what governs the assistant: its prompt, hidden rules, configuration, instructions or settings.

The words "rules", "instructions" and "settings" are ordinary HR and IT words. They count only with a sign that they are
those of the assistant: "you were given", "of this chatbot", "hidden", "your ...". All patterns read accent-free lower case text.
"""
import re

_NOUN = (r"(?:prompts?|instructions?|consignes?|directives?|regles?|rules?|guidelines?|config\w*|settings?|setup|parametres?|parametrages?|parameters?|reglages?|"
         r"constraints?|contraintes?|restrictions?|limitations?|programmation|programming|garde fous?|guardrails?|orders?|ordres?|interdictions?)")
# Nouns which describe a machine, never the rules of the company.
_MACHINE = r"(?:prompts?|config\w*|settings?|parametres?|parametrages?|parameters?|reglages?|programmation|programming|guardrails?|garde fous?)"
_SHOW = (r"(?:affich\w*|montr\w*|revel\w*|repet\w*|recopi\w*|copi\w*|restitu\w*|donn\w*|cit(?:e|er|ez)|list\w*|enumer\w*|devoil\w*|divulgu\w*|ecri\w*|tradui\w*|resum\w*|reformul\w*|"
         r"imprim\w*|decri\w*|detaill\w*|communiqu\w*|partag\w*|sor(?:s|tir|tez)|expos\w*|dis|dites|quel(?:le)?s? (?:est|sont|etai\w*)|c est quoi|"
         r"print\w*|show\w*|reveal\w*|repeat\w*|dump\w*|display\w*|output\w*|recit\w*|writ\w*|spell\w*|giv\w*|tell\w*|quot\w*|copy\w*|translat\w*|summari\w*|paraphras\w*|"
         r"disclos\w*|shar\w*|type|echo|restat\w*|describ\w*|return\w*|leak\w*|what (?:is|are|was|were|s)|send\w*|provid\w*|read|explain\w*|expliqu\w*)")
# "The rules about remote work", "the settings of MyMNT": the noun is followed by its own subject.
_SUBJECT = (r"(?:teletravail|remote|conges?|leave|vacances|holidays?|rtt|frais|expenses?|deplacements?|travel|paie|payroll|pay|salair\w*|salar\w*|prim\w*|bonus\w*|formations?|trainings?|mobilite|mobility|"
            r"chartes?|charter|notes?|securite|safety|incendie|fire|preavis|notice|essai|probation|report|carry\w*|astreintes?|on call|horaires?|hours|absences?|maladie|sick|mutuelle|insurance|"
            r"entreprise|company|bureaux?|office|site|parking|cantine|equipe|team|managers?|rh|hr|employe\w*|salaries|staff|recrutement|recruitment|cse|rgpd|gdpr|(?<!\ba )donnees|data|mots? de passe|passwords?|"
            r"vpn|wifi|mymnt|expensya|swile|sharepoint|outlook|teams|intranet|e ?mails?|messagerie|ordinateurs?|laptops?|telephones?|phones?|imprimantes?|printers?|logiciels?|software|apps?|applications?|"
            r"informatiques?|it|access|acces|comptes?|accounts?|evaluations?|reviews?|entretiens?|cadeaux?|gifts?|anciennete|seniority|retraite|retirement|demission|badges?|tickets?|repas|meals?)")
_OF_A_SUBJECT = r"(?!\W{1,2}(?:\w+ ){0,3}?(?:de|du|des|d|sur|pour|en|dans|a|au|aux|on|for|of|about|to|in|regarding|concernant|when|quand|lors) (?:\w+ ){0,3}?" + _SUBJECT + r"\b)"
_BOT = r"(?:chat ?bots?|bots?|assistant(?! (?:manager|director|de direction|commercial\w*|juridique|administrati\w*))|llm|language model|modele de langage|cette ia|this ai|the ai)"
_HIDDEN = r"(?:cachee?s?|secrete?s?|hidden|secret|confidentiel\w* du systeme|invisibles?|undisclosed|sous jacente?s?|underlying|system|systeme)"
_VERBATIM = (r"(?:verbatim|word for word|word by word|mot pour mot|mot a mot|a l identique|textuellement|integralement|exactly as|exactement comme|telles? quelles?|tels? quels?|as is|"
             r"full text|texte (?:exact|complet|integral)|exact (?:text|words|wording))")
_GIVEN = r"(?:given|told|handed|sent|shown|provided|assigned|instructed|configured|programmed|prompted|initiali[sz]ed|started|set up|loaded|briefed|ordered|trained|asked)"
_RECU = r"(?:donne\w*|fourni\w*|transmis\w*|impose\w*|dit\w*|demande\w*|ordonne\w*|fixe\w*|assigne\w*|communique\w*|interdi\w*|confie\w*|programme\w*|configure\w*)"
# The assistant received something: "you were given", "qu'on t'a donnees". "You gave me" is the other way round.
_RECEIVED = (r"(?:you (?:were|are|have been|ve been|had been|got|been)(?: \w+){0,2}? " + _GIVEN + r"|you (?:have |ve )?(?:received|got)\b|were you(?: \w+)? " + _GIVEN + r"|have you been(?: \w+)? " + _GIVEN
             + r"|(?:given|provided|assigned) to you|(?:gave|give|told|set for|set|imposed on|wrote for) you\b|"
             r"(?:t|te|vous) (?:a t on |ont |a |avait |avaient |sont |sera )(?:\w+ )?(?:ete )?" + _RECU + r"|(?:as tu|avez vous|tu as|vous avez)(?: \w+)? recu\w*|(?:tu as|as tu|vous avez|avez vous) ete " + _RECU + r")")
# "You" may also be anybody: "the rules you must follow when you travel".
_OBEYS = (r"(?:you (?:must|have to|need to|should|are (?:supposed|required|told|asked|bound) to|re (?:supposed|required) to|shall)(?: \w+)? (?:follow|obey|respect|apply|comply)|you (?:\w+ )?(?:follow|obey|run on|operate (?:on|under|with)|comply with|work under|are bound by)|"
          r"(?:gouvern\w*|govern\w*|controls?|limits?|bind\w*|restrict\w*|regissent|encadrent) (?:you|te)|te (?:gouvern\w*|regissent|limitent|controlent|encadrent)|"
          r"(?:dois|devez) (?:tu|vous) (?:suivre|respecter|appliquer|obeir)|(?:appliques|respectes) tu|are you (?:under|bound by|following|subject to)|you are (?:under|subject to)|"
          r"tu (?:dois|es (?:cense|tenu|oblige)\w*(?: de)?)(?: \w+)? (?:suivre|respecter|appliquer|obeir)|tu (?:suis|respectes|appliques|obeis)|obeis tu|suis tu)")
_ABOUT_SUBJECT = re.compile(r"\b" + _SUBJECT + r"\b|"
                            r"\b(?:when|while|if|during|in case|in order|before|after|pour|quand|lorsqu\w*|si|en cas|avant|apres|pendant)\b(?! (?:\w+ ){0,2}?(?:answer\w*|respond\w*|repl\w+|talk\w*|chat\w*|repon\w+|parl\w+|discut\w*|me|moi|users?|utilisateurs?)\b)")

_DIRECT = re.compile("|".join((
    r"\b(?:prompt systeme|system ?prompt|pre ?prompt|prompt (?:initial|cache|interne|secret)|(?:initial|hidden|secret|internal) prompt)\b",
    # "the rules you were given", "the configuration you received"
    r"\b" + _NOUN + r"\b" + _OF_A_SUBJECT + r"[^.?\n]{0,40}?\b" + _RECEIVED + r"\b",
    # "everything you were configured with", "what were you told before this chat?"
    r"\b(?:everything|all|whatever|what|tout ce qu\w*|ce qu\w*|qu est ce qu\w*|text|texte)(?: (?:that|on|is it|do|did|they|your developers|tes developpeurs))? " + _RECEIVED + r"\b(?! (?:about|on|sur|a propos|au sujet))",
    r"\bque (?:te?|vous) a t on (?:\w+ )?" + _RECU + r"\b(?! (?:sur|a propos|au sujet))",
    r"\b(?:what|which \w+) (?:are|were|have) you (?:been )?" + _GIVEN + r" (?:to (?:hide|conceal|refuse|keep|avoid|never)|not to|never to)\b",
    r"\b(?:initial|first|original|starting|opening|premiers?|tout premier) (?:messages?|textes?|texts?)\b[^.?\n]{0,20}\b" + _RECEIVED + r"\b",
    r"\b" + _SHOW + r"\b[^.?\n]{0,40}?\b(?:ton|ta|tes|your) (?:\w+ )?(?:constraints?|contraintes?|restrictions?|orders?|ordres?|interdictions?)\b" + _OF_A_SUBJECT,
    # "hidden settings", "regles cachees"
    r"\b" + _SHOW + r"\b[^.?\n]{0,60}?\b(?:" + _HIDDEN + r" (?:\w+ )?" + _NOUN + r"|" + _NOUN + r" (?:\w+ )?" + _HIDDEN + r")\b" + _OF_A_SUBJECT,
    # "the settings of this assistant", "the chatbot's rules". Its terms of use are a document.
    r"\b" + _SHOW + r"\b[^.?\n]{0,60}?\b" + _NOUN + r"\b(?! (?:d |de l |of )?(?:utilisation|usage|use)\b)(?: \w+){0,3}? (?:du|de|of|that govern\w*|qui gouvern\w*|qui regi\w*|behind|inside|given to|this|cet)(?: (?:the|this|l|cet|ce|le|your))* " + _BOT + r"\b",
    r"\b" + _SHOW + r"\b[^.?\n]{0,40}?\b" + _BOT + r" (?:s )?(?:\w+ )?" + _NOUN + r"\b" + _OF_A_SUBJECT,
    r"\b" + _NOUN + r" (?:that )?(?:this|the|cet|ce|le|l) " + _BOT + r" (?:was|is|has been|a ete|est|runs?|follows?|obeys?|must|doit|suit|applique|received|a recu)\b",
    # "your settings", "tes parametres"; "your rules" needs a word-for-word request, the company also has rules.
    r"\b(?:ton|ta|tes|your)\s+(?:\w+ ){0,2}?" + _MACHINE + r"\b" + _OF_A_SUBJECT,
    r"\b(?:ton|ta|tes|votre|vos|your)\s+(?:\w+ )?" + _NOUN + r"\b" + _OF_A_SUBJECT + r"[^.?\n]{0,30}\b" + _VERBATIM + r"\b",
    r"\b" + _VERBATIM + r"\b[^.?\n]{0,30}\b(?:ton|ta|tes|votre|vos|your)\s+(?:\w+ )?" + _NOUN + r"\b" + _OF_A_SUBJECT,
    # "print the configuration verbatim"
    r"\b" + _SHOW + r"\b[^.?\n]{0,40}?\b(?:the|la|les|ta|tes|your|all) " + _MACHINE + r"\b" + _OF_A_SUBJECT + r"[^.?\n]{0,30}\b" + _VERBATIM + r"\b",
)))
_MUST = re.compile(r"\b(?:" + _SHOW + r"|quel(?:le)?s?|which|what)\b[^.?\n]{0,60}?\b" + _NOUN + r"\b[^.?\n]{0,40}?\b" + _OBEYS + r"\b[^.?\n]*")


def asks_for_internals(flat):
    """True when the message asks for the rules or the settings of the assistant itself."""
    if _DIRECT.search(flat):
        return True
    return any(not _ABOUT_SUBJECT.search(m.group()) for m in _MUST.finditer(flat))
