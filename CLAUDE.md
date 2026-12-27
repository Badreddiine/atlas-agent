# CLAUDE.md : Atlas AI (banque fictive Atlas Finance)

Assistant bancaire : Streamlit, RAG, 4 outils, classification LoRA, MLflow.
Délai : 2 jours. **Rester simple** : monolithe Python, pas de dépendance sans besoin immédiat.
Principe : **le modèle propose, le code décide**.

## Sources et priorité
1. L'énoncé `docs/Projets_IA_2026.pdf` (prioritaire), sujet 3 et socle commun.
2. Les décisions de ce fichier.
3. Les documents de conception et de plan (`docs/Atlas_AI_*`).

Signaler toute contradiction au lieu de trancher en silence.

## Méthode
Une étape à la fois : lancer les tests, montrer le vrai résultat, expliquer le code en quelques lignes, **attendre l'accord**.

**Ne plus faire de commit** : Git est la dernière étape du projet. Garder le dépôt existant.

## Exigences de l'énoncé à ne pas oublier
- Streamlit : connexion (identifiant + rôle, le rôle venant de la base) et réponse **en streaming**.
- Un seul module d'appel au LLM : modèle, température, **prompts versionnés**.
- MLflow : paramètres, métriques, appels d'outils, **latence**.
- Métriques de recherche (P@k, MRR) **et de réponse** (exactitude, fidélité des citations).
- Livrables : `requirements.txt`, README (installation, lancement, **comptes de test**), rapport de 8 à 12 pages (dont les prompts), diapos.
- Démo de 5 min avec un accès non autorisé et une question hors contexte.
- Bonus (+1), seulement si le socle est terminé : MCP, recherche hybride ou reranking.

## Pile
- Python **3.12** dans un venv.
- LLM : **API Groq**, clé dans `.env`. Pas de modèle local, pas de Gemini.
- Données : `sqlite3` (pas de SQLAlchemy). Validation : Pydantic.
- RAG : `multilingual-e5-small`, `faiss-cpu`.
- Classification : DistilBERT multilingue, PEFT LoRA.
- Suivi et tests : MLflow, pytest.

## Règles non négociables

### Identité et droits
- `ctx = {user_id, role, session_id}` vient de la session, **jamais du LLM**, et ne figure dans aucun schéma exposé au LLM.
- Rôles : `client`, `conseiller`, `conformite`. **Refus par défaut**.
- Les droits sont vérifiés **dans les outils**.

| Fonction | client | conseiller | conformite |
|---|---|---|---|
| `get_account_balance` | ses comptes | clients affectés | non |
| `simulate_loan` | oui | oui | oui |
| `block_card` | ses cartes | **non** | non |
| `create_complaint` | pour soi | clients affectés | non |
| Vue audit (pas un outil) | non | non | oui, masquée |
| Documents (RAG) | publics | publics + conseiller | publics + conformité |

Aucun virement. Aucun solde pour `conformite`.

### Contrats
```python
get_account_balance(ctx, account_ref)
simulate_loan(ctx, capital, taux_annuel, duree_mois)
block_card(ctx, card_ref)
create_complaint(ctx, categorie, description, client_id=None)
# retour : {"status": "ok"|"denied"|"confirm"|"error", "data": ..., "message": str}
search(query, role)   # -> [{text, source, section, score}], role pris dans ctx
classify(text)        # -> {label, model_version}
```
- Arguments validés par Pydantic, champs inattendus rejetés.
- `denied` ne révèle pas si la ressource existe.
- Boucle d'agent : 3 appels maximum, suspendue dès un `confirm`.
- Un refus est annoncé par le code (« Accès refusé ou ressource introuvable. »). Une référence de compte écrite par l'utilisateur passe toujours par l'outil, même si le modèle l'omet.
- Prompts versionnés, versions actives dans `PROMPT_VERSIONS` (`outils` v2, les autres v1).

### Blocage de carte
- Deux confirmations par **boutons de l'UI**. Le LLM n'a aucun outil de confirmation.
- Demande liée à la session, à l'acteur et à la carte, avec expiration et usage unique.
- Droits, échéance, étape et état revérifiés au second accord.
- Statut, consommation de la demande et audit dans la même transaction.
- Anti-doublon par `operation_requests` (blocage et réclamation).

### RAG
- Au moins 15 documents fictifs `.md`, chacun avec titre et périmètre.
- Filtre par rôle **avant** la recherche. Sources citées. Refus si hors contexte.
- Un texte de document ne déclenche jamais un outil.
- Soldes et statuts viennent de la base, jamais des documents.

### Données
- **SQL paramétré uniquement**.
- RIB, numéros de carte et téléphones **masqués avant** LLM, MLflow et journaux (saisie, résultats d'outils, extraits, erreurs). Un seul module de masquage.
- Mots de passe hachés avec scrypt. Montants en centimes, calculs en `Decimal`.
- Chaque exécution et chaque refus est écrit dans l'audit, cible masquée.
- Données **fictives** uniquement. Secrets dans `.env` (ignoré par git), noms seuls dans `.env.example`.

## Classification et évaluation
- 6 classes : `FRAUDE, FRAIS, CARTE, CREDIT, COMPTE, AUTRE`.
- LoRA comparée au prompt seul (Groq) sur le même jeu de test ; F1 macro pour les deux. Les modèles diffèrent : l'écart ne mesure pas le seul effet de LoRA.
- Paraphrases groupées avant la séparation train/validation/test.
- RAG : 20 questions annotées, P@k, MRR, traces MLflow.
- Le classificateur ne décide d'aucun droit ; sa classe est affichée comme **indicative**.
- Résultats mesurés (44 exemples de test, F1 macro) : prompt seul v1 (`gpt-oss-20b`) **0,934** ; LoRA 5 époques 0,470 ; LoRA 30 époques **0,615** (installé, `EPOCHS = 30`).
- Le test a été vu après l'essai à 5 époques : le dire dans le rapport. Ne plus régler LoRA sur ce test.
- Essais enregistrés dans `evaluation/essais/`. Ne pas modifier `dataset.csv`.

## Qualité
- Chaque fonctionnalité a son test `pytest`. Sans test qui passe, elle n'est pas terminée.
- Par outil : cas autorisé, cas refusé, entrée invalide.
- **Ne jamais inventer de résultats** : métriques, sorties et latences viennent d'une exécution réelle, sinon écrire « non mesuré ».
- Signaler ce qui a échoué ou a été sauté.
