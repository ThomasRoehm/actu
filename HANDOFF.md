# Reprise dans Codex Cloud

État de référence : 27 octobre 2026. Les fichiers de configuration et les dernières demandes de l’utilisateur font autorité si ce document devient ancien.

## Projet

- Dépôt : `ThomasRoehm/actu`, branche de production `main`.
- Application : https://thomasroehm.github.io/actu/
- Le site est hébergé sur GitHub Pages. Codex Cloud sert à développer, pas à héberger le site ni à remplacer la collecte.
- Le dépôt, l’application et la sélection de mangas sont publics. L’utilisateur a décidé de les laisser ainsi pour l’instant, sans changer son pseudonyme GitHub.
- cron-job.org déclenche le workflow GitHub toutes les 10 minutes ; aucun compte Cloudflare n’est configuré. Le jeton est géré dans cron-job.org, jamais dans le dépôt.

## État fonctionnel

- 12 sources d’actualités configurées dans `sources.json` et 27 séries dans `mangas.json`.
- Catégories BD / Sport / Tech, dans cet ordre. Tech est sélectionné par défaut ; les onglets Tout et Local et le sélecteur Fr / Us ont été supprimés.
- Tech et Sport : articles des dernières 48 heures.
- Bouletcorp : dernière publication conservée quelle que soit sa date.
- Dates des mangas : si la date source est postérieure à la première observation du chapitre (`firstSeenAt`), afficher le jour local de cette observation et l’utiliser pour le tri et le compteur BD. La date source reste conservée ; une date inconnue reste inconnue. Pour les anciennes données, la dernière observation réussie sert de repli avant migration.
- Comix, MangaDex et OTL : dernier chapitre disponible de chaque série, avec date si connue ; les mangas restent visibles dans BD, mélangés aux autres publications et triés par date, sans regroupement par jour. Les dates inconnues sont affichées en dernier.
- MangaDex utilise le flux officiel des chapitres anglais hébergés sur place, avec un lien vers la fiche de la série. Les numéros Comix enregistrés servent de seuil lors du changement de source.
- Next, Microsoft Blog, Macworld, TechCrunch, Digital Minimalist et NFL ont été retirés sur demande. Windows Experience Blog a également été retiré sur demande après des refus d’accès HTTP 403 depuis GitHub Actions. Les sources d’actualités restantes sont françaises.
- Mangas retirés : Amano Megumi wa Suki Darake! et The Monstrous New Life of the Fallen Empire's Recruit.
- 01net, Apple Newsroom, Frandroid, BeBasket, The Verge, Maliki, NBA, Actu.fr Grand Bourgtheroulde et Le Monde ont été retirés sur demande : ne pas les réintroduire. Du code et des icônes historiques peuvent subsister sans être utilisés.

Korben utilise le flux complet officiel `https://korben.info/feedfull`, recommandé sur sa page `/flux-rss/`. Le flux `/feed` (également accessible via `/feed.xml`) est limité aux articles « Techos » et omet les publications grand public récentes. La fenêtre de conservation reste de 48 heures.

## Dernières décisions d’interface

- L’onglet Scores (NBA, NFL, Élite 2) et sa collecte ont été supprimés sur demande. Ne pas les réintroduire sans nouvelle demande.

- Vue dérivée partagée en mémoire : tris et compteurs réutilisés entre rendus, invalidation aux changements de données, à minuit local et aux publications/expirations exactes. Les tests couvrent une expiration et une arrivée simultanées avec un nombre d’articles inchangé.

- Actualisation : erreurs de chargement des actualités et mangas indépendantes ; une réussite partielle ne masque pas l’autre erreur. Position de lecture et focus préservés lors des mises à jour automatiques, sans suivi persistant. Tests navigateur optionnels dans `tests/refresh.test.cjs`.

- Contrôles WebKit : cibles tactiles de 44 px, en-tête de Sources visible pendant le défilement, fermeture extérieure native avec repli gestuel pour les anciens Safari. Marges haut/bas adaptées aux zones de sécurité. WebKit automatisé opérationnel via outils temporaires ; appareil Apple réel encore à vérifier.

- Audit Modern Web Guidance : polices de secours WOFF2 complètes (57 % plus légères), contraste des onglets corrigé, tailles de texte en rem et mise en page testée à 200 %. La taille par défaut des titres reste de 12 px. Voir `AUDIT.md` pour les mesures et limites.

