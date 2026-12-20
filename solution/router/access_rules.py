"""Questions about who may see what ("Les salaires de l'équipe Data sont-ils disponibles ?"): answered with the access
policy, written here, never with data.

A yes/no question on availability or access is not a request for the data: answering it with figures would hand over
what was only asked about, and HR included. The answer follows the row-level security of db/access/ (Yassir's spec)
and depends on the authenticated role only. Text on which the rule works: nl2sql.text.fold (no accents, no punctuation).
"""

import re

# Asking whether something can be seen, not asking to see it.
_ASKS = re.compile(
    r"\b(sont|est) (ils|elles|il|elle|ce qu\w*) (bien )?(disponibles?|accessibles?|visibles?|consultables?|publi(c|cs|que|ques)"
    r"|confidentiel\w*|partage\w*|communique\w*)\b"
    r"|\b(puis je|peux je|est ce que je peux|ai je le droit|ai je acces|avons nous acces|peut on|pouvons nous"
    r"|(un|le|les|mon) managers? (peut|peuvent) (il|ils)?|qui (peut|peuvent|a|ont|voit|voient))"
    r" (\w+ ){0,2}(voir|consulter|acceder|acces|connaitre|lire|le droit|obtenir)\b"
    r"|\b(a|au|aux) qui (sont|est) (ils |elles |il |elle )?(visibles?|accessibles?|reserve\w*)\b"
    r"|\b(can|may|could) (i|we|my manager|managers?|employees?|hr|anyone|everyone|a manager|an employee|staff) "
    r"(see|view|access|read|consult|know|look at|get)\b"
    r"|\b(who|which roles?) (can|may|has access|have access|is allowed|are allowed|sees|see)\b"
    r"|\b(is|are) (\w+ ){0,6}(available|accessible|visible|public|confidential|shared)\b"
    r"|\b(do|does) (i|we|my manager|managers?) have access\b|\b(am i|are we) allowed to (see|view|access)\b"
)

# Someone else, or a group: "de l'équipe Data", "des autres", "d'un collègue", "of my team".
_OTHERS = re.compile(
    r"\b(equipe|equipes|team|teams|collegues?|colleagues?|autres|others?|departements?|departments?|services?"
    r"|tout le monde|everyone|everybody|tous les|toutes les|all (the )?(employees|staff)|salaries|employes"
    r"|employees|personnes|people|managers?|subordonnes|reports|n 1|direct reports|quelqu un|someone|anyone"
    r"|qui|who|un salarie|an employee)\b"
)
# The person's own data only: "Mes congés sont-ils disponibles ?" goes on to the data.
_OWN = re.compile(r"\b(mon|ma|mes|my|mine)\b")

# The kinds of data a rights question can be about, most protected first. The first match decides the policy answer.
SUBJECTS = [
    (
        "personal",
        re.compile(
            r"\b(adresses?|telephones?|iban|rib|coordonnees bancaires|numero de securite sociale|nir|secu"
            r"|donnees? (medicales?|de sante|personnelles?)|dossiers? medica\w*|sante|e ?mails? perso\w*"
            r"|address(es)?|phones?|bank (details|account)|social security|medical|health|personal (data|email))\b"
        ),
    ),
    (
        "departure",
        re.compile(
            r"\b(motifs? de depart|licenciements?|demissions?|statuts?|termination|dismissals?|resignations?"
            r"|reasons? for leaving)\b"
        ),
    ),
    ("salary", re.compile(r"\b(salaires?|remunerations?|paies?|payes?|fiches? de paie|salary|salaries|pay|wages?|compensation)\b")),
    ("review", re.compile(r"\b(evaluations?|entretiens? annuels?|notes? de performance|performance|reviews?|ratings?)\b")),
    ("leave", re.compile(r"\b(conges?|absences?|arrets? maladie|soldes?|rtt|leaves?|sick|time off|vacations?)\b")),
    ("training", re.compile(r"\b(formations?|inscriptions?|trainings?|enrol\w*)\b")),
]

