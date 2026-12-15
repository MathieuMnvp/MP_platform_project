from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import os
import logging
import time
import sys
from Utils.json_utils import json_reader
import xml.etree.ElementTree as ET
from IPython.display import Image

import pandas as pd
import matplotlib.pyplot as plt
import numpy as np
import openmc

__all__ = ["OpenMcOutputReader"]

logger = logging.getLogger(__name__)

@dataclass
class OpenMcOutputReader:
    """Extrait les résultats OpenMC et les exporte sous forme de données exploitables."""
    batches: int = 300
    iteration: int = 0
    scenario: str = "default"
    casename: str = "default"

    @property
    def output_dir(self):
        """Chemin du CSV des puissances par cellule neutronique pour l'itération."""
        return Path.cwd() / "Results" / self.casename / str(self.iteration) / "NE_output.csv"

    @property
    def power_nodes_dir(self):
        """Chemin du CSV des puissances et incertitudes agrégées par niveau axial."""
        return Path.cwd() / "Results" / self.casename / str(self.iteration) / "NE_nodes_power.csv"
    
    @property
    def results_dir(self):
        """Répertoire contenant les fichiers de résultat OpenMC de l'itération."""
        return Path.cwd() / "Results" / self.casename / str(self.iteration) / "Neutronics"
    
    @property
    def scenario_dir(self):
        """Répertoire de configuration du scénario courant."""
        return Path.cwd() / "Scenarios" / self.scenario 

    def main(self) -> None:
        """Extrait les résultats OpenMC et écrit les CSV de puissance et le graphique.

        Met également à jour `Results/<cas>/convergence.csv` avec le keff.
        """
    
        start=time.time()

        logger.info("Lecture des données NE en cours...")

        output_dir = self.output_dir
        results_dir = self.results_dir
        iteration = self.iteration
        power_nodes_dir = self.power_nodes_dir

        self.extract_keff(results_dir, iteration)

        nx, ny, nz = self.extract_dim(results_dir)
        P_target = self.extract_power(self.scenario_dir)

        os.makedirs(results_dir, exist_ok=True)

        tally_power, tally_id, tally_stv_dev = self.output_read(results_dir, iteration)
        self.z_values, self.z_power_list, self.z_std_dev_list = self.output_plot(tally_id, tally_stv_dev, tally_power, P_target, nz)

        data_power_std_dev = {"nz": self.z_values, "Power": self.z_power_list, "Std_dev": self.z_std_dev_list}
        dff = pd.DataFrame(data_power_std_dev)
        os.makedirs(os.path.dirname(power_nodes_dir), exist_ok=True)
        dff.to_csv(power_nodes_dir, index=False, float_format="%.5f")

        ix, iy, iz, Pw, Pw_std_dev = self.output_file_creation(tally_id, tally_power, tally_stv_dev, P_target)

        data = {"ix": ix, "iy": iy, "iz": iz, "Power": Pw, "Power_Std_Dev": Pw_std_dev}
        
        df = pd.DataFrame(data)
        os.makedirs(os.path.dirname(output_dir), exist_ok=True)
        df.to_csv(output_dir, index=False, float_format="%.5f")
        logger.info(f"Écriture de {output_dir} et {power_nodes_dir} finie.")

        end=time.time()
        logger.info(f"Lecture des résultats NE en {round(end-start, 0)}s")

    def extract_keff(self, results_dir, iteration):
        """Lit le keff du statepoint et ajoute ses valeurs au CSV de convergence.

        Args:
            results_dir: Répertoire contenant le statepoint OpenMC.
            iteration: Indice d'itération écrit dans le CSV.

        Effet de bord:
            Crée ou met à jour `Results/<cas>/convergence.csv`.
        """
        n = self.batches

        with openmc.StatePoint(os.path.join(results_dir, f"statepoint.{n}.h5"), autolink=False) as sp: 
            keff = sp.keff           
            valeur = keff.nominal_value   
            sigma  = keff.std_dev

        keff_path = os.path.join(os.getcwd(), "Results", self.casename, "convergence.csv")
        os.makedirs(os.path.dirname(keff_path), exist_ok=True)
        
        nouvelle_ligne = pd.DataFrame({
            "iteration": [iteration],
            "keff": [valeur],
            "sigma_keff": [sigma]
        })

        if os.path.isfile(keff_path):
            df_existant = pd.read_csv(keff_path)
            df_final = pd.concat([df_existant, nouvelle_ligne], ignore_index=True)
        else:
            df_final = nouvelle_ligne

        df_final.to_csv(keff_path, index=False, float_format="%.6f")

    def extract_dim(self, results_dir):
        """Lit les dimensions du maillage depuis `settings.xml`.

        Args:
            results_dir: Répertoire contenant le fichier XML OpenMC.

        Returns:
            Tuple `(nx, ny, nz)` des nombres de cellules selon chaque axe.
        """
        tree = ET.parse(os.path.join(results_dir, 'settings.xml'))
        root = tree.getroot()

        mesh = root.find("mesh[@id='1']")
        dimension = mesh.find('dimension').text
        dim = list(map(int, dimension.split()))  

        nx = dim[0]
        ny = dim[1]
        nz = dim[2]

        return nx, ny, nz
    
    def extract_power(self, scenario_dir):
        """Retourne la puissance cible (`power`) lue dans le `config.json` du scénario.

        Args:
            scenario_dir: Répertoire où se trouve le fichier de configuration.
        """
        config_file = os.path.join(scenario_dir, "config.json")
        data = json_reader(config_file)
        P_target = data["power"]

        return P_target

    def output_read(self, results_dir, iteration):
        """Lit les puissances moyennes, écarts-types et identifiants du tally OpenMC.

        Args:
            results_dir: Répertoire contenant le statepoint.
            iteration: Indice utilisé pour sélectionner le tally de puissance.

        Returns:
            Tuple `(puissances, identifiants, écarts-types)` sous forme de tableaux.
        """
        n = self.batches

        with openmc.StatePoint(os.path.join(results_dir, f"statepoint.{n}.h5"), autolink=False) as sp: 
            tally = sp.get_tally(name=f'kappa_fission_per_cell{iteration}')
            tally_power = tally.mean.ravel()
            tally_std_dev = tally.std_dev.ravel()
            tally_id =  tally.filters[0].bins

        return tally_power, tally_id, tally_std_dev
    
    def output_file_creation(self, tally_id, tally_power, tally_std_dev, P_target):
        """Met à l'échelle les tallies pour que leur somme égale la puissance cible.

        Args:
            tally_id: Identifiants maillés tridimensionnels des cellules.
            tally_power: Puissance moyenne brute de chaque cellule.
            tally_std_dev: Écart-type brut associé à chaque cellule.
            P_target: Puissance totale à répartir.

        Returns:
            Tuple `(ix, iy, iz, puissance, écart_type)` des colonnes à exporter.
        """
        logger.info("Fichier de sortie CSV en écriture...")

        P_tot = tally_power.sum()
        scaling_factor = P_target / P_tot
        Pw = np.round(tally_power * scaling_factor, 5)
        Pw_std_dev = np.round(tally_std_dev * scaling_factor, 5)

        tally_id_array = np.array(tally_id)

        IX = tally_id_array[:, 0]
        IY = tally_id_array[:, 1]
        IZ = tally_id_array[:, 2]

        return IX, IY, IZ, Pw, Pw_std_dev


    def output_plot(self, tally_id, tally_stv_dev, tally_power, P_target, nz):
        """Agrège les tallies par plan axial et enregistre le graphique de puissance.

        Args:
            tally_id: Identifiants tridimensionnels des cellules du tally.
            tally_stv_dev: Écarts-types bruts des puissances par cellule.
            tally_power: Puissances moyennes brutes par cellule.
            P_target: Puissance totale cible utilisée pour la normalisation.
            nz: Nombre de niveaux axiaux.

        Returns:
            Tuple des indices axiaux, puissances agrégées et écarts-types agrégés.

        Effet de bord:
            Enregistre un graphique dans le répertoire du cas et renseigne les
            listes et valeurs axiales de l'instance.
        """
        logger.info("Création d'un graphique de la puissance maillée")
        P_tot = tally_power.sum()
        P_cells = np.round(P_target * tally_power / P_tot, 5)
        std_dev_cells = np.round(P_target * tally_stv_dev / P_tot, 5)

        heat_power = {cid: val for cid, val in zip(tally_id, P_cells)}
        std_dev_heat_power = {cid: val for cid, val in zip(tally_id, std_dev_cells)}

        self.z_power_list = []
        self.z_std_dev_list = []
        for z in range (1, nz+1):
            xy_list_power = []
            xy_list_std_dev = []
            for key in heat_power.keys():
                if str(key[-1]) == str(z):
                    xy_list_power.append(heat_power[key])
                    xy_list_std_dev.append(std_dev_heat_power[key])
            self.z_power_list.append(np.sum(xy_list_power))
            self.z_std_dev_list.append(np.sum(xy_list_std_dev))
        self.z_values = np.arange(1, nz+1) 

        plt.clf()
        plt.errorbar(self.z_values, self.z_power_list, yerr=self.z_std_dev_list, fmt="o-", capsize=4, label="Puissance ± 1 écart-type")

        plt.xlabel("Nodes")
        plt.ylabel("Power in Watts")
        plt.title("Power in a node")
        plt.grid(True)
        plt.savefig(os.path.join(os.getcwd(), "Results", self.casename, str(self.iteration),"Z mesh power plot"), dpi=300, bbox_inches="tight")
        logger.info("Graphique de la puissance maillée créé")

        return self.z_values, self.z_power_list, self.z_std_dev_list
