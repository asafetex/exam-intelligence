# Docker Quickstart — QC Dataset Builder V2

## Pré-requisito

- Docker Desktop instalado e aberto no Windows.
- Extraia o projeto para uma pasta normal, por exemplo `C:\Projetos\scraping-qconcursos-v2`.

## 1. Abra o PowerShell na pasta do projeto

No Explorer, entre na pasta, clique na barra de endereço, digite `powershell` e pressione Enter.

## 2. Construa a imagem

```powershell
docker compose build
```

Isso é necessário na primeira execução e sempre que o código/dependências forem alterados.

## 3. Teste se está funcionando

```powershell
docker compose run --rm qc import-html samples/example_question.html --top-comments 2
docker compose run --rm qc stats
```

Resultado esperado: 1 questão no banco de teste local do projeto.

Se quiser começar do zero depois do teste, apague:

```text
data\qconcursos.sqlite
```

## 4. Coloque seus HTMLs em `capturas\`

Exemplo:

```text
capturas\
├── Q123456.html
├── Q123457.html
└── Q123458.html
```

## 5. Importe tudo

```powershell
docker compose run --rm qc import-html capturas --top-comments 2
```

É seguro repetir o comando: a chave Q-ID faz upsert em vez de duplicar a mesma questão.

## 6. Veja estatísticas

```powershell
docker compose run --rm qc stats
```

## 7. Exporte para análise

CSV:

```powershell
docker compose run --rm qc export --format csv --out exports
```

JSONL (recomendado para análise/LLM):

```powershell
docker compose run --rm qc export --format jsonl --out exports/questions.jsonl
```

Arquivos produzidos ficam no seu Windows em `exports\`.

## Onde seus dados ficam

- Banco canônico: `data\qconcursos.sqlite`
- HTMLs de entrada: `capturas\`
- Saídas analíticas: `exports\`

Essas três pastas são montadas como volumes. Remover/recriar o container não apaga os dados.

## Comandos úteis

Reconstruir a imagem do zero:

```powershell
docker compose build --no-cache
```

Ver ajuda da CLI:

```powershell
docker compose run --rm qc --help
```

Começar um banco totalmente novo:

1. feche qualquer programa que esteja usando o SQLite;
2. faça backup de `data\qconcursos.sqlite` se quiser preservar os dados;
3. apague o arquivo;
4. execute uma nova importação.
