"""
Shared pytest fixtures for parser unit tests.
All CSV fixtures use *sanitised* data — no real names, ISINs, tickers, or amounts.
"""
import textwrap
from pathlib import Path
import pytest


@pytest.fixture()
def tmp_csv(tmp_path: Path):
    """Helper: write a string to a temp .csv file and return its path."""
    def _write(content: str, filename: str = "fixture.csv") -> str:
        p = tmp_path / filename
        p.write_text(textwrap.dedent(content), encoding="utf-8")
        return str(p)
    return _write


@pytest.fixture()
def tmp_dat(tmp_path: Path):
    """Helper: write a string to a temp .dat file and return its path."""
    def _write(content: str, filename: str = "fixture.dat") -> str:
        p = tmp_path / filename
        p.write_text(textwrap.dedent(content), encoding="utf-8")
        return str(p)
    return _write


@pytest.fixture()
def tmp_tsv(tmp_path: Path):
    """Helper: write a string to a temp .tsv file and return its path."""
    def _write(content: str, filename: str = "fixture.tsv") -> str:
        p = tmp_path / filename
        p.write_text(textwrap.dedent(content), encoding="utf-8")
        return str(p)
    return _write
