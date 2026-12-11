"""Testes unitários e de integração da API para o LogFilter v2.0."""
import io
import os
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import filtros
from app.main import STATE, _csv_safe
from app.parser import carregar, ler_arquivo, mascarar_pii
from server import app

SINT = (
    "2026-10-29 10:00:00.000 Funcao:GERAR_VENDA_COMPLETA    -Pacote:{\"CPF_FUNCIONARIO\":\"22301423727\",\"PLACA\":\"ABC1234\","
    "\"PAGAMENTOS\":[{\"TIPO\":\"CARTAO\",\"BANDEIRAERP\":\"VISA\",\"VALOR\":\"50.00\",\"NSU\":\"999\",\"AUTORIZACAO\":\"1122\"}],"
    "\"ABASTECIMENTOS\":[{\"CODIGO\":\"1\"}],\"PRODUTOS\":[]}    -Token:{}\r\n"
    "2026-10-29 10:00:01.000 SQL-UPDATE: UPDATE abastecimentos SET  total = 40,qtdecbc = 6.6,pu = 6.03,bomba = '004',codpro = '00001',idfrentista = '00117',turno = '1º TURNO' WHERE controle = 1\r\n"
    "2026-10-29 10:00:02.000 Retorno:{\"RET\":1,\"MEN\":\"Nfce nao autorizada\"}\r\n"
    "linha de continuação sem timestamp\r\n"
)


@pytest.fixture(autouse=True)
def _limpa_estado(monkeypatch, tmp_path):
    STATE["entradas"] = []
    STATE["arquivos"] = []
    STATE["origem"] = None
    filtros.NOMES.clear()
    monkeypatch.delenv("LOGFILTER_TOKEN", raising=False)
    monkeypatch.delenv("LOGFILTER_REDE", raising=False)
    monkeypatch.setenv("LOGFILTER_DB_PATH", str(tmp_path / "historico_test.db"))
    yield
    STATE["entradas"] = []
    STATE["arquivos"] = []
    STATE["origem"] = None
    filtros.NOMES.clear()


def test_multilinha_e_divergencia():
    es = carregar([("x.txt", SINT)])
    assert len(es) == 3 and "continuação" in es[2].texto
    v = resumir_vendas_helper(es)[0]
    assert v["valor_pago"] == 50.0 and v["total_abastecimento"] == 40.0
    assert any("≠" in a for a in v["alertas"]) and any("RET=1" in a for a in v["alertas"])
    assert filtros.filtrar(es, filtros.Filtro(bomba="4")) and not filtros.filtrar(es, filtros.Filtro(bomba="9"))
    assert filtros.filtrar(es, filtros.Filtro(niveis={"ERROR"}))[0].tipo == "RETORNO"


def resumir_vendas_helper(es):
    return filtros.resumir_vendas(es)


def test_mascara_e_pagamentos_aninhados():
    assert "22301423727" not in mascarar_pii("cpf 22301423727")
    es = carregar([("x.txt", SINT)])
    d = es[0].to_dict(mascarar=True)
    assert d["campos"]["pagamentos"][0]["nsu"] == "***"
    assert d["campos"]["pagamentos"][0]["autorizacao"] == "***"
    # Não deve mutar a entrada original
    assert es[0].campos["pagamentos"][0]["nsu"] == "999"


def test_filtro_por_nome_do_funcionario():
    filtros.NOMES["22301423727"] = "João da Silva"
    es = carregar([("x.txt", SINT)])
    assert filtros.filtrar(es, filtros.Filtro(funcionario="joao"))
    assert filtros.filtrar(es, filtros.Filtro(funcionario="SILVA"))
    assert not filtros.filtrar(es, filtros.Filtro(funcionario="maria"))


def test_nsu_duplicado_entre_vendas():
    v2 = SINT.replace("10:00:0", "10:05:0").replace("controle = 1", "controle = 2")
    es = carregar([("dup.txt", SINT + v2)])
    vendas = filtros.resumir_vendas(es)
    assert len(vendas) == 2
    assert all(any("NSU duplicado (999)" in a for a in v["alertas"]) for v in vendas)


def test_regex_muito_longa_bloqueada():
    with pytest.raises(ValueError):
        filtros.Filtro(regex="a" * 260)


def test_exemplo_oficial_40_vendas_4_alertas():
    exemplo = Path(__file__).resolve().parent.parent / "exemplo" / "webPostoSIGAFServer_exemplo.txt"
    es = carregar([(exemplo.name, ler_arquivo(exemplo))])
    vs = filtros.resumir_vendas(es)
    assert len(vs) == 40
    seqs_com_alerta = [v["venda_seq"] for v in vs if v["alertas"]]
    assert seqs_com_alerta == [7, 12, 23, 31]


def test_csv_safe_previne_formula_injection():
    assert _csv_safe("=CMD|'/C calc'!A0") == "'=CMD|'/C calc'!A0"
    assert _csv_safe("+1+1") == "'+1+1"
    assert _csv_safe("-12.50") == "-12.50"


def test_api_upload_zip_exportar_vendas_e_historico():
    client = TestClient(app)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("dia29.txt", SINT.encode("cp1252"))
    buf.seek(0)

    r = client.post("/carregar", files={"arquivos": ("logs.zip", buf.read(), "application/zip")})
    assert r.status_code == 200
    assert r.json()["entradas"] == 3

    st = client.get("/status").json()
    assert st["versao"] == "2.0.0" and st["carregado"] is True

    exp = client.get("/exportar-vendas")
    assert exp.status_code == 200
    assert "venda_seq;inicio;fim" in exp.text
    assert "223.***.***-27" in exp.text

    h_post = client.post("/historico", json={"rotulo": "Turno Manhã"})
    assert h_post.status_code == 200
    hid = h_post.json()["item"]["id"]
    h_list = client.get("/historico").json()["itens"]
    assert len(h_list) == 1 and h_list[0]["rotulo"] == "Turno Manhã"
    assert client.delete(f"/historico/{hid}").status_code == 200


def test_api_zip_invalido_e_seguranca_rede(monkeypatch, tmp_path):
    client = TestClient(app)
    r_bad = client.post("/carregar", files={"arquivos": ("corrompido.zip", b"nao e zip", "application/zip")})
    assert r_bad.status_code == 422

    monkeypatch.setenv("LOGFILTER_REDE", "1")
    monkeypatch.setenv("LOGFILTER_TOKEN", "segredo123")

    assert client.get("/status").status_code == 401
    assert client.get("/status", headers={"X-API-Token": "segredo123"}).status_code == 200
    r_pasta = client.post(
        "/carregar-pasta",
        params={"caminho": str(tmp_path)},
        headers={"X-API-Token": "segredo123"},
    )
    assert r_pasta.status_code == 403


LOG_DIR = os.environ.get("LOG_DIR")


@pytest.mark.skipif(not LOG_DIR, reason="LOG_DIR não definido")
def test_logs_reais():
    arqs = [(f.name, ler_arquivo(f)) for f in sorted(Path(LOG_DIR).glob("*.txt"))]
    es = carregar(arqs)
    assert all(es[i].ts <= es[i + 1].ts for i in range(len(es) - 1))
    r = filtros.resumo_geral(es)
    assert r["vendas"] > 200
