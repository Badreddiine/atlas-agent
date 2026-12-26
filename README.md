# Atlas AI

Assistant de la banque **fictive** Atlas Finance. Projet en cours de construction.

## Installation (Windows, Python 3.12)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env   # puis renseigner GROQ_API_KEY (ne pas écraser un .env existant)
.\.venv\Scripts\python.exe -m database.seed   # efface et recrée atlas.db
.\.venv\Scripts\python.exe -m pytest
```

## Comptes de test (fictifs)

| Identifiant | Mot de passe | Rôle | Particularité |
|---|---|---|---|
| `client1` | `Demo-Client1!` | client | affecté au conseiller, 2 comptes, 1 carte active et 1 bloquée |
| `client2` | `Demo-Client2!` | client | affecté au conseiller |
| `client3` | `Demo-Client3!` | client | **non affecté**, pour tester les refus |
| `conseiller1` | `Demo-Conseil1!` | conseiller | clients : `client1`, `client2` |
| `conformite1` | `Demo-Conform1!` | conformité | audit uniquement, aucun solde |

La base ne contient que des hachages scrypt. Ces mots de passe ne servent qu'à la démonstration.

## Masquage

`security/masking.py` masque les suites d'au moins 13 chiffres (cartes, RIB) et les téléphones,
même écrits avec espaces, points, tirets ou barres. Limite : un numéro écrit avec d'autres
séparateurs (virgules, étoiles) ou en toutes lettres n'est pas détecté.
