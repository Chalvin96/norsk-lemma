from norsk_lexicon.domain.english.label_case import lowercase_label, proper_words


def test_corpus_evidence_uses_words_inside_sentences_without_learning_sentence_starts():
    proper = proper_words(
        [
            "Between planets. Harm by magic! Break? Minimize importance\nInternal use",
            "a Japanese poetic form; a Caribbean island country",
            "both Christianity and Islam, a Protestant denomination",
            "speaks French in Norway on Monday in January",
            '"Unwarranted sentence start"',
            "bewitch (Harm by magic); rest period (Break); label: Internal use",
        ]
    )
    for label in [
        "Between planets",
        "Harm by magic",
        "Break",
        "Minimize importance",
        "Internal use",
        "Unwarranted sentence start",
    ]:
        assert lowercase_label(label, proper) == label[0].lower() + label[1:]
    for label in [
        "Japanese poetic form",
        "Caribbean island country",
        "Christianity and Islam",
        "Protestant denomination",
        "French language",
        "Norway",
        "Monday",
        "January",
        "DNA strand",
        "McDonald's",
        "I am",
        "I'm here",
        "already lowercase",
        None,
    ]:
        assert lowercase_label(label, proper) == label


def test_corpus_does_not_generalize_capitalization_to_differently_cased_words():
    proper = proper_words(["the US government; buy an iPhone"])
    assert lowercase_label("Us and them", proper) == "us and them"
    assert lowercase_label("US government", proper) == "US government"
    assert lowercase_label("IPhone device", proper) == "IPhone device"


def test_serialized_segments_are_read_as_english_and_not_as_json_metadata():
    import json

    from norsk_lexicon.domain.english.label_case import english_texts
    from norsk_lexicon.domain.english.store import English

    value = English(
        None, "generated", segments=(json.dumps({"type": "Text", "text": "Harm by magic"}),)
    )
    proper = proper_words(english_texts([value]))
    assert lowercase_label("Harm by magic", proper) == "harm by magic"


def test_common_words_seen_capitalized_only_rarely_are_not_proper():
    proper = proper_words(
        ["the Small Business Act"] + ["a small town"] * 5 + ["the Norwegian king"]
    )
    assert lowercase_label("Small amount", proper) == "small amount"
    assert lowercase_label("Norwegian king", proper) == "Norwegian king"


def test_capitalized_name_pairs_keep_their_common_first_word():
    texts = ["spoken in Old Norse times"] * 5 + ["an old man", "the old house"] * 5
    proper = proper_words(texts)
    assert lowercase_label("Old Norse form", proper) == "Old Norse form"
    assert lowercase_label("Old man", proper) == "old man"


def test_a_label_cannot_vouch_for_its_own_leading_capitalized_pair():
    proper = proper_words(["a formal occasion"], ["Formal Polish dance"] * 5)
    assert lowercase_label("Formal Polish dance", proper) == "formal Polish dance"


def test_latin_family_names_keep_their_capital_without_corpus_evidence():
    assert (
        lowercase_label("Delphinidae cetacean family", frozenset()) == "Delphinidae cetacean family"
    )
    assert lowercase_label("Rosaceae plant", frozenset()) == "Rosaceae plant"
    assert lowercase_label("Sidae something", frozenset()) == "sidae something"


def test_compass_words_stay_capital_before_a_proper_word_only():
    proper = frozenset({"Asian", "Norway"})
    assert lowercase_label("South Asian country", proper) == "South Asian country"
    assert lowercase_label("Southeast Asian country", proper) == "Southeast Asian country"
    assert lowercase_label("South Norway dialect", proper) == "South Norway dialect"
    assert lowercase_label("South side of a hill", proper) == "south side of a hill"


def test_hyphen_and_possessive_forms_of_proper_words_keep_their_capital():
    proper = frozenset({"German", "Soviet"})
    assert lowercase_label("German-based firm", proper) == "German-based firm"
    assert lowercase_label("Soviet-dominated states", proper) == "Soviet-dominated states"
    assert lowercase_label("Water-associated area", proper) == "water-associated area"
    assert lowercase_label("Hegel's philosophy", proper) == "Hegel's philosophy"
    assert lowercase_label("Kant's philosophy", proper) == "Kant's philosophy"


def test_reviewed_names_without_corpus_evidence_keep_their_capital():
    for label in [
        "Apple smartphone",
        "Polish currency",
        "Indonesian regional language",
        "Afghan ethnic group",
        "Royal Guard ski company",
        "Church of England affiliation",
        "Vitamin C",
    ]:
        assert lowercase_label(label, frozenset({"England"})) == label
    assert lowercase_label("Apple-growing farm", frozenset()) == "apple-growing farm"
    assert lowercase_label("Royal headwear", frozenset()) == "royal headwear"
    assert lowercase_label("Church candle", frozenset({"England"})) == "church candle"


def test_of_names_are_kept_only_for_name_openers():
    proper = frozenset({"England", "Moscow"})
    assert (
        lowercase_label("Church of England affiliation", proper) == "Church of England affiliation"
    )
    assert lowercase_label("Resident of Moscow", proper) == "resident of Moscow"
