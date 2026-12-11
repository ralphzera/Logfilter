# -*- mode: python ; coding: utf-8 -*-
# Gera um único executável (dist/LogFilter.exe no Windows, dist/LogFilter no Linux).
from PyInstaller.utils.hooks import collect_submodules

hidden = (collect_submodules("uvicorn") + collect_submodules("app")
          + ["multipart", "python_multipart", "email.mime.multipart"])

a = Analysis(
    ["run.py"],
    pathex=["."],
    datas=[("frontend", "frontend")],
    hiddenimports=hidden,
    excludes=["pytest", "httpx", "tkinter", "matplotlib", "numpy", "pandas", "PIL"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="LogFilter",
    console=True,          # mostra a janela com o endereço; fechar a janela encerra o programa
    upx=False,
    runtime_tmpdir=None,
)
