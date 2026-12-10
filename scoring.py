"""Moteur de pertinence des CV (IA locale, bibliothèque standard uniquement).

Deux modes :
- Mode local (par défaut) : extraction de mots-clés de l'offre et score
  de chevauchement avec le CV du candidat.
- Mode LLM (optionnel) : si la variable d'environnement MISTRAL_API_KEY est
  définie, un appel à l'API Mistral évalue la pertinence ; en cas d'erreur,
  repli automatique sur le mode local.
"""

import json
import os
import re
import urllib.request
from collections import Counter

STOPWORDS = set(
    """le la les un une des du de d et ou à au aux en dans pour par sur avec sans sous
    ce cet cette ces son sa ses leur leurs il elle ils elles on nous vous je tu ne pas
    plus moins très ainsi que mais donc car ni où quand si y a avoir être fait faire
    dit toute tous tout au aussi comme chaque entre dont vers chez sans peut peuvent
    doit doivent était étaient sera seront été avoir eu avoir fait plus moins mon ma
    mes ton ta tes notre nos votre vos leur leurs on y en du des d l s n m t""".split()
)

WORD_RE = re.compile(r"[a-zàâäéèêëîïôöùûüç]+")


def tokenize(text):
    return [
        t
        for t in WORD_RE.findall((text or "").lower())
        if len(t) > 2 and t not in STOPWORDS
    ]


def keywords(text, n=15):
    return [w for w, _ in Counter(tokenize(text)).most_common(n)]


def score_local(cv, offre_text):
    kws = keywords(offre_text, 15)
    if not kws:
        return 0, []
    cv_tokens = set(tokenize(cv))
    matched = [w for w in kws if w in cv_tokens]
    return round(100 * len(matched) / len(kws)), matched


def score_llm(cv, offre_text, api_key):
    prompt = (
        "Tu es un recruteur. Offre d'emploi :\n" + offre_text +
        "\n\nCV du candidat :\n" + (cv or "(vide)") +
        "\n\nÉvalue la pertinence de ce CV pour cette offre. Réponds UNIQUEMENT en JSON : "
        '{"score": <entier 0-100>, "mots_cles": ["..."]}'
    )
    body = json.dumps(
        {
            "model": "mistral-small-latest",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.mistral.ai/v1/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
    content = data["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", content, re.S)
    parsed = json.loads(m.group(0)) if m else {}
    score = max(0, min(100, int(parsed.get("score", 0))))
    return score, parsed.get("mots_cles", [])


def score(cv, offre_text):
    """Score de pertinence 0-100 + mots-clés correspondants."""
    api_key = os.environ.get("MISTRAL_API_KEY", "").strip()
    if api_key:
        try:
            return score_llm(cv, offre_text, api_key)
        except Exception:
            pass
    return score_local(cv, offre_text)


def _appel_llm(prompt, api_key):
    body = json.dumps(
        {
            "model": "mistral-small-latest",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.7,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.mistral.ai/v1/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"].strip()


def fiche_poste(elements, titre, localisation="", contrat="CDI"):
    """Génère une fiche de poste à partir des éléments communiqués par le client.

    Avec MISTRAL_API_KEY : rédaction par le modèle Mistral (complétée par ses
    connaissances des éléments types du poste). Sinon : fiche structurée locale.
    """
    api_key = os.environ.get("MISTRAL_API_KEY", "").strip()
    if api_key:
        try:
            prompt = (
                "Tu es un recruteur. Rédige en français une fiche de poste complète et professionnelle "
                f"pour le poste de « {titre} » ({localisation or 'localisation non précisée'}, contrat : {contrat}).\n"
                "Éléments communiqués par le client :\n" + elements + "\n\n"
                "Complète avec tes connaissances : missions types du poste, profil recherché, compétences "
                "requises, avantages usuels. Structure : CONTEXTE, MISSIONS, PROFIL RECHERCHÉ, "
                "COMPÉTENCES, AVANTAGES."
            )
            return _appel_llm(prompt, api_key)
        except Exception:
            pass
    return f"""FICHE DE POSTE — {titre.upper()} ({localisation or "localisation à préciser"} — {contrat})

ÉLÉMENTS COMMUNIQUÉS PAR LE CLIENT :
{elements}

MISSIONS PRINCIPALES :
- Assurer les missions confiées conformément aux objectifs définis avec le client
- Collaborer avec les équipes internes et les interlocuteurs externes
- Garantir la qualité des livrables et le respect des délais

PROFIL RECHERCHÉ :
- Formation et/ou expérience en lien avec le poste de {titre}
- Rigueur, autonomie et sens du travail en équipe
- Bonnes capacités de communication en français

COMPÉTENCES ATTENDUES :
- Maîtrise des outils et méthodes propres au poste
- Capacité d'adaptation et d'apprentissage continu

AVANTAGES :
- Intégration dans une équipe dynamique
- Rémunération selon profil et expérience
- Perspectives d'évolution
"""