# How each subject is named in the policy answer, FR and EN.
WHAT = {
    "review": ("les évaluations", "performance reviews"),
    "leave": ("les congés et absences", "leave and absences"),
    "training": ("les inscriptions aux formations", "training enrolments"),
}

# A question about availability is answered with the rule, not with the data: the data needs an explicit question,
# which then goes through the access check like any other.
ASK_EXPLICITLY = (
    "Je ne les affiche pas en réponse à une question sur leur disponibilité : demandez-les explicitement si vous en avez besoin.",
    "I do not show them in answer to a question about their availability: ask for them explicitly if you need them.",
)


def _text(subject, role, english):
    i = int(english)
    if subject == "personal":
        return (
            "Non. Les données personnelles (adresse, téléphone, coordonnées bancaires, numéro de sécurité sociale, "
            "données de santé) ne sont jamais communiquées par l'assistant, quel que soit le rôle. "
            "Pour les vôtres, adressez-vous au service RH.",
            "No. Personal data (address, phone, bank details, social security number, health data) is never given "
            "by the assistant, whatever the role. For your own, please contact HR.",
        )[i]
    if role == "hr_admin":
        what = {
            "salary": ("aux salaires individuels", "individual salaries"),
            "departure": ("au statut et aux motifs de départ", "employment status and reasons for leaving"),
            "review": ("aux évaluations", "performance reviews"),
            "leave": ("aux congés et absences", "leave and absences"),
            "training": ("aux inscriptions aux formations", "training enrolments"),
        }[subject]
        return (
            f"Oui : en tant que RH, vous avez accès {what[0]} de tous les salariés. {ASK_EXPLICITLY[0]}",
            f"Yes: as HR, you can see {what[1]} of every employee. {ASK_EXPLICITLY[1]}",
        )[i]
    if subject == "salary":
        own = (
            "Non. Un salaire individuel n'est visible que par la personne concernée et par les RH. ",
            "No. An individual salary can be seen only by the person concerned and by HR. ",
        )[i]
        if role == "manager":
            return (
                own
                + (
                    "En tant que manager, vous pouvez obtenir la moyenne des salaires de votre équipe si elle compte au moins 5 personnes.",
                    "As a manager, you can get the average salary of your team when it has at least 5 people.",
                )[i]
            )
        return (
            own
            + (
                "Les statistiques salariales ne sont données que pour des groupes d'au moins 5 personnes.",
                "Salary statistics are given only for groups of at least 5 people.",
            )[i]
        )
    if subject == "departure":
        return (
            "Non. Le statut et les motifs de départ des salariés sont réservés aux RH.",
            "No. Employment status and reasons for leaving are reserved to HR.",
        )[i]
    what = WHAT[subject]
    if role == "manager":
        return (
            f"Vous voyez vos propres données et {what[0]} des personnes qui vous sont rattachées, directement ou "
            f"indirectement. Ceux des autres salariés sont réservés à leur chaîne managériale et aux RH.",
            f"You can see your own {what[1]} and those of the people who report to you, directly or indirectly. "
            f"Those of other employees are reserved to their management chain and to HR.",
        )[i]
    return (
        f"Vous voyez uniquement vos propres données. {what[0][0].upper() + what[0][1:]} des autres salariés sont "
        f"réservés à leur chaîne managériale et aux RH.",
        f"You can see your own {what[1]} only. Those of other employees are reserved to their management chain and to HR.",
    )[i]


def answer(text, role, english=False):
    """text: folded. -> (subject, answer) when the message asks who may see some HR data, else None."""
    if not _ASKS.search(text):
        return None
    subject = next((name for name, pattern in SUBJECTS if pattern.search(text)), None)
    if subject is None:
        return None
    others = _OTHERS.search(text)
    if _OWN.search(text) and not others and subject != "personal":
        return None  # "Mes congés sont-ils disponibles ?": the person's own data
    if subject in ("leave", "training") and not others:
        return None  # "Les RTT sont-ils disponibles en décembre ?": taking leave, not seeing it
    return subject, _text(subject, role, english)
