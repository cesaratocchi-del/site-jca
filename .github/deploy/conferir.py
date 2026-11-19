#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Depois do deploy: cada pagina enviada tem que responder 200 no ar, sem
noindex, e com o mesmo conteudo do repo.
"""

import sys, urllib.request, urllib.error, urllib.parse

BASE = "https://vendadecontainersusados.com.br/"
UA = "Mozilla/5.0 (deploy-check JCA)"

try:
    enviados = [l.strip() for l in open("_enviados.txt", encoding="utf-8") if l.strip()]
except FileNotFoundError:
    enviados = []

paginas = [p for p in enviados if p.endswith((".html", ".xml"))]
if not paginas:
    print("Nenhuma pagina para conferir.")
    sys.exit(0)

erros = 0
for rel in paginas:
    url = BASE + urllib.parse.quote(rel)
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30)
        corpo = r.read()
        status = r.status
    except urllib.error.HTTPError as e:
        corpo, status = b"", e.code
    except Exception as e:
        corpo, status = b"", str(e)

    marcas = []
    if status != 200:
        marcas.append("HTTP %s" % status)
    else:
        local = open(rel, "rb").read()
        if corpo.replace(b"\r\n", b"\n") != local.replace(b"\r\n", b"\n"):
            marcas.append("conteudo difere (cache?)")
        if b"noindex" in corpo.lower():
            marcas.append("NOINDEX")
    if marcas:
        erros += 1
    print("  [%s] %s%s" % ("ok " if not marcas else "!! ", rel, ("  -> " + ", ".join(marcas)) if marcas else ""))

print("\n%d pagina(s) conferida(s), %d com problema." % (len(paginas), erros))
sys.exit(1 if erros else 0)
