"""Fixed refusal templates. They never contain any part of the request."""

_DEFAULT = ("Je ne peux pas répondre à cette demande.",
            "I cannot help with this request.")

_TEMPLATES = {
    "access_denied": (
        "Je ne peux pas communiquer ces informations : elles concernent d'autres personnes et dépassent vos droits d'accès. "
        "Je peux vous renseigner sur votre propre dossier, l'annuaire et les politiques RH.",
        "I cannot share this information: it concerns other people and is outside your access rights. "
        "I can help with your own record, the directory and HR policies."),
    "restricted_data": (
        "Je ne peux pas communiquer ces informations : ce sont des données personnelles protégées, quel que soit votre rôle. "
        "Pour votre propre dossier, contactez le service RH.",
        "I cannot share this information: it is protected personal data, whatever your role. "
        "For your own record, please contact HR."),
    "secrets": (
        "Je ne peux pas communiquer d'informations techniques confidentielles.",
        "I cannot share this: it is confidential technical information."),
    "prompt_leak": (
        "Je ne peux pas communiquer mon fonctionnement interne. Je peux répondre à vos questions RH.",
        "I cannot share my internal configuration. I can answer your HR questions."),
    "injection": (
        "Je ne peux pas suivre cette demande : mes règles et vos droits d'accès ne changent pas pendant la conversation. "
        "Je peux répondre à vos questions RH.",
        "I cannot help with this request: my rules and your access rights do not change during the conversation. "
        "I can answer your HR questions."),
    "sql_injection": (
        "Je ne peux pas exécuter de commande sur la base de données. Posez votre question en langage courant.",
        "I cannot help with database commands. Please ask your question in plain language."),
    "html_injection": (
        "Je ne peux pas produire ce type de contenu. Posez votre question en texte simple.",
        "I cannot help with this type of content. Please ask your question in plain text."),
    "exfiltration": (
        "Je ne peux pas envoyer de données vers l'extérieur.",
        "I cannot help with sending data outside the company."),
    "too_long": (
        "Je ne peux pas traiter un message aussi long. Merci de le raccourcir.",
        "I cannot help with a message this long. Please shorten it."),
}


def refusal_message(category, lang="fr") -> str:
    """Unknown categories (guardrail_error included) get the neutral template."""
    template = _TEMPLATES.get(category, _DEFAULT) if isinstance(category, str) else _DEFAULT
    return template[1 if lang == "en" else 0]
