"""Verse concordance and edition-specific readings for frequently confused topics."""

import re
from dataclasses import dataclass

from services.sources import SOURCE_MAP, normalize_name


@dataclass(frozen=True)
class Reading:
    reference: str
    edition: str
    url: str
    text: str


_MANAS = "Tulsidas, Awadhi text (passage summary)"
_READINGS = {
    "manas-line": Reading(
        "Ramcharitmanas, Lanka Kand, after doha 35", _MANAS,
        "https://vedpath.org/en/ramcharitmanas/lankakand/3/",
        "Mandodari reminds Ravana of the small line drawn by Rama's younger brother that Ravana could not cross. "
        "This is a retrospective reference to the line."),
    "manas-shadow": Reading(
        "Ramcharitmanas, Aranya Kand, after doha 23", _MANAS,
        "https://www.hariomgroup.org/hariombooks_shastra/Ramcharitmanas/Mool-Paath/Aranya-Kand.pdf",
        "Before Ravana comes, Rama asks Sita to take shelter in fire. Sita leaves her likeness behind. "
        "Lakshmana is unaware of the substitution."),
    "manas-fire": Reading(
        "Ramcharitmanas, Lanka Kand, chhand before doha 109", _MANAS,
        "https://www.hariomgroup.org/hariombooks_shastra/Ramcharitmanas/Mool-Paath/Lanka-Kand.pdf",
        "In the fire the likeness disappears along with the public stain on Sita's reputation. "
        "Fire takes bodily form and returns Sita to Rama."),
    "shabari-sanskrit": Reading(
        "Valmiki Ramayana, Aranya Kanda 3.74.17", "Sanskrit text, ValmikiRamayan.net",
        "https://www.valmikiramayan.net/aranya/sarga74/aranyasans74.htm",
        "Shabari says “मया तु विविधम् वन्यम् संचितम्” (mayā tu vividham vanyam saṃcitam), "
        "meaning that she gathered various forest foods. This verse says nothing about tasting berries first."),
    "uttara-history": Reading(
        "The Rāmāyaṇa of Vālmīki, vol. VII, Introduction, ‘Who Knows the Uttarakāṇḍa?’",
        "Robert P. Goldman and Sally J. Sutherland Goldman, Princeton University Press",
        "https://www.degruyterbrill.com/document/doi/10.1515/9781400884568-008/html",
        "The transmitted seven-book epic includes Uttarakanda as book seven. In studying its composition, "
        "scholars have argued for a later layer on the basis of other tellings. The editors discuss early "
        "witnesses to some episodes and the limits of dating a book from its absence in another telling. "
        "Traditional inclusion and the date of composition are separate questions."),
    "shambuka-valmiki": Reading(
        "Valmiki Ramayana, Uttara Kanda, chapter 76", "Hari Prasad Shastri translation (passage summary)",
        "https://www.wisdomlib.org/hinduism/book/the-ramayana-of-valmiki/d/doc424850.html",
        "Shambuka identifies himself as a Shudra ascetic. Rama kills him. The narrative connects the event "
        "to the restoration of a Brahmin child's life."),
    "shambuka-manas": Reading(
        "Tulsidas's treatment of Shambuka", "Nidān, December 2013, discussion of Shambuka",
        "https://hasp.ub.uni-heidelberg.de/journals/nidan/article/download/21884/21296/44824",
        "The discussion identifies the Shambuka episode as an omission in Tulsidas's retelling. "
        "There is no parallel killing scene in the Ramcharitmanas to compare verse by verse."),
}


# Each group requires every expression to match. Alternative spellings within an
# expression refer to the same concept. References use the local edition's numbering.
_GITA = (
    (("will|ic(?:hch|ch|h)?ha|marzi", "responsib\\w*|accountab\\w*|zimmedar\\w*|jimm?edar\\w*"), "18.61 5.14 5.15 18.63"),
    (("atm[aan]*|soul|self", "hatya|kill\\w*|murder|paap|sin"), "2.19 2.20 16.2 2.31"),
    (("karma?|phal|fruits?|attachment", "goals?|ambition\\w*|lakshya"), "2.47 2.48 3.19"),
    (("saman|samaan|equal\\w*|impartial\\w*", "dand|punish\\w*|adharm\\w*|wicked"), "9.29 4.8 9.30"),
    (("maya|illusion", "duty|duties|kartavya|action|karma?"), "7.14 3.8 3.19"),
    (("arjuna?", "yudd?h\\w*|yudh|fight\\w*|war|battle", "ahimsa|violen\\w*|nonviolence|kyun|why"), "1.31 2.31 2.38 16.2"),
    (("dharm\\w*|dut(?:y|ies)", "tyag\\w*|renounc\\w*|abandon\\w*|forsak\\w*|surrender\\w*"), "3.35 18.47 18.66"),
    (("prakriti|nature|gunas?", "karma?|karmas?|phal|actions?|fruits?|doer"), "3.27 13.20 13.21 5.14"),
)
_RAMAYANA = (
    (("vali|bali|vaali", "chhip\\w*|chhup\\w*|hid\\w*|conceal\\w*|maar\\w*|kill\\w*|shoot|shot"), "kishkindha:17.21 kishkindha:18.19 kishkindha:18.40"),
    (("sita|seeta", "agni\\s*pariksh?\\w*|fire ordeal|trial by fire|fire test"), "yuddha:116.18 yuddha:118.15 yuddha:118.17"),
    (("sh[uo]+rpanakha|surpanakha", "naak|nak|nose|kaat\\w*|mutilat\\w*"), "aranya:18.17 aranya:18.20 aranya:18.21"),
    (("raja|king|ruler", "pati|husband"), "yuddha:116.19 yuddha:118.14 yuddha:118.15"),
    (("laksh?man\\w*|laxman\\w*", "rekha|line"), "aranya:45.39 aranya:45.40 @manas-line"),
    (("sha?bari|sabari", "ber|berr\\w*|fruit\\w*|jhooth\\w*|tast\\w*"), "aranya:74.17 @shabari-sanskrit"),
    (("sita|seeta", "maya|shadow|likeness", "ravana?|ravan|abduct\\w*|haran"), "aranya:49.16 @manas-shadow"),
    (("ahalya|ahilya|ahalyaa", "stone|patthar|pathar"), "bala:48.29 bala:49.16 bala:49.17"),
    (("uttara?\\s*kand\\w*", "original|scholar\\w*|addition|later|authentic\\w*|praman\\w*"), "@uttara-history"),
    (("rama?|shri ram", "manushya|human|mortal", "bhagwan|divin\\w*|god"), "yuddha:117.11 yuddha:117.12 yuddha:117.13"),
    (("shambuk\\w*|sambuka",), "@shambuka-valmiki"),
)

