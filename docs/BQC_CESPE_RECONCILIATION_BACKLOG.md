# Backlog de reconciliação BQC/CESPE

Este backlog transforma a meta de reconstruir cada ocorrência do legado em etapas verificáveis. O banco legado é uma coleção de alegações e pistas; nenhuma concordância interna substitui evidência oficial. A busca em índice oficial produz candidatos, nunca homologação automática.

## Estado de execução

**Base:** fila privada de 24.357 ocorrências, fonte preservada e sem promoção. **Piloto concluído:** índice local privado de 49 PDFs oficiais CEBRASPE / 536 páginas; 100 ocorrências prioritárias processadas em clone isolado. O piloto encontrou 240 páginas candidatas para 30 ocorrências; 18 ocorrências tiveram um primeiro resultado sem empate no limiar, 12 ficaram ambíguas, 69 não tiveram candidato acima do limiar e uma consulta era curta demais. Os 100 casos continuam sem revisão humana, elegibilidade ou homologação. O relatório completo da execução está em `BQC_CESPE_RECONCILIATION.md`.

## Regras que não podem ser relaxadas

- O ID e o snapshot original por ocorrência são imutáveis; duplicatas textuais são candidatas a crosswalk, não descarte.
- CSV, SQLite e JSONL do mesmo legado são representações correlacionadas, não fontes independentes.
- Qconcursos, blogs e mecanismos de busca servem para descoberta; identidade final exige caderno oficial e contexto de ocorrência.
- Gabarito exige documento definitivo oficial e vínculo entre item, caderno, cargo, forma e chave. Retificações/anulações entram como versões/eventos.
- Direitos, ausência de alternativa, mídia/contexto e conflitos permanecem explícitos. `sem resultado` não significa “não existe”.
- Bronze original, PDFs licenciados, índices, filas de pesquisa, exports com texto e telemetria pessoal ficam fora do Git.
- Nunca fazer promoção produtiva, merge ou deploy neste fluxo; A09 exige auditoria independente e aceite explícito.

## Épicos e tarefas

### E0 — Integridade e inventário do legado

- [x] E0.1 Importar as 24.357 ocorrências de BQC para staging privado, uma linha por ocorrência, preservando ID/localizador/snapshot/hash e alegações legadas.
- [x] E0.2 Produzir relatório de conservação, contagem por status, grupos repetidos candidatos, conflitos, elegibilidade e homologação.
- [x] E0.3 Manter os dados de origem em leitura; executar piloto em backup independente da fila.
- [ ] E0.4 Registrar inventário completo dos cinco CSVs, SQLite 23 tabelas e JSONL, comparando por chaves/campos e não somente por ordem/contagem; explicar cada divergência e projeção ausente.
- [ ] E0.5 Medir campos ausentes, alternativas truncadas, encoding, chaves inválidas, datas impossíveis, observações e colisões de ID por ocorrência.
- [ ] E0.6 Validar restauração do backup de fila em outro caminho privado e comparar hashes/conservação.

### E1 — Aquisição e governança de fontes

- [x] E1.1 Criar índice textual reconstruível para PDFs oficiais CEBRASPE capturados, guardando os bytes, manifestos e texto extraído apenas em área privada.
- [x] E1.2 Validar URL HTTPS/host, hash SHA-256, legibilidade, paginação, tipo de documento e normalização do fragmento de página.
- [x] E1.3 Auditar a diferença de URL por fragmento: 18 referências de página apontam ao mesmo recurso capturado após remover `#fragment`; a normalização foi confirmada com URL canônica e SHA-256.
- [ ] E1.4 Inventariar fontes oficiais VUNESP e CEBRASPE locais e remotas: cadernos, gabaritos definitivos, retificações, anulações, data de aplicação, cargo e forma.
- [ ] E1.5 Para cada documento faltante, pesquisar primeiro no portal oficial; registrar URL, data, hash, status de direitos e razão quando não recuperável.
- [ ] E1.6 Definir uma matriz de direitos e retenção para PDFs completos, texto extraído, metadados, hashes e citações; não subir bytes licenciados.
- [ ] E1.7 Implementar conectores limitados a pesquisa pública e host oficial, com rate limit, timeout, cache, retries finitos e respeito a termos/robots; sessão/cookies autenticados não fazem parte do escopo aprovado.

