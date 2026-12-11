"""API de filtro dos logs webPostoSIGAFServer.

Executar:  LOG_DIR=./29 uvicorn app.main:app --reload
Docs interativas: http://localhost:8000/docs
"""
from __future__ import annotations

import csv
import io
import json
import os
import secrets
import threading
import zipfile
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse

from .filtros import NOMES, Filtro, filtrar, resumir_vendas, resumo_geral
from .parser import carregar, ler_arquivo, mascarar_pii

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_ZIP_ENTRIES = 200
MAX_UNCOMPRESSED_BYTES = 150 * 1024 * 1024
PUBLIC_STATIC_PATHS = {"/", "/index.html", "/app.css", "/app.js", "/favicon.ico"}

# Estado em memória protegido por lock (os logs do exemplo somam ~15 mil entradas; cabe com folga).
STATE: dict = {"entradas": [], "arquivos": [], "origem": None}
STATE_LOCK = threading.RLock()


def _carregar_pasta(pasta: str) -> int:
    p = Path(pasta)
    if not p.is_dir():
        raise HTTPException(404, f"Pasta não encontrada: {pasta}")
    arqs = [(f.name, ler_arquivo(f)) for f in sorted(p.rglob("*.txt"))]
    if not arqs:
        raise HTTPException(404, "Nenhum .txt na pasta")
    entradas_lidas = carregar(arqs)
    with STATE_LOCK:
        STATE["entradas"] = entradas_lidas
        STATE["arquivos"] = [n for n, _ in arqs]
        STATE["origem"] = str(p)
        return len(STATE["entradas"])


@asynccontextmanager
async def lifespan(_app: FastAPI):
    log_dir = os.environ.get("LOG_DIR")
    if log_dir:
        _carregar_pasta(log_dir)
    yield


app = FastAPI(title="Filtro de logs - webPostoSIGAFServer", version="2.0.0", lifespan=lifespan)


