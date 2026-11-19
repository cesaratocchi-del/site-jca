#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Roda DENTRO do GitHub Actions, depois que o Cesar aprova o deploy no
ambiente "producao". Sobe para a TurboCloud, por FTPS, so o que mudou no
commit aprovado.

Mesmas regras do subir-site.py local:
  - so FTPS com certificado validado; se nao der, ABORTA (nunca FTP puro)
  - NUNCA apaga nada no servidor (.htaccess e Projetos/ nao estao no repo)
  - backup do que esta no ar antes de sobrescrever (vira artifact do run)
  - sobe como .tmp e renomeia por cima (pagina nunca fica pela metade)
  - rebaixa e confere hash de cada arquivo enviado
"""

import os, sys, ssl, hashlib, subprocess
from ftplib import FTP_TLS, error_perm

HOST    = os.environ["FTP_HOST"]
USUARIO = os.environ["FTP_USUARIO"]
SENHA   = os.environ["FTP_SENHA"]
DESTINO = os.environ.get("FTP_DESTINO", "public_html")
ANTES   = os.environ.get("ANTES", "").strip()
DEPOIS  = os.environ.get("DEPOIS", "HEAD").strip()
BACKUP  = "_backup-do-ar"
LISTA   = "_enviados.txt"


def fora_do_site(rel):
    """Arquivos do repo que NAO sao o site: configuracao do Git/GitHub."""
    primeira = rel.split("/")[0]
    return primeira.startswith(".") or primeira in ("README.md",)


def git(*args):
    return subprocess.run(["git", "-c", "core.quotepath=false", *args],
                          check=True, capture_output=True).stdout


def arquivos_do_commit():
    todos = [p for p in git("ls-files", "-z").decode("utf-8").split("\0") if p]
    sem_base = (not ANTES) or set(ANTES) == {"0"}
    if not sem_base:
        try:
            git("cat-file", "-e", ANTES + "^{commit}")
        except subprocess.CalledProcessError:
            sem_base = True  # historico reescrito: manda tudo
    if sem_base:
        print("Sem commit anterior para comparar: vai TUDO.")
        mudados, apagados = todos, []
    else:
        saida = git("diff", "--name-status", "-z", "--no-renames", ANTES, DEPOIS).decode("utf-8")
        partes = [p for p in saida.split("\0") if p]
        mudados, apagados = [], []
        for status, caminho in zip(partes[0::2], partes[1::2]):
            (apagados if status == "D" else mudados).append(caminho)
    mudados = sorted(p for p in mudados if not fora_do_site(p))
    apagados = sorted(p for p in apagados if not fora_do_site(p))
    return mudados, apagados


def md5(dados):
    return hashlib.md5(dados).hexdigest()


def conectar():
    try:
        ftp = FTP_TLS(HOST, timeout=60, context=ssl.create_default_context())
        ftp.login(USUARIO, SENHA)
        ftp.prot_p()
    except Exception as e:
        print("[ERRO] Sem conexao FTPS validada (%s: %s). Nada foi enviado." % (type(e).__name__, e))
        sys.exit(1)
    print("Conexao: FTPS com certificado validado.")
    return ftp


def garantir_pasta(ftp, caminho):
    atual = ""
    for parte in caminho.split("/"):
        if not parte:
            continue
        atual = atual + "/" + parte if atual else parte
        try:
            ftp.mkd(atual)
        except error_perm:
            pass


def main():
    enviar, apagados = arquivos_do_commit()
    print("%d arquivo(s) para subir." % len(enviar))
    for r in enviar:
        print("  + " + r)
    if apagados:
        print("Apagados no repo (FICAM no servidor; apagar a mao pelo cPanel, olhando):")
        for r in apagados:
            print("  - " + r)
    if not enviar:
        open(LISTA, "w").close()
        print("Nada para subir.")
        return

    ftp = conectar()
    ftp.cwd(DESTINO)

    print("\nBackup do que esta no ar:")
    salvos = 0
    for rel in enviar:
        alvo = os.path.join(BACKUP, rel)
        os.makedirs(os.path.dirname(alvo) or ".", exist_ok=True)
        try:
            with open(alvo, "wb") as fp:
                ftp.retrbinary("RETR " + rel, fp.write)
            salvos += 1
        except error_perm:
            os.remove(alvo)  # arquivo novo: nao existe no ar
    print("  %d arquivo(s) salvos (vao como artifact do run)." % salvos)

    feitos, falhas = [], []
    for i, rel in enumerate(enviar, 1):
        try:
            pasta = os.path.dirname(rel)
            if pasta:
                garantir_pasta(ftp, pasta)
            tmp = rel + ".subindo.tmp"
            with open(rel, "rb") as fp:
                ftp.storbinary("STOR " + tmp, fp, blocksize=65536)
            try:
                ftp.rename(tmp, rel)
            except error_perm:
                ftp.delete(rel)
                ftp.rename(tmp, rel)
            feitos.append(rel)
            print("  [%d/%d] ok  %s" % (i, len(enviar), rel))
        except Exception as e:
            falhas.append(rel)
            print("  [%d/%d] FALHOU  %s  (%s)" % (i, len(enviar), rel, e))

    print("\nConferindo byte a byte:")
    divergentes = []
    for rel in feitos:
        pedacos = []
        try:
            ftp.retrbinary("RETR " + rel, pedacos.append)
            if md5(b"".join(pedacos)) != md5(open(rel, "rb").read()):
                divergentes.append(rel)
                print("  DIVERGE  " + rel)
        except Exception as e:
            divergentes.append(rel)
            print("  NAO CONFERI  %s (%s)" % (rel, e))
    try:
        ftp.quit()
    except Exception:
        ftp.close()

    with open(LISTA, "w", encoding="utf-8") as fp:
        fp.write("\n".join(r for r in feitos if r not in divergentes))

    print("\n%d de %d enviados; %d conferidos." % (len(feitos), len(enviar), len(feitos) - len(divergentes)))
    if falhas or divergentes:
        print("[ERRO] Falharam: %s" % ", ".join(falhas + divergentes))
        print("Rode o workflow de novo (Re-run) para reenviar.")
        sys.exit(1)


if __name__ == "__main__":
    main()
