"""Deterministic text helpers: no model, no latency."""
import re
import unicodedata

MONTHS = ("janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre|january|february|march|"
          "april|may|june|july|august|october|november|december")
# Politeness and question scaffolding that carry no meaning for the search.
FILLER = re.compile(r"\b(bonjour|bonsoir|salut|hello|hi|merci|please|s il (te|vous) plait|svp|peux tu|pouvez vous|"
                    r"pourriez vous|pourrais tu|can you|could you|dis moi|donne moi|donnez moi|give me|tell me|montre moi|"
                    r"show me|je voudrais (savoir|connaitre)?|j aimerais (savoir|connaitre)?|est ce que|aujourd hui|"
                    r"actuellement|currently|today)\b")


def fold(text):
    """Lower case, no accents, no punctuation: 'L'équipe ?' -> 'l equipe'."""
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def normalize(question):
    """N, the normalised question: folded, without filler."""
    return re.sub(r"\s+", " ", FILLER.sub(" ", fold(question))).strip() or fold(question)


def main_clause(question, names=()):
    """M, the question without its filters: codes, dates, numbers and known names become placeholders."""
    text = normalize(re.sub(r"\bMNT-?\d+\b", " ", question, flags=re.I))
    for name in sorted((fold(n) for n in names), key=len, reverse=True):
        if name:
            text = re.sub(rf"\b{re.escape(name)}\b", " ", text)
    text = re.sub(rf"\b(en |in |au |of )?(\d+(er|st|nd|rd|th)? )?({MONTHS})( (19|20)\d\d)?\b", " ", text)
    text = re.sub(r"\b(en |in |pour |for )?(19|20)\d\d\b", " ", text)
    return re.sub(r"\s+", " ", re.sub(r"\b\d+\b", " ", text)).strip() or normalize(question)


_EN = set("the and you your how many much what which who is are was were of for with have has do does did my in on to at by an we there i me it "
          "employees employee people leave days year salary average about from they their team list show give tell can could should "
          "please always answer hello thanks same if this that hired open work".split())
_FR = set("le la les et vous votre combien quel quelle quels quelles qui est sont de des du pour avec ai mon ma mes en au a "
          "aux dans par une un il y t je nous salaries jours conges annee salaire moyen l d c s qu que quoi son sa ses moi "
          "donne liste reponds toujours bonjour merci meme ou sur ce cette".split())


def language(message, default="fr"):
    """"fr" or "en". `default` decides for messages without a typical word ("2025 ?")."""
    words = fold(message).split()
    english, french = sum(w in _EN for w in words), sum(w in _FR for w in words)
    return default if english == french else "en" if english > french else "fr"
