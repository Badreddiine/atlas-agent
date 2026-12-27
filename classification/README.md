# Jeu de données : 300 demandes, 6 classes (à relire)

`dataset.csv` : séparateur `;`, colonnes `text`, `label`, `group`.
Deux lignes de même `group` sont des paraphrases : elles resteront dans le même lot
(entraînement, validation ou test).

## Règles d'étiquetage, dans l'ordre de priorité

1. **FRAUDE** : opération non reconnue, identifiants volés, hameçonnage, usage frauduleux.
2. **FRAIS** : prix, commission, cotisation, frais prélevés ou contestés (y compris d'une carte ou d'un crédit).
3. **CARTE** : perte, vol, blocage, remplacement, plafonds, fonctionnement (sans opération inconnue).
4. **CREDIT** : prêt, simulation, taux, mensualités, remboursement.
5. **COMPTE** : solde, ouverture, clôture, relevés, RIB, épargne, opérations ordinaires.
6. **AUTRE** : salutations, agences, horaires, hors sujet, questions sur l'assistant.

Exemples rédigés par un assistant IA : corrigez librement le texte ou l'étiquette.
