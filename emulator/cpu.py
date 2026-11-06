"""Emulator procesora: tworzy pliki jak w Linuksie i aktualizuje je z prostego modelu fizycznego.

Sterownik, preflight i eksperymenty czytają i zapisują te same pliki co w prawdziwym systemie.

Model:
- częstotliwość wynika z governora i limitu scaling_max_freq,
- napięcie rośnie liniowo z częstotliwością (DVFS),
- moc = P_idle + C·V²·f·obciążenie, liczona dla każdego rdzenia,
- temperatura dąży do T_otoczenia + R_th·P ze stałą czasową tau.

Uproszczenia: jedna częstotliwość dla całego procesora, brak turbo. Parametry są przyjęte,
a nie zmierzone, więc wyniki to symulacja, a nie pomiar konkretnego procesora.
"""
import random
from pathlib import Path

WORKLOADS = {"idle", "full", "single", "bursty", "demo"}
FIXED_WORK_S = 60.0  # praca odpowiadająca 60 s przy częstotliwości maksymalnej
IDLE_DURATION_S = 120.0
BURST_S = 10.0
BURST_COUNT = 6
BURST_WORK_S = 10.0  # praca jednej serii przy częstotliwości maksymalnej
DEMO_START_S = 15.0
DEMO_END_S = 45.0
DEMO_DURATION_S = 65.0
BACKGROUND_LOAD = 0.03  # procesy w tle jako ułamek mocy obliczeniowej przy f_max
SUBSTEPS = 5
USER_HZ = 100
SCHEDUTIL_HEADROOM = 1.25


