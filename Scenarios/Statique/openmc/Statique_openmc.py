import openmc
import os
import sys
from PIL import Image
import pandas as pd

__all__ = ["OpenMCInput"]

class OpenMCInput:
    """Construit les entrées OpenMC du scénario statique et intègre les données TH."""

    def __init__(self):
        """Initialise les paramètres, matériaux et dimensions du modèle OpenMC statique."""

        #ID
        self.fuel_material_id=1
        self.helium_material_id=2
        self.zircaloy_material_id=3
        self.AIC_material_id=4
        self.SS304_material_id=5
        self.water_material_id=6

        #Parameters
        #General
        self.AH = 200.5613 #Active height
        self.CP = 1.2618 #Cell pitch
        self.HCP = self.CP/2 #Half of a cell pitch
        self.AP = 21.5313 #Assembly pitch
        self.AG = 0.04035 #Inter-assembly half gap

        #Fuel
        self.FP = 0.4107 #Fuel pellet radius
        self.ICF = 0.4186 #Inner clad radius
        self.OCF = 0.4757 #Outer clad radius

        #Control rod
        self.AR = 0.3844 #Absorber rod radius
        self.ICC = 0.3879 #Inner cladding radius
        self.OCC = 0.4863 #Outer cladding radius
        self.IGT = 0.5618 #Inner guide tube radius
        self.OGT = 0.6029 #Outer guide tube radius

        #Instrument tube
        self.IIT = 0.5598 #Inner instrument tube radius
        self.OIT = 0.6059 #Outer instrument tube radius

        #Variables
        self._NN = 24 #Number of nodes
        self._batches = 0
        self._inactive = 0
        self._particles = 0
        self._iteration = 0
        self._casename = "default"

        #Materials and Geometry
        self.control_rod_list = [40, 43, 46, 55, 65, 88, 91, 94, 97, 100, 139, 142, 148, 151, 190, 193, 196, 199, 202, 225, 235, 244, 247, 250]
        self.instrument_tube_list = [145]


    @property
    def NN(self):
        """Retourne le nombre de niveaux axiaux du maillage."""
        return self._NN

    @NN.setter
    def NN(self, value):
        """Définit le nombre de niveaux axiaux, qui doit être strictement positif."""
        if value <= 0:
            raise ValueError("NN doit être > 0")
        self._NN = value

    @property
    def batches(self):
        """Retourne le nombre total de lots du calcul neutronique."""
        return self._batches

    @batches.setter
    def batches(self, value):
        """Définit le nombre de lots, qui doit être strictement positif."""
        if value <= 0:
            raise ValueError("batches doit être > 0")
        self._batches = value

    @property
    def inactive(self):
        """Retourne le nombre de lots inactifs du calcul."""
        return self._inactive

    @inactive.setter
    def inactive(self, value):
        """Définit le nombre de lots inactifs, qui ne peut pas être négatif."""
        if value < 0:
            raise ValueError("inactive doit être >= 0")
        self._inactive = value

    @property
    def particles(self):
        """Retourne le nombre de particules simulées par lot."""
        return self._particles

    @particles.setter
    def particles(self, value):
        """Définit le nombre de particules, qui doit être strictement positif."""
        if value <= 0:
            raise ValueError("particles doit être >0")
        self._particles = value

    @property
    def iteration(self):
        """Retourne l'indice d'itération courant du calcul couplé."""
        return self._iteration

    @iteration.setter
    def iteration(self, value):
        """Définit l'indice d'itération utilisé pour les entrées et sorties."""
        self._iteration = value

    @property
    def casename(self):
        """Retourne le nom du cas de calcul courant."""
        return self._casename

    @casename.setter
    def casename(self, value):
        """Définit le nom de cas utilisé pour organiser les résultats."""
        self._casename = value

    @property
    def results_dir(self):
        """Retourne le répertoire des fichiers OpenMC du cas et de l'itération."""
        return os.path.join(os.getcwd(), "Results", self.casename, str(self.iteration), "Neutronics")

    @property
    def output_dir(self):
        """Retourne le CSV TH de l'itération précédente à lire par OpenMC."""
        return os.path.join(os.getcwd(), "Results", self.casename, str(self.iteration-1), "TH_output.csv")


    def main(self):
        """Construit les entrées OpenMC du cas, configure les tallies et trace la géométrie."""
        results_dir = self.results_dir
        output_dir = self.output_dir
        iteration = self.iteration

        os.makedirs(results_dir, exist_ok=True)
        if iteration == 1:
            water_data = {}
            tally_cells = self.geometry_creation(water_data)
        else: 
            water_data = self.TH_extract_data(output_dir)
            tally_cells = self.geometry_creation(water_data)
        mesh = self.mesh_creation()
        self.tallies_creation(iteration, mesh)
        self.settings_creation(mesh)
        self.geometry_plot()
        openmc.reset_auto_ids() 

    def TH_extract_data(self, output_dir):
        """Lit le CSV thermohydraulique et indexe les propriétés par voxel `(x, y, z)`."""

        water_data = {}
        datas = pd.read_csv(output_dir, usecols=["ix", "iy", "iz", "T", "rho", "valid"])

        for _, row in datas.iterrows():
            x , y, z = row["ix"], row["iy"], row["iz"]
            water_data.setdefault(x, {}).setdefault(y, {})[z] = {col: row[col] for col in datas.columns if col not in ("x", "y", "z")}

        return water_data

    def geometry_creation(self, water_data):
        """Crée les matériaux et cellules de la géométrie, et renvoie les cellules de combustible pour les tallies."""

        results_dir = self.results_dir

        fuel_material_id = self.fuel_material_id
        helium_material_id = self.helium_material_id
        zircaloy_material_id = self.zircaloy_material_id
        AIC_material_id = self.AIC_material_id
        SS304_material_id = self.SS304_material_id
        water_material_id = self.water_material_id

        AH = self.AH 
        CP = self.CP 
        HCP = self.HCP 
        AP = self.AP 
        AG = self.AG 
        FP = self.FP
        ICF = self.ICF 
        OCF = self.OCF 
        AR = self.AR 
        ICC = self.ICC
        OCC = self.OCC 
        IGT = self.IGT 
        OGT = self.OGT
        IIT = self.IIT
        IOT = self.OIT
        NN = self.NN 
        NH = self.AH/self._NN #Height of a node

        cells = []
        tally_cells = []
        control_rod_list = self.control_rod_list
        instrument_tube_list = self.instrument_tube_list

        mats = openmc.Materials()

        for z in range(1, NN+1):
            for y in range(1, 35):
                for x in range(1, 35):
                    ID = water_material_id * 1000000 + z*10000 + y*100 + x
                    water = openmc.Material(material_id=ID, name="water")
                    if self.iteration == 1:
                        water.set_density("kg/m3", 730)
                    else:
                        water.set_density("kg/m3", water_data[x][y][z]["rho"])
                    water.add_nuclide("H1", 4.6360E-02)
                    water.add_nuclide("O16", 2.3180E-02)
                    if self.iteration == 1:
                        water.temperature = 600
                    else: 
                        water.temperature = water_data[x][y][z]["T"]
                    water.add_s_alpha_beta("c_H_in_H2O")
                    mats.append(water)
                    water_surface = openmc.model.RectangularParallelepiped(HCP*(x-1)+AG, HCP*(x)+AG, HCP*(y-1)+AG, HCP*(y)+AG, NH*(z-1), NH*(z))
                    water_cell = openmc.Cell(cell_id=ID, fill=water, region=-water_surface)
                    cells.append(water_cell)

        fuel = openmc.Material(material_id=fuel_material_id, name="fuel")
        fuel.set_density("sum")
        fuel.add_nuclide("O16", 4.5379E-02)
        fuel.add_nuclide("U234", 5.4434E-06)
        fuel.add_nuclide("U235", 6.4320E-04)
        fuel.add_nuclide("U236", 2.9462E-06)
        fuel.add_nuclide("U238", 2.2038E-02)
        fuel.temperature = 900.0
        fuel.add_s_alpha_beta("c_U_in_UO2")
        mats.append(fuel)
        

        helium = openmc.Material(material_id=helium_material_id, name="helium")
        helium.add_nuclide("He3", 4.8089E-10)
        helium.add_nuclide("He4", 2.4044E-04)
        helium.temperature = 600.0
        mats.append(helium)

        zircaloy = openmc.Material(material_id=zircaloy_material_id, name="zircaloy")
        zircaloy.set_density("sum")
        zircaloy.add_nuclide("Cr50", 3.2818E-06)
        zircaloy.add_nuclide("Cr52", 6.3287E-05)
        zircaloy.add_nuclide("Cr53", 7.1762E-06)
        zircaloy.add_nuclide("Cr54", 1.7863E-06)
        zircaloy.add_nuclide("Fe54", 8.6321E-06)
        zircaloy.add_nuclide("Fe56", 1.3551E-04)
        zircaloy.add_nuclide("Fe57", 3.1294E-06)
        zircaloy.add_nuclide("Fe58", 4.1647E-07)
        zircaloy.add_nuclide("O16", 3.0692E-04)
        zircaloy.add_nuclide("Sn112", 4.6532E-06)
        zircaloy.add_nuclide("Sn114", 3.1661E-06)
        zircaloy.add_nuclide("Sn115", 1.6310E-06)
        zircaloy.add_nuclide("Sn116", 6.9750E-05)
        zircaloy.add_nuclide("Sn117", 3.6842E-05)
        zircaloy.add_nuclide("Sn118", 1.1619E-04)
        zircaloy.add_nuclide("Sn119", 4.1207E-05)
        zircaloy.add_nuclide("Sn120", 1.5629E-04)
        zircaloy.add_nuclide("Sn122", 2.2210E-05)
        zircaloy.add_nuclide("Sn124", 2.7775E-05)
        zircaloy.add_nuclide("Zr90", 2.1733E-02)
        zircaloy.add_nuclide("Zr91", 4.7393E-03)
        zircaloy.add_nuclide("Zr92", 7.2442E-03)
        zircaloy.add_nuclide("Zr94", 7.3413E-03)
        zircaloy.add_nuclide("Zr96", 1.1827E-03)
        zircaloy.temperature = 600.0
        mats.append(zircaloy)

        zmin = openmc.ZPlane(z0=0)
        zmax = openmc.ZPlane(z0=AH)

        for y in range(1, 18):
                for x in range(1, 18):
                        helium_id = helium_material_id * 1000000 + y*100 + x
                        zircaloy_id = zircaloy_material_id * 1000000 + y*100 + x
                        fuel_help_surface = openmc.ZCylinder(x0=AG+(CP/2)+CP*(x-1), y0=AG+(CP/2)+CP*(y-1), r=0.4107)
                        helium_surface = openmc.ZCylinder(x0=AG+(CP/2)+CP*(x-1), y0=AG+(CP/2)+CP*(y-1), r=0.4186)
                        zircaloy_surface = openmc.ZCylinder(x0=AG+(CP/2)+CP*(x-1), y0=AG+(CP/2)+CP*(y-1), r=0.4757)
                        helium_cell = openmc.Cell(cell_id=helium_id, fill=helium, region= +zmin & -zmax & +fuel_help_surface & -helium_surface)
                        zircaloy_cell = openmc.Cell(cell_id=zircaloy_id, fill=zircaloy, region= +zmin & -zmax & +helium_surface & -zircaloy_surface)
                        cells.append(helium_cell)
                        cells.append(zircaloy_cell)
                        for z in range(1, NN+1):
                            fuel_id = fuel_material_id * 1000000 + z * 10000 + y * 100 + x
                            fuel_surface = openmc.ZCylinder(x0=AG+(CP/2)+CP*(x-1), y0=AG+(CP/2)+CP*(y-1), r=0.4107)
                            zlow = openmc.ZPlane(z0 = NH*(z-1))
                            zhigh = openmc.ZPlane(z0 = NH*(z))
                            fuel_cell = openmc.Cell(cell_id=fuel_id, fill=fuel, region= +zlow & -zhigh & -fuel_surface)
                            cells.append(fuel_cell)
                            tally_cells.append(fuel_cell)

        assembly_univ = openmc.Universe(name="assembly", cells=cells)

        topboundary = openmc.ZPlane(z0=AH, boundary_type="vacuum")
        bottomboundary = openmc.ZPlane(z0=0, boundary_type="vacuum")
        northboundary = openmc.YPlane(y0=AG+CP*17, boundary_type="reflective") 
        southboundary = openmc.YPlane(y0=AG, boundary_type="reflective") 
        eastboundary = openmc.XPlane(x0=AG+CP*17, boundary_type="reflective")
        westboundary = openmc.XPlane(x0=AG, boundary_type="reflective")

        boundary = (+southboundary & -northboundary & +westboundary  & -eastboundary  & +bottomboundary & -topboundary) 

        root_cell = openmc.Cell(name="root", region=boundary, fill=assembly_univ)

        geom = openmc.Geometry([root_cell])
        mats.export_to_xml(results_dir)
        geom.export_to_xml(results_dir)

        return tally_cells

    def mesh_creation(self):
        """Construit le maillage régulier spatial utilisé pour l'entropie et les tallies."""

        mesh = openmc.RegularMesh()
        mesh.dimension  = [34, 34, self.NN]
        mesh.lower_left = [self.AG, self.AG, 0.0]
        mesh.upper_right= [self.AG+self.CP*17, self.AG+self.CP*17, self.AH]

        return mesh

    def tallies_creation(self, iteration, mesh):
        """Configure et exporte le tally de production de chaleur sur le maillage."""

        results_dir = self.results_dir

        mesh_filter = openmc.MeshFilter(mesh)

        tally = openmc.Tally(name=f"kappa_fission_per_cell{iteration}")
        tally.filters = [mesh_filter]
        tally.scores = ["kappa-fission"]
        openmc.Tallies([tally]).export_to_xml(results_dir)

    def settings_creation(self, mesh):
        """Configure les paramètres de simulation, la source et les lots, puis exporte settings.xml."""
        settings = openmc.Settings()

        settings.temperature = {
            "method": "interpolation",
            "range": (250.0, 2500.0),
            "tolerance": 50.0,
        }

        settings.entropy_mesh = mesh

        src = openmc.IndependentSource()
        src.space = openmc.stats.Box(
            (self.AG, self.AG, 0.0),
            (
                self.AG + self.CP * 17,
                self.AG + self.CP * 17,
                self.AH,
            ),
            only_fissionable=True,
        )
        src.angle = openmc.stats.Isotropic()

        settings.source = src

        settings.batches = self.batches
        settings.inactive = self.inactive
        settings.particles = self.particles
        settings.seed = 1000000007

        self.settings = settings
        settings.export_to_xml(self.results_dir)

    def geometry_plot(self):
        """Génère une vue XY de la géométrie et convertit l'image PPM en PNG si disponible."""

        AP = self.AP
        results_dir = self.results_dir

        plot = openmc.Plot()
        plot.basis = "xy"                 
        plot.origin = (AP/2, AP/2, 200.0)    
        plot.width  = (AP, AP)      
        plot.pixels = (400, 400)         
        plot.color_by = "material"  

        plots = openmc.Plots([plot])
        plots.export_to_xml(path=os.path.join(results_dir, "plots.xml"))

        openmc.plot_geometry(cwd=results_dir)

        ppm_file = os.path.join(results_dir, "plot_1.ppm")
        png_file = os.path.join(results_dir, "plot_1.png")

        if os.path.exists(ppm_file):
            img = Image.open(ppm_file)
            img.save(png_file)
            print(f"Image convertie : {png_file}")
        else:
            print("Aucun fichier PPM trouvé")

if __name__ == "__main__":
    try:
        OpenMCInput().main()
    except Exception as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        sys.exit(1)