# Validação da V2

Validações realizadas no pacote atual:

- parser da questão sintética: OK;
- Q-ID, ano, banca, órgão, prova, disciplina e tópicos: OK;
- alternativas e gabarito: OK;
- ordenação dos 2 comentários por votos: OK;
- criação do SQLite: OK;
- reimportação da mesma Q-ID sem duplicar a questão: OK;
- estatísticas: OK;
- exportação CSV: OK;
- exportação JSONL: OK;
- teste unitário do parser: OK;
- compilação dos módulos Python: OK.

A configuração Docker foi preparada com `Dockerfile`, `docker-compose.yml`, volumes persistentes e `QC_DB` por variável de ambiente. O ambiente de geração deste pacote não possui Docker Engine disponível, então o build do container em si não pôde ser executado aqui; a mesma CLI usada pelo container foi validada diretamente com Python 3.
