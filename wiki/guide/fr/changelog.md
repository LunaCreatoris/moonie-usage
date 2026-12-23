---
title: Journal des versions
description: Ce que chaque version de Moonie-Usage apporte, et ce qu'il faut faire en mettant à jour.
order: 2
---

Chaque version, de la plus récente à la plus ancienne. Avant de mettre à jour, lisez la rubrique « Changements
incompatibles » des versions que vous passez : elle dit exactement quoi faire. Les versions antérieures à 1.0.0 ont été
publiées sous l'ancien nom du plugin, `usage-plugin` : leurs lignes reprennent les noms de commandes et de réglages de
l'époque.

## 1.0.0 - 2026-12-23 {#v1-0-0}

### Changements incompatibles {#v1-0-0-breaking}

- **Le plugin s'appelle désormais Moonie-Usage et a sa propre marketplace.** Pour passer à la nouvelle version :
  désinstallez l'ancien plugin (`claude plugin uninstall usage-plugin@lunas-toolbox`), ajoutez la nouvelle
  marketplace (`claude plugin marketplace add LunaCreatoris/moonie-usage`, ou le chemin d'un clone local), puis
  installez le plugin (`claude plugin install moonie-usage@moonie-usage`). Vous pouvez retirer l'ancienne marketplace
  dès que plus rien ne l'utilise.
- **Les commandes sont désormais `/moonie-usage:usage` et `/moonie-usage:config`**, à la place de
  `/usage-plugin:usage` et `/usage-plugin:config`. Mettez à jour les prompts, skills ou notes qui citent les anciennes.
- **Les réglages s'appellent désormais `MOONIE_USAGE_CACHE`, `MOONIE_USAGE_STATE_DIR` et `MOONIE_USAGE_FILE`.**
  Renommez toute variable `LUNA_USAGE_*` dans vos réglages de Claude Code : les anciens noms ne sont plus lus.
- **Le dossier d'état par défaut est désormais `moonie-usage`** dans le cache utilisateur de la plateforme, à la place
  de `luna-usage`. La première lecture après la mise à jour renouvelle l'usage, et la langue choisie revient à
  l'anglais : choisissez-la de nouveau avec `/moonie-usage:config --lang=<locale>`. L'ancien dossier `luna-usage` peut
  être supprimé.

### Nouveautés {#v1-0-0-new}

- **La lecture n'a plus besoin de Node.js, de npm ni de l'Agent SDK** : elle lance votre propre Claude Code ; le
  plugin n'installe donc plus rien de plus, et la lecture ne prend que quelques secondes. Vous pouvez désinstaller
  Node.js si rien d'autre ne l'utilise. La vue n'affiche plus le nom de votre forfait, que ce mode de lecture ne
  fournit pas.
- **Les limites hebdomadaires propres à un modèle ou à une surface sont affichées**, chacune désignée par le nom de
  son modèle ou de sa surface, ainsi que votre usage supplémentaire quand il est activé.
- **Le plugin peut servir de ligne d'état** : il affiche une ligne d'usage courte sous votre prompt, et la vue de
  l'usage se rabat sur ces chiffres lorsqu'une lecture échoue et qu'ils sont plus récents. Ajoutez-la vous-même à vos
  réglages, comme l'indique le guide.
- La vue indique d'où provient sa lecture : `/usage` ou la ligne d'état.

### Corrections {#v1-0-0-fixed}

- Un rapport d'usage présenté sous une forme que le plugin n'attend pas est signalé comme tel, au lieu d'être lu comme
  un chiffre erroné.

## 0.7.2 - 2026-11-19 {#v0-7-2}

### Corrections {#v0-7-2-fixed}

- Le plugin n'embarque plus de seconde copie de son lecteur : la lecture est la même, avec moins à installer et à
  mettre à jour.

## 0.7.1 - 2026-11-18 {#v0-7-1}

### Corrections {#v0-7-1-fixed}

- `/usage-plugin:usage` fonctionne avec Python 3.10 ou plus récent, au lieu de refuser tout ce qui précède 3.13 : le
  `python3` que trouve Claude Code peut être plus ancien.

## 0.7.0 - 2026-11-18 {#v0-7-0}

### Changements incompatibles {#v0-7-0-breaking}

- **Le garde-fou d'usage est supprimé : le plugin ne fait plus que lire l'usage.** Il n'a plus de hooks : plus rien
  n'est refusé, signalé ou conclu, et il n'y a plus de sessions, de limites de session, de rush, d'auto-rush, de dette
  ni de contournement. Rien à faire, mais `LUNA_USAGE_SESSION_LIMIT`, `LUNA_USAGE_SESSION_ANCHORS`,
  `LUNA_USAGE_CAUTION`, `LUNA_USAGE_STOP`, `LUNA_USAGE_WEEKLY_STOP`, `LUNA_USAGE_WEEKLY_MAX_AGE` et
  `LUNA_USAGE_BYPASS` ne sont plus lus et peuvent être retirés de vos réglages, et les fichiers `limit.json`,
  `session-anchor.json`, `weekly-problem.json`, `advanced-sessions.json` et le dossier `marks/` du dossier d'état
  peuvent être supprimés.

### Nouveautés {#v0-7-0-new}

- `/usage-plugin:usage` affiche le forfait, la fenêtre hebdomadaire et celle de cinq heures quand le forfait en a
  une, et Claude ou un agent peut la lancer pour lire l'usage.
- `/usage-plugin:usage` renouvelle lui-même une lecture plus ancienne que `LUNA_USAGE_CACHE` secondes, et donne la
  dernière bonne lecture, avec son âge et la raison, quand un renouvellement échoue.

## 0.6.3 - 2026-11-10 {#v0-6-3}

### Nouveautés {#v0-6-3-new}

- Les vues de l'usage nomment le forfait, par exemple `Claude Ultra`, tel que le rapporte l'Agent SDK, sans coût.

## 0.6.2 - 2026-11-09 {#v0-6-2}

### Nouveautés {#v0-6-2-new}

- `/usage-plugin:disallow-auto-rush` désactive l'auto-rush pour une conversation, en gardant les avances déjà prises
  et leur dette.

## 0.6.1 - 2026-11-04 {#v0-6-1}

### Nouveautés {#v0-6-1-new}

- Pendant la première session après l'activation du plugin, la vue d'état prévient que cette session ne compte qu'à
  partir de ce moment.

## 0.6.0 - 2026-11-04 {#v0-6-0}

### Changements incompatibles {#v0-6-0-breaking}

- **`LUNA_USAGE_SESSION_LIMIT` s'exprime désormais en points de la semaine**, et accepte une fraction : réglez-le de
  nouveau si vous l'utilisez.
- **`LUNA_USAGE_SESSION_FALLBACK`, `LUNA_USAGE_WEEK_TOKENS` et `LUNA_USAGE_SESSION_SCOPE` sont supprimés**, avec le
  décompte des jetons depuis les transcriptions locales et les décomptes par dépôt : retirez-les de vos réglages. Sans
  lecture fiable, l'état est `unknown`, et aucun rush ne peut être pris.
- **Une limite ou une liste de sessions avancées enregistrée en jetons est ignorée**, ce qui efface une fois toute
  dette en jetons. Les anciens fichiers `session.json`, `scan.json`, `week.json`, `week-scan.json` et
  `closed-sessions.json` du dossier d'état ne sont plus lus et peuvent être supprimés.

### Nouveautés {#v0-6-0-new}

- Le garde-fou prend en entrée le pourcentage hebdomadaire du forfait au lieu des jetons comptés dans les
  transcriptions locales : limites, dépenses, dette et toutes les vues sont en points de la semaine, par exemple
  `3.2 / 7.5 pts`. Une session peut légèrement dépasser, car un changement ne se voit que quand la lecture bouge, et la
  limite suivante corrige l'écart.

### Corrections {#v0-6-0-fixed}

- Une réponse de `/usage` sans fenêtre exploitable ne remplace plus la dernière bonne lecture, qui reste valable
  jusqu'à `LUNA_USAGE_WEEKLY_MAX_AGE` ; le problème est enregistré, si bien qu'un état `unknown` dit pourquoi.

## 0.5.0 - 2026-11-04 {#v0-5-0}

### Nouveautés {#v0-5-0-new}

- `/usage-plugin:config --lang=<locale>` affiche `/usage-plugin:usage` dans l'une des 24 langues proposées, sans
  qu'aucun agent ne la traduise.

## 0.4.0 - 2026-11-04 {#v0-4-0}

### Nouveautés {#v0-4-0-new}

- `/usage-plugin:usage` affiche une courte vue en markdown : des barres de progression en couleur pour la session et
  la semaine, et une estimation des jetons restants par session jusqu'à la remise à zéro hebdomadaire. Les décomptes
  par dépôt et les diagnostics restent dans `just status`.

## 0.3.0 - 2026-11-02 {#v0-3-0}

### Corrections {#v0-3-0-fixed}

- Après un rush refusé ou échoué, Claude indique que le rush est désactivé et termine proprement avec une note de
  reprise, au lieu de continuer comme s'il avait réussi.
- Une conversation principale arrêtée, qu'un rush pourrait débloquer, reçoit la question du rush après un outil et à
  un prompt aussi, pas seulement quand le lancement d'un agent est refusé.
- Un rush manuel dont l'unique avance ne suffit pas indique que la conversation reste à l'arrêt et combien d'avances
  supplémentaires il lui faudrait.
- Un auto-rush qui ne peut pas prendre son avance le dit dans le message d'arrêt, au lieu de rester arrêté en silence,
  et une conversation active garde son auto-rush tant qu'elle tourne : seuls 7 jours sans activité le font oublier.
- Une tâche planifiée, ou un message d'une autre session, ne peut pas accorder l'auto-rush.
- Un état abîmé ou écrit à la main (un nombre démesuré, Infinity, un champ manquant) est écarté et recalculé, au lieu
  d'ouvrir le garde-fou.
- Un dossier de configuration ou un identifiant de conversation qui n'est pas de l'UTF-8 valide ne fait plus échouer
  chaque vérification en mode ouvert.
- Un verrou de rush laissé par une vérification interrompue est repris au bout de 15 secondes au lieu de 200.
- Un identifiant de conversation inventé, ou une écriture échouée, ne peut plus créer une dette sans avance
  correspondante, et une avance prise au même instant ne peut plus effacer un auto-rush accordé.
- Une session écoulée sans limite fixée rembourse sa part dans l'ordre, si bien qu'une même dépense donne la même
  limite suivante.
- Une remise à zéro hebdomadaire qui se décale de 12 heures ou moins conserve la dette de rush, et une remise à zéro
  avancée pendant une session en rush n'efface plus la dette de cette session.
- Un changement de format des transcriptions est jugé fichier par fichier, si bien que de courtes nouvelles
  conversations ne s'additionnent plus en un faux `unknown`.

## 0.2.0 - 2026-11-02 {#v0-2-0}

### Changements incompatibles {#v0-2-0-breaking}

- **Deux dossiers `CLAUDE_CONFIG_DIR` gardent désormais chacun leur état.** L'état passe dans un sous-dossier, donc la
  première lecture recalcule la limite ; les anciens fichiers peuvent être supprimés.

### Nouveautés {#v0-2-0-new}

- Le mode rush : à l'arrêt de la session, la conversation principale demande s'il faut prendre une avance sur la
  session de 12 heures suivante, remboursée par les sessions d'après. `/usage-plugin:allow-auto-rush` permet à une
  conversation de prendre des avances sans demander jusqu'à sa fin. L'arrêt hebdomadaire l'emporte toujours.
- À partir de cette version, chaque changement publié augmente la version : avec une version épinglée,
  `claude plugin update` ignore les nouveautés tant que la chaîne de version ne change pas.

### Corrections {#v0-2-0-fixed}

- Un `#usage-bypass` qui ne peut pas être enregistré le dit, et indique que le garde-fou reste actif, au lieu
  d'annoncer un contournement.
- Une lecture qui franchit une limite de session ne remplace plus la limite figée de la nouvelle session, et seule une
  lecture hebdomadaire récente peut figer une limite de session.
- Une remise à zéro hebdomadaire qui varie de moins d'une minute ne divise plus la limite par deux.
- Un rythme compté inférieur au dixième de la valeur par défaut n'est pas retenu : la valeur par défaut est utilisée,
  et l'état dit pourquoi.
- Des données de transcription abîmées, réécrites, disparues ou démesurées n'ouvrent plus le garde-fou et ne faussent
  plus le décompte : elles sont relues, ou donnent `unknown` au lieu de 0.
- Avec la portée `repo`, le décompte d'un dépôt inclut ses sous-dossiers et ses worktrees, quel que soit le dossier du
  dépôt depuis lequel vous travaillez.
- Les renouvellements après chaque outil ne s'empilent plus : un seul lit les transcriptions, et les autres reprennent
  son résultat.

## 0.1.0 - 2026-11-02 {#v0-1-0}

### Nouveautés {#v0-1-0-new}

- Première version, installée depuis la marketplace de son dépôt.
- `/usage-plugin:usage` et `just status` affichent l'état, les jetons de la session, la fenêtre hebdomadaire, l'âge
  de la lecture et les jetons par dépôt.
- Un garde-fou d'usage : les nouveaux agents sont refusés à 95 % de la limite de session ou de la fenêtre
  hebdomadaire, avec un avertissement à 70 % et quand l'état est inconnu ; les agents en cours sont invités une fois à
  conclure à l'arrêt. `#usage-bypass` et `LUNA_USAGE_BYPASS=1` ouvrent le garde-fou.
- Des sessions de 12 heures alignées sur la remise à zéro hebdomadaire, si bien qu'une semaine compte exactement 14
  sessions et que la dernière se termine à la remise à zéro. Pour faire commencer les sessions à des heures locales
  fixes, réglez `LUNA_USAGE_SESSION_ANCHORS`, par exemple `0,12`.
- Une limite de session qui s'ajuste à ce qui reste de la semaine, ou une limite fixe avec `LUNA_USAGE_SESSION_LIMIT`.
  `LUNA_USAGE_SESSION_FALLBACK` fixe la limite utilisée tant que la limite ajustée ne peut pas être calculée, et
  `LUNA_USAGE_WEEK_TOKENS` les jetons d'une semaine entière, utilisés tant que le décompte local ne peut pas la mesurer.
- Les jetons dépensés depuis le début de la fenêtre hebdomadaire sont aussi comptés, sur l'ensemble des dépôts.
- À l'arrêt, un message à l'orchestrateur est signalé au lieu d'être refusé, pour qu'un rapport de fin ou une note de
  reprise lui parvienne quand même.
