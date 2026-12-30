"""The songwriter: turns an idea into a song sheet (style, lyrics, tempo, key) in the form one music model reads.

Whatever the user set by hand is told to the writer and is no field of its form, so it can neither be changed nor written over."""
import json
import re
from pathlib import Path

from .. import tool_calls
from . import writer_agent
from .agentic_writer import _json

LANGUAGES = {"en": "English", "pl": "Polish", "af": "Afrikaans", "ar": "Arabic", "bg": "Bulgarian", "yue": "Cantonese", "zh": "Chinese", "hr": "Croatian", "cs": "Czech", "da": "Danish",
             "nl": "Dutch", "fi": "Finnish", "fr": "French", "de": "German", "el": "Greek", "he": "Hebrew", "hi": "Hindi", "hu": "Hungarian", "id": "Indonesian", "it": "Italian",
             "ja": "Japanese", "ko": "Korean", "la": "Latin", "lt": "Lithuanian", "ms": "Malay", "no": "Norwegian", "fa": "Persian", "pt": "Portuguese", "ro": "Romanian", "ru": "Russian",
             "sr": "Serbian", "sk": "Slovak", "es": "Spanish", "sw": "Swahili", "sv": "Swedish", "tl": "Tagalog", "th": "Thai", "tr": "Turkish", "uk": "Ukrainian", "vi": "Vietnamese"}
