from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from Thermohydraulics.openfoam.OpenFOAMInputGenerator import OpenFOAMInputGenerator

__all__ = ["ThInputGenerator"]

logger = logging.getLogger(__name__)

CONFIG_FILENAME = "config.json"

@dataclass
class ThInputGenerator:
    """Configure et lance la génération des entrées thermohydrauliques.

    Les paramètres identifient l'itération, le cas, le scénario et le code
    utilisé ; ``openfoam_input`` délègue la génération propre à OpenFOAM.
    """

    iteration: int = 0
    casename: str = "default"
    scenario: str = "default"
    thermo_code: str = "default"

    openfoam_input: OpenFOAMInputGenerator = field(default_factory=OpenFOAMInputGenerator)

    @property
    def results_dir(self) -> Path:
        """Répertoire des résultats de l'itération thermohydraulique."""
        return Path.cwd() / "Results" / self.casename / str(self.iteration) / "Thermohydraulics"

    @property
    def scenario_dir(self) -> Path:
        """Répertoire du scénario, calculé depuis le répertoire courant."""
        return Path.cwd() / "Scenarios" / self.scenario   

    def main(self) -> None:
        """Sélectionne et lance le générateur associé au code configuré.

        Lève ``ValueError`` si le code thermohydraulique n'est pas pris en
        charge ; la génération peut créer ou modifier des fichiers d'entrée.
        """
        readers = {
            "openfoam": self._run_openfoam,
        }
        try:
            read = readers[self.thermo_code]
        except KeyError:
            raise ValueError(
                f"Code thermohydraulique non supporté : {self.thermo_code!r} "
                f"(supportés : {', '.join(readers)})"
            ) from None

        logger.info("Simulation thermohydraulique %s (itération %d)",
                    self.thermo_code, self.iteration)
        read()

    def _run_openfoam(self) -> None:
            """Configure le générateur OpenFOAM et lance la création des entrées.

            Transmet le scénario, le cas et l'itération ; le générateur peut
            créer ou modifier les fichiers d'entrée de la simulation.
            """
            self.openfoam_input.scenario = self.scenario
            self.openfoam_input.casename = self.casename
            self.openfoam_input.iteration = self.iteration
            self.openfoam_input.main()