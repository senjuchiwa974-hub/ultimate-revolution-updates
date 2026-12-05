# SCO KOTO EDITION 0.9.4 - Stability Update (preview)

- Lecture du ping en tache de fond; aucune ecriture memoire supplementaire.
- Statistiques de cadence recalculees par intervalles, pics longs identifies immediatement.
- Journaux tamponnes et statistiques separees de presentation, affichage, GPU et RTT (lorsque disponibles).
- Patch note : Mesurer le jeu de base (sans HUD natif, sans protection profil, sans raccourci modifiant les entrees). Les sessions base/koto sont distinguees dans les rapports.
- Patch note : Restaurer sans lancer, pour remettre les reglages video et retirer uniquement un addon Koto reconnu apres un incident.
- Conservation du meme correctif experimental de profils Steam 0.9.3. Aucun changement aux octets de NSUNSC.exe, aucune deuxieme installation.
- La capture passive utilise PresentMon et le lecteur RTT existant en lecture seule. Les mesures ne sont pas une preuve de la cause des blocages.

## Comparaison reproductible
Depuis Patch note, Mesurer le jeu de base. Jouer 2 minutes avec un adversaire volontaire ou en entrainement, puis quitter le jeu.
Lancer Koto Edition et repeter dans les memes conditions (meme ecran, mode video, adversaire, carte et connexion).
Ouvrir les journaux de diagnostic; comparer les fichiers .summary.json et leurs champs mode, p99_frame_ms, p99_display_gap_ms, p99_gpu_active_ms, dropped_presentations et p95_rtt_ms. Les valeurs nulles sont inconnues.
Cette preversion n'affirme pas que les micro-saccades du moteur ni les crashs en salon sont resolus. Le correctif profils doit etre valide en salon reel.
