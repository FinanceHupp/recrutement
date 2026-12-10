"""Import de CV (PDF, DOCX, TXT, images) — bibliothèque standard uniquement.

- .txt / .md / .csv : lecture directe
- .docx : lecture du XML embarqué (zipfile)
- .pdf : extraction naive du texte des flux PDF simples (Tj / TJ)
- images (jpg, png...) : pas d'OCR en stdlib -> fichier conservé, texte à saisir
"""

import re
import zipfile
from email.parser import BytesParser
from email.policy import default as email_policy

TAILLE_MAX = 10 * 1024 * 1024


def parse_multipart(content_type, body):
    msg = BytesParser(policy=email_policy).parsebytes(
        b"Content-Type: " + content_type.encode("latin-1") + b"\r\nMIME-Version: 1.0\r\n\r\n" + body
    )
    champs, fichiers = {}, {}
    for part in msg.iter_parts():
        nom = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if filename:
            fichiers.setdefault(nom, []).append((filename, part.get_content_type(), payload))
        elif nom:
            champs[nom] = payload.decode("utf-8", "ignore")
    return champs, fichiers


def _unescape_pdf(s):
    s = s.replace(b"\\(", b"(").replace(b"\\)", b")").replace(b"\\\\", b"\\")
    s = re.sub(rb"\\[0-7]{3}", lambda m: bytes([int(m.group(0)[1:], 8)]), s)
    return s.decode("latin-1", "ignore")


def _texte_pdf(contenu):
    morceaux = []
    for m in re.finditer(rb"\(((?:[^()\\]|\\.)*)\)\s*Tj", contenu):
        morceaux.append(_unescape_pdf(m.group(1)))
    for m in re.finditer(rb"\[((?:[^\[\]\\]|\\.)*)\]\s*TJ", contenu):
        for s in re.finditer(rb"\(((?:[^()\\]|\\.)*)\)", m.group(1)):
            morceaux.append(_unescape_pdf(s.group(1)))
    return " ".join(morceaux).strip()


def _texte_docx(contenu):
    with zipfile.ZipFile(__import__("io").BytesIO(contenu)) as z:
        xml = z.read("word/document.xml").decode("utf-8", "ignore")
    xml = re.sub(r"</w:p>", "\n", xml)
    return re.sub(r"<[^>]+>", "", xml).strip()


def extraire_texte(nom_fichier, contenu):
    """Retourne (texte_extrait, type_detecte)."""
    ext = nom_fichier.lower().rsplit(".", 1)[-1] if "." in nom_fichier else ""
    try:
        if ext in ("txt", "md", "csv", "json", "log"):
            return contenu.decode("utf-8", "ignore").strip(), "texte"
        if ext == "docx":
            return _texte_docx(contenu), "docx"
        if ext == "pdf":
            return _texte_pdf(contenu), "pdf"
        if ext in ("jpg", "jpeg", "png", "gif", "bmp", "webp"):
            return "", "image"
    except Exception:
        return "", "inconnu"
    return "", "inconnu"
