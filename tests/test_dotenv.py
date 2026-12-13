"""`.env` reaches the compilers, and never beats the real environment."""

import os

from limitatio_core import load_dotenv


def test_values_are_read(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text('A_KEY=plain\nB_KEY="quoted"\nexport C_KEY=exported\n')
    for k in ("A_KEY", "B_KEY", "C_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert load_dotenv(f) == ["A_KEY", "B_KEY", "C_KEY"]
    assert os.environ["A_KEY"] == "plain"
    assert os.environ["B_KEY"] == "quoted", "quotes are stripped"
    assert os.environ["C_KEY"] == "exported", "a leading export is tolerated"


def test_the_environment_wins(tmp_path, monkeypatch):
    # a SLURM script or a container put it there deliberately
    f = tmp_path / ".env"
    f.write_text("D_KEY=from-file\n")
    monkeypatch.setenv("D_KEY", "from-environment")
    load_dotenv(f)
    assert os.environ["D_KEY"] == "from-environment"


def test_comments_and_blanks_and_bare_names(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("# a comment\n\nE_KEY=\nnot-a-pair\n")
    monkeypatch.delenv("E_KEY", raising=False)
    assert load_dotenv(f) == ["E_KEY"]
    assert os.environ["E_KEY"] == "", "a name with no value is still a name"


def test_a_missing_file_is_not_an_error():
    assert load_dotenv("/nonexistent/.env") == []
