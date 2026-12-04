# Validação em HTML real do QConcursos — interface 2026

Validação estrutural executada sobre uma página completa salva pelo navegador, sem incorporar o HTML bruto nem informações de sessão ao projeto.

Resultado do fixture real usado durante a validação:

- 20 cards de questão detectados;
- 100 alternativas detectadas (5 por questão);
- 20/20 questões com Q-ID, ano, banca, órgão, prova, disciplina, enunciado e tópicos reconhecidos;
- 3 questões com gabarito oficial efetivamente revelado no DOM;
- 3 questões com telemetria de tentativa reconhecida (alternativa selecionada + acerto/erro);
- 10 questões com comentários já carregados no HTML;
- comentários ordenados por número de curtidas e limitáveis por `--top-comments`;
- nenhuma inferência de gabarito a partir do texto de comentários de alunos;
- nenhum conflito de letras de alternativas após a atualização do parser.

O teste revelou e corrigiu um erro importante da versão inicial: frases como “GABARITO B” presentes em comentários não podem ser tratadas como gabarito oficial. A versão atual só aceita marcadores confiáveis do feedback da questão/estado visual oficial.
