"""Configured corpus files, public labels, and canonical references."""

import re
import unicodedata

SOURCE_CATALOG = {
    "bhagavad_gita_qa": {"scripture": "gita", "label": "Bhagavad Gita", "filename": "Bhagwad_Gita_Verses_English_Questions_1757068789961.csv", "edition": "gita-qa"},
    "processed_gita": {"scripture": "gita", "label": "Bhagavad Gita with commentary", "filename": "processed_bhagwat_gita_1757068789966.csv", "edition": "gita-commentary"},
    "ramayana_verses_comprehensive": {"scripture": "ramayana", "label": "Ramayana verses", "filename": "valmiki-ramayana-verses_1757069097291.json", "edition": "ramayana-verses"},
    "ramayana_iyd_dataset": {"scripture": "ramayana", "label": "Ramayana IYD", "filename": "iyd_dataset_final - Sheet1_1757074628351.json", "edition": "ramayana-iyd"},
    "mahabharata_characters": {"scripture": "mahabharata", "label": "Mahabharata character profiles", "filename": "mahabharata_1757074722541.json", "edition": "mahabharata-characters"},
    "ramayana_characters": {"scripture": "ramayana", "label": "Ramayana character profiles", "filename": "ramayana_1757074722540.json", "edition": "ramayana-characters"},
}
SCRIPTURE_LABELS = {"gita": "Bhagavad Gita", "ramayana": "Ramayana", "mahabharata": "Mahabharata character profiles"}
KANDAS = {"bala": "Bala Kanda", "ayodhya": "Ayodhya Kanda", "aranya": "Aranya Kanda",
          "kishkindha": "Kishkindha Kanda", "sundara": "Sundara Kanda", "yuddha": "Yuddha Kanda"}
KANDA_NAMES = {
    "bala": ("bala", "baala", "\u092c\u093e\u0932"),
    "ayodhya": ("ayodhya", "\u0905\u092f\u094b\u0927\u094d\u092f\u093e"),
    "aranya": ("aranya", "\u0905\u0930\u0923\u094d\u092f"),
    "kishkindha": ("kishkindha", "kishkinda", "\u0915\u093f\u0937\u094d\u0915\u093f\u0928\u094d\u0927\u093e"),
    "sundara": ("sundara", "sundar", "\u0938\u0941\u0928\u094d\u0926\u0930"),
    "yuddha": ("yuddha", "\u092f\u0941\u0926\u094d\u0927"),
}
SOURCE_MAP = {key: [source for source, info in SOURCE_CATALOG.items() if info["scripture"] == key]
              for key in SCRIPTURE_LABELS}
SOURCE_MAP.update({source: [source] for source in SOURCE_CATALOG})


def normalize_name(value):
    value = unicodedata.normalize("NFKD", str(value)).casefold()
    return re.sub(r"\s+", " ", "".join(char for char in value if not unicodedata.combining(char))).strip()


def normalize_kanda(value):
    normalized = normalize_name(value).replace(" kanda", "").strip()
    for key, names in KANDA_NAMES.items():
        if normalized in {normalize_name(name) for name in names}:
            return key
    aliases = {"baala": "bala", "kishkinda": "kishkindha", "sundar": "sundara"}
    normalized = aliases.get(normalized, normalized)
    if normalized.isdecimal() and 1 <= int(normalized) <= 6:
        normalized = list(KANDAS)[int(normalized) - 1]
    if normalized not in KANDAS:
        raise ValueError("Choose a supported Ramayana kanda")
    return normalized


def numeric_reference(value):
    match = re.fullmatch(r"(?:Sarga\s*)?(\d+)(?:\.0)?", str(value).strip(), flags=re.IGNORECASE)
    if not match or not 0 < int(match[1]) <= 1000:
        raise ValueError("Invalid passage number")
    return str(int(match[1]))


def verse_reference(value):
    value = str(value).strip()
    if not re.fullmatch(r"[0-9A-Za-z,;.\-\u2013\s]{1,100}", value):
        raise ValueError("Invalid verse reference")
    members = sorted({int(number) for number in re.findall(r"\d+", value)})
    if not members or any(number < 1 or number > 100000 for number in members):
        raise ValueError("Invalid verse number")
    for match in re.finditer(r"(\d+)\s*[-\u2013]\s*(\d+)", value):
        if int(match[2]) < int(match[1]):
            raise ValueError("Descending verse range")
        members = sorted(set(members) | set(range(int(match[1]), int(match[2]) + 1)))
    normalized = re.sub(r"\s+", "", value.casefold()).rstrip(".")
    return normalized, [str(number) for number in members]


def passage_metadata(source, chapter="", verse="", book="", character=""):
    info = SOURCE_CATALOG[source]
    scripture = info["scripture"]
    if character:
        entity = re.sub(r"[^\w]+", "-", normalize_name(character)).strip("-")
        passage_id = f"{scripture}:character:{entity}"
        reference = f"{SCRIPTURE_LABELS[scripture]} - {character}"
        kanda = ""
    else:
        chapter, chapter_members = verse_reference(re.sub(r"^Sarga\s*", "", str(chapter), flags=re.IGNORECASE))
        verse, members = verse_reference(verse)
        kanda = normalize_kanda(book) if scripture == "ramayana" else ""
        passage_id = f"{scripture}:{kanda + ':' if kanda else ''}{chapter}:{verse}"
        reference = f"{KANDAS[kanda]} {chapter}.{verse}" if kanda else f"{SCRIPTURE_LABELS[scripture]} {chapter}.{verse}"
    return {"scripture": scripture, "kanda": kanda, "passage_id": passage_id,
            "verse_members": members if not character else [],
            "chapter_members": chapter_members if not character else [],
            "reference_status": "requires_review" if not character and (len(chapter_members) > 1 or "," in chapter or any(int(number) > 1000 for number in members)) else "normalized",
            "reference": reference, "edition": info["edition"], "source_keys": [source]}
