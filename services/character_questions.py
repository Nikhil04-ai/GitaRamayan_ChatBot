"""Exact lookup for character introductions and verified family questions."""

import re
from dataclasses import dataclass

from services.scope import character_aliases
from services.sources import normalize_name, passage_metadata


@dataclass(frozen=True)
class CharacterFact:
    answer: str
    passage_ids: tuple[str, ...]
    supplemental_passage: dict | None = None


_PANDAVAS = CharacterFact(
    "The five Pandava brothers are Yudhishthira [S1], Bhima [S2], Arjuna [S3], Nakula [S4], and Sahadeva [S5].",
    tuple("mahabharata:character:" + name for name in ("yudhishthira", "bhima", "arjuna", "nakula", "sahadeva")),
)
_ARJUNA = CharacterFact(
    "Arjuna is the third Pandava brother in the Mahabharata [S1].",
    ("mahabharata:character:arjuna",),
)
_PANDAVAS_HI = CharacterFact(
    "Kul paanch Pandava bhai the. Unke naam Yudhishthira [S1], Bhima [S2], Arjuna [S3], Nakula [S4] aur Sahadeva [S5] the.",
    _PANDAVAS.passage_ids,
)
_ARJUNA_HI = CharacterFact("Arjuna Mahabharata mein teesre Pandava bhai hain [S1].", _ARJUNA.passage_ids)
_BHISHMA_VOW = {
    "source": "Mahabharata", "score": 1.0,
    "text": ("Devavrata gives up his claim to the throne in favour of Satyavati's future son. "
             "When her father asks about Devavrata's own heirs, he vows lifelong celibacy."),
    "metadata": {"reference": "Mahabharata, Adi Parva, Section C (100)", "edition": "K. M. Ganguli translation",
                 "passage_id": "mahabharata:adi-parva:100", "reference_status": "normalized",
                 "url": "https://en.wikisource.org/wiki/The_Mahabharata/Book_1:_Adi_Parva/Section_C"},
}
_FAMILY_FACTS = {
    ("rama", "father"): CharacterFact("Rama's father is King Dasharatha of Ayodhya [S1].",
                                     ("ramayana:character:dasharatha",)),
    ("rama", "brothers"): CharacterFact("Rama has three brothers: Bharata, Lakshmana, and Shatrughna [S1].",
                                       ("ramayana:character:dasharatha",)),
    ("rama", "children"): CharacterFact("Rama and Sita have two sons, Lava [S1] and Kusha [S2].",
                                       ("ramayana:character:lava", "ramayana:character:kusha")),
    ("pandu", "brothers"): CharacterFact(
        "Pandu has two half-brothers, Dhritarashtra and Vidura [S1].",
        ("mahabharata:character:pandu",),
        {
            "source": "Mahabharata",
            "text": ("In Ganguli's translation of Section CVI, Vyasa fathers Dhritarashtra, Pandu, and Vidura "
                     "with three different mothers. The passage identifies Vidura as the brother of both princes."),
            "score": 1.0,
            "metadata": {
                "passage_id": "mahabharata:adi-parva:106",
                "reference": "Mahabharata, Adi Parva, Section CVI (106)",
                "edition": "K. M. Ganguli translation",
                "reference_status": "normalized",
            },
        },
    ),
}
_RELATIONS = {"father": "father", "brother": "brothers", "brothers": "brothers",
              "sibling": "brothers", "siblings": "brothers",
              "child": "children", "children": "children", "son": "children", "sons": "children"}
_REQUEST = (
    r"(?:(?:who(?: is| are| was| were)?|how many|what (?:are|were)|name|list|"
    r"(?:give|tell) me) )?(?:(?:all|the) |names? (?:of )?)*"
)
_RELATION = r"(?P<relation>father|brothers?|siblings?|children|child|sons?)"
_PERSON = r"(?P<person>rama|pandu)"
_FAMILY_PATTERNS = tuple(re.compile(pattern) for pattern in (
    _REQUEST + _RELATION + r" of " + _PERSON,
    _REQUEST + _PERSON + r"(?:'s)? " + _RELATION + r"(?: names?)?",
    r"how many " + _RELATION + r" (?:does|did) " + _PERSON + r" have",
))
_PANDAVA_LIST = re.compile(_REQUEST + r"pandavas?(?: brothers?)?(?: names?)?")
_ARJUNA_MEMBERSHIP = re.compile(
    r"(?:is )?arjuna (?:is )?(?:(?:a )?pandavas?(?: brothers?)? (?:of|or) (?:a )?kauravas?|"
    r"(?:a )?kauravas? or (?:a )?pandavas?|"
    r"related to (?:the )?mahabharata (?:of|or) (?:the )?ramayan(?:a)?)"
)
_PROFILE_QUESTIONS = (
    re.compile(r"(?:who (?:is|was) |tell me about )(.+?)(?: in (?:the )?(ramayana|mahabharata))?(?: tell me)?"),
    re.compile(r"(.+?) (?:kaun (?:hai|hain|tha|the)|कौन (?:है|हैं|था|थे))"),
)
_SCRIPT_NAMES = {"राम": "rama", "हनुमान": "hanuman", "अर्जुन": "arjuna", "कृष्ण": "krishna"}
_PROFILE_SOURCES = {"ramayana": "ramayana_characters", "mahabharata": "mahabharata_characters"}


