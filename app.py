#!/usr/bin/env python3
"""Application de gestion des recrutements (ATS léger).

Serveur 100 % bibliothèque standard Python : http.server + sqlite3.
Lancement : python3 app.py  ->  http://127.0.0.1:8000
"""

import html
import json
import os
import re
import sqlite3
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import scoring
import cvimport

DB_PATH = "recrutement.db"
HOST, PORT = "127.0.0.1", 8000

ETAPES = [
    ("recu", "Candidature reçue"),
    ("preselection", "Présélection"),
    ("entretien", "Entretien"),
    ("offre", "Offre envoyée"),
    ("embauche", "Embauché"),
]
ETAPE_REJETE = ("rejete", "Rejeté")
TOUTES_ETAPES = ETAPES + [ETAPE_REJETE]
ETAPE_LABELS = dict(TOUTES_ETAPES)


def init_db():
    con = sqlite3.connect(DB_PATH)
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS offres (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            titre TEXT NOT NULL,
            service TEXT NOT NULL,
            localisation TEXT NOT NULL,
            type_contrat TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            statut TEXT NOT NULL DEFAULT 'ouverte',
            date_creation TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS candidats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            email TEXT NOT NULL,
            telephone TEXT DEFAULT '',
            offre_id INTEGER NOT NULL REFERENCES offres(id),
            cv TEXT NOT NULL DEFAULT '',
            etape TEXT NOT NULL DEFAULT 'recu',
            date_candidature TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS historique (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            candidat_id INTEGER NOT NULL REFERENCES candidats(id),
            ancienne_etape TEXT NOT NULL,
            nouvelle_etape TEXT NOT NULL,
            commentaire TEXT NOT NULL DEFAULT '',
            date TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS fichiers_cv (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            candidat_id INTEGER NOT NULL REFERENCES candidats(id),
            nom_fichier TEXT NOT NULL,
            type_fichier TEXT NOT NULL,
            taille INTEGER NOT NULL,
            contenu BLOB NOT NULL,
            date_import TEXT NOT NULL
        );
        """
    )
    con.execute(
        "INSERT INTO offres (titre, service, localisation, type_contrat, description, statut, date_creation) "
        "SELECT '📥 CVthèque (sans annonce)', 'Système', '—', '—', "
        "'Candidats importés automatiquement par glisser-déposer, sans annonce liée.', 'ouverte', ? "
        "WHERE NOT EXISTS (SELECT 1 FROM offres WHERE service = 'Système')",
        (now(),),
    )
    con.commit()
    con.close()


def offre_systeme_id(con):
    r = con.execute("SELECT id FROM offres WHERE service = 'Système' ORDER BY id LIMIT 1").fetchone()
    return r["id"] if r else None


def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


JOURS = ["LUNDI", "MARDI", "MERCREDI", "JEUDI", "VENDREDI", "SAMEDI", "DIMANCHE"]
MOIS = ["JANVIER", "FÉVRIER", "MARS", "AVRIL", "MAI", "JUIN", "JUILLET",
        "AOÛT", "SEPTEMBRE", "OCTOBRE", "NOVEMBRE", "DÉCEMBRE"]
HEURES_GAIN = 0


def date_du_jour():
    d = datetime.now()
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]}"


def esc(v):
    return html.escape(str(v if v is not None else ""), quote=True)


PAGE = """<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>{titre} — MATCHUPP 2.0</title>
<style>
 body {{ font-family: 'Segoe UI', Roboto, system-ui, sans-serif; margin: 0; background: #f5f6f8; color: #1a1a1a; display: flex; min-height: 100vh; }}
 .sidebar {{ width: 232px; background: #2C3E50; color: #cfd8e3; padding: 22px 14px; flex-shrink: 0; position: sticky; top: 0; height: 100vh; overflow-y: auto; }}
 .logo {{ color: #FF6B35; font-size: 27px; font-weight: 800; letter-spacing: -1px; margin: 0 8px 26px; }}
 .logo small {{ color: #fff; font-size: 12px; font-weight: 600; vertical-align: super; }}
 .nouveau {{ display: block; background: #FF6B35; color: #fff; text-align: center; font-weight: 700; border-radius: 8px; padding: 11px; margin-bottom: 18px; text-decoration: none; font-size: 14px; }}
 .nouveau:hover {{ background: #e85a26; }}
 .nav a {{ display: flex; gap: 10px; align-items: center; color: #cfd8e3; text-decoration: none; padding: 9px 12px; border-radius: 8px; margin-bottom: 3px; font-size: 14px; }}
 .nav a.actif, .nav a:hover {{ background: rgba(255,255,255,.09); color: #fff; }}
 .nav .section {{ font-size: 11px; text-transform: uppercase; letter-spacing: 1px; color: #7f93a8; margin: 16px 12px 6px; }}
 .colonne-principale {{ flex: 1; min-width: 0; }}
 .bandeau {{ background: #1A1A1A; color: #fff; padding: 10px 40px; display: flex; justify-content: space-between; align-items: center; font-size: 13px; }}
 .bandeau .gain {{ background: #FF6B35; border-radius: 12px; padding: 2px 10px; font-weight: 700; margin-left: 8px; }}
 .hero {{ background: #1A1A1A; color: #fff; padding: 40px 40px 46px; }}
 .hero h1 {{ margin: 0 0 10px; font-size: 32px; font-weight: 800; }}
 .hero h1 span {{ color: #FF6B35; }}
 .hero p {{ margin: 0 0 22px; color: #c9c9c9; max-width: 640px; font-size: 15px; }}
 .recherche {{ display: flex; gap: 10px; max-width: 720px; }}
 .recherche input {{ flex: 1; padding: 13px 16px; border-radius: 8px; border: 1px solid #444; background: #262626; color: #fff; font-size: 15px; }}
 .recherche button {{ background: #FF6B35; border: 0; color: #fff; font-weight: 700; border-radius: 8px; padding: 0 26px; font-size: 15px; cursor: pointer; }}
 .suggestions {{ display: flex; gap: 8px; flex-wrap: wrap; margin-top: 16px; }}
 .suggestions a {{ background: #262626; color: #ddd; border: 1px solid #444; border-radius: 16px; padding: 6px 14px; font-size: 12.5px; text-decoration: none; }}
 .suggestions a:hover {{ border-color: #FF6B35; color: #fff; }}
 .contenu {{ padding: 26px 40px; max-width: 1150px; }}
 .carte {{ background: #fff; border-radius: 10px; padding: 22px; margin-bottom: 20px; box-shadow: 0 1px 3px rgba(0,0,0,.07); }}
 .carte h2 {{ margin-top: 0; }}
 table {{ border-collapse: collapse; width: 100%; }}
 th, td {{ text-align: left; padding: 9px 10px; border-bottom: 1px solid #e8ebef; vertical-align: top; font-size: 14px; }}
 th {{ background: #f0f3f6; font-size: 12.5px; text-transform: uppercase; letter-spacing: .5px; color: #5a6b7c; }}
 label {{ display: block; margin: 10px 0 4px; font-weight: 600; font-size: 13.5px; }}
 input, select, textarea {{ width: 100%; padding: 9px; border: 1px solid #c6d0da; border-radius: 7px; box-sizing: border-box; font-size: 14px; }}
 button, .bouton {{ background: #FF6B35; color: #fff; border: 0; border-radius: 7px; padding: 9px 16px; cursor: pointer; text-decoration: none; display: inline-block; font-size: 14px; font-weight: 600; }}
 .bouton.secondaire {{ background: #6b7a89; }}
 .bouton.danger {{ background: #c0392b; }}
 .badge {{ display: inline-block; padding: 3px 10px; border-radius: 12px; font-size: 12px; font-weight: 700; color: #fff; }}
 .etape-recu {{ background: #7f8c9b; }} .etape-preselection {{ background: #2980d9; }}
 .etape-entretien {{ background: #8e5bd6; }} .etape-offre {{ background: #d98a06; }}
 .etape-embauche {{ background: #1e9e6a; }} .etape-rejete {{ background: #c0392b; }}
 .stats {{ display: flex; gap: 16px; flex-wrap: wrap; }}
 .stat {{ flex: 1; min-width: 140px; background: #fff; border-radius: 10px; padding: 18px; text-align: center; box-shadow: 0 1px 3px rgba(0,0,0,.07); }}
 .stat .nb {{ font-size: 34px; font-weight: 800; color: #2C3E50; }}
 .stat .nb.orange {{ color: #FF6B35; }}
 .pipeline {{ display: flex; gap: 10px; flex-wrap: wrap; }}
 .colonne {{ flex: 1; min-width: 160px; background: #eceff3; border-radius: 10px; padding: 12px; }}
 .colonne h3 {{ margin: 0 0 10px; font-size: 12.5px; text-transform: uppercase; letter-spacing: .5px; }}
 .mini {{ background: #fff; border-radius: 8px; padding: 9px; margin-bottom: 8px; font-size: 13px; box-shadow: 0 1px 2px rgba(0,0,0,.06); }}
 .msg {{ background: #fff3ec; border: 1px solid #FF6B35; padding: 11px; border-radius: 8px; margin-bottom: 18px; font-size: 14px; }}
 .pointdujour .date {{ font-size: 12px; letter-spacing: 1.5px; color: #8a97a5; font-weight: 700; }}
 .pointdujour .gros {{ font-size: 22px; font-weight: 800; color: #2C3E50; margin: 6px 0; }}
 .pointdujour .gros span {{ color: #FF6B35; }}
 .pointdujour p {{ margin: 0; color: #4a5a6a; }}
 .dropzone {{ border: 2px dashed #FF6B35; border-radius: 10px; padding: 36px; text-align: center; color: #5a6b7c; cursor: pointer; background: #fff8f5; font-size: 14.5px; }}
 .dropzone.over {{ background: #ffe9df; border-color: #e85a26; color: #1a1a1a; }}
 #fichiers-liste {{ margin: 10px 0 0; padding-left: 20px; font-size: 13px; color: #2C3E50; }}
</style>
</head>
<body>
<aside class="sidebar">
  <div class="logo">matchupp<small>2.0</small></div>
  <a class="nouveau" href="/offres/nouveau">✏️ Nouveau recrutement</a>
  <nav class="nav">
    <a href="/" class="{nav_accueil}">🏠 Accueil</a>
    <a href="/candidats" class="{nav_candidats}">👤 Recrutements</a>
    <a href="/offres" class="{nav_offres}">📢 Annonces</a>
    <a href="/cvtheque" class="{nav_cvtheque}">🗂️ CVthèque</a>
    <a href="/pipeline" class="{nav_pipeline}">🔄 Suivi</a>
    <a href="/pertinence" class="{nav_pertinence}">🎯 Pertinence IA</a>
  </nav>
</aside>
<div class="colonne-principale">
<div class="bandeau">
  <span>Ce mois-ci, MATCHUPP 2.0 vous a fait gagner au moins <span class="gain">{heures} h</span></span>
  <span>💡 interrogez votre vivier en langage naturel</span>
</div>
{hero}
<div class="contenu">{contenu}</div>
</div>
<script src="/static/app.js"></script>
</body>
</html>"""

HERO = """
<div class="hero">
  <h1>Votre vivier, <span>en clair.</span></h1>
  <p>Interrogez vos CV analysés en langage naturel. Le conseiller ne répond qu'à partir de vos données — et cite les profils.</p>
  <form class="recherche" method="get" action="/recherche">
    <input name="q" placeholder="ex. Qui a de l'expérience en facturation et parle anglais ?" value="{q}">
    <button type="submit">Demander</button>
  </form>
  <div class="suggestions">
    <a href="/recherche?q=python">Quels profils Python dans ma CVthèque ?</a>
    <a href="/recherche?q=anglais">Combien de candidats parlent anglais ?</a>
    <a href="/recherche?q=expérience">Qui a le plus d'expérience ?</a>
  </div>
</div>"""


def page(titre, contenu, nav="", hero=False, q="", heures=0):
    return PAGE.format(
        titre=esc(titre),
        contenu=contenu,
        hero=HERO.format(q=esc(q)) if hero else "",
        heures=heures if heures else HEURES_GAIN,
        nav_accueil="actif" if nav == "accueil" else "",
        nav_offres="actif" if nav == "offres" else "",
        nav_candidats="actif" if nav == "candidats" else "",
        nav_pipeline="actif" if nav == "pipeline" else "",
        nav_pertinence="actif" if nav == "pertinence" else "",
        nav_cvtheque="actif" if nav == "cvtheque" else "",
    )


def badge(etape):
    return f'<span class="badge etape-{esc(etape)}">{esc(ETAPE_LABELS.get(etape, etape))}</span>'


def badge_score(score):
    if score >= 70:
        couleur = "#1e9e6a"
    elif score >= 40:
        couleur = "#d98a06"
    else:
        couleur = "#c0392b"
    return f'<span class="badge" style="background:{couleur}">{score} %</span>'


def pertinence_offre(con, oid):
    """Compare TOUS les CV de la base à l'offre donnée, même non correspondants."""
    o = con.execute("SELECT * FROM offres WHERE id = ?", (oid,)).fetchone()
    if not o:
        return None, []
    lignes = con.execute(
        "SELECT c.id, c.nom, c.email, c.cv, c.etape, c.offre_id, o2.titre AS annonce_origine "
        "FROM candidats c LEFT JOIN offres o2 ON o2.id = c.offre_id ORDER BY c.id DESC"
    ).fetchall()
    resultats = []
    for r in lignes:
        texte_offre = f"{o['titre']} {o['description']} {o['service']}"
        score, mots = scoring.score(r["cv"] or "", texte_offre)
        resultats.append(
            {"id": r["id"], "nom": r["nom"], "email": r["email"], "etape": r["etape"],
             "offre_id": r["offre_id"], "annonce_origine": r["annonce_origine"] or "—",
             "score": score, "mots_cles": mots}
        )
    resultats.sort(key=lambda x: x["score"], reverse=True)
    return o, resultats


def options_offres(con, selected=""):
    rows = con.execute("SELECT id, titre FROM offres WHERE service != 'Système' ORDER BY titre").fetchall()
    return "".join(
        f'<option value="{r["id"]}" {"selected" if str(r["id"]) == selected else ""}>{esc(r["titre"])}</option>'
        for r in rows
    )


def options_etapes(selected=""):
    return "".join(
        f'<option value="{k}" {"selected" if k == selected else ""}>{esc(v)}</option>'
        for k, v in TOUTES_ETAPES
    )


def page_accueil(con):
    global HEURES_GAIN
    total_offres = con.execute("SELECT COUNT(*) c FROM offres WHERE statut='ouverte' AND service != 'Système'").fetchone()["c"]
    total_cand = con.execute("SELECT COUNT(*) c FROM candidats").fetchone()["c"]
    en_cours = con.execute(
        "SELECT COUNT(*) c FROM candidats WHERE etape NOT IN ('embauche','rejete')"
    ).fetchone()["c"]
    embauches = con.execute("SELECT COUNT(*) c FROM candidats WHERE etape='embauche'").fetchone()["c"]
    en_attente = con.execute("SELECT COUNT(*) c FROM candidats WHERE etape='recu'").fetchone()["c"]
    HEURES_GAIN = con.execute("SELECT COUNT(*) c FROM historique").fetchone()["c"]
    par_etape = con.execute(
        "SELECT etape, COUNT(*) c FROM candidats GROUP BY etape ORDER BY c DESC"
    ).fetchall()
    recentes = con.execute(
        "SELECT c.id, c.nom, c.email, c.etape, c.date_candidature, o.titre "
        "FROM candidats c JOIN offres o ON o.id = c.offre_id ORDER BY c.id DESC LIMIT 8"
    ).fetchall()
    lignes = "".join(
        f"<tr><td>{badge(r['etape'])}</td><td>{r['c']}</td></tr>" for r in par_etape
    ) or '<tr><td colspan="2">Aucune candidature</td></tr>'
    cand = "".join(
        f"<tr><td><a href='/candidats/{r['id']}'><strong>{esc(r['nom'])}</strong></a></td>"
        f"<td>{esc(r['titre'])}</td><td>{badge(r['etape'])}</td><td>{esc(r['date_candidature'])}</td></tr>"
        for r in recentes
    ) or '<tr><td colspan="4">Aucune candidature pour le moment.</td></tr>'
    contenu = f"""
    <div class="carte pointdujour">
      <div class="date">{date_du_jour()}</div>
      <div class="gros"><span>{en_attente}</span> candidature(s) en attente de décision</div>
      <p>Aucun profil n'a encore été déplacé dans le suivi pour celles-ci. Consultez la <a href="/pertinence">pertinence IA</a> pour prioriser.</p>
    </div>
    <div class="stats">
      <div class="stat"><div class="nb">{total_offres}</div>annonces ouvertes</div>
      <div class="stat"><div class="nb">{total_cand}</div>candidatures</div>
      <div class="stat"><div class="nb">{en_cours}</div>en cours de process</div>
      <div class="stat"><div class="nb orange">{embauches}</div>embauches</div>
    </div>
    <div class="carte" style="margin-top:20px"><h2>Répartition par étape</h2><table>{lignes}</table></div>
    <div class="carte"><h2>Candidatures récentes</h2><table>
      <tr><th>Candidat</th><th>Annonce</th><th>Étape</th><th>Date</th></tr>{cand}</table></div>
    """
    return page("Accueil", contenu, "accueil", hero=True, heures=HEURES_GAIN)


def page_offres(con, msg=""):
    rows = con.execute("SELECT * FROM offres WHERE service != 'Système' ORDER BY id DESC").fetchall()
    body = "".join(
        f"<tr><td><strong>{esc(r['titre'])}</strong><br><small>{esc(r['description'])}</small></td>"
        f"<td>{esc(r['service'])}</td><td>{esc(r['localisation'])}</td><td>{esc(r['type_contrat'])}</td>"
        f"<td>{'ouverte' if r['statut'] == 'ouverte' else 'clôturée'}</td><td>{esc(r['date_creation'])}</td>"
        f"<td><a class='bouton' href='/offres/{r['id']}/pertinence'>🎯 CV pertinents</a> "
        f"<form method='post' action='/offres/{r['id']}/supprimer' style='display:inline'>"
        f"<button class='bouton danger' type='submit'>Supprimer</button></form></td></tr>"
        for r in rows
    ) or '<tr><td colspan="6">Aucune offre. <a href="/offres/nouveau">Créer la première</a>.</td></tr>'
    contenu = f"""
    {'<div class="msg">' + esc(msg) + '</div>' if msg else ''}
    <div class="carte">
      <h2>Offres d'emploi <a class="bouton" href="/offres/nouveau" style="float:right">+ Nouvelle offre</a></h2>
      <table><tr><th>Poste</th><th>Service</th><th>Localisation</th><th>Contrat</th><th>Statut</th><th>Créée le</th><th></th></tr>{body}</table>
    </div>"""
    return page("Offres", contenu, "offres")


def page_nouvelle_offre(con, erreurs="", valeurs=None):
    v = valeurs or {}

    def val(k):
        return esc(v.get(k, ""))

    contrats = "".join(
        f'<option {"selected" if v.get("type_contrat", "CDI") == c else ""}>{c}</option>'
        for c in ["CDI", "CDD", "Stage", "Alternance", "Freelance"]
    )
    contenu = f"""
    <div class="carte"><h2>1️⃣ Dépôt d'une fiche de poste (document)</h2>
    <p><small>Déposez un document fiche de poste (PDF, DOCX, TXT, MD) : son texte est extrait automatiquement et pré-rempli dans le formulaire de publication ci-dessous.</small></p>
    <form method="post" action="/offres/import-fiche" enctype="multipart/form-data">
      <input type="file" name="fiche" required accept=".pdf,.docx,.txt,.md">
      <div style="margin-top:10px"><button type="submit">Extraire la fiche de poste</button></div>
    </form></div>
    <div class="carte"><h2>2️⃣ Génération de la fiche de poste par l'IA</h2>
    <p><small>Indiquez le poste et les éléments communiqués par le client : l'IA rédige une fiche de poste complète, complétée par les missions, compétences et avantages types du métier.</small></p>
    <form method="post" action="/offres/generer">
      <label>Intitulé du poste *</label><input name="titre" required value="{val('titre')}">
      <label>Localisation</label><input name="localisation" value="{val('localisation')}">
      <label>Type de contrat</label><select name="type_contrat">{contrats}</select>
      <label>Éléments communiqués par le client *</label><textarea name="elements" rows="4" required placeholder="Ex. besoin d'un développeur Python senior pour 6 mois, équipe de 5 personnes, démarrage immédiat...">{val('elements')}</textarea>
      <div style="margin-top:10px"><button type="submit">Générer la fiche avec l'IA</button></div>
    </form></div>
    <div class="carte"><h2>📝 Annonce à publier</h2>
    {erreurs}
    <form method="post" action="/offres">
      <label>Titre du poste *</label><input name="titre" required value="{val('titre')}">
      <label>Service *</label><input name="service" required value="{val('service')}">
      <label>Localisation *</label><input name="localisation" required value="{val('localisation')}">
      <label>Type de contrat *</label>
      <select name="type_contrat">{contrats}</select>
      <label>Fiche de poste / description</label><textarea name="description" rows="10">{val('description')}</textarea>
      <div style="margin-top:14px"><button type="submit">Publier l'offre</button>
      <a class="bouton secondaire" href="/offres">Annuler</a></div>
    </form></div>"""
    return page("Nouvelle offre", contenu, "offres")


def page_candidats(con, msg=""):
    rows = con.execute(
        "SELECT c.*, o.titre FROM candidats c JOIN offres o ON o.id = c.offre_id ORDER BY c.id DESC"
    ).fetchall()
    body = "".join(
        f"<tr><td><a href='/candidats/{r['id']}'><strong>{esc(r['nom'])}</strong></a><br><small>{esc(r['email'])}</small></td>"
        f"<td>{esc(r['titre'])}</td><td>{badge(r['etape'])}</td><td>{esc(r['date_candidature'])}</td></tr>"
        for r in rows
    ) or '<tr><td colspan="4">Aucun candidat. <a href="/candidats/nouveau">Ajouter une candidature</a>.</td></tr>'
    contenu = f"""
    {'<div class="msg">' + esc(msg) + '</div>' if msg else ''}
    <div class="carte">
      <h2>Candidats <a class="bouton" href="/candidats/nouveau" style="float:right">+ Nouvelle candidature</a></h2>
      <table><tr><th>Candidat</th><th>Offre visée</th><th>Étape</th><th>Reçu le</th></tr>{body}</table>
    </div>"""
    return page("Candidats", contenu, "candidats")


def page_nouveau_candidat(con, erreurs=""):
    contenu = f"""
    <div class="carte"><h2>Nouvelle candidature</h2>
    {erreurs}
    <form method="post" action="/candidats">
      <label>Nom complet *</label><input name="nom" required>
      <label>Email *</label><input name="email" type="email" required>
      <label>Téléphone</label><input name="telephone">
      <label>Offre visée *</label><select name="offre_id">{options_offres(con)}</select>
      <label>CV / motivations</label><textarea name="cv" rows="6"></textarea>
      <div style="margin-top:14px"><button type="submit">Enregistrer la candidature</button>
      <a class="bouton secondaire" href="/candidats">Annuler</a></div>
    </form></div>"""
    return page("Nouvelle candidature", contenu, "candidats")


def page_candidat(con, cid, msg=""):
    c = con.execute(
        "SELECT c.*, o.titre FROM candidats c JOIN offres o ON o.id = c.offre_id WHERE c.id = ?", (cid,)
    ).fetchone()
    if not c:
        return None
    hist = con.execute(
        "SELECT * FROM historique WHERE candidat_id = ? ORDER BY id DESC", (cid,)
    ).fetchall()
    hist_html = "".join(
        f"<tr><td>{esc(h['date'])}</td><td>{badge(h['ancienne_etape'])} → {badge(h['nouvelle_etape'])}</td>"
        f"<td>{esc(h['commentaire'])}</td></tr>"
        for h in hist
    ) or '<tr><td colspan="3">Aucun changement d\'étape pour le moment.</td></tr>'
    contenu = f"""
    {'<div class="msg">' + esc(msg) + '</div>' if msg else ''}
    <div class="carte">
      <h2>{esc(c['nom'])}</h2>
      <p>📧 {esc(c['email'])} &nbsp; 📞 {esc(c['telephone'])}<br>
      Poste visé : <strong>{esc(c['titre'])}</strong> — candidature reçue le {esc(c['date_candidature'])}</p>
      <p>Statut actuel : {badge(c['etape'])}</p>
      <h3>Changer d'étape</h3>
      <form method="post" action="/candidats/{c['id']}/etape">
        <label>Nouvelle étape</label><select name="etape">{options_etapes(c['etape'])}</select>
        <label>Commentaire</label><input name="commentaire" placeholder="Ex : entretien RH positif">
        <div style="margin-top:12px"><button type="submit">Valider le changement</button></div>
      </form>
      <form method="post" action="/candidats/{c['id']}/supprimer" style="margin-top:16px">
        <button class="bouton danger" type="submit">Supprimer la candidature</button>
      </form>
    </div>
    <div class="carte"><h3>CV / motivations</h3><p>{esc(c['cv']) or '—'}</p></div>
    <div class="carte"><h3>Historique du process</h3>
      <table><tr><th>Date</th><th>Changement</th><th>Commentaire</th></tr>{hist_html}</table></div>"""
    return page(f"Candidat : {c['nom']}", contenu, "candidats")


def page_pertinence_offre(con, oid, msg=""):
    o, resultats = pertinence_offre(con, oid)
    if o is None:
        return None
    lignes = "".join(
        f"<tr><td>{badge_score(r['score'])}</td>"
        f"<td><a href='/candidats/{r['id']}'><strong>{esc(r['nom'])}</strong></a><br><small>{esc(r['email'])}</small></td>"
        f"<td>{esc(r['annonce_origine'])}</td>"
        f"<td>{badge(r['etape'])}</td>"
        f"<td><small>{esc(', '.join(r['mots_cles'][:8])) or '—'}</small></td>"
        f"<td>"
        + (f"<form method='post' action='/candidats/{r['id']}/etape' style='display:inline'>"
           f"<input type='hidden' name='etape' value='preselection'>"
           f"<input type='hidden' name='offre_id' value='{o['id']}'>"
           f"<input type='hidden' name='commentaire' value='Sélectionné automatiquement par le moteur de pertinence IA'>"
           f"<button class='bouton' type='submit'>Passer en présélection</button></form>"
           if r["etape"] == "recu" else "")
        + "</td></tr>"
        for r in resultats
    ) or '<tr><td colspan="6">Aucun CV dans la CVthèque.</td></tr>'
    contenu = f"""
    {'<div class="msg">' + esc(msg) + '</div>' if msg else ''}
    <div class="carte">
      <h2>🎯 Pertinence des CV — {esc(o['titre'])}</h2>
      <p><small>Comparaison de <strong>{len(resultats)} CV</strong> (toute la CVthèque, y compris les profils non correspondants) avec cette annonce.</small></p>
      <p><a class="bouton secondaire" href="/offres">← Retour aux offres</a></p>
      <table><tr><th>Score IA</th><th>Candidat</th><th>Annonce d'origine</th><th>Étape</th><th>Mots-clés correspondants</th><th>Action</th></tr>{lignes}</table>
    </div>"""
    return page(f"Pertinence — {o['titre']}", contenu, "pertinence")


def page_pertinence_globale(con):
    offres = con.execute("SELECT * FROM offres WHERE statut = 'ouverte' AND service != 'Système' ORDER BY id DESC").fetchall()
    blocs = ""
    for o in offres:
        _, resultats = pertinence_offre(con, o["id"])
        top = resultats[:3]
        lignes = "".join(
            f"<tr><td>{badge_score(r['score'])}</td>"
            f"<td><a href='/candidats/{r['id']}'>{esc(r['nom'])}</a></td>"
            f"<td>{badge(r['etape'])}</td></tr>"
            for r in top
        ) or '<tr><td colspan="3">Aucune candidature</td></tr>'
        blocs += f"""
        <div class="carte"><h3>{esc(o['titre'])} — {esc(o['localisation'])}
        <a class="bouton" href="/offres/{o['id']}/pertinence" style="float:right">Voir tous les CV</a></h3>
        <table><tr><th>Score IA</th><th>Candidat</th><th>Étape</th></tr>{lignes}</table></div>"""
    if not blocs:
        blocs = '<div class="carte">Aucune offre ouverte. <a href="/offres/nouveau">Créer une offre</a>.</div>'
    contenu = f"<h2>🎯 Sélection intelligente des CV les plus pertinents</h2>{blocs}"
    return page("Pertinence IA", contenu, "pertinence")


def page_recherche(con, q):
    global HEURES_GAIN
    HEURES_GAIN = con.execute("SELECT COUNT(*) c FROM historique").fetchone()["c"]
    mots = scoring.tokenize(q)
    lignes = ""
    if mots:
        rows = con.execute(
            "SELECT c.id, c.nom, c.email, c.etape, c.cv, o.titre FROM candidats c "
            "JOIN offres o ON o.id = c.offre_id ORDER BY c.id DESC"
        ).fetchall()
        trouves = []
        for r in rows:
            texte = f"{r['nom']} {r['email']} {r['titre']} {r['cv']}".lower()
            if all(m in texte for m in mots):
                trouves.append(r)
        if trouves:
            lignes = "".join(
                f"<tr><td><a href='/candidats/{r['id']}'><strong>{esc(r['nom'])}</strong></a><br>"
                f"<small>{esc(r['email'])}</small></td><td>{esc(r['titre'])}</td><td>{badge(r['etape'])}</td></tr>"
                for r in trouves
            )
        else:
            lignes = '<tr><td colspan="3">Aucun profil ne correspond à cette recherche.</td></tr>'
    else:
        lignes = '<tr><td colspan="3">Tapez une question ou des mots-clés (ex. « python anglais »).</td></tr>'
    contenu = f"""
    <div class="carte">
      <h2>Résultats pour « {esc(q)} »</h2>
      <p><small>{len(mots)} mot(s)-clé(s) recherché(s) dans les CV et profils — sources : vos données uniquement.</small></p>
      <table><tr><th>Profil cité</th><th>Annonce</th><th>Étape</th></tr>{lignes}</table>
    </div>"""
    return page(f"Recherche : {q}", contenu, "accueil", hero=True, q=q, heures=HEURES_GAIN)


def page_cvtheque(con, msg=""):
    global HEURES_GAIN
    HEURES_GAIN = con.execute("SELECT COUNT(*) c FROM historique").fetchone()["c"]
    rows = con.execute(
        "SELECT f.id, f.nom_fichier, f.type_fichier, f.taille, f.date_import, "
        "c.id AS cand_id, c.nom, o.titre FROM fichiers_cv f "
        "JOIN candidats c ON c.id = f.candidat_id JOIN offres o ON o.id = c.offre_id "
        "ORDER BY f.id DESC"
    ).fetchall()
    lignes = "".join(
        f"<tr><td>🗎 {esc(r['nom_fichier'])} <small>({r['taille'] // 1024} Ko, {esc(r['type_fichier'])})</small></td>"
        f"<td><a href='/candidats/{r['cand_id']}'><strong>{esc(r['nom'])}</strong></a><br><small>{esc(r['titre'])}</small></td>"
        f"<td>{esc(r['date_import'])}</td>"
        f"<td><a class='bouton secondaire' href='/cvtheque/{r['id']}/telecharger'>Télécharger</a></td></tr>"
        for r in rows
    ) or '<tr><td colspan="4">Aucun CV importé. Utilisez le formulaire ci-dessous.</td></tr>'
    contenu = f"""
    {'<div class="msg">' + esc(msg) + '</div>' if msg else ''}
    <div class="carte">
      <h2>⚡ Dépôt en masse (glisser-déposer)</h2>
      <p><small>Glissez plusieurs CV d'un coup (PDF, DOCX, TXT, JPG/PNG). Un candidat est créé par fichier ; le nom du candidat est déduit du nom de fichier.</small></p>
      <form method="post" action="/cvtheque/import" enctype="multipart/form-data">
        <div class="dropzone" id="dropzone">📂 Glissez-déposez vos CV ici, ou cliquez pour parcourir<br><span id="nb-fichiers"></span></div>
        <input type="file" name="fichiers" id="fichiers" multiple style="display:none" accept=".pdf,.docx,.txt,.md,.csv,.jpg,.jpeg,.png,.gif,.bmp,.webp">
        <ul id="fichiers-liste"></ul>
        <p style="margin-bottom:0"><small>Import immédiat et automatique à chaque dépôt — aucune annonce requise (les CV partent dans « CVthèque (sans annonce) »).</small></p>
      </form>
    </div>
    <div class="carte">
      <h2>🗂️ Importer un CV</h2>
      <p><small>Formats acceptés : PDF, DOCX, TXT, MD — et images (JPG/PNG) conservées telles quelles (saisie manuelle du texte ensuite). Taille max : 10 Mo.</small></p>
      <form method="post" action="/cvtheque/import" enctype="multipart/form-data">
        <label>Fichier CV *</label><input type="file" name="fichier" required>
        <label>Nom du candidat *</label><input name="nom" required>
        <label>Email *</label><input name="email" type="email" required>
        <label>Annonce visée *</label><select name="offre_id">{options_offres(con)}</select>
        <label>Texte du CV (complément manuel, pré-rempli si extraction auto)</label><textarea name="cv" rows="4"></textarea>
        <div style="margin-top:14px"><button type="submit">Importer dans la CVthèque</button></div>
      </form>
    </div>
    <div class="carte"><h2>CV importés ({len(rows)})</h2>
      <table><tr><th>Fichier</th><th>Candidat</th><th>Importé le</th><th></th></tr>{lignes}</table></div>
    """
    return page("CVthèque", contenu, "cvtheque", heures=HEURES_GAIN)


def page_pipeline(con):
    colonnes = ""
    for cle, label in TOUTES_ETAPES:
        rows = con.execute(
            "SELECT c.nom, c.id, o.titre FROM candidats c JOIN offres o ON o.id = c.offre_id "
            "WHERE c.etape = ? ORDER BY c.id DESC",
            (cle,),
        ).fetchall()
        cartes = "".join(
            f"<div class='mini'><a href='/candidats/{r['id']}'><strong>{esc(r['nom'])}</strong></a><br>"
            f"<small>{esc(r['titre'])}</small></div>"
            for r in rows
        ) or "<small>—</small>"
        colonnes += f"<div class='colonne'><h3>{esc(label)} ({len(rows)})</h3>{cartes}</div>"
    contenu = f'<div class="pipeline">{colonnes}</div>'
    return page("Pipeline de recrutement", contenu, "pipeline")


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def repondre(self, code, corps, type_contenu="text/html; charset=utf-8"):
        data = corps.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", type_contenu)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def rediriger(self, url, msg=""):
        if msg:
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}msg={msg.replace(' ', '+')}"
        self.send_response(303)
        self.send_header("Location", url)
        self.end_headers()

    def form(self):
        longueur = int(self.headers.get("Content-Length", 0))
        brut = self.rfile.read(longueur).decode("utf-8")
        return {k: v[0] for k, v in parse_qs(brut).items()}

    def do_GET(self):
        url = urlparse(self.path)
        chemin = url.path.rstrip("/") or "/"
        msg = parse_qs(url.query).get("msg", [""])[0]
        con = db()
        try:
            global HEURES_GAIN
            HEURES_GAIN = con.execute("SELECT COUNT(*) c FROM historique").fetchone()["c"]
            if chemin == "/":
                self.repondre(200, page_accueil(con))
            elif chemin == "/static/app.js":
                with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "static_app.js"), "rb") as fh:
                    self.repondre(200, fh.read().decode("utf-8"), "application/javascript; charset=utf-8")
                return
            elif chemin == "/recherche":
                q = parse_qs(url.query).get("q", [""])[0]
                self.repondre(200, page_recherche(con, q))
            elif chemin == "/cvtheque":
                self.repondre(200, page_cvtheque(con, msg))
            elif chemin.startswith("/cvtheque/") and chemin.endswith("/telecharger"):
                fid = int(chemin.split("/")[2])
                f = con.execute("SELECT nom_fichier, type_fichier, contenu FROM fichiers_cv WHERE id = ?", (fid,)).fetchone()
                if not f:
                    self.repondre(404, page("Introuvable", "<div class='carte'>Fichier introuvable.</div>"))
                    return
                self.send_response(200)
                self.send_header("Content-Type", f["type_fichier"] or "application/octet-stream")
                self.send_header("Content-Disposition", f'attachment; filename="{f["nom_fichier"]}"')
                self.send_header("Content-Length", str(len(f["contenu"])))
                self.end_headers()
                self.wfile.write(f["contenu"])
                return
            elif chemin == "/offres":
                self.repondre(200, page_offres(con, msg))
            elif chemin == "/offres/nouveau":
                self.repondre(200, page_nouvelle_offre(con))
            elif chemin == "/candidats":
                self.repondre(200, page_candidats(con, msg))
            elif chemin == "/candidats/nouveau":
                self.repondre(200, page_nouveau_candidat(con))
            elif chemin == "/pipeline":
                self.repondre(200, page_pipeline(con))
            elif chemin == "/pertinence":
                self.repondre(200, page_pertinence_globale(con))
            elif chemin.startswith("/offres/") and chemin.endswith("/pertinence"):
                try:
                    oid = int(chemin.split("/")[2])
                except (IndexError, ValueError):
                    self.repondre(404, page("Introuvable", "<div class='carte'>Offre introuvable.</div>"))
                    return
                html_o = page_pertinence_offre(con, oid, msg)
                if html_o:
                    self.repondre(200, html_o)
                else:
                    self.repondre(404, page("Introuvable", "<div class='carte'>Offre introuvable.</div>"))
            elif chemin.startswith("/candidats/"):
                try:
                    cid = int(chemin.split("/")[2])
                except (IndexError, ValueError):
                    self.repondre(404, page("Introuvable", "<div class='carte'>Candidat introuvable.</div>"))
                    return
                html_c = page_candidat(con, cid, msg)
                if html_c:
                    self.repondre(200, html_c)
                else:
                    self.repondre(404, page("Introuvable", "<div class='carte'>Candidat introuvable.</div>"))
            elif chemin == "/api/stats":
                stats = {
                    "offres_ouvertes": con.execute(
                        "SELECT COUNT(*) c FROM offres WHERE statut='ouverte'"
                    ).fetchone()["c"],
                    "candidatures_total": con.execute("SELECT COUNT(*) c FROM candidats").fetchone()["c"],
                    "par_etape": {
                        r["etape"]: r["c"]
                        for r in con.execute(
                            "SELECT etape, COUNT(*) c FROM candidats GROUP BY etape"
                        ).fetchall()
                    },
                }
                self.repondre(200, json.dumps(stats, ensure_ascii=False), "application/json")
            elif chemin == "/api/pertinence":
                offres = con.execute("SELECT * FROM offres ORDER BY id DESC").fetchall()
                data = []
                for o in offres:
                    _, resultats = pertinence_offre(con, o["id"])
                    data.append({
                        "offre_id": o["id"], "titre": o["titre"], "cv_compares": len(resultats),
                        "candidats": [
                            {"id": r["id"], "nom": r["nom"], "etape": r["etape"],
                             "annonce_origine": r["annonce_origine"],
                             "score": r["score"], "mots_cles": r["mots_cles"]}
                            for r in resultats
                        ],
                    })
                self.repondre(200, json.dumps(data, ensure_ascii=False), "application/json")
            elif chemin == "/api/candidats":
                rows = con.execute(
                    "SELECT c.id, c.nom, c.email, c.etape, o.titre AS offre FROM candidats c "
                    "JOIN offres o ON o.id = c.offre_id ORDER BY c.id DESC"
                ).fetchall()
                self.repondre(
                    200,
                    json.dumps([dict(r) for r in rows], ensure_ascii=False),
                    "application/json",
                )
            else:
                self.repondre(404, page("404", "<div class='carte'>Page introuvable.</div>"))
        finally:
            con.close()

    def do_POST(self):
        url = urlparse(self.path)
        chemin = url.path.rstrip("/") or "/"
        con = db()
        try:
            if chemin == "/cvtheque/import":
                ct = self.headers.get("Content-Type", "")
                longueur = int(self.headers.get("Content-Length", 0))
                brut = self.rfile.read(longueur)
                if "multipart/form-data" not in ct:
                    self.repondre(400, page("Erreur", "<div class='carte'>Format de formulaire invalide.</div>"))
                    return
                champs, fichiers = cvimport.parse_multipart(ct, brut)
                if fichiers.get("fichiers"):
                    # Dépôt automatique en masse : rattaché à l'annonce interne « CVthèque », sans annonce liée
                    offre_id = offre_systeme_id(con)
                    importes, recalés = [], []
                    for nom_fichier, type_fichier, contenu in fichiers["fichiers"]:
                        if not nom_fichier or len(contenu) > cvimport.TAILLE_MAX:
                            recalés.append(nom_fichier or "(sans nom)")
                            continue
                        texte, type_detecte = cvimport.extraire_texte(nom_fichier, contenu)
                        cv = texte
                        if not cv and type_detecte == "image":
                            cv = "[CV importé sous forme d'image — texte non extractible automatiquement, à compléter manuellement]"
                        nom = re.sub(r"\.[^.]+$", "", nom_fichier)
                        nom = re.sub(r"[_\-]+", " ", nom).strip().title() or "Candidat sans nom"
                        cur = con.execute(
                            "INSERT INTO candidats (nom, email, telephone, offre_id, cv, etape, date_candidature) "
                            "VALUES (?,?,?,?,?,'recu',?)",
                            (nom, "", "", offre_id, cv, now()),
                        )
                        cid = cur.lastrowid
                        con.execute(
                            "INSERT INTO fichiers_cv (candidat_id, nom_fichier, type_fichier, taille, contenu, date_import) "
                            "VALUES (?,?,?,?,?,?)",
                            (cid, nom_fichier, type_fichier, len(contenu), contenu, now()),
                        )
                        con.execute(
                            "INSERT INTO historique (candidat_id, ancienne_etape, nouvelle_etape, commentaire, date) "
                            "VALUES (?, '', 'recu', ?, ?)",
                            (cid, f"CV importé en masse depuis {nom_fichier} ({type_detecte}, {len(texte)} car. extraits)", now()),
                        )
                        importes.append(nom_fichier)
                    con.commit()
                    msg = f"{len(importes)} CV importé(s) en masse."
                    if recalés:
                        msg += f" {len(recalés)} fichier(s) ignoré(s) (trop volumineux) : {', '.join(recalés)}."
                    self.rediriger("/cvtheque", msg)
                    return
                offre = con.execute("SELECT id FROM offres WHERE id = ?", (champs.get("offre_id", ""),)).fetchone()
                if not offre:
                    self.repondre(200, page_cvtheque(con, "Annonce invalide."))
                    return
                fichier = (fichiers.get("fichier") or [None])[0]
                if not fichier or not fichier[0]:
                    self.repondre(200, page_cvtheque(con, "Aucun fichier reçu."))
                    return
                nom_fichier, type_fichier, contenu = fichier
                if len(contenu) > cvimport.TAILLE_MAX:
                    self.repondre(200, page_cvtheque(con, "Fichier trop volumineux (max 10 Mo)."))
                    return
                texte, type_detecte = cvimport.extraire_texte(nom_fichier, contenu)
                cv = champs.get("cv", "").strip() or texte
                if not cv and type_detecte == "image":
                    cv = "[CV importé sous forme d'image — texte non extractible automatiquement, à compléter manuellement]"
                if not champs.get("nom") or not EMAIL_RE.match(champs.get("email", "")):
                    self.repondre(200, page_cvtheque(con, "Nom obligatoire et email valide requis."))
                    return
                cur = con.execute(
                    "INSERT INTO candidats (nom, email, telephone, offre_id, cv, etape, date_candidature) "
                    "VALUES (?,?,?,?,?,'recu',?)",
                    (champs.get("nom", "").strip(), champs.get("email", "").strip(), "",
                     offre["id"], cv, now()),
                )
                cid = cur.lastrowid
                con.execute(
                    "INSERT INTO fichiers_cv (candidat_id, nom_fichier, type_fichier, taille, contenu, date_import) "
                    "VALUES (?,?,?,?,?,?)",
                    (cid, nom_fichier, type_fichier, len(contenu), contenu, now()),
                )
                con.execute(
                    "INSERT INTO historique (candidat_id, ancienne_etape, nouvelle_etape, commentaire, date) "
                    "VALUES (?, '', 'recu', ?, ?)",
                    (cid, f"CV importé depuis {nom_fichier} ({type_detecte})", now()),
                )
                con.commit()
                self.rediriger("/cvtheque", f"CV « {nom_fichier} » importé ({len(texte)} caractères extraits).")
                return
            if chemin == "/offres/import-fiche":
                ct = self.headers.get("Content-Type", "")
                brut = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                if "multipart/form-data" not in ct:
                    self.repondre(400, page("Erreur", "<div class='carte'>Format de formulaire invalide.</div>"))
                    return
                _, fichiers = cvimport.parse_multipart(ct, brut)
                fiche = (fichiers.get("fiche") or [None])[0]
                if not fiche or not fiche[0] or len(fiche[2]) > cvimport.TAILLE_MAX:
                    self.repondre(200, page_nouvelle_offre(con, "<p style='color:#c0392b'>Fichier manquant ou trop volumineux (max 10 Mo).</p>"))
                    return
                texte, type_detecte = cvimport.extraire_texte(fiche[0], fiche[2])
                if not texte:
                    self.repondre(200, page_nouvelle_offre(con, f"<p style='color:#c0392b'>Aucun texte extractible depuis « {esc(fiche[0])} » ({type_detecte}).</p>"))
                    return
                nom = re.sub(r"\.[^.]+$", "", fiche[0])
                nom = re.sub(r"[_\-]+", " ", nom).strip().title()
                self.repondre(200, page_nouvelle_offre(con, valeurs={
                    "titre": nom, "description": texte,
                    "localisation": "", "service": "", "type_contrat": "CDI",
                }))
                return
            if chemin == "/offres/generer":
                f = self.form()
                if not f.get("titre", "").strip() or not f.get("elements", "").strip():
                    self.repondre(200, page_nouvelle_offre(con, "<p style='color:#c0392b'>Intitulé du poste et éléments du client requis.</p>"))
                    return
                description = scoring.fiche_poste(
                    f["elements"].strip(), f["titre"].strip(),
                    f.get("localisation", "").strip(), f.get("type_contrat", "CDI"),
                )
                self.repondre(200, page_nouvelle_offre(con, valeurs={
                    "titre": f["titre"].strip(), "localisation": f.get("localisation", "").strip(),
                    "type_contrat": f.get("type_contrat", "CDI"), "service": "",
                    "description": description, "elements": f["elements"].strip(),
                }))
                return
            f = self.form()
            if chemin == "/offres":
                if not f.get("titre") or not f.get("service") or not f.get("localisation"):
                    self.repondre(200, page_nouvelle_offre(con, "<p style='color:#c0392b'>Titre, service et localisation sont obligatoires.</p>"))
                    return
                con.execute(
                    "INSERT INTO offres (titre, service, localisation, type_contrat, description, statut, date_creation) "
                    "VALUES (?,?,?,?,?,'ouverte',?)",
                    (f.get("titre", "").strip(), f.get("service", "").strip(), f.get("localisation", "").strip(),
                     f.get("type_contrat", "CDI"), f.get("description", "").strip(), now()),
                )
                con.commit()
                self.rediriger("/offres", "Offre publiée.")
            elif chemin == "/candidats":
                if not f.get("nom") or not f.get("email") or not EMAIL_RE.match(f.get("email", "")):
                    self.repondre(200, page_nouveau_candidat(con, "<p style='color:#c0392b'>Nom obligatoire et email valide requis.</p>"))
                    return
                offre = con.execute("SELECT id FROM offres WHERE id = ?", (f.get("offre_id", ""),)).fetchone()
                if not offre:
                    self.repondre(200, page_nouveau_candidat(con, "<p style='color:#c0392b'>Offre invalide.</p>"))
                    return
                cur = con.execute(
                    "INSERT INTO candidats (nom, email, telephone, offre_id, cv, etape, date_candidature) "
                    "VALUES (?,?,?,?,?,'recu',?)",
                    (f.get("nom", "").strip(), f.get("email", "").strip(), f.get("telephone", "").strip(),
                     offre["id"], f.get("cv", "").strip(), now()),
                )
                con.execute(
                    "INSERT INTO historique (candidat_id, ancienne_etape, nouvelle_etape, commentaire, date) "
                    "VALUES (?, '', 'recu', 'Candidature enregistrée', ?)",
                    (cur.lastrowid, now()),
                )
                con.commit()
                self.rediriger("/candidats", "Candidature enregistrée.")
            elif chemin.startswith("/candidats/") and chemin.endswith("/etape"):
                cid = int(chemin.split("/")[2])
                nouvelle = f.get("etape", "")
                if nouvelle not in ETAPE_LABELS:
                    self.repondre(400, page("Erreur", "<div class='carte'>Étape invalide.</div>"))
                    return
                c = con.execute("SELECT etape FROM candidats WHERE id = ?", (cid,)).fetchone()
                if not c:
                    self.repondre(404, page("Introuvable", "<div class='carte'>Candidat introuvable.</div>"))
                    return
                con.execute("UPDATE candidats SET etape = ? WHERE id = ?", (nouvelle, cid))
                nouvelle_offre = f.get("offre_id", "")
                if nouvelle_offre and con.execute("SELECT id FROM offres WHERE id = ?", (nouvelle_offre,)).fetchone():
                    con.execute("UPDATE candidats SET offre_id = ? WHERE id = ?", (nouvelle_offre, cid))
                con.execute(
                    "INSERT INTO historique (candidat_id, ancienne_etape, nouvelle_etape, commentaire, date) "
                    "VALUES (?,?,?,?,?)",
                    (cid, c["etape"], nouvelle, f.get("commentaire", "").strip(), now()),
                )
                con.commit()
                self.rediriger(f"/candidats/{cid}", "Étape mise à jour.")
            elif chemin.startswith("/candidats/") and chemin.endswith("/supprimer"):
                cid = int(chemin.split("/")[2])
                con.execute("DELETE FROM historique WHERE candidat_id = ?", (cid,))
                con.execute("DELETE FROM candidats WHERE id = ?", (cid,))
                con.commit()
                self.rediriger("/candidats", "Candidature supprimée.")
            elif chemin.startswith("/offres/") and chemin.endswith("/supprimer"):
                oid = int(chemin.split("/")[2])
                con.execute("DELETE FROM historique WHERE candidat_id IN (SELECT id FROM candidats WHERE offre_id = ?)", (oid,))
                con.execute("DELETE FROM candidats WHERE offre_id = ?", (oid,))
                con.execute("DELETE FROM offres WHERE id = ?", (oid,))
                con.commit()
                self.rediriger("/offres", "Offre supprimée.")
            else:
                self.repondre(404, page("404", "<div class='carte'>Route introuvable.</div>"))
        finally:
            con.close()


if __name__ == "__main__":
    init_db()
    serveur = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Application de recrutement démarrée sur http://{HOST}:{PORT}")
    serveur.serve_forever()
