from collections import defaultdict
from src.sentence_alignment import (REPO_ROOT, EXPECTED_SENTENCE_COUNTS, EXPECTED_SENTENCE_TOTAL, build_sentence_positions, read_ud_sentences,)

TOK_SOURCE = REPO_ROOT / "data/source/all_stories.tok"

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
    assert len(sentences) == EXPECTED_SENTENCE_TOTAL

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

def test_ud_reader_returns_distinct_zones_in_sentence_order(tmp_path):
    source = tmp_path / "sample.conllx"
    source.write_text(
        "1\tEnglish\t_\tNNP\tNNP\t_\t0\troot\t_\tTokenId=1.10.1\n"
        "2\t,\t_\t,\t,\t_\t1\tpunct\t_\tTokenId=1.10.2\n"
        "3\ttoday\t_\tNN\tNN\t_\t1\tdep\t_\tTokenId=1.11\n"
        "\n"
        "1\tNext\t_\tJJ\tJJ\t_\t0\troot\t_\tTokenId=1.12.word\n",
        encoding="utf-8",
    )

    assert read_ud_sentences(source) == [
        [(1,10), (1, 11)], [(1, 12)],
    ]

def test_sentence_positions_restart_within_story_and_sentence():
    sentences = [
        [(1, 1), (1, 2)],
        [(1, 3)],
        [(2, 1), (2, 2)],
    ]

    assert build_sentence_positions(
        sentences,
        expected_counts={1:2, 2:1},
    ) == {
        1: {
            1: (1, 1),
            2: (1, 2),
            3: (2, 1),
        },
        2: {
            1: (1, 1),
            2: (1, 2),
        },
    }

def test_full_corpus_mapping_is_complete_and_contiguous():
    sentences = read_ud_sentences()
    mapping = build_sentence_positions(sentences)

    expected_keys = {
        position
        for sentence in sentences
        for position in sentence
    }
    actual_keys = {
        (story_id, zone)
        for story_id, zones in mapping.items()
        for zone in zones
    }

    # Whole corpus checks
    assert actual_keys == expected_keys
    assert set(mapping) == set(EXPECTED_SENTENCE_COUNTS)

    for story_id, zones in mapping.items():
        positions_by_sentence = defaultdict(list)

        # Collect all positions of this story.
        for sentence_num, word_position in zones.values():
            positions_by_sentence[sentence_num].append(word_position)

        # Check this story after collection is complete.
        assert sorted(positions_by_sentence) == list(
            range(1, EXPECTED_SENTENCE_COUNTS[story_id] + 1)
        )

        for sentence_num, positions in positions_by_sentence.items():
            # Check this individual sentence.
            assert sorted(positions) == list(range(1, len(positions) + 1)), (
                f"Story {story_id}, sentence {sentence_num}: "
                f"invalid positions {positions}"
            )