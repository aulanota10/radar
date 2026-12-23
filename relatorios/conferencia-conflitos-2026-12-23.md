Conflitos conferidos: 3. Liberados: 2. Mantidos: 1.

A rodada do dia não tinha rodado até perto de 13h50 de Fortaleza, depois de 20 minutos de espera: relatorios/ultima-rodada.json ainda traz 2026-12-22 (pull request 105, mesclado automaticamente) e o Actions não mostra execução da Rodada diária hoje. Por isso a lista saiu da compilação local sobre o main contra o vigia-documentos de hoje (dc54b6a), que passou na validação, com 1 concurso em conflito novo (UFSM 221, dois campos) e o conflito que continua, o da UNESP Assistente. O dados.js e o relatório gerados foram descartados.

ufsm-221-2026 | Prova Didática | 15/01/2027 | 19/01/2027 | LIBERAR | Cronograma da 2ª etapa de Microeletrônica (área 05), assinado pela Comissão Examinadora em 21/12/2026, linha "DIA: 19/01/2027 ... Início da Prova Didática" | O cronograma posterior fixa a prova didática em 19/01/2027 e substitui a previsão de início da 2ª etapa em 15/01/2027 do Memorando 010/2026 do DELC, que era só previsão. Só a área 05 tem data; as demais seguem sem data.
ufsm-221-2026 | Prova de Defesa de Produção Intelectual | 15/01/2027 | 18/01/2027 | LIBERAR | Mesmo cronograma, linha "DIA: 18/01/2027 ... Apresentação do Memorial descritivo"; edital 221/2026, item 8.13.8 (a defesa se dá pelo Memorial Descritivo) | A apresentação do memorial é a prova de defesa e fica em 18/01/2027; o dia 15/01/2027 passa a ser só a entrega do memorial pelo PEN.
unesp-assistente-2026 | vagas | "1 vaga por edital, em 8 concursos independentes" | 8 | MANTER | preâmbulo dos editais 88, 091, 163, 217, 336, 729 e 743/2026, provimento de 1 cargo de Professor Assistente em cada um; para o 102/2026, a extração do edital, com 1 vaga imediata; extracoes/pacotes.json com os mesmos 8 editais | Mesma decisão das conferências anteriores. São concursos independentes, os dois valores concordam no total e o texto publicado diz mais que a soma.

Depois da liberação, a compilação local foi refeita: os dois campos da UFSM 221 aparecem em "Liberados após conferência" (19/01 e 18/01, com a nota da área 05), não há conflito novo e a validação passa. A compilação traz ainda 14 concursos com mudança, 3 novos e 6 que saem pela regra do resultado final (furb-07, ufla-127, ufmg-1632-1633, ufmg-1638, ufrgs-08 e ufs-08); essas mudanças são da compilação, não conflitos, e não foram conferidas aqui.

## Para o Samuel

nenhum

Rodada de publicação: não disparada, porque a ferramenta do GitHub para disparar o workflow não existe nesta sessão. A publicação fica para a próxima Rodada diária; como a de hoje ainda não tinha rodado, se ela rodar mais tarde já lê o liberados.json com estes dois campos, senão fica para a de amanhã.
