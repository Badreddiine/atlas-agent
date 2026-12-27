# Prompts versionnés

Versions actives, déclarées dans `llm/client.py` (`PROMPT_VERSIONS`) :

| Prompt | Version active |
|---|---|
| `outils` | v2 |
| `reponse` | v1 |
| `classification` | v1 |

Une version publiée n'est pas modifiée : on en crée une nouvelle.

- `outils` v2 : une référence écrite par l'utilisateur est toujours transmise à l'outil, qui décide
  seul. Avec la v1, le modèle n'appelait pas l'outil pour le compte d'un autre client : aucun refus
  n'était enregistré dans l'audit. **La v2 seule n'a pas suffi** avec `gpt-oss-20b` pour les
  comptes : le code (`agent/loop.py`) appelle donc l'outil de solde quand le modèle l'omet.
