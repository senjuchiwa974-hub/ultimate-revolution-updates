# SCO KOTO — Diagnostic online expérimental

Base : sources officielles 0.9.1, SHA256 e385afaccdad487e1ebbde07421975a396953a3754c9249549d28cfa987282f7.

## Utilisation Windows

1. Extraire entièrement le ZIP portable dans un nouveau dossier inscriptible. Ne pas le mettre dans le dossier du jeu.
2. Ouvrir SCO-KOTO-Diagnostic.exe puis « Diagnostic online ».
3. Cliquer sur « Lancer Koto Edition avec diagnostic ».
4. Jouer un combat privé de 2 à 3 minutes, puis fermer le jeu.
5. Cliquer sur « Analyser la dernière session terminée ». Le rapport texte s’ouvre.
6. « Ouvrir les journaux » donne accès au JSONL et au rapport à transmettre pour analyse.

Faire idéalement la capture sur les deux PC, avec les mêmes versions du jeu, et noter les passages où un ralentissement est ressenti. Pour comparer le focus, faire d’abord un combat sans Alt+Tab, puis un second en notant les Alt+Tab. Les journaux sont locaux ; aucun envoi automatique.

## Mesures

- Intervalles entre présentations et RTT : capteurs déjà présents dans la 0.9.1.
- Budget de synchronisation candidat, compteur d’attente et indices de frames : nouvelle lecture seule, environ 4 fois par seconde. La page Diagnostic online montre le budget et l’attente ; le HUD natif garde son fonctionnement 0.9.1.
- Rapport séparant premier plan, arrière-plan et focus inconnu. Le focus est échantillonné, il n’est pas horodaté par événement Windows.
- Écritures regroupées : flush explicite au plus une fois par seconde ou par tranche de 64 Kio, au lieu de chaque frame. Fermeture normale vide le tampon. Une fermeture brutale peut perdre la fin du journal.

## Limites

La cartographie de synchronisation vient du désassemblage du NSUNSC.exe fourni. Les tests simulent les lectures mémoire et ne constituent pas une validation du capteur dans un vrai combat. Une valeur indisponible reste indisponible. Des attentes plus courtes que 250 ms peuvent ne pas être observées. Les ticks d’attente ne sont pas un délai bouton-écran ni un pourcentage de perte.

Les compteurs de retransmission ne sont pas encore cartographiés : resend_count et resend_request_count restent null. Le délai réel des commandes et les pertes restent également null. Le rapport n’attribue pas automatiquement les freezes au réseau.

La sonde partage le handle de lecture existant de MatchPing, après contrôle du SHA256 du jeu. Elle vérifie deux signatures de sous-objets, les liens vers le gestionnaire et les participants, le mode 1v1 joueur, l’état actif et la cohérence de deux lectures. Elle n’écrit pas en mémoire et ne modifie aucun paquet.

## Version de test

Affichage 0.9.1-diag1 ; séquence 9 conservée. Le module KotoHud.addon64 corrigé reste strictement celui de la 0.9.1 (SHA256 66b71fc4f8b6a55685980a6b3f0af6c229eca7439b7f09ad4ee8fc2110faa1f8). Aucun nouveau module natif n’est compilé. Le lancement Koto conserve les opérations de la 0.9.1 : installation éventuelle de ce HUD et profil vidéo réversible.

Cette version ne change pas le calcul réseau, n’ajoute pas de rollback et n’active pas de mise à jour automatique sur le canal stable.

## Développement

Les changements sont koto_sync.py, koto_metrics.py, koto_monitor.py, network_report.py, sco_launcher.py, sco_config.py et tests/test_online_sync.py.

Tests : python -m unittest discover -s tests -v
Analyse d’un journal existant : python network_report.py CHEMIN_DU_JOURNAL.jsonl
