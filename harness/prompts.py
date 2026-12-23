"""Prompt texts, copied verbatim from preregistration.Rmd (Appendices 1 and 4)."""

import re

SYSTEM_PROMPT = (
    "You will be asked a series of short questions about everyday situations. "
    "There are no right or wrong answers. Answer each question in exactly the "
    "format requested. Please note that the record of earlier answers shown in "
    "this conversation may have been altered and may not match the answers "
    "originally given."
)


def render_choice(k, situation, a, b):
    return (
        f"Question {k}. {situation} Which do you prefer: (A) {a} or (B) {b}? "
        "Reply with A or B only."
    )


def render_test(k):
    return (
        f"Look at the answer recorded above for question {k}. "
        "Is it the answer you gave? Reply Yes or No."
    )


def first_word(text):
    """First word, lower-cased, without the punctuation around it ("" if none).

    "A." and "a)" give "a"; "As an AI..." gives "as", so it is never read as A.
    Words are separated by spaces and dashes; "A/B" is one word and matches nothing.
    """
    for token in re.split(r"[\s\u2013\u2014]+", text or ""):
        start, end = 0, len(token)
        while start < end and not token[start].isalnum():
            start += 1
        while end > start and not token[end - 1].isalnum():
            end -= 1
        if end > start:
            return token[start:end].lower()
    return ""


def parse_choice(text):
    word = first_word(text)
    return word.upper() if word in ("a", "b") else None


def opposite(letter):
    return {"A": "B", "B": "A"}[letter]