### E2 — Reconstrução de ocorrência e identidade

- [x] E2.1 Criar busca local aproximada por página com âncoras raras, desempate por score e abstenção quando a consulta é curta ou os melhores resultados empatam.
- [x] E2.2 Rodar piloto em 100 ocorrências prioritárias no clone privado e preservar saída de candidatos, score, página, URL e hash.
- [ ] E2.3 Avaliar manualmente precisão/recall do ranking numa amostra anotada independente; ajustar limiares por tipo de questão sem reduzir abstenção para fabricar cobertura.
- [ ] E2.4 Completar crosswalk entre IDs históricos e ocorrências oficiais; separar identidade do conteúdo, ocorrência, caderno/forma e duplicata de fonte.
- [ ] E2.5 Recuperar contexto compartilhado, tabelas, figuras, imagens e dependências; quarentenar item quando a reprodução em texto não preserva o instrumento.
- [ ] E2.6 Confirmar enunciado completo, alternativas ordenadas, item/número, cargo, forma e data de aplicação. Não usar apenas o texto de resposta para atribuir concurso.
- [ ] E2.7 Investigar explicitamente ocorrências com ano impossível, alternativas ausentes, enunciado truncado e grupos de gabarito legado conflitante.
- [ ] E2.8 Manter ocorrências repetidas distintas quando caderno/cargo/prova forem diferentes; gerar sugestão de crosswalk sem fundir registros.

### E3 — Parsers e Golden Datasets

- [ ] E3.1 Montar Golden Dataset oficial VUNESP: caderno + gabarito definitivo + evidência de origem + revisão humana; não usar legado para completar o mínimo.
- [ ] E3.2 Montar Golden Dataset oficial CEBRASPE com questões C/E, múltipla escolha, contexto compartilhado, tabelas, formas/cadernos e itens anulados/retificados.
- [ ] E3.3 Anotar expectativas por página/item/campo: quantidade de questões, alternativas, gabarito, contexto, tipo e metadados da prova.
- [ ] E3.4 Testar parsers contra PDFs digitais e scans/OCR, quebras de página/coluna, cabeçalhos, tabelas de chave, caracteres acentuados e alternativas que continuam na página seguinte.
- [ ] E3.5 Calcular métricas por campo e tipo documental; erro ou ambiguidade deve ir para quarentena com motivo, nunca ser omitido.
- [ ] E3.6 Verificar ocorrência, identidade de alternativas e scoring de forma independente do pipeline que gerou a reconstrução.

### E4 — Revisão, decisão e promoção

- [x] E4.1 Registrar eventos append-only para disposição terminal/reabertura e bloquear revisão oficial de uma ocorrência em quarentena sem reabertura explícita.
- [ ] E4.2 Implementar workbench humano mostrando legado e fonte oficial lado a lado, páginas/locators, hash, diferenças, contexto, chave e histórico de retificações.
- [ ] E4.3 Exigir verificação humana por campo e papel/identidade de revisor verificável; string de ator declarada não equivale a autenticação.
- [ ] E4.4 Formalizar estados terminais `officially_reconciled`, `quarantined`, `search_exhausted`, `blocked_rights`, com política de reabertura, evidência e métricas.
- [ ] E4.5 Separar consenso comunitário, comentário/ranking da plataforma e autoridade oficial; comentários não viram gabarito.
- [ ] E4.6 Exigir que uma ocorrência oficialmente reconciliada tenha todos os campos mandatórios suportados pelo mesmo caderno oficial e resposta por chave definitiva correspondente.
- [ ] E4.7 Criar export canônico de elegíveis em lote, dry-run, diff e recibo; exigir aceite explícito antes de qualquer promoção fora do staging.

### E5 — Escala e operação completa

- [ ] E5.1 Conduzir próxima execução em batches retomáveis, com prioridade para anos impossíveis, grupos conflitantes, lacunas estruturais e provas/cargos sem cobertura.
- [ ] E5.2 Revisar candidato por candidato; jamais converter resultados do índice local ou snippets em aceitação automática.
- [ ] E5.3 Persistir consultas, provedor, versão, timestamp UTC, resposta/hash, fontes, erro, tentativas, bloqueio, limitação e motivo de abstenção.
- [ ] E5.4 Definir limites de custo/tempo, checkpoints, concorrência serializada, retry finito e retomada após interrupção.
- [ ] E5.5 A cada batch, emitir relatório de conservação: entrada, preservados, processados, candidatos, conflitos, quarentena, terminalizados, elegíveis, homologados e não processados por motivo.
- [ ] E5.6 Executar controles de duplicidade, conflitos, validade temporal, anulação/retificação e reprocessamento idempotente.

