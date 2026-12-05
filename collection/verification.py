import re


def default_mention_verification(subject, term):
    subject_words = re.findall(r"[^\W_]+", subject.name.casefold())
    term_words = re.findall(r"[^\W_]+", term.casefold())
    if not term_words:
        return False
    if term_words != subject_words[: len(term_words)]:
        return True
    if len(term_words) < len(subject_words):
        return False
    return len(term_words) > 1 or not subject.context.strip()
