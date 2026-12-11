# Filtro de logs – webPostoSIGAFServer

Backend (FastAPI) que lê os `webPostoSIGAFServer_*.txt`, junta as entradas multilinha,
classifica cada evento e permite filtrar por horário, tipo, tabela, bomba, funcionário,
placa, valor etc. Também agrupa tudo por **venda** e aponta divergências.

## Rodar
```bash
pip install -r requirements.txt
LOG_DIR=./29 uvicorn app.main:app --reload      # pasta com os .txt
# docs interativas: http://localhost:8000/docs
```
Ou envie os arquivos por `POST /carregar` (.txt ou .zip). Os logs são lidos em cp1252.

## Endpoints (todos aceitam os mesmos filtros)
| Rota | O que devolve |
|---|---|
| `GET /entradas` | linhas de log filtradas, paginadas (`limit`, `offset`, `ordem`) |
| `GET /vendas` | uma linha por venda (`somente_alertas=true` para só divergências) |
| `GET /vendas/{venda_seq}` | todas as entradas de uma venda |
| `GET /anomalias` | vendas com alerta + eventos WARN/ERROR |
| `GET /resumo` | contagens, valor total, vendas por bomba e por funcionário |
| `GET /exportar` | CSV ou JSONL (CPF/NSU mascarados por padrão) |

## Filtros
`inicio`, `fim`, `tipos`, `niveis`, `tabelas`, `operacoes`, `funcoes`, `arquivo`, `texto`,
`regex`, `excluir_texto`, `funcionario` (nome, conforme o cadastro em `funcionarios.json`), `bomba`, `cpf_funcionario`, `frentista`, `placa`, `id_venda`,
`venda_seq`, `valor_min`, `valor_max`, `turno`. Listas separadas por vírgula.
`bomba`, `cpf_funcionario`, `frentista`, `placa` e `id_venda` trazem o **bloco inteiro da venda**.

Tipos: `REQUISICAO, SQL_INSERT, SQL_UPDATE, RETORNO, RETORNO_NFCE, NFCE_STATUS, NFCE, IMPOSTOS, SISTEMA, CONEXAO, ALERTA, ERRO, OUTRO`.

Exemplos:
```
/vendas?bomba=7&inicio=2026-10-29 07:00:00&fim=2026-10-29 08:00:00&valor_min=100
/entradas?niveis=WARN,ERROR
/entradas?tabelas=abastecimentos&operacoes=UPDATE&venda_seq=56
/vendas?cpf_funcionario=22301423727&somente_alertas=true
/exportar?niveis=ERROR&formato=csv
```

## Alertas por venda
- `RET` diferente de 0 no retorno (ex.: "Abastecimento ... nao encontrado")
- NFC-e com status diferente de 100
- valor pago ≠ soma dos abastecimentos ou ≠ valor do pedido
- venda concluída sem status de NFC-e

## Testes
`LOG_DIR=./29 pytest -q tests`

> Os logs contêm CPF, placa, NSU e autorização de cartão. Mantenha a API em rede
> interna ou atrás de autenticação; use `mascarar=true` ao compartilhar saídas.
