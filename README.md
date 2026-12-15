# Plateforme de couplage OpenMC / OpenFOAM

Cette plateforme exécute un couplage multiphysique entre **OpenMC** (neutronique) et **OpenFOAM** (thermohydraulique), avec une boucle de type Gauss-Seidel. Le scénario `Statique` fourni sert d’exemple ; d’autres scénarios peuvent être ajoutés dans `Scenarios/`.

## Prérequis

- Linux avec Python 3.10 ou plus récent (le projet a été développé et utilisé avec Python 3.12).
- OpenMC, comprenant son exécutable `openmc` et son API Python.
- OpenFOAM, comprenant les commandes utilisées par le projet : `decomposePar`, `mpirun`, `buoyantSimpleFoam`, `reconstructPar`, `postProcess` et `foamToVTK`.
- Les données nucléaires requises par OpenMC, référencées via la configuration habituelle d’OpenMC, notamment `OPENMC_CROSS_SECTIONS`.
- Une configuration MPI compatible avec OpenFOAM.

OpenMC et OpenFOAM ne sont pas installés par `requirements.txt` : ce sont des logiciels scientifiques avec des dépendances système. Pour OpenMC, l’installation via `conda-forge` est généralement la voie la plus simple. Consultez les documentations officielles d’[OpenMC](https://docs.openmc.org/en/stable/usersguide/install.html) et d’[OpenFOAM](https://www.openfoam.com/documentation/).

## Installation des dépendances Python

Depuis la racine du dépôt, créez et activez un environnement virtuel, puis installez les paquets Python :

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

L’API Python d’OpenMC doit être disponible dans le même environnement Python. Si vous avez installé OpenMC avec Conda, activez cet environnement avant de lancer la plateforme et installez-y aussi les dépendances Python nécessaires, ou rendez l’API OpenMC accessible depuis l’interpréteur utilisé.

Avant de lancer le calcul, assurez-vous que les commandes OpenMC, OpenFOAM et MPI sont accessibles dans le `PATH`. Pour OpenFOAM, sourcez le script d’environnement fourni par votre installation (le chemin dépend de votre version et de votre installation), par exemple :

```bash
source /opt/openfoam*/etc/bashrc
```

Vérifiez que `OPENMC_CROSS_SECTIONS` pointe vers le fichier XML des sections efficaces utilisé sur votre machine.

## Lancer un calcul

Les commandes se lancent depuis la racine du dépôt, car les chemins vers `Scenarios/` et `Results/` sont construits relativement au répertoire courant.

```bash
python LaunchScript.py <nom_du_cas> <nom_du_scenario>
```

Par exemple :

```bash
python LaunchScript.py Essai Statique
```

Pour reprendre le calcul d’un cas existant :

```bash
python LaunchScript.py Essai Statique --restart
```

Sans `--restart`, le programme refuse de démarrer si le dossier `Results/<nom_du_cas>/` existe déjà. Choisissez un nouveau nom de cas pour une nouvelle simulation.

Le script écrit les logs dans `log.txt` et les résultats dans `Results/<nom_du_cas>/`.

## Configuration d’un scénario

Chaque scénario se trouve dans un sous-dossier de `Scenarios/` et doit fournir un `config.json`. Pour le scénario `Statique`, le fichier est `Scenarios/Statique/config.json`.

La configuration actuelle comprend notamment :

- `coupling` : méthode de couplage (`GaussSeidel` actuellement) ;
- `coupling_dependant.starting_iteration` et `total_iteration` : plage d’itérations ;
- `neutronics` et `thermohydraulics` : solveurs à utiliser (`openmc` et `openfoam` dans l’exemple) ;
- `processors` : nombre de threads OpenMC ; le lancement OpenFOAM emploie actuellement la moitié de cette valeur ;
- `openmc.particles`, `openmc.batches` et `openmc.inactive` : paramètres transmis au générateur du scénario OpenMC ;
- `power` : puissance totale utilisée pour normaliser le tally ;
- `convergence` : seuil et marge du critère keff.

**Attention à OpenFOAM :** le template fourni dans `Scenarios/Statique/openfoam/Statique_openfoam/system/decomposeParDict` fixe `numberOfSubdomains` à 16. La configuration d’exemple indique `processors: 32`, ce qui fait lancer OpenMC avec 32 threads et OpenFOAM avec 16 processus. Si vous modifiez ces réglages, vérifiez leur cohérence avec le template et les ressources disponibles.

Les scénarios personnalisés doivent respecter les interfaces attendues par la plateforme. Pour OpenMC, le script `Scenarios/<scenario>/openmc/<scenario>_openmc.py` doit fournir une classe `OpenMCInput` avec une méthode `main()` qui génère les fichiers d’entrée attendus. Le cas `Statique` est l’exemple concret de cette interface.

## Arborescence principale

```text
Coupling/          Orchestration et solveur Gauss-Seidel
Neutronics/        Génération et lecture des entrées/sorties OpenMC
Thermohydraulics/  Génération et lecture des entrées/sorties OpenFOAM
Scenarios/         Configurations et modèles propres à chaque scénario
Utils/             Outils communs, dont le suivi des ressources
Results/           Résultats générés (non suivis par Git)
LaunchScript.py    Point d’entrée en ligne de commande
```

Les fichiers générés dans `Results/` sont ignorés par Git. Les fichiers de configuration et modèles propres à un scénario résident dans `Scenarios/`.

## État et limites connues

La plateforme est en développement. Les paramètres OpenFOAM ne sont pas tous pilotés par le `config.json`, et le nombre de sous-domaines est encore inscrit dans le template `decomposeParDict`. Les critères de convergence et le mécanisme de reprise doivent être validés avec les versions des solveurs et les scénarios utilisés avant toute utilisation de production.
