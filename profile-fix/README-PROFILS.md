# SCO — Correctif expérimental du crash des profils Steam

## Ce que les événements confirment

Le décalage de crash fourni par Windows, 0x10BAD24, correspond à la seconde lecture de 16 octets dans le NSUNSC.exe étudié. La fonction utilise SteamFriends017 / GetFriendPersonaName puis copie 32 octets sans tenir compte de la fin de la chaîne. Le correctif remplace cette copie par une lecture qui s'arrête au premier octet nul ou à 32 octets, puis complète la destination par des zéros.

Le journal d'événements ne révèle pas le pseudo ni le SteamID. Il identifie l'instruction, pas le contenu du pointeur. Le correctif vise le dépassement d'une chaîne courte valide ; il ne rend pas un pointeur déjà invalide accessible et ne prétend pas résoudre tous les crashes 0xC0000005.

## Installation — jeu fermé

1. Extraire entièrement le ZIP dans un nouveau dossier, en dehors du dossier du jeu.
2. Ouvrir **SCO-Reparer-Profils.exe**. Windows demande les droits nécessaires pour écrire dans Program Files.
3. Vérifier le chemin vers le NSUNSC.exe de l'installation Steam.
4. Cliquer sur **Appliquer avec sauvegarde**. Ce bouton modifie réellement l'exécutable du jeu.
5. Lancer d'abord le jeu depuis Steam pour vérifier le démarrage, puis reproduire le salon qui plantait.
6. Pour conserver le ping dans Koto, utiliser **SCO-KOTO-Profils.exe**, le launcher 0.9.1 adapté aux deux empreintes du jeu. L'ancien lecteur de ping refuse l'empreinte modifiée.

Ne pas lancer les deux launchers Koto en même temps. Le launcher compatible conserve le module HUD corrigé de la 0.9.1, sans recompilation native ni changement du focus ou du netcode.

## Restauration

Jeu fermé : rouvrir SCO-Reparer-Profils.exe et cliquer **Restaurer l’original**. La sauvegarde complète est NSUNSC.exe.sco-profile-original.bak, à côté du jeu. Ne pas la supprimer avant validation. La vérification des fichiers Steam permet aussi de remettre le fichier officiel et retire ce correctif.

L'outil refuse les autres versions, une sauvegarde incohérente, un jeu en cours d'exécution ou une modification concurrente du fichier. Il ne distribue pas l'exécutable commercial : il applique localement une transformation vérifiée sur l'exemplaire installé.

## Portée et limites

- Version de test : nécessite une validation réelle dans le jeu sur le PC affecté.
- Aucun changement des paquets, du tampon réseau, des sauvegardes ou des fichiers CPK.
- Aucune mise à jour automatique du canal stable ; les clés de signature restent inchangées.
- Le jeu doit rester compatible avec le fichier modifié ; le démarrage Steam et la reproduction en salon ne peuvent pas être testés par cette compilation.
- Une mise à jour Steam peut remettre ou changer l'exécutable. L'outil ne force jamais un correctif sur une nouvelle empreinte.
- Si un crash revient : garder le nouveau décalage et le dump. Le même code d'exception à une autre adresse peut avoir une cause différente.

## Empreintes prises en charge

Original : cecf0405b5ac00b9b9c95e8ff594bde5f8543413b6308f74991c701218b20d1e
Corrigé : 0bbe3eb335bf5593bbc4d6d522495f06603e363b13413f20629ff85b3f8e7be0
Taille : 38 092 288 octets, identique après correction.

## Détails pour revue

Le manifeste décrit les deux seules plages remplacées :
- le corps de fin de la fonction à RVA 0x10BAD19 : 39 octets, incluant le padding jusqu'à 0x10BAD40 ;
- l'adresse de fin de la fonction dans .pdata : de 0x10BAD36 à 0x10BAD40. Le début, l'information de déroulement et la fonction suivante sont conservés.

La routine utilise uniquement des registres volatils et RDI, déjà sauvegardé par le prologue original. Elle conserve le retour RAX et restaure RBX/RDI avec l'épilogue d'origine. Elle ne modifie pas la pile au milieu du corps. RCX contient la limite de 32 octets ; LOOPNE décrémente le compteur et s'arrête sur le terminateur. REP STOSB complète les octets restants par des zéros, puis écrit le terminateur du tampon de 33 octets. La convention Windows x64 impose un drapeau de direction à zéro.

Tests : copie courte avec 1 à 32 octets accessibles devant PAGE_NOACCESS ; 32 octets sans terminateur ; UTF-8 ; sentinelles de destination et valeur de retour ; reproduction isolée de l'ancienne violation d'accès ; sauvegarde, refus de version, restauration et courses de modification. Ce sont des tests de la copie et de l'outil, pas une validation complète du jeu.
