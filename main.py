"""API de filtro dos logs webPostoSIGAFServer.

Executar:  LOG_DIR=./29 uvicorn app.main:app --reload
Docs interativas: http://localhost:8000/docs
"""
from __future__ import annotations

import csv
import io
import json
import os
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse

from .filtros import Filtro, filtrar, resumir_vendas, resumo_geral
from .parser import carregar, ler_arquivo

app = FastAPI(title="Filtro de logs - webPostoSIGAFServer", version="1.0.0")

# Estado em memória (os 10 arquivos do exemplo somam ~15 mil entradas; cabe com folga).
STATE: dict = {"entradas": [], "arquivos": [], "origem": None}


def _csv_set(v: Optional[str], lower: bool = False, upper: bool = False) -> Optional[set[str]]:
    if not v:
        return None
    itens = {x.strip() for x in v.split(",") if x.strip()}
    if lower:
        itens = {x.lower() for x in itens}
    if upper:
        itens = {x.upper() for x in itens}
    return itens or None


def _dt(v: Optional[str]) -> Optional[datetime]:
    if not v:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(v, fmt)
        except ValueError:
            continue
    raise HTTPException(422, f"Data/hora inválida: {v!r} (use AAAA-MM-DD HH:MM:SS)")


def filtro_params(
    inicio: Optional[str] = Query(None, description="AAAA-MM-DD HH:MM:SS"),
    fim: Optional[str] = Query(None),
    tipos: Optional[str] = Query(None, description="REQUISICAO,SQL_INSERT,SQL_UPDATE,RETORNO,RETORNO_NFCE,NFCE_STATUS,ALERTA,ERRO,SISTEMA,..."),
    niveis: Optional[str] = Query(None, description="INFO,WARN,ERROR"),
    tabelas: Optional[str] = Query(None, description="pedido,abastecimentos,nfce,..."),
    operacoes: Optional[str] = Query(None, description="INSERT,UPDATE,DELETE"),
    funcoes: Optional[str] = Query(None, description="GERAR_VENDA_COMPLETA,..."),
    arquivo: Optional[str] = None,
    texto: Optional[str] = Query(None, description="contém (case-insensitive)"),
    regex: Optional[str] = None,
    excluir_texto: Optional[str] = None,
    bomba: Optional[str] = None,
    cpf_funcionario: Optional[str] = None,
    funcionario: Optional[str] = Query(None, description="nome (ou parte) do funcionário, conforme o cadastro de nomes"),
    frentista: Optional[str] = Query(None, description="código do frentista (idfrentista), ex.: 00117"),
    placa: Optional[str] = None,
    id_venda: Optional[str] = None,
    venda_seq: Optional[int] = None,
    valor_min: Optional[float] = None,
    valor_max: Optional[float] = None,
    turno: Optional[str] = None,
) -> Filtro:
    try:
        return Filtro(
            inicio=_dt(inicio), fim=_dt(fim),
            tipos=_csv_set(tipos, upper=True), niveis=_csv_set(niveis, upper=True),
            tabelas=_csv_set(tabelas, lower=True), operacoes=_csv_set(operacoes, upper=True),
            funcoes=_csv_set(funcoes, upper=True), arquivo=arquivo, texto=texto, regex=regex,
            excluir_texto=excluir_texto, bomba=bomba, cpf_funcionario=cpf_funcionario, funcionario=funcionario,
            frentista=frentista, placa=placa, id_venda=id_venda, venda_seq=venda_seq,
            valor_min=valor_min, valor_max=valor_max, turno=turno,
        )
    except Exception as exc:  # regex inválida etc.
        raise HTTPException(422, f"Filtro inválido: {exc}")


def _exigir_dados():
    if not STATE["entradas"]:
        raise HTTPException(409, "Nenhum log carregado. Use POST /carregar ou defina LOG_DIR.")
    return STATE["entradas"]


def _carregar_pasta(pasta: str) -> int:
    p = Path(pasta)
    if not p.is_dir():
        raise HTTPException(404, f"Pasta não encontrada: {pasta}")
    arqs = [(f.name, ler_arquivo(f)) for f in sorted(p.rglob("*.txt"))]
    if not arqs:
        raise HTTPException(404, "Nenhum .txt na pasta")
    STATE["entradas"] = carregar(arqs)
    STATE["arquivos"] = [n for n, _ in arqs]
    STATE["origem"] = str(p)
    return len(STATE["entradas"])


@app.on_event("startup")
def _startup():
    if os.environ.get("LOG_DIR"):
        _carregar_pasta(os.environ["LOG_DIR"])


