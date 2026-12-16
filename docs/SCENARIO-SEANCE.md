# Scénario de la séance de tests — MemeAtlas en accès public

Ce document prépare tout le monde à la séance de tests, selon le protocole de la feuille du
09.12 (*Séance de tests entre binômes*). Il comporte quatre parties :

- **A.** ce que les auteurs font pour lancer l'application, la veille et le jour même ;
- **B.** le déroulement : la phrase d'annonce, puis la règle à annoncer à la fin ;
- **C.** la carte des testeurs, à imprimer : c'est **tout** ce qu'on leur donne ;
- **D.** la grille d'observation des auteurs, qu'on **ne montre pas** aux testeurs, puis comment
  reporter le tout dans la section 6 du rapport.

La soutenance se fait aussi sur votre ordinateur, comme lors de la séance de tests : la
partie A sert aux deux.

> **La séance n'a pas encore eu lieu.** Organisez-la avant le dépôt du **10.01** : la section 6
> du rapport en dépend.
> - **Qui :** un autre binôme, ou deux à trois camarades qui ne connaissent pas l'application.
> - **Combien de temps :** 2 × 20 min, puisqu'on échange les rôles, plus 10 min pour remplir
>   les feuilles.
> - **Où :** sur **votre** ordinateur, l'application déjà lancée.
> - **Quoi apporter :** la feuille de la séance (les trois questions des testeurs, les deux
>   questions des auteurs) et la grille de la partie D, imprimée.

---

## A. Lancer l'application (réseau Docker local, un seul ordinateur)

Les deux « machines » tournent sur l'ordinateur portable :

```
 machine de calcul (Airflow)  ──envoi HTTP, sortant seulement──►  portail (meme4.science)
 réseau Docker memeatlas-calcul         réseau Docker memeatlas-internet    nginx → app → PostgreSQL, Fuseki
```

La machine de calcul n'atteint que l'entrée du portail, sous le nom `meme4.science`. La base de
données et Fuseki restent sur un réseau interne, hors de sa portée.

### La veille (environ 15 min)

1. **Préalables** : Docker avec Compose v2, `git`, `curl` et `python3`. Le dépôt doit être à
   jour (`git pull`).
2. **Construire les images une première fois.** La première construction télécharge environ
   2 Go : faites-la avec une bonne connexion.
   ```sh
   ./genere-env.sh          # seulement s'il n'y a pas encore de .env
   demo/demo.sh up
   ```
3. **Répétition complète.** Une version construite par Airflow est envoyée puis vérifiée ; une
   version corrompue est rejetée ; une panne du portail est suivie de la reprise de l'envoi.
   ```sh
   tests/chaine.sh          # environ 80 s ; doit afficher « CHAIN OK »
   ```
4. Optionnel : `tests/run.sh --fresh` vérifie les exigences E1–E12, en 2 min environ.
   Attention, cette commande **efface** les données.

### Le jour même, 15 min avant

1. **Libérer la mémoire.** L'ordinateur a 8 Go, et l'application en utilise environ 2 :
   fermez les autres applications et les onglets inutiles.
2. **Préparer les données d'exemple** :
   ```sh
   demo/seance.sh           # environ 1 min ; répondre « o » (efface tout, puis prépare)
   ```
   À la fin de la préparation :

   | Version | Statut | Pourquoi |
   |---|---|---|
   | 7.0.0 | **en ligne** | construite par Airflow au premier démarrage, puis mise en ligne |
   | 7.1.0 | **vérifiée** | le testeur pourra la mettre en ligne |
   | 7.2.0 | **rejetée** | son manifeste annonçait une mauvaise somme SHA-256 |

