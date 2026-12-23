---
title: Moonie-Usage
description: Moonie-Usage permet à Claude Code, et aux agents qu'il lance, de lire l'usage de votre forfait sans dépenser un seul jeton.
status: Version 1.0.0
github: https://github.com/LunaCreatoris/moonie-usage
order: 50
---

## Ce que fait Moonie-Usage {#what-usage-does}

Moonie-Usage est un plugin pour Claude Code. Il indique quelle part de votre forfait vous avez utilisée : la fenêtre
hebdomadaire, la fenêtre de cinq heures quand votre forfait en a une, et chaque limite hebdomadaire propre à un
modèle ou à une surface, chacune avec son heure de remise à zéro. Claude, et tout agent qu'il lance, peut aussi la
lire : un long travail peut ainsi vérifier l'usage avant de lancer une tâche lourde.

- **Lecture seule** : le plugin n'a aucun hook. Il ne refuse, ne signale, n'arrête et ne ralentit jamais rien ; ce
  qu'il convient de faire de la lecture dépend de vous, ou des consignes que vous donnez à Claude.
- **Aucun jeton dépensé** : la lecture lance la commande `/usage` de Claude Code, une commande locale qui n'adresse
  aucune requête au modèle.
- **Aucun identifiant manipulé** : le plugin lance votre propre Claude Code, connecté comme il l'est déjà, et ne lit,
  ne copie ni ne conserve jamais de mot de passe ou de jeton.
- **Rien de votre configuration n'est chargé** : la lecture lance Claude Code sans vos projets, vos hooks, vos
  serveurs MCP ni vos sessions enregistrées, ignore toute clé d'API ou tout autre fournisseur défini dans votre
  environnement, et ne déclenche jamais de mise à jour de Claude Code.

## Installation {#install}

Il vous faut Claude Code 2.1.332 ou plus récent, connecté avec votre compte claude.ai et accessible sous le nom
`claude` depuis votre terminal, ainsi que Python 3.10 ou plus récent. Rien d'autre n'est installé : ni Node.js, ni
npm, ni SDK.

