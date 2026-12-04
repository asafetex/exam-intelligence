# Modelo para comentários e ocorrências de questões

## Condição da fonte

Não coletar comentários ou questões do QConcursos por automação até haver autorização escrita da plataforma ou um mecanismo oficial de exportação/API com esses direitos. Os termos atuais dizem que a conta é pessoal e intransferível e vedam reproduzir/copiar conteúdo sem autorização escrita: https://www.qconcursos.com/termos-de-uso/ (consulta em 6 nov. 2026). Não enviar cookies, senha ou perfil do navegador para o projeto.

## Modelo recomendado quando houver fonte autorizada

Manter os arquivos oficiais de prova e gabarito na camada `police_raw` já existente. Acrescentar uma camada estruturada separada, sem alterar o PDF original:

1. **`exam_occurrences`** ? uma linha por questão/caderno/aplicação: `occurrence_id`, `exam_id`, `artifact_id`, `question_number`, versão do caderno, página/intervalo, identificador da questão na fonte e estado de extração. Repetições em concursos distintos continuam como ocorrências distintas.
2. **`questions`** ? uma linha por conteúdo extraído, com enunciado, alternativas, figura e hash. Uma chave de agrupamento pode relacionar ocorrências idênticas ou parecidas, sem fundi-las.
3. **`comment_sources`** ? origem, URL, método permitido, versão dos termos, base de autorização, campos permitidos, retenção e data de revisão. Não guardar credenciais nem cookies.
4. **`comment_snapshots`** ? uma captura temporal da lista exibida para uma ocorrência: `snapshot_id`, `occurrence_id`, fonte, URL, data de coleta, ordenação usada e hash do conjunto.
5. **`comments`** ? identidade estável do comentário na fonte (ou hash estável se a fonte não oferecer ID), autor pseudonimizado quando necessário, indicação de professor, texto somente se licenciado e respectiva proveniência.
6. **`comment_snapshot_items`** ? associação comentário/captura com posição no ranking e votos/avaliações observados naquele instante. Assim, uma mudança de ranking não apaga o histórico.
7. **`user_notes`** ? anotações próprias do usuário em tabela separada, com data e vínculo à ocorrência; não misturar com comentários de terceiros.

O banco atual já possui uma tabela `comments` com `question_id`, posição, autor, texto, votos, indicação de professor e data da coleta. Ela guarda apenas o retrato mais recente e substitui o anterior durante uma nova importação. Portanto, ainda não preserva histórico de ranking nem liga comentários a uma ocorrência específica da prova. A expansão para snapshots deve ser uma migração aditiva e só ser ativada para dados cuja coleta esteja autorizada.

## Próximos passos condicionados

- Obter autorização escrita do QConcursos ou exportação/API que cubra armazenamento local e uso pretendido.
- Confirmada a autorização, migrar para snapshots append-only, preservar rank/votos por data e vincular comentário à ocorrência, não só ao texto da questão.
- Até lá, continuar a camada raw por PDFs públicos das bancas; para estudo de comentários, guardar notas próprias e links de referência.
