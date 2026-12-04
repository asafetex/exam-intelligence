# ReconciliaÃ§Ã£o QC Builder â†” Exam Intelligence

**Atualizado:** 2026-12-04
**Estado:** cÃ³digo integrado; ingestÃ£o do acervo local e aceitaÃ§Ã£o M001 ainda pendentes.

O QC Dataset Builder Ã© agora o ETL local de aquisiÃ§Ã£o/normalizaÃ§Ã£o do mesmo sistema de aprendizagem. O Exam Intelligence mantÃ©m o banco canÃ´nico, a aplicaÃ§Ã£o de questÃµes e a telemetria do candidato. O cÃ³digo do Builder estÃ¡ espelhado em [`integrations/qc_dataset_builder/`](../integrations/qc_dataset_builder/); o mapeamento de campos e o fluxo operacional estÃ£o em [`QC_BUILDER_INTEGRATION.md`](QC_BUILDER_INTEGRATION.md).

## O que foi integrado

- Adapter `question_batch_v0` no Builder, agrupado por prova e com direitos desconhecidos por padrÃ£o.
- API local no Exam Intelligence para staging/quarentena, promoÃ§Ã£o explÃ­cita, leitura da questÃ£o canÃ´nica, criaÃ§Ã£o de sessÃ£o e registro append-only de tentativa.
- Mapeamento de fonte, lote, questÃ£o canÃ´nica, ocorrÃªncia, alternativas, estÃ­mulo e gabarito versionado Ã s tabelas existentes do schema v5.
- SessÃµes preservam confianÃ§a prÃ©-feedback, duraÃ§Ã£o, resposta inicial/final, ocorrÃªncia e snapshot de gabarito/identidade para permitir leitura posterior da telemetria.
- 64 testes do Builder e 72 testes do Exam Intelligence passaram no checkout que originou esta atualizaÃ§Ã£o.

## ConteÃºdo que nÃ£o foi transferido

Os 564 registros no SQLite local, PDFs, bancos, exports, comentÃ¡rios comunitÃ¡rios, tentativas locais, perfis de navegador, cookies, assets binÃ¡rios e logs nÃ£o foram publicados. O contrato omite comentÃ¡rios, tentativas pessoais, caminhos locais e bytes de mÃ­dia. A validaÃ§Ã£o de contrato sobre o banco local reportou 45 grupos de prova, 564 questÃµes e zero erros de schema; ela foi somente local e nÃ£o equivale a uma sincronizaÃ§Ã£o.

O endpoint API Ã© single-user e fica em `127.0.0.1`; nÃ£o exponha a uma rede. Direitos nÃ£o reconhecidos, dependÃªncias de mÃ­dia e conflitos de revisÃ£o permanecem em
eeds_review`. A promoÃ§Ã£o nÃ£o faz verificaÃ§Ã£o independente de licenÃ§a: a decisÃ£o Ã© explÃ­cita do operador e os registros continuam com metadados de direitos.

## Estado de M001

M001 permanece ativo na issue #1. O adapter e as rotas suportam a ingestÃ£o e as tentativas, mas ainda falta executar o caminho com um corpus autorizado de pelo menos 1.000 questÃµes, um par oficial VUNESP/gabarito, o diagnÃ³stico por tÃ³pico e registrar as evidÃªncias de aceite. NÃ£o marque o milestone como concluÃ­do atÃ© essa execuÃ§Ã£o.

O PR #5 de pesquisa foi fechado sem merge em 2026-12-04; ele nÃ£o representava a implementaÃ§Ã£o do Builder nem altera o status de M001. Os demais PRs conhecidos jÃ¡ estavam fechados/mesclados.