- Interface simplifiée : navigation segmentée BD / Sport / Tech, palette claire/sombre et horaires alignés à droite. Menu Sources rendu à l’ouverture ; listes réutilisées quand les données ne changent pas. Données revalidées via le cache HTTP sans paramètre aléatoire ; rechargement toutes les 5 minutes conservé. Politique Trusted Types activée quand le navigateur la prend en charge, sans politique HTML autorisée.

- Menu Sources : aucun paragraphe explicatif au-dessus ou en dessous de la liste.

- Police : SF Mono Terminal / SF Mono si installée sur l’appareil ; DejaVu Sans Mono en secours, versions normale et grasse au format WOFF2 hébergées dans `fonts/` avec leur licence, sans service externe. Aucun fichier SF Mono n’est distribué avec le site.

- Page sans titre introductif ni champ de recherche. Le titre du navigateur et le nom de l’application sont « Actualités ».
- Titres des articles à 12 px sur mobile et ordinateur.
- Lignes compactes : espacement vertical réduit, titres toujours limités à deux lignes.
- Chaque onglet affiche le nombre de publications du jour (date locale). BD ajoute les chapitres dont la date connue est aujourd’hui ; les dates inconnues et publications anciennes ne sont pas comptées.
- Logo : trois lignes blanches arrondies et un point bleu sur fond sombre, dans `icon.svg`.
- Aucun bouton pour rafraîchir ou synchroniser : l’ancien bouton créait une confusion avec le déclenchement d’une collecte.
- Aucun compteur de résultats sous le menu.
- Aucun titre « Mangas · derniers chapitres » ni texte explicatif « Sans limite de date… » dans BD, ni ligne de texte en pied de page. Les messages de chargement et d’erreur restent affichés si nécessaire.
- Le temps depuis la collecte figure à côté du titre « Sources », avec « 0 min » pendant la première minute.
- Le menu flottant se masque en descendant et revient en remontant. Un changement de rubrique ramène en haut de liste.
- Chaque article s’ouvre sur son site d’origine ; aucun contenu complet n’est stocké.
- Liste sur mobile et ordinateur : icône, nom du site et heure sur la première ligne ; titre en dessous sur toute la largeur, limité à deux lignes. La même disposition s’applique aux mangas avec leur date.

## Automatisation actuelle

- cron-job.org : appel de workflow_dispatch toutes les 10 minutes, testé avec succès par l’utilisateur. Le schedule GitHub a été supprimé pour éviter les doublons. Les déclenchements sur push de `main` et manuels restent disponibles.
- Le déclenchement est externe, mais l’exécution et la publication restent sur GitHub Actions ; une attente des runners et des retards de publication restent possibles.
- Les scripts testent les données, collectent, fusionnent les résultats persistants, puis publient le site.
- Les mangas sont revérifiés au plus une fois toutes les 30 minutes par série, même si le workflow est lancé plus souvent.
- Les deux fichiers JSON de données sont commités par le bot GitHub. Prévoir ces mises à jour concurrentes lors de l’intégration des changements.

## Environnement de travail conseillé

- Python 3.12 correspond à la CI ; le code vise Python 3.9 ou supérieur.
- Pas de `pip install` ni de `npm install` nécessaire pour le projet.
- Node peut servir à `node --check app.js`. Un navigateur peut servir aux vérifications visuelles.
- Vérification initiale sans réseau : `python3 -m unittest discover -s tests -v` (15 tests à la date de cette reprise).
- Pour des tests de collecte réelle, autoriser uniquement les destinations nécessaires aux sources et leurs redirections légitimes. Ne pas ajouter de secrets au dépôt pour obtenir l’accès réseau.
- Les tests visuels ponctuels utilisés sur le Mac précédent ne font pas partie du dépôt ; ne pas dépendre de chemins `/Users/...` ni d’un profil de navigateur local existant.

## Première tâche suggérée

Lire `AGENTS.md`, `README.md` et ce document. Vérifier l’état du dépôt et exécuter les tests hors réseau. Résumer l’architecture et signaler les éventuels obstacles de l’environnement cloud, sans changer le comportement ni publier de modification tant qu’une nouvelle demande n’a pas été donnée.

Le fil de conversation précédent n’est pas nécessaire pour travailler sur le code ; ces fichiers résument les choix utiles. Ils ne remplacent pas les futures instructions de l’utilisateur.
