from __future__ import annotations

import importlib.util
import logging
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import openmc
from Utils.json_utils import json_reader

__all__ = ["OpenMcInputGenerator"]

logger = logging.getLogger(__name__)

SCENARIO_CLASS_NAME = "OpenMCInput"
CONFIG_FILENAME = "config.json"
REQUIRED_XML = ("settings.xml", "geometry.xml", "materials.xml")

@dataclass
class OpenMcInputGenerator:
    """Prépare et exécute un calcul OpenMC à partir des entrées d'un scénario."""
    processors: int = 0
    particles: int = 0
    iteration: int = 0
    batches: int = 0
    inactive: int = 0
    casename: str = "default"
    scenario: str = "default"

    @property
    def scenario_dir(self) -> Path:
        """Répertoire du scénario courant sous `Scenarios`."""
        return Path.cwd() / "Scenarios" / self.scenario

    @property
    def scenario_script(self) -> Path:
        """Chemin du script OpenMC du scénario, construit depuis son nom."""
        return self.scenario_dir / "openmc" / f"{self.scenario}_openmc.py"

    @property
    def results_dir(self) -> Path:
        """Répertoire des entrées et sorties OpenMC pour ce cas et cette itération."""
        return Path.cwd() / "Results" / self.casename / str(self.iteration) / "Neutronics"

    @property
    def config_path(self) -> Path:
        """Chemin du fichier de configuration JSON du scénario."""
        return self.scenario_dir / CONFIG_FILENAME

    def main(self) -> None:
        """Prépare les entrées OpenMC, exécute le calcul et signale les échecs."""
        self._reset_ids()
        self._generate_inputs()
        self._run_simulation()

    def _reset_ids(self) -> None:
        """Réinitialise les identifiants automatiques des objets OpenMC en mémoire."""
        for cls in (openmc.Cell, openmc.Material, openmc.Surface,
                    openmc.Universe, openmc.Tally, openmc.Filter):
            cls.used_ids.clear()
        openmc.reset_auto_ids()

    def _load_class_from_file(self, filepath: Path, class_name: str) -> type:
        """Charge dynamiquement une classe depuis `filepath`.

        Args:
            filepath: Fichier Python contenant la classe à charger.
            class_name: Nom de la classe attendue dans le module.

        Returns:
            La classe demandée.

        Raises:
            FileNotFoundError: Si le script est absent.
            ImportError: Si le module ne peut pas être chargé.
            AttributeError: Si la classe n'est pas définie dans le script.
        """
        if not filepath.is_file():
            raise FileNotFoundError(f"Script de scénario introuvable : {filepath}")

        module_name = f"scenario_{filepath.stem}"
        spec = importlib.util.spec_from_file_location(module_name, filepath)
        if spec is None or spec.loader is None:
            raise ImportError(f"Impossible de charger le module : {filepath}")

        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module  # requis pour les dataclasses du script
        spec.loader.exec_module(module)

        try:
            return getattr(module, class_name)
        except AttributeError:
            raise AttributeError(
                f"Le script {filepath.name} doit définir une classe {class_name!r}"
            ) from None

    def _generate_inputs(self) -> None:
        """Exécute le générateur du scénario et vérifie les XML produits.

        Le script remplit le répertoire de résultats et doit y créer
        `settings.xml`, `geometry.xml` et `materials.xml`.
        """
        input_cls = self._load_class_from_file(self.scenario_script, SCENARIO_CLASS_NAME)

        model = input_cls()
        model.batches = self.batches
        model.inactive = self.inactive
        model.iteration = self.iteration
        model.casename = self.casename
        model.particles = self.particles
        model.main()

        missing = [f for f in REQUIRED_XML if not (self.results_dir / f).is_file()]
        if missing:
            raise FileNotFoundError(
                f"Le script de scénario n'a pas produit {', '.join(missing)} "
                f"dans {self.results_dir}"
            )

    def _run_simulation(self) -> None:
        """Lance OpenMC dans le répertoire des résultats avec le nombre de threads configuré.

        Les sorties du processus sont consignées et un code de retour non nul
        provoque une `RuntimeError`.
        """
        processors = self._load_config()["processors"]
        
        logger.info("OpenMC : %d threads (itération %d)", processors, self.iteration)

        start = time.perf_counter()
        with subprocess.Popen(
            ["openmc", "--threads", str(processors)],
            cwd=self.results_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,   # stderr fusionné dans stdout
            text=True,
            bufsize=1,
        ) as proc:
            for line in proc.stdout:
                logger.info(line.rstrip())   # rstrip : retire le \n final

        if proc.returncode != 0:
            logger.error("OpenMC a échoué (code %d)", proc.returncode)
            raise RuntimeError(f"OpenMC a échoué (code {proc.returncode})")

        elapsed = time.perf_counter() - start
        logger.info("Calcul OpenMC terminé en %.0f s (itération %d)", elapsed, self.iteration)

    def _load_config(self) -> dict[str, Any]:
        """Lit et retourne la configuration JSON du scénario.

        Raises:
            FileNotFoundError: Si `config.json` n'existe pas.
        """
        if not self.config_path.is_file():
            raise FileNotFoundError(f"Config introuvable : {self.config_path}")
        return json_reader(str(self.config_path))