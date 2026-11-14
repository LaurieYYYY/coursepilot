"""Check evidence for preference changes against the current user turn."""

import re

from .models import PREFERENCE_FIELDS, PreferenceAction
from .recommender import normalize_interest


SMALL_NUMBERS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen"
).split()
NUMBER_WORDS = {word: value for value, word in enumerate(SMALL_NUMBERS)}
for tens, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2):
    NUMBER_WORDS[word] = tens * 10
    NUMBER_WORDS.update({f"{word}-{unit}": tens * 10 + value for value, unit in enumerate(SMALL_NUMBERS[1:10], 1)})

AMOUNT = r"-?\d+(?:\.\d+)?|" + "|".join(sorted(NUMBER_WORDS, key=len, reverse=True)).replace("-", "[- ]")
CREDIT_CAP = re.compile(
    r"\b(?:no more than|at most|up to|(?:not|never) exceed|(?:don't|do not) (?:take more than|go over)|"
    r"(?:maximum|max|cap|limit|ceiling)(?:\s+(?:my|the|next|term|course|credit(?:s)?|load|semester(?:'s)?|to|of|at|is))*\s*[:=]?\s*)"
    rf"\s*(?P<amount>{AMOUNT})(?![\w/-]|\.\d)"
    rf"(?:\s*(?:credits?\s+)?(?:or|to|–|—|-)\s*(?:maybe\s+)?(?P<alternative>{AMOUNT})(?![\w/-]|\.\d))?"
    r"(?=\s+credits?\b|\s*[,.;!?]|\s+and\b|\s*$)", re.I,
)
CREDIT_CAP_BEFORE_LABEL = re.compile(
    rf"(?<![\w.-])(?P<amount>{AMOUNT})(?:[ -]credits?)?\s+(?:credit\s+)?(?:cap|limit|maximum|ceiling)\b", re.I,
)
EXAM = r"(?:final (?:exams?|examinations?)|finals?)"
PROJECT = r"project(?:[- ]based)? (?:assessments?|courses?)|projects?"

ASSESSMENT_REQUESTS = {
    "avoid_final_exam": (
        re.compile(rf"\b(?:avoid|skip|(?:prefer|favor|favour|want) (?:courses |subjects )?without|no)\s+(?:a |the )?{EXAM}\b", re.I),
        re.compile(rf"\b(?:(?:don't|do not|no longer) (?:need to |want to )?avoid|(?:fine|okay|ok) with|(?:allow|prefer|want))\s+(?:a |the )?{EXAM}\b", re.I),
    ),
    "prefer_project_based": (
        re.compile(rf"\b(?:prefer|favor|favour|prioriti[sz]e|want)\s+(?:more |courses with )?(?:{PROJECT})\b", re.I),
        re.compile(rf"\b(?:(?:don't|do not|no longer) (?:prefer|want|prioriti[sz]e)|avoid|without)\s+(?:{PROJECT})\b", re.I),
    ),
}
NEGATED_PREFIX = re.compile(r"\b(?:don't|do not|not|never|no longer)\s+(?:\w+\s+){0,2}$", re.I)
INTEREST_REQUEST = re.compile(
    r"\b(?:focus\s+on|interested\s+in|interests?\s+(?:to|in|on)|"
    r"(?:make|set|use)\s+([^,.!?;]+?)\s+(?:as\s+)?my\s+(?:main\s+)?interest)\b", re.I,
)
INTEREST_END = re.compile(
    r"[.!?;]|(?:,\s*(?:and\s+)?|\s+and\s+)(?:i\b|avoid\b|prefer\b|favou?r\b|"
    r"cap\b|limit\b|(?:set|change|keep|want)\b|take\b|no more\b|at most\b|up to\b|what\b|can\b|"
    r"recommend\b|(?:do not|don't)\b)", re.I,
)
CLEAR_INTERESTS = re.compile(r"\b(?:clear|remove|reset)\s+(?:(?:all|of|my|the|current)\s+)*interests\b", re.I)


def _credit_amount(text: str) -> float:
    token = text.casefold().replace(" ", "-")
    return float(NUMBER_WORDS[token]) if token in NUMBER_WORDS else float(token)


def _requested_interests(question: str) -> list[set[str]]:
    choices = [set()] if any(
        not NEGATED_PREFIX.search(question[:match.start()]) for match in CLEAR_INTERESTS.finditer(question)
    ) else []
    for match in INTEREST_REQUEST.finditer(question):
        if NEGATED_PREFIX.search(question[:match.start()]):
            continue
        phrase = match[1] or INTEREST_END.split(question[match.end():], maxsplit=1)[0]
        phrase = re.sub(r"\s+(?:please|if possible)\s*$", "", phrase.strip(), flags=re.I)
        tags = {normalize_interest(topic) for topic in re.split(r"\s+and\s+|,", phrase, flags=re.I) if topic.strip()}
        if tags:
            choices.append(tags)
    return choices


def preference_questions(question: str, action: PreferenceAction) -> list[str]:
    """Require evidence for each proposed field and catch omitted explicit requests."""
    question = question.replace("’", "'")
    caps = {
        _credit_amount(amount)
        for pattern in (CREDIT_CAP, CREDIT_CAP_BEFORE_LABEL) for match in pattern.finditer(question)
        if not NEGATED_PREFIX.search(question[:match.start()])
        for amount in match.groupdict().values() if amount is not None
    }
    interests = _requested_interests(question)
    values = {"max_credits": caps, "interests": {frozenset(tags) for tags in interests}}
    for field, (positive, negative) in ASSESSMENT_REQUESTS.items():
        choices = {False} if any(not NEGATED_PREFIX.search(question[:match.start()]) for match in negative.finditer(question)) else set()
        if any(not NEGATED_PREFIX.search(question[:match.start()]) for match in positive.finditer(question)):
            choices.add(True)
        values[field] = choices

    questions = []
    for field, label in PREFERENCE_FIELDS.items():
        proposed = getattr(action.changes, field, None)
        if field == "interests" and proposed is not None:
            proposed = frozenset(proposed)
        evidence = values[field]
        if field in action.clarify or len(evidence) > 1:
            questions.append("What maximum credit load should I use?" if field == "max_credits" else f"Please clarify the “{label}” setting.")
        elif evidence and proposed not in evidence:
            stated, = evidence
            if field == "max_credits":
                questions.append(f"Should I set your maximum credits to {stated:g} as requested?")
            else:
                questions.append(f"Please confirm the requested value for “{label}”.")
        elif proposed is not None and not evidence:
            questions.append(f"Do you also want to change “{label}”?")
    return questions
