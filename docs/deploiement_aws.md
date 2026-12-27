# Déployer Atlas AI sur AWS EC2 (démonstration)

Cible : `c7i-flex.large` (2 vCPU, 4 Go), repli `m7i-flex.large` (2 vCPU, 8 Go), Ubuntu 24.04 LTS (x86_64), disque gp3 de 30 Go, image Docker construite sur
la machine. Ce guide n'a pas encore été exécuté sur AWS : seuls le build et le conteneur ont été
testés, en local.

## 0. Vérifier le compte

- En **Free plan**, le compte ne facture rien mais se ferme quand les crédits sont épuisés ou
  après 6 mois ([plans](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html)).
- `c7i-flex.large` et `m7i-flex.large` figurent dans la
  [liste des types éligibles](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html) :
  ils consomment les crédits, ils ne sont pas gratuits sans eux.

Coût indicatif en marche continue (730 h ; tarifs relevés sur des comparateurs, à vérifier dans
la console) :

| Poste | Virginie (us-east-1) | Paris (eu-west-3) |
|---|---|---|
| `c7i-flex.large` | 0,0848 $/h | 0,1008 $/h |
| `m7i-flex.large` (repli) | 0,0958 $/h | 0,1117 $/h |
| [IPv4 publique](https://aws.amazon.com/vpc/pricing/) | 0,005 $/h | 0,005 $/h |
| Disque 30 Go (aussi facturé à l'arrêt) | environ 2,40 $/mois | non vérifié |
| Total sur un mois, `c7i-flex.large` | environ 68 $ | environ 80 $ |
| Total sur un mois, `m7i-flex.large` | environ 76 $ | environ 88 $ |

Avec 100 $ de crédits, environ cinq à six semaines en continu : **arrêter l'instance hors des
démonstrations**.

## 1. Alerte de budget (avant toute ressource)

Console **Billing and Cost Management > Budgets > Create budget > Customize**.

1. Type *Cost budget*, mensuel, montant fixe de 10 $.
2. Dans les types de frais inclus, **décocher les crédits** : sinon la dépense nette reste à 0 et
   aucune alerte ne part.
3. Alertes par e-mail à 50 % et 100 % du réel, et à 100 % du prévisionnel.

Une alerte prévient avec plusieurs heures de retard et **ne bloque rien**.

## 2. Groupe de sécurité

Relever votre IP publique : `curl https://checkip.amazonaws.com`.

**EC2 > Security Groups > Create**, nom `atlas-sg`, règles entrantes :

| Port | Source | Usage |
|---|---|---|
| 22 (SSH) | **votre IP** `/32` | administration |
| 80 | `0.0.0.0/0` | certificat et redirection vers HTTPS (voie A) |
| 443 | `0.0.0.0/0`, ou votre IP `/32` | application en HTTPS (voie A) |

**Jamais de règle pour le port 7860.** En voie B (tunnel SSH), ne garder que la règle 22.

## 3. Instance

**EC2 > Launch instance** :

- Ubuntu Server 24.04 LTS, architecture 64-bit (x86) ; type `c7i-flex.large` (s'il est
  indisponible ou refusé : `m7i-flex.large`).
- Nouvelle paire de clés `atlas-key` (fichier `.pem` à garder hors du dépôt).
- Groupe de sécurité `atlas-sg` ; IP publique activée.
- Stockage : 30 Go gp3, *Delete on termination* activé.
- Aucun rôle IAM ; métadonnées en **IMDSv2 obligatoire**.

## 4. Docker

```powershell
ssh -i atlas-key.pem ubuntu@<IP>
```

Sur la VM, suivre la [procédure officielle apt](https://docs.docker.com/engine/install/ubuntu/) :

```bash
sudo apt update && sudo apt install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "$VERSION_CODENAME")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin
```

## 5. Code et image

Depuis le PC, à la racine du projet. L'archive suit `.gitignore` : ni `.env` ni base.

```powershell
git ls-files -co --exclude-standard | Set-Content -Encoding ascii $env:TEMP\atlas-files.txt
tar -czf $env:TEMP\atlas.tgz -T $env:TEMP\atlas-files.txt
scp -i atlas-key.pem $env:TEMP\atlas.tgz ubuntu@<IP>:
```

Sur la VM :

```bash
mkdir -p ~/atlas && tar -xzf ~/atlas.tgz -C ~/atlas
sudo docker build -t atlas-ai ~/atlas
```

## 6. Clé Groq et mots de passe de démo

Le fichier reste sur la VM, **hors du dossier du code** : il n'entre ni dans l'image ni dans Git.

```bash
install -m 600 /dev/null ~/atlas.env
nano ~/atlas.env
```

Sans guillemets ni espaces autour du `=` :

```
GROQ_API_KEY=
GROQ_MODEL=openai/gpt-oss-20b
DEMO_PASSWORD_CLIENT1=
DEMO_PASSWORD_CLIENT2=
DEMO_PASSWORD_CLIENT3=
DEMO_PASSWORD_CONSEILLER1=
DEMO_PASSWORD_CONFORMITE1=
```

Un mot de passe différent par compte (`openssl rand -base64 15`), à conserver dans un
gestionnaire. **Un secret vide garde le mot de passe publié dans le README.** Contrôle, qui ne
doit rien afficher :

```bash
for v in GROQ_API_KEY GROQ_MODEL DEMO_PASSWORD_{CLIENT1,CLIENT2,CLIENT3,CONSEILLER1,CONFORMITE1}; do
  grep -q "^$v=." ~/atlas.env || echo "manquant : $v"
done
```

Les administrateurs de la VM peuvent lire ces valeurs (`docker inspect`). Utiliser une clé Groq
dédiée à la démo.

## 7. Accès HTTPS

### Voie A : adresse publique (il faut un nom de domaine)

Un certificat public demande un nom : le vôtre, ou un sous-domaine gratuit (par exemple DuckDNS).
Créer un enregistrement A vers l'IP de la VM, attendre qu'il réponde, puis :

```bash
DOMAIN=atlas.exemple.org
sudo docker network create atlas
sudo docker run -d --name atlas --network atlas --restart unless-stopped \
  --env-file ~/atlas.env atlas-ai
sudo docker run -d --name caddy --network atlas --restart unless-stopped \
  -p 80:80 -p 443:443 -v caddy_data:/data \
  caddy:2 caddy reverse-proxy --from $DOMAIN --to atlas:7860
sudo docker logs -f caddy   # attendre l'obtention du certificat
```

L'application ne publie aucun port : seul [Caddy](https://caddyserver.com/docs/automatic-https)
est exposé.

### Voie B : tunnel SSH (sans domaine, rien d'exposé)

```bash
sudo docker run -d --name atlas --restart unless-stopped \
  -p 127.0.0.1:7860:7860 --env-file ~/atlas.env atlas-ai
```

Sur le PC : `ssh -i atlas-key.pem -L 7860:localhost:7860 ubuntu@<IP>`, puis
<http://localhost:7860>. Le trafic est chiffré par SSH. Convient à une démo depuis votre poste.

## 8. Vérifications

- `curl.exe --max-time 10 http://<IP>:7860` depuis le PC : **doit échouer**.
- Voie A : `https://<domaine>` s'ouvre sans avertissement.
- `Demo-Client1!` est **refusé**, le nouveau mot de passe accepté.
- Une question au chat obtient une réponse (consomme du quota Groq).

Après modification de `atlas.env`, recréer le conteneur (`sudo docker rm -f atlas`, puis
`docker run`) : un simple redémarrage ne relit pas le fichier.

## 9. Arrêter, puis supprimer

**Pause** : *Instance state > Stop*. Le disque reste facturé. Au redémarrage l'IP change :
mettre à jour l'enregistrement DNS. Si votre IP change, mettre à jour la règle SSH. La base de
démonstration est recréée.

**Suppression définitive**, dans la même région :

1. *Instance state > Terminate*.
2. Vérifier que **Volumes**, **Snapshots** et **Elastic IPs** sont vides.
3. Supprimer `atlas-sg` et `atlas-key`, l'enregistrement DNS.
4. Révoquer la clé Groq de démo.
5. Quelques jours après, contrôler la facture, puis supprimer le budget si le compte est inutilisé.
