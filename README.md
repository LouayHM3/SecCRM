# SecCRM

[Voir la démonstration en français (MP4, 3 min 09)](./SecCRM-Demo.mp4) · [Sous-titres](./SecCRM-FR.srt)

SecCRM est un MVP de CRM de gestion du risque cyber pour PME. Il relie clients,
assets et alertes, calcule un score explicable et affiche des recommandations.
L’API et le worker sont deux processus déployables séparément. Ils partagent
les modèles et la base de données. Le mode local reste synchrone.

## Fonctionnalités

- Authentification par jeton JWT et mots de passe Argon2.
- Gestion des clients et de leurs assets (domaine, serveur, application).
- Ingestion d'alertes authentifiée ou par webhook à secret dédié.
- Enrichissement passif (normalisation et extraction IP/domaine, sans scan).
- Score de risque pondéré, recommandations et suivi de statut.
- Tableau de bord web servi par l'API.
- PostgreSQL pour Docker Compose, SQLite pour le démarrage local.
- Docker non-root, manifeste Kubernetes, NetworkPolicy, HPA et CI avec Gitleaks
  et Trivy.

## Démarrage local

Prérequis : Python 3.11+.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
$env:ADMIN_USERNAME = "admin"
$env:ADMIN_PASSWORD = "change-this-local-password"
$env:JWT_SECRET = "a-long-random-secret-for-local-development"
python -m uvicorn seccrm.main:app --reload
```

Ouvrir http://127.0.0.1:8000. La base SQLite `seccrm.db` est créée au premier
démarrage. N'utilisez pas les valeurs d'exemple dans un environnement partagé.

## Démarrage avec Docker Compose

```powershell
Copy-Item .env.example .env
# Modifier les mots de passe et secrets dans .env avant le démarrage.
docker compose up --build
```

L'interface est disponible à http://localhost:8000. PostgreSQL conserve les
données dans le volume `postgres-data`. Le fichier `.env` est ignoré par Git.
Pour arrêter : `docker compose down` (ajouter `-v` efface les données).

## API principale

Toutes les routes `/api` sauf la connexion nécessitent
`Authorization: Bearer <token>`.

| Méthode | Route | Description |
|---|---|---|
| POST | `/api/auth/login` | Échange identifiant/mot de passe contre un JWT |
| GET, POST | `/api/customers` | Lister ou créer des clients |
| GET, POST | `/api/customers/{id}/assets` | Lister ou créer les assets d'un client |
| GET, POST | `/api/alerts` | Lister ou ingérer des alertes authentifiées |
| PATCH | `/api/alerts/{id}` | Mettre à jour le statut (`open`, `triaged`, `resolved`) |
| POST | `/api/webhooks/alerts` | Ingestion avec en-tête `X-Webhook-Token` |
| GET | `/api/dashboard` | Compteurs et risque par client |
| GET | `/health` | Vérification de disponibilité |

Exemple de webhook :

```powershell
$headers = @{ "X-Webhook-Token" = "<WEBHOOK_TOKEN>"; "Content-Type" = "application/json" }
$body = '{"customer_id":1,"title":"Connexion suspecte","severity":"high","source":"wazuh","asset_id":1,"description":"Détection de démonstration"}'
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/webhooks/alerts -Headers $headers -Body $body
```

Le calcul est déterministe et auditable : sévérité (0–90), criticité de l'asset
(0–10) et fréquence récente (0–15), plafonnés à 100. L'enrichissement ne
contacte aucun service externe et n'effectue aucune action sur les assets.
Les intégrations AbuseIPDB/VirusTotal, les notifications externes, Redis,
MinIO, Loki et Falco restent à implémenter.

## Démonstration locale avec Keycloak, RabbitMQ et Grafana

Utilisez le même projet Compose pour conserver les volumes. Pour une nouvelle
installation, préparez le fichier `.env` comme ci-dessus, avec des secrets
distincts et un mot de passe RabbitMQ hexadécimal. Sur une installation déjà
configurée, ne remplacez pas le fichier. Les mots de passe initiaux ne sont
pas réappliqués aux volumes existants.

```powershell
docker compose -f docker-compose.yml -f compose.integrations.yml up -d --build
```

- SecCRM est accessible sur http://localhost:8000/ avec `ADMIN_USERNAME` et
  `ADMIN_PASSWORD` pour le premier compte. Utilisez bien localhost pour le SSO.
- Keycloak est sur http://localhost:8080/ avec `admin` et `KC_PASSWORD` pour
  sa console. En mode développement, le realm seccrm est importé au premier démarrage.
- Grafana est sur http://localhost:3000/d/seccrm avec `admin` et
  `GRAFANA_PASSWORD`. Le tableau suit RabbitMQ toutes les 10 secondes.
  Les tâches encore uniquement dans PostgreSQL ne figurent pas dans ces métriques.
- Pour arrêter ces services en conservant les données, utilisez
  `docker compose -f docker-compose.yml -f compose.integrations.yml down`.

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

### Traitement asynchrone

L’API enregistre l’alerte et sa tâche dans la même transaction PostgreSQL.
Seul l’identifiant de l’alerte transite par RabbitMQ. Le worker publie avec
confirmation, enrichit, calcule le score et acquitte après validation en base.
Une tâche non terminée redevient publiable après cinq minutes. Un message
dupliqué sans tâche associée est ignoré. Le tableau de bord actualise les
calculs en attente. Tant que `pending` vaut vrai, le score numérique de
l’alerte est provisoire et ne doit pas être interprété comme une absence de risque.
Avant de revenir en mode synchrone, vérifiez que `alert_jobs` est vide.

## Tests

```powershell
python -m pytest
```

## Kubernetes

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

Ce projet est un point de départ pédagogique, pas un service prêt pour Internet.
L’isolation est appliquée par l’API. Il manque encore les permissions par fiche,
la limitation de débit par adresse et la révocation par appareil. Le premier administrateur est créé depuis les variables
`ADMIN_USERNAME` et `ADMIN_PASSWORD` si aucun utilisateur n'existe. Protégez
l'API derrière TLS et un réseau de confiance, fournissez des secrets aléatoires
et n'exposez pas l'endpoint de webhook sans secret.
