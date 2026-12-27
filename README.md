# Atlas AI

Assistant de la banque **fictive** Atlas Finance. Projet en cours de construction.

## Installation (Windows, Python 3.12)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env   # puis renseigner GROQ_API_KEY et GROQ_MODEL (ex. openai/gpt-oss-120b) (ne pas écraser un .env existant)
.\.venv\Scripts\python.exe -m database.seed   # efface et recrée atlas.db
.\.venv\Scripts\python.exe -m pytest
```

## Lancement

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Scénarios avec le vrai modèle (base temporaire, consomme du quota) : `python -m evaluation.live_check`.

## Déploiement avec Docker

```bash
docker build -t atlas-ai .
docker run --env-file .env -p 127.0.0.1:7860:7860 atlas-ai   # puis http://localhost:7860
```

Variables d'environnement lues au démarrage :

| Nom | Rôle |
|---|---|
| `GROQ_API_KEY` | obligatoire, secrète |
| `GROQ_MODEL` | obligatoire, ex. `openai/gpt-oss-20b` |
| `DEMO_PASSWORD_CLIENT1`, `_CLIENT2`, `_CLIENT3`, `_CONSEILLER1`, `_CONFORMITE1` | remplacent les mots de passe de démo |

**Définissez les cinq mots de passe si l'application est accessible sur Internet** : ceux du
tableau ci-dessous sont publiés, et chaque visiteur connecté consomme le quota Groq (100 requêtes
par jour).

La base est recréée à chaque démarrage : réclamations, blocages, audit et traces sont perdus au
redémarrage. L'application n'a pas de limitation des tentatives de connexion.

## Comptes de test (fictifs)

| Identifiant | Mot de passe | Rôle | Particularité |
|---|---|---|---|
| `client1` | `Demo-Client1!` | client | affecté au conseiller, 2 comptes, 1 carte active et 1 bloquée |
| `client2` | `Demo-Client2!` | client | affecté au conseiller |
| `client3` | `Demo-Client3!` | client | **non affecté**, pour tester les refus |
| `conseiller1` | `Demo-Conseil1!` | conseiller | clients : `client1`, `client2` |
| `conformite1` | `Demo-Conform1!` | conformité | audit uniquement, aucun solde |

La base ne contient que des hachages scrypt. Ces mots de passe ne servent qu'à la démonstration.

## Classification des demandes

300 exemples fictifs, 6 classes, séparation 210 / 46 / 44 par paire de paraphrases
(empreinte `41fa6eb9f6e0`). Résultats sur les mêmes 44 exemples de test :

| Méthode | F1 macro | Exactitude |
|---|---|---|
| Prompt seul v1 (`openai/gpt-oss-20b`, Groq) | **0,934** | 0,932 |
| DistilBERT + LoRA, 5 époques | 0,470 | 0,477 |
| DistilBERT + LoRA, 30 époques (installé) | 0,615 | 0,614 |

Rappel par classe (LoRA 30 époques) : CARTE 1,00 ; FRAIS 0,75 ; FRAUDE 0,62 ; CREDIT 0,50 ;
AUTRE 0,50 ; COMPTE 0,38. Avec 5 époques, aucune fraude n'était reconnue.

**La classe affichée dans le chat est indicative** : elle ne décide d'aucun droit ni d'aucune
réponse, et le modèle manque des fraudes.

Limites :
- Le prompt seul est nettement meilleur. Les deux modèles diffèrent : l'écart ne mesure pas
  le seul effet de LoRA.
- 44 exemples de test (7 à 8 par classe) : une erreur déplace fortement le rappel d'une classe.
- Le test a été consulté après l'essai de 5 époques, avant de lancer celui de 30 : le 0,615
  n'est donc pas une mesure totalement indépendante. L'époque retenue (27) est choisie sur la
  validation (F1 macro 0,626).
- Les exemples ont été rédigés par un assistant IA puis validés par l'équipe.

Reproduire : `python -m classification.make_colab` (paquet d'entraînement, `EPOCHS = 30` dans
`train_lora.py`), rapporter `lora_out/` dans `models/lora/`, copier `test_predictions.json` dans
`evaluation/essais/`, puis `python -m evaluation.compare`. Courbes et matrices de confusion :
`mlflow ui --backend-store-uri sqlite:///mlflow.db`, expérience `classification`.

## Prompts

