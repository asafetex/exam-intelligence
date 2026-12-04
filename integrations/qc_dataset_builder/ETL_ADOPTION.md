# QConcursos V2.4 — diagnóstico e incorporação do ETL Treinamentos

Análise realizada em 7 de outubro de 2026. Origem: `C:/Users/PC/Desktop/ASAFE/PROJETOS/DESENVOLVIMENTO/SAAS/Viral Engine/ETL Treinamentos`. O projeto de origem foi consultado em modo de leitura. A aplicação resultante não importa seus pacotes nem depende de sua pasta.

## Diagnóstico da baseline

O contexto anexado descreve V2.3.1; a implementação já contém texto associado, consenso comunitário e materialização de imagens, mas `pyproject.toml` e `__init__.py` ainda declaravam 2.0.0. CLI/parser e exemplos usavam TOP 2. Foram alinhados à V2.4 com TOP 5.

Fluxo existente: `qc_dataset.py` → `cli.cmd_import_html` → descoberta → `parser.parse_file` → `parse_html` → materialização de imagens → `db.upsert_many` → `upsert_question` → consenso → commit. Exportação lê o SQLite canônico.

Contratos públicos preservados:

| Contrato | Responsabilidade |
|---|---|
| `parse_html(html, source_file=..., base_url=..., top_comments=...)` | Retorna `list[Question]`; sem browser ou SQLite |
| `parse_file(path, top_comments=..., base_url=..., asset_dir=...)` | Lê HTML e materializa assets; `asset_dir=None` permite inspeção |
| `Question`, `Alternative`, `Comment`, `ImageAsset` | Modelo normalizado em dataclasses |
| `open_db(path)` | Schema/migrações aditivas já existentes |
| `upsert_many(conn, questions)` | Transação do lote, UPSERT por Q-ID |
| Consenso | Derivado dos comentários armazenados; não sobrescreve oficial |
| Exportadores CSV/JSONL/Parquet | Formatos existentes preservados |

O schema conserva `questions`, `alternatives`, `topics`, `comments`, `images` e `community_answer_evidence`. Não foi necessário acrescentar tabelas ou executar migrações no banco original. Assets continuam com `local_path` relativo à raiz de dados, SHA256, MIME e contexto.

Fragilidades encontradas: descoberta incluía recursos auxiliares; não havia checkpoint ou registro estruturado de execução; audit verificava referência de imagem sem verificar arquivo/hash; reimportação incompleta podia perder metadata de assets preservados; havia somente dois testes de parser.

## Matriz de reaproveitamento

| Evidência no ETL | Aplicação ao QConcursos | Resultado |
|---|---|---|
| `etl_runtime/persistence.py` | Escrita temporária, flush/fsync e replace; checkpoint protegido por lock | `runtime.py` |
| `etl_runtime/observability.py` | Run ID, estágio, status, duração; campos controlados sem cookies/HTML | Logs JSONL com timestamp UTC |
| `vectorstore/indexer.py:FileRegistry` | Dedup por SHA256 e invalidação por conteúdo | Checkpoint de HTML e assets auxiliares |
| `ingestion/enrichment.py` | Retomada por configuração/hash de origem | Contrato versionado do checkpoint |
| `ingestion/scrapers/auth_scraper.py` | Browser dedicado e sessão persistente, aquisição desacoplada | `browser-session` e `acquire` |
| `etl_runtime/downloads.py` | Limites e validação de recursos | URL HTTPS QC; captura de imagens carregadas com limite de 20 MiB por imagem remota |
| `query/knowledge_export.py` | Contrato versionado com proveniência | `export-knowledge`, documentos de questões/comentários |
| `ingestion/chunker.py` | Metadados por documento e preservação de conteúdo curto | Limite lógico por questão/comentário, sem cortar texto-base das alternativas |
| `ingestion/knowledge_tree.py` | Organização macro→micro | Banca/disciplina/assuntos existentes; sem inventar subtópicos |
| `tutor/study_plan.py`, `tutor/quiz.py` | Medir progresso e dificuldades pessoais | Taxa de erro observada no HTML por assunto; trilhas/quiz ficam posteriores |
| `query/retriever.py`, `vectorstore/` | Consulta com fontes | Exportação pronta para indexação; motor RAG posterior |

O scraper da origem também contém stealth, leitura de cookies pessoais e login automático. Esses mecanismos foram excluídos por incompatibilidade com o contexto canônico. A sessão usa login manual no perfil dedicado. Não foram incorporados áudio, transcrição, vídeo, shorts, geração de música/imagem, personas ou integrações do domínio Viral Engine.

