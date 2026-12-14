<p align="center">
  <img src="docs/visuels/banniere.svg" width="100%" alt="SecCRM · Gestion du risque cyber pour les PME">
</p>

<p align="center">
  <a href="https://github.com/LouayHM3/SecCRM/actions/workflows/ci.yml"><img src="https://github.com/LouayHM3/SecCRM/actions/workflows/ci.yml/badge.svg?branch=main" alt="État de la CI sur main"></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776ab?logo=python&amp;logoColor=white" alt="Python 3.11 et plus">
  <img src="https://img.shields.io/badge/API-FastAPI-00897b?logo=fastapi&amp;logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/PostgreSQL-16-4169e1?logo=postgresql&amp;logoColor=white" alt="PostgreSQL 16">
  <img src="https://img.shields.io/badge/Docker-Compose-1476ce?logo=docker&amp;logoColor=white" alt="Docker Compose">
</p>

<p align="center">
  <a href="https://github.com/LouayHM3/SecCRM/raw/refs/heads/main/SecCRM-Demo.mp4"><strong>▶ Démo vidéo · 3 min 09</strong></a> &nbsp; · &nbsp;
  <a href="./SecCRM-FR.srt">Sous-titres FR</a> &nbsp; · &nbsp;
  <a href="#démarrage">Démarrage</a> &nbsp; · &nbsp;
  <a href="#architecture">Architecture</a> &nbsp; · &nbsp;
  <a href="#calcul-du-risque">Score</a> &nbsp; · &nbsp;
  <a href="#api-principale">API</a>
</p>

**SecCRM aide les équipes de sécurité à suivre les incidents de plusieurs PME.** Chaque alerte est rattachée à un client et, si possible, à un actif. Le tableau de bord montre quelle entreprise demande une intervention et pourquoi.

## Une alerte de bout en bout

Dans la [démonstration](./SecCRM-Demo.mp4), une entreprise fictive signale des connexions suspectes sur son serveur de production. L’alerte atteint **100/100**. L’analyste consulte l’adresse IP extraite, suit la recommandation puis clôture le ticket. Le risque ouvert de cette entreprise retombe à zéro et le journal conserve la trace de l’intervention.

[![Fiche d’une alerte critique sur le serveur de Tunisia Digital Services, avec son score, sa recommandation et son indicateur IP](docs/visuels/alerte.png)](./docs/visuels/alerte.png)

## Démarrage

