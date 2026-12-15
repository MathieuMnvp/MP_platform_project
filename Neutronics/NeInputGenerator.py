from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from Neutronics.openmc.OpenMcInputGenerator import OpenMcInputGenerator
from Utils.json_utils import json_reader

__all__ = ["NeInputGenerator"]

logger = logging.getLogger(__name__)

CONFIG_FILENAME = "config.json"

@dataclass
class NeInputGenerator:
    """Configure et lance la génération des entrées neutroniques.

    Les paramètres identifient l'itération, le cas, le scénario et le code
    neutronique ; ``openmc_input`` délègue la génération propre à OpenMC.
    """

    iteration: int = 0
    casename: str = "default"
    scenario: str = "default"
    neutro_code: str = "default"

    openmc_input: OpenMcInputGenerator = field(default_factory=OpenMcInputGenerator)

    @property
    def scenario_dir(self) -> Path:
        """Répertoire du scénario, calculé depuis le répertoire courant."""
        return Path.cwd() / "Scenarios" / self.scenario

    @property
    def config_path(self) -> Path:
        """Chemin du fichier de configuration du scénario."""
        return self.scenario_dir / CONFIG_FILENAME

    def main(self) -> None:
        """Sélectionne et lance le générateur associé au code configuré.

        Lève ``ValueError`` si le code neutronique n'est pas pris en charge ;
        la génération peut créer ou modifier les fichiers d'entrée du cas.
        """
        readers = {
            "openmc": self._run_openmc,
        }
        try:
            read = readers[self.neutro_code]
        except KeyError:
            raise ValueError(
                f"Code neutronique non supporté : {self.neutro_code!r} "
                f"(supportés : {', '.join(readers)})"
            ) from None

        logger.info("Simulation neutronique %s (itération %d)",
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

    def _run_openmc(self) -> None:
        """Transmet à OpenMC les paramètres du scénario et lance la génération.

        Lit les options ``openmc`` de la configuration, met à jour le générateur
        embarqué et délègue la création des fichiers d'entrée.
        """
        settings = self._load_config()["openmc"]

        self.openmc_input.batches = settings["batches"]
        self.openmc_input.inactive = settings["inactive"]
        self.openmc_input.particles = settings["particles"]
        self.openmc_input.scenario = self.scenario
        self.openmc_input.casename = self.casename
        self.openmc_input.iteration = self.iteration
        self.openmc_input.main()