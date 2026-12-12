# BQC/CESPE: pesquisa de reconstrução por ocorrência

**Situação em 2026-12-04:** fila completa criada em staging privado; pesquisa individual iniciada; nenhuma ocorrência homologada.

## Regra de tratamento

As 24.357 ocorrências são alegações de uma fonte legada não autenticada. CSV, SQLite e RC4 são cópias correlacionadas, não três fontes independentes. Concordância entre elas não prova ano, identidade, enunciado, alternativas ou gabarito.

Cada ocorrência permanece separada, mesmo quando o enunciado normalizado se repete. A fila preserva o ID legado, localizador de origem, snapshot bruto integral com alternativas e metadados, hash do snapshot, enunciado literal, gabarito e ano como **alegações legadas**. Pesquisa, URL, classificação declarada da fonte, localizador no documento, hash capturado, afirmações reconstruídas por campo, conflitos e eventos de revisão são registrados à parte. Uma cópia secundária pode ser uma pista; não sustenta uma reconstrução final.

“Fonte oficial” e “correspondência exata” recebidas no registro de pesquisa são declarações do pesquisador (`claimed_source_tier`, `match_claim`). Só uma revisão humana explícita, após conferir a ocorrência em caderno oficial e a resposta em gabarito definitivo oficial cujos bytes e SHA-256 estejam registrados, pode fechar a reconstrução. Fechar essa revisão não promove o item para o banco canônico.

## Reconciliação quantitativa

| Medida | Resultado | Interpretação |
|---|---:|---|
| Questões no SQLite BQC RC2 | 24.357 | IDs distintos na extração recebida |
| Linhas de dados nos cinco CSVs | 24.357 | Mesma população legada; não são prova independente |
| Alternativas no SQLite BQC | 63.609 | Preservadas no snapshot original Bronze |
| Ocorrências BQC importadas para a fila privada | 24.357 | Uma por projeção/ocorrência; conservação verificada |
| Novos alvos criados nesta execução | 24.357 | Fila reexecutável e idempotente |
| Grupos de enunciado repetido candidatos | 238 | NFKC, casefold e espaços; não deduplicados |
| Grupos com gabaritos legados conflitantes | 17 | Abrangem 35 ocorrências; precisam de ocorrência e chave oficiais |
| Cópias CSV/SQLite/RC4 com divergência de enunciado | 8.031 | A correspondência anterior era candidata por ID/ordem |
| Ocorrências rotuladas como ano 1965 | 27 | Só uma cita 1965 no próprio enunciado |
| Ocorrências pesquisadas individualmente | 40 | Todas as 27 marcadas 1965 e as 13 com outros anos impossíveis |
| Tentativas de busca registradas | 70 | Repeated searches are preserved as separate attempts |
| Ocorrências com candidato de texto em caderno oficial | 27 | 26 com ano proposto; uma aparece em duas formas TCU e segue ambígua |
| Pistas encontradas somente em fontes secundárias | 9 | Descoberta apenas; não autorizam reconstrução |
| Ocorrências sem resultado oficial nessas buscas | 4 | “Sem resultado” não prova que o documento não exista |
| Ocorrências com resultado secundário, sem confirmação oficial | 9 | Não contam como correspondência nem reconstrução |
| PDFs oficiais capturados e hasheados em staging privado | 35 | Includes booklets and definitive keys; none are in Git |
| Ocorrências distintas com ano de prova proposto | 26 | PDFs capturados; correspondência ainda exige revisão humana |
| Occurrences with captured official booklet and definitive key | 6 | DPF/Perito 2013, Ipojuca 2009, OAB 2007.1 occurrences, and two PCRN occurrences applied in 2009; all require human review |
| Conflitos abertos / revisões humanas concluídas | 1 / 0 | Ipojuca 1965 vs. 2009 permanece pendente de aceite humano |
| Ocorrências elegíveis/homologadas/promovidas | 0 / 0 / 0 | Nenhuma promoção automática |
| Occurrences without an individual search (current queue) | 24.309 | Remaining corpus, visible in private queue |

As 20 localizações oficiais abaixo mostram que registros do grupo `ano=1965` pertencem a provas de outros anos. São afirmações de **ano de ocorrência**, não validação do conteúdo inteiro nem do gabarito.