def _extrair_token(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return (
        request.headers.get("x-api-token")
        or request.query_params.get("token")
        or request.cookies.get("logfilter_token")
        or ""
    ).strip()


@app.middleware("http")
async def middleware_token_rede(request: Request, call_next):
    expected = os.environ.get("LOGFILTER_TOKEN", "").strip()
    if not expected:
        return await call_next(request)

    path = request.url.path
    if path in PUBLIC_STATIC_PATHS:
        response = await call_next(request)
        q_token = (request.query_params.get("token") or "").strip()
        if q_token and secrets.compare_digest(q_token, expected):
            response.set_cookie("logfilter_token", expected, httponly=True, samesite="lax")
        return response

    provided = _extrair_token(request)
    if not provided or not secrets.compare_digest(provided, expected):
        return JSONResponse(
            status_code=401,
            content={"detail": "Token de acesso obrigatório em modo rede"},
        )
    return await call_next(request)


def _csv_safe(v):
    if isinstance(v, str) and v and v[0] in ("=", "+", "-", "@", "\t", "\r"):
        try:
            float(v.replace(",", "."))
        except ValueError:
            return "'" + v
    return v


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
    with STATE_LOCK:
        if not STATE["entradas"]:
            raise HTTPException(409, "Nenhum log carregado. Use POST /carregar ou defina LOG_DIR.")
        return list(STATE["entradas"])


# ------------------------------------------------------------------ carga

@app.post("/carregar", summary="Envia .txt (um ou vários) ou um .zip com os logs")
async def carregar_upload(arquivos: list[UploadFile] = File(...)):
    pares = []
    total_upload = 0
    for up in arquivos:
        data = await up.read()
        total_upload += len(data)
        if total_upload > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Tamanho máximo de envio excedido (50 MB).")
        nome_up = up.filename or "arquivo.txt"
        if nome_up.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    infos = z.infolist()
                    if len(infos) > MAX_ZIP_ENTRIES:
                        raise HTTPException(413, f"Arquivo ZIP excede o limite de {MAX_ZIP_ENTRIES} entradas.")
                    if sum(info.file_size for info in infos) > MAX_UNCOMPRESSED_BYTES:
                        raise HTTPException(413, "Conteúdo descompactado do ZIP excede o limite de 150 MB.")
                    for info in infos:
                        if not info.is_dir() and info.filename.lower().endswith(".txt"):
                            pares.append((Path(info.filename).name, ler_arquivo(z.read(info.filename))))
            except zipfile.BadZipFile:
                raise HTTPException(422, f"Arquivo ZIP inválido ou corrompido: {nome_up}")
        else:
            pares.append((Path(nome_up).name, ler_arquivo(data)))
    if not pares:
        raise HTTPException(422, "Nenhum arquivo .txt encontrado no envio")
    entradas_lidas = carregar(pares)
    with STATE_LOCK:
        STATE["entradas"] = entradas_lidas
        STATE["arquivos"] = [n for n, _ in pares]
        STATE["origem"] = None  # envio manual
        return {"arquivos": list(STATE["arquivos"]), "entradas": len(STATE["entradas"])}


@app.post("/carregar-pasta", summary="Carrega todos os .txt de uma pasta do servidor")
def carregar_pasta(caminho: str):
    if os.environ.get("LOGFILTER_REDE") == "1":
        raise HTTPException(
            403,
            "Carregamento de pasta do servidor bloqueado em modo rede. Use o envio de arquivos (/carregar).",
        )
    n = _carregar_pasta(caminho)
    with STATE_LOCK:
        return {"entradas": n, "arquivos": list(STATE["arquivos"])}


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
    resumo = resumir_vendas(es)[0]
    if mascarar:
        if resumo.get("cpf_funcionario"):
            resumo["cpf_funcionario"] = mascarar_pii(resumo["cpf_funcionario"])
        pags = []
        for p in resumo.get("pagamentos") or []:
            pc = dict(p)
            if pc.get("nsu"):
                pc["nsu"] = "***"
            if pc.get("autorizacao"):
                pc["autorizacao"] = "***"
            pags.append(pc)
        resumo["pagamentos"] = pags
    return {"resumo": resumo, "entradas": [e.to_dict(mascarar, 2000) for e in es]}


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
        w.writerow([
            d["ts"],
            _csv_safe(d["arquivo"]),
            _csv_safe(d["tipo"]),
            _csv_safe(d["nivel"]),
            _csv_safe(d["operacao"] or ""),
            _csv_safe(d["tabela"] or ""),
            _csv_safe(d["funcao"] or ""),
            d["venda_seq"] or "",
            _csv_safe(d["texto"].replace("\n", " ⏎ ")),
        ])
    return StreamingResponse(iter(["\ufeff" + buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": "attachment; filename=logs_filtrados.csv"})


@app.get("/exportar-vendas", summary="Exporta as vendas filtradas em CSV")
def exportar_vendas(f: Filtro = Depends(filtro_params), somente_alertas: bool = False, mascarar: bool = True):
    res = resumir_vendas(filtrar(_exigir_dados(), f))
    if somente_alertas:
        res = [v for v in res if v["alertas"]]
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow([
        "venda_seq", "inicio", "fim", "duracao_s", "bomba", "funcionario", "cpf_funcionario",
        "frentista", "turno", "placa", "litros", "total_abastecimento", "valor_pedido",
        "valor_pago", "nfce_status", "ret", "id_venda", "cupom", "alertas",
    ])
    for v in res:
        cpf = v.get("cpf_funcionario") or ""
        nome = NOMES.get(cpf, "")
        cpf_out = mascarar_pii(cpf) if (mascarar and cpf) else cpf
        alertas_txt = " | ".join(v.get("alertas") or [])
        w.writerow([
            v["venda_seq"],
            v["inicio"],
            v["fim"],
            v["duracao_s"],
            _csv_safe(v.get("bomba") or ""),
            _csv_safe(nome),
            _csv_safe(cpf_out),
            _csv_safe(v.get("frentista") or ""),
            _csv_safe(v.get("turno") or ""),
            _csv_safe(v.get("placa") or ""),
            v.get("litros") if v.get("litros") is not None else "",
            v.get("total_abastecimento") if v.get("total_abastecimento") is not None else "",
            v.get("valor_pedido") if v.get("valor_pedido") is not None else "",
            v.get("valor_pago") if v.get("valor_pago") is not None else "",
            v.get("nfce_status") if v.get("nfce_status") is not None else "",
            v.get("ret") if v.get("ret") is not None else "",
            _csv_safe(v.get("id_venda") or ""),
            _csv_safe(v.get("cupom") or ""),
            _csv_safe(alertas_txt),
        ])
    return StreamingResponse(
        iter(["\ufeff" + buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=vendas_filtradas.csv"},
    )
