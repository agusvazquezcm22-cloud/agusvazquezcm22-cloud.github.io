#!/usr/bin/env python3
"""Baja la web de revisión de NXT Media de Cloudflare y la deja lista para GitHub Pages (carpeta sitio/).

La corre el workflow .github/workflows/copia.yml cada vez que la Mac de Agus publica.
Lee manifest.json (la lista de archivos que arma publicar.py), baja cada archivo, cambia los links
de nxt-revision.pages.dev por los de la copia y deja manifest.json con la huella de esa versión
para que la Mac sepa cuándo la copia está al día.

Prueba local:  ORIGEN=https://nxt-revision.pages.dev DESTINO=https://agusvazquezcm22-cloud.github.io TOPE_MB=60 python3 copiar.py
"""
import concurrent.futures
import json
import os
import pathlib
import time
import urllib.parse
import urllib.request

ORIGEN = os.environ.get("ORIGEN", "https://nxt-revision.pages.dev").rstrip("/")
DESTINO = os.environ.get("DESTINO", "https://agusvazquezcm22-cloud.github.io").rstrip("/")
TOPE = int(os.environ.get("TOPE_MB", "950")) * 1024 * 1024  # GitHub Pages acepta hasta 1 GB por sitio
SITIO = pathlib.Path(os.environ.get("SALIDA", "sitio"))
UA = {"User-Agent": "Mozilla/5.0 (copia de NXT en GitHub Pages)"}
TEXTO = {".html", ".js", ".json", ".css", ".txt"}


def url_de(ruta):
    """Cloudflare sirve izan/index.html en izan/ y 404.html en /404 (pedirlos con .html da una redirección)."""
    if ruta == "index.html" or ruta.endswith("/index.html"):
        ruta = ruta[: -len("index.html")]
    elif ruta.endswith(".html"):
        ruta = ruta[: -len(".html")]
    return f"{ORIGEN}/{urllib.parse.quote(ruta)}"


def bajar(url):
    error = None
    for intento in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180) as r:
                return r.read()
        except Exception as e:  # reintenta: a veces Cloudflare corta una descarga larga
            error = e
            time.sleep(5 * (intento + 1))
    raise SystemExit(f"No pude bajar {url}: {error}")


def huella_publicada():
    """La versión que ya tiene la copia (None si todavía no hay nada publicado)."""
    try:
        url = f"{DESTINO}/manifest.json?t={int(time.time())}"
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
            return json.loads(r.read()).get("hash")
    except Exception:
        return None


def avisar_workflow(linea):
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(linea + "\n")


def main():
    man = json.loads(bajar(f"{ORIGEN}/manifest.json?t={int(time.time())}"))
    archivos = man["archivos"]

    # La pasada diaria solo trabaja si la copia quedó atrás (por ejemplo, si falló un aviso de la Mac).
    if os.environ.get("SOLO_SI_CAMBIO") == "true" and huella_publicada() == man["hash"]:
        print(f"La copia ya tiene la versión {man['hash']}: no hay nada que actualizar.")
        avisar_workflow("cambio=no")
        return
    avisar_workflow("cambio=si")

    # Si la web pasa el tope de GitHub, quedan afuera los videos más viejos (siguen en Cloudflare).
    total = sum(a["tam"] for a in archivos)
    afuera = set()
    for a in sorted((a for a in archivos if a["ruta"].startswith("videos/")), key=lambda a: a["mtime"]):
        if total <= TOPE:
            break
        afuera.add(a["ruta"])
        total -= a["tam"]
    if afuera:
        print("Quedan afuera por el tope de tamaño (siguen en Cloudflare):", *sorted(afuera), sep="\n  ")

    def guardar(a):
        datos = bajar(url_de(a["ruta"]))
        if len(datos) != a["tam"]:
            raise SystemExit(f"{a['ruta']}: bajé {len(datos)} bytes y eran {a['tam']}")
        p = SITIO / a["ruta"]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(datos)

    copiar = [a for a in archivos if a["ruta"] not in afuera]
    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        list(ex.map(guardar, copiar))

    host_o, host_d = ORIGEN.split("//", 1)[1], DESTINO.split("//", 1)[1]
    for p in SITIO.rglob("*"):
        if p.suffix not in TEXTO or not p.is_file():
            continue
        t = p.read_text(encoding="utf-8")
        n = t.replace(ORIGEN, DESTINO).replace(host_o, host_d)
        if afuera and p.parent.name == "entregas" and p.suffix == ".json":
            d = json.loads(n)
            d["videos"] = [v for v in d.get("videos", []) if v.get("archivo") not in afuera]
            n = json.dumps(d, ensure_ascii=False, indent=2) + "\n"
        if n != t:
            p.write_text(n, encoding="utf-8")

    (SITIO / ".nojekyll").write_text("")  # que GitHub sirva todo tal cual (sin Jekyll)
    (SITIO / "manifest.json").write_text(json.dumps(
        {"hash": man["hash"], "generado": man.get("generado"), "afuera": sorted(afuera)}, ensure_ascii=False), encoding="utf-8")
    print(f"Listo: {len(copiar)} archivos, {total / 1e6:.0f} MB, versión {man['hash']}")


if __name__ == "__main__":
    main()