Modelos de LLM, ChromaDB, embeddings, árvores geradas, inferência de macetes e geração de Pocket exigem contratos e avaliação específicos para concursos. Ficam registrados como evolução, sem gerar conhecimento não validado durante a ingestão.

## Implementação incremental

1. Alinhar versão/defaults e filtrar arquivos por tipo, `is_file()` e `_files`.
2. Acrescentar runtime local e ingestão retomável, preservando os contratos do parser/DB.
3. Implementar browser opcional: Chrome visível no host, perfil dedicado, login manual inicial, navegação por `page`.
4. Abrir abas de comentários, ordenar por curtidas e carregar mais quando necessário; esperar corpos estabilizarem. Cliques ficam restritos aos controles de comentários.
5. Capturar somente cards, remover scripts/formulários/event handlers e embutir imagens relevantes. Captura falha se imagem não puder ser preservada; parser existente materializa em `assets/<Q-ID>/`.
6. Commit SQLite precede checkpoint. Página concluída é reimportada do HTML local durante restart. Conteúdo/configuração divergentes invalidam ou rejeitam checkpoint.
7. Acrescentar auditoria física, relatório descritivo e exportação KB/RAG com fontes e categoria de evidência.
8. Testar em fixtures e validar regressão numa cópia do banco. Não foi necessário reescrever o parser, exceto defaults.

Arquivos existentes alterados: CLI, defaults do parser, preservação de metadata de assets no DB, versão, README. Arquivos novos: runtime, ingestion, acquisition, knowledge, quality, dependências opcionais, testes e scripts de validação.

## Limites operacionais

- Selenium requer Chrome instalado no host; Docker atual continua sem navegador.
- A aquisição real requer sessão autorizada do usuário. A validação sintética não comprova a interface autenticada em produção.
- Mudanças no DOM, desafios de acesso, paywall, ordenação não confirmada, imagens bloqueadas por CORS e repetição de paginação interrompem o lote; não há bypass ou retry cego.
- O checkpoint é local e projetado para uma execução por arquivo. Lock abandonado após crash exige verificar PID antes de remover. Estado JSON inválido é preservado e causa erro.
- Importação sem `--checkpoint` continua processando todos os arquivos, como antes. Logs registram nomes de arquivos/contagens/tipos de erro; nomes de capturas devem evitar dados sensíveis.
- Incidência representa a amostra capturada, não uma estimativa de toda a banca. Taxa pessoal usa observações do HTML. Confiança comunitária não é probabilidade calibrada.
- Auditoria textual ainda pode sinalizar os três falsos positivos conhecidos. Não classificamos automaticamente texto inline como ausência de texto externo.
- Fonte original, dados, secrets, ambientes e caches do ETL não foram copiados.

## Validação

`python -m unittest discover -s tests -v` cobre parser antigo/2026, consenso explícito, snapshot de comentários, assets/contexto/texto associado, rollback, Q-ID/dedup, configuração, locks, descoberta, checkpoint, falhas, retomada da aquisição e paginação repetida. A aquisição dos testes unitários usa um adapter de browser simulado.

`scripts/validate_regression.py` usa `sqlite3.Connection.backup` em conexão de leitura para validar as capturas reais sem alterar o banco. Compara todas as métricas, Q-IDs e hashes dos arquivos canônicos antes/depois; reexecuta com checkpoint e verifica integridade física dos assets da cópia. O conjunto atual contém oito HTMLs principais, com 160 posições de questões; as 172 questões existentes são preservadas na cópia. Isso não reconstitui do zero as questões cujas capturas não estão presentes.

Resultado da regressão: 172 questões; 4 gabaritos oficiais; 122 respostas comunitárias; 159 questões com comentários; 18 textos associados; 6/6 assets; consenso versus oficial 3/3. Restart pulou os oito arquivos; zero falhas de integridade. Banco e assets originais permaneceram intactos. Relatório: `exports/validation/latest.json`.

Os 21 testes passaram. `scripts/browser_smoke.py` também passou com Chrome headless sobre fixture sintética local: abriu a aba, esperou comentários inseridos dinamicamente, selecionou ordenação, preservou texto-base/imagem inline e verificou que o botão Responder não foi acionado. Não utiliza a conta nem visita o QConcursos. A interface autenticada, a paginação real e imagens remotas ainda precisam de teste autorizado real.

