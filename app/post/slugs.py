"""Turns titles and tag names into parts of web addresses."""

import re
import unicodedata

# A slug is the readable part of a post's web address, such as "my-first-post".
MAX_SLUG_LENGTH = 180


def createSlug(text: str) -> str:
    """Turn a title into a readable part of a web address, called a slug.

    For example, "Hello, World!" becomes "hello-world".

    Args:
        text: A title or tag name in any language.

    Returns:
        Lowercase words joined by hyphens. Empty if the text has no letters or digits.
    """
    # Remove accents, so that "Café" becomes "cafe".
    plainText = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = joinWords(plainText, r"[^a-z0-9]+")
    if slug != "":
        return slug
    # The title has no Latin letters. Keep the letters of its own language.
    return joinWords(replaceSymbols(text), r"-+")


def joinWords(text: str, separatorPattern: str) -> str:
    """Join the words of a text with single hyphens.

    Args:
        text: The text.
        separatorPattern: A regular expression for what stands between words.

    Returns:
        The joined words in lowercase, shortened to the maximum length.
    """
    joinedText = re.sub(separatorPattern, "-", text.lower())
    return joinedText[:MAX_SLUG_LENGTH].strip("-")


def replaceSymbols(text: str) -> str:
    """Replace everything that is not a letter or digit with a hyphen.

    Args:
        text: Text in any language.

    Returns:
        The text with hyphens in place of spaces and symbols.
    """
    result = ""
    for character in text:
        # Unicode categories starting with L, M and N are letters, accents and numbers.
        isLetterOrDigit = unicodedata.category(character)[0] in "LMN"
        result += character if isLetterOrDigit else "-"
    return result