1. Ajoutez la marketplace du plugin depuis GitHub :
   `claude plugin marketplace add LunaCreatoris/moonie-usage`
   (le chemin du dossier d'un clone local peut aussi remplacer `LunaCreatoris/moonie-usage`)
2. Installez le plugin : `claude plugin install moonie-usage@moonie-usage`

Pour mettre à jour : `claude plugin marketplace update moonie-usage`, puis
`claude plugin update moonie-usage@moonie-usage`. Pour le désactiver :
`claude plugin disable moonie-usage@moonie-usage`.

Vous utilisez une version antérieure à 1.0.0, quand le plugin portait un autre nom ? Le
[journal des versions](changelog.md#v1-0-0-breaking) explique comment passer à celle-ci.

## Lire l'usage {#reading}

Saisissez `/moonie-usage:usage`, ou demandez à Claude de lire l'usage. La vue affiche une barre de progression et
l'heure de remise à zéro, à votre heure locale, pour chaque limite de votre forfait, dans l'ordre où Claude Code les
donne :

- la fenêtre de cinq heures, quand votre forfait en a une ;
- la semaine ;
- chaque limite hebdomadaire propre à un modèle ou à une surface, désignée par son nom, par exemple `Week (Fable)` ;
- votre usage supplémentaire, quand il est activé.

La dernière ligne indique d'où provient la lecture : `/usage`, ou la ligne d'état (voir plus bas). Une barre passe
au jaune à 70 % et au rouge à 95 %. Ce n'est qu'une couleur : rien n'est bloqué.

- Une lecture de moins d'une minute est réutilisée : plusieurs agents qui la demandent à la suite ne déclenchent
  qu'une seule lecture. Une lecture plus ancienne est d'abord renouvelée, ce qui prend quelques secondes.
- Lorsqu'un renouvellement échoue, la vue donne la dernière bonne lecture, avec son âge et la raison : la dernière
  lecture de `/usage`, ou les chiffres de la ligne d'état si vous l'utilisez et qu'ils sont plus récents (voir plus
  bas). S'il n'y en a aucune, elle indique `unknown` et en donne la raison : par exemple, Claude Code est
  introuvable, ne répond pas dans la minute, ou n'est pas connecté avec un compte claude.ai qui affiche le forfait.
- Un renouvellement qui a échoué n'est pas retenté avant une minute : pendant ce temps, la vue donne aussitôt la
  dernière bonne lecture et la raison, de sorte qu'un Claude Code bloqué n'est attendu qu'une seule fois.
- Si Claude Code présente un jour l'usage sous une forme que cette version n'attend pas, la vue le signale au lieu
  d'afficher un chiffre erroné.
- Avec un Python antérieur à 3.10, la vue indique `unknown` avec cette raison au lieu d'échouer.

### Langue {#language}

`/moonie-usage:config --lang=fr` affiche la vue en français. Chacune des 24 langues proposées fonctionne, désignée par
sa locale (par exemple `zh_TW`) ou par son nom court (par exemple `fr`). `/moonie-usage:config` seul affiche le choix
actuel. Vous seul pouvez lancer cette commande : Claude ne la lance pas de lui-même.

### Ligne d'état (solution de secours facultative) {#status-line}

Si vous le souhaitez, le plugin peut aussi servir de ligne d'état à Claude Code. Il affiche alors sous votre prompt une
ligne courte, par exemple `5h 23% · 7d 41%`. Ce n'est pas une seconde source : la vue de l'usage lit toujours `/usage`
(ou réutilise sa lecture de la dernière minute) et ne se sert des chiffres de la ligne d'état qu'en secours : lorsqu'une
lecture de `/usage` échoue et que ces chiffres sont plus récents que la dernière bonne lecture. La ligne d'état ne
porte ni les limites propres à un modèle ou à une surface ni l'usage supplémentaire : la vue ne les affiche qu'à partir
d'une lecture de `/usage`.

Le plugin ne modifie jamais vos réglages. Pour activer cette ligne, ajoutez vous-même ces lignes au `settings.json` de
votre configuration de Claude Code, avec le dossier où vous avez cloné le plugin (sous Windows, écrivez `py -3` à la
place de `python3`). Elles remplacent toute ligne d'état que vous avez déjà :

```json
{
  "statusLine": {
    "type": "command",
    "command": "python3 \"<clone>/statusline.py\""
  }
}
```

## Réglages {#settings}

Variables d'environnement, par exemple dans le bloc `env` de vos réglages de Claude Code :

| Variable | Valeur par défaut | Signification |
|---|---|---|
| `MOONIE_USAGE_CACHE` | `60` | durée, en secondes, pendant laquelle une lecture est réutilisée avant d'être renouvelée |
| `MOONIE_USAGE_STATE_DIR` | le dossier de cache utilisateur de la plateforme, puis `moonie-usage` | l'endroit où le plugin conserve ses lectures et ses options, dans un sous-dossier par dossier de configuration de Claude Code |
| `MOONIE_USAGE_FILE` | `usage.json` dans le dossier d'état | la lecture mise en cache |

## Usage personnel uniquement {#personal-use}

Moonie-Usage lance votre propre Claude Code, non modifié, connecté avec votre propre compte, et lit le rapport d'usage
et les chiffres de la ligne d'état documentés par Anthropic. Il n'adresse aucune requête au modèle et ne manipule
jamais de mot de passe ni de jeton.

La [page juridique et de conformité](https://code.claude.com/docs/en/legal-and-compliance) d'Anthropic n'autorise pas
les développeurs à proposer la connexion à claude.ai dans leurs propres applications ni à manipuler des identifiants
claude.ai, et ajoute : "Nor does it prevent an end user from signing in to the unmodified Claude Code binary with
their own Claude subscription" (« Cela n'empêche pas non plus un utilisateur final de se connecter au binaire non
modifié de Claude Code avec son propre abonnement Claude »). Aucun texte d'Anthropic ne traite des outils de suivi de
l'usage en lecture seule comme celui-ci. Utilisez-le pour vous-même, et ne le proposez pas à d'autres comme
fonctionnalité d'un produit.

## Bon à savoir {#good-to-know}

- La version du plugin est épinglée : `claude plugin update` n'apporte une nouvelle version que lorsque son numéro
  change.
- Ce qui a changé dans chaque version, et ce qu'il faut faire en mettant à jour : [Journal des versions](changelog.md).

## Crédits {#credits}

La marque Moonie-Usage inclut le logo Claude, marque déposée d'Anthropic, PBC, utilisé uniquement pour indiquer avec
quel outil le plugin fonctionne ; il n'est pas couvert par la licence du plugin. Moonie-Usage est un projet
indépendant, non affilié à Anthropic et non approuvé par celle-ci. « Claude » et « Claude Code » sont des marques
d'Anthropic, PBC.