Referências de API: [esperas explícitas](https://www.selenium.dev/documentation/webdriver/waits/) e [opções do navegador](https://www.selenium.dev/documentation/webdriver/drivers/options/) na documentação oficial do Selenium.



## Adendo - estudo local, sessao existente e referencias externas (5 nov. 2026)

- Adicionada a tabela append-only `study_attempts`: tentativas guardam alternativa, tempo, confianca, categoria de erro e origem da avaliacao. Apenas gabarito oficial gera correcao automatica; resposta comunitaria exige autoavaliacao, e ausencia de evidencia permanece desconhecida.
- Adicionados os comandos `questions`, `study` e `study-stats` para pratica e acompanhamento local, sem alterar os HTMLs importados.
- Criada extensao Chrome de captura iniciada por clique explicito na aba ativa, com permissoes `activeTab`, `scripting` e `downloads`. A captura nao resolve CAPTCHA, le cookies nem envia respostas. A instalacao e uma captura autenticada real continuam sem validacao neste ambiente.
- O `Machine Sandbox` foi usado como referencia conceitual para `None != 0`, falha fechada, proveniencia e avaliacao humana; nenhum modulo foi importado.
- Referencias publicas avaliadas: [`brosh`](https://github.com/twardoch/brosh) (MIT; conexao via DevTools dispensada porque a extensao local já atende à captura manual), [`adaptive-question-selector`](https://github.com/woodstocksoftware/adaptive-question-selector) (MIT; IRT depende de parâmetros calibrados) e [`Quest-API`](https://github.com/gontijogabriel/Quest-API) (licenca/autorizacao por confirmar). O clone integral do Py-FSRS v6.3.2 está em `references/py-fsrs/`, com sua licença/origem, e é importado diretamente. Questoes Aqui foi tratado como referencia de UX e filtros, nao como API ou licenca de conteudo.
- Os [Termos do QConcursos](https://www.qconcursos.com/termos-de-uso/) (cláusulas 8.1 e 9.a) proíbem software ou outros recursos que interajam com funcionalidades, contas ou bancos de dados, e vedam reprodução não autorizada do conteúdo. O texto atual não menciona literalmente “coleta automatizada em escala”; a extensão manual não constitui, por si, permissão para copiar ou armazenar conteúdo. A captura ampliada fica condicionada à confirmação escrita da permissão aplicável ou a uma fonte licenciada compatível.
- Nesta rodada: Py-FSRS 6.3.2 foi clonado localmente com licença MIT e origem; o agendamento real foi validado sem acesso ao PyPI. Também foram adicionados exportacao JSONL, backup ZIP com manifest/SHA256 e UI web somente loopback. A UI e a extensao ainda precisam de validacao visual/real no navegador. Ver `REPOSITORY_REVIEW.md` para a avaliacao das referencias.
- Preparacao automatizada: `setup.ps1` cria/reusa `.venv`, instala `requirements-browser.txt` sem depender de build editável, roda `doctor` e gera `psychometric-readiness`. O doctor consulta SQLite em modo somente leitura, informa se Chrome/Selenium/ChromeDriver estao disponiveis e grava `exports/doctor/latest.json`. O relatorio psicometrico inclui somente tentativas avaliadas por gabarito oficial e nao estima IRT para um unico perfil.
- Primeiro adaptador de banco oficial: `import-vunesp-pdf` processa caderno e gabarito locais, exige metadados de prova/versão/origem HTTPS, gera preview e só grava com `--apply`. Mantém Q-ID próprio por concurso/caderno mesmo quando o conteúdo coincide; a comparação exata apenas informa ocorrências correspondentes. PDFs escaneados, anulações e imagens ainda requerem tratamento específico.
# Registro adicional — recorrência entre provas

A reconciliação de conteúdo idêntico é somente informativa: o importador VUNESP mantém Q-ID por prova/caderno e não substitui metadados de ano/prova. O novo comando `similarity-report` produz grupos idênticos, candidatos textuais aproximados e grupos por tópico normalizado, sempre preservando os registros originais para análise temporal.

O raio-X usa colunas derivadas `subject > topic > subtopic > atomic_topic`, preserva os rótulos brutos da fonte, grava regra/evidência/versão e expõe cobertura e Pareto 80/20 por banca, concurso e ano. As primeiras regras configuráveis cobrem Improbidade Administrativa; critérios sem correspondência ficam identificados para enriquecimento, sem classificação generativa silenciosa.

Fila de concursos oficiais: `config/contest_queue.json` registra cinco certames PCSP/VUNESP 2023, PF/CEBRASPE 2025 e PRF/CEBRASPE 2021. Foram importados o piloto PCSP2304 Investigador V1 (80 questões; PDF público espelhado, sem figuras incorporadas) e os PDFs oficiais CEBRASPE de PF Delegado 2025 (120 itens, 6 anulados) e PRF 2021 (112 itens, 9 anulados); o gráfico PRF foi preservado como ativo local. A VUNESP exige sessão de candidato para seus arquivos; os outros quatro cargos PCSP ainda aguardam acesso aos respectivos pares caderno/gabarito.
