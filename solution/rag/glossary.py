"""Words of the HR documents for the words of the employees: the corrective search of CRAG-lite (rag/retrieve.py).

Rules only, no model. A question that finds nothing is searched once more with the words below added: abbreviations
written out, everyday words given their policy name, and English words given their French name (the documents are
French). Step 3b (query understanding) may extend this list; it is not tuned on any test question.
"""

import re

from nl2sql.text import fold

# folded word or phrase -> words added to the search
TERMS = {
    # abbreviations
    "cp": "congés payés",
    "rtt": "réduction du temps de travail jours RTT",
    "ppv": "prime de partage de la valeur",
    "nao": "négociation annuelle obligatoire",
    "dpo": "délégué à la protection des données",
    "codir": "comité de direction",
    "cse": "comité social et économique",
    "pee": "plan d'épargne entreprise",
    "etp": "équivalent temps plein",
    "drh": "direction des ressources humaines",
    # everyday words -> words of the policies
    "vacances": "congés payés",
    "vacance": "congés payés",
    "conges payes": "congés payés",
    "conge": "congés absence",
    "conges": "congés absence",
    "jours off": "congés",
    "maladie": "arrêt maladie",
    "malade": "arrêt maladie",
    "bebe": "naissance paternité maternité",
    "enfant": "naissance enfant malade",
    "mariage": "événements familiaux mariage pacs",
    "pacs": "événements familiaux mariage pacs",
    "deces": "événements familiaux décès",
    "enterrement": "événements familiaux décès",
    "anciennete": "jours supplémentaires ancienneté",
    "teletravail": "télétravail travail à distance",
    "remote": "télétravail",
    "maison": "télétravail domicile",
    "domicile": "télétravail domicile",
    "hotel": "hébergement nuitée frais",
    "nuit": "hébergement nuitée",
    "train": "transport déplacement",
    "avion": "transport déplacement",
    "repas": "frais de repas",
    "note de frais": "frais remboursement",
    "frais": "notes de frais remboursement plafond",
    "rembourse": "remboursement plafond",
    "mutuelle": "complémentaire santé cotisation",
    "prevoyance": "prévoyance incapacité invalidité",
    "essai": "période d'essai",
    "embauche": "intégration nouveaux arrivants",
    "arrivee": "intégration nouveaux arrivants onboarding",
    "salaire": "rémunération grille salariale",
    "paie": "rémunération",
    "augmentation": "augmentation rémunération NAO",
    "prime": "prime rémunération variable",
    "mobilite": "mobilité interne",
    "formation": "formation catalogue",
    "ordinateur": "charte informatique matériel",
    "mot de passe": "charte informatique sécurité",
    "harcelement": "code de conduite signalement",
    "alerte": "signalement code de conduite EthicsLine",
    "comite": "comité gouvernance organigramme",
    "preside": "président comité gouvernance",
    # English -> French
    "leave": "congés",
    "holiday": "congés payés",
    "holidays": "congés payés",
    "vacation": "congés payés",
    "vacations": "congés payés",
    "days off": "congés payés",
    "day off": "congés payés",
    "time off": "congés payés",
    "pto": "congés payés",
    "paid leave": "congés payés",
    "sick": "arrêt maladie",
    "birth": "naissance",
    "child": "enfant",
    "wedding": "mariage",
    "marriage": "mariage",
    "death": "décès",
    "seniority": "ancienneté",
    "work from home": "télétravail",
    "allowance": "indemnité",
    "expense": "notes de frais",
    "expenses": "notes de frais",
    "hotel night": "nuitée hôtel",
    "reimbursement": "remboursement plafond",
    "health insurance": "mutuelle complémentaire santé",
    "trial period": "période d'essai",
    "probation": "période d'essai",
    "salary": "salaire rémunération",
    "bonus": "prime",
    "training": "formation",
    "committee": "comité",
    "chair": "préside",
    "internal mobility": "mobilité interne",
}
# Longest terms first, so "congés payés" is replaced before "congés".
_PATTERNS = [(re.compile(rf"\b{re.escape(k)}\b"), v) for k, v in sorted(TERMS.items(), key=lambda kv: -len(kv[0]))]


def expand(text):
    """The text with the words of the documents added, or the text itself when no rule applies."""
    folded = fold(text)
    present, added = set(folded.split()), []
    for pattern, words in _PATTERNS:
        if pattern.search(folded):
            for word in words.split():
                if fold(word) not in present:
                    present.add(fold(word))
                    added.append(word)
    return f"{text} {' '.join(added)}" if added else text
