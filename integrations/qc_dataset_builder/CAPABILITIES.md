# Capacidades do projeto

**Atualizado em:** 2026-12-04
**Versão:** 2.6.0 (`qc-dataset-builder`)
**Escopo:** inventário do código, documentação, testes, configuração e estado local examinados nesta data.

**Integração:** fonte de aquisição e ETL conectada ao banco canônico e ao fluxo de prática do Exam Intelligence; detalhes em `../../docs/QC_BUILDER_INTEGRATION.md`.

## Resumo

Aplicação Python local para importar fontes autorizadas, catalogar provas, organizar questões em SQLite, analisar a base e apoiar estudo pessoal offline por CLI e interface web local.

## Funcionalidades implementadas

### Ingestão e armazenamento

- Importa HTML local autorizado, arquivo individual ou pasta, com inspeção sem gravação, checkpoints por hash, retomada de erros e log JSONL.
- Importa JSON/JSONL legado e normaliza campos para o esquema atual.
- Extrai metadados, enunciados, alternativas, assuntos, gabaritos presentes em marcadores confiáveis, tentativas visíveis, comentários e referências/imagens locais quando disponíveis.
- Mantém banco SQLite com migrações aditivas, upsert por identificador, transações, metadados parciais e auditoria de integridade/assets.
- Exporta CSV, JSONL, Parquet opcional, documentos JSONL para indexação externa e histórico de estudo.
- Sincroniza lotes JSON Schema v1 ao Exam Intelligence por HTTP de loopback (a API mantem compatibilidade v0); omite comentarios, tentativas pessoais, caminhos e bytes de imagem. Direitos desconhecidos, numero da prova ausente, midia pendente e gabarito sem evidencia documental ficam em revisao.

### Provas e PDFs

- Sincroniza/inventa catálogo separado de provas policiais em PDF, proveniência e SHA-256; download de arquivos públicos é opcional.
- Importa provas e gabaritos VUNESP ou CEBRASPE em fluxo de preview/relatório; gravação exige `--apply`.
- Representa itens C/E e anulados no parser CEBRASPE.
- VUNESP oferece captura assistida de PDFs da página oficial; autenticação e CAPTCHA são manuais.

### Estudo e análise

- Seleciona questões por banca, disciplina e assunto; CLI e interface web oferecem modos aleatório, novas, erradas e vencidas.
- Registra tentativas localmente em histórico append-only, confiança pré-feedback, duração, autoavaliação e categoria de erro quando informadas.
- Calcula revisões com FSRS offline via clone local Py-FSRS; apresenta estatísticas e exporta histórico.
- Gera análises descritivas, prontidão para análise psicométrica, relatórios de similaridade e taxonomia determinística versionada.
- Cria backup ZIP verificável de SQLite e assets referenciados; `doctor` verifica dependências, FSRS, extensão e banco.
- Interface web limitada a loopback (`127.0.0.1`), sem modo multiusuário ou acesso pela rede.

### Entradas de CLI

`import-html`, `inspect-html`, `import-legacy`, `stats`, `recompute-consensus`, `audit`, `export`, `browser-session`, `acquire`, `vunesp-session`, `vunesp-download`, `export-knowledge`, `analyze`, `questions`, `study`, `study-stats`, `psychometric-readiness`, `similarity-report`, `taxonomy-report`, `doctor`, `import-vunesp-pdf`, `import-cebraspe-pdf`, `police-raw`, `export-study`, `backup`, `sync-exam-intelligence` e `serve`.

`acquire` e `browser-session` estão bloqueados para coleta no QConcursos até autorização escrita ou API/exportação licenciada. A extensão do navegador está pausada/desativada.

Consulte `python qc_dataset.py <comando> --help` para os argumentos atuais. `serve` aceita `--port`; o host é fixado em loopback.