class CpuEmulator:
    def __init__(self, root, cores: int = 8, min_khz: int = 800000, max_khz: int = 4000000,
                 ambient_c: float = 30.0, idle_power_w: float = 5.0, capacitance: float = 1.3,
                 v_min: float = 0.7, v_max: float = 1.2, thermal_r: float = 0.9, thermal_tau_s: float = 20.0,
                 energy_range_uj: int = 262143328850, seed: int = 1):
        self.root = Path(root)
        self.cores = cores
        self.min_khz = min_khz
        self.max_khz = max_khz
        self.ambient_c = ambient_c
        self.idle_power_w = idle_power_w
        self.capacitance = capacitance  # W / (V² · GHz) na rdzeń
        self.v_min = v_min
        self.v_max = v_max
        self.thermal_r = thermal_r
        self.thermal_tau_s = thermal_tau_s
        self.energy_range_uj = energy_range_uj
        self.rng = random.Random(seed)

        self.time_s = 0.0
        self.freq_khz = max_khz
        self.temp_c = ambient_c
        self.energy_uj = 0.0
        self.busy_jiffies = [0.0] * cores
        self.total_jiffies = [0.0] * cores
        self._relative_load = BACKGROUND_LOAD
        self.power_w = idle_power_w
        self.manual_demand_pct = 0.0
        self.manual_cores = cores
        self.set_workload("idle")
        self._create_files()

    # --- obciążenie ---

    def set_workload(self, name: str) -> None:
        if name not in WORKLOADS:
            raise ValueError(f"nieznane obciążenie: {name}")
        self.workload = name
        self.workload_time_s = 0.0
        self.work_left_s = BURST_WORK_S if name == "bursty" else FIXED_WORK_S
        self.bursts_done = 0
        self.pause_left_s = 0.0
        self.finish_time_s = None

    def set_manual(self, demand_pct: float | None = None, cores: int | None = None) -> None:
        """Tryb ręczny: zapotrzebowanie jako procent mocy rdzenia przy częstotliwości maksymalnej.

        Im niższa częstotliwość, tym większe obciążenie przy tym samym zapotrzebowaniu.
        """
        if self.workload != "manual":
            self.workload = "manual"
            self.workload_time_s = 0.0
            self.finish_time_s = None
        if demand_pct is not None:
            self.manual_demand_pct = min(max(float(demand_pct), 0.0), 100.0)
        if cores is not None:
            self.manual_cores = min(max(int(cores), 1), self.cores)

    @property
    def finished(self) -> bool:
        return self.finish_time_s is not None

    def _duration_s(self) -> float | None:
        return {
            "idle": IDLE_DURATION_S,
            "demo": DEMO_DURATION_S,
        }.get(self.workload)

    def _busy_core_count(self) -> int:
        """Liczba rdzeni zajętych w pełni przez zadanie obliczeniowe."""
        if self.finished:
            return 0
        t = self.workload_time_s
        if self.workload == "full":
            return self.cores
        if self.workload == "single":
            return 1
        if self.workload == "bursty":
            return self.cores if self.pause_left_s <= 0 else 0
        if self.workload == "demo":
            return self.cores if DEMO_START_S <= t < DEMO_END_S else 0
        return 0

    # --- fizyka ---

    def _voltage(self, khz: float) -> float:
        span = (khz - self.min_khz) / (self.max_khz - self.min_khz)
        return self.v_min + (self.v_max - self.v_min) * span

    def _next_frequency(self, governor: str, limit_khz: int) -> float:
        if governor == "performance":
            target = limit_khz
        elif governor == "powersave":
            target = self.min_khz
        elif governor == "schedutil":
            target = SCHEDUTIL_HEADROOM * self.max_khz * self._relative_load
        else:
            raise ValueError(f"nieobsługiwany governor: {governor}")
        return min(max(target, self.min_khz), limit_khz)

    def _substep(self, dt: float, governor: str, limit_khz: int) -> None:
        self.freq_khz = self._next_frequency(governor, limit_khz)
        speed = self.freq_khz / self.max_khz
        busy_cores = self._busy_core_count()
        background = BACKGROUND_LOAD * (1 + self.rng.uniform(-0.3, 0.3))
        idle_core_util = min(background / speed, 1.0)
        if self.workload == "manual":
            active_util = max(min(self.manual_demand_pct / 100.0 / speed, 1.0), idle_core_util)
            utils = [active_util if i < self.manual_cores else idle_core_util for i in range(self.cores)]
        else:
            utils = [1.0 if i < busy_cores else idle_core_util for i in range(self.cores)]

        for i, util in enumerate(utils):
            jiffies = USER_HZ * dt
            self.total_jiffies[i] += jiffies
            self.busy_jiffies[i] += jiffies * util
        self._relative_load = max(utils) * speed

        volt = self._voltage(self.freq_khz)
        ghz = self.freq_khz / 1e6
        power_w = self.idle_power_w + sum(self.capacitance * volt**2 * ghz * util for util in utils)
        self.power_w = power_w
        self.energy_uj += power_w * dt * 1e6
        target_c = self.ambient_c + self.thermal_r * power_w
        self.temp_c += (target_c - self.temp_c) * (dt / self.thermal_tau_s)

        self.time_s += dt
        self.workload_time_s += dt
        self._advance_workload(dt, speed)

    def _advance_workload(self, dt: float, speed: float) -> None:
        if self.finished or self.workload == "manual":
            return
        if self.workload == "bursty":
            self._advance_bursts(dt, speed)
        elif self.workload in ("full", "single"):
            self.work_left_s -= dt * speed
            if self.work_left_s <= 0:
                self.finish_time_s = self.workload_time_s
        elif self.workload_time_s >= self._duration_s():
            self.finish_time_s = self.workload_time_s

    def _advance_bursts(self, dt: float, speed: float) -> None:
        if self.pause_left_s > 0:
            self.pause_left_s -= dt
            if self.pause_left_s <= 0:
                if self.bursts_done == BURST_COUNT:
                    self.finish_time_s = self.workload_time_s
                self.work_left_s = BURST_WORK_S
            return
        self.work_left_s -= dt * speed
        if self.work_left_s <= 0:
            self.bursts_done += 1
            self.pause_left_s = BURST_S

    def tick(self, dt_s: float) -> None:
        """Przesuwa czas o dt_s. Governor i limit czyta z plików, a pomiary do nich zapisuje."""
        policy = self._policy_dir
        governor = (policy / "scaling_governor").read_text(encoding="utf-8").strip()
        limit_khz = int((policy / "scaling_max_freq").read_text(encoding="utf-8").strip())
        for _ in range(SUBSTEPS):
            self._substep(dt_s / SUBSTEPS, governor, limit_khz)
        self._write_measurements()

    # --- pliki ---

    @property
    def _policy_dir(self) -> Path:
        return self.root / "sys/devices/system/cpu/cpufreq/policy0"

    @property
    def _hwmon_dir(self) -> Path:
        return self.root / "sys/class/hwmon/hwmon0"

    @property
    def _rapl_dir(self) -> Path:
        return self.root / "sys/class/powercap/intel-rapl_0"

    def _create_files(self) -> None:
        for directory, files in {
            self._policy_dir: {
                "cpuinfo_min_freq": self.min_khz,
                "cpuinfo_max_freq": self.max_khz,
                "scaling_max_freq": self.max_khz,
                "scaling_governor": "schedutil",
                "scaling_available_governors": "performance schedutil powersave",
            },
            self._hwmon_dir: {"name": "coretemp"},
            self._rapl_dir: {"max_energy_range_uj": self.energy_range_uj},
        }.items():
            directory.mkdir(parents=True, exist_ok=True)
            for name, value in files.items():
                (directory / name).write_text(f"{value}\n", encoding="utf-8")
        (self.root / "proc").mkdir(parents=True, exist_ok=True)
        self._write_measurements()

    def _write_measurements(self) -> None:
        lines = []
        for i in range(self.cores):
            busy = int(self.busy_jiffies[i])
            idle = int(self.total_jiffies[i]) - busy
            lines.append(f"cpu{i} {busy} 0 0 {idle} 0 0 0 0 0 0")
        total_busy = sum(int(b) for b in self.busy_jiffies)
        total_idle = sum(int(t) for t in self.total_jiffies) - total_busy
        header = f"cpu {total_busy} 0 0 {total_idle} 0 0 0 0 0 0"
        (self.root / "proc/stat").write_text("\n".join([header, *lines]) + "\n", encoding="utf-8")
        noise = self.rng.uniform(-0.2, 0.2) if self.time_s > 0 else 0.0
        (self._hwmon_dir / "temp1_input").write_text(f"{round((self.temp_c + noise) * 1000)}\n", encoding="utf-8")
        energy = int(self.energy_uj) % self.energy_range_uj
        (self._rapl_dir / "energy_uj").write_text(f"{energy}\n", encoding="utf-8")
        (self._policy_dir / "scaling_cur_freq").write_text(f"{round(self.freq_khz)}\n", encoding="utf-8")
