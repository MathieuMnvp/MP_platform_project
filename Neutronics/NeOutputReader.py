from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from Neutronics.openmc.OpenMcOutputReader import OpenMcOutputReader
from Utils.json_utils import json_reader

__all__ = ["NeOutputReader"]

logger = logging.getLogger(__name__)

CONFIG_FILENAME = "config.json"

@dataclass
class NeOutputReader:
    """Configure et coordonne la lecture des résultats neutroniques.

    Les paramètres identifient l'itération, le cas, le scénario et le code
    neutronique ; ``openmc_output`` délègue l'extraction propre à OpenMC.
    """

    iteration: int = 0
    casename: str = "default"
    scenario: str = "default"
    neutro_code: str = "default"
    
    openmc_output: OpenMcOutputReader = field(default_factory=OpenMcOutputReader)

    @property
    def scenario_dir(self) -> Path:
        """Répertoire du scénario, calculé depuis le répertoire courant."""
        return Path.cwd() / "Scenarios" / self.scenario

    @property
    def config_path(self) -> Path:
        """Chemin du fichier de configuration du scénario."""
        return self.scenario_dir / CONFIG_FILENAME

    def main(self) -> None:
        """Sélectionne et lance le lecteur associé au code configuré.

        Lève ``ValueError`` si le code neutronique n'est pas pris en charge ;
        la lecture peut produire ou mettre à jour des fichiers de résultats.
        """
        readers = {
            "openmc": self._read_openmc,
        }
        try:
            read = readers[self.neutro_code]
        except KeyError:
            raise ValueError(
                f"Code neutronique non supporté : {self.neutro_code!r} "
                f"(supportés : {', '.join(readers)})"
            ) from None

        logger.info("Lecture des sorties %s (itération %d)",
                    self.neutro_code, self.iteration)
        read()

    def _load_config(self) -> dict[str, Any]:
        """Charge le dictionnaire JSON du scénario ou signale son absence.

        Retourne le contenu de ``config.json`` ; la lecture n'altère pas le
        fichier source et lève ``FileNotFoundError`` s'il est absent.
        """
        if not self.config_path.is_file():
            raise FileNotFoundError(f"Config introuvable : {self.config_path}")
        return json_reader(str(self.config_path))

    def _read_openmc(self) -> None:
        """Configure le lecteur OpenMC puis lui délègue la lecture des sorties.

        Utilise l'option ``batches`` de la configuration ainsi que l'identité
        du cas et de l'itération ; le lecteur peut écrire des résultats extraits.
        """
        settings = self._load_config()["openmc"]

        self.openmc_output.batches = settings["batches"]
        self.openmc_output.scenario = self.scenario
        self.openmc_output.casename = self.casename
        self.openmc_output.iteration = self.iteration
        self.openmc_output.main()