Para sincronizar, inicie a API local do Exam Intelligence e use `python qc_dataset.py sync-exam-intelligence http://127.0.0.1:8000`. O lote entra em staging; a promoção exige direitos reconhecidos e confirmação explícita.

## Estado observado

- Pacote local: `qc-dataset-builder` 2.6.0; Python 3.13.12.
- Banco inspecionado pelo `doctor`: 564 questões, 381 com gabarito oficial, 15 anuladas e zero tentativas de estudo registradas.
- Catálogo documentado: 40 concursos e 71 arquivos verificados em novembro de 2026; isso não representa cobertura completa.
- Testes Builder: `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1; PYTHONPATH=integrations/qc_dataset_builder/src; py -3.13 -m pytest -q integrations/qc_dataset_builder/tests` passou em 2026-12-04 (66 testes); Exam Intelligence: 82 testes no mesmo worktree.
- `doctor`: 11 verificações OK, zero erros e zero avisos.
- Dados em `data/` ocupam aproximadamente 319 MB e incluem PDFs/assets, bancos e perfis do Chrome. Permanecem locais e não devem ser publicados.

## Limites e pendências

- Coleta automatizada do QConcursos e captura/importação de comentários dependem de autorização escrita ou API/exportação licenciada. Não compartilhar cookies, credenciais ou perfis do navegador.
- Calibração IRT/TRI e dificuldade não estão implementadas; os relatórios de prontidão são descritivos.
- Simulado persistente, busca textual geral, overrides auditáveis de taxonomia, teste operacional de restauração e revisão visual manual da interface constam no backlog.
- O Exam Intelligence já contém a API de ingestão, revisão auditada, promoção, banco canônico e Mini-QC que grava tentativas e contexto. O corpus SQLite local não foi publicado nem sincronizado: são 564 questões observadas, abaixo do critério M001 de 1.000, e uma carga de prova oficial requer corpus/direitos confirmados.
- A amostra e a cobertura dos concursos limitam conclusões sobre incidência; percentuais não representam toda uma banca.
- A fixture HTML de amostra precisa ter origem/direitos confirmados antes da publicação pública.
- `references/py-fsrs/` é o clone local upstream v6.3.2/MIT; o espelho integrado inclui somente o pacote `fsrs/`, README e licença, sem `.git`, testes com dados pessoais ou CSV de review.

## Mapa

- `src/qc_dataset/`: CLI, parser, banco, importadores, PDFs, estudo/FSRS, relatórios, backup e servidor web.
- `web/`, `browser-extension/`: interface local e extensão pausada.
- `src/qc_dataset/exam_intelligence.py`: staging v1, ID de origem separado do numero de prova e sync somente para IP loopback sem redirecionamento.
- `config/`: fila de concursos, catálogo de PDFs e regras de taxonomia.
- `tests/`, `scripts/`, `samples/`: testes, validações auxiliares e fixtures.
- `qc_dataset.py`, `pyproject.toml`, `requirements*.txt`: entrada, pacote e dependências.
- `README.md`, `BACKLOG.md`, `REPOSITORY_REVIEW.md`, `POLICE_RAW.md`, `QCONCURSOS_COMMENTS_MODEL.md`, `VUNESP_AUTOMATION.md`, `VALIDATION.md`, `DOCKER_QUICKSTART.md`: uso, arquitetura e decisões.

## GitHub e continuidade

A pasta original de desenvolvimento não contém `.git` próprio. O código foi espelhado em `asafetex/exam-intelligence/integrations/qc_dataset_builder/` e ligado ao banco canônico por um adapter/API local. Os bancos, PDFs, exports, perfis e tentativas locais não foram enviados; a sincronização é explícita e passa por staging/revisão. O mapeamento está em `docs/QC_BUILDER_INTEGRATION.md` no repositório integrado.

Comece a próxima sessão por este arquivo, `README.md` e `BACKLOG.md`; para direitos, leia `QCONCURSOS_COMMENTS_MODEL.md`.
