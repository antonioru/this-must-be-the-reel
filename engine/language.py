"""The rules that depend on the language spoken in the recording.

How its words are compared, which of them say little, and how fast people talk.

English has rules of its own, tuned on real recordings: here, in script.normalize and in
caption_words.words. All the other languages share one set, made for no one of them, and Italian
has a few more: its numbers, which people write in words and the recognition in digits, its
everyday words and its pace.
"""

from __future__ import annotations

import logging
import re
import unicodedata

from shared import Project, Span, Word

log = logging.getLogger(__name__)

# ponytail: one for the whole process, as a command works on one reel (`of`). An argument of every
# function here if one ever works on two
current, sure = "en", True


def of(project: Project) -> None:
    """From here on, it is about this reel."""
    global current, sure
    current, sure = project.language, project.language_sure


# ---------- another language than the one chosen ----------

# the page asks which one it is, then (ui/src/jobs.ts)
OTHER = "This seems to be another language than the one that was chosen."
# all of them rare in the other languages here, if they are words there at all
_ENGLISH = frozenset("the and you that this with what have".split())
# Measured on six reels in English and on short talks by the voices of macOS, one in English and 21
# in the other languages: the English model is unsure of 1-2 % of the words of English and 39-84 %
# of the others', and hears 3.0-3.4 words a second in the reels. Of what the other model hears,
# those English words are 7-15 % in English, and none in any other
UNSURE_MAX, WORDS_MIN, ENGLISH_MIN = 0.25, 1.0, 0.03


def doubt(heard: list[Word], voiced: list[Span]) -> bool:
    """Whether it is not the language that was chosen, by what was heard.

    It is another one than English, or English after all. Never once the user has said so when
    asked, as a strong accent sounds much the same.
    """
    if sure or not heard and not voiced:
        return False
    if current != "en":
        return sum(
            w in _ENGLISH for x in heard for w in re.findall("[a-z]+", x.text.lower())
        ) > ENGLISH_MIN * len(heard)
    unsure = sum(w.conf < 0.7 for w in heard) / max(1, len(heard))
    log.info("unsure of %.0f %% of the words", 100 * unsure)
    return unsure > UNSURE_MAX or len(heard) < WORDS_MIN * sum(v.end - v.start for v in voiced)


# ---------- words that say little ----------

_EVERYDAY = {
    "en": frozenset(
        "a an the and or but so of to in on at for with by from as is are was were be been it "
        "its this that these those i you he she we they me my your our their them his her do "
        "dont does doesnt not no just more than then very can will would what who how when there "
        "here like up out about into if too even have has had am us would could should were "
        "now".split()
    ),
    "it": frozenset(  # those of over three letters, without accents
        "della dello delle degli dalla dallo dalle dagli nella nello nelle negli sulla sullo "
        "sulle sugli alla allo alle agli come sono siamo siete essere stato stata erano hanno "
        "abbiamo avete questo questa questi queste quello quella quelli quelle anche ancora "
        "quando quanto perche dove cosa molto poco tutto tutta tutti tutte loro nostro nostra "
        "vostro vostra quindi allora pero cosi invece senza proprio dopo prima adesso ecco cioe "
        "comunque magari oppure mentre".split()
    ),
}
# The words for "not" that are as short as "the" (minor): without one, a sentence says the opposite
NOT = frozenset("not no non ne ni pas nao nem nie nu ei nav не ни нет ні δεν μην".split())
# Sounds of somebody who thinks. For the other languages only those that are a word in none of
# them: "um" is Portuguese for "a", "er" is German for "he"
_FILLERS = {
    "en": frozenset("um uh erm er ah eh hmm mm uhm ehm oh".split()),
    "": frozenset(
        "uh uhm ehm eehm hm hmm mm mmm eh ah oh euh heu ahm ohm эм эмм мм ммм хм εμ".split()
    ),
}


def minor(word: str) -> bool:
    """Whether a word (script.normalize) says little by itself: "the", "of", "now"."""
    if word in _EVERYDAY.get(current, ()):
        return True
    # ponytail: elsewhere the short ones are, most often. A list like the two above for a language
    # where that pairs wrong words
    return current != "en" and len(word) <= 3 and word.isalpha()


def filler(word: str) -> bool:
    """Whether a word says nothing in this language, as "um" does in English."""
    return word in _FILLERS.get(current, _FILLERS[""])


# ---------- words as they are compared ----------

_ONES = (
    "zero uno due tre quattro cinque sei sette otto nove dieci undici dodici tredici quattordici "
    "quindici sedici diciassette diciotto diciannove"
).split()
_TENS = "_ _ venti trenta quaranta cinquanta sessanta settanta ottanta novanta".split()