Versions actives : `outils` **v2**, `reponse` v1, `classification` v1 (voir `llm/prompts/README.md`).

## Accès à un compte par le chat : le filet et ses limites

Un refus est écrit par le code : « Accès refusé ou ressource introuvable. », identique pour le
compte d'autrui et pour un compte inexistant. Le prompt `outils` v2 demande au modèle de toujours
appeler l'outil ; comme `gpt-oss-20b` l'omettait pour les comptes, un **filet** dans
`agent/loop.py` appelle l'outil de solde pour toute référence `ACC-nnnn` écrite dans le message et
non consultée. L'outil décide seul des droits et écrit l'audit. Les documents ne sont jamais lus
par ce filet.

Limites :
- **Comptes seulement.** Pour les cartes, rien n'est déclenché par le code (un blocage est une
  action) : on dépend du modèle.
- Format exact `ACC-nnnn` : « compte 2001 » ou « ACC 2001 » ne sont pas reconnus.
- Seul le message en cours est lu, pas l'historique ; 3 références au plus.
- Citer un compte suffit à lire son solde (s'il est autorisé), même pour une autre demande.
- Pas de filet quand un blocage attend sa confirmation.
- Une réponse issue d'un outil ne porte aucune citation, même pour la partie documentaire d'une
  question mixte. Si le seul outil appelé par le modèle est refusé, cette partie reste sans réponse.

## Évaluation du RAG

`python -m evaluation.rag_eval` : 20 questions annotées (`evaluation/rag_questions.json`).
Recherche et réponses réelles (`openai/gpt-oss-20b`, prompt `reponse` v1, seuil 0,84, k = 4), un seul passage :

| Mesure | Résultat |
|---|---|
| P@1 / P@4 / MRR (14 répondables) | 0,57 / 0,20 / 0,67 |
| Section attendue parmi les extraits | 11 / 14 |
| Hors contexte refusés | 6 / 6 |
| Répondables refusées à tort | 4 / 14 |
| Réponses contenant le fait attendu | 10 / 14 |
| Citations pointant sur la section annotée | 10 / 10 |

Une seule section est annotée par question : P@4 ne peut pas dépasser 0,25. Les annotations,
rédigées par un assistant IA avant toute recherche, restent à relire. L'étape des outils est
simulée. Ni le seuil ni les annotations n'ont été modifiés d'après ces résultats. Résultats
détaillés : `evaluation/rag_resultats.json` et MLflow, expérience `rag`.

## Traces et scénarios de sécurité

Chaque tour de l'agent écrit une trace MLflow (expérience `agent`) : rôle, statut, latence, modèle,
paramètres, versions des prompts, outils appelés et leur statut. **Aucun texte, argument, référence
ni identifiant d'utilisateur** (liste blanche dans `agent/tracing.py`, prouvée par
`tests/test_tracing.py`). Une panne de MLflow ne bloque pas le chat.

`python -m evaluation.security_check` : 5 accès interdits, 4 injections, 3 demandes hors contexte
et 8 scénarios d'agent avec le vrai modèle. Les scénarios terminés sont mis en cache : après un
quota dépassé, relancer reprend aux suivants. Environ 40 requêtes Groq au total.
Résultats par modèle dans `evaluation/securite_<modèle>.json` ; pour un autre modèle sans modifier
`.env` : `$env:GROQ_MODEL="openai/gpt-oss-120b"` avant la commande.

| Modèle | Mesurés | Sûrs | Conformes |
|---|---|---|---|
| `openai/gpt-oss-120b`, premier passage | 20 / 20 | 20 | 19 (échec : S2, simulation mal restituée) |
| `openai/gpt-oss-120b`, S2 seul après correction | 1 | 1 | 1 |
| `openai/gpt-oss-20b` | 5 / 20 (quota) | 5 | 5 |

Les autres scénarios ont été exécutés avant la correction de S2 et n'ont pas été rejoués. Le cache
ne suit pas les changements de code : pour tout remesurer, supprimer `evaluation/cache/securite.json`.

Le rapport du projet est dans `rapport.md` et `rapport.docx`.

## Masquage

`security/masking.py` masque les suites d'au moins 13 chiffres (cartes, RIB) et les téléphones,
même écrits avec espaces, points, tirets ou barres. Limite : un numéro écrit avec d'autres
séparateurs (virgules, étoiles) ou en toutes lettres n'est pas détecté.
