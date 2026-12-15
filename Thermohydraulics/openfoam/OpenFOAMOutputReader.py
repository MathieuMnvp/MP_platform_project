from __future__ import annotations

import os
import subprocess
import logging
from dataclasses import dataclass, field
from pathlib import Path
import time
import re
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd
import vtk
import matplotlib.pyplot as plt

__all__ = ["OpenFOAMOutputReader"]

logger = logging.getLogger(__name__)

@dataclass
class OpenFOAMOutputReader:
    """Extrait et agrège les résultats thermohydrauliques d'un calcul OpenFOAM."""
    mc_samples_per_voxel: int = 5000
    seed: int = 42
    scenario: str = "scenario"
    iteration: int = 0
    casename: str = "default"

    @property
    def results_dir(self):
        """Répertoire des résultats OpenFOAM pour le cas et l'itération courants."""
        return Path.cwd() / "Results" / self.casename / str(self.iteration) / "Thermohydraulics"
    
    @property
    def output_dir(self):
        """Chemin du CSV de température et de densité moyennes par voxel."""
        return Path.cwd() / "Results" / self.casename / str(self.iteration) / "TH_output.csv"
    
    def main(self):
        """Exporte les champs OpenFOAM, les moyenne par voxel et écrit CSV et graphique.

        Les dimensions et bornes du maillage sont lues dans le `settings.xml`
        des résultats neutroniques.
        """
        start=time.time()
        # TODO: Ajouter les meshs rectilignes (pour le multi-assemblages)
        logger.info("Lecture des résultats TH en cours...")

        results_dir = self.results_dir
        output_dir = self.output_dir

        settings_dir = Path.cwd() / "Results" / self.casename / str(self.iteration) / "Neutronics"

        nx, ny, nz, xmin, xmax, ymin, ymax, zmin, zmax = self._extract_dim(settings_dir)

        bounds = (xmin, xmax, ymin, ymax, zmin, zmax)

        self._export_openfoam_to_vtk(results_dir)
        vtu_path = self._find_latest_vtu(results_dir)
        ug = self._read_unstructured_grid(vtu_path)
        
        ix, iy, iz, Tavg, Ravg, extras = self._monte_carlo_voxel_average(
            ug, bounds, nx, ny, nz,
            self.mc_samples_per_voxel, self.seed) 
        
        data = {"ix": ix, "iy": iy, "iz": iz,   
                "T": Tavg, "rho" : Ravg,
                "valid": extras["valid"]}
        
        df = pd.DataFrame(data)
        df.to_csv(output_dir, index=False, float_format="%.8f")
        self._output_plot(nz, output_dir)

        end=time.time()
        logger.info(f"Écriture de {output_dir} finie.")
        logger.info(f"Lecture des résultats TH en {round(end-start, 0)}s")

    def _extract_dim(self, settings_dir):
        """Extrait dimensions et bornes du maillage depuis `settings.xml`.

        Args:
            settings_dir: Répertoire contenant le fichier `settings.xml` neutronique.

        Returns:
            Tuple `(nx, ny, nz, xmin, xmax, ymin, ymax, zmin, zmax)` ; les bornes
            sont converties des centimètres en mètres.
        """
        tree = ET.parse(os.path.join(settings_dir, 'settings.xml'))
        root = tree.getroot()

        mesh = root.find("mesh[@id='1']")
        dimension = mesh.find('dimension').text
        dim = list(map(int, dimension.split()))  

        ix = dim[0]
        iy = dim[1]
        iz = dim[2]
    
        lower_left = mesh.find('lower_left').text
        ll = list(map(float, lower_left.split()))

        xmin = ll[0]/100
        ymin = ll[1]/100
        zmin = ll[2]/100

        upper_right = mesh.find('upper_right').text
        ur = list(map(float, upper_right.split()))

        xmax = ur[0]/100
        ymax = ur[1]/100
        zmax = ur[2]/100

        return ix, iy, iz, xmin, xmax, ymin, ymax, zmin, zmax

    def _export_openfoam_to_vtk(self, results_dir):
        """Génère les centres de cellules et exporte le dernier état au format VTK.

        Args:
            results_dir: Répertoire du cas OpenFOAM à traiter.

        Effet de bord:
            Exécute `postProcess` et `foamToVTK`, qui créent les fichiers associés.
        """
        subprocess.run(["postProcess", "-func", "writeCellCentres", "-latestTime"], cwd=results_dir, check=True)
        subprocess.run(["foamToVTK", "-latestTime"], cwd=results_dir, check=True)

    def _find_latest_vtu(self, results_dir):
        """Construit le chemin du fichier VTU pour le dernier répertoire temporel.

        Args:
            results_dir: Répertoire contenant les temps et le dossier `VTK`.

        Returns:
            Chemin de `internal.vtu` associé au temps numérique le plus élevé.
        """
        time_dirs = [
        d for d in os.listdir(results_dir)
        if os.path.isdir(os.path.join(results_dir, d))
        and re.fullmatch(r"\d+(\.\d+)?", d)]

        time_dirs_sorted = sorted(time_dirs, key=lambda x: float(x))
        last_timestep_dir = time_dirs_sorted[-1]
        vtu_file = os.path.join(results_dir, "VTK", f"Thermohydraulics_{str(last_timestep_dir)}", "internal.vtu")
        return vtu_file

    def _read_unstructured_grid(self, vtu_path: str):
        """Lit un fichier VTU et retourne son maillage non structuré VTK.

        Args:
            vtu_path: Chemin du fichier `internal.vtu` à lire.
        """
        r = vtk.vtkXMLUnstructuredGridReader()
        r.SetFileName(vtu_path)
        r.Update()
        ug = r.GetOutput()
        return ug

    def _output_plot(self, NN, output_dir):
        """Trace la température moyenne par niveau axial et enregistre l'image.

        Args:
            NN: Nombre de niveaux axiaux attendus.
            output_dir: CSV contenant les valeurs par voxel ; seuls les voxels valides
                sont inclus dans les moyennes.

        Raises:
            ValueError: Si au moins un niveau axial ne contient aucune température valide.

        Effet de bord:
            Enregistre le graphique dans le répertoire du cas et de l'itération.
        """
        datas = pd.read_csv(output_dir, usecols=["ix", "iy", "iz", "T", "rho", "valid"])

        datas = datas.loc[datas["valid"] > 0]

        temperature_by_z = datas.groupby("iz")["T"].mean().sort_index()

        expected_z = pd.Index(range(1, NN + 1), name="iz")
        temperature_by_z = temperature_by_z.reindex(expected_z)

        z_values = temperature_by_z.index.to_numpy()
        z_list = temperature_by_z.to_numpy()

        if temperature_by_z.isna().any():
            missing_z = temperature_by_z[temperature_by_z.isna()].index.tolist()
            raise ValueError(f"Température absente pour les niveaux axiaux : {missing_z}")

        z_values = temperature_by_z.index.to_numpy()
        z_list = temperature_by_z.to_numpy()

        plt.clf()
        plt.plot(z_values, z_list, marker="o", linestyle="-")

        plt.xlabel("Nodes")
        plt.ylabel("Temperature in Kelvins")
        plt.title("Temperature for the node")
        plt.grid(True)
        plt.savefig(os.path.join(os.getcwd(), "Results", self.casename, str(self.iteration),"Z water temperature plot"), dpi=300, bbox_inches="tight")
    
    # Méthode Monte-Carlo 

    def _build_image_grid(self, bounds, nx, ny, nz):
        """Convertit les bornes et dimensions du maillage en origine et pas réguliers.

        Args:
            bounds: Bornes `(xmin, xmax, ymin, ymax, zmin, zmax)` en mètres.
            nx: Nombre de voxels selon x.
            ny: Nombre de voxels selon y.
            nz: Nombre de voxels selon z.

        Returns:
            Tuple `(origine, espacement)` utilisé pour construire les voxels.
        """
        xmin, xmax, ymin, ymax, zmin, zmax = bounds
        sx = (xmax - xmin) / nx
        sy = (ymax - ymin) / ny
        sz = (zmax - zmin) / nz
        return (xmin, ymin, zmin), (sx, sy, sz)

    def _voxel_bounds(self, origin, spacing, i, j, k): 
        """Calcule les six bornes du voxel d'indices 1-based `(i, j, k)`.

        Args:
            origin: Coordonnées du coin inférieur du maillage.
            spacing: Pas du maillage selon x, y et z.
            i: Indice du voxel suivant x.
            j: Indice du voxel suivant y.
            k: Indice du voxel suivant z.

        Returns:
            Tuple `(x0, x1, y0, y1, z0, z1)` des bornes du voxel.
        """
        ox, oy, oz = origin
        sx, sy, sz = spacing
        return (ox + (i-1)*sx, ox + i*sx,
                oy + (j-1)*sy, oy + j*sy,
                oz + (k-1)*sz, oz + k*sz)

    def _random_points(self, x0, x1, y0, y1, z0, z1, n):
        """Échantillonne uniformément `n` points dans les bornes tridimensionnelles.

        Args:
            x0, x1: Bornes du voxel selon x.
            y0, y1: Bornes du voxel selon y.
            z0, z1: Bornes du voxel selon z.
            n: Nombre de points à générer.

        Returns:
            Tableau NumPy de forme `(n, 3)`.

        Note:
            Utilise le générateur global NumPy, initialisé par la routine d'agrégation.
        """
        r = np.random.rand(n, 3)
        r[:,0] = x0 + (x1 - x0)*r[:,0]
        r[:,1] = y0 + (y1 - y0)*r[:,1]
        r[:,2] = z0 + (z1 - z0)*r[:,2]
        return r

    def _extract_cell_scalar_getter(self, ugrid, name):
        """Retourne un accesseur scalaire pour un champ CellData du maillage VTK.

        Args:
            ugrid: Maillage VTK non structuré.
            name: Nom du champ scalaire à rechercher.

        Returns:
            Fonction prenant un identifiant de cellule et retournant sa valeur.

        Raises:
            RuntimeError: Si le champ n'est pas présent dans le maillage.
        """
        arr = ugrid.GetCellData().GetArray(name)
        if arr is None:
            raise RuntimeError(f"Champ CellData {name} introuvable dans le VTU.")
        def get_val(cid):
            """Retourne la valeur du champ pour la cellule VTK d'identifiant `cid`."""
            return arr.GetTuple1(cid)
        return get_val

    def _monte_carlo_voxel_average(self, ugrid, bounds, nx, ny, nz,
                                samples_per_voxel, seed): 
        """Estime les moyennes de température et densité dans chaque voxel par Monte-Carlo.

        Args:
            ugrid: Maillage VTK contenant les champs `T` et `rho_post` par cellule.
            bounds: Bornes globales `(xmin, xmax, ymin, ymax, zmin, zmax)`.
            nx: Nombre de voxels selon x.
            ny: Nombre de voxels selon y.
            nz: Nombre de voxels selon z.
            samples_per_voxel: Nombre de points aléatoires testés dans chaque voxel.
            seed: Graine du générateur NumPy pour rendre l'échantillonnage reproductible.

        Returns:
            Tuple des indices de voxels, moyennes de température et densité, et
            dictionnaire `extras` contenant le nombre de points valides par voxel.

        Effet de bord:
            Réinitialise la graine du générateur aléatoire global de NumPy.
        """
        np.random.seed(seed) 

        origin, spacing = self._build_image_grid(bounds, nx, ny, nz)

        ncell = nx * ny * nz
        IX = np.empty(ncell, dtype=np.int64)
        IY = np.empty(ncell, dtype=np.int64)
        IZ = np.empty(ncell, dtype=np.int64)
        Tm = np.full(ncell, np.nan)
        Rm = np.full(ncell, np.nan)
        valid = np.zeros(ncell, dtype=np.int32)

        get_T = self._extract_cell_scalar_getter(ugrid, "T")
        get_R = self._extract_cell_scalar_getter(ugrid, "rho_post")

        locator = vtk.vtkStaticCellLocator()
        locator.SetDataSet(ugrid)
        locator.BuildLocator()

        idx = 0
        for j in range(1, ny+1):          
            for i in range(1, nx+1):      
                for k in range(1, nz+1):  
                    ix = i
                    iy = j
                    iz = k
                    IX[idx], IY[idx], IZ[idx] = ix, iy, iz

                    x0,x1,y0,y1,z0,z1 = self._voxel_bounds(origin, spacing, i, j, k)
                    pts = self._random_points(x0, x1, y0, y1, z0, z1, samples_per_voxel)

                    rsum = 0.0
                    tsum = 0.0
                    cnt = 0
                    for p in pts:
                        cid = locator.FindCell(p.tolist())  # -1 si hors maillage
                        if cid >= 0:
                            tsum += get_T(cid)
                            rsum += get_R(cid)
                            cnt += 1

                    if cnt > 0:
                        Tm[idx] = tsum / cnt
                        Rm[idx] = rsum / cnt
                        valid[idx] = cnt

                    idx += 1

        extras = {"valid": valid}
        return IX, IY, IZ, Tm, Rm, extras