def character_fact(question):
    if re.fullmatch(r"भीष्म(?: पितामह)? (?:की प्रतिज्ञा|का व्रत) क्या (?:था|थी)[।?!\s]*", question.strip()):
        return CharacterFact("भीष्म ने राजसिंहासन पर अपना अधिकार छोड़ दिया और आजीवन ब्रह्मचर्य का व्रत लिया, ताकि सत्यवती का पुत्र उत्तराधिकारी बन सके [S1]।",
                             ("mahabharata:character:bhishma",), _BHISHMA_VOW)
    normalized = normalize_name(question).strip(" ?!.,;:\\").replace("’", "'")
    hinglish = re.sub(r"\bpandavo[nm]?\b", "pandava", normalized)
    hinglish = re.sub(r"\b(?:bhaai|bhaiyon|bhaiyo)\b", "bhai", hinglish)
    hinglish = re.sub(r"\b(?:paanch(?:on|o)?|panch(?:on|o)?|saare|sabhi|kul|total)\b", "", hinglish)
    hinglish = re.sub(r"\s+", " ", hinglish).strip()
    if re.fullmatch(r"pandavas?(?: ke| mein)? (?:kitne(?: bhai)?|bhai kitne)(?: the| hain| hai)?", hinglish):
        return _PANDAVAS_HI
    if re.fullmatch(r"(?:mujhe )?pandavas?(?: bhai)?(?: ke)? naam(?: kya)?(?: the| hain| hai| batao| bataiye)?", hinglish):
        return _PANDAVAS_HI
    family = re.fullmatch(r"(pandu|rama) ke (?:kitne bhai|bhai kitne|bhaiyon ke naam|bhai ke naam)(?: the| hain| hai| batao)?", hinglish)
    if family:
        person = family[1]
        fact = _FAMILY_FACTS[person, "brothers"]
        answer = ("Pandu ke do sautelay bhai the, Dhritarashtra aur Vidura [S1]." if person == "pandu" else
                  "Ram ke teen bhai the, Bharata, Lakshmana aur Shatrughna [S1].")
        return CharacterFact(answer, fact.passage_ids, fact.supplemental_passage)
    if re.fullmatch(r"(?:how many|number of) (?:brothers? (?:of |in )?(?:the )?pandavas?(?:'s|')?|pandavas?(?: brothers?)? (?:are|were) there)", normalized):
        return _PANDAVAS
    if _PANDAVA_LIST.fullmatch(normalized):
        return _PANDAVAS
    if re.fullmatch(r"(?:kya )?arjuna (?:pandava(?:s)?|kaurava) (?:hai |tha )?ya (?:kaurava|pandava)(?: hai| tha)?", normalized):
        return _ARJUNA_HI
    if re.fullmatch(r"(?:what (?:was|is) )?bhishma(?:'s| pitama[h]?)?(?: ki kya| ki| ka)? (?:pratigya|pratigyaa|pratijna|pradigya|vow|oath|pledge)(?: kya)?(?: thi| tha)?", normalized):
        answer = ("Bhishma ne rajgaddi par apna adhikar chhod diya aur jeevan bhar brahmacharya ka vrat liya, "
                  "taaki Satyavati ke putra ko rajgaddi mil sake [S1].") if re.search(r"\b(?:ki|kya|thi|pradigya|pratigya)\b", normalized) else (
                  "Bhishma gave up his claim to the throne and vowed lifelong celibacy so Satyavati's son could inherit [S1].")
        return CharacterFact(answer, ("mahabharata:character:bhishma",), _BHISHMA_VOW)
    if _ARJUNA_MEMBERSHIP.fullmatch(normalized):
        return _ARJUNA
    for pattern in _FAMILY_PATTERNS:
        match = pattern.fullmatch(normalized)
        if match:
            return _FAMILY_FACTS.get((match["person"], _RELATIONS[match["relation"]]))
    return None


def profile_passage_ids(question):
    question = re.sub(r"\s+", " ", question.casefold()).strip(" ?!.,।")
    for pattern in _PROFILE_QUESTIONS:
        match = pattern.fullmatch(question)
        if not match:
            continue
        name = normalize_name(_SCRIPT_NAMES.get(match[1], match[1]))
        names = character_aliases().get(name, ())
        if len(names) != 1:
            return ()
        canonical_name = next(iter(names))
        scripture = match[2] if len(match.groups()) == 2 else None
        sources = (_PROFILE_SOURCES[scripture],) if scripture else _PROFILE_SOURCES.values()
        return tuple(passage_metadata(source, character=canonical_name)["passage_id"] for source in sources)
    return ()
