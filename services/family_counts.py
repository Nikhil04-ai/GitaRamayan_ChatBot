"""Conservative evidence checks for numerical family questions outside the verified family facts."""

import re

from services.scope import canonicalize_query_aliases, character_aliases


_RELATIONS = {"brothers": "brother", "sisters": "sister", "sons": "son", "daughters": "daughter",
              "children": "child", "siblings": "sibling"}
_HINDI = {"bhai": "brothers", "behen": "sisters", "bete": "sons", "betiyan": "daughters", "bachche": "children"}
_NUMBERS = "one two three four five six seven eight nine ten eleven twelve".split()
_NUMBER = r"(?P<count>\d+|" + "|".join(_NUMBERS) + ")"


def family_count_reading(question, sources):
    """Return a supported count and its citations, or an explicit unknown total."""
    query = question.casefold().replace("’", "'")
    en = re.search(r"\bhow many (brothers?|sisters?|sons?|daughters?|children|siblings?) (?:did |does |of |had )?([a-z]+)\b", query)
    hi = re.search(r"\b([a-z]+) ke (?:kul )?(?:kitne|kitni) (bhai|behen|bete|betiyan|bachche)\b", query)
    if hi:
        person, relation = hi[1], _HINDI[hi[2]]
    elif en:
        person = en[2]
        relation = next((plural for plural, single in _RELATIONS.items() if en[1] in (plural, single)), None)
    else:
        return None
    if person not in character_aliases() or not relation:
        return None
    kin = "(?:" + relation + "|" + _RELATIONS[relation] + ")"
    subject = re.escape(person)
    # Anchor the number to both the person and the relationship in the translation.
    # 'all his four sons' can refer back to the named subject of the same clause.
    simple = subject + r"\s+(?:had|has|fathered|raised|was father (?:of|to))\s+(?:exactly |only )?"
    possessive = r"all (?:of )?" + subject + r"'s\s+"
    inclusive = subject + r"\s+(?P<link>(?:[a-z]+\s+){1,10})all (?:his|her)\s+"
    pattern = re.compile(r"\b(?:" + simple + "|" + possessive + "|" + inclusive + ")" + _NUMBER + r"\s+" + kin + r"\b")
    found = {}
    for source in sources:
        passage = canonicalize_query_aliases((source.get("translation") or source["text"]).casefold()).casefold()
        for match in pattern.finditer(passage):
            if match["link"] and set(match["link"].split()).intersection(character_aliases()):
                continue
            value = match["count"]
            number = int(value) if value.isdigit() else _NUMBERS.index(value) + 1
            if number == 1 and not re.search(r"\b(?:only|exactly|all)\b", match[0]):
                continue
            found[number] = source["citation_id"]
    if len(found) == 1:
        number, citation = next(iter(found.items()))
        if hi:
            return True, f"{person.title()} ke {number} {hi[2]} the [{citation}]."
        return True, f"{person.title()} had {number} {_RELATIONS[relation] if number == 1 else relation} [{citation}]."
    if hi:
        return False, f"In anshon se {person.title()} ke {hi[2]} ki kul sankhya tay nahi hoti."
    return False, f"The available passages do not establish the total number of {person.title()}'s {relation}."
