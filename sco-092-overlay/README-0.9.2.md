# SCO KOTO EDITION 0.9.2 - candidat s�paration des modes

Ce candidat s'appuie sur les sources 0.9.1 et conserve le HUD natif d�j� corrig�. Il ne contient aucun nouveau correctif du code de Connections et ne modifie jamais `NSUNSC.exe`.

## Mode de base
- Demande le lancement normal � Steam apr�s fermeture du jeu.
- Ferme le moniteur Koto, restaure le profil vid�o ant�rieur et retire uniquement l'addon HUD Koto identifi� par son empreinte. Les addons tiers restent intacts.
- Si l'ex�cutable correspond � l'ancien patch disque de profils, la demande est refus�e avec une indication de restauration officielle Steam. Aucun r�tablissement forc� n'est effectu�.

## Koto Edition
- V�rifie en lecture seule l'identit� de l'ex�cutable avant d'activer Koto.
- Conserve le HUD FPS/ping, les r�glages vid�o r�versibles et les diagnostics existants.
- Restaure les r�glages et retire l'addon Koto reconnu � la sortie normale du jeu. Le launcher reste ouvert pendant la session. Apr�s arr�t forc� ou panne du launcher, utiliser Jeu de base pour effectuer cette restauration.
- Interdit le changement de mode pendant un lancement en cours ou un jeu actif.

## Limites et validation
- Ce candidat **ne r�sout pas encore le crash de profil Steam** : l'ancien patch qui �crit dans le fichier commercial n'est pas int�gr�. La correction sans alt�ration de l'installation originale doit �tre valid�e s�par�ment avant de pr�tendre r�soudre le crash.
- ReShade tiers et ses propres effets restent inchang�s ; le retrait concerne uniquement KotoHud.addon64 connu.
- FPS/ping conserv�s ; pas de rollback r�seau. L'addon natif de 0.9.1 n'a pas �t� recompil�.
- 34 tests unitaires ex�cut�s sous Windows et test de l'interface � deux r�solutions. Ils ne constituent pas une validation du combat en ligne ni des signatures de mise � jour.
- Candidat isol�, installation stable/manifest sign� inchang�s. Ne jamais publier une mise � jour stable non sign�e. La cl� priv�e reste sur le PC propri�taire.
