# Auditoria do repositório original → V2

Principais pontos encontrados no projeto `CaioPereiraS/scraping-qconcursos`:

1. **Identidade incorreta**: cada coleta cria um UUID novo, portanto a mesma questão pode ser inserida várias vezes. A V2 usa `Q-ID` como chave primária.
2. **Gabarito perigoso**: se o scraper antigo não encontra o gabarito, assume `A`. Isso pode gravar resposta falsa. A V2 usa `NULL` quando não consegue provar o gabarito.
3. **Estado global entre questões**: campos como enunciado, texto associado e imagens são globais e não são zerados a cada questão, possibilitando vazamento de dados da questão anterior. A V2 não usa estado global.
4. **DynamoDB global = None**: `inicializar_sistema()` devolve uma conexão local para `menu_console`, mas `realizar_scraping()`/`raspar_dados()` usam o `dynamodb` global, que continua `None`.
5. **Docker local incompleto**: o `docker-compose.yml` sobe DynamoDB Local em `:8000`, mas `boto3.resource()` não configura `endpoint_url`, então tenta AWS em vez do container local.
6. **Tabela não garantida**: existe função de criação, mas o fluxo principal não a chama antes das inserções.
7. **Acoplamento ao último filtro**: o fluxo depende de `.js-apply-last-filter-btn`, dificultando reprodutibilidade.
8. **Interação destrutiva com a conta**: marca a primeira alternativa e envia respostas para revelar resultados, contaminando histórico/estatísticas da conta utilizada.
9. **Seletores frágeis**: classes específicas da interface de 2024 são usadas sem fallbacks semânticos.
10. **Sem checkpoint/deduplicação transacional**: uma interrupção pode repetir páginas e inserir duplicatas.

A V2 corrige a camada de dados e parsing e, por design, não automatiza acesso à conta ou respostas no serviço.
