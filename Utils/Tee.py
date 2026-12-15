import sys
import traceback

class Tee:
    """Duplique les écritures de sortie standard vers un fichier et le terminal."""
    def __init__(self, filename):
        """Prépare une duplication de la sortie standard vers un fichier.

        Args:
            filename: Chemin du fichier de sortie, ouvert en écriture.

        Effets de bord : crée ou tronque le fichier et mémorise stdout/stderr.
        """
        self.file = open(filename, 'w')
        self.stdout = sys.stdout
        self.stderr = sys.stderr

    def __enter__(self):
        """Redirige stdout et stderr vers cette instance.

        Returns:
            Cette instance, utilisable comme flux de sortie.

        Effets de bord : remplace temporairement les flux standards du processus.
        """
        sys.stdout = self
        sys.stderr = self
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Restaure les flux standards et ferme le fichier de sortie.

        Args:
            exc_type: Type de l'exception éventuelle.
            exc_val: Instance de l'exception éventuelle.
            exc_tb: Trace de l'exception éventuelle.

        Returns:
            Toujours ``False`` afin de propager toute exception.

        Effets de bord : écrit la trace éventuelle, restaure stdout/stderr et
        ferme le fichier.
        """
        if exc_type is not None:
            traceback.print_exception(exc_type, exc_val, exc_tb, file=self)
        sys.stdout = self.stdout
        sys.stderr = self.stderr
        self.file.close()
        return False  # re-lève l'exception normalement

    def write(self, message):
        """Écrit un message dans le fichier et dans la sortie standard.

        Args:
            message: Texte à envoyer aux deux flux.

        Returns:
            Aucun; le résultat des écritures sous-jacentes est ignoré.

        Effets de bord : écrit dans le fichier et stdout, puis vide le fichier.
        """
        self.file.write(message)
        self.stdout.write(message)
        self.file.flush()

    def flush(self):
        """Vide les tampons du fichier et de la sortie standard.

        Effets de bord : appelle ``flush`` sur les deux flux.
        """
        self.file.flush()
        self.stdout.flush()
