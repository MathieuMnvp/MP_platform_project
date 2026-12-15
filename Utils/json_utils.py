import json

def json_reader(file):
    """Charge et renvoie le contenu d'un fichier JSON.

    Args:
        file: Chemin du fichier JSON à lire.

    Returns:
        La valeur Python décodée depuis le document JSON.

    Effets de bord : ouvre puis ferme le fichier en mode lecture.
    """
    with open(file, "r") as f:
        data = json.load(f)
    return data
    
