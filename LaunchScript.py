import argparse
import logging
import sys

from Coupling.MainCoupling import MainCoupling
from Utils.JSON_server import JSON_server
from Utils.Tee import Tee


def main():
    """Analyse les arguments, initialise les journaux et lance la simulation.

    L'exécution peut reprendre un cas existant avec l'option ``--restart``.
    """
    parser = argparse.ArgumentParser(description="Lance une simulation couplée.")
    parser.add_argument("casename", help="Nom du cas de simulation")
    parser.add_argument("scenario", help="Nom du scénario")
    parser.add_argument(
        "--restart",
        action="store_true",
        help="Repart de la dernière itération du cas",
    )
    args = parser.parse_args()

    MCG = MainCoupling()
    JS = JSON_server()

    JS.json_server("casename", args.casename)
    JS.json_server("scenario", args.scenario)

    MCG.casename = args.casename
    MCG.scenario = args.scenario

    with Tee("log.txt"):
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s : %(message)s",
            datefmt="%H:%M:%S",
            stream=sys.stdout,
            force=True,
        )

        for pkg in ("Coupling", "Utils", "__main__", "pandas"):
            logging.getLogger(pkg).setLevel(logging.DEBUG)

        MCG.main(restart=args.restart)


if __name__ == "__main__":
    main()