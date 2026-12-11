"""Ponto de entrada do executável.

Uso:
  LogFilter.exe                       carrega Área de Trabalho\\29\\29 e abre a interface (só esta máquina)
  LogFilter.exe --pasta C:\\logs       já carrega os .txt dessa pasta
  LogFilter.exe --rede                libera acesso a outras máquinas da rede local (com token automático)
  LogFilter.exe --porta 9000 --sem-navegador
"""
from __future__ import annotations

import argparse
import os
import secrets
import socket
import sys
import threading
import time
import webbrowser

import uvicorn

import server  # registra /status, /historico e o frontend sobre o app do backend
from app.main import STATE, _carregar_pasta, app
from server import carregar_automatico

VERSAO = "2.0.0"


def porta_livre(host: str, preferida: int) -> int:
    for p in range(preferida, preferida + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    raise SystemExit(f"Nenhuma porta livre entre {preferida} e {preferida + 49}.")


def ip_local() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def main() -> None:
    for f in (sys.stdout, sys.stderr):
        try:
            f.reconfigure(errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Filtro de logs - webPostoSIGAFServer")
    ap.add_argument("--pasta", help="pasta com os .txt (padrão: Área de Trabalho/29/29)")
    ap.add_argument("--porta", type=int, default=8765)
    ap.add_argument("--rede", action="store_true", help="aceita conexões de outras máquinas (os logs têm CPF/placa)")
    ap.add_argument("--token", help="token de acesso para modo --rede (padrão: gerado automaticamente)")
    ap.add_argument("--sem-token", action="store_true", help="desativa token em modo --rede (não recomendado)")
    ap.add_argument("--sem-navegador", action="store_true")
    a = ap.parse_args()

    token_ativo = ""
    if a.rede:
        os.environ["LOGFILTER_REDE"] = "1"
        if not a.sem_token:
            token_ativo = a.token or os.environ.get("LOGFILTER_TOKEN") or secrets.token_urlsafe(12)
            os.environ["LOGFILTER_TOKEN"] = token_ativo
    elif a.token:
        token_ativo = a.token
        os.environ["LOGFILTER_TOKEN"] = token_ativo

    host = "0.0.0.0" if a.rede else "127.0.0.1"
    porta = porta_livre(host, a.porta)

    print(f"Filtro de logs v{VERSAO}")
    if a.pasta:
        try:
            n = _carregar_pasta(a.pasta)
            print(f"  {n} entradas carregadas de {a.pasta}")
        except Exception as exc:  # HTTPException do backend
            print(f"  Não foi possível carregar {a.pasta}: {getattr(exc, 'detail', exc)}")
    else:
        try:
            p = carregar_automatico()
            print(f"  {len(STATE['entradas'])} entradas carregadas de {p}" if p
                  else "  Pasta Área de Trabalho\\29\\29 não encontrada: carregue os logs pela tela.")
        except Exception as exc:
            print(f"  Falha na carga automática: {getattr(exc, 'detail', exc)}")

    url = f"http://127.0.0.1:{porta}" + (f"/?token={token_ativo}" if token_ativo else "")
    print(f"  Abra no navegador: {url}")
    if a.rede:
        rede_url = f"http://{ip_local()}:{porta}" + (f"/?token={token_ativo}" if token_ativo else "")
        print(f"  Outras máquinas da rede: {rede_url}")
        if token_ativo:
            print(f"  Token de acesso (--rede): {token_ativo}")
        else:
            print("  Atenção: --sem-token ativo! Qualquer pessoa na rede pode ver os logs (CPF, placas, NSU).")
    print("  Feche esta janela (ou Ctrl+C) para encerrar.\n")

    if not a.sem_navegador:
        threading.Thread(target=lambda: (time.sleep(1.2), webbrowser.open(url)), daemon=True).start()

    uvicorn.run(app, host=host, port=porta, log_level="warning", log_config=None)


if __name__ == "__main__":
    main()
