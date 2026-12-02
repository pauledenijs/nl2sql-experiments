from collections import defaultdict
from pathlib import Path

UD_SOURCE = Path("data/source/stories-aligned.conllx")
TOK_SOURCE = Path("data/source/all_stories.tok")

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

def read_ud_sentences():
    sentences = []
    sentence = []

    with UD_SOURCE.open(encoding="utf-8") as source:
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

    return sentences

def test_ud_sentence_counts():
    sentences = read_ud_sentences()
    counts = defaultdict(int)

    for sentence in sentences:
        stories = {story for story, zone in sentence}
        assert len(stories) == 1, f"Sentence mixes stories: {stories}"
        story = next(iter(stories))
        counts[story] += 1

    print(f"\nSentence counts by story: {dict(sorted(counts.items()))}")
    print(f"Total sentences: {len(sentences)}")

    assert set(counts) == set(range(1, 11))
    assert dict(counts) == EXPECTED_SENTENCE_COUNTS
    assert len(sentences) == 485

def test_ud_zones_match_tok_positions():
    tok_positions = set()

    with TOK_SOURCE.open(encoding="utf-8") as source:
        assert source.readline().split() == ["word", "zone", "item"]

        for line in source:
            word, zone, item = line.split()
            position = (int(item), int(zone))
            assert position not in tok_positions
            tok_positions.add(position)

    ud_positions = {
        position
        for sentence in read_ud_sentences()
        for position in sentence
    }

    assert len(tok_positions) == 10_256
    assert ud_positions == tok_positions, (
        f"Only in UD: {sorted(ud_positions - tok_positions)}\n"
        f"Only in .tok: {sorted(tok_positions - ud_positions)}"
    )

def test_each_zone_belongs_to_one_sentence():
    membership = defaultdict(set)

    for block_number, sentence in enumerate(read_ud_sentences(), start=1):
        for position in sentence:
            membership[position].add(block_number)

    ambiguous = {
        position: sorted(blocks)
        for position, blocks in membership.items()
        if len(blocks) > 1
    }

    assert not ambiguous, f"Zones spanning multiple sentences: {ambiguous}"