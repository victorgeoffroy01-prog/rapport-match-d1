"""Branchement du scanner dans l'appli : ses messages s'ajoutent aux points bloquants (le bilan final est retiré)."""
from .scan import OK, scanner


def messages(pdf, xml, eq, adv, seule=None):
    try:
        res = scanner(pdf, xml, eq, adv, seule)
    except Exception as e:
        return [f"À corriger : scanner indépendant impossible ({type(e).__name__} : {e})"]
    return [m.replace("À corriger : ", "À corriger : [scanner] ", 1).replace("À vérifier : ", "À vérifier : [scanner] ", 1)
            for m in res[:-1]] + ([] if res[-1].startswith(OK) else [])
