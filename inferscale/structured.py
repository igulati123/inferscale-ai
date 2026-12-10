"""Prompt demonstrations and decoding grammars for two short-answer contracts."""
import json
import re


# Shared across tasks so a serving slot can reuse this prefix when task types alternate.
EXAMPLES = (
    "Give only the answer.\n"
    "Q: How was the screen? Beautiful and crisp. Positive or negative?\nA: positive\n"
    "Q: Give the desk number. Desk 19 is booked.\nA: 19\n"
    "Q: Classify this review: The buttons stopped working.\nA: negative\n"
    "Q: What fruit did they sell? They sold a pear.\nA: pear\n"
)


def task_options(task: str, question: str) -> dict[str, str]:
    if task == "polarity":
        grammar = 'root ::= " "? ("positive" | "negative")'
    elif task == "extraction":
        words = list(dict.fromkeys(re.findall(r"[\w]+(?:[-'][\w]+)*", question)))
        if not words or len(words) > 256:
            raise ValueError("Single-word extraction requires 1 to 256 distinct input words")
        alternatives = " | ".join(json.dumps(word, ensure_ascii=False) for word in words)
        grammar = f'root ::= " "? ({alternatives})'
    else:
        raise ValueError("Unknown short-answer task")
    return dict(prompt=f"{EXAMPLES}Q: {question}\nA:", grammar=grammar)