KEYS = [f"{root} {quality}" for quality in ("major", "minor") for root in ("C", "C#", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")]
METERS = ["4/4", "3/4", "6/8", "2/4"]
FIELDS = ("title", "language", "singer", "bpm", "key", "meter", "style", "lyrics", "seconds")
BPM = (30, 300)

HOW = """# Your task
You are a songwriter and producer with one task: turn the request below into one finished song sheet for a music model, which sings and plays exactly what the sheet says. Work with your tools, one call a turn, until submit_song accepts the sheet:
1. list_facts: take the request apart. You are then told how this music model wants its sheet written.
2. read_guide: when the song is of one of the genres it lists, read that guide, or both for a mix, before you write.
3. submit_song: hand in the finished sheet. It is held against your facts; when something is wrong you are told what, you put that right, keep the rest word for word, and submit again.

# The request comes first
- Every fact of the request is on the sheet: what the song is about, who sings and how, genre, mood, speed, instruments, language, wished words, what it must not have.
- What the user already set is fixed. Fit everything you write to it.
- What the request leaves open is yours to decide, the way a good producer of that genre would. Never ask.
- The subject may be anything, rude, dark or explicit included: write it the way the request means it, without softening it."""

_LIST = tool_calls.tool("list_facts", "Take the request apart before you write. Everything you list has to be on the song sheet.", {
    "facts": {"type": "array", "items": {"type": "string"},
              "description": "Every single thing the request states, each on its own, in the request's own words: subject, story, singer, genre, mood, speed, instruments, language, wished words, what is unwanted. "
                             'Nothing the request does not say. For "a fast punk song in German about missing the last bus, girl singer, no solo": '
                             '["about missing the last bus", "fast", "punk", "in German", "a girl singer", "no solo"].'},
    "names": {"type": "array", "items": {"type": "object", "properties": {"name": {"type": "string"}, "from": {"type": "string"}}},
              "description": 'Every proper name in the request, spelled as there: people, bands, places, with "from" "". Empty when it has none.'}})

_NAMES = ("The music model knows no artists: where the request names a singer or band as a model for the sound, the style describes that sound and voice in plain words, without the name. "
          "Names of whom or what the song is about belong in the lyrics.")

LYRICS = """# Lyrics
- Sections, each under its tag on a line of its own, with an empty line between sections: [Intro], [Verse 1], [Pre-Chorus], [Chorus], [Verse 2], [Bridge], [Guitar Solo], [Final Chorus], [Outro]. Tags are English in every language.
- {tags}
- Outside the brackets stands only what is sung: no notes on instruments, scratches, length, fading or mood. Backing vocals go in (parentheses). A tag with nothing under it is an instrumental passage.
- Every section is written out in full. The chorus is written again each time it returns.
- A sung line is one phrase of 5 to 11 syllables, and lines that answer each other are equally long.
- A rapped line in a verse fills its whole bar: 11 to 16 syllables with a rhyme inside, such as "I count the empty bottles on the counter while the kettle starts to sing". Shorter lines leave holes, and the music model fills them by singing slowly.
- Every second line rhymes, or each pair of lines. Before you write a line, know the word it ends on.
- The chorus says the one thing the song is about, in words short enough to sing along. Each verse adds something new: what happens, where, what someone does or sees.
- Tell it with real things from this story, in the voice of its singer. Leave out the stock words of song lyrics: neon, echoes, shadows, shattered, whispers in the dark, endless skies, hearts on fire.
- Rhyme by sound, and never bend a sentence out of shape or bring in a comparison only for a rhyme. Numbers are written as words."""
HINTS = "A main section's tag carries one short note on its sound after a dash: [Verse 1 - whispered, piano only], [Hook - scratches]. One note, not a list."
PLAIN = "Tags are bare, the section and nothing else: [Verse], [Chorus]. How a section sounds is said in the style."
FOREIGN = "- Write as a native songwriter of the language does, never as a translation: natural word order, correct endings, every accent and special letter."
POLISH = ("- Polish: every ą ć ę ł ń ó ś ź ż in its place, correct cases and genders (a woman sings \"zrobiłam\", a man \"zrobiłem\"). The stress lies on the second-last syllable, so end the lines on words of two or three syllables and rhyme "
          "from the stressed vowel on: \"kawa / zabawa\". Do not rhyme only verb endings with each other.")
INSTRUMENTAL = """# Lyrics
This song has no singing. The lyrics are only section tags, each on its own line: [Intro], [Theme], [Breakdown], [Solo], [Outro]. No line of words.
- {tags}"""
SETTINGS = """# Settings
- bpm: a whole number that fits genre and mood. Ballad 60-80, boom bap 84-96, trap 130-160, fast or aggressive rap 140-170, pop 95-125, rock 110-150, house 120-128, techno 128-140, drum and bass 170-176, punk and metal 140-200. A speed the request gives stays exactly as it is.
- key: a root and major or minor, such as "A minor".
- meter: 4/4 for almost everything, 3/4 for a waltz, 6/8 for a swaying ballad.
- seconds: about 4 for each sung line (2 for rap and very fast songs), and 10 to 15 for each intro, solo and outro. A full song with two verses and three choruses takes 150 to 240."""


SINGER = """# Singer
Decide who sings before you write style and lyrics. The request decides; what it leaves open you pick to fit genre and story.
- singer: woman or man first, then age, register and manner, and for more than one voice who has which part. "woman, low and smoky, half spoken in the verses" or "young man, raspy rapper; a choir of women in the chorus".
- The music model reads only style and lyrics, so the style carries this same voice in its own form, age and manner included, and the lyrics are told from this person's side."""


GENRES = Path(__file__).resolve().parents[1] / "presets" / "song_genres.md"


def genre_guides():
    """How a genre is built and worded; the writer looks up the one it needs."""
    parts = re.split(r"^=== (\w+)\n", GENRES.read_text(encoding="utf-8"), flags=re.M)
    return [writer_agent.Guide(name, body.split("\n", 1)[0], lambda body=body: body.split("\n", 1)[1].strip()) for name, body in zip(parts[1::2], parts[2::2])]


def _tool(open_fields, limits):
    shapes = {
        "title": {"type": "string", "description": "The song's name, in the language of the song."},
        "language": {"type": "string", "enum": list(LANGUAGES), "description": "The code of the language that is sung: en, pl, de. en for an instrumental."},
        "singer": {"type": "string", "description": "Who sings and how, in 4 to 20 English words, woman or man first. Empty only for a song without singing."},
        "bpm": {"type": "integer", "description": "Beats per minute."},
        "key": {"type": "string", "enum": KEYS, "description": 'Such as "A minor".'},
        "meter": {"type": "string", "enum": METERS, "description": "The time signature."},
        "style": {"type": "string", "description": f"How the song sounds, in English, at most {limits['style']} characters."},
        "lyrics": {"type": "string", "description": f"The whole lyrics with their section tags, at most {limits['lyrics']} characters."},
        "seconds": {"type": "integer", "description": f"How long the song is, at most {limits['seconds']}."},
    }
    return tool_calls.tool("submit_song", "Hand in the finished song sheet.", {name: shapes[name] for name in FIELDS if name in open_fields})


def sung_lines(lyrics):
    return [line for line in lyrics.splitlines() if re.sub(r"\[[^\]]*\]", "", line).strip()]


_VOWELS = re.compile(r"[aeiouyàáâãäåæèéêëìíîïòóôõöøùúûüýąęóěůőűăâîаеёиіїоуыэюяєαεηιουωάέήίόύώ]+", re.I)
LONGEST = 16  # syllables a singer gets into one line
LONGEST_RAP = 26
SHORTEST_RAP = 10  # below this a music model sings the bar instead of rapping it
_RAP = re.compile(r"(?i)\b(rap|rapped|rapper|hip.?hop|boom.?bap|trap|drill|grime)\b")


def syllables(line):
    """How many syllables a line has, near enough: its groups of vowels. 0 for a script without vowel letters."""
    return len(_VOWELS.findall(re.sub(r"\[[^\]]*\]|\([^)]*\)", "", line)))


_ALIKE = str.maketrans({"ó": "u", "ż": "z", "ź": "z", "ś": "s", "ć": "c", "ń": "n", "ł": "l", "ą": "o", "ę": "e", "y": "i", "w": "f", "d": "t", "b": "p", "g": "k"})


def _ending(line):
    """How a Polish line ends for the ear, near rhymes counted as rhymes: from its second-last vowel, or the last one of a one-syllable word."""
    word = (re.findall(r"[^\W\d_]+", re.sub(r"\([^)]*\)|\[[^\]]*\]", "", line).lower()) or [""])[-1]
    word = re.sub(r"i(?=[aąeęoóu])", "", word.replace("rz", "ż").replace("ch", "h"))
    vowels = [match.start() for match in re.finditer(r"[aeiouyąęó]", word)]
    return (word[vowels[-1]:] if vowels else word).translate(_ALIKE), "".join(word[at] for at in vowels[-2:]).translate(_ALIKE)


def verse_lines(lyrics):
    """What is said in the verses, without intro, hook and backing vocals."""
    parts = re.split(r"(?m)^\s*\[([^\]]*)\]\s*$", lyrics)
    return [line for tag, body in zip(parts[1::2], parts[2::2]) if "verse" in tag.lower() for line in body.splitlines() if syllables(line)]


def unrhymed(lyrics):
    """The lines of a Polish song that rhyme with none of the three lines before or after them in their section."""
    alone = []
    for section in re.split(r"(?m)^\s*\[[^\]]*\]\s*$|\n\s*\n", lyrics):
        lines = [line for line in section.splitlines() if _ending(line)[0]]
        ends = [_ending(line) for line in lines]
        alone += [line for index, line in enumerate(lines) if len(lines) > 2 and line not in alone
                  and not any(ends[index] == ends[other] for other in range(max(0, index - 3), min(len(lines), index + 4)) if other != index and lines[other] != line)]
    return alone


def rhyme_faults(sheet):
    """Polish is written as it sounds, so its rhymes can be counted."""
    sung = set(sung_lines(sheet["lyrics"]))
    alone = unrhymed(sheet["lyrics"]) if sheet["language"] == "pl" else []
    return [f"{len(alone)} of {len(sung)} lines rhyme with no line near them. Rewrite these, choosing first the word each line ends on, so that lines rhyme in pairs: "
            + "; ".join(f'"{line.strip()}"' for line in alone[:8])] if len(alone) > len(sung) * .4 else []


def text(sheet):
    """The sheet as a person reads it."""
    head = [f"{name}: {sheet[name]}" for name in ("title", "language", "singer", "bpm", "key", "meter", "seconds") if sheet.get(name)]
    return "\n".join(head) + f"\n\n# Style\n{sheet.get('style', '')}\n\n# Lyrics\n{sheet.get('lyrics', '')}"


def form_faults(sheet, open_fields, limits, instrumental):
    """What the music model could not use: only what can be counted."""
    found = []
    for name in ("style", "lyrics"):
        if name in open_fields and not sheet[name].strip():
            found.append(f"the {name} is empty")
        elif name in open_fields and len(sheet[name]) > limits[name]:
            found.append(f"the {name} has {len(sheet[name])} characters; the music model reads {limits[name]}, shorten it")
    if "bpm" in open_fields and not BPM[0] <= sheet["bpm"] <= BPM[1]:
        found.append(f"bpm {sheet['bpm']} is not between {BPM[0]} and {BPM[1]}")
    for name, known in (("key", KEYS), ("meter", METERS), ("language", LANGUAGES)):
        if name in open_fields and sheet[name] not in known:
            found.append(f'{name} "{sheet[name]}" is not one of: {", ".join(known)}')
    if "seconds" in open_fields and not 10 <= sheet["seconds"] <= limits["seconds"]:
        found.append(f"seconds {sheet['seconds']} is not between 10 and {limits['seconds']}")
    sung = sung_lines(sheet["lyrics"])
    if "singer" in open_fields and sung and not sheet["singer"].strip():
        found.append("the singer is empty; say who sings: woman or man, then age, register and manner")
    if "lyrics" in open_fields and sheet["lyrics"].strip():
        if not re.search(r"(?m)^\s*\[[^\]]+\]\s*$", sheet["lyrics"]):
            found.append("the lyrics have no section tags such as [Verse 1] and [Chorus] on lines of their own")
        if instrumental and sung:
            found.append(f'the song has no singing, but the lyrics have words: "{sung[0]}"')
        elif not sung and instrumental is False:
            found.append("the lyrics have no words to sing")
        numbers = [line for line in sung if re.search(r"\d", line)]
        if numbers:
            found.append(f'a singer reads digits wrong; write the number as words, or take the line out if it is a note and no lyric: "{numbers[0]}"')
        # a backing vocal is short; a long one is the writer talking to itself
        notes = [line for line in sung if re.search(r"\([^)]*:[^)]*\)", line) or any(len(part.split()) > 9 for part in re.findall(r"\(([^)]*)\)?", line))]
        if notes:
            found.append(f'everything outside [square brackets] is sung aloud, notes on the sound too; move it into the section tag or take it out: "{notes[0]}"')
        mixed = [word for line in sung for word in re.findall(r"\w+", line) if re.search(r"[A-Za-z]", word) and re.search(r"[\u0370-\u04ff\u3040-\u9fff]", word)]
        if mixed:
            found.append(f'"{mixed[0]}" mixes letters of two alphabets')
        rap = _RAP.search(sheet["style"])
        longest = LONGEST_RAP if rap else LONGEST
        long = [line for line in sung if syllables(line) > longest]
        if long:
            found.append(f"{len(long)} lines are too long to sing in one breath (over {longest} syllables), break them up or shorten them: " + "; ".join(f'"{line}"' for line in long[:3]))
        bars = sorted(syllables(line) for line in verse_lines(sheet["lyrics"])) if rap else []
        if bars and bars[len(bars) // 2] < SHORTEST_RAP:
            found.append(f"the rapped verse lines have about {bars[len(bars) // 2]} syllables, so they would be sung slowly; write every verse line as a full bar of 11 to 16 syllables, for example by joining two short lines into one")
    tags = [tag.strip() for tag in sheet["style"].split(",") if tag.strip()]
    if limits.get("tags") and "style" in open_fields and (len(tags) > limits["tags"] or any(len(tag.split()) > 2 for tag in tags)):
        found.append(f"the style has to be at most {limits['tags']} tags of one or two words each; it has {len(tags)}: " + ", ".join(tags))
    if limits.get("tags") and "style" in open_fields and sung and not {"male", "female"} & {tag.lower() for tag in tags}:
        found.append('the style names no singer the model knows: one tag has to be "male" or "female", and the timbre another tag of one word')
    seconds = sheet.get("seconds")
    if seconds and sung and {"seconds", "lyrics"} & set(open_fields):
        if len(sung) * 1.5 > seconds:
            found.append(f"{len(sung)} sung lines do not fit into {seconds} seconds: " + ("give the song more seconds" if "seconds" in open_fields else "write fewer lines"))
        elif len(sung) * 9 + 60 < seconds:
            found.append(f"{len(sung)} sung lines are too few for {seconds} seconds: " + ("give the song fewer seconds" if "seconds" in open_fields else "write more verses"))
    return found


CHECK = """You check a song sheet written for a music model against the facts of the request it was written from. You did not write it. Judge the song that comes out of this sheet alone: its style says how it sounds, its lyrics are sung word for word, its settings give speed, key and length.
Reply with one JSON object on one line: {"facts": ["1 | slow brushed drums | shown", "2 | | missing", ...], "faults": []}
- "facts": one line for each numbered fact, in order: its number, the two to four words of the sheet that show it best, copied, or nothing when there are none, and then "shown", "missing", or "different" when the sheet has something else in its place. The same thing in other words or in the song's language counts as shown, and so does something unwanted that is left out.
- "faults": what a listener would stumble over, the worst first, at most three and usually none. Each quotes the line and says what is wrong: a line in another language than the song's or not correct in it, a line that makes no sense, words that are no lyrics but would be sung, a sung section that is named but not written out (an [Intro], [Solo], [Outro] or other instrumental passage rightly has no words), a style that contradicts the request, the lyrics or itself. Taste is no fault, and neither is anything rude or explicit."""
TAGS = """
This music model reads its style as a handful of single common tags. Of a singer they can say "male" or "female" and one timbre such as raspy, deep, soft or powerful, of a genre the nearest common one: a fact given in that short form is shown."""
_VERDICT = {"type": "object", "properties": {
    "facts": {"type": "array", "items": {"type": "string", "maxLength": 100}},
    "faults": {"type": "array", "maxItems": 3, "items": {"type": "string", "maxLength": 240}}}}


def faults(ask, request, sheet, facts, tags=False):
    """What a reader in a fresh context finds wrong with the sheet."""
    schema = {**_VERDICT, "properties": {**_VERDICT["properties"], "facts": {**_VERDICT["properties"]["facts"], "maxItems": len(facts)}}}
    listed = "\n".join(f"{number}. {fact}" for number, fact in enumerate(facts, 1))
    system = CHECK + TAGS if tags else CHECK
    verdict = _json(ask(system, f"# Request\n{request}\n\n# Facts\n{listed}\n\n# Song sheet\n{text(sheet)}", schema), ("facts",)) or {}
    return ([f'"{facts[number - 1]}" is ' + ("missing" if state == "missing" else f'not what the sheet has: "{quote}"')
             for number, quote, state in writer_agent._verdicts(verdict.get("facts", [])) if state != "shown" and 0 < number <= len(facts)]
            + writer_agent._texts(verdict.get("faults", [])))


def _polish(request, language):
    return language == "pl" or not language and bool(re.search(r"(?i)\bpolish\b|\bpolsk|\bpo polsku\b|[ąćęłńśźż]", request))


def write(turn, ask, request, fixed, style_brief, limits, instrumental, hints):
    """(sheet, what the writer did). `fixed` holds what the user set; `instrumental` is True, False, or None when the request decides."""
    open_fields = [name for name in FIELDS if name not in fixed and not (name == "singer" and instrumental)]
    singer = fixed.get("singer")
    lyrics = (INSTRUMENTAL if instrumental else LYRICS).format(tags=HINTS if hints else PLAIN)
    if not instrumental:
        lyrics += ("" if fixed.get("language") == "en" else "\n" + FOREIGN) + ("\n" + POLISH if _polish(request, fixed.get("language")) else "")
    if instrumental is None:
        lyrics += "\n- Only when the request wants no singing: the lyrics are nothing but section tags."
    brief = [part for part, wanted in ((SINGER, "singer" in open_fields), (style_brief, "style" in open_fields), (lyrics, "lyrics" in open_fields), (SETTINGS, {"bpm", "key", "meter", "seconds"} & set(open_fields))) if wanted]
    choices = [f"{name}: {fixed[name]}" for name in ("title", "bpm", "key", "meter", "seconds") if name in fixed]
    if "language" in fixed:
        choices.append(f"Language that is sung: {LANGUAGES[fixed['language']]}")
    if instrumental is not None:
        choices.append("Singing: none, this is an instrumental" if instrumental else "Singing: yes")
    if singer:
        choices.append(f"Singer: {singer}")
    choices += [f"The {name}, finished:\n{fixed[name]}" for name in ("style", "lyrics") if name in fixed]

    def sheet_of(given):
        return {"singer": "", **given, **fixed}

    def check(draft, given, facts, names):
        sheet = sheet_of(given)
        found = form_faults(sheet, open_fields, limits, instrumental)
        # a sheet the model cannot use is put right before anybody reads it
        # the music model hears of the singer only through the style, so the reader must not find the voice in the singer's line
        heard = {**sheet, "singer": ""} if "style" in open_fields else sheet
        return found or (rhyme_faults(sheet) if "lyrics" in open_fields else []) + faults(ask, f"{request}\nSinger: {singer}" if singer else request, heard, facts + ([f"the singer: {singer}"] if singer else []), bool(limits.get("tags")))

    task = writer_agent.Task("\n\n".join(brief), request, choices, check=check, submit=_tool(open_fields, limits), spellings=lambda names: _NAMES,
                             text=lambda given: json.dumps(given, ensure_ascii=False), how=HOW, listing=_LIST, guides=genre_guides())
    written, steps = writer_agent.run(turn, task)
    return sheet_of(json.loads(written)), steps
