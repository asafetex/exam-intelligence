# Handoff: Scraping Concursos → Exam Intelligence

**Atualizado:** 2026-12-04
**Repositório de destino:** `asafetex/exam-intelligence`
**Commit integrado atual:** [`0180f8005653d21f06dbd96d96f48a098bb8b8be`](https://github.com/asafetex/exam-intelligence/commit/0180f8005653d21f06dbd96d96f48a098bb8b8be)
**Estado:** o fluxo de aquisição, banco de questões, prática e telemetria foi conectado no código. A reconciliação com a outra estrutura do Exam Intelligence ainda precisa comparar o que foi construído na conversa paralela.

## Objetivo deste handoff

Tratar Scraping Concursos e Exam Intelligence como partes do mesmo sistema de estudo. O Scraping encontra fontes, extrai provas e questões, normaliza e alimenta o acervo. O Exam Intelligence usa esse acervo para aplicar questões, registrar tentativas e medir aprendizagem.

Este handoff entrega à próxima conversa a estrutura que já existe neste repositório. A outra conversa deve primeiro inspecionar o projeto que desenvolveu e mapear compatibilidades, sobreposições e conflitos para que as duas linhas de trabalho possam ser reunidas sem apagar funcionalidades úteis.

## Fluxo integrado que já está no repositório

```text
fontes locais autorizadas
  → QC Dataset Builder: aquisição, parsing, normalização e QA
  → contrato question_batch_v0
  → Exam Intelligence API: staging, direitos, revisão e promoção
  → banco canônico: fonte, prova/caderno, questão, ocorrência e gabarito versionado
  → Mini-QC: sessão e apresentação da questão/estímulo
  → attempt + study_context: resposta, confiança, duração e snapshots
  → diagnóstico de sessão por tópico
```

O banco canônico e o registro de aprendizagem pertencem ao fluxo integrado do Exam Intelligence. O Builder continua responsável por adquirir e preparar evidências para esse banco; não deve criar um segundo acervo canônico independente.

## O que já foi integrado

- O código fonte do QC Dataset Builder está espelhado em [`integrations/qc_dataset_builder/`](../integrations/qc_dataset_builder/), com CLI, parser, importadores, PDFs VUNESP/CEBRASPE, estudo local, FSRS, relatórios, taxonomia, web local, extensão pausada, testes e documentação.
- O adapter `question_batch_v0` envia dados normalizados por HTTP local. Comentários comunitários, tentativas locais, caminhos de arquivos, perfis do navegador e bytes de mídia não fazem parte do lote.
- A API faz staging e quarentena, registra decisões de revisão, exige confirmação explícita para promover e mantém gabaritos fora das respostas do banco de questões.
- A identidade canônica considera tipo, enunciado, estímulo e conteúdo das alternativas sem depender da ordem ou dos rótulos. Ocorrências preservam prova, caderno, número, ordem, rótulos e apresentação.
- O Mini-QC exibe enunciado e estímulos. Sessões usam `question_id` com `occurrence_id`; o endpoint `next` devolve a questão já exibida em chamadas repetidas até que haja tentativa.
- Tentativas persistem resposta inicial/final, mudança de resposta, confiança pré-feedback, duração, gabarito/identidade/scoring snapshots e contexto opcional. A API também expõe diagnóstico por tópico da sessão.
- A migração atual é schema v5; `ingestion_review_event` mantém trilha append-only de decisões, revisores e motivos.
- A API é loopback-only. Não exponha nem faça reverse proxy para rede.

## Evidência e estado dos dados

- No commit acima: 73 testes do Exam Intelligence passaram; 64 testes do Builder passaram tanto na origem local quanto no espelho integrado.
- Dry-run local do contrato: 564 questões em 45 grupos de prova, 381 com gabarito oficial, 15 anuladas e zero erros de schema. Isso validou o formato; não transferiu registros.
- Nenhum banco SQLite, PDF, comentário, tentativa pessoal, log, perfil/cookie de navegador ou asset privado foi enviado ao GitHub ou sincronizado para o banco integrado.
- M001 continua aberto em [issue #1](https://github.com/asafetex/exam-intelligence/issues/1). A aceitação com dados ainda requer corpus autorizado de pelo menos 1.000 questões, uma prova VUNESP com gabarito final verificado independentemente e uma execução real de Mini-QC com tentativa, contexto e diagnóstico por tópico.
- A issue também lista formatos CSV/XLSX com preview/mapeamento, adapter Quest API, prova de zero falhas silenciosas e fixtures semânticas como critérios ainda não demonstrados.

## Como a conversa paralela deve reconciliar o que construiu

1. Leia este handoff, [`QC_BUILDER_INTEGRATION.md`](QC_BUILDER_INTEGRATION.md), [`PROJECT_STATE.md`](PROJECT_STATE.md), [`M001_FOUNDATION.md`](M001_FOUNDATION.md) e [`DATA_MODEL.md`](DATA_MODEL.md).
2. Inspecione o outro repositório como fonte real de código: módulos, bancos/migrações, APIs, importadores, UI/runner, scoring, FSRS, identidade de questão, telemetria, testes, configurações e dados operacionais.
3. Produza um mapa com quatro resultados por capacidade: já existe aqui, só existe lá, existe dos dois lados com diferenças, ou falta nos dois lados. Para itens duplicados, compare contratos e comportamento antes de sugerir descarte.
4. Trace cada integração proposta até o modelo canônico deste repositório: `source_asset`/`ingestion_record`, `exam`/`exam_form`, `question`/`question_occurrence`, `answer_key`, `practice_session`/`session_item`/`attempt` e `study_context`.
5. Recomende uma arquitetura única e modular, preservando aquisição ETL e aprendizagem/telemetria como capacidades conectadas. Não reintroduza uma fronteira de produtos separados nem crie um segundo banco canônico.
6. Separe migração de código de ingestão de dados. Antes de importar dados do outro projeto, identifique origem, direitos, dados pessoais e dependências de mídia; não publique bases, PDFs ou credenciais no GitHub.
7. Depois do mapa, implemente a reconciliação por mudanças pequenas, com migrações compatíveis, testes de integração e atualização deste handoff/`PROJECT_STATE.md`.

## Prompt para continuar na conversa conectada ao outro projeto

> Leia `docs/SCRAPING_TO_EXAM_INTELLIGENCE_HANDOFF.md` no repositório `asafetex/exam-intelligence` e inspecione o projeto que você desenvolveu nesta conversa. Os dois lados são componentes do mesmo sistema pessoal de preparação: o Scraping adquire e normaliza provas/questões; o Exam Intelligence usa o banco de questões e mede aprendizagem por tentativas e contexto. Faça uma análise 360 do outro projeto e entregue um mapa de compatibilidade: capacidades que só existem de cada lado, duplicações com diferenças, conflitos de modelo/API, integrações possíveis e lacunas. Use o banco canônico e o fluxo de telemetria documentados aqui como contexto. Não trate os projetos como produtos separados nem descarte código antes de comparar comportamento, testes e migrações. Identifique separadamente qualquer transferência de dados e seus requisitos de origem/direitos. Depois do mapa, proponha e execute uma sequência de integração incremental, atualizando testes e documentação.
