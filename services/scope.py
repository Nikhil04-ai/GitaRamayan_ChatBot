"""Scope decisions based on scripture names, concepts, references, and corpus aliases."""

import json
import re
from functools import lru_cache

from config import Config
from services.sources import normalize_name

_TERMS = {
    "भीष्म",
    "krishna", "krsna", "rama", "ram", "sita", "hanuman", "arjuna", "dharma", "karma",
    "yoga", "meditation", "gita", "bhagavad", "ramayana", "ramayan", "mahabharata",
    "moksha", "atman", "brahman", "devotion", "righteousness", "duty", "rebirth",
    "shloka", "sloka", "sanskrit", "pandava", "pandavas", "kaurava", "kauravas",
    "\u0930\u093e\u092e", "\u0930\u093e\u092e\u093e\u092f\u0923", "\u0917\u0940\u0924\u093e",
    "\u0915\u0943\u0937\u094d\u0923", "\u0905\u0930\u094d\u091c\u0941\u0928", "\u0939\u0928\u0941\u092e\u093e\u0928",
    "\u0938\u0940\u0924\u093e", "\u0927\u0930\u094d\u092e", "\u0915\u0930\u094d\u092e", "\u092e\u0939\u093e\u092d\u093e\u0930\u0924",
    "\u092e\u094b\u0915\u094d\u0937", "\u0906\u0924\u094d\u092e\u093e", "\u092d\u0915\u094d\u0924\u093f",
}
_GENERIC_NAMES = {"god", "gods", "king", "queen", "sage", "wife", "husband", "son", "father", "mother"}
_ADDITIONAL_ALIASES = {
    "raghava": "rama",  # Bala Kanda 1.56,57a
    "arjun": "arjuna", "pandav": "pandava", "pandavs": "pandavas",
    "pandavon": "pandava", "pandavo": "pandava",
    "dasaratha": "dasharatha",
    "kaurav": "kaurava", "kauravs": "kauravas", "karava": "kaurava", "karuv": "kaurava",
    "karav": "kaurava", "bhisam": "bhishma", "bhism": "bhishma", "bheeshma": "bhishma",
    "mahabahat": "mahabharata", "mahabharat": "mahabharata",
}
_CONCEPTS = {"karm", "karmon", "kartavya", "atma", "ahimsa", "adharma", "prakriti",
             "bhagwan", "bhagavan", "ramcharitmanas", "shabari", "shambuka", "ahilya"}


@lru_cache(maxsize=1)
def character_aliases():
    aliases = {alias: {name} for alias, name in _ADDITIONAL_ALIASES.items()}
    for source in ("ramayana_characters", "mahabharata_characters"):
        path = Config.DATA_DIR / Config.get_data_files()[source]
        if not path.exists():
            continue
        entities = json.loads(path.read_text(encoding="utf-8"))["allowed_entities"]
        for name, info in entities.items():
            for alias in [name, *info.get("aliases", [])]:
                if isinstance(alias, str) and len(alias.strip()) >= 3:
                    aliases.setdefault(normalize_name(alias), set()).add(normalize_name(name))
    return aliases


@lru_cache(maxsize=1)
def corpus_names():
    terms = _TERMS | _CONCEPTS | set(character_aliases())
    return {normalize_name(term) for term in terms if isinstance(term, str)
            and len(term.strip()) >= 3 and normalize_name(term) not in _GENERIC_NAMES}


def canonicalize_query_aliases(question):
    for alias, names in sorted(character_aliases().items(), key=lambda item: -len(item[0])):
        if len(names) != 1 or alias in _GENERIC_NAMES:
            continue
        name = next(iter(names))
        if alias != name:
            question = re.sub(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", name, question, flags=re.IGNORECASE)
    return question


def is_supported_question(question, source_filter=None):
    normalized = normalize_name(question)
    if re.search(r"\d+\.\d+", normalized):
        return True
    if source_filter:
        return True
    return any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", normalized) for term in corpus_names())
