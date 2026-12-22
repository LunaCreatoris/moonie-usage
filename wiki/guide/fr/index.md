---
title: Moonie-Usage
description: Moonie-Usage permet à Claude Code, et aux agents qu'il lance, de lire l'usage de votre forfait sans dépenser un seul jeton.
status: Unreleased
order: 50
---

## Ce que fait Moonie-Usage {#what-usage-does}

Moonie-Usage est un plugin pour Claude Code. Il indique quelle part de votre forfait vous avez utilisée : la fenêtre
hebdomadaire, et la fenêtre de cinq heures quand votre forfait en a une, chacune avec son heure de remise à zéro.
Claude, et tout agent qu'il lance, peut aussi la lire : un long travail peut ainsi vérifier l'usage avant de lancer
une tâche lourde.

- **Lecture seule** : le plugin n'a aucun hook. Il ne refuse, ne signale, n'arrête et ne ralentit jamais rien ; ce
  qu'il convient de faire de la lecture dépend de vous, ou des consignes que vous donnez à Claude.
- **Aucun jeton dépensé** : la lecture lance la commande `/usage` de Claude Code, une commande locale qui n'adresse
  aucune requête au modèle.
- **Aucun identifiant manipulé** : le plugin utilise la connexion dont Claude Code dispose déjà, et ne lit, ne copie
  ni ne conserve jamais de mot de passe ou de jeton.

## Installation {#install}

Il vous faut Claude Code, Python 3.10 ou plus récent, et Node.js avec npm.

1. Ajoutez la marketplace du plugin, depuis un clone de son dépôt (son dossier) ou depuis son URL git :
   `claude plugin marketplace add <chemin-ou-url-git>`
2. Installez le plugin : `claude plugin install moonie-usage@moonie-usage`

Lorsqu'il met le plugin en cache, Claude Code installe l'Agent SDK nécessaire à la lecture (environ 300 Mo pour chaque
version installée). En cas d'échec, la lecture indique `unknown` et en donne la raison.

Pour mettre à jour : `claude plugin marketplace update moonie-usage`, puis
`claude plugin update moonie-usage@moonie-usage`. Pour le désactiver : `claude plugin disable moonie-usage@moonie-usage`.

Vous utilisez une version antérieure à 1.0.0, quand le plugin portait un autre nom ? Le
[journal des versions](changelog.md#unreleased-breaking) explique comment passer à celle-ci.

## Lire l'usage {#reading}

Saisissez `/moonie-usage:usage`, ou demandez à Claude de lire l'usage. La vue affiche :

- le nom de votre forfait, par exemple `Claude Ultra` ;
- une barre de progression et l'heure de remise à zéro de la semaine ;
- les mêmes informations pour la fenêtre de cinq heures, quand votre forfait en a une.

Une barre passe au jaune à 70 % et au rouge à 95 %. Ce n'est qu'une couleur : rien n'est bloqué.

- Une lecture de moins d'une minute est réutilisée : plusieurs agents qui la demandent à la suite ne déclenchent
  qu'une seule lecture. Une lecture plus ancienne est d'abord renouvelée, ce qui peut prendre jusqu'à une minute.
- Lorsqu'un renouvellement échoue, la vue donne la dernière bonne lecture, avec son âge et la raison. S'il n'y en a
  aucune, elle indique `unknown` et en donne la raison.
- Avec un Python antérieur à 3.10, la vue indique `unknown` avec cette raison au lieu d'échouer.

### Langue {#language}

`/moonie-usage:config --lang=fr` affiche la vue en français. Chacune des 24 langues proposées fonctionne, désignée par
sa locale (par exemple `zh_TW`) ou par son nom court (par exemple `fr`). `/moonie-usage:config` seul affiche le choix
actuel.

## Réglages {#settings}

Variables d'environnement, par exemple dans le bloc `env` de vos réglages de Claude Code :

| Variable | Valeur par défaut | Signification |
|---|---|---|
| `MOONIE_USAGE_CACHE` | `60` | durée, en secondes, pendant laquelle une lecture est réutilisée avant d'être renouvelée |
| `MOONIE_USAGE_STATE_DIR` | le dossier de cache utilisateur de la plateforme, puis `moonie-usage` | l'endroit où le plugin conserve sa lecture et ses options, dans un sous-dossier par dossier de configuration de Claude Code |
| `MOONIE_USAGE_FILE` | `usage.json` dans le dossier d'état | la lecture mise en cache |

## Usage personnel uniquement {#personal-use}

La documentation de l'Agent SDK de Claude indique que, sauf accord préalable, Anthropic n'autorise pas les
développeurs tiers à proposer la connexion à claude.ai ou ses limites d'usage dans leurs produits. Moonie-Usage lit
votre propre usage, pour vous-même : ne le proposez pas à d'autres comme fonctionnalité d'un produit.

## Bon à savoir {#good-to-know}

- Chaque nouvelle version installe environ 300 Mo ; la version du plugin est donc épinglée : `claude plugin update`
  n'apporte une nouvelle version que lorsque son numéro change.
- Ce qui a changé dans chaque version, et ce qu'il faut faire en mettant à jour : [Journal des versions](changelog.md).