# ------------------------------------------------------------------ carga

@app.post("/carregar", summary="Envia .txt (um ou vários) ou um .zip com os logs")
async def carregar_upload(arquivos: list[UploadFile] = File(...)):
    pares = []
    for up in arquivos:
        data = await up.read()
        if up.filename.lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for n in z.namelist():
                    if n.lower().endswith(".txt"):
                        pares.append((Path(n).name, ler_arquivo(z.read(n))))
        else:
            pares.append((up.filename, ler_arquivo(data)))
    if not pares:
        raise HTTPException(422, "Nenhum arquivo .txt encontrado no envio")
    STATE["entradas"] = carregar(pares)
    STATE["arquivos"] = [n for n, _ in pares]
    STATE["origem"] = None  # envio manual
    return {"arquivos": STATE["arquivos"], "entradas": len(STATE["entradas"])}


@app.post("/carregar-pasta", summary="Carrega todos os .txt de uma pasta do servidor")
def carregar_pasta(caminho: str):
    return {"entradas": _carregar_pasta(caminho), "arquivos": STATE["arquivos"]}


# ------------------------------------------------------------------ consultas

@app.get("/entradas", summary="Entradas de log filtradas (paginado)")
def entradas(f: Filtro = Depends(filtro_params),
             limit: int = Query(100, ge=1, le=5000), offset: int = Query(0, ge=0),
             mascarar: bool = False, max_texto: Optional[int] = Query(600, ge=0),
             ordem: str = Query("asc", pattern="^(asc|desc)$")):
    res = filtrar(_exigir_dados(), f)
    if ordem == "desc":
        res = res[::-1]
    pagina = res[offset: offset + limit]
    return {"total": len(res), "limit": limit, "offset": offset,
            "itens": [e.to_dict(mascarar, max_texto or None) for e in pagina]}


@app.get("/vendas", summary="Uma linha por venda (bloco GERAR_VENDA_COMPLETA)")
def vendas(f: Filtro = Depends(filtro_params), somente_alertas: bool = False,
           limit: int = Query(200, ge=1, le=5000), offset: int = Query(0, ge=0)):
    res = resumir_vendas(filtrar(_exigir_dados(), f))
    if somente_alertas:
        res = [v for v in res if v["alertas"]]
    return {"total": len(res), "itens": res[offset: offset + limit]}


@app.get("/vendas/{venda_seq}", summary="Todas as entradas de uma venda")
def venda_detalhe(venda_seq: int, mascarar: bool = False):
    es = [e for e in _exigir_dados() if e.venda_seq == venda_seq]
    if not es:
        raise HTTPException(404, "Venda não encontrada")
    return {"resumo": resumir_vendas(es)[0], "entradas": [e.to_dict(mascarar, 2000) for e in es]}


@app.get("/anomalias", summary="Vendas com alerta + entradas WARN/ERROR fora de venda")
def anomalias(f: Filtro = Depends(filtro_params)):
    es = filtrar(_exigir_dados(), f)
    return {
        "vendas_com_alerta": [v for v in resumir_vendas(es) if v["alertas"]],
        "eventos_warn_error": [e.to_dict(True, 500) for e in es if e.nivel in ("WARN", "ERROR")],
    }


@app.get("/resumo", summary="Contagens e totais do recorte filtrado")
def resumo(f: Filtro = Depends(filtro_params)):
    return resumo_geral(filtrar(_exigir_dados(), f))


@app.get("/exportar", summary="Exporta o recorte filtrado em CSV ou JSONL")
def exportar(f: Filtro = Depends(filtro_params), formato: str = Query("csv", pattern="^(csv|jsonl)$"),
             mascarar: bool = True):
    res = filtrar(_exigir_dados(), f)
    if formato == "jsonl":
        corpo = "\n".join(json.dumps(e.to_dict(mascarar), ensure_ascii=False) for e in res)
        return StreamingResponse(iter([corpo]), media_type="application/x-ndjson",
                                 headers={"Content-Disposition": "attachment; filename=logs_filtrados.jsonl"})
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["ts", "arquivo", "tipo", "nivel", "operacao", "tabela", "funcao", "venda_seq", "texto"])
    for e in res:
        d = e.to_dict(mascarar)
        w.writerow([d["ts"], d["arquivo"], d["tipo"], d["nivel"], d["operacao"] or "", d["tabela"] or "",
                    d["funcao"] or "", d["venda_seq"] or "", d["texto"].replace("\n", " ⏎ ")])
    return StreamingResponse(iter(["\ufeff" + buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": "attachment; filename=logs_filtrados.csv"})
