"""Servidor único: API do backend (app.main) + interface web (pasta frontend/).

Acrescenta ao backend original: /status, /recarregar (carga automática de Área de Trabalho/29/29),
/funcionarios (cadastro de nomes usado pelo filtro por nome) e /historico (snapshots SQLite).
"""
from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Optional

from fastapi import Body, HTTPException
from fastapi.staticfiles import StaticFiles

from app import filtros
from app.filtros import resumo_geral
from app.historico import listar_cargas, remover_carga, salvar_carga
from app.main import STATE, STATE_LOCK, _carregar_pasta, app

PASTA_PADRAO = ("29", "29")  # Área de Trabalho / 29 / 29


def recurso(*partes: str) -> Path:
    """Caminho de um recurso, tanto rodando do código-fonte quanto do executável (PyInstaller)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base.joinpath(*partes)


# ------------------------------------------------------------------ Área de Trabalho -> 29/29

def _desktop_windows() -> Optional[Path]:
    """Pasta real da Área de Trabalho (acompanha OneDrive e o nome em português)."""
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

        g = GUID(0xB4BFCC3A, 0xDB2C, 0x424C, (ctypes.c_ubyte * 8)(0xB0, 0x29, 0x7F, 0xE9, 0x9A, 0x87, 0xC6, 0x41))
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out)) == 0:
            return Path(out.value)
    except Exception:
        pass
    return None


def desktops() -> list[Path]:
    home = Path(os.path.expanduser("~"))
    cands: list[Optional[Path]] = [_desktop_windows() if os.name == "nt" else None]
    nomes = ("Desktop", "Área de Trabalho", "Area de Trabalho", "Área de trabalho")
    cands += [home / n for n in nomes]
    for od in sorted(home.glob("OneDrive*")):
        cands += [od / n for n in nomes]
    if os.name == "nt":
        cands += [Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop"]
    vistos, res = set(), []
    for c in cands:
        if c and c not in vistos and c.is_dir():
            vistos.add(c)
            res.append(c)
    return res


def _tem_txt(p: Path) -> bool:
    return p.is_dir() and any(p.rglob("*.txt"))


def achar_pasta_logs() -> Optional[Path]:
    """LOGFILTER_DEFAULT_DIR; senão Área de Trabalho/29/29; senão Área de Trabalho/29."""
    custom = os.environ.get("LOGFILTER_DEFAULT_DIR", "").strip()
    if custom:
        cp = Path(custom)
        if _tem_txt(cp):
            return cp
    ds = desktops()
    for d in ds:
        if _tem_txt(d.joinpath(*PASTA_PADRAO)):
            return d.joinpath(*PASTA_PADRAO)
    for d in ds:
        if _tem_txt(d / PASTA_PADRAO[0]):
            return d / PASTA_PADRAO[0]
    return None


def carregar_automatico() -> Optional[str]:
    p = achar_pasta_logs()
    if not p:
        return None
    _carregar_pasta(str(p))
    return str(p)


# ------------------------------------------------------------------ cadastro de nomes

def _arquivo_nomes() -> Path:
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    alvo = base / "funcionarios.json"
    try:
        base.mkdir(parents=True, exist_ok=True)
        if alvo.exists() or os.access(base, os.W_OK):
            return alvo
    except OSError:
        pass
    alt = Path(os.path.expanduser("~")) / ".logfilter"
    alt.mkdir(parents=True, exist_ok=True)
    return alt / "funcionarios.json"


def _ler_nomes() -> dict[str, str]:
    try:
        d = json.loads(_arquivo_nomes().read_text(encoding="utf-8"))
        return {str(k): str(v).strip() for k, v in d.items() if str(v).strip()}
    except (OSError, ValueError):
        return {}


filtros.NOMES.update(_ler_nomes())


@app.get("/funcionarios", summary="Funcionários vistos nos logs + nomes cadastrados")
def funcionarios():
    with STATE_LOCK:
        entradas = list(STATE["entradas"])
    cpfs: dict[str, dict] = defaultdict(lambda: {"vendas": set(), "frentistas": set()})
    por_venda_cpf: dict[int, str] = {}
    for e in entradas:
        if e.venda_seq is not None and e.campos.get("cpf_funcionario"):
            por_venda_cpf[e.venda_seq] = e.campos["cpf_funcionario"]
    for e in entradas:
        cpf = por_venda_cpf.get(e.venda_seq) if e.venda_seq is not None else None
        if not cpf:
            continue
        cpfs[cpf]["vendas"].add(e.venda_seq)
        if e.campos.get("frentista"):
            cpfs[cpf]["frentistas"].add(e.campos["frentista"])
    for cpf in filtros.NOMES:
        cpfs[cpf]  # nomes cadastrados que não aparecem nesta carga
    itens = [{"cpf": c, "nome": filtros.NOMES.get(c, ""), "vendas": len(d["vendas"]),
              "frentistas": sorted(d["frentistas"])} for c, d in cpfs.items()]
    itens.sort(key=lambda i: (-i["vendas"], i["cpf"]))
    return {"itens": itens, "arquivo": str(_arquivo_nomes())}


@app.put("/funcionarios", summary="Salva o cadastro de nomes (CPF -> nome)")
def salvar_funcionarios(nomes: dict[str, str] = Body(..., embed=True)):
    limpo = {"".join(ch for ch in k if ch.isdigit()): v.strip() for k, v in nomes.items() if v and v.strip()}
    limpo.pop("", None)
    try:
        _arquivo_nomes().write_text(json.dumps(limpo, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        raise HTTPException(500, f"Não foi possível gravar o cadastro: {exc}")
    filtros.NOMES.clear()
    filtros.NOMES.update(limpo)
    return {"salvos": len(limpo)}


# ------------------------------------------------------------------ status / recarga

@app.get("/status", summary="Situação da carga atual (usado pela interface)")
def status():
    with STATE_LOCK:
        es = list(STATE["entradas"])
        arqs = list(STATE["arquivos"])
        origem = STATE.get("origem")
    return {
        "versao": "2.0.0",
        "modo_rede": os.environ.get("LOGFILTER_REDE") == "1",
        "carregado": bool(es),
        "arquivos": arqs,
        "entradas": len(es),
        "origem": origem,
        "pasta_padrao": os.environ.get("LOGFILTER_DEFAULT_DIR") or str(Path("Área de Trabalho", *PASTA_PADRAO)),
        "periodo": [es[0].ts.isoformat(sep=" "), es[-1].ts.isoformat(sep=" ")] if es else None,
    }


@app.post("/recarregar", summary="Lê de novo Área de Trabalho/29/29 (ou a última pasta carregada)")
def recarregar():
    with STATE_LOCK:
        origem = STATE.get("origem")
    if origem and Path(origem).is_dir():
        _carregar_pasta(origem)
        with STATE_LOCK:
            return {"origem": origem, "entradas": len(STATE["entradas"])}
    p = carregar_automatico()
    if not p:
        raise HTTPException(404, "Pasta não encontrada: Área de Trabalho\\29\\29. Carregue os arquivos manualmente.")
    with STATE_LOCK:
        return {"origem": p, "entradas": len(STATE["entradas"])}


# ------------------------------------------------------------------ histórico SQLite

@app.get("/historico", summary="Lista snapshots de cargas salvas no histórico SQLite")
def historico_listar():
    return {"itens": listar_cargas()}


@app.post("/historico", summary="Salva um snapshot resumido da carga atual no SQLite")
def historico_salvar(rotulo: Optional[str] = Body(None, embed=True)):
    st = status()
    if not st["carregado"]:
        raise HTTPException(409, "Nenhum log carregado para salvar no histórico.")
    with STATE_LOCK:
        es = list(STATE["entradas"])
    resumo = resumo_geral(es)
    item = salvar_carga(rotulo, st, resumo)
    return {"item": item}


@app.delete("/historico/{carga_id}", summary="Remove um snapshot do histórico")
def historico_remover(carga_id: int):
    if not remover_carga(carga_id):
        raise HTTPException(404, "Snapshot de histórico não encontrado")
    return {"removido": carga_id}


# Deve ser a última rota registrada: serve index.html, app.js, app.css.
app.mount("/", StaticFiles(directory=str(recurso("frontend")), html=True), name="ui")
