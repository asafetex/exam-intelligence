# QC Dataset Builder — V2.6

Reestruturacao do projeto `CaioPereiraS/scraping-qconcursos` com foco em banco local, deduplicacao e analise. A aquisicao automatizada do QConcursos esta pausada; o banco policial usa PDFs publicos com proveniencia.

## Por que esta V2 é diferente

O projeto antigo usava Selenium para entrar na conta, aplicar o último filtro, marcar a alternativa A e enviar respostas para revelar gabarito. Isso tinha quatro problemas práticos:

1. contaminava o histórico da conta usada;
2. usava UUID aleatório, então a mesma questão podia ser duplicada;
3. dependia de DynamoDB/AWS para um caso que funciona melhor com SQLite local;
4. seletores e fluxo estavam fortemente acoplados à interface de 2024.

Esta V2 importa arquivos locais de fontes cujo armazenamento e processamento estao autorizados, preservando proveniencia e integridade.

## Integração com Exam Intelligence

O Exam Intelligence é o destino canônico das sessões e da telemetria. Este Builder continua responsável pela ingestão e normalização das questões e exporta lotes no contrato `question_batch_v1`; a API ainda aceita lotes v0.

1. Inicie a API local do Exam Intelligence (`python -m exam_intelligence`, padrão `127.0.0.1:8000`).
2. Envie o lote normalizado: `python qc_dataset.py sync-exam-intelligence http://127.0.0.1:8000`.
3. Revise o lote retornado por `GET /api/v1/ingestion/batches/{batch_id}`. Direitos desconhecidos e mídia não resolvida permanecem em revisão.
4. Depois de conferir origem, gabarito e direitos, promova explicitamente: `POST /api/v1/ingestion/batches/{batch_id}/promote` com `{"confirm": true}`.
5. O Exam Intelligence disponibiliza as questões canônicas em `/api/v1/question-bank/questions` e registra sessões/tentativas pela própria API.

A sincronização envia enunciados, alternativas, assuntos e gabarito declarado pela fonte; a pontuação exige verificação documental. Ela não envia comentários comunitários, respostas importadas do usuário, histórico local de estudo, caminhos de arquivos ou bytes de imagens. O alvo do cliente é restrito a loopback; a origem usa `rights_status=unknown` por padrão e `redistribution_allowed=false`.

O código do Builder está espelhado em `integrations/qc_dataset_builder/`. Bancos SQLite, PDFs, exports, perfis de navegador, logs e tokens continuam fora do repositório.

> Nao forneca cookies, credenciais ou perfil de navegador. `acquire` e a extensao nao capturam QConcursos sem autorizacao escrita ou API/exportacao licenciada. Consulte https://www.qconcursos.com/termos-de-uso/.

Os importadores PDF preservam o número impresso e o código da forma/caderno. VUNESP aceita `--exam-role` e ambos os importadores aceitam `--exam-date` quando esses valores foram conferidos na fonte oficial; valores ausentes permanecem em revisão no destino.

## Banco gerado

Arquivo padrão: `data/qconcursos.sqlite`

Tabelas:

- `questions`: Q-ID, ano, banca, órgão, prova, disciplina, enunciado, texto associado, gabarito;
- `alternatives`: alternativas A-E e marcação da correta quando presente;
- `topics`: árvore de assuntos/breadcrumbs;
- `comments`: comentários coletados, ranking, votos quando visíveis e autor;
- `images`: URLs de imagens presentes na página salva.

A chave primária é o **Q-ID** (`Q1234567`) quando disponível. Isso impede duplicação. Se um HTML não contiver Q-ID, é criada uma chave `LOCAL-...` baseada no conteúdo.

## Instalação — Windows

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Linux/macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Fluxo recomendado

1. Obtenha arquivos de uma fonte que permita armazenamento e processamento.
2. Coloque HTMLs exportados/licenciados em uma pasta local, por exemplo `capturas/`.
3. Rode:

```bash
python qc_dataset.py import-html capturas --top-comments 5
```

Reexecutar e seguro: o banco faz upsert por Q-ID. Nao use este fluxo para contornar termos de um site ou copiar conteudo sem permissao.

## Importar um único HTML

```bash
python qc_dataset.py import-html minha_questao.html --top-comments 5
```

## Importar dados do scraper antigo

