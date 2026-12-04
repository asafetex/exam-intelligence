# Reconciliação: QC Dataset Builder V2 local

**Verificado em:** 2026-12-04  
**Aplicação local:** `qc-dataset-builder` 2.6.0, pasta `scraping-qconcursos-v2`  
**Repositório desta nota:** `asafetex/exam-intelligence`  
**Status:** inventário/handoff; o código local não foi incorporado neste repositório.

## Por que esta nota existe

A cópia local examinada não tem diretório `.git` nem remote configurado. O repositório GitHub acessível, `asafetex/exam-intelligence`, tem outro nome, finalidade, arquitetura e backlog. A relação entre os dois projetos não foi estabelecida como uma integração de software. Esta nota registra fatos para uma conversa posterior de reconciliação sem tratar os produtos como um só.

## O que existe na cópia local

O QC Dataset Builder é uma aplicação Python local para ingestão autorizada, acervo de provas, organização SQLite, análise descritiva e estudo pessoal. A superfície funcional encontrada inclui:

- importação e inspeção de HTML local autorizado, importação de JSON/JSONL legado, checkpoints, retomada e log;
- parsing de questões, alternativas, assuntos, gabaritos marcados como oficiais, tentativas visíveis, comentários e metadados de imagens;
- banco SQLite com migrações, upsert, transações, estatísticas, auditoria de integridade e assets;
- exportação CSV, JSONL, Parquet opcional, JSONL de conhecimento e histórico de estudo;
- catálogo separado de provas policiais com proveniência e SHA-256, além de importadores de PDFs VUNESP e CEBRASPE com preview e confirmação explícita;
- CLI e interface web local para estudo, histórico append-only de tentativas, estatísticas e revisão FSRS offline;
- relatórios descritivos, prontidão psicométrica descritiva, similaridade, taxonomia determinística, backup verificável e diagnóstico de dependências/banco;
- extensão de navegador pausada e captura automatizada de QConcursos bloqueada.

Verificação local em 2026-12-04: 61 testes passaram. O comando `doctor` retornou 11 verificações OK, sem erros ou avisos. O banco local foi reportado com 564 questões, 381 gabaritos oficiais, 15 itens anulados e nenhuma tentativa de estudo. Os dados locais não foram copiados para este repositório.

## O que existe neste repositório GitHub

`exam-intelligence` é um produto separado. Sua documentação define um sistema local-first com esquema/cânone próprio; M001 continua sendo a entrega ativa em `docs/PROJECT_STATE.md` e na issue #1. A aplicação local QC não implementa nem valida os critérios M001, então a issue #1 permanece aberta.

Há um documento de pesquisa do edital-audit-tutor no PR #5. O PR registra que checkout e linhas do QC Builder não foram verificados e que não solicita merge; há decisões de arquitetura pendentes. Ele foi fechado sem merge nesta reconciliação. PRs #2, #3 e #4 já estavam fechados/mesclados. Esta nota não fecha a issue #1 nem declara o M001 concluído.

## Limites e pendências da aplicação local

- Captura automatizada do QConcursos e coleta de comentários exigem autorização escrita ou API/exportação licenciada. Não importar nem compartilhar cookies, credenciais ou perfil do navegador.
- IRT/TRI e dificuldade não estão calibrados; os relatórios correspondentes são descritivos.
- Simulado persistente, busca textual geral, overrides auditáveis de taxonomia, exercício de restauração e revisão visual manual permanecem no backlog local.
- A fixture HTML precisa de confirmação de origem/direitos antes de publicação pública.
- `references/py-fsrs/` é um clone Git aninhado; definir submódulo ou cópia licenciada antes de publicar.
- `data/` contém aproximadamente 319 MB de bancos, PDFs/assets e perfis Chrome. Esse conteúdo, cookies, exports privados e logs não devem ser enviados ao GitHub.

## Fronteira de integração

Nenhum conector ou transferência automática entre os projetos foi confirmado. O Builder tem exportações locais; isso, por si só, não demonstra uma integração compatível com o esquema Exam Intelligence. Uma proposta futura precisa especificar mapeamento de esquema, proveniência, direitos dos dados, tratamento de gabaritos/comentários, validação, destino e critérios de aceite antes de mover dados ou código.

## Próximos passos para reconciliar

1. Identificar/criar o repositório correto para `scraping-qconcursos-v2` e conectar a cópia local a ele.
2. Rever `CAPABILITIES.md`, `BACKLOG.md`, status de licença/fixtures e política de arquivos locais.
3. Resolver a forma de incluir Py-FSRS (submódulo ou vendorização licenciada).
4. Comparar os esquemas apenas depois de selecionar um contrato de integração e obter autorização sobre as fontes.
5. Manter M001 e a issue #1 como trabalho próprio do Exam Intelligence até que seus critérios sejam implementados e demonstrados neste repositório.