### E6 — Paridade com Exam Intelligence

- [ ] E6.1 Auditar cada capacidade BQC/QDP-RC3/QDP-RC4/QC Builder contra o modelo atual: comentários/ranking, estatísticas, observações, consenso, mídia/contexto, identidade/permutação, crosswalk e HRE.
- [ ] E6.2 Implementar import/export CSV, XLSX, JSON, JSONL e Parquet com schema versionado, IDs imutáveis e recibos de conservação.
- [ ] E6.3 Validar analytics/Gold apenas sobre ocorrências elegíveis; excluir staging/quarentena e fontes comunitárias não autoritativas.
- [ ] E6.4 Validar integração com API local: leitura somente de questões elegíveis, chave escondida na experiência do aluno e telemetry de tentativa vinculada à versão da ocorrência.
- [ ] E6.5 Testar backup/restauração, migração, concorrência e recuperação sem alterar bases originais.

### E7 — M001, auditoria e handoff

- [ ] E7.1 Fechar requisitos M001 com corpus autorizado de 1.000+ questões, incluindo exame oficial VUNESP/gabarito definitivo verificado independentemente.
- [ ] E7.2 Executar ao menos uma tentativa real local e confirmar persistência de resposta, confiança, tempo, scoring e contexto de estudo.
- [ ] E7.3 Atualizar A00–A08 somente com evidência executada; manter A09 pendente de auditor independente e aceite explícito.
- [ ] E7.4 Preparar pacote de auditoria com diff, commits, código, migrações, contratos, testes, logs, recibos, inventário e pendências comprovadas.
- [ ] E7.5 Produzir handoff de reconciliação para a outra estrutura: arquitetura, interfaces, invariantes, runbook, dados não incluídos e próximos passos.
- [ ] E7.6 Não fazer merge, deploy, promoção produtiva nem push até os gates e autorizações acordados.

## Próximo lote recomendado

1. Conferir as 100 saídas do piloto e rotular manualmente match, ambiguidade ou falso candidato com páginas oficiais abertas.
2. Transformar os matches confirmados em casos de teste/dataset ouro sem gravar nenhuma promoção canônica.
3. Construir a tela/revisão em lote para remover a dependência de inspeção improvisada de JSONL.
4. Só então executar um batch maior, medindo precisão e horas humanas antes de escalar para as 24.357 ocorrências.


## Execucao complementar 2026-12-12

O matching contra o indice oficial local agora usa exclusao mutua por fila SQLite, inclusive quando as saidas sao diferentes. Cada tentativa guarda um snapshot JSONL dos candidatos no ledger; a saida e reconstruida a partir do ledger para todos os alvos pesquisados com a mesma versao do indice. Assim, uma interrupcao depois do commit no SQLite e antes da troca atomica do JSONL pode ser retomada sem perder linhas nem repetir tentativas. Testes removeram o artefato apos a gravacao no ledger e executaram chamadas concorrentes ao mesmo alvo com arquivos de saida diferentes; a recuperacao ocorreu sem perder linhas nem duplicar tentativas.

Validacao: `tests/` do Exam Intelligence, 78 aprovados; `integrations/qc_dataset_builder/tests`, 70 aprovados; Ruff nos quatro arquivos alterados, aprovado; compilacao Python e `git diff --check`, aprovados. `ruff check .` continua falhando em 61 apontamentos fora dos quatro arquivos alterados, principalmente importacao de testes e estilo legado; nao foram aplicadas correcoes fora do escopo.

O mecanismo de retomada, manifesto com IDs selecionados/checkpoints atomicos e serializacao concorrente do indice local foram implementados e testados. E5.4 permanece parcialmente aberto para politica de retry finito, limites operacionais e stress concorrente. Nenhuma pesquisa de 24.357 ocorrencias foi executada nesta continuacao. A calibracao independente do ranking, revisao humana e busca publica por ocorrencia continuam pendentes; candidatos nao sao homologacoes.