| Pour… | Mode | Composants |
|---|---|---|
| Tester le parcours CRM | [Python local](#démarrage-local) | FastAPI et SQLite |
| Conserver les données dans PostgreSQL | [Docker Compose](#démarrage-avec-docker-compose) | API et PostgreSQL |
| Reproduire la vidéo | [Démo intégrée](#démo-intégrée) | API, PostgreSQL, Keycloak, RabbitMQ, worker, Prometheus et Grafana |

> [!IMPORTANT]
> Ce MVP est conçu pour une démonstration locale. Gardez les secrets dans `.env` et consultez les [limites de sécurité](#limites-de-sécurité-du-mvp) avant tout déploiement.

### Démarrage avec Docker Compose

Depuis la racine du dépôt, avec Docker Desktop démarré, préparez la configuration dans PowerShell.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Remplacez les valeurs d’exemple par des secrets distincts. Le mot de passe dans `DATABASE_URL` doit correspondre à `POSTGRES_PASSWORD`. Pour lancer uniquement l’API et la base, exécutez la commande suivante.

```powershell
docker compose up -d --build
```

Ouvrez [SecCRM](http://localhost:8000/) et connectez-vous avec `ADMIN_USERNAME` et `ADMIN_PASSWORD` au premier lancement. La [documentation interactive](http://localhost:8000/docs) permet de tester l’API. La commande `docker compose down` conserve le volume `postgres-data`.

### Démo intégrée

Préparez le même fichier `.env` avec un mot de passe RabbitMQ hexadécimal. Cette commande démarre les sept services directement.

```powershell
docker compose -f docker-compose.yml -f compose.integrations.yml up -d --build
```

| Interface locale | Accès |
|---|---|
| [SecCRM](http://localhost:8000/) | Compte initial ou bouton **Connexion avec Keycloak** |
| [Console Keycloak](http://localhost:8080/) | `admin` et `KC_PASSWORD` |
| [Tableau Grafana](http://localhost:3000/d/seccrm) | `admin` et `GRAFANA_PASSWORD` |

<details>
<summary><strong>Configurer le compte de démonstration, le SSO et l’arrêt des services</strong></summary>

Utilisez `localhost` pour le SSO. Keycloak importe le domaine `seccrm` au premier démarrage. Les mots de passe initiaux ne sont pas réappliqués aux volumes existants. Installez les [dépendances Python](#démarrage-local) avant d’exécuter le script de création du compte.

Sur un **nouveau** realm de démonstration, une fois Keycloak prêt, exécutez
`python scripts/local_identity.py` depuis l’environnement Python du projet.
Le script crée l’utilisateur Keycloak `demo`, génère `KC_DEMO_PASSWORD` dans
`.env` et associe son identifiant au compte administrateur SecCRM. Relancez
la commande Compose ci-dessus pour charger cette association. Ne répétez pas
cette étape si la démo existe déjà.

Pour un autre compte, créez le compte SecCRM, puis ajoutez son association
dans `OIDC_BINDINGS='{"UUID-Keycloak":"identifiant-SecCRM"}'` en préservant
les associations existantes. Recréez l’API après toute modification. Le flux
utilise le code d’autorisation avec PKCE, state et nonce. Les rôles et
organisations restent gérés dans SecCRM. Le jeton local reste valide après
déconnexion de Keycloak jusqu’à son expiration ou sa révocation dans SecCRM.
La déconnexion SecCRM ne ferme pas la session du fournisseur.

`AUTH_MODE=both` laisse disponible le mot de passe local. Pour imposer le SSO,
validez d’abord l’accès administrateur, puis utilisez `AUTH_MODE=keycloak`.
Le MFA se configure dans le realm et n’est pas imposé par la démo. Le mode
start-dev et les URL HTTP sont réservés à cette machine.

Pour arrêter les services en conservant les données, utilisez `docker compose -f docker-compose.yml -f compose.integrations.yml down`.

</details>

### Démarrage local

<details>
<summary><strong>Installer SecCRM avec Python 3.11 ou supérieur et SQLite</strong></summary>

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
$env:ADMIN_USERNAME = "admin"
$env:ADMIN_PASSWORD = [guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N")
$env:JWT_SECRET = [guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N")
python -m uvicorn seccrm.main:app --reload
```

Ouvrir http://127.0.0.1:8000. La base SQLite `seccrm.db` est créée au premier
démarrage. Le mot de passe généré est disponible dans `$env:ADMIN_PASSWORD` pour cette session. Conservez-le dans un gestionnaire de mots de passe. Un nouveau démarrage ne réinitialise pas le compte.

</details>

## Architecture

En mode intégré, l’API et le worker partagent PostgreSQL. Le navigateur utilise Keycloak pour l’authentification et SecCRM vérifie les droits de l’utilisateur dans son organisation.

```mermaid
flowchart TD
    UI["Tableau de bord"] <-->|OIDC + PKCE| KC["Keycloak"]
    UI -->|REST + JWT| API["FastAPI"]
    WH["Webhook"] --> API
    API -.->|Échange du code| KC
    API -->|Alertes et tâches| DB[("PostgreSQL")]
    DB <-->|Lecture et calcul| W["Worker Python"]
    W -->|Identifiant| Q["RabbitMQ"]
    Q -->|Livraison| W
    P["Prometheus"] -.->|Collecte| Q
    G["Grafana"] -.->|Requêtes| P
    classDef app fill:#12334a,stroke:#64e2c1,color:#f1fbff
    classDef infra fill:#182641,stroke:#78abff,color:#f1fbff
    class UI,API,W app
    class WH,DB,KC,Q,P,G infra
```

### Traitement asynchrone

L’API enregistre l’alerte et sa tâche dans la même transaction PostgreSQL.
Seul l’identifiant de l’alerte transite par RabbitMQ. Le worker publie avec
confirmation, enrichit, calcule le score et acquitte après validation en base.
Une tâche non terminée redevient publiable après cinq minutes. Un message
dupliqué sans tâche associée est ignoré. Le tableau de bord actualise les
calculs en attente. Tant que `pending` vaut vrai, le score numérique de
l’alerte est provisoire et ne doit pas être interprété comme une absence de risque.
Avant de revenir en mode synchrone, vérifiez que `alert_jobs` est vide.

### Supervision

Prometheus interroge RabbitMQ toutes les dix secondes. Grafana affiche les messages en attente, ceux en cours de traitement et les débits de publication et d’acquittement. Les tâches encore stockées uniquement dans PostgreSQL ne sont pas visibles sur ces courbes.

[![Tableau Grafana de la démonstration avec les métriques RabbitMQ](docs/visuels/grafana.png)](./docs/visuels/grafana.png)

## Calcul du risque

Le [moteur de calcul](./backend/seccrm/services/scoring.py) additionne trois contributions et plafonne le résultat à **100**. Le graphique compare les cinq niveaux de gravité pour une première alerte en sept jours sur un actif de criticité **5/5**.

![Scores pour une première alerte sur un actif de criticité maximale. Critique 100, élevée 80, moyenne 55, faible 30, information 15.](docs/visuels/score.svg)

| Facteur | Règle | Exemple |
|---|---|---:|
| Gravité | De 5 à 90 points selon le niveau | Élevée → 70 |
| Criticité | 2 × la note de l’actif, avec une note de 1 par défaut | 5/5 → 10 |
| Fréquence | 3 points par alerte supplémentaire du client sur 7 jours, maximum 15 | 3ᵉ alerte → 6 |
| **Score de l’alerte** | **Minimum entre 100 et la somme des contributions** | **86/100** |

Le risque affiché pour un client correspond au **score maximal des alertes non résolues**. L’enrichissement extrait les adresses IP et les domaines du texte sans contacter de service externe.

## API principale

Les routes métier utilisent `Authorization: Bearer <token>`. Le webhook utilise son propre secret.

| Méthode | Route | Description |
|---|---|---|
| POST | `/api/auth/login` | Échange identifiant/mot de passe contre un JWT |
| GET, POST | `/api/customers` | Lister ou créer des clients |
| GET, POST | `/api/customers/{id}/assets` | Lister ou créer les assets d'un client |
| GET, POST | `/api/alerts` | Lister ou ingérer des alertes authentifiées |
| PATCH | `/api/alerts/{id}` | Mettre à jour le statut (`open`, `triaged`, `resolved`) |
| POST | `/api/webhooks/alerts` | Ingestion avec en-tête `X-Webhook-Token` |
| GET | `/api/dashboard` | Compteurs et risque par client |
| GET | `/api/audit` | Dernières actions de l’organisation, accès administrateur |
| GET, POST | `/api/users` | Lister ou créer des comptes, accès administrateur |
| GET | `/ready` | Vérifier la connexion à la base |
| GET | `/health` | Vérification de disponibilité |

Pour simuler un webhook, adaptez les identifiants à un client et à un actif existants de l’organisation `default`.

```powershell
$headers = @{ "X-Webhook-Token" = "<WEBHOOK_TOKEN>"; "Content-Type" = "application/json" }
$body = '{"customer_id":1,"title":"Connexion suspecte","severity":"high","source":"wazuh","asset_id":1,"description":"Détection de démonstration"}'
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/webhooks/alerts -Headers $headers -Body $body
```

## Tests

```powershell
python -m pytest
```

## Kubernetes

Les manifestes fournis déploient l’API en mode synchrone. Les services de la démo intégrée se lancent avec Compose.

Les manifestes de base sont dans `deploy/k8s/base`. Ils supposent un PostgreSQL
accessible via `DATABASE_URL` et un Secret `seccrm-secrets` créé hors du dépôt :

```powershell
kubectl create namespace seccrm
kubectl create secret generic seccrm-secrets -n seccrm `
  --from-literal=database-url='postgresql+psycopg://USER:PASSWORD@HOST:5432/seccrm' `
  --from-literal=jwt-secret='<secret-aleatoire>' `
  --from-literal=webhook-token='<secret-aleatoire>' `
  --from-literal=admin-username='admin' `
  --from-literal=admin-password='<mot-de-passe-unique>'
kubectl apply -k deploy/k8s/overlays/dev
```

Pour un cluster local, construisez puis chargez l'image avant le déploiement,
par exemple `docker build -t seccrm-api:dev .` puis
`kind load docker-image seccrm-api:dev` (ou `minikube image load
seccrm-api:dev`).

Le namespace active le profil Pod Security `restricted`. L'Ingress attend
`ingress-nginx` et cert-manager ; ajustez le nom d'hôte et l'émetteur dans
`deploy/k8s/base/ingress.yaml`. La NetworkPolicy autorise l'entrée depuis
`ingress-nginx` et la sortie DNS/PostgreSQL dans le cluster : adaptez-la si la
base managée est externe. Pour la production, configurez Vault/External Secrets,
TLS, sauvegardes PostgreSQL, rotation des secrets, observabilité, quotas et
contrôle des accès à la base.

## Isolation par organisation

Chaque compte appartient à une organisation et voit toutes ses fiches
clients. Pour isoler deux PME, utilisez deux organisations distinctes.
L’API relit l’organisation du compte en base à chaque requête. Les assets
et les alertes héritent du périmètre de leur client. Le premier compte et
le secret `WEBHOOK_TOKEN` sont réservés à l’organisation `default`.
Les autres organisations utilisent `POST /api/alerts` avec un JWT.
La création des organisations et de leurs administrateurs reste manuelle.

## Comptes et sessions

Dans **Mon compte et sécurité**, chaque membre peut modifier son mot de passe.
Le lecteur consulte les données. L’analyste peut aussi créer des clients,
des assets et des alertes et modifier leur statut. L’administrateur dispose
en plus de la gestion des analystes et lecteurs de son organisation.
Il peut créer, suspendre ou réactiver un compte, changer son rôle, réinitialiser
son mot de passe ou fermer ses sessions. Les identifiants sont uniques dans
toute la base. Les mots de passe saisis dans ces formulaires exigent 12 caractères.

Les JWT expirent après une heure. La déconnexion, les changements de compte
et de mot de passe révoquent toutes les sessions du compte concerné.
Cinq échecs consécutifs bloquent la connexion pendant 15 minutes.
La documentation interactive des routes est disponible sur `/docs`.
Le journal `GET /api/audit` présente les 200 dernières actions métier et
modifications de comptes de l’organisation, sans contenu des mots de passe.
Il ne couvre pas les lectures et les tentatives de connexion.

## Migration et restauration PostgreSQL

Sur une base neuve, les tables sont créées au démarrage. Pour une ancienne
base PostgreSQL, arrêtez les écritures, sauvegardez la base et testez sur une
copie restaurée. Dans une copie de `migrations/001_organizations.postgresql.sql`,
renseignez les affectations réelles de chaque compte et client puis exécutez
`psql -v ON_ERROR_STOP=1 -f migration.sql` sur la base ciblée.
Si les organisations existent déjà, sautez la migration 001. Appliquez ensuite
une copie de `migrations/002_accounts.postgresql.sql` en renseignant les rôles.
Les comptes sont lecteurs par défaut et chaque organisation ayant des comptes
doit avoir un administrateur actif. Ne rejouez pas ces scripts sur une base neuve.
Pour une base déjà migrée en 002, appliquez uniquement
`migrations/003_jobs.postgresql.sql`. Pour les autres anciennes bases, appliquez
003 après 002. Chaque script valide sa propre transaction. Renouvelez le secret
webhook et la clé JWT avant la reprise. Les anciennes bases SQLite nécessitent
un export et une réimportation avec affectations dans une base neuve.

Avec les outils PostgreSQL 16 et une connexion configurée via les variables
PGHOST, PGUSER et un fichier de mots de passe, utilisez un nouveau nom
d’archive à chaque sauvegarde. Conservez les archives chiffrées hors du dépôt.

```powershell
pg_dump -Fc -f seccrm-avant-migration.dump seccrm
createdb seccrm_verification
pg_restore --exit-on-error --single-transaction --no-owner --no-privileges -d seccrm_verification seccrm-avant-migration.dump
psql -d seccrm_verification -c "SELECT count(*) FROM customers"
```

Arrêtez la procédure à la première erreur. Comparez les effectifs avec la
source, rétablissez les droits applicatifs et vérifiez les accès avec deux
organisations sur la copie migrée avant toute bascule. Gardez la source intacte
jusqu’à validation. Pour revenir en arrière avant reprise des écritures,
repointez l’ancienne version de l’API vers la base d’origine.

## Limites de sécurité du MVP

Les intégrations AbuseIPDB et VirusTotal, les notifications externes, Redis, MinIO, Loki et Falco restent à implémenter.

Ce projet est un point de départ pédagogique, pas un service prêt pour Internet.
L’isolation est appliquée par l’API. Il manque encore les permissions par fiche,
la limitation de débit par adresse et la révocation par appareil. Le premier administrateur est créé depuis les variables
`ADMIN_USERNAME` et `ADMIN_PASSWORD` si aucun utilisateur n'existe. Protégez
l'API derrière TLS et un réseau de confiance, fournissez des secrets aléatoires
et n'exposez pas l'endpoint de webhook sans secret.