| ID legado | Ano reconstruído candidato | Caderno oficial e localizador |
|---|---:|---|
| `CESPE-f9575e90b026e3c1dbf99649` | 2009 | [CEBRASPE Ipojuca](https://cdn.cebraspe.org.br/concursos/IPOJUCA2009/arquivos/IPOJUCA09_021_21.pdf#page=4), Prova U, item 95 |
| `CESPE-0397db0c8df6072311e3192e` | 2009 | [CEBRASPE DPE/ES](https://cdn.cebraspe.org.br/concursos/DPEES2009/arquivos/DPEES09_001_1.pdf), item 34 |
| `CESPE-555b93d05a45dfb851e94f4c` | 2009 | [CEBRASPE DPE/ES](https://cdn.cebraspe.org.br/concursos/DPEES2009/arquivos/DPEES09_001_1.pdf), enunciado de Carlos e Délcio |
| `CESPE-28a2f13afdd306f932e7c069` | 2008 | [CEBRASPE TJ/AL](https://cdn.cebraspe.org.br/concursos/_antigos/2008/TJAL2008/arquivos/TJAL08_001_1.PDF#page=21), enunciado de Roberto |
| `CESPE-532065d41d5fa53aff35e066` | 2010 | [CEBRASPE PC/ES](https://cdn.cebraspe.org.br/concursos/PCES2010/arquivos/PCES10_007_20.pdf#page=2), item 90 |
| `CESPE-1bbf5855f6089db8460bce6d` | 2014 | [CEBRASPE Câmara dos Deputados](https://cdn.cebraspe.org.br/concursos/CD_14_AT/arquivos/CAMARA14_024_24.pdf#page=9), item 112 |
| `CESPE-7020097e34f5e97d647defac` | 2012 | [CEBRASPE TRE/MS](https://cdn.cebraspe.org.br/concursos/TRE_MS_12/arquivos/TREMS12_003_06.pdf#page=7), questão 67 |
| `CESPE-7f2c411cdffde213ec95160d` | 2008 | [CEBRASPE TJ/CE](https://cdn.cebraspe.org.br/concursos/_antigos/2008/TJCE2008/arquivos/TJCE_CARGO_01_CAD_A.pdf#page=7), item 97 |
| `CESPE-6f1d586c8d61e28759cef4a5` | 2012 | [CEBRASPE MPE/TO](https://cdn.cebraspe.org.br/concursos/MPE_TO_12_PROMOTOR/arquivos/MPETO12_001_01.pdf#page=4), questão 13 |
| `CESPE-e249cde0e1462c7010e6df6d` | 2012 | [CEBRASPE MPE/TO](https://cdn.cebraspe.org.br/concursos/MPE_TO_12_PROMOTOR/arquivos/MPETO12_001_01.pdf#page=4), questão 11 |
| `CESPE-b71e8429dfd7fa7cbe20d8a9` | 2013 | [CEBRASPE DPF/Perito](https://cdn.cebraspe.org.br/concursos/DPF_12_PERITO/arquivos/DPF13CB_PER_01.PDF#page=4), item 25; [gabarito definitivo](https://cdn.cebraspe.org.br/concursos/DPF_12_PERITO/arquivos/Gab_definitivo_DPF13CB_PER_01.PDF#page=1), item 25 = C |
| `CESPE-a60c21e463c831eda30bf568` | 2013 | [CEBRASPE DPE/RR](https://cdn.cebraspe.org.br/concursos/DPE_RR_12/arquivos/DPERR13_001_01.pdf#page=7), questão 21 |
| `CESPE-2572b6d9969121c4d9bc55c0` | 2016 | [CEBRASPE TCE/PA](https://cdn.cebraspe.org.br/concursos/TCE_PA_16/arquivos/251TCEPA_025_01.pdf#page=2), item 82 |
| `CESPE-15aca4ed22e279b89ef2df33` | 2013 | [CEBRASPE TJDFT](https://cdn.cebraspe.org.br/concursos/TJDFT_13/arquivos/TJDFT13_002_11.pdf#page=6), item 89 |
| `CESPE-325f30b56aa2a36978491a63` | 2013 | [CEBRASPE PC/BA](https://cdn.cebraspe.org.br/concursos/PC_BA_13/arquivos/PCBA13_001_01.pdf#page=4), item 39 |
| `CESPE-533dc87932e92a4970a53dbc` | 2006 | [CEBRASPE TJ/RR](https://cdn.cebraspe.org.br/concursos/_antigos/2006/TJRR2006/arquivos/TJRR_002_2.pdf#page=15), questão 68, item I |
| `CESPE-9d779cda0f03c8a33b04a904` | 2008 | [CEBRASPE PC/RN](https://cdn.cebraspe.org.br/concursos/PCRN2008/arquivos/PCRN08_001_1.pdf#page=19), questão 83 |
| `CESPE-b27c0a11364be8225f229a55` | 2013 | [CEBRASPE TJ/ES](https://cdn.cebraspe.org.br/concursos/TJ_ES_13_NOTARIOS/arquivos/TJESPROV13_001_01.pdf#page=7), questão 34 |
| `CESPE-df495c2bb8fd71d5fa299c7f` | 2013 | [CEBRASPE DEPEN](https://cdn.cebraspe.org.br/concursos/DEPEN_13/arquivos/DEPEN13_010_18.pdf#page=2), item 82 |
| `CESPE-e44ec70a9aa293e87e40d558` | 2011 candidato | A frase aparece em [duas formas oficiais do TCU](https://cdn.cebraspe.org.br/concursos/TCU2011/arquivos/TCU111_001_01.pdf#page=7) (item 83) e [outra prova/cargo](https://cdn.cebraspe.org.br/concursos/TCU2011/arquivos/TCU111_002_06.pdf#page=6) (item 67). A ocorrência histórica exata não foi determinada; não afirmamos crosswalk.

Além da tabela, o item `CESPE-b71e8429dfd7fa7cbe20d8a9` foi comparado com o gabarito definitivo do DPF/Perito 2013: o item 25 é `C`, igual ao valor legado daquele registro. Os bytes do caderno e do gabarito foram capturados em staging privado e tiveram SHA-256 calculado; ainda falta revisão humana formal. Para Ipojuca, o caderno e o gabarito definitivo também foram capturados: Prova U, item 95 = `C`. O ano oficial 2009 conflita com a alegação legada 1965, e o conflito continua aberto. Os demais valores legados continuam sem comparação oficial.

Uma cópia secundária relaciona `CESPE-9aa4297315a84e7c6ad6d489` a AGU/ADM 2010; outras duas cópias secundárias sugerem TRE/ES 2011 para `CESPE-11590501465d5d5102317480` e MPU 2010 para `CESPE-af03b91328cee8b31505638e`. Foram guardadas apenas como pistas. Não criam afirmações de ano e não substituem localização no arquivo oficial. Quatro pesquisas exatas (`CESPE-61330779d9c4ef9403dec65c`, `CESPE-6d96b85c58f77edf6088ce53`, `CESPE-abb30cfddb2220c26d13db5f` e `CESPE-b1b08fff56b73c5f12657942`) não retornaram caderno oficial; cada registro continua aberto e pode receber novas buscas.

### Evidência adicional: ocorrências com anos impossíveis

As buscas individuais abrangeram mais seis ocorrências com ano legado 1489, 1777 ou 1967. Quatro localizaram texto exato em cadernos oficiais e tiveram seus PDFs capturados; duas produziram apenas pistas secundárias.

| ID legado | Resultado da busca | Evidência de localização |
|---|---|---|
| `CESPE-cc3ef5d843bbba58c2ae3049` | candidato oficial, ano 2012 | [Caderno CEBRASPE TJ/RR](https://cdn.cebraspe.org.br/concursos/TJ_RR_12/arquivos/TJRR12_006_12.pdf), item 61 |
| `CESPE-296f7e12da67a3f608a084db` | candidato oficial, ano 2012 | [Caderno CEBRASPE TRT-10](https://cdn.cebraspe.org.br/concursos/TRT10_12/arquivos/TRT10R12_008_19.pdf), item 63 |
| `CESPE-bd3d921681169ee66557a11e` | candidato oficial, ano 2009 | [Caderno CEBRASPE DPE/ES](https://cdn.cebraspe.org.br/concursos/DPEES2009/arquivos/DPEES09_001_1.pdf), item 22 |
| `CESPE-8e47764772981bb5220f9b9a` | candidato oficial, ano 2009 | [Caderno CEBRASPE DPE/ES](https://cdn.cebraspe.org.br/concursos/DPEES2009/arquivos/DPEES09_001_1.pdf), item 20 |
| `CESPE-dacc4f840c2169a2b23a6c5d` | pista secundária, sem confirmação oficial | [Compilação comentada CESPE](https://fkconcursos.weebly.com/uploads/1/0/1/2/10129578/1001_questes_comentadas__direito_penal__cespe.pdf#page=5); a pesquisa sugere SEAD-SE/FPH 2009 |
| `CESPE-a6c43160c34ac449059ecb08` | pista secundária, sem confirmação oficial | [Questões Gran](https://questoes.grancursosonline.com.br/questoes-de-concursos/direito-penal-crimes-praticados-por-funcionario-publico-contra-a-administracao-em-geral-406431?pagina=75); a pesquisa sugere IBRAM-DF 2009 |

A captura do caderno Ipojuca e de seu gabarito definitivo confirmou que `CESPE-f9575e90b026e3c1dbf99649` corresponde ao item 95 da Prova U, resposta `C`, na prova de 2009. O ano legado `1965` conflita com a ocorrência oficial e permanece como conflito aberto; nenhum revisor humano selecionou a afirmação oficial, então o item não foi homologado. Para DPF/Perito 2013, item 25 = `C` também foi comparado ao gabarito definitivo. Não estendemos esses resultados aos demais itens dos mesmos cadernos.

### Evidência adicional: sete ocorrências com anos impossíveis

Mais sete buscas individuais completam a triagem dos 40 anos nulos ou fora do intervalo plausível. Três cadernos oficiais confirmam candidatos de ocorrência e foram capturados. Quatro buscas só encontraram fontes secundárias ou textos parecidos; nenhum ano foi proposto nesses casos.

| ID legado | Resultado da busca | Evidência de localização |
|---|---|---|
| `CESPE-1041569baac1de8b25a9ad5f` | candidato oficial, 2009 | [Caderno CEBRASPE TRF-5](https://cdn.cebraspe.org.br/concursos/TRF5JUIZ2009/arquivos/TRF5a_001_1.pdf), questão 21, item I |
| `CESPE-7b00e970726ceec6d85a848c` | candidato oficial, 2012 | [Caderno CEBRASPE TRE/RJ](https://cdn.cebraspe.org.br/concursos/TRE_RJ_12/arquivos/TRERJ12_008_19.pdf), item 53 |
| `CESPE-27a6527bc154488b5351b07f` | candidato oficial, 2008 | [Caderno CEBRASPE SEPLAG/DETRAN-DF](https://cdn.cebraspe.org.br/concursos/_antigos/2008/SEPLAGDETRAN2008/arquivos/DETRAN_CARGO_15_CAD_3_VENUS.pdf), Caderno Vênus, item 56 |
| `CESPE-3117e1ff3d09ac0b82e0c0b7` | pista secundária; ocorrência PMDF não confirmada em caderno oficial | [Gabarite](https://gabarite.com.br/questoes-de-concursos/460732-questao) |
| `CESPE-a5e500cadb755c389fb6b325` | pista secundária PC/ES 2011; texto parecido em prova oficial TJPB 2010 não confirmou identidade | [Qconcursos](https://www.qconcursos.com/questoes-de-concursos/questoes/580c10d3-45) |
| `CESPE-9061a56583660d088178a990` | pista secundária BRB 2010; caderno oficial desta ocorrência não localizado | [Cópia de prova no Estude Grátis](https://www.estudegratis.com.br/images/provas/15176-cespe-2010-brb-advogado-prova.pdf#page=5) |
| `CESPE-b55573973fb4f08af08acc8e` | pista secundária INCA 2010; caderno oficial desta ocorrência não localizado | [Cópia de prova no Ética Concursos](https://www.eticaconcursos.com.br/provas/arquivos/prova/cespe-2010-inca-assistente-em-c-t-1-apoio-tecnicoadministrativo-prova.pdf#page=3) |

## Sinais de qualidade já medidos

- 27 anos de prova informados como 1965, mas somente um enunciado menciona 1965 como ano da Lei de Abuso de Autoridade. Para os dez itens acima, os cadernos oficiais indicam provas de 2008 a 2014.
- 8.031 comparações CSV↔RC4 por ID/ordem têm texto de enunciado divergente. A igualdade de chave/ano nessas cópias não autentica o conteúdo.
- 17 grupos de texto normalizado repetido têm valores de gabarito legados conflitantes (35 ocorrências).
- 151 textos contêm sinais de mojibake, incluindo caractere de substituição. O snapshot mantém os bytes/texto recebidos; a fila não corrige silenciosamente a codificação.
- 40 anos estão vazios ou fora do intervalo plausível 1980–2026 nesta base: 34 anteriores ao intervalo e seis nulos com `ano_original` malformado.
- As alternativas estão estruturalmente presentes no legado e somam 63.609, mas isso não prova texto, identidade, ordem nem resposta oficial.

## Implementação e execução

O módulo `exam_intelligence.reconciliation_research` mantém uma base de trabalho SQLite separada e fora do Git (schema privado v5, com migrações versionadas e backups pré-migração). A inicialização lê a base Bronze em modo somente leitura, exige conservação entre projeções BQC e registros brutos, cria um alvo por ocorrência, preserva snapshot e hashes e pode ser repetida sem duplicar alvos ou aceitar mudança silenciosa da origem. Tentativas repetidas reutilizam a fonte capturada sem apagar a nova busca; a relação tentativa–fonte é append-only. A fila não escreve no banco original nem no banco canônico.

Com caminhos privados fora do repositório:

```powershell
$env:PYTHONPATH = 'src'
python -m exam_intelligence.reconciliation_research init `
  --bronze $env:TEMP\PHASE_A_HISTORICAL_STAGING_20261204.sqlite `
  --db $env:TEMP\BQC_CESPE_WEB_RECONCILIATION.sqlite
python -m exam_intelligence.reconciliation_research export `
  --db $env:TEMP\BQC_CESPE_WEB_RECONCILIATION.sqlite `
  --out $env:TEMP\BQC_CESPE_RESEARCH_BATCH_001.jsonl --limit 50
python -m exam_intelligence.reconciliation_research capture `
  --db $env:TEMP\BQC_CESPE_WEB_RECONCILIATION.sqlite `
  --url https://cdn.cebraspe.org.br/path/to/official.pdf `
  --private-dir $env:TEMP\BQC_OFFICIAL_DOCUMENTS
python -m exam_intelligence.reconciliation_research summary `
  --db $env:TEMP\BQC_CESPE_WEB_RECONCILIATION.sqlite
```

Cada item exportado exige busca própria. Registrar resultados com `record --input <arquivo.json>` documenta uma tentativa, inclusive quando não há resultado, o acesso é bloqueado ou ocorre erro temporário. Erros ficam em `error_retry`. O comando `capture` só aceita HTTPS no host oficial `cdn.cebraspe.org.br`, não segue redirecionamentos, exige resposta PDF e calcula SHA-256 dos bytes antes de ligar a captura a uma afirmação. URLs, classificação declarada e correspondência alegada continuam distintas das capturas documentais. Exportações e bases de pesquisa são recusadas dentro do workspace Git. Não há importação de respostas de busca em lote nem uso de fontes secundárias como prova.

The conclusion gate requires year, exam/form, question number and type, stem, context, alternatives and answer key. Every field must be backed by an official booklet; the answer key must be backed by a captured and hashed official definitive key. A human must inspect the PDFs and record reviewer and reason. The queue does not promote records. Individual research is authorized and ongoing; the available web-search interface does not provide a bulk 24k-result ingest. The remaining 24,314 targets stay visible in the private queue.

## Testes e limites desta entrega

`tests/test_reconciliation_research.py` valida reimportação idempotente, detecção de origem alterada, conservação com projeção órfã, migrações com backup e rejeição de schema incompleto, tentativas append-only e repetidas, erro/retry, caminhos de exportação, limite de lote, captura oficial simulada, hash e validação de campos/gabarito para fechamento. A suíte direcionada executou com 30 casos aprovados.

Still unverified: alternatives against booklets for all 24,357 occurrences, duplicate identity, annulments/corrections, full context, remaining keys and complete reconstruction. Individual research finished 40 high-risk date cases (0.16% of corpus), plus repeated/conflicting stems; 27 high-risk cases have an official booklet candidate, 9 only have secondary leads, and 24,309 have not been searched. Six targets have official booklet and definitive-key captures, but no human acceptance. Located evidence does not constitute corpus acceptance. Do not use legacy keys in study sessions.


## Individual research continuation (2026-12-05)

Private queue now contains 24,357 targets, 70 attempts, 76 documentary sources, 79 field assertions, 35 captured official PDFs, 43 targets with some evidence, 4 searched without a source, 1 recorded legacy conflict and 24,309 not searched. `evidence_found` only means a source was found; it does not mean complete reconstruction, eligibility or acceptance. Human reviews: 0.

| Legacy ID | Result | Source and limit |
|---|---|---|
| `CESPE-450bdd47bddad188cde7b946` | Exact occurrence: PCRN Cargo 2, question 57; exam applied 2009-04-26; official definitive key E. Legacy year and key align. | [Official booklet](https://cdn.cebraspe.org.br/concursos/PCRN2008/arquivos/PCRN08_002_6.pdf#page=13) and [official definitive key](https://cdn.cebraspe.org.br/concursos/PCRN2008/arquivos/PCRN09_Gab_Definitivo_002_6.PDF). Not human-reviewed. |
| `CESPE-33bed6a70323d58be71c7114` | OAB 2007.1, question 12, booklet A: correct choice C; booklet C reorders the options and uses A. | [Booklet A](https://cdn.cebraspe.org.br/concursos/_antigos/2007/OAB2007_1/arquivos/OAB_CADERNO_A.pdf#page=4), [booklet C](https://cdn.cebraspe.org.br/concursos/_antigos/2007/OAB2007_1/arquivos/OAB_CADERNO_C.pdf#page=4), [official definitive key and justification](https://cdn.cebraspe.org.br/concursos/_antigos/2007/OAB2007_1/arquivos/OAB_Gab%20Definitivo_001_1.pdf). Snapshot option order matches booklet A. Form still requires human review. |
| `CESPE-bb7782792b4bf218253850c1` | Exact occurrence: PCRN Cargo 3, question 73; exam applied 2009-04-26; official definitive key D. Legacy year and key align. | [Official booklet](https://cdn.cebraspe.org.br/concursos/PCRN2008/arquivos/PCRN08_003_10.pdf#page=15) and [official definitive key](https://cdn.cebraspe.org.br/concursos/PCRN2008/arquivos/PCRN09_Gab_Definitivo_003_10.PDF). Not human-reviewed. |
| `CESPE-4eb0a1fa0cbee48635526779` | Exact answer text found in a secondary copy labeled OAB 2009.3/2010, question 86. Legacy year 2010 is plausible but unverified. | [Secondary exam copy](https://arquivos.qconcursos.com/prova/arquivo_prova/24229/cespe-2010-oab-exame-de-ordem-3-primeira-fase-prova.pdf#page=14). No official booklet/key captured. |
| `CESPE-7e77eb424a00057514259ec1` | Exact answer text found in a secondary question transcription. The source has inconsistent exam-year labeling versus the legacy claim. | [Secondary transcription](https://estaticog1.globo.com/2013/08/29/Direito-Administrativo-prof-Denis-Franca.pdf#page=1). Not an official occurrence match. |
| `CESPE-6b7e837b2bbcf9c0282187e5` | OAB 2007.1, caderno A, question 84: exact legacy answer text appears at option B. Position-aligned extraction of the official definitive-key table appears to show A for Q84, so the key/order mapping is held for a visual check. | [Official booklet](https://cdn.cebraspe.org.br/concursos/_antigos/2007/OAB2007_1/arquivos/OAB_CADERNO_A.pdf#page=15) and [official definitive key](https://cdn.cebraspe.org.br/concursos/_antigos/2007/OAB2007_1/arquivos/OAB_Gab%20Definitivo_001_1.pdf). Not resolved or reviewed. |
| `CESPE-f47f60b17df91ff24f4bf95c` | TRT8 2016, question 45, official booklet places the exact legacy answer text at option C. | [Official booklet](https://cdn.cebraspe.org.br/concursos/TRT8_15/arquivos/231TRT8_003_01.PDF#page=12). Definitive key not yet captured. |
| `CESPE-2a33428d3a1d5f334937db49` | TRE/PI 2016, question 53, located in the official booklet. Legacy declares five alternatives, but the preserved alternatives array has only A-D; legacy answer text matches booklet option E. | [Official booklet](https://cdn.cebraspe.org.br/concursos/TRE_PI_15/arquivos/223TREPI_005_01.pdf#page=4). Definitive official key not yet captured; key remains unvalidated. |

These records remain unreviewed and unpromoted. The TRE/PI occurrence has a structural integrity discrepancy: option E is absent from the snapshot, although metadata says there are five alternatives and the legacy answer text identifies E. The finding is linked as field assertions without changing the original Bronze snapshot.


### Further exact matches (2026-12-05)

The new successful searches matched the target statement against official CEBRASPE booklets. Where a definitive key was captured, the legacy key agrees. All captured PDFs are hashed outside Git. The evidence is recorded in the private research queue as field assertions; there is still no human review, homologation, or promotion.

| Legacy ID | Official occurrence | Official booklet and key |
|---|---|---|
| `CESPE-b2ab0bf7e4ffaf25bf79729b` | TJ/AC Juiz Substituto, applied 2012-04-15, Type I, question 58. The full ordered alternatives match; definitive key B agrees with legacy B. | [Official booklet, question 58](https://cdn.cebraspe.org.br/concursos/TJ_ACJUIZ2011/arquivos/TJAC12_001_01.pdf#page=17); [official definitive key](https://cdn.cebraspe.org.br/concursos/TJ_ACJUIZ2011/arquivos/Gab_Definitivo_TJAC12_001_01.pdf). |
| `CESPE-215a858715e05ce499368911` | TRT 8, Cargo 2 (Architecture), applied 2013-09-15, Type I, question 46. The full ordered alternatives match; definitive key E agrees with legacy E. | [Official booklet, question 46](https://cdn.cebraspe.org.br/concursos/TRT8_13/arquivos/TRT8R13_002_08.pdf#page=11); [official definitive key](https://cdn.cebraspe.org.br/concursos/TRT8_13/arquivos/Gab_definitivo_TRT8R13_002_08.PDF). |
| `CESPE-a428213a2ec5f8c2940e1cee` | TRT 8, Cargo 11 (Administrative Technician), applied 2013-09-15, Type I, question 2. The stem and full ordered alternatives match; definitive key D agrees with legacy D. | [Official booklet, question 2](https://cdn.cebraspe.org.br/concursos/TRT8_13/arquivos/TRT8R13_011_33.pdf#page=2); [official definitive key](https://cdn.cebraspe.org.br/concursos/TRT8_13/arquivos/Gab_definitivo_TRT8R13_011_33.PDF). |
| `CESPE-0bbc959164279791e1b09b43` | TRT 8, Cargo 14 (Administrative Technician), applied 2016-03-13, question 7. The stem and full ordered alternatives match; definitive key D agrees with legacy D. | [Official booklet, question 7](https://cdn.cebraspe.org.br/concursos/TRT8_15/arquivos/231TRT8_014_01.PDF#page=2); [official definitive key](https://cdn.cebraspe.org.br/concursos/TRT8_15/arquivos/Gab_Definitivo_231TRT8_014_01.PDF). |
| `CESPE-000ed753ed381ad974f59e82` | DPU 2007, Caderno 1, item 24. The exact item matches; official definitive key E agrees with legacy E. | [Official booklet, item 24](https://cdn.cebraspe.org.br/concursos/DPU2007/arquivos/DPGU_001_1.PDF#page=3); [official definitive key](https://cdn.cebraspe.org.br/concursos/DPU2007/arquivos/DPGU_Gab%20Definitivo_001_1.PDF). |
| `CESPE-00061fe5115b5c7f00f46d5d` | STJ 2008, Cargo 3, item 58. The scenario and assertion match; official definitive key E agrees with legacy E. | [Official booklet, item 58](https://cdn.cebraspe.org.br/concursos/_antigos/2008/STJ2008/arquivos/STJ_003_8.pdf#page=6); [official definitive key](https://cdn.cebraspe.org.br/concursos/_antigos/2008/STJ2008/arquivos/STJ_Gab_definitivo_003_8.pdf). |

Private queue after these records: 24,357 targets; 76 attempts; 88 evidence sources; 133 field assertions; 45 captured official PDFs; 49 targets with evidence; 4 searched without source; 1 open legacy conflict; 24,303 still queued/unsearched; 0 reviewed. An official match is not acceptance: human visual comparison and review are still required.

### Pipeline run and verified discrepancy (2026-12-05)

The private work queue was advanced by four new exact-phrase web searches. Qconcursos was retained only as a discovery lead: PC/AL 2012 (Escrivão), STM 2011 (exact occurrence/cargo ambiguous), TCU 2007 (Analista, common), and STF 2008 (multiple cargos). The lead pages and claims are stored separately from official documents; they do not authenticate a question.

For `CESPE-8fd2a88173878815dbbbe89e`, the PC/AL lead was checked against the official CEBRASPE booklet and definitive key. The booklet identifies PC/AL, Escrivão de Polícia, application 2012-11-11, item 18, and the wording/context is present on printed page 3. The definitive-key PDF lists item 18 as **Errado (E)**, matching the untrusted legacy E. An earlier HTML extraction misaligned the table and incorrectly suggested C. I rendered and visually inspected the captured official PDF and verified the coordinate-based item/key parser against it. The earlier C assertion and conflict remain in the append-only private ledger as an audit trail; the conflict is resolved to the PDF-supported E assertion. This agreement does not homologate the occurrence and no human review has been recorded.

Official sources: [CEBRASPE booklet, PC/AL 2012, item 18](https://cdn.cebraspe.org.br/concursos/PC_AL_12/arquivos/PCAL12_003_36.pdf#page=4); [CEBRASPE definitive key, Escrivão](https://cdn.cebraspe.org.br/concursos/PC_AL_12/arquivos/Gab_Definitivo_PCAL12_003_36.PDF); [Qconcursos discovery page](https://www.qconcursos.com/questoes-de-concursos/questoes/2886cb93-34). The two official PDFs are stored privately under `%TEMP%\\BQC_OFFICIAL_DOCUMENTS`, content-addressed by SHA-256; copyrighted source bytes are not in the repository.

Latest queue snapshot: 24,357 targets; 86 attempts; 100 evidence sources; 152 field assertions; 49 official PDFs captured; 56 `evidence_found`; 2 `conflict`; 4 `searched`; 24,295 `queued`; 58 targets with evidence; 13 targets with both booklet and definitive-key source records; 1 open conflict and 2 resolved conflicts; 0 human reviews. These are queue/workflow counts, not a count of reconstructed or eligible questions. Previous dated snapshots in this document are historical; use the latest snapshot above and `PROJECT_STATE.md` for current status.

This run did **not** complete 24,357 individual reconciliations. The private work queue still has 24,295 queued targets that have not been searched and 4 searched targets without a source. Discovery is operator-driven through the web-search interface. The review gate was hardened to extract text from hash-verified official PDFs, check item/key alignment from PDF coordinates, require booklet identity and statement/item co-location, and reject unreadable or synthetic PDF fixtures. Human attestation remains required. Focused tests pass, but machine checks do not replace human review or independent audit acceptance. No row was promoted; reviewed remains 0.


## Discovery workflow update: Qconcursos metadata as a search lead

Use Google/web search with an exact, distinctive phrase from the preserved statement, preferably 8-15 words. Search the exact phrase on Qconcursos as a discovery step. A candidate page can provide its Q ID, year, board, institution, exam label, role, subject, and question context. Preserve the candidate URL and captured page details as secondary research evidence. Do not let a search snippet or the Qconcursos metadata alone set the reconstructed occurrence fields.

For each candidate, retrieve the original exam booklet and definitive key from CEBRASPE or the organizing authority. Match the complete statement, shared context, all options and their order, form/cargo, item number, and key. Compare alternative forms where the key letter may move. Store Qconcursos metadata as a lead; store official-document-backed assertions separately. Keep the raw legacy record unchanged.

This extra step is useful because text identity does not guarantee occurrence identity. For example, the bingo scenario is indexed by Qconcursos as STJ 2008 ([Q51617](https://www.qconcursos.com/questoes-de-concursos/questoes/e4ac527c-72)), and a similar page reports the same stem under MEC 2009 ([Q16960](https://www.qconcursos.com/questoes-de-concursos/questoes?discipline_ids%5B%5D=3&examining_board_ids%5B%5D=2&modality_ids%5B%5D=2&page=5&subject_ids%5B%5D=1977)). The official STJ Cargo 3 booklet places the target wording at item 58, and the official definitive key lists E. This is why one content atom can have multiple exam occurrences; crosswalks must identify the occurrence, not collapse it based on the stem alone. The DPU 2007 example also shows a Qconcursos page supplying contest metadata that can be checked against the official booklet and key ([Q2904269](https://www.qconcursos.com/questoes-de-concursos/questoes/9c9dcbf2a4f)).

### Reconciliation sprint implementation and pilot (2026-12-05)

The original private source queue was read-only during this run. Its latest measured state remains 24,357 targets, 24,357 snapshot hashes intact, 86 search attempts, 100 evidence-source rows, 152 field assertions, 62 unique targets with a search attempt, 13 targets with captured official booklet and definitive key, one open conflict, and zero human-reviewed, eligible, homologated, or promoted occurrences. There are 24,295 targets with no recorded search attempt. Repeated-stem detection reports 238 candidate groups / 246 excess occurrences; these are not merged.

A separate SQLite backup of that queue was used for the 100-occurrence pilot. The selected cohort prioritized impossible/pre-1990 years, candidate groups with conflicting legacy keys, and remaining pre-2003 occurrences: 14, 24, and 62 targets respectively. A private, rebuildable text index was created from 49 CEBRASPE PDFs (536 pages); every PDF hash was checked. Eighteen source URLs differed from the captured URL only by a page fragment, so the manifest now compares the canonical resource URL without the fragment and retains the PDF hash. Exam identity metadata was left null in the index unless already established in a separate review.

Pilot outcome: 100/100 target searches were processed in the private clone and conserved; the index returned 240 page candidates for 30 targets. Eighteen targets had an unambiguous top candidate under the current score/tie threshold; 12 had candidate pages but were marked ambiguous. Sixty-nine had no candidate above the score threshold and one query was too short. All 100 are discovery outcomes only. The clone reports 162 unique researched targets including the 62 previously processed, 24,195 remaining unprocessed, zero new human reviews, zero eligible records, and zero promotions. The source queue was not updated.

The first implementation of page matching was too slow on this corpus (about 66 seconds for seven queries). The matcher was changed to select rarer token anchors and score a bounded set of supported windows. Ten-query smoke measurement over the 536-page index took 0.986 seconds; the 100-target clone run then completed. Candidate ranking still needs precision/recall calibration against an independently annotated sample before scaling.

New code provides the private page index, report, batch candidate matching, terminal disposition/reopen events, report conservation counts, and stricter review validation. The work queue remains private; no source PDF, manifest, text export, or telemetry was added to Git. The runnable backlog is in `BQC_CESPE_RECONCILIATION_BACKLOG.md`. This pilot does not complete the 24,357-question reconciliation, M001, or A09.
