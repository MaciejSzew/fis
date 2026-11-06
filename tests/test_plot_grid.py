import pytest

from fuzzy_cpu.model import infer
from plots import plot_grid


def test_change_grid_matches_model():
    grid = plot_grid.change_grid([35, 100], [30, 77.5])
    assert grid[0][0] == pytest.approx(infer(35, 0, 30))
    assert grid[0][1] == pytest.approx(infer(100, 0, 30))
    assert grid[1][1] == pytest.approx(-7.5)


def test_steady_limit_is_minimum_without_demand():
    assert plot_grid.steady_limit(0, 30, seconds=30, average_s=5) == pytest.approx(20)


def test_steady_limit_is_full_with_high_demand_in_cool_room():
    assert plot_grid.steady_limit(100, 10, seconds=30, average_s=5) == pytest.approx(100)


def test_steady_limit_drops_in_hot_room():
    cool = plot_grid.steady_limit(100, 10, seconds=120, average_s=40)
    hot = plot_grid.steady_limit(100, 50, seconds=120, average_s=40)
    assert hot < cool


def test_steady_grid_has_cell_for_each_pair():
    grid = plot_grid.steady_grid([0, 100], [20, 30, 40], seconds=2, average_s=1)
    assert len(grid) == 3
    assert all(len(row) == 2 for row in grid)


def test_main_writes_both_grids(tmp_path):
    assert plot_grid.main(["--out", str(tmp_path), "--seconds", "2", "--average", "1"]) == 0
    assert {"siatka_zmiana_limitu.png", "siatka_ustalony_limit.png",
            "siatka_ustalony_limit.csv"} <= {p.name for p in tmp_path.iterdir()}
