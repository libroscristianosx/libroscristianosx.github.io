"""Genera páginas estáticas para compartir en redes: libro/<slug>/, categoria/<slug>/ y autor/<slug>/.

El catálogo es una sola página con rutas por '#', y los rastreadores de WhatsApp, Facebook, Telegram, X
y LinkedIn no ejecutan JavaScript ni leen lo que va después de '#'. Por eso un enlace a un libro
mostraba solo texto. Cada página generada aquí lleva sus etiquetas Open Graph (título, descripción e
imagen) en el HTML y, al abrirla una persona, la lleva al catálogo (/#slug).
Se ejecuta después de construir.py (usa content/ y data.json)."""
import glob
import html
import json
import os
import re
import shutil
import unicodedata

BASE = "https://libroscristianosx.github.io"
NOMBRE = "Libros Cristianos X"
IMG_DEFECTO = "og.jpg"  # 1200x630, scripts/crear_og.py


def slug(x):  # igual que slug() de app.js: los enlaces '#categoria/<slug>' y '#autor/<slug>' deben coincidir
    t = unicodedata.normalize("NFD", str(x or ""))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn").lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def texto(t, n=200):
    t = html.unescape(re.sub(r"<[^>]+>", " ", str(t or "")))
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= n:
        return t
    return t[:n].rsplit(" ", 1)[0].rstrip(" ,;:.") + "…"


def url_img(ruta):
    from urllib.parse import quote
    return BASE + "/" + quote(ruta.lstrip("/"))


def medidas(ruta):
    try:
        from PIL import Image
        with Image.open(ruta) as im:
            return im.size
    except Exception:
        return None


def pagina(titulo, desc, ruta_url, img, destino, extra_ld=None, grande=False, og_portada=False):
    """Devuelve el HTML de una página para compartir. destino = hash del catálogo (sin '#')."""
    e = html.escape
    url = f"{BASE}/{ruta_url}"
    # Elman (21 dic): el enlace de un libro muestra su portada; inicio, categorías y marcas, la imagen por defecto.
    og = img if og_portada and os.path.exists(img) else IMG_DEFECTO
    m = medidas(og) if os.path.exists(og) else (1200, 630)
    wh = f'<meta property="og:image:width" content="{m[0]}"><meta property="og:image:height" content="{m[1]}">' if m else ""
    ld = f'<script type="application/ld+json">{json.dumps(extra_ld, ensure_ascii=False)}</script>' if extra_ld else ""
    ir = f"{BASE}/#{destino}"
    return f"""<!DOCTYPE html>
<html lang="es"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noai, noimageai">
<title>{e(titulo)} | {NOMBRE}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{e(url)}">
<meta property="og:type" content="website"><meta property="og:site_name" content="{NOMBRE}"><meta property="og:locale" content="es_ES">
<meta property="og:title" content="{e(titulo)}"><meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{e(url)}"><meta property="og:image" content="{e(url_img(og))}"><meta property="og:image:type" content="image/jpeg">{wh}
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{e(titulo)}">
<meta name="twitter:description" content="{e(desc)}"><meta name="twitter:image" content="{e(url_img(og))}">
{ld}
<script>location.replace({json.dumps(ir)})</script>
<style>body{{font:16px/1.55 system-ui,sans-serif;max-width:640px;margin:40px auto;padding:0 18px;color:#17201c}}img{{max-width:220px;height:auto;border-radius:8px}}a{{color:#c2410c;font-weight:600}}</style>
</head><body>
<h1>{e(titulo)}</h1>
<p><img src="/{e(img)}" alt="{e(titulo)}"></p>
<p>{e(desc)}</p>
<p><a href="{e(ir)}">Abrir en el catálogo {NOMBRE}</a></p>
</body></html>
"""


def escribir(carpeta, s, contenido):
    d = os.path.join(carpeta, s)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
        f.write(contenido)


def main():
    for c in ("libro", "categoria", "autor"):  # se regeneran enteras: así no quedan páginas de libros borrados
        shutil.rmtree(c, ignore_errors=True)
    libros = []
    for f in sorted(glob.glob("content/libros/*.json")):
        libros.append(json.load(open(f, encoding="utf-8")))
    datos = json.load(open("data.json", encoding="utf-8"))
    fotos = {a["nombre"]: a.get("foto") for a in datos.get("autores", []) if a.get("foto")}

    por_cat, por_aut = {}, {}
    for b in libros:
        s = b["slug"]
        portada = b.get("portada") or ""
        img = portada if portada and not portada.startswith(("http", "/")) and os.path.exists(portada) else IMG_DEFECTO
        autores = b.get("autores") or []
        desc = texto(b.get("resumen") or b.get("descripcion") or "") or "Libro cristiano en español. Pídelo o descárgalo en el catálogo."
        ld = {"@context": "https://schema.org", "@type": "Book", "name": b["titulo"], "inLanguage": "es",
              "url": f"{BASE}/libro/{s}/", "image": url_img(img), "description": desc}
        if autores:
            ld["author"] = [{"@type": "Person", "name": a} for a in autores]
        escribir("libro", s, pagina(b["titulo"], desc, f"libro/{s}/", img, s, ld, og_portada=True))
        for c in b.get("categorias") or []:
            por_cat.setdefault(c, []).append(b)
        for a in autores:
            por_aut.setdefault(a, []).append(b)

    for nombre, lista in por_cat.items():
        s = slug(nombre)
        if not s:
            continue
        desc = f"{len(lista)} libros cristianos de {nombre} en español. Búscalos y descárgalos en el catálogo."
        escribir("categoria", s, pagina(f"Categoría: {nombre}", desc, f"categoria/{s}/", IMG_DEFECTO, f"categoria/{s}", grande=True))
    for nombre, lista in por_aut.items():
        s = slug(nombre)
        if not s:
            continue
        foto = fotos.get(nombre)
        img = foto if foto and os.path.exists(foto) else next((b["portada"] for b in lista if b.get("portada") and os.path.exists(b["portada"])), IMG_DEFECTO)
        desc = f"{len(lista)} {'libro' if len(lista) == 1 else 'libros'} de {nombre} en español. Búscalos y descárgalos en el catálogo."
        escribir("autor", s, pagina(f"Libros de {nombre}", desc, f"autor/{s}/", img, f"autor/{s}"))
    print(len(libros), "libros,", len(por_cat), "categorías y", len(por_aut), "autores: páginas para compartir creadas")


if __name__ == "__main__":
    main()
