"""Tests for deterministic synthetic billing generation (F1)."""

from pathlib import Path

from generate_billing_data import generate_dataset


def test_generator_deterministic_same_seed(tmp_path: Path) -> None:
    dir_a = tmp_path / "run_a"
    dir_b = tmp_path / "run_b"

    res_a = generate_dataset(out_dir=dir_a, seed=42, days=90)
    res_b = generate_dataset(out_dir=dir_b, seed=42, days=90)

    assert res_a == res_b
    assert len(res_a["planted_leaks"]) == 5

    for filename in ("billing.csv", "resources.csv", "leaks.json"):
        assert (dir_a / filename).read_text(encoding="utf-8") == (dir_b / filename).read_text(encoding="utf-8")