Se você já tiver dump JSON/JSONL com os campos do repositório antigo:

```bash
python qc_dataset.py import-legacy dump_antigo.json
```

O importador converte:

- `ano` → `year`
- `banca` → `board`
- `orgao` → `organization`
- `prova` → `exam`
- `enunciado` → `statement`
- `texto_associado` → `associated_text`
- `disciplina` → `discipline`
- `assuntos` → `topics`
- `alternativas[].correta` → `correct_answer`

Como o scraper antigo usava UUID aleatório, itens sem Q-ID recebem chave `LEGACY-...` baseada no conteúdo.

## Ver estatísticas

```bash
python qc_dataset.py stats
```

Exemplo de saída:

```text
Questões: 1834
Com gabarito: 1722
Com comentários: 1490

Por disciplina:
     412  Direito Constitucional
     388  Informática
     301  Português
```

## Exportar CSV

```bash
python qc_dataset.py export --format csv --out exports
```

Gera:

```text
exports/questions.csv
exports/alternatives.csv
exports/topics.csv
exports/comments.csv
exports/images.csv
```

## Exportar JSONL

```bash
python qc_dataset.py export --format jsonl --out exports/questions.jsonl
```

Cada linha representa uma questão completa, com alternativas, tópicos, comentários e imagens embutidos. É um formato especialmente bom para processamento posterior por Python/LLM.

## Exportar Parquet

```bash
python qc_dataset.py export --format parquet --out exports
```

Útil para DuckDB, Polars, Pandas e pipelines analíticos maiores.

## Teste rápido

O projeto inclui uma questão **sintética**, sem conteúdo real do QConcursos:

```bash
python qc_dataset.py import-html samples/example_question.html
python qc_dataset.py stats
python qc_dataset.py export --format csv --out exports
```

## Próxima camada recomendada

Depois que o banco estiver populado, a arquitetura fica pronta para:

```text
HTML/exportação autorizada
        ↓
Parser normalizado
        ↓
SQLite
        ↓
CSV / JSONL / Parquet
        ↓
DuckDB / Pandas / Power BI / Metabase / Streamlit
        ↓
telemetria de banca + assunto + dificuldade + incidência
```

Isso permite transformar a base em um dataset para o seu cronograma de estudos sem depender do formato interno do site.

---

## Rodando com Docker — recomendado no Windows

A V2 inclui `Dockerfile` e `docker-compose.yml`. Você só precisa do Docker Desktop rodando; não precisa instalar Python, SQLite ou dependências no Windows.

### 1. Build inicial

Abra PowerShell na pasta do projeto:

```powershell
docker compose build
```

### 2. Teste de sanidade

```powershell
docker compose run --rm qc import-html samples/example_question.html --top-comments 5
docker compose run --rm qc stats
```

O banco fica fisicamente no Windows em:

```text
data/qconcursos.sqlite
```

Mesmo que o container seja apagado, o banco permanece porque `data/` é um volume persistente (bind mount).

### 3. Importar HTMLs de fontes autorizadas

Coloque arquivos `.html` de fontes autorizadas dentro de:

```text
capturas/
```

Depois rode:

```powershell
docker compose run --rm qc import-html capturas --top-comments 5
```

O comando pode ser repetido. Questões com o mesmo Q-ID são atualizadas via upsert e não duplicadas.

### 4. Conferir o banco

```powershell
docker compose run --rm qc stats
```

### 5. Exportar para análise

CSV:

```powershell
docker compose run --rm qc export --format csv --out exports
```

JSONL:

```powershell
docker compose run --rm qc export --format jsonl --out exports/questions.jsonl
```

Os arquivos aparecem no Windows dentro de `exports/`.

### Estrutura persistente

```text
scraping-qconcursos-v2/
├── capturas/             # HTMLs de entrada
├── data/
│   └── qconcursos.sqlite # banco canônico
├── exports/              # CSV/JSONL/Parquet
├── Dockerfile
├── docker-compose.yml
└── qc_dataset.py
```

### Atualizar a imagem depois de alterar código/dependências

```powershell
docker compose build --no-cache
```

Para simples importações e consultas não é necessário rebuildar.

## Compatibilidade validada com a interface 2026

O parser prioriza marcadores semânticos da interface renderizada atual (`data-e2e`) e mantém fallbacks para o HTML antigo. Ele foi validado contra uma página real salva em outubro de 2026 contendo múltiplas questões na mesma página.

