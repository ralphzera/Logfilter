"""Filtros sobre entradas de log, visão agregada de vendas e anomalias."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Optional

from .parser import Entry

# CPF -> nome do funcionário (preenchido pelo servidor a partir do cadastro de nomes)
NOMES: dict[str, str] = {}


def norm(s: str) -> str:
    """minúsculas e sem acentos, para comparar nomes."""
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn").lower().strip()


@dataclass
class Filtro:
    inicio: Optional[datetime] = None
    fim: Optional[datetime] = None
    tipos: Optional[set[str]] = None          # REQUISICAO, SQL_INSERT, SQL_UPDATE, RETORNO, NFCE_STATUS, ALERTA ...
    niveis: Optional[set[str]] = None         # INFO, WARN, ERROR
    tabelas: Optional[set[str]] = None        # pedido, abastecimentos, nfce ...
    operacoes: Optional[set[str]] = None      # INSERT, UPDATE, DELETE
    funcoes: Optional[set[str]] = None
    arquivo: Optional[str] = None
    texto: Optional[str] = None               # substring (case-insensitive)
    regex: Optional[str] = None
    excluir_texto: Optional[str] = None
    bomba: Optional[str] = None
    cpf_funcionario: Optional[str] = None
    funcionario: Optional[str] = None         # nome (ou parte do nome) do funcionário
    frentista: Optional[str] = None
    placa: Optional[str] = None
    id_venda: Optional[str] = None
    venda_seq: Optional[int] = None
    valor_min: Optional[float] = None
    valor_max: Optional[float] = None
    turno: Optional[str] = None

    def __post_init__(self):
        if self.regex and len(self.regex) > 250:
            raise ValueError("Expressão regular muito longa (máx. 250 caracteres)")
        self._rx = re.compile(self.regex, re.I | re.S) if self.regex else None
        self._t = self.texto.lower() if self.texto else None
        self._x = self.excluir_texto.lower() if self.excluir_texto else None


def _valor_entrada(e: Entry) -> Optional[float]:
    c = e.campos
    for k in ("total", "valortotal", "valor_pago"):
        if c.get(k) is not None:
            return c[k]
    return None


def casa(e: Entry, f: Filtro, vendas_ok: Optional[set[int]] = None) -> bool:
    if f.inicio and e.ts < f.inicio:
        return False
    if f.fim and e.ts > f.fim:
        return False
    if f.tipos and e.tipo not in f.tipos:
        return False
    if f.niveis and e.nivel not in f.niveis:
        return False
    if f.tabelas and (e.tabela or "").lower() not in f.tabelas:
        return False
    if f.operacoes and (e.operacao or "") not in f.operacoes:
        return False
    if f.funcoes and (e.funcao or "") not in f.funcoes:
        return False
    if f.arquivo and f.arquivo not in e.arquivo:
        return False
    if f.venda_seq is not None and e.venda_seq != f.venda_seq:
        return False
    if vendas_ok is not None and e.venda_seq not in vendas_ok:
        return False
    if f._t and f._t not in e.texto.lower():
        return False
    if f._x and f._x in e.texto.lower():
        return False
    if f._rx and not f._rx.search(e.texto):
        return False
    if f.valor_min is not None or f.valor_max is not None:
        v = _valor_entrada(e)
        if v is None:
            return False
        if f.valor_min is not None and v < f.valor_min:
            return False
        if f.valor_max is not None and v > f.valor_max:
            return False
    if f.turno and (e.campos.get("turno") or "").lower() != f.turno.lower():
        return False
    return True


def vendas_que_casam(entradas: list[Entry], f: Filtro) -> Optional[set[int]]:
    """Filtros de 'contexto de venda' (bomba, funcionário, placa, id_venda):
    selecionam o bloco inteiro da venda, não só a linha que contém o campo."""
    if not any([f.bomba, f.cpf_funcionario, f.funcionario, f.frentista, f.placa, f.id_venda]):
        return None
    ok: set[int] = set()
    por_venda: dict[int, dict] = defaultdict(lambda: defaultdict(set))
    for e in entradas:
        if e.venda_seq is None:
            continue
        c = e.campos
        d = por_venda[e.venda_seq]
        if c.get("bomba"):
            d["bomba"].add(c["bomba"].lstrip("0") or "0")
        if c.get("cpf_funcionario"):
            d["cpf"].add(c["cpf_funcionario"])
        if c.get("frentista"):
            d["frentista"].add(c["frentista"].lstrip("0") or "0")
        if c.get("placa"):
            d["placa"].add(c["placa"].upper())
        if c.get("id_venda"):
            d["id_venda"].add(str(c["id_venda"]))
    for seq, d in por_venda.items():
        if f.bomba and (f.bomba.lstrip("0") or "0") not in d["bomba"]:
            continue
        if f.cpf_funcionario and re.sub(r"\D", "", f.cpf_funcionario) not in d["cpf"]:
            continue
        if f.funcionario:
            q = norm(f.funcionario)
            if not any(q in norm(NOMES.get(c, "")) for c in d["cpf"]):
                continue
        if f.frentista and (f.frentista.lstrip("0") or "0") not in d["frentista"]:
            continue
        if f.placa and f.placa.upper() not in d["placa"]:
            continue
        if f.id_venda and str(f.id_venda) not in d["id_venda"]:
            continue
        ok.add(seq)
    return ok


def filtrar(entradas: list[Entry], f: Filtro) -> list[Entry]:
    vendas_ok = vendas_que_casam(entradas, f)
    return [e for e in entradas if casa(e, f, vendas_ok)]


# ---------------------------------------------------------------- vendas

def resumir_vendas(entradas: Iterable[Entry]) -> list[dict]:
    blocos: dict[int, list[Entry]] = defaultdict(list)
    for e in entradas:
        if e.venda_seq is not None:
            blocos[e.venda_seq].append(e)
    out = []
    for seq, es in sorted(blocos.items()):
        req = next((e for e in es if e.funcao == "GERAR_VENDA_COMPLETA"), None)
        v = {
            "venda_seq": seq,
            "inicio": es[0].ts.isoformat(sep=" ", timespec="milliseconds"),
            "fim": es[-1].ts.isoformat(sep=" ", timespec="milliseconds"),
            "duracao_s": round((es[-1].ts - es[0].ts).total_seconds(), 3),
            "arquivo": es[0].arquivo,
            "cpf_funcionario": None, "placa": None, "pagamentos": [], "valor_pago": None,
            "abastecimentos": [], "bomba": None, "produto": None, "litros": None,
            "total_abastecimento": None, "frentista": None, "turno": None,
            "valor_pedido": None, "cupom": None, "id_venda": None,
            "nfce_status": None, "chave_nfe": None, "ret": None, "mensagem": None,
            "qtd_entradas": len(es),
        }
        if req:
            for k in ("cpf_funcionario", "placa", "pagamentos", "valor_pago", "abastecimentos"):
                v[k] = req.campos.get(k)
        abast: dict = {}  # controle -> último UPDATE (o log repete o UPDATE de cada abastecimento)
        for e in es:
            c = e.campos
            if e.tipo == "SQL_UPDATE" and e.tabela == "abastecimentos":
                abast[c.get("controle") or e.idx] = c
            elif e.tipo == "SQL_UPDATE" and e.tabela == "pedido":
                if c.get("valortotal") is not None:
                    v["valor_pedido"] = c["valortotal"]
                if c.get("cupom") and c["cupom"] != "null":
                    v["cupom"] = c["cupom"]
            elif e.tipo == "NFCE_STATUS":
                v["nfce_status"] = c.get("status_codigo")
                v["chave_nfe"] = c.get("chave_nfe")
            elif e.tipo == "RETORNO":
                v["ret"] = c.get("ret")
                v["mensagem"] = c.get("mensagem") or v["mensagem"]
                if c.get("id_venda"):
                    v["id_venda"] = c["id_venda"]
        if abast:
            cs = list(abast.values())
            v["total_abastecimento"] = round(sum(c.get("total") or 0 for c in cs), 2)
            v["litros"] = round(sum(c.get("litros") or 0 for c in cs), 3)
            v["bomba"] = "+".join(dict.fromkeys(c["bomba"] for c in cs if c.get("bomba"))) or None
            v["produto"] = "+".join(dict.fromkeys(c["produto"] for c in cs if c.get("produto"))) or None
            v["frentista"] = next((c["frentista"] for c in cs if c.get("frentista")), None)
            v["turno"] = next((c["turno"] for c in cs if c.get("turno")), None)
            v["qtd_abastecimentos"] = len(cs)
        v["alertas"] = _alertas_venda(v)
        out.append(v)

    nsu_por_venda: dict[str, list[int]] = defaultdict(list)
    for v in out:
        vistos_na_venda: set[str] = set()
        for p in v.get("pagamentos") or []:
            nsu = str(p.get("nsu") or "").strip()
            if nsu and nsu not in vistos_na_venda:
                vistos_na_venda.add(nsu)
                nsu_por_venda[nsu].append(v["venda_seq"])

    for v in out:
        vistos_na_venda = set()
        for p in v.get("pagamentos") or []:
            nsu = str(p.get("nsu") or "").strip()
            if nsu and nsu not in vistos_na_venda:
                vistos_na_venda.add(nsu)
                seqs = nsu_por_venda.get(nsu, [])
                if len(seqs) > 1:
                    v["alertas"].append(f"NSU duplicado ({nsu}) nas vendas {', '.join(map(str, seqs))}")

    return out


def _alertas_venda(v: dict) -> list[str]:
    a = []
    if v["ret"] not in (0, None):
        a.append(f"RET={v['ret']}: {v['mensagem']}")
    if v["nfce_status"] not in (100, None):
        a.append(f"NFC-e status {v['nfce_status']}")
    if v["nfce_status"] is None and v["ret"] == 0:
        a.append("venda concluída sem status NFC-e no log")
    if v["valor_pago"] is not None and v["total_abastecimento"] is not None:
        if abs(v["valor_pago"] - v["total_abastecimento"]) > 0.01:
            a.append(f"pagamento {v['valor_pago']:.2f} ≠ abastecimento {v['total_abastecimento']:.2f}")
    if v["valor_pedido"] is not None and v["valor_pago"] is not None:
        if abs(v["valor_pago"] - v["valor_pedido"]) > 0.01:
            a.append(f"pagamento {v['valor_pago']:.2f} ≠ pedido {v['valor_pedido']:.2f}")
    return a


def resumo_geral(entradas: list[Entry]) -> dict:
    vendas = resumir_vendas(entradas)
    por_bomba = Counter()
    valor_por_bomba: dict[str, float] = defaultdict(float)
    por_func = Counter()
    for v in vendas:
        for b in (v["bomba"] or "").split("+"):
            if b:
                b = b.lstrip("0") or "0"
                por_bomba[b] += 1
                valor_por_bomba[b] += (v["total_abastecimento"] or 0) / max(1, len((v["bomba"] or "").split("+")))
        if v["cpf_funcionario"]:
            por_func[v["cpf_funcionario"]] += 1
    return {
        "total_entradas": len(entradas),
        "periodo": [entradas[0].ts.isoformat(sep=" "), entradas[-1].ts.isoformat(sep=" ")] if entradas else None,
        "por_tipo": dict(Counter(e.tipo for e in entradas)),
        "por_nivel": dict(Counter(e.nivel for e in entradas)),
        "por_tabela": dict(Counter(f"{e.operacao}:{e.tabela}" for e in entradas if e.tabela)),
        "vendas": len(vendas),
        "vendas_com_alerta": sum(1 for v in vendas if v["alertas"]),
        "valor_pago_total": round(sum(v["valor_pago"] or 0 for v in vendas), 2),
        "vendas_por_bomba": dict(por_bomba),
        "valor_por_bomba": {k: round(x, 2) for k, x in valor_por_bomba.items()},
        "vendas_por_funcionario": dict(por_func),
    }
