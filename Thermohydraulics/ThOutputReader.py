from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from Thermohydraulics.openfoam.OpenFOAMOutputReader import OpenFOAMOutputReader

__all__ = ["ThOutputReader"]

logger = logging.getLogger(__name__)

CONFIG_FILENAME = "config.json"

@dataclass
class ThOutputReader:
    """Configure et coordonne la lecture des résultats thermohydrauliques.

    Les paramètres identifient l'itération, le cas, le scénario et le code
    utilisé ; ``opemfoam_output`` délègue l'extraction propre à OpenFOAM.
    """

    iteration: int = 0
    casename: str = "default"
    scenario: str = "default"
    thermo_code: str = "default"

    opemfoam_output: OpenFOAMOutputReader = field(default_factory=OpenFOAMOutputReader)

    @property
    def scenario_dir(self) -> Path:
        """Répertoire du scénario, calculé depuis le répertoire courant."""
        return Path.cwd() / "Scenarios" / self.scenario

    @property
    def results_dir(self):
        """Répertoire de travail des résultats de l'itération courante."""
        return Path.cwd() / "Results" / self.casename / str(self.iteration) / "Thermohydraulics"
    
    @property
    def output_dir(self):
        """Chemin du fichier CSV de sorties thermohydrauliques agrégées."""
        return Path.cwd() / "Results" / self.casename / str(self.iteration) / "TH_output.csv"

    @property
    def config_path(self) -> Path:
        """Chemin du fichier de configuration du scénario."""
        return self.scenario_dir / CONFIG_FILENAME

    def main(self) -> None:
        """Sélectionne et lance le lecteur associé au code configuré.

        Lève ``ValueError`` si le code thermohydraulique n'est pas pris en
        charge ; la lecture peut produire ou mettre à jour les fichiers résultats.
        """
        readers = {
            "openfoam": self._read_openfoam,
        }
        try:
            read = readers[self.thermo_code]
        except KeyError:
            raise ValueError(
                f"Code thermohydraulique non supporté : {self.thermo_code!r} "
                f"(supportés : {', '.join(readers)})"
            ) from None

        logger.info("Lecture des sorties %s (itération %d)",
                    self.thermo_code, self.iteration)
        read()

    def _read_openfoam(self) -> None:
            """Configure le lecteur OpenFOAM et lui délègue l'extraction des sorties.

            Transmet le scénario, le cas et l'itération ; le lecteur peut créer
            ou mettre à jour les fichiers contenant les résultats extraits.
            """
            self.opemfoam_output.scenario = self.scenario
            self.opemfoam_output.casename = self.casename
            self.opemfoam_output.iteration = self.iteration
            self.opemfoam_output.main()