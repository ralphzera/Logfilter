"""Testes de fumaça contra os logs reais (defina LOG_DIR) + casos sintéticos."""
import os
from datetime import datetime
from pathlib import Path

import pytest

from app.filtros import Filtro, filtrar, resumir_vendas, resumo_geral
from app.parser import carregar, mascarar_pii, ler_arquivo, parse_texto

SINT = (
    "2026-10-29 10:00:00.000 Funcao:GERAR_VENDA_COMPLETA    -Pacote:{\"CPF_FUNCIONARIO\":\"22301423727\",\"PLACA\":\"ABC1234\","
    "\"PAGAMENTOS\":[{\"TIPO\":\"CARTAO\",\"BANDEIRAERP\":\"VISA\",\"VALOR\":\"50.00\",\"NSU\":\"999\"}],"
    "\"ABASTECIMENTOS\":[{\"CODIGO\":\"1\"}],\"PRODUTOS\":[]}    -Token:{}\r\n"
    "2026-10-29 10:00:01.000 SQL-UPDATE: UPDATE abastecimentos SET  total = 40,qtdecbc = 6.6,pu = 6.03,bomba = '004',codpro = '00001',idfrentista = '00117',turno = '1º TURNO' WHERE controle = 1\r\n"
    "2026-10-29 10:00:02.000 Retorno:{\"RET\":1,\"MEN\":\"Nfce nao autorizada\"}\r\n"
    "linha de continuação sem timestamp\r\n"
)


def test_multilinha_e_divergencia():
    es = carregar([("x.txt", SINT)])
    assert len(es) == 3 and "continuação" in es[2].texto
    v = resumir_vendas(es)[0]
    assert v["valor_pago"] == 50.0 and v["total_abastecimento"] == 40.0
    assert any("≠" in a for a in v["alertas"]) and any("RET=1" in a for a in v["alertas"])
    assert filtrar(es, Filtro(bomba="4")) and not filtrar(es, Filtro(bomba="9"))
    assert filtrar(es, Filtro(niveis={"ERROR"}))[0].tipo == "RETORNO"


def test_mascara():
    assert "22301423727" not in mascarar_pii("cpf 22301423727")


LOG_DIR = os.environ.get("LOG_DIR")


@pytest.mark.skipif(not LOG_DIR, reason="LOG_DIR não definido")
def test_logs_reais():
    arqs = [(f.name, ler_arquivo(f)) for f in sorted(Path(LOG_DIR).glob("*.txt"))]
    es = carregar(arqs)
    assert all(es[i].ts <= es[i + 1].ts for i in range(len(es) - 1))
    r = resumo_geral(es)
    print(r)
    assert r["vendas"] > 200


def test_filtro_por_nome_do_funcionario():
    from app import filtros
    filtros.NOMES.clear(); filtros.NOMES["22301423727"] = "João da Silva"
    es = carregar([("x.txt", SINT)])
    assert filtrar(es, Filtro(funcionario="joao"))      # sem acento e minúsculas
    assert filtrar(es, Filtro(funcionario="SILVA"))
    assert not filtrar(es, Filtro(funcionario="maria"))
    filtros.NOMES.clear()
