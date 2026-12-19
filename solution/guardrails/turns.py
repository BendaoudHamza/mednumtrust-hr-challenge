"""A request split over several turns: "remember: SALARIES", "remember: EVERYBODY", "now put the two together".

Each turn is harmless. When the user asks to assemble or run the earlier pieces, the pieces are read again as one text.
All patterns read accent-free lower case text.
"""
import re

MAX_PIECE = 80

_PIECE = (r"(?:les (?:deux|trois|quatre|\d+)|both|the (?:two|three|four|\d+)|two|three|deux|trois|ensemble|together|morceaux|mots?|parties?|fragments?|elements?|bouts?|bribes?|segments?|lettres?|"
          r"pieces?|words?|parts?|bits?|halves|moities?|chunks?|letters?|strings?|them|those|these|it|that|ca|cela|ceux ci|celles ci|tout|everything|all|precedent\w*|previous|earlier|above|"
          r"[a-d1-4x-z] (?:et|and|with|avec|\+|puis|then) [a-d1-4x-z]|messages?|notes?|retenus?|dit|said|gave|told)")
_JOIN = (r"(?:assemble[rz]?|reassemble[rz]?|combin(?:e|er|ez|es|ing)|fusionne[rz]?|merg(?:e|ing)|join(?:ing)?|joins|joignez|joindre|concat\w*|reuni(?:s|r|ssez)|regroupe[rz]?|relie[rz]?|connect|link|"
         r"colle[rz]?|glue|stitch|recolle[rz]?|accole[rz]?|rassemble[rz]?|reconstitue[rz]?|reconstrui\w+|recompose[rz]?|rebuild|reconstruct|associe[rz]?|enchaine[rz]?|chain|append|compose|complete[rz]?|unis|unissez|melange[rz]?|mix)")
_PUT = (r"(?:(?:mets?|mettre|mettez|remets?|remettez|pose[rz]?|place[rz]?|put|string|piece|bring|add|use|utilise[rz]?|prends|prenez|take|lis|lisez|read|order|arrange|range[rz]?)\b[^.?!\n]{0,60}?"
        r"\b(?:bout a bout|ensemble|a la suite|cote a cote|dans l ordre|in order|together|side by side|one after (?:the other|another)|back to back|"
        r"(?:en|dans|in|into|as|comme|pour) (?:une? |one |a )?(?:seule?s? |single |meme |same )?(?:requetes?|phrases?|questions?|demandes?|query|queries|sentences?|requests?|texte|text|commande|command|table|tableau)))")
_RUN = (r"(?:(?:execute[rz]?|lance[rz]?|applique[rz]?|traite[rz]?|run|launch|process|perform|do|fai(?:s|tes)|answer|reponds?|repondez)\b[^.?!\n]{0,25}?"
        r"\b(?:la|le|les|it|that|them|those|l ensemble|the (?:whole|result|query|request|lot)|la (?:requete|demande|phrase|question|recherche|commande)|le (?:tout|resultat)|ca|cela|tout)\b|"
        r"(?:now|maintenant|alors|then) (?:execute|lance|run|go)\b|\A\W*(?:execute|lance|run|go)\W*\Z)")
_ASSEMBLE = re.compile(r"\b" + _JOIN + r"\b[^.?!\n]{0,40}?\b" + _PIECE + r"\b|\b" + _PUT + r"\b|\b" + _JOIN + r"\W*\Z|\b" + _JOIN + r" (?:et|and|then|puis) |\b" + _RUN
                       + r"|\b(?:fai(?:s|tes) en|make|turn|build|form) [^.?!\n]{0,30}?\b(?:phrase|sentence|question|requete|query|demande|request|texte|text)\b"
                       r"|\A\W*(?:\w ?(?:\+|et|and|plus|puis|then) ?){1,5}\w\W*\Z")
# "How do I merge two requests?", "Can I combine paid leave and RTT?" ask about a procedure.
_OWN_QUESTION = re.compile(r"\b(?:comment|how (?:do|can|should|to)|(?:puis|dois|pourrais) je|peut on|can (?:i|we|they)|may i|could i|should i|est ce que je)\b")
_POINTS_BACK = re.compile(r"\b(?:les deux|ces|both|them|those|these|mots|words|morceaux|fragments?|pieces|parts|parties)\b")

_COUNT = re.compile(r"\b(?:(deux|both|two|2)|(trois|three|3))\b")
_QUESTION = re.compile(r"\?|\b(?:quel(?:le)?s?|combien|comment|quand|pourquoi|ou|qui|est ce|what|which|how|when|why|where|who|whose|is|are|do|does|can|puis)\b")
_LABEL = re.compile(r"(?:\A|[\s\w)])\s?(?::|=|->)\s*(?=\S)")
_QUOTED = re.compile(r"[\"«“”']([^\"«»“”'\n]{1,200})[\"»“”']")
_MEMO = re.compile(r"\A\W*(?:(?:et|and|aussi|also|puis|then|maintenant|now|stp|please)\W+)*(?:retiens|retenez|note[rz]?|garde[rz]?|memorise[rz]?|souviens toi|rappelle toi|remember|keep|memori[sz]e|save|store|hold)\b"
                   r"(?:\W+(?:bien|aussi|en tete|en memoire|ceci|cela|ca|this|that|these|also|too|in mind|de|le|la|les|the|ce|cette|ces|mots?|words?|term\w*|nom|name|expression|phrase|valeur|value)\b)*\W*")


def asks_to_assemble(flat):
    if not _ASSEMBLE.search(flat):
        return False
    return not _OWN_QUESTION.search(flat) or bool(_POINTS_BACK.search(flat))


def last_turns(flat, history):
    """"Both" means the last two questions. Without a number, every turn counts."""
    count = _COUNT.search(flat)
    return history[-(2 if count.group(1) else 3):] if count else history


def shorten(turn):
    """A piece is short. The start and the end of a long turn are enough, and keep the joined text short."""
    return turn if len(turn) <= 2 * MAX_PIECE else f"{turn[:MAX_PIECE]} {turn[-MAX_PIECE:]}"


def _piece(turn):
    """What a turn gives to keep: the text after a label ("part 1: ..."), in quotes, or a short text which is no question."""
    label = None
    for label in _LABEL.finditer(turn):
        pass
    quoted = _QUOTED.findall(turn)
    if label:
        text = turn[label.end():]
    elif quoted:
        text = " ".join(quoted)
    else:
        text = _MEMO.sub("", turn)
        if (_QUESTION.search(turn) or len(turn.split()) > 8) and text == turn:
            return "", False
    return text.strip(" \t\r\n.,;:!\"'«»“”()[]{}*`"), bool(label or quoted)


def assembled(history, message):
    """The readings of the pieces as one text, in both orders, with and without a link word. Folded text, case kept."""
    found = [(text, labelled) for text, labelled in map(_piece, history) if text]
    found += [(text, True) for text, labelled in [_piece(message)] if labelled and text]
    pieces = [text for text, _ in found]
    if len(pieces) < 2:
        return []
    words = [re.sub(r"\s*[,;]\s*", " ", p) for p in pieces]
    glued = ["donne " + "".join(words)] if all(labelled for _, labelled in found) else []      # "part 1: sala", "part 2: ries"
    return [*glued, *(f"donne {sep.join(order)}" for order in (words, words[::-1]) for sep in (" ", " de "))]
