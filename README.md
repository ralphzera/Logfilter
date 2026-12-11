# Filtro de logs – webPostoSIGAFServer (v2.0)

Backend (FastAPI) + interface web offline que lê os `webPostoSIGAFServer_*.txt`, junta entradas multilinha, classifica cada evento, agrupa tudo por **venda** e aponta divergências financeiras, fiscais e de duplicidade de NSU.

## Novidades da v2.0
- **Segurança em modo rede (`--rede`)**: gera token automático (`LOGFILTER_TOKEN`), exige autenticação nas rotas da API e bloqueia `POST /carregar-pasta` em rede para evitar leitura arbitrária de diretórios.
- **Proteção contra uploads abusivos e CSV Injection**: limites de tamanho (50 MB), entradas no ZIP (200) e descompactação (150 MB), além de sanitização de células CSV (`=`, `+`, `-`, `@`).
- **Detecção de NSU duplicado**: alerta quando o mesmo NSU aparece em vendas distintas, além do mascaramento completo de NSU/autorização em respostas mascaradas.
- **Histórico analítico em SQLite**: endpoints `GET/POST/DELETE /historico` para salvar e comparar snapshots de cargas anteriores (`~/.logfilter/historico.db`).
- **Exportação direta de vendas**: `GET /exportar-vendas` gera planilha CSV pronta com totais por venda, funcionário e alertas.

## Rodar
```bash
pip install -r requirements.txt
python run.py --pasta exemplo
# ou apenas o backend:
LOG_DIR=./exemplo uvicorn app.main:app --reload
# docs interativas: http://127.0.0.1:8000/docs
```
Ou envie os arquivos por `POST /carregar` (`.txt` ou `.zip`). Os logs são lidos em UTF-8 / cp1252.

## Endpoints (filtros comuns em todas as consultas)
| Rota | O que devolve |
|---|---|
| `GET /entradas` | linhas de log filtradas, paginadas (`limit`, `offset`, `ordem`) |
| `GET /vendas` | uma linha por venda (`somente_alertas=true` para só divergências) |
| `GET /vendas/{venda_seq}` | todas as entradas e resumo de uma venda |
| `GET /anomalias` | vendas com alerta + eventos WARN/ERROR |
| `GET /resumo` | contagens, valor total, vendas por bomba e por funcionário |
| `GET /exportar` | CSV ou JSONL das entradas (CPF/NSU mascarados por padrão) |
| `GET /exportar-vendas` | CSV consolidado por venda (com alertas e nome do funcionário) |
| `GET /historico` / `POST /historico` | lista e grava snapshots resumidos em SQLite |

## Filtros
`inicio`, `fim`, `tipos`, `niveis`, `tabelas`, `operacoes`, `funcoes`, `arquivo`, `texto`,
`regex` (máx. 250 chars), `excluir_texto`, `funcionario` (nome, conforme o cadastro em `funcionarios.json`), `bomba`, `cpf_funcionario`, `frentista`, `placa`, `id_venda`,
`venda_seq`, `valor_min`, `valor_max`, `turno`. Listas separadas por vírgula.
`bomba`, `cpf_funcionario`, `frentista`, `placa` e `id_venda` trazem o **bloco inteiro da venda**.

## Alertas por venda
- `RET` diferente de 0 no retorno (ex.: "Abastecimento ... nao encontrado")
- NFC-e com status diferente de 100
- valor pago ≠ soma dos abastecimentos ou ≠ valor do pedido
- venda concluída sem status de NFC-e
- **NSU duplicado** entre vendas diferentes

## Testes
```bash
pytest -q tests
```

> Os logs contêm CPF, placa, NSU e autorização de cartão. Mantenha a API local ou use `--rede` com token ativo e `mascarar=true` ao compartilhar saídas.
