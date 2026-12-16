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


SHORT_EXAMPLES = "Q: Great food!\nA: positive\nQ: Name? I am Ana.\nA: Ana\nQ: Awful meal.\nA: negative\nQ: Desk number? Desk 19.\nA: 19\n"


def task_options(task: str, question: str, compact: bool = False) -> dict[str, str]:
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
    return dict(prompt=f"{SHORT_EXAMPLES if compact else EXAMPLES}Q: {question}\nA:", grammar=grammar)
