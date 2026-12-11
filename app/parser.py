"""Parser dos logs webPostoSIGAFServer_*.txt.

Formato observado:
  - Arquivos em cp1252, quebra de linha CRLF.
  - Cada entrada começa com 'YYYY-MM-DD HH:MM:SS.mmm ' e pode ter linhas de
    continuação (SQL com texto de cupom, retorno da SEFAZ etc.).
  - Uma venda começa em 'Funcao:GERAR_VENDA_COMPLETA' e vai até a próxima 'Funcao:'.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, Iterator, Optional

TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}) (.*)$")
FUNCAO_RE = re.compile(r"^Funcao:(\w+)\s+-Pacote:(.*?)\s+-Token:(.*)$", re.S)
SQL_RE = re.compile(
    r"^SQL-(INSERT|UPDATE|DELETE): (?:INSERT INTO|UPDATE|DELETE FROM)\s+(\w+)", re.S
)
RETORNO_JSON_RE = re.compile(r"^Retorno:\s*(\{[^\n]*\})")
STATUS_NFCE_RE = re.compile(r"Status Codigo:\s*(\d+)\s*\nStatus Descricao:\s*([^\n]*)")
CHNFE_RE = re.compile(r"chNFe:\s*(\d{44})")

CPF_RE = re.compile(r"\b\d{11}\b")
CNPJ_RE = re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")
NSU_RE = re.compile(r'("(?:NSU|AUTORIZACAO)"\s*:\s*")([^"]+)(")')


def _kv(sql: str, col: str) -> Optional[str]:
    """Extrai `col = valor` de um UPDATE (valor entre aspas ou numérico)."""
    m = re.search(rf"\b{re.escape(col)}\s*=\s*('(?:[^']*)'|[^,\s]+)", sql)
    if not m:
        return None
    v = m.group(1)
    return v[1:-1] if v.startswith("'") else v


@dataclass
class Entry:
    idx: int
    arquivo: str
    ts: datetime
    tipo: str            # classificação do evento
    texto: str           # corpo completo (pode ter várias linhas)
    nivel: str = "INFO"  # INFO | WARN | ERROR
    tabela: Optional[str] = None
    operacao: Optional[str] = None
    funcao: Optional[str] = None
    venda_seq: Optional[int] = None  # nº sequencial da venda no dia (bloco)
    campos: dict = field(default_factory=dict)

    def to_dict(self, mascarar: bool = False, max_texto: int | None = None) -> dict:
        texto = mascarar_pii(self.texto) if mascarar else self.texto
        if max_texto and len(texto) > max_texto:
            texto = texto[:max_texto] + f"… [+{len(texto) - max_texto} chars]"
        campos = self.campos
        if mascarar:
            campos = {}
            for k, v in self.campos.items():
                if isinstance(v, str):
                    campos[k] = mascarar_pii(v)
                elif k == "pagamentos" and isinstance(v, list):
                    pags = []
                    for p in v:
                        pc = dict(p)
                        if pc.get("nsu"):
                            pc["nsu"] = "***"
                        if pc.get("autorizacao"):
                            pc["autorizacao"] = "***"
                        pags.append(pc)
                    campos[k] = pags
                else:
                    campos[k] = v
        return {
            "idx": self.idx,
            "arquivo": self.arquivo,
            "ts": self.ts.isoformat(sep=" ", timespec="milliseconds"),
            "tipo": self.tipo,
            "nivel": self.nivel,
            "tabela": self.tabela,
            "operacao": self.operacao,
            "funcao": self.funcao,
            "venda_seq": self.venda_seq,
            "campos": campos,
            "texto": texto,
        }


def mascarar_pii(s: str) -> str:
    """Mascara CPF/CNPJ/NSU/autorização para exportar logs sem expor dados."""
    s = NSU_RE.sub(lambda m: m.group(1) + "***" + m.group(3), s)
    s = CNPJ_RE.sub(lambda m: m.group(0)[:2] + ".***.***/****-**", s)
    s = CPF_RE.sub(lambda m: m.group(0)[:3] + ".***.***-" + m.group(0)[-2:], s)
    return s


def ler_arquivo(path_or_bytes, nome: str | None = None) -> str:
    data = path_or_bytes if isinstance(path_or_bytes, (bytes, bytearray)) else open(path_or_bytes, "rb").read()
    for enc in ("utf-8", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="replace")


def _classificar(corpo: str) -> tuple[str, str, dict, dict]:
    """Retorna (tipo, nivel, campos, extras) para o corpo da entrada."""
    extras: dict = {}
    campos: dict = {}
    nivel = "INFO"

    m = FUNCAO_RE.match(corpo)
    if m:
        extras["funcao"] = m.group(1)
        try:
            pacote = json.loads(m.group(2))
        except json.JSONDecodeError:
            pacote = {}
        campos["funcao"] = m.group(1)
        if m.group(1) == "GERAR_VENDA_COMPLETA":
            campos["cpf_funcionario"] = pacote.get("CPF_FUNCIONARIO")
            campos["placa"] = pacote.get("PLACA") or None
            campos["identificador"] = pacote.get("IDENTIFICADOR")
            pag = pacote.get("PAGAMENTOS") or []
            campos["pagamentos"] = [
                {"tipo": p.get("TIPO"), "tipo_cartao": p.get("TIPO_CARTAO"),
                 "bandeira": p.get("BANDEIRAERP") or p.get("BANDEIRA"),
                 "valor": _num(p.get("VALOR")),
                 "nsu": p.get("NSU"),
                 "autorizacao": p.get("AUTORIZACAO")} for p in pag
            ]
            campos["valor_pago"] = round(sum(p["valor"] or 0 for p in campos["pagamentos"]), 2)
            campos["abastecimentos"] = [a.get("CODIGO") for a in pacote.get("ABASTECIMENTOS") or []]
            campos["qtd_produtos_avulsos"] = len(pacote.get("PRODUTOS") or [])
        elif pacote:
            campos["pacote"] = pacote
        return "REQUISICAO", nivel, campos, extras

    m = SQL_RE.match(corpo)
    if m:
        extras["operacao"], extras["tabela"] = m.group(1), m.group(2)
        if m.group(2) == "abastecimentos" and m.group(1) == "UPDATE":
            campos.update({
                "bomba": _kv(corpo, "bomba"),
                "produto": _kv(corpo, "codpro"),
                "total": _num(_kv(corpo, "total")),
                "litros": _num(_kv(corpo, "qtdecbc")),
                "preco_unit": _num(_kv(corpo, "pu")),
                "frentista": _kv(corpo, "idfrentista"),
                "turno": _kv(corpo, "turno"),
                "encerrante": _num(_kv(corpo, "encerrante")),
                "hora_abastecimento": _kv(corpo, "abt_ts_abastecimento"),
                "controle": _kv(corpo.split(" WHERE ")[-1], "controle") if " WHERE " in corpo else None,
            })
        elif m.group(2) == "pedido" and m.group(1) == "UPDATE":
            campos.update({"valortotal": _num(_kv(corpo, "valortotal")),
                           "cupom": _kv(corpo, "cupom"),
                           "turno": _kv(corpo, "turno"),
                           "vendedor": _kv(corpo, "vendedor")})
        return f"SQL_{m.group(1)}", nivel, campos, extras

    m = RETORNO_JSON_RE.match(corpo)
    if m:
        try:
            j = json.loads(m.group(1))
        except json.JSONDecodeError:
            # o log traz ')}' no final do OBJ; tolera
            j = {}
            r = re.search(r'"RET"\s*:\s*(-?\d+)', m.group(1))
            if r:
                j["RET"] = int(r.group(1))
            v = re.search(r'"id_venda"\s*:\s*"(\d+)"', m.group(1))
            if v:
                j.setdefault("OBJ", {})["id_venda"] = v.group(1)
        campos["ret"] = j.get("RET")
        campos["mensagem"] = j.get("MEN")
        campos["id_venda"] = (j.get("OBJ") or {}).get("id_venda")
        if j.get("RET") not in (0, None):
            nivel = "ERROR"
        return "RETORNO", nivel, campos, extras

    if corpo.startswith("Retorno") and "Sucesso:" in corpo:
        return "RETORNO_NFCE", nivel, {"protocolo": corpo.split("Sucesso:")[-1].strip()}, extras

    m = STATUS_NFCE_RE.search(corpo)
    if corpo.startswith("Versao Layout") and m:
        campos["status_codigo"] = int(m.group(1))
        campos["status_desc"] = m.group(2).strip()
        c = CHNFE_RE.search(corpo)
        campos["chave_nfe"] = c.group(1) if c else None
        if campos["status_codigo"] != 100:
            nivel = "ERROR"
        return "NFCE_STATUS", nivel, campos, extras

    if corpo.startswith("NFCE -"):
        return "NFCE", nivel, campos, extras
    if corpo.startswith("atualizacao valores impostos"):
        return "IMPOSTOS", nivel, campos, extras
    if corpo.startswith(("SistemaGerenciamento", "EnviarPacoteJson")):
        return "SISTEMA", nivel, campos, extras
    if corpo.startswith("conexao_banco"):
        return "CONEXAO", nivel, campos, extras
    if "nao encontrado" in corpo.lower() or "nao autorizada" in corpo.lower():
        return "ALERTA", "WARN", campos, extras
    if re.search(r"\b(erro|exception|falha|timeout)\b", corpo, re.I):
        return "ERRO", "ERROR", campos, extras
    return "OUTRO", nivel, campos, extras


def _num(v) -> Optional[float]:
    if v is None:
        return None
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return None


def parse_texto(texto: str, arquivo: str) -> Iterator[Entry]:
    cur_ts = None
    cur_lines: list[str] = []

    def flush(idx: int):
        corpo = "\n".join(cur_lines).rstrip("\n")
        tipo, nivel, campos, extras = _classificar(corpo)
        return Entry(idx=idx, arquivo=arquivo, ts=cur_ts, tipo=tipo, texto=corpo, nivel=nivel,
                     tabela=extras.get("tabela"), operacao=extras.get("operacao"),
                     funcao=extras.get("funcao"), campos=campos)

    idx = 0
    for linha in texto.replace("\r\n", "\n").split("\n"):
        m = TS_RE.match(linha)
        if m:
            if cur_ts is not None:
                yield flush(idx)
                idx += 1
            cur_ts = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S.%f")
            cur_lines = [m.group(2)]
        elif cur_ts is not None:
            cur_lines.append(linha)
    if cur_ts is not None:
        yield flush(idx)


def carregar(arquivos: Iterable[tuple[str, str]]) -> list[Entry]:
    """arquivos: iterável de (nome, texto). Retorna entradas ordenadas por tempo
    com `venda_seq` atribuído (bloco iniciado em cada Funcao:GERAR_VENDA_COMPLETA)."""
    todas: list[Entry] = []
    for nome, texto in arquivos:
        todas.extend(parse_texto(texto, nome))
    todas.sort(key=lambda e: (e.ts, e.arquivo, e.idx))
    seq = 0
    atual: Optional[int] = None
    for i, e in enumerate(todas):
        e.idx = i
        if e.funcao == "GERAR_VENDA_COMPLETA":
            seq += 1
            atual = seq
        elif e.funcao:
            atual = None
        e.venda_seq = atual
    return todas
