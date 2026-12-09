"""Reference corrections checked against the Sanskrit and gloss. See evaluation/ramayana_review.md."""

# Limit each correction to the reviewed source labels AND the matching translation.
# Identical English paragraphs sometimes appear under two different Sanskrit verses.
_READINGS = (
    ("Moving sequentially", ("bala:51:22,23,24,2125,26,27,28a",), "bala:51:22,23,24,25,26,27,28a"),
    ('"Stay for a moment, oh, Ravana', ("aranya:50,51:23,23", "aranya:51:23"), "aranya:50:23"),
    ("Thereafter, Hanuma got angry", ("sundara:1,1:162,163", "sundara:1:162"), "sundara:1:163;164"),
    ("Hanuma also heard", ("sundara:4,4:11,12", "sundara:4:11", "sundara:4:12"), "sundara:4:11,12"),
    ("I brought this ring", ("sundara:36,36:3,4", "sundara:36:4"), "sundara:36:3"),
    ("O faultless one", ("sundara:67,67:26,29", "sundara:67:26"), "sundara:67:29"),
    ("All those excellent demons", ("yuddha:53,53:10,11", "kishkindha:53:10", "kishkindha:53:11"), "yuddha:53:10"),
    ("Some were drowned", ("yuddha:65,66:17,17", "yuddha:65:17"), "yuddha:66:17"),
    ("Narantaka, a single demon", ("yuddha:69,69:74,75", "yuddha:69:74"), "yuddha:69:75"),
    ("That Rishabha", ("yuddha:70,70:58,59", "yuddha:70:59"), "yuddha:70:58"),
    ("That Atikaya", ("yuddha:71,71:80,81", "yuddha:71:80"), "yuddha:71:81"),
    ("Taking hold of that large sword", ("yuddha:76,76:11,12", "yuddha:76:12"), "yuddha:76:11"),
    ("The strong Nikumbha", ("yuddha:77,77:7,11", "yuddha:77:7"), "yuddha:77:11"),
)
_BY_REFERENCE = {reference: (prefix.strip('"'), corrected)
                 for prefix, references, corrected in _READINGS for reference in references}


def reviewed_reference(metadata, translation):
    key = metadata["passage_id"].removeprefix("ramayana:")
    reading = _BY_REFERENCE.get(key)
    if reading and translation.lstrip(" \"'").startswith(reading[0]):
        return reading[1].split(":")
    return None


def exclusion_reason(row):
    if row.get("Book Name") == "Aranya Kanda":
        location = (row.get("Chapter"), row.get("Verse"))
        if (location == ("1", "2000") and row["Content"].startswith("When it comes toisms")
                or location == ("3", "28") and row["Content"].startswith("Ikshvaku dynasty")):
            return "editorial_note_outside_numbered_verses"
    return None


LOOKUP_NOTES = {
    ("bala", "9", "5"): "One supplied edition has a blank translation. The Ramayana IYD edition supplies this passage.",
    ("aranya", "3", "27"): "The IYD entry is blank. The source edition ends this chapter at verse 26.",
    ("aranya", "3", "28"): "This entry is an editorial note following verse 26, the final verse in the source edition.",
    ("aranya", "1", "2000"): "This entry is introductory commentary and has no verse number in the source edition.",
}