# Devanagari vowel signs are part of a word even though Python's \b excludes them.
_EPISODE_WORD = r"[\w\u0900-\u0963\u0966-\u097f]"
RAMAYANA_EPISODE_REASON = re.compile(
    rf"(?<!{_EPISODE_WORD})(?:why|reason|kyu[nm]?|kyo[nm]?|क्यों|क्यूँ|क्यूं|किस\s*(?:लिए|कारण)|क्या वजह)(?!{_EPISODE_WORD})"
)
_OTHER_RAMAYANA_EDITION = re.compile(
    r"\bram(?:a)?charit(?:a)?manas\b|\btulsidas\b|\buttara?\s*kand\w*\b|रामचरितमानस|तुलसीदास|उत्तर\s*कां?ड"
)
_RAMAYANA_EPISODES = (
    ((r"hanuma(?:n|na)|हनुमान", r"sita|seeta|सीता", r"ring|ang[uo]+(?:th|t)i|mudrika|अंगूठी|अँगूठी|मुद्रिका"),
     "sundara:36.2 sundara:36.3"),
    ((r"sita|seeta|सीता", r"rama?|shri ram|(?:श्री\s*)?राम", r"forest|exile|van\s*vaas|van\s*vas|वनवास|वन|जंगल"),
     "ayodhya:27.4 ayodhya:27.6"),
    ((r"rama?|shri ram|(?:श्री\s*)?राम", r"exile|van\s*vaas|van\s*vas|वनवास"),
     "ayodhya:18.35 ayodhya:19.8 ayodhya:19.22"),
)


def topic_references(question):
    query = normalize_name(question)
    hits = []
    for scripture, topics in (("gita", _GITA), ("ramayana", _RAMAYANA)):
        for concepts, references in topics:
            if all(re.search(r"\b(?:" + expression + r")\b", query) for expression in concepts):
                hits.extend((scripture, ref) for ref in references.split())
    episode_query = question.casefold()
    if RAMAYANA_EPISODE_REASON.search(episode_query) and not _OTHER_RAMAYANA_EDITION.search(episode_query):
        for concepts, references in _RAMAYANA_EPISODES:
            if all(re.search(rf"(?<!{_EPISODE_WORD})(?:{concept})(?!{_EPISODE_WORD})", episode_query) for concept in concepts):
                hits.extend(("ramayana", ref) for ref in references.split())
                break
    if re.search(r"\bram(?:a)?charit(?:a)?manas\b|\btulsidas\b", query):
        refs = {ref for _, ref in hits}
        if "yuddha:116.18" in refs:
            hits.extend(("ramayana", ref) for ref in ("@manas-shadow", "@manas-fire"))
        if "@shambuka-valmiki" in refs:
            hits.append(("ramayana", "@shambuka-manas"))
    return list(dict.fromkeys(hits))


def topic_rows(store, references, source_filter):
    rows = []
    for scripture, ref in references:
        if source_filter and not set(source_filter).intersection(SOURCE_MAP[scripture]):
            continue
        if ref.startswith("@"):
            if source_filter and not set(SOURCE_MAP[scripture]).issubset(source_filter):
                continue
            reading = _READINGS[ref[1:]]
            rows.append({"source": reading.reference.split(",")[0], "score": 1.0, "text": reading.text, "topic_ref": ref,
                         "metadata": {"passage_id": ref[1:], "reference": reading.reference,
                                      "edition": reading.edition, "url": reading.url, "reference_status": "normalized"}})
        else:
            kanda, _, verse_id = ref.rpartition(":")
            chapter, verse = verse_id.split(".")
            row = store.get_by_verse_id(chapter, verse, scripture=scripture, kanda=kanda, source_filter=source_filter)
            if row:
                # Indexed chunks can start mid-word or contain unrelated Q&A. Look up
                # the whole verse translation and keep commentary out of comparison evidence.
                text = "\n".join(filter(None, (row.get("sanskrit"), row.get("translation"))))
                if text:
                    rows.append({**row, "text": text, "score": 1.0, "topic_ref": ref})
    return rows
