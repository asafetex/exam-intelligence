# Avaliação da referência Questões Aqui

Data: 8 de outubro de 2026. Referência indicada pelo usuário: [rodrigoborgesmachado/questoesConcursos](https://github.com/rodrigoborgesmachado/questoesConcursos). Avaliação por leitura do código público disponível, sem executar a aplicação ou sua API.

## Conclusão

É uma referência útil para a camada de prática e organização de questões do Concurso AI. Nos arquivos inspecionados, não foi identificado um coletor do QConcursos. Não há evidência nessa leitura de um mecanismo que resolva o CAPTCHA encontrado na nossa aquisição Selenium.

## Evidências e aplicação

| Arquivo da referência | Observado | Aplicação proposta ao nosso projeto |
|---|---|---|
| `src/pages/Questoes/index.js` | Exibição de matéria, assunto, prova e banca; enunciado com anexos; consulta de comentários e resposta correta por API | Tela local de resolução baseada no SQLite, preservando imagens e texto-base; comentários separados do gabarito |
| `src/services/api.js` | Cliente Axios centralizado, token de autenticação e tratamento de sessão expirada | Separar interface e serviço de dados; tratar sessão expirada explicitamente |
| `src/services/listingQueryState.js` | Filtros e página serializados na URL, normalização e retorno à listagem | Filtros reproduzíveis por banca/disciplina/assunto/ano; preservar seleção e posição ao navegar |
| `src/pages/` | Diretórios de cadastro/listagem, simulado, histórico, desempenho e ranking | Referência de organização funcional; existência dos diretórios não comprova a qualidade de todas essas funcionalidades |

Fontes: [tela de questões](https://github.com/rodrigoborgesmachado/questoesConcursos/blob/main/src/pages/Questoes/index.js), [cliente de API](https://github.com/rodrigoborgesmachado/questoesConcursos/blob/main/src/services/api.js), [estado de filtros](https://github.com/rodrigoborgesmachado/questoesConcursos/blob/main/src/services/listingQueryState.js), [estrutura de páginas](https://github.com/rodrigoborgesmachado/questoesConcursos/tree/main/src/pages).

## Decisões para o Concurso AI

Estas são recomendações de adaptação, não funcionalidades implementadas nesta avaliação:

1. Manter aquisição → parser → SQLite separados da interface de estudo.
2. Construir consulta local com filtros persistentes e visualização de questões completas.
3. Registrar tentativas locais em estrutura própria: Q-ID, resposta, instante, tempo e resultado. O histórico pessoal não deve depender somente do HTML importado.
4. Implementar cadernos de erros e simulados sobre esse histórico, com seleção de questões rastreável.
5. Preservar a distinção entre gabarito oficial, consenso comunitário e ausência de resposta. Questões sem gabarito oficial exigem identificação explícita da fonte usada na correção.

Não há motivo demonstrado para migrar Python/SQLite para a stack da referência. Seus endpoints pertencem à aplicação Questões Aqui; não são endpoints do QConcursos e não podem ser transplantados para coletar outra plataforma.

## Prioridade atual

A aquisição continua bloqueada pelo CAPTCHA relatado pelo usuário. Essa referência não muda o diagnóstico. Captura no navegador já autenticado, acionada pelo usuário, é uma alternativa técnica a avaliar separadamente; não foi implementada nem validada por esta análise.

Nenhum código de execução, banco, asset ou mecanismo de autenticação foi alterado nesta avaliação. Não foram auditados integralmente backend, segurança, testes ou licença de reutilização. Antes de copiar código, verificar a licença aplicável; aqui foram registrados padrões de produto e arquitetura.
