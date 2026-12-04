# Banco raw de provas da ?rea policial

## Objetivo e regra de preserva??o

Este acervo re?ne provas e gabaritos p?blicos de concursos policiais de 2021 em diante organizados por CEBRASPE/CESPE e VUNESP. Inclui PF, PRF, pol?cias civis e militares, guardas municipais e pol?cia judicial. O cat?logo ? uma lista viva de concursos encontrados, n?o uma afirma??o de cobertura completa do Brasil.

A camada raw guarda os PDFs como vieram da fonte e registra concurso, banca, cargo, vers?o declarada pela fonte, URL de origem, tamanho e SHA-256. N?o extrai quest?es, n?o deduplica cadernos, n?o corrige respostas, n?o remove quest?es anuladas e n?o avalia atualidade jur?dica. R?tulos como preliminar ou definitivo s?o metadados de origem, n?o uma valida??o nossa.

A aquisicao confirmada inclui Policia Judicial do CPNUJE 2024 (P1 compartilhada pelos cargos 20/21 e P2 do cargo 20, com gabaritos definitivos), PF e PRF 2021, PC/AL 2021 (agente e escrivao, com gabaritos definitivos), Guarda Civil Municipal de Boa Vista 2023, PC/PE (cadernos P1/P2 do agente com justificativas preliminares e gabaritos definitivos), Policia Federal 2025 e provas de PMs, PCs e Guardas municipais VUNESP localizadas no catalogo. Esses totais medem somente os arquivos catalogados; nao significam que todos os concursos policiais brasileiros de cada banca ja foram encontrados.

## Arquivos locais

- Cat?logo versionado: `config/police_raw_catalog.json`
- SQLite raw: `data/police_raw.sqlite`
- PDFs preservados: `data/police_raw/files/<banca>/<ano>/<concurso>/...`
- M?dulo: `src/qc_dataset/police_raw.py`

A pasta `data/` est? exclu?da do Git; o banco e os PDFs ficam na m?quina local e n?o entram nos dados can?nicos de quest?es.

## Comandos

Na raiz do projeto, com o ambiente Python configurado:

```powershell
python qc_dataset.py police-raw sync --manifest config/police_raw_catalog.json --db data/police_raw.sqlite --raw-root data/police_raw/files --download
python qc_dataset.py police-raw inventory --db data/police_raw.sqlite
```

Para apenas sincronizar o cat?logo e conferir os arquivos locais, sem novas requisi??es:

```powershell
python qc_dataset.py police-raw sync --manifest config/police_raw_catalog.json --db data/police_raw.sqlite --raw-root data/police_raw/files
```

A sincroniza??o valida hashes e mant?m arquivos j? adquiridos mesmo se uma execu??o posterior estiver sem rede. Para adicionar um concurso, inclua um objeto em `exams` com identificador est?vel, banca, ano de aplica??o, ?rg?o, cargo, p?gina oficial e cada arquivo como um item independente em `artifacts`. Prefira registrar caderno, gabarito preliminar e gabarito definitivo separadamente quando estiverem publicamente dispon?veis. N?o substitua uma vers?o pela outra.

## Estado desta sprint

Em 6 de novembro de 2026, o catalogo contem 40 concursos e 71 arquivos adquiridos e verificados por SHA-256. O SQLite preserva 74 registros no total, incluindo tres tentativas antigas marcadas como substituidas. Nesta rodada tamb?m foram adquiridos os gabaritos definitivos oficiais da PC-SP 2023 para Perito Criminal e M?dico Legista; o gabarito do M?dico Legista preserva a anula??o da quest?o 67. O inventario atual mostra 71 arquivos adquiridos, zero pendentes e zero falhas. Os cadernos PC-SP permanecem sem aquisi??o: o acesso oficial a Provas e Gabaritos exige login na ?rea do Candidato. Para os gabaritos PMESP, o downloader usa a cadeia de certificados confiavel do sistema; a validacao TLS continua ligada.

A aquisicao confirmada inclui Policia Judicial do CPNUJE 2024 (P1 compartilhada pelos cargos 20/21 e P2 do cargo 20, com gabaritos definitivos), PF e PRF 2021, PC/AL 2021 (agente e escrivao, com gabaritos definitivos), Guarda Civil Municipal de Boa Vista 2023, PC/PE (cadernos P1/P2 do agente com justificativas preliminares e gabaritos definitivos), Policia Federal 2025 e provas de PMs, PCs e Guardas municipais VUNESP localizadas no catalogo. Esses totais medem somente os arquivos catalogados; nao significam que todos os concursos policiais brasileiros de cada banca ja foram encontrados.

A cobertura geral continua em expansao: outras provas policiais ainda precisam ser descobertas e catalogadas. O inventario marca zero pendencias apenas para os artefatos que ja estao no catalogo. Nao iniciar avaliacao de atualizacao ou questoes anuladas nesta etapa.
