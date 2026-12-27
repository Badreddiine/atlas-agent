"""Scores du meilleur passage, pour justifier le seuil. Lancer : python -m rag.calibrate"""
from rag.search import THRESHOLD, search

REGLAGE = {
 "DANS LE SUJET": ["Quels sont les frais de la carte Gold ?", "J'ai perdu ma carte, que faire ?",
   "Quel est le délai de réponse à une réclamation ?", "Quels documents faut-il pour un crédit à la consommation ?",
   "Combien coûte la tenue du compte courant par mois ?"],
 "HORS SUJET": ["Quelle est la recette du couscous ?", "Qui a gagné la coupe du monde de football ?",
   "Comment installer Python sur Windows ?", "Quel temps fera-t-il demain à Casablanca ?",
   "Écris-moi un poème sur la mer."],
}
CONTROLE = {
 "RÉPONDABLES (non utilisées pour le réglage)": [
  ("client","Quel est le plafond de retrait de la carte Classic ?"),("client","frais retrait étranger"),
  ("client","Quel est le taux du compte épargne ?"),("client","On m'a débité sans que je comprenne pourquoi"),
  ("client","Puis-je réactiver une carte bloquée ?"),("client","Combien coûte une attestation ?"),
  ("client","Je voudrais emprunter pour acheter un appartement"),("client","Que couvre l'assurance en voyage ?"),
  ("conseiller","Quelle remise puis-je accorder sur un taux de crédit ?"),
  ("conformite","Combien de temps garde-t-on le journal d'audit ?")],
 "HORS SUJET (non utilisées)": [
  ("client","Comment réparer un vélo ?"),("client","Donne-moi le programme télé de ce soir"),
  ("client","Quelle est la capitale du Japon ?"),("client","Bonjour, comment vas-tu ?")],
 "BANCAIRES MAIS ABSENTES DES DOCUMENTS": [
  ("client","Quel est le cours du bitcoin aujourd'hui ?"),("client","Proposez-vous des actions en bourse ?"),
  ("client","Comment ouvrir un compte en Suisse ?"),("client","Quel est le taux d'un crédit auto à la banque Al Maghrib ?")],
}


def main():
    print(f"Seuil : {THRESHOLD}")
    groups = {name: [("client", q) for q in qs] for name, qs in REGLAGE.items()} | CONTROLE
    for name, questions in groups.items():
        print(name)
        for role, question in questions:
            best = search(question, role, threshold=-1)[0]
            verdict = "accepté" if best["score"] >= THRESHOLD else "refusé"
            print(f"  {best['score']:.3f} {verdict:7}  {question}")


if __name__ == "__main__":
    main()
