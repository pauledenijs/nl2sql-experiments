from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_SENTENCE_COUNTS = {
    1: 57,
    2: 37,
    3: 55,
    4: 55,
    5: 45,
    6: 64,
    7: 48,
    8: 33,
    9: 48,
    10: 43,
}
EXPECTED_SENTENCE_TOTAL = sum(EXPECTED_SENTENCE_COUNTS.values())

def read_ud_sentences(
    path=REPO_ROOT / "data/source/stories-aligned.conllx",
):
    sentences = []
    sentence = []

    with Path(path).open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            line = line.rstrip("\r\n")

            if not line.strip():
                if sentence:
                    sentences.append(sentence)
                    sentence = []
                continue

            if line.startswith("#"):
                continue

            columns = line.split("\t")
            if len(columns) != 10:
                raise ValueError(
                    f"UD line {line_number}: expected 10 columns"
                )

            fields = columns[9].split("|")
            token_ids = [
                field.removeprefix("TokenId=")
                for field in fields
                if field.startswith("TokenId=")
            ]
            if len(token_ids) != 1:
                raise ValueError(
                    f"UD line {line_number}: expected one TokenId"
                )

            parts = token_ids[0].split(".")

            valid_position = (
                len(parts) in (2, 3)
                and all(part.isdigit() for part in parts[:2])
            )
            valid_suffix = (
                len(parts) == 2
                or (
                    len(parts) == 3
                    and (
                        parts[2].isdigit()
                        or parts[2] == "word"
                    )
                )
            )

            if not (valid_position and valid_suffix):
                raise ValueError(
                    f"UD line {line_number}: unexpected TokenId {token_ids[0]!r}"
                )

            story, zone = map(int, parts[:2])
            sentence.append((story, zone))

    if sentence:
        sentences.append(sentence)

    return [
        list(dict.fromkeys(sentence))
        for sentence in sentences
    ]

def build_sentence_positions(sentences, expected_counts=EXPECTED_SENTENCE_COUNTS,):
    """Return {story_id: {zone: (sentence_num, word_position)}}."""
    positions = {}
    sentence_counts = {}

    for sentence in sentences:
        stories = {story_id for story_id, zone in sentence}
        if len(stories) != 1:
            raise ValueError(
                f"Expected one story per sentence, found {stories}"
            )

        story_id = next(iter(stories))
        sentence_num = sentence_counts.get(story_id, 0) + 1
        sentence_counts[story_id] = sentence_num

        story_positions = positions.setdefault(story_id, {})

        for word_position, (_, zone) in enumerate(sentence, start=1):
            if zone in story_positions:
                raise ValueError(
                    f"Story {story_id}, zone {zone}: repeated assignment"
                )

            story_positions[zone] = (sentence_num, word_position)

    if sentence_counts != expected_counts:
        raise ValueError(
            f"Expected sentence counts {expected_counts}, "
            f"found {sentence_counts}"
        )

    return positions
