from src.language_picker import (
    AUTO_DETECT,
    find_language,
    language_names,
    matching_languages,
)


def test_languages_resolve_by_code_or_name():
    names = language_names()

    assert find_language("en", names) == "en"
    assert find_language(" ENGLISH ", names) == "en"
    assert find_language(AUTO_DETECT, names) == ""
    assert find_language("", names) == ""
    assert find_language("none", names) == ""
    assert find_language("englsh", names) is None


def test_search_lists_names_starting_with_the_text_first():
    names = language_names()

    assert next(iter(names.values())) == AUTO_DETECT
    assert matching_languages("span", names) == ["Spanish"]
    assert matching_languages("ma", names)[0].startswith("Ma")
    assert "German" in matching_languages("ma", names)
    assert matching_languages("zzz", names) == []


def test_search_puts_an_exact_code_match_first():
    # Enter picks the first result, so "es" must not choose Estonian.
    names = language_names()

    for code, name in names.items():
        assert matching_languages(code, names)[0] == name