Antes de importar uma captura nova, você pode fazer uma checagem sem escrever no banco:

```bash
docker compose run --rm qc inspect-html capturas --top-comments 5
```

A inspeção informa quantas questões foram detectadas, quantas possuem gabarito oficial realmente revelado, quantas possuem comentários carregados e se há alguma questão com estrutura de alternativas suspeita.

### Privacidade dos HTMLs salvos

Páginas completas salvas pelo navegador podem incluir scripts e estado de sessão/perfil que não são necessários ao dataset. O parser ignora esse material e extrai apenas os cards de questões. Não faça commit nem compartilhe os HTMLs brutos. O `.gitignore` deste projeto já exclui capturas HTML; para análise externa, prefira `data/qconcursos.sqlite` ou `exports/questions.jsonl`.

## Padrões incorporados do ETL Treinamentos

O diagnóstico e as decisões estão em [ETL_ADOPTION.md](ETL_ADOPTION.md). TOP 5 agora é o padrão da CLI e do parser.

Importação com checkpoint opcional e logs JSONL:

```powershell
python qc_dataset.py import-html capturas --checkpoint data/checkpoints/import.json
```

O checkpoint considera HTML, pasta `_files`, configuração, banco e existência/hash dos assets. Arquivos com falha ficam pendentes; a execução retorna código 1. Alterar configuração exige outro checkpoint. Um lock impede duas execuções de usarem o mesmo checkpoint. Após crash, confirme que o PID no `.lock` terminou antes de removê-lo.

### Aquisicao pelo Chrome

A captura automatica de questoes e comentarios do QConcursos esta pausada ate autorizacao escrita da plataforma ou uma API/exportacao licenciada. Nao compartilhe cookies, senha ou perfil do navegador. Os termos tratam a conta como pessoal/intransferivel e vedam reproduzir conteudo sem autorizacao escrita: https://www.qconcursos.com/termos-de-uso/.

Para o acervo policial, use os PDFs publicos catalogados das bancas e os comandos `police-raw sync` e `police-raw inventory`. Importacao de HTML local continua disponivel somente para conteudo cuja fonte permita armazenamento e processamento.

### Incidência e documentos de conhecimento

```powershell
python qc_dataset.py analyze --board VUNESP --out exports/bank-report.json
python qc_dataset.py export-knowledge --out exports/knowledge.jsonl
python qc_dataset.py audit
```

O relatório mede a amostra capturada por banca, disciplina e assunto. Assuntos podem se sobrepor e os percentuais não precisam somar 100%. Taxa de erro pessoal usa apenas respostas presentes no HTML e retorna `null` sem observações.

### Raio-X de matérias e tópicos até o nível atômico

O banco preserva os tópicos brutos da fonte e mantém à parte a taxonomia derivada em `subject`, `topic`, `subtopic` e `atomic_topic`. As regras literais editáveis ficam em `config/taxonomy_rules.json`; cada classificação registra versão, regra e padrão que serviu de evidência. O primeiro dicionário cobre exemplos de Improbidade Administrativa, incluindo dolo específico, prescrição, espécies de atos, sanções e aplicação da lei no tempo. Itens sem regra explícita continuam marcados como metadado da fonte ou pendentes de taxonomia, sem completar níveis por palpite.

```powershell
python qc_dataset.py taxonomy-report --out exports/taxonomy-report.json
python qc_dataset.py taxonomy-report --organization "Polícia Federal" --last-exams 3 --out exports/pf-last-three.json
```

O relatório cruza bancas, concursos e anos, mostra cobertura por nível, quantidade de questões e concursos, banca/anos observados e concentração cumulativa 80/20. Cada ocorrência de prova/caderno conta uma vez, inclusive quando uma questão idêntica aparece em outro concurso. Para adicionar um conceito, inclua uma regra com padrões literais e caminho canônico no JSON e gere novamente o relatório. As regras são determinísticas e auditáveis; continuam sendo candidatas para revisão jurídica/editorial.

A exportação JSONL usa `schema_version=1.0`, Q-ID, proveniência, tópicos e referências de imagens. Questão, texto-base e alternativas formam um documento; cada comentário é um documento comunitário separado com votos, rank e evidência. `effective_answer` dá precedência ao oficial, com `answer_source` explícita. Embeddings, busca semântica e geração de Pocket ficam para uma etapa posterior.

