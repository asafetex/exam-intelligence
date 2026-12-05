# Backlog do Concurso AI

Atualizado em 6 de novembro de 2026. Este registro substitui a lista antiga, que repetia bloqueios e mantinha itens implementados como pendentes.

## Concluido no projeto

- Pipeline local SQLite: importacao, deduplicacao por Q-ID, proveniencia, assets, integridade, logs e checkpoints.
- Ferramentas de estudo: fila de questoes novas/erradas/vencidas, tentativas append-only, categorias de erro, estatisticas, exportacao de historico e revisao FSRS offline.
- Analise: incidencia por banca/assunto, prontidao psicometrica, ocorrencias e candidatos a similaridade sem fundir questoes, taxonomia atomica e Pareto.
- Acervo policial raw: catalogo versionado, PDFs publicos baixados com SHA-256, registro SQLite separado e relatorio de status.
- Importadores locais VUNESP e CEBRASPE, incluindo itens C/E, anulacoes e figuras reconhecidas.
- Backup transacional do SQLite e assets com manifesto e hashes.
- Interface de estudo local sem CDN/telemetria; politica de captura QConcursos em fail-closed no CLI e extensao.
- Documentacao da arquitetura futura para comentarios com snapshots, sem reutilizar comentarios de QConcursos agora.
- Referencias de repositorios avaliadas e decisoes documentadas em `REPOSITORY_REVIEW.md`.
- Verificacao historica desta rodada: 60 testes passaram, Chrome smoke local passou, `doctor` no `.venv` sem avisos e regressao de importacao/restart passou com banco canonico inalterado.

## Pendencias reais

### BLOQUEADO: autorizacao da fonte QConcursos

- Captura, importacao e armazenamento de questoes/comentarios do QConcursos permanecem pausados. Os termos publicados vedam interacao por software e reproducao sem autorizacao escrita. A extensao esta sem permissao de aba e o comando encerra antes de abrir navegador ou banco.
- Para reabrir esse item e necessario documento de autorizacao ou API/exportacao licenciada. Nao enviar cookies ou credenciais.
- Com autorizacao, executar auditoria de uma amostra, duplicatas, comentarios, imagens, retencao e limites de acesso antes de qualquer lote.

### FECHADO: artefatos ja catalogados do acervo policial raw

Os 40 concursos do catalogo possuem agora 71 arquivos adquiridos e verificados; o SQLite raw registra zero pendentes e zero falhas. Al?m dos cadernos oficiais PC/PE Agente P1/P2 com justificativas preliminares, dos gabaritos PMESP 2021 e da prova/gabaritos do Agente da Policia Judicial CPNUJE 2024, foram incorporados os gabaritos definitivos oficiais PC-SP 2023 para Perito Criminal e M?dico Legista. O downloader usa a cadeia TLS confiavel do Windows sem desativar validacao. O inventario dos concursos catalogados esta completo para os itens diretos disponiveis. A busca por outros concursos e cargos continua como expansao de fontes, nao como falha desses downloads.

### AGUARDA DADOS REPRESENTATIVOS

- Calibrar similaridade, consenso comunitario e dificuldade com amostra oficial maior e revisao humana; nao publicar metricas como calibradas antes disso.
- Expandir VUNESP para os cargos policiais faltantes e adicionar FGV/FCC/CEBRASPE com provas e gabaritos oficiais disponiveis.
- Medir incidencia temporal e recencia a partir de ocorrencias oficiais suficientes, sem fundir questoes parecidas.
- Expandir o dicionario atomico e revisar classificacoes com provas reais; nao inferir topicos ausentes por LLM sem evidencias.
- Classificar comentarios somente quando houver fonte licenciada e fluxo de revisao humana.

### PROXIMA ITERACAO DE PRODUTO

- Simulado persistente com marcacao, posicao, temporizador e resultado restauravel.
- Busca textual local por enunciado, alternativa, banca, topico e fonte.
- Overrides de taxonomia auditaveis (autor, data, justificativa).
- Restauracao completa de backup com validacao em diretoria temporaria e instrucao operacional.
- Revisao visual manual da interface web em Chrome/Edge; o smoke Selenium da fixture passou, mas nao substitui a inspecao visual da UI.

Esses itens nao sao falhas de captura nem estao ocultos: dependem de decisao/prioridade de produto. Caderno de erros, revisao vencida e filtros existentes ja estao implementados.

### INTEGRADO: Exam Intelligence

- O código do Builder foi espelhado em `integrations/qc_dataset_builder/` no repositório Exam Intelligence.
- O adapter `question_batch_v1` (entrada v0 compativel), staging, envelope Bronze append-only, revisao de direitos/proveniencia/midia, promocao explicita e telemetria estao implementados.
- A cópia local ainda não foi sincronizada para o banco Exam Intelligence. A verificação de contrato encontrou 564 questões em 45 grupos de prova, sem erro de schema; isso foi validação local, não transferência.
- O M001 segue pendente de corpus autorizado com pelo menos 1.000 questões, um par oficial VUNESP/gabarito, ingestão executada no banco integrado e evidência de diagnóstico por tópico.
- Testes atuais neste worktree: 67 Builder e 90 Exam Intelligence em Python 3.13.12. Testes sintéticos não substituem execução com corpus aceito.
- HRE local deterministico tem orcamento maximo, cache, sugestoes para revisao e abstencao; sem rede, vinculo ou promocao automatica.
- Receipts dos gates da Fase A: `../../docs/PHASE_A_EXECUTION_RECEIPT_2026-12-04.md`.

## Seguranca e direitos

- Solver de CAPTCHA, evasao, rotacao de contas, coleta de cookies/sessao e respostas automaticas ficam fora do escopo.
- Imports HTML sao para fontes com permissao de armazenamento/processamento. PDFs oficiais publicos seguem com URL, metadados, data de coleta e SHA-256.
- Termos QConcursos: https://www.qconcursos.com/termos-de-uso/ .
- Nao ha backlog de distribuicao/publicacao: este projeto e local. Qualquer distribuicao futura exige revisao de direitos e licencas.

## Referencias avaliadas

- Scraper de Caio Pereira: referencia historica; fluxo que envia respostas nao foi reintroduzido.
- ETL Treinamentos: padroes de checkpoints por hash, escrita atomica, logs, filtragem e proveniencia.
- Machine Sandbox: `None != 0`, fail-closed, revisao humana e dados originais imutaveis.
- Questoes Aqui: referencia de filtros URL e praticas locais; nenhum endpoint foi tratado como API do QConcursos.
- Detalhes: `REPOSITORY_REVIEW.md`.
