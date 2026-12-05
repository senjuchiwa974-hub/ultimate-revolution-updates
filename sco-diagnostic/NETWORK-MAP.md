# Cartographie expérimentale — lecture seule

Exécutable : NSUNSC.exe, SHA256 cecf0405b5ac00b9b9c95e8ff594bde5f8543413b6308f74991c701218b20d1e. Toutes les adresses ci-dessous sont des RVA ajoutées à la base réelle du module (ASLR). Aucune de ces données n'est encore validée dans un combat sur Windows.

## Identité de l'objet

La fonction RVA 0x8a2850 contient :
- 0x8a2b5f : appel du constructeur 0x10f0ea0, allocation 0x280 octets ;
- 0x8a2b6c : stockage du résultat dans le global RVA 0x21c4ff0 ;
- 0x8a2b73–0x8a2b80 : objet+0x100 = gestionnaire réseau+0x108 ;
- 0x8a2b87–0x8a2b9c : objet+0x108 = pointeur participants lu à gestionnaire+0xf8.

Le gestionnaire réseau est le global RVA 0x21c29c0 déjà utilisé par le lecteur RTT.
Le constructeur initialise objet+0x60 à base+0x17765c8 et objet+0x128 à base+0x1b7da48. Ce sont deux sous-objets, pas la table virtuelle principale de ccNetFreeBattleSync. La sonde vérifie les deux.

## Champs candidats lus

| Emplacement | Observation statique | Interprétation à vérifier |
| --- | --- | --- |
| objet+0x28 | terme ajouté au calcul réseau | marge supplémentaire |
| objet+0x2c | calcul RTT avec borne 2–16 stocké ici (0x10f36f4) | budget réseau |
| objet+0x30 | index utilisé pour les données du joueur ; -1 dans le chemin spectateur | côté local |
| objet+0x40 | incrémenté après succès de 0x10ed760 dans 0x10f1a80 | indice de capture des entrées |
| objet+0x48 | incrémenté si l'indice +0x4 du buffer n'avance pas ; sinon remis à zéro | ticks consécutifs d'attente |
| objet+0x4c | garde contrôlant le traitement de combat | actif/démarré |
| objet+0x50 | 1 si le buffer n'a pas avancé, 0 sinon | attente courante |
| objet+0x100 | buffer à gestionnaire+0x108 | référence buffer partagé |
| buffer+0x0 | borne des frames disponibles calculée dans 0x10ed7c0 | frame confirmée |
| buffer+0x4 | avancée dans 0x10ed760 si des données sont disponibles | frame consommée |
| objet+0x124 | 0 dans le traitement normal ; 1/2 lors d'erreurs/fin | état d'erreur |
| objet+0x260 | chemin spécial neutralisant certains constats d'attente | état spécial brut |
| objet+0x264 | 2 dans le constructeur, lié aux données par frame | nombre d'entrées par frame |
| objet+0x26c | paramètre fourni par gestionnaire+0x50 au constructeur | RTT initial candidat |

Pas de cumul des ticks échantillonnés : leur somme compterait plusieurs fois la même attente. Les échantillons ne permettent pas de compter tous les blocages. Les indices ne sont pas utilisés pour fabriquer un délai de commande.

## Calcul RTT

RVA 0x10f16e0–0x10f1786 : logs « rtt » puis « adjusted rtt », ajout de la division entière du RTT par 4, conversion à l'aide de 1000 / un champ de fréquence, ajout objet+0x28+1, borne 2–16. Des séquences équivalentes sont intégrées à d'autres fonctions (optimisation/inlining). Le float lu à RVA 0x176c474 vaut 1000.0. Aucun changement de cette formule dans ce travail.

## À cartographier ensuite

ResendCount et ResendRequestCount sont présents dans l'en-tête CSV de debug, mais leurs emplacements de stockage ne sont pas établis. La présence d'un en-tête ne justifie pas de lire des offsets supposés. Il faut relier les chemins de retransmission à leurs compteurs avant d'afficher une mesure.

## Validation sur les deux PC

Comparer l'avancement des indices et l'attente pendant un combat normal, un ralentissement signalé et un Alt+Tab. Vérifier la disparition des lectures en quittant le combat, le refus du mode spectateur et l'absence de coût notable du capteur. Ne changer le budget qu'après validation, avec contrôle des deux clients et comparaison des blocages/désynchronisations.
