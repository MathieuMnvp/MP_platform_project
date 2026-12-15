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
    mc_samples_per_voxel: int = 5000
    seed: int = 42
    scenario: str = "scenario"
    iteration: int = 0
    casename: str = "default"

    @property
    def results_dir(self):
        return Path.cwd() / "Results" / self.casename / str(self.iteration) / "Thermohydraulics"
    
    @property
    def output_dir(self):
        return Path.cwd() / "Results" / self.casename / str(self.iteration) / "TH_output.csv"
    
    def main(self):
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
        subprocess.run(["postProcess", "-func", "writeCellCentres", "-latestTime"], cwd=results_dir, check=True)
        subprocess.run(["foamToVTK", "-latestTime"], cwd=results_dir, check=True)

    def _find_latest_vtu(self, results_dir):
        time_dirs = [
        d for d in os.listdir(results_dir)
        if os.path.isdir(os.path.join(results_dir, d))
        and re.fullmatch(r"\d+(\.\d+)?", d)]

        time_dirs_sorted = sorted(time_dirs, key=lambda x: float(x))
        last_timestep_dir = time_dirs_sorted[-1]
        vtu_file = os.path.join(results_dir, "VTK", f"Thermohydraulics_{str(last_timestep_dir)}", "internal.vtu")
        return vtu_file

    def _read_unstructured_grid(self, vtu_path: str):
        r = vtk.vtkXMLUnstructuredGridReader()
        r.SetFileName(vtu_path)
        r.Update()
        ug = r.GetOutput()
        return ug

    def _output_plot(self, NN, output_dir):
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
        xmin, xmax, ymin, ymax, zmin, zmax = bounds
        sx = (xmax - xmin) / nx
        sy = (ymax - ymin) / ny
        sz = (zmax - zmin) / nz
        return (xmin, ymin, zmin), (sx, sy, sz)

    def _voxel_bounds(self, origin, spacing, i, j, k): 
        ox, oy, oz = origin
        sx, sy, sz = spacing
        return (ox + (i-1)*sx, ox + i*sx,
                oy + (j-1)*sy, oy + j*sy,
                oz + (k-1)*sz, oz + k*sz)

    def _random_points(self, x0, x1, y0, y1, z0, z1, n):
        r = np.random.rand(n, 3)
        r[:,0] = x0 + (x1 - x0)*r[:,0]
        r[:,1] = y0 + (y1 - y0)*r[:,1]
        r[:,2] = z0 + (z1 - z0)*r[:,2]
        return r

    def _extract_cell_scalar_getter(self, ugrid, name):
        arr = ugrid.GetCellData().GetArray(name)
        if arr is None:
            raise RuntimeError(f"Champ CellData {name} introuvable dans le VTU.")
        def get_val(cid):
            return arr.GetTuple1(cid)
        return get_val

    def _monte_carlo_voxel_average(self, ugrid, bounds, nx, ny, nz,
                                samples_per_voxel, seed): 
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

