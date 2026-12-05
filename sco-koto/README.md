# SCO KOTO EDITION 0.9.0

Sources et addon Windows du HUD v2, diagnostics et focus expérimental.

- [Télécharger les sources](../releases/SCO-KOTO-0.9.0-Sources.zip)
- [Compilation Windows](https://github.com/senjuchiwa974-hub/ultimate-revolution-updates/actions)
- [Version candidate](https://github.com/senjuchiwa974-hub/ultimate-revolution-updates/releases/tag/sco-koto-v0.9.0)

Le workflow compile et teste sous Windows puis publie un candidat **non signé**, sans modifier le canal automatique existant.

## Activer la mise à jour automatique

La clé `sco-ed25519.pem` doit rester sur le PC de son propriétaire. Ne pas la committer ni la joindre à une release.

Après la compilation GitHub, extraire les sources et lancer localement :

```bat
Publier-MiseAJour.cmd "C:\chemin\sco-ed25519.pem"
```

Cette commande nécessite Python avec les dépendances du projet et GitHub CLI déjà connecté. Elle vérifie la clé, télécharge le paquet Windows candidat, signe le manifeste, publie le paquet versionné puis active le canal `sco-koto-stable` en dernier.

Le retard des commandes reste indisponible tant qu'il n'est pas instrumenté. Aucun rollback réseau n'est ajouté. Le comportement en combat des options de focus et de souris doit encore être validé sur le PC de jeu.