A auditoria verifica SQLite, chaves estrangeiras, alternativas, existência e SHA256 dos assets. Suspeitas de texto-base continuam sendo alertas heurísticos que exigem revisão.

## Captura QConcursos pausada

O comando `acquire` e a extensao nao capturam a pagina ativa enquanto nao houver autorizacao escrita ou uma API/exportacao licenciada que permita armazenar e processar o conteudo. Os Termos de Uso atuais descrevem a conta como pessoal e intransferivel e vedam a reproducao de conteudo sem autorizacao escrita. Nao envie cookies, credenciais ou dados do perfil do navegador.

A estrutura planejada para fontes autorizadas, ocorrencias de provas e snapshots de comentarios esta em [QCONCURSOS_COMMENTS_MODEL.md](QCONCURSOS_COMMENTS_MODEL.md). A coleta de PDFs publicos das bancas continua em uma camada raw separada.

## Prática local e histórico pessoal

### Configurar o ambiente no Windows

Com Python 3.10+ e conexão para baixar as dependências Python, rode:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

O script cria/reusa `.venv`, instala as dependencias de `requirements-browser.txt`, executa `doctor` sem alterar o banco e gera `psychometric-readiness`. Selenium e Chrome sao opcionais para o smoke test local; a interface de estudo nao depende deles.

### Importar prova e gabarito VUNESP em PDF

Baixe o caderno e o gabarito no fluxo normal da VUNESP, coloque os PDFs em `data/incoming/vunesp/` e registre o código do concurso, o ano, o tipo de caderno e a página oficial. O primeiro comando só gera preview; confira `exports/vunesp-review/latest.json` antes de gravar:

```powershell
python qc_dataset.py import-vunesp-pdf `
  --questions-pdf data/incoming/vunesp/caderno.pdf `
  --answer-key-pdf data/incoming/vunesp/gabarito.pdf `
  --exam-id PMESP --year 2026 --booklet T1 `
  --source-url https://www.vunesp.com.br/CODIGO-DO-CONCURSO
```

Depois de conferir a correspondência questão/gabarito e os candidatos a repetição no preview, repita o comando com `--apply`. Cada prova/caderno mantém seu próprio Q-ID e ocorrência, mesmo se o conteúdo for idêntico ao de outra prova. O importador só aceita numeração sequencial e 4 ou 5 alternativas; PDF escaneado, questão anulada não reconhecida, gabarito divergente ou estrutura ambígua interrompem o lote. Imagens detectadas aparecem no preview; para gravar um PDF com imagens sem extraí-las, é necessário informar `--allow-unextracted-images` após conferir o que ficará de fora. A importação é local e não acessa o site automaticamente.

Para analisar recorrência sem consolidar questões, gere o relatório:

```powershell
python qc_dataset.py similarity-report --out exports/similarity-report.json
```

O relatório separa grupos idênticos (enunciado e alternativas), candidatos parecidos (similaridade textual configurável, padrão 0.86) e grupos que compartilham o mesmo tópico normalizado. Os candidatos aproximados são heurísticos e precisam de revisão; o relatório preserva as ocorrências por concurso/ano para permitir análise de recência.

### Importar provas CEBRASPE (PF/PRF)

O catálogo de fontes e a ordem de trabalho ficam em `config/contest_queue.json`: PCSP/VUNESP 2023, PF/CEBRASPE 2025 e PRF/CEBRASPE 2021. Para CEBRASPE, baixe localmente o caderno e o gabarito definitivo do mesmo cargo e matriz. O importador entende itens C/E e registra `X` como anulado, sem atribuir acerto/erro oficial.

```powershell
python qc_dataset.py import-cebraspe-pdf `
  --questions-pdf "data/incoming/cebraspe/caderno.pdf" `
  --answer-key-pdf "data/incoming/cebraspe/gabarito.pdf" `
  --exam-id PF_25 --year 2025 --cargo "Agente de Polícia Federal" `
  --booklet 001-01 --source-url https://www.cebraspe.org.br/concursos/pf_25
```

