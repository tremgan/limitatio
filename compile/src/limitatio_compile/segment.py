"""Decoding a Limitatio description: markup in, text out.

Measured over the 4,953 live limitation blocks (2026-12): 85% carry <br>, 48%
carry a bold run, and splitting on the markup yields segments averaging 168
characters with only 2 over 1,500. The markup is the author's own division of
the text and it is the same markup in all three official languages, so it is
the one structure signal this pipeline can read without a word list.

Nothing here decides what a sentence means. Routing used to, and it lived in
this module, which made the model path depend on a German cue list: a cue
anywhere in a <br>-delimited segment filed the whole segment, so an indication
beside a stopping rule went to `obligation` and the model was never shown it,
across 426 of 1,600 texts. `route` holds that now, where being
language-specific is the module's stated job.
"""

import html as _html
import re

SPLIT = re.compile(r"<br\s*/?>|</p>|</div>|</li>|</tr>", re.IGNORECASE)

# Only strip real tags. The source text carries raw unescaped "<" in clinical
# thresholds such as "<25 nmol/l", and a greedy r"<[^>]+>" eats everything up to
# the next genuine tag, silently deleting conditions. Found by spans.verify.
_TAGS = (
    "br|p|b|strong|em|i|u|a|span|div|ul|ol|li|table|thead|tbody|tr|td|th"
    "|html|head|body|title|meta|link|font|sub|sup|h[1-6]|hr|center|o:p"
)
TAG = re.compile(rf"</?(?:{_TAGS})\b[^>]*>", re.IGNORECASE)
DROP = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
# A declaration or a comment, which `TAG` does not match because it has no tag
# name: 126 blocks are a whole HTML document and 65 of them put a literal
# "<!DOCTYPE html>" at the head of the text the compiler is given. Anchored on
# "<!" so the raw "<" in a threshold such as "<25 nmol/l" is untouched.
DECL = re.compile(r"<!--.*?-->|<![^>]*>", re.DOTALL)
BOLD = re.compile(r"<(?:b|strong)>(.*?)</(?:b|strong)>", re.IGNORECASE | re.DOTALL)


class Segmenter:
    """The markup dialect, and no opinion about the text it decodes.

    An object rather than four functions because the dialect is the state --
    which tags are real, which of them the author uses as a line break, what
    counts as a declaration -- and because that state is the one part of the
    old module that holds for German, French and Italian alike. A second
    language needs another `route.Router`, never another Segmenter.
    """

    def __init__(self) -> None:
        self.tag, self.drop, self.decl, self.bold, self.split = TAG, DROP, DECL, BOLD, SPLIT

    def plain(self, html: str) -> str:
        t = self.decl.sub(" ", self.drop.sub(" ", html or ""))
        return re.sub(r"\s+", " ", _html.unescape(self.tag.sub(" ", t))).strip()

    def segments(self, html: str) -> list[str]:
        return [s for s in (self.plain(p) for p in self.split.split(html or "")) if s]

    def lines(self, html: str) -> str:
        """The whole text with the author's line breaks kept.

        `plain` collapses them to a space, which runs two sentences together at
        5,054 of 17,072 breaks and leaves a <li> list as one unpunctuated run:
        BCG-medac's three alternative indications arrive as a single sentence
        with nothing to tell the members apart. A model reading the block needs
        the breaks; `spans.norm` flattens whitespace before every substring
        test, so a span copied across one still verifies against `text`.
        """
        return "\n".join(self.segments(html))

    def titles(self, html: str) -> list[str]:
        """Bolded runs, which in practice hold the indication heading."""
        return [t for p in self.bold.findall(html or "") if (t := self.plain(p))]


#: ponytail: one dialect, so one instance. A second would mean the feed started
#: emitting markup this one mis-reads, which is a reason to measure, not to
#: parameterise now.
MARKUP = Segmenter()
