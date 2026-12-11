# Filtro de logs – aplicativo completo

Interface web + backend (FastAPI) num programa só. A API do backend original não foi alterada
(documentação dela em `README.md`).

## Usar o executável (sem instalar nada)
1. Copie `LogFilter.exe` para a máquina (pen drive, rede, e-mail interno).
2. Dê dois cliques. Abre uma janela preta com o endereço e o navegador abre sozinho em `http://127.0.0.1:8765`.
3. Os logs são lidos sozinhos de **Área de Trabalho\29\29** (acompanha OneDrive e o nome da pasta em português; se não houver `29\29`, tenta `Área de Trabalho\29`). Para ler de novo depois de atualizar os arquivos, clique em *Ler de novo* na faixa abaixo das abas.
4. Se a pasta não existir, a tela pede o envio manual: arraste os `webPostoSIGAFServer_*.txt` (ou um .zip), ou use *Escolher arquivos / Escolher pasta*. *Carregar logs* no topo faz o mesmo a qualquer momento.
5. Para encerrar, feche a janela preta.

## Filtro por nome do funcionário
Os logs só trazem CPF e código do frentista. Clique em **Funcionários** (topo), digite o nome de cada CPF e salve. Depois, o campo *Funcionário (nome)* do painel de filtros aceita parte do nome, sem se preocupar com acento ou maiúsculas, e os nomes passam a aparecer nas vendas, no resumo e no detalhe. Os nomes ficam em `funcionarios.json`, ao lado do `LogFilter.exe`: copie esse arquivo junto para não digitar de novo em outra máquina.

Opções (pelo Prompt de Comando): `LogFilter.exe --pasta C:\logs` carrega outra pasta no lugar da Área de Trabalho\29\29;
`--porta 9000`; `--sem-navegador`; `--rede` libera acesso de outras máquinas da rede
(os logs têm CPF, placa e NSU, use só em rede interna).

Os dados ficam só na memória; nada é gravado em disco nem enviado para fora.

## Gerar o .exe (precisa ser feito no Windows)
- **Opção A, no Windows:** instale Python 3.10+ (marque *Add python to PATH*) e dê dois cliques em `build.bat`.
  O resultado sai em `dist\LogFilter.exe`. O .exe gerado não precisa de Python nas outras máquinas.
- **Opção B, GitHub Actions:** suba esta pasta num repositório, vá em *Actions → Gerar LogFilter.exe → Run workflow*
  e baixe o artefato `LogFilter-windows`. O fluxo já testa o .exe antes de publicar.
- Linux/macOS: `./build.sh` gera `dist/LogFilter`.

## Rodar sem empacotar
```
pip install -r requirements.txt
python run.py --pasta exemplo
```
`exemplo/` tem um log fictício de 40 vendas com 4 divergências plantadas (vendas 7, 12, 23 e 31).

## Estrutura
```
run.py        ponto de entrada (porta, navegador, --pasta)
server.py     junta backend + frontend e expõe /status
app/          backend original (parser, filtros, rotas)
frontend/     index.html, app.css, app.js (sem dependências externas, funciona offline)
LogFilter.spec, build.bat, build.sh, .github/workflows/build-exe.yml   empacotamento
```
