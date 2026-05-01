# chiro_influx_loader

Script Python d'exploitation des données issues du projet [chiro_logger](https://github.com/themaire/chiro_logger) — un datalogger autonome embarqué sur ESP32-C3 (LOLIN C3 Mini), déployé dans des cavités à chiroptères pour la mesure long terme de la température, de l'humidité et de l'état de charge de la batterie.

---

## Contexte

Le [chiro_logger](https://github.com/themaire/chiro_logger) enregistre toutes les X minutes une mesure horodatée dans un fichier CSV sur carte microSD.  
Ce dépôt prend le relais : il lit ce fichier CSV et insère les données dans une base **InfluxDB v2**, pour visualisation et analyse via **Grafana**.

```
[ESP32-C3 + SHT45 + RTC]
        ↓ CSV sur microSD
[chiro_influx_loader — ce dépôt]
        ↓ HTTP API / Line Protocol
[InfluxDB v2 — Docker / Proxmox CT]
        ↓
[Grafana — dashboards température, humidité, batterie]
```

---

## Format des données source

Le CSV produit par le datalogger ne contient pas d'en-tête. Chaque ligne suit ce format :

```
id,datetime,temperature,hygro,vbat,bat
26691,2026-04-17 06:23:48,19.05,59.63,60,3.72
26692,2026-04-17 06:53:46,18.83,59.43,60,3.71
```

| Colonne       | Type    | Description                          |
|---------------|---------|--------------------------------------|
| `id`          | entier  | Identifiant croissant (compteur RTC) |
| `datetime`    | string  | Horodatage `YYYY-MM-DD HH:MM:SS`     |
| `temperature` | float   | Température en °C (SHT45)            |
| `hygro`       | float   | Humidité relative en % (SHT45)       |
| `vbat`        | entier  | Niveau batterie en %                 |
| `bat`         | float   | Tension batterie en V                |

---

## Infrastructure cible

- **InfluxDB v2** — déployé en Docker dans un conteneur LXC Proxmox
- **Bucket** : `datalogger`
- **Measurement** : `env`, tag `device=logger1`
- **Grafana** — connecté à InfluxDB v2 pour la visualisation

---

## Installation

### Prérequis

- Python 3.10+
- Un environnement virtuel (recommandé)
- Un accès réseau à l'instance InfluxDB v2

### Mise en place

```bash
# Cloner le dépôt
git clone https://github.com/themaire/chiro_influx_loader.git
cd chiro_influx_loader

# Créer et activer l'environnement virtuel
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux / macOS

# Installer les dépendances
pip install -r requirements.txt
```

---

## Configuration

Copier le fichier d'exemple et renseigner vos valeurs :

```bash
cp .env.example .env
```

Contenu de `.env` :

```env
# Configuration InfluxDB v2
INFLUX_URL=http://192.168.1.19:8086/api/v2/write
INFLUX_TOKEN=votre-token-influx
INFLUX_ORG=datalogger-org
INFLUX_BUCKET=datalogger

# Optionnel
DEVICE_TAG=logger1
CSV_FILE=DATA.CSV
STATE_FILE=.import_state
```

> **Note sécurité** : le fichier `.env` est exclu du dépôt git via `.gitignore`. Ne le committez jamais.

---

## Utilisation

```bash
python chiro_data_logger.py
```

### Comportement

1. **Premier lancement** : le script initialise un checkpoint (`.import_state`) sur l'ID maximum présent dans le CSV. Aucune donnée n'est envoyée — protection contre les doublons si un import complet a déjà été réalisé.
2. **Lancements suivants** : seules les lignes dont l'ID est strictement supérieur au dernier ID importé sont envoyées à InfluxDB.

### Exemple de sortie

```
# Premier lancement (initialisation du checkpoint)
Checkpoint initialise a l'ID 27348. Aucun envoi effectue pour eviter les doublons.

# Lancement suivant avec de nouvelles données
Import OK: 48 points envoyes vers 'datalogger'.
HTTP 204

# Si aucune nouvelle ligne
Aucune nouvelle ligne a envoyer (dernier id importe: 27348).
```

### Fichier de checkpoint

Le fichier `.import_state` (créé automatiquement dans le dossier du script) contient le dernier ID importé avec succès. Pour forcer un réimport complet, il suffit de le supprimer.

---

## Structure du dépôt

```
chiro_influx_loader/
├── chiro_data_logger.py   # Script principal
├── requirements.txt       # Dépendances Python
├── .env                   # Configuration locale (non versionné)
├── .env.example           # Modèle de configuration
├── .gitignore
└── .import_state          # Checkpoint anti-doublon (généré automatiquement)
```

---

## Liens

- Projet datalogger (firmware ESP32-C3) : [chiro_logger](https://github.com/themaire/chiro_logger)
- Application de récupération BLE (PWA Angular) : [angular_chiro_app](https://github.com/themaire/angular_chiro_app)
