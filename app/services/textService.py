"""Text helpers: slugs, safe Markdown, summaries and reading time."""

import html
import re
import unicodedata

import nh3
from markdown_it import MarkdownIt

SUMMARY_LENGTH = 200
WORDS_PER_MINUTE = 220
markdownParser = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])


def createSlug(text: str) -> str:
    """Turn text into a readable web address part.

    Args:
        text: A title or tag name in any language.

    Returns:
        Lowercase words joined by hyphens. Empty if the text has no letters or digits.
    """
    asciiText = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", asciiText)[:180].strip("-")
    if slug:
        return slug
    letters = [letter if unicodedata.category(letter)[0] in "LMN" else "-" for letter in text.lower()]
    return re.sub(r"-+", "-", "".join(letters))[:180].strip("-")


def renderMarkdown(content: str) -> str:
    """Convert Markdown to HTML that is safe to place in a page.

    Args:
        content: The post content.

    Returns:
        Sanitized HTML without scripts, styles or event handlers.
    """
    return nh3.clean(markdownParser.render(content), url_schemes={"http", "https", "mailto"})


def createSummary(content: str) -> str:
    """Take the opening words of a post for lists and search engines.

    Headings, code and tables are skipped unless the post has nothing else.

    Args:
        content: The post content in Markdown.

    Returns:
        Plain text of limited length.
    """
    tokens = markdownParser.parse(content)
    paragraphs = [
        markdownParser.renderer.render([token], markdownParser.options, {})
        for opening, token in zip(tokens, tokens[1:])
        if opening.type == "paragraph_open"
    ]
    source = " ".join(paragraphs) or markdownParser.render(content)
    plainText = html.unescape(nh3.clean(source, tags=set()))
    words = " ".join(plainText.split())
    if len(words) <= SUMMARY_LENGTH:
        return words
    return words[:SUMMARY_LENGTH].rsplit(" ", 1)[0].rstrip(".,;:") + "…"


def estimateReadingMinutes(content: str) -> int:
    """Estimate how long a post takes to read.

    Args:
        content: The post content.

    Returns:
        Whole minutes, at least one.
    """
    return max(1, round(len(content.split()) / WORDS_PER_MINUTE))
