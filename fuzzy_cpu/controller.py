"""Pętla sterowania: pomiar, wnioskowanie rozmyte, ustawienie limitu częstotliwości."""
import argparse
import csv
import json
import signal
import sys
import tempfile
import time
from dataclasses import asdict
from pathlib import Path

from fuzzy_cpu import sysfs
from fuzzy_cpu.model import TREND_RANGE, infer

LOG_COLUMNS = ["t_s", "load_pct", "trend", "temp_c", "delta_pct", "limit_pct", "energy_uj", "cur_khz"]
DEFAULT_STATE_PATH = Path(tempfile.gettempdir()) / "fuzzy_cpu_state.json"


def update_signals(prev: float | None, raw: float, alpha: float = 0.5) -> tuple[float, float]:
    """Zwraca wygładzone obciążenie i trend (zmianę na cykl, przyciętą do zakresu modelu)."""
    if prev is None:
        return raw, 0
    smoothed = alpha * raw + (1 - alpha) * prev
    return smoothed, min(max(smoothed - prev, TREND_RANGE[0]), TREND_RANGE[1])


def next_limit(current_pct: float, delta: float, min_pct: float) -> float:
    return min(max(current_pct + delta, min_pct), 100)


def load_state(path: Path) -> sysfs.CpufreqState:
    return sysfs.CpufreqState(**json.loads(Path(path).read_text(encoding="utf-8")))


def save_state(path: Path, state: sysfs.CpufreqState) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(state)), encoding="utf-8")


def recover_state(root: Path, path: Path) -> None:
    """Poprzednie uruchomienie nie posprzątało, więc prawdziwy stan początkowy jest w pliku."""
    path = Path(path)
    if path.exists():
        sysfs.restore_state(root, load_state(path))
        path.unlink()


class Controller:
    def __init__(self, root, period_s: float = 0.5, log_path=None,
                 state_path=DEFAULT_STATE_PATH, clock=time.monotonic):
        self.root = Path(root)
        self.period_s = period_s
        self.log_path = Path(log_path) if log_path else None
        self.state_path = Path(state_path)
        self.clock = clock
        self._state = None
        self._log_file = None
        self._log = None

    def start(self) -> None:
        """Po błędzie w tej metodzie trzeba wywołać stop(); robią to run() i run_one()."""
        recover_state(self.root, self.state_path)
        state = sysfs.read_cpufreq_state(self.root)
        save_state(self.state_path, state)
        self._state = state

        sysfs.set_governor(self.root, "performance")
        sysfs.set_limit_pct(self.root, 100)
        self._limit = 100.0
        self._min_pct = 100.0 * state.min_khz / state.max_khz
        self._smoothed = None
        self._times = sysfs.read_core_times(self.root)
        self._t0 = self.clock()
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log_file = self.log_path.open("w", newline="", encoding="utf-8")
            self._log = csv.writer(self._log_file)
            self._log.writerow(LOG_COLUMNS)
            self._log_file.flush()

    def step(self) -> dict:
        times = sysfs.read_core_times(self.root)
        raw_load = sysfs.max_core_load(self._times, times)
        self._times = times
        self._smoothed, trend = update_signals(self._smoothed, raw_load)
        temp = sysfs.read_temp_c(self.root)
        delta = infer(self._smoothed, trend, temp)
        self._limit = next_limit(self._limit, delta, self._min_pct)
        sysfs.set_limit_pct(self.root, self._limit)
        sample = {
            "t_s": self.clock() - self._t0,
            "load_pct": self._smoothed,
            "trend": trend,
            "temp_c": temp,
            "delta_pct": delta,
            "limit_pct": self._limit,
            "energy_uj": sysfs.read_energy_uj(self.root),
            "cur_khz": sysfs.read_cur_freq_khz(self.root),
        }
        if self._log:
            self._log.writerow(["" if sample[c] is None else sample[c] for c in LOG_COLUMNS])
            self._log_file.flush()
        return sample

    def stop(self) -> None:
        """Przywraca ustawienia. Jeśli się nie uda, plik stanu zostaje dla fuzzy_cpu.restore."""
        if self._log_file:
            self._log_file.close()
            self._log_file = self._log = None
        if self._state is not None:
            sysfs.restore_state(self.root, self._state)
            self._state = None
            self.state_path.unlink(missing_ok=True)

    def run(self, duration_s: float | None = None) -> None:
        """Działa do końca czasu albo Ctrl+C; zawsze próbuje przywrócić ustawienia systemu."""
        try:
            if self._state is None:
                self.start()
            end = None if duration_s is None else self.clock() + duration_s
            while end is None or self.clock() < end:
                self.step()
                time.sleep(self.period_s)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()


def _raise_keyboard_interrupt(_signum, _frame):
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="/")
    parser.add_argument("--duration", type=float, help="czas działania w sekundach (domyślnie bez końca)")
    parser.add_argument("--period", type=float, default=0.5)
    parser.add_argument("--log", help="plik CSV z przebiegiem")
    parser.add_argument("--state", default=str(DEFAULT_STATE_PATH))
    args = parser.parse_args(argv)
    signal.signal(signal.SIGTERM, _raise_keyboard_interrupt)
    try:
        Controller(args.root, args.period, args.log, args.state).run(args.duration)
    except sysfs.RestoreError as exc:
        print(f"NIE przywrócono wszystkich ustawień: {exc}\n"
              f"Spróbuj: python -m fuzzy_cpu.restore --state {args.state}", file=sys.stderr)
        return 2
    except (sysfs.SensorError, OSError) as exc:
        print(f"Błąd: {exc}. Ustawienia systemu przywrócono.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
