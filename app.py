#!/usr/bin/env python3
"""Application de gestion des recrutements (ATS léger).

Serveur 100 % bibliothèque standard Python : http.server + sqlite3.
Lancement : python3 app.py  ->  http://127.0.0.1:8000
"""

import html
import json
import re
import sqlite3
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import scoring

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
        """
    )
    con.commit()
    con.close()


def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def esc(v):
    return html.escape(str(v if v is not None else ""), quote=True)


PAGE = """<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>{titre} — Recrutements</title>
<style>
 body {{ font-family: system-ui, sans-serif; margin: 0; background: #f4f6f8; color: #1c2733; }}
 header {{ background: #1f3b57; color: #fff; padding: 12px 24px; display: flex; gap: 24px; align-items: center; }}
 header a {{ color: #cfe3f5; text-decoration: none; font-weight: 600; }}
 header a.actif, header a:hover {{ color: #fff; }}
 main {{ max-width: 1100px; margin: 24px auto; padding: 0 16px; }}
 .carte {{ background: #fff; border-radius: 8px; padding: 20px; margin-bottom: 20px; box-shadow: 0 1px 3px rgba(0,0,0,.08); }}
 table {{ border-collapse: collapse; width: 100%; }}
 th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid #e3e8ee; vertical-align: top; }}
 th {{ background: #eef2f6; }}
 label {{ display: block; margin: 10px 0 4px; font-weight: 600; }}
 input, select, textarea {{ width: 100%; padding: 8px; border: 1px solid #c6d0da; border-radius: 6px; box-sizing: border-box; }}
 button, .bouton {{ background: #1f6fb2; color: #fff; border: 0; border-radius: 6px; padding: 8px 14px; cursor: pointer; text-decoration: none; display: inline-block; font-size: 14px; }}
 .bouton.secondaire {{ background: #6b7a89; }}
 .bouton.danger {{ background: #c0392b; }}
 .badge {{ display: inline-block; padding: 3px 10px; border-radius: 12px; font-size: 12px; font-weight: 700; color: #fff; }}
 .etape-recu {{ background: #7f8c9b; }} .etape-preselection {{ background: #2980d9; }}
 .etape-entretien {{ background: #8e5bd6; }} .etape-offre {{ background: #d98a06; }}
 .etape-embauche {{ background: #1e9e6a; }} .etape-rejete {{ background: #c0392b; }}
 .stats {{ display: flex; gap: 16px; flex-wrap: wrap; }}
 .stat {{ flex: 1; min-width: 140px; background: #fff; border-radius: 8px; padding: 16px; text-align: center; box-shadow: 0 1px 3px rgba(0,0,0,.08); }}
 .stat .nb {{ font-size: 32px; font-weight: 800; color: #1f3b57; }}
 .pipeline {{ display: flex; gap: 8px; flex-wrap: wrap; }}
 .colonne {{ flex: 1; min-width: 150px; background: #eef2f6; border-radius: 8px; padding: 10px; }}
 .colonne h3 {{ margin: 0 0 8px; font-size: 13px; text-transform: uppercase; }}
 .mini {{ background: #fff; border-radius: 6px; padding: 8px; margin-bottom: 8px; font-size: 13px; }}
 .msg {{ background: #e8f6ee; border: 1px solid #1e9e6a; padding: 10px; border-radius: 6px; margin-bottom: 16px; }}
</style>
</head>
<body>
<header>
  <a href="/" class="{nav_accueil}">📊 Tableau de bord</a>
  <a href="/offres" class="{nav_offres}">💼 Offres</a>
  <a href="/candidats" class="{nav_candidats}">👥 Candidats</a>
  <a href="/pipeline" class="{nav_pipeline}">🔄 Pipeline</a>
  <a href="/pertinence" class="{nav_pertinence}">🎯 Pertinence IA</a>
</header>
<main>{contenu}</main>
</body>
</html>"""


def page(titre, contenu, nav=""):
    return PAGE.format(
        titre=esc(titre),
        contenu=contenu,
        nav_accueil="actif" if nav == "accueil" else "",
        nav_offres="actif" if nav == "offres" else "",
        nav_candidats="actif" if nav == "candidats" else "",
        nav_pipeline="actif" if nav == "pipeline" else "",
        nav_pertinence="actif" if nav == "pertinence" else "",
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
    o = con.execute("SELECT * FROM offres WHERE id = ?", (oid,)).fetchone()
    if not o:
        return None, []
    lignes = con.execute(
        "SELECT id, nom, email, cv, etape FROM candidats WHERE offre_id = ? ORDER BY id DESC", (oid,)
    ).fetchall()
    resultats = []
    for r in lignes:
        texte_offre = f"{o['titre']} {o['description']} {o['service']}"
        score, mots = scoring.score(r["cv"] or "", texte_offre)
        resultats.append(
            {"id": r["id"], "nom": r["nom"], "email": r["email"], "etape": r["etape"],
             "score": score, "mots_cles": mots}
        )
    resultats.sort(key=lambda x: x["score"], reverse=True)
    return o, resultats


def options_offres(con, selected=""):
    rows = con.execute("SELECT id, titre FROM offres ORDER BY titre").fetchall()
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
    total_offres = con.execute("SELECT COUNT(*) c FROM offres WHERE statut='ouverte'").fetchone()["c"]
    total_cand = con.execute("SELECT COUNT(*) c FROM candidats").fetchone()["c"]
    en_cours = con.execute(
        "SELECT COUNT(*) c FROM candidats WHERE etape NOT IN ('embauche','rejete')"
    ).fetchone()["c"]
    embauches = con.execute("SELECT COUNT(*) c FROM candidats WHERE etape='embauche'").fetchone()["c"]
    par_etape = con.execute(
        "SELECT etape, COUNT(*) c FROM candidats GROUP BY etape ORDER BY c DESC"
    ).fetchall()
    recentes = con.execute(
        "SELECT c.nom, c.email, c.etape, c.date_candidature, o.titre "
        "FROM candidats c JOIN offres o ON o.id = c.offre_id ORDER BY c.id DESC LIMIT 8"
    ).fetchall()
    lignes = "".join(
        f"<tr><td>{badge(r['etape'])}</td><td>{r['c']}</td></tr>" for r in par_etape
    ) or '<tr><td colspan="2">Aucune candidature</td></tr>'
    cand = "".join(
        f"<tr><td><a href='/candidats/{r['nom'] and ''}'></a>{esc(r['nom'])}</td>"
        f"<td>{esc(r['titre'])}</td><td>{badge(r['etape'])}</td><td>{esc(r['date_candidature'])}</td></tr>"
        for r in recentes
    ) or '<tr><td colspan="4">Aucune candidature pour le moment.</td></tr>'
    contenu = f"""
    <div class="stats">
      <div class="stat"><div class="nb">{total_offres}</div>offres ouvertes</div>
      <div class="stat"><div class="nb">{total_cand}</div>candidatures</div>
      <div class="stat"><div class="nb">{en_cours}</div>en cours de process</div>
      <div class="stat"><div class="nb">{embauches}</div>embauches</div>
    </div>
    <div class="carte" style="margin-top:20px"><h2>Répartition par étape</h2><table>{lignes}</table></div>
    <div class="carte"><h2>Candidatures récentes</h2><table>
      <tr><th>Candidat</th><th>Offre</th><th>Étape</th><th>Date</th></tr>{cand}</table></div>
    """
    return page("Tableau de bord", contenu, "accueil")


def page_offres(con, msg=""):
    rows = con.execute("SELECT * FROM offres ORDER BY id DESC").fetchall()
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


def page_nouvelle_offre(con, erreurs=""):
    contenu = f"""
    <div class="carte"><h2>Nouvelle offre d'emploi</h2>
    {erreurs}
    <form method="post" action="/offres">
      <label>Titre du poste *</label><input name="titre" required>
      <label>Service *</label><input name="service" required>
      <label>Localisation *</label><input name="localisation" required>
      <label>Type de contrat *</label>
      <select name="type_contrat"><option>CDI</option><option>CDD</option><option>Stage</option><option>Alternance</option><option>Freelance</option></select>
      <label>Description</label><textarea name="description" rows="5"></textarea>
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
        f"<td>{badge(r['etape'])}</td>"
        f"<td><small>{esc(', '.join(r['mots_cles'][:8])) or '—'}</small></td>"
        f"<td>"
        + (f"<form method='post' action='/candidats/{r['id']}/etape' style='display:inline'>"
           f"<input type='hidden' name='etape' value='preselection'>"
           f"<input type='hidden' name='commentaire' value='Sélectionné automatiquement par le moteur de pertinence IA'>"
           f"<button class='bouton' type='submit'>Passer en présélection</button></form>"
           if r["etape"] == "recu" else "")
        + "</td></tr>"
        for r in resultats
    ) or '<tr><td colspan="5">Aucune candidature pour cette offre.</td></tr>'
    contenu = f"""
    {'<div class="msg">' + esc(msg) + '</div>' if msg else ''}
    <div class="carte">
      <h2>🎯 Pertinence des CV — {esc(o['titre'])}</h2>
      <p><a class="bouton secondaire" href="/offres">← Retour aux offres</a></p>
      <table><tr><th>Score IA</th><th>Candidat</th><th>Étape</th><th>Mots-clés correspondants</th><th>Action</th></tr>{lignes}</table>
    </div>"""
    return page(f"Pertinence — {o['titre']}", contenu, "pertinence")


def page_pertinence_globale(con):
    offres = con.execute("SELECT * FROM offres WHERE statut = 'ouverte' ORDER BY id DESC").fetchall()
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
            if chemin == "/":
                self.repondre(200, page_accueil(con))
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
                        "offre_id": o["id"], "titre": o["titre"],
                        "candidats": [
                            {"id": r["id"], "nom": r["nom"], "etape": r["etape"],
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
        f = self.form()
        con = db()
        try:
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
