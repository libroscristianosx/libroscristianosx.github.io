"""Publicación automática del catálogo en Telegram.

Lo corre .github/workflows/telegram.yml. La clave del bot está en el secreto
TELEGRAM_BOT_TOKEN y nunca se escribe en el repositorio.

Archivos:
  telegram/config.json    ajustes (los cambia el panel /admin/, pestaña Telegram)
  telegram/cola.json      libros que van primero {"cola": [slug, ...]}
  telegram/orden.json     orden puntual del panel (publicar, prueba, comprobar); se borra al cumplirla
  telegram/registro.json  lo publicado y el estado de la conexión
"""
import json, os, random, time, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone, timedelta

SITIO = "https://libroscristianosx.github.io"
CR = timezone(timedelta(hours=-6))  # Costa Rica, sin horario de verano
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(RAIZ, *a)

DEF = {
    "activo": False,
    "canal": "",
    "intervalo_min": 720,
    "dias_sin_repetir": 30,
    "hora_desde": 6,
    "hora_hasta": 22,
    "portada": True,
    "plantillas": ["📖 {titulo} PDF Gratis 👉  {url}"],
}


def leer(ruta, vacio):
    try:
        with open(P(ruta), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return vacio


def guardar(ruta, data):
    with open(P(ruta), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")


def api(metodo, **datos):
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not tok:
        raise RuntimeError("Falta el secreto TELEGRAM_BOT_TOKEN en GitHub.")
    cuerpo = urllib.parse.urlencode({k: v for k, v in datos.items() if v is not None}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/{metodo}", data=cuerpo)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            j = json.load(r)
    except urllib.error.HTTPError as e:
        try:
            j = json.load(e)
        except ValueError:
            j = {"ok": False, "description": f"HTTP {e.code}"}
    except urllib.error.URLError as e:
        j = {"ok": False, "description": f"Sin conexión con Telegram ({e.reason})"}
    if not j.get("ok"):
        raise RuntimeError(str(j.get("description", "Telegram no aceptó el mensaje")).replace(tok, "***"))
    return j["result"]


def libros():
    return {b["s"]: b for b in leer("data.json", {"libros": []})["libros"]}


def texto(b, plantilla):
    url = f"{SITIO}/libro/{b['s']}/"
    resumen = (b.get("r") or "").strip()
    if len(resumen) > 300:
        resumen = resumen[:300].rsplit(" ", 1)[0] + "…"
    t = (plantilla.replace("{titulo}", b.get("t", ""))
         .replace("{autor}", ", ".join(b.get("a") or []))
         .replace("{categoria}", ", ".join((b.get("c") or [])[:2]))
         .replace("{resumen}", resumen)
         .replace("{url}", url)
         .replace("{sitio}", "Libros Cristianos X"))
    return t[:1024]


def enviar(b, cfg, chat, plantilla):
    cap = texto(b, plantilla)
    if cfg.get("portada", True) and b.get("p"):
        foto = b["p"] if b["p"].startswith("https://") else f"{SITIO}/{b['p'].lstrip('/')}"
        try:
            return api("sendPhoto", chat_id=chat, photo=foto, caption=cap)
        except RuntimeError as e:
            print("Sin portada, mando solo texto:", e)
    return api("sendMessage", chat_id=chat, text=cap)


def elegir(B, reg, cfg, cola):
    for s in cola:
        if s in B:
            return B[s], True
    corte = time.time() - int(cfg.get("dias_sin_repetir", 30)) * 86400
    recientes = {x.get("slug") for x in reg.get("publicados", []) if x.get("t", 0) >= corte and not x.get("error")}
    opciones = [b for s, b in B.items() if s not in recientes and (b.get("p") or not cfg.get("portada", True))]
    if not opciones:
        opciones = list(B.values())
    return random.choice(opciones), False


def anotar(reg, b, plantilla_i, res, prueba=False, error=None):
    fila = {"t": int(time.time()), "slug": b["s"], "titulo": b.get("t", ""), "plantilla": plantilla_i}
    if prueba:
        fila["prueba"] = True
    if error:
        fila["error"] = error[:300]
    else:
        fila["msg"] = res.get("message_id")
        ch = res.get("chat", {})
        if ch.get("username"):
            fila["enlace"] = f"https://t.me/{ch['username']}/{res.get('message_id')}"
    reg.setdefault("publicados", []).insert(0, fila)
    reg["publicados"] = reg["publicados"][:300]


def comprobar(reg, chat):
    est = {"t": int(time.time())}
    try:
        yo = api("getMe")
        est["bot"] = "@" + yo.get("username", "")
        if chat:
            ch = api("getChat", chat_id=chat)
            est["canal"] = ch.get("title") or ch.get("username") or str(chat)
            if ch.get("username"):
                est["canal_usuario"] = "@" + ch["username"]
            mi = api("getChatMember", chat_id=chat, user_id=yo["id"])
            est["admin"] = mi.get("status") in ("administrator", "creator")
            est["puede_publicar"] = mi.get("status") == "creator" or bool(mi.get("can_post_messages", ch.get("type") != "channel"))
        est["ok"] = True
    except RuntimeError as e:
        est["ok"] = False
        est["error"] = str(e)[:300]
    reg["conexion"] = est


def main():
    cfg = {**DEF, **leer("telegram/config.json", {})}
    reg = leer("telegram/registro.json", {})
    cola = leer("telegram/cola.json", {"cola": []})
    orden = leer("telegram/orden.json", None)
    plantillas = [p for p in cfg.get("plantillas") or [] if p.strip()] or DEF["plantillas"]
    B = libros()
    ahora = datetime.now(CR)
    cambio = False

    if orden:
        accion = orden.get("accion")
        chat = str(orden.get("chat") or cfg.get("canal") or "").strip()
        if accion == "comprobar":
            comprobar(reg, chat)
        elif accion in ("prueba", "publicar"):
            b = B.get(orden.get("slug") or "") or elegir(B, reg, cfg, [])[0]
            i = int(orden.get("plantilla", -1))
            if not 0 <= i < len(plantillas):
                i = random.randrange(len(plantillas))
            try:
                if not chat:
                    raise RuntimeError("Falta el canal en los ajustes de Telegram.")
                res = enviar(b, cfg, chat, plantillas[i])
                anotar(reg, b, i, res, prueba=accion == "prueba")
                if accion == "publicar":
                    reg["ultimo"] = int(time.time())
                    cola["cola"] = [s for s in cola.get("cola", []) if s != b["s"]]
            except RuntimeError as e:
                anotar(reg, b, i, {}, prueba=accion == "prueba", error=str(e))
        os.remove(P("telegram/orden.json"))
        cambio = True
    elif cfg.get("activo"):
        desde, hasta = int(cfg.get("hora_desde", 0)), int(cfg.get("hora_hasta", 24))
        en_horario = desde <= ahora.hour < hasta if desde < hasta else (ahora.hour >= desde or ahora.hour < hasta)
        toca = time.time() - reg.get("ultimo", 0) >= int(cfg.get("intervalo_min", 720)) * 60 - 300
        if not en_horario:
            print("Fuera del horario de publicación.")
        elif not toca:
            print("Todavía no toca publicar.")
        elif not str(cfg.get("canal", "")).strip():
            print("Falta el canal.")
        else:
            b, de_cola = elegir(B, reg, cfg, cola.get("cola", []))
            n = len([x for x in reg.get("publicados", []) if not x.get("prueba")])
            i = n % len(plantillas)  # plantillas A/B por turnos
            try:
                res = enviar(b, cfg, str(cfg["canal"]).strip(), plantillas[i])
                anotar(reg, b, i, res)
            except RuntimeError as e:
                anotar(reg, b, i, {}, error=str(e))
            reg["ultimo"] = int(time.time())
            if de_cola:
                cola["cola"] = [s for s in cola.get("cola", []) if s != b["s"]]
            cambio = True
    else:
        print("La publicación automática está apagada.")

    if cambio:
        guardar("telegram/registro.json", reg)
        guardar("telegram/cola.json", cola)
        print("cambio")


if __name__ == "__main__":
    main()
