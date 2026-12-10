import json

from src import user_vocab
from src.user_vocab import load_user_vocab


def _write_vocab(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_load_user_vocab_returns_empty_list_when_missing(tmp_path):
    assert load_user_vocab(tmp_path / "user_vocab.json") == []


def test_load_user_vocab_returns_empty_list_for_invalid_json(tmp_path):
    vocab_path = tmp_path / "user_vocab.json"
    vocab_path.write_text("not json", encoding="utf-8")

    assert load_user_vocab(vocab_path) == []


def test_load_user_vocab_renders_category_entries_in_order(tmp_path):
    vocab_path = _write_vocab(
        tmp_path / "user_vocab.json",
        [
            {"category": "People", "text": "Nora (Norah)."},
            {"category": "Technical context", "text": "MkDocs (MK docs)."},
        ],
    )

    assert load_user_vocab(vocab_path) == [
        "People: Nora (Norah).",
        "Technical context: MkDocs (MK docs).",
    ]


def test_load_user_vocab_renders_legacy_flat_object_as_arrows(tmp_path):
    vocab_path = _write_vocab(
        tmp_path / "user_vocab.json",
        {"brew ridge": "Blue Ridge Data", "murmer": "murmur"},
    )

    assert load_user_vocab(vocab_path) == [
        "brew ridge -> Blue Ridge Data",
        "murmer -> murmur",
    ]


def test_load_user_vocab_warns_and_skips_malformed_entries(tmp_path, capsys):
    vocab_path = _write_vocab(
        tmp_path / "user_vocab.json",
        [
            {"category": "People", "text": "Nora (Norah)."},
            {"category": "People"},
            {"category": "People", "text": 3},
            "Nora",
        ],
    )

    assert load_user_vocab(vocab_path) == ["People: Nora (Norah)."]
    output = capsys.readouterr().out
    assert output.count("Skipping user vocabulary entry") == 3
    assert "Norah" not in output


def test_load_user_vocab_warns_and_skips_non_string_legacy_values(tmp_path, capsys):
    vocab_path = _write_vocab(
        tmp_path / "user_vocab.json", {"murmer": "murmur", "q win": None}
    )

    assert load_user_vocab(vocab_path) == ["murmer -> murmur"]
    assert "Skipping user vocabulary entry 1" in capsys.readouterr().out


def test_load_user_vocab_rejects_other_top_level_json(tmp_path, capsys):
    vocab_path = _write_vocab(tmp_path / "user_vocab.json", "murmur")

    assert load_user_vocab(vocab_path) == []
    assert "must contain a JSON list or object" in capsys.readouterr().out


def test_default_vocab_path_uses_app_data_when_frozen(tmp_path, monkeypatch):
    app_data_dir = tmp_path / "app-data"
    app_data_dir.mkdir()
    _write_vocab(app_data_dir / "user_vocab.json", {"murmer": "murmur"})
    monkeypatch.setattr(user_vocab.sys, "frozen", True, raising=False)
    monkeypatch.setattr(user_vocab, "get_app_data_dir", lambda: app_data_dir)

    assert load_user_vocab() == ["murmer -> murmur"]
