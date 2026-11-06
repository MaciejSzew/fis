"""Wspólny wygląd wykresów do slajdów."""
import matplotlib
import matplotlib.pyplot as plt

SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
GRID = "#e4e3df"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
DIVERGING = ["#2a78d6", "#f0efec", "#eb6834"]  # chłodny: obniżanie, ciepły: podnoszenie


def apply_style(headless: bool = True) -> None:
    """headless=True zapisuje do plików bez okna; demo na żywo potrzebuje okna."""
    if headless:
        matplotlib.use("Agg")
    plt.rcParams.update({
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "savefig.facecolor": SURFACE,
        "text.color": TEXT,
        "axes.labelcolor": TEXT_SECONDARY,
        "axes.titlecolor": TEXT,
        "axes.edgecolor": GRID,
        "axes.grid": True,
        "axes.axisbelow": True,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "grid.color": GRID,
        "grid.linewidth": 0.8,
        "xtick.color": TEXT_SECONDARY,
        "ytick.color": TEXT_SECONDARY,
        "font.size": 11,
        "lines.linewidth": 2,
        "savefig.dpi": 200,
    })
