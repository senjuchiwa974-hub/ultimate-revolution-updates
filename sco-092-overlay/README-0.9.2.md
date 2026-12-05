# SCO KOTO EDITION 0.9.2 — candidat séparation des modes

Ce candidat s'appuie sur les sources 0.9.1 et conserve le HUD natif déjà corrigé. Il ne contient aucun nouveau correctif du code de Connections et ne modifie jamais `NSUNSC.exe`.

## Mode de base
- Demande le lancement normal à Steam après fermeture du jeu.
- Ferme le moniteur Koto, restaure le profil vidéo antérieur et retire uniquement l'addon HUD Koto identifié par son empreinte. Les addons tiers restent intacts.
- Si l'exécutable correspond à l'ancien patch disque de profils, la demande est refusée avec une indication de restauration officielle Steam. Aucun rétablissement forcé n'est effectué.

## Koto Edition
- Vérifie en lecture seule l'identité de l'exécutable avant d'activer Koto.
- Conserve le HUD FPS/ping, les réglages vidéo réversibles et les diagnostics existants.
- Restaure les réglages et retire l'addon Koto reconnu à la sortie normale du jeu. Le launcher reste ouvert pendant la session. Après arrêt forcé ou panne du launcher, utiliser Jeu de base pour effectuer cette restauration.
- Interdit le changement de mode pendant un lancement en cours ou un jeu actif.

## Limites et validation
- Ce candidat **ne résout pas encore le crash de profil Steam** : l'ancien patch qui écrit dans le fichier commercial n'est pas intégré. La correction sans altération de l'installation originale doit être validée séparément avant de prétendre résoudre le crash.
- ReShade tiers et ses propres effets restent inchangés ; le retrait concerne uniquement KotoHud.addon64 connu.
- FPS/ping conservés ; pas de rollback réseau. L'addon natif de 0.9.1 n'a pas été recompilé.
- 34 tests unitaires exécutés sous Windows et test de l'interface à deux résolutions. Ils ne constituent pas une validation du combat en ligne ni des signatures de mise à jour.
- Candidat isolé, installation stable/manifest signé inchangés. Ne jamais publier une mise à jour stable non signée. La clé privée reste sur le PC propriétaire.