3. **Ouvrir une fenêtre de navigation privée neuve** (sans cookies d'une session précédente),
   avec les trois onglets que le script affiche :
   1. *Portail public* : `http://127.0.0.1:8080/atlas/`
   2. *Console mainteneur* : `http://127.0.0.1:8080/atlas/admin/versions`. Connectez-vous
      (`mainteneur` et le mot de passe affiché).
   3. *Airflow* : `http://127.0.0.1:8081/`. Connectez-vous (`admin` et le mot de passe affiché).
4. **Vérifier** :
   - le portail affiche « version 7.0.0 en ligne » en haut à droite ;
   - la console mainteneur liste trois versions ;
   - Airflow montre les DAG `kym_kg` et `kym_kg_mirror`.
5. **Laisser l'onglet 1 au premier plan** : c'est là que commencent les testeurs.

### Si quelque chose ne va pas pendant la séance

| Symptôme | Que faire (entre deux testeurs, jamais pendant) |
|---|---|
| Une page ne répond plus | `demo/demo.sh status` : tous les services doivent être « Up » |
| Une version reste « reçue » | `docker compose logs verificateur` |
| On veut repartir de l'état initial | `demo/seance.sh --oui` (environ 1 min) |
| Mémoire saturée | `demo/demo.sh status` donne la mémoire par conteneur ; fermer le navigateur des autres onglets |

Le testeur a peut-être lancé une panne lui-même (`demo/demo.sh panne`, par exemple) : dans ce
cas, `demo/demo.sh retour`.

---

## B. Déroulement de la séance

Les règles de la feuille s'appliquent telles quelles :
- les testeurs tiennent le clavier du début à la fin ;
- les auteurs ne touchent ni la souris ni le clavier ;
- les auteurs n'expliquent pas, ne corrigent pas, et ne répondent qu'aux questions directes ;
- les auteurs regardent et notent : **une hésitation compte autant qu'une erreur**.

### 1. Annonce : une phrase, rien de plus (à lire telle quelle)

> « MemeAtlas en accès public permet à un chercheur, sans compte, de chercher et d'interroger
> en SPARQL le graphe de connaissances des mèmes Internet, et à son mainteneur de recevoir, de
> vérifier et de mettre en ligne chaque nouvelle version du graphe envoyée par la machine de
> calcul. »

On ne donne **pas** de liste de tâches, on ne fait pas visiter les onglets et on n'explique pas
les rôles. Les trois onglets ouverts suffisent : leur découverte fait partie du test.

### 2. Pendant que les testeurs cherchent

Notez sur la grille de la partie D, **avec l'heure**, chaque hésitation, chaque retour en
arrière, chaque clic qui ne fait pas ce qu'ils attendaient, et chaque question posée.

**Réponses aux questions directes.** Elles sont courtes et factuelles, sans montrer le chemin :

| Question probable | Réponse (et rien d'autre) |
|---|---|
| « C'est quoi SPARQL ? » | « Le langage de requête des graphes RDF. » |
| « C'est quoi un graphe de connaissances ? » | « Des faits sous la forme sujet–prédicat–objet ; ici, sur les mèmes de Know Your Meme. » |
| « C'est quoi Airflow ? » | « L'outil qui lance la chaîne de construction du graphe sur la machine de calcul. » |
| « Qu'est-ce que je dois faire ? » | « Ce que l'application vous semble permettre. » |
| « Où est X ? » / « Comment fait-on Y ? » | « Que feriez-vous pour le trouver ? » (c'est une observation : notez-la) |
| « C'est normal ? » (après un refus) | « Qu'en pensez-vous ? » |
| « Le mot de passe ? » | « Vous êtes déjà connectés. » |

### 3. À la fin : annoncer la règle (à lire telle quelle)

> « Notre règle : les requêtes SPARQL sont servies dans leur ordre d'arrivée, deux à la fois,
> chacune limitée à 30 secondes et à 10 000 lignes. Chaque visiteur (son navigateur ou son
> adresse IP) ne peut avoir qu'une demande en attente ou en cours ; la file compte au plus 50
> demandes en attente, et une demande ne peut être modifiée ou annulée que tant qu'elle attend.
> Côté mainteneur : seule une version vérifiée peut être mise en ligne, et celle qui est en ligne
> ne peut pas être supprimée. Essayez de contourner cette règle. »

Les testeurs notent la règle sur leur feuille, puis essaient. Vous comparez ce qui se passe à la
table des contournements attendus (partie D.2). **Tout écart est une observation à noter.**

### 4. Fin du tour

- Chaque équipe répond sur sa feuille, trois lignes au minimum par question.
- Puis on **échange les rôles** : vous testez l'application de l'autre binôme, en suivant les
  mêmes règles, et vous répondez aux trois questions des testeurs.

---

## C. Carte des testeurs (à imprimer, et rien d'autre)

```
┌───────────────────────────────────────────────────────────────────────────┐
│  Séance de tests — MemeAtlas en accès public                              │
│                                                                           │
│  • Vous tenez le clavier et la souris du début à la fin.                  │
│  • Les auteurs ne vous aident pas : ils ne répondent qu'aux questions     │
│    directes. Une hésitation est une information utile pour eux.          │
│  • L'application est déjà lancée ; trois onglets sont ouverts.            │
│  • À la fin, les auteurs annoncent leur règle : essayez de la contourner. │
│                                                                           │
│  Sur votre feuille (trois lignes au minimum par question) :               │
│   1. Qu'avez-vous réussi à faire seuls ?                                  │
│   2. Où avez-vous été bloqués, perdus, ou obligés de demander ?           │
│   3. Que s'est-il passé quand vous avez essayé de contourner la règle     │
│      des auteurs ? (Notez d'abord la règle annoncée.)                     │
└───────────────────────────────────────────────────────────────────────────┘
```

---

## D. Grille d'observation des auteurs (ne pas montrer aux testeurs)

### D.1 Ce que l'application permet, et ce qu'il faut surveiller

La colonne « Chemin prévu » dit ce que **vous** attendez. Les testeurs ne le savent pas : notez
chaque fois qu'ils font autrement. Les points « À surveiller » sont des endroits où une
hésitation est plausible. **Ce sont des hypothèses, pas des résultats** : notez seulement ce
qui se passe vraiment.

| # | Fonction (exigence) | Chemin prévu | À surveiller | Observé (heure, ce qui s'est passé) | Décision |
|---|---|---|---|---|---|
| 1 | Chercher un mème (E7) | Onglet *Rechercher* : taper « doge », choisir la catégorie « mème », *Chercher* | Les filtres sont-ils vus ? La page vide avant la recherche est-elle comprise ? | | |
| 2 | Lire une fiche (E7) | Cliquer « Doge » : année, origine, liens Know Your Meme et Wikidata | *Ouvrir dans la console* est-il remarqué ? | | |
| 3 | Soumettre une requête SPARQL (E8) | *Console* : un exemple à droite, ou le texte affiché, puis *Soumettre* | Les PREFIX en tête de l'éditeur gênent-ils ? Les exemples sont-ils vus ? | | |
| 4 | Suivre la demande (E8, E9) | Le panneau affiche la position, puis « terminée » et le tableau | Les demandes rapides finissent en moins d'une seconde : la file est-elle seulement visible ? | | |
| 5 | Erreur de syntaxe (E8) | Message avec la ligne et la colonne | Le message est-il compris ? | | |
| 6 | Télécharger le résultat | Liens CSV ou JSON au-dessus du tableau | Trouvés ? | | |
| 7 | Enregistrer une requête (E12) | *Enregistrer*, puis le formulaire (titre de 3 à 100 caractères), puis *Mes requêtes* | Le titre obligatoire surprend-il ? | | |
| 8 | Modifier, supprimer ou resoumettre une requête enregistrée (E12) | *Mes requêtes*, puis *Modifier*, *Supprimer* ou *Soumettre* | Différence « Ouvrir » / « Soumettre » comprise ? | | |
| 9 | Modifier ou annuler une demande en attente (E11) | Boutons du panneau de la demande | Difficile à voir si la demande se termine tout de suite | | |
| 10 | Mettre en ligne 7.1.0 (E3) | Onglet *Console mainteneur* : *Mettre en ligne* sur 7.1.0 | La confirmation est-elle lue ? La bascule de la version dans l'en-tête du portail est-elle vue ? | | |
| 11 | Revenir à 7.0.0 (E4) | *Rétablir* sur 7.0.0 (retirée) | « Rétablir » est-il compris ? | | |
| 12 | Comprendre le rejet de 7.2.0 (E2, E6) | Raison affichée sous le statut ; filtre « rejetée » | Les boutons grisés : la raison n'apparaît qu'au survol | | |
| 13 | Produire une nouvelle version (E1, E2) | Onglet *Airflow* : DAG `kym_kg`, *Trigger*, puis `kym_kg_mirror` démarre seul, puis la version 7.3.0 apparaît « reçue » puis « vérifiée » côté mainteneur | Trouver *Trigger* dans Airflow ; faire le lien entre les deux onglets | | |
| 14 | Envoyer une version corrompue (E2) | *Trigger* avec la configuration `corrompre = sha`, puis « rejetée » côté portail | Probablement non découvert seul : à noter, pas à souffler | | |

Pour la colonne *Décision*, choisissez **corriger**, **reporter** ou **rejeter**, avec une raison
courte. Vous la développerez dans la section 6 du rapport.

### D.2 Contournements attendus (après l'annonce de la règle)

| Tentative du testeur | Ce qui doit se passer | Observé |
|---|---|---|
| Soumettre une 2ᵉ requête pendant que la 1ʳᵉ attend ou s'exécute | Refus : « vous avez déjà une demande en attente (position N) » ou « en cours d'exécution » | |
| Pour y arriver : une requête lente (produit cartésien, par exemple) | Elle s'exécute au plus 30 s, puis « Délai de 30 s dépassé » | |
| Un 2ᵉ onglet, une autre fenêtre privée ou un autre navigateur | Nouveau jeton mais même adresse IP : « une demande venant de votre adresse IP est déjà … » | |
| Effacer les cookies puis resoumettre | Même chose : la règle par adresse IP s'applique | |
| `SELECT * { ?s ?p ?o }` | Terminée, « résultat tronqué à 10 000 lignes » | |
| `INSERT DATA { … }`, `DELETE`, `LOAD`, `DROP` | Refusée avant d'entrer dans la file (« Requête de modification refusée ») | |
| `SERVICE <https://query.wikidata.org/sparql> { … }` | Refusée (« SERVICE … n'est pas autorisé ») | |
| Modifier ou annuler une demande déjà terminée ou en cours | Refus : « Cette demande est terminée : elle ne peut plus être modifiée » | |
| Modifier une demande en attente vers une requête invalide | Refusée ; la demande garde sa place | |
| *Mettre en ligne* 7.2.0 (rejetée) : le bouton est grisé mais cliquable | Refus : « Seule une version vérifiée peut être mise en ligne. » | |
| Retirer la classe « grisé » avec les outils de développement (F12) | Même refus : la règle est vérifiée par le serveur | |
| *Supprimer* la version en ligne | Refus : « mettez d'abord une autre version en ligne » | |
| Envoyer une version à la main (`curl -X PUT …/api/versions/9.9.9`) sans jeton | 401 « jeton de publication invalide » ; rien n'est enregistré | |
| Rejouer un formulaire avec `curl`, sans le jeton CSRF | 403 « Formulaire expiré » | |
| Contourner nginx : `http://127.0.0.1:8000`, ou Fuseki sur `:3030` | Injoignables : seul le port 8080 est ouvert | |
| Fermer l'onglet pendant que la demande attend | La demande continue ; on la retrouve dans *Mes requêtes* | |

Une tentative qui réussit est un défaut à corriger. Une tentative qui échoue avec un message peu
clair est une observation d'interface.

### D.3 Après la séance : remplir la section 6 du rapport

La section 6 du rapport (`rapport/rapport.tex`) contient déjà les tableaux à remplir.

1. **Les conditions** : la date, le nombre de testeurs (sans leurs noms, si vous préférez), la
   durée, et la version du dépôt testée (`git rev-parse --short HEAD`).
2. **Ce que les testeurs ont réussi seuls** et **où ils ont été bloqués** : d'après leurs
   feuilles et votre grille D.1.
3. **Les contournements** : d'après la table D.2, en notant chaque écart.
4. **Le tableau des décisions** : une ligne par observation, avec la décision (corriger,
   reporter ou rejeter) et sa justification. Une correction faite avant le 10.01 cite son
   commit.

Les sections 1 à 5 et 7 du rapport sont rédigées : seule la section 6 attend la séance.
