# Filtro de logs – aplicativo completo (v2.0)

Interface web + backend (FastAPI) num programa só, 100% offline. A documentação técnica das rotas está em `README.md`.

## Usar o executável (sem instalar nada)
1. Copie `dist\LogFilter.exe` para a máquina (pen drive, rede, e-mail interno).
2. Dê dois cliques. Abre uma janela preta com o endereço e o navegador abre sozinho em `http://127.0.0.1:8765`.
3. Os logs são lidos sozinhos de **Área de Trabalho\29\29** (acompanha OneDrive e o nome da pasta em português; se não houver `29\29`, tenta `Área de Trabalho\29`, ou uma pasta definida via variável `LOGFILTER_DEFAULT_DIR`).
4. Se a pasta não existir, a tela pede o envio manual: arraste os `webPostoSIGAFServer_*.txt` (ou um `.zip`), ou use *Escolher arquivos / Escolher pasta*. *Carregar logs* no topo faz o mesmo a qualquer momento.
5. Para encerrar, feche a janela preta.

## Recursos da v2.0
- **Exportar Vendas (CSV):** em *Exportar ▾ → Vendas (CSV)* você baixa uma planilha consolidada com uma linha por venda, nomes dos funcionários e divergências.
- **Aba Histórico (SQLite):** salve snapshots das cargas analisadas em disco local (`~/.logfilter/historico.db`) para comparar dias e turnos anteriores.
- **Alerta de NSU duplicado:** detecta automaticamente se o mesmo NSU foi usado em duas vendas diferentes.
- **Modo `--rede` protegido:** ao rodar `LogFilter.exe --rede`, um token de acesso aleatório é gerado automaticamente no terminal e o carregamento de pastas arbitrárias do servidor fica bloqueado.

## Filtro por nome do funcionário
Os logs só trazem CPF e código do frentista. Clique em **Funcionários** (topo), digite o nome de cada CPF e salve. Depois, o campo *Funcionário (nome)* do painel de filtros aceita parte do nome, sem se preocupar com acento ou maiúsculas, e os nomes passam a aparecer nas vendas, no resumo, na exportação de vendas e no detalhe. Os nomes ficam em `funcionarios.json`, ao lado do `LogFilter.exe`.

Opções (pelo Prompt de Comando):
- `LogFilter.exe --pasta C:\logs` carrega outra pasta no lugar da Área de Trabalho\29\29
- `LogFilter.exe --porta 9000 --sem-navegador`
- `LogFilter.exe --rede` libera acesso na rede local com token automático (`--token MEUTOKEN` define um fixo)

## Gerar o .exe (Windows)
- **Opção A, local:** instale Python 3.10+ e dê dois cliques em `build.bat` (gera `dist\LogFilter.exe`).
- **Opção B, GitHub Actions:** os testes rodam automaticamente a cada push; em *Actions → CI e Build LogFilter.exe → Run workflow* (ou ao publicar uma tag `v*`) o executável é compilado, testado e publicado.

## Rodar sem empacotar
```bash
pip install -r requirements.txt
python run.py --pasta exemplo
```
`exemplo/` tem um log fictício de 40 vendas com 4 divergências plantadas (vendas 7, 12, 23 e 31).
