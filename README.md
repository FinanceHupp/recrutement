# MATCHUPP 2.0 — Application de gestion des recrutements

Application web complète (type ATS léger) pour gérer un process de recrutement :

- **Annonces (offres d'emploi)** — création en deux modes uniquement :
  1. **Dépôt d'un document fiche de poste** (PDF/DOCX/TXT) : le texte est extrait automatiquement et pré-rempli ;
  2. **Génération par l'IA** à partir des éléments communiqués par le client, complétée par les connaissances du poste (missions, profil, compétences, avantages types) — via l'API Mistral si `MISTRAL_API_KEY` est définie, sinon via un modèle structuré local.
  Puis liste et suppression des annonces.
- **Candidatures** : enregistrement d'un candidat rattaché à une offre (nom, email, téléphone, CV/motivations), avec validation de l'email.
- **Pipeline de recrutement** en 6 étapes : Candidature reçue → Présélection → Entretien → Offre envoyée → Embauché, plus Rejeté (étapes terminales). Chaque changement est journalisé avec date et commentaire.
- **Fiche candidat** : changement d'étape, historique complet du process, suppression.
- **Tableau de bord** : statistiques (offres ouvertes, candidatures, process en cours, embauches, répartition par étape) et candidatures récentes.
- **API JSON** : `GET /api/stats`, `GET /api/candidats` et `GET /api/pertinence`.
- **CVthèque avec import de fichiers** : importez des CV en PDF, DOCX, TXT/MD (extraction automatique du texte, 100 % Python) ou images JPG/PNG (fichier conservé, texte à compléter). Les fichiers originaux restent téléchargeables.
- **Glisser-déposer en masse, 100 % automatique** : déposez vos CV dans la zone prévue et l'import démarre immédiatement (aucun bouton, aucune annonce requise — jusqu'à 10 Mo par fichier). Un candidat est créé par fichier, avec le nom déduit du nom de fichier, et rattaché à l'espace interne « CVthèque (sans annonce) ».
- **Recherche en langage naturel** : barre de recherche façon assistant — les profils cités proviennent uniquement de vos données.
- **Interface MATCHUPP 2.0** : sidebar sombre, bandeau « temps gagné », carte « Le point du jour ».
- **Sélection intelligente des CV (IA)** : onglet « 🎯 Pertinence IA » qui compare **tous les CV de la CVthèque** à chaque annonce (y compris les profils à 0 %), les score (0–100 %) et les classe, avec les mots-clés correspondants et l'annonce d'origine. Un bouton permet de passer un CV en présélection, ce qui le rattache automatiquement à l'annonce concernée.

Le scoring fonctionne **hors ligne** par défaut (analyse de mots-clés en Python pur, aucune dépendance). Si la variable d'environnement `MISTRAL_API_KEY` est définie, l'évaluation est confiée à l'API Mistral (bascule automatique sur le mode local en cas d'erreur).

## Prérequis

Python 3.10+ uniquement — aucune dépendance externe (serveur `http.server` + base SQLite embarquée).

## Lancement

```bash
cd recrutement
python3 app.py
```

Puis ouvrir http://127.0.0.1:8000 dans un navigateur. Les données sont stockées dans `recrutement.db` (créé automatiquement).

## Mise en ligne (à faire de votre côté)

L'application écoute sur `127.0.0.1:8000` (boucle locale uniquement). Pour la rendre accessible en ligne, déployez-la vous-même sur un hébergeur acceptant Python, par exemple :

- **Render / Railway / Fly.io** : déployer ce dossier, lancer `python3 app.py` (adapter `PORT` via variable d'environnement si l'hébergeur l'impose).
- **VPS (OVH, Hetzner, etc.)** : lancer le script derrière un reverse proxy (nginx) en service systemd.

Conseil : protéger l'accès par une authentification (HTTP basic via le reverse proxy, ou ajouter un module de login) avant toute mise en ligne, car l'application ne gère pas les comptes utilisateurs.