O comando gera preview em `exports/cebraspe-review/latest.json`; confira cargo, matriz, quantidade de itens, respostas e anuladas. Depois repita com `--apply`. A extracao foi validada nos pares oficiais PF Delegado 2025 (120 itens) e PRF 2021 (112 itens), incluindo gabaritos X e preservacao da figura encontrada na PRF. PCSP2304 Investigador V1 ja foi importado (80 questoes) a partir das copias publicas do [caderno](https://arquivos.qconcursos.com/prova/arquivo_prova/100303/vunesp-2023-pc-sp-investigador-de-policia-prova.pdf) e do [gabarito](https://arquivos.qconcursos.com/prova/arquivo_gabarito/100303/vunesp-2023-pc-sp-investigador-de-policia-gabarito.pdf); as figuras VUNESP ainda nao sao anexadas aos registros. O [catalogo oficial da VUNESP](https://www.vunesp.com.br/?b=PCSP23) lista cinco certames PCSP 2023, mas a secao de provas do Investigador encaminha para login da Area do Candidato. O [arquivo de provas da PF 2025](https://cdn.cebraspe.org.br/concursos/PF_25/arquivos/) e o [arquivo da PRF 2021](https://cdn.cebraspe.org.br/concursos/PRF_21/arquivos/) oferecem cadernos/gabaritos oficiais.

```powershell
python qc_dataset.py questions --board VUNESP --discipline Português --limit 20
python qc_dataset.py study --board VUNESP --mode unseen --count 10
python qc_dataset.py study --mode errors --count 10
python qc_dataset.py study-stats
python qc_dataset.py psychometric-readiness
python qc_dataset.py doctor
python qc_dataset.py study --mode due --count 10
python qc_dataset.py export-study --out exports/my-study.jsonl
python qc_dataset.py backup --out exports/backups/qc-backup.zip
python qc_dataset.py serve
```

As respostas pessoais ficam em `study_attempts` no SQLite, separadas dos dados importados. Cada tentativa guarda Q-ID, alternativa, tempo, confiança, categoria de erro, avaliação e sessão. A correção automática só usa gabarito oficial. Se houver apenas consenso comunitário, você registra sua autoavaliação; sem fonte, a tentativa fica sem nota. Para sessões interativas, rode no terminal do host, não em `docker compose run` sem TTY.

O modo `study --mode due` usa FSRS 6 com parâmetros padrão e nunca otimiza pesos a partir de poucas respostas. O clone MIT completo do FSRS 6.3.2 fica em `references/py-fsrs/` e é usado diretamente, sem baixar o scheduler do PyPI. Para instalar as demais dependências, use `pip install -e .` (ou `pip install -r requirements.txt`). Antes de revelar o gabarito, você informa a qualidade da lembrança; uma resposta marcada como errada por gabarito oficial ou autoavaliação recebe `Again`. A exportação JSONL contém somente eventos pessoais e IDs de questão. O comando `backup` cria um ZIP transacional do SQLite e dos assets referenciados, com manifesto e SHA256; restauração deve ser testada antes de confiar no arquivo.

`serve` inicia uma interface local em `http://127.0.0.1:8765`; ela se encerra com `Ctrl+C`. O servidor só faz bind em loopback, não usa CDN/rede externa, recusa origens remotas, responde com texto via DOM seguro e não envia o gabarito no endpoint que lista as questões. Respostas comunitárias permanecem marcadas como evidência e exigem sua autoavaliação. O fluxo foi coberto por testes HTTP; confira o layout no navegador antes de usar em sessões longas.

O plano completo está em [BACKLOG.md](BACKLOG.md). Referências e critérios estão em [ETL_ADOPTION.md](ETL_ADOPTION.md), [QUESTOES_CONCURSOS_REVIEW.md](QUESTOES_CONCURSOS_REVIEW.md) e [REPOSITORY_REVIEW.md](REPOSITORY_REVIEW.md).

### Validação sem alterar o banco canônico

```powershell
python -m unittest discover -s tests -v
python scripts/validate_regression.py
```

A regressão utiliza backup SQLite e assets em `exports/validation/`. O relatório fica em `exports/validation/latest.json`. Para testar Selenium com Chrome headless e uma fixture local sintética, sem acessar sua conta:

```powershell
python scripts/browser_smoke.py
```

As APIs de opções do navegador e esperas explícitas seguem a documentação oficial do [Selenium](https://www.selenium.dev/documentation/webdriver/waits/).
