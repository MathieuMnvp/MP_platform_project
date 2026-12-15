from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import logging
import os
import shutil
import subprocess

from Utils.json_utils import json_reader

__all__ = ["OpenFOAMInputGenerator"]

logger = logging.getLogger(__name__)

CONFIG_FILENAME = "config.json"

@dataclass
class OpenFOAMInputGenerator:
    iteration: int = 0
    casename: str = "default"
    scenario: str = "default"

    @property
    def results_dir(self):
        return Path.cwd() / "Results" / self.casename / str(self.iteration) / "Thermohydraulics"

    @property
    def scenario_dir(self):
        return Path.cwd() / "Scenarios" / self.scenario   

    @property
    def config_path(self) -> Path:
        return self.scenario_dir / CONFIG_FILENAME

    def main(self) -> None:
        self._copy_reference()
        self._run_simulation()
        self._reconstruct_results()

    def _copy_reference(self) -> None:
        src_dir = Path.cwd() / os.getcwd()/  "Scenarios" / self.scenario / "openfoam" / f"{self.scenario}_openfoam"
        shutil.copytree(src_dir, self.results_dir)        

    def _run_simulation(self) -> None:
        processors = self._load_config()["processors"]
        n_procs = max(1, processors // 2)
        subprocess.run(["decomposePar", "-force"], cwd=self.results_dir, check=True)
        subprocess.run(["mpirun", "--use-hwthread-cpus", "-np", str(n_procs), "buoyantSimpleFoam", "-parallel"], cwd=self.results_dir, check=True)

    def _reconstruct_results(self) -> None:
        subprocess.run(["reconstructPar", "-latestTime"], cwd=self.results_dir, check=True)

    def _load_config(self) -> dict[str, Any]:
        if not self.config_path.is_file():
            raise FileNotFoundError(f"Config introuvable : {self.config_path}")
        return json_reader(str(self.config_path))