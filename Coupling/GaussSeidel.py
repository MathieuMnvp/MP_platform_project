from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
import shutil
import math
import logging
import sys

import pandas as pd
import numpy as np

from Neutronics.NeInputGenerator import NeInputGenerator
from Neutronics.NeOutputReader import NeOutputReader
from Thermohydraulics.ThInputGenerator import ThInputGenerator
from Thermohydraulics.ThOutputReader import ThOutputReader
from Utils.JSON_server import JSON_server
from Utils.json_utils import json_reader

__all__ = ["GaussSeidel"]

logger = logging.getLogger(__name__)

CONFIG_FILENAME = "config.json"
CONVERGENCE_FILENAME = "convergence.csv"

@dataclass
class GaussSeidel:
    """Exécute le couplage neutronics–thermohydraulique par itérations Gauss-Seidel."""
    casename: str = "default"
    scenario: str = "default"
    thermo_code: str = "default"
    neutro_code: str = "default"
    iteration: int = 1
    start_iteration: int = 1
    last_iteration: int = 1

    ne_input: NeInputGenerator = field(default_factory=NeInputGenerator)
    ne_output: NeOutputReader = field(default_factory=NeOutputReader)
    th_input: ThInputGenerator = field(default_factory=ThInputGenerator)
    th_output: ThOutputReader = field(default_factory=ThOutputReader)
    JSserv: JSON_server = field(default_factory=JSON_server)
    
    def __post_init__(self) -> None:
        """Valide les bornes d'itération initiales de l'instance."""
        if self.last_iteration <= 0:
            raise ValueError("last_iteration doit être > 0")
        if self.start_iteration <= 0:
            raise ValueError("start_iteration doit être > 0")
        if self.start_iteration > self.last_iteration:
            raise ValueError(
                f"start_iteration ({self.start_iteration}) doit être "
                f"<= last_iteration ({self.last_iteration})"
            )  

    @property
    def scenario_dir(self) -> Path:
        """Répertoire du scénario courant."""
        return Path.cwd() / "Scenarios" / self.scenario
    
    @property
    def results_dir(self) -> Path:
        """Répertoire des résultats du cas courant."""
        return Path.cwd() / "Results" / self.casename

    @property
    def config_path(self) -> Path:
        """Chemin du fichier de configuration du scénario."""
        return self.scenario_dir / CONFIG_FILENAME

    @property
    def convergence_path(self) -> Path:
        """Chemin du fichier récapitulant la convergence."""
        return self.results_dir / CONVERGENCE_FILENAME

    # ------------------------------------------------------------------
    # main
    # ----------------------------------------------------------------

    def main(self, restart: bool = False) -> None:
        """Lance le calcul, ou le reprend si ``restart`` est vrai.

        Args:
            restart: Reprendre un cas existant plutôt que démarrer un nouveau.
        """
        self._apply_config()

        first_iteration=self.start_iteration
        if restart and self._is_case_already_converged():
            return
        elif restart:
            first_iteration = self._resume()
        else: 
            if Path(self.results_dir).exists():
                raise ValueError(f"Le calcul {self.casename} existe déjà. Ajoute le flag --restart pour le reprendre")

        logger.info(
            "Couplage Gauss-Seidel : itérations %d → %d (case=%s, scenario=%s)",
            first_iteration, self.last_iteration, self.casename, self.scenario,
        )

        for iteration in range(first_iteration, self.last_iteration + 1):
            self._run_iteration(iteration)

            if iteration > self.start_iteration and self._has_converged(iteration):
                logger.info("Convergence atteinte à l'itération %d", iteration)
                with open(self.convergence_path, "a", encoding="utf-8") as fichier:
                    fichier.write("Couplage déjà convergé!")
                return

        logger.warning(
            "Pas de convergence après %d itérations", self.last_iteration
        )

    # ------------------------------------------------------------------
    # Couplage
    # ------------------------------------------------------------------            

    def _run_iteration(self, iteration: int) -> None:
        """Exécute une itération complète en gardant le serveur JSON actif.

        Args:
            iteration: Numéro de l'itération à calculer.
        """
        logger.info("--- Itération %d ---", iteration)
        self.JSserv.start()
        try:
            self.JSserv.json_server("iteration", int(iteration))
            self._run_neutronics(iteration)
            self._run_thermohydraulics(iteration)
        finally:
            self.JSserv.stop()

    def _run_neutronics(self, iteration: int) -> None:
        """Exécute les modules d'entrée et de sortie neutroniques.

        Args:
            iteration: Numéro de l'itération courante.
        """
        self.JSserv.json_server("physics", "neutronics")
        for module in (self.ne_input, self.ne_output):
            self._configure(module, iteration, neutro_code=self.neutro_code)
            module.main()

    def _run_thermohydraulics(self, iteration: int) -> None:
        """Exécute les modules d'entrée et de sortie thermohydrauliques.

        Args:
            iteration: Numéro de l'itération courante.
        """
        self.JSserv.json_server("physics", "thermohydraulics")
        for module in (self.th_input, self.th_output):
            self._configure(module, iteration, thermo_code=self.thermo_code)
            module.main()

    def _configure(self, module, iteration: int, **extra) -> None:
        """Propage l'état courant du couplage à un sous-module.

        Args:
            module: Sous-module dont les attributs doivent être configurés.
            iteration: Numéro de l'itération courante.
            **extra: Attributs supplémentaires à affecter au sous-module.
        """
        module.casename = self.casename
        module.scenario = self.scenario
        module.iteration = iteration
        for key, value in extra.items():
            setattr(module, key, value)

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------
        
    def _apply_config(self) -> None:
        """Charge la configuration et actualise les codes et bornes d'itération."""
        config = self._load_config()
        self.neutro_code = config["neutronics"]
        self.thermo_code = config["thermohydraulics"]

        coupling_cfg = config["coupling_dependant"]
        self.last_iteration = coupling_cfg["total_iteration"]
        self.start_iteration = coupling_cfg["starting_iteration"]
        self._validate_iterations()

        self.JSserv.json_server("neutronics", self.neutro_code)
        self.JSserv.json_server("thermohydraulics", self.thermo_code)

    def _load_config(self) -> dict:
        """Lit et retourne la configuration JSON du scénario.

        Raises:
            FileNotFoundError: Si le fichier de configuration est absent.
        """
        if not self.config_path.is_file():
            raise FileNotFoundError(f"Config introuvable : {self.config_path}")
        return json_reader(str(self.config_path))

    def _validate_iterations(self) -> None:
        """Vérifie que les bornes d'itération forment un intervalle valide."""
        if self.start_iteration <= 0:
            raise ValueError("start_iteration doit être > 0")
        if self.last_iteration <= 0:
            raise ValueError("last_iteration doit être > 0")
        if self.start_iteration > self.last_iteration:
            raise ValueError(
                f"start_iteration ({self.start_iteration}) doit être <= "
                f"last_iteration ({self.last_iteration})")

    # ------------------------------------------------------------------
    # Convergence
    # ------------------------------------------------------------------

    def _has_converged(self, iteration: int) -> bool:
        """Retourne vrai si les critères de convergence sont tous satisfaits.

        Args:
            iteration: Itération à comparer à la précédente.

        Returns:
            Vrai si les trois critères de convergence sont satisfaits.
        """
        if not self.convergence_path.is_file():
            logger.debug("Pas encore de fichier de convergence")
            return False

        data = pd.read_csv(self.convergence_path)
        if len(data) < 2:
            return False
        keff_converged = self._check_keff_convergence(iteration)
        spatial_power_converged = self._check_power_spatial_convergence(iteration)
        spatial_temp_converged = self._check_temp_spatial_convergence(iteration)
    
        return keff_converged and spatial_power_converged and spatial_temp_converged      

    def _check_keff_convergence(self, iteration:int) -> bool:
        """Compare les ``keff`` consécutifs à leur incertitude combinée.

        Args:
            iteration: Itération dont le ``keff`` est évalué.

        Returns:
            Vrai si le résidu respecte le seuil configuré.
        """
        data = pd.read_csv(self.convergence_path)

        config = self._load_config()
        CONVERGENCE_THRESHOLD = config["convergence"]["CONVERGENCE_THRESHOLD"]
        MARGIN_FACTOR = config["convergence"]["MARGIN_FACTOR"]

        keff_old = data.loc[data["iteration"] == iteration-1, "keff"].item()
        keff_new = data.loc[data["iteration"] == iteration, "keff"].item()

        sigma_old = data.loc[data["iteration"] == iteration-1, "sigma_keff"].item()
        sigma_new = data.loc[data["iteration"] == iteration, "sigma_keff"].item()

        sigma_combined = math.hypot(sigma_new, sigma_old)
        if sigma_combined == 0.0:
            logger.warning("sigma_keff nul : convergence non évaluable")
            self._record_residual(data, residual=0)
            return False

        residual = abs(keff_new - keff_old) / sigma_combined
        logger.info("Itération %d — résidu keff = %.3f (seuil = %.1f)",
                    iteration, residual, CONVERGENCE_THRESHOLD)

        self._record_residual(data, residual)
        return residual <= CONVERGENCE_THRESHOLD * MARGIN_FACTOR

    def _check_power_spatial_convergence(self, iteration:int) -> bool:
        """Évalue les écarts normalisés de puissance entre deux itérations.

        Args:
            iteration: Itération dont les puissances sont comparées.

        Returns:
            Vrai si le score z maximal ne dépasse pas 2.
        """
        new_power = pd.read_csv(self.results_dir / str(iteration) / "NE_nodes_power.csv")
        old_power = pd.read_csv(self.results_dir / str(iteration-1) / "NE_nodes_power.csv")

        z_score_list=[]
        for i in new_power["nz"]:
            new_row = new_power.loc[new_power["nz"] == i]
            old_row = old_power.loc[old_power["nz"] == i]
            z_score = np.abs(new_row["Power"].item() - old_row["Power"].item()) / np.hypot(new_row["Std_dev"].item(), old_row["Std_dev"].item())
            z_score_list.append(z_score)

        max_z_score = max(z_score_list)
        self._record_power_L2_norm(max_z_score)
        
        logger.info("Itération %d — Puissance spatiale : z score maximum de %.3f",
                    iteration, max_z_score)
        return max_z_score <= 2

    def _check_temp_spatial_convergence(self, iteration:int) -> bool:
        """Compare les champs de température des deux dernières itérations.

        Args:
            iteration: Itération dont les températures sont comparées.

        Returns:
            Vrai si l'écart relatif L2 ne dépasse pas 1 %.
        """
        new_temp_df = pd.read_csv(self.results_dir / str(iteration) / "TH_output.csv")
        old_temp_df = pd.read_csv(self.results_dir / str(iteration-1) / "TH_output.csv")
        temp_new = new_temp_df["T"].to_numpy() 
        temp_old = old_temp_df["T"].to_numpy()

        temp_relative_L2 = np.linalg.norm(temp_new - temp_old)/np.linalg.norm(temp_old)

        logger.info("Itération %d — résidu Température = %.3f",
            iteration, temp_relative_L2)
        self._record_temp_L2_norm(float(temp_relative_L2))
        return temp_relative_L2 <= 0.01

    def _record_temp_L2_norm(self, temp_relative_L2: float) -> None:
        """Enregistre l'écart relatif L2 de température dans le CSV de convergence.

        Args:
            temp_relative_L2: Écart relatif à consigner.
        """
        data = pd.read_csv(self.convergence_path)
        if "temp_relative_L2" not in data.columns:
            data["temp_relative_L2"] = pd.NA
        data.loc[data.index[-1], "temp_relative_L2"] = temp_relative_L2
        data.to_csv(self.convergence_path, index=False, float_format="%.6f")

    def _record_power_L2_norm(self, max_z_score: float) -> None:
        """Enregistre le score z maximal des puissances dans le CSV de convergence.

        Args:
            max_z_score: Score maximal à consigner.
        """
        data = pd.read_csv(self.convergence_path)
        if "max_z_score" not in data.columns:
            data["max_z_score"] = pd.NA
        data.loc[data.index[-1], "max_z_score"] = max_z_score
        data.to_csv(self.convergence_path, index=False, float_format="%.6f")

    def _record_residual(self, data: pd.DataFrame, residual: float) -> None:
        """Enregistre le résidu ``keff`` dans les données de convergence.

        Args:
            data: Tableau de convergence à mettre à jour et sauvegarder.
            residual: Résidu à consigner.
        """
        if "keff_residual" not in data.columns:
            data["keff_residual"] = pd.NA
        data.loc[data.index[-1], "keff_residual"] = residual
        data.to_csv(self.convergence_path, index=False, float_format="%.6f")

    # ------------------------------------------------------------------
    # Restart
    # ------------------------------------------------------------------

    def _resume(self) -> int:
        """Répare au besoin la dernière itération puis retourne la suivante.

        Returns:
            Numéro de la prochaine itération à exécuter.

        Raises:
            FileNotFoundError: Si aucun résultat ne permet de reprendre le cas.
        """
        latest = self._latest_completed_iteration()
        if latest is None:
            raise FileNotFoundError(
                f"Impossible de redémarrer : aucun résultat dans "
                f"'{self.results_dir}'"
            )
        logger.info("Reprise détectée à l'itération %d", latest)
        self.JSserv.start()
        try:
            iteration_dir = self.results_dir / str(latest)
            self.JSserv.json_server("iteration", int(latest))
            if (iteration_dir / "NE_output.csv").is_file(): 
                shutil.rmtree(iteration_dir / "Thermohydraulics", ignore_errors=True)
                self._run_thermohydraulics(latest)
            else:
                shutil.rmtree(iteration_dir / "Neutronics", ignore_errors=True)
                self._run_neutronics(latest)
                self._run_thermohydraulics(latest)
        finally:
            self.JSserv.stop()

        if self._has_converged(latest):
            logger.info("Convergence atteinte à l'itération %d", latest)
            return
        return latest + 1

    def _is_case_already_converged(self) -> bool:
        """Indique si le fichier de convergence marque le cas comme terminé."""
        convergence = pd.read_csv(self.convergence_path)

        if convergence.empty:
            return False

        derniere_iteration = str(convergence["iteration"].iloc[-1]).strip()
        if derniere_iteration == "Couplage convergé!":
            logger.info("Couplage déjà convergé!")
            return True

        return False

    def _latest_completed_iteration(self) -> int | None:
        """Retourne le plus grand numéro de répertoire d'itération disponible."""
        if not self.results_dir.is_dir():
            return None
        iterations = [
            int(p.name) for p in self.results_dir.iterdir()
            if p.is_dir() and p.name.isdigit()
        ]
        return max(iterations, default=None)

