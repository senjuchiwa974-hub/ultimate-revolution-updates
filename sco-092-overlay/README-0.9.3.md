# SCO KOTO EDITION 0.9.3 — correctif profils Steam expérimental

Une seule installation Steam. Aucun remplacement ni écriture dans NSUNSC.exe.

Dans le mode KOTO et avec le HUD natif chargé, le module peut récupérer la violation d'accès de lecture déjà identifiée dans le traitement des noms Steam de cette version précise du jeu. Il lit le nom par octet, jusqu'au premier zéro (32 octets au maximum), prépare un tampon terminé de 33 octets et refuse une source réellement invalide. Les autres erreurs ne sont pas masquées. Aucune instruction ni table de déroulement du jeu n'est remplacée par ce correctif. Le module ne s'arme pas sans la session KOTO active, le contrôle de version et le site d'erreur correspondant. La protection est désactivable dans Patch note, même au cours de la session ; elle cesse aussi lorsque le signal du launcher expire.

## Vérifier
1. Fermer Connections et l'ancien launcher Koto.
2. Extraire le ZIP de la préversion hors du dossier Steam, puis ouvrir le launcher.
3. Dans Patch note, vérifier que Protection expérimentale des profils Steam est cochée.
4. Démarrer Koto Edition. Attendre la confirmation « Protection profils Steam active » dans le launcher, puis essayer le salon qui provoquait le crash.
5. Le compteur de récupérations et les événements profile_guard dans le journal indiquent si cette protection a été utilisée. Un autre crash ou un compteur inchangé n'est pas une preuve de correction.
6. Fermer le jeu avant de sélectionner Jeu de base. Le launcher restaure le profil vidéo et retire l'addon Koto reconnu. Les effets tiers de ReShade restent inchangés.

La protection requiert le runtime ReShade compatible avec extensions déjà utilisé par KOTO. Le repli HUD externe ne possède pas la protection native. Elle ne protège pas une panne antérieure à son armement, ni toutes les causes possibles de violation d'accès. Aucun rollback réseau ajouté. Aucun accès au code réseau, aux comptes Steam ou aux identifiants. La compilation et les tests isolés ne remplacent pas un essai en salon réel. Le canal stable signé est conservé jusqu'à validation.
