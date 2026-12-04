# Coleta assistida de PDFs VUNESP

O fluxo usa a página oficial e uma janela visível do Chrome. A autenticação e qualquer CAPTCHA são concluídos por você no site.

1. Abra o perfil de coleta:

   ```powershell
   .\.venv\Scripts\python.exe qc_dataset.py vunesp-session --url https://www.vunesp.com.br/?b=PCSP23
   ```

2. Faça login manualmente no Chrome aberto e navegue até **Provas e Gabaritos** do cargo. Mantenha a janela aberta.
3. No terminal, inicie a coleta:

   ```powershell
   .\.venv\Scripts\python.exe qc_dataset.py vunesp-download --out data/incoming/vunesp
   ```

O comando segue somente links PDF diretos exibidos na página oficial, baixa caderno e gabarito pelo Chrome e grava um manifesto SHA-256. Não lê nem exporta cookies. Se detectar CAPTCHA/desafio humano, interrompe a coleta sem tentar resolvê-lo. Se a página oficial não expuser links PDF diretos no DOM ou os rótulos “prova/caderno” e “gabarito”, ele para e preserva os arquivos já presentes.

Depois, gere um preview com `import-vunesp-pdf`. Confira no arquivo JSON a quantidade, alternativas, gabarito e versão correspondente antes de usar `--apply`. O importador estrutural confere numeração e quantidade, mas não consegue adivinhar a versão de um caderno que não a identifica; nesses casos, não importe até confirmar a correspondência na fonte oficial.
