"""Small deterministic extraction and polarity suite with exact-match scoring."""
CASES = [
    ("extraction", "Reply with only the city. City: Paris.", "Paris"),
    ("extraction", "Reply with only the color. Color: blue.", "blue"),
    ("extraction", "Reply with only the name. Name: Maya.", "Maya"),
    ("extraction", "Reply with only the number. Number: 17.", "17"),
    ("polarity", "Classify as positive or negative. Just the label. Review: I loved it.", "positive"),
    ("polarity", "Classify as positive or negative. Just the label. Review: Awful service.", "negative"),
    ("polarity", "Classify as positive or negative. Just the label. Review: Excellent meal.", "positive"),
    ("polarity", "Classify as positive or negative. Just the label. Review: A miserable trip.", "negative"),
]


def correct(text, expected):
    return text.strip().rstrip(".!").casefold() == expected.casefold()