def italian(n: int) -> str:
    """324 is "trecentoventiquattro": one word, up to a million."""
    if n < 20:
        return _ONES[n]
    if n < 100:
        tens, one = _TENS[n // 10], n % 10
        # ventuno, ventidue
        return tens[:-1] + _ONES[one] if one in (1, 8) else tens + (_ONES[one] if one else "")
    if n < 10**6:
        size, first, more = (1000, "mille", "mila") if n >= 1000 else (100, "cento", "cento")
        return (first if n < 2 * size else italian(n // size) + more) + (
            italian(n % size) if n % size else ""
        )
    size, first, more = (
        (10**9, "un miliardo", "miliardi") if n >= 10**9 else (10**6, "un milione", "milioni")
    )
    return (first if n < 2 * size else f"{italian(n // size)} {more}") + (
        f" {italian(n % size)}" if n % size else ""
    )


# %, €, $ and & as they are said, without accents: the recognition writes now the sign and now the
# word, and a sign with a space before it is a word too
_SIGNS = {
    "bg": ("процента", "евро", "долара", "и"),
    "cs": ("procent", "eur", "dolaru", "a"),
    "da": ("procent", "euro", "dollar", "og"),
    "de": ("prozent", "euro", "dollar", "und"),
    "el": ("τοισ εκατο", "ευρω", "δολαρια", "και"),
    "es": ("por ciento", "euros", "dolares", "y"),
    "et": ("protsenti", "eurot", "dollarit", "ja"),
    "fi": ("prosenttia", "euroa", "dollaria", "ja"),
    "fr": ("pour cent", "euros", "dollars", "et"),
    "hr": ("posto", "eura", "dolara", "i"),
    "hu": ("szazalek", "euro", "dollar", "es"),
    "it": ("per cento", "euro", "dollari", "e"),
    "lt": ("procentu", "euru", "doleriu", "ir"),
    "lv": ("procenti", "eiro", "dolari", "un"),
    "mt": ("fil-mija", "ewro", "dollaru", "u"),
    "nl": ("procent", "euro", "dollar", "en"),
    "pl": ("procent", "euro", "dolarow", "i"),
    "pt": ("por cento", "euros", "dolares", "e"),
    "ro": ("la suta", "euro", "dolari", "si"),
    "ru": ("процентов", "евро", "долларов", "и"),
    "sk": ("percent", "eur", "dolarov", "a"),
    "sl": ("odstotkov", "evrov", "dolarjev", "in"),
    "sv": ("procent", "euro", "dollar", "och"),
    "uk": ("відсотків", "євро", "доларів", "і"),
}


def words(text: str) -> list[str]:
    """What script.normalize does for English, for the other languages.

    Words without capitals and accents, cut at an apostrophe or a hyphen ("l'anno" is l, anno).
    Without accents, "e'" and "è" are the same, as are the "ё" and "е" of Russian. The captions
    still show what was written.
    """
    s = "".join(
        c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c)
    )
    s = re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", "", s)  # 1.500 is 1500
    s = re.sub(r"([€$])\s*(\d[\d,]*)", r"\2 \1 ", s)  # as it is said
    for sign, said in zip("%€$&", _SIGNS.get(current, ())):
        s = s.replace(sign, f" {said} ")
    if current == "it":
        s = re.sub(r"(?<=\d),(?=\d)", " virgola ", s)
        s = re.sub(r"\d{1,9}", lambda m: italian(int(m[0])), s)
    if current == "el":
        s = re.sub(r"σ\b", "", s)  # the recognition loses it at a word's end
    # ponytail: in the rest a number stays in digits, as the recognition writes it, so
    # "zweihundert" in a script is a word heard otherwise
    return re.findall(r"[^\W_]+", s)


# ---------- pace ----------

# syllables per second of runtime that every scene is brought towards. The reference reels, in
# English, have 4.56-4.95 (by the same counter). Italian is spoken 1.13 times as fast (6.99 and
# 6.19 syllables a second: Pellegrino, Coupé and Marsico, Language 87, 2011). Most of the others
# are faster than English too, so theirs is too low, if anything, and hurries nobody
PACE = {"it": 5.4}


def pace() -> float:
    """How many syllables a second people speak in this language."""
    return PACE.get(current, 4.8)


def syllables(word: str) -> int:
    """Roughly, how many syllables a word (script.normalize) has.

    Groups of vowels, in Latin, Cyrillic and Greek letters. In English, less a silent final e.
    """
    # ponytail: about ±10% per word, which evens out over a scene; use CMUdict if pace needs better
    k = len(re.findall("[aeiouyæøœаеиоуыэюяєαεηιουω]+", word))
    if current == "en" and k > 1 and word.endswith("e") and not word.endswith(("le", "ee")):
        k -= 1  # "make", not "table" or "free"
    return max(1, k, len(word) * word.isdigit())  # one or more a digit
